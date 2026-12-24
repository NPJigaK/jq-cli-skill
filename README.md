# jq CLI Agent Skill

[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/NPJigaK/jq-cli-skill?label=release)](https://github.com/NPJigaK/jq-cli-skill/releases/latest)
[![SkillSpector scan](https://github.com/NPJigaK/jq-cli-skill/actions/workflows/skillspector.yml/badge.svg?branch=main)](https://github.com/NPJigaK/jq-cli-skill/actions/workflows/skillspector.yml?query=branch%3Amain)

A portable Agent Skill for using the `jq` command-line JSON processor safely
and reliably from Codex, Claude Code, Cursor, and other SKILL.md-compatible
coding agents.

## Why Use It

Agents can write useful jq commands, but the failure modes are sharp: shell
quoting changes across environments, JSONL is easy to treat as one array, user
values can accidentally become jq program text, and file rewrites can destroy
the input before validation.

This skill gives agents a small workflow for jq work: inspect the input shape,
choose the right jq mode, pass values as data, keep quoting shell-aware, bound
output, and rewrite files through a validated temporary result.

## Quick Start

Install the [jq executable](https://jqlang.org/download/) and check that
it's on your path. The optional `npx` installer also needs
[Node.js 22.20 or newer](https://github.com/vercel-labs/skills#install-a-skill).

```bash
jq --version
```

From the project directory where you want to use the skill, install it
for Codex.

```bash
npx skills add NPJigaK/jq-cli-skill --skill jq-cli --agent codex
```

Open a Codex session in that project and send this read-only prompt. It
includes all the input you need.

```text
$jq-cli Use jq to read the literal key foo.bar from {"foo.bar":42}.
```

The expected result is `42`. For a Bash check outside the agent, run both
commands with the same input.

```bash
printf '%s\n' '{"foo.bar":42}' | jq '.["foo.bar"]'  # 42
printf '%s\n' '{"foo.bar":42}' | jq '.foo.bar'     # null
```

`.foo.bar` looks for nested keys. The brackets access the literal key.
If `jq --version` fails, check the executable and your PATH. If only
`$jq-cli` is missing, check the install scope and reopen the session in
the intended project.

See [INSTALL.md](INSTALL.md) for Claude Code, Cursor, user-wide installs,
manual installation, and managing existing copies.

The installable Skill is:

```text
skills/jq-cli/
```

Install the whole directory so the skill can load its references and carries
its [MIT license](skills/jq-cli/LICENSE).

## Usage

```text
$jq-cli Use jq to extract every .items[].id from data.json.
$jq-cli In PowerShell, read the key foo.bar from input.json.
$jq-cli Sort .items by .id and write the result back safely.
```

## What It Covers

- shell quoting across POSIX shells, PowerShell, and cmd.exe
- passing user values with `--arg`, `--argjson`, `--slurpfile`, and `--rawfile`
- avoiding accidental in-place truncation
- choosing safe input modes for JSON, JSONL, raw text, and large files
- interpreting `jq -e` exit statuses for validation checks
- avoiding module/import, environment-leak, memory, and precision surprises

## Why This Skill Is Written This Way

This section maps the common failure modes to the primary-source behavior that
drives the skill.

### Failure mode: treating jq input as one JSON blob

> "jq filters run on a stream of JSON data."
> - [jq 1.8 manual](https://jqlang.org/manual/v1.8/)

Skill response: inspect whether the input is one JSON value, multiple JSON
texts, JSONL/NDJSON, raw text, or generated input before choosing the jq mode.

### Failure mode: writing a filter for the wrong shell

> "mind the shell's quoting rules."
> - [jq 1.8 manual](https://jqlang.org/manual/v1.8/)

> "parsing continues in argument mode."
> - [PowerShell about_Parsing](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_parsing)

> "A string enclosed in single quotation marks is a verbatim string."
> - [PowerShell about_Quoting_Rules](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_quoting_rules)

Skill response: keep shell-specific examples in `references/quoting.md`, and
prefer `jq -f filter.jq` for complex, generated, or quote-heavy jq programs.

### Failure mode: turning user values into jq program text

> "This option passes a value to the jq program as a predefined variable."
> - [jq 1.8 manual](https://jqlang.org/manual/v1.8/)

Skill response: pass strings with `--arg`, JSON values with `--argjson`, JSON
files with `--slurpfile`, and raw files with `--rawfile` instead of
concatenating user-controlled text into the jq filter.

### Failure mode: replacing a file before validating the result

> "overwrite the current contents of the specified file without warning."
> - [PowerShell about_Redirection](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_redirection)

Skill response: write to a temporary file, validate the saved output, and only
then replace the target. For validation checks, use `jq -e` deliberately and
check the consumer's contract: one JSON value, JSONL, raw text, or only an exit
status.

### Failure mode: installing only `SKILL.md`

> "A skill is a directory with a `SKILL.md` file plus optional scripts and references."
> - [OpenAI Codex Agent Skills docs](https://developers.openai.com/codex/skills)

> "Agents load skills progressively"
> - [Agent Skills specification](https://agentskills.io/specification)

Skill response: install `skills/jq-cli/` as a whole. The main `SKILL.md` stays
short, while `references/execution.md`, `references/quoting.md`, and
`references/gotchas.md` hold detail that agents load only when needed.

## Package Checks

Run the package checks with Python 3.10 or newer when changing skill metadata,
references, or the bundled license.

```bash
python -m pip install -r requirements-test.txt
python -B scripts/validate_skill_package.py
python -B scripts/test_validate_skill_package.py
```

The checks compare the skill name across the package, Codex prompt, and eval
definitions. They also check local Markdown links and the bundled license.
These checks read files. The jq examples run in the separate tests below.

## Evaluation Loop

Run the [safe rewrite examples](skills/jq-cli/references/execution.md#safe-file-writes)
on temporary fixtures from the repository root with Python 3.10+, jq, and
Bash or PowerShell 7.4+. The tests exercise every available shell and check
that failed transforms leave the original and neighboring files intact.

```bash
python -B scripts/test_safe_rewrites.py
```

With Bash available, run the validation examples against temporary inputs for
stream-wide checks, allowlist filtering, and JSONL line counting.

```bash
python -B scripts/test_validation_examples.py
```

With PowerShell 7.3+ available, test string argument handling in Standard
and Legacy modes. On Windows the tests also exercise Windows mode and
Windows PowerShell 5.1.

```bash
python -B scripts/test_powershell_quoting.py
```

The local evaluation cases live in [evals/evals.json](evals/evals.json) and
use Python 3.10 or newer for workspace generation. From the repository root,
prepare a workspace outside the repository.

```bash
python scripts/prepare_eval_workspace.py --out ../jq-cli-eval-workspace/iteration-1
```

Each case gets separate `with_skill` and `without_skill` working directories.
Both contain the same `TASK.md` and independent copies of the input fixtures.
Run the tasks in separate, clean sessions and use the skill path in the
generated README only in the `with_skill` session.

Give each session access to its own task directory and any permitted skill
runtime files. Keep `grading/` and the source `evals/` outside its accessible
files. A working directory alone does not restrict filesystem access. If
testing an older skill that bundles evals, point `--skill-path` to a runtime
copy with that eval material removed. Read the grading files after both runs
to assess the answers and record results outside the installable skill.

The tests exercise fixture copying, input validation, and separation of
grading material without running a model.

```bash
python -B scripts/test_prepare_eval_workspace.py
```

## SkillSpector Scans

The static scan fails on a Critical finding (`fail-on: critical`). Lower-severity
findings remain visible in the report. A passing badge can include High findings
even if SkillSpector rates the skill Critical overall.

Pull requests to `main` scan changed skills, or all skills if the diff is unavailable.
Pushes to `main`, the Monday 03:37 UTC schedule, and manual runs from `main`
scan all skills. The jq examples run in the separate
[Test jq examples workflow](https://github.com/NPJigaK/jq-cli-skill/actions/workflows/test.yml).

Open the SkillSpector check on a pull request or find a scheduled run under
[SkillSpector in Actions](https://github.com/NPJigaK/jq-cli-skill/actions/workflows/skillspector.yml).
Review the run's **Summary** and download `skillspector-results` from
**Artifacts** when available. If the SARIF upload succeeds, findings also appear
under **Security and quality → Code scanning**.

GitHub automatically disables scheduled workflows in public repositories after
60 days without repository activity. See [GitHub's workflow reactivation guide](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows).
If the workflow is disabled, maintainers can re-enable it and run a scan from
`main` with the GitHub CLI.

```bash
gh workflow enable skillspector.yml
gh workflow run skillspector.yml --ref main
```

The workflow pins its direct checkout and SkillSpector actions to full commit
SHAs. For upgrades, review the upstream release notes, update the pins, then
run a manual scan and check its reports.
[Checkout releases](https://github.com/actions/checkout/releases) ·
[SkillSpector action releases](https://github.com/NPJigaK/skillspector-action/releases)

## Repository Layout

```text
README.md
INSTALL.md
evals/
scripts/
skills/jq-cli/
```

`skills/jq-cli/` is the single source of truth for the installable Skill.

## Sources And License

This skill is based on official jq, PowerShell, and Agent Skills
documentation:

- https://jqlang.org/manual/v1.8/
- https://jqlang.org/download/
- https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_parsing
- https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_quoting_rules
- https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_redirection
- https://developers.openai.com/codex/skills
- https://code.claude.com/docs/en/skills
- https://cursor.com/docs/skills.md
- https://agentskills.io/specification

This repository is licensed under the MIT License. See [LICENSE](LICENSE).
