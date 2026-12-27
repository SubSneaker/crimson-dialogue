// Offline checks for the three fixes of plugin 0.7.1. Included by selftest.inc; run from RunAutoChecks (after the
// menu checks), which has the stand-in world and the stand-in line routines ready.
//   1. window-manager objects: what is kept from the game's queue, and that USER and GDI object counts stay flat over
//      thousands of menu frames with opening and closing, pointer moves, moving, sizing and focus changes;
//   2. the shared copy of readable memory: a line call on the game's thread asks Windows nothing;
//   3. a refused line: its reason named from what the game's routine checks; an automatic conversation plays when the game
//      allows. From 0.7.11 (part 3p2) one the game keeps refusing is dropped after about 5 s of play (no reason given, or one
//      that does not clear), or past "wait for a quiet moment at most" (a reason that clears), not counted as played; while
//      it only tries to start it holds nothing back; played again after a cut-off it gets no fresh allowance.

static void RunFixChecks()
{
    using namespace autotest;
    Log("self-test part 3n: 0.7.1 fixes - what is kept from the game, window-manager objects");
    {
        // ---- what is kept from the game's queue
        const bool openWas = g_open;
        const LONG mouseOnWas = llin::mouseOn;
        g_open = true;
        InterlockedExchange(&llin::mouseOn, 0);
        ApplyFocus(true);
        const bool noHookKeys = g_keepKeys == 1 && g_keepMouse == 0;
        MSG m{};
        m.hwnd = (HWND)(uintptr_t)0x1234;
        m.message = WM_MOUSEMOVE;
        const int mv = TakeInputMessage(&m);
        m.message = WM_LBUTTONDOWN;
        const int click = TakeInputMessage(&m);
        m.message = WM_KEYDOWN;
        const int key = TakeInputMessage(&m);
        m.message = WM_INPUT;
        m.lParam = 0x5678;
        const int raw = TakeInputMessage(&m);
        Check(noHookKeys && mv == TakeNot && click == TakeNot && key == TakeAsNothing && raw == TakeNot && m.hwnd == (HWND)(uintptr_t)0x1234,
              "without the menu's own mouse hook the game keeps its mouse (moves, clicks, raw input reach it); keys are still kept from it");
        InterlockedExchange(&llin::mouseOn, 1);
        ApplyFocus(true);
        m = MSG{};
        m.hwnd = (HWND)(uintptr_t)0x1234;
        m.message = WM_INPUT;
        m.wParam = RIM_INPUT;
        m.lParam = 0x5678;
        const int raw2 = TakeInputMessage(&m);
        Check(g_keepMouse == 1 && raw2 == TakeToNoWindow && m.message == WM_INPUT && m.wParam == RIM_INPUT && m.lParam == 0x5678 && m.hwnd == nullptr,
              "with the hook on, raw input kept from the game stays a raw input message (so Windows frees its record) and goes to no window");
        m.hwnd = (HWND)(uintptr_t)0x1234;
        m.message = WM_MOUSEMOVE;
        Check(TakeInputMessage(&m) == TakeAsNothing, "and ordinary mouse messages are kept from the game as before");
        ApplyFocus(false);
        const bool offWhenAway = g_keepKeys == 0 && g_keepMouse == 0 && llin::swallow == 0;
        g_open = false;
        ApplyFocus(true);
        Check(offWhenAway && g_keepKeys == 0 && g_keepMouse == 0, "when another program is in front, or the menu is closed, nothing is kept from the game");
        g_open = openWas;
        InterlockedExchange(&llin::mouseOn, mouseOnWas);
        Guard lk(g_lock);
        g_status[0] = 0;
    }
    {
        // ---- USER and GDI objects over thousands of menu frames
        WNDCLASSEXW wc{sizeof(wc)};
        RegisterMenuClass(wc);
        const HWND keepWnd = g_menuWnd;
        const RECT keepRect = g_menuRect;
        const int keepTab = g_tab;
        const HWND keepGame = g_gameWnd;
        g_gameWnd = nullptr;                                  // nothing is placed or shown on the screen
        g_menuWnd = CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, kMenuClass, kMenuWindowTitle, WS_POPUP, -32000, -32000, Px(kDefaultW), Px(kDefaultH),
                                    nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
        HDC wdc = GetDC(g_menuWnd);
        HDC dc = CreateCompatibleDC(wdc);
        BITMAPINFO bi{};
        bi.bmiHeader.biSize = sizeof(bi.bmiHeader);
        bi.bmiHeader.biWidth = Px(1500);
        bi.bmiHeader.biHeight = -Px(900);
        bi.bmiHeader.biPlanes = 1;
        bi.bmiHeader.biBitCount = 32;
        void* bits = nullptr;
        HBITMAP bmp = CreateDIBSection(wdc, &bi, DIB_RGB_COLORS, &bits, nullptr, 0);
        HGDIOBJ old = SelectObject(dc, bmp);
        const HANDLE me = GetCurrentProcess();
        DWORD user0 = 0, gdi0 = 0;
        const int kFrames = 3000;
        for (int f = 0; f < kFrames; ++f)
        {
            if (f == 100)
            {
                user0 = GetGuiResources(me, GR_USEROBJECTS);
                gdi0 = GetGuiResources(me, GR_GDIOBJECTS);
            }
            if (f % 150 == 0) SetOpen(!g_open);               // opening and closing
            {
                Guard lk(g_lock);
                const int w = Px(720 + (f * 7) % 700), h = Px(440 + (f * 5) % 400);
                g_menuRect = RECT{40 + f % 50, 40 + f % 30, 40 + f % 50 + w, 40 + f % 30 + h};   // moving and sizing
                g_tab = (f / 300) % TabCount;
            }
            MovePointerTo(POINT{60 + (f * 13) % 600, 60 + (f * 7) % 400});
            OnPointerMove((f % 7) - 3, (f % 5) - 2);
            ApplyFocus((f / 40) % 2 == 0);                    // the game in front, then not
            UpdateHover();
            PaintMenu(g_menuWnd, dc);
        }
        const DWORD user1 = GetGuiResources(me, GR_USEROBJECTS), gdi1 = GetGuiResources(me, GR_GDIOBJECTS);
        Log("  window-manager objects over %d menu frames: USER %lu -> %lu, GDI %lu -> %lu", kFrames - 100, user0, user1, gdi0, gdi1);
        Check(user0 && user1 <= user0 + 2 && gdi1 <= gdi0 + 3,
              "USER and GDI object counts stay flat over 2,900 menu frames with opening and closing, pointer moves, moving, sizing and focus changes");
        if (g_open) SetOpen(false);
        SelectObject(dc, old);
        DeleteObject(bmp);
        DeleteDC(dc);
        ReleaseDC(g_menuWnd, wdc);
        DestroyWindow(g_menuWnd);
        g_menuWnd = keepWnd;
        g_gameWnd = keepGame;
        Guard lk(g_lock);
        g_menuRect = keepRect;
        g_tab = keepTab;
        g_status[0] = 0;
    }

    Log("self-test part 3o: 0.7.1 fixes - the shared copy of readable memory");
    std::vector<Speaker> sp;
    {
        Guard lk(g_lock);
        sp = g_speakers;
    }
    {
        BeginRegionCopy();
        Situation s;
        SenseRead(s, sp, ConvNow());
        for (const Speaker& x : sp) MissingPart(x.actor);
        DialogManager();
        EndRegionCopy();
        const LONG q0 = rsnap::queries;
        t_gameThread = true;                                  // as on the game's thread
        ForgetRegions();
        char why[200];
        uintptr_t kliff = 0;
        uint32_t kliffKey = 0;
        for (const Speaker& x : sp)
            if (x.cast == CastKliff)
            {
                kliff = x.actor;
                kliffKey = x.key;
            }
        mockline::Reset();
        LARGE_INTEGER a, b;
        QueryPerformanceCounter(&a);
        const int id = SayExact(kliffKey, kliff, "Kliff", "unique_x", "copytest", "Copy test.", 1000, why, sizeof(why));
        QueryPerformanceCounter(&b);
        t_gameThread = false;
        LogFlushRing();
        const LONG q1 = rsnap::queries;
        Log("  a line call on the game's thread: %ld questions to Windows, %.3f ms in all", q1 - q0, LineMs(a, b));
        Check(id > 0 && q1 == q0, "a line said on the game's thread asks Windows nothing about memory: the shared copy answers");
        // a read the copy vouched for fails: the copy is marked for a rebuild
        uint8_t* page = (uint8_t*)VirtualAlloc(nullptr, 4096, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
        BeginRegionCopy();
        uint32_t v = 0;
        const bool readOk = ReadMem((uintptr_t)page, &v, 4);
        EndRegionCopy();
        VirtualFree(page, 0, MEM_RELEASE);
        const LONG staleBefore = rsnap::stale;
        const bool readAfter = ReadMem((uintptr_t)page, &v, 4);
        Check(readOk && staleBefore == 0 && !readAfter && rsnap::stale == 1, "memory freed after the copy was made: the read fails safely and the copy is marked for a rebuild");
        InterlockedExchange(&rsnap::stale, 0);
        BeginRegionCopy();
        EndRegionCopy();                                      // leave no copy behind for the later checks
        InterlockedExchange(&rsnap::count, 0);
    }

    Log("self-test part 3p: 0.7.1 fixes - a refused line: its reason, and waiting for the game");
    {
        RefusalFacts f;
        f.have = true;
        f.stageSeen = true;
        f.cutscene = 1;
        f.managerSeen = true;
        const std::string w1 = RefusalWords(f, "Kliff");
        f.cutscene = 0;
        f.distanceSeen = true;
        f.distance = 42;
        f.range = 400;                                        // the game compares the squared distance: 20 m
        f.hearingCheck = 1;
        const std::string w2 = RefusalWords(f, "Oongka");
        f.distance = 5;
        const std::string w3 = RefusalWords(f, "Oongka");
        f.speakerBlocked = 1;
        const std::string w4 = RefusalWords(f, "Kliff");
        Check(w1.find("a cutscene is running (number 1)") == 0 && w2.find("Oongka is too far away to be heard (42 m; the line carries 20 m)") == 0 &&
                  w3.find("the game gave no reason the plugin can see") == 0 && w4 == "the game marks Kliff as unable to speak right now",
              "a refusal is named by the first of the game's own reasons that holds, in plain words: cutscene, too far away, the speaker's state");
        Situation s;
        s.hasCutscene = true;
        s.cutscene = 1;
        Check(GameTalkReason(s, false) && !strcmp(GameTalkReason(s, false), "a cutscene is running"),
              "a running cutscene counts as the game talking, so nothing starts by itself during one (0.7.0 tried 15 times)");
        RefusalFacts g;
        uintptr_t kliff = 0;
        for (const Speaker& x : sp)
            if (x.cast == CastKliff) kliff = x.actor;
        ReadRefusalFacts(DialogManager(), kliff, 25.0f, 1, &g);
        Check(g.have && g.managerSeen && g.style == layout::kStyleNone && g.speakerBlocked == 0 && g.range == 25.0f, "the facts are read from the stand-in game as the routine sees them");
    }
    {
        // 0.7.11: which reasons clear by themselves (a scene, the game's talk) and which do not
        RefusalFacts f;
        f.have = true;
        bool c1 = false, c2 = true, c3 = true, c4 = true;
        f.stageSeen = true;
        f.cutscene = 1;
        f.managerSeen = true;
        RefusalWords(f, "Kliff", nullptr, &c1);
        f.cutscene = 0;
        RefusalWords(f, "Kliff", nullptr, &c2);
        f.distanceSeen = true;
        f.distance = 42;
        f.range = 400;
        f.hearingCheck = 1;
        RefusalWords(f, "Oongka", nullptr, &c3);
        f.speakerBlocked = 1;
        RefusalWords(f, "Oongka", nullptr, &c4);
        Check(c1 && !c2 && !c3 && !c4, "0.7.11: a running cutscene is a reason that clears by itself; no reason given, too far away and the speaker unable to "
                                       "speak are not");
    }
    {
        // 0.7.11 (the user's report: 'Oongka isn't even with me and the dialogue is stuck in play'): an automatic dialogue
        // the game keeps refusing is dropped after about 5 s of play, not counted as played; meanwhile it holds nothing back
        Log("self-test part 3p2: 0.7.11 - a dialogue the game keeps refusing is dropped, not counted, and holds nothing back");
        uint8_t* mgr = (uint8_t*)mockline::manager;
        auto fire = [](const char* id) {
            Guard lk(g_lock);
            g_testFire.push_back(id);
        };
        auto trying = []() {
            Guard lk(g_lock);
            return PlayTrying();
        };
        auto active = []() {
            Guard lk(g_lock);
            return g_play.active;
        };
        auto played = [](const char* id) {
            Guard lk(g_lock);
            return PlayedCount(id);
        };
        auto lastPlay = [](const char* id) {
            Guard lk(g_lock);
            for (const PlayRec& p : g_mem.plays)
                if (p.id == id) return p;
            return PlayRec();
        };
        const std::string convs = Conv("mono", "Kliff", "\"trigger\":{\"kind\":\"interval\",\"minMinutes\":600,\"maxMinutes\":600},\"cooldownMinutes\":30") +
                                  "," + Conv("other", "Oongka", "\"trigger\":{\"kind\":\"manual\"}");
        auto fresh = [&]() {
            mockline::Reset();
            Load(convs, 60);                                   // a gap of 60 s between automatic dialogues
            Arrive();
            mockline::refuse = true;
            mockline::refuseVoice = "unique_x_mono";           // the game refuses Kliff's line in 'mono' only, giving no reason
        };

        // ---- refused with no reason given: about 5 s of play, then dropped
        fresh();
        fire("mono");
        Steps(4, 1000);
        const bool at4 = trying();
        std::string row, coming;
        {
            Guard lk(g_lock);
            std::vector<PageRow> rows;
            PageRows(TabNow, rows);
            for (const PageRow& r : rows)
            {
                if (r.label == "Trying to start: mono") row = r.value;
                if (r.label.rfind("Playing: ", 0) == 0) row += " (and a 'Playing' row)";
            }
            for (const ComingRow& c : g_coming)
                if (c.id == "mono") coming = c.text;
        }
        Steps(3, 1000);
        const PlayRec rec = lastPlay("mono");
        Check(at4 && row.find("the game refuses Kliff's line (") == 0 && row.find("Playing") == std::string::npos && coming.find("trying to start: the game refuses Kliff's line (") == 0,
              ("after 4 s of refusals it is still trying; the Now list shows it as 'Trying to start: mono - " + row + "', not as playing; Coming up: '" + coming + "'").c_str());
        // (the stand-in game gives no reason: a reason that does not clear by itself. Up to 0.7.11 its record left the range at
        // 0, so this read as 'too far away to be heard'; from 0.7.12 the record carries a real range, as the game's does)
        Check(!active() && Recent("mono", "dropped: the game would not let Kliff speak (no reason given)") && Recent("mono", ") - not counted as played") &&
                  rec.result == PlayRefused && rec.reason.find("the game would not let Kliff speak (") == 0 && rec.reason.find("); not counted as played") != std::string::npos,
              "by 7 s it is dropped (about 5 s of play refused for a reason that does not clear by itself): 'dropped: the game would not let Kliff speak (...) - "
              "not counted as played', and its history says so");
        {
            // the words when the game gives no reason at all (as in the report): straight from the count
            Guard lk(g_lock);
            const Conversation* c = FindConv(g_dir, "mono");
            g_play = Playback();
            if (c) g_play.conv = *c;
            g_play.active = g_play.automatic = g_play.refusing = true;
            g_play.how = HowAuto;
            g_play.refuseWhy = "the game gave no reason the plugin can see (its 'refuse every line' switch is the one check the plugin cannot read)";
            g_play.refuseMs = g_play.stuckMs = 4800;
            const bool before = !RefusalTick(100);
            const bool after = RefusalTick(150);
            Check(c && before && after && !g_play.active && !strcmp(g_status, "Dropped 'mono': the game would not let Kliff speak (no reason given) - not counted as played") &&
                      !g_outcomes.empty() && g_outcomes.back().notCounted &&
                      g_outcomes.back().what == "dropped: the game would not let Kliff speak (no reason given) - not counted as played",
                  "with no reason given it is dropped at 5 s of play, in the report's words: 'dropped: the game would not let Kliff speak (no reason given) - not "
                  "counted as played'");
        }
        Step(300);
        Check(played("mono") == 0 && g_dir.lastTryAt.find("mono") == g_dir.lastTryAt.end() && !g_dir.anyAutoYet,
              "not counted as played: no count, its own wait (30 minutes) does not start, and no gap between dialogues starts");
        fire("other");
        Step(300);
        Check(Said("other") == 1, "so another dialogue plays at once (the 60 s gap was not started by the one dropped)");
        Finish();

        // ---- while one only tries to start, other dialogues are not held back
        fresh();
        fire("mono");
        Steps(2, 1000);
        const bool tried = trying();
        fire("other");
        Steps(2, 300);
        Check(tried && Said("other") == 1 && !trying() && Recent("mono", "dropped: the game would not let Kliff speak, and another dialogue went first - not counted as played") &&
                  played("mono") == 0,
              "while one only tries to start (2 s of refusals), another dialogue whose moment came is not held back as 'another dialogue is playing': it starts "
              "at once, and the one trying gives way - dropped, not counted as played");
        Finish();

        // ---- a dialogue played again after a cut-off gets no fresh allowance
        fresh();
        fire("mono");
        Steps(3, 1000);                                       // about 3 s of refusals
        *(uint64_t*)(mgr + layout::kMgrFloor) = 0x235;        // a scripted talk cuts it off
        Steps(10, 1000);
        bool cut;
        DWORD carried;
        {
            Guard lk(g_lock);
            cut = g_cut.active;
            carried = g_cut.stuckMs;
        }
        *(uint64_t*)(mgr + layout::kMgrFloor) = 0;
        int startedAt = -1, droppedAt = -1;
        for (int i = 0; i < 120 && droppedAt < 0; ++i)
        {
            Step(250);
            bool replaying, waits;
            {
                Guard lk(g_lock);
                replaying = g_play.active && g_play.restarts == 1;
                waits = g_cut.active;
            }
            if (replaying && startedAt < 0) startedAt = i;
            if (startedAt >= 0 && !replaying && !waits) droppedAt = i;
        }
        const int replayMs = (droppedAt - startedAt) * 250;
        Step(300);                                            // the automatic player notes the drop at its next round
        Check(cut && carried >= 2000 && startedAt >= 0 && droppedAt > startedAt && replayMs <= 3750 &&
                  Recent("mono", "dropped: the game would not let Kliff speak (") && played("mono") == 0,
              ("cut off by the game's talk after about 3 s of refusals, it is played again from the start - and dropped " + std::to_string(replayMs) +
               " ms later: the play again goes on from what the refusals had used, not a fresh allowance").c_str());

        // ---- refused for a moment, cut off, then the game allows it: not lost, played and counted
        fresh();
        fire("mono");
        Steps(2, 1000);
        *(uint64_t*)(mgr + layout::kMgrFloor) = 0x235;
        Steps(5, 1000);
        *(uint64_t*)(mgr + layout::kMgrFloor) = 0;
        mockline::refuse = false;
        Steps(14, 1000);                                      // the quiet time after the game's talk, then the game allows it
        Finish();
        Check(played("mono") == 1 && lastPlay("mono").result == PlayPlayed,
              "refused for 2 s, cut off by the game's talk, then allowed: it is played again from the start, said, and counts as played");

        // ---- a reason that clears by itself (here someone nearby talking): it waits, up to 'wait for a quiet moment at most' (20 s)
        fresh();
        const int playedBefore = played("mono");
        fire("mono");
        Step(1000);
        mgr[layout::kMgrStyle] = layout::kStyleAmbient;       // a passer-by's line on screen
        Steps(12, 1000);
        const bool waitsChatter = trying();
        std::string status;
        {
            Guard lk(g_lock);
            status = g_status;
        }
        Steps(10, 1000);
        const bool droppedChatter = !active();
        mgr[layout::kMgrStyle] = layout::kStyleNone;
        Check(waitsChatter && status.find("Waiting: someone nearby is talking (") == 0 && status.find(" of at most 20 s)") != std::string::npos && droppedChatter &&
                  played("mono") == playedBefore,
              ("refused while someone nearby talks (a reason that clears by itself) it waits past 5 s ('" + status +
               "'), but not past 'wait for a quiet moment at most' (20 s): then dropped, not counted").c_str());
        mockline::refuse = false;
        mockline::Reset();
    }
}
