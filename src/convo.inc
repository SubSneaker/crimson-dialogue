// Conversations made in the web tool: reading them, and playing one line after another.
// Included by ui.inc (after the menu's shared state).
//
// A conversation is a list of steps: who speaks, which line (voice + key + subtitle text), how
// long to wait before it and how long the recording is. Playing one:
//   - the menu thread keeps the clock: when the next step is due it fills a job slot with the step
//     and hands it to the game window's thread (input.inc);
//   - that thread makes the call into the game (SayExact), and nothing else: no lock, no file;
//   - the menu thread picks the result up and moves the conversation on;
//   - the next line waits until the game is done with the one before: the game keeps every line it took in its dialogue
//     manager's list and counts its seconds on the world's clock (hold.inc, ReadGameLine), so a line stays in that list
//     for as long as the game pauses; the next line follows after its own wait, counted while the game plays;
//   - while the game holds (paused, in a menu, on the map, loading: hold.inc) nothing is handed to the game: the line
//     in progress is left to the game, which goes on with it after the pause as it does with its own lines; a line the
//     game went on with while CDBanter held (the game ran on behind a menu, so it was not heard) is said again once;
//   - when the game's own talk takes the floor while its world runs (a cutscene, a scripted scene or talk, a talk with
//     someone, a quest talk, inspecting, a story line: hold.inc), the dialogue is cut off (0.7.8): the line in progress is
//     stopped and the dialogue waits (g_cut). Once the game is quiet and the quiet time after the game talked has passed it
//     plays again from its first line, if the interruption was short and it may still play (auto.inc CutOffTick); else it
//     is skipped this time without counting as played, and comes again when its moment comes;
//   - if the game refuses a line (its own dialogue has the floor, or the speaker is too far
//     away) we wait and try again for a few seconds, then give up on the conversation;
//   - a step is never carried out on one of our own threads in the game. If the game's thread
//     does not take it within two seconds, the conversation stops.

// ---- lines that play only if, branches and variables (CONTRACT.md 6k, plugin 0.8.0) ---------------------------------
//
// A dialogue's steps are lines and branch blocks (a branch's ways hold lines and further branches). When the file is read
// the tree becomes a small step program (Conversation::prog): "say line i", "branch b: the first way whose condition holds
// goes on at its first step; none: otherwise / stop / carry on", "go on at". Every line is also kept, in the order of the
// file, in Conversation::steps (the menu's "line 3 of 9", the web tool's line numbers). The player (Playback::pc) walks the
// program when the dialogue reaches each point (auto.inc WalkToLine), so conditions see the game and the variables as they
// are at that moment. A dialogue without any of it is a program of its lines one after the other.

// A value a variable holds: a number, a word or true ("yes"); VNone = no value (a flag that is off).
enum { VNone = 0, VNum, VWord, VTrue };
struct VarValue
{
    uint8_t t = VNone;
    double n = 0;
    std::string s;
    bool operator==(const VarValue& o) const { return t == o.t && (t != VNum || n == o.n) && (t != VWord || s == o.s); }
    bool operator!=(const VarValue& o) const { return !(*this == o); }
};
// A change: set a variable to a value, add a number to it, or clear it (6k "<change>").
enum { ChSet = 0, ChAdd, ChClear };
struct VarChange { uint8_t kind = ChSet; std::string name; VarValue to; double by = 0; };
// A condition (6k "<cond>"): when-fields (Conversation::whens), all / any / not of others, a variable, how often a dialogue has
// played. CondBad never holds (a shape or field this plugin does not know; the web tool never writes one).
enum { CondWhen = 0, CondAll, CondAny, CondNot, CondVar, CondPlayed, CondBad };
enum { CmpEq = 0, CmpNe, CmpLt, CmpLe, CmpGt, CmpGe, CmpSet, CmpUnset };
struct CondNode
{
    uint8_t kind = CondBad, op = CmpEq;
    std::vector<int> kids;     // all / any; not: the one it turns round
    int when = -1;             // CondWhen: index into Conversation::whens
    std::string name;          // CondVar: the variable; CondPlayed: the dialogue's id ("" = this one)
    VarValue value;            // CondVar: what it is compared with; CondPlayed: the count (a number)
    std::string bad;           // CondBad: why it never holds
};
enum { OpLine = 0, OpBranch, OpJump };
struct ProgOp { uint8_t kind = OpLine; int arg = 0; };   // OpLine: index into steps; OpBranch: into blocks; OpJump: the op to go on at
struct BranchWay { int cond = -1; int start = 0; std::string label; };
struct BranchBlock
{
    std::vector<BranchWay> ways;
    bool hasElse = false;
    int elseStart = 0;
    std::string elseLabel;
    bool stopIfNone = true;    // no way holds and no "otherwise": the dialogue ends there (else it carries on after the block)
    int after = 0;             // the op after the block
    int depth = 0;
    std::string path, where;   // "steps[1]" (the web tool's words), "step 2" (the menu's and the log's)
};

// Index zero follows Studio's export (English in the bundled release).
struct CaptionChoice { const char* code; const char* label; };
static constexpr CaptionChoice kCaptions[] = {
    {"", "Pack default"}, {"eng", "English"}, {"kor", "Korean"}, {"jpn", "Japanese"},
    {"rus", "Russian"}, {"tur", "Turkish"}, {"spa-es", "Spanish (Spain)"},
    {"spa-mx", "Spanish (Latin America)"}, {"fre", "French"}, {"ger", "German"},
    {"ita", "Italian"}, {"pol", "Polish"}, {"por-br", "Portuguese (Brazil)"},
    {"zho-tw", "Chinese (Traditional)"}, {"zho-cn", "Chinese (Simplified)"}, {"ara", "Arabic"}
};
static constexpr int kCaptionCount = (int)_countof(kCaptions);
static int g_captionChoice = 0; // guarded by g_lock after startup

struct ConvStep
{
    std::string speaker;   // "Kliff", "Oongka", "Damian", "controlled" or "heard" (0.5.0: the one who said the line it answers)
    std::string lineKey, voice, text;
    std::vector<std::pair<int, std::string>> captions;
    const std::string& Caption(int choice) const
    {
        for (const auto& c : captions) if (c.first == choice) return c.second;
        return text;
    }
    int pauseMs = 0, durMs = 0;
    int format = 0;        // sound format of the file: 0 = the game's own, 1 = uncompressed (own recordings)
    // (0.8.0) "only if" (index into Conversation::conds, -1 = it always plays), what it changes once said, where it is
    int cond = -1;
    std::vector<VarChange> doList;
    bool inBranch = false;
    bool thought = false;  // (0.6.0, CONTRACT.md 6x) a thought: no mouth movement; in a cutscene the game's narration style
    std::string path, where;
};

static std::string Clip(const std::string& s, size_t n);

// What starts a conversation by itself, under which conditions, how often (CONTRACT.md, contract 2).
enum TrigKind
{
    TrigManual, TrigEnterRegion, TrigLeaveRegion, TrigNearPoint, TrigCombatStart, TrigCombatEnd, TrigInCombat, TrigKnowledge,
    TrigQuestStarted, TrigQuestCompleted, TrigJoined, TrigLeft, TrigInspect, TrigInteraction, TrigIdle, TrigInterval,
    TrigEnterArea, TrigLeaveArea, TrigRotation, TrigWeather, TrigDayPhase, TrigTemperature, TrigVisione, TrigBountyPickup, TrigBountyLoad,
    TrigLineHeard, TrigCutscene, TrigInCutscene, TrigCount
};
static const char* const kTrigNames[TrigCount] = {"manual", "enter_region", "leave_region", "near_point", "combat_start", "combat_end",
                                                  "in_combat", "knowledge_learned", "quest_started", "quest_completed", "companion_joined",
                                                  "companion_left", "inspect", "interaction", "idle", "interval", "enter_area", "leave_area",
                                                  "rotation", "weather_change", "day_phase", "temperature_change", "visione_memory", "bounty_pickup", "bounty_load",
                                                  "line_heard", "cutscene_ended", "in_cutscene"};
static const char* const kTrigPlain[TrigCount] = {"by hand only", "on entering a place", "on leaving a place", "near a spot", "when a fight starts",
                                                  "when a fight ends", "during a fight", "on learning something", "when a quest starts",
                                                  "when a quest is done", "when a companion joins", "when a companion leaves",
                                                  "on inspecting something", "on an interaction", "after a quiet while", "every so often",
                                                  "on entering a drawn area", "on leaving a drawn area", "when its rotation picks it",
                                                  "when the weather changes", "when a part of the day begins", "when the body temperature changes",
                                                  "after watching a Visione memory", "on picking up an outlaw", "on loading an outlaw onto your mount",
                                                  "when someone says something", "when a cutscene ends", "during a cutscene"};
enum { RepeatOnce = 0, RepeatLimited = 1, RepeatAlways = 2 };

// (0.9.0, CONTRACT.md 6l) A rotation member's role, decided by the web tool ("rotationRole"): a backup takes turns when its
// rotation's moment comes (as before 0.9.0); a particular one plays at its own, narrower start of the same kind, ahead of the
// rotation (no backup pick for that event); an own one plays at its own start of another kind. Particular and own members keep
// their own start in `rule` (from "ownStart"); the rotation adds its conditions and its switches.
enum { RoleBackup = 0, RoleParticular = 1, RoleOwn = 2 };

// (0.9.2, CONTRACT.md 6n) One way a dialogue (or rotation) starts. A dialogue's first start lives in `Rule` (which inherits
// Trigger so every existing `rule.trig` / `rule.regions` read stays unchanged); any further starts live in
// `Conversation::extraTriggers` (up to kMaxTriggers starts per dialogue, inclusive OR).
static const size_t kMaxTriggers = 8;

struct Trigger
{
    int trig = TrigManual;
    std::vector<uint32_t> regions, knowledge, quests, missions;   // what the trigger watches
    std::vector<std::string> areas;    // enter_area / leave_area: ids of drawn areas
    uint8_t whoMask = 0;               // companion_joined / companion_left: bit per Cast, 0 = anyone
    float x = 0, y = 0, z = 0, radius = 0;
    bool anyHeight = false;            // near_point: ignore Y (2D horizontal distance, for spots picked on the 2D map)
    int minSec = 0, maxSec = 0;        // in_combat, interval (seconds); idle uses minSec
    std::string interaction;
    uint32_t trigWeather = 0;          // weather_change: bit per weather kind, 0 = any change
    uint8_t trigPhases = 0;            // day_phase: bit per part of the day, 0 = every one
    uint8_t trigTemps = 0;             // temperature_change: bit per stage (kTempStages), 0 = any change
    // line_heard (0.5.0, CONTRACT.md 6s): what was said - a recording's name ("voice_linekey") or line key, or a kind of remark (the
    // line key without its number; "*story", "*story_fight": heard.inc) - and who said it: a voice, or a character of the game's
    // records. Empty = anything / anyone.
    std::vector<std::string> heardLines, heardKinds, heardVoices;
    std::vector<uint32_t> heardChars;
    std::string heardLabel;            // the web tool's words for it
    int heardMaxM = 25;                // said within so many metres of the character you play
    bool stopLine = false;             // cut off what was said and answer at once: the dialogue takes its place
    std::vector<std::string> memories; // visione_memory: scene names of the memories (visione_data.h), empty = any
    bool toTheEnd = false;             // visione_memory: only when it was watched to the end
    // cutscene_ended (0.5.0, CONTRACT.md 6u): "<scene>" = any cutscene of it, "<scene>#2" = its second one; empty = any cutscene
    // (cutsAsked: some were given, so a list of only impossible names never starts anything)
    std::vector<std::string> cutscenes;
    bool cutsAsked = false;
    // in_cutscene (0.6.0, CONTRACT.md 6x): `cutscenes` names them the same way (none: it never starts); its moment is so many ms
    // after the beginning of this line of the cutscene (a line id in lower case), "" = after the beginning of the cutscene
    std::string after;
    int afterMs = 0;
    // (0.9.2, CONTRACT.md 6n) trigger-local prerequisites (multi-step boss_defeated on a multi-trigger dialogue): checked only
    // when this trigger fires, never blocking the dialogue's other starts
    std::vector<uint32_t> reqMDone, reqQDone;
    // (0.9.2) per-trigger role in its rotation (RoleBackup / RoleParticular / RoleOwn); trigger 0 also mirrors Conversation::role
    int role = RoleBackup;
};

struct Rule : Trigger
{
    // conditions
    uint8_t present = 0, absent = 0, playingAs = 0;
    std::vector<uint32_t> qDone, qNotDone, qActive, mDone, mNotDone, mActive, kKnown, kUnknown, inRegions, notInRegions;
    int bountyMaxDistance = kBountyDefaultM;
    int bountyCarry = 0;              // 1 on player, 2 on owned mount, 3 either, -1 invalid
    int combat = 0;                    // 0 any, 1 fighting, 2 calm
    std::vector<std::string> flagsSet, flagsClear, inAreas, notInAreas;
    bool hasTimeWindow = false, timeBad = false;   // timeBetween; timeBad: the times could not be understood
    int timeFrom = 0, timeTo = 0;      // minutes of the day; from included, to excluded; to before from = past midnight
    uint8_t phaseIs = 0;               // dayPhaseIs: bit per part of the day
    uint32_t weatherIs = 0, weatherIsNot = 0;   // bit per weather kind; kUnknownKind alone = only names CDBanter does not know
    uint8_t tempIs = 0, tempIsNot = 0;          // temperatureIs / temperatureIsNot: bit per stage; kUnknownTemp = a name CDBanter does not know
    // lastVisioneIs (0.7.10): the last Visione memory watched is one of these (scene names; a name that cannot be one is left out,
    // so asked = true with an empty list never holds); lastVisioneToEnd: ... and it was watched to the end (alone: any memory)
    bool lastVisAsked = false, lastVisToEnd = false;
    std::vector<std::string> lastVisIs;
    // duringScenes (0.5.0): one of these scenes of the game runs (file names; asked = true with an empty list never holds)
    bool scenesAsked = false;
    std::vector<std::string> scenes;
    struct VarCheck { std::string name; uint8_t op = CmpEq; VarValue value; bool bad = false; };
    struct PlayedCheck { std::string id; uint8_t op = CmpEq; int times = 0; bool bad = false; };
    std::vector<VarCheck> varChecks;
    std::vector<PlayedCheck> playedChecks;
    // how likely, how often, what afterwards
    int chance = 100;
    int repeatMode = RepeatAlways, times = 1, cooldownSec = 0, priority = 0;
    std::vector<std::string> setFlags, clearFlags;
};

enum { OrderShuffle = 0, OrderRandom = 1, OrderInTurn = 2 };

// (0.9.1, CONTRACT.md 6m) What a rotation does when the backup it lands on cannot play ("ifPickCannotPlay"): `another` (the
// default, as before) picks only among the backups that can play right now; `wait` lands on one of every backup that could
// still play some day, and when that one cannot play now nothing plays until the rotation's next moment (its turn is used).
enum { IfCannotAnother = 0, IfCannotWait = 1 };

struct Conversation
{
    std::string id, name, pack;
    bool enabled = true;
    std::vector<ConvStep> steps;     // every line, in the order of the file (also those inside branches)
    // everyone who must be present: the speakers of the lines that always play (outside every branch, without "only if";
    // 0.8.0 - before, every line's speaker) and the listed ones
    std::vector<std::string> need;
    // (0.8.0, CONTRACT.md 6k) the step program, its branch blocks, the conditions and their when-fields, what changes once it
    // has played; `branching` = it uses any of it (the menu shows its tree)
    std::vector<ProgOp> prog;
    std::vector<BranchBlock> blocks;
    std::vector<CondNode> conds;
    std::vector<Rule> whens;
    std::vector<VarChange> doList;
    bool branching = false;
    Rule rule;
    std::vector<Trigger> extraTriggers; // (0.9.2, CONTRACT.md 6n) additional starts (inclusive OR, up to kMaxTriggers - 1)
    std::string rotation;            // the rotation this conversation takes turns in, "" = none
    int role = RoleBackup;           // (0.9.0) its role in that rotation; particular / own: `rule` holds its own start
    bool alsoBackup = false;         // (0.9.2) a rotation member with own/particular start(s) whose another start is a backup
    // A rotation is kept as a conversation without lines: its rule is what starts it, and when it
    // starts, one of its members is picked.
    bool isRotation = false;
    int order = OrderShuffle;
    int groupCooldownSec = 0;
    int ifCannot = IfCannotAnother;  // (0.9.1) a rotation: the backup it lands on cannot play - pick another, or wait
    // worked out once when the file is read, so the menu's filter stays cheap with thousands of them
    std::string nameLower;
    int memberCount = 0;                    // a rotation: how many conversations take turns in it
    std::vector<std::string> memberPacks;   // a rotation: the packs of those conversations
};

// (0.9.2) Helpers over a dialogue's primary start (index 0 = c.rule) and extra starts (1..N-1).
static int TriggerCount(const Conversation& c) { return 1 + (int)c.extraTriggers.size(); }
static const Trigger& TriggerAt(const Conversation& c, int i) { return i <= 0 ? (const Trigger&)c.rule : c.extraTriggers[(size_t)(i - 1)]; }
static Trigger& TriggerAt(Conversation& c, int i) { return i <= 0 ? (Trigger&)c.rule : c.extraTriggers[(size_t)(i - 1)]; }
static int TriggerRoleAt(const Conversation& c, int i) { return i <= 0 ? c.role : c.extraTriggers[(size_t)(i - 1)].role; }
static std::string TrigKey(const std::string& id, int ti) { return ti <= 0 ? id : id + "#" + std::to_string(ti); }
static bool HasTriggerKind(const Conversation& c, int trig)
{
    for (int ti = 0; ti < TriggerCount(c); ++ti)
        if (TriggerAt(c, ti).trig == trig) return true;
    return false;
}
static bool IsRotationBackup(const Conversation& c) { return !c.isRotation && !c.rotation.empty() && (c.role == RoleBackup || c.alsoBackup); }

