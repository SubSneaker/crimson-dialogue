// Offline checks for the situation reader and the automatic player. Included by selftest.inc.
//
// RunSenseLookupChecks works on the real game program file: are the patterns and classes found.
// RunAutoChecks builds a stand-in world (characters, places, story tables, knowledge, the
// dialogue manager's fields), lets the real reader read it, and drives the automatic player
// through its rules with a clock the test moves. The game's line routines are the recording
// stand-ins of linetest.inc. These prove the plugin's logic; that the game's values behave as the
// stand-ins do is what the first play session has to show (see the "situation:" lines in the log).

namespace autotest
{
    static bool refreshSpeakers = false;

    static void Step(DWORD ms)
    {
        g_clockSkew += ms;
        if (refreshSpeakers) RefreshSpeakers();
        refreshSpeakers = false;
        AutoTick(true);
        ConvTick();
    }

    static void Steps(int count, DWORD ms)
    {
        for (int i = 0; i < count; ++i) Step(ms);
    }

    static std::string Line(const char* speaker, const char* key)
    {
        return std::string("{\"speaker\":\"") + speaker + "\",\"lineKey\":\"" + key + "\",\"voice\":\"unique_x\",\"text\":\"" + key +
               ".\",\"pauseBeforeMs\":0,\"durationMs\":1000}";
    }

    static std::string Conv(const char* id, const char* speaker, const char* rest)
    {
        return std::string("{\"id\":\"") + id + "\",\"name\":\"" + id + "\",\"enabled\":true,\"steps\":[" + Line(speaker, id) + "]," + rest + "}";
    }

    // Replaces the conversations and starts the automatic player afresh.
    static bool Load(const std::string& convs, int minGapSeconds = 0, const std::string& more = "")
    {
        const std::string text = "{\"contract\":2,\"defaults\":{\"autoPlay\":true,\"quietAfterGameTalkSeconds\":10,\"minGapSeconds\":" +
                                 std::to_string(minGapSeconds) + ",\"waitForOpeningSeconds\":20,\"combatOverSeconds\":8,\"chanceScalePercent\":100},"
                                 "\"conversations\":[" + convs + "]" + more + "}";
        std::vector<Conversation> list, rotations;
        std::vector<Area> areas;
        AutoSettings defaults;
        char why[200];
        if (!ParseConversations(text, list, why, sizeof(why), &defaults, &areas, &rotations))
        {
            Log("  test conversations did not parse: %s", why);
            return false;
        }
        Guard lk(g_lock);
        g_convs = list;
        g_rotations = rotations;
        g_areas = areas;
        g_fileDefaults = defaults;
        g_player = PlayerSettings();
        g_play = Playback();
        g_cut = CutOffWait();
        g_stopLineId = 0;
        g_testFire.clear();
        InterlockedIncrement(&g_convsVersion);
        const int seen = g_outcomeSeq;
        g_dir = Director();
        g_dir.testDice = true;
        g_dir.outcomeSeen = seen;
        PlayClockReset();          // a fresh automatic player: its clock starts level with the test clock
        return true;
    }

    static bool Recent(const char* id, const char* part)
    {
        for (const Decision& d : g_dir.recent)
            if (d.id == id) return d.what.find(part) != std::string::npos;
        return false;
    }

    static int Said(const char* key)
    {
        int n = 0;
        const std::string file = std::string("unique_x_") + key;
        for (const mockline::Shown& s : mockline::shown) n += s.voiceFile == file;
        return n;
    }

    // Lets whatever is playing finish and the automatic player take note.
    static void Finish()
    {
        Steps(4, 700);
    }

    static void Arrive()     // a fresh world, settled, quiet for long enough
    {
        Step(300);
        Step(6000);
        Step(6000);
    }
}

static void RunTempLookupChecks();   // temptest.inc
static void RunHoldLookupChecks();   // holdtest.inc
static void RunVisioneLookupChecks();   // visionetest.inc
static void RunVisioneChecks();   // visionetest.inc
static void RunPresenceLookupChecks();   // presencetest.inc
static void RunPresenceChecks();         // presencetest.inc
static void RunFightLookupChecks();      // fighttest.inc
static void RunFightChecks();            // fighttest.inc
static void RunBranchChecks();           // branchtest.inc
static void RunRoleChecks();             // roletest.inc (0.9.0)
static void RunPickChecks();             // picktest.inc (0.9.1)
static void RunMultiTrigChecks();        // multitrigtest.inc (0.9.2)
static void RunSceneChecks();            // scenetest.inc (0.5.0)
static void RunHeardChecks();            // heardtest.inc (0.5.0)
static void RunCutLineChecks();          // cutlinetest.inc (0.6.0)
static void RunPlayChecks();             // playtest.inc (0.6.0)

static void RunSenseLookupChecks()
{
    Log("self-test part 1c: what the situation reader needs, in the real game program file");
    ResolveSenseApi();
    const SenseApi a = g_sense;
    Check(a.resolved && a.floor && a.inspect && a.battle && a.region && a.story && a.knowledge,
          "every group of values is pinned down: game talking, inspecting, fight, region, story, knowledge (pause and loading: part 1e)");
    Check(a.vtTransformSync && a.vtRegionMgr && a.vtQuestPart && a.vtQuestMgr && a.vtKnowPart && a.vtKnowMgr,
          TestedWithoutClassNames() ? "the six game classes on the way are found through the game's code (this build has no class names)"
                                                : "the six game classes on the way are found by name");
    // the story tables, read from the game's own "is it completed" routines
    if (TestedWithoutClassNames())
        Check(a.questTab[0] == 0x20 && a.questTab[1] == 0x24 && a.questTab[2] == 0x30 && a.questTab[3] == 0x38 && a.missionTab[0] == 0x60 &&
                  a.missionTab[1] == 0x64 && a.missionTab[2] == 0x70 && a.missionTab[3] == 0x78,
              "quest and mission tables match the layout without class names");
    else if (KnownBuildName(g_timestamp))
        Check(!memcmp(a.questTab, layout::kQuestTab, sizeof(a.questTab)) && !memcmp(a.missionTab, layout::kMissionTab, sizeof(a.missionTab)),
              "an earlier build's story tables read as they always were (quests +0x28 / +0x2C / +0x38 / +0x40, missions +0x68 / +0x6C / +0x78 / +0x80)");
    if (TestedWithoutClassNames())
    {
        // (no class names) every class found through the game's code is the one re\inv\port\classfind.py found (classfind-27311695.txt)
        Check(g.vtAiComp == ExpectedAddress(0x5BA15A0, 0x5BA4668) && g.vtCharControl == ExpectedAddress(0x5B9E7E0, 0x5BA18A8) && g.vtUserActor == 0 && g.vtPackageGroup == 0 && g.learnGroup &&
                  g.userGlobal == ExpectedAddress(0x70A64F0, 0x70AA5B0) && g.userOffA == 0x30 && g.userOffB == 0x58 && g.userOffSteered == 0xD8 && g.worldGlobal == ExpectedAddress(0x70A64E8, 0x70AA5A8) &&
                  g.fnShow == ExpectedAddress(0xA9EBC0, 0xA9F300) && g.fnFind == ExpectedAddress(0xA199D0, 0xA1A110),
              "speaking and control components, user, steered offset, world, show and find match this build");
        Check(a.vtTransformSync == ExpectedAddress(0x5BA7A08, 0x5BAAAB8) && a.vtRegionMgr == ExpectedAddress(0x605B2C8, 0x605EF48) && a.vtQuestPart == ExpectedAddress(0x5B75C10, 0x5B78C98) &&
                  a.vtQuestMgr == ExpectedAddress(0x5B75D58, 0x5B78DE0) && a.vtKnowPart == ExpectedAddress(0x5BA6AF0, 0x5BA9BA0) && a.vtKnowMgr == ExpectedAddress(0x5F90308, 0x5F93E30) &&
                  a.vtField == ExpectedAddress(0x5BA57F0, 0x5BA88A0) && a.vtFieldTable == ExpectedAddress(0x5F41A28, 0x5F45618),
              "transform, region, quest, knowledge and field classes match this build");
        Check(a.whyGroup && a.grpObj == 0x120 && a.grpPtr == 0x38 && a.grpCount == 0xAC && a.grpList == 0x38 && a.grpKey == 0x18 && a.grpFlag == 0xFB,
              "dialogue refusal group matches the control component layout");
        if (g_timestamp == layout::kBuild27471360)
            Check(a.stageTableGlobal == g_base + 0x70AA5B8 && a.fieldStageKeyOff == 0x168 && a.stagePartSlot == 0xA8 && a.stageMgrOff == 0x18,
                  "2.07.03 resolves the scene owner table separately from the character table");
    }
    else if (KnownBuildName(g_timestamp))
        Check(!g.learnGroup && !g.userGlobal && g.vtUserActor && g.vtPackageGroup, "a build with class names takes none of the routes made for one without");
    // (0.8.1) how the game keeps its data tables in this build (sense.inc InfoLayout)
    if (TestedWithoutClassNames())
        Check(g_info.onDemand && g_info.ok && g_info.count == 0x20 && g_info.entries == 0x18 && g_info.entrySize == 48 && g_info.entryRec == 0x20 &&
                  g_info.keyMap == 0x58 && g_info.regionParent == 0x14 && g_info.regionGlobal == ExpectedAddress(0x70A70C0, 0x70AB180) &&
                  a.fieldTableGlobal == ExpectedAddress(0x70ABBD0, 0x70AFC90) && a.fixedFlagOff == 0x72 && a.fixedTimeOff == 0x50,
              "region and field globals, on-demand records and key map match this build");
    else if (g_timestamp == layout::kBuild26949954 || g_timestamp == layout::kBuild27031466)
    {
        const bool b20601 = g_timestamp == layout::kBuild27031466;
        Check(g_info.onDemand && g_info.ok && g_info.count == 0x20 && g_info.entries == 0x18 && g_info.entrySize == 48 && g_info.entryRec == 0x20 &&
                  g_info.keyMap == 0x48 && g_info.regionParent == 0x14 && g_info.regionGlobal == g_base + (b20601 ? 0x73F2168 : 0x73F21E8) &&
                  a.fieldTableGlobal == g_base + (b20601 ? 0x73F63F8 : 0x73F6478) && a.fixedFlagOff == 0x72 && a.fixedTimeOff == 0x50,
              b20601 ? "2.0.6.01's data tables are recognised as made on demand, with the places read for it (re\\inv\\port\\handread-27031466.txt): "
                       "48-byte entries at +0x18, count +0x20, the record at entry +0x20, the key map at +0x48, a region's parent at record +0x14, the region "
                       "table image+0x73F2168; the field table image+0x73F63F8 (fixed-time switch +0x72, time +0x50)"
                     : "0.8.1: 2.06's data tables are recognised as made on demand, with the places read for it (re\\inv\\port\\handread-26949954.txt): "
                       "48-byte entries at +0x18, count +0x20, the record at entry +0x20, the key map at +0x48, a region's parent at record +0x14, the region "
                       "table image+0x73F21E8; the field table image+0x73F6478 (fixed-time switch +0x72, time +0x50)");
    }
    else if (KnownBuildName(g_timestamp))
        Check(!g_info.onDemand && g_info.ok && g_info.count == layout::kInfoCount && g_info.entries == layout::kInfoIndexTab && g_info.entrySize == 24 &&
                  g_info.entryRec == 8 && g_info.recKey == layout::kInfoRecKey && g_info.keyMap == layout::kInfoBuckets && g_info.regionParent == layout::kRegionParent,
              "0.8.1: an earlier build's data tables are read as up to 0.8.0 (index +0x20, count +0x28, the key in the record +8, the key map +0x50)");
    std::vector<std::string> words;
    SenseSupports(words);
    Check(std::find(words.begin(), words.end(), "trigger:enter_region") != words.end() && std::find(words.begin(), words.end(), "when:questsDone") != words.end() &&
          a.pet && std::find(words.begin(), words.end(), "trigger:interaction:pet") != words.end() &&
          std::find(words.begin(), words.end(), "trigger:interaction:pet_horse") != words.end() &&
          std::find(words.begin(), words.end(), "trigger:interaction:pet_dog") != words.end(),
          "the interaction table and player component resolve, with separate horse and dog starts");
    // a game update that moves the fight values must switch only that group off
    uintptr_t site = 0;
    for (const Section& s : g_sections)
        if (g.fnShow >= s.va && g.fnShow < s.va + s.size) CountAlternatives(s, layout::kPatBattleB, &site);
    uint8_t old = 0, dummy;
    if (site && PokeByte(site + 0x1F, 0x68, &old))
    {
        ResolveSenseApi();
        const bool onlyThat = !g_sense.battle && g_sense.region && g_sense.story && g_sense.floor;
        PokeByte(site + 0x1F, old, &dummy);
        Check(onlyThat, "a program in which the fight value sits elsewhere loses fights only; the rest keeps working");
    }
    else Check(false, "could prepare the changed-program check");
    ResolveSenseApi();
    Check(g_sense.battle, "with the program restored, fights can be read again");
    RunTempLookupChecks();
}

