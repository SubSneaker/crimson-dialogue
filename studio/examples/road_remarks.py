"""Worked example 4 from the README: twelve dialogues of one line each that take turns in one rotation, about every
8 to 15 minutes, only outside towns and never during a fight. Run from the studio folder:

    python examples\\road_remarks.py                  saves into the studio's own dialogues
    python examples\\road_remarks.py --data <folder>  saves somewhere else (for trying things out)

Running it again changes nothing (the ids come from the names), so it is safe to edit and run again.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import banter  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--data")
ap.add_argument("--db")
a = ap.parse_args()
studio = banter.Studio(a.data, db=a.db)

# One rotation owns the rule: about every 8 to 15 minutes, outside every town, no fight going on.
# Each time, one of them plays; everyone gets a turn before anyone repeats (the default order).
road = (banter.Rotation("Road chatter")
        .every(8, 15)
        .outside_towns()
        .calm())

# The twelve dialogues, one line each: who says it, and the line (by its words or, as here, by its line id).
lines = [
    ("Kliff", "kliffstory_1500_dlc_player_00002"),       # The road vanished?
    ("Kliff", "kliffstory_1500_dlc_player_00005"),       # I found strange stakes along the road.
    ("Kliff", "kliffstory_1600_dlc_player_00008"),       # When the road grows distant, hearts drift apart.
    ("Kliff", "kliffstory_1500_dlc_player_00026"),       # It's all because the road was cut off.
    ("Kliff", "silver_armor_boss_9400_dlc_player_00066"),  # All roads lead to the same outcome.
    ("Kliff", "kliffstory_1600_dlc_player_00013"),       # But as people use it, a road will start to form.
    ("Kliff", "kliffstory_1600_dlc_player_00015"),       # I'll keep searching for those who cut off this road.
    ("Kliff", "goblin_master_9000_dlc_player_00070"),    # Knowing the road ahead, I'll consider it more of a waypoint.
    ("Kliff", "kliffstory_1900_dlc_player_00118"),       # Until I return, stay off the roads, ...
    ("Kliff", "kliffstory_1600_dlc_player_00011"),       # It's a little different from the old road, ...
    ("Oongka", "caliburn_9000_dlc_00083"),               # The Greymanes walk as one.
    ("Oongka", "aidialogstringinfo_marryme_53586"),      # I want to walk beside you for the rest of my life.
]
dialogues = [banter.Dialogue(f"Road chatter {i + 1}", pack="road").say(who, line).in_rotation(road)
             for i, (who, line) in enumerate(lines)]

report = studio.save(dialogues)        # the rotation is saved together with them
print("Added:", len(report["added"]), "Changed:", len(report["changed"]), "Unchanged:", len(report["unchanged"]),
      "Rotation added:" if report["rotationsAdded"] else "", *report["rotationsAdded"])
print(report.get("publish", {}).get("message", ""))