// How many conversations and rotations the plugin reads from the web tool's file (CONTRACT.md section 1).
static const size_t kMaxConversations = 10000, kMaxRotations = 10000;

// An area drawn on the map in the web tool: a circle or a polygon in the game's own ground
// coordinates (x, z), optionally limited to a range of heights.
struct Area
{
    std::string id, name;
    bool circle = false;
    float cx = 0, cz = 0, radius = 0;
    std::vector<float> pts;          // polygon corners: x0, z0, x1, z1, ...
    float minX = 0, maxX = 0, minZ = 0, maxZ = 0;
    bool hasY = false;
    float minY = 0, maxY = 0;
};

// Is the point inside? A box test first, so far-away areas cost four comparisons.
static bool AreaContains(const Area& a, float x, float y, float z)
{
    if (x < a.minX || x > a.maxX || z < a.minZ || z > a.maxZ) return false;
    if (a.hasY && (y < a.minY || y > a.maxY)) return false;
    if (a.circle)
    {
        const float dx = x - a.cx, dz = z - a.cz;
        return dx * dx + dz * dz <= a.radius * a.radius;
    }
    bool inside = false;             // count the polygon edges a line from the point to the east crosses
    const size_t n = a.pts.size() / 2;
    for (size_t i = 0, j = n - 1; i < n; j = i++)
    {
        const float xi = a.pts[2 * i], zi = a.pts[2 * i + 1], xj = a.pts[2 * j], zj = a.pts[2 * j + 1];
        if ((zi > z) != (zj > z) && x < (xj - xi) * (z - zi) / (zj - zi) + xi) inside = !inside;
    }
    return inside;
}

static std::vector<Area> g_areas;                // guarded by g_lock
static std::vector<Conversation> g_rotations;    // guarded by g_lock

// The web tool's default settings for automatic play (conversations.json "defaults").
struct AutoSettings
{
    bool autoPlay = true;
    int quietSec = 10, minGapSec = 90, waitSec = 20, combatOverSec = 8, chanceScale = 100;
    int loadQuietSec = 10;   // after a load (or coming back into the world): nothing starts by itself, the timers stand still
    // a dialogue the game's own talk cut off plays again from its first line if the interruption lasted at most this long
    // (0 = never: it is skipped this time, not counted as played; 0.7.8)
    int replayCutSec = 60;
    // how far a companion can be from you and still be heard, in metres (0.7.12): CDBanter's lines carry this range; beyond
    // it a line is not started, or stops (10 to 200)
    int hearRangeM = layout::kHearRangeDefaultM;
};
static AutoSettings g_fileDefaults;              // guarded by g_lock

static uint8_t CastBit(const std::string& who)
{
    for (const KnownCharacter& k : kKnown)
        if (!_stricmp(who.c_str(), k.contractName)) return (uint8_t)(1u << k.cast);
    return 0;
}

static uint8_t CastMask(const JVal& obj, const char* key)
{
    uint8_t m = 0;
    for (const JVal& v : obj.List(key))
        if (v.type == JVal::TStr) m |= CastBit(v.s);
    return m;
}

static void KeyList(const JVal& obj, const char* key, std::vector<uint32_t>& out)
{
    for (const JVal& v : obj.List(key))
        if (v.type == JVal::TNum && v.n >= 0 && v.n <= 4294967295.0 && out.size() < 200) out.push_back((uint32_t)v.n);
}

static bool FlagNameOk(const std::string& s)
{
    if (s.empty() || s.size() > 40) return false;
    for (char c : s)
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_' || c == '-' || c == '.')) return false;
    return true;
}

static bool IdOk(const std::string& s)
{
    if (s.empty() || s.size() > 40) return false;
    for (char c : s)
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_')) return false;
    return true;
}

static void IdList(const JVal& obj, const char* key, std::vector<std::string>& out, size_t cap = 200)
{
    for (const JVal& v : obj.List(key))
        if (v.type == JVal::TStr && IdOk(v.s) && out.size() < cap) out.push_back(v.s);
}

static bool PairOf(const JVal& v, float* a, float* b)
{
    if (v.type != JVal::TArr || v.a.size() != 2 || v.a[0].type != JVal::TNum || v.a[1].type != JVal::TNum) return false;
    if (!(fabs(v.a[0].n) < 1.0e7 && fabs(v.a[1].n) < 1.0e7)) return false;
    *a = (float)v.a[0].n;
    *b = (float)v.a[1].n;
    return true;
}

// One drawn area from the file. False when it is not usable (it is then left out).
static bool ParseArea(const JVal& ja, Area& a)
{
    a = Area();
    if (ja.type != JVal::TObj) return false;
    a.id = ja.Str("id");
    a.name = Clip(ja.Str("name", "Area"), 80);
    if (!IdOk(a.id)) return false;
    const std::string shape = ja.Str("shape");
    if (shape == "circle")
    {
        const JVal* c = ja.Get("center");
        const JVal* r = ja.Get("radius");
        if (!c || !r || r->type != JVal::TNum || !PairOf(*c, &a.cx, &a.cz) || !(r->n > 0 && r->n < 1.0e6)) return false;
        a.circle = true;
        a.radius = (float)r->n;
        a.minX = a.cx - a.radius;
        a.maxX = a.cx + a.radius;
        a.minZ = a.cz - a.radius;
        a.maxZ = a.cz + a.radius;
    }
    else if (shape == "polygon")
    {
        const std::vector<JVal>& pts = ja.List("points");
        if (pts.size() < 3 || pts.size() > 400) return false;
        for (const JVal& p : pts)
        {
            float x, z;
            if (!PairOf(p, &x, &z)) return false;
            a.minX = a.pts.empty() ? x : std::min(a.minX, x);
            a.maxX = a.pts.empty() ? x : std::max(a.maxX, x);
            a.minZ = a.pts.empty() ? z : std::min(a.minZ, z);
            a.maxZ = a.pts.empty() ? z : std::max(a.maxZ, z);
            a.pts.push_back(x);
            a.pts.push_back(z);
        }
    }
    else return false;
    const JVal* lo = ja.Get("minY");
    const JVal* hi = ja.Get("maxY");
    if (lo && hi && lo->type == JVal::TNum && hi->type == JVal::TNum && lo->n <= hi->n)
    {
        a.hasY = true;
        a.minY = (float)lo->n;
        a.maxY = (float)hi->n;
    }
    return true;
}

// A Visione memory's scene name as rules give it ("cd_seq_memory_sinkhole_0001"): lower-case letters, digits, '_'.
static bool SceneNameOk(const std::string& s)
{
    if (s.empty() || s.size() > 80) return false;
    for (char c : s)
        if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_')) return false;
    return true;
}

static void FlagList(const JVal& obj, const char* key, std::vector<std::string>& out)
{
    for (const JVal& v : obj.List(key))
        if (v.type == JVal::TStr && FlagNameOk(v.s) && out.size() < 40) out.push_back(v.s);
}

static int ClampInt(long long v, long long lo, long long hi)
{
    return (int)std::max(lo, std::min(hi, v));
}

// A name CDBanter does not know (a weather kind, part of the day or body temperature stage): kept as a bit that is never
// set, so a list of only such names never matches anything.
static const uint32_t kUnknownKind = 1u << 31;
static const uint8_t kUnknownPhase = 0x80;
static const uint8_t kUnknownTemp = 0x80;

// "19:00" or "7:05" -> minutes of the day (0..1440; "24:00" = the end of the day), -1 when not understood.
static int ParseClock(const std::string& t)
{
    int h = 0, m = 0;
    char extra = 0;
    if (t.empty() || t.size() > 5 || sscanf_s(t.c_str(), "%d:%d%c", &h, &m, &extra, 1) != 2 || t.find(':') == std::string::npos) return -1;
    if (t.size() - t.find(':') != 3 || h < 0 || m < 0 || m > 59 || h > 24 || (h == 24 && m != 0)) return -1;
    return h * 60 + m;
}

static uint32_t WeatherMask(const JVal& obj, const char* key)
{
    uint32_t m = 0;
    for (const JVal& v : obj.List(key))
    {
        if (v.type != JVal::TStr) continue;
        uint32_t bit = kUnknownKind;
        for (int i = 0; i < kWeatherKindCount; ++i)
            if (!_stricmp(v.s.c_str(), kWeatherKinds[i].key)) bit = 1u << i;
        m |= bit;
    }
    return m;
}

// Body temperature stages by key ("cold", any case), bit i = kTempStages[i].
static uint8_t TempMask(const JVal& obj, const char* key)
{
    uint8_t m = 0;
    for (const JVal& v : obj.List(key))
    {
        if (v.type != JVal::TStr) continue;
        uint8_t bit = kUnknownTemp;
        for (int i = 0; i < kTempStageCount; ++i)
            if (!_stricmp(v.s.c_str(), kTempStages[i].key)) bit = (uint8_t)(1u << i);
        m |= bit;
    }
    return m;
}

static uint8_t PhaseMask(const JVal& obj, const char* key)
{
    uint8_t m = 0;
    for (const JVal& v : obj.List(key))
    {
        if (v.type != JVal::TStr) continue;
        uint8_t bit = kUnknownPhase;
        for (int i = 0; i < kDayPhaseCount; ++i)
            if (!_stricmp(v.s.c_str(), kDayPhases[i].key)) bit = (uint8_t)(1u << i);
        m |= bit;
    }
    return m;
}

static bool ParseVarValue(const JVal& v, VarValue& out);
static int CmpOf(const std::string& s);

// The fields of a `when` object (section 1 and its additions) into r's conditions. Also the conditions of a line's "only if"
// and of a branch's ways that are written as when-fields (CONTRACT.md 6k).
static void ParseWhenFields(const JVal& w, Rule& r)
{
    r.present = CastMask(w, "present");
    r.absent = CastMask(w, "absent");
    r.playingAs = CastMask(w, "playingAs");
    KeyList(w, "questsDone", r.qDone);
    KeyList(w, "questsNotDone", r.qNotDone);
    KeyList(w, "questsActive", r.qActive);
    KeyList(w, "missionsDone", r.mDone);
    KeyList(w, "missionsNotDone", r.mNotDone);
    KeyList(w, "missionsActive", r.mActive);
    KeyList(w, "knowledgeKnown", r.kKnown);
    KeyList(w, "knowledgeUnknown", r.kUnknown);
    KeyList(w, "inRegions", r.inRegions);
    KeyList(w, "notInRegions", r.notInRegions);
    const std::string bounty = w.Str("bountyCarry", w.Get("bountyCarry") ? "" : "any");
    r.bountyCarry = bounty == "any" ? 0 : bounty == "player" ? 1 : bounty == "mount" ? 2 : bounty == "either" ? 3 : -1;
    if (const JVal* v = w.Get("bountyMaxDistance"))
    {
        if (v->type == JVal::TNum && v->n >= 1 && v->n <= 5000 && v->n == int(v->n)) r.bountyMaxDistance = int(v->n);
        else if (r.bountyCarry) r.bountyCarry = -1;
    }
    const std::string c = w.Str("combat", "any");
    r.combat = c == "fighting" ? 1 : c == "calm" ? 2 : 0;
    FlagList(w, "flagsSet", r.flagsSet);
    FlagList(w, "flagsClear", r.flagsClear);
    IdList(w, "inAreas", r.inAreas);
    IdList(w, "notInAreas", r.notInAreas);
    if (const JVal* tb = w.Get("timeBetween"))
    {
        r.hasTimeWindow = true;
        r.timeFrom = ParseClock(tb->Str("from"));
        r.timeTo = ParseClock(tb->Str("to"));
        r.timeBad = r.timeFrom < 0 || r.timeTo < 0;
        if (r.timeFrom == 1440) r.timeFrom = 0;
    }
    r.phaseIs = PhaseMask(w, "dayPhaseIs");
    r.weatherIs = WeatherMask(w, "weatherIs");
    r.weatherIsNot = WeatherMask(w, "weatherIsNot");
    r.tempIs = TempMask(w, "temperatureIs");
    r.tempIsNot = TempMask(w, "temperatureIsNot");
    for (const JVal& v : w.List("lastVisioneIs"))
    {
        if (v.type != JVal::TStr) continue;
        r.lastVisAsked = true;
        if (SceneNameOk(v.s) && r.lastVisIs.size() < 500 && std::find(r.lastVisIs.begin(), r.lastVisIs.end(), v.s) == r.lastVisIs.end()) r.lastVisIs.push_back(v.s);
    }
    r.lastVisToEnd = w.Flag("lastVisioneToEnd", false);
    for (const JVal& v : w.List("duringScenes"))
    {
        if (v.type != JVal::TStr) continue;
        r.scenesAsked = true;
        if (SceneNameOk(v.s) && r.scenes.size() < 500 && std::find(r.scenes.begin(), r.scenes.end(), v.s) == r.scenes.end()) r.scenes.push_back(v.s);
    }
    for (const JVal& x : w.List("vars"))
    {
        if (r.varChecks.size() >= 32) break;
        Rule::VarCheck vc;
        vc.name = x.Str("var");
        const int op = CmpOf(x.Str("is", x.Get("value") ? "=" : "set"));
        if (x.type != JVal::TObj || !FlagNameOk(vc.name) || op < 0) vc.bad = true;
        else
        {
            vc.op = (uint8_t)op;
            if (op != CmpSet && op != CmpUnset)
            {
                const JVal* val = x.Get("value");
                if (!val || !ParseVarValue(*val, vc.value) || (op >= CmpLt && op <= CmpGe && vc.value.t != VNum)) vc.bad = true;
            }
        }
        r.varChecks.push_back(std::move(vc));
    }
    for (const JVal& x : w.List("played"))
    {
        if (r.playedChecks.size() >= 32) break;
        Rule::PlayedCheck pc;
        pc.id = x.Str("played");
        if (pc.id == "this") pc.id.clear();
        const int op = CmpOf(x.Str("is", "="));
        const JVal* val = x.Get("value");
        if (x.type != JVal::TObj || (!pc.id.empty() && !IdOk(pc.id)) || op < 0 || op > CmpGe || !val || val->type != JVal::TNum || !(val->n >= 0 && val->n <= 1.0e9))
            pc.bad = true;
        else
        {
            pc.op = (uint8_t)op;
            pc.times = (int)floor(val->n);
        }
        r.playedChecks.push_back(std::move(pc));
    }
}

// Names of recordings, line kinds or voices, in lower case (the game writes them in mixed case).
static void LowerNames(const JVal& obj, const char* key, std::vector<std::string>& out, size_t most)
{
    for (const JVal& v : obj.List(key))
    {
        if (v.type != JVal::TStr || v.s.empty() || v.s.size() > 200 || out.size() >= most) continue;
        std::string s = v.s;
        for (char& ch : s) ch = (char)tolower((unsigned char)ch);
        out.push_back(s);
    }
}

// Reads a trigger object (a conversation's "trigger", "extraTriggers[i]", a rotation member's "ownStart" or "extraOwnStarts[i].trigger")
// into r's start fields.
static void ParseTrigger(const JVal& tv, Trigger& r)
{
    const JVal* t = &tv;
    {
        std::string kind = t->Str("kind", "manual");
        if (kind == "zone") kind = "near_point";                      // contract 1
        for (int i = 0; i < TrigCount; ++i)
            if (kind == kTrigNames[i]) r.trig = i;
        KeyList(*t, "regions", r.regions);
        KeyList(*t, "knowledge", r.knowledge);
        KeyList(*t, "quests", r.quests);
        KeyList(*t, "missions", r.missions);
        IdList(*t, "areas", r.areas);
        r.whoMask = CastMask(*t, "who");
        if (const JVal* v = t->Get("x")) r.x = (float)v->n;
        if (const JVal* v = t->Get("y")) r.y = (float)v->n;
        if (const JVal* v = t->Get("z")) r.z = (float)v->n;
        if (const JVal* v = t->Get("radius")) r.radius = (float)std::max(0.0, std::min(100000.0, v->n));
        r.anyHeight = t->Flag("anyHeight", false);
        r.interaction = Clip(t->Str("interaction"), 24);
        r.trigWeather = WeatherMask(*t, "weather");
        r.trigPhases = PhaseMask(*t, "phases");
        r.trigTemps = TempMask(*t, "temperature");
        for (const JVal& v : t->List("memories"))
            if (v.type == JVal::TStr && SceneNameOk(v.s) && r.memories.size() < 500) r.memories.push_back(v.s);
        r.toTheEnd = t->Flag("toTheEnd", false);
        for (const JVal& v : t->List("cutscenes"))
        {
            r.cutsAsked = true;
            if (v.type != JVal::TStr || r.cutscenes.size() >= 500) continue;
            const size_t at = v.s.find('#');
            const bool number = at == std::string::npos || (v.s.size() > at + 1 && v.s.size() <= at + 3 && v.s[at + 1] != '0' &&
                                                            v.s.find_first_not_of("0123456789", at + 1) == std::string::npos);
            if (number && SceneNameOk(v.s.substr(0, at))) r.cutscenes.push_back(v.s);
        }
        if (r.trig == TrigInCutscene)
        {
            r.after = t->Str("after");
            for (char& ch : r.after) ch = (char)tolower((unsigned char)ch);
            if (const JVal* v = t->Get("seconds")) r.afterMs = (int)(std::max(0.0, std::min(600.0, v->n)) * 1000.0 + 0.5);
        }
        if (r.trig == TrigLineHeard)
        {
            LowerNames(*t, "lines", r.heardLines, 500);
            LowerNames(*t, "lineKinds", r.heardKinds, 100);
            LowerNames(*t, "voices", r.heardVoices, 400);
            for (const JVal& v : t->List("characters"))     // a number, or {"id": number, "name": "..."}
            {
                const JVal* id = v.type == JVal::TObj ? v.Get("id") : &v;
                if (id && id->type == JVal::TNum && id->n > 0 && id->n <= 4294967295.0 && r.heardChars.size() < 200) r.heardChars.push_back((uint32_t)id->n);
            }
            r.heardLabel = t->Str("label");
            r.heardMaxM = ClampInt(t->Int("maxDistance", 25), 1, 200);
            r.stopLine = t->Flag("stopLine", false);
        }
        // (0.9.2, CONTRACT.md 6n) trigger-local prerequisites (multi-step boss_defeated on a multi-trigger dialogue)
        KeyList(*t, "requireMissionsDone", r.reqMDone);
        KeyList(*t, "requireQuestsDone", r.reqQDone);
        if (r.trig == TrigInCombat)
        {
            r.minSec = ClampInt(t->Int("minSeconds", 20), 3, 3600);
            r.maxSec = ClampInt(t->Int("maxSeconds", 40), r.minSec, 3600);
        }
        else if (r.trig == TrigInterval)
        {
            r.minSec = ClampInt(t->Int("minMinutes", 10), 1, 600) * 60;
            r.maxSec = std::max(r.minSec, ClampInt(t->Int("maxMinutes", 20), 1, 600) * 60);
        }
        else if (r.trig == TrigIdle) r.minSec = r.maxSec = ClampInt(t->Int("afterMinutes", 10), 1, 600) * 60;
    }
}

