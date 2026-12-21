import pathlib
import sys
import tempfile
import types
import unittest
from datetime import date
from unittest import mock

import run
from engine import core


class CountFilesTest(unittest.TestCase):
    def test_count_files(self):
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            for rel in ("a/index.html", "b/c/index.html", "sitemap.xml"):
                (d / rel).parent.mkdir(parents=True, exist_ok=True)
                (d / rel).write_text("x")
            self.assertEqual(core.count_files(d), 3)


class HttpBytesTest(unittest.TestCase):
    def test_http_get_bytes_file_url(self):
        with tempfile.TemporaryDirectory() as d:
            f = pathlib.Path(d) / "x.zip"
            f.write_bytes(b"PK\x03\x04x")
            self.assertEqual(core.http_get_bytes(f.as_uri()), b"PK\x03\x04x")


class SnapshotTest(unittest.TestCase):
    def test_snapshot_writes_site_last_run(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "DATA", pathlib.Path(d)):
            core.save_snapshot("x", [{"id": "1"}])
            today = date.today().isoformat()
            self.assertEqual((pathlib.Path(d) / "last_run_x.txt").read_text().strip(), today)
            self.assertEqual((pathlib.Path(d) / "last_run.txt").read_text().strip(), today)


def _fake_site(n_files):
    m = types.ModuleType("engine.sites.fake_nokey")
    m.KEY_ENV = None
    m.REQUIRED = ("id",)
    m.MIN_COUNT = 1

    def fetch(key):
        assert key is None
        return [{"id": "a", "name": "A"}]

    def build(items, out, base_url, coupang, sample=False, extras=None):
        out.mkdir(parents=True, exist_ok=True)
        for i in range(n_files):
            (out / f"f{i}.html").write_text("x")
        return [""]

    m.fetch = fetch
    m.normalize = lambda r: r
    m.build = build
    m.report_notes = lambda items, added: ["note-x"]
    return m


class RunNoKeyTest(unittest.TestCase):
    def _run(self, n_files, max_files=None):
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            patches = [mock.patch.object(core, k, d / k.lower()) for k in ("DIST", "DATA", "OUT")]
            patches.append(mock.patch.dict(sys.modules, {"engine.sites.fake_nokey": _fake_site(n_files)}))
            if max_files is not None:
                patches.append(mock.patch.object(core, "MAX_FILES", max_files))
            for p in patches:
                p.start()
            try:
                code = run.run("fake_nokey")
                report = core.report_path("fake_nokey").read_text("utf-8")
            finally:
                for p in reversed(patches):
                    p.stop()
            return code, report

    def test_run_no_key_ok(self):
        code, report = self._run(2)
        self.assertEqual(code, 0, report)
        self.assertIn("note-x", report)

    def test_run_file_guard(self):
        code, report = self._run(2, max_files=1)
        self.assertEqual(code, 1)
        self.assertIn("Cloudflare", report)


if __name__ == "__main__":
    unittest.main()
