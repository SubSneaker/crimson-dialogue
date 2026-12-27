// Offline checks for plugin 0.7.3's quiet time after loading ("quietAfterLoadSeconds") and the timers' clock that stands
// still while the player is out of the world, in that quiet time, paused or loading. Included by selftest.inc; run from
// RunAutoChecks (after RunComingChecks), with the stand-in world.

static void RunLoadChecks()
{
    using namespace autotest;
    using namespace comingtest;
    Log("self-test part 3w: quiet time after loading; the timers' clock stands while out of the world, arriving, paused");
    mock::Build();
    mock::SetRegions(1, {4});                                 // City of Pailune
    mock::SetQuest(layout::kFirstQuest, 5, 111111, 222222);
    mockline::Reset();

    // ---- the setting: the web tool's default, the player's own, the files
    {
        auto parsed = [](const char* defaults) -> int {
            std::vector<Conversation> list;
            AutoSettings def;
            def.loadQuietSec = -1;
            char why[200];
            const std::string text = std::string("{\"contract\":2,\"defaults\":{") + defaults + "},\"conversations\":[]}";
            return ParseConversations(text, list, why, sizeof(why), &def) ? def.loadQuietSec : -2;
        };
        Check(parsed("\"autoPlay\":true") == 10 && parsed("\"quietAfterLoadSeconds\":45") == 45, "the web tool's default 'quietAfterLoadSeconds' is read (10 when it is not given)");
        Check(parsed("\"quietAfterLoadSeconds\":3") == 5 && parsed("\"quietAfterLoadSeconds\":9999") == 600,
              "and kept within 5 to 600 seconds (3 becomes 5, 9999 becomes 600)");
    }
    Load(Conv("x", "controlled", "\"trigger\":{\"kind\":\"manual\"}"));
    {
        Guard lk(g_lock);
        Check(EffectiveSettings().loadQuietSec == 10 && !g_player.hasLoadQuiet, "without a choice of the player's it follows the web tool");
    }
    Check(SetSettingByName("quietAfterLoadSeconds", 45, false, false) && !SetSettingByName("quietAfterLoadSeconds", 1, true, true), "the player can set it (a number, not a switch)");
    {
        Guard lk(g_lock);
        Check(EffectiveSettings().loadQuietSec == 45 && g_player.hasLoadQuiet, "and the player's choice wins over the web tool's");
    }
    SetSettingByName("quietAfterLoadSeconds", 2, false, false);
    {
        Guard lk(g_lock);
        const int low = EffectiveSettings().loadQuietSec;
        Check(low == 5, "never below 5 seconds, the time the plugin takes stock after arriving");
    }
    SetSettingByName("quietAfterLoadSeconds", 100000, false, false);
    {
        Guard lk(g_lock);
        Check(EffectiveSettings().loadQuietSec == 600, "nor above 10 minutes");
    }
    {
        std::string before;
        const bool had = ReadFileAll(BridgePath(L"settings.json"), before);
        SetSettingByName("quietAfterLoadSeconds", 45, false, false);
        SaveSettings();
        std::string text;
        ReadFileAll(BridgePath(L"settings.json"), text);
        {
            Guard lk(g_lock);
            g_player = PlayerSettings();
        }
        LoadSettings();
        {
            Guard lk(g_lock);
            Check(text.find("\"quietAfterLoadSeconds\": 45") != std::string::npos && g_player.hasLoadQuiet && EffectiveSettings().loadQuietSec == 45,
                  "the player's choice is kept in the plugin's own settings file ('quietAfterLoadSeconds') and read back");
        }
        WriteState();
        std::string state;
        ReadFileAll(BridgePath(L"state.json"), state);
        Check(state.find("\"quietAfterGameTalkSeconds\":10,\"quietAfterLoadSeconds\":45,") != std::string::npos,
              "state.json's 'settings' tells the web tool the setting in use ('quietAfterLoadSeconds')");
        DeleteFileW(BridgePath(L"state.json").c_str());
        if (had) WriteFileAtomic(L"settings.json", before);
        else DeleteFileW(BridgePath(L"settings.json").c_str());
        Guard lk(g_lock);
        g_player = PlayerSettings();
    }

    // ---- arriving with the setting at 30 seconds: events are noticed after 5 seconds, but wait until the 30 are over
    mockline::Reset();
    Load(Conv("enter", "controlled", "\"trigger\":{\"kind\":\"enter_region\",\"regions\":[1102]},\"priority\":2") + "," +
         Conv("know", "Kliff", "\"trigger\":{\"kind\":\"knowledge_learned\",\"knowledge\":[7005]}"));
    SetSettingByName("quietAfterLoadSeconds", 30, false, false);
    SetSettingByName("waitForOpeningSeconds", 60, false, false);
    Step(300);                                                // arrives (in City of Pailune)
    Steps(8, 1000);
    mock::SetKnowledge(5, 1);                                 // learned 8 seconds after arriving: news, the first 5 are over
    Steps(12, 1000);                                          // 20 seconds after arriving
    {
        Guard lk(g_lock);
        bool allJust = g_dirView.waiting.size() == 2;
        for (const Waiting& w : g_dirView.waiting) allJust = allJust && !strcmp(w.blockedBy, "just arrived");
        Check(allJust && mockline::shown.empty(),
              "20 seconds after arriving with the setting at 30, nothing starts by itself: arriving in a place and something learned after 5 seconds both wait, 'just arrived'");
        Check(g_dirView.holdBackSec == 10 && g_dirView.holdBack == "just arrived in the world: 0:10 left" && g_comingHold == g_dirView.holdBack,
              "Coming up counts down to the end of it: 'just arrived in the world: 0:10 left'");
    }
    Steps(9, 1000);
    Check(mockline::shown.empty(), "still nothing at 29 seconds");
    Step(1000);
    Check(Said("enter") == 1 && Said("know") == 0, "at 30 seconds the waiting ones start, the higher priority first");
    Finish();
    Check(Said("know") == 1, "and then the other");
    Finish();

    // ---- a 'now and then' timer keeps the time it had left while the player is out of the world
    mockline::Reset();
    Load(Conv("often", "controlled", "\"trigger\":{\"kind\":\"interval\",\"minMinutes\":2,\"maxMinutes\":2}"));
    SetSettingByName("quietAfterLoadSeconds", 30, false, false);
    Step(300);                                                // arrives
    Steps(29, 1000);
    Check(!g_dir.clockRunning && g_dir.nextDue.find("often") == g_dir.nextDue.end(), "during the quiet time after arriving the 'now and then' clock has not started");
    Step(1000);                                               // 30 seconds: the quiet time is over
    {
        Guard lk(g_lock);
        const LiveEntry* live = LiveOf("often");
        Check(g_dir.clockRunning && live && live->nextInSec == 120 && Row("often") && Row("often")->inSec == 120,
              "it starts counting when the quiet time is over: the first turn comes its 2 minutes after that");
    }
    Steps(60, 1000);
    mock::worldSlot = 0;                                      // back to the title screen with 60 seconds to go
    Step(1000);
    g_clockSkew += 600000;                                    // ten minutes in the menus and loading
    Step(1000);
    {
        Guard lk(g_lock);
        const LiveEntry* live = LiveOf("often");
        Log("  (the timer out of the world: %d s left, Coming up %d s)", live ? live->nextInSec : -1, Row("often") ? Row("often")->inSec : -1);
        // 0.7.6: the play clock stands from the first reading out of the world, so the second before that reading is not counted
        Check(!g_dir.clockRunning && live && live->nextInSec == 60 && Row("often") && Row("often")->inSec == 60 && mockline::shown.empty(),
              "out of the world the timer stands still, and Coming up shows the time it had left (1:00), however long that lasts");
    }
    mock::worldSlot = (uint64_t)mock::world;                  // a save is loaded
    Step(300);
    Steps(35, 1000);
    bool fired = false;
    for (const Decision& d : g_dir.recent) fired = fired || (d.id == "often" && d.what.find("its moment came") != std::string::npos);
    {
        Guard lk(g_lock);
        const LiveEntry* live = LiveOf("often");
        Log("  (5 seconds after the quiet time: %d s left)", live ? live->nextInSec : -1);
        Check(!fired && mockline::shown.empty() && live && live->nextInSec == 55,
              "a timer that came due on the clock while out of the world does not go off on arriving: 5 seconds after the quiet time it has 55 seconds left");
    }
    Steps(54, 1000);
    Check(mockline::shown.empty(), "not a second early");
    Step(1000);
    Check(Said("often") == 1, "it plays exactly the 60 seconds it had left after the quiet time");
    Finish();

    // ---- a pause stands the timers still the same way
    mockline::Reset();
    Load(Conv("often", "controlled", "\"trigger\":{\"kind\":\"interval\",\"minMinutes\":2,\"maxMinutes\":2}"));
    Arrive();                                                 // the default 10 seconds of quiet time
    Step(300);
    Step(300);
    Steps(60, 1000);
    int beforePause = -1;
    {
        Guard lk(g_lock);
        const LiveEntry* live = LiveOf("often");
        beforePause = live ? live->nextInSec : -1;
    }
    mockline::SetPaused(true);                                // the pause menu: the menu time scale 0, the world stands
    Step(1000);
    g_clockSkew += 300000;                                    // five minutes in the pause menu
    Step(1000);
    {
        Guard lk(g_lock);
        const LiveEntry* live = LiveOf("often");
        Check(g_hold.known && g_dirView.paused && beforePause == 60 && live && live->nextInSec == 60 && Row("often") &&
                  Row("often")->inSec == 60 && mockline::shown.empty(),
              "while paused the timer stands still: 1:00 to go, then the pause, five minutes later still 1:00");
    }
    mockline::SetPaused(false);                               // back in play: no quiet time, it was not a load
    Step(1000);
    {
        Guard lk(g_lock);
        const LiveEntry* live = LiveOf("often");
        Check(g_dir.clockRunning && live && live->nextInSec == 59, "back in play it counts on from where it stood");
    }
    Steps(57, 1000);
    Check(mockline::shown.empty(), "it does not go off early");
    Steps(2, 1000);
    Check(Said("often") == 1, "it goes off when its time left has run on the clock");
    Finish();

    // ---- the in-game Settings row
    Log("self-test part 3x: Settings - 'Quiet time after loading'");
    {
        Guard lk(g_lock);
        g_player = PlayerSettings();
        std::vector<PageRow> rows;
        PageRows(TabSettings, rows);
        int row = -1;
        for (size_t i = 0; i < rows.size(); ++i)
            if (rows[i].label == "Quiet time after loading") row = (int)i;
        Check(row > 0 && rows[row - 1].label == "Quiet time after the game talks" && rows[row].value == "10 seconds",
              "Settings has 'Quiet time after loading' right after 'Quiet time after the game talks', at the web tool's 10 seconds");
        PageActivate(TabSettings, row, +1);
        PageActivate(TabSettings, row, +1);
        const int up = EffectiveSettings().loadQuietSec;
        PageActivate(TabSettings, row, -1);
        const int down = EffectiveSettings().loadQuietSec;
        PageRows(TabSettings, rows);
        Check(up == 20 && down == 15 && rows[row].value == "15 seconds", "Right or Enter steps it up (10, 15, 20), Left down");
        g_player.hasLoadQuiet = true;
        g_player.v.loadQuietSec = 600;
        PageActivate(TabSettings, row, +1);
        const int wrapped = EffectiveSettings().loadQuietSec;
        PageActivate(TabSettings, row, -1);
        Check(wrapped == 5 && EffectiveSettings().loadQuietSec == 5, "after 10 minutes Enter comes round to 5 seconds; Left stops at 5");
        g_player.hasLoadQuiet = true;
        g_player.v.loadQuietSec = 180;
        PageActivate(TabSettings, row, +1);
        Check(EffectiveSettings().loadQuietSec == 300, "its steps go on through minutes (3 minutes, then 5)");
        g_player = PlayerSettings();
        Check(SelectedRowHelp(TabSettings, row) ==
                  "After a load, or whenever you come back into the world, nothing starts by itself for this long; the 'now and then' clocks only start counting then.",
              "selected, it explains itself: 'After a load, or whenever you come back into the world, nothing starts by itself for this long; ...'");
        HDC dc = CreateCompatibleDC(nullptr);
        HFONT small = CreateFontA(-Px(15), 0, 0, 0, FW_NORMAL, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, "Segoe UI");   // the footer's font
        HGDIOBJ old = SelectObject(dc, small);
        const Layout lay = LayoutFor(Px(kDefaultW), Px(kDefaultH));
        std::string lines[2];
        const std::string help = SelectedRowHelp(TabSettings, row);
        const int avail = Px(kDefaultW) - Px(24) - lay.x0;
        const int n = FooterHelpLines(dc, help, avail, lines);
        const int w0 = TextWidthIn(dc, lines[0].c_str()), w1 = TextWidthIn(dc, lines[1].c_str());
        Log("  the sentence is %d px wide, the footer has %d px: %d line(s), %d and %d px", TextWidthIn(dc, help.c_str()), avail, n, w0, w1);
        SelectObject(dc, old);
        DeleteObject(small);
        DeleteDC(dc);
        Check(n == 2 && lines[0] + " " + lines[1] == help && w0 <= avail && w1 <= avail,
              "at the menu's default size that sentence takes two lines at the bottom, so it shows in full");
        g_tab = TabSettings;
        g_sel = row;
        g_top = 0;
        g_status[0] = 0;
        g_ptr = POINT{40 + 600, 40 + 200};
    }
    ShotNow(17, Px(kDefaultW), Px(kDefaultH));
    {
        Guard lk(g_lock);
        g_tab = TabKinds;
        g_sel = 0;
        g_player = PlayerSettings();
    }
    mockline::Reset();
}
