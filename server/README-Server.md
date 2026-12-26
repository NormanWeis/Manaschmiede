# Manaschmiede im Internet betreiben (Docker)

Auf einem Server ist die Manaschmiede von überall erreichbar: im Browser, als installierte App auf Android und
Windows und über die Android-App. Dazu kommen Anmeldung, eigene Decks je Benutzer und Forge-Duelle auf dem Server.

## Was du brauchst
- Einen Linux-Server mit mindestens 2 CPU-Kernen und 4 GB RAM, z. B. einen kleinen Cloud-Server bei einem
  deutschen Anbieter. Forge-Duelle brauchen Rechenleistung und Speicher.
- Docker mit Compose (Installation: `curl -fsSL https://get.docker.com | sh`).
- Für die Variante mit HTTPS eine (Sub-)Domain, z. B. `commander.deine-domain.de`, deren DNS-Eintrag (A-Record)
  auf die IP-Adresse des Servers zeigt. Die Ports 80 und 443 müssen offen sein.
- Für die Tunnel-Variante (z. B. zu Hause, ohne offene Ports) ein kostenloses Cloudflare-Konto mit Domain.

## Das Image
Das fertige Image liegt in der GitHub Container Registry:

| Tag | Inhalt |
|---|---|
| `ghcr.io/normanweis/manaschmiede:430` | Version 77 (fest) |
| `ghcr.io/normanweis/manaschmiede:latest` | immer die neueste gebaute Version |

Es enthält Ubuntu 24.04, Python 3.12, Java 17, Xvfb und Forge 2.0.16 und läuft auf x86_64-/amd64-Servern.
Das Image ist öffentlich, `docker pull`, `docker run` und `docker compose pull` funktionieren ohne Anmeldung.

Nur wenn das Paket wieder auf privat steht oder du ein eigenes privates Image verwendest: Lege auf GitHub unter
Settings → Developer settings → Personal access tokens → Tokens (classic) einen Token mit dem Recht
`read:packages` an und melde dich auf dem Server einmal an:
```
docker login ghcr.io -u NormanWeis        # als Passwort den Token eingeben
```

## Variante 1: docker run (ein Container, ohne HTTPS)
Diese Variante eignet sich zum Ausprobieren oder wenn schon ein eigener Reverse-Proxy (nginx, Traefik, Caddy) davor läuft:
```
docker run -d --name manaschmiede --restart unless-stopped \
  -p 8000:8000 \
  -v manaschmiede_data:/data \
  -e CDB_ADMIN_USER=admin \
  -e CDB_ADMIN_PASSWORD='ein-langes-eigenes-passwort' \
  -e CDB_MAX_DUELS=1 -e CDB_MAX_GAMES=20 \
  --memory 4g \
  ghcr.io/normanweis/manaschmiede:430
```
- Aufruf über `http://SERVER-IP:8000`, Anmeldung mit dem Admin-Zugang.
- Alle Daten (Kartendaten, Decks, Benutzer) liegen im Volume `manaschmiede_data` und bleiben bei Updates erhalten.
- Beim ersten Start lädt der Server Kartendaten, Precons und Regeln (1–3 Minuten). Erst danach ist die Seite
  erreichbar. Den Fortschritt zeigt `docker logs -f manaschmiede`.
- Ohne HTTPS funktionieren die Live-Kamera im Browser und die Installation als Web-App nicht. Für den Dauerbetrieb
  im Internet nimmst du daher Variante 2 oder einen eigenen Reverse-Proxy mit HTTPS. Der Proxy muss den Header
  `X-Forwarded-Proto: https` setzen, dann werden die Anmelde-Cookies als „Secure“ markiert.

| Aufgabe | Befehl |
|---|---|
| Logs | `docker logs -f manaschmiede` |
| Neue Version | `docker pull ghcr.io/normanweis/manaschmiede:430`, Container löschen (`docker rm -f manaschmiede`) und mit neuem Tag erneut starten |
| Sicherung | `docker cp manaschmiede:/data/cards.db ./sicherung-$(date +%F).db` |
| Benutzer anlegen | `docker exec -it manaschmiede python3 /opt/cdb/commander_db.py adduser NAME` |

