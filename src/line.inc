// Saying one exact line: the voice file and the subtitle text are chosen by us, the rest is the
// game's own routine for showing a subtitle line. Included by ui.inc.
//
// The game keeps a "dialogue manager". Its show routine takes a filled-in record (who speaks,
// the text, the name of the voice file, how the line is presented) and decides by itself whether
// the line may be shown now - the game's own conversations win over ours there, the same way
// they win over its background chatter. If it accepts, it plays the voice at the character,
// shows the subtitle, moves the character's mouth, and returns a number for the line.
//
// Everything here was read from the program's code for build 2.05.00 (routines at image
// +0x5F1400 make a record for a character, +0x464550 set a text, +0x5F2920 show, +0x5F5570 stop;
// four of the game's own routines that show a line were used as the model). In Steam build 26776744
// the same routines sit 0x340 further on, unchanged in size (re\inv\port\FINDINGS.md); in 2.06 (Steam build
// 26949954) they sit at +0x625340 (make record), +0x474C40, +0x626860, +0x6295C0, the record's layout checked
// unchanged (re\inv\port\FINDINGS-2.06.md); in Steam build 27311695 at +0x63C7B0, +0x488C60, +0x63DD50, +0x640AE0, the
// dialogue manager's class found through the hub's set-up that builds it (that build has no class names; noname.inc). The addresses are
// not stored: each is found from a byte pattern that must match exactly once, and the layout of
// the record is checked against the code that fills it. If anything differs, exact lines stay
// switched off and the rest of the plugin keeps working.

namespace layout
{
    const char* const kClsDialogMgr = ".?AVGamePlayDialogManager@pa@@";

    // The subtitle record (0x170 bytes in this build).
    const uint32_t kRecSize      = 0x170;
    const uint32_t kRecName      = 0x00;   // speaker name (text holder), filled by the game from the character
    const uint32_t kRecText      = 0x08;   // subtitle text (text holder)
    const uint32_t kRecStyle     = 0x55;   // byte: how the line is presented, 0..13
    const uint32_t kRecEvent     = 0x60;   // text holder, normally empty
    const uint32_t kRecSource    = 0x68;   // sound source block
    const uint32_t kRecVoiceFile = 0x120;  // text holder: "<voice>_<line key>"
    const uint32_t kRecFace      = 0x128;  // reference to a face animation, normally none
    const uint32_t kRecKind      = 0x138;  // u32: which sound set-up plays the voice
    const uint32_t kRecMouth     = 0x158;  // byte, 1 = move the speaker's mouth (0: the game's sound routine leaves the face alone, 0.6.0)
    const uint32_t kRecHasText   = 0x15D;  // byte
    const uint32_t kRecScripted  = 0x15F;  // byte the game's scripted-line routine sets to 1; its scenes' own lines have 0 (see SayExact)
    const uint32_t kRecSeconds   = 0x168;  // float: how long the subtitle stays

    // Where the game's own routines keep the record on their stack; the patterns below contain it.
    // In the small routine that shows a line without a character. Two alternatives each ("2.05.00 | later"; the first one
    // found decides, CountAlternatives): in Steam build 26776744 that routine is handed the place for the line's number
    // separately, so the instruction right after each call differs (re\inv\port\FINDINGS.md). The bytes read from a match
    // sit at the same places in both.
    const char* const kPatLineShow  = "48 8B 05 ?? ?? ?? ?? 48 8B 48 20 45 33 C0 48 8D 95 B0 00 00 00 48 8B 89 28 12 00 00 E8 ?? ?? ?? ?? 89 87 60 01 00 00 | "
                                      "48 8B 05 ?? ?? ?? ?? 48 8B 48 20 45 33 C0 48 8D 95 B0 00 00 00 48 8B 89 28 12 00 00 E8 ?? ?? ?? ??";
    const char* const kPatLineStop  = "48 8B 05 ?? ?? ?? ?? 48 8B 48 20 48 8B 89 28 12 00 00 E8 ?? ?? ?? ?? 48 8B 87 38 01 00 00 | "
                                      "48 8B 05 ?? ?? ?? ?? 48 8B 48 20 48 8B 89 28 12 00 00 E8 ?? ?? ?? ?? B8 FF FF 00 00";
    const char* const kPatLineClean = "48 8D 8D D8 01 00 00 E8 ?? ?? ?? ?? 90 48 8D 8D D0 01 00 00 E8 ?? ?? ?? ?? 90 48 8D 8D 18 01 00 00 E8 ?? ?? ?? ?? 90 "
                                      "48 8D 8D 10 01 00 00 E8 ?? ?? ?? ?? 90 48 8D 8D B8 00 00 00 E8 ?? ?? ?? ?? 90 48 8D 8D B0 00 00 00 E8 ?? ?? ?? ??";
    // In the dialogue manager's routine for a line between the playable characters. From Steam build 26949954 ("2.06") that
    // routine looks its tables up the new way (re\inv\port\FINDINGS-2.06.md), so what follows the voice file's text and the
    // subtitle call differs; the call the plugin reads (+7, +0) sits at the same place in both alternatives.
    const char* const kPatLineCtor  = "49 8B D7 48 8D 8D B0 00 00 00 E8 ?? ?? ?? ?? 90 C6 85 05 01 00 00 06 41 8B 86 E8 00 00 00 89 85 08 01 00 00";
    const char* const kPatLineVoice = "48 8D 8D D0 01 00 00 E8 ?? ?? ?? ?? 48 8D 8D 68 02 00 00 E8 ?? ?? ?? ?? 48 8B 08 48 8B 39 | "
                                      "48 8D 8D D0 01 00 00 E8 ?? ?? ?? ?? 48 8B 15 ?? ?? ?? ?? 44 3B 62 20";
    const char* const kPatLineText  = "E8 ?? ?? ?? ?? C7 85 E8 01 00 00 26 00 00 00 45 84 E4 | "
                                      "E8 ?? ?? ?? ?? C7 85 E8 01 00 00 26 00 00 00 80 BD 70 02 00 00 00";
    // In the routine that starts the voice: the game adds one entry {file name, sound format} to the
    // list in the record's sound block. 0 as format means the game's default (its compressed format).
    const char* const kPatLinePush  = "48 8D 4F 20 48 8D 54 24 48 E8 ?? ?? ?? ?? 90 48 8D 4C 24 48 E8";
    const uint32_t kRecSoundList = 0x68 + 0x20;

