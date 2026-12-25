// Offline checks for the body temperature (plugin 0.7.4). Included by selftest.inc.
//   RunTempLookupChecks  the real game program file (from RunSenseLookupChecks): is the route found, does it give what was
//                        read by hand, does a changed program switch the temperature off (and only that).
//   RunTempChecks        the stand-in world (from RunAutoChecks, after RunLoadChecks). The stand-ins - the game's data root, its
//                        stage-name table, its status table, two characters' elemental blocks - are laid out the way the game's
//                        code reads them (re\inv\temp\FINDINGS.md, sections B and D); the addresses the plugin found in the
//                        real program file are pointed at them for these checks only.
// These prove the plugin's logic. That the game keeps the stage where its code says is what the first play session shows
// (re\inv\temp\watch.py, and the "situation: ... body temperature" lines in CDBanter.log).

namespace mocktemp
{
    alignas(16) static uint64_t rootGlobal, dataObj[2], root[4], r1[0x20], namesTable[0x20], nameList[48], nameObj[48], infoGlobal, infoMgr[16], infoIndex[4][6];
    alignas(16) static uint8_t r2[0x200], infoRec[4][0x40], block[2][0x100], states[2][(layout::kTempMaxEntries + 4) * 8];
    alignas(16) static char nameText[48][24];
    static int nameCount = 0;
    static const uint32_t kInfoKeys[4] = {1000000, 1000013, layout::kStatusTemperature, 1000015};   // the game's index for Temperature: 2

    // The game's stage-name table holding these names in this order: a stage's number is its place in the list.
    static void Names(std::initializer_list<const char*> names)
    {
        nameCount = 0;
        for (const char* n : names)
        {
            if (nameCount >= 48) break;
            strcpy_s(nameText[nameCount], n);
            nameObj[nameCount] = (uint64_t)nameText[nameCount];          // a string object: +0 -> its characters
            nameList[nameCount] = (uint64_t)&nameObj[nameCount];
            ++nameCount;
        }
        *(uint32_t*)((uint8_t*)namesTable + g_sense.tempNamesCount) = (uint32_t)nameCount;
        *(uint64_t*)((uint8_t*)namesTable + g_sense.tempNamesList) = (uint64_t)nameList;
    }

    static void StandardNames()                  // other elemental stages mixed in; the numbers are not the HUD's
    {
        Names({"Shock", "Freeze", "Melt", "None", "Burn", "Cold", "Spark", "BurnPhase1", "FreezePhase1", "Hot", "Smoke"});
    }

    static int Num(const char* game)
    {
        for (int i = 0; i < nameCount; ++i)
            if (!_stricmp(nameText[i], game)) return i;
        return -1;
    }

    // A character's sorted list of (status key, stage number): who 0 = Oongka (stand-in character 1), 1 = Kliff (character 2).
    static void Entries(int who, std::initializer_list<std::pair<uint32_t, int>> list)
    {
        memset(states[who], 0, sizeof(states[who]));
        uint32_t n = 0;
        for (const auto& e : list)
        {
            memcpy(states[who] + 8 * n, &e.first, 4);
            states[who][8 * n + 4] = (uint8_t)e.second;
            ++n;
        }
        *(uint32_t*)(block[who] + g_sense.tempStateCount) = n;
        *(uint64_t*)(block[who] + g_sense.tempStateList) = (uint64_t)states[who];
    }

    // The character's Temperature stage by the game's name, among two other statuses.
    static void Stage(int who, const char* game)
    {
        Entries(who, {{1000005, 0}, {layout::kStatusTemperature, Num(game)}, {1000015, 1}});
    }

    static void Count(int who, uint32_t n) { *(uint32_t*)(block[who] + g_sense.tempStateCount) = n; }

    // Lays out the game's data root, its status table and the two characters' elemental blocks, and points the plugin at them
    // (after mock::Build, which clears the characters' status parts). The tables are then checked afresh.
    static void Build()
    {
        memset(root, 0, sizeof(root));
        memset(r1, 0, sizeof(r1));
        memset(r2, 0, sizeof(r2));
        memset(namesTable, 0, sizeof(namesTable));
        memset(infoMgr, 0, sizeof(infoMgr));
        root[g_sense.tempRootA / 8] = (uint64_t)r1;
        r1[g_sense.tempRootB / 8] = (uint64_t)r2;
        r1[g_sense.tempNamesOff / 8] = (uint64_t)namesTable;
        *(uint16_t*)(r2 + g_sense.tempIndexOff) = 2;
        {
            void* recs[4];
            for (int i = 0; i < 4; ++i)
            {
                memset(infoRec[i], 0, sizeof(infoRec[i]));
                recs[i] = infoRec[i];
            }
            mock::LayInfoTable<uint32_t>(infoMgr, 0, 4, &infoIndex[0][0], recs, kInfoKeys);   // the key where this build keeps it
        }
        infoGlobal = (uint64_t)infoMgr;
        dataObj[0] = (uint64_t)root;                       // as in the game: global -> data object -> data root (+0x08 ...)
        rootGlobal = (uint64_t)dataObj;
        StandardNames();
        for (int who = 0; who < 2; ++who)
        {
            const int a = who ? 2 : 1;
            memset(block[who], 0, sizeof(block[who]));
            *(uint64_t*)block[who] = (uint64_t)mock::status[a];          // the block points back at its status part
            mock::status[a][0] = g_sense.vtStatusPart;
            mock::status[a][g_sense.tempBlockOff / 8] = (uint64_t)block[who];
        }
        Stage(0, "Cold");
        Stage(1, "Hot");
        g_sense.tempRoot = (uintptr_t)&rootGlobal;
        g_sense.tempInfoGlobal = (uintptr_t)&infoGlobal;
        g_sense.tempTables = 0;
        g_sense.tempWhy[0] = 0;
        g_tempCheckAt = 0;
    }

