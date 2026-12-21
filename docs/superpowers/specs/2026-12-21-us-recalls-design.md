# us_recalls 설계: 영문 미국 자동차 리콜 사이트 (carrecalllookup.com)

작성 2026-12-21 · 상태: 검토 반영, 승인 대기

## 1. 의도

미국 운전자가 "2018 honda accord recalls"처럼 **제조사·모델·연식으로 리콜을 검색할 때** 들어오는 영문 정적 사이트를 만든다. 목적은 수익이다. 한국어 캠핑 사이트(campingkr.com)만으로는 기준 시나리오가 월 25만원 수준이라, 광고 단가가 2배 이상인 영어권 사이트를 같은 엔진으로 붙인다 (ideas/idea21, jobhtml/job08 로드맵 2주차).

성공 기준
- 2주차(12/27까지): 매일 무인 배포 + 검증 + 텔레그램 보고, 사이트맵 제출 완료.
- 3개월(3월 중순): 색인율 30% 이상. 6개월: 하루 방문 500명 이상. 못 미치면 로드맵의 중단 기준을 따른다.

## 2. 목표 / 비목표 / 반목표

목표
- NHTSA 리콜 데이터를 하루 한 번 받아 **제조사 → 모델 → 모델·연식 → 리콜 건** 4단계 페이지를 만든다 (사용자 선택: 방식 A).
- 승용차·SUV·픽업·오토바이 **주요 48개 브랜드** (상용 트럭·RV 섀시 모델은 제외, 5장), **모델 연식 2015년 이후**만 다룬다 (사용자 선택).
- 위험 리콜(Do Not Drive / Park Outside) 강조, 쉬운 요약, VIN·연식으로 내 차 찾기.

비목표 (이번에 하지 않음)
- RV·버스·대형 트럭·트레일러, 장비(타이어·카시트) 리콜, 2014년 이전 연식. (나중에 RV 추가 가능)
- **VIN별 수리 완료 여부.** NHTSA 공개 API에 없다. 우리는 그 차종의 리콜 목록을 보여 주고, 수리 여부는 nhtsa.gov/recalls 공식 조회로 안내한다.
- 광고·제휴 코드 삽입 (트래픽 확인 후 별도 작업), 소비자 불만·조사(Complaints/Investigations) 데이터, AI 생성 요약.

반목표 (기술적으로 돌아가도 실패로 보는 것)
- 링크만 모아 둔 얇은 페이지. 모든 목록 페이지에는 리콜 내용(요약·위험 표시)이 직접 들어 있어야 한다.
- 정부 사이트처럼 보이는 것. NHTSA 로고·문구를 흉내 내지 않고, "독립 사이트이며 NHTSA와 무관" 문구와 데이터 출처를 모든 페이지에 표시한다.
- 특정 VIN의 리콜이 "없다/해결됐다"고 단정하는 것.
- 검증을 통과하지 못한 데이터의 배포.

## 3. 제약

- **Cloudflare Pages 무료 플랜: 배포 1회당 파일 2만 개 이하.** 예상 약 1.15만 페이지 + 정적 파일. 빌드 끝에 파일 수가 19,000을 넘으면 ValidationError로 배포를 막는다.
- 외부 의존성 없음 (Python 표준 라이브러리, 3.10+), 기존 엔진 구조(`engine/sites/<이름>.py`)를 따른다.
- 원본 파일이 크다: zip 15MB, 풀면 315MB, 25만 행 (2026-12-21 확인). **스트리밍으로 한 줄씩 읽고 필터한다.** 전체를 메모리에 올리지 않는다 (로컬 개발 서버는 RAM 1GB).
- NHTSA 데이터는 미국 정부 저작물(퍼블릭 도메인). 키·쿼터 없음.

## 4. 고려한 방식 (Approaches)

