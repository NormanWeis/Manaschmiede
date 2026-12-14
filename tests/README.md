# Tests

Server-Tests ohne Browser. Sie starten das Programm (`server/commander_db.py`) als eigenen Testserver auf einem
freien Port, mit einer kleinen erfundenen Kartendatenbank (`make_test_db.py`: Standardländer, Doppelländer,
Manasteine, Kreaturen mit Stärke/Widerstand, Entfernung, Massenentfernung, zwei Precons zu je 100 Karten).
Es wird nichts aus dem Internet geladen und nichts an Dev oder dem Live-Server verändert.

```
python tests/alle.py              # alle Tests, Rückgabewert 0 = alles ok
python tests/test_tisch.py        # Online-Tisch: Stapel, Phasen, Computer-Gegner, Massenentfernung
python tests/test_sieg.py         # Sieg-Animation: entscheidende Kreatur, Commander bei Aufgabe, ohne Wertung
python tests/test_deckbau.py      # Ersatzsuche mit Filtern, „Deck auffüllen“ aus der Wunschliste
```

Optionen über Umgebungsvariablen:

| Variable | Wirkung |
|---|---|
| `CDB_TEST_DB=/pfad/cards.db` | statt der erfundenen Datenbank eine Kopie der echten benutzen |
| `CDB_TEST_URL=http://127.0.0.1:8505` | einen schon laufenden Server ohne Anmeldung testen statt einen zu starten |
| `CDB_TEST_PRECON=Name` | Precon für die Tisch-Tests (Standard „Test Dragons“) |

Neue Funktionen bekommen neue Prüfungen in der passenden Datei oder eine neue `test_*.py`, die `ot_lib.Check`
benutzt und mit `sys.exit(1 if ck.done() else 0)` endet. `alle.py` findet sie selbst.

Noch nicht wieder aufgebaut: die Oberflächentests mit Playwright (Handygröße, Englisch ohne deutsche Reste,
Kostenhilfe im Browser). Bis dahin Oberfläche auf Dev im Browser prüfen.
