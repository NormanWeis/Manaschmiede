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

sys.exit(1 if ck.done() else 0)
