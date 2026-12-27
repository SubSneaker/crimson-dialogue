// The scenes of the game that run around the player (0.5.0, CONTRACT.md 6t): the condition "only during these scenes"
// (when.duringScenes), and what the web tool shows as running now and just seen. Included by ui.inc after visione.inc.
// Runs on the background thread, right after each reading of the situation (ui.inc AutoTick). Reading only.
//
// A scene is one script file of the game (kScenes, scene_data.h, made by re\gen_scenes.py): cutscene parts, and parts you play
// (a fight, a walk, a talk). The game's scene manager lists the scenes that run now (sense.inc stageMap: count, records;
// record: handle, scene object). Seen on the running game (Steam build 27471360, re\inv\scene\FINDINGS.md), for all 11 listed:
//   - scene object +0x50 -> its definition, whose +0x1B8 points at the characters of the file's name ("cd_seq_quest_..._3350_dlc");
//   - scene object +0xD4 its place, +0xE0 / +0xEC the box its people stand in, +0xF8 / +0x104 the (large) box around it in
//     which the game keeps it running: three floats each.
// So the list also has scenes that wait in another corner of the same castle. One counts as "now" when it has the player (its
// cutscene plays, or it keeps the talking to itself), or when the player is within 200 m of its people. Where the player is not
// inside the scene's own large box the two places cannot be compared (another field), and being listed is enough. For a third of
// a second now and then that is also so for a scene known to be far away (seen 2026-12-23: the prison's, 290 m off, "ran" 19
// times during the scene next to it), so a scene seen far away counts as far for 10 s more.
// The two offsets to the name are checked on every scene; if they stop fitting, the definition is searched for a pointer to
// such a name once, and what is found is used from then on.

static const size_t kSceneCount = sizeof(kScenes) / sizeof(kScenes[0]);
static const float kSceneNearM = 200.0f;
static const DWORD kSceneAfterMs = 30000;        // play time after a scene is over in which it still counts
static const size_t kSceneSeenMax = 40;

static int SceneFind(const char* key)            // kScenes is sorted by byte order
{
    size_t lo = 0, hi = kSceneCount;
    while (lo < hi)
    {
        const size_t mid = (lo + hi) / 2;
        const int c = strcmp(kScenes[mid].scene, key);
        if (c == 0) return (int)mid;
        if (c < 0) lo = mid + 1;
        else hi = mid;
    }
    return -1;
}

static std::string SceneShown(const std::string& key)
{
    const int i = SceneFind(key.c_str());
    return i >= 0 ? std::string("'") + kScenes[i].name + "'" : "'" + key + "'";
}

static uint32_t g_sceneDef = 0x50, g_sceneName = 0x1B8;   // background thread; learned again when they stop fitting

// A scene file's name at p: "cd_", lower-case letters, digits and '_', up to 80 characters. "" otherwise.
static std::string SceneNameAt(uintptr_t p)
{
    char b[88] = {};
    if (p < 0x10000 || p >= 0x7FFFFFFF0000ull) return std::string();
    size_t n = sizeof(b) - 1;
    while (n >= 8 && !FReadMem(p, b, n)) n /= 2;          // the text may end right before memory that cannot be read
    if (n < 8 || memcmp(b, "cd_", 3)) return std::string();
    b[n] = 0;
    std::string s(b);
    return s.size() < n && SceneNameOk(s) ? s : std::string();
}

static std::string SceneNameOf(uintptr_t obj)
{
    const uintptr_t def = FRdPtr(obj + g_sceneDef);
    return IsPtr(def) ? SceneNameAt(FRdPtr(def + g_sceneName)) : std::string();
}

// Looks for the way to the name in one scene object. Only a name of the table counts, so chance cannot fool it.
static bool SceneLearn(uintptr_t obj)
{
    for (uint32_t d = 0x20; d <= 0xA0; d += 8)
    {
        const uintptr_t def = FRdPtr(obj + d);
        if (!IsPtr(def)) continue;
        for (uint32_t o = 0x100; o <= 0x300; o += 8)
        {
            const std::string s = SceneNameAt(FRdPtr(def + o));
            if (s.empty() || SceneFind(s.c_str()) < 0) continue;
            g_sceneDef = d;
            g_sceneName = o;
            Log("scenes: the name of a running scene is now read at +0x%X, +0x%X (found again in this game version)", d, o);
            return true;
        }
    }
    return false;
}

