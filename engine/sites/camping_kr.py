"""KR 캠핑장 사이트: 한국관광공사 고캠핑 정보 조회서비스 → 정적 페이지."""
import json
import math
import urllib.parse
from collections import Counter, defaultdict
from datetime import date

from engine.core import esc, http_get_json, write_page

KEY_ENV = "DATA_GO_KR_KEY"
REQUIRED = ("id", "name", "do", "addr")
MIN_COUNT = 500
SITE_NAME = "캠핑장 찾기"
SOURCE = "한국관광공사 고캠핑 정보 조회서비스 (공공데이터포털)"
API = "https://apis.data.go.kr/B551011/GoCamping/basedList"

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
]
MIN_LIST = 3


def _split(s):
    return [x.strip() for x in (s or "").split(",") if x.strip()]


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

    return {
        "id": str(r.get("contentId") or ""),
        "name": (r.get("facltNm") or "").strip(),
        "intro": (r.get("lineIntro") or r.get("intro") or "").strip()[:300],
        "do": _canon_do(r.get("doNm")),
        "sigungu": (r.get("sigunguNm") or "").strip(),
        "addr": (r.get("addr1") or "").strip(),
        "lat": num(r.get("mapY")),
        "lng": num(r.get("mapX")),
        "tel": (r.get("tel") or "").strip().strip("-").strip(),
        "homepage": (r.get("homepage") or "").strip(),
        "resve_url": (r.get("resveUrl") or "").strip(),
        "types": _split(r.get("induty")),
        "env": _split(r.get("lctCl")),
        "facilities": _split(r.get("sbrsCl")),
        "themes": _split(r.get("themaEnvrnCl")),
        "pets": (r.get("animalCmgCl") or "").strip(),
        "season": (r.get("operPdCl") or "").strip(),
        "days": (r.get("operDeCl") or "").strip(),
        "modified": (r.get("modifiedtime") or "")[:10],
    }


# ---------- 렌더링 ----------

CSS = """:root{--accent:#7270ff;--ink:#2f2b4a;--slate:#4b5563;--silver:#9ca3af;--mist:#e5e7eb;--paper:#fff;--bone:#f9fafb;--pebble:#f3f4f6}
@media (prefers-color-scheme:dark){:root{--ink:#e7e6f5;--slate:#b4b8c4;--silver:#7d8290;--mist:#2e2c40;--paper:#1c1a2c;--bone:#232136;--pebble:#151422}}
*{box-sizing:border-box}body{margin:0;background:var(--pebble);color:var(--ink);font-family:"Plus Jakarta Sans","Noto Sans KR",system-ui,sans-serif;font-size:16px;line-height:1.6;letter-spacing:.01em}
.w{max-width:960px;margin:0 auto;padding:24px 16px 64px}a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
header.top{display:flex;justify-content:space-between;align-items:center;padding:8px 0 16px}header.top a{color:var(--ink);font-weight:700}
nav.crumb{font-size:14px;color:var(--slate);margin-bottom:8px}
h1{font-size:clamp(26px,5vw,36px);line-height:1.15;letter-spacing:-.025em;margin:8px 0 12px}h1 em{font-style:normal;color:var(--accent)}
h2{font-size:20px;margin:0 0 12px}.lead{color:var(--slate);margin:0 0 24px}
.c{background:var(--paper);border:1px solid var(--mist);border-radius:8px;padding:24px;margin-bottom:16px}
table{width:100%;border-collapse:collapse;font-size:15px}td,th{padding:8px;border-bottom:1px solid var(--mist);text-align:left;vertical-align:top}th{color:var(--slate);font-weight:600;font-size:13px}
.chips{display:flex;flex-wrap:wrap;gap:8px;padding:0;margin:0;list-style:none}.chips li{background:var(--bone);border:1px solid var(--mist);border-radius:9999px;padding:2px 12px;font-size:14px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:8px}.grid a{display:block;background:var(--bone);border:1px solid var(--mist);border-radius:8px;padding:12px}
.muted{color:var(--silver);font-size:13px}.ad{border-color:var(--accent)}.banner{background:var(--accent);color:#fff;padding:8px 16px;border-radius:8px;margin-bottom:16px}
footer{color:var(--silver);font-size:13px;margin-top:32px}"""


