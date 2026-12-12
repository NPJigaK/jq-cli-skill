# Installation

The installable Skill directory is `skills/jq-cli/`. Install the whole
directory, including `SKILL.md`, `LICENSE`, and the `references/` it loads
at runtime.

The same Skill directory works across Agent Skills clients. The install path
and invocation syntax vary by client. Make `jq` available on the PATH used by
your client. The `npx skills` commands also require Node.js 22.20.0 or later and
`npx`. See the [Agent Skills CLI package requirements](https://github.com/vercel-labs/skills/blob/v1.10.1/package.json).

## Install Options

The project and global paths below are manual copy destinations. In the
default CLI symlink mode, Codex and Cursor use the shared `.agents/skills/jq-cli/`
in the project or `~/.agents/skills/jq-cli/` globally. Claude Code gets a link
from `.claude/skills/jq-cli/` or `~/.claude/skills/jq-cli/` to that shared copy.
Check the actual path and link or copy status reported by `skills add`.

### Codex

Use Codex's skill installer:

```text
Use $skill-installer to install the jq-cli skill from:

https://github.com/NPJigaK/jq-cli-skill/tree/main/skills/jq-cli

Install it for my user account. Inspect the skill contents before installing it,
and do not modify the source repository.
```

Project-scoped install:

```text
.agents/skills/jq-cli/
```

User/global install:

```text
$HOME/.agents/skills/jq-cli/
```

Older or custom Codex setups may use:

```text
$CODEX_HOME/skills/jq-cli/
$HOME/.codex/skills/jq-cli/
```

CLI install:

```bash
npx skills add NPJigaK/jq-cli-skill --skill jq-cli --agent codex
```

CLI user/global install:

```bash
npx skills add NPJigaK/jq-cli-skill --skill jq-cli --agent codex --global
```

Invoke:

```text
$jq-cli Inspect this JSON file and summarize the top-level shape.
```

Use without installing:

```bash
npx skills use NPJigaK/jq-cli-skill@jq-cli --agent codex
```

### Claude Code

Project-scoped install:

```text
.claude/skills/jq-cli/
```

User/global install:

```text
~/.claude/skills/jq-cli/
```

CLI install:

```bash
npx skills add NPJigaK/jq-cli-skill --skill jq-cli --agent claude-code
```

CLI user/global install:

```bash
npx skills add NPJigaK/jq-cli-skill --skill jq-cli --agent claude-code --global
```

Invoke with the client-supported skill command or skill menu, for example:

```text
/jq-cli Validate this JSONL file without loading the whole file into memory.
```

Use without installing:

```bash
npx skills use NPJigaK/jq-cli-skill@jq-cli --agent claude-code
```

### Cursor

Project-scoped install:

```text
.cursor/skills/jq-cli/
```

User/global install:

```text
~/.cursor/skills/jq-cli/
```

CLI install:

```bash
npx skills add NPJigaK/jq-cli-skill --skill jq-cli --agent cursor
```

CLI user/global install:

```bash
npx skills add NPJigaK/jq-cli-skill --skill jq-cli --agent cursor --global
```

Invoke with the client-supported skill command or skill menu, for example:

```text
/jq-cli Filter these records by a user-provided status value.
```

To use the skill in Cursor without installing it, run this command.

```bash
npx skills use NPJigaK/jq-cli-skill@jq-cli
```

Open Cursor separately on the same machine and paste the generated prompt into
chat. Use a workspace that can access the path in the prompt and give Cursor
read access to `SKILL.md` and `references/` in that local temporary copy.

### Shared `.agents` Layout

Some Agent Skills clients also load the shared project-scoped path:

```text
.agents/skills/jq-cli/
```

or user/global path:

```text
~/.agents/skills/jq-cli/
```

### Agent Skills CLI

```bash
npx skills add NPJigaK/jq-cli-skill --skill jq-cli
```

Use without installing:

```bash
npx skills use NPJigaK/jq-cli-skill@jq-cli
```

## Manage a CLI Install

Run these commands from the target project's root. Choose the column that
matches the scope you installed. See the [Agent Skills CLI v1.10.1 command reference](https://github.com/vercel-labs/skills/blob/v1.10.1/docs/commands.md).

| Action | Project | User/global |
| --- | --- | --- |
| List installed skills | `npx skills list` | `npx skills list --global` |
| Check for an update | `npx skills check jq-cli --project` | `npx skills check jq-cli --global` |
| Update `jq-cli` | `npx skills update jq-cli --project` | `npx skills update jq-cli --global` |
| Remove `jq-cli` | `npx skills remove jq-cli` | `npx skills remove jq-cli --global` |

Read the `check` output before updating. In v1.10.1 it exits with status 1
when an update is available or when it reports local changes in a project copy.

Use `list` to find `jq-cli` in the intended scope, then ask the target client
which `SKILL.md` path it loads. Listing can also find manually placed skills,
and removal by name can delete them. Before using `update` or `remove`, check
which copies in that scope are CLI-managed and whether you need to keep a
same-named manual copy or local edits. Manage manual copies at their actual
paths and save local changes before replacing or deleting files.

After an update or removal, run `list` again for the same scope and recheck
what the client loads. If the client still shows the old state, reload it or
start a new session and check again. If it loads another copy, confirm its path.

## Copy-Paste Agent Prompt

Use this prompt to have an agent copy the skill into your client's skill directory.

```text
Install the jq-cli Agent Skill from this repository for the target agent I am
using.

1. Identify my target client and whether I want a project or user/global
   install. Confirm with me if either is unclear. Choose one supported
   destination for that client and scope unless I ask for multiple clients.
   - Codex project: .agents/skills/jq-cli in the project root.
   - Codex global: prefer $HOME/.agents/skills/jq-cli.
   - Codex with CODEX_HOME: use $CODEX_HOME/skills/jq-cli.
   - Older Codex setups: use $HOME/.codex/skills/jq-cli.
   - Claude Code project: use .claude/skills/jq-cli in the project root.
   - Claude Code global: use $HOME/.claude/skills/jq-cli.
   - Cursor project: use .cursor/skills/jq-cli for Cursor-only scope, or
     .agents/skills/jq-cli for portable project scope.
   - Cursor global: use $HOME/.cursor/skills/jq-cli for Cursor-only scope, or
     $HOME/.agents/skills/jq-cli for portable global scope.
   - Generic SKILL.md-compatible agent: ask for its supported skill directory
     if it is not obvious.
   Check for an existing jq-cli at the destination, including any link. Ask
   before overwriting an existing installation.
2. Clone or download https://github.com/NPJigaK/jq-cli-skill to a temporary
   location. Verify that skills/jq-cli contains SKILL.md, LICENSE, and references/.
   Check that SKILL.md has valid YAML frontmatter with name set to jq-cli
   and a non-empty description.
3. Copy the whole skills/jq-cli directory to the chosen destination without
   changing its contents. Report the destination path.
4. Verify that the target client recognizes jq-cli and loads SKILL.md from
   the chosen destination. If the skill does not appear, reload the client
   or start a new session and check again. If you cannot run the target
   client, tell me how to verify the skill there.
```

## Notes

- The Skill content is the same across Codex, Claude Code, Cursor, and other
  SKILL.md-compatible clients.
- `references/` contains runtime guidance that the skill loads when needed.
- `agents/openai.yaml` is OpenAI/Codex UI metadata. Clients that do not read it
  can ignore it without changing the Skill semantics.
- Repository evals are under `evals/` outside the installable directory.
- Invocation syntax is client-specific: Codex uses `$jq-cli`; Claude Code and
  Cursor commonly use `/jq-cli` or a skill menu.
