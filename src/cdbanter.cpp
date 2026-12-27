// Crimson Dialogue 0.5.0 - the plugin (CrimsonDialogue.asi)
//
// Version numbers: 0.4.0 is the first public alpha, released on Nexus as "Crimson Dialogue" (CONTRACT.md 6o). Before it the
// mod was called CDBanter and had internal test numbers 0.1 to 0.9.2; the "What changed in 0.x" notes below and the "(0.7.12)"
// style notes through the source use those internal numbers (history only - no text a player reads names them).
//
// What changed last (public version 0.5.0; "0.6.0" in the notes and comments, CONTRACT.md 6x): lines during a cutscene. The start "in_cutscene": so many seconds after a line of the
// cutscene (or its beginning) a dialogue is said while it plays, sent as part of it, at that moment or not at all; the rest is left
// out when the cutscene ends. "thought" on a line: no mouth movement, in a cutscene the game's narration style. now.cutscene in state.json.
// Not yet seen in the game (scene.inc, auto.inc CutMoments, convo.inc CutMoment, line.inc LineHow, cutlinetest.inc).
// CONTRACT.md 6za: a cutscene started for a test ("play_cutscene", play.inc, playtest.inc). The game itself starts it, as if an item had
// been used; for that, and only while a test runs, a few records in the game's memory are lent. The game does not save meanwhile, and
// loading a save ends it. Not yet seen in the game.
// What changed in 0.5.1 (CONTRACT.md 6s): "when someone says something" can wait for story lines, also only those said during a fight.
// What changed in 0.5.0 (CONTRACT.md 6s, 6t): dialogues that answer what people in the game say, and lines for the one they answer; "only during these scenes of the game".
//
// What changed in 0.4.0 (CONTRACT.md 6o): the public name. The file is CrimsonDialogue.asi, its log bin64\CrimsonDialogue.log,
// the folder shared with the web tool bin64\CrimsonDialogue\ (an existing bin64\CDBanter\ is copied over once, file by file:
// MoveOldExchangeFolder in bridge.inc), the menu's title "Crimson Dialogue". Only one copy runs in the game: a second copy of
// this build, or an older CDBanter.asi loaded beside it, is found and one of them stays off (ClaimOnlyCopy, OtherCopies in
// ui.inc). Kept as they were (internal): JSON field names, ids, "contract": 2, supports words, the cdb_ voice prefix, the
// source file names, the test entry points CDBanter_... that re\selftest.py calls and the variables CDBANTER_SELFTEST(_NOLIVE).
//
// What changed in 0.9.2 (CONTRACT.md 6n): a dialogue can have more than one start ("extraTriggers", up to 8 starts total;
// rotations stay single-start). Any start can trigger the dialogue (inclusive OR): once queued, playing or cut off, another
// start does not start it a second time (an event/reaction start promotes a waiting ordinary one); if one start misses its
// chance roll, another rolls fresh. Inside a rotation, each start gets its own 6l role ("extraOwnStarts" + "alsoBackup").
// Trigger-local prerequisites ("requireMissionsDone", "requireQuestsDone") keep boss_defeated steps scoped to their own start.
//
// What changed in 0.9.1 (CONTRACT.md 6m): a rotation can say what it does when the dialogue it lands on cannot play
// ("ifPickCannotPlay"). "another" (the default, as before): only dialogues that can play right now take part in the pick. "wait":
// it lands by the usual rules (rounds, priority, order) on any of its dialogues that could still play some day; if that one
// cannot play now (its wait, conditions, someone missing, its own chance), nothing plays this time - its turn is used, it is not
// counted as played, and the rotation waits for its next moment. The log, the history and the menu say so (auto.inc, convo.inc,
// list.inc, roletest.inc).
//
// What changed in 0.9.0 (CONTRACT.md 6l): a dialogue in a rotation keeps its own start, chance and how often. A member the web
// tool marks "particular" (the rotation's kind of start, narrower: e.g. one Visione memory in an "any memory" rotation) plays
// at its own start ahead of the rotation, which then picks no backup for that moment; one marked "own" (another kind of start)
// plays at its own moment; neither takes turns. A backup's own chance now counts. Visione: a memory that could not be named
// no longer counts as watched to the end; one whose every spoken line was said and whose last line alone was cut off with at
// most 3 s left as it closed counts as watched to the end (auto.inc, convo.inc, list.inc, visione.inc).
//
// A runtime plugin (.asi) for Crimson Desert. It changes no game files and never touches saves.
// Press END in game to open a small menu (mouse or keyboard; while it is open the game does not
// see the keyboard and the mouse buttons, see input.inc for what it can and cannot keep from the
// game). The menu can be moved and resized, its lists filtered, and every conversation opened to
// show why it would or would not play right now and how its latest plays went. What it does:
//   - plays conversations made in the companion web tool, line after line. Each line is one exact
//     recording with its subtitle, shown through the game's own subtitle routine, which also
//     decides whether the line may be shown now (line.inc, convo.inc);
//   - starts those conversations by itself when their moment comes: entering a place, a fight
//     starting or ending, something learned, a quest advancing, a companion joining, a quiet
//     while, the weather changing, a part of the day beginning, the body temperature changing...
//     under conditions (who is there, story progress, flags, time of day, weather, body
//     temperature), with a chance, as often as
//     the rule allows per playthrough (sense.inc reads the situation, auto.inc decides and
//     remembers, CONTRACT.md is the agreement with the web tool);
//   - "line kinds": a character says a random line of a kind through the game's own routine.
//
// Everything that depends on the game build is found at run time from class names and short
// byte patterns, and checked before use. If a check fails that feature stays off and the reason
// is written to CrimsonDialogue.log (next to the game program). The log also records every change of
// the situation the plugin sees ("situation: ..." lines).
//
// Verified by reading the program file for build 2.05.00 (Steam build 26636972, PE timestamp
// 0x6AF5D198), from 0.7.14 for Steam build 26776744 (PE timestamp 0x6AFDC0CF; what changed:
// re\inv\port\FINDINGS.md), and from 0.8.1 for 2.06, Steam build 26949954 (PE timestamp 0x6B07E5E9;
// re\inv\port\FINDINGS-2.06.md). Confirmed in game: line kinds (build 0.3). Not yet tried in game: exact lines
// (0.4) and everything automatic (0.5).
//
// Steam build 27311695 (PE timestamp 0x6B1B65C1, 2026-12-11) was built without the names of the game's own classes. On a build
// whose program file lacks a class name, that class is found through the game's own code instead (noname.inc; the routes of
// re\inv\port\FINDINGS-27311695.md): only then - a build that still has the name takes exactly the path it took before.

