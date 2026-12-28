# Language Server (LSP)

[README](../README.md) → [docs/index.md](index.md) → **lsp.md**

## 1. Zweck und Geltungsbereich

Dieses Dokument beschreibt, wie ein Projekt Language Server über OpenCode
einbindet: was der Schalter `lsp` in OpenCode V2 tatsächlich tut, wie er
konfiguriert wird, wo die Konfiguration liegt und welche Voraussetzungen
erfüllt sein müssen.

Es richtet sich an Projekte, die mit OpenCode arbeiten. Projekte ohne
OpenCode können dieses Dokument ignorieren.

## 2. Was `lsp` tut — und was nicht

Zwei Dinge werden oft verwechselt:

- **Das Konfigurationsfeld `lsp`** startet die eingebauten Language Server für
  die im Projekt erkannten Sprachen. Die Oberfläche zeigt dann Diagnosen:
  Typfehler, unaufgelöste Symbole, ungenutzte Importe. Der Server stellt
  außerdem einen Status-Endpunkt bereit.
- **Der Berechtigungsschlüssel `lsp`** existiert im V2-Berechtigungsobjekt und
  wird von Agenten-Konfigurationen verwendet; das Plugin dieser Umgebung
  gewährt ihn zum Beispiel seinen lesenden Agenten. Die veröffentlichte
  Dokumentation zu Berechtigungen hält gleichzeitig fest, dass `lsp` keine
  aktuelle V2-Core-Berechtigung ist.

Für die Praxis heißt das: Ob ein Agent tatsächlich LSP-Daten nutzen kann, hängt
von der OpenCode-Version, der Agenten-Konfiguration und dem installierten
Plugin ab. Der Berechtigungsschlüssel wird wie ein normaler Effekt-Schlüssel
behandelt (`allow`, `ask`, `deny`); ein Plugin kann ihn seinen lesenden Agenten
gewähren. Der verlässliche Nutzen von `"lsp": true` liegt beim Client; im
Zweifel prüft das Projekt mit einem Testaufruf, was seinen Agenten tatsächlich
zur Verfügung steht.

## 3. Konfiguration

Das Feld `lsp` steht in `opencode.json` beziehungsweise `opencode.jsonc`. Es
kennt zwei Formen:

```jsonc
// Alle eingebauten Language Server aktivieren
{ "lsp": true }

// Einzelne Server konfigurieren oder abschalten
{
  "lsp": {
    "pyright": {
      "command": ["pyright-langserver", "--stdio"],
      "extensions": [".py"]
    },
    "typescript": { "disabled": true }
  }
}
```

Felder eines Server-Eintrags:

| Feld | Pflicht | Bedeutung |
| --- | --- | --- |
| `command` | ja | Kommando und Argumente als Array |
| `extensions` | nein | Dateiendungen, für die der Server gilt. Ob Dateinamen ohne Endung wie `Dockerfile` greifen, prüft das Projekt mit einem Testaufruf. |
| `env` | nein | Umgebungsvariablen für den Serverprozess |
| `initialization` | nein | Initialisierungsoptionen |
| `disabled` | nein | `true` schaltet einen eingebauten Server ab |

Ein Eintrag mit `disabled: true` ist die einzige Form, die ohne `command`
auskommt; sie gilt nur für bereits eingebaute Server.

Die `opencode.jsonc` dieses Projekts aktiviert die eingebauten Language Server
mit `"lsp": true`. Ein Serverblock nach dem zweiten Beispiel kann bei Bedarf
ergänzt werden.

## 4. Ablageort

OpenCode liest Projektkonfiguration aus zwei Orten:

- `opencode.json` oder `opencode.jsonc` im Projektwurzelverzeichnis
- `.opencode/opencode.json` oder `.opencode/opencode.jsonc`

Beide werden zusammengeführt; die Datei unter `.opencode/` hat Vorrang vor der
Datei im Wurzelverzeichnis.

Für dieses Projekt ist die Ablage im Wurzelverzeichnis der richtige Ort:
`.opencode/` ist bis auf die projektlokale oh-my-opencode-Konfiguration von der
Versionierung ausgenommen (siehe [security.md](security.md)). Die
`opencode.jsonc` wird deshalb versioniert.

Konfigurationsänderungen gelten ohne Neustart; `opencode reload` auf der
Kommandozeile erzwingt ein Neuladen.

## 5. Voraussetzungen und Installation

`lsp: true` allein genügt nicht: Der Language Server der jeweiligen Sprache
muss installiert sein.

