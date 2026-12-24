"""Server-Tests für die Wertungszahl je Spieler und Deck im Spielprotokoll (Version 388).

Aufruf: python tests/test_wertung.py   (startet einen eigenen Testserver, siehe ot_lib.py)
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ot_lib import start_server, P, Check

start_server()
ck = Check("Wertung")


def spiel(sieger, *plaetze, source="tisch"):
    return {"players": [{"name": n, "deck": d} for n, d in plaetze], "winner": sieger, "turns": 8, "source": source}


def speichern(*g):
    return P("/api/game_save", games=json.dumps(list(g)))


wert = lambda r, tab, n: next((e for e in r[tab] if e["name"] == n), {})
A, B, C, D = ("Anna", "Elfen"), ("Bert", "Drachen"), ("Cleo", "Zombies"), ("Dora", "Mühle")

r = speichern(spiel(0, A, B, C, D))
ck(wert(r, "players", "Anna")["elo"] == 1536 and wert(r, "players", "Bert")["elo"] == 1488, "Vierertisch: Sieger +36, Verlierer je -12", r["players"])
ck(wert(r, "decks", "Elfen")["elo"] == 1536 and wert(r, "decks", "Mühle")["elo"] == 1488, "Decks werden genauso gewertet", r["decks"])
ck(sum(e["elo"] for e in r["players"]) == 6000, "Punkte werden nur umverteilt")
ck(wert(r, "players", "Anna")["elo_v"] and wert(r, "players", "Anna")["elo_d"] == 36, "nach einer Partie vorläufig, letzte Änderung +36")

r = speichern(spiel(-1, A, B, C, D))
ck(wert(r, "players", "Anna")["elo"] == 1536 and wert(r, "players", "Anna")["games"] == 2, "Partie ohne Sieger ändert nichts")
r = speichern(*[spiel(1, A, B, source="forge")] * 20)
ck(wert(r, "players", "Bert")["elo"] == 1488, "Forge-Duelle zählen nicht", r["players"])
r = speichern(spiel(0, ("Ich", "Goblins"), ("Gegner (manuell)", "Elfen")))
ck(wert(r, "decks", "Goblins")["elo"] is None and wert(r, "decks", "Elfen")["elo"] == 1536, "Testpartie gegen sich selbst zählt nicht", r["decks"])
ck(r["decks"][-1]["elo"] is None and r["decks"][0]["name"] == "Elfen", "höchste Wertung oben, ohne Wertung unten", r["decks"])

r = speichern(spiel(1, A, B))
gewinn = wert(r, "players", "Bert")["elo_d"]
ck(gewinn > 24, "Sieg gegen den Stärkeren bringt mehr als die Hälfte", gewinn)
r = speichern(spiel(0, ("Emil", ""), A))
ck(all(e["name"] for e in r["decks"]) and wert(r, "decks", "Elfen")["elo_d"] < 0, "Gegner ohne Deckangabe zählt als 1500", r["decks"])
vor = wert(r, "players", "Anna")["elo"]
r = P("/api/game_delete", id=r["recent"][0]["id"])
ck(wert(r, "players", "Emil") == {} and wert(r, "players", "Anna")["elo"] > vor, "gelöschte Partie wird herausgerechnet", r["players"])

r = speichern(*[spiel(2, A, B, C, D)] * 15)
c = wert(r, "players", "Cleo")
ck(not c["elo_v"] and r["players"][0]["name"] == "Cleo" and 0 < c["elo_d"] < 12, "Dauersieger: fest gewertet, Zugewinn wird kleiner", c)
sys.exit(1 if ck.done() else 0)
