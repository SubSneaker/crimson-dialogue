// Offline checks for what a rotation does when the dialogue it lands on cannot play (plugin 0.9.1, CONTRACT.md 6m). Included by
// selftest.inc after roletest.inc (it uses its helpers: Learn, Next, Used, Forget, Decided, M, Role, KnowStart); RunPickChecks runs
// in the stand-in world from RunAutoChecks, after the role checks. Knowledge entries 7000..7011 of the stand-in table are "learned"
// by setting their level; Damiane (stand-in actor 4) leaves by going out of the world.

namespace picktest
{
    using namespace autotest;

    // a dialogue of one line whose name differs from its id (the line's key is the id, so roletest::Next names it by its id)
    static std::string NConv(const char* id, const char* name, const std::string& rest, const char* speaker = "controlled")
    {
        return std::string("{\"id\":\"") + id + "\",\"name\":\"" + name + "\",\"enabled\":true,\"steps\":[" + Line(speaker, id) + "]," + rest + "}";
    }
    static std::string Conv(const char* id, const std::string& rest, const char* speaker = "controlled") { return NConv(id, id, rest, speaker); }

    // a rotation (by default started by learning any knowledge entry) with its order and what it does when the one it lands on
    // cannot play; "" = the field is not written
    static std::string Rot(const char* id, const char* name, const char* order, const char* ifCannot, const std::string& trigger = roletest::KnowStart(""))
    {
        std::string r = std::string("{\"id\":\"") + id + "\",\"name\":\"" + name + "\",\"enabled\":true,\"trigger\":" + trigger +
                        ",\"chancePercent\":100,\"cooldownMinutes\":0,\"order\":\"" + order + "\"";
        if (*ifCannot) r += std::string(",\"ifPickCannotPlay\":\"") + ifCannot + "\"";
        return r + "}";
    }
    static std::string Rots(const std::string& list) { return ",\"rotations\":[" + list + "]"; }

    static const std::string kNever = ",\"when\":{\"flagsSet\":[\"pk_never\"]}";   // a condition that does not hold
    static const char* const kNothing = " - nothing this time; it waits for its next moment (its turn is used)";

    // the newest history entry of a dialogue, or null
    static const PlayRec* Latest(const char* id)   // expects g_lock
    {
        for (const PlayRec& p : g_mem.plays)
            if (p.id == id) return &p;
        return nullptr;
    }

    // its newest history entry says the rotation landed on it and it could not play (`why`), with this result, under the rotation
    static bool LandedNote(const char* id, const char* rotId, const char* rotName, const char* why, int result, int how = HowAuto)
    {
        Guard lk(g_lock);
        const PlayRec* p = Latest(id);
        const std::string want = "'" + std::string(rotName) + "' landed on '" + std::string(p ? p->name : "") + "', which could not play (" + why + ")" + kNothing;
        return p && p->result == result && p->rotation == rotId && p->how == how && p->reason == want;
    }

    static int Count(const char* id)
    {
        Guard lk(g_lock);
        return PlayedCount(id);
    }

    // its own wait between plays was never started
    static bool NoOwnWait(const char* id) { return g_dir.lastTryAt.find(id) == g_dir.lastTryAt.end(); }

    static bool WaitsFor(const char* rot)
    {
        for (const Waiting& w : g_dir.waiting)
            if (w.rotation == rot) return true;
        return false;
    }

    static const Conversation* Any(const char* id)   // a dialogue or a rotation; expects g_lock
    {
        for (const Conversation& c : g_convs)
            if (c.id == id) return &c;
        for (const Conversation& c : g_rotations)
            if (c.id == id) return &c;
        return nullptr;
    }

    // the rows of its details in the game's menu (its live checks worked out first, as when the details are open)
    static std::vector<ConvLine> Details(const char* id)
    {
        {
            Guard lk(g_lock);
            g_openIds = {id};
        }
        InterlockedExchange(&g_liveDirty, 1);
        Step(250);
        Guard lk(g_lock);
        std::vector<ConvLine> out;
        if (const Conversation* c = Any(id)) AddDetails(*c, out);
        g_openIds.clear();
        return out;
    }

