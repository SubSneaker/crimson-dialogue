"""The Help window's guides and the tour (web\\guides.js, web\\tour.js): what they quote and point at is on the page, what they
make exists, and the news is this version's. The guides themselves are walked through in the browser (e2e spec 24)."""
import glob
import json
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.dirname(HERE)
WEB = os.path.join(STUDIO, "web")
# quoted, but not a label: an example, something said
EXAMPLES = {"Defeat Bastier", "but only when Oongka is there, after that quest"}


def read(*p):
    with open(os.path.join(*p), encoding="utf-8") as f:
        return f.read()


def plain(s):
    return s.replace("\\'", "'").replace("’", "'")


class Guides(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = read(WEB, "guides.js")
        cls.tour = read(WEB, "tour.js")
        cls.steps = cls.src[cls.src.index("const GUIDES"):cls.src.index("const GUIDE_ORDER")]
        cls.tour_steps = cls.tour[cls.tour.index("const TOUR"):cls.tour.index("const tourSteps")]
        cls.defs = json.loads(read(STUDIO, "triggers.json"))
        cls.page = plain("".join(read(p) for p in glob.glob(os.path.join(WEB, "*.js")) if os.path.basename(p) not in ("guides.js", "tour.js"))
                         + read(STUDIO, "triggers.json"))
        cls.ids = re.findall(r"^  (\w+): \{$", cls.steps, re.M)

    def test_the_list(self):
        order = re.findall(r"'(\w+)'", re.search(r"const GUIDE_ORDER = \[(.*?)\]", self.src).group(1))
        self.assertEqual(sorted(order), sorted(self.ids))
        for part in re.split(r"^  \w+: \{$", self.steps, flags=re.M)[1:]:
            n = len(re.findall(r"\btitle: ", part)) - 1                 # (its own title is not a step)
            self.assertTrue(3 <= n <= 5, part[:80])
        for text in re.findall(r"text: '((?:[^'\\]|\\.)*)'", self.steps + self.tour_steps):
            self.assertLess(len(text), 330, text)                       # a card, not a page

    def test_what_they_quote_is_on_the_page(self):
        for q in set(re.findall("“([^”]+)”", self.steps + self.tour_steps)) - EXAMPLES:
            # two labels the page puts together itself
            k = plain(q).replace("What happens in the cutscene it follows", "'the cutscene'")
            k = re.sub(r"^While this can play, \w+ says nothing else from this rotation$", "nothing else from this rotation", k)
            self.assertIn(k, self.page, q)

    def test_what_they_point_at_is_on_the_page(self):
        for sel in set(re.findall(r"\[data-tour=([\w-]+)\]", self.steps + self.tour_steps)):
            self.assertIn(f'data-tour="{sel}"', self.page)

    def test_what_they_make_and_where_they_are_offered(self):
        kinds = {t["kind"] for t in self.defs["triggers"]}
        conds = {c["name"] for c in self.defs["conditions"]}
        made = re.findall(r"make: \{ name: '[^']+', kind: '(\w+)'(?:, once: true)?(?:, cond: '(\w+)')?", self.steps)
        self.assertGreaterEqual(len(made), 3)
        for kind, cond in made:
            self.assertIn(kind, kinds)
            self.assertTrue(not cond or cond in conds, cond)
        offered = dict(re.findall(r"(\w+): '(\w+)'", re.search(r"const GUIDE_OF_START = \{(.*?)\}", self.src).group(1)))
        self.assertLessEqual(set(offered), kinds)
        self.assertLessEqual(set(offered.values()), set(self.ids))
        self.assertEqual(offered["cutscene_ended"], "cutscene")

    def test_the_news_is_this_versions(self):
        news = self.src[self.src.index("const NEWS"):self.src.index("function openHelp")]
        version = re.search(r"version: '([\d.]+)'", news).group(1)
        self.assertEqual(version, re.search(r'^VERSION = "([\d.]+)"', read(STUDIO, "studio.py"), re.M).group(1),
                         "a new version needs its own news in web\\guides.js")
        self.assertLessEqual(set(re.findall(r"guide: '(\w+)'", news)), set(self.ids))


if __name__ == "__main__":
    unittest.main()
