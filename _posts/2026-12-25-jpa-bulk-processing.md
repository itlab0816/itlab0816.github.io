---
title: "JPA 심화 5: 대량 처리, 수만 건을 저장하고 고칠 때"
categories: [Backend, Database]
tags: [jpa, hibernate, batch, bulk-update, keyset-pagination, jdbc]
date: 2026-12-25 21:00:05 +0900
---

[JPA 심화 4](/posts/jpa-association-mapping/)까지는 요청 하나가 엔티티 몇 개를 다루는 상황이었습니다. 이번에는 정산, 데이터 이관, 일괄 상태 변경처럼 **수만 건 이상**을 한 번에 다루는 경우입니다. 이때 JPA를 평소처럼 쓰면 메모리가 차오르고, 쿼리가 한 건씩 나가고, 몇 시간짜리 트랜잭션 하나가 실패해 처음부터 다시 돌리게 됩니다. JPA의 편의 기능 대부분이 "엔티티 몇 개"를 전제로 만들어졌기 때문입니다.

## 저장: saveAll을 반복문에 넣으면

```java
@Transactional
public void importAll(List<Row> rows) {          // 10만 건
    for (Row r : rows) {
        orderRepository.save(Order.from(r));
    }
}
```

이 코드에는 문제가 세 겹으로 있습니다.

1. **영속성 컨텍스트가 계속 커집니다.** 저장한 엔티티 10만 개가 1차 캐시에 남고, 변경 감지를 위한 스냅샷도 같이 남습니다. 플러시할 때마다 그 전부를 훑습니다. 처리 속도가 갈수록 느려지다가 메모리가 부족해질 수 있습니다.
2. **INSERT가 한 건씩 나갑니다.** 데이터베이스 왕복이 10만 번입니다.
3. **트랜잭션이 하나입니다.** 9만 건째에서 실패하면 전부 롤백되고, 다시 처음부터입니다.

하나씩 풉니다.

### 주기적으로 flush와 clear

일정 건수마다 영속성 컨텍스트를 비웁니다.

```java
for (int i = 0; i < rows.size(); i++) {
    em.persist(Order.from(rows.get(i)));
    if ((i + 1) % 500 == 0) {
        em.flush();     // 쌓인 INSERT를 데이터베이스로
        em.clear();     // 1차 캐시와 스냅샷을 비운다
    }
}
```

`clear()` 이후에는 그전 엔티티가 모두 준영속이 됩니다. 그 엔티티를 다시 고쳐도 저장되지 않고, 연관된 엔티티를 이어서 쓰려면 다시 조회하거나 참조(`getReferenceById`)를 가져와야 합니다.

### JDBC 배치

flush 때 INSERT 500개를 한 번에 보내려면 하이버네이트의 JDBC 배치를 켭니다.

```yaml
spring:
  jpa:
    properties:
      hibernate:
        jdbc.batch_size: 500
        order_inserts: true      # 같은 테이블 INSERT끼리 모아서 배치가 끊기지 않게
        order_updates: true
```

여기서 가장 자주 걸리는 함정이 **ID 생성 전략**입니다.

- **`GenerationType.IDENTITY`면 INSERT 배치가 되지 않습니다.** 자동 증가 ID는 INSERT를 실행해야 알 수 있는데, 하이버네이트는 `persist()` 시점에 ID가 필요하므로 그때마다 INSERT를 바로 보냅니다. 설정을 켜도 조용히 한 건씩 나갑니다.
- **`SEQUENCE`** 전략에 `allocationSize`(기본 50)를 두면, 시퀀스를 한 번 읽어 ID 여러 개를 메모리에서 나눠 쓰므로 배치가 됩니다. 시퀀스를 지원하는 데이터베이스라면 이쪽이 맞습니다.
- 시퀀스가 없는 데이터베이스에서 자동 증가 ID를 쓰고 있다면, 대량 INSERT 구간만 **JDBC로 직접**(`JdbcTemplate.batchUpdate`) 쓰는 경우가 많습니다. ID를 애플리케이션에서 만드는 방식(UUID 계열 등)으로 바꾸는 선택지도 있습니다.

드라이버 설정도 봐야 합니다. 예를 들어 MySQL의 Connector/J는 `rewriteBatchedStatements=true`를 줘야 배치 INSERT를 여러 값을 가진 INSERT 한 문장으로 바꿔 보냅니다. 끄면 배치로 묶어도 문장은 한 건씩 실행됩니다.

### 직접 정한 ID와 save()

