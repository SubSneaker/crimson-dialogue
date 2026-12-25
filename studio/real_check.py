"""Check the studio against the real game data: uses data/studio.db, starts the server on a free port
with a throw-away settings/bridge folder (nothing is written to the game folder), searches, converts
real voice lines with vgmstream and loads the page.     python real_check.py [number of lines]"""
import json
import os
import sys
import tempfile
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import settings as settings_mod  # noqa: E402
from studio import App, make_server  # noqa: E402


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    real = settings_mod.load(os.path.join(HERE, "data"))
    tmp = tempfile.mkdtemp(prefix="cdbstudio_")
    settings_mod.save(tmp, dict(real, bridgeDir=os.path.join(tmp, "bridge"), autoSaveToGame=True))
    app = App(tmp, db_path=os.path.join(HERE, "data", "studio.db"))
    srv = make_server(app, 0)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    fails = 0

    def get(path, raw=False):
        t = time.time()
        with urllib.request.urlopen(base + path, timeout=60) as r:
            body = r.read()
            return (body if raw else json.loads(body)), r.headers.get("Content-Type"), time.time() - t

    def check(ok, what):
        nonlocal fails
        print(("  ok   " if ok else "  FAIL ") + what)
        fails += 0 if ok else 1

    info = get("/api/info")[0]
    st = info["database"]["stats"]
    check(info["database"]["ok"], f"line list: {st['lines']} lines, {st['matched']} with text, built {st['builtAt']}")
    check(info["audio"]["ok"], "sound program (vgmstream) works " + info["audio"]["message"])
    for q in ["q=hello", "voice=unique_kliff", "voice=unique_oongka&kind=1000035", "voice=unique_damian", "q=what+happened&group=main", "lang=fr"]:
        d, _, t = get("/api/lines?" + q + "&limit=5")
        check(d["total"] > 0, f"search {q}: {d['total']} lines in {t * 1000:.0f} ms; first: {(d['items'] or [{}])[0].get('speaker')}: {(d['items'] or [{}])[0].get('text', '')[:50]!r}")
    picks = []
    for v in ("unique_kliff", "unique_oongka", "unique_damian", "nhm_adult_citizen_1"):
        picks += get(f"/api/lines?voice={v}&hasText=1&sort=longest&limit=400")[0]["items"][::97][:max(1, n // 4)]
    picks.append(get("/api/lines?lang=fr&voice=unique_kliff&limit=1")[0]["items"][0])
    for line in picks:
        for lang in (["en"] if "en" in line["langs"] else []) + (["fr"] if "fr" in line["langs"] else []):
            body, ctype, t = get(f"/api/audio/{line['id']}?lang={lang}", raw=True)
            ok = body[:4] == b"RIFF" and ctype == "audio/wav" and len(body) > 1000
            import struct
            ch, rate = struct.unpack_from("<HI", body, 22)
            secs = (len(body) - 44) / 2 / ch / rate
            check(ok and abs(secs * 1000 - line["durMs"]) < 300 if lang == "en" else ok,
                  f"audio {lang} {line['speaker']}: {line['text'][:40]!r} -> {len(body)} bytes, "
                  f"{secs:.2f}s (index says {line['durMs'] / 1000:.2f}s) in {t * 1000:.0f} ms")
    page, ctype, _ = get("/", raw=True)
    check(b"Crimson Dialogue Studio" in page and get("/app.js", raw=True)[0][:2] == b"/*", "page and script load")
    c = json.loads(urllib.request.urlopen(urllib.request.Request(
        base + "/api/conversations", method="POST", headers={"Content-Type": "application/json"},
        data=json.dumps({"name": "check", "steps": [{"speaker": picks[0]["bridge"], "lineKey": picks[0]["key"],
                                                     "voice": picks[0]["voice"], "durationMs": picks[0]["durMs"]}]}).encode())).read())
    check(c["publish"]["ok"] and os.path.isfile(os.path.join(tmp, "bridge", "conversations.json")),
          "dialogue saved and written to the (temporary) bridge folder")
    t = time.time()
    req = urllib.request.Request(base + "/api/catalog/build", method="POST", data=b"{}", headers={"Content-Type": "application/json"})
    built = json.loads(urllib.request.urlopen(req, timeout=60).read())
    check(built["counts"]["quests"] > 1000 and built["counts"]["regions"] > 1000,
          f"catalogue built from the real files in {time.time() - t:.1f} s: {built['counts']}")
    d = get("/api/catalog/search?type=quest&q=dawn")[0]
    check(d["items"] and d["items"][0]["key"] == 1000597, f"quest 'dawn' -> {d['items'][0]['label']} ({d['items'][0]['detail']})")
    d = get("/api/catalog/search?type=region&q=city+of+pailune")[0]
    check(d["items"] and d["items"][0]["key"] == 1102, f"place 'city of pailune' -> {d['items'][0]['path']}")
    g = get("/api/game")[0]
    check(not g["connected"], f"game status without a game: {g['reason']}")
    srv.shutdown()
    app.db.close()
    print("ALL GOOD" if not fails else f"{fails} FAILED", "- temporary folder:", tmp)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
