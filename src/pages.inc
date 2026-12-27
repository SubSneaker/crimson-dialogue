// The menu's text lists: Now (what the plugin sees), Memory (what this playthrough remembers) and
// Settings; plus the log lines written when the situation changes. Included by ui.inc (after
// auto.inc). The functions that build or change lists expect g_lock to be held.

// "Coming up" in the Now list (built in list.inc, BuildComing)
struct ComingRow
{
    std::string id, name, text;
    bool rotation = false;
    int inSec = -1;              // seconds until it can next play, -1 = it waits for something to happen
    int order = 0;               // 0 playing, 1 waiting for a quiet moment, 2 on a timer, 3 on an event, 4 cannot play now
};
static std::vector<ComingRow> g_coming;          // guarded by g_lock
static std::string g_comingHold;                 // guarded by g_lock: the rule holding every automatic start back, "" = none

struct PageRow
{
    std::string label, value;
    int tone = 0;              // 0 normal, 1 dim, 2 warning, 3 gold, 4 good
    int kind = 0;              // what Enter does, see PageActivate
    std::string arg;
    std::string note;          // a play: why it ended the way it did
    std::string full;          // shown in full at the bottom of the menu while the row is selected (long ones are cut in the row)
};

static const char* const kPageHints[TabCount] = {
    "", "",
    "What the plugin sees right now, and the latest plays (newest first).",
    "Kept per playthrough in the plugin's own file. Enter flips a flag, or forgets that a dialogue played.",
    "Enter or Left / Right changes a setting. It is kept for next time.",
};

enum { RowPlain = 0, RowFlag, RowPlayed, RowSetting, RowHeader, RowPlay, RowVar };
// Only in memory (a Settings row's arg); settings.json keeps settings by their contract names, so a new one may go anywhere.
enum { SetAuto = 0, SetQuiet, SetLoadQuiet, SetGap, SetWait, SetReplayCut, SetCombatOver, SetChance, SetLook, SetHearRange, SetMenuPlace, SetCaption, SetFirstTrigger };

// "14:02:33" for today, "Nov 19 14:02" before. Local time.
static std::string PlayTime(long long ms)
{
    if (ms <= 0) return "?";
    const unsigned long long t = (unsigned long long)ms * 10000ull + 116444736000000000ull;
    FILETIME ft{(DWORD)t, (DWORD)(t >> 32)}, lt;
    SYSTEMTIME st, today;
    if (!FileTimeToLocalFileTime(&ft, &lt) || !FileTimeToSystemTime(&lt, &st)) return "?";
    GetLocalTime(&today);
    char buf[40];
    static const char* const months[] = {"Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"};
    if (st.wYear == today.wYear && st.wMonth == today.wMonth && st.wDay == today.wDay) sprintf_s(buf, "%02u:%02u:%02u", st.wHour, st.wMinute, st.wSecond);
    else sprintf_s(buf, "%s %u %02u:%02u", months[(st.wMonth + 11) % 12], st.wDay, st.wHour, st.wMinute);
    return buf;
}

// How a play went, in one phrase, and how its colour should look (0 normal, 2 warning, 4 good).
static std::string PlayOutcome(const PlayRec& p, int* tone)
{
    *tone = p.result == PlayPlayed ? 4 : (p.result == PlayRefused || p.result == PlayMissing || p.result == PlayFailed) ? 2 : 0;
    return std::string(kHowWords[p.how]) + " - " + kPlayWords[p.result];
}

static const int kStepsQuiet[] = {0, 3, 5, 8, 10, 15, 20, 30, 45, 60, 90, 120};
static const int kStepsLoadQuiet[] = {5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 300, 600};
static const int kStepsGap[] = {0, 15, 30, 60, 90, 120, 180, 300, 600, 900, 1800, 3600};
static const int kStepsWait[] = {0, 5, 10, 20, 30, 60, 120, 300};
static const int kStepsReplayCut[] = {0, 10, 20, 30, 45, 60, 90, 120, 180, 300, 600};
static const int kStepsCombat[] = {2, 4, 6, 8, 10, 15, 20, 30, 60};
static const int kStepsChance[] = {0, 25, 50, 75, 100, 125, 150, 200, 300};
static const int kStepsHearRange[] = {10, 15, 20, 30, 40, 50, 60, 80, 100, 120, 150, 200};   // metres (0.7.12)

static std::string CastNames(uint8_t mask, int except)
{
    std::string out;
    for (const KnownCharacter& k : kKnown)
        if ((mask & (1u << k.cast)) && k.cast != except) out += (out.empty() ? "" : ", ") + std::string(k.shown);
    return out;
}

static const char* CastName(int cast)
{
    for (const KnownCharacter& k : kKnown)
        if (k.cast == cast) return k.shown;
    return "someone else";
}

