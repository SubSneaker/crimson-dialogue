// The automatic player: settings, what is remembered per playthrough, and the decisions
// "this conversation should start now". Included by ui.inc (after convo.inc).
// Behaviour is fixed by CONTRACT.md section 2; this file is its implementation.
//
// Threads: everything here runs on the background thread, except the small functions marked
// "any thread" (the menu and the web tool link use those). Shared data is guarded by g_lock.

// ---- settings --------------------------------------------------------------------------------

struct PlayerSettings
{
    bool hasAutoPlay = false, hasQuiet = false, hasLoadQuiet = false, hasGap = false, hasWait = false, hasCombatOver = false, hasChance = false;
    bool hasReplayCut = false, hasHearRange = false;
    AutoSettings v;
    std::vector<std::string> disabled;           // conversations switched off in the game
    uint32_t disabledTrig = 0;                   // bit per TrigKind
};
static PlayerSettings g_player;                  // guarded by g_lock
static volatile LONG g_settingsDirty = 0;

static AutoSettings EffectiveSettings()          // expects g_lock
{
    AutoSettings e = g_fileDefaults;
    if (g_player.hasAutoPlay) e.autoPlay = g_player.v.autoPlay;
    if (g_player.hasQuiet) e.quietSec = g_player.v.quietSec;
    if (g_player.hasLoadQuiet) e.loadQuietSec = g_player.v.loadQuietSec;
    if (g_player.hasGap) e.minGapSec = g_player.v.minGapSec;
    if (g_player.hasWait) e.waitSec = g_player.v.waitSec;
    if (g_player.hasCombatOver) e.combatOverSec = g_player.v.combatOverSec;
    if (g_player.hasChance) e.chanceScale = g_player.v.chanceScale;
    if (g_player.hasReplayCut) e.replayCutSec = g_player.v.replayCutSec;
    if (g_player.hasHearRange) e.hearRangeM = g_player.v.hearRangeM;
    e.hearRangeM = ClampInt(e.hearRangeM, layout::kHearRangeMinM, layout::kHearRangeMaxM);
    // the copy the game's thread reads when it makes a line's record (line.inc g_hearRangeM), kept up to date here: every
    // change of a setting or of the web tool's defaults comes through this
    InterlockedExchange(&g_hearRangeM, e.hearRangeM);
    return e;
}

// Sets one setting by its contract name. Any thread. False when the name or value is not usable.
static bool SetSettingByName(const std::string& name, long long value, bool isBool, bool boolValue)
{
    Guard lk(g_lock);
    if (name == "autoPlay" && isBool) { g_player.hasAutoPlay = true; g_player.v.autoPlay = boolValue; }
    else if (name == "quietAfterGameTalkSeconds" && !isBool) { g_player.hasQuiet = true; g_player.v.quietSec = ClampInt(value, 0, 120); }
    else if (name == "quietAfterLoadSeconds" && !isBool) { g_player.hasLoadQuiet = true; g_player.v.loadQuietSec = ClampInt(value, 5, 600); }
    else if (name == "minGapSeconds" && !isBool) { g_player.hasGap = true; g_player.v.minGapSec = ClampInt(value, 0, 3600); }
    else if (name == "waitForOpeningSeconds" && !isBool) { g_player.hasWait = true; g_player.v.waitSec = ClampInt(value, 0, 300); }
    else if (name == "combatOverSeconds" && !isBool) { g_player.hasCombatOver = true; g_player.v.combatOverSec = ClampInt(value, 2, 60); }
    else if (name == "chanceScalePercent" && !isBool) { g_player.hasChance = true; g_player.v.chanceScale = ClampInt(value, 0, 300); }
    else if (name == "replayCutOffWithinSeconds" && !isBool) { g_player.hasReplayCut = true; g_player.v.replayCutSec = ClampInt(value, 0, 600); }
    else if (name == "lineLook" && !isBool) InterlockedExchange(&g_lineLook, ClampInt(value, 0, kLineLookCount - 1));
    else if (name == "hearingRangeMeters" && !isBool)
    {
        g_player.hasHearRange = true;
        g_player.v.hearRangeM = ClampInt(value, layout::kHearRangeMinM, layout::kHearRangeMaxM);
    }
    else return false;
    EffectiveSettings();                         // the hearing range's copy for the game's thread, at once
    InterlockedExchange(&g_settingsDirty, 1);
    return true;
}

static bool IsDisabledByPlayer(const std::string& id)   // expects g_lock
{
    return std::find(g_player.disabled.begin(), g_player.disabled.end(), id) != g_player.disabled.end();
}

// ---- what is remembered per playthrough -------------------------------------------------------

struct MemPlayed { int count = 0; long long lastMs = 0; uint32_t clock = 0; };
// (0.8.0, CONTRACT.md 6k) One change of a variable: its value (VNone = cleared), when, and the story clock it was made at.
// A variable keeps its last kVarChangesKept changes, oldest first; the value that counts is the newest change whose clock is
// not above the loaded save's (an older save sees an older value). Flags are variables: on = true, off = no value.
struct VarEntry { VarValue v; long long ms = 0; uint32_t clock = 0; };
static const size_t kVarChangesKept = 20, kVarsMax = 10000;
// One play, or one moment a conversation could have started and did not: the history the menu shows.
struct PlayRec { long long ms = 0; uint32_t clock = 0; std::string id, name, rotation, reason; int how = HowAuto, result = PlayPlayed; };
static const size_t kPlaysPerConv = 20, kPlaysAll = 300;
struct Memory
{
    uint64_t playthrough = 0;                    // 0 = not recognised: kept for this session only
    std::vector<std::pair<std::string, MemPlayed>> played;
    std::vector<std::pair<std::string, std::vector<VarEntry>>> vars;   // (0.8.0) variables (flags too), each with its changes
    std::vector<std::pair<std::string, std::vector<std::string>>> turns;   // rotation id -> members that had their turn this round (newest last)
    std::vector<PlayRec> plays;                  // newest first; at most 20 per conversation and 300 in all
    std::unordered_map<std::string, size_t> playedAt;   // where each conversation is in `played` (thousands of them)
    std::unordered_map<std::string, size_t> varAt;      // where each variable is in `vars`
};
static Memory g_mem;                             // guarded by g_lock
static uint32_t g_memClock = 0;                  // the playthrough's story progress now; guarded by g_lock
static volatile LONG g_memDirty = 0;
static volatile LONG g_memHold = 0;      // (0.6.0) a cutscene is being tried out (play.inc): what happens now is not kept

static MemPlayed* FindPlayed(const std::string& id)      // expects g_lock
{
    if (g_mem.playedAt.size() != g_mem.played.size())
    {
        g_mem.playedAt.clear();
        for (size_t i = 0; i < g_mem.played.size(); ++i) g_mem.playedAt[g_mem.played[i].first] = i;
    }
    auto it = g_mem.playedAt.find(id);
    return it == g_mem.playedAt.end() || it->second >= g_mem.played.size() || g_mem.played[it->second].first != id ? nullptr : &g_mem.played[it->second].second;
}

static std::vector<VarEntry>* FindVar(const std::string& name)   // expects g_lock
{
    if (g_mem.varAt.size() != g_mem.vars.size())
    {
        g_mem.varAt.clear();
        for (size_t i = 0; i < g_mem.vars.size(); ++i) g_mem.varAt[g_mem.vars[i].first] = i;
    }
    auto it = g_mem.varAt.find(name);
    return it == g_mem.varAt.end() || it->second >= g_mem.vars.size() || g_mem.vars[it->second].first != name ? nullptr : &g_mem.vars[it->second].second;
}

// What a variable holds as far as the loaded save knows: its newest change made at or before the save's point in the story.
static VarValue VarNow(const std::string& name)          // expects g_lock
{
    if (const std::vector<VarEntry>* h = FindVar(name))
        for (size_t i = h->size(); i-- > 0;)
            if ((*h)[i].clock <= g_memClock) return (*h)[i].v;
    return VarValue();
}

// Gives a variable a value (VNone = clears it), noted at the playthrough's story clock now. False when it cannot be kept.
static bool SetVar(const std::string& name, const VarValue& v)   // expects g_lock
{
    if (!FlagNameOk(name)) return false;
    std::vector<VarEntry>* h = FindVar(name);
    if (!h)
    {
        if (g_mem.vars.size() >= kVarsMax)
        {
            static bool told = false;
            if (!told) Log("memory: %u variables are kept already; '%s' and other new ones are not", (unsigned)kVarsMax, name.c_str());
            told = true;
            return false;
        }
        g_mem.vars.emplace_back(name, std::vector<VarEntry>());
        g_mem.varAt[name] = g_mem.vars.size() - 1;
        h = &g_mem.vars.back().second;
    }
    if (!h->empty() && h->back().clock <= g_memClock && h->back().v == v) return true;   // so already
    VarEntry e;
    e.v = v;
    e.ms = NowMs();
    e.clock = g_memClock;
    h->push_back(e);
    if (h->size() > kVarChangesKept) h->erase(h->begin(), h->begin() + (h->size() - kVarChangesKept));
    InterlockedExchange(&g_memDirty, 1);
    return true;
}

// "2", "2.5", "'grumpy'", "yes", "no value" (the menu and the log)
static std::string NumWords(double n)
{
    char b[40];
    if (n == floor(n) && fabs(n) < 1e15) sprintf_s(b, "%.0f", n);
    else sprintf_s(b, "%.6g", n);
    return b;
}

static std::string VarWords(const VarValue& v)
{
    switch (v.t)
    {
    case VNum: return NumWords(v.n);
    case VWord: return "'" + Clip(v.s, 120) + "'";
    case VTrue: return "yes";
    default: return "no value";
    }
}

// A value as JSON (the memory file): a number, a word, true, or null for "cleared".
static std::string VarJson(const VarValue& v)
{
    char b[40];
    switch (v.t)
    {
    case VNum:
        if (v.n == floor(v.n) && fabs(v.n) < 1e15) sprintf_s(b, "%.0f", v.n);
        else sprintf_s(b, "%.17g", v.n);
        return b;
    case VWord: return JsonQuote(v.s);
    case VTrue: return "true";
    default: return "null";
    }
}

// One change (CONTRACT.md 6k "<change>"): set, add (a variable without a number counts as 0) or clear. *before / *after:
// the value as it was and is now. False when it could not be kept.
static bool ApplyChange(const VarChange& ch, VarValue* before, VarValue* after)   // expects g_lock
{
    const VarValue was = VarNow(ch.name);
    VarValue now;
    if (ch.kind == ChSet) now = ch.to;
    else if (ch.kind == ChAdd)
    {
        now.t = VNum;
        now.n = std::max(-kVarNumMax, std::min(kVarNumMax, (was.t == VNum ? was.n : 0.0) + ch.by));
    }
    if (before) *before = was;
    if (after) *after = now;
    return SetVar(ch.name, now);
}

// How often a conversation has played in this playthrough, as far as the loaded save knows:
// something noted at a later point of the story than the save is at has not happened yet.
static int PlayedCount(const std::string& id)            // expects g_lock
{
    const MemPlayed* p = FindPlayed(id);
    return p && p->clock <= g_memClock ? p->count : 0;
}

// Flags are variables (0.8.0, CONTRACT.md 6k): a flag is on when the variable has a value, and switching it on sets it to true.
static bool FlagOn(const std::string& name)              // expects g_lock
{
    return VarNow(name).t != VNone;
}

static void SetFlag(const std::string& name, bool on)    // expects g_lock
{
    VarValue v;
    v.t = on ? VTrue : VNone;
    SetVar(name, v);
}

static void NotePlayed(const std::string& id)            // expects g_lock
{
    MemPlayed* p = FindPlayed(id);
    if (!p)
    {
        g_mem.played.emplace_back(id, MemPlayed());
        g_mem.playedAt[id] = g_mem.played.size() - 1;
        p = &g_mem.played.back().second;
    }
    if (p->clock > g_memClock) p->count = 0;             // the old note was from further on in the story
    ++p->count;
    p->lastMs = NowMs();
    p->clock = g_memClock;
    InterlockedExchange(&g_memDirty, 1);
}

static void ForgetPlayed(const std::string& id)          // expects g_lock; "*" = everything
{
    if (id == "*") g_mem.played.clear();
    else
        for (size_t i = 0; i < g_mem.played.size(); ++i)
            if (g_mem.played[i].first == id) g_mem.played.erase(g_mem.played.begin() + i--);
    g_mem.playedAt.clear();
    InterlockedExchange(&g_memDirty, 1);
}

// Keeps the history bounded: the oldest go first, per conversation and in all.
static void TrimPlays(std::vector<PlayRec>& plays)
{
    std::unordered_map<std::string, size_t> seen;
    for (size_t i = 0; i < plays.size(); ++i)
        if (++seen[plays[i].id] > kPlaysPerConv) plays.erase(plays.begin() + i--);
    if (plays.size() > kPlaysAll) plays.resize(kPlaysAll);
}

static void NotePlay(const std::string& id, const std::string& name, const std::string& rotation, int how, int result, const std::string& reason)   // expects g_lock
{
    PlayRec r;
    r.ms = NowMs();
    r.clock = g_memClock;
    r.id = Clip(id, 40);
    r.name = Clip(name, 120);
    r.rotation = rotation;
    r.how = how;
    r.result = result;
    r.reason = Clip(reason, 400);
    g_mem.plays.insert(g_mem.plays.begin(), r);
    // keep it bounded without building anything: the oldest of this conversation's plays, then the oldest of all
    size_t same = 0, oldest = 0;
    for (size_t i = 0; i < g_mem.plays.size(); ++i)
        if (g_mem.plays[i].id == r.id)
        {
            ++same;
            oldest = i;
        }
    if (same > kPlaysPerConv) g_mem.plays.erase(g_mem.plays.begin() + oldest);
    if (g_mem.plays.size() > kPlaysAll) g_mem.plays.pop_back();
    InterlockedExchange(&g_memDirty, 1);
}

static std::vector<std::string>* TurnsOf(const std::string& rotation, bool create)   // expects g_lock
{
    for (auto& kv : g_mem.turns)
        if (kv.first == rotation) return &kv.second;
    if (!create) return nullptr;
    g_mem.turns.emplace_back(rotation, std::vector<std::string>());
    return &g_mem.turns.back().second;
}

static void NoteTurn(const std::string& rotation, const std::string& member)         // expects g_lock
{
    std::vector<std::string>* t = TurnsOf(rotation, true);
    t->erase(std::remove(t->begin(), t->end(), member), t->end());
    t->push_back(member);
    if (t->size() > 10000) t->erase(t->begin());
    InterlockedExchange(&g_memDirty, 1);
}

static std::string MemoryFileName(uint64_t playthrough)
{
    char buf[40];
    sprintf_s(buf, "%016llx.json", (unsigned long long)playthrough);
    return buf;
}

static std::string MemoryToJson(const Memory& m, uint32_t clock)
{
    char head[200];
    sprintf_s(head, "{\n \"contract\": 2,\n \"playthrough\": \"%016llx\",\n \"updatedMs\": %lld,\n \"clock\": %u,\n \"played\": {", (unsigned long long)m.playthrough,
              NowMs(), clock);
    std::string out = head;
    for (size_t i = 0; i < m.played.size(); ++i)
    {
        char item[120];
        sprintf_s(item, ": {\"count\": %d, \"lastMs\": %lld, \"clock\": %u}", m.played[i].second.count, m.played[i].second.lastMs, m.played[i].second.clock);
        out += std::string(i ? ",\n  " : "\n  ") + JsonQuote(m.played[i].first) + item;
    }
    // (0.8.0) variables, flags among them, each with its last changes (CONTRACT.md 6k); an older file's "flags" are read into them
    out += m.played.empty() ? "},\n \"vars\": {" : "\n },\n \"vars\": {";
    for (size_t i = 0; i < m.vars.size(); ++i)
    {
        std::string hist;
        for (size_t k = 0; k < m.vars[i].second.size(); ++k)
        {
            const VarEntry& e = m.vars[i].second[k];
            char tail[80];
            sprintf_s(tail, ", \"clock\": %u, \"ms\": %lld}", e.clock, e.ms);
            hist += std::string(k ? ", " : "") + "{\"value\": " + VarJson(e.v) + tail;
        }
        out += std::string(i ? ",\n  " : "\n  ") + JsonQuote(m.vars[i].first) + ": [" + hist + "]";
    }
    out += m.vars.empty() ? "},\n \"rotations\": {" : "\n },\n \"rotations\": {";
    for (size_t i = 0; i < m.turns.size(); ++i)
    {
        std::string used;
        for (size_t k = 0; k < m.turns[i].second.size(); ++k) used += (k ? ", " : "") + JsonQuote(m.turns[i].second[k]);
        out += std::string(i ? ",\n  " : "\n  ") + JsonQuote(m.turns[i].first) + ": {\"used\": [" + used + "]}";
    }
    out += m.turns.empty() ? "},\n \"plays\": [" : "\n },\n \"plays\": [";
    for (size_t i = 0; i < m.plays.size(); ++i)
    {
        const PlayRec& p = m.plays[i];
        char head2[80];
        sprintf_s(head2, "{\"ms\": %lld, \"clock\": %u, \"id\": ", p.ms, p.clock);
        out += std::string(i ? ",\n  " : "\n  ") + head2 + JsonQuote(p.id) + ", \"name\": " + JsonQuote(p.name) + ", \"rotation\": " + JsonQuote(p.rotation) +
               ", \"how\": \"" + kHowKeys[p.how] + "\", \"result\": \"" + kPlayKeys[p.result] + "\", \"reason\": " + JsonQuote(p.reason) + "}";
    }
    out += m.plays.empty() ? "]\n}\n" : "\n ]\n}\n";
    return out;
}

static int KeyIndex(const std::string& s, const char* const* keys, int n, int fallback)
{
    for (int i = 0; i < n; ++i)
        if (s == keys[i]) return i;
    return fallback;
}

static bool MemoryFromJson(const std::string& text, Memory& m)
{
    JVal root;
    if (!JsonParse(text, root) || root.type != JVal::TObj || root.Int("contract", 0) != 2) return false;
    m.played.clear();
    m.vars.clear();
    m.varAt.clear();
    m.turns.clear();
    m.plays.clear();
    for (const JVal& p : root.List("plays"))
    {
        if (p.type != JVal::TObj || m.plays.size() >= kPlaysAll) continue;
        PlayRec r;
        r.ms = p.Int("ms", 0);
        r.clock = (uint32_t)ClampInt(p.Int("clock", 0), 0, 0x7FFFFFFF);
        r.id = Clip(p.Str("id"), 40);
        r.name = Clip(p.Str("name"), 120);
        r.rotation = Clip(p.Str("rotation"), 40);
        r.how = KeyIndex(p.Str("how"), kHowKeys, HowCount, HowAuto);
        r.result = KeyIndex(p.Str("result"), kPlayKeys, PlayResultCount, PlayFailed);
        r.reason = Clip(p.Str("reason"), 400);
        if (!r.id.empty()) m.plays.push_back(r);
    }
    TrimPlays(m.plays);
    if (const JVal* r = root.Get("rotations"))
        for (const auto& kv : r->o)
        {
            if (kv.second.type != JVal::TObj || !IdOk(kv.first) || m.turns.size() >= 10000) continue;
            std::vector<std::string> used;
            IdList(kv.second, "used", used, 10000);
            m.turns.emplace_back(kv.first, used);
        }
    if (const JVal* p = root.Get("played"))
        for (const auto& kv : p->o)
        {
            if (kv.second.type != JVal::TObj || kv.first.empty() || kv.first.size() > 40 || m.played.size() >= 10000) continue;
            MemPlayed e;
            e.count = ClampInt(kv.second.Int("count", 0), 0, 1000000);
            e.lastMs = kv.second.Int("lastMs", 0);
            e.clock = (uint32_t)ClampInt(kv.second.Int("clock", 0), 0, 0x7FFFFFFF);
            m.played.emplace_back(kv.first, e);
        }
    // (0.8.0) variables: per name its changes, oldest first ({"value", "clock", "ms"}; null = cleared)
    std::unordered_set<std::string> named;
    if (const JVal* vs = root.Get("vars"))
        for (const auto& kv : vs->o)
        {
            if (!FlagNameOk(kv.first) || m.vars.size() >= kVarsMax || named.count(kv.first)) continue;
            std::vector<const JVal*> items;
            if (kv.second.type == JVal::TObj) items.push_back(&kv.second);
            else if (kv.second.type == JVal::TArr)
                for (const JVal& x : kv.second.a) items.push_back(&x);
            std::vector<VarEntry> hist;
            for (const JVal* x : items)
            {
                const JVal* v = x->type == JVal::TObj ? x->Get("value") : nullptr;
                if (!v) continue;
                VarEntry e;
                if (v->type == JVal::TNum && std::isfinite(v->n)) { e.v.t = VNum; e.v.n = std::max(-kVarNumMax, std::min(kVarNumMax, v->n)); }
                else if (v->type == JVal::TStr && !v->s.empty()) { e.v.t = VWord; e.v.s = Clip(v->s, 800); }
                else if (v->type == JVal::TBool && v->b) e.v.t = VTrue;
                e.ms = x->Int("ms", 0);
                e.clock = (uint32_t)ClampInt(x->Int("clock", 0), 0, 0x7FFFFFFF);
                hist.push_back(e);
            }
            if (hist.size() > kVarChangesKept) hist.erase(hist.begin(), hist.begin() + (hist.size() - kVarChangesKept));
            named.insert(kv.first);
            m.vars.emplace_back(kv.first, std::move(hist));
        }
    // an older file's flags (up to plugin 0.7.14) are variables: on = true, off = no value; a name in "vars" wins
    if (const JVal* f = root.Get("flags"))
        for (const auto& kv : f->o)
        {
            if (!FlagNameOk(kv.first) || m.vars.size() >= kVarsMax || named.count(kv.first)) continue;
            VarEntry e;
            if (kv.second.type == JVal::TObj)
            {
                e.v.t = kv.second.Flag("on", false) ? VTrue : VNone;
                e.ms = kv.second.Int("ms", 0);
                e.clock = (uint32_t)ClampInt(kv.second.Int("clock", 0), 0, 0x7FFFFFFF);
            }
            else if (kv.second.type == JVal::TBool) e.v.t = kv.second.b ? VTrue : VNone;
            else continue;
            named.insert(kv.first);
            m.vars.emplace_back(kv.first, std::vector<VarEntry>{e});
        }
    return true;
}

// Switches to the memory of another playthrough (0 = none recognised). Background thread.
static void MemorySwitch(uint64_t playthrough)
{
    Memory fresh;
    fresh.playthrough = playthrough;
    bool loaded = false;
    if (playthrough && g_bridgeDir[0])
    {
        const std::string name = "memory\\" + MemoryFileName(playthrough);
        std::string text;
        if (ReadFileAll(BridgePath(std::wstring(name.begin(), name.end()).c_str()), text)) loaded = MemoryFromJson(text, fresh);
    }
    int played, vars;
    {
        Guard lk(g_lock);
        // what was noted while the playthrough was not recognised yet (this session only) joins the recognised one
        if (!g_mem.playthrough && playthrough && !g_mem.plays.empty())
        {
            fresh.plays.insert(fresh.plays.begin(), g_mem.plays.begin(), g_mem.plays.end());
            TrimPlays(fresh.plays);
            InterlockedExchange(&g_memDirty, 1);
        }
        g_mem = fresh;
        played = (int)g_mem.played.size();
        vars = (int)g_mem.vars.size();
    }
    InterlockedExchange(&g_memDirty, 0);
    if (playthrough) Log("memory: playthrough %016llx - %s (%d conversations noted, %d variables and flags)", (unsigned long long)playthrough,
                         loaded ? "its file was read" : "no file yet", played, vars);
    else Log("memory: the playthrough is not recognised; nothing is kept beyond this session");
}

// Writes the memory file when something changed. Background thread.
static void MemorySaveIfDirty()
{
    if (g_memHold || !InterlockedExchange(&g_memDirty, 0) || !g_bridgeDir[0]) return;
    Memory copy;
    uint32_t clock;
    {
        Guard lk(g_lock);
        copy = g_mem;
        clock = g_memClock;
    }
    if (!copy.playthrough) return;
    CreateDirectoryW(BridgePath(L"memory").c_str(), nullptr);
    const std::string name = "memory\\" + MemoryFileName(copy.playthrough);
    if (!WriteFileAtomic(std::wstring(name.begin(), name.end()).c_str(), MemoryToJson(copy, clock))) InterlockedExchange(&g_memDirty, 1);
}

// ---- deciding ----------------------------------------------------------------------------------

// A reaction to an event that matters in the moment (0.7.11): a dialogue or rotation started by "after watching a Visione
// memory" (EventVisione) or "a quest or quest step is finished" (EventQuest; the web tool's "after defeating a boss" is that
// start on the boss's step). It starts right after the event, ahead of the usual gap (DirectorTick).
// EventInCutscene (0.6.0, CONTRACT.md 6x) is one for a moment in a cutscene: said while it plays, at that moment or not at all.
enum { EventNone = 0, EventVisione, EventQuest, EventPet, EventPickup, EventLoad, EventHeard, EventCutscene, EventInCutscene };

// A dialogue whose moment came, waiting for a quiet moment. `firedAt` is on the play clock; the wait for a quiet moment is
// `now - firedAt`. A reaction (`event`) also keeps what it reacts to, in plain words ("'Mother and Son'"), and the real
// time it was picked (`firedReal`, for the 30-minute patience).
struct Waiting
{
    std::string id, name;
    DWORD firedAt;
    char blockedBy[64];
    std::string rotation;
    int how = HowAuto;
    int event = EventNone;
    std::string eventWhat;
    DWORD firedReal = 0;
    BountyCarry bounty;
    int bountyRange = kBountyDefaultM;
    // (0.9.0, CONTRACT.md 6l) a rotation member that keeps its own start: `ahead` = the rotation a particular one goes ahead of
    // (its rotation picks no backup for the same event); `eventSeq` = the event it fired for (Director::eventSeq); `ties` = how
    // many particular members of that rotation with its priority fired for that event (one of them is kept, at random)
    std::string ahead;
    unsigned eventSeq = 0;
    int ties = 1;
    int trigIdx = 0;         // (0.9.2) which start of this dialogue fired it (0 = primary, 1.. = extraTriggers[i-1])
    // (0.5.0, EventHeard; EventCutscene only until when) the line it answers, when it may start (ConvNow(): once the voice has ended) and until when, and
    // whether it takes that line's place (the line is cut off)
    HeardLine heard;
    DWORD notBefore = 0, goodUntil = 0;
    bool stopLine = false;
    CutMoment cut;           // (0.6.0, EventInCutscene) the cutscene and the moment; `heard` is then the line the moment is counted from
};
struct Decision { long long ms; std::string id, name, what; DWORD at; };