// Metres from the player to the box the scene's people stand in; -1 when the two places cannot be compared.
static float SceneDistance(uintptr_t obj, const float* pos)
{
    float b[12];                                           // people: min, max; around: min, max
    if (!FReadMem(obj + 0xE0, b, sizeof(b))) return -1;
    for (int i = 0; i < 12; ++i)
        if (!(b[i] > -1.0e6f && b[i] < 1.0e6f)) return -1;
    float d2 = 0;
    for (int i = 0; i < 3; ++i)
    {
        if (b[i] > b[i + 3] || b[i + 6] > b[i + 9] || b[i + 6] == b[i + 9]) return -1;
        if (pos[i] < b[i + 6] || pos[i] > b[i + 9]) return -1;
        const float d = pos[i] < b[i] ? b[i] - pos[i] : pos[i] > b[i + 3] ? pos[i] - b[i + 3] : 0;
        d2 += d * d;
    }
    return sqrtf(d2);
}

static const DWORD kSceneFarMs = 10000;
static std::vector<std::pair<int, DWORD>> g_sceneFar;     // background thread: scenes measured too far away, and when last

// Is this scene near enough: `meters` as measured now, -1 = cannot be compared.
static bool SceneNear(int scene, float meters, DWORD now)
{
    auto it = std::find_if(g_sceneFar.begin(), g_sceneFar.end(), [&](const std::pair<int, DWORD>& f) { return f.first == scene; });
    if (meters < 0) return it == g_sceneFar.end() || now - it->second > kSceneFarMs;
    if (meters <= kSceneNearM)
    {
        if (it != g_sceneFar.end()) g_sceneFar.erase(it);
        return true;
    }
    if (it != g_sceneFar.end()) it->second = now;
    else g_sceneFar.push_back({scene, now});
    return false;
}

// Reads the running scenes of the table into s.scenes; s.hasScenes = the list and the names could be read.
static void SceneRead(Situation& s)
{
    const SenseApi& a = g_sense;
    s.hasScenes = false;
    s.scenes.clear();
    if (!a.stageMap || !s.inWorld) return;
    const uintptr_t mgr = StageManager(s.steered);
    if (!mgr) return;
    const uint32_t n = FRd32(mgr + a.stageMapCount);
    const uintptr_t recs = FRdPtr(mgr + a.stageMapRecs);
    if (n > 4096 || (n && !IsPtr(recs))) return;
    std::vector<uintptr_t> ptrs(n);
    if (n && !FReadMem(recs, ptrs.data(), (size_t)n * 8)) return;
    uint64_t playing = 0, exclusive = 0;
    StageHandles(s.steered, &playing, &exclusive);
    int named = 0;
    std::vector<uintptr_t> objs;
    static DWORD learnAt = 0;
    for (int round = 0; round < 2; ++round)
    {
        for (uintptr_t rec : ptrs)
        {
            uint64_t h = 0;
            if (!IsPtr(rec) || !FRd(rec + a.stageMapHandle, h) || !(h & 0x1FFFFFFF)) continue;
            const uintptr_t obj = FRdPtr(rec + a.stageMapObj);
            if (!IsPtr(obj)) continue;
            if (!round) objs.push_back(obj);
            const std::string key = SceneNameOf(obj);
            if (key.empty()) continue;
            ++named;
            const int idx = SceneFind(key.c_str());
            if (idx < 0) continue;                          // weather, music, shops, a Visione memory
            SceneNow x;
            x.scene = idx;
            x.hasYou = h == playing || h == exclusive;
            x.cut = h == playing;
            x.meters = s.hasPos ? SceneDistance(obj, s.pos) : -1;
            x.now = SceneNear(idx, x.meters, ConvNow()) || x.hasYou;
            bool twice = false;
            for (SceneNow& y : s.scenes)
                if (y.scene == idx)
                {
                    twice = true;
                    if ((x.now && !y.now) || (x.hasYou && !y.cut)) y = x;
                }
            if (!twice) s.scenes.push_back(x);
        }
        if (named || objs.empty() || (learnAt && ConvNow() - learnAt < 10000)) break;
        learnAt = ConvNow() | 1;
        bool learned = false;
        for (uintptr_t o : objs)
            if (SceneLearn(o))
            {
                learned = true;
                break;
            }
        if (!learned) break;
    }
    s.hasScenes = objs.empty() || named > 0;
}

