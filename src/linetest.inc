// Offline checks for exact lines and conversations. Included by selftest.inc.
//
// RunLineLookupChecks works on the real game program file: are the routines found, are they the
// ones read by hand, and is a changed program refused.
// RunLineChecks swaps the game's routines for stand-ins that record what they were given, and
// checks what the plugin hands over, in which order, when, and what it does when things go wrong.
// These prove the plugin's side; how the game presents a line can only be seen in the game.

namespace mockline
{
    // The game's text holder: a pointer to a block; the block starts with a pointer to the characters.
    struct Block { char* text; uint64_t pad; int32_t refs; };
    static Block empty{(char*)"", 0, -1};

    struct Shown
    {
        uintptr_t manager, actor;
        std::string voiceFile, text;
        uint8_t style, hasText, scripted;
        uint32_t kind, key58;
        float seconds;
        float range;           // (0.7.12) record +0x50 as the line went to the game: its squared hearing range
        uint64_t scene;        // (0.5.0) record +0x28, the scripted scene the line belongs to
        uint8_t hearing;       // record +0x15E, the game's switch for the hearing check
        uint8_t mouth;         // (0.6.0) record +0x158: move the speaker's mouth
        uint32_t mouthRest;    // ... and the three switches after it, which nothing of ours touches
        DWORD thread;
        size_t announced;      // how many sound entries the plugin had added when the line was shown
        bool announcedNew;     // one of them was added for this very line
    };
    static size_t pushedAtCtor = 0;
    static std::vector<std::pair<std::string, uint32_t>> pushed;   // sound entries the plugin added: file name, format
    static std::vector<Shown> shown;
    static int nextId = 100, stops = 0, lastStop = 0, liveBlocks = 0, ctors = 0, relFace = 0, relSource = 0;
    static bool refuse = false, crash = false, oddRecord = false;
    static uint64_t onlyScene = 0;       // set: only lines that belong to this scripted scene are shown
    static void (*onShown)() = nullptr;  // (0.5.1) set: called while the game's routine still runs, with the line on screen already
    static std::string refuseVoice;      // with `refuse`: only the line with this voice file is refused ("" = every line)
    alignas(16) static uint64_t manager[0x20], holderA[0x20], holderB[0x260];
    static uint64_t global = 0;

    // The game's list of lines (hold.inc, ReadGameLine), the way its show routine and its frame routine keep it: each line
    // the game took is a record in the list at manager +0x20 (count +0x28) with its number (+0x1C), its speaker (+0x38),
    // its length (+0x168 plus +0x4C) and its own count of seconds (+0x16C), which moves on while the world runs; a line
    // whose count reaches its length is taken off; a new line of the same speaker cuts the one before (image+0x5F4DD0);
    // stopping a line takes it off.
    const int kListMax = 16;
    struct alignas(16) ListRec { uint8_t b[0x170]; };
    static ListRec listRec[kListMax];
    static bool listUsed[kListMax] = {};
    static int listOrder[kListMax] = {};
    static int listSeq = 0;
    alignas(16) static uint64_t listPtrs[kListMax];
    static bool listKeep = false;            // the game keeps every line in its list for ever (the safety check)
    static DWORD syncAt = 0;

    static void ListPublish()
    {
        int idx[kListMax], n = 0;
        for (int i = 0; i < kListMax; ++i)
            if (listUsed[i]) idx[n++] = i;
        std::sort(idx, idx + n, [](int a, int b) { return listOrder[a] < listOrder[b]; });
        for (int i = 0; i < n; ++i) listPtrs[i] = (uint64_t)listRec[idx[i]].b;
        manager[0x20 / 8] = (uint64_t)listPtrs;
        *(uint32_t*)((uint8_t*)manager + 0x28) = (uint32_t)n;
    }

    static void ListRemove(int id)
    {
        for (int i = 0; i < kListMax; ++i)
            if (listUsed[i] && *(int32_t*)(listRec[i].b + 0x1C) == id) listUsed[i] = false;
        ListPublish();
    }

    static void ListAdd(int id, float seconds, uint32_t speaker)
    {
        for (int i = 0; i < kListMax; ++i)
            if (listUsed[i] && *(uint32_t*)(listRec[i].b + 0x38) == speaker) listUsed[i] = false;   // the same speaker's line is cut
        for (int i = 0; i < kListMax; ++i)
            if (!listUsed[i])
            {
                memset(listRec[i].b, 0, sizeof(listRec[i].b));
                *(int32_t*)(listRec[i].b + 0x1C) = id;
                *(uint32_t*)(listRec[i].b + 0x38) = speaker;
                *(float*)(listRec[i].b + 0x168) = seconds;
                *(float*)(listRec[i].b + 0x4C) = 0.0f;
                *(float*)(listRec[i].b + 0x16C) = 0.0f;
                listUsed[i] = true;
                listOrder[i] = ++listSeq;
                break;
            }
        ListPublish();
    }

    static void ListClear()
    {
        memset(listUsed, 0, sizeof(listUsed));
        listKeep = false;
        ListPublish();
    }

    // The stand-in game's world moves on to the test clock's now: while it runs, the world clock and every listed line's
    // count go on, and finished lines are taken off (the game's frame routine); while it stands (paused), nothing moves.
    static void Sync()
    {
        const DWORD now = ConvNow();
        const DWORD ms = syncAt ? now - syncAt : 0;
        syncAt = now;
        if (!ms || ms > 3600000 || !mock::worldRuns) return;
        mock::worldMicro += (uint64_t)ms * 1000;
        for (int i = 0; i < kListMax; ++i)
        {
            if (!listUsed[i]) continue;
            float& count = *(float*)(listRec[i].b + 0x16C);
            count += ms / 1000.0f;
            if (!listKeep && count >= *(float*)(listRec[i].b + 0x168) + *(float*)(listRec[i].b + 0x4C)) listUsed[i] = false;
        }
        ListPublish();
    }

    // The game paused (the pause menu): the menu time scale goes to 0 and the world stands; or back in play.
    static void SetPaused(bool paused)
    {
        Sync();
        *(float*)(mock::uiMgr + layout::kUiScale) = paused ? 0.0f : 1.0f;
        mock::worldRuns = !paused;
    }

    // What hold.inc reads, pointed at the stand-ins (the offsets are the ones of build 2.05.00, layout:: in sense.inc).
    static void InstallHold()
    {
        g_holdApi = HoldApi();
        g_holdApi.clock = true;
        g_holdApi.clockFlag = (uintptr_t)&mock::worldFlag;
        g_holdApi.clockMicro = (uintptr_t)&mock::worldMicro;
        g_holdApi.menu = true;
        g_holdApi.hubUi = layout::kHubUi;
        g_holdApi.uiList = layout::kUiList;
        g_holdApi.uiScale = layout::kUiScale;
        g_holdApi.load = true;
        g_holdApi.hubLoad = layout::kHubLoading;
        g_holdApi.loadStep = layout::kLoadStep;
        g_holdApi.map = g_sense.vtField && g_sense.rootFieldOff;
        g_holdApi.fieldMap = 0x70;
        g_holdApi.mapByte = 0x41;
        g_holdApi.lines = true;
        g_holdApi.mgrList = 0x20;
        g_holdApi.mgrCount = 0x28;
        g_holdApi.recNumber = 0x1C;
        g_holdApi.recLength = 0x168;
        g_holdApi.recExtra = 0x4C;
        g_holdApi.recCount = 0x16C;
        if (g_sense.rootFieldOff) holderA[g_sense.rootFieldOff / 8] = (uint64_t)mock::fieldHolder;
        g_testWorldSync = &Sync;
        g_testHoldFront = true;
        syncAt = 0;
        HoldReset();
        PlayClockReset();
    }