    // the value of the details' row whose text is `a` ("(no such row)" when there is none)
    static std::string Row(const std::vector<ConvLine>& rows, const std::string& a)
    {
        for (const ConvLine& l : rows)
            if (l.a == a) return l.b;
        return "(no such row)";
    }

    static bool HasRow(const std::vector<ConvLine>& rows, const std::string& a)
    {
        for (const ConvLine& l : rows)
            if (l.a == a) return true;
        return false;
    }

    // the moments one after another: what played at each ("-" = nothing)
    static std::string Moments(int n, int entry)
    {
        std::string out;
        for (int i = 0; i < n; ++i)
        {
            roletest::Learn(entry);
            const std::string got = roletest::Next();
            out += (i ? "," : "") + (got.empty() ? std::string("-") : got);
        }
        return out;
    }

    static void SetFlagNow(const char* name, bool on)
    {
        Guard lk(g_lock);
        SetFlag(name, on);
    }
}

static void RunPickChecks()
{
    using namespace autotest;
    using roletest::Decided;
    using roletest::Forget;
    using roletest::Learn;
    using roletest::M;
    using roletest::Next;
    using roletest::Used;
    using namespace picktest;
    Log("self-test part 3zi: what a rotation does when the dialogue it lands on cannot play (0.9.1, CONTRACT.md 6m)");
    mockline::Reset();

    // ---- reading the file
    {
        std::vector<Conversation> list, rots;
        std::vector<Area> areas;
        AutoSettings defaults;
        char why[200];
        const std::string text = "{\"contract\":2,\"conversations\":[" + picktest::Conv("pk_r", M("r_n")) + "]" +
                                 Rots(picktest::Rot("r_n", "N", "shuffle", "") + "," + picktest::Rot("r_a", "A", "shuffle", "another") + "," +
                                      picktest::Rot("r_w", "W", "in_order", "wait") + "," + picktest::Rot("r_z", "Z", "shuffle", "sometimes")) +
                                 "}";
        const bool ok = ParseConversations(text, list, why, sizeof(why), &defaults, &areas, &rots);
        Check(ok && rots.size() == 4 && rots[0].ifCannot == IfCannotAnother && rots[1].ifCannot == IfCannotAnother && rots[2].ifCannot == IfCannotWait &&
                  rots[2].order == OrderInTurn && rots[3].ifCannot == IfCannotAnother,
              "reads a rotation's 'ifPickCannotPlay': not written = 'another' (as before), 'another', 'wait'; a word it does not know = 'another' (the log "
              "says so)");
        std::vector<std::string> words;
        SenseSupports(words);
        Check(std::find(words.begin(), words.end(), "rotation:if_pick_cannot_play") != words.end(),
              "the web tool is told 'rotation:if_pick_cannot_play' (state.json supports)");
    }

    // ---- not written, or "another": as before - one whose condition does not hold is passed over and another plays right away
    for (const char* field : {"", "another"})
    {
        Load(picktest::Conv("pk_a1", M("r_pka", kNever)) + "," + picktest::Conv("pk_a2", M("r_pka")), 0, Rots(picktest::Rot("r_pka", "Another", "shuffle", field)));
        Arrive();
        Forget("r_pka");
        Learn(5);
        const std::string a = Next();
        const std::vector<ConvLine> rows = Details("r_pka");
        Check(a == "pk_a2" && Used("r_pka") == "pk_a2" && !Decided("r_pka", "landed on") &&
                  HasRow(rows, "If the one it lands on cannot play: it picks another right away"),
              (std::string(*field ? "'another'" : "not written") + ": the one whose condition does not hold (listed first) is passed over and another plays at once (" +
               a + "); the details say 'If the one it lands on cannot play: it picks another right away'").c_str());
    }

    // ---- "wait": it lands on the first one (fixed dice), whose condition does not hold - nothing plays; its turn is used, not counted
    // as played, its own wait not started; the next moment goes on to the next one
    Load(picktest::Conv("pk_w1", M("r_pkw", kNever)) + "," + picktest::Conv("pk_w2", M("r_pkw")), 0, Rots(picktest::Rot("r_pkw", "Wait rot", "shuffle", "wait")));
    Arrive();
    Forget("r_pkw");
    Learn(5);
    const std::string w1 = Next();
    const bool w1note = LandedNote("pk_w1", "r_pkw", "Wait rot", "a flag is off", PlayConditions);
    const bool w1log = Decided("r_pkw", (std::string("landed on 'pk_w1', which could not play (a flag is off)") + kNothing).c_str());
    const bool w1mem = Count("pk_w1") == 0 && NoOwnWait("pk_w1");
    const std::string w1used = Used("r_pkw");
    Check(w1.empty() && w1note && w1log && w1mem && w1used == "pk_w1",
          ("'wait', the one it lands on has a condition that does not hold: nothing plays (" + w1 + "), its turn is used ('" + w1used +
           "'), it is not counted as played and its own wait does not start; the log and its history say why")
              .c_str());
    const std::string w2 = Moments(1, 6);
    Check(w2 == "pk_w2" && Used("r_pkw") == "pk_w1,pk_w2", ("the rotation's next moment goes on to the next one (" + w2 + ")").c_str());
    {
        const std::vector<ConvLine> rows = Details("r_pkw");
        bool latest = false;
        for (const ConvLine& l : rows)
            latest = latest || (l.kind == LPlay && l.b.rfind("pk_w1: ", 0) == 0 && l.c.find("'Wait rot' landed on 'pk_w1', which could not play") == 0);
        Check(HasRow(rows, "If the one it lands on cannot play: nothing plays until its next moment") && latest,
              "the rotation's details say 'If the one it lands on cannot play: nothing plays until its next moment', and its Latest plays list the landing");
    }

    // ---- "wait" and the landed one's own chance misses: the same; when it comes up, it plays
    Load(picktest::NConv("pk_c1", "A memory.. Interesting", M("r_pkc", ",\"chancePercent\":50")) + "," + picktest::Conv("pk_c2", M("r_pkc")), 0,
         Rots(picktest::Rot("r_pkc", "Kliff: Visione Rotation", "shuffle", "wait")));
    Arrive();
    Forget("r_pkc");
    g_dir.testRoll = 60;
    Learn(5);
    const std::string c1 = Next();
    bool c1note, c1now = false;
    {
        Guard lk(g_lock);
        const PlayRec* p = Latest("pk_c1");
        c1note = p && p->result == PlayChance && p->rotation == "r_pkc" &&
                 p->reason == "'Kliff: Visione Rotation' landed on 'A memory.. Interesting', which could not play (chance) - nothing this time; it waits for its next "
                              "moment (its turn is used)";
        std::vector<PageRow> rows;
        PageRows(TabNow, rows);
        for (const PageRow& r : rows)
            c1now = c1now || (r.kind == RowPlay && r.label.find("A memory.. Interesting") != std::string::npos && r.value.find("skipped by chance") != std::string::npos &&
                              r.note.find("'Kliff: Visione Rotation' landed on 'A memory.. Interesting', which could not play (chance)") == 0);
    }
    const bool c1mem = Count("pk_c1") == 0 && NoOwnWait("pk_c1") && Used("r_pkc") == "pk_c1";
    Check(c1.empty() && c1note && c1now && c1mem,
          "'wait', the landed one's own chance (50 %, the dice at 60) misses: nothing plays, its turn is used, not counted as played; history and the "
          "in-game Latest plays say \"'Kliff: Visione Rotation' landed on 'A memory.. Interesting', which could not play (chance) - nothing this time; it waits "
          "for its next moment (its turn is used)\"");
    const std::vector<ConvLine> cRows = Details("pk_c1");
    const std::string c2 = Moments(1, 6);
    g_dir.testRoll = 0;
    const std::string c3 = Moments(1, 7);                          // a new round: every one has had its turn, the last one does not open it
    Check(c2 == "pk_c2" && c3 == "pk_c1" && Count("pk_c1") == 1 && Used("r_pkc") == "pk_c1" &&
              HasRow(cRows, "Chance: 50 % each time its rotation's moment comes (a miss when the rotation lands on it: nothing plays this time, and its turn is used)"),
          ("then the next one plays (" + c2 + "); in the next round it is landed on again, its chance comes up (the dice at 0) and it plays (" + c3 +
           "); its details explain its chance under 'wait'")
              .c_str());

    // ---- "wait" and someone who speaks in it is not with you (Damiane out of the world)
    Load(picktest::Conv("pk_s1", M("r_pks"), "Damian") + "," + picktest::Conv("pk_s2", M("r_pks")), 0, Rots(picktest::Rot("r_pks", "Speakers", "shuffle", "wait")));
    Arrive();
    Forget("r_pks");
    mock::SetInWorld(4, 0, 1);
    Steps(4, 250);
    const bool gone = !roletest::Damiane();
    const std::string s1 = Moments(1, 5);
    const bool s1note = LandedNote("pk_s1", "r_pks", "Speakers", "someone it needs is not here", PlayConditions);
    mock::SetInWorld(4, 1, 1);
    Steps(2, 250);
    Next();
    const std::string s2 = Moments(1, 6);
    Check(gone && roletest::Damiane() && s1 == "-" && s1note && s2 == "pk_s2",
          ("'wait', the landed one's speaker (Damiane) is not with you: nothing plays ('someone it needs is not here'), and the next moment the next one ("
           + s1 + "," + s2 + ")")
              .c_str());

    // ---- left out of the landing: switched off in the web tool, switched off by you, played as often as it may, no lines (all listed
    // first: with fixed dice the rotation lands on the first it may); a rotation with nothing it can land on says so
    auto off = [](std::string c) {
        const size_t at = c.find("\"enabled\":true");
        if (at != std::string::npos) c.replace(at, 14, "\"enabled\":false");
        return c;
    };
    Load(off(picktest::Conv("pk_l_off", M("r_pkl"))) + "," + picktest::Conv("pk_l_me", M("r_pkl")) + "," +
             picktest::Conv("pk_l_once", M("r_pkl", ",\"repeat\":{\"mode\":\"once\",\"times\":1,\"cooldownMinutes\":0}")) + "," +
             "{\"id\":\"pk_l_none\",\"name\":\"pk_l_none\",\"enabled\":true,\"steps\":[]," + M("r_pkl") + "}," + picktest::Conv("pk_l_ok", M("r_pkl")) + "," +
             off(picktest::Conv("pk_l2_off", M("r_pkl2"))),
         0, Rots(picktest::Rot("r_pkl", "Left out", "shuffle", "wait") + "," + picktest::Rot("r_pkl2", "All gone", "shuffle", "wait")));
    Arrive();
    Forget("r_pkl");
    {
        Guard lk(g_lock);
        g_player.disabled.push_back("pk_l_me");
        NotePlayed("pk_l_once");
    }
    const std::string l1 = Moments(1, 5);
    const bool l2why = Decided("r_pkl2", "none of its dialogues can play any more");
    const std::vector<ConvLine> lRows = Details("r_pkl");
    const std::string vOff = Row(lRows, "pk_l_off"), vMe = Row(lRows, "pk_l_me"), vOnce = Row(lRows, "pk_l_once"), vNone = Row(lRows, "pk_l_none");
    Check(l1 == "pk_l_ok" && Used("r_pkl") == "pk_l_ok" && l2why && vOff == "switched off in the web tool - the rotation does not land on it" &&
              vMe == "switched off by you - the rotation does not land on it" && vOnce == "already played in this playthrough - the rotation does not land on it" &&
              vNone == "it has no lines - the rotation does not land on it",
          ("'wait' never lands on one switched off (web tool, by you), played as often as it may, or without lines: '" + l1 +
           "' played; a rotation with none left says 'none of its dialogues can play any more'; the details: '" + vOff + "' / '" + vMe + "' / '" + vOnce +
           "' / '" + vNone + "'")
              .c_str());
    {
        Guard lk(g_lock);
        g_player.disabled.clear();
    }

    // ---- priority and rounds still decide the landing: the priority-2 one goes first in each round - with its condition not holding
    // the rotation is quiet once per round; having been landed on it waits for the next round like one that played
    Load(picktest::Conv("pk_p_lo1", M("r_pkp")) + "," + picktest::Conv("pk_p_hi", M("r_pkp", ",\"priority\":2,\"when\":{\"flagsSet\":[\"pk_hi_on\"]}")) + "," +
             picktest::Conv("pk_p_lo2", M("r_pkp")),
         0, Rots(picktest::Rot("r_pkp", "Prio rot", "shuffle", "wait")));
    Arrive();
    Forget("r_pkp");
    SetFlagNow("pk_hi_on", false);
    const std::string p1 = Moments(4, 5);
    const std::string p1used = Used("r_pkp");
    SetFlagNow("pk_hi_on", true);
    const std::string p2 = Moments(3, 6);
    SetFlagNow("pk_hi_on", false);
    Check(p1 == "-,pk_p_lo1,pk_p_lo2,-" && p1used == "pk_p_hi" && p2 == "pk_p_lo1,pk_p_lo2,pk_p_hi",
          ("priority and rounds decide where it lands: the priority-2 one first in each round (quiet while its condition does not hold), then the others; "
           "once its condition holds it plays in its next round: " + p1 + " | " + p2)
              .c_str());

    // ---- in turn: the next moment goes on with the one after the one it landed on; one whose own wait still runs (an hour) is landed
    // on and makes it quiet too
    Load(picktest::Conv("pk_o1", M("r_pko", kNever)) + "," + picktest::Conv("pk_o2", M("r_pko", ",\"repeat\":{\"mode\":\"always\",\"times\":1,\"cooldownMinutes\":60}")) +
             "," + picktest::Conv("pk_o3", M("r_pko")),
         0, Rots(picktest::Rot("r_pko", "In turn", "in_order", "wait")));
    Arrive();
    Forget("r_pko");
    const std::string o1 = Moments(6, 5);
    const bool o2note = LandedNote("pk_o2", "r_pko", "In turn", "its own wait: it played a moment ago", PlayLimit);
    Check(o1 == "-,pk_o2,pk_o3,-,-,pk_o3" && o2note,
          ("'in order' with 'wait': each moment goes on to the next in the list, also after a landing where nothing played; one whose own wait still runs "
           "is landed on and nothing plays: " + o1)
              .c_str());

    // ---- particular and own members (6l) are never landed on and not affected
    Load(picktest::Conv("pk_q_p", M("r_pkq", roletest::Role("particular", roletest::KnowStart("7003")))) + "," +
             picktest::Conv("pk_q_o", M("r_pkq", roletest::Role("own", "{\"kind\":\"companion_joined\",\"who\":[\"Damian\"]}"))) + "," +
             picktest::Conv("pk_q_b1", M("r_pkq", kNever)) + "," + picktest::Conv("pk_q_b2", M("r_pkq")),
         0, Rots(picktest::Rot("r_pkq", "With roles", "shuffle", "wait")));
    Arrive();
    Forget("r_pkq");
    const std::string q1 = Moments(1, 3);
    const bool q1first = Decided("r_pkq", "no backup this time: 'pk_q_p' was made for this moment and goes first") && Used("r_pkq").empty();
    const std::string q2 = Moments(2, 5);
    roletest::DamianeRejoins();
    const std::string q3 = Next();
    Check(q1 == "pk_q_p" && q1first && q2 == "-,pk_q_b2" && q3 == "pk_q_o" && Used("r_pkq") == "pk_q_b1,pk_q_b2",
          ("its particular dialogue plays at its own moment (no landing); the rotation lands only on its backups (" + q2 +
           ", never the particular or own one listed first); the own one plays at its own moment (" + q3 + ")")
              .c_str());

    // ---- an "every so often" rotation (5 minutes): after a landing where nothing played its timer starts again, as after a pick - also
    // when it was set off by hand ("as if its moment came")
    Load(picktest::Conv("pk_i1", M("r_pki", kNever)) + "," + picktest::Conv("pk_i2", M("r_pki")), 0,
         Rots(picktest::Rot("r_pki", "Every so often", "shuffle", "wait", "{\"kind\":\"interval\",\"minMinutes\":5,\"maxMinutes\":5}")));
    Arrive();
    Forget("r_pki");
    const size_t base = mockline::shown.size();
    int t1 = 0, t2 = 0, t3 = 0;
    for (; t1 < 40 && !Decided("r_pki", "landed on 'pk_i1'"); ++t1) Step(15000);
    const bool i1quiet = mockline::shown.size() == base && Used("r_pki") == "pk_i1";
    for (; t2 < 40 && mockline::shown.size() == base; ++t2) Step(15000);
    const bool i2 = mockline::shown.size() == base + 1 && mockline::shown.back().voiceFile == "unique_x_pk_i2";
    Finish();
    Steps(12, 15000);                                              // three of its five minutes gone
    {
        Guard lk(g_lock);
        g_testFire.push_back("r_pki");                             // a new round: it lands on pk_i1 again
    }
    Step(300);
    const bool byHand = LandedNote("pk_i1", "r_pki", "Every so often", "a flag is off", PlayConditions, HowTest);
    for (; t3 < 40 && mockline::shown.size() == base + 1; ++t3) Step(15000);
    Finish();
    Check(i1quiet && i2 && t2 >= 19 && t2 <= 21 && byHand && t3 >= 19 && t3 <= 21,
          ("'every 5 minutes' with 'wait': a landing where nothing played restarts its timer - the next one plays 5 minutes later (" +
           std::to_string(t2 * 15) + " s), also after 'as if its moment came' with 2 minutes left on it (" + std::to_string(t3 * 15) + " s, not 120)")
              .c_str());

    // ---- a reaction to an event (a quest step finished): with nothing able to play where it lands, the reaction is simply over
    const uint32_t step = 1000258;
    mock::SetMission(step, 2);
    Load(picktest::Conv("pk_e1", M("r_pke", kNever)) + "," + picktest::Conv("pk_e2", M("r_pke")), 0,
         Rots(picktest::Rot("r_pke", "After a quest step", "shuffle", "wait", "{\"kind\":\"quest_completed\",\"missions\":[1000258]}")));
    Arrive();
    Forget("r_pke");
    roletest::Mark();
    mock::SetMission(step, 5);
    Step(300);
    const bool e1now = Decided("r_pke", "landed on 'pk_e1'") && !WaitsFor("r_pke");
    const std::string e1 = Next();
    const bool e1note = LandedNote("pk_e1", "r_pke", "After a quest step", "a flag is off", PlayConditions);
    mock::SetMission(step, 2);
    Steps(4, 250);
    roletest::Mark();
    mock::SetMission(step, 5);
    Step(300);
    const bool e2react = Decided("pk_e2", "as a reaction to");
    const std::string e2 = Next();
    mock::SetMission(step, 2);
    Steps(2, 250);
    Check(e1now && e1.empty() && e1note && e2react && e2 == "pk_e2",
          ("a reaction (a quest step finished) with 'wait': it lands on one that cannot play - nothing waits and nothing plays (" + e1 +
           "); the next time the next one plays as a reaction (" + e2 + ")")
              .c_str());
    mockline::Reset();
}