| 방식 | 페이지 | 장점 | 단점 |
|---|---|---|---|
| **A. 제조사→모델→모델·연식→리콜 (선택)** | 약 1.2만 | 연식 검색어와 정확히 맞는 페이지, 롱테일 최대 | 비슷한 페이지가 많아 보일 위험 → 페이지마다 실제 내용으로 대응 |
| B. 제조사→모델(연식 구역)→리콜 | 약 5,900 | 품질 관리 쉬움, 색인율 높을 가능성 | 연식 검색어용 페이지가 없어 유입 상한이 낮음 |
| C. B로 시작, 3개월 뒤 연식 추가 | 5,900→1.2만 | 안전 | 가장 큰 검색어 묶음을 3개월 늦게 시작 |

사용자가 A를 골랐다. 이유: 연식 단위 검색어가 이 사이트의 주 유입이고, 1.2만 페이지는 배포 한도 안에 들어간다.

데이터 수집은 한 가지 방법만 맞다: NHTSA 전체 리콜 파일(`FLAT_RCL_POST_2010.zip`)을 하루 한 번 받는다. 차종별 API(`api.nhtsa.gov/recalls/recallsByVehicle`)는 수천 번 호출이 필요해 쓰지 않는다.

## 5. 데이터

출처: `https://static.nhtsa.gov/odi/ffdd/rcl/FLAT_RCL_POST_2010.zip` (매일 갱신, 2026-12-20 08:03 UTC 확인). 필드 설명: `.../rcl/RCL.txt`. 탭 구분, 29개 필드, latin-1로 읽는다.
- 2026-12-21 실제 파일 확인: zip 안에 `FLAT_RCL_POST_2010.txt` 하나, 249,932행, 모든 행이 29개 필드. 필드 순서는 RCL.txt와 같다 (0부터 세면 CAMPNO=1, MAKETXT=2, MODELTXT=3, YEARTXT=4, RCLTYPECD=10, DO_NOT_DRIVE=27, PARK_OUTSIDE=28, 값은 "Yes"/"No").
- 로컬(RAM 1GB + swap 4GB)에서도 zip을 받아 `zipfile` + `io.TextIOWrapper`로 한 줄씩 읽으면 처리된다(약 2~3분). 테스트 샘플은 이렇게 실제 파일에서 뽑는다. 이미 받은 사본: `/tmp/claude-1001/s/074009010079/scratchpad/nhtsa/post2010.zip`(임시).

필터
- `RCLTYPECD == "V"` (차량)
- `MAKETXT` ∈ 브랜드 목록 (아래)
- `YEARTXT`가 숫자이고 2015 ≤ 연식 ≤ (올해 + 1)

브랜드 48개 (MAKETXT 원문 값): ACURA, ALFA ROMEO, ASTON MARTIN, AUDI, BENTLEY, BMW, BUICK, CADILLAC, CHEVROLET, CHRYSLER, DODGE, FERRARI, FIAT, FISKER, FORD, GENESIS, GMC, HARLEY-DAVIDSON, HONDA, HYUNDAI, INFINITI, JAGUAR, JEEP, KIA, LAMBORGHINI, LAND ROVER, LEXUS, LINCOLN, LUCID, MASERATI, MAZDA, MERCEDES-BENZ, MINI, MITSUBISHI, NISSAN, POLESTAR, PORSCHE, RAM, RIVIAN, ROLLS-ROYCE, SCION, SMART, SUBARU, TESLA, TOYOTA, VINFAST, VOLKSWAGEN, VOLVO.
- **상용 트럭·섀시 제외 (Claude 결정):** 브랜드 안에도 중대형 트럭과 RV용 섀시가 섞여 있다. 모델 이름에 아래 정규식이 맞으면 뺀다.
  `CHASSIS|CUTAWAY|STRIPPED|\bF-?53\b|\bF-?59\b|\bF-?[678]50\b|\bLCF\b|[456]500\s*HD|\b[456]500\b|^V[NHA][LMRH]?\b|^VHD|^VAH|\bLOW CAB\b|\bMEDIUM DUTY\b`
  2026-12-21 실측에서 34개 모델이 빠졌다: Volvo VN/VNL/VNM/VNR/VAH/VHD, Ford F-53/F-59/F-650/F-750/E-Transit Chassis, Chevrolet 4500HD~6500HD/Silverado 4500~6500/Express Cutaway, GMC Savana Cutaway, Ram 3500 Cab Chassis/4500/5500, Sprinter 4500. F-250~F-450 같은 일반 픽업은 남긴다.
