"""Baut die Fragendatei der App aus den Quellen des Lernskripts und prüft sie gegen das echte Lernskript.

Rein: <QUELLE>/src/<fach>/index.json, out/<fach>/NN.txt, ergaenzt/<fach>/NN.txt (über fmt.lade),
      bei Fächern mit eigenem Fachordner dessen src/index.json, out/NN.txt, ergaenzt/NN.txt,
      <QUELLE>/erklaert/<fach>/NN.txt (ausgebaute Erklärungen, optional),
      das Lernskript und die beiden Probeklausuren des Fachs (nur gelesen),
      optional Kernfakten ohne Altfrage, die M2-Datei und den Vorlesungsabgleich des Fachs (Einträge kernfakten, m2
      und vorlesung in faecher.py).
Raus: build/fragen-<fach>.json nach FORMAT.md. Weicht das Gebaute vom Lernskript oder einer Probeklausur ab,
      wird die Liste der Abweichungen ausgegeben, nichts geschrieben und mit Code 1 beendet.
Die Aufbereitung (Reihenfolge, Nummerierung, Mischen der Optionen) folgt render.py der Quelle.
Aufruf: python werkzeug/bauen.py <fach aus faecher.py> [--lernskript <pfad>]
       (--lernskript prüft gegen ein neu gesetztes Lernskript statt gegen das auf Drive)
Schreibweisen: [x for x in liste if bedingung] baut eine Liste, {..} ebenso eine Menge oder ein Dictionary,
(..) einen Durchlauf ohne Zwischenliste; lambda v: ausdruck ist eine Funktion in einer Zeile, meist als
Sortierschlüssel; next(durchlauf, None) liefert den ersten Treffer oder None.
"""
import hashlib
import json
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kern
from faecher import BUILD, FAECHER, M2_KAPITEL, MEDITRICKS, QUELLE


def _fmt():
    # fmt aus dem Quellordner erst beim Bauen laden, damit die Prüffunktionen ohne Quelle testbar bleiben.
    # Hinten im Suchpfad, damit nichts Eigenes verdeckt wird. Raus: das Modul mit lade() und PIN
    if QUELLE not in sys.path:
        sys.path.append(QUELLE)
    import fmt
    return fmt


# ---------- Aufbereitung wie in render.py ----------

def meta_text(m):
    # `erwartet …` -> erwartet … (Backticks und Leerraum außen weg)
    return m.strip().strip('`').strip()


def gefragt_eintraege(g):
    # "- Text — 8×" -> "**8×** Text"; die Kopfzeile mit den Jahrgängen entfällt, Listenzeichen ebenso
    aus = []
    for zeile in g:
        if zeile.startswith('**So wurde gefragt**'):
            continue
        m = re.match(r'^- (.*?)\s+—\s+(\d+)×\s*$', zeile)
        eintrag = f'- **{m.group(2)}×** {m.group(1)}' if m else zeile
        aus.append(eintrag.removeprefix('- '))
    return aus


def optionen_mischen(schluessel, q):
    # Alle Optionen mischen, Sammeloptionen ("alle genannten" ...) ans Ende.
    # Jede Option ist ein Tupel (Text, Begründung, anzukreuzen?, ergänzt?); Startwert aus dem Schlüssel,
    # deshalb bei jedem Lauf dieselbe Reihenfolge wie im Lernskript
    opts = ([(o, w, True, False) for o, w in q['x']] + [(o, w, False, False) for o, w in q['o']]
            + [(o, w, False, True) for o, w in q['e']])
    rnd = random.Random(int(hashlib.md5(schluessel.encode('utf-8')).hexdigest(), 16))
    pin = _fmt().PIN
    frei = [x for x in opts if not pin.search(x[0])]
    fest = [x for x in opts if pin.search(x[0])]
    rnd.shuffle(frei)
    return frei + fest


def aussagen_trennen(stamm):
    # "Frage? 1 X, 2 Y, 3 Z." -> ("Frage?", ["X", "Y", "Z"]). Nur wenn die Nummern lückenlos ab 1 laufen
    m = re.search(r'([?:.])\s+(?=\(?1\)? )', stamm)
    if not m:
        return stamm, None
    kopf, rest = stamm[:m.start() + 1], stamm[m.end():].strip()
    teile = re.split(r'(?:^|,\s*)\(?(\d)\)?\s+', rest)
    # teile = [vorlauf, nummer1, text1, nummer2, text2, ...]; [1::2] = jede zweite ab Index 1
    nummern, texte = teile[1::2], teile[2::2]
    if len(nummern) < 3 or nummern != [str(i) for i in range(1, len(nummern) + 1)]:
        return stamm, None
    return kopf, [t.strip().rstrip('.').strip() for t in texte]


def quelle(fach):
    """Ordner der Quelle eines Fachs. Raus: {'index': Pfad zu index.json, 'out': Ordner, 'ergaenzt': Ordner}.

    Mit 'ordner' in FAECHER: Fachordner im Aufbau des Skills altfragen (src/, out/, ergaenzt/ direkt darin),
    sonst QUELLE mit einem Unterordner je Fach.
    """
    ordner = FAECHER[fach].get('ordner')
    if ordner:
        return {'index': f'{ordner}/src/index.json', 'out': f'{ordner}/out', 'ergaenzt': f'{ordner}/ergaenzt'}
    return {'index': f'{QUELLE}/src/{fach}/index.json', 'out': f'{QUELLE}/out/{fach}',
            'ergaenzt': f'{QUELLE}/ergaenzt/{fach}'}


def ergaenzung_anhaengen(o, erg):
    """Ergänzte Optionen (erg, gelesen aus ergaenzt/NN.txt) an die Fragen des Themas o hängen, über den Schlüssel Qnn.

    Wie fmt.lade der Quelle: Unbekannter Schlüssel = Fehler in o['errors']. Bei offenen Fragen legt die Ergänzung
    fest, ob positiv oder negativ gefragt ist. Raus: o, verändert.
    """
    for key, eq in erg['qs'].items():
        q = o['qs'].get(key)
        if q is None:
            o['errors'].append(f'ergaenzt: {key} gibt es im Thema nicht')
            continue
        q['e'], q['skip'] = eq['e'], eq['skip']
        if q['typ'] == 'offen' and eq['typ'] in ('positiv', 'negativ') and eq['e']:
            q['typ'] = eq['typ']
            q['war_offen'] = True
    return o


def thema_laden(fach, rang):
    # Ein Thema mit ergänzten Optionen. Fächer ohne eigenen Fachordner laden unverändert über fmt.lade der Quelle,
    # Fächer mit Fachordner lesen dieselben Dateien aus ihren eigenen Ordnern
    if not FAECHER[fach].get('ordner'):
        return _fmt().lade(QUELLE, fach, rang)
    p = quelle(fach)
    o = _fmt().parse_out(f'{p["out"]}/{rang:02d}.txt')
    pfad_erg = f'{p["ergaenzt"]}/{rang:02d}.txt'
    return ergaenzung_anhaengen(o, _fmt().parse_out(pfad_erg)) if os.path.exists(pfad_erg) else o


def ist_bruchstueck(q):
    return q['x'][0][0].lower().startswith('nicht rekonstruierbar')


def ist_leeres_bruchstueck(q):
    # Bruchstück ohne jede verwertbare Information -> nicht im Lernskript, nicht in der App
    return ist_bruchstueck(q) and not q['x'][0][1]


def gruppen_absetzen(md):
    # Fette Gruppenzeile direkt nach einem Stichpunkt würde als Fortsetzung gelesen -> Leerzeile davor
    aus = []
    for zeile in md.split('\n'):
        if zeile.startswith('**') and aus and aus[-1].lstrip().startswith('- '):
            aus.append('')
        aus.append(zeile)
    return '\n'.join(aus)


