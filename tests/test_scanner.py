"""Server-Tests für den Kartenscanner (Version 511): Name, Set, Sammlernummer und Künstler aus den Zeilen der Texterkennung.
Die Zeilen stammen aus der Texterkennung echter Handyfotos, mit ihren typischen Lesefehlern.

Aufruf: python tests/test_scanner.py   (ohne Testserver, mit eigener Testdatenbank)
"""
import json, os, subprocess, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, H); sys.path.insert(0, os.path.join(H, "..", "server"))
from ot_lib import Check
import commander_db as M

ck = Check("Scanner")
tmp = tempfile.mkdtemp(prefix="cdbscan-")
subprocess.run([sys.executable, os.path.join(H, "make_test_db.py"), os.path.join(tmp, "cards.db")], check=True, stdout=subprocess.DEVNULL)
M.DB, M.DATA_DIR = os.path.join(tmp, "cards.db"), tmp
M.fetch = lambda *a, **k: (_ for _ in ()).throw(OSError("kein Netz im Test"))
con = M.db()
M.collection_table(con); M.alias_table(con)
sp = [r[1] for r in con.execute("PRAGMA table_info(cards)")]
for n in ("Abundance", "Silence", "Turn // Burn", "Emiel the Blessed", "Gideon's Triumph", "Dark Ritual", "Kiora, Sovereign of the Deep", "Jade Monolith", "Requiem Monolith", "Storm, Force of Nature", "Force of Nature"):
    w = {"oracle_id": "scan-" + n, "name": n, "type_line": "Instant", "oracle_text": "", "color_identity": "", "commander_legal": 1, "cmc": 1}
    con.execute(f"INSERT INTO cards({','.join(k for k in w if k in sp)}) VALUES({','.join('?' for k in w if k in sp)})", [v for k, v in w.items() if k in sp])
for n, s, sn, nr, art in (("Abundance", "CMM", "Commander Masters", "884", "Rebecca Guay"), ("Abundance", "CMM", "Commander Masters", "270", "Rebecca Guay"),
                          ("Abundance", "C17", "Commander 2017", "141", "Rebecca Guay"), ("Silence", "SLD", "Secret Lair Drop", "2779", "Mila Pesic"),
                          ("Silence", "M14", "Magic 2014", "35", "Wayne Reynolds"), ("Emiel the Blessed", "SLD", "Secret Lair Drop", "2780", "Justyna Dura"),
                          ("Dark Ritual", "SLD", "Secret Lair Drop", "2020", "Dan Frazier"), ("Gideon's Triumph", "WAR", "War of the Spark", "15", "Kieran Yanner"),
                          ("Kiora, Sovereign of the Deep", "MAT", "The Aftermath", "35", "Chris Rallis"), ("Kiora, Sovereign of the Deep", "MAT", "The Aftermath", "85", "Chris Rallis"),
                          ("Jade Monolith", "LEA", "Alpha", "249", "Anson Maddocks"), ("Requiem Monolith", "EOE", "Edge of Eternities", "113", "Lie Setiawan"),
                          ("Storm, Force of Nature", "SLD", "Secret Lair Drop", "1742", "Magali Villeneuve"), ("Force of Nature", "LEA", "Alpha", "196", "Douglas Shuler")):
    con.execute("INSERT OR REPLACE INTO prints(set_code, number, name, set_name, artist, released, image) VALUES(?,?,?,?,?,?,?)", (s, nr, n, sn, art, "2020-01-01", "bild-" + s + nr))
con.commit()


def scan(lines, foot=(), lang="eng"):
    return M.scan_match({"lines": [json.dumps(list(lines))], "foot": [json.dumps(list(foot))], "lang": [lang]})


dr = lambda m: ((m["best"] or {}).get("print") or {}).get("set_code", "") + " " + ((m["best"] or {}).get("print") or {}).get("number", "")

