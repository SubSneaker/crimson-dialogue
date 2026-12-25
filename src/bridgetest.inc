// Offline check of the link to the web tool. Included by selftest.inc; driven by re/selftest.py,
// which uses the web tool's own bridge code on the other side, so both ends are checked against
// each other rather than against a description.
//
// Call order: CDBanter_SelfTest first (it loads the game program file), then these.

// Starts the link in a folder, against the stand-in character list. Returns how many speak
// requests the stand-in game has received so far.
extern "C" __declspec(dllexport) int CDBanter_BridgeTestBegin(const wchar_t* folder)
{
    mock::Build();
    g.worldGlobal = (uintptr_t)&mock::worldSlot;
    g.fnShow = (uintptr_t)&mock::FakeShow;
    g.ready = true;
    if (g_msgHook) UnhookWindowsHookEx(g_msgHook);
    g_msgHook = nullptr;
    g_hookThread = 0;
    g_gameWnd = nullptr;
    BridgeInit(folder);
    RefreshSpeakers();
    BridgeTick(true);
    return mock::calls;
}

// One round: refresh who is present, read a waiting request, carry it out, write the state file.
extern "C" __declspec(dllexport) int CDBanter_BridgeTestTick()
{
    RefreshSpeakers();
    LoadConversations(true);
    BridgeTick(true);
    ConvTick();
    BridgeTick(true);
    return mock::calls;
}

// Which stand-in character received the last request (1 Oongka, 2 Kliff, 4 Damiane, 5 Yann), and its line kind.
extern "C" __declspec(dllexport) int CDBanter_BridgeTestLastSpeaker()
{
    for (int i = 0; i < mock::kActors; ++i)
        if (mock::lastComp == (void*)mock::ai[i]) return i;
    return -1;
}

extern "C" __declspec(dllexport) unsigned CDBanter_BridgeTestLastKind()
{
    return mock::lastType;
}

