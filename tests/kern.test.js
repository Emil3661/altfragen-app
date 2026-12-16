// Prüft die Lernlogik gegen die gemeinsamen Testvektoren und eigene Fälle, ohne Bildschirm.
// Aufruf: node --test tests/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const K = require('../web/kern.js');

const V = path.join(__dirname, 'vektoren');
const lade = name => JSON.parse(fs.readFileSync(path.join(V, name), 'utf8'));
const daten = lade('fragen.json');
const ix = K.erschliessen(daten);
const md = fs.readFileSync(path.join(V, 'lernskript.md'), 'utf8');

// Erste Fundstelle ersetzen, wie in den Vektoren beschrieben
function ersetzt(text, paare) {
  for (const [alt, neu] of paare) {
    const i = text.indexOf(alt);
    assert.notStrictEqual(i, -1, `nicht gefunden: ${alt}`);
    text = text.slice(0, i) + neu + text.slice(i + alt.length);
  }
  return text;
}

// ---------- Vektoren: Lernskript lesen ----------
for (const fall of lade('lesen.json')) {
  test(`lesen: ${fall.name}`, () => {
    const text = fall.datei ? fs.readFileSync(path.join(V, fall.datei), 'utf8') : fall.text;
    const r = K.lernskriptLesen(text, ix);
    const schluessel = Object.fromEntries(Object.entries(r.zustaende).map(([id, z]) => [id, K.schluessel(z)]));
    assert.deepStrictEqual(schluessel, fall.zustaende);
    assert.deepStrictEqual(r.fehler, fall.fehler);
  });
}

// ---------- Vektoren: Ergebnis je Frage ----------
// Beantwortet, Ergebnis der letzten Antwort und Zahl der falschen, aus allen Versuchen einer Frage
for (const fall of lade('ergebnis.json')) {
  test(`ergebnis: ${fall.name}`, () => {
    const q = ix.fragen.get(fall.frage).frage;
    const versuche = fall.versuche.map((v, i) => ({ id: 'v' + i, unsicher: false, falsch: false, geloescht: null, ...v }));
    const vs = K.ergebnisse(q, versuche);
    assert.strictEqual(K.beantwortet(q, versuche), fall.beantwortet);
    assert.strictEqual(vs.length ? vs[vs.length - 1].e : null, fall.letztes);
    assert.strictEqual(K.falschZahl(q, versuche), fall.falsch);
  });
}

// ---------- Vektoren: Sammlungen Falsch und Markiert ----------
// Der Fortschritt läuft vorher durch vervollstaendigen, wie in der App, damit das alte Merkmal unsicher zum Stern wird
for (const fall of lade('sammlung.json')) {
  test(`sammlung: ${fall.name}`, () => {
    const versuche = Object.fromEntries(Object.entries(fall.versuche).map(([id, vs]) =>
      [id, vs.map((v, i) => ({ id: `${id}:${i}`, unsicher: false, falsch: false, geloescht: null, ...v }))]));
    const f = K.vervollstaendigen({ versuche, sterne: fall.sterne || {} }, 'test');
    assert.deepStrictEqual(K.falschSammlung(daten, f).map(x => ({ frage: x.frage.id, falsch: x.falsch })), fall.erwartet.falsch);
    assert.deepStrictEqual(K.markiertSammlung(daten, f).map(x => x.frage.id), fall.erwartet.markiert);
  });
}

// ---------- Vektoren: Abgleich ----------
for (const fall of lade('abgleich.json')) {
  test(`abgleich: ${fall.name}`, () => {
    const text = ersetzt(md, fall.ersetze);
    const r = K.abgleichen(fall.fortschritt, text, fall.mdZeit, ix, fall.jetzt);
    const e = fall.erwartet;
    assert.strictEqual(r.abbruch, null);
    const versuche = {};
    for (const [id, liste] of Object.entries(r.fortschritt.versuche)) {
      versuche[id] = K.gueltige(liste).map(v => K.schluessel(v));
    }
    for (const id of Object.keys(e.versuche)) assert.deepStrictEqual(versuche[id] || [], e.versuche[id], `Versuche ${id}`);
    assert.deepStrictEqual([...r.geaendert].sort(), [...e.geaendert].sort());
    assert.deepStrictEqual(r.fortschritt.md.basis, e.basis);
    assert.deepStrictEqual(r.fortschritt.md.ueberschrieben, e.ueberschrieben);
    // Sterne: alle Fragen, deren Stern nach dem Abgleich an ist
    const an = [...ix.fragen.keys()].filter(id => K.sternAn(r.fortschritt, id)).sort();
    assert.deepStrictEqual(an, e.sterne, 'Sterne');
    if (!e.geaendert.length) assert.strictEqual(r.mdNeu, null);
    const neu = r.mdNeu === null ? text : r.mdNeu;
    for (const [zeile, anzahl] of Object.entries(e.zeilen || {})) {
      assert.strictEqual(neu.split('\n').filter(z => z === zeile).length, anzahl, `Zeile ${zeile}`);
    }
  });
}

// ---------- Eigene Fälle ----------
test('Umschreiben ändert nur das Zeichen im Kästchen, auch bei Windows-Zeilenenden', () => {
  const text = md.replace(/\n/g, '\r\n');
  const f = { versuche: { '1.Q02': [{ id: 'a', zeit: '2026-11-08T21:00:00Z', wahl: ['Gurke'], geaendert: '2026-11-08T21:00:00Z', geloescht: null }] },
    md: { zeit: null, basis: {}, ueberschrieben: {} } };
  const r = K.abgleichen(f, text, '2026-11-08T17:25:00Z', ix, '2026-11-08T21:05:00Z');
  assert.deepStrictEqual(r.geaendert, ['1.Q02']);
  assert.strictEqual(r.mdNeu.length, text.length);
  const unterschiede = [...text].map((c, i) => [c, r.mdNeu[i], i]).filter(([a, b]) => a !== b);
  assert.strictEqual(unterschiede.length, 1);
  assert.strictEqual(unterschiede[0][1], 'x');
  assert.ok(r.mdNeu.includes('- [x] Gurke\r\n'));
});

test('Schutz: mehr als fünf geleerte Fragen halten den Abgleich an', () => {
  const zeilen = ['## 1 · Obst'];
  const big = { ...daten, themen: [{ ...daten.themen[0], fragen: [] }] };
  for (let n = 1; n <= 6; n++) {
    big.themen[0].fragen.push({ id: `1.Q${n}`, nr: n, typ: 'positiv', optionen: [{ t: 'Apfel', richtig: true }, { t: 'Banane', richtig: false }] });
    zeilen.push(`**Frage ${n}**`, '- [x] Apfel', '- [ ] Banane', '- [ ] *unsicher*');
  }
  const bix = K.erschliessen(big);
  const basis = Object.fromEntries(big.themen[0].fragen.map(q => [q.id, 'Apfel#u0f0']));
  const f = { versuche: {}, md: { zeit: '2026-11-08T20:00:00Z', basis, ueberschrieben: {} } };
  const r = K.abgleichen(f, zeilen.join('\n'), '2026-11-08T17:00:00Z', bix, '2026-11-08T21:00:00Z');
  assert.match(r.abbruch, /6 Fragen/);
  assert.strictEqual(r.mdNeu, null);
  assert.deepStrictEqual(r.fortschritt.md, f.md);
});

