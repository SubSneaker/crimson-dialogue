// Offline checks of lines said while a cutscene of the story plays (0.6.0, CONTRACT.md 6x; auto.inc CutMoments, convo.inc
// CutMoment, line.inc LineHow). Included by selftest.inc; RunCutLineChecks runs in the stand-in world from RunAutoChecks, right after
// the scenes of the game, whose stand-ins it uses. The stand-in game shows a line only when it carries the cutscene's handle
// (mockline::onlyScene). That the real game does so, and what such a line looks like there, only the game can show.

namespace cutlinetest
{
    using namespace autotest;
    using namespace scenetest;
    using heardtest::WaitsFor;
    static const uint64_t kScene = 0x520;
    static const char* const kDamiane = "unique_nairah_bloodcoronation_3350_npc_01_00022";      // a line of the 1st cutscene of kBea
    static const char* const kCareful = "unique_nairah_bloodcoronation_3350_dlc_npc_01_00031";  // ... and of the 2nd
    static const char* const kAfterCareful = "bloodcoronation_3350_dlc_npc_01_00031";
    static const char* const kAfterDamiane = "bloodcoronation_3350_npc_01_00022";

    static uint64_t& Floor() { return *(uint64_t*)((uint8_t*)mockline::manager + 0x98); }

    static std::string Key(const char* scene, int n) { return "\"" + std::string(scene) + (n ? "#" + std::to_string(n) : std::string()) + "\""; }

    static std::string In(const std::string& keys, const char* after, const char* seconds)
    {
        return "{\"kind\":\"in_cutscene\",\"cutscenes\":[" + keys + "],\"after\":\"" + after + "\",\"seconds\":" + seconds + "}";
    }
    static std::string Start(const std::string& keys, const char* after, const char* seconds) { return "\"trigger\":" + In(keys, after, seconds); }
    static std::string Second(const char* seconds) { return Start(Key(kBea, 2), kAfterCareful, seconds); }

    // One line with fields of its own: `more` = "\"thought\":true", ...
    static std::string One(const char* id, const char* who, const std::string& more, const std::string& rest)
    {
        return std::string("{\"id\":\"") + id + "\",\"name\":\"" + id + "\",\"enabled\":true,\"steps\":[{\"speaker\":\"" + who + "\",\"lineKey\":\"" + id +
               "\",\"voice\":\"unique_x\",\"text\":\"" + id + ".\",\"pauseBeforeMs\":0,\"durationMs\":1000" + (more.empty() ? "" : "," + more) + "}]," + rest + "}";
    }

    // The world with these dialogues, the scene running and none of its cutscenes seen yet.
    static void Enter(const std::string& convs, const std::string& more = "")
    {
        holdtest::Cutscene(0);
        Has(0);
        mockline::onlyScene = 0;
        heardtest::Fresh(convs, more);
        Floor() = 0;
        SceneReset();
        Put(0, kScene, kBea, 110.0f, -55.0f, 260.0f);
        Listed(1);
        Step(250);
    }
    // Only the playing handle names the scene here (the exclusive one stays 0): a line of ours must carry that one.
    static void Begin()
    {
        holdtest::Cutscene(kScene);
        mockline::onlyScene = kScene;
        Step(20);
    }
    static void End()
    {
        holdtest::Cutscene(0);
        mockline::onlyScene = 0;
        mockline::ListClear();
        heardtest::Screen(layout::kStyleNone);
        Floor() = 0;
    }
    // The game says a line of the cutscene; returns when it was heard.
    static DWORD Hears(const char* file, int who = 3, float seconds = 2.0f)
    {
        heardtest::Says(who, file, "Be careful.", seconds, 0);
        Step(15);
        return ConvNow();
    }
    // Looks every 50 ms until this line was said; how long it took since `from`, or 99999.
    static DWORD Until(const char* key, DWORD from, DWORD most = 9000)
    {
        while (!Said(key) && ConvNow() - from < most) Step(50);
        return Said(key) ? ConvNow() - from : 99999;
    }
    static const mockline::Shown* Of(const char* key)
    {
        for (const mockline::Shown& s : mockline::shown)
            if (s.voiceFile == std::string("unique_x_") + key) return &s;
        return nullptr;
    }
    static bool Ended(const char* id, int result, const char* reason = "")
    {
        Guard lk(g_lock);
        const PlayRec* p = holdtest::LastPlay(id);
        const bool ok = p && p->result == result && p->reason.find(reason) != std::string::npos;
        if (!ok) Log("self-test: '%s' ended as %s: '%s'", id, p ? kPlayKeys[p->result] : "(never)", p ? p->reason.c_str() : "");
        return ok;
    }
    static bool Near(DWORD took, DWORD want)     // within 0.15 s of its moment
    {
        const bool ok = took + 20 >= want && took <= want + 150;
        if (!ok) Log("self-test: said after %lu ms, expected %lu", took, want);
        return ok;
    }
    static std::string NowCutscene()
    {
        const std::string st = holdtest::State();
        const size_t at = st.find("\"cutscene\":");
        return at == std::string::npos ? std::string("(missing)") : st.substr(at + 11, 110);
    }
}

