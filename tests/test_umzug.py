"""Prüft werkzeug/umzug.py und die Zugangswahl in veroeffentlichen.py gegen eine Drive-Attrappe, ohne Netz.

Die Attrappe ersetzt urllib.request.urlopen und spielt Drive mit drive.file nach: Jede Datei gehört dem Projekt, dessen
Schlüssel sie angelegt hat ("alt" = JARVIS, "neu" = Projekt Altfragen), und nur dieses sieht sie. Echte Schlüssel
werden nie gelesen, das Modul aufgaben ist durch einen Platzhalter ersetzt.
Aufruf: python -m unittest discover -s tests -v
"""
import contextlib
import copy
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import types
import unittest
import urllib.error
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HIER), 'werkzeug'))


# Platzhalter für den Skill aufgaben: Ein Test, der doch den echten JARVIS-Schlüssel bräuchte, schlägt fehl
def _kein_schluessel():
    raise AssertionError('Test wollte einen echten Schlüssel')


_aufgaben = types.ModuleType('aufgaben')
_aufgaben.AufgabenFehler = type('AufgabenFehler', (Exception,), {})
_aufgaben.zugriffsschluessel = _kein_schluessel
sys.modules['aufgaben'] = _aufgaben

import kern
import umzug
import veroeffentlichen as v

ORDNER_MIME = 'application/vnd.google-apps.folder'
BEGINN = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc)


