"""us_recalls 정적 페이지: 홈, 제조사, 모델, 모델·연식, 리콜 건, 위험·최근 목록, 소개, 404.

2026-12-21 개편 (docs/superpowers/specs/2026-12-21-us-recalls-redesign.md):
- 방문자가 첫 화면에서 '내 차에 리콜이 있나 / 얼마나 위험한가 / 뭘 해야 하나'를 바로 알게 한다.
- 카드·이모지·'Safety risk' 알약을 없애고, 문제를 문장으로 쓴 줄 목록으로 보여준다.
- '할 일'과 VIN 안내는 페이지마다 한 번만.
URL·페이지 구성은 바꾸지 않는다.
"""
import hashlib
import json
import pathlib
import re
import shutil
from collections import Counter, defaultdict
from datetime import date, timedelta

from engine.core import ICON_LINKS, esc, write_page
from engine.sites import us_recalls_text as T

ASSETS = pathlib.Path(__file__).parent / "us_recalls_assets"
ROOT_FILES = pathlib.Path(__file__).parent / "us_recalls_root"  # 사이트 맨 위 주소에 그대로 나가는 파일(아이콘)
SITE_NAME = "Car Recall Lookup"
NHTSA_URL = "https://www.nhtsa.gov/recalls"
HOTLINE = "1-888-327-4236"
CONTACT_EMAIL = "contact@carrecalllookup.com"   # Cloudflare Email Routing으로 운영자 메일로 전달
PRIVACY_EFFECTIVE = "December 21, 2026"         # 내용을 바꿀 때만 고친다
LATEST_DAYS = 90
STATS_FROM = 2026   # 연도별 통계 페이지를 만드는 첫 해
STATS_MIN = 50      # 그 해 리콜이 이만큼 쌓여야 페이지를 만든다 (1월 초에 빈약한 순위 방지)
def _asset_version():
    """자산 내용의 짧은 해시. 바뀔 때만 주소가 바뀌어 캐시가 안전하다."""
    h = hashlib.sha256()
    for f in sorted(ASSETS.iterdir()):
        h.update(f.name.encode() + f.read_bytes())
    return h.hexdigest()[:8]


# 브랜드 공식 VIN 리콜 조회 페이지. 2026-12-22 실제로 열어 제목까지 확인한 것만 둔다.
# 확인 못 한 브랜드(봇 차단·404)는 넣지 않는다: VIN 결과에 NHTSA 링크만 나온다.
_GM = "https://experience.gm.com/recalls"
_TOYOTA = "https://www.toyota.com/recall/"
OFFICIAL_LOOKUP = {
    "chevrolet": _GM, "gmc": _GM, "buick": _GM, "cadillac": _GM,
    "toyota": _TOYOTA, "lexus": _TOYOTA, "scion": _TOYOTA,
    "honda": "https://mygarage.honda.com/s/recall-search?brand=honda",
    "acura": "https://mygarage.honda.com/s/recall-search?brand=acura",
    "nissan": "https://www.nissanusa.com/owners/recalls-vin.html",
    "infiniti": "https://www.infinitiusa.com/owners/recalls-vin.html",
    "subaru": "https://www.subaru.com/recalls",
    "mazda": "https://www.mazdausa.com/owners/recalls",
    "volkswagen": "https://www.vw.com/en/owners-and-services/about-my-vehicle/recalls.html",
    "mercedes-benz": "https://www.mbusa.com/en/recall",
}

POPULAR = ["ford", "chevrolet", "toyota", "honda", "nissan", "jeep", "hyundai", "kia", "subaru", "ram", "gmc", "tesla"]


# ── 데이터 묶기 ──────────────────────────────────────────────

def tree(items):
    """{make_slug: {"name", "raw", "models": {model_slug: {"name", "raw", "years": {year: [item]}}}}}"""
    # 같은 model_key(F-150/F150)를 한 모델로 묶는다. 표시 이름(=URL)은 건수와 무관하게 정한다:
    # 구분자(공백·하이픈)가 가장 많은 표기, 같으면 알파벳순 첫 번째. 건수로 고르면 새 리콜 하나에
    # URL이 바뀌어 색인된 페이지가 404가 된다.
    spellings = defaultdict(set)
    for it in items:
        for make, model, _ in it["vehicles"]:
            spellings[(make, T.model_key(model))].add(model)
    display = {k: min(s, key=lambda m: (-len(T.slug(m).split("-")), m)) for k, s in spellings.items()}

    out = {}
    for it in items:
        seen = set()
        for make, model, year in it["vehicles"]:
            raw = display[(make, T.model_key(model))]
            key = (make, raw, year)
            if key in seen:
                continue
            seen.add(key)
            m = out.setdefault(T.slug(make), {"name": T.make_name(make), "raw": make, "models": {}})
            md = m["models"].setdefault(T.slug(raw), {"name": T.model_name(raw), "raw": raw, "years": {}})
            md["years"].setdefault(year, []).append(it)
    for m in out.values():
        for md in m["models"].values():
            for lst in md["years"].values():
                lst.sort(key=lambda it: (it["report_date"], it["id"]), reverse=True)
    return out


def _newest(items):
    return sorted(items, key=lambda it: (it["report_date"], it["id"]), reverse=True)


def _uniq(lists):
    seen, out = set(), []
    for lst in lists:
        for it in lst:
            if it["id"] not in seen:
                seen.add(it["id"])
                out.append(it)
    return _newest(out)


def siblings(model, names, limit=6):
    """같은 제조사 안의 형제 모델: 한쪽 model_key가 다른 쪽의 접두어(짧은 쪽 3자 이상)이거나 family_key가 같다.
    F-150 ↔ F-150 Hybrid, C 300 ↔ C 300 4MATIC. F-150 ↔ F-550 SD 는 아니다."""
    k = T.model_key(model)
    fk = T.family_key(model)
    found = []
    for other in names:
        if other == model:
            continue
        o = T.model_key(other)
        if not o or o == k:
            continue
        short, long_ = sorted((k, o), key=len)
        if (len(short) >= 3 and long_.startswith(short)) or T.family_key(other) == fk:
            shared = len(short) if long_.startswith(short) else len(fk)
            found.append((-shared, other))
    return [o for _, o in sorted(found)][:limit]


# ── 문구 조각 ────────────────────────────────────────────────

def recall_url(it):
    return f"/recall/{it['id'].lower()}/"


def nhtsa_no(it):
    """편지에 찍히는 형태: 23V283000 → 23V-283"""
    i = it["id"]
    return f"{i[:3]}-{i[3:6]}"


def _plural(n, word):
    return f"{n:,} {word}" + ("" if n == 1 else "s")


def _fmt_date(d):
    try:
        return date.fromisoformat(d).strftime("%b %-d, %Y")
    except (TypeError, ValueError):
        return ""


def _tel(num):
    return f'<a href="tel:{re.sub(r"[^0-9]", "", num)}">{esc(num)}</a>'


def maker_of(it):
    """리콜을 낸 제조사 이름 (MFGNAME에 들어 있는 브랜드, 없으면 첫 차량 브랜드)."""
    makes = []
    for make, _, _ in it["vehicles"]:
        if make not in makes:
            makes.append(make)
    mfr = (it.get("mfr") or "").upper()
    for make in makes:
        if make in mfr or make.split("-")[0] in mfr:
            return T.make_name(make)
    return T.make_name(makes[0]) if makes else "the maker"


def tag_html(it):
    return "".join(f'<span class="tag t-{k}">{esc(label)}</span>' for k, label in T.tags(it))


def _years_text(ys):
    ys = sorted(set(ys))
    return f"{ys[0]}–{ys[-1]}" if len(ys) > 1 else str(ys[0])


def vehicle_line(it, limit=4):
    groups = defaultdict(list)
    for make, model, year in it["vehicles"]:
        groups[(make, model)].append(year)
    parts = [f"{_years_text(ys)} {T.make_name(make)} {T.model_name(model)}"
             for (make, model), ys in list(groups.items())[:limit]]
    more = len(groups) - limit
    return ", ".join(parts) + (f" and {more} more" if more > 0 else "")