    static void Drop(Block** h)
    {
        if (*h && *h != &empty)
        {
            free((*h)->text);
            delete *h;
            --liveBlocks;
        }
        *h = &empty;
    }

    // Fills what the game's routine fills, and leaves the rest alone as it does.
    static void* __fastcall Ctor(void* rec, void* actor)
    {
        ++ctors;
        pushedAtCtor = pushed.size();
        uint8_t* r = (uint8_t*)rec;
        *(Block**)(r + layout::kRecName) = new Block{_strdup("speaker name"), 0, 1};
        ++liveBlocks;
        *(Block**)(r + layout::kRecText) = &empty;
        *(Block**)(r + layout::kRecEvent) = &empty;
        if (oddRecord)
        {
            *(Block**)(r + layout::kRecEvent) = new Block{_strdup("something"), 0, 1};   // a game version that fills this field
            ++liveBlocks;
        }
        *(Block**)(r + layout::kRecVoiceFile) = &empty;
        *(uint64_t*)(r + layout::kRecFace) = 0;
        *(uint32_t*)(r + layout::kRecKind) = 0x6D;
        *(uint32_t*)(r + 0x158) = 0x01010101;
        *(uint64_t*)(r + 0x15C) = 0x10000;
        *(uint64_t*)(r + layout::kRecRange) = 0x7F7FFFFF;   // the largest float: "the game's setting for the kind" (0x1405F1489)
        *(uint64_t*)(r + layout::kRecSeconds) = 0;
        *(uint32_t*)(r + 0x38) = (uint32_t)((uint64_t*)actor)[0x60 / 8];
        return rec;
    }

    static void* __fastcall Assign(void* holder, const char* text)
    {
        Block** h = (Block**)holder;
        Drop(h);
        if (text && *text)
        {
            *h = new Block{_strdup(text), 0, 1};
            ++liveBlocks;
        }
        return holder;
    }

    static void __fastcall RelText(void* holder) { Drop((Block**)holder); }
    static void __fastcall Push(void*, const SoundEntry* e) { pushed.emplace_back(((Block*)e->name)->text, e->format); }   // the game copies the name
    static void __fastcall RelFace(void*) { ++relFace; }
    static void __fastcall RelSource(void*) { ++relSource; }

    static int __fastcall Show(void* mgr, void* rec, void* actor)
    {
        if (crash) *(volatile int*)(uintptr_t)8 = 1;   // a fault inside the game
        const uint8_t* r = (const uint8_t*)rec;
        Shown s;
        s.manager = (uintptr_t)mgr;
        s.actor = (uintptr_t)actor;
        s.voiceFile = (*(Block**)(r + layout::kRecVoiceFile))->text;
        s.text = (*(Block**)(r + layout::kRecText))->text;
        s.style = r[layout::kRecStyle];
        s.hasText = r[layout::kRecHasText];
        s.scripted = r[layout::kRecScripted];
        s.kind = *(const uint32_t*)(r + layout::kRecKind);
        s.key58 = *(const uint32_t*)(r + 0x58);
        s.seconds = *(const float*)(r + layout::kRecSeconds);
        s.range = *(const float*)(r + layout::kRecRange);
        s.hearing = r[0x15E];
        s.mouth = r[0x158];
        s.mouthRest = *(const uint32_t*)(r + 0x158) >> 8;
        s.scene = *(const uint64_t*)(r + layout::kRecSequence);
        s.thread = GetCurrentThreadId();
        s.announced = pushed.size();
        s.announcedNew = pushed.size() > pushedAtCtor;
        shown.push_back(s);
        if (refuse && (refuseVoice.empty() || s.voiceFile == refuseVoice)) return -1;
        if (onlyScene && s.scene != onlyScene) return -1;            // a scene keeps the talking to itself
        if (s.scene) manager[0x98 / 8] = s.scene;                    // the game hands the floor to the line's scene
        Sync();
        ListAdd(nextId, s.seconds, *(const uint32_t*)(r + 0x38));
        const int id = nextId++;
        if (onShown)
        {
            ((uint8_t*)manager)[layout::kMgrStyle] = s.style;
            *(uint32_t*)((uint8_t*)manager + layout::kMgrSpeaker) = *(const uint32_t*)(r + 0x38);
            onShown();
        }
        return id;
    }

    static void __fastcall Stop(void*, int id)
    {
        ++stops;
        lastStop = id;
        ListRemove(id);
    }

    static void Reset()
    {
        shown.clear();
        pushed.clear();
        nextId = 100;
        stops = lastStop = ctors = relFace = relSource = 0;
        liveBlocks = 0;
        refuse = crash = false;
        onlyScene = 0;
        onShown = nullptr;
        refuseVoice.clear();
        for (OwnLine& o : g_ownLines) o.who = 0;
        ListClear();
    }

    // Swaps the stand-ins in. vtMgr is the real class table found in the program file.
    static void Install(uintptr_t vtMgr)
    {
        g_line = LineApi();
        g_line.ready = true;
        g_line.problem[0] = 0;
        g_line.vtMgr = vtMgr;
        memset(manager, 0, sizeof(manager));
        manager[0] = vtMgr;
        ((uint8_t*)manager)[layout::kMgrStyle] = layout::kStyleNone;          // no line on screen
        memset((uint8_t*)manager + layout::kMgrGroup, 0xFF, 8);                // no quest dialogue
        holderB[0x1228 / 8] = (uint64_t)manager;
        holderB[layout::kHubLoading / 8] = (uint64_t)mock::loadingObj;
        holderB[layout::kHubUi / 8] = (uint64_t)mock::uiHolder;
        holderA[0x20 / 8] = (uint64_t)holderB;
        global = (uint64_t)holderA;
        g_line.mgrGlobal = (uintptr_t)&global;
        g_line.offA = 0x20;
        g_line.offB = 0x1228;
        g_line.fnCtor = (uintptr_t)&Ctor;
        g_line.fnAssign = (uintptr_t)&Assign;
        g_line.fnShow = (uintptr_t)&Show;
        g_line.fnStop = (uintptr_t)&Stop;
        g_line.fnRelFace = (uintptr_t)&RelFace;
        g_line.fnRelText = (uintptr_t)&RelText;
        g_line.fnRelSource = (uintptr_t)&RelSource;
        g_line.fnPush = (uintptr_t)&Push;
        g_line.ownRange = true;              // the stand-ins are build 2.05.00's routines, whose record check passes (part 1b)
        Reset();
        InstallHold();
    }

    static int ActorIndex(uintptr_t actor)
    {
        for (int i = 0; i < mock::kActors; ++i)
            if (actor == (uintptr_t)mock::actor[i]) return i;
        return -1;
    }
}

// The test clock moves on (the stand-in game's world with it, mockline::Sync), then one round of the dialogue player.
static void Adv(DWORD ms)
{
    g_clockSkew += ms;
    ConvTick();
}

static bool PokeByte(uintptr_t at, uint8_t value, uint8_t* old)
{
    DWORD prot = 0;
    if (!VirtualProtect((void*)at, 1, PAGE_READWRITE, &prot)) return false;
    *old = *(uint8_t*)at;
    *(uint8_t*)at = value;
    VirtualProtect((void*)at, 1, prot, &prot);
    return true;
}

