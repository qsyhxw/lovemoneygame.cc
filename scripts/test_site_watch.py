import unittest
from unittest.mock import MagicMock, patch, call
from urllib.error import HTTPError
import site_watch as watch


def limited(value=""):
    return HTTPError("https://example.org", 429, "limited", {"Retry-After": value}, None)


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
        with self.assertRaises(watch.WatchError):
            watch.http_get("https://example.org")
        self.assertEqual(sleep.call_args_list, [call(30), call(60)])
        self.assertEqual(fetch.call_count, 3)

    @patch("site_watch.time.sleep")
    @patch("site_watch.urllib.request.urlopen")
    def test_long_wait(self, fetch, sleep):
        fetch.side_effect = limited("600")
        with self.assertRaises(watch.WatchError):
            watch.http_get("https://example.org")
        sleep.assert_not_called()
        self.assertEqual(fetch.call_count, 1)

    @patch("site_watch.time.time", return_value=0)
    def test_date(self, now):
        self.assertEqual(watch.rate_limit_delay("Thu, 01 Jan 1970 00:01:15 GMT", 0), 75)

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


if __name__ == "__main__":
    unittest.main()
