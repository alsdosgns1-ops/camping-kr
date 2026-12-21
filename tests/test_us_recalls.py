import json
import pathlib
import unittest

from engine import core
from engine.sites import us_recalls as site

FIX = pathlib.Path(__file__).parent / "fixtures" / "us_recalls_sample.tsv"


def items():
    return [site.normalize(c) for c in site.load_fixture(FIX)]


def by_id(its, cid):
    return next(i for i in its if i["id"] == cid)


def row(make="HONDA", model="CIVIC", year="2020", kind="V"):
    r = [""] * 29
    r[1], r[2], r[3], r[4], r[10] = "99V999000", make, model, year, kind
    r[27] = r[28] = "No"
    return r


class DataTest(unittest.TestCase):
    def test_scope_ids(self):
        self.assertEqual({i["id"] for i in items()},
                         {"23V283000", "22V346000", "19V060000", "22V013000", "22V781000"})

    def test_flags(self):
        its = items()
        dnd = by_id(its, "23V283000")
        self.assertTrue(dnd["do_not_drive"])
        self.assertFalse(dnd["park_outside"])
        self.assertTrue(by_id(its, "22V346000")["park_outside"])  # 마지막 필드: CRLF가 붙어 있음

    def test_vehicles_exclude_trucks(self):
        it = by_id(items(), "22V013000")
        self.assertFalse([v for v in it["vehicles"] if site.EXCLUDE_RE.search(v[1])])
        self.assertIn(["FORD", "F-450 SD", 2021], it["vehicles"])

    def test_accord_years(self):
        it = by_id(items(), "19V060000")
        accord = {v[2] for v in it["vehicles"] if v[:2] == ["HONDA", "ACCORD"]}
        self.assertEqual(accord, {2015, 2016, 2017})
        self.assertIn(["ACURA", "TLX", 2019], it["vehicles"])  # 같은 리콜에 Acura도 함께

    def test_json_roundtrip(self):
        for it in items():
            self.assertEqual(json.loads(json.dumps(it)), it)

    def test_item_fields(self):
        it = by_id(items(), "23V283000")
        self.assertRegex(it["report_date"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertIsInstance(it["units"], int)
        self.assertTrue(it["defect"] and it["name"] and it["mfr"])

    def test_name_readable(self):
        it = by_id(items(), "22V346000")  # 첫 차종: FORD EXPEDITION
        self.assertTrue(it["name"].startswith("Ford Expedition "), it["name"])
        self.assertTrue(it["name"].endswith(" recall"))

    def test_in_scope_years(self):
        for y in ("9999", "", "2014", "2028"):
            self.assertFalse(site.in_scope(row(year=y), 2027), y)
        self.assertTrue(site.in_scope(row(year="2027"), 2027))

    def test_in_scope_kind_brand_truck(self):
        self.assertFalse(site.in_scope(row(kind="E"), 2027))
        self.assertFalse(site.in_scope(row(make="FOREST RIVER"), 2027))
        self.assertFalse(site.in_scope(row(make="VOLVO", model="VNL"), 2027))
        self.assertFalse(site.in_scope(row(make="FORD", model="F-650 SD"), 2027))
        self.assertTrue(site.in_scope(row(make="FORD", model="F-150"), 2027))

    def test_campaign_without_scope_dropped(self):
        camps = site.group_rows(["\t".join(row(make="VOLVO", model="VNL")) + "\r\n"], 2027)
        self.assertEqual(camps, [])

    def test_validate_passes(self):
        good, dropped = core.validate(items(), None, site.REQUIRED, 1)
        self.assertEqual(dropped, 0)

    def test_report_notes(self):
        dnd = by_id(items(), "23V283000")
        self.assertEqual(site.report_notes([dnd], [dnd]), ["Do Not Drive 신규 1건"])
        self.assertEqual(site.report_notes([dnd], []), [])


if __name__ == "__main__":
    unittest.main()
