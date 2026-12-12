# jq CLI Execution Reference

Use this when a jq task depends on input mode, output format, exit status, or
safe file writes.

## Preconditions

- Run `jq --version` when the task depends on jq 1.7+ or 1.8+ features.
- Do not assume jq is installed in remote CI, containers, or minimal Windows
  environments.
- If installing jq, prefer the user's package manager or official binaries.

## Input Modes

| Input | Prefer | Notes |
| --- | --- | --- |
| One JSON value | `jq 'filter' file.json` | Default mode parses JSON and runs the filter. |
| Multiple JSON texts / JSONL | `jq 'filter' file.jsonl` | Default input reads a stream of values without enforcing line boundaries. |
| Construct JSON | `jq -n 'filter'` | Runs once with `null` input. |
| Raw text lines | `jq -R 'filter' file.txt` | Each line becomes a string. |
| Small whole-file text | `jq -Rs 'filter' file.txt` | Reads the entire file as one string. |
| Small whole JSON stream | `jq -s 'filter' file.jsonl` | Reads all inputs into one array. Avoid for large files. |
| Huge nested JSON | `jq --stream 'filter' file.json` | Emits path/value events; design the filter for streaming form. |

For reductions over many JSON inputs, use `jq -n 'reduce inputs as $x (...; ...)'`
so the first input is not consumed before `inputs`.

## Counting large inputs

Choose the parser based on the size of the **largest top-level value**.

| Input and operation | What jq keeps in memory |
| --- | --- |
| Many small values, such as JSONL, with a fixed-size reduction | One parsed value at a time plus the accumulator. An accumulator that collects records or distinct keys can still grow. |
| One large array or object with `--stream` | The parser's path and current leaf plus the accumulator. Nesting and individual string sizes still matter. |
| Small input with `-s`, `--slurpfile`, or `--rawfile` | The whole input or referenced file. Use these when it is small enough to hold in memory. |

