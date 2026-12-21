"""us_recalls 정적 페이지: 홈, 제조사, 모델, 모델·연식, 리콜 건, 위험·최근 목록, 소개 (설계 문서 6장).

모든 목록 페이지에는 리콜 요약 카드가 직접 들어간다 (링크만 모은 얇은 페이지 금지).
"""
import json
import re
import pathlib
import shutil
from collections import defaultdict
from datetime import date, timedelta

from engine.core import esc, write_page
from engine.sites import us_recalls_text as T

ASSETS = pathlib.Path(__file__).parent / "us_recalls_assets"
SITE_NAME = "Car Recall Lookup"
NHTSA_URL = "https://www.nhtsa.gov/recalls"
LATEST_DAYS = 90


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


# ── HTML 조각 ────────────────────────────────────────────────

def recall_url(it):
    return f"/recall/{it['id'].lower()}/"


def _plural(n, word):
    return f"{n:,} {word}" + ("" if n == 1 else "s")


def _fmt_date(d):
    try:
        return date.fromisoformat(d).strftime("%b %-d, %Y")
    except (TypeError, ValueError):
        return ""


def badge(it):
    level, label = T.risk(it)
    return f'<span class="badge b-{level}">{esc(label)}</span>' if level else ""


def _vehicle_line(it, limit=4):
    groups = defaultdict(list)
    for make, model, year in it["vehicles"]:
        groups[(make, model)].append(year)
    parts = []
    for (make, model), ys in list(groups.items())[:limit]:
        ys = sorted(set(ys))
        yr = f"{ys[0]}–{ys[-1]}" if len(ys) > 1 else str(ys[0])
        parts.append(f"{yr} {T.make_name(make)} {T.model_name(model)}")
    more = len(groups) - limit
    return ", ".join(parts) + (f" and {more} more" if more > 0 else "")


def card(it, show_vehicles=True):
    s = T.summary(it)
    label, icon = T.component(it["component"])
    level, _ = T.risk(it)
    rows = [("What's wrong", s["wrong"]), ("Risk", s["risk"]),
            ("Fix", s["fix"] + (" (free)" if s["free"] and "free" not in s["fix"].lower() else "")),
            ("What to do", s["todo"])]
    body = "".join(f"<dt>{k}</dt><dd>{esc(v)}</dd>" for k, v in rows if v)
    veh = f'<p class="veh">{esc(_vehicle_line(it))}</p>' if show_vehicles else ""
    return (f'<article class="card r-{level or "none"}">'
            f'<h3><a href="{recall_url(it)}">{icon} {esc(label)} recall</a> {badge(it)}</h3>'
            f'<p class="meta">NHTSA {esc(it["id"])} · {esc(_fmt_date(it["report_date"]))}'
            f'{" · " + _plural(it["units"], "vehicle") + " affected" if it["units"] else ""}</p>'
            f'{veh}<dl>{body}</dl></article>')


def cards(items, show_vehicles=True):
    return '<div class="cards">' + "".join(card(it, show_vehicles) for it in items) + "</div>"


VIN_BOX = (f'<p class="vin">Has your specific car been fixed? <a href="{NHTSA_URL}" rel="nofollow">'
           f'Check your VIN at nhtsa.gov/recalls</a>. This page lists recalls for the model and year, '
           f'not for one specific vehicle.</p>')

FOOTER = (f'<footer><p>Independent site. Not affiliated with NHTSA or any automaker.</p>'
          f'<p>Data: NHTSA recall database (public domain), updated daily. '
          f'Official source: <a href="{NHTSA_URL}" rel="nofollow">nhtsa.gov/recalls</a>. '
          f'<a href="/about/">About this site</a></p></footer>')


class Layout:
    def __init__(self, base_url, sample, updated):
        self.base = base_url.rstrip("/")
        self.sample = sample
        self.updated = updated

    def page(self, rel, title, desc, body, crumbs=()):
        """crumbs: [(이름, rel)] — 홈 다음부터."""
        canon = f"{self.base}/{rel}"
        trail = [("Home", "")] + list(crumbs)
        nav = " › ".join(
            f'<a href="/{r}">{esc(n)}</a>' if i < len(trail) - 1 else esc(n) for i, (n, r) in enumerate(trail)
        ) if crumbs else ""
        ld = json.dumps({
            "@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": f"{self.base}/{r}"}
                                for i, (n, r) in enumerate(trail)],
        }, ensure_ascii=False).replace("</", "<\\/")
        robots = '<meta name="robots" content="noindex">' if self.sample else ""
        banner = '<div class="banner">Sample data — test build, not real recall information.</div>' if self.sample else ""
        return (
            '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{esc(title)}</title><meta name=\"description\" content=\"{esc(desc)}\">"
            f'<link rel="canonical" href="{esc(canon)}">{robots}'
            '<link rel="stylesheet" href="/assets/style.css">'
            f'<script type="application/ld+json">{ld}</script></head><body>{banner}'
            f'<header><a class="logo" href="/">🚗 {SITE_NAME}</a></header>'
            f'<main>{"<nav class=crumbs>" + nav + "</nav>" if nav else ""}{body}'
            f'<p class="updated">Data updated {esc(self.updated)}.</p></main>{FOOTER}</body></html>'
        )