static void RunLineLookupChecks()
{
    Log("self-test part 1b: the routines for one exact line, in the real game program file");
    const bool ok = ResolveLineApi();
    Check(ok, "finds the game's routines for showing one exact line, each from a pattern that matches exactly once");
    if (!ok) return;
    if (g_timestamp == layout::kBuild20500)
        Check(g_line.fnCtor == g_base + 0x5F1400 && g_line.fnAssign == g_base + 0x464550 && g_line.fnShow == g_base + 0x5F2920 &&
              g_line.fnStop == g_base + 0x5F5570 && g_line.fnRelFace == g_base + 0x3DB480 && g_line.fnRelText == g_base + 0x3E6F50 &&
              g_line.fnRelSource == g_base + 0x555FA0 && g_line.mgrGlobal == g_base + 0x72451C0 && g_line.offA == 0x20 && g_line.offB == 0x1228 &&
              g_line.fnPush == g_base + 0x287FA90,
              "they are the routines and the manager location that were read by hand for build 2.05.00");
    else if (g_timestamp == layout::kBuild26776744)
        Check(g_line.fnCtor == g_base + 0x5F1740 && g_line.fnAssign == g_base + 0x464960 && g_line.fnShow == g_base + 0x5F2C60 &&
              g_line.fnStop == g_base + 0x5F58B0 && g_line.fnRelFace == g_base + 0x3DB890 && g_line.fnRelText == g_base + 0x3E7360 &&
              g_line.fnRelSource == g_base + 0x5563B0 && g_line.mgrGlobal == g_base + 0x724B350 && g_line.offA == 0x20 && g_line.offB == 0x1228 &&
              g_line.fnPush == g_base + 0x28821F0,
              "they are the routines and the manager location read from the game's instructions for Steam build 26776744 (re\\inv\\port\\handread.py)");
    else if (g_timestamp == layout::kBuild26949954)
        Check(g_line.fnCtor == g_base + 0x625340 && g_line.fnAssign == g_base + 0x474C40 && g_line.fnShow == g_base + 0x626860 &&
              g_line.fnStop == g_base + 0x6295C0 && g_line.fnRelFace == g_base + 0x3E6C00 && g_line.fnRelText == g_base + 0x3F20C0 &&
              g_line.fnRelSource == g_base + 0x587F30 && g_line.mgrGlobal == g_base + 0x73F0D50 && g_line.offA == 0x20 && g_line.offB == 0x1228 &&
              g_line.fnPush == g_base + 0x29A4950,
              "they are the routines and the manager location read from the game's instructions for 2.06, Steam build 26949954 "
              "(re\\inv\\port\\handread-26949954.txt)");
    else if (g_timestamp == layout::kBuild27031466)
        Check(g_line.fnCtor == g_base + 0x625340 && g_line.fnAssign == g_base + 0x474C40 && g_line.fnShow == g_base + 0x626860 &&
              g_line.fnStop == g_base + 0x6295C0 && g_line.fnRelFace == g_base + 0x3E6C00 && g_line.fnRelText == g_base + 0x3F20C0 &&
              g_line.fnRelSource == g_base + 0x587F30 && g_line.mgrGlobal == g_base + 0x73F0CD0 && g_line.offA == 0x20 && g_line.offB == 0x1228 &&
              g_line.fnPush == g_base + 0x29A4840,
              "they are the routines and the manager location read from the game's instructions for 2.0.6.01, Steam build 27031466 "
              "(re\\inv\\port\\handread-27031466.txt)");
    else if (TestedWithoutClassNames())
        Check(g_line.fnCtor == ExpectedAddress(0x63C7B0, 0x63C9E0) && g_line.fnAssign == ExpectedAddress(0x488C60, 0x488E50) && g_line.fnShow == ExpectedAddress(0x63DD50, 0x63DF80) &&
              g_line.fnStop == ExpectedAddress(0x640AE0, 0x640D10) && g_line.fnRelFace == ExpectedAddress(0x3ED660, 0x3ED840) && g_line.fnRelText == ExpectedAddress(0x3F8E10, 0x3F8FF0) &&
              g_line.fnRelSource == ExpectedAddress(0x59E550, 0x59E750) && g_line.mgrGlobal == ExpectedAddress(0x70A64F0, 0x70AA5B0) && g_line.offA == 0x20 && g_line.offB == 0x1228 &&
              g_line.fnPush == ExpectedAddress(0x29C5B40, 0x29C8390) && g_line.vtMgr == ExpectedAddress(0x5B72298, 0x5B75318),
              "exact-line routines, audio, dialogue manager and hub match this build");
    Check(DialogManager() == 0, "with the game not running there is no dialogue manager, so nothing would be sent");
    Check(g_line.ownRange && !g_line.rangeWhy[0],
          "0.7.12: the record check passes - record +0x50 goes into the start check's question, is used as the squared range there while below "
          "the largest float, is written back before the copy, and is what the per-frame check ends a line by (RANGE.md patterns, once each)");
    if (g_timestamp == layout::kBuild20500)
        Check(g_line.rangeRuleAt == g_base + 0x5F1E54 && g_line.rangeCutAt == g_base + 0x5F794E,
              "the start check's rule and the per-frame cut are where they were read by hand (image+0x5F1E54, +0x5F794E)");
    else if (g_timestamp == layout::kBuild26776744)
        Check(g_line.rangeRuleAt == g_base + 0x5F2194 && g_line.rangeCutAt == g_base + 0x5F7C8E,
              "the start check's rule and the per-frame cut are where they were read for Steam build 26776744 (image+0x5F2194, +0x5F7C8E)");
    else if (g_timestamp == layout::kBuild26949954 || g_timestamp == layout::kBuild27031466)
        Check(g_line.rangeRuleAt == g_base + 0x625D9D && g_line.rangeCutAt == g_base + 0x62BA4E,
              "the start check's rule and the per-frame cut are where they were read for 2.06 / 2.0.6.01 (image+0x625D9D, +0x62BA4E)");
    else if (TestedWithoutClassNames())
        Check(g_line.rangeRuleAt == ExpectedAddress(0x63D272, 0x63D4A2) && g_line.rangeCutAt == ExpectedAddress(0x642F8E, 0x6431BE),
              "both hearing range tests match the game code for this build");
    {
        // a program whose record routine leaves something else in +0x50, or whose start check reads another place: exact lines
        // stay on, our lines go with the game's own range (as before 0.7.12), and the reason is kept for the log
        const Section* code = nullptr;
        for (const Section& s : g_sections)
            if (g_line.fnShow >= s.va && g_line.fnShow < s.va + s.size) code = &s;
        uintptr_t ctorAt = 0, ruleAt = 0;
        if (code) CountAlternatives(*code, layout::kPatCtorRange, &ctorAt);
        if (code) CountAlternatives(*code, layout::kPatRangeRule, &ruleAt);
        uint8_t was = 0, dummy = 0;
        bool a = false, b = false;
        std::string whyA, whyB;
        if (ctorAt && PokeByte(ctorAt + 7, 0x7E, &was))       // the default becomes 8.5e37, not the largest float
        {
            a = ResolveLineApi() && g_line.ready && !g_line.ownRange;
            whyA = g_line.rangeWhy;
            PokeByte(ctorAt + 7, was, &dummy);
        }
        if (ruleAt && PokeByte(ruleAt + 3, 0x3C, &was))        // the start check reads the question's +0x3C
        {
            b = ResolveLineApi() && g_line.ready && !g_line.ownRange;
            whyB = g_line.rangeWhy;
            PokeByte(ruleAt + 3, was, &dummy);
        }
        Check(a && b && whyA.find("largest float") != std::string::npos && whyB.find("found 0 times") != std::string::npos,
              ("a program whose record routine leaves another default in +0x50, or whose start check reads another place, keeps exact lines on "
               "but not the own range ('" + whyA + "'; '" + whyB + "')").c_str());
        Check(ResolveLineApi() && g_line.ownRange, "with the program restored, the record check passes again");
    }

    // A game update that changes these routines must switch exact lines off, not guess.
    const LineApi good = g_line;
    uint8_t old = 0;
    const uintptr_t kindDefault = good.fnCtor + 0x159 + 6;        // the 0x6D in "kind = 0x6D" inside the record routine
    if (PokeByte(kindDefault, 0x6E, &old))
    {
        const bool refused = !ResolveLineApi() && strstr(g_line.problem, "differently") != nullptr;
        uint8_t dummy;
        PokeByte(kindDefault, old, &dummy);
        Check(refused && !g_line.ready, "a program whose subtitle record looks different is refused (exact lines off, reason given)");
    }
    else Check(false, "could prepare the changed-program check");
    uintptr_t showSite = 0;
    {
        const Section* code = nullptr;
        for (const Section& s : g_sections)
            if (good.fnShow >= s.va && good.fnShow < s.va + s.size) code = &s;
        if (code) CountAlternatives(*code, layout::kPatLineShow, &showSite);
    }
    if (showSite && PokeByte(showSite + 11, 0x46, &old))
    {
        const bool refused = !ResolveLineApi();
        uint8_t dummy;
        PokeByte(showSite + 11, old, &dummy);
        Check(refused && !g_line.ready, "a program in which the show routine is called differently is refused");
    }
    else Check(false, "could prepare the second changed-program check");
    Check(ResolveLineApi() && g_line.fnShow == good.fnShow, "with the program restored, the lookup succeeds again");
}

