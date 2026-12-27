// Input, and the work done on the game's own threads. Included by ui.inc (after the menu's shared state).
//
// The rule (build 0.7): a thread of the game never waits for us. While our code runs on it
//   - it takes no lock that one of our threads could hold, reads and writes no file (a log line goes
//     into a ring that the background thread writes out, see Log in cdbanter.cpp), allocates nothing;
//   - it only makes the short calls into the game that must be made there (say a line, cut a line off),
//     taken from fixed job slots that our threads fill (GameJob below), and keeps input from the game
//     while the menu is open (TakeInputMessage).
// Every pass through our watch is timed; once a minute the background thread writes one summary line,
// and any single pass longer than 4 ms gets its own line ("game thread: ..." in CDBanter.log).
//
// The menu's own input does not depend on how the game reads its input: while the menu is open, a
// thread of ours (InputThread) holds low-level mouse and keyboard hooks. They see every movement, click,
// wheel step and key before any window does, move the menu's pointer, and keep the events from the
// game. Measured on Windows 11 (re\..\exp, 2026-11-20): a key kept back this way reaches neither the
// game's window nor its raw input; a mouse movement, click or wheel step kept back reaches no window
// as a message, but Windows still delivers it as raw input to a window registered for raw mouse input.
// So, in addition, the raw mouse input the game is sent is taken out of the queue of whichever of its
// threads receives it (the game's registration says which window; it is watched as well). What the game
// would still see: raw mouse input it reads some other way than through that queue. The plugin never
// registers raw input itself: that would replace the game's own registration and break its mouse.
//
// Pointer movement from the hook is the distance between where Windows would put the cursor (the hook's
// point, always in real screen pixels) and where it is (GetCursorPos). Both are in real pixels because
// the game declares itself per-monitor DPI aware (its manifest says "True/PM"); in a process that is not,
// GetCursorPos would be scaled and a step would look like a jump (measured, 2026-11-20). The hook and
// menu threads ask for per-monitor awareness too. A step larger than maxJump is taken as a jump.

// ---- small timing helpers ----------------------------------------------------------------------
static LONGLONG QpcFreq()
{
    static LONGLONG f = 0;
    if (!f)
    {
        LARGE_INTEGER q;
        QueryPerformanceFrequency(&q);
        f = q.QuadPart;
    }
    return f;
}
static double QpcMs(LONGLONG ticks) { return ticks * 1000.0 / QpcFreq(); }
static void StoreMax64(volatile LONG64* v, LONG64 x)
{
    LONG64 o = *v;
    while (x > o)
    {
        const LONG64 p = InterlockedCompareExchange64(v, x, o);
        if (p == o) break;
        o = p;
    }
}

// ---- events handed from a hook to the menu thread, without a lock --------------------------------
enum { EvMove = 1, EvMoveTo, EvBtnDown, EvBtnUp, EvWheel, EvKeyDown, EvKeyUp, EvCursorMoved, EvKeyRepeat };
struct InEvt { uint8_t type, btn; uint16_t vk, scan, flags; int32_t dx, dy, wheel; };

template <int N> struct EvRing
{
    struct Slot { volatile LONG full; InEvt e; };
    Slot s[N] = {};
    volatile LONG head = 0;   // claimed by producers with a compare-exchange
    LONG tail = 0;            // the menu thread only
    volatile LONG dropped = 0;
    void Push(const InEvt& e)
    {
        for (;;)
        {
            const LONG i = head;
            Slot& x = s[i % N];
            if (x.full)
            {
                InterlockedIncrement(&dropped);
                return;
            }
            if (InterlockedCompareExchange(&head, i + 1, i) != i) continue;
            x.e = e;
            InterlockedExchange(&x.full, 1);
            return;
        }
    }
    bool Pop(InEvt& e)
    {
        Slot& x = s[tail % N];
        if (!x.full) return false;
        e = x.e;
        InterlockedExchange(&x.full, 0);
        ++tail;
        return true;
    }
    void Clear()
    {
        InEvt e;
        while (Pop(e)) {}
    }
};

// ---- statistics, read and reset once a minute by the background thread ----------------------------
namespace hookst
{
    static volatile LONG calls = 0, jobs = 0, rawAll = 0, rawOpen = 0, keysOpen = 0;
    static volatile LONG64 ticks = 0, maxTicks = 0, maxJobWait = 0;
    struct Stall { volatile LONG full; LONGLONG ticks; UINT msg; int jobs; DWORD tick; };
    static Stall stalls[16];
    static volatile LONG stallHead = 0;
    static LONG stallTail = 0;
    static volatile LONG llCalls = 0, llMouse = 0, llKeys = 0, llReal = 0;
    static volatile LONG64 llTicks = 0, llMax = 0;
    static volatile LONG64 lockMax = 0;
    static const char* volatile lockMaxWhere = nullptr;
}

// Every hold of the shared lock (g_lock), from Guard: the longest one per minute is reported. The game's
// threads never take that lock any more; this shows how long they would have waited before build 0.7.
static void NoteLockHold(LONGLONG ticks, const char* where)
{
    if (ticks <= hookst::lockMax) return;
    StoreMax64(&hookst::lockMax, ticks);
    hookst::lockMaxWhere = where;
}

