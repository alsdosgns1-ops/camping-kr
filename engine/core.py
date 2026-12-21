"""엔진 공통 기능: HTTP, 검증, 스냅샷, 변경 비교, 페이지 쓰기, 사이트맵, 텔레그램."""
import html
import json
import os
import pathlib
import time
import urllib.parse
import urllib.request
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DIST = ROOT / "dist"
OUT = ROOT / "out"


class ValidationError(Exception):
    """검증 실패: 배포하지 않고 직전 버전을 유지해야 하는 상황."""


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
                raise RuntimeError(f"API 요청 {retries}회 실패 ({type(e).__name__}: {e})") from e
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


def url_of(base_url, rel):
    return base_url.rstrip("/") + "/" + urllib.parse.quote(rel)


def write_sitemap(out_dir, base_url, rels):
    today = date.today().isoformat()
    urls = "".join(
        f"<url><loc>{esc(url_of(base_url, r))}</loc><lastmod>{today}</lastmod></url>\n" for r in rels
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
    urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data, timeout=30)
    return True