// What the menu and the web tool show (guarded by g_lock).
struct DirectorView
{
    bool talking = false, inFight = false, paused = false, loading = false, pauseKnown = false;
    int holdWhy = 0;                             // why the game holds (hold.inc, HoldWhy), 0 = it does not
    int holdForSec = 0;                          // for how long
    char talkWhy[48] = "";
    int quietForSec = 0;
    std::vector<Waiting> waiting;
    std::vector<Decision> recent;                // newest first, at most 20
    std::vector<std::string> areaIds, areaNames; // the drawn areas the player is inside
    bool weatherKnown = false, weatherChanging = false;
    uint32_t weather = 0;                        // the weather as conditions and starts see it (after the 5-second hold)
    int weatherForSec = 0;                       // how long it has been like this
    bool tempKnown = false, tempChanging = false;
    int temp = -1, tempRaw = -1;                 // the body temperature as it counts (after the 5-second hold) and as the game has it now (kTempStages)
    int tempForSec = 0;                          // how long it has counted as this
    std::string holdBack;                        // the rule holding every automatic start back right now, "" = none
    int holdBackSec = -1;                        // seconds until it is over, -1 = it has no countdown
};
static DirectorView g_dirView;

struct RegionTrack { int inFor = 0, outFor = 0; bool inside = false; };
struct TrigRef { int conv = 0, trig = 0; };      // (0.9.2) index into Director::convs and which start of it (0 = primary, 1.. = extraTriggers)

struct Director
{
    bool started = false;
    bool wasInWorld = false;
    DWORD worldSince = 0;
    uint64_t playthrough = 0;
    bool memoryReady = false;
    int playingAs = CastNone;
    uint8_t presentMask = 0;
    bool inspecting = false;
    PetAction pet = PetNone;
    uint32_t petTarget = 0;
    BountyCarry onBack, onMount;
    // fight
    bool inFight = false;
    DWORD calmSince = 0, fightSince = 0;
    // talk
    DWORD lastTalkAt = 0, lastActivityAt = 0, lastAutoEndAt = 0;
    bool heardGameTalk = false;    // distinguish a real line from the initial quiet period
    bool anyAutoYet = false;
    // reactions to an event (0.7.11): the last moment (play clock) the player was not back in the game - out of the world,
    // just arrived, or a hold (paused, a menu, the map, loading, a cutscene, the game's talk, a Visione memory); the play
    // clock at the last round; a Visione memory playing at the last round; when the player last left the world (real time);
    // and the event being handled while its starts fire (Fire and FireRotation make their picks reactions to it)
    DWORD backAt = 0, lastRoundAt = 0, lastRealAt = 0, leftWorldReal = 0;
    bool backByLine = false;                     // (0.5.1) ... and all that kept the player away then was a story line on screen
    bool visioneWas = false;
    int eventKind = EventNone;
    std::string eventWhat;
    const HeardLine* heardNow = nullptr;         // (0.5.0) the line being handled while its starts fire
    // (0.6.0) moments in a cutscene: the one being handled while its starts fire (null = none), with the line it is counted from and
    // the moment in words; which starts have had theirs in the cutscene that plays; the next one to come (on CutClock)
    const CutMoment* cutNow = nullptr;
    const HeardLine* cutLine = nullptr;
    std::string cutWhen;
    LONG cutSerial = 0;
    std::vector<std::string> cutHad;
    bool cutNextOn = false;
    DWORD cutNext = 0;
    // (0.9.0) a number for each event that sets off starts (a memory over, an entry learned, a place entered, a timer, "as if its
    // moment came"...): the starts fired for one event share it, so a rotation knows a particular member went first for it
    unsigned eventSeq = 0;
    // what is watched
    std::unordered_map<uint32_t, RegionTrack> regions;
    std::unordered_map<uint32_t, int> questState, missionState;
    std::unordered_map<std::string, bool> nearInside;
    std::unordered_map<std::string, DWORD> nextDue, lastTryAt;
    std::vector<Waiting> waiting;
    std::vector<Decision> recent;
    std::vector<Conversation> convs;             // the conversations, then the rotations (isRotation)
    std::vector<Area> areas;
    std::vector<RegionTrack> areaTrack;          // one per area
    std::vector<char> areaNow;                   // inside at the last reading
    // weather: what the game says now (raw), and what counts (a kind counts as begun / over after holding 5 seconds)
    bool weatherKnown = false;
    uint32_t weatherRaw = 0, weather = 0;
    DWORD weatherBitSince[32] = {};              // when each kind last switched in the raw value
    DWORD weatherSince = 0;                      // when the weather that counts last changed
    // body temperature of the character steered: the game's stage now (raw) and the stage that counts (once it has held 5 seconds)
    bool tempKnown = false;
    int tempRaw = -1, temp = -1;                 // index into kTempStages
    DWORD tempRawSince = 0, tempSince = 0;       // when the raw stage last changed; when the stage that counts last changed
    uint32_t tempWho = 0;                        // the key of the character whose temperature it is
    int phase = -1;                              // the part of the day (index into kDayPhases), -1 = not known
    LONG convsVersion = -1;
    // built when the file is read again (BuildIndex), so a round costs what the conversations of the
    // situation's kinds of start cost, not what all of them cost
    std::vector<TrigRef> byTrig[TrigCount];      // switched-on conversations and rotations by kind of start (conv + trigger index)
    std::unordered_map<std::string, int> index;  // id -> index into convs
    std::unordered_map<std::string, std::vector<int>> members;   // rotation id -> its conversations
    int outcomeSeen = 0;
    int loggedThisRound = 0;                     // decisions written to the log this round (at most 20, then one line for the rest)
    unsigned rng = 0x2545F491;
    bool testDice = false;                       // offline checks: fixed dice
    int testRoll = 0;
    // The clock the timers count on (every so often, after a quiet while, during a fight, the rotations' timers: `nextDue`,
    // and `lastActivityAt`). It runs while the player is in the world and past the quiet time after arriving; it is counted
    // on the play clock (`now`, ui.inc), which itself stands while the game is paused, in a menu, on the map or loading
    // (0.7.6). While it stands, times are written as of the moment it stopped (ClockNow); when it runs again they are all
    // moved on by the time it stood, so a timer keeps what it had left. It starts out standing: the first time it runs in a
    // session is when the timers are first set.
    bool clockRunning = false;
    DWORD clockStoppedAt = 0;
};
static Director g_dir;                           // background thread only
struct TestFireReq
{
    std::string id;
    int trigIdx = 0;
    TestFireReq() = default;
    TestFireReq(const std::string& s, int ti = 0) : id(s), trigIdx(ti) {}
    TestFireReq(const char* s, int ti = 0) : id(s ? s : ""), trigIdx(ti) {}
};
static std::vector<TestFireReq> g_testFire;      // guarded by g_lock: "pretend its trigger just fired"

// "Now" on the timers' clock: the real now while it runs, the moment it stopped while it stands.
static DWORD ClockNow(const Director& d, DWORD now)
{
    return d.clockRunning ? now : d.clockStoppedAt;
}

static void BuildIndex(Director& d)
{
    for (std::vector<TrigRef>& v : d.byTrig) v.clear();
    d.index.clear();
    d.members.clear();
    d.index.reserve(d.convs.size());
    for (size_t i = 0; i < d.convs.size(); ++i)
    {
        const Conversation& c = d.convs[i];
        d.index[c.id] = (int)i;
        if (!c.isRotation && !c.rotation.empty()) d.members[c.rotation].push_back((int)i);
        // switched off in the web tool, or nothing to say: never started, so never looked at
        if (!c.enabled || (!c.isRotation && c.steps.empty())) continue;
        for (int ti = 0; ti < TriggerCount(c); ++ti)
            d.byTrig[TriggerAt(c, ti).trig].push_back(TrigRef{(int)i, ti});
    }
    InterlockedExchange(&g_hearWanted, d.byTrig[TrigLineHeard].empty() ? 0 : 1);
    InterlockedExchange(&g_cutWanted, d.byTrig[TrigInCutscene].empty() ? 0 : 1);
}

static int Roll100(Director& d)                  // 0..99
{
    if (d.testDice) return d.testRoll;
    d.rng ^= d.rng << 13;
    d.rng ^= d.rng >> 17;
    d.rng ^= d.rng << 5;
    return (int)(d.rng % 100);
}

static DWORD RandBetween(Director& d, int loSec, int hiSec)
{
    if (hiSec <= loSec || d.testDice) return (DWORD)loSec * 1000;
    d.rng ^= d.rng << 13;
    d.rng ^= d.rng >> 17;
    d.rng ^= d.rng << 5;
    return (DWORD)(loSec * 1000 + d.rng % (unsigned)((hiSec - loSec) * 1000 + 1));
}

// Notes what the automatic player did or decided not to do. With a result it also goes into the
// conversation's history of plays (`reason` says why, in plain words).
static void Decide(Director& d, const Conversation& c, const char* what, int result = -1, int how = HowAuto, const char* reason = "",
                   const std::string& rotation = "")
{
    const DWORD now = ConvNow();
    if (!d.recent.empty() && d.recent[0].id == c.id && d.recent[0].what == what && now - d.recent[0].at < 30000) return;   // not the same thing over and over
    d.recent.insert(d.recent.begin(), Decision{NowMs(), c.id, c.name, what, now});
    if (d.recent.size() > 20) d.recent.resize(20);
    if (++d.loggedThisRound <= 20) Log("auto: '%s' - %s%s", c.name.c_str(), what, how == HowTest ? " (as if its moment came)" : "");
    if (result >= 0)
    {
        Guard lk(g_lock);
        NotePlay(c.id, c.name, rotation.empty() ? c.rotation : rotation, how, result, reason);
    }
}

// Why the game counts as talking right now, or null. (FINDINGS.md section d; hold.inc GameTalkKind.)
static const char* GameTalkReason(const Situation& s, bool ourLineSounding)
{
    const int k = GameTalkKind(s, ourLineSounding);
    return k ? kTalkReasons[k] : nullptr;
}

static bool HasKey(const std::vector<uint32_t>& list, uint32_t key)
{
    return std::find(list.begin(), list.end(), key) != list.end();
}

static bool InAnyRegion(const Situation& s, const std::vector<uint32_t>& keys)
{
    for (uint32_t k : keys)
        if (k <= 0xFFFF && std::binary_search(s.regions.begin(), s.regions.end(), (uint16_t)k)) return true;
    return false;
}

static bool InAnyArea(const Director& d, const std::vector<std::string>& ids)
{
    for (const std::string& id : ids)
        for (size_t i = 0; i < d.areas.size(); ++i)
            if (d.areaNow[i] && d.areas[i].id == id) return true;
    return false;
}

static bool HasId(const std::vector<std::string>& list, const std::string& id)
{
    return std::find(list.begin(), list.end(), id) != list.end();
}

// ---- names for the menu ------------------------------------------------------------------------

// A quest (kind 0), quest step (1) or knowledge entry (2) by key, as the web tool names it; null when unknown.
static const char* StoryNameOf(int kind, uint32_t key)
{
    size_t lo = 0, hi = sizeof(kStoryNames) / sizeof(kStoryNames[0]);
    while (lo < hi)
    {
        const size_t mid = (lo + hi) / 2;
        const StoryName& n = kStoryNames[mid];
        if (n.kind < kind || (n.kind == kind && n.key < key)) lo = mid + 1;
        else hi = mid;
    }
    return lo < sizeof(kStoryNames) / sizeof(kStoryNames[0]) && kStoryNames[lo].kind == kind && kStoryNames[lo].key == key ? kStoryNames[lo].name : nullptr;
}

static std::string StoryLabel(int kind, uint32_t key)
{
    static const char* const what[] = {"quest", "quest step", "knowledge entry"};
    if (const char* n = StoryNameOf(kind, key)) return std::string("'") + n + "'";
    return std::string("a ") + what[kind] + " without a name (" + std::to_string(key) + ")";
}

static std::string RegionLabel(uint32_t key)
{
    const char* n = key <= 0xFFFF ? RegionName((uint16_t)key) : nullptr;
    return n ? n : "a place without a name (" + std::to_string(key) + ")";
}

static std::string JoinWords(const std::vector<std::string>& items, const char* last)
{
    std::string out;
    for (size_t i = 0; i < items.size(); ++i)
        out += (i == 0 ? "" : i + 1 == items.size() ? last : ", ") + items[i];
    return out;
}

static std::string CastList(uint8_t mask, const char* last)
{
    std::vector<std::string> names;
    for (const KnownCharacter& k : kKnown)
        if (mask & (1u << k.cast)) names.push_back(k.shown);
    return JoinWords(names, last);
}

static std::string AreaLabel(const std::vector<Area>& areas, const std::string& id)
{
    for (const Area& a : areas)
        if (a.id == id) return "'" + a.name + "'";
    return "a drawn area that is no longer in the file";
}

// "rain or storm": weather kinds a rule names, in everyday words.
static std::string KindNames(uint32_t mask, const char* last)
{
    std::vector<std::string> names;
    for (int i = 0; i < kWeatherKindCount; ++i)
        if (mask & (1u << i)) names.push_back(kWeatherKinds[i].shown);
    if (mask & kUnknownKind) names.push_back("a kind Crimson Dialogue does not know");
    return JoinWords(names, last);
}

// "freezing or frozen solid": body temperature stages a rule names, in everyday words, from normal outwards (the cold side,
// then the hot side).
static std::string TempNames(uint8_t mask, const char* last)
{
    static const int order[kTempStageCount] = {3, 2, 1, 0, 4, 5, 6};
    std::vector<std::string> names;
    for (int i : order)
        if (mask & (1u << i)) names.push_back(kTempStages[i].shown);
    if (mask & kUnknownTemp) names.push_back("a stage Crimson Dialogue does not know");
    return JoinWords(names, last);
}

// "'Sinkhole' or 'Hidden Treasure'": Visione memories a rule names (scene names), by the names the game gives them.
static std::string VisioneNames(const std::vector<std::string>& scenes, const char* last)
{
    std::vector<std::string> names;
    for (const std::string& scene : scenes)
    {
        const int m = VisioneFind(scene);
        names.push_back(m >= 0 ? std::string("'") + VisioneName(m) + "'" : "a memory Crimson Dialogue does not know (" + scene + ")");
    }
    return JoinWords(names, last);
}

// Scenes a rule names (file names), by the names the game gives them; a long list is cut short.
static std::string SceneNames(const std::vector<std::string>& keys, const char* last)
{
    std::vector<std::string> names;
    for (const std::string& k : keys)
    {
        const std::string n = SceneShown(k);
        if (std::find(names.begin(), names.end(), n) == names.end()) names.push_back(n);
        if (names.size() == 6 && keys.size() > 7)
        {
            names.push_back(std::to_string(keys.size() - 6) + " more");
            break;
        }
    }
    return JoinWords(names, last);
}

static std::string PhaseNames(uint8_t mask, const char* last)
{
    std::vector<std::string> names;
    for (int i = 0; i < kDayPhaseCount; ++i)
        if (mask & (1u << i)) names.push_back(kDayPhases[i].shown);
    if (mask & kUnknownPhase) names.push_back("a part of the day Crimson Dialogue does not know");
    return JoinWords(names, last);
}

// "19:00"; the end of a window may be "24:00".
static std::string WindowEnd(int minutes)
{
    return minutes >= 1440 ? std::string("24:00") : ClockText(minutes);
}

// Is the time inside the window? From included, to excluded; "to" before "from" goes on past midnight; the same
// time twice means the whole day (as in the game's own time-of-day condition).
static bool InClockWindow(int t, int from, int to)
{
    if (from == to) return true;
    if (from < to) return t >= from && t < to;
    return t >= from || t < to;
}

static const char* QuestStateWords(int st)
{
    if (st == layout::kStateDone) return "done";
    if (st == layout::kStateActive) return "in progress";
    if (st < 0) return "not started";
    return "started, not done";
}

// ---- the conditions -----------------------------------------------------------------------------

static std::string RegionNames(const std::vector<uint16_t>& keys);   // pages.inc

// One condition as the menu shows it: what is asked, and what the game says right now.
struct CondItem { int mark = 0; std::string text, value; };   // mark: 1 holds, 2 does not, 3 cannot be read

static const char* const kCmpWords[8] = {"is", "is not", "is less than", "is at most", "is more than", "is at least", "has a value", "has no value"};
static const char* const kCountWords[6] = {"exactly", "other than", "fewer than", "at most", "more than", "at least"};

// A variable holding `v` against "is <op> <want>" (CONTRACT.md 6k; the web tool's convs.var_holds and branchlogic.js varHolds):
// numbers compare as numbers and no value counts as 0 against a number; a word or yes equals only the very same; a variable
// holding a word or yes is never more or less than a number, nor equal to one ("is not" holds); no value never equals a word
// or yes. "has a value" holds for any value (0 too), "has no value" only for none.
static bool VarHolds(const VarValue& v, int op, const VarValue& want)
{
    if (op == CmpSet) return v.t != VNone;
    if (op == CmpUnset) return v.t == VNone;
    if (want.t == VNum)
    {
        if (v.t == VWord || v.t == VTrue) return op == CmpNe;
        const double x = v.t == VNum ? v.n : 0.0;
        switch (op)
        {
        case CmpEq: return x == want.n;
        case CmpNe: return x != want.n;
        case CmpLt: return x < want.n;
        case CmpLe: return x <= want.n;
        case CmpGt: return x > want.n;
        case CmpGe: return x >= want.n;
        default: return false;
        }
    }
    const bool eq = want.t == VTrue ? v.t == VTrue : (v.t == VWord && want.t == VWord && v.s == want.s);
    return op == CmpEq ? eq : op == CmpNe ? !eq : false;
}

