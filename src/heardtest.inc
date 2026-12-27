// Offline checks for "when someone says something" and "the one who said it" (0.5.0, CONTRACT.md 6s; heard.inc). Included by
// selftest.inc; RunHeardChecks runs in the stand-in world from RunAutoChecks. The people of the stand-in world speak the way the
// recorder saw it in the game (re\inv\npcline\lines.log): a record with the speaker's key, name, words and recording name.

namespace heardtest
{
    using namespace autotest;
    static mockline::Block holders[64][3];
    static char texts[64][3][220];
    static int turn = 0, number = 9000;
    static const char* const kStill = "NHM_Adult_Soldier_6_aidialogstringinfogroup_battleing_01399";
    static const char* const kFought = "NHM_Adult_Soldier_5_aidialogstringinfogroup_battleing_01388";

    static void Screen(uint8_t style) { ((uint8_t*)mockline::manager)[layout::kMgrStyle] = style; }

    // Someone in the game says something: actor `who` of the stand-in world (0 = a scene's line without a speaker).
    static int Says(int who, const char* file, const char* text, float seconds = 4.5f, uint8_t style = layout::kStyleAmbient, uint32_t character = 1002232)
    {
        mockline::Sync();
        const int id = ++number, t = turn++ % 64;
        mockline::ListAdd(id, seconds, who ? 100u + who : 0u);
        const char* const parts[3] = {who ? "Righteous Inquisitor" : "", text, file};
        const uint32_t at[3] = {layout::kRecName, layout::kRecText, layout::kRecVoiceFile};
        for (int i = 0; i < mockline::kListMax; ++i)
        {
            uint8_t* r = mockline::listRec[i].b;
            if (!mockline::listUsed[i] || *(int32_t*)(r + 0x1C) != id) continue;
            r[layout::kRecStyle] = style;
            *(uint32_t*)(r + 0x58) = character;
            for (int k = 0; k < 3; ++k)
            {
                strcpy_s(texts[t][k], parts[k]);
                holders[t][k] = mockline::Block{texts[t][k], 0, 1};
                *(mockline::Block**)(r + at[k]) = &holders[t][k];
            }
        }
        Screen(style);
        return id;
    }

    static std::string Heard(const std::string& fields) { return "\"trigger\":{\"kind\":\"line_heard\"" + (fields.empty() ? fields : "," + fields) + "}"; }

    static void Fresh(const std::string& convs, const std::string& more = "")
    {
        mockline::ListClear();
        mockline::Reset();
        Screen(layout::kStyleNone);
        Load(convs, 90, more);
        HearReset();
        Arrive();
    }
    static void Quiet()
    {
        Finish();
        Screen(layout::kStyleNone);
        mockline::ListClear();
        Steps(2, 10000);
    }
    static size_t WaitsFor(const char* id)
    {
        size_t n = 0;
        for (const Waiting& w : g_dir.waiting) n += w.id == id;
        return n;
    }
}

