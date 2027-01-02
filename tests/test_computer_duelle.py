"""Simulationsduelle gegen den Computer-Gegner des Online-Tischs, mit Regelprüfung jeder Computer-Aktion.

Die Testseite („Tester“) spielt regeltreu: ein Land je Zug, Kosten nur mit ungetappten Manaquellen ohne
Einsatzverzögerung, Angriffe nur mit Kreaturen ohne Einsatzverzögerung, Zweikämpfe werden verrechnet, Handkartenlimit 7.
Nach jeder eigenen Aktion prüft der Test, was der Computer getan hat: höchstens ein Land je Zug, ausreichend Mana
in den richtigen Farben (mit Commander-Steuer), keine Manaquellen mit Einsatzverzögerung oder getappt ins Spiel
gekommene Länder, keine Angriffe mit Einsatzverzögerung oder Verteidiger, Blocks (Flieger, Bedrohlich, getappt),
tote Kreaturen weggeräumt, Handkartenlimit, genau eine gezogene Karte je Zug, jeder eigene Auslöser ausgeführt oder gemeldet.

Aufruf:  python tests/test_computer_duelle.py                 (3 Partien mit der Testdatenbank)
         CDB_TEST_DB=/pfad/cards.db DUELLE=10 python tests/test_computer_duelle.py   (echte Precons)
Rückgabewert 0, wenn keine Regelverstöße oder Fehler gefunden wurden. Hinweise werden nur ausgegeben.
Mit DUELLE_LOG=/ordner werden Protokolle je Partie und ergebnis.json dort abgelegt.
"""
import itertools, json, os, random, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ot_lib import start_server, P, G  # noqa: E402
import bibliothek  # noqa: E402

OUT = os.environ.get("DUELLE_LOG", "")
N_GAMES = int(os.environ.get("DUELLE", "10" if os.environ.get("CDB_TEST_DB") else "3"))
MAX_ROUNDS = 45
SEED = int(os.environ.get("SEED", "79"))
rnd = random.Random(SEED)
ME = "7465737465720000aaaa"  # gültige Kennung (hex)


def act(op, **a):
    r = P("/api/ot_act", code=CODE, client=ME, op=op, args=json.dumps(a))
    if r.get("error") and not r.get("wait") and "Partie läuft gerade nicht" not in r["error"] and "verbietet das" not in r["error"] and "kannst du keine Zauber wirken" not in r["error"] and ": In diesem Kampf d" not in r["error"] and "muss geblockt werden, wenn du kannst" not in r["error"]:  # nach Spielende: keine Rückfrage mehr offen
        note("fehler" if str(r["error"]).startswith(("Fehler:", "Interner Fehler")) else "tester", f"Eigene Aktion {op} abgelehnt: {r['error']}", a)
    return r


BILDPOS = [0]


def bilder():
    """Ansichten nach jedem Schritt der Computer seit der letzten Abfrage (nur im Mehrspieler, siehe zwischenbilder.py)."""
    dn = os.environ.get("CDB_TEST_BILDER")
    if not dn or not os.path.exists(dn):
        return []
    with open(dn, "rb") as f:
        f.seek(BILDPOS[0])
        zeilen = f.read().decode("utf-8").splitlines()
        BILDPOS[0] = f.tell()
    return [json.loads(z) for z in zeilen]


def view():
    return P("/api/ot_get", code=CODE, client=ME, since=0, wait=0, full=1)


# ------------------------------------------------------------------ Kartenwissen (Oracle-Texte aus der Datenbank)
TX = {}
TX["New Planet"] = {"type": "Land — Planet", "text": "{T}: Add one mana of any color.", "mana": "", "pt": "", "loy": ""}  # Stable Wormhole (Version 444)


def tx(names):
    need = [n for n in dict.fromkeys(names) if n and n not in TX]
    for i in range(0, len(need), 300):
        r = P("/api/card_texts", code=CODE or "", names=json.dumps(need[i:i + 300])).get("cards", {})
        for n in need[i:i + 300]:
            TX[n] = r.get(n) or {"type": "", "text": "", "mana": "", "pt": "", "loy": ""}


def T(c):
    if c["n"].endswith(" (Dragon 4/4)"):  # Will of the Temur: Kopie, zusätzlich Drache 4/4 mit Flugfähigkeit (Regel 707.2, Version 315)
        o = T({"n": c["n"][:-13]})
        return {**o, "pt": "4/4", "text": "Flying\n" + o.get("text", "")}
    mt_ = re.fullmatch(r"(.+) \[(.+)\]", c["n"])
    if mt_:  # Exchange of Words (Version 390): Textfeld einer anderen Karte
        return {**T({"n": mt_.group(1)}), "text": front(T({"n": mt_.group(2)}), "text")}
    mk_ = re.fullmatch(r"(.+) [(](\d+/\d+)[)]", c["n"])
    if mk_ and c.get("tok"):  # Kopie mit anderen Werten (Eternalize, Version 392)
        return {**T({"n": mk_.group(1)}), "pt": mk_.group(2)}
    mv_ = re.fullmatch(r"(.+?) [(]verschmolzen: (.+)[)]", c["n"])
    if mv_:  # Mutate (Version 399): oben liegt die erste Karte, alle Texte gelten
        teile_ = [mv_.group(1)] + mv_.group(2).split(" + ")
        o = T({"n": teile_[0]})
        return {**o, "text": chr(10).join(front(T({"n": q}), "text") for q in teile_)}
    if c["n"].endswith(" (beide Türen)"):  # Raum mit zwei offenen Türen (Regel 709.5)
        o = T({"n": c["n"][:-len(" (beide Türen)")]})
        return {**o, "text": o.get("text", "").replace(chr(10) + "//" + chr(10), chr(10))}
    if re.search(r" [(](?:Land|Forest|Aura)[)]$", c["n"]) and c.get("t"):  # Imprisoned in the Moon, Song of the Dryads, Harold and Bob
        return {"type": c["t"], "text": "{T}: Add {C}." if c["n"].endswith("(Land)") else "", "mana": "", "pt": "", "loy": ""}
    tx([c["n"]])
    return TX[c["n"]]


BASIC = {"Plains": "W", "Island": "U", "Swamp": "B", "Mountain": "R", "Forest": "G", "Wastes": "C"}


def is_land(c):
    return "Land" in c["t"] and "Creature" not in c["t"]


def is_creature(c):
    return "Creature" in c["t"] or bool(c.get("fd"))  # verdeckt: 2/2-Kreatur (Regel 708.2a)


def attached(c):
    """Auren/Ausrüstungen auf dem Spielfeld, die an c hängen (Feld „att“ der Ansicht)."""
    v = LAST.get("v")
    return [x for s in (v["seats"] if v else []) for x in s["bf"] if x.get("att") == c.get("id") and not x["fd"]]


def kw(c, word):
    if (c.get("eot") or {}).get("noab"):
        return False  # Turn to Frog (Version 164)
    if word == "Flying" and (c.get("eot") or {}).get("noflug"):
        return False  # Fear of Falling (Version 463)
    if word == "Flying" and serra(c) and not (c.get("eot") or {}).get("noab"):
        return True
    if c.get("aurab"):  # Curious Colossus (Version 497): hat alle Fähigkeiten verloren
        return any(k.lower() == word.lower() for k in (c.get("eot") or {}).get("kw", []) + (c.get("kwc") or [])) or \
            any(re.search(r"(?i)\b(?:has|and) " + word + r"\b", T(a_).get("text", "") or "") for a_ in attached(c) if a_["id"] == c["aurab"] or c.get("aurabalt") is not None and a_["id"] not in c["aurabalt"])  # Version 534: nur die Aura selbst, frühere Ausrüstung nicht (Regel 613.7); Darksteel Mutation verleiht Unzerstörbar
    if any(re.search(r"loses all (?:other )?abilities", T(a_).get("text", ""), re.I) for a_ in attached(c)) and word not in ("Indestructible",):
        return False  # Darksteel Mutation (Version 433)
    if any(k.lower() == word.lower() for k in (c.get("eot") or {}).get("kw", []) + (c.get("kwg") or []) + (c.get("kwc") or []) + (c.get("paarkw") or [])):
        return True  # dauerhaft verliehene Schlüsselwörter und Schlüsselwortmarken (Storm of Souls, Version 262)
    if not c.get("fd") and re.search(r"(^|\n|, )" + word + r"\b", re.sub(r"(?m)^(?:At|When|Whenever) .*$", "", T(c).get("text", "") or ""), re.I):
        return True  # Auslöserzeilen zählen nicht: Akroma, Vision of Ixidor zählt Schlüsselwörter nur auf (Version 501)
    for m in re.finditer(r"(?m)^(\d+)\+ \| (.+)$", T(c).get("text", "") or ""):  # Station (Version 392): Schlüsselwörter ab N Charge-Marken
        if max(0, c.get("cnt") or 0) + ((c.get("nc") or {}).get("charge") or 0) >= int(m.group(1)) and re.search(r"\b" + word + r"\b", m.group(2), re.I):
            return True
    if "Legendary" in c.get("t", "") and any(re.search(r"As long as equipped creature is legendary, it has [^.]*[^a-z]" + word + r"[^a-z]", T(a).get("text", "") or "", re.I) for a in attached(c)):
        return True  # Hero's Heirloom (Version 501)
    return any(re.search(r"\b" + word + r"\b", m.group(1), re.I) for a in attached(c)
               for m in re.finditer(r"(?:^|\n|\. )(?:Enchanted|Equipped) creature (?:gets [+-]\d+/[+-]\d+ and )?has ([^\n.]+)", T(a).get("text", "")))


GEB_KW = {"flying", "first strike", "double strike", "vigilance", "trample", "haste", "reach", "deathtouch", "lifelink", "menace", "defender", "indestructible", "hexproof",
             "shroud", "fear", "intimidate", "skulk", "shadow", "horsemanship", "wither", "infect", "changeling"}
GEB_ADJ = {"attacking", "blocking", "tapped", "untapped", "legendary", "nonlegendary", "nontoken", "token", "modified", "enchanted", "equipped", "white", "blue", "black", "red", "green",
              "colorless", "multicolored", "monocolored", "artifact", "enchantment", "snow", "nonartifact", "nonblack", "nonwhite", "nonland", "commander", "historic", "outlaw"}
GEB_RX = re.compile(r"^(?:[A-Z][^—.]{1,30} — )?(?:(As long as [^,.]+|During your turn), )?((?:[A-Za-z+0-9][A-Za-z'+/0-9-]*,? ){0,16}?[A-Za-z]+) (?:also )?"
                       r"(?:(?:gets? ([+-](?:\d+|X))/([+-](?:\d+|X))(, where X is the number of [^.]+| for each [^.]+?)?)?(?:,? and )?(?:(?:have|has) ([^.\"]+?))?|(can't be blocked)(?: by creatures with power (\d+) or greater)?)"
                       r"( as long as [^.]+)?(?: and can't be blocked by [^.]+)?\.(?: |$)")
GEB_CACHE = {}
GEB_PL = {"wolves": "Wolf", "elves": "Elf", "dwarves": "Dwarf", "zombies": "Zombie", "faeries": "Faerie", "allies": "Ally", "mercenaries": "Mercenary", "thalakos": "Thalakos", "merfolk": "Merfolk",
             "treefolk": "Treefolk", "samurai": "Samurai", "kithkin": "Kithkin", "vedalken": "Vedalken", "eldrazi": "Eldrazi", "wolfwolves": "Werewolf", "werewolves": "Werewolf", "mice": "Mouse",
             "foxes": "Fox", "phoenixes": "Phoenix", "sphinxes": "Sphinx", "octopuses": "Octopus", "fungi": "Fungus", "fish": "Fish", "cyclopes": "Cyclops", "harpies": "Harpy", "moonfolk": "Moonfolk",
             "eldrazis": "Eldrazi", "myr": "Myr", "naga": "Naga", "nagas": "Naga", "yetis": "Yeti", "oxen": "Ox", "ponies": "Pony", "jellyfish": "Jellyfish"}


def geb_wer(t):
    """„Other tapped Elf creatures you control with +1/+1 counters on them“ -> Filter oder None."""
    f = {"wer": "alle", "andere": False, "adj": [], "typ": [], "art": None, "zus": None, "gew": None}
    t = re.sub(r"^(?:Each other|All other) ", "Other ", t)
    einz = t.startswith(("Each ", "Other ")) and " other " not in t[6:]
    t = re.sub(r"^(?:Each|All) ", "", t)
    t = re.sub(r"^(?:c|C)reature that's attacking one of your opponents$|^Creatures attacking your opponents$", "Attacking creatures", t)
    if t.lower().startswith("other "):
        f["andere"], t = True, t[6:]
    t = re.sub(r"^(Other )?([Cc])reature you control that's an? ([A-Z]\w+) or (?:an? )?([A-Z]\w+)$", r"\1\3 and \4 creatures you control", t)
    m = re.search(r" that are (?:enchanted or equipped|equipped or enchanted)$", t)
    if m:
        f["zus"], t = "verziert", t[:m.start()]
    m = re.search(r" with (?:(an?|three or more) )?(\+1/\+1 )?counters? on (?:it|them)$| with (flying|defender|infect|first strike|menace|vigilance|trample)$| with (power|toughness|power or toughness) (\d+) or (less|greater)$", t)
    if m:
        f["zus"] = ("marke", 3 if m.group(1) == "three or more" else 1, bool(m.group(2))) if not (m.group(3) or m.group(4)) else ("kw", m.group(3)) if m.group(3) else ("wert", m.group(4), int(m.group(5)), m.group(6))
        t = t[:m.start()]
    m = re.search(r" of the chosen (type|color)$", t)
    if m:
        f["gew"], t = m.group(1), t[:m.start()]
    m = re.search(r" (you control|your opponents control|you don't control)$", t)
    if m:
        f["wer"], t = "du" if m.group(1) == "you control" else "gegner", t[:m.start()]
    m = re.search(r" of the chosen (type|color)$", t)
    if m:
        f["gew"], t = m.group(1), t[:m.start()]
    w = t.split()
    if not w or len(w) > 7:
        return None
    k = w[-1].lower()
    if k in ("creature", "creatures"):
        f["art"], w = "Creature", w[:-1]
    elif k in ("permanent", "permanents"):
        f["art"], w = "", w[:-1]
    elif k in ("artifacts", "enchantments", "lands", "planeswalkers", "vehicles"):
        f["art"], w = k[:-1].capitalize(), w[:-1]
    elif k in ("tokens", "token"):
        f["adj"].append("token")
        w = w[:-1]
        if w and w[-1].lower() == "creature":
            w = w[:-1]
        f["art"] = "Creature"
    elif k == "commanders":
        f["adj"].append("commander")
        f["art"], w = "Creature", w[:-1]
    elif k == "outlaws":
        f["adj"].append("outlaw")
        f["art"], w = "Creature", w[:-1]
    else:
        f["art"] = "Creature"
        if not w[-1][0].isupper() or not (k in GEB_PL or k.endswith("s") or einz):
            return None
        w[-1] = GEB_PL.get(k, w[-1][:-1] if k.endswith("s") else w[-1])
    for x in w:
        x = x.strip(",")
        if x in ("and", "or", "and/or"):
            continue
        if x.lower() in GEB_ADJ:
            f["adj"].append(x.lower())
        elif re.fullmatch(r"[Nn]on-[A-Z][a-z]+", x):
            f["adj"].append("non-" + x[4:])
        elif x[0].isupper() and len(x) > 2:
            f["typ"].append(GEB_PL.get(x.lower(), x[:-1] if x.endswith("s") and k not in ("creature", "creatures", "tokens", "token") and x[:-1] != "Colossu" else x))
        else:
            return None
    if " and " in t and len(f["typ"]) < 2:
        return None
    return f


def geb_regeln(text):
    """Alle dauerhaften Boni eines Kartentexts: [{wer…, p, t, je, kw, wenn, unbl}]."""
    r = GEB_CACHE.get(text)
    if r is not None:
        return r
    out = []
    for z in (text or "").split("\n//\n")[0].split("\n"):
        z = re.sub(r"\s*\([^)]*\)", "", z).strip()
        if not re.search(r"\b(?:gets?|have|has|can't be blocked)\b", z) or "until end of turn" in z or z[:4] in ("When", "At t", "This", "Ench", "Equi") and not re.match(r"Enchanted (?:creatures|permanents)|Equipped creatures", z):
            continue
        m = GEB_RX.match(z)
        if not m:
            continue
        gy = re.fullmatch(r"As long as this card is in your graveyard and you control an? (\w+)", m.group(1) or "")
        wer = geb_wer(m.group(2)[0].upper() + m.group(2)[1:] if m.group(2).split()[0] in ("creatures", "other", "each", "all", "nontoken", "attacking") else m.group(2))
        if not wer or not (m.group(3) or m.group(6) or m.group(7)):
            continue
        kws = []
        for k in re.split(r", and |, | and (?!from )", m.group(6) or ""):
            k = k.strip().lower()
            if k in GEB_KW:
                kws.append(k)
            elif k.startswith("protection from "):
                kws += ["protection from " + x for x in re.findall(r"from ([a-z ]+?)(?= and from |$)", k)]
        je = m.group(5) or ""
        je = je[len(", where X is the number of "):] if je.startswith(",") else je[len(" for each "):]
        p, t = [(0 if not x else (-1 if x[0] == "-" else 1) if x[1:] == "X" else int(x)) for x in (m.group(3), m.group(4))]
        if (m.group(3) or "")[1:] == "X" and not je or not (p or t or kws or m.group(7)):
            continue
        out.append({**wer, "p": p, "t": t, "je": je, "kw": kws, "wenn": [x.strip() for x in ((m.group(1) if not gy else "") or "", m.group(9) or "") if x and x.strip()],
                    "gy": gy.group(1) if gy else None, "unbl": (int(m.group(8)) if m.group(8) else 0) if m.group(7) else None})
    GEB_CACHE[text] = out
    return out


FARBW = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}
GEB_TIEFE = [0]


def geb_farben(c):
    if c.get("tok"):
        return TX.get(c["n"], {}).get("col") or ""
    return "".join(x for x in "WUBRG" if x in (c.get("m") or "").split(" // ")[0])


def geb_gilt(a, r, c, cards):
    """Version 440: Gilt der Bonus r der Karte a für c? None = kann der Prüfer nicht sagen (Bedingungen, Marken)."""
    t = (c.get("t") or front(T(c), "type") or "").split(" // ")[0]
    if r["andere"] and a.get("id") == c.get("id") or r["art"] and r["art"] not in t or r["gy"]:
        return False if not r["gy"] else None
    if r["typ"] and not any(re.search(r"\b" + x + r"\b", t) for x in r["typ"]):
        return None if c.get("evc") or "Changeling" in (T(c).get("text") or "") else False
    for x in r["adj"]:
        w = {"tapped": bool(c.get("tap")), "untapped": not c.get("tap"), "token": bool(c.get("tok")), "nontoken": not c.get("tok"), "commander": bool(c.get("cmd")), "legendary": "Legendary" in t,
             "nonlegendary": "Legendary" not in t, "artifact": "Artifact" in t, "enchantment": "Enchantment" in t, "nonartifact": "Artifact" not in t, "nonland": "Land" not in t,
             "colorless": None if c.get("tok") and not geb_farben(c) and "Artifact" not in t else not geb_farben(c)}.get(x, FARBW[x] in geb_farben(c) if x in FARBW else None)
        if not w:
            return w
    if r["gew"]:
        return (a.get("chosen") or "?") in t if r["gew"] == "type" else None
    if r["zus"]:
        if r["zus"][0] == "marke" and r["zus"][2]:
            return (c.get("cnt") or 0) >= r["zus"][1]
        return None
    if r["wenn"]:
        return None
    return True