    // A line's own hearing range (0.7.12, re\inv\presence\RANGE.md). Record +0x50 holds the squared range in metres. The
    // record routine puts the largest float there, meaning "the game's setting for the line's kind" (10 m for ours). A
    // smaller number is used as the range instead - when the game decides whether the line may start, and every frame while
    // it plays (beyond it the line is ended). The game's own companion chatter sets it the same way. The whole way from the
    // record to both checks is checked at start-up; if any step differs, CDBanter's lines keep the game's range for their
    // kind (as before 0.7.12) and the log says why.
    const uint32_t kRecRange = 0x50;
    const uint32_t kRecSequence = 0x28;    // u64: the scripted scene a line belongs to, 0 = none (copied to the manager's +0x98 when the line is shown)
    // the record routine's default: +0x50 = the largest float (0x1405F1489, inside the routine)
    const char* const kPatCtorRange = "48 C7 41 50 FF FF 7F 7F 40 88 71 54";
    // the show routine's question to its start check (0x1405F2438): record +0x50 and the hearing switch (+0x15E) go into
    // the question (base rsp+0x40, so the range at its +0x38), then the call to the start check
    // (Steam build 27311695: the question copies one more byte, +0x165, before the base - the base is read at +69 and the call at +91
    // there instead of +59 / +81; the second alternative)
    const char* const kPatRangeTake = "C5 FA 10 42 50 C5 FA 11 44 24 78 0F B6 82 5E 01 00 00 88 44 24 7C 0F B6 82 61 01 00 00 88 44 24 7D "
                                      "0F B6 82 5A 01 00 00 88 44 24 7E 0F B6 82 5B 01 00 00 88 44 24 7F 48 8D 44 24 40 48 89 44 24 20 "
                                      "4C 8B 8D ?? ?? 00 00 4D 8B C2 49 8B D7 48 8B CE E8 | "
                                      "C5 FA 10 42 50 C5 FA 11 44 24 78 0F B6 82 5E 01 00 00 88 44 24 7C 0F B6 82 61 01 00 00 88 44 24 7D "
                                      "0F B6 82 5A 01 00 00 88 44 24 7E 0F B6 82 5B 01 00 00 88 44 24 7F 0F B6 82 65 01 00 00 88 45 80 "
                                      "48 8D 44 24 40 48 89 44 24 20 4C 8B 8D ?? ?? 00 00 4D 8B C2 49 8B D7 48 8B CE E8";
    // the start check (0x1405F1E54, inside the routine called above): the question's range (+0x38) is used as the squared
    // range while it is below the largest float (the constant, read from the operand); otherwise the setting for the kind
    // (Steam build 27311695 keeps the range's address at rsp+0x30, not +0x28: the second alternative, read at the same places)
    const char* const kPatRangeRule = "49 8D 55 38 48 89 54 24 28 41 80 7D 3D 00 74 ?? C5 CA 5F 05 ?? ?? ?? ?? EB ?? C5 FA 10 0A "
                                      "C5 FA 10 05 ?? ?? ?? ?? C5 F8 2F C1 76 ?? C5 F8 57 C0 C5 F8 2E C1 77 ?? C5 F2 51 C1 | "
                                      "49 8D 55 38 48 89 54 24 30 41 80 7D 3D 00 74 ?? C5 CA 5F 05 ?? ?? ?? ?? EB ?? C5 FA 10 0A "
                                      "C5 FA 10 05 ?? ?? ?? ?? C5 F8 2F C1 76 ?? C5 F8 57 C0 C5 F8 2E C1 77 ?? C5 F2 51 C1";
    // ... and the range it used written back into record +0x50 before the record is copied into the list of lines (0x1405F24EF)
    const char* const kPatRangeBack = "C5 FA 10 44 24 78 C5 FA 11 47 50 0F B6 44 24 7D 88 87 61 01 00 00";
    // the per-frame cut (0x1405F794E): a line without a scene (+0x24 = -1), hearing switch on (+0x15E), range +0x50 above 0
    // and the squared distance beyond it -> ended
    const char* const kPatLineCut = "83 7B 24 FF 0F 85 ?? ?? ?? ?? 80 BB 5E 01 00 00 00 0F 84 ?? ?? ?? ?? C5 FA 10 43 50 C4 C1 78 2F C1 "
                                    "0F 86 ?? ?? ?? ?? C5 F8 2F F0 0F 86";
    // the game's own companion chatter squaring a range into its record's +0x50 (0x1405F9A31): the way the plugin does it. In
    // Steam build 26949954 the range sits at +0xC of its table record (+0x10 before) and other registers carry it (0x14062DBA0)
    const char* const kPatAiRange = "C5 FA 10 40 10 C5 FA 59 4B 10 EB ?? C5 FA 10 05 ?? ?? ?? ?? C5 FA 59 C8 C5 FA 11 4D F0 | "
                                    "C5 FA 10 41 0C C5 FA 59 4F 0C EB ?? C5 FA 10 05 ?? ?? ?? ?? C5 FA 59 C8 C5 FA 11 4D F0";
    // the setting hearingRangeMeters (metres): its default (= the "with you" distance) and its limits
    const int kHearRangeDefaultM = 80, kHearRangeMinM = 10, kHearRangeMaxM = 200;

    // Parts of a character the game's routines read without checking.
    const uint32_t kCompStatus    = 0x20;
    const uint32_t kCompEffect    = 0x60;
    const uint32_t kCompTransform = 0x1A0;
}

