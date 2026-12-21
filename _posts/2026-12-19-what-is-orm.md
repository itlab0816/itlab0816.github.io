---
title: "ORM 이론 정리: 객체와 테이블 사이에서 무슨 일이 일어나나"
categories: [Backend, Database]
tags: [orm, jpa, hibernate, spring-data-jpa, mybatis, persistence-context, n-plus-one]
date: 2026-12-19 21:00:06 +0900
---

ORM을 쓰면 SQL을 덜 쓰게 됩니다. 그런데 SQL이 사라진 것은 아닙니다. 누가, 언제, 어떤 SQL을 만드는지가 바뀐 것입니다. 이 글은 ORM이 왜 생겼고, 안에서 무엇을 하며, 어디서 자주 걸려 넘어지는지를 이론 중심으로 정리합니다. 예시는 자바의 JPA(Hibernate)로 듭니다.

## 한 문장으로

> ORM(Object-Relational Mapping)은 **객체와 관계형 테이블 사이의 변환을 대신해 주는 도구**입니다.

애플리케이션은 객체로 생각하고, 데이터베이스는 테이블로 생각합니다. ORM은 그 사이에서 통역을 맡습니다. 개발자가 객체를 저장하고 꺼내고 고치면, ORM이 그에 맞는 SQL을 만들어 실행합니다.

## 왜 필요한가: 객체와 테이블은 생각이 다르다

객체 모델과 관계형 모델은 같은 데이터를 다르게 표현합니다. 이 차이를 **패러다임 불일치**(object-relational impedance mismatch)라고 부릅니다. 대표적인 차이는 다섯 가지입니다.

| 차이 | 객체 | 테이블 |
|---|---|---|
| 세분성 | 회원 안에 주소 객체를 따로 둘 수 있다 | 주소는 회원 테이블의 컬럼 몇 개 |
| 상속 | 클래스 상속이 있다 | 상속이 없다. 테이블 설계로 흉내 낸다 |
| 같음 | `==`(같은 인스턴스), `equals`(같은 값) | 기본 키가 같으면 같은 행 |
| 연관 | 참조. 한쪽 방향으로만 따라간다 | 외래 키. 조인하면 양쪽 어디서든 찾는다 |
| 탐색 | `order.getMember().getTeam()`처럼 자유롭게 | 어디까지 조인할지 SQL을 쓸 때 정해진다 |

ORM이 없으면 이 차이를 개발자가 매번 메웁니다. 조회 결과를 한 컬럼씩 꺼내 객체에 담고, 객체를 저장할 때는 필드를 하나씩 SQL 파라미터에 넣습니다. 필드가 하나 늘면 SELECT, INSERT, UPDATE와 매핑 코드를 다 고쳐야 합니다.

```java
// ORM 없이: 매핑을 손으로 한다
Member m = new Member();
m.setId(rs.getLong("id"));
m.setName(rs.getString("name"));
m.setTeamId(rs.getLong("team_id")); // 참조가 아니라 키를 들고 있다
```

마지막 줄이 중요합니다. 손으로 매핑하면 객체가 `Team` 객체 대신 `teamId`라는 숫자를 들게 되기 쉽습니다. 그러면 객체 모델이 테이블 모양을 따라가고, 객체로 설계한 의미가 흐려집니다. ORM은 이 변환을 맡아서 **객체는 객체답게, 테이블은 테이블답게** 둘 수 있게 해 줍니다.

## 매핑: 무엇을 무엇에 대응시키나

ORM에 알려 주는 것은 대응 관계입니다. JPA에서는 애노테이션으로 적습니다.

```java
@Entity
public class Member {
    @Id @GeneratedValue
    private Long id;

    private String name;

    @Embedded
    private Address address;          // 세분성: 객체로 두고 컬럼으로 저장

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "team_id")
    private Team team;                // 연관: 키가 아니라 참조
}
```

- `@Entity`: 이 클래스가 테이블과 대응합니다.
- `@Id`: 기본 키입니다. ORM은 이 값으로 객체의 같음을 판단합니다.
- `@Embedded`: 주소를 별도 객체로 두되 같은 테이블의 컬럼으로 저장합니다.
- `@ManyToOne` + `@JoinColumn`: 객체는 `Team`을 참조하고, 테이블에는 `team_id` 외래 키로 남습니다.

