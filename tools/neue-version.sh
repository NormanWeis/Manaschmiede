#!/usr/bin/env bash
# Neue Version vorbereiten, einchecken und das Docker-Image für Dev bauen.
# Aufruf: bash tools/neue-version.sh NN "Version NN: Kurzbeschreibung" [--kein-build]
# Voraussetzung: server/commander_db.py enthält schon APP_VERSION = "NN" und die Zeile im Versionsverlauf.
set -euo pipefail
cd "$(dirname "$0")/.."
N="${1:?Versionsnummer fehlt}"; MSG="${2:?Commit-Nachricht fehlt}"; BUILD=1
[ "${3:-}" = "--kein-build" ] && BUILD=0

grep -q "^APP_VERSION = \"$N\"" server/commander_db.py || { echo "server/commander_db.py hat nicht APP_VERSION = \"$N\""; exit 1; }
OLDF=$(ls windows/commander_db_v*.py | head -1); O=$(basename "$OLDF" .py); O=${O#commander_db_v}
[ "$O" = "$N" ] && { echo "Version $N liegt schon in windows/"; exit 1; }
python3 -c "import ast,sys; ast.parse(open('server/commander_db.py',encoding='utf-8').read())"

git mv "$OLDF" "archiv/alte-versionen/commander_db_v$O.py"
cp server/commander_db.py "windows/commander_db_v$N.py"

# Versionsnummer in Startdateien, READMEs, Android, Docker und Workflows
sed -i "s/commander_db_v$O\.py/commander_db_v$N.py/g" windows/*.bat windows/README-Windows.md README.md
sed -i "s/manaschmiede:$O\b/manaschmiede:$N/g" README.md server/README-Server.md server/.env.example server/docker-compose.yml
sed -i "s/Version $O\$/Version $N/" README.md
sed -i "s/default: \"$O\"/default: \"$N\"/; s/(z\. B\. $O)/(z. B. $N)/; s/wie v$O)/wie v$N)/" .github/workflows/docker.yml .github/workflows/release.yml
sed -i "s/versionCode $O\b/versionCode $N/; s/versionName \"$O\"/versionName \"$N\"/" android/app/build.gradle
MA=$(git ls-files 'android/app/src/*MainActivity.java')
sed -i "s/CommanderDB-Android\/$O\"/CommanderDB-Android\/$N\"/; s/return \"$O\";/return \"$N\";/" $MA
sed -i "s/bis \`commander_db_v$((O-1))\.py\`/bis \`commander_db_v$O.py\`/" archiv/README.md

git add -A server windows archiv README.md .github android i18n docs tests tools CLAUDE.md
git commit -q -m "$MSG" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git push -q origin HEAD
echo "eingecheckt: $(git log --oneline -1)"

if [ $BUILD = 1 ]; then
  REPO=$(git remote get-url origin | sed -E 's#.*github.com[:/]##; s#\.git$##')
  gh api -X POST "repos/$REPO/actions/workflows/docker.yml/dispatches" -f ref=main \
     -f "inputs[version]=$N" -f "inputs[latest]=nein"
  sleep 15
  for i in $(seq 1 60); do
    R=$(gh api "repos/$REPO/actions/workflows/docker.yml/runs?per_page=1" -q '.workflow_runs[0] | "\(.status) \(.conclusion)"')
    case "$R" in completed*) echo "Build: $R"; break;; esac
    sleep 20
  done
fi
