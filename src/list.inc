// The Conversations list of the menu: which conversations and rotations show (the filter), and the
// lines shown under one whose details are open: how it starts, every condition with what the game
// says right now, how often it may play, what it is doing now, its lines, its latest plays.
// Included by ui.inc. Everything here expects g_lock to be held.
//
// What "right now" means comes from the background thread (LiveEntry, auto.inc), which works it out
// with the same checks the automatic player uses. Nothing here reads the game.

enum { LEntry = 0, LHeader, LText, LCond, LPlay, LButtons, LDebug };
enum { BtnPlay = 0, BtnTest, BtnSwitch };

struct ConvLine
{
    int kind = LEntry;
    std::string id;              // the conversation or rotation this line belongs to
    bool rotation = false;
    int entry = -1;              // an entry row: its place in g_convs, or g_convs.size() + its place in g_rotations
    bool filled = false;         // an entry row: a, b, c and tone are worked out (only done for the rows on screen)
    int sub = -1;                // -1: the entry's own row; else which line of its details
    bool open = false;           // an entry row: its details are shown
    bool enabled = true;         // an entry: on (in the web tool and not switched off by the player)
    bool playing = false;
    int mark = 0;                // 1 holds, 2 does not, 3 cannot be read
    int tone = 0;                // 0 normal, 1 dim, 2 warning, 3 gold, 4 good
    std::string a, b, c;         // entry: name, about, state; condition: question, answer; play: time, outcome, reason
    std::vector<int> actions;    // a row of buttons
};

static std::vector<ConvLine> g_lines;     // the Conversations list as last built; guarded by g_lock

static const char* const kShowNames[] = {"All", "Switched on", "Switched off", "Waiting now", "Could play now"};
static const int kShowCount = 5;

static std::string Lower(const std::string& s)
{
    std::string out = s;
    for (char& ch : out)
        if (ch >= 'A' && ch <= 'Z') ch = (char)(ch - 'A' + 'a');
    return out;
}

static bool EntryOn(const Conversation& c)
{
    return c.enabled && !IsDisabledByPlayer(c.id);
}

static bool EntryWaiting(const Conversation& c)
{
    for (const Waiting& w : g_dirView.waiting)
        if (w.id == c.id || (c.isRotation && w.rotation == c.id)) return true;
    return false;
}

static bool EntryCould(const Conversation& c)
{
    const LiveEntry* live = LiveOf(c.id);
    return live && live->could;
}

static bool EntryInPack(const Conversation& c, const std::string& pack)
{
    if (!c.isRotation) return c.pack == pack;
    return HasId(c.memberPacks, pack);
}

// The kinds of start and the packs the list has, for the quick choices.
static void TriggerKindsInUse(std::vector<int>& out)
{
    out.clear();
    for (int t = 0; t < TrigCount; ++t)
    {
        bool used = false;
        for (const Conversation& c : g_convs) used = used || HasTriggerKind(c, t) || (t == TrigRotation && c.alsoBackup);
        for (const Conversation& c : g_rotations) used = used || HasTriggerKind(c, t);
        if (used) out.push_back(t);
    }
}

static void PacksInUse(std::vector<std::string>& out)
{
    out.clear();
    for (const Conversation& c : g_convs)
        if (!HasId(out, c.pack)) out.push_back(c.pack);
    std::sort(out.begin(), out.end());
}

static std::string ShowChipText()
{
    return std::string("Show: ") + kShowNames[g_cf.show];
}

static std::string StartChipText()
{
    return std::string("Start: ") + (g_cf.trig < 0 ? "any" : kTrigPlain[g_cf.trig]);
}

static std::string PackChipText()
{
    return "Pack: " + (g_cf.pack.empty() ? std::string("any") : g_cf.pack);
}

static int RotationSize(const std::string& id)
{
    for (const Conversation& r : g_rotations)
        if (r.id == id) return r.memberCount;
    return 0;
}

static const Conversation* RotationOf(const Conversation& c)
{
    for (const Conversation& r : g_rotations)
        if (r.id == c.rotation) return &r;
    return nullptr;
}

static std::string LowerFirst(std::string s)
{
    if (!s.empty() && s[0] >= 'A' && s[0] <= 'Z') s[0] = (char)(s[0] - 'A' + 'a');
    return s;
}

static std::string Plural(int n, const char* one, const char* many);