struct SceneSeen { int scene = -1; int64_t ms = 0; bool running = false; };
static std::vector<SceneSeen> g_sceneSeen;       // guarded by g_lock; newest first, for the web tool's "just seen in your game"

struct SceneOver { int scene = -1; DWORD playMs = 0; };
static std::vector<SceneOver> g_sceneOver;       // background thread: over a moment ago
static std::vector<int> g_sceneWas;              // background thread: the scenes that counted at the last reading
static DWORD g_sceneTickAt = 0;

static void CutReset();
static void SceneReset()
{
    CutReset();
    g_sceneOver.clear();
    g_sceneWas.clear();
    g_sceneFar.clear();
    g_sceneTickAt = 0;
    g_sceneDef = 0x50;
    g_sceneName = 0x1B8;
    Guard lk(g_lock);
    g_sceneSeen.clear();
}

// One reading: which scenes run, which ended, and what the web tool shows.
static void SceneTick(Situation& s, DWORD now)
{
    SceneRead(s);
    bool holding = false;
    {
        Guard lk(g_lock);
        holding = g_hold.holding;
    }
    const DWORD dt = g_sceneTickAt ? std::min<DWORD>(now - g_sceneTickAt, 2000) : 0;
    g_sceneTickAt = now;
    if (!s.inWorld)
    {
        // a save is being loaded, or a moment without a character: nothing is over because of that; after 2 s it is forgotten
        static DWORD outMs = 0;
        outMs = g_sceneWas.empty() && g_sceneOver.empty() ? 0 : outMs + dt;
        if (outMs >= 2000)
        {
            outMs = 0;
            g_sceneWas.clear();
            g_sceneFar.clear();
            g_sceneOver.clear();
        }
        return;
    }
    if (!s.hasScenes) return;
    std::vector<int> is;
    for (const SceneNow& x : s.scenes)
        if (x.now) is.push_back(x.scene);
    auto has = [](const std::vector<int>& v, int k) { return std::find(v.begin(), v.end(), k) != v.end(); };
    if (!holding)
        for (SceneOver& o : g_sceneOver) o.playMs += dt;
    for (int k : g_sceneWas)
        if (!has(is, k))
        {
            SceneOver o;
            o.scene = k;
            g_sceneOver.push_back(o);
            Log("scenes: '%s' (%s) is over", kScenes[k].name, kScenes[k].scene);
        }
    for (size_t i = 0; i < g_sceneOver.size();)
        if (g_sceneOver[i].playMs >= kSceneAfterMs || has(is, g_sceneOver[i].scene)) g_sceneOver.erase(g_sceneOver.begin() + i);
        else ++i;
    for (const SceneNow& x : s.scenes)
        if (x.now && !has(g_sceneWas, x.scene))
            Log("scenes: '%s' (%s) runs%s%s", kScenes[x.scene].name, kScenes[x.scene].scene, x.hasYou ? ", with you in it" : "",
                x.meters < 0 ? "" : (", " + std::to_string((int)x.meters) + " m from you").c_str());
    for (const SceneOver& o : g_sceneOver)
    {
        SceneNow x;
        x.scene = o.scene;
        x.overSec = (int)(o.playMs / 1000);
        bool listed = false;                                // still listed, but far away now
        for (SceneNow& y : s.scenes)
            if (y.scene == o.scene)
            {
                y.overSec = x.overSec;
                listed = true;
            }
        if (!listed) s.scenes.push_back(x);
    }
    {
        Guard lk(g_lock);
        for (SceneSeen& x : g_sceneSeen) x.running = has(is, x.scene);
        for (int k : is)
        {
            if (has(g_sceneWas, k)) continue;
            for (size_t i = 0; i < g_sceneSeen.size(); ++i)
                if (g_sceneSeen[i].scene == k)
                {
                    g_sceneSeen.erase(g_sceneSeen.begin() + i);
                    break;
                }
            SceneSeen x;
            x.scene = k;
            x.ms = NowMs();
            x.running = true;
            g_sceneSeen.insert(g_sceneSeen.begin(), x);
        }
        if (g_sceneSeen.size() > kSceneSeenMax) g_sceneSeen.resize(kSceneSeenMax);
    }
    g_sceneWas = is;
}

