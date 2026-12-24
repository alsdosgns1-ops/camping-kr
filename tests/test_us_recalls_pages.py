import copy
import json
import pathlib
import re
import tempfile
import unittest
from unittest import mock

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

    def test_every_year_page_has_recall_row(self):
        pages = self.year_pages()
        self.assertGreater(len(pages), 10)
        for p in pages:
            html = p.read_text("utf-8")
            self.assertIn('class="recall', html, p)
            self.assertNotIn('class="card', html, p)

    def test_year_page_answer_first(self):
        html = self.read("honda/accord/2016/index.html")
        self.assertIn("<h1>2016 Honda Accord recalls</h1>", html)
        self.assertIn('class="answer"', html)
        self.assertIn("<strong>1 recall</strong>", html)
        self.assertLess(html.index('class="answer"'), html.index('class="recall'))  # 답이 목록보다 먼저
        self.assertIn('name="vin"', html)

    def test_steps_name_the_page_brand_dealer(self):
        # Acura 리콜은 American Honda가 내지만, Acura 연식 페이지에서는 Acura 대리점으로 안내한다
        html = self.read("acura/mdx/2016/index.html")
        self.assertIn("Call an Acura dealer", html)
        self.assertNotIn("Call a Honda dealer", html)
        self.assertIn("Call a Honda dealer", self.read("honda/accord/2016/index.html"))

    def test_no_double_periods(self):
        for p in self.out.rglob("index.html"):
            self.assertNotRegex(p.read_text("utf-8"), r"[a-z]\.\. ", p)

    def test_privacy_page(self):
        self.assertIn("privacy/", self.rels)
        html = self.read("privacy/index.html")
        self.assertIn("<h1>Privacy policy</h1>", html)
        for must in ("cookies", "vpic.nhtsa.dot.gov", "Cloudflare", "contact@carrecalllookup.com", "Effective"):
            self.assertIn(must, html)

    def test_contact_page(self):
        self.assertIn("contact/", self.rels)
        html = self.read("contact/index.html")
        self.assertIn('href="mailto:contact@carrecalllookup.com"', html)
        self.assertIn("1-888-327-4236", html)   # 내 차 문제는 NHTSA·대리점으로 안내
        self.assertNotIn("gmail", html.lower())   # 개인 메일 주소는 어디에도 없다

    def test_footer_links_privacy_contact(self):
        for rel in ("index.html", "honda/accord/2016/index.html", "recall/23v283000/index.html", "404.html"):
            html = self.read(rel)
            self.assertIn('href="/privacy/"', html, rel)
            self.assertIn('href="/contact/"', html, rel)

    def test_year_chips(self):
        html = self.read("honda/accord/2016/index.html")
        self.assertIn('<a href="/honda/accord/2016/" aria-current="page"', html)
        self.assertIn('href="/honda/accord/2015/"', html)
        self.assertIn('href="/honda/accord/2017/"', html)
        self.assertIn('href="/honda/accord/"', html)  # 모든 연식

    def test_act_now_group(self):
        html = self.read("ford/ranger/2023/index.html")
        self.assertIn("Act now", html)
        self.assertIn("Do not drive", html)
        self.assertIn("says not to drive", html)

    def test_act_now_biggest_first(self):
        # 1대짜리 리콜이 수십만 대짜리보다 앞에 오지 않는다. '다른 리콜'은 그대로 최신 먼저.
        base = next(it for it in items() if it["do_not_drive"])
        small = dict(base, id="26V900000", units=1, report_date="2026-12-01")
        big = dict(base, id="20V100000", units=500000, report_date="2020-01-01")
        for html in (P._grouped([small, big]), self._model_html([small, big])):
            self.assertIn("Act now", html)
            self.assertLess(html.index("/recall/20v100000/"), html.index("/recall/26v900000/"))
        calm = dict(base, do_not_drive=False, park_outside=False, consequence="", remedy="Dealers will fix it, free.")
        old, new = dict(calm, id="20V100000", units=500000), dict(calm, id="26V900000", units=1)
        html = P._grouped([new, old])
        self.assertNotIn("Act now", html)
        self.assertLess(html.index("/recall/26v900000/"), html.index("/recall/20v100000/"))

    def test_do_not_drive_always_first(self):
        # 운행 금지는 대수가 적어도 맨 위, 그 안에서는 대수 순
        base = dict(next(it for it in items() if it["do_not_drive"]), park_outside=False)
        dnd1 = dict(base, id="24V100000", units=2)
        dnd2 = dict(base, id="24V200000", units=900)
        fire = dict(base, id="24V300000", units=700000, do_not_drive=False, consequence="Increases the risk of a fire.")
        for html in (P._grouped([fire, dnd1, dnd2]), self._model_html([fire, dnd1, dnd2])):
            pos = [html.index(f"/recall/{i}/") for i in ("24v200000", "24v100000", "24v300000")]
            self.assertEqual(pos, sorted(pos))

    def test_stats_page(self):
        base = next(it for it in items() if len(it["vehicles"]) >= 1)
        def rec(i, d, u, veh):
            return dict(base, id=i, report_date=d, units=u, vehicles=veh)
        A, B = ["FORD", "EXPLORER", 2020], ["TOYOTA", "CAMRY", 2021]
        its = [rec("26V001000", "2026-02-01", 5, [A]), rec("26V002000", "2026-03-01", 3000000, [A, ["FORD", "EXPLORER", 2021]]),
               rec("26V003000", "2026-03-02", 10, [A, B]),
               rec("25V001000", "2025-03-02", 7, [B]), rec("25V002000", "2025-12-30", 7, [B])]
        with mock.patch.object(P, "STATS_MIN", 1), tempfile.TemporaryDirectory() as d:
            rels = site.build(its, pathlib.Path(d), BASE, "")
            self.assertIn("most-recalled-cars/2026/", rels)
            self.assertNotIn("most-recalled-cars/2025/", rels)
            html = (pathlib.Path(d) / "most-recalled-cars/2026/index.html").read_text("utf-8")
            home = (pathlib.Path(d) / "index.html").read_text("utf-8")
        self.assertIn("<strong>Ford Explorer</strong> has the most recalls of any model in 2026 so far: 3.", html)
        self.assertIn("filed 3 recalls covering 3.0 million vehicles", html)
        self.assertIn("the same period of 2025 had 1 recall covering", html)   # 12월 30일 것은 같은 기간이 아님
        self.assertLess(html.index("/recall/26v002000/"), html.index("/recall/26v001000/"))
        self.assertIn('href="/most-recalled-cars/2026/"', home)
        self.assertNotIn("<!--STATS-->", home)
        self.assertEqual(P._ranks([(9,), (7,), (7,), (3,)]), [1, 2, 2, 4])
        self.assertNotIn("most-recalled-cars/2026/", self.rels)       # 자료가 적으면 만들지 않는다
        self.assertNotIn("most-recalled-cars", self.read("index.html"))

    def _model_html(self, its):
        make = next(iter(P.tree(its).values()))
        return P._model_page(P.Layout(BASE, False, "x"), make, next(iter(make["models"].values())))[1]

    def test_recall_breadcrumb(self):
        # 홈 › 브랜드 › 모델 › 연식 › 리콜. 중간 링크는 모두 실제로 있는 페이지
        n = 0
        for p in self.out.glob("recall/*/index.html"):
            html = p.read_text("utf-8")
            nav = re.search(r"<nav class=crumbs.*?</nav>", html).group(0)
            links = re.findall(r'<a href="(/[^"]*)">', nav)
            self.assertEqual(len(links), 4, p)
            self.assertRegex(links[3], r"^/[^/]+/[^/]+/\d{4}/$")
            self.assertTrue(links[3].startswith(links[2]) and links[2].startswith(links[1]), p)
            for h in links:
                self.assertTrue((self.out / h.lstrip("/") / "index.html").exists(), h)
            self.assertIn(f'href="/recall/{p.parent.name}/"', self.read(links[3].lstrip("/") + "index.html"))
            ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html).group(1))
            self.assertEqual([e["position"] for e in ld["itemListElement"]], [1, 2, 3, 4, 5])
            n += 1
        self.assertEqual(n, len(items()))

    def test_no_safety_risk_pill(self):
        for p in self.out.rglob("*.html"):
            self.assertNotIn("Safety risk", p.read_text("utf-8"), p)

    def test_no_emoji(self):
        emoji = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]")
        for p in self.out.rglob("*.html"):
            self.assertIsNone(emoji.search(p.read_text("utf-8")), p)

    def test_ids_unique_and_headings_in_order(self):
        for p in self.out.rglob("*.html"):
            html = p.read_text("utf-8")
            ids = re.findall(r' id="([^"]+)"', html)
            self.assertEqual(len(ids), len(set(ids)), p)
            levels = [int(x) for x in re.findall(r"<h([1-6])[ >]", html)]
            self.assertEqual(levels.count(1), 1, p)
            for a, b in zip(levels, levels[1:]):
                self.assertLessEqual(b, a + 1, p)

    def test_footer_and_vin(self):
        for p in self.out.rglob("*.html"):
            self.assertIn("not affiliated with NHTSA", p.read_text("utf-8"), p)
        for p in self.year_pages():
            self.assertIn("nhtsa.gov/recalls", p.read_text("utf-8"), p)

    def test_header_search_on_every_page(self):
        for rel in ("index.html", "honda/accord/2016/index.html", "recall/23v283000/index.html"):
            self.assertEqual(self.read(rel).count('role="combobox"'), 1, rel)
        self.assertIn('href="#main"', self.read("honda/accord/2016/index.html"))  # 건너뛰기 링크

    def test_home_guided_picker(self):
        html = self.read("index.html")
        for t in ('id="mk"', 'id="md"', 'id="yr"', "data-picker", "<details", 'class="brand-tiles"'):
            self.assertIn(t, html)

    def test_two_column_pages(self):
        for rel in ("honda/accord/2016/index.html", "recall/23v283000/index.html"):
            html = self.read(rel)
            self.assertIn('class="layout"', html, rel)
            self.assertIn("<aside", html, rel)

    def test_row_structure(self):
        html = self.read("honda/accord/2016/index.html")
        self.assertIn('class="kicker"', html)
        self.assertIn('<dl class="rf">', html)
        # VIN 확인은 접힌 상태로 (휴대폰 첫 화면에 리콜이 보이도록)
        self.assertIn('<details class="vin-box"', html)

    def test_free_wording(self):
        self.assertIn("Repairs are free", self.read("honda/accord/2016/index.html"))

    def test_recall_page(self):
        html = self.read("recall/23v283000/index.html")
        title = re.search(r"<title>([^<]*)</title>", html).group(1)
        self.assertIn("Ford", title)
        self.assertIn("23V-283", title)
        self.assertIn("<h1>The lug nuts on the driver", html)
        self.assertIn('href="tel:18664367332"', html)
        self.assertIn("23S17", html)
        self.assertIn("Ford says not to drive", html)
        self.assertIn("Bought it used?", html)

    def test_recall_page_without_phone(self):
        html = self.read("recall/19v060000/index.html")
        self.assertIn("Call a Honda dealer", html)
        self.assertIn("P3W", html)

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
        self.assertIn('id="nf-hint"', html)          # find.js가 'Did you mean' / 없는 리콜 안내를 넣는 자리
        self.assertIn("data-vin", html)               # VIN 확인으로 바로 이어진다
        self.assertNotIn('og:url', html)

    def test_share_preview_and_short_description(self):
        import re
        for rel in ("index.html", "honda/accord/2016/index.html", "recall/23v283000/index.html"):
            html = self.read(rel)
            self.assertIn('<meta property="og:title"', html)
            self.assertIn('<meta property="og:url" content="https://', html)
            desc = re.search(r'<meta name="description" content="([^"]*)"', html).group(1)
            self.assertLessEqual(len(desc.replace("&#x27;", "'").replace("&amp;", "&")), 161, rel)

    def test_new_this_week_page(self):
        html = self.read("new/index.html")
        self.assertIn("<h1>New Car Recalls in the Last Two Weeks</h1>", html)  # 7일에 5건 미만 → 14일, 제목도 맞춘다
        self.assertIn('href="/recall/23v283000/"', html)       # 가장 최근(2023-04-20)
        self.assertNotIn('href="/recall/22v', html)            # 14일 창 밖
        self.assertIn("Apr 7, 2023", html)                    # 1건뿐이라 14일로 넓힌 창의 시작일
        self.assertIn('href="/recalls/2023/04/"', html)
        self.assertIn("new/", self.rels)

    def test_month_pages(self):
        for it in items():
            y, m = it["report_date"][:4], it["report_date"][5:7]
            html = self.read(f"recalls/{y}/{m}/index.html")
            self.assertIn(f'href="/recall/{it["id"].lower()}/"', html)
            self.assertIn(f"recalls/{y}/{m}/", self.rels)
        html = self.read("recalls/2022/05/index.html")
        self.assertIn("<h1>Car Recalls Filed in May 2022</h1>", html)
        self.assertIn('href="/recalls/2022/01/"', html)  # 이전 달(리콜이 있는 달)
        self.assertIn('href="/recalls/2022/10/"', html)  # 다음 달
        self.assertFalse((self.out / "recalls/2022/02").exists())  # 리콜 없는 달은 만들지 않는다

    def test_month_index(self):
        html = self.read("recalls/index.html")
        self.assertIn("<h1>Car Recalls by Month</h1>", html)
        for href in re.findall(r'href="/(recalls/\d{4}/\d{2}/)"', html):
            self.assertTrue((self.out / href / "index.html").exists(), href)
        self.assertEqual(len(re.findall(r'href="/recalls/\d{4}/\d{2}/"', html)), 5)

    def test_home_links_new_and_months(self):
        html = self.read("index.html")
        self.assertIn('href="/new/"', html)
        self.assertIn('href="/recalls/"', html)

    def test_vin_json_per_make(self):
        d = json.loads(self.read("vin/honda.json"))
        ids = d["y"]["accord"]["2016"]
        self.assertTrue(ids)
        for i in ids:
            head, day, tags = d["r"][i]
            self.assertTrue(head)
            self.assertRegex(day, r"^\d{4}-\d{2}-\d{2}$")
            self.assertIsInstance(tags, list)
        # 연식 페이지와 같은 목록·같은 순서
        html = self.read("honda/accord/2016/index.html")
        on_page = re.findall(r'<h3><a href="/recall/([0-9a-z]+)/"', html)
        self.assertEqual([i.lower() for i in ids], on_page)
        ford = json.loads(self.read("vin/ford.json"))
        self.assertIn("23V283000", ford["r"])
        self.assertNotIn("vin/honda.json", self.rels)  # 사이트맵에는 넣지 않는다

    def test_vin_json_tags(self):
        for p in (self.out / "vin").glob("*.json"):
            for head, day, tags in json.loads(p.read_text("utf-8"))["r"].values():
                self.assertTrue(set(tags) <= {"dnd", "park", "fire", "pending"}, p)

    def test_official_lookup_links(self):
        makes = {m["slug"]: m for m in json.loads(self.read("index.json"))["makes"]}
        self.assertEqual(makes["honda"]["lookup"], "https://mygarage.honda.com/s/recall-search?brand=honda")
        self.assertNotIn("lookup", makes["ford"])  # 확인 못 한 브랜드는 NHTSA만
        for slug, url in P.OFFICIAL_LOOKUP.items():
            self.assertTrue(url.startswith("https://"), slug)

    def test_index_json(self):
        data = json.loads(self.read("index.json"))
        honda = next(m for m in data["makes"] if m["slug"] == "honda")
        accord = next(m for m in honda["models"] if m["slug"] == "accord")
        self.assertEqual(accord["years"], [2015, 2016, 2017])
        self.assertEqual(accord["name"], "Accord")

    def test_home_has_form(self):
        html = self.read("index.html")
        for t in ('id="q"', 'name="vin"', "/assets/find.js", 'href="/honda/"', "Look up recalls for your car"):
            self.assertIn(t, html)

    def test_index_json_counts(self):
        data = json.loads(self.read("index.json"))
        honda = next(m for m in data["makes"] if m["slug"] == "honda")
        accord = next(m for m in honda["models"] if m["slug"] == "accord")
        self.assertEqual(accord["n"], 1)

    def test_siblings(self):
        names = ["F-150", "F-150 HYBRID", "F-150 LIGHTNING BEV", "F-550 SD", "C 300", "C 300 4MATIC", "CLS63",
                 "911", "911 CARRERA", "918 SPYDER", "EXPLORER", "EXPLORER HYBRID", "EXPEDITION", "GT"]
        sib = lambda m: P.siblings(m, names)
        self.assertEqual(sib("F-150"), ["F-150 HYBRID", "F-150 LIGHTNING BEV"])
        self.assertEqual(sib("F-150 HYBRID"), ["F-150", "F-150 LIGHTNING BEV"])
        self.assertEqual(sib("C 300"), ["C 300 4MATIC"])
        self.assertEqual(sib("911"), ["911 CARRERA"])
        self.assertEqual(sib("EXPLORER"), ["EXPLORER HYBRID"])
        self.assertEqual(sib("GT"), [])
        self.assertEqual(sib("F-550 SD"), [])

    def test_assets_versioned(self):
        # 자산이 바뀌면 주소도 바뀌어야 방문자 브라우저 캐시에 옛 파일이 남지 않는다
        html = self.read("index.html")
        self.assertRegex(html, r'/assets/style\.css\?v=[0-9a-f]{8}"')
        self.assertRegex(html, r'/assets/find\.js\?v=[0-9a-f]{8}"')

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


