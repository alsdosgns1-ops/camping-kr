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


class AlertsTest(unittest.TestCase):
    def ok_inputs(self):
        runs = {"us_recalls": {"ok": 14, "fail": 0, "hours_since_ok": 10, "last": "success"},
                "camping_kr": {"ok": 7, "fail": 0, "hours_since_ok": 20, "last": "success"}}
        checks = [("/", 200, None), ("/sitemap.xml", 200, None)]
        return runs, checks

    def test_all_good(self):
        runs, checks = self.ok_inputs()
        self.assertEqual(W.alerts(runs, checks, sitemap_urls=11000, updated_days=1), [])

    def test_problems(self):
        runs, checks = self.ok_inputs()
        runs["us_recalls"].update(hours_since_ok=40, fail=2, last="failure")
        checks.append(("/new/", 404, None))
        checks.append(("www 리다이렉트", 200, "301이어야 함"))
        a = W.alerts(runs, checks, sitemap_urls=50, updated_days=3)
        text = "\n".join(a)
        self.assertIn("us_recalls", text)
        self.assertIn("40시간", text)
        self.assertIn("/new/", text)
        self.assertIn("www", text)
        self.assertIn("사이트맵", text)
        self.assertIn("3일", text)
        self.assertEqual(len(a), 5)


class FormatTest(unittest.TestCase):
    def test_report_text(self):
        runs = {"us_recalls": {"ok": 14, "fail": 0, "hours_since_ok": 10, "last": "success"}}
        added = [item("26V900000", dnd=True), item("26V901000", make="HONDA", model="CIVIC")]
        text = W.format_report(NOW, [], runs, [("/", 200, None)], added, removed=[], total=4150,
                               sitemap_urls=11330, changed_pages=42)
        self.assertTrue(text.startswith("✅"))
        self.assertIn("carrecalllookup.com 주간 점검", text)
        self.assertIn("새 리콜 2건", text)
        self.assertIn("운행 금지", text)
        self.assertIn("2024 Ford F-150", text)
        self.assertIn("11,330", text)
        self.assertIn("42", text)
        self.assertLessEqual(len(text), 4000)

    def test_report_with_alerts_first(self):
        text = W.format_report(NOW, ["배포 실패"], {}, [], [], [], 0, 0, 0)
        self.assertTrue(text.startswith("⚠️"))
        self.assertIn("배포 실패", text.split("\n\n")[0] + text.split("\n\n")[1])

    def test_base_date_shown_when_not_a_week_ago(self):
        text = W.format_report(NOW, [], {}, [], [], [], 0, 0, 0, base_date="2026-12-22")
        self.assertIn("새 리콜 0건 (12/22 스냅샷 대비)", text)
        text = W.format_report(NOW, [], {}, [], [], [], 0, 0, 0, base_date="2026-12-21")
        self.assertNotIn("스냅샷 대비", text)

    def test_long_list_trimmed(self):
        added = [item(f"26V{n:03d}000") for n in range(300)]
        text = W.format_report(NOW, [], {}, [], added, [], 0, 0, 0)
        self.assertLessEqual(len(text), 4000)
        self.assertIn("외 ", text)


if __name__ == "__main__":
    unittest.main()
