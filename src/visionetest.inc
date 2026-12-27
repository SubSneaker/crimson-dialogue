// Offline checks for Visione memories (plugin 0.7.9; from 0.7.10 the condition on the last memory watched and a rotation's
// members by priority). Included by selftest.inc.
//   RunVisioneLookupChecks  the real game program file (from RunSenseLookupChecks): is the route found, does it give what was
//                           read by hand, does a changed program switch only what depends on the change off; the memory table.
//   RunVisioneChecks        the stand-in world (from RunAutoChecks, after RunHoldChecks). The stand-ins - the character's
//                           special-mode part and its list of modes, the game's special-mode table, the stage manager's map of
//                           scenes and a scene whose data names its memory, the game's list of lines - are laid out the way
//                           the game's code reads them (re\inv\visione\FINDINGS.md); the addresses the plugin found in the real
//                           program file are pointed at them for these checks only.
// These prove the plugin's logic. That the game keeps the mode and the scene's name where its code says is what the first play
// session shows (re\inv\visione\watch.py, and the "visione:" lines in CDBanter.log).

namespace mockvis
{
    // the game's special-mode table: five modes, ReadMemory (102) at index 2 and ReadMemory_NotMoveLimit (109) at index 4
    static const uint32_t kKeys[5] = {1, 3, 102, 103, 109};
    alignas(16) static uint64_t tableGlobal, table[16], tableIndex[5][6], tableRec[5][4];
    // the special-mode part of the character steered (stand-in character 1) and the modes it has on
    alignas(16) static uint64_t part[0x40], modeList[20], mode[4][4];
    // the stage manager's map of scenes (in holdtest::stageMgr), a scene, and its data naming the memory
    alignas(16) static uint64_t mapRecs[4], mapRec[4][4], scene[0x80], sceneData[0x20], textObj[2];
    alignas(16) static char sceneText[96];

    static void Modes(std::initializer_list<int> indexes)
    {
        int n = 0;
        for (int idx : indexes)
        {
            memset(mode[n], 0, sizeof(mode[n]));
            *(uint16_t*)((uint8_t*)mode[n] + g_sense.spIndex) = (uint16_t)idx;
            ((uint8_t*)mode[n])[g_sense.spReady] = 1;
            modeList[n] = (uint64_t)mode[n];
            ++n;
        }
        *(uint32_t*)((uint8_t*)part + g_sense.spCount) = (uint32_t)n;
        part[g_sense.spList / 8] = (uint64_t)modeList;
    }

    // The slot holding the scene that switched the reading mode on (0 = none).
    static void Slot(uint16_t index, uint64_t handle)
    {
        uint8_t* p = (uint8_t*)part + g_sense.spSlots;
        for (uint32_t off = 0; off + g_sense.spSlotStride <= g_sense.spSlotSpan; off += g_sense.spSlotStride) *(uint16_t*)(p + off) = 0xFFFF;
        if (!handle) return;
        *(uint16_t*)p = index;
        *(uint64_t*)(p + g_sense.spSlotHandle) = handle;
    }

    // The scene `handle` in the stage manager's map; its data, two steps away, holds `text` (a path naming the scene).
    static void Scene(uint64_t handle, const char* text)
    {
        uint8_t* mgr = holdtest::stageMgr;
        memset(mapRec, 0, sizeof(mapRec));
        memset(scene, 0, sizeof(scene));
        memset(sceneData, 0, sizeof(sceneData));
        strcpy_s(sceneText, text);
        textObj[0] = (uint64_t)sceneText;
        mapRec[1][g_sense.stageMapHandle / 8] = handle;
        mapRec[1][g_sense.stageMapObj / 8] = (uint64_t)scene;
        mapRec[0][g_sense.stageMapHandle / 8] = 0x10000077;               // another scene first
        mapRecs[0] = (uint64_t)mapRec[0];
        mapRecs[1] = (uint64_t)mapRec[1];
        *(uint32_t*)(mgr + g_sense.stageMapCount) = 2;
        *(uint64_t*)(mgr + g_sense.stageMapRecs) = (uint64_t)mapRecs;
        scene[0] = (uint64_t)g_base + 0x2000;                               // its class table: any address in the image
        scene[0x58 / 8] = (uint64_t)sceneData;                              // its data ...
        sceneData[3] = (uint64_t)textObj;                                   // ... a string object -> the characters
    }

    static void NoScene() { *(uint32_t*)(holdtest::stageMgr + g_sense.stageMapCount) = 0; }

    // Lays the stand-ins out and points the plugin at them (after mock::Build). The table is checked afresh.
    static void Build()
    {
        memset(table, 0, sizeof(table));
        memset(part, 0, sizeof(part));
        {
            void* recs[5];
            for (int i = 0; i < 5; ++i)
            {
                memset(tableRec[i], 0, sizeof(tableRec[i]));
                recs[i] = tableRec[i];
            }
            mock::LayInfoTable<uint32_t>(table, g_sense.vtSpecialMgr, 5, &tableIndex[0][0], recs, kKeys);
        }
        tableGlobal = (uint64_t)table;
        part[0] = g_sense.vtSpecialPart;
        mock::comps[1][g_sense.spSlot / 8] = (uint64_t)part;
        Modes({0});                                                          // only another mode on
        Slot(0, 0);
        g_sense.specialGlobal = (uintptr_t)&tableGlobal;
        g_sense.visTables = 0;
        g_sense.visIndex[0] = g_sense.visIndex[1] = -1;
        g_visCheckAt = 0;
        VisioneReset();
    }

    static void On(uint64_t handle = 0x10000123) { Modes({0, 2}); Slot(2, handle); }
    static void Off() { Modes({0}); Slot(0, 0); }
}

namespace visionetest
{
    static Situation Read()
    {
        std::vector<Speaker> sp;
        {
            Guard lk(g_lock);
            sp = g_speakers;
        }
        Situation s;
        SenseRead(s, sp, ConvNow());
        return s;
    }

    static bool HasWord(const char* w)
    {
        std::vector<std::string> words;
        SenseSupports(words);
        return std::find(words.begin(), words.end(), w) != words.end();
    }

    static bool Decided(const char* id, const char* part)
    {
        for (const Decision& d : g_dir.recent)
            if (d.id == id && d.what.find(part) != std::string::npos) return true;
        return false;
    }

    static std::string NowValue(const char* label)
    {
        Guard lk(g_lock);
        std::vector<PageRow> rows;
        PageRows(TabNow, rows);
        for (const PageRow& r : rows)
            if (r.label == label) return r.value;
        return "(no such row)";
    }

    static std::string State()
    {
        WriteState();
        std::string text;
        ReadFileAll(BridgePath(L"state.json"), text);
        return text;
    }

    static int Find(const char* text) { return VisioneFromText(text, strlen(text)); }
    static int Index(const char* scene) { return VisioneFind(scene, strlen(scene)); }
}

