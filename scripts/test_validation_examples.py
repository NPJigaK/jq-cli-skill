#!/usr/bin/env python3
"""Run the marked validation and preview examples from the jq execution reference."""

import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from test_safe_rewrites import REFERENCE, find_bash, fingerprint


PRIVATE_KEY = b"private_fixture_key_761b"
PRIVATE_VALUE = b"private_fixture_value_642a"
PRIVATE_INVALID_LITERAL = b"private_fixture_invalid_literal_815f"
PRIVATE_RECORDS = (
    b'{"%s":"%s%s"}\n[]\n"text"\n42\nfalse\n'
    % (PRIVATE_KEY, PRIVATE_VALUE, b"a" * (1024 * 1024))
)
PREVIEW_ERROR = b"Could not preview JSON input\n"
VALIDATION_ERROR = b"JSONL validation failed\n"


class ValidationExampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        bash = find_bash()
        if bash is None:
            raise AssertionError("Bash (Git for Windows on Windows) is required")
        cls.bash = bash
        reference = REFERENCE.read_text(encoding="utf-8")
        cls.examples = {}
        for name in (
            "stream-validation", "allowlist-filter", "jsonl-line-count",
            "stream-count-json-values", "stream-count-array", "preview-types", "validate-private-jsonl",
        ):
            blocks = re.findall(
                rf"^<!-- test:{name} -->\n\n*```bash\n(.*?)^```$", reference, re.M | re.S
            )
            if len(blocks) != 1:
                raise AssertionError(f"Expected one marked Bash example for {name}, found {len(blocks)}")
            cls.examples[name] = blocks[0]

    def run_example(
        self, name: str, root: Path, *, trace: bool = False,
    ) -> subprocess.CompletedProcess[bytes]:
        script = root / "example.sh"
        script.write_text(self.examples[name], encoding="utf-8", newline="\n")
        command = [self.bash, "--noprofile", "--norc"]
        if trace:
            command.append("-x")
        return subprocess.run(
            [*command, script.name], cwd=root, capture_output=True, check=False, timeout=30,
        )

    def check_example(
        self, name: str, files: dict[str, bytes], expected: list[object], *, fails: bool = False,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for filename, content in files.items():
                (root / filename).write_bytes(content)
            result = self.run_example(name, root)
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

    def check_private_example(
        self, name: str, content: bytes | None, *, stdout: bytes = b"", stderr: bytes = b"",
    ) -> None:
        for trace in (False, True):
            with self.subTest(trace=trace), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                records = root / "records.jsonl"
                expected_files = {root / "example.sh"}
                if content is not None:
                    records.write_bytes(content)
                    original = fingerprint(records)
                    expected_files.add(records)
                result = self.run_example(name, root, trace=trace)

                for channel, output in (("stdout", result.stdout), ("stderr", result.stderr)):
                    for marker in (PRIVATE_KEY, PRIVATE_VALUE, PRIVATE_INVALID_LITERAL):
                        self.assertFalse(marker in output, f"{name} leaked a fixture marker to {channel}")
                self.assertEqual(set(root.iterdir()), expected_files)
                if content is not None:
                    self.assertEqual(fingerprint(records), original)

                if stderr:
                    self.assertNotEqual(result.returncode, 0)
                else:
                    self.assertEqual(result.returncode, 0)
                self.assertLessEqual(len(result.stdout), 52)
                self.assertEqual(result.stdout, stdout)
                if trace:
                    self.assertIn(b"jq ", result.stderr)
                else:
                    self.assertEqual(result.stderr, stderr)

    def test_preview_types(self) -> None:
        five_types = b'["object","array","string","number","boolean"]\n'
        cases = (
            ("empty file", b"", b"[]\n", b""),
            ("short CRLF input with no final newline", b"null\r\nfalse", b'["null","boolean"]\n', b""),
            (
                "longest five type names with a sixth value",
                b"true\n" * 5 + b"null", b'["boolean","boolean","boolean","boolean","boolean"]\n', b"",
            ),
            (
                "large first value and malformed sixth record",
                PRIVATE_RECORDS + PRIVATE_INVALID_LITERAL, five_types, b"",
            ),
            ("malformed second record", b"false\n" + PRIVATE_INVALID_LITERAL, b"", PREVIEW_ERROR),
            ("missing file", None, b"", PREVIEW_ERROR),
        )
        for label, content, stdout, stderr in cases:
            with self.subTest(case=label):
                self.check_private_example("preview-types", content, stdout=stdout, stderr=stderr)

    def test_validate_private_jsonl(self) -> None:
        cases = (
            ("empty file", b"", b""),
            ("CRLF and no final newline", b"null\r\nfalse\r\ntrue", b""),
            ("large first value", PRIVATE_RECORDS, b""),
            ("malformed sixth record", PRIVATE_RECORDS + PRIVATE_INVALID_LITERAL, VALIDATION_ERROR),
            ("blank line", b"{}\n\n[]\n", VALIDATION_ERROR),
            ("multiple values on one line", b"{} []\n", VALIDATION_ERROR),
            ("JSON value spanning lines", b'[\n  "item"\n]\n', VALIDATION_ERROR),
            ("raw Ctrl-Z after a valid value", b"true\nfalse\x1a\n", VALIDATION_ERROR),
            ("missing file", None, VALIDATION_ERROR),
        )
        for label, content, stderr in cases:
            with self.subTest(case=label):
                self.check_private_example("validate-private-jsonl", content, stderr=stderr)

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

    def test_stream_counts_agree(self) -> None:
        mixed_values = [None, [], {}, {"nested": [1, [], {"key": 9}]}, [True], "日本語", 0, False]
        cases = (
            ("empty", []),
            ("mixed JSON values", mixed_values),
            ("last element is a nested array", [0, [1, [2, []]]]),
            ("last element is a nested object", [0, {"nested": {"empty": []}}]),
            ("last element is an empty array", [0, []]),
            ("last element is an empty object", [0, {}]),
        )
        for label, items in cases:
            jsonl = "".join(f"{json.dumps(item, ensure_ascii=False)}\n" for item in items).encode("utf-8")
            array = json.dumps(items, ensure_ascii=False, indent=2).encode("utf-8")
            with self.subTest(case=label, example="stream-count-json-values"):
                self.check_example("stream-count-json-values", {"file.jsonl": jsonl}, [len(items)])
            with self.subTest(case=label, example="stream-count-array"):
                self.check_example("stream-count-array", {"items.json": array}, [len(items)])

    def test_stream_count_json_values_accepts_whitespace_between_values(self) -> None:
        content = b'\n  null {\n  "nested": [1, 2]\n}\n\nfalse'
        self.check_example("stream-count-json-values", {"file.jsonl": content}, [3])

    def test_stream_count_json_values_rejects_malformed_input(self) -> None:
        cases = (
            ("malformed value after valid records", b'null\nfalse\n{"id":'),
            ("raw Ctrl-Z after a valid record", b"true\n\x1a"),
        )
        for label, content in cases:
            with self.subTest(case=label):
                self.check_example("stream-count-json-values", {"file.jsonl": content}, [], fails=True)

    def test_stream_count_array_rejects_invalid_input(self) -> None:
        cases = (
            ("empty file", b""),
            ("whitespace-only file", b" \t\r\n"),
            ("scalar root", b"null"),
            ("empty object root", b"{}"),
            ("nonempty object root", b'{"nested": [1]}'),
            ("empty array then nonempty array", b"[]\n[1]"),
            ("nonempty array then empty array", b"[1]\n[]"),
            ("two nonempty arrays", b"[1]\n[2]"),
            ("two empty arrays", b"[]\n[]"),
            ("array then scalar", b"[1]\nnull"),
            ("truncated array after nested element", b'[1, {"nested": []}'),
            ("malformed input after closed array", b"[1]\n["),
            ("raw Ctrl-Z after closed array", b"[1]\n\x1a"),
        )
        for label, content in cases:
            with self.subTest(case=label):
                self.check_example("stream-count-array", {"items.json": content}, [], fails=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