// (0.9.0, CONTRACT.md 6l) Puts the start fields of `from` into `to` (a rotation member's own start), leaving its conditions,
// chance, how often, priority and flags as they are.
static void CopyTrigger(const Trigger& from, Trigger& to)
{
    to = from;
}

// Reads a conversation's rule: the contract 2 shape, or the older one (trigger + "conditions").
static void ParseRule(const JVal& jc, Rule& r)
{
    r = Rule();
    if (const JVal* t = jc.Get("trigger"))
    {
        ParseTrigger(*t, r);
        if (t->Flag("once", false)) r.repeatMode = RepeatOnce;      // contract 1 "zone"
    }
    if (const JVal* w = jc.Get("when")) ParseWhenFields(*w, r);
    r.chance = ClampInt(jc.Int("chancePercent", 100), 0, 100);
    if (const JVal* c = jc.Get("conditions"))                         // contract 1
    {
        r.present |= CastMask(*c, "speakersPresent");
        r.chance = ClampInt(c->Int("chancePercent", r.chance), 0, 100);
        r.cooldownSec = ClampInt(c->Int("cooldownMinutes", 0), 0, 100000) * 60;
    }
    if (const JVal* rp = jc.Get("repeat"))
    {
        const std::string mode = rp->Str("mode", "always");
        r.repeatMode = mode == "once" ? RepeatOnce : mode == "limited" ? RepeatLimited : RepeatAlways;
        r.times = ClampInt(rp->Int("times", 1), 1, 100000);
        r.cooldownSec = ClampInt(rp->Int("cooldownMinutes", 0), 0, 100000) * 60;
    }
    r.priority = ClampInt(jc.Int("priority", 0), -1000, 1000);
    FlagList(jc, "setFlags", r.setFlags);
    FlagList(jc, "clearFlags", r.clearFlags);
}

static std::vector<Conversation> g_convs;       // guarded by g_lock
static char g_convsProblem[200] = "";            // guarded by g_lock
static long long g_convsLoadedMs = 0;
static volatile LONG g_convsVersion = 0;

static DWORD g_clockSkew = 0;                    // offline checks move the clock with this
static DWORD ConvNow() { return GetTickCount() + g_clockSkew; }

static std::string Clip(const std::string& s, size_t n)
{
    return s.size() > n ? s.substr(0, n) : s;
}

static void AddNeed(Conversation& c, const std::string& who)
{
    if (who.empty()) return;
    for (const std::string& n : c.need)
        if (!_stricmp(n.c_str(), who.c_str())) return;
    c.need.push_back(who);
}

// ---- reading lines that play only if, branches and variables (CONTRACT.md 6k) ------------------------------------------

// The limits of 6k: a dialogue beyond them is left out (the log says why).
static const int kMaxStepItems = 200, kMaxBranchDepth = 8, kMaxWays = 16, kMaxCondDepth = 8, kMaxCondParts = 64, kMaxChanges = 32;
static const double kVarNumMax = 1.0e12;
static const size_t kVarWordMax = 200;   // characters

static const char* const kWhenFieldNames[] = {"present", "absent", "playingAs", "questsDone", "questsNotDone", "questsActive", "missionsDone",
                                              "missionsNotDone", "missionsActive", "knowledgeKnown", "knowledgeUnknown", "inRegions", "notInRegions",
                                              "inAreas", "notInAreas", "combat", "bountyCarry", "bountyMaxDistance", "timeBetween", "dayPhaseIs", "weatherIs", "weatherIsNot", "temperatureIs",
                                              "temperatureIsNot", "lastVisioneIs", "lastVisioneToEnd", "duringScenes", "flagsSet", "flagsClear"};
static const char* const kCmpKeys[] = {"=", "!=", "<", "<=", ">", ">=", "set", "unset"};

// Characters in UTF-8 text (bytes that do not continue a character).
static size_t Utf8Chars(const std::string& s)
{
    size_t n = 0;
    for (unsigned char ch : s) n += (ch & 0xC0) != 0x80;
    return n;
}

// A value from the file: a number (within the contract's range), a word (1 to 200 characters, not only spaces) or true.
static bool ParseVarValue(const JVal& v, VarValue& out)
{
    out = VarValue();
    if (v.type == JVal::TNum && std::isfinite(v.n) && fabs(v.n) <= kVarNumMax)
    {
        out.t = VNum;
        out.n = v.n;
        return true;
    }
    if (v.type == JVal::TStr && !v.s.empty() && Utf8Chars(v.s) <= kVarWordMax && v.s.find_first_not_of(" \t\r\n") != std::string::npos)
    {
        out.t = VWord;
        out.s = v.s;
        return true;
    }
    if (v.type == JVal::TBool && v.b)
    {
        out.t = VTrue;
        return true;
    }
    return false;
}

// While one conversation's steps are read: how many there are, why it must be left out, conditions that never hold.
struct StepParse
{
    Conversation* c = nullptr;
    int items = 0;
    std::string leaveOut;
    std::vector<std::string> notes;
};

static int AddCond(Conversation& c, CondNode n)
{
    c.conds.push_back(std::move(n));
    return (int)c.conds.size() - 1;
}

static int BadCond(StepParse& p, const std::string& where, const std::string& why)
{
    CondNode n;
    n.kind = CondBad;
    n.bad = why;
    if (p.notes.size() < 8) p.notes.push_back(where + ": " + why + " - it never holds");
    return AddCond(*p.c, n);
}

static int CmpOf(const std::string& s)
{
    for (int i = 0; i < 8; ++i)
        if (s == kCmpKeys[i]) return i;
    return -1;
}

// One condition (6k "<cond>") into p.c->conds; returns its index. A shape or field this plugin does not know never holds.
static int ParseCond(const JVal& v, StepParse& p, int depth, int& parts, const std::string& where)
{
    Conversation& c = *p.c;
    if (depth > kMaxCondDepth)
    {
        if (p.leaveOut.empty()) p.leaveOut = "a condition has groups inside groups more than 8 deep (" + where + ")";
        return BadCond(p, where, "too deep");
    }
    if (v.type != JVal::TObj || v.o.empty()) return BadCond(p, where, "an empty condition");
    const char* special = nullptr;
    int specials = 0;
    for (const char* k : {"all", "any", "not", "var", "played"})
        if (v.Get(k))
        {
            special = k;
            ++specials;
        }
    if (!special)
    {
        for (const auto& kv : v.o)
        {
            bool known = false;
            for (const char* f : kWhenFieldNames) known = known || kv.first == f;
            if (!known) return BadCond(p, where, "it asks for '" + kv.first + "', which this plugin does not know");
        }
        parts += (int)v.o.size();
        if (parts > kMaxCondParts && p.leaveOut.empty()) p.leaveOut = "a condition has more than 64 parts (" + where + ")";
        Rule r;
        ParseWhenFields(v, r);
        CondNode n;
        n.kind = CondWhen;
        n.when = (int)c.whens.size();
        c.whens.push_back(std::move(r));
        return AddCond(c, n);
    }
    const std::string k = special;
    auto onlyKeys = [&](std::initializer_list<const char*> allowed) {
        for (const auto& kv : v.o)
        {
            bool ok = false;
            for (const char* a : allowed) ok = ok || kv.first == a;
            if (!ok) return false;
        }
        return true;
    };
    if (specials > 1) return BadCond(p, where, "a condition of a shape this plugin does not know");
    if (k == "all" || k == "any")
    {
        const JVal* list = v.Get(k.c_str());
        if (!onlyKeys({"all", "any"}) || list->type != JVal::TArr || list->a.empty()) return BadCond(p, where, "a group of a shape this plugin does not know");
        CondNode n;
        n.kind = k == "all" ? CondAll : CondAny;
        for (size_t i = 0; i < list->a.size(); ++i) n.kids.push_back(ParseCond(list->a[i], p, depth + 1, parts, where));
        return AddCond(c, n);
    }
    if (k == "not")
    {
        if (!onlyKeys({"not"})) return BadCond(p, where, "a group of a shape this plugin does not know");
        CondNode n;
        n.kind = CondNot;
        n.kids.push_back(ParseCond(*v.Get("not"), p, depth + 1, parts, where));
        return AddCond(c, n);
    }
    ++parts;
    if (parts > kMaxCondParts && p.leaveOut.empty()) p.leaveOut = "a condition has more than 64 parts (" + where + ")";
    if (k == "var")
    {
        if (!onlyKeys({"var", "is", "value"})) return BadCond(p, where, "a variable's condition of a shape this plugin does not know");
        CondNode n;
        n.kind = CondVar;
        n.name = v.Str("var");
        if (!FlagNameOk(n.name)) return BadCond(p, where, "a variable name that is not usable");
        const int op = CmpOf(v.Str("is", v.Get("value") ? "=" : "set"));
        if (op < 0) return BadCond(p, where, "a comparison this plugin does not know ('" + v.Str("is") + "')");
        n.op = (uint8_t)op;
        if (op != CmpSet && op != CmpUnset)
        {
            const JVal* val = v.Get("value");
            if (!val || !ParseVarValue(*val, n.value)) return BadCond(p, where, "a variable compared with a value that is not usable");
            if (op >= CmpLt && op <= CmpGe && n.value.t != VNum) return BadCond(p, where, "'more' or 'less' than something that is not a number");
        }
        return AddCond(c, n);
    }
    // played
    if (!onlyKeys({"played", "is", "value"})) return BadCond(p, where, "a 'has played' condition of a shape this plugin does not know");
    CondNode n;
    n.kind = CondPlayed;
    n.name = v.Str("played");
    if (n.name == "this") n.name.clear();
    else if (!IdOk(n.name)) return BadCond(p, where, "'has played' names no usable dialogue");
    const int op = CmpOf(v.Str("is", "="));
    if (op < 0 || op > CmpGe) return BadCond(p, where, "a comparison this plugin does not know ('" + v.Str("is") + "')");
    n.op = (uint8_t)op;
    const JVal* val = v.Get("value");
    if (!val || val->type != JVal::TNum || !(val->n >= 0 && val->n <= 1.0e9)) return BadCond(p, where, "'has played' without a usable number of times");
    n.value.t = VNum;
    n.value.n = floor(val->n);
    return AddCond(c, n);
}

// A list of changes (6k "<change>"); a change that is not usable is left out (the log says so).
static void ParseChanges(const JVal& v, std::vector<VarChange>& out, StepParse& p, const std::string& where)
{
    std::vector<const JVal*> items;
    if (v.type == JVal::TObj) items.push_back(&v);
    else if (v.type == JVal::TArr)
        for (const JVal& x : v.a) items.push_back(&x);
    if ((int)items.size() > kMaxChanges && p.leaveOut.empty()) p.leaveOut = "more than 32 changes in one place (" + where + ")";
    for (const JVal* a : items)
    {
        VarChange ch;
        int kinds = 0;
        const char* bad = nullptr;
        if (a->type == JVal::TObj)
        {
            if (a->Get("set")) { ch.kind = ChSet; ch.name = a->Str("set"); ++kinds; }
            if (a->Get("add")) { ch.kind = ChAdd; ch.name = a->Str("add"); ++kinds; }
            if (a->Get("clear")) { ch.kind = ChClear; ch.name = a->Str("clear"); ++kinds; }
        }
        if (kinds != 1) bad = "a change of a shape this plugin does not know";
        else if (!FlagNameOk(ch.name)) bad = "a change of a variable whose name is not usable";
        else if (ch.kind == ChSet && !(a->Get("to") && ParseVarValue(*a->Get("to"), ch.to))) bad = "a change to a value that is not usable";
        else if (ch.kind == ChAdd)
        {
            const JVal* by = a->Get("by");
            ch.by = by && by->type == JVal::TNum ? by->n : by ? 0 : 1;
            if (!std::isfinite(ch.by) || ch.by == 0 || fabs(ch.by) > kVarNumMax) bad = "an 'add' without a usable number";
        }
        if (bad)
        {
            if (p.notes.size() < 8) p.notes.push_back(where + ": " + bad + " - left out");
            continue;
        }
        out.push_back(std::move(ch));
    }
}

// Lines and branch blocks (6k), at any depth, into p.c's steps and step program. `prefix` is the path in the web tool's words
// ("steps", "steps[1].branches[0].steps"), `wherePrefix` the same in the menu's ("", "step 2, way 1, ").
static void ParseSteps(const std::vector<JVal>& list, StepParse& p, int depth, const std::string& prefix, const std::string& wherePrefix)
{
    Conversation& c = *p.c;
    for (size_t i = 0; i < list.size() && p.leaveOut.empty(); ++i)
    {
        const JVal& js = list[i];
        if (js.type != JVal::TObj) continue;
        if (++p.items > kMaxStepItems)
        {
            p.leaveOut = "it has more than 200 steps (every line and every branch counts, also inside branches)";
            return;
        }
        const std::string path = prefix + "[" + std::to_string(i) + "]";
        const std::string where = wherePrefix + "step " + std::to_string(i + 1);
        const JVal* type = js.Get("type");
        const std::string kind = type && type->type == JVal::TStr ? type->s : type && type->type != JVal::TNull ? std::string("?") : std::string("line");
        if (kind == "line")
        {
            ConvStep s;
            s.speaker = Clip(js.Str("speaker"), 24);
            s.lineKey = Clip(js.Str("lineKey"), 160);
            s.voice = Clip(js.Str("voice"), 80);
            s.text = Clip(js.Str("text"), 900);
            if (const JVal* texts = js.Get("texts"))
                for (int lang = 1; lang < kCaptionCount; ++lang)
                {
                    const auto value = texts->Str(kCaptions[lang].code);
                    if (!value.empty() && value.size() <= 900) s.captions.emplace_back(lang, value);
                }
            s.pauseMs = (int)std::max(0ll, std::min(600000ll, js.Int("pauseBeforeMs", 0)));
            s.durMs = (int)std::max(0ll, std::min(600000ll, js.Int("durationMs", 0)));
            s.format = (int)std::max(0ll, std::min(64ll, js.Int("soundFormat", 0)));
            s.thought = js.Flag("thought", false);
            if (s.speaker.empty() || s.lineKey.empty()) continue;
            s.path = path;
            s.where = where;
            s.inBranch = depth > 0;
            if (const JVal* cond = js.Get("if"))
                if (cond->type != JVal::TNull)
                {
                    int parts = 0;
                    s.cond = ParseCond(*cond, p, 0, parts, where + "'s 'only if'");
                    c.branching = true;
                }
            if (const JVal* d = js.Get("do"))
            {
                ParseChanges(*d, s.doList, p, where);
                if (!s.doList.empty()) c.branching = true;
            }
            // who must be with you: the speakers of the lines that always play, outside every branch (6k)
            if (depth == 0 && s.cond < 0) AddNeed(c, s.speaker);
            ProgOp op;
            op.kind = OpLine;
            op.arg = (int)c.steps.size();
            c.prog.push_back(op);
            c.steps.push_back(std::move(s));
        }
        else if (kind == "branch")
        {
            c.branching = true;
            if (depth >= kMaxBranchDepth)
            {
                p.leaveOut = "branches sit inside each other more than 8 deep (" + where + ")";
                return;
            }
            const std::vector<JVal>& ways = js.List("branches");
            if ((int)ways.size() > kMaxWays)
            {
                p.leaveOut = "a branch splits into more than 16 ways (" + where + ")";
                return;
            }
            BranchBlock b;
            b.depth = depth;
            b.path = path;
            b.where = where;
            b.stopIfNone = js.Str("ifNone", "stop") != "continue";
            const int bi = (int)c.blocks.size();
            c.blocks.push_back(BranchBlock());   // its place; the blocks inside it come after it
            ProgOp op;
            op.kind = OpBranch;
            op.arg = bi;
            c.prog.push_back(op);
            std::vector<size_t> jumps;
            auto endWay = [&]() {
                jumps.push_back(c.prog.size());
                ProgOp j;
                j.kind = OpJump;
                c.prog.push_back(j);
            };
            for (size_t k = 0; k < ways.size() && p.leaveOut.empty(); ++k)
            {
                const JVal& w = ways[k];
                BranchWay bw;
                bw.label = w.type == JVal::TObj ? Clip(w.Str("label"), 240) : std::string();
                const std::string wayWords = bw.label.empty() ? "way " + std::to_string(k + 1) : "'" + bw.label + "'";
                const JVal* cond = w.type == JVal::TObj ? w.Get("if") : nullptr;
                int parts = 0;
                bw.cond = cond ? ParseCond(*cond, p, 0, parts, where + ", " + wayWords) : BadCond(p, where + ", " + wayWords, "a way that does not say when it is taken");
                bw.start = (int)c.prog.size();
                if (w.type == JVal::TObj)
                    ParseSteps(w.List("steps"), p, depth + 1, path + ".branches[" + std::to_string(k) + "].steps", where + ", " + wayWords + ", ");
                endWay();
                b.ways.push_back(std::move(bw));
            }
            if (const JVal* e = js.Get("else"))
                if (e->type == JVal::TObj || e->type == JVal::TArr)
                {
                    b.hasElse = true;
                    b.elseLabel = e->type == JVal::TObj ? Clip(e->Str("label"), 240) : std::string();
                    b.elseStart = (int)c.prog.size();
                    const std::string elseWords = b.elseLabel.empty() ? std::string("otherwise") : "'" + b.elseLabel + "'";
                    ParseSteps(e->type == JVal::TObj ? e->List("steps") : e->a, p, depth + 1, path + ".else.steps", where + ", " + elseWords + ", ");
                    endWay();
                }
            b.after = (int)c.prog.size();
            for (size_t at : jumps) c.prog[at].arg = b.after;
            c.blocks[bi] = std::move(b);
        }
        else
        {
            p.leaveOut = "a step of a kind this plugin does not know ('" + Clip(kind, 40) + "', " + where + ")";
            return;
        }
    }
}