def wirksam(a):
    """Text einer Karte, so weit er gerade gilt: „6+ | …“ ab so vielen Charge-Marken, Klassen ab ihrer Stufe (Version 533)."""
    t = T(a).get("text", "") or ""
    if a.get("aurab") or (a.get("eot") or {}).get("noab"):
        return ""  # Version 534: Inquisitor Greyfax unter Darksteel Mutation gibt keine Boni mehr
    if "+ | " not in t and ": Level " not in t:
        return t
    out, an, nc = [], True, a.get("nc") or {}
    for z in t.split("\n"):
        m = re.match(r"(\d+)\+ \| (.+)$", z)
        if m:
            an = nc.get("charge", 0) + (0 if "Creature" in a["t"] else max(0, a.get("cnt") or 0)) >= int(m.group(1))
        k = re.match(r"(?:\{[^}]+\})+: Level (\d+)", z)
        if k:
            an = a.get("lvl", 1) >= int(k.group(1))
        if an and not k:
            out.append(m.group(2) if m else z)
    return "\n".join(out)


def bedingt_eile(c):
    """Bloodghast: Eile, solange ein Gegner höchstens 10 Leben hat (Version 534)."""
    m = re.search(r"has haste as long as an opponent has (\d+) or less life", T(c).get("text", "") or "")
    return bool(m) and any(s["life"] <= int(m.group(1)) for s in LAST["v"]["seats"] if all(x["id"] != c["id"] for x in s["bf"]))


def serra(c):
    """Serra Ascendant: +5/+5 ab 30 Leben (Version 534)."""
    return 5 * any(s["life"] >= 30 and not demut(LAST["v"]) for s in LAST["v"]["seats"] if any(x["id"] == c["id"] for x in s["bf"])) if c["n"] in ("Serra Ascendant", "Serra Ascendant (Kopie)") else 0


def lord_kw(c, word, cards):
    """„Artifact creatures you control have haste“ (Alibou, Version 295) – wie ot_bot_has auf dem Server; seit Version 440 alle Boni, im Zweifel zugunsten des Computers."""
    if (c.get("eot") or {}).get("noab") or c.get("fd"):
        return False
    for a_ in cards:
        if a_.get("fd") or a_.get("zone") not in (None, "bf", "gy"):
            continue
        eigen = a_.get("seat") == c.get("seat")
        for r in geb_regeln(wirksam(a_)):
            if word.lower() not in r["kw"] or r["wer"] == "du" and not eigen or r["wer"] == "gegner" and eigen or (a_.get("zone") == "gy") != bool(r["gy"]):
                continue
            if geb_gilt(a_, r, c, cards) is not False:
                return True
    return False


def demut(v):
    """Liegt Humility offen im Spiel? Dann sind alle Kreaturen 1/1 ohne Fähigkeiten (Version 536)."""
    return any(c["n"] == "Humility" and not c.get("fd") for x in (v or {"seats": []})["seats"] for c in x["bf"])


def geb_pt(c):
    """Boni und Abzüge aller Karten auf dem Tisch für c: (p, t) oder None, wenn unklar."""
    v = LAST.get("v")
    o = c.get("seat") if c.get("seat") is not None else c.get("o")
    if not v or o is None or not is_creature(c):
        return 0, 0
    bp = bt = 0
    for k, s in enumerate(v["seats"]):
        for a in s["bf"]:
            if a.get("fd") or is_creature(a) and demut(v):
                continue
            for r in geb_regeln(wirksam(a)):
                if not (r["p"] or r["t"]) or r["wer"] == "du" and k != o or r["wer"] == "gegner" and k == o:
                    continue
                w = geb_gilt(a, r, c, ())
                if w is None or w and r["je"]:
                    return None
                if w:
                    bp, bt = bp + r["p"], bt + r["t"]
    return bp, bt


LAST = {}


GRUFT = {"all graveyards": lambda o, k: True, "your graveyard": lambda o, k: k == o, "your opponents' graveyards": lambda o, k: k != o}
KTYPEN = ("Artifact", "Battle", "Creature", "Enchantment", "Instant", "Kindred", "Land", "Planeswalker", "Sorcery")


def stern(c, text):
    """„*“ nach dem Kartentext, unabhängig vom Programm gerechnet; None, wenn der Prüfer den Ausdruck nicht kennt (Version 537)."""
    v, o = LAST.get("v"), c.get("o")
    m = re.search(r"(?m)^[^.\n\"]*?(?:power and toughness are each|power is|toughness is) equal to (?:\d+ plus )?(.+?)(?: and its toughness is equal to that number plus 1)?\.(?: |$)", text)
    if not v or o is None or not m or "toughness is equal to the" in text:
        return None
    x, n_ = m.group(1), len(v["seats"])
    gy = lambda w: [y["t"].split(" // ")[0] for k in range(n_) if k == o or not v["seats"][k].get("conceded") for y in v["seats"][k]["gy"] if GRUFT[w](o, k)]
    if x == "your life total":
        return v["seats"][o]["life"]
    if x == "the number of cards in your hand":
        return v["seats"][o]["n"]["hand"]
    a = re.fullmatch(r"the number of card types among cards in (.+)", x)
    if a and a.group(1) in GRUFT:
        return sum(any(w in t.split() for t in gy(a.group(1))) for w in KTYPEN)
    a = re.fullmatch(r"the number of (?:(artifact|creature|enchantment|instant|land|sorcery|instant and sorcery) )?cards in (.+)", x)
    if a and a.group(2) in GRUFT:
        return sum(not a.group(1) or any(w.capitalize() in t.split() for w in a.group(1).split(" and ")) for t in gy(a.group(2)))
    a = re.fullmatch(r"the number of (artifact|creature|enchantment|land)s (you control|your opponents control|on the battlefield)", x)
    if a and not any(y.get("fd") for s in v["seats"] for y in s["bf"]):
        return sum(a.group(1).capitalize() in y["t"].split(" // ")[0].split() for k, s in enumerate(v["seats"]) if not s.get("conceded") for y in s["bf"]
                   if a.group(2) == "on the battlefield" or (k == o) == (a.group(2) == "you control"))
    return None


def belebt_typ(v, typ):
    """Wird eine Karte dieses Typs am Tisch zur Kreatur (Opalescence, March of the Machines)? Unter Humility hat sie dann auch keinen Auslöser (Version 537)."""
    da = {y["n"] for s in v["seats"] for y in s["bf"] if not y.get("fd")}
    return "Opalescence" in da and "Enchantment" in typ and "Aura" not in typ or "March of the Machines" in da and "Artifact" in typ or "Starfield of Nyx" in da and "Enchantment" in typ


def belebt_pt(c):
    """Manawert als Grundwert unter Opalescence, Starfield of Nyx oder March of the Machines; None, wenn nichts davon gilt (Version 537)."""
    v = LAST.get("v")
    if not v or not is_creature(c) or c.get("fd") or c.get("anim") or not c.get("m") and not T(c).get("text"):
        return None
    druck_ = "Creature" in front(T(c), "type")  # Opalescence ändert auch Verzauberungen, die schon Kreaturen sind, March of the Machines nicht
    alle = [(k, y) for k, s in enumerate(v["seats"]) for y in s["bf"] if not y.get("fd")]
    for k, y in alle:
        if y["id"] == c["id"]:
            continue
        if y["n"] == "Opalescence" and "Enchantment" in c["t"] or y["n"] == "March of the Machines" and "Artifact" in c["t"] and not druck_ or y["n"] == "Starfield of Nyx" and "Enchantment" in c["t"] and k == c.get("o"):
            return mv((c.get("m") or "").split(" // ")[0])
    return None


def star(c, text):
    """„*“ wie auf der Karte beschrieben (… equal to the number of X you control / cards in hand / graveyard)."""
    v = LAST.get("v")
    if not v or c.get("o") is None:
        return 1
    s = v["seats"][c["o"]]
    if "equal to the number of face-down creatures on the battlefield" in text:  # Ixidron
        return sum(1 for x in v["seats"] for y in x["bf"] if y["fd"])
    m = re.search(r"equal to the number of ([\w -]+?) you control", text)
    if m:
        what = m.group(1)
        key = {"artifacts": "Artifact", "creatures": "Creature", "lands": "Land", "enchantments": "Enchantment"}.get(what.split()[-1]) \
            or what.split()[-1].rstrip("s").capitalize()
        hit = [x["n"] for x in s["bf"] if key in x["t"] and not x["fd"]]
        return len(set(hit)) if "differently named" in what else len(hit)
    if "equal to the number of cards in your hand" in text:
        return s["n"]["hand"]
    m = re.search(r"equal to the number of (creature )?cards in your graveyard", text)
    if m:
        return sum(1 for x in s["gy"] if not m.group(1) or "Creature" in x["t"])
    if "number of card types among cards in your opponents' graveyards" in text:
        return len({w for k, x in enumerate(v["seats"]) if k != c["o"] and not x.get("conceded") for y in x["gy"]
                    for w in ("Artifact", "Battle", "Creature", "Enchantment", "Instant", "Kindred", "Land", "Planeswalker", "Sorcery")
                    if w in y["t"].split(" // ")[0]})
    return stern(c, text)


def pt(c):
    if c.get("fd"):  # verdeckt: 2/2 ohne Text, Ausrüstung, Marken und Boni zählen (Regel 708.2a, Version 535)
        TX[""] = {"pt": "2/2", "text": "", "type": "Creature"}
        return pt(dict(c, n="", t="Creature", m="", fd=False))
    s = (T(c).get("pt") or "").split(" // ")[0]
    if c.get("dupl"):  # Duplicant (Version 535)
        y_ = next((y for x in (LAST.get("v") or {"seats": []})["seats"] for y in x["ex"] if y.get("id") == c["dupl"] and "Creature" in (y.get("t") or "")), None)
        s = front(T(y_), "pt") or s if y_ else s
    if (c.get("anim") or {}).get("pt"):
        s = c["anim"]["pt"]  # belebtes Artefakt (Cyberdrive Awakener, Version 253)
    if c.get("aurab") == "feige" and c.get("aurpt"):
        s = c["aurpt"]  # Curious Colossus (Version 497)
    bl_ = belebt_pt(c)
    if bl_ is not None:
        s = f"{bl_}/{bl_}"
        if demut(LAST.get("v")) or c.get("cnt"):
            return (-1, -1)  # Zeitstempel und Sammelmarken prüft test_effekte.py
    elif is_creature(c) and demut(LAST.get("v")):
        s = "1/1"  # Version 536
    for a in attached(c):  # Version 533: Darksteel Mutation und ähnliche Auren setzen die Grundwerte
        mg_ = re.search(r"Enchanted creature [^.\n]*?base power and toughness (\d+)/(\d+)", T(a).get("text", "") or "")
        s = f"{mg_.group(1)}/{mg_.group(2)}" if mg_ else s
    if not s:
        mn = re.search(r"\b(\d+)/(\d+)\b", c["n"])  # Token wie „Zombie 2/2“
        s = mn.group(0) if mn else ""
    m = re.fullmatch(r"\s*((?:\d+\+)?\*|[+-]?\d+)\s*/\s*((?:\d+\+)?\*|[+-]?\d+)\s*", s)
    if not m:
        return (0, 0) if not is_creature(c) else (1, 1)
    k_ = star(c, T(c).get("text", "")) if "*" in s else 0
    if k_ is None:
        return (-1, -1)  # Ausdruck, den der Prüfer nicht nachrechnet (Version 537)
    p, t = (int(v) if "*" not in v else k_ + (int(v[:-2]) if v.endswith("+*") else 0) for v in m.groups())
    k = c.get("cnt", 0) if is_creature(c) else max(0, c.get("cnt", 0))  # -1/-1-Marken zählen mit (Regel 122.3, Version 155)
    bp = bt = 0
    for a in attached(c):
        if re.search(r"(?:Enchanted|Equipped) creature gets [+-]\d+/[+-]\d+ for each", T(a).get("text", "")):
            return (-1, -1)  # Zählungen prüft test_effekte.py
        for mb in re.finditer(r"(?:^|\n|\. )(?:Enchanted|Equipped) creature gets ([+-]\d+)/([+-]\d+)", T(a).get("text", "").split("\n//\n")[0]):
            bp, bt = bp + int(mb.group(1)), bt + int(mb.group(2))
    ap, at = (w_ + serra(c) for w_ in anthem(c))
    if geb_pt(c) is None:
        return (-1, -1)  # Version 440: Zählung oder Bedingung, die der Prüfer nicht nachrechnet
    e = c.get("eot") or {}  # bis Zugende (Version 96), steht auch im Protokoll („bekommt +2/+2 bis Zugende“)
    return max(0, p + k + bp + ap + e.get("p", 0)), max(0, t + k + bt + at + e.get("t", 0))


def anthem(c):
    """Boni anderer Karten (Regel 613.4c); seit Version 440 über geb_pt, dazu Beastmaster Ascension."""
    v = LAST.get("v")
    if not v or c.get("seat") is None and c.get("o") is None:
        return 0, 0
    o = c.get("seat") if c.get("seat") is not None else c.get("o")
    bp, bt = geb_pt(c) or (0, 0)
    for a in v["seats"][o]["bf"]:
        if a["fd"]:
            continue
        txt = T(a).get("text", "").split("\n//\n")[0]
        for m in re.finditer(r"(?:^|\n)As long as [^,\n]+ has (\w+) or more \w+ counters on it, creatures you control get \+(\d+)/\+(\d+)\.", txt):
            need = int(m.group(1)) if m.group(1).isdigit() else NUMW.get(m.group(1), 99)
            if a.get("cnt", 0) >= need:  # Beastmaster Ascension (Version 84)
                bp, bt = bp + int(m.group(2)), bt + int(m.group(3))
    return bp, bt


NUMW = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


LANDTYP = {"Blood Moon": "R", "Magus of the Moon": "R", "Harbinger of the Seas": "U"}
LANDTYP_DAZU = {"Urborg, Tomb of Yawgmoth": "B", "Yavimaya, Cradle of Growth": "G", "Stormtide Leviathan": "U"}


def mana_of(c):
    """Mana eines Lands oder einer anderen Quelle, mit Karten, die Landtypen ändern (Regeln 305.7, 613.8; Version 534)."""
    out = mana_eigen(c)
    if not is_land(c):
        return out
    da = [x["n"] for v in [LAST.get("v")] if v for s in v["seats"] for x in s["bf"] if not x["fd"]]
    nur = [LANDTYP[n] for n in da if n in LANDTYP]
    if nur and "Basic" not in c["t"]:
        return [(1, "".join(nur))]
    dazu = "".join(LANDTYP_DAZU[n] for n in da if n in LANDTYP_DAZU and not (nur and n != "Stormtide Leviathan"))
    return out + [(1, "".join(dict.fromkeys("".join(f for n, f in out if n == 1) + dazu)))] if dazu else out  # eine Auswahl aus allen Farben


def mana_eigen(c):
    """Manafähigkeiten {T}: Add … -> Liste (Menge, Farben)."""
    if c.get("tok") and re.search(r"Treasure|Schatz", c["n"] + " " + c["t"]):
        return [(1, "WUBRG")]
    out = [(1, f) for n_, f in (("Victory Chimes", "C"), ("Spectral Searchlight", "WUBRG")) if c["n"] == n_]  # Version 396: „adds“ statt „Add“
    if c["id"] in STATE.get("evc", set()) and is_land(c):  # Everything-Marke (Omo): jede Landart, also jede Farbe (Regel 305.6)
        out.append((1, "WUBRG"))
    out += [(n_, "WUBRG") for n_ in STATE.get("amana", {}).get(c["id"], [])]  # Mana durch eine Aura (Settlement, Harold and Bob)
    if c["n"] == "Everywhere" and c.get("tok"):
        return [(1, "WUBRG")]  # Overlord of the Hauntwoods: Land mit allen Standardlandtypen
    if c["n"] == "Mutavault" and c.get("tok"):
        return [(1, "C")]  # Mutable Explorer (Version 497)
    if c["n"] == "Replicated Ring" and c.get("tok"):
        return [(1, "WUBRG")]  # Spielstein von Replicating Ring
    if re.search(r"(?m)^{T}, Tap an untapped creature you control: Add one mana of any color", T(c).get("text", "") or ""):
        out.append((1, "WUBRG"))  # Springleaf Drum (Version 412)
    for line in T(c).get("text", "").split("\n"):
        k = line.find("{T}: Add ")
        if k < 0:
            continue
        if "Spend this mana only" in line:
            continue
        if line.startswith("Max speed — ") and not any((s_.get("tempo") or 0) >= 4 for v_ in [LAST.get("v")] if v_ for s_ in v_["seats"] if any(x["id"] == c["id"] for x in s_["bf"])):
            continue  # Version 440: erst bei Tempo 4
        rest = line[k + 9:].split(".")[0]
        if "any color" in rest or "any one color" in rest or "of any type that" in rest:
            out.append((2 if "two mana" in rest else 3 if "three mana" in rest else 1, "WUBRG"))
            continue
        sym = re.findall(r"\{([WUBRGC])\}", rest)
        if sym:
            n = 1 if " or " in rest else len(sym)
            n -= sum(int(x) if x.isdigit() else 1 for x in re.findall(r"\{([0-9]+|[WUBRGC])\}", line[:k]))  # Filterland
            if n > 0:
                out.append((n, "".join(dict.fromkeys(sym))))
    if (not out or len(out) == len(STATE.get("amana", {}).get(c["id"], []))) and is_land(c):
        out += [(1, v) for k, v in BASIC.items() if k in c["t"]]
    if c.get("evc") and is_land(c):  # Everything-Marke (Omo, Version 253): jede Landart, also jede Farbe
        out = [(max([n for n, _ in out] or [1]), "WUBRG")]
    return out


def mana_feld(c, bf, hand):
    """Quellen, deren Menge vom Spielfeld abhängt (Version 406): Gaea's Cradle, Bloom Tender, Metalworker, Mana Confluence …"""
    t, z = T(c).get("text", "") or "", [y for y in bf if not y.get("fd")]
    m = re.search(r"{T}: Add {([WUBRGC])} for each (creature|artifact|enchantment|Goblin|Elf) you control", t)
    if m:
        return [(sum(1 for y in z if m.group(2).capitalize() in (y.get("t") or "")), m.group(1))]
    if "{T}: For each color among permanents you control, add one mana of that color" in t:
        f = {x for y in z for x in "WUBRG" if x in (y.get("m") or "").split(" // ")[0]}
        return [(len(f), "".join(sorted(f)))]
    if "Reveal any number of artifact cards in your hand. Add {C}{C} for each" in t:
        return [(2 * sum(1 for y in hand if "Artifact" in (y.get("t") or "")), "C")]
    if c["n"] == "Selvala, Heart of the Wilds":
        return [(max([int(y.get("pw") or 0) if str(y.get("pw") or "").isdigit() else 12 for y in z if is_creature(y)] or [1]), "WUBRG")]
    if "{T}: Add two mana in any combination of colors" in t:  # Sage of the Maze (Version 439)
        return [(2, "WUBRG")]
    if c["n"] == "Incubation Druid":
        return [(3 if (c.get("cnt") or 0) > 0 else 1, "WUBRGC")]
    if "any type that a land you control could produce" in t:
        return [(1, "WUBRGC")] if any("Land" in (y.get("t") or "") and y["n"] != c["n"] for y in z) else None
    if "Creature" in (c.get("t") or "") and "{T}: Add" not in t:
        for y in z:  # Cryptolith Rite, Enduring Vitality (Version 408)
            mk_ = re.search(r'(?m)^Creatures you control have "[{]T[}]: Add (one mana of any color|[{]G[}])[.]"', T(y).get("text", "") or "")
            if mk_:
                return [(1, "G" if "G" in mk_.group(1) else "WUBRG")]
    if c["n"] == "Urza's Saga":
        return [(1, "C")]
    mk_ = re.search(r"{T}, Remove an? [a-z]+ counter from this land: Add ([^.]+)[.]", t)  # Version 426: Vivid Creek, Gemstone Mine
    if mk_ and (c.get("cnt") or 0) > 0:
        sy_ = re.findall(r"[{]([WUBRGC])[}]", mk_.group(1))
        return [(len(sy_) or 1, "".join(dict.fromkeys(sy_)) or "WUBRG")]
    if c["n"] == "Gemstone Caverns" and STATE.get("glueck"):
        return [(1, "WUBRG")]  # mit Glücksmarke
    if c["n"] == "Ugin's Labyrinth":  # Version 508
        return [(2 if STATE.get("labor") else 1, "C")]
    if c["n"] == "Chrome Mox":
        return [(1, STATE["praeg"])] if STATE.get("praeg") else None
    if "{T}, Pay 1 life: Add one mana of any color" in t:
        return [(1, "WUBRGC" if "{T}: Add {C}" in t else "WUBRG")]  # Spire of Industry, Mana Confluence
    if "Add {C} for each Locus on the battlefield" in t:  # Cloudpost: auch Länder mit Everything-Marke sind Loci
        ids_ = {y["id"] for y in z}
        z = z + [y for v_ in [LAST.get("v")] if v_ for s in v_["seats"] if not s.get("conceded") for y in s["bf"] if not y.get("fd") and y["id"] not in ids_]  # Version 537: Loci aller Spieler
        da_ = {y["n"] for v in [LAST.get("v")] if v for s in v["seats"] for y in s["bf"] if not y.get("fd")} | {y["n"] for y in z}  # Version 536: durch Yavimaya auch Wald: {G} statt {C}{C}
        return [(max(1, sum(1 for y in z if "Locus" in (y.get("t") or "") or y["id"] in STATE.get("evc", set()) and is_land(y))), "WUBRGC" if c["id"] in STATE.get("evc", set()) else "C")]             + [(1, f_) for f_ in ["".join(LANDTYP_DAZU[n] for n in sorted(da_) if n in LANDTYP_DAZU)] if f_]
    if "{T}: Add one mana of any color among legendary creatures and planeswalkers you control" in t:
        f = {x for y in z if "Legendary" in (y.get("t") or "") and re.search("Creature|Planeswalker", y["t"]) for x in "WUBRG" if x in (y.get("m") or "").split(" // ")[0]}
        return [(1, "".join(sorted(f)))] if f else []
    return None