class ThinYearPageTest(unittest.TestCase):
    """리콜이 1~2건뿐인 연식 페이지: 바로 할 일과 가까운 연식의 리콜을 보여 준다."""

    @classmethod
    def setUpClass(cls):
        its = items()
        base = next(it for it in its if it["id"] == "23V283000")  # 2023 Bronco·Ranger, 운행 금지
        def clone(rid, year, head):
            c = copy.deepcopy(base)
            c.update(id=rid, vehicles=[["FORD", "BRONCO", year]], do_not_drive=False,
                     defect=f"Ford Motor Company (Ford) is recalling certain {year} Bronco vehicles. {head}")
            return c
        its += [clone("24V100000", 2024, "The rear camera image may not display."),
                clone("22V100000", 2022, "The seat belt anchor may detach."),
                clone("19V900000", 2019, "Far year recall that should not show.")]
        # 2021 Expedition 은 3건으로 만들어, 넉넉한 페이지에는 덧붙이지 않음을 본다
        exp = next(it for it in its if it["id"] == "22V346000")
        for i in range(2):
            c = copy.deepcopy(exp); c["id"] = f"22V34{7 + i}000"; c["vehicles"] = [["FORD", "EXPEDITION", 2021]]
            its.append(c)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = pathlib.Path(cls.tmp.name)
        site.build(its, cls.out, BASE, "", sample=False)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def read(self, rel):
        return (self.out / rel / "index.html").read_text("utf-8")

    def test_single_recall_page_has_steps(self):
        html = self.read("ford/bronco/2023")
        self.assertIn("What to do now", html)
        self.assertIn("Ford recall number 23S17", html)
        self.assertIn('href="tel:18664367332"', html)
        self.assertIn("Bought it used?", html)
        self.assertLess(html.index('class="recall'), html.index("What to do now"))  # 리콜 다음에

    def test_nearby_years_shown(self):
        html = self.read("ford/bronco/2023")
        self.assertIn("Recalls on nearby model years", html)
        near = html[html.index("Recalls on nearby model years"):]
        self.assertIn("/recall/24v100000/", near)
        self.assertIn("/recall/22v100000/", near)
        self.assertNotIn("/recall/23v283000/", near)   # 이 연식 리콜은 다시 넣지 않는다
        self.assertNotIn("/recall/19v900000/", near)   # 2년 넘게 떨어진 연식은 뺀다
        self.assertIn("10th character", near)          # 연식 확인 방법

    def test_full_pages_unchanged(self):
        html = self.read("ford/expedition/2021")
        self.assertIn("<strong>3 recalls</strong>", html)
        self.assertNotIn("What to do now", html)
        self.assertNotIn("Recalls on nearby model years", html)

    def test_no_nearby_section_when_none(self):
        html = self.read("ford/ranger/2023")  # 다른 연식 리콜이 없는 모델
        self.assertNotIn("Recalls on nearby model years", html)
        self.assertIn("What to do now", html)
