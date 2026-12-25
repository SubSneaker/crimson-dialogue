// Offline checks of playing a cutscene to try it out (0.6.0, CONTRACT.md 6za; play.inc). Included by selftest.inc.
// RunPlayLookupChecks works on the real program file; RunPlayChecks runs in the stand-in world from RunAutoChecks, right after the lines
// said in a cutscene, whose stand-ins it uses. That the real game plays the scene, and refuses to save as its code says, only the
// game can show.

static void RunPlayLookupChecks()
{
    Log("self-test part 1n: what playing a cutscene as a test needs, in the real game program file");
    LARGE_INTEGER t0, t1, f;
    QueryPerformanceFrequency(&f);
    QueryPerformanceCounter(&t0);
    const bool ok = ResolvePlayApi();
    QueryPerformanceCounter(&t1);
    const PlayApi a = g_playApi;
    Log("  looked up in %.0f ms", (t1.QuadPart - t0.QuadPart) * 1000.0 / f.QuadPart);
    Check(ok && a.entries.size() == 6, ("every routine and table entry is found: " + std::string(ok ? "6 entries" : a.problem)).c_str());
    if (!ok) return;
    if (g_timestamp == layout::kBuild27471360)
        Check(a.fnUse == g_base + 0xD8FEB0 && a.itemTable == g_base + 0x70AB170 && a.useTable == g_base + 0x70B12D8 && a.noRecord == g_base + 0x7038EC8 &&
                  a.saveMgr == g_base + 0x70AAAD0 && a.fnSave == g_base + 0x30AB950 && a.fnLoad[0] == g_base + 0x2DC8970 && a.fnLoad[1] == g_base + 0x2E75000 &&
                  a.fnStage == g_base + 0x2362ED0 && a.entries[0].at == g_base + 0x60EDC48 && a.entries[1].at == g_base + 0x60E2070 && a.entries[2].at == g_base + 0x60E00D8,
              "and they are the ones read by hand for this build (re\\inv\\playscene\\FINDINGS.md)");
    // the entries can be changed and put back (in this copy of the program, not in the game)
    bool ours = PlayEntries(true), back;
    for (const TableEntry& e : a.entries) ours = ours && RdPtr(e.at) == e.ours;
    MEMORY_BASIC_INFORMATION mbi{};
    VirtualQuery((LPCVOID)a.entries[0].at, &mbi, sizeof(mbi));
    const bool again = PlayEntries(true);
    back = PlayEntries(false);
    for (const TableEntry& e : a.entries) back = back && RdPtr(e.at) == e.was;
    Check(ours && again && back && !(mbi.Protect & (PAGE_READWRITE | PAGE_EXECUTE_READWRITE)), "the entries take our routines and give them back; the page is read-only again right after");
    // another mod's routine in one of them: nothing is started
    const TableEntry& e = a.entries[3];
    SwapPointer(e.at, e.was, g_base + 0x1000);
    const bool refused = !PlayEntries(true) && RdPtr(e.at) == g_base + 0x1000;
    SwapPointer(e.at, g_base + 0x1000, e.was);
    Check(refused && PlayEntries(false), "a place another mod changed is left alone, and that is noticed");
    g_playApi = PlayApi{};      // (found in the program file only: what runs after this has no game, and must not offer it)
}

namespace playtest
{
    using namespace cutlinetest;
    // the game's tables: items, item uses; a use's record, data, description and texts
    struct Table { alignas(16) uint8_t head[0x40], owner[0x40], slots[3][0x30]; };
    static Table uses, items;
    alignas(16) static uint8_t useRec[0x20], useData[0x50], useScene[0x40], itemRec[0x40], none[0x40], manager[0x100];
    static GameText sceneText, chartText;
    static uintptr_t atUses, atItems, atNone, atHolder, holder[4], itemPart[4];
    static uintptr_t table[6];                               // the entries of the game's tables
    // what the stand-ins of the game's routines were given and did
    static struct { int uses, saved, refused, loads; uintptr_t owner, item, none; uint32_t who; uint8_t kind; char markInside; std::string scene; uint8_t place; int frame; uint32_t answer; } did;

