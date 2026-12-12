# jq Gotchas for Agents

Use this before large, security-sensitive, or correctness-sensitive jq work.

## JSONL Is Not One Array

JSONL/NDJSON is a stream of JSON texts, not necessarily an array. Default jq
can process it one JSON value at a time:

```bash
jq '.id' records.jsonl
```

Only use `-s` when you actually need all records in memory at once.
Default input ignores line boundaries. Use the
[line-by-line count](execution.md#jsonl-record-counts) to check that each line
contains one value.

## `-r` Changes the Contract

`-r` emits raw strings. That is useful for shell tools, but it is no longer JSON
output. Do not use `-r` when the next step expects valid JSON.

## Multiple Outputs Are Normal

Many jq filters emit multiple JSON values:

```bash
jq '.items[].id' input.json
```

If the consumer expects one JSON value, wrap results:

```bash
jq '[.items[].id]' input.json
```

## Missing Keys Produce `null`

`.foo` on an object without `foo` yields `null`. For a small file that
must contain exactly one object with a non-null `foo`, check both the input
count and the field.

```bash
jq -se '
  length == 1 and (.[0] | type == "object" and has("foo") and .foo != null)
' input.json
```

## Successful jq Can Still Have the Wrong Contract

Parsing and exit code `0` do not prove the output is suitable for the next step.
Before passing jq output to another command, decide whether the contract is one
JSON value, JSONL, raw text, or only a validation exit status. Save important
outputs to a temp file and validate that contract explicitly.

With `-e`, jq sets the exit status from the last output value. A check can emit
`false` for an earlier JSON text and `true` for a later one, then exit `0`.
Use the [whole-stream check](execution.md#validation-snippets) to produce one
verdict. If a consumer expects exactly one JSON value in a small file, use
`-s` and assert `length == 1` before checking the value.

## Precision Can Matter

jq number handling can preserve decimal literals in some cases, but arithmetic
can convert to IEEE754 double precision. Treat IDs, money, and high-precision
numbers as strings when exact representation matters.

## Modules and Imports Read Files

Before running a supplied `.jq` file, read its body and follow every
`import` and `include` through the resolved modules and data files. Check
each dependency's own imports and any `search` metadata they use. Review
the user-level startup file too, since jq can automatically source a
`.jq` file in the user's home directory.

Look for `env`, `$ENV`, and writes to stdout or stderr throughout the
dependency chain. Prefer explicit `-L` directories containing reviewed
modules. This option controls module search paths. Filters still have
access to the process environment and can emit data.
Use synthetic inputs in an isolated environment to investigate unfamiliar
code. Keep sensitive data out until the full dependency chain is reviewed.
[jq module search rules](https://jqlang.org/manual/v1.8/#modules)

## Environment and Secret Leakage

jq can access environment data through `$ENV` and `env`. Start with
[type-only previews](execution.md#bounded-previews) for sensitive inputs.
Include field names or values only when they are permitted and needed.

Command-line arguments can appear in process listings, shell history, and
traces. Pass sensitive input through an approved file or stdin. Keep tracing
off and keep raw output and parser diagnostics out of chat and evaluation
logs. Some parse errors quote parts of the input. Use a synthetic fixture
when you need to inspect or share detailed errors.

## Output and Memory Explosions

Watch for filters that multiply data:

- broad `.[]` expansion on large arrays
- nested generators that create cartesian products
- `sort`, `group_by`, `unique`, and `-s` on huge streams
- recursive descent `..` over large documents
- unbounded `range`, recursion, or `while`

For big inputs, prefer fixed-size reductions and capped previews. Ordinary
`inputs` still parses a whole top-level value. For one huge array or object,
see [Counting large inputs](execution.md#counting-large-inputs) for when to
use `--stream`.

## Time and Locale Functions Vary

Date/time functions can depend on platform C library behavior. If exact
cross-platform timestamp handling matters, test on the target platform.
