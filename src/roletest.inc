// Offline checks for a dialogue in a rotation that keeps its own start (plugin 0.9.0, CONTRACT.md 6l), and for the Visione
// judgements of 0.9.0 (a memory that could not be named; the last line cut off as the memory closes). Included by selftest.inc;
// RunRoleChecks runs in the stand-in world (from RunAutoChecks, after the branch checks). Knowledge entries 7000..7011 of the
// stand-in table are "learned" by setting their level; Damiane (stand-in actor 4) joins by coming back into the world.

namespace roletest
{
    using namespace autotest;

    static std::string Conv(const char* id, const char* speaker, const std::string& rest) { return autotest::Conv(id, speaker, rest.c_str()); }

    // a member of rotation `rot`: "trigger" rotation (as every web tool writes it, so older plugins see no change), plus `more`
    static std::string M(const char* rot, const std::string& more = "")
    {
        return "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"" + std::string(rot) + "\"" + more;
    }
    // what a particular or own member adds: its role and its own start
    static std::string Role(const char* role, const std::string& start)
    {
        return ",\"rotationRole\":\"" + std::string(role) + "\",\"ownStart\":" + start;
    }
    static std::string KnowStart(const std::string& keys) { return "{\"kind\":\"knowledge_learned\",\"knowledge\":[" + keys + "]}"; }
    static std::string Rot(const char* id, const char* name, const std::string& trigger, const std::string& rest = "\"chancePercent\":100,\"cooldownMinutes\":0")
    {
        return std::string("{\"id\":\"") + id + "\",\"name\":\"" + name + "\",\"enabled\":true,\"trigger\":" + trigger + "," + rest + ",\"order\":\"shuffle\"}";
    }

    // the game's lines handed over so far: what an event sets off is looked for after this mark (it may start within the event's steps)
    static size_t g_mark = 0;
    static void Mark() { g_mark = mockline::shown.size(); }

    // knowledge entry 7000 + i is learned (its level 0 is read first, so going to 1 is news)
    static void Learn(int i)
    {
        Mark();
        mock::SetKnowledge(i, 0);
        Steps(5, 250);
        mock::SetKnowledge(i, 1);
        Steps(5, 250);
    }

    // after an event: what played first since its mark (its id), "" when nothing did within 25 s
    static std::string Next()
    {
        const size_t before = g_mark;
        for (int i = 0; i < 25 && mockline::shown.size() == before; ++i) Step(1000);
        Finish();
        Mark();
        if (mockline::shown.size() == before) return "";
        const std::string f = mockline::shown[before].voiceFile;
        return f.rfind("unique_x_", 0) == 0 ? f.substr(9) : f;
    }

    static std::string Used(const char* rot)
    {
        Guard lk(g_lock);
        std::string out;
        if (const std::vector<std::string>* t = TurnsOf(rot, false))
            for (const std::string& id : *t) out += (out.empty() ? "" : ",") + id;
        return out;
    }

    static void Forget(const char* rot)
    {
        Guard lk(g_lock);
        if (std::vector<std::string>* t = TurnsOf(rot, false)) t->clear();
    }

    static bool Decided(const char* id, const char* part)
    {
        for (const Decision& d : g_dir.recent)
            if (d.id == id && d.what.find(part) != std::string::npos) return true;
        return false;
    }

    // Damiane leaves (not in the world by the game's own bytes) and comes back: "companion_joined" for her
    static void DamianeRejoins()
    {
        Mark();
        mock::SetInWorld(4, 0, 1);
        Steps(4, 250);
        mock::SetInWorld(4, 1, 1);
        Steps(2, 250);
    }

    static bool Damiane()
    {
        Guard lk(g_lock);
        return (g_now.presentMask >> CastDamian) & 1;
    }

    static const Conversation* Entry(const char* id)
    {
        for (const Conversation& c : g_convs)
            if (c.id == id) return &c;
        return nullptr;
    }