def _fix_text(it):
    fix = T.fix_line(it)
    if T.is_free(it) and "free" not in fix.lower():
        fix += " Free."
    return fix


def row(it, show_vehicles=True, compact=False, years=None, vehicle_first=False):
    """리콜 한 건 = 작은 머리(부품·날짜) + 문제 문장 제목 + (태그) + 위험/수리 + 메타."""
    label = T.component(it["component"])[0]
    kicker = f"{esc(label)} · {esc(_fmt_date(it['report_date']))}"
    if vehicle_first:
        kicker = f"{esc(vehicle_line(it, 2))} · {esc(_fmt_date(it['report_date']))}"
    meta = []
    if it["units"]:
        meta.append(_plural(it["units"], "vehicle"))
    meta.append(f"NHTSA {esc(nhtsa_no(it))}")
    no = T.maker_number(it)
    if no and len(no) <= 14:
        meta.append(f"{esc(maker_of(it))} no. {esc(no)}")
    tags = tag_html(it)
    veh = ""
    if years:
        veh = f'<p class="veh">Model year{"s" if len(set(years)) > 1 else ""} {esc(_years_text(years))}</p>'
    elif show_vehicles and not vehicle_first:
        veh = f'<p class="veh">{esc(vehicle_line(it))}</p>'
    body = ""
    if not compact:
        risk = T.risk_line(it)
        body = ('<dl class="rf">' + (f"<div><dt>Risk</dt><dd>{esc(risk)}</dd></div>" if risk else "")
                + f"<div><dt>Fix</dt><dd>{esc(_fix_text(it))}</dd></div></dl>")
    meta.append(f'<a href="{recall_url(it)}">Details</a>')
    hot = any(k in ("dnd", "park") for k, _ in T.tags(it))
    return (f'<article class="recall{" urgent" if hot else ""}">'
            f'<p class="kicker">{kicker}</p>'
            f'<h3><a href="{recall_url(it)}">{esc(T.headline(it))}</a></h3>'
            f'{f"<p class=tags>{tags}</p>" if tags else ""}{veh}{body}'
            f'<p class="meta">{" · ".join(meta)}</p></article>')


def rows(items, **kw):
    return '<div class="recalls">' + "".join(row(it, **kw) for it in items) + "</div>"


def _severity_line(items):
    c = Counter(k for it in items for k, _ in T.tags(it))
    parts = []
    if c["dnd"]:
        parts.append(f'<span class="tag t-dnd">{c["dnd"]} do not drive</span>')
    if c["park"]:
        parts.append(f'<span class="tag t-park">{c["park"]} park outside</span>')
    if c["fire"]:
        parts.append(f'<span class="tag t-fire">{c["fire"]} fire risk</span>')
    if c["pending"]:
        parts.append(f'<span class="tag t-pending">{c["pending"]} fix not ready yet</span>')
    return f'<p class="sev">{"".join(parts)}</p>' if parts else ""


def _warn_lines(items):
    """운행 금지·옥외 주차는 제조사의 지시로, 문장으로 분명히."""
    out = ""
    for key, text in (("dnd", "says not to drive vehicles covered by {n} until they’re repaired"),
                      ("park", "says to park vehicles covered by {n} outside, away from buildings, until they’re repaired")):
        hit = [it for it in items if key in [k for k, _ in T.tags(it)]]
        if hit:
            n = "this recall" if len(hit) == 1 else f"these {len(hit)} recalls"
            out += f'<p class="warn"><strong>{esc(maker_of(hit[0]))} {text.format(n=n)}.</strong></p>'
    return out


def _free_line(items, make_name):
    if all(T.is_free(it) for it in items):
        return f"Repairs are free at {esc(make_name)} dealers."
    return f"Most repairs are free at {esc(make_name)} dealers. Check the details of each recall."


def vin_form(note="", folded=True, summary="Check your VIN"):
    form = _vin_inner(note)
    if not folded:
        return form
    return (f'<details class="vin-box"><summary>{esc(summary)}</summary>{form}</details>')


def _vin_inner(note=""):
    return (
        f'<form class="vin" action="{NHTSA_URL}" method="get" data-vin>'
        '<label for="vin">Enter your 17-character VIN</label>'
        '<div class="field"><input id="vin" name="vin" maxlength="17" autocomplete="off" spellcheck="false" '
        'autocapitalize="characters" inputmode="text" aria-describedby="vin-help vin-count" '
        'placeholder="17 letters and numbers">'
        '<button type="submit">Check</button></div>'
        '<p class="hint"><span id="vin-count">0/17</span> · <span id="vin-help">Your VIN is on the driver’s side of '
        'the dashboard (look through the windshield), on the driver’s door jamb, and on your registration.</span></p>'
        f'{note}<div class="vin-result" id="vin-result" role="status"></div></form>'
    )


def search_form(big=False):
    ph = "Try: Honda Accord 2018" if big else "Search make or model"
    return (
        f'<form class="search{" big" if big else ""}" action="/" role="search" data-search>'
        '<label for="q" class="vh">Search by make, model, year or recall number</label>'
        '<div class="field"><input id="q" name="q" type="search" role="combobox" aria-expanded="false" '
        'aria-controls="q-list" aria-autocomplete="list" autocomplete="off" spellcheck="false" '
        f'placeholder="{ph}"><button type="submit">Search</button></div>'
        '<ul id="q-list" role="listbox" aria-label="Suggestions" hidden></ul>'
        '<p class="vh" id="q-status" role="status"></p></form>'
    )


FOOTER = (
    '<footer class="site"><div class="wrap">'
    f'<p><strong>{SITE_NAME}</strong> is an independent site, not affiliated with NHTSA or any automaker. '
    "Recall details come from NHTSA’s public recall database and are checked for updates every day. "
    f'Always confirm with your VIN at <a href="{NHTSA_URL}" rel="nofollow">nhtsa.gov/recalls</a>.</p>'
    f'<p>NHTSA Vehicle Safety Hotline: {_tel(HOTLINE)} · <a href="/latest/">Latest recalls</a> · '
    '<a href="/recalls/">Recalls by month</a> · <!--STATS-->'
    '<a href="/do-not-drive/">Do not drive list</a> · <a href="/about/">About this site</a> · '
    '<a href="/privacy/">Privacy</a> · <a href="/contact/">Contact</a></p>'
    "<!--UPDATED--></div></footer>"
)


