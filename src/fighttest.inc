// Offline checks for fights (plugin 0.7.13, re\inv\fight\FINDINGS.md). Included by selftest.inc.
//   RunFightLookupChecks  the real game program file (from RunSenseLookupChecks): the rest of the game's in-battle test is found and
//                         gives what was read by hand; a changed program falls back to the in-battle byte alone.
//   RunFightChecks        the stand-in world (from RunAutoChecks, after the presence checks): the role answer decides between the
//                         in-battle byte and the target lists (Kliff on the running game: the lists), the AI's calm state, the second
//                         signal (a character near you in a fight with you), what happens when a signal cannot be read, and fight
//                         start / end through the automatic player.
// These prove the plugin's logic; that the lists fill in a real fight is what re\inv\fight\watch.py shows on the running game.

namespace fighttest
{
    static Situation Now()
    {
        Guard lk(g_lock);
        return g_now;
    }

    // character i asks the game's own role test (its virtual table's entry 0x188), with this role byte
    static void Role(int i, uint8_t role)
    {
        mock::actor[i][0] = (uint64_t)mock::roleVt;
        ((uint8_t*)mock::actor[i])[g_sense.roleOff] = role;
    }

    static void Plain(int i)                     // back to an ordinary stand-in (not asking the role test)
    {
        mock::actor[i][0] = i == 0 ? mock::UserTable() : mock::GroupTable();
        ((uint8_t*)mock::actor[i])[g_sense.roleOff] = 0;
    }

    static void Count(int i, uint32_t at, uint32_t n) { *(uint32_t*)(mock::target[i] + at) = n; }

    // character i's target list `which` (0..2, the lists the game's boss check reads) holds these keys
    alignas(16) static uint64_t listData[mock::kActors][3][8];
    static void Holds(int i, int which, std::initializer_list<uint32_t> keys)
    {
        uint32_t n = 0;
        for (uint32_t k : keys) listData[i][which][n++] = k;
        const uint32_t at = g_sense.listB + 0x10 * which;
        *(uint64_t*)(mock::target[i] + at - 8) = (uint64_t)listData[i][which];
        Count(i, at, n);
    }

    static void Calm(int i, bool calm) { mock::aiState[i][g_sense.aiStateByte] = calm ? g_sense.aiCalm : 0; }
}

static void RunFightLookupChecks()
{
    Log("self-test part 1h: fights (0.7.13) - the whole of the game's in-battle test, in the real game program file");
    const SenseApi a = g_sense;
    Check(a.battle && a.battleFull, "the rest of the game's in-battle test is found: the role answer, the AI's calm state and the target lists "
                                    "(each pattern of re\\inv\\fight\\sig.py exactly once, the test right after its first part)");
    if (!a.battleFull) return;
    if (g_timestamp == layout::kBuild20500 || g_timestamp == layout::kBuild26776744 || g_timestamp == layout::kBuild26949954 || g_timestamp == layout::kBuild27031466 ||
        TestedWithoutClassNames())
        Check(a.roleOff == 0xC8 &&
                  a.roleFn == g_base + (g_timestamp == layout::kBuild20500 ? 0x5DABF0 : g_timestamp == layout::kBuild26776744 ? 0x5DAF30
                                        : Shares20702Addresses() ? 0x626160 : g_timestamp == layout::kBuild27311695 ? 0x625F30 : 0x60EBE0) &&
                  a.aiSlot == 0x58 && a.aiStateObj == 0x50 && a.aiStateByte == 0x40 && a.aiCalm == 3 &&
                  a.listA == 0x128 && a.listB == 0xA0,
              "the combat role routine, calm state and target lists match this build");
    const Section* code = nullptr;
    for (const Section& s : g_sections)
        if (g.fnShow >= s.va && g.fnShow < s.va + s.size) code = &s;
    uintptr_t at = 0;
    uint8_t old = 0, dummy = 0;
    if (code) CountAlternatives(*code, layout::kPatBattleLists, &at);
    if (at && PokeByte(at + 42, 0x30, &old))
    {
        ResolveSenseApi();
        const bool byteOnly = g_sense.battle && !g_sense.battleFull && g_sense.presence && g_sense.accompany;
        PokeByte(at + 42, old, &dummy);
        Check(byteOnly, "a program whose target lists sit elsewhere falls back to the in-battle byte alone (as up to 0.7.12); the rest keeps working");
    }
    else Check(false, "could prepare the changed-program check for the target lists");
    ResolveSenseApi();
    Check(g_sense.battleFull, "with the program restored, the whole test is found again");
}

