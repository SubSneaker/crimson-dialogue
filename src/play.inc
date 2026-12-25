// Playing a cutscene in the running game to try it out (0.6.0, CONTRACT.md 6za). Included by ui.inc after auto.inc.
// NOT YET SEEN IN THE GAME: what is written here was read in the program file and in the running game (re\inv\playscene\FINDINGS.md).
//
// The game can play the scene of a memory item: the client asks "use this item", the server finds the item's use, the use names a scene.
// A test lends one such use (1007349, the plainest) another scene's name and asks for it, so the game's own code finds, loads,
// places and starts the scene. Nothing of the game's code is changed. What is changed, in memory only and only from the first test on:
//   - one pointer in the table of item uses, while a test is on: it points at our copy of that use;
//   - the entries of the game's tables that hold the routines for "save", "load" (two ways) and "set up a stage": they point at the
//     small routines below, which hand everything on to the game's own.
//
// A test must leave nothing behind. A scene of the story carries its own events (knowledge, items, moved people...), so what it does to
// the running game cannot be prevented; instead nothing of it is kept:
//   - every save the game asks for passes SaveAsked. While a test is on it sets the save manager's own "busy" mark for the time of that
//     one request: the game itself then refuses, the way it does when it is busy, and tells the player so;
//   - our own memory of the playthrough (what was played, variables) is not written, and is put back as it was afterwards.
// The test is over once a save was loaded: the game asked to load (LoadAsked), the player left the world and is back in it.

namespace layout
{
    const uint32_t kTestUse = 1007349, kTestItem = 1002340;   // a memory's use that only plays a scene, and the item it belongs to
    const uint8_t kUseIsScene = 0x0F;                          // use data +0x18
    const uint8_t kPlaceOwn = 3, kPlaceHere = 4;               // use data +0x48: the scene's own place; the player's when farther than 16 m
    const uint32_t kNoFrame = 0x7FFFFFFF;

    const char* const kPatUseMemory = "48 89 5C 24 08 48 89 6C 24 10 48 89 74 24 18 57 41 56 41 57 48 83 EC 60 41 0F B7 D9";
    const char* const kPatItemPart = "40 53 48 83 EC 20 48 8B 41 68 48 8B D9 48 8B 0D ?? ?? ?? ??";
    const char* const kPatPlayItem = "48 8B C4 48 89 58 10 4C 89 48 20 4C 89 40 18 48 89 48 08 55 56 57 41 54 41 55 41 56 41 57 48 8D A8 B8 FE FF FF";
    const char* const kPatStageSetUp = "48 89 5C 24 20 48 89 54 24 10 55 56 57 41 54 41 55 41 56 41 57 48 8B EC 48 83 EC 40 4D 8B E1 4D 8B F0";
    const char* const kPatSaveAsked = "48 89 5C 24 08 48 89 6C 24 10 48 89 74 24 18 57 41 56 41 57 48 83 EC 20 48 8B FA 4D 8B 70 18";
    const char* const kPatSaveGate = "48 89 5C 24 08 48 89 6C 24 10 48 89 74 24 20 57 41 54 41 55 41 56 41 57 48 83 EC 50 4D 8B E1 4D 8B E8 4C 8B F2 48 8B F9";
    const char* const kPatLoadAsked = "48 89 5C 24 10 4C 89 44 24 18 48 89 4C 24 08 55 56 57 41 54 41 55 41 56 41 57 48 8D 6C 24 D9 48 81 EC 00 01 00 00 "
                                      "4C 8B F2 48 8B D9 49 8B 78 18 48 89 7D 07";
    const char* const kPatLoadAsked2 = "48 89 5C 24 08 55 56 57 41 54 41 55 41 56 41 57 48 8D 6C 24 D9 48 81 EC F0 00 00 00 4D 8B F0 48 8B FA 48 8B F1 4D 8B 68 "
                                       "18 41 0F B7 4D 03 41 0F B7 40 10 48 83 E8 05 48 3B C1 0F 85 ?? ?? ?? ?? 41 80 78 38 00 75 ?? B8 C1 7F 00 00 66 3B C1 0F "
                                       "82 ?? ?? ?? ?? 33 DB 38 5E 21 74 ?? 89 1A E9 ?? ?? ?? ?? 4C 8D 25 ?? ?? ?? ?? 4C 89 65 C7 C6 45 CF 00 48 89 5D D7 48 89 "
                                       "5D DF 48 8D 05 ?? ?? ?? ?? 48 89 45 C7 49 8D 45 05 48 89 45 E7 89 4D EF 89 5D F3 48 8B 45 C7 4C 8B 48 28 48 8D 05 ?? ?? "
                                       "?? ?? 41 B8 08 00 00 00 48 8D 55 7F 48 8D 4D C7";   // two others begin the same way
}

// An entry of one of the game's tables that holds one of its routines, and ours that takes its place.
struct TableEntry { uintptr_t at = 0, was = 0, ours = 0; };