- **상용 차종 추가 제외 (2026-12-21 2차, 사용자 요청):** 이름이 같은 다른 브랜드 승용차(Mercedes E 350, Honda Odyssey)와 섞이지 않도록 브랜드별 규칙(`COMMERCIAL_BY_MAKE`)을 둔다.
  - Ford: 2015년 이후 섀시로만 팔리는 E-150~E-450, Econoline, F-550, F-600, 그리고 Turtle Top 버스 "Odyssey".
  - Chevrolet/GMC: 4500XD/5500XD, C3500, G3500/G4500.
  - Mercedes-Benz: Tourrider 버스.
  - 자동차 회사가 아닌 차체 제작사가 낸 리콜 중 결함 설명에 ambulance, fire truck, emergency vehicle, bus, coach, shuttle이 나오는 것도 뺀다.
  - 휠체어 개조 미니밴(Braun, VMI)은 개인이 사므로 남긴다. F-250~F-450 SD 픽업과 Transit, Sprinter, ProMaster 밴도 남긴다.
  - 실측 결과 4,188건 중 44건이 빠졌다.
- **오토바이 (사용자가 고른 방식 A에 포함):** Harley-Davidson과, Honda·BMW 안의 오토바이 모델은 그대로 둔다. 따로 가려내지 않는다. 다른 오토바이 전용 브랜드(Kawasaki, Yamaha, Indian 등)는 이번 범위가 아니다.

2026-12-21 실측 (위 필터와 제외 규칙 적용): 리콜 4,188건, 브랜드 48, 모델 1,451, 모델·연식 5,754. `MIN_COUNT = 3000`은 이 값의 약 72%다.

정규화: 원본은 "리콜 × 차종 × 연식" 한 행씩이다. `fetch`가 리콜 번호(CAMPNO)로 묶어 **리콜 1건 = 항목 1개**로 넘긴다.

```
{
  "id": "24V123000",            # CAMPNO
  "name": "Honda Accord airbag inflator may rupture",  # 텔레그램 '신규' 목록용 짧은 제목 (제조사 + 첫 차종 + 부품)
  "mfr": "American Honda Motor Co.",   # MFGNAME
  "component": "AIR BAGS:FRONTAL",     # COMPNAME (여러 개면 첫 값)
  "vehicles": [["HONDA","ACCORD",2018], ...],   # 정렬, 중복 제거
  "units": 123456,                     # POTAFF
  "report_date": "2024-02-15",         # RCDATE
  "owner_date": "2024-04-01",          # ODATE (없으면 "")
  "defect": "...", "consequence": "...", "remedy": "...", "notes": "...",
  "do_not_drive": false, "park_outside": false,
  "initiator": "MFR"                   # INFLUENCED_BY
}
```
REQUIRED = ("id", "vehicles", "defect", "report_date"). MIN_COUNT = 3000. 건수 급변(±30%) 검증은 엔진 기본값을 그대로 쓴다.

스냅샷: 엔진 방식대로 `data/us_recalls.json`에 저장·커밋한다 (예상 수 MB, 매일 차이는 신규 리콜 몇 건).

## 6. 페이지와 URL

모든 URL은 소문자, 공백·특수문자는 `-`인 슬러그. 끝에 `/`.

