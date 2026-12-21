import copy
import json
import pathlib
import re
import tempfile
import unittest

from engine.sites import us_recalls as site
from engine.sites import us_recalls_pages as P

FIX = pathlib.Path(__file__).parent / "fixtures" / "us_recalls_sample.tsv"
BASE = "https://carrecalllookup.com"


def items():
    return [site.normalize(c) for c in site.load_fixture(FIX)]


class PagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = pathlib.Path(cls.tmp.name)
        cls.rels = site.build(items(), cls.out, BASE, "", sample=False)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def read(self, rel):
        return (self.out / rel).read_text("utf-8")

    def year_pages(self):
        return [p for p in self.out.glob("*/*/*/index.html") if re.fullmatch(r"\d{4}", p.parent.name)]

    def test_pages_exist(self):
        for rel in ("honda/accord/2016/index.html", "ford/ranger/2023/index.html",
                    "recall/23v283000/index.html", "do-not-drive/index.html", "park-outside/index.html",
                    "latest/index.html", "about/index.html", "index.json", "assets/style.css",
                    "honda/index.html", "honda/accord/index.html"):
            self.assertTrue((self.out / rel).exists(), rel)
        self.assertFalse((self.out / "ford/f-650").exists())

    def test_every_year_page_has_card(self):
        pages = self.year_pages()
        self.assertGreater(len(pages), 10)
        for p in pages:
            self.assertIn('class="card', p.read_text("utf-8"), p)

    def test_year_page_heading(self):
        html = self.read("honda/accord/2016/index.html")
        self.assertIn("<h1>2016 Honda Accord Recalls</h1>", html)
        self.assertIn("1 recall on file", html)
        self.assertIn("2015", html)  # 이웃 연식
        self.assertIn("2017", html)

    def test_no_empty_neighbours(self):
        html = self.read("ford/ranger/2023/index.html")  # 이웃 연식 없음
        self.assertNotIn("Other years:  ·", html)
        self.assertIn("all Ranger years", html)

    def test_dnd_badge(self):
        self.assertIn("Do not drive", self.read("ford/ranger/2023/index.html"))

    def test_footer_and_vin(self):
        for p in self.out.rglob("*.html"):
            self.assertIn("Not affiliated with NHTSA", p.read_text("utf-8"), p)
        for p in self.year_pages():
            self.assertIn("nhtsa.gov/recalls", p.read_text("utf-8"), p)

    def test_canonical(self):
        self.assertIn(f'<link rel="canonical" href="{BASE}/honda/accord/2016/">',
                      self.read("honda/accord/2016/index.html"))

    def test_rels_match_files(self):
        self.assertEqual(len(self.rels), len(list(self.out.rglob("index.html"))))
        self.assertIn("", self.rels)
        self.assertIn("honda/accord/2016/", self.rels)

    def test_not_found_page(self):
        # 404.html이 없으면 Cloudflare Pages가 없는 주소에 홈을 200으로 돌려준다(중복 페이지)
        html = self.read("404.html")
        self.assertIn('<meta name="robots" content="noindex">', html)
        self.assertNotIn('rel="canonical"', html)
        self.assertIn('href="/"', html)
        self.assertNotIn("404.html", self.rels)  # 사이트맵에 넣지 않는다

    def test_index_json(self):
        data = json.loads(self.read("index.json"))
        honda = next(m for m in data["makes"] if m["slug"] == "honda")
        accord = next(m for m in honda["models"] if m["slug"] == "accord")
        self.assertEqual(accord["years"], [2015, 2016, 2017])
        self.assertEqual(accord["name"], "Accord")

    def test_home_has_form(self):
        html = self.read("index.html")
        for s in ('id="find"', 'name="vin"', "/assets/find.js", 'href="/honda/"'):
            self.assertIn(s, html)

    def test_find_js_copied(self):
        self.assertIn("vpic.nhtsa.dot.gov", self.read("assets/find.js"))


class EdgeTest(unittest.TestCase):
    def build(self, its, sample=False):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = pathlib.Path(tmp.name)
        site.build(its, out, BASE, "", sample=sample)
        return out

    def test_escape(self):
        its = items()
        its[0] = copy.deepcopy(its[0])
        its[0]["defect"] = 'Bolt <b>&</b> "x".'
        out = self.build(its)
        html = (out / "recall" / its[0]["id"].lower() / "index.html").read_text("utf-8")
        self.assertIn("&lt;b&gt;", html)
        self.assertNotIn("<b>&</b>", html)

    def test_slug_merge(self):
        base = items()[0]
        a, b = copy.deepcopy(base), copy.deepcopy(base)
        a["id"], a["vehicles"] = "20V001000", [["FORD", "F-150", 2020]]
        b["id"], b["vehicles"] = "20V002000", [["FORD", "F150", 2020]]
        tree = P.tree([a, b])
        self.assertEqual(list(tree["ford"]["models"]), ["f-150"])
        self.assertEqual(len(tree["ford"]["models"]["f-150"]["years"][2020]), 2)
        out = self.build([a, b])
        html = (out / "ford/f-150/2020/index.html").read_text("utf-8")
        self.assertIn("20v001000", html)
        self.assertIn("20v002000", html)

    def test_model_slug_ignores_counts(self):
        base = items()[0]

        def mk(cid, model, years):
            it = copy.deepcopy(base)
            it["id"], it["vehicles"] = cid, [["MERCEDES-BENZ", model, y] for y in years]
            return it

        a = P.tree([mk("20V001000", "GLE400", [2019, 2020, 2021]), mk("20V002000", "GLE 400", [2020])])
        b = P.tree([mk("20V001000", "GLE400", [2020]), mk("20V002000", "GLE 400", [2019, 2020, 2021])])
        self.assertEqual(list(a["mercedes-benz"]["models"]), ["gle-400"])
        self.assertEqual(list(b["mercedes-benz"]["models"]), ["gle-400"])

    def test_sample_noindex(self):
        out = self.build(items(), sample=True)
        self.assertIn("noindex", (out / "index.html").read_text("utf-8"))


if __name__ == "__main__":
    unittest.main()