typedef void* (__fastcall* RecCtorFn)(void* rec, void* actor);
typedef void* (__fastcall* RecAssignFn)(void* holder, const char* text);
typedef int (__fastcall* RecShowFn)(void* manager, void* rec, void* actor);
typedef void (__fastcall* RecStopFn)(void* manager, int id);
typedef void (__fastcall* RecReleaseFn)(void* field);
struct SoundEntry { void* name; uint32_t format; uint32_t pad; };
typedef void (__fastcall* RecPushFn)(void* list, const SoundEntry* entry);

struct LineApi
{
    bool ready = false;
    char problem[200] = "not looked up yet";
    uintptr_t mgrGlobal = 0;     // address of a pointer; +offA -> +offB -> the dialogue manager
    uint32_t offA = 0, offB = 0;
    uintptr_t vtMgr = 0;
    uintptr_t fnCtor = 0, fnAssign = 0, fnShow = 0, fnStop = 0;
    uintptr_t fnRelFace = 0, fnRelText = 0, fnRelSource = 0;
    uintptr_t fnPush = 0;        // optional: needed only for recordings in another sound format than the game's own
    // (0.7.12) our lines carry their own hearing range (record +0x50, checked at start-up); false: the game's range for
    // their kind applies, as before; rangeWhy says why
    bool ownRange = false;
    char rangeWhy[200] = "not looked up yet";
    uintptr_t rangeRuleAt = 0, rangeCutAt = 0;   // where the start check and the per-frame cut read it (for the log)
};
static LineApi g_line;

// The hearing range CDBanter's lines carry, in metres (setting hearingRangeMeters; 0.7.12). A copy kept for any thread
// (the game's thread uses it when it makes a record): auto.inc's EffectiveSettings keeps it up to date.
static volatile LONG g_hearRangeM = layout::kHearRangeDefaultM;

static float OwnHearRangeM()
{
    const LONG v = g_hearRangeM;
    return (float)(v < layout::kHearRangeMinM ? layout::kHearRangeMinM : v > layout::kHearRangeMaxM ? layout::kHearRangeMaxM : v);
}

// How an exact line is presented. Both are values the game itself uses for lines that never
// outrank its story dialogue.
struct LineLook { const char* label; uint8_t style; uint32_t kind; bool scripted; };
static const LineLook kLineLooks[] = {
    {"like the game's scripted remarks", 0, 0x2A, true},
    {"like background chatter", 4, 0x28, false},
};
static const int kLineLookCount = (int)(sizeof(kLineLooks) / sizeof(kLineLooks[0]));
static volatile LONG g_lineLook = 0;

static int LineLookIndex()
{
    const LONG v = g_lineLook;
    return v < 0 ? 0 : v >= kLineLookCount ? kLineLookCount - 1 : (int)v;
}

enum { kLineRefused = -1, kLineFailed = -2, kLineNotSent = -3 };

// (0.6.0, CONTRACT.md 6x) How one line is said. In a cutscene the game shows only lines that belong to it, with style 0 (subtitle),
// 2 (narration), 5 or 9 (re\inv\FINDINGS.md, section d, step 3): the line carries the playing cutscene's handle, whatever look is
// chosen. A thought asks for no mouth movement, and in a cutscene it is a narration.
static const uint8_t kStyleSubtitle = 0, kStyleNarration = 2;
struct LineHow
{
    bool inCutscene = false, thought = false;
    bool noCutscene = false;     // back: not sent, no cutscene played at that moment (kLineRefused)
    int styleUsed = -1;          // back: the style it was sent with
};

// ---- finding the routines ---------------------------------------------------------------

static int ScanRaw(uintptr_t lo, uintptr_t hi, const uint8_t* bytes, const uint8_t* mask, size_t n, uintptr_t* first, int count)
{
    __try
    {
        if (hi - lo < n) return count;
        const uint8_t* p = (const uint8_t*)lo;
        const uint8_t* last = (const uint8_t*)hi - n;
        while (p <= last)
        {
            p = (const uint8_t*)memchr(p, bytes[0], last - p + 1);
            if (!p) break;
            size_t k = 1;
            while (k < n && (!mask[k] || p[k] == bytes[k])) ++k;
            if (k == n)
            {
                if (count == 0) *first = (uintptr_t)p;
                ++count;
            }
            ++p;
        }
    }
    __except (EXCEPTION_EXECUTE_HANDLER)
    {
    }
    return count;
}

// How many times a pattern occurs in a section; *first gets the first place.
static int CountInSection(const Section& s, const Pattern& p, uintptr_t* first)
{
    if (p.bytes.empty() || !p.mask[0]) return 0;
    // neighbouring readable stretches are joined, so a match across their border is not missed
    std::vector<std::pair<uintptr_t, uintptr_t>> runs;
    ForReadable(s, [&](uintptr_t lo, uintptr_t hi) {
        if (!runs.empty() && runs.back().second == lo) runs.back().second = hi;
        else runs.emplace_back(lo, hi);
    });
    int count = 0;
    for (const auto& r : runs) count = ScanRaw(r.first, r.second, p.bytes.data(), p.mask.data(), p.bytes.size(), first, count);
    return count;
}

// A pattern may hold alternatives for different game builds, separated by '|' ("2.05.00 | later"). The first alternative
// found at all decides, and like any pattern it must then be found exactly once. Most alternatives keep the bytes the plugin
// reads from a match at the same places; where a game build moved them (0.8.1, Steam build 26949954), `which` says which
// alternative decided (0 = the first) and the reader takes the places for that one. A pattern without '|' is counted as before.
static int CountAlternatives(const Section& s, const char* sig, uintptr_t* first, int* which = nullptr)
{
    const std::string all(sig);
    size_t from = 0;
    for (int k = 0;; ++k)
    {
        const size_t bar = all.find('|', from);
        const std::string alt = all.substr(from, bar == std::string::npos ? std::string::npos : bar - from);
        const int n = CountInSection(s, MakePattern(alt.c_str()), first);
        if (which) *which = k;
        if (n || bar == std::string::npos) return n;
        from = bar + 1;
    }
}