def enters_tapped(c):
    t = T(c).get("text", "")
    m = re.search(r"enters( the battlefield)? tapped", t)
    if not m:
        return False
    return not re.search(r"enters( the battlefield)? tapped unless|If you control two or more other lands|you may pay \d+ life|you may reveal", t)


def pips(cost):
    gen, col = 0, []
    for p in re.findall(r"\{([^}]+)\}", cost or ""):
        if p.isdigit():
            gen += int(p)
        elif p in ("X", "Y", "Z"):
            continue
        elif "/P" in p:  # Phyrexisch: Farbe oder 2 Leben -> nicht erzwingen
            continue
        else:
            cols = "".join(x for x in p if x in "WUBRGC")
            if re.match(r"\d/", p):  # {2/W}: Farbe oder 2 allgemein
                col.append(cols + "*")
            else:
                col.append(cols or "C")
    return gen, col


def mv(cost):
    gen, col = pips(cost)
    return gen + len(col)


def can_pay(cost, extra, sources):
    """sources: Liste (Menge, Farben). Reicht das für die Kosten?"""
    gen, col = pips(cost)
    gen += extra
    cap = [n for n, cols in sources]
    cols_ = [cols for n, cols in sources]
    need = sorted(col, key=lambda q: sum(1 for c in cols_ if any(x in c for x in q.strip("*"))))

    def fit(k, gen_):  # vollständige Suche: farbige Kosten den Quellen zuordnen (die gierige Wahl übersah Lösungen)
        if k == len(need):
            return sum(cap) >= gen_
        q = need[k]
        tried = set()
        for i, c in enumerate(cols_):
            if cap[i] > 0 and c not in tried and any(x in c for x in q.strip("*")):
                tried.add(c)
                cap[i] -= 1
                ok = fit(k + 1, gen_)
                cap[i] += 1
                if ok:
                    return True
        return q.endswith("*") and fit(k + 1, gen_ + 2)
    return fit(0, gen)


def andere_wahl(sources, wahl):
    """Quellen mit mehreren Manafähigkeiten: alle übrigen Zusammenstellungen (Urza's Power Plant mit Everything-Marke: {C}{C} oder eine Farbe)."""
    ks = [k for k in wahl if wahl[k] and k < len(sources)][:8]
    for w in itertools.product(*[[sources[k]] + wahl[k][:3] for k in ks]):
        v = list(sources)
        for k, q in zip(ks, w):
            v[k] = q
        yield v


def plan_pay(bf, cost, extra, tn, skip=None):
    """Eigene Bezahlung: nur ungetappte Quellen, Kreaturen ohne Einsatzverzögerung."""
    src = []
    for c in bf:
        if c["tap"] or c["fd"] or c["id"] == skip:
            continue
        if is_creature(c) and c.get("etb") == tn and not kw(c, "Haste"):
            continue
        opts = mana_of(c)
        if opts:
            n, cols = max(opts, key=lambda o: (o[0], len(o[1])))
            src.append({"id": c["id"], "n": n, "cols": cols, "land": is_land(c)})
    gen, col = pips(cost)
    gen += extra
    used, ids, spare = set(), [], 0
    for need in sorted(col, key=lambda q: sum(1 for s in src if any(x in s["cols"] for x in q.strip("*")))):
        cand = [s for s in src if s["id"] not in used and any(x in s["cols"] for x in need.strip("*"))]
        if not cand:
            if need.endswith("*"):
                gen += 2
                continue
            return None
        s = min(cand, key=lambda s: (len(s["cols"]), not s["land"], s["n"]))
        used.add(s["id"]); ids.append(s["id"]); spare += s["n"] - 1
    gen -= min(gen, spare)
    while gen > 0:
        cand = [s for s in src if s["id"] not in used]
        if not cand:
            return None
        s = min(cand, key=lambda s: (s["cols"] != "C", -s["n"], len(s["cols"]), not s["land"]))
        used.add(s["id"]); ids.append(s["id"]); gen -= s["n"]
    return ids


# ------------------------------------------------------------------ Befunde
FIND = []
GAME = {}


STATS = {"schritte": 0, "offen": 0}  # Version 533: geprüfte Schritte der Bibliothek, davon ohne genaue Zahl im Protokoll


def note(kind, text, data=None):
    FIND.append({"game": GAME.get("nr"), "round": GAME.get("round"), "kind": kind, "text": text, "data": data})
    print(f"  [{kind}] Partie {GAME.get('nr')}, Runde {GAME.get('round')}: {text}" + (f"  {json.dumps(data, ensure_ascii=False)[:300]}" if data else ""))


# ------------------------------------------------------------------ Prüfer für den Computer
def cards_by_id(v):
    out = {}
    for j, s in enumerate(v["seats"]):
        for k in ("bf", "gy", "ex", "cz", "hand"):
            for c in s.get(k, []):
                out[c["id"]] = dict(c, zone=k, seat=j)
    for c in v.get("stack", []):
        out[c["id"]] = dict(c, zone="st", seat=c["o"])
    return out


STATE = {}
# Mehrspieler (Version 87): jeder Computer-Platz hat seinen eigenen Prüf-Zustand; diese Schlüssel gehören dem Tester
SHARED = {"my", "my_tn", "fights_done", "bot_should_die", "dead_warned", "kampf_tn", "unz_vor"}
BST = {}


def _swap_out(b):
    BST[b] = {k: v for k, v in STATE.items() if k not in SHARED}


def _swap_in(b):
    for k in [k for k in STATE if k not in SHARED]:
        del STATE[k]
    STATE.update(BST.get(b, {}))
    GAME["bot"] = b


def per_bot(fn):
    """fn für jeden Computer-Platz mit dessen Prüf-Zustand aufrufen; danach ist wieder der erste Computer eingestellt."""
    bots = GAME.get("bots") or [GAME["bot"]]
    _swap_out(GAME["bot"])
    for b in bots:
        _swap_in(b)
        fn()
        _swap_out(b)
    _swap_in(bots[0])


def check_bibliothek(before, after, new_log):
    """Jede Karte, die die Bibliothek des Computers verlässt oder dorthin zurückkehrt, muss im Protokoll stehen (Version 533)."""
    B = GAME["bot"]
    a, b = before["seats"][B], after["seats"][B]
    if a["conceded"] or b["conceded"] or before["status"] != "play" or len(new_log) == len(after["log"]) >= 300:
        return
    zeilen = [l[2] for l in new_log]
    lo, hi = bibliothek.summe(zeilen, b["name"], [s["name"] for s in after["seats"]])
    ist = a["n"]["lib"] - b["n"]["lib"]
    STATS["schritte"] += 1
    STATS["offen"] += hi - lo > 100
    if os.environ.get("DUELLE_BIB") and hi - lo > 100:
        with open(os.environ["DUELLE_BIB"], "a", encoding="utf-8") as f:
            f.write("".join(f"{b['name']}\t{z}\n" for z in zeilen if bibliothek.weg(z, b["name"], [s["name"] for s in after["seats"]]) == bibliothek.OFFEN))
    if lo <= ist <= hi or b["n"]["lib"] == 0 and ist <= hi:  # leere Bibliothek: es kamen weniger Karten als angesagt
        return
    passend = [z for z in zeilen if bibliothek.weg(z, b["name"], [s["name"] for s in after["seats"]]) != (0, 0)]
    note("regel" if ist == 0 and any(f"{b['name']} ist am Zug." in z and "zieht eine Karte" in z for z in zeilen) else "hinweis",
         f"Bibliothek von {b['name']}: {ist} Karten weniger, laut Protokoll {lo if lo == hi else f'{lo} bis {hi}'}.", passend or zeilen[-6:])


