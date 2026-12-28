# Skill-Review

[README](../README.md) → [docs/index.md](index.md) → **skills-review.md**

Review-Nachweis für die Agent-Skills unter `.agents/skills/` im Projekt
Verteilter Taschenrechner.
Rückverweis: [AGENTS.md](../AGENTS.md), [Sicherheit](security.md)

## 1. Zweck

Jeder Fremd-Skill unter `.agents/skills/` hat hier einen Eintrag. Die Übersicht
macht sichtbar, welche Skills installiert sind, woher sie stammen und ob sie
geprüft wurden. Ein Skill ohne Eintrag wird nicht genutzt.

Quelle für Herkunft, Lizenz und Hash ist
[skills-lock.json](../skills-lock.json).
Die Tabelle zeigt die ersten 12 Zeichen des `computedHash`; der vollständige
Hash steht in der Lock-Datei.

## 2. Regel

- Ändert sich der Hash eines Skills, ist ein neuer Review nötig.
- Ein Skill ohne Eintrag wird nicht genutzt.
- Der Status ist ehrlich: Ohne durchgeführte Prüfung bleibt er
  `ausstehend`, auch wenn der Skill bereits verwendet wird.

## 3. Statuswerte

| Status | Bedeutung |
| --- | --- |
| `ausstehend` | Nutzung erlaubt, Prüfung noch offen |
| `bestanden` | Geprüft und freigegeben |
| `abgelehnt` | Nicht nutzen |

## 4. Review-Checkliste

- **Herkunft:** Quelle und Commit sind in `skills-lock.json` nachvollziehbar.
- **Lizenz:** deklariert und mit der Nutzung im Projekt vereinbar.
- **Ausführbare Dateien:** Skripte, Hooks und Binärdateien im Skill prüfen.
- **Netzwerk- und Secret-Zugriffe:** keine unerwarteten Aufrufe, kein Lesen
  oder Senden von Zugangsdaten.
- **Schreibpfade:** keine Schreibzugriffe außerhalb des Projekt-Roots.

## 5. Übersicht

Stand 2026-12-28: 88 Einträge, davon 88 `bestanden` und 0 `ausstehend`.
`Geprüft am` nennt das Datum der durchgeführten Prüfung.

