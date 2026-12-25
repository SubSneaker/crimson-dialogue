// Visione memories (plugin 0.7.9): when the player watches one, which one, when it is over, and whether it was watched to
// the end. Included by ui.inc (after convo.inc, before auto.inc). Runs on the background thread, right after each reading of the situation
// (ui.inc AutoTick); what the menu and the web tool show is copied to g_visView (guarded by g_lock).
//
// Sources: re\inv\visione\FINDINGS.md. UNCONFIRMED: read in the program's code and the game's data, not yet seen on the
// running game (re\inv\visione\watch.py is the check for the first play session).
//   - A memory is a scene the game plays from a Visione chip (an item; or from a few story moments). Every memory scene first
//     switches the player into the Visione's reading mode (the special mode "ReadMemory" or "ReadMemory_NotMoveLimit"), plays,
//     and ends either by itself (its stage chart's "Terminate") or when the player presses the exit key ("ForceTerminate").
//     The mode is on exactly as long as the scene (the special-mode part drops a mode whose scene is gone, image+0x7089F0).
//     sense.inc reads the mode (ReadVisione); here a memory begins with the first reading that has it and is over after two
//     readings without it.
//   - Which memory: the scene that switched the mode on is in the special-mode part's slots; the stage manager's map gives the
//     scene's object; the scene's name ("cd_seq_memory_sinkhole_0001") is somewhere in its data. The plugin walks a bounded
//     number of objects reachable from it (and from the game's lines on screen, whose voice files are named after the scene:
//     "..._memory_sinkhole_0001_npc_00_00003") looking for a name in kVisioneMemories (visione_data.h, made from the game's
//     data by re\gen_visione.py). Only exact names of the table count. Once a second, for up to 30 s.
//   - Watched to the end: the game tells the two endings apart only in its stage chart, which CDBanter cannot read. It goes by
//     what it sees instead: the memory counts as skipped when one of its lines was taken off before its end as it ended (the
//     exit key stops the scene), when fewer than half of its spoken lines were said (the table knows how many it has), or when
//     it lasted under 3 seconds. From 0.9.0 (CONTRACT.md 6g, 6l): when every one of its spoken lines was said and only the last
//     of them was taken off as it ended, with at most 3 seconds left, it counts as watched to the end (the memory closes by
//     itself a little before its last line's sound runs out: seen 2026-11-30, 'Archive Entry #7', 2.1 s); and a memory that
//     could not be named is not known to have been watched to the end, so it does not count as such.

static const size_t kVisioneCount = sizeof(kVisioneMemories) / sizeof(kVisioneMemories[0]);

// A memory by its scene name (exact), -1 when the table does not have it. The table is sorted by byte order.
static int VisioneFind(const char* scene, size_t n)
{
    size_t lo = 0, hi = kVisioneCount;
    while (lo < hi)
    {
        const size_t mid = (lo + hi) / 2;
        const char* k = kVisioneMemories[mid].scene;
        int c = strncmp(k, scene, n);
        if (c == 0 && k[n] != 0) c = 1;          // the table's name goes on: it sorts after
        if (c == 0) return (int)mid;
        if (c < 0) lo = mid + 1;
        else hi = mid;
    }
    return -1;
}

static int VisioneFind(const std::string& scene) { return VisioneFind(scene.c_str(), scene.size()); }

static const char* VisioneName(int mem) { return mem >= 0 && (size_t)mem < kVisioneCount ? kVisioneMemories[mem].name : "a Visione memory"; }
static const char* VisioneScene(int mem) { return mem >= 0 && (size_t)mem < kVisioneCount ? kVisioneMemories[mem].scene : ""; }