def check_bot(before, after):
    """Vergleicht zwei Ansichten und prüft, was der Computer dazwischen getan hat."""
    B = GAME["bot"]
    nm = after["seats"][B]["name"]
    tn_after = after["tn"]
    bb = {c["id"]: c for c in before["seats"][B]["bf"]}
    all_before = cards_by_id(before)
    all_after = cards_by_id(after)
    STATE["amana"] = {}
    for x_ in {**all_before, **all_after}.values():  # Auren, die dem Land eine Manafähigkeit geben (Version 389)
        ma_ = re.search(r"Enchanted (?:land|Forest) has .?[{]T[}]: Add (one|two|three) mana of any (?:one )?color", T(x_).get("text", "") or "") if x_.get("att") else None
        n_ = 3 if x_["n"].endswith("Numens (Aura)") else 1 if x_["n"] == "Settlement" else {"one": 1, "two": 2, "three": 3}[ma_.group(1)] if ma_ else 0
        if x_.get("att") and n_:
            STATE["amana"].setdefault(x_["att"], []).append(n_)
    new_log = [l for l in after["log"] if l[0] > before["ver"]]
    # Zugwechsel nachvollziehen: tn bei jedem Logeintrag
    tn = before["tn"]
    pend = STATE.setdefault("pend", [])
    if len(after["log"]) >= 300 and new_log and len(new_log) == len(after["log"]):  # Version 447: mehr Zeilen, als das Protokollfenster fasst; der Anfang fehlt
        if pend:
            note("hinweis", "Protokollfenster übergelaufen, offen waren: " + ", ".join(sorted({x_[0] for x_ in pend})))
        pend.clear()
    for l_ in new_log:
        mev = re.match(r".+: Everything-Marke auf (.+) \(Land jeder Landart", l_[2])
        if mev:
            STATE.setdefault("evc", set()).update(x["id"] for x in all_after.values() if x["seat"] == B and is_land(x) and x["n"] in mev.group(1))
    on_turn = before["seats"][before["active"]]["name"]  # wer gerade am Zug ist, aus dem Protokoll mitgelesen
    einpraegen_508(after["log"])
    check_bibliothek(before, after, new_log)
    for li, (ver, turn, text, who) in enumerate(new_log):
        if re.match(r".+ beendet den Zug\. Runde", text):
            tn += 1
        mx = re.search(r": " + re.escape(nm) + r" darf in diesem Zug (\d+) zusätzliche", text)
        if mx:  # zusätzlicher Landzug durch Kartentext (Version 103)
            STATE.setdefault("xland", {})[tn] = STATE.setdefault("xland", {}).get(tn, 0) + int(mx.group(1))
        mz = re.search(r"Runde \d+: (.+?) ist am Zug", text) or re.search(r"\. (.+?) ist am Zug\.", text)
        if mz:
            on_turn = mz.group(1)
            STATE.pop("fb_all", None)  # Past in Flames gilt nur bis Zugende
        # eigene Auslöser des Computers: müssen ausgeführt („Karte: …“) oder gemeldet („Bitte selbst ausführen“) werden
        mu = re.search(r"Runde \d+: " + re.escape(nm) + r" ist am Zug\. Enttappt\. Versorgungsphase: (.+) – erst ausführen", text)
        if mu:
            for cn in mu.group(1).split(", "):
                tx([cn])
                if cn == "Charmbreaker Devils" and not any(re.search(r"Instant|Sorcery", x["t"]) for x in before["seats"][B].get("gy", [])):  # Version 464: Stand vor der Versorgung
                    continue  # leerer Friedhof: nichts zurückzuholen
                if cn == "Canopy Gargantuan" and sum(1 for x in after["seats"][B]["bf"] + before["seats"][B]["bf"] if is_creature(x) and x["n"] != cn) == 0:
                    continue  # keine andere Kreatur (Version 457)
                if any(l2[2].startswith(cn.split(" // ")[0] + " ist vorbereitet:") for l2 in after["log"] if l2[0] < ver):
                    continue  # schon vorbereitet: der Auslöser ändert nichts
                if re.search(r"(^|\n)At the beginning of (your|each) upkeep", TX.get(cn, {}).get("text", "")):
                    pend.append((cn, "Versorgung"))
        mr = re.match(r"(.+) von " + re.escape(nm) + r" wird aufgelöst und kommt aufs Spielfeld\.", text) or \
            (who == B and re.match(re.escape(nm) + r" spielt ([^(]+?)\.$", text))
        if mr and has_triggers(mr.group(1)) and not ("Daybound" in TX.get(mr.group(1), {}).get("text", "") and (after.get("zeit") == "nacht" or " enters" not in TX[mr.group(1)]["text"].split("//")[0])) and not (mr.group(1) == "Cyberdrive Awakener" and not any(  # ohne andere Artefakte nichts zu tun
                "Artifact" in x["t"] and "Creature" not in x["t"] for x in list(bb.values()) + after["seats"][B]["bf"])) and not (mr.group(1) == "The Flesh Is Weak" and not any(  # Version 401: ohne eigene Kreatur nichts zu tun
                is_creature(x) for x in bb.values() if x["id"] in {y["id"] for y in after["seats"][B]["bf"]})):
            if not ((demut(before) or demut(after)) and ("Creature" in front(TX.get(mr.group(1)), "type") or belebt_typ(after, front(TX.get(mr.group(1)), "type")))):  # Version 536: unter Humility kein Betreten-Auslöser (Regel 613.1f)
                pend.append((mr.group(1), "Betreten"))
        ms = who == B and re.match(re.escape(nm) + r" wirkt (?!den Commander)(.+?)(?: aus dem (?:Friedhof|Exil))?(?: \(bezahlt mit .+\))?\.$", text)
        if ms and re.search(r"Instant|Sorcery", front(TX.get(ms.group(1)) or (tx([ms.group(1)]) or TX[ms.group(1)]), "type")):
            pend.append((ms.group(1), "Zauber"))
        for item in list(pend):
            cn = item[0]
            if text.startswith(f"Lady Loki, Agent of Chaos: {cn.split(' // ')[0]}") and " geht ins Exil, dazu " in text:
                pend.remove(item)  # der Zauber wurde ersetzt (Version 389)
                continue
            if text.startswith((cn + ":", cn.split(" // ")[0] + " ist vorbereitet:", cn.split(" // ")[0] + ": ")) or text.startswith(f"{nm}: Bitte selbst ausführen – {cn}:") or f"(durch {cn})" in text \
                    or f" mit {cn}:" in text or f"Massenentfernung durch {cn}." in text or f"Massenentfernung durch {cn} (" in text or text == f"{cn} von {nm} wurde neutralisiert (Friedhof)." \
                    or f" für {cn} nicht bezahlen, der Zauber bleibt ohne Wirkung" in text \
                    or f" {cn} wird neutralisiert (Regel 702.21a)." in text \
                    or text == f"{cn} von {nm} geht vom Stapel zurück auf die Hand (nicht aufgelöst)." or "Der Zug endet sofort. Der Stapel ist im Exil" in text \
                    or text.startswith((f"{nm}: {cn} neutralisiert ", f"{nm}: {cn} schickt ")) \
                    or cn == "Goblin Dark-Dwellers" and text.endswith(" ohne Manakosten.") or cn == "Oversimplify" and re.match(r".+ räumt ab \(", text):
                pend.remove(item)
        ma = who == B and re.match(re.escape(nm) + r" aktiviert (.+?): ([+−]?\d+)\. Loyalität (-?\d+)\.$", text)
        if ma:
            k = STATE.setdefault("pw_used", {})
            key = (ma.group(1), tn)
            k[key] = k.get(key, 0) + 1
            if k[key] > 1 and not any(x["n"].startswith("The Chain Veil") for x in before["seats"][B]["bf"] + after["seats"][B]["bf"]):  # The Chain Veil erlaubt eine weitere Aktivierung
                note("regel", f"{nm} aktiviert {ma.group(1)} mehr als einmal im selben Zug (Regel 606.3).")
        me = who == B and re.match(re.escape(nm) + r" rüstet (.+?) mit (.+?) aus(?: \(bezahlt mit (.+)\))?\.$", text)
        if me:
            tx([me.group(2)] + [c["n"] for c in all_after.values() if c["seat"] == B and c["zone"] == "bf"])
            mq = re.search(r"(?:^|\n)Equip (\{[^\n]*?\})(?:\s|$)", TX[me.group(2)].get("text", ""))
            if me.group(2) == "Icingdeath, Frost Tongue":  # Version 513: Spielstein, steht nicht in den Kartendaten
                mq = re.match(r"(.+)", "{2}")
            srcs = []
            for pn in split_paid(me.group(3), before, after, B):
                cand = [c for c in all_after.values() if c["seat"] == B and c["n"] == pn.replace("🗑 ", "")]
                if cand and not pn.startswith("🗑 ") and max([0] + [n_ for n_, _ in paid_sources(pn, before, after, B)]) > 0:
                    srcs += paid_sources(pn, before, after, B)  # Version 439: wie beim Wirken gerechnet
                    continue
                srcs.append((1, "WUBRG") if pn.startswith("🗑 ") or not cand or pn in ("Chrome Mox", "Mox Diamond", "Mox Amber", "Mox Opal", "Mana Confluence", "Faeburrow Elder", "Bloom Tender") else max(mana_of(cand[0]) or [(0, "")], key=lambda o: (o[0], len(o[1]))))
            hojo = STATE.get("hojo_tn") != tn and any(c["n"] == "Professor Hojo" and c["seat"] == B for c in all_after.values())  # erste Fähigkeit des Zuges {2} billiger
            STATE["hojo_tn"] = tn
            if not mq or not can_pay(mq.group(1), -2 if hojo else 0, srcs):
                note("regel", f"{nm} rüstet mit {me.group(2)} aus, ohne die Ausrüsten-Kosten zu bezahlen ({me.group(3) or 'nichts'}; hojo={hojo}, {srcs}, " + ", ".join(sorted(c["n"] for c in all_after.values() if c["seat"] == B and c["zone"] == "bf")) + ").")
            if STATE.get("bot_combat") == tn:
                note("regel", f"{nm} rüstet während des Kampfes aus (nur in einer Hauptphase erlaubt).")
        if who == B and re.match(re.escape(nm) + r" greift .+ an:", text):
            STATE["bot_combat"] = tn
            if on_turn != nm:
                note("regel", f"{nm} greift im Zug eines Gegners an.")
        if who == B and text == f"{nm}: Hauptphase 2.":
            STATE["bot_combat"] = None
        mpw_ = re.match(r"(?:Possibility Storm|Knowledge Pool): (.+?)(?: von .+)? geht ins Exil|Spell Queller: (.+) von .+ geht vom Stapel ins Exil", text)
        if mpw_:  # Version 507: der Zauber wurde nie aufgelöst
            pend[:] = [x_ for x_ in pend if x_[0] != (mpw_.group(1) or mpw_.group(2))]
        mg2 = re.match(r".+: .+ erzeugt [0-9]+ × Token ([^(]+?)(?: [(](.+)[)])?[.]$", text)
        if mg2:
            tx([mg2.group(1)])  # Gingerbrute: Spielstein nach einer echten Karte behält deren Text (Version 399)
        if mg2 and TX.get(mg2.group(1), {}).get("type") in (None, "", "Token Creature"):  # auch Spielsteine anderer Spieler (Forbidden Orchard)
            TX[mg2.group(1)] = {"type": "Token Creature", "text": chr(10).join((mg2.group(2) or "").split(", ")), "pt": "", "col": None}
        mgt = re.match(r".+: .+ erhält einen Spielstein (.+?)(?: \((.+)\))?\.$", text)
        if mgt and mgt.group(1) not in TX:  # Death by Dragons: Spielstein für einen anderen Spieler, Fähigkeiten aus dem Protokoll
            TX[mgt.group(1)] = {"type": "Token Creature", "text": "\n".join((mgt.group(2) or "").split(", ")), "pt": "", "col": None}
        if who != B or re.match(r".+ beendet den Zug\. Runde", text):
            continue
        mt = re.match(r".+: " + re.escape(nm) + r" erzeugt \d+ × Token (.+?)(?: \((.+)\))?\.$", text)
        if mt:  # Token kennt die Kartendatenbank nicht: Fähigkeiten aus dem Protokoll, Farbe aus dem Text der erzeugenden Karte
            src_ = text.split(":")[0]
            tx([src_])
            sub_ = mt.group(1).rsplit(" ", 1)[0].lower()
            mcol = re.search(r"((?:(?:white|blue|black|red|green|colorless)(?:,? and |, | ))+)" + re.escape(sub_) + r" (?:artifact )?creature token",
                             (TX.get(src_) or {}).get("text", "").lower())
            col_ = "".join({"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}[w]
                           for w in re.findall(r"white|blue|black|red|green", mcol.group(1))) if mcol else None
            tx([mt.group(1)])
            if not TX[mt.group(1)].get("type") or mt.group(2) or TX[mt.group(1)]["type"] == "Token Creature":  # Gingerbrute, Tarmogoyf: Spielstein nach einer echten Karte
                TX[mt.group(1)] = {"type": "Token Creature", "text": "\n".join((mt.group(2) or "").split(", ")), "pt": "", "col": col_}
        # Version 200: weitere Meldungen, bei denen Karten die Bibliothek verlassen oder zurückkehren
        if re.match(r"Ethereal Valkyrie(?: [(]Kopie[^:]*[)])?: " + re.escape(nm) + r" legt eine Handkarte verdeckt ins Exil", text):  # Version 520
            STATE["walk520"] = True
            STATE.setdefault("foretold", []).append(tn)
        m520_ = re.match(r"Durnan of the Yawning Portal: (.+) geht ins Exil und darf von dort gewirkt werden", text)
        if m520_ and on_turn == nm:
            STATE.setdefault("durnan520", []).append(m520_.group(1))
        m520_ = re.match(r"Nahiri, Forged in Fury: (.+) geht ins Exil und darf in diesem Zug (ohne Manakosten )?gespielt werden", text)
        if m520_ and on_turn == nm:
            STATE.setdefault("gratis520" if m520_.group(2) else "imp", [] if m520_.group(2) else set())
            (STATE["gratis520"].append if m520_.group(2) else STATE["imp"].add)(m520_.group(1))
        if re.match(r"Intet, the Dreamer: Die oberste Karte geht verdeckt ins Exil; " + re.escape(nm) + r" darf", text):
            STATE["intet520"] = STATE.get("intet520", 0) + 1
        m522_ = re.match(r"Warp: (.+) darf in einem späteren Zug aus dem Exil gewirkt werden", text)  # Version 522
        if m522_:
            STATE.setdefault("imp", set()).add(m522_.group(1))
        m522_ = re.match(r"Plot: (.+) liegt offen im Exil", text)
        if m522_:
            STATE.setdefault("gratis520", []).append(m522_.group(1))
        if re.match(r".+: " + re.escape(nm) + r" legt eine Karte aus der Bibliothek von .+ verdeckt ins Exil und darf sie spielen", text):
            art_ = "imp_any" if text.startswith("Klaw,") else "imp_eigen"  # Version 518: Klaw erlaubt Mana jeder Art
            STATE[art_] = STATE.get(art_, 0) + 1
        if re.match(r".+: " + re.escape(nm) + r" sieht die obersten \d+ Karten von .+ an, legt eine verdeckt ins Exil \(dauerhaft spielbar, Mana jeder Farbe\)|.+: " + re.escape(nm) + r" legt die gesuchte Karte ins Exil und darf sie von dort spielen", text):
            STATE["imp_any"] = STATE.get("imp_any", 0) + 1  # Siphon Insight: verdeckte fremde Karte, beliebig später spielbar
        if re.match(r"Whispersteel Dagger: " + re.escape(nm) + r" darf in diesem Zug eine Kreatur aus dem Friedhof von", text):
            STATE["imp_any"] = STATE.get("imp_any", 0) + 1  # Version 529
        mnb = re.match(r"Mnemonic Betrayal: (\d+) Karten? aus den Friedhöfen der Gegner im Exil; " + re.escape(nm) + r" darf", text)
        if mnb:  # Version 489
            STATE["imp_any"] = STATE.get("imp_any", 0) + int(mnb.group(1))
        mlu = re.match(r"(.+): " + re.escape(nm) + r" darf die Karte aus dem Exil für [{]2[}] wirken [(]Airbend", text)
        if mlu:  # Version 493
            STATE.setdefault("imp", set()).add(mlu.group(1))
            STATE.setdefault("luft", set()).add(mlu.group(1))
        mpt = re.match(r".+: .+ ins Exil, (.+) ist bis Zugende spielbar[.]$", text) if on_turn == nm else re.match(r".+?: (.+) geht ins Exil, " + re.escape(nm) + r" darf die Karte bis Zugende spielen[.]$", text)
        mpt = mpt or re.match(r".+?: (.+) geht ins Exil, " + re.escape(nm) + r" darf die Karte bis Zugende spielen[.]$", text)
        if mpt:  # Version 501: Party Thrasher, Curse of Hospitality
            STATE.setdefault("imp", set()).add(mpt.group(1))
        mel = re.match(r".+: .+ schickt ([0-9]+|eine) (?:Handkarten? ins Exil und zieht ebenso viele; " + re.escape(nm) + r" darf sie spielen|Karte von .+ ins Exil und darf sie spielen)", text)
        if mel:  # Version 501: Elder Brain, Gonti (Mana jeder Farbe)
            STATE["imp_any"] = STATE.get("imp_any", 0) + (int(mel.group(1)) if mel.group(1).isdigit() else 1)
        moe = re.match(r".+: " + re.escape(nm) + r" exiliert (.+) \(bis zum Ende des nächsten eigenen Zuges spielbar\)[.]$", text)
        if moe:  # Version 513: Expedited Inheritance
            t_ = moe.group(1).split(", ")
            STATE.setdefault("imp", set()).update(t_ + [t_[i] + ", " + t_[i + 1] for i in range(len(t_) - 1)])
        mla = re.match(r".+: " + re.escape(nm) + r" darf (.+) aus dem Exil (?:spielen|wirken)(?: \(|\.|, bis )", text)
        if mla:  # Laelia und andere Auslöser (Version 348): Karte aus dem Exil spielbar
            STATE.setdefault("imp", set()).add(mla.group(1))
            q_ = text.split(": ")[0]
            tx([q_])
            if re.search(r"(?i)mana of any (?:type|color) can be spent|as though it were mana of any", TX[q_].get("text", "") or ""):
                STATE.setdefault("anycol", set()).add(mla.group(1))  # Klaw, Thief of Sanity (Version 386): Mana jeder Art
        mwo = re.match(r"[^:]+: " + re.escape(nm) + r" darf (.+, .+) aus dem Exil spielen", text)
        if mwo:  # Version 529: mehrere Karten auf einmal (Worf, Defiant Commander)
            t_ = mwo.group(1).split(", ")
            STATE.setdefault("imp", set()).update(t_ + [t_[i] + ", " + t_[i + 1] for i in range(len(t_) - 1)])
        mgr = re.match(r"[^:]+: (.+) ins Exil; " + re.escape(nm) + r" darf (?:die Karte|sie) (?:im nächsten|bis zum nächsten|spielen, )", text)
        if mgr:  # Version 517: Galvanic Relay und andere, erst später oder länger spielbar
            t_ = mgr.group(1).split(", ")
            STATE.setdefault("imp", set()).update(t_ + [t_[i] + ", " + t_[i + 1] for i in range(len(t_) - 1)])
        mfx = re.match(r"[^:]+: .+ schickt ([0-9]+) Karten? von der Bibliothek ins Exil, spielbar für " + re.escape(nm) + r"[.]$", text)
        if mfx:  # Version 518: fremde Karten, die der Computer spielen darf (Ixhel, Rogue Class, Dragon's Smile)
            STATE["imp_any"] = STATE.get("imp_any", 0) + int(mfx.group(1))
        if on_turn == nm and re.search(r"(?:wird|werden) enttappt\.$|enttappt [1-9][0-9]* Länder\.$", text):
            STATE["taplands"] = {}  # Sphinx of the Second Sun (Version 386): Länder wieder enttappt
        mru = re.match(r".+: " + re.escape(nm) + r" legt (.+) von der Bibliothek von .+ ins Exil \(zufällig gewählt; bis Zugende spielbar, Mana jeder Farbe\)\.$", text)
        if mru:  # The Ruinous Powers: fremde Karte bis Zugende spielbar, Mana jeder Farbe
            STATE.setdefault("imp", set()).add(mru.group(1))
            STATE.setdefault("anycol", set()).add(mru.group(1))
        mbe = re.match(r"Bloodsoaked Insight[^:]*: .+ legt (.+) ins Exil; " + re.escape(nm) + r" darf die Karten", text)
        if mbe:  # Version 492: drei fremde Karten, Mana jeder Art
            t_ = mbe.group(1).split(", ")
            t_ += [t_[i] + ", " + t_[i + 1] for i in range(len(t_) - 1)]
            STATE.setdefault("imp", set()).update(t_)
            STATE.setdefault("anycol", set()).update(t_)
        mim = re.match(r".+: " + re.escape(nm) + r" legt (\d+) Karten? aus der Bibliothek ins Exil: (.+) \(spielbar bis", text)
        if mim:  # Karten aus dem Exil spielbar (impulse draw): fehlen in der Bibliothek, dürfen aus dem Exil gespielt werden
            parts = [x.strip() for x in mim.group(2).split(", ")]  # Namen mit Komma („Zetalpa, Primal Dawn“): auch Nachbarpaare zulassen
            STATE.setdefault("imp", set()).update(parts + [parts[i] + ", " + parts[i + 1] for i in range(len(parts) - 1)])
        mtb = re.match(re.escape(nm) + r" legt unter die Bibliothek \((\d+)\): (.+)\.$", text)
        if mtb and on_turn == nm:  # Terminus: eigene Kreaturen kommen unter die Bibliothek (der Commander in die Kommandozone)
            cmd_n = sum(1 for c in all_after.values() if c["seat"] == B and c["zone"] == "cz" and c["n"] in mtb.group(2))
            tok_n = sum(1 for pt_ in mtb.group(2).split(", ") if str((TX.get(pt_) or {}).get("type", "")).startswith("Token"))  # Spielsteine verschwinden
        if re.match(r".+: Spontanzauber und Hexereien in " + re.escape(nm) + r"s Friedhof haben bis Zugende Flashback", text):
            STATE["fb_all"] = on_turn  # Past in Flames (Version 257): bis Zugende Flashback zu den Manakosten
        akw = alt_note(new_log, li, B)
        mfe = re.match(re.escape(nm) + r" legt eine Karte verdeckt ins Exil(?: \(bezahlt mit (.+)\))?\.$", text)
        if mfe and akw == "Foretell":  # Regel 702.143a: im eigenen Zug {2} zahlen
            if on_turn != nm:
                note("regel", f"{nm} nutzt Foretell im Zug eines Gegners.")
            if not can_pay("{2}", 0, paid_sources(mfe.group(1), before, after, B)):
                note("regel", f"{nm} legt eine Karte mit Foretell ins Exil, ohne {{2}} zu bezahlen ({mfe.group(1) or 'nichts'}).")
            STATE.setdefault("foretold", []).append(tn)
        if text.endswith(" ist vorhergesagt (Foretell, Regel 702.143).") and text.startswith("The Foretold Soldier"):
            STATE.setdefault("foretold", []).append(tn)  # Version 390
        if re.fullmatch(r"Spellbinding Soprano: .* kosten in diesem Zug [{]([0-9]+)[}] weniger[.]", text) and nm in text:
            STATE["sopran"] = (on_turn, tn, int(re.search(r"[{]([0-9]+)[}]", text).group(1)))
        mse_ = re.match(r".+: (.+) im Friedhof hat bis Zugende Escape ", text)
        if mse_:
            STATE.setdefault("escape", {})[mse_.group(1)] = on_turn
            continue
        mpr_ = re.match(r"Chrome Mox: .+? legt (.+) ins Exil und kann damit", text)
        if mpr_ and who == B:
            tx([mpr_.group(1)])
            STATE["praeg"] = "".join(x for x in "WUBRG" if x in (TX.get(mpr_.group(1), {}).get("mana") or "").split(" // ")[0])
        mcy = re.match(re.escape(nm) + r": (.+) → Friedhof(?: \(bezahlt mit (.+)\))?\.$", text)
        if mcy and akw == "Cycling":  # Regel 702.29a
            tx([mcy.group(1)] + [x["n"] for v_ in (before, after) for x in v_["seats"][B]["bf"]])
            k = kw_cost(TX.get(mcy.group(1), {}).get("text", ""), "Cycling")
            if k is None or not can_pay(k, 0, paid_sources(mcy.group(2), before, after, B)):
                note("regel", f"{nm} nutzt Cycling mit {mcy.group(1)} ohne Cycling-Kosten bzw. ohne genug Mana ({mcy.group(2) or 'nichts'}).")
            continue
        mx = re.match(r".+: " + re.escape(nm) + r" bekommt eine Erfahrungsmarke \(jetzt (\d+)\)\.$", text)
        if mx:
            STATE["exp"] = int(mx.group(1))
        mu = re.match(r".+: " + re.escape(nm) + r" enttappt (.+)\.$", text)
        if mu:  # Teferi −1: enttappte Länder dürfen wieder bezahlen
            back = mu.group(1).split(", ")
            for cid_, x_ in list(all_after.items()):
                if x_["seat"] == B and x_["n"] in back:
                    STATE.get("taplands", {}).pop(cid_, None)
        # Land gespielt?
        m = re.match(re.escape(nm) + r" spielt (.+?)( \(bezahlt mit (.+)\))?\.$", text)
        mc = re.match(re.escape(nm) + r" wirkt (den Commander )?(.+?)( \(Steuer \+(\d+)\))?( \(bezahlt mit (.+)\))?\.$", text)
        name, paid, tax = None, None, 0
        if m:
            name, paid = m.group(1), m.group(3)
        elif mc:
            name, paid, tax = mc.group(2), mc.group(6), int(mc.group(4) or 0)
        if not name:
            continue
        mzn = re.fullmatch(r"(.+?) (aus dem Friedhof|aus dem Exil|aus der Bibliothek)", name)
        zone_ = {"aus dem Friedhof": "gy", "aus dem Exil": "ex", "aus der Bibliothek": "lib"}[mzn.group(2)] if mzn else "hand"
        if mzn:
            name = mzn.group(1)
        if zone_ == "lib":  # Version 439: von oben auf der Bibliothek, nur mit einer Karte, die es erlaubt
            felder_ = [x["n"] for v_ in (before, after) for x in v_["seats"][B]["bf"] + v_["seats"][B]["gy"] + v_["seats"][B]["ex"] if not x.get("fd")]
            tx(list(set(felder_)))
            if not any("from the top of your library" in (TX.get(x, {}).get("text") or "") for x in felder_):
                note("regel", f"{nm} spielt {name} von der Bibliothek, ohne dass eine Karte das erlaubt.")
        mad = re.fullmatch(r"(.+?) als Abenteuer „(.+)“", name)
        if mad:  # Version 255: Abenteuer-Hälfte gewirkt (Regel 715.3)
            name = f"{mad.group(1)} // {mad.group(2)}"
        mh2 = re.fullmatch(r"(.+?) \(zweite Hälfte von (.+)\)", name)
        if mh2:  # Version 402: zweite Hälfte einer geteilten Karte (Regel 709.3), Aftermath nur aus dem Friedhof (702.127)
            name = mh2.group(2)
        tx([name])
        info = TX.get(name, {})
        if mad:
            info = dict(info, mana=(info.get("mana", "") or "").split(" // ")[-1], type=(info.get("type", "") or "").split(" // ")[-1],
                        text=(info.get("text", "") or "").split("\n//\n")[-1])
            STATE.setdefault("imp", set()).add(name)  # danach als Kreatur aus dem Exil spielbar
        if mh2:
            info = dict(info, mana=(info.get("mana", "") or "").split(" // ")[-1], type=(info.get("type", "") or "").split(" // ")[-1],
                        text=(info.get("text", "") or "").split("\n//\n")[-1])
            after_ = bool(re.search(r"(?m)^Aftermath", info["text"]))
            if after_ != (zone_ == "gy"):
                note("regel", f"{nm} wirkt {mh2.group(1)} aus der falschen Zone.")
            if re.search(r"additional cost to cast this spell, sacrifice a creature", info["text"]) and not any("opfert" in l_[2] and "(Zusatzkosten)" in l_[2] for l_ in new_log[max(0, li - 3):li + 4]):
                note("regel", f"{nm} wirkt {mh2.group(1)} ohne die Zusatzkosten zu bezahlen.")
            zone_ = "hand"
        alt_less, alt_help = 0, ""
        if ((mc and not mc.group(1)) or m) and not ("Land" in front(info, "type") and "Creature" not in front(info, "type")):
            ftext = front(info, "text")
            fb_all_ = akw == "Flashback" and (STATE.get("fb_all") == on_turn == nm or any(f": {name} hat bis Zugende Flashback für die Manakosten." in l_[2] for l_ in after["log"])) and re.search(r"Instant|Sorcery", front(info, "type"))
            if fb_all_ and not re.search(r"(?m)^Flashback\b", ftext):
                ftext = ftext + "\nFlashback " + (info.get("mana", "") or "").split(" // ")[0]
            if akw == "Escape" and (STATE.get("escape") or {}).get(name) == on_turn and not re.search(r"(?m)^Escape\b", ftext):  # Desdemona
                ftext += "\nEscape—" + (info.get("mana", "") or "").split(" // ")[0] + ", Exile two other cards from your graveyard."
            if akw in ("Flashback", "Escape") and not re.search(r"(?m)^" + akw + r"\b", ftext) and any(re.search(r"cards? in your graveyard has " + akw.lower(), T(x_).get("text") or "") for v_ in (before, after) for x_ in v_["seats"][B]["bf"]):
                ftext += "\n" + ("Escape—" if akw == "Escape" else "Flashback ") + (info.get("mana", "") or "").split(" // ")[0] + (", Exile three other cards from your graveyard." if akw == "Escape" else "")  # Version 442: Iroh, The Master of Keys
            if akw == "Foretell" and STATE.get("walk520") and not re.search(r"(?m)^Foretell\b", ftext):  # Version 520: Ethereal Valkyrie, Manakosten minus {2}
                ko_ = (info.get("mana", "") or "").split(" // ")[0]
                mg_ = re.search(r"\{(\d+)\}", ko_)
                ftext += "\nForetell " + (ko_.replace(mg_.group(0), "{" + str(max(0, int(mg_.group(1)) - 2)) + "}", 1) if mg_ else ko_)
            if akw and not re.search(r"(?m)^Convoke\b", ftext):  # Version 529: auch neben Kicker
                bis_ = [l_[2] for l_ in list(before["log"]) + list(new_log[:li])]
                ab_ = max((x_ for x_, l_ in enumerate(bis_) if l_.endswith(f"Der nächste passende Zauber von {nm} bekommt in diesem Zug Convoke.")), default=None)
                if ab_ is not None and not any(" beendet den Zug" in l_ or l_.startswith((nm + " spielt ", nm + " wirkt ")) and "(bezahlt mit" in l_ for l_ in bis_[ab_ + 1:]):
                    ftext = "Convoke\n" + ftext
            if akw and not re.search(r"(?m)^" + akw + r"\b", ftext):
                note("regel", f"{nm} nutzt {akw} für {name}, die Karte hat das Schlüsselwort nicht.")
            elif zone_ == "ex" and not akw and name in STATE.get("durnan520", []):  # Version 520: Undaunted
                STATE["durnan520"].remove(name)
                alt_less = sum(1 for k_, s_ in enumerate(before["seats"]) if k_ != B and not s_.get("conceded"))
            elif zone_ == "ex" and not akw and name in STATE.get("gratis520", []):
                STATE["gratis520"].remove(name)
                alt_less = 99
                info = dict(info, mana="")
            elif zone_ == "ex" and not akw and STATE.get("intet520", 0) > 0 and "bezahlt mit" not in new_log[li][2]:
                STATE["intet520"] -= 1
                alt_less = 99
            elif zone_ == "ex" and not akw and name in STATE.get("imp", set()):
                STATE["imp"].discard(name)  # aus dem Exil spielbar gemacht (impulse draw)
            elif zone_ == "ex" and not akw and STATE.get("imp_eigen", 0) > 0:
                STATE["imp_eigen"] -= 1  # Praetor's Grasp (Version 455)
            elif zone_ == "ex" and not akw and STATE.get("imp_any", 0) > 0:
                STATE["imp_any"] -= 1  # Siphon Insight (Version 252): verdeckt exilierte Karte eines Gegners
                STATE.setdefault("anycol", set()).add(name)
            elif zone_ == "gy" and not akw and any(l_[2].startswith(f"{name}: drei andere Karten aus dem Friedhof gehen für Escape") for l_ in after["log"]):
                pass  # Schleife mit Underworld Breach (Version 406): Escape-Kosten stehen in der nächsten Zeile
            elif zone_ == "gy" and not akw and any(l_[2].startswith(f"Yawgmoth's Will: {nm} darf in diesem Zug") for l_ in after["log"]):
                pass  # Version 457
            elif zone_ == "gy" and not akw and any("from your graveyard" in (T(x_).get("text") or "") and re.search(r"[Yy]ou may (?:play|cast)", T(x_).get("text") or "") for v_ in (before, after) for x_ in v_["seats"][B]["bf"]) \
                    or zone_ == "gy" and not akw and "You may cast this card from your graveyard" in ftext:
                pass  # Version 442: Muldrotha, Lurrus, Gravecrawler
            elif zone_ == "ex" and not akw and any(l_[2].startswith("Vaan, Street Thief: " + name) for l_ in after["log"]):
                pass  # Vaan (Version 437) erlaubt das Wirken der exilierten Karte
            elif zone_ in ("gy", "ex") and akw not in ALT_ZONE.get(zone_, ()):
                note("regel", f"{nm} wirkt {name} {mzn.group(2)} ohne passende Kostenregel ({akw or 'keine'}).")
            elif akw:
                base_ = (info.get("mana", "") or "").split(" // ")[0]
                k = kw_cost(ftext, akw)
                follow = [l[2] for l in new_log[li + 1:li + 5] if l[3] == B]
                if akw in ("Flashback", "Escape", "Overload", "Foretell", "Mutate", "More Than Meets the Eye"):
                    info = dict(info, mana=k or "")
                elif akw in ("Kicker", "Buyback"):
                    info = dict(info, mana=base_ + (k or ""))
                if akw in ("Retrace", "Jump-start"):
                    md_ = next((re.match(re.escape(nm) + r" wirft (.+) ab \(Zusatzkosten\)\.$", l) for l in follow if " ab (Zusatzkosten)." in l), None)
                    if not md_:
                        note("regel", f"{nm} wirkt {name} mit {akw}, ohne eine Karte abzuwerfen.")
                    elif akw == "Retrace" and "Land" not in front(TX.get(md_.group(1)) or (tx([md_.group(1)]) or TX.get(md_.group(1), {})), "type"):
                        note("regel", f"{nm} wirkt {name} mit Retrace und wirft {md_.group(1)} ab, keine Landkarte.")
                if akw in ("Escape", "Delve"):
                    me_ = next((re.search(r"legt (\d+) Karten? aus dem Friedhof ins Exil \(Zusatzkosten\)", l) for l in follow if "(Zusatzkosten)" in l and "ins Exil" in l), None)
                    n_ = int(me_.group(1)) if me_ else 0
                    if akw == "Delve":
                        alt_less = n_
                    else:
                        mreq = re.search(r"(?m)^Escape—[^,\n]*, Exile (\w+) other cards from your graveyard", ftext)
                        need_ = int(mreq.group(1)) if mreq and mreq.group(1).isdigit() else NUMW.get((mreq.group(1) if mreq else "").lower(), 99)
                        if n_ < need_:
                            note("regel", f"{nm} wirkt {name} mit Escape und legt nur {n_} statt {need_} Friedhofskarten ins Exil.")
                if akw == "Foretell" and not any(t_ < tn for t_ in STATE.get("foretold", [])):
                    note("regel", f"{nm} wirkt {name} mit Foretell im selben Zug, in dem die Karte ins Exil kam.")
                if akw in ("Convoke", "Improvise"):
                    alt_help = akw
                elif akw and re.search(r"(?m)^(?:Convoke|Improvise)\b", ftext):  # Version 526: Zahlhilfe neben Zusatzkosten
                    alt_help = re.search(r"(?m)^(Convoke|Improvise)\b", ftext).group(1)
                if akw in KX522:  # Version 522: neue Ersatz- und Zusatzkosten
                    f522_ = [l[2] for l in new_log[li + 1:li + 12]]
                    z522_ = lambda rx: next((int(re.search(rx, l_).group(1)) for l_ in f522_ if re.search(rx, l_)), 0)
                    n522_ = z522_(r"^" + akw + r": (\d+) Kopien? von ") or z522_(r" zahlt " + akw + r" (\d+)-mal")
                    if akw in ("Bestow", "Madness", "Miracle"):  # Version 523
                        k = (k or ("{C}" * 6 if "Pay six {C}" in ftext else "")).replace("{X}", "{%d}" % z522_(r"X = (\d+)"))
                        ml_ = re.search(r"(?m)^" + akw + r"—[^\n(]*Pay (\d+) life", ftext)
                        if ml_ and not any(f"zahlt {ml_.group(1)} Leben" in l_ for l_ in f522_):
                            note("regel", f"{nm} wirkt {name} mit {akw}, ohne {ml_.group(1)} Leben zu zahlen.")
                    if akw in KX522_ERSATZ:
                        info = dict(info, mana=k or "")
                    elif akw == "Strive":
                        ms_ = re.search(r"(?m)^Strive — This spell costs ((?:\{[^}]+\})+) more", ftext)
                        info = dict(info, mana=base_ + (ms_.group(1) if ms_ else "") * max(1, z522_(r" zahlt Strive für (\d+) Ziele") - 1))
                        kr_ = name not in ("Kiora's Dismissal", "Consign to Dust", "Call the Coppercoats")  # Version 532: Senkung je Ziel
                        alt_less = z522_(r" zahlt Strive für (\d+) Ziele") * sum(1 for x_ in before["seats"][B]["bf"] if x_["n"] == "Hinata, Dawn-Crowned" or kr_ and x_["n"] == "Battlefield Thaumaturge")
                    elif akw in ("Squad", "Replicate", "Escalate"):
                        info = dict(info, mana=base_ + (k or "") * max(1, n522_))
                    elif akw in ("Offspring", "Entwine"):
                        info = dict(info, mana=base_ + (k or ""))
                    elif akw == "Tiered":
                        st522_ = next((re.search(r"die Stufe .+ \(((?:\{[^}]+\})+)\)", l_).group(1) for l_ in f522_ if " die Stufe " in l_), "")
                        info = dict(info, mana=base_ + st522_)
                    elif akw == "Bargain" and re.search(r"costs \{(\d+)\} less to cast if it's bargained", ftext):
                        alt_less = int(re.search(r"costs \{(\d+)\} less to cast if it's bargained", ftext).group(1))
                    if akw == "Emerge":
                        alt_less = z522_(r"^Emerge: Die Kosten sinken um (\d+)")
                    if akw == "Harmonize":
                        alt_less = z522_(r" für Harmonize \(zusammen Stärke (\d+)\)")
                    if akw in ("Emerge", "Casualty", "Bargain") and not any(re.search(r" opfert .+ \(Zusatzkosten\)", l_) for l_ in f522_):
                        note("regel", f"{nm} wirkt {name} mit {akw}, ohne etwas zu opfern.")
                    if akw in ("Teamwork", "Conspire") and not any(re.search(r" tappt .+ für " + akw, l_) for l_ in f522_):
                        note("regel", f"{nm} wirkt {name} mit {akw}, ohne Kreaturen zu tappen.")
                    if akw == "Web-slinging" and not any(" für Web-slinging auf die Hand zurück" in l_ for l_ in f522_):
                        note("regel", f"{nm} wirkt {name} mit Web-slinging, ohne eine Kreatur zurückzunehmen.")
                    if akw == "Evoke" and not k and not any(" für Evoke von der Hand ins Exil" in l_ for l_ in f522_):
                        note("regel", f"{nm} wirkt {name} mit Evoke, ohne die Kosten zu bezahlen.")
                if akw == "Multikicker":  # Version 520: jede Zahlung muss gedeckt sein
                    mal_ = next((int(re.search(r" (\d+)-mal\.$", l_).group(1)) for l_ in follow if " zahlt den Multikicker von " in l_), 1)
                    info = dict(info, mana=base_ + (k or "") * mal_)
        typ = front(info, "type")  # doppelseitige Karten: die Vorderseite zählt (Hexerei // Land ist kein Land)
        if "Land" in typ and "Creature" not in typ:
            k = STATE.setdefault("lands", {})
            k[tn] = k.get(tn, 0) + 1
            if k[tn] > 1 + STATE.get("xland", {}).get(tn, 0):
                note("regel", f"{nm} spielt mehr als ein Land im selben Zug ({name}).")
            if tn != _active_tn(before, after, tn):
                pass
            # getappt ins Spiel?
            c = next((x for x in all_after.values() if x["n"] == name and x["seat"] == B and x["zone"] == "bf"), None)
            if c and enters_tapped(c):
                STATE.setdefault("taplands", {})[c["id"]] = tn
            continue
        cost = (info.get("mana", "") or "").split(" // ")[0]  # geteilte Karten, Räume: nur die gewirkte Hälfte (Regel 709.3)
        if mc and mc.group(1) and not tax:
            pass
        # Bezahlung prüfen
        names = split_paid(paid, before, after, B)
        sources, bad, seen_tap = [], [], set()
        wahl = {}
        for pn in names:
            mpo_ = re.fullmatch(r"(\d+) ([WUBRGC]) \(Pool\)", pn)
            if mpo_:  # Mana aus dem Manapool (Rituale, Version 258/274)
                sources += [(1, mpo_.group(2))] * int(mpo_.group(1))
                continue
            cand = [c for c in list(bb.values()) + [x for x in all_after.values() if x["seat"] == B] if c["n"] == pn.replace("🗑 ", "")]
            c = cand[0] if cand else {"n": pn, "t": "", "id": "?"}
            if not cand and any(l_[2].startswith(f"{nm} spielt {pn}") for l_ in after["log"][-40:]) and any("Massenentfernung" in l_[2] for l_ in after["log"][-10:]):
                tx([pn])  # Version 519: im selben Schritt gespielt und wieder zerstört (Dismantling Wave mit Cycling)
                c["t"] = (TX.get(pn) or {}).get("type") or ""
            if pn.startswith("🗑 ") or (not cand and after["seats"][B].get("conceded")):
                sources.append((extra_mana(1, {"id": "?", "n": pn, "t": "Artifact"}, before["seats"][B]["bf"] + after["seats"][B]["bf"]), "WUBRG"))  # Schatz (auch er zählt für Mana Reflection), oder: Computer schied danach aus, seine Karten verließen das Spiel
                continue
            if any("beginnt die Partie mit Gemstone Caverns" in l_[2] for l_ in after["log"]):
                STATE["glueck"] = True
            ms = mana_feld(c, list({x["id"]: x for x in before["seats"][B]["bf"] + after["seats"][B]["bf"]}.values()), before["seats"][B].get("hand") or [])
            if not ms and c["n"] == "Mox Amber" and any(l_[2].startswith(f"{nm} wirkt den Commander") for l_ in after["log"]):
                ms = [(1, "WUBRG")]  # die legendäre Kreatur kam und ging zwischen zwei Beobachtungen (Ral, Monsoon Mage)
            if ms is None:
                ms = mana_of(c)
            if not ms and c["n"] == "Heartwood":  # Version 515: Spielstein von Aerid Konstrari, steht nicht in den Kartendaten
                ms = [(1, "RG")]
            if not ms and alt_help and cand and ((is_creature(c) or "God" in (T(c).get("type") or "")) if alt_help == "Convoke" else "Artifact" in (c.get("t") or "")):
                sources.append((1, "C"))  # Regeln 702.51a, 702.126a: getappte Kreatur bzw. getapptes Artefakt zahlt {1}
                continue
            if (not ms or not any(x["n"] == c["n"] and x["zone"] == "bf" for x in all_after.values() if x["seat"] == B)) and any(l_[2].startswith("Mana Breach: ") for l_ in after["log"]):
                sources.append((3, "WUBRG"))  # Mana Breach (Version 437): das Land liegt schon wieder auf der Hand
                continue
            if not ms:
                bad.append(pn if cand else pn + " (nicht gefunden)")
                continue
            n_, cols_ = max(ms, key=lambda o: (o[0], len(o[1])))
            feld_ = before["seats"][B]["bf"] + after["seats"][B]["bf"] + alle_kelche(before, after)
            wahl[len(sources)] = [(extra_mana(a_, c, feld_), f_) for a_, f_ in ms if a_ and set(f_) - set(cols_)]  # Version 535: weniger Mana, aber in anderer Farbe
            sources.append((extra_mana(n_, c, feld_) if n_ else 0, cols_))
            # Einsatzverzögerung der Manaquelle
            copies = [x for x in all_after.values() if x["seat"] == B and x["n"] == pn and x["zone"] == "bf"]
            if copies and all(is_creature(x) and x.get("etb") == tn and not kw(x, "Haste") and not lord_kw(x, "Haste", all_after.values()) for x in copies):
                note("regel", f"{nm} bezahlt {name} mit {pn}, obwohl die Kreatur erst in diesem Zug ins Spiel kam (Einsatzverzögerung).")
            # getappt ins Spiel gekommenes Land: nur ein Verstoß, wenn mehr Kopien bezahlt haben als ältere Kopien da sind
            fresh = [x for x in copies if STATE.get("taplands", {}).get(x["id"]) == tn and is_land(x)]
            if fresh and any("Lands you control enter untapped" in (T(x).get("text") or "") for s_ in (before, after) for x in s_["seats"][B]["bf"]):
                fresh = []  # Version 441: Spelunking, Horizon Explorer
            if fresh and names.count(pn) > len(copies) - len(fresh) and pn not in seen_tap:
                seen_tap.add(pn)
                note("regel", f"{nm} bezahlt {name} mit {pn}, das in diesem Zug getappt ins Spiel kam.")
        if bad:
            note("regel", f"{nm} bezahlt {name} mit Karten ohne Manafähigkeit: {', '.join(bad)}.",
                 {"B": B, "wo": [(x["n"], x["seat"], x["zone"], bool(x.get("t"))) for x in list(all_after.values()) + list(all_before.values())
                                 if x["n"] in [b.replace(" (nicht gefunden)", "") for b in bad]][:12],
                  "seats": [(s["name"], s.get("conceded"), len(s.get("bf") or [])) for s in after["seats"]]})
        if not cost and not paid:
            continue
        less = 0  # Kostensenkung (Mizzix, Baral …), unabhängig nachgerechnet (Version 84)
        red_src = dict(bb)  # auch Senker, die erst im selben Prüfschritt ins Spiel kamen (Foundry Inspector vor dem Artefakt)
        for x_ in after["seats"][B]["bf"]:
            if x_["id"] not in red_src and any((l[2].startswith(f"{x_['n']} von {nm} wird aufgelöst")
                                                or ("phasen wieder ein" in l[2] or "phast wieder ein" in l[2]) and x_["n"] in l[2]  # Version 450
                                                or (": " in l[2] and x_["n"] in l[2].split(": ", 1)[1])) and l[0] < ver for l in new_log):  # auch aus Friedhof/Bibliothek geholt (Boneyard Parley, Version 200)
                red_src[x_["id"]] = x_
        for z_ in ("gy", "ex", "cz"):  # Version 506: Senker, der im selben Schritt kam und erst als Zusatzkosten dieses Zaubers ging (Regel 601.2f vor 601.2h)
            for x_ in after["seats"][B].get(z_) or []:
                if x_["id"] not in red_src and any(l[0] < ver and l[2].startswith(f"{x_['n']} von {nm} wird aufgelöst") for l in new_log) \
                        and any(l[0] > ver and l[2].startswith(f"{nm} opfert ") and x_["n"] in l[2] and l[2].endswith("(Zusatzkosten).") for l in new_log):
                    red_src[x_["id"]] = x_
        if STATE.get("amboss") and any(x_["n"] == "Semblance Anvil" for x_ in red_src.values()):  # Version 508
            am_ = (TX.get(STATE["amboss"]) or (tx([STATE["amboss"]]) or TX.get(STATE["amboss"], {}))).get("type") or ""
            less += 2 * any(w_ in am_.split(" // ")[0].split(" — ")[0] and w_ in typ for w_ in ("Artifact", "Creature", "Enchantment", "Instant", "Sorcery", "Planeswalker"))
        for l in new_log:  # im selben Schritt verwandelt (Ral, Monsoon Mage, Version 408): der Rabatt der Vorderseite galt noch
            mv_ = re.match(r"([^:]+) // [^:]+ von " + re.escape(nm) + r" wird aufgelöst", l[2])
            if mv_ and l[0] < ver and any(f": {mv_.group(1)} verwandelt sich in " in q[2] and q[0] > ver for q in new_log):
                red_src["verwandelt"] = {"n": l[2].split(" von " + nm)[0], "fd": False}
        for a in red_src.values():
            if a["fd"] or a["n"] == name:
                continue
            for ln in T(a).get("text", "").split("\n//\n")[0].split("\n"):
                ml = re.match(r"([A-Z][a-z]+(?: and [a-z]+)?) spells you cast cost \{(\d+)\} less to cast( for each experience counter you have)?\.$", ln.strip())
                m532_ = re.match(r"Spells you cast cost \{(\d+)\} less to cast\.$", ln.strip())  # Version 532: The Immortal Sun
                less += int(m532_.group(1)) if m532_ else 0
                colw = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}
                if ml and any(k.capitalize() in typ or (k in colw and colw[k] in (info.get("mana") or ""))
                              or (k == "noncreature" and "Creature" not in typ)  # Lyse Hext (Version 115)
                              for k in ml.group(1).lower().split(" and ")):  # auch Farb-Senker (Sapphire Medallion: „Blue spells“)
                    less += int(ml.group(2)) * (STATE.get("exp", 0) if ml.group(3) else 1)
        ms_ = re.search(r"This spell costs \{(\d+)\} less to cast for each creature on the battlefield\.", info.get("text", ""))
        if ms_:  # eigene Kostensenkung (Blasphemous Act, Version 86): Kreaturen beim Wirken; vorher oder danach abgeräumt
            cre = lambda x: x.get("fd") or "Creature" in (x.get("t") or "")
            n_before = sum(1 for s_ in before["seats"] for x in s_["bf"] if cre(x))
            old_ids = {x["id"] for s_ in before["seats"] for z_ in ("gy", "ex", "cz") for x in s_.get(z_, [])}
            n_after = sum(1 for s_ in after["seats"] for x in s_["bf"] if cre(x)) + \
                sum(1 for s_ in after["seats"] for z_ in ("gy", "ex", "cz") for x in s_.get(z_, []) if cre(x) and x["id"] not in old_ids)
            less += int(ms_.group(1)) * max(n_before, n_after)
        maf = re.search(r"(?m)^Affinity for (\w+)", info.get("text", "") or "")
        if maf:  # Affinity (Regel 702.41a, Version 114): {1} weniger je eigener Karte dieser Art beim Wirken
            typ_ = {"artifacts": "Artifact", "equipment": "Equipment", "plains": "Plains", "islands": "Island", "swamps": "Swamp",
                    "mountains": "Mountain", "forests": "Forest", "food": "Food", "clues": "Clue", "treasures": "Treasure"}.get(maf.group(1).lower())
            if typ_:
                less += max(sum(1 for x in st_["seats"][B]["bf"] if not x.get("fd") and (typ_ in (x.get("t") or "") or typ_ in x["n"])
                                and x["n"] != name) for st_ in (before, after))
        if re.search(r"(?m)^Undaunted\b", info.get("text", "") or ""):  # {1} weniger je Gegner (Regel 702.125a)
            less += sum(1 for k_, s_ in enumerate(before["seats"]) if k_ != B and not s_.get("conceded"))
        cost = (info.get("mana", "") or "").split(" // ")[0]
        if name.startswith("Emrakul, the Promised End"):  # Version 507: {1} weniger je Kartentyp im eigenen Friedhof
            less += len({w_ for x in before["seats"][B].get("gy", []) for w_ in re.findall(r"Artifact|Battle|Creature|Enchantment|Instant|Land|Planeswalker|Sorcery|Kindred|Tribal", (x.get("t") or "").split(" // ")[0])})
        kl527_ = new_log[li - 1][2] if li > 0 and new_log[li - 1][2].startswith(f"Kosten von {name}: ") else ""
        if kl527_:  # Version 527: jede Senkung und jeder Aufschlag steht mit Quelle im Protokoll (Regel 601.2f)
            mi_, pl_ = (sum(int(x_) for x_ in re.findall(z_ + r"\{(\d+)\}", kl527_)) for z_ in ("−", r"\+"))
            for qn_ in re.findall(r"\{[^}]*\}(?:\{[^}]*\})* \(([^()]+)\)", kl527_):
                da_ = any(x_["n"].split(" // ")[0] == qn_ or qn_ in x_["n"] for v_ in (before, after) for s_ in v_["seats"] for z_ in ("bf", "gy", "ex", "cz") for x_ in s_.get(z_) or [])
                if not da_ and qn_ not in ("Undaunted", "Affinity", "Effekt", "Spellbinding Soprano") and qn_ not in name:
                    note("regel", f"{nm} wirkt {name}: Kosten geändert durch {qn_}, die Karte ist nicht im Spiel.")
            less = max(less, mi_) - pl_
        less += alt_less
        if zone_ == "ex" and not akw and name in STATE.get("luft", ()):
            cost = "{2}"  # Airbend (Regel 701.65)
        snk_ = next((x_ for x_ in (re.match(re.escape(name) + ": " + re.escape(nm) + r" nimmt .+ auf die Hand und wirkt die Karte mit Sneak für ([{].+[}])[.]$", l_[2]) for l_ in new_log) if x_), None)
        if snk_:  # Version 480: Sneak statt der Manakosten
            cost = snk_.group(1)
            if "Sneak " + cost not in (info.get("text") or ""):
                note("regel", f"{nm} wirkt {name} mit Sneak für {cost}, die Karte erlaubt das nicht.")
        eig_ = max([i_ for i_, l_ in enumerate(after['log']) if ' ist am Zug.' in l_[2] and nm + " ist am Zug" in l_[2]] or [0])
        for l_ in after['log'][eig_:]:  # Version 413: „until your next turn“ (Ral, Leyline Prodigy)
            mb_ = re.search(r": (Spontanzauber und Hexereien|Artefaktzauber|Kreaturenzauber|Exilzauber) von " + re.escape(nm) + r" kosten bis zum nächsten eigenen Zug [{]([0-9]+)[}] weniger", l_[2])
            tz_ = (info.get("type") or "").split(" // ")[0]
            if mb_ and re.search({"S": "Instant|Sorcery", "A": "Artifact", "K": "Creature", "E": "." if zone_ == "ex" else "-"}[mb_.group(1)[0]], tz_):
                less += int(mb_.group(2))
        ab_ = max([i_ for i_, l_ in enumerate(after['log']) if ' ist am Zug.' in l_[2]] or [0])
        for l_ in after['log'][ab_:]:  # Version 396: Kaza, Wand of the Worldsoul (auch vor dem Kampf aktiviert)
            mn_ = re.search(r"Der nächste passende Zauber von " + re.escape(nm) + r" kostet in diesem Zug [{]([0-9]+)[}] weniger", l_[2])
            less += int(mn_.group(1)) if mn_ else 0
        if (STATE.get("sopran") or ("", -1, 0))[1] == tn and re.search(r"Instant|Sorcery", typ):
            less += STATE["sopran"][2]
        if "{X}" in cost and any(x["n"] == "Nexos" for x in before["seats"][B]["bf"] + after["seats"][B]["bf"]):  # Version 426: Standardländer geben {C}{C}
            less += sum(1 for pn in names if pn in ("Plains", "Island", "Swamp", "Mountain", "Forest", "Wastes") or pn.startswith("Snow-Covered "))
        if "{X}" in cost:  # X-Zauber (Version 110): das angesagte X muss bezahlt sein (Regel 107.3a)
            mxl = next((re.match(re.escape(nm) + r" wählt für " + re.escape(name) + r" X = (\d+) ", l[2]) for l in new_log
                        if l[2].startswith(f"{nm} wählt für {name} X = ")), None)
            if mxl:
                cost = cost.replace("{X}", "{" + mxl.group(1) + "}")
            else:
                note("hinweis", f"{nm} wirkt {name} mit {{X}} ohne Ansage von X.")
        nxt = new_log[li + 1][2] if li + 1 < len(new_log) else ""
        if not paid and any(re.fullmatch(r"(.+): " + re.escape(nm) + " wirkt " + re.escape(name) + r" ohne Manakosten\.", l_[2]) for l_ in new_log[li + 1:li + 4]):
            if not any(re.search(r"(?m)^You may cast (?:\w+ )?spells (?:from your hand )?without paying their mana costs", T(x_).get("text") or "") for v_ in (before, after) for x_ in v_["seats"][B]["bf"]) \
                    and not any(l_[2].endswith(f"{nm} darf in diesem Zug Zauber aus der Hand ohne Manakosten wirken.") for l_ in after["log"][ab_:]):  # Version 519: Yusri
                note("regel", f"{nm} wirkt {name} ohne Manakosten, keine Karte erlaubt das.")
            cost = ""  # Version 442: Omniscience
        if nxt == f"{nm} wirkt {name} für die Ersatzkosten." and not paid:  # Version 492: Force of Vigor, Commandeer …
            if not re.search(r"(?i)rather than pay this spell's mana cost", info.get("text", "") or ""):
                note("regel", f"{nm} wirkt {name} für Ersatzkosten, die Karte erlaubt das nicht.")
            cost = ""
        if nxt == f"{nm} wirkt {name} ohne Manakosten (eigener Commander im Spiel)." and not paid:
            if not re.search(r"If you control a commander, you may cast this spell without paying its mana cost", info.get("text", "") or ""):
                note("regel", f"{nm} wirkt {name} ohne Manakosten, die Karte erlaubt das nicht.")
            elif not any(x.get("cmd") for x in list(bb.values()) + after["seats"][B]["bf"]):
                note("regel", f"{nm} wirkt {name} ohne Manakosten ohne eigenen Commander im Spiel.")
            cost = ""  # Flawless Maneuver, Fierce Guardianship u. Ä. (Version 98)
        if zone_ == "lib" and any(re.match(re.escape(nm) + r" zahlt [0-9]+ Leben statt der Manakosten von " + re.escape(name) + " ", l_[2]) for l_ in new_log):
            cost = ""  # Bolas's Citadel, Gwenom (Version 439)
        if cost and name in STATE.get("anycol", set()) and "{X}" not in cost:  # Mana wie Mana jeder Farbe (Siphon Insight, The Ruinous Powers)
            STATE["anycol"].discard(name)
            gen_, col_ = pips(cost)
            cost = "{%d}" % (gen_ + len(col_))
        mph_ = next((x_ for x_ in (re.match(re.escape(nm) + r" zahlt ([0-9]+) Leben für ([0-9]+) Manasymbole? von " + re.escape(name) + r" [(]", l_[2]) for l_ in new_log) if x_), None)
        if mph_:  # Phyrexianisches Mana (Version 447): 2 Leben je Symbol, mit K'rrik auch je {B}
            krr_ = any(x_["n"].startswith("K'rrik") for v_ in (before, after) for x_ in v_["seats"][B]["bf"])
            sy_ = [p_ for p_ in re.findall(r"[{][^}]+[}]", cost) if "/P}" in p_ or krr_ and "B" in p_]
            if int(mph_.group(1)) != 2 * int(mph_.group(2)) or int(mph_.group(2)) > len(sy_):
                note("regel", f"{nm} zahlt {mph_.group(1)} Leben für {name}, die Kosten {cost} erlauben das nicht.")
            for p_ in sy_[-int(mph_.group(2)):]:
                cost = (cost[::-1].replace(p_[::-1], "", 1))[::-1]
        if cost and not can_pay(cost, tax - less, sources) and not any(can_pay(cost, tax - less, v_) for v_ in andere_wahl(sources, wahl)):
            note("regel", f"{nm} wirkt {name} ({cost}{' + Steuer ' + str(tax) if tax else ''}) ohne ausreichendes Mana: bezahlt mit {paid or 'nichts'}.")
        # Zeitpunkt: nur im eigenen Zug in einer Hauptphase (außer Spontanzauber / Aufblitzen)
        if "Instant" not in typ and akw not in ("Madness", "Miracle") and not re.search(r"\bFlash\b", info.get("text", "")):  # Version 523: Madness und Miracle jederzeit (Regeln 702.35a, 702.94a)
            if on_turn != nm:
                note("regel", f"{nm} wirkt {name} im Zug eines Gegners (nur Spontanzauber oder Aufblitzen).")
            if after["phase"] == "combat" and _cast_after_attack(new_log, ver, nm):
                note("regel", f"{nm} wirkt {name} während des Kampfes (nur in einer Hauptphase erlaubt).")
    # Angriffe des Computers
    for p in after.get("prompts", []):
        if p["kind"] != "attack" or p["from"] != B or p["id"] in STATE.setdefault("seen_atk", set()):
            continue
        STATE["seen_atk"].add(p["id"])
        ptn = p.get("btn", tn_after)
        if p.get("pw"):  # Angriff auf einen Planeswalker: muss ein Planeswalker des Angegriffenen auf dem Spielfeld sein
            pc = all_before.get(p["pw"]) or all_after.get(p["pw"])
            if not pc or pc["seat"] != p["to"] or "Planeswalker" not in front(T(pc), "type"):
                note("regel", f"{nm} greift {p.get('pwn') or p['pw']} an, das kein Planeswalker von {after['seats'][p['to']]['name']} ist.")

        for x in p["atk"]:
            c = all_after.get(x["id"]) or all_before.get(x["id"])
            if not c or x.get("drop"):
                continue  # drop: getappt und angreifend ins Spiel gebracht (Kaalia, Regel 508.4), nicht angegriffen
            recast = any(l[0] > p.get("ver", 0) and l[2].startswith(f"{c['n']} von {nm} wird aufgelöst") for l in new_log)
            ausr_ = [e_ for l in new_log if l[0] <= p.get("ver", 0) for e_ in re.findall(r"^[^:]+: (.+) an " + re.escape(c["n"]) + r" angelegt[.]$", l[2])]
            if any(re.search(r"Equipped creature has [^.]*haste", (tx([e_]) or TX.get(e_) or {}).get("text", "") or "", re.I) for q_ in ausr_ for e_ in q_.split(", ")):
                continue  # Version 518: Eile beim Angriff durch Lightning Greaves; danach darf die Ausrüstung wechseln (Armory Automaton)
            if c.get("etb") == ptn and (all_before.get(x["id"]) or c).get("etb") == ptn and not kw(c, "Haste") and not bedingt_eile(c) and not lord_kw(c, "Haste", all_after.values()) and not recast \
                    and not ("(Kopie von " in c["n"] and re.search(r"\bhaste\b", (tx([c["n"].split("(Kopie von ")[1][:-1]]) or TX.get(c["n"].split("(Kopie von ")[1][:-1]) or {}).get("text", ""), re.I)):  # nach dem Angriff gestorben und neu gewirkt
                note("regel", f"{nm} greift mit {c['n']} an, obwohl die Kreatur erst in diesem Zug ins Spiel kam.")
            if kw(c, "Defender") and kw(all_before.get(x["id"]) or c, "Defender") and not any("Verteidiger von " + nm + " können in diesem Zug angreifen" in str(l[2]) for l in after["log"][-400:] if l[1] == after["turn"]) \
                    and not any(l[2].startswith((f"{c['n']}: {c['n']} erhält +3/+0", f"{c['n']}: {c['n']} erhält +1/+0")) and c["n"].startswith(("Nivix Cyclops", "Territorial Witchstalker")) for l in after["log"][-60:]):  # Version 461
                note("regel", f"{nm} greift mit {c['n']} an, obwohl sie Verteidiger hat.")
            if not is_creature(c) and any(c['id'] == y['id'] for q in after["seats"] for y in q["bf"]):  # im selben Schritt abgeräumte Raumschiffe zeigen wieder ihre gedruckten Typen
                note("regel", f"{nm} greift mit {c['n']} an, das keine Kreatur ist.")
            real = -1 if re.search(r"gets [+]\d+/[+]\d+ for each", front(T(c), "text")) else pt(c)[0]  # Zählungen (Faeburrow Elder) prüft test_effekte.py
            if not T(c).get("pt") and not re.search(r"\b\d+/\d+\b", c["n"]) or c.get("tok") and "Shapeshifter" in c["t"]:
                real = -1  # Version 533: Spielstein, dessen Werte in keiner Kartendatenbank stehen (Robot, Construct, Primo)
            if c.get("zone") != "bf" or x["id"] not in all_after:
                real = -1  # Version 534: nach dem Angriff gegangen (Chief Kyle), Marken sind dort schon weg
            if real >= 0 and x["p"] != real:
                note("hinweis", f"{nm} meldet für {c['n']} Stärke {x['p']}, laut Karte {real}.")
    # Blocks des Computers gegen meine Angriffe
    for p in after.get("prompts", []):
        if p["kind"] != "attack" or p["to"] != B or p["id"] in STATE.setdefault("seen_blk", set()):
            continue
        if p["state"] == "open":
            continue
        STATE["seen_blk"].add(p["id"])
        used = {}
        for a_id, b_id in (p.get("pairs") or {}).items():
            a_ = all_after.get(a_id) or all_before.get(a_id)
            b_ = all_before.get(b_id) or all_after.get(b_id)
            if not a_ or not b_:
                continue
            if (all_before.get(a_id) or {}).get("fd"):  # verdeckt angegriffen (2/2 ohne Fähigkeiten), erst danach aufgedeckt
                a_ = dict(a_, fd=True, n=a_["n"], t="Creature", text="", kw=[])
            used[b_id] = used.get(b_id, 0) + 1
            if used[b_id] > 1:
                note("regel", f"{nm} blockt mit {b_['n']} mehrere Angreifer.")
            if not is_creature(b_):
                note("regel", f"{nm} blockt mit {b_['n']}, das keine Kreatur ist.")
            bt = all_before.get(b_id)
            untapped_since = any(re.search(r"Runde \d+: " + re.escape(nm) + r" ist am Zug\. Enttappt", l[2]) for l in new_log)
            if bt and bt.get("tap") and not untapped_since:  # Mehrspieler: dazwischen kann sein eigener Zug (Enttappen) liegen
                note("regel", f"{nm} blockt mit der getappten Kreatur {b_['n']}.")
            if kw(a_, "Flying") and not any(kw(b_, w_) or lord_kw(b_, w_, all_before.values()) or lord_kw(b_, w_, all_after.values()) for w_ in ("Flying", "Reach")):
                note("regel", f"{nm} blockt den Flieger {a_['n']} mit {b_['n']} (ohne Fliegen/Reichweite).")
            if kw(a_, "Menace") and sum(1 for v_ in (p.get("pairs") or {}) if v_ == a_id) < 2:
                note("regel", f"{nm} blockt {a_['n']} (Bedrohlich) mit nur einer Kreatur.")


