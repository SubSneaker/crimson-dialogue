// Offline checks for "is a companion really with the player" (plugin 0.7.11, re\inv\presence\FINDINGS.md; the user's rule:
// "with me means in my current party, as in summoned and near, at least 80 m"). Included by selftest.inc.
//   RunPresenceLookupChecks  the real game program file (from RunSenseLookupChecks): the patterns of re\inv\presence\sig.py
//                            are found once each and give what was read by hand; a changed program switches only this off.
//   RunPresenceChecks        the stand-in world (from RunAutoChecks, after the Visione checks): summoned (the in-world bytes),
//                            the party, the position (map squares, riding), 80 m with its hold; a line waits up to 10 s for
//                            its speaker to come within hearing range - from 0.7.12 CDBanter's own (the setting
//                            hearingRangeMeters, written into each line's record), the game's 10 m where the record check
//                            did not pass; the setting itself (files, limits, the Settings row).
// These prove the plugin's logic. Whether summoning puts a companion into the player's party, and that a dismissed or far
// companion reads as the stand-ins do, is what re\inv\presence\watch.py shows on the running game.

namespace presencetest
{
    static Situation Now()
    {
        Guard lk(g_lock);
        return g_now;
    }

    static bool With(int cast) { return (Now().presentMask >> cast) & 1; }

    static bool PokeFloat(uintptr_t at, float value, float* old)
    {
        DWORD prot = 0;
        if (!at || !VirtualProtect((void*)at, 4, PAGE_READWRITE, &prot)) return false;
        memcpy(old, (void*)at, 4);
        memcpy((void*)at, &value, 4);
        VirtualProtect((void*)at, 4, prot, &prot);
        return true;
    }

    static std::string PresentJson()
    {
        WriteState();
        std::string text;
        ReadFileAll(BridgePath(L"state.json"), text);
        const size_t a = text.find("\"present\":[");
        const size_t b = a == std::string::npos ? a : text.find(']', a);
        return a == std::string::npos || b == std::string::npos ? "(none)" : text.substr(a, b - a + 1);
    }

    static std::string NowFull(const char* label)
    {
        Guard lk(g_lock);
        std::vector<PageRow> rows;
        PageRows(TabNow, rows);
        for (const PageRow& r : rows)
            if (r.label == label) return r.full.empty() ? r.value : r.full;
        return "(no such row)";
    }

    static std::string NowValue(const char* label)
    {
        Guard lk(g_lock);
        std::vector<PageRow> rows;
        PageRows(TabNow, rows);
        for (const PageRow& r : rows)
            if (r.label == label) return r.value;
        return "(no such row)";
    }

    static bool Playing()
    {
        Guard lk(g_lock);
        return g_play.active;
    }

    static std::string Status()
    {
        Guard lk(g_lock);
        return g_status;
    }

    static int Played(const char* id)
    {
        Guard lk(g_lock);
        return PlayedCount(id);
    }

    static void Fire(const char* id)
    {
        Guard lk(g_lock);
        g_testFire.push_back(id);
    }

    static void At(int i, float metres) { mock::SetPos(i, 101.0f + metres, 20.0f, -50.0f); }   // metres from Oongka (played, x 101)
}