static bool VisWordChar(char c) { return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_'; }

// A memory named in a stretch of text: a scene name ("cd_seq_memory_sinkhole_0001", also inside a path) or one of its line
// keys ("memory_sinkhole_0001_npc_00_00003", also inside a voice file name). -1 when none of the table's memories is named.
static int VisioneFromText(const char* p, size_t n)
{
    for (size_t i = 0; i + 7 <= n; ++i)
    {
        if (p[i] == 'c' && !memcmp(p + i, "cd_seq_", 7))
        {
            size_t e = i + 7;
            while (e < n && e - i < 80 && VisWordChar(p[e])) ++e;
            // the name itself, or with a part added after it ("..._0001_413708727", a stage file of the scene)
            for (size_t end = e; end > i + 7; --end)
                if (end == e || p[end] == '_')
                {
                    const int m = VisioneFind(p + i, end - i);
                    if (m >= 0) return m;
                }
        }
        // a line key: <scene without "cd_seq_">_npc_NN_NNNNN or _player_NN_NNNNN
        const size_t tag = p[i] == '_' && i + 5 <= n && !memcmp(p + i, "_npc_", 5) ? 5 : p[i] == '_' && i + 8 <= n && !memcmp(p + i, "_player_", 8) ? 8 : 0;
        if (tag && i + tag + 8 <= n && p[i + tag] >= '0' && p[i + tag] <= '9' && p[i + tag + 1] >= '0' && p[i + tag + 1] <= '9' && p[i + tag + 2] == '_')
        {
            size_t b = i;
            while (b > 0 && i - b < 72 && VisWordChar(p[b - 1])) --b;
            // a voice file starts with the speaker's voice ("unique_damian_memory_..."): the key may start at any '_' after it
            for (size_t from = b; from + 4 <= i; ++from)
            {
                if (from != b && p[from - 1] != '_') continue;
                char name[96] = "cd_seq_";
                memcpy(name + 7, p + from, i - from);
                name[7 + i - from] = 0;
                const int m = VisioneFind(name, 7 + i - from);
                if (m >= 0) return m;
            }
        }
    }
    return -1;
}

// The text at a pointer, if it looks like one (printable from the start): what is readable of up to 120 bytes.
static int VisioneTextAt(uintptr_t p)
{
    char buf[124];
    const size_t room = 0x1000 - (size_t)(p & 0xFFF);
    const size_t n = std::min<size_t>(120, room);
    if (!FReadMem(p, buf, n)) return -1;
    size_t len = 0;
    while (len < n && buf[len] >= 0x20 && buf[len] < 0x7F) ++len;
    if (len < 12) return -1;
    return VisioneFromText(buf, len);
}

// A bounded walk through the objects reachable from the roots (three steps, a few thousand reads), looking for a memory's
// name in their own bytes and in the texts they point at. -1 when none. `reads` counts the objects looked at.
static int VisioneSearch(const uintptr_t* roots, int nRoots, int* reads)
{
    static const size_t kWidth[3] = {0x400, 0x100, 0x80};
    std::unordered_set<uintptr_t> seen;
    std::vector<uintptr_t> level(roots, roots + nRoots), next;
    *reads = 0;
    for (int depth = 0; depth < 3 && !level.empty(); ++depth)
    {
        next.clear();
        for (uintptr_t obj : level)
        {
            if (!IsPtr(obj) || *reads > 12000) continue;
            uint8_t buf[0x400];
            const size_t want = kWidth[depth];
            size_t got = want;
            if (!FReadMem(obj, buf, got))
            {
                got = std::min<size_t>(want, 0x1000 - (size_t)(obj & 0xFFF));
                if (got < 0x40 || !FReadMem(obj, buf, got)) continue;
            }
            ++*reads;
            const int inline_ = VisioneFromText((const char*)buf, got);
            if (inline_ >= 0) return inline_;
            for (size_t off = 0; off + 8 <= got; off += 8)
            {
                uintptr_t p = 0;
                memcpy(&p, buf + off, 8);
                if (!IsPtr(p) || !seen.insert(p).second || seen.size() > 20000) continue;
                ++*reads;
                const int m = VisioneTextAt(p);
                if (m >= 0) return m;
                if (depth < 2) next.push_back(p);
            }
        }
        level.swap(next);
    }
    return -1;
}

// The scene object for a handle in the stage manager's map, or 0.
static uintptr_t VisioneStageObject(uintptr_t mgr, uint64_t handle)
{
    const SenseApi& a = g_sense;
    if (!a.stageMap || !mgr || !(handle & 0x1FFFFFFF)) return 0;
    const uint32_t n = FRd32(mgr + a.stageMapCount);
    const uintptr_t recs = FRdPtr(mgr + a.stageMapRecs);
    if (!n || n > 4096 || !IsPtr(recs)) return 0;
    std::vector<uintptr_t> ptrs(n);
    if (!FReadMem(recs, ptrs.data(), (size_t)n * 8)) return 0;
    for (uintptr_t rec : ptrs)
    {
        uint64_t h = 0;
        if (!IsPtr(rec) || !FRd(rec + a.stageMapHandle, h) || h != handle) continue;
        const uintptr_t obj = FRdPtr(rec + a.stageMapObj);
        return IsPtr(obj) ? obj : 0;
    }
    return 0;
}

// ---- the state --------------------------------------------------------------------------------------------------

// What the menu and the web tool show (guarded by g_lock).
struct VisioneView
{
    bool watching = false;
    int mem = -1;                  // index into kVisioneMemories, -1 = not known (yet)
    DWORD since = 0;               // ConvNow() when it began
    int seconds = 0, linesSeen = 0;
    bool hasLast = false;          // the last one watched since the game was started or a save was loaded (0.7.10: forgotten on loading)
    int lastMem = -1, lastSec = 0, lastLines = 0, lastTotal = 0;
    bool lastToEnd = false;
    std::string lastWhy;           // why it counts as skipped ("" = watched to the end); kVisNotKnownWhy when it could not be named
    float lastLineLeft = 0;        // (0.9.0) watched to the end although its last line still had this long left as it closed
    DWORD lastEndedAt = 0;         // ConvNow()
};
static VisioneView g_visView;

struct VisioneLine { float count = 0, length = 0; DWORD at = 0; };

// What the tracker keeps between readings (background thread only).
struct VisioneTrack
{
    bool watching = false;
    int offReadings = 0;
    DWORD since = 0, lastTick = 0, playMs = 0;
    int mem = -1, tries = 0, reads = 0;
    DWORD nextTry = 0;
    uint64_t stage = 0;
    std::unordered_map<uint32_t, VisioneLine> lines;   // the game's lines listed now, by their number
    std::unordered_set<uint32_t> said, before;         // lines of the memory said; lines listed when it began (not its own)
    DWORD lastCutAt = 0;                               // a line taken off before its end
    float lastCutLeft = 0;
    bool mgrFound = false;                             // (0.9.0) the game's scene manager was reached at the last try to name it
    // (0.9.0) every line of the memory taken off before its end, and the line of the memory that came last (the game's numbers)
    std::unordered_set<uint32_t> cut;
    uint32_t newest = 0;
    bool hasNewest = false;
};

// (0.9.0, CONTRACT.md 6l) What a memory that could not be named counts as.
static const char* const kVisNotKnownWhy = "which memory it was is not known, so not counted as watched to the end";
static const float kVisLastLineLeftMax = 3.0f;   // (0.9.0) the last line cut off with at most this long left: still to the end

static std::string VisLastLineWords(float left)   // "its last line still had 2.1 s left as it closed"
{
    char b[80];
    sprintf_s(b, "its last line still had %.1f s left as it closed", left);
    return b;
}
static VisioneTrack g_visTrack;

// The game's lines listed now (its dialogue manager's own list, hold.inc): number -> count and length; background chatter
// (style 4) is left out. False when the list cannot be read now.
static bool VisioneLinesNow(std::unordered_map<uint32_t, VisioneLine>& out, std::vector<uintptr_t>* records = nullptr)
{
    out.clear();
    const HoldApi& a = g_holdApi;
    if (!a.lines) return false;
    const uintptr_t m = DialogManager();
    if (!m) return false;
    uint32_t n = 0;
    uintptr_t list = 0;
    if (!FRd(m + a.mgrCount, n) || !FRd(m + a.mgrList, list) || n > 64 || (n && !IsPtr(list))) return false;
    uintptr_t recs[64];
    if (n && !FReadMem(list, recs, (size_t)n * 8)) return false;
    for (uint32_t i = 0; i < n; ++i)
    {
        uint32_t num = 0;
        uint8_t style = 0;
        float len = 0, extra = 0, count = 0;
        if (!IsPtr(recs[i]) || !FRd(recs[i] + a.recNumber, num) || !FRd(recs[i] + layout::kRecStyle, style) || !FRd(recs[i] + a.recLength, len) ||
            !FRd(recs[i] + a.recExtra, extra) || !FRd(recs[i] + a.recCount, count))
            return false;
        if (records) records->push_back(recs[i]);
        if (style == layout::kStyleAmbient || !(len == len) || !(count == count)) continue;
        VisioneLine l;
        l.count = count;
        l.length = len + extra;
        out[num] = l;
    }
    return true;
}

// Tries to tell which memory plays: the scene that switched the reading mode on, else the stage manager's own scene, else
// the game's lines on screen (their voice files are named after the scene). (0.9.0) `mgrFound`: the game's scene manager was
// reached; `from`: what named it - 1 the scene's data, 2 a line on screen, 0 nothing.
// StageManager uses the field's scene-owner table when verified. If unavailable, the
// voice files on screen can still identify a spoken memory.
static int VisioneIdentify(const Situation& s, uint64_t stage, int* reads, bool* mgrFound, int* from)
{
    std::vector<uintptr_t> scene;
    const uintptr_t mgr = StageManager(s.steered);
    *mgrFound = mgr != 0;
    if (const uintptr_t obj = VisioneStageObject(mgr, stage)) scene.push_back(obj);
    uint64_t current = 0;
    if (mgr && g_sense.stageCurrent && FRd(mgr + g_sense.stageCurrent, current) && current != stage)
        if (const uintptr_t obj = VisioneStageObject(mgr, current)) scene.push_back(obj);
    std::unordered_map<uint32_t, VisioneLine> lines;
    std::vector<uintptr_t> recs;
    VisioneLinesNow(lines, &recs);
    *reads = 0;
    *from = 0;
    int r1 = 0, r2 = 0;
    int m = scene.empty() ? -1 : VisioneSearch(scene.data(), (int)scene.size(), &r1);
    if (m >= 0) *from = 1;
    else if (!recs.empty() && (m = VisioneSearch(recs.data(), (int)recs.size(), &r2)) >= 0) *from = 2;
    *reads = r1 + r2;
    return m;
}

// One reading of the tracker (VisioneTick below).
static void VisioneTrackTick(Situation& s, DWORD now)
{
    VisioneTrack& t = g_visTrack;
    const bool on = s.inWorld && s.hasVisione && s.visioneOn;
    bool stands = false;
    {
        Guard lk(g_lock);
        stands = g_hold.stands;
    }
    const DWORD dt = t.lastTick ? std::min<DWORD>(now - t.lastTick, 2000) : 0;
    t.lastTick = now;
    if (on && !t.watching)
    {
        t = VisioneTrack();
        t.watching = true;
        t.since = t.lastTick = now;
        t.stage = s.visioneStage;
        t.nextTry = now;
        std::unordered_map<uint32_t, VisioneLine> listed;
        VisioneLinesNow(listed);
        for (const auto& kv : listed) t.before.insert(kv.first);
        Log("visione: a Visione memory begins (the game's reading mode is on%s) - Crimson Dialogue holds as for a cutscene: its timers stand "
            "still, nothing new starts, a dialogue in progress is cut off", s.visioneStage ? "" : "; the scene that switched it on is not known");
    }
    if (!t.watching)
    {
        s.visioneWatching = false;
        return;
    }
    if (!s.inWorld)
    {
        Log("visione: left the world while a Visione memory played (%s) - nothing starts for it", VisioneName(t.mem));
        t = VisioneTrack();
        Guard lk(g_lock);
        g_visView.watching = false;
        s.visioneWatching = false;
        return;
    }
    if (!stands) t.playMs += dt;
    if (on && s.visioneStage && !t.stage) t.stage = s.visioneStage;

    // ---- the game's lines while it plays: which were said, which were taken off before their end
    std::unordered_map<uint32_t, VisioneLine> now_;
    bool anyFresh = false;                            // (0.9.0) a line of the memory came on screen in this reading
    if (VisioneLinesNow(now_))
    {
        for (auto& kv : t.lines)
            if (!now_.count(kv.first) && kv.second.length - kv.second.count > 0.7f && !t.before.count(kv.first))
            {
                t.lastCutAt = now;
                t.lastCutLeft = kv.second.length - kv.second.count;
                t.cut.insert(kv.first);
            }
        uint32_t fresh = 0;
        for (auto& kv : now_)
            if (!t.before.count(kv.first) && t.said.insert(kv.first).second && (!anyFresh || kv.first > fresh))
            {
                fresh = kv.first;                     // a line of the memory seen for the first time (the latest, if several)
                anyFresh = true;
            }
        if (anyFresh)
        {
            t.newest = fresh;
            t.hasNewest = true;
        }
        t.lines = now_;
    }

    // ---- which memory (once a second, for up to 30 s; from 0.9.0 also at once when a new line of it comes on screen, whose
    // voice file names it - on 2.06 the only way that works, see VisioneIdentify)
    const bool due = t.tries < 30 && (LONG)(now - t.nextTry) >= 0;
    if (t.mem < 0 && on && (due || anyFresh))
    {
        if (due)
        {
            ++t.tries;
            t.nextTry = now + 1000;
        }
        int reads = 0, from = 0;
        t.mem = VisioneIdentify(s, t.stage, &reads, &t.mgrFound, &from);
        t.reads += reads;
        static bool noMgrSaid = false;
        if (!t.mgrFound && !noMgrSaid && g_sense.stageMap)
        {
            noMgrSaid = true;
            Log("visione: the game's scene manager cannot be reached in this game version - a memory is named only once one of its spoken lines "
                "is on screen (one without spoken lines is not named)");
        }
        if (t.mem >= 0)
            Log("visione: the memory is '%s' (scene %s; %d spoken line%s in the game's data; found after %d look%s at its data, from %s, %s after it began)",
                VisioneName(t.mem), VisioneScene(t.mem), kVisioneMemories[t.mem].lines, kVisioneMemories[t.mem].lines == 1 ? "" : "s", t.reads,
                t.reads == 1 ? "" : "s", from == 1 ? "the scene's data" : "a line of it on screen", LastedWords(t.playMs).c_str());
        else if (due && t.tries == 30)
            Log("visione: which memory plays could not be read (%d looks at the scene's data%s) - starts for any memory still come, starts for "
                "particular memories do not", t.reads, !g_sense.stageMap ? "; its scene cannot be looked up in this game version"
                                                     : !t.mgrFound ? "; the game's scene manager could not be reached, and none of its lines came on screen" : "");
    }

    // ---- over: two readings in a row without the reading mode
    t.offReadings = on ? 0 : t.offReadings + 1;
    s.visioneWatching = true;
    if (t.offReadings >= 2)
    {
        const int sec = (int)(t.playMs / 1000);
        const int total = t.mem >= 0 ? kVisioneMemories[t.mem].lines : 0;
        const int said = (int)t.said.size();
        std::string why;
        float stillLeft = 0;
        std::unordered_set<uint32_t> cutLines = t.cut;   // the memory's lines taken off before their end, and those still on with time left
        for (const auto& kv : t.lines)
            if (!t.before.count(kv.first))
            {
                const float left = kv.second.length - kv.second.count;
                stillLeft = std::max(stillLeft, left);
                if (left > 0.7f) cutLines.insert(kv.first);
            }
        const bool cutAtEnd = (t.lastCutAt && now - t.lastCutAt <= 2500) || stillLeft > 0.7f;
        const float cutLeft = t.lastCutAt && now - t.lastCutAt <= 2500 ? t.lastCutLeft : stillLeft;
        // (0.9.0) every spoken line said, and only the last one cut off as it closed, with at most 3 s left: watched to the end
        const bool lastOnly = cutAtEnd && total > 0 && said >= total && cutLines.size() == 1 && t.hasNewest && *cutLines.begin() == t.newest &&
                              cutLeft <= kVisLastLineLeftMax;
        if (cutAtEnd && !lastOnly)
        {
            char b[120];
            sprintf_s(b, "one of its lines was cut off with %.1f s left as it ended", cutLeft);
            why = b;
        }
        else if (total > 0 && said * 2 < total) why = "only " + std::to_string(said) + " of its " + std::to_string(total) + " lines were said";
        else if (t.playMs < 3000) why = "it ended after less than 3 seconds";
        else if (t.mem < 0) why = kVisNotKnownWhy;   // (0.9.0) not known to have been watched to the end
        const bool toEnd = why.empty();
        const float lastLeft = toEnd && lastOnly ? cutLeft : 0.0f;
        std::string verdict;
        if (toEnd && lastLeft > 0) verdict = "watched to the end (" + VisLastLineWords(lastLeft) + ")";
        else if (toEnd) verdict = "watched to the end";
        else if (why == kVisNotKnownWhy) verdict = why;
        else verdict = "skipped: " + why;
        Log("visione: the memory '%s' is over after %s - %s (%d of its %d spoken line%s said%s)", VisioneName(t.mem), LastedWords(t.playMs).c_str(),
            verdict.c_str(), said, total, total == 1 ? "" : "s", t.mem < 0 && why != kVisNotKnownWhy ? "; which memory it was is not known" : "");
        s.visioneWatching = false;
        s.visioneEnded = true;
        s.visioneMem = t.mem;
        s.visioneToEnd = toEnd;
        s.visioneSec = sec;
        {
            Guard lk(g_lock);
            VisioneView& v = g_visView;
            v.watching = false;
            v.hasLast = true;
            v.lastMem = t.mem;
            v.lastSec = sec;
            v.lastLines = said;
            v.lastTotal = total;
            v.lastToEnd = toEnd;
            v.lastWhy = why;
            v.lastLineLeft = lastLeft;
            v.lastEndedAt = ConvNow();
        }
        t = VisioneTrack();
        return;
    }
    s.visioneMem = t.mem;
    Guard lk(g_lock);
    VisioneView& v = g_visView;
    v.watching = true;
    v.mem = t.mem;
    v.since = t.since;
    v.seconds = (int)(t.playMs / 1000);
    v.linesSeen = (int)t.said.size();
}

// The last memory watched (0.7.10, the condition lastVisioneIs) is forgotten when a save is loaded: the player is out of the
// world (no character steered: the title screen, a save being loaded) for this long. A shorter gap (a moment without a
// character while switching to another) keeps it; the game's own loading steps inside the world keep it too.
static const DWORD kVisForgetOutMs = 2000;
static DWORD g_visOutSince = 0;                   // background thread: since when the player is out of the world, 0 = in it

static void VisioneForgetLast()                   // expects g_lock
{
    VisioneView& v = g_visView;
    v.hasLast = false;
    v.lastMem = -1;
    v.lastSec = v.lastLines = v.lastTotal = 0;
    v.lastToEnd = false;
    v.lastWhy.clear();
    v.lastLineLeft = 0;
    v.lastEndedAt = 0;
}

// One reading (background thread, after SenseRead): keeps track, and fills the reading's visione fields for the game's talk
// (hold.inc GameTalkKind) and the automatic player (auto.inc): what plays now, what just ended, and the last one watched
// since the game was started or a save was loaded (the condition lastVisioneIs; it already counts a memory that ended with
// this reading, so a start right after it sees it).
static void VisioneTick(Situation& s, DWORD now)
{
    if (s.inWorld) g_visOutSince = 0;
    else if (!g_visOutSince) g_visOutSince = now ? now : 1;
    else if (now - g_visOutSince >= kVisForgetOutMs)
    {
        std::string forgot;
        {
            Guard lk(g_lock);
            if (g_visView.hasLast)
            {
                forgot = VisioneName(g_visView.lastMem);
                VisioneForgetLast();
            }
        }
        if (!forgot.empty())
            Log("visione: out of the world (a save is being loaded, or the title screen) - the last memory watched ('%s') is forgotten: 'the last Visione "
                "memory watched' conditions do not hold until the next one", forgot.c_str());
    }
    VisioneTrackTick(s, now);
    Guard lk(g_lock);
    s.hasLastVisione = g_visView.hasLast;
    s.lastVisioneMem = g_visView.hasLast ? g_visView.lastMem : -1;
    s.lastVisioneToEnd = g_visView.hasLast && g_visView.lastToEnd;
}

// Offline checks: forget what was tracked (a new session).
static void VisioneReset()
{
    g_visTrack = VisioneTrack();
    g_visOutSince = 0;
    Guard lk(g_lock);
    g_visView = VisioneView();
}
