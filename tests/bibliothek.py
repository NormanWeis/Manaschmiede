"""Zählt aus einer Protokollzeile, wie viele Karten dadurch die Bibliothek eines Spielers verlassen (Version 533).

weg(zeile, name, alle) -> (mindestens, höchstens); zurückgelegte Karten zählen negativ. Steht in der Zeile nicht, wie viele
Karten es sind, ist die Spanne entsprechend weit: Solche Schritte kann der Prüfer nicht nachrechnen und meldet sie nicht.
"""
import re

OFFEN = (-999, 999)
ZAHL = {"eine": 1, "einen": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7}
Z = r"(\d+|eine|zwei|drei|vier|fünf|sechs|sieben)"


def _z(t):
    return ZAHL.get(t) or int(t)


def _liste(t):
    """Aufzählung von Kartennamen; Namen dürfen selbst ein Komma enthalten."""
    return (0, 0) if t in ("nichts", "–", "keine") else (1, t.count(", ") + 1)


# § steht für den Spielernamen. Die erste passende Regel gilt; Zahl = fester Wert, Funktion = aus dem Treffer berechnet.
REGELN = [
    # Zugwechsel
    (r".*§ (?:ist am Zug\.|hat einen Zusatzzug).*zieht eine Karte", 1),
    (r".* beendet den Zug\. Runde", 0),
    # Ziehen und gleich wieder zurücklegen
    (r".*§ legt " + Z + r" Handkarten? unter die Bibliothek und zieht ebenso viele", 0),
    (r".*§ mischt " + Z + r" Karten? ein und zieht ebenso viele", 0),
    (r".*§ wirft " + Z + r" Karten? ab und zieht ebenso viele", lambda m: _z(m[1])),
    (r".*: .+ zieht \d+ Karten? statt §", 0),
    (r"Deep Space 9: (\d+) Karten? ins Exil, davon ins Spiel", lambda m: (0, int(m[1]))),
    (r"Abstract Performance: § nimmt ", (0, 8)),
    (r"Abstract Performance: ", OFFEN),
    (r".*: (\d+) Karten? von § ins Exil\.$", lambda m: int(m[1])),
    (r"Furious Rise: § darf .+ aus dem Exil spielen", 1),
    (r"Superior Foes of Spider-Man: .+ ins Exil; § darf die Karte spielen", 1),
    (r".*§ zieht durch einen Ersatzeffekt (\d+) statt (\d+) Karten?", lambda m: (0, int(m[1]) - int(m[2]))),
    (r".*§ (?:zieht zu Beginn|zieht keine|darf) ", 0),
    (r".*§ (?:zieht|und zieht) .*(?:mischt|in die Bibliothek|unter die Bibliothek)", OFFEN),
    (r".*§ mischt (?:die )?Hand und (?:den )?Friedhof in die Bibliothek", OFFEN),
    (r".*Wheel of Fortune wird \d+-mal", OFFEN),
    # Ansehen, aufdecken, auswählen
    (r".*§ sieht sich die obersten \d+ Karten der Bibliothek an, nimmt (\d+) auf die Hand und legt (\d+) in den Friedhof", lambda m: int(m[1]) + int(m[2])),
    (r".*§ sieht sich die obersten \d+ Karten der Bibliothek an, nimmt (\d+) auf die Hand", lambda m: int(m[1])),
    (r".*§ sieht sich die obersten drei Karten an, nimmt eine auf die Hand", 1),
    (r".*§ nimmt eine Karte auf die Hand und legt eine unter die Bibliothek", 2),  # Expressive Iteration: die dritte geht ins Exil
    (r".*(?<!\w)erkundet: § nimmt .+ auf die Hand", 1),
    (r".* sieht \d+ Karten von § an und legt eine ins Exil", (1, 3)),  # Thief of Sanity: der Rest kommt in den Friedhof
    (r".* sieht \d+ Karten von .+ an und legt eine ins Exil", 0),
    (r".* sieht die obersten \d+ Karten von § an, legt eine verdeckt ins Exil", 1),
    (r".* sieht die obersten \d+ Karten von .+ an, legt eine verdeckt ins Exil", 0),
    (r".*§ tauscht \d+ Kreaturen gegen .+ und \d+ weitere", OFFEN),
    (r".*§ tauscht \d+ Kreaturen gegen (.+)\.$", lambda m: _liste(m[1])),
    (r"Kang Prime: .+ geht mit \d+ Zeitmarken ins Exil", (0, 60)),
    (r"Lady Loki, Agent of Chaos: .+ geht ins Exil, dazu (\d+) Karten? der Bibliothek", lambda m: (0, int(m[1]) + 1)),
    (r".*§ legt (?:.+ von der|eine Karte aus der) Bibliothek von .+ ins Exil", 0),
    (r".* legt (?:.+ von der|eine Karte aus der) Bibliothek von § (?:verdeckt )?ins Exil", 1),
    (r".*§ deckt \d+ Karten? auf und bringt (\d+) Länder", lambda m: int(m[1])),
    (r"Aspiring Champion: .+ kommt ins Spiel", (0, 1)),
    (r"(?:Director Nick Fury|Elvish Rejuvenator): .*(?:sieht sich die obersten|unter die Bibliothek)", (0, 1)),
    (r".*§ sieht sich die obersten \d+ Karten der Bibliothek an und lässt sie oben", 0),
    (r".*§ sieht sich die obersten \d+ Karten der Bibliothek an, legt eine verdeckt ins Exil", 1),
    (r".* deckt .+ auf \(oben auf die Bibliothek\)", 0),
    (r".*mit den obersten sechs Karten gemischt und wieder auf die Bibliothek gelegt", (-1, 0)),
    (r".* kommt als \d+\. Karte von oben in die Bibliothek", (-1, 0)),
    (r".*: .+ kommt unter die Bibliothek, § zieht eine Karte", 0),
    (r"(?:Cycling|Miracle) \(Regel", 0),
    (r"Kosten von |§ (?:wirkt|spielt) (?!.+ aus der Bibliothek)|.+ wird aufgelöst und (?:kommt aufs Spielfeld|geht in den Friedhof)|.+ kommt getappt ins Spiel|.+ greift .+ an: |.+ blockt |.+ zielt auf |.+ tappt ", 0),
    (r".*§ nimmt (\d+) der obersten (\d+) Karten auf die Hand, der Rest kommt (in den Friedhof|unter die Bibliothek)", lambda m: int(m[2] if m[3][0] == "i" else m[1])),
    (r".* sieht die obersten \d+ Karten von § an, legt eine verdeckt ins Exil", 1),
    (r"Chaos Wand: § deckt ", 0),
    (r"Chaos Wand: ", OFFEN),  # deckt die Bibliothek eines Gegners auf, ohne ihn zu nennen
    (r"Nissa, Leyline Tamer: § deckt \d+ Karten auf – .+ ins Spiel", 1),
    (r"Dack Fayden, Helping Hand: .+ erhält ", (0, 60)),  # deckt auf, bis genug Kreaturen da sind; der Rest wird eingemischt
    (r".*: .+ für § zum Assimilieren|.*(?:keine Kreaturenkarte zum Assimilieren|kein passendes Ziel)\.$", 0),
    (r".*Friedhof von .+ (?:ins Exil gelegt|geht ins Exil)", 0),
    (r".*Zauber von .+ hat in diesem Zug Cascade|.+ (?:aktiviert|rüstet|wählt für) |§?.*→ Friedhof\.$", 0),
    (r".*§ deckt \d+ Karten auf, bringt (\d+) Länder", lambda m: int(m[1])),
    (r".*§ deckt (\d+) Karten? auf; ins Spiel: ", lambda m: int(m[1])),
    (r".*§ deckt die obersten (\d+) Karten auf", lambda m: int(m[1])),
    (r".*§ deckt \d+ Karten? auf, (?:passend ist|zuletzt) ", 1),
    (r".*§ deckt .+ auf \(ins Spiel\)", 1),
    (r".*§ überwacht \d+: (\d+) in den Friedhof", lambda m: int(m[1])),
    (r".*§ hellsieht ", 0),
    (r".*: Clash – ", 0),
    (r".*§ zeigt .+ und wirkt die Karte ohne Manakosten", 1),
    (r".*§ zeigt .+ und nimmt die Karte auf die Hand", 1),
    (r".*§ zeigt .+ von der Bibliothek vor", 0),  # Ambassador K'Ehleyr: gezogen wird danach („Alle Spieler ziehen …“)
    (r".*§ zeigt (.+) vor, nimmt sie auf die Hand und mischt", lambda m: _liste(m[1])),
    (r"Commander Spock: § zeigt ", (0, 1)),
    (r".*§ zeigt ", (0, 1)),
    (r".*(?:Cascade|Discover \d+) – § legt \d+ Karten? ins Exil und wirkt nichts", 0),
    (r".*(?:Cascade|Discover \d+) – § legt \d+ Karten? ins Exil und (?:wirkt|nimmt) ", 1),
    # Friedhof und Exil
    (r".*\bjeder Spieler legt die obersten (\d+) Karten seiner Bibliothek ins Exil", lambda m: int(m[1])),
    (r".*§ legt (\d+) Karten? aus der Bibliothek (?:in den Friedhof|ins Exil)", lambda m: int(m[1])),
    (r".*§ legt mit Dredge (\d+) Karten aus der Bibliothek in den Friedhof und zieht (\d+)", lambda m: int(m[1]) + int(m[2])),
    (r".*§ mahlt (\d+) Karten?", lambda m: int(m[1])),
    (r".*§ schickt die obersten (\d+) Karten ins Exil", lambda m: int(m[1])),
    (r".*§ schickt (\d+) Karten? (?:aus|von) der Bibliothek ins Exil", lambda m: int(m[1])),
    (r".*oberste Karten? der Bibliothek von § ins Exil: (.+?)\.?$", lambda m: _liste(m[1])),
    (r"The Borg Queen: .+ assimiliert .+ von § ", 1),
    (r".* assimiliert .+ von § ", (0, 1)),
    (r".*§ assimiliert ", 0),
    (r".* zieht .+, § bekommt ", 0),
    (r".*§ (?:manifestiert|verhüllt) die oberste Karte", 1),
    # Suchen
    (r".*§ sucht (?:eine Karte|die Karte .+) aus der Bibliothek, nimmt sie auf die Hand und mischt", 1),
    (r".*§ sucht .+ (?:legt|legen) .*(?:oben|Karte von oben|in die Bibliothek)", 0),
    (r".*§ sucht (.+?)(?: aus der Bibliothek)? \((?:auf die Hand|ins Spiel|ins Exil|in den Friedhof)[^)]*\)", lambda m: _liste(m[1])),
    (r".*§ nimmt keine Karte aus der Bibliothek", 0),
    (r".*§ nimmt .+ aus der Bibliothek auf die Hand", 1),
    (r".*§ legt (.+) aus der Bibliothek (?:getappt )?aufs Spielfeld", lambda m: _liste(m[1])),
    (r".*§ bringt (?:nichts|kein[^ ]* [^ ]+) .*aus der Bibliothek ins Spiel", 0),
    (r".*§ bringt (\d+) .*aus der Bibliothek ins Spiel", lambda m: int(m[1])),
    (r".*§ bringt (.+?) (?:\(Manawert .+\) )?aus der Bibliothek ins Spiel", lambda m: _liste(m[1])),
    (r"§ (?:spielt|wirkt) .+ aus der Bibliothek[ .]", 1),
    # zurück in die Bibliothek
    (r".*§ legt (\d+) (?:Karten? von der Hand|Handkarten?) (?:unter|oben auf) die Bibliothek", lambda m: -int(m[1])),
    (r".*§ legt eine Handkarte oben auf die Bibliothek\.", -1),
    (r".*§ legt keine Karte oben auf", 0),
    (r"§ legt unter die Bibliothek \((\d+)\)", lambda m: (-int(m[1]), 0)),
    (r".*§ mischt die Bibliothek", 0),
    (r".*§ mischt den Friedhof in die Bibliothek", (-999, 0)),
    (r".*§ mischt .+ in die Bibliothek", (-1, 0)),
    (r".*§ legt .+ aus dem Friedhof oben auf die Bibliothek", -1),
    (r".*§ holt .+ aus dem Friedhof (?:unter|auf) die Bibliothek", -1),
    (r".* kommt an die siebte Stelle der Bibliothek von §\.", -1),
    (r".* von § wird aufgelöst und geht unter die Bibliothek", -1),
    (r".* → Bibliothek", (-1, 0)),  # geht an den Besitzer, im Protokoll steht, wer die Karte kontrollierte
    (r".* in die Bibliothek von § gemischt, aufgedeckt von §: .+ \(kommt ins Spiel\)", (0, 1)),
    (r".* aufgedeckt von §: .+ \(kommt ins Spiel\)", 1),
    (r".* aufgedeckt von §: .+ \(bleibt oben liegen\)", (-1, 0)),
    (r".* in die Bibliothek von § gemischt, § zieht zwei Karten", (1, 2)),  # Oblation (Version 535); Spielsteine kommen nicht hinein
    (r".* in die Bibliothek von §\b", (-1, 0)),
    # Ziehen
    (r".*\bkonspiriert: § zieht (\d+)", lambda m: int(m[1])),
    (r".*§ wirft die Hand ab(?: \([^)]*\))? und zieht " + Z + r" Karten?", lambda m: _z(m[1])),
    (r".*§ (?:\S.*? und )?zieht (?:dabei |dafür )?" + Z + r"\b(?! Karten? ins)", lambda m: _z(m[1])),
    (r".*: [Aa]lle Spieler ziehen eine Karte", (1, 2)),
]
WORTE = re.compile(r"Bibliothek|\bsucht\b|\bdeckt\b|aufgedeckt|Cascade|Discover|\bzieh(?:t|en)\b|assimil|\bmahlt\b|manifest|verhüllt|exiliert|[Rr]est (?:kommt|geht)|\bmischt\b", re.I)
_fertig = {}


def _name(n):
    return r"(?<!\w)" + re.escape(n) + r"(?!\w)(?! \d)"


def weg(zeile, name, alle=()):
    if name not in _fertig:
        _fertig[name] = [(re.compile(r.replace("§", _name(name))), w) for r, w in REGELN]
    for r, w in _fertig[name]:
        m = r.match(zeile)
        if m:
            w = w(m) if callable(w) else w
            return w if isinstance(w, tuple) else (w, w)
    if not WORTE.search(zeile):
        return 0, 0
    if not re.search(_name(name), zeile) and not re.search(r"\b[Jj]eder|\b[Aa]lle", zeile) and any(re.search(_name(n), zeile) for n in alle):
        return 0, 0  # betrifft nur einen anderen Spieler
    return OFFEN


def summe(zeilen, name, alle=()):
    a = b = 0
    for z in zeilen:
        x, y = weg(z, name, alle)
        a, b = a + x, b + y
    return a, b
