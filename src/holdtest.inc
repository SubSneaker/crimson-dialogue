// Offline checks for plugin 0.7.6: telling when the game stands still (paused, in a menu, on the map, loading; hold.inc),
// what CDBanter does then, and dialogues that follow the game's own list of lines. Included by selftest.inc.
//
// RunHoldLookupChecks works on the real game program file. RunHoldChecks uses the stand-in world (selftest.inc) and the
// stand-in dialogue manager (linetest.inc), whose world clock and line list move on with the test clock while the
// stand-in world runs (mockline::Sync) - the way the game's frame routine moves them on (re\inv\pause\FINDINGS.md).

static void RunHoldLookupChecks()
{
    Log("self-test part 1e: telling when the game stands still, in the real game program file");
    ResolveHoldApi();
    const HoldApi a = g_holdApi;
    Check(a.clock && a.menu && a.load && a.map && a.lines,
          "every way of telling is found, each from patterns that match exactly once: the world clock, the menu time scale, the map, the loading step, "
          "and the game's own list of lines");
    const bool b20500 = g_timestamp == layout::kBuild20500, bNew = g_timestamp == layout::kBuild26776744, b206 = g_timestamp == layout::kBuild26949954,
               b20601 = g_timestamp == layout::kBuild27031466;
    if (TestedWithoutClassNames())
        Check(a.clockFlag == ExpectedAddress(0x6FBD901, 0x6FC1971) && a.clockMicro == ExpectedAddress(0x6FBD940, 0x6FC19A8) && a.hubUi == 0x12E0 && a.uiList == 0x78 && a.uiScale == 0x31380 &&
                  a.hubLoad == 0x11C0 && a.loadStep == 0x254 && a.fieldMap == 0x70 && a.mapByte == 0x41 && a.mgrList == 0x20 && a.mgrCount == 0x28 &&
                  a.recNumber == 0x1C && a.recLength == 0x168 && a.recExtra == 0x4C && a.recCount == 0x16C,
              "world clock addresses, loading step, menu, map and dialogue records match this build");
    if (b20500 || bNew || b206 || b20601)
        Check(a.clockFlag == g_base + (b20500 ? 0x71600AD : bNew ? 0x716616D : b206 ? 0x730A12D : 0x730A0AD) &&
                  a.clockMicro == g_base + (b20500 ? 0x71600F0 : bNew ? 0x71661B0 : b206 ? 0x730A178 : 0x730A0F8) && a.hubUi == 0x12E0 && a.uiList == 0x78 && a.uiScale == 0x31380 &&
                  a.hubLoad == 0x11C0 && a.loadStep == 0x24C && a.fieldMap == 0x70 && a.mapByte == 0x41 && a.mgrList == 0x20 && a.mgrCount == 0x28 &&
                  a.recNumber == 0x1C && a.recLength == 0x168 && a.recExtra == 0x4C && a.recCount == 0x16C,
              b20500 ? "they are the places read by hand for build 2.05.00 (re\\inv\\pause\\FINDINGS.md)"
              : bNew ? "they are the places read for Steam build 26776744 (the world clock image+0x716616D / +0x71661B0, re\\inv\\port\\handread.py; the offsets "
                       "as in 2.05.00)"
              : b206 ? "they are the places read for 2.06, Steam build 26949954 (the world clock image+0x730A12D / +0x730A178, "
                       "re\\inv\\port\\handread-26949954.txt; the offsets as in 2.05.00)"
                     : "they are the places read for 2.0.6.01, Steam build 27031466 (the world clock image+0x730A0AD / +0x730A0F8, "
                       "re\\inv\\port\\handread-27031466.txt; the offsets as in 2.05.00)");
    Check(!g_sense.daytime || a.clockMicro == g_sense.msMicro, "the world clock is the very counter the game's time of day runs on");
    // a game update that moves the UI holder switches only the menu time scale off
    uintptr_t site = 0;
    for (const Section& s : g_sections)
        if (g.fnShow >= s.va && g.fnShow < s.va + s.size) CountAlternatives(s, layout::kPatUiHolder, &site);
    uint8_t old = 0, dummy = 0;
    if (site && PokeByte(site + 26, 0xE4, &old))
    {
        ResolveHoldApi();
        const bool onlyThat = !g_holdApi.menu && g_holdApi.clock && g_holdApi.map && g_holdApi.lines && g_holdApi.load;
        PokeByte(site + 26, old, &dummy);
        Check(onlyThat, "a program in which the UI holder sits at an odd place loses the menu time scale only; the other ways keep working");
    }
    else Check(false, "could prepare the changed-program check");
    ResolveHoldApi();
    Check(g_holdApi.menu, "with the program restored, the menu time scale can be read again");
    HoldTick(true);
    Check(!g_hold.known && !g_hold.holding, "with the game not running nothing can be told, so nothing is held");
    g_holdApi = HoldApi();   // the stand-in checks point it at their own stand-ins
}

namespace holdtest
{
    static std::string Dialogue()
    {
        auto line = [](const char* who, const char* key, int pause, int dur) {
            return std::string("{\"speaker\":\"") + who + "\",\"lineKey\":\"" + key + "\",\"voice\":\"unique_x\",\"text\":\"" + key +
                   ".\",\"pauseBeforeMs\":" + std::to_string(pause) + ",\"durationMs\":" + std::to_string(dur) + "}";
        };
        return std::string("{\"id\":\"hd\",\"name\":\"Hold dialogue\",\"enabled\":true,\"steps\":[") + line("Kliff", "h1", 0, 2000) + "," +
               line("Oongka", "h2", 500, 2000) + "," + line("Kliff", "h3", 500, 1000) + "],\"trigger\":{\"kind\":\"manual\"}}";
    }

    static float Count(int slot) { return *(const float*)(mockline::listRec[slot].b + 0x16C); }

    static int ListedSlot(int id)
    {
        for (int i = 0; i < mockline::kListMax; ++i)
            if (mockline::listUsed[i] && *(const int32_t*)(mockline::listRec[i].b + 0x1C) == id) return i;
        return -1;
    }

    static bool HasRow(const std::vector<PageRow>& rows, const char* labelStart, const char* valuePart = nullptr)
    {
        for (const PageRow& r : rows)
            if (r.label.find(labelStart) == 0 && (!valuePart || r.value.find(valuePart) != std::string::npos)) return true;
        return false;
    }

    // The stand-in sequencer stage manager of the character steered (sense.inc StageManager: part +0xA8 -> +0x18), whose
    // playing handle is the cutscene the game's line routine and its AICondition_IsCutScenePlaying test.
    alignas(16) static uint64_t stagePart[8];
    alignas(16) static uint8_t stageMgr[0x1000];

    static bool InstallStage()
    {
        memset(stagePart, 0, sizeof(stagePart));
        memset(stageMgr, 0, sizeof(stageMgr));
        *(uint64_t*)stageMgr = (uint64_t)g_base + 0x1000;   // a class table: any address in the game's image
        stagePart[0x18 / 8] = (uint64_t)stageMgr;
        mock::comps[1][layout::kCompStage / 8] = (uint64_t)stagePart;
        // the field names no character of its own for scenes: the one steered is asked (the route before 0.7.1)
        if (g_sense.fieldStageKeyOff + 4 <= sizeof(mock::field)) *(uint32_t*)(mock::field + g_sense.fieldStageKeyOff) = 0;
        return g_sense.whyStage && g_sense.stagePlaying + 8 <= sizeof(stageMgr) && g_sense.stageExclA + 8 <= sizeof(stageMgr) &&
               g_sense.stageExclB + 8 <= sizeof(stageMgr);
    }

    static void Cutscene(uint64_t handle) { *(uint64_t*)(stageMgr + g_sense.stagePlaying) = handle; }

    static std::string State()
    {
        WriteState();
        std::string st;
        ReadFileAll(BridgePath(L"state.json"), st);
        return st;
    }