| 페이지 | URL | 수 | 내용 |
|---|---|---|---|
| 홈 | `/` | 1 | 내 차 찾기(제조사/모델/연식 드롭다운 + VIN 입력), 최근 30일 리콜, Do Not Drive 목록 바로가기, 브랜드 목록 |
| 제조사 | `/honda/` | 48 | 모델 목록(모델별 리콜 수, 최근 리콜일), 이 브랜드의 최근 리콜 10건, 위험 리콜 수 |
| 모델 | `/honda/accord/` | ~1,500 | 연식별 리콜 수 표, 연식 링크, 이 모델의 모든 리콜 요약 카드 |
| 모델·연식 | `/honda/accord/2018/` | ~6,000 | **핵심 랜딩.** "2018 Honda Accord recalls: N open campaigns" 제목, 리콜마다 요약 카드(무엇이 문제/위험/수리/할 일), 위험 배지, 이웃 연식 비교(2017·2019 리콜 수), VIN 확인 안내 |
| 리콜 건 | `/recall/24v123000/` | ~4,300 | 쉬운 요약 + 원문(defect/consequence/remedy/notes), 해당 차종·연식 전체 목록(링크), 날짜, 대상 대수, NHTSA 공식 페이지 링크 |
| 위험 리콜 | `/do-not-drive/`, `/park-outside/` | 2 | 해당 리콜 전체 목록 |
| 최근 리콜 | `/latest/` | 1 | 최근 90일 |
| 소개·면책 | `/about/` | 1 | 데이터 출처, 갱신 주기, NHTSA와 무관, 수리 여부는 공식 조회 |

- 리콜이 0건인 모델·연식은 데이터에 없으므로 페이지를 만들지 않는다.
- 모델 이름은 NHTSA 원문을 그대로 쓴다(ACCORD와 ACCORD HYBRID는 별개 모델). 합치지 않는다.
- 표시용 이름: 제목 케이스로 바꾸되 약어는 유지(BMW, GMC, RAM, MINI, CX-5 등). 매핑 표로 관리.
- 각 페이지: `<title>`, meta description, canonical(새 도메인), breadcrumb, JSON-LD BreadcrumbList, 하단 출처·면책 문구.
- 사이트맵 `sitemap.xml` 1개(5만 URL 한도 안), robots.txt. 엔진 `core.write_sitemap` 사용.

## 7. 쉬운 요약과 위험 표시

AI를 쓰지 않는다. 규칙으로 만든다.
- **부품 이름 → 쉬운 말:** COMPNAME 앞부분(`AIR BAGS`, `SERVICE BRAKES, HYDRAULIC`, `FUEL SYSTEM, GASOLINE`, `ELECTRICAL SYSTEM`, `STEERING`, `POWER TRAIN`, `BACK OVER PREVENTION` 등)을 "Airbags", "Brakes", "Fuel system", "Electrical", "Steering", "Transmission/drivetrain", "Rearview camera" 같은 쉬운 이름과 아이콘 하나로 바꾼다. 표에 없으면 원문을 제목 케이스로.
- **요약 카드 4줄:** What's wrong (defect 첫 문장, 200자 안), Risk (consequence), Fix (remedy 첫 문장, "free of charge" 포함 여부 표시), What to do (위험 등급별 고정 문구 + "Check your VIN" 링크).
- **위험 등급:** Do Not Drive → 빨강 "Do not drive", Park Outside → 주황 "Park outside (fire risk)", 그 외 consequence에 crash/fire/injury가 있으면 "Safety risk", 아니면 표시 없음.

## 8. 내 차 찾기 (브라우저 기능)

정적 페이지만으로 본문이 다 보이고, 아래는 덤이다 (캠핑 사이트와 같은 원칙).
- 홈의 제조사/모델/연식 드롭다운: 빌드 때 만든 `/index.json`(제조사→모델→연식 목록, 수십 KB)을 읽어 해당 모델·연식 페이지로 이동.
- VIN 입력: 브라우저에서 vPIC `https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/<VIN>?format=json` 호출(CORS 허용 확인함) → Make/Model/ModelYear를 얻어 우리 페이지로 이동. 모델 이름이 우리 목록과 정확히 안 맞으면 그 제조사 페이지로 보내고 "pick your model"을 안내. VIN은 서버로 보내지 않는다(우리 서버 없음).
- 모든 차량 페이지에 "Has your specific car been fixed? Check your VIN at nhtsa.gov/recalls" 안내.

## 9. 엔진 변경

