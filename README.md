# site-engine

공공데이터를 매일 자동으로 모아 정적 사이트로 배포하는 엔진입니다. Python 표준 라이브러리만 씁니다.

| 사이트 | 주소 | 데이터 |
|---|---|---|
| KR 캠핑장 | https://campingkr.com | 공공데이터포털 (고캠핑 등) |
| US 자동차 리콜 | https://carrecalllookup.com | NHTSA 리콜 데이터 |

```
GitHub Actions (매일) → 테스트 → 수집 → 검증 → 페이지 생성 → Cloudflare Pages 배포 → 텔레그램 알림
```

검증에 실패하면 배포하지 않고 이전 버전이 계속 서비스됩니다.
캠핑 사이트는 공공데이터 서버가 응답하지 않으면 마지막으로 받은 데이터로 배포하고 텔레그램에 알립니다.

```bash
python3 -m unittest discover -s tests -t .   # 테스트
python3 run.py camping_kr                    # 캠핑 사이트 빌드 (DATA_GO_KR_KEY 필요)
python3 run.py us_recalls                    # 리콜 사이트 빌드
```

설정 방법, 비밀값 목록, 사이트별 구조, 주간 점검 보고서는 [docs/readme_detail.md](docs/readme_detail.md)에 있습니다.
