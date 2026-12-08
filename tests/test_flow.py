import contextlib
import io
import json
import os
import tempfile
import unittest

from imposter_scan.checker import RateLimiter, ScanResult, scan
from imposter_scan.classify import Response
from imposter_scan.cli import main
from imposter_scan.report import build_report, format_table, summarize, to_csv, to_json
from imposter_scan.variants import Variant, generate_variants

GITHUB_LIKE = {
    "name": "github",
    "url": "https://github.com/{handle}",
    "handle_pattern": "^[A-Za-z0-9][A-Za-z0-9-]*$",
    "rules": [
        {"name": "not-found", "when": {"status": [404]}, "status": "free", "reason": "404 from GitHub"},
        {"name": "rate-limited", "when": {"status": [429]}, "status": "unknown", "reason": "rate limited"},
        {"name": "profile", "when": {"status": [200]}, "status": "taken", "reason": "profile rendered"},
    ],
    "fallback": {"reason": "unexpected (HTTP {status})"},
}

WALLED = {
    "name": "walled",
    "url": "https://example.test/{handle}",
    "handle_pattern": "^[A-Za-z0-9._-]+$",
    "rules": [
        {"name": "not-found", "when": {"status": [404]}, "status": "free", "reason": "404"},
        {"name": "login", "when": {"url_contains": ["/login"]}, "status": "unknown", "reason": "login wall"},
        {"name": "profile", "when": {"status": [200]}, "status": "taken", "reason": "profile rendered"},
    ],
    "fallback": {"reason": "unexpected (HTTP {status})"},
}


class FakeFetcher:
    """Stands in for Fetcher: no network, responses keyed by URL."""

    def __init__(self, responses):
        self.responses = dict(responses)
        self.calls = []

    def __call__(self, url):
        self.calls.append(url)
        if url in self.responses:
            return self.responses[url]
        return Response(status=0, url=url, error="no fake response for %s" % url)


