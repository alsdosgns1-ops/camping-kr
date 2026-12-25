"""워크플로 마지막 단계: 결과를 텔레그램으로 보낸다.

    python notify.py <job.status> <site>
"""
import sys

from engine import core
from run import OLD_DATA, STALE_MARK


def messages(status, site, report):
    """보낼 메시지 목록. 오래된 데이터 경고는 묻히지 않게 따로 보낸다."""
    lines = report.split("\n")
    stale = [x for x in lines if x.startswith(STALE_MARK)]
    report = "\n".join(x for x in lines if not x.startswith(STALE_MARK))
    if status == "success":
        head = f"⚠️ {site} 이전 데이터로 배포함" if OLD_DATA in report else f"✅ {site} 배포 완료"
    elif "빌드 성공" in report:
        head = f"❌ {site} 배포/커밋 단계 실패 (빌드는 성공)"
    else:
        head = f"❌ {site} 실패"
    return [head + "\n" + report] + stale


if __name__ == "__main__":
    status, site = sys.argv[1], sys.argv[2]
    p = core.report_path(site)
    report = p.read_text("utf-8") if p.exists() else "리포트 없음 (빌드 전 단계에서 실패)"
    for text in messages(status, site, report):
        core.telegram(text)
