"""Server-Tests für den Deckbau: Ersatzsuche mit Filtern (Manawert, Kartentyp) und „Deck auffüllen“ aus der Wunschliste.

Aufruf: python tests/test_deckbau.py   (startet einen eigenen Testserver, siehe ot_lib.py)
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ot_lib import start_server, P, Check

start_server()
ck = Check("Deckbau")

# Ersatzsuche: eigene Suche mit Filtern
alt = lambda **kw: P("/api/alternatives", **{"name": "Test Ogre", "group": "Kreaturen", "ci": "WUBRG", **kw})
r = alt(q="Test")
names = {c["name"] for c in r["cards"]}
ck({"Test Giant", "Test Bolt"} <= names, "Suche findet Karten", sorted(names))
r = alt(q="Test", type="Creature")
CREATURES = {"Test Goblin", "Test Drake", "Test Wall", "Test Knight", "Test Bear", "Test Giant", "Test Shade",
             "Test Dragon", "Test Sorcerer", "Test Dragonlord", "Test Warleader",
             "Test Elf", "Test Brute", "Test Herald", "Test Merchant", "Test Golem", "Test Innkeeper", "Test Seer", "Test Crawler"}
ck(r["cards"] and all(c["name"] in CREATURES for c in r["cards"]), "Typfilter Kreatur", [c["name"] for c in r["cards"]])
r = alt(q="Test", mv="le:2")
ck(r["cards"] and all(c["cmc"] <= 2 for c in r["cards"]), "Manawert bis 2", [(c["name"], c["cmc"]) for c in r["cards"]])
r = alt(q="Test", mv="eq:6", type="Creature")
ck({c["name"] for c in r["cards"]} == {"Test Giant", "Test Dragon"}, "Manawert genau 6 und Kreatur",
   [c["name"] for c in r["cards"]])
r = alt(q="Test Bolt", type="Instant", ci="W")
ck(not r["cards"], "Farbidentität gilt auch bei der Suche")

# Deck auffüllen aus der Wunschliste
wish = ["Test Bear", "Test Giant", "Test Bolt", "Test Exile", "Test Ring"]
P("/api/wish_add", text="\n".join("1 " + n for n in wish))
r = P("/api/wish_fill", ci="GW", deck="Test Bear\nForest")
got = {c["name"]: c.get("group") for c in r["cards"]}
ck("Test Bear" not in got and r["skipped"]["deck"] >= 1, "Karte im Deck wird nicht angeboten", r.get("skipped"))
ck("Test Bolt" not in got and r["skipped"]["ci"] >= 1, "Karte außerhalb der Farbidentität wird nicht angeboten")
ck({"Test Giant", "Test Exile", "Test Ring"} <= set(got), "passende Wunschkarten", got)
ck(got.get("Test Exile") == "Entfernung", "Gruppe nach Funktion vorgeschlagen", got)
for n in wish:
    P("/api/wish_set", name=n, remove=1)
ck(not P("/api/wish_fill", ci="WUBRG", deck="")["cards"], "Wunschliste wieder leer")

# Deckbau-Assistent: Ramp-Gruppe ohne Path to Exile (Land für den Gegner) und ohne Rituale
r = P("/api/build", commander="Test Warleader")
grp = {}
for g_ in r.get("groups") or []:
    for c in g_["cards"]:
        grp[c["name"]] = g_["name"]
ck(grp.get("Test Path") != "Ramp" and grp.get("Test Ritual") != "Ramp" and grp.get("Test Ring") == "Ramp",
   "Ramp nur mit eigenem Mana (kein Path to Exile, kein Ritual)", {k: v for k, v in grp.items() if k in ("Test Path", "Test Ritual", "Test Ring")})


# Rückfrage nach der Commanderwahl (Version 122): Wünsche zum Deck
w = P("/api/build_wishes", commander="Test Warleader")
keys = {x["key"] for x in w.get("effects") or []}
ck(w.get("commander") == "Test Warleader" and "etb" in keys and "counterspells" not in keys,
   "Wünsche: Effektliste passt zur Farbidentität (kein Neutralisieren ohne Blau)", sorted(keys))
ck(not any(x["match"] for x in w["effects"] if x["key"] == "evasion"), "Schlüsselwortzeile des Commanders zählt nicht als Schwerpunkt")
ck(P("/api/build_wishes", commander="xqzxqzxqzxqz").get("error"), "Wünsche: unbekannter Commander meldet Fehler")
r = P("/api/build", commander="Test Warleader", fx="etb,tokens", focus="ramp", kw="Goblins")
names_ = [g_["name"] for g_ in r.get("groups") or []]
grp = {c["name"]: g_["name"] for g_ in r["groups"] for c in g_["cards"]}
ck(any(n.startswith("Gewünschte Effekte") for n in names_), "Gruppe „Gewünschte Effekte“ im Vorschlag", names_)
ck(grp.get("Test Goblins", "").startswith("Gewünschte Effekte"), "Spielstein-Karte landet bei den Wünschen", grp.get("Test Goblins"))
ck(r["notes"] and r["notes"][0].startswith("Deine Wünsche:") and "mehr Ramp" in r["notes"][0], "Wünsche stehen in den Hinweisen", r["notes"][:1])
tot = sum(c["qty"] for g_ in r["groups"] for c in g_["cards"])
ck(tot == 100, "Deck mit Wünschen hat 100 Karten", tot)
r0 = P("/api/build", commander="Test Warleader")
ck(not any(g_["name"].startswith("Gewünschte") for g_ in r0["groups"]) and not r0["notes"][0].startswith("Deine Wünsche"),
   "ohne Wünsche wie bisher")

sys.exit(1 if ck.done() else 0)