// The same inside a small stretch already read (a routine): offset of the only match, -1 none, -2 more than one; the first
// alternative found at all decides.
static int FindUniqueAlternatives(const std::vector<uint8_t>& buf, const char* sig, int* which = nullptr)
{
    const std::string all(sig);
    size_t from = 0;
    for (int k = 0;; ++k)
    {
        const size_t bar = all.find('|', from);
        const std::string alt = all.substr(from, bar == std::string::npos ? std::string::npos : bar - from);
        const int at = FindUnique(buf, MakePattern(alt.c_str()));
        if (which) *which = k;
        if (at != -1 || bar == std::string::npos) return at;
        from = bar + 1;
    }
}

static uintptr_t CallTarget(uintptr_t callAt)   // callAt points at the E8 byte
{
    int32_t rel = 0;
    if (!Rd(callAt + 1, rel)) return 0;
    return callAt + 5 + rel;
}

static bool HasBytes(uintptr_t at, size_t span, const char* sig)
{
    const Pattern p = MakePattern(sig);
    std::vector<uint8_t> buf(span);
    if (!ReadMem(at, buf.data(), span)) return false;
    return FindUnique(buf, p) != -1;   // once or more
}

// True when fn is the first instruction of a function. Some of the game's routines are a single
// jump to their body elsewhere in the program; those count when the body is a function start.
static bool StartsFunction(uintptr_t fn)
{
    if (!InImage(fn)) return false;
    uintptr_t b = 0, e = 0;
    if (FunctionBounds(fn, &b, &e)) return b == fn;
    const uintptr_t body = FollowJump(fn);
    return body != fn && InImage(body) && FunctionBounds(body, &b, &e) && b == body;
}

// (0.7.12) Can our lines carry their own hearing range? Follows the record's +0x50 the whole way (RANGE.md): the record
// routine leaves the largest float there; the show routine copies it into its question to the start check; the start check
// uses it as the squared range while it is below the largest float; the show routine writes the range back into +0x50 before
// the record is copied; the per-frame cut reads +0x50. The game's own chatter writes a squared range there the same way.
// Each pattern must match exactly once and the pieces must fit together; a.rangeWhy names the first that does not.
static bool ResolveOwnRange(const Section& code, LineApi& a)
{
    a.ownRange = false;
    a.rangeRuleAt = a.rangeCutAt = 0;
    auto no = [&](const char* why) {
        strcpy_s(a.rangeWhy, why);
        return false;
    };
    struct Want { const char* name; const char* sig; uintptr_t at; int which; };
    Want want[] = {{"the show routine's question", layout::kPatRangeTake, 0, 0}, {"the start check's rule", layout::kPatRangeRule, 0, 0},
                   {"the range written back", layout::kPatRangeBack, 0, 0}, {"the per-frame cut", layout::kPatLineCut, 0, 0},
                   {"the game's own chatter range", layout::kPatAiRange, 0, 0}};
    for (Want& w : want)
    {
        const int n = CountAlternatives(code, w.sig, &w.at, &w.which);
        if (n != 1)
        {
            char msg[200];
            sprintf_s(msg, "the pattern for %s was found %d times (need exactly one)", w.name, n);
            return no(msg);
        }
    }
    const uintptr_t take = want[0].at, rule = want[1].at, back = want[2].at;
    if (!HasBytes(a.fnCtor, 0x200, layout::kPatCtorRange)) return no("the record routine does not leave the largest float in +0x50");
    uint8_t recOff = 0, slot = 0, base = 0, ruleSlot = 0, backSlot = 0, backOff = 0;
    const int moved = want[0].which == 0 ? 0 : 10;   // Steam build 27311695: the base and the call 10 bytes later (one more byte copied)
    if (!Rd(take + 4, recOff) || !Rd(take + 10, slot) || !Rd(take + 59 + moved, base) || !Rd(rule + 3, ruleSlot) || !Rd(back + 5, backSlot) ||
        !Rd(back + 10, backOff))
        return no("could not read the patterns' bytes");
    if (recOff != layout::kRecRange || backOff != layout::kRecRange) return no("the range is not at record +0x50");
    if ((uint32_t)base + ruleSlot != slot || backSlot != slot) return no("the start check reads another place than the record's range is copied to");
    const uintptr_t check = CallTarget(take + 81 + moved);
    uintptr_t b = 0, e = 0;
    if (!InImage(check) || !FunctionBounds(check, &b, &e) || b != check || rule < b || rule >= e)
        return no("the start check's rule is not inside the routine the show routine asks");
    if (back <= take || back - take > 0x200) return no("the range is not written back right after the start check");
    int32_t rel = 0;
    float largest = 0;
    if (!Rd(rule + 34, rel) || !Rd(rule + 38 + rel, largest) || largest < 3.0e38f) return no("the start check compares with another number than the largest float");
    a.rangeRuleAt = rule;
    a.rangeCutAt = want[3].at;
    a.ownRange = true;
    a.rangeWhy[0] = 0;
    return true;
}

static uintptr_t NoNameDialogManager(const Section& code, uint32_t offB);   // noname.inc

