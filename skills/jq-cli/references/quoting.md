# jq Shell Quoting Reference

Use this when a jq filter contains quotes, brackets, variables, pipes, or when a
command must work in a specific shell.

## Default Strategy

Prefer `-f filter.jq` for complex filters. It removes most shell quoting risk
and makes the jq program reviewable.

Before using a filter from a repository or another source, review the file
and its [resolved dependencies](gotchas.md#modules-and-imports-read-files).

```bash
jq -f transform.jq input.json
```

Use command-line filters only when they are short and easy to quote.

## POSIX Shells

Use single quotes around the jq program:

```bash
jq '.["foo"]' input.json
jq --arg name "$name" '.items[] | select(.name == $name)' input.json
```

If the filter itself must contain a single quote, switch to a filter file.

## PowerShell

Use single quotes around short jq programs, but account for native-command
argument passing differences when the program contains embedded double quotes.

For PowerShell 7.3+ with Standard/Windows native argument passing, embedded
double quotes are preserved:

```powershell
jq '.["foo"]' input.json
'{"foo":42}' | jq '.["foo"]'
jq '.["foo.bar"]' input.json
```

For Windows PowerShell 5.1 or `$PSNativeCommandArgumentPassing = "Legacy"`,
escape the embedded quotes so the native jq process receives them:

```powershell
jq '.[\"foo\"]' input.json
'{"foo":42}' | jq '.[\"foo\"]'
jq '.[\"foo.bar\"]' input.json
```

If a command must work across both modes, use `-f filter.jq` instead of an
inline filter.

For simple identifier keys, avoid inner quotes:

```powershell
jq '.foo' input.json
```

### PowerShell string values

For native jq in PowerShell 7.3+ with Standard or Windows argument passing,
use `--arg`. Set `$status` to the intended string first. An empty string is
a valid value. A null or missing value is an error.

<!-- test:powershell-modern-arg -->

```powershell
if ($status -isnot [string]) { throw 'Set $status to a string before filtering' }
if ($status.Contains([char]0)) { throw 'Use the file-based example for a NUL value' }
jq -nc --arg status $status 'inputs | .items[] | select(.status == $status)' ./input.json
if (-not $? -or $LASTEXITCODE -ne 0) { throw 'jq filter failed' }
```

Legacy argument passing, including Windows PowerShell 5.1, can strip
embedded quotes and drop empty arguments. When the value is dropped, jq can
consume the intended filter as an argument value and output the entire
input. A `-f` filter file handles quotes in the jq program. Argument values
still need their own way through Legacy mode.
See [PowerShell native argument passing](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_parsing#passing-arguments-that-contain-quote-characters).

Use a trusted, writable working directory for this file-based example.
Encode the value as one JSON string in UTF-8 without a BOM or an added
newline. JSON escapes preserve CRLF, NUL, and Ctrl-Z through Windows
text-mode reads. Use the generated ASCII relative path for `--rawfile` so
that jq can open it even when the working directory has non-ASCII
characters. This example also works in modern modes.

<!-- test:powershell-rawfile-arg -->

```powershell
if ($status -isnot [string]) { throw 'Set $status to a string before filtering' }
$statusFile = New-Item -ItemType File -Path ('./' + [IO.Path]::GetRandomFileName()) -ErrorAction Stop
try {
    $encoded = ConvertTo-Json -InputObject $status -Compress
    [IO.File]::WriteAllText($statusFile.FullName, $encoded, [Text.UTF8Encoding]::new($false, $true))
    jq -nc --rawfile status_json ('./' + $statusFile.Name) '
      ($status_json | fromjson) as $status
      | inputs | .items[] | select(.status == $status)
    ' ./input.json
    if (-not $? -or $LASTEXITCODE -ne 0) { throw 'jq filter failed' }
} finally {
    Remove-Item -LiteralPath $statusFile.FullName -ErrorAction Stop
}
```

## cmd.exe

Use double quotes around the jq program and escape inner double quotes:

```cmd
jq ".[\"foo\"]" input.json
```

For anything beyond a short filter, write a `.jq` file and use `-f`.

## Dynamic Keys and Values

Do not interpolate dynamic keys into the jq filter:

```bash
# Wrong when key comes from a user or variable.
jq ".[$key]" input.json
```

Pass the key as data:

```bash
jq --arg key "$key" '.[$key]' input.json
```

Pass JSON values only when they are intended to be parsed as JSON:

```bash
jq --argjson patch '{"enabled":true}' '.config += $patch' input.json
```

## CI YAML and Nested Shells

When a command is nested inside YAML, npm scripts, Makefiles, SSH, or another
agent prompt, quote pressure multiplies. Prefer a checked-in or temporary
filter file:

```jq
# transform.jq
.items
| map(select(.enabled == true))
| sort_by(.name)
```

```bash
jq -f transform.jq input.json
```

## Here Documents

In POSIX shells, a single-quoted heredoc delimiter avoids expansion:

```bash
cat > transform.jq <<'JQ'
.items[] | select(.status == $status)
JQ
jq --arg status active -f transform.jq input.json
```

Use PowerShell here-strings only when you verify the file content and encoding
are suitable for the target environment.
