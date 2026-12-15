# Altfragen-App

Lern-App für Altfragen-Lernskripte, am Handy und am Laptop. Antwort antippen, Lösung danach, Plan je Thema bis zur Klausur. Zum erneuten Üben die Sammlungen ✗ (je falsch) und ☆ (markiert), keine Wiederholung nach Zeitplan.

Das Repo enthält nur Code. Fragen und Lernstand liegen auf Google Drive und werden erst nach der Anmeldung geladen.

## Aufbau

| Teil | Inhalt |
|---|---|
| `web/` | Die App, ohne Build-Schritt: `kern.js` (Logik), `markdown.js`, `drive.js` (Anmeldung, Drive), `app.js` (Bildschirme), `sw.js` (offline) |
| `werkzeug/` | Python: `bauen.py` erzeugt die Fragendatei aus den Rohdaten und prüft sie gegen das Lernskript, `veroeffentlichen.py` legt die App-Dateien auf Drive an und kürzt Lernwünsche (`hunt`, `wunsch`), `auswerten.py` wertet den Lernstand aus, `umzug.py` zieht die Dateien vom Projekt JARVIS ins Projekt Altfragen um |
| `tests/` | `node --test tests/*.test.js` und `python -m unittest discover -s tests`, beide gegen dieselben Testvektoren in `tests/vektoren/`. Vor jeder Veröffentlichung lokal `python tests/pruefstand.py`: klickt die App mit Playwright in Handy- und Laptopgröße durch, mit einer Drive-Attrappe |
| `FORMAT.md` | Datenformate und Regeln für Abgleich, Stern und Sammlungen |

## Zugriff

Anmeldung mit Google, Berechtigung `drive.file`: Die App sieht nur Dateien, die das Projekt selbst angelegt hat. Der Zugang gilt eine Stunde und liegt nur im Arbeitsspeicher, nie im Browserspeicher, den andere Seiten unter github.io mitlesen könnten. Nach Ablauf oder dem Schließen der App erneuert ihn der nächste Tipp: Mit dem gemerkten Konto als Hinweis öffnet Google nur kurz ein Fenster, das sich selbst schließt. Ohne Netz läuft die App mit dem zuletzt geladenen Stand weiter.

Der Lernplan für Hunt (`plan.json`) liegt wie Fragen und Lernstand auf Drive, nicht auf der öffentlichen Seite: lokal pflegen in `altfragen_work/app_quellen/plan.json`, hochladen mit `python werkzeug/veroeffentlichen.py plan`.

## Umzug ins Projekt Altfragen

1. Desktop-Client als `~/.config/jarvis/altfragen_client.json` ablegen, `python werkzeug/veroeffentlichen.py anmelden`, `python werkzeug/umzug.py` lesen, dann mit `--ausfuehren` (Sicherung im Vault unter `.backup`, alter Ordner heißt danach `Altfragen-App alt`).
2. Client-ID des Web-Clients in `web/konfig.js`, `ABLAGE` in `web/sw.js` hochzählen, mergen; auf jedem Gerät die App neu laden und neu anmelden.
3. Sobald kein Gerät mehr die alte Fassung nutzt, `umzug.py --ausfuehren` noch einmal: zieht Antworten nach, die bis dahin ins alte Projekt gingen.

## Abgleich mit dem Lernskript

Abgeschaltet: Gelernt wird nur in der App. Die Konfiguration trägt für jedes Fach `"lernskript": null`, die App überspringt dann den Abgleich mit der .md. Der Code dafür bleibt (Regeln in `FORMAT.md`, Abschnitt „Abgleich“), ebenso `werkzeug/lernskript_ersetzen.py`, beide werden nicht mehr benutzt.

## Inhalt ändern

Lernskript und Probeklausuren je Fach liegen lokal in `altfragen_work/app_quellen/<fach>` (Pfade in `werkzeug/faecher.py`). Ablauf: im Fachordner neu setzen (`render.py`, bei geänderten Probeklausur-Fragen `probeklausur.py`), die Dateien nach `app_quellen/<fach>` kopieren, `python werkzeug/bauen.py <fach>`, dann `python werkzeug/veroeffentlichen.py fragen <fach>`. Hat eine Frage-ID neuen Inhalt, braucht es `--erzwingen`; das geht nur, solange es zu ihr weder Versuch noch Stern gibt. So auch, wenn aus einem Bruchstück eine eigene Frage wird (Zeile `EIGEN:` in der Quelle, Feld `eigen` in `FORMAT.md`): Die ID bleibt.

Kernfakten zu Blueprint-Themen liest `bauen.py` aus der Datei, die `kernfakten` in `faecher.py` nennt (bisher nur Innere): einem Altfragen-Thema zugeordnete als Klappfeld „Aus dem Blueprint“ in diesem Thema, die übrigen unter „Ohne Altfrage“. M2-Marke, Klappfeld „M2“ und eigene Fälle im Examensstil ebenso aus der Datei unter `m2` (MiBi, Innere, Humangenetik, Umweltmedizin), Aufbau in `FORMAT.md`.
