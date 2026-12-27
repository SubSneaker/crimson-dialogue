// Files shared with the companion web tool (Crimson Dialogue Studio), and the plugin's own settings.
// Included by ui.inc.
//
// Small JSON files in <game program folder>\CrimsonDialogue (CONTRACT.md, contract 2; contract 1 files are still read; before
// 0.4.0 the folder was <game program folder>\CDBanter, see MoveOldExchangeFolder):
//   state.json          written here about once a second: is the plugin ready, who is present,
//                       what it can do, what is playing
//   request.json        written by the tool: "do this now", with a rising number
//   conversations.json  written by the tool: every saved conversation; read here when it changes
//   settings.json       written here: what was chosen in the menu's Settings list
//   memory\<id>.json    written here (auto.inc): what already played in a playthrough, its variables (flags among them)
// Files are replaced in one step (write a .tmp, then rename), so a reader never sees half a file.
// Nothing here ever touches the game's save files.
//
// What the tool can ask for: "say_kind" (a character says a random line of a kind), and, when
// exact lines are available in this game version, "say_line", "play_conversation" and "stop".

static long long g_bridgeLastSeq = 0;      // highest request number already seen
static DWORD g_bridgeLastPoll = 0, g_bridgeLastState = 0;
static volatile LONG g_stateDirty = 1;

struct BridgeRequest
{
    long long seq, contract, kindKey, durMs, value, soundFormat;
    char action[32], speaker[48], lineKey[168], voice[88], convId[48], text[912], flag[48], name[48], cutscene[96], part[64], where[16];
    bool pending, on, valueIsBool;
    DWORD at;
    // (0.8.0) set_var: the value as given - kind (VNone for null, 255 for anything not usable), number, word; hasValue: "value" given
    bool hasValue;
    uint8_t varType;
    double varNum;
    char varWord[840];
    int trigIdx;   // (0.9.2) test_trigger: which start to pretend fired (0 = primary)
};
struct BridgeResult { long long seq; bool has; bool ok; char message[200]; };
static BridgeRequest g_bridgeReq{};        // guarded by g_lock
static BridgeResult g_bridgeResult{};      // guarded by g_lock

static long long NowMs()
{
    FILETIME ft;
    GetSystemTimeAsFileTime(&ft);
    const unsigned long long t = ((unsigned long long)ft.dwHighDateTime << 32) | ft.dwLowDateTime;
    return (long long)((t - 116444736000000000ull) / 10000ull);
}

static std::wstring BridgePath(const wchar_t* name)
{
    return std::wstring(g_bridgeDir) + L"\\" + name;
}

// Reads a whole file (up to 64 MB: 10,000 conversations with their lines fit easily). False when it is
// missing, too big, or being replaced right now.
static bool ReadFileAll(const std::wstring& path, std::string& out)
{
    HANDLE h = CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr, OPEN_EXISTING, 0, nullptr);
    if (h == INVALID_HANDLE_VALUE) return false;
    LARGE_INTEGER size{};
    bool ok = GetFileSizeEx(h, &size) && size.QuadPart <= 64 * 1024 * 1024;
    if (ok)
    {
        out.resize((size_t)size.QuadPart);
        DWORD n = 0;
        ok = out.empty() || (ReadFile(h, &out[0], (DWORD)out.size(), &n, nullptr) && n == out.size());
    }
    CloseHandle(h);
    return ok;
}