static std::string RegionNames(const std::vector<uint16_t>& keys)
{
    // the narrowest first: places, nature, areas, states, countries
    static const int order[] = {4, 5, 3, 2, 1};
    std::string out;
    std::vector<std::string> used;
    for (int kind : order)
        for (uint16_t key : keys)
        {
            if (RegionKind(key) != kind) continue;
            const char* name = RegionName(key);
            if (!name || std::find(used.begin(), used.end(), name) != used.end()) continue;
            used.push_back(name);
            out += (out.empty() ? "" : ", ") + std::string(name);
        }
    if (out.empty() && !keys.empty()) out = std::to_string(keys.size()) + " regions without a name";
    return out;
}

static std::string Seconds(int s)
{
    if (s >= 120 && s % 60 == 0) return std::to_string(s / 60) + " minutes";
    return std::to_string(s) + (s == 1 ? " second" : " seconds");
}

static void PageRows(int tab, std::vector<PageRow>& rows)
{
    rows.clear();
    auto add = [&](const std::string& label, const std::string& value, int tone = 0, int kind = RowPlain, const std::string& arg = "") {
        PageRow r;
        r.label = label;
        r.value = value;
        r.tone = tone;
        r.kind = kind;
        r.arg = arg;
        rows.push_back(r);
    };
    const AutoSettings set = EffectiveSettings();
    char buf[200];
    if (tab == TabNow)
    {
        const Situation& s = g_now;
        if (!g_sense.resolved) add("The situation cannot be read in this game version.", "", 2);
        // CDBanter holding because the game stands still or its own talk has the floor: said first, in plain words
        if (s.inWorld && s.holding)
        {
            const bool talkHold = !s.holdStill;
            add(std::string("Holding: ") + HoldWords(s.holdWhy),
                talkHold ? "timers stand still, nothing new starts, a dialogue in progress is cut off" : "timers stand still, nothing new starts, a dialogue waits for its next line", 3);
            rows.back().full = std::string("Holding: ") + HoldWords(s.holdWhy) + " - Crimson Dialogue's timers stand still, nothing new starts by itself, and " +
                               (talkHold ? "a dialogue in progress is cut off: it plays again from the start once the game is quiet and the quiet time after the "
                                           "game talked has passed, if the interruption was short and it may still play; else it is skipped this time, not "
                                           "counted as played"
                                         : "a dialogue in progress waits; all of it goes on when the game does");
        }
        if (!s.inWorld) add("In the world", "no (title screen, loading, or nothing loaded)", 1);
        else
        {
            add("You play", s.playingAs == CastNone ? "someone else" : CastName(s.playingAs));
            const std::string with = CastNames(s.presentMask, s.playingAs);
            add("With you", with.empty() ? "none of the three" : with);
            {
                // (0.7.11) each of the others, how far, by the game's own measure: shown in full when the row is selected
                std::string each;
                for (int c = 0; c < 3; ++c)
                    if (c != s.playingAs)
                        each += std::string(each.empty() ? "" : "; ") + CastName(c) + ": " + PresenceWords(s, c);
                rows.back().full = "With you: " + (with.empty() ? std::string("none of the three") : with) + " - " + each +
                                   (s.presenceByGame ? "" : " (told by the old rule: the game's own measure was not found in this version)");
            }
            add("Where", !s.hasRegions ? "cannot be read" : s.regions.empty() ? "no named place" : RegionNames(s.regions), s.hasRegions ? 0 : 2);
            if (s.hasPos)
            {
                sprintf_s(buf, "%.0f, %.0f, %.0f", s.pos[0], s.pos[1], s.pos[2]);
                add("Position", buf, 1);
            }
            if (!g_areas.empty())
            {
                std::string in;
                for (const std::string& n : g_dirView.areaNames) in += (in.empty() ? "" : ", ") + n;
                add("Drawn areas", in.empty() ? "in none of them" : in, in.empty() ? 1 : 3);
            }
            if (g_sense.bounty)
            {
                char carried[96] = "none detected";
                if (s.onBack.key || s.onMount.key)
                    sprintf_s(carried, "%s, %.1f m", s.onBack.key ? "on your back" : "on your mount",
                              s.onBack.key ? s.onBack.distance : s.onMount.distance);
                add("Outlaw transport", carried, s.onBack.key || s.onMount.key ? 3 : 0);
            }
            if (g_holdApi.lines && !g_heardLog.empty())
                add("Last heard", HeardWords(g_heardLog[0]) + ", " + LastedWords(ConvNow() - g_heardLog[0].at) + " ago", 0);
            add("Fight", !s.hasBattle ? "cannot be read" : g_dirView.inFight ? "yes" : "no", !s.hasBattle ? 2 : g_dirView.inFight ? 3 : 0);
            if (!g_sense.daytime) add("Time of day", "cannot be read in this game version", 2);
            else if (!s.hasTime) add("Time of day", "not known right now", 2);
            else
            {
                std::string t = ClockText(s.timeMin) + ", " + kDayPhases[DayPhaseOf(s.timeMin)].shown;
                if (s.timeFixed) t += " (fixed in this place)";
                else if (s.timeStill) t += " (the clock stands still)";
                add("Time of day", t);
            }
            if (!g_sense.weather) add("Weather", "cannot be read in this game version", 2);
            else if (!g_dirView.weatherKnown) add("Weather", "not known right now", 2);
            else
            {
                std::string w = WeatherWords(g_dirView.weather);
                if (g_dirView.weatherChanging) w += " (changing: " + WeatherWords(g_now.weatherBits) + ")";
                else if (g_dirView.weatherForSec >= 60) w += " (for " + Seconds(g_dirView.weatherForSec / 60 * 60) + ")";
                add("Weather", w);
            }
            // the character you steer; the stage as it counts (after holding 5 seconds) and for how long
            if (!g_sense.temperature || g_sense.tempTables < 0) add("Body temperature", "cannot be read in this game version", 2);
            else if (!g_dirView.tempKnown) add("Body temperature", "not known right now", 2);
            else
            {
                std::string t = std::string(kTempStages[g_dirView.temp].shown) + ", for " + Countdown((DWORD)g_dirView.tempForSec * 1000);
                if (g_dirView.tempChanging && g_dirView.tempRaw >= 0) t += std::string(" (changing to ") + kTempStages[g_dirView.tempRaw].shown + ")";
                add("Body temperature", t);
            }
            // a Visione memory playing now, else the last one watched since the game was started or a save was loaded (visione.inc)
            const VisioneView& vv = g_visView;
            if (!g_sense.visione || g_sense.visTables < 0) add("Visione memory", "cannot be read in this game version", 2);
            else if (g_sense.visTables == 0) add("Visione memory", "not known yet (the game's tables are not made yet)", 2);
            else if (vv.watching)
                add("Visione memory", std::string("watching ") + (vv.mem >= 0 ? "'" + std::string(VisioneName(vv.mem)) + "'" : "one (which one is not known yet)") +
                                          ", for " + Countdown((DWORD)vv.seconds * 1000), 3);
            else if (vv.hasLast)
                add("Visione memory", std::string("last watched: ") + (vv.lastMem >= 0 ? "'" + std::string(VisioneName(vv.lastMem)) + "'" : "one Crimson Dialogue could not name") +
                                          ", " + Countdown((DWORD)(ConvNow() - vv.lastEndedAt) / 1000 * 1000) + " ago, " +
                                          (vv.lastToEnd ? (vv.lastLineLeft > 0 ? "to the end (" + VisLastLineWords(vv.lastLineLeft) + ")"
                                                                                : std::string("to the end"))
                                           : vv.lastWhy == kVisNotKnownWhy ? std::string("not counted as watched to the end (which one it was is not known)")
                                                                           : "skipped (" + vv.lastWhy + ")"));
            else add("Visione memory", "none watched since the game was started or loaded");
            // the scene of the game that runs here (scene.inc); the one that has you first
            if (!s.hasScenes) add("Scene", "cannot be read right now", 2);
            else
            {
                std::string t;
                for (int you = 1; you >= 0; --you)
                    for (const SceneNow& x : s.scenes)
                        if (x.now && x.hasYou == (you == 1)) t += (t.empty() ? "'" : ", '") + std::string(kScenes[x.scene].name) + "'";
                for (const SceneNow& x : s.scenes)
                    if (t.empty() && !x.now && x.overSec >= 0) t = "'" + std::string(kScenes[x.scene].name) + "', over " + std::to_string(x.overSec) + " s ago";
                add("Scene", t.empty() ? "none running here" : t, t.empty() ? 0 : 3);
            }
            // the cutscene of the story that plays now (0.6.0), and how it is known which of its scene's cutscenes it is
            if (s.cut.scene >= 0)
            {
                char secs[48];
                sprintf_s(secs, ", %.1f s so far", s.cut.seconds);
                add("Cutscene", CutShown(CutKey(s.cut.scene, s.cut.which)) + secs + (s.cut.sure ? "" : " (told by the order: nothing said in it has proved it yet)"), 3);
            }
        }
        if (!s.hasFloor) add("The game is talking", "cannot be read", 2);
        else if (g_dirView.talkWhy[0]) add("The game is talking", std::string("yes: ") + g_dirView.talkWhy, 3);
        else add("The game is talking", "no, quiet for " + Seconds(g_dirView.quietForSec));
        if (s.inWorld)
        {
            // how CDBanter tells: the world clock, the menu time scale, the map, the loading step (hold.inc)
            std::string how;
            auto part = [&](const std::string& p) { how += (how.empty() ? "" : "; ") + p; };
            if (s.worldClock >= 0)
            {
                sprintf_s(buf, "world clock %s", s.worldClock ? "running" : "standing still");
                part(buf);
            }
            if (s.uiScale >= 0)
            {
                sprintf_s(buf, "menu time scale %.2f", s.uiScale);
                part(buf);
            }
            if (s.mapOpen >= 0) part(s.mapOpen ? "map open" : "map closed");
            if (!s.front) part("game window in the background");
            if (!s.holdKnown)
                add("Game paused or in a menu", g_holdApi.clock || g_holdApi.menu || g_holdApi.map ? "not known yet (play a few seconds)" : "cannot be read in this game version", 1);
            else if (s.holdStill)
            {
                sprintf_s(buf, "yes: %s, for %s", HoldWords(s.holdWhy), Countdown((DWORD)s.holdForSec * 1000).c_str());
                add("Game paused or in a menu", buf, 3);
            }
            else add("Game paused or in a menu", "no", 0);
            if (!how.empty()) rows.back().full = rows.back().label + ": " + rows.back().value + " (" + how + ")";
            if (s.hasInspect && s.inspecting) add("Inspecting", "yes", 3);
        }
        if (!s.hasStory) add("Playthrough", s.inWorld ? "the story progress cannot be read" : "-", 1);
        else if (!s.playthrough) add("Playthrough", "not recognised yet (that happens once the first quest is done)", 1);
        else
        {
            sprintf_s(buf, "%016llx, story progress %u", (unsigned long long)s.playthrough, s.storyClock);
            add("Playthrough", buf, 1);
        }
        int rules = 0;
        for (const Conversation& c : g_convs) rules += c.rule.trig != TrigManual && c.enabled && !IsDisabledByPlayer(c.id);
        sprintf_s(buf, "%s, %d dialogue%s can start by %s", set.autoPlay ? "on" : "OFF", rules, rules == 1 ? "" : "s", rules == 1 ? "itself" : "themselves");
        add("Automatic dialogues", buf, set.autoPlay ? 0 : 2);
        if (PlayTrying())
        {
            // the game refusing its first line (0.7.11): it is not playing, and holds nothing back
            add("Trying to start: " + g_play.conv.name, TryingWords() + (g_play.holding ? std::string(" - on hold: ") + HoldWords(g_play.holdWhy) : std::string()), 2,
                RowPlay, g_play.conv.id);
            rows.back().full = rows.back().label + " - " + rows.back().value + " (dropped, not counted as played, if the game keeps refusing)";
        }
        else if (g_play.active)
        {
            const int total = (int)g_play.conv.steps.size();
            const int line = std::min(g_play.step + (g_play.following ? 0 : 1), total);
            if (g_play.holding && g_play.holdWhy == HoldAfterTalk)
                sprintf_s(buf, "on hold at line %d of %d: %s, %s left (%s)", line, total, HoldWords(g_play.holdWhy), Countdown(g_quiet.afterTalkMs).c_str(),
                          kHowWords[g_play.how]);
            else if (g_play.holding) sprintf_s(buf, "on hold at line %d of %d: %s (%s)", line, total, HoldWords(g_play.holdWhy), kHowWords[g_play.how]);
            else if (g_play.following) sprintf_s(buf, "line %d of %d, the game is saying it (%s)", line, total, kHowWords[g_play.how]);
            else sprintf_s(buf, "line %d of %d next (%s)", line, total, kHowWords[g_play.how]);
            add("Playing: " + g_play.conv.name, buf, 3, RowPlay, g_play.conv.id);
            // (0.8.0) the latest turn of its lines and branches ("took the branch 'If Oongka is with you' (step 2)")
            if (!g_play.lastTurn.empty())
            {
                rows.back().value += " - " + g_play.lastTurn;
                rows.back().full = rows.back().label + " - " + rows.back().value;
            }
        }
        // a dialogue the game's own talk cut off, waiting to be played again from the start or skipped this time (0.7.8)
        if (g_cut.active)
        {
            add("Cut off: " + g_cut.conv.name, CutOffAt() + "; " + CutOffWords(), g_cut.tooLong ? 2 : 3, RowPlay, g_cut.conv.id);
            rows.back().full = rows.back().label + " - " + rows.back().value;
        }
        // what can start by itself next, soonest first (built by the background thread from the automatic player's state)
        sprintf_s(buf, "Coming up (%d, soonest first)", (int)g_coming.size());
        add(buf, "", 3, RowHeader);
        if (!g_comingHold.empty()) add("Right now nothing starts by itself", g_comingHold, 2);
        for (const ComingRow& c : g_coming)
        {
            add((c.rotation ? "Rotation: " : "") + c.name, c.text, c.order <= 1 ? 3 : c.order == 4 ? 1 : 0, RowPlay, c.id);
            rows.back().full = rows.back().label + ": " + c.text;
        }
        if (g_coming.empty()) add("Nothing can start by itself right now (no dialogue or rotation that starts by itself is switched on)", "", 1);
        // the latest plays, newest first: what played, and every moment one could have started and did not
        sprintf_s(buf, "Latest plays (%d, newest first)", (int)g_mem.plays.size());
        add(buf, "", 3, RowHeader);
        for (const PlayRec& p : g_mem.plays)
        {
            int tone = 0;
            const std::string what = PlayOutcome(p, &tone);
            PageRow r;
            r.label = PlayTime(p.ms) + "  " + p.name;
            r.value = what;
            r.note = p.reason;
            r.full = r.label + " - " + r.value + (p.reason.empty() ? "" : ": " + p.reason);
            r.tone = tone;
            r.kind = RowPlay;
            r.arg = p.id;
            rows.push_back(r);
        }
        if (g_mem.plays.empty()) add("Nothing yet. Each play, and each moment one could have started and did not, shows up here.", "", 1);
    }
    else if (tab == TabMemory)
    {
        if (!g_mem.playthrough) add("Playthrough", "not recognised yet: nothing is kept beyond this session", 1);
        else
        {
            sprintf_s(buf, "%016llx, story progress %u", (unsigned long long)g_mem.playthrough, g_memClock);
            add("Playthrough", buf, 1);
        }
        // (0.8.0, CONTRACT.md 6k) variables, flags among them: a flag is a variable that is yes (on) or has no value (off)
        if (!g_mem.vars.empty())
        {
            sprintf_s(buf, "Variables and flags (%d)", (int)g_mem.vars.size());
            add(buf, "", 3, RowHeader);
        }
        for (const auto& kv : g_mem.vars)
        {
            bool flag = true, any = false;
            for (const VarEntry& e : kv.second)
            {
                flag = flag && (e.v.t == VNone || e.v.t == VTrue);
                any = any || e.clock <= g_memClock;
            }
            const VarValue v = VarNow(kv.first);
            const bool later = !kv.second.empty() && !any;
            if (flag)
                add("Flag  " + kv.first, later ? "set later in the story than this save (counts as off)" : v.t != VNone ? "on" : "off", later ? 1 : v.t != VNone ? 3 : 0,
                    RowFlag, kv.first);
            else
                add("Variable  " + kv.first, later ? "changed later in the story than this save (no value here)" : v.t == VNone ? "no value" : "= " + VarWords(v),
                    later || v.t == VNone ? 1 : 3, RowVar, kv.first);
        }
        for (const auto& kv : g_mem.played)
        {
            std::string name = kv.first;
            for (const Conversation& c : g_convs)
                if (c.id == kv.first) name = c.name;
            const bool later = kv.second.clock > g_memClock;
            sprintf_s(buf, later ? "played later in the story than this save (not counted)" : "played %d time%s", kv.second.count, kv.second.count == 1 ? "" : "s");
            add("Played  " + name, buf, later ? 1 : 0, RowPlayed, kv.first);
        }
        if (g_mem.vars.empty() && g_mem.played.empty()) add("Nothing noted yet. Variables, flags and dialogues that played by themselves appear here.", "", 1);
    }
    else if (tab == TabSettings)
    {
        add("Automatic dialogues", set.autoPlay ? "on" : "off", set.autoPlay ? 0 : 2, RowSetting, std::to_string(SetAuto));
        add("Quiet time after the game talks", Seconds(set.quietSec), 0, RowSetting, std::to_string(SetQuiet));
        add("Quiet time after loading", Seconds(set.loadQuietSec), 0, RowSetting, std::to_string(SetLoadQuiet));
        add("Gap between automatic dialogues", Seconds(set.minGapSec), 0, RowSetting, std::to_string(SetGap));
        add("Wait for a quiet moment at most", Seconds(set.waitSec), 0, RowSetting, std::to_string(SetWait));
        add("Replay a cut-off dialogue if the interruption lasted at most", set.replayCutSec <= 0 ? std::string("never (0 seconds)") : Seconds(set.replayCutSec),
            set.replayCutSec <= 0 ? 2 : 0, RowSetting, std::to_string(SetReplayCut));
        add("A fight counts as over after", Seconds(set.combatOverSec), 0, RowSetting, std::to_string(SetCombatOver));
        add("Chance, all dialogues", std::to_string(set.chanceScale) + " % of what each one says", 0, RowSetting, std::to_string(SetChance));
        add("How exact lines are shown", kLineLooks[LineLookIndex()].label, 0, RowSetting, std::to_string(SetLook));
        if (g_line.ownRange) add("Companions can be heard up to", std::to_string(set.hearRangeM) + " m", 0, RowSetting, std::to_string(SetHearRange));
        else
        {
            sprintf_s(buf, "the game's own %.0f m (this game version)", LineHearingRange());
            add("Companions can be heard up to", buf, 1, RowSetting, std::to_string(SetHearRange));
        }
        add("This menu's place and size", g_place.has ? "where you put it (Enter: back to the default)" : "the default (drag its title to move it, a corner to size it)",
            g_place.has ? 0 : 1, RowSetting, std::to_string(SetMenuPlace));
        add("Dialogue subtitle language", kCaptions[g_captionChoice].label, 0, RowSetting, std::to_string(SetCaption));
        for (int t = TrigEnterRegion; t < TrigCount; ++t)
        {
            const bool off = (g_player.disabledTrig & (1u << t)) != 0;
            const bool can = TriggerAvailable(t);
            add(std::string("Start ") + kTrigPlain[t] + (t == TrigInCutscene ? " (experimental)" : ""), !can ? "not possible in this game version" : off ? "off" : "on", !can ? 1 : off ? 2 : 0, RowSetting,
                std::to_string(SetFirstTrigger + t));
        }
    }
}