static void NoteHookTime(LONGLONG t, UINT msg, int jobs)
{
    InterlockedIncrement(&hookst::calls);
    InterlockedAdd64(&hookst::ticks, t);
    StoreMax64(&hookst::maxTicks, t);
    if (QpcMs(t) > 4.0)
    {
        const LONG i = hookst::stallHead;
        hookst::Stall& s = hookst::stalls[i % 16];
        if (!s.full && InterlockedCompareExchange(&hookst::stallHead, i + 1, i) == i)
        {
            s.ticks = t;
            s.msg = msg;
            s.jobs = jobs;
            s.tick = GetTickCount();
            InterlockedExchange(&s.full, 1);
        }
    }
}

// ---- work for the game's thread: fixed slots, filled by our threads -------------------------------
enum { JobIdle = 0, JobFilling, JobReady, JobTaken, JobDone, JobCancelled };
enum { JobSayKind = 1, JobSayLine, JobStopLine, JobPlayScene };

struct GameJob
{
    volatile LONG state = JobIdle;
    LONG seq = 0;
    int kind = 0;
    bool autoFree = false;       // nobody collects the result: the slot frees itself
    DWORD postedAt = 0, takenAt = 0;
    // a kind of line (DoSpeak)
    Speaker sp;
    CastBark bark{};
    // one exact line (SayExact)
    uint32_t key = 0;
    uintptr_t actor = 0;
    char who[48] = "", voice[88] = "", lineKey[168] = "", text[912] = "";
    int durMs = 0;
    uint32_t format = 0;
    LineHow how;                 // (0.6.0) said in a cutscene, as a thought
    // cutting a line off (StopExact)
    int stopId = 0;
    // (0.6.0) a cutscene to try out (play.inc AskForScene): `actor` = the character steered
    uintptr_t mainChar = 0, item = 0;
    // results
    int result = 0;
    char why[200] = "";
    DWORD thread = 0;
    RefusalFacts facts;          // a refused line: what the game's routine checked, read at that moment
    bool notSent = false;        // (0.7.11) kLineRefused without asking the game: CDBanter's own check (why says why: too far)
    bool noCutscene = false;     // (0.6.0) kLineRefused without asking the game: a line for a cutscene while none plays
    int styleUsed = -1;          // the style it was sent with
    float awayM = -1, rangeM = 0;  // ... how far the speaker was (-1 = could not be read), and the game's hearing range
};
static const int kJobSlots = 16;
static GameJob g_gameJobs[kJobSlots];
static volatile LONG g_jobSeq = 0, g_jobsReady = 0;
static bool g_testDirect = false;                // offline checks only: carry jobs out on the calling thread

static GameJob* JobAlloc(int kind)
{
    for (GameJob& j : g_gameJobs)
        if (j.state == JobIdle && InterlockedCompareExchange(&j.state, JobFilling, JobIdle) == JobIdle)
        {
            j.kind = kind;
            j.autoFree = false;
            j.result = 0;
            j.why[0] = 0;
            j.thread = 0;
            j.takenAt = 0;
            j.facts = RefusalFacts();
            j.how = LineHow();
            j.noCutscene = false;
            j.styleUsed = -1;
            return &j;
        }
    return nullptr;
}

static void JobFree(GameJob* j)
{
    if (j) InterlockedExchange(&j->state, JobIdle);
}

static bool JobTake(GameJob* j)
{
    if (InterlockedCompareExchange(&j->state, JobTaken, JobReady) != JobReady) return false;
    InterlockedDecrement(&g_jobsReady);
    j->takenAt = GetTickCount();
    StoreMax64(&hookst::maxJobWait, (LONG64)(j->takenAt - j->postedAt));
    return true;
}

static int AskForScene(uintptr_t me, uintptr_t steered, uintptr_t item, char* why, size_t n);   // play.inc

static void JobRun(GameJob* j)
{
    j->thread = GetCurrentThreadId();
    if (j->kind == JobSayKind)
    {
        char status[200] = {};
        j->result = DoSpeak(j->sp, j->bark, status, sizeof(status)) ? 1 : 0;
        strcpy_s(j->why, status);
    }
    else if (j->kind == JobSayLine)
    {
        j->result = SayExact(j->key, j->actor, j->who, j->voice, j->lineKey, j->text, j->durMs, j->why, sizeof(j->why), j->format, &j->facts, &j->how);
        j->noCutscene = j->how.noCutscene;
        j->styleUsed = j->how.styleUsed;
    }
    else if (j->kind == JobStopLine)
        j->result = StopExact(j->stopId) ? 1 : 0;
    else if (j->kind == JobPlayScene) j->result = AskForScene(j->mainChar, j->actor, j->item, j->why, sizeof(j->why));
    InterlockedExchange(&j->state, j->autoFree ? JobIdle : JobDone);
}

static bool InputWatchInstalled();
static bool PostToGameThread();

// Hands a filled job to the game's thread. In the offline checks (g_testDirect) it is carried out at once.
// False when there is no game thread to hand it to (the job then waits in its slot).
static bool JobPost(GameJob* j)
{
    j->seq = InterlockedIncrement(&g_jobSeq);
    j->postedAt = GetTickCount();
    InterlockedIncrement(&g_jobsReady);
    InterlockedExchange(&j->state, JobReady);
    if (g_testDirect)
    {
        if (JobTake(j)) JobRun(j);
        return true;
    }
    return PostToGameThread();
}

static bool JobCancel(GameJob* j)
{
    if (InterlockedCompareExchange(&j->state, JobCancelled, JobReady) != JobReady) return false;
    InterlockedDecrement(&g_jobsReady);
    InterlockedExchange(&j->state, JobIdle);
    return true;
}