    static void __fastcall Use(void* owner, uint32_t, const uint32_t* who, const void* item, const uint8_t* kind, const void* no)
    {
        ++did.uses;
        did.owner = (uintptr_t)owner;
        did.item = (uintptr_t)item;
        did.none = (uintptr_t)no;
        did.who = *who;
        did.kind = *kind;
        // what the server would find: the use's record now
        const uint8_t* rec = *(const uint8_t**)(uses.slots[1] + 0x20);
        const uint8_t* data = *(const uint8_t**)(rec + 0x10);
        did.scene = **(const char***)*(const uint8_t**)(data + 0x30);
        did.place = data[0x48];
    }
    static uint32_t* __fastcall Save(void*, uint32_t* result, void*, void*)
    {
        did.markInside = (char)manager[0x60];
        ++(manager[0x60] ? did.refused : did.saved);         // as the game's: busy = refused
        *result = 0;
        return result;
    }
    static uint32_t* __fastcall LoadGame(void*, uint32_t* result, void*, void*)
    {
        ++did.loads;
        *result = did.answer;
        return result;
    }
    static uintptr_t __fastcall SetsUp(void*, void*, uint8_t* request, uintptr_t*, const uint8_t*)
    {
        did.frame = *(int*)(request + 0x4C);
        return 7;
    }

    static void MakeTable(Table& t, uint32_t key, void* record, uintptr_t* at)
    {
        memset(&t, 0, sizeof(t));
        *(uintptr_t*)(t.head + 8) = (uintptr_t)t.owner;
        *(uintptr_t*)(t.head + 0x18) = (uintptr_t)t.slots;
        *(uint32_t*)(t.head + 0x20) = 3;
        t.owner[0x18] = t.owner[0x20] = 1;                   // all records stay
        *(uint32_t*)t.slots[1] = key;
        *(uintptr_t*)(t.slots[1] + 0x20) = (uintptr_t)record;
        *at = (uintptr_t)t.head;
    }

    static void Install()
    {
        did = {};
        memset(manager, 0, sizeof(manager));
        memset(useScene, 0, sizeof(useScene));
        memset(useData, 0, sizeof(useData));
        sceneText = GameText{"cd_seq_memory_sinkhole_0001", 27, 1, 1, 0};
        chartText = GameText{"quest/stagechart_common2", 24, 1, 1, 0};
        *(GameText**)useScene = &sceneText;
        *(GameText**)(useScene + 0x10) = &chartText;
        *(uintptr_t*)useData = g_base + 0x1000;
        useData[0x18] = layout::kUseIsScene;
        useData[0x19] = 7;
        useData[0x48] = layout::kPlaceHere;
        *(uintptr_t*)(useData + 0x30) = (uintptr_t)useScene;
        *(uintptr_t*)(useRec + 0x10) = (uintptr_t)useData;
        *(uint32_t*)itemRec = layout::kTestItem;
        MakeTable(uses, layout::kTestUse, useRec, &atUses);
        MakeTable(items, layout::kTestItem, itemRec, &atItems);
        atNone = (uintptr_t)none;
        holder[2] = (uintptr_t)manager;
        atHolder = (uintptr_t)holder;
        itemPart[1] = (uintptr_t)mock::actor[2];
        mock::comps[2][0xB8 / 8] = (uint64_t)itemPart;
        PlayApi a;
        a.ready = true;
        a.problem[0] = 0;
        a.fnUse = (uintptr_t)&Use;
        a.itemTable = (uintptr_t)&atItems;
        a.useTable = (uintptr_t)&atUses;
        a.noRecord = (uintptr_t)&atNone;
        a.saveMgr = (uintptr_t)&atHolder;
        a.fnSave = (uintptr_t)&Save;
        a.fnLoad[0] = a.fnLoad[1] = (uintptr_t)&LoadGame;
        a.fnStage = (uintptr_t)&SetsUp;
        const uintptr_t was[6] = {a.fnSave, a.fnLoad[0], a.fnLoad[1], a.fnStage, a.fnStage, a.fnStage};
        const uintptr_t our[6] = {(uintptr_t)&SaveAsked, (uintptr_t)&LoadAsked, (uintptr_t)&LoadAsked2, (uintptr_t)&StageSetUp, (uintptr_t)&StageSetUp, (uintptr_t)&StageSetUp};
        for (int i = 0; i < 6; ++i)
        {
            table[i] = was[i];
            TableEntry e;
            e.at = (uintptr_t)&table[i];
            e.was = was[i];
            e.ours = our[i];
            a.entries.push_back(e);
        }
        g_playApi = a;
        g_test = SceneTest();
    }
    // the game asks, through its table
    static bool GameSaves()
    {
        const int before = did.saved;
        uint32_t result = 99;
        ((MessageFn)table[0])(nullptr, &result, nullptr, nullptr);
        return did.saved > before;
    }
    static void GameLoads(int way = 1)
    {
        uint32_t result = 99;
        ((MessageFn)table[way])(nullptr, &result, nullptr, nullptr);
    }
    static void World(bool there)
    {
        mock::worldSlot = there ? (uint64_t)mock::world : 0;
        if (there) refreshSpeakers = true;
    }
    static bool Lending() { return *(uintptr_t*)(uses.slots[1] + 0x20) != (uintptr_t)useRec; }
    static const uint8_t* LentScene() { return *(const uint8_t**)(*(const uint8_t**)(*(const uint8_t**)(uses.slots[1] + 0x20) + 0x10) + 0x30); }
    static bool Notes(const char* words)
    {
        const bool ok = g_test.note.find(words) != std::string::npos;
        if (!ok) Log("self-test: the note is '%s'", g_test.note.c_str());
        return ok;
    }
    static std::string FileOf(uint64_t playthrough)
    {
        const std::string name = "memory\\" + MemoryFileName(playthrough);
        std::string text;
        ReadFileAll(BridgePath(std::wstring(name.begin(), name.end()).c_str()), text);
        return text.substr(0, text.find("\"plays\"")).substr(text.find("\"played\"") == std::string::npos ? 0 : text.find("\"played\""));
    }
    static std::string Told()
    {
        const std::string st = holdtest::State();
        const size_t at = st.find("\"cutsceneTest\":");
        return at == std::string::npos ? std::string("(missing)") : st.substr(at + 15, st.find('}', at) - at - 14);
    }
}