    // a memory with `full` lines said through, then (lastLen > 0) one more line cut off as the memory closes, `lastLen - 2.25` s
    // before its end (the last reading before the scene closes sees it 2.25 s in); `earlierCut`: the line before the last is cut off by it (taken off with 3 s left)
    static void WatchCut(const char* scene, int full, float lastLen, bool earlierCut)
    {
        Mark();
        mockline::ListClear();
        mockvis::Scene(0x10000123, (std::string("binarydev__/stageseq/memory/") + scene).c_str());
        mockvis::On(0x10000123);
        Steps(16, 250);
        for (int i = 0; i < full; ++i)
        {
            const bool cutThis = earlierCut && i == full - 1;
            mockline::ListAdd(940 + i, cutThis ? 4.0f : 2.0f, 0xB0100500);
            Steps(cutThis ? 4 : 10, 250);
        }
        if (lastLen > 0)
        {
            mockline::ListAdd(960, lastLen, 0xB0100500);      // the same speaker: an earlier line still on is cut off by it
            Steps(10, 250);
            mockline::ListRemove(960);                        // the scene closes, its line with it
        }
        mockvis::Off();
        Steps(2, 250);
    }
}

static void RunRoleChecks()
{
    using namespace autotest;
    using namespace roletest;
    Log("self-test part 3zh: a dialogue in a rotation keeps its own start, chance and how often (0.9.0, CONTRACT.md 6l)");
    mock::Build();
    mock::SetRegions(1, {4});
    mock::SetQuest(layout::kFirstQuest, 5, 111111, 222222);
    mockline::Reset();
    mockline::InstallHold();
    holdtest::InstallStage();
    refreshSpeakers = true;

    // ---- reading the file
    {
        std::vector<Conversation> list, rots;
        std::vector<Area> areas;
        AutoSettings defaults;
        char why[200];
        const std::string text =
            "{\"contract\":2,\"conversations\":[" +
            Conv("p", "controlled", M("r_x", Role("particular", KnowStart("7003,7006")) + ",\"chancePercent\":40,\"repeat\":{\"mode\":\"once\"}")) + "," +
            Conv("o", "controlled", M("r_x", Role("own", "{\"kind\":\"companion_joined\",\"who\":[\"Damian\"]}"))) + "," +
            Conv("b", "controlled", M("r_x")) + "," +
            Conv("old", "controlled", M("r_x", ",\"ownStart\":" + KnowStart("7003"))) + "," +            // an own start without a role
            Conv("odd", "controlled", M("r_x", Role("special", KnowStart("7003")))) + "," +              // a role this plugin does not know
            Conv("hand", "controlled", M("r_x", Role("own", "{\"kind\":\"manual\"}"))) + "," +             // an own start that cannot start anything
            Conv("none", "controlled", M("r_x", ",\"rotationRole\":\"particular\"")) +                       // no own start
            "],\"rotations\":[" + Rot("r_x", "X", KnowStart("")) + "]}";
        const bool ok = ParseConversations(text, list, why, sizeof(why), &defaults, &areas, &rots);
        auto at = [&](const char* id) -> const Conversation* {
            for (const Conversation& c : list)
                if (c.id == id) return &c;
            return nullptr;
        };
        const Conversation *p = at("p"), *o = at("o"), *b = at("b"), *old = at("old"), *odd = at("odd"), *hand = at("hand"), *none = at("none");
        Check(ok && p && o && b && p->role == RoleParticular && p->rotation == "r_x" && p->rule.trig == TrigKnowledge && p->rule.knowledge.size() == 2 &&
                  p->rule.knowledge[1] == 7006 && p->rule.chance == 40 && p->rule.repeatMode == RepeatOnce && o->role == RoleOwn && o->rule.trig == TrigJoined &&
                  o->rule.whoMask == (1u << CastDamian) && b->role == RoleBackup && b->rule.trig == TrigRotation,
              "reads a member's role and its own start (particular: its knowledge entries; own: Damiane joining), with its own chance and how often; "
              "a member without a role is a backup that takes turns, as before");
        Check(old && odd && hand && none && old->role == RoleBackup && old->rule.trig == TrigRotation && odd->role == RoleBackup && odd->rule.trig == TrigRotation &&
                  hand->role == RoleBackup && hand->rule.trig == TrigRotation && none->role == RoleBackup && none->rule.trig == TrigRotation,
              "an own start without a role, a role it does not know, an own start 'by hand only' and a role without an own start: each stays a backup "
              "(the log says why), as an older plugin treats it");
        std::vector<std::string> words;
        SenseSupports(words);
        Check(std::find(words.begin(), words.end(), "rotation:own_start") != words.end(), "the web tool is told 'rotation:own_start' (state.json supports)");
    }

    // ---- the knowledge rotation: an own member, two particular ones, two backups (the own and particular ones listed first, so
    // a pick that took them would show at once: with fixed dice the rotation picks the first it may)
    const std::string rotKnow = ",\"rotations\":[" + Rot("r_know", "Knowledge talk", KnowStart("")) + "]";
    const std::string kms =
        Conv("ko", "controlled", M("r_know", Role("own", "{\"kind\":\"companion_joined\",\"who\":[\"Damian\"]}"))) + "," +
        Conv("kp_a", "controlled", M("r_know", Role("particular", KnowStart("7003,7006")) + ",\"priority\":2")) + "," +
        Conv("kp_c", "controlled", M("r_know", Role("particular", KnowStart("7006")) + ",\"priority\":5")) + "," +
        Conv("kb1", "controlled", M("r_know")) + "," + Conv("kb2", "controlled", M("r_know"));
    mockline::Reset();
    Load(kms, 0, rotKnow);
    Arrive();
    Forget("r_know");
    {
        Guard lk(g_lock);
        const Conversation *kp = Entry("kp_a"), *ko = Entry("ko"), *kb = Entry("kb1");
        const std::string wp = kp ? StartWords(*kp) : "", wo = ko ? StartWords(*ko) : "", wb = kb ? StartWords(*kb) : "";
        Check(wp.rfind("When you learn ", 0) == 0 && wp.find(" - ahead of the rotation 'Knowledge talk', whose other dialogues are the backup") != std::string::npos &&
                  wo == "When Damiane joins you (listed in the rotation 'Knowledge talk', whose conditions and switch also apply)" &&
                  wb == "When its rotation 'Knowledge talk' picks it (a backup)",
              ("the menu says how each starts in its role: '" + wp + "' / '" + wo + "' / '" + wb + "'").c_str());
    }
    Learn(3);
    const std::string n1 = Next();
    Check(n1 == "kp_a" && Used("r_know").empty() && Decided("r_know", "no backup this time: 'kp_a' was made for this moment and goes first"),
          ("an entry a particular dialogue is made for: that one plays, not a backup; it takes no turn in the rotation's round (" + n1 + ")").c_str());
    Learn(5);
    const std::string n2 = Next();
    Check(n2 == "kb1" && Used("r_know") == "kb1",
          ("any other entry: the rotation picks a backup - never the own or the particular dialogue listed before it (" + n2 + ", turns '" + Used("r_know") + "')").c_str());
    Learn(3);
    const std::string n3 = Next();
    Check(n3 == "kp_a" && Used("r_know") == "kb1", ("the particular one again: never held back by rounds, and still no turn (" + n3 + ")").c_str());
    Learn(6);
    const std::string n4 = Next();
    Check(n4 == "kp_c" && Decided("kp_a", "passed over: 'kp_c' was also made for this moment and goes first (priority 5 there, 2 here)") && Used("r_know") == "kb1",
          ("two particular dialogues made for the same entry: one plays, the higher priority (" + n4 + ")").c_str());
    Learn(7);
    const std::string n5 = Next();
    Check(n5 == "kb2" && Used("r_know") == "kb1,kb2", ("the backups go on taking turns as before (" + n5 + ")").c_str());
    const bool withDamiane = Damiane();
    DamianeRejoins();
    const std::string n6 = Next();
    Check(withDamiane && Damiane() && n6 == "ko" && Used("r_know") == "kb1,kb2",
          ("an own dialogue plays at its own moment (Damiane joining) and takes no turn (" + n6 + ")").c_str());
    {
        Guard lk(g_lock);
        g_openIds = {"r_know"};
    }
    Step(250);
    {
        Guard lk(g_lock);
        std::string ko, kp, kb;
        auto at = g_liveAt.find("r_know");
        if (at != g_liveAt.end())
            for (const CondItem& c : g_live[at->second].members)
            {
                if (c.text == "ko") ko = c.value;
                if (c.text == "kp_a") kp = c.value;
                if (c.text == "kb1") kb = c.value;
            }
        bool row = false;
        for (const ComingRow& r : g_coming) row = row || (r.id == "ko" && r.text.find("listed in the rotation 'Knowledge talk'") != std::string::npos);
        Check(ko == "at its own moment (not one of the backups) - ready when that moment comes" &&
                  kp == "first for its own moment (not one of the backups) - ready when that moment comes" && kb.rfind("backup - ", 0) == 0 && row,
              ("the rotation's details mark each one: '" + ko + "' / '" + kp + "' / '" + kb + "'; Coming up lists the own one at its own moment").c_str());
        g_openIds.clear();
    }
    {
        Guard lk(g_lock);
        g_testFire.push_back("kp_a");
    }
    Mark();
    Step(300);
    const std::string n7 = Next();
    Check(n7 == "kp_a" && Decided("kp_a", "its own moment came - made for it") && Used("r_know") == "kb1,kb2",
          ("'as if its moment came' on a particular dialogue: as if its own start had come (" + n7 + ")").c_str());

    // ---- the rotation's switches and conditions count for them; "Start when its rotation picks it" does not; their own kind's does
    {
        Guard lk(g_lock);
        g_player.disabled.push_back("r_know");
    }
    Learn(3);
    const std::string s1 = Next();
    DamianeRejoins();
    const std::string s2 = Next();
    {
        Guard lk(g_lock);
        g_player.disabled.clear();
        g_player.disabledTrig |= 1u << TrigRotation;
    }
    Check(s1.empty() && s2.empty(), "the rotation switched off in the game: its particular and own dialogues are silent too");
    Learn(3);
    const std::string s3 = Next();
    Learn(5);
    const std::string s4 = Next();
    {
        Guard lk(g_lock);
        g_player.disabledTrig = 1u << TrigKnowledge;
    }
    Check(s3 == "kp_a" && s4.empty(), ("'Start when its rotation picks it' off: the backups are silent, the particular one plays at its own start (" + s3 + ")").c_str());
    Learn(3);
    const std::string s5 = Next();
    {
        Guard lk(g_lock);
        g_player.disabledTrig = 0;
    }
    Check(s5.empty(), "its own kind of start switched off ('Start on learning something'): it is silent");
    Load(kms, 0, ",\"rotations\":[{\"id\":\"r_know\",\"name\":\"Knowledge talk\",\"enabled\":false,\"trigger\":" + KnowStart("") +
                     ",\"chancePercent\":100,\"order\":\"shuffle\"}]");
    Arrive();
    {
        Guard lk(g_lock);
        Check(!g_rotations.empty() && !g_rotations[0].enabled, "(a rotation switched off in the web tool is read)");
    }
    Learn(3);
    const std::string s6 = Next();
    DamianeRejoins();
    const std::string s7 = Next();
    Check(s6.empty() && s7.empty(), "the rotation switched off in the web tool: its particular and own dialogues are silent too");

    // ---- the rotation's conditions count; its chance and its own wait do not
    Load(kms, 0, ",\"rotations\":[" + Rot("r_know", "Knowledge talk", KnowStart(""), "\"when\":{\"flagsSet\":[\"rk_on\"]},\"chancePercent\":100") + "]");
    Arrive();
    Learn(3);
    const std::string w1 = Next();
    const bool w1why = Decided("kp_a", "(a condition of its rotation 'Knowledge talk')");
    DamianeRejoins();
    const std::string w2 = Next();
    {
        Guard lk(g_lock);
        SetFlag("rk_on", true);
    }
    Learn(3);
    const std::string w3 = Next();
    Check(w1.empty() && w1why && w2.empty() && w3 == "kp_a",
          "the rotation's conditions apply to its particular and own dialogues ('skipped: ... (a condition of its rotation ...)'), and once they hold it plays");
    {
        Guard lk(g_lock);
        SetFlag("rk_on", false);
    }
    Load(kms, 0, ",\"rotations\":[" + Rot("r_know", "Knowledge talk", KnowStart(""), "\"chancePercent\":0,\"cooldownMinutes\":60") + "]");
    Arrive();
    Learn(3);
    const std::string c1 = Next();
    Learn(5);
    const std::string c2 = Next();
    Check(c1 == "kp_a" && c2.empty() && Decided("r_know", "skipped: chance"),
          "the rotation's chance (0 % here) keeps its backups quiet, not its particular dialogue");
    Load(kms, 0, ",\"rotations\":[" + Rot("r_know", "Knowledge talk", KnowStart(""), "\"chancePercent\":100,\"cooldownMinutes\":60") + "]");
    Arrive();
    Forget("r_know");
    Learn(3);
    const std::string c3 = Next();
    Learn(5);
    const std::string c4 = Next();
    Learn(3);
    const std::string c5 = Next();
    Learn(7);
    const std::string c6 = Next();
    Check(c3 == "kp_a" && c4 == "kb1" && c5 == "kp_a" && c6.empty(),
          ("the rotation's own wait (an hour): a particular play does not start it (a backup plays next), and it does not hold the particular one back "
           "(" + c3 + "," + c4 + "," + c5 + ",'" + c6 + "')").c_str());

    // ---- a backup's own chance counts now
    Load(Conv("kb1", "controlled", M("r_know", ",\"chancePercent\":50")) + "," + Conv("kb2", "controlled", M("r_know")), 0, rotKnow);
    Arrive();
    Forget("r_know");
    g_dir.testRoll = 60;
    Learn(5);
    const std::string h1 = Next();
    g_dir.testRoll = 0;
    Forget("r_know");
    Learn(5);
    const std::string h2 = Next();
    Check(h1 == "kb2" && Decided("kb1", "passed over this time by the rotation 'Knowledge talk': its own chance (50 %) did not come up") && h2 == "kb1",
          ("a backup whose own chance misses (50 %, the dice at 60) is passed over this time, and the log says so; when it comes up it can be picked (" + h1 +
           ", " + h2 + ")").c_str());

    // ---- how often: a particular one set to "once"; when it may not play, the rotation's backup plays
    Load(Conv("kp_once", "controlled", M("r_know", Role("particular", KnowStart("7008")) + ",\"repeat\":{\"mode\":\"once\",\"times\":1,\"cooldownMinutes\":0}")) +
             "," + Conv("kb1", "controlled", M("r_know")),
         0, rotKnow);
    Arrive();
    Forget("r_know");
    Learn(8);
    const std::string r1 = Next();
    Learn(8);
    const std::string r2 = Next();
    Check(r1 == "kp_once" && r2 == "kb1" && Decided("kp_once", "skipped: already played in this playthrough"),
          ("'once': it plays the first time; the next time it may not, so the rotation picks a backup for that entry (" + r1 + ", " + r2 + ")").c_str());

    // ---- equal priority: the rotation's order among them (in turn: the one listed first)
    Load(Conv("pe1", "controlled", M("r_eq", Role("particular", KnowStart("7009")) + ",\"priority\":1")) + "," +
             Conv("pe2", "controlled", M("r_eq", Role("particular", KnowStart("7009")) + ",\"priority\":1")) + "," + Conv("pb", "controlled", M("r_eq")),
         0, ",\"rotations\":[{\"id\":\"r_eq\",\"name\":\"Even\",\"enabled\":true,\"trigger\":" + KnowStart("") + ",\"chancePercent\":100,\"order\":\"in_order\"}]");
    Arrive();
    Learn(9);
    const std::string e1 = Next();
    const std::string e2 = Next();
    Check(e1 == "pe1" && e2.empty() && Decided("pe2", "the same priority; it is listed first in the rotation"),
          ("two particular dialogues of the same priority for one entry, 'in order': only the one listed first plays (" + e1 + ")").c_str());

    // ---- Visione memories: a rotation for any memory watched to the end, a particular dialogue for 'Sinkhole' (without "to the end")
    const bool visReady = g_sense.visione && g_sense.vtSpecialPart && g_sense.spList && g_sense.stageMap;
    Check(visReady, "the Visione's route is pinned down (for the checks below)");
    if (!visReady) return;
    mockvis::Build();
    mockvis::tableGlobal = (uint64_t)mockvis::table;
    g_visCheckAt = 0;
    Steps(2, 250);
    using visionetest::Watch;
    const std::string rotVis = ",\"rotations\":[" + Rot("r_vis", "After a memory", "{\"kind\":\"visione_memory\",\"memories\":[],\"toTheEnd\":true}") + "]";
    Load(Conv("vp_sink", "controlled", M("r_vis", Role("particular", "{\"kind\":\"visione_memory\",\"memories\":[\"cd_seq_memory_sinkhole_0001\"]}") +
                                                      ",\"priority\":4")) +
             "," + Conv("vb1", "controlled", M("r_vis")) + "," + Conv("vb2", "controlled", M("r_vis")),
         0, rotVis);
    VisioneReset();
    Arrive();
    Forget("r_vis");
    {
        Guard lk(g_lock);
        const Conversation* vp = Entry("vp_sink");
        const std::string w = vp ? StartWords(*vp) : "";
        Check(w == "After watching the Visione memory 'Sinkhole' - ahead of the rotation 'After a memory', whose other dialogues are the backup (it plays right "
                   "after, ahead of the usual gap)",
              ("the menu: '" + w + "'").c_str());
    }
    Mark();
    Watch("cd_seq_memory_sinkhole_0001", 1);                  // skipped: 1 of its 6 lines
    const std::string v1 = Next();
    const bool v1why = Decided("r_vis", "was not watched to the end");
    Mark();
    Watch("cd_seq_memory_abyss_platform_0001", 0);            // another memory, without spoken lines, to the end
    const std::string v2 = Next();
    Mark();
    Watch("cd_seq_memory_sinkhole_0001", 6);                  // 'Sinkhole' to the end
    const std::string v3 = Next();
    Check(v1 == "vp_sink" && v1why && v2 == "vb1" && v3 == "vp_sink" && Used("r_vis") == "vb1",
          ("after 'Sinkhole' skipped its own dialogue plays (it does not ask for the end; the rotation does, so no backup); after another memory watched to "
           "the end a backup; after 'Sinkhole' to the end its own dialogue again, ahead of the backups: " + v1 + "," + v2 + "," + v3).c_str());

    // ---- a memory that could not be named: not counted as watched to the end (0.9.0)
    Load(Conv("vb1", "controlled", M("r_vis")) + "," + Conv("v_anyc", "controlled", "\"trigger\":{\"kind\":\"visione_memory\"}"), 0, rotVis);
    Arrive();
    mockvis::NoScene();
    Mark();
    mockline::ListClear();
    mockvis::On(0x10000123);
    Steps(32, 250);                                            // 8 seconds, no lines on screen
    mockvis::Off();
    Steps(2, 250);
    bool notKnown, inHistory = false;
    {
        Guard lk(g_lock);
        notKnown = g_visView.hasLast && g_visView.lastMem < 0 && !g_visView.lastToEnd && g_visView.lastWhy == kVisNotKnownWhy;
        for (const PlayRec& p : g_mem.plays) inHistory = inHistory || (p.id == "r_vis" && p.result == PlayConditions && p.reason == kVisNotKnownWhy);
    }
    const bool decided = Decided("r_vis", "not started: which memory it was is not known, so not counted as watched to the end");
    const std::string u1 = Next();
    const std::string rowUnknown = visionetest::NowValue("Visione memory");
    Check(notKnown && decided && inHistory && u1 == "v_anyc" && rowUnknown.find("not counted as watched to the end (which one it was is not known)") != std::string::npos,
          ("a memory of 8 s that could not be named (no lines): not known to have been watched to the end - the 'to the end' rotation does not start "
           "(log and history say why), a start for any memory still does (Now: '" + rowUnknown + "')").c_str());

    // ---- (0.9.0) with the scene not found (as on 2.06), a memory is named the moment a line of it comes on screen, not at the next
    // once-a-second look
    mockline::ListClear();
    mockvis::On(0x10000123);
    Steps(3, 250);
    const int t0 = g_visTrack.tries;
    for (int i = 0; i < 8 && g_visTrack.tries == t0; ++i) Step(250);   // right after a look made on the clock
    const int t1 = g_visTrack.tries;
    mockline::ListAdd(970, 3.0f, 0xB0100500);
    static mockline::Block voice{(char*)"unique_damian_memory_sinkhole_0001_npc_00_00003", 0, 1};
    for (int i = 0; i < mockline::kListMax; ++i)
        if (mockline::listUsed[i] && *(int32_t*)(mockline::listRec[i].b + 0x1C) == 970) *(uint64_t*)(mockline::listRec[i].b + layout::kRecVoiceFile) = (uint64_t)&voice;
    Step(250);
    const bool namedAtOnce = g_visTrack.mem == visionetest::Index("cd_seq_memory_sinkhole_0001") && g_visTrack.tries == t1 && t1 > t0;
    Check(namedAtOnce, "with the scene not found, the memory is named in the same reading its first line comes on screen (its voice file names it)");
    mockvis::Off();
    Steps(2, 250);
    Next();
    mockvis::Scene(0x10000123, "binarydev__/stageseq/memory/cd_seq_memory_sinkhole_0001");

    // ---- the last line cut off as the memory closes (0.9.0, the user's rule): every line said, only the last one cut, at most 3 s left
    Load(Conv("v_end", "controlled", "\"trigger\":{\"kind\":\"visione_memory\",\"toTheEnd\":true}"));
    Arrive();
    WatchCut("cd_seq_memory_sinkhole_0001", 5, 4.35f, false); // 'Sinkhole' has 6 spoken lines: 5 through, the 6th cut with 2.1 s left
    bool toEnd;
    float left;
    {
        Guard lk(g_lock);
        toEnd = g_visView.lastToEnd && g_visView.lastWhy.empty() && g_visView.lastLines == 6;
        left = g_visView.lastLineLeft;
    }
    const std::string rowLast = visionetest::NowValue("Visione memory");
    const std::string l1 = Next();
    Check(toEnd && left > 2.05f && left < 2.15f && l1 == "v_end" && rowLast.find("to the end (its last line still had 2.1 s left as it closed)") != std::string::npos,
          ("every spoken line said and only the last one cut off with 2.1 s left as it closed: watched to the end, and its 'to the end' start comes "
           "(Now: '" + rowLast + "')").c_str());
    WatchCut("cd_seq_memory_sinkhole_0001", 5, 5.75f, false); // the last line cut with 3.5 s left
    bool skipLong;
    {
        Guard lk(g_lock);
        skipLong = !g_visView.lastToEnd && g_visView.lastWhy == "one of its lines was cut off with 3.5 s left as it ended";
    }
    const std::string l2 = Next();
    WatchCut("cd_seq_memory_sinkhole_0001", 5, 4.35f, true);  // the line before the last cut off by it, then the last with 2.1 s left
    bool skipEarlier;
    {
        Guard lk(g_lock);
        skipEarlier = !g_visView.lastToEnd && g_visView.lastWhy.find("cut off") != std::string::npos && g_visView.lastLines == 6;
    }
    const std::string l3 = Next();
    WatchCut("cd_seq_memory_sinkhole_0001", 4, 4.35f, false); // only 5 of its 6 lines said, the last of them cut with 2.1 s left
    bool skipMissing;
    {
        Guard lk(g_lock);
        skipMissing = !g_visView.lastToEnd && g_visView.lastWhy.find("cut off") != std::string::npos && g_visView.lastLines == 5;
    }
    const std::string l4 = Next();
    Check(skipLong && skipEarlier && skipMissing && l2.empty() && l3.empty() && l4.empty(),
          "still skipped: the last line cut off with more than 3 s left; an earlier line cut off too; a line never said - and the 'to the end' start does "
          "not come");

    mockvis::Off();
    VisioneReset();
    Steps(2, 250);
    mock::comps[1][g_sense.spSlot / 8] = 0;
}