class Layout:
    def __init__(self, base_url, sample, updated):
        self.base = base_url.rstrip("/")
        self.sample = sample
        self.updated = updated
        self.ver = _asset_version()
        self.stats = None  # 가장 새 통계 페이지의 연도

    def stats_link(self):
        return f'<a href="/{_stats_rel(self.stats)}">Most recalled cars of {self.stats}</a>' if self.stats else ""

    def page(self, rel, title, desc, body, crumbs=(), header_search=True, aside="", top=""):
        """crumbs: [(이름, rel)] — 홈 다음부터."""
        canon = f"{self.base}/{rel}"
        desc = T._clip(" ".join(str(desc).split()), 160)  # 검색 결과에 잘리지 않는 길이, 단어 중간에서 자르지 않음
        og = (f'<meta property="og:type" content="website"><meta property="og:site_name" content="{SITE_NAME}">'
              f'<meta property="og:title" content="{esc(title.rsplit(" | ", 1)[0])}">'
              f'<meta property="og:description" content="{esc(desc)}"><meta property="og:url" content="{esc(canon)}">'
              f'<meta property="og:image" content="{esc(self.base)}/assets/og.png">'  # 원본은 tools/og_image_recalls.html
              '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">'
              f'<meta property="og:image:alt" content="{SITE_NAME}">'
              '<meta name="twitter:card" content="summary_large_image">')
        trail = [("Home", "")] + list(crumbs)
        nav = " <span aria-hidden=true>›</span> ".join(
            f'<a href="/{r}">{esc(n)}</a>' if i < len(trail) - 1 else f'<span aria-current="page">{esc(n)}</span>'
            for i, (n, r) in enumerate(trail)
        ) if crumbs else ""
        ld = json.dumps({
            "@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": f"{self.base}/{r}"}
                                for i, (n, r) in enumerate(trail)],
        }, ensure_ascii=False).replace("</", "<\\/")
        robots = '<meta name="robots" content="noindex">' if self.sample else ""
        banner = '<div class="banner">Sample data: test build, not real recall information.</div>' if self.sample else ""
        search = search_form() if header_search else ""
        footer = FOOTER.replace("<!--UPDATED-->", f'<p class="updated">Data last checked {esc(self.updated)}.</p>')
        footer = footer.replace("<!--STATS-->", self.stats_link() + " · " if self.stats else "")
        return (
            '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{esc(title)}</title><meta name=\"description\" content=\"{esc(desc)}\">"
            f'<link rel="canonical" href="{esc(canon)}">{og}{robots}{ICON_LINKS}'
            f'<link rel="stylesheet" href="/assets/style.css?v={self.ver}">'
            f'<script type="application/ld+json">{ld}</script>'
            f'<script src="/assets/find.js?v={self.ver}" defer></script></head><body>'
            f'<a class="skip" href="#main">Skip to content</a>{banner}'
            f'<header class="site"><div class="wrap"><a class="logo" href="/">{SITE_NAME}</a>{search}'
            '<a class="about" href="/about/">About</a></div></header>'
            f'{top}<main id="main" class="wrap">{"<nav class=crumbs aria-label=Breadcrumb>" + nav + "</nav>" if nav else ""}'
            + (f'<div class="layout"><div class="col-main">{body}</div><aside class="col-side">{aside}</aside></div>'
               if aside else body)
            + f"</main>{footer}</body></html>"
        )


# ── 페이지별 ─────────────────────────────────────────────────

def _year_chips(ms, mds, years, current=None):
    links = []
    for y in sorted(years):
        cur = ' aria-current="page"' if y == current else ""
        n = len(years[y])
        links.append(f'<a href="/{ms}/{mds}/{y}/"{cur}>{y}<span><span class="vh">: </span>{n}'
                     f'<span class="vh"> recall{"" if n == 1 else "s"}</span></span></a>')
    allcur = ' aria-current="page"' if current is None else ""
    links.append(f'<a class="all" href="/{ms}/{mds}/"{allcur}>All years</a>')
    return f'<nav class="years" aria-label="Model years">{"".join(links)}</nav>'


def _act_now(items):
    """급한 리콜: 운행 금지가 항상 맨 위, 그다음 해당 대수가 많은 순(같으면 받은 순서 = 최신 먼저)."""
    return sorted((it for it in items if T.urgent(it)), key=lambda it: (not it.get("do_not_drive"), -(it["units"] or 0)))


def _grouped(items, compact=False, other_limit=None, **kw):
    act = _act_now(items)
    other = [it for it in items if not T.urgent(it)]
    out = ""
    if act:
        out += f'<h2>Act now <span class="count">{len(act)}</span></h2>{rows(act, compact=compact, **kw)}'
    if other:
        shown = other[:other_limit] if other_limit else other
        head = f'Other recalls <span class="count">{len(other)}</span>' if act else "Recalls"
        cls = "" if act else ' class="vh"'
        out += f"<h2{cls}>{head}</h2>{rows(shown, compact=compact, **kw)}"
        if len(shown) < len(other):
            out += (f'<p class="more">Showing the newest {len(shown)} of {len(other)}. '
                    "Pick a model year above to see every recall for that year.</p>")
    return out


def _help_box(items, make_name):
    phones = []
    for it in items:
        for who, num in T.contacts(it):
            if (who, num) not in phones:
                phones.append((who, num))
    mine = [p for p in phones if p[0].lower() == make_name.lower()] or phones[:1]
    line = (f"{esc(mine[0][0])} customer service: {_tel(mine[0][1])}" if mine
            else f"Any {esc(make_name)} dealer service desk can look up your car")
    return ('<section class="side-box help"><h2>Questions about a repair?</h2>'
            f"<p>{line}. Have the recall number ready. It’s listed under each recall.</p>"
            f"<p>NHTSA Vehicle Safety Hotline: {_tel(HOTLINE)}</p></section>")


def _also(make, model, year=None):
    ms = T.slug(make["raw"])
    by_raw = {md["raw"]: (mds, md) for mds, md in make["models"].items()}
    sib = siblings(model["raw"], list(by_raw))
    if not sib:
        return ""
    links = []
    for raw in sib:
        mds, md = by_raw[raw]
        if year is not None and year in md["years"]:
            links.append(f'<li><a href="/{ms}/{mds}/{year}/">{year} {esc(make["name"])} {esc(md["name"])}</a></li>')
        else:
            links.append(f'<li><a href="/{ms}/{mds}/">{esc(make["name"])} {esc(md["name"])}</a></li>')
    return ('<section class="side-box also"><h2>Similar models</h2>'
            "<p>Recalls are sometimes filed under a related model name. Check these too:</p>"
            f'<ul>{"".join(links)}</ul></section>')


def _year_page(L, make, model, year, years, lst):
    ms, mds = T.slug(make["raw"]), T.slug(model["raw"])
    rel = f"{ms}/{mds}/{year}/"
    name = f"{year} {make['name']} {model['name']}"
    n = len(lst)
    answer = (
        '<section class="answer" aria-label="Summary">'
        f'<p class="big"><strong>{_plural(n, "recall")}</strong> for the {esc(name)}.</p>'
        f"{_severity_line(lst)}{_warn_lines(lst)}"
        f"<p>{_free_line(lst, make['name'])} Not every {esc(name)} is included. Your VIN shows which recalls "
        "apply to your car.</p>"
        f"{vin_form(summary='Is my car included? Check your VIN')}</section>"
    )
    extra = ""
    if n == 1:
        extra += _todo_box(lst[0], make["name"])
    if n <= 2:
        extra += _nearby(ms, mds, model["name"], year, years, lst)
    body = (f"<h1>{esc(name)} recalls</h1>{answer}{_year_chips(ms, mds, years, year)}"
            f"{_grouped(lst, show_vehicles=False)}{extra}")
    aside = _help_box(lst, make['name']) + _also(make, model, year)
    if n == 1:
        title = f"{name} recall: {T._clip(T.headline(lst[0]), 70).rstrip('.')} | {SITE_NAME}"
    else:
        title = f"{name} Recalls ({n}) | {SITE_NAME}"
    heads = "; ".join(T.headline(it).rstrip(".") for it in lst[:2])
    desc = f"{_plural(n, 'recall')} for the {name}: {heads}. What to do and how to check your VIN."
    crumbs = [(make["name"], f"{ms}/"), (model["name"], f"{ms}/{mds}/"), (str(year), rel)]
    return rel, L.page(rel, title, desc[:300], body, crumbs, aside=aside)


# VIN 10번째 글자 = 모델 연식 (I, O, Q, U, Z, 0은 쓰지 않음)
VIN_YEAR = dict(zip(range(2010, 2031), "ABCDEFGHJKLMNPRSTVWXY"))


def _todo_box(it, dealer=None):
    steps = "".join(f"<li>{s}</li>" for s in _steps(it, dealer))
    return f'<section class="answer todo"><h2>What to do now</h2><ol>{steps}</ol></section>'