# ── 페이지별 ─────────────────────────────────────────────────

def _year_page(L, make, model, year, years, lst):
    ms, mds = T.slug(make["raw"]), T.slug(model["raw"])
    rel = f"{ms}/{mds}/{year}/"
    name = f"{year} {make['name']} {model['name']}"
    n = len(lst)
    danger = sum(1 for it in lst if T.risk(it)[0] in ("dnd", "park"))
    nb = []
    for y in (year - 1, year + 1):
        if y in years:
            nb.append(f'<a href="/{ms}/{mds}/{y}/">{y}: {_plural(len(years[y]), "recall")}</a>')
    nb.append(f'<a href="/{ms}/{mds}/">all {esc(model["name"])} years</a>')
    nb_html = f'<p class="nb">Other years: {" · ".join(nb)}</p>'
    verb = "carries" if danger == 1 else "carry"
    warn = (f'<p class="alert">⚠️ {danger} of these recalls {verb} a '
            f'do-not-drive or park-outside warning.</p>') if danger else ""
    body = (f"<h1>{esc(name)} Recalls</h1>"
            f'<p class="lead">{_plural(n, "recall")} on file for the {esc(name)}, newest first.</p>'
            f"{warn}{VIN_BOX}{cards(lst, show_vehicles=False)}{nb_html}")
    labels = ", ".join(sorted({T.component(it["component"])[0].lower() for it in lst}))
    desc = f"{name} recalls: {_plural(n, 'safety recall')} ({labels}). What's wrong, the risk and the free fix."
    crumbs = [(make["name"], f"{ms}/"), (model["name"], f"{ms}/{mds}/"), (str(year), rel)]
    return rel, L.page(rel, f"{name} Recalls ({n}) | {SITE_NAME}", desc, body, crumbs)


def _model_page(L, make, model):
    ms, mds = T.slug(make["raw"]), T.slug(model["raw"])
    rel = f"{ms}/{mds}/"
    name = f"{make['name']} {model['name']}"
    years = model["years"]
    all_items = _uniq(years.values())
    rows = "".join(
        f'<tr><td><a href="/{ms}/{mds}/{y}/">{y} {esc(name)}</a></td><td>{len(years[y])}</td>'
        f'<td>{"⚠️" if any(T.risk(it)[0] in ("dnd", "park") for it in years[y]) else ""}</td></tr>'
        for y in sorted(years, reverse=True))
    body = (f"<h1>{esc(name)} Recalls by Year</h1>"
            f'<p class="lead">{_plural(len(all_items), "recall")} across {_plural(len(years), "model year")} '
            f"since 2015.</p>"
            f'<table class="years"><tr><th>Model year</th><th>Recalls</th><th>Warning</th></tr>{rows}</table>'
            f"{VIN_BOX}<h2>All {esc(name)} recalls</h2>{cards(all_items)}")
    ys = sorted(years)
    desc = f"All {name} recalls by model year ({ys[0]}–{ys[-1]}): {_plural(len(all_items), 'recall')}, with plain-English summaries."
    return rel, L.page(rel, f"{name} Recalls by Year | {SITE_NAME}", desc, body,
                       [(make["name"], f"{ms}/"), (model["name"], rel)])


def _make_page(L, make):
    ms = T.slug(make["raw"])
    rel = f"{ms}/"
    models = make["models"]
    all_items = _uniq(lst for md in models.values() for lst in md["years"].values())
    danger = sum(1 for it in all_items if T.risk(it)[0] in ("dnd", "park"))
    rows = []
    for mds, md in sorted(models.items(), key=lambda kv: kv[1]["name"]):
        its = _uniq(md["years"].values())
        rows.append(f'<tr><td><a href="/{ms}/{mds}/">{esc(md["name"])}</a></td><td>{len(its)}</td>'
                    f'<td>{esc(_fmt_date(its[0]["report_date"]))}</td></tr>')
    body = (f"<h1>{esc(make['name'])} Recalls</h1>"
            f'<p class="lead">{_plural(len(all_items), "recall")} on {_plural(len(models), "model")} since 2015'
            f'{f", {danger} with a do-not-drive or park-outside warning" if danger else ""}.</p>'
            f'<table class="models"><tr><th>Model</th><th>Recalls</th><th>Latest</th></tr>{"".join(rows)}</table>'
            f"<h2>Latest {esc(make['name'])} recalls</h2>{cards(all_items[:10])}")
    desc = f"{make['name']} recall list: {_plural(len(all_items), 'recall')} on {_plural(len(models), 'model')} since 2015. Find your model and year."
    return rel, L.page(rel, f"{make['name']} Recalls by Model | {SITE_NAME}", desc, body, [(make["name"], rel)])


