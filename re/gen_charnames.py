"""studio/charnames.json: what the game itself calls each of its characters, by number, for the people in a cutscene (the scene files
only have the developers' own names: "MiddleBoss_Silver_Armor_1" is "Awakened Lucian Bastier" to the player). Read from the installed
game; run it again after a game update that brings new characters.

    python -X utf8 re/gen_charnames.py [game folder]"""
import collections
import json
import os
import sys

import gen_scenes
import gen_visione as gv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOBODY = {"", "Prop Character", "Player", "Stranger"}


def main(folder="C:/Steam/steamapps/common/Crimson Desert"):
    g = gen_scenes.Game(folder)
    eng = g.english()
    keys = collections.defaultdict(list)
    for k, _rec in g.table("characterinfo").items():
        n = gv.clean_text(eng.get(str((k << 32) | 0x30), "")).strip()
        if n not in NOBODY: keys[n].append(k)
    out = os.path.join(ROOT, "studio", "charnames.json")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump({n: sorted(l) for n, l in sorted(keys.items())}, f, ensure_ascii=False, separators=(",", ":"))
    print(len(keys), "names,", sum(map(len, keys.values())), "characters,", os.path.getsize(out), "bytes")


if __name__ == "__main__": main(*sys.argv[1:])
