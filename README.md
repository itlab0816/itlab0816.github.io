# itlab0816.github.io

[Chirpy](https://github.com/cotes2020/jekyll-theme-chirpy) 테마 기반 기술 블로그 → <https://itlab0816.github.io>

## 구조

| 경로 | 용도 |
| --- | --- |
| `_config.yml` | 사이트 설정 (언어, 시간대, 댓글, Search Console 인증) |
| `_posts/` | 공개 글 `YYYY-MM-DD-slug.md` |
| `_drafts/post-template.md` | 새 글 템플릿 (빌드되지 않음) |
| `_tabs/` | 사이드바 메뉴 (Categories, Tags, Archives, Portfolio, About) |
| `_includes/metadata-hook.html` | `<head>` 삽입 (폰트, 애드센스) — 테마 업데이트에도 유지 |
| `assets/css/jekyll-theme-chirpy.scss` | 커스텀 스타일 |
| `_data/contact.yml` | 사이드바 하단 연락처 아이콘 |
| `ads.txt` | 애드센스 판매자 인증 |

## 자동화 (GitHub Actions)

| 워크플로 | 동작 |
| --- | --- |
| **Build and Deploy** | `main` push 시 빌드·링크검사·배포. 매일 00:05 KST 재빌드로 예약 글 자동 공개 |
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