상속도 매핑 전략으로 풉니다. 한 테이블에 모으거나(SINGLE_TABLE), 부모·자식 테이블로 나누어 조인하거나(JOINED), 자식마다 테이블을 두는(TABLE_PER_CLASS) 방법이 있습니다.

## 영속성 컨텍스트: ORM의 작업대

JPA를 이해하는 핵심은 **영속성 컨텍스트**(persistence context)입니다. 엔티티를 담아 두는 작업 공간이고, 보통 트랜잭션 하나와 수명을 같이 합니다. ORM의 편리한 기능 대부분이 여기서 나옵니다.

![영속성 컨텍스트의 1차 캐시와 쓰기 지연 SQL](/assets/img/posts/what-is-orm/persistence-context-light.svg){: .light w="1200" h="560" }
![영속성 컨텍스트의 1차 캐시와 쓰기 지연 SQL](/assets/img/posts/what-is-orm/persistence-context-dark.svg){: .dark w="1200" h="560" }

### 1차 캐시와 같음 보장

한 영속성 컨텍스트 안에서 같은 키로 두 번 조회하면, 두 번째는 데이터베이스에 가지 않고 담아 둔 객체를 돌려줍니다.

```java
Member a = em.find(Member.class, 1L); // SELECT
Member b = em.find(Member.class, 1L); // SQL 없음
assert a == b;                         // 같은 인스턴스
```

그래서 같은 트랜잭션 안에서는 "같은 행 = 같은 객체"가 보장됩니다. 객체의 `==`와 테이블의 기본 키가 여기서 맞춰집니다.

### 쓰기 지연

`persist()`를 불러도 INSERT가 바로 나가지 않습니다. SQL을 모아 두었다가 **플러시**(flush) 때 보냅니다. 플러시는 보통 트랜잭션 커밋 직전, 그리고 JPQL 쿼리를 실행하기 직전에 일어납니다. 쿼리 결과에 아직 안 보낸 변경이 빠지지 않게 하려는 것입니다.

### 변경 감지

조회한 엔티티의 값을 바꾸기만 하면 UPDATE가 나갑니다. `save()` 같은 호출이 필요 없습니다.

```java
@Transactional
public void rename(Long id, String name) {
    Member m = em.find(Member.class, id); // 조회 시점 값을 스냅샷으로 보관
    m.setName(name);
}                                         // 플러시 때 스냅샷과 비교 → UPDATE
```

영속성 컨텍스트는 엔티티를 처음 담을 때 그 상태를 스냅샷으로 남깁니다. 플러시 때 지금 값과 비교해 달라진 엔티티에 UPDATE를 만듭니다. 이것이 **변경 감지**(dirty checking)입니다.

### 엔티티의 네 가지 상태

| 상태 | 뜻 | 변경 감지 |
|---|---|---|
| 비영속 (new) | `new`로 만들기만 한 객체 | 안 됨 |
| 영속 (managed) | 영속성 컨텍스트가 관리 중 | 됨 |
| 준영속 (detached) | 관리받다가 떨어져 나옴. 컨텍스트가 닫혔거나 분리됨 | 안 됨 |
| 삭제 (removed) | 삭제 예약됨. 플러시 때 DELETE | - |

![엔티티 상태 전이](/assets/img/posts/what-is-orm/entity-states-light.svg){: .light w="1200" h="520" }
![엔티티 상태 전이](/assets/img/posts/what-is-orm/entity-states-dark.svg){: .dark w="1200" h="520" }

"값을 바꿨는데 저장이 안 된다"는 문제는 대개 준영속 객체를 고친 경우입니다. 트랜잭션이 끝난 뒤 받은 객체는 더 이상 관리 대상이 아닙니다.

## 연관관계: 방향과 주인

테이블의 외래 키는 방향이 없지만, 객체의 참조는 방향이 있습니다. 회원이 팀을 참조하고 팀도 회원 목록을 참조하면, 객체 쪽에서는 참조가 둘입니다. 그런데 테이블에서 이 관계를 나타내는 외래 키는 `member.team_id` 하나뿐입니다.

그래서 양방향일 때는 둘 중 하나를 **연관관계의 주인**으로 정합니다. 주인만 외래 키를 바꿀 수 있고, 반대쪽은 읽기 전용입니다. 주인은 **외래 키가 있는 쪽**, 보통 `@ManyToOne` 쪽으로 정합니다.

```java
@Entity
public class Team {
    @OneToMany(mappedBy = "team")  // 주인이 아님: 읽기만
    private List<Member> members = new ArrayList<>();
}
```