struct PlayApi
{
    bool ready = false;
    char problem[200] = "not looked for yet";
    uintptr_t fnUse = 0;                                     // ask the server to use an item
    uintptr_t itemTable = 0, useTable = 0, noRecord = 0;     // addresses of the pointers to: items, item uses, the "none" record
    uintptr_t saveMgr = 0;                                   // address of the pointer whose +0x10 is the save manager
    uintptr_t fnSave = 0, fnLoad[2] = {}, fnStage = 0;
    std::vector<TableEntry> entries;
};
static PlayApi g_playApi;

// Does the code at `at` read like this pattern.
static bool CodeFits(uintptr_t at, const char* sig)
{
    const Pattern p = MakePattern(sig);
    std::vector<uint8_t> b(p.bytes.size());
    if (!at || !ReadMem(at, b.data(), b.size())) return false;
    for (size_t i = 0; i < b.size(); ++i)
        if (p.mask[i] && b[i] != p.bytes[i]) return false;
    return true;
}

// ---- what the game's threads run in place of its own routines -------------------------------------------------------------------
// No log, no lock, no waiting: they count, and the background thread reads the counts.

typedef uint32_t*(__fastcall* MessageFn)(void* self, uint32_t* result, void* request, void* more);
typedef uintptr_t(__fastcall* StageFn)(void* stage, void* error, uint8_t* request, uintptr_t* scene, const uint8_t* wanted);
typedef void(__fastcall* UseFn)(void* owner, uint32_t, const uint32_t* who, const void* item, const uint8_t* kind, const void* none);

static volatile LONG g_testHold = 0;                         // a test is on: the game may not save
static volatile LONG g_savesRefused = 0, g_loadsAsked = 0;
static volatile LONG g_stagesLent = 0, g_lentFrame = -1;     // stages set up for our scene; the frame the last one was told to start at

struct GameText { const char* text; uint32_t length, hash; int32_t users; uint32_t pad; };   // length and hash -1: worked out when needed; users -1: never freed

// One use of an item with another scene in it. Never given back: the game reads it for as long as its scene lives.
struct Lent
{
    alignas(16) uint8_t record[0x20];
    uint8_t data[0x50];
    uint8_t scene[0x40];
    GameText name;
    char text[88], part[64];
};
static const int kLent = 64;
static Lent g_lent[kLent];
static int g_lentNext = 0;                                   // background thread

static volatile char* SaveBusyMark()
{
    __try
    {
        const uintptr_t p = g_playApi.saveMgr ? *(const uintptr_t*)g_playApi.saveMgr : 0;
        const uintptr_t mgr = p ? *(const uintptr_t*)(p + 0x10) : 0;
        if (!mgr) return nullptr;
        volatile char* mark = (volatile char*)(mgr + 0x60);
        return *mark == 0 || *mark == 1 ? mark : nullptr;
    }
    __except (EXCEPTION_EXECUTE_HANDLER)
    {
        return nullptr;
    }
}

static uint32_t* __fastcall SaveAsked(void* self, uint32_t* result, void* request, void* more)
{
    const MessageFn game = (MessageFn)g_playApi.fnSave;
    if (!g_testHold) return game(self, result, request, more);
    InterlockedIncrement(&g_savesRefused);
    volatile char* const mark = SaveBusyMark();
    if (mark && _InterlockedCompareExchange8(mark, 1, 0) == 0)
    {
        uint32_t* answer = result;
        __try
        {
            answer = game(self, result, request, more);      // it finds itself busy and says so to the player
        }
        __finally
        {
            _InterlockedExchange8(mark, 0);
        }
        return answer;
    }
    if (result) *result = 0;                                 // no way to have the game refuse: the request is dropped
    return result;
}

static uint32_t* LoadAskedOf(int which, void* self, uint32_t* result, void* request, void* more)
{
    uint32_t* const answer = ((MessageFn)g_playApi.fnLoad[which])(self, result, request, more);
    if (!answer || !*answer) InterlockedIncrement(&g_loadsAsked);
    return answer;
}
static uint32_t* __fastcall LoadAsked(void* self, uint32_t* result, void* request, void* more) { return LoadAskedOf(0, self, result, request, more); }
static uint32_t* __fastcall LoadAsked2(void* self, uint32_t* result, void* request, void* more) { return LoadAskedOf(1, self, result, request, more); }

// The first frame of a named part of a loaded scene (its blocks: +0x20, count +0x28; a block's name +0x30, first frame +0x78); -1 = not found.
static int FirstFrameOf(uintptr_t scene, const char* part)
{
    __try
    {
        const uintptr_t* const blocks = *(const uintptr_t* const*)(scene + 0x20);
        const uint32_t n = *(const uint32_t*)(scene + 0x28);
        for (uint32_t i = 0; blocks && i < n && i < 4096; ++i)
            if (!_stricmp(**(const char* const* const*)(blocks[i] + 0x30), part)) return *(const int*)(blocks[i] + 0x78);
    }
    __except (EXCEPTION_EXECUTE_HANDLER)
    {
    }
    return -1;
}