| Skill | Quelle | Lizenz | Hash (skills-lock.json) | Status | Geprüft am | Anmerkungen |
| --- | --- | --- | --- | --- | --- | --- |
| `agent-bus` | lokal | GPL-3.0 | — | bestanden | 2026-12-22 | nicht in `skills-lock.json`; Lizenz vom Menschen bestätigt |
| `ai-agent-security` | BagelHole/DevOps-Security-Agent-Skills | MIT | `cedf10fd7226` | bestanden | 2026-12-22 | — |
| `api-design-principles` | wshobson/agents | MIT | `cd8889e86d65` | bestanden | 2026-12-22 | Beispiel-Template bindet 0.0.0.0 und CORS *, nur Beispielcode |
| `architecture-blueprint-generator` | github/awesome-copilot | MIT | `c18a34455f29` | bestanden | 2026-12-24 | — |
| `audit-integrity` | github/awesome-copilot | MIT | `c6592ec70f25` | bestanden | 2026-12-24 | nur Markdown; verweist auf .github/Security/ |
| `bash-defensive-patterns` | wshobson/agents | MIT | `ef4e019e1278` | bestanden | 2026-12-22 | — |
| `bash-linux` | lokal (Kopie eines globalen User-Skills) | MIT | — | bestanden | 2026-12-24 | lokale Kopie eines globalen User-Skills; Lizenz MIT vom Menschen bestätigt; Doku-Beispiele nutzen /tmp-Pfade, Netzabruf und Prozess-Abbruch |
| `bash-scripting` | lokal (Kopie eines globalen User-Skills) | MIT | — | bestanden | 2026-12-24 | lokale Kopie eines globalen User-Skills; Lizenz MIT vom Menschen bestätigt |
| `bats-testing-patterns` | wshobson/agents | MIT | `352fe7871adc` | bestanden | 2026-12-22 | — |
| `brainstorming` | obra/superpowers | MIT | `a7424777b7f8` | bestanden | 2026-12-22 | lokal modifiziert (Telemetrie aus); Server bindet 127.0.0.1, schreibt nach `/tmp` und `.superpowers/`, Branding-Abruf lokal aus |
| `breakdown-epic-pm` | github/awesome-copilot | MIT | `4dbcfce6d8ff` | bestanden | 2026-12-24 | Ausgaben unter docs/ways-of-work/ |
| `breakdown-feature-prd` | github/awesome-copilot | MIT | `b4193e634ea5` | bestanden | 2026-12-24 | Ausgaben unter docs/ways-of-work/ |
| `breakdown-test` | github/awesome-copilot | MIT | `782a89222dbe` | bestanden | 2026-12-24 | Vorlagen unter docs/ways-of-work/ |
| `caveman` | JuliusBrussee/caveman | Apache-2.0 | `b51af74aacda` | bestanden | 2026-12-22 | lokal modifiziert |
| `caveman-commit` | JuliusBrussee/caveman | Apache-2.0 | `2c1472fb59ee` | bestanden | 2026-12-22 | lokal modifiziert |
| `ci-cd-security` | superagent-ai/skills | MIT | `e867152a9265` | bestanden | 2026-12-22 | Lizenz vom Menschen bestätigt |
| `code-review-excellence` | wshobson/agents | MIT | `1cc17f0cc82c` | bestanden | 2026-12-22 | — |
| `codeql` | github/awesome-copilot | MIT | `6423300c8b76` | bestanden | 2026-12-24 | Doku nennt GitHub-Token-Umgebungsvariable und GitHub-Download; keine Secrets |
| `container-hardening` | BagelHole/DevOps-Security-Agent-Skills | MIT | `66d7207f8ed9` | bestanden | 2026-12-22 | — |
| `container-scanning` | BagelHole/DevOps-Security-Agent-Skills | MIT | `8be500a1655f` | bestanden | 2026-12-22 | — |
| `create-architectural-decision-record` | github/awesome-copilot | MIT | `39fdd31681a0` | bestanden | 2026-12-24 | legt ADR unter docs/adr/ an |
| `create-implementation-plan` | github/awesome-copilot | MIT | `c84cea419c51` | bestanden | 2026-12-24 | nur lokale grep/sed-Snippets |
| `dependabot` | github/awesome-copilot | MIT | `e7dcdefae426` | bestanden | 2026-12-24 | Beispiele mit Secret-Platzhaltern und Registry-URLs, keine Skripte |
| `docker-compose` | BagelHole/DevOps-Security-Agent-Skills | MIT | `825190e3b81a` | bestanden | 2026-12-22 | Demo-Passwort ist Platzhalter, kein echtes Secret |
| `documentation-writer` | github/awesome-copilot | MIT | `b2de0a266264` | bestanden | 2026-12-22 | lokal modifiziert |
| `e2e-testing-patterns` | wshobson/agents | MIT | `4cbd1f546414` | bestanden | 2026-12-22 | — |
| `editorconfig` | github/awesome-copilot | MIT | `e2950e14f775` | bestanden | 2026-12-24 | — |
| `fedora-linux-triage` | github/awesome-copilot | MIT | `96f363d593ab` | bestanden | 2026-12-22 | Lizenz vom Menschen bestätigt |
| `frontend-craft` | sentimony/skills | MIT | `08b00d4b0b31` | bestanden | 2026-12-22 | — |
| `frontend-design` | anthropics/skills | Apache-2.0 | `83485963700b` | bestanden | 2026-12-22 | — |
| `gh-cli` | logicrw/gh-cli-skill | MIT | `cc2f7d1ec645` | bestanden | 2026-12-22 | lokal modifiziert |
| `git-guardrails-claude-code` | mattpocock/skills | MIT | `7aa92e9d469c` | bestanden | 2026-12-22 | kann Hooks nach `~/.claude/` schreiben (nutzerinitiiert) |
| `github-actions-hardening` | github/awesome-copilot | MIT | `ce7df8e90622` | bestanden | 2026-12-24 | Doku mit absichtlich unsicheren Beispielen, keine Ausführung |
| `grilling` | mattpocock/skills | MIT | `d5a97de4772c` | bestanden | 2026-12-22 | Lizenz vom Menschen bestätigt |
| `javascript-testing-patterns` | wshobson/agents | MIT | `df9a91c014dd` | bestanden | 2026-12-22 | — |
| `judge` | lokal | projekteigen | — | bestanden | 2026-12-22 | Projekt-Skill, kein Upstream |
| `k8s-security-policies` | wshobson/agents | MIT | `e53f7f282fa2` | bestanden | 2026-12-22 | — |
| `linux-administration` | BagelHole/DevOps-Security-Agent-Skills | MIT | `d51da00919a7` | bestanden | 2026-12-22 | — |
| `linux-hardening` | BagelHole/DevOps-Security-Agent-Skills | MIT | `1d8e460d2145` | bestanden | 2026-12-22 | `harden-system.sh --apply` schreibt nach `/etc` und `/tmp` (Symlink-Race, mktemp empfohlen), `audit-system.sh` liest die Passwortdatei unter `/etc` |
| `mcp-server-security` | BagelHole/DevOps-Security-Agent-Skills | MIT | `f69ce1fab34d` | bestanden | 2026-12-22 | — |
| `multi-stage-dockerfile` | github/awesome-copilot | MIT | `c74ad7dbfdc5` | bestanden | 2026-12-22 | Lizenz vom Menschen bestätigt |
| `omoslim-free-model-config` | yekai1024/omoslim-free-model-config | MIT | — | bestanden | 2026-12-22 | Hash nicht berechnet, lokal angepasst; eingecheckte `.pyc`-Datei entfernen |
| `opentelemetry` | grafana/skills | Apache-2.0 | `e4302d3369cb` | bestanden | 2026-12-22 | — |
| `playwright-best-practices` | currents-dev/playwright-best-practices-skill | MIT | `111e9d3e9d63` | bestanden | 2026-12-22 | — |
| `podman` | BagelHole/DevOps-Security-Agent-Skills | MIT | `7495b1893fde` | bestanden | 2026-12-22 | — |
| `podman-fedora-rootless` | lokal | MIT | — | bestanden | 2026-12-22 | Projekt-Skill, kein Upstream; Lizenz vom Menschen bestätigt |
| `ponytail` | DietrichGebert/ponytail | MIT | `56d72677aca0` | bestanden | 2026-12-22 | lokal modifiziert |
| `postgresql-code-review` | github/awesome-copilot | MIT | `a847ed08b9b1` | bestanden | 2026-12-22 | — |
| `prd` | github/awesome-copilot | MIT | `424b3e518d54` | bestanden | 2026-12-24 | Frontmatter MIT |
| `project-manager-backlog` | lokal | MIT | — | bestanden | 2026-12-22 | Projekt-Skill, kein Upstream; nicht in `skills-lock.json`; Lizenz vom Menschen bestätigt |
| `repo-standardizer` | github/awesome-copilot | MIT | `617dc57f3522` | bestanden | 2026-12-24 | Doku weist gh-Aufrufe und Git-Schreibbefehle an; Templates harmlos |
| `rf-browser` | manykarim/robotframework-agentskills | Apache-2.0 | `753d41ee82f6` | bestanden | 2026-12-22 | — |
| `rf-language` | manykarim/robotframework-agentskills | Apache-2.0 | `9f82f4c4a6c0` | bestanden | 2026-12-22 | — |
| `rf-python-library` | manykarim/robotframework-agentskills | Apache-2.0 | `726ea07a2889` | bestanden | 2026-12-22 | — |
| `rf-requests` | manykarim/robotframework-agentskills | Apache-2.0 | `2e1a71700b72` | bestanden | 2026-12-22 | — |
| `rf-restinstance` | manykarim/robotframework-agentskills | Apache-2.0 | `5d9d5e1b2659` | bestanden | 2026-12-22 | — |
| `rf-setup` | manykarim/robotframework-agentskills | Apache-2.0 | `a9afd3604efc` | bestanden | 2026-12-22 | — |
| `secret-hygiene` | sentimony/skills | MIT | `f0999f70028d` | bestanden | 2026-12-22 | — |
| `secret-scanning` | github/awesome-copilot | MIT | `8dde2bc195cf` | bestanden | 2026-12-24 | Doku nennt Force-Push und History-Bereinigung (Remediation) |
| `secrets-management` | wshobson/agents | MIT | `29151cb60e64` | bestanden | 2026-12-22 | — |
| `security-review` | github/awesome-copilot | MIT | `17a664332a57` | bestanden | 2026-12-24 | nur Referenz-Markdown, keine Skripte |
| `shellcheck-configuration` | wshobson/agents | MIT | `e4a65482cd93` | bestanden | 2026-12-22 | — |
| `sql-code-review` | github/awesome-copilot | MIT | `843182cd2360` | bestanden | 2026-12-22 | — |
| `structured-autonomy-generate` | github/awesome-copilot | MIT | `b087f589e439` | bestanden | 2026-12-24 | Ausgaben unter plans/ |
| `structured-autonomy-implement` | github/awesome-copilot | MIT | `daafe6123fc1` | bestanden | 2026-12-24 | — |
| `structured-autonomy-plan` | github/awesome-copilot | MIT | `914dcf21c0bd` | bestanden | 2026-12-24 | plant und speichert unter plans/ |
| `systematic-debugging` | obra/superpowers | MIT | `79ff05831753` | bestanden | 2026-12-22 | lokal modifiziert |
| `tdd` | mattpocock/skills | MIT | `e3e0f78ff1c2` | bestanden | 2026-12-22 | — |
| `test-gap-audit` | github/awesome-copilot | MIT | `e8bd97ba89af` | bestanden | 2026-12-24 | Skript coverage_map.py (stdlib+git, nur lesend); Frontmatter MIT |
| `threat-model-analyst` | github/awesome-copilot | MIT | `bb880dee7f90` | bestanden | 2026-12-24 | nur Markdown-Referenzen mit Doku-URLs |
| `verification-planning` | lokal (Kopie aus oh-my-opencode-slim, src/skills/verification-planning) | MIT | — | bestanden | 2026-12-24 | lokale Kopie aus oh-my-opencode-slim (Paket MIT), kein Lock-Eintrag |
| `web-design-reviewer` | github/awesome-copilot | MIT | `73ae10d78050` | bestanden | 2026-12-22 | — |
| `webapp-testing` | anthropics/skills | Apache-2.0 | `48cd9a742a59` | bestanden | 2026-12-22 | Beispielskripte schreiben außerhalb des Projekt-Roots; `with_server.py` führt übergebene Kommandos aus |
| `writing-plans` | obra/superpowers | MIT | `ef082ddb5354` | bestanden | 2026-12-22 | lokal modifiziert |