static bool ResolveLineApi()
{
    LineApi a;
    auto fail = [&](const char* what) {
        g_line = LineApi();
        strcpy_s(g_line.problem, what);
        Log("exact lines: OFF - %s", what);
        return false;
    };
    if (!g.ready) return fail("the basic lookups did not succeed");
    ForgetRegions();
    LARGE_INTEGER t0, t1, freq;
    QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&t0);

    const Section* code = nullptr;
    for (const Section& s : g_sections)
        if (g.fnShow >= s.va && g.fnShow < s.va + s.size) code = &s;
    if (!code) return fail("the game's code section was not found");

    bool namedMgr = true;
    std::vector<uintptr_t> vt = FindVtables(layout::kClsDialogMgr, &namedMgr);
    if (namedMgr && vt.empty()) return fail("the game's talk manager class was not found");
    a.vtMgr = vt.empty() ? 0 : vt[0];   // (no class names, Steam build 27311695: found below, once the show routine says where it hangs)

    struct Want { const char* name; const char* sig; uintptr_t at; };
    Want want[] = {{"show", layout::kPatLineShow, 0}, {"stop", layout::kPatLineStop, 0}, {"make record", layout::kPatLineCtor, 0},
                   {"voice file", layout::kPatLineVoice, 0}, {"set text", layout::kPatLineText, 0}};
    for (Want& w : want)
    {
        const int n = CountAlternatives(*code, w.sig, &w.at);
        Log("exact lines: pattern '%s' found %d time(s)%s", w.name, n, n == 1 ? "" : " - need exactly one");
        if (n != 1)
        {
            char msg[160];
            sprintf_s(msg, "this game version shows lines differently (pattern '%s' found %d times)", w.name, n);
            return fail(msg);
        }
    }
    const uintptr_t mShow = want[0].at, mStop = want[1].at, mCtor = want[2].at, mVoice = want[3].at, mText = want[4].at;

    int32_t rel = 0;
    uint8_t offA = 0, offA2 = 0;
    uint32_t offB = 0, offB2 = 0;
    if (!Rd(mShow + 3, rel) || !Rd(mShow + 10, offA) || !Rd(mShow + 24, offB)) return fail("could not read the show routine");
    a.mgrGlobal = mShow + 7 + rel;
    a.offA = offA;
    a.offB = offB;
    a.fnShow = CallTarget(mShow + 28);
    if (!Rd(mStop + 3, rel) || !Rd(mStop + 10, offA2) || !Rd(mStop + 14, offB2)) return fail("could not read the stop routine");
    if (mStop + 7 + rel != a.mgrGlobal || offA2 != offA || offB2 != offB) return fail("the show and stop routines disagree about where the talk manager is");
    a.fnStop = CallTarget(mStop + 18);
    if (!namedMgr)
    {
        a.vtMgr = NoNameDialogManager(*code, a.offB);
        if (!a.vtMgr) return fail("the game's talk manager was not found through the game's code (this game version has no class names)");
    }
    a.fnCtor = CallTarget(mCtor + 10);
    a.fnAssign = CallTarget(mVoice + 7);
    const uintptr_t fnSetText = FollowJump(CallTarget(mText));

    // the clean-up that follows the show call in the same routine
    {
        std::vector<uint8_t> buf(0x100);
        if (!ReadMem(mShow, buf.data(), buf.size())) return fail("could not read the code after the show call");
        const int c = FindUniqueAlternatives(buf, layout::kPatLineClean);
        if (c < 0) return fail("the clean-up after the show call looks different");
        uintptr_t t[6];
        for (int i = 0; i < 6; ++i) t[i] = CallTarget(mShow + c + 13 * i + 7);
        if (t[1] != t[3] || t[1] != t[4] || t[1] != t[5]) return fail("the clean-up routines are not the expected ones");
        a.fnRelFace = t[0];
        a.fnRelText = t[1];
        a.fnRelSource = t[2];
    }

    const uintptr_t fns[] = {a.fnCtor, a.fnAssign, a.fnShow, a.fnStop, a.fnRelFace, a.fnRelText, a.fnRelSource};
    for (uintptr_t f : fns)
        if (!StartsFunction(f)) return fail("a routine the patterns point at is not the start of a function");
    if (!InImage(a.mgrGlobal) || !InImage(fnSetText)) return fail("an address falls outside the game image");

    // The record's layout, checked against the code that fills it.
    const bool ctorOk = HasBytes(a.fnCtor, 0x200, "C7 83 38 01 00 00 6D 00 00 00") &&       // kind at +0x138
                        HasBytes(a.fnCtor, 0x200, "C7 83 58 01 00 00 01 01 01 01") &&       // flags at +0x158
                        HasBytes(a.fnCtor, 0x200, "48 C7 83 5C 01 00 00 00 00 01 00") &&    // flags at +0x15C
                        HasBytes(a.fnCtor, 0x200, "48 89 B3 68 01 00 00") &&                // seconds at +0x168
                        HasBytes(a.fnCtor, 0x200, "4C 89 83 20 01 00 00") &&                // voice file at +0x120
                        HasBytes(a.fnCtor, 0x200, "48 89 B3 28 01 00 00");                  // face animation at +0x128
    const bool showOk = HasBytes(a.fnShow, 0x400, "B9 70 01 00 00") && HasBytes(a.fnShow, 0x400, "44 8B 77 1C");   // size 0x170, id at +0x1C
    const bool textOk = HasBytes(fnSetText, 0xC0, "48 8D 4B 08") && HasBytes(fnSetText, 0xC0, "C6 83 5D 01 00 00 01") &&
                        HasBytes(fnSetText, 0xC0, "C5 FA 11 8B 68 01 00 00");
    Log("exact lines: record layout checks: make record %s, show %s, set text %s", ctorOk ? "ok" : "DIFFERENT", showOk ? "ok" : "DIFFERENT",
        textOk ? "ok" : "DIFFERENT");
    if (!ctorOk || !showOk || !textOk) return fail("this game version lays the subtitle record out differently");

    {
        // optional extra: telling the sound engine the format of one line's file (for the user's own recordings)
        uintptr_t at = 0;
        const int n = CountAlternatives(*code, layout::kPatLinePush, &at);
        const uintptr_t fn = n == 1 ? CallTarget(at + 9) : 0;
        if (fn && StartsFunction(fn)) a.fnPush = fn;
        Log("exact lines: own sound formats %s (pattern found %d time(s))", a.fnPush ? "possible" : "NOT possible in this game version", n);
    }
    if (ResolveOwnRange(*code, a))
        Log("exact lines: own hearing range - record check passed: record +0x50 is the range the game's start check uses (image+0x%llX) and its "
            "per-frame check ends a line by (image+0x%llX)",
            (unsigned long long)(a.rangeRuleAt - g_base), (unsigned long long)(a.rangeCutAt - g_base));
    else Log("exact lines: own hearing range NOT possible - record check failed: %s. Crimson Dialogue's lines keep the game's range for their kind (10 m), as before",
             a.rangeWhy);
    QueryPerformanceCounter(&t1);
    a.ready = true;
    a.problem[0] = 0;
    g_line = a;
    Log("exact lines: ready (manager through image+0x%llX +0x%X +0x%X; make record image+0x%llX, set text image+0x%llX, show image+0x%llX, "
        "stop image+0x%llX; found in %.0f ms)",
        (unsigned long long)(a.mgrGlobal - g_base), a.offA, a.offB, (unsigned long long)(a.fnCtor - g_base),
        (unsigned long long)(a.fnAssign - g_base), (unsigned long long)(a.fnShow - g_base), (unsigned long long)(a.fnStop - g_base),
        (t1.QuadPart - t0.QuadPart) * 1000.0 / freq.QuadPart);
    return true;
}

