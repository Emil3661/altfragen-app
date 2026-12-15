"""Zieht die Drive-Dateien der Altfragen-App vom Projekt JARVIS in das eigene Projekt Altfragen um.

Mit drive.file sieht jedes Projekt nur Dateien, die es selbst angelegt hat. Deshalb liest das Skript alles mit dem
alten Zugang (JARVIS), sichert es lokal mit unveränderten Bytes und legt es mit dem neuen Zugang (Projekt Altfragen)
neu an: gleiche Namen, Rollen und Inhalte in einem neuen Ordner "Altfragen-App" unter 01 Studium/Organisation, dazu
die Konfiguration mit den neuen IDs. Der alte Ordner heißt danach "Altfragen-App alt", gelöscht wird nichts.

Wiederholbar und abbruchfest: Ein weiterer Lauf findet, was schon im neuen Projekt liegt (Rolle und Fach), legt nichts
doppelt an und mischt Lernstand und Lernwünsche, die noch über die alte Fassung der App kamen, nach den Regeln der App
hinein (nachziehen), nie überschreibend. Fragen und Plan tragen im neuen Projekt die Marke umzugMd5 (Prüfsumme beim
Schreiben durch den Umzug): Unverändert folgen sie ihrer Quelle, im neuen Projekt neu veröffentlicht bleiben sie.

Aufruf:
  python umzug.py               Trockenlauf: liest beide Projekte, zeigt, was geschähe, schreibt nichts
  python umzug.py --ausfuehren  sichern, umziehen, mit dem neuen Zugang prüfen

Erwartet: Zugang JARVIS wie im Skill aufgaben, für das Projekt Altfragen altfragen_client.json und den Schlüssel aus
'veroeffentlichen.py anmelden'. Raus: Tabelle auf der Konsole, Exit 1 bei Fehler oder Abweichung.
Schreibweisen: {k: w for k, w in d.items() if ..} baut ein Dictionary, sorted(.., key=lambda s: ..) sortiert nach dem
Ausdruck hinter lambda.
"""
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kern
import veroeffentlichen as v

# Sicherung neben den übrigen im Vault, je Lauf ein eigener Ordner
SICHERUNG = v.VAULT / ".backup"
ALT_NAME = "Altfragen-App alt"
ORDNER_MIME = "application/vnd.google-apps.folder"
ROLLEN = ("ordner", "config", "hunt", "plan", "fragen", "fortschritt", "lernskript")
# Was umzieht, in dieser Reihenfolge; die Konfiguration kommt zuletzt, damit sie nur auf vorhandene Dateien zeigt
UMZIEHEN = ("hunt", "plan", "fragen", "fortschritt")
# Diese Dateien schreibt die App; liegen sie schon im neuen Projekt, wird der alte Stand hineingemischt
GEMISCHT = ("hunt", "fortschritt")
# appProperties-Schlüssel an Fragen und Plan: Prüfsumme, mit der der Umzug die Datei zuletzt geschrieben hat
MARKE = "umzugMd5"
LEERER_HUNT = json.dumps({"format": 1, "wuensche": {}}).encode("utf-8")


def md5(inhalt: bytes) -> str:
    """Prüfsumme wie Drive sie als md5Checksum meldet."""
    return hashlib.md5(inhalt).hexdigest()


def herunterladen(datei_id: str, zugang: v.Zugang) -> bytes:
    """Inhalt einer Datei, so wie er auf Drive liegt. Fehler (Drive 404), wenn der Zugang sie nicht lesen kann."""
    return v.anfrage("GET", f"{v.API}/files/{datei_id}?alt=media", zugang=zugang, roh=True)


