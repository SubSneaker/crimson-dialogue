"""Putting recorded lines where the game finds them: two mod folders of the mod manager ("Definitive Mod Manager"),
one for the lines of the Crimson Dialogue Original Pack and one for yours:

    <mods>\\Crimson Dialogue Lines\\mod.json           lines of the Original Pack
    <mods>\\Crimson Dialogue My Lines\\mod.json        lines of your packs
    <mods>\\<folder>\\files\\sound\\windows\\<voice language>\\<voice>_<lineKey>.wem

Only lines of packs that are switched on are installed. The game reads voice files from sound/windows/<voice
language>/ (re/inv/audio/FINDINGS.md, A), so every file is copied into each voice-language folder. Both folders end up
in the same game folder, so a file name may be used by one line only; a second line with a name already taken is left
out (and said so). Nothing outside these two folders is ever touched, except the folder the studio used before packs
("CDBanter Recordings"): the sound files it put there and its mod.json are taken away, because those lines are now in
"Crimson Dialogue My Lines".

Before 0.4.0 (CONTRACT.md 6o) the two folders were "CDBanter Lines" and "CDBanter My Lines". When an old one is there and
its new one is not, installing renames it on disk (so no sound file is in two mods) and gives its mod.json the new title;
until then the old folder is what is compared with (plan, state_by_line_key). The result says so once ("renamed"), with
what to do in the mod manager.

HARD RULE: nothing is written while the game runs. Changing mod files under a running game has crashed it.
"""
import contextlib
import json
import os
import subprocess
import threading

import gamefind

DEFAULT_MODS_DIR = ""        # empty = not set: the mod manager's own "mods" folder when it can be found (find_mods_dir)
MOD_LINES = "Crimson Dialogue Lines"
MOD_MY_LINES = "Crimson Dialogue My Lines"
OLD_NAMES = {MOD_LINES: "CDBanter Lines", MOD_MY_LINES: "CDBanter My Lines"}     # before 0.4.0 (CONTRACT.md 6o)
LEGACY_MOD = "CDBanter Recordings"
MOD_NAME = MOD_MY_LINES             # where your own lines go (the old name of this constant)
FOLDER_OF_TIER = {"cdbanter": MOD_LINES, "yours": MOD_MY_LINES}
GAME_EXE = "CrimsonDesert.exe"
# the voice-language folders, spelled as in the game's archives (build_testkit.py)
VOICE_FOLDERS = ["english(us)", "korean", "chinese(prc)", "french", "german", "japanese",
                 "portuguese(br)", "spanish(es)"]
VERSION = "0.5.0"      # what the mod manager shows beside the folders; the same number as the Studio (tests/test_crimson_dialogue.py)
MOD_JSONS = {
    MOD_LINES: {"modinfo": {"title": MOD_LINES, "version": VERSION, "author": "Crimson Dialogue",
                            "description": "The voiced lines of the Crimson Dialogue Original Pack. Adds sound files only, "
                                           "replaces nothing."}},
    MOD_MY_LINES: {"modinfo": {"title": MOD_MY_LINES, "version": VERSION, "author": "Crimson Dialogue Studio",
                               "description": "Your own voiced lines for Crimson Dialogue. Adds sound files only, "
                                              "replaces nothing."}},
}
LEGACY_MOD_JSON = {"modinfo": {"title": LEGACY_MOD, "version": "0.1.0", "author": "CDBanter Studio",
                               "description": "Your own recordings for CDBanter. Adds sound files only, replaces nothing."}}
MOD_JSON = MOD_JSONS[MOD_MY_LINES]


def pending_renames(mods_dir):
    """{new name: old name} of the mod folders still under their name from before 0.4.0, whose new folder is not there
    yet: installing renames them (CONTRACT.md 6o)."""
    out = {}
    for new, old in OLD_NAMES.items():
        if os.path.isdir(os.path.join(mods_dir, old)) and not os.path.exists(os.path.join(mods_dir, new)):
            out[new] = old
    return out


def _reading_folder(mods_dir, name):
    """Where the files of mod folder `name` are now: its old folder while it is still to be renamed."""
    old = pending_renames(mods_dir).get(name)
    return mod_folder(mods_dir, old or name)