// A conversation built in code (one line from the web tool, the offline checks) has no step program yet: its lines one
// after the other.
static void EnsureProgram(Conversation& c)
{
    if (!c.prog.empty() || c.steps.empty()) return;
    for (size_t i = 0; i < c.steps.size(); ++i)
    {
        ProgOp op;
        op.kind = OpLine;
        op.arg = (int)i;
        c.prog.push_back(op);
    }
}

// Reads the text of conversations.json. Returns false (and says why) when the file is not usable.
static bool ParseConversations(const std::string& text, std::vector<Conversation>& out, char* why, size_t whyN, AutoSettings* defaults = nullptr,
                               std::vector<Area>* areas = nullptr, std::vector<Conversation>* rotations = nullptr)
{
    out.clear();
    why[0] = 0;
    JVal root;
    if (!JsonParse(text, root) || root.type != JVal::TObj)
    {
        strcpy_s(why, whyN, "the conversations file is not readable");
        return false;
    }
    if (root.Int("contract", 0) != 1 && root.Int("contract", 0) != 2)
    {
        sprintf_s(why, whyN, "the conversations file is version %lld, this plugin reads versions 1 and 2", root.Int("contract", 0));
        return false;
    }
    if (defaults)
    {
        *defaults = AutoSettings();
        if (const JVal* d = root.Get("defaults"))
        {
            defaults->autoPlay = d->Flag("autoPlay", true);
            defaults->quietSec = ClampInt(d->Int("quietAfterGameTalkSeconds", 10), 0, 120);
            defaults->loadQuietSec = ClampInt(d->Int("quietAfterLoadSeconds", 10), 5, 600);
            defaults->minGapSec = ClampInt(d->Int("minGapSeconds", 90), 0, 3600);
            defaults->waitSec = ClampInt(d->Int("waitForOpeningSeconds", 20), 0, 300);
            defaults->combatOverSec = ClampInt(d->Int("combatOverSeconds", 8), 2, 60);
            defaults->chanceScale = ClampInt(d->Int("chanceScalePercent", 100), 0, 300);
            defaults->replayCutSec = ClampInt(d->Int("replayCutOffWithinSeconds", 60), 0, 600);
            defaults->hearRangeM = ClampInt(d->Int("hearingRangeMeters", layout::kHearRangeDefaultM), layout::kHearRangeMinM, layout::kHearRangeMaxM);
        }
    }
    if (areas)
    {
        areas->clear();
        for (const JVal& ja : root.List("areas"))
        {
            Area a;
            if (areas->size() < 2000 && ParseArea(ja, a)) areas->push_back(std::move(a));
        }
    }
    if (rotations)
    {
        rotations->clear();
        for (const JVal& jr : root.List("rotations"))
        {
            if (jr.type != JVal::TObj || rotations->size() >= kMaxRotations) continue;
            Conversation r;
            r.isRotation = true;
            r.id = jr.Str("id");
            r.name = Clip(jr.Str("name", "Rotation"), 120);
            r.enabled = jr.Flag("enabled", true);
            if (!IdOk(r.id)) continue;
            ParseRule(jr, r.rule);
            r.rule.repeatMode = RepeatAlways;                       // how often is decided per member
            if (r.rule.trig == TrigRotation) r.rule.trig = TrigManual;
            const std::string order = jr.Str("order", "shuffle");
            r.order = order == "random" ? OrderRandom : order == "in_order" ? OrderInTurn : OrderShuffle;
            r.groupCooldownSec = ClampInt(jr.Int("cooldownMinutes", 0), 0, 100000) * 60;
            // (0.9.1, CONTRACT.md 6m) "another" (the default, also when missing) or "wait"; anything else: "another", as before
            const std::string ifCannot = jr.Str("ifPickCannotPlay", "another");
            r.ifCannot = ifCannot == "wait" ? IfCannotWait : IfCannotAnother;
            if (ifCannot != "wait" && ifCannot != "another")
                Log("conversations: rotation '%s': unknown ifPickCannotPlay '%.40s' - it picks another one right away (is the web tool newer than this "
                    "Crimson Dialogue?)", r.name.c_str(), ifCannot.c_str());
            rotations->push_back(std::move(r));
        }
    }
    for (const JVal& jc : root.List("conversations"))
    {
        if (jc.type != JVal::TObj || out.size() >= kMaxConversations) continue;
        Conversation c;
        c.id = Clip(jc.Str("id"), 40);
        c.name = Clip(jc.Str("name", "Untitled"), 120);
        c.enabled = jc.Flag("enabled", true);
        c.pack = Clip(jc.Str("pack", "main"), 40);
        if (c.id.empty()) continue;
        ParseRule(jc, c.rule);
        c.rotation = jc.Str("rotation");
        if (!IdOk(c.rotation)) c.rotation.clear();
        // (0.9.0, CONTRACT.md 6l) a member that keeps its own start: "rotationRole" particular / own with "ownStart" (its own
        // trigger object). Its "trigger" stays {"kind": "rotation"} for older plugins. A role without a usable own start (missing,
        // by hand only, "rotation", or a kind this plugin does not know) leaves it a backup, as an older plugin would treat it.
        // (0.9.2, CONTRACT.md 6n) A member with multiple starts may also carry "extraOwnStarts" (each with "role" and "trigger")
        // and "alsoBackup": true when another of its starts takes turns as a backup.
        if (!c.rotation.empty())
        {
            const std::string role = jc.Str("rotationRole");
            if (role == "particular" || role == "own")
            {
                const JVal* own = jc.Get("ownStart");
                Trigger start;
                if (own && own->type == JVal::TObj) ParseTrigger(*own, start);
                const std::string kind = own && own->type == JVal::TObj ? own->Str("kind", "manual") : std::string("(none)");
                if (start.trig != TrigManual && start.trig != TrigRotation)
                {
                    start.role = role == "particular" ? RoleParticular : RoleOwn;
                    CopyTrigger(start, c.rule);
                    c.role = start.role;
                }
                else
                    Log("conversations: '%s' (%s) is '%s' in its rotation, but its own start '%.40s' cannot be used - it takes turns as a backup",
                        c.name.c_str(), c.id.c_str(), role.c_str(), kind.c_str());
            }
            else if (!role.empty() && role != "backup")
                Log("conversations: '%s' (%s): unknown rotationRole '%.40s' - it takes turns as a backup (is the web tool newer than this Crimson Dialogue plugin?)",
                    c.name.c_str(), c.id.c_str(), role.c_str());
            for (const JVal& je : jc.List("extraOwnStarts"))
            {
                if (je.type != JVal::TObj || c.extraTriggers.size() + 1 >= kMaxTriggers) continue;
                const std::string er = je.Str("role");
                const JVal* et = je.Get("trigger");
                if ((er != "particular" && er != "own") || !et || et->type != JVal::TObj) continue;
                Trigger tr;
                ParseTrigger(*et, tr);
                if (tr.trig == TrigManual || tr.trig == TrigRotation)
                {
                    Log("conversations: '%s' (%s): extraOwnStarts entry with unusable kind '%.40s' - left out",
                        c.name.c_str(), c.id.c_str(), et->Str("kind", "manual").c_str());
                    continue;
                }
                tr.role = er == "particular" ? RoleParticular : RoleOwn;
                if (c.role == RoleBackup)
                {
                    CopyTrigger(tr, c.rule);
                    c.role = tr.role;
                }
                else c.extraTriggers.push_back(std::move(tr));
            }
            if (c.role != RoleBackup) c.alsoBackup = jc.Flag("alsoBackup", false);
        }
        else if (const JVal* ex = jc.Get("extraTriggers"))
        {
            // (0.9.2, CONTRACT.md 6n) standalone dialogue with additional starts (inclusive OR, up to kMaxTriggers total)
            if (ex->type == JVal::TArr && !ex->a.empty())
            {
                if (c.rule.trig == TrigManual || c.rule.trig == TrigRotation)
                    Log("conversations: '%s' (%s): extraTriggers ignored because its main start is '%s'",
                        c.name.c_str(), c.id.c_str(), kTrigNames[c.rule.trig]);
                else
                {
                    for (const JVal& jt : ex->a)
                    {
                        if (jt.type != JVal::TObj || c.extraTriggers.size() + 1 >= kMaxTriggers) continue;
                        Trigger tr;
                        ParseTrigger(jt, tr);
                        if (tr.trig == TrigManual || tr.trig == TrigRotation)
                        {
                            Log("conversations: '%s' (%s): extraTriggers entry with unusable kind '%.40s' - left out",
                                c.name.c_str(), c.id.c_str(), jt.Str("kind", "manual").c_str());
                            continue;
                        }
                        c.extraTriggers.push_back(std::move(tr));
                    }
                }
            }
        }
        // its lines and branches (0.8.0, CONTRACT.md 6k), and what changes once it has played
        StepParse sp;
        sp.c = &c;
        ParseSteps(jc.List("steps"), sp, 0, "steps", "");
        if (const JVal* d = jc.Get("do"))
        {
            ParseChanges(*d, c.doList, sp, "after it has played");
            if (!c.doList.empty()) c.branching = true;
        }
        if (!sp.leaveOut.empty())
        {
            Log("conversations: '%s' (%s) is left out: %s", c.name.c_str(), c.id.c_str(), sp.leaveOut.c_str());
            continue;
        }
        for (const std::string& note : sp.notes)
            Log("conversations: '%s' (%s): %s (the web tool never writes this; is it newer than this Crimson Dialogue plugin?)", c.name.c_str(), c.id.c_str(), note.c_str());
        if (const JVal* cond = jc.Get("conditions"))
            for (const JVal& who : cond->List("speakersPresent"))
                if (who.type == JVal::TStr) AddNeed(c, Clip(who.s, 24));
        if (const JVal* when = jc.Get("when"))
            for (const JVal& who : when->List("present"))
                if (who.type == JVal::TStr) AddNeed(c, Clip(who.s, 24));
        for (const std::string& who : c.need) c.rule.present |= CastBit(who);
        out.push_back(std::move(c));
    }
    for (Conversation& c : out)
    {
        c.nameLower = c.name;
        for (char& ch : c.nameLower)
            if (ch >= 'A' && ch <= 'Z') ch = (char)(ch - 'A' + 'a');
    }
    if (rotations)
    {
        std::unordered_map<std::string, size_t> at;
        for (size_t i = 0; i < rotations->size(); ++i)
        {
            Conversation& r = (*rotations)[i];
            at[r.id] = i;
            r.nameLower = r.name;
            for (char& ch : r.nameLower)
                if (ch >= 'A' && ch <= 'Z') ch = (char)(ch - 'A' + 'a');
        }
        for (const Conversation& c : out)
        {
            if (c.rotation.empty()) continue;
            auto it = at.find(c.rotation);
            if (it == at.end()) continue;
            Conversation& r = (*rotations)[it->second];
            ++r.memberCount;
            if (std::find(r.memberPacks.begin(), r.memberPacks.end(), c.pack) == r.memberPacks.end()) r.memberPacks.push_back(c.pack);
        }
    }
    return true;
}

// ---- who is here ---------------------------------------------------------------------------

// (0.5.0) The people heard speaking in the game lately, newest first (heard.inc fills it; guarded by g_lock). A line's speaker
// "heard" is the one who said what the dialogue answers: "heard:<key>" once it runs (ConvStartWith), the last one heard before.
struct HeardPerson : Speaker { DWORD at = 0; };
static std::vector<HeardPerson> g_heardPeople;
static const DWORD kHeardPersonMs = 5 * 60 * 1000;   // how long the last one heard stands in for "the one who said it"

static bool IsHeardWho(const std::string& who) { return !_strnicmp(who.c_str(), "heard", 5) && (who.size() == 5 || who[5] == ':'); }

static const char* ShownName(const std::string& contractName)
{
    if (IsHeardWho(contractName)) return "the person it answers";
    for (const KnownCharacter& k : kKnown)
        if (!_stricmp(contractName.c_str(), k.contractName)) return k.shown;
    if (!_stricmp(contractName.c_str(), "controlled")) return "the character you play";
    return contractName.c_str();
}

// Expects g_lock. The speaker a step's name means right now, or null.
static const Speaker* FindSpeakerFor(const std::string& who)
{
    if (IsHeardWho(who))
    {
        const uint32_t want = who.size() > 6 ? strtoul(who.c_str() + 6, nullptr, 10) : 0;
        for (const HeardPerson& p : g_heardPeople)
        {
            if (want ? p.key != want : ConvNow() - p.at > kHeardPersonMs) continue;
            if (FindActorByKey(p.key) == p.actor) return &p;
            if (want) return nullptr;
        }
        return nullptr;
    }
    const bool number = !who.empty() && who.find_first_not_of("0123456789") == std::string::npos;
    const unsigned long key = number ? strtoul(who.c_str(), nullptr, 10) : 0;
    for (const Speaker& s : g_speakers)
    {
        if (number) { if (key != 0 && s.key == key) return &s; }
        else if (!_stricmp(who.c_str(), "controlled")) { if (s.controlled) return &s; }
        else if (s.contractName[0] && !_stricmp(who.c_str(), s.contractName)) return &s;
    }
    return nullptr;
}

// Expects g_lock. "" when everyone the conversation needs is here, else who is missing.
static std::string MissingFor(const Conversation& c)
{
    std::string missing;
    for (const std::string& who : c.need)
    {
        if (IsHeardWho(who)) continue;           // known only once someone has spoken (ConvStartWith looks)
        if (FindSpeakerFor(who)) continue;
        if (!missing.empty()) missing += ", ";
        missing += ShownName(who);
    }
    return missing;
}

// ---- how a play went (kept per playthrough in the memory file, auto.inc; CONTRACT.md section 3) ----

enum { HowAuto = 0, HowHand, HowTest, HowTool, HowCount };
static const char* const kHowKeys[HowCount] = {"auto", "hand", "test", "tool"};
static const char* const kHowWords[HowCount] = {"by itself", "by hand", "as if its moment came", "from the web tool"};
// PlayCutOff (0.7.8): the game's own talk cut it off; it was played again from its first line, or skipped this time - either
// way not counted as played (the reason says which)
enum { PlayPlayed = 0, PlayStopped, PlayRefused, PlayMissing, PlayChance, PlayConditions, PlayLimit, PlayDropped, PlayOff, PlayFailed, PlayCutOff, PlayResultCount };
static const char* const kPlayKeys[PlayResultCount] = {"played", "stopped", "refused", "missing", "chance", "conditions", "limit", "dropped", "off", "failed", "cutOff"};
static const char* const kPlayWords[PlayResultCount] = {"played through", "stopped", "the game refused", "a speaker was missing", "skipped by chance",
                                                        "conditions not met", "not again: how often it may play", "dropped: no quiet moment came",
                                                        "would have played (automatic dialogues are off)", "could not start",
                                                        "cut off by the game, not counted as played"};
static void NotePlay(const std::string& id, const std::string& name, const std::string& rotation, int how, int result, const std::string& reason);   // auto.inc; expects g_lock
static AutoSettings EffectiveSettings();         // auto.inc; expects g_lock
// (0.8.0, CONTRACT.md 6k; auto.inc, expect g_lock) Where a dialogue goes from op `pc` of its step program, checking each line's
// "only if" and each branch's ways at that moment: the next line to say (`line`, and `pc` after it), or the end - WalkEndDone
// (after its last step), WalkEndStop (a branch with no way that holds and "if none: stop"), WalkEndMissing (a line without
// "only if" whose speaker is not with you stops it). `said`: lines said so far (the words when nothing was said). `quiet`:
// only look (no log). Decisions go into the log, `trail` (the history's reason) and `lastTurn` (the Now list).
enum { WalkEndDone = 0, WalkEndStop, WalkEndMissing };
struct WalkResult { int line = -1; int pc = 0; int end = WalkEndDone; std::string why, endPath; };   // endPath: where it ended early (the file's words)
// `inCutscene` (0.6.0): for a dialogue said in a cutscene, whose speakers are "with you" when they are in it.
static WalkResult WalkToLine(const Conversation& c, int pc, int said, bool quiet, std::string* trail, std::string* lastTurn, bool inCutscene = false);
// What line `line` changes once it has been said, unless done already in this moment (`done`, kept through a cut-off).
static void RunLineChanges(const Conversation& c, int line, std::vector<int>& done);

