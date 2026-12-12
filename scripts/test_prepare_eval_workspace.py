#!/usr/bin/env python3
"""Test the inputs and grading output of the local eval workspace generator."""

from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from prepare_eval_workspace import prepare_workspace, slug


REPO_ROOT = Path(__file__).resolve().parents[1]
MODES = ("with_skill", "without_skill")
PROMPT = "Count the records in the provided input."
EXPECTED_OUTPUT = "GRADING_EXPECTED_SENTINEL"
ASSERTION = "GRADING_ASSERTION_SENTINEL"


def make_case(case_id: str | int, files: list[str] | None = None) -> dict[str, object]:
    case: dict[str, object] = {"id": case_id, "prompt": PROMPT, "expected_output": EXPECTED_OUTPUT}
    if files is not None:
        case["files"] = files
    return case


def file_fingerprint(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(64 * 1024), b""):
            digest.update(chunk)
    return path.stat().st_size, digest.hexdigest()


class PrepareEvalWorkspaceTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.skill_path = self.root / "installed-skill"
        self.skill_path.mkdir()
        (self.skill_path / "SKILL.md").write_text("# Test skill\n", encoding="utf-8")
        self.evals_path = self.root / "source-evals" / "evals.json"
        self.evals_path.parent.mkdir()
        self.fixtures_path = self.evals_path.parent / "fixtures"
        self.out = self.root / "workspace"

    def prepare(self, *cases: dict[str, object]) -> None:
        self.evals_path.write_text(
            json.dumps({"skill_name": "jq-cli", "evals": cases}), encoding="utf-8"
        )
        with redirect_stdout(StringIO()):
            prepare_workspace(self.evals_path, self.skill_path, self.out)

    def write_fixture(self, case_slug: str, relative_path: str, content: bytes) -> Path:
        path = self.fixtures_path / case_slug / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def assert_empty_output(self) -> None:
        if self.out.exists():
            self.assertEqual(list(self.out.iterdir()), [])

    def test_task_inputs_match_and_grading_stays_outside_run_directories(self) -> None:
        relative_path = "nested/records.jsonl"
        self.write_fixture("count-records", relative_path, b'{"id":1}\n')
        case = make_case("Count Records", [relative_path])
        case["assertions"] = [ASSERTION]

        self.prepare(case)

        self.assertEqual(
            {path.name for path in self.out.iterdir()},
            {"count-records", "grading", "manifest.json", "README.md"},
        )
        case_root = self.out / "count-records"
        self.assertEqual({path.name for path in case_root.iterdir()}, set(MODES))
        with_skill_task = case_root / "with_skill" / "TASK.md"
        without_skill_task = case_root / "without_skill" / "TASK.md"
        self.assertEqual(file_fingerprint(with_skill_task), file_fingerprint(without_skill_task))
        manifest_path = self.out / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertNotIn("evals_path", manifest)
        self.assertNotIn("expected_output", manifest["cases"][0])
        self.assertNotIn("assertions", manifest["cases"][0])
        grading_directory = self.out / "grading"
        self.assertEqual([path.name for path in grading_directory.iterdir()], ["count-records.md"])
        grading = (grading_directory / "count-records.md").read_text(encoding="utf-8")
        self.assertIn(EXPECTED_OUTPUT, grading)
        self.assertIn(ASSERTION, grading)

        for mode in MODES:
            run_directory = case_root / mode
            with self.subTest(mode=mode):
                self.assertEqual(
                    {
                        path.relative_to(run_directory).as_posix()
                        for path in run_directory.rglob("*")
                        if path.is_file()
                    },
                    {"TASK.md", relative_path},
                )
                task = (run_directory / "TASK.md").read_text(encoding="utf-8")
                self.assertIn(PROMPT, task)
                self.assertIn(relative_path, task)
                self.assertNotIn(self.skill_path.as_posix(), task)
                self.assertNotIn(str(self.skill_path), task)
                for name in MODES:
                    self.assertNotIn(name, task)

        for path in (with_skill_task, without_skill_task, manifest_path, self.out / "README.md"):
            with self.subTest(path=path.relative_to(self.out)):
                contents = path.read_text(encoding="utf-8")
                self.assertNotIn(EXPECTED_OUTPUT, contents)
                self.assertNotIn(ASSERTION, contents)
                self.assertNotIn(self.evals_path.as_posix(), contents)
                self.assertNotIn(str(self.evals_path), contents)

    def test_fixture_copies_preserve_bytes_and_are_independent(self) -> None:
        relative_path = "nested/input.jsonl"
        source = self.write_fixture("copy-test", relative_path, b'{"name":"\xe9\x9b\xaa"}\r\nfalse')
        original = file_fingerprint(source)

        self.prepare(make_case("copy-test", [relative_path]))

        with_skill = self.out / "copy-test" / "with_skill" / relative_path
        without_skill = self.out / "copy-test" / "without_skill" / relative_path
        self.assertEqual(file_fingerprint(with_skill), original)
        self.assertEqual(file_fingerprint(without_skill), original)
        with_skill.write_bytes(b'{"name":"changed"}\n')
        self.assertNotEqual(file_fingerprint(with_skill), original)
        self.assertEqual(file_fingerprint(without_skill), original)
        self.assertEqual(file_fingerprint(source), original)

    def test_legacy_case_can_omit_files_and_assertions(self) -> None:
        self.prepare(make_case(1))

        for mode in MODES:
            run_directory = self.out / "1" / mode
            with self.subTest(mode=mode):
                self.assertEqual([path.name for path in run_directory.iterdir()], ["TASK.md"])
                self.assertIn(PROMPT, (run_directory / "TASK.md").read_text(encoding="utf-8"))
        grading = (self.out / "grading" / "1.md").read_text(encoding="utf-8")
        self.assertIn(EXPECTED_OUTPUT, grading)

    def test_slug_collision_reports_both_ids_before_writing(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            self.prepare(make_case("A B"), make_case("a-b"))

        self.assertIn("A B", str(raised.exception))
        self.assertIn("a-b", str(raised.exception))
        self.assert_empty_output()

    def test_reserved_slugs_are_rejected_before_writing(self) -> None:
        for case_id in ("README.md", "manifest.json", "grading"):
            with self.subTest(case_id=case_id):
                with self.assertRaises(SystemExit):
                    self.prepare(make_case("valid"), make_case(case_id))
                self.assert_empty_output()

    def test_invalid_fixture_paths_are_rejected_before_writing(self) -> None:
        outside = self.write_fixture("shared", "input.json", b"{}\n")
        for filename in ("nested/input.json", "task.MD", "duplicate.json", "DUPLICATE.json"):
            self.write_fixture("invalid", filename, b"{}\n")
        # A backslash is a literal filename character on non-Windows filesystems.
        self.write_fixture("invalid", r"nested\input.json", b"{}\n")
        cases = (
            ("absolute", [outside.as_posix()]),
            ("parent traversal", ["../shared/input.json"]),
            ("backslash", [r"nested\input.json"]),
            ("generated task name", ["task.MD"]),
            ("case-insensitive duplicate", ["duplicate.json", "DUPLICATE.json"]),
            ("missing fixture", ["missing.json"]),
        )
        for label, files in cases:
            with self.subTest(label=label):
                with self.assertRaises(SystemExit):
                    self.prepare(make_case("valid"), make_case("invalid", files))
                self.assert_empty_output()

    def test_default_cli_prepares_all_repository_eval_inputs(self) -> None:
        evals_path = REPO_ROOT / "evals" / "evals.json"
        installed_evals = REPO_ROOT / "skills" / "jq-cli" / "evals"
        self.assertFalse(any(installed_evals.rglob("*")), "eval material must be outside the skill")
        cases = json.loads(evals_path.read_text(encoding="utf-8"))["evals"]
        self.assertEqual(len(cases), 7)

        result = subprocess.run(
            [sys.executable, "-B", "scripts/prepare_eval_workspace.py", "--out", str(self.out)],
            cwd=REPO_ROOT, capture_output=True, check=False, timeout=30,
        )
        self.assertEqual(result.returncode, 0, f"stdout={result.stdout!r}, stderr={result.stderr!r}")

        for case in cases:
            case_slug = slug(str(case["id"]))
            with self.subTest(case=case_slug):
                self.assertTrue(case.get("files"), "the case must declare its input files")
                self.assertTrue((self.out / "grading" / f"{case_slug}.md").is_file())
                for filename in case["files"]:
                    source = evals_path.parent / "fixtures" / case_slug / filename
                    source_fingerprint = file_fingerprint(source)
                    for mode in MODES:
                        copied = self.out / case_slug / mode / filename
                        self.assertEqual(file_fingerprint(copied), source_fingerprint, str(copied))


if __name__ == "__main__":
    unittest.main()
