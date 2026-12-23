"""Server-Tests für die Spielstatistik von Playgroup.gg in der Deckanalyse (Version 105).

Ein kleiner Ersatzserver spielt hier Playgroup.gg (CDB_PLAYGROUP_API), damit der Test ohne Internet läuft.
Aufruf: python tests/test_playgroup.py   (startet einen eigenen Testserver, siehe ot_lib.py)
"""
import json, os, sys, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

CALLS = []


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        CALLS.append((self.path, self.headers.get("User-Agent", "")))
        name = urllib.parse.unquote(self.path.rsplit("/", 1)[-1])
        if name == "Test Dragonlord":
            body = {"id": 7, "name": "Test Dragonlord", "playgroup_url": "https://playgroup.gg/commanders/7-test-dragonlord",
                    "global_rank": 147, "cached_elo": 1666,
                    "stats": {"games_won": 300, "games_lost": 700, "games_count": 1000, "decks_count": 250, "average_wins_by_turn": 8}}
        elif name == "Test Bear":  # ungenauer Treffer: Playgroup liefert einen anderen Commander
            body = {"id": 8, "name": "Test Bearer of Doom", "playgroup_url": "https://playgroup.gg/commanders/8",
                    "stats": {"games_won": 5, "games_count": 10}}
        else:
            self.send_response(404); self.end_headers(); self.wfile.write(b'{"error":"Commander not found"}'); return
        data = json.dumps(body).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(data)


fake = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=fake.serve_forever, daemon=True).start()
os.environ["CDB_PLAYGROUP_API"] = f"http://127.0.0.1:{fake.server_address[1]}/api/public/v1"

from ot_lib import start_server, P, Check

start_server()
ck = Check("Playgroup")

r = P("/api/playgroup", commander="Test Dragonlord")
ck(r.get("found") is True and r.get("games") == 1000 and r.get("win_rate") == 30.0, "Statistik: 1000 Partien, 30 % Siegquote", r)
ck(r.get("url") == "https://playgroup.gg/commanders/7-test-dragonlord" and r.get("rank") == 147 and r.get("win_turn") == 8,
   "Quellenlink, Rang und Siegzug übernommen", r)
ck(CALLS and CALLS[0][0].endswith("/commanders/by_name/Test%20Dragonlord") and CALLS[0][1].startswith("Manaschmiede/"),
   "Abfrage über die öffentliche API mit eigenem User-Agent", CALLS)
n = len(CALLS)
r2 = P("/api/playgroup", commander="Test Dragonlord")
ck(r2 == r and len(CALLS) == n, "zweite Abfrage am selben Tag kommt aus dem Zwischenspeicher", (len(CALLS), n))
r = P("/api/playgroup", commander="Test Bear")
ck(r.get("found") is False, "anderer Name bei Playgroup: keine fremde Statistik anzeigen", r)
r = P("/api/playgroup", commander="Test Unknown Commander")
ck(r.get("found") is False and not r.get("error"), "unbekannter Commander: keine Statistik, kein Fehler", r)
r = P("/api/playgroup", commander="")
ck(r.get("error"), "ohne Commander: Fehlermeldung", r)
fake.shutdown(); fake.server_close()  # Anschluss schließen: Verbindung wird sofort abgelehnt statt 20 s zu warten
r = P("/api/playgroup", commander="Test Gone Offline")
ck(r.get("error") and "Playgroup" in r["error"], "ohne Verbindung: Hinweis statt Absturz", r)
sys.exit(1 if ck.done() else 0)