def _recall_page(L, it, model_slug):
    rel = recall_url(it).lstrip("/")
    label, icon = T.component(it["component"])
    s = T.summary(it)
    groups = defaultdict(set)
    for make, model, year in it["vehicles"]:
        groups[(make, model)].add(year)
    veh = "".join(
        f'<li><a href="/{T.slug(make)}/">{esc(T.make_name(make))}</a> {esc(T.model_name(model))}: '
        + ", ".join(f'<a href="/{T.slug(make)}/{model_slug[(make, model)]}/{y}/">{y}</a>' for y in sorted(ys))
        + "</li>"
        for (make, model), ys in sorted(groups.items()))
    sections = [("What's wrong", it["defect"]), ("Risk", it["consequence"]), ("The fix", it["remedy"]),
                ("Notes", it["notes"])]
    full = "".join(f"<h2>{k}</h2><p>{esc(v)}</p>" for k, v in sections if v)
    facts = [("NHTSA campaign", it["id"]), ("Manufacturer", it["mfr"]), ("Component", it["component"]),
             ("Reported", _fmt_date(it["report_date"])), ("Owners notified", _fmt_date(it["owner_date"])),
             ("Vehicles affected", f"{it['units']:,}" if it["units"] else "")]
    dl = "".join(f"<dt>{k}</dt><dd>{esc(v)}</dd>" for k, v in facts if v)
    title = f"{_vehicle_line(it, 2)} {label} Recall"
    body = (f"<h1>{icon} {esc(title)} {badge(it)}</h1>"
            f'<div class="summary"><p><b>In short:</b> {esc(s["wrong"])}</p><p><b>What to do:</b> {esc(s["todo"])}</p></div>'
            f'<dl class="facts">{dl}</dl><h2>Vehicles covered</h2><ul class="veh-list">{veh}</ul>{full}{VIN_BOX}')
    desc = f"{title} (NHTSA {it['id']}): {s['wrong']}"[:300]
    return rel, L.page(rel, f"{title} ({it['id']}) | {SITE_NAME}", desc, body, [(f"Recall {it['id']}", rel)])


def _list_page(L, rel, h1, lead, items, desc):
    body = f"<h1>{esc(h1)}</h1><p class=\"lead\">{esc(lead)}</p>{cards(items)}"
    return rel, L.page(rel, f"{h1} | {SITE_NAME}", desc, body, [(h1, rel)])


FIND_FORM = (
    '<form id="find" action="/" onsubmit="return false"><div class="row">'
    '<select name="make" aria-label="Make" disabled><option>Make</option></select>'
    '<select name="model" aria-label="Model" disabled><option>Model</option></select>'
    '<select name="year" aria-label="Year" disabled><option>Year</option></select></div>'
    '<div class="row"><input name="vin" maxlength="17" placeholder="or enter your 17-character VIN" '
    'aria-label="VIN" autocomplete="off" spellcheck="false"><button type="submit">Find recalls</button></div>'
    '<p class="msg" role="status"></p></form><script src="/assets/find.js" defer></script>'
)


def _home(L, tr, items):
    brands = "".join(f'<li><a href="/{ms}/">{esc(m["name"])}</a></li>'
                     for ms, m in sorted(tr.items(), key=lambda kv: kv[1]["name"]))
    dnd = sum(1 for it in items if it["do_not_drive"])
    body = ('<h1>Check car recalls by make, model and year</h1>'
            f'<p class="lead">{_plural(len(items), "safety recall")} on {_plural(len(tr), "brand")} '
            'since the 2015 model year, explained in plain English and updated daily from NHTSA data.</p>'
            '<!--FIND-->'
            f'<h2>Brands</h2><ul class="brands">{brands}</ul>'
            f'<p class="alert"><a href="/do-not-drive/">{_plural(dnd, "do-not-drive recall")}</a> · '
            '<a href="/park-outside/">park-outside (fire risk) recalls</a> · <a href="/latest/">latest recalls</a></p>'
            f"<h2>Latest recalls</h2>{cards(_newest(items)[:10])}")
    desc = "Free car recall lookup: search US vehicle safety recalls by make, model and year, with plain-English summaries. Updated daily."
    return "", L.page("", f"{SITE_NAME}: Car Recalls by Make, Model & Year", desc, body)