// ---- how a conversation starts, in plain words ------------------------------------------------------
static std::string StartWordsOfTrigger(const Conversation& c, const Trigger& r)
{
    std::vector<std::string> names;
    char buf[160];
    switch (r.trig)
    {
    case TrigManual: return "Only by hand: from this menu (Space) or from the web tool";
    case TrigEnterRegion: case TrigLeaveRegion:
        for (uint32_t k : r.regions) names.push_back(RegionLabel(k));
        return std::string(r.trig == TrigEnterRegion ? "When you come into " : "When you leave ") + (names.empty() ? "a place (none chosen)" : JoinWords(names, " or "));
    case TrigNearPoint:
        sprintf_s(buf, "When you come within %.0f metres of the spot %.0f, %.0f", r.radius, r.x, r.z);
        return buf;
    case TrigCombatStart: return "When a fight starts";
    case TrigCombatEnd: return "When a fight is over (no fighting for the time set in Settings)";
    case TrigInCombat:
        sprintf_s(buf, "Again and again during a fight, every %d to %d seconds", r.minSec, r.maxSec);
        return buf;
    case TrigKnowledge:
        for (uint32_t k : r.knowledge) names.push_back(StoryLabel(2, k));
        return "When you learn " + (names.empty() ? std::string("anything new") : JoinWords(names, " or "));
    case TrigQuestStarted: case TrigQuestCompleted:
        for (uint32_t k : r.quests) names.push_back("quest " + StoryLabel(0, k));
        for (uint32_t k : r.missions) names.push_back("quest step " + StoryLabel(1, k));
        return std::string(r.trig == TrigQuestStarted ? "When one of these starts: " : "When one of these is done: ") + (names.empty() ? "(none chosen)" : JoinWords(names, " or ")) +
               (r.trig == TrigQuestCompleted ? " (it plays right after, ahead of the usual gap)" : "");
    case TrigJoined: case TrigLeft:
        return std::string(r.trig == TrigJoined ? "When " : "When ") + (r.whoMask ? CastList(r.whoMask, " or ") : std::string("anyone of the three")) +
               (r.trig == TrigJoined ? " joins you" : " leaves you");
    case TrigBountyPickup: return "When you pick up a named outlaw";
    case TrigBountyLoad: return "When you load a named outlaw onto your mount";
    case TrigLineHeard:
    {
        std::string t = r.heardLabel;
        if (t.empty())
        {
            const size_t what = r.heardLines.size() + r.heardKinds.size(), who = r.heardVoices.size() + r.heardChars.size();
            t = what ? Plural((int)what, "chosen line or kind of remark", "chosen lines or kinds of remark") : std::string("anything");
            t += who ? ", said by " + Plural((int)who, "chosen voice or character", "chosen voices or characters") : std::string(", said by anyone");
        }
        return "When someone says: " + t + " (within " + std::to_string(r.heardMaxM) + " m)" + (r.stopLine ? " - it takes the place of what they said" : " - right after they said it");
    }
    case TrigInspect: return "When you start inspecting something";
    case TrigInteraction:
        if (r.interaction == "pet_horse") return "When you pet a horse";
        if (r.interaction == "pet_dog") return "When you pet a dog";
        return "When you pet a horse or dog";
    case TrigIdle:
        sprintf_s(buf, "After %d minutes with no talk and no fight", r.minSec / 60);
        return buf;
    case TrigInterval:
        if (r.minSec == r.maxSec) sprintf_s(buf, "Every %d minutes", r.minSec / 60);
        else sprintf_s(buf, "Every %d to %d minutes, at random", r.minSec / 60, r.maxSec / 60);
        return buf;
    case TrigEnterArea: case TrigLeaveArea:
        for (const std::string& id : r.areas) names.push_back(AreaLabel(g_areas, id));
        return std::string(r.trig == TrigEnterArea ? "When you walk into the drawn area " : "When you leave the drawn area ") + JoinWords(names, " or ");
    case TrigRotation:
    {
        const Conversation* rot = RotationOf(c);
        if (!rot) return "When its rotation picks it - but that rotation is not in the file";
        return "When its rotation '" + rot->name + "' picks it";
    }
    case TrigWeather:
        return r.trigWeather ? "When the weather turns to " + KindNames(r.trigWeather, " or ") + " (once it has held for 5 seconds)"
                             : std::string("When the weather changes (once the change has held for 5 seconds)");
    case TrigDayPhase:
        if (!r.trigPhases) return "When a new part of the day begins (dawn 04:00, day 07:00, dusk 18:00, night 21:00 on the game's clock)";
        {
            std::string when;
            for (int i = 0; i < kDayPhaseCount; ++i)
                if (r.trigPhases & (1u << i)) when += (when.empty() ? "" : ", ") + std::string(kDayPhases[i].shown) + " " + ClockText(kDayPhases[i].from);
            return "When " + PhaseNames(r.trigPhases, " or ") + " begins (on the game's clock: " + when + ")";
        }
    case TrigTemperature:
        return r.trigTemps ? "When the body temperature reaches " + TempNames(r.trigTemps, " or ") + " (once it has held for 5 seconds)"
                           : std::string("When the body temperature changes (once the change has held for 5 seconds)");
    case TrigVisione:
    {
        std::string t = r.memories.empty() ? "After watching any Visione memory" : "After watching the Visione memory " + VisioneNames(r.memories, " or ");
        if (r.toTheEnd) t += ", only if watched to the end";
        return t + " (it plays right after, ahead of the usual gap)";
    }
    case TrigCutscene:
        for (size_t i = 0; i < r.cutscenes.size() && i < 6; ++i) names.push_back(CutShown(r.cutscenes[i]));
        if (r.cutscenes.size() > 6) names.push_back(std::to_string(r.cutscenes.size() - 6) + " more");
        return "After " + (names.empty() ? std::string(r.cutsAsked ? "a cutscene Crimson Dialogue does not know" : "any cutscene of the story") : JoinWords(names, " or ")) +
               " (it plays right after, ahead of the usual gap)";
    case TrigInCutscene:
        for (size_t i = 0; i < r.cutscenes.size() && i < 6; ++i) names.push_back(CutShown(r.cutscenes[i]));
        if (r.cutscenes.size() > 6) names.push_back(std::to_string(r.cutscenes.size() - 6) + " more");
        if (names.empty()) return "During a cutscene - but none Crimson Dialogue knows is chosen, so it never starts";
        return "During " + JoinWords(names, " or ") + ", " + CutWhenWords(r) + " (said while the cutscene plays)";
    default: return kTrigPlain[r.trig];
    }
}

static std::string StartWordsOfRule(const Conversation& c)
{
    return StartWordsOfTrigger(c, c.rule);
}

