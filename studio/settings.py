"""Studio settings, kept in data/settings.json."""
import json
import os
import time

import gamefind

DEFAULT_GAME = ""         # empty = not set yet: found by itself (gamefind.py), else picked on the first-start page
DEFAULTS = {
    "gameDir": DEFAULT_GAME,
    "bridgeDir": "",          # empty = <gameDir>\bin64\CrimsonDialogue
    "port": 8765,
    "voiceLang": "en",        # which recording to play
    "textLang": "eng",        # which subtitle language to show next to English
    "autoSaveToGame": True,   # write conversations.json into the bridge folder on every save
    "storyCatalog": "",       # empty = ..\re\inv\story\story.json next to the studio folder
    "placesCatalog": "",      # empty = ..\re\inv\world\places.json
    "tourSeen": False,        # the guided tour was finished or skipped once (it then only starts from its button)
    "newsSeen": "",           # the version whose "what is new" (web\\guides.js) was shown once
    "authorMode": False,      # for the person who makes the Original Pack: its packs can be changed
    "packsDir": "",           # the Original Pack's packs (read only); empty = ..\packs next to the studio folder
    "baseGameOnly": False,    # line searches leave out the lines only in the expansion "Charting the Unknown" (6p)
    "cutscenes": True,        # the experimental part about cutscenes (6x-6za): off, its tab is gone, lines during a cutscene do not
                              # go to the game and no cutscene is changed; nothing that was made is deleted
}


# the folder where the web tool and the plugin swap files, in the game's bin64 folder ("CDBanter" before 0.4.0, CONTRACT.md 6o)
BRIDGE_FOLDER = "CrimsonDialogue"
OLD_BRIDGE_FOLDER = "CDBanter"


def path(data_dir):
    return os.path.join(data_dir, "settings.json")


def moved_bridge_dir(v):
    """A saved exchange folder that is the old one (...\\bin64\\CDBanter) -> the new one (...\\bin64\\CrimsonDialogue),
    CONTRACT.md 6o; any other folder as it is."""
    v = str(v or "")
    if not v.strip():
        return v
    head, tail = os.path.split(os.path.normpath(v.strip()))
    if tail.lower() == OLD_BRIDGE_FOLDER.lower() and os.path.basename(head).lower() == "bin64":
        return os.path.join(head, BRIDGE_FOLDER)
    return v


def load(data_dir, find_game=True):
    s = dict(DEFAULTS)
    try:
        with open(path(data_dir), encoding="utf-8") as f:
            s.update({k: v for k, v in json.load(f).items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    if find_game and not str(s.get("gameDir") or "").strip():
        # a new Studio: the game's folder as Steam (or the mod manager) knows it; saved by the first-start page
        s["gameDir"] = gamefind.find_game_dir()[0]
    moved = moved_bridge_dir(s.get("bridgeDir"))
    if moved != s.get("bridgeDir"):       # 0.4.0: the plugin's folder has a new name; a saved setting follows it, once
        s["bridgeDir"] = moved
        try:
            save(data_dir, s)
        except OSError:
            pass
    return s


def bridge_dir(s):
    if s.get("bridgeDir"):
        return s["bridgeDir"]
    # no game folder yet (first start, not found): no exchange folder either, never one relative to where the Studio runs
    return os.path.join(s["gameDir"], "bin64", BRIDGE_FOLDER) if str(s.get("gameDir") or "").strip() else ""


def packs_path(s):
    import packs
    return s.get("packsDir") or packs.DEFAULT_MOD_DIR


def story_path(s):
    import catalog
    return s.get("storyCatalog") or catalog.DEFAULT_STORY


def places_path(s):
    import catalog
    return s.get("placesCatalog") or catalog.DEFAULT_PLACES


def validate(new):
    errors = {}
    out = {}
    for k, v in new.items():
        if k not in DEFAULTS:
            continue
        if k == "port":
            try:
                v = int(v)
                if not 1024 <= v <= 65535:
                    raise ValueError
            except (TypeError, ValueError):
                errors[k] = "Use a number between 1024 and 65535."
                continue
        elif k in ("autoSaveToGame", "tourSeen", "authorMode", "baseGameOnly", "cutscenes"):
            v = bool(v)
        else:
            v = str(v or "").strip()
            if k == "gameDir" and not v:
                errors[k] = "The game folder cannot be empty."
                continue
            if k == "gameDir":
                v = gamefind.normalize_game_dir(v)     # its bin64 folder or the .exe picked: the game folder itself
        out[k] = v
    return out, errors


def save(data_dir, s):
    os.makedirs(data_dir, exist_ok=True)
    write_json_atomic(path(data_dir), {k: s[k] for k in DEFAULTS})


def write_json_atomic(target, obj):
    tmp = target + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    replace_retrying(tmp, target)


def replace_retrying(tmp, target, retries=20):
    """os.replace, tried again for half a second while Windows refuses it: another program (a virus scanner, a backup,
    an editor) may hold the file for a moment, which made saving the settings fail with an error 500 (web tool 0.7.5;
    the pack files were already written this way, bridge.write_json_atomic)."""
    for i in range(retries):
        try:
            os.replace(tmp, target)
            return
        except PermissionError:
            if i == retries - 1:
                raise
            time.sleep(0.025)