class Antwort:
    """Antwort wie von urlopen: read(), headers.get(), als Kontextmanager nutzbar."""

    def __init__(self, inhalt: bytes, art: str):
        self._inhalt = inhalt
        self.headers = {'Content-Type': art}

    def read(self):
        return self._inhalt

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class Attrappe:
    """Drive mit drive.file für zwei Projekte. Rein: Anfragen wie von veroeffentlichen.anfrage. Raus: Antworten wie
    Drive v3. abbruch_nach = Zahl der Uploads, nach der der nächste mit einem Netzfehler abbricht;
    verschwinden = Dateinamen, die gleich nach dem Anlegen wieder weg sind; nach_lesen = {ID: Funktion}, die einmal
    nach dem ersten Lesen des Inhalts läuft (ein Gerät schreibt dazwischen)."""

    def __init__(self):
        self.dateien = {}
        self.zaehler = 0
        self.uhr = 0
        self.uploads = 0
        self.schreibend = 0
        self.abbruch_nach = None
        self.verschwinden = set()
        self.nach_lesen = {}

    # Zeitstempel je Vorgang eine Sekunde später, ISO mit Z wie Drive
    def jetzt(self):
        self.uhr += 1
        return (BEGINN + timedelta(seconds=self.uhr)).isoformat(timespec='milliseconds').replace('+00:00', 'Z')

    def ablegen(self, projekt, name, inhalt, eigenschaften, eltern, mime='application/json'):
        """Datei direkt anlegen (Ausgangslage im Test). Raus: ID."""
        # Fortlaufende ID, auch nach gelöschten Dateien nie doppelt vergeben
        self.zaehler += 1
        did = f'{projekt}-{self.zaehler}'
        zeit = self.jetzt()
        self.dateien[did] = {'id': did, 'name': name, 'mimeType': mime, 'parents': eltern,
                             'appProperties': eigenschaften, 'projekt': projekt, 'inhalt': inhalt,
                             'createdTime': zeit, 'modifiedTime': zeit, 'trashed': False}
        return did

    def meta(self, d):
        aus = {k: d[k] for k in ('id', 'name', 'mimeType', 'parents', 'appProperties', 'createdTime', 'modifiedTime')}
        if d['mimeType'] != ORDNER_MIME:
            aus['md5Checksum'] = hashlib.md5(d['inhalt']).hexdigest()
        return aus

    def sichtbar(self, did, projekt):
        d = self.dateien.get(did)
        return d if d and d['projekt'] == projekt else None

    def je_rolle(self, projekt, rolle, fach=''):
        return [d for d in self.dateien.values() if d['projekt'] == projekt and not d['trashed']
                and d['appProperties'].get('altfragenApp') == rolle and d['appProperties'].get('fach', '') == fach]

    def nach_name(self, projekt, name):
        treffer = [d for d in self.dateien.values() if d['projekt'] == projekt and d['name'] == name]
        assert len(treffer) == 1, (projekt, name, treffer)
        return treffer[0]

    @staticmethod
    def fehler(url, code):
        return urllib.error.HTTPError(url, code, 'Fehler', {}, io.BytesIO(b'{"error": {"message": "nicht gefunden"}}'))

    @staticmethod
    def zerlegen(anfrage):
        """multipart/related: Metadaten (JSON), dann Inhalt, getrennt durch die Grenze. Raus: (meta, inhalt)."""
        grenze = anfrage.get_header('Content-type').split('boundary=')[1]
        koerper = anfrage.data
        kopf_ende = koerper.index(b'\r\n\r\n') + 4
        meta_ende = koerper.index(f'\r\n--{grenze}\r\n'.encode())
        start = koerper.index(b'\r\n\r\n', meta_ende) + 4
        return json.loads(koerper[kopf_ende:meta_ende]), koerper[start:koerper.rindex(f'\r\n--{grenze}--'.encode())]

    def urlopen(self, anfrage, timeout=None):
        """Eine Anfrage beantworten. Das Projekt kommt aus dem Bearer-Schlüssel."""
        projekt = anfrage.get_header('Authorization').removeprefix('Bearer ')
        methode, url = anfrage.get_method(), anfrage.full_url
        teile = urllib.parse.urlparse(url)
        par = {k: w[0] for k, w in urllib.parse.parse_qs(teile.query).items()}
        pfad = teile.path
        if methode != 'GET':
            self.schreibend += 1
        # Suche nach appProperties: jede Bedingung key/value muss passen, Papierkorb ausgenommen
        if methode == 'GET' and pfad == '/drive/v3/files':
            bed = re.findall(r"key='([^']*)' and value='([^']*)'", par['q'])
            treffer = [self.meta(d) for d in self.dateien.values() if d['projekt'] == projekt and not d['trashed']
                       and all(d['appProperties'].get(k) == w for k, w in bed)]
            return Antwort(json.dumps({'files': treffer}).encode(), 'application/json; charset=UTF-8')
        m = re.fullmatch(r'/drive/v3/files/([^/]+)', pfad)
        if m and methode == 'GET':
            d = self.sichtbar(m.group(1), projekt)
            if not d:
                raise self.fehler(url, 404)
            if par.get('alt') == 'media':
                antwort = Antwort(d['inhalt'], d['mimeType'])
                if d['id'] in self.nach_lesen:
                    self.nach_lesen.pop(d['id'])(d)
                return antwort
            return Antwort(json.dumps(self.meta(d)).encode(), 'application/json')
        if m and methode == 'PATCH':
            d = self.sichtbar(m.group(1), projekt)
            if not d:
                raise self.fehler(url, 404)
            d.update({k: w for k, w in json.loads(anfrage.data).items() if k == 'name'})
            return Antwort(json.dumps(self.meta(d)).encode(), 'application/json')
        # Ordner anlegen: nur Metadaten
        if methode == 'POST' and pfad == '/drive/v3/files':
            meta = json.loads(anfrage.data)
            did = self.ablegen(projekt, meta['name'], b'', meta.get('appProperties') or {}, meta['parents'],
                               meta['mimeType'])
            return Antwort(json.dumps({'id': did}).encode(), 'application/json')
        # Datei mit Inhalt anlegen (multipart): Metadaten, dann Inhalt, getrennt durch die Grenze
        if methode == 'POST' and pfad == '/upload/drive/v3/files':
            if self.abbruch_nach is not None and self.uploads >= self.abbruch_nach:
                raise urllib.error.URLError('Verbindung abgebrochen')
            self.uploads += 1
            meta, inhalt = self.zerlegen(anfrage)
            did = self.ablegen(projekt, meta['name'], inhalt, meta['appProperties'], meta['parents'], meta['mimeType'])
            antwort = self.meta(self.dateien[did])
            if meta['name'] in self.verschwinden:
                del self.dateien[did]
            return Antwort(json.dumps(antwort).encode(), 'application/json')
        # Inhalt ersetzen, ID bleibt; multipart setzt dazu appProperties (Schlüssel mit None werden entfernt)
        m = re.fullmatch(r'/upload/drive/v3/files/([^/]+)', pfad)
        if m and methode == 'PATCH':
            d = self.sichtbar(m.group(1), projekt)
            if not d:
                raise self.fehler(url, 404)
            if par['uploadType'] == 'multipart':
                meta, d['inhalt'] = self.zerlegen(anfrage)
                for k, w in (meta.get('appProperties') or {}).items():
                    if w is None:
                        d['appProperties'].pop(k, None)
                    else:
                        d['appProperties'][k] = w
            else:
                d['inhalt'] = anfrage.data
            d['modifiedTime'] = self.jetzt()
            return Antwort(json.dumps(self.meta(d)).encode(), 'application/json')
        raise AssertionError(f'unerwartete Anfrage {methode} {url}')