def titel_und_stufe(titel):
    # "Thema · A" -> ("Thema", "A"); ohne Suffix bleibt die Stufe leer
    m = re.match(r'^(.*) · ([ABC])$', titel)
    return (m.group(1), m.group(2)) if m else (titel, None)


# Hinweise, die so beginnen, belegen eine Wertung des Instituts (Klausureinsicht, Lösungsschlüssel).
# Die App zeigt sie deutlich, alle übrigen Hinweise klein
INSTITUT = re.compile(r'^\s*Institut wertet\b')


def hinweise_trennen(hinweise):
    """Hinweise in (Institutszeilen, übrige) trennen, die Reihenfolge innerhalb beider bleibt."""
    institut = [h for h in hinweise if INSTITUT.match(h)]
    rest = [h for h in hinweise if not INSTITUT.match(h)]
    return institut, rest


def herkunft(ids):
    """Herkunft als Semester, neueste zuerst, mehrfache mit "(2×)". Raus: (Text, Zahl der Vorkommen).

    "2526-14 · 2526W-07 · SS17-40" → ("25/26 (2×), SS 17", 3); Termin und Fragenummer fallen weg, schon kurze
    Angaben ("25/26 (2×)", "SS 17 W") zählen mit. Vier Ziffern ohne Semesterpaar ("2013") sind ein Jahr und bleiben.
    Unlesbare Angabe = Fehler, kein geratenes Semester.
    """
    zaehler, rang = {}, {}
    for i in ids.split(' · '):
        i = i.strip()
        if not i:
            continue
        mal = re.search(r'\((\d+)×\)', i)
        n = int(mal.group(1)) if mal else 1
        m = re.match(r'SS ?(\d{2})(?!\d)', i)
        if m:
            # Sommersemester liegt nach dem Wintersemester, das im selben Jahr endet
            sem, r = f'SS {m.group(1)}', (2000 + int(m.group(1)), 1)
        else:
            m = re.match(r'(\d{2})/?(\d{2})(?!\d)', i)
            if not m:
                raise ValueError(f'Herkunft nicht lesbar: {i!r}')
            von, bis = m.groups()
            if (int(von) + 1) % 100 == int(bis):
                sem, r = f'{von}/{bis}', (2000 + int(bis), 0)
            else:
                sem, r = von + bis, (int(von + bis), 0)
        zaehler[sem] = zaehler.get(sem, 0) + n
        rang[sem] = r
    # Sortierschlüssel: Jahr und Semesterhälfte, neueste zuerst
    text = ', '.join(f'{s} ({zaehler[s]}×)' if zaehler[s] > 1 else s
                     for s in sorted(zaehler, key=lambda s: rang[s], reverse=True))
    return text, sum(zaehler.values())


def frage_bauen(fach, t, n, schl, nr, abschnitt, q):
    # Eine Frage nach FORMAT.md; Typ und Lösung wie in render.py
    ids = t['q_ids'][n]
    institut, hinweis = hinweise_trennen(list(q['hinweis']))
    kurz, mal = herkunft(ids)
    stamm, aussagen = aussagen_trennen(q['stem'])
    optionen, loesung = [], None
    if ist_bruchstueck(q):
        typ = 'fragment'
        loesung = {'t': q['x'][0][0], 'w': q['x'][0][1]}
    elif q['typ'] == 'offen' or not (q['o'] or q['e']):
        typ = 'offen'
        loesung = {'t': q['x'][0][0], 'w': q['x'][0][1]}
    else:
        typ = 'negativ' if q['typ'] == 'negativ' else 'positiv'
        optionen = [{'t': o, 'w': w, 'richtig': c, 'erg': e, 'fest': bool(_fmt().PIN.search(o))}
                    for o, w, c, e in optionen_mischen(f'{fach}-{t["rank"]}-{schl}', q)]
    frage = {'id': f'{t["rank"]}.{schl}', 'nr': nr, 'abschnitt': abschnitt, 'mal': mal, 'typ': typ,
             'stamm': stamm, 'aussagen': aussagen, 'optionen': optionen, 'loesung': loesung,
             'neu': list(q['neu']), 'institut': institut, 'hinweis': hinweis, 'ids': ids, 'herkunft': kurz}
    # Eigene Frage aus einem Bruchstück (Zeile EIGEN der Quelle): Feld nur dann, Text = was überliefert war.
    # Fehlt das Feld, bleiben alle übrigen Fragen byte-gleich zu früheren Bauten
    if q.get('eigen'):
        frage['eigen'] = q['eigen']
    return frage


def erklaerungen_lesen(pfad, fehler):
    """Ausgebaute Erklärungen eines Themas lesen, falls die Datei existiert.

    Format: `@@Q Qnn` beginnt eine Frage, `W: <Optionstext> || <Begründung>` ersetzt die Begründung der Option,
    `EXTRA: <Fakt>` ersetzt die Zusatzfakten (Feld neu). Raus: {Qnn: {'w': {normal(Option): Begründung}, 'extra': [...]}}.
    Leere Begründung, leeres EXTRA und zwei Begründungen zur selben Option sind Fehler, damit nichts still verloren geht.
    """
    if not os.path.exists(pfad):
        return {}
    aus, akt = {}, None
    # utf-8-sig liest Dateien mit und ohne Byte-Order-Mark am Anfang
    with open(pfad, encoding='utf-8-sig') as d:
        for nr, zeile in enumerate(d, 1):
            zeile = zeile.rstrip('\r\n')
            if not zeile.strip():
                continue
            m = re.match(r'^@@Q (Q\d+)\s*$', zeile)
            if m:
                akt = aus.setdefault(m.group(1), {'w': {}, 'extra': []})
                continue
            m = re.match(r'^(W|EXTRA):\s?(.*)$', zeile)
            if akt is None or not m:
                fehler.append(f'{pfad} Zeile {nr}: nicht lesbar')
                continue
            if m.group(1) == 'EXTRA':
                if not m.group(2).strip():
                    fehler.append(f'{pfad} Zeile {nr}: EXTRA ohne Text')
                    continue
                akt['extra'].append(m.group(2).strip())
            else:
                # Option und Begründung durch || getrennt; partition teilt am ersten Vorkommen
                opt, trenner, grund = m.group(2).partition('||')
                if not trenner or not grund.strip():
                    fehler.append(f'{pfad} Zeile {nr}: W ohne Begründung nach ||')
                    continue
                if kern.normal(opt) in akt['w']:
                    fehler.append(f'{pfad} Zeile {nr}: zweite Begründung zu {kern.normal(opt)!r}')
                    continue
                akt['w'][kern.normal(opt)] = grund.strip()
    return aus


def erklaerungen_einsetzen(frage, erkl, ort, fehler):
    """Begründungen über den Optionstext zuordnen, nie über die Position. Unbekannte Option = Fehler."""
    bekannt = {kern.normal(o['t']) for o in frage['optionen']}
    for opt in erkl['w']:
        if opt not in bekannt:
            fehler.append(f'{ort}: Erklärung zu unbekannter Option {opt!r}')
    for o in frage['optionen']:
        grund = erkl['w'].get(kern.normal(o['t']))
        if grund is not None:
            o['w'] = grund
    if erkl['extra']:
        frage['neu'] = list(erkl['extra'])


