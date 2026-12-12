---
name: jq-cli
description: Use when Codex needs to inspect, transform, filter, validate, or summarize JSON with the jq CLI, especially for jq filters, JSON/JSONL pipelines, shell quoting, --arg/--argjson values, large inputs, module imports, or exit-status checks.
license: MIT
---

# jq CLI

## Overview

Use `jq` as a command-line JSON processor with explicit attention to shell
quoting, safe argument passing, bounded output, and non-destructive writes.
Prefer small, verified jq commands over ad hoc JSON parsing in shell text tools.

## Workflow

1. Verify the tool when behavior depends on jq features:
   - Run `jq --version`.
   - If jq is missing, stop and ask the user to install it or approve an install
     path. Do not silently replace jq with another parser.
2. Inspect the input shape before writing filters:
   - Determine whether input is one JSON value, multiple JSON texts, JSONL/NDJSON,
     raw text, or generated input.
   - Start with a [bounded preview](references/execution.md#bounded-previews)
     of types or counts when the input is large or may contain sensitive values.
   - Decide whether downstream steps need one JSON value, JSONL, raw text, or
     only a validation exit status.
3. Choose the right input mode:
   - JSON values or JSONL records: default jq input reads a stream of values.
     Use [line-by-line parsing](references/execution.md#jsonl-record-counts)
     when the contract requires one value per line.
   - No input / construct JSON: use `-n`.
   - Raw lines or non-JSON text: use `-R`; combine with `-s` only when the whole
     file is known to be small enough to hold in memory.
   - Many small JSON values: use `jq -n` with `reduce inputs` and fixed-size
     state for aggregates.
   - One huge array or object: use `--stream` for incremental parsing.
     Ordinary `inputs` still loads each full top-level value. See
     [Counting large inputs](references/execution.md#counting-large-inputs).
4. Build the filter safely:
   - Use `.foo` only for identifier-like keys.
   - Use `.["key.with.dots"]` for unusual keys.
   - Pass user strings with `--arg name value`.
     In PowerShell Legacy mode, use the [file-based argument example](references/quoting.md#powershell-string-values)
     to preserve empty strings and quotes.
   - Pass trusted JSON values with `--argjson name JSON`.
   - Pass files with `--slurpfile name file.json` or `--rawfile name file.txt`.
   - Do not concatenate untrusted user text into a jq filter.
5. Execute with shell-aware quoting:
   - For complex filters, write a temporary `.jq` file and run `jq -f filter.jq`.
   - Before running a supplied filter, [review its code and dependencies](references/gotchas.md#modules-and-imports-read-files).
   - For shell-specific quoting details, read `references/quoting.md`.
   - For generated, quote-heavy, or file-changing transforms, test on a small
     representative sample before running against the full input.
6. Bound and interpret output:
   - Use `-c` for compact JSON lines.
   - Use `-r` only when the consumer expects raw strings, not JSON.
   - Use `-e` for boolean validation. For multiple inputs, compute one final
     boolean for the whole stream since `-e` reflects the last result.
   - If another command will consume saved output as JSON, validate it with
     `jq empty` when parseability is enough, or a stronger contract check. For
     exactly one JSON value in a small file, use `jq -se 'length == 1' file.json`.
   - Keep large results and sensitive values out of chat and logs. Save full
     output only where the task calls for it.
7. Write files safely:
   - Check the input count and shape before a single-document rewrite. An
     earlier input can fail while a later one succeeds, leaving one output.
   - Never redirect to the input or a predictable temporary path. Reserve a
     unique file beside the target, validate the saved result, then replace.
   - Stop on any shell, jq, or validation failure and clean up only your own
     temporary file. Follow the [Bash or PowerShell example](references/execution.md#safe-file-writes)
     before writing back.

## Common Patterns

Extract a field:

```bash
jq '.items[].name' input.json
```

Filter by a user-provided string:

```bash
jq --arg status "active" '.items[] | select(.status == $status)' input.json
```

Validate that a small file contains exactly one array of objects with IDs:

```bash
jq -se '
  length == 1 and (.[0] | type == "array" and
    all(.[]; type == "object" and has("id")))
' items.json
```

For multiple arrays, use the [whole-stream check](references/execution.md#validation-snippets).

Use a filter file for anything quote-heavy. For supplied files, first
[review the filter and its dependencies](references/gotchas.md#modules-and-imports-read-files).

```bash
jq -f transform.jq input.json
```

## References

- Read [the execution reference](references/execution.md) for input modes,
  output modes, exit statuses, and write-safety patterns.
- Read [the quoting reference](references/quoting.md) before running quote-heavy
  filters in PowerShell, cmd.exe, POSIX shells, or CI YAML.
- Read [the gotchas reference](references/gotchas.md) for precision, imports,
  JSONL, memory, and secret-leak hazards.