#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <psapi.h>
#include <share.h>

#include <algorithm>
#include <cmath>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#include "bark_data.h"
#include "place_data.h"
#include "story_data.h"
#include "weather_data.h"
#include "temperature_data.h"
#include "visione_data.h"
#include "scene_data.h"

// ---------------------------------------------------------------------------
// The name and version players see (CONTRACT.md 6o), and the files named after it.
// ---------------------------------------------------------------------------
#define CD_NAME "Crimson Dialogue"
#define CD_VERSION "0.5.0"
static const char kModName[] = CD_NAME;                          // the menu's title, log lines
static const char kModVersion[] = CD_VERSION;                    // the log's first line, state.json "plugin"
static const wchar_t kMenuWindowTitle[] = L"Crimson Dialogue";   // the menu window's own title (no bar shows it; tools list it)
static const wchar_t kMenuClass[] = L"CrimsonDialogueMenu";      // the menu window's class
static const wchar_t kRunMessage[] = L"CrimsonDialogueRunOnGameThread";   // the window message that runs our code on the game's thread
static const wchar_t kLogFile[] = L"CrimsonDialogue.log";        // next to the game program (bin64)
static const wchar_t kExchangeFolder[] = L"CrimsonDialogue";     // bin64\CrimsonDialogue: the files shared with the web tool
static const wchar_t kOldExchangeFolder[] = L"CDBanter";         // its name before 0.4.0: copied over once (MoveOldExchangeFolder)
// Every build from 0.4.0 on exports this (below): another copy of the plugin found in the game tells by it that it keeps to the
// one-copy rule. Builds before 0.4.0 (CDBanter.asi) do not have it; all of them export kAnyBuildExport.
static const char kOneCopyExport[] = "CrimsonDialogue_Build";
static const char kAnyBuildExport[] = "CDBanter_SelfTest";
extern "C" __declspec(dllexport) const char* CrimsonDialogue_Build() { return CD_VERSION; }

// ---------------------------------------------------------------------------
// Things that belong to one game build. Each value is checked at run time.
// ---------------------------------------------------------------------------
namespace layout
{
    // The game builds whose program files this version was checked against (PE timestamps). Every lookup is still made and
    // checked at run time on any build; the name is for the log and the web tool, the self-test compares what it finds with
    // the values read by hand for that build (re\inv\port\FINDINGS.md, re\inv\port\handread.py for the later ones: its output
    // handread.txt for Steam build 26776744, handread-26949954.txt for 2.06).
    const uint32_t kBuild20500    = 0x6AF5D198;   // CrimsonDesert.exe 2.05.00 (Steam build 26636972)
    const uint32_t kBuild26776744 = 0x6AFDC0CF;   // CrimsonDesert.exe of Steam build 26776744 (the update after 2.05.00)
    const uint32_t kBuild26949954 = 0x6B07E5E9;   // CrimsonDesert.exe 2.06 (Steam build 26949954; re\inv\port\FINDINGS-2.06.md)
    const uint32_t kBuild27031466 = 0x6B0D18E9;   // CrimsonDesert.exe 2.0.6.01 (Steam build 27031466; re\inv\port\handread-27031466.txt)
    // CrimsonDesert.exe of Steam build 27311695 (2026-12-11): no class names of the game's own classes (noname.inc;
    // re\inv\port\FINDINGS-27311695.md, handread-27311695.txt, classfind-27311695.txt). The program carries no version text of
    // the game's own (its file version reads 1.0.0.4014), so it is named by its Steam build.
    const uint32_t kBuild27311695 = 0x6B1B65C1;
    const uint32_t kBuild27464221 = 0x6B22B315;   // 2.07.02, file version 1.0.0.4084
    const uint32_t kBuild27471360 = 0x6B2386B5;   // 2.07.03, file version 1.0.0.4090

    // Client actor map (learned from the game's own "find actor by key" routine).
    const uint32_t kMgrInner    = 0x08;   // manager wrapper -> actor map
    const uint32_t kBucketCount = 0x88;   // u32
    const uint32_t kCount       = 0x8C;   // u32
    const uint32_t kBuckets     = 0x98;   // pointer, 0x100 bytes per bucket
    const uint32_t kRecords     = 0xA0;   // pointer to record pointers
    const uint32_t kBucketSize  = 0x100;  // u32 n, then n x (u32 key, u32 record index) from +8
    const uint32_t kRecKey      = 0x04;
    const uint32_t kRecActor    = 0x08;