`team.getMembers().add(member)`만 하고 `member.setTeam(team)`을 빼먹으면 외래 키는 바뀌지 않습니다. 양쪽을 같이 맞추는 편의 메서드를 두는 이유입니다.

## 언제 가져올까: 지연 로딩과 즉시 로딩

연관된 객체를 언제 조회할지는 두 가지입니다.

- **즉시 로딩**(EAGER): 엔티티를 조회할 때 연관 객체도 함께 가져옵니다.
- **지연 로딩**(LAZY): 처음에는 **프록시**(가짜 객체)를 넣어 두고, 실제로 값을 쓸 때 조회합니다.

JPA의 기본값은 `@ManyToOne`과 `@OneToOne`이 즉시, `@OneToMany`와 `@ManyToMany`가 지연입니다. 즉시 로딩은 예상하지 못한 조인이나 추가 쿼리를 만들기 쉬워서, **모두 지연으로 두고 필요한 곳에서만 함께 가져오는** 방식이 일반적으로 권장됩니다.

## 조회하는 방법

키 하나로 찾는 것 말고는 쿼리가 필요합니다. JPA에서 쓰는 방법은 이렇습니다.

| 방법 | 특징 |
|---|---|
| `em.find` | 키로 한 건. 1차 캐시를 먼저 본다 |
| JPQL | 테이블이 아니라 **엔티티와 필드**를 대상으로 쓰는 쿼리 언어 |
| Criteria / QueryDSL | 코드로 쿼리를 조립. 컴파일 시점에 오타를 잡는다 |
| 네이티브 SQL | 데이터베이스 전용 기능이나 복잡한 조회에 직접 SQL |
| Spring Data 메서드 이름 | `findByName`처럼 이름에서 쿼리를 만든다 |

## 자주 걸려 넘어지는 곳

ORM의 문제 대부분은 "SQL이 안 보인다"에서 시작합니다. 대표적인 것들입니다.

### N+1 문제

회원 목록을 조회하고 각 회원의 팀 이름을 출력한다고 해 보겠습니다.

```java
List<Member> members = em.createQuery("select m from Member m", Member.class)
                         .getResultList();      // 1번: 회원 목록
for (Member m : members) {
    m.getTeam().getName();                      // 회원마다 팀 조회: N번
}
```

목록 한 번에 회원 수만큼 추가 쿼리가 나갑니다. 지연 로딩이든 즉시 로딩이든 생길 수 있습니다. 해결 방법은 **필요한 것을 한 번에 가져오도록** 알려 주는 것입니다.

- **페치 조인**: `select m from Member m join fetch m.team` — 한 쿼리로 함께 가져옵니다.
- **`@EntityGraph`**: 애노테이션으로 함께 가져올 연관을 지정합니다.
- **배치 크기**: `hibernate.default_batch_fetch_size`를 두면 N번 대신 `IN (...)`으로 묶어 몇 번에 가져옵니다.

![N+1, 페치 조인, 배치 크기의 쿼리 수 비교](/assets/img/posts/what-is-orm/n-plus-one-light.svg){: .light w="1200" h="600" }
![N+1, 페치 조인, 배치 크기의 쿼리 수 비교](/assets/img/posts/what-is-orm/n-plus-one-dark.svg){: .dark w="1200" h="600" }

### 컬렉션 페치 조인과 페이징

`@OneToMany` 컬렉션을 페치 조인하면 조인 결과 행이 늘어납니다. 팀 하나에 회원이 셋이면 행이 셋입니다. 이 상태로 페이징을 걸면 데이터베이스에서 자를 수가 없어서, Hibernate는 경고를 남기고 **전부 메모리에 올린 뒤** 자릅니다. 데이터가 많으면 위험합니다. 컬렉션은 페치 조인 대신 배치 크기로 가져오는 방법을 씁니다.

### 트랜잭션 밖의 지연 로딩

지연 로딩은 영속성 컨텍스트가 살아 있을 때만 동작합니다. 트랜잭션이 끝난 뒤 화면이나 응답을 만들면서 프록시를 건드리면 예외(`LazyInitializationException`)가 납니다.

스프링 부트는 기본으로 **OSIV**(Open Session In View)를 켜 둡니다. 요청이 끝날 때까지 영속성 컨텍스트를 열어 두어 이 예외를 피하게 해 주는 설정입니다. 그 대신 데이터베이스 커넥션을 요청 내내 붙잡고 있고, 그래서 시작할 때 경고를 남깁니다. 끄고, 필요한 데이터를 서비스 계층에서 미리 가져오는 방식도 많이 씁니다.

