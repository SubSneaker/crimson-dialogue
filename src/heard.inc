// What people say in the game (0.5.0, CONTRACT.md 6s): the start "when someone says something", and the speaker "the one who
// said it". Included by ui.inc after visione.inc.
//
// The game keeps every line it shows - an enemy's shout in a fight, a remark in passing, a scene's line - in its dialogue
// manager's list for as long as the subtitle stays (3.5 to 8.5 s seen), with who said it, the words and the recording's name.
// That was watched on the running game (Steam build 27471360, re\inv\npcline\lines.log). HearTick looks at the list and hands
// over what is new. Reading only.

static const DWORD kAnswerWithinMs = 4000;       // an answer that could not start so long after the voice ended is not given
static const DWORD kAnswerStoryMs = 20000;       // the same after a scene's line, whose talk is waited out
static const DWORD kReplaceWithinMs = 1000;      // taking a line's place: only while it has hardly begun
static const DWORD kAfterVoiceMs = 150;

static std::vector<HeardLine> g_heardNew;        // background thread: begun since the last reading
static std::vector<HeardLine> g_heardLog;        // the last ones, newest first (guarded by g_lock; the web tool's "just heard")
static std::vector<uint32_t> g_hearListed;       // background thread: the numbers listed at the last look
static uintptr_t g_hearManager = 0;
static volatile LONG g_hearWanted = 0;           // a dialogue waits for what someone says: look often
static volatile LONG g_hearDue = 0;              // ConvNow() when an answer may start, 0 = none waits

static void HearReset()
{
    g_heardNew.clear();
    g_hearListed.clear();
    g_hearManager = 0;
    InterlockedExchange(&g_hearDue, 0);
    Guard lk(g_lock);
    g_heardLog.clear();
    g_heardPeople.clear();
}

// Text in one of the game's text holders: a pointer to a block that begins with a pointer to the characters.
static std::string HeldText(uintptr_t holderAt, size_t most)
{
    const uintptr_t block = FRdPtr(holderAt);
    if (!IsPtr(block)) return std::string();
    const uintptr_t p = FRdPtr(block);
    std::string out;
    if (p < 0x10000 || p >= 0x7FFFFFFF0000ull) return out;
    char part[64];
    while (out.size() < most)
    {
        size_t n = sizeof(part);
        while (n && !FReadMem(p + out.size(), part, n)) n /= 2;   // the text may end right before memory that cannot be read
        if (!n) return std::string();
        const size_t len = strnlen(part, n);
        out.append(part, len);
        if (len < n) return out;
    }
    return out;
}

static std::string LowerOf(std::string s)
{
    for (char& c : s) c = (char)tolower((unsigned char)c);
    return s;
}

// Is this recording one CDBanter plays? Its own recordings begin with "cdb_"; a game recording counts while a dialogue that uses it runs,
// and any line CDBanter has just given the game (0.6.0: also when the dialogue it was for is gone).
static bool IsOurFile(uint32_t number, const std::string& file, uint32_t key, uint8_t style)      // expects g_lock
{
    for (const OwnLine& o : g_ownLines)
        if (o.who && (LONG)((DWORD)o.until - ConvNow()) > 0 && (o.id ? (uint32_t)o.id == number : o.who == OwnLineWho(key, style))) return true;
    if (!file.compare(0, 4, "cdb_") || (g_play.lastId > 0 && (uint32_t)g_play.lastId == number)) return true;
    for (const Conversation* c : {&g_play.conv, &g_cut.conv})
        for (const ConvStep& s : c->steps)
            if (file.size() == s.voice.size() + 1 + s.lineKey.size() && file == LowerOf(s.voice + "_" + s.lineKey)) return true;
    return false;
}

// How long the voice goes on, in ms, told from the words: measured over the game's own fight shouts (about 51 ms a letter and
// 0.8 s; 9 of 10 within 0.8 s). The subtitle stays much longer than the voice, so the game's own length does not tell.
static DWORD HeardVoiceMs(const HeardLine& h)
{
    if (h.text.empty()) return 2500;
    double letters = 0;
    for (unsigned char c : h.text)
        if ((c & 0xC0) != 0x80) letters += c >= 0xE3 && c <= 0xED ? 2.5 : 1.0;   // a Chinese, Japanese or Korean letter is a syllable
    double ms = 819.0 + 50.6 * letters;
    if (h.seconds > 1.0f) ms = std::min(ms, h.seconds * 1000.0);
    return (DWORD)ms;
}