// Do the conditions of a rule hold now? The automatic player calls this without `items`: it stops at the
// first condition that does not hold, and `why` says which one in plain words. The menu passes `items`
// and gets every condition with its current value. The same checks in the same order either way, so
// the menu and the player cannot disagree. `speakers` (optional) tells "not nearby" from "not in the world".
static bool EvalWhen(const Director& d, const Rule& r, const Situation& s, const char** why, std::vector<CondItem>* items = nullptr,
                     const std::vector<Speaker>* speakers = nullptr, const std::string* selfId = nullptr)
{
    *why = "";
    bool all = true;
    auto fail = [&](const char* w) {
        if (all) *why = w;
        all = false;
    };
    auto add = [&](int mark, const std::string& text, const std::string& value) {
        CondItem it;
        it.mark = mark;
        it.text = text;
        it.value = value;
        items->push_back(std::move(it));
    };
    auto inWorld = [&](int cast) {
        if (!speakers) return true;
        for (const Speaker& sp : *speakers)
            if (sp.cast == cast) return true;
        return false;
    };
    // why someone is not with you, in plain words (0.7.11: how far, or that the game says they are not in the world)
    auto away = [&](int cast) -> std::string {
        if (!inWorld(cast)) return "not in the world";
        const int w = cast >= 0 && cast <= 2 ? s.presWhy[cast] : PresWith;
        if (w == PresNotInWorld || w == PresUnreadable || w == PresTooFar || w == PresNotInParty || w == PresNotFollowing || w == PresFollowUnknown ||
            w == PresSamePlace)
            return PresenceWords(s, cast);
        return "not nearby";
    };
    // ---- who is there
    if (r.present)
    {
        const uint8_t with = s.presentMask | s.inCutMask;   // (0.6.0) being in the cutscene is enough for what is said in it
        if ((with & r.present) != r.present) fail("someone it needs is not here");
        if (items)
            for (const KnownCharacter& k : kKnown)
                if (r.present & (1u << k.cast))
                {
                    const bool here = (with & (1u << k.cast)) != 0;
                    add(here ? 1 : 2, std::string(k.shown) + " is with you",
                        here ? (s.playingAs == k.cast ? "yes - you are playing " + std::string(k.shown) : std::string("yes"))
                             : "no - " + away(k.cast));
                }
        if (!all && !items) return false;
    }
    if (r.absent)
    {
        if (s.presentMask & r.absent) fail("someone is here who should not be");
        if (items)
            for (const KnownCharacter& k : kKnown)
                if (r.absent & (1u << k.cast))
                {
                    const bool here = (s.presentMask & (1u << k.cast)) != 0;
                    add(here ? 2 : 1, std::string(k.shown) + " is not with you",
                        here ? "no - " + std::string(k.shown) + " is with you" : "yes - " + away(k.cast));
                }
        if (!all && !items) return false;
    }
    if (r.playingAs)
    {
        const bool ok = s.playingAs != CastNone && (r.playingAs & (1u << s.playingAs));
        if (!ok) fail("you are playing someone else");
        if (items) add(ok ? 1 : 2, "You play " + CastList(r.playingAs, " or "), ok ? "yes" : s.playingAs == CastNone ? "no - you play someone else" : "no - you play " + std::string(CastList((uint8_t)(1u << s.playingAs), "")));
        if (!all && !items) return false;
    }
    // ---- story
    const bool story = !r.qDone.empty() || !r.qNotDone.empty() || !r.qActive.empty() || !r.mDone.empty() || !r.mNotDone.empty() || !r.mActive.empty();
    if (story && !s.hasStory)
    {
        fail("the story progress cannot be read");
        if (!items) return false;
    }
    struct StoryCheck { const std::vector<uint32_t>* keys; int kind; int want; const char* why; const char* text; };
    const StoryCheck checks[] = {
        {&r.qDone, 0, 0, "a quest is not done yet", " is done"},          {&r.qNotDone, 0, 1, "a quest is already done", " is not done"},
        {&r.qActive, 0, 2, "a quest is not in progress", " is in progress"}, {&r.mDone, 1, 0, "a mission is not done yet", " is done"},
        {&r.mNotDone, 1, 1, "a mission is already done", " is not done"}, {&r.mActive, 1, 2, "a mission is not in progress", " is in progress"},
    };
    for (const StoryCheck& c : checks)
        for (uint32_t k : *c.keys)
        {
            const std::string label = std::string(c.kind == 0 ? "Quest " : "Quest step ") + StoryLabel(c.kind, k) + c.text;
            if (!s.hasStory)
            {
                add(3, label, "cannot be read");
                continue;
            }
            const int st = c.kind == 0 ? QuestStateOf(s, k) : MissionStateOf(s, k);
            const bool ok = c.want == 0 ? st == layout::kStateDone : c.want == 1 ? st != layout::kStateDone : st == layout::kStateActive;
            if (!ok) fail(c.why);
            if (items) add(ok ? 1 : 2, label, std::string(ok ? "yes - " : "no - ") + QuestStateWords(st));
            if (!all && !items) return false;
        }
    // ---- knowledge
    if ((!r.kKnown.empty() || !r.kUnknown.empty()) && !s.hasKnowledge)
    {
        fail("knowledge cannot be read");
        if (!items) return false;
        for (uint32_t k : r.kKnown) add(3, "You have learned " + StoryLabel(2, k), "cannot be read");
        for (uint32_t k : r.kUnknown) add(3, "You have not learned " + StoryLabel(2, k), "cannot be read");
    }
    else
    {
        for (uint32_t k : r.kKnown)
        {
            const bool ok = KnowledgeKnown(k);
            if (!ok) fail("something is not learned yet");
            if (items) add(ok ? 1 : 2, "You have learned " + StoryLabel(2, k), ok ? "yes" : "no - not yet");
            if (!all && !items) return false;
        }
        for (uint32_t k : r.kUnknown)
        {
            const bool ok = !KnowledgeKnown(k);
            if (!ok) fail("something is already learned");
            if (items) add(ok ? 1 : 2, "You have not learned " + StoryLabel(2, k), ok ? "yes - not yet" : "no - already learned");
            if (!all && !items) return false;
        }
    }
    // ---- places
    auto hereNow = [&]() {
        const std::string n = RegionNames(s.regions);
        return n.empty() ? std::string("in no named place") : "in " + n.substr(0, n.find(','));
    };
    if ((!r.inRegions.empty() || !r.notInRegions.empty()) && !s.hasRegions)
    {
        fail("the place cannot be read");
        if (!items) return false;
    }
    if (!r.inRegions.empty())
    {
        const bool ok = s.hasRegions && InAnyRegion(s, r.inRegions);
        if (s.hasRegions && !ok) fail("you are somewhere else");
        if (items)
        {
            std::vector<std::string> names;
            std::string match;
            for (uint32_t k : r.inRegions)
            {
                names.push_back(RegionLabel(k));
                if (match.empty() && k <= 0xFFFF && std::binary_search(s.regions.begin(), s.regions.end(), (uint16_t)k)) match = RegionLabel(k);
            }
            add(!s.hasRegions ? 3 : ok ? 1 : 2, "You are in " + JoinWords(names, " or "), !s.hasRegions ? "cannot be read" : ok ? "yes - in " + match : "no - you are " + hereNow());
        }
        if (!all && !items) return false;
    }
    if (!r.notInRegions.empty())
    {
        const bool ok = s.hasRegions && !InAnyRegion(s, r.notInRegions);
        if (s.hasRegions && !ok) fail("not in this place");
        if (items)
        {
            std::vector<std::string> names;
            for (uint32_t k : r.notInRegions) names.push_back(RegionLabel(k));
            add(!s.hasRegions ? 3 : ok ? 1 : 2, "You are not in " + JoinWords(names, " or "), !s.hasRegions ? "cannot be read" : ok ? "yes - you are " + hereNow() : "no - you are there");
        }
        if (!all && !items) return false;
    }
    // ---- drawn areas
    if ((!r.inAreas.empty() || !r.notInAreas.empty()) && !s.hasPos)
    {
        fail("the position cannot be read");
        if (!items) return false;
    }
    if (!r.inAreas.empty())
    {
        const bool ok = s.hasPos && InAnyArea(d, r.inAreas);
        if (s.hasPos && !ok) fail("you are outside its area");
        if (items)
        {
            std::vector<std::string> names;
            for (const std::string& id : r.inAreas) names.push_back(AreaLabel(d.areas, id));
            add(!s.hasPos ? 3 : ok ? 1 : 2, "You are inside the drawn area " + JoinWords(names, " or "), !s.hasPos ? "cannot be read" : ok ? "yes" : "no - outside");
        }
        if (!all && !items) return false;
    }
    if (!r.notInAreas.empty())
    {
        const bool ok = s.hasPos && !InAnyArea(d, r.notInAreas);
        if (s.hasPos && !ok) fail("not inside this area");
        if (items)
        {
            std::vector<std::string> names;
            for (const std::string& id : r.notInAreas) names.push_back(AreaLabel(d.areas, id));
            add(!s.hasPos ? 3 : ok ? 1 : 2, "You are outside the drawn area " + JoinWords(names, " and "), !s.hasPos ? "cannot be read" : ok ? "yes" : "no - inside");
        }
        if (!all && !items) return false;
    }
    // ---- time of day (the game's clock)
    if (r.hasTimeWindow)
    {
        const std::string label = r.timeBad ? std::string("Time is inside a window whose times are not understood")
                                            : "Time is between " + ClockText(r.timeFrom) + " and " + WindowEnd(r.timeTo);
        if (r.timeBad)
        {
            fail("its time of day is not understood");
            if (items) add(2, label, "no - the times are not understood");
        }
        else if (!s.hasTime)
        {
            fail("the time of day is not known right now");
            if (items) add(3, label, "not known right now");
        }
        else
        {
            const bool ok = InClockWindow(s.timeMin, r.timeFrom, r.timeTo);
            if (!ok) fail("it is another time of day");
            if (items) add(ok ? 1 : 2, label, (ok ? "yes - " : "no - ") + ClockText(s.timeMin));
        }
        if (!all && !items) return false;
    }
    if (r.phaseIs)
    {
        const std::string label = "It is " + PhaseNames(r.phaseIs, " or ");
        if (!s.hasTime)
        {
            fail("the time of day is not known right now");
            if (items) add(3, label, "not known right now");
        }
        else
        {
            const int ph = DayPhaseOf(s.timeMin);
            const bool ok = (r.phaseIs & (1u << ph)) != 0;
            if (!ok) fail("it is another part of the day");
            if (items) add(ok ? 1 : 2, label, std::string(ok ? "yes - " : "no - ") + kDayPhases[ph].shown + ", " + ClockText(s.timeMin));
        }
        if (!all && !items) return false;
    }
    // ---- weather (as it counts: each kind after holding for 5 seconds)
    const bool weatherKnown = s.hasWeather && d.weatherKnown;
    if (r.weatherIs)
    {
        const std::string label = "Weather is " + KindNames(r.weatherIs, " or ");
        if (!weatherKnown)
        {
            fail("the weather is not known right now");
            if (items) add(3, label, "not known right now");
        }
        else
        {
            const bool ok = (d.weather & r.weatherIs) != 0;
            if (!ok) fail("the weather is different");
            if (items) add(ok ? 1 : 2, label, (ok ? "yes - " : "no - ") + WeatherWords(d.weather));
        }
        if (!all && !items) return false;
    }
    if (r.weatherIsNot)
    {
        const std::string label = "Weather is not " + KindNames(r.weatherIsNot, " or ");
        if (!weatherKnown)
        {
            fail("the weather is not known right now");
            if (items) add(3, label, "not known right now");
        }
        else
        {
            const bool ok = (d.weather & r.weatherIsNot) == 0;
            if (!ok) fail("the weather is one it should not be");
            if (items) add(ok ? 1 : 2, label, (ok ? "yes - " : "no - ") + WeatherWords(d.weather));
        }
        if (!all && !items) return false;
    }
    // ---- body temperature of the character steered (as it counts: a stage after holding for 5 seconds)
    const bool tempKnown = s.hasTemp && d.tempKnown && d.temp >= 0 && d.temp < kTempStageCount;
    if (r.tempIs)
    {
        const std::string label = "Body temperature is " + TempNames(r.tempIs, " or ");
        if (!tempKnown)
        {
            fail("the body temperature is not known right now");
            if (items) add(3, label, "not known right now");
        }
        else
        {
            const bool ok = (r.tempIs & (1u << d.temp)) != 0;
            if (!ok) fail("the body temperature is different");
            if (items) add(ok ? 1 : 2, label, std::string(ok ? "yes - " : "no - ") + kTempStages[d.temp].shown);
        }
        if (!all && !items) return false;
    }
    if (r.tempIsNot)
    {
        const std::string label = "Body temperature is not " + TempNames(r.tempIsNot, " or ");
        if (!tempKnown)
        {
            fail("the body temperature is not known right now");
            if (items) add(3, label, "not known right now");
        }
        else
        {
            const bool ok = (r.tempIsNot & (1u << d.temp)) == 0;
            if (!ok) fail("the body temperature is one it should not be");
            if (items) add(ok ? 1 : 2, label, std::string(ok ? "yes - " : "no - ") + kTempStages[d.temp].shown);
        }
        if (!all && !items) return false;
    }
    // ---- the last Visione memory watched since the game was started or a save was loaded (0.7.10; visione.inc keeps it, and a
    // memory that ended with this reading already counts, so a start right after it sees it)
    if (r.lastVisAsked || r.lastVisToEnd)
    {
        std::string label = !r.lastVisAsked ? std::string("The last Visione memory watched was watched to the end")
                            : "The last Visione memory watched is " + (r.lastVisIs.empty() ? std::string("one Crimson Dialogue does not know") : VisioneNames(r.lastVisIs, " or "));
        if (r.lastVisAsked && r.lastVisToEnd) label += ", watched to the end";
        if (!g_sense.visione || g_sense.visTables < 0)
        {
            fail("Visione memories cannot be read in this game version");
            if (items) add(3, label, "cannot be read in this game version");
        }
        else if (!s.hasLastVisione)
        {
            fail("no Visione memory was watched since the game was started or loaded");
            if (items) add(2, label, "no - none watched since the game was started or loaded");
        }
        else
        {
            const bool which = !r.lastVisAsked || (s.lastVisioneMem >= 0 && HasId(r.lastVisIs, VisioneScene(s.lastVisioneMem)));
            const bool toEnd = !r.lastVisToEnd || s.lastVisioneToEnd;
            if (!which) fail(s.lastVisioneMem >= 0 ? "the last Visione memory watched was another one" : "which Visione memory was watched last could not be read");
            else if (!toEnd) fail("the last Visione memory watched was skipped");
            if (items)
                add(which && toEnd ? 1 : 2, label,
                    std::string(which && toEnd ? "yes" : "no") + " - last memory watched: " +
                        (s.lastVisioneMem >= 0 ? "'" + std::string(VisioneName(s.lastVisioneMem)) + "'" : std::string("one Crimson Dialogue could not name")) +
                        (s.lastVisioneToEnd ? ", to the end" : ", skipped"));
        }
        if (!all && !items) return false;
    }
    // ---- only during these scenes of the game (0.5.0, scene.inc): one of them runs where you are, or was over a moment ago
    if (r.scenesAsked)
    {
        const std::string label = std::string("Only during the scene ") + (r.scenes.empty() ? std::string("one Crimson Dialogue does not know") : SceneNames(r.scenes, " or "));
        if (!s.hasScenes)
        {
            fail("which scene of the game runs cannot be read right now");
            if (items) add(3, label, "cannot be read right now");
        }
        else
        {
            const SceneNow* hit = nullptr;
            const SceneNow* other = nullptr;
            for (const SceneNow& x : s.scenes)
            {
                if (!SceneCounts(x)) continue;
                if (HasId(r.scenes, kScenes[x.scene].scene))
                {
                    if (!hit || (x.now && !hit->now)) hit = &x;
                }
                else if (!other || x.hasYou) other = &x;
            }
            if (!hit) fail("its scene is not running");
            if (items)
            {
                const auto shown = [](const SceneNow* x) { return std::string("'") + kScenes[x->scene].name + "'"; };
                if (hit) add(1, label, "yes - " + shown(hit) + (hit->now ? " is running" : " was over " + std::to_string(hit->overSec) + " s ago"));
                else add(2, label, other ? "no - now it is " + shown(other) : std::string("no - no scene is running here"));
            }
        }
        if (!all && !items) return false;
    }
    // ---- fight
    if (r.bountyCarry)
    {
        const bool back = s.onBack.nearPlayer(r.bountyMaxDistance), mount = s.onMount.nearPlayer(r.bountyMaxDistance);
        const bool ok = r.bountyCarry > 0 && ((back && (r.bountyCarry & 1)) || (mount && (r.bountyCarry & 2)));
        if (!ok) fail("no matching outlaw is being carried within range");
        if (items) add(ok ? 1 : 2, r.bountyCarry == 1 ? "Outlaw on your back" : r.bountyCarry == 2 ? "Outlaw on your mount" :
                       "Outlaw on your back or mount", std::string(ok ? "yes, within " : "no match within ") + std::to_string(r.bountyMaxDistance) + " m");
    }
    if (r.combat == 1 || r.combat == 2)
    {
        const bool ok = r.combat == 1 ? d.inFight : !d.inFight;
        if (!ok) fail(r.combat == 1 ? "there is no fight" : "there is a fight");
        if (items) add(ok ? 1 : 2, r.combat == 1 ? "Only during a fight" : "Only when there is no fight", d.inFight ? (ok ? "yes - fighting" : "no - fighting") : (ok ? "yes - calm" : "no - calm"));
        if (!all && !items) return false;
    }
    // ---- flags
    if (!r.flagsSet.empty() || !r.flagsClear.empty())
    {
        Guard lk(g_lock);
        for (const std::string& f : r.flagsSet)
        {
            const bool ok = FlagOn(f);
            if (!ok) fail("a flag is off");
            if (items) add(ok ? 1 : 2, "Flag '" + f + "' is on", ok ? "yes" : "no - off");
            if (!all && !items) return false;
        }
        for (const std::string& f : r.flagsClear)
        {
            const bool ok = !FlagOn(f);
            if (!ok) fail("a flag is on");
            if (items) add(ok ? 1 : 2, "Flag '" + f + "' is off", ok ? "yes" : "no - on");
            if (!all && !items) return false;
        }
    }
    // ---- variables (same semantics as CondVar)
    if (!r.varChecks.empty())
    {
        Guard lk(g_lock);
        for (const Rule::VarCheck& vc : r.varChecks)
        {
            if (vc.bad)
            {
                fail("a variable condition is not understood");
                if (items) add(2, "Variable condition is not understood", "no - it never holds");
                if (!all && !items) return false;
                continue;
            }
            const VarValue now = VarNow(vc.name);
            const bool ok = VarHolds(now, vc.op, vc.value);
            if (!ok) fail("a variable condition does not hold");
            if (items)
            {
                const std::string label = "Variable '" + vc.name + "' " + kCmpWords[vc.op] + (vc.op < CmpSet ? " " + VarWords(vc.value) : std::string());
                const std::string cur = now.t == VNone ? "it has no value" : "it is " + VarWords(now);
                add(ok ? 1 : 2, label, (ok ? "yes - " : "no - ") + cur);
            }
            if (!all && !items) return false;
        }
    }
    // ---- how often this or another dialogue has played (same semantics as CondPlayed)
    if (!r.playedChecks.empty())
    {
        Guard lk(g_lock);
        for (const Rule::PlayedCheck& pc : r.playedChecks)
        {
            if (pc.bad || (pc.id.empty() && (!selfId || selfId->empty())))
            {
                fail("a 'has played' condition is not understood");
                if (items) add(2, "'Has played' condition is not understood", "no - it never holds");
                if (!all && !items) return false;
                continue;
            }
            const bool mine = pc.id.empty();
            const std::string& id = mine ? *selfId : pc.id;
            std::string name;
            bool known = mine;
            for (const Conversation& x : g_convs)
                if (x.id == id)
                {
                    known = true;
                    name = x.name;
                    break;
                }
            const int count = known ? PlayedCount(id) : 0;
            VarValue v, want;
            v.t = VNum;
            v.n = count;
            want.t = VNum;
            want.n = pc.times;
            const bool ok = VarHolds(v, pc.op, want);
            if (!ok) fail(mine ? "this dialogue has not played the required number of times" : "another dialogue has not played the required number of times");
            if (items)
            {
                const std::string label = (mine ? std::string("This dialogue") : "'" + (name.empty() ? id : name) + "'") +
                                          " has played " + kCountWords[std::min<int>(pc.op, 5)] + " " + std::to_string(pc.times) +
                                          (pc.times == 1 ? " time" : " times") + (mine ? " before" : "");
                const std::string cur = !known ? "it is not in the dialogues file" : "it has played " + std::to_string(count) + (count == 1 ? " time" : " times");
                add(ok ? 1 : 2, label, (ok ? "yes - " : "no - ") + cur);
            }
            if (!all && !items) return false;
        }
    }
    return all;
}

static bool WhenHolds(const Director& d, const Rule& r, const Situation& s, const char** why)
{
    return EvalWhen(d, r, s, why);
}

// ---- lines that play only if, branches, variables (0.8.0, CONTRACT.md 6k) --------------------------------------------
//
// A dialogue's "only if" on a line and the ways of its branches are checked when the dialogue reaches them (the menu thread
// plays dialogues; a start can come from any thread). They see the last reading of the situation (g_now) and what the
// automatic player keeps on top of it - the weather and the body temperature as they count after their 5-second hold, the
// fight after its calm spell, the drawn areas you are inside - published here once each round (g_condDir), so they mean
// exactly what the same words mean in a dialogue's own conditions (EvalWhen).

static Director g_condDir;                       // guarded by g_lock

static void PublishCondView(const Director& d)   // background thread, after the round's readings
{
    Guard lk(g_lock);
    g_condDir.inFight = d.inFight;
    g_condDir.weatherKnown = d.weatherKnown;
    g_condDir.weather = d.weather;
    g_condDir.tempKnown = d.tempKnown;
    g_condDir.temp = d.temp;
    g_condDir.playthrough = d.playthrough;
    if (g_condDir.convsVersion != d.convsVersion || g_condDir.areas.size() != d.areas.size())
    {
        g_condDir.areas = d.areas;
        g_condDir.convsVersion = d.convsVersion;
    }
    g_condDir.areaNow = d.areaNow;
}

// "yes - Oongka is with you" -> "Oongka is with you"; "no - not in the world" -> "not in the world"; "yes" -> ""
static std::string WithoutYesNo(const std::string& v)
{
    if (v.rfind("yes - ", 0) == 0 || v.rfind("no - ", 0) == 0) return v.substr(v.find(" - ") + 3);
    if (v == "yes" || v == "no") return "";
    return v;
}

// Whether condition `idx` of c holds now (6k "<cond>"), what it asks in plain words (*text: "Oongka is with you", "variable
// times_annoyed is at least 2", "this dialogue has played exactly 2 times before") and what decided it (*detail, without
// yes / no: "not in the world", "it is 1"). When-fields are checked by EvalWhen, as a dialogue's own conditions are. Takes
// g_lock for the memory (variables, how often a dialogue played).
static bool CondEval(const Director& d, const Conversation& c, int idx, const Situation& s, const std::vector<Speaker>* speakers, std::string* text,
                     std::string* detail, int depth = 0)
{
    text->clear();
    detail->clear();
    if (idx < 0 || idx >= (int)c.conds.size() || depth > 24)
    {
        *text = "a condition this plugin does not understand";
        *detail = "it never holds";
        return false;
    }
    const CondNode& n = c.conds[idx];
    switch (n.kind)
    {
    case CondWhen:
    {
        std::vector<CondItem> items;
        const char* why = "";
        const bool ok = n.when >= 0 && n.when < (int)c.whens.size() && EvalWhen(d, c.whens[n.when], s, &why, &items, speakers, &c.id);
        for (const CondItem& it : items) *text += (text->empty() ? "" : " and ") + it.text;
        if (text->empty()) *text = "always";
        for (const CondItem& it : items)
            if (it.mark != 1 && detail->empty()) *detail = items.size() > 1 ? it.text + ": " + WithoutYesNo(it.value) : WithoutYesNo(it.value);
        if (ok) *detail = items.size() == 1 ? WithoutYesNo(items[0].value) : std::string();
        else if (detail->empty()) *detail = why;
        return ok;
    }
    case CondAll:
    case CondAny:
    {
        bool all = true, any = false;
        std::string firstNo, firstYes;
        for (int k : n.kids)
        {
            std::string t, dt;
            const bool h = CondEval(d, c, k, s, speakers, &t, &dt, depth + 1);
            const bool group = k >= 0 && k < (int)c.conds.size() && (c.conds[k].kind == CondAll || c.conds[k].kind == CondAny || c.conds[k].kind == CondNot);
            *text += (text->empty() ? "" : "; ") + (group ? "(" + t + ")" : t);
            if (h && firstYes.empty()) firstYes = t;
            if (!h && firstNo.empty()) firstNo = dt.empty() ? t + ": no" : t + ": " + dt;
            all = all && h;
            any = any || h;
        }
        if (n.kind == CondAll)
        {
            *text = "all of these: " + *text;
            if (!all) *detail = firstNo;
            return all;
        }
        *text = "any of these: " + *text;
        *detail = any ? firstYes + " holds" : "none of them holds";
        return any;
    }
    case CondNot:
    {
        const int k = n.kids.empty() ? -1 : n.kids[0];
        std::string t, dt;
        const bool h = CondEval(d, c, k, s, speakers, &t, &dt, depth + 1);
        const bool ofAny = k >= 0 && k < (int)c.conds.size() && c.conds[k].kind == CondAny;
        *text = ofAny ? "none of these: " + t.substr(strlen("any of these: ")) : "not: " + t;
        if (h) *detail = ofAny ? dt : "it does" + (dt.empty() ? std::string() : " (" + dt + ")");
        return !h;
    }
    case CondVar:
    {
        VarValue now;
        {
            Guard lk(g_lock);
            now = VarNow(n.name);
        }
        *text = "variable " + n.name + " " + kCmpWords[n.op] + (n.op < CmpSet ? " " + VarWords(n.value) : std::string());
        *detail = now.t == VNone ? "it has no value" : "it is " + VarWords(now);
        return VarHolds(now, n.op, n.value);
    }
    case CondPlayed:
    {
        const std::string id = n.name.empty() ? c.id : n.name;
        int count = 0;
        std::string name;
        bool known = n.name.empty();
        {
            Guard lk(g_lock);
            for (const Conversation& x : g_convs)
                if (x.id == id)
                {
                    known = true;
                    name = x.name;
                    break;
                }
            count = known ? PlayedCount(id) : 0;      // a dialogue not in the file counts as never played
        }
        const int times = (int)n.value.n;
        *text = (n.name.empty() ? std::string("this dialogue") : "'" + (name.empty() ? id : name) + "'") + " has played " + kCountWords[std::min<int>(n.op, 5)] +
                " " + std::to_string(times) + (times == 1 ? " time" : " times") + " before";
        *detail = !known ? "it is not in the dialogues file" : "it has played " + std::to_string(count) + (count == 1 ? " time" : " times");
        VarValue v;
        v.t = VNum;
        v.n = count;
        return VarHolds(v, n.op, n.value);
    }
    default:
        *text = "a condition this plugin does not understand";
        *detail = n.bad.empty() ? std::string("it never holds") : n.bad;
        return false;
    }
}

// Is a line's speaker with you right now, by the plugin's rule (6h, 6j: in your party, following you, within 80 m)?
// "Whoever you control" always is. *why: "Damiane is not with you (not summoned ...)". `speakers`: who is in the world.
static bool SpeakerWithYou(const Situation& s, const std::string& who, const std::vector<Speaker>& speakers, std::string* why)
{
    if (!_stricmp(who.c_str(), "controlled")) return true;
    if (IsHeardWho(who))
    {
        Guard lk(g_lock);
        if (FindSpeakerFor(who)) return true;
        *why = std::string(ShownName(who)) + " is not here";
        return false;
    }
    const uint8_t bit = CastBit(who);
    if (!bit)
    {
        // someone named by the game's key: in the world
        const unsigned long key = strtoul(who.c_str(), nullptr, 10);
        for (const Speaker& sp : speakers)
            if (key && sp.key == key) return true;
        *why = std::string(ShownName(who)) + " is not here";
        return false;
    }
    if ((s.presentMask | s.inCutMask) & bit) return true;
    int cast = 0;
    while (cast < 7 && !((bit >> cast) & 1)) ++cast;
    bool inWorld = false;
    for (const Speaker& sp : speakers) inWorld = inWorld || sp.cast == cast;
    std::string reason = "not in the world";
    if (inWorld)
    {
        const int w = cast <= 2 ? s.presWhy[cast] : PresWith;
        reason = w == PresNotInWorld || w == PresUnreadable || w == PresTooFar || w == PresNotInParty || w == PresNotFollowing || w == PresFollowUnknown ||
                         w == PresSamePlace
                     ? PresenceWords(s, cast)
                     : std::string("not nearby");
    }
    *why = std::string(ShownName(who)) + " is not with you (" + reason + ")";
    return false;
}

// "times_annoyed + 1, mood = 'grumpy', clear met_hermit"
static std::string ChangesWords(const std::vector<VarChange>& list)
{
    std::string out;
    for (const VarChange& ch : list)
    {
        std::string one = ch.kind == ChSet ? ch.name + " = " + VarWords(ch.to)
                          : ch.kind == ChAdd ? ch.name + (ch.by < 0 ? " - " : " + ") + NumWords(fabs(ch.by))
                                             : "clear " + ch.name;
        out += (out.empty() ? "" : ", ") + one;
    }
    return out;
}

// WalkToLine with the situation, the automatic player's view and who is in the world given (the offline checks use it to
// compare a whole path with the web tool's own rules).
static WalkResult WalkFrom(const Conversation& c, int pc, int said, bool quiet, std::string* trail, std::string* lastTurn, const Situation& s,
                           const Director& d, const std::vector<Speaker>& speakers)
{
    WalkResult r;
    auto note = [&](const std::string& t) {
        if (quiet) return;
        Log("dialogue '%s': %s", c.name.c_str(), t.c_str());
        if (trail) AppendTrail(*trail, t);
        if (lastTurn) *lastTurn = t;
    };
    for (int guard = 0; pc >= 0 && pc < (int)c.prog.size() && guard < 4000; ++guard)
    {
        const ProgOp& op = c.prog[pc];
        if (op.kind == OpJump)
        {
            pc = op.arg;
            continue;
        }
        if (op.kind == OpLine)
        {
            ++pc;
            const int i = op.arg;
            if (i < 0 || i >= (int)c.steps.size()) continue;
            const ConvStep& st = c.steps[i];
            // a line that always plays, outside every branch: its speaker was needed to start (as before 0.8.0); whether they
            // are still near enough is checked when it is due (in the world, within hearing range)
            if (st.cond < 0 && !st.inBranch)
            {
                r.line = i;
                r.pc = pc;
                return r;
            }
            const std::string lineWords = "line " + std::to_string(i + 1);
            std::string away;
            const bool here = SpeakerWithYou(s, st.speaker, speakers, &away);
            if (st.cond < 0)
            {
                // a line without "only if" inside a branch: its speaker must be with you, else the dialogue stops there
                if (here)
                {
                    r.line = i;
                    r.pc = pc;
                    return r;
                }
                r.end = WalkEndMissing;
                r.endPath = st.path;
                r.why = away + ", and " + lineWords + " (" + ShownName(st.speaker) + "'s, " + st.where + ") has no 'only if' - the dialogue stops there";
                note("stopped at " + lineWords + ": " + away + " (a line without 'only if')");
                return r;
            }
            if (!here)
            {
                note(std::string("skipped ") + ShownName(st.speaker) + "'s line (" + lineWords + ": " + away + ")");
                continue;
            }
            std::string text, detail;
            if (!CondEval(d, c, st.cond, s, &speakers, &text, &detail))
            {
                note(std::string("skipped ") + ShownName(st.speaker) + "'s line (" + lineWords + ": only if " + text + " - no" + (detail.empty() ? "" : ", " + detail) + ")");
                continue;
            }
            if (!quiet) Log("dialogue '%s': %s's line (%s) plays: only if %s - yes", c.name.c_str(), ShownName(st.speaker), lineWords.c_str(), text.c_str());
            r.line = i;
            r.pc = pc;
            return r;
        }
        // a branch block: the first way whose condition holds
        if (op.arg < 0 || op.arg >= (int)c.blocks.size())
        {
            ++pc;
            continue;
        }
        const BranchBlock& b = c.blocks[op.arg];
        int took = -1;
        std::string tookText;
        for (size_t k = 0; k < b.ways.size() && took < 0; ++k)
        {
            std::string text, detail;
            if (CondEval(d, c, b.ways[k].cond, s, &speakers, &text, &detail))
            {
                took = (int)k;
                tookText = text;
            }
        }
        if (took >= 0)
        {
            const BranchWay& w = b.ways[took];
            note("took the branch '" + (w.label.empty() ? "If " + tookText : w.label) + "' (" + b.where + (w.label.empty() ? std::string() : ": if " + tookText) + ")");
            pc = w.start;
            continue;
        }
        if (b.hasElse)
        {
            note("took the branch '" + (b.elseLabel.empty() ? std::string("Otherwise") : b.elseLabel) + "' (" + b.where + ": none of the ways above it holds)");
            pc = b.elseStart;
            continue;
        }
        if (b.stopIfNone)
        {
            note("stopped: no branch matched (" + b.where + "; if none: stop)");
            r.end = WalkEndStop;
            r.endPath = b.path;
            r.why = said > 0 ? "no branch matched at " + b.where + " (if none: stop)" : "none of the ways of the branch at " + b.where + " holds";
            return r;
        }
        note("no branch matched (" + b.where + ") - carries on (if none: carry on)");
        pc = b.after;
    }
    r.end = WalkEndDone;
    if (said <= 0) r.why = "no line's conditions held";
    return r;
}

// (0.6.0) Who of the three is in the cutscene that plays (bit per Cast; CastInCutscene, each round while one plays).
static volatile LONG g_inCutMask = 0;

static WalkResult WalkToLine(const Conversation& c, int pc, int said, bool quiet, std::string* trail, std::string* lastTurn, bool inCutscene)
{
    if (inCutscene)
    {
        Situation s = g_now;
        s.inCutMask = (uint8_t)g_inCutMask;
        return WalkFrom(c, pc, said, quiet, trail, lastTurn, s, g_condDir, g_speakers);
    }
    return WalkFrom(c, pc, said, quiet, trail, lastTurn, g_now, g_condDir, g_speakers);
}

static void RunLineChanges(const Conversation& c, int line, std::vector<int>& done)
{
    if (line < 0 || line >= (int)c.steps.size() || c.steps[line].doList.empty()) return;
    if (std::find(done.begin(), done.end(), line) != done.end())
    {
        Log("dialogue '%s': line %d's changes were made already before the dialogue was cut off - not again", c.name.c_str(), line + 1);
        return;
    }
    done.push_back(line);
    for (const VarChange& ch : c.steps[line].doList)
    {
        VarValue before, after;
        const bool kept = ApplyChange(ch, &before, &after);
        Log("variable %s: %s -> %s (line %d of '%s')%s", ch.name.c_str(), VarWords(before).c_str(), VarWords(after).c_str(), line + 1, c.name.c_str(),
            kept ? "" : " - NOT kept: too many variables");
    }
}

