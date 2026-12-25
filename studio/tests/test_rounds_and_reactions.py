"""Web tool 0.6.13, for plugin 0.7.11 (CONTRACT.md 6a and 6h), in the page's words:
- rotations go by rounds: the highest priority goes first only among those that have not had their turn this round, for
  every order, so "random" works like "everyone once before anyone twice";
- reactions to an event (after a Visione memory, a quest or mission finished, a boss beaten) play right after it, ahead of
  the usual gap between dialogues; the game panel says so for a reaction waiting to play;
- "with you" means in your party, summoned and within 80 m;
- the game panel shows a dialogue the game will not let start yet ("Trying to start") and why.
The calm note about a member that plays first in every round: test_priority_warnings."""
import json
import os
import unittest

from test_page import SCRIPTS, read, visible_text

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.dirname(HERE)
AHEAD = "It plays right after it, ahead of the usual gap between dialogues."


def spec():
    with open(os.path.join(STUDIO, "triggers.json"), encoding="utf-8") as f:
        return json.load(f)


class StartsAndConditions(unittest.TestCase):
    def test_reactions_play_right_after(self):
        t = {x["kind"]: x for x in spec()["triggers"]}
        self.assertTrue(t["quest_completed"]["help"].endswith(" " + AHEAD), t["quest_completed"]["help"])
        self.assertTrue(t["boss_defeated"]["help"].endswith("pick which fight. " + AHEAD), t["boss_defeated"]["help"])
        vis = t["visione_memory"]["help"]
        self.assertIn("as in a cutscene. This start plays right after the memory, ahead of the usual gap between dialogues.", vis)
        self.assertNotIn("afterwards the quiet time after the game talked applies", vis)
        self.assertIn("ahead of the usual gap between dialogues", t["cutscene_ended"]["help"])
        # the other starts are not reactions: no such sentence
        for k, x in t.items():
            if k not in ("quest_completed", "boss_defeated", "visione_memory", "cutscene_ended"):
                self.assertNotIn("ahead of the usual gap", x.get("help", ""), k)
        # the "?" about Visione memories says the same
        tour = read("tour.js")
        self.assertIn("“After watching a Visione memory” starts a dialogue once it is over, right away, ahead of the usual "
                      "gap between dialogues:", tour)
        self.assertNotIn("afterwards the quiet time after the game talked applies", tour)

    def test_with_you_means_party_summoned_80_m(self):
        sp = spec()
        c = {x["name"]: x for x in sp["conditions"]}
        self.assertEqual(c["present"]["help"], "Every ticked character must be with you: in your party, summoned and within "
                                               "80 m (the one you are playing counts). Whoever speaks a line that always plays "
                                               "(outside every branch, without its own “Only if…”) must be with you anyway.")
        t = {x["kind"]: x for x in sp["triggers"]}
        self.assertIn("comes to be with you: in your party, summoned and within 80 m.", t["companion_joined"]["help"])
        self.assertIn("is no longer with you: more than 85 m away for 3 seconds, sent away, or no longer in your party.",
                      t["companion_left"]["help"])
        # the dialogue's own "With the player" row says it next to the ticks
        # (web tool 0.7.0: the ticks lock who speaks lines that always play, CONTRACT.md 6k)
        self.assertIn('<SpeakerChecksLocked v-model="draft.when.present" :locked="required" /><span class="small faint"> (in your '
                      'party, summoned and within 80 m)</span>', read("app.js"))


class Rounds(unittest.TestCase):
    def test_the_three_orders(self):
        rot = read("rotations.js")
        self.assertIn("{ v: 'shuffle', label: 'Everyone once before anyone twice', help: 'Picked at random; each gets a turn "
                      "before any is heard again, and a new round never starts with the one that just spoke.' },", rot)
        self.assertIn("{ v: 'random', label: 'Random, round by round', help: 'Picked at random among those that haven’t had "
                      "their turn this round, so it works the same as “Everyone once before anyone twice”.' },", rot)
        self.assertIn("{ v: 'in_order', label: 'In the order listed below',", rot)
        # the old promise that one may come twice in a row is gone
        self.assertNotIn("may come twice in a row", rot + read("app.js"))
        self.assertNotIn("Random each time", rot)

    def test_the_rotations_sentence_and_priority_help(self):
        app, rot = read("app.js"), read("rotations.js")
        # the sentence: "random" says the same as "shuffle"; priorities by rounds
        self.assertIn("    : r.order === 'in_order' ? '; they take turns in the order listed below, then start again from the top'\n"
                      "      : '; which one is picked at random, and each gets a turn before any repeats';", app)
        # web tool 0.8.0 (CONTRACT.md 6l): with dialogues made for a particular moment, those first, then the backups
        self.assertIn("first a dialogue made for that particular moment, if one of the ${part} made for one fits; otherwise one "
                      "of the backups, ", app)
        self.assertIn("' Some have a higher priority: in each round the highest-priority ones that can play go first, and once "
                      "they have had their turn the others take theirs before a new round starts.'", app)
        # a single line's or pack's Priority box, a dialogue's priority in words, the order card
        self.assertIn("In a rotation, the highest-priority one that can play goes first in each round; once it has had its "
                      "turn, the others take theirs before it comes again.", rot)
        self.assertIn("The highest-priority one that can play goes first in each round; once it has had its turn, the others "
                      "take theirs before it comes again.", rot)
        self.assertIn("It goes by rounds: each one that can play gets a turn before any gets a second. Priority comes first in "
                      "each round:", rot)
        # the old rule ("the others take turns when it can't") is gone everywhere
        text = " ".join(visible_text(read(n)) for n in SCRIPTS) + app + rot
        self.assertNotRegex(text, r"take turns? when (it|none of those) can")


class GamePanel(unittest.TestCase):
    def test_trying_to_start(self):
        app = read("app.js")
        for want in ("if (p.tryingToStart) return `${p.name}: ${refusedText(p) || 'the game has not let its first line be said "
                     "yet'}. Other dialogues can still go first; if the game keeps refusing, it gives up without counting as "
                     "played.`;",
                     "return p.refusedWhy + (typeof p.refusedSeconds === 'number' ? `, for ${p.refusedSeconds} s so far` : '');",
                     "if (p.refusedWhy) return `${p.name}: ${at} comes next, but the game won’t let it be said yet: "
                     "${refusedText(p)}`;",
                     "<span>{{ g.state.playing && g.state.playing.tryingToStart ? 'Trying to start' : 'Dialogue playing' }}"
                     "</span><span>{{ playingText(g.state.playing) }}</span>"):
            self.assertIn(want, app)
        # trying to start is checked before the other states (its first line is still "next")
        self.assertLess(app.index("if (p.tryingToStart) return"), app.index("if (p.state === 'onHold') return"))

    def test_a_reaction_waiting_to_play(self):
        app = read("app.js")
        self.assertIn('<template v-if="w.reactionTo">reaction to {{ curlyQuotes(w.reactionTo) }}: starts as soon as you’re '
                      'back in the game<span class="faint" v-if="w.blockedBy"> · right now: {{ w.blockedBy }}</span></template>'
                      '<template v-else>waiting {{ w.forSeconds }} s<span v-if="w.blockedBy">: {{ w.blockedBy }}</span>'
                      '</template>', app)
        self.assertIn("const curlyQuotes = (t) => String(t || '').replace(/(^|[\\s(])'/g, '$1‘').replace(/'/g, '’');", app)


if __name__ == "__main__":
    unittest.main()
