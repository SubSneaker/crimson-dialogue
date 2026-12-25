// Offline check, part 4: a live rehearsal. Included by selftest.inc.
//
// Stand-in "game windows" run on their own threads and behave the way the real game was seen to:
//   - the window that exists at first is replaced by another one on a different thread;
//   - keyboard and mouse buttons arrive as ordinary window messages, movement as raw input; each
//     stand-in registers for raw mouse and keyboard input the way a game does;
//   - the raw input can be sent to a window on yet another thread;
//   - the thread sometimes does not answer for a while.
// The plugin runs its real code against them: it finds the game window by itself, watches the owning
// thread's messages (and the raw-input thread's), puts its low-level hooks on while the menu is open.
//
// Real input is made with SendInput. To leave the owner's desktop alone, the hooks run in a mode in
// which they only keep back events made by SendInput (the real mouse and keyboard pass untouched and are
// counted: when they were used during a check, that check is NOT JUDGED). Clicks and letters are only
// injected after a harmless movement and a harmless key (F24) were seen to be kept back. A safety timer
// removes the hooks after 20 seconds whatever happens. The windows are off screen and never activated.

namespace live
{
    struct Host
    {
        HWND wnd = nullptr;
        DWORD thread = 0;
        HANDLE ready = nullptr, handle = nullptr;
        bool rawSink = true;                 // registers raw mouse and keyboard input for itself
        volatile LONG keys = 0, clicks = 0, moves = 0, rawMouse = 0, rawKeys = 0, stamps = 0;
        volatile LONG64 maxLatency = 0;      // longest wait of a timed message, in performance-counter ticks
    };
    static Host hostA, hostB, rawHost;
    static const UINT kMsgStall = WM_APP + 77;   // makes a host stop answering for wParam milliseconds
    static const UINT kMsgStamp = WM_APP + 78;   // wParam: the performance counter when it was posted

    static Host* HostOf(HWND h)
    {
        return h == hostA.wnd ? &hostA : h == hostB.wnd ? &hostB : &rawHost;
    }

    static LRESULT CALLBACK HostProc(HWND h, UINT m, WPARAM w, LPARAM l)
    {
        Host* host = HostOf(h);
        if (m == WM_KEYDOWN) InterlockedIncrement(&host->keys);
        if (m == WM_LBUTTONDOWN) InterlockedIncrement(&host->clicks);
        if (m == WM_MOUSEMOVE) InterlockedIncrement(&host->moves);
        if (m == WM_INPUT)
        {
            RAWINPUT ri;
            UINT size = sizeof(ri);
            if (GetRawInputData((HRAWINPUT)l, RID_INPUT, &ri, &size, sizeof(RAWINPUTHEADER)) != (UINT)-1)
                InterlockedIncrement(ri.header.dwType == RIM_TYPEMOUSE ? &host->rawMouse : &host->rawKeys);
        }
        if (m == kMsgStamp)
        {
            LARGE_INTEGER now;
            QueryPerformanceCounter(&now);
            StoreMax64(&host->maxLatency, now.QuadPart - (LONGLONG)w);
            InterlockedIncrement(&host->stamps);
        }
        if (m == kMsgStall) Sleep((DWORD)w);
        if (m == WM_DESTROY) PostQuitMessage(0);
        return DefWindowProcW(h, m, w, l);
    }