ALT_ZONE = {"gy": ("Flashback", "Retrace", "Jump-start", "Escape", "Mutate", "Harmonize", "Mayhem", "Disturb", "Bestow"), "ex": ("Foretell", "Madness")}
KX522_ERSATZ = ("Bestow", "Madness", "Miracle", "Evoke", "Dash", "Blitz", "Warp", "Spectacle", "Surge", "Prowl", "Freerunning", "Web-slinging", "Emerge", "Prototype", "Impending", "Cleave", "Awaken", "Harmonize", "Mayhem", "Disturb")
KX522 = KX522_ERSATZ + ("Offspring", "Squad", "Casualty", "Bargain", "Replicate", "Entwine", "Escalate", "Tiered", "Conspire", "Teamwork", "Gift", "Strive", "Demonstrate")
NUMW = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def alt_note(log, li, B):
    """Kostenregel, die der Tisch direkt nach einer Aktion des Computers ins Protokoll schreibt (z. B. „Flashback (Regel 702.34a): …“)."""
    for l in log[li + 1:li + 6]:
        m = re.match(r"([A-Z][a-z]+(?:-[a-z]+)?|More Than Meets the Eye) \(Regel (?:702|207)\.\d+[a-z]\): ", l[2])
        if m and l[3] == B:
            return m.group(1)
        if l[3] == B and (re.match(r".+ (?:wirkt|spielt|legt eine Karte verdeckt) ", l[2]) or " → " in l[2]):
            return None  # eine neue Aktion: die Kostenregel gehört zu ihr, nicht zur vorigen
    return None


