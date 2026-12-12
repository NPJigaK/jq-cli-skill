#!/usr/bin/env python3
"""Validate the installable jq-cli skill and its repository metadata."""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path, PureWindowsPath
from urllib.parse import unquote, urlsplit

import yaml
from markdown_it import MarkdownIt
from markdown_it.token import Token

if __package__:
    from .prepare_eval_workspace import load_cases
else:
    from prepare_eval_workspace import load_cases


SKILL_NAME = "jq-cli"
REQUIRED_REFERENCES = ("execution.md", "gotchas.md", "quoting.md")
FRONTMATTER = re.compile(r"\A---[ \t]*\n(.*?)^---[ \t]*(?:\n|\Z)", re.M | re.S)
SKILL_NAME_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
SKILL_MENTION = re.compile(r"(?<![\w$-])\$jq-cli(?![\w-])")


def read_text(path: Path, errors: list[str]) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        errors.append(f"{path.as_posix()}: {exc}")
        return None


def read_mapping(text: str, source: str, errors: list[str]) -> dict | None:
    try:
        data = yaml.safe_load(text)
    except (yaml.YAMLError, ValueError, OverflowError, RecursionError) as exc:
        errors.append(f"{source}: invalid YAML: {exc}")
        return None
    if not isinstance(data, dict):
        errors.append(f"{source}: expected a YAML mapping")
        return None
    return data


def validate_skill_metadata(metadata: dict, path: Path, errors: list[str]) -> None:
    source = path.as_posix()
    name = metadata.get("name")
    if not isinstance(name, str) or len(name) > 64 or not SKILL_NAME_PATTERN.fullmatch(name):
        errors.append(f"{source}: name must be 1-64 lowercase letters, digits, or single hyphens between words")
    elif name != path.parent.name:
        errors.append(f"{source}: name must match the package directory {path.parent.name!r}")

    description = metadata.get("description")
    if not isinstance(description, str) or not description.strip() or len(description) > 1024:
        errors.append(f"{source}: description must be a non-empty string of at most 1024 characters")
    if metadata.get("license") != "MIT":
        errors.append(f"{source}: license must be MIT")


def validate_agent(path: Path, errors: list[str]) -> None:
    text = read_text(path, errors)
    if text is None:
        return
    source = path.as_posix()
    data = read_mapping(text, source, errors)
    if data is None:
        return
    interface = data.get("interface")
    if not isinstance(interface, dict):
        errors.append(f"{source}: interface must be a mapping")
        return
    for field in ("display_name", "short_description", "default_prompt"):
        value = interface.get(field)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{source}: interface.{field} must be a non-empty string")
        elif field == "default_prompt" and not SKILL_MENTION.search(value):
            errors.append(f"{source}: interface.default_prompt must contain the $jq-cli token")


def sha256(path: Path) -> bytes:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(64 * 1024), b""):
            digest.update(chunk)
    return digest.digest()


def validate_license(root_license: Path, skill_license: Path, errors: list[str]) -> None:
    try:
        if not root_license.is_file():
            errors.append(f"{root_license.as_posix()}: required license file is missing")
            return
        if (
            root_license.stat().st_size != skill_license.stat().st_size
            or sha256(root_license) != sha256(skill_license)
        ):
            errors.append(f"{skill_license.as_posix()}: license must match {root_license.as_posix()}")
    except OSError as exc:
        errors.append(f"{skill_license.as_posix()}: could not compare license files: {exc}")


def require_package_file(path: Path, package: Path) -> Path:
    resolved = path.resolve()
    if not resolved.is_relative_to(package):
        raise ValueError("target is outside the skill package")
    if not resolved.is_file():
        raise ValueError("target file is missing")
    return resolved


def heading_anchors(tokens: list[Token]) -> set[str]:
    anchors: set[str] = set()
    for index, token in enumerate(tokens):
        if token.type != "heading_open":
            continue
        title = "".join(
            child.content
            for child in (tokens[index + 1].children or [])
            if child.type in ("text", "code_inline")
        )
        slug = re.sub(r"[^\w -]", "", title.strip().lower()).replace(" ", "-")
        anchor = slug
        suffix = 0
        while anchor in anchors:
            suffix += 1
            anchor = f"{slug}-{suffix}"
        anchors.add(anchor)
    return anchors


