"""Server-Tests für die Kartensuche mit Zweitnamen (Version 241): Sonderdrucke wie Secret Lair tragen einen eigenen
Namen (Scryfall „flavor_name“, z. B. „He-Man, Champion of Eternia“ für Winota, Joiner of Forces) und sollen darunter gefunden werden.

Aufruf: python tests/test_kartensuche.py   (startet einen eigenen Testserver, siehe ot_lib.py)
"""
import os, sys, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ot_lib import start_server, G, Check

start_server()
ck = Check("Kartensuche")
names = lambda rows: {x["name"] for x in rows}

r = G("/api/search?" + urllib.parse.urlencode({"q": "Hero-Man"}))
ck("Test Bear" in names(r), "Suche nach Teil des Sonderdruck-Namens findet die Karte", names(r))
r = G("/api/search?" + urllib.parse.urlencode({"q": "Champion of Testernia"}))
ck("Test Bear" in names(r), "Suche nach mehreren Wörtern des Sonderdruck-Namens", names(r))
r = G("/api/suggest?" + urllib.parse.urlencode({"q": "Hero-Man, Champion"}))
ck("Test Bear" in r, "Namensvorschläge kennen den Sonderdruck-Namen", r)
r = G("/api/card?" + urllib.parse.urlencode({"name": "Hero-Man, Champion of Testernia"}))
ck(r.get("name") == "Test Bear", "Kartenabruf über den vollen Sonderdruck-Namen", r)
r = G("/api/search?" + urllib.parse.urlencode({"q": "Test Bear"}))
ck("Test Bear" in names(r), "Suche nach dem eigentlichen Namen weiterhin", names(r))

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server"))
import commander_db as M
fl = M.parse_flavor_names([{"data": [{"name": "Winota, Joiner of Forces", "flavor_name": "He-Man, Champion of Eternia"},
                                     {"name": "A // B", "card_faces": [{"name": "A", "flavor_name": "Fa"}, {"name": "B"}]},
                                     {"name": "Plain", "flavor_name": "Plain"}]}])
ck(fl == {"He-Man, Champion of Eternia": "Winota, Joiner of Forces", "Fa": "A // B"}, "Scryfall-Daten: Sonderdruck-Namen werden gelesen", fl)

# ---- Version 381: Editionen, Quellen, Druckmerkmale, Funktionen und Suchbefehle
import gzip, json, sqlite3, tempfile
tmp = tempfile.mkdtemp(prefix="cdbsuche-")
subprocess_ = __import__("subprocess")
subprocess_.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "make_test_db.py"), os.path.join(tmp, "cards.db")], check=True, stdout=subprocess_.DEVNULL)
M.DB, M.DATA_DIR = os.path.join(tmp, "cards.db"), tmp
con = M.db()
oid = {n: o for o, n in con.execute("SELECT oracle_id, name FROM cards")}
def dr(n, s, sn, st, nr, jahr, eur=None, **k):
    return {"object": "card", "name": n, "id": f"{s}{nr}", "set": s, "set_name": sn, "set_type": st, "collector_number": str(nr), "released_at": f"{jahr}-02-01", "rarity": "rare", "artist": "Ada Test",
            "colors": ["G"], "finishes": ["nonfoil"], "games": ["paper"], "layout": "normal", "border_color": "black", "frame": "2015", "prices": {"eur": eur}, "image_uris": {"normal": f"http://x/{s}{nr}.jpg"}, **k}
drucke = [dr("Test Bear", "tst", "Testhain", "expansion", 1, 2001, "0.10", frame="1997"),
          dr("Test Bear", "sld", "Secret Lair Drop", "box", 77, 2023, "25.00", border_color="borderless", finishes=["foil"], reprint=True, artist="Bob Pinsel"),
          dr("Test Bolt", "tst", "Testhain", "expansion", 2, 2001, "1.00", rarity="common", colors=["R"]),
          dr("Test Drake", "tsc", "Testhain Commander", "commander", 5, 2024, "3.00", promo_types=["universesbeyond"], colors=["U", "R"]),
          dr("Test Giant // Test Giant", "sld", "Secret Lair Drop", "box", 80, 2024, "9.00", layout="reversible_card"),
          dr("Test Ogre", "dig", "Nur digital", "expansion", 1, 2020, games=["arena"])]
pf = os.path.join(tmp, "drucke.gz")
with gzip.open(pf, "wt", encoding="utf-8") as f:
    f.write("\n".join(json.dumps(x) for x in drucke))
ck(M.extra_prints(con, M.bulk_read(pf)) == 5, "Druckdaten: nur Papierdrucke, doppelter Name zählt zur Karte")
M.extra_tags(con, [{"id": "a", "slug": "removal", "child_ids": ["b"], "taggings": []}, {"id": "b", "slug": "spot-removal", "aliases": ["einzel"], "child_ids": [], "taggings": [{"oracle_id": oid["Test Bolt"]}]}])
M.extra_rulings(con, [{"oracle_id": oid["Test Bear"], "published_at": "2020-01-01", "comment": "Ein Hinweis."}])
def su(**k):
    r = M.search({a: [str(b)] for a, b in {"paged": 1, **k}.items()})
    return ({x["name"] for x in r["cards"]}, r)
