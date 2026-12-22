"""캠핑장 사이트의 바깥 데이터와 계산: 일출·일몰, 근교 도시, 예약 경로, 반려동물 동반 장소, 국립공원 요금, 자연휴양림.

모두 '있으면 보여 주고, 없거나 실패하면 조용히 빠지는' 부가 정보다. 본 빌드를 멈추게 하지 않는다.
"""
import csv
import io
import json
import math
import re
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from engine.core import http_get_json

KST = timezone(timedelta(hours=9))


# ---------- 일출·일몰 (NOAA 계산식, API 불필요) ----------

def sun_times(lat, lng, day):
    """그날의 일출·일몰 시각(KST, 'HH:MM'). 극지방처럼 해가 안 뜨거나 지지 않으면 (None, None)."""
    n = day.timetuple().tm_yday
    g = 2 * math.pi / 365 * (n - 1)
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                    - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    la = math.radians(lat)
    cos_h = (math.cos(math.radians(90.833)) / (math.cos(la) * math.cos(decl)) - math.tan(la) * math.tan(decl))
    if not -1 <= cos_h <= 1:
        return None, None
    ha = math.degrees(math.acos(cos_h))
    rise = 720 - 4 * (lng + ha) - eqt + 540   # 분, KST(+9h)
    sset = 720 - 4 * (lng - ha) - eqt + 540

    def hm(m):
        m = int(round(m)) % 1440
        return f"{m // 60:02d}:{m % 60:02d}"
    return hm(rise), hm(sset)


def km(a_lat, a_lng, b_lat, b_lng):
    la1, lo1, la2, lo2 = map(math.radians, (a_lat, a_lng, b_lat, b_lng))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


# ---------- 도시 근교 ----------

CITIES = [  # (슬러그, 이름, 위도, 경도) — 시청 기준
    ("seoul", "서울", 37.5665, 126.9780), ("incheon", "인천", 37.4563, 126.7052),
    ("suwon", "수원", 37.2636, 127.0286), ("daejeon", "대전", 36.3504, 127.3845),
    ("daegu", "대구", 35.8714, 128.6014), ("gwangju", "광주", 35.1595, 126.8526),
    ("busan", "부산", 35.1796, 129.0756), ("ulsan", "울산", 35.5384, 129.3114),
]
NEAR_KM = 100
NEAR_MAX = 240


def near_city(items, lat, lng, limit_km=NEAR_KM):
    rows = [(km(lat, lng, c["lat"], c["lng"]), c) for c in items if c["lat"] and c["lng"]]
    return sorted((r for r in rows if r[0] <= limit_km), key=lambda r: r[0])  # 전부 (페이지에서 cap만큼 보여 준다)


# ---------- 예약 경로 ----------

PLATFORMS = [  # (주소에 들어 있는 글자, 표시 이름, 조건 슬러그)
    ("booking.naver.com", "네이버 예약", "naver"), ("map.naver.com", "네이버 예약", "naver"),
    ("naver.me", "네이버 예약", "naver"), ("cafe.naver.com", "네이버 카페", ""),
    ("camfit.co.kr", "캠핏", ""), ("thankqcamping.com", "땡큐캠핑", ""),
    ("knps.or.kr", "국립공원 예약", ""), ("foresttrip.go.kr", "숲나들e", ""),
]


def platform(url):
    u = (url or "").lower()
    for key, name, slug in PLATFORMS:
        if key in u:
            return name, slug
    return ("홈페이지 예약", "") if u.startswith("http") else ("", "")


# ---------- 공통: 관광공사 API 목록 받기 ----------

RETRY_WAIT = 3  # 초. 목록 한 쪽이 끊기면 잠깐 쉬고 다시 받는다


def _get_retry(get, url, tries=3):
    """관광공사 목록은 10쪽 중 1~2쪽이 '연결 끊김'으로 실패한다 (2026-12-22 GitHub 러너에서 두 번 재현).
    get 자체는 짧게 한 번만 시도하므로 쪽마다 몇 번 더 시도한다."""
    for attempt in range(tries):
        try:
            return get(url)
        except Exception:  # noqa: BLE001
            if attempt == tries - 1:
                raise
            time.sleep(RETRY_WAIT)