test('Zusammenführen: Grabstein und späteres geaendert gewinnen, Schritte je Feld', () => {
  const v = { id: 'x', zeit: '2026-11-08T10:00:00Z', wahl: ['Apfel'], geaendert: '2026-11-08T10:00:00Z', geloescht: null };
  const a = { fach: 'test', versuche: { '1.Q01': [v] }, schritte: { 1: { kern: { wert: 'ja', zeit: '2026-11-08T10:00:00Z' } } }, md: { zeit: '2026-11-08T10:00:00Z', basis: { a: 1 } } };
  const b = { fach: 'test', versuche: { '1.Q01': [{ ...v, geloescht: '2026-11-08T11:00:00Z', geaendert: '2026-11-08T11:00:00Z' }], '1.Q02': [{ ...v, id: 'y' }] },
    schritte: { 1: { kern: { wert: null, zeit: '2026-11-08T09:00:00Z' }, meditricks: { wert: 'keins', zeit: '2026-11-08T09:00:00Z' } } }, md: { zeit: '2026-11-08T09:00:00Z', basis: { b: 1 } } };
  for (const g of [K.zusammenfuehren(a, b), K.zusammenfuehren(b, a)]) {
    assert.strictEqual(g.versuche['1.Q01'].length, 1);
    assert.ok(g.versuche['1.Q01'][0].geloescht);
    assert.strictEqual(g.versuche['1.Q02'].length, 1);
    assert.strictEqual(g.schritte[1].kern.wert, 'ja');
    assert.strictEqual(g.schritte[1].meditricks.wert, 'keins');
    assert.deepStrictEqual(g.md.basis, { a: 1 });
  }
});

test('Abgleich ist wiederholbar: zweiter Lauf ändert nichts mehr', () => {
  const f = { versuche: { '1.Q02': [{ id: 'a', zeit: '2026-11-08T21:00:00Z', wahl: ['Gurke'], geaendert: '2026-11-08T21:00:00Z', geloescht: null }] } };
  const r1 = K.abgleichen(f, md, '2026-11-08T17:25:00Z', ix, '2026-11-08T21:05:00Z');
  const r2 = K.abgleichen(r1.fortschritt, r1.mdNeu, '2026-11-08T21:05:01Z', ix, '2026-11-08T21:06:00Z');
  assert.strictEqual(r2.mdNeu, null);
  assert.deepStrictEqual(r2.fortschritt.versuche, r1.fortschritt.versuche);
});

test('Zwei Geräte übernehmen denselben Docs-Haken nur einmal', () => {
  const leer = K.leererFortschritt('test');
  const a = K.abgleichen(leer, md, '2026-11-08T17:25:00Z', ix, '2026-11-08T21:00:00Z').fortschritt;
  const b = K.abgleichen(leer, md, '2026-11-08T17:25:00Z', ix, '2026-11-08T21:00:30Z').fortschritt;
  const g = K.zusammenfuehren(a, b);
  assert.strictEqual(g.versuche['1.Q01'].length, 1);
});

test('Plan: Blöcke mit Stufe A vor B, C am Ende als optional', () => {
  const t = (rang, block, stufe) => ({ rang, block, stufe, fragen: [] });
  const d = { plan: 'block-stufe', bloecke: [{ nr: 2 }, { nr: 1 }], themen: [t(1, 1, 'B'), t(2, 1, 'A'), t(3, 2, 'C'), t(4, 2, 'A'), t(5, 1, 'C')] };
  const p = K.planListe(d).map(x => `${x.thema.rang}${x.optional ? '?' : ''}`);
  assert.deepStrictEqual(p, ['4', '2', '1', '3?', '5?']);
});

test('Tempo und nächstes Thema', () => {
  const f = K.leererFortschritt('test');
  const tp = K.tempo(daten, f, '2027-02-01');
  assert.strictEqual(tp.ziel, '2027-02-05');
  assert.strictEqual(tp.tage, 5);
  assert.strictEqual(tp.offen, 4);
  assert.strictEqual(tp.proTag, 1);
  const n = K.naechstesThema(daten, f);
  assert.strictEqual(n.thema.rang, 1);
  assert.strictEqual(n.stand.naechste.id, '1.Q01');
});

test('Tempo mit eigenem Zieldatum des Fachs', () => {
  const f = K.leererFortschritt('test');
  // Ziel einen Tag vor der Klausur statt sieben
  const tp = K.tempo({ ...daten, durchgang: '2027-02-11' }, f, '2027-02-08');
  assert.strictEqual(tp.ziel, '2027-02-11');
  assert.strictEqual(tp.tage, 4);
  assert.strictEqual(tp.proTag, 1);
  assert.strictEqual(tp.bisKlausur, 4);
});

test('Nächstes Thema, sobald alle Fragen einmal beantwortet sind, auch ohne Meditricks und Kern', () => {
  const f = K.leererFortschritt('test');
  K.versuchBuchen(f, '1.Q01', { wahl: ['Banane'] }, '2026-11-09T10:00:00Z', 'g');
  K.versuchBuchen(f, '1.Q02', { wahl: ['Gurke'] }, '2026-11-09T10:01:00Z', 'g');
  assert.strictEqual(K.naechstesThema(daten, f).thema.rang, 1);
  K.versuchBuchen(f, '1.Q03', { wahl: [], unsicher: true }, '2026-11-09T10:02:00Z', 'g');
  assert.strictEqual(K.naechstesThema(daten, f).thema.rang, 2);
});

// Eigene M2-Fälle sind Bonus: Sie zählen weder für Tempo noch für den Stand des Themas, stehen aber in ✗ und ☆.
// Gleicher Fall in tests/test_kern.py (Plan.test_m2fall_ist_bonus)
test('M2-Fall hält Plan und Tempo nicht auf, bleibt in den Sammlungen', () => {
  const m2 = { id: '1.M01', nr: 'M01', abschnitt: null, mal: 1, typ: 'positiv', stamm: 'Fall', aussagen: null, m2fall: true,
    optionen: [{ t: 'Ja', w: '', richtig: true, erg: false }, { t: 'Nein', w: '', richtig: false, erg: false }],
    loesung: null, neu: [], hinweis: [], ids: '' };
  const d = { ...daten, themen: daten.themen.map(t => (t.rang === 1 ? { ...t, fragen: [...t.fragen, m2] } : t)) };
  const f = K.leererFortschritt('test');
  assert.strictEqual(K.tempo(d, f, '2026-11-09').offen, 4);
  assert.strictEqual(K.themaStand(d.themen[0], f).gesamt, 3);
  K.versuchBuchen(f, '1.Q01', { wahl: ['Banane'] }, '2026-11-09T10:00:00Z', 'g');
  K.versuchBuchen(f, '1.Q02', { wahl: ['Gurke'] }, '2026-11-09T10:01:00Z', 'g');
  K.versuchBuchen(f, '1.Q03', { wahl: [], falsch: true }, '2026-11-09T10:02:00Z', 'g');
  K.versuchBuchen(f, '1.M01', { wahl: ['Nein'] }, '2026-11-09T10:03:00Z', 'g');
  K.sternSetzen(f, '1.M01', true, '2026-11-09T10:04:00Z');
  assert.strictEqual(K.themaStand(d.themen[0], f).fertig, true);
  assert.strictEqual(K.naechstesThema(d, f).thema.rang, 2);
  assert.strictEqual(K.tempo(d, f, '2026-11-09').offen, 1);
  assert.ok(K.falschSammlung(d, f).some(x => x.frage.id === '1.M01'));
  assert.ok(K.markiertSammlung(d, f).some(x => x.frage.id === '1.M01'));
});