// ---- playing -------------------------------------------------------------------------------

// (0.6.0, CONTRACT.md 6x) A dialogue said while a cutscene plays: the cutscene it belongs to (scene.inc; g_cutLive holds its number
// while it plays), its moment on that cutscene's clock (hold.inc CutClock) and the cutscene in words. It is said as part of the
// cutscene, over whatever it does: neither the cutscene nor the game's talk holds it or cuts it off, only the game standing still.
struct CutMoment
{
    LONG serial = 0;           // 0 = any other dialogue
    DWORD at = 0;
    std::string words;         // "the 2nd cutscene of 'Discover Beatrice Azerian's Corpse'"
};
static const DWORD kCutLateMs = 2000;            // its first line so long after its moment is not said any more
static const DWORD kCutRetryMs = 200;            // the game refused a line in a cutscene: asked again

struct Playback
{
    bool active = false;
    Conversation conv;
    int step = 0;              // the next step to say
    DWORD dueAt = 0;
    bool handed = false;       // the due step has been handed to the game's thread
    DWORD handedAt = 0;
    GameJob* job = nullptr;    // the job slot carrying it
    DWORD refusedSince = 0;    // 0 = the game has not refused the current step
    bool refusing = false;
    int refusals = 0;          // how often the game refused the current step
    std::string refuseWhy;     // the reason last named (logged once per change)
    // (0.7.11) play time the current step has been refused (not counted while the game holds), and of it the time with a
    // reason that does not clear by itself soon (no reason given, the speaker cannot speak or is not in the group around
    // the player, too far away); a dialogue played again after a cut-off starts with what it had used. refuseClears: the
    // reason last named clears by itself (a scene, the game's talk, inspecting)
    DWORD refuseMs = 0, stuckMs = 0;
    bool refuseClears = false;
    // the speaker beyond the game's hearing range (the line not sent, 0.7.11): play time waited for them to come near
    // (kTooFarWaitMs), and how far they were at the last look (-1 = could not be read) against what range
    DWORD farMs = 0;
    bool refuseFar = false;
    float farDist = -1, farRange = 0;
    int lastId = 0;            // the game's number for the line said last
    DWORD lastEndsAt = 0;
    int serial = 0;            // changes with every start and stop
    bool automatic = false;    // started by the automatic player (by itself, or "as if its moment came")
    int how = HowHand;
    std::string pickedBy;      // the rotation that picked it ("" = none): its rules are checked again before it plays again after a cut
    int trigIdx = 0;           // (0.9.2) which start fired it (0 = primary, 1.. = extraTriggers[i-1])
    int restarts = 0;          // how often it was played again from the start after the game's talk cut it off (0.7.8)
    // (0.8.0, CONTRACT.md 6k) the step program: the op to look at once the line due (or being said) is over; how many lines
    // the game took in this play; the lines whose changes were made in this moment (kept through a cut-off and its replay, so
    // a line's changes are never made twice); the way it went in short words (its history's reason) and the latest turn
    int pc = 0;
    int said = 0;
    std::vector<int> doneDo;
    std::string trail, lastTurn;
    // the line said last, followed in the game's own list of lines (hold.inc, ReadGameLine): the next line waits until the
    // game is done with it
    bool following = false;
    std::string followWho;
    DWORD followLenMs = 0;     // what the game was given as the line's length (the recording + 0.3 s)
    DWORD followRunMs = 0;     // time the line has had while the game did not hold
    DWORD followReadAt = 0, followGoneAt = 0, followSeenAt = 0;
    float followSec = -1, followLen = 0;   // the game's own count of seconds for the line and its length, at the last reading
    float unheardSec = 0;      // how far the game's count went on while CDBanter held
    bool followByLength = false;           // the game's list could not be read: going by the recording's length
    int resaidStep = -1;       // the step said again after a hold (once per step)
    // the line said last was cut short when the game's own talk began (taken off the game's list well before its end):
    // said again once the hold is over (0.7.7)
    bool followCut = false;
    int cutWhy = 0;            // what held then (HoldWhy)
    uint32_t lastKey = 0;      // the speaker of the line said last (the game shows it as the current line's speaker)
    DWORD shownUntil = 0;      // the game counts as showing the line said last until then (OurLineOnScreen)
    int lastStyle = -1;        // the style it was sent with, -1 = the look's
    CutMoment cut;             // (0.6.0) said while a cutscene plays
    bool cutOver = false;      // ... which is over: the line being said ends by itself, the rest is left out
    // on hold: the game paused, in a menu, on the map, loading, or its own talk; after its talk, the quiet time after the
    // game talked (hold.inc)
    bool heard = false;        // (0.5.0) it answers a line someone said: only good in that moment (no long waits, not played again)
    bool holding = false;
    int holdWhy = 0;
    bool talkHeld = false;     // the game's own talk held it during this hold: it goes on after the quiet time after the game talked
    DWORD holdSince = 0, lastTick = 0;
};
static Playback g_play;                          // guarded by g_lock

// Is the game quiet, as the automatic player last saw it (auto.inc fills it; guarded by g_lock). A conversation whose
// line the game refused waits while it is not. afterTalkMs: what is left of the quiet time after the game talked (the
// whole of it while the game talks), counted on the automatic player's clock.
struct GameQuiet { bool talking = false, paused = false, loading = false, heardGameTalk = false; char why[64] = ""; DWORD afterTalkMs = 0; };
static GameQuiet g_quiet;

// A dialogue the game's own talk cut off (0.7.8; CutOffPlayback below). It waits here, not counted as played and with none
// of its after-effects (count, own wait, rotation turn, gap, flags), until the automatic player's round (auto.inc
// CutOffTick) either plays it again from its first line - once the game is quiet and the quiet time after the game talked
// has passed, if the interruption lasted at most `replayCutOffWithinSeconds` and (for automatic plays) every rule checked
// when its moment came holds again - or skips it this time (CutOffEnd). Guarded by g_lock.
enum { CutTalk = 0, CutQuietTime, CutWaitQuiet };
struct CutOffWait
{
    bool active = false;
    Conversation conv;         // as it was playing (a single line from the web tool is in no file)
    std::string pickedBy;      // the rotation that picked it, "" = none
    int trigIdx = 0;           // (0.9.2) which start fired it (0 = primary, 1.. = extraTriggers[i-1])
    int how = HowHand;
    bool automatic = false;
    int line = 0, total = 0;   // the line it was cut off at, of how many
    int talk = 0;              // what cut it off (TalkKind)
    int restarts = 0;          // how often this moment was played again already
    DWORD at = 0;              // ConvNow() when it was cut off
    DWORD lastAt = 0;          // ConvNow() at the automatic player's last count
    DWORD talkMs = 0;          // the interruption: how long the game's talk has had the floor since (its world running)
    DWORD waitMs = 0;          // after the quiet time: how long it waited for a quiet moment
    bool tooLong = false;      // the interruption went past the setting: skipped once the game is quiet
    int phase = CutTalk;       // what it waits for now (CutTalk: the game to be quiet; for the Now list and the status)
    const char* waitWhy = "";  // CutWaitQuiet: what keeps it from playing
    int limitSec = 60;         // the setting when last counted
    uint64_t playthrough = 0;
    bool playthroughSet = false;
    DWORD refuseMs = 0, stuckMs = 0, farMs = 0;   // the game was refusing its line when it was cut off: what it had used (0.7.11)
    std::vector<int> doneDo;   // (0.8.0) lines whose changes were made before the cut: not made again when it is played again
};
static CutOffWait g_cut;

// Is the line the game shows now one CDBanter gave it (line.inc NoteOwnLine), whether the playback knows of it yet or not any
// more? Its speaker and look, while the game lists it and a second after (a stopped line stays on screen for a moment: 0.3 s
// seen). Background thread.
static const DWORD kOwnLineTailMs = 1000;
static bool OwnLineOnScreen(const Situation& s)
{
    if (!s.hasFloor || s.style == layout::kStyleNone) return false;
    const LONG64 who = OwnLineWho(s.speakerKey, s.style);
    const DWORD now = ConvNow();
    bool ours = false;
    for (OwnLine& o : g_ownLines)
    {
        if (o.who != who || (LONG)((DWORD)o.until - now) <= 0) continue;
        const int id = o.id;
        const int state = id > 0 ? ReadGameLine(id).state : -1;
        const LONG tail = (LONG)(now + kOwnLineTailMs);
        // still listed (also through a pause): it goes on counting; taken off: only what is left of it
        if ((state == 1 && o.until - tail < 0) || (state == 0 && o.until - tail > 0)) InterlockedExchange(&o.until, tail);
        ours = true;
    }
    return ours;
}

static uint8_t LastLineStyle() { return g_play.lastStyle >= 0 ? (uint8_t)g_play.lastStyle : kLineLooks[LineLookIndex()].style; }   // expects g_lock

// Is the line the game shows now one of ours? While the game lists the line said last (FollowTick saw it there at its last
// look) and 0.6 s after; also what is left of it right after (the game's current line still has our line's look and
// speaker, up to 3 s later); and any line of ours the playback has not heard of yet or has let go (OwnLineOnScreen). A story
// line the game shows otherwise is its own talk (hold.inc GameTalkKind). Expects g_lock.
static bool OurLineOnScreen(const Situation& s)
{
    if (OwnLineOnScreen(s)) return true;
    if (g_play.lastId <= 0) return false;
    const DWORD now = ConvNow();
    if ((LONG)(g_play.shownUntil - now) > 0) return true;
    return g_play.lastKey && s.speakerKey == g_play.lastKey && s.style == LastLineStyle() && (LONG)(g_play.shownUntil + 3000 - now) > 0;
}

// How conversations ended, for the automatic player (guarded by g_lock). `notCounted` (0.7.11): dropped because the game
// would not let it speak - the automatic player only notes `what` in its list; nothing of a play counts (no count, own
// wait, rotation turn, gap or flags).
struct Outcome { int seq; std::string id; bool finished; bool automatic; int result; bool notCounted = false; std::string what; std::string pickedBy; };
static std::vector<Outcome> g_outcomes;
static int g_outcomeSeq = 0;
static std::vector<GameJob*> g_orphanJobs;       // guarded by g_lock: jobs of a playback that was stopped while the game's thread had them

// Expects g_lock; call before g_play is reset. Notes how the conversation that is playing ended. One said in a cutscene counts as
// played from its first line on, whatever ended it (0.6.0).
static void NoteOutcome(int result, std::string reason)
{
    if (!g_play.active && result != PlayPlayed) return;
    if (g_play.cut.serial && g_play.said > 0 && result != PlayPlayed)
    {
        reason = "its first line was said, so it counts as played; then: " + reason;
        result = PlayPlayed;
    }
    if (g_outcomes.size() > 32) g_outcomes.erase(g_outcomes.begin());
    g_outcomes.push_back(Outcome{++g_outcomeSeq, g_play.conv.id, result == PlayPlayed, g_play.automatic, result, false, "", g_play.pickedBy});
    if (g_play.conv.id != "(one line)") NotePlay(g_play.conv.id, g_play.conv.name, g_play.pickedBy.empty() ? g_play.conv.rotation : g_play.pickedBy, g_play.how, result, reason);
}

// An automatic dialogue whose first line the game has refused so far (0.7.11): it is only trying to start. It does not hold
// other dialogues back (auto.inc), and another start replaces it (it is then dropped, not counted). Expects g_lock.
static bool PlayTrying()
{
    return g_play.active && g_play.automatic && g_play.refusing && g_play.lastId <= 0 && g_play.step < (int)g_play.conv.steps.size();
}

// "the game refuses Oongka's line (3 s)", with the reason when one is known: "... (3 s) - Oongka is too far away (95 m;
// lines are heard up to 80 m)" (the Now list, the details, Coming up). Expects g_lock.
static std::string TryingWords()
{
    char b[200];
    const int i = std::min(g_play.step, (int)g_play.conv.steps.size() - 1);
    if (g_play.refuseFar)        // (0.7.11) the speaker too far to be heard: the line waits for them to come nearer
    {
        sprintf_s(b, " - waiting for them to come nearer (%lu s of at most %lu s)", g_play.farMs / 1000, layout::kTooFarWaitMs / 1000);
        return g_play.refuseWhy + b;
    }
    sprintf_s(b, "the game refuses %s's line (%lu s)", i >= 0 ? ShownName(g_play.conv.steps[i].speaker) : "the speaker", g_play.refuseMs / 1000);
    const bool reason = !g_play.refuseWhy.empty() && g_play.refuseWhy.rfind("the game gave no reason", 0) != 0;
    return reason ? std::string(b) + " - " + g_play.refuseWhy : std::string(b);
}

// An automatic dialogue the game would not let speak is dropped this time (0.7.11): not counted as played, and nothing of a
// play is noted - no count, no own wait, no rotation turn, no gap, no flags (as for one skipped after a cut-off, 0.7.8). The
// history says why; the automatic player notes it in its list ("dropped: ... - not counted as played"). Expects g_lock; the
// caller resets the playback.
static void DropRefused(const std::string& why, int result = PlayRefused)
{
    if (!g_play.active) return;
    if (g_outcomes.size() > 32) g_outcomes.erase(g_outcomes.begin());
    Outcome o{++g_outcomeSeq, g_play.conv.id, false, g_play.automatic, result};
    o.notCounted = true;
    o.what = "dropped: " + why + " - not counted as played";
    g_outcomes.push_back(o);
    if (g_play.conv.id != "(one line)") NotePlay(g_play.conv.id, g_play.conv.name, g_play.conv.rotation, g_play.how, result, why + "; not counted as played");
    g_play.active = false;
}
static int g_stopLineId = 0;                     // a line still to cut off (no job slot was free); guarded by g_lock
static volatile LONG g_playDirty = 0;

// A refused line is tried again: by hand every 0.4 s for 10 seconds of play (0.7.11; 6 before), then it stops and the
// menu says why. An automatic dialogue tries once a second (only while nobody nearby is talking); from 0.7.11 it is dropped,
// not counted as played, after 5 seconds of play refused with no reason given or one that does not clear by itself soon,
// and in any case once it has been refused for longer than "wait for a quiet moment at most" (0.7.1 to 0.7.10 waited up to
// 2 minutes, blocking every other dialogue). Time while the game holds does not count.
static const DWORD kAnswerPatienceMs = 3000;   // (0.5.0) how long the game may refuse the first line of an answer to someone
static const DWORD kRefusalPatienceMs = 10000, kRetryMs = 400, kRefusalStuckMs = 5000, kRetryAutoMs = 1000, kHandoverPatienceMs = 2000;
// A dialogue on hold for this long in one go stops (what was said is stale by then, and a wrong "paused" reading or a scene
// that never ends can never keep one waiting for ever). The game still listing a line this long past its length and the
// time it had: the dialogue goes on without it. A line the game went on with for this long while CDBanter held (the
// world ran on behind a menu) is said again; so is a line the game took off its list this long before its end when its
// own talk began (kCutSec). A line taken off early with no talk beginning is waited on for kCutGraceMs, the time the
// background thread may take to see a scene that began.
static const DWORD kHoldPatienceMs = 30 * 60 * 1000, kFollowSlackMs = 10000, kCutGraceMs = 700;
static const float kUnheardSec = 1.0f, kCutSec = 1.0f;

// What the game shows after it took a line: checked 0.3 s, 1.5 s and just after the recording's end, from the dialogue
// manager (its current line's style and speaker, +0xB0 / +0xB8, and its list of characters speaking, +0xF0 / +0xF8),
// and written to the log, so "shown" is backed by what the game itself holds. Guarded by g_lock.
struct LineWatch
{
    int id = 0;
    uint32_t speakerKey = 0;
    uint8_t style = 0;
    DWORD at = 0, length = 0;
    int stage = 0;
    int onScreen = 0, speaking = 0, checks = 0;
    std::string who;
};
static LineWatch g_watch;

struct LineEvidence { bool read = false; uint32_t lines = 0, speakerKey = 0; uint8_t style = 14; bool speaking = false; };

static LineEvidence ReadLineEvidence(uint32_t speakerKey)
{
    LineEvidence e;
    const uintptr_t m = DialogManager();
    uint8_t b[0x100];
    if (!m || !FReadMem(m, b, sizeof(b))) return e;
    e.read = true;
    memcpy(&e.lines, b + 0x28, 4);
    e.style = b[0xB0];
    memcpy(&e.speakerKey, b + 0xB8, 4);
    uintptr_t arr = 0;
    uint32_t cnt = 0;
    memcpy(&arr, b + 0xF0, 8);
    memcpy(&cnt, b + 0xF8, 4);
    for (uint32_t i = 0; i < cnt && i < 32 && IsPtr(arr); ++i)
        if (FRd32(arr + (uintptr_t)i * 0x40 + 0x28) == speakerKey) e.speaking = true;
    return e;
}

static void WatchLine(int id, uint32_t speakerKey, const char* who, DWORD length, DWORD now)   // expects g_lock
{
    g_watch = LineWatch();
    g_watch.id = id;
    g_watch.speakerKey = speakerKey;
    g_watch.style = LastLineStyle();
    g_watch.at = now;
    g_watch.length = length;
    g_watch.who = who;
}