def kw_cost(text, kw):
    m = re.search(r"(?m)^" + kw + r"(?: from \w+)?(?: \d+)?(?: |—)((?:\{[^}]+\})*)", text or "")
    return m.group(1) if m else None


def paid_sources(paid, before, after, B):
    out = []
    for pn in split_paid(paid, before, after, B):
        mpo_ = re.fullmatch(r"(\d+) ([WUBRGC]) \(Pool\)", pn)
        if mpo_:  # Mana aus dem Manapool (Rituale, Version 258)
            out += [(1, mpo_.group(2))] * int(mpo_.group(1))
            continue
        cand = [c for s_ in (before, after) for c in s_["seats"][B]["bf"] if c["n"] == pn.replace("🗑 ", "")]
        tx([x["n"] for s_ in (before, after) for x in s_["seats"][B]["bf"]])
        feld_ = list({x["id"]: x for s_ in (before, after) for x in s_["seats"][B]["bf"]}.values())
        if not cand and not pn.startswith("🗑 ") and any(re.search(r" spielt " + re.escape(pn) + r"[ .]", l_[2]) for l_ in after["log"][-40:]):
            tx([pn])  # Version 519: im selben Schritt gespielt und wieder zerstört (Sol Ring gibt auch dann zwei Mana)
            cand = [{"n": pn, "t": (TX.get(pn) or {}).get("type") or "", "id": "?", "tap": True}]
        ms = ((mana_feld(cand[0], feld_, before["seats"][B].get("hand") or []) or []) + (mana_of(cand[0]) or [])) if cand and not pn.startswith("🗑 ") else [(1, "WUBRG")]
        n_, cols_ = max(ms or [(0, "")], key=lambda o: (o[0], len(o[1])))
        if n_ and cand:
            n_ = extra_mana(n_, cand[0], before["seats"][B]["bf"] + alle_kelche(before))
        out.append((n_, cols_))
    return out


