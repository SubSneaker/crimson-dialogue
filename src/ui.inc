// Second half of the plugin: who can speak, asking the game to speak (a line of a kind, or one exact
// line - line.inc), conversations (convo.inc), the menu and its input (input.inc, list.inc, draw.inc),
// the web tool link (bridge.inc). Included by cdbanter.cpp.
//
// Threads:
//   menu thread - owns the menu window, draws it, turns input into menu actions (all of it: the hooks
//                 only hand events over), keeps track of which window is the game's, keeps the clock of
//                 a playing conversation and hands its lines to the game's thread.
//   input thread - holds the low-level mouse and keyboard hooks while the menu is open (input.inc).
//   background thread - refreshes the list of speakers, reads the situation four times a second and
//                 lets the automatic player decide (sense.inc, auto.inc), works out for the menu what
//                 each conversation would do right now, exchanges files with the web tool, writes the log.
//   game thread - the thread that owns the game's window. Our watch on its messages keeps input from the
//                 game while the menu is open and makes the calls into the game that must be made there.
//                 It never waits for us (input.inc).
//
// How this game reads input (read from its code and confirmed on the running game, 2026-11-20):
// keyboard and mouse buttons arrive as ordinary window messages, mouse movement as raw input
// (GetRawInputData, mouse only). The window that exists in the first seconds after start is a loading
// window that the game replaces later - so the game window is looked up again twice a second.

// ---------------------------------------------------------------------------
// Characters that can speak
// ---------------------------------------------------------------------------
enum Cast { CastNone = -1, CastKliff = 0, CastOongka = 1, CastDamian = 2 };

// Who a character is. Every character has a "character control" part that owns its animation
// set, and the set's name says whose it is: the three playable characters have their own
// ("player_kliff_...", "player_phw_..." for Damiane - the playable woman - and "player_oongka_..."),
// soldiers and townspeople have generic ones ("cd_nhm_upper_..."). Read on the running game
// 2026-11-20: character -> parts (+0x68) -> control part (+0x40) -> animation set (+0x28) ->
// name (+0x18 -> text, or +0x40 -> text).
namespace layout
{
    const uint32_t kCompCharControl = 0x40;
    const uint32_t kCtlPackageGroup = 0x28;
    const uint32_t kGroupNameObject = 0x18;
    const uint32_t kGroupNameText   = 0x40;
}
struct KnownCharacter { const char* prefix; const char* shown; const char* contractName; int cast; };
static const KnownCharacter kKnown[] = {
    {"player_kliff", "Kliff", "Kliff", CastKliff},
    {"player_phw", "Damiane", "Damian", CastDamian},
    {"player_oongka", "Oongka", "Oongka", CastOongka},
};

struct Speaker
{
    uint32_t key = 0;
    uintptr_t actor = 0;
    uintptr_t ai = 0;         // speech component, 0 when the character has none
    uint8_t kind = 0xFF;      // the game's own kind number for the character
    char animSet[64] = {};    // name of its animation set, "" when not read
    bool controlled = false;  // the body the player is steering
    bool linked = false;      // the player's user object points at it
    int cast = CastNone;
    const char* contractName = "";
    char label[96] = {};
};

static CRITICAL_SECTION g_lock;     // menu state
static bool g_stateReady = false;

// The player's "user" object and where it points at the steered and the main character; noted by
// the speaker refresh (guarded by g_lock).
static uintptr_t g_userActor = 0;
static uint32_t g_userKey = 0, g_userOffSteered = 0, g_userOffMain = 0;

static void InitState()
{
    if (g_stateReady) return;
    InitializeCriticalSection(&g_lock);
    g_stateReady = true;
}

// Every hold of g_lock is timed: the longest per minute goes into the log's summary line (input.inc).
static void NoteLockHold(LONGLONG ticks, const char* where);
struct Guard
{
    CRITICAL_SECTION& cs;
    const char* where;
    LARGE_INTEGER t0;
    explicit Guard(CRITICAL_SECTION& c, const char* w = __builtin_FUNCTION()) : cs(c), where(w)
    {
        EnterCriticalSection(&cs);
        QueryPerformanceCounter(&t0);
    }
    ~Guard()
    {
        LARGE_INTEGER t1;
        QueryPerformanceCounter(&t1);
        if (&cs == &g_lock && cs.RecursionCount == 1) NoteLockHold(t1.QuadPart - t0.QuadPart, where);
        LeaveCriticalSection(&cs);
    }
};

static uintptr_t AiComponentOf(uintptr_t actor)
{
    const uintptr_t comps = FRdPtr(actor + g.offComps);
    if (!IsPtr(comps)) return 0;
    const uintptr_t ai = FRdPtr(comps + g.offAi);
    if (!IsPtr(ai) || FRdPtr(ai) != g.vtAiComp) return 0;
    return ai;
}

static bool ReadAscii(uintptr_t a, char* out, size_t n)
{
    memset(out, 0, n);
    if (a < 0x10000 || a > 0x7FFFFFFF0000ull) return false;
    if (!ReadMem(a, out, n - 1) && !ReadMem(a, out, 16)) return false;
    size_t len = 0;
    while (len < n - 1 && out[len] >= 32 && out[len] < 127) ++len;
    if (len < 3 || out[len] != 0)
    {
        out[0] = 0;
        return false;
    }
    return true;
}

// (Steam build 27311695, no class names) The player's user object as the game's own "self user actor" getter finds it
// (noname.inc NoNameUserRoute): [[g.userGlobal] + userOffA] + userOffB, or 0. Its caller checks it is in the character list.
static uintptr_t UserFromRoute()
{
    if (!g.userGlobal) return 0;
    const uintptr_t root = FRdPtr(g.userGlobal);
    const uintptr_t holder = IsPtr(root) ? FRdPtr(root + g.userOffA) : 0;
    const uintptr_t user = IsPtr(holder) ? FRdPtr(holder + g.userOffB) : 0;
    return IsPtr(user) ? user : 0;
}

// Is this the player's user object: by its class, or (no class names) by the game's own getter.
static bool IsUserObject(uintptr_t user)
{
    if (g.vtUserActor) return FRdPtr(user) == g.vtUserActor;
    return user && UserFromRoute() == user;
}

static bool IsClassTable(uintptr_t vt);   // noname.inc

// (Steam build 27311695, no class names) The class of a character's animation set, learned from one of the characters the player's
// user object points at: its control part (of the class found through the game's code) holds an object at +0x28 whose name reads
// as text starting with "player_"; that object's class table (one of the program's) is the animation set's class from then on, and
// every other character's set must have it. False when this character does not show it.
static bool LearnPackageGroup(uintptr_t actor)
{
    if (g.vtPackageGroup || !g.learnGroup || !g.vtCharControl) return false;
    const uintptr_t comps = FRdPtr(actor + g.offComps);
    const uintptr_t ctl = IsPtr(comps) ? FRdPtr(comps + layout::kCompCharControl) : 0;
    if (!IsPtr(ctl) || FRdPtr(ctl) != g.vtCharControl) return false;
    const uintptr_t grp = FRdPtr(ctl + layout::kCtlPackageGroup);
    const uintptr_t vt = IsPtr(grp) ? FRdPtr(grp) : 0;
    if (!IsClassTable(vt)) return false;
    char name[64] = {};
    const uintptr_t nameObj = FRdPtr(grp + layout::kGroupNameObject);
    if (!(IsPtr(nameObj) && ReadAscii(FRdPtr(nameObj), name, sizeof(name))) && !ReadAscii(FRdPtr(grp + layout::kGroupNameText), name, sizeof(name))) return false;
    if (_strnicmp(name, "player_", 7)) return false;
    g.vtPackageGroup = vt;
    Log("the class of a character's animation set was learned from one of your characters ('%s'): image+0x%llX", name, (unsigned long long)(vt - g_base));
    return true;
}

// The name of a character's animation set, or false when it has none we can read.
static bool AnimationSetOf(uintptr_t actor, char* out, size_t n)
{
    out[0] = 0;
    if (!g.vtCharControl || !g.vtPackageGroup) return false;
    const uintptr_t comps = FRdPtr(actor + g.offComps);
    if (!IsPtr(comps)) return false;
    const uintptr_t ctl = FRdPtr(comps + layout::kCompCharControl);
    if (!IsPtr(ctl) || FRdPtr(ctl) != g.vtCharControl) return false;
    const uintptr_t grp = FRdPtr(ctl + layout::kCtlPackageGroup);
    if (!IsPtr(grp) || FRdPtr(grp) != g.vtPackageGroup) return false;
    const uintptr_t nameObj = FRdPtr(grp + layout::kGroupNameObject);
    if (IsPtr(nameObj) && ReadAscii(FRdPtr(nameObj), out, n)) return true;
    return ReadAscii(FRdPtr(grp + layout::kGroupNameText), out, n);
}

static uint8_t KindOf(uintptr_t actor)
{
    uint8_t kind = 0xFF;
    const uintptr_t td = FRdPtr(actor + layout::kActorTypeDesc);
    if (IsPtr(td)) FRd(td + 1, kind);
    return kind;
}

// Both the character and scene-owner tables use this bucket layout. Only the
// character table returns an actor directly. Check the key again on the record.
static uintptr_t FindKeyInManager(uintptr_t mgr, uint32_t key)
{
    if (!IsPtr(mgr)) return 0;
    const uintptr_t map = FRdPtr(mgr + layout::kMgrInner);
    if (!IsPtr(map)) return 0;
    const uint32_t nBuckets = FRd32(map + layout::kBucketCount);
    const uintptr_t buckets = FRdPtr(map + layout::kBuckets), recs = FRdPtr(map + layout::kRecords);
    if (!nBuckets || nBuckets > 0x100000 || !IsPtr(buckets) || !IsPtr(recs)) return 0;
    const uintptr_t bk = buckets + (uintptr_t)(key % nBuckets) * layout::kBucketSize;
    uint32_t n = 0;
    if (!FRd(bk, n) || n == 0 || n > 31) return 0;
    uint32_t ent[62];
    if (!FReadMem(bk + 8, ent, n * 8)) return 0;
    for (uint32_t j = 0; j < n; ++j)
    {
        if (ent[2 * j] != key) continue;
        const uintptr_t rec = FRdPtr(recs + (uintptr_t)ent[2 * j + 1] * 8);
        if (!IsPtr(rec) || FRd32(rec + layout::kRecKey) != key) return 0;
        const uintptr_t actor = FRdPtr(rec + layout::kRecActor);
        return IsPtr(actor) ? actor : 0;
    }
    return 0;
}

static uintptr_t FindActorByKey(uint32_t key)
{
    const uintptr_t world = FRdPtr(g.worldGlobal);
    return IsPtr(world) ? FindKeyInManager(FRdPtr(world + g.offManager), key) : 0;
}

static DWORD g_lastCensus = 0;
static double g_lastRefreshMs = 0;
static volatile LONG g_speakersDirty = 0;