// Every variable (flags too) a dialogue names: in its lines' and branches' conditions, its own conditions, what it changes.
static std::vector<std::string> VariablesOf(const Conversation& c)
{
    std::vector<std::string> out;
    auto add = [&](const std::string& n) {
        if (!n.empty() && std::find(out.begin(), out.end(), n) == out.end() && out.size() < 60) out.push_back(n);
    };
    for (const CondNode& n : c.conds)
        if (n.kind == CondVar) add(n.name);
    for (const Rule& r : c.whens)
    {
        for (const std::string& f : r.flagsSet) add(f);
        for (const std::string& f : r.flagsClear) add(f);
        for (const Rule::VarCheck& vc : r.varChecks) add(vc.name);
    }
    for (const std::string& f : c.rule.flagsSet) add(f);
    for (const std::string& f : c.rule.flagsClear) add(f);
    for (const Rule::VarCheck& vc : c.rule.varChecks) add(vc.name);
    for (const ConvStep& st : c.steps)
        for (const VarChange& ch : st.doList) add(ch.name);
    for (const std::string& f : c.rule.setFlags) add(f);
    for (const std::string& f : c.rule.clearFlags) add(f);
    for (const VarChange& ch : c.doList) add(ch.name);
    return out;
}

// The menu's picture of a dialogue's lines and branches (its details), with what holds right now. Background thread
// (BuildLive), for dialogues whose details are open.
struct TreeRow { int indent = 0; int mark = 0; std::string text, value; };   // mark: 0 plain, 1 holds / plays, 2 does not

static void TreeRows(const Director& d, const Conversation& c, const Situation& s, const std::vector<Speaker>& speakers, int from, int to, int indent,
                     std::vector<TreeRow>& out)
{
    for (int pc = from; pc < to && pc < (int)c.prog.size() && out.size() < 300;)
    {
        const ProgOp& op = c.prog[pc];
        if (op.kind == OpJump || op.arg < 0)
        {
            ++pc;
            continue;
        }
        if (op.kind == OpLine)
        {
            ++pc;
            if (op.arg >= (int)c.steps.size()) continue;
            const ConvStep& st = c.steps[op.arg];
            TreeRow r;
            r.indent = indent;
            r.text = "Line " + std::to_string(op.arg + 1) + " - " + ShownName(st.speaker) + ": " + (st.text.empty() ? "(no subtitle)" : Clip(st.text, 110));
            std::string away;
            const bool here = SpeakerWithYou(s, st.speaker, speakers, &away);
            if (st.cond >= 0)
            {
                std::string t, dt;
                const bool h = CondEval(d, c, st.cond, s, &speakers, &t, &dt);
                r.text += " - only if " + t;
                r.mark = h && here ? 1 : 2;
                r.value = !here ? "skipped now: " + away : h ? "plays now" + (dt.empty() ? std::string() : " (" + dt + ")") : "skipped now: no" + (dt.empty() ? std::string() : ", " + dt);
            }
            else if (st.inBranch && !here)
            {
                r.mark = 2;
                r.value = "the dialogue would stop here: " + away;
            }
            if (!st.doList.empty()) r.text += " - then " + ChangesWords(st.doList);
            out.push_back(r);
            continue;
        }
        if (op.arg >= (int)c.blocks.size())
        {
            ++pc;
            continue;
        }
        const BranchBlock& b = c.blocks[op.arg];
        TreeRow h;
        h.indent = indent;
        h.text = "Branch (" + b.where + "): the first way that holds plays, then the dialogue goes on after it";
        out.push_back(h);
        bool earlier = false;
        for (size_t k = 0; k < b.ways.size(); ++k)
        {
            std::string t, dt;
            const bool ok = CondEval(d, c, b.ways[k].cond, s, &speakers, &t, &dt);
            TreeRow w;
            w.indent = indent + 1;
            w.mark = ok && !earlier ? 1 : 2;
            w.text = (b.ways[k].label.empty() ? std::string() : "'" + b.ways[k].label + "' - ") + "if " + t;
            w.value = ok ? (earlier ? "yes, but a way above it is taken first" : dt.empty() ? std::string("yes - taken now") : "yes - taken now (" + dt + ")")
                         : "no" + (dt.empty() ? std::string() : " - " + dt);
            out.push_back(w);
            earlier = earlier || ok;
            const int end = (k + 1 < b.ways.size() ? b.ways[k + 1].start : b.hasElse ? b.elseStart : b.after) - 1;
            TreeRows(d, c, s, speakers, b.ways[k].start, end, indent + 2, out);
        }
        TreeRow e;
        e.indent = indent + 1;
        if (b.hasElse)
        {
            e.mark = earlier ? 2 : 1;
            e.text = b.elseLabel.empty() ? std::string("Otherwise") : "'" + b.elseLabel + "' - otherwise";
            e.value = earlier ? "not now (a way above it holds)" : "taken now (none of the ways above it holds)";
            out.push_back(e);
            TreeRows(d, c, s, speakers, b.elseStart, b.after - 1, indent + 2, out);
        }
        else
        {
            e.mark = earlier ? 0 : 2;
            e.text = b.stopIfNone ? "If none of these holds: the dialogue stops here" : "If none of these holds: it carries on after the branch";
            if (!earlier) e.value = b.stopIfNone ? "none holds now - it would stop here" : "none holds now - it would carry on";
            out.push_back(e);
        }
        pc = b.after;
    }
}

static bool TriggerAvailable(int trig)
{
    const SenseApi& a = g_sense;
    switch (trig)
    {
    case TrigEnterRegion: case TrigLeaveRegion: return a.region;
    case TrigCombatStart: case TrigCombatEnd: case TrigInCombat: return a.battle;
    case TrigKnowledge: return a.knowledge;
    case TrigQuestStarted: case TrigQuestCompleted: return a.story;
    case TrigInspect: return a.inspect;
    case TrigIdle: return a.floor;
    case TrigBountyPickup: case TrigBountyLoad: return a.bounty;
    case TrigLineHeard: return g_holdApi.lines;
    case TrigCutscene: return a.stageMap && a.whyStage;
    case TrigInCutscene: return a.stageMap && a.whyStage && g_holdApi.lines;
    case TrigInteraction: return a.pet;
    case TrigWeather: return a.weather;
    case TrigDayPhase: return a.daytime;
    case TrigTemperature: return a.temperature && a.tempTables >= 0;   // not while the game's tables have failed their check
    case TrigVisione: return a.visione && a.visTables >= 0;            // the same for the game's special-mode table
    default: return true;
    }
}

// ---- the other checks, shared by the automatic player and the menu --------------------------------

// How often it may play: null when it may play again, else why not (plain words). Expects g_lock.
static const char* RepeatBlockLocked(const Director& d, const Conversation& c)
{
    if (c.rule.repeatMode == RepeatAlways) return nullptr;
    if (!d.playthrough) return "the playthrough is not recognised yet, so it cannot be remembered";
    const int count = PlayedCount(c.id);
    if (c.rule.repeatMode == RepeatOnce && count >= 1) return "already played in this playthrough";
    if (c.rule.repeatMode == RepeatLimited && count >= c.rule.times) return "played as often as allowed";
    return nullptr;
}

static const char* RepeatBlock(const Director& d, const Conversation& c)
{
    if (c.rule.repeatMode == RepeatAlways) return nullptr;
    Guard lk(g_lock);
    return RepeatBlockLocked(d, c);
}

// Milliseconds until its own wait between two plays is over (0 = it may play). Rotations use their own wait.
static DWORD WaitLeftMs(const Director& d, const Conversation& c, DWORD now)
{
    const int sec = c.isRotation ? c.groupCooldownSec : c.rule.cooldownSec;
    auto it = d.lastTryAt.find(c.id);
    if (it == d.lastTryAt.end() || sec <= 0) return 0;
    const DWORD gone = now - it->second, wait = (DWORD)sec * 1000;
    return gone < wait ? wait - gone : 0;
}

static std::string Countdown(DWORD ms)
{
    const DWORD s = (ms + 999) / 1000;
    char buf[32];
    if (s >= 3600) sprintf_s(buf, "%lu:%02lu:%02lu", s / 3600, s / 60 % 60, s % 60);
    else sprintf_s(buf, "%lu:%02lu", s / 60, s % 60);
    return buf;
}

// May this conversation take its turn in a rotation, as far as its own switches, repeat limit, wait and conditions go?
static const char* MemberBlock(const Director& d, const Conversation& c, const Situation& s, DWORD now)
{
    if (!c.enabled) return "switched off in the web tool";
    if (c.steps.empty()) return "it has no lines";
    {
        Guard lk(g_lock);
        if (IsDisabledByPlayer(c.id)) return "switched off by you";
    }
    if (const char* r = RepeatBlock(d, c)) return r;
    if (WaitLeftMs(d, c, now) > 0) return "it played a moment ago (its own wait)";
    const char* why = "";
    if (!EvalWhen(d, c.rule, s, &why, nullptr, nullptr, &c.id)) return why;
    if (c.branching)
    {
        std::vector<Speaker> sp;
        {
            Guard lk(g_lock);
            sp = g_speakers;
        }
        const WalkResult w = WalkFrom(c, 0, 0, true, nullptr, nullptr, s, d, sp);
        if (w.line < 0) return "it has nothing to say right now (no branch or line condition holds)";
    }
    return nullptr;
}

static bool MemberCanPlay(const Director& d, const Conversation& c, const Situation& s, DWORD now)
{
    return MemberBlock(d, c, s, now) == nullptr;
}

// (0.9.1, CONTRACT.md 6m) May a rotation with "ifPickCannotPlay": "wait" land on this backup - could it still play some day? Left
// out are only those switched off (in the web tool or in the game), with no lines, or whose repeat limit is used up (once /
// up to N reached). Its own wait, conditions, speakers and chance are checked after the landing. A playthrough not recognised
// yet uses nothing up (the check after the landing says it cannot be remembered). Null when it may be landed on, else why not.
static const char* LandBlock(const Director& d, const Conversation& c)
{
    if (!c.enabled) return "switched off in the web tool";
    if (c.steps.empty()) return "it has no lines";
    Guard lk(g_lock);
    if (IsDisabledByPlayer(c.id)) return "switched off by you";
    if (d.playthrough)
        if (const char* r = RepeatBlockLocked(d, c)) return r;
    return nullptr;
}

// Of the members that can play now, the ones with the highest priority (0.7.10): only they take part in the pick. Without
// differing priorities that is every member that can play, as before.
static std::vector<const Conversation*> PreferredMembers(const std::vector<const Conversation*>& can)
{
    std::vector<const Conversation*> best;
    for (const Conversation* c : can)
    {
        if (!best.empty() && c->rule.priority < best[0]->rule.priority) continue;
        if (!best.empty() && c->rule.priority > best[0]->rule.priority) best.clear();
        best.push_back(c);
    }
    return best;
}

// ---- a rotation member that keeps its own start (0.9.0, CONTRACT.md 6l) ----------------------------------------------
//
// The user's rule: a dialogue's own start is respected; the more particular rule wins; the rotation is only the backup when
// nothing particular can play. A particular member (the same kind of start as its rotation, narrower) and an own member (another
// kind) are started by their own start like any dialogue; their rotation adds its conditions and its on/off switches.

static const Conversation* FindConv(const Director& d, const std::string& id);

static bool KeepsOwnStart(const Conversation& c) { return !c.isRotation && !c.rotation.empty() && c.role != RoleBackup; }

// What its rotation adds to a particular or own member: the rotation must be in the file and switched on (in the web tool and
// in the game), and its conditions must hold. "Start when its rotation picks it", the rotation's own kind of start, its chance
// and its own wait do not apply. Null when nothing holds it back (or it keeps no own start); else why, in plain words, with
// *cond telling a condition from a switch. `rotOut`: its rotation, when found.
static const char* RotationRuleBlock(const Director& d, const Conversation& c, const Situation& s, bool* cond, const Conversation** rotOut = nullptr)
{
    *cond = false;
    if (rotOut) *rotOut = nullptr;
    if (!KeepsOwnStart(c)) return nullptr;
    const Conversation* rot = FindConv(d, c.rotation);
    if (!rot || !rot->isRotation) return "its rotation is not in the dialogues file";
    if (rotOut) *rotOut = rot;
    {
        Guard lk(g_lock);
        if (!rot->enabled) return "its rotation is switched off in the web tool";
        if (IsDisabledByPlayer(rot->id)) return "its rotation is switched off by you";
    }
    const char* why = "";
    if (!EvalWhen(d, rot->rule, s, &why))
    {
        *cond = true;
        return why;
    }
    return nullptr;
}

// ---- reactions to an event (0.7.11) ----------------------------------------------------------------------------------
//
// The user's rule: a line reacting to a Visione memory, a finished quest or a beaten boss plays right after it - it matters
// most in that moment. So a reaction is held back neither by the gap between automatic dialogues nor by the quiet time after
// the game talked; once the player is back in the game (no hold, no game talk) it waits only kReactionSettleMs. It still
// never starts during a hold, waits for a dialogue of ours that plays, and goes ahead of every other dialogue waiting.

static const DWORD kReactionSettleMs = 1500;
// (0.5.1) An answer to a scene's line has waited for that line to leave the screen, long after the voice: nobody comes back from
// a menu or a load then, so it goes as soon as the line is gone (seen 2026-12-24: every answer came 1.3 s after that).
static const DWORD kAnswerSettleMs = 250;
static const DWORD kAfterCutsceneMs = 60000;      // a dialogue for the end of a cutscene that finds no quiet moment for so long is dropped
static const char* const kSettleWords = "back in the game a moment ago";
static const char* const kReactionFirst = "a reaction to an event goes first";

static int ReactionKind(int trig)
{
    if (trig == TrigBountyPickup) return EventPickup;
    if (trig == TrigBountyLoad) return EventLoad;
    if (trig == TrigInteraction) return EventPet;
    if (trig == TrigLineHeard) return EventHeard;
    if (trig == TrigCutscene) return EventCutscene;
    if (trig == TrigInCutscene) return EventInCutscene;
    return trig == TrigVisione ? EventVisione : trig == TrigQuestCompleted ? EventQuest : EventNone;
}

// "the quest 'Dawn' being finished", "the quest step 'Slay the beast' being finished"
static std::string FinishedWords(int kind, uint32_t key)
{
    if (const char* n = StoryNameOf(kind, key)) return std::string(kind ? "the quest step '" : "the quest '") + n + "' being finished";
    return StoryLabel(kind, key) + " being finished";
}

// What a pick of this kind of start reacts to: the event being handled, or (asked by hand) its kind.
static std::string ReactionWhat(const Director& d, int kind)
{
    if (d.eventKind == kind && !d.eventWhat.empty()) return d.eventWhat;
    if (kind == EventPickup) return "picking up an outlaw";
    if (kind == EventLoad) return "loading an outlaw onto your mount";
    if (kind == EventPet) return "petting an animal";
    if (kind == EventHeard) return "what someone said";
    if (kind == EventCutscene || kind == EventInCutscene) return "a cutscene";
    return kind == EventVisione ? "a Visione memory" : "a finished quest";
}

// (0.6.0) What a start of this kind makes of the dialogue now: one for a moment in a cutscene, started "as if its moment came" while
// none of the story plays, is an ordinary dialogue.
static int EventKindNow(const Director& d, int trig)
{
    const int kind = ReactionKind(trig);
    return kind == EventInCutscene && !d.cutNow ? EventNone : kind;
}

// (0.5.0) What a pick reacts to and until when it may start. For the end of a cutscene: a minute of play.
static void SetHeard(const Director& d, Waiting& w, bool stopLine);
static void SetMoment(const Director& d, Waiting& w, bool stopLine)
{
    if (w.event == EventHeard) SetHeard(d, w, stopLine);
    if (w.event == EventCutscene) w.goodUntil = ConvNow() + kAfterCutsceneMs;
    if (w.event == EventInCutscene && d.cutNow)
    {
        w.cut = *d.cutNow;
        w.heard = d.cutLine ? *d.cutLine : HeardLine();
    }
}

// (0.5.0) What a pick started by "when someone says something" answers, and when it may: right after the voice, or at once when it
// takes the line's place. "As if its moment came" takes the last line heard.
static void SetHeard(const Director& d, Waiting& w, bool stopLine)
{
    const DWORD now = ConvNow();
    if (d.heardNow) w.heard = *d.heardNow;
    else
    {
        Guard lk(g_lock);
        w.heard = g_heardLog.empty() || now - g_heardLog[0].at > kHeardPersonMs ? HeardLine() : g_heardLog[0];
        w.eventWhat = w.heard.file.empty() ? std::string("what someone said") : HeardWords(w.heard);
        w.notBefore = now;
        w.goodUntil = now + kAnswerWithinMs;
        w.stopLine = false;
        return;
    }
    const bool remark = w.heard.style == layout::kStyleAmbient;
    w.stopLine = stopLine && remark;                 // a scene's lines are never cut off
    w.notBefore = w.stopLine ? now : w.heard.at + HeardVoiceMs(w.heard) + kAfterVoiceMs;
    w.goodUntil = w.stopLine ? w.heard.at + kReplaceWithinMs : w.notBefore + (remark ? kAnswerWithinMs : kAnswerStoryMs);
}

// " as a reaction to 'Mother and Son' - starts right away, ahead of the usual gap" (the decision's ending); " in the 2nd cutscene of
// '...', 4.5 s after the line '...' begins - said there, over the cutscene" (0.6.0)
static std::string ReactionNote(const Director& d, int kind, const std::string& what, const Situation& s)
{
    if (kind == EventInCutscene) return " in " + what + ", " + d.cutWhen + " - said there, over the cutscene";
    bool playing;
    {
        Guard lk(g_lock);
        playing = g_play.active && !PlayTrying();
    }
    const char* when = playing ? "starts right after the dialogue playing now" : s.inWorld && !s.holding ? "starts right away" : "starts as soon as you're back in the game";
    return " as a reaction to " + what + " - " + when + ", ahead of the usual gap";
}

// (0.9.2, CONTRACT.md 6n) Trigger-local prerequisites (multi-step boss_defeated on a multi-trigger dialogue): checked only
// when this specific start fires, so they never block the dialogue's other starts.
static int BountyRange(const Director& d, const Conversation& c, int trig, const Conversation* rot = nullptr)
{
    if (trig != TrigBountyPickup && trig != TrigBountyLoad) return kBountyDefaultM;
    if (!rot && KeepsOwnStart(c)) rot = FindConv(d, c.rotation);
    const int mask = trig == TrigBountyPickup ? 1 : 2;
    const bool own = (c.rule.bountyCarry & mask) != 0;
    if (rot && (rot->rule.bountyCarry & mask))
        return own ? std::min(c.rule.bountyMaxDistance, rot->rule.bountyMaxDistance) : rot->rule.bountyMaxDistance;
    return own ? c.rule.bountyMaxDistance : kBountyDefaultM;
}

static bool EvalTriggerReq(const Trigger& tr, const Situation& s, const char** why, int range)
{
    if ((tr.trig == TrigBountyPickup && !s.onBack.nearPlayer(range)) || (tr.trig == TrigBountyLoad && !s.onMount.nearPlayer(range)))
    {
        if (why) *why = "the outlaw is no longer being carried nearby";
        return false;
    }
    if (tr.reqMDone.empty() && tr.reqQDone.empty()) return true;
    if (!s.hasStory)
    {
        if (why) *why = "the story progress cannot be read";
        return false;
    }
    for (uint32_t k : tr.reqMDone)
        if (MissionStateOf(s, k) != layout::kStateDone)
        {
            if (why) *why = "not all required steps of that trigger are done yet";
            return false;
        }
    for (uint32_t k : tr.reqQDone)
        if (QuestStateOf(s, k) != layout::kStateDone)
        {
            if (why) *why = "not all required quests of that trigger are done yet";
            return false;
        }
    return true;
}

// (0.5.1) A scene's line is said once: when it comes while the answer to the one before is still waiting or being said, its own
// answer waits its turn (seen in game 2026-12-24: Bastier's second line fell into Damiane's first reply and was lost, and the
// replies after it were one behind). Shouts and remarks come by the dozen: those are still let go.
static bool StoryLine(const HeardLine* h) { return h && h->number && h->style != layout::kStyleAmbient; }
static bool AnswersAnotherLine(const Waiting& w, const HeardLine* h)
{
    return w.event == EventHeard && StoryLine(h) && StoryLine(&w.heard) && w.heard.number != h->number;
}

static bool AlreadyActiveOrWaiting(const Director& d, const std::string& id)
{
    for (const Waiting& w : d.waiting)
        if (w.id == id) return true;
    Guard lk(g_lock);
    if (g_play.active && g_play.conv.id == id) return true;
    if (g_cut.active && g_cut.conv.id == id) return true;
    return false;
}

// A rotation's moment came: its own conditions and chance are checked once, then one member is picked. From 0.7.11 every
// order goes by rounds: only members that can play and have not had their turn this round are picked from (a new round
// when all that can play have had one); of those the highest priority goes first (0.7.10: the highest priority of all that
// can play, every time), and the order works among them. The pick counts as a normal turn.
// (0.9.0, CONTRACT.md 6l) Only its backups take part: a particular or own member plays at its own start, takes no turn and is
// never picked here. When a particular member went first for this same event, no backup is picked. A backup's own chance counts:
// one whose roll misses is passed over this time, like one whose conditions do not hold.
// (0.9.1, CONTRACT.md 6m) A rotation set to "wait" (ifPickCannotPlay) lands by the same rules (rounds, priority, order) among
// every backup that could still play some day (LandBlock), then checks the landed one like any pick (its own wait, conditions,
// everyone who speaks there, its own chance). If it cannot play, nothing plays this time: its turn counts as had (it goes into
// `used`, as a play would), it is not counted as played and its own memory and wait do not change; an "every so often"
// rotation's timer starts again as after a pick, a reaction to an event is over. The rotation's own wait does not start (nothing
// played).
// (0.9.2, CONTRACT.md 6n) A multi-start member with `alsoBackup` takes part here as a backup in addition to its own starts
// (skipped if already waiting/playing via one of its own starts).
static void FireRotation(Director& d, const Conversation& rot, const Situation& s, const AutoSettings& set, DWORD now, bool forced)
{
    const int how = forced ? HowTest : HowAuto;
    for (const Waiting& w : d.waiting)
    {
        if (w.rotation == rot.id) return;
        if (!forced && w.ahead == rot.id && w.eventSeq == d.eventSeq)
        {
            const std::string what = "no backup this time: '" + w.name + "' was made for this moment and goes first";
            return Decide(d, rot, what.c_str());
        }
    }
    {
        Guard lk(g_lock);
        // its backup playing (a particular or own member playing via its own start holds nothing back: 0.9.0)
        if (g_play.active && (g_play.pickedBy == rot.id || (g_play.conv.rotation == rot.id && !KeepsOwnStart(g_play.conv))) &&
            (forced || !StoryLine(d.heardNow))) return;
        if (g_cut.active && g_cut.pickedBy == rot.id) return;    // its pick was cut off by the game and waits to play again (0.7.8)
        if (!rot.enabled || IsDisabledByPlayer(rot.id) || (g_player.disabledTrig & (1u << rot.rule.trig)) || (g_player.disabledTrig & (1u << TrigRotation))) return;
    }
    if (!forced && WaitLeftMs(d, rot, now) > 0) return;
    const char* why = "";
    if (!EvalTriggerReq(rot.rule, s, &why, 5000) || !EvalWhen(d, rot.rule, s, &why))
    {
        if (forced || (rot.rule.trig != TrigIdle && rot.rule.trig != TrigInterval && rot.rule.trig != TrigInCombat))
        {
            char what[120];
            sprintf_s(what, "skipped: %s", why);
            Decide(d, rot, what, PlayConditions, how, why);
        }
        return;
    }
    const int chance = rot.rule.chance * set.chanceScale / 100;
    if (chance < 100 && Roll100(d) >= chance) return Decide(d, rot, "skipped: chance", PlayChance, how);

    // `can`: the backups that take part in the pick - "another": those that can play right now; "wait" (0.9.1): every one that
    // could still play some day (the landed one is checked after the pick)
    const bool waitMode = rot.ifCannot == IfCannotWait;
    std::vector<const Conversation*> can;
    int missed = 0;                                      // (0.9.0) backups passed over this time by their own chance
    auto mem = d.members.find(rot.id);
    if (mem != d.members.end())
        for (int i : mem->second)
        {
            const Conversation& mc = d.convs[i];
            if (!IsRotationBackup(mc)) continue;
            if (!EvalTriggerReq(rot.rule, s, &why, BountyRange(d, mc, rot.rule.trig, &rot))) continue;
            if (waitMode)
            {
                if (!LandBlock(d, mc)) can.push_back(&mc);
                continue;
            }
            if (mc.alsoBackup && AlreadyActiveOrWaiting(d, mc.id)) continue;
            if (!MemberCanPlay(d, mc, s, now)) continue;
            if (mc.rule.chance < 100)                    // (0.9.0) its own chance (100 % is never rolled, as before)
            {
                const int mch = std::min(100, mc.rule.chance * set.chanceScale / 100);
                if (mch < 100 && Roll100(d) >= mch)
                {
                    ++missed;
                    char what[200];
                    sprintf_s(what, "passed over this time by the rotation '%.60s': its own chance (%d %%) did not come up", rot.name.c_str(), mch);
                    Decide(d, mc, what);
                    continue;
                }
            }
            can.push_back(&mc);
        }
    if (can.empty())
    {
        const std::string why = waitMode ? std::string("none of its dialogues can play any more (each one is switched off, has played as often as it may, or has no lines)")
                                : missed ? "none of its dialogues can play right now (" + std::to_string(missed) + " passed over by their own chance)"
                                         : std::string("none of its dialogues can play right now");
        return Decide(d, rot, ("its moment came, but " + why).c_str(), PlayConditions, how, why.c_str());
    }
    // (0.7.11, the user's rule: a higher priority "must give way if already recently played") The pick is made among the
    // members that can play and have not had their turn in the rotation's current round - in every order; when each one
    // that can play has had its turn, a new round starts (the last speaker does not open it if there is a choice). Of those,
    // the highest priority goes first, so a priority-2 member plays first in a round and the others get their turns before
    // it comes again. (0.7.10 let the highest priority win every time.)
    std::vector<std::string> used;
    {
        Guard lk(g_lock);
        if (const std::vector<std::string>* t = TurnsOf(rot.id, false)) used = *t;
        // (0.5.1) picked again while its last pick is still being said (the next story line): that one has had its turn
        if (g_play.active && g_play.pickedBy == rot.id && !HasId(used, g_play.conv.id)) used.push_back(g_play.conv.id);
    }
    const std::string last = used.empty() ? std::string() : used.back();
    std::vector<const Conversation*> fresh;
    for (const Conversation* c : can)
        if (!HasId(used, c->id)) fresh.push_back(c);
    const int hadTurn = (int)(can.size() - fresh.size());
    const bool newRound = fresh.empty();
    if (newRound)
    {
        {
            Guard lk(g_lock);
            if (std::vector<std::string>* t = TurnsOf(rot.id, false)) t->clear();
        }
        InterlockedExchange(&g_memDirty, 1);
        for (const Conversation* c : can)
            if (can.size() == 1 || c->id != last) fresh.push_back(c);
    }
    const std::vector<const Conversation*> best = PreferredMembers(fresh);
    const bool preferred = best.size() < fresh.size();   // some that have not had their turn have a lower priority: they wait
    const Conversation* pick = nullptr;
    if (rot.order == OrderInTurn)
    {
        // the first one after the member that played last, in the order they are listed
        std::vector<const Conversation*> all;
        if (mem != d.members.end())
            for (int i : mem->second)
                if (IsRotationBackup(d.convs[i])) all.push_back(&d.convs[i]);
        size_t start = 0;
        for (size_t i = 0; i < all.size(); ++i)
            if (!last.empty() && all[i]->id == last) start = i + 1;
        for (size_t k = 0; k < all.size() && !pick; ++k)
        {
            const Conversation* c = all[(start + k) % all.size()];
            if (std::find(best.begin(), best.end(), c) != best.end()) pick = c;
        }
    }
    else pick = best[d.testDice ? 0 : Roll100(d) * 131u % best.size()];
    if (waitMode)
    {
        // (0.9.1, CONTRACT.md 6m) the landed one is checked like any pick: its own wait, conditions and who speaks, its own chance
        int result = PlayConditions;
        std::string why;
        if (pick->alsoBackup && AlreadyActiveOrWaiting(d, pick->id)) why = "it is already waiting or playing";
        else if (const char* rep = RepeatBlock(d, *pick))
        {
            result = PlayLimit;
            why = rep;
        }
        else if (WaitLeftMs(d, *pick, now) > 0)
        {
            result = PlayLimit;
            why = "its own wait: it played a moment ago";
        }
        else if (const char* block = MemberBlock(d, *pick, s, now)) why = block;
        else if (pick->rule.chance < 100)
        {
            const int mch = std::min(100, pick->rule.chance * set.chanceScale / 100);
            if (mch < 100 && Roll100(d) >= mch)
            {
                result = PlayChance;
                why = "chance";
            }
        }
        if (!why.empty())
        {
            // nothing plays this time: its turn counts as had; it is not counted as played, and its own wait does not start
            {
                Guard lk(g_lock);
                NoteTurn(rot.id, pick->id);
            }
            if (rot.rule.trig == TrigInterval) d.nextDue[rot.id] = ClockNow(d, now) + RandBetween(d, rot.rule.minSec, rot.rule.maxSec);
            const std::string what = "landed on '" + pick->name + "', which could not play (" + why + ") - nothing this time; it waits for its next moment (its turn is used)";
            Decide(d, rot, what.c_str());
            Guard lk(g_lock);
            NotePlay(pick->id, pick->name, rot.id, how, result, "'" + rot.name + "' " + what);   // its history and the rotation's "Latest plays"
            return;
        }
    }
    Waiting w;
    w.id = pick->id;
    w.name = pick->name;
    w.firedAt = now;
    w.blockedBy[0] = 0;
    w.rotation = rot.id;
    w.how = how;
    w.event = EventKindNow(d, rot.rule.trig);
    w.bountyRange = BountyRange(d, *pick, rot.rule.trig, &rot);
    if (w.event)
    {
        if (w.event == EventPickup || w.event == EventLoad) w.bounty = w.event == EventPickup ? s.onBack : s.onMount;
        w.eventWhat = ReactionWhat(d, w.event);
        w.firedReal = ConvNow();
        SetMoment(d, w, rot.rule.stopLine);
    }
    d.waiting.push_back(w);
    char what[360], round[120] = "";
    const char* could = waitMode ? "it could land on" : "that could play";   // (0.9.1) "wait": every one that could still play some day
    if (newRound && can.size() > 1) sprintf_s(round, ", opening a new round (every one %s had had its turn)", could);
    else if (hadTurn > 0) sprintf_s(round, " (%d %s %s had %s turn this round)", hadTurn, could, hadTurn == 1 ? "has" : "have", hadTurn == 1 ? "its" : "their");
    if (preferred)
        sprintf_s(what, "picked by the rotation '%.60s' ahead of %d other%s %s (its priority %d is the highest among those that haven't had a turn this round)%s%s",
                  rot.name.c_str(), (int)(fresh.size() - best.size()), fresh.size() - best.size() == 1 ? "" : "s", could, pick->rule.priority,
                  newRound && can.size() > 1 ? round : "", w.event ? "," : "; waiting for a quiet moment");
    else sprintf_s(what, "picked by the rotation '%.60s'%s%s", rot.name.c_str(), round, w.event ? "" : "; waiting for a quiet moment");
    Decide(d, *pick, w.event ? (what + ReactionNote(d, w.event, w.eventWhat, s)).c_str() : what);
}

