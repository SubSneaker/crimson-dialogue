// Finding the game's classes without their names. Included by ui.inc (after sense.inc).
//
// Steam build 27311695 (2026-12-11) was built without the names of the game's own classes: every lookup by class name finds
// nothing, although the classes are where they always were and work as before (re\inv\port\FINDINGS-27311695.md, section 1).
// Each class the plugin needs is found here through the game's own code instead, by the routes of that file (section 3; the
// script re\inv\port\classfind.py takes the same routes in Python and prints the proof, classfind-27311695.txt):
//   route 1  the "show AI dialog" handler: the one routine of the program that holds all four of the handler's patterns
//   route 2  a part of a character: the game adds every part through one routine, handing it the part's slot (mov r8d, slot/8);
//            the class table written into the new part right before is that part's class. The client's own routines are
//            the one that adds the special-mode part (route 3) and the routines it calls before its first part
//   route 3  a class by a routine at a known entry of its table (the routine found by its own pattern)
//   route 4  a data table: its global, the one-line routine that registers it ("mov [global], rcx; ret", entry 2 of the
//            table's class and of its template base), the class whose entry 8 is its own (the base's is shared by many)
//   route 5  objects reached through the game's own code: the player's user object (the "self user actor" getter), the
//            dialogue manager (the hub's set-up that builds it), the quest manager (the class the client quest part builds)
// Used ONLY for a class whose name the program does not hold at all; a build that has the names never comes here. Every
// result is checked like a class found by name (each must be a class table of the program, each route must give exactly one
// answer), and what depends on a class that is not found stays off with the reason in the log, as before. The class of a
// character's animation set has no route in the code: it is learned while the game runs (ui.inc LearnPackageGroup).

namespace layout
{
    // the game's "add part" routine (image+0x237CC30 in Steam build 27311695)
    const char* const kPatAddPart = "48 89 6C 24 10 56 57 41 56 48 83 EC 60 48 8B F1 41 8B E8 49 8B 09 4D 8B F1 48 8B FA 48 85 C9 75";
    // the game's "self user actor" getter (image+0xA27940): the user object at +0x58 (+29) of what it is handed. The same
    // routine shape exists with +0x50 and +0x18 (other getters), so the +0x58 is part of the pattern
    const char* const kPatSelfUser = "48 89 5C 24 08 48 89 54 24 10 57 48 83 EC 30 48 8B DA C7 44 24 20 00 00 00 00 48 8B 79 58 48 85 FF 74 ?? "
                                     "BA 04 00 00 00 41 B8 10 00 00 00 48 8B 07 48 8B CF FF 90 C0 00 00 00";
    // the game's "steered / controlled character" getter (image+0xA27EF0 in Steam build 27471360): loads user = [holder + offB] (+3)
    // and then steered = [user + offSteered] (+7, 0xD8), followed by the same actor-validity check as kPatSelfUser
    const char* const kPatSelfSteered = "49 8B 46 ?? 4C 8B B0 ?? ?? 00 00 4D 85 F6 74 ?? "
                                        "BA 04 00 00 00 41 B8 10 00 00 00 49 8B 06 49 8B CE FF 90 C0 00 00 00";
    // the hub's set-up building the dialogue manager (0x140AB98C0): its class table at +18 (lea rcx), written into the new object
    const char* const kPatDialogMgrNew = "48 8B 86 ?? ?? 00 00 48 8D 9F ?? ?? 00 00 48 89 5F 08 48 8D 0D ?? ?? ?? ?? 48 89 0F";
    // a data table registering itself: mov [global], rcx; ret
    const char* const kPatInfoSetter = "48 89 0D ?? ?? ?? ?? C3";
    // the quest manager's base constructor (image+0x1D4E050; it also lays out the story tables)
    const char* const kPatQuestMgrBase = "48 89 4C 24 08 48 89 51 08 48 8D 05 ?? ?? ?? ?? 48 89 01 4C 89 41 10 C6 41 18 FF 33 D2 48 89 51 20 89 51 28 "
                                         "C7 41 2C FF FF FF FF";
}

// What the routes found, kept for the next look-up (the program's code does not change while it runs). Only what was found is kept:
// a route that failed is taken again at the next attempt (the plugin tries its look-ups again while the game starts).
struct NoNameState
{
    uintptr_t addPart = 0, special = 0, clientMain = 0;
    uintptr_t partTable[64] = {};            // the client's part classes by slot / 8: 0 = none, 1 = the routes disagree
    std::vector<std::pair<uintptr_t, uintptr_t>> setters;   // (global, its "register me" routine), sorted; routine 0 = two of them
    std::vector<std::pair<uintptr_t, uintptr_t>> infoClass; // (global, class) already worked out
    std::vector<std::pair<uintptr_t, uintptr_t>> questMgr;  // (quest part class, quest manager class) already worked out
};
static NoNameState g_nn;

