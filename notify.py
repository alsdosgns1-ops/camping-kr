"""워크플로 마지막 단계: 결과를 텔레그램으로 보낸다.

    python notify.py <job.status> <site>
"""
import sys

from engine import core

status, site = sys.argv[1], sys.argv[2]
p = core.report_path(site)
report = p.read_text("utf-8") if p.exists() else "리포트 없음 (빌드 전 단계에서 실패)"
if status == "success":
    head = f"✅ {site} 배포 완료"
elif "빌드 성공" in report:
    head = f"❌ {site} 배포/커밋 단계 실패 (빌드는 성공)"
else:
    head = f"❌ {site} 실패"
core.telegram(head + "\n" + report)