static uintptr_t __fastcall StageSetUp(void* stage, void* error, uint8_t* request, uintptr_t* scene, const uint8_t* wanted)
{
    const uintptr_t at = (uintptr_t)wanted - (uintptr_t)g_lent;
    if (at < sizeof(g_lent) && at % sizeof(Lent) == offsetof(Lent, scene))
    {
        const Lent& l = g_lent[at / sizeof(Lent)];
        int frame = 0;
        if (l.part[0] && request && scene && (frame = FirstFrameOf(*scene, l.part)) > 0) *(int*)(request + 0x4C) = frame;
        InterlockedExchange(&g_lentFrame, frame);
        InterlockedIncrement(&g_stagesLent);
    }
    return ((StageFn)g_playApi.fnStage)(stage, error, request, scene, wanted);
}

// ---- finding all of it -----------------------------------------------------------------------------------------------------------

static bool ResolvePlayApi()
{
    PlayApi a;
    auto off = [&](const std::string& why) {
        a.ready = false;
        strncpy_s(a.problem, why.c_str(), _TRUNCATE);
        g_playApi = a;
        Log("cutscene test: OFF in this game version - %s", a.problem);
        return false;
    };
    const Section* code = NoNameCode();
    if (!code) return off("the program's code was not found");
    if (!g.userGlobal && !g.vtUserActor) return off("the player's user object is not known");
    std::string missing;
    auto one = [&](const char* sig, const char* what) {
        const std::vector<uintptr_t> at = FindAll(*code, sig, 8);
        if (at.size() == 1) return at[0];
        missing += (missing.empty() ? "" : ", ") + std::string(what) + " (" + std::to_string(at.size()) + " places)";
        return (uintptr_t)0;
    };
    const uintptr_t use = one(layout::kPatUseMemory, "using a memory"), part = one(layout::kPatItemPart, "a character's items"),
                    play = one(layout::kPatPlayItem, "an item's scene"), stage = one(layout::kPatStageSetUp, "setting up a stage"),
                    save = one(layout::kPatSaveAsked, "saving"), gate = one(layout::kPatSaveGate, "the save manager"),
                    load = one(layout::kPatLoadAsked, "loading"), load2 = one(layout::kPatLoadAsked2, "loading, the second way");
    if (!missing.empty()) return off("these routines were not found exactly once: " + missing);

    if (!CodeFits(use + 0xA5, "48 8B 3D ?? ?? ?? ?? 48 85 C0 48 0F 45 F8 8B D3 48 8B 0D ?? ?? ?? ?? E8") ||
        !CodeFits(use + 0xCF, "8B 45 60 89 84 24 A8 00 00 00 48 89 7C 24 28 48 8D 84 24 A0 00 00 00 48 89 44 24 20 4C 8D 84 24 A8 00 00 00 49 8B 4E 08 E8"))
        return off("using a memory reads differently");
    a.noRecord = RipTarget(use + 0xA5, 3, 7);
    a.itemTable = RipTarget(use + 0xB5, 3, 7);
    a.fnUse = RipTarget(use + 0xF7, 1, 5);
    if (!CodeFits(part + 0x84, "48 8B 43 68 48 8B 80 B8 00 00 00")) return off("a character's items are kept elsewhere");
    if (!CodeFits(play + 0x5B, "48 8B 0D ?? ?? ?? ?? E8")) return off("an item's scene reads differently");
    a.useTable = RipTarget(play + 0x5B, 3, 7);
    // the save manager, and its "busy" mark: tested and set by the one routine every save passes
    const uintptr_t asks = CodeFits(save + 0xE4, "E8") ? RipTarget(save + 0xE4, 1, 5) : 0;
    if (!CodeFits(asks + 0xD3, "48 8B 0D ?? ?? ?? ?? 48 8B 49 10 E8") || RipTarget(asks + 0xDE, 1, 5) != gate ||
        !CodeFits(gate + 0x142, "40 38 6F 60 75 ?? C6 47 60 01"))
        return off("saving reads differently");
    a.saveMgr = RipTarget(asks + 0xD3, 3, 7);
    for (uintptr_t p : {a.noRecord, a.itemTable, a.useTable, a.saveMgr})
        if (!InImage(p) || InExec(p)) return off("an address lies outside the program's data");
    if (!InExec(a.fnUse)) return off("the request to use an item was not found");

    a.fnSave = save;
    a.fnLoad[0] = load;
    a.fnLoad[1] = load2;
    a.fnStage = stage;
    auto entries = [&](uintptr_t fn, uintptr_t ours, int least, int most) {
        uintptr_t hits[16];
        const int n = DataHolding(fn, hits, 16);
        for (int i = 0; i < n && n <= most; ++i)
        {
            TableEntry e;
            e.at = hits[i];
            e.was = fn;
            e.ours = ours;
            a.entries.push_back(e);
        }
        return n >= least && n <= most;
    };
    if (!entries(save, (uintptr_t)&SaveAsked, 1, 1)) return off("the table entry for saving was not found exactly once");
    if (!entries(load, (uintptr_t)&LoadAsked, 1, 1) || !entries(load2, (uintptr_t)&LoadAsked2, 1, 1)) return off("the table entries for loading were not found exactly once");
    if (!entries(stage, (uintptr_t)&StageSetUp, 2, 4)) return off("the table entries for setting up a stage were not found");
    a.ready = true;
    a.problem[0] = 0;
    g_playApi = a;
    Log("cutscene test: possible - ask image+0x%llX, uses [image+0x%llX], items [image+0x%llX], save manager [image+0x%llX], %d table entries",
        (unsigned long long)(a.fnUse - g_base), (unsigned long long)(a.useTable - g_base), (unsigned long long)(a.itemTable - g_base),
        (unsigned long long)(a.saveMgr - g_base), (int)a.entries.size());
    return true;
}