static const Section* SectionOf(uintptr_t a)
{
    for (const Section& s : g_sections)
        if (a >= s.va && a < s.va + s.size) return &s;
    return nullptr;
}

static bool InExec(uintptr_t a)
{
    const Section* s = SectionOf(a);
    return s && (s->flags & IMAGE_SCN_MEM_EXECUTE);
}

// The program's read-only data, where its class tables are. The writable data sections are left out of every search here: in the
// running game they hold the game's own variables, which could look like a table by chance.
static bool IsConstData(const Section& s)
{
    return IsDataSection(s) && !(s.flags & IMAGE_SCN_MEM_WRITE);
}

// A class table of the program: in its read-only data, 8-aligned, its first entry a routine of the program.
static bool IsClassTable(uintptr_t vt)
{
    const Section* s = SectionOf(vt);
    return vt && !(vt & 7) && s && IsConstData(*s) && InExec(RdPtr(vt));
}

// The section the plugin's patterns are searched in: the one holding the game's show routine, else the first executable one.
static const Section* NoNameCode()
{
    if (const Section* s = SectionOf(g.fnShow)) return s;
    for (const Section& s : g_sections)
        if (s.flags & IMAGE_SCN_MEM_EXECUTE) return &s;
    return nullptr;
}

static int ScanAllRaw(uintptr_t lo, uintptr_t hi, const uint8_t* bytes, const uint8_t* mask, size_t n, uintptr_t* out, int cap, int count)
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
                if (count < cap) out[count] = (uintptr_t)p;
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