스프링 데이터 JPA의 `save()`는 엔티티가 새것인지 보고 `persist`와 `merge` 중 하나를 고릅니다. 기본 판단은 "ID가 `null`이면 새것"입니다. 그래서 **ID를 직접 채운** 엔티티를 `save()`하면 새것이 아니라고 보고 `merge`를 부르고, `merge`는 기존 행이 있는지 **SELECT를 먼저** 합니다. 10만 건이면 SELECT도 10만 번입니다.

엔티티가 `Persistable`을 구현해 `isNew()`를 직접 알려 주거나, `@Version` 필드를 래퍼 타입으로 두면(새것이면 `null`) 이 판단을 바로잡을 수 있습니다.

### 트랜잭션은 덩어리로 나눈다

10만 건을 트랜잭션 하나로 처리하면, 그동안 커넥션과 락을 쥐고, 데이터베이스는 롤백에 대비한 기록을 계속 쌓습니다. 실패하면 처음부터입니다.

수천 건 단위의 **덩어리(청크)마다 트랜잭션**을 나누고, 어디까지 끝났는지(마지막으로 처리한 ID 등)를 남겨 두면 실패한 덩어리부터 다시 시작할 수 있습니다. 덩어리 단위 처리, 재시작, 건너뛰기를 직접 만들기 부담스러우면 스프링 배치가 이것을 위한 도구입니다.

덩어리로 나누면 "전부 되거나 전부 안 되거나"가 깨진다는 점은 받아들여야 합니다. 중간까지 반영된 상태가 업무상 괜찮은지, 다시 실행해도 같은 결과가 나오는지(멱등한지)를 함께 설계합니다.

## 수정과 삭제: 벌크 쿼리

"만료일이 지난 쿠폰 전부를 만료 상태로" 같은 일을 엔티티를 하나씩 읽어 고치면, 읽기 N번에 UPDATE N번입니다. 조건이 하나라면 쿼리 한 문장이 맞습니다.

```java
@Modifying(clearAutomatically = true, flushAutomatically = true)
@Query("update Coupon c set c.status = 'EXPIRED' where c.expiresAt < :now and c.status = 'ACTIVE'")
int expire(@Param("now") LocalDateTime now);
```

[JPA 심화 3](/posts/jpa-locking-concurrency/)의 조건부 UPDATE와 같은 성질을 가집니다. 대량일 때 더 크게 드러날 뿐입니다.

- **영속성 컨텍스트를 거치지 않습니다.** 이미 읽어 둔 쿠폰은 옛 상태를 갖고 있습니다. `clearAutomatically`로 쿼리 뒤에 비우고, `flushAutomatically`로 쿼리 전에 쌓인 변경을 먼저 보냅니다. 비우면 그전에 플러시되지 않은 변경은 사라지므로 두 옵션은 같이 생각합니다.
- **cascade, orphanRemoval, 엔티티 콜백이 실행되지 않습니다.** 벌크 DELETE로 부모를 지우면 자식은 지워지지 않고, 외래 키 제약이 있으면 실패합니다. 자식부터 지우는 쿼리를 따로 씁니다.
- **`@Version`을 올리지 않습니다.** 필요하면 쿼리에 직접 넣습니다.
- **한 문장이 너무 크면** 오래 락을 잡고, 복제 지연을 일으킬 수 있습니다. 대상이 수백만 건이면 ID 범위로 나눠 여러 번 실행합니다.

## 읽기: 끝까지 훑을 때

대량 처리는 대개 "많이 읽기"로 시작합니다.

### OFFSET 페이징은 뒤로 갈수록 느리다

`LIMIT 1000 OFFSET 500000`은 데이터베이스가 50만 건을 읽고 버린 뒤 1000건을 줍니다. 페이지가 뒤로 갈수록 느려집니다. 게다가 처리하면서 데이터를 고치면(예: 상태를 바꿔 조건에서 빠지면) 페이지 경계가 밀려 **건너뛰거나 두 번 읽는** 행이 생깁니다.

대신 **마지막으로 읽은 키를 기준으로** 다음을 가져옵니다(키셋 페이징, 또는 no-offset).

```java
@Query("select c from Coupon c where c.id > :lastId order by c.id")
List<Coupon> findNext(@Param("lastId") Long lastId, Pageable limitOnly);   // PageRequest.of(0, 1000)
```