// ---- changing one pointer ----------------------------------------------------------------------------------------------------------

// Puts `now` where `was` is; false when something else is there, or it cannot be written.
static bool SwapPointer(uintptr_t at, uintptr_t was, uintptr_t now)
{
    MEMORY_BASIC_INFORMATION mbi;
    if (!at || (at & 7) || !VirtualQuery((LPCVOID)at, &mbi, sizeof(mbi)) || mbi.State != MEM_COMMIT) return false;
    const bool writable = (mbi.Protect & (PAGE_READWRITE | PAGE_WRITECOPY | PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY)) != 0;
    DWORD old = 0;
    if (!writable && !VirtualProtect((LPVOID)at, 8, PAGE_READWRITE, &old)) return false;
    bool ok = false;
    __try
    {
        ok = InterlockedCompareExchange64((volatile LONG64*)at, (LONG64)now, (LONG64)was) == (LONG64)was;
    }
    __except (EXCEPTION_EXECUTE_HANDLER)
    {
    }
    if (!writable)
    {
        DWORD ignored;
        VirtualProtect((LPVOID)at, 8, old, &ignored);
    }
    return ok;
}

// Our routines into the game's tables (they stay there: with no test on they only hand things on), or its own back.
static bool PlayEntries(bool ours)
{
    bool all = true;
    for (const TableEntry& e : g_playApi.entries)
    {
        const uintptr_t is = RdPtr(e.at), want = ours ? e.ours : e.was, other = ours ? e.was : e.ours;
        if (is != want && !SwapPointer(e.at, other, want)) all = false;
    }
    return all;
}

// A slot of one of the game's record tables ([table+0x18], 0x30 bytes each, count +0x20) by its key; 0 = not there, or the records of
// this table come and go (then a changed one could be thrown away under the game).
static uintptr_t RecordSlot(uintptr_t tableAt, uint32_t key)
{
    const uintptr_t table = RdPtr(tableAt), owner = IsPtr(table) ? RdPtr(table + 8) : 0, slots = IsPtr(table) ? RdPtr(table + 0x18) : 0;
    const uint32_t n = IsPtr(table) ? Rd32(table + 0x20) : 0;
    uint8_t mode[10] = {};
    if (!IsPtr(owner) || !IsPtr(slots) || !n || n > 200000 || !ReadMem(owner + 0x18, mode, sizeof(mode))) return 0;
    if (mode[0] && !mode[8] && !mode[9]) return 0;
    std::vector<uint8_t> all((size_t)n * 0x30);
    if (!ReadMem(slots, all.data(), all.size())) return 0;
    for (uint32_t i = 0; i < n; ++i)
        if (*(const uint32_t*)&all[(size_t)i * 0x30] == key) return slots + (uintptr_t)i * 0x30;
    return 0;
}

static std::string TextAt(uintptr_t object)                  // the text of one of the game's text objects
{
    char b[120] = {};
    const uintptr_t t = IsPtr(object) ? RdPtr(object) : 0;
    return t && ReadAscii(t, b, sizeof(b)) ? b : "";
}

// ---- a test ------------------------------------------------------------------------------------------------------------------------

enum { TestOff = 0, TestAsked, TestPlaying, TestOver, TestLoading };
static const char* const kTestPhases[] = {"off", "asked", "playing", "over", "loading"};
static const DWORD kTestStartMs = 30000;                     // play time in which the game must have begun the scene
static const DWORD kTestLateMs = 300000;                     // ... and the time a late beginning is still watched for
static const DWORD kTestGoneMs = 3000, kTestBackMs = 3000, kTestLoadMs = 120000;

struct SceneTest
{
    int phase = TestOff;
    std::string key, scene, part;                            // "cd_seq_...#3", "cd_seq_...", "SCENE_5" ("" = from its beginning)
    int which = 0;
    bool here = false;
    int64_t ms = 0;                                          // when it was asked for
    DWORD waited = 0, tick = 0, gone = 0, watchUntil = 0;
    LONG loads = 0, stages = 0, refused = 0;                 // the counts already dealt with
    bool built = false;                                      // the game set the scene up
    DWORD loadAt = 0, backSince = 0;
    bool left = false;                                       // the player left the world since the load was asked for
    int before = TestOff;                                    // the phase a load interrupted
    uintptr_t slot = 0, own = 0, lent = 0, mainChar = 0;
    Memory memory;                                           // our memory of the playthrough as it was before the test
    std::string note;                                        // what happened last, in words
    DWORD noteAt = 0;
};
static SceneTest g_test;                                     // background thread; `phase`, `key` and `note` also read under g_lock

