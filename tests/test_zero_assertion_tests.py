"""Unit tests for JS/TS and Swift zero-assertion test detection."""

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


class TestZeroAssertionTests(unittest.TestCase):
    """Verify JS/TS and Swift zero-assertion test detection and false-positive guards."""

    def test_js_detects_zero_assertion_tests_and_ignores_hooks(self) -> None:
        src = (
            'beforeEach(() => {\n  setup();\n});\n\n'
            'it("renders without asserting", () => {\n'
            '  const s = "{ ignore brace in string";\n'
            '  render(s);\n'
            '});\n\n'
            'test("real assertion passes", () => {\n'
            '  expect(add(1, 2)).toBe(3);\n'
            '});\n\n'
            'it("intentional smoke", () => {  // no-fake-done: ignore\n'
            '  boot();\n'
            '});\n'
        )
        findings = audit_diff.audit_js_tests(src, "src/__tests__/app.test.tsx")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].rule, "empty-test")
        self.assertEqual(findings[0].severity, "CRITICAL")
        self.assertEqual(findings[0].line, 5)

    def test_js_ignores_non_test_files_and_skips(self) -> None:
        src = 'it("skipped", () => { test.skip("later"); });\n'
        self.assertEqual(audit_diff.audit_js_tests(src, "src/app.ts"), [])

        skipped = 'it("skipped", () => {\n  test.skip("later", () => {});\n});\n'
        self.assertEqual(audit_diff.audit_js_tests(skipped, "tests/app.test.ts"), [])

    def test_swift_detects_xctest_and_swift_testing_zero_assertions(self) -> None:
        src = (
            "import XCTest\nimport Testing\n\n"
            "final class AuthTests: XCTestCase {\n"
            "    func testLoginNoAssert() throws {\n"
            "        let vm = LoginVM()\n"
            "        vm.submit()\n"
            "    }\n\n"
            "    func testAsyncExpectationIsValid() {\n"
            '        let exp = expectation(description: "done")\n'
            "        wait(for: [exp], timeout: 1.0)\n"
            "    }\n"
            "}\n\n"
            "@Test func emptyMacroTest() {\n"
            "    let x = 1 + 1\n"
            "}\n\n"
            "@Test func validMacroTest() {\n"
            "    #expect(1 + 1 == 2)\n"
            "}\n"
        )
        findings = audit_diff.audit_swift_tests(src, "MyAppTests/AuthTests.swift")
        self.assertEqual(len(findings), 2)
        self.assertTrue(all(f.rule == "empty-test" and f.severity == "CRITICAL" for f in findings))
        self.assertEqual([f.line for f in findings], [5, 16])

    def test_cli_and_stop_hook_catch_js_and_swift_empty_tests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "-C", tmp, "init"], capture_output=True, check=True)
            (repo / "tests").mkdir()
            (repo / "tests" / "checkout.test.ts").write_text(
                'test("empty", () => {\n  const x = 1;\n});\n',
                encoding="utf-8",
            )
            (repo / "MyAppTests").mkdir()
            (repo / "MyAppTests" / "PayTests.swift").write_text(
                "func testPay() {\n    let p = 1\n}\n",
                encoding="utf-8",
            )

            out = StringIO()
            with patch("sys.stdout", out):
                code = audit_diff.main(["--repo", tmp, "--json"])
            self.assertEqual(code, 1)
            payload = json.loads(out.getvalue())
            self.assertEqual(payload["critical"], 2)
            self.assertEqual([f["rule"] for f in payload["findings"]], ["empty-test", "empty-test"])

            hook_res = hook_stop.evaluate_stop_hook(
                {"cwd": tmp, "terminationReason": "NO_TOOL_CALL", "continuationActive": False},
                mode="antigravity",
            )
            self.assertEqual(hook_res["decision"], "continue")
            self.assertIn("empty-test", hook_res["reason"])


if __name__ == "__main__":
    unittest.main()