// The line in one record, or false when it cannot be read now.
static bool ReadHeard(uintptr_t rec, uint32_t number, HeardLine& h)
{
    h = HeardLine();
    h.number = number;
    h.at = ConvNow();
    h.cutAt = CutClock();
    if (!FRd(rec + 0x38, h.key) || !FRd(rec + 0x58, h.character) || !FRd(rec + layout::kRecStyle, h.style) || !FRd(rec + layout::kRecSeconds, h.seconds)) return false;
    if (!(h.seconds == h.seconds)) h.seconds = 0;
    h.file = LowerOf(HeldText(rec + layout::kRecVoiceFile, 255));
    h.name = HeldText(rec + layout::kRecName, 120);
    h.text = HeldText(rec + layout::kRecText, 400);
    uint32_t back = 0;
    h.actor = h.key ? FindActorByKey(h.key) : 0;
    if (!h.actor || !FRd(h.actor + 0x60, back) || back != h.key) h.key = 0, h.actor = 0;
    return true;
}

// One look at the game's list. True when someone in the game (not CDBanter) began a line since the last look. Background thread
// (and the offline checks). What is listed at the very first look is not news.
static bool HearTick()
{
    const HoldApi& a = g_holdApi;
    if (!a.lines || !g_line.ready) return false;
    const uintptr_t m = DialogManager();
    uint32_t n = 0;
    uintptr_t list = 0;
    if (!m || !FRd(m + a.mgrCount, n) || !FRd(m + a.mgrList, list) || n > 64 || (n && !IsPtr(list))) return false;
    uintptr_t recs[64];
    if (n && !FReadMem(list, recs, (size_t)n * 8)) return false;
    const bool first = m != g_hearManager;
    std::vector<uint32_t> listed;
    std::vector<HeardLine> fresh;
    for (uint32_t i = 0; i < n; ++i)
    {
        uint32_t num = 0;
        if (!IsPtr(recs[i]) || !FRd(recs[i] + a.recNumber, num)) return false;   // half written: ask again at the next look
        listed.push_back(num);
        if (first || std::find(g_hearListed.begin(), g_hearListed.end(), num) != g_hearListed.end()) continue;
        HeardLine h;
        if (!ReadHeard(recs[i], num, h))
        {
            listed.pop_back();
            continue;
        }
        if (!h.file.empty()) fresh.push_back(std::move(h));
    }
    g_hearManager = m;
    g_hearListed.swap(listed);
    bool any = false;
    uintptr_t me = 0;
    if (!fresh.empty())
    {
        Guard lk(g_lock);
        me = g_now.steered;
    }
    for (HeardLine& h : fresh)
    {
        {
            Guard lk(g_lock);
            if (IsOurFile(h.number, h.file, h.key, h.style)) continue;
        }
        float mine[3], theirs[3];
        if (h.actor && me && XformPosition(me, mine) && XformPosition(h.actor, theirs)) h.distance = Distance3(mine, theirs);
        char how[160];
        h.fighting = h.actor && g_sense.battle && BattleTestOf(h.actor, how, sizeof(how)) == 1;
        any = true;
        Guard lk(g_lock);
        g_heardLog.insert(g_heardLog.begin(), h);
        if (g_heardLog.size() > 16) g_heardLog.resize(16);
        if (h.key)
        {
            for (size_t i = g_heardPeople.size(); i > 0; --i)
                if (g_heardPeople[i - 1].key == h.key) g_heardPeople.erase(g_heardPeople.begin() + i - 1);
            HeardPerson p;
            p.key = h.key;
            p.actor = h.actor;
            p.at = h.at;
            strncpy_s(p.label, h.name.c_str(), _TRUNCATE);
            g_heardPeople.insert(g_heardPeople.begin(), p);
            if (g_heardPeople.size() > 24) g_heardPeople.resize(24);
        }
        if (g_heardNew.size() < 32) g_heardNew.push_back(std::move(h));
    }
    return any;
}