    const uint32_t kActorTypeDesc = 0x88; // actor -> descriptor, kind byte at +1
    const uint32_t kAiOwner       = 0x08; // AI component -> owner (must not be null)
    const uint32_t kAiQueueCount  = 0x868;// u32, number of queued dialog requests

    // Class names (these survive game updates far better than addresses).
    const char* const kClsShowAck   = ".?AVTrocTrShowAIDialogAck@pa@@";
    const char* const kClsAiComp    = ".?AVClientAiActorComponent@pa@@";
    const char* const kClsUserActor = ".?AVClientUserActor@pa@@";

    // Patterns inside the game's handler for "show AI dialog" messages.
    const char* const kPatWorld = "48 8B 05 ?? ?? ?? ?? 48 8B 70 ??";                 // world global, manager offset
    const char* const kPatFind  = "44 8B 45 ?? 48 8D 55 ?? 48 8B CE E8 ?? ?? ?? ??";  // find actor by key
    const char* const kPatComps = "48 8B 40 ?? 48 8B 48 ?? 48 85 C9";                 // actor -> components -> AI component
    const char* const kPatShow  = "4C 8D 4D ?? 44 8B 45 ?? 8B 55 ?? E8 ?? ?? ?? ??";  // show dialog (component, type, tag, delay*)
}

// ---------------------------------------------------------------------------
// Log
// ---------------------------------------------------------------------------
static CRITICAL_SECTION g_logLock;
static FILE* g_log = nullptr;
static DWORD g_startTick = 0;

// The game's own threads never write the file: while our code runs on one of them (t_gameThread),
// a log line goes into this ring, without a lock, and a thread of ours writes it out (LogFlushRing).
static thread_local bool t_gameThread = false;
namespace logring
{
    const int kSlots = 128;
    struct Slot { volatile LONG full; DWORD tick; char text[480]; };
    static Slot slots[kSlots];
    static volatile LONG head = 0;     // next slot to fill (claimed with a compare-exchange, so two game threads cannot collide)
    static LONG tail = 0;              // next slot to write out (our own threads, under g_logLock)
    static volatile LONG dropped = 0;
}

static void LogLine(DWORD tick, const char* text)
{
    DWORD t = tick - g_startTick;
    fprintf(g_log, "[%4u.%03u] %s\n", t / 1000, t % 1000, text);
}

static void Log(const char* fmt, ...)
{
    if (!g_log) return;
    va_list ap;
    va_start(ap, fmt);
    if (t_gameThread)
    {
        for (;;)
        {
            const LONG i = logring::head;
            logring::Slot& s = logring::slots[i % logring::kSlots];
            if (s.full)
            {
                InterlockedIncrement(&logring::dropped);
                break;
            }
            if (InterlockedCompareExchange(&logring::head, i + 1, i) != i) continue;
            s.tick = GetTickCount();
            vsnprintf_s(s.text, sizeof(s.text), _TRUNCATE, fmt, ap);
            InterlockedExchange(&s.full, 1);
            break;
        }
        va_end(ap);
        return;
    }
    char text[1600];
    vsnprintf_s(text, sizeof(text), _TRUNCATE, fmt, ap);
    va_end(ap);
    EnterCriticalSection(&g_logLock);
    LogLine(GetTickCount(), text);
    fflush(g_log);
    LeaveCriticalSection(&g_logLock);
}

// Writes out what the game's thread noted. Our own threads only.
static void LogFlushRing()
{
    if (!g_log || t_gameThread) return;
    EnterCriticalSection(&g_logLock);
    bool any = false;
    for (;;)
    {
        logring::Slot& s = logring::slots[logring::tail % logring::kSlots];
        if (!s.full) break;
        LogLine(s.tick, s.text);
        InterlockedExchange(&s.full, 0);
        ++logring::tail;
        any = true;
    }
    if (const LONG lost = InterlockedExchange(&logring::dropped, 0))
    {
        char note[80];
        sprintf_s(note, "(%ld log line(s) from the game's thread were dropped: too many at once)", lost);
        LogLine(GetTickCount(), note);
        any = true;
    }
    if (any) fflush(g_log);
    LeaveCriticalSection(&g_logLock);
}

static void OpenLog(const wchar_t* fixedPath = nullptr)
{
    InitializeCriticalSection(&g_logLock);
    g_startTick = GetTickCount();
    if (fixedPath)
    {
        g_log = _wfsopen(fixedPath, L"w", _SH_DENYNO);
        return;
    }
    wchar_t path[MAX_PATH];
    DWORD n = GetModuleFileNameW(nullptr, path, MAX_PATH);
    while (n > 0 && path[n - 1] != L'\\') --n;
    path[n] = 0;
    wcscat_s(path, kLogFile);
    g_log = _wfsopen(path, L"w", _SH_DENYNO);
}

// ---------------------------------------------------------------------------
// Careful memory reading. We never write to game memory (but for the cutscene test, play.inc, which puts everything back).
// ---------------------------------------------------------------------------
static bool RawCopy(void* dst, const void* src, size_t n)
{
    __try
    {
        memcpy(dst, src, n);
        return true;
    }
    __except (EXCEPTION_EXECUTE_HANDLER)
    {
        return false;
    }
}

struct Region { uintptr_t lo, hi; bool ok; };
// What we have learned about the memory map during the current pass, sorted by address. One
// system query per distinct stretch of memory, however many reads land in it.
static thread_local std::vector<Region> g_regions;