## Variante 2: docker compose (Dauerbetrieb mit HTTPS oder Tunnel)
1. Den Ordner `server` auf den Server kopieren (z. B. mit WinSCP oder per `git clone` des Repositorys) und dort eine Konsole öffnen.
2. Einstellungen anlegen: `cp .env.example .env`, dann `.env` bearbeiten (`nano .env`) und Domain, E-Mail,
   Admin-Benutzer und ein langes Passwort eintragen. `CDB_IMAGE` legt fest, welches Image verwendet wird.
3. Starten:
   ```
   docker compose pull
   docker compose up -d
   ```
   `docker compose logs -f app` zeigt den Fortschritt. Beim ersten Start werden Kartendaten, Precons und Regeln geladen.
4. `https://deine-domain.de` öffnen und mit dem Admin-Zugang anmelden. Das HTTPS-Zertifikat holt und erneuert Caddy selbst.

Wer selbst bauen will statt das fertige Image zu nehmen, startet mit `docker compose up -d --build`. Optional legst
du vorher deinen Forge-Installer (`forge-installer-2.0.16.jar`) oder deine Forge-Installation in den Ordner `forge`.
Sonst lädt der Bau Forge von GitHub (Version über `--build-arg FORGE_VERSION=…`, Standard: neueste).

## Variante 3: hinter einem vorhandenen Reverse Proxy (z. B. Nginx Proxy Manager)

Alles steckt im Image: Python, Java, Forge und das Programm. Es braucht kein Caddy und keinen Tunnel. Die Kartendaten lädt der Container beim ersten Start selbst (dauert einige Minuten).

```bash
git clone https://github.com/NormanWeis/Manaschmiede.git && cd Manaschmiede/server
cp .env.example .env    # CDB_ADMIN_USER/CDB_ADMIN_PASSWORD setzen; COMPOSE_PROFILES leer lassen oder =autoupdate
docker compose -f docker-compose.npm.yml up -d
```

- **Port:** Der Container lauscht intern auf 8000. Nach außen ist er nur auf `127.0.0.1:8085` erreichbar. Einen anderen Host-Port stellt `CDB_HOST_PORT=…` in der `.env` ein. Liegt NPM in einem eigenen Container, muss er den Host erreichen: dann `CDB_BIND=0.0.0.0` setzen (Port in der Firewall nicht nach außen freigeben) oder NPM und Manaschmiede in dasselbe Docker-Netz legen (Hinweise in der Datei).
- **Nginx Proxy Manager → Proxy Host:** Domain eintragen, Scheme `http`, Forward Hostname/IP = IP des Docker-Hosts (bzw. `manaschmiede` im gemeinsamen Netz), Forward Port = `8085` (bzw. `8000` im gemeinsamen Netz), „Block Common Exploits“ an. Unter SSL ein Let's-Encrypt-Zertifikat anfordern und „Force SSL“ einschalten.
- **Advanced (Custom Nginx Configuration)** für Uploads (Sammlungen, Fotos) und den Online-Tisch:
  ```
  client_max_body_size 20m;
  proxy_read_timeout 120s;
  ```
- **Neue Versionen:** `docker compose -f docker-compose.npm.yml pull && docker compose -f docker-compose.npm.yml up -d`. Automatisch geht es mit `COMPOSE_PROFILES=autoupdate` in der `.env` (prüft alle 15 Minuten). Läuft auf dem Server schon ein Watchtower, reicht das Label am Container.

## Image aus einer Datei laden (ohne Internetzugriff auf ghcr.io)
Mit den Dateien `manaschmiede-NN-docker-image.tar.gz.teil0/1`:
```
cat manaschmiede-*-docker-image.tar.gz.teil* > manaschmiede-image.tar.gz
docker load -i manaschmiede-image.tar.gz      # ergibt das Image manaschmiede:NN
```
Danach bei `docker run` den Namen `manaschmiede:NN` verwenden bzw. in `.env` `CDB_IMAGE=manaschmiede:NN` setzen.

## Benutzer
- Neue Benutzer legt der Admin in der Oberfläche über „Benutzer verwalten“ in der oberen Leiste an.
- Alternativ in der Konsole: `docker compose exec app python3 /opt/cdb/commander_db.py adduser NAME`
  (mit `--admin` für Administratoren).
- Jeder Benutzer hat eigene gespeicherte Decks. Passwörter werden nur als sicherer Hash gespeichert.

## Bisherige Daten übernehmen (optional)
Deine lokale `cards.db` (mit gespeicherten Decks) auf den Server kopieren und dann:
```
docker compose cp cards.db app:/data/cards.db
docker compose restart app
```
Lokal gespeicherte Decks gehören danach dem ersten Administrator.