// ---- using them -------------------------------------------------------------------------

static uintptr_t DialogManager()
{
    if (!g_line.ready) return 0;
    const uintptr_t a = FRdPtr(g_line.mgrGlobal);
    if (!IsPtr(a)) return 0;
    const uintptr_t b = FRdPtr(a + g_line.offA);
    if (!IsPtr(b)) return 0;
    const uintptr_t m = FRdPtr(b + g_line.offB);
    if (!IsPtr(m) || FRdPtr(m) != g_line.vtMgr) return 0;
    return m;
}

// The game's routines read these parts of a character without checking them, so we do.
// Returns null when all are there, else which one is missing (for the log).
static const char* MissingPart(uintptr_t actor)
{
    uint8_t probe = 0;
    if (!InImage(FRdPtr(actor))) return "its class table";
    const uintptr_t desc = FRdPtr(actor + layout::kActorTypeDesc);
    if (!IsPtr(desc) || !FRd(desc + 1, probe)) return "its kind record";
    const uintptr_t comps = FRdPtr(actor + g.offComps);
    if (!IsPtr(comps)) return "its list of parts";
    const uintptr_t status = FRdPtr(comps + layout::kCompStatus);
    if (!IsPtr(status) || !FRd(status + 0x293, probe)) return "the status part";
    const uintptr_t ctl = FRdPtr(comps + layout::kCompCharControl);
    if (!IsPtr(ctl) || FRdPtr(ctl) != g.vtCharControl) return "the character-control part";
    const uintptr_t effect = FRdPtr(comps + layout::kCompEffect);
    if (!IsPtr(effect)) return "the effect part";
    const uintptr_t sound = FRdPtr(effect + 0x18);
    if (!IsPtr(sound) || !FRd(sound + 0x70, probe)) return "the sound source";
    if (!IsPtr(FRdPtr(comps + layout::kCompTransform))) return "the position part";
    return nullptr;
}

// What the game's "may this line be shown now" routine checks (image+0x5F2390 -> +0x5F1AA0; FINDINGS.md section d and
// re\inv\fin\refusal.md), read at the moment the game refused one of our lines, so the refusal can be named. Filled on
// the game's thread (plain reads, through the shared copy of readable memory: microseconds); turned into words on ours.
struct RefusalFacts
{
    bool have = false;
    int speakerBlocked = -1;                    // 1: the speaker's status part forbids speech (+0x293); -1 not readable
    bool groupSeen[2] = {}, groupHas[2] = {};   // a group object on the steered (0) / main (1) character; the speaker in its list
    uint8_t groupFlag[2] = {};                  // its byte the game also requires to be set
    uintptr_t groupClass[2] = {};               // its class table (named on our thread)
    bool sceneSeen = false;                     // the scene-change value the game compares with a limit
    float sceneValue = 0, sceneLimit = 0;
    uint64_t sceneSequence = 0;                 // a running sequence that may speak during it
    bool stageSeen = false;
    uint64_t cutscene = 0, exclusiveStage = 0;  // the scripted-scene handle and the exclusive one (low 29 bits count)
    bool managerSeen = false;
    uint64_t exclusive = 0, floor = 0;
    uint32_t partner = 0, groupA = 0xFFFFFFFF, groupB = 0xFFFFFFFF;
    uint8_t style = 14;
    int inspecting = -1;
    bool distanceSeen = false;
    float distance = 0, range = 0;              // from the speaker to the steered character; the line's hearing range
    uint8_t hearingCheck = 0;                   // the record's switch for the hearing-range test
    uint64_t lineScene = 0;                     // (0.5.0) the scene our line was sent as part of, 0 = none
};

struct LineCall
{
    uintptr_t manager, actor;
    const char* voiceFile;
    const char* text;
    float seconds;
    uint8_t style;
    uint32_t kind;
    bool scripted;
    uint32_t format;             // 0 = the game's own format; 1 = uncompressed (the user's own recordings)
    uint64_t scene;              // (0.5.0) the scripted scene the line belongs to, 0 = none (SceneForOurLine)
    float rangeSq;               // (0.7.12) the line's own hearing range, squared metres; 0 = the game's range for the kind
    bool stillMouth = false;     // (0.6.0) a thought: no mouth movement
};

