"""Prüft die Kontrollen von werkzeug/bauen.py (Lernskript-Abgleich, Zuordnung der Probeklausuren) synthetisch.

Rein: tests/vektoren/fragen.json und lernskript.md, dazu eine kleine erfundene Probeklausur.
Raus: unittest-Ergebnis. Der Bau selbst braucht den Quellordner und wird hier nicht ausgeführt.
Aufruf: python -m unittest discover -s tests -v
"""
import json
import os
import sys
import unittest

HIER = os.path.dirname(os.path.abspath(__file__))
V = os.path.join(HIER, 'vektoren')
sys.path.insert(0, os.path.join(os.path.dirname(HIER), 'werkzeug'))
import bauen

with open(os.path.join(V, 'fragen.json'), encoding='utf-8') as _d:
    DATEN = json.load(_d)
with open(os.path.join(V, 'lernskript.md'), encoding='utf-8', newline='') as _d:
    MD = _d.read()
# Quellstämme: in den Vektoren gibt es keine Kombinationsfragen, Stamm = Quelltext
ROH = {q['id']: {'stem': q['stamm']} for t in DATEN['themen'] for q in t['fragen']}

PROBE = '\n'.join([
    '**Probeklausur 1** · 2 Fragen', '', '---', '',
    '**Frage 1**', '', 'Was ist kein Obst?', '', '- [ ] Pflaume', '- [ ] Gurke', '- [ ] Kiwi', '', '---', '',
    '**Frage 2**', '', r'Was ist rund?', '', r'- [ ] Birne 3\. Klasse \= gut  ', '- [ ] Apfel  ', '- [ ] Banane',
    '', '---', '', '## Lösungen', '', '---', '',
    '**1 · Gurke** · Thema 1: Obst', '', '✗ **Gurke** — Gemüse', '', '---', '',
    '**2 · Apfel** · Thema 1: Obst', '', '✓ **Apfel**', '',
])


class Lernskript(unittest.TestCase):

    def test_vektor_passt(self):
        self.assertEqual(bauen.lernskript_pruefen(DATEN, MD), [])

    def test_abweichungen_werden_gefunden(self):
        faelle = {
            'Optionen vertauscht': MD.replace('- [ ] Kiwi\n- [ ] Gurke', '- [ ] Gurke\n- [ ] Kiwi', 1),
            'Lösung falsch': MD.replace('**Lösung:** Gurke', '**Lösung:** Kiwi', 1),
            'Frage fehlt': MD.replace('**Frage 2** · 2× gefragt', 'Frage zwei', 1),
            'Frage ohne Gegenstück': MD + '\n**Frage 7**\n\nNeu?\n',
            'Stamm anders': MD.replace('Was ist rund?', 'Was ist eckig?', 1),
            'Option zu viel': MD.replace('- [ ] Pflaume', '- [ ] Pflaume\n- [ ] Melone', 1),
        }
        for name, md in faelle.items():
            with self.subTest(name):
                self.assertTrue(bauen.lernskript_pruefen(DATEN, md))

    def test_angehaengter_absatz_bleibt_merkmal(self):
        # Google Docs zieht einen Absatz direkt nach dem Kästchen in dieselbe Zeile; das Kästchen bleibt ein Merkmal
        md = MD.replace('- [ ] *unsicher*\n\n---\n\n## 2', '- [ ] *unsicher* **Hinweis:** etwas\n\n---\n\n## 2', 1)
        self.assertNotEqual(md, MD)
        self.assertEqual(bauen.lernskript_pruefen(DATEN, md), [])


class Probeklausur(unittest.TestCase):

    def test_zuordnung_ueber_stamm_und_optionen(self):
        self.assertEqual(bauen.probe_zuordnen(DATEN, ROH, PROBE, 'P'), (['1.Q02', '1.Q01'], []))

    def test_crlf(self):
        self.assertEqual(bauen.probe_zuordnen(DATEN, ROH, PROBE.replace('\n', '\r\n'), 'P')[1], [])

    def test_nicht_zuordenbar(self):
        faelle = {
            'falsches Thema': PROBE.replace('**2 · Apfel** · Thema 1', '**2 · Apfel** · Thema 2', 1),
            'Option fehlt': PROBE.replace('- [ ] Banane', '', 1),
            'Lösung passt nicht': PROBE.replace('**2 · Apfel**', '**2 · Banane**', 1),
            'Lösung fehlt': PROBE.replace('**2 · Apfel** · Thema 1: Obst', '', 1),
            'Stamm anders': PROBE.replace('Was ist kein Obst?', 'Was ist Obst?', 1),
        }
        for name, text in faelle.items():
            with self.subTest(name):
                self.assertTrue(bauen.probe_zuordnen(DATEN, ROH, text, 'P')[1])

    def test_doppelte_frage_ist_mehrdeutig(self):
        # Zwei Fragen mit gleichem Stamm und gleicher Optionsmenge im selben Thema: nie raten
        daten = json.loads(json.dumps(DATEN))
        kopie = dict(daten['themen'][0]['fragen'][0], id='1.Q09', nr=9)
        daten['themen'][0]['fragen'].append(kopie)
        roh = dict(ROH, **{'1.Q09': {'stem': kopie['stamm']}})
        _, abw = bauen.probe_zuordnen(daten, roh, PROBE, 'P')
        self.assertEqual(len(abw), 1)
        self.assertIn('2 passende Fragen', abw[0])



