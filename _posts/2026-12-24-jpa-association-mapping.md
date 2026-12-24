---
title: "JPA 심화 4: 연관관계 매핑, 방향과 주인과 생명주기"
categories: [Backend, Database]
tags: [jpa, hibernate, association, mappedby, cascade, orphan-removal]
date: 2026-12-24 21:00:02 +0900
---

[JPA 심화 3](/posts/jpa-locking-concurrency/)까지는 엔티티 하나를 다뤘습니다. 실제 모델은 엔티티끼리 이어져 있습니다. 주문에는 주문 항목이 있고, 주문 항목은 상품을 가리킵니다. 테이블에서는 외래 키 하나로 끝나는 관계가, 객체에서는 **방향**, **주인**, **로딩 시점**, **생명주기**라는 네 가지 질문이 됩니다. 이것을 정하지 않고 어노테이션부터 붙이면 쓸데없는 UPDATE, 예상 못 한 삭제, 끝없는 직렬화 같은 문제가 생깁니다.

## 테이블은 방향이 없고, 객체는 있다

테이블에서 `order_item.order_id`라는 외래 키 하나는 양쪽으로 다 쓸 수 있습니다. 주문 항목에서 주문을 찾을 수도, 주문으로 항목을 찾을 수도 있습니다.

객체는 다릅니다. `OrderItem`이 `Order`를 필드로 가지면 항목에서 주문으로만 갈 수 있습니다. 반대로도 가려면 `Order`에 `List<OrderItem>`을 **따로** 둬야 합니다. 이것이 양방향 연관관계이고, 실제로는 **단방향 두 개**입니다.

그러면 질문이 생깁니다. 외래 키는 하나인데 객체에서 가리키는 필드는 둘입니다. 둘이 다르면 어느 쪽을 믿고 외래 키를 써야 할까요?

## 연관관계의 주인

JPA의 답은 "**한쪽만 외래 키를 관리한다**"입니다. 그쪽을 연관관계의 **주인**이라고 부릅니다.

```java
@Entity
public class OrderItem {
    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "order_id")
    private Order order;              // 주인: 이 값으로 order_id를 쓴다
}

@Entity
public class Order {
    @OneToMany(mappedBy = "order")
    private List<OrderItem> items = new ArrayList<>();   // 읽기 전용 거울
}
```

- **외래 키가 있는 테이블의 엔티티**가 주인입니다. 일대다에서는 언제나 "다" 쪽(`OrderItem`)입니다.
- 주인이 아닌 쪽은 `mappedBy`로 "저쪽 필드가 주인"이라고 밝힙니다.
- **주인이 아닌 쪽의 값은 저장에 쓰이지 않습니다.** `order.getItems().add(item)`만 하고 `item.setOrder(order)`를 하지 않으면 `order_id`는 비어서 저장됩니다.

### 양쪽을 함께 맞추는 메서드

그렇다고 주인 쪽만 고치면, 같은 트랜잭션 안에서 `order.getItems()`를 읽을 때 방금 추가한 항목이 보이지 않습니다. 데이터베이스가 아니라 메모리의 컬렉션을 읽기 때문입니다. 그래서 양쪽을 한 번에 맞추는 메서드를 한쪽에 둡니다.

```java
public class Order {
    public void addItem(OrderItem item) {
        items.add(item);
        item.assignOrder(this);
    }
}
```

밖에서는 이 메서드만 쓰게 하고, 컬렉션을 그대로 내주는 getter와 setter는 두지 않는 편이 안전합니다.

## 단방향부터 시작한다

양방향은 편하지만 맞춰야 할 곳이 둘이 됩니다. 기본은 **주인 쪽 단방향(`@ManyToOne`)만** 두고, 반대 방향 탐색이 정말 필요할 때 `mappedBy` 쪽을 추가하는 것이 단순합니다. 반대 방향 조회는 리포지토리 쿼리(`findByOrderId`)로도 할 수 있습니다.

### 일대다 단방향은 피한다

반대로 "다" 쪽에는 아무것도 두지 않고 "일" 쪽에서만 컬렉션을 갖는 매핑도 가능합니다.

```java
@OneToMany
@JoinColumn(name = "order_id")
private List<OrderItem> items;
```

문제는 외래 키가 **상대 테이블**에 있다는 점입니다. 하이버네이트는 `order_item`을 INSERT한 뒤, `order_id`를 채우려고 **UPDATE를 한 번 더** 보냅니다. 항목이 10개면 UPDATE가 10번 더 나갑니다. `@JoinColumn`을 빼면 아예 **조인 테이블**을 만듭니다. 일대다가 필요하면 `@ManyToOne` + `mappedBy` 양방향으로 바꾸는 것이 보통 낫습니다.