static bool BuildSpeakers(std::vector<Speaker>& out, char* why, size_t whyN)
{
    out.clear();
    ForgetRegions();
    LARGE_INTEGER t0, t1, freq;
    QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&t0);

    std::vector<ActorRef> actors;
    if (!EnumActors(actors, why, whyN)) return false;
    std::unordered_set<uintptr_t> actorSet;
    for (const ActorRef& a : actors) actorSet.insert(a.actor);

    // The player's "user" object points at the characters that belong to the player, and each of
    // those points back: +0xD0 is the main character (Kliff, kind 1), while +0xD8 is the character
    // currently being steered (Kliff when playing Kliff; Damiane or Oongka when playing them).
    // Keep every distinct user slot even when both point at the same actor (Kliff), so g_userOffSteered
    // always tracks the steered slot and notices character switches immediately.
    struct Link { uint32_t userOff; uintptr_t actor; uint32_t backOff; };
    std::vector<Link> links;
    uintptr_t user = 0;
    // the characters the user object points at, that point back (false: the user object cannot be read)
    auto linksOf = [&](uintptr_t u) {
        uintptr_t ub[0x80];
        if (!FReadMem(u, ub, sizeof(ub))) return false;
        for (int i = 0; i < 0x80; ++i)
        {
            const uintptr_t cand = ub[i];
            if (cand == u || !actorSet.count(cand)) continue;
            uintptr_t cb[0x80];
            if (!FReadMem(cand, cb, sizeof(cb))) continue;
            for (int k = 0; k < 0x80; ++k)
                if (cb[k] == u)
                {
                    links.push_back(Link{(uint32_t)i * 8, cand, (uint32_t)k * 8});
                    break;
                }
        }
        return true;
    };
    if (g.vtUserActor)
    {
        for (const ActorRef& a : actors)
        {
            if (FRdPtr(a.actor) != g.vtUserActor) continue;
            user = a.actor;
            if (!linksOf(user)) continue;
            break;
        }
    }
    else if (g.userGlobal)
    {
        // (Steam build 27311695, no class names) the game's own "self user actor" getter; it must be in the character list
        const uintptr_t u = UserFromRoute();
        if (u && actorSet.count(u))
        {
            user = u;
            linksOf(user);
        }
    }
    // (no class names) the animation set's class, learned from the user's own characters
    for (size_t i = 0; i < links.size() && !g.vtPackageGroup && g.learnGroup; ++i) LearnPackageGroup(links[i].actor);
    size_t steeredIdx = links.size();
    if (g.userOffSteered)
    {
        for (size_t i = 0; i < links.size(); ++i)
            if (links[i].userOff == g.userOffSteered) { steeredIdx = i; break; }
    }
    if (steeredIdx == links.size() && !links.empty())
    {
        // fallback when the control-actor getter offset was not pinned: a non-main (kind != 1) linked character is
        // the switched-to steered body; otherwise the later slot (+0xD8 > +0xD0) is steered.
        for (size_t i = 0; i < links.size(); ++i)
            if (KindOf(links[i].actor) != 1) { steeredIdx = i; break; }
        if (steeredIdx == links.size()) steeredIdx = links.size() - 1;
    }
    const uintptr_t controlledActor = steeredIdx < links.size() ? links[steeredIdx].actor : 0;
    const uint32_t offSteered = steeredIdx < links.size() ? links[steeredIdx].userOff : 0;
    {
        uint32_t userKey = 0, offMain = 0;
        for (const ActorRef& a : actors)
            if (a.actor == user) userKey = a.key;
        for (const Link& l : links)
            if (!offMain && l.userOff != offSteered && KindOf(l.actor) == 1) offMain = l.userOff;
        for (const Link& l : links)
            if (!offMain && KindOf(l.actor) == 1) offMain = l.userOff;
        Guard lk(g_lock);
        g_userActor = user;
        g_userKey = userKey;
        g_userOffSteered = offSteered;
        g_userOffMain = offMain;
    }

    int kinds[256] = {};
    for (const ActorRef& a : actors)
    {
        if (a.actor == user) continue;
        const uint8_t kind = KindOf(a.actor);
        ++kinds[kind];
        bool linked = false;
        for (const Link& l : links) linked = linked || l.actor == a.actor;
        Speaker sp;
        // A speaker is a playable character (its animation set says so), or whatever the player is
        // steering. Camp soldiers and townspeople are left out even though they could speak too.
        const bool playable = AnimationSetOf(a.actor, sp.animSet, sizeof(sp.animSet)) && !_strnicmp(sp.animSet, "player_", 7);
        if (!linked && !playable) continue;
        sp.key = a.key;
        sp.actor = a.actor;
        sp.kind = kind;
        sp.ai = AiComponentOf(a.actor);
        sp.linked = linked;
        sp.controlled = a.actor == controlledActor;
        out.push_back(sp);
    }
    bool fallback = false;
    if (out.empty())
    {
        // Nobody recognised: offer anyone who can speak, so the routine itself can still be tried.
        fallback = true;
        for (const ActorRef& a : actors)
        {
            Speaker sp;
            sp.key = a.key;
            sp.actor = a.actor;
            sp.ai = AiComponentOf(a.actor);
            if (!sp.ai) continue;
            sp.kind = KindOf(a.actor);
            out.push_back(sp);
            if (out.size() >= 8) break;
        }
    }
    std::stable_sort(out.begin(), out.end(), [](const Speaker& x, const Speaker& y) {
        if (x.controlled != y.controlled) return x.controlled;
        if (x.linked != y.linked) return x.linked;
        if ((x.ai != 0) != (y.ai != 0)) return x.ai != 0;
        return x.key < y.key;
    });
    if (out.size() > 8) out.resize(8);

    int companion = 0;
    for (Speaker& sp : out)
    {
        const KnownCharacter* known = nullptr;
        for (const KnownCharacter& k : kKnown)
        {
            const size_t n = strlen(k.prefix);
            if (!_strnicmp(sp.animSet, k.prefix, n) && (sp.animSet[n] == '_' || sp.animSet[n] == 0)) known = &k;
        }
        char who[48];
        if (known)
        {
            sp.cast = known->cast;
            sp.contractName = known->contractName;
            sprintf_s(who, "%s%s", known->shown, sp.controlled ? " (you)" : "");
        }
        else if (sp.controlled) strcpy_s(who, "You");
        else if (fallback) sprintf_s(who, "Character %u", sp.key);
        else sprintf_s(who, "Companion %d", ++companion);
        sprintf_s(sp.label, "%s%s", who, sp.ai ? "" : " - cannot speak this way");
    }

    QueryPerformanceCounter(&t1);
    g_lastRefreshMs = (t1.QuadPart - t0.QuadPart) * 1000.0 / freq.QuadPart;
    std::string sig;
    for (const Speaker& sp : out) sig += std::to_string(sp.key) + (sp.ai ? "+" : "-") + sp.label + ";";
    static std::string lastSig;
    if (sig != lastSig || GetTickCount() - g_lastCensus > 600000)
    {
        lastSig = sig;
        g_lastCensus = GetTickCount();
        std::string kl, ll;
        for (int i = 0; i < 256; ++i)
            if (kinds[i]) kl += " kind" + std::to_string(i) + "=" + std::to_string(kinds[i]);
        for (const Link& l : links)
        {
            uint32_t key = 0;
            for (const ActorRef& a : actors)
                if (a.actor == l.actor) key = a.key;
            char item[96];
            sprintf_s(item, " user+0x%X->%u(back +0x%X)", l.userOff, key, l.backOff);
            ll += item;
        }
        Log("characters: %d;%s; player's own:%s; list built in %.2f ms", (int)actors.size(), kl.c_str(),
            ll.empty() ? " none found" : ll.c_str(), g_lastRefreshMs);
        for (const Speaker& sp : out)
            Log("  speaker '%s': key %u kind %u animation set '%s'%s", sp.label, sp.key, sp.kind, sp.animSet, sp.ai ? "" : " no speech component");
    }
    if (out.empty())
    {
        strcpy_s(why, whyN, "no playable characters found in the world right now");
        return false;
    }
    return true;
}

// ---------------------------------------------------------------------------
// Asking the game to speak
// ---------------------------------------------------------------------------
static int CallShow(uintptr_t fn, uintptr_t comp, uint32_t typeKey)
{
    uint64_t delay = 0;
    __try
    {
        return ((ShowDialogFn)fn)((void*)comp, typeKey, 0, &delay) ? 1 : 0;
    }
    __except (EXCEPTION_EXECUTE_HANDLER)
    {
        return -1;
    }
}

static bool DoSpeak(const Speaker& chosen, const CastBark& bark, char* status, size_t statusN)
{
    // Look the character up again right before the call; it may have left the world.
    ForgetRegions();
    const uintptr_t actor = FindActorByKey(chosen.key) == chosen.actor ? chosen.actor : 0;
    if (!actor)
    {
        sprintf_s(status, statusN, "Not sent: %s is no longer in the world", chosen.label);
        Log("speak: %s", status);
        return false;
    }
    const uintptr_t ai = AiComponentOf(actor);
    const uintptr_t owner = ai ? FRdPtr(ai + layout::kAiOwner) : 0;
    uintptr_t probe = 0;
    if (!ai || !IsPtr(owner) || !FRd(owner + 8, probe))
    {
        sprintf_s(status, statusN, "Not sent: %s has no usable speech component", chosen.label);
        Log("speak: %s (ai %p owner %p)", status, (void*)ai, (void*)owner);
        return false;
    }
    const int r = CallShow(g.fnShow, ai, bark.typeKey);
    if (r == 1) sprintf_s(status, statusN, "Sent: %s - %s", chosen.label, bark.name);
    else if (r == 0) sprintf_s(status, statusN, "The game refused: %s - %s", chosen.label, bark.name);
    else sprintf_s(status, statusN, "The call failed inside the game (see CrimsonDialogue.log)");
    Log("speak: '%s' (key %u kind %u) type %u (%s) -> result %d, thread %lu", chosen.label, chosen.key, chosen.kind, bark.typeKey,
        bark.name, r, GetCurrentThreadId());
    return r == 1;
}

#include "line.inc"
#include "sense.inc"
#include "noname.inc"

// ---------------------------------------------------------------------------
// The menu: its own always-on-top window. It does not touch the game's rendering.
// ---------------------------------------------------------------------------
static HWND g_gameWnd = nullptr;
static HWND g_menuWnd = nullptr;
static volatile bool g_open = false;
static std::vector<Speaker> g_speakers;   // guarded by g_lock, like the rest of this block
static int g_speakerIdx = 0;
static int g_sel = 0;
static int g_top = 0;
static int g_hoverRow = -1;
static int g_hoverZone = 0;
static int g_hoverSub = -1;               // a button on a row, a chip, or the edges being pointed at
static char g_status[200] = "";
static char g_listProblem[200] = "";
static RECT g_menuRect{};                 // where the menu is on screen
static RECT g_gameRect{};                 // the game window's inside, on screen (menu thread)
static POINT g_ptr{};                     // the menu's own pointer, in screen coordinates
static float g_ptrFracX = 0, g_ptrFracY = 0;
static volatile LONG g_dirty = 0;
static void MarkDirty() { InterlockedExchange(&g_dirty, 1); }
static volatile LONG g_wantClose = 0;
static UINT g_msgRun = 0;                 // "you have work" message for the game thread

// The menu has five lists; g_sel and g_top belong to the one that is showing.
enum Tab { TabConvs = 0, TabKinds = 1, TabNow = 2, TabMemory = 3, TabSettings = 4, TabCount = 5 };
static const char* const kTabNames[TabCount] = {"Dialogues", "Line kinds", "Now", "Memory", "Settings"};
static int g_tab = TabKinds;
static bool g_tabChosen = false;
static int g_savedSel[TabCount] = {}, g_savedTop[TabCount] = {};

