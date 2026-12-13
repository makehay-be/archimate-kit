# Permissions

What the skill runs, what it reads and writes, and which approvals your assistant asks you for.

## What it runs

One script: `python3 <SKILLDIR>/scripts/archimate-view.py`, where `<SKILLDIR>` is the skill folder your assistant loaded. It needs only the Python standard library. It never opens a network connection and never installs anything.

The skill tells the assistant to run each call as a single plain command, without `;`, `&&` or `|`, because a compound command asks for an extra approval. A typical diagram takes three kinds of call:

- `--start <source>` once, before modeling;
- `<spec> --view` once per round, usually once;
- `<spec> <document> --embed`, only after you confirm the diagram.

After a round with findings, the assistant may also run `--pin-layout` and `--measure`. Everything else it does with its own file tools: it reads the skill's references and your source, and it writes the spec.

Besides Python itself, the only program it starts is a rasterizer, which turns the SVG into a PNG for the visual check. It uses the first of these that works: `rsvg-convert`, Inkscape, ImageMagick (only with librsvg), headless Chromium or Chrome, or the `cairosvg` package.

## What it reads

- the spec you pass;
- the source you pass to `--start` or `--estimate`, to estimate the time;
- for `--embed`, the target document and the SVG next to the spec;
- your house rules, `.archimate-kit/house-rules.md` or the old `.archimate-svg/huisregels.md`, searched upward from the spec's folder and then from the working directory;
- for `--migrate`, every spec, house-rules file and `.md` file under the path you name, except in a copy of the skill itself;
- for `--start` and `--doctor`, the places where an old `archimate-svg` install may live: `~/.claude/plugins/installed_plugins.json`, the `archimate-svg` folder under `~/.copilot/skills`, `~/.agents/skills` and `~/.claude/skills`, and `.github/skills/archimate-svg` in the current repo. It reports what it finds and removes nothing.

## What it writes

| Call | Writes |
|---|---|
| `spec.json out.svg`, `--library [library.svg]` | the SVG file you name, or stdout without one |
| `--view` | the spec, in place (it adds the nesting, and any relationship a nesting needs); `<name>.svg` next to the spec, or the `out.svg` you name, over any file of that name; a PNG in the system temp folder |
| `--chain` | `<name>.svg` next to the spec, or the `out.svg` you name; a PNG in the system temp folder |
| `--start`, `--estimate` | a small start-clock file in the system temp folder |
| `--start`, `--doctor` | a test diagram, `archimate-kit-doctor.svg`, in the system temp folder |
| `--embed` | the target document: it replaces the block between its `archimate-kit` markers, or appends one at the end |
| `--pin-layout`, `--nest` | the output file you name, or stdout without one |
| `--drawio`, `--archi` | the output file you name |
| `--migrate … --write` | the specs and house rules under the path you name, and the old diagram markers in any `.md` file there, your own documents included |

With the environment variable `ARCHIMATE_METRICS_LOG` set, each call also appends one JSON line to that file. It is off by default.

## What your assistant asks

The plugin does not pre-approve anything: it sets no `allowed-tools`. Approving shell commands for everyone who installs a plugin is a security decision, and it belongs to you, not to the plugin's author. So in Claude Code you approve each call: usually one for `--start`, one per `--view` round and one for `--embed`, plus a file-write approval for the spec unless you allow edits.

To skip those prompts, add one rule to your own settings, for example `~/.claude/settings.json`:

```json
{
  "permissions": {
    "allow": [
      "Bash(python3 <SKILLDIR>/scripts/archimate-view.py *)"
    ]
  }
}
```

Replace `<SKILLDIR>` with the path exactly as your assistant writes it in the command; the rule must match that text. The safest source for it is the rule Claude Code itself saves when you answer "Yes, and don't ask again". In Claude Code that path is in the plugin cache and includes the version, so the rule stops matching after a plugin update; then approve once more and save the new rule. The rule covers every mode of the script, including `--embed`, `--migrate --write` and the exports. The rule syntax is in the [Claude Code permissions documentation](https://code.claude.com/docs/en/permissions).

Other assistants have their own approval settings; the same reasoning applies.

The benchmark harness (`benchmarks/harness.py`) runs with a wider allow list, because nobody is there to approve its unattended runs. That list is not a recommendation for daily use.