static void RunVisioneLookupChecks()
{
    using namespace visionetest;
    Log("self-test part 1f: Visione memories, in the real game program file");
    const SenseApi a = g_sense;
    Check(a.visione && a.vtSpecialPart && a.vtSpecialMgr && a.stageMap && a.visTables == 0,
          "the route is found: the special-mode part's own test, its list of modes, the game's special-mode table, the slots naming the scene that switched "
          "a mode on, and the stage manager's map of scenes - each pattern exactly once, everything checked against the classes and against each other");
    if (!a.visione) return;
    if (TestedWithoutClassNames())
        Check(a.vtSpecialPart == ExpectedAddress(0x5B78B20, 0x5B7BBC0) && a.vtSpecialMgr == ExpectedAddress(0x5DC0FA0, 0x5DC4C10),
              "special-mode component and table classes match this build");
    if (g_timestamp == layout::kBuild20500 || g_timestamp == layout::kBuild26776744 || g_timestamp == layout::kBuild26949954 || g_timestamp == layout::kBuild27031466 ||
        TestedWithoutClassNames())
        Check(a.spSlot == 0x178 && a.spList == 0xE8 && a.spCount == 0xF0 && a.spIndex == 0x0C && a.spReady == 0x19 &&
                  a.specialGlobal == g_base + (g_timestamp == layout::kBuild20500 ? 0x724AD30 : g_timestamp == layout::kBuild26776744 ? 0x7250F10 : g_timestamp == layout::kBuild26949954 ? 0x73F6450
                                               : Shares20702Addresses() ? 0x70AFCA0 : g_timestamp == layout::kBuild27311695 ? 0x70ABBE0 : 0x73F63D0) &&
                  a.spSlots == 0x30 && a.spSlotSpan == 0x30 && a.spSlotStride == 0x18 && a.spSlotHandle == 8 && a.stageCurrent == 0x48 &&
                  a.stageMapCount == 0x13C && a.stageMapRecs == 0x150 && a.stageMapHandle == 8 && a.stageMapObj == 0x10,
              "the Visione table, active modes and stage manager match this build");
    VisioneTablesTick(ConvNow());
    Check(g_sense.visTables == 0 && !HasWord("trigger:visione_memory") && !HasWord("hold_visione") && TriggerAvailable(TrigVisione),
          "with the game not running its special-mode table cannot be read: the Visione waits (not a failure), and the web tool is not offered it yet");

    // a game update that changes the route must switch the Visione (or only the memory's name) off, and nothing else
    const Section* code = nullptr;
    for (const Section& s : g_sections)
        if (g.fnShow >= s.va && g.fnShow < s.va + s.size) code = &s;
    uintptr_t slot = 0, recs = 0;
    if (code)
    {
        CountAlternatives(*code, layout::kPatSpecialSlot, &slot);
        CountAlternatives(*code, layout::kPatStageMapRecs, &recs);
    }
    uint8_t old = 0, dummy = 0;
    if (slot && PokeByte(slot + 3, 0x70, &old))
    {
        ResolveSenseApi();
        const bool onlyThat = !g_sense.visione && g_sense.temperature && g_sense.weather && g_sense.daytime && g_sense.battle && g_sense.region && g_sense.story;
        const bool silent = !HasWord("trigger:visione_memory") && !TriggerAvailable(TrigVisione);
        PokeByte(slot + 3, old, &dummy);
        Check(onlyThat && silent, "a program that reaches a character's parts differently in the Visione's test loses the Visione only (not offered, no such "
                                  "start); the rest keeps working");
    }
    else Check(false, "could prepare a changed-program check for the Visione");
    if (recs && PokeByte(recs + 14, 0x10, &old))
    {
        ResolveSenseApi();
        const bool nameOnly = g_sense.visione && !g_sense.stageMap;
        PokeByte(recs + 14, old, &dummy);
        Check(nameOnly, "a program whose map of scenes looks different loses only the way to the scene's data (which memory); the Visione itself is still told");
    }
    else Check(false, "could prepare the changed-program check for the scene map");
    ResolveSenseApi();
    Check(g_sense.visione && g_sense.stageMap && g_sense.spSlot == a.spSlot, "with the program restored, the Visione's route is found again");

    // ---- the memory table (visione_data.h, made from the game's data by re\gen_visione.py)
    bool sorted = true, found = true;
    for (size_t i = 0; i < kVisioneCount; ++i)
    {
        if (i && strcmp(kVisioneMemories[i - 1].scene, kVisioneMemories[i].scene) >= 0) sorted = false;
        if (Index(kVisioneMemories[i].scene) != (int)i) found = false;
    }
    Check(kVisioneCount >= 400 && sorted && found, "the table of the game's Visione memories (412 scenes) is sorted and every scene name finds its own entry");
    const int sink = Index("cd_seq_memory_sinkhole_0001");
    Check(sink >= 0 && !strcmp(VisioneName(sink), "Sinkhole") && kVisioneMemories[sink].knowledge == 1003609 && kVisioneMemories[sink].lines == 6 &&
              Index("cd_seq_memory_sinkhole_000") < 0 && Index("cd_seq_memory_sinkhole_00011") < 0 && Index("cd_seq_memory") < 0,
          "'Sinkhole' (knowledge 1003609, 6 spoken lines); a name that is only the beginning of one, or goes on past it, is no memory");
    const int cow = Index("cd_seq_memory_whycowdead_0001_dlc");
    Check(Find("binarydev__/stageseq/memory/cd_seq_memory_sinkhole_0001") == sink && Find("x cd_seq_memory_sinkhole_0001_413708727 y") == sink &&
              Find("unique_damian_memory_sinkhole_0001_npc_00_00003") == sink && Find("ntm_adult_4_memory_whycowdead_0001_dlc_player_00_00012") == cow &&
              Find("cd_seq_memory_nosuchplace_0001") < 0 && Find("memory_sinkhole_0001_npc_x0_00003") < 0 && Find("cd_seq_") < 0,
          "a memory is told from its scene's path, a stage file of it (name plus a number), or a voice file of one of its lines; nothing else counts");
}

static void RunLastVisioneChecks();   // below
static void RunReactionChecks();      // below (0.7.11)

