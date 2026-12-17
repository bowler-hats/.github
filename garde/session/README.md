# Plugin `garde-session`

Session guards of the organization: Claude Code hooks that watch how a session works and write what they see to a local journal. The second plugin of this repository's marketplace (`.claude-plugin/marketplace.json`), next to `garde` (the guard before the pull request).

Its source lives under `garde/`, so that every pull request that changes it is classified sensitive by the guard (`GUARD_LOGIC` in `garde/garde.py`) and waits for the owner's signed approval. The rules these hooks check are written in the maintainers' own rules; this plugin only carries their script, in a neutral form: no name, no private path, English only.

## Install

Once per account: claude.ai, plugins, marketplace `bowler-hats/.github` (synced automatically), then the plugin `garde-session`; or in Claude Code, `/plugin marketplace add bowler-hats/.github` then `/plugin install garde-session@bowler-hats`. The manifest has no `version` field on purpose: Claude Code then takes the commit as the version, so every merge on `main` reaches the sessions at their next start. Claude Code 2.1.295 or later (`engines`; `onFailure`).

## Controls

One asynchronous `PreToolUse` handler on `Agent` and `Task` (`hooks/hooks.json`, script `hooks/session_guard.py`, standard library only). Observation only: it writes its lines and nothing else (empty output, exit code 0 always, `onFailure: continue`), so it never blocks a call and never tells the model anything.

| Control | `1` (fault) when | Reasons written |
|---|---|---|
| `delegation` | the subagent's model is Fable, or is named neither by the call (`model`) nor by the agent's definition (`model:` in its frontmatter, other than `inherit`) | `type <type>`, `model Fable`, `model not named`, `model from its definition` |
| `appel-sous-agent` | its effort is named neither by the call (`effort`) nor by the definition (`effort:`), or its prompt lacks the ban on further subagents (`no subagent`, or its French forms) together with the word `advisor` | `effort not named`, `no ban on subagents and the advisor in the prompt` |

The control ids are shared with the maintainers' rules and journals, so they stay as they are.

- Definitions are looked up in the `.claude/agents/` folders of the session's folder and of each parent up to its git root (nearest first), then `~/.claude/agents/` (or `$CLAUDE_CONFIG_DIR/agents/`), by frontmatter `name` or file name; for `plugin:name`, an `agents/` folder at the root of an installed plugin of that name (manifest `name`, else folder name) under `~/.claude/plugins/` (installed copies; `marketplaces/`, which holds sources that may not be installed, is not read), the most recently changed copy when there are several. Only regular files are read, at most 64 KiB each, and the walk stops after 20 000 entries. A built-in type (`general-purpose`, `Explore`, …) has no definition file: its model counts as not named.
- `fork` runs on its parent's model and effort by design: both count as named, and its prompt is not read.
- A failure of the hook itself, an event that is not an object included, is a journal line (`observation`, `skip`, `failure <error>`).
- Control characters of the input are replaced by spaces in the journal, so that a line stays one line.

## Differences from the original rules

The controls were first written as a settings hook on one computer. The port keeps their ids, their level (observation) and their judgment, with two changes:

- **Definitions are read.** The original exempted a fixed list of agent types (built-in `fork` and the maintainers' own mechanical agent), and counted every other defined type as "model not named". The port reads the definition instead: a type whose frontmatter fixes `model:` counts as named, and its `effort:` as named effort. So a defined type without `effort:` now counts as "effort not named", even when it was on the old list: the call or the definition must name it.
- **Reasons are in English** (`model not named` and so on): a count on the old reasons must use the new ones.

Kept as in the original, on purpose: the key `effort` counts as named whatever its value; any non-empty `model` counts as named; the ban matches `no subagent` and `no sub-agent` as substrings; an event without `hook_event_name: PreToolUse` writes nothing.

## Journal

`$SESSION_GUARDS_JOURNAL`, else `${XDG_STATE_HOME:-~/.local/state}/bowler-hats/session-guards.tsv`, file mode 0600. One line per control and per subagent start, seven tab-separated columns: UTC date, `observation`, `hook <control>`, `0`, `1` or `skip`, empty, `session <first 8 characters of its id> ; <reason>`, project folder (the git root of the session's folder).

Count the faults of a control: `awk -F'\t' '$3=="hook delegation" && $4=="1"' <journal>`.

A cloud session's journal lives in its container and goes with it, unless `SESSION_GUARDS_JOURNAL` points to storage that outlives it. Where the same controls also run from a settings hook on a computer that installs this plugin, each start is counted twice: retire one of them when installing the other.

## Try it

```
echo '{"tool_name":"Agent","tool_input":{"subagent_type":"general-purpose","model":"sonnet","effort":"high","prompt":"No subagent, no advisor."}}' \
  | python3 -I garde/session/hooks/session_guard.py --judge
python3 -m unittest garde/tests/test_session_plugin.py -v
claude plugin validate ./garde/session
```

## Limits

- Observation only: a session can switch every hook off (`disableAllHooks` in a settings file), and the journal is local. A control becomes blocking only on the owner's word, through a sensitive pull request here.
- Definitions given by `--agents`, by managed settings or in a folder added with `--add-dir` are not read: such a type counts as "model not named".
- The hook reads the call, not what the subagent then does; the ban in the prompt is matched by words, not understood.