// A copy of the readable stretches, shared by every thread (the game's own included), so that a read does not have
// to ask Windows again. Asking (VirtualQuery) costs more the larger the stretch: measured on the running game
// (re\inv\fin\vqcost.py, 2026-11-20) 0.06 ms for a 9 MB stretch, 4 to 5 ms for the 130-140 MB stretches that hold the
// dialogue manager and the actor map, 9.2 ms for the 307 MB one that holds a character-control part. A line said on
// the game's thread used to ask about a dozen of them: 10 to 23 ms in which the game's messages waited (plugin 0.7.0).
// The background thread rebuilds the copy every 30 seconds, and at once after a read the copy vouched for failed.
// Readers never wait: the copy carries a counter that is odd while it is being rewritten (a reader then asks Windows).
namespace rsnap
{
    const int kMax = 1024;
    static volatile LONG seq = 0;
    static volatile LONG count = 0;
    static Region items[kMax];
    static volatile LONG stale = 1;               // a rebuild is due
    static volatile LONG queries = 0;             // how many times any thread asked Windows (statistics, offline checks)
}
static thread_local bool t_snapBuild = false;     // this thread is gathering a new copy: ask Windows, keep what it says

static bool SnapCovers(uintptr_t a, size_t n)
{
    const LONG s1 = rsnap::seq;
    if (s1 & 1) return false;
    _ReadWriteBarrier();
    const LONG raw = rsnap::count;
    const LONG cnt = raw < rsnap::kMax ? raw : rsnap::kMax;
    int lo = 0, hi = (int)cnt;
    while (lo < hi)
    {
        const int mid = (lo + hi) / 2;
        if (rsnap::items[mid].lo <= a) lo = mid + 1;
        else hi = mid;
    }
    const bool ok = lo > 0 && a >= rsnap::items[lo - 1].lo && a + n <= rsnap::items[lo - 1].hi;
    _ReadWriteBarrier();
    return ok && rsnap::seq == s1;
}

// Publishes what this thread has learned as the shared copy (readable stretches only).
static void PublishRegions()
{
    InterlockedIncrement(&rsnap::seq);
    LONG k = 0;
    for (const Region& r : g_regions)
        if (r.ok && k < rsnap::kMax) rsnap::items[k++] = r;
    InterlockedExchange(&rsnap::count, k);
    InterlockedIncrement(&rsnap::seq);
    InterlockedExchange(&rsnap::stale, 0);
}

// True when [a, a+n) is committed, readable and not a guard page.
static bool Readable(uintptr_t a, size_t n)
{
    if (a < 0x10000 || a > 0x7FFFFFFF0000ull) return false;
    if (!t_snapBuild && SnapCovers(a, n)) return true;
    for (;;)
    {
        auto it = std::upper_bound(g_regions.begin(), g_regions.end(), a, [](uintptr_t v, const Region& r) { return v < r.lo; });
        Region r{0, 0, false};
        if (it != g_regions.begin() && a < (it - 1)->hi) r = *(it - 1);
        else
        {
            MEMORY_BASIC_INFORMATION mbi;
            InterlockedIncrement(&rsnap::queries);
            if (!VirtualQuery((LPCVOID)a, &mbi, sizeof(mbi))) return false;
            r.lo = (uintptr_t)mbi.BaseAddress;
            r.hi = r.lo + mbi.RegionSize;
            const DWORD p = mbi.Protect;
            r.ok = mbi.State == MEM_COMMIT && !(p & (PAGE_GUARD | PAGE_NOACCESS)) &&
                   (p & (PAGE_READONLY | PAGE_READWRITE | PAGE_WRITECOPY | PAGE_EXECUTE_READ | PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY));
            if (g_regions.size() < 1024) g_regions.insert(it, r);
        }
        if (!r.ok || r.hi <= a) return false;
        const size_t avail = r.hi - a;
        if (avail >= n) return true;
        a += avail;
        n -= avail;
    }
}

// The memory map changes while the game runs; call this at the start of each pass. (While this thread gathers a
// new shared copy, what it learned is kept until the copy is published.)
static void ForgetRegions()
{
    if (!t_snapBuild) g_regions.clear();
}

static void BeginRegionCopy()
{
    g_regions.clear();
    t_snapBuild = true;
}

static void EndRegionCopy()
{
    PublishRegions();
    t_snapBuild = false;
}

static bool ReadMem(uintptr_t a, void* out, size_t n)
{
    if (!Readable(a, n)) return false;
    if (RawCopy(out, (const void*)a, n)) return true;
    InterlockedExchange(&rsnap::stale, 1);    // the memory map changed under what we knew: rebuild the shared copy
    ForgetRegions();
    return false;
}

template <class T>
static bool Rd(uintptr_t a, T& out)
{
    return ReadMem(a, &out, sizeof(T));
}

static uintptr_t RdPtr(uintptr_t a)
{
    uintptr_t v = 0;
    return Rd(a, v) ? v : 0;
}

static uint32_t Rd32(uintptr_t a)
{
    uint32_t v = 0;
    return Rd(a, v) ? v : 0;
}

// Readers used for the game's own structures (characters, lists, components). They are checked
// like every other read; the memory-map cache above keeps a walk over a few hundred characters cheap.
static bool FReadMem(uintptr_t a, void* out, size_t n)
{
    return ReadMem(a, out, n);
}

template <class T>
static bool FRd(uintptr_t a, T& out)
{
    return FReadMem(a, &out, sizeof(T));
}