class Hinweise(unittest.TestCase):
    """Institutszeilen werden von den übrigen Hinweisen getrennt, nur über den Anfang der Zeile."""

    def test_trennen(self):
        h = ['Varianten: auch als Falschaussage', 'Institut wertet „B“ (Klausureinsicht 21/22)',
             'Protokoll: D', '  Institut wertet „C“']
        self.assertEqual(bauen.hinweise_trennen(h),
                         (['Institut wertet „B“ (Klausureinsicht 21/22)', '  Institut wertet „C“'],
                          ['Varianten: auch als Falschaussage', 'Protokoll: D']))

    def test_nur_am_anfang(self):
        # Erwähnt ein Hinweis das Institut nur mitten im Satz, bleibt er ein gewöhnlicher Hinweis
        h = ['Laut Klausureinsicht: Institut wertet B', 'Institutwertet', 'Institut werte B']
        self.assertEqual(bauen.hinweise_trennen(h), ([], h))

    def test_leer(self):
        self.assertEqual(bauen.hinweise_trennen([]), ([], []))


class Herkunft(unittest.TestCase):
    """Herkunft als Semester: neueste zuerst, gleiche Semester zusammengezählt, Termin und Nummer fallen weg."""

    def test_ids_werden_semester(self):
        self.assertEqual(bauen.herkunft('2526-14 · 2526W-07 · SS17-40 · 1920V-22'),
                         ('25/26 (2×), 19/20, SS 17', 4))

    def test_kurze_angaben_zaehlen_mit(self):
        self.assertEqual(bauen.herkunft('25/26 (2×) · 24/25 · SS 16 · 22/23 W'), ('25/26 (2×), 24/25, 22/23, SS 16', 5))

    def test_sommer_nach_winter_desselben_jahres(self):
        self.assertEqual(bauen.herkunft('2526a-01 · SS26c-01 · 2013'), ('SS 26, 25/26, 2013', 3))

    def test_leer_und_unlesbar(self):
        self.assertEqual(bauen.herkunft(''), ('', 0))
        with self.assertRaises(ValueError):
            bauen.herkunft('Klausur 7')


class Ergaenzung(unittest.TestCase):
    """Ergänzte Optionen eines Fachordners: über den Schlüssel Qnn angehängt, offene Fragen bekommen den Typ."""

    @staticmethod
    def frage(typ, x, o=()):
        # Frage wie aus fmt.parse_out: Optionen als (Text, Begründung)
        return {'typ': typ, 'x': [(x, '')], 'o': list(o), 'e': [], 'skip': None}

    def test_anhaengen_und_typ(self):
        o = {'qs': {'Q01': self.frage('offen', 'Lochien'), 'Q02': self.frage('positiv', 'A', [('B', '')])},
             'errors': []}
        erg = {'qs': {'Q01': {'typ': 'positiv', 'e': [('Menorrhoe', 'x')], 'skip': None},
                      'Q02': {'typ': '', 'e': [('C', '')], 'skip': None}}}
        bauen.ergaenzung_anhaengen(o, erg)
        self.assertEqual((o['qs']['Q01']['typ'], o['qs']['Q01']['e'], o['qs']['Q01'].get('war_offen')),
                         ('positiv', [('Menorrhoe', 'x')], True))
        self.assertEqual((o['qs']['Q02']['typ'], o['qs']['Q02']['e']), ('positiv', [('C', '')]))
        self.assertEqual(o['errors'], [])

    def test_skip_bleibt_offen(self):
        o = {'qs': {'Q01': self.frage('offen', 'Drüsen und Stroma im Myometrium')}, 'errors': []}
        bauen.ergaenzung_anhaengen(o, {'qs': {'Q01': {'typ': '', 'e': [], 'skip': 'im Testat offen gefragt'}}})
        self.assertEqual((o['qs']['Q01']['typ'], o['qs']['Q01']['skip']), ('offen', 'im Testat offen gefragt'))

    def test_unbekannter_schluessel_ist_fehler(self):
        o = {'qs': {}, 'errors': []}
        bauen.ergaenzung_anhaengen(o, {'qs': {'Q09': {'typ': '', 'e': [], 'skip': None}}})
        self.assertEqual(len(o['errors']), 1)


