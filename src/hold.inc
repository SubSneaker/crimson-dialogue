// When the game stands still - paused, in a menu that stops it, on the map, loading, or its window in the
// background with the game not running - CDBanter holds: every timer of the automatic player stands still,
// nothing new starts, and a dialogue in progress waits (its next line is not sent). From 0.7.7 the game's own talk
// holds the same way: a cutscene, a scripted scene or talk, a talk with someone, a quest talk, inspecting, a story
// line (the values auto.inc has read since 0.7.0, re\inv\FINDINGS.md section d); from 0.7.8 a dialogue in progress is
// cut off by it and played again from its first line afterwards, or skipped this time (convo.inc, auto.inc). Also here:
// how far the game itself has got with one of our lines, from its dialogue manager's own list, so the next line of a
// dialogue starts only once the game is done with the one before.
// Included by ui.inc (after sense.inc and the menu's state).
//
// Sources: re\inv\pause\FINDINGS.md. Everything was read in the program's code for build 2.05.00; each offset is
// taken from a byte pattern that matches exactly once, and every way of telling has to prove itself on the running
// game (a value that looks right while the game runs) before it is believed. Marked UNCONFIRMED: not yet seen on the
// running game.
//
// The ways of telling, combined (any one is enough to hold):
//   1. the world clock (image+0xC16631): at the end of every frame the game adds the frame time - AFTER the pause /
//      menu time scale and the game's own time scale - in microseconds to a counter, while a flag is set. While the
//      world stands, that counter does not move. The same counter drives the time of day (re\inv\weather).
//   2. the menu time scale (image+0xC16171 .. +0xC161C9): the UI manager's current time scale, which open menus pull
//      toward 0 (the pause menu and other full menus) and which multiplies the world's frame time. Names the reason.
//      Route: hub +0x12E0 (UI holder; the hub keeps it at image+0xA5DA7F, hands it the frame time at +0xA605EB)
//      -> +0x78 (list of UI managers) -> [0] -> float +0x31380. (Plugin 0.7.5 looked for it under the root at +0x88:
//      that is another object, so its route read nothing - see the 2026-11-23 log.)
//   3. the map's observer mode (image+0xAA09DC sets, +0xAA0E25 clears; the world map's own UI calls both): byte +0x41
//      of the object at the current field +0x70. UNCONFIRMED live.
//   4. the loading step (hub +0x11C0 -> byte +0x24C; 1..0x18 = loading in progress, image+0xC170EF).
//   5. whether the game's window is in front: only to say why the world stands (a background window).

static DWORD ConvNow();   // convo.inc

namespace layout
{
    // 1. end of the main frame routine: frame time x 1e6 -> rbx; real ms -> store; if flag: counter += rbx, else base = real.
    //    In Steam build 26949954 the last store clears the counter from another register (rsi, not r12): same places read.
    const char* const kPatWorldClock = "48 8B 47 68 C5 FA 10 40 6C C5 FA 59 0D ?? ?? ?? ?? 33 C0 C5 FA 10 15 ?? ?? ?? ?? C5 F8 2F CA 72 ?? "
                                       "C5 F2 5C CA C5 F8 2F CA 73 ?? 48 B9 00 00 00 00 00 00 00 80 48 8B C1 C4 E1 FA 2C D9 48 03 D8 "
                                       "E8 ?? ?? ?? ?? 48 89 05 ?? ?? ?? ?? 80 3D ?? ?? ?? ?? 00 74 ?? 48 01 1D ?? ?? ?? ?? EB ?? "
                                       "48 89 05 ?? ?? ?? ?? 4C 89 25 ?? ?? ?? ?? | "
                                       "48 8B 47 68 C5 FA 10 40 6C C5 FA 59 0D ?? ?? ?? ?? 33 C0 C5 FA 10 15 ?? ?? ?? ?? C5 F8 2F CA 72 ?? "
                                       "C5 F2 5C CA C5 F8 2F CA 73 ?? 48 B9 00 00 00 00 00 00 00 80 48 8B C1 C4 E1 FA 2C D9 48 03 D8 "
                                       "E8 ?? ?? ?? ?? 48 89 05 ?? ?? ?? ?? 80 3D ?? ?? ?? ?? 00 74 ?? 48 01 1D ?? ?? ?? ?? EB ?? "
                                       "48 89 05 ?? ?? ?? ?? 48 89 35 ?? ?? ?? ??";
    // 2. the hub's frame routine: loading object (+0x11C0) gets the time, then the UI holder (+0x12E0) gets the frame time
    const char* const kPatUiHolder = "48 8B 8E E0 11 00 00 E8 ?? ?? ?? ?? 45 33 C9 C5 F8 28 D6 C5 F8 28 CF 48 8B 8E ?? ?? 00 00 E8";
    // 3. the map: observer mode on (dl = 1) and off (edx = 0), both through the field (+0x70) to the same setter; the
    //    setter stores the byte ("40 88 77 xx", checked inside it), the game's own reader loads the same byte
    const char* const kPatMapOn  = "80 7D A8 00 74 ?? B2 01 48 8B 4D A0 48 8B 49 ?? E8";
    const char* const kPatMapOff = "80 7D A8 00 74 ?? 33 D2 48 8B 4D A0 48 8B 49 ?? E8";
    const char* const kPatMapSet = "40 88 77 ??";
    const char* const kPatMapGet = "0F B6 7F 41 48 8B 0B 4C";
    // the dialogue manager's frame routine (image+0x5F71B0): its list of lines (+0x20, count +0x28), each line's own
    // count of seconds (+0x16C, moved on by the world's frame time) and its length (+0x168 plus +0x4C); a line whose
    // count reaches its length is taken off the list
    const char* const kPatLineList  = "41 83 7C 24 28 00 0F 86 ?? ?? ?? ?? 49 8D 44 24 20";
    const char* const kPatLineCount = "48 8B 04 CA C5 8A 58 80 6C 01 00 00 C5 FA 11 80 6C 01 00 00";
    const char* const kPatLineEnd   = "49 8B 1C C8 C5 FA 10 83 68 01 00 00 C5 FA 58 53 4C C5 FA 10 8B 6C 01 00 00 C5 F8 2F CA";
    // the show routine returns the line's number from the record (+0x1C); the copy in the list keeps it
    const char* const kPatLineNumber = "44 8B 77 1C 48 8D 1D ?? ?? ?? ?? 48 89 5D 17";
}