GAME_RUNNING_MSG = ("Crimson Desert is running. Close the game first, then install: changing its mod files "
                    "while it runs has crashed it.")


class InstallError(Exception):
    pass


def game_running():
    """True when CrimsonDesert.exe runs. Raises InstallError when it cannot be checked (then nothing is
    written: not knowing counts as running)."""
    try:
        r = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {GAME_EXE}", "/NH", "/FO", "CSV"],
                           capture_output=True, text=True, timeout=20,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        raise InstallError("Could not check whether the game is running, so nothing was changed.")
    if r.returncode != 0:
        raise InstallError("Could not check whether the game is running, so nothing was changed.")
    return GAME_EXE.lower() in (r.stdout or "").lower()


def find_mods_dir():
    """The Definitive Mod Manager's "mods" folder on this PC (gamefind.py), or "" when it cannot be found."""
    return gamefind.find_mods_dir()


def mod_folder(mods_dir, name=MOD_MY_LINES):
    return os.path.join(mods_dir, name)


def _inside(root, p):
    root = os.path.normcase(os.path.abspath(root))
    p = os.path.normcase(os.path.abspath(p))
    return p.startswith(root + os.sep)


def _read(p):
    try:
        with open(p, "rb") as f:
            return f.read()
    except OSError:
        return None


def _json_or_none(b):
    try:
        return json.loads(b.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, AttributeError):
        return None


def _pinned(store):
    """The packs' folders are read once while the lines are gone through (packs.Library.pinned; web tool 0.4.0: finding
    each line's folder read them again, half a second with 350 lines)."""
    pin = getattr(getattr(store, "library", None), "pinned", None)
    return pin() if pin else contextlib.nullcontext()


def _on_packs(store):
    lib = getattr(store, "library", None)
    return None if lib is None else set(lib.on_ids())


def wanted(store):
    """Which file goes where: ({folder name: {file name: source path}}, [problems in words]). Lines of packs that are
    switched off are not installed; a file name already used by an earlier line is left out."""
    on = _on_packs(store)
    out = {MOD_LINES: {}, MOD_MY_LINES: {}}
    seen, problems = {}, []
    for rec in store.all():
        if on is not None and rec.get("pack") not in on:
            continue
        folder = FOLDER_OF_TIER.get(rec.get("tier") or "yours", MOD_MY_LINES)
        try:
            src = store.path("game", rec)
        except Exception:      # a broken entry
            problems.append(f"The line “{rec.get('name') or rec.get('id')}” has a broken file name and was left out.")
            continue
        name = os.path.basename(src)
        if name.lower() in seen:
            problems.append(f"The line “{rec.get('name') or rec.get('id')}” (pack {rec.get('pack')}) has the same file "
                            f"name as “{seen[name.lower()]}” and was left out. Delete one of them, or import its pack "
                            "again (that gives it a new name).")
            continue
        seen[name.lower()] = rec.get("name") or rec.get("id")
        out[folder][name] = src
    return out, problems


def _plan_folder(mods_dir, name, files, voice_folders):
    # what is there now is in the old folder while it is still to be renamed (it becomes this one when installing)
    old_name = pending_renames(mods_dir).get(name)
    root = mod_folder(mods_dir, old_name or name)
    sound = os.path.join(root, "files", "sound", "windows")
    want = {}
    for lang in voice_folders:
        for fname, src in files.items():
            want[os.path.join("files", "sound", "windows", lang, fname)] = src
    write, unchanged = [], 0
    if not all(os.path.isfile(src) for src in files.values()):
        raise InstallError("A line's sound file is missing from its pack's folder. Delete that line and add it again.")
    for rel, src in sorted(want.items()):
        cur = os.path.join(root, rel)
        if os.path.isfile(cur) and _same_file(src, cur):
            unchanged += 1
        else:
            write.append(rel)
    remove = []
    if os.path.isdir(sound):
        for dirpath, _dirs, names in os.walk(sound):
            for n in names:
                rel = os.path.relpath(os.path.join(dirpath, n), root)
                if rel not in want and n.lower().endswith(".wem"):
                    remove.append(rel)
    present = os.path.isdir(root)
    mj = _read(os.path.join(root, "mod.json"))
    # a folder with nothing to hold is only made when it exists already (then it is emptied)
    need_mod_json = (bool(files) or present) and (mj is None or _json_or_none(mj) != MOD_JSONS[name])
    return {"name": name, "modFolder": mod_folder(mods_dir, name), "firstTime": not present and bool(files),
            "write": write, "remove": sorted(remove), "unchanged": unchanged, "modJson": need_mod_json,
            "lines": len(files), "renameFrom": old_name or "", "sources": dict(want)}