static std::string StartWordsForRole(const Conversation& c, const Trigger& tr, int role)
{
    const Conversation* rot = RotationOf(c);
    if (role == RoleBackup)
    {
        if (tr.trig != TrigRotation) return StartWordsOfTrigger(c, tr);
        if (!rot) return "When its rotation picks it - but that rotation is not in the file";
        return "When its rotation '" + rot->name + "' picks it (a backup)";
    }
    const std::string base = StartWordsOfTrigger(c, tr), name = rot ? "'" + rot->name + "'" : std::string("(not in the file)");
    const std::string roleText = role == RoleParticular ? " - ahead of the rotation " + name + ", whose other dialogues are the backup"
                                                        : " (listed in the rotation " + name + ", whose conditions and switch also apply)";
    const std::string tail = " (it plays right after, ahead of the usual gap)";
    if (base.size() > tail.size() && base.compare(base.size() - tail.size(), tail.size(), tail) == 0)
        return base.substr(0, base.size() - tail.size()) + roleText + tail;
    return base + roleText;
}

// (0.9.0, CONTRACT.md 6l; 0.9.2, CONTRACT.md 6n) Plain words for a conversation's start(s), including rotation roles.
static std::string StartWords(const Conversation& c)
{
    const int n = TriggerCount(c);
    if (n <= 1 && !c.alsoBackup)
    {
        if (c.isRotation || c.rotation.empty()) return StartWordsOfRule(c);
        return StartWordsForRole(c, c.rule, c.role);
    }
    std::string out;
    for (int ti = 0; ti < n; ++ti)
    {
        const Trigger& tr = TriggerAt(c, ti);
        const std::string part = (c.isRotation || c.rotation.empty()) ? StartWordsOfTrigger(c, tr) : StartWordsForRole(c, tr, TriggerRoleAt(c, ti));
        out += ti ? "; or " + LowerFirst(part) : part;
    }
    if (c.alsoBackup)
    {
        const Conversation* rot = RotationOf(c);
        const std::string part = rot ? "when its rotation '" + rot->name + "' picks it (a backup)" : std::string("when its rotation picks it (a backup)");
        out += out.empty() ? part : "; or " + part;
    }
    return out;
}

static std::string Plural(int n, const char* one, const char* many)
{
    return std::to_string(n) + " " + (n == 1 ? one : many);
}

// ---- the list ---------------------------------------------------------------------------------------
static const Conversation* EntryOf(const ConvLine& l)
{
    if (l.entry < 0) return nullptr;
    if (l.entry < (int)g_convs.size()) return &g_convs[l.entry];
    const size_t r = (size_t)l.entry - g_convs.size();
    return r < g_rotations.size() ? &g_rotations[r] : nullptr;
}

// What an entry row says: its name, what it is about, and its state right now.
static void FillEntryText(ConvLine& l)
{
    const Conversation* pc = EntryOf(l);
    if (!pc || l.filled) return;
    const Conversation& c = *pc;
    l.filled = true;
    l.enabled = EntryOn(c);
    l.playing = g_play.active && (g_play.conv.id == c.id || (c.isRotation && g_play.conv.rotation == c.id));
    l.a = c.isRotation ? "Rotation: " + c.name : c.name;
    if (c.isRotation) l.b = std::string(kTrigPlain[c.rule.trig]) + " - " + Plural(RotationSize(c.id), "dialogue", "dialogues");
    else
    {
        const Conversation* rot = c.rotation.empty() ? nullptr : RotationOf(c);
        const int extra = (TriggerCount(c) - 1) + (c.alsoBackup ? 1 : 0);
        const std::string plus = extra > 0 ? " (+" + std::to_string(extra) + " more)" : std::string();
        if (c.rule.trig == TrigRotation) l.b = rot ? "in rotation " + rot->name : kTrigPlain[c.rule.trig];
        else if (rot && c.role != RoleBackup)   // (0.9.0) its own start, then its rotation
            l.b = std::string(kTrigPlain[c.rule.trig]) + plus + (c.role == RoleParticular ? ", ahead of rotation " : ", in rotation ") + rot->name;
        else l.b = std::string(kTrigPlain[c.rule.trig]) + plus;
        l.b += " - " + Plural((int)c.steps.size(), "line", "lines");
        for (size_t k = 0; k < c.need.size(); ++k) l.b += std::string(k ? ", " : " - ") + ShownName(c.need[k]);
    }
    char state[200] = "";
    bool warn = false;
    int tone = 1;
    if (!c.isRotation) ConvRowState(c, state, sizeof(state), &warn);
    if (state[0]) tone = l.playing ? 3 : warn ? 2 : 1;
    else if (c.isRotation && l.playing) { sprintf_s(state, "its dialogue '%s' is playing", g_play.conv.name.c_str()); tone = 3; }
    else ConvRowAuto(c, state, sizeof(state), &warn, &tone);
    l.c = state;
    l.tone = tone;
}

static void AddEntryLine(const Conversation& c, int entry, std::vector<ConvLine>& out)
{
    ConvLine l;
    l.kind = LEntry;
    l.id = c.id;
    l.rotation = c.isRotation;
    l.entry = entry;
    l.open = !g_openIds.empty() && HasId(g_openIds, c.id);
    out.push_back(std::move(l));
    if (out.back().open) FillEntryText(out.back());
}

static void AddDetails(const Conversation& c, std::vector<ConvLine>& out);

static void BuildConvLines(std::vector<ConvLine>& out)
{
    out.clear();
    const std::string needle = Lower(g_cf.text);
    auto consider = [&](const Conversation& c, int entry) {
        if (!needle.empty() && c.nameLower.find(needle) == std::string::npos) return;
        switch (g_cf.show)
        {
        case 1: if (!EntryOn(c)) return; break;
        case 2: if (EntryOn(c)) return; break;
        case 3: if (!EntryWaiting(c)) return; break;
        case 4: if (!EntryCould(c)) return; break;
        }
        if (g_cf.trig >= 0 && !HasTriggerKind(c, g_cf.trig) && !(g_cf.trig == TrigRotation && c.alsoBackup)) return;
        if (!g_cf.pack.empty() && !EntryInPack(c, g_cf.pack)) return;
        AddEntryLine(c, entry, out);
        if (out.back().open) AddDetails(c, out);
    };
    out.reserve(g_convs.size() + g_rotations.size());
    for (size_t i = 0; i < g_convs.size(); ++i) consider(g_convs[i], (int)i);
    for (size_t i = 0; i < g_rotations.size(); ++i) consider(g_rotations[i], (int)(g_convs.size() + i));
}

