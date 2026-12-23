---
title: "JPA 심화 3: 같은 데이터를 동시에 고칠 때, 낙관적 락과 비관적 락"
categories: [Backend, Database]
tags: [jpa, lock, optimistic-lock, pessimistic-lock, concurrency, version]
date: 2026-12-23 21:00:04 +0900
---

[JPA 심화 2](/posts/jpa-transaction-persistence-context/)에서 트랜잭션의 경계를 봤습니다. 트랜잭션이 하나뿐일 때는 그것으로 충분합니다. 그런데 운영에서는 같은 행을 여러 요청이 **동시에** 고칩니다. 재고를 줄이고, 잔액을 바꾸고, 쿠폰을 한 번만 쓰게 하는 코드는 모두 이 문제를 피할 수 없습니다.

## 무엇이 깨지나: 갱신 분실

JPA로 쓰는 전형적인 코드는 "읽고, 자바에서 고치고, 변경 감지로 저장"입니다.

```java
@Transactional
public void decrease(Long productId, int qty) {
    Product p = productRepository.findById(productId).orElseThrow();
    p.decrease(qty);          // stock = stock - qty (자바 메모리에서)
}                             // 커밋 때 UPDATE product SET stock = ? WHERE id = ?
```

재고가 10일 때 두 요청이 거의 동시에 들어오면 이렇게 됩니다.

| 시점 | 요청 A | 요청 B |
|---|---|---|
| 1 | 읽음: 10 | |
| 2 | | 읽음: 10 |
| 3 | 10 − 1 = 9 저장, 커밋 | |
| 4 | | 10 − 1 = 9 저장, 커밋 |

두 번 팔았는데 재고는 9입니다. A의 변경이 B에 덮였습니다. 이것을 **갱신 분실**(lost update)이라고 합니다. 예외도 로그도 없이 숫자만 틀립니다.

데이터베이스의 기본 격리 수준(많은 경우 READ COMMITTED나 REPEATABLE READ)은 이 상황을 대개 막아 주지 않습니다. 각 요청이 읽은 값 자체는 정상이고, 마지막에 쓴 쪽이 이기는 것이 기본 동작이기 때문입니다. 그래서 애플리케이션에서 막을 방법을 골라야 합니다.

## 방법 1: 낙관적 락 (@Version)

"충돌은 드물다. 대신 충돌하면 알아채자"는 방식입니다. 엔티티에 버전 필드를 둡니다.

```java
@Entity
public class Product {
    @Id Long id;
    int stock;

    @Version
    Long version;
}
```

이제 JPA가 만드는 UPDATE가 달라집니다.

```sql
UPDATE product SET stock = 9, version = 6
WHERE id = 1 AND version = 5
```

위 표의 4번에서 B도 `version = 5` 조건으로 UPDATE를 보내지만, A가 이미 6으로 바꿨으니 **바뀐 행이 0개**입니다. 하이버네이트는 이것을 보고 `OptimisticLockException`을 던지고(스프링에서는 `ObjectOptimisticLockingFailureException`으로 감싸서 보입니다), B의 트랜잭션은 롤백됩니다. 데이터는 틀리지 않습니다.

락이라는 이름이지만 데이터베이스에 락을 거는 것이 아닙니다. 읽을 때 아무도 기다리지 않고, 쓸 때 조건 하나만 더 붙습니다.

### 충돌한 다음이 진짜 설계다

낙관적 락은 충돌을 **알려 줄 뿐** 해결하지 않습니다. 예외가 났을 때 무엇을 할지 정해야 합니다.

- **사용자에게 돌려준다.** 관리 화면에서 두 사람이 같은 글을 고쳤다면 "다른 사람이 먼저 수정했습니다. 새로 불러오세요"가 맞는 답입니다.
- **다시 시도한다.** 재고 차감처럼 사용자가 판단할 일이 아니면 몇 번 재시도합니다.

재시도에는 함정이 있습니다. [JPA 심화 2](/posts/jpa-transaction-persistence-context/)에서 본 대로, 실패한 트랜잭션은 롤백 전용이고 영속성 컨텍스트에는 낡은 엔티티가 남아 있습니다. 그래서 재시도는 **트랜잭션 바깥에서, 새 트랜잭션으로** 해야 합니다.

