// Offline checks for plugin 0.7.2's "Coming up" (the Now list, state.json) and the sentence under the selected Settings
// row. Included by selftest.inc; run from RunAutoChecks (after RunDayChecks), with the stand-in world.

namespace comingtest
{
    static const ComingRow* Row(const char* id)
    {
        for (const ComingRow& r : g_coming)
            if (r.id == id) return &r;
        return nullptr;
    }

    static int Place(const char* id)
    {
        for (size_t i = 0; i < g_coming.size(); ++i)
            if (g_coming[i].id == id) return (int)i;
        return -1;
    }
}

static void RunComingChecks()
{
    using namespace autotest;
    using namespace comingtest;
    Log("self-test part 3u: 'Coming up' - what can start by itself next, from the automatic player's own state");
    mock::Build();
    mock::SetRegions(1, {4});                                 // City of Pailune
    mock::SetQuest(layout::kFirstQuest, 5, 111111, 222222);   // a recognised playthrough
    mockline::Reset();
    const std::string rot = ",\"rotations\":[{\"id\":\"r_road\",\"name\":\"Road chatter\",\"enabled\":true,\"trigger\":{\"kind\":\"interval\",\"minMinutes\":5,"
                            "\"maxMinutes\":9},\"chancePercent\":100,\"order\":\"shuffle\"}]";
    const char* member = "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_road\"";
    Load(Conv("c_int", "controlled", "\"trigger\":{\"kind\":\"interval\",\"minMinutes\":1,\"maxMinutes\":15}") + "," +
             Conv("c_enter", "controlled", "\"trigger\":{\"kind\":\"enter_region\",\"regions\":[1102]},\"when\":{\"flagsSet\":[\"door_open\"]}") + "," +
             Conv("c_join", "controlled", "\"trigger\":{\"kind\":\"companion_joined\",\"who\":[\"Oongka\"]},\"repeat\":{\"mode\":\"once\"}") + "," +
             Conv("c_fight", "controlled", "\"trigger\":{\"kind\":\"in_combat\",\"minSeconds\":20,\"maxSeconds\":40}") + "," +
             Conv("c_off", "controlled", "\"trigger\":{\"kind\":\"combat_start\"}") + "," +
             Conv("c_hand", "controlled", "\"trigger\":{\"kind\":\"manual\"}") + "," + Conv("m1", "controlled", member) + "," + Conv("m2", "controlled", member),
         90, rot);
    {
        Guard lk(g_lock);
        g_player.disabled.push_back("c_off");
    }
    Arrive();
    {
        Guard lk(g_lock);
        NotePlayed("c_join");
    }
    Step(1000);
    {
        Guard lk(g_lock);
        const ComingRow* in = Row("c_int");
        const ComingRow* en = Row("c_enter");
        const ComingRow* jo = Row("c_join");
        const ComingRow* fi = Row("c_fight");
        const ComingRow* ro = Row("r_road");
        Check(in && en && jo && fi && ro && !Row("c_off") && !Row("c_hand") && !Row("m1") && !Row("m2") && g_coming.size() == 5,
              "one row per rotation and per conversation that can start by itself; not one switched off, not one by hand only, not a rotation's own members");
        Check(in && in->inSec > 0 && in->inSec <= 60 && in->text.find("next turn in ") == 0 &&
                  in->text.find("(at random between 1 and 15 minutes each time)") != std::string::npos,
              "a conversation on a timer says when its next turn is, and its range: 'next turn in 0:46 (at random between 1 and 15 minutes each time)'");
        Check(en && en->inSec < 0 && en->text.find("when you come into City of Pailune - not now: a flag is off") == 0,
              "one that starts on an event says on which, and what else stands in the way: 'when you come into City of Pailune - not now: a flag is off'");
        Check(jo && jo->text == "when Oongka joins you - already played once this playthrough, set to once" && jo->order == 4,
              "one that has used up how often it may play says so: 'when Oongka joins you - already played once this playthrough, set to once'");
        Check(fi && fi->text == "during a fight, every 20 to 40 seconds", "one that plays during fights says so");
        Check(ro && ro->rotation && ro->text.find("next turn in ") == 0, "a rotation has its own row, with its turn");
        Check(Place("c_int") == 0 && Place("r_road") == 1 && Place("c_join") == 4 && Place("c_enter") < Place("c_fight"),
              "sorted soonest first: timers by time, then those waiting for an event, last those that cannot play now");
        Check(g_comingHold.empty(), "nothing holds every automatic start back right now");
    }
    // the same clock as the automatic player: when the row says its turn comes, it comes
    int due = 0;
    {
        Guard lk(g_lock);
        due = Row("c_int") ? Row("c_int")->inSec : 0;
        auto it = g_dir.nextDue.find("c_int");
        Check(it != g_dir.nextDue.end() && (LONG)(it->second - PlayClockNow()) > 0 && abs((int)((it->second - PlayClockNow() + 999) / 1000) - due) <= 1,
              "its time is the automatic player's own timer, so the two cannot disagree");
    }
    Steps(due - 2 > 0 ? due - 2 : 0, 1000);
    bool notYet = true;
    for (const Decision& d : g_dir.recent) notYet = notYet && !(d.id == "c_int" && d.what.find("its moment came") != std::string::npos);
    Steps(3, 1000);
    bool came = false;
    for (const Decision& d : g_dir.recent) came = came || (d.id == "c_int" && d.what.find("its moment came") != std::string::npos);
    Check(notYet && came, "and its moment comes when the row said (not before)");
    Finish();
    Step(1000);
    {
        Guard lk(g_lock);
        Check(g_comingHold.find("gap between automatic dialogues: ") == 0 && g_comingHold.find(" left") != std::string::npos,
              "right after a play, the rule holding everything back is shown with its time left: 'gap between automatic dialogues: 1:28 left'");
        std::vector<PageRow> rows;
        PageRows(TabNow, rows);
        int coming = -1, hold = -1, latest = -1;
        for (size_t i = 0; i < rows.size(); ++i)
        {
            if (rows[i].kind == RowHeader && rows[i].label.find("Coming up") == 0) coming = (int)i;
            if (rows[i].label == "Right now nothing starts by itself") hold = (int)i;
            if (rows[i].kind == RowHeader && rows[i].label.find("Latest plays") == 0) latest = (int)i;
        }
        Check(coming >= 0 && hold == coming + 1 && latest > hold + 5 && rows[coming + 2].kind == RowPlay,
              "the Now list has a 'Coming up' section above 'Latest plays', with the rule holding things back first");
    }
    // a conversation whose moment came while the game talks: waiting, with the time it may still wait and what holds it back
    uint8_t* mgr = (uint8_t*)mockline::manager;
    {
        Guard lk(g_lock);
        SetFlag("door_open", true);
    }
    Steps(95, 1000);                                          // past the gap
    Finish();
    *(uint64_t*)(mgr + layout::kMgrFloor) = 0x235;
    mock::SetRegions(1, {6});                                 // out of the place (it counts as left after 8 readings)
    Steps(9, 1000);
    mock::SetRegions(1, {4});                                 // and back in: its moment comes while the game talks
    Steps(3, 1000);
    {
        Guard lk(g_lock);
        const ComingRow* en = Row("c_enter");
        Check(en && en->order == 1 && Place("c_enter") == 0 && en->text.find("waiting for a quiet moment: ") == 0 &&
                  en->text.find(" s left - held back: the game is talking (a scripted talk)") != std::string::npos,
              "a conversation waiting for a quiet moment comes first: 'waiting for a quiet moment: 17 s left - held back: the game is talking (a scripted talk)'");
    }
    {
        WriteState();
        std::string text;
        ReadFileAll(BridgePath(L"state.json"), text);
        Check(text.find("\"comingUp\":[{\"id\":\"c_enter\",\"name\":\"c_enter\",\"isRotation\":false,\"text\":\"waiting for a quiet moment: ") != std::string::npos &&
                  text.find("\"isRotation\":true") != std::string::npos && text.find("\"inSeconds\":null") != std::string::npos &&
                  text.find("\"heldBack\":\"the game is talking (a scripted talk)\"") != std::string::npos,
              "state.json's 'now' has the same rows ('comingUp': id, name, isRotation, text, inSeconds or null) and 'heldBack'");
        DeleteFileW(BridgePath(L"state.json").c_str());
    }
    {
        Guard lk(g_lock);
        g_tab = TabNow;
        std::vector<PageRow> now;
        PageRows(TabNow, now);
        g_sel = 0;
        for (size_t i = 0; i < now.size(); ++i)
            if (now[i].label == "c_enter" && now[i].kind == RowPlay && g_sel == 0) g_sel = (int)i;
        g_top = std::max(0, g_sel - 8);
        g_status[0] = 0;
        g_ptr = POINT{40 + 600, 40 + 120};
    }
    ShotNow(15, Px(kDefaultW), Px(kDefaultH));
    *(uint64_t*)(mgr + layout::kMgrFloor) = 0;

    Log("self-test part 3v: Settings - one sentence about the selected setting");
    {
        Guard lk(g_lock);
        std::vector<PageRow> rows;
        PageRows(TabSettings, rows);
        bool every = true, fits = true;
        int gapRow = -1;
        // measured with the footer's font, as PaintMenu makes it, at the menu's default and smallest widths
        HDC dc = CreateCompatibleDC(nullptr);
        HFONT small = CreateFontA(-Px(15), 0, 0, 0, FW_NORMAL, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, "Segoe UI");
        HGDIOBJ old = SelectObject(dc, small);
        for (size_t i = 0; i < rows.size(); ++i)
        {
            const std::string h = SelectedRowHelp(TabSettings, (int)i);
            every = every && !h.empty();
            for (int w : {Px(kDefaultW), Px(kMinW)})
            {
                const int avail = w - Px(24) - LayoutFor(w, Px(kDefaultH)).x0;
                std::string lines[2];
                const int n = FooterHelpLines(dc, h, avail, lines);
                for (int k = 0; k < n; ++k) fits = fits && TextWidthIn(dc, lines[k].c_str()) <= avail;
            }
            if (rows[i].label == "Gap between automatic dialogues") gapRow = (int)i;
        }
        SelectObject(dc, old);
        DeleteObject(small);
        DeleteDC(dc);
        Check(every && fits, "every setting has one plain sentence about what it does and how it combines with each conversation's own rules; "
                             "it shows in full at the bottom (on two lines when one is not enough), also at the smallest menu size");
        Check(gapRow >= 0 && SelectedRowHelp(TabSettings, gapRow) ==
                                 "No two automatic plays closer than this, across all dialogues and rotations; their own wait comes on top.",
              "e.g. the gap: 'No two automatic plays closer than this, across all dialogues and rotations; their own wait comes on top.'");
        std::vector<PageRow> now;
        PageRows(TabNow, now);
        int plain = -1;                                   // (the first row says CDBanter holds while the game talks: 0.7.7)
        for (size_t i = 0; i < now.size() && plain < 0; ++i)
            if (now[i].label == "You play") plain = (int)i;
        Check(plain >= 0 && SelectedRowHelp(TabNow, plain).empty() && SelectedRowHelp(TabConvs, 0).empty(), "other rows and lists keep their status line");
        int enterRow = -1;
        for (size_t i = 0; i < now.size(); ++i)
            if (now[i].label == "c_enter" && now[i].kind == RowPlay && now[i].value.find("waiting") == 0) enterRow = (int)i;
        Check(enterRow >= 0 && SelectedRowHelp(TabNow, enterRow).find("c_enter: waiting for a quiet moment: ") == 0 &&
                  SelectedRowHelp(TabNow, enterRow).find("held back: the game is talking (a scripted talk)") != std::string::npos,
              "in Now, a selected 'Coming up' row's whole text is shown at the bottom (the row itself may be cut)");
        g_tab = TabSettings;
        g_sel = gapRow;
        g_top = 0;
        g_ptr = POINT{40 + 600, 40 + 200};
    }
    ShotNow(16, Px(kDefaultW), Px(kDefaultH));
    {
        Guard lk(g_lock);
        g_tab = TabKinds;
        g_sel = 0;
        g_player = PlayerSettings();
    }
    Finish();
    mockline::Reset();
}