static uintptr_t FRdPtr(uintptr_t a)
{
    uintptr_t v = 0;
    return FRd(a, v) ? v : 0;
}

static uint32_t FRd32(uintptr_t a)
{
    uint32_t v = 0;
    return FRd(a, v) ? v : 0;
}

static bool IsPtr(uintptr_t p)
{
    return p >= 0x10000 && p < 0x7FFFFFFF0000ull && (p & 7) == 0;
}

// ---------------------------------------------------------------------------
// The game program image
// ---------------------------------------------------------------------------
struct Section { char name[9]; uintptr_t va; size_t size; uint32_t flags; };
static uintptr_t g_base = 0;
static size_t g_imageSize = 0;
static uint32_t g_timestamp = 0;
static std::vector<Section> g_sections;

static bool InImage(uintptr_t a)
{
    return a >= g_base && a < g_base + g_imageSize;
}

// The name of a game build this version was checked against (layout::kBuild...), or null for any other build.
static const char* KnownBuildName(uint32_t timestamp)
{
    if (timestamp == layout::kBuild20500) return "2.05.00";
    if (timestamp == layout::kBuild26776744) return "Steam build 26776744";
    if (timestamp == layout::kBuild26949954) return "2.06 (Steam build 26949954)";
    if (timestamp == layout::kBuild27031466) return "2.0.6.01 (Steam build 27031466)";
    if (timestamp == layout::kBuild27471360) return "2.07.03 (Steam build 27471360)";
    if (timestamp == layout::kBuild27464221) return "2.07.02 (Steam build 27464221)";
    if (timestamp == layout::kBuild27311695) return "Steam build 27311695";
    return nullptr;
}

static uintptr_t g_pdata = 0;
static uint32_t g_pdataCount = 0;

static bool LoadImageInfo(uintptr_t base)
{
    g_base = base;
    IMAGE_DOS_HEADER dos;
    if (!Rd(g_base, dos) || dos.e_magic != IMAGE_DOS_SIGNATURE) return false;
    IMAGE_NT_HEADERS64 nt;
    if (!Rd(g_base + dos.e_lfanew, nt) || nt.Signature != IMAGE_NT_SIGNATURE) return false;
    g_imageSize = nt.OptionalHeader.SizeOfImage;
    g_timestamp = nt.FileHeader.TimeDateStamp;
    const IMAGE_DATA_DIRECTORY& ex = nt.OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_EXCEPTION];
    g_pdata = ex.VirtualAddress ? g_base + ex.VirtualAddress : 0;
    g_pdataCount = ex.Size / 12;
    uintptr_t sh = g_base + dos.e_lfanew + offsetof(IMAGE_NT_HEADERS64, OptionalHeader) + nt.FileHeader.SizeOfOptionalHeader;
    for (int i = 0; i < nt.FileHeader.NumberOfSections && i < 64; ++i)
    {
        IMAGE_SECTION_HEADER s;
        if (!Rd(sh + i * sizeof(s), s)) break;
        Section x{};
        memcpy(x.name, s.Name, 8);
        x.va = g_base + s.VirtualAddress;
        x.size = s.Misc.VirtualSize;
        x.flags = s.Characteristics;
        g_sections.push_back(x);
    }
    return !g_sections.empty();
}

// Start and end of the function containing an address, from the program's own function table.
static bool FunctionBounds(uintptr_t addr, uintptr_t* begin, uintptr_t* end)
{
    if (!g_pdata || !g_pdataCount || !InImage(addr)) return false;
    const uint32_t rva = (uint32_t)(addr - g_base);
    uint32_t lo = 0, hi = g_pdataCount;
    while (lo < hi)
    {
        const uint32_t mid = (lo + hi) / 2;
        uint32_t e[3];
        if (!ReadMem(g_pdata + (uintptr_t)mid * 12, e, 12)) return false;
        if (rva < e[0]) hi = mid;
        else if (rva >= e[1]) lo = mid + 1;
        else
        {
            *begin = g_base + e[0];
            *end = g_base + e[1];
            return true;
        }
    }
    return false;
}

// Sections that hold data (class names, tables). The huge protected section is skipped.
static bool IsDataSection(const Section& s)
{
    if (s.flags & IMAGE_SCN_MEM_EXECUTE) return false;
    if (s.flags & IMAGE_SCN_CNT_CODE) return false;
    return s.size >= 0x1000 && s.size <= 0x8000000;
}

// Calls fn(lo, hi) for every readable stretch of a section.
template <class F>
static void ForReadable(const Section& s, F fn)
{
    uintptr_t a = s.va, end = s.va + s.size;
    while (a < end)
    {
        MEMORY_BASIC_INFORMATION mbi;
        if (!VirtualQuery((LPCVOID)a, &mbi, sizeof(mbi))) break;
        uintptr_t lo = (uintptr_t)mbi.BaseAddress, hi = lo + mbi.RegionSize;
        if (lo < a) lo = a;
        if (hi > end) hi = end;
        const DWORD p = mbi.Protect;
        if (mbi.State == MEM_COMMIT && !(p & (PAGE_GUARD | PAGE_NOACCESS)) && hi > lo) fn(lo, hi);
        a = (uintptr_t)mbi.BaseAddress + mbi.RegionSize;
    }
}