static volatile LONG g_testDirty = 0;                        // the web tool should be told

static bool TestOn() { return g_test.phase != TestOff; }

static void TestSay(const std::string& words)
{
    Log("cutscene test: %s", words.c_str());
    Guard lk(g_lock);
    g_test.note = words;
    g_test.noteAt = GetTickCount();
    InterlockedExchange(&g_testDirty, 1);
}

static void TestPhase(int phase)
{
    Guard lk(g_lock);
    g_test.phase = phase;
    InterlockedExchange(&g_testDirty, 1);
}

static int CallUse(uintptr_t fn, uintptr_t owner, const uint32_t* who, uintptr_t item, const uint8_t* kind, uintptr_t none)
{
    __try
    {
        ((UseFn)fn)((void*)owner, 0, who, (const void*)item, kind, (const void*)none);
        return 1;
    }
    __except (EXCEPTION_EXECUTE_HANDLER)
    {
        return 0;
    }
}

// The game's thread: asks the server to use the memory, as the game's own menu does. `me` = the main character, `steered` = the one
// played now, `item` = the item's record. 1 = asked.
static int AskForScene(uintptr_t me, uintptr_t steered, uintptr_t item, char* why, size_t n)
{
    const uintptr_t parts = IsPtr(me) ? RdPtr(me + 0x68) : 0, items = IsPtr(parts) ? RdPtr(parts + 0xB8) : 0;
    const uint32_t who = IsPtr(steered) ? Rd32(steered + 0x60) : 0;
    const uintptr_t none = RdPtr(g_playApi.noRecord);
    if (!IsPtr(items) || RdPtr(items + 8) != me || !who || !IsPtr(none) || Rd32(item) != layout::kTestItem)
    {
        strcpy_s(why, n, "your character's items cannot be read right now");
        return 0;
    }
    const uint8_t kind = g_lent[(g_lentNext + kLent - 1) % kLent].data[0x19];
    if (CallUse(g_playApi.fnUse, me, &who, item, &kind, none)) return 1;
    strcpy_s(why, n, "the game did not take the request");
    return 0;
}

// What a test must not find "already played": the dialogues that start in or after this scene's cutscenes (in our copy of the memory).
static void ForgetForTest(const std::string& scene)
{
    for (const Conversation& c : g_dir.convs)
        for (int i = 0; i < TriggerCount(c); ++i)
        {
            const Trigger& tr = TriggerAt(c, i);
            if (tr.trig != TrigInCutscene && tr.trig != TrigCutscene) continue;
            bool named = tr.trig == TrigCutscene && !tr.cutsAsked;
            for (const std::string& k : tr.cutscenes) named = named || k.substr(0, k.find('#')) == scene;
            if (!named) continue;
            {
                Guard lk(g_lock);
                if (FindPlayed(c.id)) ForgetPlayed(c.id);
            }
            g_dir.lastTryAt.erase(c.id);
        }
}

// Puts everything back: the item's own use, saving, our memory of the playthrough.
static void TestEnd(const std::string& words)
{
    SceneTest& t = g_test;
    if (t.slot && t.lent && Rd32(t.slot) == layout::kTestUse) SwapPointer(t.slot + 0x20, t.lent, t.own);
    t.slot = t.lent = t.own = 0;
    {
        Guard lk(g_lock);
        if (g_mem.playthrough == t.memory.playthrough)
        {
            g_mem = t.memory;
            InterlockedExchange(&g_memDirty, 1);             // written once more, as it was
        }
        t.memory = Memory();
    }
    InterlockedExchange(&g_memHold, 0);
    InterlockedExchange(&g_testHold, 0);
    const LONG refused = g_savesRefused - t.refused;
    TestPhase(TestOff);
    TestSay(words + (refused ? " (" + std::to_string(refused) + " save" + (refused == 1 ? "" : "s") + " held back during the test)" : ""));
}