struct HoldApi
{
    bool clock = false, menu = false, load = false, map = false, lines = false;
    uintptr_t clockFlag = 0, clockMicro = 0;
    uint32_t hubUi = 0, uiList = 0, uiScale = 0, hubLoad = 0, loadStep = 0;
    uint32_t fieldMap = 0, mapByte = 0;
    uint32_t mgrList = 0, mgrCount = 0, recNumber = 0, recLength = 0, recExtra = 0, recCount = 0;
};
static HoldApi g_holdApi;

static void ResolveHoldApi()
{
    g_holdApi = HoldApi();
    if (!g.ready) return;
    const Section* code = nullptr;
    for (const Section& s : g_sections)
        if (g.fnShow >= s.va && g.fnShow < s.va + s.size) code = &s;
    if (!code) return;
    HoldApi a;
    uintptr_t at = 0;
    // 1. the world clock
    if (OnePattern(*code, "world clock", layout::kPatWorldClock, &at))
    {
        a.clockFlag = RipTarget(at, 78, 83);
        a.clockMicro = RipTarget(at, 88, 92);
        const uintptr_t base = RipTarget(at, 97, 101), cleared = RipTarget(at, 104, 108);
        a.clock = InImage(a.clockFlag) && InImage(a.clockMicro) && cleared == a.clockMicro && (a.clockMicro & 7) == 0;
        // the time of day reads the same two counters (sense.inc); when both were found they must agree
        if (a.clock && g_sense.daytime && (g_sense.msMicro != a.clockMicro || g_sense.msBase != base)) a.clock = false;
        if (!a.clock) Log("hold: the world clock's routine looks different - not used");
    }
    // 2. the menu time scale, 4. loading: both hang under the hub the dialogue manager hangs under (the UI holder pattern is the
    //    hub's frame routine handing the holder the frame time; the offset before it, +0x11E0, is another of the hub's parts)
    uintptr_t pLoad = 0, pScale = 0;
    if (g_line.ready && OnePattern(*code, "loading", layout::kPatLoadStep, &pLoad))
    {
        a.hubLoad = Rd32(pLoad + 3);
        a.loadStep = Rd32(pLoad + 10);
        a.load = a.hubLoad && a.hubLoad < 0x10000 && a.loadStep && a.loadStep < 0x1000;
    }
    if (g_line.ready && OnePattern(*code, "menu time scale", layout::kPatUiScale, &pScale) && OnePattern(*code, "UI holder", layout::kPatUiHolder, &at))
    {
        uint8_t list = 0;
        Rd(pScale + 14, list);
        a.uiList = list;
        a.uiScale = Rd32(pScale + 34);
        a.hubUi = Rd32(at + 26);
        a.menu = a.hubUi && a.hubUi < 0x10000 && !(a.hubUi & 7) && a.uiList && !(a.uiList & 7) && a.uiScale && a.uiScale < 0x100000;
        if (!a.menu) Log("hold: the menu time scale's route looks different - not used");
    }
    // 3. the map's observer mode: on and off go to the same setter through the same field object; the setter stores the
    //    byte the game's reader loads
    uintptr_t pOn = 0, pOff = 0, pGet = 0;
    if (g_sense.vtField && OnePattern(*code, "map on", layout::kPatMapOn, &pOn) && OnePattern(*code, "map off", layout::kPatMapOff, &pOff) &&
        OnePattern(*code, "map reader", layout::kPatMapGet, &pGet))
    {
        uint8_t objOn = 0, objOff = 0, byteGet = 0;
        Rd(pOn + 15, objOn);
        Rd(pOff + 15, objOff);
        Rd(pGet + 3, byteGet);
        const uintptr_t setOn = CallTarget(pOn + 16), setOff = CallTarget(pOff + 16);
        const uintptr_t st = setOn == setOff ? FindIn(setOn, 0x80, layout::kPatMapSet) : 0;
        uint8_t byteSet = 0;
        if (st) Rd(st + 3, byteSet);
        a.fieldMap = objOn;
        a.mapByte = byteSet;
        a.map = st && objOn && objOn == objOff && !(objOn & 7) && byteSet && byteSet == byteGet;
        if (!a.map) Log("hold: the map's observer mode looks different - not used");
    }
    // the dialogue manager's list of lines and each line's own count of seconds
    uintptr_t pList = 0, pCount = 0, pEnd = 0, pNum = 0;
    if (g_line.ready && OnePattern(*code, "line list", layout::kPatLineList, &pList) && OnePattern(*code, "line count", layout::kPatLineCount, &pCount) &&
        OnePattern(*code, "line end", layout::kPatLineEnd, &pEnd) && OnePattern(*code, "line number", layout::kPatLineNumber, &pNum))
    {
        uint8_t cnt = 0, lst = 0, extra = 0, num = 0;
        Rd(pList + 4, cnt);
        Rd(pList + 16, lst);
        Rd(pEnd + 16, extra);
        Rd(pNum + 3, num);
        a.mgrCount = cnt;
        a.mgrList = lst;
        a.recCount = Rd32(pCount + 8);
        a.recLength = Rd32(pEnd + 8);
        a.recExtra = extra;
        a.recNumber = num;
        const bool oneRoutine = pCount > pList && pCount - pList < 0x100 && pEnd > pCount && pEnd - pCount < 0x400;
        const bool inShow = pNum > g_line.fnShow && pNum - g_line.fnShow < 0x400;
        a.lines = oneRoutine && inShow && cnt == lst + 8 && a.recCount == Rd32(pCount + 16) && a.recCount == Rd32(pEnd + 21) &&
                  a.recLength && a.recLength + 4 == a.recCount && a.recCount < layout::kRecSize && extra && num;
        if (!a.lines) Log("hold: the dialogue manager's list of lines looks different - the plugin goes by each recording's length");
    }
    g_holdApi = a;
    Log("hold: can tell - world clock %s, pause and menus %s, map %s, loading %s; the game's own list of lines %s",
        a.clock ? "yes" : "NO", a.menu ? "yes" : "NO", a.map ? "yes" : "NO", a.load ? "yes" : "NO", a.lines ? "yes" : "NO");
}