// Finding things: the Conversations list's filter (text and quick choices), the Line kinds list's text.
struct ConvFilter { std::string text; int show = 0; int trig = -1; std::string pack; };
static ConvFilter g_cf;                   // guarded by g_lock
static std::string g_kf;                  // guarded by g_lock
static bool g_filterFocus = false;        // typed characters go into the filter box
// Conversations and rotations whose details are shown (the background thread reads it to know whose
// conditions to work out in full), and the selected line of that list: an entry and a line inside it.
static std::vector<std::string> g_openIds;   // guarded by g_lock
static std::string g_selId;               // guarded by g_lock
static int g_selSub = -1;
static bool g_anchorSet = false;          // g_selId / g_selSub were just set on purpose: the next rebuild keeps them

// Where the player put the menu: in pixels of a 1080-line screen, from the game window's top-left.
struct MenuPlace { bool has = false; int left = 0, top = 0, width = 0, height = 0; };
static MenuPlace g_place;                 // guarded by g_lock; kept in settings.json
static const int kDefaultW = 920, kDefaultH = 640, kMinW = 720, kMinH = 440;

static void SaveSettings();               // defined with the files code (bridge.inc)
static wchar_t g_bridgeDir[MAX_PATH] = L"";
static long long NowMs();
static bool ReadFileAll(const std::wstring& path, std::string& out);
static bool WriteFileAtomic(const wchar_t* name, const std::string& data);
static std::wstring BridgePath(const wchar_t* name);
static DWORD g_lastRefresh = 0;
static DWORD g_lastRawMouse = 0;

// What kinds of input arrived while the menu was open; written to the log when it closes.
static volatile LONG g_cntRawMouse = 0, g_cntMouseMove = 0, g_cntKeyMsg = 0, g_cntClick = 0, g_cntWheel = 0, g_cntPolledKeys = 0;
static volatile LONG g_cntRawButtons = 0;   // real mouse buttons seen as raw input (the offline rehearsal uses it to know it was disturbed)
static volatile LONG g_cntLowMoves = 0, g_cntLowKeys = 0, g_cntLowButtons = 0;
static LONGLONG g_lowDistance = 0;

static float g_scale = 1.0f;
static int Px(int v) { return (int)(v * g_scale + 0.5f); }

#include "hold.inc"
#include "input.inc"
#include "convo.inc"
#include "visione.inc"
#include "scene.inc"
#include "heard.inc"
#include "auto.inc"
#include "play.inc"
#include "pages.inc"
#include "list.inc"

// ---------------------------------------------------------------------------
// Layout: everything follows the window's size
// ---------------------------------------------------------------------------
struct Layout
{
    int w, h, x0, rowH, barH, listY, listBottom, rows, edge, footerY;
    int titlePx;   // the height of the title's letters (0.4.0: Px(20), Px(18) at the narrowest sizes)
    RECT close, prev, next, tab[TabCount], filter, chip[3], scroll;
};

static int TextWidthPx(const char* s, int height, bool bold);   // draw.inc

static Layout LayoutFor(int w, int h)
{
    Layout L{};
    L.w = w;
    L.h = h;
    L.x0 = Px(22);
    L.rowH = Px(28);
    L.barH = Px(46);
    L.edge = Px(7);
    L.close = RECT{w - Px(42), Px(8), w - Px(10), Px(38)};
    // tabs: their natural width when there is room, narrower when not
    int natural[TabCount], sum = 0;
    for (int i = 0; i < TabCount; ++i)
    {
        natural[i] = TextWidthPx(kTabNames[i], Px(18), false) + Px(24);
        sum += natural[i];
    }
    // (0.4.0) the tabs start after the title, the mod's name, as wide as it is drawn (bold: draw.inc). Where that leaves the
    // tabs too little room for their names (the narrowest sizes), the title is drawn a little smaller instead.
    const int gap = Px(5);
    auto tabsFrom = [&](int titlePx) { return std::max(Px(108), L.x0 + TextWidthPx(kModName, titlePx, true) + Px(18)); };
    L.titlePx = Px(20);
    if (sum > w - Px(52) - tabsFrom(L.titlePx) - gap * (TabCount - 1)) L.titlePx = Px(18);
    const int tabsLeft = tabsFrom(L.titlePx), avail = std::max(Px(200), w - Px(52) - tabsLeft - gap * (TabCount - 1));
    int x = tabsLeft;
    for (int i = 0; i < TabCount; ++i)
    {
        const int tw = sum <= avail ? natural[i] : natural[i] * avail / sum;
        L.tab[i] = RECT{x, Px(8), x + tw, Px(38)};
        x += tw + gap;
    }
    // the bar under the tabs
    const int ty = Px(50), tb = Px(80);
    const int fw = std::max(Px(150), std::min(Px(300), w * 28 / 100));
    L.filter = RECT{L.x0, ty, L.x0 + fw, tb};
    // the quick choices: "Show" gets the most room, its longest choice is "Could play now"
    const int chipsLeft = L.filter.right + Px(10), countW = Px(96);
    const int room = w - chipsLeft - countW - Px(16) - 2 * Px(8);
    const int c0 = std::max(Px(110), std::min(Px(250), room * 40 / 100)), c1 = std::max(Px(96), std::min(Px(230), room * 31 / 100));
    const int c2 = std::max(Px(90), std::min(Px(210), room - c0 - c1));
    L.chip[0] = RECT{chipsLeft, ty, chipsLeft + c0, tb};
    L.chip[1] = RECT{L.chip[0].right + Px(8), ty, L.chip[0].right + Px(8) + c1, tb};
    L.chip[2] = RECT{L.chip[1].right + Px(8), ty, L.chip[1].right + Px(8) + c2, tb};
    L.prev = RECT{L.x0 + Px(84), ty, L.x0 + Px(114), tb};
    L.next = RECT{L.x0 + Px(374), ty, L.x0 + Px(404), tb};
    L.listY = Px(88);
    L.footerY = h - Px(84);
    L.listBottom = L.footerY - Px(6);
    L.rows = std::max(1, (L.listBottom - L.listY) / L.rowH);
    L.scroll = RECT{w - Px(17), L.listY, w - Px(9), L.listY + L.rows * L.rowH};
    return L;
}

static Layout GetLayout()
{
    const int w = g_menuRect.right - g_menuRect.left, h = g_menuRect.bottom - g_menuRect.top;
    if (w <= 0 || h <= 0) return LayoutFor(Px(kDefaultW), Px(kDefaultH));
    return LayoutFor(w, h);
}

enum Zone { ZoneNone = 0, ZoneClose, ZonePrev, ZoneNext, ZoneRow, ZoneTab, ZoneTitle, ZoneEdge, ZoneFilter, ZoneChip, ZoneScroll };
enum { EdgeLeft = 1, EdgeTop = 2, EdgeRight = 4, EdgeBottom = 8 };

// Expects g_lock (it looks at the list showing). *row: the visible row, a tab, a chip; *sub: which
// button on a row of buttons, or which edges.
static int HitTest(const Layout& L, POINT c, int* row, int* sub);

static void BarksFor(const Speaker* sp, const CastBark** list, int* n)
{
    const int cast = sp ? sp->cast : CastNone;
    if (cast == CastOongka) { *list = kBarksOongka; *n = (int)(sizeof(kBarksOongka) / sizeof(kBarksOongka[0])); }
    else if (cast == CastDamian) { *list = kBarksDamian; *n = (int)(sizeof(kBarksDamian) / sizeof(kBarksDamian[0])); }
    else { *list = kBarksKliff; *n = (int)(sizeof(kBarksKliff) / sizeof(kBarksKliff[0])); }
}

// The next functions expect g_lock to be held.
static void CurrentList(const CastBark** list, int* n)
{
    BarksFor(g_speakers.empty() ? nullptr : &g_speakers[g_speakerIdx], list, n);
}

static std::string KindName(const CastBark& b)
{
    std::string s = b.name;
    for (char& ch : s)
        if (ch == '_') ch = ' ';
    return s;
}

// The line kinds shown: indexes into the speaker's list, after the filter.
static void VisibleKinds(std::vector<int>& out)
{
    out.clear();
    const CastBark* list;
    int n;
    CurrentList(&list, &n);
    const std::string needle = Lower(g_kf);
    for (int i = 0; i < n; ++i)
        if (needle.empty() || Lower(KindName(list[i])).find(needle) != std::string::npos || Lower(list[i].sample).find(needle) != std::string::npos)
            out.push_back(i);
}

// Builds the Conversations list again and keeps the selection on the same line of the same entry.
static void AnchorSelection();
static void RebuildConvLines()
{
    if (!g_anchorSet) AnchorSelection();      // the selection may have been moved (Up, Down, a click) since the last build
    g_anchorSet = false;
    BuildConvLines(g_lines);
    if (g_lines.empty())
    {
        g_sel = 0;
        return;
    }
    int best = -1;
    for (size_t i = 0; i < g_lines.size(); ++i)
        if (g_lines[i].id == g_selId)
        {
            if (g_lines[i].sub == g_selSub) { best = (int)i; break; }
            if (best < 0 || g_lines[i].sub <= g_selSub) best = (int)i;   // the line itself is gone: the nearest one above
        }
    if (best >= 0) g_sel = best;
    g_sel = std::max(0, std::min(g_sel, (int)g_lines.size() - 1));
    g_selId = g_lines[g_sel].id;
    g_selSub = g_lines[g_sel].sub;
}

static void AnchorSelection()
{
    if (g_tab != TabConvs || g_lines.empty() || g_sel < 0 || g_sel >= (int)g_lines.size()) return;
    g_selId = g_lines[g_sel].id;
    g_selSub = g_lines[g_sel].sub;
}

static int VisibleRows()
{
    return GetLayout().rows;
}

static int RowCount()
{
    if (g_tab == TabConvs)
    {
        RebuildConvLines();
        return (int)g_lines.size();
    }
    if (g_tab != TabKinds) return PageRowCount(g_tab);
    std::vector<int> vis;
    VisibleKinds(vis);
    return (int)vis.size();
}

static void ClampSelection()
{
    const int n = RowCount(), rows = VisibleRows();
    g_sel = std::max(0, std::min(g_sel, n - 1));
    if (g_sel < g_top) g_top = g_sel;
    if (g_sel >= g_top + rows) g_top = g_sel - rows + 1;
    g_top = std::max(0, std::min(g_top, std::max(0, n - rows)));
    AnchorSelection();
}

static void SwitchTab(int tab)
{
    if (tab < 0 || tab >= TabCount || tab == g_tab) return;
    g_savedSel[g_tab] = g_sel;
    g_savedTop[g_tab] = g_top;
    g_tab = tab;
    g_tabChosen = true;
    g_filterFocus = false;
    g_sel = g_savedSel[tab];
    g_top = g_savedTop[tab];
    ClampSelection();
}

static void ChangeSpeaker(int step)
{
    if (g_speakers.empty()) return;
    const int ns = (int)g_speakers.size();
    g_speakerIdx = (g_speakerIdx + ns + step) % ns;
    g_sel = g_top = 0;
}

// ---- a kind of line said from the menu: handed to the game's thread. Anything it has not picked up
// after a short while is done by the menu thread instead, so a request can never silently disappear.
static GameJob* g_menuJob = nullptr;      // menu thread

static void CollectMenuJob()
{
    GameJob* j = g_menuJob;
    if (!j) return;
    if (j->state == JobReady && GetTickCount() - j->postedAt > 300 && JobTake(j))
    {
        JobRun(j);
        Log("  (carried out by the menu thread, because the game thread did not pick it up within 0.3 s)");
    }
    if (j->state != JobDone) return;
    {
        Guard lk(g_lock);
        strcpy_s(g_status, j->why);
    }
    JobFree(j);
    g_menuJob = nullptr;
    MarkDirty();
}