// An answer waits for a voice to end, and it has: time for a round of the automatic player.
static bool HeardDue()
{
    const LONG due = g_hearDue;
    return due && (LONG)(ConvNow() - (DWORD)due) >= 0;
}

// Does the recording's name end in this line key ("..._<key>"), or is it the very name?
static bool FileIsLine(const std::string& file, const std::string& line)
{
    if (file.size() < line.size() || file.compare(file.size() - line.size(), line.size(), line)) return false;
    return file.size() == line.size() || file[file.size() - line.size() - 1] == '_';
}

// ... or in this kind of remark and a number ("..._<kind>_01375")?
static bool FileIsKind(const std::string& file, const std::string& kind)
{
    const size_t digits = file.find_last_not_of("0123456789");
    if (digits == std::string::npos || digits + 1 >= file.size() || file[digits] != '_') return false;
    return FileIsLine(file.substr(0, digits), kind);
}

// ... or begin with this voice? A digit after it means another voice ("..._soldier_1" and "..._soldier_1_2").
static bool FileIsVoice(const std::string& file, const std::string& voice)
{
    return file.size() > voice.size() + 1 && !file.compare(0, voice.size(), voice) && file[voice.size()] == '_' && !isdigit((unsigned char)file[voice.size() + 1]);
}

// Is this what the start waits for: what was said (one of the lines or kinds), who said it (one of the voices or characters),
// near enough? With nobody named, a kind or "anything" means the people of the game, not Kliff, Damiane or Oongka; with nothing
// named at all it means remarks in passing and shouts, not a scene's lines. Anything someone named says is also a scene's line.
// Two kinds are not told from the recording's name but from the moment (0.5.1): "*story" = a scene's line (a cutscene, a quest, a
// talk, what a boss says), "*story_fight" = one of those said while a fight goes on and no cutscene plays (`inFight`). Without
// them nothing but an exact line catches what most named people say in their fights: seen with Bastier, 2026-12-24.
static bool HeardFits(const Trigger& t, const HeardLine& h, bool inFight)
{
    if (h.distance >= 0 && h.distance > (float)t.heardMaxM) return false;
    bool exact = false, kind = false, who = t.heardVoices.empty() && t.heardChars.empty();
    const bool anyone = who;
    for (const std::string& l : t.heardLines) exact = exact || FileIsLine(h.file, l);
    const bool story = h.style != layout::kStyleAmbient;
    for (const std::string& k : t.heardKinds)
        kind = kind || (k == "*story" ? story : k == "*story_fight" ? story && inFight : FileIsKind(h.file, k));
    if (!exact && !kind && (!t.heardLines.empty() || !t.heardKinds.empty())) return false;
    for (const std::string& v : t.heardVoices) who = who || FileIsVoice(h.file, v);
    for (uint32_t c : t.heardChars) who = who || (c == h.character && h.character);
    if (!who) return false;
    if (anyone && !exact)
        for (const char* v : {"unique_kliff", "unique_oongka", "unique_damian", "unique_damiane"})
            if (FileIsVoice(h.file, v)) return false;
    return exact || kind || !anyone || h.style == layout::kStyleAmbient;
}

// "'Still going?' (Righteous Inquisitor)"
static std::string HeardWords(const HeardLine& h)
{
    std::string t = h.text.empty() ? std::string("something without a subtitle") : "'" + Clip(h.text, 80) + "'";
    return h.name.empty() ? t : t + " (" + Clip(h.name, 40) + ")";
}

static bool SpeaksAsHeard(const Conversation& c)
{
    for (const ConvStep& s : c.steps)
        if (IsHeardWho(s.speaker)) return true;
    return false;
}

// Why the one who said it cannot answer now, or null: gone from the world, or beaten - in a fight when they spoke, and by the
// game's own test not in one any more.
static const char* HeardGone(const HeardLine& h)
{
    if (!h.key) return "who said it is not known (a scene's line)";
    if (FindActorByKey(h.key) != h.actor) return "the one who said it is no longer here";
    char how[160];
    if (h.fighting && BattleTestOf(h.actor, how, sizeof(how)) == 0) return "the one who said it is no longer in the fight";
    return nullptr;
}