// How many conversations and rotations there are, and how many show.
static void ConvCounts(int* shown, int* all)
{
    *all = (int)(g_convs.size() + g_rotations.size());
    *shown = 0;
    for (const ConvLine& l : g_lines) *shown += l.kind == LEntry;
}

// ---- the details --------------------------------------------------------------------------------------
static void AddDetails(const Conversation& c, std::vector<ConvLine>& out)
{
    const LiveEntry* live = LiveOf(c.id);
    const AutoSettings set = EffectiveSettings();
    int sub = 0;
    auto add = [&](int kind, const std::string& a, const std::string& b = "", int mark = 0, int tone = 0) -> ConvLine& {
        ConvLine l;
        l.kind = kind;
        l.id = c.id;
        l.rotation = c.isRotation;
        l.sub = sub++;
        l.a = a;
        l.b = b;
        l.mark = mark;
        l.tone = tone;
        out.push_back(std::move(l));
        return out.back();
    };
    auto cond = [&](bool ok, const std::string& text, const std::string& value) { add(LCond, text, value, ok ? 1 : 2, ok ? 0 : 2); };
    const bool automatic = c.isRotation || (c.rule.trig != TrigManual && c.rule.trig != TrigRotation);
    const bool playing = g_play.active && (g_play.conv.id == c.id || (c.isRotation && g_play.conv.rotation == c.id));

    // ---- buttons
    {
        ConvLine& b = add(LButtons, "");
        if (!c.isRotation) b.actions.push_back(BtnPlay);
        b.actions.push_back(BtnTest);
        b.actions.push_back(BtnSwitch);
        b.playing = playing;
        b.enabled = !IsDisabledByPlayer(c.id);
    }

    // ---- right now
    add(LHeader, "Right now");
    const Waiting* waiting = nullptr;
    for (const Waiting& w : g_dirView.waiting)
        if (w.id == c.id || (c.isRotation && w.rotation == c.id)) waiting = &w;
    if (playing && PlayTrying())
        add(LText, (c.isRotation ? "Its dialogue '" + g_play.conv.name + "' is trying to start: " : std::string("Trying to start: ")) + TryingWords(),
            "dropped, not counted as played, if the game keeps refusing", 0, 2);
    else if (playing)
    {
        char buf[200];
        const int total = (int)g_play.conv.steps.size();
        const int line = std::min(g_play.step + (g_play.following ? 0 : 1), total);
        if (c.isRotation) sprintf_s(buf, "Its dialogue '%s' is playing (line %d of %d)", g_play.conv.name.c_str(), line, total);
        else sprintf_s(buf, "Playing line %d of %d (%s)", line, total, kHowWords[g_play.how]);
        add(LText, buf, "", 0, 3);
        // (0.8.0) the latest turn of its lines and branches: the branch taken, a line skipped and why
        if (!g_play.lastTurn.empty()) add(LText, "Latest turn: " + g_play.lastTurn, "", 0, 3);
    }
    if (waiting && waiting->event == EventInCutscene)
        add(LText, (c.isRotation ? "It picked '" + waiting->name + "' for its moment in " : std::string("Its moment came in ")) + waiting->eventWhat + "; it is said there or not at all",
            waiting->blockedBy[0] ? std::string("held back: ") + waiting->blockedBy : "about to start", 0, 3);
    else if (waiting && waiting->event)
    {
        // a reaction to an event (0.7.11): no gap, no quiet time - it starts once the player is back in the game
        const std::string text = c.isRotation ? "It picked '" + waiting->name + "' as a reaction to " + waiting->eventWhat
                                              : "Its moment came, as a reaction to " + waiting->eventWhat;
        const bool shownBlock = waiting->blockedBy[0] && strcmp(waiting->blockedBy, kSettleWords);
        add(LText, text + "; it starts as soon as you're back in the game, ahead of the usual gap",
            shownBlock ? std::string("held back: ") + waiting->blockedBy : "about to start", 0, 3);
    }
    else if (waiting)
    {
        const int secs = (int)((PlayClockNow() - waiting->firedAt) / 1000);   // the automatic player's clock (stands while the game holds)
        std::string text = c.isRotation ? "It picked '" + waiting->name + "', which is waiting for a quiet moment" : "Its moment came; it is waiting for a quiet moment";
        add(LText, text + " (" + std::to_string(secs) + " s of at most " + std::to_string(set.waitSec) + " s)", waiting->blockedBy[0] ? std::string("held back: ") + waiting->blockedBy : "about to start", 0, 3);
    }
    if (!live) add(LText, "Checking...", "", 0, 1);
    else
    {
        if (automatic)
            cond(live->could, c.isRotation ? "If its moment came now, one of its dialogues would start" : "If its moment came now, it would start",
                 live->could ? "yes (then chance, and a quiet moment)" : "no - " + live->why);
        else cond(live->could, "It can be played now", live->could ? "yes" : "no - " + live->why);
        if (live->nextInSec >= 0) add(LText, "Its next moment comes in about " + Countdown((DWORD)live->nextInSec * 1000), "", 0, 0);
    }
    if (automatic && !set.autoPlay) cond(false, "Automatic dialogues are on", "no - switched off in Settings");

    // ---- how it starts
    add(LHeader, "How it starts");
    add(LText, StartWords(c));
    if (automatic)
    {
        cond(c.enabled, "Switched on in the web tool", c.enabled ? "yes" : "no");
        cond(!IsDisabledByPlayer(c.id), "Not switched off by you (Delete)", IsDisabledByPlayer(c.id) ? "no - switched off" : "yes");
        if (c.isRotation) cond(!(g_player.disabledTrig & (1u << TrigRotation)), "Rotations are on in Settings", (g_player.disabledTrig & (1u << TrigRotation)) ? "no" : "yes");
        uint32_t seenTrig = 0;
        for (int ti = 0; ti < TriggerCount(c); ++ti)
        {
            const int trig = TriggerAt(c, ti).trig;
            if (trig == TrigManual || trig == TrigRotation || (seenTrig & (1u << trig))) continue;
            seenTrig |= 1u << trig;
            cond(!(g_player.disabledTrig & (1u << trig)), std::string("'Start ") + kTrigPlain[trig] + "' is on in Settings", (g_player.disabledTrig & (1u << trig)) ? "no" : "yes");
            cond(TriggerAvailable(trig),
                 TriggerCount(c) > 1 ? std::string("'Start ") + kTrigPlain[trig] + "' can be recognised in this game version"
                                     : std::string("This kind of start can be recognised in this game version"),
                 TriggerAvailable(trig) ? "yes" : "no");
        }
        if (KeepsOwnStart(c))
        {
            // (0.9.0, CONTRACT.md 6l) its rotation's switches count; the rotation's own start, chance and wait do not
            const Conversation* rot = RotationOf(c);
            cond(rot && rot->enabled, "Its rotation is switched on in the web tool", !rot ? "no - the rotation is not in the file" : rot->enabled ? "yes" : "no");
            cond(rot && !IsDisabledByPlayer(rot->id), "Its rotation is not switched off by you", rot && IsDisabledByPlayer(rot->id) ? "no - switched off" : rot ? "yes" : "no");
            if (c.alsoBackup)
                add(LText, "For its own start(s), its rotation's chance and wait between plays do not apply; it also takes turns as a backup when its rotation picks it", "", 0, 1);
            else
                add(LText, "Its rotation's own start, chance and wait between plays do not apply to it, nor 'Start when its rotation picks it' in Settings", "", 0, 1);
            if (rot) add(LText, "The rotation: " + StartWords(*rot), "", 0, 1);
        }
    }
    else if (c.rule.trig == TrigRotation)
    {
        const Conversation* rot = RotationOf(c);
        cond(c.enabled, "Switched on in the web tool", c.enabled ? "yes" : "no");
        cond(!IsDisabledByPlayer(c.id), "Not switched off by you (Delete)", IsDisabledByPlayer(c.id) ? "no - switched off" : "yes");
        if (rot) add(LText, "The rotation: " + StartWords(*rot), "", 0, 1);
    }

    // ---- conditions
    add(LHeader, c.isRotation ? "Conditions (checked once for the rotation when its moment comes)" : "Conditions (checked when its moment comes, and again right before the first line)");
    if (!live || !live->open) add(LText, "Checking...", "", 0, 1);
    else if (live->items.empty()) add(LText, c.isRotation ? "None" : "None besides who speaks", "", 0, 1);
    else
        for (const CondItem& it : live->items) add(LCond, it.text, it.value, it.mark, it.mark == 1 ? 0 : 2);

    // ---- how often
    add(LHeader, "How often");
    if (automatic)
    {
        const int chance = c.rule.chance * set.chanceScale / 100;
        char buf[160];
        if (set.chanceScale == 100) sprintf_s(buf, "Chance: %d %% each time its moment comes", c.rule.chance);
        else sprintf_s(buf, "Chance: %d %%, with your setting of %d %%: %d %%", c.rule.chance, set.chanceScale, std::min(100, chance));
        add(LText, buf);
    }
    if (c.isRotation)
    {
        add(LText, c.order == OrderShuffle ? "Order: shuffled - every dialogue has a turn before any has a second one"
                   : c.order == OrderRandom ? "Order: at random among those that have not had their turn this round"
                                            : "Order: in the order they are listed");
        add(LText, std::string("By rounds: a dialogue that has had its turn waits until every one that ") +
                       (c.ifCannot == IfCannotWait ? "it can land on" : "can play") + " has had theirs; among the others the highest priority goes first");
        // (0.9.1, CONTRACT.md 6m) what it does when the one it lands on cannot play
        if (c.ifCannot == IfCannotWait)
            add(LText, "If the one it lands on cannot play: nothing plays until its next moment",
                "it lands on any of its dialogues that could still play some day (not one switched off, played as often as it may, or without lines); "
                "if that one cannot play right now (its wait, its conditions, someone missing, its own chance), its turn is used",
                0, 1);
        else
            add(LText, "If the one it lands on cannot play: it picks another right away", "only the dialogues that can play right now take part in the pick", 0, 1);
        // (0.9.0, CONTRACT.md 6l) its dialogues that keep their own start
        int first = 0, own = 0;
        for (const Conversation& mc : g_convs)
            if (mc.rotation == c.id)
            {
                bool hasPart = false, hasOwn = false;
                for (int ti = 0; ti < TriggerCount(mc); ++ti)
                {
                    const int ro = TriggerRoleAt(mc, ti);
                    if (ro == RoleParticular) hasPart = true;
                    else if (ro == RoleOwn) hasOwn = true;
                }
                first += hasPart;
                own += hasOwn;
            }
        if (first)
            add(LText, Plural(first, "of its dialogues is", "of its dialogues are") + " made for a particular moment of this rotation's start: then " +
                           (first == 1 ? "it plays" : "one of them plays") + " first, and no backup is picked; the rotation's chance and wait do not apply to " +
                           (first == 1 ? "it" : "them"), "", 0, 1);
        if (own)
            add(LText, Plural(own, "of its dialogues plays", "of its dialogues play") + " at " + (own == 1 ? "its" : "their") +
                           " own moment, with this rotation's conditions and switch; " + (own == 1 ? "it takes" : "they take") + " no turns", "", 0, 1);
        if (c.groupCooldownSec > 0)
        {
            const int left = live ? live->waitLeftSec : 0;
            cond(left <= 0, "At least " + Seconds(c.groupCooldownSec) + " between two plays from this rotation", left > 0 ? "may play again in " + Countdown((DWORD)left * 1000) : "yes");
        }
    }
    else
    {
        const int count = PlayedCount(c.id);
        const Rule& r = c.rule;
        if (r.repeatMode == RepeatOnce) cond(count < 1, "Once per playthrough", "played " + std::to_string(count) + " of 1 times");
        else if (r.repeatMode == RepeatLimited) cond(count < r.times, "Up to " + std::to_string(r.times) + " times per playthrough", "played " + std::to_string(count) + " of " + std::to_string(r.times) + " times");
        else add(LText, "Any number of times (played " + Plural(count, "time", "times") + " by itself so far)");
        if (r.repeatMode != RepeatAlways && !g_mem.playthrough) cond(false, "The playthrough is recognised", "no - nothing can be remembered yet");
        if (r.cooldownSec > 0)
        {
            const int left = live ? live->waitLeftSec : 0;
            cond(left <= 0, "At least " + Seconds(r.cooldownSec) + " between two plays", left > 0 ? "may play again in " + Countdown((DWORD)left * 1000) : "yes");
        }
        if (r.priority && c.rule.trig != TrigRotation)
            add(LText, "Priority " + std::to_string(r.priority) + (c.role == RoleParticular ? " (when several are waiting, the highest goes first; of several "
                                                                                              "dialogues of its rotation made for the same moment, the highest plays)"
                                                                                            : " (when several are waiting, the highest goes first)"));
        if (KeepsOwnStart(c))
        {
            // (0.9.0) no turns for it: it plays at its own moment (unless alsoBackup, handled below)
            const Conversation* rot = RotationOf(c);
            const std::string name = rot ? "'" + rot->name + "'" : std::string("(not in the file)");
            if (c.alsoBackup)
                add(LText, "Plays at its own start(s) ahead of or beside rotation " + name + ", and also takes turns as a backup when the rotation picks it", "", 0, 1);
            else if (c.role == RoleParticular)
                add(LText, "Made for its own moment: then it plays ahead of the rotation " + name + ", which picks no backup for that moment. It takes no turn "
                           "in the rotation's round, and having played never holds it back there", "", 0, 1);
            else
                add(LText, "Plays at its own moment; it is listed in the rotation " + name + " for its conditions and switch, takes no turn there and never "
                           "holds the rotation's pick back", "", 0, 1);
        }
        if (c.rule.trig == TrigRotation && c.rule.chance < 100)
        {
            // (0.9.0) a backup's own chance counts when its rotation's moment comes; (0.9.1) with "wait", a miss when the rotation
            // lands on it makes the rotation quiet this time and uses its turn
            const Conversation* rot = RotationOf(c);
            const bool wait = rot && rot->ifCannot == IfCannotWait;
            const char* miss = wait ? "a miss when the rotation lands on it: nothing plays this time, and its turn is used" : "a miss passes it over this time";
            const int chance = std::min(100, c.rule.chance * set.chanceScale / 100);
            char buf[260];
            if (set.chanceScale == 100) sprintf_s(buf, "Chance: %d %% each time its rotation's moment comes (%s)", c.rule.chance, miss);
            else sprintf_s(buf, "Chance: %d %%, with your setting of %d %%: %d %% each time its rotation's moment comes (%s)", c.rule.chance, set.chanceScale, chance, miss);
            add(LText, buf);
        }
        if (r.priority && c.rule.trig == TrigRotation)
            add(LText, "Priority " + std::to_string(r.priority) + " in its rotation (it goes first among those that have not had their turn this round; "
                       "once it has played, the others get their turns before it comes again)");
        if (c.rule.trig == TrigRotation || c.alsoBackup)
        {
            const Conversation* rot = RotationOf(c);
            if (rot)
            {
                bool had = false;
                for (const auto& kv : g_mem.turns)
                    if (kv.first == rot->id) had = HasId(kv.second, c.id);
                add(LText, "Takes turns in the rotation '" + rot->name + "' as a backup; its priority decides among those that have not had their turn",
                    had ? "had its turn this round" : "has not had its turn this round", 0, 1);
            }
        }
        if (!r.setFlags.empty() || !r.clearFlags.empty())
        {
            std::string t = "Afterwards it switches";
            if (!r.setFlags.empty()) t += " on: " + JoinWords(r.setFlags, " and ");
            if (!r.clearFlags.empty()) t += std::string(r.setFlags.empty() ? "" : ";") + " off: " + JoinWords(r.clearFlags, " and ");
            add(LText, t);
        }
        // (0.8.0) what else it changes once it has played (after its flags)
        if (!c.doList.empty()) add(LText, "Afterwards it changes: " + ChangesWords(c.doList));
    }

    // ---- a rotation's members
    if (c.isRotation)
    {
        add(LHeader, "Its dialogues (" + std::to_string(RotationSize(c.id)) + ")");
        std::vector<std::string> used;
        for (const auto& kv : g_mem.turns)
            if (kv.first == c.id) used = kv.second;
        if (!live || !live->open) add(LText, "Checking...", "", 0, 1);
        else if (live->members.empty()) add(LText, "None: no dialogue names this rotation", "", 0, 2);
        for (size_t i = 0; live && live->open && i < live->members.size(); ++i)
        {
            const CondItem& m = live->members[i];
            std::string value = m.value;
            for (const Conversation& mc : g_convs)
                if (mc.rotation == c.id && mc.name == m.text && HasId(used, mc.id)) value += c.order == OrderShuffle ? " - had its turn this round" : " - played last";
            add(LCond, m.text, value, m.mark, m.mark == 1 ? 0 : 2);
        }
    }

    // ---- lines
    if (!c.isRotation && c.branching)
    {
        // (0.8.0, CONTRACT.md 6k) its lines and branches in the order of the file, each "only if" and each way with what holds
        // right now; the variables it uses with their values
        add(LHeader, "Its lines and branches (" + Plural((int)c.steps.size(), "line", "lines") + "; who must be with you: " +
                         (c.need.empty() ? std::string("nobody") : JoinWords([&] {
                             std::vector<std::string> v;
                             for (const std::string& n : c.need) v.push_back(ShownName(n));
                             return v;
                         }(), " and ")) + ")");
        if (!live || !live->open) add(LText, "Checking...", "", 0, 1);
        else
            for (const TreeRow& r : live->tree)
            {
                const std::string text = std::string((size_t)r.indent * 4, ' ') + r.text;
                if (r.mark) add(LCond, text, r.value, r.mark, r.mark == 1 ? 0 : 2);
                else add(LText, text, r.value, 0, 1);
            }
        const std::vector<std::string> vars = VariablesOf(c);
        if (!vars.empty())
        {
            add(LHeader, "Variables it uses (" + std::to_string(vars.size()) + ")");
            for (const std::string& n : vars)
            {
                const VarValue v = VarNow(n);
                add(LText, n, v.t == VNone ? std::string("no value") : "= " + VarWords(v), 0, v.t == VNone ? 1 : 0);
            }
        }
    }
    else if (!c.isRotation)
    {
        add(LHeader, "Its lines (" + std::to_string(c.steps.size()) + ")");
        for (size_t i = 0; i < c.steps.size() && i < 6; ++i)
            add(LText, std::string(ShownName(c.steps[i].speaker)) + ": " + (c.steps[i].text.empty() ? "(no subtitle)" : Clip(c.steps[i].text, 140)), "", 0, 1);
        if (c.steps.size() > 6) add(LText, "and " + std::to_string(c.steps.size() - 6) + " more", "", 0, 1);
    }

    // ---- latest plays
    int n = 0;
    for (const PlayRec& p : g_mem.plays) n += p.id == c.id || (c.isRotation && p.rotation == c.id);
    add(LHeader, "Latest plays (" + std::to_string(n) + ")");
    for (const PlayRec& p : g_mem.plays)
    {
        if (!(p.id == c.id || (c.isRotation && p.rotation == c.id))) continue;
        int tone = 0;
        std::string what = PlayOutcome(p, &tone);
        if (c.isRotation && p.id != c.id) what = p.name + ": " + what;
        ConvLine& l = add(LPlay, PlayTime(p.ms), what, 0, tone);
        l.c = p.reason;
    }
    if (!n) add(LText, "None yet in this playthrough", "", 0, 1);

    // ---- for the web tool, clearly marked
    std::string debug = "For the web tool (internal names): id " + c.id;
    if (!c.isRotation) debug += ", pack " + c.pack;
    debug += std::string(", start ") + kTrigNames[c.rule.trig];
    if (!c.extraTriggers.empty()) debug += " (+" + std::to_string(c.extraTriggers.size()) + " extra)";
    if (!c.rotation.empty()) debug += ", rotation " + c.rotation;
    add(LDebug, debug, "", 0, 1);
}