static bool WriteFileAtomic(const wchar_t* name, const std::string& data)
{
    const std::wstring target = BridgePath(name), tmp = target + L".tmp";
    HANDLE h = CreateFileW(tmp.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (h == INVALID_HANDLE_VALUE) return false;
    DWORD n = 0;
    const BOOL ok = WriteFile(h, data.data(), (DWORD)data.size(), &n, nullptr);
    CloseHandle(h);
    if (!ok || n != data.size()) return false;
    return MoveFileExW(tmp.c_str(), target.c_str(), MOVEFILE_REPLACE_EXISTING) != 0;   // fails harmlessly while a reader has it open
}

// ---- the plugin's own settings ---------------------------------------------------------------

static void LoadSettings()
{
    g_captionChoice = 0;
    std::string text;
    JVal root;
    if (!ReadFileAll(BridgePath(L"settings.json"), text) || !JsonParse(text, root) || root.type != JVal::TObj) return;
    InterlockedExchange(&g_lineLook, ClampInt(root.Int("lineLook", 0), 0, kLineLookCount - 1));
    const auto caption = root.Str("captionLanguage");
    for (int i = 1; i < kCaptionCount; ++i)
        if (caption == kCaptions[i].code) g_captionChoice = i;
    Guard lk(g_lock);
    PlayerSettings p;
    if (const JVal* v = root.Get("autoPlay")) { p.hasAutoPlay = v->type == JVal::TBool; p.v.autoPlay = v->b; }
    if (root.Get("quietAfterGameTalkSeconds")) { p.hasQuiet = true; p.v.quietSec = ClampInt(root.Int("quietAfterGameTalkSeconds"), 0, 120); }
    if (root.Get("quietAfterLoadSeconds")) { p.hasLoadQuiet = true; p.v.loadQuietSec = ClampInt(root.Int("quietAfterLoadSeconds"), 5, 600); }
    if (root.Get("minGapSeconds")) { p.hasGap = true; p.v.minGapSec = ClampInt(root.Int("minGapSeconds"), 0, 3600); }
    if (root.Get("waitForOpeningSeconds")) { p.hasWait = true; p.v.waitSec = ClampInt(root.Int("waitForOpeningSeconds"), 0, 300); }
    if (root.Get("combatOverSeconds")) { p.hasCombatOver = true; p.v.combatOverSec = ClampInt(root.Int("combatOverSeconds"), 2, 60); }
    if (root.Get("chanceScalePercent")) { p.hasChance = true; p.v.chanceScale = ClampInt(root.Int("chanceScalePercent"), 0, 300); }
    if (root.Get("replayCutOffWithinSeconds")) { p.hasReplayCut = true; p.v.replayCutSec = ClampInt(root.Int("replayCutOffWithinSeconds"), 0, 600); }
    if (root.Get("hearingRangeMeters"))
    {
        p.hasHearRange = true;
        p.v.hearRangeM = ClampInt(root.Int("hearingRangeMeters"), layout::kHearRangeMinM, layout::kHearRangeMaxM);
    }
    for (const JVal& v : root.List("disabled"))
        if (v.type == JVal::TStr && !v.s.empty() && v.s.size() <= 40 && p.disabled.size() < 10000) p.disabled.push_back(v.s);
    for (const JVal& v : root.List("disabledTriggers"))
        for (int t = 0; t < TrigCount; ++t)
            if (v.type == JVal::TStr && v.s == kTrigNames[t]) p.disabledTrig |= 1u << t;
    g_player = p;
    EffectiveSettings();                         // the hearing range's copy for the game's thread
    // where the player put the menu (all four, or none)
    MenuPlace place;
    if (root.Get("menuLeft") && root.Get("menuTop") && root.Get("menuWidth") && root.Get("menuHeight"))
    {
        place.has = true;
        place.left = ClampInt(root.Int("menuLeft"), -10000, 10000);
        place.top = ClampInt(root.Int("menuTop"), -10000, 10000);
        place.width = ClampInt(root.Int("menuWidth"), kMinW, 10000);
        place.height = ClampInt(root.Int("menuHeight"), kMinH, 10000);
    }
    g_place = place;
}

// Only what the player changed is written; the rest follows the web tool's defaults.
static void SaveSettings()
{
    if (!g_bridgeDir[0]) return;
    std::string out;
    {
        Guard lk(g_lock);
        const PlayerSettings& p = g_player;
        out = "{\"contract\": 2, \"lineLook\": " + std::to_string((long)g_lineLook);
        if (g_captionChoice) out += ", \"captionLanguage\": " + JsonQuote(kCaptions[g_captionChoice].code);
        if (p.hasAutoPlay) out += std::string(", \"autoPlay\": ") + (p.v.autoPlay ? "true" : "false");
        if (p.hasQuiet) out += ", \"quietAfterGameTalkSeconds\": " + std::to_string(p.v.quietSec);
        if (p.hasLoadQuiet) out += ", \"quietAfterLoadSeconds\": " + std::to_string(p.v.loadQuietSec);
        if (p.hasGap) out += ", \"minGapSeconds\": " + std::to_string(p.v.minGapSec);
        if (p.hasWait) out += ", \"waitForOpeningSeconds\": " + std::to_string(p.v.waitSec);
        if (p.hasCombatOver) out += ", \"combatOverSeconds\": " + std::to_string(p.v.combatOverSec);
        if (p.hasChance) out += ", \"chanceScalePercent\": " + std::to_string(p.v.chanceScale);
        if (p.hasReplayCut) out += ", \"replayCutOffWithinSeconds\": " + std::to_string(p.v.replayCutSec);
        if (p.hasHearRange) out += ", \"hearingRangeMeters\": " + std::to_string(p.v.hearRangeM);
        out += ", \"disabled\": [";
        for (size_t i = 0; i < p.disabled.size(); ++i) out += (i ? ", " : "") + JsonQuote(p.disabled[i]);
        out += "], \"disabledTriggers\": [";
        bool first = true;
        for (int t = 0; t < TrigCount; ++t)
            if (p.disabledTrig & (1u << t))
            {
                out += std::string(first ? "" : ", ") + "\"" + kTrigNames[t] + "\"";
                first = false;
            }
        out += "]";
        if (g_place.has)
            out += ", \"menuLeft\": " + std::to_string(g_place.left) + ", \"menuTop\": " + std::to_string(g_place.top) + ", \"menuWidth\": " +
                   std::to_string(g_place.width) + ", \"menuHeight\": " + std::to_string(g_place.height);
        out += "}\n";
    }
    WriteFileAtomic(L"settings.json", out);
}

// ---- conversations from the web tool ---------------------------------------------------------

static DWORD g_convsLastCheck = 0;
static FILETIME g_convsStamp{};
static DWORD g_convsSize = 0;
static bool g_convsSeen = false;

// The player ASI ships the Studio export as read-only data. Studio always wins when
// its file exists, including an intentionally empty list. Never seed the user's
// folder with a copy: that would hide pack updates on the next plugin upgrade.
extern "C" IMAGE_DOS_HEADER __ImageBase;
static bool OriginalDialogue(std::string& text)
{
    HMODULE mod = reinterpret_cast<HMODULE>(&__ImageBase);
    HRSRC entry = FindResourceW(mod, MAKEINTRESOURCEW(101), MAKEINTRESOURCEW(10)); // RT_RCDATA
    if (!entry) return false; // Ordinary development builds have no bundled pack.
    DWORD bytes = SizeofResource(mod, entry);
    HGLOBAL data = LoadResource(mod, entry);
    const char* json = data ? static_cast<const char*>(LockResource(data)) : nullptr;
    if (!json || !bytes || bytes > 64u * 1024 * 1024) return false;
    text.assign(json, bytes);
    return true;
}

// Looks whether conversations.json changed and reads it again if so. Cheap: one look a second.
static void LoadConversations(bool force)
{
    if (!g_bridgeDir[0]) return;
    const DWORD now = GetTickCount();
    if (!force && now - g_convsLastCheck < 1000) return;
    g_convsLastCheck = now;
    const std::wstring path = BridgePath(L"conversations.json");
    WIN32_FILE_ATTRIBUTE_DATA fa{};
    const bool exists = GetFileAttributesExW(path.c_str(), GetFileExInfoStandard, &fa) != 0;
    if (!exists && GetLastError() != ERROR_FILE_NOT_FOUND && GetLastError() != ERROR_PATH_NOT_FOUND)
        return; // Temporary access errors must not switch a custom installation to defaults.
    const bool same = exists == g_convsSeen && (!exists || (CompareFileTime(&fa.ftLastWriteTime, &g_convsStamp) == 0 && fa.nFileSizeLow == g_convsSize));
    if (same && !force) return;
    std::vector<Conversation> list, rotations;
    std::vector<Area> areas;
    AutoSettings defaults;
    char why[200] = {};
    bool good = true;
    std::string text;
    const bool original = !exists && OriginalDialogue(text);
    if (exists || original)
    {
        if (exists && !ReadFileAll(path, text)) return;   // being replaced right now: look again next time
        good = ParseConversations(text, list, why, sizeof(why), &defaults, &areas, &rotations);
    }
    g_convsSeen = exists;
    g_convsStamp = fa.ftLastWriteTime;
    g_convsSize = fa.nFileSizeLow;
    int count;
    {
        Guard lk(g_lock);
        if (good)                       // an unreadable file leaves the conversations we already have
        {
            g_convs.swap(list);
            g_rotations.swap(rotations);
            g_areas.swap(areas);
            g_fileDefaults = defaults;
            EffectiveSettings();                 // the hearing range's copy for the game's thread
        }
        strcpy_s(g_convsProblem, why);
        count = (int)g_convs.size();
        ClampSelection();
    }
    g_convsLoadedMs = NowMs();
    InterlockedIncrement(&g_convsVersion);
    if (good)
    {
        Guard lk(g_lock);
        Log("conversations: %d read from %s (%d rotations, %d drawn areas)", count,
            original ? "the built-in Original Pack" : (exists ? "the web tool's file" : "no pack"),
            (int)g_rotations.size(), (int)g_areas.size());
    }
    else Log("conversations: the file could not be used (%s); keeping the %d already read", why, count);
    InterlockedExchange(&g_stateDirty, 1);
    MarkDirty();
}

// ---- state for the web tool ------------------------------------------------------------------

static std::string JsonEscape(const char* s)
{
    const std::string q = JsonQuote(s);
    return q.substr(1, q.size() - 2);
}

static std::string JsonList(const std::vector<std::string>& items)
{
    std::string out = "[";
    for (size_t i = 0; i < items.size(); ++i) out += (i ? "," : "") + JsonQuote(items[i]);
    return out + "]";
}

static void WriteState()
{
    std::string heard = "[", scenesSeen = "[", cutsSeen = "[";
    std::string speakers, playing = "null", cutOff = "null", now = "null", playthrough = "null", settings, waiting = "[", recent = "[";
    BridgeResult res;
    char problem[200] = {}, status[200] = {}, convProblem[200] = {};
    int convCount, rotCount, areaCount;
    // (0.8.0) "branching": branch blocks, a line's "only if" and changes, a dialogue's changes, the "var" and "played"
    // conditions, and variables kept per playthrough (CONTRACT.md 6k) - what the dialogues file says is understood in any
    // game version
    std::vector<std::string> supports = {"say_kind", "branching"};
    if (g_line.ready)
    {
        for (const char* w : {"say_line", "play_conversation", "stop"}) supports.push_back(w);
        if (g_line.fnPush) supports.push_back("sound_format");
        // 0.7.6: CDBanter can tell when the game is paused / in a menu / on the map / loading and holds then (now.hold), and a
        // dialogue's next line waits until the game is done with the one before (playing.state)
        if (g_holdApi.clock || g_holdApi.menu || g_holdApi.map || g_holdApi.load) supports.push_back("hold");
        if (g_holdApi.lines) supports.push_back("follow_lines");
        // 0.5.0 (CONTRACT.md 6s): a dialogue starts when someone in the game says something, may take that line's place, and may be
        // spoken by the one who said it
        // 0.6.0 (CONTRACT.md 6x): a dialogue said while a cutscene plays, at a moment counted from one of its lines
        if (g_holdApi.lines && g_sense.resolved && TriggerAvailable(TrigInCutscene)) supports.push_back("trigger:in_cutscene");
        if (g_holdApi.lines && g_sense.resolved)
            for (const char* w : {"trigger:line_heard", "trigger:line_heard:stop", "trigger:line_heard:story", "speaker:heard"}) supports.push_back(w);
        // 0.7.7: the game's own talk (a cutscene, a scripted scene or talk, a talk with someone, a quest talk, inspecting, a story
        // line) holds the same way (now.hold.kind "talk")
        if (g_sense.resolved && g_sense.floor) supports.push_back("hold_talk");
        // 0.7.8: a dialogue the game's own talk cut off plays again from its first line, or is skipped this time without
        // counting as played (setting replayCutOffWithinSeconds; state.json cutOff; plays result "cutOff")
        if (g_sense.resolved && g_sense.floor) supports.push_back("replay_cut_off");
        // 0.7.12: CDBanter's lines carry their own hearing range (setting hearingRangeMeters); without it the game's 10 m applies
        if (g_line.ownRange) supports.push_back("hearing_range");
        if (g_sense.resolved)
            for (const char* w : {"set_flag", "set_var", "reset_played", "set_setting", "test_trigger"}) supports.push_back(w);
        SenseSupports(supports);
        // 0.6.0 (CONTRACT.md 6za): a cutscene can be played in the running game to try it out
        if (g_playApi.ready) supports.push_back("play_cutscene");
    }
    {
        Guard lk(g_lock);
        for (const Speaker& sp : g_speakers)
        {
            char item[200];
            sprintf_s(item, "%s{\"id\":\"%u\",\"name\":\"%s\",\"controlled\":%s,\"canSpeak\":%s}", speakers.empty() ? "" : ",", sp.key,
                      sp.contractName, sp.controlled ? "true" : "false", sp.ai ? "true" : "false");
            speakers += item;
        }
        res = g_bridgeResult;
        if (!g.ready) strcpy_s(problem, g.problem);
        else if (g_speakers.empty()) strcpy_s(problem, g_listProblem);
        strcpy_s(status, g_status);
        strcpy_s(convProblem, g_convsProblem);
        convCount = (int)g_convs.size();
        rotCount = (int)g_rotations.size();
        areaCount = (int)g_areas.size();
        for (const SceneSeen& x : g_sceneSeen)
            scenesSeen += std::string(scenesSeen.size() > 1 ? "," : "") + "{\"key\":" + JsonQuote(kScenes[x.scene].scene) + ",\"name\":" +
                          JsonQuote(kScenes[x.scene].name) + ",\"ms\":" + std::to_string(x.ms) + ",\"running\":" + (x.running ? "true" : "false") + "}";
        for (const CutSeen& x : g_cutSeen)
            cutsSeen += std::string(cutsSeen.size() > 1 ? "," : "") + "{\"key\":" + JsonQuote(x.key) + ",\"ms\":" + std::to_string(x.ms) + "}";
        for (size_t i = 0; i < g_heardLog.size(); ++i)
        {
            const HeardLine& h = g_heardLog[i];
            char nums[200];
            sprintf_s(nums, "%s{\"number\":%u,\"secondsAgo\":%lu,\"character\":%u,\"remark\":%s,\"fighting\":%s,\"canAnswer\":%s,\"distance\":", i ? "," : "", h.number,
                      (ConvNow() - h.at) / 1000, h.character, h.style == layout::kStyleAmbient ? "true" : "false", h.fighting ? "true" : "false", h.key ? "true" : "false");
            heard += nums;
            sprintf_s(nums, "%.1f", h.distance);
            heard += (h.distance < 0 ? std::string("null") : std::string(nums)) + ",\"file\":" + JsonQuote(h.file) + ",\"name\":" + JsonQuote(h.name) + ",\"text\":" + JsonQuote(h.text) + "}";
        }
        if (g_play.active)
        {
            // state (0.7.6): "next" = waiting to say line `line`, "saying" = the game is saying line `line`, "onHold" = the game
            // holds (holdWhy says why); a held dialogue goes on when the game does
            const int total = (int)g_play.conv.steps.size();
            const int line = std::min(g_play.step + (g_play.following ? 0 : 1), total);
            playing = "{\"id\":" + JsonQuote(g_play.conv.id) + ",\"name\":" + JsonQuote(g_play.conv.name) + ",\"line\":" + std::to_string(line) +
                      ",\"of\":" + std::to_string(total) + ",\"state\":\"" + (g_play.holding ? "onHold" : g_play.following ? "saying" : "next") +
                      "\",\"holdWhy\":" + (g_play.holding ? JsonQuote(HoldWords(g_play.holdWhy)) : std::string("null")) +
                      // 0.7.11: the game refusing the line (play seconds so far, its reason); trying = no line taken yet (it holds nothing back)
                      ",\"refusedSeconds\":" + (g_play.refusing ? std::to_string(g_play.refuseMs / 1000) : std::string("null")) +
                      ",\"refusedWhy\":" + (g_play.refusing ? JsonQuote(g_play.refuseWhy) : std::string("null")) +
                      ",\"tryingToStart\":" + (PlayTrying() ? "true" : "false") +
                      // 0.8.0: the path of the line being said or coming next, in the web tool's words of the file (CONTRACT.md 6k)
                      ",\"path\":" + JsonQuote(line >= 1 && line <= total ? g_play.conv.steps[line - 1].path : std::string()) + "}";
        }
        if (g_cut.active)
        {
            // 0.7.8: a dialogue the game's own talk cut off, waiting to be played again from its first line or skipped this time
            char nums[200];
            sprintf_s(nums, ",\"line\":%d,\"of\":%d,\"interruptedSeconds\":%lu,\"limitSeconds\":%d,\"willSkip\":%s,\"state\":\"%s\"", g_cut.line, g_cut.total,
                      g_cut.talkMs / 1000, g_cut.limitSec, g_cut.tooLong ? "true" : "false",
                      g_cut.tooLong ? "skipping" : g_cut.phase == CutQuietTime ? "quietTime" : g_cut.phase == CutWaitQuiet ? "waitingForQuiet" : "waitingForGame");
            cutOff = "{\"id\":" + JsonQuote(g_cut.conv.id) + ",\"name\":" + JsonQuote(g_cut.conv.name) + ",\"how\":\"" + kHowKeys[g_cut.how] + "\",\"by\":" +
                     JsonQuote(CutByWords(g_cut.talk)) + nums + ",\"text\":" + JsonQuote(CutOffWords()) + "}";
        }
        if (g_sense.resolved)
        {
            const Situation& s = g_now;
            auto castName = [](int cast) -> std::string {
                for (const KnownCharacter& k : kKnown)
                    if (k.cast == cast) return std::string("\"") + k.contractName + "\"";
                return "null";
            };
            std::string present = "[", regions = "null", pos = "null";
            for (const KnownCharacter& k : kKnown)
                if (s.presentMask & (1u << k.cast)) present += std::string(present.size() > 1 ? "," : "") + "\"" + k.contractName + "\"";
            present += "]";
            if (s.hasRegions)
            {
                regions = "[";
                for (size_t i = 0; i < s.regions.size(); ++i) regions += (i ? "," : "") + std::to_string(s.regions[i]);
                regions += "]";
            }
            char buf[200];
            if (s.hasPos)
            {
                sprintf_s(buf, "[%.1f,%.1f,%.1f]", s.pos[0], s.pos[1], s.pos[2]);
                pos = buf;
            }
            std::string time = "null", weather = "null";
            if (s.inWorld && s.hasTime)
            {
                sprintf_s(buf, "{\"text\":\"%s\",\"minutes\":%u,\"phase\":\"%s\",\"day\":%u,\"standsStill\":%s,\"fixedHere\":%s}", ClockText(s.timeMin).c_str(),
                          s.timeMin, kDayPhases[DayPhaseOf(s.timeMin)].key, s.gameDay, s.timeStill ? "true" : "false", s.timeFixed ? "true" : "false");
                time = buf;
            }
            if (g_dirView.weatherKnown)
            {
                std::vector<std::string> kinds;
                for (int i = 0; i < kWeatherKindCount; ++i)
                    if (g_dirView.weather & (1u << i)) kinds.push_back(kWeatherKinds[i].key);
                weather = "{\"kinds\":" + JsonList(kinds) + ",\"changing\":" + (g_dirView.weatherChanging ? "true" : "false") + ",\"forSeconds\":" +
                          std::to_string(g_dirView.weatherForSec) + "}";
            }
            // the body temperature of the character steered, as it counts (after the 5-second hold); null when not known right now
            std::string temperature = "null";
            if (g_dirView.tempKnown && g_dirView.temp >= 0 && g_dirView.temp < kTempStageCount)
                temperature = std::string("{\"stage\":\"") + kTempStages[g_dirView.temp].key + "\",\"changing\":" + (g_dirView.tempChanging ? "true" : "false") +
                              ",\"forSeconds\":" + std::to_string(g_dirView.tempForSec) + "}";
            // a Visione memory playing now, and the last one watched since the game was started or a save was loaded (0.7.9; forgotten on loading from 0.7.10, visione.inc); null when none / not readable
            std::string visione = "null", lastVisione = "null";
            const VisioneView& vv = g_visView;
            if (vv.watching)
                visione = std::string("{\"watching\":true,\"key\":") + (vv.mem >= 0 ? JsonQuote(VisioneScene(vv.mem)) : "null") + ",\"name\":" +
                          (vv.mem >= 0 ? JsonQuote(VisioneName(vv.mem)) : "null") + ",\"forSeconds\":" + std::to_string(vv.seconds) + ",\"linesSaid\":" +
                          std::to_string(vv.linesSeen) + ",\"lines\":" + (vv.mem >= 0 ? std::to_string(kVisioneMemories[vv.mem].lines) : "null") + "}";
            if (vv.hasLast)
                lastVisione = std::string("{\"key\":") + (vv.lastMem >= 0 ? JsonQuote(VisioneScene(vv.lastMem)) : "null") + ",\"name\":" +
                              (vv.lastMem >= 0 ? JsonQuote(VisioneName(vv.lastMem)) : "null") + ",\"toTheEnd\":" + (vv.lastToEnd ? "true" : "false") +
                              ",\"skippedWhy\":" + JsonQuote(vv.lastWhy) + ",\"seconds\":" + std::to_string(vv.lastSec) + ",\"linesSaid\":" +
                              std::to_string(vv.lastLines) + ",\"lines\":" + std::to_string(vv.lastTotal) + ",\"endedSecondsAgo\":" +
                              std::to_string((ConvNow() - vv.lastEndedAt) / 1000) + "}";
            // the scenes of the game that run here or were over a moment ago (0.5.0, scene.inc); null when they cannot be read now
            std::string scenes = "null";
            if (s.inWorld && s.hasScenes)
            {
                scenes = "[";
                for (const SceneNow& x : s.scenes)
                {
                    if (!SceneCounts(x)) continue;
                    scenes += std::string(scenes.size() > 1 ? "," : "") + "{\"key\":" + JsonQuote(kScenes[x.scene].scene) + ",\"name\":" + JsonQuote(kScenes[x.scene].name) +
                              ",\"running\":" + (x.now ? "true" : "false") + ",\"hasYou\":" + (x.hasYou ? "true" : "false") + ",\"meters\":" +
                              (x.meters < 0 ? std::string("null") : std::to_string((int)x.meters)) + ",\"overSeconds\":" +
                              (x.now ? std::string("null") : std::to_string(x.overSec)) + "}";
                }
                scenes += "]";
            }
            // the cutscene of the story that plays now (0.6.0, CONTRACT.md 6x), null when none does or it is not one of the table
            std::string cutscene = "null";
            if (s.inWorld && s.cut.scene >= 0)
            {
                char secs[32];
                sprintf_s(secs, "%.1f", s.cut.seconds);
                cutscene = "{\"key\":" + JsonQuote(CutKey(s.cut.scene, s.cut.which)) + ",\"sure\":" + (s.cut.sure ? "true" : "false") + ",\"seconds\":" + secs + "}";
            }
            std::string coming = "[";
            for (size_t i = 0; i < g_coming.size() && i < 500; ++i)
            {
                const ComingRow& c = g_coming[i];
                coming += std::string(i ? "," : "") + "{\"id\":" + JsonQuote(c.id) + ",\"name\":" + JsonQuote(c.name) + ",\"isRotation\":" +
                          (c.rotation ? "true" : "false") + ",\"text\":" + JsonQuote(c.text) + ",\"inSeconds\":" + (c.inSec >= 0 ? std::to_string(c.inSec) : "null") + "}";
            }
            coming += "]";
            const std::string heldBack = g_comingHold.empty() ? "null" : JsonQuote(g_comingHold);
            const bool holding = s.inWorld && s.holding;
            const bool inPlay = s.inWorld && !holding;
            const char* why = !s.inWorld ? "not in the world" : holding ? HoldWords(s.holdWhy) : "";
            // the game paused / in a menu / on the map / loading (0.7.6, hold.inc), or its own talk (0.7.7): null while no way of
            // telling the first has proved itself yet and the game is not talking
            std::string hold = "null";
            if (s.holdKnown || holding)
            {
                char hb[160];
                sprintf_s(hb, "%.2f", s.worldRate);
                std::string sig = std::string("{\"worldClock\":") + (s.worldClock < 0 ? "null" : s.worldClock ? "\"running\"" : "\"still\"") +
                                  ",\"worldRate\":" + (s.worldClock < 0 || s.worldRate < 0 ? std::string("null") : std::string(hb));
                sprintf_s(hb, "%.2f", s.uiScale);
                sig += std::string(",\"menuTimeScale\":") + (s.uiScale < 0 ? std::string("null") : std::string(hb)) + ",\"mapOpen\":" +
                       (s.mapOpen < 0 ? "null" : s.mapOpen ? "true" : "false") + ",\"loadingStep\":" + (s.loadStep < 0 ? std::string("null") : std::to_string(s.loadStep)) +
                       ",\"gameWindowInFront\":" + (s.front ? "true" : "false") + "}";
                hold = std::string("{\"holding\":") + (holding ? "true" : "false") + ",\"why\":" + JsonQuote(holding ? HoldWords(s.holdWhy) : "") +
                       ",\"whyKey\":" + JsonQuote(holding ? kHoldKeys[s.holdWhy] : "") + ",\"kind\":\"" + (!holding ? "" : s.holdStill ? "still" : "talk") +
                       "\",\"forSeconds\":" + std::to_string(s.inWorld ? s.holdForSec : 0) + ",\"signals\":" + sig + "}";
            }
            now = std::string("{\"inPlay\":") + (inPlay ? "true" : "false") + ",\"why\":" + JsonQuote(why) + ",\"playingAs\":" +
                  (s.inWorld ? castName(s.playingAs) : "null") + ",\"present\":" + present + ",\"position\":" + pos + ",\"regions\":" + regions +
                  ",\"combat\":" + (s.hasBattle ? (g_dirView.inFight ? "true" : "false") : "null") + ",\"gameTalking\":" +
                  (s.hasFloor ? (g_dirView.talkWhy[0] ? "true" : "false") : "null") + ",\"gameTalkingWhy\":" + JsonQuote(g_dirView.talkWhy) +
                  ",\"quietForSeconds\":" + std::to_string(g_dirView.quietForSec) + ",\"inspecting\":" +
                  (s.hasInspect ? (s.inspecting ? "true" : "false") : "null") + ",\"hold\":" + hold + ",\"areas\":" + JsonList(g_dirView.areaIds) + ",\"time\":" + time +
                  ",\"weather\":" + weather + ",\"temperature\":" + temperature + ",\"visione\":" + visione + ",\"lastVisione\":" + lastVisione + ",\"scenes\":" + scenes +
                  ",\"cutscene\":" + cutscene +
                  ",\"comingUp\":" + coming + ",\"heldBack\":" + heldBack + "}";
            if (s.hasStory && s.playthrough)
            {
                sprintf_s(buf, "{\"id\":\"%016llx\",\"clock\":%u,\"memoryFile\":\"memory\\\\%016llx.json\"}", (unsigned long long)s.playthrough, s.storyClock,
                          (unsigned long long)s.playthrough);
                playthrough = buf;
            }
            for (size_t i = 0; i < g_dirView.waiting.size(); ++i)
            {
                const Waiting& w = g_dirView.waiting[i];
                waiting += std::string(i ? "," : "") + "{\"id\":" + JsonQuote(w.id) + ",\"name\":" + JsonQuote(w.name) + ",\"forSeconds\":" +
                           std::to_string((PlayClockNow() - w.firedAt) / 1000) + ",\"blockedBy\":" + JsonQuote(w.blockedBy) +
                           ",\"reactionTo\":" + (w.event ? JsonQuote(w.eventWhat) : std::string("null")) + "}";
            }
            for (size_t i = 0; i < g_dirView.recent.size(); ++i)
            {
                const Decision& d = g_dirView.recent[i];
                recent += std::string(i ? "," : "") + "{\"ms\":" + std::to_string(d.ms) + ",\"id\":" + JsonQuote(d.id) + ",\"name\":" + JsonQuote(d.name) +
                          ",\"what\":" + JsonQuote(d.what) + "}";
            }
        }
        const AutoSettings e = EffectiveSettings();
        settings = std::string("{\"autoPlay\":") + (e.autoPlay ? "true" : "false") + ",\"quietAfterGameTalkSeconds\":" + std::to_string(e.quietSec) +
                   ",\"quietAfterLoadSeconds\":" + std::to_string(e.loadQuietSec) +
                   ",\"minGapSeconds\":" + std::to_string(e.minGapSec) + ",\"waitForOpeningSeconds\":" + std::to_string(e.waitSec) +
                   ",\"combatOverSeconds\":" + std::to_string(e.combatOverSec) + ",\"chanceScalePercent\":" + std::to_string(e.chanceScale) +
                   ",\"replayCutOffWithinSeconds\":" + std::to_string(e.replayCutSec) + ",\"hearingRangeMeters\":" + std::to_string(e.hearRangeM) +
                   ",\"lineLook\":" + std::to_string((long)g_lineLook) + ",\"disabled\":" + JsonList(g_player.disabled) + "}";
    }
    waiting += "]";
    recent += "]";
    char head[400];
    sprintf_s(head, "{\"contract\":2,\"plugin\":\"" CD_VERSION "\",\"updatedMs\":%lld,\"gameBuild\":\"%s\",\"ready\":%s,\"problem\":\"%s\",", NowMs(),
              KnownBuildName(g_timestamp) ? KnownBuildName(g_timestamp) : "unknown", g.ready ? "true" : "false", JsonEscape(problem).c_str());
    std::string out = head;
    out += "\"supports\":" + JsonList(supports) + ",";
    out += std::string("\"exactLines\":{\"ready\":") + (g_line.ready ? "true" : "false") + ",\"problem\":" + JsonQuote(g_line.ready ? "" : g_line.problem) + "},";
    out += "\"conversations\":{\"count\":" + std::to_string(convCount) + ",\"rotations\":" + std::to_string(rotCount) + ",\"areas\":" +
           std::to_string(areaCount) + ",\"problem\":" + JsonQuote(convProblem) + "},";
    out += "\"playing\":" + playing + ",\"cutOff\":" + cutOff + ",\"status\":" + JsonQuote(status) + ",";
    out += "\"now\":" + now + ",\"playthrough\":" + playthrough + ",\"settings\":" + settings + ",\"waiting\":" + waiting + ",\"recent\":" + recent + ",";
    {
        Guard lk(g_lock);
        out += "\"cutsceneTest\":" + TestJson() + ",";
    }
    out += "\"heard\":" + heard + "],\"scenesSeen\":" + scenesSeen + "],\"cutscenesSeen\":" + cutsSeen + "],";
    out += "\"speakers\":[" + speakers + "],\"lastRequest\":";
    if (res.has)
    {
        char lr[320];
        sprintf_s(lr, "{\"seq\":%lld,\"ok\":%s,\"message\":\"%s\"}", res.seq, res.ok ? "true" : "false", JsonEscape(res.message).c_str());
        out += lr;
    }
    else out += "null";
    out += "}\n";
    WriteFileAtomic(L"state.json", out);
}

// ---- requests from the web tool --------------------------------------------------------------

// Carries out the waiting request, if there is one. Background thread (BridgeTick). The only part that
// needs the game's thread, saying a kind of line, is handed to it as a job (input.inc); if that thread
// does not take it within 0.3 s it is done here instead. Exact lines and conversations are only
// started here; their steps always run on the game's thread.
static void BridgeHandle()
{
    BridgeRequest rq;
    {
        Guard lk(g_lock);
        if (!g_bridgeReq.pending) return;
        rq = g_bridgeReq;
        g_bridgeReq.pending = false;
    }
    char msg[200] = {};
    bool ok = false;
    if (rq.contract != 1 && rq.contract != 2) sprintf_s(msg, "The web tool speaks bridge version %lld, this plugin speaks versions 1 and 2", rq.contract);
    else if (!g.ready) sprintf_s(msg, "The plugin is not ready: %s", g.problem);
    else if (!strcmp(rq.action, "say_kind"))
    {
        Speaker sp;
        bool found = false;
        {
            Guard lk(g_lock);
            if (const Speaker* s = FindSpeakerFor(rq.speaker))
            {
                sp = *s;
                found = true;
            }
        }
        const char* kindName = nullptr;
        for (const BarkType& t : kBarkTypes)
            if (t.key == (uint32_t)rq.kindKey) kindName = t.name;
        GameJob* j = found && kindName ? JobAlloc(JobSayKind) : nullptr;
        if (!found) sprintf_s(msg, "Speaker '%s' is not in the world right now", rq.speaker);
        else if (!kindName) sprintf_s(msg, "Unknown kind of line (%lld)", rq.kindKey);
        else if (!j) strcpy_s(msg, "Busy: too many requests for the game at once; try again");
        else
        {
            j->sp = sp;
            j->bark = CastBark{(uint32_t)rq.kindKey, kindName, 0, ""};
            if (!JobPost(j) && JobTake(j)) JobRun(j);   // no game thread to hand it to: do it here
            if (JobWait(j, 3000, 300))
            {
                ok = j->result == 1;
                strcpy_s(msg, j->why);
                JobFree(j);
            }
            else
            {
                strcpy_s(msg, "The game did not answer in time");
                if (!JobCancel(j))
                {
                    Guard lk(g_lock);
                    g_orphanJobs.push_back(j);
                }
            }
        }
    }
    else if (!strcmp(rq.action, "say_line"))
    {
        if (!rq.lineKey[0]) strcpy_s(msg, "No line was named");
        else if (!rq.voice[0]) strcpy_s(msg, "The web tool did not say which voice file to use (restart the web tool to update it)");
        else ok = ConvStartLine(rq.speaker, rq.voice, rq.lineKey, rq.text, (int)rq.durMs, msg, sizeof(msg), (int)rq.soundFormat);
    }
    else if (!strcmp(rq.action, "play_conversation")) ok = ConvStart(rq.convId, msg, sizeof(msg), HowTool);
    else if (!strcmp(rq.action, "stop"))
    {
        strcpy_s(msg, ConvStop("asked by the web tool") ? "Stopped" : "Nothing was playing");
        ok = true;
    }
    else if (!strcmp(rq.action, "set_flag"))
    {
        if (!FlagNameOk(rq.flag)) strcpy_s(msg, "That is not a usable flag name (letters, digits, _ - . up to 40)");
        else
        {
            Guard lk(g_lock);
            SetFlag(rq.flag, rq.on);
            sprintf_s(msg, "Flag %s is now %s%s", rq.flag, rq.on ? "on" : "off", g_mem.playthrough ? "" : " (for this session only: the playthrough is not recognised)");
            ok = true;
        }
    }
    else if (!strcmp(rq.action, "set_var"))
    {
        // (0.8.0, CONTRACT.md 6k) a variable gets a value in the current playthrough (null = cleared), like a change made by a line
        VarValue v;
        v.t = rq.varType;
        v.n = rq.varNum;
        v.s = rq.varWord;
        if (!FlagNameOk(rq.name)) strcpy_s(msg, "That is not a usable variable name (letters, digits, _ - . up to 40)");
        else if (!rq.hasValue || rq.varType == 255 || (v.t == VNum && !(std::isfinite(v.n) && fabs(v.n) <= kVarNumMax)) ||
                 (v.t == VWord && (v.s.empty() || Utf8Chars(v.s) > kVarWordMax || v.s.find_first_not_of(" \t\r\n") == std::string::npos)))
            strcpy_s(msg, "Give a number, a word (up to 200 characters) or yes; or nothing (null) to clear it");
        else
        {
            Guard lk(g_lock);
            const VarValue before = VarNow(rq.name);
            if (!SetVar(rq.name, v)) sprintf_s(msg, "Variable %s could not be kept: too many variables in this playthrough", rq.name);
            else
            {
                const std::string now = v.t == VNone ? std::string("cleared (no value)") : "now " + VarWords(v);
                sprintf_s(msg, "Variable %s is %s (was %s)%s", rq.name, now.c_str(), VarWords(before).c_str(),
                          g_mem.playthrough ? "" : " - for this session only: the playthrough is not recognised");
                ok = true;
            }
        }
    }
    else if (!strcmp(rq.action, "reset_played"))
    {
        Guard lk(g_lock);
        ForgetPlayed(rq.convId[0] ? rq.convId : "*");
        strcpy_s(msg, !rq.convId[0] || !strcmp(rq.convId, "*") ? "Forgotten: every dialogue counts as not played yet" : "Forgotten: it counts as not played yet");
        ok = true;
    }
    else if (!strcmp(rq.action, "set_setting"))
    {
        ok = SetSettingByName(rq.name, rq.value, rq.valueIsBool, rq.on);
        if (ok) sprintf_s(msg, "Setting %s changed", rq.name);
        else sprintf_s(msg, "Unknown setting or value: %s", rq.name);
    }
    else if (!strcmp(rq.action, "test_trigger"))
    {
        Guard lk(g_lock);
        const Conversation* found = nullptr;
        for (const Conversation& c : g_convs) if (c.id == rq.convId) found = &c;
        for (const Conversation& c : g_rotations) if (c.id == rq.convId) found = &c;
        if (!found) sprintf_s(msg, "No dialogue '%s' (save it in the web tool first)", rq.convId);
        else if (rq.trigIdx < 0 || rq.trigIdx >= TriggerCount(*found))
            sprintf_s(msg, "No start #%d on '%s' (it has %d)", rq.trigIdx + 1, found->name.c_str(), TriggerCount(*found));
        else
        {
            g_testFire.push_back(TestFireReq{rq.convId, rq.trigIdx});
            strcpy_s(msg, "Acting as if its moment came; conditions, chance and the quiet rule still apply");
            ok = true;
        }
    }
    else if (!strcmp(rq.action, "play_cutscene")) ok = TestBegin(rq.cutscene, rq.part, !strcmp(rq.where, "here"), msg, sizeof(msg));
    else if (!strcmp(rq.action, "end_cutscene_test")) ok = TestStop(msg, sizeof(msg));
    else sprintf_s(msg, "This plugin cannot do '%s' yet", rq.action);
    {
        Guard lk(g_lock);
        g_bridgeResult.seq = rq.seq;
        g_bridgeResult.has = true;
        g_bridgeResult.ok = ok;
        strcpy_s(g_bridgeResult.message, msg);
        if (strcmp(rq.action, "stop") != 0 && strcmp(rq.action, "set_setting") != 0) strcpy_s(g_status, msg);
    }
    Log("web tool request %lld (%s, speaker '%s', kind %lld, line '%s', conversation '%s'): %s", rq.seq, rq.action, rq.speaker, rq.kindKey,
        rq.lineKey, rq.convId, msg);
    InterlockedExchange(&g_stateDirty, 1);
    MarkDirty();
}

// Once at start-up (0.7.12): the hearing range CDBanter's lines go with, and whether the record check passed.
static void LogHearingRange()
{
    if (!g_line.ready)
    {
        Log("hearing range: exact lines are off (%s), so no line of Crimson Dialogue's is sent", g_line.problem);
        return;
    }
    int m = 0;
    bool mine = false;
    {
        Guard lk(g_lock);
        m = EffectiveSettings().hearRangeM;
        mine = g_player.hasHearRange;
    }
    if (g_line.ownRange)
        Log("hearing range: Crimson Dialogue's lines are heard up to %d m (setting 'hearingRangeMeters', %s) - the record check passed; a companion farther "
            "away is waited for before a line, and the game ends a line when its speaker gets farther",
            m, mine ? "your choice in the game" : "the web tool's default");
    else
        Log("hearing range: the record check FAILED (%s) - Crimson Dialogue's lines keep the game's own range for their kind (%.0f m now); the setting "
            "'hearingRangeMeters' (%d m) is not used",
            g_line.rangeWhy, LineHearingRange(), m);
}

// ---- (0.4.0, CONTRACT.md 6o) an existing install moves over from the old folder name ------------------------------------
// Before 0.4.0 the folder shared with the web tool was <game program folder>\CDBanter. At every start, each file in it (in
// every folder below it too) that <game program folder>\CrimsonDialogue does not have yet is copied there: the playthrough
// memories (memory\<id>.json), settings.json, conversations.json, ... Only the new folder is used after that; the old one is
// left as it is. The web tool may already have written conversations.json to the new folder, so each file is checked on its
// own, never "the new folder exists"; a file the new folder has is never replaced. Half-written leftovers (*.tmp) are not
// copied, folder links are not followed.
struct FolderMove
{
    bool oldThere = false;
    std::vector<std::string> copied, kept, failed;   // names inside the folder, e.g. "memory\0123abcd.json"
};

static std::string NarrowName(const std::wstring& w)
{
    if (w.empty()) return std::string();
    const int n = WideCharToMultiByte(CP_UTF8, 0, w.c_str(), (int)w.size(), nullptr, 0, nullptr, nullptr);
    std::string s(n > 0 ? n : 0, '\0');
    if (n > 0) WideCharToMultiByte(CP_UTF8, 0, w.c_str(), (int)w.size(), &s[0], n, nullptr, nullptr);
    return s;
}

static void CopyMissingFiles(const std::wstring& from, const std::wstring& to, const std::wstring& rel, int depth, FolderMove& mv)
{
    if (depth > 8) return;
    WIN32_FIND_DATAW fd;
    HANDLE h = FindFirstFileW((from + L"\\*").c_str(), &fd);
    if (h == INVALID_HANDLE_VALUE) return;
    do
    {
        const std::wstring name = fd.cFileName;
        if (name == L"." || name == L".." || (fd.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT)) continue;
        const std::wstring src = from + L"\\" + name, dst = to + L"\\" + name, inside = rel.empty() ? name : rel + L"\\" + name;
        if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY)
        {
            CreateDirectoryW(dst.c_str(), nullptr);
            CopyMissingFiles(src, dst, inside, depth + 1, mv);
            continue;
        }
        if (name.size() > 4 && _wcsicmp(name.c_str() + name.size() - 4, L".tmp") == 0) continue;
        if (GetFileAttributesW(dst.c_str()) != INVALID_FILE_ATTRIBUTES)
            mv.kept.push_back(NarrowName(inside));
        else if (CopyFileW(src.c_str(), dst.c_str(), TRUE))
            mv.copied.push_back(NarrowName(inside));
        else
            mv.failed.push_back(NarrowName(inside) + " (error " + std::to_string(GetLastError()) + ")");
    } while (FindNextFileW(h, &fd));
    FindClose(h);
}

