"""두 사이트(carrecalllookup.com, campingkr.com) 주간 점검 보고서 → 텔레그램.

    python3 tools/weekly_report.py            # 보내기
    python3 tools/weekly_report.py --dry-run  # 보내지 않고 출력만

GitHub Actions(weekly_report.yml)가 매주 월요일 00:00 UTC(09:00 KST)에 돌린다.
비밀값은 환경 변수로 받는다: GITHUB_TOKEN, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID.
로컬에서 돌릴 때는 없으면 ~/.config/camping-kr/github_token, telegram.json을 쓴다 (저장소 밖).
"""
import io
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from engine.sites import us_recalls_text as T  # noqa: E402

REPO = "alsdosgns1-ops/camping-kr"
CONF = pathlib.Path.home() / ".config" / "camping-kr"
STALE_HOURS = 30      # 하루 두 번 도는 빌드가 이보다 오래 성공 못 하면 알린다
UA = "Mozilla/5.0 (compatible; site-weekly-check)"
LIST_MAX = 10         # 새 리콜 목록에 보여 줄 최대 건수
TEXT_MAX = 4000       # 텔레그램 한 메시지 한도 4096
MIN_FORESTS, MIN_PETS = 100, 100

RECALL = {"name": "carrecalllookup.com", "icon": "🚗", "workflow": "us_recalls", "base": "https://carrecalllookup.com",
          "paths": ["/", "/new/", "/recalls/", "/latest/", "/ford/f-150/", "/honda/accord/2018/", "/vin/ford.json",
                    "/index.json", "/robots.txt"],
          "updated_re": r"Data last checked ([A-Z][a-z]{2} \d{1,2}, \d{4})", "updated_fmt": "%b %d, %Y",
          "min_urls": 10000, "lastmod": "data/lastmod_us_recalls.json"}
CAMPING = {"name": "campingkr.com", "icon": "🏕", "workflow": "camping_kr", "base": "https://campingkr.com",
           "paths": ["/", "/forest/", "/pet/", "/region/gyeonggi/", "/robots.txt"],
           "updated_re": r"갱신되며\((\d{4}-\d{2}-\d{2})\)", "updated_fmt": "%Y-%m-%d",
           "min_urls": 3000, "lastmod": "data/lastmod_camping_kr.json"}


# ── 계산 (테스트 대상) ────────────────────────────────────────