// The game's thread: carries out every waiting job, oldest first. Returns how many.
static int RunReadyJobs()
{
    int n = 0;
    while (g_jobsReady > 0 && n < kJobSlots)
    {
        GameJob* best = nullptr;
        for (GameJob& j : g_gameJobs)
            if (j.state == JobReady && (!best || j.seq < best->seq)) best = &j;
        if (!best) break;
        if (JobTake(best))
        {
            JobRun(best);
            ++n;
        }
    }
    InterlockedAdd(&hookst::jobs, n);
    return n;
}

// Our thread waits for a job's result (for at most `ms`); when the game's thread has not taken it
// within `offThreadAfterMs` (0 = never) it is carried out here instead. True when it has a result.
static bool JobWait(GameJob* j, DWORD ms, DWORD offThreadAfterMs)
{
    const DWORD start = GetTickCount();
    for (;;)
    {
        if (j->state == JobDone) return true;
        const DWORD waited = GetTickCount() - start;
        if (offThreadAfterMs && waited >= offThreadAfterMs && JobTake(j))
        {
            JobRun(j);
            Log("  (carried out by one of the plugin's own threads, because the game's thread did not take it within %lu ms)", offThreadAfterMs);
            return true;
        }
        if (waited >= ms) return false;
        Sleep(1);
    }
}

// ---- the menu's input from the game's message queue ---------------------------------------------
static EvRing<512> g_msgRing;
static volatile LONG g_rawDx = 0, g_rawDy = 0;          // raw mouse movement seen in the queue while the menu is open
// What is kept from the game, set by the menu thread every tick: keys while the menu is open and the game is in front;
// the mouse only while the menu's own low-level mouse hook is really on as well (without it the menu cannot use the
// mouse, so the game keeps it; plugin 0.7.0 kept it anyway, and with Windows out of window-manager objects neither the
// game nor the menu could use the mouse).
static volatile LONG g_keepKeys = 0, g_keepMouse = 0;
enum { TakeNot = 0, TakeAsNothing = 1, TakeToNoWindow = 2 };

// Game thread, menu open. Says what to do with a message: let it through, turn it into nothing (WM_NULL), or (raw input)
// leave it as it is but send it to no window. No lock, no file.
//
// Raw input must never be turned into WM_NULL: Windows frees a raw input record only when the thread's next message
// is fetched, and only if the message it handed out last was still a raw input message (win32kfull.sys 10.0.22621,
// xxxRealInternalGetMessage +0x1940 to +0x19CB: the record of the last WM_INPUT is kept in the thread's data at +0x448 and
// freed there; the WH_GETMESSAGE hook runs before that, at +0x13CF, and what it changes is what Windows sees). The
// window's default handler does not free it (no call to FreeHidData in xxxRealDefWindowProc). Plugin 0.7.0 turned
// every raw mouse message it kept from the game into WM_NULL: one window-manager object lost per message, about 100 a
// second while the mouse moved with the menu open, until the game reached Windows' limit of 10,000 (seen in game:
// 10,000 objects against the 9,949 raw mouse messages the log says were kept). A message with no window is handed to no
// window procedure by DispatchMessage, and all three of the game's message loops (image+0x2C1C40, +0x2C9AB0, +0x51EE60)
// only dispatch.
static int TakeInputMessage(MSG* m)
{
    const bool keys = g_keepKeys != 0, mouse = g_keepMouse != 0;
    switch (m->message)
    {
    case WM_INPUT:
    {
        if (!keys && !mouse) return TakeNot;
        RAWINPUT ri;
        UINT size = sizeof(ri);
        bool release = false;
        InterlockedIncrement(&hookst::rawOpen);
        bool isMouse = false, isKeys = false;
        if (GetRawInputData((HRAWINPUT)m->lParam, RID_INPUT, &ri, &size, sizeof(RAWINPUTHEADER)) != (UINT)-1)
        {
            isMouse = ri.header.dwType == RIM_TYPEMOUSE;
            isKeys = ri.header.dwType == RIM_TYPEKEYBOARD;
            if (isMouse && !mouse) return TakeNot;
            if (isKeys && !keys) return TakeNot;
            if (ri.header.dwType == RIM_TYPEMOUSE)
            {
                InterlockedIncrement(&g_cntRawMouse);
                const RAWMOUSE& mouse = ri.data.mouse;
                if (!(mouse.usFlags & MOUSE_MOVE_ABSOLUTE) && (mouse.lLastX || mouse.lLastY))
                {
                    InterlockedAdd(&g_rawDx, mouse.lLastX);
                    InterlockedAdd(&g_rawDy, mouse.lLastY);
                }
                if (mouse.usButtonFlags & (RI_MOUSE_LEFT_BUTTON_DOWN | RI_MOUSE_RIGHT_BUTTON_DOWN | RI_MOUSE_WHEEL)) InterlockedIncrement(&g_cntRawButtons);
                InEvt e{};
                if (mouse.usButtonFlags & RI_MOUSE_LEFT_BUTTON_DOWN) { e.type = EvBtnDown; e.btn = 0; e.flags = 1; g_msgRing.Push(e); }
                if (mouse.usButtonFlags & RI_MOUSE_LEFT_BUTTON_UP) { e.type = EvBtnUp; e.btn = 0; e.flags = 1; g_msgRing.Push(e); }
                if (mouse.usButtonFlags & RI_MOUSE_WHEEL) { e = InEvt{}; e.type = EvWheel; e.wheel = (short)mouse.usButtonData; e.flags = 1; g_msgRing.Push(e); }
                release = (mouse.usButtonFlags & (RI_MOUSE_LEFT_BUTTON_UP | RI_MOUSE_RIGHT_BUTTON_UP | RI_MOUSE_MIDDLE_BUTTON_UP)) != 0;
            }
            else if (ri.header.dwType == RIM_TYPEKEYBOARD)
            {
                InterlockedIncrement(&hookst::keysOpen);
                release = (ri.data.keyboard.Flags & RI_KEY_BREAK) != 0;
            }
        }
        // A button or key release still reaches the game, so a button held while the menu opened cannot stay stuck.
        if (release) return TakeNot;
        if (!isMouse && !isKeys && !(mouse && keys)) return TakeNot;   // unreadable: kept only when both are kept
        m->hwnd = nullptr;                                             // Windows still frees its record; no window gets it
        return TakeToNoWindow;
    }
    case WM_MOUSEMOVE:
    {
        if (!mouse) return TakeNot;
        InterlockedIncrement(&g_cntMouseMove);
        InEvt e{};
        e.type = EvCursorMoved;
        g_msgRing.Push(e);
        return TakeAsNothing;
    }
    case WM_LBUTTONDOWN:
    case WM_LBUTTONDBLCLK:
    {
        if (!mouse) return TakeNot;
        InEvt e{};
        e.type = EvBtnDown;
        g_msgRing.Push(e);
        return TakeAsNothing;
    }
    case WM_RBUTTONDOWN: case WM_RBUTTONDBLCLK: case WM_MBUTTONDOWN: case WM_MBUTTONDBLCLK:
    case WM_XBUTTONDOWN: case WM_XBUTTONDBLCLK: case WM_MOUSEHWHEEL:
        return mouse ? TakeAsNothing : TakeNot;
    case WM_MOUSEWHEEL:
    {
        if (!mouse) return TakeNot;
        InEvt e{};
        e.type = EvWheel;
        e.wheel = GET_WHEEL_DELTA_WPARAM(m->wParam);
        g_msgRing.Push(e);
        return TakeAsNothing;
    }
    case WM_KEYDOWN:
    case WM_CHAR:
    case WM_DEADCHAR:
        // The menu reads its keys itself (low-level hook, or key states); here they are only kept from the game.
        // Key releases are let through, so a key held while the menu opened cannot stay stuck.
        if (!keys) return TakeNot;
        InterlockedIncrement(&g_cntKeyMsg);
        return TakeAsNothing;
    default:
        return TakeNot;
    }
}