test('Docs-Escapes zählen als dieselbe Option', () => {
  assert.strictEqual(K.normal('Birne 3\\. Klasse \\= gut  '), 'Birne 3. Klasse = gut');
  assert.strictEqual(K.normal('*unsicher*'), 'unsicher');
  assert.strictEqual(K.normal('**_falsch_**'), 'falsch');
});

// ---------- Kompakte Auflösung ----------
// Nach richtiger Antwort in Thema und Marathon nur der Grund der anzukreuzenden Optionen, sonst alle Gründe
test('Kompakt: richtig im Thema und Marathon nur die anzukreuzenden, sonst alle', () => {
  const q = id => ix.fragen.get(id).frage;
  const v = wahl => ({ id: 'v', zeit: '2026-11-09T10:00:00Z', wahl, unsicher: false, falsch: false });
  const alle = id => q(id).optionen.map(o => o.t);
  // Einfach, negativ gestellt (anzukreuzen ist die falsche Aussage), Mehrfachauswahl
  assert.deepStrictEqual(K.gruendeSichtbar(q('1.Q01'), v(['Apfel']), 'thema', true), ['Apfel']);
  assert.deepStrictEqual(K.gruendeSichtbar(q('1.Q02'), v(['Gurke']), 'marathon', true), ['Gurke']);
  assert.deepStrictEqual(K.gruendeSichtbar(q('2.Q01'), v(['Gurke', 'Erbse']), 'thema', true), ['Erbse', 'Gurke']);
  // Docs-Escapes in der Wahl zählen wie die Option
  assert.deepStrictEqual(K.gruendeSichtbar(q('1.Q01'), v(['*Apfel*']), 'thema', true), ['Apfel']);
  // Einstellung aus, falsch, ungelöst, leere Wahl: alle
  assert.deepStrictEqual(K.gruendeSichtbar(q('1.Q01'), v(['Apfel']), 'thema', false), alle('1.Q01'));
  assert.deepStrictEqual(K.gruendeSichtbar(q('1.Q01'), v(['Banane']), 'thema', true), alle('1.Q01'));
  assert.deepStrictEqual(K.gruendeSichtbar(q('2.Q01'), v(['Erbse']), 'thema', true), alle('2.Q01'));
  assert.deepStrictEqual(K.gruendeSichtbar(q('1.Q01'), null, 'thema', true), alle('1.Q01'));
  assert.deepStrictEqual(K.gruendeSichtbar(q('1.Q01'), v([]), 'thema', true), alle('1.Q01'));
  // ✗, ☆, Heute falsch (sammlung), Probeklausur, Ansicht vom Rundenende: alle
  for (const art of ['sammlung', 'probe', 'ansicht']) {
    assert.deepStrictEqual(K.gruendeSichtbar(q('1.Q01'), v(['Apfel']), art, true), alle('1.Q01'), art);
  }
  // Offene Frage und Bruchstück haben keine Optionen
  assert.deepStrictEqual(K.gruendeSichtbar(q('1.Q03'), v([]), 'thema', true), []);
  assert.deepStrictEqual(K.gruendeSichtbar(q('2.Q03'), v([]), 'thema', true), []);
});

// AMBOSS-Link nur mit einer ID in der Form aus bauen.py, immer auf next.amboss.com
test('AMBOSS-Adresse: nur gültige IDs, sonst null', () => {
  assert.strictEqual(K.ambossAdresse('OS0I-2'), 'https://next.amboss.com/de/article/OS0I-2');
  assert.strictEqual(K.ambossAdresse('jS0_z2'), 'https://next.amboss.com/de/article/jS0_z2');
  for (const x of ['ab', 'x'.repeat(17), 'a/b/c', '../x', 'abc?x=1', 'abc def', 'äbc', 'abc\n', '', null, undefined, 12345, {}]) {
    assert.strictEqual(K.ambossAdresse(x), null, String(x));
  }
});

// Meditricks-Link nur mit einem Slug in der Form aus bauen.py, immer auf www.meditricks.de
test('Meditricks-Adresse: nur gültige Slugs, sonst null', () => {
  assert.strictEqual(K.meditricksAdresse('mittelohr-3-otitis-media'), 'https://www.meditricks.de/mittelohr-3-otitis-media/');
  assert.strictEqual(K.meditricksAdresse('hepatitis_c'), 'https://www.meditricks.de/hepatitis_c/');
  for (const x of ['a', 'x'.repeat(81), 'Abc', 'a/b', '../x', 'abc?x=1', 'abc def', 'äbc', 'abc\n', '', null, undefined, 12345, {}]) {
    assert.strictEqual(K.meditricksAdresse(x), null, String(x));
  }
});

// ---------- Stern ----------
const appVersuch = (id, zeit, wahl, merkmale = {}) => ({ id, zeit, wahl, unsicher: false, falsch: false, quelle: 'app', geaendert: zeit, geloescht: null, ...merkmale });
const stern = (wert, zeit) => ({ wert, zeit });

test('Stern: altes Merkmal unsicher wird übernommen, zurückgenommene und umgeschaltete nicht', () => {
  const f = K.vervollstaendigen({ versuche: {
    '1.Q01': [appVersuch('a', '2026-11-08T10:00:00Z', ['Apfel'], { unsicher: true }), appVersuch('b', '2026-11-09T10:00:00Z', ['Apfel'], { unsicher: true }), appVersuch('c', '2026-11-10T10:00:00Z', ['Apfel'])],
    '1.Q02': [appVersuch('d', '2026-11-08T10:00:00Z', ['Gurke'], { unsicher: true, geloescht: '2026-11-08T11:00:00Z' })],
    '1.Q03': [appVersuch('e', '2026-11-08T10:00:00Z', [], { unsicher: true })],
    '2.Q01': [appVersuch('g', '2026-11-08T10:00:00Z', ['Erbse'], { unsicher: true })],
  }, sterne: { '1.Q03': stern(false, '2026-11-09T10:00:00Z') } }, 'test');
  assert.deepStrictEqual(f.sterne, { '1.Q01': { ...stern(true, '2026-11-09T10:00:00Z'), alt: true }, '1.Q03': stern(false, '2026-11-09T10:00:00Z'),
    '2.Q01': { ...stern(true, '2026-11-08T10:00:00Z'), alt: true } });
  assert.deepStrictEqual(K.vervollstaendigen(JSON.parse(JSON.stringify(f)), 'test'), f);
});

test('Stern: unbrauchbare Einträge werden verworfen', () => {
  const f = K.vervollstaendigen({ sterne: { a: stern('ja', '2026-11-08T10:00:00Z'), b: stern(true, 'gestern'), c: null, d: stern(false, '2026-11-08T10:00:00Z') } }, 'test');
  assert.deepStrictEqual(f.sterne, { d: stern(false, '2026-11-08T10:00:00Z') });
  assert.deepStrictEqual(K.vervollstaendigen({ sterne: 'kaputt' }, 'test').sterne, {});
});