// How the plugin understood one conversation's rule, as one line of text, for comparing with what the
// web tool meant to say. 0 when the plugin has no such conversation.
extern "C" __declspec(dllexport) int CDBanter_RuleTestDescribe(const char* id, char* out, int n)
{
    Guard lk(g_lock);
    std::vector<const Conversation*> all;
    for (const Conversation& c : g_convs) all.push_back(&c);
    for (const Conversation& c : g_rotations) all.push_back(&c);
    for (const Conversation* pc : all)
    {
        const Conversation& c = *pc;
        if (c.id != id) continue;
        const Rule& r = c.rule;
        auto keys = [](const std::vector<uint32_t>& v) {
            std::string o;
            for (uint32_t k : v) o += (o.empty() ? "" : ",") + std::to_string(k);
            return o;
        };
        auto names = [](const std::vector<std::string>& v) {
            std::string o;
            for (const std::string& k : v) o += (o.empty() ? "" : ",") + k;
            return o;
        };
        // weather kinds and parts of the day by key, in the plugin's own order (src\weather_data.h); a name the plugin did not
        // know shows as "?"; the time window as HH:MM-HH:MM ("bad" when not understood); all empty when unset
        auto kinds = [](uint32_t m) {
            std::string o;
            for (int i = 0; i < kWeatherKindCount; ++i)
                if (m & (1u << i)) o += (o.empty() ? "" : ",") + std::string(kWeatherKinds[i].key);
            if (m & kUnknownKind) o += o.empty() ? "?" : ",?";
            return o;
        };
        auto phases = [](uint8_t m) {
            std::string o;
            for (int i = 0; i < kDayPhaseCount; ++i)
                if (m & (1u << i)) o += (o.empty() ? "" : ",") + std::string(kDayPhases[i].key);
            if (m & kUnknownPhase) o += o.empty() ? "?" : ",?";
            return o;
        };
        // body temperature stages by key, in the plugin's own order (src\temperature_data.h: coldest first); "?" = a name it did not know
        auto temps = [](uint8_t m) {
            std::string o;
            for (int i = 0; i < kTempStageCount; ++i)
                if (m & (1u << i)) o += (o.empty() ? "" : ",") + std::string(kTempStages[i].key);
            if (m & kUnknownTemp) o += o.empty() ? "?" : ",?";
            return o;
        };
        const std::string window = !r.hasTimeWindow ? "" : r.timeBad ? "bad" : ClockText(r.timeFrom) + "-" + WindowEnd(r.timeTo);
        const std::string dayWeather = "|weather=" + kinds(r.trigWeather) + "|phases=" + phases(r.trigPhases) + "|time=" + window + "|phaseIs=" + phases(r.phaseIs) +
                                       "|weatherIs=" + kinds(r.weatherIs) + "|weatherIsNot=" + kinds(r.weatherIsNot) + "|temperature=" + temps(r.trigTemps) +
                                       "|temperatureIs=" + temps(r.tempIs) + "|temperatureIsNot=" + temps(r.tempIsNot) +
                                       "|cutscenes=" + (r.cutsAsked ? names(r.cutscenes) + (r.cutscenes.empty() ? "?" : "") : "") + "|memories=" + names(r.memories) + "|toTheEnd=" + (r.toTheEnd ? "1" : "0") +
                                       "|lastVisioneIs=" + (r.lastVisAsked ? names(r.lastVisIs) + (r.lastVisIs.empty() ? "?" : "") : "") +
                                       "|lastVisioneToEnd=" + (r.lastVisToEnd ? "1" : "0") +
                                       "|duringScenes=" + (r.scenesAsked ? names(r.scenes) + (r.scenes.empty() ? "?" : "") : "");
        char tail[200];
        sprintf_s(tail, "|who=%u|xyzr=%.1f,%.1f,%.1f,%.1f|sec=%d-%d|present=%u|absent=%u|as=%u|combat=%d|chance=%d|repeat=%d,%d,%d|prio=%d|steps=%d", r.whoMask, r.x,
                  r.y, r.z, r.radius, r.minSec, r.maxSec, r.present, r.absent, r.playingAs, r.combat, r.chance, r.repeatMode, r.times, r.cooldownSec, r.priority,
                  (int)c.steps.size());
        const std::string text = std::string(kTrigNames[r.trig]) + "|regions=" + keys(r.regions) + "|knowledge=" + keys(r.knowledge) + "|quests=" + keys(r.quests) +
                                 "|missions=" + keys(r.missions) + "|qDone=" + keys(r.qDone) + "|qNotDone=" + keys(r.qNotDone) + "|qActive=" + keys(r.qActive) +
                                 "|mDone=" + keys(r.mDone) + "|mNotDone=" + keys(r.mNotDone) + "|mActive=" + keys(r.mActive) + "|kKnown=" + keys(r.kKnown) +
                                 "|kUnknown=" + keys(r.kUnknown) + "|in=" + keys(r.inRegions) + "|notIn=" + keys(r.notInRegions) + "|fSet=" + names(r.flagsSet) +
                                 "|fClear=" + names(r.flagsClear) + "|set=" + names(r.setFlags) + "|clear=" + names(r.clearFlags) + "|pack=" + c.pack + "|areas=" + names(r.areas) +
                                 "|inAreas=" + names(r.inAreas) + "|notInAreas=" + names(r.notInAreas) + "|rotation=" + c.rotation + "|isRotation=" +
                                 (c.isRotation ? "1" : "0") + "|order=" + std::to_string(c.order) + "|groupWait=" + std::to_string(c.groupCooldownSec) +
                                 "|on=" + (c.enabled ? "1" : "0") + tail + dayWeather +
                                 // (0.8.0) who must be with you, lines and branch blocks at every depth, its own changes, conditions
                                 "|need=" + names(c.need) + "|branching=" + (c.branching ? "1" : "0") + "|blocks=" + std::to_string(c.blocks.size()) +
                                 "|do=" + ChangesWords(c.doList) + "|conds=" + std::to_string(c.conds.size()) +
                                 // (0.9.0, CONTRACT.md 6l) its role in its rotation
                                 "|role=" + (c.role == RoleParticular ? "particular" : c.role == RoleOwn ? "own" : "backup") +
                                 // (0.9.1, CONTRACT.md 6m) a rotation: what it does when the one it lands on cannot play
                                 "|ifPick=" + (c.ifCannot == IfCannotWait ? "wait" : "another") +
                                 // (0.9.2, CONTRACT.md 6n) extra starts and alsoBackup
                                 "|extra=" + std::to_string(c.extraTriggers.size()) + "|alsoBackup=" + (c.alsoBackup ? "1" : "0") + [&]() {
                                     std::string ex;
                                     if (!c.extraTriggers.empty())
                                     {
                                         ex += "|extraKinds=";
                                         for (size_t k = 0; k < c.extraTriggers.size(); ++k)
                                             ex += (k ? "," : "") + std::string(kTrigNames[c.extraTriggers[k].trig]);
                                     }
                                     std::string reqM;
                                     for (int ti = 0; ti < TriggerCount(c); ++ti)
                                     {
                                         const Trigger& tr = TriggerAt(c, ti);
                                         if (!tr.reqMDone.empty())
                                             reqM += (reqM.empty() ? "" : ";") + std::to_string(ti) + ":" + keys(tr.reqMDone);
                                     }
                                     if (!reqM.empty()) ex += "|reqMDone=" + reqM;
                                     return ex;
                                 }();
        strncpy_s(out, n, text.c_str(), _TRUNCATE);
        return 1;
    }
    return 0;
}