### 벌크 연산은 변경 감지를 건너뛴다

`update Member m set m.grade = 'VIP' where ...` 같은 벌크 JPQL은 영속성 컨텍스트를 거치지 않고 데이터베이스에 바로 갑니다. 그 뒤에 1차 캐시에 있던 객체는 **옛 값**을 그대로 들고 있습니다. 벌크 연산 뒤에는 영속성 컨텍스트를 비우는 것이 안전합니다(Spring Data JPA의 `@Modifying(clearAutomatically = true)`).

### 의도하지 않은 UPDATE

변경 감지는 편하지만, 반대로 **고치기만 해도 저장된다**는 뜻입니다. 화면에 보여 주려고 엔티티의 값을 잠깐 가공했는데 트랜잭션 안이었다면 UPDATE가 나갑니다. 조회만 하는 곳은 읽기 전용 트랜잭션으로 두거나, 화면용 객체(DTO)로 옮겨서 가공합니다.

### 대량 저장

ID를 데이터베이스가 만드는 IDENTITY 전략에서는 INSERT를 해야 ID를 알 수 있습니다. 그래서 Hibernate는 이 전략에서 JDBC 배치 INSERT를 쓰지 못합니다. 대량 저장이 중요하면 시퀀스 전략을 쓰거나, 그 부분만 SQL로 처리합니다.

## 자바에서 이름 정리

| 이름 | 정체 |
|---|---|
| JPA (Jakarta Persistence) | 자바 ORM **표준 명세**. 인터페이스와 규칙 |
| Hibernate | JPA를 구현한 대표 **구현체** |
| Spring Data JPA | JPA 위에 리포지토리를 얹어 반복 코드를 줄인 **스프링 모듈** |
| MyBatis | ORM이 아니라 **SQL 매퍼**. SQL은 직접 쓰고 결과를 객체에 담는 일만 맡는다 |
| jOOQ | SQL을 자바 코드로 타입 안전하게 쓰는 **쿼리 빌더** |

JPA와 Hibernate를 같은 말처럼 쓰기도 하지만, 정확히는 명세와 구현의 관계입니다.

## ORM과 SQL 매퍼 비교

| | ORM (JPA) | SQL 매퍼 (MyBatis) |
|---|---|---|
| SQL | 대부분 ORM이 만든다 | 개발자가 쓴다 |
| 중심 | 객체(엔티티)와 그 관계 | 쿼리와 결과 |
| 단순 저장·수정 | 코드가 적다. 변경 감지 | SQL을 매번 쓴다 |
| 복잡한 조회·통계 | 표현이 어렵거나 SQL이 예측하기 어렵다 | SQL 그대로라 다루기 쉽다 |
| 성능 튜닝 | 생성 SQL을 확인하고 로딩 전략을 조절 | SQL을 직접 고친다 |
| 배우는 양 | 영속성 컨텍스트, 로딩 전략 등 개념이 많다 | SQL을 알면 시작이 빠르다 |

둘 중 하나만 써야 하는 것도 아닙니다. 저장과 수정은 ORM으로, 복잡한 조회는 SQL로 나누어 함께 쓰는 구성도 흔합니다.

## 정리

- ORM은 **객체와 테이블의 생각 차이**(패러다임 불일치)를 메우는 도구입니다. SQL을 없애는 것이 아니라 만드는 일을 맡습니다.
- 핵심은 **영속성 컨텍스트**입니다. 1차 캐시, 쓰기 지연, 변경 감지가 모두 여기서 나옵니다.
- 연관관계는 **외래 키가 있는 쪽이 주인**이고, 로딩은 **지연을 기본으로** 두고 필요한 곳에서 함께 가져옵니다.
- 문제 대부분은 SQL이 안 보이는 데서 생깁니다. N+1, 컬렉션 페이징, 트랜잭션 밖 지연 로딩, 벌크 연산 뒤의 옛 값을 기억하고 **생성된 SQL을 확인하는 습관**을 둡니다.
- 객체 중심의 저장·수정이 많으면 ORM, 복잡한 조회가 중심이면 SQL 매퍼가 잘 맞습니다. 섞어 써도 됩니다.

짧은 메모는 [TIL](https://github.com/itlab0816/til/blob/main/database/what-is-orm.md)에 남겨 두었습니다.