// One plain sentence about a setting: what it does, and how it combines with each conversation's and rotation's own rules.
static std::string SettingHelp(int which)
{
    switch (which)
    {
    case SetAuto: return "When off, nothing starts by itself (dialogues and rotations alike); playing by hand still works.";
    case SetQuiet: return "After the game's own talk ends, no automatic start for this long; for every dialogue and rotation.";
    case SetLoadQuiet: return "After a load, or whenever you come back into the world, nothing starts by itself for this long; the 'now and then' clocks only start counting then.";
    case SetGap: return "No two automatic plays closer than this, across all dialogues and rotations; their own wait comes on top.";
    case SetWait: return "A dialogue whose moment came waits this long for a quiet moment, then it is dropped (not counted as played).";
    case SetReplayCut: return "A dialogue cut off by a cutscene or the game's talk plays again from the start if that lasted at most this long; else it is skipped (not counted).";
    case SetCombatOver: return "This long without fighting before a fight counts as over ('when a fight ends' starts, calm-only ones may play).";
    case SetChance: return "Multiplies every dialogue's and rotation's own chance: 100 % as each one says, 50 % halves them all.";
    case SetLook: return "The style of the plugin's subtitles; with both, the game's own story talk goes first.";
    case SetCaption: return "Left or right changes new lines. Missing translations use the pack's default text.";
    case SetHearRange:
        return g_line.ownRange ? "How far a companion can be from you and still be heard; beyond this their line is not started, or stops."
                               : "This game version does not let the plugin set how far a line is heard; the game's own distance applies.";
    case SetMenuPlace: return "Drag the title to move this menu, a corner to size it; Enter puts it back on the left of the game window.";
    default:
        if (which == SetFirstTrigger + TrigRotation)
            return "Off: no rotation starts, so their dialogues do not play by themselves either; each rotation's own switch counts too.";
        if (which == SetFirstTrigger + TrigInCutscene)
            return "An experiment: lines said while a cutscene plays. Off: every cutscene is as the game has it, with nothing said over it.";
        if (which >= SetFirstTrigger && which < SetFirstTrigger + TrigCount)
            return "Off: this kind of start is off for every dialogue and rotation; each one's own switch (Delete) must be on too.";
        return "";
    }
}