    // A three-line dialogue (Kliff, Oongka, Kliff; lines <id>_1 .. <id>_3) with its own rules (0.7.8 checks).
    static std::string Multi(const std::string& id, const std::string& rest)
    {
        auto line = [](const char* who, const std::string& key, int pause, int dur) {
            return std::string("{\"speaker\":\"") + who + "\",\"lineKey\":\"" + key + "\",\"voice\":\"unique_x\",\"text\":\"" + key +
                   ".\",\"pauseBeforeMs\":" + std::to_string(pause) + ",\"durationMs\":" + std::to_string(dur) + "}";
        };
        return "{\"id\":\"" + id + "\",\"name\":\"" + id + "\",\"enabled\":true,\"steps\":[" + line("Kliff", id + "_1", 0, 2000) + "," +
               line("Oongka", id + "_2", 500, 2000) + "," + line("Kliff", id + "_3", 500, 1000) + "]," + rest + "}";
    }

    // The newest entry of a dialogue's history of plays, or null. Expects g_lock.
    static const PlayRec* LastPlay(const char* id)
    {
        for (const PlayRec& p : g_mem.plays)
            if (p.id == id) return &p;
        return nullptr;
    }
}

// Plugin 0.7.7: the game's own talk holds like a pause - a dialogue in progress sends no next line, goes on after the
// quiet time after the game talked, and says again a line the scene cut short; every timer stands still meanwhile.
static void RunSceneFightChecks(uint8_t* mgr);

