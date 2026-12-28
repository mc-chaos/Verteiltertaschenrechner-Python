---
name: omoslim-free-model-config
description: Refresh the oh-my-opencode-slim `free` preset from the current OpenCode free model catalog and re-route each agent to the best-fitting free model. Use when the user says free models changed/were updated, asks to update omo-slim free preset models, asks which free models exist, or wants agent-to-model routing based on context window, reasoning variants, modality support, or an exclusion policy such as "no NVIDIA models". Also use when a configured free model has disappeared or been deprecated.
---

# omoslim-free-model-config

Keep the `free` preset in `~/.config/opencode/oh-my-opencode-slim.json` aligned
with the live OpenCode free catalog, then assign each agent the free model that
fits its job.

## Konfigurationsschema

Dieses oh-my-opencode-slim kennt zwei Formen für `model`:

```json
{ "model": "provider/id", "variant": "high" }
{ "model": [ { "id": "provider/id", "variant": "high" },
             { "id": "provider/other", "variant": "low" } ] }
```

- Die Array-Form ist eine geordnete Kette: der erste Eintrag ist das
  Primärmodell, jeder weitere ein Fallback. Beide werden validiert.
- `variant` steht in der Array-Form im jeweiligen Objekt, in der String-Form
  als Geschwisterfeld des Eintrags.
- Einträge ohne `model` (etwa ein Agent, der nur `agents_add` trägt) sind
  zulässig, werden aber als Warnung gemeldet:
  `[warn] <preset>/<agent>: kein Modell konfiguriert`.
- `presets.<name>` muss existieren. Fehlt das gewünschte Preset, legt es der
  Auftraggeber an; `validate_config.py` nennt die vorhandenen Presets.

## Rules that matter

- **models.dev is the source of truth for metadata** (context, output, reasoning
  variants, modalities, cost). The plugin only sees a model id + variant.
- **`~/.cache/opencode/models.json` is a stale snapshot.** Never route from it.
  The live catalog rotates free models without notice.
- **Free tier limits are not paid limits.** e.g. `deepseek-v4.1-flash` and
  `glm-5.3-flash` are 1M-context when paid, but their `-free` variants are
  capped at 200K. Read `limit.context` from the free entry itself.
- **`variant` must exist in the model's effort values.** Omit `variant` when the
  model exposes no effort options. An invalid variant silently breaks the agent.
- **Deprecated/zero-cost leftovers disappear.** Anything missing from the live
  list must be replaced, even if the config still parses.
- Default exclusion policy for this user: **no NVIDIA/Nemotron models**, and
  **DeepSeek is the primary (orchestrator) model**. Confirm before deviating.

## Workflow

### 1. Read the current preset

```bash
python ~/.config/opencode/skills/omoslim-free-model-config/scripts/validate_config.py
```

This prints the current agent->model map, reports agents without a model as
warnings, and flags already-broken entries. It also inspects agents listed in
`marketplace.agents_add` and custom agents in the top-level `agents` object.

### 2. Fetch the live free catalog

```bash
python ~/.config/opencode/skills/omoslim-free-model-config/scripts/free_models.py
```

Add `--include-nvidia` only if the user lifts the exclusion. Add `--json` when
you need to compare or script the result.

### 3. Route each agent

Assign by job, not by brand. Use the table as a default, then adjust to the
actual catalog:

| Agent | Needs | Default pick |
|---|---|---|
| `orchestrator` | primary model, planning + delegation, broad context | DeepSeek free, `high` |
| `fixer` | same family as orchestrator for consistent edits | DeepSeek free, `high` |
| `oracle` | deepest reasoning, largest context for whole-repo review | strongest non-primary with 1M ctx, `max` |
| `librarian` | large context for long docs | largest-context free model, `high` |
| `explorer` | speed; small model, low effort | smallest/fastest free model, `low` |
| `designer` | **must accept image input**, strong general judgment | multimodal GLM/MiMo, `high` |
| `observer` | vision input (only if enabled) | any free vision model |

Additional selection rules:

- Prefer models whose description mentions coding or agentic work for
  `orchestrator`/`fixer`/`oracle`.
- Prefer 1M context for `oracle` and `librarian`; 200K is fine for page-level
  `designer` work.
- Do not put every agent on one model: separate free models avoid shared quota
  contention when several lanes run in parallel.
- If two candidates tie, prefer the more recent `release_date`.
- `attachment: false` models cannot be used for `designer` or `observer`.

### 4. Edit the preset

Edit only `presets.<active>.free` (or the preset named by the user) in
`~/.config/opencode/oh-my-opencode-slim.json` - or
`oh-my-opencode-slim.jsonc` if that file exists, since it takes precedence.
Preserve other presets, `skills`, `mcps`, and formatting. Keep `model` values
fully qualified as `opencode/<id>`.

### 5. Validate

```bash
python ~/.config/opencode/skills/omoslim-free-model-config/scripts/validate_config.py
```

Require `0 error(s)`. Warnings are acceptable only when intentional (for
example a deliberate non-free model or an agent that deliberately inherits its
model). The script checks unknown models, deprecated models, NVIDIA policy,
invalid variants, and missing variants, and warns about agents without a model
in the preset, in `marketplace.agents_add`, and among custom top-level agents.
Pass `--strict` to fail only when an agent has no model; other warnings such as
a non-free model do not block.

### 6. Report

Show a compact agent->model table with the reason for each pick (context,
variants, modality), state which models were dropped, and note that the change
applies on the next OpenCode run (restart if needed immediately).

## Notes

- Project-local `.opencode/oh-my-opencode-slim.json` overrides the user config;
  check it before claiming the change took effect.
- `scripts/validate_config.py` accepts `--config PATH`, `--preset NAME`,
  `--catalog FILE` (offline), `--allow-nvidia`, and `--strict`.
- Free catalog is per provider: pass `--provider` if the user routes through a
  provider other than `opencode`.

## Lokale Anpassung in diesem Projekt

Diese Kopie ist an das Schema der hier installierten oh-my-opencode-slim-Version
angepasst. Abweichungen zum Upstream:

- Die Konfiguration liegt projektlokal in `.opencode/oh-my-opencode-slim.json`
  und überschreibt die Benutzerkonfiguration. Aufrufe deshalb immer mit
  `--config`:
  `python .agents/skills/omoslim-free-model-config/scripts/validate_config.py --config .opencode/oh-my-opencode-slim.json`
- Skriptpfade sind relativ zum Projektwurzelverzeichnis. Die Upstream-Beispiele
  mit dem globalen Skills-Verzeichnis gelten hier nicht.
- `validate_config.py` prüft Primär- und Fallback-Modelle, akzeptiert beide
  `model`-Formen und meldet Einträge ohne Modell als Warnung. Zusätzlich prüft
  es Agenten aus `marketplace.agents_add` (ID nach dem letzten `/`) und
  benutzerdefinierte Agenten aus dem Top-Level-`agents`-Objekt; `--strict`
  beendet nur dann mit Status 1, wenn mindestens ein Agent kein Modell hat.
  Andere Warnungen wie ein nicht-kostenloses Modell blockieren nicht.
- Die Upstream-Routing-Tabelle nennt `librarian`; dieser Agent existiert hier
  nicht. Maßgeblich sind die Agenten im jeweiligen Preset, in
  `marketplace.agents_add` und im Top-Level-`agents`-Objekt.
- Das Verzeichnis wurde ohne `.git` übernommen; ein Update von Upstream
  überschreibt die lokalen Anpassungen.
