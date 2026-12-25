"""Speicherpunkte (Version 405): anlegen, aufräumen, wiederherstellen, Rechte.

Aufruf: python tests/test_sicherung.py
"""
import os, sqlite3, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from ot_lib import Check

TMP = tempfile.mkdtemp(prefix="cdbsich-")
subprocess.run([sys.executable, os.path.join(ROOT, "tests", "make_test_db.py"), os.path.join(TMP, "cards.db")], check=True, stdout=subprocess.DEVNULL)
os.environ["CDB_DATA_DIR"] = TMP
os.environ.pop("CDB_SERVER", None)
sys.path.insert(0, os.path.join(ROOT, "server"))
import commander_db as M  # noqa: E402

ck = Check("Speicherpunkte")
con = M.db()
M.users_tables(con)
con.execute("INSERT INTO users(id, name, pw, admin, created) VALUES(1,'anna','geheim$1',1,'')")
con.execute("INSERT INTO sessions VALUES('tok',1,9e9)")
con.commit()
namen = lambda uid=1: sorted(d["name"] for d in M.deck_list(con, uid))
M.deck_save({"name": ["Erstes"], "commander": ["Test Dragonlord"], "list": ["1 Test Ring\n5 Forest"], "extra": ["{}"]}, 1)
M.setting("impressum_probe", "alt")

M.setting("sich_version", "399")
M.sich_start()
l = M.sich_liste()
ck(len(l) == 1 and l[0]["art"] == "update" and l[0]["version"] == "399", "nach einem Versionswechsel entsteht ein Speicherpunkt mit der alten Version", l)
M.sich_start()
ck(len(M.sich_liste()) == 1, "zweiter Start am selben Tag: kein weiterer Punkt")
s = sqlite3.connect(os.path.join(M.SICH_DIR, l[0]["name"]))
t = {r[0] for r in s.execute("SELECT name FROM sqlite_master WHERE type='table'")}
s.close()
ck({"users", "decks", "meta"} <= t and not t & {"cards", "sessions", "precons"}, "gesichert werden Nutzerdaten, keine Karten und keine Anmeldungen", sorted(t))

p1 = M.sicherung("hand")
D = M.deck_list(con, 1)[0]["id"]
con.execute("DELETE FROM decks")
con.execute("INSERT INTO users(id, name, pw, admin, created) VALUES(2,'bert','x',0,'')")
con.execute("INSERT INTO sessions VALUES('tok2',2,9e9)")
con.commit()
M.deck_save({"name": ["Zweites"], "commander": [""], "list": ["1 Test Ring"], "extra": ["{}"]}, 1)
M.setting("impressum_probe", "neu")
n_karten = con.execute("SELECT count(*) FROM cards").fetchone()[0]
r = M.sich_zurueck(p1)
ck(r["ok"] and namen() == ["Erstes"] and M.deck_list(con, 1)[0]["id"] == D, "Wiederherstellen: gelöschtes Deck ist zurück", namen())
ck([x[0] for x in con.execute("SELECT name FROM users")] == ["anna"] and [x[0] for x in con.execute("SELECT token FROM sessions")] == ["tok"], "Benutzer wie im Speicherpunkt, Anmeldung bleibt gültig")
ck(M.setting("impressum_probe") == "neu" and con.execute("SELECT count(*) FROM cards").fetchone()[0] == n_karten, "Einstellungen und Karten bleiben unberührt")
M.sich_zurueck(r["vorher"])
ck(namen() == ["Zweites"], "auch die Wiederherstellung lässt sich zurücknehmen", namen())

for falsch in ("../cards.db", "gibtsnicht.db", p1 + "x"):
    try:
        M.sich_zurueck(falsch)
        ck(False, "unbekannter Name wird abgelehnt", falsch)
    except ValueError:
        ck(True, "unbekannter Name wird abgelehnt")
M.SERVER = True
con.execute("UPDATE users SET admin = 0")
con.commit()
p2 = M.sicherung("hand")
try:
    M.sich_zurueck(p2)
    ck(False, "Speicherpunkt ohne Administrator wird abgelehnt")
except ValueError:
    ck(True, "Speicherpunkt ohne Administrator wird abgelehnt")
M.SERVER = False
for _ in range(12):
    M.sicherung("hand")
l = M.sich_liste()
ck(sum(1 for x in l if x["art"] == "hand") == 10 and any(x["art"] == "update" for x in l), "je Anlass bleiben nur die neuesten, andere Anlässe bleiben erhalten", len(l))
ck(not [n for n in os.listdir(M.SICH_DIR) if n.endswith(".tmp")], "keine halben Dateien")
con.close()
sys.exit(1 if ck.done() else 0)
