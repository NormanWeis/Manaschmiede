"""Server-Tests für das Nachdruckrisiko im Preisbereich eines Decks (Version 104): Reserved List, hohes und normales Risiko.

Aufruf: python tests/test_preise.py   (startet einen eigenen Testserver, siehe ot_lib.py)
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ot_lib import start_server, P, Check

start_server()
ck = Check("Preise")

r = P("/api/price_history", commander="Test Dragonlord", list="1 Mox Diamond\n1 Chrome Mox\n1 Test Bear\n10 Mountain")
rr = r.get("reprint") or {}
ck(not r.get("error") and rr, "Preisbereich liefert das Nachdruckrisiko", r)
g = rr.get("groups", {})
names = lambda k: [x["name"] for x in g.get(k, {}).get("cards", [])]
ck(names("reserved") == ["Mox Diamond"], "Reserved List: Mox Diamond, nie nachgedruckt", g.get("reserved"))
ck("Chrome Mox" in names("high"), "teure, beliebte Karte außerhalb der Reserved List: hohes Risiko", g.get("high"))
ck("Test Bear" in names("normal") and "Test Dragonlord" in names("normal") + names("high"), "günstige Karten: normales Risiko", g.get("normal"))
ck("Mountain" not in names("normal"), "Standardländer zählen nicht mit", g.get("normal"))
tot = sum(g[k]["value"] for k in g)
ck(abs(tot - rr["total"]) < 0.05 and 99 <= sum(g[k]["pct"] for k in g) <= 101, "Werte und Anteile addieren sich zum Deckwert", rr)
ck(rr.get("known") is True and rr.get("eur") == 10.0, "Reserved List bekannt, Grenze 10 €", rr)
sys.exit(1 if ck.done() else 0)