def bestand(zugang: v.Zugang, laden: tuple) -> dict:
    """Alle App-Dateien, die ein Zugang sieht. Rein: Zugang, Rollen, deren Inhalt geladen wird.
    Raus: {(rolle, fach): {"meta": Drive-Metadaten, "inhalt": Bytes oder None}}, fach '' bei Dateien ohne Fach.
    Fehler bei mehr als einer Datei je Rolle und Fach: Welche gilt, muss jemand von Hand klären."""
    aus = {}
    for rolle in ROLLEN:
        for d in v.finden(rolle, zugang=zugang):
            schluessel = (rolle, (d.get("appProperties") or {}).get("fach", ""))
            if schluessel in aus:
                raise v.Fehler(f"{zugang.name}: mehr als eine Datei {rolle} {schluessel[1]} "
                               f"({aus[schluessel]['meta']['id']}, {d['id']}), von Hand klären")
            aus[schluessel] = {"meta": d, "inhalt": None}
    for (rolle, _), e in aus.items():
        if rolle in laden:
            e["inhalt"] = herunterladen(e["meta"]["id"], zugang)
    return aus


def json_aus(inhalt: bytes, was: str) -> dict:
    """Bytes als JSON-Objekt; eine leere Datei gilt als leerer Stand {}. Fehler, wenn es kein JSON-Objekt ist."""
    if not inhalt.strip():
        return {}
    try:
        daten = json.loads(inhalt)
    except ValueError as e:
        raise v.Fehler(f"{was} ist kein gültiges JSON: {e}") from e
    if not isinstance(daten, dict):
        raise v.Fehler(f"{was} ist kein JSON-Objekt")
    return daten


def mischen(rolle: str, neu: dict, alt: dict) -> dict:
    """Stand im neuen Projekt mit dem alten vereinigt, nach den Regeln der App: kern.zusammenfuehren für den
    Lernstand, kern.wuensche_zusammenfuehren für die Lernwünsche. Bei Gleichstand gewinnt der neue. Raus: neuer Stand."""
    if rolle == "fortschritt":
        return kern.zusammenfuehren(neu, alt)
    return kern.wuensche_zusammenfuehren(neu, alt)


def enthalten(rolle: str, neu: dict, alt: dict) -> bool:
    """Steckt der alte Stand ganz im neuen? Ja, wenn Mischen den neuen nicht verändert: Jeder Versuch mit seiner
    letzten Änderung und Löschung, jeder Stern, jeder Durchgang, jeder Lernwunsch ist schon da.

    Verglichen wird in einer festen Form (kanon = Stand mit sich selbst gemischt): Ein Durchgang, der nur auf einer
    Seite steht, kommt beim Mischen unverändert durch, einer auf beiden Seiten in der Form von kern._durchgang_mischen.
    Das Feld fach bleibt außen vor, weil ein Stand ohne fach es beim Mischen vom anderen übernimmt."""
    def kanon(d):
        d = {k: w for k, w in d.items() if k != "fach"}
        return mischen(rolle, d, d)
    return kanon(mischen(rolle, neu, alt)) == kanon(mischen(rolle, neu, {}))


def anzahl(rolle: str, stand: dict) -> int:
    """Versuche (gelöschte eingeschlossen) eines Lernstands oder Einträge einer hunt.json."""
    if rolle == "hunt":
        return len(stand.get("wuensche") or {})
    return sum(len(vs) for vs in (stand.get("versuche") or {}).values() if isinstance(vs, list))


def einheit(rolle: str) -> str:
    return "Lernwünsche" if rolle == "hunt" else "Versuche"


