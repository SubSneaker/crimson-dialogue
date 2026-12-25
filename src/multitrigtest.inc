// Offline checks for multiple start conditions on a dialogue (plugin 0.9.2, CONTRACT.md 6n). Included by selftest.inc
// after picktest.inc (uses autotest, roletest and picktest helpers); RunMultiTrigChecks runs in the stand-in world from
// RunAutoChecks, after the pick checks.

namespace multitrigtest
{
    using namespace autotest;
    using roletest::KnowStart;
    using roletest::Learn;
    using roletest::Next;
    using roletest::DamianeRejoins;
    using roletest::Used;
    using roletest::Forget;
    using roletest::M;
    using roletest::Role;

    static void SetGameTalk(bool on)
    {
        *(uint64_t*)((uint8_t*)mockline::manager + layout::kMgrFloor) = on ? 0x235 : 0;
    }

    static void CompleteMission(uint32_t key)
    {
        roletest::Mark();
        mock::SetMission(key, layout::kStateActive);
        Steps(3, 250);
        mock::SetMission(key, layout::kStateDone);
        Steps(3, 250);
    }

    static std::string Extra(const std::string& list) { return ",\"extraTriggers\":[" + list + "]"; }

    static bool HasWaiting(const char* id, int* count = nullptr, bool* isEvent = nullptr, int* trigIdx = nullptr)
    {
        int n = 0;
        for (const Waiting& w : g_dir.waiting)
            if (w.id == id)
            {
                ++n;
                if (isEvent) *isEvent = w.event;
                if (trigIdx) *trigIdx = w.trigIdx;
            }
        if (count) *count = n;
        return n > 0;
    }
}

