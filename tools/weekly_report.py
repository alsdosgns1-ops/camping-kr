"""carrecalllookup.com 주간 점검 보고서 → 텔레그램.

    python3 tools/weekly_report.py            # 보내기
    python3 tools/weekly_report.py --dry-run  # 보내지 않고 출력만

이 서버의 cron이 매주 월요일 00:00 UTC(09:00 KST)에 돌린다. 저장소가 공개라서 비밀값은 저장소 밖에 둔다:
  ~/.config/camping-kr/github_token   GitHub 토큰 (Actions 실행 기록 읽기)
  ~/.config/camping-kr/telegram.json  {"token": "...", "chat_id": "..."}
"""
import json
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from engine.sites import us_recalls_text as T  # noqa: E402

SITE = "https://carrecalllookup.com"
REPO = "alsdosgns1-ops/camping-kr"
WORKFLOWS = ("us_recalls", "camping_kr")
CONF = pathlib.Path.home() / ".config" / "camping-kr"
STALE_HOURS = 30      # 하루 두 번 도는 빌드가 이보다 오래 성공 못 하면 알린다
MIN_SITEMAP = 10000   # 사이트맵 URL이 이보다 적으면 빌드가 데이터를 잃은 것
UA = "Mozilla/5.0 (compatible; site-weekly-check)"
LIST_MAX = 12         # 새 리콜 목록에 보여 줄 최대 건수
TEXT_MAX = 4000       # 텔레그램 한 메시지 한도 4096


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


def alerts(runs, checks, sitemap_urls, updated_days):
    out = []
    for wf, s in runs.items():
        if s["hours_since_ok"] is None:
            out.append(f"{wf}: 최근 성공한 자동 빌드가 없음")
        elif s["hours_since_ok"] > STALE_HOURS:
            out.append(f"{wf}: 마지막 성공이 {s['hours_since_ok']:.0f}시간 전 (실패 {s['fail']}회)")
        elif s["last"] == "failure":
            out.append(f"{wf}: 가장 최근 실행이 실패 (이후 재시도에서 확인)")
    for name, status, problem in checks:
        if problem or status != 200:
            out.append(f"{name}: HTTP {status}" + (f" — {problem}" if problem else ""))
    if sitemap_urls < MIN_SITEMAP:
        out.append(f"사이트맵 URL이 {sitemap_urls:,}개뿐 (보통 1만 개 이상)")
    if updated_days is None or updated_days >= 2:
        out.append("홈의 데이터 확인 날짜가 " + (f"{updated_days}일 전" if updated_days is not None else "읽히지 않음"))
    return out


def _car(it):
    make, model, year = it["vehicles"][0]
    more = len({(m, md) for m, md, _ in it["vehicles"]}) - 1
    return f"{year} {T.make_name(make)} {T.model_name(model)}" + (f" 외 {more}종" if more > 0 else "")


def format_report(now, alert_lines, runs, checks, added, removed, total, sitemap_urls, changed_pages,
                  base_date=None):
    """base_date: 비교한 지난 스냅샷 날짜(YYYY-MM-DD). 7일 전과 다르면 보고서에 밝힌다."""
    start = (now - timedelta(days=7)).date()
    end = (now - timedelta(days=1)).date()
    period = f"{start.month}/{start.day}~{end.month}/{end.day}"
    head = ("⚠️" if alert_lines else "✅") + f" carrecalllookup.com 주간 점검 · {period}"
    parts = [head + ("\n확인할 것이 있습니다." if alert_lines else "\n이상 없습니다.")]
    if alert_lines:
        parts.append("⚠️ 확인할 것\n" + "\n".join(f"- {a}" for a in alert_lines))
    since = ""
    if base_date and base_date != (now - timedelta(days=7)).date().isoformat():
        since = f" ({int(base_date[5:7])}/{int(base_date[8:10])} 스냅샷 대비)"
    parts.append("📦 데이터\n"
                 f"- 새 리콜 {len(added)}건{since} · 빠진 리콜 {len(removed)}건 · 전체 {total:,}건\n"
                 f"- 사이트맵 {sitemap_urls:,}쪽 · 이번 주 내용이 바뀐 쪽 {changed_pages:,}쪽")
    if runs:
        lines = []
        for wf, s in runs.items():
            ago = f"{s['hours_since_ok']:.0f}시간 전" if s["hours_since_ok"] is not None else "없음"
            lines.append(f"- {wf}: 성공 {s['ok']} · 실패 {s['fail']} · 마지막 성공 {ago}")
        parts.append("🚀 자동 빌드 (최근 7일)\n" + "\n".join(lines))
    if checks:
        good = sum(1 for _, st, p in checks if st == 200 and not p)
        parts.append(f"🌐 사이트 응답: {good}/{len(checks)} 정상")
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
        lines.append(f"{SITE}/new/")
        parts.append(f"🆕 이번 주 새 리콜 {len(added)}건\n" + "\n".join(lines))
    text = "\n\n".join(parts)
    return text if len(text) <= TEXT_MAX else text[:TEXT_MAX - 1] + "…"