// ---- the cutscenes of a scene (0.5.0, CONTRACT.md 6u): "when a cutscene ends"
//
// The game's cutscene handle tells that one plays and of which scene, not which of the scene's cutscenes. Where a scene has
// several (kSceneCuts), the lines said in it tell (heard.inc); for a silent or skipped one the order does: the one after the
// last that ended, or, after a fight in the scene, the next one that follows a fight.

static const DWORD kCutGapMs = 500;              // without the handle for so long: over, not a change of shot
static const DWORD kCutForgetMs = 60000;         // the scene or the world gone for so long: forgotten

struct CutTrack
{
    bool on = false;
    int scene = -1;
    DWORD began = 0, gone = 0, outSince = 0;
    std::vector<int> votes;
    // (0.6.0) for lines said in it (6x): its number (g_cutLive), its beginning on the cutscene's clock (hold.inc CutClock), and what
    // was said in it so far (also right before its handle was seen: those do not tell which cutscene it is)
    LONG serial = 0;
    DWORD beganCut = 0;
    std::vector<HeardLine> said;
    size_t voted = 0;          // so many of them have been asked which cutscene they belong to
};
struct CutPast { int scene = -1; int last = 0; bool fight = false; DWORD seen = 0; };
struct CutSeen { std::string key; int64_t ms = 0; };
static CutTrack g_cutNow;                        // background thread
static std::vector<CutPast> g_cutPast;           // background thread: scenes with several cutscenes that run or ran a moment ago
static std::vector<CutSeen> g_cutSeen;           // guarded by g_lock; newest first, for the web tool's "just seen in your game"
static LONG g_cutSerial = 0;                     // background thread
static volatile LONG g_cutWanted = 0;            // (0.6.0) a dialogue has a moment in a cutscene: look often
static const DWORD kCutEarlyMs = 1000;           // heard so shortly before the handle was seen: one of its lines
static std::vector<HeardLine> g_cutEarly;        // background thread: heard within that time while no cutscene played
struct CutPeekAt { uint32_t handle = 0; DWORD at = 0; };
static CutPeekAt g_cutPeek;                      // background thread: the handle at the last look, and since when (CutClock)

static void CutReset()
{
    g_cutNow = CutTrack();
    g_cutPast.clear();
    g_cutEarly.clear();
    g_cutPeek = CutPeekAt();
    InterlockedExchange(&g_cutLive, 0);
    Guard lk(g_lock);
    g_cutSeen.clear();
}

// The first of the scene's rows in kSceneCuts, and how many it has (0: it has one cutscene or none).
static const SceneCut* CutsOf(int scene, int* count)
{
    const SceneCut* const end = kSceneCuts + _countof(kSceneCuts);
    const SceneCut* a = std::lower_bound(kSceneCuts, end, scene, [](const SceneCut& c, int s) { return c.scene < s; });
    const SceneCut* b = a;
    while (b < end && b->scene == scene) ++b;
    *count = (int)(b - a);
    return a;
}

static std::string CutKey(int scene, int which) { return which ? std::string(kScenes[scene].scene) + "#" + std::to_string(which) : std::string(kScenes[scene].scene); }

static std::string NthWords(int n)
{
    const char* const end = n % 100 / 10 == 1 ? "th" : n % 10 == 1 ? "st" : n % 10 == 2 ? "nd" : n % 10 == 3 ? "rd" : "th";
    return std::to_string(n) + end;
}