static void RunTalkHoldChecks()
{
    using namespace autotest;
    using namespace holdtest;
    Log("self-test part 3za: the game's own talk holds like a pause (cutscenes, talks, inspecting, story lines; plugin 0.7.7)");
    uint8_t* mgr = (uint8_t*)mockline::manager;

    // ---- which talk holds
    {
        Situation s;
        s.hasFloor = true;
        s.style = 7;
        const bool story = GameTalkKind(s, false) == TalkStory && GameTalkKind(s, true) == TalkNone;
        s.style = layout::kStyleAmbient;
        const bool chatter = GameTalkKind(s, false) == TalkNone;
        s.style = layout::kStyleNone;
        s.partner = 0xB0100DB9;
        s.hasCutscene = true;
        s.cutscene = 0x235;
        const bool cut = GameTalkKind(s, false) == TalkCutscene && !strcmp(HoldWords(HoldWhyOfTalk(TalkCutscene)), "a cutscene is running");
        s.cutscene = 0;
        const bool partner = GameTalkKind(s, false) == TalkPartner && !strcmp(HoldWords(HoldWhyOfTalk(TalkPartner)), "talking with someone");
        Check(story && chatter && cut && partner,
              "a cutscene comes first, then the rest in the game's own order; a story line holds unless the line on screen is ours; "
              "background chatter of passers-by never holds (it only keeps new dialogues from starting)");
    }

    mock::Build();
    mock::SetRegions(1, {4});
    mock::SetQuest(layout::kFirstQuest, 5, 111111, 222222);
    mockline::Reset();
    mockline::InstallHold();
    const bool stage = InstallStage();
    refreshSpeakers = true;
    Load(Dialogue() + "," + Conv("often", "Kliff", "\"trigger\":{\"kind\":\"interval\",\"minMinutes\":2,\"maxMinutes\":2}") + "," +
         Conv("one", "Kliff", "\"trigger\":{\"kind\":\"manual\"}"));
    Arrive();
    Check(stage && !g_hold.holding && !g_hold.talk, "in play, with the stand-in sequencer in place, nothing holds");

    // The current field can name a scene object unconnected to the character map.
    // Only its owner has a stage component. Exercise the lookup and the hold, and
    // reject a retired object or a record that no longer matches its bucket.
    if (g_sense.fieldStage && g_sense.fieldStageKeyOff + 4 <= sizeof(mock::field))
    {
        const uintptr_t savedTable = g_sense.stageTableGlobal;
        const uint32_t key = 0x10006201;
        alignas(16) uint64_t root[4] = {}, table[3] = {}, map[24] = {}, rec[2] = {}, obj[32] = {}, owner[16] = {}, parts[32] = {};
        uint32_t bucket[64] = {1, 0, key, 0};
        uintptr_t records[] = {(uintptr_t)rec};
        uintptr_t slot = (uintptr_t)root;
        root[2] = (uintptr_t)table;
        table[1] = (uintptr_t)map;
        map[layout::kBucketCount / 8] = 0x100000001ULL;
        map[layout::kBuckets / 8] = (uintptr_t)bucket;
        map[layout::kRecords / 8] = (uintptr_t)records;
        rec[0] = (uint64_t)key << 32;
        rec[1] = (uintptr_t)obj;
        obj[0xD0 / 8] = (uintptr_t)owner;
        owner[0] = g_base + 0x1000;
        owner[0x68 / 8] = (uintptr_t)parts;
        parts[0xA8 / 8] = (uintptr_t)stagePart;
        g_sense.stageTableGlobal = (uintptr_t)&slot;
        auto& fieldKey = *(uint32_t*)(mock::field + g_sense.fieldStageKeyOff);
        fieldKey = key;
        mock::comps[1][layout::kCompStage / 8] = 0;
        const bool retired = !FieldStageOwner(key);
        ((uint8_t*)obj)[0x5E] = 4;
        rec[0] = 0;
        const bool stale = !FieldStageOwner(key);
        rec[0] = (uint64_t)key << 32;
        Cutscene(0x235);
        Step(250);
        const bool blocked = g_hold.talk == TalkCutscene && StageManager(0) == (uintptr_t)stageMgr;
        Cutscene(0);
        Step(250);
        Check(retired && stale && blocked && !g_hold.holding,
              "the field scene owner holds dialogue until its scene ends even with no stage on the played character");
        fieldKey = 0;
        mock::comps[1][layout::kCompStage / 8] = (uint64_t)stagePart;
        g_sense.stageTableGlobal = savedTable;
    }

    // ---- the timers stand still during a cutscene
    Steps(6, 10000);                                       // one minute of the two
    const DWORD playBefore = PlayClockNow();
    Cutscene(0x235);
    Step(250);
    {
        Guard lk(g_lock);
        std::vector<PageRow> rows;
        PageRows(TabNow, rows);
        Check(g_hold.holding && g_hold.talk == TalkCutscene && !g_hold.stands && g_hold.why == HoldCutscene && HasRow(rows, "Holding: a cutscene is running") &&
                  HasRow(rows, "Game paused or in a menu", "no") && HasRow(rows, "The game is talking", "yes: a cutscene is running"),
              "a cutscene is seen at the next reading: the Now list says first 'Holding: a cutscene is running' (the game is not paused, it is talking)");
    }
    {
        const std::string st = State();
        Check(st.find("\"inPlay\":false,\"why\":\"a cutscene is running\"") != std::string::npos &&
                  st.find("\"hold\":{\"holding\":true,\"why\":\"a cutscene is running\",\"whyKey\":\"cutscene\",\"kind\":\"talk\"") != std::string::npos &&
                  st.find("\"hold_talk\"") != std::string::npos,
              "state.json says it: now.inPlay false, now.hold with whyKey 'cutscene' and kind 'talk'; the plugin supports 'hold_talk'");
    }
    Steps(30, 10000);                                      // a five-minute cutscene
    const DWORD playDuring = PlayClockNow();
    Check(Said("often") == 0 && playDuring - playBefore <= 300, "five minutes of cutscene: the automatic player's clock stood still, so the timer did not run out");
    Cutscene(0);
    Step(250);
    Steps(5, 10000);                                       // 50 s of play: 10 s of the two minutes are still left
    Check(Said("often") == 0 && !g_hold.holding, "after the cutscene the timer goes on where it stood: 50 seconds later it still has 10 seconds left");
    Steps(2, 10000);
    Check(Said("often") == 1, "and then its dialogue plays");
    Finish();
    Load(Dialogue() + "," + Conv("one", "Kliff", "\"trigger\":{\"kind\":\"manual\"}"));   // no timer in the way of what follows
    Arrive();

    // Beatrice: manual playback requested on a paused map. A scripted line takes
    // the floor on the first situation update after closing it.
    char msg[200];
    mockline::Reset();
    mockline::SetPaused(true);
    Step(250);
    ConvStart("one", msg, sizeof(msg));
    Step(250);
    mockline::SetPaused(false);
    Step(100);
    const bool beforeTalk = g_play.active && !Said("one");
    Cutscene(0x235);
    Step(250);
    Check(beforeTalk && g_cut.active && !Said("one"),
          "Play now from the map lets a queued game scene take the floor before sending its first line");
    Cutscene(0);
    Step(250);
    // A second manual request must respect the remainder of the quiet time too.
    ConvStart("one", msg, sizeof(msg));
    Step(450);
    const bool quiet = g_play.active && g_play.holding && !Said("one");
    Steps(11, 1000);
    Check(quiet && Said("one") == 1, "a fresh Play now just after scripted talk waits for quiet, then plays once");
    Finish();

    // ---- a dialogue in progress (0.7.8): a cutscene cuts it off; after a short one it plays again from its first line
    mockline::Reset();
    Check(ConvStart("hd", msg, sizeof(msg)), "a three-line dialogue starts (by hand)");
    Step(50);
    const int first = mockline::nextId - 1;
    Step(600);
    Cutscene(0x276);
    mockline::ListRemove(first);                           // the scene takes the lines on screen off
    Step(100);
    Steps(3, 10000);
    {
        Guard lk(g_lock);
        std::vector<PageRow> rows;
        PageRows(TabNow, rows);
        Check(g_cut.active && !g_play.active && g_cut.line == 1 && g_cut.total == 3 && g_cut.talk == TalkCutscene && g_cut.how == HowHand &&
                  mockline::shown.size() == 1 && !strncmp(g_status, "Cut off by a cutscene at line 1 of 3", 36) &&
                  HasRow(rows, "Holding: a cutscene is running", "a dialogue in progress is cut off") &&
                  HasRow(rows, "Cut off: Hold dialogue", "by a cutscene at line 1 of 3; plays again from the start once the game is quiet, if the interruption ends within 30 s"),
              "a cutscene cuts the dialogue off at line 1 of 3: it is stopped, not held; the Now list and the status say so, and how long the cutscene may still last");
    }
    {
        const std::string st = State();
        Check(st.find("\"playing\":null,\"cutOff\":{\"id\":\"hd\",\"name\":\"Hold dialogue\",\"how\":\"hand\",\"by\":\"a cutscene\",\"line\":1,\"of\":3,"
                      "\"interruptedSeconds\":30,\"limitSeconds\":60,\"willSkip\":false,\"state\":\"waitingForGame\"") != std::string::npos &&
                  st.find("\"replay_cut_off\"") != std::string::npos,
              "state.json: nothing is playing; 'cutOff' names the dialogue, where it was cut off, by what, for how long so far; the plugin supports 'replay_cut_off'");
    }
    Cutscene(0);
    Step(250);
    Steps(9, 1000);
    {
        Guard lk(g_lock);
        std::vector<PageRow> rows;
        PageRows(TabNow, rows);
        Check(g_cut.active && g_cut.phase == CutQuietTime && Said("h1") == 1 &&
                  HasRow(rows, "Cut off: Hold dialogue", "plays again from the start after the quiet time after the game talked, 1 s left"),
              "the cutscene is over: the dialogue waits the quiet time after the game talked (10 s here); the Now list counts it down");
    }
    Step(1000);
    {
        Guard lk(g_lock);
        const PlayRec& p = g_mem.plays[0];
        Check(!g_cut.active && g_play.active && g_play.how == HowHand && g_play.restarts == 1 && Said("h1") == 2 && p.id == "hd" && p.result == PlayCutOff &&
                  p.how == HowHand && p.reason == "by a cutscene at line 1 of 3; played again from the start (the interruption lasted 30 s)",
              "then it plays again from its first line (a play by hand checks no rules); its history says 'cut off by the game: by a cutscene at line 1 of 3; "
              "played again from the start'");
    }
    Steps(20, 500);
    {
        Guard lk(g_lock);
        Check(Said("h2") == 1 && Said("h3") == 1 && !g_play.active && !strncmp(g_status, "Finished", 8) && g_mem.plays[0].result == PlayPlayed,
              "and through to its end, once");
    }

    // ---- a talk with someone while a line is said: the line is stopped, the dialogue cut off and played again from its first line
    mockline::Reset();
    ConvStart("hd", msg, sizeof(msg));
    Step(50);
    Step(2400);
    Step(100);
    Step(500);
    Step(500);
    const int stopsBefore = mockline::stops;
    *(uint32_t*)(mgr + layout::kMgrPartner) = 0xB0100DB9;
    Step(100);
    {
        Guard lk(g_lock);
        std::vector<PageRow> rows;
        PageRows(TabNow, rows);
        Check(Said("h2") == 1 && g_cut.active && g_cut.line == 2 && g_cut.talk == TalkPartner && mockline::stops == stopsBefore + 1 &&
                  HasRow(rows, "Holding: talking with someone") && !strncmp(g_status, "Cut off by a talk with someone at line 2 of 3", 45),
              "talking with someone cuts it off too, at line 2 of 3: the line the game was still saying is stopped (it would have gone on)");
    }
    Steps(20, 1000);
    *(uint32_t*)(mgr + layout::kMgrPartner) = 0;
    Step(100);
    Steps(9, 1000);
    Check(Said("h1") == 1 && Said("h3") == 0, "after the talk the quiet time after the game talked comes first");
    Step(1000);
    Steps(20, 500);
    {
        Guard lk(g_lock);
        Check(Said("h1") == 2 && Said("h2") == 2 && Said("h3") == 1 && !g_play.active && !strncmp(g_status, "Finished", 8),
              "then the whole dialogue again from its first line (a monologue or a dialogue alike), to its end");
    }

    // ---- a long cutscene: the dialogue started by hand is not played again
    mockline::Reset();
    ConvStart("hd", msg, sizeof(msg));
    Step(50);
    Step(600);
    Cutscene(0x223);
    Step(100);
    Steps(7, 10000);
    {
        Guard lk(g_lock);
        std::vector<PageRow> rows;
        PageRows(TabNow, rows);
        Check(g_cut.active && g_cut.tooLong &&
                  HasRow(rows, "Cut off: Hold dialogue", "not played again once the game is quiet (the interruption has lasted over 1 min) - not counted as played"),
              "a cutscene longer than the setting (60 s): the Now list says the dialogue will not be played again");
    }
    {
        const std::string st = State();
        Check(st.find("\"interruptedSeconds\":70,\"limitSeconds\":60,\"willSkip\":true,\"state\":\"skipping\"") != std::string::npos,
              "state.json: cutOff.willSkip true, state 'skipping'");
    }
    Cutscene(0);
    Step(250);
    {
        Guard lk(g_lock);
        const PlayRec& p = g_mem.plays[0];
        Check(!g_cut.active && !g_play.active && p.id == "hd" && p.result == PlayCutOff && p.how == HowHand &&
                  p.reason == "by a cutscene at line 1 of 3; not played again (the interruption lasted 1 min 10 s)" &&
                  !strcmp(g_status, "Not played again: Hold dialogue (the interruption lasted 1 min 10 s) - not counted as played"),
              "once the cutscene is over it is dropped, with the reason in its history and the status: 'not played again (the interruption lasted 1 min 10 s)'");
    }
    Steps(12, 1000);
    Check(Said("h1") == 1, "and it does not play");

    // ---- a cutscene that begins as the last line is ending: the dialogue counts as played through
    mockline::Reset();
    ConvStart("hd", msg, sizeof(msg));
    Step(50);
    for (int i = 0; i < 40 && Said("h3") == 0; ++i) Step(250);
    Step(700);
    Cutscene(0x276);
    Step(100);
    {
        Guard lk(g_lock);
        Check(Said("h3") == 1 && !g_cut.active && !g_play.active && !strncmp(g_status, "Finished", 8) && g_mem.plays[0].result == PlayPlayed,
              "a cutscene that begins with under a second of the last line left does not cut the dialogue off: it counts as played through");
    }
    Cutscene(0);
    Steps(2, 6000);

    // ---- inspecting holds; chatter does not
    mock::knowPart[2][layout::kKnowInspect / 8] = 0x1234;
    Step(250);
    Check(g_hold.holding && g_hold.why == HoldInspect && !strcmp(HoldWords(g_hold.why), "inspecting something"), "inspecting something holds too");
    mock::knowPart[2][layout::kKnowInspect / 8] = 0;
    Step(250);
    Steps(2, 6000);
    mgr[layout::kMgrStyle] = layout::kStyleAmbient;
    const DWORD playChatter = PlayClockNow();
    mockline::Reset();
    ConvStart("one", msg, sizeof(msg));
    Step(250);
    Step(250);
    {
        Guard lk(g_lock);
        Check(!g_hold.holding && !g_play.holding && !g_cut.active && Said("one") == 1 && PlayClockNow() - playChatter >= 400,
              "background chatter of passers-by does not hold and cuts nothing off: the clock runs and a dialogue started by hand is said");
    }
    mgr[layout::kMgrStyle] = layout::kStyleNone;
    Finish();

    // ---- a story line: ours on screen is not the game's talk; the game's own between two of our lines cuts the dialogue off
    mockline::Reset();
    ConvStart("hd", msg, sizeof(msg));
    Step(50);
    mgr[layout::kMgrStyle] = kLineLooks[LineLookIndex()].style;    // the game shows our line, as Kliff's
    *(uint32_t*)(mgr + layout::kMgrSpeaker) = 102;
    Step(1000);
    const bool oursFree = !g_hold.holding && !g_cut.active && g_play.active;
    Step(1300);
    Step(100);                                             // the game is done with it; its look stays a moment
    const bool leftoverFree = !g_hold.holding && !g_cut.active;
    mgr[layout::kMgrStyle] = 7;                            // a quest line of someone else, in the wait before our next line
    *(uint32_t*)(mgr + layout::kMgrSpeaker) = 0xB0100DB9;
    Step(250);
    Step(1000);
    {
        Guard lk(g_lock);
        Check(oursFree && leftoverFree && g_hold.why == HoldStoryLine && g_cut.active && g_cut.talk == TalkStory && g_cut.line == 2 && Said("h2") == 0,
              "our own line on screen does not hold, nor what is left of it; a story line of the game's in the wait before our next line cuts the "
              "dialogue off (at line 2 of 3, the next one)");
    }
    mgr[layout::kMgrStyle] = layout::kStyleNone;
    *(uint32_t*)(mgr + layout::kMgrSpeaker) = 0;
    Steps(11, 1000);
    Check(Said("h1") == 2 && Said("h2") == 0, "after the quiet time it plays again from its first line");
    ConvStop("");
    Step(100);

    // ---- a cut-off dialogue that keeps waiting (here: the game paused after a cutscene) is not played again after 30 minutes
    mockline::Reset();
    ConvStart("hd", msg, sizeof(msg));
    Step(50);
    Cutscene(0x223);
    Step(250);
    mockline::SetPaused(true);
    Step(100);
    g_clockSkew += 31 * 60 * 1000;
    Step(250);
    {
        Guard lk(g_lock);
        Check(!g_cut.active && !g_play.active && strstr(g_status, "Not played again: Hold dialogue (it waited 31 min for the game to be quiet)"),
              "a dialogue cut off and waiting for more than 30 minutes in all is not played again, and says why");
    }
    mockline::SetPaused(false);
    Cutscene(0);
    Steps(3, 6000);
    RunSceneFightChecks(mgr);
    mock::comps[1][layout::kCompStage / 8] = 0;
    Step(250);
}

