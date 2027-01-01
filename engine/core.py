"""엔진 공통 기능: HTTP, 검증, 스냅샷, 변경 비교, 페이지 쓰기, 사이트맵, 텔레그램."""
import hashlib
import html
import http.client
import json
import os
import pathlib
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DIST = ROOT / "dist"
OUT = ROOT / "out"


class ValidationError(Exception):
    """검증 실패: 배포하지 않고 직전 버전을 유지해야 하는 상황."""


class SourceDown(RuntimeError):
    """원본 서버가 끝내 응답하지 않음 (시간 초과, 연결 끊김, 5xx). 키 거절·형식 오류는 여기에 들지 않는다."""


def _is_down(e):
    if isinstance(e, urllib.error.HTTPError):
        return e.code >= 500
    return isinstance(e, (OSError, http.client.HTTPException))  # URLError, TimeoutError도 OSError


def esc(s):
    return html.escape(str(s if s is not None else ""), quote=True)


def http_get_json(url, retries=6, timeout=60):
    """공공데이터포털은 해외(GitHub 러너)에서 가끔 응답이 수 분씩 멈춘다 → 넉넉히 재시도.
    최악의 경우 약 8분 (6회 × 60초 + 대기 150초), 워크플로 제한 20분 안."""
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "site-engine/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            if attempt == retries - 1:
                err = SourceDown if _is_down(e) else RuntimeError
                raise err(f"API 요청 {retries}회 실패 ({type(e).__name__}: {e})") from e
            print(f"API 요청 실패 {attempt + 1}/{retries}: {type(e).__name__}: {e} — 재시도", flush=True)
            time.sleep(10 * (attempt + 1))


def http_get_bytes(url, retries=6, timeout=120):
    """zip 같은 바이너리 다운로드. 재시도 정책은 http_get_json과 같다."""
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "site-engine/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:
            if attempt == retries - 1:
                raise RuntimeError(f"다운로드 {retries}회 실패 ({type(e).__name__}: {e})") from e
            print(f"다운로드 실패 {attempt + 1}/{retries}: {type(e).__name__}: {e} — 재시도", flush=True)
            time.sleep(10 * (attempt + 1))


# Cloudflare Pages 무료 플랜은 사이트당 파일 2만 개까지 → 여유를 두고 막는다
MAX_FILES = 19000


def count_files(out_dir):
    return sum(1 for p in pathlib.Path(out_dir).rglob("*") if p.is_file())


def validate(items, prev, required, min_count, max_change=0.3, max_drop=0.1):
    """필수 필드가 빠진 항목은 버리고, 건수가 비정상이면 ValidationError."""
    good = [it for it in items if all(it.get(k) for k in required)]
    dropped = len(items) - len(good)
    if not items or dropped / len(items) > max_drop:
        raise ValidationError(f"필수 필드 누락 {dropped}/{len(items)}건 — API 형식 변경 의심")
    if len(good) < min_count:
        raise ValidationError(f"건수 {len(good)}건 < 최소 {min_count}건")
    if prev:
        change = abs(len(good) - len(prev)) / len(prev)
        if change > max_change:
            raise ValidationError(f"건수 급변 {len(prev)} → {len(good)} ({change:.0%})")
    return good, dropped


def diff(prev, cur):
    p = {it["id"]: it for it in prev}
    c = {it["id"]: it for it in cur}
    added = [c[k] for k in c.keys() - p.keys()]
    removed = [p[k] for k in p.keys() - c.keys()]
    changed = [c[k] for k in c.keys() & p.keys() if c[k] != p[k]]
    return added, removed, changed


def load_snapshot(site):
    p = DATA / f"{site}.json"
    return json.loads(p.read_text("utf-8")) if p.exists() else None


def snapshot_date(site):
    """마지막 스냅샷을 원본에서 받은 날짜. 기록이 없으면 None."""
    try:
        return date.fromisoformat((DATA / f"last_run_{site}.txt").read_text("utf-8").strip())
    except (OSError, ValueError):
        return None


