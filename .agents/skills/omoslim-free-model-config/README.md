# omoslim-free-model-config

An [OpenCode](https://opencode.ai) skill that keeps the `free` preset of
[`oh-my-opencode-slim`](https://www.npmjs.com/package/oh-my-opencode-slim) in sync
with the live OpenCode free model catalog, and routes every agent to the free
model that actually fits its job.

Free models rotate without notice. Deprecated entries vanish, context limits
differ from their paid counterparts, and an agent configured with a missing
model or an invalid reasoning `variant` silently stops working. This skill
turns that maintenance into a repeatable, validated procedure.

## What it does

1. Reads the current `free` preset and flags already-broken entries.
2. Fetches the live free model catalog for a given provider (`opencode` by
   default), using `models.dev` metadata as the source of truth.
3. Assigns each agent a model by role, not by brand — context window, reasoning
   variants, and modality support are matched to the agent's job.
4. Edits only `presets.<active>.free`, preserving every other preset and key.
5. Validates the result and reports a compact agent → model table with reasons.

## Requirements

- Python 3.9+
- An OpenCode installation with `oh-my-opencode-slim` configured at
  `~/.config/opencode/oh-my-opencode-slim.json` (or `.jsonc`)

No third-party Python packages are needed; the scripts only use the standard
library.

## Installation

Copy or clone this repository into your OpenCode skills directory:

```bash
git clone https://github.com/yekai1024/omoslim-free-model-config.git \
  ~/.config/opencode/skills/omoslim-free-model-config
```

OpenCode discovers the skill from `SKILL.md` and exposes it as
`omoslim-free-model-config`.

## Usage

Ask your agent something like:

- "Free models changed, update the omo-slim free preset."
- "Which free models exist?"
- "Route my agents by context window and vision support, no NVIDIA models."

Or run the scripts directly:

```bash
# Show the current preset as an agent -> model map, plus validation errors
python ~/.config/opencode/skills/omoslim-free-model-config/scripts/validate_config.py

# List the live free catalog
python ~/.config/opencode/skills/omoslim-free-model-config/scripts/free_models.py

# Machine-readable output, or lift the NVIDIA exclusion
python ~/.config/opencode/skills/omoslim-free-model-config/scripts/free_models.py --json
python ~/.config/opencode/skills/omoslim-free-model-config/scripts/free_models.py --include-nvidia
```

`validate_config.py` also accepts `--config PATH`, `--preset NAME`,
`--catalog FILE` (offline use), and `--allow-nvidia`.

## Routing policy

The default assignment table (adjust to whatever the live catalog offers):

| Agent | Needs | Default pick |
|---|---|---|
| `orchestrator` | primary model, planning + delegation, broad context | DeepSeek free, `high` |
| `fixer` | same family as the orchestrator for consistent edits | DeepSeek free, `high` |
| `oracle` | deepest reasoning, largest context for whole-repo review | strongest non-primary with 1M ctx, `max` |
| `librarian` | large context for long documents | largest-context free model, `high` |
| `explorer` | speed; small model, low effort | smallest/fastest free model, `low` |
| `designer` | must accept image input, strong general judgment | multimodal GLM/MiMo, `high` |
| `observer` | vision input (only when enabled) | any free vision model |

Selection rules:

- Prefer models described as coding/agentic for `orchestrator`, `fixer`, `oracle`.
- Prefer 1M context for `oracle` and `librarian`; 200K is enough for `designer`.
- Spread agents across distinct models to avoid shared free-tier quota contention.
- Ties break toward the more recent `release_date`.
- Models with `attachment: false` are unusable for `designer` and `observer`.
- A `variant` must exist in the model's effort values; omit it when the model
  exposes none.

## Gotchas

- `~/.cache/opencode/models.json` is a stale snapshot. Never route from it.
- Free-tier context limits are not paid limits — read `limit.context` from the
  free entry itself (`deepseek-v4.1-flash-free` is 200K even though the paid
  model is 1M).
- Everything missing from the live list must be replaced, even if the config
  still parses.
- A project-local `.opencode/oh-my-opencode-slim.json` overrides the user config;
  check it before claiming a change took effect.
- Changes apply on the next OpenCode run.

## Repository layout

```
SKILL.md                        # Skill definition and workflow
README.md                       # This file
LICENSE                         # MIT
scripts/common.py               # Shared fetch/lookup helpers
scripts/free_models.py          # Live free catalog listing
scripts/validate_config.py      # Preset validation and reporting
```

## License

MIT — see [LICENSE](LICENSE).
