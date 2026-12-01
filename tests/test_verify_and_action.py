"""Unit tests for --verify real test-run proof and action.yml manifest."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import audit_diff  # noqa: E402


class TestVerifyAndAction(unittest.TestCase):
    """Verify auto-detection of test runners, real execution receipts, and action.yml."""

    def test_verify_runs_passing_unittest_project(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tests").mkdir()
            (root / "tests" / "test_ok.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_one(self):\n        self.assertEqual(1 + 1, 2)\n",
                encoding="utf-8",
            )

            out = StringIO()
            with patch("sys.stdout", out):
                code = audit_diff.main(["--repo", tmp, "--verify", "--json"])

            self.assertEqual(code, 0)
            payload = json.loads(out.getvalue())
            self.assertTrue(payload["clean"])
            ver = payload["verification"]
            self.assertTrue(ver["ran"])
            self.assertTrue(ver["passed"])
            self.assertEqual(ver["exit_code"], 0)
            self.assertIn("unittest", ver["command"])

    def test_verify_fails_exit_1_when_tests_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tests").mkdir()
            (root / "tests" / "test_fail.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_bad(self):\n        self.assertEqual(1, 2)\n",
                encoding="utf-8",
            )

            out = StringIO()
            with patch("sys.stdout", out):
                code = audit_diff.main(["--repo", tmp, "--verify", "--json"])

            self.assertEqual(code, 1)
            payload = json.loads(out.getvalue())
            self.assertFalse(payload["clean"])
            self.assertTrue(payload["verification"]["ran"])
            self.assertFalse(payload["verification"]["passed"])
            self.assertNotEqual(payload["verification"]["exit_code"], 0)

    def test_verify_skips_gracefully_when_no_runner_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "hello.py").write_text("def hi():\n    return 'hi'\n", encoding="utf-8")

            out = StringIO()
            with patch("sys.stdout", out):
                code = audit_diff.main(["--repo", tmp, "--verify"])

            self.assertEqual(code, 0)
            self.assertIn("Verification: SKIPPED", out.getvalue())

    def test_detects_node_script_and_skips_npm_placeholder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "package.json").write_text(
                json.dumps({"scripts": {"test": 'echo "Error: no test specified" && exit 1'}}),
                encoding="utf-8",
            )
            self.assertIsNone(audit_diff.detect_test_command(root))

    def test_explicit_verify_cmd_executes_and_reports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text("x = 1\n", encoding="utf-8")

            out = StringIO()
            with patch("sys.stdout", out):
                code = audit_diff.main(
                    ["--repo", tmp, "--verify-cmd", f'"{sys.executable}" -c "print(42)"']
                )
            self.assertEqual(code, 0)
            self.assertIn("Verification: PASS", out.getvalue())

    def test_action_yml_exists_with_required_sections(self) -> None:
        action_path = ROOT_DIR / "action.yml"
        self.assertTrue(action_path.is_file())
        text = action_path.read_text(encoding="utf-8")
        for required in ("name:", "inputs:", "outputs:", 'using: "composite"', "scripts", "audit_diff.py"):
            self.assertIn(required, text)


if __name__ == "__main__":
    unittest.main()