def save_snapshot(site, items):
    DATA.mkdir(exist_ok=True)
    items = sorted(items, key=lambda it: it["id"])
    (DATA / f"{site}.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), "utf-8")
    # 매일 바뀌는 파일 → 커밋이 생겨 GitHub 60일 비활성 규칙을 피한다
    (DATA / "last_run.txt").write_text(date.today().isoformat() + "\n", "utf-8")
    # 사이트별 실행 기록: 워크플로의 재시도 판단용 (여러 사이트가 같은 저장소를 쓴다)
    (DATA / f"last_run_{site}.txt").write_text(date.today().isoformat() + "\n", "utf-8")


def write_page(out_dir, rel, content):
    """rel은 'region/seoul/' 같은 URL 경로. 폴더/index.html로 쓴다."""
    path = out_dir / rel / "index.html" if rel.endswith("/") or rel == "" else out_dir / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, "utf-8")


# <site>_root 폴더의 아이콘. 구글 검색 결과와 브라우저 탭, 아이폰 홈 화면에 쓰인다 (원본 favicon.svg, tools/make_images.py)
ICON_LINKS = ('<link rel="icon" href="/favicon.ico" sizes="48x48">'
              '<link rel="icon" href="/favicon.svg" type="image/svg+xml">'
              '<link rel="apple-touch-icon" href="/apple-touch-icon.png">')


def url_of(base_url, rel):
    return base_url.rstrip("/") + "/" + urllib.parse.quote(rel)


def _page_fingerprint(out_dir, rel):
    """페이지 본문의 지문. 매일 바뀌는 바닥글(갱신 날짜)과 head(자산 버전)는 뺀다."""
    path = out_dir / rel / "index.html" if rel.endswith("/") or rel == "" else out_dir / rel
    try:
        html = path.read_text("utf-8")
    except OSError:
        return ""
    start = html.find("<body")
    end = html.find("<footer", max(start, 0))
    title = html[html.find("<title>"):html.find("</title>")] if "<title>" in html else ""
    body = html[max(start, 0):end if end >= 0 else len(html)]
    return hashlib.sha256((title + body).encode()).hexdigest()[:16]


def write_sitemap(out_dir, base_url, rels, state_path=None, today=None):
    """state_path가 있으면 페이지별 (지문, 날짜)를 기억해 본문이 바뀐 날만 lastmod를 바꾼다."""
    today = today or date.today().isoformat()
    out_dir = pathlib.Path(out_dir)
    lastmod = {r: today for r in rels}
    if state_path is not None:
        state_path = pathlib.Path(state_path)
        try:
            old = json.loads(state_path.read_text("utf-8"))
        except (OSError, ValueError):
            old = {}
        new = {}
        for r in rels:
            fp = _page_fingerprint(out_dir, r)
            prev = old.get(r)
            day = prev[1] if prev and prev[0] == fp else today
            new[r] = [fp, day]
            lastmod[r] = day
        state_path.parent.mkdir(parents=True, exist_ok=True)
        # 한 줄에 한 페이지: 매일 커밋되는 변경분이 작게 남도록
        state_path.write_text(
            "{\n" + ",\n".join(f"{json.dumps(r)}:{json.dumps(v)}" for r, v in sorted(new.items())) + "\n}\n",
            "utf-8")
    urls = "".join(
        f"<url><loc>{esc(url_of(base_url, r))}</loc><lastmod>{lastmod[r]}</lastmod></url>\n" for r in rels
    )
    (out_dir / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + urls + "</urlset>\n",
        "utf-8",
    )
    (out_dir / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nSitemap: {base_url.rstrip('/')}/sitemap.xml\n", "utf-8"
    )


def report_path(site):
    return OUT / f"report_{site}.txt"


def telegram(text):
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (token and chat):
        print("[telegram] 토큰 없음 — 전송 생략\n" + text)
        return False
    data = urllib.parse.urlencode({"chat_id": chat, "text": text[:4000]}).encode()
    for attempt in range(3):  # 연결이 가끔 끊긴다 (2026-12-22 두 번) → 알림 실패로 워크플로 전체가 실패하지 않게
        try:
            urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data, timeout=30)
            return True
        except (urllib.error.URLError, OSError):
            if attempt == 2:
                raise
            time.sleep(15)
