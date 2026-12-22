import importlib.util
import pathlib
import unittest
from datetime import datetime, timezone

_spec = importlib.util.spec_from_file_location(
    "weekly_report", pathlib.Path(__file__).parent.parent / "tools" / "weekly_report.py")
W = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(W)

NOW = datetime(2026, 12, 28, 0, 0, tzinfo=timezone.utc)


def run(conclusion, iso, status="completed"):
    return {"status": status, "conclusion": conclusion, "created_at": iso, "event": "schedule"}


def item(i, date="2026-12-20", dnd=False, park=False, make="FORD", model="F-150", year=2024):
    return {"id": i, "report_date": date, "vehicles": [[make, model, year]], "do_not_drive": dnd,
            "park_outside": park, "mfr": "Ford Motor Company", "component": "ELECTRICAL SYSTEM",
            "defect": "The wiring may short circuit.", "consequence": "A short circuit increases the risk of a fire.",
            "remedy": "Dealers will replace the wiring, free of charge.", "notes": "", "units": 10}


def ok_run():
    return {"ok": 14, "fail": 0, "hours_since_ok": 10, "last": "success"}


def site(name="carrecalllookup.com", **kw):
    s = {"name": name, "workflow": "us_recalls", "checks": [("/", 200, None), ("/sitemap.xml", 200, None)],
         "sitemap_urls": 11000, "min_urls": 10000, "updated_days": 1, "changed_pages": 40, "data": [],
         "data_alerts": [], "build_notes": []}
    s.update(kw)
    return s


class RunSummaryTest(unittest.TestCase):
    def test_counts_and_last_success(self):
        s = W.run_summary([run("success", "2026-12-27T13:30:00Z"), run("failure", "2026-12-27T10:30:00Z"),
                           run("success", "2026-12-22T10:30:00Z"), run("success", "2026-12-10T10:30:00Z")], NOW)
        self.assertEqual((s["ok"], s["fail"]), (2, 1))           # 7일 안의 것만
        self.assertAlmostEqual(s["hours_since_ok"], 10.5)
        self.assertEqual(s["last"], "success")

    def test_no_runs(self):
        s = W.run_summary([], NOW)
        self.assertEqual((s["ok"], s["fail"], s["hours_since_ok"], s["last"]), (0, 0, None, None))


class DiffTest(unittest.TestCase):
    def test_added_removed(self):
        added, removed = W.diff_items([item("A"), item("B")], [item("B"), item("C"), item("D")])
        self.assertEqual([it["id"] for it in added], ["C", "D"])
        self.assertEqual(removed, ["A"])


class BuildNotesTest(unittest.TestCase):
    def test_keeps_failures_drops_retries(self):
        log = ["2026-12-22T11:29:00.1Z ##[group]Run python -m unittest discover -s tests -t .",
               "2026-12-22T11:29:01.1Z fake_nokey 검증 실패 — 배포하지 않고 직전 버전을 유지합니다",  # 테스트 출력
               "2026-12-22T11:29:59.1Z ##[group]Run python run.py $SITE",
               "2026-12-22T11:30:00.1Z 항목 3106건",
               "2026-12-22T11:30:01.1Z API 요청 실패 1/6: TimeoutError — 재시도",
               "2026-12-22T11:30:02.1Z 반려동물 장소 실패: RuntimeError",
               "2026-12-22T11:30:03.1Z 휴양림: 전국휴양림표준데이터 API 미신청 (신청하면 자동으로 켜짐)",
               "2026-12-22T11:30:04.1Z 반려동물 장소 실패: RuntimeError",
               "2026-12-22T11:40:00.1Z ##[group]Run python notify.py failure camping_kr",
               "2026-12-22T11:40:01.1Z urllib.error.URLError: 전송 실패"]
        self.assertEqual(W.build_notes(log), ["반려동물 장소 실패: RuntimeError",
                                              "휴양림: 전국휴양림표준데이터 API 미신청 (신청하면 자동으로 켜짐)"])

    def test_ignores_script_source_lines(self):
        log = ["##[group]Run python run.py $SITE", '2026-12-22T11:30:00.1Z   notes.append(f"반려동물 장소 실패: {e}")']
        self.assertEqual(W.build_notes(log), [])


