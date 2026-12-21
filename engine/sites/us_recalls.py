"""EN 미국 자동차 리콜 사이트 (carrecalllookup.com): NHTSA 리콜 파일 → 정적 페이지.

원본은 "리콜 × 차종 × 연식" 한 줄씩인 탭 구분 파일(풀면 300MB 넘음)이라
zip 안의 파일을 한 줄씩 읽으며 범위 안의 줄만 남기고, 리콜 번호로 묶는다.
"""
import io
import re
import zipfile
from datetime import date

from engine import core
from engine.sites import us_recalls_text as T

KEY_ENV = None  # NHTSA 공개 파일: 키 필요 없음
REQUIRED = ("id", "vehicles", "defect", "report_date")
MIN_COUNT = 3000  # 2026-12-21 실측 4,188건의 약 72%
SITE_NAME = "Car Recall Lookup"
ZIP_URL = "https://static.nhtsa.gov/odi/ffdd/rcl/FLAT_RCL_POST_2010.zip"
MIN_YEAR = 2015

# 필드 위치 (0부터, RCL.txt 기준 29개 필드)
CAMPNO, MAKE, MODEL, YEAR, COMPNAME, MFGNAME, RCLTYPE, POTAFF, ODATE, INFLUENCED = 1, 2, 3, 4, 6, 7, 10, 11, 12, 13
RCDATE, DEFECT, CONSEQUENCE, REMEDY, NOTES, DO_NOT_DRIVE, PARK_OUTSIDE = 15, 19, 20, 21, 22, 27, 28
N_FIELDS = 29

BRANDS = frozenset({
    "ACURA", "ALFA ROMEO", "ASTON MARTIN", "AUDI", "BENTLEY", "BMW", "BUICK", "CADILLAC", "CHEVROLET",
    "CHRYSLER", "DODGE", "FERRARI", "FIAT", "FISKER", "FORD", "GENESIS", "GMC", "HARLEY-DAVIDSON", "HONDA",
    "HYUNDAI", "INFINITI", "JAGUAR", "JEEP", "KIA", "LAMBORGHINI", "LAND ROVER", "LEXUS", "LINCOLN", "LUCID",
    "MASERATI", "MAZDA", "MERCEDES-BENZ", "MINI", "MITSUBISHI", "NISSAN", "POLESTAR", "PORSCHE", "RAM",
    "RIVIAN", "ROLLS-ROYCE", "SCION", "SMART", "SUBARU", "TESLA", "TOYOTA", "VINFAST", "VOLKSWAGEN", "VOLVO",
})

# 상용 트럭·RV 섀시 모델 제외 (설계 문서 5장)
EXCLUDE_RE = re.compile(
    r"CHASSIS|CUTAWAY|STRIPPED|\bF-?53\b|\bF-?59\b|\bF-?[678]50\b|\bLCF\b|[456]500\s*HD|\b[456]500\b"
    r"|^V[NHA][LMRH]?\b|^VHD|^VAH|\bLOW CAB\b|\bMEDIUM DUTY\b"
)


# 브랜드별 상용 차종: 2015년 이후 섀시·버스로만 팔리는 모델 (같은 이름의 다른 브랜드 승용차와 섞이지 않게 브랜드별로)
_GM_COMMERCIAL = r"^[CG][345]500\b|[3456]500\s*[HX]D"
COMMERCIAL_BY_MAKE = {
    "FORD": re.compile(r"^E-?[1-4]50\b|^ECONOLINE|^F-?(?:550|600)\b|^ODYSSEY\b"),
    "CHEVROLET": re.compile(_GM_COMMERCIAL),
    "GMC": re.compile(_GM_COMMERCIAL),
    "MERCEDES-BENZ": re.compile(r"^TOURRIDER"),
    "VOLVO": re.compile(r"^V[NH]|^VAH"),  # Volvo 대형 트럭 VNL·VNR·VNX·VHD (승용차는 V60·V90처럼 숫자)
}

# 구급차·소방차·버스 제작사(차체 제작사)가 낸 리콜: 자동차 회사가 아닌 곳 + 이런 차를 말하는 결함 설명
_SPECIAL_BODY = re.compile(
    r"ambulance|fire (?:truck|apparatus|engine)|emergency vehicle|rescue vehicle|\bbus(?:es)?\b"
    r"|\bcoach(?:es)?\b|shuttle", re.I)