// ---- the state ------------------------------------------------------------------------------------------------

// The game's own talk, as auto.inc tells it (GameTalkKind; FINDINGS.md section d), in the order it is asked. The words are
// the ones the automatic player has used since 0.7.0 for "the game is talking (...)".
enum TalkKind { TalkNone = 0, TalkCutscene, TalkExclusiveScene, TalkScriptedTalk, TalkScriptedScene, TalkPartner, TalkQuest, TalkInspect, TalkStory, TalkVisione,
                TalkKindCount };
static const char* const kTalkReasons[TalkKindCount] = {"", "a cutscene is running", "an exclusive scene is running", "a scripted talk", "a scripted scene",
                                                        "a talk with someone", "a quest talk", "inspecting", "a story line",
                                                        "watching a Visione memory"};
// "cut off by ...": what cut a dialogue of ours off (0.7.8, convo.inc CutOffPlayback)
static const char* const kCutBy[TalkKindCount] = {"the game", "a cutscene", "an exclusive scene", "a scripted talk", "a scripted scene", "a talk with someone",
                                                  "a quest talk", "inspecting something", "a story line", "a Visione memory"};
static const char* CutByWords(int talk) { return talk > TalkNone && talk < TalkKindCount ? kCutBy[talk] : kCutBy[0]; }

// Why CDBanter holds. The first five: the game stands still (its world does not move on). The next nine: the game's own
// talk has the floor (its world moves on; from 0.7.9 that includes watching a Visione memory). The last one only ever holds a dialogue: the quiet time after the game talked.
enum HoldWhy
{
    HoldNone = 0, HoldMenu, HoldMap, HoldLoading, HoldStill, HoldBackground,
    HoldCutscene, HoldExclusiveScene, HoldScriptedTalk, HoldScriptedScene, HoldTalk, HoldQuestTalk, HoldInspect, HoldStoryLine, HoldVisione,
    HoldAfterTalk, HoldWhyCount
};
static const char* const kHoldKeys[HoldWhyCount] = {"", "menu", "map", "loading", "still", "background",
                                                    "cutscene", "exclusiveScene", "scriptedTalk", "scriptedScene", "talk", "questTalk", "inspecting", "storyLine",
                                                    "visione", "afterTalk"};
static const char* const kHoldWords[HoldWhyCount] = {"", "the game is paused or in a menu", "the map is open", "loading",
                                                     "the game world is standing still", "the game is in the background and stands still",
                                                     "a cutscene is running", "an exclusive scene is running", "a scripted talk is running",
                                                     "a scripted scene is running", "talking with someone", "a quest talk is running", "inspecting something",
                                                     "a story line is being said", "watching a Visione memory",
                                                     "quiet time after the game talked"};

static const char* HoldWords(int why) { return why > HoldNone && why < HoldWhyCount ? kHoldWords[why] : "the game is paused"; }
static bool HoldIsTalk(int why) { return why >= HoldCutscene && why <= HoldAfterTalk; }
static int HoldWhyOfTalk(int talk) { return talk > TalkNone && talk < TalkKindCount ? HoldCutscene + talk - 1 : HoldNone; }

// What the rest of the plugin sees (guarded by g_lock). Two kinds of hold, told apart: the game standing still (HoldTick,
// from the world clock, the menu time scale, the map, the loading step) and the game's own talk (HoldTalkTick, from the
// reading of the situation); `holding` / `why` / `since` are the two together, standing still named first.
struct HoldView
{
    bool known = false;            // at least one way of telling that the game stands still has proved itself in this session
    bool holding = false;          // CDBanter holds: the game stands still, or the game's own talk has the floor
    int why = HoldNone;
    DWORD since = 0;               // ConvNow() when holding (or not holding) began
    bool stands = false;           // the game stands still (paused, a menu, the map, loading, the world still)
    int standsWhy = HoldNone;
    DWORD standsSince = 0;
    int talk = TalkNone;           // the game's own talk that holds now (TalkKind)
    DWORD talkSince = 0;
    int clock = -1;                // the world clock: -1 not known, 0 standing still, 1 running
    float rate = -1;               // world seconds per real second over the last half second, -1 not known
    float uiScale = -1;            // the menu time scale, -1 not read
    int loadStep = -1, mapOpen = -1;
    bool front = true;             // a window of the game is the foreground window
    bool clockOk = false, menuOk = false, mapOk = false, loadOk = false;
};
static HoldView g_hold;

// The two kinds of hold together. Expects g_lock (or a copy of its own).
static void HoldCombine(HoldView& v)
{
    v.holding = v.stands || v.talk != TalkNone;
    v.why = v.stands ? v.standsWhy : HoldWhyOfTalk(v.talk);
    if (v.stands && v.talk) v.since = (LONG)(v.standsSince - v.talkSince) < 0 ? v.standsSince : v.talkSince;   // the hold began with the earlier one
    else if (v.stands) v.since = v.standsSince;
    else if (v.talk) v.since = v.talkSince;
    else v.since = (LONG)(v.standsSince - v.talkSince) > 0 ? v.standsSince : v.talkSince;                     // not held since the later end
}

// The raw values, read once per round (any thread, through checked reads).
struct HoldRaw
{
    bool clockRead = false;
    uint8_t flag = 0;
    uint64_t micro = 0;
    bool scaleRead = false;
    float scale = -1;
    bool stepRead = false;
    uint8_t step = 0;
    bool mapRead = false;
    uint8_t map = 0;
    uintptr_t hub = 0, holder = 0, ui = 0, loading = 0, field = 0, mapObj = 0;
    uint32_t uiCount = 0;
};