def _nearby(ms, mds, model_name, year, years, lst, limit=4):
    """앞뒤 2년 안의 다른 연식 리콜. 연식을 헷갈린 사람과, 같은 차의 다른 문제를 찾는 사람용."""
    have = {it["id"] for it in lst}
    picked, seen = [], set()
    for d in (1, -1, 2, -2):
        for it in years.get(year + d, []):
            if it["id"] not in have and it["id"] not in seen:
                seen.add(it["id"])
                picked.append(it)
    if not picked:
        return ""
    picked = sorted(picked, key=lambda it: it["report_date"], reverse=True)[:limit]
    yrs_of = {it["id"]: sorted(y for y, l in years.items() if any(x["id"] == it["id"] for x in l)) for it in picked}
    letter = VIN_YEAR.get(year)
    tip = (f" The 10th character of your VIN shows the model year: for a {year} model it’s “{letter}”."
           if letter else " The 10th character of your VIN shows the model year.")
    return ('<section class="nearby"><h2>Recalls on nearby model years</h2>'
            f'<p class="note">Not sure of your model year? It’s on your registration.{tip}</p>'
            '<div class="recalls">' + "".join(row(it, compact=True, years=yrs_of[it["id"]]) for it in picked)
            + f'</div><p class="more"><a href="/{ms}/{mds}/">All {esc(model_name)} recalls</a></p></section>')


def _model_page(L, make, model):
    ms, mds = T.slug(make["raw"]), T.slug(model["raw"])
    rel = f"{ms}/{mds}/"
    name = f"{make['name']} {model['name']}"
    years = model["years"]
    all_items = _uniq(years.values())
    yrs_of = defaultdict(list)
    for y, lst in years.items():
        for it in lst:
            yrs_of[it["id"]].append(y)
    ys = sorted(years)
    answer = (
        '<section class="answer" aria-label="Summary">'
        f'<p class="big"><strong>{_plural(len(all_items), "recall")}</strong> for the {esc(name)}, '
        f"model years {_years_text(ys)}.</p>{_severity_line(all_items)}"
        "<p>Pick your model year to see what applies to your car.</p></section>"
    )
    act = _act_now(all_items)
    other = [it for it in all_items if not T.urgent(it)]

    def compact(lst):
        return '<div class="recalls">' + "".join(
            row(it, compact=True, years=yrs_of[it["id"]]) for it in lst) + "</div>"
    groups = ""
    if act:
        groups += f'<h2>Act now <span class="count">{len(act)}</span></h2>{compact(act)}'
    if other:
        shown = other[:15]
        head = f'Other recalls <span class="count">{len(other)}</span>' if act else f'Recalls <span class="count">{len(other)}</span>'
        groups += f"<h2>{head}</h2>{compact(shown)}"
        if len(shown) < len(other):
            groups += (f'<p class="more">Showing the newest {len(shown)} of {len(other)}. '
                       "Pick a model year above to see every recall for that year.</p>")
    body = f"<h1>{esc(name)} recalls</h1>{answer}{_year_chips(ms, mds, years)}{groups}"
    aside = _help_box(all_items, make['name']) + _also(make, model)
    desc = (f"All {name} recalls by model year ({ys[0]}–{ys[-1]}): {_plural(len(all_items), 'recall')}. "
            "Pick your year to see the problem, the risk and the fix.")
    return rel, L.page(rel, f"{name} Recalls by Year | {SITE_NAME}", desc, body,
                       [(make["name"], f"{ms}/"), (model["name"], rel)], aside=aside)


def _make_page(L, make):
    ms = T.slug(make["raw"])
    rel = f"{ms}/"
    models = make["models"]
    all_items = _uniq(lst for md in models.values() for lst in md["years"].values())
    cells = []
    for mds, md in sorted(models.items(), key=lambda kv: kv[1]["name"].lower()):
        its = _uniq(md["years"].values())
        cells.append(f'<li><a href="/{ms}/{mds}/"><b>{esc(md["name"])}</b>'
                     f'<span>{_plural(len(its), "recall")} · {_years_text(md["years"])}</span></a></li>')
    body = (f"<h1>{esc(make['name'])} recalls</h1>"
            '<section class="answer" aria-label="Summary">'
            f'<p class="big"><strong>{_plural(len(all_items), "recall")}</strong> on '
            f'{_plural(len(models), "model")}, model years 2015 and newer.</p>{_severity_line(all_items)}'
            "<p>Choose your model below.</p></section>"
            f'<h2>Models</h2><ul class="models">{"".join(cells)}</ul>'
            f"<h2>Latest {esc(make['name'])} recalls</h2>{rows(all_items[:6], compact=True)}")
    desc = (f"{make['name']} recalls by model: {_plural(len(all_items), 'recall')} on {_plural(len(models), 'model')} "
            "since the 2015 model year. Find your model and year.")
    return rel, L.page(rel, f"{make['name']} Recalls by Model | {SITE_NAME}", desc, body, [(make["name"], rel)])


def _steps(it, dealer=None):
    """리콜 하나에 대해 차 주인이 바로 할 일 (리콜 페이지·리콜 1건뿐인 연식 페이지).
    dealer: 연식 페이지의 브랜드 (예: Acura 리콜을 낸 회사는 Honda지만 갈 곳은 Acura 대리점)."""
    maker = maker_of(it)
    dealer = dealer or maker
    a_dealer = f"{'an' if dealer[:1].upper() in 'AEIOU' else 'a'} {esc(dealer)} dealer"
    no = T.maker_number(it)
    steps = []
    keys = [k for k, _ in T.tags(it)]
    if "dnd" in keys:
        steps.append(f"<strong>{esc(maker)} says not to drive these vehicles until they’re repaired.</strong> "
                     "Ask the dealer about towing or a loaner car.")
    if "park" in keys:
        steps.append(f"<strong>{esc(maker)} says to park outside, away from buildings, until the repair is done.</strong>")
    if "pending" in keys:
        steps.append(f"When this recall was filed on {esc(_fmt_date(it['report_date']))}, {esc(maker)} said the fix "
                     "was still being developed. Your VIN check shows the current status.")
    steps.append(f'Check your VIN at <a href="{NHTSA_URL}" rel="nofollow">nhtsa.gov/recalls</a> to see if your car '
                 "is included and whether it was already fixed.")
    ref = f"{esc(maker)} recall number {esc(no)}" if no else f"NHTSA recall number {esc(nhtsa_no(it))}"
    phones = T.contacts(it)
    if phones:
        who, num = phones[0]
        steps.append(f"Call {a_dealer}, or {esc(who)} customer service at {_tel(num)}, and give them "
                     f"{ref}.")
    else:
        steps.append(f"Call {a_dealer} and give them {ref}.")
    steps.append("The repair is free." if T.is_free(it)
                 else f"Ask {esc(maker)} whether the repair is free for your car.")
    steps.append("Bought it used? Recalls stay with the car, so you can still get the repair.")
    return steps


def _recall_crumbs(it, model_slug, tr):
    """브랜드 › 모델 › 연식 › 리콜. 여러 차종이면 제목과 같은 첫 차종의 가장 새 연식을 쓴다."""
    make, model, _ = it["vehicles"][0]
    year = max(y for mk, md, y in it["vehicles"] if (mk, md) == (make, model))
    ms, mds = T.slug(make), model_slug[(make, model)]
    m = tr[ms]
    return [(m["name"], f"{ms}/"), (m["models"][mds]["name"], f"{ms}/{mds}/"), (str(year), f"{ms}/{mds}/{year}/"),
            (f"Recall {nhtsa_no(it)}", recall_url(it).lstrip("/"))]


