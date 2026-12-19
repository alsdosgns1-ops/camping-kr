"""KR 캠핑장 사이트: 한국관광공사 고캠핑 정보 조회서비스 → 정적 페이지.

페이지는 정적 HTML이라 검색엔진이 그대로 읽는다. 지도·검색·정렬·내 주변은 브라우저에서만 동작하는 덤이며,
실패해도 본문(목록·상세 정보)은 정상으로 보인다.
"""
import html as htmllib
import json
import math
import os
import pathlib
import time
import urllib.parse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

from engine import core
from engine.core import esc, http_get_json, write_page

KEY_ENV = "DATA_GO_KR_KEY"
REQUIRED = ("id", "name", "do", "addr")
MIN_COUNT = 500
SITE_NAME = "캠핑장 찾기"
SOURCE = "한국관광공사 고캠핑 정보 조회서비스 (공공데이터포털)"
API = "https://apis.data.go.kr/B551011/GoCamping/basedList"
IMAGE_API = "https://apis.data.go.kr/B551011/GoCamping/imageList"
WEATHER_API = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst"
ASSETS = pathlib.Path(__file__).parent / "camping_kr_assets"

# 카카오 지도 JavaScript 키: 웹페이지에 공개되는 값이며, 카카오 개발자 콘솔에 등록한 도메인에서만 동작한다
KAKAO_JS_KEY = os.environ.get("KAKAO_JS_KEY") or "942b3eba333e1566f7f32d3eaad04b9a"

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
)

# (슬러그, 이름, 조건) — 목록 페이지는 3곳 이상일 때만 만든다 (빈 페이지 금지)
FACETS = [
    ("pet", "반려동물 동반", lambda c: c["pets"].startswith("가능")),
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
AFF_DEFAULT = "텐트·타프·랜턴 등 캠핑용품 보러 가기"

SITE_KINDS = [("gnrlSiteCo", "일반"), ("autoSiteCo", "자동차"), ("glampSiteCo", "글램핑"),
              ("caravSiteCo", "카라반"), ("indvdlCaravSiteCo", "개인 카라반")]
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
    }


# ---------- 부가 데이터: 사진 갤러리, 날씨 (실패해도 빌드는 계속) ----------

IMAGE_CACHE = "camping_kr_images.json"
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
    return {"images": images, "weather": weather}, notes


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
    bs = list(c["types"][:2])
    if c["pets"].startswith("가능"):
        bs.append("반려동물")
    if "온라인실시간예약" in c.get("resve", []):
        bs.append("온라인예약")
    return "".join(f'<i{" class=pet" if b == "반려동물" else ""}>{esc(b)}</i>' for b in bs[:limit])


def _card(c, show_region=True, note=""):
    region = esc(c["sigungu"]) if show_region else ""
    meta = (f'<span class="note">{esc(note)}</span>' if note else "") + region
    flags = " ".join(fs for fs, _, pred in FACETS if pred(c))
    return (f'<a class="card" href="/{_camp_url(c)}" data-n="{esc(c["name"])}" data-m="{esc(c["modified"])}" '
            f'data-i="{1 if c.get("image") else 0}" data-f="{flags}">{_photo(c, 400, 260)}'
            f'<div class="cb"><b>{esc(c["name"])}</b><span class="rg">{meta}</span>'
            f'<span class="bd">{_badges(c)}</span></div></a>')


def _chips(counts, skip=()):
    """조건 토글 버튼: 여러 개를 고르면 모두 만족하는 곳만 남는다(AND)."""
    return "".join(f'<button type="button" class="chip" data-f="{fs}" aria-pressed="false">{esc(fname)}'
                   f'{f" <span>{counts[fs]}</span>" if counts else ""}</button>'
                   for fs, fname, _ in FACETS if fs not in skip and (not counts or counts.get(fs)))


def _cards(camps, show_region=True, sortable=True, skip=()):
    camps = sorted(camps, key=lambda c: (not c.get("image"), c["sigungu"], c["name"]))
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
        tools = (f'{filt}<div class="tools"><label>정렬 <select class="sort">'
                 '<option value="i">사진 있는 곳 먼저</option><option value="n">이름순</option>'
                 '<option value="m">최근 정보 갱신순</option></select></label></div>')
    return (tools + '<div class="cards">' + "".join(_card(c, show_region) for c in camps) + "</div>"
            + '<div class="empty" hidden><p>고른 조건을 모두 만족하는 캠핑장이 없습니다. 조건을 하나 빼 보세요.</p>'
              '<button type="button" class="btn ghost" data-reset>조건 모두 해제</button></div>')


GOCAMP_UPLOAD = "https://gocamping.or.kr/upload/camp/"


def _short_img(u):
    """지도 데이터 용량을 줄이려고 고캠핑 사진은 경로 뒷부분만 저장한다 (브라우저에서 주소를 다시 조립)."""
    return u[len(GOCAMP_UPLOAD):] if u.startswith(GOCAMP_UPLOAD) else u