static void RunHeardChecks()
{
    using namespace heardtest;
    Log("self-test part 3zk: when someone says something, the one who said it, taking a line's place (0.5.0, CONTRACT.md 6s)");
    const std::string fight = "\"lineKinds\":[\"aidialogstringinfogroup_battleing\"]";

    // ---- what fits
    {
        HeardLine h;
        h.file = LowerOf(kStill);
        h.style = layout::kStyleAmbient;
        h.character = 1002236;
        h.distance = 10;
        bool inFight = false;
        auto fits = [&](const std::string& fields) {
            std::vector<Conversation> list, rots;
            std::vector<Area> areas;
            AutoSettings def;
            char why[200];
            ParseConversations("{\"contract\":2,\"conversations\":[" + Conv("x", "Kliff", Heard(fields).c_str()) + "]}", list, why, sizeof(why), &def, &areas, &rots);
            return list.size() == 1 && list[0].rule.trig == TrigLineHeard && HeardFits(list[0].rule, h, inFight);
        };
        Check(fits("") && fits(fight) && fits("\"lineKinds\":[\"AIDialogStringInfoGroup_Battleing\"]") && !fits("\"lineKinds\":[\"aidialogstringinfogroup_battle\"]") &&
                  !fits("\"lineKinds\":[\"aidialogstringinfogroup_hello\"]"),
              "0.5.0: a kind of remark is the line key without its number, upper or lower case alike; nothing chosen = anything said in passing");
        Check(fits("\"lines\":[\"nhm_adult_soldier_6_aidialogstringinfogroup_battleing_01399\"]") && fits("\"lines\":[\"aidialogstringinfogroup_battleing_01399\"]") &&
                  !fits("\"lines\":[\"aidialogstringinfogroup_battleing_01398\"]") && fits("\"lines\":[\"other_1\"]," + fight),
              "one exact line, by one voice or by whoever says it; lines and kinds are 'any of these'");
        Check(fits("\"voices\":[\"nhm_adult_soldier_6\"]") && !fits("\"voices\":[\"nhm_adult_soldier\"]") && !fits("\"voices\":[\"nhm_adult_soldier_5\"]," + fight) &&
                  fits("\"characters\":[{\"id\":1002236,\"name\":\"Righteous Inquisitor\"}]," + fight) && fits("\"characters\":[1002236]") && !fits("\"characters\":[1002232]"),
              "who said it: a voice or a character; both what and who must fit");
        Check(!fits("\"maxDistance\":9") && fits("\"maxDistance\":10"), "not from farther than chosen");
        h.style = 2;
        Check(!fits("") && fits(fight), "with nothing chosen a scene's lines do not count");
        h.style = layout::kStyleAmbient;
        h.file = "unique_kliff_aidialogstringinfogroup_battleing_00001";
        Check(!fits(fight) && fits("\"voices\":[\"unique_kliff\"]," + fight) && fits("\"lines\":[\"aidialogstringinfogroup_battleing_00001\"]"),
              "'anyone' leaves Kliff, Damiane and Oongka out unless they are chosen");
        h.style = 0;
        h.file = "unique_nairah_bloodcoronation_3350_dlc_npc_01_00031";
        Check(!fits("") && fits("\"voices\":[\"unique_nairah\"]") && fits("\"lines\":[\"bloodcoronation_3350_dlc_npc_01_00031\"]"),
              "a scene's line counts for 'anything' only when the one who says it is chosen, or as an exact line");
        // (0.5.1) the start that could never go off: Bastier's fight lines are a scene's lines, not shouts
        const std::string bastier = "\"voices\":[\"unique_bastier\"],\"lineKinds\":";
        h.file = "unique_bastier_bloodcoronation_2500_globalgametrack_00062";
        Check(!fits(bastier + "[\"aidialogstringinfogroup_battleing\"]") && fits(bastier + "[\"*story\"]") && !fits(bastier + "[\"*story_fight\"]"),
              "0.5.1: a scene's line is no shout; 'any story line' takes it, 'story lines during a fight' not without a fight");
        inFight = true;
        Check(fits(bastier + "[\"*story_fight\"]") && fits(bastier + "[\"aidialogstringinfogroup_battleing\",\"*story_fight\"]") && !fits("\"voices\":[\"unique_nairah\"],\"lineKinds\":[\"*story_fight\"]") &&
                  fits("\"lineKinds\":[\"*story_fight\"]"),
              "... in a fight it does, for the one chosen or for anyone");
        h.style = layout::kStyleAmbient;
        h.file = "unique_bastier_aidialogstringinfogroup_dev_41395";
        Check(!fits(bastier + "[\"*story\",\"*story_fight\"]"), "a remark in passing is no story line");
        h.style = 0;
        h.file = "unique_damian_bloodcoronation_2500_player_00001";
        Check(!fits("\"lineKinds\":[\"*story\"]") && fits("\"voices\":[\"unique_damian\"],\"lineKinds\":[\"*story\"]"),
              "'anyone' leaves Damiane's story lines out unless she is chosen");
    }

    // ---- someone answers, right after the voice (the subtitle stays longer), ahead of the 90 s gap
    Fresh(Conv("reply", "Kliff", Heard(fight).c_str()));
    Says(3, kStill, "Still going?", 6.5f);
    Step(50);
    Check(g_dir.waiting.size() == 1 && g_dir.waiting[0].event == EventHeard && g_hearDue && !Said("reply"), "a shout is heard; the answer waits until it has been said");
    Step(1000);
    Check(!Said("reply") && !HeardDue(), "still while the voice goes on (about 1.4 s for 'Still going?')");
    Step(700);
    Check(Said("reply") == 1 && ((uint8_t*)mockline::manager)[layout::kMgrStyle] == layout::kStyleAmbient && !mockline::stops,
          "the answer comes right after the voice, while the subtitle is still up; the shout is not cut off");
    Quiet();
    Says(3, kFought, "I've fought worse.");
    Step(50);
    Steps(6, 500);
    Check(Said("reply") == 2, "the next shout is answered too, inside the 90 s gap between ordinary dialogues");
    Quiet();
    {
        const int before = Said("reply");
        Says(3, "NHM_Adult_Soldier_6_aidialogstringinfogroup_hello_00001", "Hello.");
        Steps(8, 500);
        mock::SetPos(3, 150, 20, -50);
        Says(3, kStill, "Still going?");
        Steps(8, 500);
        mock::SetPos(3, 103, 20, -50);
        Check(Said("reply") == before && g_dir.waiting.empty(), "another kind of remark, or one from 49 m away, is not answered");
    }

    // ---- CDBanter's own lines are not "someone said"
    Quiet();
    Fresh(Conv("echo", "Kliff", Heard("\"lines\":[\"unique_x_echo\",\"cdb_kliff_1\"]").c_str()));
    Says(2, "cdb_kliff_1", "ours", 1.0f);
    Steps(4, 500);
    Check(!Said("echo") && g_heardLog.empty(), "a recording of CDBanter's own is not heard as someone in the game");
    {
        char msg[200];
        ConvStart("echo", msg, sizeof(msg));
        Steps(8, 400);
    }
    Check(Said("echo") == 1 && g_heardLog.empty(), "nor is a game recording CDBanter just played: no endless answers to itself");

    // ---- the one who said it
    Quiet();
    Fresh("{\"id\":\"talkback\",\"name\":\"talkback\",\"enabled\":true,\"steps\":[" + Line("Kliff", "tb1") + "," + Line("heard", "tb2") + "]," + Heard(fight) + "}");
    {
        std::string missing;
        Guard lk(g_lock);
        missing = MissingFor(g_convs[0]);
        Check(missing.empty(), "'the one who said it' is not shown as someone missing before anyone has spoken");
    }
    {
        char msg[200];
        Check(!ConvStart("talkback", msg, sizeof(msg)) && strstr(msg, "needs the person it answers"), "by hand with nobody heard yet: it says who is needed");
    }
    Says(3, kStill, "Still going?");
    Step(50);
    Step(1700);
    Says(5, kFought, "I've fought worse.");             // someone else speaks before the enemy's turn comes
    Steps(12, 300);
    Check(Said("tb1") == 1 && Said("tb2") == 1 && mockline::ActorIndex(mockline::shown[0].actor) == 2 && mockline::ActorIndex(mockline::shown[1].actor) == 3,
          "Kliff answers and the very one who shouted speaks again, though someone else spoke meanwhile");
    Quiet();
    {
        char msg[200];
        mockline::shown.clear();
        ConvStart("talkback", msg, sizeof(msg));
        Steps(8, 400);
        Check(Said("tb2") == 1 && mockline::ActorIndex(mockline::shown.back().actor) == 5, "by hand: the last one heard speaks it");
    }

    // ---- a beaten enemy does not answer
    Quiet();
    Fresh(Conv("last_word", "heard", Heard(fight).c_str()));
    mock::SetFight(3, true);
    Says(3, kStill, "Still going?");
    Step(50);
    Check(WaitsFor("last_word") == 1 && g_dir.waiting[0].heard.fighting, "it is noted that the one who spoke was in a fight");
    mock::SetFight(3, false);
    Step(1700);
    Check(!Said("last_word") && Recent("last_word", "no longer in the fight"), "beaten before their turn: they say nothing more");
    Quiet();
    mock::SetFight(3, true);
    Says(3, kStill, "Still going?");
    Step(50);
    Step(1700);
    Check(Said("last_word") == 1, "still in the fight: they do");
    mock::SetFight(3, false);

    // ---- a boss's story lines (0.5.1): said while you fight they are answered, those of a cutscene in the middle of it are not
    Quiet();
    Fresh(Conv("boss", "Kliff", Heard("\"voices\":[\"unique_bastier\"],\"lineKinds\":[\"*story_fight\"]").c_str()) + "," +
          Conv("shouts", "Kliff", Heard("\"voices\":[\"unique_bastier\"]," + fight).c_str()));
    {
        const char* const kPups = "unique_bastier_bloodcoronation_2500_globalgametrack_00062";
        auto say = [&](const char* file, const char* text) {
            Says(3, file, text, 3.0f, 2);
            Steps(8, 250);
            mockline::ListClear();
            Screen(layout::kStyleNone);
            Steps(40, 500);
        };
        say(kPups, "One of Azerian's pups, are you?");
        Check(!Said("boss"), "a story line without a fight does not start it");
        mock::SetFight(1, true);
        mock::SetFight(3, true);
        Steps(4, 250);
        const bool stage = holdtest::InstallStage();
        holdtest::Cutscene(0x235);
        Steps(2, 250);
        Says(3, "unique_bastier_bloodcoronation_2500_boss_00_00006", "How dare you!", 3.0f, 2);
        Steps(2, 250);
        const bool cutQuiet = g_dir.inFight && !WaitsFor("boss");
        holdtest::Cutscene(0);
        mockline::ListClear();
        Screen(layout::kStyleNone);
        Steps(40, 500);
        Check(stage && cutQuiet && !Said("boss"), "nor does one of a cutscene in the middle of the fight");
        say(kPups, "One of Azerian's pups, are you?");
        Check(Said("boss") == 1, "said while you fight, it is answered once his line is over");
        Check(!Said("shouts"), "a start that waits for fight shouts of his stays silent: these are no shouts");
        mock::SetFight(1, false);
        mock::SetFight(3, false);
    }

    // ---- (0.5.1) the next story line comes while the last one is still being answered: it waits its turn
    Quiet();
    {
        const std::string kBoss = "unique_bastier_bloodcoronation_2500_globalgametrack_000";
        auto line = [&](const char* number, const char* text) {         // a story line, and its end two seconds later
            Says(3, (kBoss + number).c_str(), text, 2.0f, 2);
            Steps(4, 250);
        };
        auto off = [&] {
            mockline::ListClear();
            Screen(layout::kStyleNone);
        };
        auto order = [&] {
            std::string all;
            for (const auto& x : mockline::shown) all += x.voiceFile + " ";
            return all;
        };
        // the owner's dialogue: replies by how often it has played
        const std::string by = "{\"id\":\"count\",\"name\":\"count\",\"enabled\":true,\"steps\":[{\"type\":\"branch\",\"branches\":["
            "{\"if\":{\"played\":\"this\",\"is\":\"=\",\"value\":0},\"steps\":[{\"speaker\":\"Kliff\",\"lineKey\":\"first\",\"voice\":\"unique_x\",\"text\":\"1\",\"durationMs\":4000}]},"
            "{\"if\":{\"played\":\"this\",\"is\":\"=\",\"value\":1},\"steps\":[{\"speaker\":\"Kliff\",\"lineKey\":\"second\",\"voice\":\"unique_x\",\"text\":\"2\",\"durationMs\":1000}]}],\"ifNone\":\"stop\"}],";
        Fresh(by + Heard("\"voices\":[\"unique_bastier\"],\"lineKinds\":[\"*story\"]") + "}");
        line("62", "One of Azerian's pups, are you?");
        off();
        for (int i = 0; i < 40 && !Said("first"); ++i) Step(250);
        const bool playing = Said("first") == 1 && g_play.active;
        line("63", "Let's see if you can provide the same amusement she did.");
        const bool waits = g_play.active && WaitsFor("count") == 1;
        off();
        Steps(40, 500);
        Check(playing && waits && Said("first") == 1 && Said("second") == 1, "a boss's second line falls into the reply to his first: it is answered next, with the second reply");

        // one dialogue per line, the second line before the first answer has begun
        auto one = [&](const char* id, const char* number, const char* more) {
            return Conv(id, "Kliff", (Heard(std::string("\"voices\":[\"unique_bastier\"],\"lines\":[\"bloodcoronation_2500_globalgametrack_000") + number + "\"]") + more).c_str());
        };
        Quiet();
        Fresh(one("a62", "62", "") + "," + one("a63", "63", ",\"priority\":5"));
        line("62", "One of Azerian's pups, are you?");
        line("63", "Let's see if you can provide the same amusement she did.");
        const bool both = WaitsFor("a62") == 1 && WaitsFor("a63") == 1;
        off();
        Steps(40, 500);
        Check(both && Said("a62") == 1 && Said("a63") == 1 && order().find("a62") < order().find("a63"),
              "two story lines wait for their answers: both are given, in the order they were said");

        // a rotation answers the second line with its next dialogue
        Quiet();
        Fresh(Conv("boss_m1", "Kliff", "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_boss_lines\"") + "," + Conv("boss_m2", "Kliff", "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_boss_lines\""),
              ",\"rotations\":[{\"id\":\"r_boss_lines\",\"name\":\"Boss\",\"enabled\":true,\"order\":\"in_order\"," + Heard("\"voices\":[\"unique_bastier\"],\"lineKinds\":[\"*story\"]") + "}]");
        line("62", "One of Azerian's pups, are you?");
        off();
        for (int i = 0; i < 40 && !Said("boss_m1"); ++i) Step(100);
        const bool m1 = Said("boss_m1") == 1 && g_play.active;
        line("63", "Let's see if you can provide the same amusement she did.");
        off();
        Steps(40, 500);
        Check(m1 && Said("boss_m1") == 1 && Said("boss_m2") == 1, "a rotation too: its next dialogue answers the line that fell into the last answer");

        // allowed once: the second line does not get past that
        Quiet();
        Fresh(Conv("only1", "Kliff", (Heard("\"voices\":[\"unique_bastier\"],\"lineKinds\":[\"*story\"]") + ",\"repeat\":{\"mode\":\"limited\",\"times\":1}").c_str()));
        line("62", "One of Azerian's pups, are you?");
        line("63", "Let's see if you can provide the same amusement she did.");
        off();
        Steps(40, 500);
        Check(Said("only1") == 1 && g_dir.waiting.empty(), "one that may play once is not played a second time by a line that waited");

        // shouts come by the dozen: one that falls into an answer is let go, as before
        Quiet();
        Fresh(Conv("shout", "Kliff", Heard(fight).c_str()));
        Says(3, kStill, "Still going?");
        for (int i = 0; i < 40 && !Said("shout"); ++i) Step(250);
        Says(3, kFought, "I've fought worse.");
        Step(50);
        Check(Said("shout") == 1 && !WaitsFor("shout"), "a shout that falls into an answer is not answered later");
    }

    // ---- (0.5.1) a look at the game falls into the very moment it shows a line of ours, before the playback knows that line:
    // it is no story line of the game, and nothing cuts it off (seen with the reply to Awakened Bastier's second line, 2026-12-24)
    Quiet();
    {
        auto screenOff = [] {
            Screen(layout::kStyleNone);
            *(uint32_t*)((uint8_t*)mockline::manager + layout::kMgrSpeaker) = 0;
        };
        auto tick = [&] {                                  // a round, then the playback alone, as its own thread does it in the game
            Step(250);
            Adv(20);
            Adv(20);
            if (!*(uint32_t*)((uint8_t*)mockline::manager + 0x28)) screenOff();
        };
        const std::string reply = "{\"id\":\"true_power\",\"name\":\"True power\",\"enabled\":true,\"steps\":["
            "{\"speaker\":\"Kliff\",\"lineKey\":\"power1\",\"voice\":\"unique_x\",\"text\":\"1\",\"pauseBeforeMs\":300,\"durationMs\":4800},"
            "{\"speaker\":\"Kliff\",\"lineKey\":\"power2\",\"voice\":\"unique_x\",\"text\":\"2\",\"pauseBeforeMs\":6000,\"durationMs\":2500}],";
        Fresh(reply + Heard("\"voices\":[\"unique_bastier_awakening\"],\"lineKinds\":[\"*story\"]") + "}");
        Says(3, "unique_bastier_awakening_bloodcoronation_2500_globalgametrack_00068", "Bear witness to true power!", 3.0f, 2);
        Steps(12, 250);
        mockline::ListClear();
        screenOff();
        static int looks, taken;
        looks = taken = 0;
        mockline::onShown = [] {
            AutoTick(true);
            ++looks;
            taken += g_hold.talk != TalkNone;
        };
        DWORD waited = 0;
        while (!g_play.active && waited < 3000) Step(50), waited += 50;
        Check(g_play.active && waited <= 700, "0.5.1: the answer to a story line begins as soon as that line has left the screen, not 1.5 s later");
        for (int i = 0; i < 80 && (g_play.active || i < 4); ++i) tick();
        Check(looks == 2 && !taken && Said("power1") == 1 && Said("power2") == 1 && !mockline::stops && !Recent("true_power", "skipped this time"),
              "0.5.1: a look at the game in the moment it shows our line does not take it for a story line: both lines of the answer are said to their end");

        // a line of ours that was just stopped is still ours while it leaves the screen; after that the same speaker is the game's
        char msg[200];
        mockline::onShown = [] {};
        ConvStart("true_power", msg, sizeof(msg));
        for (int i = 0; i < 80 && !Said("power1"); ++i) Step(50);
        for (int i = 0; i < 4; ++i) tick();
        ConvStop("");
        AutoTick(true);
        const int leaving = g_hold.talk;
        Steps(6, 250);
        const int later = g_hold.talk;
        Check(mockline::stops == 1 && !g_play.active && leaving == TalkNone && later == TalkStory,
              "0.5.1: a line of ours that was stopped is ours until it has left the screen; what the same speaker says after that is the game's");
        mockline::onShown = nullptr;
        screenOff();
    }

    // ---- taking a line's place
    Quiet();
    Fresh("{\"id\":\"instead\",\"name\":\"instead\",\"enabled\":true,\"steps\":[{\"speaker\":\"heard\",\"lineKey\":\"instead\",\"voice\":\"unique_x\",\"text\":\"New words.\","
          "\"pauseBeforeMs\":900,\"durationMs\":1000}]," + Heard("\"stopLine\":true," + fight) + "}");
    {
        const int id = Says(3, kStill, "Still going?");
        Step(20);
        Step(20);
        Check(mockline::stops == 1 && mockline::lastStop == id && Said("instead") == 1 && mockline::ActorIndex(mockline::shown[0].actor) == 3,
              "the shout is cut off and the new line comes at once from the same person, without the wait before the first line");
    }
    Quiet();
    mockline::stops = 0;
    Says(3, kStill, "Still going?", 4.5f, 2);
    Steps(8, 250);
    Check(!mockline::stops, "a scene's line is never cut off");
    Quiet();
    Quiet();
    {
        mockline::shown.clear();
        mockline::stops = 0;
        g_player.disabled.push_back("instead");
        Says(3, kStill, "Still going?");
        Steps(4, 250);
        Check(!mockline::stops && mockline::shown.empty(), "a dialogue that may not play leaves the shout alone");
        g_player.disabled.clear();
    }

    // ---- the moment passes
    Quiet();
    Fresh(Conv("late", "Kliff", Heard(fight).c_str()) + "," + Conv("hand", "Oongka", "\"trigger\":{\"kind\":\"manual\"}"));
    Says(3, kStill, "Still going?");
    Step(50);
    *(uint64_t*)((uint8_t*)mockline::manager + layout::kMgrFloor) = 0x235;
    Steps(14, 500);
    *(uint64_t*)((uint8_t*)mockline::manager + layout::kMgrFloor) = 0;
    Steps(10, 1000);
    Check(!Said("late") && Recent("late", "has passed") && g_dir.waiting.empty(), "the game's own talk came between: no late answer");

    // ---- several fit: one answers, the higher priority first
    Quiet();
    Fresh(Conv("low", "Kliff", Heard(fight).c_str()) + "," + Conv("high", "Oongka", (Heard(fight) + ",\"priority\":3").c_str()));
    Says(3, kStill, "Still going?");
    Step(50);
    Steps(12, 400);
    Check(Said("high") == 1 && !Said("low") && Recent("low", "answered first"), "of several answers one is given");

    // ---- a rotation of answers, and a chance that does not come up
    Quiet();
    Fresh(Conv("ra", "heard", "\"rotation\":\"r_h\",\"trigger\":{\"kind\":\"rotation\"}"),
          ",\"rotations\":[{\"id\":\"r_h\",\"name\":\"Answers\",\"enabled\":true,\"order\":\"shuffle\"," + Heard("\"stopLine\":true," + fight) + "}]");
    Says(3, kStill, "Still going?");
    Step(20);
    Step(20);
    Check(Said("ra") == 1 && mockline::stops == 1 && mockline::ActorIndex(mockline::shown[0].actor) == 3, "a rotation picks the answer; the speaker and the cut go with it");
    Quiet();
    Fresh(Conv("maybe", "Kliff", (Heard("\"stopLine\":true," + fight) + ",\"chancePercent\":40").c_str()));
    g_dir.testRoll = 60;
    Says(3, kStill, "Still going?");
    Steps(8, 400);
    Check(!Said("maybe") && !mockline::stops, "its chance does not come up: the shout is heard as it is");
    g_dir.testRoll = 0;

    // ---- the game refuses the answer: given up after 3 s of play
    Quiet();
    Fresh(Conv("no", "Kliff", Heard(fight).c_str()));
    mockline::refuse = true;
    Says(3, kStill, "Still going?");
    Step(50);
    Steps(4, 500);
    {
        const bool tried = !mockline::shown.empty();
        Steps(12, 500);
        const size_t n = mockline::shown.size();
        Steps(6, 1000);
        Check(tried && mockline::shown.size() == n && !g_play.active, "refused by the game: given up within a few seconds");
    }
    mockline::refuse = false;

    // ---- what the menu and the web tool see
    Quiet();
    Fresh(Conv("words", "Kliff", Heard("\"label\":\"a shout in a fight\"," + fight).c_str()));
    Says(3, kStill, "Still going?");
    Step(50);
    WriteState();
    std::string state;
    ReadFileAll(BridgePath(L"state.json"), state);
    Check(state.find("\"heard\":[{\"number\":") != std::string::npos && state.find("\"character\":1002232") != std::string::npos &&
              state.find("\"file\":\"nhm_adult_soldier_6_aidialogstringinfogroup_battleing_01399\",\"name\":\"Righteous Inquisitor\",\"text\":\"Still going?\"") != std::string::npos &&
              state.find("\"trigger:line_heard\"") != std::string::npos && state.find("\"speaker:heard\"") != std::string::npos,
          "state.json lists what was heard last and says that this plugin can answer it");
    {
        Guard lk(g_lock);
        const std::string w = StartWordsOfTrigger(g_convs[0], g_convs[0].rule);
        Check(w == "When someone says: a shout in a fight (within 25 m) - right after they said it", "the menu says when it starts");
    }
    Quiet();
    mockline::ListClear();
    Screen(layout::kStyleNone);
    HearReset();
}