static void RunPresenceLookupChecks()
{
    Log("self-test part 1g: is a companion with the player (0.7.11) - in the real game program file");
    const SenseApi a = g_sense;
    Check(a.presence, "the game's in-world test, the position it measures distance with, the map squares and the hearing-range settings are found "
                      "(each pattern of re\\inv\\presence\\sig.py exactly once)");
    Check(a.party, "the party part is found (its slot from the game's own party test, its class by name)");
    if (!a.presence) return;
    if (g_timestamp == layout::kBuild20500)
        Check(a.xfSlot == 0x1A0 && a.squareSize == 1000.0f && a.hearAt[0] == g_base + 0x7168108 && a.hearAt[1] == g_base + 0x71680B8 &&
                  a.hearAt[2] == g_base + 0x7168068 && a.partySlot == 0x108,
              "it gives what was read by hand for build 2.05.00 (FINDINGS.md): the transform part at parts +0x1A0, map squares of 1000 m, the hearing "
              "ranges at image+0x7168108 (sound set-up 0x28), +0x71680B8 (0x29), +0x7168068 (anything else - Crimson Dialogue's default kind of line), the "
              "party part at parts +0x108");
    else if (g_timestamp == layout::kBuild26776744)
        Check(a.xfSlot == 0x1A0 && a.squareSize == 1000.0f && a.hearAt[0] == g_base + 0x716E1B8 && a.hearAt[1] == g_base + 0x716E168 &&
                  a.hearAt[2] == g_base + 0x716E118 && a.partySlot == 0x108,
              "it gives what was read for Steam build 26776744 (re\\inv\\port\\handread.py): the transform part at parts +0x1A0, map squares of 1000 m, the "
              "hearing ranges at image+0x716E1B8 (0x28), +0x716E168 (0x29), +0x716E118 (anything else), the party part at parts +0x108");
    else if (g_timestamp == layout::kBuild26949954)
        Check(a.xfSlot == 0x1A0 && a.squareSize == 1000.0f && a.hearAt[0] == g_base + 0x7312598 && a.hearAt[1] == g_base + 0x7312548 &&
                  a.hearAt[2] == g_base + 0x73124F8 && a.partySlot == 0x108,
              "it gives what was read for 2.06, Steam build 26949954 (re\\inv\\port\\handread-26949954.txt): the transform part at parts +0x1A0, map "
              "squares of 1000 m, the hearing ranges at image+0x7312598 (0x28), +0x7312548 (0x29), +0x73124F8 (anything else), the party part at parts +0x108");
    else if (g_timestamp == layout::kBuild27031466)
        Check(a.xfSlot == 0x1A0 && a.squareSize == 1000.0f && a.hearAt[0] == g_base + 0x7312508 && a.hearAt[1] == g_base + 0x73124B8 &&
                  a.hearAt[2] == g_base + 0x7312468 && a.partySlot == 0x108,
              "it gives what was read for 2.0.6.01, Steam build 27031466 (re\\inv\\port\\handread-27031466.txt): the transform part at parts +0x1A0, map "
              "squares of 1000 m, the hearing ranges at image+0x7312508 (0x28), +0x73124B8 (0x29), +0x7312468 (anything else), the party part at parts +0x108");
    else if (TestedWithoutClassNames())
        Check(a.xfSlot == 0x1A0 && a.squareSize == 1000.0f && a.hearAt[0] == ExpectedAddress(0x6FC5F18, 0x6FC9F98) && a.hearAt[1] == ExpectedAddress(0x6FC5EC8, 0x6FC9F48) &&
                  a.hearAt[2] == ExpectedAddress(0x6FC5E78, 0x6FC9EF8) && a.partySlot == 0x108 && a.vtPartyPart == ExpectedAddress(0x5BA8988, 0x5BABA38) && a.vtTransformSync == ExpectedAddress(0x5BA7A08, 0x5BAAAB8),
              "position, hearing settings and party classes match this build");
    const Section* code = nullptr;
    for (const Section& s : g_sections)
        if (g.fnShow >= s.va && g.fnShow < s.va + s.size) code = &s;
    uintptr_t at = 0;
    if (code) CountAlternatives(*code, layout::kPatActorInWorld, &at);
    uint8_t old = 0, dummy = 0;
    if (at && PokeByte(at + 2, 0xC4, &old))
    {
        ResolveSenseApi();
        const bool onlyThat = !g_sense.presence && g_sense.region && g_sense.story && g_sense.battle && g_sense.floor;
        PokeByte(at + 2, old, &dummy);
        Check(onlyThat, "a program whose in-world test reads another byte loses only this (companions are then told by the old rule); the rest keeps working");
    }
    else Check(false, "could prepare the changed-program check for the in-world test");
    at = 0;
    if (code) CountAlternatives(*code, layout::kPatPartySlot, &at);
    if (at && PokeByte(at + 7, 0x10, &old))
    {
        ResolveSenseApi();
        const bool partyOnly = g_sense.presence && !g_sense.party;
        PokeByte(at + 7, old, &dummy);
        Check(partyOnly, "a program whose party part sits elsewhere loses only the party (then: summoned and within 80 m)");
    }
    else Check(false, "could prepare the changed-program check for the party");
    ResolveSenseApi();
    Check(g_sense.presence && g_sense.party && g_sense.hearAt[2] == a.hearAt[2], "with the program restored, it is all found again");

    // (0.7.13) the game's accompanying test
    Check(a.accompany, "the game's accompanying test is found (its two patterns exactly once, the clan and mercenary part classes by name)");
    if (a.accompany && KnownBuildName(g_timestamp))
        Check(a.acStatusSlot == 0x20 && a.acIndex == 0x30 && a.acSelfByte == 0x96 && a.acClanSlot == 0x110 && a.acList == 0xB8 && a.acCount == 0xC0 &&
                  a.acItem == 32 && a.acMercSlot == 0x118 && a.acOwner == 0x18 && a.acKindFrom == 4 && a.acKindSpan == 2,
              "it gives what was read by hand in build 2.05.00 (0x141990980; the same in Steam build 26776744 and 2.06): the number at status part +0x30, the main character's byte +0x96, the clan "
              "part at parts +0x110 with its list at +0xB8 (32-byte items) and count at +0xC0, the owner at mercenary part (+0x118) +0x18, kinds 4 to 6");
    if (TestedWithoutClassNames())
        Check(a.acInfo && a.acSwitch == ExpectedAddress(0x7017398, 0x701B458) && a.acInfoGlobal == ExpectedAddress(0x70A7050, 0x70AB110) && a.acInfoOwner == 0xA6 &&
                  a.vtClanPart == ExpectedAddress(0x5BA7168, 0x5BAA218) && a.vtMercPart == ExpectedAddress(0x5BA7368, 0x5BAA418),
              "companion ownership rule, clan and mercenary classes match this build");
    else if (KnownBuildName(g_timestamp))
        Check(!a.acInfo, "an earlier build's accompanying test has no second rule (the test is followed as up to 0.4.0)");
    at = 0;
    if (code) CountAlternatives(*code, layout::kPatAccompany, &at);
    if (at && PokeByte(at + 88, 0xC8, &old))
    {
        ResolveSenseApi();
        const bool acOnly = g_sense.presence && g_sense.party && !g_sense.accompany && g_sense.battle;
        PokeByte(at + 88, old, &dummy);
        Check(acOnly, "a program whose accompany list sits elsewhere loses only that test (then: the in-world bytes, your party, 80 m, and never your exact spot)");
    }
    else Check(false, "could prepare the changed-program check for the accompanying test");
    ResolveSenseApi();
    Check(g_sense.accompany, "with the program restored, the accompanying test is found again");
}