def _pts(camps):
    """지도용 좌표 데이터: [id, 이름, 위도, 경도, 지역, 사진(짧은 경로), 유형]"""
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


ASSET_VERSION = "4"


class Renderer:
    def __init__(self, base_url, coupang_url="", sample=False):
        self.base_url = base_url.rstrip("/")
        self.coupang_url = coupang_url
        self.sample = sample
        self.today = date.today().isoformat()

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
        if image:
            og += f'<meta property="og:image" content="{esc(image)}"><meta name="twitter:card" content="summary_large_image">'
        return f"""<!DOCTYPE html>
<html lang="ko" data-kakao="{esc(KAKAO_JS_KEY)}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{esc(title)} | {SITE_NAME}</title><meta name="description" content="{esc(desc)}">{robots}{VERIFY_META}
<link rel="canonical" href="{esc(url)}">{og}<meta name="theme-color" content="#1F3A2E">
<link rel="preconnect" href="https://wsrv.nl"><link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Gowun+Batang:wght@700&family=IBM+Plex+Sans+KR:wght@400;600&display=swap"><link rel="stylesheet" href="/assets/style.css?v={ASSET_VERSION}">
<script>function imgErr(e){{if(e.dataset.o&&!e.dataset.f){{e.dataset.f=1;e.src=e.dataset.o}}else{{e.remove()}}}}</script>
<script src="/assets/app.js?v={ASSET_VERSION}" defer></script>{ld}</head>
<body{' class="has-bar"' if bar else ''}><a class="skip" href="#main">본문 바로가기</a>
<header class="top"><div class="w hd"><a class="logo" href="/">{SITE_NAME}</a>
<nav aria-label="주 메뉴"><a href="/map/">지도</a><a href="/theme/">테마</a><a href="/facet/pet/">반려동물</a></nav></div></header>
<main id="main" class="w{' wide' if wide else ''}">{banner}{crumb}{body}{self.affiliate(aff)}
<footer>데이터 출처: {esc(SOURCE)}. 사진: 고캠핑(한국관광공사). 정보는 매일 자동으로 갱신되며({self.today}), 예약·운영 여부는 캠핑장에 직접 확인하세요.</footer>
</main>{bar}</body></html>"""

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
        acts.append(_ext(_kakao(c), "카카오맵에서 보기"))
    if c["homepage"].startswith("http"):
        acts.append(_ext(c["homepage"], "홈페이지"))
    return acts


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
    if acts:
        body += ('<div class="acts">' + "".join(a.replace('<a class="', '<a class="in-bar ', 1) if i < 3 else a
                                               for i, a in enumerate(acts)) + "</div>")

    if gallery:
        body += ('<section class="c"><h2>사진</h2><div class="strip">' + "".join(
            f'<a href="{esc(u)}" target="_blank" rel="noopener" aria-label="{esc(c["name"])} 사진 {i + 1} 원본 (새 창)"><img src="{esc(img_url(u, 480, 320))}" '
            f'alt="{esc(c["name"])} 사진 {i + 1}" width="480" height="320" loading="lazy" decoding="async" onerror="imgErr(this)"></a>'
            for i, u in enumerate(gallery[:10])) + '</div><p class="muted">사진을 누르면 원본이 열립니다 (용량이 큽니다).</p></section>')


    facts = [("주소", c["addr"]), ("전화", c["tel"]), ("유형", ", ".join(c["types"])),
             ("입지", _pretty(c["env"])), ("반려동물", c["pets"]), ("운영 기간", _pretty(c["season"])),
             ("운영일", _pretty(c["days"])), ("예약 방법", _pretty(c.get("resve", []))), ("화로대", c.get("brazier")),
             ("테마", _pretty(c["themes"])),
             ("트레일러·카라반 동반", ", ".join(x for x, ok in (("트레일러", c.get("trailer")), ("카라반", c.get("carav_ok"))) if ok))]
    rows = "".join(f"<tr><th>{k}</th><td>{esc(v)}</td></tr>" for k, v in facts if v)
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

    if c["feature"] or c["desc"]:
        body += (f'<section class="c"><h2>소개</h2><p class="pre">{esc(c["feature"] or c["desc"])}</p>'
                 f'<p class="muted">출처: 고캠핑</p></section>')
    if wx:
        body += _weather_html(wx, wx_all.get("base", ""))

    if c["lat"] and c["lng"]:
        body += ('<section class="c detail-map"><h2>위치</h2><p>' + esc(c["addr"]) + "</p>"
                 + _minimap([c] + [o for _, o in near], "지도에서 위치 보기")
                 + (f'<h3>오시는 길</h3><p class="pre">{esc(c["direction"])}</p>' if c.get("direction") else "")
                 + "</section>")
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