// A trigger fired for this conversation: should it wait for a quiet moment? `forced` = asked by hand
// ("pretend its trigger just fired"): the repeat limit and the cooldown are left out, the rest applies.
// (0.9.0, CONTRACT.md 6l) A rotation member that keeps its own start comes here by that start: its own rules as for any
// dialogue, plus its rotation's switches and conditions (RotationRuleBlock). Of the particular members of one rotation that
// fire for the same event, one waits: the highest priority, then the rotation's order (in turn: the one listed first; else at
// random); its rotation then picks no backup for that event (FireRotation).
// (0.9.2, CONTRACT.md 6n) `trigIdx` names which start fired (0 = primary, 1.. = extraTriggers[i-1]). Inclusive OR: if the
// dialogue is already waiting, playing or cut off, a second start does not queue it again (though an ordinary wait is promoted
// to a reaction if a reaction start fires). Each start rolls chance fresh if the first missed.
// (0.5.0) Does this rule name the scene that has the player now ("only during these scenes")?
static bool NamesSceneHere(const Rule& r, const Situation& s)
{
    if (!r.scenesAsked) return false;
    for (const SceneNow& x : s.scenes)
        if (x.now && x.hasYou && HasId(r.scenes, kScenes[x.scene].scene)) return true;
    return false;
}

// In the part of a scene you walk through (hold.inc NoteScenePlay) only dialogues meant for it start: one that names the scene,
// itself or by its rotation, or that answers what someone said there or the end of its cutscene.
static bool ForThisScene(const Director& d, const Conversation& c, const std::string& pickedBy, int event, const Situation& s)
{
    if (event == EventHeard || event == EventCutscene || NamesSceneHere(c.rule, s)) return true;
    const std::string& rotId = pickedBy.empty() ? c.rotation : pickedBy;
    const Conversation* rot = rotId.empty() ? nullptr : FindConv(d, rotId);
    return rot && NamesSceneHere(rot->rule, s);
}

// The same for the one the game cut off. Expects g_lock.
static bool CutOffForThisScene(const Director& d, const Situation& s)
{
    if (!g_cut.active) return false;
    const Conversation* rot = g_cut.pickedBy.empty() ? nullptr : FindConv(d, g_cut.pickedBy);
    const int trig = rot ? rot->rule.trig : TriggerAt(g_cut.conv, std::min(g_cut.trigIdx, TriggerCount(g_cut.conv) - 1)).trig;
    return ForThisScene(d, g_cut.conv, g_cut.pickedBy, ReactionKind(trig), s);
}

// Is there such a dialogue, or one of ours playing or started by hand? Expects g_lock; background thread.
static bool ScenePlayWanted(const Director& d, const Situation& s)
{
    if (!s.exclusiveStage || s.cutscene) return false;
    if (g_play.active || CutOffForThisScene(d, s)) return true;
    for (const Waiting& w : d.waiting)
        if (w.event == EventHeard || w.event == EventCutscene) return true;
    for (const Conversation& c : d.convs)
        if (c.enabled && NamesSceneHere(c.rule, s) && !IsDisabledByPlayer(c.id)) return true;
    return false;
}

static void Fire(Director& d, const Conversation& c, const Situation& s, const AutoSettings& set, DWORD now, bool forced, int trigIdx = 0)
{
    if (c.isRotation) return FireRotation(d, c, s, set, now, forced);
    if (trigIdx < 0 || trigIdx >= TriggerCount(c)) trigIdx = 0;
    const int how = forced ? HowTest : HowAuto;
    const Rule& r = c.rule;
    const Trigger& tr = TriggerAt(c, trigIdx);
    const int trRole = TriggerRoleAt(c, trigIdx);
    const int evKind = EventKindNow(d, tr.trig);
    const HeardLine* const said = evKind == EventHeard && !forced ? d.heardNow : nullptr;
    for (Waiting& w : d.waiting)
        if (w.id == c.id && !AnswersAnotherLine(w, said))
        {
            // (0.9.2, CONTRACT.md 6n) already waiting: never queue a second time; if this second start is a reaction and the
            // queued wait is ordinary, promote it to a reaction (provided this start is on and its local prereqs hold)
            // (0.6.0: a moment in a cutscene goes ahead of whatever else it waited for: that would come after the cutscene)
            if (evKind != EventNone && (w.event == EventNone || (evKind == EventInCutscene && w.event != EventInCutscene)))
            {
                bool trigOff = false;
                {
                    Guard lk(g_lock);
                    trigOff = (g_player.disabledTrig & (1u << tr.trig)) != 0;
                }
                const char* reqWhy = "";
                if (!trigOff && EvalTriggerReq(tr, s, &reqWhy, BountyRange(d, c, tr.trig)))
                {
                    w.event = evKind;
                    if (evKind == EventPickup || evKind == EventLoad) w.bounty = evKind == EventPickup ? s.onBack : s.onMount;
                    w.bountyRange = BountyRange(d, c, tr.trig);
                    w.eventWhat = ReactionWhat(d, evKind);
                    w.firedReal = ConvNow();
                    w.trigIdx = trigIdx;
                    SetMoment(d, w, tr.stopLine);
                    if (trRole == RoleParticular && !c.rotation.empty())
                    {
                        w.ahead = c.rotation;
                        w.eventSeq = d.eventSeq;
                    }
                    if (evKind == EventInCutscene) Decide(d, c, ("already waiting; its moment came" + ReactionNote(d, evKind, w.eventWhat, s)).c_str());
                    else Decide(d, c, ("already waiting; promoted to a reaction to " + w.eventWhat + " - starts ahead of the usual gap").c_str());
                }
            }
            return;
        }
    {
        Guard lk(g_lock);
        if (g_play.active && g_play.conv.id == c.id && !StoryLine(said)) return;
        if (g_cut.active && g_cut.conv.id == c.id && !StoryLine(said)) return;       // cut off by the game, it waits to play again (0.7.8)
        if (!c.enabled || IsDisabledByPlayer(c.id) || (g_player.disabledTrig & (1u << tr.trig))) return;
    }
    if (c.steps.empty()) return;
    // (0.9.0) its rotation switched off (in the web tool or in the game): silent, like its own switch
    bool rotCond = false;
    const Conversation* rot = nullptr;
    const char* rotBlock = RotationRuleBlock(d, c, s, &rotCond, &rot);
    if (rotBlock && !rotCond) return;
    if (!forced)
    {
        if (const char* rep = RepeatBlock(d, c))
        {
            char what[160];
            sprintf_s(what, "skipped: %s", rep);
            return Decide(d, c, what, PlayLimit, how, rep);
        }
        if (WaitLeftMs(d, c, now) > 0) return;
    }
    const char* why = "";
    const bool reqOk = EvalTriggerReq(tr, s, &why, BountyRange(d, c, tr.trig));
    const bool own = reqOk && EvalWhen(d, r, s, &why, nullptr, nullptr, &c.id);
    if (!own || rotBlock)
    {
        if (forced || (tr.trig != TrigIdle && tr.trig != TrigInterval && tr.trig != TrigInCombat))
        {
            char what[200], reason[200];
            if (own) sprintf_s(reason, "%s (a condition of its rotation '%.60s')", rotBlock, rot ? rot->name.c_str() : "");
            else strcpy_s(reason, why);
            sprintf_s(what, "skipped: %s", reason);
            Decide(d, c, what, PlayConditions, how, reason);
        }
        return;
    }
    const int chance = r.chance * set.chanceScale / 100;
    if (chance < 100 && Roll100(d) >= chance) return Decide(d, c, "skipped: chance", PlayChance, how);
    // (0.9.0) one particular member of a rotation per event: the highest priority, then the rotation's order among equals
    int ties = 1;
    if (trRole == RoleParticular && rot)
        for (size_t i = 0; i < d.waiting.size(); ++i)
        {
            Waiting& x = d.waiting[i];
            if (x.ahead != c.rotation || x.eventSeq != d.eventSeq) continue;
            const Conversation* xc = FindConv(d, x.id);
            const int xp = xc ? xc->rule.priority : -100000;
            bool replace;
            if (r.priority != xp) replace = r.priority > xp;
            else
            {
                ties = ++x.ties;
                replace = rot->order != OrderInTurn && !d.testDice && Roll100(d) % ties == 0;
            }
            char what[320];
            if (!replace)
            {
                if (r.priority != xp)
                    sprintf_s(what, "not started: '%.60s' was also made for this moment and goes first (priority %d there, %d here)", x.name.c_str(), xp, r.priority);
                else
                    sprintf_s(what, "not started: '%.60s' was also made for this moment and goes first (the same priority; %s)", x.name.c_str(),
                              rot->order == OrderInTurn ? "it is listed first in the rotation" : "picked at random");
                return Decide(d, c, what);
            }
            if (xc)
            {
                if (r.priority != xp)
                    sprintf_s(what, "passed over: '%.60s' was also made for this moment and goes first (priority %d there, %d here)", c.name.c_str(), r.priority, xp);
                else sprintf_s(what, "passed over: '%.60s' was also made for this moment and goes first (the same priority; picked at random)", c.name.c_str());
                Decide(d, *xc, what);
            }
            if (r.priority == xp) ties = x.ties;
            d.waiting.erase(d.waiting.begin() + i);
            break;
        }
    Waiting w;
    w.id = c.id;
    w.name = c.name;
    w.firedAt = now;
    w.blockedBy[0] = 0;
    w.how = how;
    w.trigIdx = trigIdx;
    w.event = evKind;
    w.bountyRange = BountyRange(d, c, tr.trig);
    if (w.event)
    {
        if (w.event == EventPickup || w.event == EventLoad) w.bounty = w.event == EventPickup ? s.onBack : s.onMount;
        w.eventWhat = ReactionWhat(d, w.event);
        w.firedReal = ConvNow();
        SetMoment(d, w, tr.stopLine);
    }
    w.eventSeq = d.eventSeq;
    w.ties = ties;
    if (trRole == RoleParticular && rot) w.ahead = rot->id;
    d.waiting.push_back(w);
    std::string came = "its moment came";
    if (trRole == RoleParticular && rot) came = "its own moment came - made for it, so it goes ahead of the rotation '" + rot->name + "' (no backup this time)";
    else if (trRole == RoleOwn && rot) came = "its own moment came (listed in the rotation '" + rot->name + "', whose conditions held)";
    Decide(d, c, w.event ? (came + ReactionNote(d, w.event, w.eventWhat, s)).c_str() : (came + "; waiting for a quiet moment").c_str());
}

static const Conversation* FindConv(const Director& d, const std::string& id)
{
    auto it = d.index.find(id);
    return it == d.index.end() ? nullptr : &d.convs[it->second];
}

// ---- a dialogue the game's own talk cut off (0.7.8; convo.inc CutOffPlayback, g_cut) ----------------------------------

// Notes a decision in the list the Now tab and state.json show, without a line in the log (the caller logs it plainly).
static void NoteRecent(Director& d, const std::string& id, const std::string& name, const std::string& what)
{
    d.recent.insert(d.recent.begin(), Decision{NowMs(), id, name, what, ConvNow()});
    if (d.recent.size() > 20) d.recent.resize(20);
}

// May a dialogue the game cut off play again now, by every rule that was checked when its moment came (Fire; for a
// rotation's pick FireRotation: the rotation's switches, own wait and conditions, then the pick's own switches, how often,
// own wait and conditions)? Its trigger counts as fired, and its chance is not rolled again (it came up). "As if its moment
// came" leaves out how often and the own wait, as it did then. Null when it may, else why not in plain words; *cond tells a
// condition ("Only if") from the other rules.
static const char* CutOffBlock(const Director& d, const Conversation& c, const std::string& pickedBy, int how, const Situation& s, DWORD now, bool* cond, int trigIdx = 0)
{
    *cond = false;
    const bool forced = how == HowTest;
    const char* why = "";
    if (!pickedBy.empty())
    {
        const Conversation* rot = FindConv(d, pickedBy);
        if (!rot || !rot->isRotation) return "its rotation is no longer in the dialogues file";
        {
            Guard lk(g_lock);
            if (!rot->enabled || IsDisabledByPlayer(rot->id)) return "its rotation is switched off";
            if ((g_player.disabledTrig & (1u << rot->rule.trig)) || (g_player.disabledTrig & (1u << TrigRotation))) return "its rotation's kind of start is switched off";
        }
        if (!forced && WaitLeftMs(d, *rot, now) > 0) return "its rotation played a moment ago (the rotation's own wait)";
        if (!EvalTriggerReq(rot->rule, s, &why, BountyRange(d, c, rot->rule.trig, rot)) || !EvalWhen(d, rot->rule, s, &why))
        {
            *cond = true;
            return why;
        }
        if (c.rotation != rot->id) return "it is no longer in that rotation";
        // the pick's own rules, as MemberBlock checks them
        if (!c.enabled) return "switched off in the web tool";
        if (c.steps.empty()) return "it has no lines";
        {
            Guard lk(g_lock);
            if (IsDisabledByPlayer(c.id)) return "switched off by you";
        }
        if (const char* r = RepeatBlock(d, c)) return r;
        if (WaitLeftMs(d, c, now) > 0) return "it played a moment ago (its own wait)";
    }
    else
    {
        const int ti = trigIdx >= 0 && trigIdx < TriggerCount(c) ? trigIdx : 0;
        const Trigger& tr = TriggerAt(c, ti);
        {
            Guard lk(g_lock);
            if (!c.enabled) return "switched off in the web tool";
            if (IsDisabledByPlayer(c.id)) return "switched off by you";
            if (g_player.disabledTrig & (1u << tr.trig)) return "its kind of start is switched off";
        }
        if (c.steps.empty()) return "it has no lines";
        if (!forced)
        {
            if (const char* r = RepeatBlock(d, c)) return r;
            if (WaitLeftMs(d, c, now) > 0) return "it played a moment ago (its own wait)";
        }
        // (0.9.0) a rotation member that keeps its own start: its rotation's switches and conditions too
        if (const char* rb = RotationRuleBlock(d, c, s, cond)) return rb;
        if (!EvalTriggerReq(tr, s, &why, BountyRange(d, c, tr.trig)))
        {
            *cond = true;
            return why;
        }
    }
    if (!EvalWhen(d, c.rule, s, &why, nullptr, nullptr, &c.id))
    {
        *cond = true;
        return why;
    }
    return nullptr;
}

enum { CutNone = 0, CutWaits, CutStarted };
static const int kCutTimesMax = 3;               // a moment cut off this often in a row is not played again (a talk signal that never settles)

// One round for the dialogue the game cut off (g_cut). It counts the interruption - the time the game's own talk has had the
// floor since, while the game's world ran - and once the game is quiet and the quiet time after the game talked has passed
// it plays the dialogue again from its first line: if the interruption lasted at most `replayCutOffWithinSeconds` and, for
// an automatic play, every rule checked when its moment came holds again (CutOffBlock). Otherwise it is skipped this time,
// not counted as played (CutOffEnd), and comes again when its moment comes. A play by hand is played again with no rules
// checked (it never had any). Returns CutWaits while it waits (nothing else starts meanwhile), CutStarted when it was just
// started again. `yieldTo` (0.7.11): a reaction to an event waits, and goes first - the cut-off one waits too (its wait for a
// quiet moment not counting); starting the reaction skips it this time. Background thread.
static int CutOffTick(Director& d, const Situation& s, const AutoSettings& set, DWORD now, const char* talk, bool standing, bool justArrived,
                      DWORD quietFor, bool chatter, bool otherPlaying, const char* yieldTo)
{
    Conversation conv;
    std::string pickedBy, at;
    int how = HowAuto, restarts = 0, trigIdx = 0;
    bool automatic = false;
    DWORD lasted = 0, since = 0, refuseMs = 0, stuckMs = 0, farMs = 0;
    std::vector<int> doneDo;
    {
        Guard lk(g_lock);
        CutOffWait& c = g_cut;
        if (!c.active) return CutNone;
        auto end = [&](const std::string& why) {
            if (c.automatic) NoteRecent(d, c.conv.id, c.conv.name, "skipped this time (" + why + ") - not counted as played");
            CutOffEnd(why);
        };
        const DWORD real = ConvNow();
        const DWORD dt = std::min<DWORD>(real - c.lastAt, 60000);
        c.lastAt = real;
        c.limitSec = set.replayCutSec;
        if (!c.playthroughSet)
        {
            c.playthroughSet = true;
            c.playthrough = d.playthrough;
        }
        if (s.inWorld && talk && !standing) c.talkMs += dt;    // the interruption: the game's talk while its world runs
        if (set.replayCutSec <= 0 || c.talkMs > (DWORD)set.replayCutSec * 1000) c.tooLong = true;
        if (d.playthrough != c.playthrough)
        {
            end("another playthrough was loaded");
            return CutNone;
        }
        if (real - c.at > kHoldPatienceMs)
        {
            end("it waited " + LastedWords(real - c.at) + " for the game to be quiet");
            return CutNone;
        }
        // a long interruption is skipped once the game's talk is over (the log then says how long it lasted)
        if (c.tooLong && !talk)
        {
            end(set.replayCutSec <= 0 ? std::string("playing a cut-off dialogue again is off in Settings") : "the interruption lasted " + LastedWords(c.talkMs));
            return CutNone;
        }
        if (!s.inWorld || standing || justArrived || talk)
        {
            c.phase = CutTalk;
            if (!g_play.active) SetStatus("Cut off %s: '%s' %s", CutOffAt().c_str(), c.conv.name.c_str(), CutOffWords().c_str());
            return CutWaits;
        }
        if (quietFor < (DWORD)set.quietSec * 1000)
        {
            c.phase = CutQuietTime;
            if (!g_play.active) SetStatus("Cut off %s: '%s' %s", CutOffAt().c_str(), c.conv.name.c_str(), CutOffWords().c_str());
            return CutWaits;
        }
        // the game is quiet and the quiet time after it has passed
        if (c.restarts + 1 >= kCutTimesMax)
        {
            end("it was cut off " + std::to_string(c.restarts + 1) + " times in a row");
            return CutNone;
        }
        if (yieldTo)
        {
            c.phase = CutWaitQuiet;
            c.waitWhy = yieldTo;
            if (!g_play.active) SetStatus("Cut off %s: '%s' %s", CutOffAt().c_str(), c.conv.name.c_str(), CutOffWords().c_str());
            return CutWaits;
        }
        const char* wait = otherPlaying ? "another dialogue is playing" : c.automatic && chatter ? "someone nearby is talking" : nullptr;
        if (wait)
        {
            c.phase = CutWaitQuiet;
            c.waitWhy = wait;
            c.waitMs += dt;
            if (c.waitMs > (DWORD)set.waitSec * 1000)
            {
                end(std::string("no quiet moment came: ") + wait);
                return CutNone;
            }
            if (!g_play.active) SetStatus("Cut off %s: '%s' %s", CutOffAt().c_str(), c.conv.name.c_str(), CutOffWords().c_str());
            return CutWaits;
        }
        if (c.automatic && !set.autoPlay)
        {
            end("automatic dialogues are switched off");
            return CutNone;
        }
        conv = c.conv;
        pickedBy = c.pickedBy;
        trigIdx = c.trigIdx;
        how = c.how;
        automatic = c.automatic;
        restarts = c.restarts;
        lasted = c.talkMs;
        since = c.at;
        refuseMs = c.refuseMs;              // the game was refusing its line: no fresh allowance (0.7.11)
        stuckMs = c.stuckMs;
        farMs = c.farMs;
        doneDo = c.doneDo;
        at = CutOffAt();
    }
    // an automatic play: the dialogue as the file has it now, and every rule checked when its moment came
    const char* block = nullptr;
    bool cond = false;
    if (automatic)
    {
        const Conversation* cur = FindConv(d, conv.id);
        if (!cur) block = "it is no longer in the dialogues file";
        else
        {
            conv = *cur;
            block = CutOffBlock(d, conv, pickedBy, how, s, now, &cond, trigIdx);
        }
    }
    {
        Guard lk(g_lock);
        if (!g_cut.active || g_cut.at != since) return CutNone;   // ended meanwhile (another dialogue was started by hand)
        if (block)
        {
            const std::string why = std::string(cond ? "its conditions no longer hold: " : "it may not play now: ") + block;
            NoteRecent(d, g_cut.conv.id, g_cut.conv.name, "skipped this time (" + why + ") - not counted as played");
            CutOffEnd(why);
            return CutNone;
        }
        g_cut = CutOffWait();                    // before the start: a start ends a dialogue still waiting here
    }
    char msg[200] = {};
    const bool started = ConvStartWith(conv, msg, sizeof(msg), how, pickedBy, restarts + 1, refuseMs, stuckMs, farMs, &doneDo, nullptr, trigIdx);
    const std::string rotation = pickedBy.empty() ? conv.rotation : pickedBy;
    Guard lk(g_lock);
    if (started)
    {
        Log("dialogue '%s' playing it again from the start (cut off %s; the interruption lasted %s)", conv.name.c_str(), at.c_str(), LastedWords(lasted).c_str());
        if (conv.id != "(one line)") NotePlay(conv.id, conv.name, rotation, how, PlayCutOff, at + "; played again from the start (the interruption lasted " + LastedWords(lasted) + ")");
        if (automatic) NoteRecent(d, conv.id, conv.name, "cut off " + at + "; playing it again from the start");
        return CutStarted;
    }
    const std::string why = std::string("it could not start: ") + msg;
    const char* verb = automatic ? "skipped this time" : "not played again";
    Log("dialogue '%s' %s (%s) - not counted as played%s", conv.name.c_str(), verb, why.c_str(), automatic ? "; it comes again when its moment comes" : "");
    if (conv.id != "(one line)")
        NotePlay(conv.id, conv.name, rotation, how, PlayCutOff, at + "; " + verb + " (" + why + ")" + (automatic ? "; it comes again when its moment comes" : ""));
    if (automatic) NoteRecent(d, conv.id, conv.name, std::string(verb) + " (" + why + ") - not counted as played");
    return CutNone;
}