static std::string NameList(const std::vector<std::string>& names)
{
    std::string s;
    for (size_t i = 0; i < names.size() && i < 40; ++i) s += (i ? ", " : "") + names[i];
    if (names.size() > 40) s += " and " + std::to_string(names.size() - 40) + " more";
    return s;
}

// programDir: the game program's folder (bin64), ending in a backslash. Makes the new folder, copies over what it lacks, says
// so in the log, and gives back the new folder's path.
static std::wstring MoveOldExchangeFolder(const std::wstring& programDir, FolderMove* out = nullptr)
{
    const std::wstring oldDir = programDir + kOldExchangeFolder, newDir = programDir + kExchangeFolder;
    FolderMove mv;
    const DWORD a = GetFileAttributesW(oldDir.c_str());
    mv.oldThere = a != INVALID_FILE_ATTRIBUTES && (a & FILE_ATTRIBUTE_DIRECTORY) && !(a & FILE_ATTRIBUTE_REPARSE_POINT);
    CreateDirectoryW(newDir.c_str(), nullptr);
    if (mv.oldThere)
    {
        CopyMissingFiles(oldDir, newDir, L"", 0, mv);
        const std::string from = "bin64\\" + NarrowName(kOldExchangeFolder), to = "bin64\\" + NarrowName(kExchangeFolder);
        if (mv.copied.empty() && mv.failed.empty())
            Log("folder: the old folder %s (from before the name %s) is still there; %s already has every file in it, so nothing was copied. "
                "Only %s is used; the old folder is left as it is", from.c_str(), CD_NAME, to.c_str(), to.c_str());
        else
            Log("folder: moving to the new name - copied %d file(s) from the old folder %s to %s, which did not have them yet: %s.%s%s%s%s "
                "From now on only %s is used; the old folder is left as it is",
                (int)mv.copied.size(), from.c_str(), to.c_str(), mv.copied.empty() ? "none" : NameList(mv.copied).c_str(),
                mv.kept.empty() ? "" : " Already in the new folder, so left as they are there: ", mv.kept.empty() ? "" : (NameList(mv.kept) + ".").c_str(),
                mv.failed.empty() ? "" : " COULD NOT COPY: ", mv.failed.empty() ? "" : (NameList(mv.failed) + ".").c_str(), to.c_str());
    }
    if (out) *out = mv;
    return newDir;
}

