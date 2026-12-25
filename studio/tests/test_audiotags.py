"""Audio tags (web tool 0.6.5): the owner's own tags learned from what they wrote (audiotags.py), ranked overall and per
character, the starters for someone who has written none, and captions that never keep a tag (recordings.py): not when
a line is written with tags, not when a caption is edited, and never in what is written for the game. The page's own
helpers for typing a tag (voices.js) are run with Node when it is installed."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.dirname(HERE)
sys.path.insert(0, STUDIO)
sys.path.insert(0, HERE)
import fixture  # noqa: E402,F401  (tests never see the real mod package)
import audiotags as at  # noqa: E402
import recordings as rm  # noqa: E402
from test_recordings import FakeDecoder, make_wav, speechlike  # noqa: E402

DAY = 86400000
NOW = 1_800_000_000_000


def use(text, speaker="Kliff", days_ago=0):
    return {"text": text, "speaker": speaker, "ms": NOW - days_ago * DAY}


class Normalising(unittest.TestCase):
    def test_spaces_case_and_a_forgotten_bracket_make_no_new_tag(self):
        self.assertEqual(at.tags_in("[thoughtful] [calm[ low pitch] The war [ Low  pitch ] [raspy]"),
                         [("thoughtful", "[thoughtful]"), ("calm", "[calm]"), ("low pitch", "[low pitch]"),
                          ("raspy", "[raspy]")])
        self.assertEqual(at.tags_in("[hmm] [contemplating [inner voice[ raspy] No."),
                         [("hmm", "[hmm]"), ("contemplating", "[contemplating]"), ("inner voice", "[inner voice]"),
                          ("raspy", "[raspy]")])
        self.assertEqual(at.tags_in("No tags. [] [   ] An [unfinished"), [])
        self.assertEqual(at.key_of("[ Low  Pitch]"), "low pitch")

    def test_the_spelling_shown_is_the_one_written_most(self):
        d = at.learn([use("[Raspy] a"), use("[raspy] b"), use("[ raspy] c"), use("[raspy] d")], NOW)
        self.assertEqual([(m["tag"], m["uses"]) for m in d["mine"]], [("[raspy]", 4)])

    def test_strip_tags(self):
        self.assertEqual(at.strip_tags("[shiver][calm]This cold takes me back north."), "This cold takes me back north.")
        self.assertEqual(at.strip_tags("[sigh] [somber] Night again. [pause] Stars."), "Night again. Stars.")
        self.assertEqual(at.clean_caption("Two lines\n\nstay as they are."), "Two lines\n\nstay as they are.")


class Ranking(unittest.TestCase):
    def test_most_used_first(self):
        d = at.learn([use("[calm] a"), use("[calm] [raspy] b"), use("[raspy] [calm] [pause] c"), use("[pause] d"),
                      use("[calm] e")], NOW)
        self.assertEqual([(m["tag"], m["uses"]) for m in d["mine"]], [("[calm]", 4), ("[pause]", 2), ("[raspy]", 2)])

    def test_a_recent_use_counts_a_little_more(self):
        old = [use("[weary] one", days_ago=60), use("[weary] two", days_ago=60)]
        # two old uses still beat one new use; between equals, the recent one comes first
        d = at.learn(old + [use("[slow] three")], NOW)
        self.assertEqual([m["tag"] for m in d["mine"]], ["[weary]", "[slow]"])
        d = at.learn([use("[weary] one", days_ago=60), use("[slow] two", days_ago=1)], NOW)
        self.assertEqual([m["tag"] for m in d["mine"]], ["[slow]", "[weary]"])
        self.assertLess(at._weight(NOW - 365 * DAY, NOW), 1.01)
        self.assertAlmostEqual(at._weight(NOW, NOW), 1 + at.RECENT_BONUS)

    def test_another_take_of_the_same_text_is_not_counted_again(self):
        same = [use("[foreboding] Stay sharp.") for _ in range(5)]
        d = at.learn(same + [use("[calm] a"), use("[calm] b")], NOW)
        self.assertEqual([(m["tag"], m["uses"]) for m in d["mine"]], [("[calm]", 2), ("[foreboding]", 1)])
        # a tag written twice in one text is one use
        self.assertEqual(at.learn([use("[pause] a [pause] b [pause] c")], NOW)["mine"][0]["uses"], 1)

    def test_the_character_being_made_gets_their_tags_first(self):
        uses = [use("[raspy] a", "Oongka"), use("[raspy] b", "Oongka"), use("[raspy] c", "Oongka"),
                use("[inner voice] d", "Kliff"), use("[calm] e", "Kliff"), use("[calm] f", "Kliff"),
                use("[hmph] g", "Oongka"), use("[from elevenlabs] h", None)]
        d = at.learn(uses, NOW)
        self.assertEqual([m["tag"] for m in d["mine"]],
                         ["[raspy]", "[calm]", "[from elevenlabs]", "[hmph]", "[inner voice]"])
        self.assertEqual(d["order"]["Kliff"], ["[calm]", "[inner voice]", "[raspy]", "[from elevenlabs]", "[hmph]"])
        self.assertEqual(d["order"]["Oongka"], ["[raspy]", "[hmph]", "[calm]", "[from elevenlabs]", "[inner voice]"])
        self.assertEqual(d["order"]["Damian"], [m["tag"] for m in d["mine"]])     # nothing of theirs yet: the overall order
        self.assertEqual(d["mine"][0]["speakers"], {"Oongka": 3})

    def test_starters_for_someone_new_and_without_the_ones_already_used(self):
        d = at.learn([], NOW)
        self.assertEqual((d["mine"], d["starters"]), ([], at.STARTERS))
        self.assertEqual(d["order"], {"Kliff": [], "Damian": [], "Oongka": []})
        d = at.learn([use("[Sighs] a"), use("[ whispers ] b"), use("[sigh] c")], NOW)
        self.assertNotIn("[sighs]", d["starters"])
        self.assertNotIn("[whispers]", d["starters"])
        self.assertIn("[laughs]", d["starters"])
        self.assertEqual(len(d["starters"]), len(at.STARTERS) - 2)

    def test_the_owners_takes(self):
        """The ranking on a copy of the kind of takes the owner made (2026-11-21 to 23): their own tags lead, the starters
        they never used follow."""
        texts = (["[raspy] [calm] [thoughtful] x%d" % i for i in range(30)] + ["[monotone] [weary] y%d" % i for i in range(20)]
                 + ["[somber] [low pitch] z%d" % i for i in range(15)] + ["[sighs] once"])
        d = at.learn([use(t, "Kliff" if i % 3 else "Oongka", days_ago=i / 50) for i, t in enumerate(texts)], NOW)
        # tags always written together tie; a tie goes by name
        self.assertEqual([m["tag"] for m in d["mine"]], ["[calm]", "[raspy]", "[thoughtful]", "[monotone]", "[weary]",
                                                         "[low pitch]", "[somber]", "[sighs]"])
        self.assertNotIn("[sighs]", d["starters"])
        self.assertEqual(d["mine"][-1]["tag"], "[sighs]")


class Captions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = rm.Store(os.path.join(self.tmp.name, "data"), decoder=FakeDecoder())

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_line_written_with_tags_keeps_them_for_its_voice_only(self):
        r = self.store.add_text("Kliff", "[shiver][calm]This cold takes me back north.")
        self.assertEqual(r["captions"], {"eng": "This cold takes me back north."})
        self.assertEqual(r["name"], "This cold takes me back north.")
        self.assertEqual(r["voiceText"], "[shiver][calm]This cold takes me back north.")
        self.assertEqual(rm.public(r)["voiceText"], r["voiceText"])
        plain = self.store.add_text("Kliff", "Stay close.")
        self.assertNotIn("voiceText", plain)
        with self.assertRaises(rm.RecordingError):
            self.store.add_text("Kliff", "[calm] [raspy]")
        # a voice later keeps it (a sound file or a take: the caption and the spoken words stay)
        new = self.store.set_sound(r["id"], make_wav(speechlike()), "mine.wav")
        self.assertEqual((new["captions"]["eng"], new["voiceText"]), ("This cold takes me back north.", r["voiceText"]))

    def test_an_uploaded_line_with_tags_in_its_caption(self):
        r = self.store.add(make_wav(speechlike()), "a.wav", caption="[whispers] Quiet now.", name="[whispers] Quiet now.")
        self.assertEqual((r["captions"], r["name"], r["voiceText"]),
                         ({"eng": "Quiet now."}, "Quiet now.", "[whispers] Quiet now."))

    def test_editing_a_caption(self):
        r = self.store.add_text("Oongka", "Don't wander off too far.")
        r = self.store.update(r["id"], {"captions": {"eng": "[raspy] [warning] Don't wander off too far."}})
        self.assertEqual((r["captions"]["eng"], r["voiceText"]),
                         ("Don't wander off too far.", "[raspy] [warning] Don't wander off too far."))
        # another caption language with a tag in it: stripped, and the spoken words stay as they were
        r = self.store.update(r["id"], {"captions": {"ger": "[ruhig] Geh nicht zu weit."}})
        self.assertEqual((r["captions"]["ger"], r["voiceText"]), ("Geh nicht zu weit.", "[raspy] [warning] Don't wander off too far."))
        # the same words again keep the tags; other words drop them (they would say something else)
        r = self.store.update(r["id"], {"captions": {"eng": "Don't wander off too far."}})
        self.assertEqual(r["voiceText"], "[raspy] [warning] Don't wander off too far.")
        r = self.store.update(r["id"], {"captions": {"eng": "Stay close."}})
        self.assertNotIn("voiceText", r)

    def test_the_words_of_a_take_are_kept_for_the_next_one(self):
        r = self.store.add_text("Kliff", "Long road.")
        r = self.store.set_voice_text(r["id"], "[sigh] Long road.")
        self.assertEqual(r["voiceText"], "[sigh] Long road.")
        r = self.store.set_voice_text(r["id"], "Long road.")       # just the caption: nothing kept
        self.assertNotIn("voiceText", r)

    def test_what_the_game_gets_never_has_a_tag(self):
        r = self.store.add(make_wav(speechlike()), "a.wav", caption="Plain words.")
        # a caption that has a tag anyway (written by an older studio, or by hand in pack.json)
        r = self.store._change(r, lambda x: x.update(captions={"eng": "[shiver][calm]This cold takes me back north.",
                                                               "ger": "[ruhig] Diese Kälte."}))
        step = rm.step_for(r, "eng")
        self.assertEqual(step["text"], "This cold takes me back north.")
        self.assertEqual(step["texts"], {"eng": "This cold takes me back north.", "ger": "Diese Kälte."})
        self.assertEqual(rm.step_for(r, "ger")["text"], "Diese Kälte.")
        r = self.store._change(r, lambda x: x.update(captions={"eng": "Two lines\nof words."}))
        self.assertEqual(rm.step_for(r, "eng")["text"], "Two lines\nof words.")


NODE = shutil.which("node")
HELPERS = ("tagKey", "openTagAt", "UNCLOSED_RE", "unclosedTags", "tidyTags")


@unittest.skipUnless(NODE, "Node is not installed")
class PageHelpers(unittest.TestCase):
    """The page's helpers for typing a tag (voices.js), run as they are."""

    def run_js(self, body):
        with open(os.path.join(STUDIO, "web", "voices.js"), encoding="utf-8") as f:
            src = f.read()
        parts = []
        for name in HELPERS:
            m = re.search(r"^(?:const|function) " + name + r"\b.*?(?=^(?:const|function|//|let) )", src, re.S | re.M)
            self.assertIsNotNone(m, name)
            parts.append(m.group(0))
        code = "\n".join(parts) + "\nconsole.log(JSON.stringify((() => {" + body + "})()));"
        out = subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_typing_a_tag(self):
        r = self.run_js("""return [openTagAt('[raspy] [lo', 11, false), openTagAt('Hi [lo]', 6, false), openTagAt('Hi [lo]', 6, true),
          openTagAt('[a] b', 5, true), openTagAt('[', 1, false), openTagAt('x', 0, false), openTagAt('[a\\nb', 4, true)];""")
        self.assertEqual(r, [{"start": 8, "end": 11, "q": "lo"}, None, {"start": 3, "end": 7, "q": "lo"}, None,
                             {"start": 0, "end": 1, "q": ""}, None, None])

    def test_closing_forgotten_brackets(self):
        r = self.run_js("""return [unclosedTags('[thoughtful] [calm[ low pitch] The war'), tidyTags('[thoughtful] [calm[ low pitch] The war'),
          tidyTags('[hmm] [contemplating [inner voice[ raspy] [low tone] No..'), unclosedTags('[calm] fine [ok]'), tidyTags('[ raspy] go'),
          tagKey(' [ Low  Pitch] ')];""")
        self.assertEqual(r, [["[calm"], "[thoughtful] [calm] [low pitch] The war",
                             "[hmm] [contemplating] [inner voice] [raspy] [low tone] No..", [], "[raspy] go", "low pitch"])


if __name__ == "__main__":
    unittest.main()
