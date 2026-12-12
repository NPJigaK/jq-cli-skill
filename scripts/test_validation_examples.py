#!/usr/bin/env python3
"""Run the marked validation examples from the jq execution reference."""

import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from test_safe_rewrites import REFERENCE, find_bash


class ValidationExampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        bash = find_bash()
        if bash is None:
            raise AssertionError("Bash (Git for Windows on Windows) is required")
        cls.bash = bash
        reference = REFERENCE.read_text(encoding="utf-8")
        cls.examples = {}
        for name in ("stream-validation", "allowlist-filter", "jsonl-line-count"):
            blocks = re.findall(
                rf"^<!-- test:{name} -->\n\n*```bash\n(.*?)^```$", reference, re.M | re.S
            )
            if len(blocks) != 1:
                raise AssertionError(f"Expected one marked Bash example for {name}, found {len(blocks)}")
            cls.examples[name] = blocks[0]

    def check_example(
        self, name: str, files: dict[str, bytes], expected: list[object], *, fails: bool = False,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for filename, content in files.items():
                (root / filename).write_bytes(content)
            script = root / "example.sh"
            script.write_text(self.examples[name], encoding="utf-8", newline="\n")
            result = subprocess.run(
                [self.bash, "--noprofile", "--norc", script.name],
                cwd=root, capture_output=True, check=False, timeout=30,
            )
        diagnostic = f"stdout={result.stdout!r}, stderr={result.stderr!r}"
        if fails:
            self.assertNotEqual(result.returncode, 0, diagnostic)
        else:
            self.assertEqual(result.returncode, 0, diagnostic)
        if not expected:
            self.assertEqual(result.stdout, b"", diagnostic)
            return
        actual = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(actual, expected, diagnostic)
        for actual_value, expected_value in zip(actual, expected):
            self.assertIs(type(actual_value), type(expected_value), diagnostic)

    def test_stream_validation(self) -> None:
        valid = b'[{"id": 1}]'
        cases = (
            ("empty stream", b"", [True], False),
            ("multiple arrays with a null ID and an empty array", b'[{"id": null}]\n[]\n' + valid, [True], False),
            ("missing ID in first array", b"[{}]\n" + valid, [False], True),
            ("missing ID in middle array", valid + b"\n[{}]\n" + valid, [False], True),
            ("missing ID in last array", valid + b"\n[{}]", [False], True),
            ("non-object array element", b'[{"id": 1}, 42]', [False], True),
            ("non-array top-level value", b'{"id": 1}', [False], True),
            ("malformed tail after valid array", valid + b"\n[", [], True),
            ("malformed tail after invalid array", b"[{}]\n[", [], True),
        )
        for label, content, expected, fails in cases:
            with self.subTest(case=label):
                self.check_example("stream-validation", {"items.json": content}, expected, fails=fails)

    def test_allowlist_filter(self) -> None:
        matched_number = {"id": 1, "name": "number"}
        matched_string = {"id": "4", "name": "string"}
        items = [
            {"id": [1, 2]}, {"id": "1"}, {"id": 4}, matched_number, {"id": None},
            {"name": "no ID"}, {"id": True}, {"id": {"value": 1}}, None, 1, matched_string,
        ]
        input_file = {"input.json": json.dumps({"items": items}).encode("utf-8")}
        cases = (
            ("array ID does not match scalar entries", b"[1, 2, 3]", [matched_number], False),
            ("numbers and strings are distinct", b'[1, "4"]', [matched_number, matched_string], False),
            ("empty allowlist", b"[]", [], False),
            ("no matching IDs", b"[99]", [], False),
            ("empty allowlist file", b"", [], True),
            ("multiple top-level values", b"[1]\n[]", [], True),
            ("top-level object", b'{"id": 1}', [], True),
            ("null member", b"[1, null]", [], True),
            ("boolean member", b"[1, true]", [], True),
            ("array member", b"[1, [1, 2]]", [], True),
            ("object member", b"[1, {}]", [], True),
            ("malformed tail", b"[1]\n[", [], True),
        )
        for label, allowlist, expected, fails in cases:
            with self.subTest(case=label):
                self.check_example(
                    "allowlist-filter", {**input_file, "allowlist.json": allowlist}, expected, fails=fails
                )

    def test_jsonl_line_count(self) -> None:
        cases = (
            ("empty file", b"", [0], False),
            ("false, true and null records", b"false\ntrue\nnull\n", [3], False),
            ("CRLF and no final newline", b'{"id": 1}\r\n[2]\r\n"last"', [3], False),
            ("escaped Ctrl-Z", b'"\\u001a"\n', [1], False),
            ("blank line", b"{}\n\n[]\n", [], True),
            ("whitespace-only line", b"{}\n \t\r\n[]\n", [], True),
            ("multiple values on one line", b"{} []\n", [], True),
            ("JSON value spanning lines", b'[\n  "item"\n]\n', [], True),
            ("malformed final line", b'{}\n{"id":', [], True),
            ("raw Ctrl-Z after a valid value", b"true\nfalse\x1a\n", [], True),
        )
        for label, content, expected, fails in cases:
            with self.subTest(case=label):
                self.check_example("jsonl-line-count", {"file.jsonl": content}, expected, fails=fails)


if __name__ == "__main__":
    unittest.main(verbosity=2)
