# Testkonzept

[README](../README.md) → [docs/index.md](index.md) → **testing.md**

## 1. Zweck und Geltungsbereich

Dieses Dokument legt verbindlich fest, wie Tests ausgewählt, gestaltet und vor
einem Merge nachgewiesen werden. Es ergänzt den
[Dokumentations-Index](index.md) und die [Grundprinzipien](principles.md),
insbesondere TDD und die fachlichen Verträge.

Die Testebenen sind Mittel zur Risikoreduktion, keine Pflichtliste für jedes
Projekt. Fehlt eine Ebene, muss die Projektentscheidung begründen, warum sie
nicht zum Risiko und Zuschnitt des Systems passt.

## 2. Testebenen

### Unit-Tests

- **Prüfen:** Eine kleine Einheit isoliert, etwa eine Funktion, ein Modul oder
  eine Komponentenlogik, einschließlich ihrer relevanten Randfälle.
- **Prüfen ausdrücklich nicht:** Zusammenspiel mit realen externen Systemen
  oder den vollständigen nutzerrelevanten Ablauf.
- **Ablage im Projekt:** `tests/unit/` mit `pytest`
  (`test_*.py`) sowie `bats` (`*.bats`) für Shell-Skripte und Hooks.
- **Sinnvoll:** Bei deterministischer Logik, Validierungen, Berechnungen,
  Auth-Regeln, Konfiguration und Fehlerbehandlung. Sie liefern schnelles,
  gezieltes Feedback.

### Integrationstests

- **Prüfen:** Das Zusammenspiel mehrerer Komponenten oder eine konkrete Grenze
  zu einem externen System anhand des vereinbarten Vertrags.
- **Prüfen ausdrücklich nicht:** Alle Abläufe und Umgebungen des Gesamtsystems
  oder sämtliche nutzerseitigen Interaktionen.
- **Ablage im Projekt:** `tests/integration/` mit `pytest`; geprüft werden u. a.
  der gRPC-Pfad zwischen `frontend` und `backend` mit den calcops-Apps, die
  DB-vor-MQ-Reihenfolge, der durchgängige Trace samt Span-Link, die
  OTLP-Weiterleitung und Readiness-Zähler.
- **Sinnvoll:** Wenn Fehler an Schnittstellen, in Konfiguration oder beim
  Zusammenspiel wahrscheinlich sind. Externe Abhängigkeiten können durch
  kontrollierte Testinstanzen oder geeignete Testdoubles geprüft werden.

### End-to-End-Tests

- **Prüfen:** Einen nutzerrelevanten Ablauf durch die wesentlichen Komponenten
  über die vorgesehenen Schnittstellen.
- **Prüfen ausdrücklich nicht:** Jede interne Verzweigung oder alle
  Fehlerkombinationen im Detail.
- **Ablage im Projekt:** `tests/e2e/` mit Playwright gegen den laufenden
  Podman-Stack (`scripts/run-e2e.sh`); geprüft werden die horizontale
  Zweiteilung, Rechenabläufe, Division durch null und die
  Telemetrie-Zustellung.
- **Sinnvoll:** Für kritische Abläufe, deren Erfolg vom Zusammenwirken mehrerer
  Komponenten abhängt. Die Auswahl soll auf wenige aussagekräftige Abläufe
  begrenzt bleiben.

### Acceptance-Tests mit Robot Framework (optional)

- **Prüfen:** Fachliche Akzeptanzszenarien auf API-Ebene gegen den laufenden
  Stack, derzeit die Auth-Flows in `tests/robot/auth.robot`.
- **Ablage im Projekt:** `tests/robot/` mit `resources/stack.resource`;
  Ausführung über `scripts/run-robot.sh`.
- Die Suite ist optional und wird über `CALC_RUN_ROBOT=1` beziehungsweise das
  Skript aktiviert.

## 3. Auswahl der Testebene

Wähle die kleinste Ebene, die das Risiko der Änderung belastbar prüft:

- **Reine Logik:** Unit-Test; Integrationstest nur, wenn der Vertrag oder das
  Zusammenspiel betroffen ist.
- **Grenze zu einem externen System:** Integrationstest für den Vertrag und
  relevante Fehlerfälle. Unit-Tests können die interne Entscheidungslogik
  ergänzen.
- **Nutzerrelevanter Ablauf:** End-to-End-Test für den kritischen Durchstich;
  ergänzende Tests prüfen einzelne Regeln gezielter.

Neue nicht-triviale Logik braucht mindestens einen Test, der ohne die
entsprechende Änderung fehlschlägt. Der Test muss das erwartete Verhalten
prüfen, nicht die konkrete Implementierung nachbilden.

## 4. Der rote Test

