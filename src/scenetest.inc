// Offline checks of the scenes of the game (scene.inc, plugin 0.5.0): included by selftest.inc; RunSceneChecks runs in the
// stand-in world from RunAutoChecks. The stand-in scenes are laid out the way the running game's were read (re\inv\scene\FINDINGS.md).

namespace scenetest
{
    struct Stage
    {
        alignas(16) uint64_t rec[8];
        alignas(16) uint8_t obj[0x140];
        alignas(16) uint8_t def[0x400];
        char name[100];
    };
    static Stage stage[4];
    alignas(16) static uint64_t recs[4];

    // Scene i: its handle, the file's name, the box of its people around x, z (2 m each way) and the large box around it.
    static void Put(int i, uint64_t handle, const char* name, float x, float z, float around, uint32_t defAt = 0x50, uint32_t nameAt = 0x1B8)
    {
        Stage& t = stage[i];
        memset(&t, 0, sizeof(t));
        strcpy_s(t.name, name);
        t.rec[g_sense.stageMapHandle / 8] = handle;
        t.rec[g_sense.stageMapObj / 8] = (uint64_t)t.obj;
        *(uint64_t*)(t.obj + defAt) = (uint64_t)t.def;
        *(uint64_t*)(t.def + nameAt) = (uint64_t)t.name;
        const float b[15] = {x, 20, z, x - 2, 18, z - 2, x + 2, 22, z + 2, x - around, -500, z - around, x + around, 500, z + around};
        memcpy(t.obj + 0xD4, b, sizeof(b));
        recs[i] = (uint64_t)t.rec;
    }

    static void Listed(int n)
    {
        *(uint32_t*)(holdtest::stageMgr + g_sense.stageMapCount) = (uint32_t)n;
        *(uint64_t*)(holdtest::stageMgr + g_sense.stageMapRecs) = (uint64_t)recs;
    }

    static void Has(uint64_t handle) { *(uint64_t*)(holdtest::stageMgr + g_sense.stageExclA) = handle; }
    static const char* const kBea = "cd_seq_quest_bloodcoronation_3350_dlc";
    static const char* const kPrison = "cd_seq_quest_bloodcoronation_1500";
}