test('Stern: Zusammenführen nach Zeit, bei gleicher Zeit gewinnt der gesetzte, in beiden Richtungen gleich', () => {
  const a = { sterne: { '1.Q01': stern(true, '2026-11-08T10:00:00Z'), '1.Q02': stern(false, '2026-11-08T12:00:00Z'), '1.Q03': stern(false, '2026-11-08T10:00:00Z') } };
  const b = { sterne: { '1.Q01': stern(false, '2026-11-08T11:00:00Z'), '1.Q02': stern(true, '2026-11-08T11:00:00Z'), '1.Q03': stern(true, '2026-11-08T10:00:00Z'), '2.Q01': stern(true, '2026-11-08T09:00:00Z') } };
  for (const g of [K.zusammenfuehren(a, b), K.zusammenfuehren(b, a)]) {
    assert.deepStrictEqual(Object.fromEntries(Object.entries(g.sterne).map(([id, s]) => [id, s.wert])), { '1.Q01': false, '1.Q02': false, '1.Q03': true, '2.Q01': true });
  }
});

test('Stern: ein Stand ohne Sterne (ältere Fassung der App) löscht keinen', () => {
  const v = appVersuch('a', '2026-11-08T10:00:00Z', ['Apfel']);
  const mit = { versuche: { '1.Q01': [v] }, sterne: { '1.Q01': stern(true, '2026-11-08T10:01:00Z'), '1.Q02': stern(false, '2026-11-08T10:02:00Z') } };
  const ohne = { versuche: { '1.Q01': [v] } };
  for (const g of [K.zusammenfuehren(mit, ohne), K.zusammenfuehren(ohne, mit)]) assert.deepStrictEqual(g.sterne, mit.sterne);
});

test('Stern: ausgeschaltet bleibt aus, auch gegen einen Stand mit dem alten Merkmal', () => {
  const alt = { versuche: { '1.Q01': [appVersuch('a', '2026-11-08T10:00:00Z', ['Apfel'], { unsicher: true })] } };
  const a = K.vervollstaendigen(JSON.parse(JSON.stringify(alt)), 'test');
  K.sternSetzen(a, '1.Q01', false, '2026-11-16T18:00:00Z');
  for (const g of [K.zusammenfuehren(a, alt), K.zusammenfuehren(alt, a)]) assert.strictEqual(K.sternAn(g, '1.Q01'), false);
});

test('Stern: macht keine Frage beantwortet, zählt falsche Versuche ohne zurückgenommene', () => {
  const f = K.leererFortschritt('test');
  K.sternSetzen(f, '1.Q01', true, '2026-11-08T10:00:00Z');
  assert.strictEqual(K.tempo(daten, f, '2026-11-09').offen, 4);
  assert.strictEqual(K.themaStand(daten.themen[0], f).beantwortet, 0);
  const vs = [appVersuch('a', '2026-11-08T10:00:00Z', ['Banane']), appVersuch('b', '2026-11-09T10:00:00Z', ['Apfel']),
    appVersuch('c', '2026-11-10T10:00:00Z', ['Banane']), appVersuch('d', '2026-11-11T10:00:00Z', ['Banane'], { geloescht: '2026-11-11T10:01:00Z' })];
  assert.strictEqual(K.falschZahl(ix.fragen.get('1.Q01').frage, vs), 2);
});

test('Stern: Versuche aus Docs tragen kein unsicher, zwei Geräte kommen zum selben Stern', () => {
  const leer = K.leererFortschritt('test');
  const a = K.abgleichen(leer, md, '2026-11-08T17:25:00.000Z', ix, '2026-11-08T21:00:00.000Z').fortschritt;
  const b = K.abgleichen(leer, md, '2026-11-08T18:40:00.000Z', ix, '2026-11-08T22:00:00.000Z').fortschritt;
  const g = K.zusammenfuehren(a, b);
  assert.ok(Object.values(g.versuche).flat().every(v => !v.unsicher));
  assert.deepStrictEqual(Object.fromEntries(Object.entries(g.versuche).map(([id, vs]) => [id, vs.map(v => v.id)])),
    { '1.Q01': ['docs:1.Q01:Apfel#u0f0:0'], '1.Q03': ['docs:1.Q03:#u0f1:0'], '2.Q01': ['docs:2.Q01:Erbse|Gurke#u0f0:0'] });
  assert.deepStrictEqual(Object.keys(g.sterne).filter(id => K.sternAn(g, id)), ['1.Q01']);
});

test('Stern: alte Basis mit unsicher am letzten Versuch und unveränderte .md ergeben nichts zu tun', () => {
  const f = { versuche: { '1.Q01': [appVersuch('a', '2026-11-08T17:00:00Z', ['Apfel'], { unsicher: true })], '1.Q03': [appVersuch('b', '2026-11-08T17:00:00Z', [], { falsch: true })],
    '2.Q01': [appVersuch('c', '2026-11-08T17:00:00Z', ['Erbse', 'Gurke'])] },
  md: { zeit: '2026-11-08T17:30:00Z', basis: { '1.Q01': 'Apfel#u1f0', '1.Q03': '#u0f1', '2.Q01': 'Erbse|Gurke#u0f0' }, ueberschrieben: {} } };
  const r = K.abgleichen(f, md, '2026-11-08T17:25:00.000Z', ix, '2026-11-08T21:00:00.000Z');
  assert.deepStrictEqual(r.geaendert, []);
  assert.strictEqual(r.mdNeu, null);
  assert.ok(K.sternAn(r.fortschritt, '1.Q01'));
});

test('Stern: ein veralteter Stand hält einen übernommenen Stern nach dem Zusammenführen nicht fest', () => {
  const x = appVersuch('x', '2026-11-01T10:00:00Z', ['Apfel']);
  const y = appVersuch('y', '2026-11-08T10:00:00Z', ['Apfel'], { unsicher: true });
  for (const drive of [{ ...y, unsicher: false, geaendert: '2026-11-08T12:00:00Z' }, { ...y, geloescht: '2026-11-08T12:00:00Z', geaendert: '2026-11-08T12:00:00Z' }]) {
    const veraltet = K.vervollstaendigen({ versuche: { '1.Q01': [x, y] } }, 'test');
    for (const [a, b] of [[veraltet, { versuche: { '1.Q01': [x, drive] } }], [{ versuche: { '1.Q01': [x, drive] } }, veraltet]]) {
      const g = K.zusammenfuehren(a, b);
      assert.strictEqual(K.sternAn(g, '1.Q01'), false);
    }
  }
});

test('Ohne Wiederholung: altes Merkmal unsicher ändert kein Ergebnis, Stern aus nimmt die Frage aus Markiert', () => {
  let f = K.vervollstaendigen({ versuche: { '1.Q01': [appVersuch('a', '2026-11-08T10:00:00Z', ['Apfel'], { unsicher: true })] } }, 'test');
  const st = K.themaStand(daten.themen[0], f);
  assert.deepStrictEqual([st.beantwortet, st.richtig, st.falsch], [1, 1, 0]);
  assert.deepStrictEqual(K.markiertSammlung(daten, f).map(x => x.frage.id), ['1.Q01']);
  K.sternSetzen(f, '1.Q01', false, '2026-11-09T08:00:00Z');
  f = K.vervollstaendigen(f, 'test');
  assert.deepStrictEqual(K.markiertSammlung(daten, f), []);
  assert.deepStrictEqual(Object.keys(f.versuche['1.Q01'][0]).sort(), ['falsch', 'geaendert', 'geloescht', 'id', 'quelle', 'unsicher', 'wahl', 'zeit']);
});