def einpraegen_508(log):
    """Extraplanar Lens, Ugin's Labyrinth, Semblance Anvil: was liegt laut Protokoll unter der Karte?"""
    for l_ in log:
        m_ = re.match(r"(Extraplanar Lens|Ugin's Labyrinth|Semblance Anvil): (.+?) geht ins Exil, (?:jedes Land|das Land|Zauber mit)", l_[2])
        if m_:
            STATE[{"E": "linse", "U": "labor", "S": "amboss"}[m_.group(1)[0]]] = m_.group(2)


def alle_kelche(*sichten):
    """Gauntlet of Power wirkt für alle Spieler (Version 510): die Exemplare auf allen Spielfeldern."""
    return [x for v in sichten for s_ in v["seats"] for x in s_["bf"] if x["n"] == "Gauntlet of Power"]


def zusatzland(c, src):
    """Caged Sun, Gauntlet of Power (nur Standardländer), Regal Behemoth: ein Mana mehr, bei gewählter Farbe nur, wenn das Land sie geben kann."""
    if c["n"] not in ("Caged Sun", "Gauntlet of Power", "Regal Behemoth") or c.get("fd") or "Land" not in (src.get("t") or ""):
        return 0
    if c["n"] == "Regal Behemoth":
        return 1
    if c["n"] == "Gauntlet of Power" and "Basic" not in src["t"]:
        return 0
    return int(not c.get("chc") or any(c["chc"] in o_[1] for o_ in mana_of(src)))


def extra_mana(n, src, bf):
    """Mana Reflection, Nyxbloom Ancient, Mirari's Wake …: Zusatzmana beim Tappen (Version 358) auch in der Prüfung zählen."""
    for c in {x["id"]: x for x in bf}.values():
        t = "" if c["fd"] else front(T(c), "text")
        n += int(c["n"] == "Extraplanar Lens" and STATE.get("linse") == src.get("n"))  # Version 508
        n += int(c["n"].startswith("Ultima, Origin of Oblivion") and "Land" in (src.get("t") or "") and "{C}" in (front(T(src), "text") or ""))  # Version 509
        n += zusatzland(c, src)  # Version 510
        if re.search(r"If you tap a permanent for mana, it produces twice as much", t):
            n *= 2
        elif re.search(r"If you tap a permanent for mana, it produces three times as much", t):
            n *= 3
        elif re.search(r"Whenever (?:you tap|a player taps) a (?:land|permanent|creature|nontoken creature|basic land|Swamp|Island|Forest|Plains|Mountain|Gate)[^.,]* for mana, (?:add|that player adds) ", t):
            n += 1
        elif "Whenever you tap a nonland permanent for mana, add one mana" in t and "Land" not in front(T(src), "type") + src.get("t", ""):  # Kinnan (Version 405)
            n += 1
        ma_ = re.search(r"Whenever enchanted (?:land|Forest) is tapped for mana, its controller adds an additional ((?:[{][WUBRGC][}])+|one mana)", t)
        if ma_ and c.get("att") and c["att"] == src.get("id"):  # Wild Growth, Utopia Sprawl
            n += ma_.group(1).count("{") or 1
    return n


def front(info, key):
    v = (info or {}).get(key, "") or ""
    return v.split(" // ")[0].split("\n//\n")[0]


def check_bot_board(v):
    """Nach dem Zug des Computers: Planeswalker mit Loyalität, Auren hängen an etwas (Regeln 306.5b, 704.5i, 704.5m)."""
    if v.get("status") == "done":
        return  # Version 529: Partie vorbei, es wird nicht mehr aufgeräumt
    B = GAME["bot"]
    s = v["seats"][B]
    on_bf = {c["id"] for x in v["seats"] for c in x["bf"]}
    for c in s["bf"]:
        if c["fd"] or c.get("tok"):
            continue
        typ = front(T(c), "type")
        if is_creature(c) and (c.get("cnt") or 0) < 0 and isinstance(c.get("pt"), list) and c["pt"][1] <= 0:  # Version 534
            note("regel", f"Kreatur {c['n']} des Computers liegt mit Widerstandskraft {c['pt'][1]} auf dem Spielfeld (Regel 704.5f).")
        for a_ in attached(c) if is_creature(c) else []:  # Version 534: Schutz vor einer Farbe löst Auren und Ausrüstung (Regeln 702.16c, 702.16d)
            f_ = set(re.findall(r"[WUBRG]", (T(a_).get("mana") or "").split(" // ")[0]))
            for w_ in re.findall(r"(?m)^Protection from (white|blue|black|red|green)", T(c).get("text", "") or ""):
                if {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}[w_] in f_ and not c.get("aurab"):
                    note("regel", f"{a_['n']} hängt an {c['n']}, obwohl die Kreatur Schutz vor {w_} hat (Regel 702.16c).")
        if "Planeswalker" in typ and c["cnt"] <= 0:
            note("regel", f"Planeswalker {c['n']} des Computers liegt mit {c['cnt']} Loyalität auf dem Spielfeld.")
        if "Aura" in typ:
            att = c.get("att")
            ok = att and (att in on_bf or (str(att).startswith("p") and not v["seats"][int(att[1:])]["conceded"]))
            if not ok:
                note("regel", f"Aura {c['n']} des Computers liegt ohne verzauberte Karte auf dem Spielfeld.")


def has_triggers(name):
    """Hat die Karte einen eigenen Auslöser beim Betreten oder einen anderen Auslöser (wie der Server sie erkennt)?"""
    tx([name])
    first = name.split(",")[0].strip()
    for line in TX.get(name, {}).get("text", "").split("\n"):
        line = re.sub(r"\s*\([^)]*\)", "", line).strip()
        if line == "//" and "Craft with" in TX[name]["text"]:
            break  # Version 524: die Rückseite kommt erst durch Craft ins Spiel
        if re.search(r"\bis turned face up\b", line):
            continue  # nur beim Aufdecken (Morph), nicht beim Betreten
        if re.match(r"(?:Landfall — )?Whenever (you|a player|an opponent) casts? |Whenever you draw a card, |(?:Landfall — )?Whenever a land (you control enters|enters)"
                    r"|Whenever (another|a) (nontoken )?(legendary )?(creature|[A-Z][a-z]+) (you control enters|enters(?: the battlefield)? under your control)"
                    r"|Whenever (another|a|an) (historic |nontoken |artifact |enchantment |legendary )?permanent you control(?: with mana value \d+ or greater)? enters, "
                    r"|Whenever you (surveil|discard one or more land cards|cast your first spell with \{X\} in its mana cost each turn), |Whenever equipped creature dies, ", line):
            continue  # Ereignis-Auslöser: ab Version 83 beim Ereignis ausgeführt (oder wie bisher gemeldet)
        if re.match(r"Whenever (.+?) attacks(?: an opponent)?, |Whenever you attack, |Whenever (.+?) deals? combat damage to a player, |Whenever (.+?) becomes tapped, "
                    r"|At the beginning of combat on your turn, |At the beginning of your end step, ", line):
            continue  # Kampf- und Endsegment-Auslöser: ab Version 84 beim Ereignis ausgeführt (oder wie bisher gemeldet)
        m = re.match(r"When(?:ever)? (.+?) enters(?: the battlefield)?(?: or [^,]+)?, (.+)$", line)
        if m and re.match(r"if the gift was|if (?:its|this \w+'s) [\w-]+ cost was paid, |if (?:they were|it was|he was|she was) (?:cast using web-slinging|bargained), ", m.group(2)):
            continue  # Version 522: nur mit den genannten Kosten (geprüft in test_effekte.py)
        if m and m.group(2).startswith("if it was kicked, "):
            continue  # nur mit bezahltem Kicker (Regel 702.33d); ohne Kicker gibt es nichts auszuführen
        if m and (re.fullmatch(r"this \w+", m.group(1)) or m.group(1) in (name, first, first.split()[0])):
            return True
        # andere Ereignis-Auslöser (Sterben, Angreifen, Lebensgewinn …) führt der Computer ab Version 316 beim Ereignis aus;
        # Unbekanntes meldet er weiter beim Betreten (geprüft in test_effekte.py, „unbekannte Wirkung wird weiter gemeldet“)
    return False


def _active_tn(before, after, tn):
    return tn


def _cast_after_attack(log, ver, nm):
    """Hat der Computer in diesem Zug schon angegriffen und ist noch nicht in Hauptphase 2? (nur Einträge seit dem
    letzten Zugwechsel vor ver zählen – im Mehrspieler liegen mehrere Züge zwischen zwei Prüfungen)"""
    atk = False
    for l in log:
        if l[0] >= ver:
            break
        if re.search(r"beendet den Zug\. Runde|ist am Zug\.", l[2]):
            atk = False
        elif re.match(re.escape(nm) + r" greift .+ an:", l[2]):
            atk = True
        elif l[2] == f"{nm}: Hauptphase 2.":
            atk = False
    return atk


def split_paid(paid, before, after, B):
    if not paid:
        return []
    known = {c["n"] for s in (before, after) for c in s["seats"][B]["bf"] + s["seats"][B]["gy"]}
    parts, out, buf = paid.split(", "), [], ""
    while parts:  # Version 535: immer den längsten passenden Namen („Jace, Multiverse Architect (Land)“ vor dem Spielstein „Jace“)
        for k in range(len(parts), 0, -1):
            m = re.fullmatch(r"(?:([0-9]+)× )?(.+)", ", ".join(parts[:k]))
            if m and m.group(2) in known:
                out += [m.group(2)] * int(m.group(1) or 1)
                del parts[:k]
                break
        else:
            break
    for p in parts:
        buf = p if not buf else buf + ", " + p
        m = re.match(r"(\d+)× (.+)", buf)
        n, name = (int(m.group(1)), m.group(2)) if m else (1, buf)
        if name in known or name.replace("🗑 ", "") in known or name.startswith("🗑 ") or re.fullmatch(r"\d+ [WUBRGC] [(]Pool[)]", name):
            out += [name] * n
            buf = ""
    if buf:
        out.append(buf)
    return out


def check_turn_start(v):
    """Beim Wechsel Computer -> ich: Handkartenlimit, gezogene Karten, Enttappen."""
    B = GAME["bot"]
    s = v["seats"][B]
    texte, alle = [l[2] for l in v["log"]], [x["name"] for x in v["seats"]]
    ende = max([k for k, t_ in enumerate(texte) if t_.startswith(s["name"] + " beendet den Zug.")] or [0])
    late = max(0, bibliothek.summe(texte[ende + 1:], s["name"], alle)[1])  # nach dem Zugende gezogen (Auslöser in fremden Zügen)
    if s["n"]["hand"] - late > 7 and not s.get("nomax"):  # „no maximum hand size“ (Praetor's Counsel)
        note("regel", f"{s['name']} beendet den Zug mit {s['n']['hand']} Handkarten (Limit 7).")
    lib = STATE.get("bot_lib")
    if s["n"]["lib"] == 0 and lib == 0 and not any(l[2] == f"{s['name']} kann laut Kartentext gerade nicht verlieren (leere Bibliothek)." and l[1] >= v["turn"] - 1 for l in v["log"]):  # Version 535: Darksteel Angel
        note("regel", f"{s['name']} müsste aus leerer Bibliothek ziehen und damit verlieren (704.5b), spielt aber weiter.")
    STATE["bot_lib"] = None
    check_bot_board(v)
    for cn, kind in STATE.get("pend") or []:
        note("regel", f"Auslöser von {cn} ({kind}) wurde vom Computer weder ausgeführt noch gemeldet.")
    STATE["pend"] = []


# ------------------------------------------------------------------ meine Seite
def todesb(v, c):
    """Todesberührung im Kampf: Unter Humility zählt der Aufdruck nicht, auch wenn die Karte danach im Friedhof liegt (Version 536)."""
    return kw(c, "Deathtouch") and not (demut(v) and c.get("zone") != "bf" and "Creature" in front(T(c), "type"))


def my_fights(v):
    """Meine Kreaturen, die einen Zweikampf verloren haben, in den Friedhof (Commander in die Kommandozone)."""
    me, moved = v["me"], 0
    done = STATE.setdefault("fights_done", set())
    allc = cards_by_id(v)
    for p in v.get("prompts", []):
        if p["kind"] != "attack" or p["state"] != "done" or not p.get("fights") or p["id"] in done:
            continue
        done.add(p["id"])
        for f in p["fights"]:
            a_, b_ = allc.get(f["a"]), allc.get(f["b"])
            for x in (a_, b_):
                if x and p.get("tn") is not None:
                    STATE.setdefault("kampf_tn", {})[x["id"]] = p["tn"]
            if b_ and f.get("bp") is not None and pt(b_)[0] != f["bp"]:  # Version 145: Stärke beim Kampf (Tisch) gegen jetzt (z. B. Psychosis Crawler)
                STATE.setdefault("bp_diff", []).append((b_["n"], f["bp"], pt(b_)[0]))
                if os.environ.get("DUELLE_BP"):
                    print(f"  [bp] {b_['n']}: Stärke beim Kampf {f['bp']}, jetzt {pt(b_)[0]}", flush=True)
            for mine, other, power in ((a_, b_, f.get("bp")), (b_, a_, f["ap"])):  # Stärke des Blockers so, wie der Tisch sie beim Kampf festhielt
                if not mine or not other or mine["seat"] != me or mine["zone"] != "bf":
                    continue
                dmg = power if power is not None else pt(other)[0]
                if dmg >= max(1, pt(mine)[1]) and pt(mine)[1] >= 0 or (dmg and todesb(v, other)):
                    act("move", id=mine["id"], to="cz" if mine["cmd"] else "gy")
                    moved += 1
            # tote Kreaturen des Computers: macht er selbst – prüfen wir später
            STATE.setdefault("bot_should_die", []).extend(
                [(x["id"], x["n"]) for x, o, pw, tg in ((a_, b_, f.get("bp"), f.get("at")), (b_, a_, f["ap"], f.get("bt")))  # Widerstandskraft beim Kampf (Biomass Mutation, Version 315)
                 if x and o and x["seat"] in (GAME.get("bots") or [GAME["bot"]]) and "*" not in (T(x).get("pt") or "")  # „*/1+*“ hängt vom Spiel ab
                 and (((pw if pw is not None else pt(o)[0]) >= max(1, tg if tg is not None else pt(x)[1] if pt(x)[1] >= 0 else 999))
                                                             or (todesb(v, o) and (pw if pw is not None else pt(o)[0])))])
    return moved


def check_bot_dead(v):
    lst = STATE.get("bot_should_die") or []
    keep = []
    allc = cards_by_id(v)
    unz_ = STATE.get("unz_vor") or set()  # Version 535: im Kampf durch eine Aura unzerstörbar, die im selben Schritt ging (Darksteel Mutation, Besitzer ausgeschieden)
    STATE["unz_vor"] = {i_ for i_, c_ in allc.items() if c_["zone"] == "bf" and c_.get("aurab") and kw(c_, "Indestructible")}
    lst = [q_ for q_ in lst if q_[0] not in unz_]
    moved = set()
    for b in GAME.get("bots") or [GAME["bot"]]:
        nm = v["seats"][b]["name"]
        moved |= {(b, re.match(re.escape(nm) + r": (.+) → ", l[2]).group(1)) for l in v["log"][-250:]  # Version 534: auch nach einem langen Zug (Vizier of Many Faces kam als Kopie zurück)
                  if l[3] == b and re.match(re.escape(nm) + r": (.+) → ", l[2])}
    if v.get("status") == "done" or len(v["seats"]) == 2 and any("scheidet aus" in l[2] for l in v["log"][-6:]):
        lst = []  # Version 220: Partie mit diesem Kampfschaden beendet, keine zustandsbasierten Aktionen mehr
    shd = {l[2].split(" von ")[0] for l in v["log"][-60:] if "Eine Schildmarke wird entfernt" in l[2]}  # Schildmarke (Regel 122.1c)
    for cid, n in lst:
        c = allc.get(cid)
        if c and (c.get("etb") is None or c["etb"] > STATE.get("kampf_tn", {}).get(cid, 10 ** 9)):
            continue  # Version 535: im Kampf gestorben und später neu ins Spiel gekommen (Abaddon the Despoiler); verdeckt ist der Zeitpunkt nicht zu sehen
        if any(f"{n} erhält Indestructible bis Zugende".lower() in l[2].lower() or f"{n} – Indestructible bis Zugende" in l[2]
               or l[2].endswith(": eine verdeckte Karte erhält Indestructible bis Zugende.") and any(f" deckt {n} auf (" in l_[2] and l_[1] == l[1] for l_ in v["log"][-250:])  # Version 535: danach aufgedeckt
               or "Indestructible bis Zugende" in l[2] and (n in l[2] or re.search(r" und \d+ weitere", l[2])) for l in v["log"][-250:]):  # Version 533: Sammelzeile
            continue  # im Kampf unzerstörbar gemacht (Regel 702.12b)
        if any(re.search(r" wählt (\w+) – \d+ Kreature?n? .*unzerstörbar bis Zugende", l[2]) and re.search(r" wählt (\w+) – ", l[2]).group(1) in n + ' ' + ((c or {}).get('t') or '') for l in v["log"][-250:]):
            continue  # And They Shall Know No Fear (Version 491)
        if c and "As long as your life total is less than or equal to half your starting life total" in wirksam(c) and v["seats"][c["seat"]]["life"] <= 20:
            continue  # Version 534: Myrkul, Lord of Bones
        if c and c.get("cmd") and any(m_ == n for _, m_ in moved):
            continue  # Version 534: unter fremder Kontrolle gestorben und neu gewirkt (Mirko)
        if c and (kw(c, "Indestructible") or lord_kw(c, "Indestructible", allc.values())):
            continue  # Regel 702.12b (Captain Marvel, Apex Avenger)
        if c and c["zone"] == "bf" and (c["seat"], n) not in moved and n not in shd:
            keep.append((cid, n))
    keep = [(cid, n) for cid, n in keep if not any(f" holt {n} aus dem Friedhof ins Spiel" in l[2] or f" holt {n} aus dem Friedhof aufs Spielfeld" in l[2] or f": {n} kommt mit einer Endgültigkeitsmarke ins Spiel" in l[2] or f" holt {n} aus dem Friedhof zurück" in l[2] or " aus allen Friedhöfen ins Spiel: " in l[2] and n in l[2] for l in v["log"][-60:])]  # auf der Gegenseite gestorben und wiederbelebt (Tariel, Version 409)
    keep = [(cid, n) for cid, n in keep if not n.endswith(" (Aura)")  # Harold and Bob ist schon als Aura zurück
            and not any(f", {n} kommt als Warlock ins Spiel." in l[2] for l in v["log"][-60:])  # Version 520: Lorcan
            and not any(n + " von " in l[2] and " regeneriert sich" in l[2] or l[2].startswith(n + " bleibt im Spiel: ") for l in v["log"][-60:])]
    for cid, n in keep:
        k = STATE.setdefault("dead_warned", set())
        if cid not in k:
            k.add(cid)
            note("regel", f"Kreatur {n} des Computers hat tödlichen Schaden erhalten, bleibt aber auf dem Spielfeld.")
    STATE["bot_should_die"] = []