def _recall_page(L, it, model_slug, tr):
    rel = recall_url(it).lstrip("/")
    label = T.component(it["component"])[0]
    maker = maker_of(it)
    no = T.maker_number(it)
    head = T.headline(it)
    groups = defaultdict(set)
    for make, model, year in it["vehicles"]:
        groups[(make, model)].add(year)
    veh = "".join(
        f'<li><b>{esc(T.make_name(make))} {esc(T.model_name(model))}</b> '
        + " ".join(f'<a href="/{T.slug(make)}/{model_slug[(make, model)]}/{y}/">{y}</a>' for y in sorted(ys))
        + "</li>"
        for (make, model), ys in sorted(groups.items()))

    steps = _steps(it)

    status = [f'<span class="tag t-{k}">{esc(lbl)}</span>' for k, lbl in T.tags(it)]
    status.append('<span class="tag t-free">Free repair</span>' if T.is_free(it)
                  else '<span class="tag t-pending">Ask about cost</span>')
    replaced = T.replaced_by(it)
    if replaced and replaced in _BUILT:
        target = f'<a href="/recall/{replaced.lower()}/">recall {replaced[:3]}-{replaced[3:6]}</a>'
    elif replaced:  # 이 사이트 범위 밖의 리콜(상용차·2015년 이전 등): NHTSA로
        target = (f'recall {replaced[:3]}-{replaced[3:6]} (<a href="{NHTSA_URL}" rel="nofollow">look it up at '
                  'nhtsa.gov</a>)')
    repl = (f'<p class="note">This recall was replaced by {target}. Follow the newer recall for the repair.</p>'
            if replaced else "")

    official = "".join(f"<h3>{k}</h3><p>{esc(v)}</p>" for k, v in
                       [("Problem", it["defect"]), ("Risk", it["consequence"]), ("Fix", it["remedy"]),
                        ("Notes", it["notes"])] if v)
    started = {"MFR": "The manufacturer", "ODI": "NHTSA investigation"}.get(it.get("initiator", ""), "")
    facts = [("NHTSA campaign", f"{nhtsa_no(it)} ({it['id']})"), (f"{maker} recall number", no),
             ("Manufacturer", it["mfr"]), ("Part", f"{label} ({it['component'].title()})"),
             ("Reported to NHTSA", _fmt_date(it["report_date"])), ("Owner letters", _fmt_date(it["owner_date"])),
             ("Vehicles affected", f"{it['units']:,}" if it["units"] else ""), ("Started by", started)]
    dl = "".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in facts if v)
    vline = vehicle_line(it, 3)
    body = (f"<h1>{esc(head)}</h1>"
            f'<p class="sub">{esc(vline)} · {esc(label)} recall</p>'
            f'<p class="tags">{"".join(status)}</p>{repl}'
            '<section class="answer todo"><h2>What to do now</h2>'
            f'<ol>{"".join(f"<li>{s}</li>" for s in steps)}</ol></section>'
            "<h2>Official recall notice</h2>"
            '<p class="note">The summary above is shortened. This is the full text NHTSA published.</p>'
            f'<div class="official">{official}</div>')
    aside = (f'<section class="side-box"><h2>Vehicles covered</h2><ul class="veh-list">{veh}</ul></section>'
             f'<section class="side-box"><h2>Recall facts</h2><dl class="facts">{dl}</dl></section>')
    title = f"{vehicle_line(it, 1)} recall: {label.lower()} ({nhtsa_no(it)}) | {SITE_NAME}"
    desc = f"{head} Affects {vline}. NHTSA {nhtsa_no(it)}. What to do and who to call."
    return rel, L.page(rel, title, desc, body, _recall_crumbs(it, model_slug, tr), aside=aside)


def _list_page(L, rel, h1, lead, items, desc):
    body = (f"<h1>{esc(h1)}</h1>"
            f'<section class="answer" aria-label="Summary"><p class="big"><strong>{_plural(len(items), "recall")}</strong>. '
            f"{esc(lead)}</p></section>"
            f'<h2 class="vh">Recalls</h2>{rows(items)}')
    return rel, L.page(rel, f"{h1} | {SITE_NAME}", desc, body, [(h1, rel)])


MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def _month_name(ym):
    return f"{MONTHS[int(ym[5:7]) - 1]} {ym[:4]}"


def _month_rel(ym):
    return f"recalls/{ym[:4]}/{ym[5:7]}/"


def _by_month(items):
    """{"2026-12": [item, 최신 먼저]} — NHTSA 접수일 기준."""
    out = defaultdict(list)
    for it in _newest(it for it in items if it["report_date"]):
        out[it["report_date"][:7]].append(it)
    return dict(sorted(out.items()))


def _month_page(L, ym, lst, prev, nxt, current):
    rel, name = _month_rel(ym), _month_name(ym)
    groups = defaultdict(list)
    for it in lst:
        groups[maker_of(it)].append(it)
    order = sorted(groups, key=lambda k: (-len(groups[k]), k))
    so_far = " so far" if current else ""
    answer = ('<section class="answer" aria-label="Summary">'
              f'<p class="big"><strong>{_plural(len(lst), "recall")}</strong> reported to NHTSA in {esc(name)}{so_far}, '
              f"from {_plural(len(order), 'automaker')}.</p>{_severity_line(lst)}"
              + ("<p>This month is still in progress. New recalls are added every day.</p>" if current else "")
              + "</section>")
    nav = ['<nav class="month-nav" aria-label="Months">']
    nav.append(f'<a href="/{_month_rel(prev)}" rel="prev">‹ {esc(_month_name(prev))}</a>' if prev else "<span></span>")
    nav.append('<a href="/recalls/">All months</a>')
    nav.append(f'<a href="/{_month_rel(nxt)}" rel="next">{esc(_month_name(nxt))} ›</a>' if nxt else "<span></span>")
    nav = "".join(nav) + "</nav>"
    sections = "".join(f"<h2>{esc(k)} ({len(groups[k])})</h2>{rows(groups[k])}" for k in order)
    body = f"<h1>Car Recalls Filed in {esc(name)}</h1>{answer}{nav}{sections}{nav}"
    title = f"Car Recalls Filed in {name} ({len(lst)}) | {SITE_NAME}"
    desc = (f"{_plural(len(lst), 'US car recall')} reported to NHTSA in {name}{so_far}: "
            + ", ".join(order[:6]) + (", and more" if len(order) > 6 else "") + ". What’s wrong and how it gets fixed.")
    crumbs = [("Recalls by month", "recalls/"), (name, rel)]
    return rel, L.page(rel, title, desc[:300], body, crumbs)


def _month_index(L, months):
    years = defaultdict(list)
    for ym, lst in months.items():
        years[ym[:4]].append((ym, len(lst)))
    parts = []
    for y in sorted(years, reverse=True):
        lis = "".join(f'<li><a href="/{_month_rel(ym)}">{MONTHS[int(ym[5:7]) - 1]}</a> <span>{n}</span></li>'
                      for ym, n in sorted(years[y], reverse=True))
        parts.append(f'<h2>{y}</h2><ul class="months">{lis}</ul>')
    total = sum(len(v) for v in months.values())
    body = ("<h1>Car Recalls by Month</h1>"
            f'<section class="answer" aria-label="Summary"><p class="big"><strong>{_plural(total, "recall")}</strong> '
            "for model year 2015 and newer cars, grouped by the month the automaker reported them to NHTSA.</p>"
            '<p>Looking for the newest? See <a href="/new/">this week’s new recalls</a>.</p></section>'
            + (f'<p class="more">{L.stats_link()}</p>' if L.stats else "") + "".join(parts))
    desc = "US car recalls by month: every recall for model year 2015 and newer cars, grouped by the month it was filed."
    return "recalls/", L.page("recalls/", f"Car Recalls by Month | {SITE_NAME}", desc, body,
                              [("Recalls by month", "recalls/")])


def _new_page(L, items, newest):
    end = date.fromisoformat(newest)
    for days in (7, 14):
        start = (end - timedelta(days=days - 1)).isoformat()
        lst = _newest(it for it in items if it["report_date"] and it["report_date"] >= start)
        if len(lst) >= 5:
            break
    span_txt = f"{_fmt_date(start)} to {_fmt_date(newest)}"
    when = "This Week" if days == 7 else "in the Last Two Weeks"
    ym = newest[:7]
    body = (f"<h1>New Car Recalls {when}</h1>"
            f'<section class="answer" aria-label="Summary"><p class="big"><strong>{_plural(len(lst), "recall")}</strong> '
            f"reported to NHTSA from {esc(span_txt)}, newest first.</p>{_severity_line(lst)}{_warn_lines(lst)}"
            "<p>Automakers file recalls with NHTSA, and they appear here once NHTSA publishes them, usually within a "
            "few days. This page is updated every day.</p></section>"
            f'<h2 class="vh">Recalls</h2>{rows(lst)}'
            f'<p class="more"><a href="/{_month_rel(ym)}">All {esc(_month_name(ym))} recalls</a> · '
            '<a href="/latest/">Last 90 days</a> · <a href="/recalls/">Recalls by month</a></p>')
    heads = "; ".join(T.headline(it).rstrip(".") for it in lst[:2])
    desc = f"New car recalls {when.lower()} ({span_txt}): {heads}."
    return "new/", L.page("new/", f"New Car Recalls {when} ({len(lst)}) | {SITE_NAME}", desc, body,
                          [("New this week", "new/")])