// Plugin 0.5.0 (the user's report: Damiane said nothing in the fight after Beatrice is found): a scene that keeps the talking
// to itself for a whole fight you play. The stand-in game shows only lines that belong to the scene, as the game does.
static void RunSceneFightChecks(uint8_t* mgr)
{
    using namespace autotest;
    using namespace holdtest;
    Log("self-test part 3za2: a fight you play inside a scripted scene is play, not talk (plugin 0.5.0)");
    const uint64_t scene = 0x520;
    auto exclusive = [](uint64_t h) { *(uint64_t*)(stageMgr + g_sense.stageExclA) = h; };
    uint64_t& floor = *(uint64_t*)(mgr + 0x98);
    auto scenesOf = [](const char* key) {
        std::string s;
        for (const mockline::Shown& x : mockline::shown)
            if (x.voiceFile == std::string("unique_x_") + key) s += std::to_string(x.scene) + " ";
        return s;
    };
    mockline::Reset();
    exclusive(0);
    Cutscene(0);
    floor = 0;
    Load(Conv("bea", "Kliff", "\"trigger\":{\"kind\":\"in_combat\",\"minSeconds\":3,\"maxSeconds\":3},\"when\":{\"combat\":\"fighting\"}") + "," +
         Conv("one", "Kliff", "\"trigger\":{\"kind\":\"manual\"}"));
    Arrive();
    char msg[200];
    ConvStart("one", msg, sizeof(msg));
    Steps(4, 700);
    Check(scenesOf("one") == "0 ", "outside any scene a line belongs to none");

    // the scene: first its cutscene, then you stand in it, then its enemies attack
    Cutscene(scene);
    exclusive(scene);
    mockline::onlyScene = scene;
    mock::SetFight(1, true);
    Steps(8, 1000);
    const bool cutHolds = g_hold.talk == TalkCutscene && Said("bea") == 0;
    mock::SetFight(1, false);
    Cutscene(0);
    Steps(25, 1000);
    const bool standHolds = g_hold.talk == TalkExclusiveScene && Said("bea") == 0;
    mock::SetFight(1, true);
    Step(250);
    const bool fightFree = !g_hold.holding && !g_hold.talk;
    Check(cutHolds && standHolds && fightFree,
          "the scene's cutscene holds, even with a fight going on, and so does the scene while you do not fight; from the fight on nothing holds");
    Steps(16, 1000);
    Check(Said("bea") >= 1 && scenesOf("bea").find(std::to_string(scene)) == 0 && mockline::nextId > 101,
          "the dialogue for a fight plays in it, and its line goes to the game as part of the scene, the only kind the game shows there");
    Check(std::all_of(mockline::shown.begin(), mockline::shown.end(), [&](const mockline::Shown& l) { return l.scripted == (l.scene ? 0 : 1); }),
          "a line that belongs to a scene goes without the mark of a scripted remark, as the scene's own do; any other keeps it");
    Check(floor == scene && !g_hold.holding, "the floor is the scene's from then on, as after its enemies' shouts: that does not hold either");
    Finish();

    // someone of the scene says a story line in the fight: that is the game's own talk
    mgr[layout::kMgrStyle] = 0;
    *(uint32_t*)(mgr + layout::kMgrSpeaker) = 0xB0101DE4;
    Steps(4, 1000);
    const bool storyHolds = g_hold.talk == TalkStory;
    mgr[layout::kMgrStyle] = layout::kStyleNone;
    *(uint32_t*)(mgr + layout::kMgrSpeaker) = 0;
    Step(250);
    const bool storyOver = !g_hold.talk;
    floor = 0x77;                                          // another sequence has the floor
    Step(250);
    const bool otherHolds = g_hold.talk == TalkScriptedTalk;
    floor = scene;
    Step(250);
    Check(storyHolds && storyOver && otherHolds && !g_hold.talk, "a story line in that fight still holds, and so does another scene's talk");

    // the end: a short gap is still the fight, a long one is not; a new cutscene holds at once
    mock::SetFight(1, false);
    Steps(15, 1000);
    const bool gapFree = !g_hold.talk;
    Steps(7, 1000);
    const bool overHolds = g_hold.talk == TalkExclusiveScene;
    mock::SetFight(1, true);
    Step(250);
    const bool again = !g_hold.talk;
    Cutscene(scene);
    Step(250);
    Check(gapFree && overHolds && again && g_hold.talk == TalkCutscene,
          "15 s without a sign of the fight still count as the fight, over 20 s do not; the scene's next cutscene holds at once");
    {
        // a refusal there is not blamed on the scene our line belonged to
        RefusalFacts f;
        f.have = f.stageSeen = f.managerSeen = true;
        f.exclusiveStage = f.floor = scene;
        const std::string without = RefusalWords(f, "Damiane");
        f.lineScene = scene;
        f.inspecting = 1;
        const std::string with = RefusalWords(f, "Damiane");
        Check(without == "an exclusive scene is running" && with == "you are inspecting something", "a refused line names the scene as the reason only if it did not belong to it");
    }
    mock::SetFight(1, false);
    Cutscene(0);
    exclusive(0);
    floor = 0;
    mockline::Reset();
    Steps(3, 6000);
    Check(!g_hold.talk, "the scene is over: nothing holds");
}

