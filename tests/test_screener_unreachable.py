"""
A dropped connection to Screener.in must not end the nightly screener run.

On 2026-11-26 one RemoteDisconnected on symbol 84 of 200 raised out of
fetch_fundamentals and killed the run: no digest that night. Now the adapter
retries once, then raises FetchError; main skips that symbol and names it in
the digest, and stops with an error only when so many fail that the network
itself was down.

No network: requests.get is replaced. Run: screener/.venv/bin/python tests/test_screener_unreachable.py
"""
import os
import sys
import unittest
from unittest import mock

import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))  # "AI Wealth/", so `screener.` resolves
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from screener import main  # noqa: E402
from screener.adapters import screener_in  # noqa: E402


def _ok(text="<html></html>", status=200):
    r = mock.Mock()
    r.status_code = status
    r.text = text
    return r


class AdapterRetryTests(unittest.TestCase):
    def setUp(self):
        for name in ("SLEEP_SECONDS", "RETRY_WAIT_SECONDS"):
            p = mock.patch.object(screener_in, name, 0)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(screener_in, "_cached", return_value=None)
        p.start()
        self.addCleanup(p.stop)

    def test_one_drop_then_answer_is_retried(self):
        drop = requests.ConnectionError("Remote end closed connection without response")
        with mock.patch.object(screener_in.requests, "get", side_effect=[drop, _ok(status=404), _ok(status=404)]) as get:
            self.assertIsNone(screener_in.fetch_fundamentals("LIQUIDCASE"))
        self.assertEqual(get.call_count, 3)  # consolidated: drop + retry; standalone: one call

    def test_two_drops_raise_fetch_error(self):
        drop = requests.ConnectionError("Remote end closed connection without response")
        with mock.patch.object(screener_in.requests, "get", side_effect=[drop, drop]):
            with self.assertRaises(screener_in.FetchError):
                screener_in.fetch_fundamentals("LIQUIDCASE")

    def test_no_page_is_still_none_not_an_error(self):
        with mock.patch.object(screener_in.requests, "get", return_value=_ok(status=404)):
            self.assertIsNone(screener_in.fetch_fundamentals("NOSUCH"))


class MainThresholdTests(unittest.TestCase):
    def test_a_few_unreachable_symbols_continue(self):
        main._check_unreachable(["A", "B", "C"], 200)  # no exception

    def test_most_unreachable_stops_the_run(self):
        with self.assertRaises(SystemExit) as cm:
            main._check_unreachable([f"S{i}" for i in range(60)], 200)
        self.assertIn("60 of 200", str(cm.exception))

    def test_small_runs_tolerate_up_to_five(self):
        main._check_unreachable(["A", "B", "C", "D", "E"], 8)
        with self.assertRaises(SystemExit):
            main._check_unreachable(["A", "B", "C", "D", "E", "F"], 8)

    def test_note_names_the_skipped_symbols(self):
        note = main._unreachable_note(["LIQUIDCASE", "JIOFIN"], 200)
        self.assertIn("2 of 200", note)
        self.assertIn("LIQUIDCASE, JIOFIN", note)


if __name__ == "__main__":
    unittest.main()