// ---- watching the game's threads ------------------------------------------------------------------
static HHOOK g_msgHook = nullptr;     // the thread that owns the game's window: input kept back, jobs carried out
static DWORD g_hookThread = 0;
static HHOOK g_rawHook = nullptr;     // the thread of the window the game's raw mouse input goes to, when that is another thread
static DWORD g_rawThread = 0;

static bool InputWatchInstalled()
{
    return g_msgHook != nullptr;
}

static bool PostToGameThread()
{
    return InputWatchInstalled() && g_gameWnd && g_msgRun && PostMessageW(g_gameWnd, g_msgRun, 0, 0);
}

static LRESULT CALLBACK MessageWatch(int code, WPARAM wp, LPARAM lp)
{
    if (code == HC_ACTION && wp == PM_REMOVE)
    {
        LARGE_INTEGER t0, t1;
        QueryPerformanceCounter(&t0);
        t_gameThread = true;
        MSG* m = (MSG*)lp;
        const UINT what = m->message;
        int jobs = 0;
        if (what == WM_INPUT) InterlockedIncrement(&hookst::rawAll);
        if (g_msgRun && what == g_msgRun) m->message = WM_NULL;              // our own "you have work" note, never the game's
        else if (g_open && TakeInputMessage(m) == TakeAsNothing) m->message = WM_NULL;
        if (g_jobsReady > 0 && GetCurrentThreadId() == g_hookThread) jobs = RunReadyJobs();
        t_gameThread = false;
        QueryPerformanceCounter(&t1);
        NoteHookTime(t1.QuadPart - t0.QuadPart, what, jobs);
    }
    return CallNextHookEx(nullptr, code, wp, lp);
}

// The game's main window: a visible, ordinary top-level window of this process at least 640 wide.
// See-through overlay windows (ours, and those other plugins draw) are never taken for it. The
// window the player is typing into wins; otherwise the largest one.
struct FindCtx { HWND best; LONG area; };

static LONG GameWindowArea(HWND h)
{
    DWORD pid = 0;
    GetWindowThreadProcessId(h, &pid);
    if (pid != GetCurrentProcessId() || !IsWindowVisible(h) || GetWindow(h, GW_OWNER) || h == g_menuWnd) return 0;
    if (GetWindowLongW(h, GWL_EXSTYLE) & (WS_EX_LAYERED | WS_EX_TRANSPARENT)) return 0;
    RECT r;
    GetClientRect(h, &r);
    if (r.right - r.left < 640) return 0;
    return (r.right - r.left) * (r.bottom - r.top);
}

static BOOL CALLBACK FindGameWindowProc(HWND h, LPARAM lp)
{
    const LONG area = GameWindowArea(h);
    FindCtx* c = (FindCtx*)lp;
    if (area > c->area)
    {
        c->area = area;
        c->best = h;
    }
    return TRUE;
}

static HWND FindGameWindow()
{
    HWND fg = GetForegroundWindow();
    if (fg && GameWindowArea(fg) > 0) return fg;
    FindCtx c{nullptr, 0};
    EnumWindows(FindGameWindowProc, (LPARAM)&c);
    return c.best;
}

