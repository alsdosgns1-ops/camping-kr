import io
import pathlib
import sys
import tempfile
import types
import unittest
import urllib.error
from datetime import date, timedelta
from unittest import mock

import notify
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


class SourceDownTest(unittest.TestCase):
    """서버가 응답하지 않는 것(SourceDown)과 키·형식 오류를 구분한다."""

    def _get(self, **kw):
        with mock.patch("urllib.request.urlopen", **kw):
            core.http_get_json("https://x.invalid/", retries=1)

    def test_timeout_is_source_down(self):
        with self.assertRaises(core.SourceDown):
            self._get(side_effect=TimeoutError("timed out"))

    def test_server_error_is_source_down(self):
        with self.assertRaises(core.SourceDown):
            self._get(side_effect=urllib.error.HTTPError("u", 503, "busy", {}, None))

    def test_rejected_key_is_not_source_down(self):
        with self.assertRaises(RuntimeError) as cm:
            self._get(side_effect=urllib.error.HTTPError("u", 403, "Forbidden", {}, None))
        self.assertNotIsInstance(cm.exception, core.SourceDown)

    def test_broken_json_is_not_source_down(self):
        with self.assertRaises(RuntimeError) as cm:
            self._get(return_value=io.BytesIO(b"<xml/>"))
        self.assertNotIsInstance(cm.exception, core.SourceDown)


class FallbackTest(unittest.TestCase):
    """원본 서버가 응답하지 않으면 마지막 스냅샷으로 배포한다 (USE_SNAPSHOT_IF_DOWN 사이트만)."""

    def _run(self, error, age=1, opt_in=True, snapshot=True):
        site = _fake_site(1)
        site.USE_SNAPSHOT_IF_DOWN = opt_in
        site.fetch = mock.Mock(side_effect=error)
        built = {}
        build = site.build

        def spy(items, out, *a, **kw):
            built.update(items=items, extras=kw["extras"])
            return build(items, out, *a, **kw)

        site.build = spy
        day = (date.today() - timedelta(days=age)).isoformat()
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            data = d / "data"
            data.mkdir()
            if snapshot:
                (data / "fake_nokey.json").write_text('[{"id": "old", "name": "Old"}]', "utf-8")
                (data / "last_run_fake_nokey.txt").write_text(day + "\n", "utf-8")
            with mock.patch.multiple(core, DIST=d / "dist", DATA=data, OUT=d / "out"), \
                    mock.patch.dict(sys.modules, {"engine.sites.fake_nokey": site}):
                code = run.run("fake_nokey")
                report = core.report_path("fake_nokey").read_text("utf-8")
            f = data / "last_run_fake_nokey.txt"
            return code, report, built, day, f.read_text().strip() if f.exists() else None

    def test_builds_from_snapshot_and_says_so(self):
        code, report, built, day, _ = self._run(core.SourceDown("timeout"))
        self.assertEqual(code, 0, report)
        self.assertEqual([it["id"] for it in built["items"]], ["old"])
        self.assertIn(run.OLD_DATA, report)
        self.assertIn(day, report)

    def test_page_gets_real_data_date(self):
        _, _, built, day, _ = self._run(core.SourceDown("timeout"))
        self.assertEqual(built["extras"]["_data_date"], day)

    def test_last_run_unchanged_so_retry_still_runs(self):
        _, _, _, day, last_run = self._run(core.SourceDown("timeout"))
        self.assertEqual(last_run, day)

    def test_warns_only_when_stale_for_days(self):
        self.assertNotIn(run.STALE_MARK, self._run(core.SourceDown("x"), age=run.STALE_DAYS - 1)[1])
        self.assertIn(run.STALE_MARK, self._run(core.SourceDown("x"), age=run.STALE_DAYS)[1])

    def test_other_errors_still_block_deploy(self):
        self.assertEqual(self._run(RuntimeError("API 오류: 키"))[0], 1)

    def test_no_snapshot_blocks_deploy(self):
        self.assertEqual(self._run(core.SourceDown("timeout"), snapshot=False)[0], 1)

    def test_site_without_opt_in_blocks_deploy(self):
        self.assertEqual(self._run(core.SourceDown("timeout"), opt_in=False)[0], 1)


class NotifyTest(unittest.TestCase):
    def test_normal(self):
        self.assertEqual(notify.messages("success", "s", "s 빌드 성공"), ["✅ s 배포 완료\ns 빌드 성공"])

    def test_old_data_is_not_shown_as_plain_success(self):
        msgs = notify.messages("success", "s", f"s 빌드 성공\n{run.OLD_DATA}: 2026-12-24")
        self.assertEqual(len(msgs), 1)
        self.assertTrue(msgs[0].startswith("⚠️ s 이전 데이터로 배포함"), msgs[0])

    def test_stale_warning_is_a_separate_message(self):
        report = f"s 빌드 성공\n{run.OLD_DATA}: 2026-12-20\n{run.STALE_MARK} s 5일째"
        msgs = notify.messages("success", "s", report)
        self.assertEqual(len(msgs), 2)
        self.assertEqual(msgs[1], f"{run.STALE_MARK} s 5일째")
        self.assertNotIn(run.STALE_MARK, msgs[0])

    def test_failed_deploy_of_old_data_is_failure(self):
        self.assertTrue(notify.messages("failure", "s", f"s 빌드 성공\n{run.OLD_DATA}")[0].startswith("❌"))


if __name__ == "__main__":
    unittest.main()
