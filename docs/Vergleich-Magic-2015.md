# Gegenüberstellung: Manaschmiede (Version 90) und Magic 2015 (Steam)

15.12.2026 · beide Programme auf Normans PC geöffnet und bedient

**Grundlage**

- **Magic 2015 – Duels of the Planeswalkers:** über Steam gestartet. Angesehen habe ich Hauptmenü, Kartensammlung, Deckbau, Kampagne Innistrad und die ersten vier Züge einer Partie gegen „Lebende Tote“.
- **Manaschmiede:** Version 90 lokal mit den echten Kartendaten. Angesehen habe ich einen Online-Tisch mit Computer-Gegner: Warteraum, Starthand, erster Zug und Kartenfenster.
- **Formate:** Magic 2015 kennt nur Duelle mit 60-Karten-Decks und 20 Leben, kein Commander. Verglichen wird deshalb, wie beide Programme gebaut sind und wie sie aussehen, nicht welches Format sie unterstützen.

## Technik

| Thema | Magic 2015 | Manaschmiede |
|---|---|---|
| Art des Programms | Windows-Spiel als `DotP_D15.exe` (32 Bit), gebaut am 13.11.2014, über Steam | Python-Server in einer Datei (1,3 MB, rund 14 300 Zeilen) mit Weboberfläche; läuft im Browser auf PC, Tablet und Handy |
| Größe der Installation | 1,2 GB: Grafik und Daten in `.ZED`-Archiven, 377 MB Ton, 237 MB Filme (Bink) | einige MB Programm; die Kartendatenbank (rund 75 MB) wird von Scryfall geladen, Kartenbilder kommen direkt von Scryfall |
| Einstellungen | `config.cfg`: 1280×800, Vollbild, 60 Hz, Kantenglättung, VSync, Schatten, Qualitätsstufe | Ansicht (PC/Handy), Optik („Magic“ oder neutral), Schriftgröße, Kontrast, Kartenbilder an/aus, Vorlesen; Deutsch/Englisch umschaltbar |
| Kartenbestand | fest im Spiel: Grundset 2015 plus Erweiterungen (im Deckbau 343 Karten auswählbar, Sammlung zu 94 % freigeschaltet) | alle 35 420 Commander-Karten von Scryfall, täglich aktualisierbar, mit Preisen, Bannliste und Game Changern (Stand 14.12.2026) |
| Regeln | alle Regeln für die eigenen Karten, jede Karte programmiert | Forge-Duelle spielen nach allen Regeln. Der Online-Tisch prüft keine Regeln; Ausnahmen sind ausdrücklich gebaut (Stapel, Phasen, Kostenhilfe, Massenentfernung, Morph/Disguise/Cloak) |
| Computer-Gegner | eingebaute KI je Kampagnen-Gegner, spielt sauber und schnell | Forge-KI (regelgetreu, bis zu viert) und ein eigener Tisch-Computer, der Länder, bleibende Karten, Commander, Angriff, Blocken und einfache Kartentexte beherrscht |
| Mehrspieler | Menüpunkt „Mehrspieler“ über Steam-Server; ob die Server noch laufen, habe ich nicht geprüft | Online-Tisch mit 2 bis 6 Plätzen, Beitritt per Code, QR-Code oder Einladungslink; jeder an seinem eigenen Gerät; dazu Lebenszähler für Partien mit echten Karten |
| Betrieb | nur Windows, lokal installiert, Updates nur über Steam (seit 2014 keine) | eigener Server (Docker, Dev und Live mit Watchtower), als App installierbar (PWA), Windows-Startdateien, Android-App |
| Bedienung | Maus und Tastatur, eigentlich für Controller gebaut: Ein Klick markiert nur, ausgelöst wird mit Enter. Die Menüs lassen sich nur mit den Pfeiltasten durchblättern | Maus, Finger oder Tastatur; jede Schaltfläche löst mit einem Klick aus |
| Stabilität im Test | Escape im Menü schickte das Vollbild in den Hintergrund; das Spiel ließ sich nur über Steam wieder nach vorn holen | im Test keine Ausfälle; alle Server-Tests der Version 90 grün |
| Ton | Musik, Effekte und Filme (FMOD, Bink) | ein kurzer Signalton am Lebenszähler, sonst kein Ton |
| Daten des Spielers | Profil unter „Dokumente\Wizards of the Coast“, an das Steam-Konto gebunden | Decks, Sammlung, Spielabende und Statistiken in der eigenen Datenbank; Export und Import der Decklisten |

## Optik