def bauen(fach, fehler):
    """Fragendaten ohne Probeklausuren; Fehler der Quelle landen in 'fehler'.

    Raus: (daten, roh {frageId: Quellfrage}, Anzahl weggelassener leerer Bruchstücke).
    """
    cfg = FAECHER[fach]
    pfade = quelle(fach)
    with open(pfade['index'], encoding='utf-8') as d:
        idx = json.load(d)
    bloecke, block_nr = [], {}
    # Blöcke: "Block N · Titel" -> Nummer N und Titel ohne Vorsatz; Themen verweisen über die Zeilennummer
    for b in idx['blocks']:
        m = re.match(r'^Block (\d+) · (.*)$', b['title'])
        if not m:
            fehler.append(f'Blocktitel ohne Nummer: {b["title"]}')
            continue
        block_nr[b['line']] = int(m.group(1))
        bloecke.append({'nr': int(m.group(1)), 'titel': m.group(2), 'meta': meta_text(b['meta'])})
    themen, roh, leer = [], {}, 0
    for t in idx['topics']:
        if not os.path.exists(f'{pfade["out"]}/{t["rank"]:02d}.txt'):
            fehler.append(f'Thema {t["rank"]}: out-Datei fehlt')
            continue
        o = thema_laden(fach, t['rank'])
        if o['errors']:
            fehler.append(f'Thema {t["rank"]}: {o["errors"]}')
        titel, stufe = titel_und_stufe(t['title'])
        # Schlüssel Q01, Q02 ... in Quellreihenfolge. Qnn ist per Definition die Position n in q_ids und q_sub
        # desselben Themas (so legt die Quelle sie an). Leere Bruchstücke fallen raus, die Nummer läuft weiter
        schluessel = [f'Q{n + 1:02d}' for n in range(t['n_q'])]
        fehlend = [s for s in schluessel if s not in o['qs']]
        if fehlend:
            fehler.append(f'Thema {t["rank"]}: Fragen fehlen in out: {fehlend}')
            continue
        # Ausgebaute Erklärungen (erklaert/<fach>/NN.txt), Schlüssel Qnn wie in out
        erkl = erklaerungen_lesen(f'{QUELLE}/erklaert/{fach}/{t["rank"]:02d}.txt', fehler)
        fragen, abschnitte, akt, nr = [], [], None, 0
        for n, schl in enumerate(schluessel):
            q = o['qs'][schl]
            if ist_leeres_bruchstueck(q):
                leer += 1
                continue
            # Abschnitt wie im Lernskript: Ein neuer Titel beginnt einen Abschnitt, ohne Titel gilt der laufende weiter
            sub = t['q_sub'][n]
            if sub and sub != akt:
                akt = sub
                if sub not in [a['titel'] for a in abschnitte]:
                    abschnitte.append({'titel': sub, 'text': gruppen_absetzen(o['subs'][sub]) if sub in o['subs'] else ''})
            nr += 1
            frage = frage_bauen(fach, t, n, schl, nr, akt, q)
            if 'eigen' in frage and frage['typ'] not in ('positiv', 'negativ'):
                fehler.append(f'{frage["id"]}: eigene Frage ohne Optionen oder ohne Lösung')
            if schl in erkl:
                erklaerungen_einsetzen(frage, erkl[schl], frage['id'], fehler)
            fragen.append(frage)
            roh[frage['id']] = q
        # Erklärungen zu Fragen, die nicht gebaut wurden (unbekannt oder leeres Bruchstück), wären still verloren
        gebaut = {q['id'].split('.', 1)[1] for q in fragen}
        for s in erkl:
            if s not in gebaut:
                fehler.append(f'Thema {t["rank"]}: Erklärung zu {s}, die Frage gibt es nicht oder sie ist leer')
        themen.append({
            'rang': t['rank'], 'titel': titel, 'stufe': stufe,
            'block': block_nr[t['block']] if t['block'] is not None else None,
            'meta': meta_text(t['meta']), 'kern': gruppen_absetzen(o['kern']), 'falle': o['falle'] or None,
            'tabellen': '\n'.join(t['tables']).strip(), 'gefragt': gefragt_eintraege(t['gefragt']),
            'abschnitte': abschnitte, 'fragen': fragen,
        })
    daten = {'format': 1, 'fach': fach, 'name': cfg['name'], 'klausur': cfg['klausur'],
             'klausurInfo': cfg['klausurInfo'], 'stand': kern.jetzt_berlin(), 'plan': cfg['plan'],
             'bloecke': bloecke, 'themen': themen, 'probeklausuren': []}
    # Zieldatum des ersten Durchgangs nur, wenn das Fach eins festlegt; sonst rechnet die App mit Klausur − 7 Tage
    if cfg.get('durchgang'):
        daten['durchgang'] = cfg['durchgang']
    return daten, roh, leer


# ---------- Lernskript zerlegen (zum Prüfen) ----------

LOESUNG = re.compile(r'^\*\*Lösung:\*\*\s*(.*?)\s*$')
NICHT_UEBERLIEFERT = re.compile(r'^\*\*Lösung nicht überliefert\*\*')


def md_fragen(text):
    """Alle Fragen der .md mit Thema, Nummer, Stamm, Optionstexten, Merkmalen und Lösungszeile, in Dateireihenfolge."""
    aus, rang, akt = [], None, None
    for i, roh in enumerate(text.split('\n')):
        z = roh.removesuffix('\r')
        m = kern.THEMA.match(z)
        if m:
            rang, akt = int(m.group(1)), None
            continue
        if kern.UEBERSCHRIFT.match(z):
            akt = None
            continue
        m = kern.FRAGE.match(z)
        if m:
            # eigen: render.py hängt " · eigene Frage" an den Fragekopf einer eigenen Frage aus einem Bruchstück
            akt = {'rang': rang, 'nr': int(m.group(1)), 'zeile': i + 1, 'stamm': None, 'optionen': [],
                   'merkmale': [], 'loesung': None, 'nicht_ueberliefert': False,
                   'eigen': z.rstrip().endswith(' · eigene Frage')}
            aus.append(akt)
            continue
        if akt is None:
            continue
        m = kern.KASTEN.match(z)
        if m:
            # Merkmal wie beim Lesen in der App (auch mit angehängtem Folgeabsatz), sonst Option
            rolle = kern.merkmal(m.group(4))
            if rolle:
                akt['merkmale'].append(rolle)
            else:
                akt['optionen'].append(kern.normal(m.group(4)))
            continue
        m = LOESUNG.match(z)
        if m and akt['loesung'] is None:
            akt['loesung'] = m.group(1)
            continue
        if NICHT_UEBERLIEFERT.match(z):
            akt['nicht_ueberliefert'] = True
            continue
        # Erste nichtleere Zeile nach dem Fragekopf ist der Stamm
        if akt['stamm'] is None and z.strip():
            akt['stamm'] = z
    return aus