static HoldRaw ReadHoldRaw()
{
    HoldRaw r;
    const HoldApi& a = g_holdApi;
    if (a.clock) r.clockRead = FRd(a.clockFlag, r.flag) && FRd(a.clockMicro, r.micro);
    if ((a.menu || a.load) && g_line.ready)
    {
        const uintptr_t root = FRdPtr(g_line.mgrGlobal);
        r.hub = IsPtr(root) ? FRdPtr(root + g_line.offA) : 0;
        if (!IsPtr(r.hub)) r.hub = 0;
    }
    if (a.menu && r.hub)
    {
        r.holder = FRdPtr(r.hub + a.hubUi);
        const uintptr_t list = IsPtr(r.holder) ? FRdPtr(r.holder + a.uiList) : 0;
        r.uiCount = IsPtr(r.holder) ? FRd32(r.holder + a.uiList + 8) : 0;
        r.ui = IsPtr(list) && r.uiCount >= 1 && r.uiCount <= 16 ? FRdPtr(list) : 0;
        float v = -1;
        if (IsPtr(r.ui) && FRd(r.ui + a.uiScale, v) && v == v && v >= 0.0f && v <= 16.0f)
        {
            r.scaleRead = true;
            r.scale = v;
        }
    }
    if (a.load && r.hub)
    {
        r.loading = FRdPtr(r.hub + a.hubLoad);
        r.stepRead = IsPtr(r.loading) && FRd(r.loading + a.loadStep, r.step);
    }
    if (a.map)
    {
        r.field = CurrentField();
        r.mapObj = r.field ? FRdPtr(r.field + a.fieldMap) : 0;
        r.mapRead = IsPtr(r.mapObj) && FRd(r.mapObj + a.mapByte, r.map) && r.map <= 1;
    }
    return r;
}

static bool GameInFront()
{
    const HWND fg = GetForegroundWindow();
    DWORD pid = 0;
    if (fg) GetWindowThreadProcessId(fg, &pid);
    return pid == GetCurrentProcessId() && !(g_gameWnd && IsIconic(g_gameWnd));
}

// What HoldTick keeps between rounds.
struct HoldTrack
{
    struct Sample { DWORD t; uint64_t us; };
    Sample ring[48] = {};
    int count = 0, head = 0;
    int clock = -1;
    float rate = -1;
    bool clockOk = false, clockBad = false, clockStruck = false;
    int clockStrikes = 0;
    bool menuOk = false, mapOk = false, mapBad = false, mapStruck = false, loadOk = false, loadBad = false, loadStruck = false;
    // the menu time scale below 0.5: since when, the world clock then, and whether the world ran on regardless (a wrong value)
    bool menuLow = false, menuWrong = false;
    DWORD menuLowAt = 0;
    uint64_t menuLowMicro = 0;
    int mapStrikes = 0, loadStrikes = 0;
    // the player moving (read here, every quarter second): a world that "stands" while the player moves is a wrong reading
    float pos[3] = {};
    bool hadPos = false;
    DWORD posAt = 0, movedAt = 0;
    // the state and its log
    bool holding = false, logged = false;
    int why = HoldNone;
    DWORD since = 0, lastAt = 0;
    // the last minute
    DWORD minuteAt = 0, minuteHeld[HoldWhyCount] = {}, minuteRun = 0, minuteSpan = 0;
    int shortStops = 0;
    bool routeNoted = false;
};
static HoldTrack g_holdTrack;
static SRWLOCK g_holdLock = SRWLOCK_INIT;
static volatile LONG g_holdTalkNow = TalkNone;   // the game's own talk holding now (HoldTalkTick writes it; HoldTick counts it for the minute's line)
static bool g_testHoldFront = false;     // offline checks: the stand-in game counts as in front
// (0.6.0, CONTRACT.md 6x) The clock moments in a cutscene are counted on: real time, standing still only while the game does (paused, a
// menu, the map, its world still) - the cutscene stands still with it. A loading screen counts. Any thread.
static volatile LONG g_cutStoodMs = 0;           // how long the game has stood still so far (HoldTick)
static DWORD CutClock() { return ConvNow() - (DWORD)g_cutStoodMs; }
static volatile LONG g_cutLive = 0;              // the number of the cutscene of the story that plays now, 0 = none (scene.inc CutTick)
static void (*g_testWorldSync)() = nullptr;   // offline checks: the stand-in game's world moves on to the test clock's now

