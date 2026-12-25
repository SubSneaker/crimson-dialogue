r"""Finding the game folder and the mod manager's "mods" folder on a player's PC by itself (first start).

The game folder (Crimson Desert on Steam, app 3321460) is looked for in this order; the first folder that really holds
the game (bin64\CrimsonDesert.exe and the archive list 0000\0.pamt) wins:

  1. Steam's own entry for the game in Windows' list of installed programs (InstallLocation);
  2. every Steam library: Steam's folder from the registry, the libraries listed in its steamapps\libraryfolders.vdf,
     and in each the game's steamapps\appmanifest_3321460.acf ("installdir", else "Crimson Desert") under
     steamapps\common;
  3. the game folder the Definitive Mod Manager is set to (its config.json, "gamePath");
  4. the usual places on each drive (<drive>:\SteamLibrary, <drive>:\Steam, <drive>:\Program Files (x86)\Steam,
     <drive>:\Program Files\Steam, <drive>:\Games\Steam).

The Definitive Mod Manager ("DMM") is found as the program Windows opens Nexus Mods "nxm" links with, when that
program is DMM.exe; its "mods" folder is the one its config.json names ("modsPath"), else the "mods" folder next to it.

Nothing here writes anything; every look is a registry read or a test whether one named file or folder exists.
"""
import json
import os
import re
import string
import sys

STEAM_APP_ID = "3321460"
GAME_EXE = "CrimsonDesert.exe"
DEFAULT_INSTALL_DIR = "Crimson Desert"
DMM_EXE = "DMM.exe"


# ---------------------------------------------------------------- what a game folder is

def is_game_dir(path):
    """True when `path` is the game's folder: the one holding bin64\\CrimsonDesert.exe and 0000\\0.pamt."""
    if not path:
        return False
    try:
        return (os.path.isfile(os.path.join(path, "bin64", GAME_EXE))
                and os.path.isfile(os.path.join(path, "0000", "0.pamt")))
    except (OSError, ValueError, TypeError):
        return False


def normalize_game_dir(path):
    """What a person picked or typed -> the game's folder when it can be told from it, else the path as given (cleaned).
    Accepts the game folder itself, its bin64 folder, the .exe, a folder that holds "Crimson Desert", or a Steam
    library / steamapps / steamapps\\common folder."""
    p = str(path or "").strip().strip('"').strip()
    if not p:
        return ""
    p = os.path.normpath(os.path.expandvars(p))
    tries = [p]
    if os.path.basename(p).lower() == GAME_EXE.lower():
        tries.append(os.path.dirname(os.path.dirname(p)))
    if os.path.basename(p).lower() == "bin64":
        tries.append(os.path.dirname(p))
    tries += [os.path.join(p, DEFAULT_INSTALL_DIR), os.path.join(p, "common", DEFAULT_INSTALL_DIR),
              os.path.join(p, "steamapps", "common", DEFAULT_INSTALL_DIR)]
    for t in tries:
        if is_game_dir(t):
            return os.path.normpath(t)
    return p


# ---------------------------------------------------------------- registry

def _reg_value(root_name, key, name):
    if sys.platform != "win32":
        return None
    try:
        import winreg
    except ImportError:
        return None
    root = getattr(winreg, root_name)
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(root, key, 0, winreg.KEY_READ | view) as k:
                v, _t = winreg.QueryValueEx(k, name)
                if isinstance(v, str) and v.strip():
                    return v.strip()
        except OSError:
            continue
    return None


# ---------------------------------------------------------------- Steam

def _vdf_paths(text):
    """The library folders named in a libraryfolders.vdf ("path"  "D:\\\\SteamLibrary"), in the order given."""
    out = []
    for m in re.finditer(r'"path"\s*"((?:[^"\\]|\\.)*)"', text):
        p = m.group(1).replace("\\\\", "\\")
        if p and p not in out:
            out.append(p)
    return out


def _manifest_dir(text):
    m = re.search(r'"installdir"\s*"((?:[^"\\]|\\.)*)"', text)
    return m.group(1).replace("\\\\", "\\") if m else ""