def _tour_list(url_base, key, params, get, deadline, per=1000, max_pages=15):
    out, page = [], 1
    while page <= max_pages and time.time() < deadline:
        q = urllib.parse.urlencode(dict(params, serviceKey=key, numOfRows=per, pageNo=page,
                                        MobileOS="ETC", MobileApp="site-engine", _type="json"))
        data = _get_retry(get, f"{url_base}?{q}")
        if "response" not in data:
            raise PermissionError("unregistered")
        body = data["response"]["body"]
        got = body["items"]["item"] if body.get("items") else []
        got = got if isinstance(got, list) else [got]
        out += got
        if not got or len(out) >= int(body.get("totalCount") or 0):
            break
        page += 1
    return out


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _is_unregistered(e):
    return isinstance(e, PermissionError) or "403" in str(e) or "401" in str(e)


# ---------- 반려동물 동반 장소 (한국관광공사 반려동물 동반여행 서비스) ----------

PET_API = "https://apis.data.go.kr/B551011/KorPetTourService2"
PET_TYPES = {"12": "관광지", "14": "문화시설", "28": "레포츠", "32": "숙박", "39": "음식점"}  # 38 쇼핑(백화점·체인점)은 뺀다


def fetch_pet_places(key, get, deadline):
    rows = _tour_list(f"{PET_API}/areaBasedList2", key, {"arrange": "C"}, get, deadline)
    out = []
    for r in rows:
        lat, lng = _num(r.get("mapy")), _num(r.get("mapx"))
        t = PET_TYPES.get(str(r.get("contenttypeid")))
        if lat and lng and t and r.get("title"):
            img = (r.get("firstimage") or "").strip() if r.get("cpyrhtDivCd") == "Type1" else ""  # 공공누리 1유형만
            out.append({"id": str(r["contentid"]), "t": t, "n": r["title"].strip(), "a": (r.get("addr1") or "").strip(),
                        "lat": round(lat, 5), "lng": round(lng, 5), "img": img})
    return out


def pet_nearby(camp, places, radius=15, limit=6):
    if not (camp["lat"] and camp["lng"]):
        return []
    rows = [(km(camp["lat"], camp["lng"], p["lat"], p["lng"]), p) for p in places if p["t"] != "숙박"]
    return sorted((r for r in rows if r[0] <= radius), key=lambda r: r[0])[:limit]


def _norm(s):
    return re.sub(r"[\s()\[\]·.,]|캠핑장|오토캠핑장|야영장|글램핑", "", s or "")


def pet_match(camp, places, radius_km=0.4):
    """같은 캠핑장이 반려동물 동반여행 데이터에도 있으면 그 항목 (좌표 400m 안 + 이름 겹침)."""
    if not (camp["lat"] and camp["lng"]):
        return None
    cn = _norm(camp["name"])
    for p in places:
        if p["t"] not in ("레포츠", "숙박") or abs(p["lat"] - camp["lat"]) > 0.01 or abs(p["lng"] - camp["lng"]) > 0.01:
            continue
        pn = _norm(p["n"])
        if km(camp["lat"], camp["lng"], p["lat"], p["lng"]) <= radius_km and pn and cn and (pn in cn or cn in pn):
            return p
    return None


PET_FIELDS = [("acmpyTypeCd", "동반 구역"), ("acmpyPsblCpam", "동반 가능 동물"), ("acmpyNeedMtr", "필요 사항"),
              ("etcAcmpyInfo", "기타 안내"), ("relaPosesFclty", "반려동물 시설"), ("relaRntlPrdlst", "대여 용품"),
              ("relaAcdntRiskMtr", "사고 예방 안내")]


