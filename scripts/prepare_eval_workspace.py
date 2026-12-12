#!/usr/bin/env python3
"""Prepare local jq-cli skill evaluation run directories."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path, PurePosixPath
from typing import Any


TOP_LEVEL_KEYS = {"skill_name", "evals"}
EVAL_KEYS = {"id", "prompt", "expected_output", "files", "assertions"}
WORKSPACE_NAMES = {"grading", "manifest.json", "readme.md"}
INVALID_PATH_CHARS = re.compile(r'[<>:"\\|?*\x00-\x1f]')
WINDOWS_DEVICE_NAME = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]) *(?:\.|$)", re.I)


def fail(message: str) -> None:
    raise SystemExit(f"error: {message}")


def slug(value: str) -> str:
    normalized = re.sub(r"[^A-Za-z0-9._-]+", "-", value.strip()).strip("-._")
    return normalized.lower() or "eval-case"


def load_cases(path: Path) -> tuple[str, list[dict[str, Any]]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        fail(f"{path} is not valid JSON: {exc}")

    if not isinstance(data, dict):
        fail("evals file must be a JSON object")

    extra_top_keys = sorted(set(data) - TOP_LEVEL_KEYS)
    if extra_top_keys:
        fail(f"unexpected top-level keys: {', '.join(extra_top_keys)}")

    skill_name = data.get("skill_name")
    if skill_name != "jq-cli":
        fail("skill_name must be jq-cli")

    cases = data.get("evals")
    if not isinstance(cases, list) or not cases:
        fail("evals must be a non-empty array")

    seen_ids: set[str] = set()
    normalized_cases: list[dict[str, Any]] = []
    for index, case in enumerate(cases):
        if not isinstance(case, dict):
            fail(f"evals[{index}] must be an object")

        extra_case_keys = sorted(set(case) - EVAL_KEYS)
        if extra_case_keys:
            fail(f"evals[{index}] has unexpected keys: {', '.join(extra_case_keys)}")

        missing = sorted({"id", "prompt", "expected_output"} - set(case))
        if missing:
            fail(f"evals[{index}] is missing required keys: {', '.join(missing)}")

        case_id = case["id"]
        if type(case_id) not in (str, int) or str(case_id).strip() == "":
            fail(f"evals[{index}].id must be a non-empty string or integer")

        case_id_text = str(case_id)
        if case_id_text in seen_ids:
            fail(f"duplicate eval id: {case_id_text}")
        seen_ids.add(case_id_text)

        prompt = case["prompt"]
        expected_output = case["expected_output"]
        if not isinstance(prompt, str) or prompt.strip() == "":
            fail(f"evals[{index}].prompt must be a non-empty string")
        if not isinstance(expected_output, str) or expected_output.strip() == "":
            fail(f"evals[{index}].expected_output must be a non-empty string")

        files = case.get("files", [])
        if not isinstance(files, list) or any(not isinstance(item, str) for item in files):
            fail(f"evals[{index}].files must be an array of strings when present")

        assertions = case.get("assertions", [])
        if not isinstance(assertions, list) or any(
            not isinstance(item, str) or item.strip() == "" for item in assertions
        ):
            fail(f"evals[{index}].assertions must be an array of non-empty strings when present")

        normalized_case = {
            "id": case_id_text,
            "prompt": prompt,
            "expected_output": expected_output,
            "files": files,
        }
        if "assertions" in case:
            normalized_case["assertions"] = assertions

        normalized_cases.append(normalized_case)

    return skill_name, normalized_cases


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(text)


def fixture_files(case_dir: Path, case: dict[str, Any]) -> list[tuple[PurePosixPath, Path]]:
    files = []
    seen: set[str] = set()
    for name in case["files"]:
        relative = PurePosixPath(name)
        if (
            relative.is_absolute()
            or not relative.parts
            or relative.as_posix() != name
            or ".." in relative.parts
            or relative.parts[0].casefold() == "task.md"
            or any(
                INVALID_PATH_CHARS.search(part) or part.endswith((" ", "."))
                or WINDOWS_DEVICE_NAME.match(part)
                for part in relative.parts
            )
        ):
            fail(f"eval {case['id']}: invalid fixture path {name!r}")

        key = name.casefold()
        if any(
            key == other or key.startswith(other + "/") or other.startswith(key + "/")
            for other in seen
        ):
            fail(f"eval {case['id']}: conflicting fixture path {name!r}")
        seen.add(key)

        source = case_dir.joinpath(*relative.parts).resolve()
        if not source.is_relative_to(case_dir) or not source.is_file():
            fail(f"eval {case['id']}: fixture must be a file within {case_dir}: {name!r}")
        files.append((relative, source))
    return files


def task_markdown(case: dict[str, Any]) -> str:
    file_block = "\n".join(f"- `{item}`" for item in case["files"]) or "- None"
    return f"""# Task