def _stats_rel(year):
    return f"most-recalled-cars/{year}/"


def _stats_years(items):
    n = Counter(int(it["report_date"][:4]) for it in items if it["report_date"])
    return sorted(y for y, k in n.items() if y >= STATS_FROM and k >= STATS_MIN)


def _ranks(rows):
    """[(건수, …)] 큰 순 → 순위. 건수가 같으면 같은 순위(1, 2, 2, 4)."""
    out = []
    for i, r in enumerate(rows):
        out.append(out[-1] if i and rows[i - 1][0] == r[0] else i + 1)
    return out


def _million(n):
    return f"{n / 1e6:.1f} million" if n >= 1e6 else f"{n:,}"


def _stats_table(caption, heads, trs):
    th = "".join(f'<th scope="col"{" class=num" if num else ""}>{h}</th>' for h, num in heads)
    return (f'<div class="tbl"><table class="stats"><caption class="vh">{esc(caption)}</caption>'
            f"<thead><tr>{th}</tr></thead><tbody>{''.join(trs)}</tbody></table></div>")


def _stats_page(L, tr, items, year, newest):
    """한 해 리콜 순위. NHTSA 접수일 기준, 이 사이트가 다루는 차(2015년식 이후)만."""
    rel = _stats_rel(year)
    lst = [it for it in items if it["report_date"][:4] == str(year)]
    ids = {it["id"] for it in lst}
    current = newest[:4] == str(year)
    so_far = " So Far" if current else ""
    units = sum(it["units"] or 0 for it in lst)

    makes, models = [], []
    for ms, m in tr.items():
        per = []
        for mds, md in m["models"].items():
            own = [it for it in _uniq(md["years"].values()) if it["id"] in ids]
            if own:
                per.append((len(own), f"{ms}/{mds}/", md["name"], own))
                part = Counter(T.component(it["component"])[0] for it in own).most_common(1)[0]
                models.append((len(own), f"{ms}/{mds}/", f"{m['name']} {md['name']}", part))
        if per:
            own = _uniq(p[3] for p in per)
            makes.append((len(own), f"{ms}/", m["name"], max(per, key=lambda p: (p[0], p[2]))))
    models.sort(key=lambda r: (-r[0], r[2]))
    makes.sort(key=lambda r: (-r[0], r[2]))
    top, brand = models[0], makes[0]
    tied = [r[2] for r in models if r[0] == top[0]]
    lead_txt = (f"The <strong>{esc(top[2])}</strong> has the most recalls of any model" if len(tied) == 1
                else f"<strong>{esc(' and '.join(tied[:3]))}</strong> are tied for the most recalls")

    # 작년 같은 기간과 비교 (올해가 끝났으면 1년 전체)
    cut = newest[5:] if current else "12-31"
    prev = [it for it in items if it["report_date"][:4] == str(year - 1) and it["report_date"][5:] <= cut]
    compare = ""
    if len(prev) >= STATS_MIN:
        when = f"the same period of {year - 1}" if current else str(year - 1)
        compare = (f"<p>For comparison, {when} had {_plural(len(prev), 'recall')} covering "
                   f"{_million(sum(it['units'] or 0 for it in prev))} vehicles.</p>")
    span = f"Jan 1 to {_fmt_date(newest)}" if current else f"all of {year}"
    answer = ('<section class="answer" aria-label="Summary">'
              f'<p class="big">{lead_txt} in {year}{" so far" if current else ""}: {top[0]}.</p>'
              f"<p>{esc(brand[2])} leads all brands with {brand[0]}. In total, automakers filed {len(lst)} recalls "
              f"covering {_million(units)} vehicles ({esc(span)}).</p>{compare}</section>")

    shown = models[:15]
    t_models = _stats_table(f"Models with the most recalls in {year}",
                            [("Rank", 1), ("Model", 0), ("Recalls", 1), ("Main problem area", 0)],
                            [f'<tr><td class="num">{k}</td><th scope="row"><a href="/{r}">{esc(name)}</a></th>'
                             f'<td class="num">{n}</td><td>{esc(p).replace("/", "/<wbr>")} ({pn} of {n})</td></tr>'
                             for k, (n, r, name, (p, pn)) in zip(_ranks(shown), shown)])
    shown = makes[:15]
    t_makes = _stats_table(f"Brands with the most recalls in {year}",
                           [("Rank", 1), ("Brand", 0), ("Recalls", 1), ("Most recalled model", 0)],
                           [f'<tr><td class="num">{k}</td><th scope="row"><a href="/{r}">{esc(name)}</a></th>'
                            f'<td class="num">{n}</td><td><a href="/{p[1]}">{esc(p[2])}</a> ({p[0]})</td></tr>'
                            for k, (n, r, name, p) in zip(_ranks(shown), shown)])
    big = sorted(lst, key=lambda it: (-(it["units"] or 0), it["id"]))[:10]
    t_big = _stats_table(f"Largest recalls of {year}",
                         [("Vehicles", 1), ("Recall", 0)],
                         [f'<tr><td class="num">{it["units"] or 0:,}</td><th scope="row">'
                          f'<a href="{recall_url(it)}">{esc(T.headline(it))}</a>'
                          f'<span class="note">{esc(vehicle_line(it, 1))}</span></th></tr>' for it in big])
    parts = Counter(T.component(it["component"])[0] for it in lst).most_common(8)
    t_parts = _stats_table(f"Problem areas in {year} recalls",
                           [("Problem area", 0), ("Recalls", 1), ("Share", 1)],
                           [f'<tr><th scope="row">{esc(p)}</th><td class="num">{n}</td>'
                            f'<td class="num">{n * 100 / len(lst):.0f}%</td></tr>' for p, n in parts])
    soft = sum(1 for it in lst if T.software_only(it))
    dnd, park = sum(1 for it in lst if it["do_not_drive"]), sum(1 for it in lst if it["park_outside"])
    body = (f"<h1>Most Recalled Cars of {year}{so_far}</h1>{answer}"
            f"<h2>Models with the most recalls</h2>{t_models}"
            f"<h2>Brands with the most recalls</h2>{t_makes}"
            f"<h2>The largest recalls</h2>{t_big}"
            f"<h2>What goes wrong</h2>{t_parts}"
            f'<p>{soft} of the {len(lst)} recalls list only a software update as the fix. '
            f'{dnd} came with a <a href="/do-not-drive/">do-not-drive</a> warning and {park} with advice to '
            f'<a href="/park-outside/">park outside</a>.</p>'
            "<h2>How to read these numbers</h2><ul>"
            "<li>More recalls doesn’t mean a less reliable car. Popular models, and brands that file many small "
            "recalls, rank higher. We don’t adjust for sales.</li>"
            "<li>A recall that covers several models counts once for each model and once for each brand, "
            "so the tables add up to more than the total.</li>"
            "<li>One vehicle can be in more than one recall. The vehicle totals count it each time.</li>"
            "<li>We count recalls by the date NHTSA received them, for cars, SUVs, pickups and motorcycles from the "
            f'{len(tr)} brands we cover, model year 2015 and newer. <a href="/about/">More about the data</a>.</li></ul>'
            '<p class="note">Writers and researchers: you’re welcome to use these figures. Please link to this page as '
            f"the source. Data: NHTSA recall database{', updated daily' if current else ''}.</p>")
    title = f"Most Recalled Cars of {year}{so_far}: Models & Brands Ranked | {SITE_NAME}"
    desc = (f"{top[2]} tops the list with {top[0]} recalls in {year}{' so far' if current else ''}. See the most "
            f"recalled models and brands, and the largest of {len(lst)} recalls.")
    return rel, L.page(rel, title, desc, body, [(f"Most recalled cars of {year}", rel)])