def fetch_pet_detail(key, content_id, get):
    q = urllib.parse.urlencode({"serviceKey": key, "MobileOS": "ETC", "MobileApp": "site-engine", "_type": "json",
                                "contentId": content_id})
    data = get(f"{PET_API}/detailPetTour2?{q}")
    body = data["response"]["body"]
    it = body["items"]["item"] if body.get("items") else []
    it = it[0] if isinstance(it, list) and it else (it or {})
    return {label: re.sub(r"\s+", " ", str(it.get(k) or "")).strip()[:300]
            for k, label in PET_FIELDS if str(it.get(k) or "").strip()}


# ---------- 국립공원 야영장 요금 (국립공원공단 예약시설상세정보, CSV 파일) ----------

KNPS_PK, KNPS_DETAIL = "15165126", "uddi:dac12937-0f1a-4354-b1dd-90f206d34989"


def _download_file_data(pk, detail_pk, opener=urllib.request.urlopen):
    info_url = (f"https://www.data.go.kr/tcs/dss/selectFileDataDownload.do?publicDataPk={pk}"
                f"&publicDataDetailPk={urllib.parse.quote(detail_pk)}&fileDetailSn=1")
    with opener(info_url, timeout=30) as r:
        info = json.loads(r.read().decode("utf-8"))
    fid = info["atchFileId"]
    with opener(f"https://www.data.go.kr/cmm/cmm/fileDownload.do?atchFileId={fid}&fileDetailSn=1", timeout=60) as r:
        return r.read().decode("utf-8-sig")


def _won(v):
    try:
        return int(str(v).replace(",", "").strip())
    except ValueError:
        return None


def parse_knps(text):
    """CSV → 시설별 요약 {(국립공원, 시설명): {...}}"""
    fac = {}
    for r in csv.DictReader(io.StringIO(text)):
        k = (r.get("국립공원명", "").strip(), r.get("시설명", "").strip())
        if not all(k):
            continue
        f = fac.setdefault(k, {"park": k[0], "name": k[1], "addr": r.get("주소", "").strip(), "kinds": {},
                               "inout": "", "rules": "", "amen": ""})
        kind = re.sub(r"\(.*?\)", "", r.get("상세유형", "")).strip() or "영지"
        wd, we = _won(r.get("주중요금(원)")), _won(r.get("주말성수기요금(원)"))
        g = f["kinds"].setdefault(kind, {"n": 0, "wd": [], "we": []})
        g["n"] += 1
        if wd:
            g["wd"].append(wd)
        if we:
            g["we"].append(we)
        for fld, col in (("inout", "입퇴실정보"), ("rules", "이용조건"), ("amen", "편의시설정보")):
            v = re.sub(r"\s+", " ", r.get(col, "") or "").strip()
            if v and len(v) > len(f[fld]):
                f[fld] = v[:400]
    out = []
    for f in fac.values():
        kinds = []
        for kind, g in f["kinds"].items():
            kinds.append({"kind": kind, "n": g["n"],
                          "wd": [min(g["wd"]), max(g["wd"])] if g["wd"] else None,
                          "we": [min(g["we"]), max(g["we"])] if g["we"] else None})
        f["kinds"] = sorted(kinds, key=lambda x: -x["n"])
        out.append(f)
    return out


def knps_match(camps, facilities):
    """국립공원 시설 → 고캠핑 캠핑장 id. 시설명 핵심어가 이름에 있고, 공원명 또는 시군구가 맞아야 한다."""
    pool = [c for c in camps if "knps" in c.get("resve_url", "") or "국립" in c.get("fdiv", "")
            or "국립공원" in c["name"]]
    result = {}
    for f in facilities:
        core = re.sub(r"\s|야영장|자동차|캠핑장", "", f["name"])
        if len(core) < 2:
            continue
        sgg = (f["addr"].split() + ["", ""])[1]
        for c in pool:
            cname = re.sub(r"\s", "", c["name"])
            if core in cname and (f["park"] in cname or (sgg and sgg == c["sigungu"])):
                result.setdefault(c["id"], f)
                break
    return result


# ---------- 자연휴양림 (전국휴양림표준데이터 API, 활용신청 필요) ----------