Ein **roter Test** ist ein reproduzierbarer Test, der vor der Implementierung
ausgeführt wird und wegen des noch fehlenden oder fehlerhaften Verhaltens
fehlschlägt. Er belegt, dass die Anforderung tatsächlich geprüft wird.

Vor der Implementierung werden der ausgeführte Befehl und die aussagekräftige
Ausgabe festgehalten:

```text
Befehl: .venv/bin/pytest tests/unit/test_<thema>.py -v
Erwarteter Zustand: fehlgeschlagen
Ausgabe: <relevante Fehlerausgabe, z. B. AssertionError oder ModuleNotFoundError>
```

Der rote Test muss vor der Implementierung existieren; er darf nicht erst
nachträglich an das bereits gebaute Verhalten angepasst werden. Der Nachweis
gehört zu den Gate-Nachweisen in
[Projektstart, Abschnitt 6](project-start.md#6-task-abschluss-und-nachweise).

### Roter Test bei neu angelegten Python-Modulen

Abschnitt 4 verlangt einen Test, der **vor** der Implementierung existiert
und ohne sie fehlschlägt. Das setzt einen Codebestand voraus, gegen den der
Test laufen kann. Bei einem neuen Python-Modul oder Paket, das auf der Basis
noch nicht existiert, schlägt der Test typischerweise mit einem
`ImportError`/`ModuleNotFoundError` fehl. Für ein neu angelegtes Modul gilt
deshalb der gleichwertige Nachweis:

1. Die Tests werden **zuerst** geschrieben und ausgeführt. Der Lauf schlägt
   fehl, weil das Modul oder die Funktion noch fehlt.
2. Befehl, Exit-Code und die konkrete Fehlerausgabe werden festgehalten.
3. Der Nachweis wird versioniert abgelegt, nicht unter `tmp/`.

Die nachträgliche Rekonstruktion — die Suite auf die Basis kopieren und
laufen lassen — bestätigt, dass die Suite gegen die Basis fehlschlägt. Sie
ersetzt **nicht** die Aussage „der Test existierte vor der Implementierung“;
diese ist nur durch den Ablauf belegbar, nicht durch ein Artefakt.

## 5. Testort und Namenskonvention

Projektspezifische Konvention:

- **Ablage:**
  - `tests/unit/` — Unit-Tests (`test_*.py`), Shell-Tests (`test_*.bats`)
  - `tests/integration/` — Integrationstests (`test_*.py`)
  - `tests/e2e/` — Playwright-E2E-Tests (`test_stack_playwright.py`)
  - `tests/robot/` — optionale Robot-Framework-Suite (`*.robot`,
    `resources/*.resource`)
- **Dateiname:** `test_<thema>.py` für pytest, `test_<thema>.bats` für bats,
  `<thema>.robot` für Robot Framework.
- **pytest-Konfiguration:** `testpaths = ["tests"]`, `asyncio_mode = "auto"`,
  Marker `e2e` für den Browser-Test gegen den Stack.
- **Abweichungen oder zusätzliche Regeln:** Unit- und Integrationstests
  laufen ohne Container und Netzwerk; E2E- und Robot-Tests benötigen den
  laufenden Podman-Stack und die zugehörigen Skripte.

## 6. Werkzeuge und Befehle

Das Projekt verwendet folgende Werkzeuge und Befehle:

- **Testframework:** `pytest` (Python) und `bats` (Shell); zusätzlich
  Playwright für E2E und optional Robot Framework für Acceptance-Tests.
- **Assertion-Bibliothek:** pytest-Assertions beziehungsweise normale
  `assert`-Anweisungen; in Robot Framework eingebaute Assertions.
- **Runner-Befehle:**
  - Unit-Tests: `.venv/bin/pytest tests/unit -v`
  - Shell-Tests: `bats tests/unit/pre-commit-main-guard.bats
    tests/unit/autohook.bats tests/unit/test_doctor_and_hooks.bats
    tests/unit/test_clean_tmp.bats`
  - Hinweis: Integrationstests, E2E (`scripts/run-e2e.sh`) und Robot
    (`scripts/run-robot.sh`) entfallen mit dem Restart-v2-Reset (TASK-52) und
    werden beim Neuaufbau ergänzt.
- **Befehl für Hook oder CI:** Der `pre-commit`-Hook führt `ruff check`,
  `ruff format --check`, `pyright`, `shellcheck`, `taplo`, `yamllint` und die
  JSON-Syntaxprüfung aus; `pytest`, `bats` und `scripts/doctor.sh` stehen in
  den Pflichtbefehlen vor dem Merge in [quality.md](quality.md).

Die Gate-Konfiguration muss denselben dokumentierten Prüfauftrag ausführen.
Details stehen in [quality.md](quality.md).

## 7. Testdaten und Mocking

- Testdaten sind deterministisch, nachvollziehbar und auf den Testfall
  beschränkt.
- Echte Secrets, Zugangsdaten und personenbezogene Daten gehören weder in
  Testdateien noch in Testausgaben. Verwende ausschließlich geeignete
  Platzhalter oder synthetische Daten.
- Mocks und andere Testdoubles werden an Systemgrenzen eingesetzt, nicht
  wahllos für interne Zusammenarbeit. So bleiben Tests aussagekräftig, ohne
  Implementierungsdetails unnötig festzuschreiben.
- Tests müssen ihre benötigten Daten und Vorbedingungen selbst kontrollieren;
  sie dürfen nicht stillschweigend von einem zufälligen lokalen Zustand
  abhängen.

## 8. Abdeckung

Projektvorgabe: **Derzeit ist keine feste Coverage-Mindestschwelle
konfiguriert** (`pyproject.toml` enthält keine Coverage-Option). Eine
Schwelle einzuführen oder eine Ausnahme zuzulassen braucht eine dokumentierte
Entscheidung mit Begründung und Umfang. Coverage ist ein Hinweis auf geprüften
Code, kein Beleg dafür, dass die geprüften Erwartungen fachlich richtig sind.
Nach den [Grundprinzipien](principles.md) gelten Ausnahmen ohne dokumentierte
Entscheidung als Regelverstoß.

## 9. Tests im Gate und Nachweis

Vor einem Merge müssen die für die Änderung relevanten Tests erfolgreich
laufen. Pflichtbefehle und Hook-Umfang stehen in [quality.md](quality.md);
E2E- und Robot-Läufe sind für Änderungen relevant, die den Stack, die WebUI
oder die Telemetrie betreffen. Eine ausgelassene Ebene ist nach Abschnitt 2
begründet.

Für den Gate-Nachweis werden mindestens festgehalten:

- der tatsächlich ausgeführte Befehl,
- der Exit-Code,
- die aussagekräftige Log-Ausgabe oder ein dauerhafter Verweis darauf,
- der Stand, auf dem der Lauf ausgeführt wurde.

Der Nachweis muss zum geprüften Änderungsstand gehören. Ein früherer Lauf oder
ein Ergebnis von einem anderen Stand ersetzt ihn nicht.

### Nachweis an eine Invariante binden, nicht an eine Revision

Ein Nachweis, der den aktuellen HEAD nennt, veraltet mit jedem Commit, der
nur Voten, Nachweise oder Dokumentation hinzufügt. Der Nachweis wird dann
zum Anlass für eine weitere Gate-Runde, obwohl sich am geprüften Code nichts
geändert hat.

Ein Nachweis nennt deshalb:

- die Revision, die die geprüften Dateien zuletzt geändert hat,
- den Befehl, der ihre Unverändertheit belegt, samt Ausgabe,
- die Regel, dass er neu zu erzeugen ist, sobald sich eine der geprüften
  Dateien ändert.

Ein prüfender Agent, der eine Revision statt einer Invariante nennt, liefert
einen Nachweis, der beim nächsten Commit ungültig wird. Das ist ein Befund.

### Nachweise müssen versioniert sein

Ein Protokoll, das nur unter `tmp/`, `/tmp` oder in einem anderen ignorierten
Verzeichnis liegt, ist **kein** dauerhafter Verweis. Der Prüfer kann es nicht
zitieren, und nach einem Klon existiert es nicht mehr. Nachweise gehören
deshalb versioniert ins Repository, nach `docs/nachweise/<task-id>.md`. Das
Votum selbst steht als Kommentar im Backlog-Task.

Ein Nachweis, der eine Revision nennt, veraltet bei jedem weiteren Commit.
Besser ist es, ihn an eine Invariante zu binden: Nenne die Revision, die
die geprüften Dateien zuletzt geändert hat, den Befehl, der ihre
Unverändertheit belegt, und die Regel, dass der Nachweis neu zu erzeugen ist,
sobald sich eine der geprüften Dateien ändert.

```text
Letzte Aenderung der geprueften Dateien: <revision>
Befehl: git diff --name-only <revision>..HEAD -- <gepruefte Pfade>
Ausgabe: (leer)
Regel: Aendert ein Commit eine der geprueften Dateien, ist dieser
        Nachweis neu zu erzeugen.
```

Die allgemeinen Gate-Nachweise sind in
[Projektstart, Abschnitt 6](project-start.md#6-task-abschluss-und-nachweise)
beschrieben.

Die projektweite Abnahme mit den zugehörigen Durchlauf- und
Nachweis-Kriterien steht im [Abnahme-Katalog](abnahme.md).
