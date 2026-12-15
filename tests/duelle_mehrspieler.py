"""Mehrspieler-Partien: der Tester gegen zwei oder drei Computer-Gegner, mit derselben Regelprüfung wie in
test_computer_duelle.py – für jeden Computer-Platz einzeln (Version 87).

Zählt zusätzlich, wen die Computer angreifen und warum („größte Bedrohung“, „Angriff ist wohl tödlich“), ob sie
Spieler angreifen, die schon ausgeschieden sind, und wie oft sie Massenentfernung wirken.
Braucht die echte Kartendatenbank (läuft nicht in tests/alle.py):

    CDB_TEST_DB=/pfad/cards.db python tests/duelle_mehrspieler.py
    Optionen: DUELLE=8 (Anzahl Partien), SPIELER=3 oder 4 (Plätze insgesamt), DUELLE_LOG=/ordner
Rückgabewert 0, wenn keine Regelverstöße oder Fehler gefunden wurden.
"""
import collections, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_computer_duelle as T  # noqa: E402

N = int(os.environ.get("DUELLE", "8"))
SEATS = max(3, min(6, int(os.environ.get("SPIELER", "3"))))
OUT = os.environ.get("DUELLE_LOG", "")
ST = collections.Counter()

_check = T.check_bot


def spy(before, after):
    _check(before, after)
    B = T.GAME["bot"]
    nm = after["seats"][B]["name"]
    out = {s["name"] for s in before["seats"] if s["conceded"]}
    for ver, turn, text, who in [l for l in after["log"] if l[0] > before["ver"]]:
        if who != B:
            continue
        m = re.match(re.escape(nm) + r" wählt (.+) als Angriffsziel: (.+)\.$", text)
        if m:
            ST["Ziel: " + m.group(2)] += 1
            ST["Ziel Tester" if m.group(1) == "Tester" else "Ziel anderer Computer"] += 1
        m = re.match(re.escape(nm) + r" greift (.+?) an: ", text)
        if m:
            ST["Angriffe"] += 1
            if m.group(1) in out:
                T.note("regel", f"{nm} greift {m.group(1)} an, obwohl der Spieler schon ausgeschieden ist.")
        if re.match(re.escape(nm) + r": Massenentfernung", text):
            ST["Massenentfernung"] += 1
        if re.match(re.escape(nm) + r" zielt auf ", text):
            ST["Ziel gewählt"] += 1


T.check_bot = spy


def main():
    if not os.environ.get("CDB_TEST_DB"):
        sys.exit("Bitte CDB_TEST_DB auf eine Kopie der echten Kartendatenbank setzen.")
    T.start_server()
    pre = [x for x in T.G("/api/precons?q=") if x.get("id")]
    T.rnd.shuffle(pre)
    k = SEATS
    results = []
    for nr in range(1, N + 1):
        ds = [pre[(k * nr + i) % len(pre)] for i in range(k)]
        print(f"Partie {nr}: Tester ({ds[0]['name']}) gegen " + ", ".join(d["name"] for d in ds[1:]), flush=True)
        res = T.play_game(nr, ds[0], ds[1], tuple(ds[2:]))
        print("  ->", json.dumps({x: res[x] for x in ("winner", "rounds", "lives", "secs")}, ensure_ascii=False), flush=True)
        results.append(res)
    if OUT:
        with open(os.path.join(OUT, "mehrspieler.json"), "w", encoding="utf-8") as f:
            json.dump({"results": results, "findings": T.FIND, "stats": dict(ST)}, f, ensure_ascii=False, indent=1)
    bad = [f for f in T.FIND if f["kind"] in ("regel", "fehler")]
    wins = collections.Counter(r["winner"] for r in results)
    print("Zählung:", json.dumps(dict(ST), ensure_ascii=False))
    print("Sieger:", json.dumps(dict(wins), ensure_ascii=False))
    print(f"Mehrspieler-Duelle ({SEATS} Plätze): {len(results)} Partien; {len(bad)} Regelverstöße/Fehler, {len(T.FIND) - len(bad)} Hinweise")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