def lernskript_pruefen(daten, text):
    """Vergleicht jede Frage mit dem Lernskript über (Thema, Nummer). Raus: Liste der Abweichungen."""
    abw = []
    md = {}
    for f in md_fragen(text):
        if f['rang'] is None:
            abw.append(f'Zeile {f["zeile"]}: Frage {f["nr"]} vor dem ersten Thema')
        elif (f['rang'], f['nr']) in md:
            abw.append(f'Zeile {f["zeile"]}: Frage {f["rang"]}#{f["nr"]} doppelt')
        else:
            md[(f['rang'], f['nr'])] = f
    gebaut = set()
    for t in daten['themen']:
        for q in t['fragen']:
            ort = f'{q["id"]} (Thema {t["rang"]}, Frage {q["nr"]})'
            gebaut.add((t['rang'], q['nr']))
            f = md.get((t['rang'], q['nr']))
            if f is None:
                abw.append(f'{ort}: nicht im Lernskript')
                continue
            if kern.normal(f['stamm']) != kern.normal(q['stamm']):
                abw.append(f'{ort}: Stamm weicht ab: {f["stamm"]!r} / {q["stamm"]!r}')
            if f['eigen'] != ('eigen' in q):
                abw.append(f'{ort}: Kennzeichen eigene Frage weicht ab: Lernskript {f["eigen"]} / App {"eigen" in q}')
            # Optionen nach normal() in gleicher Reihenfolge; [.. for o in ..] = Liste der normalisierten Texte
            soll = [kern.normal(o['t']) for o in q['optionen']]
            if f['optionen'] != soll:
                abw.append(f'{ort}: Optionen weichen ab: {f["optionen"]} / {soll}')
            if q['typ'] in ('positiv', 'negativ'):
                richtig = ' · '.join(o['t'] for o in q['optionen'] if o['richtig'])
                if f['loesung'] is None or kern.normal(f['loesung']) != kern.normal(richtig):
                    abw.append(f'{ort}: Lösung weicht ab: {f["loesung"]!r} / {richtig!r}')
                if f['merkmale'] != ['unsicher']:
                    abw.append(f'{ort}: Merkmal-Kästchen {f["merkmale"]}')
            elif q['typ'] == 'offen':
                l = q['loesung']
                richtig = l['t'] + (f' — {l["w"]}' if l['w'] else '')
                if f['loesung'] is None or kern.normal(f['loesung']) != kern.normal(richtig):
                    abw.append(f'{ort}: Lösung weicht ab: {f["loesung"]!r} / {richtig!r}')
                if sorted(f['merkmale']) != ['falsch', 'unsicher']:
                    abw.append(f'{ort}: Merkmal-Kästchen {f["merkmale"]}')
            else:
                if not f['nicht_ueberliefert'] or f['merkmale']:
                    abw.append(f'{ort}: Bruchstück im Lernskript anders dargestellt')
    for (rang, nr), f in md.items():
        if (rang, nr) not in gebaut:
            abw.append(f'Zeile {f["zeile"]}: Frage {rang}#{nr} im Lernskript ohne Gegenstück')
    return abw


# ---------- Probeklausuren zuordnen ----------

PROBE_LOESUNG = re.compile(r'^\*\*([0-9]+) · (.*?)\*\* · Thema ([0-9]+)')


def probe_fragen(text):
    """Fragen einer Probeklausur: {nummer: {stamm, optionen}} und Lösungsteil {nummer: (lösung, thema)}."""
    fragen, loesungen, akt = {}, {}, None
    for roh in text.split('\n'):
        z = roh.removesuffix('\r')
        m = PROBE_LOESUNG.match(z)
        if m:
            akt = None
            loesungen.setdefault(int(m.group(1)), []).append((m.group(2), int(m.group(3))))
            continue
        if kern.UEBERSCHRIFT.match(z) or z.strip() == '---':
            akt = None
            continue
        m = kern.FRAGE.match(z)
        if m:
            akt = {'stamm': [], 'optionen': []}
            fragen.setdefault(int(m.group(1)), []).append(akt)
            continue
        if akt is None:
            continue
        m = kern.KASTEN.match(z)
        if m:
            akt['optionen'].append(m.group(4))
        elif z.strip() and not akt['optionen']:
            akt['stamm'].append(z.strip())
    return fragen, loesungen


def probe_zuordnen(daten, roh, text, name):
    """Ordnet jede Frage der Probeklausur über Thema, Stamm und Optionsmenge einer Frage-ID zu.

    Raus: (Frage-IDs in Klausurreihenfolge, Abweichungen). Nie über die Position.
    """
    abw = []
    fragen, loesungen = probe_fragen(text)
    nach_rang = {t['rang']: t for t in daten['themen']}
    ids = []
    for nr in sorted(set(fragen) | set(loesungen)):
        ort = f'{name}, Frage {nr}'
        if len(fragen.get(nr, [])) != 1 or len(loesungen.get(nr, [])) != 1:
            abw.append(f'{ort}: Frage oder Lösung fehlt oder ist doppelt')
            continue
        f, (loesung, rang) = fragen[nr][0], loesungen[nr][0]
        stamm = kern.normal(' '.join(f['stamm']))
        # Optionsmenge nach normal(); {.. for o in ..} = Menge der normalisierten Texte
        menge = {kern.normal(o) for o in f['optionen']}
        t = nach_rang.get(rang)
        # Alle Fragen des Themas mit Optionen, deren Quellstamm und Optionsmenge nach normal() gleich sind
        kandidaten = [q for q in (t['fragen'] if t else [])
                      if q['optionen'] and kern.normal(roh[q['id']]['stem']) == stamm
                      and {kern.normal(o['t']) for o in q['optionen']} == menge]
        if len(kandidaten) != 1:
            abw.append(f'{ort} (Thema {rang}): {len(kandidaten)} passende Fragen')
            continue
        q = kandidaten[0]
        # Lösungszeile: richtige Optionen in der Reihenfolge der Probeklausur
        reihenfolge = {kern.normal(o): i for i, o in enumerate(f['optionen'])}
        # Sortierschlüssel = Position der Option in der Probeklausur
        richtig = sorted((o['t'] for o in q['optionen'] if o['richtig']), key=lambda x: reihenfolge[kern.normal(x)])
        if kern.normal(loesung) != kern.normal(' · '.join(richtig)):
            abw.append(f'{ort}: Lösung {loesung!r} passt nicht zu {q["id"]}')
            continue
        ids.append(q['id'])
    if len(set(ids)) != len(ids):
        abw.append(f'{name}: eine Frage-ID kommt mehrfach vor')
    return ids, abw


# ---------- Kernfakten zu Themen ohne Altfrage ----------

def kernfakten_lesen(text, fehler):
    """Kernfakten-Datei in eine Liste [{gruppe, titel, kern}] in Dateireihenfolge, zugeordnete mit 'thema' (Rang).

    Aufbau: `# <Gruppe>` beginnt eine Gruppe, `## <Thema>` ein Thema, alles bis zur nächsten Überschrift ist sein
    Kern (Markdown). Eine Zeile `→ Thema <Rang>` direkt unter der Themenzeile ordnet es einem Altfragen-Thema zu.
    Thema vor der ersten Gruppe, Thema ohne Text und doppelter Titel sind Fehler.
    """
    aus, gruppe, akt = [], None, None
    # Ein Byte-Order-Mark am Dateianfang (manche Windows-Editoren setzen es) würde die erste Überschrift verdecken
    text = text.removeprefix(chr(0xFEFF))
    for nr, roh in enumerate(text.split('\n'), 1):
        z = roh.removesuffix('\r')
        if z.startswith('# '):
            gruppe, akt = z[2:].strip(), None
            continue
        if z.startswith('## '):
            if gruppe is None:
                fehler.append(f'Kernfakten Zeile {nr}: Thema vor der ersten Gruppe')
            akt = {'gruppe': gruppe, 'titel': z[3:].strip(), 'kern': []}
            aus.append(akt)
            continue
        # Zuordnung nur als erste Zeile unter der Themenzeile, damit ein Pfeil im Text nie als Zuordnung gilt
        zu = re.fullmatch(r'→ Thema (\d+)\s*', z)
        if akt is not None and zu and not akt['kern'] and 'thema' not in akt:
            akt['thema'] = int(zu.group(1))
        elif akt is not None:
            akt['kern'].append(z)
        elif z.strip():
            fehler.append(f'Kernfakten Zeile {nr}: Text außerhalb eines Themas')
    titel = [t['titel'] for t in aus]
    for t in aus:
        t['kern'] = '\n'.join(t['kern']).strip()
        if not t['kern']:
            fehler.append(f'Kernfakten: {t["titel"]} ohne Text')
        if titel.count(t['titel']) > 1:
            fehler.append(f'Kernfakten: {t["titel"]} doppelt')
    return aus