// The call itself. Nothing in here may need C++ clean-up: a fault inside the game is caught. `range` and `check` get
// the hearing range and its switch the line goes to the game with (record +0x50, +0x15E). `own` (0.7.12): the line's own
// range was written (only over the largest float the record routine puts there, as checked at start-up).
static int CallShowLine(const LineApi* api, const LineCall* c, float* range, uint8_t* check, bool* own)
{
    __declspec(align(16)) uint8_t rec[0x200];
    memset(rec, 0, sizeof(rec));
    *own = false;
    __try
    {
        ((RecCtorFn)api->fnCtor)(rec, (void*)c->actor);
        float* const slot = (float*)(rec + layout::kRecRange);
        if (c->rangeSq > 0 && c->rangeSq < 1.0e30f && *slot >= 3.0e38f)
        {
            *slot = c->rangeSq;                  // the game's start check and its per-frame check use this instead of 10 m
            *own = true;
        }
        *range = *slot;
        *check = rec[0x15E];
        // The record routine leaves the game's one shared "empty text" in both of these fields (read in its code:
        // 0x1405F1495 and 0x1405F1537). Only that value may be copied without counting a user, so check it is so.
        void* const emptyText = *(void**)(rec + layout::kRecEvent);
        const bool asExpected = emptyText && emptyText == *(void**)(rec + layout::kRecVoiceFile);
        int id = kLineNotSent;
        if (!c->format || (api->fnPush && asExpected))
        {
            rec[layout::kRecStyle] = c->style;
            if (c->scene) *(uint64_t*)(rec + layout::kRecSequence) = c->scene;
            *(uint32_t*)(rec + layout::kRecKind) = c->kind;
            if (c->scripted) rec[layout::kRecScripted] = 1;
            if (c->stillMouth && rec[layout::kRecMouth] == 1) rec[layout::kRecMouth] = 0;   // only over the 1 the record routine puts there
            ((RecAssignFn)api->fnAssign)(rec + layout::kRecVoiceFile, c->voiceFile);
            ((RecAssignFn)api->fnAssign)(rec + layout::kRecText, c->text);
            *(float*)(rec + layout::kRecSeconds) = c->seconds;
            rec[layout::kRecHasText] = 1;
            if (c->format)
            {
                // our own entry for this file, with its format, ahead of the one the game adds itself
                SoundEntry e{};
                e.name = emptyText;
                ((RecAssignFn)api->fnAssign)(&e.name, c->voiceFile);
                e.format = c->format;
                ((RecPushFn)api->fnPush)(rec + layout::kRecSoundList, &e);   // the game copies the entry and counts itself as a user
                ((RecReleaseFn)api->fnRelText)(&e.name);
            }
            id = ((RecShowFn)api->fnShow)((void*)c->manager, rec, (void*)c->actor);
        }
        // the game copies the record; ours is released the way the game's own routines do it
        ((RecReleaseFn)api->fnRelFace)(rec + layout::kRecFace);
        ((RecReleaseFn)api->fnRelText)(rec + layout::kRecVoiceFile);
        ((RecReleaseFn)api->fnRelSource)(rec + layout::kRecSource);
        ((RecReleaseFn)api->fnRelText)(rec + layout::kRecEvent);
        ((RecReleaseFn)api->fnRelText)(rec + layout::kRecText);
        ((RecReleaseFn)api->fnRelText)(rec + layout::kRecName);
        return id;
    }
    __except (EXCEPTION_EXECUTE_HANDLER)
    {
        return kLineFailed;
    }
}

static int CallStopLine(const LineApi* api, uintptr_t manager, int id)
{
    __try
    {
        ((RecStopFn)api->fnStop)((void*)manager, id);
        return 1;
    }
    __except (EXCEPTION_EXECUTE_HANDLER)
    {
        return 0;
    }
}

static bool PlainName(const char* s)
{
    if (!*s) return false;
    for (; *s; ++s)
        if (!((*s >= 'a' && *s <= 'z') || (*s >= 'A' && *s <= 'Z') || (*s >= '0' && *s <= '9') || *s == '_' || *s == '-')) return false;
    return true;
}

static DWORD ConvNow();       // convo.inc

// (0.5.1) The lines CDBanter gave the game, noted on the game's thread right before the call that shows one, so there is no
// moment at which such a line is on screen and not known as CDBanter's own. The playback learns of its line only when it picks
// the result up, some milliseconds later; a look at the game in between took Damiane's line for a story line of the game and cut
// it off (seen 2026-12-24: 3 of 31 lines - the first of a dialogue, or one after a long pause). Kept apart from the playback, so
// a line that is being stopped is known too. Written by the thread that says the line, without a lock.
struct OwnLine
{
    volatile LONG64 who = 0;     // the speaker's key << 8 | the look's style + 1, 0 = free
    volatile LONG id = 0;        // the game's number, 0 = the call is still running
    volatile LONG until = 0;     // ConvNow() from which it no longer counts
};
static const int kOwnLines = 8;
static OwnLine g_ownLines[kOwnLines];
static volatile LONG g_ownLineAt = 0;

static LONG64 OwnLineWho(uint32_t key, uint8_t style) { return ((LONG64)key << 8) | (LONG64)(style + 1); }

static OwnLine& NoteOwnLine(uint32_t key, uint8_t style, float seconds)
{
    OwnLine& o = g_ownLines[(uint32_t)InterlockedIncrement(&g_ownLineAt) % kOwnLines];
    InterlockedExchange64(&o.who, 0);
    InterlockedExchange(&o.id, 0);
    InterlockedExchange(&o.until, (LONG)(ConvNow() + (DWORD)(seconds * 1000.0f) + 600));
    InterlockedExchange64(&o.who, OwnLineWho(key, style));
    return o;
}

static void ReadRefusalFacts(uintptr_t manager, uintptr_t speaker, float range, uint8_t check, RefusalFacts* f);   // sense.inc
static uint64_t SceneForOurLine(bool inCutscene = false);                                                          // sense.inc

static double LineMs(const LARGE_INTEGER& a, const LARGE_INTEGER& b)
{
    LARGE_INTEGER f;
    QueryPerformanceFrequency(&f);
    return (b.QuadPart - a.QuadPart) * 1000.0 / f.QuadPart;
}