static void WatchTick(DWORD now)                 // expects g_lock
{
    if (!g_watch.id) return;
    const DWORD due[3] = {300, 1500, g_watch.length + 500};
    const DWORD t = now - g_watch.at;
    if (g_watch.stage >= 3 || t < due[g_watch.stage]) return;
    const LineEvidence e = ReadLineEvidence(g_watch.speakerKey);
    ++g_watch.stage;
    ++g_watch.checks;
    const bool ours = e.read && e.lines > 0 && e.speakerKey == g_watch.speakerKey && e.style == g_watch.style;
    g_watch.onScreen += ours;
    g_watch.speaking += e.speaking;
    char what[200];
    if (!e.read) strcpy_s(what, "the dialogue manager could not be read");
    else if (ours) sprintf_s(what, "on screen (the game's current line is %s's, in the plugin's style %u)", g_watch.who.c_str(), e.style);
    else if (!e.lines || e.style == layout::kStyleNone) strcpy_s(what, "nothing on screen");
    else sprintf_s(what, "another line on screen (style %u, speaker %X)", e.style, e.speakerKey);
    Log("line %d (%s), %.1f s after the game took it: %s; %s is %sin the game's list of characters speaking", g_watch.id, g_watch.who.c_str(), t / 1000.0, what,
        g_watch.who.c_str(), e.speaking ? "" : "not ");
    if (g_watch.stage == 3)
    {
        Log("line %d (%s): the game showed it in %d of %d checks and listed %s as speaking in %d", g_watch.id, g_watch.who.c_str(), g_watch.onScreen, g_watch.checks,
            g_watch.who.c_str(), g_watch.speaking);
        g_watch = LineWatch();
    }
}

static void SetStatus(const char* fmt, ...)      // expects g_lock
{
    va_list ap;
    va_start(ap, fmt);
    vsnprintf_s(g_status, sizeof(g_status), _TRUNCATE, fmt, ap);
    va_end(ap);
}

// Asks the game's thread to cut a line off. Any thread; no result is collected.
static void PostStopLine(int id)                 // expects g_lock
{
    if (id <= 0) return;
    GameJob* j = JobAlloc(JobStopLine);
    if (!j)
    {
        g_stopLineId = id;                       // tried again by ConvTick
        return;
    }
    j->stopId = id;
    j->autoFree = true;
    JobPost(j);
}

// The playback is being reset while its job is out: the job is cancelled, or freed once the game's thread is done with it.
static void DropPlaybackJob()                    // expects g_lock
{
    if (!g_play.job) return;
    if (!JobCancel(g_play.job)) g_orphanJobs.push_back(g_play.job);
    g_play.job = nullptr;
}

static void ResetPlayback()                      // expects g_lock
{
    DropPlaybackJob();
    const int serial = g_play.serial + 1;
    g_play = Playback();
    g_play.serial = serial;
}

// ---- a dialogue the game's own talk cut off (0.7.8) ------------------------------------------------------------

// "45 s", "2 min", "1 min 5 s"
static std::string LastedWords(DWORD ms)
{
    const DWORD s = (ms + 500) / 1000;
    char b[48];
    if (s < 60) sprintf_s(b, "%lu s", s);
    else if (s % 60 == 0) sprintf_s(b, "%lu min", s / 60);
    else sprintf_s(b, "%lu min %lu s", s / 60, s % 60);
    return b;
}

// "by a cutscene at line 3 of 7". Expects g_lock.
static std::string CutOffAt()
{
    char b[160];
    sprintf_s(b, "by %s at line %d of %d", CutByWords(g_cut.talk), g_cut.line, g_cut.total);
    return b;
}

// The dialogue the game cut off is not played again this time (`why` in plain words): its history and the log say so. It
// does not count as played (nothing of a play is noted: count, own wait, rotation turn, gap, flags), so an automatic one
// comes again when its moment comes. Expects g_lock.
static void CutOffEnd(const std::string& why)
{
    if (!g_cut.active) return;
    const bool automatic = g_cut.automatic;
    const char* verb = automatic ? "skipped this time" : "not played again";
    const char* again = automatic ? "; it comes again when its moment comes" : "";
    Log("dialogue '%s' %s (%s) - not counted as played%s", g_cut.conv.name.c_str(), verb, why.c_str(), again);
    if (g_cut.conv.id != "(one line)")
        NotePlay(g_cut.conv.id, g_cut.conv.name, g_cut.pickedBy.empty() ? g_cut.conv.rotation : g_cut.pickedBy, g_cut.how, PlayCutOff,
                 CutOffAt() + "; " + verb + " (" + why + ")" + again);
    if (!g_play.active) SetStatus("%s: %s (%s) - not counted as played", automatic ? "Skipped this time" : "Not played again", g_cut.conv.name.c_str(), why.c_str());
    g_cut = CutOffWait();
    InterlockedExchange(&g_playDirty, 1);
}

// What the dialogue the game cut off waits for, in plain words (the Now list, the status line, state.json). Expects g_lock.
static std::string CutOffWords()
{
    char b[300];
    const char* verb = g_cut.automatic ? "skipped this time" : "not played again";
    if (g_cut.tooLong && g_cut.limitSec <= 0) sprintf_s(b, "%s once the game is quiet (playing a cut-off dialogue again is off in Settings)", verb);
    else if (g_cut.tooLong)
        sprintf_s(b, "%s once the game is quiet (the interruption has lasted over %s) - not counted as played", verb, LastedWords((DWORD)g_cut.limitSec * 1000).c_str());
    else if (g_cut.phase == CutQuietTime)
        sprintf_s(b, "plays again from the start after the quiet time after the game talked, %lu s left", (g_quiet.afterTalkMs + 999) / 1000);
    else if (g_cut.phase == CutWaitQuiet) sprintf_s(b, "plays again from the start at the next quiet moment (now: %s)", g_cut.waitWhy);
    else
    {
        const DWORD limit = (DWORD)g_cut.limitSec * 1000;
        sprintf_s(b, "plays again from the start once the game is quiet, if the interruption ends within %s", LastedWords(limit > g_cut.talkMs ? limit - g_cut.talkMs : 0).c_str());
    }
    return b;
}

// Starts a conversation. Any thread. Returns false and says why when it cannot start. `pickedBy`: the rotation that picked it
// (automatic plays); `restarts`: how often this moment was played again after the game's talk cut it off (0.7.8);
// `refuseMs` / `stuckMs`: what the game's refusals had used before it was cut off (0.7.11, RefusalTick); `doneDo`: the lines
// whose changes were made before it was cut off (0.8.0). `failResult` (0.8.0): when it does not start, the history's result
// for it - PlayConditions when it has nothing to say (no line's "only if" holds, or its first branch has no way that holds
// and stops it: not counted as played), PlayMissing when a line without "only if" in a branch stops it at once, else -1.
// `cut` (0.6.0): it is said while that cutscene plays, its first line at that moment; `heard` then only tells who "the one who
// said it" is.
static bool ConvStartWith(const Conversation& conv, char* msg, size_t msgN, int how = HowHand, const std::string& pickedBy = std::string(), int restarts = 0,
                          DWORD refuseMs = 0, DWORD stuckMs = 0, DWORD farMs = 0, const std::vector<int>* doneDo = nullptr, int* failResult = nullptr, int trigIdx = 0,
                          const HeardLine* heard = nullptr, bool stopHeard = false, const CutMoment* cut = nullptr)
{
    msg[0] = 0;
    if (failResult) *failResult = -1;
    if (!g.ready) sprintf_s(msg, msgN, "The plugin is not ready: %s", g.problem);
    else if (!g_line.ready) sprintf_s(msg, msgN, "Exact lines are off: %s", g_line.problem);
    else if (conv.steps.empty()) sprintf_s(msg, msgN, "'%s' has no lines yet", conv.name.c_str());
    else if (!g_testDirect && !InputWatchInstalled()) sprintf_s(msg, msgN, "Cannot reach the game's own thread right now");
    if (msg[0]) return false;
    Guard lk(g_lock);
    const std::string missing = MissingFor(conv);
    if (!missing.empty())
    {
        sprintf_s(msg, msgN, "'%s' needs %s here", conv.name.c_str(), missing.c_str());
        return false;
    }
    // (0.8.0) where it starts, decided now: a line whose "only if" does not hold (or whose speaker is not with you) is skipped,
    // a branch takes the first way that holds - before anything that plays is disturbed
    Conversation run = conv;
    // (0.5.0) "the one who said it": from here on the very person who said the line it answers (started by hand: the last one heard)
    std::string heardWho;
    for (ConvStep& st : run.steps)
    {
        if (!IsHeardWho(st.speaker)) continue;
        if (heardWho.empty())
        {
            const Speaker* sp = FindSpeakerFor(heard ? "heard:" + std::to_string(heard->key) : std::string("heard"));
            if (!sp || (heard && !heard->key))
            {
                sprintf_s(msg, msgN, "'%s' needs %s here", conv.name.c_str(), ShownName(st.speaker));
                return false;
            }
            heardWho = "heard:" + std::to_string(sp->key);
        }
        st.speaker = heardWho;
    }
    EnsureProgram(run);
    std::string trail, turn;
    const WalkResult w = WalkToLine(run, 0, 0, false, &trail, &turn, cut != nullptr);
    if (w.line < 0)
    {
        const bool stop = w.end == WalkEndMissing;
        if (stop) sprintf_s(msg, msgN, "%s", w.why.c_str());
        else sprintf_s(msg, msgN, "nothing to say: %s", w.why.c_str());
        if (failResult) *failResult = stop ? PlayMissing : PlayConditions;
        Log("dialogue '%s' does not start: %s%s", conv.name.c_str(), msg, stop ? "" : " - not counted as played");
        return false;
    }
    if (g_play.lastId > 0 && ConvNow() < g_play.lastEndsAt) PostStopLine(g_play.lastId);   // cut the conversation that is running
    // one only trying to start (the game refusing its first line) gives way: dropped, not counted as played (0.7.11)
    if (PlayTrying())
    {
        const std::string who = ShownName(g_play.conv.steps[g_play.step].speaker);
        Log("dialogue '%s': gave way to '%s' while the game refused %s's line (%.1f s)", g_play.conv.name.c_str(), conv.name.c_str(), who.c_str(),
            g_play.refuseMs / 1000.0);
        DropRefused("the game would not let " + who + " speak, and another dialogue went first");
    }
    else NoteOutcome(PlayStopped, "another dialogue was started");
    // a dialogue the game cut off and still waiting is not played again (one said in a cutscene leaves it waiting: it plays after it)
    if (!cut) CutOffEnd("another dialogue was started");
    ResetPlayback();
    g_play.active = true;
    g_play.how = how;
    g_play.automatic = how == HowAuto || how == HowTest;
    g_play.pickedBy = pickedBy;
    g_play.trigIdx = trigIdx;
    g_play.restarts = restarts;
    g_play.refuseMs = refuseMs;
    g_play.stuckMs = stuckMs;
    g_play.farMs = farMs;
    g_play.conv = std::move(run);
    g_play.step = w.line;
    g_play.pc = w.pc;
    g_play.trail = trail;
    g_play.lastTurn = turn;
    if (doneDo) g_play.doneDo = *doneDo;
    g_play.dueAt = ConvNow() + g_play.conv.steps[w.line].pauseMs;
    g_play.heard = heard && !cut;
    if (cut)
    {
        g_play.cut = *cut;
        g_play.cut.at += (DWORD)g_play.conv.steps[w.line].pauseMs;
        const LONG left = (LONG)(g_play.cut.at - CutClock());
        g_play.dueAt = ConvNow() + (DWORD)(left > 0 ? left : 0);
    }
    else if (heard && stopHeard)
    {
        // it takes the place of what was said: that line is cut off, and the first line comes without its wait
        if (ReadGameLine((int)heard->number).state != 0) PostStopLine((int)heard->number);
        g_play.dueAt = ConvNow();
    }
    sprintf_s(msg, msgN, "Playing: %s", conv.name.c_str());
    SetStatus("%s", msg);
    InterlockedExchange(&g_playDirty, 1);
    return true;
}

static bool ConvStart(const std::string& id, char* msg, size_t msgN, int how = HowHand)
{
    Conversation conv;
    bool found = false;
    {
        Guard lk(g_lock);
        for (const Conversation& c : g_convs)
            if (c.id == id)
            {
                conv = c;
                found = true;
            }
    }
    if (!found)
    {
        sprintf_s(msg, msgN, "No dialogue '%s' (save it in the web tool first)", id.c_str());
        return false;
    }
    int fail = -1;
    if (ConvStartWith(conv, msg, msgN, how, std::string(), 0, 0, 0, 0, nullptr, &fail)) return true;
    Guard lk(g_lock);   // a start by hand or from the web tool that did not happen is in the conversation's history too
    NotePlay(conv.id, conv.name, conv.rotation, how, fail >= 0 ? fail : strstr(msg, " needs ") ? PlayMissing : PlayFailed, msg);
    return false;
}

// One line on its own (the web tool's "say this line in game").
static bool ConvStartLine(const char* speaker, const char* voice, const char* lineKey, const char* text, int durMs, char* msg, size_t msgN, int format = 0)
{
    Conversation c;
    c.id = "(one line)";
    c.name = std::string(ShownName(speaker)) + ": " + (text && *text ? Clip(text, 60) : std::string(lineKey));
    ConvStep s;
    s.speaker = speaker;
    s.voice = voice;
    s.lineKey = lineKey;
    s.text = text ? text : "";
    s.durMs = durMs;
    s.format = format;
    c.steps.push_back(s);
    AddNeed(c, s.speaker);
    return ConvStartWith(c, msg, msgN, HowTool);
}

// Stops whatever is playing. Any thread. Returns false when nothing was.
static bool ConvStop(const char* why)
{
    {
        Guard lk(g_lock);
        if (!g_play.active && !(g_play.lastId > 0 && ConvNow() < g_play.lastEndsAt))
        {
            if (!g_cut.active) return false;
            CutOffEnd(why && *why ? why : "stopped by hand");   // a dialogue the game cut off, waiting to be played again (0.7.8)
            InterlockedExchange(&g_playDirty, 1);
            return true;
        }
        if (g_play.lastId > 0 && ConvNow() < g_play.lastEndsAt) PostStopLine(g_play.lastId);
        if (g_watch.id && g_watch.id == g_play.lastId)
        {
            Log("line %d (%s): stopped by hand %.1f s after the game took it (shown in %d of %d checks so far)", g_watch.id, g_watch.who.c_str(),
                (ConvNow() - g_watch.at) / 1000.0, g_watch.onScreen, g_watch.checks);
            g_watch = LineWatch();
        }
        const std::string name = g_play.conv.name;
        NoteOutcome(PlayStopped, why && *why ? why : "stopped by hand");
        ResetPlayback();
        SetStatus("Stopped: %s%s%s", name.c_str(), why && *why ? " - " : "", why ? why : "");
        InterlockedExchange(&g_playDirty, 1);
    }
    MarkDirty();
    return true;
}

// ---- where the dialogue goes next (0.8.0, CONTRACT.md 6k) -------------------------------------------------------------

// The way a dialogue went, in short words, for its history ("took the branch 'If Oongka is with you' (step 2); skipped
// Damiane's line (line 3: ...)"). Kept short: the history keeps 400 characters of a reason.
static void AppendTrail(std::string& trail, const std::string& t)
{
    if (trail.size() >= 380) return;
    if (!trail.empty()) trail += "; ";
    trail += t;
    if (trail.size() > 390) trail = trail.substr(0, 387) + "...";
}

static void ClearRefusal()                       // expects g_lock
{
    g_play.refusing = false;
    g_play.refusedSince = 0;
    g_play.refusals = 0;
    g_play.refuseWhy.clear();
    g_play.refuseMs = g_play.stuckMs = g_play.farMs = 0;
    g_play.refuseClears = g_play.refuseFar = false;
}

// A dialogue that ends without the game having taken any line of it (every line it reached was skipped, or a branch with no
// way that holds stopped it first) has nothing to say: not counted as played (CONTRACT.md 6k) - no count, own wait, rotation
// turn, gap, flags or changes; history result "conditions". Expects g_lock; ends the playback.
static void EndNothingToSay(const std::string& why)
{
    if (!g_play.active) return;
    if (g_outcomes.size() > 32) g_outcomes.erase(g_outcomes.begin());
    Outcome o{++g_outcomeSeq, g_play.conv.id, false, g_play.automatic, PlayConditions};
    o.notCounted = true;
    o.what = "nothing to say: " + why + " - not counted as played";
    g_outcomes.push_back(o);
    if (g_play.conv.id != "(one line)") NotePlay(g_play.conv.id, g_play.conv.name, g_play.conv.rotation, g_play.how, PlayConditions, "nothing to say: " + why);
    Log("dialogue '%s': nothing to say (%s) - not counted as played", g_play.conv.name.c_str(), why.c_str());
    SetStatus("Nothing to say: %s - %s (not counted as played)", g_play.conv.name.c_str(), why.c_str());
    g_play.active = false;
}

// (0.6.0) A dialogue said in a cutscene ends here: the cutscene is over, or the line due would come too late. The rest is left out.
// Played once a line was said; else dropped, not counted. Expects g_lock; ends the playback.
static void CutPlayEnd(const std::string& why, int result = PlayDropped)
{
    if (!g_play.active) return;
    const std::string name = g_play.conv.name;
    if (g_play.said > 0)
    {
        Log("dialogue '%s': the rest is left out (%s) - it counts as played", name.c_str(), why.c_str());
        AppendTrail(g_play.trail, "the rest was left out: " + why);
        NoteOutcome(PlayPlayed, g_play.trail);
        g_play.active = false;
        SetStatus("Finished: %s - the rest was left out: %s", name.c_str(), why.c_str());
    }
    else
    {
        Log("dialogue '%s': not said (%s) - not counted as played", name.c_str(), why.c_str());
        DropRefused(why, result);
        ResetPlayback();
        SetStatus("Not said: %s - %s (not counted as played)", name.c_str(), why.c_str());
    }
    InterlockedExchange(&g_playDirty, 1);
}