m = scan(["Abundance B 284"], ["R 0884 pH EL did", "CMM EN br RiEccs Guay"])
ck(m["sure"] and m["best"]["name"] == "Abundance" and dr(m) == "CMM 884", "Name, Set und Nummer ergeben den genauen Druck", m["best"])
ck(m["best"].get("lang") == "en" and m["best"]["print"]["image"] == "bild-CMM884", "Sprache und Bild des Drucks", m["best"])
m = scan(["Abundance"], ["C 0M4", "xx rauschen"])
ck(m["sure"] and "print" not in m["best"] and len(m["best"]["prints"]) == 3, "Fußzeile unlesbar: kein geratener Druck, aber alle Drucke zur Auswahl", m["best"])
m = scan(["Abundance"], ["CMM EN br RiBECEA GUAY"])
ck("print" not in m["best"], "Zwei Drucke im selben Set ohne Nummer: Druck bleibt offen", m["best"])
m = scan(["Abundance"], ["C17 » EN br REBECCA GUAY"])
ck(dr(m) == "C17 141", "Einziger Druck im gelesenen Set reicht ohne Nummer", m["best"])
m = scan(["Silence onto VORP Ht) + I'", "Your opponents can’t cast spells this", "turn."], ["R 2779 “ar", "SLO * EN 5 Mua Pesc af"])
ck(m["sure"] and m["best"]["name"] == "Silence" and dr(m) == "SLD 2779", "„turn.“ aus dem Regeltext ist kein Kartenname (Turn // Burn)", m["best"])
m = scan(["turn."])
ck(not m["best"], "Ein einzelnes kleingeschriebenes Wort ergibt keine Karte", m["best"])
m = scan(["- « _— L 3 a aor had 4 ae ."], ["M2780 “&' yr", "SLD 2» EN i IUSTYNA DURA ™& © 2020 Wizards"])
ck(m["sure"] and m["best"]["name"] == "Emiel the Blessed", "Unlesbarer Name: Set, Nummer und Künstler reichen; die Jahreszahl 2020 ist keine Nummer", m["best"])
m = scan(["qqq www"], ["R 2780", "SLD EN"])
ck(not m["best"], "Set und Nummer ohne passenden Künstler genügen nicht", m["best"])
m = scan(["DRACHE", "Spielsteinkreatur — Drache"], ["015/019 T", "WAR » DE Kieran Yanner"])
ck(m["token"] and not m["best"], "Spielstein wird erkannt und nicht als andere Karte gemeldet", m)
m = scan(["xx"], ["015/019 T", "WAR » DE Kieran Yanner"])
ck(m["token"] and not m["best"], "Spielstein auch allein an der Nummer „015/019“", m)
m = scan(["Kioro, Sovareiqn of tne Deeq 3"], ["MAT » EN br CHRIS RALLIS"])
ck(m["best"] and m["best"]["name"].startswith("Kiora") and m["sure"] and "print" not in m["best"], "Ungenauer Name wird durch Set und Künstler sicher, der Druck bleibt offen", m["best"])
m = M.scan_match({"lines": [json.dumps(["Abundance", "Enchantment", "R 0884", "CMM • EN Rebecca Guay"])], "lang": ["eng"]})
ck(dr(m) == "CMM 884", "Ohne eigene Fußzeile (Handy-App) zählen die letzten Zeilen", m["best"])

m = scan(["Abundance", "erzeuge einen 1/1 grünen Elfen-Spielstein.", "Spielsteine, die du kontrollierst"], ["C17 EN REBECCA GUAY"])
ck(m["best"] and not m["token"], "Spielsteine im Regeltext machen eine Karte nicht zum Spielstein", m)

m = scan(["Kiora, Sovereign of the Deep"], ["MAT » EN br CHRIS RALLIS", "C2020 Wizards", "202"])
ck("print" not in m["best"], "Jahreszahl der Copyright-Zeile bestimmt keinen Druck", m["best"])
m = scan(["Kiora, Sovereign of the Deep"], ["M 0086", "MAT » EN br CHRIS RALLIS"])
ck(dr(m) == "MAT 85", "Eine von vier Ziffern falsch gelesen: der nächstliegende Druck", m["best"])

# Version 512: Bildvergleich
m = scan(["Abundance"], ["C 0M4", "xx rauschen"])
ck(m["best"]["prints_mehr"] == 0 or m["best"]["prints_mehr"] is False, "Drei Drucke: der Bildvergleich sieht alle an", m["best"])
ck(all("wert" in x for x in m["best"]["prints"]), "Jeder Druck trägt seine Übereinstimmung mit der Fußzeile", m["best"]["prints"])
aehnl = lambda n: [x["name"] for x in M.scan_match({"wie": [n]})["alts"]]
ck(aehnl("Jade Monolith")[:1] == ["Requiem Monolith"], "Gleiches letztes Wort: andere Karte für den Bildvergleich", aehnl("Jade Monolith"))
ck(aehnl("Force of Nature")[:1] == ["Storm, Force of Nature"], "Gelesener Name als Teil eines längeren Namens", aehnl("Force of Nature"))
ck(M.scan_match({"wie": ["Jade Monolith"]})["alts"][0]["prints"][0]["set_code"] == "EOE", "Ähnliche Karten bringen ihre Drucke mit")

# Übergabe der Scan-Liste an die Sammlung: Druck, Foil und Sprache bleiben erhalten
nl = chr(10)
z = M.parse_collection(nl.join(["Quantity,Name,Set code,Collector number,Foil,Language", '"2","Kiora, Sovereign of the Deep","MAT","35","foil","en"', '"1","Abundance","","","",""']))
ck([(x["name"], x["qty"], x["set"], x["number"], x["foil"]) for x in z] == [("Kiora, Sovereign of the Deep", 2, "MAT", "35", 1), ("Abundance", 1, "", "", 0)], "Scan-Liste als Tabelle: Komma im Namen, Druck und Foil", z)
sys.exit(1 if ck.done() else 0)