def fake_for(platforms, variants, taken=(), free=(), unknown=()):
    responses = {}
    for platform in platforms:
        for variant in variants:
            url = platform["url"].replace("{handle}", variant.handle)
            if variant.handle in taken:
                responses[url] = Response(status=200, url=url, body="<title>profile</title>")
            elif variant.handle in free:
                responses[url] = Response(status=404, url=url, body="not found")
            elif variant.handle in unknown:
                responses[url] = Response(status=429, url=url, body="slow down")
    return responses


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.variants = [
            Variant("brand1", "suffix 1"),
            Variant("brand-official", "suffix -official"),
            Variant("b_rand", "separator _"),
        ]

    def test_every_platform_handle_pair_is_checked(self):
        fetcher = FakeFetcher(fake_for([GITHUB_LIKE, WALLED], self.variants, free=["brand1"], taken=["brand-official"]))
        results, skipped = scan(
            brand="brand",
            platforms=[GITHUB_LIKE, WALLED],
            variants=self.variants,
            fetcher=fetcher,
            workers=2,
            delay=0,
        )
        # github rejects "b_rand" (no underscore in its handle pattern), walled accepts it
        self.assertEqual(len(results), 5)
        self.assertEqual([item.handle for item in skipped], ["b_rand"])
        self.assertEqual(len(fetcher.calls), 5)

    def test_verdicts_are_carried_through(self):
        fetcher = FakeFetcher(fake_for([WALLED], self.variants, free=["brand1"], taken=["brand-official"]))
        results, _ = scan(
            brand="brand",
            platforms=[WALLED],
            variants=self.variants,
            fetcher=fetcher,
            workers=1,
            delay=0,
        )
        by_handle = dict((result.handle, result) for result in results)
        self.assertEqual(by_handle["brand1"].status, "free")
        self.assertEqual(by_handle["brand-official"].status, "taken")
        self.assertEqual(by_handle["b_rand"].status, "unknown")

    def test_handles_a_platform_cannot_own_are_skipped(self):
        fetcher = FakeFetcher(fake_for([GITHUB_LIKE], self.variants, free=["brand1"]))
        _, skipped = scan(
            brand="brand",
            platforms=[GITHUB_LIKE],
            variants=self.variants,
            fetcher=fetcher,
            workers=1,
            delay=0,
        )
        self.assertEqual([item.handle for item in skipped], ["b_rand"])
        self.assertIn("not a valid handle", skipped[0].reason)

    def test_results_are_ordered_by_platform_then_handle(self):
        fetcher = FakeFetcher(fake_for([GITHUB_LIKE, WALLED], self.variants))
        results, _ = scan(
            brand="brand",
            platforms=[GITHUB_LIKE, WALLED],
            variants=self.variants,
            fetcher=fetcher,
            workers=4,
            delay=0,
        )
        platforms = [result.platform for result in results]
        self.assertEqual(platforms, ["github"] * 2 + ["walled"] * 3)
        handles = [result.handle for result in results[:2]]
        self.assertEqual(handles, sorted(handles))

    def test_original_can_be_included(self):
        fetcher = FakeFetcher({"https://github.com/brand": Response(status=200, url="https://github.com/brand")})
        results, _ = scan(
            brand="Brand",
            platforms=[GITHUB_LIKE],
            variants=[],
            fetcher=fetcher,
            workers=1,
            delay=0,
            include_original=True,
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].handle, "brand")
        self.assertEqual(results[0].rule, "original")
        self.assertEqual(results[0].status, "taken")

    def test_network_error_is_unknown(self):
        fetcher = FakeFetcher({})
        results, _ = scan(
            brand="brand",
            platforms=[GITHUB_LIKE],
            variants=[Variant("brand1", "suffix 1")],
            fetcher=fetcher,
            workers=1,
            delay=0,
        )
        self.assertEqual(results[0].status, "unknown")
        self.assertIn("no fake response", results[0].reason)

    def test_progress_callback_runs(self):
        seen = []
        fetcher = FakeFetcher(fake_for([GITHUB_LIKE], self.variants))
        scan(
            brand="brand",
            platforms=[GITHUB_LIKE],
            variants=self.variants,
            fetcher=fetcher,
            workers=1,
            delay=0,
            progress=lambda done, total: seen.append((done, total)),
        )
        self.assertEqual(seen[-1], (2, 2))


class RateLimiterTests(unittest.TestCase):
    def test_zero_interval_does_not_sleep(self):
        limiter = RateLimiter(0)
        import time

        start = time.monotonic()
        for _ in range(5):
            limiter.wait()
        self.assertLess(time.monotonic() - start, 0.1)

    def test_interval_spaces_calls_out(self):
        import time

        limiter = RateLimiter(0.05)
        start = time.monotonic()
        limiter.wait()
        limiter.wait()
        limiter.wait()
        self.assertGreaterEqual(time.monotonic() - start, 0.09)


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.results = [
            ScanResult("github", "brand1", "suffix 1", "https://github.com/brand1", "free", "404", 404),
            ScanResult("github", "brand2", "suffix 2", "https://github.com/brand2", "taken", "rendered", 200),
            ScanResult("x", "brand3", "separator -", "https://x.com/brand3", "unknown", "rate limited", 429),
        ]

    def test_summary_counts(self):
        counts = summarize(self.results, [])
        self.assertEqual(counts["taken"], 1)
        self.assertEqual(counts["free"], 1)
        self.assertEqual(counts["unknown"], 1)
        self.assertEqual(counts["checked"], 3)

    def test_table_hides_unknown_by_default(self):
        table = format_table(self.results, "brand", color=False)
        self.assertIn("brand1", table)
        self.assertIn("brand2", table)
        self.assertNotIn("brand3", table)
        self.assertIn("1 taken, 1 free, 1 unknown", table)

    def test_table_can_show_everything(self):
        table = format_table(self.results, "brand", show="all", color=False)
        self.assertIn("brand3", table)

    def test_table_can_show_only_taken(self):
        table = format_table(self.results, "brand", show="taken", color=False)
        self.assertIn("brand2", table)
        self.assertNotIn("brand1", table)

    def test_long_reasons_are_shortened(self):
        long_reason = "x" * 200
        results = [ScanResult("github", "b", "rule", "https://github.com/b", "taken", long_reason, 200)]
        table = format_table(results, "brand", color=False)
        self.assertNotIn(long_reason, table)
        self.assertIn("…", table)

    def test_csv_round_trip(self):
        text = to_csv(self.results)
        lines = text.strip().split("\n")
        self.assertEqual(lines[0], "platform,handle,status,reason,url,http_status,variant_rule")
        self.assertEqual(len(lines), 4)
        self.assertIn("github,brand2,taken,rendered,https://github.com/brand2,200,suffix 2", text)

    def test_json_report_shape(self):
        report = build_report(
            brand="brand",
            variants=generate_variants("brand", max_variants=3),
            results=self.results,
            skipped=[],
            platforms=["github", "x"],
            config_path="/tmp/platforms.json",
            generated_at="2026-12-08T09:00:00+02:00",
        )
        payload = json.loads(to_json(report))
        self.assertEqual(payload["brand"], "brand")
        self.assertEqual(payload["summary"]["taken"], 1)
        self.assertEqual(payload["platforms"], ["github", "x"])
        self.assertEqual(len(payload["variants_checked"]), 3)
        self.assertEqual(payload["results"][0]["variant_rule"], "suffix 1")