The [JSONL examples](#jsonl-record-counts) count a sequence of values with
a single running total. Applying the same reduction to a single array
would load that array and count it as one value.

### Count elements in one large array

In [jq's streaming format](https://jqlang.org/manual/v1.8/#streaming),
`[path, value]` carries a scalar or empty container, and `[path]` marks a
container's end. For example, `[null, {"x": []}]` emits `[[0], null]`,
`[[1, "x"], []]`, `[[1, "x"]]`, and `[[1]]`. The final event closes
the root array and its path contains only the last index. Add one to that
index for the count. An empty array emits `[[], []]` and counts as zero.

The reduction keeps only the finished count, reads to the end of the
input, and fails on an empty file, a non-array root, a second value, or a
parse error reported by jq. Run in Bash with UTF-8 text free of raw NUL
bytes, which can make jq stop parsing before the end of the input.
The `-b` flag with stdin redirection avoids Windows text-mode truncation
at Ctrl-Z.

<!-- test:stream-count-array -->

```bash
jq -bn --stream '
  reduce inputs as $event (null;
    if . != null then error("expected exactly one top-level array")
    elif $event == [[], []] then 0
    elif ($event[0][0] | type) != "number" then error("expected a top-level array")
    elif ($event | length) == 1 and ($event[0] | length) == 1
    then $event[0][0] + 1
    else .
    end)
  | if . == null then error("expected one complete array") else . end
' < items.json
```

For a small fixture, compare the result against `jq 'length' items.json`.
If you use `--stream-errors`, handle its error events explicitly before
counting. The example uses `--stream` so parser errors abort the reduction.

## Safe Argument Passing

Never splice user values into the jq program text.

```bash
jq --arg key "customer.id" '.[$key]' input.json
jq --arg status "active" '.items[] | select(.status == $status)' input.json
jq --argjson limit 25 '.items[:$limit]' input.json
jq --rawfile body message.txt '.message = $body' input.json
```

Use `--argjson` only for text that is intended to be valid JSON. If the value is
from a user and should be treated as text, use `--arg`.

### Allowlist filtering

Keep only exact ID matches from `input.json`, where each input object has an
`items` array. Require `allowlist.json` to contain exactly one array of
numeric or string IDs. An empty array matches nothing. Equality preserves
the distinction between numbers and strings.

<!-- test:allowlist-filter -->

```bash
jq -nc --slurpfile allowlist allowlist.json '
  if ($allowlist | length == 1 and
      (.[0] | type == "array" and
        all(.[]; type == "number" or type == "string")))
  then inputs | .items[]
    | select(type == "object" and has("id"))
    | .id as $id
    | select(any($allowlist[0][]; . == $id))
  else error("expected one allowlist array of string or numeric IDs")
  end
' input.json
```

## Sample and Contract Checks

For generated filters, quote-heavy filters, or transforms whose output will
replace a file or feed another command, test the command on representative input
before the full run. A jq command can parse and still produce the wrong contract:
multiple JSON texts, raw strings, `null`, or a larger output than expected.

For a small input containing one array, stop on a failed transform before
checking the saved result. Use a fresh temporary file in a trusted directory:

```bash
(
  tmp=$(mktemp ./output.XXXXXXXX) || exit 1
  trap 'rm -f -- "$tmp"' EXIT
  jq -se 'select(length == 1) | .[0] | select(type == "array") | map({id, name})' input.json > "$tmp" &&
    jq -se 'length == 1 and (.[0] | type == "array" and all(.[]; has("id") and has("name")))' "$tmp" > /dev/null &&
    cat -- "$tmp"
)
```

The projection creates missing keys with null values. Check the original
records first if those values are required. For parseability alone,
`jq empty file.json` also accepts empty files and multiple JSON texts.

## Output Modes

| Need | Option | Notes |
| --- | --- | --- |
| Normal JSON | default | Pretty-printed JSON. |
| JSONL / compact | `-c` | One JSON value per line. |
| Raw strings | `-r` | Use only when the next tool expects text, not JSON. |
| NUL-delimited raw strings | `--raw-output0` | Useful with `xargs -0`; fails if output contains NUL. |
| No color | `-M` | Use for logs, files, or tests. |
| No trailing newline | `-j` | Rare; use only when the consumer requires it. |

## Bounded previews

Start with types or counts for large or sensitive files. Use only approved
fields when values are necessary, and limit both the number of results and
the size of individual values. Use a trusted jq setup, including any
[startup code and modules](gotchas.md#modules-and-imports-read-files).

This Bash example prints a compact JSON array of up to five top-level type
names, or an empty array for empty input. It uses at most 52 bytes including
the final LF. The shell reports a generic failure because raw parser
diagnostics can include input.

<!-- test:preview-types -->

```bash
jq -bMnc '[limit(5; inputs | type)]' 2>/dev/null < records.jsonl || {
  printf '%s\n' 'Could not preview JSON input' >&2
  false
}
```

The limit caps output. jq still parses each sampled top-level value in
full. Use [streaming](#counting-large-inputs) when one value itself is too
large to load. A successful preview may leave later input unread.

For complete JSONL validation, check one jq-parseable value per line
through end of file. Keep stdout empty and report only a generic error.
See [JSONL record counts](#jsonl-record-counts) for parser limitations.

<!-- test:validate-private-jsonl -->

```bash
jq -bRn 'reduce inputs as $line (0; ($line | fromjson) as $value | . + 1)' \
  2>/dev/null < records.jsonl > /dev/null || {
  printf '%s\n' 'JSONL validation failed' >&2
  false
}
```

## Exit Status

Without `-e`, a successful jq program can exit `0` even if the final value is
`false` or `null`.

Use `-e` for checks:

| Case with `-e` | Exit |
| --- | ---: |
| Last output is neither `false` nor `null` | 0 |
| Last output is `false` or `null` | 1 |
| No output | 4 |
| Usage/system error | 2 |
| jq compile error | 3 |

For a stream-wide check, reduce the inputs to one boolean. A successful last
result can otherwise mask an earlier false result. See
[Validation Snippets](#validation-snippets).

## Safe File Writes

Never redirect to the input or reuse a fixed temporary name. Either path
could refer to the original, which the shell can truncate before jq runs.
An earlier input can also fail while a later one succeeds. Checking only
the output count and exit status can then lose part of the file.

These examples sort a **small, single JSON object** in a trusted directory
with no concurrent writers. They require an `items` array of objects with
non-null IDs. Both use `-s` to check all input before emitting anything and
`-e` to reject a failed `select`. Adapt the predicate to the actual contract.
The saved document is compared with the expected transformation, including
the other root fields, before replacement.

Start with valid UTF-8 and unique object keys. jq can discard duplicate keys
while parsing, so check for them separately before a rewrite if uncertain.
The byte checks below reject raw NUL and Ctrl-Z, which can hide trailing
input from jq on Windows. Escaped JSON strings are unaffected.

Replacement creates a new file at the target path. Check permissions, ACLs,
links, and backup requirements first. Other hard links retain the old data.
If a writer could change the input concurrently, use a lock or stop.

### Bash

<!-- test:rewrite-bash -->

```bash
(
  [[ -f data.json && ! -L data.json ]] || exit 1
  set -o pipefail
  bad=$(LC_ALL=C tr -cd '\000\032' < data.json | wc -c) || exit 1
  (( bad == 0 )) || exit 1
  tmp=$(mktemp ./data.json.XXXXXXXX) || exit 1
  trap 'rm -f -- "$tmp"' EXIT
  trap 'exit 1' HUP INT TERM
  jq -se '
    select(length == 1) | .[0]
    | select(type == "object" and (.items | type == "array" and
        all(.[]; type == "object" and .id != null)))
    | .items |= sort_by(.id)
  ' data.json > "$tmp" &&
    jq -se --slurpfile src data.json '
      length == 1 and ($src | length == 1) and
      .[0] == ($src[0] | .items |= sort_by(.id))
    ' "$tmp" > /dev/null &&
    mv -f -- "$tmp" data.json &&
    trap - EXIT
)
```

### PowerShell 7.4+

Use Standard or Windows native argument passing for the inline quotes.
Run in a filesystem directory. The script block scopes error handling to
the rewrite. Check shell success as well as the native exit code, since a
failed redirect can leave an earlier `$LASTEXITCODE` in place.

<!-- test:rewrite-powershell -->

```powershell
& {
  $ErrorActionPreference = 'Stop'
  $file = Get-Item -LiteralPath ./data.json
  if ($file.PSIsContainer -or $file.LinkType -eq 'SymbolicLink') {
    throw 'Expected a regular file'
  }
  $utf8 = [Text.UTF8Encoding]::new($false, $true)
  if ([IO.File]::ReadAllText($file.FullName, $utf8) -match '[\x00\x1a]') {
    throw 'Raw NUL or Ctrl-Z in input'
  }
  $tmp = Join-Path $file.DirectoryName ([IO.Path]::GetRandomFileName())
  [IO.File]::Open($tmp, [IO.FileMode]::CreateNew).Dispose()
  try {
    jq -se '
      select(length == 1) | .[0]
      | select(type == "object" and (.items | type == "array" and
          all(.[]; type == "object" and .id != null)))
      | .items |= sort_by(.id)
    ' $file.FullName > $tmp
    if (-not $? -or $LASTEXITCODE -ne 0) { throw 'Transform failed' }
    jq -se --slurpfile src ./data.json '
      length == 1 and ($src | length == 1) and
      .[0] == ($src[0] | .items |= sort_by(.id))
    ' $tmp > $null
    if (-not $? -or $LASTEXITCODE -ne 0) { throw 'Validation failed' }
    [IO.File]::Move($tmp, $file.FullName, $true)
    $tmp = $null
  } finally {
    if ($tmp) { [IO.File]::Delete($tmp) }
  }
}
```

Windows PowerShell 5.1 and PowerShell through 7.3 redirect native output
as text. Version 5.1 commonly writes UTF-16, which can fail jq validation.
Run the complete rewrite in Bash or PowerShell 7.4+ instead. When switching
shells, a reviewed `.jq` filter file can simplify quoting.

## Validation Snippets

Parse-only validation:

```bash
jq empty file.json
```

Validate a stream of arrays with one exit status. Each input must be an
array of objects that contain `id`. An empty stream and empty arrays pass.
An explicit null `id` counts as present. The reduction reads through the last
input so a jq parse error after an earlier failed check still surfaces.

<!-- test:stream-validation -->

```bash
jq -ne '
  reduce inputs as $batch (true;
    . and ($batch | type == "array" and
      all(.[]; type == "object" and has("id"))))
' items.json
```

### JSONL record counts

Count parsed JSON values in a stream. This handles JSONL and also accepts
multiple values on a line, blank lines between values, and multiline values.

<!-- test:stream-count-json-values -->

```bash
jq -bcn 'reduce inputs as $value (0; . + 1)' < file.jsonl
```

To check line boundaries as you count, read raw lines and parse each with
`fromjson`. Blank and whitespace-only lines fail. An empty file returns
zero. CRLF and a final line without a newline are accepted. The reduction
prints the count only after every line passes.

<!-- test:jsonl-line-count -->

```bash
jq -bRn 'reduce inputs as $line (0; ($line | fromjson) as $value | . + 1)' < file.jsonl
```

In Bash, use the stdin redirection and `-b` together. Native Windows jq can
stop at Ctrl-Z when it opens the file in text mode. This check uses jq's
parser, which also accepts some nonstandard values such as `NaN`. Use a
strict validator when you need to enforce standard JSON syntax or UTF-8
encoding.