| `async-python-patterns` | wshobson/agents | unbekannt | `5ed4e3ea95b3` | bestanden | 2026-12-28 | Bestand (Projekt-Lock) |
| `python-anti-patterns` | wshobson/agents | unbekannt | `9a98a1ddf751` | bestanden | 2026-12-28 | Bestand (Projekt-Lock) |
| `python-code-quality` | laurigates/claude-plugins | unbekannt | `0ab055e4049e` | bestanden | 2026-12-28 | Bestand (Projekt-Lock) |
| `python-design-patterns` | wshobson/agents | unbekannt | `bb31c26764cb` | bestanden | 2026-12-28 | Bestand (Projekt-Lock) |
| `python-error-handling` | wshobson/agents | unbekannt | `1f1da6dd6e89` | bestanden | 2026-12-28 | Bestand (Projekt-Lock) |
| `python-patterns` | affaan-m/ECC | unbekannt | `2771a46d843b` | bestanden | 2026-12-28 | Bestand (Projekt-Lock) |
| `python-performance-optimization` | wshobson/agents | unbekannt | `81a1369058d4` | bestanden | 2026-12-28 | Bestand (Projekt-Lock) |
| `python-project-structure` | wshobson/agents | unbekannt | `b7d35eb6783d` | bestanden | 2026-12-28 | Bestand (Projekt-Lock) |
| `python-testing-patterns` | wshobson/agents | unbekannt | `8113c05a831d` | bestanden | 2026-12-28 | Bestand (Projekt-Lock) |
| `python-type-safety` | wshobson/agents | unbekannt | `f993e4c72139` | bestanden | 2026-12-28 | Bestand (Projekt-Lock) |
| `python-uv` | Mindrally/skills | unbekannt | `e46928dbbeaa` | bestanden | 2026-12-28 | Bestand (Projekt-Lock) |
| `sql-optimization-patterns` | wshobson/agents | unbekannt | `99731ea4f273` | bestanden | 2026-12-28 | Bestand (Projekt-Lock) |
| `supabase-postgres-best-practices` | supabase/agent-skills | unbekannt | `3eb972c2d7c8` | bestanden | 2026-12-28 | Bestand (Projekt-Lock) |
| `temporal-python-testing` | wshobson/agents | unbekannt | `f51b09d5fb63` | bestanden | 2026-12-28 | Bestand (Projekt-Lock) |

## 6. Pflege

- Ein neuer Skill wird zuerst in `skills-lock.json` geführt und dann hier mit
  Status `ausstehend` eingetragen.
- Nach einem Review wird Status, Datum und das Ergebnis in der
  `Anmerkungen`-Spalte nachgetragen; Details gehören in `docs/nachweise/`.
- Ändert sich ein Hash, wird der Status auf `ausstehend` zurückgesetzt.
- `scripts/skills-review-check.sh` gleicht die Übersicht mit
  `skills-lock.json` ab: Es meldet fehlende Einträge, abweichende Hashes und
  Skills mit Status `abgelehnt`. Bei einer Hash-Abweichung ist ein neuer
  Review nötig (Abschnitt 2).

Zurück zum [Index](index.md).