static void QueueSay(const Speaker& sp, const CastBark& bark)
{
    if (g_menuJob) CollectMenuJob();
    if (g_menuJob) return;               // the last one is still on its way
    GameJob* j = JobAlloc(JobSayKind);
    if (!j) return;
    j->sp = sp;
    j->bark = bark;
    g_menuJob = j;
    if (!JobPost(j) && JobTake(j)) JobRun(j);   // no game thread to hand it to: do it here
    CollectMenuJob();
}

// Says the selected line kind (or the one on the given row).
static void ActSay(int absoluteRow)
{
    Speaker sp;
    CastBark bark{};
    bool ok = false;
    {
        Guard lk(g_lock);
        std::vector<int> vis;
        VisibleKinds(vis);
        if (!g_speakers.empty() && !vis.empty())
        {
            const CastBark* list;
            int n;
            CurrentList(&list, &n);
            if (absoluteRow >= 0 && absoluteRow < (int)vis.size()) g_sel = absoluteRow;
            ClampSelection();
            sp = g_speakers[g_speakerIdx];
            bark = list[vis[std::max(0, std::min(g_sel, (int)vis.size() - 1))]];
            ok = true;
        }
    }
    MarkDirty();
    if (ok && g.ready) QueueSay(sp, bark);
}

static const Conversation* FindEntry(const std::string& id)   // expects g_lock: a conversation or a rotation
{
    for (const Conversation& c : g_convs)
        if (c.id == id) return &c;
    for (const Conversation& c : g_rotations)
        if (c.id == id) return &c;
    return nullptr;
}

// Plays the conversation (or stops it when it is the one playing).
static void ActPlay(const std::string& id)
{
    std::string name;
    bool playingThis = false, rotation = false;
    {
        Guard lk(g_lock);
        const Conversation* c = FindEntry(id);
        if (!c) return;
        name = c->name;
        rotation = c->isRotation;
        playingThis = g_play.active && g_play.conv.id == id;
        if (rotation) SetStatus("A rotation is not played by hand: 'As if its moment came' (Insert) lets it pick one of its dialogues");
    }
    if (rotation)
    {
        MarkDirty();
        return;
    }
    char msg[200] = {};
    if (playingThis) ConvStop("");
    else if (!ConvStart(id, msg, sizeof(msg), HowHand))
    {
        Guard lk(g_lock);
        // (0.8.0) no line's "only if" holds, or its first branch has no way that holds
        if (!strncmp(msg, "nothing to say: ", 16)) SetStatus("Not played: '%s' has nothing to say right now - %s", name.c_str(), msg + 16);
        else strcpy_s(g_status, msg);
    }
    Log("menu: conversation '%s' (%s) -> %s", name.c_str(), id.c_str(), playingThis ? "stop" : msg);
    MarkDirty();
}

static void ActTestFire(const std::string& id)       // expects g_lock
{
    g_testFire.push_back(id);
    SetStatus("Acting as if its moment came: its details and the Now list show what happens");
}

static void ActSwitch(const std::string& id)         // expects g_lock
{
    auto it = std::find(g_player.disabled.begin(), g_player.disabled.end(), id);
    const bool nowOff = it == g_player.disabled.end();
    if (nowOff) g_player.disabled.push_back(id);
    else g_player.disabled.erase(it);
    InterlockedExchange(&g_settingsDirty, 1);
    const Conversation* c = FindEntry(id);
    SetStatus("%s is now %s", c ? c->name.c_str() : id.c_str(), nowOff ? "switched off (it no longer starts by itself)" : "switched on again");
}

static void ToggleOpen(const std::string& id, int want)   // expects g_lock; want: 1 open, 0 close, -1 flip
{
    auto it = std::find(g_openIds.begin(), g_openIds.end(), id);
    const bool open = it != g_openIds.end();
    if (want == 1 && !open) g_openIds.push_back(id);
    else if ((want == 0 || want == -1) && open) g_openIds.erase(it);
    else if (want == -1 && !open) g_openIds.push_back(id);
    g_selId = id;
    g_selSub = -1;
    g_anchorSet = true;
    RebuildConvLines();
    ClampSelection();
}

// Enter, a click, or Left / Right on a row of the Now, Memory or Settings list.
static void ActPage(int tab, int absoluteRow, int step)
{
    std::string jump;
    {
        Guard lk(g_lock);
        if (absoluteRow >= 0 && absoluteRow < PageRowCount(tab)) g_sel = absoluteRow;
        ClampSelection();
        jump = PageActivate(tab, g_sel, step);
        if (!jump.empty() && FindEntry(jump))
        {
            // a play in the Now list: show that conversation, with its details
            g_cf = ConvFilter();
            g_filterFocus = false;
            SwitchTab(TabConvs);
            if (!HasId(g_openIds, jump)) g_openIds.push_back(jump);
            g_selId = jump;
            g_selSub = -1;
            g_anchorSet = true;
            RebuildConvLines();
            g_top = g_sel;
            ClampSelection();
        }
    }
    MarkDirty();
}

static DWORD g_lastActAt = 0;
static int g_lastActWhat = -1;
static bool g_testNoDebounce = false;   // offline checks only

// Enter or a click on a row (absoluteRow -1 means the selected row).
static void Activate(int absoluteRow)
{
    int tab, what;
    {
        Guard lk(g_lock);
        tab = g_tab;
        what = tab * 1000000 + g_speakerIdx * 10000 + (absoluteRow >= 0 ? absoluteRow : g_sel);
    }
    const DWORD now = GetTickCount();
    if (!g_testNoDebounce && what == g_lastActWhat && now - g_lastActAt < 350) return;
    g_lastActWhat = what;
    g_lastActAt = now;
    if (tab == TabConvs)
    {
        Guard lk(g_lock);
        RebuildConvLines();
        if (absoluteRow >= 0 && absoluteRow < (int)g_lines.size()) g_sel = absoluteRow;
        if (g_sel < (int)g_lines.size()) ToggleOpen(g_lines[g_sel].id, -1);
    }
    else if (tab == TabKinds) ActSay(absoluteRow);
    else ActPage(tab, absoluteRow, +1);
}

// ---- moving and resizing the window ----------------------------------------------------------------
struct Drag { int mode = 0; int edges = 0; POINT start{}; RECT rect0{}; int top0 = 0; bool changed = false; };
enum { DragNone = 0, DragMove, DragSize, DragScroll };
static Drag g_drag;                       // menu thread

static void PlaceMenu();

// The place in 1080-line pixels, from a rectangle on screen. Expects g_lock.
static void RememberPlace(const RECT& r)
{
    const float s = g_scale > 0 ? g_scale : 1.0f;
    g_place.has = true;
    g_place.left = (int)((r.left - g_gameRect.left) / s + 0.5f);
    g_place.top = (int)((r.top - g_gameRect.top) / s + 0.5f);
    g_place.width = (int)((r.right - r.left) / s + 0.5f);
    g_place.height = (int)((r.bottom - r.top) / s + 0.5f);
}

// Keeps a rectangle inside the game window, and at least the smallest size.
static RECT FitMenuRect(RECT r, bool keepRight, bool keepBottom)
{
    const RECT& gr = g_gameRect;
    const int gw = gr.right - gr.left, gh = gr.bottom - gr.top;
    if (gw <= 0 || gh <= 0) return r;
    const int minW = std::min(Px(kMinW), gw), minH = std::min(Px(kMinH), gh);
    int w = std::max(minW, std::min((int)(r.right - r.left), gw)), h = std::max(minH, std::min((int)(r.bottom - r.top), gh));
    // sized from the left or the top: the other side stays where it is, and the window cannot grow past the game's edge
    if (keepRight) w = std::max(minW, std::min(w, (int)(r.right - gr.left)));
    if (keepBottom) h = std::max(minH, std::min(h, (int)(r.bottom - gr.top)));
    int left = keepRight ? r.right - w : r.left, top = keepBottom ? r.bottom - h : r.top;
    left = std::max((int)gr.left, std::min(left, (int)gr.right - w));
    top = std::max((int)gr.top, std::min(top, (int)gr.bottom - h));
    return RECT{left, top, left + w, top + h};
}

static void ApplyMenuRect(const RECT& r)
{
    bool sized;
    {
        Guard lk(g_lock);
        sized = (r.right - r.left) != (g_menuRect.right - g_menuRect.left) || (r.bottom - r.top) != (g_menuRect.bottom - g_menuRect.top);
        g_menuRect = r;
        if (sized) ClampSelection();
    }
    if (g_menuWnd) SetWindowPos(g_menuWnd, HWND_TOPMOST, r.left, r.top, r.right - r.left, r.bottom - r.top, SWP_NOACTIVATE);
    MarkDirty();
}

// Ctrl + arrows (move) and Ctrl + Shift + arrows (size), 20 steps of a 1080-line screen at a time.
static void NudgeMenu(int dx, int dy, bool size)
{
    RECT r;
    {
        Guard lk(g_lock);
        r = g_menuRect;
    }
    const int sx = Px(20) * dx, sy = Px(20) * dy;
    if (size)
    {
        r.right += sx;
        r.bottom += sy;
    }
    else OffsetRect(&r, sx, sy);
    r = FitMenuRect(r, false, false);
    {
        Guard lk(g_lock);
        RememberPlace(r);
    }
    InterlockedExchange(&g_settingsDirty, 1);
    ApplyMenuRect(r);
    POINT p = g_ptr;
    if (!size) p = POINT{g_ptr.x + sx, g_ptr.y + sy};
    {
        Guard lk(g_lock);
        g_ptr.x = std::max(r.left + 2, std::min(p.x, r.right - 3));
        g_ptr.y = std::max(r.top + 2, std::min(p.y, r.bottom - 3));
    }
}

static void SetFilterText(const std::string& text)   // expects g_lock
{
    if (g_tab == TabConvs) g_cf.text = text;
    else g_kf = text;
    g_sel = 0;
    g_top = 0;
    if (g_tab == TabConvs)
    {
        g_selId.clear();
        g_selSub = -1;
        g_anchorSet = true;
        RebuildConvLines();
        g_sel = 0;
    }
    ClampSelection();
}

static bool FilterActive()   // expects g_lock
{
    if (g_tab == TabConvs) return !g_cf.text.empty() || g_cf.show || g_cf.trig >= 0 || !g_cf.pack.empty();
    if (g_tab == TabKinds) return !g_kf.empty();
    return false;
}

// The quick choices of the Conversations list: F2 what shows, F3 kind of start, F4 pack (Shift: back).
static void CycleChip(int chip, int step)   // expects g_lock
{
    if (chip == 0) g_cf.show = (g_cf.show + kShowCount + step) % kShowCount;
    else if (chip == 1)
    {
        std::vector<int> kinds;
        TriggerKindsInUse(kinds);
        kinds.insert(kinds.begin(), -1);
        size_t at = 0;
        for (size_t i = 0; i < kinds.size(); ++i)
            if (kinds[i] == g_cf.trig) at = i;
        g_cf.trig = kinds[(at + kinds.size() + step) % kinds.size()];
    }
    else
    {
        std::vector<std::string> packs;
        PacksInUse(packs);
        packs.insert(packs.begin(), "");
        size_t at = 0;
        for (size_t i = 0; i < packs.size(); ++i)
            if (packs[i] == g_cf.pack) at = i;
        g_cf.pack = packs[(at + packs.size() + step) % packs.size()];
    }
    RebuildConvLines();
    ClampSelection();
}