static void RunFightChecks()
{
    using namespace autotest;
    using namespace fighttest;
    Log("self-test part 3zf: fights (0.7.13) - the game's whole in-battle test and a second signal");
    Check(g_sense.battleFull && g_sense.presence, "the whole in-battle test and the positions are pinned down in the real program file");
    if (!g_sense.battleFull || !g_sense.presence) return;
    mock::Build();
    mock::SetRegions(1, {4});
    mock::SetQuest(layout::kFirstQuest, 5, 111111, 222222);
    mockline::Reset();
    mockline::InstallHold();
    refreshSpeakers = true;
    Load(Conv("fstart", "Kliff", "\"trigger\":{\"kind\":\"combat_start\"}") + "," + Conv("fend", "Kliff", "\"trigger\":{\"kind\":\"combat_end\"}") + "," +
         Conv("fwhile", "Kliff", "\"trigger\":{\"kind\":\"manual\"},\"when\":{\"combat\":\"fighting\"}"));
    Arrive();
    Steps(2, 1000);
    const Situation calm = Now();
    Check(calm.hasBattle && !calm.fightingRaw && calm.fightTest == 0 && calm.fightEnemies == 0,
          ("no fight: the game's test says no, nobody near is in a fight with you (" + std::string(calm.fightHow) + ")").c_str());

    // ---- the role answer decides which reading counts (stand-ins 1 Oongka played, 2 Kliff the main character)
    Role(1, 0);
    Role(2, 0);
    mock::SetFight(1, true);
    Step(250);
    const bool roleNoByte = Now().fightTest == 1;
    Role(1, 2);                                                // as Kliff on the running game: role byte 2
    Step(250);
    const Situation roleYesByte = Now();
    mock::SetFight(1, false);
    Count(1, g_sense.listB, 2);                                // two enemies in the first target list
    Step(250);
    const Situation lists = Now();
    Count(1, g_sense.listB, 0);
    Count(1, g_sense.listA, 1);                                // the list at +0x128 counts too
    Step(250);
    const bool listA = Now().fightTest == 1;
    Calm(1, true);                                             // the AI says calm: no, whatever the lists
    Step(250);
    const Situation calmAi = Now();
    Calm(1, false);
    Count(1, g_sense.listA, 0);
    Step(250);
    Check(roleNoByte && roleYesByte.fightTest == 0 && strstr(roleYesByte.fightHow, "target lists 0/0/0/0 (role 2)") && lists.fightTest == 1 && lists.fightingRaw &&
              strstr(lists.fightHow, "in a fight: target lists 0/2/0/0 (role 2)") && listA && calmAi.fightTest == 0 && strstr(calmAi.fightHow, "its AI is calm (3)") &&
              Now().fightTest == 0,
          ("role no: the in-battle byte decides; role yes (Kliff in the game): the byte does not count, the target lists do ('" + std::string(lists.fightHow) +
           "'), the list at +0x128 too, and a calm AI means no fight").c_str());
    // the main character's test counts too when another is played; a blocked status still rules a fight out
    Count(2, g_sense.listB + 0x10, 1);
    Role(2, 1);
    Step(250);
    const bool mainCounts = Now().fightTest == 1;
    ((uint8_t*)mock::status[2])[layout::kStatusBlocked] = 1;
    Step(250);
    const bool blocked = Now().fightTest == 0;
    ((uint8_t*)mock::status[2])[layout::kStatusBlocked] = 0;
    Count(2, g_sense.listB + 0x10, 0);
    Plain(2);                                                  // Kliff speaks below: back to a stand-in with a class table lines accept
    Step(250);
    Check(mainCounts && blocked && Now().fightTest == 0, "the main character's lists count while another character is played; a status that blocks fighting rules it out");

    // ---- the second signal: a character near you whose own test puts it in a fight with you (5, a camp soldier, kind 4)
    Role(5, 1);
    Holds(5, 0, {0x1234, 101});                                // its first target list holds Oongka (played, key 101)
    Steps(2, 1000);
    const Situation enemy = Now();
    Holds(5, 0, {0x1234});                                     // fighting someone else
    Steps(2, 1000);
    const Situation other = Now();
    Holds(5, 1, {102});                                        // ... and Kliff (the main character) in its second list
    Steps(2, 1000);
    const bool mainHeld = Now().fightEnemies == 1;
    mock::SetPos(5, 160.0f, 20.0f, -50.0f);                    // 59 m away
    Steps(2, 1000);
    const Situation distant = Now();
    mock::SetPos(5, 105.0f, 20.0f, -50.0f);
    Calm(5, true);                                             // its AI calm: not in a fight
    Steps(2, 1000);
    const bool calmEnemy = Now().fightEnemies == 0;
    Calm(5, false);
    Holds(5, 0, {});
    Holds(5, 1, {});
    Steps(2, 1000);
    Check(enemy.fightEnemies == 1 && enemy.fightTest == 0 && enemy.fightingRaw && strstr(enemy.fightHow, "1 character within 40 m in a fight with you (the nearest found: 69, 4 m)") &&
              other.fightEnemies == 0 && !other.fightingRaw && mainHeld && distant.fightEnemies == 0 && calmEnemy && !Now().fightingRaw,
          ("a soldier 4 m away whose target list holds you: a fight, though your own lists are empty ('" + std::string(enemy.fightHow) +
           "'); fighting someone else, 59 m away, or its AI calm: not; holding the main character counts").c_str());

    // ---- when a signal cannot be read
    const uint64_t keepT1 = mock::comps[1][layout::kCompTarget / 8], keepT2 = mock::comps[2][layout::kCompTarget / 8];
    mock::comps[1][layout::kCompTarget / 8] = 0;
    mock::comps[2][layout::kCompTarget / 8] = 0;
    Holds(5, 0, {101});
    Steps(2, 1000);
    const Situation noOwn = Now();
    Holds(5, 0, {});
    Steps(2, 1000);
    const Situation noOwnCalm = Now();
    g_sense.battleFull = false;                                // a game version without the rest of the test: neither the lists nor the second signal
    Steps(2, 1000);
    const Situation neither = Now();
    mock::comps[1][layout::kCompTarget / 8] = keepT1;
    mock::comps[2][layout::kCompTarget / 8] = keepT2;
    mock::SetFight(1, true);                                   // the byte alone, whatever the role (as up to 0.7.12)
    Steps(2, 1000);
    const Situation byteOnly = Now();
    mock::SetFight(1, false);
    g_sense.battleFull = true;
    Steps(2, 1000);
    Check(noOwn.fightTest < 0 && noOwn.hasBattle && noOwn.fightingRaw && noOwnCalm.hasBattle && !noOwnCalm.fightingRaw && !neither.hasBattle &&
              neither.fightEnemies < 0 && byteOnly.fightTest == 1 && byteOnly.fightingRaw && byteOnly.fightEnemies < 0 && Now().hasBattle && !Now().fightingRaw,
          "your own test unreadable (no target part): the second signal still tells a fight and calm; neither readable: 'cannot be read'; without the "
          "rest of the test (another game version): the in-battle byte alone, the second signal off");

    // ---- fight start and end through the automatic player (combat over after 8 s calm in these checks), a fresh player
    Load(Conv("fstart", "Kliff", "\"trigger\":{\"kind\":\"combat_start\"}") + "," + Conv("fend", "Kliff", "\"trigger\":{\"kind\":\"combat_end\"}") + "," +
         Conv("fwhile", "Kliff", "\"trigger\":{\"kind\":\"manual\"},\"when\":{\"combat\":\"fighting\"}"));
    Arrive();
    Steps(2, 1000);
    const int said0 = Said("fstart"), saidEnd0 = Said("fend");
    Role(1, 1);
    Count(1, g_sense.listB, 3);
    Steps(2, 250);
    const bool started = Said("fstart") == said0 + 1;
    Finish();
    bool whileOk = false;
    {
        Guard lk(g_lock);
        const Conversation* c = FindConv(g_dir, "fwhile");
        const char* why = "";
        whileOk = c && EvalWhen(g_dir, c->rule, g_now, &why);
    }
    Count(1, g_sense.listB, 0);
    Steps(5, 1000);
    const bool notYet = Said("fend") == saidEnd0;
    Steps(5, 1000);
    const bool ended = Said("fend") == saidEnd0 + 1;
    Finish();
    Plain(1);
    Plain(2);
    Plain(5);
    Check(started && whileOk && notYet && ended,
          "Oongka's target list fills (role yes): the combat_start dialogue plays at once and 'fighting' holds; the lists empty: combat_end plays after "
          "8 s of calm, not before");
}