def build(items, out_dir, base_url, coupang_url="", sample=False, extras=None):
    """페이지를 쓰고, 사이트맵에 넣을 경로 목록을 돌려준다."""
    extras = extras or {}
    weather = extras.get("weather") or {}
    R = Renderer(base_url, coupang_url, sample)
    rels = []

    def emit(rel, title, desc, body, **kw):
        write_page(out_dir, rel, R.page(rel, title, desc, body, **kw))
        rels.append(rel)

    (out_dir / "assets").mkdir(parents=True, exist_ok=True)
    for f in ASSETS.iterdir():
        (out_dir / "assets" / f.name).write_bytes(f.read_bytes())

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
                   for k, h in (("theme", "계절·테마"), ("facet", "조건")) if nat_links[k]),
         crumbs=[("테마", "theme/")])

    # 상세 페이지
    for do, camps in by_do.items():
        ds = _do_slug(do)
        for c in camps:
            crumbs, desc, body, ld, aff, bar = _detail(c, do, ds, camps, extras)
            emit(_camp_url(c), f"{c['name']} ({do} {c['sigungu']})", desc, body,
                 crumbs=crumbs, jsonld=ld, image=c.get("image", ""), aff=aff, bar=bar)

    # 지도 페이지 + 지도 데이터: [id, 이름, 위도, 경도, 지역, 사진, 유형, 조건 슬러그들]
    pts = [_pts([c])[0] + [" ".join(fs for fs, _, pred in ALL_FACETS if pred(c))]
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

    # 홈
    with_img = [c for c in items if c.get("image")]
    picks = sorted(with_img, key=lambda c: c["modified"], reverse=True)[:8]
    body = ('<section class="intro">'
            '<h1>오늘 밤은 숲에서 쉬어 가세요</h1>'
            f'<p class="lead">전국 캠핑장 {len(items):,}곳을 지도와 지역, 반려동물 동반, 계절 테마로 찾을 수 있습니다. '
            '정보는 매일 새벽 공공데이터로 새로 고칩니다.</p>'
            '<form class="search" role="search" action="/map/"><label class="sr" for="hq">검색</label>'
            '<input id="hq" name="q" type="search" placeholder="예: 가평, 글램핑, 숲속…" autocomplete="off" enterkeyhint="search">'
            '<button class="btn">검색</button></form>'
            '<p><a class="btn ghost wide" href="/map/">지도에서 찾기</a></p></section>')
    if picks:
        body += ('<section class="c"><h2>요즘 소식이 바뀐 캠핑장</h2><div class="strip cards-strip">'
                 + "".join(_card(c) for c in picks) + "</div></section>")
    shown = {c["id"] for c in picks}
    pets = [c for c in sorted((c for c in with_img if c["pets"].startswith("가능")), key=lambda c: c["modified"], reverse=True)
            if c["id"] not in shown][:8]
    shown |= {c["id"] for c in pets}
    if pets:
        n_pet = sum(1 for c in items if c["pets"].startswith("가능"))
        body += ('<section class="c"><h2>반려견과 함께</h2>'
                 f'<p class="muted">반려동물 동반이 가능한 캠핑장은 {n_pet:,}곳입니다. 동반 조건은 캠핑장마다 다르니 예약 전에 확인하세요.</p>'
                 '<div class="strip cards-strip">' + "".join(_card(c) for c in pets) + '</div>'
                 '<p><a class="btn ghost" href="/facet/pet/">반려동물 동반 캠핑장 모두 보기</a></p></section>')
    month = date.today().month
    slug, sname, sraw, sline = SEASON[month]
    season = [c for c in with_img if sraw in c["themes"] and c["id"] not in shown]
    season = sorted(season, key=lambda c: c["modified"], reverse=True)[:8]
    if season:
        n_season = sum(1 for c in items if sraw in c["themes"])
        body += (f'<section class="c"><h2>지금 가기 좋은 곳: {esc(sname)}</h2><p class="muted">{esc(sline)} '
                 f'{esc(sname)} 테마 캠핑장은 {n_season:,}곳입니다.</p>'
                 '<div class="strip cards-strip">' + "".join(_card(c) for c in season) + '</div>'
                 f'<p><a class="btn ghost" href="/theme/{slug}/">{esc(sname)} 캠핑장 모두 보기</a></p></section>')
    body += f'<section class="c" id="regions"><h2>지역별</h2><div class="grid">{"".join(region_links)}</div></section>'
    for kind, h in (("facet", "조건별"), ("theme", "계절·테마별")):
        if nat_links[kind]:  # 빈 구역은 만들지 않는다
            body += f'<section class="c"><h2>{h}</h2><div class="grid">{"".join(nat_links[kind])}</div></section>'
    emit("", "전국 캠핑장 지역·조건·지도로 찾기",
         f"전국 캠핑장 {len(items):,}곳을 지도, 지역, 반려동물·글램핑·카라반 조건, 계절 테마별로 매일 갱신합니다.",
         body, image=_first_image(picks))
    return rels
