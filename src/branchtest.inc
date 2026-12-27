// Offline checks for lines that play only if, branches and variables (plugin 0.8.0, CONTRACT.md 6k). Included by selftest.inc;
// RunBranchChecks runs in the stand-in world (from RunAutoChecks, after the fight checks): the stand-ins are 1 Oongka (the one
// you play, so always with you), 2 Kliff and 4 Damiane, all three together; Kliff and Damiane are made "not with you" with the
// game's in-world bytes (not summoned) while staying in the character list. So the user's scenarios are played with Oongka
// opening and the branch choosing between Kliff and Damiane - the same rules as Kliff opening and Oongka or Damiane after him.
// re\selftest.py compares the same rules with the web tool's own code (convs.py and the page's branchlogic.js).

namespace branchtest
{
    using namespace autotest;

    // A line (pause 0, 1 s) with more fields: "\"if\":{...}" / "\"do\":[...]"
    static std::string L(const char* speaker, const char* key, const std::string& extra = "")
    {
        std::string s = Line(speaker, key);
        if (!extra.empty()) s = s.substr(0, s.size() - 1) + "," + extra + "}";
        return s;
    }
    static std::string If(const std::string& cond) { return "\"if\":" + cond; }
    static const std::string kWithKliff = "{\"present\":[\"Kliff\"]}", kWithDamiane = "{\"present\":[\"Damian\"]}";
    static std::string Way(const std::string& cond, const std::string& steps, const char* label = "")
    {
        return "{\"if\":" + cond + ",\"label\":\"" + label + "\",\"steps\":[" + steps + "]}";
    }
    // a branch block: its ways, then e.g. "\"else\":{...},\"ifNone\":\"stop\""
    static std::string Br(const std::string& ways, const std::string& rest = "")
    {
        return "{\"type\":\"branch\",\"branches\":[" + ways + "]" + (rest.empty() ? "" : "," + rest) + "}";
    }
    static std::string Else(const std::string& steps, const char* label = "") { return "\"else\":{\"label\":\"" + std::string(label) + "\",\"steps\":[" + steps + "]}"; }
    static std::string Dlg(const char* id, const std::string& steps, const std::string& rest = "")
    {
        return std::string("{\"id\":\"") + id + "\",\"name\":\"" + id + "\",\"enabled\":true,\"steps\":[" + steps + "],\"trigger\":{\"kind\":\"manual\"},"
               "\"repeat\":{\"mode\":\"always\",\"times\":1,\"cooldownMinutes\":0}" + (rest.empty() ? "" : "," + rest) + "}";
    }