test('Schutz: hält auch an, wenn nur noch Sterne da sind und die Antworten aus der .md flögen', () => {
  const zeilen = ['## 1 · Obst'];
  const big = { ...daten, themen: [{ ...daten.themen[0], fragen: [] }] };
  for (let n = 1; n <= 6; n++) {
    big.themen[0].fragen.push({ id: `1.Q${n}`, nr: n, typ: 'positiv', optionen: [{ t: 'Apfel', richtig: true }, { t: 'Banane', richtig: false }] });
    zeilen.push(`**Frage ${n}**`, '- [x] Apfel', '- [ ] Banane', '- [x] *unsicher*');
  }
  const bix = K.erschliessen(big);
  const ids = big.themen[0].fragen.map(q => q.id);
  const f = { versuche: {}, sterne: Object.fromEntries(ids.map(id => [id, stern(true, '2026-11-08T19:00:00Z')])),
    md: { zeit: '2026-11-08T20:00:00Z', basis: Object.fromEntries(ids.map(id => [id, 'Apfel#u1f0'])), ueberschrieben: {} } };
  const r = K.abgleichen(f, zeilen.join('\n'), '2026-11-08T17:00:00Z', bix, '2026-11-08T21:00:00Z');
  assert.match(r.abbruch, /6 Fragen/);
  assert.strictEqual(r.mdNeu, null);
});

test('Thema: zählt die letzte Antwort nach Zeit, leere Wahl macht nichts beantwortet', () => {
  const f = K.leererFortschritt('test');
  f.versuche['1.Q01'] = [appVersuch('b', '2026-11-10T10:00:00Z', ['Apfel']), appVersuch('a', '2026-11-08T10:00:00Z', ['Banane'])];
  f.versuche['1.Q02'] = [appVersuch('c', '2026-11-08T10:00:00Z', [])];
  const st = K.themaStand(daten.themen[0], f);
  assert.deepStrictEqual([st.gesamt, st.beantwortet, st.richtig, st.falsch, st.naechste.id, st.fertig], [3, 1, 1, 0, '1.Q02', false]);
});

test('Ranking: Zahlen aus meta, kumuliert ersatzweise summiert, Haken als Schritt', () => {
  const d = { themen: [
    { rang: 2, titel: 'Zwei', stufe: 'B', meta: 'erwartet 1,7 von 40 Fragen · Trend fallend' },
    { rang: 1, titel: 'Eins', stufe: 'A', meta: 'erwartet 3,1 von 40 Fragen · 32 Altfragen · Trend steigend · kumuliert 8 %' },
    { rang: 3, titel: 'Drei', stufe: null, meta: '8 Fragen, 15 Nennungen' },
  ] };
  const f = K.leererFortschritt('test');
  K.schrittSetzen(f, 2, 'ranking', 'ja', '2026-11-28T10:00:00Z');
  const z = K.rankingZeilen(d, f);
  assert.deepStrictEqual(z.map(x => x.rang), [1, 2, 3]);
  assert.deepStrictEqual([z[0].erwartet, z[0].von, z[0].kumuliert, z[0].trend, z[0].abgehakt], [3.1, 40, 8, 'steigend', false]);
  assert.deepStrictEqual([z[1].erwartet, z[1].kumuliert, z[1].trend, z[1].abgehakt], [1.7, 12, 'fallend', true]);
  assert.deepStrictEqual([z[2].erwartet, z[2].von, z[2].kumuliert, z[2].trend, z[2].stufe], [null, null, null, null, null]);
});

test('Ranking-Haken: übersteht das Zusammenführen mit einem Stand ohne ihn, späteres Abwählen gewinnt', () => {
  const a = { fach: 'test', versuche: {}, schritte: { 4: { ranking: { wert: 'ja', zeit: '2026-11-28T10:00:00Z' } } } };
  const b = { fach: 'test', versuche: {}, schritte: { 4: { kern: { wert: 'ja', zeit: '2026-11-27T10:00:00Z' } } } };
  for (const g of [K.zusammenfuehren(a, b), K.zusammenfuehren(b, a)]) {
    assert.strictEqual(K.schrittWert(g, 4, 'ranking'), 'ja');
    assert.strictEqual(K.schrittWert(g, 4, 'kern'), 'ja');
  }
  const c = { fach: 'test', versuche: {}, schritte: { 4: { ranking: { wert: null, zeit: '2026-11-28T11:00:00Z' } } } };
  assert.strictEqual(K.schrittWert(K.zusammenfuehren(a, c), 4, 'ranking'), null);
  assert.strictEqual(K.schrittWert(K.zusammenfuehren(c, a), 4, 'ranking'), null);
});

test('Fächer: nach Klausurdatum je Semester, vergangene zuletzt', () => {
  assert.strictEqual(K.semesterVon('2027-02-12'), 'WiSe 26/27');
  assert.strictEqual(K.semesterVon('2027-07-02'), 'SoSe 27');
  assert.strictEqual(K.semesterVon('2026-12-01'), 'WiSe 26/27');
  assert.strictEqual(K.semesterVon('2000-03-01'), 'WiSe 99/00');
  const liste = [
    { name: 'Neuro', klausur: '2027-06-30' }, { name: 'Chir', klausur: '2027-06-28' },
    { name: 'MiBi', klausur: '2027-02-12' }, { name: 'Humgen', klausur: '2027-02-12' },
    { name: 'Alt', klausur: '2026-07-01' }, { name: 'Älter', klausur: '2026-02-01' },
  ];
  const g = K.faecherGruppen(liste, '2026-11-28');
  assert.deepStrictEqual(g.map(x => x.titel), ['WiSe 26/27', 'SoSe 27', 'Vorbei']);
  assert.deepStrictEqual(g.map(x => x.faecher.map(y => y.name)), [['Humgen', 'MiBi'], ['Chir', 'Neuro'], ['Alt', 'Älter']]);
  assert.deepStrictEqual(K.faecherGruppen(liste, '2027-02-12')[0].faecher.map(y => y.name), ['Humgen', 'MiBi']);
});

test('Hunt: Wochenmarken mit Lernstand, erledigte vergangene Wochen fallen weg, Unbekanntes wird übergangen', () => {
  const f = K.leererFortschritt('test');
  // Thema 2: die eine beantwortbare Frage beantworten, das Bruchstück zählt nicht mit
  const q2 = daten.themen.find(t => t.rang === 2).fragen.find(q => q.typ !== 'fragment');
  K.versuchBuchen(f, q2.id, { wahl: [q2.optionen[0].t] }, '2026-11-20T10:00:00Z', 'g');
  const plan = { wochen: [
    { fach: 'test', bis: '2026-11-22', themen: [2] },
    { fach: 'test', bis: '2026-11-22', themen: [1] },
    { fach: 'test', bis: '2026-12-06', themen: [2, 1, 99], extra: ['Probeklausur 1'] },
    { fach: 'fehlt', bis: '2026-12-06', themen: [1] },
  ], hinweise: { test: 'Marke am Sonntag' } };
  const g = K.huntWochen(plan, { test: { daten, fortschritt: f } }, '2026-11-28');
  assert.strictEqual(g.length, 1);
  assert.deepStrictEqual([g[0].name, g[0].hinweis], [daten.name, 'Marke am Sonntag']);
  assert.deepStrictEqual(g[0].wochen.map(w => [w.bis, w.ueberfaellig, w.erledigt]), [['2026-11-22', true, false], ['2026-12-06', false, false]]);
  assert.deepStrictEqual(g[0].wochen[1].themen.map(t => [t.rang, t.fertig]), [[2, true], [1, false]]);
  assert.deepStrictEqual(g[0].wochen[1].extra, ['Probeklausur 1']);
  assert.ok(g[0].wochen[1].themen.every(t => t.block === null));
});