**Language Server werden immer projektlokal installiert.** Globale
Installationen wie `npm install -g`, `pip install --user` oder `go install` in
ein globales Verzeichnis verändern die Maschine, nicht das Projekt: Sie sind
nicht reproduzierbar, stehen in keiner Abhängigkeitsdatei und fehlen auf jedem
anderen Rechner. Ein Projekt installiert seine Server deshalb als
Entwicklungsabhängigkeit und startet sie über den Paketmanager des Projekts.

| Sprache | Language Server | Projektlokale Installation | Startbefehl |
| --- | --- | --- | --- |
| Python | `pyright` | `uv add --dev pyright` (in diesem Projekt bereits in `pyproject.toml`) | `.venv/bin/pyright-langserver --stdio` |
| Python (Alternative) | `python-lsp-server` | `uv add --dev python-lsp-server` | `uv run pylsp` |
| TypeScript, JavaScript | `typescript-language-server` | `npm install --save-dev typescript-language-server typescript` | `npx typescript-language-server --stdio` |
| Go | `gopls` | `go get -tool golang.org/x/tools/gopls@latest` (Go ab 1.24) | `go tool gopls` |
| Markdown | `marksman` | Release-Binary nach `.tools/marksman` legen (siehe [tools.md](tools.md)) | `.tools/marksman server` |
| Robot Framework | `robotframework-lsp` | `uv add --dev robotframework-lsp` | `uv run robotframework_ls` |

Für Server ohne Paketmanager — `rust-analyzer`, `jdtls`, `clangd` — legt das
Projekt das Binary in ein projekteigenes Verzeichnis ab, zum Beispiel
`.tools/`, und verweist in der Konfiguration darauf. `.tools/` gehört in die
`.gitignore`. Bezugsquelle und Beschaffung pflegt das Projekt in
[tools.md](tools.md); eine Version gehört in die Abhängigkeitsdatei des
Projekts oder in `skills-lock.json`, nicht in die README.

Die Tabelle nennt Beispiele, keine Pflicht. In diesem Projekt ist `pyright`
als Dev-Abhängigkeit installiert; die übrigen Einträge sind generische
Beispiele. Ein Projekt trägt seine tatsächlichen Server in seine Konfiguration
ein und pflegt sie in [tools.md](tools.md).

## 6. Beispiele je Dateityp

