#!/usr/bin/env python3
"""Exercise the skill package validator against disposable copies of the package."""

from importlib.util import find_spec
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest


REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_PATH = Path("skills", "jq-cli")
EVALS_PATH = Path("evals", "evals.json")
HAS_VALIDATOR_DEPS = all(find_spec(module) is not None for module in ("yaml", "markdown_it"))

if HAS_VALIDATOR_DEPS:
    from validate_skill_package import validate_package


@unittest.skipUnless(HAS_VALIDATOR_DEPS, "PyYAML and markdown-it-py are required")
class ValidateSkillPackageTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.skill = self.root / SKILL_PATH
        self.skill_md = self.skill / "SKILL.md"
        self.openai_yaml = self.skill / "agents" / "openai.yaml"
        self.evals_json = self.root / EVALS_PATH
        shutil.copytree(REPO_ROOT / SKILL_PATH, self.skill)
        shutil.copyfile(REPO_ROOT / "LICENSE", self.root / "LICENSE")
        self.evals_json.parent.mkdir()
        shutil.copyfile(REPO_ROOT / EVALS_PATH, self.evals_json)

    def assert_problem(self, filename: str) -> None:
        problems = validate_package(self.root)
        self.assertTrue(any(filename in problem for problem in problems), problems)

    def append_markdown(self, path: Path, markdown: str) -> None:
        with path.open("a", encoding="utf-8") as stream:
            stream.write(f"\n\n{markdown}\n")

    def test_valid_package(self) -> None:
        self.assertEqual(validate_package(self.root), [])

    def test_missing_reference(self) -> None:
        (self.skill / "references" / "execution.md").unlink()

        self.assert_problem("execution.md")

    def test_broken_reference_style_link_in_reference(self) -> None:
        path = self.skill / "references" / "gotchas.md"
        self.append_markdown(path, "See [the guide][local-guide].\n\n[local-guide]: missing-guide.md")

        self.assert_problem("gotchas.md")

    def test_missing_heading_anchor(self) -> None:
        self.append_markdown(self.skill_md, "[Missing heading](references/execution.md#missing-heading)")

        self.assert_problem("SKILL.md")

    def test_relative_link_cannot_leave_installed_skill(self) -> None:
        self.append_markdown(self.skill_md, "[Repository license](../../LICENSE)")

        self.assert_problem("SKILL.md")

    def test_external_links_and_fenced_code_are_ignored(self) -> None:
        self.append_markdown(
            self.skill_md,
            "[External](https://example.com/nonexistent.md#missing)\n\n"
            "```markdown\n[Example](missing.md#missing)\n```",
        )

        self.assertEqual(validate_package(self.root), [])

    def test_wrong_frontmatter_name(self) -> None:
        original = self.skill_md.read_text(encoding="utf-8")
        updated, count = re.subn(r"(?m)^name:.*$", "name: jq-cli-extra", original, count=1)
        self.assertEqual(count, 1)
        self.skill_md.write_text(updated, encoding="utf-8")

        self.assert_problem("SKILL.md")

    def test_wrong_eval_skill_name(self) -> None:
        content = json.loads(self.evals_json.read_text(encoding="utf-8"))
        content["skill_name"] = "jq-cli-extra"
        self.evals_json.write_text(json.dumps(content), encoding="utf-8")

        self.assert_problem("evals.json")

    def test_default_prompt_requires_the_exact_skill_mention(self) -> None:
        original = self.openai_yaml.read_text(encoding="utf-8")
        self.assertIn("$jq-cli", original)
        self.openai_yaml.write_text(original.replace("$jq-cli", "$jq-cli-extra"), encoding="utf-8")

        self.assert_problem("openai.yaml")

    def test_malformed_yaml_and_json(self) -> None:
        for path, malformed in (
            (self.skill_md, "---\nname: [jq-cli\n---\n"),
            (self.openai_yaml, "interface: [\n"),
            (self.evals_json, '{"skill_name":'),
        ):
            with self.subTest(path=path.name):
                original = path.read_text(encoding="utf-8")
                path.write_text(malformed, encoding="utf-8")
                try:
                    self.assert_problem(path.name)
                finally:
                    path.write_text(original, encoding="utf-8")

    def test_missing_license_fails_validation_and_cli(self) -> None:
        (self.skill / "LICENSE").unlink()

        self.assert_problem("LICENSE")
        result = subprocess.run(
            [sys.executable, "-B", "scripts/validate_skill_package.py", "--root", str(self.root)],
            cwd=REPO_ROOT, capture_output=True, text=True, check=False, timeout=30,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("LICENSE", result.stdout + result.stderr)

    def test_same_size_license_with_different_bytes(self) -> None:
        with (self.skill / "LICENSE").open("r+b") as stream:
            first_byte = stream.read(1)
            self.assertEqual(len(first_byte), 1)
            stream.seek(0)
            stream.write(bytes([first_byte[0] ^ 1]))

        self.assert_problem("LICENSE")


if __name__ == "__main__":
    unittest.main()
