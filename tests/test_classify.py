import unittest

from imposter_scan.classify import Response, classify, matches

GITHUB = {
    "name": "github",
    "url": "https://github.com/{handle}",
    "rules": [
        {"name": "not-found", "when": {"status": [404]}, "status": "free", "reason": "404"},
        {
            "name": "rate-limited",
            "when": {"status": [429]},
            "status": "unknown",
            "reason": "rate limited",
        },
        {
            "name": "not-found-page",
            "when": {"status": [200], "title_contains": ["Page not found"]},
            "status": "free",
            "reason": "page not found body",
        },
        {
            "name": "profile",
            "when": {"status": [200], "body_contains": ["<title>"]},
            "status": "taken",
            "reason": "profile rendered",
        },
    ],
    "fallback": {"reason": "no rule matched (HTTP {status})"},
}

LOGIN_WALL = {
    "name": "walled",
    "url": "https://example.test/{handle}",
    "rules": [
        {"name": "login", "when": {"url_contains": ["/login"]}, "status": "unknown", "reason": "login wall"},
        {"name": "ok", "when": {"status": [200]}, "status": "taken", "reason": "profile"},
    ],
    "fallback": {"reason": "nothing matched (HTTP {status})"},
}


class MatchesTests(unittest.TestCase):
    def test_status_list(self):
        response = Response(status=404)
        self.assertTrue(matches({"status": [404, 410]}, response, "brand"))
        self.assertFalse(matches({"status": [200]}, response, "brand"))

    def test_body_contains_needs_every_needle(self):
        response = Response(status=200, body="alpha beta")
        self.assertTrue(matches({"body_contains": ["alpha", "beta"]}, response, "brand"))
        self.assertFalse(matches({"body_contains": ["alpha", "gamma"]}, response, "brand"))

    def test_body_contains_any_needs_one(self):
        response = Response(status=200, body="alpha")
        self.assertTrue(matches({"body_contains_any": ["gamma", "alpha"]}, response, "brand"))
        self.assertFalse(matches({"body_contains_any": ["gamma"]}, response, "brand"))

    def test_body_lacks(self):
        response = Response(status=200, body="alpha")
        self.assertTrue(matches({"body_lacks": ["beta"]}, response, "brand"))
        self.assertFalse(matches({"body_lacks": ["alpha"]}, response, "brand"))

    def test_title_is_extracted_and_normalised(self):
        response = Response(status=200, body="<title>\n  Team Tox  \n</title>")
        self.assertEqual(response.title, "Team Tox")
        self.assertTrue(matches({"title_contains": ["Team Tox"]}, response, "brand"))

    def test_url_contains(self):
        response = Response(status=200, url="https://example.test/accounts/login?next=/brand")
        self.assertTrue(matches({"url_contains": ["/accounts/login"]}, response, "brand"))
        self.assertFalse(matches({"url_contains": ["/signup"]}, response, "brand"))

    def test_body_regex(self):
        response = Response(status=200, body='{"uniqueId":"brand"}')
        self.assertTrue(matches({"body_regex": r'"uniqueId":"{handle}"'}, response, "brand"))
        self.assertFalse(matches({"body_regex": r'"uniqueId":"other"'}, response, "brand"))

    def test_handle_template_is_substituted(self):
        response = Response(status=200, body="profile for teamtox here")
        self.assertTrue(matches({"body_contains": ["profile for {handle}"]}, response, "teamtox"))

    def test_unknown_condition_key_raises(self):
        with self.assertRaises(ValueError):
            matches({"body_starts": ["x"]}, Response(status=200), "brand")


class ClassifyTests(unittest.TestCase):
    def test_404_is_free(self):
        verdict = classify(GITHUB, Response(status=404), "teamtox")
        self.assertEqual(verdict.status, "free")
        self.assertEqual(verdict.rule, "not-found")

    def test_rendered_profile_is_taken(self):
        verdict = classify(GITHUB, Response(status=200, body="<title>TeamTox (Red)</title>"), "teamtox")
        self.assertEqual(verdict.status, "taken")

    def test_rate_limit_is_unknown(self):
        verdict = classify(GITHUB, Response(status=429), "teamtox")
        self.assertEqual(verdict.status, "unknown")

    def test_login_redirect_is_unknown_not_taken(self):
        response = Response(status=200, url="https://example.test/login?next=/brand", body="please sign in")
        verdict = classify(LOGIN_WALL, response, "brand")
        self.assertEqual(verdict.status, "unknown")
        self.assertEqual(verdict.rule, "login")

    def test_network_error_is_unknown(self):
        verdict = classify(GITHUB, Response(status=0, error="timed out"), "teamtox")
        self.assertEqual(verdict.status, "unknown")
        self.assertIn("timed out", verdict.reason)

    def test_unmatched_response_falls_back_to_unknown(self):
        verdict = classify(GITHUB, Response(status=200, body="nothing useful"), "teamtox")
        self.assertEqual(verdict.status, "unknown")
        self.assertEqual(verdict.rule, "fallback")

    def test_unmatched_status_never_becomes_taken(self):
        for status in (301, 302, 401, 403, 418, 500, 503):
            verdict = classify(GITHUB, Response(status=status), "teamtox")
            self.assertEqual(verdict.status, "unknown", status)

    def test_fallback_reason_gets_the_status(self):
        verdict = classify(GITHUB, Response(status=403), "teamtox")
        self.assertIn("403", verdict.reason)

    def test_invalid_rule_status_raises(self):
        broken = dict(GITHUB)
        broken["rules"] = [{"when": {"status": [200]}, "status": "maybe"}]
        with self.assertRaises(ValueError):
            classify(broken, Response(status=200), "teamtox")

    def test_first_matching_rule_wins(self):
        platform = {
            "name": "ordered",
            "url": "https://example.test/{handle}",
            "rules": [
                {"name": "free-first", "when": {"status": [200]}, "status": "free", "reason": "first"},
                {"name": "taken-second", "when": {"status": [200]}, "status": "taken", "reason": "second"},
            ],
        }
        self.assertEqual(classify(platform, Response(status=200), "brand").rule, "free-first")


if __name__ == "__main__":
    unittest.main()