# ---------- M2-Gewichtung ----------

# AMBOSS-Artikel-ID: 3–16 Zeichen aus Buchstaben, Ziffern, _ und -; dieselbe Regel prüft die App vor jedem Link
AMBOSS_ID = re.compile(r'[A-Za-z0-9_-]{3,16}')

def m2_marke(m, ort, fehler):
    """Marke {wert, skala, quelle, warum, kapitel?, links?, kein?} aus einem Eintrag der M2-Datei; passt ein Wert nicht zur
    Skala: None und ein Eintrag in 'fehler'. 'kapitel' (je AMBOSS-Kapitel Titel, Wert und, falls vorhanden, die
    Artikel-ID für den Link in der App), 'links' (Kapitel ohne IMPPact bei geschätztem Wert, Titel und ID) und 'kein'
    (Einschätzung „kein M2“) stehen nur, wenn die Quelle sie hat.
    Eine ID, die nicht AMBOSS_ID entspricht, ist ein Fehler."""
    skala, wert = m.get('skala'), m.get('wert')
    kapitel = m.get('kapitel')

    # Punkte als ganze Zahlen von 0 bis zur Skala: isinstance schließt Kommazahlen und Text aus; bool ist in Python
    # auch int, deshalb eigens ausgeschlossen
    def zahl(x):
        return isinstance(x, int) and not isinstance(x, bool)
    if not zahl(skala) or not zahl(wert) or not 0 <= wert <= skala:
        fehler.append(f'{ort}: Wert {wert!r} passt nicht zur Skala {skala!r}')
        return None
    if kapitel is not None and not (isinstance(kapitel, list) and all(
            isinstance(k, dict) and isinstance(k.get('titel'), str) and k['titel'].strip() and zahl(k.get('wert'))
            and 0 <= k['wert'] <= skala for k in kapitel)):
        fehler.append(f'{ort}: Kapitel brauchen Titel und einen Wert bis zur Skala {skala!r}')
        return None
    # Artikel-ID nur in der Form, aus der die App gefahrlos einen Link baut; fullmatch prüft den ganzen Text
    falsch = [k['id'] for k in kapitel or [] if 'id' in k
              and not (isinstance(k['id'], str) and AMBOSS_ID.fullmatch(k['id']))]
    if falsch:
        fehler.append(f'{ort}: AMBOSS-ID {falsch[0]!r} hat nicht die Form {AMBOSS_ID.pattern}')
        return None
    # Kapitel ohne IMPPact, nur als Link: Titel und gültige ID, nur bei geschätztem Wert (sonst stehen sie in kapitel)
    links = m.get('links')
    if links is not None and not (isinstance(links, list) and m.get('quelle') == 'Einschätzung' and all(
            isinstance(k, dict) and isinstance(k.get('titel'), str) and k['titel'].strip()
            and isinstance(k.get('id'), str) and AMBOSS_ID.fullmatch(k['id']) for k in links)):
        fehler.append(f'{ort}: links nur bei Einschätzung, je Kapitel Titel und AMBOSS-ID')
        return None
    marke = {'wert': wert, 'skala': skala, 'quelle': m.get('quelle', ''), 'warum': m.get('warum', '')}
    if kapitel:
        # {**a, **b} vereinigt zwei Dictionaries; die ID kommt nur hinzu, wenn die Quelle sie hat
        marke['kapitel'] = [{'titel': k['titel'], 'wert': k['wert'], **({'id': k['id']} if 'id' in k else {})}
                            for k in kapitel]
    if links:
        marke['links'] = [{'titel': k['titel'].strip(), 'id': k['id']} for k in links]
    if m.get('kein') is True:
        marke['kein'] = True
    return marke


def m2_einbauen(fach, daten, quelle, fehler):
    """M2-Angaben an die Themen hängen und eigene Fälle im Examensstil hinten an ihr Thema anfügen.

    Rein: Fragendaten nach dem Abgleich mit Lernskript und Probeklausuren (die Fälle stehen in keinem von beiden) und
    die Quelle {"themen": {"<rang>": {"wert", "skala", "quelle", "warum", "kapitel", "kein", "kern", "faelle"}},
    "ohneAltfrage": {"<Titel>": {"wert", "skala", "quelle", "warum", "kapitel", "kein"}}}, Aufbau in FORMAT.md.
    Raus: nichts, ändert daten. Fehler (unbekannter Rang oder Titel, Wert außerhalb der Skala, leerer Punkt im
    Klappfeld, Fall ohne richtige Option) landen in 'fehler'. Fälle bekommen die ID <rang>.M01 usw., ihre Optionen
    werden fest je ID gemischt.
    """
    # Kernfakten ohne Altfrage: nur die Marke, zugeordnet über den Titel der Kernfakten-Datei
    nach_titel = {t['titel']: t for t in daten.get('ohneAltfrage', [])}
    for titel, m in quelle.get('ohneAltfrage', {}).items():
        ort = f'M2 ohne Altfrage {titel!r}'
        if titel not in nach_titel:
            fehler.append(f'{ort}: kein Kernfakten-Thema mit diesem Titel')
            continue
        marke = m2_marke(m, ort, fehler)
        if marke:
            nach_titel[titel]['m2'] = marke

    nach_rang = {t['rang']: t for t in daten['themen']}
    for schl, m in quelle.get('themen', {}).items():
        ort = f'M2 Thema {schl}'
        t = nach_rang.get(int(schl)) if str(schl).isdigit() else None
        if t is None:
            fehler.append(f'{ort}: kein Thema mit diesem Rang')
            continue
        marke = m2_marke(m, ort, fehler)
        if marke is None:
            continue
        t['m2'] = marke
        # Klappfeld: Abschnitte mit Titel und kräftig bzw. blass markierten Punkten; Abschnitte ohne Punkt fallen weg
        kern = []
        for ab in m.get('kern') or []:
            stark, blass = ab.get('stark') or [], ab.get('blass') or []
            if not all(isinstance(p, str) and p.strip() for p in stark + blass):
                fehler.append(f'{ort}: leerer Punkt im Klappfeld-Abschnitt {ab.get("titel")!r}')
            elif stark or blass:
                kern.append({'titel': ab.get('titel', ''), 'stark': stark, 'blass': blass})
        if kern:
            t['m2kern'] = kern
        nr = max((q['nr'] for q in t['fragen']), default=0)
        for k, f in enumerate(m.get('faelle', []), start=1):
            fid = f'{t["rang"]}.M{k:02d}'
            opts = f.get('optionen') or []
            if len(opts) < 4 or not any(o.get('richtig') for o in opts) or not all(o.get('t') and o.get('w') for o in opts):
                fehler.append(f'{fid}: Fall braucht mindestens vier Optionen mit Text und Begründung und eine richtige')
                continue
            # Feste Mischung je Fach und ID, damit die richtige Antwort nicht immer an derselben Stelle steht
            # und ein Neubau dieselbe Reihenfolge ergibt
            gemischt = list(opts)
            random.Random(f'{fach}-{fid}').shuffle(gemischt)
            nr += 1
            t['fragen'].append({
                'id': fid, 'nr': nr, 'abschnitt': None, 'mal': 0, 'typ': 'positiv', 'stamm': f['stamm'],
                'aussagen': None, 'loesung': None, 'neu': list(f.get('neu', [])), 'institut': [], 'hinweis': [],
                'ids': '', 'herkunft': '', 'm2fall': True,
                'optionen': [{'t': o['t'], 'w': o['w'], 'richtig': bool(o.get('richtig')), 'erg': False, 'fest': False}
                             for o in gemischt]})