static const char* const kTestConversations =
    "{\n \"contract\": 1,\n \"conversations\": [\n"
    "  {\"id\": \"c_one\", \"name\": \"Kliff & Oongka \\u2013 Myurdin\\u2019s whereabouts\", \"enabled\": true, \"notes\": \"a \\\"note\\\"\",\n"
    "   \"steps\": [\n"
    "    {\"speaker\": \"Oongka\", \"lineKey\": \"fullplatearmortroll_0110_player_00007\", \"voice\": \"unique_oongka\", \"text\": \"Where is he?\", \"pauseBeforeMs\": 500, \"durationMs\": 1736},\n"
    "    {\"speaker\": \"Kliff\", \"lineKey\": \"aidialogstringinfo_glance_44842\", \"voice\": \"unique_kliff\", \"text\": \"Hm.\\nNot here.\", \"pauseBeforeMs\": 300, \"durationMs\": 1370},\n"
    "    {\"speaker\": \"controlled\", \"lineKey\": \"node_crim_tashkalp_1600_player_00010\", \"voice\": \"unique_oongka\", \"text\": \"Caf\\u00e9 \\ud83d\\ude00\", \"pauseBeforeMs\": 300, \"durationMs\": 0}\n"
    "   ],\n"
    "   \"trigger\": {\"kind\": \"manual\"}, \"conditions\": {\"speakersPresent\": [\"Kliff\", \"Oongka\"], \"cooldownMinutes\": 10, \"chancePercent\": 100}},\n"
    "  {\"id\": \"c_two\", \"name\": \"Needs Damiane\", \"enabled\": true, \"steps\": [\n"
    "    {\"speaker\": \"Kliff\", \"lineKey\": \"k1\", \"voice\": \"unique_kliff\", \"text\": \"One.\", \"pauseBeforeMs\": 0, \"durationMs\": 1000}],\n"
    "   \"conditions\": {\"speakersPresent\": [\"Damian\"]}},\n"
    "  {\"id\": \"c_three\", \"name\": \"Empty\", \"steps\": []},\n"
    "  {\"name\": \"no id - skipped\", \"steps\": []}\n"
    " ]\n}\n";

static const char* KindNameOf(uint32_t key)
{
    for (const BarkType& t : kBarkTypes)
        if (t.key == key) return t.name;
    return "";
}