static void ClearFilters()   // expects g_lock
{
    if (g_tab == TabConvs) g_cf = ConvFilter();
    else g_kf.clear();
    g_filterFocus = false;
    if (g_tab == TabConvs) RebuildConvLines();
    ClampSelection();
}

// One key, after typing into the filter box has had its chance (OnKeyDown). Menu thread or the offline checks.
static void OnKey(int vk, bool shift = false)
{
    bool stop = false;
    int setting = 0, tabNow, sayRow = -2;
    std::string play;
    {
        Guard lk(g_lock);
        const int n = RowCount(), rows = VisibleRows();
        tabNow = g_tab;
        const ConvLine* line = g_tab == TabConvs && g_sel >= 0 && g_sel < (int)g_lines.size() ? &g_lines[g_sel] : nullptr;
        const std::string id = line ? line->id : "";
        switch (vk)
        {
        case VK_UP: if (n > 0) g_sel = (g_sel + n - 1) % n; break;
        case VK_DOWN: if (n > 0) g_sel = (g_sel + 1) % n; break;
        case VK_PRIOR: g_sel = std::max(0, g_sel - rows); g_top = std::max(0, g_top - rows); break;
        case VK_NEXT: g_sel = std::min(n - 1, g_sel + rows); g_top = std::min(std::max(0, n - rows), g_top + rows); break;
        case VK_HOME: g_sel = 0; break;
        case VK_LEFT:
            if (g_tab == TabKinds) ChangeSpeaker(-1);
            else if (g_tab == TabConvs)
            {
                if (line && (line->sub >= 0 || line->open)) ToggleOpen(id, 0);
            }
            else setting = -1;
            break;
        case VK_RIGHT:
            if (g_tab == TabKinds) ChangeSpeaker(+1);
            else if (g_tab == TabConvs)
            {
                if (line && line->sub < 0 && !line->open) ToggleOpen(id, 1);
            }
            else setting = +1;
            break;
        case VK_RETURN:
            if (g_tab == TabConvs || g_tab == TabKinds) sayRow = -1;   // open / close the details, or say the line kind
            else setting = 2;
            break;
        case VK_SPACE:
            if (g_tab == TabConvs) play = id;
            else if (g_tab == TabKinds) sayRow = -1;
            else setting = 2;
            break;
        case VK_INSERT:     // act as if the selected conversation's moment had come
            if (!id.empty()) ActTestFire(id);
            break;
        case VK_DELETE:     // switch the selected conversation off / on for automatic play
            if (!id.empty()) ActSwitch(id);
            break;
        case VK_F2: case VK_F3: case VK_F4:
            if (g_tab == TabConvs) CycleChip(vk - VK_F2, shift ? -1 : +1);
            break;
        case VK_TAB: SwitchTab((g_tab + (shift ? TabCount - 1 : 1)) % TabCount); break;
        case VK_BACK: stop = true; break;
        case VK_ESCAPE:
            if (FilterActive() || g_filterFocus) ClearFilters();
            else InterlockedExchange(&g_wantClose, 1);
            break;
        default: return;
        }
        ClampSelection();
    }
    MarkDirty();
    if (sayRow != -2) Activate(-1);
    if (setting == 2) Activate(-1);
    else if (setting) ActPage(tabNow, -1, setting);
    if (!play.empty()) ActPlay(play);
    if (stop) ConvStop("");
}

// ---- typing --------------------------------------------------------------------------------------
static bool g_modShift = false, g_modCtrl = false;   // as seen through the low-level hook (menu thread)

static bool ShiftDown() { return g_modShift || (GetAsyncKeyState(VK_SHIFT) & 0x8000) != 0; }
static bool CtrlDown() { return g_modCtrl || (GetAsyncKeyState(VK_CONTROL) & 0x8000) != 0; }

static void AppendUtf8(std::string& s, wchar_t ch)
{
    char buf[8];
    const int n = WideCharToMultiByte(CP_UTF8, 0, &ch, 1, buf, sizeof(buf), nullptr, nullptr);
    if (n > 0) s.append(buf, n);
}

static void PopUtf8(std::string& s)
{
    while (!s.empty())
    {
        const unsigned char c = (unsigned char)s.back();
        s.pop_back();
        if ((c & 0xC0) != 0x80) break;
    }
}

// A typed character into the filter box (Conversations, Line kinds). Menu thread or the offline checks.
static void OnChar(wchar_t ch)
{
    {
        Guard lk(g_lock);
        if (g_tab != TabConvs && g_tab != TabKinds) return;
        std::string text = g_tab == TabConvs ? g_cf.text : g_kf;
        if (text.size() >= 40) return;
        AppendUtf8(text, ch);
        g_filterFocus = true;
        SetFilterText(text);
    }
    MarkDirty();
}

static int KeyToChar(int vk, int scan, bool shift, wchar_t* out)
{
    BYTE ks[256] = {};
    if (shift) ks[VK_SHIFT] = ks[VK_LSHIFT] = 0x80;
    if (GetKeyState(VK_CAPITAL) & 1) ks[VK_CAPITAL] = 1;
    const HKL hkl = GetKeyboardLayout(g_hookThread);
    if (!scan) scan = (int)MapVirtualKeyExW(vk, MAPVK_VK_TO_VSC, hkl);
    return ToUnicodeEx((UINT)vk, (UINT)scan, ks, out, 4, 4 /* leave the keyboard state alone */, hkl);
}

// One key pressed, as the low-level hook (or the key reader) saw it. Menu thread.
static void OnKeyDown(int vk, int scan, bool repeated = false)
{
    if (vk == VK_SHIFT || vk == VK_LSHIFT || vk == VK_RSHIFT) { g_modShift = true; return; }
    if (vk == VK_CONTROL || vk == VK_LCONTROL || vk == VK_RCONTROL) { g_modCtrl = true; return; }
    InterlockedIncrement(&g_cntPolledKeys);
    if (vk == VK_END)
    {
        InterlockedExchange(&g_wantClose, 1);
        return;
    }
    const bool shift = ShiftDown();
    if (CtrlDown())
    {
        const int dx = vk == VK_LEFT ? -1 : vk == VK_RIGHT ? 1 : 0, dy = vk == VK_UP ? -1 : vk == VK_DOWN ? 1 : 0;
        if (dx || dy) NudgeMenu(dx, dy, shift);
        return;
    }
    int tab;
    bool focus, active;
    {
        Guard lk(g_lock);
        tab = g_tab;
        focus = g_filterFocus;
        active = FilterActive();
    }
    if (tab == TabConvs || tab == TabKinds)
    {
        wchar_t ch[4] = {};
        const int n = KeyToChar(vk, scan, shift, ch);
        if (n == 1 && ch[0] >= 32 && ch[0] != 127 && (focus || ch[0] != L' '))
        {
            OnChar(ch[0]);
            return;
        }
        if (focus || active)
        {
            if (vk == VK_BACK)
            {
                {
                    Guard lk(g_lock);
                    std::string text = tab == TabConvs ? g_cf.text : g_kf;
                    if (!text.empty())
                    {
                        PopUtf8(text);
                        SetFilterText(text);
                    }
                    if (text.empty()) g_filterFocus = false;
                }
                MarkDirty();
                return;
            }
            if (focus && (vk == VK_RETURN || vk == VK_DOWN))
            {
                {
                    Guard lk(g_lock);
                    g_filterFocus = false;
                }
                MarkDirty();
                return;
            }
        }
    }
    // Text entry above still repeats spaces. A held Play/Stop shortcut must
    // not cancel and restart the same dialogue on every Windows key repeat.
    if (repeated && vk == VK_SPACE) return;
    OnKey(vk, shift);
}

static void OnKeyUp(int vk)
{
    if (vk == VK_SHIFT || vk == VK_LSHIFT || vk == VK_RSHIFT) g_modShift = false;
    if (vk == VK_CONTROL || vk == VK_LCONTROL || vk == VK_RCONTROL) g_modCtrl = false;
}

// ---- the pointer -----------------------------------------------------------------------------------
static void UpdateHover()
{
    const Layout L = GetLayout();
    Guard lk(g_lock);
    POINT c{g_ptr.x - g_menuRect.left, g_ptr.y - g_menuRect.top};
    int row = -1, sub = -1;
    g_hoverZone = HitTest(L, c, &row, &sub);
    g_hoverRow = row;
    g_hoverSub = sub;
}

static void DragTo(POINT p);

static void MovePointerTo(POINT screen)
{
    {
        Guard lk(g_lock);
        // while moving or resizing, the pointer may go anywhere over the game; otherwise it stays on the menu
        const RECT& r = g_drag.mode == DragMove || g_drag.mode == DragSize ? g_gameRect : g_menuRect;
        g_ptr.x = std::max(r.left + 2, std::min(screen.x, r.right - 3));
        g_ptr.y = std::max(r.top + 2, std::min(screen.y, r.bottom - 3));
    }
    if (g_drag.mode) DragTo(g_ptr);
    UpdateHover();
    MarkDirty();
}

// Raw mouse movement, in the mouse's own counts (the game's message queue). Parts of a pixel are carried over.
static void OnPointerDelta(float dx, float dy)
{
    POINT p;
    {
        Guard lk(g_lock);
        g_ptrFracX += dx * g_scale;
        g_ptrFracY += dy * g_scale;
        const int ix = (int)g_ptrFracX, iy = (int)g_ptrFracY;
        g_ptrFracX -= ix;
        g_ptrFracY -= iy;
        p = POINT{g_ptr.x + ix, g_ptr.y + iy};
    }
    MovePointerTo(p);
}

// Movement from the low-level hook: screen pixels, as the desktop pointer would have moved.
static void OnPointerMove(int dx, int dy)
{
    InterlockedIncrement(&g_cntLowMoves);
    g_lowDistance += abs(dx) + abs(dy);
    MovePointerTo(POINT{g_ptr.x + dx, g_ptr.y + dy});
}

static void DragTo(POINT p)
{
    const int dx = p.x - g_drag.start.x, dy = p.y - g_drag.start.y;
    if (g_drag.mode == DragScroll)
    {
        const Layout L = GetLayout();
        Guard lk(g_lock);
        const int n = RowCount(), rows = L.rows;
        const int track = L.scroll.bottom - L.scroll.top;
        if (n > rows && track > 0)
        {
            g_top = std::max(0, std::min(n - rows, g_drag.top0 + (int)((long long)dy * n / track)));
            g_sel = std::max(g_top, std::min(g_sel, g_top + rows - 1));
            AnchorSelection();
        }
        return;
    }
    RECT r = g_drag.rect0;
    if (g_drag.mode == DragMove) OffsetRect(&r, dx, dy);
    else
    {
        if (g_drag.edges & EdgeLeft) r.left += dx;
        if (g_drag.edges & EdgeRight) r.right += dx;
        if (g_drag.edges & EdgeTop) r.top += dy;
        if (g_drag.edges & EdgeBottom) r.bottom += dy;
    }
    r = FitMenuRect(r, g_drag.mode == DragSize && (g_drag.edges & EdgeLeft), g_drag.mode == DragSize && (g_drag.edges & EdgeTop));
    if (!EqualRect(&r, &g_menuRect))
    {
        {
            Guard lk(g_lock);
            RememberPlace(r);
        }
        g_drag.changed = true;
        ApplyMenuRect(r);
    }
}

static void OnClick(bool right = false);