// Asks the game to play a cutscene. `key` as a rule names it; `part` the part of the scene it begins at; `here` = where the player stands.
static bool TestBegin(const std::string& key, const std::string& part, bool here, char* msg, size_t msgN)
{
    SceneTest& t = g_test;
    auto no = [&](const char* why) {
        strcpy_s(msg, msgN, why);
        return false;
    };
    const std::string scene = key.substr(0, key.find('#'));
    const int which = key.find('#') == std::string::npos ? 0 : atoi(key.c_str() + key.find('#') + 1);
    if (!g_playApi.ready)
    {
        sprintf_s(msg, msgN, "This game version does not allow it: %s", g_playApi.problem);
        return false;
    }
    if (!SceneNameOk(scene) || scene.size() >= sizeof(Lent::text) || part.size() >= sizeof(Lent::part)) return no("That is not a cutscene's name");
    Situation s;
    {
        Guard lk(g_lock);
        s = g_now;
    }
    const uintptr_t me = CheckedActor(s.mainChar), steered = CheckedActor(s.steered);
    if (!s.inWorld || !me || !steered) return no("Load a save first: you are not in the world");
    if (t.phase == TestLoading) return no("A save is being loaded; try again in a moment");
    if (s.cutscene || s.visioneWatching) return no("A cutscene plays right now; try again when it is over");
    volatile char* const busy = SaveBusyMark();
    if (!busy) return no("The game's save manager cannot be read, so saving could not be held back. Nothing was started");
    if (*busy) return no("The game is saving or loading right now; try again in a moment");

    // the use to lend, as it is
    const uintptr_t slot = RecordSlot(g_playApi.useTable, layout::kTestUse), itemSlot = RecordSlot(g_playApi.itemTable, layout::kTestItem);
    const uintptr_t item = itemSlot ? RdPtr(itemSlot + 0x20) : 0;
    const uintptr_t is = slot ? RdPtr(slot + 0x20) : 0, own = t.lent && is == t.lent ? t.own : is;
    Lent& l = g_lent[g_lentNext];
    memset(&l, 0, sizeof(l));
    const uintptr_t data = IsPtr(own) ? RdPtr(own + 0x10) : 0, desc = IsPtr(data) ? RdPtr(data + 0x30) : 0;
    if (!IsPtr(item) || !IsPtr(desc) || !ReadMem(own, l.record, sizeof(l.record)) || !ReadMem(data, l.data, sizeof(l.data)) ||
        !ReadMem(desc, l.scene, sizeof(l.scene)) || !InImage(*(uintptr_t*)l.data) || l.data[0x18] != layout::kUseIsScene ||
        (l.data[0x48] != layout::kPlaceHere && l.data[0x48] != layout::kPlaceOwn) || TextAt(*(uintptr_t*)l.scene).compare(0, 14, "cd_seq_memory_") ||
        TextAt(*(uintptr_t*)(l.scene + 0x10)).compare(0, 17, "quest/stagechart_"))
        return no("The memory this uses reads differently in this game version. Nothing was started");
    g_lentNext = (g_lentNext + 1) % kLent;
    strcpy_s(l.text, scene.c_str());
    strcpy_s(l.part, part.c_str());
    l.name = GameText{l.text, 0xFFFFFFFFu, 0xFFFFFFFFu, -1, 0};
    *(uintptr_t*)l.scene = (uintptr_t)&l.name;
    *(uintptr_t*)(l.data + 0x30) = (uintptr_t)l.scene;
    l.data[0x48] = here ? layout::kPlaceHere : layout::kPlaceOwn;
    *(uintptr_t*)(l.record + 0x10) = (uintptr_t)l.data;

    if (!PlayEntries(true)) return no("Another mod changed the same places of the game, so saving could not be held back. Nothing was started");
    // from here on nothing of the running game is kept
    const bool first = !TestOn();
    if (first) MemorySaveIfDirty();
    InterlockedExchange(&g_memHold, 1);
    InterlockedExchange(&g_testHold, 1);
    {
        Guard lk(g_lock);
        if (first) t.memory = g_mem;
        else if (g_mem.playthrough == t.memory.playthrough) g_mem = t.memory;
    }
    if (first)
    {
        t.refused = g_savesRefused;
        t.own = own;
    }
    ForgetForTest(scene);
    t.slot = slot;
    t.waited = t.gone = 0;
    t.tick = 0;
    t.watchUntil = 0;
    t.loads = g_loadsAsked;
    t.stages = g_stagesLent;
    t.built = t.left = false;
    t.which = which;
    t.here = here;
    t.ms = NowMs();
    t.mainChar = me;
    {
        Guard lk(g_lock);
        t.key = key;
        t.scene = scene;
        t.part = part;
    }
    char why[200] = "the game's table could not be changed";
    bool asked = SwapPointer(slot + 0x20, is, (uintptr_t)l.record);
    if (asked)
    {
        t.lent = (uintptr_t)l.record;
        GameJob* j = JobAlloc(JobPlayScene);
        asked = false;
        if (!j) strcpy_s(why, "too many requests for the game at once");
        else
        {
            j->actor = steered;
            j->mainChar = me;
            j->item = item;
            JobPost(j);
            if (JobWait(j, 3000, 0))
            {
                asked = j->result == 1;
                strcpy_s(why, j->why);
                JobFree(j);
            }
            else if (JobCancel(j)) strcpy_s(why, "the game's window did not answer (is it paused in the background? click into the game and try again)");
            else
            {
                // taken just now: it is being asked
                asked = true;
                Guard lk(g_lock);
                g_orphanJobs.push_back(j);
            }
        }
    }
    if (!asked)
    {
        sprintf_s(msg, msgN, "Not started: %s", why);
        if (first) TestEnd(msg);
        return false;
    }
    TestPhase(TestAsked);
    TestSay("asked the game to play " + CutShown(key) + (part.empty() ? "" : " (from its part " + part + ")") + (here ? ", where you stand" : ", at its own place") +
            "; saving is held back until a save is loaded");
    sprintf_s(msg, msgN, "Asked the game to play it. The game does not save until you load a save");
    return true;
}

// The plugin is being taken out of the running game: nothing may point at it any more.
static void PlayPutBack()
{
    if (g_test.slot && g_test.lent) SwapPointer(g_test.slot + 0x20, g_test.lent, g_test.own);
    PlayEntries(false);
}

