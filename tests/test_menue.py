"""Tests für die Menüführung (Version 94) und das Commander-Bild am Online-Tisch.

Prüft die ausgelieferte Seite: 5 Gruppen (Start, Lernen, Decks, Karten, Spielen) mit Unterpunkten, jede Seite ist
über einen Unterpunkt erreichbar, Sprungziele existieren, Einsteiger- und Profi-Ansicht, Tastenkürzel, englische
Übersetzungen, keine Backslashes im eingebetteten JavaScript. Am Tisch: die Ansicht liefert Commander mit Bild,
und die Seite enthält Hintergrund und Schalter.

Aufruf:  python tests/test_menue.py
"""
import json, os, re, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ot_lib
from ot_lib import start_server, P, act, view, precon, client_id, Check

base = start_server()
html = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(base + "/", timeout=30).read().decode("utf-8")
ck = Check("Menü")

i = html.index("const NAVG=[")
nav_js = html[i:html.index("function buildMobNav", i)]
ck("\\" not in nav_js, "keine Backslashes im Menü-Code")
groups = re.findall(r"\{k:'(\w+)',i:'[^']*',t:'([^']*)'", nav_js)
ck([g[1] for g in groups] == ["Start", "Lernen", "Decks", "Karten", "Spielen"], "fünf Gruppen in fester Reihenfolge", groups)
items = re.findall(r"\['(\w*)','([^']+)','([^']+)'(?:,(\d))?(?:,'([^']+)')?\]", nav_js)
pages = set(re.search(r"const PAGES=\[([^\]]*)\]", html).group(1).replace("'", "").split(","))
ck(pages <= {it[0] for it in items}, "jede Seite hat einen Unterpunkt", pages - {it[0] for it in items})
for it in items:
    sel = it[4]
    if sel and sel.startswith("#"):
        ck(f"id={sel[1:]}" in html, f"Sprungziel {sel} vorhanden")
    elif sel == ".kwpick":
        ck("class=kwpick" in html, "Sprungziel Fähigkeiten vorhanden")
ck(sum(1 for it in items if it[3] == "1") >= 4, "seltene Werkzeuge sind als fortgeschritten markiert")
ck("Mehr für Fortgeschrittene …" in html and "⚡ Profi-Ansicht" in html and "🎓 Einsteiger-Ansicht" in html, "beide Ansichten umschaltbar")
ck("Kennst du Magic und Commander schon?" in html, "Frage beim ersten Besuch")
ck("e.altKey" in html and "e.key=='/'" in html, "Tastenkürzel Alt+1…5 und /")
ck("<nav id=mainnav" in html and "<nav id=subnav" in html and "<nav id=mobnav" in html, "Leisten für PC und Handy")
ck("☰ Mehr" not in nav_js and "MOBMORE" not in html, "altes „Mehr“-Menü entfernt")
import base64, zlib
src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server", "commander_db.py"), encoding="utf-8").read()
EN = json.loads(zlib.decompress(base64.b64decode(re.search(r'I18N_Z = "([^"]*)"', src).group(1))))
TXT = EN["t"]
for de, en in [("Spielen", "Play"), ("Mehr für Fortgeschrittene …", "More for advanced players …"), ("🎓 Ich bin neu, führ mich", "🎓 I'm new, guide me"),
               ("Commander des aktiven Spielers im Hintergrund", "Active player's commander in the background")]:
    ck(TXT.get(de) == en, f"englisch: {en}", TXT.get(de))
ck(any("Beginner or pro view" in v for v in EN["b"].values()), "Hilfe-Abschnitt übersetzt")

# ------------------------------------------------------------------ Commander-Bild am Tisch
ck2 = Check("Commander-Bild")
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
v = view(code, B)
cm = [c for c in v["seats"][v["active"]]["cz"] if c.get("cmd")]
ck2(cm and "i" in cm[0] and cm[0]["n"], "Mitspieler sieht den Commander des aktiven Spielers mit Bildfeld", cm)
j = html.index("function otCmdBg")
ck2("\\" not in html[j:j + 1500], "keine Backslashes im Hintergrund-Code")
ck2("/art_crop/" in html[j:j + 1500] and "#otbg{" in html, "Ausschnitt des Kartenbilds als Hintergrund")
ck2("cmdbg:true" in html and "Commander des aktiven Spielers im Hintergrund" in html, "abschaltbar unter Ansicht, standardmäßig an")
ck2("!OTS.hc" in html[j:j + 1500], "bei hohem Kontrast kein Hintergrund")
ck2("prefers-reduced-motion:reduce){#otbg" in html, "ohne Überblendung bei „Bewegung reduzieren“")

sys.exit(1 if (ck.done() + ck2.done()) else 0)