def m2_kapitel_einbauen(daten, quelle, fehler):
    """Jedes AMBOSS-Kapitel als Stoff des M2 oder nicht kennzeichnen, damit die App beide verschieden färbt.

    Rein: daten nach m2_einbauen und blueprint_verteilen, dazu die Einstufung {"kapitel": {"<AMBOSS-ID>": {"m2":
    true|false, ...}}}. Raus: (Zahl der M2-Kapitel, Zahl der übrigen), jede ID einmal gezählt; ändert daten: Feld 'm2'
    an jedem Kapitel mit ID in 'kapitel' und 'links'. Verbunden über die ID. Fehlt ein Kapitel in der Einstufung oder
    ist sein Wert nicht true oder false, landet das in 'fehler', damit kein neues Kapitel ungekennzeichnet bleibt.
    """
    stufen = quelle.get('kapitel') if isinstance(quelle, dict) else None
    if not isinstance(stufen, dict):
        fehler.append('M2-Kapitel: Einstufung ohne Feld kapitel')
        return 0, 0
    gezaehlt = {}
    # Alle Orte mit M2-Marke: Themen, ihre Blueprint-Felder und Kernfakten ohne Altfrage
    orte = [(f'Thema {t["rang"]}', t) for t in daten['themen']]
    orte += [(f'Thema {t["rang"]}, {b["titel"]!r}', b) for t in daten['themen'] for b in t.get('blueprint', [])]
    orte += [(f'ohne Altfrage {t["titel"]!r}', t) for t in daten.get('ohneAltfrage', [])]
    for ort, t in orte:
        m = t.get('m2') or {}
        for k in m.get('kapitel', []) + m.get('links', []):
            if 'id' not in k:
                continue
            e = stufen.get(k['id'])
            # bool prüfen statt „wahr“: ein Text wie "nein" wäre sonst auch wahr
            if not isinstance(e, dict) or not isinstance(e.get('m2'), bool):
                fehler.append(f'M2-Kapitel {ort}: {k["titel"]!r} ({k["id"]}) ist nicht eingestuft')
                continue
            k['m2'] = gezaehlt[k['id']] = e['m2']
    ja = sum(gezaehlt.values())
    return ja, len(gezaehlt) - ja


def blueprint_verteilen(daten, fehler):
    """Zugeordnete Kernfakten als Klappfeld „Aus dem Blueprint“ an ihr Altfragen-Thema hängen.

    Rein: daten mit 'ohneAltfrage' (nach m2_einbauen, damit die Marke mitwandert). Raus: nichts, ändert daten:
    Einträge mit 'thema' wandern als {titel, kern, m2} nach themen[].blueprint und fallen aus 'ohneAltfrage'; bleibt
    dort nichts, fällt das Feld weg. Unbekannter Rang ist ein Fehler.
    """
    nach_rang = {t['rang']: t for t in daten['themen']}
    bleibt = []
    for e in daten.get('ohneAltfrage', []):
        if 'thema' not in e:
            bleibt.append(e)
        elif e['thema'] not in nach_rang:
            fehler.append(f'Kernfakten {e["titel"]!r}: kein Thema mit Rang {e["thema"]}')
        else:
            feld = {'titel': e['titel'], 'kern': e['kern']}
            if 'm2' in e:
                feld['m2'] = e['m2']
            nach_rang[e['thema']].setdefault('blueprint', []).append(feld)
    if bleibt:
        daten['ohneAltfrage'] = bleibt
    else:
        daten.pop('ohneAltfrage', None)


# ---------- Vorlesung gegen Altfragen ----------

ABDECKUNG = ('viel', 'teils', 'kaum')
# Längster erlaubter Neu-Stichpunkt in Zeichen; Längeres ist kein Stichpunkt mehr
STICHPUNKT_MAX = 199


def vorlesung_einbauen(fach, daten, quelle, fehler):
    """Abgleich der Vorlesungsfolien gegen die Themen als 'vorlesung' an die Fragendaten hängen, nur fehlerfrei.

    Rein: Fragendaten und die Quelle {"fach", "urteil", "vorlesungen": [{"titel", "themen": [Rang], "abdeckung",
    "neu": [Stichpunkt]}], "nurAltfragen": [{"rang", "titel"}]}, Aufbau in FORMAT.md. Raus: nichts, ändert daten:
    'vorlesung' = {"urteil", "vorlesungen", "nurAltfragen": [Rang]}, nur diese Felder; den Titel der Themen nur in
    Altfragen nimmt die App aus dem Thema. In 'fehler' landen: falsches Fach, falscher Typ, Abdeckung außerhalb von
    ABDECKUNG, Rang ohne Thema oder doppelt, leere oder zu lange Stichpunkte und eine Liste nur in Altfragen, die nicht
    genau die Themen ohne Vorlesung nennt.
    """
    vorher = len(fehler)
    raenge = {t['rang'] for t in daten['themen']}

    # Text mit mindestens einem Zeichen außer Leerraum
    def text(x):
        return isinstance(x, str) and bool(x.strip())

    # Rang als ganze Zahl eines Themas im Fach; bool ist in Python auch int, deshalb eigens ausgeschlossen
    def rang_ok(r):
        return isinstance(r, int) and not isinstance(r, bool) and r in raenge

    if not isinstance(quelle, dict):
        fehler.append('Vorlesung: Datei ist kein Objekt')
        return
    if quelle.get('fach') != fach:
        fehler.append(f'Vorlesung: Fach {quelle.get("fach")!r} statt {fach!r}')
    if not text(quelle.get('urteil')):
        fehler.append('Vorlesung: Urteil fehlt oder ist leer')
    vorlesungen = quelle.get('vorlesungen')
    if not isinstance(vorlesungen, list):
        fehler.append('Vorlesung: vorlesungen ist keine Liste')
        vorlesungen = []
    for i, v in enumerate(vorlesungen, start=1):
        ort = f'Vorlesung {i}'
        if not isinstance(v, dict) or not text(v.get('titel')):
            fehler.append(f'{ort}: kein Objekt mit Titel')
            continue
        ort = f'Vorlesung {v["titel"]!r}'
        if v.get('abdeckung') not in ABDECKUNG:
            fehler.append(f'{ort}: Abdeckung {v.get("abdeckung")!r} nicht in {ABDECKUNG}')
        themen, neu = v.get('themen'), v.get('neu')
        if not isinstance(themen, list):
            fehler.append(f'{ort}: themen ist keine Liste')
        else:
            # [r for r in ...] = alle Ränge, die kein Thema des Fachs sind; set() zählt jeden Rang nur einmal
            falsch = [r for r in themen if not rang_ok(r)]
            if falsch:
                fehler.append(f'{ort}: kein Thema mit Rang {falsch}')
            elif len(set(themen)) != len(themen):
                fehler.append(f'{ort}: Rang doppelt in {themen}')
        if not isinstance(neu, list):
            fehler.append(f'{ort}: neu ist keine Liste')
        else:
            for s in neu:
                if not text(s) or len(s.strip()) > STICHPUNKT_MAX:
                    fehler.append(f'{ort}: Stichpunkt leer oder über {STICHPUNKT_MAX} Zeichen: {s!r}')
    nur = quelle.get('nurAltfragen')
    if not isinstance(nur, list):
        fehler.append('Vorlesung: nurAltfragen ist keine Liste')
        nur = []
    for e in nur:
        if not isinstance(e, dict) or not rang_ok(e.get('rang')):
            fehler.append(f'Vorlesung, nur in Altfragen: {e!r} braucht den Rang eines Themas')
    if len(fehler) > vorher:
        return
    # Nur in Altfragen heißt: in keiner Vorlesung. Die Liste muss genau diese Themen nennen, jedes einmal, sonst
    # stünde ein Thema dort und zugleich bei einer Vorlesung oder fehlte. {.. for ..} = Menge, a - b = in a, nicht in b
    nur_raenge = [e['rang'] for e in nur]
    ohne = raenge - {r for v in vorlesungen for r in v['themen']}
    if sorted(nur_raenge) != sorted(ohne):
        fehler.append(f'Vorlesung: nur in Altfragen {sorted(nur_raenge)}, ohne Vorlesung sind {sorted(ohne)}')
        return
    # Übernommen werden nur die bekannten Felder; Leerraum außen und leere Zeilen im Urteil fallen weg
    daten['vorlesung'] = {
        'urteil': '\n'.join(z.strip() for z in quelle['urteil'].splitlines() if z.strip()),
        'vorlesungen': [{'titel': v['titel'].strip(), 'themen': v['themen'], 'abdeckung': v['abdeckung'],
                         'neu': [s.strip() for s in v['neu']]} for v in vorlesungen],
        'nurAltfragen': nur_raenge}