_AUTOMAKER_WORDS = tuple(sorted({b.lower() for b in BRANDS} | {
    "general motors", "chrysler", "fca", "stellantis", "daimler", "mercedes", "american honda",
    "jaguar land rover", "harley"}))


def _is_special_body(row):
    mfr = row[MFGNAME].lower()
    return not any(w in mfr for w in _AUTOMAKER_WORDS) and bool(_SPECIAL_BODY.search(row[DEFECT]))


_ID_RE = re.compile(r"^\d{2}[VEC][0-9A-Z]{6}$")  # 예: 23V283000, 21V00J000 (URL·파일 경로에 그대로 쓰므로 엄격히)
_REDUNDANT = re.compile(r"^REDUNDANT\s+", re.I)  # NHTSA가 중복 표시로 붙인 모델명 접두어


def in_scope(row, max_year):
    if len(row) < N_FIELDS or row[RCLTYPE] != "V" or row[MAKE] not in BRANDS:
        return False
    if not _ID_RE.match(row[CAMPNO].strip()) or not T.slug(row[MODEL]):
        return False
    y = row[YEAR]
    if not y.isdigit() or not MIN_YEAR <= int(y) <= max_year:
        return False
    model = row[MODEL].strip()
    if EXCLUDE_RE.search(model):
        return False
    rule = COMMERCIAL_BY_MAKE.get(row[MAKE])
    if rule and rule.search(model):
        return False
    return not _is_special_body(row)


def group_rows(lines, max_year):
    """범위 안의 줄만 리콜 번호별로 묶는다. 처음 나온 순서를 유지한다."""
    camps = {}
    for line in lines:
        row = line.rstrip("\r\n").split("\t")
        if len(row) > MODEL:
            row[MODEL] = _REDUNDANT.sub("", row[MODEL].strip())
        if in_scope(row, max_year):
            camps.setdefault(row[CAMPNO], []).append(row)
    return list(camps.values())


def _stream(zip_bytes, max_year):
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z, z.open(z.namelist()[0]) as f:
        return group_rows(io.TextIOWrapper(f, encoding="utf-8", errors="replace", newline=""), max_year)


def fetch(key=None):
    return _stream(core.http_get_bytes(ZIP_URL), date.today().year + 1)


def load_fixture(path):
    with open(path, encoding="utf-8", errors="replace", newline="") as f:
        return group_rows(f, 2027)  # 테스트가 날짜에 따라 바뀌지 않게 고정


def _date(s):
    s = s.strip()
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) == 8 and s.isdigit() else ""


def _title(make, model, comp):
    return f"{T.make_name(make)} {T.model_name(model)} {T.component(comp)[0].lower()} recall"


# 원본은 UTF-8인데 일부 문장부호가 C1 제어문자(U+0080~009F, 원래 cp1252 글자)로 남아 있다: ’ “ ” • …
_CLEAN = {c: bytes([c]).decode("cp1252", "ignore") for c in range(0x80, 0xA0)}
_CLEAN[0xA0] = " "  # NBSP


def _text(s):
    return s.translate(_CLEAN).strip()


def normalize(rows):
    first = rows[0]
    vehicles = sorted({(r[MAKE], r[MODEL].strip(), int(r[YEAR])) for r in rows})
    units = first[POTAFF].strip()
    return {
        "id": first[CAMPNO].strip(),
        "name": _title(vehicles[0][0], vehicles[0][1], first[COMPNAME]),
        "mfr": _text(first[MFGNAME]),
        "component": _text(first[COMPNAME]),
        "vehicles": [list(v) for v in vehicles],
        "units": int(units) if units.isdigit() else 0,
        "report_date": _date(first[RCDATE]),
        "owner_date": _date(first[ODATE]),
        "defect": _text(first[DEFECT]),
        "consequence": _text(first[CONSEQUENCE]),
        "remedy": _text(first[REMEDY]),
        "notes": _text(first[NOTES]),
        "do_not_drive": any(r[DO_NOT_DRIVE].strip() == "Yes" for r in rows),
        "park_outside": any(r[PARK_OUTSIDE].strip() == "Yes" for r in rows),
        "initiator": first[INFLUENCED].strip(),
    }


def report_notes(items, added):
    n = sum(1 for it in added if it.get("do_not_drive"))
    return [f"Do Not Drive 신규 {n}건"] if n else []


def build(items, out_dir, base_url, coupang_url, sample=False, extras=None):
    from engine.sites import us_recalls_pages as P
    return P.build_site(items, out_dir, base_url, sample)