class CliTests(unittest.TestCase):
    def setUp(self):
        self.variants = generate_variants("brand", families=["affix"], max_variants=3)
        responses = {}
        for variant in self.variants:
            url = "https://github.com/%s" % variant.handle
            responses[url] = Response(status=200, url=url, body="<title>profile</title>")
        self.fetcher = FakeFetcher(responses)
        self.tmpdir = tempfile.mkdtemp()

    def _run(self, argv):
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv, fetcher=self.fetcher)
        return code, out.getvalue(), err.getvalue()

    def test_taken_handles_exit_with_two(self):
        code, out, _ = self._run(["brand", "--platforms", "github", "--max-variants", "3", "--delay", "0", "--quiet"])
        self.assertEqual(code, 2)
        self.assertIn("taken", out.lower())

    def test_clean_scan_exits_zero(self):
        code, out, _ = self._run(["brand", "--platforms", "x", "--max-variants", "2", "--delay", "0", "--quiet"])
        self.assertEqual(code, 0)
        self.assertIn("0 taken", out)

    def test_csv_and_json_files_are_written(self):
        csv_path = os.path.join(self.tmpdir, "out.csv")
        json_path = os.path.join(self.tmpdir, "out.json")
        code, _, _ = self._run(
            ["brand", "--platforms", "github", "--max-variants", "2", "--delay", "0", "--quiet",
             "--csv", csv_path, "--json", json_path]
        )
        self.assertEqual(code, 2)
        with open(csv_path, encoding="utf-8") as handle:
            self.assertTrue(handle.read().startswith("platform,handle,status"))
        with open(json_path, encoding="utf-8") as handle:
            payload = json.load(handle)
        self.assertEqual(payload["brand"], "brand")

    def test_json_dash_prints_only_json(self):
        code, out, _ = self._run(
            ["brand", "--platforms", "github", "--max-variants", "2", "--delay", "0", "--quiet", "--json", "-"]
        )
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)["brand"], "brand")

    def test_print_variants_makes_no_requests(self):
        code, out, _ = self._run(["brand", "--print-variants", "--max-variants", "5"])
        self.assertEqual(code, 0)
        self.assertEqual(self.fetcher.calls, [])
        self.assertIn("5 handles for 'brand'", out)

    def test_unknown_platform_is_a_usage_error(self):
        with self.assertRaises(SystemExit) as caught:
            self._run(["brand", "--platforms", "myspace"])
        self.assertEqual(caught.exception.code, 2)

    def test_list_platforms_needs_no_brand(self):
        code, out, _ = self._run(["--list-platforms"])
        self.assertEqual(code, 0)
        self.assertIn("github", out)
        self.assertEqual(self.fetcher.calls, [])


if __name__ == "__main__":
    unittest.main()