FOREST_API = "http://api.data.go.kr/openapi/tn_pubr_public_rcrfrst_api"


def _pick(r, *keys, contains=None):
    for k in keys:
        if str(r.get(k) or "").strip():
            return str(r[k]).strip()
    if contains:
        for k, v in r.items():
            if contains(k, str(v or "")):
                return str(v).strip()
    return ""


def parse_forest(r):
    """표준데이터 항목 → 휴양림. 항목 이름이 기관마다 조금씩 달라 넉넉하게 찾는다."""
    name = _pick(r, "rcrfrstNm", "hyulmNm", "fcltyNm", contains=lambda k, v: k.endswith("Nm") and "휴양림" in v)
    lat, lng = _num(_pick(r, "latitude", "lat")), _num(_pick(r, "longitude", "lot", "lng"))
    if not (name and lat and lng):
        return None
    return {"id": re.sub(r"\W", "", name) + f"{lat:.3f}", "n": name, "lat": round(lat, 5), "lng": round(lng, 5),
            "a": _pick(r, "rdnmadr", "lnmadr"), "tel": _pick(r, "telephoneNumber", "phoneNumber", "rcrfrstTelno"),
            "home": _pick(r, "homepageUrl", "hmpgAddr"), "kind": _pick(r, "rcrfrstType", "rcrfrstSe", "rcrfrstDivNm"),
            "fee": _pick(r, "admfee", "entrcFee", "admissionFee"), "stay": _pick(r, "stayngPosblYn", "stayngPosblAt", "lodgePosblAt"),
            "fac": _pick(r, "mainFcltyNm", "fcltyInfo")[:200]}


def fetch_forests(key, get, deadline):
    out, page = [], 1
    while page <= 5 and time.time() < deadline:
        q = urllib.parse.urlencode({"serviceKey": key, "pageNo": page, "numOfRows": 500, "type": "json"})
        data = _get_retry(get, f"{FOREST_API}?{q}")
        # 표준데이터 API는 {"response": …} 없이 {"header", "body"}로 준다. 미등록 키는
        # {"OpenAPI_ServiceResponse": …}로 온다.
        data = data.get("response", data)
        if "body" not in data:
            raise PermissionError("unregistered")
        body = data.get("body") or {}
        got = body.get("items") or []
        got = got.get("item", []) if isinstance(got, dict) else got
        got = got if isinstance(got, list) else [got]
        out += [f for f in map(parse_forest, got) if f]
        if not got or page * 500 >= int(body.get("totalCount") or 0):
            break
        page += 1
    return dedupe_forests(list({f["id"]: f for f in out}.values()))


def _forest_base(name):
    return re.sub(r"\(.*?\)|\s", "", name)


def dedupe_forests(forests, within_km=2.0):
    """같은 휴양림을 두 기관이 따로 올린 것(예: '자굴산 자연휴양림'·'자굴산자연휴양림(의령)', 2026-12-22 13쌍)을
    하나로. 괄호 없는 이름을 남기고, 빈 항목은 다른 쪽 값으로 채운다."""
    out = []
    for f in sorted(forests, key=lambda f: ("(" in f["n"], "휴양림" not in f["n"], f["n"])):
        addr = re.sub(r"\s", "", f.get("a") or "")

        def is_same(o):
            d = km(o["lat"], o["lng"], f["lat"], f["lng"])
            return ((_forest_base(o["n"]) == _forest_base(f["n"]) and d <= within_km)
                    or (addr and addr == re.sub(r"\s", "", o.get("a") or ""))  # 이름 순서만 다른 곳 (갈모봉·고성갈모봉)
                    or d <= 0.3)
        same = next((o for o in out if is_same(o)), None)
        if same is None:
            out.append(dict(f))
        else:
            for k, v in f.items():
                if v and not same.get(k):
                    same[k] = v
    return out


