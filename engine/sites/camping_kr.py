"""KR 캠핑장 사이트: 고캠핑 + 국립공원 야영장 (+ 반려동물 동반여행은 조건 카테고리 중 하나) → 정적 페이지.

페이지는 정적 HTML이라 검색엔진이 그대로 읽는다. 지도·검색·정렬·내 주변은 브라우저에서만 동작하는 덤이며,
실패해도 본문(목록·상세 정보)은 정상으로 보인다.
"""
import html as htmllib
import json
import math
import os
import pathlib
import re
import shutil
import time
import urllib.parse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

from engine import core
from engine.sites import camping_kr_extra as X
from engine.core import esc, http_get_json, write_page

KEY_ENV = "DATA_GO_KR_KEY"
USE_SNAPSHOT_IF_DOWN = True  # 공공데이터포털이 GitHub 러너에서 자주 멈춘다 (2026-12-23~24 네 번)
REQUIRED = ("id", "name", "do", "addr")
MIN_COUNT = 500
SITE_NAME = "캠핑장 찾기"
CONTACT_EMAIL = "contact@campingkr.com"   # Cloudflare Email Routing으로 운영자 메일로 전달 (받기 전용)
SOURCE = "한국관광공사 고캠핑 정보 조회서비스·반려동물 동반여행 서비스, 국립공원공단 예약시설상세정보 (공공데이터포털)"
API = "https://apis.data.go.kr/B551011/GoCamping/basedList"
IMAGE_API = "https://apis.data.go.kr/B551011/GoCamping/imageList"
WEATHER_API = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst"
ASSETS = pathlib.Path(__file__).parent / "camping_kr_assets"
ROOT_FILES = pathlib.Path(__file__).parent / "camping_kr_root"  # 사이트 맨 위 주소에 그대로 나가는 파일(아이콘)

# 카카오 지도 JavaScript 키: 웹페이지에 공개되는 값이며, 카카오 개발자 콘솔에 등록한 도메인에서만 동작한다
KAKAO_JS_KEY = os.environ.get("KAKAO_JS_KEY") or "7a8b9a4e4e0d4abbb6ded8299e712555"  # campingkr.com 등록 키 (2026-12-21)

# API에 옛 이름과 새 이름이 섞여 온다 → 하나로 합친다 (안 그러면 같은 주소에 페이지가 덮어써짐)
DO_CANON = {
    "강원도": "강원특별자치도", "전라북도": "전북특별자치도", "제주도": "제주특별자치도",
    "서울시": "서울특별시", "부산시": "부산광역시", "대구시": "대구광역시", "인천시": "인천광역시",
    "대전시": "대전광역시", "울산시": "울산광역시", "세종시": "세종특별자치시",
}

DO_SLUG = {
    "서울특별시": "seoul", "부산광역시": "busan", "대구광역시": "daegu", "인천광역시": "incheon",
    "광주광역시": "gwangju", "대전광역시": "daejeon", "울산광역시": "ulsan", "세종특별자치시": "sejong",
    "경기도": "gyeonggi", "강원특별자치도": "gangwon", "충청북도": "chungbuk", "충청남도": "chungnam",
    "전북특별자치도": "jeonbuk", "전라남도": "jeonnam", "전남광주통합특별시": "jeonnam-gwangju",
    "경상북도": "gyeongbuk", "경상남도": "gyeongnam", "제주특별자치도": "jeju",
}

# 검색엔진 소유 확인 태그 (Google Search Console / 네이버 서치어드바이저)
VERIFY_META = (
    '<meta name="google-site-verification" content="5sPnUTymWE3XDvnvt8dhxr4hCkepRWbHeUGcq1pkQV4">'
    '<meta name="naver-site-verification" content="5743db90a5923ae69e0dc9b1f3e22c61d4b4707b">'
    '<meta name="naver-site-verification" content="0b91df9f1feb6664c71f358ca53f7d21aab1a1fd">'  # campingkr.com (2026-12-21)
)

PUBLIC_DIV = {"공립", "지자체", "국립", "국립공원", "자연휴양림", "국민여가"}


def _total(c):
    return sum((c.get("sites") or {}).values())


# (슬러그, 이름, 조건) — 목록 페이지는 3곳 이상일 때만 만든다 (빈 페이지 금지)
FACETS = [
    ("pet", "반려동물 동반", lambda c: c["pets"].startswith("가능")),
    ("bigdog", "중대형견도 가능", lambda c: c["pets"] == "가능"),
    ("glamping", "글램핑", lambda c: "글램핑" in c["types"]),
    ("caravan", "카라반", lambda c: "카라반" in c["types"]),
    ("auto", "자동차야영장", lambda c: "자동차야영장" in c["types"]),
    ("valley", "계곡", lambda c: "계곡" in c["env"]),
    ("beach", "해변", lambda c: "해변" in c["env"]),
    ("electric", "전기 사용 가능", lambda c: "전기" in c["facilities"]),
    ("equip", "장비 대여", lambda c: bool(c.get("equip"))),
    ("online", "온라인 예약", lambda c: "온라인실시간예약" in c.get("resve", [])),
    ("program", "체험 프로그램", lambda c: bool(c.get("program"))),
    ("trailer", "트레일러 동반", lambda c: bool(c.get("trailer"))),
    ("public", "국립·공립", lambda c: c.get("fdiv") in PUBLIC_DIV or "knps.or.kr" in c["resve_url"]),
    ("forest", "휴양림 속 야영장", lambda c: "휴양림" in c["name"] or c.get("fdiv") == "자연휴양림"),
    ("small", "소규모(15사이트 이하)", lambda c: 0 < _total(c) <= 15),
    ("kids", "아이와 함께", lambda c: "놀이터" in c["facilities"] or "어린이놀이시설" in c.get("play", [])),
    ("winterready", "겨울 캠핑 준비(전기·온수)",
     lambda c: "전기" in c["facilities"] and "온수" in c["facilities"] and "겨울" in c["season"]),
]

# 테마 (API의 themaEnvrnCl 값) — 계절 검색어("가을 단풍 캠핑장")에 대응
THEMES = [
    ("summer", "여름 물놀이", "여름물놀이"), ("autumn", "가을 단풍", "가을단풍명소"),
    ("spring", "봄꽃 여행", "봄꽃여행"), ("winter", "겨울 눈꽃", "겨울눈꽃명소"),
    ("sunset", "일몰 명소", "일몰명소"), ("sunrise", "일출 명소", "일출명소"),
    ("walk", "걷기길", "걷기길"), ("fishing", "낚시", "낚시"),
    ("waterleisure", "수상레저", "수상레저"), ("activity", "액티비티", "액티비티"),
]
# 달마다 홈에 보여 줄 계절 테마
_W = ("winter", "겨울 눈꽃", "겨울눈꽃명소", "눈 덮인 숲에서 따뜻하게 쉬기 좋은 때입니다.")
_SP = ("spring", "봄꽃 여행", "봄꽃여행", "꽃이 피는 숲길을 걷기 좋은 때입니다.")
_SU = ("summer", "여름 물놀이", "여름물놀이", "계곡과 바다에서 더위를 식히기 좋은 때입니다.")
_AU = ("autumn", "가을 단풍", "가을단풍명소", "단풍이 물든 숲에서 쉬기 좋은 때입니다.")
SEASON = {1: _W, 2: _W, 3: _SP, 4: _SP, 5: _SP, 6: _SU, 7: _SU, 8: _SU, 9: _AU, 10: _AU, 11: _AU, 12: _W}
THEME_FACETS = [(s, n, (lambda raw: lambda c: raw in c["themes"])(raw)) for s, n, raw in THEMES]
ALL_FACETS = FACETS + THEME_FACETS
MIN_LIST = 3

# 조건에 맞춘 제휴 문구 (링크는 COUPANG_URL 하나)
AFF_TEXT = {
    "pet": "반려견 캠핑 용품 (리드줄·캠핑 매트·식기) 보러 가기",
    "glamping": "글램핑 가기 전 챙길 침구·보조 배터리 보러 가기",
    "caravan": "카라반 캠핑 용품 보러 가기",
    "winter": "겨울 캠핑 난방·방한 용품 보러 가기",
    "summer": "물놀이 용품·그늘막 보러 가기",
    "fishing": "낚시 용품 보러 가기",
    "electric": "캠핑용 전기 릴선·멀티탭·랜턴 보러 가기",
}
AFF_TEXT["bigdog"] = AFF_TEXT["pet"]
AFF_TEXT["winterready"] = AFF_TEXT["winter"]
AFF_DEFAULT = "텐트·타프·랜턴 등 캠핑용품 보러 가기"

SITE_KINDS = [("gnrlSiteCo", "일반"), ("autoSiteCo", "자동차"), ("glampSiteCo", "글램핑"),
              ("caravSiteCo", "카라반"), ("indvdlCaravSiteCo", "개인 카라반")]
SAFETY = [("extshrCo", "소화기"), ("frprvtWrppCo", "방화수"), ("frprvtSandCo", "방화사"), ("fireSensorCo", "화재감지기")]
BOTTOMS = [("siteBottomCl1", "잔디"), ("siteBottomCl2", "파쇄석"), ("siteBottomCl3", "데크"),
           ("siteBottomCl4", "자갈"), ("siteBottomCl5", "맨흙")]


def _split(s):
    return [x.strip() for x in (s or "").split(",") if x.strip()]


def _text(v, limit=None):
    t = htmllib.unescape(str(v or "")).replace("\r", "").strip()
    return t[:limit] if limit else t


def _int(v):
    try:
        return int(str(v).strip() or 0)
    except ValueError:
        return 0


def fetch(key):
    """전국 목록을 1,000건씩 페이지 호출로 받는다 (하루 4~5회 호출)."""
    items, page = [], 1
    while True:
        q = urllib.parse.urlencode({
            "serviceKey": key, "numOfRows": 1000, "pageNo": page,
            "MobileOS": "ETC", "MobileApp": "site-engine", "_type": "json",
        })
        data = http_get_json(f"{API}?{q}")
        if "response" not in data:  # 인증 오류는 OpenAPI_ServiceResponse 형식으로 온다
            raise RuntimeError(f"API 오류: {json.dumps(data, ensure_ascii=False)[:300]}")
        res = data["response"]
        if res["header"]["resultCode"] != "0000":
            raise RuntimeError(f"API 오류: {res['header']}")
        body = res["body"]
        got = body["items"]["item"] if body.get("items") else []  # 0건이면 items가 ""로 온다
        items += got if isinstance(got, list) else [got]
        if not got or len(items) >= int(body["totalCount"]):
            return items
        page += 1