def _plan_legacy(mods_dir):
    """What the studio put into "CDBanter Recordings" before packs: its sound files and its mod.json."""
    root = mod_folder(mods_dir, LEGACY_MOD)
    if not os.path.isdir(root):
        return None
    remove = []
    sound = os.path.join(root, "files", "sound", "windows")
    if os.path.isdir(sound):
        for dirpath, _dirs, names in os.walk(sound):
            for n in names:
                if n.lower().endswith(".wem"):
                    remove.append(os.path.relpath(os.path.join(dirpath, n), root))
    mj = _json_or_none(_read(os.path.join(root, "mod.json")))
    if isinstance(mj, dict) and (mj.get("modinfo") or {}).get("title") == LEGACY_MOD:
        remove.append("mod.json")
    return {"name": LEGACY_MOD, "modFolder": root, "remove": sorted(remove)}


def _make_plan(store, mods_dir=DEFAULT_MODS_DIR, voice_folders=None):
    """What install() would do. Paths are relative to each mod folder.
    -> {folders: [per folder: name, modFolder, write, remove, unchanged, modJson, lines], legacy, modsDirFound,
        write, remove, unchanged (all folders together), recordings, problems, nothingToDo, ...}"""
    voice_folders = list(voice_folders or VOICE_FOLDERS)
    for lang in voice_folders:
        if not lang or os.sep in lang or "/" in lang or lang in (".", ".."):
            raise InstallError("A voice language folder name is not valid.")
    with _pinned(store):
        files, problems = wanted(store)
    folders = [_plan_folder(mods_dir, n, files[n], voice_folders) for n in (MOD_MY_LINES, MOD_LINES)]
    _save_answers()
    legacy = _plan_legacy(mods_dir)
    if legacy and not legacy["remove"]:
        legacy = None
    write = [os.path.join(f["name"], r) for f in folders for r in f["write"]]
    remove = [os.path.join(f["name"], r) for f in folders for r in f["remove"]]
    if legacy:
        remove += [os.path.join(LEGACY_MOD, r) for r in legacy["remove"]]
    need_json = any(f["modJson"] for f in folders)
    out = {
        "folders": [{k: v for k, v in f.items() if k != "sources"} for f in folders],
        "legacy": legacy,
        "modFolder": folders[0]["modFolder"],
        "modsDirFound": os.path.isdir(mods_dir),
        "firstTime": any(f["firstTime"] for f in folders),
        "write": write,
        "remove": sorted(remove),
        "unchanged": sum(f["unchanged"] for f in folders),
        "modJson": need_json,
        "recordings": sum(len(v) for v in files.values()),
        "voiceFolders": voice_folders,
        "problems": problems,
        "renames": [{"from": f["renameFrom"], "to": f["name"]} for f in folders if f["renameFrom"]],
        "nothingToDo": not write and not remove and not need_json and not any(f["renameFrom"] for f in folders),
    }
    return out, folders


def plan(store, mods_dir=DEFAULT_MODS_DIR, voice_folders=None):
    """What install() would do (see _make_plan)."""
    return _make_plan(store, mods_dir, voice_folders)[0]


def state_by_line_key(store, mods_dir=DEFAULT_MODS_DIR, voice_folders=None):
    """{lineKey: "installed" | "missing" | "changed" | "off"} for every line, by the same comparison as plan():
    "missing" when a copy it needs is not in its mod folder yet, "changed" when a copy there differs, "off" when its
    pack is switched off (then it is not installed on purpose)."""
    with _pinned(store):
        out = _state_by_line_key(store, mods_dir, voice_folders)
    _save_answers()
    return out