// "the 2nd cutscene of 'Discover Beatrice Azerian's Corpse'"; `key` as a rule names it.
static std::string CutShown(const std::string& key)
{
    const size_t at = key.find('#');
    const std::string name = SceneShown(key.substr(0, at));
    return at == std::string::npos ? "the cutscene of " + name : "the " + NthWords(atoi(key.c_str() + at + 1)) + " cutscene of " + name;
}

// Which of the scene's cutscenes says this recording's line (its name is "<voice>_<line id>"), 0 = none.
static int CutOfLine(const SceneCut* cuts, int count, const std::string& file)
{
    for (size_t from = 0; from < file.size();)
    {
        uint32_t h = 2166136261u;
        for (size_t i = from; i < file.size(); ++i) h = (h ^ (uint8_t)file[i]) * 16777619u;
        for (int c = 0; c < count; ++c)
            for (int i = 0; i < cuts[c].lines; ++i)
                if (kCutLines[cuts[c].first + i] == h) return cuts[c].which;
        const size_t next = file.find('_', from);
        if (next == std::string::npos) break;
        from = next + 1;
    }
    return 0;
}

static CutPast& CutPastOf(int scene)
{
    for (CutPast& p : g_cutPast)
        if (p.scene == scene) return p;
    CutPast p;
    p.scene = scene;
    g_cutPast.push_back(p);
    return g_cutPast.back();
}

// Which of a scene's cutscenes comes next: the one after the last that ended, or, after a fight, the next one that follows a fight.
static int CutExpected(const CutPast& p, const SceneCut* cuts, int count)
{
    const int next = std::min(p.last + 1, count);
    if (p.fight)
        for (int c = next - 1; c < count; ++c)
            if (cuts[c].afterFight) return cuts[c].which;
    return next;
}

// Which of its scene's cutscenes this is: *sure = told by what was said in it (or the scene has only one, which is 0), else by the order.
static int CutWhich(const CutTrack& t, bool* sure)
{
    int count = 0, which = 0, best = 0;
    const SceneCut* cuts = CutsOf(t.scene, &count);
    for (int c = 0; c < count; ++c)
        if (c < (int)t.votes.size() && t.votes[c] && t.votes[c] >= best) best = t.votes[c], which = cuts[c].which;
    *sure = which || !count;
    return *sure ? which : CutExpected(CutPastOf(t.scene), cuts, count);
}

// (0.6.0) One look at the handle, every 15 ms while a dialogue has a moment in a cutscene (ui.inc WorkerThread): true when one
// begins, so the moment it began is known to a few milliseconds.
static bool CutPeek()
{
    const uintptr_t me = CheckedActor(g_lastSteered);
    uint64_t playing = 0, exclusive = 0;
    if (!me || !StageHandles(me, &playing, &exclusive)) return false;
    const uint32_t handle = (uint32_t)(playing & 0x1FFFFFFF);
    if (handle == g_cutPeek.handle) return false;
    g_cutPeek.handle = handle;
    g_cutPeek.at = CutClock();
    return handle != 0;
}

static void CutOver(Situation& s, DWORD now)
{
    InterlockedExchange(&g_cutLive, 0);
    CutTrack t;
    std::swap(t, g_cutNow);
    if (t.scene < 0) return;                      // not one of the table: a Visione memory, a loading screen, a shop
    int count = 0;
    CutsOf(t.scene, &count);
    bool sure = false;
    const int which = CutWhich(t, &sure);
    const char* how = !count ? "" : sure ? " (told by what was said in it)" : " (told by the order)";
    if (count)
    {
        CutPast& p = CutPastOf(t.scene);
        p.last = which;
        p.fight = false;
        p.seen = now;
    }
    s.cutEnded = true;
    s.cutScene = t.scene;
    s.cutWhich = which;
    const std::string key = CutKey(t.scene, which);
    Log("scenes: %s (%s) is over after %.1f s%s", CutShown(key).c_str(), key.c_str(), (now - t.began) / 1000.0, how);
    Guard lk(g_lock);
    for (size_t i = 0; i < g_cutSeen.size(); ++i)
        if (g_cutSeen[i].key == key)
        {
            g_cutSeen.erase(g_cutSeen.begin() + i);
            break;
        }
    CutSeen x;
    x.key = key;
    x.ms = NowMs();
    g_cutSeen.insert(g_cutSeen.begin(), x);
    if (g_cutSeen.size() > kSceneSeenMax) g_cutSeen.resize(kSceneSeenMax);
}

