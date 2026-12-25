"""A large made-up set of packs for the speed tests (web tool 0.4.0): about five times the author's own data of 2026-12-11
(146 dialogues, about 350 custom lines, 12 packs, 9 rotations). Written straight into the pack files of a data folder
(the way a script or an imported pack would), every dialogue and rotation checked by the same rules the studio uses, so
the studio reads it as it reads real packs. Only the standard library and convs.py: tools outside the tests can build it
too (to time another copy of the studio on it)."""
import json
import os
import random

import convs

LANGS = ["eng", "kor", "jpn", "rus", "tur", "spa-es", "spa-mx", "fre", "ger", "ita", "pol", "por-br", "zho-tw", "zho-cn",
         "ara"]
SPEAKERS = ["Kliff", "Oongka", "Damian"]
WORDS = ("rain road river night fire wolf cold storm hill camp blade horse bread ale tower gate fog old friend "
         "enemy shadow quiet light dark mountain sea ship stone iron gold silver song king queen village").split()
# game lines of the made-up line list (tests\fixture.py)
GAME_LINES = [{"speaker": "Kliff", "lineKey": "aidialogstringinfo_hello_00001", "voice": "unique_kliff"},
              {"speaker": "Oongka", "lineKey": "aidialogstringinfo_reply_following_43210", "voice": "unique_oongka"}]


def _sentence(rnd, n=None):
    words = [rnd.choice(WORDS) for _ in range(n or rnd.randint(5, 12))]
    return (" ".join(words)).capitalize() + rnd.choice([".", "!", "?", "…"])


def _line(rnd, i, pid):
    sp = rnd.choice(SPEAKERS)
    cap = _sentence(rnd)
    caps = {lang: cap if lang == "eng" else f"{lang}: {cap}" for lang in LANGS}
    rec = {"id": f"rec_{i:012x}", "name": cap[:60], "speaker": sp, "voice": "cdb_" + sp.lower(), "lineKey": f"u{i:08x}",
           "durationMs": rnd.randint(900, 6000), "captionLanguage": "eng", "captions": caps,
           "autoTranslated": LANGS[1:], "addedAt": "2026-12-01T10:00:00+09:00",
           "loudness": {"before": -23.5, "after": -24.0, "peakDb": -6.1}}
    if i % 9 == 0:
        rec["voiceText"] = "[calm] " + cap
    if i % 40 == 0:
        rec["noSound"] = True        # only written so far
        rec["durationMs"] = 0
    return rec


def _step(rnd, lines, first):
    if rnd.random() < 0.8 and lines:
        r = rnd.choice(lines)
        st = {"speaker": r["speaker"], "lineKey": r["lineKey"], "voice": r["voice"], "durationMs": r["durationMs"],
              "soundFormat": 1}
    else:
        st = dict(rnd.choice(GAME_LINES), durationMs=1500)
    st["pauseBeforeMs"] = 0 if first else rnd.choice([200, 300, 500])
    return st


TRIGGERS = [{"kind": "manual"}, {"kind": "interval", "minMinutes": 8, "maxMinutes": 15}, {"kind": "combat_end"},
            {"kind": "idle", "afterMinutes": 6}, {"kind": "weather_change", "weather": ["rainy"]}]


def build_big(data, packs=12, lines=1800, dialogues=750, rotations=45, seed=7):
    """Writes the made-up packs into data\\packs (and library.json). -> {"packs": [ids], "lines", "dialogues",
    "rotations"} counts as written."""
    rnd = random.Random(seed)
    spec = convs.load_spec(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "triggers.json"))
    pids = ["my_lines"] + [f"big_pack_{i:02d}" for i in range(1, packs)]
    content = {pid: {"lines": [], "conversations": [], "areas": [], "rotations": []} for pid in pids}
    for i in range(lines):
        pid = pids[i % packs]
        content[pid]["lines"].append(_line(rnd, i + 1, pid))
    now = 1797000000000
    cids = []
    for i in range(dialogues):
        pid = pids[i % packs]
        mine = [r for r in content[pid]["lines"] if not r.get("noSound")]
        n = rnd.randint(1, 6)
        steps = [_step(rnd, mine, k == 0) for k in range(n)]
        if i % 15 == 0:        # a branch: one way when Oongka is with you, "otherwise" another
            steps.append({"type": "branch", "ifNone": "stop",
                          "branches": [{"if": {"present": ["Oongka"]}, "label": "", "steps": [_step(rnd, mine, False)]}],
                          "else": {"steps": [_step(rnd, mine, False)]}})
        c = {"id": f"c_b{i:04x}", "name": f"Dialogue {i}: {_sentence(rnd, 4)}", "enabled": i % 11 != 0,
             "steps": steps, "trigger": dict(rnd.choice(TRIGGERS)), "chancePercent": rnd.choice([100, 70, 50]),
             "priority": rnd.choice([0, 0, 0, 1, 2])}
        if i % 7 == 0:
            c["when"] = {"present": ["Oongka"]}
        c = convs.clean(c, spec)
        c.update(createdMs=now, updatedMs=now)
        content[pid]["conversations"].append(c)
        cids.append((pid, c["id"]))
    for i in range(rotations):
        pid = pids[i % packs]
        members = []
        if i % 3 == 0:             # a whole pack (sometimes the one it is saved in)
            members.append({"type": "pack", "id": pids[(i + (0 if i % 6 == 0 else 1)) % packs], "ownWhen": i % 2 == 0})
        for pc, cid in rnd.sample(cids, 6):
            members.append({"type": "conversation", "id": cid})
        for r in rnd.sample(content[pid]["lines"], 4):
            members.append({"type": "line", "lineKey": r["lineKey"], "custom": True})
        members.append(dict(rnd.choice(GAME_LINES), type="line"))
        rot = {"id": f"r_b{i:04x}", "name": f"Rotation {i}", "enabled": True, "notes": "",
               "trigger": {"kind": "interval", "minMinutes": 8, "maxMinutes": 15}, "when": {}, "chancePercent": 100,
               "cooldownMinutes": 0, "order": "shuffle", "members": members}
        rot = convs.clean_rotation(rot, spec)
        rot.update(createdMs=now, updatedMs=now)
        content[pid]["rotations"].append(rot)
    root = os.path.join(data, "packs")
    for pid in pids:
        folder = os.path.join(root, pid)
        os.makedirs(folder, exist_ok=True)
        out = {"format": 1, "id": pid, "name": "My lines" if pid == "my_lines" else f"Big pack {pid[-2:]}",
               "author": "", "description": ""}
        out.update(content[pid])
        with open(os.path.join(folder, "pack.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    with open(os.path.join(data, "library.json"), "w", encoding="utf-8") as f:
        json.dump({"format": 1, "defaults": {}, "off": [], "order": pids, "migrated": {"at": "test"}}, f, indent=1)
    return {"packs": pids, "lines": lines, "dialogues": dialogues, "rotations": rotations}