# ---------- Meditricks je Thema ----------

# Adresse eines Meditricks-Videos: https://www.meditricks.de/<slug>/. Der Slug hat nur Kleinbuchstaben, Ziffern,
# _ und -, dieselbe Regel prüft die App vor jedem Link
MEDITRICKS_ADRESSE = re.compile(r'https://www\.meditricks\.de/([a-z0-9_-]{2,80})/')
MEDITRICKS_STAND = ('nicht begonnen', 'gestartet', 'abgeschlossen', None)


def meditricks_einbauen(fach, daten, quelle, fehler):
    """Meditricks-Videos je Thema als themen[].meditricks an die Fragendaten hängen, nur fehlerfrei.

    Rein: Fragendaten und die Zuordnung aller Fächer {"stand", "faecher": {"<fach>": {"themen": [{"rang", "titel",
    "meditricks": [{"titel", "url", "stand", "dauer_min", "alt", "sicherheit"}]}]}}}. Raus: Zahl der Themen ohne
    Eintrag in der Zuordnung, ändert daten: je Thema mit Video 'meditricks' = [{"titel", "slug", "min", "gesehen",
    "rand", "alt"}], sichere zuerst, sonst in Reihenfolge der Quelle; 'gesehen', 'rand' (= unsicher) und 'alt' nur,
    wenn wahr; dazu 'meditricksStand' = Datum der Zuordnung. In 'fehler' landen: Rang ohne Thema, abweichender
    Thementitel (die Ränge wären verrutscht), Video ohne Titel, Adresse außerhalb von meditricks.de, unbekannter
    Stand oder Sicherheit, Dauer keine ganze Zahl, Rang doppelt, Datum der Zuordnung fehlt.
    """
    vorher = len(fehler)
    eintrag = (quelle.get('faecher') or {}).get(fach) if isinstance(quelle, dict) else None
    if not isinstance(eintrag, dict) or not isinstance(eintrag.get('themen'), list):
        fehler.append(f'Meditricks: keine Themenliste für {fach!r}')
        return 0
    themen = {t['rang']: t for t in daten['themen']}
    neu, gesehen_raenge = {}, set()
    for z in eintrag['themen']:
        rang = z.get('rang') if isinstance(z, dict) else None
        # Nur ganze Zahlen als Rang; bool ist in Python auch int, deshalb eigens ausgeschlossen
        t = themen.get(rang) if isinstance(rang, int) and not isinstance(rang, bool) else None
        if t is None:
            fehler.append(f'Meditricks: kein Thema mit Rang {rang!r}')
            continue
        if rang in gesehen_raenge:
            fehler.append(f'Meditricks: Rang {rang} doppelt')
            continue
        gesehen_raenge.add(rang)
        if z.get('titel') != t['titel']:
            fehler.append(f'Meditricks Thema {rang}: Titel {z.get("titel")!r} statt {t["titel"]!r}')
            continue
        videos = []
        liste = z.get('meditricks') or []
        if not isinstance(liste, list):
            fehler.append(f'Meditricks Thema {rang}: meditricks ist keine Liste')
            continue
        for m in liste:
            ort = f'Meditricks Thema {rang}'
            titel = m.get('titel') if isinstance(m, dict) else None
            if not isinstance(titel, str) or not titel.strip():
                fehler.append(f'{ort}: Video ohne Titel')
                continue
            ort = f'{ort}, {titel!r}'
            url = m.get('url')
            adresse = MEDITRICKS_ADRESSE.fullmatch(url) if isinstance(url, str) else None
            dauer = m.get('dauer_min')
            if not adresse:
                fehler.append(f'{ort}: Adresse {m.get("url")!r} nicht nach {MEDITRICKS_ADRESSE.pattern}')
            if m.get('stand') not in MEDITRICKS_STAND:
                fehler.append(f'{ort}: Stand {m.get("stand")!r} unbekannt')
            if m.get('sicherheit') not in ('sicher', 'unsicher'):
                fehler.append(f'{ort}: Sicherheit {m.get("sicherheit")!r} unbekannt')
            # bool ist in Python auch int, deshalb eigens ausgeschlossen
            if dauer is not None and (not isinstance(dauer, int) or isinstance(dauer, bool) or dauer <= 0):
                fehler.append(f'{ort}: Dauer {dauer!r} ist keine Minutenzahl')
            if not adresse:
                continue
            # Felder nur, wenn sie etwas sagen: {**({...} if b else {})} fügt den Eintrag nur bei wahrem b ein
            videos.append({'titel': titel.strip(), 'slug': adresse.group(1),
                           **({'min': dauer} if dauer else {}),
                           **({'gesehen': True} if m.get('stand') in ('gestartet', 'abgeschlossen') else {}),
                           **({'rand': True} if m.get('sicherheit') == 'unsicher' else {}),
                           **({'alt': True} if m.get('alt') is True else {})})
        # sorted ist stabil: sichere (rand fehlt) vor unsicheren, innerhalb gleicher Art bleibt die Reihenfolge
        if videos:
            neu[rang] = sorted(videos, key=lambda v: v.get('rand', False))
    stand = quelle.get('stand')
    if not (isinstance(stand, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', stand)):
        fehler.append(f'Meditricks: Stand {stand!r} ist kein Datum JJJJ-MM-TT')
    if len(fehler) > vorher:
        return 0
    # Stand der Zuordnung: Ab hier heißt ein Thema ohne Video, dass Meditricks keins hat
    daten['meditricksStand'] = stand
    for rang, videos in neu.items():
        themen[rang]['meditricks'] = videos
    return len(themen) - len(gesehen_raenge)


# ---------- Ablauf ----------

def lesen(pfad):
    # Text unverändert lesen; newline='' lässt die Zeilenenden, wie sie sind
    with open(pfad, encoding='utf-8', newline='') as d:
        return d.read()


def main(argv):
    # Optional --lernskript <pfad>: gegen ein neu gesetztes Lernskript prüfen statt gegen das auf Drive,
    # bevor lernskript_ersetzen.py es hochlädt
    args = argv[1:]
    lernskript = None
    if '--lernskript' in args:
        i = args.index('--lernskript')
        lernskript = args[i + 1] if i + 1 < len(args) else ''
        del args[i:i + 2]
    if len(args) != 1 or args[0] not in FAECHER or lernskript == '':
        print(f'Aufruf: python werkzeug/bauen.py {"|".join(FAECHER)} [--lernskript <pfad>]')
        return 2
    fach = args[0]
    cfg = FAECHER[fach]
    lernskript = lernskript or cfg['lernskript']
    fehler = []
    daten, roh, leer = bauen(fach, fehler)

    # Prüfung gegen das Lernskript (ohne Angabe so, wie es zuletzt auf Drive gespeichert wurde)
    if os.path.exists(lernskript):
        fehler += lernskript_pruefen(daten, lesen(lernskript))
    else:
        fehler.append(f'Lernskript fehlt: {lernskript}')

    # Probeklausuren: jede Frage muss eindeutig einer Frage-ID zugeordnet werden
    for i, pfad in enumerate(cfg['probeklausuren'], start=1):
        name = f'Probeklausur {i}'
        if not os.path.exists(pfad):
            fehler.append(f'{name} fehlt: {pfad}')
            continue
        ids, abw = probe_zuordnen(daten, roh, lesen(pfad), name)
        fehler += abw
        daten['probeklausuren'].append({'name': name, 'minuten': cfg['minuten'], 'fragen': ids})

    # Kernfakten zu Blueprint-Themen ohne Altfrage, nur wenn das Fach eine Datei dafür nennt.
    # Eigener Teil der Daten: Plan, Sammlungen und Lernstand rechnen nur mit den Themen
    if cfg.get('kernfakten'):
        if os.path.exists(cfg['kernfakten']):
            daten['ohneAltfrage'] = kernfakten_lesen(lesen(cfg['kernfakten']), fehler)
        else:
            fehler.append(f'Kernfakten fehlen: {cfg["kernfakten"]}')

    # M2-Gewichtung (Marke, Klappfeld, eigene Fälle), nur wenn das Fach eine Datei dafür nennt. Erst nach dem
    # Abgleich mit Lernskript und Probeklausuren, weil die Fälle in keinem von beiden stehen
    if cfg.get('m2'):
        if os.path.exists(cfg['m2']):
            with open(cfg['m2'], encoding='utf-8-sig') as d:
                m2_einbauen(fach, daten, json.load(d), fehler)
        else:
            fehler.append(f'M2-Datei fehlt: {cfg["m2"]}')

    # Zugeordnete Kernfakten in ihr Thema, erst jetzt, damit die M2-Marke über den Titel schon dran ist
    blueprint_verteilen(daten, fehler)

    # Stoff des M2 oder nicht, je AMBOSS-Kapitel; ohne die Datei (anderer Rechner) baut es ohne Kennzeichnung
    m2_kapitel = None
    if os.path.exists(M2_KAPITEL):
        with open(M2_KAPITEL, encoding='utf-8-sig') as d:
            m2_kapitel = m2_kapitel_einbauen(daten, json.load(d), fehler)
    else:
        print(f'Hinweis: Einstufung der M2-Kapitel fehlt ({M2_KAPITEL}), baue ohne Kennzeichnung')

    # Vorlesung gegen Altfragen, nur wenn das Fach eine Datei dafür nennt; eigener Teil der Daten ohne Einfluss auf
    # Plan und Lernstand. utf-8-sig liest Dateien mit und ohne Byte-Order-Mark
    if cfg.get('vorlesung'):
        if os.path.exists(cfg['vorlesung']):
            with open(cfg['vorlesung'], encoding='utf-8-sig') as d:
                vorlesung_einbauen(fach, daten, json.load(d), fehler)
        else:
            fehler.append(f'Vorlesungsdatei fehlt: {cfg["vorlesung"]}')

    # Meditricks-Videos je Thema aus der gemeinsamen Zuordnung; ohne die Datei (anderer Rechner) baut es ohne Links
    ohne_meditricks = None
    if os.path.exists(MEDITRICKS):
        with open(MEDITRICKS, encoding='utf-8-sig') as d:
            ohne_meditricks = meditricks_einbauen(fach, daten, json.load(d), fehler)
    else:
        print(f'Hinweis: Meditricks-Zuordnung fehlt ({MEDITRICKS}), baue ohne Links')

    if fehler:
        print(f'{len(fehler)} Abweichungen, nichts geschrieben:')
        for f in fehler:
            print('  ' + f)
        return 1

    os.makedirs(BUILD, exist_ok=True)
    ziel = f'{BUILD}/fragen-{fach}.json'
    with open(ziel, 'w', encoding='utf-8', newline='\n') as aus:
        json.dump(daten, aus, ensure_ascii=False, indent=1)
        aus.write('\n')

    # Zahlen zur Kontrolle
    alle = [q for t in daten['themen'] for q in t['fragen']]
    bruch = sum(1 for q in alle if q['typ'] == 'fragment')
    typen = {k: sum(1 for q in alle if q['typ'] == k) for k in ('positiv', 'negativ', 'offen', 'fragment')}
    print(f'{cfg["name"]}: {len(daten["themen"])} Themen, {len(alle)} Fragen, {len(alle) - bruch} beantwortbar, '
          f'{bruch} Bruchstücke, {leer} leere Bruchstücke weggelassen')
    print('Typen: ' + ', '.join(f'{k} {v}' for k, v in typen.items()))
    print('Probeklausuren: ' + ', '.join(f'{p["name"]} {len(p["fragen"])} Fragen' for p in daten['probeklausuren']))
    eigen = sum(1 for q in alle if 'eigen' in q)
    blaupause = sum(len(t.get('blueprint', [])) for t in daten['themen'])
    if eigen or daten.get('ohneAltfrage') or blaupause:
        print(f'Eigene Fragen aus Bruchstücken: {eigen} · Kernfakten ohne Altfrage: {len(daten.get("ohneAltfrage", []))}'
              f' · im Thema aus dem Blueprint: {blaupause}')
    if cfg.get('m2'):
        m2 = [t for t in daten['themen'] if 'm2' in t]
        print(f'M2: {len(m2)} Themen mit Marke, {sum(1 for t in m2 if "m2kern" in t)} mit Klappfeld, '
              f'{sum(1 for q in alle if q.get("m2fall"))} eigene Fälle, '
              f'{sum(1 for t in daten.get("ohneAltfrage", []) if "m2" in t)} ohne Altfrage mit Marke')
    if m2_kapitel and any(m2_kapitel):
        print(f'AMBOSS-Kapitel: {m2_kapitel[0]} im M2, {m2_kapitel[1]} nicht')
    if 'vorlesung' in daten:
        vl = daten['vorlesung']['vorlesungen']
        # Zahl je Abdeckung in der Reihenfolge viel, teils, kaum
        je = ', '.join(f'{sum(1 for v in vl if v["abdeckung"] == a)} {a}' for a in ABDECKUNG)
        nur = ', '.join(str(r) for r in daten['vorlesung']['nurAltfragen']) or 'keins'
        print(f'Vorlesung: {len(vl)} Vorlesungen ({je}), Themen nur in Altfragen: {nur}')
    if ohne_meditricks is not None:
        mt = [t['meditricks'] for t in daten['themen'] if 'meditricks' in t]
        # all(...) = jedes Video des Themas ist nur am Rand
        rand = sum(1 for v in mt if all(x.get('rand') for x in v))
        print(f'Meditricks: {len(mt) - rand} Themen mit sicherem Video, {rand} nur am Rand, '
              f'{len(daten["themen"]) - len(mt)} ohne, {sum(len(v) for v in mt)} Links'
              + (f', {ohne_meditricks} Themen fehlen in der Zuordnung' if ohne_meditricks else ''))
    print(f'geschrieben: {ziel}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