def load_fixture(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _canon_do(v):
    v = (v or "").strip()
    return DO_CANON.get(v, v)


def normalize(r):
    def num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    img = (r.get("firstImageUrl") or "").strip()
    return {
        "id": str(r.get("contentId") or ""),
        "name": _text(r.get("facltNm")),
        "intro": _text(r.get("lineIntro"), 200),
        "desc": _text(r.get("intro"), 700),
        "feature": _text(r.get("featureNm"), 500),
        "do": _canon_do(r.get("doNm")),
        "sigungu": (r.get("sigunguNm") or "").strip(),
        "addr": _text(r.get("addr1")),
        "lat": num(r.get("mapY")),
        "lng": num(r.get("mapX")),
        "tel": (r.get("tel") or "").strip().strip("-").strip(),
        "homepage": (r.get("homepage") or "").strip(),
        "resve_url": (r.get("resveUrl") or "").strip(),
        "resve": _split(r.get("resveCl")),
        "image": img if img.startswith("http") else "",
        "types": _split(r.get("induty")),
        "env": _split(r.get("lctCl")),
        "facilities": _split(r.get("sbrsCl")),
        "extra": _text(r.get("sbrsEtc"), 200),
        "play": _split(r.get("posblFcltyCl")),
        "themes": _split(r.get("themaEnvrnCl")),
        "pets": (r.get("animalCmgCl") or "").strip(),
        "season": (r.get("operPdCl") or "").strip(),
        "days": (r.get("operDeCl") or "").strip(),
        "sites": {n: _int(r.get(k)) for k, n in SITE_KINDS if _int(r.get(k)) > 0},
        "bottom": {n: _int(r.get(k)) for k, n in BOTTOMS if _int(r.get(k)) > 0},
        "toilets": _int(r.get("toiletCo")),
        "showers": _int(r.get("swrmCo")),
        "brazier": (r.get("brazierCl") or "").strip(),
        "equip": _split(r.get("eqpmnLendCl")),
        "program": _text(r.get("exprnProgrm"), 200),
        "glamp_inner": _split(r.get("glampInnerFclty")),
        "carav_inner": _split(r.get("caravInnerFclty")),
        "trailer": (r.get("trlerAcmpnyAt") or "") == "Y",
        "carav_ok": (r.get("caravAcmpnyAt") or "") == "Y",
        "direction": _text(r.get("direction"), 500),
        "modified": (r.get("modifiedtime") or "")[:10],
        "fdiv": (r.get("facltDivNm") or "").strip(),
        "status": (r.get("manageSttus") or "").strip(),
        "hvof": [(r.get("hvofBgnde") or "").strip()[:10], (r.get("hvofEnddle") or "").strip()[:10]],
        "spacing": _int(r.get("sitedStnc")),
        "insured": (r.get("insrncAt") or "") == "Y",
        "safety": {n: _int(r.get(k)) for k, n in SAFETY if _int(r.get(k)) > 0},
    }


# ---------- 부가 데이터: 사진 갤러리, 날씨 (실패해도 빌드는 계속) ----------

IMAGE_CACHE = "camping_kr_images.json"
EXTRA_CACHE = "camping_kr_extra.json"  # 반려동물 동반 장소·조건, 국립공원 요금, 휴양림
IMAGES_PER_RUN = 300     # 개발계정 하루 1,000건 안: 목록 4회 + 사진 300회 (재시도 실행이 있어도 여유)
EXTRA_DEADLINE = 240     # 부가 데이터 수집 최대 시간(초)


def _quick_json(url):
    """부가 데이터용: 재시도 없이 짧게. 본 수집(fetch)과 달리 실패해도 된다."""
    return http_get_json(url, retries=1, timeout=20)


def fetch_images(key, items, cache, budget=IMAGES_PER_RUN, deadline=None, get=_quick_json):
    """캠핑장별 사진 목록을 하루 budget곳씩 나눠 받는다. 새 캠핑장, 정보가 바뀐 캠핑장 순."""
    deadline = deadline or time.time() + EXTRA_DEADLINE
    live = {c["id"]: c for c in items}
    for gone in set(cache) - set(live):
        del cache[gone]
    todo = [c for c in items if c["id"] not in cache or cache[c["id"]].get("m") != c["modified"]]
    todo.sort(key=lambda c: (c["id"] in cache, c["id"]))
    done = fails = 0
    for c in todo[:budget]:
        if time.time() > deadline or fails >= 3:
            break
        q = urllib.parse.urlencode({"serviceKey": key, "numOfRows": 20, "pageNo": 1, "MobileOS": "ETC",
                                    "MobileApp": "site-engine", "_type": "json", "contentId": c["id"]})
        try:
            data = get(f"{IMAGE_API}?{q}")
            body = data["response"]["body"]
            got = body["items"]["item"] if body.get("items") else []
            got = got if isinstance(got, list) else [got]
            cache[c["id"]] = {"m": c["modified"], "u": [g["imageUrl"] for g in got if g.get("imageUrl")][:12]}
            done += 1
            fails = 0
        except Exception:  # noqa: BLE001
            fails += 1
    left = sum(1 for c in items if c["id"] not in cache)
    return f"사진 목록 {done}곳 갱신 (아직 안 받은 곳 {left}곳)"


def kma_grid(lat, lng):
    """위경도 → 기상청 단기예보 격자 (기상청 공식 LCC 변환)."""
    RE, GRID, SLAT1, SLAT2, OLON, OLAT, XO, YO = 6371.00877, 5.0, 30.0, 60.0, 126.0, 38.0, 43, 136
    D = math.pi / 180.0
    re = RE / GRID
    s1, s2, olon, olat = SLAT1 * D, SLAT2 * D, OLON * D, OLAT * D
    sn = math.log(math.cos(s1) / math.cos(s2)) / math.log(
        math.tan(math.pi * 0.25 + s2 * 0.5) / math.tan(math.pi * 0.25 + s1 * 0.5))
    sf = math.pow(math.tan(math.pi * 0.25 + s1 * 0.5), sn) * math.cos(s1) / sn
    ro = re * sf / math.pow(math.tan(math.pi * 0.25 + olat * 0.5), sn)
    ra = re * sf / math.pow(math.tan(math.pi * 0.25 + lat * D * 0.5), sn)
    theta = lng * D - olon
    if theta > math.pi:
        theta -= 2 * math.pi
    if theta < -math.pi:
        theta += 2 * math.pi
    theta *= sn
    return int(ra * math.sin(theta) + XO + 0.5), int(ro - ra * math.cos(theta) + YO + 0.5)


def parse_forecast(rows):
    """단기예보 항목 → 날짜별 요약 [{date, tmin, tmax, pop, sky}] (최대 3일)."""
    days = defaultdict(lambda: {"tmp": [], "pop": 0, "sky": [], "pty": []})
    for r in rows:
        d, cat, v = r.get("fcstDate"), r.get("category"), r.get("fcstValue")
        if not d:
            continue
        x = days[d]
        try:
            if cat == "TMP":
                x["tmp"].append(float(v))
            elif cat == "TMN":
                x["tmin"] = float(v)
            elif cat == "TMX":
                x["tmax"] = float(v)
            elif cat == "POP":
                x["pop"] = max(x["pop"], int(v))
            elif cat == "SKY" and 900 <= int(r.get("fcstTime", "0")) <= 1800:
                x["sky"].append(int(v))
            elif cat == "PTY" and int(v) > 0:
                x["pty"].append(int(v))
        except ValueError:
            continue
    out = []
    for d in sorted(days)[:3]:
        x = days[d]
        if not x["tmp"] and "tmin" not in x:
            continue
        tmin = x.get("tmin", min(x["tmp"]) if x["tmp"] else None)
        tmax = x.get("tmax", max(x["tmp"]) if x["tmp"] else None)
        if x["pty"]:
            snow = any(p in (3, 7) for p in x["pty"]) and not any(p in (1, 2, 4, 5, 6) for p in x["pty"])
            sky = "눈" if snow else "비"
        else:
            avg = sum(x["sky"]) / len(x["sky"]) if x["sky"] else 1
            sky = "맑음" if avg < 2 else ("구름많음" if avg < 3.5 else "흐림")
        out.append({"date": f"{d[:4]}-{d[4:6]}-{d[6:]}", "tmin": tmin, "tmax": tmax, "pop": x["pop"], "sky": sky})
    return out


UNREGISTERED = "날씨: 기상청 단기예보 API 미신청 (공공데이터포털에서 활용신청하면 자동으로 켜짐)"


def fetch_weather(key, items, deadline=None, get=_quick_json, now=None):
    """시군구마다 한 번 호출해 3일 예보를 받는다. 키가 기상청 API에 등록되지 않았으면 조용히 건너뛴다."""
    deadline = deadline or time.time() + EXTRA_DEADLINE
    now = now or datetime.now(timezone(timedelta(hours=9)))
    base = now if now.hour >= 3 else now - timedelta(days=1)  # 02시 발표분은 02:10 이후 제공
    base_date = base.strftime("%Y%m%d")
    groups = defaultdict(list)
    for c in items:
        if c["lat"] and c["lng"]:
            groups[(c["do"], c["sigungu"])].append(c)
    result, fails = {}, 0
    for (do, sgg), cs in sorted(groups.items()):
        if time.time() > deadline or fails >= 3:
            break
        lat = sum(c["lat"] for c in cs) / len(cs)
        lng = sum(c["lng"] for c in cs) / len(cs)
        nx, ny = kma_grid(lat, lng)
        q = urllib.parse.urlencode({"serviceKey": key, "numOfRows": 1000, "pageNo": 1, "dataType": "JSON",
                                    "base_date": base_date, "base_time": "0200", "nx": nx, "ny": ny})
        try:
            data = get(f"{WEATHER_API}?{q}")
            if "response" not in data:  # 미등록 키 등 → 더 시도하지 않는다
                return {}, UNREGISTERED
            rows = data["response"]["body"]["items"]["item"]
            days = parse_forecast(rows)
            if days:
                result[f"{do}|{sgg}"] = days
            fails = 0
        except Exception as e:  # noqa: BLE001
            if "403" in str(e) or "401" in str(e):  # 미등록 키는 HTTP 403으로 온다
                return {}, UNREGISTERED
            fails += 1
    if not result:
        return {}, "날씨: 받지 못함 (다음 실행에서 다시 시도)"
    return ({"base": f"{base_date[:4]}-{base_date[4:6]}-{base_date[6:]} 02시", "areas": result},
            f"날씨 {len(result)}개 시군구")


def extras(key, items):
    """run.py가 부르는 부가 데이터 수집. 무엇이 실패해도 예외를 밖으로 내보내지 않는다."""
    path = core.DATA / IMAGE_CACHE
    try:
        images = json.loads(path.read_text("utf-8")) if path.exists() else {}
    except ValueError:
        images = {}
    notes, weather = [], {}
    if key:
        try:
            notes.append(fetch_images(key, items, images))
            core.DATA.mkdir(exist_ok=True)
            path.write_text(json.dumps(images, ensure_ascii=False, sort_keys=True, indent=0), "utf-8")
        except Exception as e:  # noqa: BLE001
            notes.append(f"사진 목록 실패: {type(e).__name__}")
        try:
            weather, note = fetch_weather(key, items)
            notes.append(note)
        except Exception as e:  # noqa: BLE001
            notes.append(f"날씨 실패: {type(e).__name__}")
    xpath = core.DATA / EXTRA_CACHE
    try:
        xc = json.loads(xpath.read_text("utf-8")) if xpath.exists() else {}
    except ValueError:
        xc = {}
    if key:
        try:
            more, xc = X.collect(key, items, xc, _quick_json)
            notes += more
            core.DATA.mkdir(exist_ok=True)
            xpath.write_text(json.dumps(xc, ensure_ascii=False, sort_keys=True, separators=(",", ":")), "utf-8")
        except Exception as e:  # noqa: BLE001
            notes.append(f"반려동물·국립공원·휴양림 실패: {type(e).__name__}")
    return {"images": images, "weather": weather, **xc}, notes


# ---------- 렌더링 ----------

def href(rel):
    return "/" + urllib.parse.quote(rel)


def _do_slug(do):
    return DO_SLUG.get(do, do)


def _camp_url(c):
    return f"camp/{c['id']}/"


def img_url(src, w, h):
    """원본 사진을 작은 WebP로 줄여 주는 무료 공개 서비스(wsrv.nl)를 거친다. 실패하면 원본으로 대체(onerror)."""
    if not src:
        return ""
    return f"https://wsrv.nl/?url={urllib.parse.quote(src, safe='')}&w={w}&h={h}&fit=cover&output=webp&q=70"


def _ph_class(c):
    t = c["types"]
    if "글램핑" in t:
        return "t-glamp"
    if "카라반" in t:
        return "t-carav"
    if "자동차야영장" in t:
        return "t-auto"
    return "t-tent"


def _photo(c, w, h, cls="ph", eager=False):
    """사진 칸: 사진이 없거나 못 불러오면 유형 그림이 보인다."""
    inner = ""
    if c.get("image"):
        load = 'fetchpriority="high"' if eager else 'loading="lazy"'
        inner = (f'<img src="{esc(img_url(c["image"], w, h))}" data-o="{esc(c["image"])}" alt="{esc(c["name"])} 사진" '
                 f'width="{w}" height="{h}" {load} decoding="async" onerror="imgErr(this)">')
    return f'<div class="{cls} {_ph_class(c)}">{inner}</div>'


PRETTY = {"온라인실시간예약": "온라인 실시간 예약", "평일+주말": "평일과 주말", "주말": "주말만", "평일": "평일만"}


def _pretty(v):
    """API 값(쉼표로 붙어 있음)을 읽기 좋게."""
    parts = v if isinstance(v, list) else _split(v)
    return ", ".join(PRETTY.get(x, x) for x in parts)


def _badges(c, limit=3):
    bs = ["휴장 중"] if c.get("status") == "휴장" else []
    if c["pets"].startswith("가능"):
        bs.append("소형견 동반" if "소형" in c["pets"] else "반려동물 동반")
    bs += c["types"][:2]
    if "온라인실시간예약" in c.get("resve", []):
        bs.append("온라인예약")
    cls = {"소형견 동반": " class=pet", "반려동물 동반": " class=pet", "휴장 중": " class=warn"}
    return "".join(f'<i{cls.get(b, "")}>{esc(b)}</i>' for b in bs[:limit])


def _card(c, show_region=True, note="", order=0):
    region = esc(c["sigungu"]) if show_region else ""
    meta = (f'<span class="note">{esc(note)}</span>' if note else "") + region
    flags = " ".join(fs for fs, _, pred in FACETS if pred(c))
    return (f'<a class="card" href="/{_camp_url(c)}" data-n="{esc(c["name"])}" data-k="{esc(sort_name(c["name"]))}" data-m="{esc(c["modified"])}" '
            f'data-i="{1 if c.get("image") else 0}" data-d="{order}" data-f="{flags}">{_photo(c, 400, 260)}'
            f'<div class="cb"><b>{esc(c["name"])}</b><span class="rg">{meta}</span>'
            f'<span class="bd">{_badges(c)}</span></div></a>')


def _chips(counts, skip=()):
    """조건 토글 버튼: 여러 개를 고르면 모두 만족하는 곳만 남는다(AND)."""
    return "".join(f'<button type="button" class="chip" data-f="{fs}" aria-pressed="false">{esc(fname)}'
                   f'{f" <span>{counts[fs]}</span>" if counts else ""}</button>'
                   for fs, fname, _ in FACETS if fs not in skip and (not counts or counts.get(fs)))


_CORP = re.compile(r"^\s*(?:\(주\)|㈜|\(유\)|주식회사|유한회사)\s*")


def sort_name(name):
    """정렬용 이름: '(주)·㈜·주식회사'로 시작하는 곳이 목록 맨 앞에 몰리지 않게 (2026-12-22 25곳)."""
    return _CORP.sub("", name or "").strip()


def _tel(t):
    return "".join(ch for ch in (t or "") if ch.isdigit() or ch == "-")


def _cards(camps, show_region=True, sortable=True, skip=(), notes=None):
    """notes가 있으면(근교 페이지의 거리) 주어진 순서를 그대로 쓴다."""
    if not notes:
        camps = sorted(camps, key=lambda c: (not c.get("image"), c["sigungu"], sort_name(c["name"])))
    notes = notes or {}
    tools = ""
    if sortable and len(camps) > 6:
        counts = {fs: sum(1 for c in camps if pred(c)) for fs, _, pred in FACETS}
        counts = {k: v for k, v in counts.items() if 0 < v}
        chips = _chips(counts, skip)
        filt = ""
        if chips:
            filt = ('<div class="filter"><p class="muted" id="fl-hint">조건을 여러 개 고르면 모두 만족하는 곳만 보여 줍니다.</p>'
                    f'<div class="chipbar" role="group" aria-label="조건으로 거르기" aria-describedby="fl-hint">{chips}</div>'
                    '<p class="fcount muted" aria-live="polite"></p></div>')
        first = '<option value="d">가까운 순</option>' if notes else ""
        tools = (f'{filt}<div class="tools"><label>정렬 <select class="sort">{first}'
                 '<option value="i">사진 있는 곳 먼저</option><option value="n">이름순</option>'
                 '<option value="m">최근 정보 갱신순</option></select></label></div>')
    return (tools + '<div class="cards">' + "".join(_card(c, show_region, notes.get(c["id"], ""), i) for i, c in enumerate(camps))
            + "</div>"
            + '<div class="empty" hidden><p>고른 조건을 모두 만족하는 캠핑장이 없습니다. 조건을 하나 빼 보세요.</p>'
              '<button type="button" class="btn ghost" data-reset>조건 모두 해제</button></div>')


GOCAMP_UPLOAD = "https://gocamping.or.kr/upload/camp/"


def _short_img(u):
    """지도 데이터 용량을 줄이려고 고캠핑 사진은 경로 뒷부분만 저장한다 (브라우저에서 주소를 다시 조립)."""
    return u[len(GOCAMP_UPLOAD):] if u.startswith(GOCAMP_UPLOAD) else u


def _pts(camps):
    """지도용 좌표 데이터: [id, 이름, 위도, 경도, 지역, 사진(짧은 경로), 유형] (camps.json은 여기에 조건·반려동물·사이트 수·예약 경로를 덧붙인다)"""
    return [[c["id"], c["name"], round(c["lat"], 5), round(c["lng"], 5), f'{c["do"]} {c["sigungu"]}'.strip(),
             _short_img(c.get("image") or ""), ", ".join(c["types"][:2])]
            for c in camps if c["lat"] and c["lng"]]


def _minimap(camps, label="지도에서 보기"):
    pts = _pts(camps)
    if not pts:
        return ""
    data = json.dumps(pts, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return (f'<div class="minimap"><button type="button" class="btn ghost" data-map>{esc(label)} '
            f'<span class="muted">{len(pts):,}곳</span></button><script type="application/json">{data}</script></div>')


def _summary(camps):
    """목록의 특징을 숫자로 요약한 문장 (데이터 기반 고유 문장)."""
    n = len(camps)
    bits = []
    for _, name, pred in FACETS[:7]:
        k = sum(1 for c in camps if pred(c))
        if k:
            bits.append(f"{name} {k:,}곳({k * 100 // n}%)")
    top = Counter(c["sigungu"] for c in camps if c["sigungu"]).most_common(1)
    s = ""
    if bits:
        s = ", ".join(bits[:4]) + "입니다."
    if top and len({c['sigungu'] for c in camps}) > 1:
        s += f" 캠핑장이 가장 많은 곳은 {top[0][0]}({top[0][1]:,}곳)입니다."
    return s.strip() or f"캠핑장 {n:,}곳을 모았습니다."


WX_ICON = {"맑음": "☀️", "구름많음": "⛅", "흐림": "☁️", "비": "🌧", "눈": "❄️"}


def _weather_html(days, base):
    if not days:
        return ""
    wd = "월화수목금토일"
    cells = ""
    for d in days:
        dt = date.fromisoformat(d["date"])
        t = (f'{d["tmin"]:.0f}° / {d["tmax"]:.0f}°' if d["tmin"] is not None and d["tmax"] is not None else "-")
        cells += (f'<div class="wx"><span class="muted">{dt.month}/{dt.day}({wd[dt.weekday()]})</span>'
                  f'<span class="wi" aria-hidden="true">{WX_ICON.get(d["sky"], "")}</span><b>{esc(d["sky"])}</b><span>{t}</span>'
                  f'<span class="muted">강수 {d["pop"]}%</span></div>')
    return (f'<section class="c"><h2>3일 날씨</h2><div class="wxs">{cells}</div>'
            f'<p class="muted">기상청 단기예보 ({esc(base)} 발표, 캠핑장 주변 시군구 기준)</p></section>')


ASSET_VERSION = "9"


class Renderer:
    def __init__(self, base_url, coupang_url="", sample=False, data_date=None):
        self.base_url = base_url.rstrip("/")
        self.coupang_url = coupang_url
        self.sample = sample
        self.data_date = data_date or date.today().isoformat()

    def page(self, rel, title, desc, body, crumbs=(), jsonld=None, image="", aff=None, bar="", wide=False):
        crumb, lds = "", []
        if crumbs:
            parts = ['<a href="/">홈</a>'] + [f'<a href="{href(u)}">{esc(n)}</a>' for n, u in crumbs[:-1]]
            parts.append(f'<span aria-current="page">{esc(crumbs[-1][0])}</span>')
            crumb = '<nav class="crumb" aria-label="위치">' + " › ".join(parts) + "</nav>"
            lds.append({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": i + 1, "name": n, "item": core.url_of(self.base_url, u)}
                for i, (n, u) in enumerate([("홈", "")] + list(crumbs))]})
        if jsonld:
            lds.insert(0, jsonld)
        ld = "".join('<script type="application/ld+json">'
                     + json.dumps(x, ensure_ascii=False).replace("<", "\\u003c") + "</script>"
                     for x in lds)  # </script> 주입 방지
        banner = '<div class="banner">샘플 데이터로 만든 테스트 페이지입니다. 실제 캠핑장 정보가 아닙니다.</div>' if self.sample else ""
        robots = '<meta name="robots" content="noindex">' if self.sample else ""
        url = core.url_of(self.base_url, rel)
        og = (f'<meta property="og:type" content="website"><meta property="og:site_name" content="{SITE_NAME}">'
              f'<meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(desc)}">'
              f'<meta property="og:url" content="{esc(url)}"><meta property="og:locale" content="ko_KR">')
        # 사진이 없는 페이지(지도·근교·준비물 등)는 대표 이미지. 원본은 tools/og_image.html
        og += f'<meta property="og:image" content="{esc(image or self.base_url + "/assets/og.png")}">'
        if not image:
            og += ('<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">'
                   f'<meta property="og:image:alt" content="{SITE_NAME}">')
        og += '<meta name="twitter:card" content="summary_large_image">'
        return f"""<!DOCTYPE html>
<html lang="ko" data-kakao="{esc(KAKAO_JS_KEY)}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{esc(title)} | {SITE_NAME}</title><meta name="description" content="{esc(desc)}">{robots}{VERIFY_META}
<link rel="canonical" href="{esc(url)}">{og}{core.ICON_LINKS}<meta name="theme-color" content="#1F3A2E">
<link rel="preconnect" href="https://wsrv.nl"><link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Gowun+Batang:wght@700&family=IBM+Plex+Sans+KR:wght@400;600&display=swap"><link rel="stylesheet" href="/assets/style.css?v={ASSET_VERSION}">
<script>function imgErr(e){{if(e.dataset.o&&!e.dataset.f){{e.dataset.f=1;e.src=e.dataset.o}}else{{e.remove()}}}}</script>
<script src="/assets/app.js?v={ASSET_VERSION}" defer></script>{ld}</head>
<body{' class="has-bar"' if bar else ''}><a class="skip" href="#main">본문 바로가기</a>
<header class="top"><div class="w hd"><a class="logo" href="/">{SITE_NAME}</a>
<nav aria-label="주 메뉴">{self.menu(rel)}</nav></div></header>
<main id="main" tabindex="-1" class="w{' wide' if wide else ''}">{banner}{crumb}{body}{self.affiliate(aff)}
<footer><nav class="foot" aria-label="사이트 정보"><a href="/about/">사이트 소개</a><a href="/about/#privacy">개인정보 처리 안내</a><a href="/about/#fix">정보가 틀렸을 때</a><a href="/about/#contact">문의</a></nav>데이터 출처: {esc(SOURCE)}. 사진: 고캠핑·한국관광공사(공공누리 제1유형). 정보는 매일 자동으로 갱신되며({self.data_date}), 예약·운영 여부는 캠핑장에 직접 확인하세요.</footer>
</main>{bar}</body></html>"""

    MENU = [("map/", "지도"), ("near/", "근교"), ("theme/", "테마"), ("checklist/", "준비물"), ("saved/", "찜")]
    # 메뉴에 없는 페이지가 어느 메뉴 아래인지 (상세·지역 페이지는 표시 없음)
    SECTION_OF = {"facet/": "theme/", "pet/": "theme/", "forest/": "theme/"}

    def menu(self, rel):
        cur = next((m for m, _ in self.MENU if rel.startswith(m)), None)
        cur = cur or next((v for k, v in self.SECTION_OF.items() if rel.startswith(k)), None)
        out = ""
        for m, name in self.MENU:
            mark = (' aria-current="page"' if rel == m else ' aria-current="true"') if m == cur else ""
            cnt = '<span class="cnt" data-saved-count></span>' if m == "saved/" else ""
            out += f'<a href="/{m}"{mark}>{name}{cnt}</a>'
        return out

    def affiliate(self, key=None):
        if not self.coupang_url:
            return ""
        text = AFF_TEXT.get(key or "", AFF_DEFAULT)
        return (f'<aside class="c ad"><h2>캠핑 준비물 챙기기</h2><p><a href="{esc(self.coupang_url)}" rel="sponsored nofollow">'
                f'{esc(text)}</a></p><p class="muted">이 게시물은 쿠팡 파트너스 활동의 일환으로, '
                f'이에 따른 일정액의 수수료를 제공받습니다.</p></aside>')


def _dist_km(a, b):
    if None in (a["lat"], a["lng"], b["lat"], b["lng"]):
        return None
    la1, lo1, la2, lo2 = map(math.radians, (a["lat"], a["lng"], b["lat"], b["lng"]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def _first_image(camps):
    return next((c["image"] for c in camps if c.get("image")), "")


def _list_page(emit, rel, h1_html, title, camps, crumbs, aff=None, extra="", show_region=True):
    lead = _summary(camps)
    body = (f'<h1>{h1_html}</h1><p class="lead">{esc(lead)}</p>{extra}{_minimap(camps)}'
            f'<section class="c"><h2>캠핑장 {len(camps):,}곳</h2>{_cards(camps, show_region, skip=(aff,))}</section>')
    emit(rel, title, f"{title}. {lead}", body, crumbs=crumbs, image=_first_image(camps), aff=aff)


NEW_WIN = '<span class="sr"> (새 창)</span>'


def _ext(url, label, cls="btn ghost"):
    """바깥 사이트 링크는 모두 새 창으로 연다 (보던 화면이 사라지지 않게)."""
    return f'<a class="{cls}" href="{esc(url)}" rel="nofollow noopener" target="_blank">{esc(label)}{NEW_WIN}</a>'


def _kakao(c, kind="map"):
    return f'https://map.kakao.com/link/{kind}/{urllib.parse.quote(c["name"])},{c["lat"]},{c["lng"]}'


def _actions(c):
    """상세 페이지 버튼. 앞의 3개가 모바일 하단 고정 버튼이 된다."""
    acts = []
    online = c["resve_url"].startswith("http")
    if online:
        acts.append(_ext(c["resve_url"], "예약하기", "btn"))
    if c["tel"]:
        tel = "".join(ch for ch in c["tel"] if ch.isdigit() or ch == "-")
        acts.append(f'<a class="btn{" ghost" if online else ""}" href="tel:{esc(tel)}">전화하기</a>')
    if c["lat"] and c["lng"]:
        acts.append(_ext(_kakao(c, "to"), "길찾기"))
        acts.append(_ext(_kakao(c), "카카오맵"))
    if c["homepage"].startswith("http"):
        acts.append(_ext(c["homepage"], "홈페이지"))
    return acts


def _sun_line(c, day):
    if not (c["lat"] and c["lng"]):
        return ""
    rise, sset = X.sun_times(c["lat"], c["lng"], day)
    return f"일출 {rise} · 일몰 {sset} ({day.month}월 {day.day}일 기준)" if rise else ""


def _closure(c, today):
    """휴장 안내 문장 (없으면 빈 문자열)."""
    b, e = c.get("hvof") or ["", ""]
    period = f"{b} ~ {e}" if b and e else ""
    if c.get("status") == "휴장":
        return "지금 휴장 중으로 등록된 곳입니다" + (f" (휴장 기간 {period})" if period else "") + ". 방문 전에 꼭 전화로 확인하세요."
    if e and e >= today.isoformat():
        return f"휴장 기간이 등록되어 있습니다: {period}. 이 기간에는 운영하지 않을 수 있습니다."
    return ""


def _safety(c):
    bits = (["보험 가입"] if c.get("insured") else []) + [f"{k} {v}" for k, v in (c.get("safety") or {}).items()]
    return ", ".join(bits)


def _won_range(r):
    if not r:
        return "-"
    a, b = r
    return f"{a:,}원" if a == b else f"{a:,}~{b:,}원"


def _knps_html(f):
    rows = "".join(f'<tr><th scope="row">{esc(k["kind"])}</th><td>{k["n"]}</td><td>{_won_range(k["wd"])}</td>'
                   f'<td>{_won_range(k["we"])}</td></tr>' for k in f["kinds"][:12])
    more = "".join(f'<p><b>{lab}</b> {esc(f[k])}</p>' for k, lab in (("inout", "입퇴실"), ("rules", "이용 조건"))
                   if f.get(k))
    return (f'<section class="c"><h2>국립공원 야영장 요금</h2><div class="tbl"><table class="fees"><thead><tr><th>구분</th>'
            f'<th>수</th><th>주중</th><th>주말·성수기</th></tr></thead><tbody>{rows}</tbody></table></div>{more}'
            f'<p class="muted">출처: 국립공원공단 예약시설상세정보 ({esc(f["park"])} {esc(f["name"])}). 요금은 바뀔 수 있으니 예약 화면에서 확인하세요.</p></section>')


def _place_card(p, dist=None, detail=None):
    """반려동물 동반 여행지 카드: 이 사이트에 상세 페이지가 없으므로 카카오맵(새 창)으로 연다."""
    url = f'https://map.kakao.com/link/map/{urllib.parse.quote(p["n"])},{p["lat"]},{p["lng"]}'
    img = (f'<img src="{esc(img_url(p["img"], 400, 260))}" data-o="{esc(p["img"])}" alt="{esc(p["n"])} 사진" width="400" '
           f'height="260" loading="lazy" decoding="async" onerror="imgErr(this)">') if p.get("img") else ""
    cond = (detail or {}).get("동반 구역", "")
    note = f'<span class="note">{dist:.1f}km</span>' if dist is not None else ""
    return (f'<a class="card place" href="{esc(url)}" target="_blank" rel="nofollow noopener">'
            f'<div class="ph t-{"food" if p["t"] == "음식점" else "spot"}">{img}</div><div class="cb"><b>{esc(p["n"])}</b>'
            f'<span class="rg">{note}{esc(p["t"])} · {esc(" ".join(p["a"].split()[:2]))}</span>'
            + (f'<span class="bd"><i class="pet">{esc(cond[:18])}</i></span>' if cond else "")
            + f'{NEW_WIN}</div></a>')


def _pet_section(c, ds, extras):
    if not c["pets"].startswith("가능"):
        return ""
    places = extras.get("pets") or []
    details = extras.get("pet_detail") or {}
    small = "소형" in c["pets"]
    body = ('<section class="c"><h2>반려동물 동반 안내</h2>'
            f'<p class="lead">{"소형견만 함께 들어갈 수 있다고 등록된 곳입니다." if small else "크기 제한 없이 반려동물 동반이 가능하다고 등록된 곳입니다. 마릿수·구역 제한은 예약 전에 확인하세요."}</p>')
    m = X.pet_match(c, places)
    d = details.get(m["id"]) if m else None
    if d:
        body += ('<table class="facts">' + "".join(f"<tr><th>{esc(k)}</th><td>{esc(v)}</td></tr>" for k, v in d.items())
                 + '</table><p class="muted">출처: 한국관광공사 반려동물 동반여행 서비스</p>')
    near = X.pet_nearby(c, places)
    if near:
        body += ('<h3>근처 반려동물 동반 여행지</h3><div class="cards sm">'
                 + "".join(_place_card(p, dist, details.get(p["id"])) for dist, p in near) + "</div>")
    body += (f'<p><a href="/pet/{ds}/">이 지역 반려동물 동반 여행지 모두 보기</a> · '
             '<a href="/checklist/#pet">반려동물 준비물 체크리스트</a></p></section>')
    return body


def _intro_texts(c):
    """소개에 보여 줄 글: 특징과 소개글. 한쪽이 다른 쪽에 그대로 들어 있으면 긴 쪽만 쓴다."""
    feature, desc = c["feature"], c["desc"]
    f, d = (re.sub(r"\W+", "", s) for s in (feature, desc))
    if f in d:
        return [desc] if desc else []
    return [feature] if d in f else [feature, desc]


def _detail(c, do, ds, camps, extras):
    near = sorted(((d, o) for o in camps if o is not c for d in [_dist_km(c, o)] if d is not None),
                  key=lambda t: t[0])[:6]
    gallery = list(extras.get("images", {}).get(c["id"], {}).get("u") or [])
    hero_name = (c.get("image") or "").rsplit("/", 1)[-1].replace("thumb_720_", "")
    gallery = [u for u in gallery if not (hero_name and u.endswith("/" + hero_name))]
    wx_all = extras.get("weather") or {}
    wx = (wx_all.get("areas") or {}).get(f"{do}|{c['sigungu']}")
    acts = _actions(c)

    body = _photo(c, 720, 450, cls="hero", eager=True) if c.get("image") else ""
    body += (f'<h1>{esc(c["name"])}</h1><p class="sub">{esc(c["do"])} {esc(c["sigungu"])} <span class="bd">{_badges(c, 5)}</span></p>'
             f'<p class="lead">{esc(c["intro"] or c["addr"])}</p>')
    closure = _closure(c, extras.get("_today") or date.today())
    if closure:
        body += f'<p class="warn" role="note">{esc(closure)}</p>'
    if acts:
        body += ('<div class="acts">' + "".join(a.replace('<a class="', '<a class="in-bar ', 1) if i < 3 else a
                                               for i, a in enumerate(acts)) + "</div>")
    blog = "https://search.naver.com/search.naver?where=blog&query=" + urllib.parse.quote(f'"{c["name"]}" 후기')
    body += (f'<div class="acts2"><button type="button" class="btn ghost save" data-id="{esc(c["id"])}" aria-pressed="false">'
             '<span>찜하기</span></button><button type="button" class="btn ghost share"><span>공유하기</span></button>'
             + _ext(blog, "네이버 블로그 후기") + "</div>")

    if gallery:
        body += ('<section class="c"><h2>사진</h2><div class="strip">' + "".join(
            f'<a href="{esc(u)}" target="_blank" rel="noopener" aria-label="{esc(c["name"])} 사진 {i + 1} 원본 (새 창)"><img src="{esc(img_url(u, 480, 320))}" '
            f'alt="{esc(c["name"])} 사진 {i + 1}" width="480" height="320" loading="lazy" decoding="async" onerror="imgErr(this)"></a>'
            for i, u in enumerate(gallery[:10])) + '</div><p class="muted">사진을 누르면 원본이 열립니다 (용량이 큽니다).</p></section>')


    facts = [("주소", c["addr"]), ("전화", c["tel"]), ("유형", ", ".join(c["types"])),
             ("입지", _pretty(c["env"])), ("반려동물", c["pets"]), ("운영 기간", _pretty(c["season"])),
             ("운영일", _pretty(c["days"])), ("예약 방법", _pretty(c.get("resve", []))),
             ("예약 경로", X.platform(c["resve_url"])[0]), ("운영 주체", c.get("fdiv")),
             ("해 뜨고 지는 시각", _sun_line(c, extras.get("_today") or date.today())),
             ("사이트 간격", f'{c["spacing"]}m' if c.get("spacing") else ""), ("안전 시설", _safety(c)),
             ("화로대", c.get("brazier")),
             ("테마", _pretty(c["themes"])),
             ("트레일러·카라반 동반", ", ".join(x for x, ok in (("트레일러", c.get("trailer")), ("카라반", c.get("carav_ok"))) if ok))]
    def cell(k, v):
        if k == "전화" and _tel(v):
            return f'<a href="tel:{esc(_tel(v))}">{esc(v)}</a>'
        if k == "주소":
            return (f'{esc(v)} <button type="button" class="copy lnk" data-copy="{esc(v)}">주소 복사</button>')
        return esc(v)
    rows = "".join(f"<tr><th>{k}</th><td>{cell(k, v)}</td></tr>" for k, v in facts if v)
    body += f'<section class="c"><h2>기본 정보</h2><table class="facts">{rows}</table></section>'

    if c.get("sites") or c.get("bottom") or c.get("toilets") or c.get("showers"):
        tiles = "".join(f'<div class="stat"><b>{n}</b><span>{k} 사이트</span></div>' for k, n in c.get("sites", {}).items())
        if c.get("toilets"):
            tiles += f'<div class="stat"><b>{c["toilets"]}</b><span>화장실</span></div>'
        if c.get("showers"):
            tiles += f'<div class="stat"><b>{c["showers"]}</b><span>샤워실</span></div>'
        bottom = ", ".join(f"{k} {v}" for k, v in c.get("bottom", {}).items())
        body += (f'<section class="c"><h2>사이트 구성</h2><div class="stats">{tiles}</div>'
                 + (f'<p>바닥: {esc(bottom)}</p>' if bottom else "") + "</section>")

    groups = [("부대시설", c["facilities"]), ("즐길 거리", c.get("play", [])), ("장비 대여", c.get("equip", [])),
              ("글램핑 내부", c.get("glamp_inner", [])), ("카라반 내부", c.get("carav_inner", []))]
    chips = "".join(f'<h3>{k}</h3><ul class="chips">{"".join(f"<li>{esc(x)}</li>" for x in v)}</ul>' for k, v in groups if v)
    if c.get("extra"):
        chips += f'<p class="muted">{esc(c["extra"])}</p>'
    if c.get("program"):
        chips += f'<h3>체험 프로그램</h3><p>{esc(c["program"])}</p>'
    if chips:
        body += f'<section class="c"><h2>시설과 즐길 거리</h2>{chips}</section>'

    intro = "".join(f'<p class="pre">{esc(s)}</p>' for s in _intro_texts(c))
    if intro:
        body += (f'<section class="c"><h2>소개</h2>{intro}'
                 f'<p class="muted">출처: 고캠핑</p></section>')
    knps = (extras.get("_knps_by_camp") or {}).get(c["id"])
    if knps:
        body += _knps_html(knps)
    body += _pet_section(c, ds, extras)  # 반려동물 동반 캠핑장만: 조건·근처 동반 여행지 (요금 다음)
    if wx:
        body += _weather_html(wx, wx_all.get("base", ""))

    if c["lat"] and c["lng"]:
        body += ('<section class="c detail-map"><h2>위치</h2><p>' + esc(c["addr"]) + "</p>"
                 + _minimap([c] + [o for _, o in near], "지도에서 위치 보기")
                 + (f'<h3>오시는 길</h3><p class="pre">{esc(c["direction"])}</p>' if c.get("direction") else "")
                 + "</section>")
    forests = []
    if c["lat"] and c["lng"]:
        forests = sorted(((X.km(c["lat"], c["lng"], f["lat"], f["lng"]), f) for f in extras.get("forests") or []),
                         key=lambda t: t[0])
        forests = [t for t in forests if t[0] <= 25][:4]
    if forests:
        body += ('<section class="c"><h2>근처 자연휴양림</h2><ul class="plain">' + "".join(
            f'<li><b>{esc(f["n"])}</b> <span class="muted">{d:.1f}km · {esc(f["a"])}</span> '
            + _ext(f'https://map.kakao.com/link/map/{urllib.parse.quote(f["n"])},{f["lat"]},{f["lng"]}', "지도", "lnk") + "</li>"
            for d, f in forests) + "</ul></section>")
    if near:
        body += ('<section class="c"><h2>근처 캠핑장</h2><div class="cards sm">'
                 + "".join(_card(o, note=f"{d:.1f}km") for d, o in near) + "</div></section>")
    body += f'<p class="muted">정보 수정일 {esc(c["modified"] or "-")}</p>'

    images = ([c["image"]] if c.get("image") else []) + gallery[:4]
    ld = {"@context": "https://schema.org", "@type": "Campground", "name": c["name"],
          "address": {"@type": "PostalAddress", "streetAddress": c["addr"], "addressRegion": c["do"],
                      "addressLocality": c["sigungu"], "addressCountry": "KR"},
          "telephone": c["tel"] or None, "image": images or None,
          "url": c["homepage"] if c["homepage"].startswith("http") else None,
          "petsAllowed": True if c["pets"].startswith("가능") else None,
          "amenityFeature": [{"@type": "LocationFeatureSpecification", "name": f, "value": True}
                             for f in c["facilities"]] or None}
    if c["lat"] and c["lng"]:
        ld["geo"] = {"@type": "GeoCoordinates", "latitude": c["lat"], "longitude": c["lng"]}
    crumbs = [(do, f"region/{ds}/")]
    if c["sigungu"] and sum(1 for o in camps if o["sigungu"] == c["sigungu"]) >= MIN_LIST:
        crumbs.append((c["sigungu"], f"region/{ds}/{c['sigungu']}/"))
    crumbs.append((c["name"], _camp_url(c)))
    aff = "glamping" if "글램핑" in c["types"] else ("pet" if c["pets"].startswith("가능") else None)
    bar = ('<div class="bar">' + "".join(acts[:3]) + "</div>") if acts else ""  # 모바일 하단 고정 버튼
    desc = f"{c['name']}: {c['addr']}. {', '.join(c['types'])}. {(c['intro'] or c['feature'])[:80]}"
    return crumbs, desc, body, {k: v for k, v in ld.items() if v}, aff, bar


# ---------- 도시 근교 ----------

def _near_pages(emit, items, winter=None):
    links, pet_links = [], []
    hub = []
    for slug, city, lat, lng in X.CITIES:
        all_rows = X.near_city(items, lat, lng)
        rows, total = all_rows[:X.NEAR_MAX], len(all_rows)
        if len(rows) < MIN_LIST:
            continue
        camps = [c for _, c in rows]
        notes = {c["id"]: f"{d:.0f}km" for d, c in rows}
        rel = f"near/{slug}/"
        wlink = (f'<p class="row"><a class="btn ghost" href="/{winter[0]}">겨울 캠핑장 비교 (난방기구 대여·글램핑)</a></p>'
                 if winter and winter[0].startswith(rel) else "")
        cap = f" 중 가까운 {len(rows):,}곳" if total > len(rows) else ""
        lead = (f"{city} 시청에서 직선거리 {X.NEAR_KM}km 안의 캠핑장 {total:,}곳{cap}을 가까운 순서로 모았습니다. "
                "실제 이동 시간은 길과 교통에 따라 다르니 길찾기로 확인하세요. " + _summary(camps))
        body = (f'<h1>{esc(city)} 근교 캠핑장 <em>{total:,}곳</em></h1><p class="lead">{esc(lead)}</p>{wlink}{_minimap(camps)}'
                f'<section class="c"><h2>가까운 순서</h2>{_cards(camps, notes=notes)}</section>')
        emit(rel, f"{city} 근교 캠핑장 {total:,}곳 ({X.NEAR_KM}km 안)", lead, body,
             crumbs=[("근교", "near/"), (city, rel)], image=_first_image(camps))
        links.append(f'<a href="/{rel}">{esc(city)} 근교 <span class="muted">{total:,}곳</span></a>')
        pet_all = [(d, c) for d, c in all_rows if c["pets"].startswith("가능")]
        pet_rows, n_pet = pet_all[:X.NEAR_MAX], len(pet_all)
        notes.update({c["id"]: f"{d:.0f}km" for d, c in pet_rows})
        if n_pet >= MIN_LIST:
            prel = f"near/{slug}/pet/"
            pc = [c for _, c in pet_rows]
            n_big = sum(1 for _, c in pet_all if c["pets"] == "가능")
            more = f" 그중 가까운 {len(pc):,}곳을 보여 줍니다." if n_pet > len(pc) else ""
            plead = (f"{city}에서 {X.NEAR_KM}km 안, 반려동물과 함께 갈 수 있는 캠핑장은 {n_pet:,}곳이고 "
                     f"중대형견도 되는 곳은 {n_big:,}곳입니다.{more}")
            emit(prel, f"{city} 근교 반려동물 동반 캠핑장 {n_pet:,}곳", plead,
                 f'<h1>{esc(city)} 근교 반려견 캠핑장 <em>{n_pet:,}곳</em></h1><p class="lead">{esc(plead)}</p>{_minimap(pc)}'
                 f'<section class="c"><h2>가까운 순서</h2>{_cards(pc, notes=notes, skip=("pet",))}</section>',
                 crumbs=[("근교", "near/"), (city, rel), ("반려동물 동반", prel)], image=_first_image(pc), aff="pet")
            pet_links.append(f'<a href="/{prel}">{esc(city)} 근교 <span class="muted">{n_pet:,}곳</span></a>')
        hub.append((city, rel, total, f"/near/{slug}/pet/" if n_pet >= MIN_LIST else ""))
    if hub:
        rows = "".join(f'<tr><th scope="row"><a href="/{rel}">{esc(city)} 근교</a></th><td>{n:,}곳</td>'
                       f'<td>{f"<a href={chr(34)}{prel}{chr(34)}>반려견 동반</a>" if prel else "-"}</td></tr>'
                       for city, rel, n, prel in hub)
        emit("near/", "도시 근교 캠핑장", f"서울·부산·대구 등 대도시에서 {X.NEAR_KM}km 안의 캠핑장을 가까운 순서로 모았습니다.",
             f'<h1>도시 근교 캠핑장</h1><p class="lead">도시 중심(시청)에서 직선거리 {X.NEAR_KM}km 안의 캠핑장입니다. '
             '주말에 짧게 다녀오기 좋은 곳을 찾을 때 쓰세요.</p>'
             f'<div class="tbl"><table class="facts"><thead><tr><th>도시</th><th>캠핑장</th><th>반려동물</th></tr></thead>'
             f'<tbody>{rows}</tbody></table></div>', crumbs=[("근교", "near/")])
    return links, pet_links


WINTER_REL = "near/seoul/winter/"
WINTER_ROWS = 40


def _winter_page(emit, items, today):
    """서울 근교 겨울 캠핑장 비교. 만들었으면 (경로, 곳 수), 자료가 적으면 None."""
    _, city, lat, lng = X.CITIES[0]
    ready = next(p for s, _, p in FACETS if s == "winterready")
    rows = [(d, c) for d, c in X.near_city(items, lat, lng) if ready(c) and not _closure(c, today)]
    heat = [(d, c) for d, c in rows if "난방기구" in (c.get("equip") or [])]
    if len(heat) < MIN_LIST:
        return None
    n = len(rows)
    n_co = sum(1 for _, c in heat if "일산화탄소감지기" in c["equip"])
    bands = [(0, 30), (30, 60), (60, X.NEAR_KM + 1)]
    band_txt = ", ".join(f"{a}~{min(b, X.NEAR_KM)}km {sum(1 for d, _ in rows if a <= d < b):,}곳" for a, b in bands)

    def name_cell(d, c):
        return (f'<th scope="row"><a href="{href(_camp_url(c))}">{esc(c["name"])}</a>'
                f'<span class="muted">{esc(c["sigungu"] or c["do"])} · {d:.0f}km</span></th>')

    def book(c):
        tel = f' <a href="tel:{esc(_tel(c["tel"]))}">전화</a>' if _tel(c["tel"]) else ""
        online = "온라인" if "온라인실시간예약" in c.get("resve", []) else ""
        return " · ".join(x for x in (online, tel.strip()) if x) or "-"

    def table(caption, heads, trs):
        th = "".join(f'<th scope="col">{h}</th>' for h in heads)
        # 휴대폰에서는 줄마다 쌓아 보여 주므로 칸에 이름표를 달고, 빈 칸(-)은 숨긴다
        for h in heads[1:]:
            trs = [t.replace("<td>", f'<td data-l="{h}">', 1) for t in trs]
        trs = [re.sub(r'<td (data-l="[^"]*")>-</td>', r'<td class="none" \1>-</td>', t) for t in trs]
        return (f'<div class="tbl"><table class="fees winter"><caption class="sr">{esc(caption)}</caption>'
                f'<thead><tr>{th}</tr></thead><tbody>{"".join(trs)}</tbody></table></div>')

    def more(k, total):
        return f'<p class="muted">가까운 {k:,}곳만 보여 줍니다 (전체 {total:,}곳).</p>' if total > k else ""

    kinds = lambda c: ", ".join(t for t in c["types"] if t in ("일반야영장", "자동차야영장", "글램핑", "카라반")) or "-"
    days = lambda c: _pretty(c["days"]) if c["days"] else "-"
    t_heat = table("난방기구를 빌려주는 캠핑장", ["캠핑장", "유형", "함께 빌리는 것", "운영", "예약"], [
        f'<tr>{name_cell(d, c)}<td>{esc(kinds(c))}</td>'
        f'<td>{esc(", ".join(e for e in c["equip"] if e != "난방기구") or "-")}</td>'
        f'<td>{esc(days(c))}</td><td>{book(c)}</td></tr>' for d, c in heat[:WINTER_ROWS]])
    # 텐트 없이: 글램핑·카라반 안에 난방기구가 있다고 등록된 곳
    warm = [(d, c) for d, c in rows
            if "난방기구" in (c.get("glamp_inner") or []) + (c.get("carav_inner") or [])]
    warm_html = ""
    if len(warm) >= MIN_LIST:
        kind2 = lambda c: ", ".join(k for k, f in (("글램핑", "glamp_inner"), ("카라반", "carav_inner"))
                                    if "난방기구" in (c.get(f) or []))
        bath = lambda c: "있음" if "내부화장실" in (c.get("glamp_inner") or []) + (c.get("carav_inner") or []) else "-"
        warm_html = (
            f'<section class="c" id="glamping"><h2>텐트 없이 가는 난방 되는 글램핑·카라반 {len(warm):,}곳</h2>'
            '<p>숙소 안에 난방기구가 있다고 등록된 곳입니다. 겨울 캠핑이 처음이라면 여기부터 보세요.</p>'
            + table("난방기구가 있는 글램핑·카라반", ["캠핑장", "난방 되는 숙소", "내부 화장실", "운영", "예약"], [
                f'<tr>{name_cell(d, c)}<td>{kind2(c)}</td><td>{bath(c)}</td><td>{esc(days(c))}</td>'
                f'<td>{book(c)}</td></tr>' for d, c in warm[:WINTER_ROWS]])
            + more(WINTER_ROWS, len(warm)) + "</section>")
    areas = Counter((c["do"], c["sigungu"]) for _, c in rows if c["sigungu"])
    totals = Counter((c["do"], c["sigungu"]) for c in items)
    area_html = "".join(
        f'<a href="{href(f"region/{_do_slug(do)}/{sgg}/")}">{esc(sgg)} <span class="muted">{k:,}곳</span></a>'
        for (do, sgg), k in areas.most_common(8) if totals[(do, sgg)] >= MIN_LIST)
    lead = (f"{city}시청에서 직선거리 {X.NEAR_KM}km 안에서 겨울에도 열고 전기와 온수를 쓸 수 있다고 등록된 캠핑장은 {n:,}곳입니다. "
            f"그중 {len(heat):,}곳은 난방기구를 빌려줍니다.")
    body = (
        f'<h1>{city} 근교 겨울 캠핑장 비교 <em>{n:,}곳</em></h1><p class="lead">{esc(lead)}</p>'
        f'<p class="muted">거리별로는 {band_txt}입니다. 지금 휴장으로 등록된 곳은 뺐습니다.</p>'
        f'{_minimap([c for _, c in heat], "난방기구 빌려주는 곳 지도로 보기")}'
        f'<section class="c" id="heater"><h2>난방기구를 빌려주는 곳 {len(heat):,}곳</h2>'
        f'<p>난로나 전기 난방 기구가 없어도 갈 수 있는 곳을 가까운 순서로 모았습니다. 이 가운데 {n_co:,}곳은 일산화탄소 감지기도 '
        f'빌려줍니다.</p>{t_heat}{more(WINTER_ROWS, len(heat))}</section>{warm_html}'
        '<section class="c"><h2>예약 전에 전화로 물어볼 것</h2><ul class="tips">'
        '<li>온수와 개수대가 한겨울에도 나오는지 (얼어서 막아 두는 곳이 있습니다)</li>'
        '<li>전기를 얼마나 쓸 수 있는지, 전기 난방 기구를 써도 되는지</li>'
        '<li>빌리는 난방기구의 종류와 요금, 미리 예약해야 하는지</li>'
        '<li>눈이 왔을 때 진입로에 차가 올라갈 수 있는지</li></ul></section>'
        '<section class="c"><h2>난방할 때 꼭 지킬 것</h2><ul class="tips">'
        '<li><b>텐트 안에서 숯불·화로대·가스버너를 쓰지 마세요.</b> 일산화탄소는 냄새가 없어 중독돼도 알아채기 어렵습니다.</li>'
        '<li>난로를 쓴다면 자주 환기하고 일산화탄소 경보기를 켜 두세요. 잠들기 전에는 끄세요.</li>'
        '<li>어지럽거나 머리가 아프면 바로 밖으로 나가 119에 연락하세요.</li></ul>'
        '<p class="row"><a class="btn ghost" href="/checklist/#winter">겨울 준비물 보기</a>'
        '<a class="btn ghost" href="/facet/winterready/">전국 겨울 캠핑 준비된 곳</a></p></section>'
        + (f'<section class="c"><h2>많이 모여 있는 지역</h2><div class="grid">{area_html}</div></section>' if area_html else "")
        + '<section class="c"><h2>이 표를 만든 방법</h2><p>고캠핑에 등록된 정보에서 운영 계절에 겨울이 있고, 부대시설에 전기와 온수가 '
        '모두 있는 곳만 골랐습니다. 거리는 직선거리라 실제 이동 거리와 시간은 더 깁니다. 등록된 뒤 바뀐 내용이 있을 수 있으니 '
        '예약 전에 캠핑장에 확인하세요.</p></section>')
    emit(WINTER_REL, f"{city} 근교 겨울 캠핑장 비교: 난방기구 대여·난방 글램핑", lead, body,
         crumbs=[("근교", "near/"), (city, "near/seoul/"), ("겨울 비교", WINTER_REL)],
         image=_first_image([c for _, c in heat]), aff="winter")
    return WINTER_REL, n


# ---------- 반려동물 여행 ----------

PET_ORDER = ["관광지", "레포츠", "음식점", "문화시설", "숙박"]


def _pet_pages(emit, items, by_do, extras):
    places = [p for p in extras.get("pets") or [] if p["t"] in PET_ORDER]
    details = extras.get("pet_detail") or {}
    by_region = defaultdict(list)
    for p in places:
        by_region[X.addr_region(p["a"])].append(p)
    links = []
    for do, camps in sorted(by_do.items(), key=lambda kv: -len(kv[1])):
        ds = _do_slug(do)
        ps = by_region.get(do, [])
        pc = [c for c in camps if c["pets"].startswith("가능")]
        if len(ps) + len(pc) < MIN_LIST:
            continue
        rel = f"pet/{ds}/"
        body = (f'<h1>{esc(do)} 반려동물 여행 <em>{len(ps) + len(pc):,}곳</em></h1>'
                f'<p class="lead">{esc(do)}에서 반려동물과 함께 갈 수 있는 캠핑장 {len(pc):,}곳과 '
                f'동반 여행지 {len(ps):,}곳(관광지·식당·체험·숙소)입니다. 동반 조건은 곳마다 다르니 출발 전에 확인하세요.</p>')
        if pc:
            body += (f'<section class="c pet-zone"><h2>반려동물 동반 캠핑장 {len(pc):,}곳</h2>'
                     + "".join([]) + '<div class="strip cards-strip">'
                     + "".join(_card(c) for c in sorted(pc, key=lambda c: (not c.get("image"), c["pets"] != "가능"))[:12])
                     + f'</div><p><a class="btn ghost" href="/region/{ds}/pet/">{esc(do)} 반려동물 동반 캠핑장 모두 보기</a></p></section>'
                     if len(pc) >= MIN_LIST else
                     f'<section class="c pet-zone"><h2>반려동물 동반 캠핑장</h2><div class="cards">'
                     + "".join(_card(c) for c in pc) + "</div></section>")
        groups = defaultdict(list)
        for p in ps:
            groups[p["t"]].append(p)
        for t in PET_ORDER:
            g = sorted(groups.get(t, []), key=lambda p: (not p.get("img"), p["n"]))
            if g:
                body += (f'<section class="c"><h2>{esc(t)} {len(g):,}곳</h2><div class="cards">'
                         + "".join(_place_card(p, None, details.get(p["id"])) for p in g) + "</div></section>")
        body += ('<p class="muted">여행지 출처: 한국관광공사 반려동물 동반여행 서비스. 카드를 누르면 카카오맵이 새 창으로 열립니다.</p>')
        emit(rel, f"{do} 반려동물 동반 여행지·캠핑장", f"{do}에서 반려동물과 함께 갈 수 있는 캠핑장 {len(pc):,}곳과 관광지·식당 등 여행지 {len(ps):,}곳.",
             body, crumbs=[("반려동물 여행", "pet/"), (do, rel)], image=_first_image(pc), aff="pet")
        links.append(f'<a href="/{rel}">{esc(do)} <span class="muted">{len(ps) + len(pc):,}곳</span></a>')

    n_pet = sum(1 for c in items if c["pets"].startswith("가능"))
    n_big = sum(1 for c in items if c["pets"] == "가능")
    cnt = Counter(p["t"] for p in places)
    tiles = (f'<div class="stat"><b>{n_pet:,}</b><span>동반 캠핑장</span></div>'
             f'<div class="stat"><b>{n_big:,}</b><span>중대형견도 가능</span></div>'
             + "".join(f'<div class="stat"><b>{cnt[t]:,}</b><span>{t}</span></div>' for t in PET_ORDER if cnt.get(t)))
    picks = sorted((c for c in items if c["pets"] == "가능" and c.get("image")), key=lambda c: c["modified"], reverse=True)[:8]
    body = ('<section class="intro pet"><p class="kicker">반려동물 여행</p><h1>반려동물과 함께 떠나는 캠핑과 여행</h1>'
            '<p class="lead">함께 잘 수 있는 캠핑장부터, 같이 들어갈 수 있는 관광지와 식당까지 한곳에서 찾습니다. '
            '모든 정보는 공공데이터를 매일 새로 받아 만듭니다.</p>'
            '<div class="hero-acts"><a class="btn" href="/map/?f=pet">지도에서 동반 캠핑장 찾기</a>'
            '<a class="btn ghost" href="/checklist/#pet">반려동물 준비물</a></div></section>'
            f'<section class="c"><h2>한눈에</h2><div class="stats">{tiles}</div></section>')
    if picks:
        body += ('<section class="c pet-zone"><h2>중대형견도 함께 가는 캠핑장</h2><div class="strip cards-strip">'
                 + "".join(_card(c) for c in picks) + '</div><p><a class="btn ghost" href="/facet/bigdog/">모두 보기</a></p></section>')
    if links:
        body += f'<section class="c"><h2>지역별 반려동물 여행</h2><div class="grid">{"".join(links)}</div></section>'
    body += ('<section class="c"><h2>반려동물과 캠핑 갈 때 알아 둘 것</h2><ul class="tips">'
             '<li>“반려동물 동반 가능”이어도 <b>소형견만</b> 받는 곳이 많습니다. 크기·마릿수 제한을 예약 전에 물어보세요.</li>'
             '<li>대부분 <b>목줄 착용</b>과 배변 처리를 조건으로 합니다. 개수대·샤워장 출입은 막는 곳이 많습니다.</li>'
             '<li>여름에는 그늘과 물, 겨울에는 바닥 냉기를 막을 매트를 챙기세요.</li>'
             '<li>밤에 다른 캠퍼와 마주치지 않도록 사이트 간격이 넓거나 규모가 작은 곳이 편합니다: '
             '<a href="/facet/small/">소규모 캠핑장</a>.</li></ul></section>')
    emit("pet/", "반려동물과 함께하는 캠핑·여행",
         f"반려동물 동반 캠핑장 {n_pet:,}곳(중대형견 가능 {n_big:,}곳)과 관광지·식당 등 동반 여행지 {len(places):,}곳을 지역별로 모았습니다.",
         body, crumbs=[("반려동물 여행", "pet/")], image=_first_image(picks), aff="pet")
    return links, len(places)


# ---------- 자연휴양림 (API 신청 후 자동으로 켜짐) ----------

def _forest_pages(emit, extras):
    forests = extras.get("forests") or []
    if len(forests) < MIN_LIST:
        return
    by_region = defaultdict(list)
    for f in forests:
        by_region[X.addr_region(f["a"])].append(f)
    body = ('<h1>전국 자연휴양림</h1><p class="lead">숲속의 집과 야영장이 있는 자연휴양림입니다. '
            '대부분 숲나들e에서 예약합니다. 고캠핑에 함께 등록된 휴양림 야영장은 '
            '<a href="/facet/forest/">휴양림 속 야영장</a>에서 볼 수 있습니다.</p>')
    for do, fs in sorted(by_region.items(), key=lambda kv: -len(kv[1])):
        body += (f'<section class="c"><h2>{esc(do)} {len(fs)}곳</h2><ul class="plain">' + "".join(
            f'<li><b>{esc(f["n"])}</b>' + (' <span class="bd"><i>숙박 가능</i></span>' if f.get("stay") == "Y" else "")
            + f' <span class="muted">{esc(f.get("kind", ""))} · {esc(f["a"])}'
            + (f' · 입장료 {esc(X.fee_short(f["fee"]))}' if f.get("fee") else "") + "</span> "
            + _ext(f'https://map.kakao.com/link/map/{urllib.parse.quote(f["n"])},{f["lat"]},{f["lng"]}', "지도", "lnk")
            + (" " + _ext(f["home"], "예약·안내", "lnk") if f.get("home", "").startswith("http") else "")
            + (f' <a class="lnk" href="tel:{esc(_tel(f["tel"]))}">{esc(f["tel"])}</a>' if _tel(f.get("tel")) else "")
            + "</li>"
            for f in sorted(fs, key=lambda f: f["n"])) + "</ul></section>")
    emit("forest/", f"전국 자연휴양림 {len(forests):,}곳", f"전국 자연휴양림 {len(forests):,}곳의 위치·입장료·예약 안내.",
         body, crumbs=[("자연휴양림", "forest/")])


# ---------- 준비물 체크리스트 ----------

CHECKLIST = [
    ("base", "기본 장비", ["텐트와 팩·망치", "타프 또는 그늘막", "침낭", "매트(바닥 냉기 차단)", "캠핑 의자·테이블",
                         "랜턴과 보조 배터리", "전기 릴선·멀티탭 (전기 사이트)", "아이스박스"]),
    ("kitchen", "요리와 먹을 것", ["버너와 가스", "코펠·식기·수저", "칼·도마·집게", "물과 음료", "장작·착화제 (화로대 가능한 곳)",
                                  "쓰레기봉투·음식물 봉투", "키친타월·물티슈"]),
    ("me", "옷과 세면", ["갈아입을 옷과 겉옷 한 벌 더", "세면도구·수건", "모자·선크림", "벌레 기피제", "상비약·밴드"]),
    ("winter", "겨울에 더", ["난로 또는 전기 난방 기구", "일산화탄소 경보기", "핫팩", "두꺼운 침낭·전기요", "방한 장갑·털모자"]),
    ("pet", "반려동물과 함께라면", ["목줄과 하네스 (긴 리드줄 포함)", "배변 봉투·패드", "사료·간식·물그릇", "반려동물 매트 또는 방석",
                                   "이름표·연락처", "예방접종 기록 (요구하는 곳이 있음)", "진드기 예방약", "타이오프(고정줄)", "수건과 빗"]),
]


def _checklist_page(emit):
    secs = ""
    for key, title, things in CHECKLIST:
        opt = key in ("winter", "pet")
        items_html = "".join(f'<li><label><input type="checkbox" id="ck-{key}-{i}"> {esc(t)}</label></li>'
                             for i, t in enumerate(things))
        secs += (f'<section class="c checklist" id="{key}"><h2>{esc(title)}</h2>'
                 + (f'<p><label class="toggle"><input type="checkbox" class="ck-opt" data-box="box-{key}"> 이 목록 함께 챙기기</label></p>'
                    if opt else "")
                 + f'<ul class="ck" id="box-{key}">{items_html}</ul></section>')
    emit("checklist/", "캠핑 준비물 체크리스트",
         "캠핑 갈 때 챙길 것: 기본 장비, 요리, 옷과 세면, 겨울 캠핑, 반려동물 준비물까지 체크하며 챙기세요.",
         '<h1>캠핑 준비물 체크리스트</h1><p class="lead">하나씩 체크하며 챙기세요. 체크한 내용은 이 기기에 저장되어 '
         '다음에 열어도 남아 있습니다. 반려동물과 겨울 목록은 필요할 때 켜세요.</p>'
         '<p class="row"><span id="ck-count" class="muted" aria-live="polite"></span>'
         '<button type="button" class="btn ghost sm" id="ck-reset">체크 모두 지우기</button></p>' + secs,
         crumbs=[("준비물", "checklist/")])


# ---------- 소개·개인정보 안내, 404 ----------

def _about_page(emit, n, has_aff):
    aff = ('<p>일부 페이지의 캠핑용품 링크는 쿠팡 파트너스 링크입니다. 링크로 구매하면 이 사이트가 일정액의 수수료를 받으며, '
           '구매 가격은 같습니다.</p>' if has_aff else "")
    body = (
        '<h1>사이트 소개</h1>'
        f'<p class="lead">캠핑장 찾기는 전국 캠핑장 {n:,}곳의 공공데이터를 매일 새벽 자동으로 받아 지역·조건·지도로 '
        '보여 주는 사이트입니다. 회원 가입이나 로그인 없이 씁니다.</p>'
        '<section class="c"><h2>정보는 어디서 오나요</h2><ul class="tips">'
        '<li>캠핑장 기본 정보·사진: 한국관광공사 고캠핑 정보 조회서비스</li>'
        '<li>반려동물 동반 여행지: 한국관광공사 반려동물 동반여행 서비스</li>'
        '<li>국립공원 야영장 요금: 국립공원공단 예약시설상세정보</li>'
        '<li>자연휴양림: 전국휴양림표준데이터</li>'
        '<li>날씨: 기상청 단기예보 (제공될 때만)</li></ul>'
        '<p>모두 공공데이터포털에서 받습니다. 매일 새로 받은 자료가 크게 비거나 형식이 바뀌면 그날은 갱신하지 않고 '
        '전날 정보를 그대로 둡니다.</p></section>'
        '<section class="c" id="fix"><h2>정보가 틀렸을 때</h2>'
        '<p>이 사이트는 공공데이터를 그대로 보여 주므로, 요금·운영 기간·예약 방법은 실제와 다를 수 있습니다. '
        '<b>예약 전에는 캠핑장에 직접 확인하세요.</b></p>'
        '<p>캠핑장 운영자라면 <a href="https://gocamping.or.kr" rel="nofollow noopener" target="_blank">고캠핑'
        f'{NEW_WIN}</a>에 등록된 정보를 고치면 하루나 이틀 뒤 이 사이트에도 반영됩니다. '
        '목록에서 빠진 캠핑장(폐업·등록 해제)은 이 사이트에서도 페이지가 사라집니다.</p></section>'
        '<section class="c" id="contact"><h2>문의</h2>'
        f'<p>이메일: <a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a></p>'
        '<p>사이트 오류나 잘못 표시된 정보, 개선 의견을 보내 주세요. 문제가 있는 페이지 주소를 함께 적어 주시면 '
        '확인하기 쉽습니다.</p>'
        '<p>예약·취소·환불은 이 사이트에서 처리하지 않으니 캠핑장이나 예약한 곳에 직접 문의하세요.</p></section>'
        '<section class="c" id="privacy"><h2>개인정보 처리 안내</h2><ul class="tips">'
        '<li>이 사이트에는 로그인이나 회원 가입이 없고, 이름·연락처를 입력받는 곳도 없습니다.</li>'
        '<li><b>문의 메일을 보내면</b> 보낸 사람의 메일 주소와 내용을 받게 되며, 답장과 문제 확인에만 씁니다.</li>'
        '<li><b>찜 목록과 준비물 체크</b>는 쓰는 기기의 브라우저(localStorage)에만 저장되며 서버로 보내지 않습니다. '
        '브라우저의 사이트 데이터를 지우면 함께 지워집니다.</li>'
        '<li><b>내 주변</b> 버튼을 누를 때만 브라우저가 위치 권한을 묻습니다. 위치는 화면에서 거리 계산에만 쓰고 '
        '저장하거나 보내지 않습니다.</li>'
        '<li>지도는 카카오맵, 글꼴은 Google Fonts, 사진 축소는 wsrv.nl을 거칩니다. 이 서비스들은 일반 웹 요청처럼 '
        '접속 정보(IP 주소 등)를 받을 수 있으며, 각 회사의 개인정보 처리방침을 따릅니다.</li></ul>'
        f'{aff}</section>')
    emit("about/", "사이트 소개와 개인정보 처리 안내",
         "캠핑장 찾기가 쓰는 공공데이터, 정보가 틀렸을 때 고치는 방법, 문의 메일, 개인정보 처리 안내.", body,
         crumbs=[("사이트 소개", "about/")])


def _not_found_page(out_dir, R, region_links):
    """Cloudflare Pages는 404.html이 있으면 없는 주소에 이 파일을 404 상태로 준다 (없으면 홈을 200으로 줌)."""
    body = (
        '<section class="nf"><p class="kicker-plain">404</p><h1>찾는 페이지가 없습니다</h1>'
        '<p class="lead">주소가 잘못 입력되었거나, 페이지가 옮겨졌을 수 있습니다.</p>'
        '<p class="nf-camp" hidden>캠핑장 페이지라면 그 캠핑장이 공공데이터 목록에서 빠졌을 수 있습니다 '
        '(폐업·휴업·등록 해제). 이름으로 다시 찾아보세요.</p>'
        '<form class="search" role="search" action="/map/"><label class="sr" for="nq">캠핑장 검색</label>'
        '<input id="nq" name="q" type="search" placeholder="캠핑장 이름이나 지역" autocomplete="off" enterkeyhint="search">'
        '<button class="btn">검색</button></form>'
        '<div class="row"><a class="btn ghost" href="/">홈으로</a><a class="btn ghost" href="/map/">지도에서 찾기</a>'
        '<a class="btn ghost" href="/near/">도시 근교</a><a class="btn ghost" href="/theme/">계절·테마</a></div></section>'
        f'<section class="c"><h2>지역별 캠핑장</h2><div class="grid">{"".join(region_links)}</div></section>')
    html = R.page("", "페이지를 찾을 수 없습니다", "요청한 페이지가 없습니다.", body)
    html = re.sub(r'<link rel="canonical" href="[^"]*">', "", html, count=1)
    html = re.sub(r'<meta property="og:url" content="[^"]*">', "", html, count=1)
    if '<meta name="robots"' not in html:
        html = html.replace("<title>", '<meta name="robots" content="noindex"><title>', 1)
    html = html.replace("<body", '<body data-nf', 1)
    (out_dir / "404.html").write_text(html, "utf-8")


def build(items, out_dir, base_url, coupang_url="", sample=False, extras=None):
    """페이지를 쓰고, 사이트맵에 넣을 경로 목록을 돌려준다."""
    extras = dict(extras or {})
    if extras.get("forests"):
        extras["forests"] = X.dedupe_forests(extras["forests"])
    # 대표 사진이 없지만 사진첩이 있는 곳(2026-12-22 14곳)은 사진첩 첫 장을 대표로
    imgs = extras.get("images") or {}
    items = [dict(c, image=(imgs.get(c["id"]) or {}).get("u", [""])[0]) if not c.get("image")
             and (imgs.get(c["id"]) or {}).get("u") else c for c in items]
    weather = extras.get("weather") or {}
    extras["_today"] = datetime.now(X.KST).date()
    extras["_knps_by_camp"] = X.knps_match(items, extras.get("knps") or [])
    R = Renderer(base_url, coupang_url, sample, extras.get("_data_date"))
    rels = []

    def emit(rel, title, desc, body, **kw):
        write_page(out_dir, rel, R.page(rel, title, desc, body, **kw))
        rels.append(rel)

    (out_dir / "assets").mkdir(parents=True, exist_ok=True)
    for f in ASSETS.iterdir():
        (out_dir / "assets" / f.name).write_bytes(f.read_bytes())
    shutil.copytree(ROOT_FILES, out_dir, dirs_exist_ok=True)

    by_do = defaultdict(list)
    for c in items:
        by_do[c["do"]].append(c)

    # 시도 / 시군구 / 시도×조건·테마
    region_links = []
    for do, camps in sorted(by_do.items(), key=lambda kv: -len(kv[1])):
        ds = _do_slug(do)
        region_links.append(f'<a href="{href(f"region/{ds}/")}">{esc(do)} <span class="muted">{len(camps):,}곳</span></a>')
        by_sgg = defaultdict(list)
        for c in camps:
            by_sgg[c["sigungu"]].append(c)
        sgg_links, facet_links = [], []
        for sgg, sc in sorted(by_sgg.items()):
            if sgg and len(sc) >= MIN_LIST:
                rel = f"region/{ds}/{sgg}/"
                sgg_links.append(f'<a href="{href(rel)}">{esc(sgg)} <span class="muted">{len(sc):,}곳</span></a>')
                wx = (weather.get("areas") or {}).get(f"{do}|{sgg}")
                _list_page(emit, rel, f'{esc(do)} {esc(sgg)} 캠핑장 <em>{len(sc):,}곳</em>',
                           f"{do} {sgg} 캠핑장 {len(sc):,}곳", sc, [(do, f"region/{ds}/"), (sgg, rel)],
                           extra=_weather_html(wx, weather.get("base", "")) if wx else "", show_region=False)
        for fs, fname, pred in ALL_FACETS:
            fc = [c for c in camps if pred(c)]
            if len(fc) >= MIN_LIST:
                rel = f"region/{ds}/{fs}/"
                facet_links.append(f'<a href="/{rel}">{esc(fname)} <span class="muted">{len(fc):,}곳</span></a>')
                _list_page(emit, rel, f'{esc(do)} {esc(fname)} 캠핑장 <em>{len(fc):,}곳</em>',
                           f"{do} {fname} 캠핑장 {len(fc):,}곳", fc, [(do, f"region/{ds}/"), (fname, rel)], aff=fs)
        body = f'<h1>{esc(do)} 캠핑장 <em>{len(camps):,}곳</em></h1><p class="lead">{esc(_summary(camps))}</p>'
        body += _minimap(camps)
        if sgg_links:
            body += f'<section class="c"><h2>시군구별</h2><div class="grid">{"".join(sgg_links)}</div></section>'
        if facet_links:
            body += f'<section class="c"><h2>조건·테마별</h2><div class="grid">{"".join(facet_links)}</div></section>'
        body += f'<section class="c"><h2>전체 {len(camps):,}곳</h2>{_cards(camps)}</section>'
        emit(f"region/{ds}/", f"{do} 캠핑장 {len(camps):,}곳", f"{do} 캠핑장 {len(camps):,}곳. {_summary(camps)}",
             body, crumbs=[(do, f"region/{ds}/")], image=_first_image(camps))

    # 전국×조건·테마
    nat_links = {"facet": [], "theme": []}
    theme_slugs = {s for s, _, _ in THEMES}
    for fs, fname, pred in ALL_FACETS:
        fc = [c for c in items if pred(c)]
        if len(fc) < MIN_LIST:
            continue
        kind = "theme" if fs in theme_slugs else "facet"
        rel = f"{kind}/{fs}/"
        nat_links[kind].append(f'<a href="/{rel}">{esc(fname)} <span class="muted">{len(fc):,}곳</span></a>')
        cnt = Counter(c["do"] for c in fc)
        links = "".join(
            f'<a href="{href(f"region/{_do_slug(d)}/{fs}/")}">{esc(d)} <span class="muted">{k:,}곳</span></a>'
            if k >= MIN_LIST else f'<span class="muted">{esc(d)} {k}곳</span>'
            for d, k in cnt.most_common())
        top = sorted(sorted(fc, key=lambda c: c["modified"], reverse=True), key=lambda c: not c.get("image"))[:24]
        body = (f'<h1>전국 {esc(fname)} 캠핑장 <em>{len(fc):,}곳</em></h1><p class="lead">{esc(_summary(fc))}</p>'
                f'{_minimap(fc)}<section class="c"><h2>시도별</h2><div class="grid">{links}</div></section>'
                f'<section class="c"><h2>최근 정보가 바뀐 곳</h2>{_cards(top, sortable=False)}'
                f'<p class="muted">시도를 고르면 전체 목록을 볼 수 있습니다.</p></section>')
        emit(rel, f"전국 {fname} 캠핑장 {len(fc):,}곳", f"전국 {fname} 캠핑장 {len(fc):,}곳. {_summary(fc)}", body,
             crumbs=[(fname, rel)], image=_first_image(fc), aff=fs)

    # 테마 모아보기
    emit("theme/", "계절·테마별 캠핑장", "여름 물놀이, 가을 단풍, 봄꽃, 겨울 눈꽃, 일출·일몰 명소 등 테마별 캠핑장 모음.",
         '<h1>계절·테마별 캠핑장</h1><p class="lead">고캠핑에 등록된 테마와 조건으로 캠핑장을 모았습니다.</p>'
         + "".join(f'<section class="c"><h2>{h}</h2><div class="grid">{"".join(nat_links[k])}</div></section>'
                   for k, h in (("theme", "계절·테마"), ("facet", "조건")) if nat_links[k])
         + ('<p class="row"><a class="btn ghost" href="/pet/">반려동물 동반 여행지 (관광지·식당 등) 지역별 보기</a></p>'
            if extras.get("pets") else ""),
         crumbs=[("테마", "theme/")])

    # 상세 페이지
    for do, camps in by_do.items():
        ds = _do_slug(do)
        for c in camps:
            crumbs, desc, body, ld, aff, bar = _detail(c, do, ds, camps, extras)
            emit(_camp_url(c), f"{c['name']} ({do} {c['sigungu']})", desc, body,
                 crumbs=crumbs, jsonld=ld, image=c.get("image", ""), aff=aff, bar=bar)

    # 지도 페이지 + 지도 데이터: [id, 이름, 위도, 경도, 지역, 사진, 유형, 조건 슬러그들]
    pts = [_pts([c])[0] + [" ".join(fs for fs, _, pred in ALL_FACETS if pred(c)), c["pets"], _total(c),
                           X.platform(c["resve_url"])[0]]
           for c in items if c["lat"] and c["lng"]]
    (out_dir / "assets" / "camps.json").write_text(json.dumps(pts, ensure_ascii=False, separators=(",", ":")), "utf-8")
    chips = _chips({}) + '<button type="button" class="chip reset" data-reset>조건 모두 해제</button>'
    emit("map/", "지도로 캠핑장 찾기", f"전국 캠핑장 {len(items):,}곳을 지도에서 찾고 조건으로 거를 수 있습니다.",
         '<h1>지도로 캠핑장 찾기</h1>'
         '<form class="search" role="search" onsubmit="return false"><label class="sr" for="q">검색</label>'
         '<input id="q" type="search" placeholder="이름이나 지역 (예: 가평, 글램핑)…" autocomplete="off" enterkeyhint="search">'
         '<button type="button" id="near" class="btn ghost">내 주변</button></form>'
         '<p class="muted" id="map-hint">조건을 여러 개 고르면 모두 만족하는 곳만 지도에 남습니다.</p>'
         f'<div class="chipbar" role="group" aria-label="조건으로 거르기" aria-describedby="map-hint">{chips}</div>'
         '<div id="bigmap" class="map big"><p class="muted">지도를 불러오는 중…</p></div>'
         '<p class="muted" id="count" aria-live="polite"></p><div id="results" class="cards sm"></div>',
         crumbs=[("지도", "map/")], wide=True)

    winter = _winter_page(emit, items, extras["_today"])
    near_links, pet_near_links = _near_pages(emit, items, winter)
    pet_region_links, n_places = _pet_pages(emit, items, by_do, extras)
    _forest_pages(emit, extras)
    _checklist_page(emit)
    emit("saved/", "찜한 캠핑장 비교", "찜한 캠핑장을 모아 보고 2~3곳을 나란히 비교합니다.",
         '<h1>찜한 캠핑장</h1><p class="lead">캠핑장 페이지에서 찜하기를 누른 곳이 여기에 모입니다. '
         '찜 목록은 이 기기의 브라우저에만 저장되고 어디에도 보내지 않습니다.</p>'
         '<div id="saved" class="saved"><p class="muted">불러오는 중…</p></div>'
         '<section class="c" id="compare"><h2>나란히 비교</h2><p class="muted">비교할 캠핑장을 2~3곳 고르세요.</p>'
         '<div class="tbl"><table class="cmp" hidden></table></div></section>'
         '<script type="application/json" id="fnames">'
         + json.dumps({fs: n for fs, n, _ in FACETS}, ensure_ascii=False) + "</script>",
         crumbs=[("찜", "saved/")])

    _about_page(emit, len(items), bool(coupang_url))
    _not_found_page(out_dir, R, region_links)

    # 홈
    with_img = [c for c in items if c.get("image")]
    picks = sorted(with_img, key=lambda c: c["modified"], reverse=True)[:16]
    body = ('<section class="intro">'
            '<h1>오늘 밤은 숲에서 쉬어 가세요</h1>'
            f'<p class="lead">전국 캠핑장 {len(items):,}곳을 지도와 지역, 도시 근교, 조건과 계절 테마로 찾습니다. '
            '정보는 매일 새벽 공공데이터로 새로 고칩니다.</p>'
            '<form class="search" role="search" action="/map/"><label class="sr" for="hq">검색</label>'
            '<input id="hq" name="q" type="search" placeholder="예: 가평, 글램핑, 숲속…" autocomplete="off" enterkeyhint="search">'
            '<button class="btn">검색</button></form>'
            '<div class="hero-acts"><a class="btn" href="/map/">지도에서 찾기</a>'
            '<a class="btn ghost" href="/near/">도시 근교 캠핑장</a></div></section>')
    shown = set()
    if near_links:
        body += f'<section class="c"><h2>도시 근교 캠핑장</h2><div class="grid">{"".join(near_links)}</div></section>'
    picks = [c for c in picks if c["id"] not in shown][:8]
    if picks:
        body += ('<section class="c"><h2>요즘 소식이 바뀐 캠핑장</h2><div class="strip cards-strip">'
                 + "".join(_card(c) for c in picks) + "</div></section>")
    shown |= {c["id"] for c in picks}
    month = date.today().month
    slug, sname, sraw, sline = SEASON[month]
    season = [c for c in with_img if sraw in c["themes"] and c["id"] not in shown]
    season = sorted(season, key=lambda c: c["modified"], reverse=True)[:8]
    if season:
        n_season = sum(1 for c in items if sraw in c["themes"])
        body += (f'<section class="c"><h2>지금 가기 좋은 곳: {esc(sname)}</h2><p class="muted">{esc(sline)} '
                 f'{esc(sname)} 테마 캠핑장은 {n_season:,}곳입니다.</p>'
                 '<div class="strip cards-strip">' + "".join(_card(c) for c in season) + '</div>'
                 f'<p class="row"><a class="btn ghost" href="/theme/{slug}/">{esc(sname)} 캠핑장 모두 보기</a>'
                 + (f'<a class="btn ghost" href="/{winter[0]}">서울 근교 겨울 캠핑장 비교</a>'
                    if winter and slug == "winter" else "")
                 + ('<a class="btn ghost" href="/facet/winterready/">겨울 캠핑 준비된 곳 (전기·온수)</a>'
                    '<a class="btn ghost" href="/checklist/#winter">겨울 준비물</a>' if slug == "winter" else "")
                 + '</p></section>')
    body += f'<section class="c" id="regions"><h2>지역별</h2><div class="grid">{"".join(region_links)}</div></section>'
    for kind, h in (("facet", "조건별"), ("theme", "계절·테마별")):
        if nat_links[kind]:  # 빈 구역은 만들지 않는다
            body += f'<section class="c"><h2>{h}</h2><div class="grid">{"".join(nat_links[kind])}</div></section>'
    if pet_region_links:  # 반려동물은 조건 카테고리 중 하나로만 (홈 맨 아래 한 줄)
        body += ('<p class="row"><a class="btn ghost" href="/pet/">반려동물 동반 여행지 지역별 보기 '
                 f'<span class="muted">{n_places:,}곳</span></a></p>')
    emit("", "전국 캠핑장 지역·조건·지도로 찾기",
         f"전국 캠핑장 {len(items):,}곳을 지도·지역·도시 근교·조건·계절 테마별로 찾습니다. 정보는 매일 공공데이터로 갱신합니다.",
         body)  # 공유 이미지는 특정 캠핑장 사진이 아니라 사이트 대표 이미지
    return rels