    static DWORD WINAPI HostThread(LPVOID param)
    {
        Host* host = (Host*)param;
        ThreadDpiAware();
        WNDCLASSEXW wc{sizeof(wc)};
        wc.lpfnWndProc = HostProc;
        wc.hInstance = GetModuleHandleW(nullptr);
        wc.lpszClassName = L"CrimsonDialogueTestHost";
        RegisterClassExW(&wc);   // fails harmlessly the second time
        const bool small = host == &rawHost;   // the raw-input window is no game window: too small to be taken for one
        host->wnd = CreateWindowExW(WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW, wc.lpszClassName, L"host", WS_POPUP | WS_VISIBLE, -30000, -30000,
                                    small ? 200 : 1920, small ? 100 : 1080, nullptr, nullptr, wc.hInstance, nullptr);
        host->thread = GetCurrentThreadId();
        if (host->rawSink)
        {
            // the registration a game makes: mouse and keyboard, delivered even when not in front
            RAWINPUTDEVICE rid[2]{};
            rid[0].usUsagePage = 1;
            rid[0].usUsage = 2;
            rid[0].dwFlags = RIDEV_INPUTSINK;
            rid[0].hwndTarget = host->wnd;
            rid[1] = rid[0];
            rid[1].usUsage = 6;
            RegisterRawInputDevices(rid, 2, sizeof(RAWINPUTDEVICE));
        }
        SetEvent(host->ready);
        MSG msg;
        while (GetMessageW(&msg, nullptr, 0, 0) > 0)
        {
            TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }
        return 0;
    }

    static bool Start(Host& host)
    {
        host.ready = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        host.handle = CreateThread(nullptr, 0, HostThread, &host, 0, nullptr);
        WaitForSingleObject(host.ready, 5000);
        return host.wnd != nullptr;
    }

    static void Stop(Host& host)
    {
        if (!host.wnd) return;
        PostMessageW(host.wnd, WM_CLOSE, 0, 0);
        WaitForSingleObject(host.handle, 3000);
        CloseHandle(host.handle);
        CloseHandle(host.ready);
        host.wnd = nullptr;
    }

    // Runs this thread's message loop (the menu thread's) for a while.
    static void Pump(DWORD ms)
    {
        const DWORD until = GetTickCount() + ms;
        MSG msg;
        while (GetTickCount() < until)
        {
            while (PeekMessageW(&msg, nullptr, 0, 0, PM_REMOVE))
            {
                TranslateMessage(&msg);
                DispatchMessageW(&msg);
            }
            Sleep(2);
        }
    }

    static void Mouse(DWORD flags, int dx = 0, DWORD data = 0)
    {
        INPUT in{};
        in.type = INPUT_MOUSE;
        in.mi.dx = dx;
        in.mi.mouseData = data;
        in.mi.dwFlags = flags;
        SendInput(1, &in, sizeof(in));
    }

    // A real, relative mouse movement of a few counts (cancelled again by the caller).
    static void NudgeMouse(int dx) { Mouse(MOUSEEVENTF_MOVE, dx); }

    static void Key(WORD vk)
    {
        INPUT in[2]{};
        in[0].type = in[1].type = INPUT_KEYBOARD;
        in[0].ki.wVk = in[1].ki.wVk = vk;
        in[1].ki.dwFlags = KEYEVENTF_KEYUP;
        SendInput(2, in, sizeof(INPUT));
    }

    // Holds the shared lock for a while on a thread of its own (a slow worker, as it could happen in game).
    static DWORD WINAPI HoldLock(LPVOID ms)
    {
        Guard lk(g_lock);
        Sleep((DWORD)(uintptr_t)ms);
        return 0;
    }

    // Posts timed messages to a host, and one job for the game's thread, while the lock is held.
    static GameJob* stallJob = nullptr;
    static DWORD WINAPI PostStamps(LPVOID wnd)
    {
        for (int i = 0; i < 40; ++i)
        {
            LARGE_INTEGER t;
            QueryPerformanceCounter(&t);
            PostMessageW((HWND)wnd, kMsgStamp, (WPARAM)t.QuadPart, 0);
            if (i == 10 && stallJob) JobPost(stallJob);
            Sleep(10);
        }
        return 0;
    }
}

// A check that depends on the real mouse or keyboard staying still. The rehearsal only injects events
// with SendInput; when real ones arrived meanwhile, the check cannot be judged.
static LONG g_liveReal0 = 0, g_liveRawButtons0 = 0;
static void LiveMark()
{
    g_liveReal0 = llin::realSeen;
    g_liveRawButtons0 = g_cntRawButtons;
}