static void RunVisioneChecks()
{
    using namespace autotest;
    using namespace visionetest;
    Log("self-test part 3zc: Visione memories - the reader and the tracker, against stand-ins laid out as the game's code reads them");
    const bool ready = g_sense.visione && g_sense.vtSpecialPart && g_sense.spList && g_sense.stageMap && g_bridgeDir[0];
    Check(ready, "the Visione's route is pinned down in the real program file");
    if (!ready) return;
    mock::Build();
    mock::SetRegions(1, {4});
    mock::SetQuest(layout::kFirstQuest, 5, 111111, 222222);
    mockline::Reset();
    mockline::InstallHold();
    holdtest::InstallStage();
    mockvis::Build();
    refreshSpeakers = true;

    // ---- the game's table
    mockvis::tableGlobal = 0;                                 // the game has not made its tables yet
    Situation s = Read();
    Check(!s.hasVisione && s.inWorld && g_sense.visTables == 0 && !HasWord("trigger:visione_memory"),
          "while the game's special-mode table cannot be read nothing is told and the web tool is not offered it; it is looked at again");
    mockvis::tableGlobal = (uint64_t)mockvis::table;
    g_visCheckAt = 0;
    s = Read();
    Check(g_sense.visTables == 1 && g_sense.visIndex[0] == 2 && g_sense.visIndex[1] == 4 && HasWord("trigger:visione_memory") && HasWord("hold_visione"),
          "once it can be read: ReadMemory (key 102) is the game's mode 2 here, ReadMemory_NotMoveLimit (109) mode 4 - looked up by key; the web tool is "
          "offered trigger:visione_memory and hold_visione");
    Check(s.hasVisione && !s.visioneOn, "with only another mode on (the lantern's search, say), no memory plays");
    mockvis::On(0x10000123);
    s = Read();
    const bool readOn = s.visioneOn && s.visioneReady && s.visioneStage == 0x10000123;
    mockvis::Modes({4});
    mockvis::Slot(0, 0);
    const Situation noLimit = Read();
    Check(readOn && noLimit.visioneOn && !noLimit.visioneStage, "ReadMemory on: a memory plays, and the slot names its scene; ReadMemory_NotMoveLimit counts "
                                                                 "the same (no slot in use: the scene is not known)");
    mockvis::On();
    mockvis::part[0] = g.vtAiComp;
    const Situation otherClass = Read();
    mockvis::part[0] = g_sense.vtSpecialPart;
    *(uint32_t*)((uint8_t*)mockvis::part + g_sense.spCount) = 17;
    const Situation many = Read();
    mockvis::On();
    Check(!otherClass.hasVisione && !many.hasVisione && Read().visioneOn,
          "not read at all: a part of another class in that slot, or more than 16 modes on (a corrupt list); read again once it looks right");
    mock::SetInfoKey<uint32_t>(&mockvis::tableIndex[0][0], mockvis::tableRec[4], 4, 108);
    g_sense.visTables = 0;
    g_visCheckAt = 0;
    Read();
    const bool tableBad = g_sense.visTables == -1 && !HasWord("trigger:visione_memory") && !TriggerAvailable(TrigVisione);
    mock::SetInfoKey<uint32_t>(&mockvis::tableIndex[0][0], mockvis::tableRec[4], 4, 109);
    g_sense.visTables = 0;
    g_visCheckAt = 0;
    mockvis::Off();
    Check(tableBad && Read().hasVisione && g_sense.visTables == 1,
          "a table without one of the two reading modes: the Visione cannot be told (reason in the log), it is not offered, no such start; good again once it has them");

    // ---- rules
    {
        std::vector<Conversation> list;
        char why[200];
        const bool ok = ParseConversations(
            "{\"contract\":2,\"conversations\":["
            "{\"id\":\"a\",\"name\":\"A\",\"steps\":[],\"trigger\":{\"kind\":\"visione_memory\",\"memories\":[\"cd_seq_memory_sinkhole_0001\",\"Bad Name\","
            "\"cd_seq_memory_hiddentreasure_0001\"],\"toTheEnd\":true}},"
            "{\"id\":\"b\",\"name\":\"B\",\"steps\":[],\"trigger\":{\"kind\":\"visione_memory\"}}]}",
            list, why, sizeof(why));
        Check(ok && list.size() == 2 && list[0].rule.trig == TrigVisione && list[0].rule.memories.size() == 2 && list[0].rule.memories[1] == "cd_seq_memory_hiddentreasure_0001" &&
                  list[0].rule.toTheEnd && list[1].rule.memories.empty() && !list[1].rule.toTheEnd,
              "reads the start 'after watching a Visione memory': its memories (a name that cannot be a scene is left out) and 'only if watched to the end'; "
              "none listed = any memory");
        if (ok && list.size() == 2)
            Check(StartWords(list[0]) == "After watching the Visione memory 'Sinkhole' or 'Hidden Treasure', only if watched to the end (it plays right after, ahead of the usual gap)" &&
                      StartWords(list[1]) == "After watching any Visione memory (it plays right after, ahead of the usual gap)",
                  "the menu says it in plain words, with the memories' names, and that it plays right after the memory (0.7.11)");
    }

    // ---- a memory watched to the end: held like a cutscene, named, over, its start
    mockline::Reset();
    mockvis::Off();
    mockvis::Scene(0x10000123, "binarydev__/stageseq/memory/cd_seq_memory_sinkhole_0001");
    const std::string sinkOnly = "\"trigger\":{\"kind\":\"visione_memory\",\"memories\":[\"cd_seq_memory_sinkhole_0001\"]}";
    Load(Conv("v_any", "controlled", "\"trigger\":{\"kind\":\"visione_memory\"},\"priority\":3") + "," + Conv("v_sink", "controlled", (sinkOnly + ",\"priority\":2").c_str()) + "," +
         Conv("v_end", "controlled", "\"trigger\":{\"kind\":\"visione_memory\",\"toTheEnd\":true},\"priority\":1") + "," +
         Conv("v_other", "controlled", "\"trigger\":{\"kind\":\"visione_memory\",\"memories\":[\"cd_seq_memory_hiddentreasure_0001\"]}") + "," +
         Conv("v_timer", "controlled", "\"trigger\":{\"kind\":\"interval\",\"minMinutes\":1,\"maxMinutes\":1}"));
    Arrive();
    Step(1000);
    const DWORD playBefore = PlayClockNow(), realBefore = ConvNow();
    mockvis::On(0x10000123);
    Step(250);
    bool held;
    {
        Guard lk(g_lock);
        held = g_hold.holding && g_hold.talk == TalkVisione && !strcmp(HoldWords(g_hold.why), "watching a Visione memory");
    }
    const std::string rowWatching = NowValue("Visione memory");
    const std::string stWatching = State();
    Check(held && rowWatching.find("watching 'Sinkhole', for ") == 0 &&
              stWatching.find("\"whyKey\":\"visione\"") != std::string::npos &&
              stWatching.find("\"visione\":{\"watching\":true,\"key\":\"cd_seq_memory_sinkhole_0001\",\"name\":\"Sinkhole\"") != std::string::npos,
          ("the reading mode comes on: Crimson Dialogue holds ('watching a Visione memory', whyKey 'visione'), and finds which memory from the scene's data "
           "(Now: '" + rowWatching + "')").c_str());
    // its six lines, said one after the other (two seconds each), while the timers stand
    for (int i = 0; i < 6; ++i)
    {
        mockline::ListAdd(900 + i, 2.0f, 0xB0100500);
        Steps(10, 250);
    }
    const DWORD playDuring = PlayClockNow() - playBefore, realDuring = ConvNow() - realBefore;
    Check(mockline::shown.empty() && Said("v_timer") == 0 && realDuring >= 15000 && playDuring < 1000,
          "while it plays nothing starts, and the automatic player's clock stands still (every timer and wait with it), as for a cutscene");
    Steps(4, 250);                                            // the last line is over
    mockvis::Off();
    Step(250);
    const bool stillHeld = g_hold.talk == TalkVisione;
    Step(250);
    bool over;
    {
        Guard lk(g_lock);
        over = g_hold.talk == TalkNone && !g_visView.watching && g_visView.hasLast && g_visView.lastToEnd && g_visView.lastLines == 6 && g_visView.lastTotal == 6;
    }
    Check(stillHeld && over && Decided("v_any", "its moment came") && Decided("v_sink", "its moment came") && Decided("v_end", "its moment came") &&
              !Decided("v_other", "its moment came"),
          "after two readings without the mode it is over, watched to the end (6 of its 6 lines said): 'any memory', 'Sinkhole' and 'only if watched to "
          "the end' start; the one for another memory does not");
    Steps(4, 250);
    const bool settleFirst = mockline::shown.empty();
    Steps(4, 250);
    const bool firstSoon = Said("v_any") == 1 && Said("v_sink") == 0 && Said("v_end") == 0;
    for (int i = 0; i < 20 && (Said("v_any") == 0 || Said("v_sink") == 0 || Said("v_end") == 0); ++i) Step(1000);
    const std::string rowLast = NowValue("Visione memory");
    const std::string stLast = State();
    Check(settleFirst && firstSoon && Said("v_any") == 1 && Said("v_sink") == 1 && Said("v_end") == 1 && Said("v_other") == 0,
          "reactions to the memory (0.7.11): 1 s after it nothing yet (the short settle), by 2 s the first plays - not after the 10 s quiet time "
          "after the game talked - the highest priority first, then the others one right after the other");
    Check(rowLast.find("last watched: 'Sinkhole', ") == 0 && rowLast.find(" ago, to the end") != std::string::npos &&
              stLast.find("\"visione\":null,\"lastVisione\":{\"key\":\"cd_seq_memory_sinkhole_0001\",\"name\":\"Sinkhole\",\"toTheEnd\":true,\"skippedWhy\":\"\"") !=
                  std::string::npos,
          ("the Now list and state.json show the last one watched (Now: '" + rowLast + "')").c_str());

    // ---- a memory skipped: one of its lines is taken off before its end as it ends
    mockline::Reset();
    Load(Conv("v_any", "controlled", "\"trigger\":{\"kind\":\"visione_memory\"},\"priority\":3") + "," +
         Conv("v_end", "controlled", "\"trigger\":{\"kind\":\"visione_memory\",\"toTheEnd\":true},\"priority\":1"));
    Arrive();
    mockvis::On(0x10000123);
    Step(250);
    for (int i = 0; i < 4; ++i)
    {
        mockline::ListAdd(910 + i, 2.0f, 0xB0100500);
        Steps(10, 250);
    }
    mockline::ListAdd(914, 4.0f, 0xB0100500);
    Steps(2, 250);
    mockline::ListRemove(914);                                // the exit key: the scene stops, its line with it
    mockvis::Off();
    Steps(2, 250);
    bool skipped;
    {
        Guard lk(g_lock);
        skipped = g_visView.hasLast && !g_visView.lastToEnd && g_visView.lastWhy.find("cut off with 3.") != std::string::npos;
    }
    Check(skipped && Decided("v_any", "its moment came") && Decided("v_end", "was not watched to the end"),
          "skipped with the exit key (its line taken off with 3.5 s left): 'any memory' starts, 'only if watched to the end' does not, and says why");
    for (int i = 0; i < 20 && Said("v_any") == 0; ++i) Step(1000);
    Check(Said("v_any") == 1 && Said("v_end") == 0 && State().find("\"toTheEnd\":false,\"skippedWhy\":\"one of its lines was cut off") != std::string::npos,
          "state.json says it was skipped, and why");

    // ---- which memory cannot be read: only starts for any memory come; a memory left after a moment counts as skipped
    mockline::Reset();
    mockvis::NoScene();
    Load(Conv("v_any", "controlled", "\"trigger\":{\"kind\":\"visione_memory\"},\"priority\":3") + "," + Conv("v_sink", "controlled", sinkOnly.c_str()));
    Arrive();
    mockvis::On(0x10000123);
    Steps(20, 250);
    mockvis::Off();
    Steps(2, 250);
    bool unknown;
    {
        Guard lk(g_lock);
        unknown = g_visView.hasLast && g_visView.lastMem < 0 && !g_visView.lastToEnd && g_visView.lastWhy == kVisNotKnownWhy;   // (0.9.0)
    }
    const std::string rowUnknown = NowValue("Visione memory");
    Check(unknown && Decided("v_any", "its moment came") && Decided("v_sink", "could not be read") && rowUnknown.find("last watched: one Crimson Dialogue could not name") == 0,
          "a memory whose scene cannot be looked up (and with no lines on screen): it is still held and over, not counted as watched to the end (0.9.0), "
          "'any memory' starts, the one for 'Sinkhole' says which memory could not be read");
    mockvis::On(0x10000123);
    Steps(2, 250);
    mockvis::Off();
    Steps(2, 250);
    {
        Guard lk(g_lock);
        Check(!g_visView.lastToEnd && g_visView.lastWhy == "it ended after less than 3 seconds", "a memory left after half a second counts as skipped");
    }
    for (int i = 0; i < 20 && Said("v_any") == 0; ++i) Step(1000);

    // ---- the name from the game's lines when the scene cannot be looked up: their voice files are named after the scene
    mockline::Reset();
    Load(Conv("v_sink", "controlled", sinkOnly.c_str()));
    Arrive();
    mockvis::On(0x10000123);
    Step(250);
    mockline::ListAdd(920, 3.0f, 0xB0100500);
    static mockline::Block voice{(char*)"unique_damian_memory_sinkhole_0001_npc_00_00003", 0, 1};
    for (int i = 0; i < mockline::kListMax; ++i)
        if (mockline::listUsed[i] && *(int32_t*)(mockline::listRec[i].b + 0x1C) == 920) *(uint64_t*)(mockline::listRec[i].b + layout::kRecVoiceFile) = (uint64_t)&voice;
    Steps(6, 250);
    {
        Guard lk(g_lock);
        Check(g_visView.watching && g_visView.mem == Index("cd_seq_memory_sinkhole_0001"), "with no scene to look at, the game's line on screen names the memory");
    }
    mockvis::Off();
    Steps(20, 1000);
    Check(Said("v_sink") == 1, "... and its start for 'Sinkhole' comes");

    // ---- a dialogue in progress is cut off by a memory, as by a cutscene (0.7.8)
    mockline::Reset();
    mockvis::Scene(0x10000123, "binarydev__/stageseq/memory/cd_seq_memory_sinkhole_0001");
    Load(holdtest::Multi("vd", "\"trigger\":{\"kind\":\"manual\"}"));
    Arrive();
    {
        char msg[200] = {};
        Conversation c;
        {
            Guard lk(g_lock);
            c = g_convs[0];
        }
        ConvStartWith(c, msg, sizeof(msg), HowHand, "");
    }
    for (int i = 0; i < 20 && Said("vd_1") == 0; ++i) Step(250);
    mockvis::On(0x10000123);
    Step(250);
    {
        Guard lk(g_lock);
        Check(Said("vd_1") == 1 && g_cut.active && g_cut.talk == TalkVisione && CutOffAt().find("by a Visione memory at line") == 0,
              "a dialogue playing when a memory begins is cut off 'by a Visione memory' (played again from the start or skipped, as after a cutscene)");
    }
    mockvis::Off();
    Steps(30, 1000);
    RunLastVisioneChecks();
    RunReactionChecks();
    mockvis::Off();
    VisioneReset();
    Steps(2, 250);
    mock::comps[1][g_sense.spSlot / 8] = 0;
}