static void RunLineChecks(uintptr_t vtMgr)
{
    Log("self-test part 3b: one exact line, with stand-ins for the game's routines");
    const Game real = g;
    const LineApi realLine = g_line;
    mock::Build();
    g.worldGlobal = (uintptr_t)&mock::worldSlot;
    g.fnShow = (uintptr_t)&mock::FakeShow;
    g.ready = true;
    mockline::Install(vtMgr);
    InterlockedExchange(&g_lineLook, 0);
    g_testDirect = true;
    g_testNoDebounce = true;
    RefreshSpeakers();
    std::vector<Speaker> sp;
    {
        Guard lk(g_lock);
        sp = g_speakers;
    }
    Check(sp.size() == 3, "the three speakers of the stand-in world are there");
    if (sp.size() != 3)
    {
        g = real;
        g_line = realLine;
        return;
    }
    char why[200] = {};

    // ---- the JSON reader
    {
        JVal v;
        const bool ok = JsonParse("{\"a\":[1,-2.5e1,true,false,null,{\"b\":\"x\\\"y\\\\z\\n\\u00e9\\ud83d\\ude00\"}],\"c\":{}}", v);
        const JVal* a = ok ? v.Get("a") : nullptr;
        Check(ok && a && a->a.size() == 6 && a->a[1].n == -25.0 && a->a[2].b && a->a[4].type == JVal::TNull &&
              a->a[5].Str("b") == "x\"y\\z\n\xC3\xA9\xF0\x9F\x98\x80" && v.Get("c") && v.Get("c")->type == JVal::TObj,
              "the file reader understands nested lists, numbers, and text with quotes, line breaks and non-English characters");
        std::string deep(60, '[');
        Check(!JsonParse("{\"a\":1,}", v) && !JsonParse("{\"a\":\"unfinished", v) && !JsonParse("{\"a\":\"bad \\q\"}", v) &&
              !JsonParse("[1] trailing", v) && !JsonParse(deep, v) && !JsonParse("", v) && !JsonParse("{\"a\":\"\\ud83d\"}", v),
              "damaged files are refused as a whole instead of being half read");
    }

    // ---- reading conversations
    {
        std::vector<Conversation> localized;
        const char* fixture = R"({"contract":2,"conversations":[{"id":"c_caption","name":"Caption","steps":[{"lineKey":"u_test","voice":"cdb_kliff","speaker":"Kliff","text":"Default","texts":{"jpn":"\u6708","spa-mx":"Luna","ara":""}}]}]})";
        bool ok = ParseConversations(fixture, localized, why, sizeof(why)) && localized.size() == 1 && localized[0].steps.size() == 1;
        if (ok)
        {
            const auto& s = localized[0].steps[0];
            for (int i = 0; i < kCaptionCount; ++i)
            {
                const std::string code = kCaptions[i].code;
                ok = ok && s.Caption(i) == (code == "jpn" ? "\xe6\x9c\x88" : code == "spa-mx" ? "Luna" : "Default");
            }
        }
        Check(ok, "subtitle choices select a localized caption or fall back to the pack default");
    }
    std::vector<Conversation> convs;
    const bool parsed = ParseConversations(kTestConversations, convs, why, sizeof(why));
    Check(parsed && convs.size() == 3, "reads the web tool's conversations; one without an id is left out");
    if (!parsed || convs.size() != 3)
    {
        g = real;
        g_line = realLine;
        return;
    }
    Check(convs[0].name == "Kliff & Oongka \xE2\x80\x93 Myurdin\xE2\x80\x99s whereabouts" && convs[0].steps.size() == 3 &&
          convs[0].steps[0].speaker == "Oongka" && convs[0].steps[0].voice == "unique_oongka" && convs[0].steps[0].pauseMs == 500 &&
          convs[0].steps[0].durMs == 1736 && convs[0].steps[1].text == "Hm.\nNot here.",
          "names, speakers, voices, texts and timings arrive as written");
    Check(convs[0].need.size() == 3 && convs[1].need.size() == 2 && convs[1].need[1] == "Damian",
          "who must be present is worked out from the speakers of the lines plus the listed ones");
    std::vector<Conversation> none;
    Check(!ParseConversations("{\"contract\":3,\"conversations\":[]}", none, why, sizeof(why)) && strstr(why, "version 3") &&
          !ParseConversations("not json", none, why, sizeof(why)),
          "a file of another version or a damaged one is refused with a reason");

    // ---- one line
    const Speaker& oongka = sp[0];
    const Speaker& kliff = sp[1];
    int r = SayExact(oongka.key, oongka.actor, "Oongka", "unique_oongka", "fullplatearmortroll_0110_player_00007", "Where is he?", 1736, why, sizeof(why));
    Check(r == 100 && mockline::shown.size() == 1, "saying one exact line calls the game's show routine once and returns the game's number for the line");
    if (mockline::shown.size() == 1)
    {
        const mockline::Shown& s = mockline::shown[0];
        Check(s.manager == (uintptr_t)mockline::manager && mockline::ActorIndex(s.actor) == 1, "it goes to the dialogue manager, for Oongka's character");
        Check(s.voiceFile == "unique_oongka_fullplatearmortroll_0110_player_00007" && s.text == "Where is he?",
              "the voice file is named <voice>_<line key> the way the game names them, and the subtitle is the line's text");
        Check(s.style == 0 && s.kind == 0x2A && s.scripted == 1 && s.hasText == 1 && s.key58 == 0,
              "it is presented the way the game presents its own scripted remarks (which never outrank story dialogue)");
        Check(s.seconds > 2.0f && s.seconds < 2.1f, "the subtitle stays for the length of the recording plus a moment");
        Check(s.range == 6400.0f && s.hearing == 1,
              "0.7.12: it carries its own hearing range, 80 m by default, squared as the game keeps it (6400 in record +0x50; the game's hearing check on)");
    }
    Check(mockline::liveBlocks == 0 && mockline::relFace == 1 && mockline::relSource == 1, "everything the record held is released afterwards, as the game's own routines do");

    mockline::refuse = true;
    r = SayExact(kliff.key, kliff.actor, "Kliff", "unique_kliff", "k1", "One.", 1000, why, sizeof(why));
    Check(r == kLineRefused && mockline::liveBlocks == 0, "when the game refuses a line, that is reported and nothing is left behind");
    mockline::refuse = false;
    mockline::crash = true;
    r = SayExact(kliff.key, kliff.actor, "Kliff", "unique_kliff", "k1", "One.", 1000, why, sizeof(why));
    Check(r == kLineFailed && strstr(why, "failed"), "a fault inside the game's routine is caught and reported instead of taking the game down");
    mockline::crash = false;
    mockline::Reset();

    size_t before = mockline::shown.size();
    Check(SayExact(kliff.key, kliff.actor, "Kliff", "unique kliff", "k1", "x", 0, why, sizeof(why)) == kLineNotSent &&
          SayExact(kliff.key, kliff.actor, "Kliff", "unique_kliff", "..\\k1", "x", 0, why, sizeof(why)) == kLineNotSent &&
          SayExact(kliff.key, kliff.actor, "Kliff", "", "k1", "x", 0, why, sizeof(why)) == kLineNotSent && mockline::shown.size() == before,
          "a voice or line name with anything but letters, digits, _ and - is never handed to the game");
    Check(SayExact(kliff.key + 77, kliff.actor, "Kliff", "unique_kliff", "k1", "x", 0, why, sizeof(why)) == kLineNotSent && strstr(why, "no longer"),
          "nothing is sent for a character that is not in the world");
    const uint64_t keepEffect = mock::comps[2][layout::kCompEffect / 8];
    mock::comps[2][layout::kCompEffect / 8] = 0;
    Check(SayExact(kliff.key, kliff.actor, "Kliff", "unique_kliff", "k1", "x", 0, why, sizeof(why)) == kLineNotSent && strstr(why, "set up"),
          "nothing is sent for a character that lacks a part the game's routine would read");
    mock::comps[2][layout::kCompEffect / 8] = keepEffect;
    mockline::manager[0] = g.vtAiComp;   // some other class
    Check(SayExact(kliff.key, kliff.actor, "Kliff", "unique_kliff", "k1", "x", 0, why, sizeof(why)) == kLineNotSent && strstr(why, "manager"),
          "nothing is sent when the object at the manager's place is not the dialogue manager");
    mockline::manager[0] = vtMgr;
    mockline::global = 0;
    Check(SayExact(kliff.key, kliff.actor, "Kliff", "unique_kliff", "k1", "x", 0, why, sizeof(why)) == kLineNotSent,
          "nothing is sent while the game has no dialogue manager (menus, loading)");
    mockline::global = (uint64_t)mockline::holderA;
    Check(mockline::shown.size() == before && mockline::ctors == 0, "in all of those cases the game's routines were not called at all");
    r = SayExact(kliff.key, kliff.actor, "Kliff", "unique_kliff", "k1", "", 0, why, sizeof(why));
    Check(r > 0 && mockline::shown.back().text == " " && mockline::shown.back().seconds >= 1.5f, "a line without text is still said, with an empty subtitle");
    {
        const size_t pushedBefore = mockline::pushed.size();
        SayExact(kliff.key, kliff.actor, "Kliff", "unique_kliff", "k1", "One.", 1000, why, sizeof(why));
        Check(mockline::pushed.size() == pushedBefore, "for a game recording nothing extra is told to the sound engine");
        r = SayExact(kliff.key, kliff.actor, "Kliff", "cdb_own", "rec_0001", "My own line.", 2500, why, sizeof(why), 1);
        Check(r > 0 && mockline::pushed.size() == pushedBefore + 1 && mockline::pushed.back().first == "cdb_own_rec_0001" && mockline::pushed.back().second == 1 &&
              mockline::shown.back().announced == pushedBefore + 1 && mockline::shown.back().voiceFile == "cdb_own_rec_0001" && mockline::liveBlocks == 0,
              "for an own recording the file is announced to the sound engine as uncompressed before the line is shown, and nothing is left behind");
        g_line.fnPush = 0;
        Check(SayExact(kliff.key, kliff.actor, "Kliff", "cdb_own", "rec_0001", "My own line.", 2500, why, sizeof(why), 1) == kLineNotSent && strstr(why, "sound format"),
              "where the game version does not allow that, an own recording is not sent at all (rather than played as noise)");
        g_line.fnPush = (uintptr_t)&mockline::Push;
        {
            const size_t shownBefore = mockline::shown.size(), pushedNow = mockline::pushed.size();
            mockline::oddRecord = true;
            const int odd = SayExact(kliff.key, kliff.actor, "Kliff", "cdb_own", "rec_0001", "My own line.", 2500, why, sizeof(why), 1);
            const int plain = SayExact(kliff.key, kliff.actor, "Kliff", "unique_kliff", "k1", "One.", 1000, why, sizeof(why));
            mockline::oddRecord = false;
            Check(odd == kLineNotSent && plain > 0 && mockline::shown.size() == shownBefore + 1 && mockline::pushed.size() == pushedNow && mockline::liveBlocks == 0,
                  "if a game version builds its record differently, own recordings are held back and game recordings still play; nothing is left behind");
        }
    }
    InterlockedExchange(&g_lineLook, 1);
    SayExact(kliff.key, kliff.actor, "Kliff", "unique_kliff", "k1", "One.", 1000, why, sizeof(why));
    Check(mockline::shown.back().style == 4 && mockline::shown.back().kind == 0x28 && mockline::shown.back().scripted == 0,
          "the second look from Settings presents the line as background chatter");
    Check(mockline::shown.back().range == 6400.0f, "0.7.12: it carries the same own hearing range (80 m) - every look does");
    InterlockedExchange(&g_lineLook, 0);
    {
        // 0.7.12: the setting reaches the record at once, kept within 10 to 200 m; where the record check did not pass, the record
        // keeps the game's largest float (= the game's own range for the kind, as before)
        auto said = [&](float* range) {
            const int id = SayExact(kliff.key, kliff.actor, "Kliff", "unique_kliff", "k1", "One.", 1000, why, sizeof(why));
            *range = mockline::shown.empty() ? 0.0f : mockline::shown.back().range;
            return id > 0;
        };
        float r50 = 0, r10 = 0, r200 = 0, rOff = 0;
        const bool set50 = SetSettingByName("hearingRangeMeters", 50, false, false);
        const bool s50 = said(&r50);
        SetSettingByName("hearingRangeMeters", 3, false, false);
        const bool s10 = said(&r10);
        SetSettingByName("hearingRangeMeters", 999, false, false);
        const bool s200 = said(&r200);
        g_line.ownRange = false;
        const bool sOff = said(&rOff);
        g_line.ownRange = true;
        {
            Guard lk(g_lock);
            g_player = PlayerSettings();
            EffectiveSettings();
        }
        Check(set50 && s50 && s10 && s200 && sOff && r50 == 2500.0f && r10 == 100.0f && r200 == 40000.0f && rOff >= 3.0e38f && OwnHearRangeM() == 80.0f,
              "the setting 'hearingRangeMeters' reaches the next line's record at once (50 m -> 2500), kept within 10 m (3 asked) and 200 m (999 asked); "
              "without the record check the record keeps the game's largest float (its own 10 m for the kind)");
    }

    // ---- a conversation
    Log("self-test part 3c: playing a conversation");
    mockline::Reset();
    {
        Guard lk(g_lock);
        g_convs = convs;
        g_play = Playback();
        g_stopLineId = 0;
    }
    g_clockSkew = 0;
    char msg[200] = {};
    Check(ConvStart("c_one", msg, sizeof(msg)) && !strncmp(msg, "Playing", 7), "a conversation starts when everyone it needs is present");
    ConvTick();
    Check(mockline::shown.empty(), "the first line waits for its pause");
    g_clockSkew += 520;
    ConvTick();
    Check(mockline::shown.size() == 1 && mockline::ActorIndex(mockline::shown[0].actor) == 1 &&
          mockline::shown[0].voiceFile == "unique_oongka_fullplatearmortroll_0110_player_00007",
          "after the pause the first line is said by its speaker (Oongka)");
    Adv(1736);
    {
        Guard lk(g_lock);
        Check(mockline::shown.size() == 1 && g_play.following && mockline::listUsed[0],
              "the next line waits while the game still has the line before in its list (the recording plus 0.3 s, on the game's own count)");
    }
    Adv(320);
    Check(mockline::shown.size() == 1, "when the game has taken it off its list, the plugin looks once more a moment later before believing it");
    Adv(100);
    Check(mockline::shown.size() == 1, "then the second line's own pause (0.3 s) begins");
    Adv(300);
    Check(mockline::shown.size() == 2 && mockline::ActorIndex(mockline::shown[1].actor) == 2 && mockline::shown[1].text == "Hm.\nNot here.",
          "then the second line is said by Kliff");
    {
        Guard lk(g_lock);
        Check(g_play.active && g_play.step == 2 && strstr(g_status, "line 2 of 3"), "the menu shows how far the conversation is");
    }
    Adv(1700);
    Adv(100);
    Adv(300);
    Check(mockline::shown.size() == 3 && mockline::ActorIndex(mockline::shown[2].actor) == 1 && mockline::shown[2].text == "Caf\xC3\xA9 \xF0\x9F\x98\x80",
          "'the character you play' resolves to the character being played; non-English text arrives intact");
    {
        Guard lk(g_lock);
        Check(g_play.active && g_play.following && strstr(g_status, "line 3 of 3"), "while the game says the last line the dialogue is still playing");
    }
    Adv(1700);
    Adv(100);
    {
        Guard lk(g_lock);
        Check(!g_play.active && !strncmp(g_status, "Finished", 8), "once the game is done with the last line the conversation is finished");
    }
    Adv(60000);
    Check(mockline::shown.size() == 3 && mockline::stops == 0, "nothing more is said afterwards, and nothing was cut off");

    // the game refuses for a while, then allows
    mockline::Reset();
    ConvStart("c_one", msg, sizeof(msg));
    mockline::refuse = true;
    g_clockSkew += 520;
    ConvTick();
    {
        Guard lk(g_lock);
        Check(mockline::shown.size() == 1 && g_play.active && g_play.step == 0 && !strncmp(g_status, "Waiting", 7),
              "when the game refuses a line the conversation waits instead of skipping ahead");
    }
    g_clockSkew += 200;
    ConvTick();
    Check(mockline::shown.size() == 1, "it does not pester the game: the next try comes 0.4 s later");
    g_clockSkew += 250;
    mockline::refuse = false;
    ConvTick();
    {
        Guard lk(g_lock);
        Check(mockline::shown.size() == 2 && g_play.step == 1, "once the game allows it, the same line is said and the conversation goes on");
    }
    // the game keeps refusing (0.7.11: 10 seconds by hand; 6 before)
    mockline::refuse = true;
    bool stillAt9 = false;
    for (int i = 0; i < 40; ++i)
    {
        g_clockSkew += 450;
        ConvTick();
        if (i == 19)
        {
            Guard lk(g_lock);
            stillAt9 = g_play.active && g_play.refusing;
        }
    }
    {
        Guard lk(g_lock);
        Check(stillAt9 && !g_play.active && !strncmp(g_status, "Stopped", 7) && strstr(g_status, "would not let") && strstr(g_status, "for 10 seconds"),
              "if the game keeps refusing, a conversation started by hand still tries after 9 s, and after 10 seconds gives way to the game and stops, "
              "the menu's status line saying why");
    }
    const size_t tries = mockline::shown.size();
    g_clockSkew += 5000;
    ConvTick();
    Check(mockline::shown.size() == tries && tries < 32, "and it does not try again by itself");
    mockline::refuse = false;

    // stopping, and starting another one while one plays
    mockline::Reset();
    ConvStart("c_one", msg, sizeof(msg));
    g_clockSkew += 520;
    ConvTick();
    Check(ConvStop("") && mockline::stops == 1 && mockline::lastStop == 100, "stopping a conversation cuts the line that is being said");
    g_clockSkew += 10000;
    ConvTick();
    Check(mockline::shown.size() == 1 && !ConvStop(""), "after stopping, no further line is said; stopping again does nothing");
    mockline::Reset();
    ConvStart("c_one", msg, sizeof(msg));
    g_clockSkew += 520;
    ConvTick();
    Check(ConvStart("c_two", msg, sizeof(msg)), "another conversation can be started while one is playing");
    ConvTick();
    Check(mockline::stops == 1 && mockline::shown.size() == 2 && mockline::shown[1].voiceFile == "unique_kliff_k1",
          "the running line is cut and the new conversation starts with its own first line");
    Adv(1300);
    Adv(100);
    {
        Guard lk(g_lock);
        Check(!g_play.active && !strncmp(g_status, "Said", 4), "a conversation of one line reports that it was said once the game is done with it");
    }

    // people missing
    mock::Remove(104);   // Damiane leaves the world
    RefreshSpeakers();
    Check(!ConvStart("c_two", msg, sizeof(msg)) && !strcmp(msg, "'Needs Damiane' needs Damiane here"), "a conversation that needs someone who is not here does not start, and says who");
    Check(!ConvStart("c_three", msg, sizeof(msg)) && strstr(msg, "no lines"), "a conversation without lines does not start");
    Check(!ConvStart("c_nope", msg, sizeof(msg)) && strstr(msg, "No dialogue"), "an unknown conversation is refused");
    mockline::Reset();
    ConvStart("c_one", msg, sizeof(msg));
    g_clockSkew += 520;
    ConvTick();
    mock::Remove(102);   // Kliff leaves mid-conversation
    Adv(2056);
    Adv(100);
    Adv(300);
    {
        Guard lk(g_lock);
        Check(mockline::shown.size() == 1 && !g_play.active && strstr(g_status, "Kliff is no longer in the world"),
              "if a speaker leaves in the middle, the conversation stops and says why");
    }
    mock::Build();
    RefreshSpeakers();

    // not available / no way to the game's thread
    g_line.ready = false;
    strcpy_s(g_line.problem, "test reason");
    Check(!ConvStart("c_one", msg, sizeof(msg)) && strstr(msg, "Exact lines are off: test reason"), "with exact lines off, conversations refuse to start and say why");
    g_line.ready = true;
    g_testDirect = false;
    Check(!ConvStart("c_one", msg, sizeof(msg)) && strstr(msg, "Cannot reach"), "in game, a conversation never starts unless the game's own thread can carry out its lines");
    g_testDirect = true;

    // ---- the menu
    Log("self-test part 3d: the menu's lists");
    mockline::Reset();
    g_scale = 1.0f;
    const Layout L = LayoutFor(Px(kDefaultW), Px(kDefaultH));
    {
        Guard lk(g_lock);
        g_menuRect = RECT{200, 100, 200 + L.w, 100 + L.h};
        g_play = Playback();
        g_tab = TabKinds;
        g_tabChosen = false;
        g_sel = g_top = 0;
        g_cf = ConvFilter();
        g_kf.clear();
        g_openIds.clear();
        memset(g_savedSel, 0, sizeof(g_savedSel));
        memset(g_savedTop, 0, sizeof(g_savedTop));
    }
    g_open = true;
    OnKey(VK_TAB);
    Check(g_tab == TabNow, "Tab moves to the next list");
    OnKey(VK_TAB, true);
    Check(g_tab == TabKinds, "Shift+Tab moves back");
    OnKey(VK_TAB);
    OnKey(VK_TAB);
    OnKey(VK_TAB);
    OnKey(VK_TAB);
    Check(g_tab == TabConvs && g_sel == 0, "and round, through Memory and Settings, to Conversations");
    OnKey(VK_DOWN);
    Check(g_sel == 1, "Down selects the second conversation");
    OnKey(VK_UP);
    OnKey(VK_SPACE);
    {
        Guard lk(g_lock);
        Check(g_play.active && g_play.conv.id == "c_one" && g_play.how == HowHand, "Space plays the selected conversation, by hand");
    }
    const int serialBeforeRepeat = g_play.serial;
    OnKeyDown(VK_SPACE, 0, true);
    OnKeyDown(VK_SPACE, 0, true);
    Check(g_play.active && g_play.serial == serialBeforeRepeat, "holding Space cannot toggle the same dialogue off and back on");
    g_clockSkew += 520;
    ConvTick();
    OnKey(VK_SPACE);
    {
        Guard lk(g_lock);
        Check(!g_play.active && mockline::stops == 1 && mockline::shown.size() == 1, "Space on the conversation that is playing stops it");
        Check(!g_mem.plays.empty() && g_mem.plays[0].id == "c_one" && g_mem.plays[0].how == HowHand && g_mem.plays[0].result == PlayStopped,
              "that play is noted: by hand, stopped");
    }
    // details: Right opens, Left closes, Enter toggles
    OnKey(VK_RIGHT);
    {
        Guard lk(g_lock);
        Check(HasId(g_openIds, "c_one") && g_lines.size() > 10 && g_lines[1].kind == LButtons && g_lines[1].id == "c_one",
              "Right opens the selected conversation's details: its buttons and lines follow under it");
        bool lines = false, start = false, plays = false, debug = false;
        for (const ConvLine& l : g_lines)
        {
            lines = lines || (l.kind == LText && l.a == "Oongka: Where is he?");
            start = start || (l.kind == LText && l.a.find("Only by hand") == 0);
            plays = plays || (l.kind == LPlay && l.b == "by hand - stopped");
            debug = debug || (l.kind == LDebug && l.a.find("id c_one") != std::string::npos);
        }
        Check(lines && start && plays, "the details say how it starts in plain words, list its lines, and show its latest plays (by hand, stopped)");
        Check(debug, "its internal id only appears on a line marked as being for the web tool");
    }
    OnKey(VK_DOWN);
    OnKey(VK_DOWN);
    OnKey(VK_DOWN);
    {
        Guard lk(g_lock);
        Check(g_sel == 3 && g_lines[g_sel].sub == 2, "Down walks through the detail lines");
    }
    OnKey(VK_LEFT);
    {
        Guard lk(g_lock);
        Check(!HasId(g_openIds, "c_one") && g_sel == 0 && g_lines[0].kind == LEntry, "Left on a detail line closes the details and goes back to the conversation");
    }
    OnKey(VK_RETURN);
    {
        Guard lk(g_lock);
        Check(HasId(g_openIds, "c_one"), "Enter opens them");
    }
    OnKey(VK_RETURN);
    {
        Guard lk(g_lock);
        Check(!HasId(g_openIds, "c_one"), "and Enter closes them again");
    }
    // the mouse: a click on a row opens it, its buttons act
    MovePointerTo(POINT{200 + L.w / 2, 100 + L.listY + L.rowH / 2});
    OnClick();
    int buttonsRow;
    {
        Guard lk(g_lock);
        Check(HasId(g_openIds, "c_one"), "a click on a conversation opens its details");
        buttonsRow = 1 - g_top;
    }
    {
        RECT b;
        {
            Guard lk(g_lock);
            b = ButtonRect(L, g_lines[1], buttonsRow, 0);
        }
        MovePointerTo(POINT{200 + (b.left + b.right) / 2, 100 + (b.top + b.bottom) / 2});
        Check(g_hoverZone == ZoneRow && g_hoverSub == 0, "the pointer over the 'Play now' button finds it");
        OnClick();
        Guard lk(g_lock);
        Check(g_play.active && g_play.conv.id == "c_one", "a click on 'Play now' plays it");
    }
    OnKey(VK_BACK);
    {
        Guard lk(g_lock);
        Check(!g_play.active, "Backspace stops whatever is playing");
    }
    {
        RECT b;
        {
            Guard lk(g_lock);
            b = ButtonRect(L, g_lines[1], buttonsRow, 2);
        }
        MovePointerTo(POINT{200 + (b.left + b.right) / 2, 100 + (b.top + b.bottom) / 2});
        OnClick();
        Guard lk(g_lock);
        Check(IsDisabledByPlayer("c_one"), "a click on 'Switch off' switches it off for automatic play");
    }
    OnKey(VK_DELETE);
    {
        Guard lk(g_lock);
        Check(!IsDisabledByPlayer("c_one"), "Delete switches it on again");
        g_openIds.clear();
        g_sel = g_top = 0;
    }
    MovePointerTo(POINT{200 + L.w / 2, 100 + L.listY + 8 * L.rowH + L.rowH / 2});
    OnClick();
    {
        Guard lk(g_lock);
        Check(!g_play.active && g_openIds.empty(), "a click on the empty space below the list does nothing");
    }
    // finding: typing filters, Esc clears
    OnChar(L'd');
    OnChar(L'a');
    OnChar(L'm');
    {
        Guard lk(g_lock);
        Check(g_cf.text == "dam" && g_filterFocus && g_lines.size() == 1 && g_lines[0].id == "c_two", "typing finds conversations by name ('dam' finds 'Needs Damiane')");
    }
    OnKeyDown(VK_BACK, 0);
    {
        Guard lk(g_lock);
        Check(g_cf.text == "da" && g_lines.size() == 1, "Backspace takes the last letter off");
    }
    OnKey(VK_ESCAPE);
    {
        Guard lk(g_lock);
        Check(g_cf.text.empty() && !g_filterFocus && g_lines.size() == 3 && !InterlockedExchange(&g_wantClose, 0), "Esc clears the filter (and does not close the menu)");
    }
    OnKey(VK_F2);
    OnKey(VK_F2);
    {
        Guard lk(g_lock);
        Check(g_cf.show == 2 && g_lines.empty(), "F2 picks what shows: 'switched off' shows none here");
        ActSwitch("c_two");
        RebuildConvLines();
        Check(g_lines.size() == 1 && g_lines[0].id == "c_two", "switching one off makes it show there");
        ActSwitch("c_two");
    }
    OnKey(VK_ESCAPE);
    OnKey(VK_ESCAPE);
    Check(InterlockedExchange(&g_wantClose, 0) == 1, "with nothing to clear, Esc closes the menu");
    g_testNoDebounce = false;
    g_lastActWhat = -1;
    std::string selected;
    {
        Guard lk(g_lock);
        RebuildConvLines();
        selected = g_selId;
    }
    OnKey(VK_RETURN);
    OnKey(VK_RETURN);
    {
        Guard lk(g_lock);
        Check(!selected.empty() && g_openIds == std::vector<std::string>({selected}),
              "Enter arriving twice within a moment counts once (the details open, they do not open and close)");
        g_openIds.clear();
    }
    g_testNoDebounce = true;
    ConvStop("");
    MovePointerTo(POINT{200 + (L.tab[TabKinds].left + L.tab[TabKinds].right) / 2, 100 + (L.tab[TabKinds].top + L.tab[TabKinds].bottom) / 2});
    Check(g_hoverZone == ZoneTab && g_hoverRow == TabKinds, "the pointer over a list's name highlights it");
    OnClick();
    Check(g_tab == TabKinds, "a click on a list's name shows that list");
    const int kindCalls = mock::calls;
    OnKey(VK_RETURN);
    Check(mock::calls == kindCalls + 1, "in the Line kinds list Enter still says a line of the selected kind");
    OnChar(L'b');
    OnChar(L'u');
    OnChar(L'm');
    OnChar(L'p');
    {
        Guard lk(g_lock);
        std::vector<int> vis;
        VisibleKinds(vis);
        const CastBark* list;
        int n;
        CurrentList(&list, &n);
        bool all = !vis.empty();
        for (int i : vis) all = all && Lower(KindName(list[i]) + " " + list[i].sample).find("bump") != std::string::npos;
        Check(all && (int)vis.size() < n, "the Line kinds list can be filtered by typing as well");
    }
    OnKey(VK_RETURN);
    Check(mock::calls == kindCalls + 2 && strstr(mock::lastType ? KindNameOf(mock::lastType) : "", "Bump") != nullptr, "Enter says the first kind that matches");
    OnKey(VK_ESCAPE);
    MovePointerTo(POINT{200 + (L.tab[TabSettings].left + L.tab[TabSettings].right) / 2, 100 + (L.tab[TabSettings].top + L.tab[TabSettings].bottom) / 2});
    OnClick();
    Check(g_tab == TabSettings, "a click on Settings shows the settings");
    for (int i = 0; i < 8; ++i) OnKey(VK_DOWN);   // (0.7.8: one more setting above it)
    OnKey(VK_RETURN);
    Check(g_lineLook == 1 && strstr(g_status, "background chatter"), "Enter on 'How exact lines are shown' changes it");
    OnKey(VK_LEFT);
    Check(g_lineLook == 0, "Left changes it back");
    for (int i = 0; i < 3; ++i) OnKey(VK_DOWN);
    OnKey(VK_LEFT);
    Check(g_captionChoice == kCaptionCount - 1, "subtitle selector wraps left from the pack default");
    OnKey(VK_RIGHT);
    Check(g_captionChoice == 0, "subtitle selector wraps right to the pack default");
    {
        Guard lk(g_lock);
        g_player = PlayerSettings();
    }
    InterlockedExchange(&g_settingsDirty, 0);
    {
        Guard lk(g_lock);
        g_tab = TabKinds;
        g_tabChosen = false;
        g_convs.clear();
        g_play = Playback();
        g_status[0] = 0;
        g_cf = ConvFilter();
        g_kf.clear();
        g_openIds.clear();
        g_mem = Memory();
    }
    g_open = false;
    Check(mockline::liveBlocks == 0, "after all of this nothing the plugin made for the game is left behind");

    g_testDirect = false;
    g_testNoDebounce = false;
    g_clockSkew = 0;
    g = real;
    g_line = realLine;
}