FAQ = [
    ("Are recall repairs free?",
     "Almost always. Federal law requires the automaker to fix safety defects at no cost for vehicles up to "
     "15 years old. Tires need to be brought in within 60 days of the recall notice."),
    ("Does a recall listed here mean my car has the problem?",
     "Not always. Many recalls cover only cars built in certain date ranges. Your VIN is the sure way to check."),
    ("I already paid for this repair. Can I get the money back?",
     "Ask the automaker. Many recalls include a reimbursement plan for owners who paid for the same repair earlier."),
    ("Is this an official government site?",
     "No. We’re an independent site. The recall details come from NHTSA’s public database, checked daily."),
]


PICKER = (
    '<form class="picker" action="/" data-picker>'
    '<div class="sel"><label for="mk">Make</label><select id="mk" disabled><option value="">Loading…</option></select></div>'
    '<div class="sel"><label for="md">Model</label><select id="md" disabled><option value="">Choose a make first</option></select></div>'
    '<div class="sel"><label for="yr">Year</label><select id="yr" disabled><option value="">Any year</option></select></div>'
    '<button type="submit">Show recalls</button></form>'
)


def _home(L, tr, items):
    counts = {ms: len(_uniq(lst for md in m["models"].values() for lst in md["years"].values()))
              for ms, m in tr.items()}
    tiles = "".join(f'<li><a href="/{ms}/"><b>{esc(tr[ms]["name"])}</b> <span>{counts[ms]:,} recalls</span></a></li>'
                    for ms in POPULAR if ms in tr)
    brands = "".join(f'<li><a href="/{ms}/">{esc(m["name"])}</a></li>'
                     for ms, m in sorted(tr.items(), key=lambda kv: kv[1]["name"].lower()))
    dnd = sum(1 for it in items if it["do_not_drive"])
    park = sum(1 for it in items if it["park_outside"])
    faq = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in FAQ)
    hero = (
        '<section class="hero"><div class="wrap">'
        '<h1>Look up recalls for your car</h1>'
        f'<p class="lead">Free safety recall check for {len(tr)} brands, model years 2015 and newer. '
        "Updated every day from NHTSA data.</p>"
        f'<div class="finder">{PICKER}{vin_form(summary="Have your VIN? Check it here")}</div>'
        "</div></section>"
    )
    body = (
        '<ul class="trust"><li><b>Daily</b> updates from NHTSA</li><li><b>Plain-English</b> summaries</li>'
        "<li><b>Free</b> and independent</li></ul>"
        f'<h2>Popular brands</h2><ul class="brand-tiles">{tiles}</ul>'
        f'<details class="all-brands"><summary>All {len(tr)} brands</summary><ul class="brands">{brands}</ul></details>'
        '<h2>Urgent recalls</h2>'
        f'<div class="urgent-links"><a class="u-dnd" href="/do-not-drive/"><b>{dnd}</b><span>do-not-drive recalls</span></a>'
        f'<a class="u-park" href="/park-outside/"><b>{park}</b><span>park-outside recalls (fire risk)</span></a></div>'
        f'<h2>Latest recalls</h2>{rows(_newest(items)[:6], compact=True, vehicle_first=True)}'
        '<p class="more"><a href="/new/">New this week</a> · <a href="/latest/">Last 90 days</a> · '
        '<a href="/recalls/">Recalls by month</a>'
        f'{" · " + L.stats_link() if L.stats else ""}</p>'
        f'<section class="faq"><h2>Good to know</h2>{faq}</section>'
    )
    desc = ("Free car recall lookup: search US vehicle safety recalls by make, model, year or VIN. "
            "See what’s wrong, the risk and the fix. Updated daily from NHTSA.")
    return "", L.page("", f"{SITE_NAME}: Car Recalls by Make, Model & Year", desc, body, top=hero)


def _about(L):
    rel = "about/"
    body = ("<h1>About Car Recall Lookup</h1>"
            "<p>Car Recall Lookup is an independent website. It is not affiliated with NHTSA, the US Department of "
            "Transportation, or any automaker.</p>"
            "<h2>Where the data comes from</h2>"
            "<p>Every recall comes from NHTSA’s public recall database. We download it every day and rebuild the site. "
            "We cover cars, SUVs, pickups and motorcycles from 48 major brands, model year 2015 and newer. "
            "Commercial trucks, RVs and buses are not included.</p>"
            "<h2>How the summaries are written</h2>"
            "<p>The short summaries on each page are taken from the official notice: the first sentence that "
            "describes the problem, the risk, and what the dealer will do. Each recall page also shows the full "
            "official text.</p>"
            "<h2>What we can’t tell you</h2>"
            "<p>Our pages list recalls for a model and model year. They can’t tell whether one specific car is "
            f'included or already repaired. For that, enter your VIN at <a href="{NHTSA_URL}" rel="nofollow">'
            "nhtsa.gov/recalls</a> or call a dealer.</p>"
            f'<h2>Contact</h2><p>Found a mistake? Email {_mailto()}. More on our <a href="/contact/">contact '
            'page</a> and <a href="/privacy/">privacy policy</a>.</p>')
    return rel, L.page(rel, f"About | {SITE_NAME}", "About Car Recall Lookup: where the data comes from, "
                       "how summaries are written, and what the site can’t tell you.", body, [("About", rel)])


def _mailto():
    return f'<a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a>'


def _privacy(L):
    rel = "privacy/"
    sec = [
        ("The short version",
         "<p>You can use this site without an account, and we don’t ask for your name or email. We don’t set "
         "cookies or use advertising trackers. We don’t sell or share personal information.</p>"),
        ("VIN checks",
         "<p>When you type a VIN and press Check, your browser sends the VIN straight to NHTSA’s vehicle "
         "decoding service (vpic.nhtsa.dot.gov) to find the make, model and year. The VIN doesn’t pass through "
         "our servers and we don’t store it. Links to nhtsa.gov take you to NHTSA’s own site, where NHTSA’s "
         "privacy policy applies.</p>"),
        ("Search",
         "<p>The search box works inside your browser. What you type isn’t sent to us.</p>"),
        ("Hosting",
         "<p>The site is hosted by Cloudflare. Like any web host, Cloudflare processes technical details of each "
         "visit, such as your IP address, browser type and the page you asked for, to deliver the site and "
         'protect it from attacks. See <a href="https://www.cloudflare.com/privacypolicy/" rel="nofollow">'
         "Cloudflare’s privacy policy</a>.</p>"),
        ("Email",
         f"<p>If you email us at {_mailto()}, we use your message and address only to reply. We don’t add you "
         "to a mailing list or share your address. Ask us any time to delete your messages.</p>"),
        ("Advertising and analytics",
         "<p>We don’t run ads or analytics today. If we add them, we’ll update this page first to say which "
         "companies are involved, what cookies they use and how to opt out.</p>"),
        ("Children",
         "<p>This site is meant for vehicle owners and isn’t directed at children under 13. We don’t knowingly "
         "collect information from children.</p>"),
        ("Changes and questions",
         f"<p>If this policy changes, we’ll post the new version here with a new date. Questions? Email "
         f"{_mailto()}.</p>"),
    ]
    body = (f"<h1>Privacy policy</h1><p class=\"sub\">Effective {PRIVACY_EFFECTIVE}</p>"
            + "".join(f"<h2>{h}</h2>{t}" for h, t in sec))
    return rel, L.page(rel, f"Privacy policy | {SITE_NAME}",
                       "How Car Recall Lookup handles your information: no accounts, no cookies, VIN checks go "
                       "straight to NHTSA.", body, [("Privacy", rel)])