// ---- plugin 0.7.10: the condition "the last Visione memory watched", and a rotation member's priority deciding first ----------

namespace visionetest
{
    static const CondItem* Item(const std::vector<CondItem>& items, const std::string& text)
    {
        for (const CondItem& it : items)
            if (it.text == text) return &it;
        return nullptr;
    }

    // Watches a memory in the stand-in world: `scene` is named in the scene's data; `lines` of its spoken lines are said (2 s
    // each), the first after 4 s.
    static void Watch(const char* scene, int lines)
    {
        using namespace autotest;
        mockline::ListClear();
        mockvis::Scene(0x10000123, (std::string("binarydev__/stageseq/memory/") + scene).c_str());
        mockvis::On(0x10000123);
        Steps(16, 250);
        for (int i = 0; i < lines; ++i)
        {
            mockline::ListAdd(930 + i, 2.0f, 0xB0100500);
            Steps(10, 250);
        }
        Steps(4, 250);
        mockvis::Off();
        Steps(2, 250);
    }

    // After a memory: whatever its start picked plays (after the quiet time after the game talked) and finishes. The id of what
    // played, "" when nothing did.
    static std::string PlayedNext()
    {
        using namespace autotest;
        const size_t before = mockline::shown.size();
        for (int i = 0; i < 25 && mockline::shown.size() == before; ++i) Step(1000);
        Finish();
        if (mockline::shown.size() == before) return "";
        const std::string f = mockline::shown[before].voiceFile;
        return f.rfind("unique_x_", 0) == 0 ? f.substr(9) : f;
    }

    static Situation Now()
    {
        Guard lk(g_lock);
        return g_now;
    }

    // A rotation's round starts afresh (its turns are kept in the playthrough's memory across the checks).
    static void ForgetTurns(const char* rot)
    {
        Guard lk(g_lock);
        if (std::vector<std::string>* t = TurnsOf(rot, false)) t->clear();
    }
}