// ---- lines that play only if, branches, variables (0.8.0, CONTRACT.md 6k) ---------------------------------------------

// A situation as the web tool's "Listen as if..." gives it (studio\web\branchlogic.js walkPath): {"with": [speaker], "as":
// speaker, "played": n, "vars": {name: value}, "playedOther": {id: n}}. Everyone named is in the world; "with" and "as" are
// with you.
struct TestSituation
{
    Situation s;
    std::vector<Speaker> speakers;
    Memory mem;
};

static void TestSituationFrom(const JVal& sit, const std::string& thisId, TestSituation& t)
{
    t.s = Situation();
    t.s.inWorld = true;
    t.speakers.clear();
    for (const KnownCharacter& k : kKnown)
    {
        Speaker sp;
        sp.cast = k.cast;
        sp.key = 100 + (uint32_t)k.cast;
        sp.contractName = k.contractName;
        t.speakers.push_back(sp);
    }
    const std::string as = sit.Str("as", "Kliff");
    t.s.playingAs = CastNone;
    for (const KnownCharacter& k : kKnown)
        if (as == k.contractName) t.s.playingAs = k.cast;
    t.s.presentMask = CastMask(sit, "with") | CastBit(as);
    for (int i = 0; i < 3; ++i) t.s.presWhy[i] = (t.s.presentMask >> i) & 1 ? PresWith : PresNotInWorld;
    t.mem = Memory();
    if (const JVal* vs = sit.Get("vars"))
        for (const auto& kv : vs->o)
        {
            VarEntry e;
            if (kv.second.type == JVal::TNull) continue;
            if (!ParseVarValue(kv.second, e.v)) continue;
            t.mem.vars.emplace_back(kv.first, std::vector<VarEntry>{e});
        }
    auto played = [&](const std::string& id, long long n) {
        MemPlayed p;
        p.count = (int)n;
        t.mem.played.emplace_back(id, p);
    };
    if (sit.Int("played", 0) > 0) played(thisId, sit.Int("played", 0));
    if (const JVal* po = sit.Get("playedOther"))
        for (const auto& kv : po->o)
            if (kv.second.type == JVal::TNum) played(kv.first, (long long)kv.second.n);
}

