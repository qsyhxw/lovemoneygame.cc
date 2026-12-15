import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch, call
from urllib.error import HTTPError
import site_watch as watch


def limited(value="", headers=None):
    hdrs = {"Retry-After": value}
    if headers:
        hdrs.update(headers)
    return HTTPError("https://example.org", 429, "limited", hdrs, None)


class SentinelTests(unittest.TestCase):
    @patch("site_watch.time.sleep")
    @patch("site_watch.urllib.request.urlopen")
    def test_recovery(self, fetch, sleep):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b"ok"
        fetch.side_effect = [limited("75"), response]
        self.assertEqual(watch.http_get("https://example.org"), b"ok")
        sleep.assert_called_once_with(75)

    @patch("site_watch.time.sleep")
    @patch("site_watch.urllib.request.urlopen")
    def test_exhaustion(self, fetch, sleep):
        fetch.side_effect = limited("invalid")
        with self.assertRaises(watch.RateLimitError):
            watch.http_get("https://example.org")
        self.assertEqual(sleep.call_args_list, [call(30), call(60)])
        self.assertEqual(fetch.call_count, 3)

    @patch("site_watch.time.sleep")
    @patch("site_watch.urllib.request.urlopen")
    def test_non_429_raises_watch_error_not_rate_limit(self, fetch, sleep):
        fetch.side_effect = HTTPError("https://example.org", 404, "not found", {}, None)
        with self.assertRaises(watch.WatchError) as ctx:
            watch.http_get("https://example.org")
        self.assertNotIsInstance(ctx.exception, watch.RateLimitError)
        sleep.assert_not_called()

    @patch("site_watch.time.sleep")
    @patch("site_watch.urllib.request.urlopen")
    def test_long_wait(self, fetch, sleep):
        fetch.side_effect = limited("600")
        with self.assertRaises(watch.RateLimitError):
            watch.http_get("https://example.org")
        sleep.assert_not_called()
        self.assertEqual(fetch.call_count, 1)

    @patch("site_watch.time.time", return_value=0)
    def test_date(self, now):
        self.assertEqual(watch.rate_limit_delay("Thu, 01 Jan 1970 00:01:15 GMT", 0), 75)

    def test_rate_limit_key_groups_subdomains(self):
        self.assertEqual(watch.rate_limit_key("https://buwu3.itch.io/"), "itch.io")
        self.assertEqual(
            watch.rate_limit_key("https://shroomychrist-studios.itch.io/bloodmoney/devlog.rss"),
            "itch.io",
        )
        self.assertEqual(watch.rate_limit_key("https://sub.example.co.uk/page"), "example.co.uk")
        self.assertEqual(watch.rate_limit_key("http://127.0.0.1:8080/a"), "127.0.0.1")

    @patch("site_watch.time.monotonic", return_value=0)
    @patch("site_watch.time.sleep")
    @patch("site_watch.snapshot", return_value=("same", {}, []))
    def test_spacing(self, snapshot, sleep, clock):
        issues = MagicMock()
        issues.last_state.return_value = ({"fp": "same"}, "")
        sources = [{"id": str(i), "url": "https://" + host}
                   for i, host in enumerate(["a.org", "b.org", "a.org"])]
        self.assertEqual(watch.run_sentinel({"sources": sources}, issues), [])
        sleep.assert_called_once_with(10)
        issues.create.assert_not_called()

    @patch("site_watch.time.monotonic", return_value=0)
    @patch("site_watch.time.sleep")
    @patch("site_watch.snapshot", return_value=("same", {}, []))
    def test_spacing_across_subdomains(self, snapshot, sleep, clock):
        issues = MagicMock()
        issues.last_state.return_value = ({"fp": "same"}, "")
        sources = [
            {"id": "lm", "url": "https://buwu3.itch.io/lovemoney-perfect"},
            {"id": "bm", "url": "https://shroomychrist-studios.itch.io/bloodmoney/devlog.rss"},
        ]
        self.assertEqual(watch.run_sentinel({"sources": sources}, issues), [])
        sleep.assert_called_once_with(watch.HOST_SPACING)

    @patch("site_watch.time.monotonic", return_value=0)
    @patch("site_watch.time.sleep")
    @patch("site_watch.snapshot")
    def test_second_pass_recovers_intermittent_429_with_cooldown(self, snapshot, sleep, clock):
        issues = MagicMock()
        issues.last_state.return_value = ({"fp": "same"}, "")
        snapshot.side_effect = [
            watch.RateLimitError("429 on first"),
            ("same", {}, []),
            ("same", {}, []),
        ]
        sources = [
            {"id": "lm-author", "url": "https://buwu3.itch.io/"},
            {"id": "lm-orig", "url": "https://buwu3.itch.io/llllollll"},
        ]
        deferred = []
        self.assertEqual(watch.run_sentinel({"sources": sources}, issues, deferred=deferred), [])
        self.assertEqual(deferred, [])
        self.assertEqual(sleep.call_args_list, [call(watch.RATE_LIMIT_COOLDOWN), call(watch.RATE_LIMIT_COOLDOWN)])
        self.assertEqual(snapshot.call_count, 3)

    @patch("site_watch.time.monotonic", return_value=0)
    @patch("site_watch.time.sleep")
    @patch("site_watch.snapshot")
    def test_skips_second_pass_when_entire_bucket_rate_limited(self, snapshot, sleep, clock):
        issues = MagicMock()
        snapshot.side_effect = [
            watch.RateLimitError("429 on first"),
            watch.RateLimitError("429 on second"),
        ]
        sources = [
            {"id": "lm-author", "url": "https://buwu3.itch.io/"},
            {"id": "bm-devlog", "url": "https://shroomychrist-studios.itch.io/bloodmoney/devlog.rss"},
        ]
        deferred = []
        self.assertEqual(watch.run_sentinel({"sources": sources}, issues, deferred=deferred), [])
        self.assertEqual(deferred, ["lm-author", "bm-devlog"])
        self.assertEqual(snapshot.call_count, 2)

    @patch("site_watch.time.monotonic", return_value=0)
    @patch("site_watch.time.sleep")
    @patch("site_watch.snapshot")
    def test_defer_only_429_and_keep_real_failures(self, snapshot, sleep, clock):
        issues = MagicMock()
        snapshot.side_effect = [
            watch.RateLimitError("429 on author"),
            watch.WatchError("extract pattern not found"),
        ]
        sources = [
            {"id": "lm-author", "url": "https://buwu3.itch.io/"},
            {"id": "lm-orig", "url": "https://buwu3.itch.io/llllollll"},
        ]
        deferred = []
        failures = watch.run_sentinel({"sources": sources}, issues, deferred=deferred)
        self.assertEqual(deferred, ["lm-author"])
        self.assertEqual(len(failures), 1)
        self.assertIn("lm-orig", failures[0])

    def test_select_sources_only_and_unknown(self):
        sources = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
        self.assertEqual([s["id"] for s in watch.select_sources(sources, "c, a")], ["a", "c"])
        with self.assertRaises(watch.WatchError):
            watch.select_sources(sources, "a,missing")

    @patch("site_watch.send_digest")
    @patch("site_watch.run_sentinel")
    def test_main_writes_defer_file_and_exits_zero_when_only_429(self, run_sentinel, send_digest):
        def fake_run(cfg, issues, only=None, deferred=None):
            deferred.extend(["lm-author", "bm-devlog"])
            return []

        run_sentinel.side_effect = fake_run
        with tempfile.TemporaryDirectory() as td:
            cfg_path = os.path.join(td, "sentinel.json")
            defer_path = os.path.join(td, "retry.txt")
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump({"site": "example.com", "sources": []}, f)
            argv = [
                "site_watch.py", "sentinel", "--config", cfg_path,
                "--dry-run", "--defer-429-file", defer_path,
            ]
            with patch("sys.argv", argv), self.assertRaises(SystemExit) as cm:
                watch.main()
            self.assertEqual(cm.exception.code, 0)
            with open(defer_path, encoding="utf-8") as f:
                self.assertEqual(f.read(), "lm-author,bm-devlog")
            send_digest.assert_called_once()


if __name__ == "__main__":
    unittest.main()