def versuch(vid, zeit, wahl):
    return {'id': vid, 'zeit': zeit, 'wahl': wahl, 'unsicher': False, 'falsch': False, 'geaendert': zeit,
            'geloescht': None}


def fortschritt(fach, versuche, sterne=None, proben=None):
    f = kern.leerer_fortschritt(fach)
    for qid, v_ in versuche:
        f['versuche'].setdefault(qid, []).append(v_)
    f['sterne'] = sterne or {}
    f['proben'] = proben or {}
    return f


def roh(daten):
    # Kompakt wie die App schreibt
    return json.dumps(daten, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


ALT = v.Zugang('JARVIS', lambda: 'alt')
NEU = v.Zugang('Altfragen', lambda: 'neu')
FAECHER = ('mibi', 'innere')


class Grundlage(unittest.TestCase):
    """Attrappe mit altem Projekt wie heute, Sicherung und plan.json in einem Temp-Ordner."""

    def setUp(self):
        self.drive = Attrappe()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.sicherung = self.tmp / '.backup'
        self.plan = self.tmp / 'plan.json'
        patch = mock.patch('urllib.request.urlopen', self.drive.urlopen)
        patch.start()
        self.addCleanup(patch.stop)
        self.ausgangslage()

    def ausgangslage(self):
        """Altes Projekt wie heute: Ordner, je Fach Fragen und Fortschritt, hunt.json, Konfiguration, kein Plan."""
        d = self.drive
        ordner = d.ablegen('alt', 'Altfragen-App', b'', {'altfragenApp': 'ordner'}, [v.ORGANISATION], ORDNER_MIME)
        ids = {}
        for fach in FAECHER:
            # Fragen bewusst mit Einrückung und Umlaut: Die Bytes müssen unverändert ankommen
            fragen = json.dumps({'fach': fach, 'themen': [{'rang': 1, 'titel': 'Ä', 'fragen': []}]},
                                ensure_ascii=False, indent=2).encode('utf-8')
            ids[('fragen', fach)] = d.ablegen('alt', f'fragen-{fach}.json', fragen,
                                              {'altfragenApp': 'fragen', 'fach': fach}, [ordner])
            f = fortschritt(fach, [(f'{fach}.1', versuch(f'{fach}-v1', '2026-12-01T10:00:00.000Z', ['A'])),
                                   (f'{fach}.2', versuch(f'{fach}-v2', '2026-12-02T10:00:00.000Z', ['B']))],
                            sterne={f'{fach}.2': {'wert': True, 'zeit': '2026-12-02T10:00:01.000Z'}},
                            proben={'p1': {'id': 'p1', 'name': 'Probeklausur 1', 'fragen': [f'{fach}.1'], 'rest': 600,
                                           'geaendert': '2026-12-03T10:00:00.000Z'}})
            ids[('fortschritt', fach)] = d.ablegen('alt', f'fortschritt-{fach}.json', roh(f),
                                                   {'altfragenApp': 'fortschritt', 'fach': fach}, [ordner])
        hunt = {'format': 1, 'wuensche': {'w1': {'text': 'Sepsis', 'zeit': '2026-12-04T10:00:00.000Z'}}}
        ids[('hunt', '')] = d.ablegen('alt', 'hunt.json', roh(hunt), {'altfragenApp': 'hunt'}, [ordner])
        konfig = v.konfig_inhalt({f: ids[('fragen', f)] for f in FAECHER},
                                 {f: ids[('fortschritt', f)] for f in FAECHER}, ids[('hunt', '')], None)
        d.ablegen('alt', 'altfragen-app.json', konfig, {'altfragenApp': 'config'}, [ordner])
        self.alt_vorher = copy.deepcopy({k: w for k, w in d.dateien.items() if k != ordner})

    def lauf(self, ausfuehren=True, neu=NEU):
        """umzug.umziehen mit Attrappe; Ausgabe wird geschluckt und für Prüfungen gemerkt. Raus: Exit-Code."""
        self.ausgabe = io.StringIO()
        with contextlib.redirect_stdout(self.ausgabe):
            return umzug.umziehen(ALT, neu, self.sicherung, self.plan, ausfuehren)

    def neue(self):
        return {k: w for k, w in self.drive.dateien.items() if w['projekt'] == 'neu'}


class Umzug(Grundlage):
    """umzug.py: kompletter Lauf, Trockenlauf, Abbruch, Nachziehen, Prüfung."""

    def test_kompletter_lauf(self):
        self.assertEqual(self.lauf(), 0, self.ausgabe.getvalue())
        d = self.drive
        # Alter Ordner umbenannt, alte Dateien unberührt
        self.assertEqual(d.je_rolle('alt', 'ordner')[0]['name'], 'Altfragen-App alt')
        for did, alt in self.alt_vorher.items():
            self.assertEqual(d.dateien[did]['inhalt'], alt['inhalt'])
            self.assertFalse(d.dateien[did]['trashed'])
        # Neuer Ordner gleichen Namens unter Organisation, darin jede Datei byte-gleich mit Rolle und Fach
        ordner = d.je_rolle('neu', 'ordner')
        self.assertEqual(len(ordner), 1)
        self.assertEqual((ordner[0]['name'], ordner[0]['parents']), ('Altfragen-App', [v.ORGANISATION]))
        for fach in FAECHER:
            for rolle in ('fragen', 'fortschritt'):
                [alt] = d.je_rolle('alt', rolle, fach)
                [neu] = d.je_rolle('neu', rolle, fach)
                self.assertEqual(neu['inhalt'], alt['inhalt'])
                self.assertEqual((neu['name'], neu['parents']), (alt['name'], [ordner[0]['id']]))
        self.assertEqual(d.je_rolle('neu', 'hunt')[0]['inhalt'], d.je_rolle('alt', 'hunt')[0]['inhalt'])
        # Konfiguration nennt die neuen IDs
        konfig = json.loads(d.je_rolle('neu', 'config')[0]['inhalt'])
        self.assertEqual([e['id'] for e in konfig['faecher']], list(FAECHER))
        for e in konfig['faecher']:
            self.assertEqual(e['fragen'], d.je_rolle('neu', 'fragen', e['id'])[0]['id'])
            self.assertEqual(e['fortschritt'], d.je_rolle('neu', 'fortschritt', e['id'])[0]['id'])
        self.assertEqual(konfig['hunt'], d.je_rolle('neu', 'hunt')[0]['id'])
        # Sicherung: jede alte Datei mit unveränderten Bytes, dazu das Verzeichnis
        [ablage] = list(self.sicherung.iterdir())
        self.assertTrue(ablage.name.startswith('Altfragen-App vor Umzug '))
        for alt in self.alt_vorher.values():
            self.assertEqual((ablage / alt['name']).read_bytes(), alt['inhalt'])
        self.assertTrue((ablage / 'umzug.json').exists())
        # Zweiter Lauf: nichts Neues, nichts doppelt
        anzahl = len(self.neue())
        self.assertEqual(self.lauf(), 0, self.ausgabe.getvalue())
        self.assertEqual(len(self.neue()), anzahl)

    def test_plan_aus_app_quellen(self):
        plan = json.dumps({'format': 1, 'wochen': []}).encode()
        self.plan.write_bytes(plan)
        self.assertEqual(self.lauf(), 0, self.ausgabe.getvalue())
        [neu] = self.drive.je_rolle('neu', 'plan')
        self.assertEqual(neu['inhalt'], plan)
        self.assertEqual(json.loads(self.drive.je_rolle('neu', 'config')[0]['inhalt'])['plan'], neu['id'])

    def test_trockenlauf_schreibt_nichts(self):
        vorher = copy.deepcopy(self.drive.dateien)
        # Ohne neuen Zugang (vor der Anmeldung) und mit
        self.assertEqual(self.lauf(ausfuehren=False, neu=None), 0)
        self.assertIn('anlegen', self.ausgabe.getvalue())
        self.assertEqual(self.lauf(ausfuehren=False), 0)
        self.assertEqual(self.drive.dateien, vorher)
        self.assertEqual(self.drive.schreibend, 0)
        self.assertFalse(self.sicherung.exists())

    def test_ausfuehren_ohne_neuen_zugang(self):
        with self.assertRaises(v.Fehler):
            self.lauf(neu=None)
        self.assertEqual(self.drive.schreibend, 0)

    def test_abbruch_nach_drei_dateien_und_fortsetzen(self):
        self.drive.abbruch_nach = 3
        with self.assertRaises(urllib.error.URLError):
            self.lauf()
        self.assertEqual(len([d for d in self.neue().values() if d['mimeType'] != ORDNER_MIME]), 3)
        self.drive.abbruch_nach = None
        self.assertEqual(self.lauf(), 0, self.ausgabe.getvalue())
        # Je Rolle und Fach genau eine Datei, alle byte-gleich
        for rolle, fach in [('ordner', ''), ('config', ''), ('hunt', '')] + [(r, f) for r in ('fragen', 'fortschritt')
                                                                             for f in FAECHER]:
            self.assertEqual(len(self.drive.je_rolle('neu', rolle, fach)), 1, (rolle, fach))
        for fach in FAECHER:
            self.assertEqual(self.drive.je_rolle('neu', 'fortschritt', fach)[0]['inhalt'],
                             self.drive.je_rolle('alt', 'fortschritt', fach)[0]['inhalt'])
        # Jeder Lauf hat seine eigene Sicherung
        self.assertEqual(len(list(self.sicherung.iterdir())), 2)

    def test_nachziehen_mischt(self):
        self.assertEqual(self.lauf(), 0)
        d = self.drive
        # Danach antwortet die alte Fassung noch einmal, die neue ebenfalls, dazu ein Lernwunsch über die alte
        [alt_f] = d.je_rolle('alt', 'fortschritt', 'mibi')
        [neu_f] = d.je_rolle('neu', 'fortschritt', 'mibi')
        a = json.loads(alt_f['inhalt'])
        a['versuche'].setdefault('mibi.3', []).append(versuch('alt-v3', '2026-12-20T09:00:00.000Z', ['C']))
        alt_f['inhalt'] = roh(a)
        n = json.loads(neu_f['inhalt'])
        n['versuche'].setdefault('mibi.4', []).append(versuch('neu-v4', '2026-12-20T10:00:00.000Z', ['D']))
        n['sterne']['mibi.4'] = {'wert': True, 'zeit': '2026-12-20T10:00:01.000Z'}
        neu_f['inhalt'] = roh(n)
        [alt_h] = d.je_rolle('alt', 'hunt')
        h = json.loads(alt_h['inhalt'])
        h['wuensche']['w2'] = {'text': 'Endokarditis', 'zeit': '2026-12-20T09:30:00.000Z'}
        alt_h['inhalt'] = roh(h)
        # Trockenlauf meldet die Lücke, schreibt aber nicht
        self.assertEqual(self.lauf(ausfuehren=False), 1)
        self.assertIn('nachziehen', self.ausgabe.getvalue())
        self.assertEqual(json.loads(neu_f['inhalt']), n)

        self.assertEqual(self.lauf(), 0, self.ausgabe.getvalue())
        self.assertIn('nachgezogen, +1 Versuche', self.ausgabe.getvalue())
        gemischt = json.loads(neu_f['inhalt'])
        ids = {x['id'] for vs in gemischt['versuche'].values() for x in vs}
        self.assertEqual(ids, {'mibi-v1', 'mibi-v2', 'alt-v3', 'neu-v4'})
        self.assertTrue(gemischt['sterne']['mibi.2']['wert'])
        self.assertTrue(gemischt['sterne']['mibi.4']['wert'])
        self.assertIn('p1', gemischt['proben'])
        self.assertEqual(set(json.loads(d.je_rolle('neu', 'hunt')[0]['inhalt'])['wuensche']), {'w1', 'w2'})
        # Der alte Stand bleibt unberührt, das andere Fach ebenso
        self.assertEqual(json.loads(alt_f['inhalt']), a)
        self.assertEqual(d.je_rolle('neu', 'fortschritt', 'innere')[0]['inhalt'],
                         d.je_rolle('alt', 'fortschritt', 'innere')[0]['inhalt'])

    def test_nur_neuer_stand_wird_nicht_angefasst(self):
        self.assertEqual(self.lauf(), 0)
        # Die neue App beginnt eine Probeklausur und löscht einen Versuch; die alte Fassung schweigt
        [neu_f] = self.drive.je_rolle('neu', 'fortschritt', 'mibi')
        n = json.loads(neu_f['inhalt'])
        n['proben']['p2'] = {'id': 'p2', 'name': 'Probeklausur 2', 'fragen': ['mibi.2'], 'rest': 900,
                             'geaendert': '2026-12-20T10:00:00.000Z'}
        n['versuche']['mibi.1'][0]['geloescht'] = '2026-12-20T10:05:00.000Z'
        n['versuche']['mibi.1'][0]['geaendert'] = '2026-12-20T10:05:00.000Z'
        neu_f['inhalt'] = roh(n)
        vorher = neu_f['inhalt']
        self.assertEqual(self.lauf(), 0, self.ausgabe.getvalue())
        self.assertEqual(neu_f['inhalt'], vorher)
        zeile = next(z for z in self.ausgabe.getvalue().splitlines() if 'fortschritt-mibi.json' in z)
        self.assertIn('nichts nachzuziehen', zeile)

    def test_nachziehen_ueberschreibt_neue_fragen_nicht(self):
        self.assertEqual(self.lauf(), 0)
        # Nach dem Umzug veröffentlicht veroeffentlichen.py im neuen Projekt eine neue Fassung der Fragen
        [neu_fr] = self.drive.je_rolle('neu', 'fragen', 'mibi')
        neu_fr['inhalt'] = b'{"fach": "mibi", "themen": []}'
        neu_fr['modifiedTime'] = self.drive.jetzt()
        self.assertEqual(self.lauf(), 0, self.ausgabe.getvalue())
        self.assertEqual(neu_fr['inhalt'], b'{"fach": "mibi", "themen": []}')
        self.assertIn('neuer veröffentlicht', self.ausgabe.getvalue())

    def test_quelle_neuer_wird_uebernommen(self):
        self.assertEqual(self.lauf(), 0)
        # Nach dem Umzug veröffentlicht ein anderer Checkout noch über JARVIS; die neue Datei ist unverändert
        [alt_fr] = self.drive.je_rolle('alt', 'fragen', 'innere')
        alt_fr['inhalt'] = b'{"fach": "innere", "themen": [], "neu": true}'
        self.assertEqual(self.lauf(ausfuehren=False), 1)
        self.assertEqual(self.lauf(), 0, self.ausgabe.getvalue())
        [neu_fr] = self.drive.je_rolle('neu', 'fragen', 'innere')
        self.assertEqual(neu_fr['inhalt'], alt_fr['inhalt'])
        self.assertEqual(neu_fr['appProperties'],
                         {'altfragenApp': 'fragen', 'fach': 'innere',
                          'umzugMd5': hashlib.md5(alt_fr['inhalt']).hexdigest()})
        self.assertEqual(self.lauf(), 0, self.ausgabe.getvalue())

    def test_nachziehen_liest_vor_dem_schreiben_frisch(self):
        self.assertEqual(self.lauf(), 0)
        [alt_f] = self.drive.je_rolle('alt', 'fortschritt', 'mibi')
        a = json.loads(alt_f['inhalt'])
        a['versuche'].setdefault('mibi.3', []).append(versuch('alt-v3', '2026-12-20T09:00:00.000Z', ['C']))
        alt_f['inhalt'] = roh(a)
        [neu_f] = self.drive.je_rolle('neu', 'fortschritt', 'mibi')

        # Ein Gerät mit der neuen Fassung lädt hoch, während der Umzug noch die übrigen Dateien bearbeitet
        def geraet(d):
            n = json.loads(d['inhalt'])
            n['versuche'].setdefault('mibi.5', []).append(versuch('geraet-v5', '2026-12-20T11:00:00.000Z', ['E']))
            d['inhalt'] = roh(n)
        self.drive.nach_lesen[neu_f['id']] = geraet
        self.assertEqual(self.lauf(), 0, self.ausgabe.getvalue())
        ids = {x['id'] for vs in json.loads(neu_f['inhalt'])['versuche'].values() for x in vs}
        self.assertTrue({'alt-v3', 'geraet-v5'} <= ids, ids)

    def test_pruefung_schlaegt_bei_fehlender_datei_an(self):
        self.drive.verschwinden = {'fortschritt-innere.json'}
        self.assertEqual(self.lauf(), 1)
        ausgabe = self.ausgabe.getvalue()
        zeile = next(z for z in ausgabe.splitlines() if 'fortschritt-innere.json' in z)
        self.assertTrue(zeile.startswith('!'), ausgabe)
        self.assertIn('nicht lesbar', zeile)

    def test_gleicher_client_wird_erkannt(self):
        # altfragen_client.json versehentlich der JARVIS-Client: Der neue Zugang sähe die alten Dateien
        with self.assertRaises(v.Fehler):
            self.lauf(neu=v.Zugang('Altfragen', lambda: 'alt'))
        self.assertEqual(self.drive.schreibend, 0)


class Uebergang(Grundlage):
    """veroeffentlichen.py mit dem Projekt Altfragen, vor und nach dem Umzug."""

    def setUp(self):
        super().setUp()
        client = self.tmp / 'altfragen_client.json'
        client.write_text('{"installed": {}}', encoding='utf-8')
        for name, wert in (('ALTFRAGEN_CLIENT', client), ('ALTFRAGEN', NEU), ('JARVIS', ALT)):
            p = mock.patch.object(v, name, wert)
            p.start()
            self.addCleanup(p.stop)

    def test_vor_dem_umzug_legt_veroeffentlichen_nichts_an(self):
        with self.assertRaisesRegex(v.Fehler, 'umzug.py'):
            v.app_ordner()
        self.assertEqual(self.drive.schreibend, 0)

    def test_schutz_sieht_antworten_im_alten_projekt(self):
        self.assertEqual(self.lauf(), 0)
        self.assertEqual(v.lernstand_zu('mibi', ['mibi.9']), [])
        # Ein Gerät mit der alten Fassung beantwortet mibi.9 nach dem Umzug
        [alt_f] = self.drive.je_rolle('alt', 'fortschritt', 'mibi')
        a = json.loads(alt_f['inhalt'])
        a['versuche']['mibi.9'] = [versuch('alt-v9', '2026-12-20T09:00:00.000Z', ['A'])]
        alt_f['inhalt'] = roh(a)
        self.assertEqual(v.lernstand_zu('mibi', ['mibi.9', 'mibi.8']), ['mibi.9'])
        self.assertEqual(v.app_ordner(), self.drive.je_rolle('neu', 'ordner')[0]['id'])


class Zugangswahl(unittest.TestCase):
    def test_altfragen_nur_mit_client_datei(self):
        with tempfile.TemporaryDirectory() as tmp:
            client = Path(tmp) / 'altfragen_client.json'
            with mock.patch.object(v, 'ALTFRAGEN_CLIENT', client):
                self.assertIs(v.aktiver_zugang(), v.JARVIS)
                client.write_text('{"installed": {}}', encoding='utf-8')
                self.assertIs(v.aktiver_zugang(), v.ALTFRAGEN)

    def test_web_client_wird_abgelehnt(self):
        with tempfile.TemporaryDirectory() as tmp:
            client = Path(tmp) / 'altfragen_client.json'
            client.write_text('{"web": {"client_id": "x"}}', encoding='utf-8')
            with mock.patch.object(v, 'ALTFRAGEN_CLIENT', client):
                with self.assertRaises(v.Fehler):
                    v.altfragen_client()

    def test_ohne_anmeldung_klare_meldung(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(v, 'ALTFRAGEN_TOKEN', Path(tmp) / 'altfragen_token.json'):
                with self.assertRaisesRegex(v.Fehler, 'anmelden'):
                    v.altfragen_schluessel()


if __name__ == '__main__':
    unittest.main()
