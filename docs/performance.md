# Performance

What it costs to make a view, how long it takes, how clean the layout is, and how much the assistant reads. Each section ends with the commands that produce its numbers.

## An assistant run

The harness (`benchmarks/harness.py`) runs Claude Code headless on the plugin, the way a user does in two turns:
1. The user asks for a view of a short process description and the assistant stops at the review gate.
2. The user approves, and the assistant embeds the diagram.

A run passes only if the assistant used the skill and stopped at the review gate, the final spec has no layout findings, the diagram is exactly what the generator draws from that spec, and the diagram is embedded in full.

Measured on 13 December 2026: version 1.0.0, Claude Sonnet 5.5 at low effort. The input was the text bench (`benchmarks/bench-text.md`), a fictional complaints-and-deliveries process of about 250 words. Five runs, after a pilot run that also passed:

| | median | range |
|---|---:|---:|
| cost (API price) | $0.13 | $0.12–0.14 |
| time | 28 s | 25–31 s |
| check rounds | 1 | 1–2 |
| assistant turns | 11 | 11–13 |
| runs that passed | 5 of 5 | |

The cost is what the tokens would cost at API prices. On a subscription, the run counts against your usage limit instead. Your own runs will differ with the model, the effort and the size of the architecture you describe.

To measure it yourself (this counts against your usage limit; without `--execute` it only shows the commands):

```bash
python3 benchmarks/harness.py run --ref archimate-kit--v1.0.0 --spec bench-text --pilot --execute
python3 benchmarks/harness.py run --ref archimate-kit--v1.0.0 --spec bench-text --repeats 5 --execute
python3 benchmarks/harness.py summary
```

## Layout quality

`benchmarks/bench.py` counts the geometry findings that the automatic layout leaves when a spec has no layout fields: crossings, lines through boxes, overlapping boxes, and labels in the wrong place.

- **The six specs of the corpus** (the three bundled examples and three of the diagrams in `docs/`) **and the four bench specs:** 0 findings in all ten.
- **26 specs that assistants wrote** (`benchmarks/agentspecs/`), including the ones that once needed the most rounds: 22 have no findings, and 4 have 5 findings between them. Those are the next layout problems to solve.

```bash
python3 benchmarks/bench.py
python3 benchmarks/bench.py benchmarks/bench-*.json
python3 benchmarks/bench.py benchmarks/agentspecs/*.json
```

All three are free and deterministic.

## What the assistant reads

The assistant reads `SKILL.md` first (about 7 KB), and the files under `references/` only when a step needs them. Together they come to about 52 KB, or roughly 13,000 tokens. The notation library (`notation-library.svg`, 32 KB) is not counted: a background page shows it as a picture, and for the macro names the skill sends the assistant to `--start` instead. `harness.py static` lists every file per phase, and the output size of each script call:

```bash
python3 benchmarks/harness.py static --ref worktree
```

## Keeping it fast

Every pull request runs a performance gate (`tools/perf_compare.py`). It blocks a change that makes the scripts more than 25% slower (and at least half a second), pushes one of the skill's core documents over its size limit, or adds layout findings. [MAINTAINING.md](../MAINTAINING.md#the-performance-gate) gives the thresholds under "The performance gate".