    static Situation Now()
    {
        Guard lk(g_lock);
        return g_now;
    }
    static bool With(int cast) { return (Now().presentMask >> cast) & 1; }
    static void Away(int actor, bool away) { mock::SetInWorld(actor, away ? 0 : 1, 1); }
    static void Who(bool kliff, bool damiane)
    {
        Away(2, !kliff);
        Away(4, !damiane);
        Step(250);
    }
    static bool Playing()
    {
        Guard lk(g_lock);
        return g_play.active || g_cut.active;
    }
    // the line keys the game was handed since `mark`, in order: "s1a s1k s1z"
    static std::string SaidSince(size_t mark)
    {
        std::string o;
        for (size_t i = mark; i < mockline::shown.size(); ++i)
        {
            std::string f = mockline::shown[i].voiceFile;
            if (f.rfind("unique_x_", 0) == 0) f = f.substr(9);
            o += (o.empty() ? "" : " ") + f;
        }
        return o;
    }
    static bool RunOut(int maxSteps = 240)
    {
        for (int i = 0; i < maxSteps; ++i)
        {
            Step(250);
            if (!Playing())
            {
                Finish();
                return true;
            }
        }
        return false;
    }
    // By hand (the menu): the keys said, "" when it did not start (*msg says why)
    static std::string ByHand(const char* id, std::string* msg = nullptr)
    {
        const size_t mark = mockline::shown.size();
        char m[300] = {};
        const bool started = ConvStart(id, m, sizeof(m), HowHand);
        if (msg) *msg = m;
        if (!started) return "";
        RunOut();
        return SaidSince(mark);
    }
    // As if its moment came (counted as played when it plays through)
    static std::string AsIfItsMoment(const char* id)
    {
        const size_t mark = mockline::shown.size();
        {
            Guard lk(g_lock);
            g_testFire.push_back(id);
        }
        Step(250);
        Step(250);
        RunOut();
        return SaidSince(mark);
    }
    static const PlayRec* LastPlay(const char* id)   // expects g_lock
    {
        for (const PlayRec& p : g_mem.plays)
            if (p.id == id) return &p;
        return nullptr;
    }
    static std::string Var(const char* name)
    {
        Guard lk(g_lock);
        const VarValue v = VarNow(name);
        return v.t == VNone ? std::string("none") : VarWords(v);
    }
    static void SetV(const char* name, const char* json)
    {
        JVal v;
        VarValue x;
        if (JsonParse(json, v) && v.type != JVal::TNull) ParseVarValue(v, x);
        Guard lk(g_lock);
        SetVar(name, x);
    }
    static const Conversation* ConvOf(const char* id)   // expects g_lock
    {
        for (const Conversation& c : g_convs)
            if (c.id == id) return &c;
        return nullptr;
    }
    static std::string Need(const char* id)
    {
        Guard lk(g_lock);
        const Conversation* c = ConvOf(id);
        std::string o;
        if (c)
            for (const std::string& n : c->need) o += (o.empty() ? "" : ",") + n;
        return c ? o : "(none)";
    }
    static bool Parses(const std::string& convJson, std::string* name = nullptr)
    {
        std::vector<Conversation> list;
        char why[200];
        const bool ok = ParseConversations("{\"contract\":2,\"conversations\":[" + convJson + "]}", list, why, sizeof(why));
        if (name && ok && !list.empty()) *name = list[0].name;
        return ok && list.size() == 1;
    }
    static std::string Nest(int depth, const std::string& inner)   // branches inside branches, `depth` deep
    {
        std::string s = inner;
        for (int i = 0; i < depth; ++i) s = Br(Way("{\"present\":[\"Oongka\"]}", s));
        return s;
    }
}