static void RunLastVisioneChecks()
{
    using namespace autotest;
    using namespace visionetest;
    Log("self-test part 3zc2: the last Visione memory watched as a condition, and a rotation's members by priority (0.7.10)");
    const int sink = Index("cd_seq_memory_sinkhole_0001"), cow = Index("cd_seq_memory_whycowdead_0001_dlc");

    // ---- reading the condition
    {
        std::vector<Conversation> list;
        char why[200];
        const bool ok = ParseConversations(
            "{\"contract\":2,\"conversations\":["
            "{\"id\":\"a\",\"name\":\"A\",\"steps\":[],\"trigger\":{\"kind\":\"manual\"},\"when\":{\"lastVisioneIs\":[\"cd_seq_memory_sinkhole_0001\",\"Bad Name\","
            "\"cd_seq_memory_sinkhole_0001\",\"cd_seq_memory_whycowdead_0001_dlc\"],\"lastVisioneToEnd\":true}},"
            "{\"id\":\"b\",\"name\":\"B\",\"steps\":[],\"trigger\":{\"kind\":\"manual\"},\"when\":{\"lastVisioneIs\":[\"Bad Name\"]}},"
            "{\"id\":\"c\",\"name\":\"C\",\"steps\":[],\"trigger\":{\"kind\":\"manual\"},\"when\":{\"lastVisioneIs\":[]}},"
            "{\"id\":\"d\",\"name\":\"D\",\"steps\":[],\"trigger\":{\"kind\":\"manual\"},\"when\":{\"lastVisioneToEnd\":true}}]}",
            list, why, sizeof(why));
        Check(ok && list.size() == 4 && list[0].rule.lastVisAsked && list[0].rule.lastVisIs.size() == 2 && list[0].rule.lastVisIs[1] == "cd_seq_memory_whycowdead_0001_dlc" &&
                  list[0].rule.lastVisToEnd && list[1].rule.lastVisAsked && list[1].rule.lastVisIs.empty() && !list[2].rule.lastVisAsked && !list[2].rule.lastVisToEnd &&
                  !list[3].rule.lastVisAsked && list[3].rule.lastVisToEnd,
              "reads lastVisioneIs (each memory once; a name that cannot be a scene is left out, and a list of only such names still asks) and "
              "lastVisioneToEnd; an empty list asks nothing");
    }

    // ---- the condition against the last memory watched, with the menu's words
    mockline::Reset();
    Load(Conv("l_sink", "controlled", "\"trigger\":{\"kind\":\"manual\"},\"when\":{\"lastVisioneIs\":[\"cd_seq_memory_sinkhole_0001\"]}") + "," +
         Conv("l_both", "controlled", "\"trigger\":{\"kind\":\"manual\"},\"when\":{\"lastVisioneIs\":[\"cd_seq_memory_sinkhole_0001\",\"cd_seq_memory_whycowdead_0001_dlc\"],"
                                      "\"lastVisioneToEnd\":true}") + "," +
         Conv("l_end", "controlled", "\"trigger\":{\"kind\":\"manual\"},\"when\":{\"lastVisioneToEnd\":true}") + "," +
         Conv("l_bad", "controlled", "\"trigger\":{\"kind\":\"manual\"},\"when\":{\"lastVisioneIs\":[\"Bad Name\"]}") + "," +
         Conv("l_unk", "controlled", "\"trigger\":{\"kind\":\"manual\"},\"when\":{\"lastVisioneIs\":[\"cd_seq_memory_nosuchplace_0001\"]}") + "," +
         Conv("l_none", "controlled", "\"trigger\":{\"kind\":\"manual\"},\"when\":{\"lastVisioneIs\":[]}"));
    VisioneReset();
    Arrive();
    {
        std::vector<Speaker> sp;
        {
            Guard lk(g_lock);
            sp = g_speakers;
        }
        const Situation base = Now();
        auto eval = [&](const char* id, bool has, int mem, bool toEnd, const char** why, std::vector<CondItem>* items) {
            Situation x = base;
            x.hasLastVisione = has;
            x.lastVisioneMem = has ? mem : -1;
            x.lastVisioneToEnd = has && toEnd;
            const Conversation* c = FindConv(g_dir, id);
            return c && EvalWhen(g_dir, c->rule, x, why, items, &sp);
        };
        const char *w1 = "", *w2 = "", *w3 = "", *w4 = "", *w5 = "";
        std::vector<CondItem> i1, i2;
        const bool none1 = eval("l_sink", false, -1, false, &w1, &i1), none2 = eval("l_end", false, -1, false, &w2, nullptr), none3 = eval("l_none", false, -1, false, &w3, nullptr);
        const CondItem* it = Item(i1, "The last Visione memory watched is 'Sinkhole'");
        Check(!none1 && !none2 && none3 && !strcmp(w1, "no Visione memory was watched since the game was started or loaded") && it && it->mark == 2 &&
                  it->value == "no - none watched since the game was started or loaded",
              "before any memory is watched: lastVisioneIs and lastVisioneToEnd do not hold (the menu: 'no - none watched since the game was started or "
              "loaded'); an empty list asks nothing");
        i1.clear();
        i2.clear();
        const bool a1 = eval("l_sink", true, sink, true, &w1, &i1), a2 = eval("l_both", true, sink, true, &w2, &i2), a3 = eval("l_end", true, sink, true, &w3, nullptr),
                   a4 = eval("l_bad", true, sink, true, &w4, nullptr), a5 = eval("l_unk", true, sink, true, &w5, nullptr);
        it = Item(i1, "The last Visione memory watched is 'Sinkhole'");
        const CondItem* it2 = Item(i2, "The last Visione memory watched is 'Sinkhole' or 'The Missing Cow', watched to the end");
        Check(a1 && a2 && a3 && !a4 && !a5 && it && it->mark == 1 && it->value == "yes - last memory watched: 'Sinkhole', to the end" && it2 && it2->mark == 1,
              "after 'Sinkhole' watched to the end: 'is Sinkhole' holds, 'is Sinkhole or The Missing Cow, watched to the end' holds, 'watched to the end' "
              "holds; a list of only names that are no memory, or a memory Crimson Dialogue does not know, never holds");
        i2.clear();
        const bool b1 = eval("l_sink", true, sink, false, &w1, nullptr), b2 = eval("l_both", true, sink, false, &w2, &i2), b3 = eval("l_end", true, sink, false, &w3, nullptr);
        it2 = Item(i2, "The last Visione memory watched is 'Sinkhole' or 'The Missing Cow', watched to the end");
        Check(b1 && !b2 && !b3 && !strcmp(w2, "the last Visione memory watched was skipped") && it2 && it2->mark == 2 &&
                  it2->value == "no - last memory watched: 'Sinkhole', skipped",
              "after 'Sinkhole' skipped: 'is Sinkhole' still holds; with lastVisioneToEnd it does not ('no - last memory watched: 'Sinkhole', skipped')");
        i1.clear();
        const bool c1 = eval("l_sink", true, cow, true, &w1, &i1), c2 = eval("l_both", true, cow, true, &w2, nullptr);
        it = Item(i1, "The last Visione memory watched is 'Sinkhole'");
        Check(!c1 && c2 && !strcmp(w1, "the last Visione memory watched was another one") && it && it->value == "no - last memory watched: 'The Missing Cow', to the end",
              "after another memory ('The Missing Cow'): 'is Sinkhole' does not hold, 'is Sinkhole or The Missing Cow' does");
        const bool d1 = eval("l_sink", true, -1, true, &w1, nullptr), d2 = eval("l_end", true, -1, true, &w2, nullptr);
        Check(!d1 && d2 && !strcmp(w1, "which Visione memory was watched last could not be read"),
              "after a memory Crimson Dialogue could not name: 'is Sinkhole' does not hold (and says why); 'watched to the end' alone still can");
        const int tables = g_sense.visTables;
        g_sense.visTables = -1;
        i1.clear();
        const bool e1 = eval("l_sink", true, sink, true, &w1, &i1);
        g_sense.visTables = tables;
        it = Item(i1, "The last Visione memory watched is 'Sinkhole'");
        Check(!e1 && it && it->mark == 3 && it->value == "cannot be read in this game version",
              "where Visione memories cannot be read in the game version it never holds, and the menu says so");
    }

    // ---- the real thing: watched in the stand-in world, kept, shown in the details, forgotten when a save is loaded
    Watch("cd_seq_memory_sinkhole_0001", 6);
    {
        const Situation x = Now();
        Check(x.hasLastVisione && x.lastVisioneMem == sink && x.lastVisioneToEnd, "a memory watched is the last one watched from the reading it ends with");
    }
    {
        Guard lk(g_lock);
        g_openIds = {"l_sink"};
    }
    Step(250);
    {
        Guard lk(g_lock);
        auto at = g_liveAt.find("l_sink");
        const CondItem* it = at != g_liveAt.end() ? Item(g_live[at->second].items, "The last Visione memory watched is 'Sinkhole'") : nullptr;
        Check(it && it->mark == 1 && it->value == "yes - last memory watched: 'Sinkhole', to the end",
              ("the details of a dialogue show the live check: '" + std::string(it ? it->value : "(missing)") + "'").c_str());
        g_openIds.clear();
    }
    mock::worldSlot = 0;                                      // a moment without a character steered
    Step(1000);
    mock::worldSlot = (uint64_t)mock::world;
    Steps(2, 250);
    const bool keptShort = Now().hasLastVisione;
    mock::worldSlot = 0;                                      // back to the title screen, a save is loaded
    Steps(3, 1000);
    bool forgot;
    {
        Guard lk(g_lock);
        forgot = !g_visView.hasLast;
    }
    mock::worldSlot = (uint64_t)mock::world;
    refreshSpeakers = true;
    Arrive();
    const char* w = "";
    const Conversation* ls = FindConv(g_dir, "l_sink");
    const bool after = ls && EvalWhen(g_dir, ls->rule, Now(), &w);
    Check(keptShort && forgot && !after && !strcmp(w, "no Visione memory was watched since the game was started or loaded") &&
              NowValue("Visione memory") == "none watched since the game was started or loaded",
          "a moment without a character keeps the last memory; out of the world for 2 seconds or more (a save being loaded) forgets it");

    // ---- a rotation's members by priority: of those that can play, only the highest are picked from (dice rolled for real)
    mockline::Reset();
    {
        const std::string rot = ",\"rotations\":[{\"id\":\"r_rnd\",\"name\":\"Random\",\"enabled\":true,\"trigger\":{\"kind\":\"interval\",\"minMinutes\":60,"
                                "\"maxMinutes\":60},\"chancePercent\":100,\"order\":\"random\"},"
                                "{\"id\":\"r_turn\",\"name\":\"In turn\",\"enabled\":true,\"trigger\":{\"kind\":\"interval\",\"minMinutes\":60,\"maxMinutes\":60},"
                                "\"chancePercent\":100,\"order\":\"in_order\"}]";
        const std::string rnd = "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_rnd\"", turn = "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_turn\"";
        Load(Conv("q1", "controlled", rnd.c_str()) + "," + Conv("q2", "controlled", rnd.c_str()) + "," + Conv("q3", "controlled", rnd.c_str()) + "," +
                 Conv("qp", "controlled", (rnd + ",\"priority\":5,\"when\":{\"flagsSet\":[\"want_qp\"]}").c_str()) + "," +
                 Conv("ta", "controlled", turn.c_str()) + "," + Conv("tb", "controlled", (turn + ",\"priority\":5,\"when\":{\"flagsSet\":[\"want_tb\"]}").c_str()) + "," +
                 Conv("tc", "controlled", turn.c_str()),
             0, rot);
        Arrive();
        AutoSettings set;
        {
            Guard lk(g_lock);
            set = EffectiveSettings();
        }
        const Situation x = Now();
        auto pick = [&](const char* rotId) {
            const Conversation* rc = FindConv(g_dir, rotId);
            g_dir.waiting.clear();
            if (rc) FireRotation(g_dir, *rc, x, set, ConvNow(), false);
            const std::string id = g_dir.waiting.empty() ? "" : g_dir.waiting.back().id;
            g_dir.waiting.clear();
            return id;
        };
        g_dir.testDice = false;
        std::unordered_map<std::string, int> off, on;
        for (int i = 0; i < 300; ++i) ++off[pick("r_rnd")];
        {
            Guard lk(g_lock);
            SetFlag("want_qp", true);
        }
        for (int i = 0; i < 300; ++i) ++on[pick("r_rnd")];
        g_dir.testDice = true;
        Check(off["qp"] == 0 && off["q1"] >= 50 && off["q2"] >= 50 && off["q3"] >= 50 && off["q1"] + off["q2"] + off["q3"] == 300,
              ("while the priority-5 member cannot play, the others are picked at random as before (300 picks: " + std::to_string(off["q1"]) + ", " +
               std::to_string(off["q2"]) + ", " + std::to_string(off["q3"]) + ")").c_str());
        Check(on["qp"] == 300, "once it can play, the priority-5 member is picked every time ahead of the priority-0 ones");
        Check(Decided("qp", "ahead of 3 others that could play (its priority 5 is the highest among those that haven't had a turn this round)"),
              "the decision says why it was picked");
        // in turn: the preferred pick counts as a normal turn, the next is the one after it in the listed order
        std::string seq;
        ForgetTurns("r_turn");
        auto turnOnce = [&](bool want) {
            {
                Guard lk(g_lock);
                SetFlag("want_tb", want);
            }
            const std::string id = pick("r_turn");
            Guard lk(g_lock);
            if (!id.empty()) NoteTurn("r_turn", id);
            seq += (seq.empty() ? "" : ",") + id;
        };
        turnOnce(false);
        turnOnce(true);
        turnOnce(false);
        turnOnce(false);
        Check(seq == "ta,tb,tc,ta", ("in turn: ta, then tb as soon as it can play (priority 5), then tc after it, then ta: " + seq).c_str());
        {
            Guard lk(g_lock);
            SetFlag("want_qp", false);
            SetFlag("want_tb", false);
        }
    }

    // ---- 0.7.11, by rounds: the "Random barks" case - two priority-2 lines and 22 priority-0 members, shuffled. A higher
    // priority goes first in a round, then gives way: over a round every member that can play has its turn
    mockline::Reset();
    {
        const std::string rot = ",\"rotations\":[{\"id\":\"r_barks\",\"name\":\"Random barks\",\"enabled\":true,\"trigger\":{\"kind\":\"interval\","
                                "\"minMinutes\":60,\"maxMinutes\":60},\"chancePercent\":100,\"order\":\"shuffle\"}]";
        const std::string m = "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_barks\"";
        std::string convs = Conv("hi_a", "controlled", (m + ",\"priority\":2").c_str()) + "," + Conv("hi_b", "controlled", (m + ",\"priority\":2").c_str());
        for (int i = 0; i < 22; ++i)
        {
            char id[8];
            sprintf_s(id, "z%02d", i);
            convs += "," + Conv(id, "controlled", m.c_str());
        }
        Load(convs, 0, rot);
        Arrive();
        ForgetTurns("r_barks");
        AutoSettings set;
        {
            Guard lk(g_lock);
            set = EffectiveSettings();
        }
        const Situation x = Now();
        auto pickOne = [&]() {
            const Conversation* rc = FindConv(g_dir, "r_barks");
            g_dir.waiting.clear();
            if (rc) FireRotation(g_dir, *rc, x, set, ConvNow(), false);
            const std::string id = g_dir.waiting.empty() ? "" : g_dir.waiting.back().id;
            g_dir.waiting.clear();
            Guard lk(g_lock);
            if (!id.empty()) NoteTurn("r_barks", id);      // as when it has played
            return id;
        };
        g_dir.testDice = false;
        std::vector<std::string> first, second;
        for (int i = 0; i < 24; ++i) first.push_back(pickOne());
        for (int i = 0; i < 3; ++i) second.push_back(pickOne());
        g_dir.testDice = true;
        std::vector<std::string> sorted = first;
        std::sort(sorted.begin(), sorted.end());
        const bool distinct = std::unique(sorted.begin(), sorted.end()) == sorted.end() && sorted.size() == 24 && sorted.front() == "hi_a";
        const auto hi = [](const std::string& id) { return id == "hi_a" || id == "hi_b"; };
        bool zeros = true;
        for (int i = 2; i < 24; ++i) zeros = zeros && !hi(first[i]);
        std::string order;
        for (const std::string& id : first) order += (order.empty() ? "" : ",") + id;
        Check(distinct && hi(first[0]) && hi(first[1]) && zeros,
              ("a round of 24 picks: the two priority-2 lines first, then each of the 22 others once - none twice, none left out: " + order).c_str());
        Check(hi(second[0]) && hi(second[1]) && second[0] != second[1] && !hi(second[2]),
              ("the next round starts again with the priority-2 lines, then the others: " + second[0] + "," + second[1] + "," + second[2]).c_str());
        Check(Decided(second[1].c_str(), "ahead of 22 others that could play (its priority 2 is the highest among those that haven't had a turn this round)"),
              "the log says why: 'picked by the rotation ... ahead of 22 others that could play (its priority 2 is the highest among those that haven't had a "
              "turn this round)'");
        {
            Guard lk(g_lock);
            g_openIds = {"r_barks"};
        }
        Step(250);
        std::string hiRow, zRow;
        {
            Guard lk(g_lock);
            auto at = g_liveAt.find("r_barks");
            if (at != g_liveAt.end())
                for (const CondItem& c : g_live[at->second].members)
                {
                    if (c.text == second[0]) hiRow = c.value;
                    if (c.text == "z05" && c.text != second[2]) zRow = c.value;
                }
            g_openIds.clear();
        }
        Check(hiRow == "has had its turn this round - it comes again once every one that can play has had theirs" &&
                  (zRow == "could take its turn" || zRow.empty()),
              ("the rotation's details say who has had a turn this round: '" + hiRow + "'").c_str());
        ForgetTurns("r_barks");
    }

    // ---- the whole thing: a rotation started by any Visione memory, general lines (priority 0) and lines for particular
    // memories (lastVisioneIs, priority 10)
    mockline::Reset();
    {
        const std::string rot = ",\"rotations\":[{\"id\":\"r_mem\",\"name\":\"After a memory\",\"enabled\":true,\"trigger\":{\"kind\":\"visione_memory\"},"
                                "\"chancePercent\":100,\"cooldownMinutes\":0,\"order\":\"shuffle\"}]";
        const std::string m = "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_mem\"";
        Load(Conv("b1", "controlled", m.c_str()) + "," + Conv("b2", "controlled", m.c_str()) + "," + Conv("b3", "controlled", m.c_str()) + "," +
                 Conv("s_sink", "controlled", (m + ",\"priority\":10,\"when\":{\"lastVisioneIs\":[\"cd_seq_memory_sinkhole_0001\"]}").c_str()) + "," +
                 Conv("s_cow", "controlled", (m + ",\"priority\":10,\"when\":{\"lastVisioneIs\":[\"cd_seq_memory_whycowdead_0001_dlc\"],\"lastVisioneToEnd\":true}").c_str()),
             0, rot);
        VisioneReset();
        Arrive();
        ForgetTurns("r_mem");
        std::string seq;
        Watch("cd_seq_memory_sinkhole_0001", 6);
        const bool why1 = Decided("s_sink", "ahead of 3 others that could play (its priority 10 is the highest among those that haven't had a turn this round)");
        {
            Guard lk(g_lock);
            g_openIds = {"r_mem"};
        }
        Step(250);
        std::string rows;
        bool details = false;
        {
            Guard lk(g_lock);
            auto at = g_liveAt.find("r_mem");
            if (at != g_liveAt.end())
            {
                const std::vector<CondItem>& ms = g_live[at->second].members;
                for (const CondItem& c : ms) rows += c.text + ": " + c.value + "; ";
                details = ms.size() == 5 && ms[0].mark == 2 && ms[0].value == "could play, but one with a higher priority goes first this round (0 here, 10 there)" &&
                          ms[3].mark == 1 && ms[3].value == "could take its turn (priority 10)" && ms[4].mark == 2 &&
                          ms[4].value == "the last Visione memory watched was another one";
            }
            g_openIds.clear();
        }
        Check(details, ("the rotation's details say who would be picked and why the others would not: " + rows).c_str());
        seq += PlayedNext();
        Watch("cd_seq_memory_abyss_platform_0001", 0);         // another memory (one without spoken lines)
        seq += "," + PlayedNext();
        Watch("cd_seq_memory_sinkhole_0001", 6);
        seq += "," + PlayedNext();
        Watch("cd_seq_memory_whycowdead_0001_dlc", 1);         // skipped: 1 of its 12 lines
        seq += "," + PlayedNext();
        Watch("cd_seq_memory_whycowdead_0001_dlc", 6);         // watched to the end
        seq += "," + PlayedNext();
        Watch("cd_seq_memory_abyss_platform_0001", 0);
        seq += "," + PlayedNext();
        Watch("cd_seq_memory_abyss_platform_0001", 0);
        seq += "," + PlayedNext();
        Watch("cd_seq_memory_sinkhole_0001", 6);
        seq += "," + PlayedNext();
        Check(why1 && seq == "s_sink,b1,b2,b3,s_cow,b1,b2,s_sink",
              ("by rounds (0.7.11): after 'Sinkhole' its own line plays, not a general one; after another memory a general one; after 'Sinkhole' again a "
               "general one - its own line already had its turn this round; after 'The Missing Cow' skipped a general one (its line wants it watched to "
               "the end), watched to the end its own line; once every one that could play had its turn a new round starts, not with the last one; "
               "after 'Sinkhole' in the new round its own line again: " + seq).c_str());
    }
}