// Plugin 0.7.8: a dialogue the game's own talk cuts off - played again from its first line after a short interruption, if
// every rule checked when its moment came still holds; else skipped this time, without counting as played.
static void RunCutOffChecks()
{
    using namespace autotest;
    using namespace holdtest;
    Log("self-test part 3zb: a dialogue the game cuts off plays again from the start, or is skipped this time without counting as played (plugin 0.7.8)");
    mock::Build();
    mock::SetRegions(1, {4});
    mock::SetQuest(layout::kFirstQuest, 5, 111111, 222222);
    mockline::Reset();
    mockline::InstallHold();
    InstallStage();
    refreshSpeakers = true;
    const std::string every = "\"trigger\":{\"kind\":\"interval\",\"minMinutes\":1,\"maxMinutes\":1}";
    // a second at a time until the line `key` was said `times` times (at most 3 minutes)
    auto saidTimes = [](const char* key, int times) {
        for (int i = 0; i < 180 && Said(key) < times; ++i) Step(1000);
        return Said(key) == times;
    };
    // until the dialogue is over and the automatic player took note
    auto finishes = []() {
        for (int i = 0; i < 60; ++i)
        {
            {
                Guard lk(g_lock);
                if (!g_play.active && !g_cut.active) break;
            }
            Step(250);
        }
        Step(250);
        Guard lk(g_lock);
        return !g_play.active && !g_cut.active;
    };

    // ---- the setting: the web tool's default, the player's own, the files, the Settings list
    {
        auto parsed = [](const char* defaults) -> int {
            std::vector<Conversation> list;
            AutoSettings def;
            def.replayCutSec = -1;
            char why[200];
            const std::string text = std::string("{\"contract\":2,\"defaults\":{") + defaults + "},\"conversations\":[]}";
            return ParseConversations(text, list, why, sizeof(why), &def) ? def.replayCutSec : -2;
        };
        Check(parsed("\"autoPlay\":true") == 60 && parsed("\"replayCutOffWithinSeconds\":45") == 45 && parsed("\"replayCutOffWithinSeconds\":9999") == 600 &&
                  parsed("\"replayCutOffWithinSeconds\":-3") == 0,
              "the web tool's default 'replayCutOffWithinSeconds' is read (60 when it is not given) and kept within 0 to 600 seconds");
    }
    Load(Multi("g1", "\"trigger\":{\"kind\":\"manual\"}"));
    {
        Guard lk(g_lock);
        Check(EffectiveSettings().replayCutSec == 60 && !g_player.hasReplayCut, "without a choice of the player's it follows the web tool");
    }
    Check(SetSettingByName("replayCutOffWithinSeconds", 45, false, false) && !SetSettingByName("replayCutOffWithinSeconds", 1, true, true),
          "the player (or the web tool's set_setting) can set it: a number, not a switch");
    {
        std::string before;
        const bool had = ReadFileAll(BridgePath(L"settings.json"), before);
        SaveSettings();
        std::string text;
        ReadFileAll(BridgePath(L"settings.json"), text);
        {
            Guard lk(g_lock);
            g_player = PlayerSettings();
        }
        LoadSettings();
        WriteState();
        std::string state;
        ReadFileAll(BridgePath(L"state.json"), state);
        {
            Guard lk(g_lock);
            Check(text.find("\"replayCutOffWithinSeconds\": 45") != std::string::npos && g_player.hasReplayCut && EffectiveSettings().replayCutSec == 45 &&
                      state.find("\"chanceScalePercent\":100,\"replayCutOffWithinSeconds\":45,") != std::string::npos,
                  "the player's choice is kept in the plugin's own settings file, read back, and told to the web tool in state.json's 'settings'");
        }
        DeleteFileW(BridgePath(L"state.json").c_str());
        if (had) WriteFileAtomic(L"settings.json", before);
        else DeleteFileW(BridgePath(L"settings.json").c_str());
    }
    SetSettingByName("replayCutOffWithinSeconds", 9999, false, false);
    {
        Guard lk(g_lock);
        const int high = EffectiveSettings().replayCutSec;
        std::vector<PageRow> rows;
        PageRows(TabSettings, rows);
        int row = -1;
        for (size_t i = 0; i < rows.size(); ++i)
            if (rows[i].label == "Replay a cut-off dialogue if the interruption lasted at most") row = (int)i;
        const std::string v600 = row >= 0 ? rows[row].value : "";
        PageActivate(TabSettings, row, +1);              // Enter at the top comes round to 0
        PageRows(TabSettings, rows);
        const std::string v0 = row >= 0 ? rows[row].value : "";
        const int zero = EffectiveSettings().replayCutSec;
        for (int i = 0; i < 5; ++i) PageActivate(TabSettings, row, +1);
        const int sixty = EffectiveSettings().replayCutSec;
        PageActivate(TabSettings, row, -1);
        const int fortyFive = EffectiveSettings().replayCutSec;
        Check(high == 600 && row == 5 && v600 == "10 minutes" && zero == 0 && v0 == "never (0 seconds)" && sixty == 60 && fortyFive == 45,
              "never above 10 minutes; in Settings it is the row below 'Wait for a quiet moment at most': Enter steps it up (10 minutes comes round to "
              "'never (0 seconds)'), Left down");
        Check(row >= 0 && SelectedRowHelp(TabSettings, row) ==
                              "A dialogue cut off by a cutscene or the game's talk plays again from the start if that lasted at most this long; else it is skipped (not counted).",
              "its sentence at the bottom says what it does, in plain words");
        g_player = PlayerSettings();
        InterlockedExchange(&g_settingsDirty, 0);
    }

    // ---- a short cutscene: played again from its first line; until it is played through, nothing of a play is noted
    mockline::Reset();
    Load(Multi("a1", every + ",\"repeat\":{\"mode\":\"once\"},\"setFlags\":[\"a1_done\"]"), 90);
    Arrive();
    const bool aStarted = saidTimes("a1_1", 1);
    for (int i = 0; i < 20 && Said("a1_2") == 0; ++i) Step(250);
    Step(500);
    Cutscene(0x276);
    Step(100);
    {
        Guard lk(g_lock);
        Check(aStarted && Said("a1_2") == 1 && g_cut.active && g_cut.automatic && g_cut.how == HowAuto && g_cut.line == 2 && PlayedCount("a1") == 0 &&
                  !FlagOn("a1_done") && g_dir.lastTryAt.find("a1") == g_dir.lastTryAt.end() && !g_dir.anyAutoYet,
              "an automatic dialogue cut off by a cutscene at line 2 of 3: nothing of a play is noted - not its count ('once'), not its own wait, not the "
              "gap between dialogues, not its flags");
    }
    Steps(2, 10000);
    Cutscene(0);
    Step(250);
    Steps(10, 1000);
    {
        Guard lk(g_lock);
        const PlayRec* p = LastPlay("a1");
        Check(Said("a1_1") == 2 && g_play.active && p && p->result == PlayCutOff && p->how == HowAuto &&
                  p->reason == "by a cutscene at line 2 of 3; played again from the start (the interruption lasted 20 s)" && !g_dir.recent.empty() &&
                  g_dir.recent[0].what == "cut off by a cutscene at line 2 of 3; playing it again from the start",
              "20 s of cutscene, then the quiet time: its rules still hold, so it plays again from its first line; its history and the Now list say so");
    }
    const bool aDone = finishes();
    {
        Guard lk(g_lock);
        const PlayRec* p = LastPlay("a1");
        Check(aDone && Said("a1_2") == 2 && Said("a1_3") == 1 && PlayedCount("a1") == 1 && FlagOn("a1_done") && p && p->result == PlayPlayed && g_dir.anyAutoYet,
              "played through this time, it counts as played (its one time) and sets its flag");
    }

    // ---- a long cutscene: skipped this time, not counted as played; it comes again when its moment comes
    mockline::Reset();
    Load(Multi("b1", every + ",\"repeat\":{\"mode\":\"once\"},\"setFlags\":[\"b1_done\"]"), 90);
    Arrive();
    const bool bStarted = saidTimes("b1_1", 1);
    Step(500);
    Cutscene(0x235);
    Step(100);
    Steps(7, 10000);
    {
        Guard lk(g_lock);
        std::vector<PageRow> rows;
        PageRows(TabNow, rows);
        Check(bStarted && g_cut.active && g_cut.tooLong &&
                  HasRow(rows, "Cut off: b1",
                         "by a cutscene at line 1 of 3; skipped this time once the game is quiet (the interruption has lasted over 1 min) - not counted as played"),
              "a cutscene past the setting (60 s): the Now list says the dialogue will be skipped this time");
    }
    Cutscene(0);
    Step(250);
    {
        Guard lk(g_lock);
        const PlayRec* p = LastPlay("b1");
        Check(!g_cut.active && !g_play.active && p && p->result == PlayCutOff &&
                  p->reason == "by a cutscene at line 1 of 3; skipped this time (the interruption lasted 1 min 10 s); it comes again when its moment comes" &&
                  PlayedCount("b1") == 0 && !FlagOn("b1_done") && g_dir.lastTryAt.find("b1") == g_dir.lastTryAt.end() && !g_dir.anyAutoYet &&
                  !g_dir.recent.empty() && g_dir.recent[0].what == "skipped this time (the interruption lasted 1 min 10 s) - not counted as played" &&
                  !strcmp(g_status, "Skipped this time: b1 (the interruption lasted 1 min 10 s) - not counted as played"),
              "once the cutscene is over it is skipped this time ('cut off by the game, not counted as played: by a cutscene at line 1 of 3; skipped this "
              "time (the interruption lasted 1 min 10 s); it comes again when its moment comes'): no count used, no own wait, no gap, no flags");
    }
    const bool bAgain = saidTimes("b1_1", 2);
    const bool bDone = finishes();
    {
        Guard lk(g_lock);
        Check(bAgain && bDone && Said("b1_3") == 1 && PlayedCount("b1") == 1 && FlagOn("b1_done"),
              "at its next moment (a minute later on the timers' clock; no 90-second gap in the way) it plays through: its one time was still there to use");
    }

    // ---- its own wait between plays does not start either
    mockline::Reset();
    Load(Multi("c1", every + ",\"repeat\":{\"mode\":\"always\",\"cooldownMinutes\":5}"));
    Arrive();
    const bool cStarted = saidTimes("c1_1", 1);
    Step(500);
    Cutscene(0x235);
    Step(100);
    Steps(7, 10000);
    Cutscene(0);
    Step(250);
    {
        Guard lk(g_lock);
        const Conversation* c1 = FindConv(g_dir, "c1");
        const PlayRec* p = LastPlay("c1");
        Check(cStarted && !g_cut.active && c1 && WaitLeftMs(g_dir, *c1, PlayClockNow()) == 0 && p && p->result == PlayCutOff,
              "a dialogue with 5 minutes between plays, skipped after a long cutscene: its own wait has not started...");
    }
    Check(saidTimes("c1_1", 2), "...so at its next moment, a minute later, it plays");
    finishes();

    // ---- its conditions no longer hold after a short cutscene: skipped this time
    mockline::Reset();
    Load(Multi("d1", every + ",\"when\":{\"flagsSet\":[\"go\"]}"));
    Arrive();
    {
        Guard lk(g_lock);
        SetFlag("go", true);
    }
    const bool dStarted = saidTimes("d1_1", 1);
    Step(500);
    Cutscene(0x276);
    Step(100);
    Steps(2, 10000);
    {
        Guard lk(g_lock);
        SetFlag("go", false);
    }
    Cutscene(0);
    Step(250);
    Steps(10, 1000);
    {
        Guard lk(g_lock);
        const PlayRec* p = LastPlay("d1");
        Check(dStarted && !g_cut.active && !g_play.active && Said("d1_1") == 1 && p && p->result == PlayCutOff && PlayedCount("d1") == 0 &&
                  p->reason == "by a cutscene at line 1 of 3; skipped this time (its conditions no longer hold: a flag is off); it comes again when its moment comes",
              "a short cutscene, but its 'Only if' no longer holds afterwards (its flag went off): skipped this time, not counted as played; the history says why");
    }

    // ---- a rotation's pick: its turn is not used up; the rotation's own conditions are checked again
    mockline::Reset();
    const std::string rot = ",\"rotations\":[{\"id\":\"r_cut\",\"name\":\"Cut rotation\",\"enabled\":true," + every +
                            ",\"when\":{\"flagsClear\":[\"no_rot\"]},\"chancePercent\":100,\"cooldownMinutes\":0,\"order\":\"in_order\"}]";
    const std::string member = "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_cut\"";
    Load(Multi("e1", member) + "," + Multi("e2", member), 0, rot);
    Arrive();
    const bool eStarted = saidTimes("e1_1", 1);
    {
        Guard lk(g_lock);
        Check(eStarted && g_play.pickedBy == "r_cut", "the rotation picks its first dialogue (in order)");
    }
    Step(500);
    Cutscene(0x235);
    Step(100);
    Steps(7, 10000);
    Cutscene(0);
    Step(250);
    {
        Guard lk(g_lock);
        const std::vector<std::string>* used = TurnsOf("r_cut", false);
        const PlayRec* p = LastPlay("e1");
        Check(!g_cut.active && (!used || used->empty()) && g_dir.lastTryAt.find("r_cut") == g_dir.lastTryAt.end() && p && p->result == PlayCutOff &&
                  p->rotation == "r_cut",
              "its pick, skipped after a long cutscene, did not use up its turn: the rotation's turns are as they were and its own wait did not start");
    }
    const bool eAgain = saidTimes("e1_1", 2);
    Check(eAgain && Said("e2_1") == 0, "at the rotation's next moment the same dialogue is picked again (in order), not the next one");
    finishes();
    {
        Guard lk(g_lock);
        const std::vector<std::string>* used = TurnsOf("r_cut", false);
        Check(used && used->size() == 1 && (*used)[0] == "e1", "played through, it has had its turn");
    }
    const bool e2Started = saidTimes("e2_1", 1);
    Step(500);
    Cutscene(0x276);
    Step(100);
    Steps(2, 10000);
    {
        Guard lk(g_lock);
        SetFlag("no_rot", true);
    }
    Cutscene(0);
    Step(250);
    Steps(10, 1000);
    {
        Guard lk(g_lock);
        const PlayRec* p = LastPlay("e2");
        Check(e2Started && !g_cut.active && !g_play.active && Said("e2_1") == 1 && p && p->result == PlayCutOff &&
                  p->reason == "by a cutscene at line 1 of 3; skipped this time (its conditions no longer hold: a flag is on); it comes again when its moment comes",
              "the next pick, cut off by a short cutscene after which the rotation's own 'Only if' no longer holds: skipped this time");
        SetFlag("no_rot", false);
    }

    // ---- with the setting at 0 a cut-off dialogue is never played again
    mockline::Reset();
    Load(Multi("f1", every));
    Arrive();
    SetSettingByName("replayCutOffWithinSeconds", 0, false, false);
    const bool fStarted = saidTimes("f1_1", 1);
    Step(500);
    Cutscene(0x276);
    Step(100);
    Step(5000);
    {
        Guard lk(g_lock);
        std::vector<PageRow> rows;
        PageRows(TabNow, rows);
        Check(fStarted && g_cut.active && g_cut.tooLong &&
                  HasRow(rows, "Cut off: f1", "skipped this time once the game is quiet (playing a cut-off dialogue again is off in Settings)"),
              "with 'Replay a cut-off dialogue if the interruption lasted at most' at 0, even a 5-second cutscene...");
    }
    Cutscene(0);
    Step(250);
    Steps(12, 1000);
    {
        Guard lk(g_lock);
        const PlayRec* p = LastPlay("f1");
        Check(!g_cut.active && Said("f1_1") == 1 && p &&
                  p->reason == "by a cutscene at line 1 of 3; skipped this time (playing a cut-off dialogue again is off in Settings); it comes again when its moment comes",
              "...means it is skipped this time, until its moment comes again");
    }

    // ---- Stop, or another dialogue started, ends the wait of one cut off
    mockline::Reset();
    Load(Multi("s1", "\"trigger\":{\"kind\":\"manual\"}") + "," + Multi("s2", "\"trigger\":{\"kind\":\"manual\"}"));
    Arrive();
    char msg[200];
    ConvStart("s1", msg, sizeof(msg), HowTool);
    Step(50);
    Step(500);
    Cutscene(0x276);
    Step(100);
    bool cut1;
    {
        Guard lk(g_lock);
        cut1 = g_cut.active && g_cut.how == HowTool;
    }
    const bool stopped = ConvStop("");
    {
        Guard lk(g_lock);
        const PlayRec* p = LastPlay("s1");
        Check(cut1 && stopped && !g_cut.active && p && p->how == HowTool && p->reason == "by a cutscene at line 1 of 3; not played again (stopped by hand)",
              "a dialogue played from the web tool is cut off the same way; Stop ends its wait: it is not played again");
    }
    Cutscene(0);
    Step(250);
    Steps(11, 1000);  // let the previous scene's quiet interval expire
    ConvStart("s1", msg, sizeof(msg));
    Step(50);
    Step(500);
    Cutscene(0x276);
    Step(100);
    Cutscene(0);
    Step(250);
    ConvStart("s2", msg, sizeof(msg));
    Step(50);
    {
        Guard lk(g_lock);
        const PlayRec* p = LastPlay("s1");
        Check(!g_cut.active && g_play.active && g_play.conv.id == "s2" && g_play.holding && Said("s2_1") == 0 && p &&
                  p->reason == "by a cutscene at line 1 of 3; not played again (another dialogue was started)",
              "starting another dialogue by hand meanwhile ends it too");
    }
    Steps(11, 1000);
    Check(Said("s2_1") == 1, "the replacement plays once after the quiet time");
    ConvStop("");
    Steps(12, 1000);
    Check(Said("s1_1") == 2, "and the one cut off is not played again");

    {
        Guard lk(g_lock);
        g_player = PlayerSettings();
        g_cut = CutOffWait();
    }
    InterlockedExchange(&g_settingsDirty, 0);
    mock::comps[1][layout::kCompStage / 8] = 0;
    Step(250);
}

