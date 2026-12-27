"""The page (web\\): which parts it has, and the words it shows. The page itself is checked in a browser (see the
README); these tests catch a removed part, a word that is not everyday language, and any "not working yet" text."""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(os.path.dirname(HERE), "web")
SCRIPTS = ("app.js", "map.js", "heard.js", "rotations.js", "recordings.js", "voices.js", "branches.js", "expansion.js", "stage.js",
           "cuttools.js", "cutgame.js", "cutscenes.js", "guides.js", "tour.js")


def read(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as f:
        return f.read()


def visible_text(src):
    """What a person can read: the text of the Vue templates (between tags, without {{ }}), the title, placeholder and
    aria-label attributes, and the sentences passed to T(), toast() and the plain strings of the tour and help."""
    out = []
    for tpl in re.findall(r"template:\s*`(.*?)`", src, re.S):
        tpl = re.sub(r"\{\{.*?\}\}", " ", tpl, flags=re.S)
        out += re.findall(r">([^<>]+)<", tpl)
        out += re.findall(r'\s(?:title|placeholder|aria-label)="([^"]*)"', tpl)
    out += re.findall(r"T\('((?:[^'\\]|\\.)*)'\)", src)
    out += re.findall(r"toast\(\s*`((?:[^`\\]|\\.)*)`", src)
    out += re.findall(r"toast\(\s*'((?:[^'\\]|\\.)*)'", src)
    out += re.findall(r"\b(?:text|title):\s*'((?:[^'\\]|\\.)*)'", src)
    out += re.findall(r"^\s+\w+:\s*'((?:[^'\\]|\\.){40,})',?$", src, re.M)   # the help texts
    return " ".join(x.strip() for x in out if x.strip())


class Parts(unittest.TestCase):
    def test_tabs_and_scripts(self):
        html = read("index.html")
        order = [html.index("/" + s) for s in SCRIPTS]
        self.assertEqual(order, sorted(order))
        self.assertIn("/recordings.css", html)
        app = read("app.js")
        self.assertIn("const TABS = ['lines', 'conversations', 'rotations', 'map', 'packs', 'settings', 'cutscenes'];", app)
        self.assertIn(">Packs</button>", app)
        self.assertNotIn(">Custom lines</button>", app)
        # the tab's older names (in the browser's memory) open the Packs tab
        self.assertIn("if (S.tab === 'recordings' || S.tab === 'custom') S.tab = 'packs';", app)
        tour = read("tour.js")
        for want in ("app.component('PacksPage', PacksPage);", "app.component('LineUse', LineUse);"):
            self.assertIn(want, tour)

    def test_one_way_to_add_lines(self):
        app = read("app.js")
        # the separate "Add one of my recordings" button and its picker are gone; the line search has the source filter
        for gone in ("Add one of my recordings", "RecordingPicker", "recPicker", "pickRecording"):
            self.assertNotIn(gone, app)
        self.assertIn("tier: f.tier || 'all'", app)
        for label in ("'All'", "'Game'", "'Original'", "'Yours'"):
            self.assertIn(label, app)
        self.assertIn('class="chip custom"', app)
        # a recorded line makes its recording step; play buttons know both kinds
        self.assertIn("if (line.custom && line.step)", app)
        self.assertIn("if (line.custom) return playRecording(line);", app)
        self.assertIn("v-if=\"detail && detail.custom\"", app)

    def test_packs_page_parts(self):
        rec = read("recordings.js")
        for want in ("/api/packs/import", "/api/packs/import-folder", "/export", "Replace it", "Keep both", "Make my own copy",
                     "/move", "Install into the game", "Crimson Dialogue Lines", "Crimson Dialogue My Lines", "Translation service",
                     "class=\"switch\"", "groupname eyebrow\">Original Pack", "groupname eyebrow\">Yours",
                     "groupname eyebrow\">For every pack", "Add from a file"):
            self.assertIn(want, rec)
        # the picked pack shows everything in it, part by part with its count, each with its "new / add" action that
        # makes the thing inside this pack, and each thing links to where it is edited
        parts = [rec.index(f'data-tour="{k}"') for k in ("pack-convs", "pack-rots", "pack-lines", "pack-areas")]
        self.assertEqual(parts, sorted(parts))
        for want in ("Dialogues <span class=\"small\">{{ inPack.conversations.length }}",
                     "Rotations <span class=\"small\">{{ inPack.rotations.length }}",
                     "Custom lines <span class=\"small\">{{ lines.length }}",
                     "Drawn areas <Help k=\"area\" /><span class=\"small\">{{ inPack.areas.length }}",
                     "New dialogue</button>", "New rotation</button>", "Put the whole pack in a rotation…", "Draw a new area",
                     "'/api/conversations', { name: 'New dialogue', steps: [], pack: P.sel }",
                     "'/api/rotations', { name: 'New rotation', pack: P.sel }", "S.mapPack = P.sel",
                     "@click.prevent=\"openConversation(c.id)\"", "@click.prevent=\"openRotationTab(r.id)\"", "@click.prevent=\"openArea(a)\"",
                     "pack: P.sel });", "savePack({name:", "savePack({description:", "@click=\"delPack\""):
            self.assertIn(want, rec)
        # "How it fits together": lines, dialogues, rotations, packs, and the three ways a line plays
        self.assertIn("How it fits together", rec)
        names = [rec.index(f"name: '{k}'") for k in ("Line", "Dialogue", "Rotation", "Pack")]
        self.assertEqual(names, sorted(names))
        for want in ("Add it to a dialogue", "Make it a dialogue of its own", "Add it to a rotation"):
            self.assertIn(want, rec)
        # new drawn areas go into the pack they were drawn for
        self.assertIn("S.mapPack && packById(S.mapPack)", read("map.js"))
        for want in ("Saved on this PC only, protected by Windows. It is never put in the game folder or in shared files.",
                     "Your file was converted so the game can play it", "made as loud as the game's own voices"):
            self.assertIn(want, rec)

    def test_lone_lines_are_explained_where_they_live(self):
        """A line never plays on its own: each custom line (and the picked line on the Lines tab) says where it is used,
        or that it is not used yet, with the three ways to make it play."""
        app, rec = read("app.js"), read("recordings.js")
        self.assertIn("<b>Not used yet</b> — a line plays only inside a dialogue or a rotation.", app)
        self.assertIn("<span class=\"lu-lead\">Used {{ useText(u) }}:</span>", app)
        self.assertIn("<LineUse :line=\"lineRefOfRec(r)\" />", rec)
        self.assertEqual(app.count("<LineUse :line=\"ref_\" />"), 2)          # game lines and custom lines on the Lines tab
        for want in ("Add to a dialogue…</button>", "Make it a dialogue of its own</button>", "Add to a rotation…</button>"):
            self.assertIn(want, rec)
        for want in ("Add to dialogue</button>", "Add to a rotation…</button>", "Make it a dialogue of its own</button>"):
            self.assertIn(want, app)
        # the server's "used in" index comes with every change; a dialogue of its own is made by the server and opened
        self.assertIn("if (data.usage && data.usage.lineSteps) S.usage = data.usage;", app)
        self.assertIn("u.lineSteps?.[k]", app)
        self.assertIn("'/api/conversations/from-line'", app)
        self.assertIn("This dialogue plays only when you start it by hand until you pick when it starts. For a line now and then", app)

    def test_why_something_is_still_in_a_rotation(self):
        app, rot = read("app.js"), read("rotations.js")
        self.assertIn("(through the whole pack “{{ x.via }}”)", app)
        self.assertIn("is still in “${rname}”: the whole pack “${packName(pid)}” brings it in", app)
        self.assertIn("To take it out for good, take that pack out of the rotation, or move", app)
        self.assertIn("packThatBringsIn(rot.value, x.m)", rot)
        self.assertIn("packThatBringsIn(rotationById(r.id)", app)
        self.assertIn("const packLinesOnTheirOwn = (pid)", app)

    def test_pack_visible_everywhere(self):
        app, rot = read("app.js"), read("rotations.js")
        for src in (app, rot):
            self.assertIn("Group by pack", src)
            self.assertIn("<label for=", src[src.index(">Saved in<") - 200:src.index(">Saved in<")])
            self.assertNotIn("In the pack", src)
            self.assertIn("New pack…", src)
        self.assertIn("pack: newPack.value", app)
        self.assertIn("pack: newPack.value", rot)
        self.assertIn("rf.pack && packById(rf.pack) && !packById(rf.pack).readOnly ? rf.pack : S.defaultPack", rot)
        self.assertIn("lf.pack && packById(lf.pack) && !packById(lf.pack).readOnly ? lf.pack : S.defaultPack", app)
        # the Lines tab shows a custom line's pack and where it is used
        self.assertIn("{{ useOf(l).used ? 'used ' + useText(useOf(l)) : 'not used yet' }}", app)

    def test_settings_and_the_game(self):
        """How the game's own settings work with each dialogue and rotation, in words; where the game uses another
        value (changed in its menu, which wins), both are shown with a way back; and what plays next."""
        app = read("app.js")
        for want in ("How these work with each dialogue and rotation",
                     "A rotation, or a dialogue's own start, decides when its turn comes and what plays.",
                     "is the main switch", "a rotation's own wait comes on top", "then that turn is skipped",
                     "multiplies the chance of each dialogue and rotation", "turn a whole kind of start on or off",
                     "In the game: <b>{{ valueText(d, differs(d).v) }}</b>", "(changed in the game’s menu)",
                     "Use the web tool’s value</button>", "sendToGame('set_setting', { name: d.name, value: S.defaults[d.name] }",
                     "S.game.pluginSettings", "Kinds of start switched off in the game's menu"):
            self.assertIn(want, app)
        # "Coming up" in the game panel: only when the plugin reports it
        self.assertIn("<h3>Coming up</h3>", app)
        self.assertIn('v-if="g.connected && ((g.comingUp && g.comingUp.length) || g.heldBack)"', app)

    def test_time_of_day_and_weather(self):
        """Web tool 0.5.2: the pickers (weather and part-of-day toggles, a window on the game's clock with two times and
        a midnight hint), the rule in words, the condition groups, the game panel, and "Dry" explained once."""
        app, rot, tour = read("app.js"), read("rotations.js"), read("tour.js")
        for want in ("const ChoiceChips = {", "const TimeWindow = {", "<ChoiceChips v-else-if=\"def.type==='choices'\"",
                     "<TimeWindow v-else-if=\"def.type==='timewindow'\"", "inputmode=\"numeric\" maxlength=\"5\" placeholder=\"19:00\"",
                     "return `From ${f}, past midnight, until ${t}.`;", "'The same time twice: the whole day.'",
                     "Fill in a part of the day:",
                     "'When the weather turns to ' + orList(", "'When ' + orList(t.phases.map(k => phaseLabel(k).toLowerCase())) + ' begins'",
                     "const PHASE_AT = { dawn: 'at dawn', day: 'during the day', dusk: 'at dusk', night: 'at night' };",
                     "rainy: 'it rains'", "out.push('unless ' + orList(", "if (tw.length) s += (only.length ? ', and only ' : ', only ') + andList(tw);",
                     "(past midnight)", "condGroupsOf(addable.value)", "<optgroup v-for=\"g in addableGroups\"",
                     "<span>Time of day <Help k=\"daytime\" /></span>", "<span>Weather <Help k=\"weather\" /></span>",
                     "Held back right now: {{ g.heldBack }}.", "'not known right now'"):
            self.assertIn(want, app)
        for want in ("condEmpty(cd)", "condGroupsOf(addable.value)", "<optgroup v-for=\"g in addableGroups\"", "LIST_FIELDS.includes(fd.type)"):
            self.assertIn(want, rot)
        # what "Dry" means is said once (in its "?"), not under every weather picker
        text = " ".join(visible_text(read(n)) for n in SCRIPTS)
        self.assertEqual(text.count("“Dry” means no rain or snow is falling"), 1)
        for want in ("  weather: 'The weather in the game is a set of kinds", "  daytime: 'The game’s own clock, not your computer’s.",
                     "the place, the time of day, the weather."):          # (the tour, in a few words)
            self.assertIn(want, tour)

    def test_body_temperature(self):
        """Web tool 0.6.3: the stage toggles (through the same ChoiceChips as the weather), the start and the conditions
        in words, a rotation's sentence, a member's "Only when…", the game panel row (only when the plugin reports it),
        and the one line of help said once, in its "?"."""
        app, rot, tour = read("app.js"), read("rotations.js"), read("tour.js")
        for want in ("const tempLabel = (k) => S.info?.temperatureStages?.find(o => o.value === k)?.label || k;",
                     "'When the body temperature reaches ' + tempWords(t.temperature) : 'When the body temperature changes'",
                     "out.push('when the body temperature is ' + tempWords(w.temperatureIs));",
                     "out.push('unless the body temperature is ' + tempWords(w.temperatureIsNot));",
                     "['weather_change', 'day_phase', 'temperature_change'].includes(t.kind)",
                     "const CHOICE_HELP = { weatherKinds: 'weather', dayPhases: 'daytime', temperatureStages: 'temperature' };",
                     "<Help v-if=\"def.optionsFrom\" :k=\"CHOICE_HELP[def.optionsFrom] || 'daytime'\" />",
                     "<template v-if=\"g.now.temperature !== undefined\"><span>Body temperature <Help k=\"temperature\" /></span>",
                     "function temperatureText(t) {", "the weather, the body temperature, a place, a fight or a flag"):
            self.assertIn(want, app)
        for want in ("onlyParts(w).concat(timeWeatherParts(w))", "only when freezing", "the weather, the body temperature, a place or a fight"):
            self.assertIn(want, rot)
        self.assertIn("  temperature: 'The body temperature of the character you are playing, in the game’s 7 stages", tour)
        # what the stages do is said once (in the "?"), not under every picker
        text = " ".join(visible_text(read(n)) for n in SCRIPTS)
        for once in ("Cold and hot make stamina drain faster; freezing, overheating, frozen solid and on fire also hurt.",
                     "Clothes, food and potions are already counted by the game.",
                     "An ice attack can freeze the character even in a warm place."):
            self.assertEqual(text.count(once), 1, once)

    def test_game_paused(self):
        """Plugin 0.7.6 (CONTRACT.md 6e): the game panel says whether the plugin holds - the game paused or in a menu, and
        from 0.7.7 the game's own talk (only when the plugin reports it) -, which dialogue is playing and how far (being
        said, next, waiting for the game), and the one help text says what the plugin does then."""
        app, tour = read("app.js"), read("tour.js")
        for want in ("<template v-if=\"g.now.hold !== undefined\"><span>Holding (game paused or talking) <Help k=\"hold\" /></span>",
                     "function holdText(h) {", "return h.holding ? `yes: ${h.why}${t}` : 'no';",
                     "<template v-if=\"g.state && g.state.playing !== undefined\"><span>{{ g.state.playing && "
                     "g.state.playing.tryingToStart ? 'Trying to start' : 'Dialogue playing' }}</span>",
                     "if (p.state === 'onHold') return `${p.name}: waiting at ${at} until the game goes on (${p.holdWhy})`;",
                     "if (p.state === 'saying') return `${p.name}: the game is saying ${at}`;",
                     "and a dialogue in progress waits for its next line until the game goes on"):
            self.assertIn(want, app)
        self.assertIn("  hold: 'While the game is paused, in a menu, on the map or loading, the plugin waits with it:", tour)
        self.assertIn("Each next line also waits until the game has finished the one before.", tour)
        self.assertIn("The same happens while the game talks itself: a cutscene,", tour)
        self.assertIn("a line the scene cut short is said again. Chatter of passers-by holds nothing.", tour)

    def test_voices_made_with_elevenlabs(self):
        """Web tool 0.6.0: the Voices part of the Packs tab (account, character voices, making a voice, the voices and the
        Voice Library, history), the voice panel of one line, the missing voices of a dialogue or a pack, and a
        line that is only written so far; every call that spends or touches the key carries the studio's own header."""
        html, app, rec, vo, tour = read("index.html"), read("app.js"), read("recordings.js"), read("voices.js"), read("tour.js")
        self.assertIn("/voices.css", html)
        self.assertIn("'X-CDBanter-Studio': '1'", app)
        for want in ("const VoiceHub = {", "const VoiceGen = {", "const VoiceDrawer = {", "const MissingVoices = {",
                     "const WriteLineDialog = {", "const VoicePickDialog = {", "'/api/voice/generate'", "'/api/voice/key'",
                     "'/api/voice/missing'", "'/api/voice/history/import'", "'/api/voice/library/add'", "'/api/voice/characters'",
                     "/new-line`", "/use`", "previousRequestIds", "Speaker boost", "Style exaggeration", "Reset values",
                     "Another take", "Audio tags", "'Creative'", "'Natural'", "'Robust'", "Voice Library", "Character voices",
                     "Open the key page on elevenlabs.io", "What the key must allow", "Disconnect", "Make the missing voices",
                     "Use this take", "Use a sound file…", "Write a line"):
            self.assertIn(want, vo, want)
        for want in ("VoiceHub", "VoiceDrawer", "MissingVoices", "WriteLineDialog", "VoicePickDialog"):
            self.assertIn(want, tour)
        for want in ("<VoiceDrawer v-if=\"S.voiceLine\" />", "<MissingVoices v-if=\"S.voiceMissing\" />",
                     "<WriteLineDialog v-if=\"S.writeLine\" />", "<VoicePickDialog />", "Write a line</button>",
                     "Make the missing voices…</button>", "if (r.noSound) return 'No voice yet:"):
            self.assertIn(want, app)
        for want in ("Voices (ElevenLabs)", "<VoiceHub :start=\"P.vtab\" />", "Or write a line", "'/api/recordings/write'",
                     "Make its voice…</button>", "Make the missing voices ({{ nSilent }})", "`/api/recordings/${r.id}/sound?name=`"):
            self.assertIn(want, rec)
        self.assertIn("  tags: 'Audio tags are short directions in square brackets", tour)
        self.assertIn("  credits: 'ElevenLabs counts what you make in credits", tour)

    def test_your_own_audio_tags_first(self):
        """Web tool 0.6.5: the Audio tags row shows the owner's own tags (top 12, "N more"), then the starters to try; every
        box where words to speak are written offers the tags when [ is typed; the lists follow each new take; flag names
        are offered most used first."""
        vo, rec, tour, app, css = read("voices.js"), read("recordings.js"), read("tour.js"), read("app.js"), read("voices.css")
        for want in ("const TagRow = {", "const TagText = {", "'/api/voice/tags'", "Others to try", "more + ' more'",
                     "Enter or Tab puts it in · Esc closes", "<Teleport to=\"body\">", "e.stopPropagation()",
                     "<TagText ref=\"box\" class=\"vg-text\"", "<TagRow v-if=\"model && model.tags\"",
                     "<TagText ref=\"box\" class=\"vwrite-text\"", "setTags(d.tags)", "Close the tags", "spokenText(p.line)"):
            self.assertIn(want, vo, want)
        self.assertEqual(vo.count("setTags(d.tags)"), 2)          # the voice panel and "Make the missing voices"
        self.assertIn("<TagText rows=\"2\" v-model=\"P.write\" :speaker=\"P.pick.speaker\"", rec)
        self.assertIn("if (rec.voiceText) vTags();", rec)
        self.assertIn("TagText, TagRow })) app.component(name, c);", tour)
        self.assertIn("type [ in the text to pick one", tour)
        self.assertIn("n.get(b) - n.get(a)", app)                  # flags: the most used first
        for want in (".vtag.mine", ".vtag.starter", ".tagac {", "position: fixed"):
            self.assertIn(want, css, want)

    def test_rotations_take_anything(self):
        rot = read("rotations.js")
        for want in ("A line", "A whole pack", "Dialogues", "/members", "brings in", "Make my own copy", "Act as if its moment came"):
            self.assertIn(want, rot)
        app = read("app.js")
        # web tool 0.8.0 (CONTRACT.md 6l): its part in each rotation, from its own start, said live in its editor
        self.assertIn("; how it plays there:</span>", app)
        self.assertIn('<p class="plain inrot-role" v-for="x in roles" :key="x.id" :data-role="x.role">{{ roleSentence(draft, x, draft.trigger) }}</p>', app)
        self.assertIn("Its start below decides how it plays in a rotation", app)
        self.assertNotIn("kept for when it leaves the rotation", app)
        self.assertIn("author", app.lower())


class Wording(unittest.TestCase):
    def test_everyday_words(self):
        text = " ".join(visible_text(read(n)) for n in SCRIPTS)
        self.assertGreater(len(text), 5000)
        for bad in ("wem", "codec", "PCM", "LUFS", "dBFS", "bitrate", "sample rate", "DPAPI", "API", "JSON", "tier",
                    "trigger", "Pretend", "Abyss"):
            # (a file name such as "story.json" is fine: it is what the person looks for on disk)
            self.assertNotRegex(text, r"(?i)(?<![.\w])" + re.escape(bad) + r"\b", bad)

    def test_one_vocabulary(self):
        """line, game line, custom line, dialogue, rotation, pack, drawn area: one word for each thing, everywhere.
        "Record" and "upload" are actions, never the name of the thing; the old tab name is gone. A one-line dialogue is
        not called a "remark" ("everyday remark" is a kind of game line), and "conversation" is gone (the in-game menu's
        page is called "Dialogues" too since plugin 0.7.3)."""
        text = " ".join(visible_text(read(n)) for n in SCRIPTS).replace("CDBanter Recordings", "")
        self.assertNotRegex(text, r"(?i)\brecord(ed|ing|ings)\b")
        self.assertNotRegex(text, r"(?i)custom lines tab|in custom lines\b|\bYour areas\b|\bsingle remark\b")
        self.assertNotRegex(re.sub(r"(?i)\beveryday remarks?\b", "", text), r"(?i)\bremarks?\b")
        self.assertNotRegex(text, r"(?i)\bconversations?\b")
        # one sentence that says what each thing is, where it first matters
        defs = {"app.js": ("A <b>line</b> <Help k=\"line\" /> is one sentence one character says",
                           "A <b>dialogue</b> is one or more lines in order, plus when it plays."),
                "rotations.js": ("A <b>rotation</b> is one shared rule under which dialogues, single lines and whole packs take turns",),
                "recordings.js": ("A <b>pack</b> is where things are saved: custom lines, dialogues, rotations and drawn areas.",)}
        for name, wants in defs.items():
            src = read(name)
            for want in wants:
                self.assertIn(want, src)
            self.assertIn('class="pagedef"', src)
        self.assertIn("line: 'A line is one sentence one character says.", read("tour.js"))

    def test_no_hold_back_text(self):
        """The petting warning follows the capabilities reported by the game."""
        text = " ".join(visible_text(read(n)) for n in SCRIPTS)
        for bad in (r"not working (in the game )?yet", r"newer plugin", r"older version", r"has not been started with the plugin",
                    r"cannot tell what the plugin can do", r"not in this plugin version", r"cannot (say|do|play)[^.]* yet",
                    r"\(yet\)", r"for safety", r"until the plugin"):
            self.assertNotRegex(text, r"(?i)" + bad, bad)
        app = read("app.js")
        self.assertIn("Petting support is unconfirmed", app)
        self.assertIn("!gameKnown()?.includes(word)", app)
        self.assertNotIn("The game has not been started with the plugin yet", app)

    def test_summary_says_no_fight_once(self):
        app = read("app.js")
        self.assertIn("!only.includes('no fight is on')", app)
        self.assertIn("cd.name === 'combat'", app)

    def test_tour_points_at_what_is_there(self):
        tour = read("tour.js")
        self.assertNotIn("tab: 'custom'", tour)
        self.assertIn("[data-tour=members]", tour)
        self.assertIn(".filters | .filters-toggle", tour)
        # it teaches the model in order: lines (game and custom), dialogues, rotations, packs, drawn areas on the
        # map, the game panel, the menu in the game
        steps = re.findall(r"^\s+\{ (?:tab: '(\w+)'.*?)?title: '((?:[^'\\]|\\.)*)'", tour[tour.index("const TOUR"):tour.index("function startTour")], re.M)
        tabs = [t for t, _ in steps if t]
        order = []
        for t, title in steps:
            k = "game" if "game panel" in title else "menu" if "END key" in title else t
            if k and (not order or order[-1] != k):
                order.append(k)
        self.assertEqual(order, ["lines", "conversations", "rotations", "packs", "map", "cutscenes", "game", "menu"])
        self.assertIn("packs", tabs)
        for sel in ("[data-tour=fit]", "[data-tour=install]", "[data-tour=voices]", ".browser .detail"):
            self.assertIn(sel, tour)
        self.assertIn("[data-tour=tour-button]", tour)          # it ends at Help, where the guides are (test_guides.py)
        # a part taller than the window is pointed at by its top, with the card under it
        self.assertIn("hole.height = Math.max(48, vh - ch - 28 - hole.top);", tour)


if __name__ == "__main__":
    unittest.main()