def answer_prompts(v):
    me, n = v["me"], 0
    for p in v.get("prompts", []):
        if p["state"] != "open":
            continue
        if p["kind"] == "react" and p["from"] != me and not p["answers"].get(str(me)):
            act("reply", pid=p["id"], r="pass"); n += 1
        elif p.get("to") == me and p["kind"] in ("target", "damage", "wipe"):
            act("answer", pid=p["id"]); n += 1
        elif p.get("to") == me and p["kind"] == "attack":
            bl_ = my_blocks(v, p)
            r_ = act("answer", pid=p["id"], blocks=bl_); n += 1
            for _ in range(6):  # Version 479: Blockpflicht (Regel 509.1c) erfüllen
                name_ = re.match(r"(.+?) muss geblockt werden, wenn du kannst", str(r_.get("error") or ""))
                ziel_ = next((x["id"] for x in p["atk"] if name_ and x["n"] == name_.group(1) and x["id"] not in bl_), None)
                if ziel_ is None:
                    break
                eig_ = [c["id"] for c in v["seats"][me]["bf"] if (is_creature(c) or c["fd"]) and not c["tap"]]
                eig_.sort(key=lambda c: any(c in str(w).split(",") for w in bl_.values()))
                for c_ in eig_ + [f"{x},{y}" for x in eig_ for y in eig_ if x != y]:
                    neu_ = {k: w for k, w in bl_.items() if not set(str(w).split(",")) & set(c_.split(","))}
                    neu_[ziel_] = c_
                    r2_ = P("/api/ot_act", code=CODE, client=ME, op="answer", args=json.dumps({"pid": p["id"], "blocks": neu_}))
                    if not r2_.get("error") or "muss geblockt werden" in r2_["error"] and not r2_["error"].startswith(name_.group(1) + " muss"):
                        bl_, r_ = neu_, r2_
                        break
                else:
                    note("fehler", f"Blockpflicht nicht erfüllbar: {r_['error']}", {"blocks": bl_})
                    break
            if "nur mit einer Kreatur blocken" in str(r_.get("error")):  # Mirri (Version 389)
                r_ = act("answer", pid=p["id"], blocks=dict(list(bl_.items())[:1]))
            if r_.get("error"):  # Version 403: abgelehnter Block (bleibt als Hinweis im Bericht), dann ohne Blocker
                act("answer", pid=p["id"], blocks={})
        elif p.get("to") == me and p["kind"] in ("feld", "suche", "ziele"):  # Version 403
            if p["kind"] == "feld":
                act("answer", pid=p["id"], act="do", w=p["opts"][0] if p.get("opts") else "Elf")
            elif p["kind"] == "suche":
                r = act("search", pid=p["id"])
                act("answer", pid=p["id"], act="do", ids=[c["id"] for c in r.get("peek") or [] if c.get("passt")][:p["regel"]["n"]])
            else:
                act("answer", pid=p["id"], act="no")
            n += 1
        elif p.get("to") == me and p["kind"] == "wirkung":  # Version 404: Wirkungen über den Tisch ausführen
            r = act("answer", pid=p["id"], act="do", ziele=[(x["wahl"][0]["id"] if x.get("wahl") else "") for x in p["schritte"]])
            if r.get("error"):
                act("answer", pid=p["id"], act="decline")
            n += 1
        elif p.get("to") == me and p["kind"] == "choice":  # Auswahlfragen (Version 350): beide Antworten vorkommen lassen
            r = act("answer", pid=p["id"], w=random.randrange(len(p["opts"])))
            if r.get("error"):  # nicht bezahlbar: letzte Antwort („Nicht zahlen“)
                act("answer", pid=p["id"], w=len(p["opts"]) - 1)
            n += 1
    return n


def my_blocks(v, p):
    me = v["seats"][v["me"]]
    free = [c for c in me["bf"] if is_creature(c) and not c["tap"] and not c["fd"] and not c.get("noblk")
            and not (c.get("eot") or {}).get("noblk")]  # Taunt from the Rampart (Version 156), Renegade Tactics (Version 162)
    free.sort(key=lambda c: sum(pt(c)))
    life, pairs = me["life"], {}
    allc = cards_by_id(v)
    atk = sorted(p["atk"], key=lambda x: -x["p"])
    darf = p.get("blk") or {}  # Version 403: der Tisch nennt die erlaubten Blocker
    for x in atk:
        a_ = allc.get(x["id"])
        if not a_:
            continue
        ok = [b for b in free if b["id"] in darf.get(x["id"], [])]
        if kw(a_, "Menace") or (a_.get("eot") or {}).get("unbl"):  # Slip Through Space (Version 162)
            continue
        good = [b for b in ok if pt(b)[1] > x["p"] and not kw(a_, "Deathtouch")] or [b for b in ok if pt(b)[0] >= pt(a_)[1] and not b["cmd"]]
        if good:
            pairs[x["id"]] = good[0]["id"]; free.remove(good[0])
    for x in atk:  # Version 403: Menace mit zwei Blockern, wenn beide zusammen den Angreifer besiegen
        ok = [b for b in free if b["id"] in darf.get(x["id"], []) and not b["cmd"]]
        if x["id"] in (p.get("men") or []) and x["id"] not in pairs and len(ok) > 1 and pt(ok[-1])[0] + pt(ok[-2])[0] >= pt(allc[x["id"]])[1]:
            pairs[x["id"]] = ok[-1]["id"] + "," + ok[-2]["id"]
            free = [b for b in free if b not in ok[-2:]]
    rest = sum(x["p"] for x in atk if x["id"] not in pairs)
    for x in atk:
        if rest < life or x["id"] in pairs:
            continue
        a_ = allc.get(x["id"])
        if not a_ or kw(a_, "Menace"):
            continue
        ok = [b for b in free if b["id"] in darf.get(x["id"], [])]
        if ok:
            pairs[x["id"]] = ok[0]["id"]; free.remove(ok[0]); rest -= x["p"]
    return pairs


def my_turn(v):
    me_i = v["me"]
    tn = v["tn"]
    s = v["seats"][me_i]
    if v["phase"] in ("upkeep", "draw"):
        act("draw")
        return True
    st = STATE.setdefault("my", {})
    if st.get("land") != tn:
        st["land"] = tn
        lands = [c for c in s["hand"] if is_land(c)]
        if lands:
            best = max(lands, key=lambda c: (not enters_tapped(c), len(set("".join(cols for _, cols in mana_of(c))))))
            act("play", id=best["id"])  # getappt ins Spiel kommende Länder tappt der Server selbst
            return True
    # Zaubern (nur Hauptphase 1 vor dem Angriff bzw. Hauptphase 2)
    if v["phase"] in ("main1", "main2") and not v.get("stack"):
        best = None
        for zn in ("cz", "hand"):
            for c in s[zn]:
                if is_land(c) or not c["m"] or "{X}" in c["m"] or (STATE.get("verboten") or {}).get(c["id"]) == (tn, v["phase"]):
                    continue
                info = T(c)
                typ = info.get("type", c["t"])
                if "Instant" in typ or "Sorcery" in typ or "Aura" in typ:
                    continue  # Planeswalker wirkt die Testseite (ohne Fähigkeiten), damit der Computer sie angreifen kann
                tax = 2 * c.get("casts", 0) if zn == "cz" else 0
                pay = plan_pay(s["bf"], c["m"], tax, tn, skip=c["id"])
                if pay is None:
                    continue
                val = mv(c["m"]) + tax + (2 if c["cmd"] else 0)
                if not best or val > best[0]:
                    best = (val, c, pay)
        if best:
            if re.search("verbietet das|kannst du keine Zauber wirken", str(act("play", id=best[1]["id"], pay=best[2]).get("error"))):  # Version 442, 524: Bilbo's Gambit
                STATE.setdefault("verboten", {})[best[1]["id"]] = (tn, v["phase"])
            return True
    # Angreifen
    if st.get("atk") != tn and v["phase"] in ("main1", "combat"):
        st["atk"] = tn
        alive = [b for b in GAME.get("bots") or [GAME["bot"]] if not v["seats"][b]["conceded"]]
        if not alive:
            return False
        B = rnd.choice(alive)  # Mehrspieler: einen zufälligen Computer angreifen, der noch im Spiel ist
        blockers = [c for c in v["seats"][B]["bf"] if is_creature(c) and not c["tap"] and not c["fd"]]
        atk = []
        for c in s["bf"]:
            if not is_creature(c) or c["tap"] or c["fd"]:
                continue
            if c.get("etb") == tn and not kw(c, "Haste"):
                continue
            if kw(c, "Defender"):
                continue
            p_, t_ = pt(c)
            if p_ <= 0:
                continue
            fly = kw(c, "Flying")
            danger = [b for b in blockers if (not fly or kw(b, "Flying") or kw(b, "Reach")) and pt(b)[0] >= t_ and pt(b)[1] > p_]
            if not danger:
                atk.append({"id": c["id"], "p": p_, "vig": kw(c, "Vigilance")})
        if atk:
            pws = [c for c in v["seats"][B]["bf"] if not c["fd"] and "Planeswalker" in front(T(c), "type") and 0 < c["cnt"] <= sum(x["p"] for x in atk)]
            if pws:  # besiegbaren Planeswalker des Computers angreifen (prüft den Angriff auf Planeswalker, Version 81)
                act("attack", target=B, pw=pws[0]["id"], atk=atk)
            else:
                mh_ = re.search(r"höchstens ([0-9]+) Kreatur", str(act("attack", target=B, atk=atk).get("error")))  # Mirri, Crawlspace, Silent Arbiter
                if mh_:
                    act("attack", target=B, atk=sorted(atk, key=lambda x: -x["p"])[:int(mh_.group(1))])
            return True
    # Kampf verrechnen, wenn der Computer geblockt hat
    for p in v.get("prompts", []):
        if p["kind"] == "attack" and p["from"] == me_i and p["state"] == "blocked":
            act("combat", pid=p["id"])
            return True
    if v["phase"] in ("main1", "combat"):
        act("phase", p="main2")
        return True
    if len(s["hand"]) > 7:
        worst = max(s["hand"], key=lambda c: (not is_land(c), mv(c["m"])))
        act("move", id=worst["id"], to="gy")
        return True
    def mark():  # Extra-Karten zählen ab hier für den nächsten Zug des Computers (nicht aus seinem ersten Zug übernehmen)
        STATE["bot_lib"] = None if v["seats"][GAME["bot"]]["conceded"] else v["seats"][GAME["bot"]]["n"]["lib"]
    per_bot(mark)
    r = act("pass")
    if r.get("error"):
        answer_prompts(view())
        act("pass", force=1)
        note("hinweis", "Zug musste mit „ohne Warten“ beendet werden: " + r["error"])
    return True


# ------------------------------------------------------------------ Partie
def boterr():
    """Vom Server abgelehnte Aktionen der Computer (die Ansicht zeigt je Platz die letzten fünf)."""
    v = view()
    return [e for b in GAME.get("bots") or [GAME["bot"]] for e in (v["seats"][b].get("boterr") or [])]


def schritt(v0, v1):
    """Ein einzelner Schritt im Mehrspieler: jeden Computer prüfen, am Ende seines eigenen Zugs auch Karten und Handlimit."""
    LAST["v"] = v1
    neu = [l for l in v1["log"] if l[0] > v0["ver"]]
    GAME.setdefault("voll", []).extend(neu)
    tx([c["n"] for s in v1["seats"] for k in ("bf", "cz", "ex", "gy") for c in s.get(k, [])])

    def pruefen():
        b = GAME["bot"]
        check_bot(v0, v1)
        if v0["active"] == b and v1["tn"] != v0["tn"] and not v1["seats"][b]["conceded"]:
            check_turn_start(v1)
    per_bot(pruefen)


def play_game(nr, my_deck, bot_deck, more=()):
    """Eine Partie: Tester gegen den Computer mit bot_deck; more = Decks weiterer Computer-Gegner (Mehrspieler)."""
    global CODE
    STATE.clear(); BST.clear()
    GAME.clear(); GAME.update(nr=nr, round=0)
    CODE = P("/api/ot_create", client=ME, name="Tester", seats=2 + len(more), life0=40)["code"]
    act("deck", kind="precon", id=my_deck["id"])
    act("ready")
    for d_ in (bot_deck,) + tuple(more):
        act("addbot", id=d_["id"])
    v = view()
    GAME["bots"] = [j for j, s in enumerate(v["seats"]) if s["bot"]]
    GAME["bot"] = GAME["bots"][0]
    tx([c for s in (my_deck, bot_deck) for c in []])
    act("start")
    v = view()
    while v["status"] == "mull":
        me = v["seats"][v["me"]]
        if me["bottom"]:
            worst = max(me["hand"], key=lambda c: (not is_land(c), mv(c["m"])))
            act("bottom", id=worst["id"])
        else:
            lands = sum(1 for c in me["hand"] if is_land(c))
            act("keep" if 2 <= lands <= 5 or me["mulls"] >= 2 else "mull")
        v = view()
    tx([c["n"] for s in v["seats"] for k in ("bf", "hand", "cz") for c in s.get(k, [])])
    steps, idle, last_ver, prev_active = 0, 0, -1, None
    t0 = time.time()
    while v["status"] == "play" and steps < 4000:
        steps += 1
        GAME["round"] = v["turn"]
        if v["turn"] > MAX_ROUNDS:
            note("hinweis", f"Rundenlimit {MAX_ROUNDS} erreicht, Partie abgebrochen.")
            break
        if v["active"] == v["me"] and STATE.get("my_tn") != v["tn"]:
            if STATE.get("my_tn") is not None and not os.environ.get("CDB_TEST_BILDER"):
                per_bot(lambda: None if v["seats"][GAME["bot"]]["conceded"] else check_turn_start(v))
            STATE["my_tn"] = v["tn"]
        tx([c["n"] for s in v["seats"] for k in ("bf", "hand", "cz") for c in s.get(k, [])])
        before = v
        LAST["v"] = v
        if my_fights(v):
            v = view()  # tote eigene Kreaturen sind jetzt im Friedhof: mit dem neuen Stand weiterplanen
            before = LAST["v"] = v
        if answer_prompts(v):
            pass
        elif v["active"] == v["me"]:
            my_turn(v)
        else:
            # Computer ist am Zug und wartet nicht auf mich?
            if v["ver"] == last_ver:
                idle += 1
                if idle >= 2:
                    note("fehler", "Stillstand: Der Computer ist am Zug, handelt aber nicht.",
                         {"phase": v["phase"], "prompts": [p for p in v["prompts"] if p["state"] in ("open", "blocked")][-3:],
                          "stack": [c["n"] for c in v.get("stack", [])], "boterr": boterr()})
                    act("pass", force=1)  # als Gastgeber den Zug des Computers beenden
                    idle = 0
            else:
                idle = 0
            last_ver = v["ver"]
            v2 = view()
            if v2["ver"] == v["ver"]:
                # dem Computer einen Anstoß geben: eine harmlose eigene Aktion löst ot_bot_run aus
                r_ = P("/api/ot_act", code=CODE, client=ME, op="dice", args=json.dumps({"sides": 2}))
                GAME["still"] = GAME.get("still", 0) + 1 if r_.get("ver") == v["ver"] + 1 else 0  # Version 529: nur der Würfel hat etwas geändert
                if GAME["still"] >= 3:
                    GAME["still"] = 0
                    bl_ = (bilder() or [{}])[-1]
                    note("fehler", "Stillstand: Der Computer ist am Zug, handelt aber nicht (auch nicht nach einem Anstoß).",
                         {"phase": v["phase"], "aktiv": v["active"], "wartet": [str(p)[:300] for p in bl_.get("wartet") or []], "boterr": boterr(), "log": [l[2] for l in v["log"][-25:]]})
                    act("pass", force=1)
        after = view()
        LAST["v"] = after
        if OUT and steps % 150 == 149:  # Zwischenstand, falls eine Partie nicht endet (Version 409)
            with open(os.path.join(OUT, "laufend.json"), "w", encoding="utf-8") as f:
                json.dump({"schritte": steps, "ansicht": after}, f, ensure_ascii=False, indent=0)
        for zw in [z_ for z_ in bilder() if z_["code"] == CODE]:  # Version 529: jeden Schritt einzeln prüfen
            if before["ver"] < zw["ver"] < after["ver"]:
                schritt(before, zw)
                before = zw
        LAST["v"] = after
        if os.environ.get("CDB_TEST_BILDER"):
            schritt(before, after)
        else:
            per_bot(lambda: check_bot(before, after))
        check_bot_dead(after)
        v = after
    v = view()
    s_me, s_bot = v["seats"][v["me"]], v["seats"][GAME["bot"]]
    errs = boterr()
    if errs:
        note("fehler", "Der Computer hat abgelehnte Aktionen versucht.", errs)
    w_ = v.get("winner")
    res = {"nr": nr, "me": my_deck["name"], "bot": bot_deck["name"], "status": v["status"],
           "winner": ("Tester" if w_ == v["me"] else "Computer" if w_ == GAME["bot"] else
                      f"Computer {GAME['bots'].index(w_) + 1}" if w_ in GAME["bots"] else "keiner"),
           "bots": [d_["name"] for d_ in (bot_deck,) + tuple(more)], "lives": [s["life"] for s in v["seats"]],
           "rounds": v["turn"], "life": [s_me["life"], s_bot["life"]], "finale": v.get("finale"),
           "secs": round(time.time() - t0, 1),
           "bot_bf": len(s_bot["bf"]), "my_bf": len(s_me["bf"]), "lib": [s_me["n"]["lib"], s_bot["n"]["lib"]]}
    if v["status"] != "done" and v["turn"] <= MAX_ROUNDS:
        note("fehler", f"Partie endet nicht regulär (Status {v['status']} nach {steps} Schritten).")
    if OUT:
        with open(os.path.join(OUT, f"partie{nr:02d}.log.json"), "w", encoding="utf-8") as f:
            json.dump({"result": res, "log": GAME.get("voll") or v["log"]}, f, ensure_ascii=False, indent=0)
    return res


def main():
    start_server()
    pre = [x for x in G("/api/precons?q=") if x.get("id")]
    if len(pre) < 2:
        sys.exit("Zu wenige Precons in der Datenbank.")
    rnd.shuffle(pre)
    results = []
    for nr in range(1, N_GAMES + 1):
        my_deck, bot_deck = pre[(2 * nr) % len(pre)], pre[(2 * nr + 1) % len(pre)]
        print(f"Partie {nr}: Tester ({my_deck['name']}) gegen Computer ({bot_deck['name']})")
        res = play_game(nr, my_deck, bot_deck)
        print("  ->", json.dumps({k: res[k] for k in ("winner", "rounds", "life", "secs")}, ensure_ascii=False))
        results.append(res)
    if OUT:
        with open(os.path.join(OUT, "ergebnis.json"), "w", encoding="utf-8") as f:
            json.dump({"results": results, "findings": FIND}, f, ensure_ascii=False, indent=1)
    bad = [f for f in FIND if f["kind"] in ("regel", "fehler")]
    won = sum(1 for r in results if r["winner"] == "Computer")
    print(f"Computer-Duelle: {len(results)} Partien, Computer gewinnt {won}; {len(bad)} Regelverstöße/Fehler, "
          f"{len(FIND) - len(bad)} Hinweise; Bibliothek in {STATS['schritte']} Schritten nachgezählt, {STATS['offen']} ohne genaue Zahl")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
