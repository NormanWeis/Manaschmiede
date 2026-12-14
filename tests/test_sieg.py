"""Server-Tests für die Sieg-Animation am Online-Tisch (Version 78): Welche Karte zeigt der Tisch am Ende?

Aufruf:  python tests/test_sieg.py
Ende mit Rückgabewert 0, wenn alles stimmt.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ot_lib import start_server, P, act, view, precon, client_id, Check

start_server()
A, B = client_id("anna"), client_id("bert")
PRE = precon(os.environ.get("CDB_TEST_PRECON", "Test Dragons"))


def table():
    code = P("/api/ot_create", client=A, name="Anna", seats=2, life0=40)["code"]
    P("/api/ot_join", code=code, client=B, name="Bert")
    for c in (A, B):
        act(code, c, "deck", kind="precon", id=PRE)
        act(code, c, "ready")
    act(code, A, "start")
    for c in (A, B):
        act(code, c, "keep")
    return code


def answer_all(code):
    n = 0
    for k, c in enumerate((A, B)):
        for p in view(code, c)["prompts"]:
            if p["state"] != "open":
                continue
            if p["kind"] == "react" and p["from"] != k and not p["answers"].get(str(k)):
                act(code, c, "reply", pid=p["id"], r="pass"); n += 1
            elif p.get("to") == k and p["kind"] in ("target", "damage", "attack", "wipe"):
                act(code, c, "answer", pid=p["id"]); n += 1
    return n


ck = Check("Sieg-Animation")

# 1) Tödlicher Angriff: die angreifende Kreatur ist die entscheidende Karte
code = table()
v = view(code, A)
me = v["active"]; cl = (A, B); att, dfd = cl[me], cl[1 - me]
ck(v.get("finale") is None, "während der Partie keine Sieg-Daten")
cr = [x for x in act(code, att, "search")["peek"] if "Creature" in x["t"]][0]
act(code, att, "move", id=cr["id"], to="bf")
act(code, dfd, "life", d=-37)  # Verteidiger auf 3 Leben
r = act(code, att, "attack", target=1 - me, atk=[{"id": cr["id"], "p": 5}])
ck(not r.get("error"), "Angriff angenommen", r.get("error"))
for _ in range(6):
    if not answer_all(code):
        break
v = view(code, A)
f = v.get("finale") or {}
ck(v["status"] == "done" and v["winner"] == me, "Partie endet mit Sieg des Angreifers", (v["status"], v.get("winner")))
ck(f.get("kind") == "hit", "entscheidender Schlag erkannt", f)
ck(f.get("n") == cr["n"], "Karte ist die angreifende Kreatur", (f.get("n"), cr["n"]))
ck(f.get("w") == me and f.get("wn") == v["seats"][me]["name"], "Sieger in den Sieg-Daten")
ck(f.get("lost") == v["seats"][1 - me]["name"] and f.get("why") == "0 Leben", "Verlierer und Grund", f)
ck(view(code, B).get("finale") == f, "beide Mitspieler bekommen dieselben Sieg-Daten")

# 2) Aufgabe: ersatzweise der Commander des Siegers
code = table()
act(code, B, "concede")
v = view(code, A)
f = v.get("finale") or {}
ck(v["status"] == "done" and v["winner"] == 0, "Aufgabe beendet die Partie", v["status"])
ck(f.get("kind") == "cmd" and f.get("n") and f.get("why") == "Aufgabe", "bei Aufgabe der Commander des Siegers", f)
ck(f.get("n") in [c["n"] for c in v["seats"][0]["cz"] + v["seats"][0]["bf"]], "Commander gehört dem Sieger", f.get("n"))

# 3) Partie von Hand beenden (Gastgeber wählt den Sieger)
code = table()
act(code, A, "end", winner=1)
v = view(code, A)
f = v.get("finale") or {}
ck(f.get("w") == 1 and f.get("kind") == "cmd", "„Partie beenden“ liefert Sieg-Daten", f)
code = table()
act(code, A, "end", winner=-1)
ck(view(code, A).get("finale") is None, "ohne Wertung keine Sieg-Animation")

sys.exit(1 if ck.done() else 0)