// ---- moments in a cutscene (0.6.0, CONTRACT.md 6x) --------------------------------------------------------------------

static const DWORD kCutLeadMs = 150;             // a start is handled so long before its moment: its first line then goes at the moment itself

// Who of the three is in the cutscene that plays: they said something in it, or they stand within hearing range (not on the very
// spot of the character you play, where the game parks someone it has not placed).
static uint8_t CastInCutscene(const Situation& s, const std::vector<Speaker>& speakers)
{
    uint8_t mask = 0;
    for (const Speaker& sp : speakers)
    {
        if (sp.cast < 0 || sp.cast > 2) continue;
        bool in = false;
        for (const HeardLine& h : g_cutNow.said) in = in || (h.key && h.key == sp.key);
        float away = -1, range = 0;
        if (!in && !SpeakerTooFar(sp.actor, &away, &range)) in = away >= layout::kSameSpotM && s.presWhy[sp.cast] != PresNotInWorld;
        if (in) mask |= (uint8_t)(1u << sp.cast);
    }
    return mask;
}

// Does this start name the cutscene that plays? `line`: the line of it the moment is counted from, null = its beginning. The line
// tells which cutscene of its scene it is; where the table does not know it (a breath) what else was said tells, and if nothing
// did, that it was said in this scene is enough. From the beginning: the one that was told by what was said, else the next one.
static bool CutFits(const Trigger& tr, const CutTrack& t, const HeardLine* line)
{
    if (t.scene < 0) return false;
    if (HasId(tr.cutscenes, kScenes[t.scene].scene)) return true;
    int count = 0;
    const SceneCut* cuts = CutsOf(t.scene, &count);
    const int ofLine = line && count ? CutOfLine(cuts, count, line->file) : 0;
    bool sure = false;
    const int which = ofLine ? ofLine : CutWhich(t, &sure);
    if (!line || ofLine || sure) return which && HasId(tr.cutscenes, CutKey(t.scene, which));
    for (int c = 0; c < count; ++c)
        if (HasId(tr.cutscenes, CutKey(t.scene, cuts[c].which))) return true;
    return false;
}

// "4.5 s after the line 'bloodcoronation_3350_dlc_npc_01_00030' begins", "2 s after it begins", "as it begins"
static std::string CutWhenWords(const Trigger& tr)
{
    char b[32] = "as ";
    if (tr.afterMs) sprintf_s(b, "%.6g s after ", tr.afterMs / 1000.0);
    return b + (tr.after.empty() ? std::string("it begins") : "the line '" + Clip(tr.after, 80) + "' begins");
}

// The starts whose moment in the cutscene that plays has come: each once per cutscene. Background thread, each round.
static void CutMoments(Director& d, const Situation& s, const AutoSettings& set, DWORD now)
{
    d.cutNextOn = false;
    const CutTrack& t = g_cutNow;
    if (!t.on || t.scene < 0 || !s.inWorld) return;
    if (d.cutSerial != t.serial)
    {
        d.cutSerial = t.serial;
        d.cutHad.clear();
    }
    const DWORD clock = CutClock();
    struct Due { TrigRef ref; const HeardLine* line; DWORD at; };
    std::vector<Due> due;
    for (const TrigRef& ref : d.byTrig[TrigInCutscene])
    {
        const Conversation& c = d.convs[ref.conv];
        const Trigger& tr = TriggerAt(c, ref.trig);
        const std::string key = TrigKey(c.id, ref.trig);
        if (tr.cutscenes.empty() || HasId(d.cutHad, key)) continue;
        const HeardLine* line = nullptr;
        for (const HeardLine& h : t.said)
            if (!line && !tr.after.empty() && FileIsLine(h.file, tr.after)) line = &h;
        if ((!line && !tr.after.empty()) || !CutFits(tr, t, line)) continue;
        const DWORD at = (line ? line->cutAt : t.beganCut) + (DWORD)tr.afterMs;
        if ((LONG)(at - clock) > (LONG)kCutLeadMs)
        {
            if (!d.cutNextOn || (LONG)(at - d.cutNext) < 0) d.cutNext = at;
            d.cutNextOn = true;
            continue;
        }
        d.cutHad.push_back(key);
        due.push_back(Due{ref, line, at});
    }
    if (due.empty()) return;
    ++d.eventSeq;
    d.eventKind = EventInCutscene;
    for (const Due& x : due)
    {
        const Conversation& c = d.convs[x.ref.conv];
        const Trigger& tr = TriggerAt(c, x.ref.trig);
        CutMoment m;
        m.serial = t.serial;
        m.at = x.at;
        m.words = CutShown(CutKey(t.scene, s.cut.which));
        d.eventWhat = m.words;
        d.cutWhen = CutWhenWords(tr);
        if ((LONG)(clock - x.at) > (LONG)kCutLateMs)
        {
            bool off;
            {
                Guard lk(g_lock);
                off = IsDisabledByPlayer(c.id) || (g_player.disabledTrig & (1u << tr.trig));
            }
            const std::string what = "not said: its moment in " + m.words + " (" + d.cutWhen + ") was over " + LastedWords(clock - x.at) + " ago";
            if (!off) Decide(d, c, what.c_str(), PlayDropped, HowAuto, "its moment had passed");
            continue;
        }
        d.cutNow = &m;
        d.cutLine = x.line;
        Fire(d, c, s, set, now, false, x.ref.trig);
        d.cutNow = nullptr;
        d.cutLine = nullptr;
    }
    d.eventKind = EventNone;
    d.eventWhat.clear();
}

// Why "the one who said it" cannot speak in the cutscene, or null.
static const char* CutSpeakerGone(const HeardLine& h)
{
    if (h.file.empty()) return "nobody said it: this start counts from the beginning of the cutscene, not from a line";
    if (!h.key) return "who said the line it counts from is not known";
    if (FindActorByKey(h.key) != h.actor) return "the one who said it is no longer here";
    return nullptr;
}