def sichern(wurzel: Path, alt: dict, neu: dict) -> Path:
    """Ausgangszustand lokal sichern, bevor etwas geschrieben wird.

    Rein: Wurzel (.backup), Bestand alt und neu. Raus: neuer Ordner "Altfragen-App vor Umzug <JJJJ-MM-TT_HHMM>" mit jeder
    alten Datei unter ihrem Drive-Namen, Bytes unverändert, im Unterordner neu die schon geladenen Dateien des neuen
    Projekts, dazu umzug.json mit IDs und Prüfsummen. Ein vorhandener Ordner wird nie angefasst (Zusatz -2, -3 …).
    Fehler, wenn eine Prüfsumme nicht zu Drive passt oder die Platte nicht schreibt."""
    stempel = datetime.now().strftime("%Y-%m-%d_%H%M")
    ziel, n = wurzel / f"Altfragen-App vor Umzug {stempel}", 2
    while ziel.exists():
        ziel, n = wurzel / f"Altfragen-App vor Umzug {stempel}-{n}", n + 1
    ziel.mkdir(parents=True)
    verzeichnis = {"zeit": datetime.now().astimezone().isoformat(timespec="seconds"), "alt": [], "neu": []}
    for teil, best in (("alt", alt), ("neu", neu)):
        ordner = ziel if teil == "alt" else ziel / "neu"
        for (rolle, fach), e in sorted(best.items()):
            m = e["meta"]
            eintrag = {"rolle": rolle, "fach": fach, "id": m["id"], "name": m["name"],
                       "md5Checksum": m.get("md5Checksum"), "modifiedTime": m.get("modifiedTime")}
            if e["inhalt"] is not None:
                if m.get("md5Checksum") and m["md5Checksum"] != md5(e["inhalt"]):
                    raise v.Fehler(f"{m['name']}: geladener Inhalt passt nicht zur Prüfsumme auf Drive")
                # Zeichen, die Windows in Dateinamen verbietet, werden zu _; heißen zwei gleich, kommt die ID davor
                name = "".join("_" if z in '<>:"/\\|?*' else z for z in m["name"])
                pfad = ordner / name
                if pfad.exists():
                    pfad = ordner / f"{m['id']} {name}"
                ordner.mkdir(exist_ok=True)
                pfad.write_bytes(e["inhalt"])
                if pfad.read_bytes() != e["inhalt"]:
                    raise v.Fehler(f"Sicherung: {pfad} weicht nach dem Schreiben ab")
                eintrag["datei"] = str(pfad.relative_to(ziel))
            verzeichnis[teil].append(eintrag)
    (ziel / "umzug.json").write_text(json.dumps(verzeichnis, ensure_ascii=False, indent=1), encoding="utf-8")
    return ziel