- `run.py`: 지금은 `KEY_ENV` 환경변수가 없으면 실패한다. `KEY_ENV = None`이면 키 없이 `fetch(None)`을 부르도록 바꾼다. 캠핑 동작은 그대로.
- `core.http_get_json`은 JSON 전용이다. zip을 받는 `http_get_bytes`(같은 재시도 정책)를 추가한다.
- 파일 수 검사(19,000 초과 시 ValidationError)는 `run.py`의 빌드 직후, 사이트 공통으로 넣는다.
- `engine/sites/us_recalls.py`: `KEY_ENV=None`, `REQUIRED`, `MIN_COUNT`, `fetch`, `load_fixture`(TSV 샘플 파일), `normalize`, `build`. 필요하면 `us_recalls_assets/`(CSS/JS).
- 테스트: `tests/test_us_recalls.py` + `tests/fixtures/us_recalls_sample.tsv`(실제 파일에서 뽑은 수십 행: 위험 리콜, 여러 연식 걸친 리콜, 제외 대상 트럭·RV 포함). 필터, 묶기, 슬러그, 위험 등급, 페이지 생성 수, 얇은 페이지 없음(모든 연식 페이지에 요약 카드 ≥1)을 검사.

## 10. 배포와 운영

- 워크플로 `.github/workflows/us_recalls.yml`: 캠핑 워크플로를 복사. `SITE=us_recalls`, `SITE_URL: https://carrecalllookup.com`(파일에 직접), Pages 프로젝트 이름은 변수 `RECALLS_CF_PROJECT`.
- 시간: 매일 **10:30 UTC**(NHTSA 파일 갱신 08시 UTC 이후), 13:30 UTC 재시도. 캠핑(18:00 UTC)과 겹치지 않는다.
- concurrency 그룹은 `us_recalls`. 두 워크플로가 같은 저장소에 데이터 커밋을 하므로 기존 `git pull --rebase` 방식을 그대로 쓴다. `data/last_run.txt`는 두 사이트가 같이 쓰므로, 재시도 판단은 사이트별 파일 `data/last_run_<site>.txt`로 바꾼다 (캠핑도 함께 적용, 기존 파일은 유지).
- 텔레그램: 기존 `notify.py` 그대로. 보고에 "Do Not Drive 신규 N건"을 추가.
- 소유 확인: Google은 도메인 속성(DNS)으로 하면 태그가 필요 없다. Bing은 meta 태그 값이 나오면 `VERIFY_META`에 넣는다.

## 11. 사람이 할 일

1. Cloudflare Pages 프로젝트 생성(예: `us-recalls`, Direct Upload) → Custom domains에 `carrecalllookup.com`, `www.carrecalllookup.com` 추가. www는 Bulk Redirects로 루트에 301.
2. GitHub 변수 `RECALLS_CF_PROJECT` 등록 (Claude 토큰에 변수 쓰기 권한이 없음).
3. 첫 배포 후 Google Search Console(도메인 속성) + Bing Webmaster 등록, 사이트맵 제출.

## 12. 일정 (2주차)

- 월 12/21: 설계(이 문서), 구현 계획.
- 화~수: 수집·검증·페이지·테스트·워크플로.
- 목: 첫 배포, 사이트맵, 텔레그램.
- 금~토: 내 차 찾기(VIN·드롭다운), 쉬운 요약 다듬기, 위험 리콜 페이지.
- 일 12/27: 2주차 점검 리포트.

## 13. 만드는 사람이 정할 것

- 슬러그가 겹칠 때 처리, 리콜 페이지에 범위 밖 차종(트럭 등)을 표시할지 여부(표시하되 링크 없이 권장).
- 텔레그램 보고의 "Do Not Drive 신규 N건" 전달 방식, `last_run.txt`를 계속 같이 쓸지.

- CSS·디자인 세부 (깔끔한 단색 계열, 모바일 우선, 캠핑 사이트와 별개 스타일).
- 부품 이름 매핑 표의 구체 목록, 표시 이름 예외 목록.
- 요약 문장 자르기 규칙의 세부.