static void RunCutLineChecks()
{
    using namespace cutlinetest;
    using holdtest::Multi;
    Log("self-test part 3zl: lines said while a cutscene plays (0.6.0, CONTRACT.md 6x)");
    const LONG keepLook = g_lineLook;
    char msg[300];
    mock::Build();
    mock::SetRegions(1, {4});
    mock::SetPos(1, 100.0f, 20.0f, -50.0f);
    mock::SetQuest(layout::kFirstQuest, 5, 111111, 222222);
    mockline::Reset();
    mockline::InstallHold();
    const bool ready = holdtest::InstallStage() && g_sense.stageMap;
    Check(ready, "the stand-in scenes and cutscenes are in place");
    if (!ready) return;
    refreshSpeakers = true;

    // ---- what the file says
    Enter(Multi("cut", Second("4.5")) + "," + Conv("none", "Kliff", Start("", kAfterCareful, "0").c_str()) + "," + Conv("low", "Kliff", Start(Key(kBea, 0), "", "-3").c_str()) + "," +
          Conv("high", "Kliff", Start(Key(kBea, 0) + "," + Key(kPrison, 0) + ",\"Bad Name\"", "BloodCoronation_1", "9999").c_str()) + "," +
          One("think", "Kliff", "\"thought\":true", "\"trigger\":{\"kind\":\"manual\"}"));
    {
        const Conversation *c = FindConv(g_dir, "cut"), *low = FindConv(g_dir, "low"), *high = FindConv(g_dir, "high"), *none = FindConv(g_dir, "none"), *think = FindConv(g_dir, "think");
        const bool all = c && low && high && none && think;
        Check(all && c->rule.trig == TrigInCutscene && c->rule.cutscenes.size() == 1 && c->rule.after == kAfterCareful && c->rule.afterMs == 4500 && low->rule.afterMs == 0 && low->rule.after.empty() &&
                  high->rule.afterMs == 600000 && high->rule.after == "bloodcoronation_1" && high->rule.cutscenes.size() == 2 && think->steps[0].thought && !c->steps[0].thought,
              "0.6.0: the start 'in_cutscene' is read with its line and its seconds (0 to 600, half seconds too), and 'thought' on a line");
        Check(all && StartWords(*c) == "During the 2nd cutscene of 'Discover Beatrice Azerian's Corpse', 4.5 s after the line 'bloodcoronation_3350_dlc_npc_01_00031' begins (said while the cutscene plays)" &&
                  StartWords(*none).find("it never starts") != std::string::npos,
              ("the menu says it in words: '" + (all ? StartWords(*c) : std::string()) + "'").c_str());
        Check(visionetest::HasWord("line:thought") && holdtest::State().find("\"trigger:in_cutscene\"") != std::string::npos, "the web tool is told that both can be used");
    }

    // ---- at its moment, as part of the cutscene, over whatever it says; whatever look is chosen
    g_lineLook = 1;
    const bool noneNow = NowCutscene().compare(0, 4, "null") == 0;
    Begin();
    Steps(10, 200);
    const std::string before = NowCutscene();
    const DWORD t = Hears(kCareful);
    Step(250);
    const std::string during = NowCutscene();
    Check(noneNow && before.find("{\"key\":\"" + std::string(kBea) + "#1\",\"sure\":false,\"seconds\":2.") == 0 && during.find("{\"key\":\"" + std::string(kBea) + "#2\",\"sure\":true,\"seconds\":2.") == 0,
          ("now.cutscene: none, then the one expected, then the one its line proves: " + during.substr(0, during.find('}') + 1)).c_str());
    {
        Guard lk(g_lock);
        std::vector<PageRow> rows;
        PageRows(TabNow, rows);
        Check(holdtest::HasRow(rows, "Cutscene", "the 2nd cutscene of 'Discover Beatrice Azerian's Corpse', "), "the menu's Now list shows it too");
    }
    const LONG wakes = g_hearDue ? (LONG)((DWORD)g_hearDue - t) : -1;
    Check(g_cutWanted && wakes >= 4300 && wakes <= 4400, "the automatic player sets itself to look again 0.15 s before the moment, not at its next round");
    const DWORD took = Until("cut_1", t);
    const mockline::Shown* a = Of("cut_1");
    Check(Near(took, 4500), "it is said 4.5 s after that line began, at most 0.15 s late");
    Check(a && a->scene == kScene && a->style == 0 && a->hasText == 1 && a->mouth == 1 && a->kind == 0x2A && g_hold.talk == TalkCutscene,
          "as part of the cutscene (its handle in the record), as an ordinary subtitle, though another look is chosen; the mouth moves");
    Check(a && a->scripted == 0, "without the mark of a scripted remark, so the game leaves it in its list when the scene's black bars come on");
    Hears("unique_nairah_bloodcoronation_3350_dlc_npc_01_00032");
    Steps(40, 200);
    Check(Said("cut_1") == 1 && Said("cut_2") == 1 && Said("cut_3") == 1 && !mockline::stops && Of("cut_3")->scene == kScene && Ended("cut", PlayPlayed) && !g_cut.active,
          "all three lines are said while the cutscene goes on; a line of the game over them does not cut them off");
    Hears(kCareful);
    Steps(40, 200);
    Check(Said("cut_1") == 1 && !Said("none"), "once per cutscene, even if the line comes again; a start that names no cutscene never starts");
    End();
    Steps(20, 1000);
    Check(Said("cut_1") == 1 && Said("low") == 1 && mockline::shown.size() == 4 && NowCutscene().compare(0, 4, "null") == 0, "nothing of it comes after the cutscene");
    g_lineLook = keepLook;

    // ---- a thought
    Enter(One("think", "Kliff", "\"thought\":true", Second("1")) + "," + One("aloud", "Kliff", "", Second("4")));
    Begin();
    {
        const DWORD at = Hears(kCareful);
        Until("think", at);
        Until("aloud", at);
        const mockline::Shown *x = Of("think"), *y = Of("aloud");
        Check(x && y && x->style == 2 && x->mouth == 0 && x->mouthRest == y->mouthRest && x->hasText == 1 && x->scene == kScene && y->style == 0 && y->mouth == 1,
              "a thought is a narration without mouth movement, and nothing else in the record changes; a line said aloud is a subtitle with it");
    }
    End();
    Steps(30, 1000);
    mockline::shown.clear();
    ConvStart("think", msg, sizeof(msg));
    Steps(10, 200);
    ConvStart("aloud", msg, sizeof(msg));
    Steps(10, 200);
    {
        const mockline::Shown *x = Of("think"), *y = Of("aloud");
        Check(x && y && x->style == y->style && x->mouth == 0 && y->mouth == 1 && !x->scene, "outside a cutscene a thought keeps the look you chose, without mouth movement; other lines are as before");
    }

    // ---- everything else is as before: it waits, stands still, is cut off and played again
    Enter(Conv("bark", "Kliff", "\"trigger\":{\"kind\":\"interval\",\"minMinutes\":2,\"maxMinutes\":2},\"priority\":90") + "," +
          Multi("ord", "\"trigger\":{\"kind\":\"manual\"}") + "," + Conv("cut", "Kliff", Second("3").c_str()));
    ConvStart("ord", msg, sizeof(msg));
    Steps(4, 200);
    const bool ordBegan = Said("ord_1") == 1 && g_play.active;
    const DWORD playClock = PlayClockNow();
    Begin();
    Step(250);
    const bool cutOff = g_cut.active && !g_play.active && g_cut.talk == TalkCutscene;
    {
        const DWORD at = Hears(kCareful);
        const DWORD cutTook = Until("cut", at);
        Steps(100, 100);
        Check(ordBegan && cutOff && Near(cutTook, 3000) && g_cut.active && Said("ord_1") == 1 && !Said("ord_2"),
              "an ordinary dialogue is still cut off by the cutscene, and goes on waiting while a line of the cutscene's own is said");
    }
    mockline::ListClear();
    Steps(5, 1000);
    Check(!Said("bark") && PlayClockNow() - playClock <= 600, "the timers stand still in it, and no other dialogue starts, not even one with a higher priority");
    End();
    Steps(9, 1000);
    const bool quietFirst = Said("ord_1") == 1;
    Steps(30, 500);
    Check(quietFirst && Said("ord_1") == 2 && Said("ord_2") == 1 && Said("ord_3") == 1, "after the cutscene and the quiet time the cut-off dialogue plays again from its first line");

    // ---- the cutscene ends in the middle of it
    Enter(Multi("ends", Second("1") + ",\"repeat\":{\"mode\":\"once\"}"));
    Begin();
    Until("ends_1", Hears(kCareful));
    Step(200);
    holdtest::Cutscene(0);
    mockline::onlyScene = 0;
    Floor() = 0;
    Steps(3, 250);
    const bool goesOn = g_play.active && !mockline::stops;
    Steps(30, 500);
    Check(goesOn && Said("ends_1") == 1 && !Said("ends_2") && !Said("ends_3") && !mockline::stops && !g_play.active && !g_cut.active && Ended("ends", PlayPlayed, "the rest was left out"),
          "when the cutscene ends the line being said is not stopped, the rest is left out, and it counts as played");
    mockline::ListClear();
    heardtest::Screen(layout::kStyleNone);
    Steps(4, 1000);
    Begin();
    Hears(kCareful);
    Steps(30, 200);
    Check(Said("ends_1") == 1, "so with 'once' it does not come again at the next one");
    End();

    // ---- it ends before the first line
    Enter(Conv("cut", "Kliff", Second("5").c_str()));
    Begin();
    Hears(kCareful);
    Steps(20, 200);
    End();
    Steps(20, 1000);
    Check(!Said("cut") && !WaitsFor("cut"), "a cutscene that is over (or skipped) before the moment: it is not said at all");

    // ---- a missed moment, and one that is a little late
    Enter(Conv("cut", "Kliff", Second("3").c_str()));
    Begin();
    Hears(kCareful);
    Steps(5, 200);
    mock::worldSlot = 0;
    Steps(8, 1000);
    mock::worldSlot = (uint64_t)mock::world;
    refreshSpeakers = true;
    Steps(20, 200);
    Check(!Said("cut") && Recent("cut", "not said: its moment in the 2nd cutscene of ") && Ended("cut", PlayDropped, "its moment had passed"),
          "a loading screen over its moment: more than 2 s late it is gone, and the history says why");
    End();
    Steps(20, 1000);
    Enter(Conv("cut", "Kliff", Second("3").c_str()));
    Begin();
    {
        const DWORD at = Hears(kCareful);
        Steps(12, 200);
        mockline::refuse = true;
        while (ConvNow() - at < 4200) Step(50);
        const size_t asked = mockline::shown.size();
        mockline::refuse = false;
        mockline::shown.clear();
        const DWORD late = Until("cut", at);
        Check(asked >= 4 && late < 4600, "the game refuses the line at its moment: asked again five times a second, it is said as soon as the game takes it");
    }
    End();
    Enter(Conv("cut", "Kliff", Second("3").c_str()));
    Begin();
    Hears(kCareful);
    mockline::refuse = true;
    Steps(60, 100);
    mockline::refuse = false;
    mockline::shown.clear();
    Steps(20, 200);
    Check(!Said("cut") && !g_play.active && Ended("cut", PlayRefused, "could not be said at its moment"), "refused for 2 s it is given up, not counted as played, and the history says so");
    End();

    // ---- the game paused in the cutscene: the cutscene stands still, and so does the moment
    Enter(Conv("cut", "Kliff", Second("3").c_str()));
    Begin();
    {
        const DWORD at = Hears(kCareful);
        Steps(5, 200);
        mockline::SetPaused(true);
        Steps(100, 200);
        const bool silent = !Said("cut");
        mockline::SetPaused(false);
        const DWORD all = Until("cut", at, 30000);
        Log("self-test: with a pause of 20 s it was said after %lu ms", all);
        Check(silent && all >= 22500 && all <= 23900, "paused for 20 s in the middle of the cutscene, its moment moves by as much");
    }
    End();

    // ---- from the beginning of the cutscene; which one of the scene it is
    Enter(Conv("first", "Kliff", Start(Key(kBea, 1), "", "2").c_str()) + "," + Conv("second", "Kliff", Start(Key(kBea, 2), "", "2").c_str()) + "," +
          Conv("other", "Kliff", Start(Key(kPrison, 0), "", "1").c_str()) + "," + Conv("byline", "Kliff", Second("0").c_str()));
    holdtest::Cutscene(kScene);
    mockline::onlyScene = kScene;
    {
        const DWORD at = ConvNow();
        const DWORD first = Until("first", at);
        Check(Near(first, 2000), "counted from the beginning of the cutscene: 2 s after it");
    }
    Hears(kDamiane);
    Steps(20, 200);
    End();
    Steps(20, 1000);
    Check(Said("first") == 1 && !Said("second") && !Said("other") && !Said("byline"), "the 1st cutscene starts the one for it, not the one for the 2nd, for another scene or for a line of the 2nd");
    mock::SetFight(1, true);
    Steps(6, 1000);
    mock::SetFight(1, false);
    Steps(12, 1000);
    Begin();
    Steps(15, 200);
    const bool second = Said("second") == 1 && Said("first") == 1;
    Hears(kCareful);
    Steps(20, 200);
    Check(second && Said("byline") == 1 && !Said("other"), "after it and a fight the 2nd one is expected, and starts the one for that");
    End();
    Enter(Conv("wrong", "Kliff", Start(Key(kBea, 1), kAfterCareful, "0").c_str()) + "," + Conv("scene", "Kliff", Start(Key(kBea, 0), kAfterCareful, "0").c_str()));
    Begin();
    Hears(kCareful);
    Steps(20, 200);
    Check(!Said("wrong") && Said("scene") == 1, "a line of the 2nd cutscene does not start one that names the 1st; one that names the whole scene is started by either");
    End();

    // ---- a breath the plugin's table does not know, and a line right before the handle is seen
    Enter(Conv("breath", "Kliff", Start(Key(kBea, 2), "bloodcoronation_3350_dlc_breath_00001", "1").c_str()));
    Begin();
    Hears(kCareful);
    Steps(5, 200);
    heardtest::Says(3, "unique_nairah_bloodcoronation_3350_dlc_breath_00001", "", 1.0f, 0);
    Step(15);
    const DWORD breath = Until("breath", ConvNow());
    End();
    Enter(Conv("early", "Kliff", Second("2").c_str()));
    const DWORD earlyAt = Hears(kCareful);
    Step(200);
    Begin();
    const DWORD early = Until("early", earlyAt);
    Check(Near(breath, 1000) && Near(early, 2000), "a breath without words counts too, and so does a line that began right before the cutscene was seen");
    End();

    // ---- two for one moment
    Enter(Multi("small", Second("2")) + "," + Multi("big", Second("2") + ",\"priority\":50"));
    Begin();
    Hears(kCareful);
    Steps(60, 200);
    Check(Said("big_1") == 1 && Said("big_3") == 1 && !Said("small_1") && Ended("small", PlayDropped, "another dialogue is playing"),
          "two for one moment: the one with the higher priority is said, the other is gone after 2 s, and its history says why");
    End();
    Enter(Conv("answer", "Kliff", heardtest::Heard("\"voices\":[\"unique_nairah\"]").c_str()) + "," + Conv("small", "Kliff", Second("2").c_str()) + "," + Conv("big", "Kliff", (Second("2") + ",\"priority\":50").c_str()));
    Begin();
    Hears(kCareful);
    Steps(60, 100);
    Check(Said("big") == 1 && Said("small") == 1 && mockline::shown[0].voiceFile == "unique_x_big", "a short one leaves time for the other within those 2 s");
    const bool answerWaits = !Said("answer") && WaitsFor("answer") == 1;
    End();
    Steps(20, 1000);
    Check(answerWaits && Said("answer") == 1, "an answer to the cutscene's line still waits for the cutscene to end, whatever is said in it");

    // ---- chance, how often, conditions
    Enter(Conv("never", "Kliff", (Second("1") + ",\"chancePercent\":0").c_str()) + "," + Conv("cond", "Kliff", (Second("1") + ",\"when\":{\"duringScenes\":[" + Key(kPrison, 0) + "]}").c_str()) + "," +
          Conv("here", "Kliff", (Second("4") + ",\"when\":{\"duringScenes\":[" + Key(kBea, 0) + "]}").c_str()) + "," + Conv("once", "Kliff", (Second("6") + ",\"repeat\":{\"mode\":\"once\"}").c_str()) + "," +
          Conv("again", "Kliff", (Second("8") + ",\"repeat\":{\"mode\":\"always\"}").c_str()));
    for (int i = 0; i < 2; ++i)
    {
        Begin();
        Hears(kCareful);
        Steps(60, 200);
        End();
        Steps(5, 1000);
    }
    Check(!Said("never") && !Said("cond") && Said("here") == 2 && Said("once") == 1 && Said("again") == 2, "chance, conditions and 'how often' count as for every start");

    // ---- a line of the plugin's own is not the line it waits for
    Enter(Conv("mine", "Kliff", Second("1").c_str()) + "," + Conv("loop", "Kliff", Start(Key(kBea, 0), "mine", "0.5").c_str()));
    Begin();
    Hears(kCareful);
    Steps(40, 200);
    Check(Said("mine") == 1 && !Said("loop"), "a line of the plugin's own is never the line of the cutscene a start waits for");
    End();

    // ---- the one who said it
    Enter(Conv("back", "heard", Second("3").c_str()) + "," + Conv("nobody", "heard", Start(Key(kBea, 2), "", "1").c_str()));
    Begin();
    Hears(kCareful);
    Steps(5, 100);
    Hears("unique_other_bloodcoronation_3350_dlc_npc_02_00001", 5);
    Steps(40, 200);
    Check(Said("back") == 1 && mockline::ActorIndex(Of("back")->actor) == 3, "'the one who said it' is who said the line it counts from, though someone else spoke since");
    Check(!Said("nobody"), "counted from the beginning of the cutscene there is nobody who said it: it is not said");
    End();

    // ---- a companion who does not follow you: in the cutscene is enough for what is said in it, and for nothing else
    if (g_sense.accompany)
    {
        mock::SetPos(4, 103.0f, 20.0f, -50.0f);
        mock::SetAccompany({0, 5});
        Enter(Conv("dam", "Damian", Second("1").c_str()) + "," + Conv("dam_fight", "Damian", "\"trigger\":{\"kind\":\"combat_start\"}"));
        const bool away = !((visionetest::Now().presentMask >> CastDamian) & 1);
        Begin();
        Hears(kCareful);
        Steps(20, 200);
        End();
        Steps(12, 1000);
        const bool inIt = Said("dam") == 1 && mockline::ActorIndex(Of("dam")->actor) == 4;
        mock::SetFight(1, true);
        Steps(12, 1000);
        mock::SetFight(1, false);
        Steps(12, 1000);
        Check(away && inIt && !Said("dam_fight"), "Damiane stands in the cutscene but does not follow you: she speaks in it; outside it she still counts as away");
        mock::SetPos(4, 100.0f, 20.0f, -50.0f);            // where the game parks someone it has not placed
        Enter(Conv("dam", "Damian", Second("3").c_str()));
        Begin();
        Hears(kCareful);
        Steps(30, 200);
        End();
        Steps(12, 1000);
        const bool parked = !Said("dam");
        Begin();
        Hears("unique_damian_bloodcoronation_3350_dlc_npc_03_00001", 4);
        Hears(kCareful);
        Steps(30, 200);
        End();
        Check(parked && Said("dam") == 1, "on your very spot she is not taken to be in it, unless she says something in it");
        mock::SetPos(4, 103.0f, 20.0f, -50.0f);
        mock::SetAccompany({0, 5, 3});
        Steps(3, 1000);
    }

    // ---- in a rotation, and as one of several starts
    Enter(Conv("own", "Kliff", ("\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_c\",\"rotationRole\":\"particular\",\"ownStart\":" + In(Key(kBea, 2), kAfterCareful, "2")).c_str()) + "," +
              Conv("two", "Kliff", ("\"trigger\":{\"kind\":\"combat_start\"},\"extraTriggers\":[" + In(Key(kBea, 2), kAfterCareful, "5") + "]").c_str()) + "," +
              Conv("turn", "Kliff", "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_t\""),
          ",\"rotations\":[" + roletest::Rot("r_c", "Chatter", "{\"kind\":\"interval\",\"minMinutes\":60,\"maxMinutes\":60}") + "," + roletest::Rot("r_t", "In it", In(Key(kBea, 2), kAfterCareful, "8")) + "]");
    Begin();
    {
        const DWORD at = Hears(kCareful);
        const DWORD own = Until("own", at), two = Until("two", at), turn = Until("turn", at, 12000);
        Check(Near(own, 2000) && Near(two, 5000) && Near(turn, 8000), "as a dialogue's own start in a rotation, as one of several starts, and as a rotation's start it is said at its moment");
    }
    End();

    // ---- its first line's own pause; "as if its moment came"
    Enter("{\"id\":\"pause\",\"name\":\"pause\",\"enabled\":true,\"steps\":[{\"speaker\":\"Kliff\",\"lineKey\":\"pause\",\"voice\":\"unique_x\",\"text\":\"p\",\"pauseBeforeMs\":3000,\"durationMs\":1000}]," + Second("1") + "}");
    Begin();
    {
        const DWORD at = Hears(kCareful);
        const DWORD paused = Until("pause", at);
        Check(Near(paused, 4000), "the pause before its first line is kept: 1 s after the line and 3 s of pause");
    }
    End();
    Enter(Conv("cut", "Kliff", Second("1").c_str()));
    auto asIf = [] {
        Guard lk(g_lock);
        g_testFire.push_back("cut");
    };
    asIf();
    Steps(10, 500);
    const bool outside = Said("cut") == 1 && !Of("cut")->scene;
    mockline::shown.clear();
    Steps(20, 1000);
    Begin();
    asIf();
    Steps(5, 200);
    Check(outside && Said("cut") == 1 && Of("cut")->scene == kScene, "'as if its moment came': in a cutscene it is said there at once, outside like any dialogue");
    End();

    // ---- automatic dialogues switched off
    Enter(Conv("cut", "Kliff", Second("1").c_str()));
    {
        Guard lk(g_lock);
        g_player.disabledTrig |= 1u << TrigInCutscene;
    }
    Begin();
    Hears(kCareful);
    Steps(20, 200);
    Check(!Said("cut"), "with this kind of start switched off in the menu nothing is said");
    End();

    Listed(0);
    heardtest::Quiet();
    HearReset();
    SceneReset();
    mock::comps[1][layout::kCompStage / 8] = 0;
    Step(250);
}
