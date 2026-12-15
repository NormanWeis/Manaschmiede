"""Server-Tests für die Übersicht am Online-Tisch (Version 91).

Prüft die Daten, auf denen die Anzeige aufbaut: Die Rückfrage „Willst du reagieren?“ verweist auf die Karte auf dem
Stapel (dort mit Name und Bild), getappte Länder kommen mit ihrem Zustand beim Mitspieler an, und die Seite enthält
den Stapel der getappten Länder und die Bewegungen ohne Backslashes im eingebetteten JavaScript/CSS.

Aufruf:  python tests/test_tischbild.py
"""
import os, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ot_lib
from ot_lib import start_server, P, act, view, precon, client_id, Check

base = start_server()
A, B = client_id("anna"), client_id("bert")
PRE = precon(os.environ.get("CDB_TEST_PRECON", "Test Dragons"))

code = P("/api/ot_create", client=A, name="Anna", seats=2, life0=40)["code"]
P("/api/ot_join", code=code, client=B, name="Bert")
for c in (A, B):
    act(code, c, "deck", kind="precon", id=PRE)
    act(code, c, "ready")
act(code, A, "start")
for c in (A, B):
    act(code, c, "keep")
v = view(code, A)
me = v["active"]; cur = [A, B][me]; other = [A, B][1 - me]

# ------------------------------------------------------------------ Stapelkarte zur Rückfrage
ck = Check("Stapelkarte")
spell = [x for x in act(code, cur, "search")["peek"] if "Land" not in x["t"] and x["m"]][0]
act(code, cur, "move", id=spell["id"], to="hand")
act(code, cur, "play", id=spell["id"])
vo = view(code, other)
pr = [p for p in vo["prompts"] if p["kind"] == "react" and p["state"] == "open"]
ck(len(pr) == 1, "Mitspieler wird gefragt")
st = [c for c in vo["stack"] if c["id"] == pr[0].get("stack")]
ck(len(st) == 1, "Rückfrage verweist auf die Karte auf dem Stapel", pr[0])
ck(st and st[0]["n"] == spell["n"] and "i" in st[0], "Stapelkarte hat Name und Bildfeld", st)
act(code, other, "reply", pid=pr[0]["id"], r="pass")

# ------------------------------------------------------------------ getappte Länder
ck2 = Check("Länder")
lands = [x for x in act(code, cur, "search")["peek"] if "Land" in x["t"]][:3]
for x in lands:
    act(code, cur, "move", id=x["id"], to="bf")
for x in lands[:2]:
    act(code, cur, "tap", id=x["id"])
vo = view(code, other)
bf = {c["id"]: c for c in vo["seats"][me]["bf"]}
ck2(all(bf[x["id"]]["tap"] for x in lands[:2]), "zwei Länder getappt, auch beim Mitspieler")
ck2(not bf[lands[2]["id"]]["tap"], "drittes Land ungetappt")

# ------------------------------------------------------------------ Seite
ck3 = Check("Seite")
html = ot_lib._opener.open(base + "/", timeout=30).read().decode("utf-8")
for name in ("function otPile(", "function otMotion(", "otrcard", "@keyframes otlunge", "prefers-reduced-motion"):
    ck3(name in html, "Seite enthält " + name)
for name in ("function otPile(", "function otMotion("):
    k = html.find(name)
    seg = html[k:html.find("// --- Karte", k)]
    ck3(seg and chr(92) not in seg, "kein Backslash in " + name)
ck3("Getappte Länder" in html, "Titel des Stapels vorhanden")

fails = ck.done() + ck2.done() + ck3.done()
sys.exit(1 if fails else 0)