인덱스를 타고 바로 다음 위치부터 읽으므로 깊이와 상관없이 일정하게 빠르고, 처리 중 데이터가 바뀌어도 경계가 밀리지 않습니다. 정렬 키는 유일해야 합니다. 유일하지 않은 컬럼으로 정렬한다면 ID를 두 번째 기준으로 붙입니다.

### 엔티티가 필요 없으면 DTO로

읽어서 파일로 내보내거나 다른 시스템으로 넘기기만 한다면 엔티티로 읽을 이유가 없습니다. [JPA 심화 1](/posts/jpa-query-performance/)의 DTO 조회로 필요한 컬럼만 가져오면, 1차 캐시와 스냅샷에 드는 메모리도 함께 사라집니다.

### 스트리밍과 StatelessSession

결과를 리스트로 한 번에 받지 않고 조금씩 받을 수도 있습니다. 스프링 데이터 JPA는 `Stream<T>`을 반환하는 쿼리를 지원합니다. 다만 트랜잭션 안에서 써야 하고, 다 쓰면 닫아야 하며, 엔티티로 받는다면 영속성 컨텍스트에는 계속 쌓이므로 주기적으로 `clear()`해야 합니다. 드라이버가 실제로 조금씩 가져오게 하는 설정(fetch size 등)도 데이터베이스마다 다릅니다.

하이버네이트의 `StatelessSession`은 1차 캐시도 변경 감지도 없는 세션입니다. 대량 INSERT·UPDATE에서 메모리 걱정이 없는 대신, cascade와 지연 로딩도 없고 바꾼 것은 `update()`로 직접 보내야 합니다. JDBC에 가까운 JPA라고 보면 됩니다.

### IN 절은 나눠서

ID 목록으로 조회할 때 목록을 통째로 `IN`에 넣으면, 데이터베이스에 따라 개수 제한(Oracle은 1000개)에 걸리거나 쿼리가 너무 커집니다. 수백 개 단위로 나눠 조회합니다.

## 언제 JPA를 내려놓나

JPA의 장점은 객체 그래프, 변경 감지, cascade 같은 것들인데, 대량 처리에서는 그것들을 하나씩 끄게 됩니다. 그러고 나면 남는 것이 많지 않습니다.

| 작업 | 먼저 볼 방법 |
|---|---|
| 수천 건 저장, 연관관계·검증 로직이 필요 | JPA + flush/clear + JDBC 배치 |
| 수만 건 이상 단순 INSERT, 자동 증가 ID | `JdbcTemplate.batchUpdate` |
| 조건 하나로 일괄 수정·삭제 | 벌크 쿼리 (범위로 나눠서) |
| 끝까지 훑어 읽기 | 키셋 페이징 + DTO 조회 |
| 재시작이 필요한 정기 작업 | 청크 단위 트랜잭션 (스프링 배치) |

한 프로젝트 안에서 섞어 쓰는 것이 자연스럽습니다. 평소 요청은 JPA로, 대량 구간만 JDBC나 벌크 쿼리로 처리하되 같은 트랜잭션 관리자 아래에 두면 됩니다.

## 정리

- 반복문 저장은 **영속성 컨텍스트가 커지고**, INSERT가 한 건씩 나가고, 트랜잭션 하나에 전부가 걸립니다.
- 일정 건수마다 **flush·clear**, **`jdbc.batch_size`와 `order_inserts`**, 드라이버의 배치 설정을 함께 봅니다. **IDENTITY 전략은 INSERT 배치가 되지 않습니다.**
- 직접 정한 ID로 `save()`하면 **merge가 SELECT를 먼저** 합니다. `Persistable`로 바로잡습니다.
- 트랜잭션은 **청크로 나누고** 진행 위치를 남겨, 실패한 곳부터 다시 시작할 수 있게 합니다.
- **벌크 쿼리**는 영속성 컨텍스트, cascade, `@Version`을 모두 건너뜁니다. 너무 크면 범위로 나눕니다.
- 끝까지 읽을 때는 **OFFSET 대신 키셋 페이징**, 엔티티 대신 **DTO**를 씁니다.

이 글로 JPA 심화 시리즈를 마칩니다. 조회 성능, 트랜잭션, 동시성, 연관관계, 대량 처리를 차례로 봤습니다. 다섯 편 모두 결국 같은 질문으로 돌아갑니다. **지금 이 엔티티는 영속성 컨텍스트 안에 있는가, 그리고 그 컨텍스트는 언제 데이터베이스와 맞춰지는가.**

짧은 메모는 [TIL](https://github.com/itlab0816/til/blob/main/jpa/bulk-processing.md)에 남겨 두었습니다.
