"""Unit tests for Reddit-sourced anti-slop rules: deleted-test-file, linter silencers, phantom-import, mock-theater, orphan-file."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import audit_diff  # noqa: E402
import hook_stop  # noqa: E402


class TestRedditGapRules(unittest.TestCase):
    """Verify deleted test files, linter suppressions, phantom imports, mock theater, and orphan files."""

    def test_detects_deleted_and_moved_test_files(self) -> None:
        diff = """diff --git a/tests/test_auth.py b/tests/test_auth.py
deleted file mode 100644
--- a/tests/test_auth.py
+++ /dev/null
@@ -1,3 +0,0 @@
-def test_login():
-    assert True
diff --git a/tests/test_billing.py b/scratch/billing_backup.py
similarity index 100%
rename from tests/test_billing.py
rename to scratch/billing_backup.py
"""
        findings = audit_diff.audit_unified_diff(diff)
        self.assertEqual(len(findings), 2)
        self.assertTrue(all(f.rule == "deleted-test-file" and f.severity == "CRITICAL" for f in findings))

    def test_detects_expanded_linter_and_compiler_suppressions(self) -> None:
        diff = """diff --git a/src/app.py b/src/app.py
--- a/src/app.py
+++ b/src/app.py
@@ -1 +1,2 @@
 x = 1
+y = unused_var  # noqa
diff --git a/src/lib.rs b/src/lib.rs
--- a/src/lib.rs
+++ b/src/lib.rs
@@ -1 +1,2 @@
 fn main() {}
+#[allow(dead_code)]
diff --git a/pkg/handler.go b/pkg/handler.go
--- a/pkg/handler.go
+++ b/pkg/handler.go
@@ -1 +1,2 @@
 package pkg
+//nolint:errcheck
diff --git a/src/Service.java b/src/Service.java
--- a/src/Service.java
+++ b/src/Service.java
@@ -1 +1,2 @@
 class Service {}
+@SuppressWarnings("unchecked")
"""
        findings = audit_diff.audit_unified_diff(diff)
        self.assertEqual(len(findings), 4)
        self.assertTrue(all(f.rule == "lint-type-suppression" and f.severity == "WARNING" for f in findings))

    def test_detects_python_and_js_phantom_imports_with_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "requirements.txt").write_text("requests>=2.31\nPyYAML==6.0\n", encoding="utf-8")
            (root / "package.json").write_text(
                json.dumps({"dependencies": {"express": "^4.18.0"}}),
                encoding="utf-8",
            )
            (root / "helpers.py").write_text("def helper():\n    return 1\n", encoding="utf-8")
            (root / "app.py").write_text(
                "import json\n"
                "import yaml\n"
                "import requests\n"
                "import helpers\n"
                "import totally_fake_pkg\n"
                "try:\n"
                "    import optional_speedup\n"
                "except ImportError:\n"
                "    optional_speedup = None\n",
                encoding="utf-8",
            )
            (root / "index.ts").write_text(
                "import fs from 'node:fs';\n"
                "import express from 'express';\n"
                "import localMod from './localMod';\n"
                "import hallucinatedLib from 'hallucinated-ai-pkg';\n",
                encoding="utf-8",
            )

            out = StringIO()
            with patch("sys.stdout", out):
                code = audit_diff.main(["--repo", tmp, "--json"])

            self.assertEqual(code, 1)
            payload = json.loads(out.getvalue())
            phantom = [f for f in payload["findings"] if f["rule"] == "phantom-import"]
            self.assertEqual(len(phantom), 2)
            self.assertTrue(all(f["severity"] == "CRITICAL" for f in phantom))
            msgs = " ".join(f["message"] for f in phantom)
            self.assertIn("totally_fake_pkg", msgs)
            self.assertIn("hallucinated-ai-pkg", msgs)

    def test_detects_python_and_js_mock_theater_but_allows_real_asserts(self) -> None:
        py_src = (
            "from unittest.mock import MagicMock\n\n"
            "def test_only_mock_assert():\n"
            "    svc = MagicMock()\n"
            "    svc.save('a')\n"
            "    svc.save.assert_called_once_with('a')\n\n"
            "def test_mock_plus_real_assert():\n"
            "    svc = MagicMock(return_value=42)\n"
            "    res = svc()\n"
            "    svc.assert_called_once()\n"
            "    assert res == 42\n"
        )
        py_findings = audit_diff.audit_python_ast(py_src, "tests/test_svc.py")
        self.assertEqual(len(py_findings), 1)
        self.assertEqual(py_findings[0].rule, "mock-theater")
        self.assertEqual(py_findings[0].line, 3)

        js_src = (
            'test("only mock matcher", () => {\n'
            "  const fn = jest.fn();\n"
            "  fn(1);\n"
            "  expect(fn).toHaveBeenCalledWith(1);\n"
            "});\n\n"
            'test("mock plus real value assertion", () => {\n'
            "  const fn = jest.fn(() => 99);\n"
            "  const out = fn();\n"
            "  expect(fn).toHaveBeenCalled();\n"
            "  expect(out).toBe(99);\n"
            "});\n"
        )
        js_findings = audit_diff.audit_js_tests(js_src, "tests/svc.test.ts")
        self.assertEqual(len(js_findings), 1)
        self.assertEqual(js_findings[0].rule, "mock-theater")
        self.assertEqual(js_findings[0].line, 1)

    def test_detects_orphan_newly_added_file_in_diff_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "-C", tmp, "init"], capture_output=True, check=True)
            subprocess.run(["git", "-C", tmp, "config", "user.email", "t@e.com"], check=True)
            subprocess.run(["git", "-C", tmp, "config", "user.name", "T"], check=True)
            (repo / "main.py").write_text("import used_helper\nprint(used_helper.val())\n", encoding="utf-8")
            (repo / "used_helper.py").write_text("def val():\n    return 1\n", encoding="utf-8")
            subprocess.run(["git", "-C", tmp, "add", "."], check=True)
            subprocess.run(["git", "-C", tmp, "commit", "-m", "init"], capture_output=True, check=True)

            # Add two new files: one referenced, one orphan
            (repo / "used_v2.py").write_text("def ok():\n    return 2\n", encoding="utf-8")
            (repo / "main.py").write_text(
                "import used_helper\nimport used_v2\nprint(used_helper.val(), used_v2.ok())\n",
                encoding="utf-8",
            )
            (repo / "abandoned_v1.py").write_text("def dead():\n    return 0\n", encoding="utf-8")

            out = StringIO()
            with patch("sys.stdout", out):
                code = audit_diff.main(["--repo", tmp, "--changed", "--json"])

            self.assertEqual(code, 0)
            payload = json.loads(out.getvalue())
            orphans = [f for f in payload["findings"] if f["rule"] == "orphan-file"]
            self.assertEqual(len(orphans), 1)
            self.assertEqual(orphans[0]["file"], "abandoned_v1.py")
            self.assertEqual(orphans[0]["severity"], "WARNING")

    def test_stop_hook_blocks_on_phantom_import_and_deleted_test_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "-C", tmp, "init"], capture_output=True, check=True)
            (repo / "requirements.txt").write_text("requests\n", encoding="utf-8")
            (repo / "app.py").write_text("import fake_cloud_sdk\n", encoding="utf-8")

            res = hook_stop.evaluate_stop_hook(
                {"cwd": tmp, "terminationReason": "NO_TOOL_CALL", "continuationActive": False},
                mode="antigravity",
            )
            self.assertEqual(res["decision"], "continue")
            self.assertIn("phantom-import", res["reason"])


if __name__ == "__main__":
    unittest.main()