// A mouse button pressed or let go of. Menu thread or the offline checks.
static void OnButton(int btn, bool down)
{
    if (btn == 0 && !down)
    {
        if (g_drag.changed) InterlockedExchange(&g_settingsDirty, 1);
        const bool wasDrag = g_drag.mode == DragMove || g_drag.mode == DragSize;
        g_drag = Drag();
        if (wasDrag) MovePointerTo(g_ptr);   // back inside the menu
        return;
    }
    if (!down) return;
    InterlockedIncrement(&g_cntLowButtons);
    if (btn == 1)
    {
        OnClick(true);
        return;
    }
    if (btn != 0) return;
    UpdateHover();
    int zone, row, sub;
    {
        Guard lk(g_lock);
        zone = g_hoverZone;
        row = g_hoverRow;
        sub = g_hoverSub;
    }
    if (zone == ZoneTitle || zone == ZoneEdge)
    {
        g_drag = Drag();
        g_drag.mode = zone == ZoneTitle ? DragMove : DragSize;
        g_drag.edges = sub;
        g_drag.start = g_ptr;
        g_drag.rect0 = g_menuRect;
        MarkDirty();
        return;
    }
    if (zone == ZoneScroll && row == 1)
    {
        g_drag = Drag();
        g_drag.mode = DragScroll;
        g_drag.start = g_ptr;
        Guard lk(g_lock);
        g_drag.top0 = g_top;
        return;
    }
    OnClick();
}

static void OnClick(bool right)
{
    UpdateHover();
    int zone, row, sub, top, count, tab;
    std::string play, id;
    int action = -1;
    bool activate = false;
    {
        Guard lk(g_lock);
        zone = g_hoverZone;
        row = g_hoverRow;
        sub = g_hoverSub;
        top = g_top;
        tab = g_tab;
        if (right)
        {
            if (zone == ZoneChip && tab == TabConvs) CycleChip(row, -1);
            MarkDirty();
            return;
        }
        if (g_tab == TabKinds && zone == ZonePrev) ChangeSpeaker(-1);
        if (g_tab == TabKinds && zone == ZoneNext) ChangeSpeaker(+1);
        if (zone == ZoneTab) SwitchTab(row);
        if (zone == ZoneFilter) g_filterFocus = true;
        else if (zone != ZoneNone) g_filterFocus = false;
        if (zone == ZoneChip && tab == TabConvs) CycleChip(row, +1);
        if (zone == ZoneScroll)
        {
            // a click on the track above or below the thumb turns a page
            const int rows = VisibleRows();
            const int n = RowCount();
            g_top = std::max(0, std::min(std::max(0, n - rows), g_top + (row == 0 ? -rows : rows)));
            g_sel = std::max(g_top, std::min(g_sel, g_top + rows - 1));
            ClampSelection();
        }
        count = RowCount();
        if (zone == ZoneRow && row >= 0 && top + row < count)
        {
            if (tab == TabConvs)
            {
                const ConvLine& l = g_lines[top + row];
                g_sel = top + row;
                AnchorSelection();
                id = l.id;
                if (l.kind == LButtons)
                {
                    if (sub >= 0 && sub < (int)l.actions.size()) action = l.actions[sub];
                }
                else if (l.kind == LEntry) ToggleOpen(id, -1);
            }
            else activate = true;
        }
        if (action == BtnTest) ActTestFire(id);
        if (action == BtnSwitch) ActSwitch(id);
        if (action == BtnPlay) play = id;
    }
    if (zone == ZoneClose) InterlockedExchange(&g_wantClose, 1);
    if (activate) Activate(top + row);
    if (!play.empty()) ActPlay(play);
    MarkDirty();
}

static void OnWheel(int delta)
{
    InterlockedIncrement(&g_cntWheel);
    Guard lk(g_lock);
    const int n = RowCount(), rows = VisibleRows();
    const int step = delta > 0 ? -3 : 3;
    g_top = std::max(0, std::min(g_top + step, std::max(0, n - rows)));
    g_sel = std::max(g_top, std::min(g_sel, g_top + rows - 1));
    ClampSelection();
    MarkDirty();
}

#include "draw.inc"

// Menu thread only: the game window's inside, the scale, and where the menu goes.
static void PlaceMenu()
{
    if (!g_gameWnd || !g_menuWnd) return;
    RECT rc;
    GetClientRect(g_gameWnd, &rc);
    POINT tl{rc.left, rc.top};
    ClientToScreen(g_gameWnd, &tl);
    const int cw = rc.right - rc.left, ch = rc.bottom - rc.top;
    g_gameRect = RECT{tl.x, tl.y, tl.x + cw, tl.y + ch};
    g_scale = std::max(0.8f, std::min(2.5f, ch / 1080.0f));
    if (g_drag.mode == DragMove || g_drag.mode == DragSize) return;
    MenuPlace place;
    {
        Guard lk(g_lock);
        place = g_place;
    }
    RECT want;
    if (place.has) want = RECT{tl.x + Px(place.left), tl.y + Px(place.top), tl.x + Px(place.left) + Px(place.width), tl.y + Px(place.top) + Px(place.height)};
    else
    {
        want.left = tl.x + Px(48);
        want.top = tl.y + (ch - Px(kDefaultH)) / 2;
        want.right = want.left + Px(kDefaultW);
        want.bottom = want.top + Px(kDefaultH);
    }
    want = FitMenuRect(want, false, false);
    bool moved, first;
    {
        Guard lk(g_lock);
        moved = !EqualRect(&want, &g_menuRect);
        first = g_menuRect.right == g_menuRect.left;
    }
    if (moved)
    {
        ApplyMenuRect(want);
        Guard lk(g_lock);
        if (first || !PtInRect(&want, g_ptr)) g_ptr = POINT{want.left + (want.right - want.left) / 2, want.top + Px(88) + Px(14)};
    }
    if (moved || !IsWindowVisible(g_menuWnd))
        SetWindowPos(g_menuWnd, HWND_TOPMOST, want.left, want.top, want.right - want.left, want.bottom - want.top, SWP_NOACTIVATE | SWP_SHOWWINDOW);
}

// Background thread (and the offline checks).
static void RefreshSpeakers()
{
    g_lastRefresh = GetTickCount();
    if (!g.ready) return;
    std::vector<Speaker> fresh;
    char problem[200] = {};
    if (!BuildSpeakers(fresh, problem, sizeof(problem))) fresh.clear();
    Guard lk(g_lock);
    const uint32_t keepKey = g_speakers.empty() ? 0 : g_speakers[g_speakerIdx].key;
    g_speakers.swap(fresh);
    strcpy_s(g_listProblem, problem);
    g_speakerIdx = 0;
    for (size_t i = 0; i < g_speakers.size(); ++i)
        if (g_speakers[i].key == keepKey) g_speakerIdx = (int)i;
    ClampSelection();
    MarkDirty();
}

// Menu thread, every tick: what is kept from the game. Keys only while the menu is open and the game is in front; the
// mouse only while, in addition, the menu's own mouse hook is really on. The hooks themselves are only on while the menu
// is open and the game is in front (alt-tab, a minimised game, a closed menu: all off at once).
static bool g_mouseNoteShown = false;
static void ApplyFocus(bool gameFocused)
{
    const bool on = g_open && gameFocused;
    InterlockedExchange(&llin::swallow, on && llin::thread ? 1 : 0);
    InterlockedExchange(&g_keepKeys, on ? 1 : 0);
    InterlockedExchange(&g_keepMouse, on && llin::mouseOn ? 1 : 0);
    if (g_open) LowLevelWant(gameFocused);
    // the menu cannot have the mouse: say so once per opening (the keyboard still works)
    if (on && llin::tid && !llin::mouseOn && GetTickCount() - g_lowAskedAt > 700 && !g_mouseNoteShown)
    {
        g_mouseNoteShown = true;
        Guard lk(g_lock);
        SetStatus("The mouse stays with the game: Windows did not let the menu have it (error %ld). The keyboard works: arrows, Enter, Esc, End.",
                  (long)g_lowErrMouse);
        MarkDirty();
    }
}

// Menu thread only.
static void SetOpen(bool open)
{
    if (open)
    {
        FollowGameWindow();
        int count;
        {
            Guard lk(g_lock);
            count = (int)g_speakers.size();
            if (!g_tabChosen)   // until the player picks a list: conversations when there are any
            {
                SwitchTab(g_convs.empty() ? TabKinds : TabConvs);
                g_tabChosen = false;
            }
            g_filterFocus = false;
        }
        if (!count || GetTickCount() - g_lastRefresh > 3000) InterlockedExchange(&g_speakersDirty, 1);   // the background thread refreshes it
        g_drag = Drag();
        g_modShift = g_modCtrl = false;
        llin::ring.Clear();
        g_msgRing.Clear();
        InterlockedExchange(&g_rawDx, 0);
        InterlockedExchange(&g_rawDy, 0);
        g_lowDistance = 0;
        LowLevelWant(true);
        PlaceMenu();
        UpdateHover();
        g_open = true;
        InterlockedExchange(&g_liveDirty, 1);
        Log("menu opened (%d speaker(s), last list built in %.2f ms, game window watch %s, low-level hooks asked for)", count, g_lastRefreshMs,
            InputWatchInstalled() ? "on" : "OFF");
    }
    else
    {
        g_open = false;
        g_mouseNoteShown = false;
        LowLevelWant(false);
        InterlockedExchange(&g_keepMouse, 0);
        InterlockedExchange(&g_keepKeys, 0);
        g_drag = Drag();
        ShowWindow(g_menuWnd, SW_HIDE);
        Log("menu closed; while open: low-level hooks %s/%s - mouse moves %ld (%lld pixels), clicks %ld, keys %ld; from the game's queue: raw mouse %ld, "
            "mouse-move messages %ld, key messages kept from the game %ld; wheel %ld",
            llin::mouseOn ? "mouse" : "-", llin::keyOn ? "keyboard" : "-", InterlockedExchange(&g_cntLowMoves, 0), g_lowDistance,
            InterlockedExchange(&g_cntLowButtons, 0), InterlockedExchange(&g_cntPolledKeys, 0), InterlockedExchange(&g_cntRawMouse, 0),
            InterlockedExchange(&g_cntMouseMove, 0), InterlockedExchange(&g_cntKeyMsg, 0), InterlockedExchange(&g_cntWheel, 0));
        InterlockedExchange(&g_cntClick, 0);
    }
    MarkDirty();
}

#include "bridge.inc"

// The menu's own keyboard reading by key states: the END key while the menu is closed, and every key
// when the low-level keyboard hook could not be installed.
struct PolledKey { int vk; bool repeat; bool down; DWORD since; DWORD lastRepeat; };
static PolledKey g_polled[] = {{VK_UP, true}, {VK_DOWN, true}, {VK_PRIOR, true}, {VK_NEXT, true}, {VK_LEFT, false}, {VK_RIGHT, false},
                               {VK_RETURN, false}, {VK_ESCAPE, false}, {VK_HOME, false}, {VK_TAB, false}, {VK_BACK, true}, {VK_INSERT, false},
                               {VK_DELETE, false}, {VK_SPACE, false}, {VK_F2, false}, {VK_F3, false}, {VK_F4, false},
                               {'A'}, {'B'}, {'C'}, {'D'}, {'E'}, {'F'}, {'G'}, {'H'}, {'I'}, {'J'}, {'K'}, {'L'}, {'M'}, {'N'}, {'O'}, {'P'},
                               {'Q'}, {'R'}, {'S'}, {'T'}, {'U'}, {'V'}, {'W'}, {'X'}, {'Y'}, {'Z'},
                               {'0'}, {'1'}, {'2'}, {'3'}, {'4'}, {'5'}, {'6'}, {'7'}, {'8'}, {'9'}};
static PolledKey g_endKey = {VK_END, false};