static int CallsToRaw(uintptr_t lo, uintptr_t hi, uintptr_t target, uintptr_t* out, int cap, int count)
{
    __try
    {
        if (hi - lo < 5) return count;
        const uint8_t* p = (const uint8_t*)lo;
        const uint8_t* last = (const uint8_t*)hi - 5;
        while (p <= last)
        {
            p = (const uint8_t*)memchr(p, 0xE8, last - p + 1);
            if (!p) break;
            int32_t rel;
            memcpy(&rel, p + 1, 4);
            if ((uintptr_t)p + 5 + rel == target)
            {
                if (count < cap) out[count] = (uintptr_t)p;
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

// The readable stretches of a section, neighbours joined (as line.inc CountInSection).
static std::vector<std::pair<uintptr_t, uintptr_t>> Runs(const Section& s)
{
    std::vector<std::pair<uintptr_t, uintptr_t>> runs;
    ForReadable(s, [&](uintptr_t lo, uintptr_t hi) {
        if (!runs.empty() && runs.back().second == lo) runs.back().second = hi;
        else runs.emplace_back(lo, hi);
    });
    return runs;
}

// Every place a pattern (one alternative) matches in a section; empty when more than `cap`.
static std::vector<uintptr_t> FindAll(const Section& s, const char* sig, int cap)
{
    const Pattern p = MakePattern(sig);
    std::vector<uintptr_t> out((size_t)cap);
    int count = 0;
    if (!p.bytes.empty() && p.mask[0])
        for (const auto& r : Runs(s)) count = ScanAllRaw(r.first, r.second, p.bytes.data(), p.mask.data(), p.bytes.size(), out.data(), cap, count);
    out.resize(count <= cap ? (size_t)count : 0);
    return out;
}

// Every call (E8) in a section to a routine; empty when more than `cap`.
static std::vector<uintptr_t> CallsTo(const Section& s, uintptr_t target, int cap)
{
    std::vector<uintptr_t> out((size_t)cap);
    int count = 0;
    for (const auto& r : Runs(s)) count = CallsToRaw(r.first, r.second, target, out.data(), cap, count);
    out.resize(count <= cap ? (size_t)count : 0);
    return out;
}

// How many 8-byte places of the read-only data hold a value (counted up to `cap`), and the first ones.
static int DataHolding(uint64_t value, uintptr_t* hits, int cap)
{
    int n = 0;
    for (const Section& s : g_sections)
        if (IsConstData(s)) ForReadable(s, [&](uintptr_t lo, uintptr_t hi) { FindU64AlignedRaw(lo, hi, value, hits, &n, cap); });
    return n;
}

// The class tables of the program that hold routine `fn` at entry `entry` (all entries up to it routines of the program).
static std::vector<uintptr_t> TablesHolding(uintptr_t fn, int entry)
{
    uintptr_t hits[64];
    const int n = DataHolding(fn, hits, 64);
    std::vector<uintptr_t> out;
    for (int i = 0; i < n && i < 64; ++i)
    {
        const uintptr_t vt = hits[i] - 8 * (uintptr_t)entry;
        bool ok = IsClassTable(vt);
        for (int k = 1; ok && k <= entry; ++k) ok = InExec(RdPtr(vt + 8 * k));
        if (ok) out.push_back(vt);
    }
    return out;
}

// A class table written into an object in [lo, hi): "lea rax, [rip+table]; mov [reg], rax" (no displacement: the object's own
// first field). The last one (or the first), and where it sits; 0 when none.
static uintptr_t TableWrite(uintptr_t lo, uintptr_t hi, bool last, uintptr_t* where = nullptr)
{
    if (hi <= lo || hi - lo > 0x1000) return 0;
    std::vector<uint8_t> b(hi - lo);
    if (!ReadMem(lo, b.data(), b.size())) return 0;
    uintptr_t found = 0;
    for (size_t i = 0; i + 10 <= b.size(); ++i)
    {
        if (b[i] != 0x48 || b[i + 1] != 0x8D || b[i + 2] != 0x05 || b[i + 7] != 0x48 || b[i + 8] != 0x89) continue;
        const uint8_t m = b[i + 9];
        if ((m & 0xF8) != 0 || (m & 7) == 4 || (m & 7) == 5) continue;     // mov [reg], rax
        int32_t rel;
        memcpy(&rel, &b[i + 3], 4);
        const uintptr_t t = lo + i + 7 + rel;
        if (!IsClassTable(t)) continue;
        found = t;
        if (where) *where = lo + i;
        if (!last) break;
    }
    return found;
}

// ---- route 1: the handler ---------------------------------------------------------------------------------------------

static std::vector<uintptr_t> NoNameHandlers()
{
    std::vector<uintptr_t> out;
    const Section* code = NoNameCode();
    if (!code) return out;
    const Pattern pWorld = MakePattern(layout::kPatWorld), pFind = MakePattern(layout::kPatFind);
    const Pattern pComps = MakePattern(layout::kPatComps), pShow = MakePattern(layout::kPatShow);
    const std::vector<uintptr_t> shows = FindAll(*code, layout::kPatShow, 256);
    for (uintptr_t s : shows)
    {
        uintptr_t b = 0, e = 0;
        if (!FunctionBounds(s, &b, &e) || e - b > 0x4000 || std::find(out.begin(), out.end(), b) != out.end()) continue;
        std::vector<uint8_t> body(e - b);
        if (!ReadMem(b, body.data(), body.size())) continue;
        if (FindUnique(body, pWorld) >= 0 && FindUnique(body, pFind) >= 0 && FindUnique(body, pComps) >= 0 && FindUnique(body, pShow) >= 0)
            out.push_back(b);
    }
    Log("handler (no class names): the 'show' pattern is in %d place(s); %d routine(s) hold the four handler patterns once each%s",
        (int)shows.size(), (int)out.size(), out.size() == 1 ? "" : " - need exactly one");
    if (out.size() == 1)
    {
        const std::vector<uintptr_t> vts = TablesHolding(out[0], 2);
        Log("handler (no class names): image+0x%llX (entry 2 of %d class table(s)%s)", (unsigned long long)(out[0] - g_base), (int)vts.size(),
            vts.size() == 1 ? "" : "; only the routine is used");
    }
    return out;
}

// ---- route 3: the special-mode part (it tells the client's part routines from the server's) -------------------------------

static uintptr_t NoNameSpecialPart()
{
    if (g_nn.special) return g_nn.special;
    const Section* code = NoNameCode();
    uintptr_t pSlot = 0, pList = 0;
    const int nSlot = code ? CountAlternatives(*code, layout::kPatSpecialSlot, &pSlot) : 0;
    const int nList = code ? CountAlternatives(*code, layout::kPatSpecialList, &pList) : 0;
    const uint32_t method = nSlot == 1 ? Rd32(pSlot + 22) : 0;
    uintptr_t fb = 0, fe = 0;
    const char* why = nullptr;
    std::vector<uintptr_t> vts;
    if (nSlot != 1 || nList != 1) why = "its two patterns are not found exactly once";
    else if (!method || method > 0x400 || (method & 7)) why = "the entry the game's test calls looks wrong";
    else if (!FunctionBounds(pList, &fb, &fe) || pList - fb > 0x60) why = "its list pattern is not at the start of a routine";
    else if ((vts = TablesHolding(fb, (int)(method / 8))).size() != 1) why = "not exactly one class table holds that routine at that entry";
    else if (!FindIn(RdPtr(vts[0] + method - 8), 0x140, layout::kPatSpecialSlots)) why = "the entry before does not check its scene";
    if (why) Log("class of the special-mode part (no class names): NOT found - %s", why);
    else
    {
        g_nn.special = vts[0];
        Log("class of the special-mode part (no class names): image+0x%llX (holds image+0x%llX at entry %u)", (unsigned long long)(g_nn.special - g_base),
            (unsigned long long)(fb - g_base), method / 8);
    }
    return g_nn.special;
}

// ---- route 2: the parts of a character ----------------------------------------------------------------------------------

// The slot an add-part call hands over: the last "mov r8d, slot/8" in the 0x20 bytes before it; 0 when not there.
static uint32_t SlotBefore(uintptr_t call)
{
    uint8_t b[0x20];
    if (!ReadMem(call - sizeof(b), b, sizeof(b))) return 0;
    for (int i = (int)sizeof(b) - 6; i >= 0; --i)
        if (b[i] == 0x41 && b[i + 1] == 0xB8 && b[i + 3] == 0 && b[i + 4] == 0 && b[i + 5] == 0 && b[i + 2] && b[i + 2] < 64) return b[i + 2] * 8u;
    return 0;
}

// The class of the part made right before an add-part call (in [lo, call)): the class table written into it last, inline, or by the
// constructor it is handed to ("mov rcx, rdi; call ctor"), whose first 0x80 bytes write the table last (after its base's).
static uintptr_t PartTableBefore(uintptr_t lo, uintptr_t call)
{
    uintptr_t inlineAt = 0;
    uintptr_t t = TableWrite(lo, call, true, &inlineAt);
    if (call <= lo || call - lo > 0x1000) return t;
    std::vector<uint8_t> b(call - lo);
    if (!ReadMem(lo, b.data(), b.size())) return t;
    for (size_t i = 0; i + 8 <= b.size(); ++i)
    {
        if (b[i] != 0x48 || b[i + 1] != 0x8B || b[i + 2] != 0xCF || b[i + 3] != 0xE8 || lo + i < inlineAt) continue;
        const uintptr_t ctor = FollowJump(CallTarget(lo + i + 3));
        if (!InExec(ctor)) continue;
        if (const uintptr_t ct = TableWrite(ctor, ctor + 0x80, true))
        {
            t = ct;
            inlineAt = lo + i;
        }
    }
    return t;
}

static bool NoNameParts()
{
    if (g_nn.clientMain) return true;
    memset(g_nn.partTable, 0, sizeof(g_nn.partTable));
    const Section* code = NoNameCode();
    auto no = [](const char* why) {
        Log("parts of a character (no class names): NOT found - %s", why);
        return false;
    };
    if (!code) return no("no code section");
    uintptr_t add = 0;
    if (CountAlternatives(*code, layout::kPatAddPart, &add) != 1) return no("the game's add-part routine is not found exactly once");
    g_nn.addPart = add;
    const uintptr_t special = NoNameSpecialPart();
    if (!special) return no("the special-mode part's class (which tells the client's routines) was not found");
    uintptr_t pSlot = 0;
    CountAlternatives(*code, layout::kPatSpecialSlot, &pSlot);
    const uint32_t spSlot = pSlot ? Rd32(pSlot + 7) : 0;
    const std::vector<uintptr_t> calls = CallsTo(*code, add, 1024);
    if (calls.empty()) return no("no call to the add-part routine");
    struct Site { uintptr_t at, fn; uint32_t slot; uintptr_t table; };
    std::vector<Site> sites;
    std::vector<std::pair<uintptr_t, uintptr_t>> lastIn;   // routine -> end of its last add-part call so far
    for (uintptr_t c : calls)
    {
        uintptr_t fb = 0, fe = 0;
        if (!FunctionBounds(c, &fb, &fe)) continue;
        uintptr_t lo = fb;
        for (auto& p : lastIn)
            if (p.first == fb) lo = p.second;
        if (lo + 0x240 < c) lo = c - 0x240;
        bool known = false;
        for (auto& p : lastIn)
            if (p.first == fb) p.second = c + 5, known = true;
        if (!known) lastIn.emplace_back(fb, c + 5);
        sites.push_back(Site{c, fb, SlotBefore(c), PartTableBefore(lo, c)});
    }
    // the client's main routine adds the special-mode part with the class route 3 found
    uintptr_t main = 0;
    int mains = 0;
    for (const Site& s : sites)
        if (s.slot == spSlot && s.table == special && s.fn != main) main = s.fn, ++mains;
    if (mains != 1) return no("not exactly one routine adds the special-mode part with its class");
    // ... and the routines it calls before its own first part
    uintptr_t first = 0;
    for (const Site& s : sites)
        if (s.fn == main && (!first || s.at < first)) first = s.at;
    std::vector<uintptr_t> client{main};
    if (first > main && first - main < 0x2000)
    {
        std::vector<uint8_t> b(first - main);
        if (ReadMem(main, b.data(), b.size()))
            for (size_t i = 0; i + 5 <= b.size(); ++i)
            {
                if (b[i] != 0xE8) continue;
                const uintptr_t t = FollowJump(CallTarget(main + i));
                bool adds = false;
                for (const Site& s : sites) adds = adds || s.fn == t;
                if (adds && std::find(client.begin(), client.end(), t) == client.end()) client.push_back(t);
            }
    }
    int used = 0;
    memset(g_nn.partTable, 0, sizeof(g_nn.partTable));
    for (const Site& s : sites)
    {
        if (std::find(client.begin(), client.end(), s.fn) == client.end()) continue;
        ++used;
        if (!s.slot || s.slot / 8 >= 64) continue;
        uintptr_t& t = g_nn.partTable[s.slot / 8];
        if (!s.table) t = 1;
        else if (!t) t = s.table;
        else if (t != s.table) t = 1;
    }
    g_nn.clientMain = main;
    int slots = 0;
    for (uintptr_t t : g_nn.partTable) slots += t > 1;
    Log("parts of a character (no class names): the add-part routine image+0x%llX is called %d times; the client's %d routine(s) (main image+0x%llX) "
        "add %d parts, %d slot(s) with one class each", (unsigned long long)(add - g_base), (int)calls.size(), (int)client.size(),
        (unsigned long long)(main - g_base), used, slots);
    return true;
}

// The class of the client's part in a slot (route 2), or 0. `what` (optional) names it in the log.
static uintptr_t NoNamePartClass(uint32_t slot, const char* what)
{
    const uintptr_t t = NoNameParts() && slot && !(slot & 7) && slot / 8 < 64 ? g_nn.partTable[slot / 8] : 0;
    const uintptr_t r = t > 1 ? t : 0;
    if (what)
    {
        if (r) Log("class of %s (no class names): image+0x%llX - the part the game adds in slot +0x%X", what, (unsigned long long)(r - g_base), slot);
        else Log("class of %s (no class names): NOT found (slot +0x%X: %s)", what, slot, t == 1 ? "the game's routines disagree" : "no part with a class there");
    }
    return r;
}

// ---- route 5: the player's user object ------------------------------------------------------------------------------------

static bool NoNameUserRoute()
{
    const Section* code = NoNameCode();
    uintptr_t getter = 0;
    if (!code || CountAlternatives(*code, layout::kPatSelfUser, &getter) != 1)
    {
        Log("the player's user object (no class names): the game's 'self user actor' getter is not found exactly once");
        return false;
    }
    uint8_t off = 0;
    Rd(getter + 29, off);
    // its callers hand it [global] + offset: the pair most of them use
    std::vector<std::pair<std::pair<uintptr_t, uint8_t>, int>> pairs;
    const std::vector<uintptr_t> calls = CallsTo(*code, getter, 512);
    int total = 0;
    for (uintptr_t c : calls)
    {
        uint8_t b[11];
        if (!ReadMem(c - 11, b, sizeof(b)) || b[0] != 0x48 || b[1] != 0x8B || b[2] != 0x0D || b[7] != 0x48 || b[8] != 0x8B || b[9] != 0x49) continue;
        const std::pair<uintptr_t, uint8_t> k(RipTarget(c - 11, 3, 7), b[10]);
        ++total;
        bool seen = false;
        for (auto& p : pairs)
            if (p.first == k) ++p.second, seen = true;
        if (!seen) pairs.emplace_back(k, 1);
    }
    std::sort(pairs.begin(), pairs.end(), [](const auto& x, const auto& y) { return x.second > y.second; });
    if (pairs.empty() || pairs[0].second < 3 || pairs[0].second * 2 <= total || !InImage(pairs[0].first.first) || !off || (off & 7) ||
        (pairs[0].first.second & 7))
    {
        Log("the player's user object (no class names): the getter image+0x%llX is called %d times, %d of them handed [global] + offset - no clear way",
            (unsigned long long)(getter - g_base), (int)calls.size(), total);
        return false;
    }
    g.userGlobal = pairs[0].first.first;
    g.userOffA = pairs[0].first.second;
    g.userOffB = off;
    Log("the player's user object (no class names): through the game's 'self user actor' getter image+0x%llX: [image+0x%llX] +0x%X +0x%X (%d of its %d "
        "callers hand it that); it must be in the character list",
        (unsigned long long)(getter - g_base), (unsigned long long)(g.userGlobal - g_base), g.userOffA, g.userOffB, pairs[0].second, total);
    return true;
}

// Which pointer in the player's user object is the character currently being steered (user +0xD8 in Steam builds 27311695/27471360;
// +0xD0 stays on the main character Kliff even while steering Damiane or Oongka). 0 when the getter is not found cleanly.
static uint32_t ResolveUserSteeredOffset()
{
    const Section* code = NoNameCode();
    uintptr_t at = 0;
    if (!code || CountAlternatives(*code, layout::kPatSelfSteered, &at) != 1)
    {
        Log("the character you control: control-actor getter not found uniquely - falling back to back-linked user slots");
        return 0;
    }
    uint8_t holderOff = 0;
    uint32_t steeredOff = 0;
    if (!Rd(at + 3, holderOff) || !Rd(at + 7, steeredOff) || (steeredOff & 7) || steeredOff < 8 || steeredOff >= 0x400 ||
        (g.userOffB && holderOff != g.userOffB))
    {
        Log("the character you control: control-actor getter at image+0x%llX reads unexpected offsets (+0x%X -> +0x%X)",
            (unsigned long long)(at - g_base), holderOff, steeredOff);
        return 0;
    }
    Log("the character you control: user +0x%X (from the game's control-actor getter at image+0x%llX, holder +0x%X)",
        steeredOff, (unsigned long long)(at - g_base), holderOff);
    return steeredOff;
}

// ---- route 5: the dialogue manager ------------------------------------------------------------------------------------------

// The class of the dialogue manager: the hub's set-up builds it (kPatDialogMgrNew), sets its style to "none" and stores it where the
// show routine reads it (hub +offB). 0 when any of it differs.
static uintptr_t NoNameDialogManager(const Section& code, uint32_t offB)
{
    uintptr_t at = 0;
    const int n = CountAlternatives(code, layout::kPatDialogMgrNew, &at);
    const uintptr_t t = n == 1 ? RipTarget(at + 18, 3, 7) : 0;
    char store[64], style[64];
    _snprintf_s(store, _TRUNCATE, "48 89 BE %02X %02X %02X %02X", offB & 0xFF, (offB >> 8) & 0xFF, (offB >> 16) & 0xFF, offB >> 24);
    _snprintf_s(style, _TRUNCATE, "C6 87 %02X %02X 00 00 %02X", layout::kMgrStyle & 0xFF, (layout::kMgrStyle >> 8) & 0xFF, layout::kStyleNone);
    const char* why = n != 1 ? "the hub's set-up that builds it is not found exactly once"
                    : !IsClassTable(t) ? "what it writes into the new object is not a class table"
                    : !HasBytes(at, 0x200, store) ? "the set-up does not store it where the show routine reads it"
                    : !HasBytes(at, 0x180, style) ? "the set-up does not give it the style 'none'"
                    : nullptr;
    if (why)
    {
        Log("exact lines: the dialogue manager's class (no class names): NOT found - %s", why);
        return 0;
    }
    Log("exact lines: the dialogue manager's class (no class names): image+0x%llX - the hub's set-up (image+0x%llX) builds it and stores it at hub +0x%X",
        (unsigned long long)(t - g_base), (unsigned long long)(at - g_base), offB);
    return t;
}

// ---- route 4: data tables -----------------------------------------------------------------------------------------------------

static uintptr_t NoNameSetterOf(uintptr_t global)
{
    if (g_nn.setters.empty())
    {
        if (const Section* code = NoNameCode())
            for (uintptr_t at : FindAll(*code, layout::kPatInfoSetter, 8192))
            {
                const uintptr_t gl = RipTarget(at, 3, 7);
                bool seen = false;
                for (auto& p : g_nn.setters)
                    if (p.first == gl) p.second = 0, seen = true;     // two of them: not believed
                if (!seen) g_nn.setters.emplace_back(gl, at);
            }
        Log("data tables (no class names): %d one-line 'register me' routines found", (int)g_nn.setters.size());
    }
    for (const auto& p : g_nn.setters)
        if (p.first == global) return p.second;
    return 0;
}

static bool IsSetterGlobal(uintptr_t a)
{
    NoNameSetterOf(0);
    for (const auto& p : g_nn.setters)
        if (p.first == a && p.second) return true;
    return false;
}

// The class of the data table whose global is `global`: of the two class tables holding its "register me" routine at entry 2 (its
// own and its template base), the one whose entry 8 no other table holds (the base's is shared by many tables).
static uintptr_t NoNameInfoClass(uintptr_t global, const char* what)
{
    if (!global) return 0;
    for (const auto& p : g_nn.infoClass)
        if (p.first == global) return p.second;
    const uintptr_t setter = NoNameSetterOf(global);
    const std::vector<uintptr_t> tabs = setter ? TablesHolding(setter, 2) : std::vector<uintptr_t>();
    uintptr_t own = 0;
    int refs[2] = {};
    if (tabs.size() == 2)
    {
        uintptr_t hits[16];
        for (int i = 0; i < 2; ++i) refs[i] = DataHolding(RdPtr(tabs[i] + 64), hits, 16);
        if (RdPtr(tabs[0] + 64) != RdPtr(tabs[1] + 64))
        {
            if (refs[0] == 1 && refs[1] > 1) own = tabs[0];
            else if (refs[1] == 1 && refs[0] > 1) own = tabs[1];
        }
    }
    if (own)
        Log("class of %s (no class names): image+0x%llX - its 'register me' routine image+0x%llX (global image+0x%llX) is entry 2 of it and of its base",
            what, (unsigned long long)(own - g_base), (unsigned long long)(setter - g_base), (unsigned long long)(global - g_base));
    else
        Log("class of %s (no class names): NOT found - global image+0x%llX, %s", what, (unsigned long long)(global - g_base),
            !setter ? "no single routine registers it" : tabs.size() != 2 ? "not two class tables hold its routine" : "its own class cannot be told from its base");
    if (own) g_nn.infoClass.emplace_back(global, own);
    return own;
}

// The knowledge table's global: the one data table the knowledge part's own routines read (route 4, FINDINGS-27311695.md).
static uintptr_t NoNameKnowledgeGlobal(uintptr_t vtKnowPart)
{
    std::vector<uintptr_t> used, seen;
    for (int k = 0; k < 120 && vtKnowPart; ++k)
    {
        uintptr_t e = RdPtr(vtKnowPart + 8 * (uintptr_t)k);
        if (!InExec(e)) break;
        e = FollowJump(e);
        if (std::find(seen.begin(), seen.end(), e) != seen.end()) continue;
        seen.push_back(e);
        uintptr_t fb = 0, fe = 0;
        if (!FunctionBounds(e, &fb, &fe) || fe - fb > 0x3000) continue;
        std::vector<uint8_t> b(fe - fb);
        if (!ReadMem(fb, b.data(), b.size())) continue;
        for (size_t i = 0; i + 7 <= b.size(); ++i)
        {
            if ((b[i] & 0xFB) != 0x48 || b[i + 1] != 0x8B || (b[i + 2] & 0xC7) != 0x05) continue;   // mov r64, [rip+x]
            int32_t rel;
            memcpy(&rel, &b[i + 3], 4);
            const uintptr_t t = fb + i + 7 + rel;
            if (IsSetterGlobal(t) && std::find(used.begin(), used.end(), t) == used.end()) used.push_back(t);
        }
    }
    if (used.size() != 1)
    {
        Log("the knowledge table (no class names): the knowledge part's routines read %d data tables - need exactly one", (int)used.size());
        return 0;
    }
    Log("the knowledge table (no class names): the one data table the knowledge part's routines read: global image+0x%llX",
        (unsigned long long)(used[0] - g_base));
    return used[0];
}

// ---- route 5: the quest manager -----------------------------------------------------------------------------------------------

// The class of the client's quest manager: of the classes built on the quest managers' base constructor, the one whose constructor
// the client quest part's own routines call.
static uintptr_t NoNameQuestManager(uintptr_t vtQuestPart)
{
    if (!vtQuestPart) return 0;
    for (const auto& p : g_nn.questMgr)
        if (p.first == vtQuestPart) return p.second;
    const Section* code = NoNameCode();
    uintptr_t base = 0;
    const char* why = nullptr;
    std::vector<std::pair<uintptr_t, uintptr_t>> derived;   // (its constructor, its class)
    if (!code || CountAlternatives(*code, layout::kPatQuestMgrBase, &base) != 1) why = "the base constructor is not found exactly once";
    else
        for (uintptr_t c : CallsTo(*code, base, 64))
        {
            uintptr_t fb = 0, fe = 0;
            const uintptr_t t = TableWrite(c + 5, c + 0x20, false);
            if (t && FunctionBounds(c, &fb, &fe)) derived.emplace_back(fb, t);
        }
    std::vector<uintptr_t> hit;
    for (int k = 0; !why && k < 120; ++k)
    {
        uintptr_t e = RdPtr(vtQuestPart + 8 * (uintptr_t)k);
        if (!InExec(e)) break;
        e = FollowJump(e);
        uint8_t b[0x300];
        if (!ReadMem(e, b, sizeof(b))) continue;
        for (size_t i = 0; i + 5 <= sizeof(b); ++i)
        {
            if (b[i] != 0xE8) continue;
            int32_t rel;
            memcpy(&rel, &b[i + 1], 4);
            const uintptr_t t = FollowJump(e + i + 5 + rel);
            for (const auto& d : derived)
                if (d.first == t && std::find(hit.begin(), hit.end(), d.second) == hit.end()) hit.push_back(d.second);
        }
    }
    if (!why && hit.size() != 1) why = "not exactly one of the classes built on the base constructor is built by the quest part";
    const uintptr_t r = why ? 0 : hit[0];
    if (r) Log("class of the quest manager (no class names): image+0x%llX - built on the base constructor image+0x%llX (%d classes) by the quest part's routines",
               (unsigned long long)(r - g_base), (unsigned long long)(base - g_base), (int)derived.size());
    else Log("class of the quest manager (no class names): NOT found - %s", why);
    if (r) g_nn.questMgr.emplace_back(vtQuestPart, r);
    return r;
}

// ---- route 3: the field, the weather condition, the goal condition --------------------------------------------------------------

// The class of the current field: the field-index getter at the entry the clock calls, the stage patterns in its entry 9.
static uintptr_t NoNameField()
{
    const Section* code = NoNameCode();
    uintptr_t pFixed = 0;
    uint8_t vslot = 0;
    if (!code || CountAlternatives(*code, layout::kPatDayFixed, &pFixed) != 1 || !Rd(pFixed + 16, vslot) || !vslot || (vslot & 7))
    {
        Log("class of the current field (no class names): NOT found - the clock's pattern is not found exactly once");
        return 0;
    }
    std::vector<uintptr_t> cand;
    const std::vector<uintptr_t> getters = FindAll(*code, layout::kPatFieldIndex, 256);
    for (uintptr_t gt : getters)
    {
        uintptr_t fb = gt, fe = 0;
        if (FunctionBounds(gt, &fb, &fe) && fb != gt) continue;            // the getter is a routine of its own
        for (uintptr_t vt : TablesHolding(gt, vslot / 8))
        {
            const uintptr_t fn9 = RdPtr(vt + 9 * 8);
            if (FindIn(fn9, 0x40, layout::kPatFieldStageKey) && FindIn(fn9, 0x90, layout::kPatFieldStagePart) &&
                std::find(cand.begin(), cand.end(), vt) == cand.end())
                cand.push_back(vt);
        }
    }
    if (cand.size() != 1)
    {
        Log("class of the current field (no class names): NOT found - %d of the %d field-index getters' class tables fit (need exactly one)", (int)cand.size(),
            (int)getters.size());
        return 0;
    }
    Log("class of the current field (no class names): image+0x%llX - the field-index getter at entry %u, the stage look-up in entry 9",
        (unsigned long long)(cand[0] - g_base), vslot / 8);
    return cand[0];
}

// The routine of the game's condition "weather is <name>" (its class's entry 14): the one that reads the name list Rainy..Storm.
static uintptr_t NoNameWeatherRoutine()
{
    const Section* code = NoNameCode();
    std::vector<uintptr_t> fns;
    const std::vector<uintptr_t> all = code ? FindAll(*code, layout::kPatWeatherNames, 256) : std::vector<uintptr_t>();
    for (uintptr_t at : all)
    {
        const uintptr_t list = g_base + Rd32(at + 7);
        bool same = InImage(list);
        for (int i = 0; same && i < kWeatherKindCount; ++i)
        {
            char name[24] = {};
            const uintptr_t s = RdPtr(list + 8 * (uintptr_t)i);
            same = InImage(s) && ReadMem(s, name, sizeof(name) - 1) && !strcmp(name, kWeatherKinds[i].game);
        }
        uintptr_t fb = 0, fe = 0;
        if (same && FunctionBounds(at, &fb, &fe) && std::find(fns.begin(), fns.end(), fb) == fns.end()) fns.push_back(fb);
    }
    if (fns.size() != 1)
    {
        Log("the game's condition 'weather is' (no class names): %d of the %d routines reading a name list read Crimson Dialogue's weather names - need exactly one",
            (int)fns.size(), (int)all.size());
        return 0;
    }
    const std::vector<uintptr_t> vts = TablesHolding(fns[0], 14);
    Log("the game's condition 'weather is' (no class names): routine image+0x%llX (entry 14 of %d class table(s))", (unsigned long long)(fns[0] - g_base),
        (int)vts.size());
    return fns[0];
}

// The routine of the game's condition "elemental goal value" holding the temperature's first pattern, when exactly one class table
// holds it at entry 21; else 0.
static uintptr_t NoNameGoalRoutine(uintptr_t pGoal)
{
    uintptr_t fb = 0, fe = 0;
    if (!pGoal || !FunctionBounds(pGoal, &fb, &fe)) return 0;
    const std::vector<uintptr_t> vts = TablesHolding(fb, 21);
    if (vts.size() != 1)
    {
        Log("the game's condition 'elemental goal value' (no class names): %d class table(s) hold the routine image+0x%llX at entry 21 - need exactly one",
            (int)vts.size(), (unsigned long long)(fb - g_base));
        return 0;
    }
    Log("the game's condition 'elemental goal value' (no class names): routine image+0x%llX, entry 21 of image+0x%llX", (unsigned long long)(fb - g_base),
        (unsigned long long)(vts[0] - g_base));
    return fb;
}