class Erklaerungen(unittest.TestCase):
    """Ausgebaute Erklärungen: Zuordnung über den Optionstext, unbekannte Optionen und kaputte Zeilen sind Fehler."""

    def lesen(self, inhalt):
        # Inhalt in eine temporäre Datei schreiben und einlesen; Raus: (Erklärungen, Fehlerliste)
        import tempfile
        with tempfile.TemporaryDirectory() as ordner:
            pfad = os.path.join(ordner, '01.txt')
            with open(pfad, 'w', encoding='utf-8') as d:
                d.write(inhalt)
            fehler = []
            return bauen.erklaerungen_lesen(pfad, fehler), fehler

    def test_fehlende_datei_ist_leer(self):
        self.assertEqual(bauen.erklaerungen_lesen(os.path.join(HIER, 'gibt-es-nicht.txt'), []), {})

    def test_einsetzen_ueber_text_nicht_position(self):
        erkl, fehler = self.lesen('@@Q Q01\nW: *Apfel* || rund und Obst\nW: Banane || krumm\nEXTRA: Fakt eins\n')
        self.assertEqual(fehler, [])
        frage = json.loads(json.dumps(DATEN['themen'][0]['fragen'][0]))
        bauen.erklaerungen_einsetzen(frage, erkl['Q01'], '1.Q01', fehler)
        w = {o['t']: o['w'] for o in frage['optionen']}
        self.assertEqual(w['Apfel'], 'rund und Obst')
        self.assertEqual(w['Banane'], 'krumm')
        self.assertEqual(frage['neu'], ['Fakt eins'])
        self.assertEqual(fehler, [])

    def test_unbekannte_option_ist_fehler(self):
        erkl, fehler = self.lesen('@@Q Q01\nW: Mango || gibt es nicht\n')
        frage = json.loads(json.dumps(DATEN['themen'][0]['fragen'][0]))
        bauen.erklaerungen_einsetzen(frage, erkl['Q01'], '1.Q01', fehler)
        self.assertEqual(len(fehler), 1)
        self.assertIn('Mango', fehler[0])

    def test_ohne_extra_bleibt_neu(self):
        erkl, _ = self.lesen('@@Q Q01\nW: Apfel || rund\n')
        frage = dict(json.loads(json.dumps(DATEN['themen'][0]['fragen'][0])), neu=['alt'])
        bauen.erklaerungen_einsetzen(frage, erkl['Q01'], '1.Q01', [])
        self.assertEqual(frage['neu'], ['alt'])

    def test_leere_und_doppelte_zeilen_sind_fehler(self):
        _, fehler = self.lesen('@@Q Q01' + chr(10) + 'W: Apfel ||' + chr(10) + 'EXTRA:' + chr(10)
                               + 'W: Banane || krumm' + chr(10) + 'W: *Banane* || doppelt' + chr(10))
        self.assertEqual(len(fehler), 3)

    def test_byte_order_mark_wird_gelesen(self):
        erkl, fehler = self.lesen(chr(0xFEFF) + '@@Q Q01' + chr(10) + 'W: Apfel || rund' + chr(10))
        self.assertEqual(fehler, [])
        self.assertIn('Q01', erkl)

    def test_kaputte_zeilen_sind_fehler(self):
        _, fehler = self.lesen('W: vor der ersten Frage || x\n@@Q Q01\nW: ohne Trenner\nQUATSCH\n')
        self.assertEqual(len(fehler), 3)


class EigeneFrage(unittest.TestCase):
    """Eigene Frage aus einem Bruchstück: Feld eigen in den Daten, Kennzeichen am Fragekopf im Lernskript."""

    @staticmethod
    def daten_mit_eigen():
        # Kopie der Vektordaten, Frage 1.Q02 als eigene Frage
        d = json.loads(json.dumps(DATEN))
        d['themen'][0]['fragen'][1]['eigen'] = 'überliefert: Stamm'
        return d

    def test_kennzeichen_passt(self):
        md = MD.replace('**Frage 2** · 2× gefragt', '**Frage 2** · 2× gefragt · eigene Frage', 1)
        self.assertNotEqual(md, MD)
        self.assertEqual(bauen.lernskript_pruefen(self.daten_mit_eigen(), md), [])

    def test_kennzeichen_fehlt_oder_zuviel(self):
        # Daten mit eigen, Lernskript ohne Kennzeichen; und umgekehrt
        self.assertEqual(len(bauen.lernskript_pruefen(self.daten_mit_eigen(), MD)), 1)
        md = MD.replace('**Frage 1**', '**Frage 1** · eigene Frage', 1)
        self.assertEqual(len(bauen.lernskript_pruefen(DATEN, md)), 1)