static bool Pressed(PolledKey& k)
{
    const bool down = (GetAsyncKeyState(k.vk) & 0x8000) != 0;
    const DWORD now = GetTickCount();
    bool fire = false;
    if (down && !k.down)
    {
        fire = true;
        k.since = k.lastRepeat = now;
    }
    else if (down && k.repeat && now - k.since > 380 && now - k.lastRepeat > 55)
    {
        fire = true;
        k.lastRepeat = now;
    }
    k.down = down;
    return fire;
}

// Background work that must never be in the way of the menu: keeping the list of speakers fresh
// and exchanging files with the web tool.
static volatile LONG g_workerStop = 0;
static volatile LONG g_testStallWorkerMs = 0;   // offline checks: the background thread stops answering for a while

// Reads the situation and lets the automatic player decide. Background thread, four times a second.
static DWORD g_lastAutoTick = 0;

// `soon`: someone in the game just said something, an answer to it is due (heard.inc), a cutscene begins or a dialogue's moment in it
// is near (0.6.0) - a round now, whatever the last one's time.
static void AutoTick(bool force, bool soon = false)
{
    const DWORD real = GetTickCount();
    if (!force && !soon && real - g_lastAutoTick < 250) return;
    g_lastAutoTick = real;
    if (!g.ready || !g_sense.resolved) return;
    std::vector<Speaker> speakers;
    Situation before;
    {
        Guard lk(g_lock);
        speakers = g_speakers;
        before = g_now;
    }
    Situation s;
    const DWORD realNow = ConvNow();
    LARGE_INTEGER t0, t1, freq;
    QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&t0);
    SenseRead(s, speakers, realNow);
    HearTick();             // what was said in the game since the last reading (heard.inc)
    s.heard.swap(g_heardNew);
    // a Visione memory: begun, which one, over (visione.inc); it holds like a cutscene
    VisioneTick(s, realNow);
    SceneTick(s, realNow);  // the scenes of the game that run here (scene.inc)
    TestTick(s, realNow);   // a cutscene being tried out (play.inc)
    CutTick(s, realNow);    // ... and a cutscene of one that ended
    // the game's own talk (a story line counts unless the line on screen is ours), then the game standing still: CDBanter
    // holds for either (hold.inc)
    {
        Guard lk(g_lock);
        const bool ours = OurLineOnScreen(s);
        NoteSceneFight(s, realNow);
        NoteScenePlay(s, realNow, ScenePlayWanted(g_dir, s), ours);
        s.talk = GameTalkKind(s, ours);
    }
    HoldTalkTick(s);
    HoldTick(true);
    HoldIntoSituation(s);
    // the automatic player counts on the play clock: it stands still while CDBanter holds (the game paused, in a menu, on
    // the map, loading, or its own talk has the floor) and while the player is not in the world, so every timer and wait of
    // the automatic player stands still then
    const DWORD now = PlayClockTick(s, realNow);
    QueryPerformanceCounter(&t1);
    const double ms = (t1.QuadPart - t0.QuadPart) * 1000.0 / freq.QuadPart;
    static DWORD lastTimingLog = 0;
    static bool firstInWorld = true;
    if ((s.inWorld && firstInWorld) || (ms > 15.0 && real - lastTimingLog > 60000))
    {
        if (s.inWorld) firstInWorld = false;
        lastTimingLog = real;
        Log("situation: one reading took %.1f ms", ms);
    }
    LogSituationChanges(before, s);
    {
        Guard lk(g_lock);
        g_now = s;
    }
    DirectorTick(g_dir, s, now);
    // what each conversation would do right now, and what comes up next: every round while the menu is open, else
    // once a second (the web tool's state file shows "Coming up"; with 10,000 conversations this costs about 4 ms)
    static DWORD lastLive = 0;
    if (g_open || InterlockedExchange(&g_liveDirty, 0) || real - lastLive >= 1000 || force)
    {
        lastLive = real;
        BuildLive(g_dir, s, now, speakers);
        Guard lk(g_lock);
        BuildComing(g_dir, now);
    }
    MemorySaveIfDirty();
    if (InterlockedExchange(&g_settingsDirty, 0)) SaveSettings();
    if (g_open) MarkDirty();
}

// The memory a line call on the game's thread reads, besides what a reading of the situation reads: each speaker's
// parts, the dialogue manager. Read during a rebuild of the shared copy of readable memory, so it is in the copy.
static void TouchLineMemory()
{
    std::vector<Speaker> speakers;
    {
        Guard lk(g_lock);
        speakers = g_speakers;
    }
    for (const Speaker& sp : speakers)
        if (FindActorByKey(sp.key) == sp.actor) MissingPart(sp.actor);
    DialogManager();
    ReadHoldRaw();          // what hold.inc reads on the menu thread: the hub, the UI manager, the loading object, the map object
}

static DWORD g_regionCopyAt = 0;

// Background thread: is it time to rebuild the shared copy of readable memory? Every 30 seconds, and soon after a read
// it vouched for failed (at most every 2 seconds then).
static bool RegionCopyDue(DWORD now)
{
    return !g_regionCopyAt || now - g_regionCopyAt >= 30000 || (rsnap::stale && now - g_regionCopyAt >= 2000);
}

static DWORD WINAPI WorkerThread(LPVOID)
{
    while (!g_workerStop)
    {
        // while a dialogue waits for what someone says, or for a moment in a cutscene (0.6.0), the game's lines and its cutscene
        // are looked at every 15 ms in between
        bool soon = false;
        if ((g_hearWanted || g_cutWanted) && g.ready && g_sense.resolved)
            for (int i = 0; i < 7 && !soon; ++i)
            {
                Sleep(15);
                const bool begins = g_cutWanted && CutPeek(), said = HearTick();
                soon = begins || (said && (g_hearWanted || g_cutLive)) || HeardDue();
            }
        else Sleep(100);
        if (const LONG stall = InterlockedExchange(&g_testStallWorkerMs, 0)) Sleep((DWORD)stall);
        LogFlushRing();
        InputStatsTick(false);
        if (!g.ready) continue;
        const DWORD now = GetTickCount();
        const bool rebuild = RegionCopyDue(now);
        if (rebuild) BeginRegionCopy();
        const bool dirty = InterlockedExchange(&g_speakersDirty, 0) != 0;
        if (dirty || rebuild || now - g_lastRefresh > (g_open ? 1500u : 2500u)) RefreshSpeakers();
        LoadConversations(false);
        AutoTick(rebuild, soon);
        if (rebuild)
        {
            TouchLineMemory();
            EndRegionCopy();
            g_regionCopyAt = now ? now : 1;
        }
        BridgeTick(false);
    }
    LogFlushRing();
    return 0;
}

static DWORD g_lastPlace = 0, g_lastFollow = 0;
static bool g_testIgnoreFocus = false;   // offline checks only
static bool g_testNoKeyboard = false;    // offline checks only: do not read the real keyboard
static DWORD g_lastClickAt = 0, g_lastWheelAt = 0;
static int g_lastClickWhat = 0, g_lastWheelWhat = 0;

// The same click or wheel step can arrive twice from the game's queue (as a plain message and inside raw input).
static bool Fresh(DWORD* last, int* lastWhat, int what, DWORD windowMs)
{
    const DWORD now = GetTickCount();
    if (*lastWhat == what && now - *last < windowMs) return false;
    *last = now;
    *lastWhat = what;
    return true;
}

// Turns what the hooks handed over into menu actions, in the order it happened. Menu thread.
static void ProcessInput()
{
    InEvt e;
    int dx = 0, dy = 0;
    auto flush = [&]() {
        if (dx || dy) OnPointerMove(dx, dy);
        dx = dy = 0;
    };
    while (llin::ring.Pop(e))
    {
        switch (e.type)
        {
        case EvMove: dx += e.dx; dy += e.dy; break;
        case EvMoveTo: flush(); MovePointerTo(POINT{e.dx, e.dy}); break;
        case EvBtnDown: flush(); OnButton(e.btn, true); break;
        case EvBtnUp: flush(); OnButton(e.btn, false); break;
        case EvWheel: flush(); OnWheel(e.wheel); break;
        case EvKeyDown:
        case EvKeyRepeat: flush(); InterlockedIncrement(&g_cntLowKeys); OnKeyDown(e.vk, e.scan, e.type == EvKeyRepeat); break;
        case EvKeyUp: OnKeyUp(e.vk); break;
        }
    }
    flush();
    // from the game's message queue: only used when the low-level mouse hook is not there
    const LONG rdx = InterlockedExchange(&g_rawDx, 0), rdy = InterlockedExchange(&g_rawDy, 0);
    bool cursorMoved = false;
    while (g_msgRing.Pop(e))
    {
        if (llin::mouseOn) continue;
        if (e.type == EvCursorMoved) cursorMoved = true;
        else if (e.type == EvBtnDown && Fresh(&g_lastClickAt, &g_lastClickWhat, 1, 60))
        {
            InterlockedIncrement(&g_cntClick);
            OnClick();
        }
        else if (e.type == EvWheel && Fresh(&g_lastWheelAt, &g_lastWheelWhat, 1, 30)) OnWheel(e.wheel);
    }
    if (!llin::mouseOn)
    {
        if (rdx || rdy)
        {
            g_lastRawMouse = GetTickCount();
            OnPointerDelta((float)rdx, (float)rdy);
        }
        else if (cursorMoved && GetTickCount() - g_lastRawMouse > 250)
        {
            POINT p;
            if (GetCursorPos(&p)) MovePointerTo(p);
        }
    }
}

static void Tick()
{
    const DWORD now = GetTickCount();
    if (now - g_lastFollow > 500)
    {
        g_lastFollow = now;
        FollowGameWindow();
    }
    CollectMenuJob();
    ConvTick();
    if (InterlockedExchange(&g_playDirty, 0))
    {
        InterlockedExchange(&g_stateDirty, 1);
        MarkDirty();
    }

    HWND fg = GetForegroundWindow();
    DWORD pid = 0;
    if (fg) GetWindowThreadProcessId(fg, &pid);
    // the game counts as in front when one of its windows is, and its main window is not minimised
    const bool gameFocused = g_testIgnoreFocus || (pid == GetCurrentProcessId() && !(g_gameWnd && IsIconic(g_gameWnd)));
    const bool hookedKeys = llin::keyOn != 0;
    const bool endPressed = !g_testNoKeyboard && Pressed(g_endKey);
    bool keys[sizeof(g_polled) / sizeof(g_polled[0])] = {};
    if (!g_testNoKeyboard && g_open && !hookedKeys)
        for (size_t i = 0; i < sizeof(g_polled) / sizeof(g_polled[0]); ++i) keys[i] = Pressed(g_polled[i]);
    if (endPressed && gameFocused && (!g_open || !hookedKeys))
    {
        SetOpen(!g_open);
        return;
    }
    if (InterlockedExchange(&g_wantClose, 0) && g_open) SetOpen(false);
    ApplyFocus(gameFocused);
    static DWORD lastBanner = 0;
    if (now - lastBanner > 250)
    {
        lastBanner = now;
        BannerTick(gameFocused);
    }
    if (!g_open)
    {
        llin::ring.Clear();
        g_msgRing.Clear();
        return;
    }
    if (!gameFocused)
    {
        if (IsWindowVisible(g_menuWnd)) ShowWindow(g_menuWnd, SW_HIDE);
        llin::ring.Clear();
        return;
    }
    if (now - g_lastPlace > 400 || !IsWindowVisible(g_menuWnd))
    {
        g_lastPlace = now;
        PlaceMenu();
    }
    ProcessInput();
    for (size_t i = 0; i < sizeof(g_polled) / sizeof(g_polled[0]); ++i)
        if (keys[i]) OnKeyDown(g_polled[i].vk, 0);
    if (InterlockedExchange(&g_wantClose, 0) && g_open) SetOpen(false);
    if (InterlockedExchange(&g_dirty, 0)) InvalidateRect(g_menuWnd, nullptr, FALSE);
}