static uintptr_t FindBytesRaw(uintptr_t lo, uintptr_t hi, const uint8_t* pat, size_t n)
{
    __try
    {
        if (hi - lo < n) return 0;
        const uint8_t* p = (const uint8_t*)lo;
        const uint8_t* last = (const uint8_t*)hi - n;
        while (p <= last)
        {
            p = (const uint8_t*)memchr(p, pat[0], last - p + 1);
            if (!p) return 0;
            if (memcmp(p, pat, n) == 0) return (uintptr_t)p;
            ++p;
        }
    }
    __except (EXCEPTION_EXECUTE_HANDLER)
    {
    }
    return 0;
}

static void FindU32AlignedRaw(uintptr_t lo, uintptr_t hi, uint32_t v, uintptr_t* out, int* n, int cap)
{
    __try
    {
        lo = (lo + 3) & ~(uintptr_t)3;
        for (uintptr_t a = lo; a + 4 <= hi; a += 4)
            if (*(const uint32_t*)a == v && *n < cap) out[(*n)++] = a;
    }
    __except (EXCEPTION_EXECUTE_HANDLER)
    {
    }
}

static void FindU64AlignedRaw(uintptr_t lo, uintptr_t hi, uint64_t v, uintptr_t* out, int* n, int cap)
{
    __try
    {
        lo = (lo + 7) & ~(uintptr_t)7;
        for (uintptr_t a = lo; a + 8 <= hi; a += 8)
            if (*(const uint64_t*)a == v && *n < cap) out[(*n)++] = a;
    }
    __except (EXCEPTION_EXECUTE_HANDLER)
    {
    }
}

// Finds the tables of virtual functions for a class, by its name. `named` (optional) tells whether the program holds the
// name at all: from Steam build 27311695 it holds none of the game's own (the caller then takes the class's route through the
// game's code, noname.inc).
static std::vector<uintptr_t> FindVtables(const char* mangled, bool* named = nullptr)
{
    std::vector<uintptr_t> result;
    const size_t len = strlen(mangled) + 1;
    uintptr_t nameAt = 0;
    for (const Section& s : g_sections)
    {
        if (!IsDataSection(s)) continue;
        ForReadable(s, [&](uintptr_t lo, uintptr_t hi) {
            if (!nameAt) nameAt = FindBytesRaw(lo, hi, (const uint8_t*)mangled, len);
        });
        if (nameAt) break;
    }
    if (named) *named = nameAt != 0;
    if (!nameAt)
    {
        Log("class %s: name not found", mangled);
        return result;
    }
    const uint32_t tdRva = (uint32_t)(nameAt - 16 - g_base);
    uintptr_t hits[256];
    int nHits = 0;
    for (const Section& s : g_sections)
        if (IsDataSection(s))
            ForReadable(s, [&](uintptr_t lo, uintptr_t hi) { FindU32AlignedRaw(lo, hi, tdRva, hits, &nHits, 256); });
    for (int i = 0; i < nHits; ++i)
    {
        const uintptr_t col = hits[i] - 12;
        uint32_t sig = 1, self = 0;
        if (!Rd(col, sig) || sig != 1 || !Rd(col + 20, self) || self != (uint32_t)(col - g_base)) continue;
        uintptr_t refs[16];
        int nRefs = 0;
        for (const Section& s : g_sections)
            if (IsDataSection(s))
                ForReadable(s, [&](uintptr_t lo, uintptr_t hi) { FindU64AlignedRaw(lo, hi, (uint64_t)col, refs, &nRefs, 16); });
        uint32_t subOffset = 0;
        Rd(col + 4, subOffset);
        for (int k = 0; k < nRefs; ++k)
        {
            if (subOffset == 0) result.insert(result.begin(), refs[k] + 8);   // the main table goes first
            else result.push_back(refs[k] + 8);
        }
    }
    Log("class %s: %d table(s)%s", mangled, (int)result.size(), result.empty() ? " - NOT FOUND" : "");
    return result;
}

// Short class name of an object ("ClientAiActorComponent"), or "" when it is not a game object.
static thread_local std::unordered_map<uintptr_t, std::string> g_classCache;

static const std::string& ClassOf(uintptr_t obj)
{
    static const std::string none;
    const uintptr_t vt = FRdPtr(obj);
    if (!InImage(vt)) return none;
    auto it = g_classCache.find(vt);
    if (it != g_classCache.end()) return it->second;
    std::string name;
    const uintptr_t col = FRdPtr(vt - 8);
    uint32_t sig = 0, tdRva = 0;
    if (InImage(col) && FRd(col, sig) && sig == 1 && FRd(col + 12, tdRva) && tdRva < g_imageSize)
    {
        char buf[96] = {};
        if (FReadMem(g_base + tdRva + 16, buf, sizeof(buf) - 1) && !strncmp(buf, ".?A", 3))
        {
            const char* p = buf + 4;
            const char* e = strchr(p, '@');
            name.assign(p, e ? (size_t)(e - p) : strlen(p));
        }
    }
    return g_classCache.emplace(vt, name).first->second;
}

// ---------------------------------------------------------------------------
// Byte patterns ("48 8B ?? 05")
// ---------------------------------------------------------------------------
struct Pattern { std::vector<uint8_t> bytes; std::vector<uint8_t> mask; };

static Pattern MakePattern(const char* s)
{
    Pattern p;
    while (*s)
    {
        while (*s == ' ') ++s;
        if (!*s) break;
        if (s[0] == '?')
        {
            p.bytes.push_back(0);
            p.mask.push_back(0);
        }
        else
        {
            p.bytes.push_back((uint8_t)strtoul(std::string(s, 2).c_str(), nullptr, 16));
            p.mask.push_back(1);
        }
        while (*s && *s != ' ') ++s;
    }
    return p;
}