## 로딩 시점: 기본값을 믿지 않는다

| 매핑 | 기본 fetch |
|---|---|
| `@ManyToOne`, `@OneToOne` | **EAGER** |
| `@OneToMany`, `@ManyToMany` | LAZY |

"하나를 가리키는" 매핑의 기본값이 즉시 로딩입니다. 즉시 로딩은 [JPA 심화 1](/posts/jpa-query-performance/)에서 본 N+1을 숨겨서 만듭니다. JPQL로 주문 항목 100건을 조회하면, 쿼리는 주문을 모르니 항목만 가져오고, 그다음 EAGER를 채우려고 주문을 하나씩 다시 조회합니다.

그래서 **모든 연관관계를 `LAZY`로 두고**, 함께 필요할 때 페치 조인이나 `@EntityGraph`로 그 쿼리에서만 같이 가져오는 것을 기본으로 삼습니다.

### 일대일 반대편은 LAZY가 안 듣는다

`@OneToOne` 양방향에서 **주인이 아닌 쪽**(`mappedBy` 쪽)은 `LAZY`를 줘도 즉시 로딩됩니다. 하이버네이트는 지연 로딩 자리에 프록시를 넣는데, 외래 키가 상대 테이블에 있어서 "상대가 있는지"를 조회하기 전에는 프록시를 넣을지 `null`을 넣을지 알 수 없기 때문입니다. 바이트코드 향상 같은 별도 설정 없이는 피하기 어렵습니다.

일대일이 필요하면 **자주 조회하는 쪽에 외래 키**를 두고, 반대 방향은 꼭 필요할 때만 매핑합니다.

### 외래 키만 필요할 때

항목을 만들 때 상품 엔티티가 필요하지만 상품의 내용은 쓰지 않는다면, 조회 대신 **참조**만 가져올 수 있습니다.

```java
Product ref = productRepository.getReferenceById(productId);   // SELECT 없이 프록시
item.assignProduct(ref);                                        // product_id만 쓰인다
```

존재하지 않는 ID면 나중에 프록시를 초기화할 때 예외가 나거나 외래 키 제약에 걸리므로, ID를 믿을 수 있는 곳에서 씁니다.

## 생명주기: cascade와 orphanRemoval

`cascade`는 "부모에게 한 일을 자식에게도 한다"입니다. `CascadeType.PERSIST`면 주문을 저장할 때 항목도 저장하고, `REMOVE`면 주문을 지울 때 항목도 지웁니다. `orphanRemoval = true`는 컬렉션에서 **빠진** 자식을 지웁니다.

```java
@OneToMany(mappedBy = "order", cascade = CascadeType.ALL, orphanRemoval = true)
private List<OrderItem> items = new ArrayList<>();
```

이 설정이 맞는 조건은 하나입니다. **자식의 생명주기를 부모가 온전히 소유할 때**입니다. 주문 항목은 주문 없이 존재하지 않고, 다른 주문이 같은 항목을 가리키지 않습니다. 이런 묶음을 도메인 주도 설계에서는 애그리거트라고 부릅니다.

반대로 다음은 위험합니다.

- **`@ManyToOne`에 `REMOVE`.** 항목 하나를 지울 때 그 항목이 가리키는 **상품**을 지우려 합니다. 다른 항목이 같은 상품을 가리키면 외래 키 오류가 나고, 아니면 상품이 실제로 사라집니다.
- **여러 부모가 공유하는 자식에 cascade.** 한 부모의 삭제가 다른 부모의 데이터를 지웁니다.

### 컬렉션을 갈아 끼우지 않는다

`orphanRemoval`을 둔 컬렉션은 **같은 컬렉션 객체를 고쳐야** 합니다.

```java
order.setItems(newItems);        // 예외: 하이버네이트가 추적하던 컬렉션이 사라짐
order.getItems().clear();        // 옛 항목은 고아가 되어 삭제
order.getItems().addAll(newItems);
```

하이버네이트는 영속 상태 엔티티의 컬렉션을 자신의 컬렉션 구현으로 바꿔 끼우고 변경을 추적합니다. 새 리스트로 바꿔 버리면 무엇이 빠졌는지 알 수 없어 "더 이상 참조되지 않는 컬렉션"이라는 예외를 냅니다.

## 다대다는 연결 엔티티로

`@ManyToMany`는 조인 테이블을 자동으로 만들어 주지만, 실무에서는 대개 **연결 엔티티**로 풉니다.

