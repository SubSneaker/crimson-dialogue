"""The three worked examples from the README. Run from the studio folder:

    python examples\\three_examples.py                  saves into the studio's own dialogues
    python examples\\three_examples.py --data <folder>  saves somewhere else (for trying things out)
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

# 1. Once per playthrough, entering City of Pailune after "Dawn" and before "Decisive Battle", Kliff and Oongka there.
pailune = (banter.Dialogue("Back in Pailune", pack="story")
           .say("Oongka", "We've reclaimed Pailune, but our fight continues.")
           .say("Kliff", "Myurdin's whereabouts are still unknown.", best=True, pause=0.4)
           .on_enter("City of Pailune")
           .only_with("Kliff", "Oongka")
           .after_quest("Dawn")               # or the number 1000597
           .before_quest("Decisive Battle")   # or 1000099
           .once()
           .sets("pailune_talk_done"))

# 2. A dialogue with one line, with a 30 % chance when a fight is over, at most every 5 minutes.
after_fight = (banter.Dialogue("After a fight", pack="fights")
               .say("Kliff", "That wasn't half bad.")
               .on_combat_end()
               .chance(30)
               .always().cooldown(5))

# 3. A thought after 10 quiet minutes, outside every town.
thought = (banter.Dialogue("Quiet road thought", pack="thoughts")
           .say("Kliff", "I wonder who's making it so treacherous.")
           .on_idle(10)
           .outside_towns()
           .calm()
           .cooldown(30))

report = studio.save(pailune, after_fight, thought)
print("Added:", report["added"], "Changed:", report["changed"], "Unchanged:", report["unchanged"])
for name, warnings in report["warnings"].items():
    for w in warnings:
        print(f"Warning for {name}: {w}")
if report.get("publish"):
    print("Game:", report["publish"]["message"])