// After the line said last, or a line skipped when it was due: the next line the step program reaches (its "only if" and
// the branches on the way checked now), after its own wait; or the end. `lead` starts the log line, `lineNo` (0-based) is the
// line it comes from (the status line). Expects g_lock.
static void GoOn(DWORD now, const std::string& lead, int lineNo)
{
    const int total = (int)g_play.conv.steps.size();
    const WalkResult w = WalkToLine(g_play.conv, g_play.pc, g_play.said, false, &g_play.trail, &g_play.lastTurn, g_play.cut.serial != 0);
    if (w.line >= 0)
    {
        g_play.step = w.line;
        g_play.pc = w.pc;
        const int pause = g_play.conv.steps[w.line].pauseMs;
        Log("%s; the next line follows in %.1f s", lead.c_str(), pause / 1000.0);
        g_play.dueAt = now + pause;
        SetStatus("Playing: %s (line %d of %d)", g_play.conv.name.c_str(), lineNo + 1, total);
    }
    else if (w.end == WalkEndMissing)
    {
        Log("%s; %s", lead.c_str(), w.why.c_str());
        NoteOutcome(PlayMissing, w.why);
        g_play.active = false;
        SetStatus("Stopped: %s - %s", g_play.conv.name.c_str(), w.why.c_str());
    }
    else if (g_play.said <= 0)
    {
        Log("%s", lead.c_str());
        EndNothingToSay(w.why);
    }
    else
    {
        if (w.end == WalkEndStop) Log("%s; the dialogue ends here: %s", lead.c_str(), w.why.c_str());
        else Log("%s; that was the last line", lead.c_str());
        NoteOutcome(PlayPlayed, g_play.trail);
        g_play.active = false;
        if (total > 1) SetStatus("Finished: %s", g_play.conv.name.c_str());
        else SetStatus("Said: %s", g_play.conv.name.c_str());
    }
    InterlockedExchange(&g_playDirty, 1);
}

// The line due is not said after all (0.8.0): a line that plays only if, whose speaker is not here any more or stayed too
// far away to be heard, is skipped - never a stop (CONTRACT.md 6k) - and the dialogue goes on. Expects g_lock.
static void SkipDueLine(DWORD now, const std::string& why)
{
    const int i = g_play.step;
    if (!g_play.active || i < 0 || i >= (int)g_play.conv.steps.size()) return;
    char t[400];
    sprintf_s(t, "skipped %s's line (line %d: %s)", ShownName(g_play.conv.steps[i].speaker), i + 1, why.c_str());
    AppendTrail(g_play.trail, t);
    g_play.lastTurn = t;
    ClearRefusal();
    GoOn(now, "dialogue '" + g_play.conv.name + "': " + t, i);
}

// The result of a step the game's thread carried out: move the conversation on. Expects g_lock.
static void ApplyStepResult(const GameJob* j)
{
    const int index = g_play.step, total = (int)g_play.conv.steps.size();
    const ConvStep& step = g_play.conv.steps[index];
    const char* who = ShownName(step.speaker);
    const std::string convName = g_play.conv.name;
    const int r = j->result;
    const DWORD now = ConvNow();
    g_play.handed = false;
    if (r > 0)
    {
        const int dur = step.durMs > 0 ? step.durMs : (int)std::max<size_t>(1500, std::min<size_t>(12000, 1000 + 65 * step.text.size()));
        g_play.lastId = r;
        g_play.lastEndsAt = now + dur + 300;
        if (g_play.refusing) Log("line: %s's line was taken after %d refusal(s) in %.1f s", who, g_play.refusals, (now - g_play.refusedSince) / 1000.0);
        g_play.refusedSince = 0;
        g_play.refusing = false;
        g_play.refusals = 0;
        g_play.refuseWhy.clear();
        g_play.refuseMs = g_play.stuckMs = g_play.farMs = 0;
        g_play.refuseClears = g_play.refuseFar = false;
        g_play.lastStyle = j->styleUsed;
        WatchLine(r, j->key, who, (DWORD)dur, now);
        ++g_play.said;
        // the next line (or the end) comes once the game is done with this one (FollowTick)
        g_play.following = true;
        g_play.followWho = who;
        g_play.followLenMs = (DWORD)dur + 300;
        g_play.followRunMs = 0;
        g_play.followReadAt = g_play.followGoneAt = g_play.followSeenAt = 0;
        g_play.followSec = -1;
        g_play.followLen = 0;
        g_play.unheardSec = 0;
        g_play.followByLength = false;
        g_play.followCut = false;
        g_play.lastKey = j->key;
        g_play.shownUntil = now + dur + 900;     // until the game's list says otherwise (FollowTick)
        ++g_play.step;
        SetStatus("Playing: %s (line %d of %d)", convName.c_str(), index + 1, total);
    }
    else if (r == kLineRefused)
    {
        std::string values;
        bool clears = false;
        // the game's refusal, named from what its routine checked; or (0.7.11) CDBanter's own check before sending: too far
        const std::string cause = j->notSent || j->noCutscene ? std::string(j->why)
                                  : j->facts.have ? RefusalWords(j->facts, who, &values, &clears) : std::string("the game gave no reason the plugin could read");
        if (!g_play.refusing)
        {
            g_play.refusing = true;
            g_play.refusedSince = now;
            g_play.refusals = 0;
        }
        ++g_play.refusals;
        g_play.refuseClears = clears || j->noCutscene;
        g_play.refuseFar = j->notSent;            // the speaker beyond the game's hearing range: waited for (RefusalTick)
        if (j->notSent)
        {
            g_play.farDist = j->awayM;
            g_play.farRange = j->rangeM;
        }
        // logged when the kind of reason changes (not for every new distance in "34 m")
        auto kindOf = [](const std::string& w) { return w.substr(0, w.find(" (")); };
        if (kindOf(cause) != kindOf(g_play.refuseWhy))
        {
            if (j->notSent || j->noCutscene) Log("line: %s's line not sent: %s", who, cause.c_str());
            else Log("line: the game refused %s's line: %s [%s]", who, cause.c_str(), values.c_str());
        }
        g_play.refuseWhy = cause;
        // how long it may go on refusing is counted in ConvTick (RefusalTick), on the time the game plays; a speaker too far
        // away is looked at again four times a second, so the line goes as soon as they are near enough
        g_play.dueAt = now + (g_play.cut.serial ? kCutRetryMs : j->notSent ? 250 : g_play.automatic ? kRetryAutoMs : kRetryMs);
        if (j->notSent && !g_play.cut.serial) SetStatus("Waiting: %s - waiting up to %lu s for them to come nearer", cause.c_str(), layout::kTooFarWaitMs / 1000);
        else SetStatus("Waiting: the game is not letting %s speak yet - %s", who, cause.c_str());
    }
    else
    {
        const char* why = j->why[0] ? j->why : "the line could not be said";
        NoteOutcome(strstr(why, "no longer") || strstr(why, "not here") ? PlayMissing : PlayFailed, why);
        g_play.active = false;
        SetStatus("Stopped: %s", why);
    }
    InterlockedExchange(&g_playDirty, 1);
}

// The game refusing the current step (0.7.11): counts the play time `dt` (the caller passes only time the game does not hold)
// and gives up once it is too long. By hand: after kRefusalPatienceMs, the reason in the status line (the menu shows it).
// Automatic: dropped, not counted as played (DropRefused), after kRefusalStuckMs with no reason given or one that does not
// clear soon, or once refused longer than "wait for a quiet moment at most" whatever the reason. The time someone nearby
// talks (an automatic dialogue waits then) counts towards the latter only. The counts carry over to a play after a cut-off.
// Expects g_lock; true when the playback ended.
static bool RefusalTick(DWORD dt)
{
    if (!g_play.active || !g_play.refusing || g_play.step >= (int)g_play.conv.steps.size()) return false;
    if (g_play.cut.serial && !g_play.said) return false;   // (0.6.0) it has its moment, or it is gone (ConvTick)
    const bool chatter = g_play.automatic && g_quiet.talking && !g_play.heard && !g_play.cut.serial;
    g_play.refuseMs += dt;
    if (g_play.refuseFar) g_play.farMs += dt;          // waiting for the speaker to come within hearing range (0.7.11)
    else if (!g_play.refuseClears && !chatter) g_play.stuckMs += dt;
    const char* who = ShownName(g_play.conv.steps[g_play.step].speaker);
    // the speaker too far to be heard: "Oongka was too far away to be heard (95 m; lines are heard up to 80 m)"
    char farWhy[200] = "";
    if (g_play.refuseFar)
    {
        const std::string upTo = HeardUpTo(g_play.farRange);
        if (g_play.farDist < 0) sprintf_s(farWhy, "where %s was could not be read (%s)", who, upTo.c_str());
        else sprintf_s(farWhy, "%s was too far away to be heard (%.0f m; %s)", who, g_play.farDist, upTo.c_str());
    }
    // (0.8.0) a line that plays only if, whose speaker stayed too far away to be heard: skipped, the dialogue goes on
    const bool optional = g_play.conv.steps[g_play.step].cond >= 0;
    if (!g_play.automatic)
    {
        if (g_play.refuseMs <= kRefusalPatienceMs) return false;
        if (g_play.refuseFar && optional)
        {
            SkipDueLine(ConvNow(), farWhy);
            return true;
        }
        char why[400];
        if (g_play.refuseFar) strcpy_s(why, farWhy);
        else sprintf_s(why, "the game would not let %s speak for %lu seconds: %s", who, kRefusalPatienceMs / 1000, g_play.refuseWhy.c_str());
        Log("line: gave up after %d refusal(s): %s", g_play.refusals, why);
        NoteOutcome(PlayRefused, why);
        ResetPlayback();
        SetStatus("Stopped: %s", why);
        InterlockedExchange(&g_playDirty, 1);
        return true;
    }
    const bool answer = g_play.heard && !g_play.said;   // (0.5.0) an answer to what someone said is only good right after it
    const DWORD window = answer ? kAnswerPatienceMs : (DWORD)EffectiveSettings().waitSec * 1000;
    const bool stuck = g_play.stuckMs >= (answer ? kAnswerPatienceMs : kRefusalStuckMs);
    const bool farTooLong = g_play.farMs >= (answer ? kAnswerPatienceMs : layout::kTooFarWaitMs);
    if (!stuck && !farTooLong && g_play.refuseMs - g_play.farMs <= window) return false;
    if (g_play.refuseFar && farTooLong && optional)
    {
        SkipDueLine(ConvNow(), farWhy);
        return true;
    }
    const bool noReason = g_play.refuseWhy.rfind("the game gave no reason", 0) == 0;
    const std::string why = g_play.refuseFar ? std::string(farWhy)
                                             : std::string("the game would not let ") + who + " speak (" + (noReason ? std::string("no reason given") : g_play.refuseWhy) + ")";
    Log("line: gave up on %s's line after %d refusal(s) in %.1f s of play%s - %s", who, g_play.refusals, g_play.refuseMs / 1000.0,
        g_play.restarts ? " (counted on from before it was cut off)" : "",
        farTooLong && g_play.refuseFar ? "they did not come within hearing range"
        : stuck                        ? "the reason does not clear by itself"
                                       : "longer than 'wait for a quiet moment at most'");
    if (g_play.cut.serial)                              // (0.6.0) said in a cutscene: a line of it was said, so it counts as played
    {
        CutPlayEnd(why);
        return true;
    }
    // The footer is shared by all dialogues, including when another one is selected.
    SetStatus("Dropped '%s': %s - not counted as played", g_play.conv.name.c_str(), why.c_str());
    DropRefused(why);
    ResetPlayback();
    InterlockedExchange(&g_playDirty, 1);
    return true;
}

// The game is done with the line said last, or the dialogue goes on without waiting for it any longer: the next line
// after its own wait (counted while the game plays), or the end of the dialogue. Expects g_lock.
static void LineDone(DWORD now, const char* how)
{
    g_play.following = false;
    g_play.followCut = false;
    g_play.lastEndsAt = now;
    if ((LONG)(g_play.shownUntil - (now + 600)) > 0) g_play.shownUntil = now + 600;
    // the line has been said (the game took it and is done with it, also when it ended early): what it changes, once per
    // moment (0.8.0); then the next line the step program reaches, or the end
    const int said = g_play.step - 1;
    if (said >= 0 && said < (int)g_play.conv.steps.size()) RunLineChanges(g_play.conv, said, g_play.doneDo);
    char lead[400];
    sprintf_s(lead, "line %d (%s): %s", g_play.lastId, g_play.followWho.c_str(), how);
    if (g_play.cutOver && WalkToLine(g_play.conv, g_play.pc, g_play.said, true, nullptr, nullptr, true).line >= 0)
    {
        Log("%s", lead);                         // (0.6.0) the cutscene it was said in is over: the rest is left out
        CutPlayEnd(g_play.cut.words + " was over");
        return;
    }
    GoOn(now, lead, said);
}

// How the game is while a line is followed: in play, standing still (paused, a menu, the map, loading: its world does not
// move on), or its own talk has the floor (its world moves on; also the quiet time after it).
enum { FollowPlay = 0, FollowStands = 1, FollowTalk = 2 };

// Where the game is with the line said last (hold.inc, ReadGameLine), at most every 0.1 s. Expects g_lock.
static void FollowTick(DWORD now, int mode)
{
    if (g_play.followCut) return;                // cut by the game's talk: said again after the hold
    if (g_play.followReadAt && now - g_play.followReadAt < 100) return;
    g_play.followReadAt = now;
    const GameLine gl = ReadGameLine(g_play.lastId);
    char how[300];
    if (gl.state == 1)
    {
        g_play.followGoneAt = 0;
        if (mode == FollowStands && g_play.followSec >= 0 && gl.seconds > g_play.followSec) g_play.unheardSec += gl.seconds - g_play.followSec;
        g_play.followSec = gl.seconds;
        g_play.followLen = gl.length;
        g_play.followSeenAt = now;
        g_play.lastEndsAt = now + (DWORD)(std::max(0.0f, gl.length - gl.seconds) * 1000.0f) + 100;
        g_play.shownUntil = now + 600;
        const DWORD limit = std::max<DWORD>(g_play.followLenMs, (DWORD)(std::max(0.0f, gl.length) * 1000.0f)) + kFollowSlackMs;
        if (mode != FollowStands && g_play.followRunMs > limit)
        {
            sprintf_s(how, "the game still lists it %.1f s after it took it (its own count %.1f of %.1f s); the dialogue goes on without waiting for it any longer",
                      g_play.followRunMs / 1000.0, gl.seconds, gl.length);
            LineDone(now, how);
        }
        return;
    }
    if (gl.state == 0)
    {
        if (!g_play.followGoneAt)
        {
            g_play.followGoneAt = now;           // read once more a moment later before believing it
            if ((LONG)(g_play.shownUntil - (now + 600)) > 0) g_play.shownUntil = now + 600;
            return;
        }
        if (mode == FollowStands) return;        // decided when the hold is over: it may have gone on unheard
        // taken off well before its end: the game cut it (a new line of the same speaker does, image+0x5F4DD0; whether a
        // scene or talk that begins does too is not yet seen in the game). Its count went on between the last look and the
        // first look without it.
        const float left = g_play.followSec >= 0 ? g_play.followLen - g_play.followSec - (float)(g_play.followGoneAt - g_play.followSeenAt) / 1000.0f
                                                 : (float)((LONG)g_play.followLenMs - (LONG)g_play.followRunMs) / 1000.0f;
        const bool early = left >= kCutSec;
        if (early && mode == FollowTalk)
        {
            g_play.followCut = true;
            g_play.cutWhy = g_play.holdWhy;
            Log("line %d (%s): the game took it off %.1f s before its end (%s) - it is said again when the game is quiet", g_play.lastId,
                g_play.followWho.c_str(), left, HoldWords(g_play.holdWhy));
            return;
        }
        if (early && now - g_play.followGoneAt < kCutGraceMs) return;   // a scene that began may not have been seen yet
        if (early)
            sprintf_s(how, "the game took it off %.1f s before its end with no scene or talk beginning (its own count was at %.1f of %.1f s); the dialogue goes on",
                      left, g_play.followSec, g_play.followLen);
        else if (g_play.followSec >= 0)
            sprintf_s(how, "the game is done with it (its own count was at %.1f of %.1f s at the last look; %.1f s of play after it took it)", g_play.followSec,
                      g_play.followLen, g_play.followRunMs / 1000.0);
        else sprintf_s(how, "the game is done with it (%.1f s of play after it took it)", g_play.followRunMs / 1000.0);
        LineDone(now, how);
        return;
    }
    // the list cannot be read right now: go by the recording's length, counted while the game's world runs
    if (!g_play.followByLength)
    {
        g_play.followByLength = true;
        if (g_holdApi.lines)
            Log("line %d (%s): the game's list of lines cannot be read right now; going by the recording's length (%.1f s) for this line", g_play.lastId,
                g_play.followWho.c_str(), g_play.followLenMs / 1000.0);
    }
    if (mode != FollowStands && g_play.followRunMs >= g_play.followLenMs)
    {
        sprintf_s(how, "its recording's length (%.1f s) has passed while the game played (the game's list of lines could not be read)", g_play.followLenMs / 1000.0);
        LineDone(now, how);
    }
}