// Offset of the only match in buf, -1 when none, -2 when more than one.
static int FindUnique(const std::vector<uint8_t>& buf, const Pattern& p)
{
    int found = -1;
    const size_t n = p.bytes.size();
    for (size_t i = 0; i + n <= buf.size(); ++i)
    {
        size_t k = 0;
        while (k < n && (!p.mask[k] || buf[i + k] == p.bytes[k])) ++k;
        if (k == n)
        {
            if (found >= 0) return -2;
            found = (int)i;
        }
    }
    return found;
}

// ---------------------------------------------------------------------------
// What we need from the game
// ---------------------------------------------------------------------------
typedef bool(__fastcall* ShowDialogFn)(void* aiComponent, uint32_t typeKey, uint32_t tagKey, uint64_t* delay);

struct Game
{
    bool ready = false;
    char problem[200] = "still starting up";
    uintptr_t vtAiComp = 0;
    uintptr_t vtUserActor = 0;
    uintptr_t vtCharControl = 0;   // class of the component that owns a character's animation set
    uintptr_t vtPackageGroup = 0;  // class of the animation set itself
    // (Steam build 27311695, no class names; noname.inc) the player's user object through the game's own "self user actor"
    // getter: [[userGlobal] + userOffA] + userOffB, used where vtUserActor is 0; and the animation set's class, learned from
    // the user's own characters while the game runs (learnGroup: its name is not in the program)
    uintptr_t userGlobal = 0;
    uint32_t userOffA = 0, userOffB = 0;
    uint32_t userOffSteered = 0;   // user -> currently steered character (+0xD8), pinned from the game's control-actor getter
    bool learnGroup = false;
    uintptr_t worldGlobal = 0;   // address of the pointer to the client world
    uint32_t offManager = 0;     // world -> actor manager wrapper
    uint32_t offComps = 0;       // actor -> component table
    uint32_t offAi = 0;          // component table -> AI component
    uintptr_t fnShow = 0;
    uintptr_t fnFind = 0;
};
static Game g;

static uintptr_t FollowJump(uintptr_t fn)
{
    uint8_t b[5];
    if (ReadMem(fn, b, 5) && b[0] == 0xE9)
    {
        int32_t rel;
        memcpy(&rel, b + 1, 4);
        return fn + 5 + rel;
    }
    return fn;
}

// (Steam build 27311695, no class names) the routes through the game's code, in noname.inc (included by ui.inc)
static std::vector<uintptr_t> NoNameHandlers();
static uintptr_t NoNamePartClass(uint32_t slot, const char* what);
static bool NoNameUserRoute();
static uint32_t ResolveUserSteeredOffset();

