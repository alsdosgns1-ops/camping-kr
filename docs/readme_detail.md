# site-engine 상세 안내

공공데이터를 매일 수집해서 정적 사이트로 배포하는 엔진입니다. 요약은 저장소 맨 위의 [README.md](../README.md)를 보세요.

지금 운영 중인 사이트는 두 개입니다.

| 사이트 | 주소 | 데이터 | 워크플로 |
|---|---|---|---|
| KR 캠핑장 | https://campingkr.com | 한국관광공사 고캠핑 API 등 공공데이터포털 | `camping_kr daily` (03:00 KST, 06:00 재시도) |
| US 자동차 리콜 | https://carrecalllookup.com | NHTSA 리콜 파일 (48개 브랜드, 2015년형 이후) | `us_recalls` (19:30 KST, 22:30 재시도) |

## KR 캠핑장

```
GitHub Actions (매일 03:00 KST)
  → 테스트 → 수집 → 검증 → 페이지 생성 + 사이트맵
  → Cloudflare Pages 배포 → 데이터 스냅샷 커밋 → 텔레그램 리포트
```

- 의존성은 없습니다 (Python 표준 라이브러리만 사용, 3.10 이상).
- 검증에 실패하면 배포하지 않습니다. 이전 버전이 계속 서비스되고, 텔레그램으로 알림이 갑니다.
  - 실패 조건: 필수 필드가 빠진 항목이 10% 초과, 건수가 500건 미만, 전날보다 건수가 ±30% 넘게 변함
- 3곳 미만인 목록 페이지는 만들지 않습니다 (빈 페이지 금지).

## 로컬 실행

```bash
python3 -m unittest discover -s tests -t .
python3 run.py camping_kr --sample tests/fixtures/camping_sample.json   # 샘플 (noindex, 배너 표시)
DATA_GO_KR_KEY=... python3 run.py camping_kr                           # 실제 API
python3 -m http.server -d dist/camping_kr 8000                         # 미리보기
```

## 처음 한 번 해야 할 일 (사람)

1. **공공데이터포털**: "한국관광공사_고캠핑 정보 조회서비스_GW" 활용 신청 → 일반 인증키(**Decoding**)를 복사합니다.
   - 상세 페이지의 "이용허락범위"에서 상업적 이용이 가능한지 확인합니다.
   - 같은 계정으로 [전국휴양림표준데이터](https://www.data.go.kr/data/15013111/standard.do)도 활용 신청합니다 (자동승인). 인증키는 계정마다 하나라 따로 등록할 것은 없고, 승인되면 다음 빌드부터 휴양림 정보가 켜집니다.
2. **GitHub**: 이 폴더를 새 저장소로 푸시합니다. 공개 저장소로 하면 Actions가 무료입니다.
3. **Cloudflare**: Pages 프로젝트를 만듭니다 (Direct Upload, 예: `camping-kr`). 그다음 API 토큰을 발급합니다 (권한: Cloudflare Pages Edit).
4. **텔레그램**: @BotFather에서 봇을 만들어 토큰을 받고, 알림을 받을 chat id를 확인합니다.
5. GitHub 저장소 → Settings → Secrets and variables → Actions 에 아래 값을 등록합니다.

| 종류 | 이름 | 값 |
|---|---|---|
| Secret | `DATA_GO_KR_KEY` | 공공데이터포털 인증키 (Decoding) |
| Secret | `CLOUDFLARE_API_TOKEN` | Cloudflare API 토큰 |
| Secret | `CLOUDFLARE_ACCOUNT_ID` | Cloudflare 계정 ID |
| Secret | `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | 텔레그램 봇 |
| Variable | `CAMPING_CF_PROJECT` | Pages 프로젝트 이름 (예: `camping-kr`) |
| (워크플로) | `SITE_URL` | `https://campingkr.com`. 워크플로 파일에 직접 적혀 있습니다 (옛 변수 `CAMPING_SITE_URL`은 쓰지 않음) |
| Variable | `API_KEY_EXPIRES` | 인증키 만료일 `YYYY-MM-DD`. 30일 전부터 알림이 갑니다 |
| Variable | `COUPANG_URL` | (선택) 쿠팡 파트너스 링크. 넣으면 페이지에 제휴 박스와 고지 문구가 붙습니다 |

6. Actions 탭에서 `camping_kr daily` 를 **Run workflow** 로 한 번 실행해 확인합니다.
7. Google Search Console과 네이버 서치어드바이저에 `/sitemap.xml` 을 제출합니다.

## US 자동차 리콜 (carrecalllookup.com)

- 코드: `engine/sites/us_recalls.py` (수집·필터), `us_recalls_text.py` (문장 정리), `us_recalls_pages.py` (페이지), `us_recalls_assets/` (CSS·검색·VIN 조회 JS)
- NHTSA 리콜 zip을 받아 48개 승용 브랜드, 2015년형 이후만 남깁니다. 상용 트럭·버스·특장차는 뺍니다.
- 만드는 페이지: 브랜드 · 모델 · 연식, 리콜 상세, 이번 주 새 리콜(`/new/`), 월별 모아보기(`/recalls/`), 운행 금지·실외 주차 목록, 개인정보처리방침·연락처
- VIN 조회: 브라우저에서 NHTSA vPIC으로 VIN을 해독하고, `/vin/<브랜드>.json`에서 그 연식 리콜을 보여 줍니다. 수리 여부는 NHTSA·브랜드 공식 조회로 연결합니다 (공개 API 없음).
- 사이트맵 lastmod는 페이지 내용이 바뀔 때만 갱신됩니다 (`data/lastmod_us_recalls.json`).
- 설계 문서: `docs/superpowers/specs/2026-12-21-us-recalls-design.md`, `2026-12-21-us-recalls-redesign.md`

| 종류 | 이름 | 값 |
|---|---|---|
| Secret | `RECALLS_CF_API_TOKEN` | Cloudflare API 토큰 (Pages Edit) |
| Secret | `RECALLS_CF_ACCOUNT_ID` | Cloudflare 계정 ID |
| Variable | `RECALLS_CF_PROJECT` | Pages 프로젝트 이름 (`us-recalls`) |

```bash
python3 run.py us_recalls        # NHTSA 파일을 받아 dist/us_recalls 생성
```

## 주간 점검 보고서

`tools/weekly_report.py`가 두 사이트를 점검해 텔레그램으로 보냅니다. 문제가 있으면 맨 위에 ⚠️로 먼저 나옵니다.

- 리콜 사이트: 새 리콜·빠진 리콜, 사이트맵, 주요 페이지 응답, www 리다이렉트, 이번 주 새 리콜 목록
- 캠핑 사이트: 캠핑장 수(새로·빠짐), 자연휴양림·반려동물 장소 수, 사이트맵, 주요 페이지 응답, www 리다이렉트
- 두 사이트 공통: 최근 7일 빌드 성공·실패, 가장 최근 빌드 로그의 "실패"·"미신청" 메모
- GitHub Actions `weekly report`가 매주 월요일 09:00 KST에 실행합니다 (Secret `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` 사용).
- `python3 tools/weekly_report.py --dry-run` 은 보내지 않고 출력만 합니다. 로컬에서는 `~/.config/camping-kr/`의 토큰을 씁니다.

## 새 사이트 추가

`engine/sites/<이름>.py` 에 `KEY_ENV`, `REQUIRED`, `MIN_COUNT`, `fetch`, `load_fixture`, `normalize`, `build` 를 만듭니다. 그다음 워크플로를 복사해 `SITE` 와 변수 이름을 바꿉니다. US 자동차 리콜 사이트가 이 방식으로 추가됐습니다.