class Kernfakten(unittest.TestCase):
    """Kernfakten zu Themen ohne Altfrage: Gruppen und Themen in Dateireihenfolge, Formfehler werden gemeldet."""

    def test_lesen(self):
        text = '# Gastro\r\n## Appendizitis\r\n- **Leitsymptom:** Schmerz\r\n\r\n## GIST\n- **Marker:** KIT\n# Häm\n## TLS\n- a\n'
        fehler = []
        aus = bauen.kernfakten_lesen(text, fehler)
        self.assertEqual(fehler, [])
        self.assertEqual([(t['gruppe'], t['titel']) for t in aus],
                         [('Gastro', 'Appendizitis'), ('Gastro', 'GIST'), ('Häm', 'TLS')])
        self.assertEqual(aus[0]['kern'], '- **Leitsymptom:** Schmerz')

    def test_byte_order_mark(self):
        fehler = []
        aus = bauen.kernfakten_lesen(chr(0xFEFF) + '# G\n## A\n- x\n', fehler)
        self.assertEqual((fehler, [t['gruppe'] for t in aus]), ([], ['G']))

    def test_formfehler(self):
        faelle = {
            'Thema vor Gruppe': '## A\n- x\n',
            'Text außerhalb': 'Vorwort\n# G\n## A\n- x\n',
            'ohne Text': '# G\n## A\n\n## B\n- x\n',
            'doppelt': '# G\n## A\n- x\n## A\n- y\n',
        }
        for name, text in faelle.items():
            with self.subTest(name):
                fehler = []
                bauen.kernfakten_lesen(text, fehler)
                self.assertTrue(fehler)

    def test_zuordnung(self):
        # Nur die erste Zeile unter dem Titel ordnet zu; ein Pfeil weiter unten bleibt Text
        fehler = []
        aus = bauen.kernfakten_lesen('# G\n## A\n→ Thema 3\n- x\n## B\n- y\n→ Thema 4\n', fehler)
        self.assertEqual(fehler, [])
        self.assertEqual((aus[0]['thema'], aus[0]['kern']), (3, '- x'))
        self.assertNotIn('thema', aus[1])
        self.assertEqual(aus[1]['kern'], '- y\n→ Thema 4')

    def test_verteilen(self):
        # Zugeordnete wandern mit Marke ins Thema, die übrigen bleiben; unbekannter Rang ist ein Fehler
        d, fehler = json.loads(json.dumps(DATEN)), []
        rang = d['themen'][0]['rang']
        m2 = {'wert': 2, 'skala': 3, 'quelle': 'Q', 'warum': 'W'}
        d['ohneAltfrage'] = [{'gruppe': 'G', 'titel': 'A', 'kern': '- x', 'thema': rang, 'm2': m2},
                             {'gruppe': 'G', 'titel': 'B', 'kern': '- y'}]
        bauen.blueprint_verteilen(d, fehler)
        self.assertEqual(fehler, [])
        self.assertEqual(d['themen'][0]['blueprint'], [{'titel': 'A', 'kern': '- x', 'm2': m2}])
        self.assertEqual([t['titel'] for t in d['ohneAltfrage']], ['B'])
        # Alle zugeordnet: das Feld fällt weg
        d2 = json.loads(json.dumps(DATEN))
        d2['ohneAltfrage'] = [{'gruppe': 'G', 'titel': 'A', 'kern': '- x', 'thema': rang}]
        bauen.blueprint_verteilen(d2, [])
        self.assertNotIn('ohneAltfrage', d2)
        fehler = []
        d3 = json.loads(json.dumps(DATEN))
        d3['ohneAltfrage'] = [{'gruppe': 'G', 'titel': 'A', 'kern': '- x', 'thema': 999}]
        bauen.blueprint_verteilen(d3, fehler)
        self.assertTrue(fehler)