static void BridgeInit(const wchar_t* dir)
{
    wcscpy_s(g_bridgeDir, dir);
    CreateDirectoryW(g_bridgeDir, nullptr);
    // A request left over from an earlier session must not fire now.
    std::string old;
    JVal root;
    g_bridgeLastSeq = 0;
    if (ReadFileAll(BridgePath(L"request.json"), old) && JsonParse(old, root)) g_bridgeLastSeq = root.Int("seq", 0);
    g_bridgeLastPoll = g_bridgeLastState = 0;
    {
        Guard lk(g_lock);
        g_bridgeReq = BridgeRequest{};
        g_bridgeResult = BridgeResult{};
    }
    g_convsSeen = false;
    g_convsStamp = FILETIME{};
    g_convsSize = 0;
    Log("web tool link: folder ready, ignoring requests up to number %lld", g_bridgeLastSeq);
    LoadSettings();
    LoadConversations(true);
    LogHearingRange();
}

// Background thread. Cheap: one small file read four times a second, one small file write a second.
static void BridgeTick(bool force)
{
    if (!g_bridgeDir[0]) return;
    const DWORD now = GetTickCount();
    if (force || now - g_bridgeLastPoll >= 250)
    {
        g_bridgeLastPoll = now;
        std::string s;
        JVal root;
        if (ReadFileAll(BridgePath(L"request.json"), s) && JsonParse(s, root) && root.type == JVal::TObj && root.Int("seq", 0) > g_bridgeLastSeq)
        {
            g_bridgeLastSeq = root.Int("seq", 0);
            BridgeRequest rq{};
            rq.seq = g_bridgeLastSeq;
            rq.pending = true;
            rq.at = now;
            rq.contract = root.Int("contract", 0);
            rq.kindKey = root.Int("kindKey", 0);
            rq.trigIdx = (int)root.Int("triggerIndex", 0);
            rq.durMs = std::max(0ll, std::min(600000ll, root.Int("durationMs", 0)));
            rq.soundFormat = std::max(0ll, std::min(64ll, root.Int("soundFormat", 0)));
            strncpy_s(rq.action, root.Str("action").c_str(), _TRUNCATE);
            strncpy_s(rq.speaker, root.Str("speaker", "controlled").c_str(), _TRUNCATE);
            strncpy_s(rq.lineKey, root.Str("lineKey").c_str(), _TRUNCATE);
            strncpy_s(rq.voice, root.Str("voice").c_str(), _TRUNCATE);
            strncpy_s(rq.convId, root.Str("conversationId").c_str(), _TRUNCATE);
            if (!rq.convId[0]) strncpy_s(rq.convId, root.Str("rotationId").c_str(), _TRUNCATE);   // "pretend this rotation's moment came"
            strncpy_s(rq.text, root.Str("text").c_str(), _TRUNCATE);
            strncpy_s(rq.flag, root.Str("flag").c_str(), _TRUNCATE);
            strncpy_s(rq.name, root.Str("name").c_str(), _TRUNCATE);
            strncpy_s(rq.cutscene, root.Str("cutscene").c_str(), _TRUNCATE);
            strncpy_s(rq.part, root.Str("part").c_str(), _TRUNCATE);
            strncpy_s(rq.where, root.Str("where").c_str(), _TRUNCATE);
            rq.on = root.Flag("on", false);
            if (const JVal* v = root.Get("value"))
            {
                rq.valueIsBool = v->type == JVal::TBool;
                rq.on = rq.valueIsBool ? v->b : rq.on;
                rq.value = v->type == JVal::TNum ? (long long)v->n : 0;
                // (0.8.0) set_var takes a number, a word, true, or null (clear)
                rq.hasValue = true;
                rq.varType = v->type == JVal::TNum ? VNum : v->type == JVal::TStr ? VWord : v->type == JVal::TBool && v->b ? VTrue
                             : v->type == JVal::TNull ? VNone : 255;
                rq.varNum = v->type == JVal::TNum ? v->n : 0;
                strncpy_s(rq.varWord, v->type == JVal::TStr ? v->s.c_str() : "", _TRUNCATE);
            }
            {
                Guard lk(g_lock);
                g_bridgeReq = rq;
            }
            BridgeHandle();
        }
    }
    if (force || now - g_bridgeLastState >= 1000 || InterlockedExchange(&g_stateDirty, 0) || InterlockedExchange(&g_testDirty, 0))
    {
        g_bridgeLastState = now;
        InterlockedExchange(&g_stateDirty, 0);
        WriteState();
    }
}
