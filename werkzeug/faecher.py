"""Angaben je Fach und gemeinsame Pfade für bauen.py, auswerten.py und veroeffentlichen.py.

Rein: nichts. Raus: FAECHER (Name, Klausur, Plan, Lernskript, Probeklausuren je Fach) und Ordnerpfade.
Optional je Fach: 'ordner' = Fachordner im Aufbau des Skills altfragen (src/index.json, out/NN.txt,
ergaenzt/NN.txt), sonst gilt QUELLE mit Unterordnern je Fach. 'durchgang' = Zieldatum des ersten Durchgangs,
sonst sieben Tage vor der Klausur. 'kernfakten' = Markdown-Datei mit Kernfakten zu Themen ohne Altfrage
(Aufbau in bauen.kernfakten_lesen), erscheint in der App am Ende der Themenliste. 'm2' = JSON-Datei mit
M2-Marke, Klappfeld und eigenen Fällen je Thema (Aufbau in FORMAT.md), liegt wie die Fragen nur lokal.
'vorlesung' = JSON-Datei mit dem Abgleich der Vorlesungsfolien gegen die Themen (Aufbau in FORMAT.md), nur lokal.
MEDITRICKS = Zuordnung der Meditricks-Videos zu den Themen aller Fächer (Aufbau in FORMAT.md), nur lokal.
M2_KAPITEL = Einstufung aller AMBOSS-Kapitel der App, ob sie Stoff des M2 sind (Aufbau in FORMAT.md), nur lokal.
Aufruf: from faecher import FAECHER, REPO, BUILD, DRIVE_APP, QUELLE, MEDITRICKS, M2_KAPITEL
"""
import os

# Repo-Wurzel und Ausgabeordner für Dateien mit echten Fragen (per .gitignore ausgeschlossen)
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__))).replace('\\', '/')
BUILD = f'{REPO}/build'

# Quellordner der Altfragen (wird nur gelesen) und der App-Ordner auf Drive
# Standard sind die Arbeitsordner auf diesem Rechner. Für einen Wiederaufbau aus der Sicherung (anderer Rechner,
# Testordner) lassen sie sich über die Umgebungsvariablen ALTFRAGEN_WORK und ALTFRAGEN_FACHORDNER umlenken
QUELLE = os.environ.get('ALTFRAGEN_WORK', 'C:/Users/joong/altfragen_work').replace('\\', '/')
# Fachordner des Skills altfragen, je Fach ein Unterordner (Einträge 'ordner' unten)
FACHORDNER = os.environ.get('ALTFRAGEN_FACHORDNER', 'C:/Users/joong/altfragen').replace('\\', '/')
DRIVE_APP = 'G:/Meine Ablage/01 Studium/Organisation/Altfragen-App'
MEDITRICKS = f'{QUELLE}/meditricks/zuordnung.json'
M2_KAPITEL = f'{QUELLE}/impp/m2kapitel/m2_kapitel.json'

# Lernskript und Probeklausuren je Fach, wie sie in der App stehen: lokal in app_quellen/<fach>, kein Skript
# setzt diesen Ordner neu. bauen.py prüft gegen das Lernskript und liest die Probeklausuren von dort.
# Neue Fassung: im Fachordner setzen (render.py, probeklausur.py), dann hierher kopieren
_R = f'{QUELLE}/app_quellen'
_MIBI = f'{_R}/mibi'
_INNERE = f'{_R}/innere'
_GYN = f'{_R}/gyn'
_UMWELT = f'{_R}/umwelt'
_HUMGEN = f'{_R}/humgen'
_NEURO = f'{_R}/neuro'
_PAED = f'{_R}/paed'
_DERMA = f'{_R}/dermato'
_ANAE = f'{_R}/anae'
_CHIR = f'{_R}/chir'
_ALLG = f'{_R}/allg'
_FRAUEN = f'{_R}/frauen'
_GOEK = f'{_R}/goek'
_PSYCH = f'{_R}/psych'