for kw_, soll in (({"set": "tst"}, {"Test Bear", "Test Bolt"}), ({"set": "Testhain (TST)"}, {"Test Bear", "Test Bolt"}), ({"src": "sld"}, {"Test Bear", "Test Giant"}), ({"src": "ub"}, {"Test Drake"}),
                  ({"src": "cmd"}, {"Test Drake"}), ({"feat": "borderless"}, {"Test Bear"}), ({"feat": "retro", "src": "sld"}, set()), ({"feat": "retro"}, {"Test Bear"}), ({"artist": "pinsel"}, {"Test Bear"}),
                  ({"src": "sld", "emax": 10}, {"Test Giant"}), ({"y1": 2024}, {"Test Drake", "Test Giant"}), ({"rarity": "common"}, {"Test Bolt"}), ({"fn": "removal"}, {"Test Bolt"}),
                  ({"q": "is:borderless"}, {"Test Bear"}), ({"q": "set:tst -t:creature"}, {"Test Bolt"}), ({"q": "quelle:sld OR quelle:ub"}, {"Test Bear", "Test Giant", "Test Drake"}),
                  ({"q": "set:tst (t:instant or pow>=2)"}, {"Test Bear", "Test Bolt"}), ({"q": "!\"Test Bear\""}, {"Test Bear"}), ({"q": "fn:einzel"}, {"Test Bolt"}), ({"q": "c:ur"}, {"Test Drake"}),
                  ({"q": "is:retro is:borderless"}, set()), ({"q": "t:creature pow>=6 mv>=6 id:g"}, {"Test Giant"})):
    n_, r_ = su(**kw_)
    ck(n_ == soll if kw_.get("q") != "t:creature pow>=6 mv>=6 id:g" else "Test Giant" in n_ and "Test Bear" not in n_, f"Suche {kw_}", (n_, r_.get("error")))
r_ = su(src="sld", q="Bear")[1]["cards"][0]
ck(r_["print"]["number"] == "77" and r_["eur"] == 25.0 and r_["image"].endswith("sld77.jpg"), "gefundener Druck bringt Bild und Preis mit", r_)
ck("Edition" in su(set="gibtsnicht")[1].get("error", ""), "unbekannte Edition wird gemeldet")
ck("Zahl" in su(q="pow>=abc")[1].get("error", ""), "falsche Zahl wird gemeldet")
ck("Test Bear" in su(q="Test: Bear (")[0] or su(q="Test: Bear (")[1]["total"] == 0, "unvollständige Eingabe bricht nicht ab")
ck(isinstance(M.search({"q": ["Test Bear"]}), list), "alte Abfrage ohne Seiten liefert weiter eine Liste")
con.execute("CREATE TABLE IF NOT EXISTS collection(owner INTEGER, name TEXT, qty INTEGER, updated_at TEXT, PRIMARY KEY(owner, name))")
con.execute("INSERT INTO collection VALUES(0, 'Test Bear', 2, '')")
con.commit()
ck(su(own=1)[0] == {"Test Bear"} and "Test Bear" not in su(own=0)[0], "Filter Sammlung")
con.row_factory = sqlite3.Row
d_ = M.karte_info(con, 0, "Test Bear")
ck(d_["prints"] == 2 and d_["first"] == "2001" and d_["rulings"] == [["2020-01-01", "Ein Hinweis."]] and d_["own"] == 2, "Kartenseite: Drucke, Regelhinweis, Bestand", d_)
ck(M.karte_info(con, 0, "Test Bolt")["fn"] and M.search_opts()["ready"], "Kartenseite nennt Funktionen, Auswahllisten sind da")
# ---- Version 521: Untertyp-Filter, Typwörter einzeln
for i_, (n_, t_) in enumerate((("Such Ninja", "Creature — Human Ninja"), ("Such Pirat", "Legendary Creature — Human Pirate"), ("Such Ratte", "Creature — Rat"), ("Such Falle", "Instant — Trap"), ("Such Doktor", "Creature — Time Lord Doctor"))):
    con.execute("INSERT INTO cards(oracle_id, name, type_line, commander_legal, oracle_text, color_identity) VALUES(?, ?, ?, 1, '', '')", (f"such{i_}", n_, t_))
con.commit()
for kw_, soll in (({"type": "Creature Ninja"}, {"Such Ninja"}), ({"type": "Creature", "sub": "Ninja"}, {"Such Ninja"}), ({"type": "Creature", "sub": "ninjas"}, {"Such Ninja"}), ({"type": "Kreatur", "sub": "Ratten"}, {"Such Ratte"}),
                  ({"sub": "Rat"}, {"Such Ratte"}), ({"sub": "human, ninja"}, {"Such Ninja"}), ({"type": "Instant", "sub": "Ninja"}, set()), ({"type": "Creature — Human Pirate"}, {"Such Pirat"}), ({"sub": "Time Lord"}, {"Such Doktor"}),
                  ({"q": "t:\"creature ninja\""}, {"Such Ninja"}), ({"q": "untertyp:ninja"}, {"Such Ninja"}), ({"q": "such -t:ninja t:human"}, {"Such Pirat"}), ({"q": "such", "type": "legend"}, {"Such Pirat"})):
    n_, r_ = su(**kw_)
    ck(n_ == soll, f"Untertyp-Suche {kw_}", (n_, r_.get("error")))
sub_ = M.search_opts()["sub"]
ck({"Ninja", "Rat", "Trap", "Time Lord"} <= set(sub_) and "Creature" not in sub_ and "Lord" not in sub_, "Auswahlliste der Untertypen", sub_)
ck("Ninja" in su(q="Such Ninja")[1]["cards"][0]["type"], "Typzeile im Ergebnis")
r = G("/api/karte?" + urllib.parse.urlencode({"name": "Test Bear"}))
ck(r.get("name") == "Test Bear" and "group" in r, "Kartenseite über den Server", r)
r = G("/api/search?" + urllib.parse.urlencode({"src": "sld", "paged": 1}))
ck(r["cards"] == [] and "total" in r, "Quelle ohne geladene Druckdaten: kein Absturz", r)
ck(G("/api/search_opts")["ready"] is False, "Auswahllisten ohne Druckdaten")

sys.exit(1 if ck.done() else 0)