def fee_short(fee, limit=30):
    """입장료 원문(요금표 통째인 곳이 많다)을 한 줄로: '어른 1,000원 등'."""
    fee = re.sub(r"\s+", " ", fee or "").strip()
    if len(fee) <= 20:
        return fee
    m = re.search(r"어른\s*([\d,]+)\s*원", fee)
    if m:
        return f"어른 {int(m.group(1).replace(',', '')):,}원 등"
    return fee[:limit].rstrip() + "…"


def addr_region(addr):
    """주소의 첫 단어(시도)를 고캠핑 시도 이름에 맞춘다."""
    first = (addr.split() or [""])[0]
    alias = {"서울": "서울특별시", "부산": "부산광역시", "대구": "대구광역시", "인천": "인천광역시", "광주": "광주광역시",
             "대전": "대전광역시", "울산": "울산광역시", "세종": "세종특별자치시", "경기": "경기도", "강원": "강원특별자치도",
             "강원도": "강원특별자치도", "충북": "충청북도", "충남": "충청남도", "전북": "전북특별자치도", "전라북도": "전북특별자치도",
             "전남": "전라남도", "전라남도": "전라남도", "경북": "경상북도", "경남": "경상남도", "제주": "제주특별자치도", "제주도": "제주특별자치도"}
    return alias.get(first, first)


# ---------- 한 번에 모으기 ----------

PET_DETAILS_PER_RUN = 250


def collect(key, items, cache, get, deadline_s=300, opener=urllib.request.urlopen, today=None):
    """cache(dict)는 data/ 에 저장되는 이전 결과. 실패한 항목은 이전 결과를 그대로 쓴다. (notes, cache) 반환."""
    notes = []
    deadline = time.time() + deadline_s
    today = today or datetime.now(KST).date()

    # 반려동물 동반 장소: 하루 한 번 목록(약 10회 호출), 상세는 캠핑장과 겹치는 곳만 처음 한 번
    try:
        places = fetch_pet_places(key, get, deadline)
        if len(places) > 100:
            cache["pets"] = places
        notes.append(f"반려동물 동반 장소 {len(places):,}곳")
    except Exception as e:  # noqa: BLE001
        notes.append("반려동물 동반여행 API 미신청" if _is_unregistered(e) else f"반려동물 장소 실패: {type(e).__name__}")
    details = cache.setdefault("pet_detail", {})
    places = cache.get("pets") or []
    want = []  # 상세(동반 조건)를 받을 곳: 캠핑장과 겹치는 곳 먼저, 그다음 여행지
    for c in items:
        m = pet_match(c, places) if c["pets"].startswith("가능") else None
        if m:
            want.append(m["id"])
    want += [p["id"] for p in places if p["t"] != "숙박"]
    new = 0
    for pid in dict.fromkeys(want):
        if time.time() > deadline or new >= PET_DETAILS_PER_RUN:
            break
        if pid in details:
            continue
        try:
            details[pid] = fetch_pet_detail(key, pid, get)
            new += 1
        except Exception:  # noqa: BLE001
            break
    for gone in set(details) - {p["id"] for p in places}:
        del details[gone]
    if new:
        notes.append(f"반려동물 동반 조건 {new}곳 추가 (누적 {len(details):,}곳)")

    # 국립공원 요금: 파일을 받아 시설별로 요약 (실패하면 지난 결과 유지)
    try:
        cache["knps"] = parse_knps(_download_file_data(KNPS_PK, KNPS_DETAIL, opener))
        notes.append(f"국립공원 야영장 {len(cache['knps'])}곳 요금")
    except Exception as e:  # noqa: BLE001
        notes.append(f"국립공원 요금 파일 실패({type(e).__name__}), 지난 자료 사용")

    # 자연휴양림
    try:
        forests = fetch_forests(key, get, deadline)
        if forests:
            cache["forests"] = forests
        notes.append(f"자연휴양림 {len(forests)}곳")
    except Exception as e:  # noqa: BLE001
        notes.append("휴양림: 전국휴양림표준데이터 API 미신청 (신청하면 자동으로 켜짐)" if _is_unregistered(e)
                     else f"휴양림 실패: {type(e).__name__}")
    cache["updated"] = today.isoformat()
    return notes, cache