// (0.7.12) The setting hearingRangeMeters: the web tool's default, the player's own, the files, the Settings row.
static void RunHearingRangeSettingChecks()
{
    Log("self-test part 3ze: how far companions can be heard - the setting hearingRangeMeters (0.7.12)");
    {
        auto parsed = [](const char* defaults) -> int {
            std::vector<Conversation> list;
            AutoSettings def;
            def.hearRangeM = -1;
            char why[200];
            const std::string text = std::string("{\"contract\":2,\"defaults\":{") + defaults + "},\"conversations\":[]}";
            return ParseConversations(text, list, why, sizeof(why), &def) ? def.hearRangeM : -2;
        };
        Check(parsed("\"autoPlay\":true") == 80 && parsed("\"hearingRangeMeters\":45") == 45 && parsed("\"hearingRangeMeters\":5") == 10 &&
                  parsed("\"hearingRangeMeters\":9999") == 200,
              "the web tool's default 'hearingRangeMeters' is read (80 m when it is not given) and kept within 10 to 200 m");
    }
    {
        Guard lk(g_lock);
        g_player = PlayerSettings();
        Check(EffectiveSettings().hearRangeM == 80 && !g_player.hasHearRange && OwnHearRangeM() == 80.0f, "without a choice of the player's it follows the web tool: 80 m");
    }
    Check(SetSettingByName("hearingRangeMeters", 120, false, false) && !SetSettingByName("hearingRangeMeters", 1, true, true) && OwnHearRangeM() == 120.0f,
          "the player (or the web tool's set_setting) can set it: a number, not a switch; the next line uses it at once");
    {
        std::string before;
        const bool had = ReadFileAll(BridgePath(L"settings.json"), before);
        SaveSettings();
        std::string text;
        ReadFileAll(BridgePath(L"settings.json"), text);
        float cleared = 0;
        {
            Guard lk(g_lock);
            g_player = PlayerSettings();
            EffectiveSettings();
            cleared = OwnHearRangeM();
        }
        LoadSettings();
        WriteState();
        std::string state;
        ReadFileAll(BridgePath(L"state.json"), state);
        {
            Guard lk(g_lock);
            Check(text.find("\"hearingRangeMeters\": 120") != std::string::npos && cleared == 80.0f && g_player.hasHearRange &&
                      EffectiveSettings().hearRangeM == 120 && OwnHearRangeM() == 120.0f &&
                      state.find("\"replayCutOffWithinSeconds\":60,\"hearingRangeMeters\":120,") != std::string::npos,
                  "the player's choice is kept in the plugin's own settings file, read back (and used for the next line), and told to the web tool in "
                  "state.json's 'settings'");
        }
        DeleteFileW(BridgePath(L"state.json").c_str());
        if (had) WriteFileAtomic(L"settings.json", before);
        else DeleteFileW(BridgePath(L"settings.json").c_str());
    }
    SetSettingByName("hearingRangeMeters", 9999, false, false);
    const float high = OwnHearRangeM();
    SetSettingByName("hearingRangeMeters", -5, false, false);
    const float low = OwnHearRangeM();
    Check(high == 200.0f && low == 10.0f, "never above 200 m nor below 10 m");
    {
        Guard lk(g_lock);
        g_player = PlayerSettings();
        EffectiveSettings();
        std::vector<PageRow> rows;
        PageRows(TabSettings, rows);
        int row = -1;
        for (size_t i = 0; i < rows.size(); ++i)
            if (rows[i].label == "Companions can be heard up to") row = (int)i;
        const std::string v80 = row >= 0 ? rows[row].value : "";
        const bool below = row > 0 && rows[row - 1].label == "How exact lines are shown";
        PageActivate(TabSettings, row, +1);
        const int up = EffectiveSettings().hearRangeM;
        const float upCopy = OwnHearRangeM();
        PageActivate(TabSettings, row, -1);
        PageActivate(TabSettings, row, -1);
        const int down = EffectiveSettings().hearRangeM;
        g_player.hasHearRange = true;
        g_player.v.hearRangeM = 200;
        PageActivate(TabSettings, row, +1);
        const int wrapped = EffectiveSettings().hearRangeM;
        PageActivate(TabSettings, row, -1);
        const int stays = EffectiveSettings().hearRangeM;
        const std::string help = SelectedRowHelp(TabSettings, row);
        g_line.ownRange = false;
        PageRows(TabSettings, rows);
        const std::string vOff = row >= 0 ? rows[row].value : "";
        const std::string helpOff = SelectedRowHelp(TabSettings, row);
        const int before = EffectiveSettings().hearRangeM;
        PageActivate(TabSettings, row, +1);
        const bool unchanged = EffectiveSettings().hearRangeM == before;
        g_line.ownRange = true;
        g_player = PlayerSettings();
        EffectiveSettings();
        Check(below && v80 == "80 m" && up == 100 && upCopy == 100.0f && down == 60 && wrapped == 10 && stays == 10,
              ("in Settings, below 'How exact lines are shown': 'Companions can be heard up to' '" + v80 +
               "'; Enter steps it up (100 m), Left down (60 m); 200 m comes round to 10 m, and Left stops there").c_str());
        Check(help == "How far a companion can be from you and still be heard; beyond this their line is not started, or stops.",
              ("its sentence at the bottom: '" + help + "'").c_str());
        Check(vOff.find("the game's own ") == 0 && vOff.find(" m (this game version)") != std::string::npos && helpOff.find("does not let") != std::string::npos &&
                  unchanged,
              ("without the record check the row says the game's own distance applies ('" + vOff + "') and Enter changes nothing").c_str());
    }
}

