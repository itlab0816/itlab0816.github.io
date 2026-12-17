---
title: "업체별로 복제된 쿠폰 상태 조회 배치, 전략 패턴으로 공통화를 설계하고 보류한 이유"
date: 2026-12-10 21:00:04 +0900
categories: [Backend, Spring]
tags: [java, spring, design-pattern, strategy, template-method, aop, refactoring]
mermaid: true
---

여러 업체에서 모바일 쿠폰을 발급받아 고객에게 보내는 기능이 있습니다. 같은 일을 하는 배치 코드가 업체 수만큼 복제되어 있었고, 이것을 전략 패턴으로 한 곳에 모으는 설계를 끝까지 해 보고, 결국 지금은 하지 않기로 한 과정을 정리합니다. 템플릿 메서드와 비교한 내용, Spring에서 구현체를 고르는 방법, AOP 프록시 때문에 설계를 바꾼 부분도 함께 적었습니다.

두 패턴의 일반적인 비교는 [TIL에 짧게 정리](https://github.com/itlab0816/til/blob/main/design-pattern/strategy-vs-template-method.md)해 두었고, 이 글은 그것을 실제 사례에 적용해 본 이야기입니다.

글의 코드는 구조를 설명하려고 새로 쓴 것입니다. 클래스 이름, 상태 코드, 필드 이름은 실제와 다르고 업체는 A사·B사로 적었습니다.

## 배경

- 고객이 매장에서 쿠폰을 쓰면, 업체가 웹훅으로 사용 사실을 알려 줍니다.
- 웹훅은 빠질 수 있어서, 하루 한 번 배치가 업체의 **상태 조회 API**를 불러 보정합니다.
- 배치가 하는 일은 세 가지입니다.
  - 유효기간이 지난 쿠폰을 만료 처리합니다.
  - 쿠폰별로 상태를 조회해 사용·사용취소·만료를 반영합니다.
  - 조회에 실패한 건과 업체 쪽에서 발급을 취소한 건은 모니터링 알람으로 보냅니다.

판정 규칙은 두 업체가 같습니다.

| 조회 결과 | 현재 상태 | 바꿀 상태 |
|---|---|---|
| 사용됨 | 사용 아님 | 사용 (사용 일시 저장) |
| 사용 안 됨 | 사용 | 발송 완료 (사용취소) |
| 업체 쪽 발급취소 | 그 외 | 그대로 두고 알람만 |
| 그 외 | 발송 완료이고 유효기간 지남 | 만료 |

## 문제: 같은 로직이 업체 수만큼 있다

쿼리, 값 객체, 상수는 이미 공통으로 빼 둔 상태였습니다. 그런데 반복문, 판정, 알람, 집계가 업체 서비스마다 한 벌씩 있었습니다. 두 메서드를 나란히 놓고 보니, 실제로 다른 부분은 **쿠폰 한 건을 업체 API로 조회하는 몇 줄**뿐이었습니다.

| 구분 | 내용 |
|---|---|
| 같다 | 시작일 검증, 대상 조회, 반복문, 판정, 상태 갱신, 실패 수집, 알람, 결과 집계, 만료 처리 |
| 다르다 | 상태 조회 API 호출(요청 형식, 성공 코드), 응답 필드 읽기, 로그·알람에 찍는 업체명 |
| B사만 | 발급취소 분기. A사 응답에는 그 항목이 없다 |

![업체마다 복제된 흐름과 공통 흐름 설계안](/assets/img/posts/coupon-status-batch-strategy-pattern/before-after-light.svg){: .light w="1200" h="760" }
![업체마다 복제된 흐름과 공통 흐름 설계안](/assets/img/posts/coupon-status-batch-strategy-pattern/before-after-dark.svg){: .dark w="1200" h="760" }

복제는 이미 작은 차이를 만들고 있었습니다.

- 같은 판정인데 빈 값 검사에 쓰는 유틸이 서로 달랐습니다. 한쪽은 Spring의 `StringUtils.hasText`, 다른 쪽은 commons-lang의 `StringUtils.isNotEmpty`였습니다. 공백 문자열을 다르게 다룹니다.
- 발급취소 분기는 한쪽에만 있었습니다.
- 판정 규칙을 바꿀 때 한쪽만 고치면, **오류 없이 조용히 두 업체의 판정이 갈라집니다.** 이것이 가장 걱정되는 점이었습니다.

복제된 메서드의 모양은 이랬습니다. B사도 표시한 구간만 다르고 나머지는 같습니다.

```java
public SyncResult syncStatus(String fromDate) {
    List<CouponRow> targets = couponRepository.findStatusCheckTargets(VENDOR_A, fromDate);
    for (CouponRow coupon : targets) {
        try {
            // ▼ A사 고유: 요청 생성, API 호출, 성공 코드 판정
            VendorAStatusResponse res = vendorAApi.status(toVendorARequest(coupon));
            if (!VendorACode.SUCCESS.equals(res.getResultCode())) {
                failed.add(describe(coupon, res.getResultCode(), res.getResultMsg()));
                continue;
            }
            // ▲ 여기까지만 업체마다 다르다

            // 판정과 상태 갱신 (두 업체가 같다)
        } catch (Exception e) {
            failed.add(describe(coupon, e));
        }
    }
    // 실패 알람, 집계 (두 업체가 같다)
}
```

## 전략 패턴으로 나누기

전략 패턴은 바뀌는 행위를 인터페이스로 떼어 내고, 실행할 때 구현체를 골라 끼우는 패턴입니다. 이번에 맞춘 역할은 이렇습니다.

| 역할 | 이번 코드 |
|---|---|
| 전략 인터페이스 | `CouponStatusClient`: 쿠폰 한 건 조회 |
| 구현체 | `VendorAStatusClient`, `VendorBStatusClient` |
| 사용하는 쪽(Context) | `CouponStatusSyncService`: 공통 흐름과 판정 |

바뀌는 부분은 "쿠폰 한 건을 조회해서 공통 형식으로 돌려주기" 하나로 좁혔습니다.

```mermaid
classDiagram
    class CouponStatusSyncService {
        +expire(linkType) int
        +syncStatus(linkType, fromDate) SyncResult
    }
    class CouponStatusClient {
        <<interface>>
        +linkType() String
        +vendorName() String
        +getStatus(CouponRow) CouponStatus
    }
    class VendorAStatusClient
    class VendorBStatusClient
    CouponStatusSyncService --> CouponStatusClient
    CouponStatusClient <|.. VendorAStatusClient
    CouponStatusClient <|.. VendorBStatusClient
```

### 전략 인터페이스와 공통 결과

```java
public interface CouponStatusClient {
    String linkType();     // 구현체를 고르는 업무 키
    String vendorName();   // 로그·알람 표기
    CouponStatus getStatus(CouponRow coupon) throws Exception;
}
```

업체마다 응답 형식이 다릅니다. A사는 XML, B사는 JSON이고 필드 구성도 다릅니다. 판정에 필요한 값만 공통 결과로 옮기면, 사용하는 쪽은 업체 응답 타입을 전혀 모르게 됩니다.

```java
public record CouponStatus(
        boolean success,
        String resultCode,
        String resultMsg,
        boolean used,
        String usedAt,
        boolean issueCanceled,   // 항목이 없는 업체는 false
        String canceledAt) {
}
```

### 구현체

```java
@Component
public class VendorAStatusClient implements CouponStatusClient {

    private final VendorAApi vendorAApi;

    public VendorAStatusClient(VendorAApi vendorAApi) {
        this.vendorAApi = vendorAApi;
    }

    @Override public String linkType() { return VENDOR_A; }
    @Override public String vendorName() { return "A사"; }

    @Override
    public CouponStatus getStatus(CouponRow coupon) throws Exception {
        VendorAStatusResponse res = vendorAApi.status(toVendorARequest(coupon));
        // A사 응답에는 발급취소 항목이 없다
        return new CouponStatus(
                VendorACode.SUCCESS.equals(res.getResultCode()),
                res.getResultCode(), res.getResultMsg(),
                "Y".equals(res.getUseYn()), res.getUseDate(),
                false, null);
    }
}
```

B사 구현체도 같은 모양입니다. B사는 발급취소 값까지 채웁니다.

### 사용하는 쪽: 흐름과 판정은 여기에만

```java
@Service
public class CouponStatusSyncService {

    private final Map<String, CouponStatusClient> clients;

    public CouponStatusSyncService(List<CouponStatusClient> clients, ...) {
        this.clients = clients.stream()
                .collect(Collectors.toMap(CouponStatusClient::linkType, Function.identity()));
        ...
    }

    public SyncResult syncStatus(String linkType, String fromDate) {
        // 조건이 문자열 비교라 형식이 틀리면 조용히 엉뚱한 범위가 된다. 실행 전에 막는다
        LocalDate.parse(fromDate, DateTimeFormatter.BASIC_ISO_DATE);
        CouponStatusClient client = clientOf(linkType);

        for (CouponRow coupon : couponRepository.findStatusCheckTargets(linkType, fromDate)) {
            try {
                CouponStatus status = client.getStatus(coupon);   // 업체마다 다른 부분은 이 한 줄
                if (!status.success()) {
                    failed.add(describe(coupon, status));
                    continue;
                }
                if (status.used()) {
                    if (!coupon.isUsed()) result.used += markUsed(coupon, status.usedAt());
                } else if (coupon.isUsed()) {
                    result.useCanceled += markIssued(coupon);
                } else if (status.issueCanceled()) {
                    issueCanceled.add(describe(coupon, status));   // 상태는 두고 알람만
                } else if (coupon.isIssued() && coupon.isPastValidity(today)) {
                    result.expired += markExpired(coupon);
                }
            } catch (Exception e) {
                failed.add(describe(coupon, e));
            }
        }
        // 실패 건과 발급취소 건은 실행당 알람 한 통씩
        ...
    }

    private CouponStatusClient clientOf(String linkType) {
        CouponStatusClient client = clients.get(linkType);
        if (client == null) {
            throw new IllegalArgumentException("상태 조회를 지원하지 않는 연동 구분: " + linkType);
        }
        return client;
    }
}
```

상태 갱신은 모두 "현재 상태가 읽었을 때와 같을 때만 바꾼다"는 조건부 갱신입니다. 웹훅이 같은 쿠폰을 먼저 바꿨으면 배치는 0건으로 지나갑니다.

배치 호출부는 업체 서비스 대신 공통 서비스를 부르고, 연동 구분만 넘기게 됩니다.

```java
syncService.syncStatus(VENDOR_A, yesterday);   // A사: 전일부터 상태 조회
syncService.expire(VENDOR_B);                  // B사: 사용은 웹훅으로 받으므로 매일은 만료만
```

## 핵심 포인트

### 1. `List<인터페이스>` 주입으로 구현체를 모은다

생성자에서 `List<CouponStatusClient>`를 받으면, Spring이 이 인터페이스를 구현한 **모든 빈**을 찾아 넣어 줍니다. 업체를 추가할 때는 구현 클래스에 `@Component`를 붙이기만 하면 되고, 공통 서비스는 고치지 않습니다. 개방-폐쇄 원칙이 그대로 적용됩니다.

- 구현체가 하나도 없으면 기동할 때 주입에 실패합니다.
- List 순서는 보장되지 않습니다. 순서가 필요하면 `@Order`를 씁니다.
- `Map<String, CouponStatusClient>`로 바로 받으면 키가 **빈 이름**이 됩니다. 업무 키(연동 구분)로 찾아야 해서 List로 받아 직접 Map을 만들었습니다.
- `Collectors.toMap`은 키가 겹치면 `IllegalStateException`을 던집니다. 연동 구분이 같은 구현체를 실수로 두 개 만들면 **기동 시점에** 드러납니다.

### 2. 기존 API 서비스에 인터페이스를 붙이지 않은 이유

처음에는 업체 API를 부르는 기존 클래스에 `implements CouponStatusClient`를 붙이려 했습니다. 클래스를 새로 만들 필요가 없어 보였습니다. 그런데 AOP 프록시 방식 때문에 위험했습니다.

| 프록시 | 만드는 방식 | 클래스 타입으로 주입 |
|---|---|---|
| JDK Dynamic Proxy | 인터페이스를 구현한 프록시 | 안 된다 |
| CGLIB | 대상 클래스를 상속한 프록시 | 된다 |

- 빈이 인터페이스를 구현하고 있고 프록시가 JDK 방식이면, 프록시 객체는 **인터페이스 타입만** 가집니다.
- 그러면 다른 곳에서 `private VendorAApi vendorAApi;`처럼 **클래스 타입으로** 주입하던 코드가 기동할 때 실패합니다.
- Spring Boot는 기본이 CGLIB입니다. 하지만 XML 설정을 쓰는 오래된 모듈에서는 `<aop:config>`에 `proxy-target-class`를 지정하지 않아 JDK 방식이 기본인 경우가 있었습니다.

그래서 상태 조회 전용 클래스를 따로 만들고, 이 클래스는 **인터페이스 타입(List)으로만** 주입받게 했습니다. 클래스 타입으로 주입받는 곳이 없으니 프록시 방식과 상관없이 안전합니다. 책임도 나뉩니다. API 클래스는 HTTP 호출과 통신 이력을, 상태 조회 클래스는 응답을 공통 형식으로 옮기는 일을 맡습니다.

### 3. 업체 고유 분기는 값으로 흡수한다

발급취소 분기는 B사에만 있습니다. 그렇다고 공통 로직에 `if (linkType == B사)`를 넣지는 않았습니다. A사 구현체는 `issueCanceled`를 항상 `false`로 채우므로, A사는 자연스럽게 그 분기를 타지 않습니다. 업체 분기가 아니라 **값의 유무로** 갈리게 하면, 공통 로직은 업체 목록을 몰라도 됩니다.

### 4. 운영 실행 방법도 함께 바뀐다

웹훅을 놓친 날은 운영자가 날짜를 넣어 이 배치를 직접 실행합니다. 이 운영 스케줄러는 클래스·메서드 이름을 설정에 적어 두고 리플렉션으로 찾아 부릅니다. 메서드를 옮기면 컴파일은 멀쩡한데 운영 설정만 깨집니다. 그래서 진입 메서드는 public으로 두고(리플렉션 `getMethod`는 public만 찾습니다), 운영 설정도 메서드 시그니처에 맞춰 함께 바꿔야 합니다.

## 다른 방법과 비교

### 템플릿 메서드

공통 흐름을 추상 클래스에 두고, 조회만 추상 메서드로 남기는 방법입니다.

```java
public abstract class AbstractStatusSyncService {

    public SyncResult syncStatus(String fromDate) {
        // 공통 흐름 ...
        CouponStatus status = getStatus(coupon);   // 하위 클래스가 구현
        // 공통 판정 ...
    }

    protected abstract CouponStatus getStatus(CouponRow coupon) throws Exception;
}

public class VendorBService extends AbstractStatusSyncService { ... }
```

| 항목 | 전략 패턴 (택한 쪽) | 템플릿 메서드 |
|---|---|---|
| 방식 | 조합 (구현체 주입) | 상속 (추상 메서드 재정의) |
| 기존 업체 서비스 | 그대로 두고 조회 클래스만 추가 | 추상 클래스를 상속해야 한다. 발송·취소처럼 상관없는 기능까지 한 계층에 묶인다 |
| 단일 상속 | 제약 없음 | 이미 다른 클래스를 상속 중이면 쓸 수 없다 |
| 업체 추가 | 구현 클래스 하나 | 서비스 하나가 상속 |
| 시험 | 구현체를 가짜로 바꿔 판정만 시험 | 상속 구조라 떼어 내기 어렵다 |

업체 서비스는 조회 말고도 발송·취소 같은 기능을 많이 가진 큰 클래스였습니다. 조회 하나를 공통화하려고 그 클래스 전체를 상속 계층에 넣는 것은 과했습니다. 이것이 템플릿 메서드를 고르지 않은 가장 큰 이유입니다.

### 람다로 넘기는 중간안

인터페이스와 구현 클래스 없이, 업체 서비스가 조회 함수를 넘기는 방법도 있습니다.

```java
@FunctionalInterface
public interface StatusFetcher {
    // 체크 예외를 던져야 해서 Function 대신 직접 정의
    CouponStatus fetch(CouponRow coupon) throws Exception;
}

// 업체 서비스: 기존 메서드 이름 유지
public SyncResult syncStatus(String fromDate) {
    return syncService.syncStatus(VENDOR_B, "B사", fromDate, this::getStatus);
}
```

- 장점: 호출부와 운영 실행 설정이 바뀌지 않고, 파일도 거의 늘지 않습니다.
- 단점: 업체 서비스마다 위임 메서드가 남고, 업체 목록이 코드 곳곳에 흩어집니다.

## 장단점

| 구분 | 내용 |
|---|---|
| 장점 | 판정·알람·집계가 한 곳에 있다. 한쪽만 고쳐 판정이 갈라질 위험이 없다 |
| | 업체 추가는 구현 클래스 하나와 `@Component`로 끝난다 |
| | 공통 로직이 업체 응답 타입(XML·JSON)을 모른다 |
| | 구현체를 가짜로 바꿔 판정 로직만 단위 시험할 수 있다 |
| 단점 | 파일이 늘어난다 (인터페이스, 구현체 N개, 공통 결과, 공통 서비스) |
| | 흐름을 따라가려면 여러 파일을 열어야 한다 |
| | 업체 고유 분기(B사 발급취소)가 공통 로직과 공통 결과에 섞인다 |
| | 한 업체만 판정을 달리해야 하면 구현체에서 값을 바꾸거나 공통 로직에 분기를 넣어야 한다 |

## 결론: 업체가 둘일 때는 보류했다

설계와 코드까지 만들어 놓고 따져 보니, 업체가 **둘뿐**인 지금은 효과 대비 비용이 애매했습니다.

- 쿼리·값 객체·상수는 이미 공통이라, 남은 중복은 반복문과 판정 수십 줄이었습니다.
- 두 메서드를 같은 구조로 맞춰 두기만 해도 갈라질 위험은 어느 정도 관리됩니다.
- 반면 파일이 다섯 개 늘고, 이미 운영 중인 코드의 호출부와 운영 실행 설정을 바꿔야 합니다.

흔히 말하는 3의 법칙("복제가 두 번이면 참고, 세 번이면 리팩터링")에 비추면, **같은 판정을 쓰는 업체가 셋이 되는 시점**이 전환하기 가장 좋은 때입니다. 그래서 이 설계는 정리해 두고 보류했습니다. 세 번째 업체가 붙으면 그때 이 구조로 옮길 생각입니다.

다음에 같은 판단을 할 때는 세 가지를 봅니다.

- 업체 간 판정 규칙이 **반드시 같아야 하는가.** 같아야 한다면 공통화할 가치가 크다.
- 업체가 **늘어날 예정인가.** 늘어난다면 전략 패턴이 맞다.
- 업체별 **예외 규칙이 생길 가능성이 큰가.** 크다면 공통화가 오히려 분기 덩어리가 된다.

### 체크리스트

- [ ] 바뀌는 부분이 한 가지 행위로 좁혀지는가 (이번에는 쿠폰 한 건 조회)
- [ ] 업체 응답을 담을 공통 형식을 정의할 수 있는가
- [ ] 구현체를 클래스 타입으로 주입받는 곳이 없는가 (AOP 프록시 방식 확인)
- [ ] 구현체를 고르는 키가 겹치지 않는가
- [ ] 리플렉션이나 외부 설정으로 부르는 메서드 이름이 바뀐다면, 운영 설정도 함께 바꾸는가
