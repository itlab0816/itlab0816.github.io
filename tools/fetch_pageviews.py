"""GA4 Data API 로 글 경로별 누적 조회수를 받아 assets/data/pageviews.json 을 만든다.

배포 워크플로가 jekyll 빌드 직전에 실행한다. 결과 파일은 커밋하지 않고 빌드 산출물에만 들어간다.

환경 변수
  GA_SA_KEY       서비스 계정 키 JSON 문자열 (저장소 Secret)
  GA_PROPERTY_ID  GA4 속성 ID (숫자)

실패 처리 원칙: 조회에 실패하면 파일을 «만들지 않는다». 화면 스크립트는 파일이 없으면
조회수를 아예 표시하지 않는다. 모르는 값을 0 으로 보여 주지 않기 위해서다.
"""

import json
import os
import sys
from urllib.parse import unquote, urlsplit

OUTPUT = os.path.join(os.path.dirname(__file__), "..", "assets", "data", "pageviews.json")
# GA4 가 받는 가장 이른 날짜. 속성 생성 이전 구간은 그냥 비어 있다.
START_DATE = "2015-08-14"
PAGE_SIZE = 10000


def normalize_path(raw):
    """GA 의 pagePath 를 사이트 URL 경로 하나로 맞춘다.

    - 쿼리·해시 제거, 퍼센트 인코딩 풀기 (한글 경로가 두 형태로 갈라지지 않게)
    - /posts/foo 와 /posts/foo/ 를 같은 키로 (끝 슬래시 붙임, 확장자 있는 파일은 제외)
    """
    path = unquote(urlsplit(raw).path or "/")
    if not path.startswith("/"):
        path = "/" + path
    last = path.rsplit("/", 1)[-1]
    if not path.endswith("/") and "." not in last:
        path += "/"
    return path


def aggregate(rows):
    """(pagePath, views) 목록을 정규화한 경로별 합계 dict 로 만든다."""
    totals = {}
    for raw_path, views in rows:
        key = normalize_path(raw_path)
        totals[key] = totals.get(key, 0) + int(views)
    return totals


def fetch_rows(key_info, property_id):
    from google.analytics.data_v1beta import BetaAnalyticsDataClient
    from google.analytics.data_v1beta.types import DateRange, Dimension, Metric, RunReportRequest
    from google.oauth2 import service_account

    creds = service_account.Credentials.from_service_account_info(
        key_info, scopes=["https://www.googleapis.com/auth/analytics.readonly"]
    )
    client = BetaAnalyticsDataClient(credentials=creds)

    offset = 0
    while True:
        resp = client.run_report(
            RunReportRequest(
                property=f"properties/{property_id}",
                dimensions=[Dimension(name="pagePath")],
                metrics=[Metric(name="screenPageViews")],
                date_ranges=[DateRange(start_date=START_DATE, end_date="today")],
                limit=PAGE_SIZE,
                offset=offset,
            )
        )
        for row in resp.rows:
            yield row.dimension_values[0].value, row.metric_values[0].value
        offset += len(resp.rows)
        if not resp.rows or offset >= resp.row_count:
            break


def main():
    key = os.environ.get("GA_SA_KEY", "").strip()
    property_id = os.environ.get("GA_PROPERTY_ID", "").strip()
    if not key or not property_id:
        print("::warning::GA_SA_KEY 또는 GA_PROPERTY_ID 가 없어 조회수 파일을 만들지 않습니다.")
        return 0

    try:
        totals = aggregate(fetch_rows(json.loads(key), property_id))
    except Exception as exc:  # 조회수는 부가 기능이라 배포를 막지 않는다
        print(f"::warning::GA 조회 실패로 조회수 파일을 만들지 않습니다: {type(exc).__name__}: {exc}")
        return 0

    os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
    with open(OUTPUT, "w", encoding="utf-8") as f:
        json.dump(totals, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    print(f"조회수 {len(totals)}개 경로, 합계 {sum(totals.values())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
