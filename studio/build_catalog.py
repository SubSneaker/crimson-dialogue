"""Builds data\\catalog.db (quests, missions, knowledge, places, Visione memories with English names) from the
catalogue files. Takes a few seconds; dialogues are not touched.

    python build_catalog.py                      default files and data folder
    python build_catalog.py --data <folder> --story <story.json> --places <places.json> --visione <visione.json>
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import catalog  # noqa: E402
import settings as settings_mod  # noqa: E402


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=os.path.join(HERE, "data"))
    ap.add_argument("--story", help="story.json (default: from Settings, else ..\\re\\inv\\story\\story.json)")
    ap.add_argument("--places", help="places.json (default: from Settings, else ..\\re\\inv\\world\\places.json)")
    ap.add_argument("--scenes", help="scenes.json (default: ..\\data\\scenes.json)")
    ap.add_argument("--visione", help="visione.json (default: ..\\data\\visione.json)")
    a = ap.parse_args(argv)
    s = settings_mod.load(a.data)
    try:
        catalog.build(os.path.join(a.data, "catalog.db"), a.story or settings_mod.story_path(s),
                      a.places or settings_mod.places_path(s), visione_path=a.visione,
                      scenes_path=a.scenes)
    except (catalog.NoCatalog, OSError, ValueError, KeyError) as ex:
        print("Could not build the catalogue:", ex)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