class M2(unittest.TestCase):
    """M2-Marke, Klappfeld und eigene Fälle: Felder am Thema, Fälle hinten mit eigener ID, Formfehler werden gemeldet."""

    FALL = {'stamm': 'Fall?', 'neu': ['Extra'], 'optionen': [
        {'t': 'A', 'w': 'a', 'richtig': True}, {'t': 'B', 'w': 'b'}, {'t': 'C', 'w': 'c'}, {'t': 'D', 'w': 'd'}]}

    def bauen_mit(self, quelle):
        d, fehler = json.loads(json.dumps(DATEN)), []
        bauen.m2_einbauen('test', d, quelle, fehler)
        return d, fehler

    def test_einbau(self):
        rang = DATEN['themen'][0]['rang']
        kern = [{'titel': 'Klinik', 'stark': ['x'], 'blass': ['y']}, {'titel': 'leer', 'stark': [], 'blass': []}]
        d, fehler = self.bauen_mit({'themen': {str(rang): {'wert': 2, 'skala': 3, 'quelle': 'Q', 'warum': 'W',
                                                            'kern': kern, 'faelle': [self.FALL, self.FALL]}}})
        self.assertEqual(fehler, [])
        t = d['themen'][0]
        # Abschnitt ohne Punkte fällt weg
        self.assertEqual((t['m2'], t['m2kern']), ({'wert': 2, 'skala': 3, 'quelle': 'Q', 'warum': 'W'}, kern[:1]))
        alt = DATEN['themen'][0]['fragen']
        neu = t['fragen'][len(alt):]
        # Alte Fragen unverändert vorn, die Fälle hinten mit fortlaufender Nummer
        self.assertEqual(t['fragen'][:len(alt)], alt)
        self.assertEqual([q['id'] for q in neu], [f'{rang}.M01', f'{rang}.M02'])
        self.assertEqual([q['nr'] for q in neu], [alt[-1]['nr'] + 1, alt[-1]['nr'] + 2])
        self.assertTrue(all(q['m2fall'] and q['typ'] == 'positiv' for q in neu))
        self.assertEqual(sorted(o['t'] for o in neu[0]['optionen'] if o['richtig']), ['A'])
        # Zweiter Bau mischt gleich
        self.assertEqual(self.bauen_mit({'themen': {str(rang): {'wert': 2, 'skala': 5, 'faelle': [self.FALL]}}})[0]
                         ['themen'][0]['fragen'][len(alt)]['optionen'], neu[0]['optionen'])
        # Ohne kern kein Klappfeld, die übrigen Themen ohne Marke
        d, _ = self.bauen_mit({'themen': {str(rang): {'wert': 0, 'skala': 3}}})
        self.assertNotIn('m2kern', d['themen'][0])
        self.assertTrue(all('m2' not in t for t in d['themen'][1:]))
        # Wert 0 ist eine Stufe; „kein M2“ steht nur mit kein: true
        d, fehler = self.bauen_mit({'themen': {str(rang): {'wert': 0, 'skala': 3, 'warum': 'W'}}})
        self.assertEqual((fehler, d['themen'][0]['m2']), ([], {'wert': 0, 'skala': 3, 'quelle': '', 'warum': 'W'}))
        d, fehler = self.bauen_mit({'themen': {str(rang): {'wert': 0, 'skala': 5, 'warum': 'W', 'kein': True}}})
        self.assertEqual((fehler, d['themen'][0]['m2']), ([], {'wert': 0, 'skala': 5, 'quelle': '', 'warum': 'W', 'kein': True}))

    def test_skala_amboss(self):
        # AMBOSS-Skala 0–5 mit Kapiteln: Werte bis 5 gehen durch, Kapitel mit Titel und Wert wandern mit
        rang = DATEN['themen'][0]['rang']
        kapitel = [{'titel': 'Diabetes', 'wert': 5}, {'titel': 'Nephropathie', 'wert': 0}]
        d, fehler = self.bauen_mit({'themen': {str(rang): {'wert': 5, 'skala': 5, 'quelle': 'AMBOSS-IMPPact',
                                                            'warum': 'Diabetes · Nephropathie', 'kapitel': kapitel}}})
        self.assertEqual(fehler, [])
        self.assertEqual(d['themen'][0]['m2'], {'wert': 5, 'skala': 5, 'quelle': 'AMBOSS-IMPPact',
                                                'warum': 'Diabetes · Nephropathie', 'kapitel': kapitel})

    def test_amboss_id(self):
        # Gültige Artikel-ID wandert mit, ohne ID bleibt das Kapitel wie bisher; jede andere Form ist ein Fehler,
        # auch im Kernfakten-Teil ohne Altfrage
        rang = str(DATEN['themen'][0]['rang'])
        kapitel = [{'titel': 'Diabetes', 'wert': 5, 'id': 'OS0I-2'}, {'titel': 'Nephropathie', 'wert': 0},
                   {'titel': 'Ikterus', 'wert': 0, 'id': 'jS0_z2'}]
        d, fehler = self.bauen_mit({'themen': {rang: {'wert': 5, 'skala': 5, 'kapitel': kapitel}}})
        self.assertEqual((fehler, d['themen'][0]['m2']['kapitel']), ([], kapitel))
        for falsch in ('ab', 'x' * 17, 'a/b/c', 'abc"><x', 'abc def', 'äbc', 'abc\n', 12345, None, ''):
            with self.subTest(falsch):
                d, fehler = self.bauen_mit({'themen': {rang: {'wert': 1, 'skala': 5,
                                                              'kapitel': [{'titel': 'K', 'wert': 1, 'id': falsch}]}}})
                self.assertTrue(fehler)
                self.assertNotIn('m2', d['themen'][0])
        d, fehler = json.loads(json.dumps(DATEN)), []
        d['ohneAltfrage'] = [{'gruppe': 'G', 'titel': 'A', 'kern': '- x'}]
        bauen.m2_einbauen('test', d, {'ohneAltfrage': {'A': {'wert': 1, 'skala': 5,
                                                             'kapitel': [{'titel': 'K', 'wert': 1, 'id': 'a/b'}]}}}, fehler)
        self.assertTrue(fehler)

    def test_links_ohne_imppact(self):
        # Kapitel ohne IMPPact wandern bei geschätztem Wert als links mit (Titel ohne Leerraum außen); bei
        # AMBOSS-Wert, ohne ID, mit falscher ID oder ohne Titel ist es ein Fehler
        rang = str(DATEN['themen'][0]['rang'])
        basis = {'wert': 0, 'skala': 5, 'quelle': 'Einschätzung', 'warum': 'w'}
        d, fehler = self.bauen_mit({'themen': {rang: {**basis, 'links': [{'titel': ' Airway ', 'id': 'Es089h'}]}}})
        self.assertEqual((fehler, d['themen'][0]['m2']['links']), ([], [{'titel': 'Airway', 'id': 'Es089h'}]))
        for name, links, quelle in (('AMBOSS-Wert', [{'titel': 'A', 'id': 'Es089h'}], 'AMBOSS-IMPPact'),
                                    ('ohne ID', [{'titel': 'A'}], 'Einschätzung'),
                                    ('falsche ID', [{'titel': 'A', 'id': 'a/b'}], 'Einschätzung'),
                                    ('ohne Titel', [{'titel': ' ', 'id': 'Es089h'}], 'Einschätzung'),
                                    ('keine Liste', {'titel': 'A', 'id': 'Es089h'}, 'Einschätzung')):
            with self.subTest(name):
                d, fehler = self.bauen_mit({'themen': {rang: {**basis, 'quelle': quelle, 'links': links}}})
                self.assertTrue(fehler)
                self.assertNotIn('m2', d['themen'][0])

    def test_kapitel_im_m2(self):
        # Jedes Kapitel mit ID bekommt m2 true oder false, an allen Orten und über die ID; gezählt wird je ID einmal.
        # Ohne ID bleibt es ohne Feld, ohne Einstufung oder mit anderem Wert als true/false ist es ein Fehler
        d = {'themen': [{'rang': 1, 'm2': {'kapitel': [{'titel': 'A', 'wert': 2, 'id': 'aaa'}, {'titel': 'O', 'wert': 0}]},
                         'blueprint': [{'titel': 'B', 'm2': {'kapitel': [{'titel': 'B', 'wert': 0, 'id': 'bbb'}]}}]},
                        {'rang': 2, 'm2': {'links': [{'titel': 'B', 'id': 'bbb'}]}}, {'rang': 3}],
             'ohneAltfrage': [{'titel': 'C', 'm2': {'kapitel': [{'titel': 'A', 'wert': 2, 'id': 'aaa'}]}}]}
        fehler = []
        zahl = bauen.m2_kapitel_einbauen(d, {'kapitel': {'aaa': {'m2': True}, 'bbb': {'m2': False}}}, fehler)
        self.assertEqual((zahl, fehler), ((1, 1), []))
        t1, t2, _ = d['themen']
        self.assertEqual([k.get('m2') for k in t1['m2']['kapitel']], [True, None])
        self.assertIs(t1['blueprint'][0]['m2']['kapitel'][0]['m2'], False)
        self.assertIs(t2['m2']['links'][0]['m2'], False)
        self.assertIs(d['ohneAltfrage'][0]['m2']['kapitel'][0]['m2'], True)
        for name, quelle in (('fehlt', {'kapitel': {'aaa': {'m2': True}}}), ('kein bool', {'kapitel': {
                'aaa': {'m2': True}, 'bbb': {'m2': 'nein'}}}), ('kein Eintrag', {'kapitel': {'aaa': {'m2': True}, 'bbb': False}}),
                ('ohne Feld', {}), ('keine Einstufung', [])):
            with self.subTest(name):
                fehler = []
                bauen.m2_kapitel_einbauen(json.loads(json.dumps(d)), quelle, fehler)
                self.assertTrue(fehler)

    def test_formfehler(self):
        rang = str(DATEN['themen'][0]['rang'])
        ohne_richtig = {**self.FALL, 'optionen': [{**o, 'richtig': False} for o in self.FALL['optionen']]}
        faelle = {
            'unbekannter Rang': {'999': {'wert': 1, 'skala': 3}},
            'Wert über Skala': {rang: {'wert': 4, 'skala': 3}},
            'Wert keine Zahl': {rang: {'wert': '2', 'skala': 3}},
            'ohne Wert': {rang: {'kein': True}},
            'Wert über AMBOSS-Skala': {rang: {'wert': 6, 'skala': 5}},
            'Kapitel ohne Titel': {rang: {'wert': 2, 'skala': 5, 'kapitel': [{'titel': ' ', 'wert': 2}]}},
            'Kapitelwert über Skala': {rang: {'wert': 2, 'skala': 5, 'kapitel': [{'titel': 'K', 'wert': 6}]}},
            'Kapitel keine Liste': {rang: {'wert': 2, 'skala': 5, 'kapitel': 'K 2'}},
            'leerer Punkt': {rang: {'wert': 1, 'skala': 3, 'kern': [{'titel': 'K', 'stark': [' '], 'blass': []}]}},
            'ohne richtige Option': {rang: {'wert': 1, 'skala': 3, 'faelle': [ohne_richtig]}},
            'zu wenig Optionen': {rang: {'wert': 1, 'skala': 3, 'faelle': [{**self.FALL, 'optionen': self.FALL['optionen'][:3]}]}},
        }
        for name, themen in faelle.items():
            with self.subTest(name):
                self.assertTrue(self.bauen_mit({'themen': themen})[1])

    def test_ohne_altfrage(self):
        # Marke über den Titel der Kernfakten, Themen ohne Eintrag bleiben ohne; unbekannter Titel und falscher Wert
        # sind Fehler
        d, fehler = json.loads(json.dumps(DATEN)), []
        d['ohneAltfrage'] = [{'gruppe': 'G', 'titel': 'A', 'kern': '- x'}, {'gruppe': 'G', 'titel': 'B', 'kern': '- y'}]
        bauen.m2_einbauen('test', d, {'ohneAltfrage': {'B': {'wert': 2, 'skala': 3, 'quelle': 'Q', 'warum': 'W'}}}, fehler)
        self.assertEqual(fehler, [])
        self.assertNotIn('m2', d['ohneAltfrage'][0])
        self.assertEqual(d['ohneAltfrage'][1]['m2'], {'wert': 2, 'skala': 3, 'quelle': 'Q', 'warum': 'W'})
        for name, eintrag in {'unbekannter Titel': {'C': {'wert': 1, 'skala': 3}},
                              'Wert über Skala': {'A': {'wert': 4, 'skala': 3}}}.items():
            with self.subTest(name):
                fehler = []
                bauen.m2_einbauen('test', json.loads(json.dumps(d)), {'ohneAltfrage': eintrag}, fehler)
                self.assertTrue(fehler)