// One round of the automatic player. Background thread, about four times a second.
static void DirectorTick(Director& d, const Situation& s, DWORD now)
{
    AutoSettings set;
    std::vector<Outcome> outcomes;
    std::vector<TestFireReq> testFire;
    bool playActive, ourLineSounding;
    {
        Guard lk(g_lock);
        set = EffectiveSettings();
        if (d.convsVersion != g_convsVersion)
        {
            d.convsVersion = g_convsVersion;
            std::vector<Conversation> previous;
            previous.swap(d.convs);
            d.convs = g_convs;
            d.convs.insert(d.convs.end(), g_rotations.begin(), g_rotations.end());
            // areas keep what is known about them (inside or not) when the file is read again
            std::vector<RegionTrack> track(g_areas.size());
            for (size_t i = 0; i < g_areas.size(); ++i)
                for (size_t k = 0; k < d.areas.size(); ++k)
                    if (d.areas[k].id == g_areas[i].id) track[i] = d.areaTrack[k];
            d.areas = g_areas;
            d.areaTrack.swap(track);
            d.areaNow.assign(d.areas.size(), 0);
            for (size_t i = 0; i < d.areas.size(); ++i) d.areaNow[i] = d.areaTrack[i].inside;
            BuildIndex(d);
            // A Studio edit can reuse a trigger slot. Keep running timers across ordinary
            // saves, but don't inherit a previous start's clock or obsolete combat interval.
            for (const Conversation& old : previous)
            {
                const Conversation* cur = FindConv(d, old.id);
                for (int ti = 0; ti < TriggerCount(old); ++ti)
                {
                    const Trigger& a = TriggerAt(old, ti);
                    if (a.trig != TrigInCombat && a.trig != TrigIdle && a.trig != TrigInterval) continue;
                    const Trigger* b = cur && cur->enabled && (cur->isRotation || !cur->steps.empty()) && ti < TriggerCount(*cur)
                                           ? &TriggerAt(*cur, ti) : nullptr;
                    if (!b || a.trig != b->trig || (a.trig == TrigInCombat && (a.minSec != b->minSec || a.maxSec != b->maxSec)))
                        d.nextDue.erase(TrigKey(old.id, ti));
                }
            }
        }
        for (const Outcome& o : g_outcomes)
            if (o.seq > d.outcomeSeen) outcomes.push_back(o);
        testFire.swap(g_testFire);
        // a dialogue only trying to start (the game refusing its first line) does not count as playing: it holds nothing
        // back, and another start replaces it (0.7.11, convo.inc PlayTrying)
        playActive = g_play.active && !PlayTrying();
        // the dialogue player keeps real time (its line's end moves on while the game holds); `now` here is the play clock
        ourLineSounding = g_play.lastId > 0 && (LONG)(g_play.lastEndsAt + 600 - ConvNow()) > 0;
        g_memClock = s.hasStory ? s.storyClock : g_memClock;
    }
    // (0.6.0) the situation for what is said in the cutscene that plays: who is in it counts as with you
    if (s.cut.serial && s.cut.scene >= 0)
    {
        std::vector<Speaker> speakers;
        {
            Guard lk(g_lock);
            speakers = g_speakers;
        }
        InterlockedExchange(&g_inCutMask, CastInCutscene(s, speakers));
    }
    Situation inCut = s;
    inCut.inCutMask = (uint8_t)g_inCutMask;
    d.loggedThisRound = 0;
    if (!d.started)
    {
        d.started = true;
        d.lastActivityAt = d.lastTalkAt = now;
        d.clockRunning = false;                  // the timers' clock first runs after arriving
        d.clockStoppedAt = now;
        d.rng ^= GetTickCount() * 2654435761u;
        if (!d.rng) d.rng = 1;
        d.lastRoundAt = now;
    }
    const DWORD roundMs = now - d.lastRoundAt;   // how far the play clock moved since the last round
    d.lastRoundAt = now;

    // ---- which playthrough
    if (s.inWorld && s.hasStory && (s.playthrough != d.playthrough || !d.memoryReady))
    {
        d.playthrough = s.playthrough;
        d.memoryReady = true;
        MemorySwitch(s.playthrough);
        d.questState.clear();
        d.missionState.clear();
    }

    // ---- how conversations ended (their history was noted as they ended, convo.inc)
    for (const Outcome& o : outcomes)
    {
        d.outcomeSeen = o.seq;
        d.lastActivityAt = ClockNow(d, now);
        if (!o.automatic) continue;
        if (o.notCounted)
        {
            // dropped because the game would not let it speak (0.7.11): noted, and nothing of a play counts - no count, no
            // own wait, no rotation turn, no gap, no flags
            if (const Conversation* c = FindConv(d, o.id)) Decide(d, *c, o.what.c_str());
            continue;
        }
        d.lastAutoEndAt = now;
        d.anyAutoYet = true;
        d.lastTryAt[o.id] = now;
        const Conversation* c = FindConv(d, o.id);
        if (!c) continue;
        if (o.finished)
        {
            {
                Guard lk(g_lock);
                NotePlayed(c->id);
                for (const std::string& f : c->rule.setFlags) SetFlag(f, true);
                for (const std::string& f : c->rule.clearFlags) SetFlag(f, false);
                // (0.8.0, CONTRACT.md 6k) what it changes once it has played: after its flags, in order
                std::string words;
                for (const VarChange& ch : c->doList)
                {
                    VarValue after;
                    ApplyChange(ch, nullptr, &after);
                    words += (words.empty() ? "" : ", ") + ch.name + " = " + VarWords(after);
                }
                if (!words.empty()) Log("variables after '%s' played: %s", c->name.c_str(), words.c_str());
            }
            Decide(d, *c, "played");
        }
        else Decide(d, *c, "cut short (does not count as played)");
        for (int ti = 0; ti < TriggerCount(*c); ++ti)
        {
            const Trigger& tr = TriggerAt(*c, ti);
            if (tr.trig == TrigInterval) d.nextDue[TrigKey(c->id, ti)] = ClockNow(d, now) + RandBetween(d, tr.minSec, tr.maxSec);
        }
        // a backup's play is its rotation's: its turn, the rotation's own wait and timer. A particular or own member's play is
        // its own (0.9.0, CONTRACT.md 6l): no turn, and it holds its rotation back in nothing. For an `alsoBackup` member
        // (0.9.2), only a play picked by its rotation (`!o.pickedBy.empty()`) counts as a rotation turn.
        const bool asBackup = !c->rotation.empty() && (!o.pickedBy.empty() || (!KeepsOwnStart(*c) && c->role == RoleBackup));
        if (asBackup)
        {
            const std::string& rotId = o.pickedBy.empty() ? c->rotation : o.pickedBy;
            d.lastTryAt[rotId] = now;
            if (o.finished)
            {
                Guard lk(g_lock);
                NoteTurn(rotId, c->id);
            }
            if (const Conversation* rot = FindConv(d, rotId))
                if (rot->rule.trig == TrigInterval) d.nextDue[rot->id] = ClockNow(d, now) + RandBetween(d, rot->rule.minSec, rot->rule.maxSec);
        }
    }
    if (playActive) d.lastActivityAt = ClockNow(d, now);

    // ---- paused, in a menu, on the map, loading (hold.inc tells; each way of telling proved itself on the running game
    // first), and from 0.7.7 the game's own talk. `now` is the play clock (ui.inc, AutoTick): it stands still while
    // CDBanter holds and while the player is not in the world, so every wait measured on it (the timers, the quiet times,
    // each dialogue's own wait between plays, the gap between dialogues, the quiet time after loading) stands still too.
    // The wait for a quiet moment stands while the game stands still, but counts while the game talks: waiting the game's
    // talk out is what it is for, and a dialogue whose moment passed during a long scene is dropped, not played late.
    const bool holding = s.inWorld && s.holdStill;
    const bool loading = holding && s.holdWhy == HoldLoading;
    const bool paused = holding && !loading;
    const char* const holdWords = holding ? HoldWords(s.holdWhy) : "";
    // (a reaction to an event waits the game's talk out without it counting: 0.7.11)
    if (const DWORD talkStood = PlayClockTakeTalkStood())
        for (Waiting& w : d.waiting)
            if (!w.event) w.firedAt -= talkStood;

    // ---- is the game talking (worked out with the reading, ui.inc AutoTick: a story line counts unless the line on screen
    // is ours, convo.inc OurLineOnScreen)
    const char* talk = s.talk > TalkNone && s.talk < TalkKindCount ? kTalkReasons[s.talk] : nullptr;
    const bool ambientOnScreen = s.hasFloor && s.style == layout::kStyleAmbient && !ourLineSounding && !playActive;
    if (talk)
    {
        d.lastTalkAt = now;
        d.heardGameTalk = true;
        d.lastActivityAt = ClockNow(d, now);
    }
    const DWORD quietFor = now - d.lastTalkAt;

    // ---- (re)appearing in the world: take stock, do not treat what is already so as news
    const bool appeared = s.inWorld && !d.wasInWorld;
    if (!s.inWorld && d.wasInWorld) d.leftWorldReal = ConvNow();
    if (appeared)
    {
        // a reaction still waiting when the player left the world for 2 seconds or more (the title screen, a save loaded) is
        // dropped: what it reacted to is not this moment any more (0.7.11; a moment without a character keeps it)
        if (d.leftWorldReal && ConvNow() - d.leftWorldReal >= 2000)
            for (size_t i = 0; i < d.waiting.size(); ++i)
            {
                if (!d.waiting[i].event) continue;
                // a cutscene often ends in a loading screen: what waits for its end keeps waiting
                if (d.waiting[i].event == EventCutscene && ConvNow() - d.leftWorldReal < kCutForgetMs) continue;
                if (d.waiting[i].event == EventInCutscene) continue;   // gone with its moment (below)
                const Waiting w = d.waiting[i];
                d.waiting.erase(d.waiting.begin() + i--);
                if (const Conversation* c = FindConv(d, w.id))
                    Decide(d, *c, "dropped: you left the world before it could play", PlayDropped, w.how, "you left the world (a load)", w.rotation);
                d.lastTryAt[w.id] = now;
            }
        d.worldSince = now;
        d.presentMask = s.presentMask;
        d.playingAs = s.playingAs;
        d.inspecting = s.inspecting;
        d.pet = s.pet;
        d.petTarget = s.petTarget;
        d.onBack = s.onBack;
        d.onMount = s.onMount;
        d.inFight = s.fightingRaw;
        // Loading directly into combat is not a new combat_start event. Start fresh
        // recurring timers after the load hold instead of reusing the previous save's.
        for (const TrigRef& ref : d.byTrig[TrigInCombat])
            d.nextDue.erase(TrigKey(d.convs[ref.conv].id, ref.trig));
        d.calmSince = d.fightSince = now;
        d.questState.clear();
        d.missionState.clear();
        d.nearInside.clear();
        d.regions.clear();
        for (RegionTrack& t : d.areaTrack) t = RegionTrack();
    }
    d.wasInWorld = s.inWorld;
    // Drop stale reactions before another start can be blocked by the same
    // waiting dialogue. Keep checking even while the game is talking.
    for (size_t i = d.waiting.size(); i > 0; --i)
    {
        const Waiting& w = d.waiting[i - 1];
        if (w.event != EventPickup && w.event != EventLoad) continue;
        const BountyCarry& b = w.event == EventPickup ? s.onBack : s.onMount;
        if (b.nearPlayer(w.bountyRange) && b.same(w.bounty)) continue;
        if (const Conversation* c = FindConv(d, w.id))
            Decide(d, *c, "dropped: outlaw transport changed", PlayDropped, w.how, "outlaw transport changed", w.rotation);
        d.waiting.erase(d.waiting.begin() + i - 1);
    }
    const bool settled = s.inWorld && now - d.worldSince >= 5000;   // the first seconds after a load are not news
    // the quiet time after arriving (never under those 5 seconds): nothing starts by itself, the timers' clock stands
    const DWORD holdMs = (DWORD)std::max(5, set.loadQuietSec) * 1000;
    const bool held = s.inWorld && now - d.worldSince < holdMs;
    // (paused, in a menu, on the map, loading: the play clock `now` itself stands then, so the timers stand with it)
    const bool clockRuns = s.inWorld && !held;
    if (clockRuns && !d.clockRunning)
    {
        const DWORD stood = now - d.clockStoppedAt;   // every timer keeps the time it had left
        for (auto& kv : d.nextDue) kv.second += stood;
        d.lastActivityAt += stood;
        d.clockRunning = true;
    }
    else if (!clockRuns && d.clockRunning)
    {
        d.clockRunning = false;
        d.clockStoppedAt = now;
    }
    // the player is not back in the game yet: out of the world, just arrived, or a hold (paused, a menu, the map, loading, a
    // cutscene, the game's talk, a Visione memory). A reaction to an event starts kReactionSettleMs after the last such round.
    if (!s.inWorld || held || s.holding || talk)
    {
        d.backAt = now;
        d.backByLine = s.inWorld && !held && !holding && s.talk == TalkStory;
    }

    if (s.inWorld)
    {
        // ---- weather: a kind counts as begun once it has held for 5 seconds, and as over once gone for 5 seconds
        // (the game works the weather out from amounts that rise and fall; this keeps a kind that flickers at its
        // threshold from starting conversations over and over)
        if (s.hasWeather)
        {
            if (!d.weatherKnown || appeared)
            {
                d.weatherKnown = true;               // taken stock of: what is so already is not news
                d.weatherRaw = d.weather = s.weatherBits;
                for (DWORD& t : d.weatherBitSince) t = now;
                d.weatherSince = now;
                Log("situation: the weather is %s", WeatherWords(d.weather).c_str());
            }
            else
            {
                for (int b = 0; b < kWeatherKindCount; ++b)
                    if (((s.weatherBits ^ d.weatherRaw) >> b) & 1) d.weatherBitSince[b] = now;
                d.weatherRaw = s.weatherBits;
                uint32_t counts = d.weather;
                for (int b = 0; b < kWeatherKindCount; ++b)
                    if (now - d.weatherBitSince[b] >= layout::kWeatherHoldMs) counts = (counts & ~(1u << b)) | (d.weatherRaw & (1u << b));
                if (counts != d.weather)
                {
                    const uint32_t began = counts & ~d.weather;
                    Log("situation: the weather is now %s (was %s)", WeatherWords(counts).c_str(), WeatherWords(d.weather).c_str());
                    d.weather = counts;
                    d.weatherSince = now;
                    if (settled && began && ++d.eventSeq)
                        for (const TrigRef& ref : d.byTrig[TrigWeather])
                        {
                            const Trigger& tr = TriggerAt(d.convs[ref.conv], ref.trig);
                            if (!tr.trigWeather || (tr.trigWeather & began)) Fire(d, d.convs[ref.conv], s, set, now, false, ref.trig);
                        }
                }
            }
        }
        else if (d.weatherKnown)
        {
            d.weatherKnown = false;
            Log("situation: the weather is not known right now");
        }

        // ---- body temperature of the character steered: a stage counts once it has held for 5 seconds (the game's value
        // moves against fixed limits; this keeps a stage that flickers at its limit from starting dialogues over and over).
        // Arriving, becoming readable again and switching to another character are taken stock of: what is so already is not news.
        if (s.hasTemp && s.tempStage >= 0 && s.tempStage < kTempStageCount)
        {
            if (!d.tempKnown || appeared || s.steeredKey != d.tempWho)
            {
                const bool switched = d.tempKnown && !appeared && s.steeredKey != d.tempWho;
                d.tempKnown = true;
                d.tempWho = s.steeredKey;
                d.tempRaw = d.temp = s.tempStage;
                d.tempRawSince = d.tempSince = now;
                Log("situation: the body temperature is %s%s", kTempStages[d.temp].shown, switched ? " (you steer another character now)" : "");
            }
            else
            {
                if (s.tempStage != d.tempRaw)
                {
                    d.tempRaw = s.tempStage;
                    d.tempRawSince = now;
                }
                if (d.tempRaw != d.temp && now - d.tempRawSince >= layout::kTempHoldMs)
                {
                    Log("situation: the body temperature is now %s (was %s)", kTempStages[d.tempRaw].shown, kTempStages[d.temp].shown);
                    d.temp = d.tempRaw;
                    d.tempSince = now;
                    if (settled && ++d.eventSeq)
                        for (const TrigRef& ref : d.byTrig[TrigTemperature])
                        {
                            const Trigger& tr = TriggerAt(d.convs[ref.conv], ref.trig);
                            if (!tr.trigTemps || (tr.trigTemps & (1u << d.temp))) Fire(d, d.convs[ref.conv], s, set, now, false, ref.trig);
                        }
                }
            }
        }
        else if (d.tempKnown)
        {
            d.tempKnown = false;
            Log("situation: the body temperature is not known right now");
        }

        // ---- another Visione memory begins while a reaction to an earlier one waits: that reaction is dropped (the new memory
        // has its own start once it is over; 0.7.11)
        if (s.visioneWatching && !d.visioneWas)
            for (size_t i = 0; i < d.waiting.size(); ++i)
            {
                if (d.waiting[i].event != EventVisione) continue;
                const Waiting w = d.waiting[i];
                d.waiting.erase(d.waiting.begin() + i--);
                if (const Conversation* c = FindConv(d, w.id))
                    Decide(d, *c, "dropped: another Visione memory began before it could play", PlayDropped, w.how, "another Visione memory began", w.rotation);
                d.lastTryAt[w.id] = now;
            }

        // ---- a Visione memory is over (visione.inc): its own start, once the memory has ended. From 0.7.11 what it starts is
        // a reaction to the memory: it plays right after it (ahead of the usual gap, see the start of a dialogue below).
        if (s.visioneEnded)
        {
            const char* name = VisioneName(s.visioneMem);
            const std::string scene = VisioneScene(s.visioneMem);
            ++d.eventSeq;
            d.eventKind = EventVisione;
            d.eventWhat = s.visioneMem >= 0 ? std::string("'") + name + "'" : std::string("a Visione memory");
            for (const TrigRef& ref : d.byTrig[TrigVisione])
            {
                const Conversation& c = d.convs[ref.conv];
                const Trigger& tr = TriggerAt(c, ref.trig);
                if (!tr.memories.empty() && (s.visioneMem < 0 || !HasId(tr.memories, scene)))
                {
                    if (s.visioneMem < 0) Decide(d, c, "not started: which Visione memory ended could not be read, and it is for particular ones");
                    continue;
                }
                if (tr.toTheEnd && !s.visioneToEnd)
                {
                    // (0.9.0, CONTRACT.md 6l) a memory that could not be named is not known to have been watched to the end
                    if (s.visioneMem < 0)
                        Decide(d, c, (std::string("not started: ") + kVisNotKnownWhy + " (it is only for memories watched to the end)").c_str(), PlayConditions,
                               HowAuto, kVisNotKnownWhy);
                    else Decide(d, c, (std::string("not started: '") + name + "' was not watched to the end (it is only for that)").c_str());
                    continue;
                }
                if (settled) Fire(d, c, s, set, now, false, ref.trig);
            }
            d.eventKind = EventNone;
            d.eventWhat.clear();
        }

        // ---- a cutscene is over (0.5.0, scene.inc CutTick): what it starts is a reaction to it. Not only once settled: a loading
        // screen may lie between the cutscene and the play after it.
        if (s.cutEnded)
        {
            const std::string scene = kScenes[s.cutScene].scene, key = CutKey(s.cutScene, s.cutWhich);
            ++d.eventSeq;
            d.eventKind = EventCutscene;
            d.eventWhat = CutShown(key);
            for (const TrigRef& ref : d.byTrig[TrigCutscene])
            {
                const Trigger& tr = TriggerAt(d.convs[ref.conv], ref.trig);
                if (!tr.cutsAsked || HasId(tr.cutscenes, scene) || HasId(tr.cutscenes, key)) Fire(d, d.convs[ref.conv], s, set, now, false, ref.trig);
            }
            d.eventKind = EventNone;
            d.eventWhat.clear();
        }

        // ---- a moment in a cutscene that plays (0.6.0)
        CutMoments(d, inCut, set, now);

        // ---- the part of the day
        if (s.hasTime)
        {
            const int ph = DayPhaseOf(s.timeMin);
            if (d.phase < 0 || appeared)
            {
                if (d.phase < 0) Log("situation: the time of day is %s on the game's clock (%s)", ClockText(s.timeMin).c_str(), kDayPhases[ph].shown);
                d.phase = ph;                        // taken stock of
            }
            else if (ph != d.phase)
            {
                d.phase = ph;
                Log("situation: %s begins (%s on the game's clock)", kDayPhases[ph].shown, ClockText(s.timeMin).c_str());
                if (settled && ++d.eventSeq)
                    for (const TrigRef& ref : d.byTrig[TrigDayPhase])
                    {
                        const Trigger& tr = TriggerAt(d.convs[ref.conv], ref.trig);
                        if (!tr.trigPhases || (tr.trigPhases & (1u << ph))) Fire(d, d.convs[ref.conv], s, set, now, false, ref.trig);
                    }
            }
        }
        else if (d.phase >= 0)
        {
            d.phase = -1;
            Log("situation: the time of day is not known right now");
        }

        // ---- fight: starts at once, is over after a calm spell
        if (s.hasBattle)
        {
            if (s.fightingRaw)
            {
                d.calmSince = now;
                d.lastActivityAt = ClockNow(d, now);
                if (!d.inFight)
                {
                    d.inFight = true;
                    d.fightSince = now;
                    Log("situation: a fight started (%s)", s.fightHow);
                    if (settled && ++d.eventSeq)
                        for (const TrigRef& ref : d.byTrig[TrigCombatStart]) Fire(d, d.convs[ref.conv], s, set, now, false, ref.trig);
                    for (const TrigRef& ref : d.byTrig[TrigInCombat])
                    {
                        const Conversation& c = d.convs[ref.conv];
                        const Trigger& tr = TriggerAt(c, ref.trig);
                        d.nextDue[TrigKey(c.id, ref.trig)] = ClockNow(d, now) + RandBetween(d, tr.minSec, tr.maxSec);
                    }
                }
            }
            else if (d.inFight && now - d.calmSince >= (DWORD)set.combatOverSec * 1000)
            {
                d.inFight = false;
                Log("situation: the fight is over (calm for %d s; it lasted %u s)", set.combatOverSec, (unsigned)((d.calmSince - d.fightSince) / 1000));
                if (settled && ++d.eventSeq)
                    for (const TrigRef& ref : d.byTrig[TrigCombatEnd]) Fire(d, d.convs[ref.conv], s, set, now, false, ref.trig);
            }
        }

        // ---- places: a region counts as entered after half a second inside, as left after two seconds outside
        if (s.hasRegions)
        {
            for (uint16_t key : s.regions)
            {
                RegionTrack& t = d.regions[key];
                t.outFor = 0;
                if (!t.inside && ++t.inFor >= 2)
                {
                    t.inside = true;
                    ++d.eventSeq;
                    for (const TrigRef& ref : d.byTrig[TrigEnterRegion])
                        if (HasKey(TriggerAt(d.convs[ref.conv], ref.trig).regions, key)) Fire(d, d.convs[ref.conv], s, set, now, false, ref.trig);
                }
            }
            for (auto& kv : d.regions)
            {
                if (std::binary_search(s.regions.begin(), s.regions.end(), (uint16_t)kv.first)) continue;
                kv.second.inFor = 0;
                if (kv.second.inside && ++kv.second.outFor >= 8)
                {
                    kv.second.inside = false;
                    if (settled && ++d.eventSeq)
                        for (const TrigRef& ref : d.byTrig[TrigLeaveRegion])
                            if (HasKey(TriggerAt(d.convs[ref.conv], ref.trig).regions, kv.first)) Fire(d, d.convs[ref.conv], s, set, now, false, ref.trig);
                }
            }
        }
        // ---- drawn areas: inside after half a second inside, outside after a second outside
        if (s.hasPos)
            for (size_t i = 0; i < d.areas.size(); ++i)
            {
                const bool in = AreaContains(d.areas[i], s.pos[0], s.pos[1], s.pos[2]);
                d.areaNow[i] = in;
                RegionTrack& t = d.areaTrack[i];
                if (in)
                {
                    t.outFor = 0;
                    if (!t.inside && ++t.inFor >= 2)
                    {
                        t.inside = true;
                        ++d.eventSeq;
                        for (const TrigRef& ref : d.byTrig[TrigEnterArea])
                            if (HasId(TriggerAt(d.convs[ref.conv], ref.trig).areas, d.areas[i].id)) Fire(d, d.convs[ref.conv], s, set, now, false, ref.trig);
                    }
                }
                else
                {
                    t.inFor = 0;
                    if (t.inside && ++t.outFor >= 4)
                    {
                        t.inside = false;
                        if (settled && ++d.eventSeq)
                            for (const TrigRef& ref : d.byTrig[TrigLeaveArea])
                                if (HasId(TriggerAt(d.convs[ref.conv], ref.trig).areas, d.areas[i].id)) Fire(d, d.convs[ref.conv], s, set, now, false, ref.trig);
                    }
                }
            }
        if (s.hasPos)
            for (const TrigRef& ref : d.byTrig[TrigNearPoint])
            {
                const Conversation& c = d.convs[ref.conv];
                const Trigger& tr = TriggerAt(c, ref.trig);
                if (tr.radius <= 0) continue;
                const float dx = s.pos[0] - tr.x, dy = tr.anyHeight ? 0.0f : (s.pos[1] - tr.y), dz = s.pos[2] - tr.z;
                const bool inside = dx * dx + dy * dy + dz * dz <= tr.radius * tr.radius;
                bool& was = d.nearInside[TrigKey(c.id, ref.trig)];
                if (inside && !was && ++d.eventSeq) Fire(d, c, s, set, now, false, ref.trig);
                was = inside;
            }

        // ---- knowledge (a burst means a save was loaded, not that the player learned twenty things)
        if (settled && !s.learned.empty() && s.learned.size() <= 5)
            for (uint32_t key : s.learned)
            {
                Log("auto: knowledge %u was learned", key);
                ++d.eventSeq;
                for (const TrigRef& ref : d.byTrig[TrigKnowledge])
                {
                    const Trigger& tr = TriggerAt(d.convs[ref.conv], ref.trig);
                    if (tr.knowledge.empty() || HasKey(tr.knowledge, key)) Fire(d, d.convs[ref.conv], s, set, now, false, ref.trig);
                }
            }

        // ---- quests and missions the rules watch (one event for what changed in this round)
        if (s.hasStory) ++d.eventSeq;
        if (s.hasStory)
            for (int pass0 = 0; pass0 < 2; ++pass0)
            for (const TrigRef& ref : d.byTrig[pass0 ? TrigQuestCompleted : TrigQuestStarted])
            {
                const Conversation& c = d.convs[ref.conv];
                const Trigger& tr = TriggerAt(c, ref.trig);
                bool fire = false;
                int doneKind = 0;
                uint32_t doneKey = 0;                // the quest or step whose finishing it reacts to (0.7.11)
                for (int pass = 0; pass < 2; ++pass)
                    for (uint32_t key : pass ? tr.missions : tr.quests)
                    {
                        const int st = pass ? MissionStateOf(s, key) : QuestStateOf(s, key);
                        auto& seen = pass ? d.missionState : d.questState;
                        auto it = seen.find(key);
                        if (it != seen.end() && it->second != st && settled)
                        {
                            if (tr.trig == TrigQuestStarted && st == layout::kStateActive) fire = true;
                            if (tr.trig == TrigQuestCompleted && st == layout::kStateDone)
                            {
                                fire = true;
                                if (!doneKey)
                                {
                                    doneKey = key;
                                    doneKind = pass;
                                }
                            }
                        }
                        if (it == seen.end()) seen[key] = st;
                    }
                if (!fire) continue;
                if (doneKey)
                {
                    d.eventKind = EventQuest;
                    d.eventWhat = FinishedWords(doneKind, doneKey);
                }
                Fire(d, c, s, set, now, false, ref.trig);
                d.eventKind = EventNone;
                d.eventWhat.clear();
            }
        if (s.hasStory)   // remember the states only after every rule has compared them
        {
            for (auto& kv : d.questState) kv.second = QuestStateOf(s, kv.first);
            for (auto& kv : d.missionState) kv.second = MissionStateOf(s, kv.first);
        }

        // ---- companions coming and going (switching the steered character is not that)
        if (s.playingAs != d.playingAs)
        {
            d.playingAs = s.playingAs;
            d.presentMask = s.presentMask;
        }
        else if (s.presentMask != d.presentMask)
        {
            const uint8_t joined = s.presentMask & ~d.presentMask, left = d.presentMask & ~s.presentMask;
            d.presentMask = s.presentMask;
            if (settled)
            {
                if (joined && ++d.eventSeq)
                    for (const TrigRef& ref : d.byTrig[TrigJoined])
                    {
                        const Trigger& tr = TriggerAt(d.convs[ref.conv], ref.trig);
                        if (!tr.whoMask || (tr.whoMask & joined)) Fire(d, d.convs[ref.conv], s, set, now, false, ref.trig);
                    }
                if (left && ++d.eventSeq)
                    for (const TrigRef& ref : d.byTrig[TrigLeft])
                    {
                        const Trigger& tr = TriggerAt(d.convs[ref.conv], ref.trig);
                        if (!tr.whoMask || (tr.whoMask & left)) Fire(d, d.convs[ref.conv], s, set, now, false, ref.trig);
                    }
            }
        }

        // ---- someone in the game said something (0.5.0, heard.inc)
        if (settled)
            for (const HeardLine& h : s.heard)
            {
                ++d.eventSeq;
                d.eventKind = EventHeard;
                d.eventWhat = HeardWords(h);
                d.heardNow = &h;
                // said while you fight, not in a cutscene in the middle of one (there the game's battle test goes on saying yes)
                const bool inFight = (d.inFight || h.fighting) && !(s.hasCutscene && s.cutscene);
                bool noted = false;
                for (const TrigRef& ref : d.byTrig[TrigLineHeard])
                {
                    if (!HeardFits(TriggerAt(d.convs[ref.conv], ref.trig), h, inFight)) continue;
                    if (!noted) Log("heard: %s, %.1f m away [%s]", d.eventWhat.c_str(), h.distance, h.file.c_str());
                    noted = true;
                    Fire(d, d.convs[ref.conv], s, set, now, false, ref.trig);
                }
                d.heardNow = nullptr;
                d.eventKind = EventNone;
                d.eventWhat.clear();
            }

        // Compare identities before range filtering. Walking back to a loaded
        // horse is not another load. Both carriers can have a target at once.
        auto transport = [&](BountyCarry& last, const BountyCarry& current, int trig) {
            const bool changed = !last.same(current);
            last = current;
            if (!changed || !settled || !current.key) return;
            ++d.eventSeq;
            d.eventKind = ReactionKind(trig);
            d.eventWhat = trig == TrigBountyPickup ? "picking up an outlaw" : "loading an outlaw onto your mount";
            for (const TrigRef& ref : d.byTrig[trig]) Fire(d, d.convs[ref.conv], s, set, now, false, ref.trig);
        };
        transport(d.onBack, s.onBack, TrigBountyPickup);
        transport(d.onMount, s.onMount, TrigBountyLoad);

        // One edge per stroke, even when it spans several polls. Ignore a lost
        // sample or a target id that becomes available partway through a stroke.
        if (s.hasInteraction)
        {
            const bool changed = s.pet != d.pet || (s.petTarget && d.petTarget && s.petTarget != d.petTarget);
            d.pet = s.pet;
            if (changed || s.petTarget || !s.pet) d.petTarget = s.petTarget;
            if (changed && s.pet && settled)
            {
                const char* action = s.pet == PetHorse ? "pet_horse" : "pet_dog";
                ++d.eventSeq;
                d.eventKind = EventPet;
                d.eventWhat = s.pet == PetHorse ? "petting a horse" : "petting a dog";
                Log("situation: %s", d.eventWhat.c_str());
                // Never deliver a remark about the previous animal to the next one.
                for (size_t j = d.waiting.size(); j > 0; --j)
                    if (d.waiting[j - 1].event == EventPet) d.waiting.erase(d.waiting.begin() + j - 1);
                for (const TrigRef& ref : d.byTrig[TrigInteraction])
                {
                    const Conversation& c = d.convs[ref.conv];
                    const std::string& which = TriggerAt(c, ref.trig).interaction;
                    if (which == "pet" || which == action) Fire(d, c, s, set, now, false, ref.trig);
                }
            }
        }
        // ---- inspecting
        if (s.hasInspect && s.inspecting != d.inspecting)
        {
            d.inspecting = s.inspecting;
            if (s.inspecting && settled && ++d.eventSeq)
                for (const TrigRef& ref : d.byTrig[TrigInspect]) Fire(d, d.convs[ref.conv], s, set, now, false, ref.trig);
        }

        // ---- timers: every so often, after a quiet while, during a fight (only while their clock runs, so here ClockNow is now)
        if (d.clockRunning)
            for (int kind : {TrigInterval, TrigIdle, TrigInCombat})
            for (const TrigRef& ref : d.byTrig[kind])
            {
                const Conversation& c = d.convs[ref.conv];
                const Trigger& tr = TriggerAt(c, ref.trig);
                const std::string tk = TrigKey(c.id, ref.trig);
                if (s.scenePlay && !ForThisScene(d, c, std::string(), EventNone, s))
                {
                    // the scene is not this one's: its timer stands still, as while the game holds
                    auto it = d.nextDue.find(tk);
                    if (it != d.nextDue.end()) it->second += roundMs;
                    else if (tr.trig == TrigIdle) d.nextDue[tk] = now;
                    continue;
                }
                if (tr.trig == TrigInterval)
                {
                    auto it = d.nextDue.find(tk);
                    if (it == d.nextDue.end()) d.nextDue[tk] = now + RandBetween(d, tr.minSec, tr.maxSec);
                    else if ((LONG)(now - it->second) >= 0 && !d.inFight)
                    {
                        it->second = now + RandBetween(d, tr.minSec, tr.maxSec);
                        ++d.eventSeq;
                        Fire(d, c, s, set, now, false, ref.trig);
                    }
                }
                else if (tr.trig == TrigIdle)
                {
                    auto it = d.nextDue.find(tk);
                    const DWORD due = std::max(d.lastActivityAt, it == d.nextDue.end() ? 0 : it->second) + (DWORD)tr.minSec * 1000;
                    if ((LONG)(now - due) >= 0 && !d.inFight && !talk)
                    {
                        d.nextDue[tk] = now;         // this trigger's own quiet spell starts again
                        ++d.eventSeq;
                        Fire(d, c, s, set, now, false, ref.trig);
                    }
                }
                else if (tr.trig == TrigInCombat && d.inFight)
                {
                    auto it = d.nextDue.find(tk);
                    // New starts from Studio can arrive after the fight began. Give them
                    // their full first interval, without firing a second combat_start.
                    if (it == d.nextDue.end()) d.nextDue[tk] = now + RandBetween(d, tr.minSec, tr.maxSec);
                    else if ((LONG)(now - it->second) >= 0)
                    {
                        it->second = now + RandBetween(d, tr.minSec, tr.maxSec);
                        ++d.eventSeq;
                        Fire(d, c, s, set, now, false, ref.trig);
                    }
                }
            }
    }

    d.visioneWas = s.inWorld && s.visioneWatching;

    // ---- "pretend its trigger just fired" (menu or web tool)
    for (const TestFireReq& tf : testFire)
        if (const Conversation* c = FindConv(d, tf.id))
        {
            ++d.eventSeq;                            // (0.9.0) its own moment
            const Trigger& tr = TriggerAt(*c, tf.trigIdx >= 0 && tf.trigIdx < TriggerCount(*c) ? tf.trigIdx : 0);
            const bool here = tr.trig == TrigInCutscene && s.cut.scene >= 0;   // (0.6.0) said in the cutscene that plays, now
            CutMoment m;
            if (here)
            {
                m.serial = s.cut.serial;
                m.at = CutClock();
                m.words = CutShown(CutKey(s.cut.scene, s.cut.which));
                d.cutNow = &m;
                d.cutLine = g_cutNow.said.empty() ? nullptr : &g_cutNow.said.back();   // "the one who said it": the last who spoke in it
                d.cutWhen = "right now";
                d.eventKind = EventInCutscene;
                d.eventWhat = m.words;
            }
            Fire(d, *c, here ? inCut : s, set, now, true, tf.trigIdx);
            d.cutNow = nullptr;
            d.cutLine = nullptr;
            if (here) d.eventKind = EventNone, d.eventWhat.clear();
        }

    // ---- start the best one that is waiting, if this is a quiet moment
    const char* blocked = nullptr;
    if (!set.autoPlay) blocked = "automatic dialogues are switched off";
    else if (!s.inWorld) blocked = "not in the world";
    else if (held) blocked = "just arrived";
    else if (holding) blocked = holdWords;
    else if (playActive || ourLineSounding) blocked = "another dialogue is playing";
    else if (talk) blocked = talk;
    else if (ambientOnScreen) blocked = "someone nearby is talking";
    else if (quietFor < (DWORD)set.quietSec * 1000) blocked = "the game just talked";
    else if (d.anyAutoYet && now - d.lastAutoEndAt < (DWORD)set.minGapSec * 1000) blocked = "the last dialogue was a moment ago";
    // ---- a reaction to an event (0.7.11: after watching a Visione memory; a quest or quest step finished, a boss beaten
    // included) plays right after it. Neither the gap between dialogues nor the quiet time after the game talked holds it
    // back: once the player is back in the game it waits only kReactionSettleMs. Never during a hold; a dialogue of ours that
    // plays finishes first (then it starts at once). Reactions go ahead of every other dialogue waiting, and of one the
    // game cut off; between reactions the higher priority goes first, then the one picked first. Its wait for a quiet moment
    // counts only while the player plays and something else keeps it back (someone nearby talking): not while the game holds
    // or talks, not while a dialogue of ours plays, not in the settle. The gap after it applies to the next ordinary one.
    // (0.5.0) in the part of a scene you walk through, what is not meant for the scene waits as while the game talks
    auto mayHere = [&](const Waiting& w) {
        if (!s.scenePlay) return true;
        const Conversation* c = FindConv(d, w.id);
        return c && ForThisScene(d, *c, w.rotation, w.event, s);
    };
    auto aReactionWaits = [&]() {
        for (const Waiting& w : d.waiting)
            if (w.event != EventNone && w.event != EventInCutscene && mayHere(w)) return true;
        return false;
    };
    bool reactionWaits = aReactionWaits();
    auto reactionBlock = [&](bool answer) -> const char* {
        if (!set.autoPlay) return "automatic dialogues are switched off";
        if (!s.inWorld) return "not in the world";
        if (held) return "just arrived";
        if (holding) return holdWords;
        if (playActive || ourLineSounding) return "another dialogue is playing";
        if (talk) return talk;
        if (s.holding) return HoldWords(s.holdWhy);
        if (ambientOnScreen && !answer) return "someone nearby is talking";
        if (now - d.backAt < (answer && d.backByLine ? kAnswerSettleMs : kReactionSettleMs)) return kSettleWords;
        return nullptr;
    };
    // (0.6.0) one for a moment in a cutscene: no quiet time, no gap, no waiting for the game's talk
    const char* cutBlocked = nullptr;
    {
        Guard lk(g_lock);
        if (!set.autoPlay) cutBlocked = "automatic dialogues are switched off";
        else if (!s.inWorld) cutBlocked = "not in the world";
        else if (holding) cutBlocked = holdWords;
        else if (playActive || (g_play.active && g_play.cut.serial)) cutBlocked = "another dialogue is playing";
    }
    const char* evBlocked = reactionBlock(false);
    // (0.5.0) an answer to what someone said does not wait for the subtitle to go: the voice is over long before
    const char* heardBlocked = reactionBlock(true);
    const bool evCounts = !evBlocked || !strcmp(evBlocked, "someone nearby is talking");
    if (reactionWaits && !blocked) blocked = kReactionFirst;
    // ---- a dialogue the game's own talk cut off comes first: played again from its first line, or skipped this time
    // without counting as played (0.7.8). Nothing else starts while it waits - except a reaction to an event (0.7.11).
    PublishCondView(d);    // (0.8.0) what a dialogue's lines and branches check, as of this round's readings
    const char* cutTalk = talk;
    if (s.scenePlay)
    {
        Guard lk(g_lock);
        if (g_cut.active && g_cut.automatic && !CutOffForThisScene(d, s)) cutTalk = kTalkReasons[TalkExclusiveScene];
    }
    const int cutOff = CutOffTick(d, s, set, now, cutTalk, holding, held, quietFor, ambientOnScreen, playActive || ourLineSounding,
                                  reactionWaits ? kReactionFirst : nullptr);
    if (cutOff == CutStarted) blocked = evBlocked = heardBlocked = "another dialogue is playing";
    else if (cutOff == CutWaits && !blocked && cutTalk == talk) blocked = "a dialogue cut off by the game waits to play again";
    // an answer keeps the time it had left while the game stands still
    const DWORD real = ConvNow(), realMs = d.lastRealAt ? real - d.lastRealAt : 0, stoodMs = holding ? realMs : 0;
    d.lastRealAt = real;
    for (size_t i = 0; i < d.waiting.size(); ++i)
    {
        Waiting& w = d.waiting[i];
        if (w.event == EventInCutscene)
        {
            // (0.6.0) at its moment or not at all
            const Conversation* c = FindConv(d, w.id);
            strcpy_s(w.blockedBy, cutBlocked ? cutBlocked : "");
            const LONG late = (LONG)(CutClock() - w.cut.at);
            if (c && set.autoPlay && w.cut.serial == g_cutLive && late <= (LONG)kCutLateMs) continue;
            if (c && !set.autoPlay)
                Decide(d, *c, "would have played (automatic dialogues are off)", PlayOff, w.how, "", w.rotation);
            else if (c)
            {
                const std::string why = w.cut.serial != g_cutLive ? w.cut.words + " was over" : cutBlocked ? cutBlocked : "its moment had passed";
                Decide(d, *c, ("not said: its moment in " + w.cut.words + " has passed (" + why + ")").c_str(), PlayDropped, w.how, why.c_str(), w.rotation);
            }
            d.waiting.erase(d.waiting.begin() + i--);
            continue;
        }
        const bool here = mayHere(w);
        const char* why = w.event == EventHeard ? heardBlocked : w.event ? evBlocked : blocked;
        if (!here && !why) why = kTalkReasons[TalkExclusiveScene];
        if (w.event == EventHeard)
        {
            w.notBefore += stoodMs;
            w.goodUntil += stoodMs;
        }
        // ... and a cutscene, a loading screen and the quiet time after it do not count for one that waits for a cutscene's end
        if (w.event == EventCutscene && (holding || held || !s.inWorld || s.talk == TalkCutscene)) w.goodUntil += realMs;
        if (w.event == EventHeard && !why && (LONG)(ConvNow() - w.notBefore) < 0) why = "the one who spoke is still talking";
        if (w.event && (!evCounts || !here)) w.firedAt = (LONG)(now - (w.firedAt + roundMs)) >= 0 ? w.firedAt + roundMs : now;   // this round does not count
        strcpy_s(w.blockedBy, why ? why : "");
        const Conversation* c = FindConv(d, w.id);
        if (!c) d.waiting.erase(d.waiting.begin() + i--);
        else if (w.event == EventHeard && set.autoPlay)
        {
            if ((LONG)(ConvNow() - w.goodUntil) <= 0) continue;
            const std::string what = "not said: the moment to answer " + w.eventWhat + " has passed" + (why ? std::string(" (") + why + ")" : "");
            Decide(d, *c, what.c_str(), PlayDropped, w.how, why ? why : "the moment has passed", w.rotation);
            d.waiting.erase(d.waiting.begin() + i--);
        }
        else if (w.event == EventCutscene && set.autoPlay)
        {
            if ((LONG)(ConvNow() - w.goodUntil) <= 0) continue;
            const std::string what = "dropped: no quiet moment came in the minute after " + w.eventWhat + (why ? std::string(" (") + why + ")" : "");
            Decide(d, *c, what.c_str(), PlayDropped, w.how, why ? why : "no quiet moment came", w.rotation);
            d.lastTryAt[c->id] = now;
            d.waiting.erase(d.waiting.begin() + i--);
        }
        else if (w.event == EventPet && ConvNow() - w.firedReal > 5000)
        {
            Decide(d, *c, "dropped: petting has passed", PlayDropped, w.how, "petting has passed", w.rotation);
            d.waiting.erase(d.waiting.begin() + i--);
        }
        else if (w.event && set.autoPlay && ConvNow() - w.firedReal > kHoldPatienceMs)
        {
            const std::string what = "dropped: it waited " + LastedWords(ConvNow() - w.firedReal) + " for you to be back in the game";
            Decide(d, *c, what.c_str(), PlayDropped, w.how, why ? why : "", w.rotation);
            d.lastTryAt[c->id] = now;
            d.waiting.erase(d.waiting.begin() + i--);
        }
        else if (!set.autoPlay || now - w.firedAt > (DWORD)set.waitSec * 1000)
        {
            char what[160];
            if (!set.autoPlay) strcpy_s(what, "would have played (automatic dialogues are off)");
            else sprintf_s(what, "dropped: no quiet moment came (%s)", why ? why : "no reason");
            Decide(d, *c, what, set.autoPlay ? PlayDropped : PlayOff, w.how, set.autoPlay ? (why ? why : "") : "", w.rotation);
            d.lastTryAt[c->id] = now;
            d.waiting.erase(d.waiting.begin() + i--);
        }
    }
    reactionWaits = aReactionWaits();
    int best = -1;
    if (!cutBlocked && cutOff != CutStarted)
    {
        // (0.6.0) for a moment in the cutscene: the highest priority, then the earlier moment, then one at random
        int ties = 0;
        for (size_t i = 0; i < d.waiting.size(); ++i)
        {
            const Waiting& w = d.waiting[i];
            if (w.event != EventInCutscene) continue;
            const int p = FindConv(d, w.id)->rule.priority, b = best >= 0 ? FindConv(d, d.waiting[best].id)->rule.priority : 0;
            const LONG earlier = best >= 0 ? (LONG)(d.waiting[best].cut.at - w.cut.at) : 0;
            if (best < 0 || p > b || (p == b && earlier > 0)) best = (int)i, ties = 1;
            else if (p == b && !earlier && !d.testDice && Roll100(d) % ++ties == 0) best = (int)i;
        }
    }
    if (best >= 0) {}
    else if (reactionWaits)
    {
        int ties = 0;
        for (size_t i = 0; i < d.waiting.size(); ++i)
        {
            const Waiting& w = d.waiting[i];
            if (!w.event || w.event == EventInCutscene || !mayHere(w) || (w.event == EventHeard ? heardBlocked != nullptr || (LONG)(ConvNow() - w.notBefore) < 0 : evBlocked != nullptr)) continue;
            // two of a scene's lines are answered in the order they were said
            if (best >= 0 && AnswersAnotherLine(d.waiting[best], &w.heard) && w.event == EventHeard)
            {
                if ((LONG)(w.heard.at - d.waiting[best].heard.at) < 0) best = (int)i, ties = 1;
                continue;
            }
            const int p = FindConv(d, w.id)->rule.priority, b = best >= 0 ? FindConv(d, d.waiting[best].id)->rule.priority : 0;
            if (best < 0 || p > b) best = (int)i, ties = 1;
            // several answers to someone: one at random
            else if (p == b && w.event == EventHeard && d.waiting[best].event == EventHeard && !d.testDice && Roll100(d) % ++ties == 0) best = (int)i;
        }
    }
    else if (!blocked && !d.waiting.empty())
    {
        int ties = 0;
        for (size_t i = 0; i < d.waiting.size(); ++i)
        {
            if (d.waiting[i].event == EventInCutscene || !mayHere(d.waiting[i])) continue;
            const Conversation* c = FindConv(d, d.waiting[i].id);
            const Conversation* b = best >= 0 ? FindConv(d, d.waiting[best].id) : nullptr;
            if (!b || c->rule.priority > b->rule.priority)
            {
                best = (int)i;
                ties = 1;
            }
            else if (c->rule.priority == b->rule.priority && (Roll100(d) % ++ties) == 0) best = (int)i;
        }
    }
    if (best >= 0)
    {
        const Conversation conv = *FindConv(d, d.waiting[best].id);
        const Waiting w = d.waiting[best];
        d.waiting.erase(d.waiting.begin() + best);
        const char* why = "";
        char msg[200] = {};
        bool started = false;
        bool rotCond = false;
        const Conversation* rot = nullptr;
        const char* rotBlock = nullptr;
        const int ti = w.trigIdx >= 0 && w.trigIdx < TriggerCount(conv) ? w.trigIdx : 0;
        const bool inCutscene = w.event == EventInCutscene;
        const Situation& sit = inCutscene ? inCut : s;
        const char* gone = !SpeaksAsHeard(conv) ? nullptr : w.event == EventHeard ? HeardGone(w.heard) : inCutscene ? CutSpeakerGone(w.heard) : nullptr;
        // it may have played since that line was said: how often and how soon again it may is looked at once more
        const char* limit = w.event == EventHeard && w.how == HowAuto && w.rotation.empty() ? RepeatBlock(d, conv) : nullptr;
        if (!limit && w.event == EventHeard && w.how == HowAuto && w.rotation.empty() && WaitLeftMs(d, conv, now) > 0) limit = "its own wait: it played a moment ago";
        if (limit)
        {
            sprintf_s(msg, "not said: %s", limit);
            Decide(d, conv, msg, PlayLimit, w.how, limit, w.rotation);
        }
        else if (gone)
        {
            sprintf_s(msg, "not said: %s", gone);
            Decide(d, conv, msg, PlayMissing, w.how, gone, w.rotation);
        }
        else if (w.rotation.empty() && !EvalTriggerReq(TriggerAt(conv, ti), sit, &why, BountyRange(d, conv, TriggerAt(conv, ti).trig)))
        {
            sprintf_s(msg, "dropped: %s", why);
            Decide(d, conv, msg, PlayConditions, w.how, why, w.rotation);
        }
        else if (!EvalWhen(d, conv.rule, sit, &why, nullptr, nullptr, &conv.id))
        {
            sprintf_s(msg, "dropped: %s", why);
            Decide(d, conv, msg, PlayConditions, w.how, why, w.rotation);
        }
        else if (w.rotation.empty() && (rotBlock = RotationRuleBlock(d, conv, sit, &rotCond, &rot)) != nullptr)
        {
            // (0.9.0) a member that keeps its own start: its rotation's conditions are checked again too, and its switches
            char reason[200];
            if (rotCond) sprintf_s(reason, "%s (a condition of its rotation '%.60s')", rotBlock, rot ? rot->name.c_str() : "");
            else strcpy_s(reason, rotBlock);
            sprintf_s(msg, "dropped: %s", reason);
            Decide(d, conv, msg, PlayConditions, w.how, reason, w.rotation);
        }
        else
        {
            if (w.event && !inCutscene)
            {
                Guard lk(g_lock);
                if (g_cut.active) CutOffEnd("a reaction to " + w.eventWhat + " went first");
            }
            int fail = -1;
            const HeardLine* const said = (w.event == EventHeard && !w.heard.file.empty()) || (inCutscene && SpeaksAsHeard(conv)) ? &w.heard : nullptr;
            started = ConvStartWith(conv, msg, sizeof(msg), w.how, w.rotation, 0, 0, 0, 0, nullptr, &fail, ti, said, w.stopLine, inCutscene ? &w.cut : nullptr);
            if (started && inCutscene) Decide(d, conv, ("started in " + w.eventWhat).c_str());
            else if (started) Decide(d, conv, w.event ? ("started as a reaction to " + w.eventWhat).c_str() : "started");
            else if (fail == PlayConditions)
            {
                // (0.8.0) nothing to say: not counted as played - no count, own wait, rotation turn, gap, flags or changes
                const std::string what = std::string("not started: ") + msg + " - not counted as played";
                Decide(d, conv, what.c_str(), PlayConditions, w.how, msg, w.rotation);
            }
            else
            {
                char what[240];
                sprintf_s(what, "could not start: %s", msg);
                Decide(d, conv, what, fail >= 0 ? fail : strstr(msg, " needs ") ? PlayMissing : PlayFailed, w.how, msg, w.rotation);
                d.lastTryAt[conv.id] = now;
            }
        }
        // one answer is enough: the others that waited for what someone said stay silent this time (not the answer to another
        // line of a scene: that one is said next)
        if (started && w.event == EventHeard)
            for (size_t i = d.waiting.size(); i > 0; --i)
                if (d.waiting[i - 1].event == EventHeard && !AnswersAnotherLine(d.waiting[i - 1], &w.heard))
                {
                    if (const Conversation* c = FindConv(d, d.waiting[i - 1].id)) Decide(d, *c, ("not said this time: '" + conv.name + "' answered first").c_str());
                    d.waiting.erase(d.waiting.begin() + i - 1);
                }
        reactionWaits = aReactionWaits();
    }
    // when the next answer may start: the background thread does a round right then
    DWORD due = 0;
    for (const Waiting& w : d.waiting)
        if (w.event == EventHeard && (LONG)(w.notBefore - ConvNow()) > 0 && (!due || (LONG)(w.notBefore - due) < 0)) due = w.notBefore;
    // (0.6.0) ... or the next moment in the cutscene; while one is waiting for its turn, or the scene is not known yet, soon again
    LONG in = -1;
    if (d.cutNextOn) in = std::max<LONG>(0, (LONG)(d.cutNext - CutClock()) - (LONG)kCutLeadMs);
    for (const Waiting& w : d.waiting)
        if (w.event == EventInCutscene) in = in < 0 ? 60 : std::min<LONG>(in, 60);
    if (g_cutWanted && g_cutNow.on && g_cutNow.scene < 0 && CutClock() - g_cutNow.beganCut < 2000) in = in < 0 ? 100 : std::min<LONG>(in, 100);
    if (in >= 0 && (!due || (LONG)(due - ConvNow()) > in)) due = ConvNow() + (DWORD)in;
    InterlockedExchange(&g_hearDue, (LONG)due);
    // the rule holding back what waits, in the words the Now list's "Coming up" uses, with the seconds left where it counts
    // down. While a reaction waits it is the reaction's rule (it does not wait for the gap or the quiet time; the settle is
    // not shown).
    const char* shown = reactionWaits ? (evBlocked == kSettleWords ? nullptr : evBlocked) : blocked == kReactionFirst ? nullptr : blocked;
    std::string holdBack;
    int holdBackSec = -1;
    if (shown)
    {
        if (!strcmp(shown, "the game just talked"))
        {
            holdBackSec = (int)(((DWORD)set.quietSec * 1000 - quietFor + 999) / 1000);
            holdBack = "quiet time after the game talked: " + Countdown((DWORD)holdBackSec * 1000) + " left";
        }
        else if (!strcmp(shown, "the last dialogue was a moment ago"))
        {
            holdBackSec = (int)(((DWORD)set.minGapSec * 1000 - (now - d.lastAutoEndAt) + 999) / 1000);
            holdBack = "gap between automatic dialogues: " + Countdown((DWORD)holdBackSec * 1000) + " left";
        }
        else if (!strcmp(shown, "just arrived"))
        {
            holdBackSec = (int)((holdMs - std::min<DWORD>(holdMs, now - d.worldSince) + 999) / 1000);
            holdBack = "just arrived in the world: " + Countdown((DWORD)holdBackSec * 1000) + " left";
        }
        else if ((talk && !strcmp(shown, talk)) || !strcmp(shown, "someone nearby is talking")) holdBack = std::string("the game is talking (") + shown + ")";
        else holdBack = shown;
    }

    if (d.loggedThisRound > 20) Log("auto: ... and %d more decisions in this round (the Now list and each conversation's details show them all)", d.loggedThisRound - 20);

    // ---- what the menu and the web tool show
    {
        Guard lk(g_lock);
        g_quiet.talking = talk != nullptr || ambientOnScreen;
        g_quiet.heardGameTalk = d.heardGameTalk;
        strcpy_s(g_quiet.why, talk ? talk : ambientOnScreen ? "someone nearby is talking" : "");
        g_quiet.paused = paused;
        g_quiet.loading = loading;
        // what is left of the quiet time after the game talked (on the play clock): a dialogue the game's talk held goes on after it
        g_quiet.afterTalkMs = talk ? (DWORD)set.quietSec * 1000 : quietFor < (DWORD)set.quietSec * 1000 ? (DWORD)set.quietSec * 1000 - quietFor : 0;
        g_dirView.talking = talk != nullptr;
        strcpy_s(g_dirView.talkWhy, talk ? talk : ambientOnScreen ? "someone nearby is talking" : "");
        g_dirView.inFight = d.inFight;
        g_dirView.paused = paused;
        g_dirView.loading = loading;
        g_dirView.pauseKnown = s.holdKnown;
        g_dirView.holdWhy = holding ? s.holdWhy : 0;
        g_dirView.holdForSec = holding ? s.holdForSec : 0;
        g_dirView.quietForSec = (int)(quietFor / 1000);
        g_dirView.weatherKnown = s.inWorld && s.hasWeather && d.weatherKnown;
        g_dirView.weather = d.weather;
        g_dirView.weatherChanging = d.weatherRaw != d.weather;
        g_dirView.weatherForSec = (int)((now - d.weatherSince) / 1000);
        g_dirView.tempKnown = s.inWorld && s.hasTemp && d.tempKnown && d.temp >= 0;
        g_dirView.temp = d.temp;
        g_dirView.tempRaw = d.tempRaw;
        g_dirView.tempChanging = d.tempRaw != d.temp;
        g_dirView.tempForSec = (int)((now - d.tempSince) / 1000);
        g_dirView.holdBack = holdBack;
        g_dirView.holdBackSec = holdBackSec;
        g_dirView.waiting = d.waiting;
        g_dirView.recent = d.recent;
        g_dirView.areaIds.clear();
        g_dirView.areaNames.clear();
        for (size_t i = 0; i < d.areas.size() && s.inWorld; ++i)
            if (d.areaTrack[i].inside)
            {
                g_dirView.areaIds.push_back(d.areas[i].id);
                g_dirView.areaNames.push_back(d.areas[i].name);
            }
    }
}