- 조인 테이블에 **컬럼을 더할 수 없습니다.** "언제 담았는지", "몇 개인지" 같은 정보는 거의 반드시 생깁니다.
- 하이버네이트에서 `List`로 매핑한 다대다는 요소 하나를 빼면 해당 행을 **전부 지우고 다시 넣는** 경우가 있습니다.

```java
@Entity
public class CourseEnrollment {        // 학생 ↔ 강의
    @ManyToOne(fetch = LAZY) Student student;
    @ManyToOne(fetch = LAZY) Course course;
    LocalDateTime enrolledAt;
}
```

다대다를 일대다 + 다대일 두 개로 나누면, 앞에서 정한 규칙(주인, LAZY, cascade)을 그대로 적용할 수 있습니다.

## 양방향의 부작용

양방향 연관관계는 객체 그래프에 **순환**을 만듭니다. 이 순환을 끝까지 따라가는 코드는 멈추지 않습니다.

- **`toString()`**: 롬복의 `@ToString`이나 `@Data`를 양방향 엔티티에 붙이면 주문 → 항목 → 주문 → … 으로 `StackOverflowError`가 나고, 그 전에 지연 로딩을 줄줄이 일으킵니다. 연관 필드는 제외합니다.
- **JSON 직렬화**: 엔티티를 그대로 응답으로 내보내면 같은 순환이 생기고, 트랜잭션 밖이면 지연 로딩 예외가 납니다. 응답은 **DTO로** 만듭니다.
- **`equals()`/`hashCode()`**: 연관 필드를 포함하면 비교 한 번에 그래프 전체를 읽습니다.

### equals와 hashCode

엔티티의 `equals()`/`hashCode()`도 함정이 있습니다.

- 자동 생성 ID로 비교하면, 저장 전에는 ID가 `null`이라 서로 다른 새 엔티티가 같다고 나오거나, `HashSet`에 넣은 뒤 저장되며 ID가 생기면 `hashCode`가 바뀌어 **Set에서 못 찾습니다.**
- 지연 로딩 프록시는 실제 클래스의 **하위 클래스**입니다. `getClass() != o.getClass()`로 비교하면 같은 엔티티의 프록시와 원본이 다르다고 나옵니다.

흔히 쓰는 방법은 변하지 않는 **비즈니스 키**(주문 번호 등)로 비교하거나, ID로 비교하되 `hashCode`는 클래스 기준의 고정값을 돌려주고 ID가 `null`이면 같지 않다고 보는 것입니다. 필드는 직접 접근 대신 getter로 읽어야 프록시에서도 값이 채워집니다.

## 연관관계를 아예 두지 않는 선택

모든 관계를 객체 참조로 만들 필요는 없습니다. 주문이 회원을 가리킬 때, 주문 화면에서 회원 이름을 쓰지 않는다면 `Long memberId`만 두는 것도 방법입니다.

- 경계가 분명해집니다. 주문 코드가 회원 엔티티의 생명주기나 로딩에 묶이지 않습니다.
- 대신 함께 조회할 때 조인을 쿼리로 직접 써야 합니다.

같은 애그리거트 안은 객체 참조로, 애그리거트 사이는 ID로 잇는 것이 한 가지 기준이 됩니다.

## 정리

- 양방향은 **단방향 두 개**입니다. 외래 키는 **주인**(외래 키가 있는 쪽, 일대다의 "다")만 씁니다. `mappedBy` 쪽은 읽기 전용입니다.
- 양쪽을 맞추는 **편의 메서드**를 두고, 기본은 **`@ManyToOne` 단방향**으로 시작합니다. 일대다 단방향은 추가 UPDATE가 나갑니다.
- `@ManyToOne`·`@OneToOne`의 기본값은 EAGER입니다. **전부 LAZY**로 두고 필요한 쿼리에서 함께 가져옵니다. 일대일 반대편은 LAZY가 듣지 않습니다.
- **cascade·orphanRemoval**은 부모가 자식의 생명주기를 온전히 가질 때만 씁니다. `@ManyToOne`에 `REMOVE`는 쓰지 않고, 컬렉션은 갈아 끼우지 않고 고칩니다.
- 다대다는 **연결 엔티티**로 풉니다.
- 양방향의 순환은 `toString`, JSON, `equals`에서 터집니다. 응답은 DTO로, `equals`는 비즈니스 키나 고정 `hashCode`로.

다음 글은 시리즈의 마지막으로, 수만 건 이상을 한 번에 저장하고 고치는 **대량 처리**를 다룹니다.

짧은 메모는 [TIL](https://github.com/itlab0816/til/blob/main/jpa/association-mapping.md)에 남겨 두었습니다.