// The part of a scene you walk through, as on the running game of 2026-12-23: the fight, Naira's talk (a cutscene) that ends with
// "Be careful.", then the scene still keeps the talking to itself while you leave the castle.
static void RunSceneWalkChecks()
{
    using namespace autotest;
    using namespace scenetest;
    using heardtest::Says;
    using heardtest::Heard;
    Log("self-test part 3zh: more to say in the part of a scene you walk through (plugin 0.5.0)");
    const uint64_t scene = 0x520;
    uint64_t& floor = *(uint64_t*)((uint8_t*)mockline::manager + 0x98);
    const char* const careful = "unique_nairah_bloodcoronation_3350_dlc_npc_01_00031";
    const std::string in = std::string("\"when\":{\"duringScenes\":[\"") + kBea + "\"]}";
    const std::string minute = "\"trigger\":{\"kind\":\"interval\",\"minMinutes\":1,\"maxMinutes\":1}";
    auto talk = [&]() {                                    // Naira's cutscene and its last line
        holdtest::Cutscene(scene);
        Steps(8, 1000);
        Says(3, careful, "Be careful.", 3.0f, 0);
        Steps(4, 500);
    };
    auto walk = [&]() {                                    // it ends, and you walk
        holdtest::Cutscene(0);
        mockline::ListClear();
        heardtest::Screen(layout::kStyleNone);
    };
    auto enter = [&](const std::string& convs) {
        Has(0);
        floor = 0;
        mockline::onlyScene = 0;
        heardtest::Fresh(convs);
        floor = 0;
        SceneReset();
        Put(0, scene, kBea, 110.0f, -55.0f, 260.0f);
        Listed(1);
        Has(scene);
        mockline::onlyScene = scene;
        Step(250);
    };

    enter(Conv("after", "Kliff", Heard("\"lines\":[\"bloodcoronation_3350_dlc_npc_01_00031\"]").c_str()) + "," + Conv("bark", "Kliff", (minute + ",\"priority\":50").c_str()));
    talk();
    const bool heldIn = g_hold.talk == TalkCutscene && !Said("after") && heardtest::WaitsFor("after") == 1;
    walk();
    Step(250);
    const bool notAtOnce = !Said("after");
    Steps(6, 1000);
    const bool said = Said("after") == 1 && mockline::shown.back().scene == scene;
    Check(heldIn && notAtOnce && said, "an answer to the last line of the scene's cutscene is said a moment after it, while you walk, as part of the scene");
    Steps(90, 1000);
    Check(g_hold.talk == TalkExclusiveScene && !Said("bark"), "then the scene has the talking to itself again: nothing else plays in it");

    // the game paused right after the talk: the answer is not lost
    enter(Conv("after", "Kliff", Heard("\"voices\":[\"unique_nairah\"]").c_str()));
    talk();
    walk();
    mockline::SetPaused(true);
    Steps(60, 1000);
    const bool pausedSilent = !Said("after");
    mockline::SetPaused(false);
    Steps(8, 1000);
    Check(pausedSilent && Said("after") == 1, "pausing the game for a minute right after the talk does not lose the answer; 'anything she says' counts too");
    heardtest::Quiet();

    // dialogues made for the scene, and others that are not
    enter(Conv("own", "Kliff", (minute + "," + in).c_str()) + "," + Conv("bark", "Kliff", (minute + ",\"priority\":50").c_str()));
    talk();
    walk();
    Steps(100, 1000);
    Check(Said("own") >= 1 && !Said("bark"), "a dialogue that names the scene plays while you walk in it; one that does not waits, even with a higher priority");
    Finish();
    heardtest::Screen(0);                                  // someone of the scene talks again
    *(uint32_t*)((uint8_t*)mockline::manager + layout::kMgrSpeaker) = 0xB0101DE4;
    Steps(3, 1000);
    const bool storyHolds = g_hold.talk != TalkNone;
    heardtest::Screen(layout::kStyleNone);
    *(uint32_t*)((uint8_t*)mockline::manager + layout::kMgrSpeaker) = 0;
    Step(250);
    const bool gapHolds = g_hold.talk == TalkExclusiveScene;
    Steps(3, 1000);
    Check(storyHolds && gapHolds && !g_hold.talk, "someone of the scene talking still holds, and so does the short gap before their next line");
    Has(0);
    Listed(0);
    mockline::onlyScene = 0;
    floor = 0;
    Steps(80, 1000);
    Check(Said("bark") >= 1, "once the scene is over the others play again");
    heardtest::Quiet();
    HearReset();
    SceneReset();
}