// One round: read, judge, publish. Called by the menu thread before each step of a dialogue and by the background
// thread before each reading of the situation; at most every 40 ms of work, the rest return at once.
static void HoldTick(bool force = false)
{
    if (!TryAcquireSRWLockExclusive(&g_holdLock)) return;
    HoldTrack& h = g_holdTrack;
    const DWORD now = ConvNow();
    if (h.lastAt && (LONG)(now - h.lastAt) < 0)   // the clock went back (offline checks only): start the samples afresh
    {
        h.count = 0;
        h.lastAt = 0;
    }
    if (!force && h.lastAt && now - h.lastAt < 40)
    {
        ReleaseSRWLockExclusive(&g_holdLock);
        return;
    }
    if (g_testWorldSync) g_testWorldSync();
    const DWORD dt = h.lastAt ? std::min<DWORD>(now - h.lastAt, 5000) : 0;
    if (h.lastAt && h.holding && h.why != HoldLoading) InterlockedExchangeAdd(&g_cutStoodMs, (LONG)(now - h.lastAt));
    h.lastAt = now;
    const HoldRaw r = ReadHoldRaw();
    const bool front = g_testHoldFront || GameInFront();

    // ---- is the player moving (only to catch a wrong reading)
    const uintptr_t steered = g_lastSteered;
    if (steered && now - h.posAt >= 250)
    {
        float p[3];
        if (ReadPosition(steered, p))
        {
            if (h.hadPos && now - h.posAt < 1000)
            {
                const float dx = p[0] - h.pos[0], dy = p[1] - h.pos[1], dz = p[2] - h.pos[2];
                const float d2 = dx * dx + dy * dy + dz * dz;
                if (d2 > 0.3f * 0.3f && d2 < 30.0f * 30.0f) h.movedAt = now;   // a jump (teleport, load) is not walking
            }
            memcpy(h.pos, p, sizeof(h.pos));
            h.hadPos = true;
        }
        else h.hadPos = false;
        h.posAt = now;
    }
    else if (!steered) h.hadPos = false;
    const bool movingNow = h.movedAt && now - h.movedAt < 700;

    // ---- 1. the world clock: how far it went over the last half second
    if (r.clockRead && r.flag == 1)
    {
        h.ring[h.head] = HoldTrack::Sample{now, r.micro};
        h.head = (h.head + 1) % 48;
        h.count = std::min(h.count + 1, 48);
        const HoldTrack::Sample* old = nullptr;
        for (int i = 1; i < h.count; ++i)
        {
            const HoldTrack::Sample& s = h.ring[(h.head - 1 - i + 48) % 48];
            if (now - s.t >= 400)
            {
                old = &s;
                break;
            }
        }
        // standing still is judged over half a second; running again as soon as it moves on at more than half speed
        // between two looks, so a hold ends with the pause and not half a second later
        const HoldTrack::Sample* prev = h.count >= 2 ? &h.ring[(h.head - 2 + 48) % 48] : nullptr;
        const bool movesNow = prev && now - prev->t >= 20 && r.micro >= prev->us && (double)(r.micro - prev->us) / 1000.0 >= 0.5 * (double)(now - prev->t);
        if (old && r.micro >= old->us)
        {
            const float span = (float)(now - old->t);
            h.rate = (float)((double)(r.micro - old->us) / 1000.0) / span;
            if (movesNow) h.clock = 1;
            else if (h.rate < 0.05f) h.clock = 0;
            else if (h.rate > 0.25f) h.clock = 1;
            if (!h.clockOk && !h.clockBad && h.rate >= 0.5f && h.rate <= 2.0f)
            {
                h.clockOk = true;
                Log("hold: the game's world clock can be read and runs with play (%.2f world seconds per second)", h.rate);
            }
        }
        else if (old)   // the counter went back: a new session
        {
            h.count = 0;
            h.clock = -1;
            h.rate = -1;
        }
    }
    else
    {
        h.count = 0;
        h.clock = -1;
        h.rate = -1;
    }
    const bool clockUsable = h.clockOk && !h.clockBad;
    if (clockUsable && h.clock == 0 && movingNow && !h.clockStruck)
    {
        h.clockStruck = true;
        ++h.clockStrikes;
        Log("hold: the world clock stood still while the player moved (%d of 3)", h.clockStrikes);
        if (h.clockStrikes >= 3)
        {
            h.clockBad = true;
            Log("hold: the world clock is NOT used any more this session: it disagreed with the player's movement three times");
        }
    }
    if (h.clock == 1) h.clockStruck = false;
    const bool running = clockUsable && h.clock == 1;
    // the game is surely being played: its world clock runs, or (when the clock cannot be used) the player moves
    const bool playing = running || (!clockUsable && movingNow);

    // ---- 2. the menu time scale: proves itself at 1.0 while the world runs; never overrules a clearly running world
    if (!h.menuOk && r.scaleRead && r.scale >= 0.99f && r.scale <= 1.01f && playing)
    {
        h.menuOk = true;
        Log("hold: the menu time scale can be read (%.2f while the game runs)", r.scale);
    }
    // the menu time scale multiplies the world's frame time at once: while it is below 0.5 the world cannot run on at
    // full speed. If it does (more than 0.75 s of world time in a second or more), the value is not believed while it lasts.
    const bool low = h.menuOk && r.scaleRead && r.scale < 0.5f;
    if (low && !h.menuLow)
    {
        h.menuLow = true;
        h.menuWrong = false;
        h.menuLowAt = now;
        h.menuLowMicro = r.clockRead && r.flag == 1 ? r.micro : 0;
    }
    else if (!low) h.menuLow = h.menuWrong = false;
    if (low && !h.menuWrong && h.menuLowMicro && r.clockRead && r.flag == 1 && now - h.menuLowAt >= 1000 && r.micro > h.menuLowMicro &&
        (double)(r.micro - h.menuLowMicro) / 1000.0 > 0.75 * (double)(now - h.menuLowAt))
    {
        h.menuWrong = true;
        Log("hold: the menu time scale says %.2f but the world ran on at full speed - not believed while it says so", r.scale);
    }
    const bool menu = low && !h.menuWrong;

    // ---- 3. the map's observer mode
    if (!h.mapOk && !h.mapBad && r.mapRead && r.map == 0 && playing)
    {
        h.mapOk = true;
        Log("hold: the map's observer mode can be read (off while the game runs)");
    }
    bool map = h.mapOk && !h.mapBad && r.mapRead && r.map == 1;
    if (map && movingNow && !h.mapStruck)
    {
        h.mapStruck = true;
        ++h.mapStrikes;
        Log("hold: the map's observer mode was on while the player moved (%d of 3)", h.mapStrikes);
        if (h.mapStrikes >= 3)
        {
            h.mapBad = true;
            map = false;
            Log("hold: the map's observer mode is NOT used any more this session: it disagreed with the player's movement three times");
        }
    }
    if (r.mapRead && r.map == 0) h.mapStruck = false;

    // ---- 4. loading
    const bool stepLoading = r.stepRead && r.step >= 1 && r.step <= 0x18;
    if (!h.loadOk && !h.loadBad && r.stepRead && !stepLoading && playing)
    {
        h.loadOk = true;
        Log("hold: the loading step can be read (%u while the game runs)", r.step);
    }
    bool loading = h.loadOk && !h.loadBad && stepLoading;
    if (loading && playing && movingNow && !h.loadStruck)
    {
        h.loadStruck = true;
        ++h.loadStrikes;
        Log("hold: the loading step said 'loading' while the game ran and the player moved (%d of 3)", h.loadStrikes);
        if (h.loadStrikes >= 3)
        {
            h.loadBad = true;
            loading = false;
            Log("hold: the loading step is NOT used any more this session");
        }
    }
    if (!stepLoading) h.loadStruck = false;

    // ---- the judgement
    const bool still = clockUsable && h.clock == 0;
    const bool holding = loading || map || menu || still;
    const int why = loading ? HoldLoading : map ? HoldMap : menu ? HoldMenu : still ? (front ? HoldStill : HoldBackground) : HoldNone;
    const bool known = clockUsable || h.menuOk || (h.mapOk && !h.mapBad) || (h.loadOk && !h.loadBad);

    // the ways of telling, once, the first time the player is in the world (for the log)
    if (!h.routeNoted && steered)
    {
        h.routeNoted = true;
        Log("hold: first reading in the world - world clock %s (flag %u, %llu us), hub %p, UI holder %p (%u UI manager%s), UI manager %p, menu time scale %s, "
            "loading object %p step %s, field %p, map object %p byte %s",
            r.clockRead ? "read" : "not read", r.flag, (unsigned long long)r.micro, (void*)r.hub, (void*)r.holder, r.uiCount, r.uiCount == 1 ? "" : "s",
            (void*)r.ui, r.scaleRead ? std::to_string(r.scale).c_str() : "not read", (void*)r.loading, r.stepRead ? std::to_string(r.step).c_str() : "not read",
            (void*)r.field, (void*)r.mapObj, r.mapRead ? std::to_string(r.map).c_str() : "not read");
    }

    // ---- log: a hold is written once it has lasted a second (shorter ones are counted for the minute's line)
    if (holding != h.holding || (holding && why != h.why))
    {
        if (h.holding && h.logged)
        {
            if (holding) Log("hold: now %s (was %s for %.1f s)", HoldWords(why), HoldWords(h.why), (now - h.since) / 1000.0);
            else Log("hold: over after %.1f s (%s) - going on", (now - h.since) / 1000.0, HoldWords(h.why));
        }
        else if (h.holding && !holding) ++h.shortStops;
        if (holding != h.holding)
        {
            h.since = now;
            h.logged = false;
        }
        h.holding = holding;
        h.why = why;
    }
    if (h.holding && !h.logged && now - h.since >= 1000)
    {
        h.logged = true;
        Log("hold: %s - Crimson Dialogue holds: its timers stand still, nothing new starts, a dialogue in progress waits for its next line "
            "(world clock %s, menu time scale %s, map %s, loading step %s, game window %s)",
            HoldWords(h.why), h.clock < 0 ? "not known" : h.clock ? "running" : "standing still", r.scaleRead ? std::to_string(r.scale).substr(0, 4).c_str() : "-",
            r.mapRead ? (r.map ? "open" : "closed") : "-", r.stepRead ? std::to_string(r.step).c_str() : "-", front ? "in front" : "in the background");
    }

    // ---- the last minute (the game's own talk counts in it too, when the game does not stand still)
    if (!h.minuteAt) h.minuteAt = now;
    h.minuteSpan += dt;
    const int talkNow = (int)g_holdTalkNow;
    if (holding) h.minuteHeld[why] += dt;
    else if (talkNow > TalkNone && talkNow < TalkKindCount) h.minuteHeld[HoldWhyOfTalk(talkNow)] += dt;
    if (running) h.minuteRun += dt;
    if (now - h.minuteAt >= 60000)
    {
        DWORD held = 0;
        std::string parts;
        for (int w = 1; w < HoldWhyCount; ++w)
            if (h.minuteHeld[w])
            {
                held += h.minuteHeld[w];
                char b[96];
                sprintf_s(b, "%s%s %.1f s", parts.empty() ? "" : ", ", kHoldWords[w], h.minuteHeld[w] / 1000.0);
                parts += b;
            }
        char shorts[64] = "";
        if (h.shortStops) sprintf_s(shorts, ", and %d short stop%s under a second", h.shortStops, h.shortStops == 1 ? "" : "s");
        if (!known && !held) Log("hold, last %.1f min: the game's pause cannot be told yet (no way of telling has proved itself)%s", h.minuteSpan / 60000.0, shorts);
        else if (held)
            Log("hold, last %.1f min: held %.1f s (%s)%s; the world clock ran %.1f s; timers and dialogues stood still while holding", h.minuteSpan / 60000.0,
                held / 1000.0, parts.c_str(), shorts, h.minuteRun / 1000.0);
        else Log("hold, last %.1f min: not held%s; the world clock ran %.1f s", h.minuteSpan / 60000.0, shorts, h.minuteRun / 1000.0);
        h.minuteAt = now;
        memset(h.minuteHeld, 0, sizeof(h.minuteHeld));
        h.minuteRun = h.minuteSpan = 0;
        h.shortStops = 0;
    }

    HoldView v;
    v.known = known;
    v.stands = holding;
    v.standsWhy = why;
    v.standsSince = h.since;
    v.clock = h.clock;
    v.rate = h.rate;
    v.uiScale = r.scaleRead ? r.scale : -1;
    v.loadStep = r.stepRead ? r.step : -1;
    v.mapOpen = r.mapRead ? r.map : -1;
    v.front = front;
    v.clockOk = clockUsable;
    v.menuOk = h.menuOk;
    v.mapOk = h.mapOk && !h.mapBad;
    v.loadOk = h.loadOk && !h.loadBad;
    ReleaseSRWLockExclusive(&g_holdLock);
    Guard lk(g_lock);
    v.talk = g_hold.talk;                        // the game's own talk is HoldTalkTick's to tell
    v.talkSince = g_hold.talkSince;
    HoldCombine(v);
    g_hold = v;
}