static void RunPlayChecks()
{
    using namespace playtest;
    Log("self-test part 3zm: a cutscene played as a test (0.6.0, CONTRACT.md 6za)");
    char msg[300] = "";
    const PlayApi realApi = g_playApi;
    const std::string second = std::string(kBea) + "#2";
    mock::Build();
    mock::SetRegions(1, {4});
    mock::SetPos(1, 100.0f, 20.0f, -50.0f);
    mock::SetQuest(layout::kFirstQuest, 5, 111111, 222222);
    mockline::Reset();
    mockline::InstallHold();
    if (!holdtest::InstallStage()) return;
    refreshSpeakers = true;
    Install();
    // Damiane's line of the 2nd cutscene is Kliff's here, once per playthrough, and was played long ago; another one belongs to nothing
    Enter(Conv("tried", "Kliff", (Second("1") + ",\"repeat\":{\"mode\":\"once\"}").c_str()) + "," + Conv("tried_not", "Kliff", "\"trigger\":{\"kind\":\"manual\"},\"repeat\":{\"mode\":\"once\"}"));
    Listed(0);                                               // the scene is nowhere yet
    Steps(2, 250);
    {
        Guard lk(g_lock);
        NotePlayed("tried");
        NotePlayed("tried_not");
        SetFlag("before", true);
    }
    Step(250);
    const uint64_t playthrough = g_mem.playthrough;
    const size_t plays = g_mem.plays.size();
    const std::string file = FileOf(playthrough);

    // ---- when it is not possible, nothing is touched
    g_playApi.ready = false;
    strcpy_s(g_playApi.problem, "some reason");
    const bool a1 = !TestBegin(second, "", false, msg, sizeof(msg)) && strstr(msg, "some reason") && Told().compare(0, 4, "null") == 0;
    g_playApi.ready = true;
    holdtest::Cutscene(0x77);
    Step(250);
    const bool a2 = !TestBegin(second, "", false, msg, sizeof(msg)) && strstr(msg, "plays right now");
    holdtest::Cutscene(0);
    Steps(4, 250);
    manager[0x60] = 1;
    const bool a3 = !TestBegin(second, "", false, msg, sizeof(msg)) && strstr(msg, "saving or loading");
    manager[0x60] = 0;
    useData[0x18] = 0x10;
    const bool a4 = !TestBegin(second, "", false, msg, sizeof(msg)) && strstr(msg, "reads differently");
    useData[0x18] = layout::kUseIsScene;
    uses.owner[0x20] = 0;                                    // records that come and go
    const bool a5 = !TestBegin(second, "", false, msg, sizeof(msg));
    uses.owner[0x20] = 1;
    table[0] = g_base + 0x1000;                              // another mod sits there
    const bool a6 = !TestBegin(second, "", false, msg, sizeof(msg)) && strstr(msg, "Another mod");
    table[0] = (uintptr_t)&Save;
    const bool a7 = !TestBegin("no scene", "", false, msg, sizeof(msg));
    Check(a1 && a2 && a3 && a4 && a5 && a6 && a7 && !did.uses && !Lending() && !g_testHold && !TestOn(),
          "refused with the reason, and nothing touched: not possible in this version, a cutscene playing, the game saving, a different layout, records that come and go, another mod's change, no such name");

    // ---- asked for
    const bool asked = TestBegin(second, "SCENE_5", false, msg, sizeof(msg));
    Check(asked && did.uses == 1 && did.scene == kBea && did.place == layout::kPlaceOwn && did.kind == 7 && did.owner == (uintptr_t)mock::actor[2] &&
              did.who == Rd32((uintptr_t)mock::actor[1] + 0x60) && did.item == (uintptr_t)itemRec && did.none == (uintptr_t)none,
          ("the memory's use is asked for as the game's menu does, with this scene in it, at the scene's own place: '" + std::string(msg) + "'").c_str());
    Check(!strcmp(sceneText.text, "cd_seq_memory_sinkhole_0001") && *(GameText**)useScene == &sceneText && useData[0x48] == layout::kPlaceHere && *(uintptr_t*)(useRec + 0x10) == (uintptr_t)useData,
          "the game's own record is not written to; only the pointer to it is exchanged");
    const bool saveHeld = !GameSaves() && did.refused == 1 && did.markInside == 1 && manager[0x60] == 0;
    manager[0x60] = 1;                                       // busy with something else in that moment
    const bool dropped = !GameSaves() && did.refused == 1 && manager[0x60] == 1;
    manager[0x60] = 0;
    Check(saveHeld && dropped, "a save is refused by the game itself, which finds itself busy for that one request; its mark is as before afterwards");
    Check(Told().find("{\"phase\":\"asked\",\"key\":\"" + second + "\",\"part\":\"SCENE_5\"") == 0 && Told().find("\"savesHeldBack\":2") != std::string::npos, ("the web tool is told: " + Told()).c_str());

    // ---- its stage is set up: at the part asked for
    static const char* names[3] = {"PLAY_0", "Scene_5", "SCENE_6"};
    static const char** nameObj[3] = {&names[0], &names[1], &names[2]};
    static uint8_t block[3][0x80], loaded[0x40];
    static uintptr_t blocks[3];
    for (int i = 0; i < 3; ++i)
    {
        *(const char***)(block[i] + 0x30) = nameObj[i];
        *(int*)(block[i] + 0x78) = i * 1000;
        blocks[i] = (uintptr_t)block[i];
    }
    *(uintptr_t*)(loaded + 0x20) = (uintptr_t)blocks;
    *(uint32_t*)(loaded + 0x28) = 3;
    uintptr_t scene = (uintptr_t)loaded;
    uint8_t request[0x80];
    auto setUp = [&](const uint8_t* wanted, uintptr_t* from) {
        *(uint32_t*)(request + 0x4C) = layout::kNoFrame;
        const uintptr_t r = ((StageFn)table[4])(nullptr, nullptr, request, from, wanted);
        return r == 7 ? did.frame : -99;
    };
    const uint8_t* const mine = LentScene();
    const int other = setUp(useScene, &scene), none0 = setUp(nullptr, &scene), at5 = setUp(mine, &scene);
    uintptr_t broken = 0x10;
    const int unreadable = setUp(mine, &broken);
    const LONG lost = g_lentFrame;
    setUp(mine, &scene);
    Check(other == (int)layout::kNoFrame && none0 == (int)layout::kNoFrame && at5 == 1000 && unreadable == (int)layout::kNoFrame && lost == -1,
          "our scene begins at the first frame of the part (its name in any case); other scenes, and one that cannot be read, are set up as the game asked");

    // ---- it plays: the lines you added are said, although they were played before
    Put(0, kScene, kBea, 110.0f, -55.0f, 260.0f);
    Listed(1);
    Begin();
    Step(250);
    const bool playing = g_test.phase == TestPlaying && NowCutscene().find("#2\",\"sure\":false") != std::string::npos;
    Check(playing, "it plays, and is taken for the cutscene that was asked for until something said in it tells");
    Check(!TestBegin(second, "", false, msg, sizeof(msg)) && did.uses == 1, "a second one is not started on top of it");
    const DWORD at = Hears(kCareful);
    const DWORD took = Until("tried", at);
    Steps(10, 250);
    Check(Near(took, 1000) && Ended("tried", PlayPlayed), "a dialogue with a moment in it is said, though it is 'once' and was played before");
    {
        Guard lk(g_lock);
        SetFlag("during", true);
        NotePlayed("tried_not");
    }
    Steps(4, 250);
    Check(FileOf(playthrough) == file && PlayedCount("tried_not") == 2 && FlagOn("during"), "what happens now counts for as long as the test lasts, and is not written down");
    End();
    Listed(0);
    Steps(20, 250);
    Check(g_test.phase == TestOver && !GameSaves() && Lending() && Notes("Load a save"), "the cutscene is over: the game still does not save, until a save is loaded");

    // ---- once more, without loading in between
    const bool more = TestBegin(kBea, "", true, msg, sizeof(msg));
    Check(more && did.uses == 2 && did.scene == kBea && did.place == layout::kPlaceHere && g_test.own == (uintptr_t)useRec && setUp(LentScene(), &scene) == (int)layout::kNoFrame &&
              !PlayedCount("tried") && PlayedCount("tried_not") == 1 && !FlagOn("during"),
          "played again right away, where you stand and from its beginning; what the last try counted is forgotten");

    // ---- a load that is refused, one that does not come, one that does
    did.answer = 5;
    GameLoads();
    Step(250);
    const bool stillAsked = g_test.phase == TestAsked && did.loads == 1;
    did.answer = 0;
    GameLoads();
    Step(250);
    const bool loading = g_test.phase == TestLoading;
    Steps(20, 1000);
    const bool notYet = g_test.phase == TestLoading && !GameSaves();   // still in the same world
    Steps(125, 1000);
    const bool given = g_test.phase == TestAsked && !GameSaves() && Notes("did not happen");
    Check(stillAsked && loading && notYet && given, "a load the game refuses, or that never comes, does not end the test: saving stays held back");
    GameLoads(2);
    Step(250);
    World(false);
    Steps(5, 1000);
    const bool away = g_test.phase == TestLoading && !GameSaves();
    World(true);
    Steps(4, 250);
    const bool justBack = g_test.phase == TestLoading;
    Steps(12, 250);
    Check(away && justBack && g_test.phase == TestOff && !Lending() && !g_testHold && !g_memHold && Notes("a save was loaded"), "a save was loaded and you are back for 3 seconds: the test is over, everything is put back");
    const int saved = did.saved;
    Check(GameSaves() && did.saved == saved + 1 && did.markInside == 0, "and the game saves as always");
    Steps(3, 250);
    {
        Guard lk(g_lock);
        Check(PlayedCount("tried") == 1 && PlayedCount("tried_not") == 1 && FlagOn("before") && !FlagOn("during") && g_mem.plays.size() == plays, "what was played and every variable is as it was before the test");
    }
    Check(FileOf(playthrough) == file && Told().find("{\"phase\":\"off\"") == 0, "in its file too");

    // ---- the game does not begin it
    TestBegin(second, "", false, msg, sizeof(msg));
    mockline::SetPaused(true);                               // you are in the web tool, the game waits
    Steps(60, 1000);
    const bool waits = g_test.phase == TestAsked;
    mockline::SetPaused(false);
    Steps(40, 1000);
    Check(waits && g_test.phase == TestOff && !Lending() && Notes("did not begin it") && GameSaves(), "the game does not begin it in 30 seconds of play (paused time does not count): all is put back and it saves again");
    Put(0, kScene, kBea, 110.0f, -55.0f, 260.0f);
    Listed(1);
    Begin();
    Step(250);
    Check(g_test.phase == TestPlaying && !GameSaves(), "should it begin after all, saving is held back again");
    End();
    Listed(0);
    Steps(20, 250);
    const bool ended = TestStop(msg, sizeof(msg)) && !TestOn() && GameSaves();
    Check(ended && TestStop(msg, sizeof(msg)) && strstr(msg, "No test is on"), "you can end a test yourself, and asking twice does no harm");

    // ---- set up, but nowhere near
    TestBegin(second, "", false, msg, sizeof(msg));
    setUp(LentScene(), &scene);
    Steps(40, 1000);
    Check(g_test.phase == TestOver && !GameSaves() && Notes("too far away"), "the game set it up but it does not play around you: saving stays held back, and it says why");
    TestStop(msg, sizeof(msg));

    // ---- the game's window does not take the request
    itemPart[1] = 0;
    const bool none1 = !TestBegin(second, "", false, msg, sizeof(msg)) && strstr(msg, "items cannot be read") && !TestOn() && !Lending() && GameSaves();
    itemPart[1] = (uintptr_t)mock::actor[2];
    Check(none1, "a request that cannot be made leaves nothing behind");

    PlayEntries(false);
    bool all = table[0] == (uintptr_t)&Save;
    for (int i = 3; i < 6; ++i) all = all && table[i] == (uintptr_t)&SetsUp;
    Check(all, "taken out of the game, the plugin leaves its tables as they were");
    mock::comps[2][0xB8 / 8] = 0;
    g_playApi = realApi;
    g_test = SceneTest();
    heardtest::Quiet();
    HearReset();
    SceneReset();
}