def _state_by_line_key(store, mods_dir, voice_folders):
    on = _on_packs(store)
    out = {}
    roots = {n: _reading_folder(mods_dir, n) for n in (MOD_LINES, MOD_MY_LINES)}   # an old folder not renamed yet counts
    for rec in store.all():
        if on is not None and rec.get("pack") not in on:
            out[rec.get("lineKey")] = "off"
            continue
        root = roots[FOLDER_OF_TIER.get(rec.get("tier") or "yours", MOD_MY_LINES)]
        try:
            name = store.path("game", rec)
        except Exception:      # a broken entry: treat as not installed
            out[rec.get("lineKey")] = "missing"
            continue
        state = "installed"
        for lang in list(voice_folders or VOICE_FOLDERS):
            cur = os.path.join(root, "files", "sound", "windows", lang, os.path.basename(name))
            if not os.path.isfile(cur):
                state = "missing"
                break
            if not _same_file(name, cur):
                state = "changed"
        out[rec.get("lineKey")] = state
    return out


_SAME = {}      # (file, installed copy) -> (their sizes and times, the same or not)
_KEPT = {"path": "", "saved": 0, "new": 0}      # the file _SAME is kept in between runs of the studio (remember_in)
_KEPT_LOCK = threading.Lock()


def remember_in(path):
    """Keep the answers of _same_file in `path`, and take back the ones already there: without it the first check after
    every start of the studio reads every installed voice file in full (2 GB with 500 lines in 8 languages). A missing or
    broken file only means they are compared again."""
    with _KEPT_LOCK:
        _SAME.clear()
        _KEPT.update(path=path, saved=0, new=0)
        try:
            with open(path, encoding="utf-8") as f:
                for new, cur, sig, same in json.load(f):
                    _SAME[(new, cur)] = (tuple(sig), bool(same))
        except (OSError, ValueError, TypeError):
            _SAME.clear()


def _save_answers():
    with _KEPT_LOCK:
        if not _KEPT["path"] or _KEPT["new"] == _KEPT["saved"]:
            return
        count = _KEPT["new"]
        tmp = _KEPT["path"] + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump([[n, c, sig, same] for (n, c), (sig, same) in list(_SAME.items())], f)
            os.replace(tmp, _KEPT["path"])
            _KEPT["saved"] = count
        except OSError:
            pass


def _same_file(new, cur):
    """Whether the installed copy `cur` has the same bytes as the line's file `new` (a missing `new` counts as the same,
    as before). Sizes first; the bytes are read only when the sizes match, and the answer is kept until either file
    changes (web tool 0.8.0: every call read every file in full, and the Packs tab asks after every change)."""
    try:
        a, c = os.stat(new), os.stat(cur)
    except OSError:
        return _read(new) is None or _read(new) == _read(cur)
    sig = (a.st_size, a.st_mtime_ns, c.st_size, c.st_mtime_ns)
    known = _SAME.get((new, cur))
    if known and known[0] == sig:
        return known[1]
    same = a.st_size == c.st_size and _read(new) == _read(cur)
    _keep_answer(new, cur, sig, same)
    return same


def _keep_answer(new, cur, sig, same):
    if len(_SAME) > 20000:
        _SAME.clear()
    _SAME[(new, cur)] = (sig, same)
    _KEPT["new"] += 1


def _just_copied(new, before, cur):
    """The copy `cur` was written from `new` a moment ago (`before`: its size and time before it was read), so the check after
    an install does not read every file again (24 seconds for 600 lines in 8 languages)."""
    try:
        c = os.stat(cur)
    except OSError:
        return
    if c.st_size == before.st_size:
        _keep_answer(new, cur, (before.st_size, before.st_mtime_ns, c.st_size, c.st_mtime_ns), True)


def _remove_empty_dirs(root):
    for dirpath, dirs, files in sorted(os.walk(root), key=lambda t: -len(t[0])):
        if dirpath != root and not os.listdir(dirpath) and _inside(root, dirpath):
            os.rmdir(dirpath)