def umziehen(alt: v.Zugang, neu: v.Zugang | None, sicherung: Path, plan_quelle: Path, ausfuehren: bool) -> int:
    """Der ganze Umzug, im Trockenlauf ohne einen schreibenden Aufruf.

    Rein: alter und neuer Zugang (neu None = noch keine Anmeldung, nur im Trockenlauf erlaubt), Wurzel der Sicherung,
    lokale plan.json (wird genommen, wenn vorhanden, sonst der Plan aus dem alten Projekt), ausfuehren.
    Raus: Tabelle auf der Konsole, 0 = alles umgezogen und geprüft, 1 = Abweichung bei der Prüfung.
    Fehler vor dem ersten Schreiben, wenn der alte Bestand unvollständig oder kaputt ist; bricht ein Lauf mittendrin ab
    (Netz, Drive), setzt der nächste fort."""
    zeilen = {}

    def zeile(s, datei, umzug):
        zeilen[s] = {"datei": datei, "umzug": umzug, "pruefung": "", "fehler": False}

    # Alten Bestand ganz lesen und prüfen, bevor irgendetwas geschrieben wird
    a = bestand(alt, ROLLEN[1:])
    if not any(r == "fragen" for r, _ in a):
        raise v.Fehler(f"{alt.name} sieht keine Fragendateien, nichts umzuziehen")
    for (rolle, _), e in a.items():
        if rolle in ("config", "hunt", "plan", "fragen", "fortschritt"):
            json_aus(e["inhalt"], f"{alt.name} {e['meta']['name']}")
    alt_konfig = json_aus(a[("config", "")]["inhalt"], "alte Konfiguration") if ("config", "") in a else {}
    alte_eintraege = [e for e in alt_konfig.get("faecher") or [] if isinstance(e, dict) and e.get("id")]
    # Jede ID der alten Konfiguration muss eine gefundene Datei sein, sonst fehlt etwas im Bestand
    alte_ids = {e["meta"]["id"] for e in a.values()}
    genannt = [e.get(k) for e in alte_eintraege for k in ("fragen", "fortschritt", "lernskript")]
    fremd = [i for i in genannt + [alt_konfig.get("hunt"), alt_konfig.get("plan")] if i and i not in alte_ids]
    if fremd:
        raise v.Fehler("alte Konfiguration nennt Dateien, die JARVIS nicht findet: " + ", ".join(fremd))

    # Quellen je (Rolle, Fach): Name, Inhalt, Art, appProperties. plan.json aus app_quellen geht vor dem alten Plan
    quellen = {}
    for (rolle, fach), e in a.items():
        if rolle in UMZIEHEN:
            m = e["meta"]
            quellen[(rolle, fach)] = {"name": m["name"], "inhalt": e["inhalt"],
                                      "mime": m.get("mimeType") or "application/json",
                                      "eigenschaften": dict(m.get("appProperties") or {"altfragenApp": rolle})}
    if plan_quelle.is_file():
        quellen[("plan", "")] = {"name": "plan.json", "inhalt": v.plan_lesen(plan_quelle), "mime": "application/json",
                                 "eigenschaften": {"altfragenApp": "plan"}}
    if ("hunt", "") not in quellen:
        quellen[("hunt", "")] = {"name": "hunt.json", "inhalt": LEERER_HUNT, "mime": "application/json",
                                 "eigenschaften": {"altfragenApp": "hunt"}}
    reihe = sorted(quellen, key=lambda s: (UMZIEHEN.index(s[0]), s[1]))

    # Neuen Bestand lesen. Ohne neuen Zugang (vor der Anmeldung) zeigt der Trockenlauf nur, was angelegt würde
    if neu is None:
        if ausfuehren:
            raise v.Fehler("kein Zugang zum Projekt Altfragen: altfragen_client.json ablegen, "
                           "dann 'veroeffentlichen.py anmelden'")
        n = {}
    else:
        n = bestand(neu, ("config",) + GEMISCHT)
        if alte_ids & {e["meta"]["id"] for e in n.values()}:
            raise v.Fehler("der neue Zugang sieht Dateien des alten Projekts, altfragen_client.json ist vermutlich "
                           "der Client von JARVIS")
        for (rolle, _), e in n.items():
            if rolle in ("config",) + GEMISCHT:
                json_aus(e["inhalt"], f"{neu.name} {e['meta']['name']}")

    ablage = sichern(sicherung, a, n) if ausfuehren else None

    # Alten Ordner zuerst umbenennen, damit der neue denselben Namen tragen kann, ohne dass zwei gleich heißen.
    # Die alte App findet ihre Dateien weiter, sie sucht nach appProperties, nicht nach dem Namen
    ao = a.get(("ordner", ""))
    if ao is None:
        zeile(("ordner", "alt"), "Ordner alt", "keiner gefunden")
    elif ao["meta"]["name"] == ALT_NAME:
        zeile(("ordner", "alt"), ALT_NAME, "heißt schon so")
    else:
        if ausfuehren:
            v.anfrage("PATCH", f"{v.API}/files/{ao['meta']['id']}?fields=id,name",
                      json.dumps({"name": ALT_NAME}).encode("utf-8"), "application/json", zugang=alt)
        zeile(("ordner", "alt"), ao["meta"]["name"], f"{'umbenannt' if ausfuehren else 'umbenennen'} in {ALT_NAME}")

    # Neuer Ordner unter 01 Studium/Organisation, beim Fortsetzen der schon angelegte
    no = n.get(("ordner", ""))
    if no:
        ordner_id = no["meta"]["id"]
        zeile(("ordner", "neu"), f"{v.ORDNER_NAME} (neu)", "vorhanden")
    else:
        ordner_id = None
        if ausfuehren:
            meta = {"name": v.ORDNER_NAME, "mimeType": ORDNER_MIME, "parents": [v.ORGANISATION],
                    "appProperties": {"altfragenApp": "ordner"}}
            ordner_id = v.anfrage("POST", f"{v.API}/files?fields=id", json.dumps(meta).encode("utf-8"),
                                  "application/json", zugang=neu)["id"]
        zeile(("ordner", "neu"), f"{v.ORDNER_NAME} (neu)", "angelegt" if ausfuehren else "anlegen")

    # Dateien: fehlende anlegen, vorhandene Lernstände und Lernwünsche mischen, Fragen und Plan nach der Marke.
    # ids = neue Datei-ID je (Rolle, Fach), im Trockenlauf mit Platzhalter für noch nicht angelegte;
    # geschrieben = Fragen und Plan, die dieser Lauf geschrieben hat, sie müssen bei der Prüfung byte-gleich sein
    ids, geschrieben = {}, set()
    for s in reihe:
        q, da, rolle = quellen[s], n.get(s), s[0]
        if da is None:
            if ausfuehren:
                eigenschaften = q["eigenschaften"] if rolle in GEMISCHT else {**q["eigenschaften"], MARKE: md5(q["inhalt"])}
                neu_meta = v.anlegen(q["name"], q["inhalt"], q["mime"], [ordner_id], eigenschaften, zugang=neu)
                if neu_meta.get("md5Checksum") != md5(q["inhalt"]):
                    raise v.Fehler(f"{q['name']}: Prüfsumme nach dem Anlegen weicht ab, Datei {neu_meta['id']} prüfen")
                ids[s] = neu_meta["id"]
                geschrieben.add(s)
            else:
                ids[s] = "<neu>"
            zeile(s, q["name"], "angelegt" if ausfuehren else "anlegen")
            continue
        ids[s] = da["meta"]["id"]
        if rolle in GEMISCHT:
            ist = json_aus(da["inhalt"], f"{neu.name} {q['name']}")
            alt_stand = json_aus(q["inhalt"], f"{alt.name} {q['name']}")
            if enthalten(rolle, ist, alt_stand):
                zeile(s, q["name"], "vorhanden, nichts nachzuziehen")
                continue
            if ausfuehren:
                # Direkt vor dem Schreiben frisch lesen und neu mischen: Was ein Gerät mit der neuen Fassung seit dem
                # ersten Lesen hochgeladen hat, wird so nicht überschrieben
                ist = json_aus(herunterladen(ids[s], neu), f"{neu.name} {q['name']}")
                gemischt = mischen(rolle, ist, alt_stand)
                inhalt = json.dumps(gemischt, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                v.ersetzen(ids[s], inhalt, "application/json", zugang=neu)
            else:
                gemischt = mischen(rolle, ist, alt_stand)
            plus = anzahl(rolle, gemischt) - anzahl(rolle, ist)
            zeile(s, q["name"], f"{'nachgezogen' if ausfuehren else 'nachziehen'}, +{plus} {einheit(rolle)}")
            continue
        # Fragen und Plan: Weicht die Prüfsumme von der Marke ab, wurde die Datei im neuen Projekt neu veröffentlicht
        # und bleibt. Sonst hat sich die Quelle seit dem Umzug geändert (Veröffentlichung über JARVIS, neue plan.json):
        # Inhalt und Marke in einem Schritt ersetzen
        ist_md5 = da["meta"].get("md5Checksum")
        if ist_md5 == md5(q["inhalt"]):
            zeile(s, q["name"], "vorhanden, gleich")
        elif (da["meta"].get("appProperties") or {}).get(MARKE) != ist_md5:
            zeile(s, q["name"], "vorhanden, im neuen Projekt neuer, bleibt")
        else:
            if ausfuehren:
                url = f"{v.UPLOAD}/files/{ids[s]}?uploadType=multipart&fields=id,md5Checksum"
                koerper = v.mehrteilig({"appProperties": {MARKE: md5(q["inhalt"])}}, q["inhalt"], q["mime"])
                neu_meta = v.anfrage("PATCH", url, *koerper, zugang=neu)
                if neu_meta.get("md5Checksum") != md5(q["inhalt"]):
                    raise v.Fehler(f"{q['name']}: Prüfsumme nach dem Ersetzen weicht ab, Datei {ids[s]} prüfen")
                geschrieben.add(s)
            zeile(s, q["name"], f"Quelle neuer, {'ersetzt' if ausfuehren else 'ersetzen'}")

    # Was seit dem Umzug nur im neuen Projekt veröffentlicht wurde, gehört mit in die Konfiguration
    for s, e in n.items():
        if s[0] in UMZIEHEN and s not in ids:
            ids[s] = e["meta"]["id"]
    # Lernskripte nutzt die App nicht mehr ("lernskript": null), sie bleiben im alten Projekt und in der Sicherung
    for (rolle, fach), e in a.items():
        if rolle == "lernskript":
            zeile((rolle, fach), e["meta"]["name"], "nur gesichert, App nutzt es nicht")

    # Konfiguration zuletzt, mit den neuen IDs; Fächer der alten, die nicht mehr in faecher.py stehen, bleiben drin
    fragen = {f: i for (r, f), i in ids.items() if r == "fragen"}
    fortschritt = {f: i for (r, f), i in ids.items() if r == "fortschritt"}
    weitere = {e["id"]: e.get("name") or e["id"] for e in alte_eintraege}
    konfig = v.konfig_inhalt(fragen, fortschritt, ids[("hunt", "")], ids.get(("plan", "")), weitere)
    nk = n.get(("config", ""))
    konfig_id = nk["meta"]["id"] if nk else None
    if nk and nk["inhalt"] == konfig:
        zeile(("config", ""), "altfragen-app.json", "vorhanden, gleich")
    elif nk:
        if ausfuehren:
            v.ersetzen(konfig_id, konfig, "application/json", zugang=neu)
        zeile(("config", ""), "altfragen-app.json", "ersetzt" if ausfuehren else "ersetzen")
    else:
        if ausfuehren:
            konfig_id = v.anlegen("altfragen-app.json", konfig, "application/json", [ordner_id],
                                  {"altfragenApp": "config"}, zugang=neu)["id"]
        zeile(("config", ""), "altfragen-app.json", "angelegt" if ausfuehren else "anlegen")

    # Prüfen mit dem neuen Zugang; im Trockenlauf nur, wenn schon alles im neuen Projekt liegt
    if neu is not None and konfig_id and "<neu>" not in ids.values():
        soll_faecher = {e["id"] for e in alte_eintraege} | {f for f in fragen if f in v.FAECHER}
        pruefen(neu, quellen, ids, geschrieben, konfig_id, soll_faecher, zeilen)

    ausgeben(zeilen)
    fehler = any(z["fehler"] for z in zeilen.values())
    if not ausfuehren:
        print("Trockenlauf, nichts geschrieben." + ("" if neu else " Projekt Altfragen ohne Zugang, als leer angenommen.")
              + " Ausführen: python werkzeug/umzug.py --ausfuehren")
    else:
        print(f"Sicherung: {ablage}")
    if fehler:
        print("Abweichung, siehe Spalte Prüfung. Nochmal mit --ausfuehren setzt fort und zieht nach.")
    return 1 if fehler else 0


def pruefen(neu: v.Zugang, quellen: dict, ids: dict, geschrieben: set, konfig_id: str, soll_faecher: set,
            zeilen: dict) -> None:
    """Liest jede umgezogene Datei mit dem neuen Zugang über ihre ID nach und trägt das Ergebnis in zeilen ein.

    Fragen und Plan: Bytes gleich der Quelle. Abweichen darf nur eine Datei, die dieser Lauf nicht geschrieben hat und
    deren Prüfsumme nicht mehr zur Marke passt: Sie wurde im neuen Projekt neu veröffentlicht (veroeffentlichen.py).
    Lernstand und Lernwünsche: Der alte Stand steckt ganz im neuen (enthalten).
    Konfiguration: nennt jedes Fach aus soll_faecher mit den neuen IDs, dazu Hunt und Plan.
    Zuletzt die Suche nach Doppeln je Rolle und Fach. Raus: nichts; eine Abweichung setzt fehler in ihrer Zeile."""
    def setzen(s, text, fehler=False):
        zeilen[s]["pruefung"] = text
        zeilen[s]["fehler"] = zeilen[s]["fehler"] or fehler

    for s, q in quellen.items():
        rolle = s[0]
        try:
            ist = herunterladen(ids[s], neu)
        except v.Fehler as e:
            setzen(s, f"nicht lesbar: {e}", True)
            continue
        if ist == q["inhalt"]:
            setzen(s, "gleich")
        elif rolle in GEMISCHT:
            alt_stand = json_aus(q["inhalt"], q["name"])
            try:
                gut = enthalten(rolle, json_aus(ist, q["name"]), alt_stand)
            except v.Fehler as e:
                setzen(s, str(e), True)
                continue
            if gut:
                setzen(s, f"enthält alle {anzahl(rolle, alt_stand)} alten {einheit(rolle)}")
            else:
                setzen(s, "alter Stand fehlt teilweise", True)
        elif s in geschrieben:
            setzen(s, "Bytes weichen ab", True)
        else:
            # Nicht in diesem Lauf geschrieben und anders: in Ordnung nur, wenn im neuen Projekt neu veröffentlicht
            m = v.anfrage("GET", f"{v.API}/files/{ids[s]}?fields=appProperties", zugang=neu)
            if (m.get("appProperties") or {}).get(MARKE) != md5(ist):
                setzen(s, "im neuen Projekt neuer veröffentlicht")
            else:
                setzen(s, "Quelle neuer, noch nicht übernommen", True)

    # Konfiguration: jedes Fach mit Fragen und Fortschritt aus ids, Hunt und Plan ebenso
    try:
        k = json_aus(herunterladen(konfig_id, neu), "Konfiguration")
    except v.Fehler as e:
        setzen(("config", ""), f"nicht lesbar: {e}", True)
        k = None
    if k is not None:
        eintraege = {e.get("id"): e for e in k.get("faecher") or [] if isinstance(e, dict)}
        falsch = sorted(f for f in soll_faecher if f not in eintraege
                        or eintraege[f].get("fragen") != ids.get(("fragen", f))
                        or eintraege[f].get("fortschritt") != ids.get(("fortschritt", f)))
        if k.get("hunt") != ids.get(("hunt", "")):
            falsch.append("hunt")
        if k.get("plan") != ids.get(("plan", "")):
            falsch.append("plan")
        if falsch:
            setzen(("config", ""), "fehlt oder falsche ID: " + ", ".join(falsch), True)
        else:
            setzen(("config", ""), f"nennt alle {len(soll_faecher)} Fächer")

    # Doppel: Eine verzögerte Suche kann Dateien nur verbergen, nie verdoppeln, deshalb ist dieser Befund verlässlich
    try:
        bestand(neu, ())
    except v.Fehler as e:
        setzen(("ordner", "neu"), str(e), True)


def ausgeben(zeilen: dict) -> None:
    """Tabelle mit den Spalten Datei, Umzug, Prüfung; Abweichungen tragen ein ! am Zeilenanfang."""
    breite = [max([len(k)] + [len(z[f]) for z in zeilen.values()]) for k, f in (("Datei", "datei"), ("Umzug", "umzug"))]
    print(f"  {'Datei':{breite[0]}}  {'Umzug':{breite[1]}}  Prüfung")
    for z in zeilen.values():
        print(f"{'!' if z['fehler'] else ' '} {z['datei']:{breite[0]}}  {z['umzug']:{breite[1]}}  {z['pruefung']}")


def main() -> None:
    # Umgeleitet (aus dem Chat) schreibt Windows sonst cp1252 und bricht bei Zeichen wie → ab
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:] not in ([], ["--ausfuehren"]):
        print(__doc__)
        sys.exit(1)
    # Neuer Zugang nur, wenn Client und Schlüssel liegen; sonst bleibt nur der Trockenlauf
    neu = v.ALTFRAGEN if v.ALTFRAGEN_CLIENT.exists() and v.ALTFRAGEN_TOKEN.exists() else None
    try:
        code = umziehen(v.JARVIS, neu, SICHERUNG, v.PLAN_QUELLE, sys.argv[1:] == ["--ausfuehren"])
    except (v.Fehler, v.aufgaben.AufgabenFehler, OSError) as e:
        # OSError umfasst Netzfehler (URLError, Zeitüberschreitung) und Schreibfehler der Sicherung
        print("Fehler:", e, file=sys.stderr)
        print("Nochmal starten setzt fort, ohne Doppel anzulegen.", file=sys.stderr)
        sys.exit(1)
    sys.exit(code)


if __name__ == "__main__":
    main()