static bool ResolveGame()
{
    ForgetRegions();
    // Each class by its name; only a class whose name the program does not hold at all (Steam build 27311695) is found through
    // the game's code instead (noname.inc), after the handler. A build with the names takes exactly the path it took up to 0.4.0.
    bool namedAck = true, namedAi = true, namedUser = true, namedCtl = true, namedGrp = true;
    std::vector<uintptr_t> ack = FindVtables(layout::kClsShowAck, &namedAck);
    std::vector<uintptr_t> ai = FindVtables(layout::kClsAiComp, &namedAi);
    std::vector<uintptr_t> user = FindVtables(layout::kClsUserActor, &namedUser);
    if ((namedAck && ack.empty()) || (namedAi && ai.empty()))
    {
        strcpy_s(g.problem, "the game's talk classes were not found");
        return false;
    }
    g.vtAiComp = ai.empty() ? 0 : ai[0];
    g.vtUserActor = user.empty() ? 0 : user[0];
    std::vector<uintptr_t> ctl = FindVtables(".?AVClientCharacterControlActorComponent@pa@@", &namedCtl);
    std::vector<uintptr_t> grp = FindVtables(".?AVActionChartPackageGroup@pa@@", &namedGrp);
    g.vtCharControl = ctl.empty() ? 0 : ctl[0];
    g.vtPackageGroup = grp.empty() ? 0 : grp[0];
    g.userGlobal = 0;
    g.userOffA = g.userOffB = 0;
    g.userOffSteered = 0;
    g.learnGroup = false;

    const Pattern pWorld = MakePattern(layout::kPatWorld), pFind = MakePattern(layout::kPatFind);
    const Pattern pComps = MakePattern(layout::kPatComps), pShow = MakePattern(layout::kPatShow);
    // one routine tried as the game's "show AI dialog" handler (`i`: its entry in the class's table, for the log)
    auto tryHandler = [&](uintptr_t fn, int i) {
        fn = FollowJump(fn);
        uintptr_t fb = fn, fe = fn + 0x400;
        if (FunctionBounds(fn, &fb, &fe)) fn = fb;
        if (fe - fn > 0x4000) fe = fn + 0x4000;
        std::vector<uint8_t> code(fe - fn);
        if (!ReadMem(fn, code.data(), code.size())) return false;
        const int w = FindUnique(code, pWorld), f = FindUnique(code, pFind);
        const int c = FindUnique(code, pComps), s = FindUnique(code, pShow);
        Log("handler candidate %d at image+0x%llX: world %d find %d comps %d show %d", i,
            (unsigned long long)(fn - g_base), w, f, c, s);
        if (w < 0 || c < 0 || s < 0) return false;
        int32_t rel;
        memcpy(&rel, &code[w + 3], 4);
        g.worldGlobal = fn + w + 7 + rel;
        g.offManager = code[w + 10];
        g.offComps = code[c + 3];
        g.offAi = code[c + 7];
        g.fnFind = 0;
        if (f >= 0)
        {
            memcpy(&rel, &code[f + 12], 4);
            g.fnFind = fn + f + 16 + rel;
        }
        memcpy(&rel, &code[s + 12], 4);
        g.fnShow = fn + s + 16 + rel;
        if (!InImage(g.worldGlobal) || !InImage(g.fnShow))
        {
            Log("resolved addresses fall outside the game image - ignoring this candidate");
            return false;
        }
        return true;
    };
    bool found = false;
    if (namedAck)
    {
        for (uintptr_t vt : ack)
        {
            for (int i = 0; i < 8 && !found; ++i)
            {
                const uintptr_t fn = RdPtr(vt + 8 * i);
                if (!InImage(fn)) break;
                found = tryHandler(fn, i);
            }
            if (found) break;
        }
    }
    else
    {
        // no class names: the one routine of the program that holds all four of the handler's patterns (route 1)
        const std::vector<uintptr_t> fns = NoNameHandlers();
        if (fns.size() == 1) found = tryHandler(fns[0], -1);
        else Log("handler: %d routine(s) of the program hold the four patterns of the 'show AI dialog' handler once each - need exactly one",
                 (int)fns.size());
    }
    if (!found)
    {
        strcpy_s(g.problem, "the game's talk handler looks different in this game version");
        return false;
    }
    if (!namedAi)
    {
        // the speaking part: the part the game adds in the slot the handler reads it from (route 2)
        g.vtAiComp = NoNamePartClass(g.offAi, "the speaking (AI) part");
        if (!g.vtAiComp)
        {
            strcpy_s(g.problem, "the game's speaking part was not found through the game's code (this game version has no class names)");
            return false;
        }
    }
    if (!namedCtl) g.vtCharControl = NoNamePartClass(0x40, "the character-control part");   // ui.inc layout::kCompCharControl
    if (!namedUser && !NoNameUserRoute())
        Log("the player's user object: NOT found through the game's code - the characters you play are told by their animation sets only");
    g.userOffSteered = ResolveUserSteeredOffset();
    if (!namedGrp)
    {
        g.learnGroup = g.vtCharControl != 0;
        Log("the class of a character's animation set has no name in this game version: it is %s", g.learnGroup
                ? "learned from the characters your user object points at, once one of them carries a set whose name starts with 'player_'"
                : "NOT learned (the character-control part was not found) - characters are named 'Companion' / 'You'");
    }
    Log("resolved: world global image+0x%llX (+0x%X), components +0x%X, AI component +0x%X, show image+0x%llX, find image+0x%llX",
        (unsigned long long)(g.worldGlobal - g_base), g.offManager, g.offComps, g.offAi,
        (unsigned long long)(g.fnShow - g_base), (unsigned long long)(g.fnFind ? g.fnFind - g_base : 0));
    g.ready = true;
    g.problem[0] = 0;
    return true;
}

// ---------------------------------------------------------------------------
// Characters in the world
// ---------------------------------------------------------------------------
struct ActorRef { uint32_t key; uintptr_t actor; };

static bool EnumActors(std::vector<ActorRef>& out, char* why, size_t whyN)
{
    out.clear();
    const uintptr_t world = FRdPtr(g.worldGlobal);
    if (!IsPtr(world)) { strcpy_s(why, whyN, "the game world is not loaded yet"); return false; }
    const uintptr_t mgr = FRdPtr(world + g.offManager);
    if (!IsPtr(mgr)) { strcpy_s(why, whyN, "no character manager yet"); return false; }
    const uintptr_t map = FRdPtr(mgr + layout::kMgrInner);
    if (!IsPtr(map)) { strcpy_s(why, whyN, "no character list yet"); return false; }
    const uint32_t nBuckets = FRd32(map + layout::kBucketCount), count = FRd32(map + layout::kCount);
    const uintptr_t buckets = FRdPtr(map + layout::kBuckets), recs = FRdPtr(map + layout::kRecords);
    if (!nBuckets || nBuckets > 0x100000 || count > 500000 || !IsPtr(buckets) || !IsPtr(recs))
    {
        sprintf_s(why, whyN, "character list looks wrong (buckets %u, count %u)", nBuckets, count);
        return false;
    }
    int bad = 0;
    for (uint32_t b = 0; b < nBuckets && out.size() < 100000; ++b)
    {
        const uintptr_t bk = buckets + (uintptr_t)b * layout::kBucketSize;
        uint32_t n = 0;
        if (!FRd(bk, n) || n == 0) continue;
        if (n > 31) { ++bad; continue; }
        uint32_t ent[62];
        if (!FReadMem(bk + 8, ent, n * 8)) { ++bad; continue; }
        for (uint32_t j = 0; j < n; ++j)
        {
            const uint32_t key = ent[2 * j], idx = ent[2 * j + 1];
            const uintptr_t rec = FRdPtr(recs + (uintptr_t)idx * 8);
            if (!IsPtr(rec) || FRd32(rec + layout::kRecKey) != key) { ++bad; continue; }
            const uintptr_t actor = FRdPtr(rec + layout::kRecActor);
            if (IsPtr(actor)) out.push_back(ActorRef{key, actor});
        }
    }
    if (out.empty())
    {
        sprintf_s(why, whyN, "no characters found (list size %u, %d unreadable entries)", count, bad);
        return false;
    }
    return true;
}

#include "json.inc"
#include "ui.inc"
