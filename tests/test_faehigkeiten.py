"""Server-Tests für Version 92: Fähigkeiten-Auswahl in „Neu hier“ und Korrekturen aus dem Funktionstest.

Prüft die Liste aller Schlüsselwort-Fähigkeiten (Regel 702) mit deutschen Namen und Kennzeichen für ältere
Fähigkeiten, die Einzelansicht mit Regeltext und Kartenzahl, die Warnung der Deckansicht bei Karten außerhalb der
Farbidentität, den Arena-Export doppelseitiger Karten (nur Vorderseite) und die Seite ohne Backslashes im neuen
JavaScript.

Aufruf:  python tests/test_faehigkeiten.py
"""
import os, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ot_lib
from ot_lib import start_server, P, G, Check

base = start_server()
fails = 0

# ------------------------------------------------------------------ Liste aller Fähigkeiten
ck = Check("Fähigkeitenliste")
k = G("/api/keywords")
items = {x["num"]: x for x in k.get("items", [])}
ck(not k.get("error"), "Liste ohne Fehler", k.get("error"))
ck("702.1" not in items, "702.1 (Allgemeines) ist keine Fähigkeit")
ck("702.25a" not in items, "Unterregeln stehen nicht in der Liste")
ck(items.get("702.9", {}).get("de") == "Flugfähigkeit", "Flying heißt deutsch Flugfähigkeit", items.get("702.9"))
fl = items.get("702.25", {})
ck(fl.get("en") == "Flanking" and fl.get("de") == "Flankenangriff", "Flanking / Flankenangriff", fl)
ck(fl.get("old") is True, "Flankenangriff ist als ältere Fähigkeit markiert")
ck(items.get("702.9", {}).get("old") is False, "Flugfähigkeit ist nicht als alt markiert")
ck(items.get("702.196", {}).get("en") == "Beam me up", "Fähigkeit ohne deutsche Daten erscheint mit englischem Namen")
fails += ck.done()

# ------------------------------------------------------------------ Einzelansicht
ck = Check("Fähigkeit")
r = G("/api/keyword?num=702.25")
ck(r.get("en") == "Flanking" and "Blocker" in r.get("text", ""), "deutsche Erklärung vorhanden", r)
ck([x["num"] for x in r.get("rules", [])] == ["702.25a", "702.25b"], "offizieller Regeltext mit Unterregeln", r.get("rules"))
ck(r.get("cards") == 1 and r.get("examples") == ["Test Knight"], "Kartenzahl und Beispiel", (r.get("cards"), r.get("examples")))
r = G("/api/keyword?num=702.9")
ck(r.get("cards", 0) >= 3, "mehrere Karten mit Flugfähigkeit", r.get("cards"))
ck(G("/api/keyword?num=702.196").get("cards") == 0, "Fähigkeit ohne Karten: Zahl 0")
ck("error" in G("/api/keyword?num=abc"), "ungültige Nummer wird abgelehnt")
ck("error" in G("/api/keyword?num=702.999"), "unbekannte Regel wird gemeldet")
fails += ck.done()

# ------------------------------------------------------------------ Farbidentität in der Deckansicht
ck = Check("Farbidentität")
r = P("/api/deck_view", commander="Test Warleader", list="1 Test Drake\n1 Test Knight\n98 Mountain")
notes = r.get("notes", [])
ck(any("Farbidentität" in n and "Test Drake" in n for n in notes), "Deckansicht meldet Karte außerhalb der Farbidentität", notes)
ck(not any("Farbidentität" in n and "Test Knight" in n for n in notes), "passende Karte wird nicht gemeldet", notes)
r = P("/api/deck_view", commander="Test Dragonlord", list="1 Test Drake\n99 Island")
ck(not any("Farbidentität" in n for n in r.get("notes", [])), "Fünffarbiger Commander: keine Meldung", r.get("notes"))
fails += ck.done()

# ------------------------------------------------------------------ Arena-Export
ck = Check("Arena-Export")
e = P("/api/export", fmt="arena", list="1 Test Inversion // Test Skyruins\n1 Test Knight\n98 Mountain", commander="Test Dragonlord", name="T")
lines = e.get("text", "").split("\n")
ck(any(l.strip() == "1 Test Inversion" for l in lines), "doppelseitige Karte nur mit Vorderseite", lines[:6])
im = P("/api/import", text=e.get("text", ""), filename=e.get("filename", "t.txt"))
ck(not im.get("missing"), "Arena-Liste wird wieder vollständig erkannt", im.get("missing"))
fails += ck.done()

# ------------------------------------------------------------------ Seite
ck = Check("Seite")
html = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(base + "/", timeout=30).read().decode("utf-8")
ck('id=kwsel' in html and 'id=kwout' in html, "Auswahl und Ausgabefeld in „Neu hier“")
i = html.find("// ---- Neu hier: alle Schlüsselwort-Fähigkeiten")
j = html.find("async function rules(q)", i)
ck(i > 0 and j > i and "\\" not in html[i:j], "neues JavaScript ohne Backslashes")
fails += ck.done()

print("Fähigkeiten und Funktionstest: " + ("alles ok" if not fails else f"{fails} Fehler"))
sys.exit(1 if fails else 0)