// Makes the character with this key say one line. Returns the game's number for the line (above
// zero), kLineRefused when the game did not allow it now, kLineFailed when the call broke,
// kLineNotSent when we did not try (why says what was wrong). `facts` (optional) gets what the game's
// refusal routine checks, when it refuses. `how` (0.6.0, optional): said in a cutscene, as a thought.
static int SayExact(uint32_t actorKey, uintptr_t expectActor, const char* who, const char* voice, const char* lineKey, const char* text, int durMs,
                    char* why, size_t whyN, uint32_t format = 0, RefusalFacts* facts = nullptr, LineHow* how = nullptr)
{
    LARGE_INTEGER t0, t1, t2, t3;
    QueryPerformanceCounter(&t0);
    why[0] = 0;
    if (!g_line.ready)
    {
        sprintf_s(why, whyN, "Exact lines are off: %s", g_line.problem);
        return kLineNotSent;
    }
    if (!PlainName(voice) || !PlainName(lineKey) || strlen(voice) + strlen(lineKey) > 200)
    {
        sprintf_s(why, whyN, "Not sent: the line has no usable voice or key");
        return kLineNotSent;
    }
    ForgetRegions();
    const uintptr_t actor = FindActorByKey(actorKey);
    if (!actor || actor != expectActor)
    {
        sprintf_s(why, whyN, "Not sent: %s is no longer in the world", who);
        return kLineNotSent;
    }
    if (const char* missing = MissingPart(actor))
    {
        sprintf_s(why, whyN, "Not sent: %s is not fully set up for speaking right now", who);
        Log("line: not sent for %s - the character lacks %s", who, missing);
        return kLineNotSent;
    }
    const uintptr_t manager = DialogManager();
    if (!manager)
    {
        sprintf_s(why, whyN, "Not sent: the game's talk manager is not there right now");
        return kLineNotSent;
    }
    char file[256];
    sprintf_s(file, "%s_%s", voice, lineKey);
    const bool inCutscene = how && how->inCutscene, thought = how && how->thought;
    LineLook look = kLineLooks[inCutscene ? 0 : LineLookIndex()];
    if (inCutscene) look.style = thought ? kStyleNarration : kStyleSubtitle;
    LineCall c;
    c.manager = manager;
    c.actor = actor;
    c.voiceFile = file;
    c.text = text && *text ? text : " ";
    c.seconds = durMs > 0 ? durMs / 1000.0f + 0.3f : std::max(1.5f, std::min(12.0f, 1.0f + 0.06f * (float)strlen(c.text)));
    c.style = look.style;
    c.kind = look.kind;
    c.scripted = look.scripted;
    c.format = format;
    c.stillMouth = thought;
    c.scene = SceneForOurLine(inCutscene);
    if (inCutscene && !c.scene)
    {
        how->noCutscene = true;
        sprintf_s(why, whyN, "no cutscene plays at this moment");
        return kLineRefused;
    }
    // (0.6.0) When a scene takes the screen (its black bars come on), the game stops every line in its list except those that
    // carry the scene's handle and do not have this mark (its routine for that reads record +0x28 and +0x15F). The game's own
    // lines of a scene never have it, so ours that belong to one go without it too.
    if (c.scene) c.scripted = false;
    if (how) how->styleUsed = look.style;
    // (0.7.12) the line's own hearing range, every look: the setting, squared as the game keeps it
    const float hear = OwnHearRangeM();
    c.rangeSq = g_line.ownRange ? hear * hear : 0.0f;
    if (format && !g_line.fnPush)
    {
        sprintf_s(why, whyN, "Not sent: this game version does not let the plugin name a sound format");
        return kLineNotSent;
    }
    float range = 0;
    uint8_t check = 0;
    bool own = false;
    QueryPerformanceCounter(&t1);
    OwnLine& mine = NoteOwnLine(actorKey, look.style, c.seconds);
    const int id = CallShowLine(&g_line, &c, &range, &check, &own);
    if (id > 0) InterlockedExchange(&mine.id, id);
    else InterlockedExchange64(&mine.who, 0);
    QueryPerformanceCounter(&t2);
    if (g_line.ownRange && !own && id != kLineFailed)
    {
        static volatile LONG said = 0;
        if (!InterlockedExchange(&said, 1))
            Log("line: the game's record held %g as its hearing range instead of the largest float - the line went with the game's own range "
                "(said once)", range);
    }
    if (id == kLineNotSent)
    {
        Log("line: '%s' not sent: the game's record does not look as expected, so its sound format could not be named", file);
        sprintf_s(why, whyN, "Not sent: the game's record looks different than expected, so the sound format could not be named");
        return kLineNotSent;
    }
    if (format) Log("line: '%s' was announced to the sound engine as format %u", file, format);
    if (id == kLineFailed) sprintf_s(why, whyN, "The call failed inside the game (see CrimsonDialogue.log)");
    // what the game's refusal routine checks, read now while it still holds (the words are made on our own thread)
    if (id == kLineRefused && facts) 
    {
        ReadRefusalFacts(manager, actor, range, check, facts);
        facts->lineScene = c.scene;
    }
    QueryPerformanceCounter(&t3);
    char heard[48];
    if (own) sprintf_s(heard, "heard up to %.0f m", sqrtf(range));
    else strcpy_s(heard, "the game's range for its kind");
    char scene[48] = "";
    if (c.scene) sprintf_s(scene, ", as part of %s %llX", inCutscene ? "cutscene" : "scene", (unsigned long long)c.scene);
    Log("line: %s %s '%s' (%.1f s, look %ld, style %u, %s%s) -> %s%d, thread %lu; the plugin's checks %.2f ms, the game's routines %.2f ms%s", who,
        thought ? "thinks" : "says", file, c.seconds, (long)g_lineLook, look.style, heard, scene, id > 0 ? "shown, number " : id == kLineRefused ? "the game refused it for now, " : "THE CALL FAILED, ", id, GetCurrentThreadId(),
        LineMs(t0, t1) + LineMs(t2, t3), LineMs(t1, t2), id == kLineRefused ? " (the reason follows)" : "");
    return id;
}

static bool StopExact(int id)
{
    if (id <= 0) return false;
    ForgetRegions();
    const uintptr_t manager = DialogManager();
    if (!manager) return false;
    const int ok = CallStopLine(&g_line, manager, id);
    Log("line: stop number %d -> %s", id, ok ? "asked" : "THE CALL FAILED");
    return ok != 0;
}