## Variante Tunnel (ohne offene Ports, z. B. Server zu Hause)
1. In Cloudflare unter Zero Trust → Networks → Tunnels einen Tunnel anlegen, als Dienst `http://app:8000`
   und deine Subdomain eintragen und den Tunnel-Token kopieren.
2. In `.env` `COMPOSE_PROFILES=tunnel` und `TUNNEL_TOKEN=…` setzen.
3. `docker compose pull && docker compose up -d` ausführen. HTTPS übernimmt dann Cloudflare.

## Betrieb
| Aufgabe | Befehl |
|---|---|
| Status / Logs | `docker compose ps` · `docker compose logs -f app` |
| Neu starten | `docker compose restart app` |
| Sicherung der Daten | `docker compose cp app:/data/cards.db ./sicherung-$(date +%F).db` |
| Neue Version | in `.env` `CDB_IMAGE` auf das neue Tag setzen, dann `docker compose pull && docker compose up -d` |
| Selbst gebaute Version | neue `commander_db.py` in den Ordner kopieren, dann `docker compose up -d --build` |
| Neue Forge-Version | `docker compose build --no-cache app && docker compose up -d` |
| Stoppen | `docker compose down` (Daten bleiben im Volume erhalten) |

Regeln, Precons und Kartendaten aktualisieren sich bei jedem Start und zusätzlich jede Nacht um 4:07 Uhr
(einstellbar mit `CDB_UPDATE_HOUR`). Die Kartendaten mit den Preisen lädt der Server dabei täglich neu, sobald
Scryfall neuere hat. So bleiben Preisalarm, Wunschliste und Wertverlauf aktuell (rund 150 MB Download pro Tag).
Die Euro-Preise kommen aus der öffentlichen Cardmarket-Preisliste (`price_guide_1.json` und
`products_singles_1.json`, rund 40 MB), die ebenfalls jede Nacht neu geladen wird. Ist sie nicht erreichbar,
nimmt der Server die beiden Dateien aus dem Datenordner (Volume), sonst bleibt die letzte Preisliste gültig.
In der Oberfläche steht überall „Preise: Cardmarket“ mit dem Datum der Preisliste, wie Cardmarket es verlangt.
Admins sehen oben den Stand und die nächste automatische Prüfung und können „Jetzt aktualisieren“ klicken.

### Neue Versionen automatisch einspielen

Ohne weitere Einstellung holt der Server neue Programmversionen nicht von selbst. Automatisch geht es so:

1. In `.env` `CDB_IMAGE=ghcr.io/normanweis/manaschmiede:latest` eintragen (oder die Zeile entfernen und
   `latest` als Standard nutzen).
2. `COMPOSE_PROFILES` um `autoupdate` ergänzen, z. B. `COMPOSE_PROFILES=https,autoupdate`.
3. Einmal `docker compose pull && docker compose up -d` ausführen.

Danach prüft der Dienst `autoupdate` alle 15 Minuten, ob auf GitHub ein neueres Image liegt, lädt es und startet
nur den Manaschmiede-Container damit neu (die Daten im Volume bleiben). Eine neue Version ist so spätestens
etwa 15 Minuten nach dem Bau online; während des Neustarts ist die Seite einige Sekunden nicht erreichbar.
Der Dienst braucht Zugriff auf Docker (`/var/run/docker.sock`) und rührt dank Kennzeichnung nur die Manaschmiede an.
Ohne `autoupdate`: nach einer neuen Version `docker compose pull && docker compose up -d` ausführen.

