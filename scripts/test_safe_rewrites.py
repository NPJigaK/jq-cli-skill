#!/usr/bin/env python3
"""Run the safe file rewrite examples from the jq execution reference."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest


REFERENCE = Path(__file__).resolve().parents[1] / "skills/jq-cli/references/execution.md"
POWERSHELL_OPTIONS = ["-NoLogo", "-NoProfile", "-NonInteractive"]


def extract_examples() -> dict[str, str]:
    reference = REFERENCE.read_text(encoding="utf-8")
    section = re.search(r"^## Safe File Writes\n(.*?)(?=^## |\Z)", reference, re.M | re.S)
    if section is None:
        raise AssertionError("Missing the Safe File Writes section")

    examples = {}
    for shell in ("bash", "powershell"):
        blocks = re.findall(
            rf"^<!-- test:rewrite-{shell} -->\n\n*```{shell}\n(.*?)^```$",
            section[1],
            re.M | re.S,
        )
        if len(blocks) != 1:
            raise AssertionError(f"Expected one marked {shell} example, found {len(blocks)}")
        examples[shell] = blocks[0]
    return examples


def find_bash() -> str | None:
    if os.name != "nt":
        return shutil.which("bash")

    # The WindowsApps bash.exe launches WSL. Use Git for Windows on this filesystem.
    git = shutil.which("git")
    roots = list(Path(git).resolve().parents[1:3]) if git else []
    for variable in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.environ.get(variable)
        if base:
            folder = "Programs/Git" if variable == "LOCALAPPDATA" else "Git"
            roots.append(Path(base) / folder)
    for root in roots:
        bash = root / "bin/bash.exe"
        if bash.is_file():
            return str(bash)
    return None


def find_powershell() -> str | None:
    pwsh = shutil.which("pwsh")
    if pwsh is None:
        return None
    check_version = "exit [int]($PSVersionTable.PSVersion -lt [version]'7.4')"
    try:
        version = subprocess.run(
            [pwsh, *POWERSHELL_OPTIONS, "-Command", check_version],
            capture_output=True, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return pwsh if version.returncode == 0 else None


def fingerprint(path: Path) -> tuple[int, str]:
    contents = path.read_bytes()
    return len(contents), hashlib.sha256(contents).hexdigest()


class SafeRewriteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.bash = find_bash()
        cls.pwsh = find_powershell()
        if not (cls.bash or cls.pwsh):
            raise AssertionError("Bash (Git for Windows on Windows) or PowerShell 7.4+ is required")
        cls.examples = extract_examples()

    def test_bash(self) -> None:
        if not self.bash:
            self.skipTest("Bash (Git for Windows on Windows) is unavailable")
        self.check_examples("bash", [self.bash, "--noprofile", "--norc"], "sh")

    def test_powershell(self) -> None:
        if not self.pwsh:
            self.skipTest("PowerShell 7.4+ is unavailable")
        self.check_examples("powershell", [self.pwsh, *POWERSHELL_OPTIONS, "-File"], "ps1")

    def check_examples(self, shell: str, command: list[str], extension: str) -> None:
        alpha = {"id": 1, "name": "Café 日本語", "details": {"active": True}}
        beta = {"id": 1, "name": "alternate"}
        gamma = {"id": 2, "name": "last"}
        unsorted = {"source": "fixture", "items": [gamma, alpha, beta, alpha], "extra": [None]}
        sorted_data = {**unsorted, "items": [alpha, beta, alpha, gamma]}
        empty = {"source": "escaped \x00 and \x1a", "items": []}
        successes = (("sort and preserve data", unsorted, sorted_data), ("empty items", empty, empty))
        for name, source, expected in successes:
            with self.subTest(case=name):
                content = json.dumps(source, ensure_ascii=False).encode("utf-8")
                self.check_rewrite(shell, command, extension, content, expected)
        with self.subTest(case="fixed temp name is a hard link to the input"):
            content = json.dumps(unsorted, ensure_ascii=False).encode("utf-8")
            self.check_rewrite(shell, command, extension, content, sorted_data, temp_is_hardlink=True)
        with self.subTest(case="valid but incomplete output must fail validation"):
            self.check_rewrite(
                shell, command, extension, json.dumps(unsorted).encode(), None, drop_metadata=True
            )

        rejected = {
            "empty file": b"",
            "multiple valid values": b'{"items": []}\n{"items": []}\n',
            "invalid first value with valid second": b'{}\n{"items": []}\n',
            "malformed tail": b'{"items": []}\n{"items":',
            "raw NUL": b'{"items":[]}\x00{"items":[]}',
            "raw Ctrl-Z": b'{"items":[]}\x1a{"items":[]}',
            "missing items": b'{}',
            "non-array items": b'{"items": {}}',
            "null items": b'{"items": null}',
            "non-object item": b'{"items": [3]}',
            "missing id": b'{"items": [{"name": "missing"}]}',
            "null id": b'{"items": [{"id": null}]}',
        }
        for name, content in rejected.items():
            with self.subTest(case=name):
                self.check_rewrite(shell, command, extension, content, None)

    def check_rewrite(
        self, shell: str, command: list[str], extension: str,
        content: bytes, expected: dict[str, object] | None,
        *, temp_is_hardlink: bool = False, drop_metadata: bool = False,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            script = root / f"rewrite.{extension}"
            example = self.examples[shell]
            if drop_metadata:
                # Fault injection changes only the producer, leaving the check intact.
                sort_filter = ".items |= sort_by(.id)"
                self.assertIn(sort_filter, example)
                example = example.replace(sort_filter, sort_filter + " | del(.source)", 1)
            script.write_text(example, encoding="utf-8", newline="\n")
            workdir = root / "rewrite workspace 日本語"
            workdir.mkdir()
            data = workdir / "data.json"
            data.write_bytes(content)
            original = fingerprint(data)
            alias = workdir / "original-link.json"
            os.link(data, alias)
            existing_temp = workdir / "data.json.tmp"
            if temp_is_hardlink:
                os.link(data, existing_temp)
            else:
                existing_temp.write_bytes(b"pre-existing file\n")
            original_temp = fingerprint(existing_temp)

            result = subprocess.run(
                [*command, f"../{script.name}"],
                cwd=workdir,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                check=False,
                timeout=30,
            )
            output = result.stdout + result.stderr
            if expected is None:
                self.assertNotEqual(result.returncode, 0, output)
                self.assertEqual(fingerprint(data), original)
                self.assertTrue(data.samefile(alias))
            else:
                self.assertEqual(result.returncode, 0, output)
                self.assertEqual(json.loads(data.read_text(encoding="utf-8")), expected)
                self.assertFalse(data.samefile(alias))
            self.assertEqual(fingerprint(alias), original)
            self.assertEqual(fingerprint(existing_temp), original_temp)
            if temp_is_hardlink:
                self.assertTrue(existing_temp.samefile(alias))
            self.assertEqual(set(workdir.iterdir()), {data, alias, existing_temp})


if __name__ == "__main__":
    unittest.main(verbosity=2)