// ---- the game's own talk (0.7.7) ------------------------------------------------------------------------------
//
// The game talking - a cutscene (the sequencer's handle; the game's own AICondition_IsCutScenePlaying tests the same
// handle, image+0x18AB380), an exclusive scene, a scripted talk or scene that has the floor, a talk with someone, a quest
// talk, inspecting, a story line that is not ours (FINDINGS.md section d) - holds like a pause: the automatic player's
// timers stand still and nothing new starts. Unlike a pause the game's world runs on meanwhile, so a dialogue in progress is
// cut off (0.7.8, convo.inc CutOffPlayback): played again from its first line once the game is quiet if the interruption was
// short and it may still play, else skipped this time without counting as played (auto.inc CutOffTick). Background chatter of
// passers-by (style 4) is not talk here: it only keeps new dialogues from starting (auto.inc).

struct TalkTrack
{
    int talk = TalkNone;
    DWORD since = 0;
    bool logged = false;
};
static TalkTrack g_talkTrack;                    // background thread only

// (0.5.0) A fight you play inside a scripted scene: the scene still has the talking to itself, but no cutscene plays and you
// are fighting. Such a fight is play, not talk. It counts for 20 s after the last sign of a fight, so a dialogue is not cut
// off between two enemies and one for the end of a fight can still be said.
const DWORD kSceneFightGapMs = 20000;
struct SceneFightTrack { uint64_t scene = 0; DWORD at = 0; };
static SceneFightTrack g_sceneFight;             // background thread only