// ---- plugin 0.7.11: a reaction to an event (a Visione memory watched, a quest or quest step finished - a boss beaten) plays right
// after it, ahead of the usual gap ----------------------------------------------------------------------------------------------

namespace visionetest
{
    static void Fire(const char* id)
    {
        Guard lk(g_lock);
        g_testFire.push_back(id);
    }

    // What holds a waiting dialogue back right now, "(not waiting)" when it does not wait.
    static std::string WaitingFor(const char* id)
    {
        Guard lk(g_lock);
        for (const Waiting& w : g_dirView.waiting)
            if (w.id == id) return w.blockedBy;
        return "(not waiting)";
    }

    static std::string ComingText(const char* id)
    {
        Guard lk(g_lock);
        for (const ComingRow& c : g_coming)
            if (c.id == id) return c.text;
        return "(no row)";
    }

    // The keys of the lines said since `from`, in order.
    static std::string SaidOrder(size_t from)
    {
        std::string s;
        for (size_t i = from; i < mockline::shown.size(); ++i)
        {
            const std::string f = mockline::shown[i].voiceFile;
            s += (s.empty() ? "" : ",") + (f.rfind("unique_x_", 0) == 0 ? f.substr(9) : f);
        }
        return s;
    }

    static bool Playing()
    {
        Guard lk(g_lock);
        return g_play.active;
    }
}

