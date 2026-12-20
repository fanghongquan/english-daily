import json
import tempfile
import unittest
from pathlib import Path

import local_daily


class HostsRewriteTest(unittest.TestCase):
    def test_replaces_old_github_mapping_and_keeps_other_lines(self):
        text = "127.0.0.1 localhost\n20.6.7.17 github.com\n10.0.0.1 example.com\n"
        out = local_daily._rewrite_hosts(text, "20.27.177.113")
        self.assertIn("127.0.0.1 localhost", out)
        self.assertIn("10.0.0.1 example.com", out)
        self.assertNotIn("20.6.7.17", out)
        self.assertEqual(1, out.count("github.com"))
        self.assertTrue(out.rstrip().endswith("20.27.177.113 github.com"))

    def test_reapplying_swaps_ip_without_duplicating_marker(self):
        once = local_daily._rewrite_hosts("127.0.0.1 localhost\n", "20.27.177.113")
        twice = local_daily._rewrite_hosts(once, "20.200.245.247")
        self.assertEqual(1, twice.count(local_daily.HOSTS_MARKER))
        self.assertIn("20.200.245.247 github.com", twice)
        self.assertNotIn("20.27.177.113", twice)


class FingerprintTest(unittest.TestCase):
    def test_stable_for_same_content_and_changes_when_rewritten(self):
        article = {"title": "T", "paragraphs": [{"en": "one two", "zh": "一"}]}
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "a.json"
            path.write_text(json.dumps(article), encoding="utf-8")
            first = local_daily._article_fingerprint(path)
            self.assertEqual(first, local_daily._article_fingerprint(path))
            article["title"] = "T2"
            path.write_text(json.dumps(article), encoding="utf-8")
            self.assertNotEqual(first, local_daily._article_fingerprint(path))


if __name__ == "__main__":
    unittest.main()