class Vorlesung(unittest.TestCase):
    # Gültige Quelle zu den Themen 1 und 2 der Vektoren: Thema 2 steht in keiner Vorlesung
    QUELLE = {'fach': 'test', 'urteil': ' Zeile eins \r\n\nZeile zwei ',
              'vorlesungen': [{'titel': 'Obst', 'themen': [1], 'abdeckung': 'viel', 'neu': [' Kiwi ', 'x' * 199]},
                              {'titel': 'Leer', 'themen': [], 'abdeckung': 'kaum', 'neu': []}],
              'nurAltfragen': [{'rang': 2, 'titel': 'Zwei'}]}

    def bauen_mit(self, quelle):
        d, fehler = json.loads(json.dumps(DATEN)), []
        bauen.vorlesung_einbauen('test', d, quelle, fehler)
        return d, fehler

    def test_einbau(self):
        # Nur bekannte Felder, Leerraum außen und leere Zeilen weg, nur in Altfragen als Ränge; Themen und Fragen
        # unberührt
        d, fehler = self.bauen_mit({**self.QUELLE, 'extra': 1})
        self.assertEqual(fehler, [])
        self.assertEqual(d['vorlesung'], {
            'urteil': 'Zeile eins\nZeile zwei',
            'vorlesungen': [{'titel': 'Obst', 'themen': [1], 'abdeckung': 'viel', 'neu': ['Kiwi', 'x' * 199]},
                            {'titel': 'Leer', 'themen': [], 'abdeckung': 'kaum', 'neu': []}],
            'nurAltfragen': [2]})
        # {k: v for ...} = alle Felder außer vorlesung
        self.assertEqual({k: v for k, v in d.items() if k != 'vorlesung'}, DATEN)
        # Jedes Thema in einer Vorlesung: nur in Altfragen leer; Reihenfolge der Ränge bleibt
        d, fehler = self.bauen_mit({**self.QUELLE, 'nurAltfragen': [],
                                    'vorlesungen': [{**self.QUELLE['vorlesungen'][0], 'themen': [2, 1]}]})
        self.assertEqual((fehler, d['vorlesung']['nurAltfragen'], d['vorlesung']['vorlesungen'][0]['themen']),
                         ([], [], [2, 1]))

    def test_formfehler(self):
        # Je Fall eine Abweichung von der gültigen Quelle; jeder ist ein Fehler, und es entsteht kein Feld
        def mit(**vl):
            return {**self.QUELLE, 'vorlesungen': [{**self.QUELLE['vorlesungen'][0], **vl}]}
        faelle = {
            'anderes Fach': {**self.QUELLE, 'fach': 'innere'},
            'ohne Urteil': {k: v for k, v in self.QUELLE.items() if k != 'urteil'},
            'leeres Urteil': {**self.QUELLE, 'urteil': ' '},
            'vorlesungen keine Liste': {**self.QUELLE, 'vorlesungen': {'titel': 'Obst'}},
            'Vorlesung ohne Titel': mit(titel=' '),
            'Abdeckung unbekannt': mit(abdeckung='mittel'),
            'Abdeckung fehlt': mit(abdeckung=None),
            'Rang ohne Thema': mit(themen=[1, 99]),
            'Rang als Text': mit(themen=['1']),
            'Rang als bool': mit(themen=[True]),
            'Rang doppelt': mit(themen=[1, 1]),
            'themen keine Liste': mit(themen=1),
            'neu keine Liste': mit(neu='Kiwi'),
            'leerer Stichpunkt': mit(neu=['Kiwi', ' ']),
            'Stichpunkt kein Text': mit(neu=[3]),
            'Stichpunkt 200 Zeichen': mit(neu=['x' * 200]),
            'nurAltfragen keine Liste': {**self.QUELLE, 'nurAltfragen': 2},
            'nur Altfragen ohne Thema': {**self.QUELLE, 'nurAltfragen': [{'rang': 99, 'titel': 'X'}]},
            'nur Altfragen ohne Rang': {**self.QUELLE, 'nurAltfragen': [{'titel': 'Zwei'}]},
            'nur Altfragen fehlt ein Thema': {**self.QUELLE, 'nurAltfragen': []},
            'nur Altfragen, aber in Vorlesung': {**self.QUELLE, 'nurAltfragen': [{'rang': 1}, {'rang': 2}]},
            'nur Altfragen doppelt': {**self.QUELLE, 'nurAltfragen': [{'rang': 2}, {'rang': 2}]},
            'kein Objekt': [self.QUELLE],
        }
        for name, quelle in faelle.items():
            with self.subTest(name):
                d, fehler = self.bauen_mit(quelle)
                self.assertTrue(fehler)
                self.assertNotIn('vorlesung', d)

    def test_fremde_fehler_halten_nicht_auf(self):
        # Fehler aus anderen Teilen des Baus stehen schon in der Liste: Die Vorlesung zählt nur ihre eigenen
        d, fehler = json.loads(json.dumps(DATEN)), ['M2 Thema 9: kein Thema mit diesem Rang']
        bauen.vorlesung_einbauen('test', d, self.QUELLE, fehler)
        self.assertEqual(len(fehler), 1)
        self.assertIn('vorlesung', d)