{case["prompt"]}

## Input files

{file_block}
"""


def grading_markdown(case: dict[str, Any]) -> str:
    assertions = case.get("assertions", [])
    assertions_block = ""
    if assertions:
        assertion_lines = "\n".join(f"- {item}" for item in assertions)
        assertions_block = f"""
## Assertions

{assertion_lines}
"""

    return f"""# {case["id"]}

## Expected Output

{case["expected_output"]}
{assertions_block}
"""


def workspace_readme(skill_path: Path, cases: list[dict[str, Any]]) -> str:
    case_lines = "\n".join(f"- `{case['directory']}/`" for case in cases)
    return f"""# jq-cli Eval Workspace

Run each mode in a fresh session with its own case subdirectory as the working
directory. Send that directory's `TASK.md` and use its local fixtures.

- `with_skill` uses the jq-cli skill from `{skill_path.as_posix()}`.
- `without_skill` uses a session where the jq-cli skill is unavailable.

Use the same client, model, shell, and jq version in both modes.

Give agents access only to their task directory and, for `with_skill`, the
chosen skill's runtime files. Keep `grading/` and the source evals outside
those accessible files. A working directory alone does not restrict
filesystem access.
Use the grading files after both runs to assess their saved results.

## Cases

{case_lines}
"""


def prepare_workspace(evals_path: Path, skill_path: Path, out_dir: Path) -> None:
    evals_path = evals_path.resolve()
    skill_path = skill_path.resolve()
    out_dir = out_dir.resolve()

    if not evals_path.is_file():
        fail(f"evals file does not exist: {evals_path}")
    if not (skill_path / "SKILL.md").is_file():
        fail(f"skill path must contain SKILL.md: {skill_path}")

    skill_name, cases = load_cases(evals_path)

    used_slugs: dict[str, str] = {}
    plan = []
    for case in cases:
        case_slug = slug(case["id"])
        if case_slug in WORKSPACE_NAMES or WINDOWS_DEVICE_NAME.match(case_slug):
            fail(f"eval {case['id']!r} uses reserved directory name {case_slug!r}")
        if case_slug in used_slugs:
            fail(f"eval IDs {used_slugs[case_slug]!r} and {case['id']!r} both map to {case_slug!r}")
        used_slugs[case_slug] = case["id"]
        fixtures = fixture_files(evals_path.parent / "fixtures" / case_slug, case)
        plan.append((case, case_slug, fixtures))

    if out_dir.is_relative_to(skill_path):
        fail(f"output directory must be outside the installable skill: {out_dir}")
    if out_dir.exists() and not out_dir.is_dir():
        fail(f"output path is not a directory: {out_dir}")
    if out_dir.exists() and any(out_dir.iterdir()):
        fail(f"output directory already exists and is not empty: {out_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)

    manifest_cases = []
    for case, case_slug, fixtures in plan:
        manifest_cases.append({"id": case["id"], "directory": case_slug, "files": case["files"]})
        task = task_markdown(case)
        for mode in ("with_skill", "without_skill"):
            task_dir = out_dir / case_slug / mode
            write_text(task_dir / "TASK.md", task)
            for relative, source in fixtures:
                destination = task_dir.joinpath(*relative.parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                with source.open("rb") as source_stream, destination.open("xb") as output_stream:
                    shutil.copyfileobj(source_stream, output_stream)
        write_text(out_dir / "grading" / f"{case_slug}.md", grading_markdown(case))

    write_text(out_dir / "README.md", workspace_readme(skill_path, manifest_cases))
    manifest = {
        "skill_name": skill_name,
        "skill_path": skill_path.as_posix(),
        "case_count": len(cases),
        "cases": manifest_cases,
    }
    # A complete workspace always has a manifest.
    write_text(out_dir / "manifest.json", json.dumps(manifest, indent=2) + "\n")

    print(f"Prepared {len(cases)} eval cases in {out_dir}")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Create local with-skill and baseline task directories from jq-cli evals.json."
    )
    parser.add_argument(
        "--evals",
        type=Path,
        default=Path("evals/evals.json"),
        help="Path to evals.json.",
    )
    parser.add_argument(
        "--skill-path",
        type=Path,
        default=Path("skills/jq-cli"),
        help="Path to the skill under evaluation.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Empty output directory for the prepared eval workspace.",
    )
    args = parser.parse_args(argv)

    try:
        prepare_workspace(args.evals, args.skill_path, args.out)
    except (OSError, UnicodeError) as exc:
        fail(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