```java
public void decreaseWithRetry(Long id, int qty) {       // 트랜잭션 없음
    for (int i = 0; i < 3; i++) {
        try {
            stockService.decrease(id, qty);              // 다른 빈의 @Transactional 메서드
            return;
        } catch (ObjectOptimisticLockingFailureException e) {
            // 다음 시도는 새 트랜잭션, 새 영속성 컨텍스트에서 다시 읽는다
        }
    }
    throw new IllegalStateException("재고 차감 재시도 초과");
}
```

`@Transactional` 메서드 안에서 예외를 잡고 같은 메서드 안에서 다시 시도하면, 같은 영속성 컨텍스트가 1차 캐시에서 낡은 값을 돌려주고 트랜잭션도 이미 롤백 전용이라 성공할 수 없습니다. 스프링 리트라이 같은 도구를 쓸 때도 재시도 경계가 트랜잭션 경계 **바깥**에 있는지 확인해야 합니다.

### 낙관적 락이 맞는 곳

충돌이 **드문** 곳입니다. 동시에 같은 행을 고치는 일이 잦으면 대부분이 실패하고 재시도하느라 오히려 느려집니다. 인기 상품 하나에 주문이 몰리는 재고 차감은 낙관적 락만으로 버티기 어려운 대표적인 경우입니다.

## 방법 2: 비관적 락 (SELECT ... FOR UPDATE)

"충돌은 일어난다. 미리 줄을 세우자"는 방식입니다. 읽을 때 데이터베이스 행 락을 겁니다.

```java
public interface ProductRepository extends JpaRepository<Product, Long> {
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select p from Product p where p.id = :id")
    Optional<Product> findByIdForUpdate(@Param("id") Long id);
}
```

이 조회는 대부분의 데이터베이스에서 `SELECT ... FOR UPDATE`가 됩니다. 먼저 락을 잡은 트랜잭션이 커밋하거나 롤백할 때까지, 같은 행에 락을 걸려는 다른 트랜잭션은 **기다립니다.** 위 표에서 B는 2번에서 멈췄다가 A가 커밋한 뒤 9를 읽고 8로 저장합니다.

알아 둘 것이 몇 가지 있습니다.

- **트랜잭션 안에서만** 의미가 있습니다. 락은 트랜잭션이 끝날 때 풀립니다. 트랜잭션 없이 부르면 예외가 나거나 락이 바로 풀립니다.
- **락을 쥔 시간 = 다른 요청이 기다리는 시간**입니다. 락을 잡은 뒤 외부 API를 부르면 그동안 같은 행을 쓰려는 모든 요청이 줄을 섭니다. 락 구간은 짧게 둡니다.
- **기다리는 시간에 상한을 둡니다.** `@QueryHints(@QueryHint(name = "jakarta.persistence.lock.timeout", value = "3000"))`처럼 줄 수 있지만, 데이터베이스마다 지원 방식이 달라 실제로 적용되는지 확인해야 합니다. 상한이 없으면 요청 스레드와 커넥션이 함께 묶입니다.
- **일반 조회는 막지 않습니다.** MVCC를 쓰는 데이터베이스에서는 락을 걸지 않는 평범한 SELECT는 기다리지 않고 커밋 전 값을 읽습니다. 그 값으로 판단해 쓰는 코드가 있다면 그 조회에도 락이 필요합니다.

### 데드락

여러 행에 락을 걸면 데드락이 생길 수 있습니다. A는 상품 1 → 2 순서로, B는 2 → 1 순서로 잠그면 서로를 기다립니다. 데이터베이스가 한쪽을 실패시키며 풀어 주지만, 애플리케이션은 예외를 받습니다.

기본 대책은 **항상 같은 순서로 잠그는 것**입니다. 장바구니의 여러 상품 재고를 줄인다면 상품 ID 순으로 정렬해서 잠급니다.

## 방법 3: 조건부 UPDATE 한 문장

재고 차감처럼 연산이 단순하면 읽지 않고 **데이터베이스에서 바로** 계산하는 방법이 가장 짧습니다.

```java
@Modifying
@Query("update Product p set p.stock = p.stock - :qty where p.id = :id and p.stock >= :qty")
int decrease(@Param("id") Long id, @Param("qty") int qty);
```

UPDATE 한 문장은 데이터베이스가 행 단위로 원자적으로 처리합니다. 반환값이 0이면 재고가 모자란 것입니다. 갱신 분실도, 재시도도, 긴 락도 없습니다.

대신 JPA의 도움을 받지 못합니다.