def validate_markdown(
    package: Path, skill_file: Path, sources: set[Path], errors: list[str]
) -> None:
    markdown = MarkdownIt("commonmark").enable("strikethrough")
    documents: dict[Path, tuple[list[Token], int] | None] = {}

    def parse(path: Path) -> tuple[list[Token], int] | None:
        if path not in documents:
            documents[path] = None
            text = read_text(path, errors)
            if text is None:
                return None
            line_offset = 0
            if path == skill_file:
                match = FRONTMATTER.match(text)
                source = f"{path.as_posix()}: frontmatter"
                if match is None:
                    errors.append(f"{source}: expected opening and closing --- lines")
                    return None
                metadata = read_mapping(match[1], source, errors)
                if metadata is not None:
                    validate_skill_metadata(metadata, path, errors)
                line_offset = text.count("\n", 0, match.end())
                text = text[match.end():]
            documents[path] = markdown.parse(text), line_offset
        return documents[path]

    for path in sorted(sources):
        document = parse(path)
        if document is None:
            continue
        tokens, line_offset = document
        for token in tokens:
            if token.type != "inline" or not token.children:
                continue
            line = line_offset + (token.map[0] if token.map else 0) + 1
            for child in token.children:
                if child.type != "link_open":
                    continue
                href = child.attrGet("href")
                if not isinstance(href, str):
                    continue
                try:
                    url = urlsplit(href)
                    # urlsplit treats a Windows drive letter as a URL scheme.
                    if url.netloc or (url.scheme and not PureWindowsPath(href).drive):
                        continue
                    link_path = unquote(url.path, errors="strict")
                    if (
                        url.scheme
                        or link_path.startswith("/")
                        or "\\" in link_path
                        or PureWindowsPath(link_path).drive
                    ):
                        raise ValueError("target is outside the skill package")
                    target = require_package_file(path.parent / link_path if link_path else path, package)
                    if url.fragment and target.suffix.lower() == ".md":
                        target_document = parse(target)
                        anchor = unquote(url.fragment, errors="strict")
                        if target_document is not None and anchor not in heading_anchors(target_document[0]):
                            raise ValueError(f"heading fragment #{anchor} does not exist")
                except (OSError, ValueError, RuntimeError) as exc:
                    errors.append(f"{path.as_posix()}:{line}: link {href!r}: {exc}")


def validate_package(root: Path) -> list[str]:
    """Return diagnostics for an invalid package rooted at the repository path."""
    errors: list[str] = []
    evals = root / "evals/evals.json"
    try:
        load_cases(evals)
    except (OSError, ValueError, RecursionError, SystemExit) as exc:
        errors.append(f"{evals.as_posix()}: {str(exc).removeprefix('error: ')}")

    package_path = root / "skills" / SKILL_NAME
    try:
        package = package_path.resolve()
        if not package.is_relative_to(root.resolve()):
            raise ValueError("skill package is outside the repository")
    except (OSError, ValueError, RuntimeError) as exc:
        errors.append(f"{package_path.as_posix()}: {exc}")
        return errors

    skill_file = package / "SKILL.md"
    agent_file = package / "agents/openai.yaml"
    skill_license = package / "LICENSE"
    reference_dir = package / "references"
    references = {reference_dir / name for name in REQUIRED_REFERENCES}
    try:
        if reference_dir.resolve().is_relative_to(package):
            references.update(
                path for path in reference_dir.rglob("*")
                if path.suffix.lower() == ".md" and not path.is_dir()
            )
    except (OSError, ValueError, RuntimeError) as exc:
        errors.append(f"{reference_dir.as_posix()}: {exc}")

    unavailable = set()
    for path in (skill_file, agent_file, skill_license, *sorted(references)):
        try:
            require_package_file(path, package)
        except (OSError, ValueError, RuntimeError) as exc:
            errors.append(f"{path.as_posix()}: {exc}")
            unavailable.add(path)

    if agent_file not in unavailable:
        validate_agent(agent_file, errors)
    if skill_license not in unavailable:
        validate_license(root / "LICENSE", skill_license, errors)
    validate_markdown(package, skill_file, (references | {skill_file}) - unavailable, errors)
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[1],
        help="Repository root (defaults to this script's repository).",
    )
    args = parser.parse_args(argv)
    errors = validate_package(args.root)
    if errors:
        for error in errors:
            print(f"error: {error}", file=sys.stderr)
        return 1
    print("jq-cli skill package is valid.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
