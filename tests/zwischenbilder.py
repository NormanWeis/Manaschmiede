"""Startet das Programm für Tests und schreibt nach jedem Schritt eines Computer-Gegners die Ansicht des Testers in eine Datei
(CDB_TEST_BILDER, Kennung CDB_TEST_KENNUNG). So prüft die Regelprüfung im Mehrspieler auch Kämpfe zwischen zwei Computern,
bei denen kein Mensch gefragt wird. Aufruf wie das Programm selbst: python zwischenbilder.py commander_db.py serve …"""
import sys

PROG = sys.argv[1]
sys.argv = sys.argv[1:]
__file__ = PROG
ZUSATZ = '''
def _zb_einbau():
    """ot_act und ot_bot_run melden ihren Stand an die Bilderdatei."""
    ziel, ich = os.environ["CDB_TEST_BILDER"], os.environ["CDB_TEST_KENNUNG"]
    act0, run0 = ot_act, ot_bot_run
    letzt = {}

    def bild(g):
        if g["status"] != "play" or letzt.get(g["code"]) == g["ver"]:
            return
        letzt[g["code"]] = g["ver"]
        v = ot_view(g, ich)
        v["wartet"] = [dict(p) for p in g.get("prompts") or [] if p["state"] in ("open", "blocked")]
        with open(ziel, "a", encoding="utf-8") as f:
            f.write(json.dumps(v, ensure_ascii=False) + chr(10))

    def act(code, client, op, a, uid, con):
        g = OT.get(code)
        r = act0(code, client, op, a, uid, con)
        if g and g.get("_botrun") and client != ich:
            bild(g)
        return r

    def run(g, code):
        if not g.get("_botrun"):
            bild(g)
        return run0(g, code)
    globals().update(ot_act=act, ot_bot_run=run)


_zb_einbau()
'''
q = open(PROG, encoding="utf-8").read()
i = q.rindex('if __name__ == "__main__":')
exec(compile(q[:i] + ZUSATZ + q[i:], PROG, "exec"))