    static void Recheck()                         // the tables are looked at again on the next reading
    {
        g_sense.tempTables = 0;
        g_sense.tempWhy[0] = 0;
        g_tempCheckAt = 0;
    }
}

namespace temptest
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

    static bool AnyWord()
    {
        return HasWord("when:temperatureIs") || HasWord("when:temperatureIsNot") || HasWord("trigger:temperature_change");
    }

    static bool AllWords()
    {
        return HasWord("when:temperatureIs") && HasWord("when:temperatureIsNot") && HasWord("trigger:temperature_change");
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

    static bool HasLine(const char* text, int kind, const char* value = nullptr, int mark = -1)
    {
        for (const ConvLine& l : g_lines)
            if (l.kind == kind && l.a == text && (!value || l.b == value) && (mark < 0 || l.mark == mark)) return true;
        return false;
    }

    static const ComingRow* Coming(const char* id)
    {
        for (const ComingRow& r : g_coming)
            if (r.id == id) return &r;
        return nullptr;
    }

    static int PageRowOf(int tab, const char* label)
    {
        std::vector<PageRow> rows;
        PageRows(tab, rows);
        for (size_t i = 0; i < rows.size(); ++i)
            if (rows[i].label == label) return (int)i;
        return -1;
    }
}

static void RunTempLookupChecks()
{
    Log("self-test part 1d: the body temperature, in the real game program file");
    const SenseApi a = g_sense;
    Check(a.temperature && a.vtStatusPart && a.tempTables == 0,
          "its route is found: four patterns, each exactly once, checked against each other and against what the plugin already reads; the class of a "
          "character's status part");
    if (!a.temperature) return;
    const bool b20500 = g_timestamp == layout::kBuild20500, bNew = g_timestamp == layout::kBuild26776744;
    if (b20500 || bNew)
        Check(a.tempRoot == g_base + (b20500 ? 0x7245558 : 0x724B6E8) && a.tempInfoGlobal == g_base + (b20500 ? 0x72463C8 : 0x724C568) && a.tempRootA == 0x08 && a.tempRootB == 0x10 && a.tempIndexOff == 0xAA &&
                  a.tempStatusSlot == 0x20 && a.tempBlockOff == 0x20 && a.tempStateList == 0x70 && a.tempStateCount == 0x78 && a.tempInfoKeyOff == 0x08 &&
                  a.tempNamesOff == 0x50 && a.tempNamesList == 0x78 && a.tempNamesCount == 0x80,
              b20500 ? "it gives what was read by hand for build 2.05.00 (re\\inv\\temp\\FINDINGS.md): data root image+0x7245558, status table image+0x72463C8, "
                       "parts +0x68 -> status +0x20 -> elemental block +0x20 -> stage list +0x70 / count +0x78; names root +8 +0x50 -> list +0x78 / count +0x80"
                     : "it gives what was read for Steam build 26776744 (re\\inv\\port\\handread.py): data root image+0x724B6E8, status table image+0x724C568, "
              "parts +0x68 -> status +0x20 -> elemental block +0x20 -> stage list +0x70 / count +0x78; names root +8 +0x50 -> list +0x78 / count +0x80");
    else if (g_timestamp == layout::kBuild26949954)
        Check(a.tempRoot == g_base + 0x73F10E8 && a.tempInfoGlobal == g_base + 0x73F2228 && a.tempRootA == 0x08 && a.tempRootB == 0x10 && a.tempIndexOff == 0xA2 &&
                  a.tempStatusSlot == 0x20 && a.tempBlockOff == 0x20 && a.tempStateList == 0x70 && a.tempStateCount == 0x78 && a.tempInfoKeyOff == 0x00 &&
                  a.tempNamesOff == 0x50 && a.tempNamesList == 0x70 && a.tempNamesCount == 0x78,
              "it gives what was read for 2.06, Steam build 26949954 (re\\inv\\port\\handread-26949954.txt): data root image+0x73F10E8, the Temperature "
              "index at root +8 +0x10 +0xA2, status table image+0x73F2228 (the key at record +0), parts +0x68 -> status +0x20 -> elemental block +0x20 -> "
              "stage list +0x70 / count +0x78; names root +8 +0x50 -> list +0x70 / count +0x78");
    else if (g_timestamp == layout::kBuild27031466)
        Check(a.tempRoot == g_base + 0x73F1068 && a.tempInfoGlobal == g_base + 0x73F21A8 && a.tempRootA == 0x08 && a.tempRootB == 0x10 && a.tempIndexOff == 0xA2 &&
                  a.tempStatusSlot == 0x20 && a.tempBlockOff == 0x20 && a.tempStateList == 0x70 && a.tempStateCount == 0x78 && a.tempInfoKeyOff == 0x00 &&
                  a.tempNamesOff == 0x50 && a.tempNamesList == 0x70 && a.tempNamesCount == 0x78,
              "it gives what was read for 2.0.6.01, Steam build 27031466 (re\\inv\\port\\handread-27031466.txt): data root image+0x73F1068, the Temperature "
              "index at root +8 +0x10 +0xA2, status table image+0x73F21A8 (the key at record +0), parts +0x68 -> status +0x20 -> elemental block +0x20 -> "
              "stage list +0x70 / count +0x78; names root +8 +0x50 -> list +0x70 / count +0x78");
    else if (TestedWithoutClassNames())
        Check(a.tempRoot == ExpectedAddress(0x70A6888, 0x70AA948) && a.tempInfoGlobal == ExpectedAddress(0x70A7100, 0x70AB1C0) && a.tempRootA == 0x08 && a.tempRootB == 0x10 && a.tempIndexOff == 0xB2 &&
                  a.tempStatusSlot == 0x20 && a.tempBlockOff == 0x20 && a.tempStateList == 0x70 && a.tempStateCount == 0x78 && a.tempInfoKeyOff == 0x00 &&
                  a.tempNamesOff == 0x50 && a.tempNamesList == 0x80 && a.tempNamesCount == 0x88 && a.vtStatusPart == ExpectedAddress(0x5B791A0, 0x5B7C248),
              "temperature data, stage names, status table and component match this build");
    TempTablesTick(false, ConvNow());
    Check(g_sense.tempTables == 0 && !temptest::AnyWord(),
          "with the game not running its tables cannot be read: the temperature waits (not a failure), and the web tool is not offered it yet");

    // a game update that changes the route must switch the temperature off, and nothing else
    const Section* code = nullptr;
    for (const Section& s : g_sections)
        if (g.fnShow >= s.va && g.fnShow < s.va + s.size) code = &s;
    uintptr_t list = 0, names = 0, goal = 0;
    if (code)
    {
        CountAlternatives(*code, layout::kPatTempNameList, &list);
        CountAlternatives(*code, layout::kPatTempNames, &names);
        CountAlternatives(*code, layout::kPatTempGoal, &goal);
    }
    struct Change { uintptr_t at; uint8_t value; const char* what; };
    const Change changes[] = {
        {list ? list + 14 : 0, 0x3B, "a program whose stage-name look-up looks different (its pattern is not found)"},
        {names ? names + 3 : 0, (uint8_t)(names ? *(uint8_t*)(names + 3) + 8 : 0), "a program whose stage names hang under another data root"},
        {goal ? goal + 96 : 0, 0x70, "a program that reaches a character's parts differently"},
    };
    for (const Change& c : changes)
    {
        uint8_t old = 0, dummy = 0;
        if (!c.at || !PokeByte(c.at, c.value, &old))
        {
            Check(false, "could prepare a changed-program check for the body temperature");
            continue;
        }
        ResolveSenseApi();
        const bool onlyThat = !g_sense.temperature && g_sense.weather && g_sense.daytime && g_sense.battle && g_sense.region && g_sense.story;
        const bool silent = !temptest::AnyWord() && !TriggerAvailable(TrigTemperature);
        PokeByte(c.at, old, &dummy);
        Check(onlyThat && silent, (std::string(c.what) + " loses the body temperature only (not offered, no such start); the rest keeps working").c_str());
    }
    ResolveSenseApi();
    Check(g_sense.temperature && g_sense.tempRoot == a.tempRoot, "with the program restored, the body temperature's route is found again");
}

