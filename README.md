# site-engine

공공데이터를 매일 수집해서 정적 사이트로 배포하는 엔진입니다. 첫 사이트는 **KR 캠핑장**(한국관광공사 고캠핑 API)입니다.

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

## 새 사이트 추가

`engine/sites/<이름>.py` 에 `KEY_ENV`, `REQUIRED`, `MIN_COUNT`, `fetch`, `load_fixture`, `normalize`, `build` 를 만듭니다. 그다음 워크플로를 복사해 `SITE` 와 변수 이름을 바꿉니다. 2주차에 만들 EN NHTSA 리콜 사이트가 이 방식입니다.