# ── 수집 ──────────────────────────────────────────────────

def _get(url, headers=None, follow=True):
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    opener = urllib.request.build_opener() if follow else urllib.request.build_opener(NoRedirect)
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    try:
        with opener.open(req, timeout=30) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read() or b"", dict(e.headers)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return 0, str(e).encode(), {}


def _runs(wf, token):
    st, body, _ = _get(f"https://api.github.com/repos/{REPO}/actions/workflows/{wf}.yml/runs?per_page=40",
                       {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
    if st != 200:
        raise RuntimeError(f"GitHub API {wf}: HTTP {st}")
    return json.loads(body)["workflow_runs"]


def _git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True, capture_output=True).stdout


def _data(now):
    """origin/main의 지금 스냅샷과 7일 전 스냅샷, lastmod 상태."""
    _git("fetch", "-q", "origin", "main")
    new = json.loads(_git("show", "origin/main:data/us_recalls.json"))
    before = (now - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    path = "data/us_recalls.json"
    old_rev = _git("rev-list", "-1", f"--before={before}", "origin/main", "--", path).decode().strip()
    if not old_rev:  # 7일 전에 스냅샷이 아직 없었다 (사이트 첫 주): 가장 오래된 스냅샷과 비교
        old_rev = _git("rev-list", "--reverse", "origin/main", "--", path).decode().split()[0]
    old = json.loads(_git("show", f"{old_rev}:{path}"))
    base = _git("show", "-s", "--format=%cI", old_rev).decode().strip()[:10]
    try:
        lastmod = json.loads(_git("show", "origin/main:data/lastmod_us_recalls.json"))
    except subprocess.CalledProcessError:
        lastmod = {}
    since = (now - timedelta(days=7)).date().isoformat()
    changed = sum(1 for _, d in lastmod.values() if d >= since)
    return old, new, changed, base


def _checks():
    out = []
    for path in ("/", "/new/", "/recalls/", "/latest/", "/ford/f-150/", "/honda/accord/2018/",
                 "/vin/ford.json", "/index.json", "/robots.txt"):
        st, _, _ = _get(SITE + path)
        out.append((path, st, None))
    st, _, h = _get("https://www.carrecalllookup.com/new/?q=1", follow=False)
    loc = h.get("Location") or h.get("location") or ""
    ok = st == 301 and loc == SITE + "/new/?q=1"
    out.append(("www 리다이렉트", 200 if ok else st, None if ok else f"301 → {SITE}/new/?q=1 이어야 함 (받은 값: {loc or '-'})"))
    st, body, _ = _get(SITE + "/sitemap.xml")
    urls = body.count(b"<loc>") if st == 200 else 0
    out.append(("/sitemap.xml", st, None))
    st, body, _ = _get(SITE + "/")
    m = re.search(rb"Data last checked ([A-Z][a-z]{2} \d{1,2}, \d{4})", body)
    updated = datetime.strptime(m.group(1).decode(), "%b %d, %Y").date() if m else None
    return out, urls, updated


def _send(text):
    conf = json.loads((CONF / "telegram.json").read_text())
    data = urllib.parse.urlencode({"chat_id": conf["chat_id"], "text": text,
                                   "disable_web_page_preview": "true"}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{conf['token']}/sendMessage", data=data)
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
        token = (CONF / "github_token").read_text().strip()
        runs = {wf: run_summary(_runs(wf, token), now) for wf in WORKFLOWS}
        old, new, changed, base = _data(now)
        added, removed = diff_items(old, new)
        checks, sitemap_urls, updated = _checks()
        updated_days = (now.date() - updated).days if updated else None
        al = alerts(runs, checks, sitemap_urls, updated_days)
        text = format_report(now, al, runs, checks, added, removed, len(new), sitemap_urls, changed,
                             base_date=base)
    except Exception as e:  # 점검 자체가 깨져도 알 수 있게 짧게라도 보낸다
        text = f"⚠️ carrecalllookup.com 주간 점검을 만들지 못했습니다\n{type(e).__name__}: {e}"
    if "--dry-run" in argv:
        print(text)
    else:
        _send(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