test('Hunt: Fächer mit Blöcken tragen je Thema die Blocküberschrift, unbekannter Block heißt Weitere', () => {
  const t = (rang, block) => ({ rang, block, stufe: 'A', titel: `T${rang}`, fragen: [] });
  const d = { name: 'B', klausur: '2027-02-15', plan: 'block-stufe', bloecke: [{ nr: 1, titel: 'Leber' }, { nr: 2, titel: 'Niere' }],
    themen: [t(1, 1), t(2, 2), t(3, 9)] };
  const plan = { wochen: [{ fach: 'b', bis: '2026-12-20', themen: [1, 2, 3] }] };
  const g = K.huntWochen(plan, { b: { daten: d, fortschritt: K.leererFortschritt('b') } }, '2026-12-14');
  assert.deepStrictEqual(g[0].wochen[0].themen.map(x => x.block), ['Block 1 · Leber', 'Block 2 · Niere', 'Weitere']);
});

test('Lernwünsche: Zusammenführen je ID, gelöscht gewinnt immer, sonst später, beide Richtungen gleich', () => {
  const a = { format: 1, wuensche: {
    w1: { text: 'Pharma Antikoagulanzien', zeit: '2026-11-28T10:00:00Z' },
    w2: { text: 'EKG', zeit: '2026-11-28T10:00:00Z' },
  } };
  const b = { format: 1, wuensche: {
    w2: { text: 'EKG', zeit: '2026-11-28T10:00:00Z', geloescht: '2026-11-28T10:00:00Z' },
    w3: { text: 'Säure-Base', zeit: '2026-11-28T09:00:00Z' },
  } };
  const x = K.wuenscheZusammenfuehren(a, b);
  assert.deepStrictEqual(x, K.wuenscheZusammenfuehren(b, a));
  assert.deepStrictEqual(K.wuenscheListe(x).map(w => w.text), ['Säure-Base', 'Pharma Antikoagulanzien']);
  const spaeter = { wuensche: { w1: { text: 'Pharma Antikoagulanzien', zeit: '2026-11-28T11:00:00Z', geloescht: '2026-11-28T11:00:00Z' } } };
  assert.deepStrictEqual(K.wuenscheListe(K.wuenscheZusammenfuehren(x, spaeter)).map(w => w.text), ['Säure-Base']);
  assert.deepStrictEqual(K.wuenscheListe(K.wuenscheZusammenfuehren(null, K.leererHunt())), []);
  // Grabstein mit früherer Zeit (Uhr des zweiten Geräts geht nach) gewinnt trotzdem
  const frueh = { wuensche: { w3: { text: 'Säure-Base', zeit: '2026-11-28T08:00:00Z', geloescht: '2026-11-28T08:00:00Z' } } };
  assert.deepStrictEqual(K.wuenscheListe(K.wuenscheZusammenfuehren(x, frueh)), K.wuenscheListe(K.wuenscheZusammenfuehren(frueh, x)));
  assert.ok(!K.wuenscheListe(K.wuenscheZusammenfuehren(x, frueh)).some(w => w.text === 'Säure-Base'));
});

// ---------- Marathon ----------
for (const fall of lade('herkunft.json')) {
  test(`herkunft: ${fall.name}`, () => {
    assert.deepStrictEqual(K.herkunftSemester(fall.text), fall.werte);
  });
}

// Kleines Fach: zwei Themen, Herkunft gemischt, ein M2-Fall, ein Bruchstück, eine Frage ohne lesbare Herkunft
function marathonDaten() {
  const q = (id, herkunft, mal, extra = {}) => ({ id, nr: Number(id.split('Q')[1]), typ: 'positiv', mal, herkunft,
    stamm: id, optionen: [{ t: 'ja', richtig: true }, { t: 'nein', richtig: false }], ...extra });
  return { fach: 'm', plan: 'rang', themen: [
    { rang: 1, titel: 'Eins', fragen: [q('1.Q01', '19/20', 1), q('1.Q02', 'SS 26', 1), q('1.Q03', '', 1),
      q('1.Q04', 'SS 26', 1, { typ: 'fragment', optionen: [] }), q('1.M01', null, 0, { m2fall: true })] },
    { rang: 2, titel: 'Zwei', fragen: [q('2.Q01', 'SS 26, 25/26', 3), q('2.Q02', '25/26 (2×)', 2), q('2.Q03', 'SS 26', 1)] },
  ] };
}
const antwort = (id, zeit, wahl = ['ja']) => ({ id: `${id}@${zeit}`, zeit, wahl, unsicher: false, falsch: false, geloescht: null });

test('Marathon: jüngste Klausur zuerst, darin häufiger gefragte, dann Plan; ohne Herkunft am Ende; ohne M2-Fälle und Bruchstücke', () => {
  const m = K.marathon(marathonDaten(), K.leererFortschritt('m'));
  assert.deepStrictEqual(m.liste.map(x => x.frage.id), ['2.Q01', '1.Q02', '2.Q03', '2.Q02', '1.Q01', '1.Q03']);
  assert.deepStrictEqual([m.runde, m.gesamt, m.erledigt, m.ohneHerkunft], [1, 6, 0, 1]);
  assert.deepStrictEqual(m.offen.map(x => x.frage.id), m.liste.map(x => x.frage.id));
});

test('Marathon: Stelle aus dem Lernstand, auch Antworten aus dem Thema zählen, zurückgenommene nicht', () => {
  const f = K.leererFortschritt('m');
  f.versuche['2.Q01'] = [antwort('2.Q01', '2026-12-01T10:00:00Z')];
  f.versuche['2.Q02'] = [antwort('2.Q02', '2026-12-01T11:00:00Z', ['nein'])];
  f.versuche['1.Q02'] = [{ ...antwort('1.Q02', '2026-12-01T12:00:00Z'), geloescht: '2026-12-01T12:01:00Z' }];
  const m = K.marathon(marathonDaten(), f);
  assert.deepStrictEqual(m.offen.map(x => x.frage.id), ['1.Q02', '2.Q03', '1.Q01', '1.Q03']);
  assert.deepStrictEqual([m.runde, m.erledigt], [1, 2]);
});

test('Marathon: sind alle gekreuzt, beginnt Runde 2 ab der letzten ersten Antwort', () => {
  const f = K.leererFortschritt('m');
  const ids = ['2.Q01', '1.Q02', '2.Q03', '2.Q02', '1.Q01', '1.Q03'];
  ids.forEach((id, k) => { f.versuche[id] = [antwort(id, `2026-12-0${k + 1}T10:00:00Z`)]; });
  // 2.Q02 wurde nach dem Ende von Runde 1 noch einmal geübt (etwa in ✗): in Runde 2 schon gekreuzt
  f.versuche['2.Q02'].push(antwort('2.Q02', '2026-12-08T10:00:00Z'));
  const m = K.marathon(marathonDaten(), f);
  assert.deepStrictEqual([m.runde, m.erledigt], [2, 1]);
  assert.deepStrictEqual(m.offen.map(x => x.frage.id), ['2.Q01', '1.Q02', '2.Q03', '1.Q01', '1.Q03']);
});

