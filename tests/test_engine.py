import json
import pathlib
import tempfile
import unittest

from engine import core
from engine.sites import camping_kr as site

FIX = pathlib.Path(__file__).parent / "fixtures" / "camping_sample.json"


def items():
    return [site.normalize(r) for r in json.loads(FIX.read_text("utf-8"))]


class ValidateTest(unittest.TestCase):
    def test_ok(self):
        good, dropped = core.validate(items(), None, site.REQUIRED, 10)
        self.assertEqual((len(good), dropped), (45, 0))

    def test_drops_few_missing(self):
        its = items()
        its[0]["addr"] = ""
        good, dropped = core.validate(its, None, site.REQUIRED, 10)
        self.assertEqual((len(good), dropped), (44, 1))

    def test_format_change_fails(self):  # 필드명이 바뀌어 대부분 비면 실패
        its = items()
        for it in its[:10]:
            it["name"] = ""
        with self.assertRaises(core.ValidationError):
            core.validate(its, None, site.REQUIRED, 10)

    def test_count_jump_fails(self):
        with self.assertRaises(core.ValidationError):
            core.validate(items()[:30], items(), site.REQUIRED, 10)

    def test_min_count(self):
        with self.assertRaises(core.ValidationError):
            core.validate(items(), None, site.REQUIRED, 500)


class DiffTest(unittest.TestCase):
    def test_diff(self):
        prev, cur = items(), items()
        cur[0]["tel"] = "x"
        removed = cur.pop()
        a, r, c = core.diff(prev, cur)
        self.assertEqual((len(a), [x["id"] for x in r], len(c)), (0, [removed["id"]], 1))


class BuildTest(unittest.TestCase):
    def test_build(self):
        with tempfile.TemporaryDirectory() as d:
            out = pathlib.Path(d)
            its = items()
            rels = site.build(its, out, "https://x.pages.dev", coupang_url="https://link.coupang.com/a/x")
            core.write_sitemap(out, "https://x.pages.dev", rels)
            self.assertTrue((out / "index.html").exists())
            for it in its:  # 모든 캠핑장 상세 페이지
                self.assertTrue((out / "camp" / it["id"] / "index.html").exists())
            self.assertTrue((out / "region" / "gyeonggi" / "가평군" / "index.html").exists())
            # 3곳 미만 조건 페이지는 만들지 않는다 (빈 페이지 금지)
            for rel in rels:
                self.assertTrue((out / rel / "index.html").exists() if rel.endswith("/") or not rel else True)
            home = (out / "index.html").read_text("utf-8")
            self.assertIn("쿠팡 파트너스 활동의 일환", home)
            self.assertIn("전국 캠핑장 <em>45곳</em>", home)
            sm = (out / "sitemap.xml").read_text("utf-8")
            self.assertEqual(sm.count("<url>"), len(rels))
            self.assertIn("%EA%B0%80%ED%8F%89%EA%B5%B0", sm)  # 가평군, URL 인코딩

    def test_escape(self):
        its = items()
        its[0]["name"] = "<script>x</script>"
        with tempfile.TemporaryDirectory() as d:
            site.build(its, pathlib.Path(d), "https://x.pages.dev")
            html = (pathlib.Path(d) / "camp" / its[0]["id"] / "index.html").read_text("utf-8")
            self.assertNotIn("<script>x", html)

    def test_no_affiliate_without_url(self):
        with tempfile.TemporaryDirectory() as d:
            site.build(items(), pathlib.Path(d), "https://x.pages.dev")
            self.assertNotIn("쿠팡", (pathlib.Path(d) / "index.html").read_text("utf-8"))

    def test_old_and_new_do_names_merge(self):  # 실제 API: "강원도"와 "강원특별자치도"가 섞여 옴
        raw = json.loads(FIX.read_text("utf-8"))
        gw = [r for r in raw if r["doNm"] in ("강원도", "강원특별자치도")]
        for i, r in enumerate(gw):
            r["doNm"] = "강원도" if i % 2 else "강원특별자치도"
        its = [site.normalize(r) for r in raw]
        with tempfile.TemporaryDirectory() as d:
            rels = site.build(its, pathlib.Path(d), "https://x.pages.dev")
        self.assertEqual(len(rels), len(set(rels)))  # 같은 주소에 두 번 쓰지 않는다
        self.assertEqual({c["do"] for c in its if "강원" in c["do"]}, {"강원특별자치도"})


class NormalizeTest(unittest.TestCase):
    def test_bad_coords(self):
        c = site.normalize({"contentId": 1, "facltNm": "a", "mapX": "", "mapY": None})
        self.assertEqual((c["id"], c["lat"], c["lng"]), ("1", None, None))

    def test_tel_trailing_hyphen(self):
        self.assertEqual(site.normalize({"tel": "1522-1861-"})["tel"], "1522-1861")


if __name__ == "__main__":
    unittest.main()
