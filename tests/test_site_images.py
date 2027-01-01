"""favicon과 공유 미리보기 이미지: 두 사이트의 모든 페이지에 연결되고 파일이 실제로 나가는지."""
import json
import pathlib
import re
import struct
import tempfile
import unittest

from engine.sites import camping_kr, us_recalls

FIX = pathlib.Path(__file__).parent / "fixtures"
ICON_LINKS = ('<link rel="icon" href="/favicon.ico" sizes="48x48">',
              '<link rel="icon" href="/favicon.svg" type="image/svg+xml">',
              '<link rel="apple-touch-icon" href="/apple-touch-icon.png">')


def png_size(b):
    return struct.unpack(">II", b[16:24]) if b[:8] == b"\x89PNG\r\n\x1a\n" else None


class Checks:
    BASE = ""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = pathlib.Path(cls.tmp.name)
        cls.build()
        cls.pages = {str(p.relative_to(cls.out)): p.read_text("utf-8") for p in cls.out.rglob("*.html")}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_icon_files(self):
        ico = (self.out / "favicon.ico").read_bytes()
        kind, n = struct.unpack("<HH", ico[2:6])
        self.assertEqual((kind, [ico[6 + 16 * i] for i in range(n)]), (1, [16, 32, 48]))
        self.assertEqual(png_size((self.out / "apple-touch-icon.png").read_bytes()), (180, 180))
        self.assertIn("<svg", (self.out / "favicon.svg").read_text("utf-8"))

    def test_every_page_links_icons(self):
        self.assertIn("404.html", self.pages)
        for rel, html in self.pages.items():
            for link in ICON_LINKS:
                self.assertEqual(html.split("</head>")[0].count(link), 1, (rel, link))

    def test_share_image_file(self):
        png = (self.out / "assets" / "og.png").read_bytes()
        self.assertEqual(png_size(png), (1200, 630))
        self.assertLess(len(png), 300_000)

    def test_home_uses_site_share_image(self):
        self.assertEqual(re.findall(r'property="og:image" content="([^"]*)"', self.pages["index.html"]),
                         [f"{self.BASE}/assets/og.png"])


class CampingImagesTest(Checks, unittest.TestCase):
    BASE = "https://campingkr.com"

    @classmethod
    def build(cls):
        raw = json.loads((FIX / "camping_sample.json").read_text("utf-8"))
        its = [dict(camping_kr.normalize(r), image="https://example.invalid/p.jpg") for r in raw]
        camping_kr.build(its, cls.out, cls.BASE)


class RecallImagesTest(Checks, unittest.TestCase):
    BASE = "https://carrecalllookup.com"

    @classmethod
    def build(cls):
        its = [us_recalls.normalize(c) for c in us_recalls.load_fixture(FIX / "us_recalls_sample.tsv")]
        us_recalls.build(its, cls.out, cls.BASE, "", sample=False)

    def test_every_page_has_large_share_image(self):
        for rel, html in self.pages.items():
            self.assertEqual(html.count(f'<meta property="og:image" content="{self.BASE}/assets/og.png">'), 1, rel)
            self.assertIn('<meta name="twitter:card" content="summary_large_image">', html, rel)


if __name__ == "__main__":
    unittest.main()