static void RunTempChecks()
{
    using namespace autotest;
    using namespace temptest;
    Log("self-test part 3y: body temperature - the reader, against stand-ins laid out as the game's code reads them");
    const bool ready = g_sense.temperature && g_sense.vtStatusPart && g_sense.tempBlockOff && g_sense.tempStateList && g_sense.tempNamesList && g_bridgeDir[0];
    Check(ready, "the body temperature's route is pinned down in the real program file");
    if (!ready) return;
    mock::Build();
    mocktemp::Build();
    mockline::Reset();
    Load(Conv("idle_t", "controlled", "\"trigger\":{\"kind\":\"manual\"}"));

    // ---- the game's tables
    mocktemp::rootGlobal = 0;                                 // the game has not made its tables yet
    Situation s = Read();
    Check(!s.hasTemp && s.inWorld && g_sense.tempTables == 0 && !AnyWord(),
          "while the game's tables cannot be read the temperature is not known and the web tool is not offered it; they are looked at again");
    mocktemp::rootGlobal = (uint64_t)mocktemp::root;          // the global pointing straight at the data root (one step short,
    g_tempCheckAt = 0;                                        // as plugin 0.7.4 read it): no tables there
    s = Read();
    Check(!s.hasTemp && g_sense.tempTables == 0, "the data root is two steps from the global (global -> data object -> root), not one");
    mocktemp::rootGlobal = (uint64_t)mocktemp::dataObj;
    g_tempCheckAt = 0;
    s = Read();
    bool numbers = true;
    for (int k = 0; k < kTempStageCount; ++k) numbers = numbers && g_sense.tempNumber[k] == mocktemp::Num(kTempStages[k].game);
    Check(g_sense.tempTables == 1 && numbers && g_sense.tempNumber[2] == 5 && AllWords(),
          "once they can be read: the Temperature status is key 1000014, and each stage's number is its place in the game's name table, looked up by name "
          "(Cold is 5 here); the web tool is offered when:temperatureIs, when:temperatureIsNot, trigger:temperature_change");
    Check(s.hasTemp && s.tempStage == 2, "the steered character's stage is read: its entry for status 1000014 holds Cold's number, so it is cold");

    // ---- one character's stage list
    mocktemp::Entries(0, {{1000015, 1}});
    const Situation other = Read();
    mocktemp::Entries(0, {});
    const Situation empty = Read();
    Check(other.hasTemp && other.tempStage == kTempNormal && empty.hasTemp && empty.tempStage == kTempNormal,
          "no entry for Temperature (only another status) or an empty list: normal, as in the game");
    mocktemp::Stage(0, "FreezePhase1");
    const int freezing = Read().tempStage;
    mocktemp::Stage(0, "Burn");
    const int burning = Read().tempStage;
    Check(freezing == 1 && burning == 6, "FreezePhase1 is freezing, Burn is on fire");
    mocktemp::Stage(0, "Cold");
    mocktemp::Count(0, 16);
    const Situation sixteen = Read();
    mocktemp::Count(0, 17);
    const Situation many = Read();
    mocktemp::Stage(0, "Cold");
    *(uint64_t*)(mocktemp::block[0] + g_sense.tempStateList) = 0;
    const Situation noList = Read();
    Check(sixteen.hasTemp && !many.hasTemp && !noList.hasTemp, "16 entries are believed; a count of 17 (a corrupt list) or a list that cannot be read: not known right now");
    mocktemp::Entries(0, {{layout::kStatusTemperature, mocktemp::Num("Melt")}});
    const Situation melt = Read();
    mocktemp::Stage(0, "Cold");
    mock::status[1][0] = g.vtAiComp;
    const Situation otherClass = Read();
    mock::status[1][0] = g_sense.vtStatusPart;
    *(uint64_t*)mocktemp::block[0] = 0;
    const Situation noBack = Read();
    *(uint64_t*)mocktemp::block[0] = (uint64_t)mock::status[1];
    mock::worldSlot = 0;
    const Situation away = Read();
    mock::worldSlot = (uint64_t)mock::world;
    Check(!melt.hasTemp && !otherClass.hasTemp && !noBack.hasTemp && !away.hasTemp && Read().hasTemp,
          "not known either: a number that is none of the seven stages, a status part of another class, an elemental block that does not point back at it, "
          "not in the world; and known again once it can be read");

    // ---- the names by text, not by number
    mocktemp::Names({"Spark", "none", "COLD", "hot", "Freeze", "FREEZEPHASE1", "burnphase1", "Burn"});
    mocktemp::Recheck();
    mocktemp::Stage(0, "Freeze");
    s = Read();
    Check(g_sense.tempTables == 1 && g_sense.tempNumber[0] == 4 && g_sense.tempNumber[3] == 1 && s.hasTemp && s.tempStage == 0,
          "with the names in another order and another case (as another game version may have them) each stage is still found by its name, "
          "and read with its new number: frozen solid");

    // ---- tables that do not check out: outside the world they are looked at again, in the world the answer is final
    auto fails = [&](std::initializer_list<const char*> names, uint32_t key, const char* part, std::string* row) {
        mocktemp::Names(names);
        mock::SetInfoKey<uint32_t>(&mocktemp::infoIndex[0][0], mocktemp::infoRec[2], 2, key);
        mocktemp::Recheck();
        mock::worldSlot = 0;
        Read();
        const bool again = g_sense.tempTables == 0;
        mock::worldSlot = (uint64_t)mock::world;
        g_tempCheckAt = 0;
        const Situation o = Read();
        {
            Guard lk(g_lock);
            g_now = o;
        }
        if (row) *row = NowValue("Body temperature");
        const bool settledNo = g_sense.tempTables == -1 && strstr(g_sense.tempWhy, part) != nullptr;
        return again && settledNo && o.inWorld && !o.hasTemp && !AnyWord() && !TriggerAvailable(TrigTemperature);
    };
    std::string row;
    Check(fails({"Freeze", "Cold", "None", "Hot", "BurnPhase1", "Burn"}, layout::kStatusTemperature, "has no 'FreezePhase1'", &row) &&
              row == "cannot be read in this game version",
          "a name table without one of the seven stages: the temperature cannot be read (reason in the log), it is not offered, no such start; "
          "the Now list says 'cannot be read in this game version'");
    Check(fails({"Freeze", "FreezePhase1", "Cold", "None", "Hot", "BurnPhase1", "Burn", "cold"}, layout::kStatusTemperature, "'Cold' more than once", nullptr),
          "a name table holding a stage twice: the same");
    Check(fails({"Freeze", "FreezePhase1", "Cold", "None", "Hot", "BurnPhase1", "Burn"}, 1000015, "leads to status 1000015", nullptr),
          "the game's own index for Temperature leading to another status: the same");
    mock::SetInfoKey<uint32_t>(&mocktemp::infoIndex[0][0], mocktemp::infoRec[2], 2, layout::kStatusTemperature);
    mocktemp::StandardNames();
    mocktemp::Recheck();
    mocktemp::Stage(0, "Cold");
    Check(Read().hasTemp && g_sense.tempTables == 1, "with good tables it is read again");

    {
        // ---- what reading costs: four checked reads and one small block, as the weather
        const Situation base = Read();
        LARGE_INTEGER f, t0, t1;
        QueryPerformanceFrequency(&f);
        const LONG q0 = rsnap::queries;
        const int n = 20000;
        bool all = true;
        QueryPerformanceCounter(&t0);
        for (int i = 0; i < n; ++i)
        {
            if (i % 4 == 0) ForgetRegions();                  // as in the game: a new pass four times a second
            Situation x;
            x.steered = base.steered;
            ReadTemperature(x);
            all = all && x.hasTemp;
        }
        QueryPerformanceCounter(&t1);
        const double us = (t1.QuadPart - t0.QuadPart) * 1.0e6 / f.QuadPart / n;
        Log("  reading the body temperature: %.2f microseconds per reading (%d readings, a new pass every 4; %ld questions to Windows)", us, n, rsnap::queries - q0);
        Check(all && us < 25.0, "reading the body temperature costs a few microseconds per reading (measured, see the line above)");
    }

    Log("self-test part 3z: body temperature in rules and in the automatic player");
    {
        std::vector<Conversation> list;
        char why[200];
        const bool ok = ParseConversations(
            "{\"contract\":2,\"conversations\":["
            "{\"id\":\"a\",\"name\":\"A\",\"steps\":[],\"trigger\":{\"kind\":\"temperature_change\",\"temperature\":[\"freezing\",\"Frozen\"]},"
            "\"when\":{\"temperatureIs\":[\"cold\",\"normal\"],\"temperatureIsNot\":[\"burning\"]}},"
            "{\"id\":\"b\",\"name\":\"B\",\"steps\":[],\"trigger\":{\"kind\":\"temperature_change\",\"temperature\":[]},"
            "\"when\":{\"temperatureIs\":[\"chilly\"],\"temperatureIsNot\":[\"chilly\",\"hot\"]}},"
            "{\"id\":\"c\",\"name\":\"C\",\"steps\":[],\"trigger\":{\"kind\":\"temperature_change\"}}]}",
            list, why, sizeof(why));
        Check(ok && list.size() == 3, "reads rules with the body temperature");
        if (ok && list.size() == 3)
        {
            const Rule& a = list[0].rule;
            const Rule& b = list[1].rule;
            const Rule& c = list[2].rule;
            Check(a.trig == TrigTemperature && a.trigTemps == 0x03 && a.tempIs == 0x0C && a.tempIsNot == 0x40,
                  "every part arrives: start on freezing or frozen (any case); temperature cold or normal; not burning");
            Check(b.trig == TrigTemperature && b.trigTemps == 0 && b.tempIs == kUnknownTemp && b.tempIsNot == (kUnknownTemp | 0x10) && c.trigTemps == 0,
                  "an empty list or none = any change; a stage name the plugin does not know is kept as one that never matches");
        }
    }

    // ---- the 5-second hold, starts with a list and with an empty list
    mock::Build();
    mocktemp::Build();
    mockline::Reset();
    Load(Conv("t_freeze", "controlled", "\"trigger\":{\"kind\":\"temperature_change\",\"temperature\":[\"freezing\",\"frozen\"]}") + "," +
         Conv("t_any", "controlled", "\"trigger\":{\"kind\":\"temperature_change\",\"temperature\":[]},\"priority\":-1") + "," +
         Conv("t_hot", "controlled", "\"trigger\":{\"kind\":\"temperature_change\",\"temperature\":[\"hot\"]}"));
    Arrive();
    Check(g_dir.tempKnown && g_dir.temp == 2 && g_dir.tempWho == 101 && g_dir.recent.empty() && mockline::shown.empty(),
          "on arrival the body temperature (cold) is taken stock of; what is so already starts nothing");
    mocktemp::Stage(0, "FreezePhase1");
    Steps(3, 1000);
    const bool notYet = !Decided("t_freeze", "its moment came") && !Decided("t_any", "its moment came") && g_dir.temp == 2;
    bool changing;
    {
        Guard lk(g_lock);
        changing = g_dirView.tempKnown && g_dirView.tempChanging && g_dirView.temp == 2 && g_dirView.tempRaw == 1;
    }
    const std::string rowChanging = NowValue("Body temperature");
    const std::string stateChanging = State();
    Check(notYet && changing && rowChanging.find("cold, for 0:") == 0 && rowChanging.find(" (changing to freezing)") != std::string::npos &&
              stateChanging.find("\"temperature\":{\"stage\":\"cold\",\"changing\":true,\"forSeconds\":") != std::string::npos,
          ("a new stage (freezing) does not count before it has held 5 seconds; meanwhile it counts as cold and 'changing' (Now: '" + rowChanging +
           "'; state.json \"changing\": true)").c_str());
    Steps(3, 1000);
    bool settledNow;
    {
        Guard lk(g_lock);
        settledNow = !g_dirView.tempChanging && g_dirView.temp == 1;
    }
    Check(Decided("t_freeze", "its moment came") && Decided("t_any", "its moment came") && !Decided("t_hot", "its moment came") && g_dir.temp == 1 && settledNow,
          "once freezing has held for 5 seconds it counts: 'reaches freezing or frozen solid' and 'when the body temperature changes' (empty list) start; "
          "'reaches hot' does not");
    Steps(2, 300);
    Finish();
    Steps(3, 1000);
    Finish();
    Check(Said("t_freeze") == 1 && Said("t_any") == 1, "both play, one after the other");
    // a stage that flickers at its limit starts nothing new
    mocktemp::Stage(0, "Cold");
    Steps(2, 1000);
    mocktemp::Stage(0, "FreezePhase1");
    Steps(8, 1000);
    Check(Said("t_any") == 1 && Said("t_freeze") == 1 && g_dir.temp == 1 && g_dir.waiting.empty(),
          "a stage that drops back for 2 seconds and returns is the same stage: nothing starts again");
    // not known for a while, then a new stage: taken stock of, not news
    mocktemp::Count(0, 17);
    Steps(3, 1000);
    const bool unknown = !g_dir.tempKnown;
    const std::string rowUnknown = NowValue("Body temperature");
    const bool stateNull = State().find("\"temperature\":null") != std::string::npos;
    g_dir.recent.clear();
    mocktemp::Stage(0, "Freeze");
    Steps(8, 1000);
    Check(unknown && rowUnknown == "not known right now" && stateNull && g_dir.tempKnown && g_dir.temp == 0 && !Decided("t_freeze", "moment") && !Decided("t_any", "moment"),
          "after a spell of 'not known' (Now: 'not known right now', state.json null) the temperature is taken stock of again (frozen solid): not a change");
    // switching to another character takes stock of that one's temperature
    mocktemp::Stage(1, "Hot");
    mock::actor[0][0xD8 / 8] = (uint64_t)mock::actor[2];     // the player now steers Kliff
    Steps(8, 1000);
    Check(g_dir.tempWho == 102 && g_dir.temp == 4 && !Decided("t_hot", "moment") && !Decided("t_any", "moment"),
          "switching to another character (Kliff, hot) takes stock of that character's temperature: 'reaches hot' does not start");
    mocktemp::Stage(1, "Cold");
    Steps(6, 1000);
    Check(g_dir.temp == 2 && Decided("t_any", "its moment came"), "and from then on it follows Kliff: Kliff getting cold is a change");
    Steps(2, 300);
    Finish();
    g_dir.recent.clear();
    mock::actor[0][0xD8 / 8] = (uint64_t)mock::actor[1];     // back to Oongka, frozen solid
    Steps(8, 1000);
    Check(g_dir.tempWho == 101 && g_dir.temp == 0 && !Decided("t_freeze", "moment") && !Decided("t_any", "moment"), "switching back to Oongka (frozen solid): taken stock of again");
    Finish();

    // ---- conditions: temperatureIs, temperatureIsNot; not known; names the plugin does not know
    mock::Build();
    mocktemp::Build();
    mockline::Reset();
    Load(Conv("c_cold", "controlled", "\"trigger\":{\"kind\":\"manual\"},\"when\":{\"temperatureIs\":[\"frozen\",\"freezing\"],\"temperatureIsNot\":[\"cold\"]}") + "," +
         Conv("c_unk", "controlled", "\"trigger\":{\"kind\":\"manual\"},\"when\":{\"temperatureIs\":[\"chilly\"]}") + "," +
         Conv("c_unkn", "controlled", "\"trigger\":{\"kind\":\"manual\"},\"when\":{\"temperatureIsNot\":[\"chilly\"]}"));
    mocktemp::Stage(0, "Freeze");
    Arrive();
    {
        std::vector<Speaker> sp;
        {
            Guard lk(g_lock);
            sp = g_speakers;
        }
        auto eval = [&](const char* id, const char** why, std::vector<CondItem>* items) {
            const Conversation* c = FindConv(g_dir, id);
            const Situation x = Read();
            return c && EvalWhen(g_dir, c->rule, x, why, items, &sp);
        };
        const char* w1 = "";
        const char* w2 = "";
        const char* w3 = "";
        std::vector<CondItem> items, unkItems;
        const bool cold = eval("c_cold", &w1, &items);
        const bool unk = eval("c_unk", &w2, &unkItems);
        const bool unkn = eval("c_unkn", &w3, nullptr);
        const CondItem* is = ItemNamed(items, "Body temperature is freezing or frozen solid");
        const CondItem* isNot = ItemNamed(items, "Body temperature is not cold");
        const CondItem* unkIs = ItemNamed(unkItems, "Body temperature is a stage Crimson Dialogue does not know");
        Check(cold && is && is->mark == 1 && is->value == "yes - frozen solid" && isNot && isNot->mark == 1 && isNot->value == "yes - frozen solid",
              "each condition is said in plain words with the stage now: 'Body temperature is freezing or frozen solid - yes, frozen solid', "
              "'Body temperature is not cold - yes, frozen solid'");
        Check(!unk && !strcmp(w2, "the body temperature is different") && unkIs && unkIs->value == "no - frozen solid" && unkn,
              "a stage name the plugin does not know never matches: temperatureIs with only such names never holds, temperatureIsNot with only such names "
              "always holds (while the temperature is known)");
        mocktemp::Stage(0, "Cold");
        Steps(6, 1000);
        items.clear();
        const bool cold2 = eval("c_cold", &w1, &items);
        is = ItemNamed(items, "Body temperature is freezing or frozen solid");
        isNot = ItemNamed(items, "Body temperature is not cold");
        Check(!cold2 && !strcmp(w1, "the body temperature is different") && is && is->mark == 2 && is->value == "no - cold" && isNot && isNot->mark == 2 &&
                  isNot->value == "no - cold",
              "and with a cross when they do not hold: 'no - cold'");
        mocktemp::Count(0, 17);
        Steps(2, 300);
        items.clear();
        const bool cold3 = eval("c_cold", &w1, &items);
        const bool unkn3 = eval("c_unkn", &w3, nullptr);
        is = ItemNamed(items, "Body temperature is freezing or frozen solid");
        isNot = ItemNamed(items, "Body temperature is not cold");
        Check(!cold3 && !unkn3 && !strcmp(w1, "the body temperature is not known right now") && !strcmp(w3, "the body temperature is not known right now") && is &&
                  is->mark == 3 && is->value == "not known right now" && isNot && isNot->mark == 3,
              "while the temperature is not known right now neither temperatureIs nor temperatureIsNot is met (even with only unknown names), "
              "and the menu says 'not known right now'");
        mocktemp::Stage(0, "Cold");
        mock::worldSlot = 0;
        Steps(2, 300);
        const bool unkn4 = eval("c_unkn", &w3, nullptr);
        mock::worldSlot = (uint64_t)mock::world;
        Check(!unkn4 && !strcmp(w3, "the body temperature is not known right now"), "out of the world (title screen, loading) the same");
    }

    // ---- a rotation that starts on the body temperature; its members take turns by their own temperature conditions
    mock::Build();
    mocktemp::Build();
    mockline::Reset();
    {
        const std::string rot = ",\"rotations\":[{\"id\":\"r_cold\",\"name\":\"Cold talk\",\"enabled\":true,\"trigger\":{\"kind\":\"temperature_change\","
                                "\"temperature\":[\"cold\",\"freezing\"]},\"chancePercent\":100,\"order\":\"in_order\"}]";
        Load(Conv("m_freezing", "controlled", "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_cold\",\"when\":{\"temperatureIs\":[\"freezing\"]}") + "," +
                 Conv("m_cold", "controlled", "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_cold\",\"when\":{\"temperatureIs\":[\"cold\"]}"),
             0, rot);
        mocktemp::Stage(0, "None");
        Arrive();
        mocktemp::Stage(0, "Cold");
        Steps(14, 1000);
        Finish();
        Check(Said("m_cold") == 1 && Said("m_freezing") == 0,
              "a rotation can start when the body temperature changes too: when cold counts it starts, and picks the member whose temperature condition holds");
    }

    // ---- the switch in Settings
    mock::Build();
    mocktemp::Build();
    mockline::Reset();
    Load(Conv("t_any", "controlled", "\"trigger\":{\"kind\":\"temperature_change\"}"));
    {
        Guard lk(g_lock);
        g_player.disabledTrig = 1u << TrigTemperature;
    }
    Arrive();
    mocktemp::Stage(0, "Hot");
    Steps(7, 1000);
    Check(!Decided("t_any", "moment") && Said("t_any") == 0 && g_dir.temp == 4, "with 'Start when the body temperature changes' off in Settings a change starts nothing");
    {
        Guard lk(g_lock);
        const int r = PageRowOf(TabSettings, "Start when the body temperature changes");
        std::vector<PageRow> rows;
        PageRows(TabSettings, rows);
        const bool off = r >= 0 && rows[r].value == "off";
        PageActivate(TabSettings, r, +1);
        PageRows(TabSettings, rows);
        Check(off && !(g_player.disabledTrig & (1u << TrigTemperature)) && rows[r].value == "on" &&
                  SelectedRowHelp(TabSettings, r) == "Off: this kind of start is off for every dialogue and rotation; each one's own switch (Delete) must be on too.",
              "the Settings list has the switch 'Start when the body temperature changes' (off, Enter: on), with its sentence at the bottom");
        g_player.disabledTrig = 1u << TrigTemperature;
    }
    SaveSettings();
    {
        std::string text;
        ReadFileAll(BridgePath(L"settings.json"), text);
        {
            Guard lk(g_lock);
            g_player = PlayerSettings();
        }
        LoadSettings();
        Guard lk(g_lock);
        Check(text.find("\"disabledTriggers\": [\"temperature_change\"]") != std::string::npos && (g_player.disabledTrig & (1u << TrigTemperature)),
              "the switch is kept in settings.json as 'temperature_change' in disabledTriggers, and read back");
        g_player = PlayerSettings();
    }
    mocktemp::Stage(0, "Cold");
    Steps(7, 1000);
    Check(Decided("t_any", "its moment came"), "switched on again, a change starts it");
    Steps(2, 300);
    Finish();

    Log("self-test part 3z2: body temperature in the menu, the Now list, the web tool's files");
    mock::Build();
    mocktemp::Build();
    mockline::Reset();
    Load(Conv("menu_t", "controlled",
              "\"trigger\":{\"kind\":\"temperature_change\",\"temperature\":[\"frozen\",\"freezing\"]},\"when\":{\"temperatureIs\":[\"freezing\",\"frozen\"],"
              "\"temperatureIsNot\":[\"burning\"]}") + "," +
         Conv("menu_any", "controlled", "\"trigger\":{\"kind\":\"temperature_change\"}"));
    mocktemp::Stage(0, "FreezePhase1");
    Arrive();
    std::vector<Speaker> sp;
    {
        Guard lk(g_lock);
        sp = g_speakers;
        g_tab = TabConvs;
        g_cf = ConvFilter();
        g_openIds = {"menu_t"};
        g_selId = "menu_t";
        g_selSub = -1;
        g_anchorSet = true;
    }
    Step(300);
    BuildLive(g_dir, g_now, ConvNow(), sp);
    {
        Guard lk(g_lock);
        BuildComing(g_dir, ConvNow());
        RebuildConvLines();
        bool start = false;
        for (const ConvLine& l : g_lines) start = start || (l.kind == LText && l.a == "When the body temperature reaches freezing or frozen solid (once it has held for 5 seconds)");
        Check(start, "how it starts, in plain words: 'When the body temperature reaches freezing or frozen solid (once it has held for 5 seconds)'");
        Check(HasLine("Body temperature is freezing or frozen solid", LCond, "yes - freezing", 1) && HasLine("Body temperature is not on fire", LCond, "yes - freezing", 1),
              "the details list each temperature condition with its tick and the stage now");
        const ComingRow* t = Coming("menu_t");
        const ComingRow* any = Coming("menu_any");
        Check(t && t->text == "when the body temperature reaches freezing or frozen solid (once it has held for 5 seconds)" && t->inSec < 0 && any &&
                  any->text == "when the body temperature changes (once the change has held for 5 seconds)",
              "Coming up says when they start: 'when the body temperature reaches freezing or frozen solid (once it has held for 5 seconds)', "
              "'when the body temperature changes (once the change has held for 5 seconds)'");
        std::vector<int> kinds;
        TriggerKindsInUse(kinds);
        g_cf.trig = TrigTemperature;
        g_openIds.clear();
        RebuildConvLines();
        int entries = 0;
        for (const ConvLine& l : g_lines) entries += l.kind == LEntry;
        Check(std::find(kinds.begin(), kinds.end(), (int)TrigTemperature) != kinds.end() && entries == 2 && StartChipText() == "Start: when the body temperature changes",
              "the 'Start:' filter offers 'when the body temperature changes' and shows only those dialogues");
        g_cf = ConvFilter();
    }
    const std::string nowRow = NowValue("Body temperature");
    Check(nowRow.find("freezing, for 0:") == 0 && nowRow.find("changing") == std::string::npos, ("the Now list shows the body temperature: '" + nowRow + "'").c_str());
    {
        const std::string text = State();
        Check(text.find("\"temperature\":{\"stage\":\"freezing\",\"changing\":false,\"forSeconds\":") != std::string::npos &&
                  text.find("\"when:temperatureIs\"") != std::string::npos && text.find("\"when:temperatureIsNot\"") != std::string::npos &&
                  text.find("\"trigger:temperature_change\"") != std::string::npos,
              "state.json's 'now' has the temperature ({\"stage\": \"freezing\", \"changing\": false, \"forSeconds\": ...}) and 'supports' the three words");
        DeleteFileW(BridgePath(L"state.json").c_str());
    }
    // pictures: the Now list with the body temperature, and Settings with its switch
    {
        Guard lk(g_lock);
        g_tab = TabNow;
        g_sel = std::max(0, PageRowOf(TabNow, "Body temperature"));
        g_top = std::max(0, g_sel - 6);
        g_status[0] = 0;
        g_ptr = POINT{40 + 600, 40 + 120};
    }
    ShotNow(18, Px(kDefaultW), Px(kDefaultH));
    {
        Guard lk(g_lock);
        g_tab = TabSettings;
        g_sel = std::max(0, PageRowOf(TabSettings, "Start when the body temperature changes"));
        g_top = std::max(0, g_sel - 10);
        g_ptr = POINT{40 + 600, 40 + 120};
    }
    ShotNow(19, Px(kDefaultW), Px(kDefaultH));
    {
        Guard lk(g_lock);
        g_tab = TabKinds;
        g_sel = g_top = 0;
        g_openIds.clear();
        g_selId.clear();
        g_player = PlayerSettings();
    }
    Finish();
    mockline::Reset();
    g_tempCheckAt = 0;
}

// For the link test (re\selftest.py): what the plugin tells the web tool about the body temperature, with the route found in
// the real program file and the game's tables taken as checked. `stage` is a key ("cold"); "" = back to not checked, not known.
extern "C" __declspec(dllexport) int CDBanter_TempTestView(const char* stage, int changing, int forSeconds)
{
    Guard lk(g_lock);
    int k = -1;
    for (int i = 0; i < kTempStageCount; ++i)
        if (stage && !strcmp(stage, kTempStages[i].key)) k = i;
    if (k < 0)
    {
        g_sense.tempTables = 0;
        g_dirView.tempKnown = g_dirView.tempChanging = false;
        g_dirView.temp = g_dirView.tempRaw = -1;
        g_dirView.tempForSec = 0;
    }
    else
    {
        g_sense.tempTables = 1;
        g_dirView.tempKnown = true;
        g_dirView.temp = k;
        g_dirView.tempRaw = changing ? (k == kTempNormal ? kTempNormal - 1 : kTempNormal) : k;
        g_dirView.tempChanging = changing != 0;
        g_dirView.tempForSec = forSeconds;
    }
    InterlockedExchange(&g_stateDirty, 1);
    return g_sense.temperature ? 1 : 0;
}