FAECHER = {
    'mibi': {
        'name': 'MiBi Teil 1',
        'klausur': '2027-02-12',
        'klausurInfo': '30 Fragen in 45 Minuten',
        'plan': 'rang',
        'lernskript': f'{_MIBI}/MiBi Teil 1 — Lernskript.md',
        'probeklausuren': [f'{_MIBI}/MiBi Teil 1 — Probeklausur 1.md', f'{_MIBI}/MiBi Teil 1 — Probeklausur 2.md'],
        'minuten': 45,
        'm2': f'{_MIBI}/MiBi Teil 1 — M2.json',
        'vorlesung': f'{QUELLE}/vorlesung/mibi_abgleich.json',
    },
    'innere': {
        'name': 'Innere Teil 1',
        'klausur': '2027-02-15',
        'klausurInfo': '60 Fragen in 90 Minuten',
        'plan': 'block-stufe',
        'lernskript': f'{_INNERE}/Innere Teil 1 — Lernskript.md',
        'probeklausuren': [f'{_INNERE}/Innere Teil 1 — Probeklausur 1.md',
                           f'{_INNERE}/Innere Teil 1 — Probeklausur 2.md'],
        'minuten': 90,
        'kernfakten': f'{_INNERE}/Innere Teil 1 — Kernfakten ohne Altfrage.md',
        'm2': f'{_INNERE}/Innere Teil 1 — M2.json',
    },
    'gyn': {
        'name': 'Gyn Testat',
        'klausur': '2027-01-08',
        'klausurInfo': 'Testat, 10 Fragen: 8 MC, 2 offen',
        'plan': 'block-stufe',
        'lernskript': f'{_GYN}/Gyn Testat — Lernskript.md',
        'probeklausuren': [],
        'minuten': None,
        'ordner': f'{FACHORDNER}/gyn',
        'durchgang': '2027-01-07',
    },
    'umwelt': {
        'name': 'Umweltmedizin',
        'klausur': '2027-02-08',
        'klausurInfo': '40 Fragen in 60 Minuten',
        'plan': 'rang',
        'lernskript': f'{_UMWELT}/Umweltmedizin — Lernskript.md',
        'probeklausuren': [f'{_UMWELT}/Umweltmedizin — Probeklausur 1.md', f'{_UMWELT}/Umweltmedizin — Probeklausur 2.md'],
        'minuten': 60,
        'ordner': f'{FACHORDNER}/umwelt',
        'durchgang': '2027-01-31',
        'm2': f'{_UMWELT}/Umweltmedizin — M2.json',
    },
    'humgen': {
        'name': 'Humangenetik',
        'klausur': '2027-02-12',
        'klausurInfo': '40 Fragen in 60 Minuten',
        'plan': 'rang',
        'lernskript': f'{_HUMGEN}/Humangenetik — Lernskript.md',
        'probeklausuren': [f'{_HUMGEN}/Humangenetik — Probeklausur 1.md', f'{_HUMGEN}/Humangenetik — Probeklausur 2.md'],
        'minuten': 60,
        'ordner': f'{FACHORDNER}/humgen',
        'durchgang': '2027-01-21',
        'm2': f'{_HUMGEN}/Humangenetik — M2.json',
    },
    'neuro': {
        'name': 'Neurologie',
        'klausur': '2027-06-30',
        'klausurInfo': '40 Fragen in 60 Minuten · Termin vorläufig',
        'plan': 'rang',
        'lernskript': f'{_NEURO}/Neurologie — Lernskript.md',
        'probeklausuren': [f'{_NEURO}/Neurologie — Probeklausur 1.md', f'{_NEURO}/Neurologie — Probeklausur 2.md'],
        'minuten': 60,
        'ordner': f'{FACHORDNER}/neuro',
        'durchgang': '2027-06-12',
        'm2': f'{_NEURO}/Neurologie — M2.json',
    },
    'paed': {
        'name': 'Kinderheilkunde',
        'klausur': '2027-07-02',
        'klausurInfo': '40 Fragen in 60 Minuten · Termin vorläufig',
        'plan': 'rang',
        'lernskript': f'{_PAED}/Kinderheilkunde — Lernskript.md',
        'probeklausuren': [f'{_PAED}/Kinderheilkunde — Probeklausur 1.md',
                           f'{_PAED}/Kinderheilkunde — Probeklausur 2.md'],
        'minuten': 60,
        'ordner': f'{FACHORDNER}/paed',
        'durchgang': '2027-06-12',
        'm2': f'{_PAED}/Kinderheilkunde — M2.json',
    },
    'dermato': {
        'name': 'Dermatologie',
        'klausur': '2027-07-20',
        'klausurInfo': '40 Fragen in 60 Minuten · Termin vorläufig',
        'plan': 'rang',
        'lernskript': f'{_DERMA}/Dermatologie — Lernskript.md',
        'probeklausuren': [f'{_DERMA}/Dermatologie — Probeklausur 1.md', f'{_DERMA}/Dermatologie — Probeklausur 2.md'],
        'm2': f'{_DERMA}/Dermatologie — M2.json',
        'minuten': 60,
        'ordner': f'{FACHORDNER}/derma',
        'durchgang': '2027-07-03',
    },
    'anae': {
        'name': 'Anästhesiologie',
        'klausur': '2027-07-12',
        'klausurInfo': '60 Fragen in 90 Minuten · Termin vorläufig',
        'plan': 'rang',
        'lernskript': f'{_ANAE}/Anästhesiologie — Lernskript.md',
        'probeklausuren': [f'{_ANAE}/Anästhesiologie — Probeklausur 1.md',
                           f'{_ANAE}/Anästhesiologie — Probeklausur 2.md'],
        'm2': f'{_ANAE}/Anästhesiologie — M2.json',
        'minuten': 90,
        'ordner': f'{FACHORDNER}/anae',
        'durchgang': '2027-06-26',
    },
    'chir': {
        'name': 'Chirurgie',
        'klausur': '2027-06-28',
        'klausurInfo': '60 Fragen in 90 Minuten · Termin vorläufig',
        'plan': 'rang',
        'lernskript': f'{_CHIR}/Chirurgie — Lernskript.md',
        'probeklausuren': [f'{_CHIR}/Chirurgie — Probeklausur 1.md', f'{_CHIR}/Chirurgie — Probeklausur 2.md'],
        'm2': f'{_CHIR}/Chirurgie — M2.json',
        'minuten': 90,
        'ordner': f'{FACHORDNER}/chir',
        'durchgang': '2027-06-12',
    },
    'allg': {
        'name': 'Allgemeinmedizin',
        'klausur': '2027-07-07',
        'klausurInfo': '40 Fragen in 60 Minuten · Termin vorläufig',
        'plan': 'rang',
        'lernskript': f'{_ALLG}/Allgemeinmedizin — Lernskript.md',
        'probeklausuren': [f'{_ALLG}/Allgemeinmedizin — Probeklausur 1.md',
                           f'{_ALLG}/Allgemeinmedizin — Probeklausur 2.md'],
        'm2': f'{_ALLG}/Allgemeinmedizin — M2.json',
        'minuten': 60,
        'ordner': f'{FACHORDNER}/allg',
        'durchgang': '2027-06-19',
    },
    'frauen': {
        'name': 'Frauenheilkunde',
        'klausur': '2027-07-05',
        'klausurInfo': '50 Fragen in 75 Minuten · Termin vorläufig',
        'plan': 'rang',
        'lernskript': f'{_FRAUEN}/Frauenheilkunde — Lernskript.md',
        'probeklausuren': [f'{_FRAUEN}/Frauenheilkunde — Probeklausur 1.md',
                           f'{_FRAUEN}/Frauenheilkunde — Probeklausur 2.md'],
        'm2': f'{_FRAUEN}/Frauenheilkunde — M2.json',
        'minuten': 75,
        'ordner': f'{FACHORDNER}/frauen',
        'durchgang': '2027-06-19',
    },
    'goek': {
        'name': 'Gesundheitsökonomie',
        'klausur': '2027-07-14',
        'klausurInfo': '35 Fragen in 90 Minuten · Termin vorläufig',
        'plan': 'rang',
        'lernskript': f'{_GOEK}/Gesundheitsökonomie — Lernskript.md',
        'probeklausuren': [f'{_GOEK}/Gesundheitsökonomie — Probeklausur 1.md',
                           f'{_GOEK}/Gesundheitsökonomie — Probeklausur 2.md'],
        'm2': f'{_GOEK}/Gesundheitsökonomie — M2.json',
        'minuten': 90,
        'ordner': f'{FACHORDNER}/gesoek',
        'durchgang': '2027-06-26',
    },
    'psych': {
        'name': 'Psychiatrie',
        'klausur': '2027-07-23',
        'klausurInfo': '40 Fragen in 60 Minuten · Termin vorläufig',
        'plan': 'rang',
        'lernskript': f'{_PSYCH}/Psychiatrie — Lernskript.md',
        'probeklausuren': [f'{_PSYCH}/Psychiatrie — Probeklausur 1.md',
                           f'{_PSYCH}/Psychiatrie — Probeklausur 2.md'],
        'minuten': 60,
        'ordner': f'{FACHORDNER}/psych',
        'durchgang': '2027-07-03',
        'm2': f'{_PSYCH}/Psychiatrie — M2.json',
    },
}