// ---- used by re/selftest.py for the web tool link (call after CDBanter_BridgeTestBegin) ---------

static uintptr_t g_testVtMgr = 0;

extern "C" __declspec(dllexport) int CDBanter_LineTestBegin()
{
    mockline::Install(g_testVtMgr);
    g_testDirect = true;
    g_testNoDebounce = true;
    g_clockSkew = 0;
    InterlockedExchange(&g_lineLook, 0);
    InterlockedExchange(&g_stateDirty, 1);
    return g_testVtMgr ? 1 : 0;
}

extern "C" __declspec(dllexport) int CDBanter_LineTestCount()
{
    return (int)mockline::shown.size();
}

// "<stand-in character number>|<voice file>|<text>|<style>|<kind>" of the line shown last.
extern "C" __declspec(dllexport) int CDBanter_LineTestLast(char* out, int n)
{
    if (mockline::shown.empty() || n <= 0) return 0;
    const mockline::Shown& s = mockline::shown.back();
    // the last field: the sound format the plugin announced for exactly this file just before showing it (0 = none)
    const unsigned fmt = s.announced > 0 && s.announced <= mockline::pushed.size() && s.announcedNew && mockline::pushed[s.announced - 1].first == s.voiceFile
                             ? mockline::pushed[s.announced - 1].second : 0;
    _snprintf_s(out, n, _TRUNCATE, "%d|%s|%s|%u|%u|%u", mockline::ActorIndex(s.actor), s.voiceFile.c_str(), s.text.c_str(), s.style, s.kind, fmt);
    return 1;
}

extern "C" __declspec(dllexport) int CDBanter_LineTestStops()
{
    return mockline::stops;
}

extern "C" __declspec(dllexport) void CDBanter_TestAdvanceClock(int ms)
{
    g_clockSkew += (DWORD)ms;
}