Die folgenden Einträge zeigen die Form für typische Dateitypen. Die Paketnamen
und Binaries stammen aus unterschiedlichen Quellen: aus der npm-Registry für
die Node-basierten Server, aus PyPI für die Python-basierten Server, aus den
GitHub-Releases für `marksman` und aus einer Container-Registry für das
Podman-Beispiel. Die Startbefehle prüft ein Projekt mit einem Testaufruf, bevor
es sich darauf verlässt.

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "lsp": {
    // JSON
    "json": {
      "command": ["npx", "vscode-json-languageserver", "--stdio"],
      "extensions": [".json", ".jsonc"]
    },

    // YAML, mit Kubernetes-Schema
    "yaml": {
      "command": ["npx", "yaml-language-server", "--stdio"],
      "extensions": [".yml", ".yaml"],
      "initialization": {
        "yaml": {
          "schemas": { "kubernetes": "k8s/**/*.yaml" },
          "kubernetesVersion": "1.31"
        }
      }
    },

    // Bash
    "bash": {
      "command": ["npx", "bash-language-server", "start"],
      "extensions": [".sh", ".bash"]
    },

    // Dockerfile und Containerfile
    "dockerfile": {
      "command": ["npx", "docker-langserver", "--stdio"],
      "extensions": ["Dockerfile", "Containerfile", ".dockerfile"]
    },

    // Markdown (Marksman, projektlokal unter .tools/)
    "markdown": {
      "command": [".tools/marksman", "server"],
      "extensions": [".md", ".markdown"]
    },

    // Language Server im Container (Podman), Projekt schreibgeschützt.
    // Alternative zu "yaml" oben: Es darf immer nur einer der beiden Einträge
    // aktiv sein, weil beide dieselben Dateiendungen beanspruchen.
    // "yaml-container": {
    //   "command": [
    //     "podman", "run", "--rm", "-i", "--userns=keep-id",
    //     "-v", "{env:PWD}:/workspace:ro", "-w", "/workspace",
    //     "quay.io/redhat-developer/yaml-language-server:latest"
    //   ],
    //   "extensions": [".yml", ".yaml"]
    // }
  }
}
```

Zu den Einträgen:

- **JSON:** `vscode-json-languageserver` ist der Server. Namensähnliche Pakete
  wie `json-language-server` sind Platzhalter ohne Server und dürfen nicht
  verwendet werden.
- **YAML:** `yaml-language-server` bringt den SchemaStore und den
  Kubernetes-CRD-Store ab Werk mit; beide sind standardmäßig aktiv. Das
  reservierte Schlüsselwort `kubernetes` in `yaml.schemas` lädt die
  Kubernetes-Schemata, `yaml.kubernetesVersion` wählt die Version. Ob das Feld
  `initialization` die Einstellungen als Initialisierungsoptionen erreicht,
  prüft das Projekt mit einem Testaufruf.
- **Podman und Docker:** Compose-Dateien sind YAML und fallen unter den
  YAML-Server. Der auskommentierte Eintrag `yaml-container` zeigt, wie ein
  Server selbst im Container läuft: `-i` für die Standardeingabe, `--rm` für
  ein sauberes Ende, `--userns=keep-id` für rootless Podman, damit Dateien dem
  Benutzer gehören, und `:ro` als Schreibschutz. Braucht der Server
  Schreibrechte, entfällt `:ro`. Von `yaml` und `yaml-container` darf nur einer
  aktiv sein. Der Block ist JSONC: Das abschließende Komma nach `markdown`
  bleibt stehen, damit sich `yaml-container` durch Entfernen der
  Kommentarzeichen aktivieren lässt.
- **Dockerfile:** Das Paket heißt `dockerfile-language-server-nodejs`, das
  Binary `docker-langserver`.
- **Kubernetes:** Zuständig ist der YAML-Server mit dem Schlüsselwort
  `kubernetes`; für Custom Resources ist der CRD-Store aktiv. Die Validierung
  fertiger Manifeste bleibt Aufgabe von `kubeconform` oder `kubectl` — das ist
  kein Language Server.
- **Markdown:** Empfohlen wird `marksman` — ein regulärer Language Server mit
  Completion, Definition, Referenzen, Rename und Diagnosen, der als
  eigenständiges Binary für macOS, Linux und Windows kommt. Der Pfad in der
  Konfiguration ist relativ zum Projektwurzelverzeichnis; startet der Server
  nicht, hilft ein absoluter Pfad. Marksman braucht einen Projektwurzelordner:
  Entweder ein Git-Repository oder eine `.marksman.toml` im Wurzelverzeichnis.
  Das npm-Paket `vscode-markdown-languageserver` ist **keine** Alternative: Es
  hat kein Binary, verlangt mehrere eigene Client-Requests
  (`markdown/fs/readFile`, Watcher) und ist laut eigenem README noch nicht mit
  anderen Clients getestet. Ein Markdown-Linter ist im `pre-commit`-Hook dieses
  Projekts derzeit nicht eingebunden (siehe [quality.md](quality.md)).

## 7. Zusammenspiel mit den Hooks

- Der `pre-commit`-Hook validiert gestagte `*.json`-Dateien. `*.jsonc` ist
  davon ausgenommen, damit Kommentare in `opencode.jsonc` zulässig bleiben.
- Die Linter-Konfiguration des Projekts (`.editorconfig`, `.yamllint`,
  `pyproject.toml`) gilt unverändert; `opencode.jsonc` ist eine
  Konfigurationsdatei wie jede andere.
- Diagnosen aus Language Servern ersetzen keine Tests und keinen Hook. Sie
  zeigen Fehler früh, ersetzen aber keinen Nachweis im Gate.

## 8. Agentenseitiger Weg

Für Agenten gibt es zwei Wege; keiner davon ist Teil dieses Projekts:

- **Nativ über Berechtigungen:** Der Berechtigungsschlüssel `lsp` ist im
  V2-Berechtigungsobjekt vorhanden. Ob er einem Agenten LSP-Daten verschafft,
  hängt von Version, Agenten-Konfiguration und Plugin ab; die veröffentlichte
  Dokumentation stuft ihn derzeit nicht als aktuelle V2-Core-Berechtigung ein.
  Ein Projekt prüft das am besten mit einem Testaufruf, statt es anzunehmen.
- **Über einen MCP-Server**, der LSP-Funktionen als Werkzeuge anbietet —
  Definitionen aufsuchen, Referenzen finden, Typen lesen, Diagnosen nach einer
  Änderung prüfen. Das ist ein eigener Baustein, unabhängig vom Feld `lsp`.

Die Vorteile liegen in der Präzision: Eine Suche nach einem Symbolnamen
liefert auch Kommentare, Zeichenketten und gleichnamige Symbole; ein Language
Server liefert die tatsächlichen Aufrufer. Grenzen bleiben: Ein Language
Server ersetzt weder Tests noch eine Architekturprüfung.

## 9. Bezug zu Tests und Gates

Diagnosen sind ein Hinweis, kein Nachweis. Was vor einem Merge nachgewiesen
werden muss, steht in [testing.md](testing.md) und
[project-start.md](project-start.md).