// When a cutscene of the story ends (CONTRACT.md 6u): the same scene, played through as in the game.
static void RunCutsceneEndChecks()
{
    using namespace autotest;
    using namespace scenetest;
    using heardtest::Says;
    using heardtest::WaitsFor;
    Log("self-test part 3zi: when a cutscene of the story ends (plugin 0.5.0)");
    const uint64_t scene = 0x520;
    uint64_t& floor = *(uint64_t*)((uint8_t*)mockline::manager + 0x98);
    const char* const damiane = "unique_nairah_bloodcoronation_3350_npc_01_00022";        // the last line of the 1st
    const char* const careful = "unique_nairah_bloodcoronation_3350_dlc_npc_01_00031";    // the last line of the 2nd
    auto ends = [](const std::string& keys) { return "\"trigger\":{\"kind\":\"cutscene_ended\"" + (keys == "-" ? std::string() : ",\"cutscenes\":[" + keys + "]") + "}"; };
    auto key = [](const char* scene, int n) { return "\"" + std::string(scene) + (n ? "#" + std::to_string(n) : std::string()) + "\""; };
    auto one = [&](const char* id, const std::string& keys, const char* more = "") { return Conv(id, "Kliff", (ends(keys) + more).c_str()); };
    auto put = [&](const char* name) {
        Put(0, scene, name, 110.0f, -55.0f, 260.0f);
        Listed(1);
        Has(scene);
        mockline::onlyScene = scene;
    };
    auto enter = [&](const std::string& convs, const char* name, const std::string& more = "") {
        holdtest::Cutscene(0);
        Has(0);
        floor = 0;
        mockline::onlyScene = 0;
        heardtest::Fresh(convs, more);
        floor = 0;
        SceneReset();
        put(name);
        Step(250);
    };
    auto cut = [&](const char* line, const char* text) {   // one cutscene, with a line or silent
        holdtest::Cutscene(scene);
        Steps(8, 1000);
        if (line) Says(3, line, text, 2.0f, 0);
        Steps(4, 500);
        holdtest::Cutscene(0);
        mockline::ListClear();
        heardtest::Screen(layout::kStyleNone);
    };
    auto waits = [&](const char* ids) {                    // which of the dialogues wait now, as "c1 any"
        std::string t;
        for (const Waiting& w : g_dir.waiting) t += (t.empty() ? "" : " ") + w.id;
        if (t != ids) Log("self-test: waiting are '%s', expected '%s'", t.c_str(), ids);
        return t == ids;
    };
    auto newest = [&]() {
        Guard lk(g_lock);
        return g_cutSeen.empty() ? std::string() : g_cutSeen[0].key;
    };
    auto fight = [&]() {
        mock::SetFight(1, true);
        Steps(6, 1000);
        mock::SetFight(1, false);
        Steps(3, 1000);
    };

    {
        const int bea = SceneFind(kBea);
        int count = 0, bad = 0, scenes = 0;
        const SceneCut* c = CutsOf(bea, &count);
        for (size_t i = 0; i < _countof(kSceneCuts); ++i)
        {
            const SceneCut& x = kSceneCuts[i];
            const bool first = !i || kSceneCuts[i - 1].scene != x.scene;
            if (x.scene >= kSceneCount || (i && kSceneCuts[i - 1].scene > x.scene) || x.which != (first ? 1 : kSceneCuts[i - 1].which + 1) || x.first + x.lines > (int)_countof(kCutLines)) ++bad;
            scenes += first;
        }
        Check(!bad && scenes > 200 && count == 2 && !c[0].afterFight && c[1].afterFight && CutOfLine(c, count, damiane) == 1 && CutOfLine(c, count, careful) == 2 &&
                  !CutOfLine(c, count, "unique_nairah_bloodcoronation_3350_dlc_npc_01_99999") && visionetest::HasWord("trigger:cutscene_ended"),
              "the plugin's table of cutscenes is in order, a line tells which cutscene it belongs to, and the web tool is told the start can be used");
    }

    // ---- the scene as it was played: the 1st cutscene, the fight, Naira's cutscene, the walk out of the castle
    const std::string all = one("first", key(kBea, 1)) + "," + one("second", key(kBea, 2)) + "," + one("scene", key(kBea, 0)) + "," + one("any", "-") + "," + one("other", key(kPrison, 0)) + "," +
                            one("bad", "\"Bad Name\",\"cd_seq#0\",\"cd_seq#x\",\"cd_seq#\",\"cd_seq#123\",7");
    enter(all, kBea);
    {
        const Conversation* b = FindConv(g_dir, "bad");
        const Conversation* two = FindConv(g_dir, "second");
        Check(b && b->rule.cutsAsked && b->rule.cutscenes.empty() && two && two->rule.trig == TrigCutscene && two->rule.cutscenes.size() == 1 &&
                  StartWords(*two) == "After the 2nd cutscene of 'Discover Beatrice Azerian's Corpse' (it plays right after, ahead of the usual gap)" &&
                  StartWords(*FindConv(g_dir, "any")) == "After any cutscene of the story (it plays right after, ahead of the usual gap)",
              ("the start is read, impossible names are left out, and the menu says it in words: '" + (two ? StartWords(*two) : std::string()) + "'").c_str());
    }
    holdtest::Cutscene(scene);
    Steps(8, 1000);
    Says(3, damiane, "Damiane!", 2.0f, 0);
    Steps(4, 500);
    const bool during = waits("");
    holdtest::Cutscene(0);                                 // a change of shot: a moment without the handle
    Step(250);
    holdtest::Cutscene(scene);
    Steps(4, 250);
    const bool shot = waits("") && newest().empty();
    holdtest::Cutscene(0);
    mockline::ListClear();
    heardtest::Screen(layout::kStyleNone);
    Steps(3, 250);
    Check(during && shot && newest() == std::string(kBea) + "#1", "nothing starts during a cutscene or at a change of shot in it; half a second after it is gone it is over, and what was said tells which one it was");
    Check(!WaitsFor("second") && !WaitsFor("other") && !WaitsFor("bad") && WaitsFor("first") && WaitsFor("scene") && WaitsFor("any"),
          "the 1st cutscene starts the dialogues for it, for any cutscene of the scene and for any cutscene, and no other");
    enter(all, kBea);
    cut(careful, "Be careful.");                           // seen from the 2nd on (a save loaded in the fight)
    Steps(3, 250);
    Check(newest() == std::string(kBea) + "#2" && !WaitsFor("first") && WaitsFor("second") && WaitsFor("scene") && WaitsFor("any"),
          "Naira's cutscene is known as the 2nd by its lines, even when the 1st was not seen");
    {
        const std::string st = visionetest::State();
        Check(st.find("\"cutscenesSeen\":[{\"key\":\"" + std::string(kBea) + "#2\",\"ms\":") != std::string::npos, "the web tool is told which cutscene ended last");
    }

    // ---- it plays while you walk in the scene, which keeps the talking to itself; what is not meant for it waits
    enter(one("after", key(kBea, 2)) + "," + Conv("bark", "Kliff", "\"trigger\":{\"kind\":\"interval\",\"minMinutes\":1,\"maxMinutes\":1},\"priority\":50"), kBea);
    cut(careful, "Be careful.");
    Steps(8, 1000);
    const bool plays = Said("after") == 1 && mockline::shown.back().scene == scene;
    Steps(90, 1000);
    Check(plays && !Said("bark") && Said("after") == 1, "it is said a moment after the cutscene, once, while you walk in the scene; other dialogues still wait for the scene to end");

    // ---- in a rotation for any cutscene: the dialogue for one cutscene goes ahead at that one, the others take turns at the rest
    enter(Conv("own", "Kliff", ("\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_cut\",\"rotationRole\":\"particular\",\"ownStart\":{\"kind\":\"cutscene_ended\",\"cutscenes\":[" +
                                key(kBea, 2) + "]}").c_str()) +
              "," + Conv("turn", "Kliff", "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_cut\""),
          kBea, ",\"rotations\":[" + roletest::Rot("r_cut", "After cutscenes", "{\"kind\":\"cutscene_ended\",\"cutscenes\":[]}") + "]");
    cut(damiane, "Damiane!");
    Steps(10, 1000);
    const bool turn1 = Said("turn") == 1 && !Said("own");
    cut(careful, "Be careful.");
    Steps(10, 1000);
    Check(turn1 && Said("turn") == 1 && Said("own") == 1, "in a rotation for any cutscene a dialogue of its own cutscene plays at that one, and the others take turns at the rest");

    // ---- silent or skipped: by the order, and after a fight the one that follows a fight
    enter(all, kBea);
    cut(nullptr, nullptr);
    Steps(3, 250);
    const std::string s1 = newest();
    Steps(40, 1000);
    cut(nullptr, nullptr);
    Steps(3, 250);
    const std::string s2 = newest();
    enter(all, kBea);
    fight();
    cut(nullptr, nullptr);
    Steps(3, 250);
    const std::string s3 = newest();
    Check(s1 == std::string(kBea) + "#1" && s2 == std::string(kBea) + "#2" && s3 == std::string(kBea) + "#2",
          "a silent or skipped cutscene is told by the order, and after a fight in the scene it is the next one that follows a fight");
    enter(all, "cd_boss_titan_9999_new");
    cut(nullptr, nullptr);
    Steps(3, 250);
    const std::string t1 = newest();
    fight();
    cut(nullptr, nullptr);
    Steps(3, 250);
    const std::string t2 = newest();
    Check(t1 == "cd_boss_titan_9999_new#1" && t2 == "cd_boss_titan_9999_new#3", ("also in a scene with five: '" + t1 + "', a fight, then '" + t2 + "'").c_str());

    // ---- a scene with one cutscene; one that is not of the story
    enter(one("air", key("cd_boss_airplane_9000", 0)) + "," + one("any", "-"), "cd_boss_airplane_9000");
    cut(nullptr, nullptr);
    Steps(3, 250);
    const bool single = newest() == "cd_boss_airplane_9000" && WaitsFor("air") == 1 && WaitsFor("any") == 1;
    enter(one("any", "-"), "cd_seq_contents_weather_sunny_001");
    cut(nullptr, nullptr);
    Steps(20, 1000);
    Check(single && newest().empty() && !Said("any"), "a scene's only cutscene has no number; a film that is no scene of the story starts nothing");

    // ---- a loading screen right after it, or while it plays
    enter(one("after", key(kBea, 2)), kBea);
    cut(careful, "Be careful.");
    Steps(3, 250);
    mock::worldSlot = 0;
    Steps(25, 1000);
    const bool notThere = !Said("after");
    mock::worldSlot = (uint64_t)mock::world;
    Steps(15, 1000);
    const bool afterLoad = Said("after") == 1;
    enter(one("after", key(kBea, 2)), kBea);
    holdtest::Cutscene(scene);
    Steps(8, 1000);
    Says(3, careful, "Be careful.", 2.0f, 0);
    Steps(4, 500);
    mock::worldSlot = 0;
    Steps(10, 1000);
    holdtest::Cutscene(0);
    mockline::ListClear();
    heardtest::Screen(layout::kStyleNone);
    Has(0);
    Listed(0);
    mockline::onlyScene = 0;
    floor = 0;
    mock::worldSlot = (uint64_t)mock::world;
    Steps(15, 1000);
    Check(notThere && afterLoad && Said("after") == 1, "a loading screen right after the cutscene, or one that the cutscene ends in, does not lose it");
    enter(one("after", key(kBea, 2)), kBea);
    holdtest::Cutscene(scene);
    Steps(8, 1000);
    Says(3, careful, "Be careful.", 2.0f, 0);
    Steps(4, 500);
    mock::worldSlot = 0;
    Steps(70, 1000);
    holdtest::Cutscene(0);
    mockline::ListClear();
    heardtest::Screen(layout::kStyleNone);
    mock::worldSlot = (uint64_t)mock::world;
    Steps(20, 1000);
    Check(!Said("after"), "away for more than a minute (the title screen, another save), it is forgotten");

    // ---- no quiet moment: a pause does not count, a minute of play does
    enter(one("after", key(kBea, 2)), kBea);
    cut(careful, "Be careful.");
    Steps(3, 250);
    mockline::SetPaused(true);
    Steps(90, 1000);
    const bool keptPaused = WaitsFor("after") == 1;
    mockline::SetPaused(false);
    Steps(10, 1000);
    const bool afterPause = Said("after") == 1;
    enter(one("after", key(kBea, 2)), kBea);
    cut(careful, "Be careful.");
    auto chatter = [&](int seconds) {                      // people around you talk without a break
        for (int i = 0; i < seconds; ++i)
        {
            if (i % 4 == 0) Says(3, "unique_x_street", "Fresh fish!", 4.5f);
            Step(1000);
        }
    };
    chatter(48);
    const bool waitsForQuiet = WaitsFor("after") == 1 && !Said("after");
    chatter(24);
    const bool dropped = !WaitsFor("after") && !Said("after");
    mockline::ListClear();
    heardtest::Screen(layout::kStyleNone);
    Steps(20, 1000);
    Check(keptPaused && afterPause && waitsForQuiet && dropped && !Said("after"),
          "a paused game does not use up its time; a minute of play without a quiet moment does");

    holdtest::Cutscene(0);
    Has(0);
    Listed(0);
    mockline::onlyScene = 0;
    floor = 0;
    heardtest::Quiet();
    HearReset();
    SceneReset();
}