test('Lerntag: endet um 4 Uhr Berliner Zeit, Winter und Sommer', () => {
  assert.strictEqual(K.lerntag('2026-12-07T02:59:00Z'), '2026-12-06');
  assert.strictEqual(K.lerntag('2026-12-07T03:00:00Z'), '2026-12-07');
  assert.strictEqual(K.lerntag('2026-07-01T01:59:00Z'), '2026-06-30');
  assert.strictEqual(K.lerntag('2026-07-01T02:00:00Z'), '2026-07-01');
});

test('Heute falsch: jede Frage mit falscher Antwort am Lerntag, auch später richtig; zurückgenommene und andere Tage nicht', () => {
  const f = K.leererFortschritt('m');
  // falsch, danach richtig: bleibt drin
  f.versuche['2.Q01'] = [antwort('2.Q01', '2026-12-06T09:00:00Z', ['nein']), antwort('2.Q01', '2026-12-06T10:00:00Z')];
  // Vortag, 23:30 in Berlin
  f.versuche['1.Q01'] = [antwort('1.Q01', '2026-12-05T22:30:00Z', ['nein'])];
  // 2:30 in Berlin nach Mitternacht: zählt noch zum Lerntag davor
  f.versuche['1.Q02'] = [antwort('1.Q02', '2026-12-07T01:30:00Z', ['nein'])];
  f.versuche['2.Q02'] = [{ ...antwort('2.Q02', '2026-12-06T08:00:00Z', ['nein']), geloescht: '2026-12-06T08:01:00Z' }];
  f.versuche['2.Q03'] = [antwort('2.Q03', '2026-12-06T11:00:00Z')];
  // M2-Fall: in den Sammlungen wie jede Frage
  f.versuche['1.M01'] = [antwort('1.M01', '2026-12-06T12:00:00Z', ['nein'])];
  const h = K.heuteFalsch(marathonDaten(), f, '2026-12-06');
  assert.deepStrictEqual(h.map(x => x.frage.id), ['2.Q01', '1.M01', '1.Q02']);
  assert.deepStrictEqual(h.map(x => x.zuletztFalsch), [false, true, true]);
  assert.deepStrictEqual(K.heuteFalsch(marathonDaten(), f, '2026-12-05').map(x => x.frage.id), ['1.Q01']);
});

test('Ringe: gekreuzt und richtig nach letzter Antwort, ohne M2-Fälle und Bruchstücke', () => {
  const f = K.leererFortschritt('m');
  f.versuche['2.Q01'] = [antwort('2.Q01', '2026-12-01T10:00:00Z')];
  f.versuche['2.Q02'] = [antwort('2.Q02', '2026-12-01T11:00:00Z'), antwort('2.Q02', '2026-12-01T12:00:00Z', ['nein'])];
  f.versuche['1.Q02'] = [{ ...antwort('1.Q02', '2026-12-01T12:00:00Z'), geloescht: '2026-12-01T12:01:00Z' }];
  f.versuche['1.M01'] = [antwort('1.M01', '2026-12-01T13:00:00Z')];
  assert.deepStrictEqual(K.ringe(marathonDaten(), f), { gesamt: 6, gekreuzt: 2, richtig: 1 });
});

// Alle echten Fragendateien, nur lokal: build/ liegt nicht im Repo. Jede Frage, die zählt, hat eine lesbare Herkunft
// oder wird gemeldet, und die Reihenfolge ist absteigend nach Semester und Häufigkeit
const BUILD = path.join(__dirname, '..', 'build');
const echte = fs.existsSync(BUILD) ? fs.readdirSync(BUILD).filter(n => /^fragen-.*\.json$/.test(n)) : [];
test('Marathon: echte Fragendateien', { skip: echte.length ? false : 'build/ fehlt' }, () => {
  for (const n of echte) {
    const d = JSON.parse(fs.readFileSync(path.join(BUILD, n), 'utf8'));
    const m = K.marathon(d, K.leererFortschritt(d.fach));
    const zaehlen = d.themen.flatMap(t => t.fragen).filter(K.zaehlt).length;
    assert.strictEqual(m.gesamt, zaehlen, n);
    const unlesbar = m.liste.filter(x => x.neueste === null).map(x => `${x.frage.id}: ${x.frage.herkunft}`);
    assert.deepStrictEqual(unlesbar, [], `${n}: Herkunft nicht lesbar`);
    // Jeder Teil der Herkunft ergibt genau ein Semester: nichts wird still überlesen
    for (const x of m.liste) {
      const teile = String(x.frage.herkunft).split(/[,;]/).length;
      assert.strictEqual(K.herkunftSemester(x.frage.herkunft).length, teile, `${n} ${x.frage.id}: ${x.frage.herkunft}`);
    }
    for (let k = 1; k < m.liste.length; k++) {
      const [a, b] = [m.liste[k - 1], m.liste[k]];
      assert.ok(a.neueste > b.neueste || (a.neueste === b.neueste && a.mal >= b.mal), `${n}: ${a.frage.id} vor ${b.frage.id}`);
    }
  }
});

// ---------- Probeklausur: Durchgänge ----------
// Zusammenführen gegen die gemeinsamen Vektoren, in beiden Richtungen gleich
// Optional versuche (liegen bei a) und geloescht: IDs, die danach einen Grabstein tragen müssen
for (const fall of lade('proben.json')) {
  test(`proben: ${fall.name}`, () => {
    const a = { proben: fall.a, versuche: fall.versuche || {} };
    for (const r of [K.zusammenfuehren(a, { proben: fall.b }), K.zusammenfuehren({ proben: fall.b }, a)]) {
      assert.deepStrictEqual(r.proben, fall.erwartet);
      const tot = Object.values(r.versuche).flat().filter(v => v.geloescht).map(v => v.id).sort();
      assert.deepStrictEqual(tot, fall.geloescht || []);
    }
  });
}

test('Probeklausur: zweite Abgabe erscheint nicht als frühere Probeklausur', () => {
  const fall = lade('proben.json').find(x => x.geloescht);
  const f = K.zusammenfuehren({ proben: fall.a, versuche: fall.versuche }, { proben: fall.b });
  assert.equal(K.probenRekonstruieren(daten, f).length, 0);
  // Gegenprobe: ohne doppelt hielte die Rekonstruktion die zweite Abgabe für eine frühere Probeklausur
  const [id, d] = Object.entries(f.proben)[0];
  assert.equal(K.probenRekonstruieren(daten, { ...f, proben: { [id]: { ...d, doppelt: undefined } } }).length, 1);
});

test('Probeklausur: Fassung vor 1.24 ohne proben löscht keinen Durchgang', () => {
  const f = K.leererFortschritt('test');
  const d = K.probeStarten(f, daten.probeklausuren[0], '2026-12-11T10:00:00.000Z', 'g1');
  const alt = { format: 1, fach: 'test', versuche: {}, schritte: {}, sterne: {}, md: { zeit: null, basis: {}, ueberschrieben: {} } };
  assert.ok(K.zusammenfuehren(alt, f).proben[d.id]);
  assert.ok(K.zusammenfuehren(f, alt).proben[d.id]);
});