def _contact(L):
    rel = "contact/"
    body = ("<h1>Contact us</h1>"
            f'<section class="answer" aria-label="Email"><p class="big">Email {_mailto()}</p>'
            "<p>We read every message and usually reply within a few business days.</p></section>"
            "<h2>Good reasons to write</h2><ul>"
            "<li>A summary on our site doesn’t match the official notice, or a recall is listed under the wrong "
            "model. Please include the page address.</li>"
            "<li>A search or VIN check didn’t work. Tell us what you typed and which phone or browser you used.</li>"
            "<li>Ideas that would make the site easier to use.</li></ul>"
            "<h2>Questions about your own car</h2>"
            "<p>We’re an independent site and can’t see whether your car was repaired, schedule a repair or "
            "handle a complaint. These people can:</p><ul>"
            f'<li>Check your VIN at <a href="{NHTSA_URL}" rel="nofollow">nhtsa.gov/recalls</a>.</li>'
            "<li>Call any dealer for your brand. They can look up your car by VIN and book the free repair.</li>"
            f"<li>NHTSA Vehicle Safety Hotline: {_tel(HOTLINE)}. It’s also where to report a safety problem.</li>"
            "</ul>")
    return rel, L.page(rel, f"Contact | {SITE_NAME}",
                       "Contact Car Recall Lookup to report a mistake or a problem with the site. For your own "
                       "car, check your VIN with NHTSA or call a dealer.", body, [("Contact", rel)])


def _not_found(L, tr=None):
    """Cloudflare Pages는 404.html이 있으면 없는 주소에 이 파일을 404로 준다.
    find.js가 주소를 보고 도와준다: 대문자 주소는 소문자 페이지로, 비슷한 모델은 'Did you mean', 없는 리콜은 NHTSA로."""
    tr = tr or {}
    tiles = "".join(f'<li><a href="/{ms}/"><b>{esc(tr[ms]["name"])}</b></a></li>' for ms in POPULAR if ms in tr)
    body = ('<section class="nf"><h1>We can’t find that page</h1>'
            '<p class="lead">The address may be mistyped, or the recall list may have changed.</p>'
            '<p class="nf-hint" id="nf-hint" role="status" hidden></p>'
            "<p>Search for your car in the box at the top, pick a brand below, or check your VIN.</p></section>"
            + (f'<h2>Popular brands</h2><ul class="brand-tiles">{tiles}</ul>' if tiles else "")
            + vin_form(folded=False, summary="Check your VIN")
            + '<p class="more"><a href="/">Home</a> · <a href="/new/">New this week</a> · '
              '<a href="/latest/">Latest recalls</a> · <a href="/do-not-drive/">Do not drive list</a></p>')
    html = L.page("", f"Page not found | {SITE_NAME}", "Page not found.", body)
    html = re.sub(r'<meta property="og:url" content="[^"]*">', "", html, count=1)
    html = html.replace("<body>", '<body data-nf="1">', 1)
    return re.sub(r'<link rel="canonical" href="[^"]*">(<meta name="robots" content="noindex">)?',
                  '<meta name="robots" content="noindex">', html, count=1)


def index_json(tr):
    return {"makes": [
        {"slug": ms, "name": m["name"], **({"lookup": OFFICIAL_LOOKUP[ms]} if ms in OFFICIAL_LOOKUP else {}),
         "models": [
            {"slug": mds, "name": md["name"], "years": sorted(md["years"]), "n": len(_uniq(md["years"].values()))}
            for mds, md in sorted(m["models"].items(), key=lambda kv: kv[1]["name"])]}
        for ms, m in sorted(tr.items(), key=lambda kv: kv[1]["name"])]}


def vin_json(m):
    """VIN 결과 카드용 브랜드 하나의 리콜 목록: {"r": {id: [제목, 날짜, [태그]]}, "y": {모델: {연식: [id]}}}.
    연식 목록은 연식 페이지와 같은 순서(최신 먼저)."""
    r, y = {}, {}
    for mds, md in m["models"].items():
        for year, lst in md["years"].items():
            y.setdefault(mds, {})[str(year)] = [it["id"] for it in lst]
            for it in lst:
                r[it["id"]] = [T.headline(it), it["report_date"] or "", [k for k, _ in T.tags(it)]]
    return {"r": r, "y": y}


# ── 전체 빌드 ────────────────────────────────────────────────

_BUILT = set()  # 이번 빌드에 페이지가 있는 리콜 ID (대체 리콜 링크가 404로 가지 않게)


def build_site(items, out_dir, base_url, sample=False, home_extra=""):
    out_dir = pathlib.Path(out_dir)
    tr = tree(items)
    newest = max((it["report_date"] for it in items if it["report_date"]), default=date.today().isoformat())
    L = Layout(base_url, sample, _fmt_date(newest) if sample else date.today().strftime("%b %-d, %Y"))
    pages = []
    _BUILT.clear()
    _BUILT.update(it["id"] for it in items)

    # 리콜 페이지의 차종 링크용: (make, 원문 model) → 묶인 모델 슬러그
    by_key = {(m["raw"], T.model_key(md["raw"])): mds for m in tr.values() for mds, md in m["models"].items()}
    model_slug = {(make, model): by_key[(make, T.model_key(model))]
                  for it in items for make, model, _ in it["vehicles"]}

    stats_years = _stats_years(items)
    L.stats = stats_years[-1] if stats_years else None
    for y in stats_years:
        pages.append(_stats_page(L, tr, items, y, newest))

    for ms, m in tr.items():
        pages.append(_make_page(L, m))
        for mds, md in m["models"].items():
            pages.append(_model_page(L, m, md))
            for y, lst in md["years"].items():
                pages.append(_year_page(L, m, md, y, md["years"], lst))
    for it in items:
        pages.append(_recall_page(L, it, model_slug, tr))

    latest_from = (date.fromisoformat(newest) - timedelta(days=LATEST_DAYS)).isoformat()
    pages.append(_list_page(L, "do-not-drive/", "Do Not Drive Recalls",
                            "The automaker says these vehicles should not be driven until they’re repaired.",
                            _newest(it for it in items if it["do_not_drive"]),
                            "Do-not-drive car recalls: vehicles the automaker says should not be driven until repaired."))
    pages.append(_list_page(L, "park-outside/", "Park Outside Recalls",
                            "Fire risk. The automaker says to park these vehicles outside, away from buildings, "
                            "until they’re repaired.",
                            _newest(it for it in items if it["park_outside"]),
                            "Park-outside car recalls: vehicles with a fire risk that should be parked outdoors."))
    pages.append(_list_page(L, "latest/", "Latest Car Recalls",
                            f"Reported in the {LATEST_DAYS} days up to {_fmt_date(newest)}, newest at the top.",
                            _newest(it for it in items if it["report_date"] >= latest_from),
                            "The newest US car, SUV, truck and motorcycle recalls, updated daily."))
    pages.append(_new_page(L, items, newest))
    months = _by_month(items)
    keys = list(months)
    for i, ym in enumerate(keys):
        pages.append(_month_page(L, ym, months[ym], keys[i - 1] if i else None,
                                 keys[i + 1] if i + 1 < len(keys) else None, ym == keys[-1] and not sample
                                 and ym == date.today().isoformat()[:7]))
    pages.append(_month_index(L, months))
    pages.append(_about(L))
    pages.append(_privacy(L))
    pages.append(_contact(L))
    rel, html = _home(L, tr, items)
    pages.append((rel, html.replace('<ul class="trust">', f'{home_extra}<ul class="trust">', 1)))

    for rel, html in pages:
        write_page(out_dir, rel, html)
    (out_dir / "404.html").write_text(_not_found(L, tr), "utf-8")
    (out_dir / "index.json").write_text(json.dumps(index_json(tr), separators=(",", ":")), "utf-8")
    (out_dir / "vin").mkdir(parents=True, exist_ok=True)
    for ms, m in tr.items():
        (out_dir / "vin" / f"{ms}.json").write_text(json.dumps(vin_json(m), separators=(",", ":")), "utf-8")
    shutil.copytree(ASSETS, out_dir / "assets", dirs_exist_ok=True)
    shutil.copytree(ROOT_FILES, out_dir, dirs_exist_ok=True)
    return [rel for rel, _ in pages]