// The line at the bottom for the selected row of a list: in Settings what the setting does; in Now the whole text of a
// "Coming up" row or a play (the row itself may be cut). Expects g_lock.
static std::string SelectedRowHelp(int tab, int row)
{
    if (tab != TabSettings && tab != TabNow) return "";
    std::vector<PageRow> rows;
    PageRows(tab, rows);
    if (row < 0 || row >= (int)rows.size()) return "";
    if (tab == TabNow) return rows[row].full;
    if (rows[row].kind != RowSetting) return "";
    return SettingHelp(atoi(rows[row].arg.c_str()));
}

static int PageRowCount(int tab)
{
    std::vector<PageRow> rows;
    PageRows(tab, rows);
    return (int)rows.size();
}

static int StepValue(const int* steps, int count, int current, int step, bool wrap)
{
    int at = 0;
    for (int i = 0; i < count; ++i)
        if (abs(steps[i] - current) < abs(steps[at] - current)) at = i;
    at += step;
    if (wrap) at = (at % count + count) % count;
    return steps[std::max(0, std::min(count - 1, at))];
}

// Enter (step +1, wraps round) or Left / Right (step -1 / +1) on a row. Returns the conversation to
// show when the row is a play (Enter on it opens that conversation in its list), else "".
static std::string PageActivate(int tab, int row, int step)
{
    std::vector<PageRow> rows;
    PageRows(tab, rows);
    if (row < 0 || row >= (int)rows.size()) return "";
    const PageRow& r = rows[row];
    const bool wrap = step > 0;
    if (r.kind == RowPlay) return step > 0 ? r.arg : "";
    if (r.kind == RowFlag)
    {
        const bool on = !FlagOn(r.arg);
        SetFlag(r.arg, on);
        SetStatus("Flag %s is now %s", r.arg.c_str(), on ? "on" : "off");
    }
    else if (r.kind == RowVar)
        SetStatus("%s %s - dialogues change it; the web tool's game panel can set it or clear it", r.arg.c_str(),
                  VarNow(r.arg).t == VNone ? "has no value" : ("is " + VarWords(VarNow(r.arg))).c_str());
    else if (r.kind == RowPlayed)
    {
        ForgetPlayed(r.arg);
        SetStatus("Forgotten: it counts as not played yet in this playthrough");
    }
    else if (r.kind == RowSetting)
    {
        const AutoSettings set = EffectiveSettings();
        const int which = atoi(r.arg.c_str());
        PlayerSettings& p = g_player;
        switch (which)
        {
        case SetAuto: p.hasAutoPlay = true; p.v.autoPlay = !set.autoPlay; break;
        case SetQuiet: p.hasQuiet = true; p.v.quietSec = StepValue(kStepsQuiet, 12, set.quietSec, step, wrap); break;
        case SetLoadQuiet: p.hasLoadQuiet = true; p.v.loadQuietSec = StepValue(kStepsLoadQuiet, 12, set.loadQuietSec, step, wrap); break;
        case SetGap: p.hasGap = true; p.v.minGapSec = StepValue(kStepsGap, 12, set.minGapSec, step, wrap); break;
        case SetWait: p.hasWait = true; p.v.waitSec = StepValue(kStepsWait, 8, set.waitSec, step, wrap); break;
        case SetReplayCut: p.hasReplayCut = true; p.v.replayCutSec = StepValue(kStepsReplayCut, 11, set.replayCutSec, step, wrap); break;
        case SetCombatOver: p.hasCombatOver = true; p.v.combatOverSec = StepValue(kStepsCombat, 9, set.combatOverSec, step, wrap); break;
        case SetChance: p.hasChance = true; p.v.chanceScale = StepValue(kStepsChance, 9, set.chanceScale, step, wrap); break;
        case SetHearRange:
            if (!g_line.ownRange) break;         // not possible in this game version: nothing to change
            p.hasHearRange = true;
            p.v.hearRangeM = StepValue(kStepsHearRange, 12, set.hearRangeM, step, wrap);
            break;
        case SetLook:
            InterlockedExchange(&g_lineLook, (LineLookIndex() + (step < 0 ? kLineLookCount - 1 : 1)) % kLineLookCount);
            SetStatus("Exact lines are now shown %s", kLineLooks[LineLookIndex()].label);
            break;
        case SetCaption:
            g_captionChoice = (g_captionChoice + (step < 0 ? kCaptionCount - 1 : 1)) % kCaptionCount;
            SetStatus("Dialogue subtitles: %s", kCaptions[g_captionChoice].label);
            break;
        case SetMenuPlace:
            if (step > 0 && g_place.has)
            {
                g_place = MenuPlace();
                SetStatus("The menu is back in its default place and size");
            }
            break;
        default:
            if (which >= SetFirstTrigger && which < SetFirstTrigger + TrigCount) p.disabledTrig ^= 1u << (which - SetFirstTrigger);
        }
        EffectiveSettings();                     // the hearing range's copy for the game's thread, at once
        InterlockedExchange(&g_settingsDirty, 1);
    }
    return "";
}