// The rest of the lookups; needs the situation reader's (CDBanter_SelfTest).
static void RunMoreLookupChecks()
{
    RunHoldLookupChecks();
    RunVisioneLookupChecks();
    RunPresenceLookupChecks();
    RunFightLookupChecks();
}

static void RunMenuChecks();   // menutest.inc
static void RunFixChecks();    // fixtest.inc
static void RunDayChecks();    // daytest.inc
static void RunComingChecks(); // comingtest.inc
static void RunLoadChecks();   // loadtest.inc
static void RunTempChecks();   // temptest.inc
static void RunHoldChecks();   // holdtest.inc

static void RunAutoChecks(uintptr_t vtMgr)
{
    using namespace autotest;
    Log("self-test part 3e: reading the situation from a stand-in world");
    const Game real = g;
    const LineApi realLine = g_line;
    const SenseApi realSense = g_sense;
    wchar_t tmp[MAX_PATH], dir[MAX_PATH];
    GetTempPathW(MAX_PATH, tmp);
    swprintf_s(dir, L"%scrimsondialogue_selftest_%lu", tmp, GetCurrentProcessId());
    CreateDirectoryW(dir, nullptr);
    wcscpy_s(g_bridgeDir, dir);

    mock::Build();
    g.worldGlobal = (uintptr_t)&mock::worldSlot;
    g.fnShow = (uintptr_t)&mock::FakeShow;
    g.ready = true;
    mockline::Install(vtMgr);
    g_sense.regionMgrGlobal = (uintptr_t)&mock::regionGlobal;
    g_sense.knowMgrGlobal = (uintptr_t)&mock::knowGlobal;
    g_testDirect = true;
    g_testNoDebounce = true;
    g_clockSkew = 0;
    g_knowLevels.clear();
    g_knowArray = 0;
    g_clockReadAt = 0;
    {
        Guard lk(g_lock);
        g_mem = Memory();
        g_memClock = 0;
        g_now = Situation();
        g_dirView = DirectorView();
        g_convs.clear();
    }
    uint8_t* mgr = (uint8_t*)mockline::manager;
    mock::SetRegions(1, {0, 1, 2, 3, 6});                  // Oongka (being played) stands in "place 500" inside Pailune
    mock::SetQuest(layout::kFirstQuest, 5, 111111, 222222);
    mock::SetQuest(1000597, 2);
    mock::SetMission(1000460, 5);
    RefreshSpeakers();
    std::vector<Speaker> sp;
    {
        Guard lk(g_lock);
        sp = g_speakers;
    }

    // ---- one reading
    Situation s;
    SenseRead(s, sp, ConvNow());
    Check(s.inWorld && s.playingAs == CastOongka && s.presentMask == 7 && s.steered == (uintptr_t)mock::actor[1] && s.mainChar == (uintptr_t)mock::actor[2],
          "sees who is played (Oongka), who the main character is (Kliff) and that all three are together");
    // Regression: when playing Kliff, both user+0xD0 (main) and user+0xD8 (steered) point to Kliff. Switching +0xD8
    // to Damiane (kind 4) while +0xD0 stays Kliff (kind 1) must immediately report playingAs=Damiane and Damiane present.
    {
        const uint64_t keepD8 = mock::actor[0][0xD8 / 8];
        const uint64_t keepDamBack = mock::actor[4][0xA0 / 8];
        mock::actor[0][0xD8 / 8] = (uint64_t)mock::actor[2];
        RefreshSpeakers();
        const uint32_t offStKliff = g_userOffSteered, offMainKliff = g_userOffMain;
        mock::actor[4][0xA0 / 8] = (uint64_t)mock::actor[0];
        mock::actor[0][0xD8 / 8] = (uint64_t)mock::actor[4];
        Situation sd;
        SenseRead(sd, sp, ConvNow());
        const bool immediate = sd.playingAs == CastDamian && (sd.presentMask & (1u << CastDamian)) != 0 &&
                               sd.steered == (uintptr_t)mock::actor[4] && sd.mainChar == (uintptr_t)mock::actor[2];
        RefreshSpeakers();
        std::vector<Speaker> spDam;
        {
            Guard lk(g_lock);
            spDam = g_speakers;
        }
        bool damCtrl = false, kliffCtrl = false;
        for (const Speaker& x : spDam)
        {
            if (x.cast == CastDamian) damCtrl = x.controlled;
            if (x.cast == CastKliff) kliffCtrl = x.controlled;
        }
        Check(offMainKliff == 0xD0 && offStKliff == 0xD8 && immediate && damCtrl && !kliffCtrl && g_userOffSteered == 0xD8 && g_userOffMain == 0xD0,
              "playing Kliff keeps main +0xD0 and steered +0xD8 distinct; switching to Damiane reports playingAs=Damiane and Damiane (you)");
        mock::actor[0][0xD8 / 8] = keepD8;
        mock::actor[4][0xA0 / 8] = keepDamBack;
        RefreshSpeakers();
        {
            Guard lk(g_lock);
            sp = g_speakers;
        }
        SenseRead(s, sp, ConvNow());
    }
    Check(s.hasPos && s.pos[0] == 101.0f && s.pos[1] == 20.0f && s.pos[2] == -50.0f, "reads the position of the played character");
    Check(s.hasRegions && s.regions == std::vector<uint16_t>({1, 2, 12, 500, 14000}), "reads every region the player is inside, as the game's own keys");
    mock::SetRegions(1, {4});
    SenseRead(s, sp, ConvNow());
    Check(s.regions == std::vector<uint16_t>({1, 2, 12, 1102, 14000}) && RegionNames(s.regions).find("City of Pailune") == 0,
          "a place also counts as being in the area, state and country around it; names come out readable, narrowest first");
    if (g_info.onDemand)
    {
        // (0.8.1) 2.06 drops a record the game has not used for a while: the area's record gone, its key is still read from its entry,
        // only the way up through it (state, country, continent) is missing until the game makes the record again
        uint64_t* const areaEntry = (uint64_t*)((uint8_t*)mock::regionIndex + 3 * g_info.entrySize + g_info.entryRec);
        const uint64_t keep = *areaEntry;
        *areaEntry = 0;
        SenseRead(s, sp, ConvNow());
        const bool partial = s.hasRegions && s.regions == std::vector<uint16_t>({1102, 14000});
        *areaEntry = keep;
        SenseRead(s, sp, ConvNow());
        Check(partial && s.regions == std::vector<uint16_t>({1, 2, 12, 1102, 14000}),
              "0.8.1 (tables made on demand): a region whose record the game has dropped still counts by its key; the regions around it come back "
              "once the record is there again");
    }
    Check(s.hasBattle && !s.fightingRaw, "no fight");
    mock::SetFight(1, true);
    SenseRead(s, sp, ConvNow());
    Check(s.fightingRaw, "a fight is seen through the game's own in-battle value");
    ((uint8_t*)mock::status[1])[layout::kStatusBlocked] = 1;
    SenseRead(s, sp, ConvNow());
    Check(!s.fightingRaw, "as in the game's own test, that value does not count while the character's status blocks it");
    ((uint8_t*)mock::status[1])[layout::kStatusBlocked] = 0;
    mock::SetFight(1, false);
    mock::SetFight(2, true);
    SenseRead(s, sp, ConvNow());
    Check(s.fightingRaw, "a fight of the main character counts too when another character is played");
    mock::SetFight(2, false);

    Check(s.hasFloor && s.style == layout::kStyleNone && !GameTalkReason(s, false), "with nothing on screen the game is not talking");
    *(uint64_t*)(mgr + layout::kMgrFloor) = 0x235;
    SenseRead(s, sp, ConvNow());
    Check(GameTalkReason(s, false) && !strcmp(GameTalkReason(s, false), "a scripted talk"), "a scripted talk that has the floor is seen");
    *(uint64_t*)(mgr + layout::kMgrFloor) = 0;
    *(uint32_t*)(mgr + layout::kMgrPartner) = 0xB0100DB9;
    SenseRead(s, sp, ConvNow());
    Check(GameTalkReason(s, false) != nullptr, "a talk with a character is seen");
    *(uint32_t*)(mgr + layout::kMgrPartner) = 0;
    *(uint32_t*)(mgr + layout::kMgrGroup) = 0x466;
    *(uint32_t*)(mgr + layout::kMgrGroup + 4) = 0xCF;
    SenseRead(s, sp, ConvNow());
    Check(GameTalkReason(s, false) && !strcmp(GameTalkReason(s, false), "a quest talk"), "a quest dialogue is seen even though no scene is playing");
    *(uint32_t*)(mgr + layout::kMgrGroup) = 0xFFFFFFFF;
    *(uint32_t*)(mgr + layout::kMgrGroup + 4) = 0;
    SenseRead(s, sp, ConvNow());
    Check(!GameTalkReason(s, false), "the pair as the running game has it from start until the first talk (one number unset) does not count as a quest dialogue");
    memset(mgr + layout::kMgrGroup, 0xFF, 8);
    mgr[layout::kMgrStyle] = 7;
    SenseRead(s, sp, ConvNow());
    Check(GameTalkReason(s, false) && !GameTalkReason(s, true), "a story line on screen counts as the game talking, unless it is the plugin's own line");
    mgr[layout::kMgrStyle] = layout::kStyleAmbient;
    SenseRead(s, sp, ConvNow());
    Check(!GameTalkReason(s, false), "a passer-by's chatter does not count as the game talking");
    mgr[layout::kMgrStyle] = layout::kStyleNone;
    mock::knowPart[2][layout::kKnowInspect / 8] = 0x1234;
    SenseRead(s, sp, ConvNow());
    Check(s.hasInspect && s.inspecting && GameTalkReason(s, false), "inspecting something is seen (on the main character)");
    mock::knowPart[2][layout::kKnowInspect / 8] = 0;

    Check(s.hasStory && QuestStateOf(s, 1000597) == 2 && QuestStateOf(s, layout::kFirstQuest) == 5 && QuestStateOf(s, 424242) == -1 &&
          MissionStateOf(s, 1000460) == 5 && MissionStateOf(s, 77) == -1,
          "quest and mission states are looked up by key; a quest the save has no entry for counts as never started");
    Check(s.playthrough != 0 && s.storyClock == 2, "the playthrough is recognised from the first quest's numbers; story progress counts what is completed");
    const uint64_t playthroughA = s.playthrough;
    mock::SetQuest(layout::kFirstQuest, 5, 111111, 333333);
    SenseRead(s, sp, ConvNow());
    Check(s.playthrough != 0 && s.playthrough != playthroughA, "another playthrough (other numbers) gets another identity");
    mock::SetQuest(layout::kFirstQuest, 2, 111111, 0);
    SenseRead(s, sp, ConvNow());
    Check(s.playthrough == 0, "before the first quest is done the playthrough is not recognised");
    mock::SetQuest(layout::kFirstQuest, 5, 111111, 222222);

    Check(s.hasKnowledge && s.learned.empty() && !KnowledgeKnown(7003), "knowledge: the first reading only takes stock");
    mock::SetKnowledge(3, 1);
    g_clockSkew += 1100;
    SenseRead(s, sp, ConvNow());
    Check(s.learned == std::vector<uint32_t>({7003}) && KnowledgeKnown(7003) && !KnowledgeKnown(7004) && !KnowledgeKnown(99),
          "a knowledge entry going from not learned to learned is noticed, by its key");
    g_clockSkew += 1100;
    SenseRead(s, sp, ConvNow());
    Check(s.learned.empty(), "and reported once");
    HoldTick(true);
    g_clockSkew += 500;
    HoldTick(true);
    HoldIntoSituation(s);
    Check(s.holdKnown && !s.holding && s.worldClock == 1 && s.uiScale == 1.0f && s.loadStep == 0x19 && s.mapOpen == 0,
          "the world clock, the menu time scale, the map and the loading step are read, and say: in play");

    mock::transform[1][0] = g.vtAiComp;                    // some other class in the slot
    SenseRead(s, sp, ConvNow());
    Check(!s.hasRegions && s.inWorld && s.hasStory, "if a part is not of the expected class, only what depends on it is reported as unreadable");
    mock::transform[1][0] = g_sense.vtTransformSync;
    mock::worldSlot = 0;
    SenseRead(s, sp, ConvNow());
    Check(!s.inWorld && !s.hasRegions && !s.hasStory && s.hasFloor, "without a world nothing about the player is reported");
    mock::worldSlot = (uint64_t)mock::world;
    {
        uint64_t window[8] = {0, 5, (uint64_t)mock::regionMgr, 0, (uint64_t)mock::knowMgr, 0, 0, 0};
        g_sense.scanLo = (uintptr_t)window;
        g_sense.scanHi = (uintptr_t)(window + 8);
        const bool one = FindGlobalOf(g_sense.vtRegionMgr) == (uintptr_t)&window[2];
        window[6] = (uint64_t)mock::regionMgr;
        Check(one && FindGlobalOf(g_sense.vtRegionMgr) == 0 && FindGlobalOf(g_sense.vtKnowMgr) == (uintptr_t)&window[4],
              "the game's tables are found by class among its globals; two candidates are refused rather than guessed");
    }

    // ---- reading rules
    Log("self-test part 3f: rules");
    {
        std::vector<Conversation> list;
        AutoSettings def;
        char why[200];
        const bool ok = ParseConversations(
            "{\"contract\":2,\"defaults\":{\"autoPlay\":false,\"quietAfterGameTalkSeconds\":7,\"minGapSeconds\":45,\"waitForOpeningSeconds\":11,\"combatOverSeconds\":5,\"chanceScalePercent\":150},"
            "\"conversations\":["
            "{\"id\":\"a\",\"name\":\"A\",\"pack\":\"story\",\"steps\":[{\"speaker\":\"Oongka\",\"lineKey\":\"k\",\"voice\":\"v\",\"text\":\"t\"}],"
            "\"trigger\":{\"kind\":\"enter_region\",\"regions\":[1102,14000]},"
            "\"when\":{\"present\":[\"Kliff\"],\"absent\":[\"Damian\"],\"playingAs\":[\"Oongka\"],\"questsDone\":[1000597],\"questsNotDone\":[1000099],\"missionsActive\":[5],"
            "\"knowledgeKnown\":[7001],\"knowledgeUnknown\":[7002],\"inRegions\":[2],\"notInRegions\":[43000],\"combat\":\"calm\",\"flagsSet\":[\"a.b\"],\"flagsClear\":[\"bad name!\",\"c\"]},"
            "\"chancePercent\":40,\"repeat\":{\"mode\":\"limited\",\"times\":3,\"cooldownMinutes\":2},\"priority\":7,\"setFlags\":[\"done\"],\"clearFlags\":[\"c\"]},"
            "{\"id\":\"b\",\"name\":\"B\",\"steps\":[],\"trigger\":{\"kind\":\"zone\",\"x\":1.5,\"y\":2,\"z\":-3,\"radius\":40,\"once\":true},"
            "\"conditions\":{\"speakersPresent\":[\"Kliff\",\"Oongka\"],\"cooldownMinutes\":10,\"chancePercent\":50}},"
            "{\"id\":\"c\",\"name\":\"C\",\"steps\":[],\"trigger\":{\"kind\":\"interval\",\"minMinutes\":5,\"maxMinutes\":15}},"
            "{\"id\":\"d\",\"name\":\"D\",\"steps\":[],\"trigger\":{\"kind\":\"something new\"}}]}",
            list, why, sizeof(why), &def);
        Check(ok && list.size() == 4, "reads a contract 2 file");
        if (ok && list.size() == 4)
        {
            const Rule& r = list[0].rule;
            Check(r.trig == TrigEnterRegion && r.regions == std::vector<uint32_t>({1102, 14000}) && r.present == 3 && r.absent == 4 && r.playingAs == 2 &&
                  r.qDone == std::vector<uint32_t>({1000597}) && r.qNotDone == std::vector<uint32_t>({1000099}) && r.mActive.size() == 1 && r.kKnown.size() == 1 &&
                  r.kUnknown.size() == 1 && r.inRegions.size() == 1 && r.notInRegions.size() == 1 && r.combat == 2 && r.flagsSet.size() == 1 &&
                  r.flagsClear == std::vector<std::string>({"c"}) && r.chance == 40 && r.repeatMode == RepeatLimited && r.times == 3 && r.cooldownSec == 120 &&
                  r.priority == 7 && r.setFlags.size() == 1 && r.clearFlags.size() == 1 && list[0].pack == "story",
                  "every part of a rule arrives: what starts it, the conditions, chance, how often, priority, flags; a flag name with odd characters is left out");
            const Rule& o = list[1].rule;
            Check(o.trig == TrigNearPoint && o.radius == 40.0f && o.z == -3.0f && o.repeatMode == RepeatOnce && o.present == 3 && o.cooldownSec == 600 && o.chance == 50,
                  "a conversation saved in the older shape is understood: 'zone' as near a spot, once; its conditions as who is present, wait and chance");
            Check(list[2].rule.trig == TrigInterval && list[2].rule.minSec == 300 && list[2].rule.maxSec == 900 && list[3].rule.trig == TrigManual,
                  "an unknown kind of start is treated as 'by hand only' instead of guessing");
            Check(!def.autoPlay && def.quietSec == 7 && def.minGapSec == 45 && def.waitSec == 11 && def.combatOverSec == 5 && def.chanceScale == 150,
                  "the web tool's default settings arrive");
        }
    }

    // ---- entering a place, inside a story window, once per playthrough
    Log("self-test part 3g: the automatic player");
    mockline::Reset();
    mock::SetRegions(1, {0, 1, 2, 3, 6});
    Load(Conv("pailune", "Oongka",
              "\"trigger\":{\"kind\":\"enter_region\",\"regions\":[1102]},\"when\":{\"present\":[\"Kliff\",\"Oongka\"],\"questsDone\":[1000597],\"questsNotDone\":[1000099]},"
              "\"repeat\":{\"mode\":\"once\"},\"setFlags\":[\"seen_pailune\"]"));
    Arrive();
    mock::SetRegions(1, {4});
    Steps(2, 300);
    Check(Recent("pailune", "a quest is not done yet") && mockline::shown.empty(), "entering the place before the story window: nothing plays, and the reason is noted");
    mock::SetRegions(1, {0, 1, 2, 3, 6});
    Steps(9, 300);
    mock::SetQuest(1000597, 5);
    Step(1500);
    mock::SetRegions(1, {4});
    Steps(2, 300);
    {
        Guard lk(g_lock);
        Check(g_play.automatic && g_play.conv.id == "pailune" && Said("pailune") == 1 && mockline::ActorIndex(mockline::shown.back().actor) == 1,
              "entering it inside the window (quest done, next one not) with both present: the conversation starts by itself");
    }
    Finish();
    {
        Guard lk(g_lock);
        Check(PlayedCount("pailune") == 1 && FlagOn("seen_pailune") && g_mem.playthrough == playthroughA && Recent("pailune", "played"),
              "when its last line was said it is noted for this playthrough, and its flag is switched on");
    }
    {
        std::string text;
        const std::string name = "memory\\" + MemoryFileName(playthroughA);
        const bool onDisk = ReadFileAll(BridgePath(std::wstring(name.begin(), name.end()).c_str()), text);
        Check(onDisk && text.find("\"pailune\": {\"count\": 1") != std::string::npos && text.find("\"seen_pailune\": [{\"value\": true, \"clock\": ") != std::string::npos,
              "that is written to the plugin's own memory file for the playthrough (never to a save)");
    }
    mock::SetRegions(1, {0, 1, 2, 3, 6});
    Steps(9, 300);
    g_clockSkew += 40000;
    mock::SetRegions(1, {4});
    Steps(2, 300);
    Check(Recent("pailune", "already played") && Said("pailune") == 1, "entering again later: it does not play a second time in this playthrough");
    // an older save of the same playthrough
    mock::SetRegions(1, {0, 1, 2, 3, 6});
    Steps(9, 300);
    mock::SetQuest(1000597, 2);
    g_clockSkew += 40000;
    Step(300);
    mock::SetRegions(1, {4});
    Steps(2, 300);
    {
        Guard lk(g_lock);
        Check(PlayedCount("pailune") == 0 && !FlagOn("seen_pailune") && Recent("pailune", "a quest is not done yet"),
              "after loading an older save, what was noted later in the story does not count: there the conversation has not happened yet");
    }
    mock::SetQuest(1000597, 5);
    g_clockSkew += 6000;
    Step(300);
    {
        Guard lk(g_lock);
        Check(PlayedCount("pailune") == 1 && FlagOn("seen_pailune"), "back in the newer save it counts again");
    }
    // a different playthrough has its own memory
    mock::SetQuest(layout::kFirstQuest, 5, 111111, 333333);
    Step(300);
    {
        Guard lk(g_lock);
        Check(g_mem.playthrough != playthroughA && g_mem.playthrough != 0 && PlayedCount("pailune") == 0, "another playthrough starts with an empty memory");
    }
    mock::SetQuest(layout::kFirstQuest, 5, 111111, 222222);
    Step(300);
    {
        Guard lk(g_lock);
        Check(g_mem.playthrough == playthroughA && PlayedCount("pailune") == 1, "and the first one's memory is read back from its file");
    }
    // not recognised: nothing that must be remembered plays by itself
    mock::SetQuest(layout::kFirstQuest, 2, 111111, 0);
    Step(300);
    mock::SetRegions(1, {0, 1, 2, 3, 6});
    Steps(9, 300);
    g_clockSkew += 40000;
    mock::SetRegions(1, {4});
    Steps(2, 300);
    Check(Recent("pailune", "not recognised"), "while the playthrough is not recognised, a once-only conversation does not play by itself");
    mock::SetQuest(layout::kFirstQuest, 5, 111111, 222222);
    Step(300);

    // ---- the game talks: wait, hold, give up
    mockline::Reset();
    Load(Conv("talk", "Kliff", "\"trigger\":{\"kind\":\"manual\"}"));
    Arrive();
    *(uint64_t*)(mgr + layout::kMgrFloor) = 0x235;
    {
        Guard lk(g_lock);
        g_testFire.push_back("talk");
    }
    Step(300);
    {
        Guard lk(g_lock);
        Check(g_dirView.waiting.size() == 1 && !strcmp(g_dirView.waiting[0].blockedBy, "a scripted talk") && mockline::shown.empty() && g_dirView.talking,
              "while the game's own talk has the floor a conversation that is due waits");
    }
    *(uint64_t*)(mgr + layout::kMgrFloor) = 0;
    Step(300);
    Step(9000);
    {
        Guard lk(g_lock);
        Check(g_dirView.waiting.size() == 1 && !strcmp(g_dirView.waiting[0].blockedBy, "the game just talked") && mockline::shown.empty(),
              "and for the quiet time after it ended (ten seconds here)");
    }
    Step(1500);
    Check(Said("talk") == 1, "then it starts");
    Finish();
    *(uint64_t*)(mgr + layout::kMgrFloor) = 0x235;
    {
        Guard lk(g_lock);
        g_testFire.push_back("talk");
    }
    Steps(8, 3000);
    Check(Recent("talk", "dropped: no quiet moment came") && Said("talk") == 1, "if no quiet moment comes within the waiting time it is dropped, not played late");
    *(uint64_t*)(mgr + layout::kMgrFloor) = 0;
    Steps(2, 6000);
    mgr[layout::kMgrStyle] = layout::kStyleAmbient;
    {
        Guard lk(g_lock);
        g_testFire.push_back("talk");
    }
    Step(300);
    {
        Guard lk(g_lock);
        Check(g_dirView.waiting.size() == 1 && !strcmp(g_dirView.waiting[0].blockedBy, "someone nearby is talking"), "a passer-by's line is only waited out");
    }
    mgr[layout::kMgrStyle] = layout::kStyleNone;
    Step(300);
    Check(Said("talk") == 2, "and the conversation starts as soon as that line is over");
    Finish();

    // Studio published a new three-second start while the fight was already running.
    // A subsequent save must neither restart it nor disturb the other running timer.
    mockline::Reset();
    Load(Conv("existing_fight", "controlled", "\"trigger\":{\"kind\":\"in_combat\",\"minSeconds\":60,\"maxSeconds\":60}") + "," +
         Conv("late_fight", "controlled", "\"trigger\":{\"kind\":\"manual\"},\"repeat\":{\"mode\":\"once\"}"));
    Arrive();
    mock::SetFight(1, true);
    Step(300);
    const DWORD oldFightDue = g_dir.nextDue.count("existing_fight") ? g_dir.nextDue.at("existing_fight") : 0;
    {
        Guard lk(g_lock);
        Trigger& start = g_convs[1].rule;
        start.trig = TrigInCombat;
        start.minSec = start.maxSec = 3;
        InterlockedIncrement(&g_convsVersion);
    }
    Step(250);
    const bool armed = g_dir.nextDue.count("late_fight") && g_dir.nextDue.at("late_fight") == PlayClockNow() + 3000;
    Step(1200);
    InterlockedIncrement(&g_convsVersion);
    Step(1400);
    const bool preserved = Said("late_fight") == 0 && oldFightDue && g_dir.nextDue.count("existing_fight") &&
                           g_dir.nextDue.at("existing_fight") == oldFightDue;
    Step(600);
    Steps(5, 1000);
    Check(armed && preserved && Said("late_fight") == 1,
          "a three-second combat start added mid-fight waits its interval, survives a Studio save and plays once");
    mockline::Reset();
    Load(Conv("already_fighting", "controlled", "\"trigger\":{\"kind\":\"in_combat\",\"minSeconds\":3,\"maxSeconds\":3},\"repeat\":{\"mode\":\"once\"}") + "," +
         Conv("no_false_start", "controlled", "\"trigger\":{\"kind\":\"combat_start\"}"));
    Arrive();
    Steps(6, 1000);
    Check(Said("already_fighting") == 1 && Said("no_false_start") == 0,
          "arriving in combat arms repeated starts after the load hold without announcing a new fight");
    mock::SetFight(1, false);
    Finish();

    // ---- fights, chance, limited repeats
    mockline::Reset();
    Load(Conv("fstart", "Kliff", "\"trigger\":{\"kind\":\"combat_start\"},\"when\":{\"combat\":\"fighting\"},\"repeat\":{\"mode\":\"limited\",\"times\":2}") + "," +
         Conv("fend", "Oongka", "\"trigger\":{\"kind\":\"combat_end\"},\"chancePercent\":30,\"when\":{\"combat\":\"calm\"}"));
    Arrive();
    g_dir.testRoll = 50;
    mock::SetFight(1, true);
    Step(300);
    Check(Said("fstart") == 1, "a fight starting sets off its remark");
    Finish();
    mock::SetFight(1, false);
    Steps(3, 2000);
    {
        Guard lk(g_lock);
        Check(g_dirView.inFight, "a short lull is still the same fight");
    }
    Step(2500);
    Check(!g_dir.inFight && Recent("fend", "skipped: chance") && Said("fend") == 0, "after eight calm seconds the fight is over; a 30 % remark with a bad roll does not play");
    g_dir.testRoll = 10;
    mock::SetFight(1, true);
    Step(300);
    Finish();
    mock::SetFight(1, false);
    Steps(5, 2000);
    Check(Said("fstart") == 2 && Said("fend") == 1, "next fight: the start remark plays again, and with a good roll the end remark too");
    Finish();
    mock::SetFight(1, true);
    Step(300);
    Check(Recent("fstart", "as often as allowed") && Said("fstart") == 2, "a conversation limited to two plays does not play a third time");
    mock::SetFight(1, false);
    Steps(5, 2000);
    Finish();
    g_dir.testRoll = 50;
    SetSettingByName("chanceScalePercent", 300, false, false);
    mock::SetFight(1, true);
    Step(300);
    mock::SetFight(1, false);
    Steps(5, 2000);
    Check(Said("fend") == 3, "the player's chance setting scales every conversation's chance (30 % x 3 lets the same roll through)");
    Finish();

    // ---- knowledge, quests, companions, inspecting
    mockline::Reset();
    Load(Conv("know", "Kliff", "\"trigger\":{\"kind\":\"knowledge_learned\",\"knowledge\":[7005]}") + "," +
         Conv("anyknow", "Oongka", "\"trigger\":{\"kind\":\"knowledge_learned\"},\"when\":{\"knowledgeKnown\":[7006]}") + "," +
         Conv("quest", "Kliff", "\"trigger\":{\"kind\":\"quest_completed\",\"quests\":[1000099]}") + "," +
         Conv("mission", "Kliff", "\"trigger\":{\"kind\":\"quest_started\",\"missions\":[1000258]}") + "," +
         Conv("join", "Damian", "\"trigger\":{\"kind\":\"companion_joined\",\"who\":[\"Damian\"]}") + "," +
         Conv("look", "Kliff", "\"trigger\":{\"kind\":\"inspect\"},\"priority\":3"));
    Arrive();
    mock::SetKnowledge(5, 1);
    Steps(2, 1100);
    Check(Said("know") == 1 && Said("anyknow") == 0, "learning a named knowledge entry sets off its conversation; one that asks for another entry stays quiet");
    Finish();
    for (int i = 6; i < 12; ++i) mock::SetKnowledge(i, 1);
    Steps(2, 1100);
    Check(Said("know") == 1 && Said("anyknow") == 0, "many entries appearing at once (a save was loaded) are not taken for learning");
    mock::SetQuest(1000099, 2);
    Step(300);
    mock::SetMission(1000258, 2);
    Step(300);
    Check(Said("mission") == 1 && Said("quest") == 0, "a watched mission going to 'in progress' sets off its conversation; the quest is not completed yet");
    Finish();
    mock::SetQuest(1000099, 5);
    Step(300);
    Check(Said("quest") == 1, "the quest being completed sets off the other");
    Finish();
    mock::Remove(104);
    refreshSpeakers = true;
    Step(300);
    mock::PutBucketEntry(104, 4);
    refreshSpeakers = true;
    Step(300);
    Check(Said("join") == 1 && mockline::ActorIndex(mockline::shown.back().actor) == 4, "Damiane joining sets off her remark, spoken by her");
    Finish();
    mock::knowPart[2][layout::kKnowInspect / 8] = 0x1234;
    Step(300);
    {
        Guard lk(g_lock);
        Check(g_dirView.waiting.size() == 1 && Said("look") == 0, "starting to inspect makes its remark due, but it waits: the game refuses other lines while inspecting");
    }
    mock::knowPart[2][layout::kKnowInspect / 8] = 0;
    Steps(2, 6000);
    Check(Said("look") == 1, "it plays once inspecting is over and the quiet time has passed");
    Finish();

    // Petting uses the controlled character, even when that is not the main one.
    {
        mockline::Reset();
        uint64_t part[16] = {g_sense.vtInteraction}, table[24] = {}, entries[24] = {}, records[3][4] = {};
        void* rows[] = {records[0], records[1], records[2]};
        const uint32_t keys[] = {1000043, 1000042, 1234567};
        mock::LayInfoTable(table, g_sense.vtInteractionTable, 3, entries, rows, keys);
        uintptr_t manager = (uintptr_t)table;
        const uintptr_t oldTable = g_sense.interactionGlobal, oldPart = mock::comps[1][0x98 / 8];
        g_sense.interactionGlobal = (uintptr_t)&manager;
        mock::comps[1][0x98 / 8] = (uintptr_t)part;
        part[0x28 / 8] = 0xffff;
        Load(Conv("horse", "Oongka", "\"trigger\":{\"kind\":\"interaction\",\"interaction\":\"pet_horse\"}") + "," +
             Conv("dog", "Oongka", "\"trigger\":{\"kind\":\"interaction\",\"interaction\":\"pet_dog\"}"), 120);
        Arrive();
        part[0x28 / 8] = 2;
        Step(300);
        Check(!Said("dog") && !Said("horse"), "unrelated animal actions stay silent");
        part[0x28 / 8] = 0;
        Step(300);
        part[0x20 / 8] = 102;
        Finish();
        Steps(3, 500);
        Check(Said("horse") == 1 && !Said("dog"), "one horse stroke across multiple polls plays only the horse line once");
        part[0x28 / 8] = 1;
        Step(300);
        Finish();
        Check(Said("dog") == 1 && Said("horse") == 1, "a dog gets only the dog line even within the ambient gap");
        part[0x28 / 8] = 0xffff;
        mockline::Reset();
        Load(Conv("either", "Oongka", "\"trigger\":{\"kind\":\"interaction\",\"interaction\":\"pet\"}"));
        Arrive();
        for (int i = 0; i < 2; ++i)
        {
            part[0x28 / 8] = i;
            Step(300);
            part[0x28 / 8] = 0xffff;
            Finish();
        }
        Check(Said("either") == 2, "the generic pet trigger still works for either animal");
        mock::comps[1][0x98 / 8] = oldPart;
        g_sense.interactionGlobal = oldTable;
    }

    // Replay Wolfe's shoulder -> horse -> away -> ground -> shoulder sequence.
    if (g_timestamp == layout::kBuild27471360)
    {
        Check(g_sense.bounty, "the verified game build exposes bounty transport");
        const SenseApi keep = g_sense;
        uint64_t table[24] = {}, entries[12] = {}, record[4] = {};
        void* rows[] = {record};
        const uint32_t keys[] = {1001883};
        mock::LayInfoTable(table, g_base + 0x5ed0be0, 1, entries, rows, keys);
        uintptr_t manager = (uintptr_t)table;
        g_sense.acInfoGlobal = (uintptr_t)&manager;
        const uint64_t oldStatus = mock::status[3][0], oldIndex = mock::status[3][6];
        mock::status[3][0] = g_sense.vtStatusPart;
        mock::status[3][6] = 0;
        uint64_t player[10] = {}, horse[10] = {}, target[10] = {}, cargo[12] = {}, item[12] = {};
        const uintptr_t treeSlot = 0x1b8 / 8;
        const uint64_t p = mock::comps[1][treeSlot], h = mock::comps[5][treeSlot], t = mock::comps[3][treeSlot];
        const uint64_t oldCargo = mock::comps[5][9], oldList = mock::clan[2][3], oldCount = mock::clan[2][4], oldNum = mock::merc[5][4];
        mock::comps[1][treeSlot] = (uintptr_t)player;
        mock::comps[5][treeSlot] = (uintptr_t)horse;
        mock::comps[3][treeSlot] = (uintptr_t)target;
        player[0] = horse[0] = target[0] = g_base + 0x5b696d8;
        uint32_t child = 103;
        player[4] = horse[4] = (uintptr_t)&child;
        player[5] = horse[5] = 1;
        mock::comps[5][9] = (uintptr_t)cargo;
        cargo[0] = g_base + 0x5ba2310;
        uintptr_t entry = (uintptr_t)item;
        mock::clan[2][3] = (uintptr_t)&entry;
        mock::clan[2][4] = 1;
        item[5] = mock::merc[5][4] = 1002554;
        item[10] = 105;
        mockline::Reset();
        Load(Conv("pickup", "Oongka", "\"trigger\":{\"kind\":\"bounty_pickup\"},\"when\":{\"bountyCarry\":\"player\"}") + "," +
             Conv("loaded", "Oongka", "\"trigger\":{\"kind\":\"bounty_load\"},\"when\":{\"bountyCarry\":\"mount\"}"), 120);
        Arrive();
        target[3] = (101ull << 32) | 2;
        Steps(2, 300);
        Finish();
        Check(Said("pickup") == 1 && !Said("loaded"), "on the player's back fires once across samples");
        target[3] = (105ull << 32) | 4;
        Step(300);
        Check(!g_now.onMount.key && !g_now.onBack.key, "a rider without a cargo link does not count");
        cargo[9] = 103ull << 32;
        const uint64_t oldOwner = mock::merc[5][3];
        mock::merc[5][3] = 999;
        Step(300);
        Check(!g_now.onMount.key, "another owner's horse does not count");
        mock::merc[5][3] = oldOwner;
        Step(300);
        Finish();
        Check(Said("loaded") == 1 && g_now.onMount.nearPlayer(), "loaded on the main character's mount while dismounted");
        mock::SetPos(3, 112, 20, -50);
        Step(300);
        Check(g_now.onMount.key == 103 && !g_now.onMount.nearPlayer(), "the horse still carries the bounty beyond ten metres but the condition clears");
        mock::SetPos(3, 103, 20, -50);
        Step(300);
        Check(g_now.onMount.nearPlayer() && Said("loaded") == 1, "returning is not a second load");
        target[3] = 12;
        Step(300);
        Check(!g_now.onMount.key && !g_now.onBack.key, "a dropped outlaw nearby does not count even with stale carrier data");
        *(uint64_t*)(mgr + layout::kMgrFloor) = 0x235;
        target[3] = (101ull << 32) | 2;
        Step(300);
        Check(!g_dir.waiting.empty(), "a fresh pickup waits for game dialogue");
        target[3] = 12;
        Step(300);
        *(uint64_t*)(mgr + layout::kMgrFloor) = 0;
        Check(g_dir.waiting.empty() && Said("pickup") == 1, "dropping cancels the pending pickup");
        mockline::Reset();
        Load(Conv("short", "Oongka", "\"trigger\":{\"kind\":\"bounty_load\"},\"when\":{\"bountyCarry\":\"either\",\"bountyMaxDistance\":3}") + "," +
             Conv("long", "Oongka", "\"trigger\":{\"kind\":\"bounty_load\"},\"when\":{\"bountyCarry\":\"mount\",\"bountyMaxDistance\":30}"));
        Arrive();
        *(uint64_t*)(mgr + layout::kMgrFloor) = 0x235;
        mock::SetPos(3, 104, 20, -50);
        target[3] = (105ull << 32) | 4;
        Step(300);
        Check(g_dir.waiting.size() == 2, "both bounty rules include the exact 3 m boundary");
        mock::SetPos(3, 131, 20, -50);
        Step(300);
        Check(g_dir.waiting.size() == 1 && g_dir.waiting.front().id == "long", "only the 30 m rule stays queued beyond 10 m");
        mock::SetPos(3, 132, 20, -50);
        Step(300);
        Check(g_dir.waiting.empty(), "the 30 m reaction expires outside its own maximum");
        target[3] = 12;
        *(uint64_t*)(mgr + layout::kMgrFloor) = 0;
        Steps(3, 6000);
        mock::SetPos(3, 121, 20, -50);
        target[3] = (105ull << 32) | 4;
        Step(300);
        Finish();
        Check(Said("long") == 1 && !Said("short"), "a fresh load at 20 m starts only the matching dialogue");
        mock::SetPos(3, 103, 20, -50);
        mock::comps[1][treeSlot] = p;
        mock::comps[5][treeSlot] = h;
        mock::comps[3][treeSlot] = t;
        mock::comps[5][9] = oldCargo;
        mock::clan[2][3] = oldList;
        mock::clan[2][4] = oldCount;
        mock::merc[5][4] = oldNum;
        mock::status[3][0] = oldStatus;
        mock::status[3][6] = oldIndex;
        g_sense = keep;
    }

    // ---- every so often, after a quiet while, priorities, the gap
    mockline::Reset();
    Load(Conv("often", "Kliff", "\"trigger\":{\"kind\":\"interval\",\"minMinutes\":20,\"maxMinutes\":20},\"priority\":1") + "," +
         Conv("idle", "controlled", "\"trigger\":{\"kind\":\"idle\",\"afterMinutes\":8},\"when\":{\"notInRegions\":[43000],\"flagsClear\":[\"hush\"]},\"priority\":9"), 60);
    Arrive();
    Steps(15, 30000);
    Check(Said("often") == 0 && Said("idle") == 0, "nothing plays before its time");
    Steps(2, 30000);
    Check(Said("idle") == 1 && Said("often") == 0 && mockline::ActorIndex(mockline::shown.back().actor) == 1,
          "after eight minutes without talk or fight the idle thought plays, spoken by the character being played");
    Finish();
    {
        Guard lk(g_lock);
        SetFlag("hush", true);
    }
    Steps(18, 30000);
    Check(Said("idle") == 1 && Said("often") == 0, "with its flag condition no longer true the idle thought stays silent");
    Steps(8, 30000);
    Check(Said("often") == 1 && Said("idle") == 1, "after twenty minutes the 'every so often' conversation plays");
    Finish();
    {
        Guard lk(g_lock);
        SetFlag("hush", false);
    }
    Steps(3, 30000);
    mockline::Reset();
    {
        Guard lk(g_lock);
        g_testFire.push_back("often");
        g_testFire.push_back("idle");
    }
    Step(300);
    Check(Said("idle") == 1 && Said("often") == 0, "when two are due at the same moment the one with the higher priority goes first");
    Finish();
    {
        Guard lk(g_lock);
        Check(g_dirView.waiting.size() == 1 && !strcmp(g_dirView.waiting[0].blockedBy, "the last dialogue was a moment ago"),
              "and the other waits: automatic conversations keep a gap between them (60 seconds here)");
    }
    char msg[200];
    int countBefore;
    {
        Guard lk(g_lock);
        countBefore = PlayedCount("often");
    }
    const int saidBefore = Said("often");
    Check(ConvStart("often", msg, sizeof(msg)), "starting one by hand ignores the gap");
    Finish();
    {
        Guard lk(g_lock);
        Check(Said("often") == saidBefore + 1 && PlayedCount("often") == countBefore, "a conversation started by hand plays, but is not noted as played for the playthrough");
    }

    // ---- switched off, in its several ways
    mockline::Reset();
    Load(Conv("a", "Kliff", "\"trigger\":{\"kind\":\"combat_start\"}") + "," + Conv("b", "Kliff", "\"trigger\":{\"kind\":\"inspect\"}"));
    Arrive();
    SetSettingByName("autoPlay", 0, true, false);
    mock::SetFight(1, true);
    Step(300);
    Check(Recent("a", "would have played") && mockline::shown.empty(), "with automatic conversations off nothing starts, but what would have is noted");
    mock::SetFight(1, false);
    Steps(5, 2500);
    SetSettingByName("autoPlay", 0, true, true);
    {
        Guard lk(g_lock);
        g_player.disabled.push_back("a");
        g_player.disabledTrig |= 1u << TrigInspect;
    }
    mock::SetFight(1, true);
    mock::knowPart[2][layout::kKnowInspect / 8] = 1;
    Step(300);
    mock::knowPart[2][layout::kKnowInspect / 8] = 0;
    mock::SetFight(1, false);
    Steps(4, 6000);
    Check(mockline::shown.empty(), "a conversation the player switched off, and a kind of start the player switched off, stay silent");
    {
        Guard lk(g_lock);
        g_testFire.push_back("b");
    }
    Step(300);
    Check(mockline::shown.empty(), "also when asked to act as if its moment came");

    // ---- pause, menus and loading (hold.inc) must prove themselves first
    mockline::Reset();
    Load(Conv("p", "Kliff", "\"trigger\":{\"kind\":\"manual\"}"));
    HoldReset();
    *(float*)(mock::uiMgr + layout::kUiScale) = 0.0f;      // a value that would mean "paused" if believed blindly
    mock::worldFlag = 0;                                     // and the world clock not readable (no game session)
    Arrive();
    {
        Guard lk(g_lock);
        g_testFire.push_back("p");
    }
    Step(300);
    Check(Said("p") == 1 && !g_hold.known, "an unproven pause value does not block anything");
    Finish();
    *(float*)(mock::uiMgr + layout::kUiScale) = 1.0f;
    mock::worldFlag = 1;
    Steps(3, 300);
    Check(g_hold.known && g_hold.clockOk && g_hold.menuOk && g_hold.loadOk,
          "once the world clock is seen running with play and the menu time scale at 1, they are believed");
    mockline::SetPaused(true);
    {
        Guard lk(g_lock);
        g_testFire.push_back("p");
    }
    Step(300);
    {
        Guard lk(g_lock);
        Check(g_dirView.paused && g_dirView.waiting.size() == 1 && !strcmp(g_dirView.waiting[0].blockedBy, "the game is paused or in a menu") && Said("p") == 1,
              "from then on a paused game starts nothing");
    }
    mockline::SetPaused(false);
    mock::loadingObj[layout::kLoadStep] = 7;
    Step(300);
    {
        Guard lk(g_lock);
        Check(g_dirView.loading && Said("p") == 1, "nor does a loading screen");
    }
    mock::loadingObj[layout::kLoadStep] = 0x19;
    Step(300);
    Check(Said("p") == 2, "back in play it starts");
    Finish();

    // ---- areas drawn on the map
    Log("self-test part 3g2: drawn areas and rotations");
    mockline::Reset();
    const std::string areasJson =
        ",\"areas\":[{\"id\":\"a_circle\",\"name\":\"Market square\",\"shape\":\"circle\",\"center\":[200,-50],\"radius\":30},"
        "{\"id\":\"a_bend\",\"name\":\"River bend\",\"shape\":\"polygon\",\"points\":[[300,0],[340,0],[340,40],[320,40],[320,20],[300,20]],\"minY\":10,\"maxY\":30},"
        "{\"id\":\"a_two\",\"name\":\"two corners\",\"shape\":\"polygon\",\"points\":[[0,0],[1,1]]},"
        "{\"id\":\"a_zero\",\"name\":\"no size\",\"shape\":\"circle\",\"center\":[0,0],\"radius\":0},"
        "{\"id\":\"bad id\",\"name\":\"x\",\"shape\":\"circle\",\"center\":[0,0],\"radius\":5}]";
    Load(Conv("sq", "controlled", "\"trigger\":{\"kind\":\"enter_area\",\"areas\":[\"a_circle\"]}") + "," +
         Conv("out", "controlled", "\"trigger\":{\"kind\":\"leave_area\",\"areas\":[\"a_circle\"]}") + "," +
         Conv("bend", "controlled", "\"trigger\":{\"kind\":\"manual\"},\"when\":{\"inAreas\":[\"a_bend\"],\"notInAreas\":[\"a_circle\"]}"), 0, areasJson);
    {
        Guard lk(g_lock);
        Check(g_areas.size() == 2, "drawn areas are read; unusable ones (two corners, no size, an odd id) are left out");
        if (g_areas.size() == 2)
        {
            const Area& c = g_areas[0];
            const Area& p = g_areas[1];
            Check(AreaContains(c, 200, 0, -50) && AreaContains(c, 229, 0, -50) && !AreaContains(c, 231, 0, -50) && !AreaContains(c, 200, 0, -81),
                  "a circle: inside up to its radius, outside beyond");
            Check(AreaContains(p, 310, 20, 10) && AreaContains(p, 330, 20, 30) && !AreaContains(p, 310, 20, 30) && !AreaContains(p, 345, 20, 10),
                  "a shape with a corner cut out (as a lasso would draw): inside both arms, outside in the cut-out");
            Check(!AreaContains(p, 310, 50, 10) && !AreaContains(p, 310, 5, 10), "an area limited to a range of heights does not count above or below it");
        }
    }
    Arrive();
    Check(mockline::shown.empty(), "standing outside every area nothing starts");
    mock::SetPos(1, 200.0f, 20.0f, -50.0f);
    Steps(2, 300);
    Check(Said("sq") == 1, "walking into a drawn area starts its conversation");
    Finish();
    {
        Guard lk(g_lock);
        std::vector<PageRow> rows;
        PageRows(TabNow, rows);
        bool shown = false;
        for (const PageRow& r : rows) shown = shown || (r.label == "Drawn areas" && r.value == "Market square");
        Check(shown && g_dirView.areaIds == std::vector<std::string>({"a_circle"}), "the Now list and the web tool are told which drawn areas the player is in");
        g_testFire.push_back("bend");
    }
    Step(300);
    Check(Recent("bend", "outside its area") && Said("bend") == 0, "a conversation that needs another area does not play here, and says why");
    mock::SetPos(1, 310.0f, 20.0f, 10.0f);
    Steps(5, 300);
    Check(Said("out") == 1, "leaving the area starts the conversation that waits for that");
    Finish();
    {
        Guard lk(g_lock);
        g_testFire.push_back("bend");
    }
    Step(300);
    Check(Said("bend") == 1, "inside its own area, and outside the one it must not be in, it plays");
    Finish();
    mock::SetPos(1, 101.0f, 20.0f, -50.0f);

    // ---- rotations: conversations that take turns under one shared rule
    mockline::Reset();
    const std::string rot =
        ",\"rotations\":[{\"id\":\"r_road\",\"name\":\"Road chatter\",\"enabled\":true,\"trigger\":{\"kind\":\"interval\",\"minMinutes\":5,\"maxMinutes\":5},"
        "\"when\":{\"combat\":\"calm\"},\"chancePercent\":100,\"cooldownMinutes\":0,\"order\":\"shuffle\"},"
        "{\"id\":\"r_fight\",\"name\":\"Fight openers\",\"trigger\":{\"kind\":\"combat_start\"},\"chancePercent\":50,\"cooldownMinutes\":10,\"order\":\"in_order\"}]";
    const char* member = "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_road\"";
    Load(Conv("m1", "controlled", member) + "," + Conv("m2", "controlled", member) + "," +
         Conv("m3", "controlled", (std::string(member) + ",\"when\":{\"flagsClear\":[\"no_m3\"]}").c_str()) + "," +
         Conv("f1", "controlled", "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_fight\"") + "," +
         Conv("f2", "controlled", "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_fight\""), 0, rot);
    {
        Guard lk(g_lock);
        Check(g_rotations.size() == 2 && g_rotations[0].isRotation && g_rotations[0].order == OrderShuffle && g_rotations[1].order == OrderInTurn &&
              g_rotations[1].groupCooldownSec == 600 && g_convs[0].rotation == "r_road" && g_convs[0].rule.trig == TrigRotation,
              "rotations and their members are read");
    }
    Arrive();
    Steps(9, 30000);
    Check(mockline::shown.empty(), "before the rotation's time nothing plays, although three conversations are in it");
    Steps(2, 30000);
    Check(mockline::shown.size() == 1, "at the rotation's time exactly one of its conversations plays, not all three");
    Finish();
    Steps(11, 30000);
    Finish();
    Steps(11, 30000);
    Finish();
    Check(Said("m1") == 1 && Said("m2") == 1 && Said("m3") == 1, "over three turns each member plays once: nobody twice before everybody had a turn");
    const std::string lastOfRound = mockline::shown.back().voiceFile;
    Steps(11, 30000);
    Finish();
    Check(mockline::shown.size() == 4 && mockline::shown.back().voiceFile != lastOfRound, "then a new round starts, and not with the one that just spoke");
    {
        Guard lk(g_lock);
        SetFlag("no_m3", true);
    }
    const int m3Before = Said("m3");
    for (int i = 0; i < 4; ++i)
    {
        Steps(11, 30000);
        Finish();
    }
    Check(Said("m3") == m3Before && mockline::shown.size() == 8, "a member whose own condition does not hold is passed over; the others keep taking turns");
    MemorySaveIfDirty();
    {
        std::string text;
        const std::string name = "memory\\" + MemoryFileName(playthroughA);
        ReadFileAll(BridgePath(std::wstring(name.begin(), name.end()).c_str()), text);
        Check(text.find("\"rotations\": {") != std::string::npos && text.find("\"r_road\": {\"used\": [") != std::string::npos,
              "whose turn it is is kept in the playthrough's memory file, so a restart does not reshuffle");
    }
    // a rotation set off by fights, with its own chance and its own wait between plays, members in listed order
    g_dir.testRoll = 80;
    mock::SetFight(1, true);
    Step(300);
    Check(Recent("r_fight", "skipped: chance") && Said("f1") == 0, "a rotation's chance is rolled once for the rotation, not once per member");
    mock::SetFight(1, false);
    Steps(5, 2500);
    g_dir.testRoll = 10;
    mock::SetFight(1, true);
    Step(300);
    Check(Said("f1") == 1 && Said("f2") == 0, "with a good roll its first member plays");
    Finish();
    mock::SetFight(1, false);
    Steps(5, 2500);
    mock::SetFight(1, true);
    Step(300);
    Check(Said("f1") == 1 && Said("f2") == 0, "the rotation's own wait (ten minutes here) keeps it quiet in the next fight");
    mock::SetFight(1, false);
    Steps(5, 2500);
    g_clockSkew += 600000;
    Step(300);
    Finish();       // the road rotation is due as well after ten minutes; let its member finish first
    mock::SetFight(1, true);
    Step(300);
    Check(Said("f2") == 1, "after the wait the next member in the listed order has its turn");
    Finish();
    mock::SetFight(1, false);
    Steps(5, 2500);
    {
        Guard lk(g_lock);
        g_player.disabledTrig |= 1u << TrigRotation;
        g_testFire.push_back("r_road");
    }
    Step(300);
    {
        Guard lk(g_lock);
        Check(g_dirView.waiting.empty(), "rotations can be switched off as a whole in the game's Settings list");
        g_player.disabledTrig = 0;
        SetFlag("no_m3", false);
        g_testFire.push_back("r_road");
    }
    const size_t before2 = mockline::shown.size();
    Step(300);
    Check(mockline::shown.size() == before2 + 1, "'act as if its moment came' works for a rotation too");
    Finish();

    // ---- flags and memory by hand; settings kept
    {
        Guard lk(g_lock);
        SetFlag("by_hand", true);
        NotePlayed("noted_by_hand");
    }
    MemorySaveIfDirty();
    MemorySwitch(0);
    MemorySwitch(playthroughA);
    {
        Guard lk(g_lock);
        Check(FlagOn("by_hand") && PlayedCount("noted_by_hand") == 1 && PlayedCount("pailune") == 1, "flags and played conversations survive in the memory file");
        ForgetPlayed("noted_by_hand");
        Check(PlayedCount("noted_by_hand") == 0 && PlayedCount("pailune") == 1, "forgetting one conversation leaves the others");
        ForgetPlayed("*");
        Check(PlayedCount("pailune") == 0, "forgetting everything clears them all");
    }
    SetSettingByName("quietAfterGameTalkSeconds", 25, false, false);
    SetSettingByName("minGapSeconds", 999999, false, false);
    {
        Guard lk(g_lock);
        g_player.disabled = {"x1", "x2"};
        g_player.disabledTrig = 1u << TrigIdle;
        g_captionChoice = kCaptionCount - 1;
    }
    InterlockedExchange(&g_lineLook, 1);
    SaveSettings();
    {
        Guard lk(g_lock);
        g_player = PlayerSettings();
    }
    InterlockedExchange(&g_lineLook, 0);
    g_captionChoice = 0;
    LoadSettings();
    {
        Guard lk(g_lock);
        Check(g_captionChoice == kCaptionCount - 1, "the chosen subtitle language survives a settings reload");
        g_captionChoice = 0;
        const AutoSettings e = EffectiveSettings();
        Check(e.quietSec == 25 && e.minGapSec == 3600 && g_player.disabled.size() == 2 && g_player.disabledTrig == (1u << TrigIdle) && g_lineLook == 1 && !g_player.hasWait,
              "settings changed in the game are kept in the plugin's own file, within their limits; untouched ones keep following the web tool");
    }
    Check(!SetSettingByName("nonsense", 1, false, false) && !SetSettingByName("autoPlay", 1, false, false), "an unknown setting or a value of the wrong kind is refused");
    InterlockedExchange(&g_lineLook, 0);

    // ---- the menu's lists
    Log("self-test part 3h: the Now, Memory and Settings lists");
    Load(Conv("pailune", "Oongka", "\"trigger\":{\"kind\":\"enter_region\",\"regions\":[1102]},\"repeat\":{\"mode\":\"once\"}") + "," +
         Conv("pet", "Kliff", "\"trigger\":{\"kind\":\"interaction\",\"interaction\":\"pet\"}"));
    mock::SetRegions(1, {4});
    Arrive();
    Finish();
    {
        Guard lk(g_lock);
        std::vector<PageRow> rows;
        PageRows(TabNow, rows);
        auto value = [&](const char* label) -> std::string {
            for (const PageRow& r : rows)
                if (r.label == label) return r.value;
            return "(no such row)";
        };
        Check(value("You play") == "Oongka" && value("With you") == "Kliff, Damiane" && value("Where").find("City of Pailune, Pailune") == 0 &&
              value("Fight") == "no" && value("The game is talking").find("no, quiet for") == 0 && value("Playthrough").find("story progress") != std::string::npos,
              "the Now list says in plain words who is played, who is there, where, and whether the game is talking");
        bool header = false, played = false;
        for (const PageRow& r : rows)
        {
            header = header || (r.kind == RowHeader && r.label.find("Latest plays") == 0);
            played = played || (r.kind == RowPlay && r.label.find("pailune") != std::string::npos && r.value == "by itself - played through");
        }
        Check(value("Automatic dialogues").find("on, 2 dialogues") == 0 && header && played,
              "it also shows the latest plays in a section of their own: 'pailune', by itself, played through");
        char state[120] = "";
        bool warn = false;
        ConvRowAuto(g_convs[1], state, sizeof(state), &warn);
        Check(!warn, "a supported petting trigger is available in the menu");
        const bool wasPet = g_sense.pet;
        g_sense.pet = false;
        state[0] = 0;
        ConvRowAuto(g_convs[1], state, sizeof(state), &warn);
        Check(warn && !strcmp(state, "cannot start by itself yet"), "an unavailable interaction reader is reported in the list");
        g_sense.pet = wasPet;
        state[0] = 0;
        ConvRowAuto(g_convs[0], state, sizeof(state), &warn);
        Check(strstr(state, "played") != nullptr, "a conversation that has played shows it");
        SetFlag("door_open", false);
        PageRows(TabMemory, rows);
        int flagRow = -1, playedRow = -1;
        for (size_t i = 0; i < rows.size(); ++i)
        {
            if (rows[i].kind == RowFlag && rows[i].arg == "door_open") flagRow = (int)i;
            if (rows[i].kind == RowPlayed && rows[i].arg == "pailune") playedRow = (int)i;
        }
        Check(flagRow > 0 && playedRow > 0 && rows[flagRow].value == "off" && rows[playedRow].value == "played 1 time", "the Memory list shows flags and what has played");
        PageActivate(TabMemory, flagRow, +1);
        Check(FlagOn("door_open"), "Enter on a flag flips it");
        PageActivate(TabMemory, playedRow, +1);
        Check(PlayedCount("pailune") == 0, "Enter on a played conversation forgets it, so it can play again");
        PageRows(TabSettings, rows);
        Check(rows.size() == SetFirstTrigger + TrigCount - TrigEnterRegion && rows[SetCaption].label == "Dialogue subtitle language"
              && rows[1].label == "Quiet time after the game talks" && rows[1].value == "10 seconds", "the Settings list shows the automatic player's settings");
        const auto startOn = [&](int trig) {
            for (const PageRow& row : rows)
                if (row.arg == std::to_string(SetFirstTrigger + trig) && row.label == std::string("Start ") + kTrigPlain[trig])
                    return row.value == "on";
            return false;
        };
        Check(startOn(TrigInteraction), "the petting switch is present and on");
        Check(startOn(TrigWeather) && startOn(TrigDayPhase),
              "and the two new kinds of start, weather and part of the day, each with its own switch");
        Check(startOn(TrigTemperature),
              "and the body temperature (0.7.4) with its own switch");
        {
            bool named = false, told = false;                // (0.6.0) lines during a cutscene: an experiment, and it says how to be rid of it
            for (const PageRow& r : rows)
                if (r.label == "Start during a cutscene (experimental)")
                {
                    named = true;
                    told = SettingHelp(atoi(r.arg.c_str())).find("Off: every cutscene is as the game has it") != std::string::npos;
                }
            Check(named && told, "lines during a cutscene have a switch of their own, called an experiment");
        }
        PageActivate(TabSettings, 1, +1);
        PageActivate(TabSettings, 1, +1);
        Check(EffectiveSettings().quietSec == 20, "Right or Enter moves a setting up a step");
        PageActivate(TabSettings, 1, -1);
        Check(EffectiveSettings().quietSec == 15, "Left moves it down");
        PageActivate(TabSettings, 0, +1);
        Check(!EffectiveSettings().autoPlay, "automatic conversations can be switched off there");
        PageActivate(TabSettings, 0, +1);
        int enterRow = -1;
        for (size_t i = 0; i < rows.size(); ++i)
            if (rows[i].label == "Start on entering a place") enterRow = (int)i;
        PageActivate(TabSettings, enterRow, +1);
        Check(enterRow > 0 && (g_player.disabledTrig & (1u << TrigEnterRegion)), "and each kind of start separately");
        g_player = PlayerSettings();
    }
    g_scale = 1.0f;
    g_open = true;
    {
        Guard lk(g_lock);
        g_tab = TabConvs;
        g_sel = g_top = 0;
    }
    OnKey(VK_DELETE);
    {
        Guard lk(g_lock);
        Check(IsDisabledByPlayer("pailune"), "Delete on a conversation switches it off for automatic play");
    }
    OnKey(VK_DELETE);
    OnKey(VK_INSERT);
    Step(300);
    Check(Said("pailune") >= 1, "Insert acts as if the selected conversation's moment had come");
    Finish();
    g_open = false;
    RunMenuChecks();
    RunFixChecks();
    RunDayChecks();
    RunComingChecks();
    RunLoadChecks();
    RunTempChecks();
    RunHoldChecks();
    RunVisioneChecks();
    RunPresenceChecks();
    RunFightChecks();
    RunBranchChecks();
    RunRoleChecks();
    RunPickChecks();
    RunMultiTrigChecks();
    RunHeardChecks();
    RunSceneChecks();
    RunCutLineChecks();
    RunPlayChecks();

    // ---- tidy up
    {
        const std::wstring mem = BridgePath(L"memory");
        WIN32_FIND_DATAW fd;
        HANDLE h = FindFirstFileW((mem + L"\\*").c_str(), &fd);
        if (h != INVALID_HANDLE_VALUE)
        {
            do DeleteFileW((mem + L"\\" + fd.cFileName).c_str());
            while (FindNextFileW(h, &fd));
            FindClose(h);
        }
        RemoveDirectoryW(mem.c_str());
        DeleteFileW(BridgePath(L"settings.json").c_str());
        DeleteFileW(BridgePath(L"settings.json.tmp").c_str());
        RemoveDirectoryW(g_bridgeDir);
        g_bridgeDir[0] = 0;
        Guard lk(g_lock);
        g_convs.clear();
        g_play = Playback();
        g_cut = CutOffWait();
        g_mem = Memory();
        g_player = PlayerSettings();
        g_fileDefaults = AutoSettings();
        g_dirView = DirectorView();
        g_now = Situation();
        g_status[0] = 0;
        g_tab = TabKinds;
        g_tabChosen = false;
        g_testFire.clear();
    }
    g_dir = Director();
    InterlockedExchange(&g_memDirty, 0);
    InterlockedExchange(&g_settingsDirty, 0);
    g_testDirect = false;
    g_testNoDebounce = false;
    g_clockSkew = 0;
    g = real;
    g_line = realLine;
    g_sense = realSense;
}