class CampingDataTest(unittest.TestCase):
    def test_counts_and_alerts(self):
        old = [{"id": "1"}, {"id": "2"}]
        new = [{"id": "2"}, {"id": "3"}, {"id": "4"}]
        lines, al = W.camping_data(old, new, {"forests": [1] * 181, "pets": [1] * 942})
        self.assertIn("캠핑장 3곳 (새로 2곳 · 빠짐 1곳)", lines[0])
        self.assertIn("자연휴양림 181곳", lines[1])
        self.assertIn("반려동물 동반 장소 942곳", lines[1])
        self.assertEqual(al, [])

    def test_missing_extras_alert(self):
        _, al = W.camping_data([], [{"id": "1"}], {"forests": [], "pets": [1] * 50})
        self.assertTrue(any("자연휴양림" in a for a in al))
        self.assertTrue(any("반려동물" in a for a in al))


class AlertsTest(unittest.TestCase):
    def test_all_good(self):
        self.assertEqual(W.alerts({"us_recalls": ok_run()}, [site()]), [])

    def test_problems_name_the_site(self):
        runs = {"us_recalls": dict(ok_run(), hours_since_ok=40, fail=2, last="failure")}
        bad = site(checks=[("/", 200, None), ("/new/", 404, None), ("www 리다이렉트", 301, "301 → …")],
                   sitemap_urls=50, updated_days=3, data_alerts=["자연휴양림 0곳"],
                   build_notes=["반려동물 장소 실패: RuntimeError"], name="campingkr.com")
        a = W.alerts(runs, [bad])
        text = "\n".join(a)
        self.assertIn("us_recalls", text)
        self.assertIn("40시간", text)
        self.assertIn("campingkr.com /new/: HTTP 404", text)
        self.assertIn("www", text)
        self.assertIn("사이트맵", text)
        self.assertIn("3일", text)
        self.assertIn("자연휴양림 0곳", text)
        self.assertIn("반려동물 장소 실패", text)
        self.assertEqual(len(a), 7)


class FormatTest(unittest.TestCase):
    def test_report_text(self):
        runs = {"us_recalls": ok_run(), "camping_kr": ok_run()}
        added = [item("26V900000", dnd=True), item("26V901000", make="HONDA", model="CIVIC")]
        recalls = site(data=["새 리콜 2건 · 빠진 리콜 0건 · 전체 4,150건"], sitemap_urls=11330, changed_pages=42)
        camping = site(name="campingkr.com", workflow="camping_kr", data=["캠핑장 3,106곳 (새로 0곳 · 빠짐 0곳)"],
                       sitemap_urls=3675, changed_pages=12)
        text = W.format_report(NOW, [], runs, [recalls, camping], added)
        self.assertTrue(text.startswith("✅ 주간 점검 · 12/21~12/27"))
        self.assertIn("🚗 carrecalllookup.com", text)
        self.assertIn("🏕 campingkr.com", text)
        self.assertIn("캠핑장 3,106곳", text)
        self.assertIn("새 리콜 2건", text)
        self.assertIn("운행 금지", text)
        self.assertIn("2024 Ford F-150", text)
        self.assertIn("11,330", text)
        self.assertIn("3,675", text)
        self.assertIn("빌드 성공 14 · 실패 0", text)
        self.assertLess(text.index("carrecalllookup"), text.index("campingkr"))
        self.assertLessEqual(len(text), 4000)

    def test_report_with_alerts_first(self):
        text = W.format_report(NOW, ["배포 실패"], {}, [], [])
        self.assertTrue(text.startswith("⚠️"))
        self.assertIn("배포 실패", "\n\n".join(text.split("\n\n")[:2]))

    def test_long_list_trimmed(self):
        added = [item(f"26V{n:03d}000") for n in range(300)]
        text = W.format_report(NOW, [], {}, [], added)
        self.assertLessEqual(len(text), 4000)
        self.assertIn("외 ", text)


class SnapshotSinceTest(unittest.TestCase):
    def test_since_label(self):
        self.assertEqual(W.since_label(NOW, "2026-12-22"), " (12/22 스냅샷 대비)")
        self.assertEqual(W.since_label(NOW, "2026-12-21"), "")


if __name__ == "__main__":
    unittest.main()