static void RunReactionChecks()
{
    using namespace autotest;
    using namespace visionetest;
    Log("self-test part 3zc3: a reaction to an event plays right after it, ahead of the usual gap (0.7.11)");
    uint8_t* mgr = (uint8_t*)mockline::manager;
    const std::string rot = ",\"rotations\":[{\"id\":\"r_vis\",\"name\":\"After a memory\",\"enabled\":true,\"trigger\":{\"kind\":\"visione_memory\"},"
                            "\"chancePercent\":100,\"cooldownMinutes\":0,\"order\":\"random\"}]";
    const std::string m = "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_vis\"";
    const std::string convs = Conv("first", "controlled", "\"trigger\":{\"kind\":\"manual\"}") + "," + Conv("next", "controlled", "\"trigger\":{\"kind\":\"manual\"}") +
                              "," + Conv("m_gen", "controlled", m.c_str()) + "," +
                              Conv("m_sink", "controlled", (m + ",\"priority\":5,\"when\":{\"lastVisioneIs\":[\"cd_seq_memory_sinkhole_0001\"]}").c_str());

    // ---- the case in the report: a dialogue played a moment ago (the gap of 30 s has not passed), then a memory is watched
    mockline::Reset();
    Load(convs, 30, rot);
    VisioneReset();
    Arrive();
    ForgetTurns("r_vis");
    Fire("first");
    Step(300);
    Finish();
    const bool firstPlayed = Said("first") == 1 && g_dir.anyAutoYet;
    Watch("cd_seq_memory_sinkhole_0001", 6);
    Steps(4, 250);
    const bool settle = Said("m_sink") == 0;
    Steps(4, 250);
    const bool soon = Said("m_sink") == 1;
    const DWORD sinceFirst = PlayClockNow() - g_dir.lastAutoEndAt;
    Check(firstPlayed && settle && soon && sinceFirst < 30000 && Decided("m_sink", "as a reaction to 'Sinkhole' - starts right away, ahead of the usual gap") &&
              Decided("m_sink", "started as a reaction to 'Sinkhole'"),
          ("the report's case: a dialogue played " + std::to_string(sinceFirst / 1000) + " s of play ago (the gap is 30 s), a memory is watched to the end: "
           "its reaction is picked 'as a reaction to 'Sinkhole' - starts right away, ahead of the usual gap', waits only the short settle (nothing at 1 s) and "
           "plays by 2 s").c_str());
    Finish();
    Steps(12, 1000);                                          // past the quiet time after the game talked (10 s), not past the gap
    Fire("next");
    Step(300);
    const std::string nextWait = WaitingFor("next");
    Check(Said("next") == 0 && nextWait == "the last dialogue was a moment ago",
          ("after the reaction the usual gap (30 s) applies to the next ordinary dialogue: 15 s after the reaction it waits ('" + nextWait + "')").c_str());

    // ---- straight into a menu after the memory: the reaction waits through it (longer than the 20 s 'wait for a quiet moment at
    // most') and plays about 1.5 s after the menu closes
    mockline::Reset();
    Load(convs, 30, rot);
    VisioneReset();
    Arrive();
    ForgetTurns("r_vis");
    Fire("first");
    Step(300);
    Finish();
    Watch("cd_seq_memory_sinkhole_0001", 6);
    mockline::SetPaused(true);
    Step(100);
    Steps(30, 1000);
    const std::string inMenu = WaitingFor("m_sink");
    const std::string coming = ComingText("r_vis");
    const std::string st = State();
    std::string held;
    {
        Guard lk(g_lock);
        held = g_dirView.holdBack;
    }
    mockline::SetPaused(false);
    Step(250);
    Steps(3, 250);
    const bool afterMenuSettle = Said("m_sink") == 0;
    Steps(4, 250);
    Check(inMenu == "the game is paused or in a menu" && afterMenuSettle && Said("m_sink") == 1,
          "a menu opened right after the memory: the reaction waits through 30 s of it (it is not dropped), and plays about 1.5 s after the menu closes - "
          "not after the gap");
    Check(coming == "picked 'm_sink' - reaction to 'Sinkhole': starts as soon as you're back in the game - held back: the game is paused or in a menu" &&
              held == "the game is paused or in a menu" && st.find("\"reactionTo\":\"'Sinkhole'\"") != std::string::npos,
          ("Coming up says 'picked 'm_sink' - reaction to 'Sinkhole': starts as soon as you're back in the game' (no gap countdown): '" + coming +
           "'; state.json's waiting list has reactionTo").c_str());
    Finish();

    // ---- a boss beaten (its quest step finished), a scripted scene right after it: the reaction waits the scene out (30 s), then
    // plays about 1.5 s after it - not after the quiet time after the game talked (10 s), not after the gap (30 s)
    const uint32_t step = 1000258;
    mockline::Reset();
    mock::SetMission(step, 2);
    Load(Conv("first", "controlled", "\"trigger\":{\"kind\":\"manual\"}") + "," +
             Conv("boss", "controlled", "\"trigger\":{\"kind\":\"quest_completed\",\"missions\":[1000258]}"),
         30);
    Arrive();
    Fire("first");
    Step(300);
    Finish();
    mock::SetMission(step, 5);
    *(uint64_t*)(mgr + layout::kMgrFloor) = 0x235;
    Step(300);
    Steps(30, 1000);
    const std::string inScene = WaitingFor("boss");
    *(uint64_t*)(mgr + layout::kMgrFloor) = 0;
    Step(250);
    Steps(3, 250);
    const bool sceneSettle = Said("boss") == 0;
    Steps(4, 250);
    const std::string what = FinishedWords(1, step);
    Check(inScene == "a scripted talk" && sceneSettle && Said("boss") == 1 && Decided("boss", ("as a reaction to " + what).c_str()),
          ("a boss beaten - its quest step finished (" + what + ") - with a scripted scene right after: the reaction waits 30 s of the scene without being "
           "dropped, then plays about 1.5 s after it, ahead of the gap and the quiet time after the game talked").c_str());
    Finish();
    mock::SetMission(step, 2);

    // ---- several waiting at once: reactions first, the higher priority first, equal ones in the order they came; an ordinary
    // dialogue (priority 9) after them
    mockline::Reset();
    Load(Conv("o_hi", "controlled", "\"trigger\":{\"kind\":\"manual\"},\"priority\":9") + "," +
         Conv("v_r", "controlled", "\"trigger\":{\"kind\":\"visione_memory\"},\"priority\":1") + "," +
         Conv("q_r", "controlled", "\"trigger\":{\"kind\":\"quest_completed\",\"missions\":[1000258]},\"priority\":1") + "," +
         Conv("q_hi", "controlled", "\"trigger\":{\"kind\":\"quest_completed\",\"missions\":[1000258]},\"priority\":3"));
    Arrive();
    mockline::SetPaused(true);
    Step(100);
    Fire("v_r");
    Step(300);
    Fire("q_r");
    Step(300);
    Fire("o_hi");
    Step(300);
    Fire("q_hi");
    Step(300);
    const std::string oWait = WaitingFor("o_hi");
    mockline::SetPaused(false);
    const size_t from = mockline::shown.size();
    for (int i = 0; i < 40 && Said("o_hi") == 0; ++i) Step(500);
    Finish();
    const std::string seq = SaidOrder(from);
    Check(seq == "q_hi,v_r,q_r,o_hi" && oWait == "the game is paused or in a menu",
          ("reactions go ahead of an ordinary dialogue whatever its priority; between reactions the higher priority first, then the one that came first: " + seq).c_str());

    // ---- one of our dialogues plays when the quest step is finished: the reaction starts right after it ends (no gap)
    mockline::Reset();
    Load(holdtest::Multi("long", "\"trigger\":{\"kind\":\"manual\"}") + "," +
             Conv("boss", "controlled", "\"trigger\":{\"kind\":\"quest_completed\",\"missions\":[1000258]}"),
         30);
    Arrive();
    Fire("long");
    Step(300);
    Step(1000);
    mock::SetMission(step, 5);
    Step(300);
    const std::string whilePlaying = WaitingFor("boss");
    int endedAt = -1, saidAt = -1;
    for (int i = 0; i < 80 && saidAt < 0; ++i)
    {
        Step(250);
        if (endedAt < 0 && !Playing() && Said("long_3") == 1) endedAt = i;
        if (Said("boss") == 1) saidAt = i;
    }
    Check(whilePlaying == "another dialogue is playing" && endedAt >= 0 && saidAt >= endedAt && (saidAt - endedAt) * 250 <= 1000 && Said("long_3") == 1,
          ("finished while one of ours plays: the reaction waits for it ('" + whilePlaying + "') and starts " + std::to_string((saidAt - endedAt) * 250) +
           " ms after it ends - no gap").c_str());
    Finish();
    mock::SetMission(step, 2);

    // ---- another memory begins while a reaction to the one before waits: that reaction is dropped, the new memory gets its own
    mockline::Reset();
    Load(Conv("v_any", "controlled", "\"trigger\":{\"kind\":\"visione_memory\"}"));
    VisioneReset();
    Arrive();
    Watch("cd_seq_memory_sinkhole_0001", 6);
    mockline::SetPaused(true);
    Step(100);
    Steps(3, 1000);
    const bool waited = WaitingFor("v_any") == "the game is paused or in a menu";
    mockvis::Scene(0x10000123, "binarydev__/stageseq/memory/cd_seq_memory_whycowdead_0001_dlc");
    mockvis::On(0x10000123);
    Steps(2, 250);
    const bool droppedOld = Decided("v_any", "dropped: another Visione memory began before it could play") && WaitingFor("v_any") == "(not waiting)";
    mockline::SetPaused(false);
    Watch("cd_seq_memory_whycowdead_0001_dlc", 7);
    Steps(8, 250);
    Check(waited && droppedOld && Said("v_any") == 1 && Decided("v_any", "as a reaction to 'The Missing Cow'"),
          "another memory begun (from the menu) while the reaction to the one before waits: that reaction is dropped; the new memory's own reaction plays");
    Finish();

    // ---- out of the world for a while (a save loaded) while a reaction waits: it is dropped
    mockline::SetPaused(true);
    Step(100);
    Fire("v_any");
    Step(300);
    const bool waitsAgain = WaitingFor("v_any") == "the game is paused or in a menu";
    mockline::SetPaused(false);
    mock::worldSlot = 0;
    Steps(3, 1000);
    mock::worldSlot = (uint64_t)mock::world;
    refreshSpeakers = true;
    Arrive();
    Steps(4, 1000);
    Check(waitsAgain && Decided("v_any", "dropped: you left the world before it could play") && Said("v_any") == 1,
          "a reaction still waiting when the player leaves the world for a few seconds (a save loaded) is dropped, not played in the next moment");

    // ---- a dialogue the memory cut off does not go first: the reaction does, and the cut-off one is skipped this time
    mockline::Reset();
    Load(holdtest::Multi("vd", "\"trigger\":{\"kind\":\"manual\"}") + "," + Conv("v_any", "controlled", "\"trigger\":{\"kind\":\"visione_memory\"}"));
    VisioneReset();
    Arrive();
    {
        char msg[200] = {};
        Conversation c;
        {
            Guard lk(g_lock);
            c = g_convs[0];
        }
        ConvStartWith(c, msg, sizeof(msg), HowHand, "");
    }
    for (int i = 0; i < 20 && Said("vd_1") == 0; ++i) Step(250);
    Watch("cd_seq_memory_sinkhole_0001", 6);
    bool cutWaits;
    {
        Guard lk(g_lock);
        cutWaits = g_cut.active;
    }
    Steps(8, 250);
    bool cutGone;
    {
        Guard lk(g_lock);
        cutGone = !g_cut.active;
    }
    Steps(20, 1000);
    Check(cutWaits && cutGone && Said("v_any") == 1 && Said("vd_1") == 1,
          "a dialogue the memory cut off waits to play again, but the reaction to the memory goes first (by 2 s) and the cut-off one is skipped this time");
    Finish();
}