static bool LiveDisturbed()
{
    return llin::realSeen != g_liveReal0;
}

static void CountCheck(bool ok, const char* what)
{
    if (LiveDisturbed()) Log("  NOT JUDGED  %s (the real mouse or keyboard was used during the run)", what);
    else Check(ok, what);
}

static int VisibleKindAt(int row)
{
    Guard lk(g_lock);
    std::vector<int> vis;
    VisibleKinds(vis);
    const CastBark* list;
    int n;
    CurrentList(&list, &n);
    return row >= 0 && row < (int)vis.size() ? (int)list[vis[row]].typeKey : -1;
}

static void RunLiveChecks()
{
    Log("self-test part 4: live rehearsal with stand-in game windows and injected input");
    const Game real = g;
    mock::Build();
    g.worldGlobal = (uintptr_t)&mock::worldSlot;
    g.fnShow = (uintptr_t)&mock::FakeShow;
    g.ready = true;
    const DWORD menuThread = GetCurrentThreadId();

    Check(live::Start(live::hostA), "the first stand-in game window exists");
    if (!live::hostA.wnd)
    {
        g = real;
        return;
    }
    g_gameWnd = nullptr;
    g_menuWnd = CreateMenuWindow();
    g_msgRun = RegisterWindowMessageW(kRunMessage);
    {
        Guard lk(g_lock);
        g_menuRect = RECT{};
        g_speakers.clear();
        g_speakerIdx = g_sel = g_top = 0;
        g_tab = TabKinds;
        g_tabChosen = true;
        g_kf.clear();
        g_place = MenuPlace();
    }
    InterlockedExchange(&llin::onlyInjected, 1);
    InputThreadStart();
    g_testIgnoreFocus = true;
    g_testNoDebounce = true;   // the rehearsal repeats the same click on purpose
    g_testNoKeyboard = true;
    g_bridgeDir[0] = 0;                       // no web-tool folder in this part
    g_workerStop = 0;
    HANDLE worker = CreateThread(nullptr, 0, WorkerThread, nullptr, 0, nullptr);
    SetTimer(g_menuWnd, 1, 16, nullptr);
    // a see-through overlay as large as the game window, like other plugins draw: must not be taken for the game
    HWND overlay = CreateWindowExW(WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW, kMenuClass,
                                   L"other overlay", WS_POPUP | WS_VISIBLE, -30000, -30000, 1920, 1080, nullptr, nullptr,
                                   GetModuleHandleW(nullptr), nullptr);
    SetLayeredWindowAttributes(overlay, 0, 1, LWA_ALPHA);
    live::Pump(700);
    Check(g_gameWnd == live::hostA.wnd && InputWatchInstalled() && g_hookThread == live::hostA.thread,
          "the plugin finds the game window by itself (not another plugin's overlay) and watches the thread that owns it");
    Check(g_rawRegSig.find("mouse -> window") != std::string::npos && g_rawRegSig.find("the game window's thread") != std::string::npos && g_rawThread == 0,
          "it reads the game's raw input registration (read only): mouse and keyboard go to the game window's own thread");

    PostMessageW(live::hostA.wnd, WM_KEYDOWN, 'W', 0);
    live::Pump(80);
    Check(live::hostA.keys == 1, "with the menu closed, key presses reach the game as usual");
    Check(!llin::mouseOn && !llin::keyOn, "with the menu closed there is no low-level hook on the desktop");

    SetOpen(true);
    live::Pump(300);
    RECT hr, mr;
    GetWindowRect(live::hostA.wnd, &hr);
    GetWindowRect(g_menuWnd, &mr);
    Check(IsWindowVisible(g_menuWnd) && mr.left == hr.left + Px(48) && mr.top > hr.top && mr.bottom < hr.bottom,
          "opening shows the menu on the left side of the game window");
    Check(LowLevelSettled(true, 1000) && llin::swallow, "opening puts the low-level mouse and keyboard hooks on, on the plugin's own input thread");
    int count;
    {
        Guard lk(g_lock);
        count = (int)g_speakers.size();
    }
    Check(count == 3, "the open menu lists the three speakers (refreshed by the background thread, not by the menu thread)");

    PostMessageW(live::hostA.wnd, WM_KEYDOWN, VK_DOWN, 0);
    PostMessageW(live::hostA.wnd, WM_KEYDOWN, 'W', 0);
    live::Pump(80);
    Check(live::hostA.keys == 1 && g_cntKeyMsg == 2, "key messages that reach the game's queue anyway are kept from it while the menu is open");

    // ---- mouse movement, made with SendInput
    LiveMark();
    const LONG ll0 = hookst::llMouse, raw0 = live::hostA.rawMouse, moves0 = live::hostA.moves, eaten0 = g_cntRawMouse;
    LONG x0, x1;
    POINT c0, c1;
    GetCursorPos(&c0);
    {
        Guard lk(g_lock);
        x0 = g_ptr.x;
    }
    live::NudgeMouse(6);
    live::Pump(150);
    GetCursorPos(&c1);
    {
        Guard lk(g_lock);
        x1 = g_ptr.x;
    }
    live::NudgeMouse(-6);
    live::Pump(150);
    const bool sawMove = hookst::llMouse > ll0;
    Log("  injected movement: low-level hook saw %ld event(s), menu pointer moved by %ld, desktop pointer %ld,%ld -> %ld,%ld, raw input in the game window %ld, "
        "taken out of its queue by the plugin %ld",
        hookst::llMouse - ll0, x1 - x0, c0.x, c0.y, c1.x, c1.y, live::hostA.rawMouse - raw0, g_cntRawMouse - eaten0);
    Check(sawMove, "the low-level hook sees mouse movement made with SendInput");
    Check(x1 > x0, "that movement moves the menu's own pointer (it does not depend on how the game reads the mouse)");
    const bool moveKept = c1.x == c0.x && c1.y == c0.y;
    CountCheck(moveKept && live::hostA.moves == moves0, "the desktop pointer stays where it was and the game gets no mouse-move message");
    CountCheck(live::hostA.rawMouse == raw0 && g_cntRawMouse > eaten0,
               "Windows still sends the movement as raw input, and the plugin takes it out of the game window's queue before the game sees it");

    // ---- a click and the wheel, only once movement was seen to be kept back
    const Layout L = GetLayout();
    GetWindowRect(g_menuWnd, &mr);
    if (sawMove && moveKept)
    {
        const int calls0 = mock::calls, clicks0 = live::hostA.clicks, rawC0 = live::hostA.rawMouse;
        const int want = VisibleKindAt(5);
        MovePointerTo(POINT{mr.left + L.w / 3, mr.top + L.listY + 5 * L.rowH + L.rowH / 2});
        live::Mouse(MOUSEEVENTF_LEFTDOWN);
        live::Mouse(MOUSEEVENTF_LEFTUP);
        live::Pump(200);
        Check(mock::calls == calls0 + 1 && (int)mock::lastType == want, "a mouse click made with SendInput on the sixth row says that kind of line");
        Check(mock::lastThread == live::hostA.thread, "the request is made from the game window's own thread");
        CountCheck(live::hostA.clicks == clicks0 && live::hostA.rawMouse - rawC0 <= 1,
                   "the click reaches the game not as a click message, and of its raw input only the release (so a button can never stay held down)");
        live::Mouse(MOUSEEVENTF_WHEEL, 0, (DWORD)-120);
        live::Pump(120);
        Check(g_top == 3, "the mouse wheel scrolls the list");
    }
    else Log("  NOT JUDGED  clicks and the wheel were not injected: movement was not seen to be kept back (the real mouse was moving, or SendInput was blocked)");

    // ---- keys, made with SendInput: first a harmless one
    LiveMark();
    const LONG llk0 = hookst::llKeys, rawK0 = live::hostA.rawKeys, keys0 = live::hostA.keys;
    live::Key(VK_F24);
    live::Pump(120);
    const bool keyKept = hookst::llKeys > llk0 && live::hostA.rawKeys == rawK0 && live::hostA.keys == keys0 && !LiveDisturbed();
    Check(hookst::llKeys > llk0, "the low-level hook sees a key made with SendInput (F24)");
    CountCheck(keyKept, "and keeps it from the game entirely: no key message, no raw input");
    if (keyKept)
    {
        wchar_t expect[8] = {};
        for (int i = 0; i < 3; ++i) KeyToChar("BUM"[i], 0, false, expect + i);
        std::string want;
        for (int i = 0; i < 3; ++i) AppendUtf8(want, expect[i]);
        live::Key('B');
        live::Key('U');
        live::Key('M');
        live::Pump(150);
        std::string typed;
        int shown;
        {
            Guard lk(g_lock);
            typed = g_kf;
            std::vector<int> vis;
            VisibleKinds(vis);
            shown = (int)vis.size();
        }
        Log("  typed into the filter: '%s' (the keyboard layout makes '%s' of B, U, M); %d kinds of line match", typed.c_str(), want.c_str(), shown);
        CountCheck(typed == want && live::hostA.rawKeys == rawK0 && live::hostA.keys == keys0, "letters typed while the menu is open go into the filter box, and not to the game");
        live::Key(VK_ESCAPE);
        live::Pump(120);
        {
            Guard lk(g_lock);
            typed = g_kf;
        }
        CountCheck(typed.empty() && g_open, "Esc clears the filter first and leaves the menu open");
        const int sel0 = g_sel;
        live::Key(VK_DOWN);
        live::Pump(120);
        CountCheck(g_sel == sel0 + 1, "Down moves the selection");
    }
    else Log("  NOT JUDGED  letters were not injected: a harmless key was not seen to be kept back");

    // ---- the game's thread never waits for the plugin: the shared lock held for 400 ms, the background thread stalled
    {
        live::hostA.maxLatency = 0;
        const LONG stamps0 = live::hostA.stamps;
        InterlockedExchange64(&hookst::maxTicks, 0);
        InterlockedExchange64(&hookst::llMax, 0);
        Speaker sp;
        {
            Guard lk(g_lock);
            sp = g_speakers[0];
        }
        live::stallJob = JobAlloc(JobSayKind);
        live::stallJob->sp = sp;
        live::stallJob->bark = kBarksOongka[1];
        InterlockedExchange(&g_testStallWorkerMs, 600);
        LARGE_INTEGER held0, held1;
        QueryPerformanceCounter(&held0);
        HANDLE holder = CreateThread(nullptr, 0, live::HoldLock, (LPVOID)(uintptr_t)400, 0, nullptr);
        Sleep(20);
        HANDLE poster = CreateThread(nullptr, 0, live::PostStamps, live::hostA.wnd, 0, nullptr);
        live::NudgeMouse(2);
        live::NudgeMouse(-2);
        WaitForSingleObject(poster, 3000);
        Sleep(30);
        const bool jobDoneWhileHeld = live::stallJob->state == JobDone;
        WaitForSingleObject(holder, 3000);
        QueryPerformanceCounter(&held1);
        CloseHandle(poster);
        CloseHandle(holder);
        live::Pump(100);
        const double maxLat = QpcMs(live::hostA.maxLatency), maxHook = QpcMs(hookst::maxTicks), maxLL = QpcMs(hookst::llMax);
        Log("  while the shared lock was held for %.0f ms and the background thread stalled: %ld timed messages, longest wait %.3f ms; longest pass through "
            "the plugin's watch %.3f ms; longest low-level hook call %.3f ms; the game call was made on thread %lu %s",
            QpcMs(held1.QuadPart - held0.QuadPart), live::hostA.stamps - stamps0, maxLat, maxHook, maxLL, live::stallJob->thread,
            jobDoneWhileHeld ? "while the lock was still held" : "after the lock was let go");
        Check(live::hostA.stamps - stamps0 == 40 && maxLat < 2.0, "the game window's messages are handled within 2 ms while the shared lock is held and the background thread stalls");
        Check(maxHook < 1.0, "no pass through the plugin's watch on the game's thread takes even 1 ms then");
        Check(jobDoneWhileHeld && live::stallJob->thread == live::hostA.thread, "a game call handed over meanwhile is made on the game's thread at once, without waiting for the lock");
        Check(maxLL < 1.0, "the low-level hook answers within 1 ms then too (Windows removes hooks that answer slowly)");
        JobFree(live::stallJob);
        live::stallJob = nullptr;
    }

    // ---- the game thread stops answering: a kind of line is still said, once
    const int calls1 = mock::calls;
    PostMessageW(live::hostA.wnd, live::kMsgStall, 900, 0);
    live::Pump(40);
    OnKey(VK_RETURN);
    live::Pump(500);
    Check(mock::calls == calls1 + 1 && mock::lastThread == menuThread, "when the game thread does not answer within 0.3 s, the menu thread says the line instead");
    live::Pump(600);
    Check(mock::calls == calls1 + 1, "and it is not said a second time when the game thread wakes up");

    // ---- the raw input goes to a window on another thread: the plugin follows it
    Check(live::Start(live::rawHost), "a stand-in window on a third thread takes over the raw input registration");
    live::Pump(800);
    Check(g_rawThread == live::rawHost.thread && g_rawHook, "the plugin sees that in the registration and watches that thread as well");
    LiveMark();
    const LONG rawR0 = live::rawHost.rawMouse;
    live::NudgeMouse(5);
    live::Pump(120);
    live::NudgeMouse(-5);
    live::Pump(120);
    CountCheck(live::rawHost.rawMouse == rawR0, "raw mouse input sent to that thread is kept from it while the menu is open");

    // ---- the game replaces its window with another one on a different thread (this is what broke build 0.2)
    live::hostB.rawSink = true;
    Check(live::Start(live::hostB), "a second stand-in game window appears on another thread");
    live::Stop(live::hostA);
    live::Pump(900);
    Check(g_gameWnd == live::hostB.wnd && g_hookThread == live::hostB.thread && InputWatchInstalled() && g_rawThread == 0,
          "after the game replaces its window, the plugin follows to the new window, its thread and its raw input");
    GetWindowRect(g_menuWnd, &mr);
    {
        const int calls2 = mock::calls;
        MovePointerTo(POINT{mr.left + L.w / 3, mr.top + L.listY + 2 * L.rowH + L.rowH / 2});
        LiveMark();
        if (sawMove && moveKept)
        {
            live::Mouse(MOUSEEVENTF_LEFTDOWN);
            live::Mouse(MOUSEEVENTF_LEFTUP);
            live::Pump(200);
            Check(mock::calls == calls2 + 1 && mock::lastThread == live::hostB.thread && live::hostB.clicks == 0,
                  "a click on the menu now leads to a line said on the new window's thread, and the click is kept from the game");
        }
    }

    // ---- closing: the hooks go, input reaches the game again
    InterlockedExchange(&g_wantClose, 1);
    live::Pump(150);
    Check(!g_open && !IsWindowVisible(g_menuWnd), "the menu closes when asked");
    Check(LowLevelSettled(false, 1000), "closing removes the low-level hooks from the desktop");
    LiveMark();
    const LONG rawB = live::hostB.rawMouse, rawKB = live::hostB.rawKeys;
    PostMessageW(live::hostB.wnd, WM_KEYDOWN, 'W', 0);
    PostMessageW(live::hostB.wnd, WM_LBUTTONDOWN, 0, 0);
    live::NudgeMouse(3);
    live::Pump(120);
    live::NudgeMouse(-3);
    live::Key(VK_F24);
    live::Pump(150);
    Check(live::hostB.keys >= 1 && live::hostB.clicks >= 1 && live::hostB.rawMouse > rawB && live::hostB.rawKeys > rawKB,
          "after closing, keys, clicks, mouse movement and raw keyboard input reach the game again");

    // ---- a request from the web tool, with the menu closed: the call is made on the game window's thread
    {
        Guard lk(g_lock);
        g_bridgeReq = BridgeRequest{};
        g_bridgeReq.seq = 7;
        g_bridgeReq.contract = 1;
        strcpy_s(g_bridgeReq.action, "say_kind");
        strcpy_s(g_bridgeReq.speaker, "Kliff");
        g_bridgeReq.kindKey = 1000000;
        g_bridgeReq.pending = true;
        g_bridgeReq.at = GetTickCount();
    }
    mock::lastThread = 0;
    const int calls3 = mock::calls;
    BridgeHandle();
    Check(mock::calls == calls3 + 1 && mock::lastComp == (void*)mock::ai[2] && mock::lastThread == live::hostB.thread,
          "a request from the web tool is handled by a thread of the plugin, and its call into the game is made on the game window's thread");

    // ---- when the low-level hooks cannot be put on, the menu still opens, but the mouse stays with the game (0.7.1)
    g_testNoLowLevel = true;
    SetOpen(true);
    live::Pump(250);
    Check(!llin::mouseOn && !llin::keyOn && g_open, "without the low-level hooks the menu still opens");
    {
        const int calls4 = mock::calls;
        GetWindowRect(g_menuWnd, &mr);
        MovePointerTo(POINT{mr.left + L.w / 3, mr.top + L.listY + 1 * L.rowH + L.rowH / 2});
        PostMessageW(live::hostB.wnd, WM_LBUTTONDOWN, 0, 0);
        PostMessageW(live::hostB.wnd, WM_KEYDOWN, 'W', 0);
        const LONG keysB = live::hostB.keys, clicksB = live::hostB.clicks;
        live::Pump(200);
        Check(mock::calls == calls4 && live::hostB.clicks == clicksB + 1 && live::hostB.keys == keysB && g_keepMouse == 0 && g_keepKeys == 1,
              "then the mouse stays with the game (its clicks reach the game and the menu does not use them); keys are still kept from it");
        bool said = false;                 // it says so 0.7 s after asking for the mouse
        for (int i = 0; i < 20 && !said; ++i)
        {
            live::Pump(100);
            Guard lk(g_lock);
            said = strstr(g_status, "The mouse stays with the game") != nullptr;
        }
        Check(said, "and the menu says so, and that the keyboard works");
    }
    InterlockedExchange(&g_wantClose, 1);
    live::Pump(120);
    g_testNoLowLevel = false;

    KillTimer(g_menuWnd, 1);
    InterlockedExchange(&g_workerStop, 1);
    WaitForSingleObject(worker, 3000);
    CloseHandle(worker);
    InputThreadStop();
    InterlockedExchange(&llin::onlyInjected, 0);
    Check(!llin::mouse && !llin::key && !llin::thread, "at the end no hook of the plugin is left on the desktop");
    LogFlushRing();
    g_testIgnoreFocus = false;
    g_testNoDebounce = false;
    g_testNoKeyboard = false;
    StopWatching();
    live::Stop(live::hostB);
    live::Stop(live::rawHost);
    DestroyWindow(overlay);
    DestroyWindow(g_menuWnd);
    g_menuWnd = nullptr;
    g_gameWnd = nullptr;
    {
        Guard lk(g_lock);
        g_tabChosen = false;
        g_menuRect = RECT{};
    }
    g = real;
}