def _ts(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def run_summary(runs, now):
    """최근 7일 실행 기록 요약. runs: GitHub API workflow_runs (최신 먼저)."""
    week = now - timedelta(days=7)
    done = [r for r in runs if r.get("status") == "completed"]
    recent = [r for r in done if _ts(r["created_at"]) >= week]
    oks = [_ts(r["created_at"]) for r in done if r.get("conclusion") == "success"]
    return {
        "ok": sum(1 for r in recent if r["conclusion"] == "success"),
        "fail": sum(1 for r in recent if r["conclusion"] not in ("success", "skipped", "cancelled")),
        "hours_since_ok": round((now - max(oks)).total_seconds() / 3600, 1) if oks else None,
        "last": done[0]["conclusion"] if done else None,
    }


def diff_items(old, new):
    old_ids = {it["id"] for it in old}
    new_ids = {it["id"] for it in new}
    added = sorted((it for it in new if it["id"] not in old_ids), key=lambda it: (it["report_date"] or "", it["id"]))
    return added, sorted(old_ids - new_ids)


_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T[\d:.]+Z ")


def build_notes(log_lines):
    """빌드 단계(run.py) 로그에서 '실패'·'미신청' 메모만 (테스트·알림 단계, 재시도 중간 메시지, 스크립트 원문은 뺀다).
    순서 유지, 중복 제거."""
    out, in_build = [], False
    for raw in log_lines:
        line = _STAMP.sub("", raw.rstrip())
        if line.startswith("##[group]Run "):
            in_build = "run.py" in line
            continue
        if not in_build or not line or line[0].isspace() or line.startswith("##[") or "\x1b" in line or "[36;1m" in line:
            continue
        if ("실패" in line or "미신청" in line) and "재시도" not in line and line not in out:
            out.append(line)
    return out


def camping_data(old, new, extra):
    old_ids, new_ids = {c["id"] for c in old}, {c["id"] for c in new}
    forests, pets = len(extra.get("forests") or []), len(extra.get("pets") or [])
    lines = [f"캠핑장 {len(new):,}곳 (새로 {len(new_ids - old_ids):,}곳 · 빠짐 {len(old_ids - new_ids):,}곳)",
             f"자연휴양림 {forests:,}곳 · 반려동물 동반 장소 {pets:,}곳"]
    al = []
    if forests < MIN_FORESTS:
        al.append(f"자연휴양림 {forests}곳뿐 (보통 180곳 안팎)")
    if pets < MIN_PETS:
        al.append(f"반려동물 동반 장소 {pets}곳뿐 (보통 900곳 이상)")
    return lines, al


def alerts(runs, sites):
    out = []
    for wf, s in runs.items():
        if s["hours_since_ok"] is None:
            out.append(f"{wf}: 최근 성공한 자동 빌드가 없음")
        elif s["hours_since_ok"] > STALE_HOURS:
            out.append(f"{wf}: 마지막 성공이 {s['hours_since_ok']:.0f}시간 전 (실패 {s['fail']}회)")
        elif s["last"] == "failure":
            out.append(f"{wf}: 가장 최근 실행이 실패 (이후 재시도에서 확인)")
    for st in sites:
        n = st["name"]
        for name, status, problem in st["checks"]:
            if problem or status != 200:
                out.append(f"{n} {name}: HTTP {status}" + (f" — {problem}" if problem else ""))
        if st["sitemap_urls"] < st["min_urls"]:
            out.append(f"{n} 사이트맵 URL이 {st['sitemap_urls']:,}개뿐 (보통 {st['min_urls']:,}개 이상)")
        d = st["updated_days"]
        if d is None or d >= 2:
            out.append(f"{n} 페이지의 데이터 갱신 날짜가 " + (f"{d}일 전" if d is not None else "읽히지 않음"))
        out += [f"{n} {a}" for a in st["data_alerts"]]
        out += [f"{n} 빌드 메모: {a}" for a in st["build_notes"]]
    return out


def since_label(now, base_date):
    if base_date and base_date != (now - timedelta(days=7)).date().isoformat():
        return f" ({int(base_date[5:7])}/{int(base_date[8:10])} 스냅샷 대비)"
    return ""


def _car(it):
    make, model, year = it["vehicles"][0]
    more = len({(m, md) for m, md, _ in it["vehicles"]}) - 1
    return f"{year} {T.make_name(make)} {T.model_name(model)}" + (f" 외 {more}종" if more > 0 else "")


def _site_block(st, runs):
    icon = st.get("icon") or ("🏕" if "camping" in st["name"] else "🚗")
    lines = [f"- {x}" for x in st["data"]]
    lines.append(f"- 사이트맵 {st['sitemap_urls']:,}쪽 · 이번 주 내용이 바뀐 쪽 {st['changed_pages']:,}쪽")
    good = sum(1 for _, code, p in st["checks"] if code == 200 and not p)
    lines.append(f"- 페이지 응답 {good}/{len(st['checks'])} 정상")
    s = runs.get(st["workflow"])
    if s:
        ago = f"{s['hours_since_ok']:.0f}시간 전" if s["hours_since_ok"] is not None else "없음"
        lines.append(f"- 빌드 성공 {s['ok']} · 실패 {s['fail']} (최근 7일) · 마지막 성공 {ago}")
    return f"{icon} {st['name']}\n" + "\n".join(lines)


def format_report(now, alert_lines, runs, sites, added):
    start = (now - timedelta(days=7)).date()
    end = (now - timedelta(days=1)).date()
    head = ("⚠️" if alert_lines else "✅") + f" 주간 점검 · {start.month}/{start.day}~{end.month}/{end.day}"
    parts = [head + ("\n확인할 것이 있습니다." if alert_lines else "\n두 사이트 모두 이상 없습니다.")]
    if alert_lines:
        parts.append("⚠️ 확인할 것\n" + "\n".join(f"- {a}" for a in alert_lines))
    parts += [_site_block(st, runs) for st in sites]
    if added:
        newest = sorted(added, key=lambda it: (it["report_date"] or "", it["id"]), reverse=True)
        urgent = [it for it in newest if it.get("do_not_drive") or it.get("park_outside")]
        rest = [it for it in newest if it not in urgent]
        lines = []
        for it in (urgent + rest)[:LIST_MAX]:
            flag = "[운행 금지] " if it.get("do_not_drive") else "[실외 주차] " if it.get("park_outside") else ""
            lines.append(f"- {flag}{_car(it)}: {T._clip(T.headline(it), 90)}")
        if len(added) > LIST_MAX:
            lines.append(f"- 외 {len(added) - LIST_MAX}건")
        lines.append(f"{RECALL['base']}/new/")
        parts.append(f"🆕 이번 주 새 리콜 {len(added)}건\n" + "\n".join(lines))
    text = "\n\n".join(parts)
    return text if len(text) <= TEXT_MAX else text[:TEXT_MAX - 1] + "…"


# ── 수집 ──────────────────────────────────────────────────

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _get(url, headers=None, follow=True, timeout=30):
    opener = urllib.request.build_opener() if follow else urllib.request.build_opener(_NoRedirect)
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    try:
        with opener.open(req, timeout=timeout) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read() or b"", dict(e.headers)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return 0, str(e).encode(), {}


def _secret(env, file):
    v = os.environ.get(env)
    if v:
        return v.strip()
    return (CONF / file).read_text().strip()


def _gh(path, token):
    st, body, h = _get(f"https://api.github.com/repos/{REPO}/{path}",
                       {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}, follow=False)
    return st, body, h


def _runs(wf, token):
    st, body, _ = _gh(f"actions/workflows/{wf}.yml/runs?per_page=40", token)
    if st != 200:
        raise RuntimeError(f"GitHub API {wf}: HTTP {st}")
    return json.loads(body)["workflow_runs"]


def _run_log_lines(run_id, token):
    st, _, h = _gh(f"actions/runs/{run_id}/logs", token)
    loc = h.get("Location") or h.get("location")
    if st != 302 or not loc:
        return []
    st, body, _ = _get(loc, timeout=60)  # 미리 서명된 주소: 인증 헤더를 붙이지 않는다
    if st != 200:
        return []
    z = zipfile.ZipFile(io.BytesIO(body))
    return [line for n in z.namelist() for line in z.read(n).decode("utf-8", "ignore").splitlines()]


def _latest_build_notes(runs, token):
    """실제로 빌드한 가장 최근 실행의 메모 (재시도 실행이 '오늘 이미 갱신됨'으로 건너뛴 것은 넘긴다)."""
    for r in [r for r in runs if r.get("status") == "completed"][:4]:
        lines = _run_log_lines(r["id"], token)
        if any(re.search(r"(?:^|Z )항목 [\d,]+건", x) for x in lines):
            return build_notes(lines)
    return []


def _git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True, capture_output=True).stdout