// ---- what each conversation would do right now, for the menu --------------------------------------
//
// Worked out by the background thread after each round of the automatic player, while the menu is
// open, from the same reading and with the same checks (Fire's order: switches, how often, its own
// wait, conditions). Rows whose details are open get every condition with its current value.

struct LiveEntry
{
    std::string id;
    bool could = false;            // if its moment came now, it would start (chance and the quiet moment aside)
    std::string why;               // the first reason it would not, in plain words
    int waitLeftSec = 0;           // its own wait between plays: seconds left
    int nextInSec = -1;            // timers (every so often, after a quiet while, during a fight): seconds to its next moment, -1 not known
    bool open = false;             // details shown: `items` and `members` are filled
    std::vector<CondItem> items;   // every condition with its current value
    std::vector<CondItem> members; // a rotation: each of its conversations, can it take its turn
    std::vector<TreeRow> tree;     // (0.8.0) a dialogue with branches or lines that play only if: its lines and branches, live
};
static std::vector<LiveEntry> g_live;            // guarded by g_lock
static volatile LONG g_liveDirty = 0;            // build it once even with the menu closed (offline checks, menu opening)

static int NextMomentSec(const Director& d, const Conversation& c, DWORD realNow, uint32_t disabledTrig = 0)
{
    const DWORD now = ClockNow(d, realNow);    // while the clock stands, the time left stands too
    int best = -1;
    for (int ti = 0; ti < TriggerCount(c); ++ti)
    {
        const Trigger& tr = TriggerAt(c, ti);
        if ((disabledTrig & (1u << tr.trig)) || !TriggerAvailable(tr.trig)) continue;
        int sec = -1;
        auto it = d.nextDue.find(TrigKey(c.id, ti));
        if (tr.trig == TrigInterval || (tr.trig == TrigInCombat && d.inFight))
        {
            if (it == d.nextDue.end()) continue;
            sec = (LONG)(it->second - now) > 0 ? (int)((it->second - now + 999) / 1000) : 0;
        }
        else if (tr.trig == TrigIdle)
        {
            const DWORD due = std::max(d.lastActivityAt, it == d.nextDue.end() ? 0 : it->second) + (DWORD)tr.minSec * 1000;
            sec = (LONG)(due - now) > 0 ? (int)((due - now + 999) / 1000) : 0;
        }
        if (sec >= 0 && (best < 0 || sec < best)) best = sec;
    }
    return best;
}

static std::unordered_map<std::string, size_t> g_liveAt;   // guarded by g_lock: id -> place in g_live

static void BuildLive(const Director& d, const Situation& s, DWORD now, const std::vector<Speaker>& speakers)
{
    const size_t n = d.convs.size();
    // the switches and how often, for all of them in one go under the lock
    struct Pre { const char* sw = nullptr; bool playerOff = false; const char* rep = nullptr; std::string missing; };
    std::vector<Pre> pre(n);
    std::vector<std::string> open;
    std::unordered_map<std::string, std::vector<std::string>> turns;   // each rotation's turns this round (0.7.11)
    uint32_t disabledTrig = 0;
    {
        Guard lk(g_lock);
        open = g_openIds;
        disabledTrig = g_player.disabledTrig;
        for (const auto& kv : g_mem.turns) turns[kv.first] = kv.second;
        const bool rotOff = (disabledTrig & (1u << TrigRotation)) != 0;
        for (size_t i = 0; i < n; ++i)
        {
            const Conversation& c = d.convs[i];
            Pre& p = pre[i];
            if (!c.enabled) { p.sw = "switched off in the web tool"; p.playerOff = true; }
            else if (IsDisabledByPlayer(c.id)) { p.sw = "switched off by you"; p.playerOff = true; }
            else if (c.isRotation && rotOff) p.sw = "rotations are switched off in Settings";
            else
            {
                bool anyAuto = false, anyOn = false;
                for (int ti = 0; ti < TriggerCount(c); ++ti)
                {
                    const int tk = TriggerAt(c, ti).trig;
                    if (tk == TrigManual || tk == TrigRotation) continue;
                    anyAuto = true;
                    if (!(disabledTrig & (1u << tk))) anyOn = true;
                }
                if (anyAuto && !anyOn && !c.alsoBackup) p.sw = "its kind of start is switched off in Settings";
                else if (KeepsOwnStart(c))
                {
                    // (0.9.0) a member that keeps its own start: its rotation's switches count for it too
                    const Conversation* rot = FindConv(d, c.rotation);
                    if (!rot || !rot->isRotation) p.sw = "its rotation is not in the dialogues file";
                    else if (!rot->enabled) p.sw = "its rotation is switched off in the web tool";
                    else if (IsDisabledByPlayer(rot->id)) p.sw = "its rotation is switched off by you";
                }
            }
            if (!c.isRotation)
            {
                p.rep = RepeatBlockLocked(d, c);
                if (!p.sw) p.missing = MissingFor(c);
            }
        }
    }
    std::vector<LiveEntry> out(n);
    std::vector<const char*> condWhy(n, nullptr);   // null: its conditions hold
    std::vector<const char*> emptyWhy(n, nullptr);  // non-null: branching dialogue with nothing to say right now
    for (size_t i = 0; i < n; ++i)
    {
        const Conversation& c = d.convs[i];
        const Pre& p = pre[i];
        LiveEntry& e = out[i];
        e.id = c.id;
        e.open = !open.empty() && HasId(open, c.id);
        e.waitLeftSec = (int)((WaitLeftMs(d, c, now) + 999) / 1000);
        e.nextInSec = NextMomentSec(d, c, now, disabledTrig);
        const char* first = p.sw;
        std::string firstS;
        if (!first)
        {
            bool anyAuto = false, anyAvail = false;
            for (int ti = 0; ti < TriggerCount(c); ++ti)
            {
                const int tk = TriggerAt(c, ti).trig;
                if (tk == TrigManual || tk == TrigRotation) continue;
                anyAuto = true;
                if (TriggerAvailable(tk)) anyAvail = true;
            }
            if (anyAuto && !anyAvail && !c.alsoBackup) first = "this kind of start cannot be recognised in this game version";
        }
        if (!first && !c.isRotation && c.steps.empty()) first = "it has no lines";
        if (!first) first = p.rep;
        if (!first && e.waitLeftSec > 0) firstS = "may play again in " + Countdown((DWORD)e.waitLeftSec * 1000);
        const char* why = "";
        bool holds = EvalWhen(d, c.rule, s, &why, e.open ? &e.items : nullptr, &speakers, c.isRotation ? nullptr : &c.id);
        // (0.9.0) a member that keeps its own start: its rotation's conditions too, listed after its own
        if (KeepsOwnStart(c))
            if (const Conversation* rot = FindConv(d, c.rotation))
                if (rot->isRotation)
                {
                    std::vector<CondItem> rotItems;
                    const char* rwhy = "";
                    const bool rh = EvalWhen(d, rot->rule, s, &rwhy, e.open ? &rotItems : nullptr, &speakers);
                    for (CondItem& it : rotItems)
                    {
                        it.text = "Its rotation '" + rot->name + "': " + it.text;
                        e.items.push_back(std::move(it));
                    }
                    if (holds && !rh)
                    {
                        holds = false;
                        why = rwhy;
                    }
                }
        condWhy[i] = holds ? nullptr : why;
        if (!c.isRotation && c.branching && holds && WalkFrom(c, 0, 0, true, nullptr, nullptr, s, d, speakers).line < 0)
            emptyWhy[i] = "it has nothing to say right now (no branch or line condition holds)";
        if (!first && firstS.empty() && !holds) first = why;
        if (e.open && !c.isRotation && c.branching) TreeRows(d, c, s, speakers, 0, (int)c.prog.size(), 0, e.tree);
        if (c.isRotation)
        {
            // its conversations were worked out above (they come before the rotations): the same checks as MemberBlock. From
            // 0.7.11 by rounds (FireRotation): those that had their turn this round wait for the next one, and the highest
            // priority among the others goes first; when every one that can play has had its turn, the next pick opens a new round.
            // (0.9.1, CONTRACT.md 6m) "wait": the rotation lands among every backup that could still play some day (`left` null),
            // so the rounds and priorities are worked out among those, and one that cannot play right now makes it quiet this time
            const bool waitMode = c.ifCannot == IfCannotWait;
            int can = 0, fresh = 0, roles = 0, playNow = 0;
            int top = 0;                                      // the highest priority among those that can and have not had their turn
            std::vector<const char*> blocks, lefts;
            std::vector<char> had;
            auto mem = d.members.find(c.id);
            const auto tu = turns.find(c.id);
            if (mem != d.members.end())
                for (int m : mem->second)
                {
                    const Conversation& mc = d.convs[m];
                    const char* sw = pre[m].playerOff ? pre[m].sw : nullptr;
                    const char* block = !mc.enabled ? "switched off in the web tool" : mc.steps.empty() ? "it has no lines" : sw ? sw
                                        : pre[m].rep ? pre[m].rep : out[m].waitLeftSec > 0 ? "it played a moment ago (its own wait)"
                                        : condWhy[m] ? condWhy[m] : emptyWhy[m];
                    // left out of a "wait" landing: switched off, no lines, or its repeat limit used up (as LandBlock)
                    const char* left = !mc.enabled ? "switched off in the web tool" : mc.steps.empty() ? "it has no lines" : sw ? sw
                                       : pre[m].rep && d.playthrough ? pre[m].rep : nullptr;
                    const bool turned = tu != turns.end() && HasId(tu->second, mc.id);
                    if (mc.role != RoleBackup) ++roles;
                    if (IsRotationBackup(mc))                 // (0.9.0 / 0.9.2) backups (including multi-start alsoBackup) take turns
                    {
                        const bool takes = waitMode ? left == nullptr : block == nullptr;
                        can += takes;
                        fresh += takes && !turned;
                        playNow += block == nullptr;
                    }
                    else if (!out[m].could && !out[m].why.empty()) block = out[m].why.c_str();   // every reason, as its own details give it
                    blocks.push_back(block);
                    lefts.push_back(left);
                    had.push_back(turned);
                }
            const bool roundOver = can > 0 && fresh == 0;     // the next pick opens a new round: every one that can play counts again
            bool any = false;
            auto takes = [&](size_t k) { return waitMode ? !lefts[k] : !blocks[k]; };
            if (mem != d.members.end())
                for (size_t k = 0; k < mem->second.size(); ++k)
                    if (IsRotationBackup(d.convs[mem->second[k]]) && takes(k) && (roundOver || !had[k]) && (!any || d.convs[mem->second[k]].rule.priority > top))
                    {
                        top = d.convs[mem->second[k]].rule.priority;
                        any = true;
                    }
            // (0.9.1) "wait": would the one it lands on next play? In turn: the first after the one that had the latest turn; else any
            // of the first in line may be landed on - nothing would play if none of them can play right now
            bool landPlays = false;
            if (waitMode && any && mem != d.members.end())
            {
                const std::string last = tu == turns.end() || tu->second.empty() ? std::string() : tu->second.back();
                const size_t cnt = mem->second.size();
                size_t start = 0;
                if (c.order == OrderInTurn)
                    for (size_t k = 0; k < cnt; ++k)
                        if (!last.empty() && d.convs[mem->second[k]].id == last) start = k + 1;
                for (size_t j = 0; j < cnt; ++j)
                {
                    const size_t k = (start + j) % cnt;
                    const Conversation& mc = d.convs[mem->second[k]];
                    if (!IsRotationBackup(mc) || !takes(k) || (!roundOver && had[k]) || mc.rule.priority != top) continue;
                    landPlays = landPlays || !blocks[k];
                    if (c.order == OrderInTurn) break;      // in turn: only this one
                }
            }
            if (e.open && mem != d.members.end())
                for (size_t k = 0; k < mem->second.size(); ++k)
                {
                    const Conversation& mc = d.convs[mem->second[k]];
                    const char* block = blocks[k];
                    CondItem it;
                    it.mark = block ? 2 : 1;
                    it.text = mc.name;
                    if (!IsRotationBackup(mc))
                    {
                        // (0.9.0) not one of the backups: it plays at its own start
                        it.value = std::string(mc.role == RoleParticular ? "first for its own moment" : "at its own moment") + " (not one of the backups) - " +
                                   (block ? std::string("not now: ") + block : std::string("ready when that moment comes"));
                        e.members.push_back(it);
                        continue;
                    }
                    if (waitMode)
                    {
                        // (0.9.1) "wait": left out only when it can never play again; else by rounds and priority, and one the rotation
                        // may land on that cannot play right now makes it quiet this time
                        const char* left = lefts[k];
                        if (left) it.value = std::string(left) + " - the rotation does not land on it";
                        else if (had[k] && !roundOver)
                        {
                            it.mark = 2;
                            it.value = "has had its turn this round - it comes again once every one it can land on has had theirs";
                        }
                        else if (mc.rule.priority < top)
                        {
                            it.mark = 2;
                            it.value = "one with a higher priority comes first this round (" + std::to_string(mc.rule.priority) + " here, " + std::to_string(top) +
                                       " there)";
                        }
                        else if (block)
                            it.value = std::string("the rotation may land on it, but it cannot play right now (") + block + ") - then nothing plays this time";
                        else it.value = mc.rule.priority ? "could take its turn (priority " + std::to_string(mc.rule.priority) + ")" : std::string("could take its turn");
                    }
                    else if (block) it.value = block;
                    else if (had[k] && !roundOver)
                    {
                        it.mark = 2;
                        it.value = "has had its turn this round - it comes again once every one that can play has had theirs";
                    }
                    else if (mc.rule.priority < top)
                    {
                        it.mark = 2;
                        it.value = "could play, but one with a higher priority goes first this round (" + std::to_string(mc.rule.priority) + " here, " +
                                   std::to_string(top) + " there)";
                    }
                    else it.value = mc.rule.priority ? "could take its turn (priority " + std::to_string(mc.rule.priority) + ")" : std::string("could take its turn");
                    // (0.9.0) a backup's own chance counts; beside members that keep their own start, each backup says it is one
                    if (!block && mc.rule.chance < 100)
                        it.value += " - its own chance " + std::to_string(mc.rule.chance) + " %" + (waitMode ? " (a miss when it is landed on: nothing plays this time)" : "");
                    if (mc.alsoBackup)
                        it.value = std::string("also backup (and ") + (mc.role == RoleParticular ? "first for its own moment" : "at its own moment") + ") - " + it.value;
                    else if (roles) it.value = "backup - " + it.value;
                    e.members.push_back(it);
                }
            if (waitMode)
            {
                // (0.9.1) "wait": nothing would play when none can play any more, or when the one it would land on cannot play now
                if (!first && firstS.empty() && !can) first = roles ? "none of its backups can play any more" : "none of its dialogues can play any more";
                if (!first && firstS.empty() && !landPlays)
                    first = playNow ? "the dialogue it would land on next cannot play right now - nothing would play this time"
                                    : roles ? "none of its backups can play right now" : "none of its dialogues can play right now";
            }
            else if (!first && firstS.empty() && !can) first = roles ? "none of its backups can play right now" : "none of its dialogues can play right now";
        }
        else if (!first && firstS.empty() && !p.missing.empty()) firstS = "needs " + p.missing + " here";
        e.why = first ? first : firstS;
        e.could = e.why.empty();
    }
    std::unordered_map<std::string, size_t> at;
    at.reserve(n);
    for (size_t i = 0; i < n; ++i) at[out[i].id] = i;
    Guard lk(g_lock);
    g_live.swap(out);
    g_liveAt.swap(at);
}