test('Probeklausur: Abgabe bucht je Antwort einen Versuch, Ergebnis aus den Antworten, offen ohne Antwort', () => {
  const f = K.leererFortschritt('test');
  const d = K.probeStarten(f, daten.probeklausuren[0], '2026-12-11T10:00:00.000Z', 'g1');
  const richtig = ix.fragen.get('1.Q01').frage.optionen.find(o => o.richtig).t;
  const falsch = ix.fragen.get('1.Q02').frage.optionen.find(o => !o.richtig).t;
  K.probeAntwort(f, d.id, '1.Q01', [richtig], '2026-12-11T10:01:00.000Z');
  K.probeAntwort(f, d.id, '1.Q02', [falsch], '2026-12-11T10:02:00.000Z');
  K.probeFlagge(f, d.id, '1.Q02', 'orange', '2026-12-11T10:02:30.000Z');
  K.probeFlagge(f, d.id, '1.Q01', 'lila', '2026-12-11T10:02:40.000Z');
  assert.strictEqual(K.probeFlaggeVon(d, '1.Q02'), 'orange');
  assert.strictEqual(K.probeFlaggeVon(d, '1.Q01'), null);
  assert.deepStrictEqual(K.probenOffen(f).map(x => x.id), [d.id]);
  K.probeAbgeben(f, d.id, ix, '2026-12-11T10:03:00.000Z', 'g1');
  assert.deepStrictEqual(Object.keys(d.versuche).sort(), ['1.Q01', '1.Q02']);
  assert.deepStrictEqual(f.versuche['1.Q01'].map(v => v.quelle), ['probe']);
  const r = K.probeErgebnis(ix, d);
  assert.deepStrictEqual([r.gesamt, r.richtig, r.falsch, r.offen], [3, 1, 1, 1]);
  assert.deepStrictEqual(K.probenOffen(f), []);
  // Zweite Abgabe bucht nichts doppelt, die Abgabe übersteht das Zusammenführen mit dem Stand davor
  K.probeAbgeben(f, d.id, ix, '2026-12-11T10:04:00.000Z', 'g1');
  assert.strictEqual(f.versuche['1.Q01'].length, 1);
  // Gespeicherte Durchgänge werden nicht noch einmal rekonstruiert
  const v = K.probeVerzeichnis(daten, K.vervollstaendigen(f, 'test'));
  assert.deepStrictEqual(v.map(x => [x.id, !!x.rekonstruiert]), [[d.id, false]]);
});

// Versuche aus Probeklausuren vor 1.24: Rekonstruktion nur, wenn eindeutig
function probeVersuch(qid, geraet, zeit, wahl, quelle = 'probe') {
  return { id: `${geraet}:${zeit}:${qid}`, zeit, wahl, unsicher: false, falsch: false, quelle, geaendert: zeit, geloescht: null };
}
function mitZweiProben() {
  return { ...daten, probeklausuren: [daten.probeklausuren[0], { name: 'Probeklausur 2', minuten: 5, fragen: ['1.Q03', '2.Q03', '1.Q02'] }] };
}
test('Probeklausur: frühere Durchgänge nur, wenn sie sich eindeutig aus den Versuchen ergeben', () => {
  const d2 = mitZweiProben();
  // Erste Option als Antwort; Fragen ohne Optionen (offen, Bruchstück) bekommen einen beliebigen Text
  const opt = id => (ix.fragen.get(id).frage.optionen[0] || { t: 'frei' }).t;
  const f = K.leererFortschritt('test');
  const add = v => { const id = v.id.split(':').slice(-1)[0]; (f.versuche[id] = f.versuche[id] || []).push(v); };
  // Gerät a, 10:00: 1.Q01 und 2.Q01 nur in Probeklausur 1 → eindeutig, 1.Q02 fehlt (nicht beantwortet)
  add(probeVersuch('1.Q01', 'a', '2026-12-01T10:00:00.000Z', [opt('1.Q01')]));
  add(probeVersuch('2.Q01', 'a', '2026-12-01T10:00:00.001Z', [opt('2.Q01')]));
  // Gerät a, 12:00: nur 1.Q02, steht in beiden Probeklausuren → mehrdeutig, fällt weg
  add(probeVersuch('1.Q02', 'a', '2026-12-01T12:00:00.000Z', [opt('1.Q02')]));
  // Gerät b, 10:00 wie a, aber zurückgesetzt (Grabstein) → zählt trotzdem, eigener Durchgang
  add({ ...probeVersuch('1.Q01', 'b', '2026-12-01T10:00:00.000Z', [opt('1.Q01')]), geloescht: '2026-12-02T10:00:00.000Z' });
  // Gerät c: Fragen aus beiden Probeklausuren in einer Gruppe → fällt weg; Antwort aus der App zählt nie
  add(probeVersuch('1.Q01', 'c', '2026-12-03T10:00:00.000Z', [opt('1.Q01')]));
  add(probeVersuch('1.Q03', 'c', '2026-12-03T10:00:00.000Z', [opt('1.Q03')]));
  add(probeVersuch('2.Q03', 'c', '2026-12-05T10:00:00.000Z', [opt('2.Q03')], 'app'));
  const v = K.probeVerzeichnis(d2, K.vervollstaendigen(f, 'test'));
  assert.deepStrictEqual(v.map(x => [x.name, x.abgegeben, Object.keys(x.antworten).sort()]), [
    ['Probeklausur 1', '2026-12-01T10:00:00.001Z', ['1.Q01', '2.Q01']],
    ['Probeklausur 1', '2026-12-01T10:00:00.000Z', ['1.Q01']],
  ]);
  assert.ok(v.every(x => x.rekonstruiert && x.fragen.length === 3));
  // Eine Minute Lücke trennt zwei Durchgänge desselben Geräts
  const g = K.leererFortschritt('test');
  g.versuche['1.Q01'] = [probeVersuch('1.Q01', 'a', '2026-12-01T10:00:00.000Z', [opt('1.Q01')]), probeVersuch('1.Q01', 'a', '2026-12-01T10:01:00.001Z', [opt('1.Q01')])];
  assert.strictEqual(K.probeVerzeichnis(d2, g).length, 2);
  // Dieselbe Frage zweimal binnen einer Minute: keine eindeutige Abgabe
  g.versuche['1.Q01'][1].zeit = '2026-12-01T10:00:30.000Z';
  assert.strictEqual(K.probeVerzeichnis(d2, g).length, 0);
});

// ---------- Lernwünsche: gekürzte Fassung aus dem Werkzeug ----------
// aendern rechnet werkzeug/kern.py (wunsch_aendern); hier: die Fassung nachher gewinnt gegen vorher, in beiden Richtungen
const W = lade('wuensche.json');
for (const fall of W.aendern) {
  test(`wünsche ändern: ${fall.name}`, () => {
    for (const x of [K.wuenscheZusammenfuehren(fall.vorher, fall.nachher), K.wuenscheZusammenfuehren(fall.nachher, fall.vorher)]) {
      assert.deepStrictEqual(x.wuensche[fall.id], fall.nachher.wuensche[fall.id]);
    }
  });
}
for (const fall of W.zusammenfuehren) {
  test(`wünsche zusammenführen: ${fall.name}`, () => {
    for (const x of [K.wuenscheZusammenfuehren(fall.a, fall.b), K.wuenscheZusammenfuehren(fall.b, fall.a)]) {
      assert.deepStrictEqual(K.wuenscheListe(x).map(w => w.text), fall.liste);
    }
  });
}