static void NoteSceneFight(Situation& s, DWORD now)
{
    SceneFightTrack& t = g_sceneFight;
    const uint64_t scene = s.hasCutscene && !s.cutscene ? s.exclusiveStage : 0;
    const bool fighting = s.hasBattle && s.fightingRaw;
    if (t.scene && (t.scene != scene || (!fighting && now - t.at >= kSceneFightGapMs)))
    {
        Log("hold: the fight inside scene %llX is over (%s)", (unsigned long long)t.scene, t.scene != scene ? "the scene ended or a cutscene plays" : "no fight for 20 s");
        t.scene = 0;
    }
    if (scene && fighting)
    {
        if (!t.scene) Log("hold: you are fighting inside scene %llX, which keeps the talking to itself - dialogues may play, sent as part of that scene", (unsigned long long)scene);
        t.scene = scene;
        t.at = now;
    }
    s.sceneFight = t.scene != 0;
}

// (0.5.0) The part of such a scene you walk through: no cutscene, no fight (seen: after Naira's talk that follows the fight over
// Beatrice, the scene keeps the talking to itself while you leave the castle). Its people may speak up any moment, so it stays
// the game's and holds - except when a dialogue meant for it is there (`wanted`, auto.inc ScenePlayWanted: one that names the
// scene, or that answers what was said). Then it is play once nobody of the game has spoken for 1.5 s, and only such dialogues
// start (auto.inc ForThisScene).
const DWORD kScenePlayQuietMs = 1500;
struct ScenePlayTrack { uint64_t scene = 0; DWORD quietSince = 0; bool on = false; };
static ScenePlayTrack g_scenePlay;               // background thread only

static void NoteScenePlay(Situation& s, DWORD now, bool wanted, bool ourLineOnScreen)
{
    ScenePlayTrack& t = g_scenePlay;
    const uint64_t scene = s.hasCutscene && !s.cutscene ? s.exclusiveStage : 0;
    const bool someoneTalks = !s.hasFloor || (s.style != layout::kStyleNone && s.style != layout::kStyleAmbient && !ourLineOnScreen);
    const uint64_t was = t.scene;
    if (was != scene || someoneTalks) t.quietSince = now;
    t.scene = scene;
    s.scenePlay = scene && !s.sceneFight && wanted && now - t.quietSince >= kScenePlayQuietMs;
    if (s.scenePlay != t.on)
        Log(s.scenePlay ? "hold: no cutscene and no talk in scene %llX, which keeps the talking to itself - dialogues meant for it may play, sent as part of it"
                        : "hold: scene %llX has the talking to itself again, or it is over",
            (unsigned long long)(s.scenePlay ? scene : was));
    t.on = s.scenePlay;
}

// Which of the game's own talk has the floor now, TalkNone when none (FINDINGS.md section d, in the order of the game's own
// decision routine image+0x5F1AA0). `ourLineOnScreen`: the line the game shows now is one of ours (convo.inc), so a story
// style on screen is not the game's own talk.
static int GameTalkKind(const Situation& s, bool ourLineOnScreen)
{
    // a cutscene: the game's line routine refuses every line but the scene's own (image+0x5F1F84); plugin 0.7.0 tried a
    // monologue 15 times during one (its value 1 from 103.8 s to 151.7 s of the owner's log)
    // a Visione memory (0.7.9, visione.inc): the game's reading mode is on while one plays; the player may walk about in it,
    // so it need not count as a cutscene for the game, but its scene is talking and its time belongs to it
    if (s.visioneWatching) return TalkVisione;
    if (s.hasCutscene && s.cutscene) return TalkCutscene;
    const bool play = s.sceneFight || s.scenePlay;
    if (s.hasCutscene && s.exclusiveStage && !play) return TalkExclusiveScene;
    if (!s.hasFloor) return TalkNone;
    // in the part of a scene you play the floor is that scene's from its people's lines on (and from ours); its story lines still hold below
    if ((s.floor & 0x1FFFFFFF) && !(play && (s.floor & 0x1FFFFFFF) == s.exclusiveStage)) return TalkScriptedTalk;
    if (s.exclusive & 0x1FFFFFFF) return TalkScriptedScene;
    if (s.partner) return TalkPartner;
    if (s.groupA != 0xFFFFFFFF && s.groupB != 0xFFFFFFFF) return TalkQuest;   // set only when both numbers are (the game's own test)
    if (s.hasInspect && s.inspecting) return TalkInspect;
    if (s.style != layout::kStyleNone && s.style != layout::kStyleAmbient && !ourLineOnScreen) return TalkStory;
    return TalkNone;
}

// The game's values behind it, for the log.
static std::string TalkValues(const Situation& s)
{
    char b[460];
    sprintf_s(b, "cutscene handle %s, exclusive scene %s, sequence with the floor %llX, exclusive sequence %llX, talk partner %X, quest talk group %s, "
                 "inspecting %s, current line style %u speaker %X, Visione reading mode %s",
              s.hasCutscene ? std::to_string(s.cutscene).c_str() : "not read", s.hasCutscene ? std::to_string(s.exclusiveStage).c_str() : "not read",
              (unsigned long long)s.floor, (unsigned long long)s.exclusive, s.partner,
              s.groupA != 0xFFFFFFFF && s.groupB != 0xFFFFFFFF ? (std::to_string(s.groupA) + "/" + std::to_string(s.groupB)).c_str() : "none",
              !s.hasInspect ? "not read" : s.inspecting ? "yes" : "no", s.style, s.speakerKey, !s.hasVisione ? "not read" : s.visioneOn ? "on" : "off");
    return s.hasFloor ? std::string(b) : std::string("the dialogue manager could not be read; ") + b;
}