static std::string RawFlagNames(DWORD f)
{
    std::string s;
    const struct { DWORD bit; const char* name; } names[] = {{RIDEV_INPUTSINK, "in the background too"}, {RIDEV_NOLEGACY, "no ordinary mouse/key messages"},
                                                             {RIDEV_CAPTUREMOUSE, "captures the mouse"}, {RIDEV_NOHOTKEYS, "no hotkeys"},
                                                             {RIDEV_APPKEYS, "app keys"}, {RIDEV_EXINPUTSINK, "in the background unless another app reads it"},
                                                             {RIDEV_DEVNOTIFY, "device notes"}};
    for (const auto& n : names)
        if (f & n.bit) s += (s.empty() ? "" : ", ") + std::string(n.name);
    return s.empty() ? "plain" : s;
}

// Which window (and so which thread) the game's raw mouse input is sent to; 0 when that is not known.
// Read from the game's own registration (reading it changes nothing). Logged whenever it changes.
static std::string g_rawRegSig;
static DWORD RawMouseTargetThread(bool log)
{
    RAWINPUTDEVICE devs[16];
    UINT n = 16;
    UINT got = GetRegisteredRawInputDevices(devs, &n, sizeof(RAWINPUTDEVICE));
    if (got == (UINT)-1) got = 0;
    DWORD mouseThread = 0;
    std::string sig;
    for (UINT i = 0; i < got; ++i)
    {
        const RAWINPUTDEVICE& d = devs[i];
        const char* what = d.usUsagePage == 1 && d.usUsage == 2 ? "mouse" : d.usUsagePage == 1 && d.usUsage == 6 ? "keyboard" : "other device";
        const DWORD tid = d.hwndTarget ? GetWindowThreadProcessId(d.hwndTarget, nullptr) : 0;
        char cls[64] = "";
        if (d.hwndTarget) GetClassNameA(d.hwndTarget, cls, sizeof(cls));
        char item[260];
        if (d.hwndTarget)
            sprintf_s(item, "%s%s -> window %p (class '%s', thread %lu%s), %s", sig.empty() ? "" : "; ", what, (void*)d.hwndTarget, cls, tid,
                      tid == g_hookThread ? ", the game window's thread" : "", RawFlagNames(d.dwFlags).c_str());
        else sprintf_s(item, "%s%s -> whichever window has the keyboard, %s", sig.empty() ? "" : "; ", what, RawFlagNames(d.dwFlags).c_str());
        sig += item;
        if (d.usUsagePage == 1 && d.usUsage == 2 && tid) mouseThread = tid;
    }
    if (sig.empty()) sig = "nothing registered";
    if (log && sig != g_rawRegSig)
    {
        g_rawRegSig = sig;
        Log("input: the game's raw input registration: %s", sig.c_str());
    }
    return mouseThread;
}

// Menu thread, twice a second: find the game's current main window and make sure we are watching
// the thread that owns it (the game replaces its first window during start-up), and the thread its
// raw mouse input goes to.
static void FollowGameWindow()
{
    HWND w = FindGameWindow();
    if (!w)
    {
        if (g_gameWnd && !IsWindow(g_gameWnd)) g_gameWnd = nullptr;
        return;
    }
    const DWORD tid = GetWindowThreadProcessId(w, nullptr);
    if (w != g_gameWnd)
    {
        char cls[80] = {}, title[80] = {};
        GetClassNameA(w, cls, sizeof(cls));
        GetWindowTextA(w, title, sizeof(title));
        Log("game window is now %p (class '%s', title '%s', thread %lu)", (void*)w, cls, title, tid);
        g_gameWnd = w;
    }
    if (tid != g_hookThread || !g_msgHook)
    {
        if (g_msgHook) UnhookWindowsHookEx(g_msgHook);
        g_msgHook = SetWindowsHookExW(WH_GETMESSAGE, MessageWatch, nullptr, tid);
        g_hookThread = g_msgHook ? tid : 0;
        if (g_msgHook) Log("input: watching the messages of thread %lu (the game window's thread)", tid);
        else Log("input: could not watch thread %lu (error %lu); the menu will work from the keyboard only", tid, GetLastError());
    }
    DWORD rawTid = RawMouseTargetThread(true);
    if (rawTid == g_hookThread) rawTid = 0;
    if (rawTid != g_rawThread)
    {
        if (g_rawHook) UnhookWindowsHookEx(g_rawHook);
        g_rawHook = rawTid ? SetWindowsHookExW(WH_GETMESSAGE, MessageWatch, nullptr, rawTid) : nullptr;
        g_rawThread = g_rawHook ? rawTid : 0;
        if (rawTid) Log("input: the game's raw mouse input goes to thread %lu; %s", rawTid, g_rawHook ? "watching that thread too" : "could not watch it");
    }
}

static void StopWatching()
{
    if (g_msgHook) UnhookWindowsHookEx(g_msgHook);
    if (g_rawHook) UnhookWindowsHookEx(g_rawHook);
    g_msgHook = g_rawHook = nullptr;
    g_hookThread = g_rawThread = 0;
}

// ---- low-level hooks, on a thread of their own, only while the menu is open ----------------------
namespace llin
{
    static EvRing<2048> ring;
    static volatile LONG swallow = 0;        // the menu is open and the game is in front: keep events from the game
    static volatile LONG onlyInjected = 0;   // offline checks: only events made by SendInput are kept back (the real mouse stays free)
    static volatile LONG mouseOn = 0, keyOn = 0;
    static volatile LONG realSeen = 0;       // real events that went past while onlyInjected (the offline checks use it to know they were disturbed)
    static HHOOK mouse = nullptr, key = nullptr;
    static DWORD tid = 0;
    static HANDLE thread = nullptr, ready = nullptr;
    static uint8_t btnTaken[5] = {}, keyTaken[256] = {};
    static DWORD installedAt = 0;
    static const UINT kInstall = WM_APP + 41, kRemove = WM_APP + 42, kQuit = WM_APP + 43;
    static int maxJump = 400;                // a single step larger than this is a jump (pen, remote desktop), not a movement
}