static void RunHoldChecks()
{
    using namespace autotest;
    using namespace holdtest;
    Log("self-test part 3y: telling when the game stands still (hold.inc)");
    mock::Build();
    mock::SetRegions(1, {4});
    mock::SetQuest(layout::kFirstQuest, 5, 111111, 222222);
    mockline::Reset();
    mockline::InstallHold();
    refreshSpeakers = true;
    Load(Dialogue() + "," + Conv("one", "Kliff", "\"trigger\":{\"kind\":\"manual\"}") + "," + Conv("w", "controlled", "\"trigger\":{\"kind\":\"manual\"}"));
    Arrive();
    Check(g_hold.known && !g_hold.holding && g_hold.clockOk && g_hold.menuOk && g_hold.loadOk && g_hold.mapOk,
          "in play every way of telling proves itself (the world clock runs with play, the menu time scale is 1, the map is closed) and nothing holds");

    // ---- the pause menu: seen at once through the menu time scale
    mockline::SetPaused(true);
    Step(100);
    Check(g_hold.holding && g_hold.why == HoldMenu, "the pause menu (the menu time scale 0) is seen at the next look: Crimson Dialogue holds");
    Step(600);
    {
        Guard lk(g_lock);
        std::vector<PageRow> rows;
        PageRows(TabNow, rows);
        Check(g_hold.holding && g_hold.why == HoldMenu && g_hold.clock == 0 && g_dirView.paused && HasRow(rows, "Holding: the game is paused or in a menu") &&
                  HasRow(rows, "Game paused or in a menu", "yes: the game is paused or in a menu"),
              "while it lasts the world clock stands too; the Now list says first that Crimson Dialogue holds, and why");
    }
    mockline::SetPaused(false);
    Step(500);
    Check(!g_hold.holding, "back in play the hold is over as soon as the menu closes and the world runs");

    // ---- the world stands without a menu (a hitch, the game stopping in the background)
    mock::worldRuns = false;
    Step(200);
    Step(300);
    Check(g_hold.holding && g_hold.why == HoldStill, "when the world clock stands for half a second without a menu, Crimson Dialogue holds too: 'the game world is standing still'");
    g_testHoldFront = false;
    Step(100);
    Check(g_hold.holding && g_hold.why == HoldBackground, "with the game's window in the background it says so");
    g_testHoldFront = true;
    mock::worldRuns = true;
    Step(500);
    Check(!g_hold.holding, "and it is over when the world runs again");

    // ---- the map, loading
    mock::mapObj[0x41] = 1;
    Step(100);
    Check(g_hold.holding && g_hold.why == HoldMap, "the map's observer mode holds at once, even though the world runs on behind it");
    mock::mapObj[0x41] = 0;
    Step(100);
    mock::loadingObj[layout::kLoadStep] = 5;
    Step(100);
    Check(g_hold.holding && g_hold.why == HoldLoading && g_dirView.loading, "a loading step between 1 and 24 holds: 'loading'");
    mock::loadingObj[layout::kLoadStep] = 0x19;
    Step(100);
    Check(!g_hold.holding, "the map closed and loading done: nothing holds");

    // ---- a dialogue paused in the middle of a line
    Log("self-test part 3z: a dialogue across a pause, the map, and the game's own list of lines");
    char msg[200];
    mockline::Reset();
    Check(ConvStart("hd", msg, sizeof(msg)), "a three-line dialogue starts");
    Step(50);
    Check(mockline::shown.size() == 1 && Said("h1") == 1, "its first line is said");
    const int first = mockline::nextId - 1;
    Step(1000);
    mockline::SetPaused(true);
    Step(100);
    Steps(3, 10000);
    {
        Guard lk(g_lock);
        const int slot = ListedSlot(first);
        Check(g_play.holding && mockline::shown.size() == 1 && slot >= 0 && Count(slot) > 0.9f && Count(slot) < 1.2f && strstr(g_status, "On hold"),
              "30 seconds in the pause menu: no next line is sent; the game keeps the line in its list, its own count standing at about 1.0 of 2.3 s");
        std::vector<PageRow> rows;
        PageRows(TabNow, rows);
        Check(HasRow(rows, "Playing: Hold dialogue", "on hold at line 1 of 3"), "the Now list shows the dialogue on hold, at which line");
        Check(g_play.active && !g_cut.active, "a pause never cuts a dialogue off (0.7.8): it is held where it is");
    }
    WriteState();
    {
        std::string st;
        ReadFileAll(BridgePath(L"state.json"), st);
        Check(st.find("\"inPlay\":false,\"why\":\"the game is paused or in a menu\"") != std::string::npos &&
                  st.find("\"hold\":{\"holding\":true,\"why\":\"the game is paused or in a menu\",\"whyKey\":\"menu\"") != std::string::npos &&
                  st.find("\"worldClock\":\"still\"") != std::string::npos && st.find("\"menuTimeScale\":0.00") != std::string::npos &&
                  st.find("\"state\":\"onHold\",\"holdWhy\":\"the game is paused or in a menu\"") != std::string::npos &&
                  st.find("\"hold\",\"follow_lines\"") != std::string::npos,
              "state.json says it too: now.inPlay false with the reason, now.hold with each signal, playing.state 'onHold'; supports 'hold' and 'follow_lines'");
    }
    mockline::SetPaused(false);
    Step(100);
    Step(1000);
    {
        Guard lk(g_lock);
        Check(!g_play.holding && mockline::shown.size() == 1 && ListedSlot(first) >= 0,
              "back in play the game goes on with the same line where it stood (it is not said again), and the next line does not come early");
    }
    Step(200);
    Step(100);
    Check(mockline::shown.size() == 1, "the game is done with it: now the next line's own wait (0.5 s) begins");
    Step(500);
    Check(mockline::shown.size() == 2 && Said("h2") == 1, "then the second line is said");

    // ---- the map: the world ran on behind it, so the line went on unheard: it is said again
    const int stopsBefore = mockline::stops;
    Step(500);
    mock::mapObj[0x41] = 1;
    Step(100);
    Step(1500);
    mock::mapObj[0x41] = 0;
    Step(100);
    Step(300);
    Check(mockline::shown.size() == 3 && Said("h2") == 2 && mockline::stops == stopsBefore + 1,
          "a line the game went on with while the map was open (1.6 s unheard) is cut and said again after the map");
    Step(2300);
    Step(100);
    Step(500);
    Check(mockline::shown.size() == 4 && Said("h3") == 1, "after the line said again the dialogue goes on");
    Step(1300);
    Step(100);
    {
        Guard lk(g_lock);
        Check(!g_play.active && !strncmp(g_status, "Finished", 8), "and finishes once the game is done with its last line");
    }

    // ---- a pause in the wait between two lines
    ConvStart("hd", msg, sizeof(msg));
    Step(50);
    const size_t shownA = mockline::shown.size();
    Step(2300);
    Step(100);
    mockline::SetPaused(true);
    Step(400);
    Step(20000);
    mockline::SetPaused(false);
    Step(100);
    Check(mockline::shown.size() == shownA, "the wait between two lines counts only while the game plays: 20 seconds paused do not use it up");
    Step(400);
    Check(mockline::shown.size() == shownA + 1, "the rest of it after the pause, then the next line");
    ConvStop("");
    Step(100);

    // ---- the game's list cannot be read: the recording's length, counted while the game plays
    g_holdApi.lines = false;
    mockline::Reset();
    ConvStart("one", msg, sizeof(msg));
    Step(50);
    Step(600);
    mockline::SetPaused(true);
    Step(100);
    Step(5000);
    mockline::SetPaused(false);
    Step(100);
    Step(400);
    {
        Guard lk(g_lock);
        Check(g_play.active && g_play.followByLength, "when the game's list of lines cannot be read, the plugin goes by the recording's length (1.3 s)...");
    }
    Step(300);
    {
        Guard lk(g_lock);
        Check(!g_play.active && !strncmp(g_status, "Said", 4), "...counted only while the game plays (5 s of pause did not count)");
    }
    g_holdApi.lines = true;

    // ---- the game seems to keep a line for ever: the dialogue does not hang
    mockline::Reset();
    mockline::listKeep = true;
    ConvStart("one", msg, sizeof(msg));
    Step(50);
    Steps(11, 1000);
    {
        Guard lk(g_lock);
        Check(g_play.active && g_play.following, "a line the game still lists 11 s after it took it (its length 1.3 s) is waited for a little longer...");
    }
    Step(500);
    {
        Guard lk(g_lock);
        Check(!g_play.active && !strncmp(g_status, "Said", 4), "...but not for ever: 10 s past its length the dialogue goes on without it, and the log says so");
    }
    mockline::Reset();

    // ---- a pause that lasts very long
    ConvStart("hd", msg, sizeof(msg));
    Step(50);
    mockline::SetPaused(true);
    Step(100);
    g_clockSkew += 31 * 60 * 1000;
    Step(100);
    {
        Guard lk(g_lock);
        Check(!g_play.active && strstr(g_status, "held for 30 minutes"), "a dialogue on hold for more than 30 minutes in one go stops, and says why");
    }
    mockline::SetPaused(false);
    Step(500);

    // ---- the automatic player's waits stand still too
    mockline::Reset();
    mockline::SetPaused(true);
    Step(100);
    {
        Guard lk(g_lock);
        g_testFire.push_back("w");
    }
    Step(300);
    Step(30000);
    {
        Guard lk(g_lock);
        Check(g_dirView.waiting.size() == 1 && !strcmp(g_dirView.waiting[0].blockedBy, "the game is paused or in a menu") && Said("w") == 0,
              "a dialogue waiting for a quiet moment waits through 30 s of pause (it may wait 20 s): the wait stands still while paused");
    }
    mockline::SetPaused(false);
    Step(300);
    Check(Said("w") == 1, "back in play it starts");
    Finish();
    mock::worldSlot = 0;                         // a load
    Step(1000);
    mock::worldSlot = (uint64_t)mock::world;
    Step(300);
    Step(3000);
    mockline::SetPaused(true);
    Step(100);
    Step(60000);
    mockline::SetPaused(false);
    Step(100);
    {
        Guard lk(g_lock);
        Check(g_dirView.holdBackSec >= 6 && g_dirView.holdBack.find("just arrived") == 0,
              "the quiet time after loading stands still while paused: 10 s, 3 s of it played, a minute paused, still about 7 s left");
    }
    Steps(8, 1000);

    // ---- a world clock that disagrees with the player's movement is not used
    float x = 101.0f;
    for (int i = 0; i < 3; ++i)
    {
        mock::worldRuns = false;
        Step(600);
        x += 1.0f;
        mock::SetPos(1, x, 20.0f, -50.0f);
        Step(300);
        mock::worldRuns = true;
        Step(600);
    }
    mock::worldRuns = false;
    Step(1000);
    Check(!g_hold.clockOk && !g_hold.holding,
          "a world clock that stood still three times while the player walked is not used any more in this session (the menu and the map still are)");
    mock::worldRuns = true;
    mockline::SetPaused(true);
    Step(100);
    Check(g_hold.holding && g_hold.why == HoldMenu, "the pause menu is still seen through the menu time scale");
    mockline::SetPaused(false);
    Step(500);
    HoldReset();
    mock::SetPos(1, 101.0f, 20.0f, -50.0f);
    Step(500);
    RunTalkHoldChecks();
    RunCutOffChecks();
}
