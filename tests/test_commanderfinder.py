"""Server-Tests für den erweiterten Commander-Finder (Version 106): Farbmodus genau/höchstens/mindestens, Partner,
eigene Sammlung und Vergleich von bis zu vier Commandern.

Playgroup.gg wird hier auf eine Adresse ohne Server gelenkt: der Vergleich muss auch ohne Spielstatistik funktionieren.
Aufruf: python tests/test_commanderfinder.py   (startet einen eigenen Testserver, siehe ot_lib.py)
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["CDB_PLAYGROUP_API"] = "http://127.0.0.1:9/api/public/v1"
from ot_lib import start_server, P, Check

start_server()
ck = Check("Commander-Finder")
names = lambda r: sorted(x["name"] for x in r.get("cards", []))


def find(**kw):
    kw.setdefault("limit", "50")
    return P("/api/commander_suggest", **kw)


r = find(ci="RW")
ck("Test Warleader" in names(r) and "Test Dragonlord" not in names(r) and "Test Partner Mage" not in names(r),
   "genau diese Farben: nur Rot-Weiß", names(r))
r = find(ci="R", mode="more")
ck({"Test Warleader", "Test Dragonlord", "Test Partner Mage"} <= set(names(r)) and "Test Mizzix" not in names(r),
   "mindestens Rot: alle Commander mit Rot", names(r))
r = find(ci="WUR", mode="fewer")
ck({"Test Mizzix", "Test Warleader", "Test Partner Mage"} <= set(names(r)) and "Test Voice" not in names(r)
   and "Test Dragonlord" not in names(r), "höchstens Weiß-Blau-Rot: auch weniger Farben, nichts außerhalb", names(r))
r = find(ci="UR", fewer="1")
ck("Test Mizzix" in names(r), "alte Angabe fewer=1 gilt weiter als „höchstens“", names(r))
r = find(partner="1")
ck(names(r) == ["Test Partner Mage"], "nur mit Partner, auch ohne Farbe und Thema", names(r))
r = find(own="1")
ck(r.get("error") and "Sammlung" in r["error"], "leere Sammlung: Hinweis statt leerer Liste", r)
P("/api/collection_import", text="1 Test Warleader\n1 Test Bear")
r = find(ci="R", mode="more", own="1")
ck(names(r) == ["Test Warleader"] and r["cards"][0].get("owned") is True, "nur aus meiner Sammlung", r)
r = find(ci="R", mode="more")
own = {x["name"]: x.get("owned") for x in r["cards"]}
ck(own.get("Test Warleader") is True and own.get("Test Dragonlord") is False, "Vorschläge zeigen, was in der Sammlung ist", own)
r = find(ci="R", mode="more", maxeur="0.01")
ck(all((x["eur"] or 0) <= 0.01 for x in r.get("cards", [])), "Höchstpreis gilt weiter", r.get("cards"))

r = P("/api/commander_compare", names="Test Warleader|Test Partner Mage|Test Nonexistent|Test Dragonlord|Test Mizzix|Test Voice")
c = {x["name"]: x for x in r.get("cards", [])}
ck(list(c) == ["Test Warleader", "Test Partner Mage", "Test Dragonlord"], "Vergleich: höchstens vier Namen, unbekannte fallen weg", list(c))
ck(c["Test Partner Mage"]["partner"] and not c["Test Warleader"]["partner"] and c["Test Warleader"]["owned"]
   and c["Test Dragonlord"]["ci"] == "WUBRG", "Vergleich: Partner, Sammlung und Farbidentität", c)
ck(all(x["playgroup"].get("error") for x in c.values()), "Vergleich ohne Playgroup.gg: Werte da, Spielstatistik mit Hinweis", c)
r = P("/api/commander_compare", names="Test Warleader")
ck(r.get("error"), "Vergleich braucht mindestens zwei Commander", r)
sys.exit(1 if ck.done() else 0)