class Renderer:
    def __init__(self, base_url, coupang_url="", sample=False):
        self.base_url = base_url.rstrip("/")
        self.coupang_url = coupang_url
        self.sample = sample
        self.today = date.today().isoformat()

    def page(self, rel, title, desc, body, crumbs=(), jsonld=None):
        crumb = ""
        if crumbs:
            parts = ['<a href="/">홈</a>'] + [f'<a href="{href(u)}">{esc(n)}</a>' for n, u in crumbs[:-1]]
            parts.append(esc(crumbs[-1][0]))
            crumb = '<nav class="crumb">' + " › ".join(parts) + "</nav>"
        ld_json = json.dumps(jsonld, ensure_ascii=False).replace("<", "\\u003c")  # </script> 주입 방지
        ld = f'<script type="application/ld+json">{ld_json}</script>' if jsonld else ""
        banner = '<div class="banner">샘플 데이터로 만든 테스트 페이지입니다. 실제 캠핑장 정보가 아닙니다.</div>' if self.sample else ""
        robots = '<meta name="robots" content="noindex">' if self.sample else ""
        return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} | {SITE_NAME}</title><meta name="description" content="{esc(desc)}">{robots}{VERIFY_META}
<link rel="canonical" href="{esc(self.base_url + '/' + urllib.parse.quote(rel))}">
<link rel="stylesheet" href="/assets/style.css">{ld}</head>
<body><div class="w"><header class="top"><a href="/">⛺ {SITE_NAME}</a><span class="muted">매일 자동 갱신 · {self.today}</span></header>
{banner}{crumb}{body}{self.affiliate()}
<footer>데이터 출처: {esc(SOURCE)}. 정보는 매일 자동으로 갱신되며, 예약·운영 여부는 캠핑장에 직접 확인하세요.</footer>
</div></body></html>"""

    def affiliate(self):
        if not self.coupang_url:
            return ""
        return (f'<div class="c ad"><h2>캠핑 준비물 챙기기</h2><p><a href="{esc(self.coupang_url)}" rel="sponsored nofollow">'
                f'텐트·타프·랜턴 등 캠핑용품 보러 가기 →</a></p><p class="muted">이 게시물은 쿠팡 파트너스 활동의 일환으로, '
                f'이에 따른 일정액의 수수료를 제공받습니다.</p></div>')


def _dist_km(a, b):
    if None in (a["lat"], a["lng"], b["lat"], b["lng"]):
        return None
    la1, lo1, la2, lo2 = map(math.radians, (a["lat"], a["lng"], b["lat"], b["lng"]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def href(rel):
    return "/" + urllib.parse.quote(rel)


def _do_slug(do):
    return DO_SLUG.get(do, do)


def _camp_url(c):
    return f"camp/{c['id']}/"


def _table(camps, show_region=True):
    rows = []
    for c in sorted(camps, key=lambda c: (c["sigungu"], c["name"])):
        region = f"<td>{esc(c['sigungu'])}</td>" if show_region else ""
        rows.append(f'<tr><td><a href="/{_camp_url(c)}">{esc(c["name"])}</a></td>{region}'
                    f'<td>{esc(", ".join(c["types"]) or "-")}</td><td>{esc(c["pets"] or "-")}</td></tr>')
    head = "<th>시군구</th>" if show_region else ""
    return (f'<table><thead><tr><th>캠핑장</th>{head}<th>유형</th><th>반려동물</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table>')


def _summary(camps):
    """목록의 특징을 숫자로 요약한 문장 (데이터 기반 고유 문장)."""
    n = len(camps)
    bits = []
    for _, name, pred in FACETS:
        k = sum(1 for c in camps if pred(c))
        if k:
            bits.append(f"{name} {k}곳({k * 100 // n}%)")
    top = Counter(c["sigungu"] for c in camps if c["sigungu"]).most_common(1)
    s = f"모두 {n}곳입니다."
    if bits:
        s += " 이 가운데 " + ", ".join(bits[:4]) + "입니다."
    if top and len({c['sigungu'] for c in camps}) > 1:
        s += f" 가장 많은 곳은 {top[0][0]}({top[0][1]}곳)입니다."
    return s


def build(items, out_dir, base_url, coupang_url="", sample=False):
    """페이지를 쓰고, 사이트맵에 넣을 경로 목록을 돌려준다."""
    R = Renderer(base_url, coupang_url, sample)
    rels = []

    def emit(rel, *a, **kw):
        write_page(out_dir, rel, R.page(rel, *a, **kw))
        rels.append(rel)

    (out_dir / "assets").mkdir(parents=True, exist_ok=True)
    (out_dir / "assets" / "style.css").write_text(CSS, "utf-8")

    by_do = defaultdict(list)
    for c in items:
        by_do[c["do"]].append(c)

    # 시도 / 시군구 / 시도×조건
    region_links = []
    for do, camps in sorted(by_do.items(), key=lambda kv: -len(kv[1])):
        ds = _do_slug(do)
        region_links.append(f'<a href="{href(f"region/{ds}/")}">{esc(do)} <span class="muted">{len(camps)}곳</span></a>')
        by_sgg = defaultdict(list)
        for c in camps:
            by_sgg[c["sigungu"]].append(c)
        sgg_links, facet_links = [], []
        for sgg, sc in sorted(by_sgg.items()):
            if sgg and len(sc) >= MIN_LIST:
                rel = f"region/{ds}/{sgg}/"
                sgg_links.append(f'<a href="{href(rel)}">{esc(sgg)} <span class="muted">{len(sc)}곳</span></a>')
                emit(rel, f"{do} {sgg} 캠핑장 {len(sc)}곳", f"{do} {sgg} 캠핑장 {len(sc)}곳. {_summary(sc)}",
                     f'<h1>{esc(do)} {esc(sgg)} 캠핑장 <em>{len(sc)}곳</em></h1><p class="lead">{esc(_summary(sc))}</p>'
                     f'<div class="c">{_table(sc, show_region=False)}</div>',
                     crumbs=[(do, f"region/{ds}/"), (sgg, rel)])
        for fs, fname, pred in FACETS:
            fc = [c for c in camps if pred(c)]
            if len(fc) >= MIN_LIST:
                rel = f"region/{ds}/{fs}/"
                facet_links.append(f'<a href="/{rel}">{esc(fname)} <span class="muted">{len(fc)}곳</span></a>')
                emit(rel, f"{do} {fname} 캠핑장 {len(fc)}곳", f"{do} {fname} 캠핑장 {len(fc)}곳. {_summary(fc)}",
                     f'<h1>{esc(do)} {esc(fname)} 캠핑장 <em>{len(fc)}곳</em></h1><p class="lead">{esc(_summary(fc))}</p>'
                     f'<div class="c">{_table(fc)}</div>',
                     crumbs=[(do, f"region/{ds}/"), (fname, rel)])
        body = f'<h1>{esc(do)} 캠핑장 <em>{len(camps)}곳</em></h1><p class="lead">{esc(_summary(camps))}</p>'
        if facet_links:
            body += f'<div class="c"><h2>조건별</h2><div class="grid">{"".join(facet_links)}</div></div>'
        if sgg_links:
            body += f'<div class="c"><h2>시군구별</h2><div class="grid">{"".join(sgg_links)}</div></div>'
        body += f'<div class="c"><h2>전체 목록</h2>{_table(camps)}</div>'
        emit(f"region/{ds}/", f"{do} 캠핑장 {len(camps)}곳", f"{do} 캠핑장 {len(camps)}곳. {_summary(camps)}",
             body, crumbs=[(do, f"region/{ds}/")])

    # 전국×조건
    nat_facets = []
    for fs, fname, pred in FACETS:
        fc = [c for c in items if pred(c)]
        if len(fc) < MIN_LIST:
            continue
        rel = f"facet/{fs}/"
        nat_facets.append(f'<a href="/{rel}">{esc(fname)} <span class="muted">{len(fc)}곳</span></a>')
        cnt = Counter(c["do"] for c in fc)
        links = "".join(
            f'<a href="{href(f"region/{_do_slug(d)}/{fs}/")}">{esc(d)} <span class="muted">{k}곳</span></a>'
            if k >= MIN_LIST else f'<span class="muted">{esc(d)} {k}곳</span>'
            for d, k in cnt.most_common())
        emit(rel, f"전국 {fname} 캠핑장 {len(fc)}곳", f"전국 {fname} 캠핑장 {len(fc)}곳. {_summary(fc)}",
             f'<h1>전국 {esc(fname)} 캠핑장 <em>{len(fc)}곳</em></h1><p class="lead">{esc(_summary(fc))}</p>'
             f'<div class="c"><h2>시도별</h2><div class="grid">{links}</div></div>',
             crumbs=[(fname, rel)])

    # 상세 페이지 (근처 캠핑장 5곳: 같은 시도 안에서 거리순)
    for do, camps in by_do.items():
        ds = _do_slug(do)
        for c in camps:
            near = sorted(((d, o) for o in camps if o is not c for d in [_dist_km(c, o)] if d is not None),
                          key=lambda t: t[0])[:5]
            facts = [("주소", c["addr"]), ("전화", c["tel"]), ("유형", ", ".join(c["types"])),
                     ("입지", ", ".join(c["env"])), ("반려동물", c["pets"]), ("운영 기간", c["season"]),
                     ("운영일", c["days"]), ("테마", ", ".join(c["themes"]))]
            rows = "".join(f"<tr><th>{k}</th><td>{esc(v)}</td></tr>" for k, v in facts if v)
            links = []
            if c["lat"] and c["lng"]:
                links.append(f'<a href="https://map.kakao.com/link/map/{urllib.parse.quote(c["name"])},{c["lat"]},{c["lng"]}" '
                             f'rel="nofollow">카카오맵에서 보기</a>')
            if c["resve_url"].startswith("http"):
                links.append(f'<a href="{esc(c["resve_url"])}" rel="nofollow">예약 페이지</a>')
            if c["homepage"].startswith("http"):
                links.append(f'<a href="{esc(c["homepage"])}" rel="nofollow">홈페이지</a>')
            body = f'<h1>{esc(c["name"])}</h1><p class="lead">{esc(c["intro"] or c["addr"])}</p>'
            body += f'<div class="c"><table>{rows}</table>'
            body += f'<p>{" · ".join(links)}</p></div>' if links else "</div>"
            if c["facilities"]:
                body += '<div class="c"><h2>부대시설</h2><ul class="chips">' + "".join(
                    f"<li>{esc(f)}</li>" for f in c["facilities"]) + "</ul></div>"
            if near:
                body += '<div class="c"><h2>근처 캠핑장</h2><table>' + "".join(
                    f'<tr><td><a href="/{_camp_url(o)}">{esc(o["name"])}</a></td><td>{esc(o["sigungu"])}</td>'
                    f'<td>{d:.1f}km</td></tr>' for d, o in near) + "</table></div>"
            body += f'<p class="muted">정보 수정일 {esc(c["modified"] or "-")}</p>'
            ld = {"@context": "https://schema.org", "@type": "Campground", "name": c["name"],
                  "address": c["addr"], "telephone": c["tel"] or None}
            if c["lat"] and c["lng"]:
                ld["geo"] = {"@type": "GeoCoordinates", "latitude": c["lat"], "longitude": c["lng"]}
            crumbs = [(do, f"region/{ds}/")]
            if c["sigungu"] and sum(1 for o in camps if o["sigungu"] == c["sigungu"]) >= MIN_LIST:
                crumbs.append((c["sigungu"], f"region/{ds}/{c['sigungu']}/"))
            crumbs.append((c["name"], _camp_url(c)))
            emit(_camp_url(c), f"{c['name']} ({do} {c['sigungu']})",
                 f"{c['name']}: {c['addr']}. {', '.join(c['types'])}. {c['intro'][:80]}", body,
                 crumbs=crumbs, jsonld={k: v for k, v in ld.items() if v})

    # 홈
    recent = sorted((c for c in items if c["modified"]), key=lambda c: c["modified"], reverse=True)[:15]
    body = (f'<h1>전국 캠핑장 <em>{len(items)}곳</em>, 매일 갱신</h1>'
            f'<p class="lead">공공데이터로 전국 캠핑장을 지역과 조건별로 정리했습니다. {esc(_summary(items))}</p>'
            f'<div class="c"><h2>지역별</h2><div class="grid">{"".join(region_links)}</div></div>'
            f'<div class="c"><h2>조건별</h2><div class="grid">{"".join(nat_facets)}</div></div>')
    if recent:
        body += '<div class="c"><h2>최근 정보가 바뀐 캠핑장</h2><table>' + "".join(
            f'<tr><td><a href="/{_camp_url(c)}">{esc(c["name"])}</a></td><td>{esc(c["do"])} {esc(c["sigungu"])}</td>'
            f'<td class="muted">{esc(c["modified"])}</td></tr>' for c in recent) + "</table></div>"
    emit("", "전국 캠핑장 지역·조건별 찾기", f"전국 캠핑장 {len(items)}곳을 지역, 반려동물, 글램핑, 카라반 조건별로 매일 갱신합니다.",
         body)
    return rels