def _snapshot(path, now):
    """origin/main의 지금 파일과 7일 전(없으면 가장 오래된) 파일, 그 날짜."""
    new = json.loads(_git("show", f"origin/main:{path}"))
    before = (now - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rev = _git("rev-list", "-1", f"--before={before}", "origin/main", "--", path).decode().strip()
    if not rev:
        rev = _git("rev-list", "--reverse", "origin/main", "--", path).decode().split()[0]
    old = json.loads(_git("show", f"{rev}:{path}"))
    base = _git("show", "-s", "--format=%cI", rev).decode().strip()[:10]
    return old, new, base


def _changed_pages(path, now):
    try:
        lastmod = json.loads(_git("show", f"origin/main:{path}"))
    except subprocess.CalledProcessError:
        return 0
    since = (now - timedelta(days=7)).date().isoformat()
    return sum(1 for _, d in lastmod.values() if d >= since)


def _live(cfg, extra_paths=()):
    base = cfg["base"]
    checks = []
    for path in list(cfg["paths"]) + list(extra_paths):
        st, _, _ = _get(base + path)
        checks.append((path, st, None))
    www = base.replace("https://", "https://www.") + "/robots.txt?q=1"
    st, _, h = _get(www, follow=False)
    loc = h.get("Location") or h.get("location") or ""
    ok = st == 301 and loc == base + "/robots.txt?q=1"
    checks.append(("www 리다이렉트", 200 if ok else st, None if ok else f"301 → {base}/… 이어야 함 (받은 값: {loc or '-'})"))
    st, body, _ = _get(base + "/sitemap.xml")
    urls = body.count(b"<loc>") if st == 200 else 0
    checks.append(("/sitemap.xml", st, None))
    st, body, _ = _get(base + "/")
    m = re.search(cfg["updated_re"], body.decode("utf-8", "ignore"))
    updated = datetime.strptime(m.group(1), cfg["updated_fmt"]).date() if m else None
    return checks, urls, updated


def _site(cfg, now, data, data_alerts, notes, extra_paths=()):
    checks, urls, updated = _live(cfg, extra_paths)
    return {"name": cfg["name"], "icon": cfg["icon"], "workflow": cfg["workflow"], "checks": checks,
            "sitemap_urls": urls, "min_urls": cfg["min_urls"],
            "updated_days": (now.date() - updated).days if updated else None,
            "changed_pages": _changed_pages(cfg["lastmod"], now), "data": data, "data_alerts": data_alerts,
            "build_notes": notes}


def collect(now):
    token = _secret("GITHUB_TOKEN", "github_token")
    _git("fetch", "-q", "origin", "main")
    raw_runs = {c["workflow"]: _runs(c["workflow"], token) for c in (RECALL, CAMPING)}
    runs = {wf: run_summary(r, now) for wf, r in raw_runs.items()}
    notes = {wf: _latest_build_notes(r, token) for wf, r in raw_runs.items()}

    old, new, base = _snapshot("data/us_recalls.json", now)
    added, removed = diff_items(old, new)
    recall = _site(RECALL, now, [f"새 리콜 {len(added)}건{since_label(now, base)} · 빠진 리콜 {len(removed)}건 · "
                                 f"전체 {len(new):,}건"], [], notes["us_recalls"])

    old_c, new_c, base_c = _snapshot("data/camping_kr.json", now)
    extra = json.loads(_git("show", "origin/main:data/camping_kr_extra.json"))
    lines, data_alerts = camping_data(old_c, new_c, extra)
    lines[0] += since_label(now, base_c)
    camp_page = [f"/camp/{new_c[0]['id']}/"] if new_c else []
    camping = _site(CAMPING, now, lines, data_alerts, notes["camping_kr"], camp_page)

    sites = [recall, camping]
    return format_report(now, alerts(runs, sites), runs, sites, added)


def _send(text):
    token = _secret("TELEGRAM_BOT_TOKEN", "") if os.environ.get("TELEGRAM_BOT_TOKEN") else None
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    if not (token and chat):
        conf = json.loads((CONF / "telegram.json").read_text())
        token, chat = conf["token"], conf["chat_id"]
    data = urllib.parse.urlencode({"chat_id": chat, "text": text, "disable_web_page_preview": "true"}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
    for attempt in range(3):  # 연결이 가끔 끊긴다 (2026-12-22 handshake reset 한 번)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                res = json.loads(r.read())
            break
        except (urllib.error.URLError, OSError):
            if attempt == 2:
                raise
            time.sleep(20)
    if not res.get("ok"):
        raise RuntimeError(f"telegram: {res.get('description')}")


def main(argv):
    now = datetime.now(timezone.utc)
    try:
        text = collect(now)
    except Exception as e:  # 점검 자체가 깨져도 알 수 있게 짧게라도 보낸다
        text = f"⚠️ 주간 점검 보고서를 만들지 못했습니다\n{type(e).__name__}: {e}"
    print(text, flush=True)  # Actions 로그에도 남긴다 (비밀값 없음)
    if "--dry-run" not in argv:
        _send(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