static HMODULE ThisModule()
{
    HMODULE h = nullptr;
    GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, (LPCWSTR)&ThisModule, &h);
    return h;
}

// Per-monitor DPI awareness for the calling thread (Windows 10 1607 and later; nothing happens before that).
static void ThreadDpiAware()
{
    typedef DPI_AWARENESS_CONTEXT(WINAPI * SetCtxFn)(DPI_AWARENESS_CONTEXT);
    static SetCtxFn fn = (SetCtxFn)GetProcAddress(GetModuleHandleW(L"user32.dll"), "SetThreadDpiAwarenessContext");
    if (fn) fn(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
}

static int ButtonIndex(WPARAM wp, const MSLLHOOKSTRUCT* m)
{
    switch (wp)
    {
    case WM_LBUTTONDOWN: case WM_LBUTTONUP: return 0;
    case WM_RBUTTONDOWN: case WM_RBUTTONUP: return 1;
    case WM_MBUTTONDOWN: case WM_MBUTTONUP: return 2;
    case WM_XBUTTONDOWN: case WM_XBUTTONUP: return HIWORD(m->mouseData) == XBUTTON2 ? 4 : 3;
    }
    return -1;
}

static LRESULT CALLBACK LowLevelMouse(int code, WPARAM wp, LPARAM lp)
{
    if (code != HC_ACTION) return CallNextHookEx(nullptr, code, wp, lp);
    LARGE_INTEGER t0, t1;
    QueryPerformanceCounter(&t0);
    const MSLLHOOKSTRUCT* m = (const MSLLHOOKSTRUCT*)lp;
    const bool injected = (m->flags & LLMHF_INJECTED) != 0;
    bool take = llin::swallow && (!llin::onlyInjected || injected);
    if (llin::onlyInjected && !injected) InterlockedIncrement(&llin::realSeen);
    if (take)
    {
        InterlockedIncrement(&hookst::llMouse);
        InEvt e{};
        switch (wp)
        {
        case WM_MOUSEMOVE:
        {
            POINT c;
            GetCursorPos(&c);
            e.dx = m->pt.x - c.x;
            e.dy = m->pt.y - c.y;
            const bool jump = abs(e.dx) > llin::maxJump || abs(e.dy) > llin::maxJump;
            e.type = jump ? EvMoveTo : EvMove;
            if (jump)
            {
                e.dx = m->pt.x;
                e.dy = m->pt.y;
            }
            if (e.dx || e.dy || jump) llin::ring.Push(e);
            break;
        }
        case WM_LBUTTONDOWN: case WM_RBUTTONDOWN: case WM_MBUTTONDOWN: case WM_XBUTTONDOWN:
        {
            const int b = ButtonIndex(wp, m);
            llin::btnTaken[b] = 1;
            e.type = EvBtnDown;
            e.btn = (uint8_t)b;
            llin::ring.Push(e);
            break;
        }
        case WM_LBUTTONUP: case WM_RBUTTONUP: case WM_MBUTTONUP: case WM_XBUTTONUP:
        {
            const int b = ButtonIndex(wp, m);
            e.type = EvBtnUp;
            e.btn = (uint8_t)b;
            llin::ring.Push(e);
            // a button pressed before the menu opened is let go of in the game too
            if (!llin::btnTaken[b]) take = false;
            llin::btnTaken[b] = 0;
            break;
        }
        case WM_MOUSEWHEEL:
            e.type = EvWheel;
            e.wheel = (short)HIWORD(m->mouseData);
            llin::ring.Push(e);
            break;
        default:
            break;
        }
    }
    QueryPerformanceCounter(&t1);
    InterlockedIncrement(&hookst::llCalls);
    InterlockedAdd64(&hookst::llTicks, t1.QuadPart - t0.QuadPart);
    StoreMax64(&hookst::llMax, t1.QuadPart - t0.QuadPart);
    return take ? 1 : CallNextHookEx(nullptr, code, wp, lp);
}

static LRESULT CALLBACK LowLevelKey(int code, WPARAM wp, LPARAM lp)
{
    if (code != HC_ACTION) return CallNextHookEx(nullptr, code, wp, lp);
    LARGE_INTEGER t0, t1;
    QueryPerformanceCounter(&t0);
    const KBDLLHOOKSTRUCT* k = (const KBDLLHOOKSTRUCT*)lp;
    const bool injected = (k->flags & LLKHF_INJECTED) != 0;
    const bool up = (k->flags & LLKHF_UP) != 0;
    const int vk = (int)(k->vkCode & 0xFF);
    bool take = llin::swallow && (!llin::onlyInjected || injected);
    if (llin::onlyInjected && !injected) InterlockedIncrement(&llin::realSeen);
    // Windows' own combinations stay Windows': Alt (Alt+Tab, Alt+F4), the Windows keys, Ctrl+Esc / Ctrl+Shift+Esc.
    if (take && !llin::keyTaken[vk])
    {
        const bool system = vk == VK_LWIN || vk == VK_RWIN || vk == VK_MENU || vk == VK_LMENU || vk == VK_RMENU || (k->flags & LLKHF_ALTDOWN) ||
                            (vk == VK_ESCAPE && (GetAsyncKeyState(VK_CONTROL) & 0x8000));
        if (system) take = false;
    }
    if (take)
    {
        InterlockedIncrement(&hookst::llKeys);
        InEvt e{};
        e.type = up ? EvKeyUp : (llin::keyTaken[vk] ? EvKeyRepeat : EvKeyDown);
        e.vk = (uint16_t)vk;
        e.scan = (uint16_t)k->scanCode;
        e.flags = (uint16_t)k->flags;
        llin::ring.Push(e);
        if (!up) llin::keyTaken[vk] = 1;
        else
        {
            if (!llin::keyTaken[vk]) take = false;   // pressed before the menu opened: the game sees it let go
            llin::keyTaken[vk] = 0;
        }
    }
    QueryPerformanceCounter(&t1);
    InterlockedIncrement(&hookst::llCalls);
    InterlockedAdd64(&hookst::llTicks, t1.QuadPart - t0.QuadPart);
    StoreMax64(&hookst::llMax, t1.QuadPart - t0.QuadPart);
    return take ? 1 : CallNextHookEx(nullptr, code, wp, lp);
}

static bool g_testNoLowLevel = false;   // offline checks only: behave as if the hooks could not be installed
static bool g_lowWanted = false;        // menu thread: the hooks were last asked to be on

static volatile LONG g_lowErrMouse = 0, g_lowErrKey = 0;   // why Windows refused a hook the last time (0 = it did not)

// Puts on whichever of the two hooks is not on (also asked again by the menu thread while one is missing).
static void LowLevelInstall()
{
    if ((llin::mouse && llin::key) || g_testNoLowLevel) return;
    if (!llin::mouse && !llin::key)
    {
        memset(llin::btnTaken, 0, sizeof(llin::btnTaken));
        memset(llin::keyTaken, 0, sizeof(llin::keyTaken));
        llin::ring.Clear();
    }
    const HMODULE mod = ThisModule();
    if (!llin::mouse) llin::mouse = SetWindowsHookExW(WH_MOUSE_LL, LowLevelMouse, mod, 0);
    const DWORD e1 = llin::mouse ? 0 : GetLastError();
    if (!llin::key) llin::key = SetWindowsHookExW(WH_KEYBOARD_LL, LowLevelKey, mod, 0);
    const DWORD e2 = llin::key ? 0 : GetLastError();
    InterlockedExchange(&llin::mouseOn, llin::mouse ? 1 : 0);
    InterlockedExchange(&llin::keyOn, llin::key ? 1 : 0);
    llin::installedAt = GetTickCount();
    const LONG o1 = InterlockedExchange(&g_lowErrMouse, (LONG)e1), o2 = InterlockedExchange(&g_lowErrKey, (LONG)e2);
    if ((e1 || e2) && (o1 != (LONG)e1 || o2 != (LONG)e2))
        Log("input: low-level hooks: mouse %s (error %lu), keyboard %s (error %lu)%s", llin::mouse ? "on" : "NOT on", e1, llin::key ? "on" : "NOT on", e2,
            e1 == ERROR_NO_MORE_USER_HANDLES || e2 == ERROR_NO_MORE_USER_HANDLES ? " - Windows has run out of window-manager objects for this program" : "");
}

static void LowLevelRemove()
{
    // false when Windows had already taken a hook away (it does that with hooks that answer too slowly)
    const bool okM = !llin::mouse || UnhookWindowsHookEx(llin::mouse);
    const bool okK = !llin::key || UnhookWindowsHookEx(llin::key);
    if (!okM || !okK) Log("input: Windows had already removed the low-level %s hook (it removes hooks that answer too slowly)", !okM ? "mouse" : "keyboard");
    llin::mouse = llin::key = nullptr;
    InterlockedExchange(&llin::mouseOn, 0);
    InterlockedExchange(&llin::keyOn, 0);
    InterlockedExchange(&llin::swallow, 0);
}

static DWORD WINAPI InputThread(LPVOID)
{
    ThreadDpiAware();
    MSG msg;
    PeekMessageW(&msg, nullptr, 0, 0, PM_NOREMOVE);   // makes the message queue
    SetTimer(nullptr, 0, 1000, nullptr);
    SetEvent(llin::ready);
    while (GetMessageW(&msg, nullptr, 0, 0) > 0)
    {
        if (msg.hwnd == nullptr && msg.message == llin::kInstall) LowLevelInstall();
        else if (msg.hwnd == nullptr && msg.message == llin::kRemove) LowLevelRemove();
        else if (msg.hwnd == nullptr && msg.message == llin::kQuit) break;
        else if (msg.message == WM_TIMER && llin::onlyInjected && (llin::mouse || llin::key) && GetTickCount() - llin::installedAt > 20000)
        {
            LowLevelRemove();          // offline checks: never leave a hook on the desktop for long, whatever happens
            Log("input: offline check safety - the low-level hooks were removed after 20 s");
        }
        else DispatchMessageW(&msg);
    }
    LowLevelRemove();
    return 0;
}

static void InputThreadStart()
{
    if (llin::thread) return;
    llin::ready = CreateEventW(nullptr, TRUE, FALSE, nullptr);
    llin::thread = CreateThread(nullptr, 0, InputThread, nullptr, 0, &llin::tid);
    if (llin::thread) WaitForSingleObject(llin::ready, 2000);
}

static void InputThreadStop()
{
    g_lowWanted = false;
    if (!llin::thread) return;
    PostThreadMessageW(llin::tid, llin::kQuit, 0, 0);
    WaitForSingleObject(llin::thread, 2000);
    CloseHandle(llin::thread);
    CloseHandle(llin::ready);
    llin::thread = llin::ready = nullptr;
    llin::tid = 0;
}

// Menu thread: the hooks on (menu open, game in front) or off (menu closed, or another program in front).
// Returns at once; the input thread does it. Asks when the wish changes, and again every 3 seconds while a wanted
// hook is missing (Windows refused it).
static DWORD g_lowAskedAt = 0;
static void LowLevelWant(bool on)
{
    if (!llin::tid) return;
    const DWORD now = GetTickCount();
    if (on == g_lowWanted && !(on && (!llin::mouseOn || !llin::keyOn) && now - g_lowAskedAt > 3000)) return;
    g_lowWanted = on;
    g_lowAskedAt = now;
    if (!on)
    {
        InterlockedExchange(&llin::swallow, 0);
        InterlockedExchange(&g_keepMouse, 0);
        InterlockedExchange(&g_keepKeys, 0);
    }
    PostThreadMessageW(llin::tid, on ? llin::kInstall : llin::kRemove, 0, 0);
}

// Waits (offline checks) until the hooks are on or off as wanted.
static bool LowLevelSettled(bool on, DWORD ms)
{
    const DWORD start = GetTickCount();
    while (GetTickCount() - start < ms)
    {
        if (on ? (llin::mouseOn && llin::keyOn) : (!llin::mouseOn && !llin::keyOn)) return true;
        Sleep(2);
    }
    return false;
}

// ---- once a minute: what the plugin cost the game's thread -----------------------------------------
static DWORD g_statsAt = 0;

static void InputStatsTick(bool force)
{
    const DWORD now = GetTickCount();
    // single long passes, as they happen
    for (;;)
    {
        hookst::Stall& s = hookst::stalls[hookst::stallTail % 16];
        if (!s.full) break;
        Log("game thread: one pass through the plugin's watch took %.1f ms (message 0x%X, %d game call(s)) - the game's messages waited that long", QpcMs(s.ticks),
            s.msg, s.jobs);
        InterlockedExchange(&s.full, 0);
        ++hookst::stallTail;
    }
    if (!g_statsAt) g_statsAt = now;
    if (!force && now - g_statsAt < 60000) return;
    const double minutes = (now - g_statsAt) / 60000.0;
    g_statsAt = now;
    const LONG calls = InterlockedExchange(&hookst::calls, 0), jobs = InterlockedExchange(&hookst::jobs, 0);
    const LONG64 ticks = InterlockedExchange64(&hookst::ticks, 0), maxT = InterlockedExchange64(&hookst::maxTicks, 0);
    const LONG64 jobWait = InterlockedExchange64(&hookst::maxJobWait, 0);
    const LONG rawAll = InterlockedExchange(&hookst::rawAll, 0), rawOpen = InterlockedExchange(&hookst::rawOpen, 0), keysOpen = InterlockedExchange(&hookst::keysOpen, 0);
    const LONG llCalls = InterlockedExchange(&hookst::llCalls, 0), llMouse = InterlockedExchange(&hookst::llMouse, 0), llKeys = InterlockedExchange(&hookst::llKeys, 0);
    const LONG64 llTicks = InterlockedExchange64(&hookst::llTicks, 0), llMax = InterlockedExchange64(&hookst::llMax, 0);
    const LONG64 lockMax = InterlockedExchange64(&hookst::lockMax, 0);
    const char* lockWhere = hookst::lockMaxWhere;
    hookst::lockMaxWhere = nullptr;
    // window-manager objects of the whole game process (Windows allows 10,000; at the limit hooks, menus and the mouse fail)
    {
        static DWORD lastUser = 0;
        const HANDLE me = GetCurrentProcess();
        const DWORD user = GetGuiResources(me, GR_USEROBJECTS), gdi = GetGuiResources(me, GR_GDIOBJECTS);
        const DWORD userPeak = GetGuiResources(me, 4 /* GR_USEROBJECTS_PEAK */), gdiPeak = GetGuiResources(me, 2 /* GR_GDIOBJECTS_PEAK */);
        const LONG asked = InterlockedExchange(&rsnap::queries, 0);
        Log("window-manager objects of the game: USER %lu (highest %lu), GDI %lu (highest %lu); memory questions to Windows in the last minute %ld",
            user, userPeak, gdi, gdiPeak, asked);
        if ((lastUser && user > lastUser + 300) || user > 6000)
            Log("WARNING: the game's window-manager objects keep growing (USER %lu, %lu a minute ago; Windows stops at 10,000 and then the mouse, "
                "menus and hooks fail). Close the Crimson Dialogue menu and tell the plugin's author.", user, lastUser);
        lastUser = user;
    }
    if (!calls && !llCalls && !force) return;
    const double total = QpcMs(ticks);
    Log("game thread, last %.1f min: the plugin's watch ran %ld times, %.1f ms in all (%.3f %% of the time), longest pass %.2f ms; %ld game call(s) made there, "
        "longest wait for the game's thread to take one %lld ms; raw input messages through its queue %ld (%ld while the menu was open, %ld of them keys) | "
        "menu input: low-level hooks %ld calls (%ld mouse, %ld keys kept), %.2f ms in all, longest %.3f ms | shared lock held at most %.1f ms (%s)",
        minutes, calls, total, minutes > 0 ? total / (minutes * 600.0) : 0.0, QpcMs(maxT), jobs, (long long)jobWait, rawAll, rawOpen, keysOpen, llCalls, llMouse,
        llKeys, QpcMs(llTicks), QpcMs(llMax), QpcMs(lockMax), lockWhere ? lockWhere : "-");
}