// Background thread, after each reading of the situation (s.talk is filled, ui.inc AutoTick): logs and publishes.
static void HoldTalkTick(const Situation& s)
{
    const DWORD now = ConvNow();
    TalkTrack& t = g_talkTrack;
    const int talk = s.talk > TalkNone && s.talk < TalkKindCount ? s.talk : TalkNone;
    if (talk != t.talk)
    {
        if (t.talk && t.logged)
        {
            if (talk) Log("hold: now %s (was %s for %.1f s)", kHoldWords[HoldWhyOfTalk(talk)], kHoldWords[HoldWhyOfTalk(t.talk)], (now - t.since) / 1000.0);
            else
                Log("hold: the game's own talk is over after %.1f s (%s) - the timers go on",
                    (now - t.since) / 1000.0, kHoldWords[HoldWhyOfTalk(t.talk)]);
        }
        if (!t.talk || !talk)                  // a change from one kind of talk to another is the same hold
        {
            t.since = now;
            t.logged = false;
        }
        t.talk = talk;
    }
    if (t.talk && !t.logged && now - t.since >= 1000)
    {
        t.logged = true;
        Log("hold: %s - Crimson Dialogue holds: its timers stand still, nothing new starts, a dialogue in progress is cut off (played again from the start "
            "once the game is quiet and the quiet time after the game talked has passed, if the interruption was short) (%s)", kHoldWords[HoldWhyOfTalk(t.talk)],
            TalkValues(s).c_str());
    }
    InterlockedExchange(&g_holdTalkNow, t.talk);
    Guard lk(g_lock);
    if (g_hold.talk != t.talk || g_hold.talkSince != t.since)
    {
        g_hold.talk = t.talk;
        g_hold.talkSince = t.since;
        HoldCombine(g_hold);
    }
}

// Offline checks: forget what was learned (a new session).
static void HoldReset()
{
    AcquireSRWLockExclusive(&g_holdLock);
    g_holdTrack = HoldTrack();
    ReleaseSRWLockExclusive(&g_holdLock);
    g_talkTrack = TalkTrack();
    g_sceneFight = SceneFightTrack();
    g_scenePlay = ScenePlayTrack();
    InterlockedExchange(&g_holdTalkNow, TalkNone);
    Guard lk(g_lock);
    g_hold = HoldView();
}

// ---- one of our lines in the game -----------------------------------------------------------------------------

// Where the game is with a line it took (the number its show routine returned): still in its list (state 1) with its
// own count of seconds and its length, gone from the list (0: said, or cut), or -1 when the list cannot be read now.
struct GameLine { int state = -1; float seconds = 0, length = 0; uint32_t lines = 0; };

static GameLine ReadGameLine(int id)
{
    GameLine g;
    const HoldApi& a = g_holdApi;
    if (!a.lines || id <= 0) return g;
    if (g_testWorldSync) g_testWorldSync();
    const uintptr_t m = DialogManager();
    if (!m) return g;
    uint32_t n = 0;
    uintptr_t list = 0;
    if (!FRd(m + a.mgrCount, n) || !FRd(m + a.mgrList, list) || n > 64 || (n && !IsPtr(list))) return g;
    uintptr_t recs[64];
    if (n && !FReadMem(list, recs, (size_t)n * 8)) return g;
    g.lines = n;
    for (uint32_t i = 0; i < n; ++i)
    {
        uint32_t num = 0;
        if (!IsPtr(recs[i]) || !FRd(recs[i] + a.recNumber, num)) return GameLine();   // a half-written list: ask again later
        if (num != (uint32_t)id) continue;
        float len = 0, extra = 0, count = 0;
        if (!FRd(recs[i] + a.recLength, len) || !FRd(recs[i] + a.recExtra, extra) || !FRd(recs[i] + a.recCount, count)) return GameLine();
        if (!(len == len) || !(extra == extra) || !(count == count)) return GameLine();
        g.state = 1;
        g.length = len + extra;
        g.seconds = count;
        return g;
    }
    g.state = 0;
    return g;
}

// ---- what the rest of the plugin uses ------------------------------------------------------------------------

// Copies the state into a reading of the situation (background thread, right after the reading).
static void HoldIntoSituation(Situation& s)
{
    const DWORD now = ConvNow();
    Guard lk(g_lock);
    const HoldView& v = g_hold;
    s.holdKnown = v.known;
    s.holding = v.holding;
    s.holdStill = v.stands;
    s.holdWhy = v.holding ? v.why : HoldNone;
    s.holdForSec = (int)((now - v.since) / 1000);
    s.worldClock = v.clockOk ? v.clock : -1;
    s.worldRate = v.rate;
    s.uiScale = v.menuOk ? v.uiScale : -1;
    s.loadStep = v.loadOk ? v.loadStep : -1;
    s.mapOpen = v.mapOk ? v.mapOpen : -1;
    s.front = v.front;
}

// The automatic player's clock (auto.inc gets it as its `now`): it runs with real time while the player is in the world
// and CDBanter does not hold, and stands still otherwise: while the game stands still (paused, a menu, the map, loading)
// and, from 0.7.7, while the game's own talk has the floor. Background thread; read by others through PlayClockNow.
static volatile DWORD g_playClock = 0;
static DWORD g_playClockReal = 0;
static bool g_playClockStarted = false;
// Time the play clock stood only because the game talked (its world ran on): the wait for a quiet moment counts it, since
// waiting out the game's talk is what that wait is for (auto.inc). Background thread.
static DWORD g_talkStoodMs = 0;

static DWORD PlayClockTick(const Situation& s, DWORD real)
{
    if (!g_playClockStarted)
    {
        g_playClockStarted = true;
        g_playClock = real;                       // it starts level with real time, so its values look like the ones before
    }
    else if (s.inWorld && !s.holding) g_playClock = g_playClock + (real - g_playClockReal);
    else if (s.inWorld && !s.holdStill) g_talkStoodMs += real - g_playClockReal;
    g_playClockReal = real;
    return g_playClock;
}

static DWORD PlayClockNow() { return g_playClockStarted ? (DWORD)g_playClock : ConvNow(); }

// How long the play clock stood because the game talked, since the last call (auto.inc, each round).
static DWORD PlayClockTakeTalkStood()
{
    const DWORD v = g_talkStoodMs;
    g_talkStoodMs = 0;
    return v;
}

// Offline checks: the clock level with real time again (after the stand-in world was rebuilt).
static void PlayClockReset()
{
    g_playClockStarted = false;
    g_playClockReal = 0;
    g_talkStoodMs = 0;
}