// The whole path a dialogue takes in such a situation, as the player walks it (each line's changes made once it is said):
// {"lines": [lineKey, ...], "end": "<path where it ended early>" | null, "kind": "done" | "stop" | "missing"}. 0 when the plugin
// has no such dialogue or the situation is not JSON.
extern "C" __declspec(dllexport) int CDBanter_BranchTestWalk(const char* id, const char* situationJson, char* out, int n)
{
    JVal sit;
    if (!JsonParse(situationJson ? situationJson : "", sit) || sit.type != JVal::TObj) return 0;
    Guard lk(g_lock);
    const Conversation* c = nullptr;
    for (const Conversation& x : g_convs)
        if (x.id == id) c = &x;
    if (!c) return 0;
    TestSituation t;
    TestSituationFrom(sit, c->id, t);
    const Memory keep = g_mem;
    const uint32_t keepClock = g_memClock;
    g_mem = t.mem;
    g_memClock = 0;
    Director d;
    std::string lines = "[";
    WalkResult w;
    int pc = 0, said = 0;
    for (int guard = 0; guard < 400; ++guard)
    {
        w = WalkFrom(*c, pc, said, true, nullptr, nullptr, t.s, d, t.speakers);
        if (w.line < 0) break;
        lines += std::string(said ? "," : "") + JsonQuote(c->steps[w.line].lineKey);
        ++said;
        for (const VarChange& ch : c->steps[w.line].doList) ApplyChange(ch, nullptr, nullptr);
        pc = w.pc;
    }
    g_mem = keep;
    g_memClock = keepClock;
    const std::string text = "{\"lines\":" + lines + "],\"end\":" + (w.endPath.empty() ? std::string("null") : JsonQuote(w.endPath)) + ",\"kind\":\"" +
                             (w.end == WalkEndStop ? "stop" : w.end == WalkEndMissing ? "missing" : "done") + "\"}";
    strncpy_s(out, n, text.c_str(), _TRUNCATE);
    return 1;
}

// Does a variable holding `valueJson` (null = no value) meet "is <op> <wantJson>"? 1 / 0, -1 when the input is not usable.
extern "C" __declspec(dllexport) int CDBanter_VarTestHolds(const char* valueJson, const char* op, const char* wantJson)
{
    JVal v, w;
    if (!JsonParse(valueJson ? valueJson : "", v) || !JsonParse(wantJson ? wantJson : "", w)) return -1;
    VarValue have, want;
    if (v.type != JVal::TNull && !ParseVarValue(v, have)) return -1;
    if (w.type != JVal::TNull && !ParseVarValue(w, want)) return -1;
    const int cmp = CmpOf(op ? op : "");
    if (cmp < 0) return -1;
    return VarHolds(have, cmp, want) ? 1 : 0;
}

// Uses the memory of this playthrough (16 hex digits) as the game would when it recognises it, with the loaded save at this
// story clock: its file is read (an older file's flags become variables). Then CDBanter_MemoryTestSave writes it back.
extern "C" __declspec(dllexport) int CDBanter_MemoryTestUse(const char* playthroughHex, int clock)
{
    const uint64_t id = strtoull(playthroughHex ? playthroughHex : "0", nullptr, 16);
    MemorySwitch(id);
    Guard lk(g_lock);
    g_memClock = (uint32_t)std::max(0, clock);
    return (int)g_mem.vars.size();
}

extern "C" __declspec(dllexport) void CDBanter_MemoryTestSave()
{
    InterlockedExchange(&g_memDirty, 1);
    MemorySaveIfDirty();
}

// Is this point inside the drawn area, as the plugin understood the area? -1 when the plugin has no such area.
extern "C" __declspec(dllexport) int CDBanter_AreaTestContains(const char* id, float x, float y, float z)
{
    Guard lk(g_lock);
    for (const Area& a : g_areas)
        if (a.id == id) return AreaContains(a, x, y, z) ? 1 : 0;
    return -1;
}
