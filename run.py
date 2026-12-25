"""사이트 하나를 수집 → 검증 → 빌드한다.

    python run.py camping_kr                  # 실제 API (DATA_GO_KR_KEY 필요)
    python run.py camping_kr --sample FILE    # 샘플 데이터로 빌드 (스냅샷 저장 안 함, noindex)

검증에 실패하면 exit 1 → 워크플로가 배포를 건너뛰어 직전 버전이 그대로 남는다.
원본 서버가 응답하지 않을 때만, USE_SNAPSHOT_IF_DOWN 사이트는 마지막 스냅샷으로 빌드해 배포한다.
결과 요약은 out/report_<site>.txt 에 쓰고, notify.py 가 텔레그램으로 보낸다.
"""
import argparse
import importlib
import os
import shutil
import sys
import traceback
from datetime import date

from engine import core


OLD_DATA = "⚠️ 이전 데이터 사용"   # notify.py가 이 글자를 보고 제목을 바꾼다
STALE_MARK = "🚨"                 # 이 글자로 시작하는 줄은 notify.py가 따로 한 번 더 보낸다
STALE_DAYS = 3


def old_data_notes(site_name, day):
    age = (date.today() - day).days
    notes = [f"{OLD_DATA}: 원본 서버가 응답하지 않아 {day}에 받은 데이터로 만들었습니다. 다음 자동 실행 때 새로 받습니다."]
    if age >= STALE_DAYS:
        notes.append(f"{STALE_MARK} {site_name}: {age}일째 새 데이터를 받지 못했습니다 (마지막 {day}). 확인이 필요합니다.")
    return notes


def _snapshot_day(site, site_name):
    """대신 쓸 스냅샷이 있으면 받은 날짜, 없거나 쓰지 않는 사이트면 None."""
    if not getattr(site, "USE_SNAPSHOT_IF_DOWN", False) or not core.load_snapshot(site_name):
        return None
    return core.snapshot_date(site_name)


def key_expiry_note():
    exp = os.environ.get("API_KEY_EXPIRES")  # 예: 2028-11-30
    if not exp:
        return ""
    left = (date.fromisoformat(exp) - date.today()).days
    return f"\n⚠️ API 키 만료 {left}일 전 ({exp}) — 공공데이터포털에서 연장하세요" if left <= 30 else ""


def run(site_name, sample=None):
    site = importlib.import_module(f"engine.sites.{site_name}")
    base_url = os.environ.get("SITE_URL", "https://example.pages.dev")
    old_day = None  # 이전 데이터로 빌드하면 그 데이터를 받은 날짜
    try:
        key = None if sample or site.KEY_ENV is None else os.environ.get(site.KEY_ENV)
        if not sample and site.KEY_ENV and not key:
            raise core.ValidationError(f"환경변수 {site.KEY_ENV} 가 없습니다")
        try:
            raw = site.load_fixture(sample) if sample else site.fetch(key)  # 공개 데이터(예: NHTSA)는 key가 None
        except core.SourceDown as e:
            old_day = _snapshot_day(site, site_name)
            if old_day is None:
                raise
            print(f"{e} → {old_day} 스냅샷으로 빌드합니다", flush=True)
        prev = None if sample else core.load_snapshot(site_name)
        items = prev if old_day else [site.normalize(r) for r in raw]
        items, dropped = core.validate(items, prev, site.REQUIRED, 1 if sample else site.MIN_COUNT)
        added, removed, changed = core.diff(prev or [], items)

        # 부가 데이터(사진 갤러리, 날씨): 실패해도 빌드는 계속한다
        extras, notes = ({}, [])
        if hasattr(site, "extras"):
            extras, notes = site.extras(key, items)

        if old_day:
            extras["_data_date"] = old_day.isoformat()

        out = core.DIST / site_name
        shutil.rmtree(out, ignore_errors=True)
        rels = site.build(items, out, base_url, os.environ.get("COUPANG_URL", ""), sample=bool(sample), extras=extras)
        # 실제 운영 빌드만 페이지별 수정일을 기억한다 (data/ 아래, CI가 함께 커밋)
        core.write_sitemap(out, base_url, rels,
                           state_path=None if sample else core.DATA / f"lastmod_{site_name}.json")
        n_files = core.count_files(out)
        if n_files > core.MAX_FILES:
            raise core.ValidationError(f"파일 {n_files}개 > {core.MAX_FILES} (Cloudflare 한도)")
        # 이전 데이터로 만든 날은 실행 기록을 남기지 않는다 → 06시 재시도가 새 데이터를 다시 받아 본다
        if not sample and not old_day:
            core.save_snapshot(site_name, items)

        report = (f"{site_name} 빌드 성공\n항목 {len(items)}건 (필드 누락 제외 {dropped}건)\n"
                  f"페이지 {len(rels)}개\n변경: 신규 {len(added)} · 삭제 {len(removed)} · 수정 {len(changed)}")
        if hasattr(site, "report_notes"):
            notes = list(notes) + site.report_notes(items, added)
        if old_day:
            notes = old_data_notes(site_name, old_day) + list(notes)
        if notes:
            report += "\n" + "\n".join(notes)
        if added[:5]:
            report += "\n신규: " + ", ".join(a["name"] for a in added[:5])
        code = 0
    except core.ValidationError as e:
        report, code = f"{site_name} 검증 실패 — 배포하지 않고 직전 버전을 유지합니다\n{e}", 1
    except Exception:
        report, code = f"{site_name} 오류 — 배포하지 않습니다\n{traceback.format_exc()[-1500:]}", 1

    report += key_expiry_note()
    core.OUT.mkdir(exist_ok=True)
    core.report_path(site_name).write_text(report, "utf-8")
    print(report)
    return code


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("site")
    ap.add_argument("--sample", help="샘플 JSON 경로 (API 원본 형식의 배열)")
    a = ap.parse_args()
    sys.exit(run(a.site, a.sample))