def _read_text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def steam_folders():
    """Steam's own folder(s) as the registry names them."""
    out = []
    for root, key, name in (("HKEY_CURRENT_USER", r"Software\Valve\Steam", "SteamPath"),
                            ("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
                            ("HKEY_LOCAL_MACHINE", r"SOFTWARE\Valve\Steam", "InstallPath")):
        v = _reg_value(root, key, name)
        if v:
            v = os.path.normpath(v)
            if v.lower() not in [o.lower() for o in out]:
                out.append(v)
    return out


def steam_libraries(steam_dirs=None):
    """Every Steam library folder: the Steam folders themselves and what their libraryfolders.vdf lists."""
    out = []

    def add(p):
        p = os.path.normpath(p)
        if p.lower() not in [o.lower() for o in out]:
            out.append(p)

    for s in steam_folders() if steam_dirs is None else steam_dirs:
        add(s)
        for vdf in (os.path.join(s, "steamapps", "libraryfolders.vdf"), os.path.join(s, "config", "libraryfolders.vdf")):
            for p in _vdf_paths(_read_text(vdf)):
                add(p)
    return out


def game_in_library(lib):
    """The game's folder in one Steam library, or ""."""
    steamapps = os.path.join(lib, "steamapps")
    names = []
    d = _manifest_dir(_read_text(os.path.join(steamapps, f"appmanifest_{STEAM_APP_ID}.acf")))
    if d:
        names.append(d)
    names.append(DEFAULT_INSTALL_DIR)
    for n in names:
        p = os.path.join(steamapps, "common", n)
        if is_game_dir(p):
            return os.path.normpath(p)
    return ""


# ---------------------------------------------------------------- the mod manager (DMM)

def _exe_of_command(cmd):
    """The program of a registry command line: "C:\\x\\DMM.exe" "%1" -> C:\\x\\DMM.exe."""
    cmd = str(cmd or "").strip()
    if cmd.startswith('"'):
        end = cmd.find('"', 1)
        return cmd[1:end] if end > 0 else cmd[1:]
    m = re.match(r"(.+?\.exe)\b", cmd, re.I)
    return m.group(1) if m else cmd.split(" ")[0]


def dmm_folder():
    """The Definitive Mod Manager's folder (the one holding DMM.exe), found through the program registered for Nexus
    Mods "nxm" links; "" when that is not DMM."""
    for root, key in (("HKEY_CURRENT_USER", r"Software\Classes\nxm\shell\open\command"),
                      ("HKEY_LOCAL_MACHINE", r"SOFTWARE\Classes\nxm\shell\open\command")):
        exe = _exe_of_command(_reg_value(root, key, ""))
        if exe and os.path.basename(exe).lower() == DMM_EXE.lower() and os.path.isfile(exe):
            return os.path.dirname(os.path.normpath(exe))
    return ""


def dmm_config(folder):
    try:
        with open(os.path.join(folder, "config.json"), encoding="utf-8-sig") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def find_mods_dir():
    """The mod manager's "mods" folder (where Crimson Dialogue's voices go), or "" when it is not found."""
    folder = dmm_folder()
    if not folder:
        return ""
    mp = dmm_config(folder).get("modsPath")
    if isinstance(mp, str) and mp.strip() and os.path.isdir(mp.strip()):
        return os.path.normpath(mp.strip())
    m = os.path.join(folder, "mods")
    return m if os.path.isdir(m) else ""


# ---------------------------------------------------------------- the game folder

def _drives():
    if sys.platform != "win32":
        return []
    return [f"{d}:\\" for d in string.ascii_uppercase if os.path.isdir(f"{d}:\\")]


def find_game_dir():
    """(folder, how it was found in words) or ("", "")."""
    v = _reg_value("HKEY_LOCAL_MACHINE", rf"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Steam App {STEAM_APP_ID}",
                   "InstallLocation")
    if v and is_game_dir(v):
        return os.path.normpath(v), "Steam's entry for the game"
    for lib in steam_libraries():
        p = game_in_library(lib)
        if p:
            return p, "a Steam library"
    dmm = dmm_folder()
    if dmm:
        gp = dmm_config(dmm).get("gamePath")
        if isinstance(gp, str):
            p = normalize_game_dir(gp)
            if is_game_dir(p):
                return p, "the mod manager's settings"
    for d in _drives():
        for lib in (os.path.join(d, "SteamLibrary"), os.path.join(d, "Steam"),
                    os.path.join(d, "Program Files (x86)", "Steam"), os.path.join(d, "Program Files", "Steam"),
                    os.path.join(d, "Games", "Steam"), os.path.join(d, "Games", "SteamLibrary")):
            p = game_in_library(lib)
            if p:
                return p, "a usual Steam folder"
    return "", ""


if __name__ == "__main__":
    g, how = find_game_dir()
    print("Game folder:", g or "not found", f"({how})" if how else "")
    print("Mod manager:", dmm_folder() or "not found")
    print("Its mods folder:", find_mods_dir() or "not found")