// (0.7.13) Summoned = following you, by the game's own accompany test (re\inv\presence\FINDINGS.md section 6): the bug of 0.7.12 was
// an unsummoned Oongka counted as with you (in the world, in your party, "0 m away"). Called from RunPresenceChecks with all three
// together (Oongka played, Kliff and Damiane 1 and 3 m away, everyone in Kliff's accompany list).
static void RunFollowChecks()
{
    using namespace autotest;
    using namespace presencetest;
    Log("self-test part 3zd2: summoned means following you - the game's own accompany list (0.7.13)");
    const int D = CastDamian;
    Check(g_sense.accompany, "the game's accompany test is pinned down in the real program file");
    if (!g_sense.accompany) return;
    Step(250);
    const Situation all = Now();
    Check(With(D) && With(CastKliff) && strstr(all.presNote[D], "summoned: in its owner's (66) accompany list (number 3, 3 in the list)") &&
              strstr(all.presNote[CastKliff], "summoned: in its own accompany list (number 0"),
          ("summoned and near: with you; the readings that decided are kept for the log ('" + std::string(all.presNote[D]) + "' / '" +
           all.presNote[CastKliff] + "')").c_str());

    // ---- not summoned: in the world, in your party, 3 m away - but not in Kliff's accompany list (the 0.7.12 bug)
    mock::SetAccompany({0, 5});
    Step(250);
    const Situation notSummoned = Now();
    Check(!((notSummoned.presentMask >> D) & 1) && notSummoned.presWhy[D] == PresNotFollowing &&
              PresenceWords(notSummoned, D) == "not summoned (not following you, by the game's own accompany list)" &&
              strstr(notSummoned.presNote[D], "not summoned: not in its owner's (66) accompany list (number 3, 2 in the list); in the world 1/1; your party; 3.0 m"),
          ("Damiane in the world, in your party and 3 m away but not in Kliff's accompany list: not with you ('" + PresenceWords(notSummoned, D) + "' [" +
           notSummoned.presNote[D] + "])").c_str());
    // ... far away too (as Oongka was, 60 to 145 m, in the 2026-11-25 session): still not summoned, whatever the distance
    At(4, 60.0f);
    Step(250);
    const bool farNot = !With(D) && Now().presWhy[D] == PresNotFollowing;
    mock::SetAccompany({0, 5, 3});
    Step(250);
    const bool farSummoned = With(D) && Now().presWhy[D] == PresWith;
    At(4, 150.0f);
    Steps(5, 1000);
    const Situation summonedFar = Now();
    At(4, 3.0f);
    Step(250);
    Check(farNot && farSummoned && !((summonedFar.presentMask >> D) & 1) && summonedFar.presWhy[D] == PresTooFar && With(D),
          "not summoned at 60 m: away; summoned at 60 m: with you; summoned but 150 m away: away ('too far'); summoned and 3 m away: with you");

    // ---- exactly your spot (the game's parking spot for a character it has not placed: 0.7.12 logged "Oongka is with you, 0 m away")
    mock::SetPos(4, 101.0f, 20.0f, -50.0f);                    // Damiane on Oongka's (played) very spot
    Step(250);
    const Situation spotFollowing = Now();
    mock::SetAccompany({0, 5});
    Step(250);
    const Situation spotNot = Now();
    g_sense.accompany = false;                                 // a game version without the accompany test
    Step(250);
    const Situation spotNoTest = Now();
    mock::SetXform(4, 0.0f, 0.0f, 0.0f);                       // ... and reached through a parent block (attached), still your spot
    mock::SetAttached(4, 1.0f, 0.0f, 101.0f, 20.0f, -50.0f, 0, 0);
    Step(250);
    const Situation spotAttached = Now();
    mock::SetAttached(4, 1.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0, 0);
    At(4, 3.0f);
    Step(250);
    const bool noTestNear = With(D) && strstr(Now().presNote[D], "not found in this game version");
    g_sense.accompany = true;
    mock::SetAccompany({0, 5, 3});
    Step(250);
    Check(((spotFollowing.presentMask >> D) & 1) && spotFollowing.presDist[D] < 0.01f && !((spotNot.presentMask >> D) & 1) && spotNot.presWhy[D] == PresNotFollowing &&
              !((spotNoTest.presentMask >> D) & 1) && spotNoTest.presWhy[D] == PresSamePlace && !((spotAttached.presentMask >> D) & 1) &&
              spotAttached.presWhy[D] == PresSamePlace && strstr(spotAttached.presNote[D], "0.0 m (riding or carried)") && noTestNear && With(D),
          ("a companion read exactly on your spot: with you only when the accompany list says they follow you; not in it: 'not summoned'; without the "
           "accompany test (another game version): away ('" + PresenceWords(spotNoTest, D) + "'), also through a parent block [" + spotAttached.presNote[D] +
           "]; 3 m away without the test: with you (the 0.7.11 rule)").c_str());

    // ---- the owner not in the world, the list unreadable, Kliff himself (the main character looks in his own list)
    *(uint32_t*)((uint8_t*)mock::merc[4] + g_sense.acOwner) = 4242;
    Step(250);
    const Situation noOwner = Now();
    *(uint32_t*)((uint8_t*)mock::merc[4] + g_sense.acOwner) = 102;
    *(uint32_t*)((uint8_t*)mock::clan[2] + g_sense.acCount) = 5000;
    Step(250);
    const Situation unreadable = Now();
    mock::SetAccompany({5, 3});                                 // Kliff not in his own list
    Step(250);
    const Situation kliffOut = Now();
    mock::SetAccompany({0, 5, 3});
    Step(250);
    Check(noOwner.presWhy[D] == PresNotFollowing && strstr(noOwner.presNote[D], "its owner (1092) is not in the world") && unreadable.presWhy[D] == PresFollowUnknown &&
              !((unreadable.presentMask >> D) & 1) && PresenceWords(unreadable, D) == "whether they follow you cannot be read" &&
              kliffOut.presWhy[CastKliff] == PresNotFollowing && ((kliffOut.presentMask >> D) & 1) && With(D) && With(CastKliff),
          "her owner not in the world: not summoned (as the game's test answers); the list unreadable: away ('whether they follow you cannot be read'); "
          "Kliff, the main character, counts by his own list (out of it: not summoned, Damiane still along)");

    // ---- (Steam build 27311695) the game's second rule: while its switch is on, a companion has an owner only when its record in the
    // character table (looked up by its number; past the table's end a stand-in record) names one. Stand-ins for the switch, the table
    // and its records - the plugin's own logic, checked on every build.
    {
        alignas(16) static uint64_t table[16], entries[8][6], recs[8][0x20], fallback[0x20], tableGlobal, fallbackGlobal;
        static uint8_t sw = 0;
        void* rp[8];
        for (int i = 0; i < 8; ++i)
        {
            memset(recs[i], 0, sizeof(recs[i]));
            *(uint16_t*)((uint8_t*)recs[i] + 0xA6) = 1;
            rp[i] = recs[i];
        }
        memset(table, 0, sizeof(table));
        mock::LayInfoTable<uint32_t>(table, 0, 8, &entries[0][0], rp, nullptr);
        tableGlobal = (uint64_t)table;
        memset(fallback, 0, sizeof(fallback));
        *(uint16_t*)((uint8_t*)fallback + 0xA6) = 0xFFFF;
        fallbackGlobal = (uint64_t)fallback;
        const SenseApi keep = g_sense;
        g_sense.acInfo = true;
        g_sense.acSwitch = (uintptr_t)&sw;
        g_sense.acInfoGlobal = (uintptr_t)&tableGlobal;
        g_sense.acInfoDefault = (uintptr_t)&fallbackGlobal;
        g_sense.acInfoOwner = 0xA6;
        uint16_t* const herOwner = (uint16_t*)((uint8_t*)recs[3] + 0xA6);   // Damiane's number is 3
        uint64_t* const herEntry = (uint64_t*)((uint8_t*)entries + 3 * g_info.entrySize + g_info.entryRec);
        uint16_t* const herNumber = (uint16_t*)((uint8_t*)mock::status[4] + 0x30);
        sw = 0;
        *herOwner = 0xFFFF;
        Step(250);
        const bool offAsBefore = With(D);                   // the switch off: her record is not asked, her kind decides (as before)
        sw = 1;
        Step(250);
        const Situation noOwnerRule = Now();
        *herOwner = 1;
        Step(250);
        const bool owned = With(D);
        const uint64_t keepEntry = *herEntry;
        *herEntry = 0;                                      // the game has not made her record (yet)
        Step(250);
        const Situation notMade = Now();
        *herEntry = keepEntry;
        *herNumber = 50;                                    // past the table's end: the game takes its stand-in record (no owner)
        Step(250);
        const Situation pastEnd = Now();
        *herNumber = 3;
        sw = 0;
        g_sense.acInfo = keep.acInfo;
        g_sense.acSwitch = keep.acSwitch;
        g_sense.acInfoGlobal = keep.acInfoGlobal;
        g_sense.acInfoDefault = keep.acInfoDefault;
        g_sense.acInfoOwner = keep.acInfoOwner;
        Step(250);
        Check(offAsBefore && noOwnerRule.presWhy[D] == PresNotFollowing && strstr(noOwnerRule.presNote[D], "names no owner") && owned &&
                  notMade.presWhy[D] == PresFollowUnknown && pastEnd.presWhy[D] == PresNotFollowing && strstr(pastEnd.presNote[D], "names no owner") && With(D),
              ("the game's second 'following you' rule (Steam build 27311695): with its switch off her kind decides, as before; on, her record decides - "
               "naming no owner: not summoned ('" + std::string(noOwnerRule.presNote[D]) + "'); naming one: her owner's list decides as before; her record "
               "not made yet: cannot be told; a number past the table's end: the game's stand-in record (no owner)").c_str());
    }

    // ---- the log line names the deciding readings
    mock::SetAccompany({0, 5});
    Step(250);
    LogSituationChanges(all, Now());
    mock::SetAccompany({0, 5, 3});
    Step(250);
}