// ---- "Coming up": what can start by itself next, soonest first -------------------------------------
//
// One row per rotation and per conversation that can start by itself (switched on in the web tool and in the game, its
// kind of start switched on and recognisable in this game version; members of a rotation are covered by their rotation's
// row). Worked out by the background thread from the automatic player's own state (its timers, its waiting list, the
// same per-conversation checks as the details), right after each of its rounds, so it cannot disagree with it.

// Background thread, after BuildLive; expects g_lock.
static void BuildComing(const Director& d, DWORD now)
{
    std::vector<ComingRow> out;
    const AutoSettings set = EffectiveSettings();
    const bool rotOff = (g_player.disabledTrig & (1u << TrigRotation)) != 0;
    const std::string hold = g_dirView.holdBack;
    for (const Conversation& c : d.convs)
    {
        const int trig = c.rule.trig;
        if (!c.enabled || IsDisabledByPlayer(c.id) || trig == TrigManual || trig == TrigRotation) continue;
        if (c.isRotation && rotOff) continue;
        bool anyReady = false;
        for (int ti = 0; ti < TriggerCount(c); ++ti)
        {
            const int tk = TriggerAt(c, ti).trig;
            if (tk != TrigManual && tk != TrigRotation && !(g_player.disabledTrig & (1u << tk)) && TriggerAvailable(tk)) anyReady = true;
        }
        if (!anyReady) continue;
        if (!c.isRotation && c.steps.empty()) continue;
        if (KeepsOwnStart(c))   // (0.9.0) a member that keeps its own start: not while its rotation is switched off
        {
            const Conversation* rot = FindConv(d, c.rotation);
            if (!rot || !rot->isRotation || !rot->enabled || IsDisabledByPlayer(rot->id)) continue;
        }
        const LiveEntry* live = LiveOf(c.id);
        ComingRow r;
        r.id = c.id;
        r.name = c.name;
        r.rotation = c.isRotation;
        // ---- when, by its kind of start
        const Rule& ru = c.rule;
        auto nextIn = [&]() -> int {
            auto it = d.nextDue.find(c.id);
            if (it == d.nextDue.end()) return -1;
            const DWORD t = ClockNow(d, now);   // while the timers' clock stands, the time left stands too
            return (LONG)(it->second - t) > 0 ? (int)((it->second - t + 999) / 1000) : 0;
        };
        if (TriggerCount(c) > 1)
        {
            r.text = LowerFirst(StartWords(c));
            if (live && live->nextInSec >= 0)
            {
                r.order = 2;
                r.inSec = live->nextInSec;
                r.text += " (next timer in " + Countdown((DWORD)r.inSec * 1000) + ")";
            }
            else r.order = 3;
        }
        else if (trig == TrigInterval)
        {
            r.order = 2;
            r.inSec = nextIn();
            char range[80];
            if (ru.minSec == ru.maxSec) sprintf_s(range, "every %d minutes", ru.minSec / 60);
            else sprintf_s(range, "at random between %d and %d minutes each time", ru.minSec / 60, ru.maxSec / 60);
            r.text = r.inSec < 0 ? std::string("every so often (") + range + ")" : "next turn in " + Countdown((DWORD)r.inSec * 1000) + " (" + range + ")";
            if (d.inFight) r.text += ", not during a fight";
        }
        else if (trig == TrigIdle)
        {
            r.order = 2;
            r.inSec = live ? live->nextInSec : -1;
            char base[80];
            sprintf_s(base, "after %d minutes with no talk and no fight", ru.minSec / 60);
            r.text = base;
            if (r.inSec >= 0) r.text += ": " + Countdown((DWORD)r.inSec * 1000) + " to go";
        }
        else if (trig == TrigInCombat)
        {
            char base[80];
            sprintf_s(base, "during a fight, every %d to %d seconds", ru.minSec, ru.maxSec);
            r.text = base;
            if (d.inFight)
            {
                r.order = 2;
                r.inSec = nextIn();
                if (r.inSec >= 0) r.text += ": next in " + Countdown((DWORD)r.inSec * 1000);
            }
            else r.order = 3;
        }
        else
        {
            r.order = 3;
            r.text = LowerFirst(StartWords(c));
        }
        // ---- what else stands in the way (the same checks, in the same order, as its details)
        if (!c.isRotation)
            if (const char* rep = RepeatBlockLocked(d, c))
            {
                const int count = PlayedCount(c.id);
                if (c.rule.repeatMode == RepeatOnce && count >= 1) r.text += " - already played once this playthrough, set to once";
                else if (c.rule.repeatMode == RepeatLimited) r.text += " - played " + std::to_string(count) + " of " + std::to_string(c.rule.times) + " times this playthrough";
                else r.text += std::string(" - ") + rep;
                r.order = 4;
                r.inSec = -1;
            }
        if (r.order != 4 && live && live->waitLeftSec > 0)
        {
            r.text += " - its own wait: may play again in " + Countdown((DWORD)live->waitLeftSec * 1000);
            if (r.order == 2) r.inSec = std::max(r.inSec, live->waitLeftSec);
            else
            {
                r.order = 2;
                r.inSec = live->waitLeftSec;
            }
        }
        if (r.order != 4 && live && !live->could && live->waitLeftSec <= 0 && !live->why.empty()) r.text += " - not now: " + live->why;
        // ---- happening now
        bool reaction = false;
        for (const Waiting& w : d.waiting)
            if (w.id == c.id || (c.isRotation && w.rotation == c.id))
            {
                r.order = 1;
                r.inSec = 0;
                if (w.event)
                {
                    // a reaction to an event (0.7.11): no gap countdown - it starts once the player is back in the game; what
                    // holds it now (a hold, a dialogue of ours playing) is said, the short settle is not
                    reaction = true;
                    r.text = (c.isRotation ? "picked '" + w.name + "' - reaction to " : std::string("reaction to ")) + w.eventWhat +
                             ": starts as soon as you're back in the game";
                    if (w.event == EventInCutscene) r.text = (c.isRotation ? "picked '" + w.name + "' - " : std::string()) + "its moment in " + w.eventWhat + " is now";
                    if (w.blockedBy[0] && strcmp(w.blockedBy, kSettleWords)) r.text += std::string(" - held back: ") + w.blockedBy;
                    continue;
                }
                const int left = std::max(0, set.waitSec - (int)((now - w.firedAt) / 1000));
                r.text = (c.isRotation ? "picked '" + w.name + "'; waiting for a quiet moment: " : std::string("waiting for a quiet moment: ")) +
                         std::to_string(left) + " s left";
            }
        if (g_play.active && (g_play.conv.id == c.id || (c.isRotation && g_play.conv.rotation == c.id)))
        {
            r.order = 0;
            r.inSec = 0;
            reaction = PlayTrying();            // (0.7.11) only trying to start: what holds the others back does not apply to it
            if (reaction) r.text = (c.isRotation ? g_play.conv.name + " - trying to start: " : std::string("trying to start: ")) + TryingWords();
            else r.text = c.isRotation ? "playing now: " + g_play.conv.name : std::string("playing now");
        }
        if (!reaction && (r.order == 1 || (r.order == 2 && r.inSec == 0)) && !hold.empty()) r.text += " - held back: " + hold;
        out.push_back(std::move(r));
    }
    std::stable_sort(out.begin(), out.end(), [](const ComingRow& a, const ComingRow& b) {
        if (a.order != b.order) return a.order < b.order;
        if (a.order == 2 && a.inSec != b.inSec) return (unsigned)a.inSec < (unsigned)b.inSec;
        return a.name < b.name;
    });
    g_coming.swap(out);
    g_comingHold = hold;
}