static const LiveEntry* LiveOf(const std::string& id)   // expects g_lock
{
    auto it = g_liveAt.find(id);
    return it == g_liveAt.end() || it->second >= g_live.size() ? nullptr : &g_live[it->second];
}

// What the Conversations list shows about automatic play, when nothing more urgent is in the column.
// *tone: 1 dim, 2 warning, 3 gold, 4 good.
static void ConvRowAuto(const Conversation& c, char* state, size_t n, bool* warn, int* tone = nullptr)
{
    int t = 1;
    if (state[0]) return;
    for (const Waiting& w : g_dirView.waiting)
        if (w.id == c.id || (c.isRotation && w.rotation == c.id))
        {
            if (w.event)   // a reaction to an event (0.7.11): the short settle is not a hold-up
                sprintf_s(state, n, "%s: %s", w.event == EventInCutscene ? "in the cutscene" : "reaction", w.blockedBy[0] && strcmp(w.blockedBy, kSettleWords) ? w.blockedBy : "about to start");
            else sprintf_s(state, n, "waiting: %s", w.blockedBy[0] ? w.blockedBy : "about to start");
            if (tone) *tone = 3;
            return;
        }
    const int count = c.isRotation ? 0 : PlayedCount(c.id);
    const LiveEntry* live = LiveOf(c.id);
    if (!c.enabled) strcpy_s(state, n, "off (in the web tool)");
    else if (IsDisabledByPlayer(c.id)) strcpy_s(state, n, "off (by you)");
    else
    {
        bool anyAuto = false, anyAvail = false;
        for (int ti = 0; ti < TriggerCount(c); ++ti)
        {
            const int tk = TriggerAt(c, ti).trig;
            if (tk == TrigManual || tk == TrigRotation) continue;
            anyAuto = true;
            if (TriggerAvailable(tk)) anyAvail = true;
        }
        if (anyAuto && !anyAvail && !c.alsoBackup)
        {
            strcpy_s(state, n, "cannot start by itself yet");
            *warn = true;
            t = 2;
        }
        else if (live && live->could)
        {
            if (count) sprintf_s(state, n, "could play now (played %d time%s)", count, count == 1 ? "" : "s");
            else strcpy_s(state, n, "could play now");
            t = 4;
        }
        else if (live) sprintf_s(state, n, "not now: %s", live->why.c_str());
        else if (count) sprintf_s(state, n, "played %d time%s", count, count == 1 ? "" : "s");
    }
    if (tone) *tone = t;
}