- **영속성 컨텍스트를 거치지 않습니다.** 같은 트랜잭션에서 이미 읽어 둔 `Product`는 옛 재고를 그대로 들고 있습니다. `@Modifying(clearAutomatically = true)`로 비우거나, 이후에 다시 읽습니다.
- **`@Version`을 올리지 않습니다.** 같은 엔티티를 다른 곳에서 낙관적 락으로 다룬다면, 쿼리에 `version = version + 1`을 직접 넣어야 충돌 감지가 유지됩니다.
- 엔티티의 검증 로직이나 콜백이 실행되지 않습니다. 규칙이 엔티티 메서드에 있다면 쿼리의 조건에 같은 규칙을 옮겨 적어야 합니다.

## 중복을 막을 때는 유니크 제약

"쿠폰은 한 사람이 한 번만", "같은 주문 번호로 결제는 한 번만" 같은 규칙은 락보다 **유니크 제약**이 정확합니다.

"이미 있는지 조회하고 없으면 저장"은 두 요청이 동시에 조회하면 둘 다 "없다"를 봅니다. 그 사이를 락으로 막으려면 없는 행을 잠가야 해서 어렵습니다. 반면 `(user_id, coupon_id)`에 유니크 제약을 두면 두 번째 INSERT는 데이터베이스가 거절합니다. 애플리케이션은 그 예외(스프링에서는 `DataIntegrityViolationException`)를 "이미 사용함"으로 바꿔 응답하면 됩니다.

주의할 점이 하나 있습니다. JPA는 INSERT를 **플러시할 때** 보내므로, `save()` 직후가 아니라 커밋 때 예외가 날 수 있습니다. 그 자리에서 처리하고 싶다면 `saveAndFlush()`를 씁니다.

## synchronized로는 안 된다

자바의 `synchronized`로 메서드를 감싸면 될 것 같지만, 두 가지 이유로 막지 못합니다.

- **서버가 둘 이상이면** 각 서버의 락은 서로를 모릅니다.
- 서버가 하나여도 `@Transactional`은 프록시가 메서드 **바깥**에서 커밋합니다. `synchronized` 블록을 빠져나간 뒤 커밋 전 틈에 다음 스레드가 들어와 커밋 전 값을 읽습니다.

여러 서버에 걸친 데이터베이스 바깥의 자원을 맞춰야 하면 Redis 같은 저장소의 분산 락을 쓰기도 합니다. 다만 데이터가 같은 데이터베이스에 있다면, 위의 세 가지 방법이 더 단순하고 정확한 경우가 많습니다.

## 고르는 기준

| 상황 | 먼저 볼 방법 |
|---|---|
| 충돌이 드물고, 충돌하면 사용자가 다시 하면 된다 (관리 화면 수정 등) | 낙관적 락 |
| 충돌이 잦고, 반드시 순서대로 처리돼야 한다 | 비관적 락 (짧은 락 구간, 타임아웃) |
| 연산이 숫자 증감처럼 단순하다 | 조건부 UPDATE 한 문장 |
| "한 번만"을 보장해야 한다 | 유니크 제약 |

한 시스템 안에서도 섞어 씁니다. 상품 정보 수정은 낙관적 락으로, 재고 차감은 조건부 UPDATE로, 쿠폰 사용은 유니크 제약으로 막는 식입니다.

## 정리

- 읽고 → 고치고 → 저장하는 코드는 동시에 실행되면 **갱신 분실**이 납니다. 기본 격리 수준은 대개 막아 주지 않습니다.
- **낙관적 락**(`@Version`)은 쓸 때 버전을 조건으로 붙여 충돌을 감지합니다. 재시도는 **새 트랜잭션**으로, 트랜잭션 바깥에서 합니다.
- **비관적 락**(`PESSIMISTIC_WRITE`)은 행을 잠가 줄을 세웁니다. 락 구간은 짧게, 타임아웃을 두고, 여러 행은 같은 순서로 잠급니다.
- **조건부 UPDATE**는 단순한 증감에 가장 짧은 답이지만 영속성 컨텍스트와 `@Version`을 건너뜁니다.
- **"한 번만"은 유니크 제약**이 정확합니다. `synchronized`는 트랜잭션 커밋과 여러 서버 앞에서 무력합니다.

다음 글에서는 엔티티끼리의 관계, **연관관계 매핑**을 깊게 봅니다.

짧은 메모는 [TIL](https://github.com/itlab0816/til/blob/main/jpa/locking-concurrency.md)에 남겨 두었습니다.