static void RunBranchChecks()
{
    using namespace autotest;
    using namespace branchtest;
    Log("self-test part 3zg: lines that play only if, branches and variables (0.8.0, CONTRACT.md 6k)");
    mock::Build();
    mock::SetRegions(1, {4});
    mock::SetQuest(layout::kFirstQuest, 5, 111111, 222222);
    mockline::Reset();
    mockline::InstallHold();
    const bool stage = holdtest::InstallStage();
    refreshSpeakers = true;
    const std::string KD = Way(kWithKliff, L("Kliff", "s1k")) + "," + Way(kWithDamiane, L("Damian", "s1d"));
    const std::string all =
        // the user's scenario 1: one talks, then the other two OR, then it carries on
        Dlg("s1", L("Oongka", "s1a") + "," + Br(KD) + "," + L("Oongka", "s1z")) + "," +
        // scenario 2: a line with "only if" is skipped when its speaker is away; a line without it stops the dialogue there
        Dlg("s2a", L("Oongka", "s2a") + "," + L("Kliff", "s2b") + "," + L("Damian", "s2c", If(kWithDamiane)) + "," +
                       L("Damian", "s2x", If("{\"var\":\"nothing_here\",\"is\":\"unset\"}")) + "," + L("Oongka", "s2d")) + "," +
        Dlg("s2b", L("Oongka", "s2e") + "," + Br(Way(kWithKliff, L("Kliff", "s2f") + "," + L("Damian", "s2g") + "," + L("Oongka", "s2h"))) + "," +
                       L("Oongka", "s2i")) + "," +
        Dlg("s2c", L("Oongka", "s2j") + "," + L("Damian", "s2k")) + "," +
        // scenario 3: neither - the "otherwise" way; without one, stop (the default) or carry on
        Dlg("s3a", L("Oongka", "s3a") + "," + Br(Way(kWithKliff, L("Kliff", "s3k")) + "," + Way(kWithDamiane, L("Damian", "s3d")), Else(L("Oongka", "s3e"))) +
                       "," + L("Oongka", "s3z")) + "," +
        Dlg("s3b", L("Oongka", "s3m") + "," + Br(Way(kWithKliff, L("Kliff", "s3n")) + "," + Way(kWithDamiane, L("Damian", "s3o")), "\"ifNone\":\"stop\"") + "," +
                       L("Oongka", "s3p")) + "," +
        Dlg("s3c", L("Oongka", "s3q") + "," + Br(Way(kWithKliff, L("Kliff", "s3r")) + "," + Way(kWithDamiane, L("Damian", "s3s")), "\"ifNone\":\"continue\"") +
                       "," + L("Oongka", "s3t")) + "," +
        // nested branches
        Dlg("nest", L("Oongka", "n1") + "," +
                        Br(Way(kWithDamiane, Br(Way("{\"var\":\"mood\",\"is\":\"=\",\"value\":\"grumpy\"}", L("Damian", "n2")), Else(L("Damian", "n3"))))) + "," +
                        L("Oongka", "n4")) + "," +
        // groups and variables
        Dlg("logic", L("Oongka", "g0") + "," +
                         L("Oongka", "g1", If("{\"all\":[{\"present\":[\"Oongka\"]},{\"var\":\"x\",\"is\":\">=\",\"value\":2}]}")) + "," +
                         L("Oongka", "g2", If("{\"any\":[{\"present\":[\"Damian\"]},{\"var\":\"x\",\"is\":\"=\",\"value\":5}]}")) + "," +
                         L("Oongka", "g3", If("{\"not\":{\"any\":[{\"present\":[\"Damian\"]}]}}")) + "," +
                         L("Oongka", "g4", If("{\"var\":\"m\",\"is\":\"<\",\"value\":3}")) + "," +
                         L("Oongka", "g5", If("{\"var\":\"m\",\"is\":\"=\",\"value\":0}")) + "," +
                         L("Oongka", "g6", If("{\"var\":\"m\",\"is\":\">\",\"value\":0}")) + "," +
                         L("Oongka", "g7", If("{\"var\":\"w\",\"is\":\"=\",\"value\":\"grumpy\"}")) + "," +
                         L("Oongka", "g8", If("{\"var\":\"w\",\"is\":\"!=\",\"value\":3}")) + "," +
                         L("Oongka", "g9", If("{\"var\":\"w\",\"is\":\"<\",\"value\":3}")) + "," +
                         L("Oongka", "g10", If("{\"var\":\"f\",\"is\":\"=\",\"value\":true}")) + "," +
                         L("Oongka", "g11", If("{\"var\":\"f\",\"is\":\"set\"}")) + "," +
                         L("Oongka", "g12", If("{\"var\":\"m\",\"is\":\"unset\"}")) + "," +
                         L("Oongka", "g13", If("{\"flagsSet\":[\"f\"],\"flagsClear\":[\"m\"]}")) + "," +
                         L("Oongka", "g14", If("{\"bossesBeaten\":[1]}")) + "," +
                         L("Oongka", "g15", If("{\"all\":[{\"present\":[\"Oongka\"]}],\"label\":1}"))) + "," +
        // "the 3rd time, Kliff gets annoyed": played this = 2 (counted before this play)
        Dlg("third", L("Oongka", "t1") + "," +
                         Br(Way("{\"played\":\"this\",\"is\":\"=\",\"value\":2}", L("Oongka", "t3", "\"do\":[{\"add\":\"times_annoyed\",\"by\":1}]")),
                            Else(L("Oongka", "t2"))),
            "\"do\":[{\"set\":\"mood\",\"to\":\"grumpy\"}]") + "," +
        // changes: set / add / clear at line and dialogue level; a later line sees an earlier line's change
        Dlg("chg", L("Oongka", "c1", "\"do\":[{\"set\":\"a\",\"to\":5},{\"add\":\"b\",\"by\":2},{\"clear\":\"c\"}]") + "," +
                       L("Oongka", "c2", "\"do\":[{\"add\":\"a\",\"by\":-1.5},{\"set\":\"w2\",\"to\":\"calm\"}]") + "," +
                       L("Oongka", "c3", If("{\"var\":\"a\",\"is\":\"=\",\"value\":3.5}")),
            "\"setFlags\":[\"flag_a\"],\"clearFlags\":[\"flag_b\"],\"do\":[{\"add\":\"b\",\"by\":10},{\"set\":\"n2\",\"to\":true}]") + "," +
        // a dialogue that says nothing at all
        Dlg("nil", L("Damian", "z1", If(kWithDamiane)) + "," + L("Kliff", "z2", If(kWithKliff))) + "," +
        Dlg("nil2", Br(Way(kWithDamiane, L("Damian", "z3")))) + "," +
        // the game's talk cuts it off: a line's changes are not made twice when it plays again from the start
        Dlg("cutd", L("Oongka", "d1", "\"do\":[{\"add\":\"cnt\",\"by\":1}]") + "," + L("Kliff", "d2", "\"do\":[{\"add\":\"cnt\",\"by\":10}]") + "," +
                        L("Oongka", "d3")) + "," +
        // a rotation's pick: only who speaks lines that always play is needed
        "{\"id\":\"m1\",\"name\":\"m1\",\"enabled\":true,\"rotation\":\"r_b\",\"trigger\":{\"kind\":\"rotation\"},\"steps\":[" + L("Oongka", "r1") + "," +
            Br(Way(kWithDamiane, L("Damian", "r1d"))) + "]}," +
        // a line that plays only if, whose speaker is with you but too far to be heard
        Dlg("far", L("Oongka", "f1") + "," + L("Damian", "f2", If(kWithDamiane)) + "," + L("Oongka", "f3")) + "," +
        "{\"id\":\"m2\",\"name\":\"m2\",\"enabled\":true,\"rotation\":\"r_b\",\"trigger\":{\"kind\":\"rotation\"},\"priority\":5,\"steps\":[" + L("Damian", "r2") + "]}";
    Load(all, 0, ",\"rotations\":[{\"id\":\"r_b\",\"name\":\"rb\",\"enabled\":true,\"trigger\":{\"kind\":\"interval\",\"minMinutes\":8,\"maxMinutes\":15},"
                 "\"when\":{},\"chancePercent\":100,\"cooldownMinutes\":0,\"order\":\"shuffle\"}]");
    Arrive();
    {
        Guard lk(g_lock);
        Check(g_convs.size() == 17 && ConvOf("s1") && ConvOf("s1")->branching && ConvOf("s1")->steps.size() == 4 && ConvOf("s1")->blocks.size() == 1 &&
                  !ConvOf("s2c")->branching && ConvOf("logic")->steps.size() == 16,
              "the web tool's lines, branches and changes are read: every line at any depth in the file's order, each branch block once");
    }
    Check(Need("s1") == "Oongka" && Need("s2a") == "Oongka,Kliff" && Need("s2b") == "Oongka" && Need("s2c") == "Oongka,Damian" && Need("m1") == "Oongka" &&
              Need("m2") == "Damian" && Need("nil") == "",
          ("who must be with you: only the speakers of lines that always play, outside every branch (s1 '" + Need("s1") + "', s2a '" + Need("s2a") +
           "', a rotation member with Damiane only in a branch '" + Need("m1") + "', a dialogue whose lines all play only if: nobody)").c_str());

    // ---- scenario 1
    Who(true, true);
    const std::string both = ByHand("s1");
    Who(false, true);
    const std::string damOnly = ByHand("s1");
    std::string trail;
    {
        Guard lk(g_lock);
        const PlayRec* p = LastPlay("s1");
        trail = p ? p->reason : "";
    }
    Check(With(CastDamian) && !With(CastKliff) && both == "s1a s1k s1z" && damOnly == "s1a s1d s1z" &&
              trail.find("took the branch 'If Damiane is with you' (step 2)") != std::string::npos,
          ("scenario 1: one talks, then the first way that holds (Kliff's when he is with you: '" + both + "'; Damiane's when only she is: '" + damOnly +
           "'), then it carries on; its history says which way it took ('" + trail + "')").c_str());

    // ---- scenario 2
    Who(true, false);
    const std::string skip = ByHand("s2a");
    {
        Guard lk(g_lock);
        const PlayRec* p = LastPlay("s2a");
        trail = p ? p->reason : "";
        Check(skip == "s2a s2b s2d" && p && p->result == PlayPlayed && trail.find("skipped Damiane's line (line 3: Damiane is not with you (") == 0 &&
                  trail.find("skipped Damiane's line (line 4: Damiane is not with you") != std::string::npos,
              ("scenario 2: Damiane away - her lines with 'only if' are skipped, even one whose own condition holds, and the dialogue carries on and "
               "counts as said through ('" + skip + "'; '" + trail + "')").c_str());
    }
    std::string msg;
    const std::string stop = ByHand("s2b", &msg);
    {
        Guard lk(g_lock);
        const PlayRec* p = LastPlay("s2b");
        Check(stop == "s2e s2f" && p && p->result == PlayMissing && p->reason.find("Damiane is not with you (") == 0 &&
                  p->reason.find("and line 3 (Damiane's, step 2, way 1, step 2) has no 'only if' - the dialogue stops there") != std::string::npos,
              ("... a line without 'only if' inside a branch whose speaker is away stops the dialogue there ('" + stop + "'): 'a speaker was missing', not "
               "counted as played ('" + (p ? p->reason : std::string()) + "')").c_str());
    }
    {
        const int before = (int)mockline::shown.size();
        {
            Guard lk(g_lock);
            g_testFire.push_back("s2c");
        }
        Steps(4, 250);
        Check((int)mockline::shown.size() == before && Recent("s2c", "skipped: someone it needs is not here"),
              "... a line without 'only if' outside every branch makes its speaker needed: with Damiane away it does not start by itself");
    }
    Who(true, true);

    // ---- scenario 3
    Who(false, false);
    const std::string otherwise = ByHand("s3a");
    const std::string stops = AsIfItsMoment("s3b");
    const std::string carries = ByHand("s3c");
    {
        Guard lk(g_lock);
        const PlayRec* p = LastPlay("s3b");
        Check(otherwise == "s3a s3e s3z" && stops == "s3m" && p && p->result == PlayPlayed && PlayedCount("s3b") == 1 && carries == "s3q s3t",
              ("scenario 3, neither with you: the 'otherwise' way plays ('" + otherwise + "'); without one it stops there and counts as played (one line "
               "was said: '" + stops + "'), or with 'if none: carry on' goes on after the branch ('" + carries + "')").c_str());
        Check(p && p->reason.find("stopped: no branch matched (step 2; if none: stop)") != std::string::npos,
              ("... its history says it stopped: '" + (p ? p->reason : std::string()) + "'").c_str());
    }
    Who(true, true);

    // ---- nested branches
    const std::string n1 = ByHand("nest");
    SetV("mood", "\"grumpy\"");
    const std::string n2 = ByHand("nest");
    SetV("mood", "null");
    Check(n1 == "n1 n3 n4" && n2 == "n1 n2 n4", ("a branch inside a branch: 'otherwise' inside Damiane's way ('" + n1 + "'), then with mood = 'grumpy' its "
                                                  "first way ('" + n2 + "')").c_str());

    // ---- all / any / not, variables
    SetV("x", "1");
    SetV("w", "\"grumpy\"");
    SetV("f", "true");
    const std::string g1 = ByHand("logic");
    SetV("x", "2");
    Who(true, false);
    const std::string g2 = ByHand("logic");
    Who(true, true);
    Check(g1 == "g0 g2 g4 g5 g7 g8 g10 g11 g12 g13" && g2 == "g0 g1 g3 g4 g5 g7 g8 g10 g11 g12 g13",
          ("all / any / none of these, a variable without a value counting as 0 against a number (m < 3, m = 0 hold; m > 0 does not), a word "
           "('grumpy' = 'grumpy', is not 3, never less than 3), yes, has a value / has no value, flags as variables; a field or shape it does not "
           "know never holds: x 1 with Damiane '" + g1 + "'; x 2 without her '" + g2 + "'").c_str());

    // ---- the 3rd time: played this = 2, counted before this play; the dialogue's own change after it counts as played
    SetV("times_annoyed", "null");
    SetV("mood", "null");
    const std::string p1 = AsIfItsMoment("third");
    const std::string moodAfter1 = Var("mood");
    const std::string p2 = AsIfItsMoment("third");
    const std::string p3 = AsIfItsMoment("third");
    const std::string hand = ByHand("third");
    {
        Guard lk(g_lock);
        Check(p1 == "t1 t2" && moodAfter1 == "'grumpy'" && p2 == "t1 t2" && p3 == "t1 t3" && Var("times_annoyed") == "1" && PlayedCount("third") == 3 &&
                  hand == "t1 t2",
              ("'the 3rd time Kliff gets annoyed': the first two plays '" + p1 + "', the third (played 2 times before) '" + p3 + "', and its line adds 1 "
               "to times_annoyed (" + Var("times_annoyed") + "); after the first play mood = " + moodAfter1 + "; a play by hand does not count ('" + hand +
               "' and still 3 plays)").c_str());
    }

    // ---- changes at line and dialogue level
    SetV("a", "null");
    SetV("b", "null");
    SetV("c", "true");
    SetV("flag_b", "true");
    const std::string ch = AsIfItsMoment("chg");
    const std::string a = Var("a"), b = Var("b"), c = Var("c"), w2 = Var("w2"), n2v = Var("n2");
    {
        Guard lk(g_lock);
        Check(ch == "c1 c2 c3" && a == "3.5" && b == "12" && c == "none" && w2 == "'calm'" && n2v == "yes" && FlagOn("flag_a") && !FlagOn("flag_b"),
              ("set / add (a minus number takes away, a variable without a number counts as 0) / clear, by a line once it is said - a later line sees it "
               "(only if a = 3.5: '" + ch + "') - and by the dialogue once it counts as played, after its flags: a " + a + ", b " + b + ", c " + c + ", w2 " +
               w2 + ", n2 " + n2v).c_str());
    }
    ByHand("chg");
    Check(Var("a") == "3.5" && Var("b") == "14" && Var("n2") == "yes", ("by hand a line's changes are made (b +2: " + Var("b") +
                                                                       "); the dialogue's own are not (it does not count as played)").c_str());

    // ---- nothing to say: not counted as played
    Who(false, false);
    {
        const int before = (int)mockline::shown.size();
        AsIfItsMoment("nil");
        std::string nilMsg;
        const std::string nil2 = ByHand("nil2", &nilMsg);
        Guard lk(g_lock);
        const PlayRec* p = LastPlay("nil");
        const PlayRec* p2b = LastPlay("nil2");
        Check((int)mockline::shown.size() == before && PlayedCount("nil") == 0 && p && p->result == PlayConditions &&
                  p->reason == "nothing to say: no line's conditions held" && Recent("nil", "not started: nothing to say") && nil2.empty() &&
                  nilMsg == "nothing to say: none of the ways of the branch at step 1 holds" && p2b && p2b->result == PlayConditions,
              ("a dialogue that says no line at all does not count as played ('" + (p ? p->reason : std::string()) + "'; by hand: '" + nilMsg + "')").c_str());
    }
    Who(true, true);

    // ---- a rotation picks only among members whose needed speakers are with you
    Who(true, false);
    {
        const size_t mark = mockline::shown.size();
        {
            Guard lk(g_lock);
            g_testFire.push_back("r_b");
        }
        Steps(2, 250);
        RunOut();
        const std::string said = SaidSince(mark);
        Check(said == "r1", ("Damiane away: the rotation passes over the member she must speak in (priority 5) and picks the one with her only in a "
                             "branch, which skips that branch ('" + said + "')").c_str());
    }
    Who(true, true);

    // ---- with you (34 m) but beyond a hearing range of 10 m: a line that plays only if waits its 10 s for her, then is skipped
    SetSettingByName("hearingRangeMeters", 10, false, false);
    mock::SetPos(4, 101.0f + 34.0f, 20.0f, -50.0f);
    Step(250);
    const bool farWith = With(CastDamian);
    int farBefore;
    {
        Guard lk(g_lock);
        farBefore = PlayedCount("far");
    }
    const std::string farHand = ByHand("far");
    const std::string farAuto = AsIfItsMoment("far");
    {
        Guard lk(g_lock);
        const PlayRec* p = LastPlay("far");
        Check(farWith && farHand == "f1 f3" && farAuto == "f1 f3" && p && p->result == PlayPlayed &&
                  p->reason.find("skipped Damiane's line (line 2: Damiane was too far away to be heard (34 m") == 0 && PlayedCount("far") == farBefore + 1,
              ("Damiane with you at 34 m, lines heard up to 10 m: her line that plays only if waits 10 s for her to come nearer, then is skipped - by "
               "hand ('" + farHand + "') and by itself ('" + farAuto + "', counted as played: '" + (p ? p->reason : std::string()) + "'; with you " + (farWith ? "yes" : "no") + ")").c_str());
        g_player = PlayerSettings();
        EffectiveSettings();
    }
    mock::SetPos(4, 104.0f, 20.0f, -50.0f);
    Step(250);

    // ---- cut off by the game's talk, played again from the start: a line's changes are not made twice
    if (stage)
    {
        SetV("cnt", "null");
        const size_t mark = mockline::shown.size();
        char m[200];
        ConvStart("cutd", m, sizeof(m), HowHand);
        for (int i = 0; i < 40 && Said("d2") == 0; ++i) Step(250);
        Step(300);
        holdtest::Cutscene(0x276);
        Step(100);
        bool cut;
        {
            Guard lk(g_lock);
            cut = g_cut.active && g_cut.doneDo.size() == 1;
        }
        const std::string mid = Var("cnt");
        Steps(2, 2000);
        holdtest::Cutscene(0);
        Step(250);
        RunOut();
        const std::string said = SaidSince(mark);
        Check(cut && mid == "1" && said == "d1 d2 d1 d2 d3" && Var("cnt") == "11",
              ("a dialogue cut off at line 2 (line 1 had added 1) is played again from its first line; line 1's change is not made again: '" + said +
               "', cnt " + Var("cnt") + " (12 would be twice)").c_str());
    }
    else Check(false, "could prepare the stand-in cutscene");

    // ---- the menu: the tree with what holds now, the variables, the Memory list
    Who(false, true);
    {
        Guard lk(g_lock);
        g_openIds = {"s1", "third"};
    }
    InterlockedExchange(&g_liveDirty, 1);
    Step(250);
    {
        Guard lk(g_lock);
        std::vector<ConvLine> lines;
        AddDetails(*ConvOf("s1"), lines);
        bool header = false, wayNo = false, wayYes = false, line = false;
        for (const ConvLine& l : lines)
        {
            header = header || l.a.find("Its lines and branches (4 lines; who must be with you: Oongka)") == 0;
            wayNo = wayNo || (l.a.find("if Kliff is with you") != std::string::npos && l.mark == 2 && l.b.find("no - ") == 0);
            wayYes = wayYes || (l.a.find("if Damiane is with you") != std::string::npos && l.mark == 1 && l.b.find("yes - taken now") == 0);
            line = line || l.a.find("Line 3 - Damiane: s1d.") != std::string::npos;
        }
        std::vector<ConvLine> t;
        AddDetails(*ConvOf("third"), t);
        bool vars = false;
        for (const ConvLine& l : t) vars = vars || (l.a == "times_annoyed" && l.b == "= 1");
        std::vector<PageRow> rows;
        PageRows(TabMemory, rows);
        bool memVar = false, memFlag = false;
        for (const PageRow& r : rows)
        {
            memVar = memVar || (r.label == "Variable  times_annoyed" && r.value == "= 1" && r.kind == RowVar);
            memFlag = memFlag || (r.label == "Flag  flag_a" && r.value == "on" && r.kind == RowFlag);
        }
        Check(header && wayNo && wayYes && line && vars && memVar && memFlag,
              "the menu: a dialogue's details show its lines and branches with each way's condition and whether it holds now, the variables it uses "
              "with their values; the Memory list shows variables ('times_annoyed = 1') and flags ('flag_a on')");
        g_openIds.clear();
    }
    Who(true, true);

    // ---- the memory file: variables with a short history; an older save sees older values; an older file's flags
    {
        Memory keep;
        uint32_t keepClock;
        {
            Guard lk(g_lock);
            keep = g_mem;
            keepClock = g_memClock;
            g_mem = Memory();
            g_memClock = 100;
            VarValue v;
            v.t = VNum;
            v.n = 1;
            SetVar("hist", v);
            g_memClock = 200;
            v.n = 2;
            SetVar("hist", v);
            for (int i = 0; i < 30; ++i)
            {
                v.n = 100 + i;
                g_memClock = 300 + i;
                SetVar("long", v);
            }
            g_memClock = 150;
        }
        const std::string older = Var("hist");
        {
            Guard lk(g_lock);
            g_memClock = 250;
        }
        const std::string newer = Var("hist");
        std::string text;
        Memory back;
        {
            Guard lk(g_lock);
            g_mem.playthrough = 0x1234;
            text = MemoryToJson(g_mem, g_memClock);
        }
        const bool read = MemoryFromJson(text, back);
        size_t longKept = 0;
        for (const auto& kv : back.vars)
            if (kv.first == "long") longKept = kv.second.size();
        const bool shape = text.find("\"hist\": [{\"value\": 1, \"clock\": 100, \"ms\": ") != std::string::npos &&
                           text.find("{\"value\": 2, \"clock\": 200, \"ms\": ") != std::string::npos;
        // an older file (up to plugin 0.7.14): flags on and off; a name also in "vars" takes the variable
        Memory old;
        const bool oldRead = MemoryFromJson("{\"contract\":2,\"playthrough\":\"0000000000001234\",\"clock\":50,\"played\":{},"
                                            "\"flags\":{\"met_oongka\":{\"on\":true,\"ms\":1,\"clock\":20},\"gone\":{\"on\":false,\"ms\":2,\"clock\":30},"
                                            "\"both\":{\"on\":true,\"ms\":3,\"clock\":10}},"
                                            "\"vars\":{\"both\":[{\"value\":\"word\",\"clock\":40,\"ms\":4}]}}",
                                            old);
        std::string met, gone, bothV, missing;
        {
            Guard lk(g_lock);
            g_mem = old;
            g_memClock = 50;
            met = VarWords(VarNow("met_oongka"));
            gone = VarWords(VarNow("gone"));
            bothV = VarWords(VarNow("both"));
            missing = FlagOn("met_oongka") && !FlagOn("gone") ? "flags" : "?";
            g_memClock = 15;
            missing += FlagOn("met_oongka") ? " later-seen" : " later-hidden";
            g_mem = keep;
            g_memClock = keepClock;
        }
        Check(older == "1" && newer == "2" && read && longKept == 20 && shape,
              ("variables are kept per playthrough in its memory file, each with its last 20 changes and the story clock of each: loading an older save "
               "sees the older value (" + older + " before the second change, " + newer + " after)").c_str());
        Check(oldRead && met == "yes" && gone == "no value" && bothV == "'word'" && missing == "flags later-hidden",
              ("an older memory file's flags are read as variables (on = yes, off = no value), and a flag set later in the story than the loaded "
               "save counts as off; a name also in 'vars' takes the variable (" + met + ", " + gone + ", " + bothV + ", " + missing + ")").c_str());
    }

    // ---- limits: beyond them a dialogue is left out (the log says why)
    {
        std::string many;
        for (int i = 0; i < 201; ++i) many += (i ? "," : "") + L("Oongka", "x");
        std::string fine;
        for (int i = 0; i < 198; ++i) fine += (i ? "," : "") + L("Oongka", "x");
        std::string ways16;
        for (int i = 0; i < 16; ++i) ways16 += (i ? "," : "") + Way(kWithKliff, L("Kliff", "x"));
        const std::string ways17 = ways16 + "," + Way(kWithKliff, L("Kliff", "x"));
        std::string changes33;
        for (int i = 0; i < 33; ++i) changes33 += std::string(i ? "," : "") + "{\"set\":\"v" + std::to_string(i) + "\",\"to\":1}";
        std::string deep = "{\"present\":[\"Oongka\"]}", deep9 = deep;
        for (int i = 0; i < 8; ++i) deep = "{\"not\":" + deep + "}";
        for (int i = 0; i < 9; ++i) deep9 = "{\"not\":" + deep9 + "}";
        std::string parts64;
        for (int i = 0; i < 64; ++i) parts64 += (i ? "," : "") + std::string("{\"var\":\"p\",\"is\":\"set\"}");
        const std::string parts65 = parts64 + ",{\"var\":\"p\",\"is\":\"set\"}";
        const bool steps = !Parses(Dlg("big", many)) && Parses(Dlg("ok", fine + "," + Br(Way(kWithKliff, L("Kliff", "y"))))) &&
                           !Parses(Dlg("big2", fine + "," + Br(Way(kWithKliff, L("Kliff", "y") + "," + L("Kliff", "z")))));
        const bool depth = Parses(Dlg("d8", Nest(8, L("Oongka", "x")))) && !Parses(Dlg("d9", Nest(9, L("Oongka", "x"))));
        const bool ways = Parses(Dlg("w16", Br(ways16))) && !Parses(Dlg("w17", Br(ways17)));
        const bool chg = !Parses(Dlg("c33", L("Oongka", "x", "\"do\":[" + changes33 + "]")));
        const bool cond = Parses(Dlg("q8", L("Oongka", "x", If(deep)))) && !Parses(Dlg("q9", L("Oongka", "x", If(deep9)))) &&
                          Parses(Dlg("p64", L("Oongka", "x", If("{\"all\":[" + parts64 + "]}")))) &&
                          !Parses(Dlg("p65", L("Oongka", "x", If("{\"all\":[" + parts65 + "]}"))));
        const bool type = !Parses(Dlg("t", "{\"type\":\"jump\"}"));
        Check(steps && depth && ways && chg && cond && type,
              "limits: at most 200 steps counting every line and branch at every depth, branches 8 deep, 16 ways, 32 changes in one place, a "
              "condition 8 groups deep with 64 parts; beyond them, or a kind of step it does not know, the dialogue is left out");
    }
}