## Einstellungen (.env)
| Variable | Bedeutung | Standard |
|---|---|---|
| `CDB_IMAGE` | verwendetes Docker-Image | `ghcr.io/normanweis/manaschmiede:430` |
| `CDB_DOMAIN`, `ACME_EMAIL` | Domain und E-Mail für HTTPS | |
| `CDB_ADMIN_USER`, `CDB_ADMIN_PASSWORD` | Admin wird bei jedem Start angelegt bzw. gesetzt | |
| `CDB_MAX_DUELS` | gleichzeitige Forge-Duelle (weitere warten in einer Schlange) | 1 |
| `CDB_MAX_GAMES` | höchstens so viele Partien je Duell | 20 |
| `CDB_MAX_LAB_GAMES` | höchstens so viele Partien je Messung im Messlabor | 200 |
| `CDB_FORGE_XMX` | Java-Speicher je Duell | 2048m |
| `CDB_MEM_LIMIT` | Speichergrenze des Containers | 4g |
| `CDB_SESSION_DAYS` | Anmeldung bleibt so viele Tage gültig | 30 |
| `CDB_LANG` | Sprache für Besucher ohne eigene Wahl: `auto` (nach Browsersprache), `de` oder `en`; jeder kann oben mit 🌐 umschalten | auto |
| `CDB_NAMES_URL` | Quelle der deutschen Kartennamen für Scanner und Import (MTGJSON AtomicCards, einmal im Monat) | mtgjson.com |
| `CDB_UPDATE_HOUR` | Stunde der täglichen Prüfung auf neue Daten (0–23, `off` = aus) | 4 |
| `CDB_CARDS_MAX_AGE_DAYS` | Kartendaten neu laden ab diesem Alter in Tagen, wenn Scryfall neuere hat | 1 (Server), 7 (Windows) |
| `CDB_CM_PRICE_URL`, `CDB_CM_PRODUCTS_URL` | Adressen der Cardmarket-Preisliste und Produktliste | Cardmarket-Downloads |
| `TZ` | Zeitzone für Uhrzeit und Zeitstempel | Europe/Berlin |

Fehlt ein Admin in `.env`, legt der Server beim ersten Start einen Benutzer „admin“ mit zufälligem
Passwort an und schreibt es ins Log (`docker compose logs app`).

## Sicherheit
- Fast alle Seiten erfordern eine Anmeldung, Fehlversuche führen zu einer zunehmenden Sperre. Ohne Anmeldung
  erreichbar sind nur Anmeldeseite, Impressum, Datenschutz, geteilte Deck-Links und die Spielabend-Seite für
  Mitspieler (nur mit dem Code des Abends).
- Verbindungen laufen verschlüsselt (HTTPS), Sitzungs-Cookies sind gegen Auslesen geschützt.
- Beim Import ruft der Server nur bekannte Deckseiten ab (Archidekt, Moxfield, MTGGoldfish, TappedOut,
  Deckstats), keine beliebigen Adressen. Funktionen, die Dateien auf dem Server schreiben würden, sind gesperrt.
- Das Programm läuft im Container als eingeschränkter Benutzer, nicht als root.
- Verwende ein starkes Admin-Passwort und ziehe regelmäßig Sicherungen.
- Seit Version 405 legt das Programm täglich und vor jedem Versionswechsel einen Speicherpunkt mit allen Nutzerdaten in
  `/data/sicherungen` an. Administratoren finden sie über „💾 Speicherpunkte“ neben „Jetzt aktualisieren“: anlegen, als
  Datei herunterladen, wiederherstellen (der jetzige Stand wird vorher gesichert). Die Punkte liegen im selben Volume wie
  die Datenbank. Lade ab und zu einen herunter, damit auch ein defekter Datenträger nichts kostet.

## Rechtliches (vor einer öffentlichen Freigabe beachten)
Für dich, Freunde oder deine Spielgruppe hinter einer Anmeldung ist der Betrieb unkritisch. Ist der Server aus dem
Internet erreichbar, trägt der Admin unter „Impressum & Datenschutz“ in der oberen Leiste Name, Anschrift und
E-Mail ein; die Seiten `/impressum` und `/datenschutz` sind dann vollständig. Soll der Dienst öffentlich für alle
angeboten werden, prüfe vorher außerdem:
- Wizards of the Coast: Magic ist eine Marke von Wizards; für Fan-Projekte gilt deren Fan Content Policy.
  Der Text der Comprehensive Rules gehört Wizards. Öffentlich ist es besser, ihn zu verlinken statt selbst bereitzustellen.
- Scryfall: Kartendaten und -bilder nach den Scryfall-Nutzungsbedingungen (Quellenangabe, keine Bezahlschranke).
- Forge steht unter der GPL-3.0. Bei Weitergabe des Images gehört der Quellcode-Hinweis dazu.
- Datenschutz (DSGVO): Die eingebaute Datenschutzerklärung ist eine Vorlage. Lass sie und den Umgang mit Konten
  und Logs vor einer öffentlichen Freigabe von jemandem mit Fachkenntnis prüfen.