// "Saving is allowed again" pressed: for when the end of a test was not noticed.
static bool TestStop(char* msg, size_t msgN)
{
    if (!TestOn())
    {
        strcpy_s(msg, msgN, "No test is on: the game saves as always");
        return true;
    }
    TestEnd("you ended the test; the game saves again");
    strcpy_s(msg, msgN, "The game saves again");
    return true;
}

// Each round, after the scenes were read and before the cutscene that plays is looked at (ui.inc AutoTick). Background thread.
static void TestTick(const Situation& s, DWORD now)
{
    SceneTest& t = g_test;
    const DWORD dt = t.tick ? std::min<DWORD>(now - t.tick, 2000) : 0;
    t.tick = now ? now : 1;
    if (!TestOn() && !t.watchUntil) return;
    bool runs = false;
    for (const SceneNow& x : s.scenes) runs = runs || ((x.now || x.hasYou) && t.scene == kScenes[x.scene].scene);
    if (!TestOn())
    {
        // the game did not begin it in time and all was put back: should it begin after all, saving is held back again
        if ((LONG)(now - t.watchUntil) > 0) t.watchUntil = 0;
        else if (runs)
        {
            t.watchUntil = 0;
            MemorySaveIfDirty();
            InterlockedExchange(&g_memHold, 1);
            InterlockedExchange(&g_testHold, 1);
            t.refused = g_savesRefused;
            t.loads = g_loadsAsked;
            {
                Guard lk(g_lock);
                t.memory = g_mem;
            }
            TestPhase(TestPlaying);
            TestSay("the game began it late; saving is held back until a save is loaded");
        }
        return;
    }
    if (g_stagesLent != t.stages)
    {
        t.stages = g_stagesLent;
        t.built = true;
        const LONG frame = g_lentFrame;
        Log("cutscene test: the game sets the scene up, %s", frame > 0 ? ("from frame " + std::to_string(frame)).c_str()
                                                             : frame < 0 ? "its part was not found, so from its beginning" : "from its beginning");
    }
    if (g_loadsAsked != t.loads)
    {
        t.loads = g_loadsAsked;
        t.loadAt = now;
        t.backSince = 0;
        t.left = false;
        if (t.phase != TestLoading) t.before = t.phase;
        TestPhase(TestLoading);
        Log("cutscene test: a save is being loaded");
    }
    if (t.phase == TestLoading)
    {
        if (!s.inWorld || (s.mainChar && s.mainChar != t.mainChar)) t.left = true;
        if (!s.inWorld) t.backSince = 0;
        else if (!t.backSince) t.backSince = now ? now : 1;
        else if (t.left && now - t.backSince >= kTestBackMs) TestEnd("a save was loaded: the test is over, the game saves again");
        else if (!t.left && now - t.loadAt >= kTestLoadMs)
        {
            TestPhase(t.before);
            TestSay("the load did not happen; saving is still held back");
        }
        return;
    }
    if (runs)
    {
        t.gone = 0;
        if (t.phase == TestPlaying) return;
        if (t.phase == TestAsked && t.which)
        {
            // which of the scene's cutscenes this is, until something said in it tells: the one that was asked for
            CutPast& p = CutPastOf(SceneFind(t.scene.c_str()));
            p.last = t.part.empty() ? 0 : t.which - 1;
            p.fight = false;
            p.seen = now;
        }
        TestPhase(TestPlaying);
        TestSay("the scene runs");
        return;
    }
    if (t.phase == TestAsked)
    {
        bool stands;
        {
            Guard lk(g_lock);
            stands = g_hold.stands;
        }
        if (s.inWorld && !stands) t.waited += dt;            // the game paused, in a menu, in the background: it cannot begin
        if (t.waited < kTestStartMs) return;
        if (t.built)
        {
            TestPhase(TestOver);
            TestSay("the game set the scene up, but it does not play around you (its place may be too far away). Load a save to go back to how it was; until then the game does not save");
            return;
        }
        TestEnd("the game did not begin it within 30 seconds of play. Nothing was changed, and the game saves again");
        t.watchUntil = now + kTestLateMs;
    }
    else if (t.phase == TestPlaying)
    {
        t.gone += dt;
        if (t.gone < kTestGoneMs || s.cutscene || !s.inWorld) return;
        TestPhase(TestOver);
        TestSay("the scene is over. Load a save to go back to how it was; until then the game does not save");
    }
}

// state.json "cutsceneTest"; expects g_lock.
static std::string TestJson()
{
    const SceneTest& t = g_test;
    if (!g_playApi.ready) return "null";
    return std::string("{\"phase\":\"") + kTestPhases[t.phase] + "\",\"key\":" + (t.key.empty() ? "null" : JsonQuote(t.key)) + ",\"part\":" + JsonQuote(t.part) +
           ",\"startedMs\":" + std::to_string(t.ms) + ",\"savesHeldBack\":" + std::to_string(t.phase ? g_savesRefused - t.refused : 0) + ",\"note\":" + JsonQuote(t.note) + "}";
}