def _about(L):
    rel = "about/"
    body = ("<h1>About Car Recall Lookup</h1>"
            "<p>This is an independent website. It is not affiliated with NHTSA, the US Department of "
            "Transportation, or any automaker.</p>"
            f'<p>Recall data comes from the NHTSA recall database (public domain) and is refreshed every day. '
            "We cover cars, SUVs, pickups and motorcycles from 48 major brands, model year 2015 and newer. "
            "Commercial trucks, RVs and buses are not included.</p>"
            "<p>Our pages list recalls for a model and model year. They cannot tell whether one specific "
            f'vehicle has been repaired. For that, enter your VIN at <a href="{NHTSA_URL}" rel="nofollow">'
            "nhtsa.gov/recalls</a> or contact a dealer. Recall repairs are free.</p>"
            "<p>Summaries are shortened from the official text. Always read the full recall notice.</p>")
    return rel, L.page(rel, f"About | {SITE_NAME}", "About Car Recall Lookup: data source, coverage and limits.",
                       body, [("About", rel)])


def _not_found(L):
    """Cloudflare Pages는 404.html이 있으면 없는 주소에 이 파일을 404로 준다."""
    body = ("<h1>Page not found</h1>"
            "<p>We couldn't find that page. The recall list may have changed, or the address may be mistyped.</p>"
            '<p><a href="/">Search recalls by make, model and year</a> · '
            '<a href="/latest/">Latest recalls</a></p>')
    html = L.page("", f"Page not found | {SITE_NAME}", "Page not found.", body)
    return re.sub(r'<link rel="canonical" href="[^"]*">(<meta name="robots" content="noindex">)?',
                  '<meta name="robots" content="noindex">', html, count=1)


def index_json(tr):
    return {"makes": [
        {"slug": ms, "name": m["name"], "models": [
            {"slug": mds, "name": md["name"], "years": sorted(md["years"])}
            for mds, md in sorted(m["models"].items(), key=lambda kv: kv[1]["name"])]}
        for ms, m in sorted(tr.items(), key=lambda kv: kv[1]["name"])]}


# ── 전체 빌드 ────────────────────────────────────────────────

def build_site(items, out_dir, base_url, sample=False, home_extra=""):
    out_dir = pathlib.Path(out_dir)
    tr = tree(items)
    newest = max((it["report_date"] for it in items if it["report_date"]), default=date.today().isoformat())
    L = Layout(base_url, sample, _fmt_date(newest) if sample else date.today().strftime("%b %-d, %Y"))
    pages = []

    # 리콜 페이지의 차종 링크용: (make, 원문 model) → 묶인 모델 슬러그
    by_key = {(m["raw"], T.model_key(md["raw"])): mds for m in tr.values() for mds, md in m["models"].items()}
    model_slug = {(make, model): by_key[(make, T.model_key(model))]
                  for it in items for make, model, _ in it["vehicles"]}

    for ms, m in tr.items():
        pages.append(_make_page(L, m))
        for mds, md in m["models"].items():
            pages.append(_model_page(L, m, md))
            for y, lst in md["years"].items():
                pages.append(_year_page(L, m, md, y, md["years"], lst))
    for it in items:
        pages.append(_recall_page(L, it, model_slug))

    latest_from = (date.fromisoformat(newest) - timedelta(days=LATEST_DAYS)).isoformat()
    pages.append(_list_page(L, "do-not-drive/", "Do Not Drive Recalls",
                            "The automaker says these vehicles should not be driven until repaired.",
                            _newest(it for it in items if it["do_not_drive"]),
                            "Do-not-drive car recalls: vehicles that should not be driven until repaired."))
    pages.append(_list_page(L, "park-outside/", "Park Outside Recalls",
                            "Fire risk: park these vehicles outside and away from buildings until repaired.",
                            _newest(it for it in items if it["park_outside"]),
                            "Park-outside car recalls: vehicles with a fire risk that should be parked outdoors."))
    pages.append(_list_page(L, "latest/", "Latest Car Recalls",
                            f"Recalls reported in the {LATEST_DAYS} days up to {_fmt_date(newest)}.",
                            _newest(it for it in items if it["report_date"] >= latest_from),
                            "The newest US car, SUV, truck and motorcycle recalls, updated daily."))
    pages.append(_about(L))
    rel, html = _home(L, tr, items)
    pages.append((rel, html.replace("<!--FIND-->", FIND_FORM + home_extra)))

    for rel, html in pages:
        write_page(out_dir, rel, html)
    (out_dir / "404.html").write_text(_not_found(L), "utf-8")
    (out_dir / "index.json").write_text(json.dumps(index_json(tr), separators=(",", ":")), "utf-8")
    shutil.copytree(ASSETS, out_dir / "assets", dirs_exist_ok=True)
    return [rel for rel, _ in pages]

