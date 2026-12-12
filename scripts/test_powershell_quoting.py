#!/usr/bin/env python3
"""Run the marked jq argument examples from the PowerShell quoting reference."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from test_safe_rewrites import POWERSHELL_OPTIONS, fingerprint


REFERENCE = Path(__file__).resolve().parents[1] / "skills/jq-cli/references/quoting.md"
WINDOWS = os.name == "nt"
STATUS_CASES = {
    "empty": "",
    "spaces": "two words",
    "embedded quotes": 'a"b"c',
    "spaces and trailing backslash": "path with spaces\\",
    "Japanese": "日本語",
    "CRLF": "first\r\nsecond",
}
CONTROL_CASES = {"NUL": "first\x00second", "Ctrl-Z": "first\x1asecond"}


def require_shell(name: str, version: str, supported: str) -> str:
    shell = shutil.which(name)
    if shell is None:
        raise AssertionError(f"{name} ({version}) is required")
    command = f"if ({supported}) {{ exit 0 }}; $PSVersionTable.PSVersion.ToString(); exit 1"
    result = subprocess.run(
        [shell, *POWERSHELL_OPTIONS, "-Command", command], capture_output=True, timeout=30,
    )
    if result.returncode != 0:
        raise AssertionError(f"{name} ({version}) is required: {result.stdout!r} {result.stderr!r}")
    return shell


class PowerShellQuotingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pwsh = require_shell("pwsh", "7.3+", "$PSVersionTable.PSVersion -ge [version]'7.3'")
        if WINDOWS:
            cls.windows_powershell = require_shell(
                "powershell", "5.1",
                "$PSVersionTable.PSVersion.Major -eq 5 -and $PSVersionTable.PSVersion.Minor -eq 1",
            )
        reference = REFERENCE.read_text(encoding="utf-8")
        cls.examples = {}
        for name in ("modern", "rawfile"):
            blocks = re.findall(
                rf"^<!-- test:powershell-{name}-arg -->\n\n*```powershell\n(.*?)^```$",
                reference, re.M | re.S,
            )
            if len(blocks) != 1:
                raise AssertionError(f"Expected one marked PowerShell {name} example, found {len(blocks)}")
            cls.examples[name] = blocks[0]

    def test_standard(self) -> None:
        self.check_cases(self.pwsh, "Standard", "modern")

    @unittest.skipUnless(WINDOWS, "Windows native argument passing is tested on Windows")
    def test_windows(self) -> None:
        self.check_cases(self.pwsh, "Windows", "modern")

    def test_legacy(self) -> None:
        self.check_cases(self.pwsh, "Legacy", "rawfile")

    @unittest.skipUnless(WINDOWS, "Windows PowerShell 5.1 is tested on Windows")
    def test_windows_powershell_51(self) -> None:
        self.check_cases(self.windows_powershell, None, "rawfile")

    def check_cases(self, shell: str, mode: str | None, example: str) -> None:
        statuses = {**STATUS_CASES, **CONTROL_CASES} if example == "rawfile" else STATUS_CASES
        matches = {label: {"id": label, "status": status} for label, status in statuses.items()}
        items = [
            *matches.values(),
            {"id": "quotes stripped", "status": "abc"},
            {"id": "null status", "status": None},
            {"id": "missing status"},
        ]
        original = json.dumps({"items": items}, ensure_ascii=False).encode("utf-8")
        for label, status in statuses.items():
            with self.subTest(case=label):
                self.check_example(shell, mode, example, original, [matches[label]], status=status)
        with self.subTest(case="no match"):
            self.check_example(shell, mode, example, original, [], status="not in the input")
        with self.subTest(case="unset"):
            self.check_example(shell, mode, example, original, [], fails=True)
        with self.subTest(case="null"):
            self.check_example(shell, mode, example, original, [], assign_null=True, fails=True)
        if example == "rawfile":
            with self.subTest(case="malformed JSON"):
                self.check_example(shell, mode, example, b'{"items": [', [], status="日本語", fails=True)
        else:
            with self.subTest(case="NUL rejected"):
                self.check_example(shell, mode, example, original, [], status=CONTROL_CASES["NUL"], fails=True)

    def check_example(
        self, shell: str, mode: str | None, example: str, original: bytes,
        expected: list[dict[str, str]], *, status: str | None = None,
        assign_null: bool = False, fails: bool = False,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workdir = Path(directory) / "quoting workspace 日本語"
            tempdir = workdir / "temp"
            tempdir.mkdir(parents=True)
            files = {"input.json": original, "temp/keep.txt": b"existing temporary-directory file"}
            setup = ["[Console]::OutputEncoding = [System.Text.Encoding]::UTF8"]
            if mode is not None:
                setup.append(f"$PSNativeCommandArgumentPassing = '{mode}'")
            if status is not None:
                files["status.txt"] = status.encode("utf-8")
                setup.append("$status = [IO.File]::ReadAllText((Join-Path $PWD 'status.txt'))")
            elif assign_null:
                setup.append("$status = $null")
            script = "\n".join([*setup, self.examples[example]])
            files["example.ps1"] = script.encode("utf-8-sig")
            for filename, contents in files.items():
                (workdir / filename).write_bytes(contents)
            originals = {workdir / name: fingerprint(workdir / name) for name in files}

            env = {**os.environ, **dict.fromkeys(("TEMP", "TMP", "TMPDIR"), str(tempdir))}
            result = subprocess.run(
                [shell, *POWERSHELL_OPTIONS, "-File", "example.ps1"],
                cwd=workdir, env=env, capture_output=True, timeout=30,
            )
            diagnostic = f"stdout={result.stdout!r}, stderr={result.stderr!r}"
            if fails:
                self.assertNotEqual(result.returncode, 0, diagnostic)
            else:
                self.assertEqual(result.returncode, 0, diagnostic)
            lines = result.stdout.splitlines()
            self.assertEqual(len(lines), len(expected), diagnostic)
            self.assertEqual([json.loads(line.decode("utf-8")) for line in lines], expected, diagnostic)
            self.assertEqual(set(workdir.rglob("*")), {tempdir, *originals})
            for path, original_fingerprint in originals.items():
                self.assertEqual(fingerprint(path), original_fingerprint, path.name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