// One reading, after SceneTick and with the lines heard since the last one (s.heard).
static void CutTick(Situation& s, DWORD now)
{
    CutTrack& t = g_cutNow;
    if (!s.inWorld || !s.hasCutscene)
    {
        // a loading screen in or right after a cutscene: it is over once you are back
        if (t.on && !t.outSince) t.outSince = now ? now : 1;
        if (t.on && now - t.outSince > kCutForgetMs)
        {
            t = CutTrack();
            InterlockedExchange(&g_cutLive, 0);
        }
        return;
    }
    t.outSince = 0;
    int scene = -1;
    for (const SceneNow& x : s.scenes)
    {
        if (x.cut && s.cutscene) scene = x.scene;
        int count = 0;
        CutsOf(x.scene, &count);
        if (!count || x.overSec >= 0) continue;
        CutPast& p = CutPastOf(x.scene);
        p.seen = now;
        if (x.hasYou && !s.cutscene && s.hasBattle && s.fightingRaw) p.fight = true;
    }
    for (size_t i = g_cutPast.size(); i > 0; --i)
        if (now - g_cutPast[i - 1].seen > kCutForgetMs) g_cutPast.erase(g_cutPast.begin() + i - 1);
    if (s.cutscene && t.on && scene >= 0 && t.scene >= 0 && scene != t.scene) CutOver(s, now);   // straight into another scene's
    if (s.cutscene && !t.on)
    {
        const DWORD clock = CutClock();
        t = CutTrack();
        t.on = true;
        t.began = now;
        t.beganCut = g_cutPeek.handle == s.cutscene && clock - g_cutPeek.at < 1000 ? g_cutPeek.at : clock;
        t.serial = ++g_cutSerial;
        for (const HeardLine& h : g_cutEarly)
            if (clock - h.cutAt <= kCutEarlyMs) t.said.push_back(h);
        t.voted = t.said.size();
        g_cutEarly.clear();
        InterlockedExchange(&g_cutLive, t.serial);
    }
    if (s.cutscene)
    {
        t.gone = 0;
        if (t.scene < 0) t.scene = scene;
    }
    std::vector<HeardLine>& to = t.on ? t.said : g_cutEarly;
    to.insert(to.end(), s.heard.begin(), s.heard.end());
    while (!g_cutEarly.empty() && CutClock() - g_cutEarly.front().cutAt > kCutEarlyMs) g_cutEarly.erase(g_cutEarly.begin());
    if (t.on && t.scene >= 0 && t.voted < t.said.size())
    {
        int count = 0;
        const SceneCut* cuts = CutsOf(t.scene, &count);
        t.votes.resize(count);
        for (; t.voted < t.said.size(); ++t.voted)
            if (const int w = count ? CutOfLine(cuts, count, t.said[t.voted].file) : 0) ++t.votes[w - 1];
    }
    if (t.on && !s.cutscene)
    {
        if (!t.gone) t.gone = now ? now : 1;
        else if (now - t.gone >= kCutGapMs) CutOver(s, now);
    }
    if (t.on && t.scene >= 0)
    {
        s.cut.scene = t.scene;
        s.cut.which = CutWhich(t, &s.cut.sure);
        s.cut.serial = t.serial;
        s.cut.began = t.beganCut;
        s.cut.seconds = (float)(LONG)(CutClock() - t.beganCut) / 1000.0f;
    }
}

// Does one of these scenes count now: it runs here, or was over less than 30 seconds of play ago.
static bool SceneCounts(const SceneNow& x) { return x.now || x.overSec >= 0; }
