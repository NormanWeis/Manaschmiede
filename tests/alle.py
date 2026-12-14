"""Startet alle tests/test_*.py nacheinander und meldet das Ergebnis. Rückgabewert 0 = alles ok."""
import glob, os, subprocess, sys

here = os.path.dirname(os.path.abspath(__file__))
bad = []
for t in sorted(glob.glob(os.path.join(here, "test_*.py"))):
    name = os.path.basename(t)
    r = subprocess.run([sys.executable, t], capture_output=True, text=True, timeout=900)
    last = (r.stdout.strip().splitlines() or ["(keine Ausgabe)"])[-1]
    print(f"{'OK  ' if r.returncode == 0 else 'FEHL'} {name}: {last}")
    if r.returncode:
        bad.append(name)
        print("\n".join(l for l in (r.stdout + r.stderr).splitlines() if l.startswith(("FAIL", "Traceback", "  File")) or "Error" in l)[-3000:])
print("alle Tests ok" if not bad else f"{len(bad)} Testdatei(en) mit Fehlern: {', '.join(bad)}")
sys.exit(1 if bad else 0)