// ---- a line on the screen while a test is on: nobody should play on for an hour without knowing that nothing is saved ----------------
// A small window of its own like the menu's, at the top of the game's; not while the cutscene itself plays. Menu thread.

static HWND g_bannerWnd = nullptr;
static std::wstring g_bannerText;

static std::string BannerWords(DWORD now)                    // expects g_lock
{
    const SceneTest& t = g_test;
    switch (t.phase)
    {
    case TestAsked: return "Cutscene test: waiting for the game to begin it. The game does not save until you load a save.";
    case TestOver: return "Cutscene test: the game does not save until you load a save.";
    case TestLoading: return "Cutscene test: loading a save...";
    case TestOff: return !t.note.empty() && now - t.noteAt < 8000 ? "Cutscene test: " + t.note + "." : std::string();
    }
    return std::string();
}

static LRESULT CALLBACK BannerProc(HWND wnd, UINT msg, WPARAM wp, LPARAM lp)
{
    if (msg == WM_NCHITTEST) return HTTRANSPARENT;
    if (msg == WM_MOUSEACTIVATE) return MA_NOACTIVATE;
    if (msg == WM_ERASEBKGND) return 1;
    if (msg != WM_PAINT && msg != WM_PRINTCLIENT) return DefWindowProcW(wnd, msg, wp, lp);
    PAINTSTRUCT ps;
    HDC dc = msg == WM_PAINT ? BeginPaint(wnd, &ps) : (HDC)wp;
    RECT rc;
    GetClientRect(wnd, &rc);
    HBRUSH back = CreateSolidBrush(RGB(22, 20, 18));
    FillRect(dc, &rc, back);
    DeleteObject(back);
    RECT edge = rc;
    edge.bottom = edge.top + Px(2);
    HBRUSH line = CreateSolidBrush(RGB(196, 60, 52));
    FillRect(dc, &edge, line);
    DeleteObject(line);
    HFONT font = CreateFontW(-Px(17), 0, 0, 0, FW_NORMAL, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, L"Segoe UI");
    HGDIOBJ old = SelectObject(dc, font);
    SetBkMode(dc, TRANSPARENT);
    SetTextColor(dc, RGB(236, 230, 220));
    InflateRect(&rc, -Px(16), -Px(9));
    DrawTextW(dc, g_bannerText.c_str(), -1, &rc, DT_CENTER | DT_WORDBREAK | DT_NOPREFIX);
    SelectObject(dc, old);
    DeleteObject(font);
    if (msg == WM_PAINT) EndPaint(wnd, &ps);
    return 0;
}

static void BannerTick(bool gameFocused)
{
    std::string words;
    if (gameFocused && g_gameWnd)
    {
        Guard lk(g_lock);
        words = BannerWords(GetTickCount());
    }
    if (words.empty())
    {
        if (g_bannerWnd && IsWindowVisible(g_bannerWnd)) ShowWindow(g_bannerWnd, SW_HIDE);
        g_bannerText.clear();
        return;
    }
    if (!g_bannerWnd)
    {
        WNDCLASSEXW wc{sizeof(wc)};
        wc.lpfnWndProc = BannerProc;
        wc.hInstance = GetModuleHandleW(nullptr);
        wc.lpszClassName = L"CrimsonDialogueNote";
        RegisterClassExW(&wc);
        g_bannerWnd = CreateWindowExW(WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW, wc.lpszClassName,
                                      L"Crimson Dialogue test", WS_POPUP, 0, 0, 10, 10, nullptr, nullptr, wc.hInstance, nullptr);
        if (!g_bannerWnd) return;
        SetLayeredWindowAttributes(g_bannerWnd, 0, 225, LWA_ALPHA);
    }
    wchar_t wide[600];
    const int n = MultiByteToWideChar(CP_UTF8, 0, words.c_str(), -1, wide, 600);
    if (n <= 0 || (g_bannerText == wide && IsWindowVisible(g_bannerWnd))) return;
    g_bannerText = wide;
    RECT rc;
    GetClientRect(g_gameWnd, &rc);
    POINT tl{rc.left, rc.top};
    ClientToScreen(g_gameWnd, &tl);
    const int cw = rc.right - rc.left, w = std::min(cw - Px(40), Px(860));
    RECT text{0, 0, w - 2 * Px(16), 0};
    HDC dc = GetDC(g_bannerWnd);
    HFONT font = CreateFontW(-Px(17), 0, 0, 0, FW_NORMAL, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, L"Segoe UI");
    HGDIOBJ old = SelectObject(dc, font);
    DrawTextW(dc, g_bannerText.c_str(), -1, &text, DT_CENTER | DT_WORDBREAK | DT_NOPREFIX | DT_CALCRECT);
    SelectObject(dc, old);
    DeleteObject(font);
    ReleaseDC(g_bannerWnd, dc);
    SetWindowPos(g_bannerWnd, HWND_TOPMOST, tl.x + (cw - w) / 2, tl.y + Px(18), w, text.bottom + 2 * Px(9), SWP_NOACTIVATE | SWP_SHOWWINDOW);
    InvalidateRect(g_bannerWnd, nullptr, FALSE);
}
