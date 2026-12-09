# itlab0816.github.io

Java 백엔드 개발 블로그입니다. → <https://itlab0816.github.io>

운영 중인 시스템을 멈추지 않고 바꾸는 일을 주로 해 왔고, 그 과정에서 배운 것을 정리합니다.

- **다루는 주제**: 데이터 정합성(멱등성·재시도·대사), 이벤트 기반 설계, 외부 연동, AI 에이전트를 쓰는 개발 흐름
- **기술**: Java, Spring, MySQL, Kafka
- **바로가기**: [About](https://itlab0816.github.io/about/) · [Portfolio](https://itlab0816.github.io/portfolio/) · [TIL 저장소](https://github.com/itlab0816/til)

짧은 메모는 [TIL](https://github.com/itlab0816/til)에, 정리된 글은 이 블로그에 씁니다.

---

## 운영 메모

[Chirpy](https://github.com/cotes2020/jekyll-theme-chirpy) 테마 기반입니다. 아래는 이 저장소를 관리할 때 보는 내용입니다.

## 구조

| 경로 | 용도 |
| --- | --- |
| `_config.yml` | 사이트 설정 (언어, 시간대, 댓글, Search Console 인증) |
| `_posts/` | 공개 글 `YYYY-MM-DD-slug.md` |
| `_drafts/post-template.md` | 새 글 템플릿 (빌드되지 않음) |
| `_tabs/` | 사이드바 메뉴 (Categories, Tags, Archives, Portfolio, About) |
| `_includes/metadata-hook.html` | `<head>` 삽입 (폰트, 애드센스, 조회수 표시) — 테마 업데이트에도 유지 |
| `tools/fetch_pageviews.py` | 배포 때 GA4에서 글별 누적 조회수를 받아 `assets/data/pageviews.json` 생성 (빌드되지 않음) |
| `assets/img/avatar/` | 사이드바 아바타 (SVG, PNG) |
| `assets/img/favicons/` | 파비콘 `>_` 마크 (SVG 원본과 크기별 PNG, ICO) |
| `assets/css/jekyll-theme-chirpy.scss` | 커스텀 스타일 |
| `_data/contact.yml` | 사이드바 하단 연락처 아이콘 |
| `ads.txt` | 애드센스 판매자 인증 |

## 자동화 (GitHub Actions)

| 워크플로 | 동작 |
| --- | --- |
| **Build and Deploy** | `main` push 시 빌드·링크검사·배포. 매일 00:05 KST 재빌드로 예약 글 자동 공개와 조회수 갱신 |
| **New Post** | Actions → New Post → Run workflow. 제목·슬러그·카테고리·태그 입력 → 글 파일 생성 + 배포 |
| Dependabot | 테마 Gem / Actions 버전 업데이트 PR (월 1회) |

## 글쓰기

1. **New Post** 워크플로 실행 (또는 `_posts/`에 직접 파일 추가)
2. 생성된 파일을 GitHub 웹에서 `.` 키(웹 에디터) 또는 연필 아이콘으로 편집
3. 이미지: Issues → New issue → "이미지 업로드용" 템플릿 입력창에 드래그 → URL 복사 → 이슈는 등록하지 않음

- `date`가 미래면 그 시각 이후 첫 빌드(매일 00:05 KST 또는 다음 push)에 공개됩니다.
- 카테고리는 최대 2단계 `[상위, 하위]`, 태그는 소문자를 권장합니다.

## 댓글

[giscus](https://giscus.app) — 저장소 Discussions(Announcements)에 저장됩니다.
최초 1회 <https://github.com/apps/giscus> 에서 이 저장소에 앱 설치가 필요합니다.

## 발행 대기열

글과 TIL은 바로 커밋하지 않고 대기열에 넣어 두면, 이 Mac이 매일 21시에 공개 저장소로 커밋·push합니다. 공개 기록에 업무 시간 커밋이 남지 않게 하려는 것입니다.

- 대기열: `~/dev/workspace/publish-queue/`
  - `blog/<slug>.md` → `_posts/<발행일>-<slug>.md`. front matter의 `date`는 발행 시각으로 바뀝니다.
  - `blog/assets/...` → `assets/...` (글에 쓰는 이미지)
  - `til/<분야>/<이름>.md` → TIL 저장소 같은 경로
- 평일 08~19시에는 실행되어도 아무것도 하지 않습니다. Mac이 꺼져 있다 낮에 켜지면 다음 밤까지 기다립니다.
- 이미 있는 글은 덮어쓰지 않고 대기열에 남깁니다. push가 실패하면 다음 실행에서 다시 push합니다.
- 스크립트 `tools/publish_queue.py`, 시험 `tools/test_publish_queue.py`, 실행 기록 `~/Library/Logs/publish-queue.log`, 등록 `~/Library/LaunchAgents/com.minlolee.publish-queue.plist`

## 조회수

- GA4 누적 조회수를 글 상단 "읽는 시간" 옆에 표시합니다. 하루 1회(배포 때) 갱신됩니다.
- 필요한 저장소 Secrets: `GA_SA_KEY`(읽기 전용 서비스 계정 키 JSON), `GA_PROPERTY_ID`
- 조회에 실패하면 파일을 쓰지 않고 표시도 하지 않습니다. 0으로 보여 주지 않습니다. 배포는 그대로 진행됩니다.