static void RunMultiTrigChecks()
{
    using namespace multitrigtest;
    Log("self-test part 3zj: multiple start conditions on a dialogue (0.9.2, CONTRACT.md 6n)");

    // ---- 1. Supports word & parsing rules (extraTriggers, cap at 8, reject manual/rotation)
    {
        std::vector<std::string> sup;
        SenseSupports(sup);
        Check(HasId(sup, "multi_trigger"), "0.9.2: supports lists 'multi_trigger'");

        std::vector<Conversation> list, rots;
        char why[200] = {};
        const std::string json =
            "{\"contract\":2,\"conversations\":["
            "{\"id\":\"mt_p1\",\"name\":\"Two\",\"enabled\":true,\"steps\":[" + Line("controlled", "mt_p1") + "],"
            "\"trigger\":" + KnowStart("7001") + ",\"extraTriggers\":[{\"kind\":\"companion_joined\",\"who\":[\"Damian\"]},{\"kind\":\"manual\"},{\"kind\":\"rotation\"}]},"
            "{\"id\":\"mt_p2\",\"name\":\"Manual\",\"enabled\":true,\"steps\":[" + Line("controlled", "mt_p2") + "],"
            "\"trigger\":{\"kind\":\"manual\"},\"extraTriggers\":[" + KnowStart("7001") + "]},"
            "{\"id\":\"mt_p3\",\"name\":\"Cap\",\"enabled\":true,\"steps\":[" + Line("controlled", "mt_p3") + "],"
            "\"trigger\":" + KnowStart("7000") + ",\"extraTriggers\":[" +
                KnowStart("7001") + "," + KnowStart("7002") + "," + KnowStart("7003") + "," + KnowStart("7004") + "," +
                KnowStart("7005") + "," + KnowStart("7006") + "," + KnowStart("7007") + "," + KnowStart("7008") + "," + KnowStart("7009") + "]}"
            "]}";
        const bool ok = ParseConversations(json, list, why, sizeof(why), nullptr, nullptr, &rots);
        Check(ok && list.size() == 3 && TriggerCount(list[0]) == 2 && TriggerAt(list[0], 1).trig == TrigJoined,
              "0.9.2: extraTriggers parses extra starts and ignores manual/rotation entries");
        Check(ok && TriggerCount(list[1]) == 1 && list[1].rule.trig == TrigManual,
              "0.9.2: a manual dialogue ignores extraTriggers");
        Check(ok && TriggerCount(list[2]) == kMaxTriggers,
              "0.9.2: total starts on a dialogue are capped at 8");
    }

    // ---- 2. Inclusive OR (start 0 or start 1 plays it) & fresh chance roll on start 1 after start 0 misses
    mock::SetPos(1, 101.0f, 20.0f, -50.0f);
    mock::SetPos(4, 104.0f, 20.0f, -50.0f);
    mock::SetInWorld(4, 1, 1);
    Load(picktest::Conv("mt_or", "\"trigger\":" + KnowStart("7001") + Extra("{\"kind\":\"companion_joined\",\"who\":[\"Damian\"]}") +
                                 ",\"chancePercent\":100,\"repeat\":{\"mode\":\"always\",\"times\":1,\"cooldownMinutes\":0}"));
    Arrive();
    Learn(1);
    Check(Next() == "mt_or", "0.9.2: start 0 (knowledge_learned) fires a multi-start dialogue");
    Step(2000);
    DamianeRejoins();
    Check(Next() == "mt_or", "0.9.2: start 1 (companion_joined) also fires the same dialogue");

    Load(picktest::Conv("mt_ch", "\"trigger\":" + KnowStart("7001") + Extra("{\"kind\":\"companion_joined\",\"who\":[\"Damian\"]}") +
                                 ",\"chancePercent\":50,\"repeat\":{\"mode\":\"always\",\"times\":1,\"cooldownMinutes\":0}"));
    g_dir.testDice = false;
    g_dir.rng = 1;
    Arrive();
    bool missedA = false, hitBAfterMissA = false;
    for (int k = 0; k < 24 && !hitBAfterMissA; ++k)
    {
        roletest::Mark();
        Learn(1);
        const std::string rA = Next();
        if (rA.empty())
        {
            missedA = true;
            DamianeRejoins();
            if (Next() == "mt_ch") hitBAfterMissA = true;
        }
    }
    Check(missedA && hitBAfterMissA, "0.9.2: when start 0 misses its chance roll, start 1 rolls chance fresh and can fire");

    // ---- 3. Dedup while waiting (A + B both fire while game is talking -> plays ONCE) & while playing
    Load(picktest::Conv("mt_dedup", "\"trigger\":" + KnowStart("7001") + Extra("{\"kind\":\"companion_joined\",\"who\":[\"Damian\"]}") +
                                    ",\"chancePercent\":100,\"repeat\":{\"mode\":\"always\",\"times\":1,\"cooldownMinutes\":0}"));
    Arrive();
    SetGameTalk(true);
    Steps(3, 250);
    Learn(1);
    int wCount = 0;
    Check(HasWaiting("mt_dedup", &wCount) && wCount == 1, "0.9.2: start 0 queues the dialogue while the game talks");
    DamianeRejoins();
    Check(HasWaiting("mt_dedup", &wCount) && wCount == 1, "0.9.2: start 1 while already waiting does not queue a second copy");
    const size_t beforePlay = mockline::shown.size();
    SetGameTalk(false);
    for (int i = 0; i < 40 && mockline::shown.size() == beforePlay; ++i) Step(500);
    // Still playing first line: fire start 0 again -> must NOT queue a second play
    mock::SetKnowledge(1, 0);
    Step(250);
    mock::SetKnowledge(1, 1);
    Step(250);
    Check(!HasWaiting("mt_dedup"), "0.9.2: another start firing while the dialogue is playing is ignored");
    Finish();
    Steps(6, 500);
    Check(mockline::shown.size() == beforePlay + 1, "0.9.2: dialogue played exactly once when both starts fired");

    // ---- 4. Reaction promotion: ordinary start 0 waiting, then reaction start 1 fires -> promoted in place
    mock::SetMission(1000258, 0);
    Load(picktest::Conv("mt_promo", "\"trigger\":" + KnowStart("7001") +
                                    Extra("{\"kind\":\"quest_completed\",\"missions\":[1000258]}") +
                                    ",\"chancePercent\":100,\"repeat\":{\"mode\":\"always\",\"times\":1,\"cooldownMinutes\":0}"));
    Arrive();
    SetGameTalk(true);
    Steps(3, 250);
    Learn(1);
    bool ev = false;
    int ti = -1;
    Check(HasWaiting("mt_promo", &wCount, &ev, &ti) && wCount == 1 && !ev && ti == 0,
          "0.9.2: ordinary start 0 queues with event=false, trigIdx=0");
    CompleteMission(1000258);
    Check(HasWaiting("mt_promo", &wCount, &ev, &ti) && wCount == 1 && ev && ti == 1,
          "0.9.2: reaction start 1 promotes the waiting entry in place (still 1 entry, event=true, trigIdx=1)");
    SetGameTalk(false);
    Finish();

    // ---- 5. Independent per-trigger near_point tracking + interval reset across timers + NextMomentSec
    mock::SetPos(1, 0, 0, 0);
    Load(picktest::Conv("mt_near",
                        "\"trigger\":{\"kind\":\"near_point\",\"x\":200,\"y\":0,\"z\":0,\"radius\":20}" +
                        Extra("{\"kind\":\"near_point\",\"x\":-200,\"y\":0,\"z\":0,\"radius\":20}") +
                        ",\"chancePercent\":100,\"repeat\":{\"mode\":\"always\",\"times\":1,\"cooldownMinutes\":0}"));
    Arrive();
    roletest::Mark();
    mock::SetPos(1, 200, 0, 0);
    Steps(4, 250);
    Check(Next() == "mt_near", "0.9.2: near_point start 0 fires when entering spot 0");
    mock::SetPos(1, -200, 0, 0);
    Steps(4, 250);
    Check(Next() == "mt_near", "0.9.2: near_point start 1 tracks inside/outside independently and fires at spot 1");
    mock::SetPos(1, 101.0f, 20.0f, -50.0f);
    Steps(2, 250);

    Load(picktest::Conv("mt_timer",
                        "\"trigger\":{\"kind\":\"interval\",\"minMinutes\":10,\"maxMinutes\":10}" +
                        Extra("{\"kind\":\"interval\",\"minMinutes\":2,\"maxMinutes\":2}," + KnowStart("7002")) +
                        ",\"chancePercent\":100,\"repeat\":{\"mode\":\"always\",\"times\":1,\"cooldownMinutes\":0}"));
    Arrive();
    {
        const Conversation* c = FindConv(g_dir, "mt_timer");
        const int soonest = c ? NextMomentSec(g_dir, *c, ConvNow()) : -1;
        Check(soonest > 0 && soonest <= 125, "0.9.2: NextMomentSec returns the soonest timer across all starts");
    }
    const DWORD dueBefore0 = g_dir.nextDue[TrigKey("mt_timer", 0)];
    const DWORD dueBefore1 = g_dir.nextDue[TrigKey("mt_timer", 1)];
    Step(20000);
    Learn(2);
    Check(Next() == "mt_timer", "0.9.2: event start on a mixed timer+event dialogue fires it");
    Step(500);
    Check(g_dir.nextDue[TrigKey("mt_timer", 0)] > dueBefore0 && g_dir.nextDue[TrigKey("mt_timer", 1)] > dueBefore1,
          "0.9.2: playing via an event start resets every interval timer on that dialogue");

    // ---- 6. Per-trigger disabledTriggers: disabling one start keeps the other alive
    Load(picktest::Conv("mt_dis", "\"trigger\":" + KnowStart("7001") + Extra("{\"kind\":\"companion_joined\",\"who\":[\"Damian\"]}") +
                                  ",\"chancePercent\":100,\"repeat\":{\"mode\":\"always\",\"times\":1,\"cooldownMinutes\":0}"));
    Arrive();
    {
        Guard lk(g_lock);
        g_player.disabledTrig = 1u << TrigKnowledge;
    }
    InterlockedExchange(&g_liveDirty, 1);
    Step(250);
    {
        Guard lk(g_lock);
        const LiveEntry* lv = LiveOf("mt_dis");
        Check(lv && lv->could, "0.9.2: disabling one start kind in Settings leaves a multi-start dialogue able to play");
    }
    Learn(1);
    Check(Next().empty(), "0.9.2: the disabled start kind does not fire");
    DamianeRejoins();
    Check(Next() == "mt_dis", "0.9.2: the other enabled start kind still fires");
    {
        Guard lk(g_lock);
        g_player.disabledTrig = (1u << TrigKnowledge) | (1u << TrigJoined);
    }
    InterlockedExchange(&g_liveDirty, 1);
    Step(250);
    {
        Guard lk(g_lock);
        const LiveEntry* lv = LiveOf("mt_dis");
        Check(lv && !lv->could && lv->why.find("switched off in Settings") != std::string::npos,
              "0.9.2: disabling ALL start kinds in Settings blocks the dialogue in BuildLive");
        g_player.disabledTrig = 0;
    }

    // ---- 7. Trigger-local prerequisite (requireMissionsDone) only gates that start, not sibling starts
    mock::SetMission(1000259, 0);
    mock::SetMission(1000260, 0);
    Load(picktest::Conv("mt_req",
                        "\"trigger\":{\"kind\":\"quest_completed\",\"missions\":[1000259],\"requireMissionsDone\":[1000260]}" +
                        Extra(KnowStart("7002")) +
                        ",\"chancePercent\":100,\"repeat\":{\"mode\":\"always\",\"times\":1,\"cooldownMinutes\":0}"));
    Arrive();
    CompleteMission(1000259);
    Check(Next().empty(), "0.9.2: trigger-local requireMissionsDone blocks start 0 when its prerequisite is not done");
    Learn(2);
    Check(Next() == "mt_req", "0.9.2: sibling start 1 without that prerequisite still fires even when start 0's prereq is not done");
    mock::SetMission(1000260, layout::kStateDone);
    Step(500);
    CompleteMission(1000259);
    Check(Next() == "mt_req", "0.9.2: start 0 fires once its trigger-local requireMissionsDone is satisfied");

    // ---- 8. Rotation member with per-start roles (particular + own + alsoBackup)
    const std::string rotJson = picktest::Rots(picktest::Rot("r_mt", "Multi rot", "shuffle", "another"));
    Load(picktest::Conv("mt_m1", M("r_mt", Role("particular", KnowStart("7003")) +
                                   ",\"extraOwnStarts\":[{\"role\":\"own\",\"trigger\":{\"kind\":\"companion_joined\",\"who\":[\"Damian\"]}}]"
                                   ",\"alsoBackup\":true")) + "," +
         picktest::Conv("mt_m2", M("r_mt")),
         0, rotJson);
    Arrive();
    Forget("r_mt");
    Learn(3);
    Check(Next() == "mt_m1" && Used("r_mt").empty(),
          "0.9.2: rotation member's particular start plays ahead of the rotation and uses no backup turn");
    DamianeRejoins();
    Check(Next() == "mt_m1" && Used("r_mt").empty(),
          "0.9.2: rotation member's extra own start plays at its own moment and uses no backup turn");
    // Learning 7004 (not 7003) triggers rotation backup pick: both mt_m1 (alsoBackup) and mt_m2 take turns
    Learn(4);
    const std::string p1 = Next();
    Learn(4);
    const std::string p2 = Next();
    Check((p1 == "mt_m1" && p2 == "mt_m2") || (p1 == "mt_m2" && p2 == "mt_m1"),
          "0.9.2: alsoBackup member also takes turns as a backup when its rotation picks");
    // Disabling its own start kinds in Settings must not stop its backup role
    {
        Guard lk(g_lock);
        g_player.disabledTrig = (1u << TrigJoined);
    }
    Forget("r_mt");
    InterlockedExchange(&g_liveDirty, 1);
    Step(250);
    {
        const std::vector<ConvLine> rows = picktest::Details("mt_m1");
        Check(picktest::HasRow(rows, "How it starts"), "0.9.2: AddDetails builds cleanly for multi-start alsoBackup member");
        Guard lk(g_lock);
        g_player.disabledTrig = 0;
    }

    // ---- 9. test_trigger with triggerIndex fires the chosen start
    Load(picktest::Conv("mt_ti", "\"trigger\":" + KnowStart("7001") +
                                 Extra("{\"kind\":\"quest_completed\",\"missions\":[1000258]}") +
                                 ",\"chancePercent\":100,\"repeat\":{\"mode\":\"always\",\"times\":1,\"cooldownMinutes\":0}"));
    Arrive();
    SetGameTalk(true);
    Steps(3, 250);
    {
        Guard lk(g_lock);
        g_testFire.push_back(TestFireReq{"mt_ti", 1});
    }
    Step(250);
    Check(HasWaiting("mt_ti", &wCount, &ev, &ti) && wCount == 1 && ev && ti == 1,
          "0.9.2: test_trigger with triggerIndex=1 fires start 1 as a reaction");
    SetGameTalk(false);
    Finish();
}