// For the link test (re\selftest.py): what the plugin tells the web tool about Visione memories, with the route found in the real
// program file and the game's table taken as checked. `scene` "" = back to not checked and nothing watched; `watching` 1 = it plays
// now, 0 = it was the last one watched (`toTheEnd`, `seconds`).
extern "C" __declspec(dllexport) int CDBanter_VisioneTestView(const char* scene, int watching, int seconds, int toTheEnd)
{
    Guard lk(g_lock);
    const int m = scene && *scene ? VisioneFind(scene, strlen(scene)) : -1;
    g_visView = VisioneView();
    if (!scene || !*scene) g_sense.visTables = 0;
    else
    {
        g_sense.visTables = 1;
        if (watching)
        {
            g_visView.watching = true;
            g_visView.mem = m;
            g_visView.seconds = seconds;
            g_visView.linesSeen = 2;
        }
        else
        {
            g_visView.hasLast = true;
            g_visView.lastMem = m;
            g_visView.lastSec = seconds;
            g_visView.lastToEnd = toTheEnd != 0;
            g_visView.lastTotal = m >= 0 ? kVisioneMemories[m].lines : 0;
            g_visView.lastLines = toTheEnd ? g_visView.lastTotal : 1;
            g_visView.lastWhy = toTheEnd ? "" : "only 1 of its " + std::to_string(g_visView.lastTotal) + " lines were said";
            g_visView.lastEndedAt = ConvNow();
        }
    }
    InterlockedExchange(&g_stateDirty, 1);
    return g_sense.visione && m >= 0 ? 1 : (g_sense.visione && (!scene || !*scene) ? 1 : 0);
}