| Thema | Magic 2015 | Manaschmiede |
|---|---|---|
| Gesamteindruck | aufwendige Spielgrafik: Hauptmenü als Karussell großer Rauten-Bilder vor einem Nebelwald; eigene Kampagnen-Szenen mit Hintergrundbildern | Weboberfläche: dunkles Pergament mit Gold („Magic“-Optik) oder neutral; klare Reiter, Karten als Bilder von Scryfall |
| Spielfeld | 3D-Tisch in Graustufen; Bibliotheken als Kartenstapel, Lebenspunkte in roten Rauten an den Spieler-Porträts, Zähler für Hand, Bibliothek und Gift | Seite mit Phasenleiste oben, Gegner-Kopf mit Leben, Hand, Bibliothek, Friedhof und Exil als Zahlen, darunter das eigene Spielfeld und die Hand |
| Handkarten | Fächer am unteren Rand. Spielbare Karten leuchten lila, die gewählte wird groß angehoben | Leiste mit Kartenbildern (oder „Nur Namen“); seit Version 71 leuchten bezahlbare Karten grün. Antippen öffnet ein Kartenfenster mit allen Möglichkeiten |
| Ausspielen | Karte wählen und Enter drücken. Das Mana wird selbst bezahlt, getappte Länder rücken sichtbar übereinander | Kartenfenster: „Land spielen“, „Wirken“ mit Kostenhilfe; Länder lassen sich selbst tappen. Die Bezahlung steht im Protokoll |
| Stapel | gegnerischer Zauber erscheint groß links mit „Weiter“, um zu antworten | Rückfrage „Will jemand reagieren?“ mit Weiter/Reagieren; Stapel als Liste |
| Phasen | kleine Anzeige „Hauptphase“ am Porträt, Schaltfläche „Weiter“, Timer mit „Timer anhalten“ | ausgeschriebene Phasenleiste (Versorgung, Ziehen, Hauptphase 1, Kampf, Hauptphase 2, Ende) mit „Weiter: Kampf ▸“ |
| Animationen | Karten fliegen, drehen und leuchten; Übergänge und Zwischenfilme | wenige: Hinweise und Leuchten sind animiert, Karten wechseln aber ohne Bewegung ihren Platz |
| Deckbau | Karussell aus großen Kartenbildern (oben Bestand, unten Deck); Filter nach Typ, Kosten und Farbe; Manakurve und Zahl der Kreaturen, Zauber und Länder; „Deck automatisch fertigstellen“ | Tabellen und Listen mit Gruppen (Rampe, Entfernung, Synergie …), Manakurve, Manabasis nach Karsten, Bracket-Einstufung, Preise, Kaufassistent, Combos, Deck-Assistent |
| Kartensammlung | Raster aus Kartenbildern mit Anzahl, Filter nach Farbe, Fortschritt in Prozent | Sammlung je Druck mit Preisen, Scanner und Import |
| Texte | deutsch, Karten auf Deutsch | deutsch oder englisch, Karten meist im englischen Original (deutsche Namen in der Suche) |

## Was die Manaschmiede übernehmen könnte

Aus dem Vergleich ergeben sich drei Punkte, die zum Online-Tisch passen und im Rahmen bleiben:

1. **Den Zauber auf dem Stapel groß zeigen.** Wer gefragt wird, ob er reagieren will, sieht die Karte des Gegners groß neben „Weiter“ und „Reagieren“, wie in Magic 2015.
2. **Getappte Länder zusammenschieben.** Bezahlte Länder rücken auf dem Spielfeld zu einem Stapel zusammen; so sieht man auf einen Blick, wie viel Mana noch frei ist.
3. **Kurze Bewegungen.** Eine gespielte Karte gleitet aus der Hand auf das Spielfeld, eine angreifende Kreatur kippt sichtbar. Das geht mit CSS-Übergängen, ohne Backslashes und ohne neue Dateien.

Die Sieg-Animation aus den „Ideen für später“ gehört in dieselbe Reihe.

Nicht übernehmen, weil es nicht passt: 3D-Grafik, Musik, Kampagnen mit Zwischenfilmen und den Shop. Diese Dinge machen Magic 2015 groß (1,2 GB) und an Windows gebunden. Die Stärke der Manaschmiede ist, dass sie im Browser auf jedem Gerät läuft und jede Commander-Karte kennt.

## Fazit

Magic 2015 sieht deutlich hochwertiger aus und spielt sich flüssiger: echte Spielgrafik, Ton und Animationen, und jede Regel ist für einen kleinen, festen Kartenbestand programmiert. Es ist aber seit 2014 eingefroren, kennt kein Commander, und die Bedienung mit der Maus wirkt wie von einem Controller übertragen.

Die Manaschmiede ist technisch breiter und aktueller:

- alle 35 420 Karten
- Regeln und Brackets vom 14.12.2026
- Tisch für 2 bis 6 Spieler an eigenen Geräten
- Forge für regelgetreue Partien
- Deckbau mit Preisen und Analyse

Ihr Rückstand liegt in der Optik am Spieltisch: wenig Bewegung, kein Ton, und der Stapel ist weniger anschaulich.