// One log line per thing that changed between two readings. This is the record that shows, after
// a play session, whether each value behaves as expected.
static void LogSituationChanges(const Situation& a, const Situation& b)
{
    if (a.inWorld != b.inWorld) Log("situation: %s", b.inWorld ? "in the world" : "no longer in the world (title, loading)");
    if (!b.inWorld && !a.inWorld && a.hasFloor == b.hasFloor) return;
    if (a.playingAs != b.playingAs || a.presentMask != b.presentMask)
    {
        Log("situation: you play %s; with you: %s", b.playingAs == CastNone ? "someone else" : CastName(b.playingAs), CastNames(b.presentMask, b.playingAs).c_str());
        // (0.7.11) who joined or left, and why, with the distance as the game measures it
        if (a.playingAs == b.playingAs)
            for (int c = 0; c < 3; ++c)
            {
                const bool was = (a.presentMask >> c) & 1, is = (b.presentMask >> c) & 1;
                if (was == is || c == b.playingAs) continue;
                // (0.7.13) with the readings that decided: summoned (the game's accompany list), in the world, party, distance
                Log("situation: %s is %s%s%s%s", CastName(c), is ? PresenceWords(b, c).c_str() : ("no longer with you: " + PresenceWords(b, c)).c_str(),
                    b.presNote[c][0] ? " [" : "", b.presNote[c], b.presNote[c][0] ? "]" : "");
            }
    }
    // (0.7.13) a companion who stays away but for another reason (e.g. came near but is not summoned): one line per change of reason
    if (a.playingAs == b.playingAs && b.presenceByGame)
        for (int c = 0; c < 3; ++c)
        {
            if (c == b.playingAs || ((b.presentMask >> c) & 1) || ((a.presentMask >> c) & 1) || a.presWhy[c] == b.presWhy[c]) continue;
            if (b.presWhy[c] == PresNotListed || a.presWhy[c] == PresNotListed) continue;
            Log("situation: %s is not with you: %s%s%s%s", CastName(c), PresenceWords(b, c).c_str(), b.presNote[c][0] ? " [" : "", b.presNote[c],
                b.presNote[c][0] ? "]" : "");
        }
    if (a.hasRegions != b.hasRegions || a.regions != b.regions)
    {
        std::string keys;
        for (uint16_t k : b.regions) keys += (keys.empty() ? "" : " ") + std::to_string(k);
        Log("situation: place %s [%s]", b.hasRegions ? RegionNames(b.regions).c_str() : "cannot be read", keys.c_str());
    }
    // (0.7.13) both fight signals, with what decided them
    if (a.hasBattle != b.hasBattle || a.fightingRaw != b.fightingRaw || a.fightTest != b.fightTest || (a.fightEnemies > 0) != (b.fightEnemies > 0) ||
        (a.fightEnemies < 0) != (b.fightEnemies < 0))
        Log("situation: fight %s - the game's battle test %s, characters in a fight with you nearby %s (%s)",
            !b.hasBattle ? "cannot be read" : b.fightingRaw ? "yes" : "no", b.fightTest < 0 ? "cannot be read" : b.fightTest ? "yes" : "no",
            b.fightEnemies < 0 ? "cannot be read" : std::to_string(b.fightEnemies).c_str(), b.fightHow);
    if (a.hasFloor != b.hasFloor || a.floor != b.floor || a.exclusive != b.exclusive || a.partner != b.partner || a.groupA != b.groupA ||
        a.groupB != b.groupB || a.style != b.style || a.lines != b.lines)
        Log("situation: game talk - lines %u, style %u, floor %llX, exclusive %llX, partner %X, group %X/%X, speaker %X", b.lines, b.style,
            (unsigned long long)b.floor, (unsigned long long)b.exclusive, b.partner, b.groupA, b.groupB, b.speakerKey);
    if (a.hasInspect != b.hasInspect || a.inspecting != b.inspecting) Log("situation: inspecting %s", !b.hasInspect ? "cannot be read" : b.inspecting ? "yes" : "no");
    if (a.hasCutscene != b.hasCutscene || a.cutscene != b.cutscene) Log("situation: scripted-scene value %llX%s", (unsigned long long)b.cutscene, b.hasCutscene ? "" : " (cannot be read)");
    if (a.hasStory != b.hasStory || a.playthrough != b.playthrough || a.storyClock != b.storyClock)
        Log("situation: playthrough %016llx, story progress %u, first quest numbers %llu / %llu%s", (unsigned long long)b.playthrough, b.storyClock,
            (unsigned long long)b.firstQuestTimes[0], (unsigned long long)b.firstQuestTimes[1], b.hasStory ? "" : " (story cannot be read)");
    if (a.hasKnowledge != b.hasKnowledge) Log("situation: knowledge %s", b.hasKnowledge ? "can be read" : "cannot be read");
}