static void RunPresenceChecks()
{
    using namespace autotest;
    using namespace presencetest;
    Log("self-test part 3zd: is a companion with the player - in your party, summoned, within 80 m (0.7.11)");
    Check(g_sense.presence && g_sense.party, "the route is pinned down in the real program file");
    if (!g_sense.presence || !g_sense.party) return;
    mock::Build();
    mock::SetRegions(1, {4});
    mock::SetQuest(layout::kFirstQuest, 5, 111111, 222222);
    mockline::Reset();
    mockline::InstallHold();
    refreshSpeakers = true;
    // stand-ins: 1 Oongka (played) at x 101, 2 Kliff at 102, 4 Damiane at 104; all in the same party
    Load(Conv("far", "Damian", "\"trigger\":{\"kind\":\"manual\"}"));
    Arrive();
    const int D = CastDamian;

    // ---- the hearing range lines go within: from 0.7.12 CDBanter's own (the setting, 80 m by default), whatever the game's
    // setting; where the record check did not pass, the game's live setting for the kind, its default while it is not set
    float old = 0, dummy = 0;
    const bool poked = PokeFloat(g_sense.hearAt[2], 0.0f, &old);
    Step(250);
    const float ownR = Now().hearRange;
    g_line.ownRange = false;
    Step(250);
    const float rangeDefault = Now().hearRange;
    PokeFloat(g_sense.hearAt[2], 12.0f, &dummy);
    Step(250);
    const float rangeLive = Now().hearRange;
    g_line.ownRange = true;
    Step(250);
    const float ownAgain = Now().hearRange;
    PokeFloat(g_sense.hearAt[2], 0.0f, &dummy);
    Step(250);
    Check(poked && ownR == 80.0f && ownAgain == 80.0f && rangeDefault == 10.0f && rangeLive == 12.0f,
          "0.7.12: lines go within Crimson Dialogue's own range, 80 m by default, whatever the game's setting (12 m); where the record check did not pass, "
          "within the game's live setting for the kind (12 m when set so), its default 10 m while it is not set");
    Check(Now().presentMask == 7 && Now().presWhy[D] == PresWith && Now().partyKnown && Now().presDist[D] > 2.9f && Now().presDist[D] < 3.1f,
          "all three together, in one party, 1 and 3 m apart (by the transform parts): with you");

    // ---- position not readable -> away (0.7.10 counted it as with you)
    const uint64_t xf = mock::comps[4][layout::kCompTransform / 8];
    mock::comps[4][layout::kCompTransform / 8] = 0;
    Step(250);
    const Situation unread = Now();
    mock::comps[4][layout::kCompTransform / 8] = xf;
    Step(250);
    Check(!((unread.presentMask >> D) & 1) && unread.presWhy[D] == PresUnreadable && With(D),
          "Damiane's position cannot be read: she is not with you ('where they are cannot be read'), though in the character list and her other position "
          "readable; readable again, with you again");

    // ---- not summoned (the game's in-world test off) -> away
    mock::SetInWorld(4, 0, 1);
    Step(250);
    const bool offA = !With(D) && Now().presWhy[D] == PresNotInWorld;
    mock::SetInWorld(4, 1, 0);
    Step(250);
    const bool offB = !With(D) && Now().presWhy[D] == PresNotInWorld;
    mock::SetInWorld(4, 1, 1);
    Step(250);
    Check(offA && offB && With(D), "either of the game's two in-world bytes off (+0xC2, +0xCF): not with you ('not summoned'); both on: with you");

    // ---- the party
    mock::party[4][layout::kPartyHandle / 8] = (1ull << 41) | 0x99;   // another party
    Step(250);
    const Situation other = Now();
    mock::party[4][layout::kPartyHandle / 8] = 0x77;                   // no party (bit 41 clear)
    Step(250);
    const bool noParty = !With(D) && Now().presWhy[D] == PresNotInParty;
    mock::party[4][layout::kPartyHandle / 8] = mock::kMyParty;
    Step(250);
    Check(!((other.presentMask >> D) & 1) && other.presWhy[D] == PresNotInParty && PresenceWords(other, D) == "not in your party" && noParty && With(D),
          "Damiane 3 m away but in another party, or in none: not with you ('not in your party'); back in your party: with you");
    mock::party[4][layout::kPartyHandle / 8] = (1ull << 41) | 0x99;
    mock::party[1][layout::kPartyHandle / 8] = 0x77;                   // your own party cannot be read
    Step(250);
    const Situation fallback = Now();
    mock::party[1][layout::kPartyHandle / 8] = mock::kMyParty;
    mock::party[4][layout::kPartyHandle / 8] = mock::kMyParty;
    Step(250);
    Check(((fallback.presentMask >> D) & 1) && !fallback.partyKnown && With(D) && Now().partyKnown,
          "while your own party cannot be read: summoned and within 80 m (Damiane with you whatever her party; the log says so once)");

    // ---- 80 m and the hold: joins at once, leaves only after more than 85 m for 3 s
    At(4, 70.0f);
    Step(250);
    const bool at70 = With(D);
    At(4, 83.0f);                                              // beyond 80 m, within the 5 m slack
    Steps(6, 1000);
    const bool slack = With(D);
    At(4, 95.0f);
    Steps(2, 1000);
    const bool held2 = With(D);
    Steps(2, 1000);
    const Situation gone = Now();
    At(4, 70.0f);
    Step(250);
    const bool rejoined = With(D);
    Check(at70 && slack && held2 && !((gone.presentMask >> D) & 1) && gone.presWhy[D] == PresTooFar && rejoined &&
              PresenceWords(gone, D) == "95 m away (with you means within 80 m)",
          ("70 m: with you; 83 m (within 5 m beyond 80) for 6 s: still with you; 95 m: still with you after 2 s, away after 3 s ('" + PresenceWords(gone, D) +
           "'); back at 70 m: with you at once").c_str());
    bool flicker = false;
    for (int i = 0; i < 20; ++i)                               // following along at the edge: 76 m, 84 m, 76 m, ... every half second
    {
        At(4, i % 2 ? 84.0f : 76.0f);
        Step(500);
        flicker = flicker || !With(D);
        if (i == 7)
        {
            At(4, 88.0f);                                      // a moment 88 m behind
            Step(1000);
            flicker = flicker || !With(D);
        }
    }
    Check(!flicker, "a companion following at the edge, between 76 and 84 m, a second at 88 m: never drops out");
    const std::string nowRow = NowFull("With you");
    Check(nowRow.find("Damiane: with you, 84 m away - too far to be heard (lines are heard up to 80 m)") != std::string::npos,
          ("the Now list's 'With you' row says how far each one is, and who is too far to be heard: '" + nowRow + "'").c_str());
    At(4, 3.0f);
    Step(250);

    // ---- the game's map squares of 1000 m, and riding (the parent block)
    mock::SetPos(1, 1999.0f, 20.0f, -50.0f);                  // square 1, local 999
    mock::SetPos(2, 2001.0f, 20.0f, -50.0f);                  // square 2, local 1: 2 m apart
    mock::SetPos(4, 1999.0f, 20.0f, -50.0f);
    mock::SetXform(4, 2.0f, 0.0f, 0.0f);                      // Damiane on a horse: 2 m along its x axis ...
    mock::SetAttached(4, 1.0f, 3.14159265f / 2, 1999.0f, 20.0f, -50.0f, 0, 0);   // ... turned 90 degrees, the horse at Oongka's place
    Step(250);
    const Situation sq = Now();
    mock::SetAttached(4, 1.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0, 0);
    mock::SetPos(1, 101.0f, 20.0f, -50.0f);
    mock::SetPos(2, 102.0f, 20.0f, -50.0f);
    At(4, 3.0f);
    Step(250);
    Check(((sq.presentMask >> CastKliff) & 1) && sq.presDist[CastKliff] > 1.9f && sq.presDist[CastKliff] < 2.1f && ((sq.presentMask >> D) & 1) &&
              sq.presDist[D] > 1.9f && sq.presDist[D] < 2.1f,
          "positions count the game's map squares (999 m in square 1 and 1 m in square 2 are 2 m apart), and a rider's position goes through the "
          "parent block as the game's does (2 m along a horse turned 90 degrees: 2 m away)");

    // ---- far away: state.json 'present' leaves her out, and a dialogue she speaks does not start
    At(4, 150.0f);
    Steps(5, 1000);
    const std::string presentFar = PresentJson();
    Fire("far");
    Step(300);
    Check(presentFar.find("Dami") == std::string::npos && presentFar.find("Kliff") != std::string::npos && Recent("far", "skipped: someone it needs is not here") &&
              mockline::shown.empty(),
          ("150 m away: state.json's 'present' leaves her out (" + presentFar + "), and a dialogue she speaks does not even start").c_str());

    // ---- 0.7.12: with you at 34 m, within CDBanter's own 80 m (the default): her line goes at once (the game's 10 m would have
    // refused it), and its record carries 80 m
    At(4, 34.0f);
    Step(250);
    const int played0 = Played("far");
    Fire("far");
    Steps(2, 250);
    const bool atOnce = Said("far") == 1 && !mockline::shown.empty() && mockline::shown.back().range == 6400.0f;
    Finish();
    Check(atOnce && Played("far") == played0 + 1,
          "0.7.12: Damiane with you at 34 m, within Crimson Dialogue's own 80 m: her line goes at once (the game's 10 m for the kind would have refused it), "
          "its record carrying 80 m (6400), and counts as played");

    // ---- with you at 34 m, but beyond a hearing range set to 20 m: her line waits for her to come near, then goes
    Check(SetSettingByName("hearingRangeMeters", 20, false, false) && OwnHearRangeM() == 20.0f, "the hearing range set to 20 m");
    At(4, 34.0f);
    Step(250);
    const int playedBefore = Played("far");
    const int saidBefore = Said("far");
    Fire("far");
    Steps(4, 1000);
    const std::string row = NowValue("Trying to start: far");
    const std::string waitStatus = Status();
    const bool notSent = Said("far") == saidBefore && Playing();
    At(4, 6.0f);                                               // she catches up
    Steps(2, 250);
    const bool sentNear = Said("far") == saidBefore + 1 && mockline::shown.back().range == 400.0f;
    Finish();
    Check(notSent && sentNear && Played("far") == playedBefore + 1 &&
              row.find("Damiane is too far away to be heard (34 m; lines are heard up to 20 m) - waiting for them to come nearer (") == 0 &&
              waitStatus.find("Waiting: Damiane is too far away to be heard (34 m; lines are heard up to 20 m)") == 0,
          ("Damiane with you at 34 m, the range set to 20 m: her line is not sent while she is beyond it ('Trying to start: far - " + row +
           "'); once she comes within it the line goes at once, carrying 20 m, and counts as played").c_str());

    // ---- she does not come: after 10 s of play (a pause does not count) it is dropped, not counted
    At(4, 34.0f);
    Step(250);
    const size_t shownBefore = mockline::shown.size();
    Fire("far");
    Steps(5, 1000);
    mockline::SetPaused(true);
    Step(100);
    Steps(20, 1000);                                           // 20 s in a menu
    const bool waitsThroughPause = Playing();
    mockline::SetPaused(false);
    Steps(3, 1000);
    const bool before10 = Playing();
    Steps(4, 1000);
    Step(300);
    Check(waitsThroughPause && before10 && !Playing() &&
              Recent("far", "dropped: Damiane was too far away to be heard (34 m; lines are heard up to 20 m) - not counted as played") &&
              Played("far") == playedBefore + 1 && mockline::shown.size() == shownBefore,
          "she stays 34 m away: the line waits 10 s of play (20 s in a menu do not count), then the dialogue is dropped: 'dropped: Damiane was too far "
          "away to be heard (34 m; lines are heard up to 20 m) - not counted as played'; nothing was sent");

    // ---- by hand: it waits 10 s, then stops with the reason in the menu's status line
    char msg[200] = {};
    ConvStart("far", msg, sizeof(msg));
    Steps(8, 1000);
    const bool stillTrying = Playing();
    Steps(4, 1000);
    const std::string handStatus = Status();
    Check(stillTrying && handStatus == "Stopped: Damiane was too far away to be heard (34 m; lines are heard up to 20 m)" &&
              mockline::shown.size() == shownBefore,
          ("started by hand, it waits 10 s for her, then stops; the menu says why: '" + handStatus + "'").c_str());
    {
        Guard lk(g_lock);
        g_player = PlayerSettings();
        EffectiveSettings();
    }

    // ---- where the record check did not pass (another game version): as in 0.7.11, the game's own 10 m for the kind
    g_line.ownRange = false;
    At(4, 34.0f);
    Step(250);
    const int saidOff = Said("far");
    Fire("far");
    Steps(2, 1000);
    const std::string rowOff = NowValue("Trying to start: far");
    const bool waitedOff = Said("far") == saidOff && Playing();
    At(4, 6.0f);
    Steps(2, 250);
    const bool sentOff = Said("far") == saidOff + 1 && mockline::shown.back().range >= 3.0e38f;
    Finish();
    g_line.ownRange = true;
    Check(waitedOff && sentOff && rowOff.find("Damiane is too far away to be heard (34 m; the game lets them be heard up to 10 m)") == 0,
          ("without the record check: as in 0.7.11 - at 34 m her line waits for the game's own 10 m ('" + rowOff +
           "'), then goes with the game's own range in its record").c_str());
    At(4, 3.0f);
    Step(250);

    RunFollowChecks();

    // ---- where the game's readings are not found: the old rule (within 80 m, summoned or not)
    g_sense.presence = false;
    mock::SetInWorld(4, 0, 0);
    Step(250);
    const bool oldRule = With(D) && !Now().presenceByGame;
    g_sense.presence = true;
    Step(250);
    Check(oldRule && !With(D), "without the game's readings (a game version where they are not found) the old rule applies (with you though not summoned); "
                               "with them, not");
    mock::SetInWorld(4, 1, 1);
    Steps(2, 250);
    if (poked) PokeFloat(g_sense.hearAt[2], old, &dummy);
    RunHearingRangeSettingChecks();
}
