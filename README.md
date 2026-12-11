# Altfragen-App

Lern-App für Altfragen-Lernskripte, am Handy und am Laptop. Antwort antippen, Lösung danach, Plan je Thema bis zur Klausur. Zum erneuten Üben die Sammlungen ✗ (je falsch) und ☆ (markiert), keine Wiederholung nach Zeitplan.

Das Repo enthält nur Code. Fragen und Lernstand liegen auf Google Drive und werden erst nach der Anmeldung geladen.

## Aufbau

| Teil | Inhalt |
|---|---|
| `web/` | Die App, ohne Build-Schritt: `kern.js` (Logik), `markdown.js`, `drive.js` (Anmeldung, Drive), `app.js` (Bildschirme), `sw.js` (offline) |
| `werkzeug/` | Python: `bauen.py` erzeugt die Fragendatei aus den Rohdaten und prüft sie gegen das Lernskript, `veroeffentlichen.py` legt die App-Dateien auf Drive an und kürzt Lernwünsche (`hunt`, `wunsch`), `auswerten.py` wertet den Lernstand aus |
| `tests/` | `node --test tests/*.test.js` und `python -m unittest discover -s tests`, beide gegen dieselben Testvektoren in `tests/vektoren/`. Vor jeder Veröffentlichung lokal `python tests/pruefstand.py`: klickt die App mit Playwright in Handy- und Laptopgröße durch, mit einer Drive-Attrappe |
| `FORMAT.md` | Datenformate und Regeln für Abgleich, Stern und Sammlungen |

## Zugriff

Anmeldung mit Google, Berechtigung `drive.file`: Die App sieht nur Dateien, die das Projekt selbst angelegt hat. Der Zugang gilt eine Stunde und liegt im Browser, damit er ein Schließen der App übersteht. Danach erneuert ihn der nächste Tipp in der App: Mit dem gemerkten Konto als Hinweis öffnet Google nur kurz ein Fenster, das sich selbst schließt. Ohne Netz läuft die App mit dem zuletzt geladenen Stand weiter.

## Abgleich mit dem Lernskript

Abgeschaltet: Gelernt wird nur in der App. Die Konfiguration trägt für jedes Fach `"lernskript": null`, die App überspringt dann den Abgleich mit der .md. Der Code dafür bleibt (Regeln in `FORMAT.md`, Abschnitt „Abgleich“), ebenso `werkzeug/lernskript_ersetzen.py`, beide werden nicht mehr benutzt.

## Inhalt ändern

Lernskript und Probeklausuren je Fach liegen lokal in `altfragen_work/app_quellen/<fach>` (Pfade in `werkzeug/faecher.py`). Ablauf: im Fachordner neu setzen (`render.py`, bei geänderten Probeklausur-Fragen `probeklausur.py`), die Dateien nach `app_quellen/<fach>` kopieren, `python werkzeug/bauen.py <fach>`, dann `python werkzeug/veroeffentlichen.py fragen <fach>`. Hat eine Frage-ID neuen Inhalt, braucht es `--erzwingen`; das geht nur, solange es zu ihr weder Versuch noch Stern gibt. So auch, wenn aus einem Bruchstück eine eigene Frage wird (Zeile `EIGEN:` in der Quelle, Feld `eigen` in `FORMAT.md`): Die ID bleibt.

Kernfakten zu Blueprint-Themen liest `bauen.py` aus der Datei, die `kernfakten` in `faecher.py` nennt (bisher nur Innere): einem Altfragen-Thema zugeordnete als Klappfeld „Aus dem Blueprint“ in diesem Thema, die übrigen unter „Ohne Altfrage“. M2-Marke, Klappfeld „M2“ und eigene Fälle im Examensstil ebenso aus der Datei unter `m2` (MiBi, Innere, Humangenetik, Umweltmedizin), Aufbau in `FORMAT.md`.
