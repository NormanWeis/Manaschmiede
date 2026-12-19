"""Server-Tests für den Online-Tisch: Ablauf, Stapel, Phasen, Computer-Gegner, Massenentfernung.

Aufruf:  python tests/test_tisch.py            (startet einen eigenen Testserver)
         CDB_TEST_URL=http://127.0.0.1:8505 python tests/test_tisch.py
Ende mit Rückgabewert 0, wenn alles stimmt.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ot_lib import start_server, P, act, view, precon, client_id, Check

start_server()
A, B, C = client_id("anna"), client_id("bert"), client_id("carl")
PRE = precon(os.environ.get("CDB_TEST_PRECON", "Test Dragons"))
fails = 0


def table(n_humans=2, bot=False, seats=None):
    names = ["Anna", "Bert", "Carl"][:n_humans]
    cl = [A, B, C][:n_humans]
    code = P("/api/ot_create", client=A, name="Anna", seats=seats or (n_humans + (1 if bot else 0)), life0=40)["code"]
    for c, n in zip(cl[1:], names[1:]):
        P("/api/ot_join", code=code, client=c, name=n)
    for c in cl:
        act(code, c, "deck", kind="precon", id=PRE)
        act(code, c, "ready")
    if bot:
        r = act(code, A, "addbot", id=PRE)
        assert not r.get("error"), r
    act(code, A, "start")
    for c in cl:
        act(code, c, "keep")
    return code, cl


def answer_all(code, cl):
    """Alle offenen Rückfragen der Menschen: Weiter bzw. Ausführen/Schaden nehmen."""
    n = 0
    for k, c in enumerate(cl):
        for p in view(code, c)["prompts"]:
            if p["state"] != "open":
                continue
            if p["kind"] == "react" and p["from"] != k and not p["answers"].get(str(k)):
                act(code, c, "reply", pid=p["id"], r="pass"); n += 1
            elif p.get("to") == k and p["kind"] in ("target", "damage", "attack", "wipe"):
                act(code, c, "answer", pid=p["id"]); n += 1
    return n


def lib_cards(code, c, pred, n=99):
    return [x for x in act(code, c, "search")["peek"] if pred(x)][:n]


# ------------------------------------------------------------------ Ablauf und Stapel
ck = Check("Stapel")
code, cl = table(2)
v = view(code, A)
ck(v["status"] == "play", "Partie läuft nach Starthand")
act_cl = cl[v["active"]]; me = v["active"]; other = cl[1 - me]
spell = lib_cards(code, act_cl, lambda x: "Land" not in x["t"] and x["m"], 1)[0]
act(code, act_cl, "move", id=spell["id"], to="hand")
r = act(code, act_cl, "play", id=spell["id"])
v = view(code, act_cl)
ck([c["id"] for c in v["stack"]] == [spell["id"]], "gewirkte Karte liegt auf dem Stapel", v.get("stack"))
ck(act(code, act_cl, "pass").get("error"), "Zug beenden ist mit vollem Stapel gesperrt")
pr = [p for p in v["prompts"] if p["kind"] == "react" and p["state"] == "open"]
ck(len(pr) == 1, "Mitspieler wird gefragt")
act(code, other, "reply", pid=pr[0]["id"], r="pass")
v = view(code, act_cl)
ck(not v["stack"], "nach „Weiter“ aufgelöst")
on_bf = any(c["id"] == spell["id"] for c in v["seats"][me]["bf"]) or any(c["id"] == spell["id"] for c in v["seats"][me]["gy"])
ck(on_bf, "Karte liegt danach auf Spielfeld oder im Friedhof")
# Bewegen aus der Bibliothek aufs Spielfeld geht nicht über den Stapel
cr = lib_cards(code, act_cl, lambda x: "Creature" in x["t"], 1)[0]
act(code, act_cl, "move", id=cr["id"], to="bf")
ck(not view(code, act_cl)["stack"], "„Verschieben“ legt direkt aufs Spielfeld")
# Neutralisieren
spell2 = lib_cards(code, act_cl, lambda x: "Land" not in x["t"] and x["m"], 1)[0]
act(code, act_cl, "move", id=spell2["id"], to="hand"); act(code, act_cl, "play", id=spell2["id"])
act(code, act_cl, "counter")
v = view(code, act_cl)
ck(not v["stack"] and any(c["id"] == spell2["id"] for c in v["seats"][me]["gy"] + v["seats"][me]["cz"]), "Neutralisiert geht in den Friedhof")
fails += ck.done()

# ------------------------------------------------------------------ Phasen
ck = Check("Phasen")
v = view(code, act_cl)
ck(v.get("phase") in ("main1", "upkeep", "draw", "combat"), "Phase gesetzt", v.get("phase"))
if other != A:  # der Gastgeber (Anna) darf für alle schalten
    ck(act(code, other, "phase", p="main2").get("error"), "nur wer am Zug ist, schaltet")
r = act(code, act_cl, "phase", p="main2"); ck(not r.get("error") and view(code, A)["phase"] == "main2", "vorwärts springen")
ck(act(code, act_cl, "phase", p="main1").get("error"), "kein Zurück")
answer_all(code, cl)
r = act(code, act_cl, "pass"); answer_all(code, cl)
v = view(code, A)
ck(v["active"] != me and v["phase"] in ("upkeep", "main1"), "neuer Zug beginnt vorne", v.get("phase"))
fails += ck.done()

# ------------------------------------------------------------------ Computer-Gegner
ck = Check("Computer")
code, cl = table(1, bot=True)
v = view(code, A)
ck(v["seats"][1].get("bot") and v["seats"][1]["kept"], "Computer sitzt am Tisch und behält")
seen_land = seen_perm = 0
land_ids = set()
for turn in range(16):
    for _ in range(8):
        if not answer_all(code, cl):
            break
    v = view(code, A)
    if v["status"] != "play":
        break
    b = v["seats"][1]
    land_ids |= {c["id"] for c in b["bf"] if "Land" in c["t"]}  # Version 161: verschiedene Länder zählen (Fetchländer opfern sich)
    seen_land = max(seen_land, len(land_ids))
    seen_perm = max(seen_perm, sum(1 for c in b["bf"] if "Land" not in c["t"]))
    if v["active"] == 0:
        if act(code, A, "pass").get("error"):
            answer_all(code, cl); act(code, A, "pass", force=1)
v = view(code, A, full=True)
ck(seen_land >= 4 or v["status"] != "play", "Computer spielt Länder", seen_land)
ck(seen_perm >= 2, "Computer wirkt bleibende Karten", seen_perm)
ck(v["seats"][1]["n"]["hand"] <= 7 or v["status"] != "play", "Handkartenlimit")
ck(any("Computer" in str(l) for l in v["log"]), "Computer steht im Protokoll")
fails += ck.done()

# ------------------------------------------------------------------ Massenentfernung
ck = Check("Massenentfernung")
code, cl = table(2, bot=True)
for c in cl:
    for x in lib_cards(code, c, lambda x: "Creature" in x["t"], 3):
        act(code, c, "move", id=x["id"], to="bf")
art = lib_cards(code, A, lambda x: "Artifact" in x["t"] and "Creature" not in x["t"], 1)
for x in art:
    act(code, A, "move", id=x["id"], to="bf")
r = act(code, A, "wipe", what=["creature"], src="Wrath of God")
ck(not r.get("error"), "ausführen", r.get("error"))
v = view(code, A)
ck(not any("Creature" in c["t"] for c in v["seats"][0]["bf"]), "eigene Kreaturen sofort weg")
ck(all(any(c["id"] == x["id"] for c in v["seats"][0]["bf"]) for x in art), "eigenes Artefakt bleibt")
ck(not any("Creature" in c["t"] for c in v["seats"][2]["bf"]), "Computer bestätigt selbst")
pr = [p for p in v["prompts"] if p["kind"] == "wipe" and p["to"] == 1 and p["state"] == "open"]
ck(len(pr) == 1 and len(pr[0]["ids"]) == 3, "Rückfrage an Bert mit seinen Kreaturen", pr)
if pr:
    keep = pr[0]["ids"][:1]
    act(code, B, "answer", pid=pr[0]["id"], act="do", keep=keep)
    left = [c["id"] for c in view(code, B)["seats"][1]["bf"] if "Creature" in c["t"]]
    ck(left == keep, "Bert nimmt eine Karte aus (unzerstörbar)", left)
ck(act(code, A, "wipe", what=[]).get("error"), "ohne Auswahl Fehlermeldung")
log = [str(l) for l in view(code, A, full=True)["log"]]
ck(any("Massenentfernung durch Wrath of God" in l for l in log) and any("räumt ab" in l for l in log), "Protokoll")
fails += ck.done()

print("FEHLER:", fails) if fails else print("alle Tisch-Tests ok")
sys.exit(1 if fails else 0)