static void RunSceneChecks()
{
    using namespace autotest;
    using namespace scenetest;
    using visionetest::Now;
    Log("self-test part 3zg: only during these scenes of the game (plugin 0.5.0)");
    int unsorted = 0, odd = 0;
    for (size_t i = 0; i < kSceneCount; ++i)
    {
        if (i && strcmp(kScenes[i - 1].scene, kScenes[i].scene) >= 0) ++unsorted;
        if (!SceneNameOk(kScenes[i].scene) || !*kScenes[i].name || SceneFind(kScenes[i].scene) != (int)i) ++odd;
    }
    Check(kSceneCount > 1000 && !unsorted && !odd && SceneFind(kBea) >= 0 && SceneFind(kPrison) >= 0 && SceneFind("cd_seq_contents_weather_sunny_001") < 0,
          "the plugin's table of scenes is in order, every scene is found in it, and the weather is not one");

    mock::Build();
    mock::SetRegions(1, {4});
    mock::SetPos(1, 100.0f, 20.0f, -50.0f);
    mockline::Reset();
    mockline::InstallHold();
    const bool ready = holdtest::InstallStage() && g_sense.stageMap;
    Check(ready && visionetest::HasWord("when:duringScenes"), "the scene manager's list can be read, and the web tool is told so");
    if (!ready) return;
    refreshSpeakers = true;
    RunSceneWalkChecks();
    RunCutsceneEndChecks();
    const std::string one = std::string("\"duringScenes\":[\"") + kBea + "\"]";
    Load(Conv("in", "Kliff", ("\"trigger\":{\"kind\":\"combat_start\"},\"when\":{" + one + "}").c_str()) + "," +
         Conv("bad", "Kliff", "\"trigger\":{\"kind\":\"manual\"},\"when\":{\"duringScenes\":[\"Bad Name\"]}") + "," +
         Conv("none", "Kliff", "\"trigger\":{\"kind\":\"manual\"},\"when\":{\"duringScenes\":[]}") + "," +
         Conv("two", "Kliff", (std::string("\"trigger\":{\"kind\":\"manual\"},\"when\":{\"duringScenes\":[\"") + kPrison + "\",\"" + kBea + "\",\"" + kBea + "\"]}").c_str()));
    SceneReset();
    Listed(0);
    Has(0);
    Arrive();
    const char* why = "";
    std::string value;
    auto holds = [&](const char* id) {
        std::vector<Speaker> sp;
        {
            Guard lk(g_lock);
            sp = g_speakers;
        }
        const Conversation* c = FindConv(g_dir, id);
        std::vector<CondItem> items;
        why = "";
        const bool ok = c && EvalWhen(g_dir, c->rule, Now(), &why, &items, &sp);
        value.clear();
        for (const CondItem& i : items)
            if (!i.text.compare(0, 21, "Only during the scene")) value = i.text + ": " + i.value;
        return ok;
    };
    {
        const Conversation* two = FindConv(g_dir, "two");
        const Conversation* bad = FindConv(g_dir, "bad");
        Check(two && two->rule.scenes.size() == 2 && bad && bad->rule.scenesAsked && bad->rule.scenes.empty() && !holds("bad") && holds("none"),
              "each scene is read once; a list of only impossible names never holds, an empty list asks nothing");
    }
    Check(!holds("in") && !strcmp(why, "its scene is not running") && value == "Only during the scene 'Discover Beatrice Azerian's Corpse': no - no scene is running here",
          "with no scene running it does not hold, and the menu says why");

    // ---- the castle as it was read: the fight's scene with you in it, the prison's 280 m away, the weather
    Put(0, 0x189, kPrison, 380.0f, -50.0f, 900.0f);
    Put(1, 0x520, kBea, 110.0f, -55.0f, 260.0f);
    Put(2, 0x690, "cd_seq_contents_weather_sunny_001", 100.0f, -50.0f, 1.0f);
    Listed(3);
    Has(0x520);
    Step(250);
    {
        const Situation x = Now();
        const bool ok = x.hasScenes && x.scenes.size() == 2 && holds("two") && holds("in");
        Check(ok && value.find("yes - 'Discover Beatrice Azerian's Corpse' is running") != std::string::npos,
              ("in the scene it holds: '" + value + "'").c_str());
    }
    const std::string st = visionetest::State();
    Check(st.find(std::string("\"scenes\":[{\"key\":\"") + kBea + "\",\"name\":\"Discover Beatrice Azerian's Corpse\",\"running\":true,\"hasYou\":true,\"meters\":8,\"overSeconds\":null}]") !=
                  std::string::npos &&
              st.find(std::string("\"scenesSeen\":[{\"key\":\"") + kBea + "\"") != std::string::npos,
          "the web tool is told the scene that runs here; the prison's, listed by the game but far away, and the weather are left out");

    // ---- the line itself, in the fight
    mock::SetFight(1, true);
    mockline::onlyScene = 0x520;
    Steps(20, 500);
    Check(Said("in") == 1, "a dialogue 'when a fight starts, only during this scene' plays in the scene's fight");
    mock::SetFight(1, false);
    mockline::onlyScene = 0;
    *(uint64_t*)((uint8_t*)mockline::manager + 0x98) = 0;     // the scene's floor, left over in the stand-in
    Steps(20, 1000);

    // ---- without the talking to itself: near counts, far away does not, another field is not compared
    Has(0);
    Step(250);
    const bool near_ = holds("in");
    mock::SetPos(1, 100.0f, 20.0f, 170.0f);
    Step(250);
    const bool leftJustNow = holds("in");
    Check(near_ && leftJustNow && value.find(" was over ") != std::string::npos, ("near its people it holds; walking 200 m away it is over: '" + value + "'").c_str());
    Steps(36, 1000);
    holds("in");                                            // Kliff stayed behind, so the condition's own row is looked at
    const bool farOff = value.find(": yes") != std::string::npos;
    mock::SetPos(1, 100.0f, 20.0f, 5000.0f);
    Step(250);
    holds("in");
    const bool blink = value.find(": yes") != std::string::npos;
    mock::SetPos(1, 100.0f, 20.0f, 170.0f);
    Step(250);
    holds("in");
    Check(!blink && value.find(": yes") == std::string::npos, "a scene known to be far away does not count when its place cannot be compared for a moment");
    mock::SetPos(1, 100.0f, 20.0f, 5000.0f);
    Steps(12, 1000);
    holds("in");
    const bool otherField = value.find(": yes") != std::string::npos;
    Check(!farOff && otherField, "half a minute later it no longer holds; where the places cannot be compared (a rematch's field) being listed is enough");
    mock::SetPos(1, 100.0f, 20.0f, -50.0f);
    Step(250);

    // ---- over: 30 seconds of play
    Listed(1);
    Steps(20, 1000);
    const bool after20 = holds("in");
    Steps(12, 1000);
    Check(after20 && !holds("in") && !strcmp(why, "its scene is not running"), "a scene counts for 30 seconds of play after it is over, then no longer");

    // ---- the game moved the name elsewhere in a scene's data
    Put(0, 0x521, kBea, 110.0f, -55.0f, 260.0f, 0x58, 0x1C8);
    Steps(12, 1000);
    Check(holds("in") && g_sceneDef == 0x58 && g_sceneName == 0x1C8, "when a game update moves the name in a scene's data, it is found again");
    Put(0, 0x521, "nothing_known", 110.0f, -55.0f, 260.0f, 0x58, 0x1C8);
    Step(250);
    Check(!holds("in") && !strcmp(why, "which scene of the game runs cannot be read right now") && visionetest::State().find("\"scenes\":null") != std::string::npos,
          "when no name can be read it never holds, and says so");
    Listed(0);
    SceneReset();
    mock::comps[1][layout::kCompStage / 8] = 0;
    Step(250);
}

// Offline checks of the web tool's side (re\selftest.py): the scene `key` runs here and its 2nd cutscene just ended, "" = none.
extern "C" __declspec(dllexport) int CDBanter_SceneTestView(const char* key)
{
    Guard lk(g_lock);
    const int k = key && *key ? SceneFind(key) : -1;
    g_now.hasScenes = true;
    g_now.scenes.clear();
    g_sceneSeen.clear();
    g_cutSeen.clear();
    if (k < 0) return 0;
    SceneNow x;
    x.scene = k;
    x.now = x.hasYou = true;
    x.meters = 3;
    g_now.scenes.push_back(x);
    SceneSeen y;
    y.scene = k;
    y.ms = NowMs();
    y.running = true;
    g_sceneSeen.push_back(y);
    CutSeen c;
    c.key = CutKey(k, 2);
    c.ms = y.ms;
    g_cutSeen.push_back(c);
    return 1;
}