// The game's own talk took the floor while its world runs, during a dialogue (0.7.8): the dialogue is cut off. The line in
// progress is stopped, and the dialogue waits in g_cut, not counted as played, to be played again from its first line or
// skipped this time (auto.inc CutOffTick decides, once the game is quiet). A last line with under kCutSec left counts as
// said: the dialogue is played through. Expects g_lock.
static void CutOffPlayback(DWORD now, int talk)
{
    const int total = (int)g_play.conv.steps.size();
    // (0.8.0) the last line: no line comes after it, by the step program as it would go now
    if (g_play.following && !g_play.followCut && (LONG)(g_play.lastEndsAt - now) < (LONG)(kCutSec * 1000.0f) &&
        WalkToLine(g_play.conv, g_play.pc, g_play.said, true, nullptr, nullptr).line < 0)
    {
        char how[200];
        sprintf_s(how, "%s began as it was ending (under %.0f s left), so the dialogue counts as played through", CutByWords(talk), kCutSec);
        LineDone(now, how);
        return;
    }
    const int line = std::max(1, std::min(g_play.step + (g_play.following ? 0 : 1), total));
    // the game's talk may have taken the line off already; if it is still there (a talk with someone lets it go on), stop it
    if (g_play.following && g_play.lastId > 0 && !g_play.followCut && ReadGameLine(g_play.lastId).state != 0) PostStopLine(g_play.lastId);
    if (g_watch.id && g_watch.id == g_play.lastId)
    {
        Log("line %d (%s): cut off by %s %.1f s after the game took it (shown in %d of %d checks so far)", g_watch.id, g_watch.who.c_str(), CutByWords(talk),
            (now - g_watch.at) / 1000.0, g_watch.onScreen, g_watch.checks);
        g_watch = LineWatch();
    }
    CutOffWait c;
    c.active = true;
    c.conv = g_play.conv;
    c.pickedBy = g_play.pickedBy;
    c.trigIdx = g_play.trigIdx;
    c.how = g_play.how;
    c.automatic = g_play.automatic;
    c.line = line;
    c.total = total;
    c.talk = talk;
    c.restarts = g_play.restarts;
    c.at = c.lastAt = now;
    c.limitSec = EffectiveSettings().replayCutSec;
    c.doneDo = g_play.doneDo;         // their changes are not made again when it plays again (0.8.0)
    if (g_play.refusing)              // played again, it goes on from what the game's refusals had used (0.7.11)
    {
        c.refuseMs = g_play.refuseMs;
        c.stuckMs = g_play.stuckMs;
        c.farMs = g_play.farMs;
    }
    g_cut = c;
    if (g_play.heard)                 // (0.5.0) what it answered is over by the time the game is quiet again
    {
        ResetPlayback();
        CutOffEnd("it answered something said before " + std::string(CutByWords(talk)) + ", and that moment has passed");
        return;
    }
    Log("dialogue '%s' cut off by %s at line %d of %d - the line in progress is stopped; it plays again from the start once the game is quiet and "
        "the quiet time after the game talked has passed, if the interruption was short and it may still play; else it is skipped this time, "
        "not counted as played", c.conv.name.c_str(), CutByWords(talk), line, total);
    ResetPlayback();
    SetStatus("Cut off by %s at line %d of %d: '%s' plays again from the start once the game is quiet", CutByWords(talk), line, total, c.conv.name.c_str());
    InterlockedExchange(&g_playDirty, 1);
}

// Menu thread, every tick (and the offline checks): pick up the result of a step, hand the next one over.
static void ConvTick()
{
    HoldTick();
    for (int round = 0; round < 2; ++round)
    {
        GameJob* post = nullptr;
        {
            Guard lk(g_lock);
            for (size_t i = 0; i < g_orphanJobs.size(); ++i)
                if (g_orphanJobs[i]->state == JobDone)
                {
                    JobFree(g_orphanJobs[i]);
                    g_orphanJobs.erase(g_orphanJobs.begin() + i--);
                }
            for (GameJob& j : g_gameJobs)        // a stop the game's thread never took
                if (j.autoFree && j.state == JobReady && GetTickCount() - j.postedAt > 5000) JobCancel(&j);
            if (g_stopLineId > 0)
            {
                const int id = g_stopLineId;
                g_stopLineId = 0;
                PostStopLine(id);
            }
            const DWORD now = ConvNow();
            const DWORD dt = g_play.lastTick ? std::min<DWORD>(now - g_play.lastTick, 60000) : 0;
            g_play.lastTick = now;
            // ---- what holds a dialogue (hold.inc): the game standing still (paused, a menu, the map, loading), the game's own
            // talk (a cutscene, a scripted scene or talk, a talk with someone, a quest talk, inspecting, a story line), and,
            // after that talk, the quiet time after the game talked (auto.inc counts it while the game plays)
            const bool stands = g_hold.stands;
            const int talk = g_hold.talk;
            const bool hold = g_hold.holding;
            if (stands && g_watch.id) g_watch.at += dt;   // the checks of what the game shows wait too
            WatchTick(now);
            if (!g_play.active) return;
            // ---- the game's own talk took the floor while its world runs (a cutscene, a scripted scene or talk, a talk with
            // someone, a quest talk, inspecting, a story line): the dialogue is cut off, to be played again from its first
            // line or skipped this time (0.7.8; CutOffPlayback). While the game stands still it is held as before, and cut
            // off only if the game's talk still has the floor when the game runs again.
            // (0.6.0) One said in a cutscene goes on through all that: only the game standing still holds it. Once its cutscene is
            // over the line being said ends by itself and the rest is left out; a first line that cannot be said within 2 s of
            // its moment is not said at all.
            const bool inCut = g_play.cut.serial != 0;
            if (inCut && !g_play.cutOver && g_cutLive != g_play.cut.serial)
            {
                g_play.cutOver = true;
                if (g_play.following || g_play.job)
                    Log("dialogue '%s': %s is over - the line being said ends by itself, the rest is left out", g_play.conv.name.c_str(), g_play.cut.words.c_str());
            }
            if (inCut && !g_play.following && !g_play.job)
            {
                if (g_play.cutOver)
                {
                    CutPlayEnd(g_play.cut.words + " was over");
                    return;
                }
                if (!stands && !g_play.said && (LONG)(CutClock() - g_play.cut.at) > (LONG)kCutLateMs)
                {
                    if (g_play.refusing)
                        CutPlayEnd(std::string(ShownName(g_play.conv.steps[g_play.step].speaker)) + "'s line could not be said at its moment: " + g_play.refuseWhy, PlayRefused);
                    else CutPlayEnd("its moment had passed");
                    return;
                }
            }
            if (talk && !stands && !g_play.job && !inCut)
            {
                CutOffPlayback(now, talk);
                return;
            }
            // Play now can be pressed just after a scripted line releases the floor,
            // before a new playback has seen a hold. Honour the remaining quiet time.
            const bool firstByHand = g_play.how == HowHand && !g_play.said;
            const bool holds = inCut ? stands : hold;
            const bool afterTalk = !inCut && !hold && g_quiet.afterTalkMs > 0 &&
                                   ((g_play.holding && g_play.talkHeld) || (firstByHand && g_quiet.heardGameTalk));
            const bool held = holds || afterTalk;
            // ---- on hold: every wait stands still and nothing is handed over. While the game stands still the line in
            // progress is the game's to hold and go on with (also when the game's talk shows meanwhile: the dialogue is cut off
            // only if that talk still has the floor once the game runs again, above). A talk that was over before the game
            // ran again leaves the quiet time after the game talked (afterTalk), then the dialogue goes on.
            if (held && !g_play.job)
            {
                const int total = (int)g_play.conv.steps.size();
                const int line = std::min(g_play.step + (g_play.following ? 0 : 1), total);
                const int why = holds ? g_hold.why : HoldAfterTalk;
                if (!g_play.holding)
                {
                    g_play.holding = true;
                    g_play.holdWhy = why;
                    g_play.holdSince = now;
                    Log("dialogue '%s': on hold at line %d of %d - %s; it goes on when the game %s", g_play.conv.name.c_str(), line, total, HoldWords(why),
                        HoldIsTalk(why) ? "is quiet again and the quiet time after the game talked has passed" : "does");
                    InterlockedExchange(&g_playDirty, 1);
                }
                else if (why != g_play.holdWhy)
                {
                    Log("dialogue '%s': still on hold at line %d of %d - now %s (was %s)", g_play.conv.name.c_str(), line, total, HoldWords(why),
                        HoldWords(g_play.holdWhy));
                    g_play.holdWhy = why;
                    InterlockedExchange(&g_playDirty, 1);
                }
                if (talk && !inCut) g_play.talkHeld = true;
                g_play.dueAt += dt;
                if (g_play.refusedSince) g_play.refusedSince += dt;
                if (stands && g_play.lastEndsAt) g_play.lastEndsAt += dt;
                if (g_play.following)
                {
                    if (!stands) g_play.followRunMs += dt;
                    FollowTick(now, stands ? FollowStands : FollowTalk);
                    if (!g_play.active) return;  // its last line ended meanwhile: the dialogue is over
                }
                if (now - g_play.holdSince > kHoldPatienceMs)
                {
                    char why2[200];
                    sprintf_s(why2, "the game held for %lu minutes in a row (%s)", kHoldPatienceMs / 60000, HoldWords(g_play.holdWhy));
                    Log("dialogue '%s': stopped - %s", g_play.conv.name.c_str(), why2);
                    if (g_play.following && !g_play.followCut && g_play.lastId > 0) PostStopLine(g_play.lastId);
                    NoteOutcome(PlayStopped, why2);
                    ResetPlayback();
                    SetStatus("Stopped: %s", why2);
                    InterlockedExchange(&g_playDirty, 1);
                    return;
                }
                const int lineNow = std::min(g_play.step + (g_play.following ? 0 : 1), total);
                if (stands)
                    SetStatus("On hold: %s - '%s' goes on when the game does (line %d of %d)", HoldWords(why), g_play.conv.name.c_str(), lineNow, total);
                else if (hold)
                    SetStatus("On hold: %s - '%s' goes on when the game is quiet again (line %d of %d)", HoldWords(why), g_play.conv.name.c_str(), lineNow, total);
                else
                    SetStatus("On hold: quiet time after the game talked, %lu s left - '%s' goes on then (line %d of %d)", (g_quiet.afterTalkMs + 999) / 1000,
                              g_play.conv.name.c_str(), lineNow, total);
                return;
            }
            if (g_play.holding && !held)
            {
                // A scripted line may be queued behind a paused map. Allow two 250 ms
                // situation readings before the first manual line, without adding to
                // an author's longer wait or slowing lines already in progress.
                if (firstByHand && !HoldIsTalk(g_play.holdWhy) && (LONG)(g_play.dueAt - now) < 500)
                    g_play.dueAt = now + 500;
                g_play.holding = false;
                g_play.talkHeld = false;
                Log("dialogue '%s': going on after %.1f s on hold (%s)", g_play.conv.name.c_str(), (now - g_play.holdSince) / 1000.0, HoldWords(g_play.holdWhy));
                SetStatus("Playing: %s (line %d of %d)", g_play.conv.name.c_str(), std::max(1, g_play.step), (int)g_play.conv.steps.size());
                if (g_play.following && g_play.followCut)
                {
                    // the game's talk cut the line short when it began: say it again, once
                    if (g_play.resaidStep != g_play.step - 1)
                    {
                        Log("line %d (%s) was cut short by the game's own talk (%s), so it was not heard to its end; saying it again", g_play.lastId,
                            g_play.followWho.c_str(), HoldWords(g_play.cutWhy));
                        g_play.following = false;
                        g_play.followCut = false;
                        --g_play.step;
                        g_play.resaidStep = g_play.step;
                        g_play.dueAt = now + 300;
                    }
                    else LineDone(now, "it was cut short again (it had been said again once already); the dialogue goes on without it");
                }
                // the game ran on behind a menu and went on with the line unheard: say it again, once
                else if (g_play.following && g_play.unheardSec >= kUnheardSec && g_play.resaidStep != g_play.step - 1 && !inCut)
                {
                    Log("line %d (%s) went on for %.1f s of %.1f s while Crimson Dialogue held (%s), so it was not heard; saying it again", g_play.lastId,
                        g_play.followWho.c_str(), g_play.unheardSec, g_play.followLen, HoldWords(g_play.holdWhy));
                    if (ReadGameLine(g_play.lastId).state != 0) PostStopLine(g_play.lastId);
                    g_play.following = false;
                    --g_play.step;
                    g_play.resaidStep = g_play.step;
                    g_play.dueAt = now + 300;
                }
                InterlockedExchange(&g_playDirty, 1);
                if (!g_play.active) return;
            }
            // the game refusing the line: how long, on the time the game plays (0.7.11)
            if (!held && RefusalTick(dt)) return;
            if (!held && g_play.following)
            {
                g_play.followRunMs += dt;
                FollowTick(now, FollowPlay);
                if (!g_play.active) return;
                if (g_play.following) return;    // the game is not done with the line yet
            }
            if (g_play.job)
            {
                GameJob* j = g_play.job;
                if (j->state == JobDone)
                {
                    g_play.job = nullptr;
                    ApplyStepResult(j);
                    JobFree(j);
                    MarkDirty();
                    if (!g_play.active) return;
                }
                else
                {
                    if (j->state == JobReady && now - g_play.handedAt > kHandoverPatienceMs && JobCancel(j))
                    {
                        g_play.job = nullptr;
                        NoteOutcome(PlayFailed, "the game did not respond in time");
                        ResetPlayback();
                        SetStatus("Stopped: the game did not respond in time");
                        Log("conversation: the game's thread did not take the step within %lu ms - stopped", kHandoverPatienceMs);
                        InterlockedExchange(&g_playDirty, 1);
                        MarkDirty();
                    }
                    return;
                }
            }
            if (g_play.following || held) return;    // a line was just taken: the game says it first (FollowTick)
            if ((LONG)(now - g_play.dueAt) < 0) return;
            // an automatic conversation the game refused waits while someone nearby is talking (the game's own talk holds: see
            // above); from 0.7.11 within "wait for a quiet moment at most" (RefusalTick)
            if (g_play.refusing && g_play.automatic && g_quiet.talking && !g_play.heard && !inCut)
            {
                g_play.dueAt = now + 500;
                SetStatus("Waiting: %s (%lu s of at most %d s)", g_quiet.why, g_play.refuseMs / 1000, EffectiveSettings().waitSec);
                return;
            }
            const ConvStep& step = g_play.conv.steps[g_play.step];
            const Speaker* sp = FindSpeakerFor(step.speaker);
            if (!sp && step.cond >= 0)
            {
                // (0.8.0) a line that plays only if: skipped when its speaker is gone, never a stop
                SkipDueLine(now, std::string(ShownName(step.speaker)) + " is not here any more");
                MarkDirty();
                return;
            }
            g_play.handed = true;
            g_play.handedAt = now;
            if (!sp)
            {
                GameJob none;
                none.result = kLineNotSent;
                sprintf_s(none.why, "%s is not here any more", ShownName(step.speaker));
                ApplyStepResult(&none);
                MarkDirty();
                return;
            }
            // (0.7.11) a speaker farther from the character you play than a line can be heard (from 0.7.12 CDBanter's own
            // range, the setting): the line is not sent (the game would refuse it); it counts as a refusal with that reason,
            // tried again a moment later
            float away = 0, range = 0;
            if (SpeakerTooFar(sp->actor, &away, &range))
            {
                GameJob none;
                none.result = kLineRefused;
                none.notSent = true;
                none.awayM = away;
                none.rangeM = range;
                const std::string upTo = HeardUpTo(range);
                if (away < 0) sprintf_s(none.why, "where %s is cannot be read (%s)", ShownName(step.speaker), upTo.c_str());
                else sprintf_s(none.why, "%s is too far away to be heard (%.0f m; %s)", ShownName(step.speaker), away, upTo.c_str());
                ApplyStepResult(&none);
                MarkDirty();
                return;
            }
            GameJob* j = JobAlloc(JobSayLine);
            if (!j) return;                      // every slot busy: try again next tick
            j->key = sp->key;
            j->actor = sp->actor;
            strcpy_s(j->who, ShownName(step.speaker));
            strncpy_s(j->voice, step.voice.c_str(), _TRUNCATE);
            strncpy_s(j->lineKey, step.lineKey.c_str(), _TRUNCATE);
            strncpy_s(j->text, step.Caption(g_captionChoice).c_str(), _TRUNCATE);
            j->durMs = step.durMs;
            j->format = (uint32_t)step.format;
            j->how.inCutscene = inCut;
            j->how.thought = step.thought;
            g_play.job = j;
            post = j;
        }
        JobPost(post);
        if (post->state != JobDone) return;      // the game's thread takes it; the result is picked up on a later tick
    }
}

// Expects g_lock. What the menu shows next to a conversation.
static void ConvRowState(const Conversation& c, char* out, size_t n, bool* warn)
{
    *warn = false;
    out[0] = 0;
    if (g_play.active && g_play.conv.id == c.id)
    {
        sprintf_s(out, n, "playing %d of %d", std::min(g_play.step + 1, (int)c.steps.size()), (int)c.steps.size());
        return;
    }
    if (g_cut.active && g_cut.conv.id == c.id)
    {
        sprintf_s(out, n, "cut off at %d of %d", g_cut.line, g_cut.total);
        return;
    }
    const std::string missing = MissingFor(c);
    if (c.steps.empty()) strcpy_s(out, n, "no lines yet");
    else if (!missing.empty())
    {
        sprintf_s(out, n, "needs %s", missing.c_str());
        *warn = true;
    }
}
