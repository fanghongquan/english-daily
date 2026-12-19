import json
import io
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

import profile_client


def valid_profile(**overrides):
    profile = {
        "profile_version": 1,
        "target_mode": "balanced",
        "ability_score": 54.5,
        "observation_count": 4,
        "target_new_words": 7,
        "sentence_level": 4,
        "target_comprehension": "85%-90%",
        "trend": "harder",
        "updated_at": "2026-07-28T00:00:00Z",
    }
    profile.update(overrides)
    return profile


class ProfileClientTest(unittest.TestCase):
    def _write(self, root, data):
        p = Path(root) / "profile.json"
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return str(p)

    def test_reads_and_validates_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, {"profile": valid_profile()})
            profile = profile_client.fetch_profile(path)
        self.assertEqual(7, profile["target_new_words"])
        self.assertEqual("harder", profile["trend"])

    def test_accepts_bare_profile_object(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, valid_profile(ability_score=60.0))
            profile = profile_client.fetch_profile(path)
        self.assertEqual(60.0, profile["ability_score"])

    def test_missing_file_returns_independent_defaults(self):
        first = profile_client.fetch_profile("/nonexistent/profile.json")
        second = profile_client.fetch_profile("/nonexistent/profile.json")
        first["target_new_words"] = 8
        self.assertEqual(6, second["target_new_words"])

    def test_fallback_warning_is_sanitized(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, ["not", "an", "object"])
            warning = io.StringIO()
            with redirect_stderr(warning):
                profile = profile_client.fetch_profile(path)
        self.assertEqual(6, profile["target_new_words"])
        self.assertIn("默认平衡档案", output := warning.getvalue())
        self.assertNotIn("not", output)

    def test_malformed_values_fall_back(self):
        malformed = (
            "not-json",
            {"profile": []},
            valid_profile(ability_score=0),
            valid_profile(target_new_words=20),
            valid_profile(sentence_level=9),
            valid_profile(trend="unknown"),
        )
        for value in malformed:
            with self.subTest(value=str(value)[:40]):
                with tempfile.TemporaryDirectory() as d:
                    p = Path(d) / "profile.json"
                    p.write_text(value if isinstance(value, str)
                                 else json.dumps(value), encoding="utf-8")
                    warning = io.StringIO()
                    with redirect_stderr(warning):
                        result = profile_client.fetch_profile(str(p))
                self.assertEqual(6, result["target_new_words"])


if __name__ == "__main__":
    unittest.main()