def after_install_message(p, renamed=()):
    names = [f["name"] for f in p["folders"] if f["lines"]]
    if not names:
        names = [MOD_MY_LINES]
    shown = " and ".join(f"“{n}”" for n in names)
    msg = (f"Done. Now open the mod manager. The first time only: switch on {shown} in its list. Then press its mount "
           "(apply) button, and start the game after that.")
    if renamed:
        olds = " and ".join(f"“{r['from']}”" for r in renamed)
        news = " and ".join(f"“{r['to']}”" for r in renamed)
        one = len(renamed) == 1
        msg += (f" The mod{'' if one else 's'} {olds} {'is' if one else 'are'} now called {news} (Crimson Dialogue's new "
                f"name): in the mod manager, tick {news} in its list, then press Mount.")
    if p.get("legacy"):
        msg += (f" The old mod “{LEGACY_MOD}” is empty now (its lines are in “{MOD_MY_LINES}”): remove it from the mod "
                "manager's list.")
    return msg


AFTER_INSTALL_MSG = after_install_message({"folders": [{"name": MOD_MY_LINES, "lines": 1}]})


def install(store, mods_dir=DEFAULT_MODS_DIR, voice_folders=None, is_game_running=game_running):
    """Write new and changed files, remove files of deleted lines and of switched-off packs, empty the old
    "CDBanter Recordings" folder. Refuses while the game runs."""
    if is_game_running():
        raise InstallError(GAME_RUNNING_MSG)
    if not mods_dir:
        raise InstallError("The mod manager's mods folder was not found by itself. Set it in the install settings: it "
                           "is the “mods” folder inside the mod manager's folder (next to DMM.exe).")
    if not os.path.isdir(mods_dir):
        raise InstallError(f"The mod manager's mods folder was not found: {mods_dir}. Check the folder "
                           "in the install settings.")
    # 0.4.0: an old mod folder is renamed first, so its files stay in one mod only; then it is brought up to date as usual
    renamed = []
    for new, old in pending_renames(mods_dir).items():
        try:
            os.rename(os.path.join(mods_dir, old), os.path.join(mods_dir, new))
        except OSError:
            raise InstallError(f"The mod folder “{old}” could not be renamed to “{new}” (another program may have it "
                               "open). Close the mod manager and try again.")
        renamed.append({"from": old, "to": new})
    p, folders = _make_plan(store, mods_dir, voice_folders)
    written = removed = 0
    for f in folders:
        root = f["modFolder"]
        if not (f["write"] or f["remove"] or f["modJson"]):
            continue
        os.makedirs(root, exist_ok=True)
        if f["modJson"]:
            tmp = os.path.join(root, "mod.json.tmp")
            with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(MOD_JSONS[f["name"]], fh, ensure_ascii=False, indent=2)
            os.replace(tmp, os.path.join(root, "mod.json"))
        for rel in f["write"]:
            dst = os.path.join(root, rel)
            if not _inside(root, dst):
                raise InstallError(f"Refused to write outside the {f['name']} folder.")
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            src = f["sources"][rel]
            before = os.stat(src)
            with open(src, "rb") as fh:
                data = fh.read()
            tmp = dst + ".tmp"
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, dst)
            if len(data) == before.st_size:
                _just_copied(src, before, dst)
            written += 1
        for rel in f["remove"]:
            dst = os.path.join(root, rel)
            if _inside(root, dst):
                try:
                    os.remove(dst)
                    removed += 1
                except OSError:
                    pass
        sound = os.path.join(root, "files", "sound", "windows")
        if os.path.isdir(sound):
            _remove_empty_dirs(root)
    lg = p.get("legacy")
    if lg:
        root = lg["modFolder"]
        for rel in lg["remove"]:
            dst = os.path.join(root, rel)
            if _inside(root, dst):
                try:
                    os.remove(dst)
                    removed += 1
                except OSError:
                    pass
        _remove_empty_dirs(root)
        try:
            if not os.listdir(root):
                os.rmdir(root)
        except OSError:
            pass
    _save_answers()
    return dict(p, ok=True, written=written, removed=removed, renamed=renamed, message=after_install_message(p, renamed))