class Meditricks(unittest.TestCase):
    # Gültige Zuordnung zu den Themen 1 und 2 der Vektoren: Thema 1 mit drei Videos, Thema 2 ohne
    def video(self, **x):
        return {'id': 1, 'titel': 'Apfel', 'url': 'https://www.meditricks.de/apfel-1/', 'stand': 'nicht begonnen',
                'dauer_min': 9, 'alt': False, 'sicherheit': 'sicher', 'quelle': 'katalog', **x}

    def quelle(self, *videos, titel='Obst'):
        return {'stand': '2026-12-15', 'faecher': {'test': {'themen': [
            {'rang': 1, 'titel': titel, 'meditricks': list(videos), 'luecke': False},
            {'rang': 2, 'titel': 'Gemüse', 'meditricks': [], 'luecke': True}]}}}

    def bauen_mit(self, quelle):
        d, fehler = json.loads(json.dumps(DATEN)), []
        ohne = bauen.meditricks_einbauen('test', d, quelle, fehler)
        return d, fehler, ohne

    def test_einbau(self):
        # Unsichere hinter die sicheren, Reihenfolge sonst wie in der Quelle; Felder nur, wenn wahr; Fragen unberührt
        d, fehler, ohne = self.bauen_mit(self.quelle(
            self.video(titel='Rand', url='https://www.meditricks.de/rand/', sicherheit='unsicher', stand=None,
                       dauer_min=None, alt=True),
            self.video(stand='gestartet'),
            self.video(titel='Birne', url='https://www.meditricks.de/hepatitis_c/', stand='abgeschlossen')))
        self.assertEqual((fehler, ohne, d['meditricksStand']), ([], 0, '2026-12-15'))
        self.assertEqual(d['themen'][0]['meditricks'], [
            {'titel': 'Apfel', 'slug': 'apfel-1', 'min': 9, 'gesehen': True},
            {'titel': 'Birne', 'slug': 'hepatitis_c', 'min': 9, 'gesehen': True},
            {'titel': 'Rand', 'slug': 'rand', 'rand': True, 'alt': True}])
        self.assertNotIn('meditricks', d['themen'][1])
        self.assertEqual([q for t in d['themen'] for q in t['fragen']], [q for t in DATEN['themen'] for q in t['fragen']])

    def test_fehlendes_thema_zaehlt(self):
        # Ein Thema der Fragendaten fehlt in der Zuordnung: kein Fehler, aber gezählt
        q = self.quelle(self.video())
        q['faecher']['test']['themen'].pop()
        d, fehler, ohne = self.bauen_mit(q)
        self.assertEqual((fehler, ohne), ([], 1))

    def test_formfehler(self):
        # Je Fall eine Abweichung; jeder ist ein Fehler, und es entsteht kein Feld
        anderes_fach = self.quelle(self.video())
        anderes_fach['faecher'] = {'andere': anderes_fach['faecher']['test']}
        faelle = {
            'Titel verrutscht': self.quelle(self.video(), titel='Birne'),
            'fremde Adresse': self.quelle(self.video(url='https://www.meditricks.de.evil.com/apfel/')),
            'Pfad in der Adresse': self.quelle(self.video(url='https://www.meditricks.de/a/../b/')),
            'http': self.quelle(self.video(url='http://www.meditricks.de/apfel/')),
            'Stand unbekannt': self.quelle(self.video(stand='halb')),
            'Sicherheit unbekannt': self.quelle(self.video(sicherheit='vielleicht')),
            'Dauer Text': self.quelle(self.video(dauer_min='9')),
            'Dauer bool': self.quelle(self.video(dauer_min=True)),
            'Titel leer': self.quelle(self.video(titel=' ')),
            'Datum fehlt': {**self.quelle(self.video()), 'stand': None},
            'Fach fehlt': anderes_fach,
        }
        rang = self.quelle(self.video())
        rang['faecher']['test']['themen'][1]['rang'] = 9
        faelle['Rang ohne Thema'] = rang
        doppelt = self.quelle(self.video())
        doppelt['faecher']['test']['themen'][1] = {**doppelt['faecher']['test']['themen'][0]}
        faelle['Rang doppelt'] = doppelt
        faelle['Adresse keine Zeichenkette'] = self.quelle(self.video(url=42))
        faelle['Rang keine Zahl'] = {**self.quelle(), 'faecher': {'test': {'themen': [{'rang': [1], 'titel': 'Obst'}]}}}
        keine_liste = self.quelle()
        keine_liste['faecher']['test']['themen'][0]['meditricks'] = 5
        faelle['meditricks keine Liste'] = keine_liste
        for name, quelle in faelle.items():
            with self.subTest(name):
                d, fehler, _ = self.bauen_mit(quelle)
                self.assertTrue(fehler)
                self.assertNotIn('meditricksStand', d)
                self.assertNotIn('meditricks', d['themen'][0])


if __name__ == '__main__':
    unittest.main()