static LRESULT CALLBACK MenuWndProc(HWND wnd, UINT msg, WPARAM wp, LPARAM lp)
{
    switch (msg)
    {
    case WM_PAINT:
        PaintMenu(wnd, nullptr);
        return 0;
    case WM_PRINTCLIENT:
        PaintMenu(wnd, (HDC)wp);
        return 0;
    case WM_ERASEBKGND:
        return 1;
    case WM_TIMER:
        Tick();
        return 0;
    case WM_NCHITTEST:
        return HTTRANSPARENT;
    case WM_MOUSEACTIVATE:
        return MA_NOACTIVATE;
    }
    return DefWindowProcW(wnd, msg, wp, lp);
}

static bool RegisterMenuClass(WNDCLASSEXW& wc)
{
    wc.lpfnWndProc = MenuWndProc;
    wc.hInstance = GetModuleHandleW(nullptr);
    wc.lpszClassName = kMenuClass;
    wc.hCursor = LoadCursor(nullptr, IDC_ARROW);
    return RegisterClassExW(&wc) != 0;
}

// The menu window, on the calling thread (which becomes the menu thread). That thread works in real
// screen pixels (per-monitor DPI aware), like the hook thread, so pointer movement and the window agree.
static HWND CreateMenuWindow()
{
    ThreadDpiAware();
    WNDCLASSEXW wc{sizeof(wc)};
    RegisterMenuClass(wc);
    HWND w = CreateWindowExW(WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW, kMenuClass,
                             kMenuWindowTitle, WS_POPUP, 0, 0, 720, 600, nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
    if (w) SetLayeredWindowAttributes(w, 0, 242, LWA_ALPHA);
    return w;
}

static void LogDpi()
{
    typedef UINT(WINAPI * DpiForWindowFn)(HWND);
    static DpiForWindowFn fn = (DpiForWindowFn)GetProcAddress(GetModuleHandleW(L"user32.dll"), "GetDpiForWindow");
    if (fn && g_gameWnd)
        Log("input: the game window works at %u dots per inch (96 = no scaling), the menu at %u; the game %s DPI aware (pointer steps are %s)", fn(g_gameWnd),
            g_menuWnd ? fn(g_menuWnd) : 0, IsProcessDPIAware() ? "is" : "is NOT", IsProcessDPIAware() ? "exact" : "scaled: the menu pointer may jump");
}

// ---- only one copy runs (0.4.0, CONTRACT.md 6o) ------------------------------------------------------------------------
// The mod manager's mods folder may still hold the old CDBanter.asi beside CrimsonDialogue.asi, or one copy may sit in two
// folders: every copy loads into the game, and two running copies would open two menus, both answer END and play every
// dialogue twice. So:
//   - copies of this build (0.4.0 on) claim the game process as they load (a named mutex with the process number): the
//     first one runs, every later one stays off and does nothing at all (the one that runs names it in its log);
//   - a build before 0.4.0 (CDBanter.asi) knows nothing of this and always runs. The copy that runs looks for one as it
//     starts and again just before it goes to work (all of them export CDBanter_SelfTest, none CrimsonDialogue_Build); if it
//     finds one it stays off itself, so that still only one copy runs, and its log says why and how to fix it.
static HANDLE g_onlyCopy = nullptr;

static bool ClaimOnlyCopy()
{
    if (g_onlyCopy) return true;
    wchar_t name[64];
    swprintf_s(name, L"Local\\CrimsonDialogue-one-copy-%lu", GetCurrentProcessId());
    HANDLE h = CreateMutexW(nullptr, FALSE, name);
    if (!h) return true;                      // cannot tell: run, as every build before 0.4.0 did
    if (GetLastError() == ERROR_ALREADY_EXISTS)
    {
        CloseHandle(h);
        return false;
    }
    g_onlyCopy = h;                           // kept for the life of the game
    return true;
}

// The other copies of the plugin loaded in this process, named "bin64\CDBanter.asi" style (the file and its own folder only:
// no full path in a log meant for bug reports). older: a build before 0.4.0, which always runs.
struct OtherCopy { std::string where; bool older; };

static std::vector<OtherCopy> OtherCopies()
{
    std::vector<OtherCopy> found;
    HMODULE self = nullptr;
    GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, (LPCWSTR)&ClaimOnlyCopy, &self);
    std::vector<HMODULE> mods(1024);
    DWORD need = 0;
    if (!K32EnumProcessModules(GetCurrentProcess(), mods.data(), (DWORD)(mods.size() * sizeof(HMODULE)), &need)) return found;
    mods.resize(std::min<size_t>(mods.size(), need / sizeof(HMODULE)));
    for (HMODULE m : mods)
    {
        if (!m || m == self || !GetProcAddress(m, kAnyBuildExport)) continue;
        wchar_t path[MAX_PATH] = {};
        const DWORD n = GetModuleFileNameW(m, path, MAX_PATH);
        int cut = 0, seps = 0;
        for (int i = (int)n - 1; i >= 0; --i)
            if ((path[i] == L'\\' || path[i] == L'/') && ++seps == 2)
            {
                cut = i + 1;
                break;
            }
        found.push_back({NarrowName(path + cut), GetProcAddress(m, kOneCopyExport) == nullptr});
    }
    return found;
}

// Looks for other copies; `said` gets the log text (empty when there is none). True: an older build runs, so this copy must
// stay off.
static bool OlderCopyRuns(std::string& said)
{
    said.clear();
    bool older = false;
    std::string olderNames, sameNames;
    for (const OtherCopy& c : OtherCopies())
    {
        std::string& list = c.older ? olderNames : sameNames;
        list += (list.empty() ? "" : ", ") + c.where;
        older = older || c.older;
    }
    if (older)
        said = "another copy of this mod is running in the game: " + olderNames + ", an older version from before the name " CD_NAME
               ". Two copies would open two menus and play every dialogue twice, so this copy (" CD_NAME " " CD_VERSION ") stays off "
               "and the older one runs. To use " CD_NAME " " CD_VERSION ": close the game, remove the old CDBanter.asi (from the mod "
               "manager's mods folder, and from the game's bin64 folder if it is there too), then start the game again.";
    if (!sameNames.empty())
        said += std::string(said.empty() ? "" : " ") + "Another copy of " CD_NAME " is loaded too: " + sameNames +
                ". Only one copy runs, so that one stays off; removing the extra copy is enough.";
    return older;
}

static void FormatLoadedLine(char* buf, size_t n)
{
    sprintf_s(buf, n, "%s %s loaded in process %lu", kModName, kModVersion, GetCurrentProcessId());
}

static DWORD WINAPI MainThread(LPVOID)
{
    OpenLog();
    InitState();
    char loaded[120];
    FormatLoadedLine(loaded, sizeof(loaded));
    Log("%s", loaded);
    std::string copies;
    if (OlderCopyRuns(copies))
    {
        Log("STAYING OFF: %s", copies.c_str());
        return 0;
    }
    if (!copies.empty()) Log("%s", copies.c_str());
    if (!LoadImageInfo((uintptr_t)GetModuleHandleW(nullptr)))
    {
        Log("could not read the game image header - stopping");
        return 0;
    }
    Log("game image at %p, size 0x%llX, timestamp 0x%08X (%s%s)", (void*)g_base, (unsigned long long)g_imageSize, g_timestamp,
        KnownBuildName(g_timestamp) ? "a build this was checked against, " : "NOT a build this was checked against; every lookup is still checked",
        KnownBuildName(g_timestamp) ? KnownBuildName(g_timestamp) : "");

    // Wait for a game window, then give the game time to finish starting.
    for (int i = 0; i < 1200 && !FindGameWindow(); ++i) Sleep(500);
    Sleep(8000);
    // every plugin the game loads is in by now: once more, before anything of ours goes to work
    {
        std::string later;
        if (OlderCopyRuns(later))
        {
            Log("STAYING OFF: %s", later.c_str());
            return 0;
        }
        if (!later.empty() && later != copies) Log("%s", later.c_str());
    }
    for (int attempt = 1; attempt <= 12 && !ResolveGame(); ++attempt)
    {
        Log("lookup attempt %d failed: %s", attempt, g.problem);
        Sleep(10000);
    }
    Log(g.ready ? "ready: press END in game" : "NOT ready: %s", g.problem);
    if (g.ready) ResolveLineApi();
    if (g.ready) ResolveSenseApi();
    if (g.ready) ResolveHoldApi();
    if (g.ready && g_sense.resolved) ResolvePlayApi();

    g_menuWnd = CreateMenuWindow();
    if (!g_menuWnd)
    {
        Log("could not create the menu window (error %lu)", GetLastError());
        return 0;
    }
    g_msgRun = RegisterWindowMessageW(kRunMessage);
    InputThreadStart();
    FollowGameWindow();
    LogDpi();
    {
        wchar_t dir[MAX_PATH];
        DWORD n = GetModuleFileNameW(nullptr, dir, MAX_PATH);
        while (n > 0 && dir[n - 1] != L'\\') --n;
        dir[n] = 0;
        // bin64\CrimsonDialogue; what only the old bin64\CDBanter has is copied over first (0.4.0, bridge.inc)
        const std::wstring exchange = MoveOldExchangeFolder(dir);
        BridgeInit(exchange.c_str());
    }
    HANDLE worker = CreateThread(nullptr, 0, WorkerThread, nullptr, 0, nullptr);
    if (worker) CloseHandle(worker);
    SetTimer(g_menuWnd, 1, 16, nullptr);
    MSG msg;
    while (GetMessageW(&msg, nullptr, 0, 0) > 0)
    {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    return 0;
}

#include "selftest.inc"

// True when this copy of the plugin was loaded into the game itself. The game folder also
// holds helper programs (the crash reporter, for one) that load plugins too; we stay out of those.
static bool InGameProcess()
{
    wchar_t path[MAX_PATH];
    const DWORD n = GetModuleFileNameW(nullptr, path, MAX_PATH);
    const wchar_t* name = path;
    for (DWORD i = 0; i < n; ++i)
        if (path[i] == L'\\' || path[i] == L'/') name = path + i + 1;
    return _wcsicmp(name, L"CrimsonDesert.exe") == 0;
}

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID reserved)
{
    if (reason == DLL_PROCESS_ATTACH)
    {
        DisableThreadLibraryCalls(module);
        wchar_t flag[8];
        if (GetEnvironmentVariableW(L"CDBANTER_SELFTEST", flag, 8)) return TRUE;   // loaded by the offline check
        if (!InGameProcess()) return TRUE;
        if (!ClaimOnlyCopy()) return TRUE;    // another copy of this build runs already (0.4.0): this one does nothing at all
        HANDLE h = CreateThread(nullptr, 0, MainThread, nullptr, 0, nullptr);
        if (h) CloseHandle(h);
    }
    else if (reason == DLL_PROCESS_DETACH && !reserved)
    {
        // unloaded while the process goes on: no hook of ours may stay behind
        if (llin::mouse) UnhookWindowsHookEx(llin::mouse);
        if (llin::key) UnhookWindowsHookEx(llin::key);
        StopWatching();
        PlayPutBack();
    }
    return TRUE;
}
