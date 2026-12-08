import unittest

from imposter_scan.config import ConfigError, load_config, select_platforms
from imposter_scan.variants import generate_variants

GITHUB = {
    "name": "github",
    "url": "https://github.com/{handle}",
    "handle_pattern": "^[A-Za-z0-9][A-Za-z0-9-]*$",
    "rules": [{"name": "not-found", "when": {"status": [404]}, "status": "free", "reason": "404"}],
    "fallback": {"reason": "unexpected (HTTP {status})"},
}

LOGIN_WALL = {
    "name": "walled",
    "url": "https://example.test/{handle}",
    "rules": [{"name": "login", "when": {"url_contains": ["/login"]}, "status": "unknown", "reason": "login wall"}],
    "fallback": {"reason": "unexpected (HTTP {status})"},
}


class DefaultConfigTests(unittest.TestCase):
    def setUp(self):
        self.data = load_config()

    def test_has_the_documented_platforms(self):
        names = [platform["name"] for platform in self.data["platforms"]]
        for expected in ("github", "youtube", "tiktok", "x", "telegram", "instagram", "facebook"):
            self.assertIn(expected, names)

    def test_every_url_takes_a_handle(self):
        for platform in self.data["platforms"]:
            self.assertIn("{handle}", platform["url"])

    def test_every_platform_has_a_fallback(self):
        for platform in self.data["platforms"]:
            self.assertIn("reason", platform.get("fallback", {}))

    def test_reliability_labels_are_known(self):
        for platform in self.data["platforms"]:
            self.assertIn(platform.get("reliability"), ("definitive", "limited"))

    def test_select_by_name(self):
        chosen = select_platforms(self.data, "github,telegram")
        self.assertEqual([platform["name"] for platform in chosen], ["github", "telegram"])

    def test_select_all_by_default(self):
        self.assertEqual(len(select_platforms(self.data, None)), len(self.data["platforms"]))

    def test_unknown_name_raises(self):
        with self.assertRaises(ConfigError):
            select_platforms(self.data, "myspace")


class ConfigValidationTests(unittest.TestCase):
    def _write(self, payload):
        import json
        import os
        import tempfile

        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump(payload, handle)
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    def test_missing_file_raises(self):
        with self.assertRaises(ConfigError):
            load_config("/nonexistent/platforms.json")

    def test_url_without_placeholder_raises(self):
        path = self._write({"platforms": [{"name": "x", "url": "https://example.test/", "rules": [{"status": "free", "when": {}}]}]})
        with self.assertRaises(ConfigError):
            load_config(path)

    def test_bad_rule_status_raises(self):
        path = self._write({"platforms": [{"name": "x", "url": "https://example.test/{handle}", "rules": [{"status": "maybe", "when": {}}]}]})
        with self.assertRaises(ConfigError):
            load_config(path)

    def test_bad_condition_key_raises(self):
        path = self._write({"platforms": [{"name": "x", "url": "https://example.test/{handle}", "rules": [{"status": "free", "when": {"body_start": "x"}}]}]})
        with self.assertRaises(ConfigError):
            load_config(path)

    def test_duplicate_platform_names_raise(self):
        platform = {"name": "x", "url": "https://example.test/{handle}", "rules": [{"status": "free", "when": {"status": [404]}}]}
        path = self._write({"platforms": [platform, dict(platform)]})
        with self.assertRaises(ConfigError):
            load_config(path)

    def test_valid_custom_file_loads(self):
        path = self._write({"platforms": [GITHUB, LOGIN_WALL]})
        data = load_config(path)
        self.assertEqual([p["name"] for p in data["platforms"]], ["github", "walled"])


class VariantPlatformFitTests(unittest.TestCase):
    def test_github_rejects_underscores(self):
        from imposter_scan.checker import handle_allowed

        self.assertIsNotNone(handle_allowed(GITHUB, "team_tox"))
        self.assertIsNone(handle_allowed(GITHUB, "team-tox"))

    def test_x_rejects_long_handles(self):
        from imposter_scan.checker import handle_allowed

        platform = {"name": "x", "handle_pattern": "^[A-Za-z0-9_]{1,15}$", "max_length": 15}
        self.assertIsNotNone(handle_allowed(platform, "a" * 16))
        self.assertIsNone(handle_allowed(platform, "a" * 15))

    def test_generated_variants_are_all_valid_strings(self):
        for variant in generate_variants("teamtox", max_variants=30):
            self.assertTrue(variant.handle.islower())
            self.assertNotIn(" ", variant.handle)


if __name__ == "__main__":
    unittest.main()
