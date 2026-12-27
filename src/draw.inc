// Drawing the menu, and finding what the pointer is on. Included by ui.inc. Menu thread (the offline
// checks draw into pictures from their own thread). Every size follows the window (Layout, ui.inc).

// ---- text measuring (any thread: the speaker refresh can ask for the layout) ---------------------
static SRWLOCK g_measureLock = SRWLOCK_INIT;

static int TextWidthPx(const char* s, int height, bool bold)
{
    struct Cached { int height; bool bold; HFONT font; };
    static Cached cache[8];
    static int cached = 0;
    static HDC dc = nullptr;
    AcquireSRWLockExclusive(&g_measureLock);
    if (!dc) dc = CreateCompatibleDC(nullptr);
    HFONT font = nullptr;
    for (int i = 0; i < cached; ++i)
        if (cache[i].height == height && cache[i].bold == bold) font = cache[i].font;
    if (!font)
    {
        font = CreateFontA(-height, 0, 0, 0, bold ? FW_SEMIBOLD : FW_NORMAL, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, "Segoe UI");
        if (cached == 8)
        {
            DeleteObject(cache[0].font);
            memmove(cache, cache + 1, sizeof(Cached) * 7);
            --cached;
        }
        cache[cached++] = Cached{height, bold, font};
    }
    wchar_t w[400];
    int n = MultiByteToWideChar(CP_UTF8, 0, s, -1, w, 400);
    n = n > 0 ? n - 1 : 0;
    HGDIOBJ old = SelectObject(dc, font);
    SIZE sz{};
    GetTextExtentPoint32W(dc, w, n, &sz);
    SelectObject(dc, old);
    ReleaseSRWLockExclusive(&g_measureLock);
    return sz.cx;
}

// ---- the parts of a row of buttons, the scrollbar, the filter box --------------------------------
static std::string ButtonLabel(const ConvLine& l, int i)
{
    switch (l.actions[i])
    {
    case BtnPlay: return l.playing ? "Stop (Space)" : "Play now (Space)";
    case BtnTest: return "As if its moment came (Insert)";
    default: return l.enabled ? "Switch off (Delete)" : "Switch on (Delete)";
    }
}

static RECT ButtonRect(const Layout& L, const ConvLine& l, int row, int i)
{
    int x = L.x0 + Px(40);
    for (int k = 0; k < i; ++k) x += TextWidthPx(ButtonLabel(l, k).c_str(), Px(15), false) + Px(24) + Px(10);
    const int ry = L.listY + row * L.rowH;
    return RECT{x, ry + Px(3), x + TextWidthPx(ButtonLabel(l, i).c_str(), Px(15), false) + Px(24), ry + L.rowH - Px(3)};
}

static RECT ScrollThumb(const Layout& L, int n, int top)
{
    const int track = L.scroll.bottom - L.scroll.top;
    if (n <= L.rows || track <= 0) return RECT{0, 0, 0, 0};
    const int h = std::max(Px(26), track * L.rows / n);
    const int y = L.scroll.top + (int)((long long)(track - h) * top / std::max(1, n - L.rows));
    return RECT{L.scroll.left, y, L.scroll.right, y + h};
}

static RECT FilterRect(const Layout& L, int tab)
{
    if (tab == TabConvs) return L.filter;
    // the Line kinds list: right of the speaker choice
    const int left = L.next.right + Px(100), right = std::min(L.w - Px(120), left + Px(280));
    return right - left > Px(120) ? RECT{left, L.filter.top, right, L.filter.bottom} : RECT{0, 0, 0, 0};
}

static int HitTest(const Layout& L, POINT c, int* row, int* sub)
{
    *row = -1;
    *sub = -1;
    if (c.x < 0 || c.y < 0 || c.x >= L.w || c.y >= L.h) return ZoneNone;
    if (PtInRect(&L.close, c)) return ZoneClose;
    // the edges and corners size the window
    const int e = L.edge, corner = Px(18);
    int edges = 0;
    if (c.x < e) edges |= EdgeLeft;
    if (c.x >= L.w - e) edges |= EdgeRight;
    if (c.y < e) edges |= EdgeTop;
    if (c.y >= L.h - e) edges |= EdgeBottom;
    if (c.y >= L.h - corner && c.x >= L.w - corner) edges = EdgeRight | EdgeBottom;
    if (c.y >= L.h - corner && c.x < corner) edges = EdgeLeft | EdgeBottom;
    if (edges)
    {
        *sub = edges;
        return ZoneEdge;
    }
    for (int i = 0; i < TabCount; ++i)
        if (PtInRect(&L.tab[i], c))
        {
            *row = i;
            return ZoneTab;
        }
    if (c.y < L.barH) return ZoneTitle;
    const RECT fr = FilterRect(L, g_tab);
    if ((g_tab == TabConvs || g_tab == TabKinds) && PtInRect(&fr, c)) return ZoneFilter;
    if (g_tab == TabConvs)
        for (int i = 0; i < 3; ++i)
            if (PtInRect(&L.chip[i], c))
            {
                *row = i;
                return ZoneChip;
            }
    if (g_tab == TabKinds && PtInRect(&L.prev, c)) return ZonePrev;
    if (g_tab == TabKinds && PtInRect(&L.next, c)) return ZoneNext;
    const int n = g_tab == TabConvs ? (int)g_lines.size() : RowCount();
    RECT track = L.scroll;
    InflateRect(&track, Px(4), 0);
    if (n > L.rows && PtInRect(&track, c))
    {
        const RECT th = ScrollThumb(L, n, g_top);
        *row = c.y < th.top ? 0 : c.y >= th.bottom ? 2 : 1;
        return ZoneScroll;
    }
    if (c.x >= Px(8) && c.x < L.scroll.left - Px(4) && c.y >= L.listY && c.y < L.listY + L.rows * L.rowH)
    {
        *row = (c.y - L.listY) / L.rowH;
        const int idx = g_top + *row;
        if (g_tab == TabConvs && idx < (int)g_lines.size() && g_lines[idx].kind == LButtons)
            for (int i = 0; i < (int)g_lines[idx].actions.size(); ++i)
            {
                const RECT b = ButtonRect(L, g_lines[idx], *row, i);
                if (PtInRect(&b, c)) *sub = i;
            }
        return ZoneRow;
    }
    return ZoneNone;
}

// ---- drawing helpers ----------------------------------------------------------------------------
static int ToWide(const char* s, wchar_t* w, int cap)
{
    int n = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, s, -1, w, cap);
    if (n <= 0) n = MultiByteToWideChar(CP_ACP, 0, s, -1, w, cap);
    return n > 0 ? n - 1 : 0;
}

static void DrawTextAt(HDC dc, int x, int y, COLORREF col, const char* s)
{
    wchar_t w[400];
    const int n = ToWide(s, w, 400);
    SetTextColor(dc, col);
    TextOutW(dc, x, y, w, n);
}

// Text that is cut off with "..." when it does not fit between x and right.
static void DrawTextIn(HDC dc, int x, int y, int right, COLORREF col, const char* s)
{
    if (right <= x) return;
    wchar_t w[400];
    const int n = ToWide(s, w, 400);
    RECT r{x, y, right, y + Px(30)};
    SetTextColor(dc, col);
    DrawTextW(dc, w, n, &r, DT_SINGLELINE | DT_END_ELLIPSIS | DT_NOPREFIX | DT_LEFT | DT_TOP);
}

static int TextWidthIn(HDC dc, const char* s)
{
    wchar_t w[400];
    const int n = ToWide(s, w, 400);
    SIZE sz{};
    GetTextExtentPoint32W(dc, w, n, &sz);
    return sz.cx;
}

static void FillBox(HDC dc, const RECT& r, COLORREF col)
{
    HBRUSH b = CreateSolidBrush(col);
    FillRect(dc, &r, b);
    DeleteObject(b);
}

static void FrameBox(HDC dc, const RECT& r, COLORREF col)
{
    HBRUSH b = CreateSolidBrush(col);
    FrameRect(dc, &r, b);
    DeleteObject(b);
}

static void Line(HDC dc, int x0, int y0, int x1, int y1, COLORREF col, int width)
{
    HPEN pen = CreatePen(PS_SOLID, width, col);
    HGDIOBJ old = SelectObject(dc, pen);
    MoveToEx(dc, x0, y0, nullptr);
    LineTo(dc, x1, y1);
    SelectObject(dc, old);
    DeleteObject(pen);
}

// A tick, a cross or a question mark in front of a condition.
static void DrawMark(HDC dc, int x, int y, int mark, COLORREF good, COLORREF bad, COLORREF dim)
{
    const int s = Px(12);
    if (mark == 1)
    {
        Line(dc, x, y + s / 2, x + s / 3, y + s, good, Px(2));
        Line(dc, x + s / 3, y + s, x + s, y, good, Px(2));
    }
    else if (mark == 2)
    {
        Line(dc, x, y, x + s, y + s, bad, Px(2));
        Line(dc, x, y + s, x + s, y, bad, Px(2));
    }
    else if (mark == 3) DrawTextAt(dc, x + Px(2), y - Px(4), dim, "?");
}

// The open / closed arrow in front of an entry.
static void DrawArrow(HDC dc, int x, int y, bool open, COLORREF col)
{
    POINT p[3];
    if (open)
    {
        p[0] = POINT{x, y + Px(2)};
        p[1] = POINT{x + Px(12), y + Px(2)};
        p[2] = POINT{x + Px(6), y + Px(9)};
    }
    else
    {
        p[0] = POINT{x + Px(2), y - Px(2)};
        p[1] = POINT{x + Px(9), y + Px(4)};
        p[2] = POINT{x + Px(2), y + Px(10)};
    }
    HBRUSH b = CreateSolidBrush(col);
    HPEN pen = CreatePen(PS_SOLID, 1, col);
    HGDIOBJ ob = SelectObject(dc, b), op = SelectObject(dc, pen);
    Polygon(dc, p, 3);
    SelectObject(dc, ob);
    SelectObject(dc, op);
    DeleteObject(b);
    DeleteObject(pen);
}

// The menu's own pointer: an arrow, or the sign of what a press there would do (move, size).
static void DrawPointer(HDC dc, POINT ptr, int zone, int edges)
{
    const COLORREF white = RGB(250, 250, 250), black = RGB(0, 0, 0);
    if (zone == ZoneEdge || zone == ZoneTitle)
    {
        const int r = Px(9);
        auto twoWay = [&](int dx, int dy) {
            for (int pass = 0; pass < 2; ++pass)
            {
                const COLORREF col = pass ? white : black;
                const int w = pass ? Px(2) : Px(4);
                Line(dc, ptr.x - dx, ptr.y - dy, ptr.x + dx, ptr.y + dy, col, w);
                Line(dc, ptr.x + dx, ptr.y + dy, ptr.x + dx - (dx ? (dx > 0 ? Px(4) : -Px(4)) : Px(4)), ptr.y + dy - (dy ? (dy > 0 ? Px(4) : -Px(4)) : -Px(4)), col, w);
                Line(dc, ptr.x + dx, ptr.y + dy, ptr.x + dx - (dx ? (dx > 0 ? Px(4) : -Px(4)) : -Px(4)), ptr.y + dy - (dy ? (dy > 0 ? Px(4) : -Px(4)) : Px(4)), col, w);
                Line(dc, ptr.x - dx, ptr.y - dy, ptr.x - dx + (dx ? (dx > 0 ? Px(4) : -Px(4)) : Px(4)), ptr.y - dy + (dy ? (dy > 0 ? Px(4) : -Px(4)) : -Px(4)), col, w);
                Line(dc, ptr.x - dx, ptr.y - dy, ptr.x - dx + (dx ? (dx > 0 ? Px(4) : -Px(4)) : -Px(4)), ptr.y - dy + (dy ? (dy > 0 ? Px(4) : -Px(4)) : Px(4)), col, w);
            }
        };
        if (zone == ZoneTitle)
        {
            twoWay(r, 0);
            twoWay(0, r);
        }
        else
        {
            const int dx = (edges & (EdgeLeft | EdgeRight)) ? r : 0, dy = (edges & (EdgeTop | EdgeBottom)) ? r : 0;
            const bool flip = (edges & EdgeLeft) && (edges & EdgeBottom);
            twoWay(dx, flip ? -dy : dy);
        }
        return;
    }
    POINT a[7] = {{0, 0}, {0, 17}, {4, 13}, {7, 20}, {10, 19}, {7, 12}, {12, 12}};
    for (POINT& p : a)
    {
        p.x = ptr.x + Px(p.x);
        p.y = ptr.y + Px(p.y);
    }
    HBRUSH b = CreateSolidBrush(white);
    HPEN pen = CreatePen(PS_SOLID, 1, black);
    HGDIOBJ ob = SelectObject(dc, b), op = SelectObject(dc, pen);
    Polygon(dc, a, 7);
    SelectObject(dc, ob);
    SelectObject(dc, op);
    DeleteObject(b);
    DeleteObject(pen);
}

static const char* const kDot = "  \xC2\xB7  ";

// The keys of the list showing, most important first; DrawHelp fits as many as the width allows on two lines.
static std::vector<std::string> HelpParts(int tab)
{
    const std::string right = "\xE2\x86\x92", left = "\xE2\x86\x90";
    std::vector<std::string> p;
    switch (tab)
    {
    case TabConvs:
        p = {"Type to find", "Enter or " + right + " / " + left + ": details", "Space: play / stop", "Insert: as if its moment came", "Delete: off / on",
             "F2 F3 F4: what shows", "Esc: clear"};
        break;
    case TabKinds: p = {"Type to find", "Enter or a click: say it", left + " / " + right + ": speaker", "Esc: clear"}; break;
    case TabNow: p = {"Enter on a play: show that dialogue"}; break;
    case TabMemory: p = {"Enter: flip a flag, or forget that a dialogue played; variables show their values"}; break;
    default: p = {"Enter, " + left + " / " + right + ": change a setting"}; break;
    }
    for (const char* g : {"Tab: next list", "End: close", "Backspace: stop talking", "Wheel, PgUp / PgDn: scroll", "Drag the title: move",
                          "Drag an edge or corner: size", "Ctrl+arrows: move", "Ctrl+Shift+arrows: size"})
        p.push_back(g);
    return p;
}

// oneLine: only the lower line is free (the selected setting's sentence took two lines), the most important keys go there.
static void DrawHelp(HDC dc, int x, int y0, int y1, int right, int tab, COLORREF c0, COLORREF c1, bool oneLine = false)
{
    const int dot = TextWidthIn(dc, kDot), avail = right - x;
    std::string line[2];
    int used[2] = {0, 0};
    for (const std::string& part : HelpParts(tab))
    {
        const int w = TextWidthIn(dc, part.c_str());
        for (int k = 0; k < (oneLine ? 1 : 2); ++k)
        {
            const int need = used[k] ? dot + w : w;
            if (used[k] + need > avail) continue;
            line[k] += (used[k] ? kDot : "") + part;
            used[k] += need;
            break;
        }
    }
    if (oneLine)
    {
        DrawTextIn(dc, x, y1, right, c0, line[0].c_str());
        return;
    }
    DrawTextIn(dc, x, y0, right, c0, line[0].c_str());
    DrawTextIn(dc, x, y1, right, c1, line[1].c_str());
}

// The selected setting's sentence at the bottom: one line when it fits, else broken at a space into two (the second is
// cut with "..." only if even two are not enough). Returns how many lines it takes. Expects the footer's font in `dc`.
static int FooterHelpLines(HDC dc, const std::string& s, int avail, std::string out[2])
{
    out[0] = s;
    out[1].clear();
    if (TextWidthIn(dc, s.c_str()) <= avail) return 1;
    size_t cut = std::string::npos;
    for (size_t i = s.find(' '); i != std::string::npos; i = s.find(' ', i + 1))
    {
        if (TextWidthIn(dc, s.substr(0, i).c_str()) > avail) break;
        cut = i;
    }
    if (cut == std::string::npos) return 1;
    out[0] = s.substr(0, cut);
    out[1] = s.substr(cut + 1);
    return 2;
}

// What one visible row needs for drawing, taken while the lock is held.
struct DrawRow
{
    int kind = 0;                // ConvLine kinds; for the other lists: 100 plain row, 101 header
    std::string a, b, c;
    int tone = 0, mark = 0;
    bool open = false, enabled = true, playing = false;
    std::vector<std::string> buttons;
};

static void PaintMenu(HWND wnd, HDC target)
{
    RECT rc;
    GetClientRect(wnd, &rc);
    const Layout L = LayoutFor(rc.right, rc.bottom);
    // Take a copy of what is shown, then draw without holding the lock.
    std::vector<DrawRow> rows;
    std::vector<Speaker> speakers;
    int speakerIdx, sel, top, hoverRow, hoverZone, hoverSub, tab, total = 0, shown = 0, all = 0;
    char status[200], problem[200], convProblem[200];
    std::string filterText, chips[3], help;
    bool focus, chipActive[3] = {};
    POINT ptr;
    {
        Guard lk(g_lock);
        speakers = g_speakers;
        speakerIdx = g_speakerIdx;
        tab = g_tab;
        sel = g_sel;
        top = g_top;
        hoverRow = g_hoverRow;
        hoverZone = g_hoverZone;
        hoverSub = g_hoverSub;
        strcpy_s(status, g_status);
        help = SelectedRowHelp(tab, sel);       // Settings: what the selected setting does, in one sentence
        strcpy_s(problem, g_listProblem);
        strcpy_s(convProblem, g_convsProblem);
        ptr = POINT{g_ptr.x - g_menuRect.left, g_ptr.y - g_menuRect.top};
        focus = g_filterFocus;
        filterText = tab == TabConvs ? g_cf.text : g_kf;
        chips[0] = ShowChipText();
        chips[1] = StartChipText();
        chips[2] = PackChipText();
        chipActive[0] = g_cf.show != 0;
        chipActive[1] = g_cf.trig >= 0;
        chipActive[2] = !g_cf.pack.empty();
        if (tab == TabConvs)
        {
            RebuildConvLines();
            total = (int)g_lines.size();
            ConvCounts(&shown, &all);
            for (int i = top; i < total && i < top + L.rows; ++i)
            {
                ConvLine& l = g_lines[i];
                if (l.kind == LEntry) FillEntryText(l);
                DrawRow r;
                r.kind = l.kind;
                r.a = l.a;
                r.b = l.b;
                r.c = l.c;
                r.tone = l.tone;
                r.mark = l.mark;
                r.open = l.open;
                r.enabled = l.enabled;
                r.playing = l.playing;
                for (size_t k = 0; k < l.actions.size(); ++k) r.buttons.push_back(ButtonLabel(l, (int)k));
                rows.push_back(r);
            }
        }
        else if (tab == TabKinds)
        {
            std::vector<int> vis;
            VisibleKinds(vis);
            total = (int)vis.size();
            const CastBark* list;
            int n;
            CurrentList(&list, &n);
            all = n;
            shown = total;
            for (int i = top; i < total && i < top + L.rows; ++i)
            {
                const CastBark& b = list[vis[i]];
                DrawRow r;
                r.kind = 100;
                r.a = KindName(b) + " (" + std::to_string(b.lines) + ")";
                r.b = std::string("\"") + b.sample + "\"";
                rows.push_back(r);
            }
        }
        else
        {
            std::vector<PageRow> page;
            PageRows(tab, page);
            total = (int)page.size();
            for (int i = top; i < total && i < top + L.rows; ++i)
            {
                const PageRow& p = page[i];
                DrawRow r;
                r.kind = p.kind == RowHeader ? 101 : 100;
                r.a = p.label;
                r.b = p.value;
                r.c = p.note;
                r.tone = p.tone;
                rows.push_back(r);
            }
        }
    }
    PAINTSTRUCT ps;
    HDC wdc = target ? target : BeginPaint(wnd, &ps);
    HDC dc = CreateCompatibleDC(wdc);
    HBITMAP bmp = CreateCompatibleBitmap(wdc, rc.right, rc.bottom);
    HGDIOBJ oldBmp = SelectObject(dc, bmp);
    const COLORREF cBg = RGB(16, 17, 22), cBar = RGB(24, 25, 32), cText = RGB(232, 232, 236), cDim = RGB(150, 152, 160), cFaint = RGB(104, 107, 118);
    const COLORREF cGold = RGB(230, 184, 96), cWarn = RGB(240, 120, 110), cGood = RGB(126, 204, 136), cEdge = RGB(196, 148, 60);
    const COLORREF cBtn = RGB(40, 42, 52), cBtnHot = RGB(74, 60, 30), cSel = RGB(58, 46, 22), cSelSoft = RGB(40, 35, 26), cHover = RGB(32, 34, 44);
    auto toneColor = [&](int tone) { return tone == 1 ? cDim : tone == 2 ? cWarn : tone == 3 ? cGold : tone == 4 ? cGood : cText; };
    FillBox(dc, rc, cBg);
    RECT bar{0, 0, rc.right, L.barH};
    FillBox(dc, bar, cBar);
    FrameBox(dc, rc, cEdge);
    RECT side{0, 0, Px(5), rc.bottom};
    FillBox(dc, side, cEdge);
    SetBkMode(dc, TRANSPARENT);
    HFONT font = CreateFontA(-Px(18), 0, 0, 0, FW_NORMAL, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, "Segoe UI");
    HFONT bold = CreateFontA(-Px(20), 0, 0, 0, FW_SEMIBOLD, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, "Segoe UI");
    HFONT small = CreateFontA(-Px(15), 0, 0, 0, FW_NORMAL, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, "Segoe UI");
    HFONT smallBold = CreateFontA(-Px(15), 0, 0, 0, FW_SEMIBOLD, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, "Segoe UI");
    // the menu's title (0.4.0: the mod's name, before it "Banter"); a little smaller at the narrowest sizes (LayoutFor)
    HFONT titleFont = L.titlePx == Px(20) ? nullptr
                                          : CreateFontA(-L.titlePx, 0, 0, 0, FW_SEMIBOLD, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, "Segoe UI");
    HGDIOBJ oldFont = SelectObject(dc, titleFont ? titleFont : bold);
    DrawTextAt(dc, L.x0, Px(11) + (Px(20) - L.titlePx) / 2, cGold, kModName);
    SelectObject(dc, font);
    if (titleFont) DeleteObject(titleFont);
    for (int i = 0; i < TabCount; ++i)
    {
        const bool hot = hoverZone == ZoneTab && hoverRow == i;
        FillBox(dc, L.tab[i], i == tab ? cSel : hot ? cBtnHot : cBtn);
        DrawTextIn(dc, L.tab[i].left + Px(12), L.tab[i].top + Px(4), L.tab[i].right - Px(4), i == tab ? cGold : cText, kTabNames[i]);
    }
    FillBox(dc, L.close, hoverZone == ZoneClose ? cBtnHot : cBtn);
    DrawTextAt(dc, L.close.left + Px(10), L.close.top + Px(4), cText, "X");

    char line[400];
    const int listRight = L.scroll.left - Px(6);
    auto rowBox = [&](int row, int i, bool detail) {
        const int ry = L.listY + row * L.rowH;
        RECT hr{Px(8), ry, listRight, ry + L.rowH - Px(2)};
        if (i == sel) FillBox(dc, hr, detail ? cSelSoft : cSel);
        else if (hoverZone == ZoneRow && row == hoverRow) FillBox(dc, hr, cHover);
        if (i == sel && detail)
        {
            RECT mark{Px(8), ry, Px(11), ry + L.rowH - Px(2)};
            FillBox(dc, mark, cGold);
        }
        return ry;
    };
    auto drawFilter = [&](const RECT& fr) {
        if (fr.right <= fr.left) return;
        FillBox(dc, fr, cBtn);
        FrameBox(dc, fr, focus ? cGold : hoverZone == ZoneFilter ? cEdge : RGB(70, 72, 84));
        if (filterText.empty()) DrawTextIn(dc, fr.left + Px(10), fr.top + Px(4), fr.right - Px(6), cFaint, focus ? "" : "Type to find...");
        else DrawTextIn(dc, fr.left + Px(10), fr.top + Px(4), fr.right - Px(6), cText, filterText.c_str());
        if (focus)
        {
            const int cx = std::min((int)fr.right - Px(6), (int)fr.left + Px(10) + (filterText.empty() ? 0 : TextWidthIn(dc, filterText.c_str())) + Px(1));
            Line(dc, cx, fr.top + Px(6), cx, fr.bottom - Px(6), cGold, std::max(1, Px(2)));
        }
    };
    auto drawCount = [&](int x, int right) {
        if (right - x < Px(40)) return;
        if (tab == TabConvs) sprintf_s(line, shown == all ? "%d in all" : "%d of %d", shown, all);
        else if (tab == TabKinds) sprintf_s(line, shown == all ? "%d kinds" : "%d of %d", shown, all);
        else sprintf_s(line, "%d of %d", std::min(sel + 1, total), total);
        const int tw = TextWidthIn(dc, line);
        DrawTextIn(dc, std::max(x, right - tw), Px(54), right, cDim, line);
    };

    if (!g.ready)
    {
        sprintf_s(line, "Not working: %s.", g.problem);
        DrawTextIn(dc, L.x0, Px(54), rc.right - Px(16), cWarn, line);
        DrawTextIn(dc, L.x0, L.listY + Px(4), rc.right - Px(16), cDim, "Details are in CrimsonDialogue.log next to the game program.");
    }
    else if (tab == TabConvs)
    {
        drawFilter(L.filter);
        SelectObject(dc, small);
        for (int i = 0; i < 3; ++i)
        {
            const RECT& r = L.chip[i];
            if (r.right > listRight) break;
            FillBox(dc, r, chipActive[i] ? cSel : hoverZone == ZoneChip && hoverRow == i ? cBtnHot : cBtn);
            const std::string key = "F" + std::to_string(i + 2);
            const int kw = TextWidthIn(dc, key.c_str());
            DrawTextIn(dc, r.left + Px(8), r.top + Px(6), r.right - kw - Px(12), chipActive[i] ? cGold : cText, chips[i].c_str());
            DrawTextAt(dc, r.right - kw - Px(6), r.top + Px(6), cFaint, key.c_str());
        }
        SelectObject(dc, font);
        drawCount(L.chip[2].right + Px(8), listRight);
        if (!g_line.ready && rows.empty())
        {
            sprintf_s(line, "Dialogues cannot play: %s.", g_line.problem);
            DrawTextIn(dc, L.x0, L.listY + Px(4), listRight, cWarn, line);
        }
        if (rows.empty())
        {
            const bool filtered = all > 0;
            DrawTextIn(dc, L.x0, L.listY + Px(34), listRight, cText, filtered ? "Nothing matches the filter." : "No dialogues yet.");
            DrawTextIn(dc, L.x0, L.listY + Px(64), listRight, cDim,
                       filtered ? "Esc clears it." : "Make one in the web tool (Crimson Dialogue Studio) and save it; it shows up here by itself.");
            if (convProblem[0])
            {
                sprintf_s(line, "Problem: %s.", convProblem);
                DrawTextIn(dc, L.x0, L.listY + Px(94), listRight, cWarn, line);
            }
        }
        const int W = listRight - L.x0;
        const int nameRight = L.x0 + Px(22) + W * 36 / 100, aboutRight = nameRight + Px(12) + W * 27 / 100;
        for (int row = 0; row < (int)rows.size(); ++row)
        {
            const DrawRow& r = rows[row];
            const int i = top + row;
            const bool detail = r.kind != LEntry;
            const int ry = rowBox(row, i, detail);
            const int ty = ry + Px(3);
            if (r.kind == LEntry)
            {
                DrawArrow(dc, L.x0, ry + Px(9), r.open, i == sel ? cGold : cDim);
                DrawTextIn(dc, L.x0 + Px(22), ty, nameRight, r.playing || i == sel ? cGold : r.enabled ? cText : cDim, r.a.c_str());
                DrawTextIn(dc, nameRight + Px(12), ty, aboutRight, cDim, r.b.c_str());
                DrawTextIn(dc, aboutRight + Px(12), ty, listRight - Px(6), toneColor(r.tone), r.c.c_str());
                continue;
            }
            const int x = L.x0 + Px(40);
            SelectObject(dc, small);
            const int sty = ry + Px(5);
            switch (r.kind)
            {
            case LHeader:
            {
                SelectObject(dc, smallBold);
                DrawTextIn(dc, L.x0 + Px(28), sty, listRight, cGold, r.a.c_str());
                const int tw = std::min(listRight - L.x0 - Px(28), TextWidthIn(dc, r.a.c_str()));
                if (L.x0 + Px(28) + tw + Px(10) < listRight - Px(10))
                    Line(dc, L.x0 + Px(28) + tw + Px(10), ry + L.rowH / 2, listRight - Px(10), ry + L.rowH / 2, RGB(60, 54, 40), 1);
                break;
            }
            case LText:
                if (r.b.empty()) DrawTextIn(dc, x, sty, listRight - Px(6), toneColor(r.tone), r.a.c_str());
                else
                {
                    const int mid = x + (listRight - x) * 58 / 100;
                    DrawTextIn(dc, x, sty, mid - Px(10), toneColor(r.tone), r.a.c_str());
                    DrawTextIn(dc, mid, sty, listRight - Px(6), r.tone == 3 ? cGold : cDim, r.b.c_str());
                }
                break;
            case LCond:
            {
                DrawMark(dc, x, ry + Px(8), r.mark, cGood, cWarn, cDim);
                const int mid = x + Px(22) + (listRight - x) * 52 / 100;
                DrawTextIn(dc, x + Px(22), sty, mid - Px(10), r.mark == 1 ? cText : r.mark == 2 ? cText : cDim, r.a.c_str());
                DrawTextIn(dc, mid, sty, listRight - Px(6), r.mark == 1 ? cGood : r.mark == 2 ? cWarn : cDim, r.b.c_str());
                break;
            }
            case LPlay:
            {
                DrawTextIn(dc, x, sty, x + Px(110), cDim, r.a.c_str());
                const int outRight = x + Px(118) + (listRight - x) * 42 / 100;
                DrawTextIn(dc, x + Px(118), sty, outRight, toneColor(r.tone), r.b.c_str());
                DrawTextIn(dc, outRight + Px(10), sty, listRight - Px(6), cDim, r.c.c_str());
                break;
            }
            case LButtons:
            {
                ConvLine probe;
                probe.actions.resize(r.buttons.size());
                for (size_t k = 0; k < r.buttons.size(); ++k)
                {
                    int bx = x;
                    for (size_t j = 0; j < k; ++j) bx += TextWidthPx(r.buttons[j].c_str(), Px(15), false) + Px(24) + Px(10);
                    RECT b{bx, ry + Px(3), bx + TextWidthPx(r.buttons[k].c_str(), Px(15), false) + Px(24), ry + L.rowH - Px(3)};
                    if (b.right > listRight) break;
                    const bool hot = hoverZone == ZoneRow && hoverRow == row && hoverSub == (int)k;
                    FillBox(dc, b, hot ? cBtnHot : cBtn);
                    FrameBox(dc, b, hot ? cGold : RGB(80, 70, 50));
                    DrawTextAt(dc, b.left + Px(12), b.top + Px(3), hot ? cGold : cText, r.buttons[k].c_str());
                }
                break;
            }
            case LDebug:
                DrawTextIn(dc, x, sty, listRight - Px(6), cFaint, r.a.c_str());
                break;
            }
            SelectObject(dc, font);
        }
    }
    else if (tab != TabKinds)
    {
        DrawTextIn(dc, L.x0, Px(54), listRight - Px(110), cDim, kPageHints[tab]);
        drawCount(listRight - Px(100), listRight);
        const int labelRight = L.x0 + (listRight - L.x0) * 42 / 100;
        for (int row = 0; row < (int)rows.size(); ++row)
        {
            const DrawRow& r = rows[row];
            const int i = top + row;
            const int ry = rowBox(row, i, false);
            const int ty = ry + Px(3);
            const COLORREF col = toneColor(r.tone);
            if (r.kind == 101)
            {
                SelectObject(dc, smallBold);
                DrawTextIn(dc, L.x0, ry + Px(5), listRight, cGold, r.a.c_str());
                const int tw = TextWidthIn(dc, r.a.c_str());
                if (L.x0 + tw + Px(10) < listRight - Px(10)) Line(dc, L.x0 + tw + Px(10), ry + L.rowH / 2, listRight - Px(10), ry + L.rowH / 2, RGB(60, 54, 40), 1);
                SelectObject(dc, font);
            }
            else if (r.b.empty()) DrawTextIn(dc, L.x0, ty, listRight - Px(6), i == sel ? cGold : col, r.a.c_str());
            else
            {
                DrawTextIn(dc, L.x0, ty, labelRight, i == sel ? cGold : cText, r.a.c_str());
                DrawTextIn(dc, labelRight + Px(12), ty, listRight - Px(6), col, r.b.c_str());
                if (!r.c.empty())
                {
                    const int vw = TextWidthIn(dc, r.b.c_str());
                    const int nx = labelRight + Px(12) + vw + Px(14);
                    SelectObject(dc, small);
                    if (nx < listRight - Px(60)) DrawTextIn(dc, nx, ty + Px(2), listRight - Px(6), cDim, r.c.c_str());
                    SelectObject(dc, font);
                }
            }
        }
    }
    else if (speakers.empty())
    {
        sprintf_s(line, "No speaker available: %s.", problem[0] ? problem : "looking...");
        DrawTextIn(dc, L.x0, Px(54), listRight, cWarn, line);
    }
    else
    {
        const Speaker& sp = speakers[std::min(speakerIdx, (int)speakers.size() - 1)];
        DrawTextAt(dc, L.x0, Px(54), cDim, "Speaker");
        FillBox(dc, L.prev, hoverZone == ZonePrev ? cBtnHot : cBtn);
        FillBox(dc, L.next, hoverZone == ZoneNext ? cBtnHot : cBtn);
        DrawTextAt(dc, L.prev.left + Px(10), L.prev.top + Px(3), cText, "<");
        DrawTextAt(dc, L.next.left + Px(10), L.next.top + Px(3), cText, ">");
        const int lw = TextWidthIn(dc, sp.label);
        DrawTextIn(dc, std::max((int)L.prev.right + Px(6), (int)(L.prev.right + L.next.left - lw) / 2), Px(54), L.next.left - Px(6), cText, sp.label);
        sprintf_s(line, "%d of %d", speakerIdx + 1, (int)speakers.size());
        DrawTextAt(dc, L.next.right + Px(12), Px(54), cDim, line);
        drawFilter(FilterRect(L, TabKinds));
        drawCount(FilterRect(L, TabKinds).right + Px(8), listRight);
        if (rows.empty()) DrawTextIn(dc, L.x0, L.listY + Px(4), listRight, cDim, "No kind of line matches the filter. Esc clears it.");
        const int sampleX = L.x0 + (listRight - L.x0) * 36 / 100;
        for (int row = 0; row < (int)rows.size(); ++row)
        {
            const DrawRow& r = rows[row];
            const int i = top + row;
            const int ry = rowBox(row, i, false);
            DrawTextIn(dc, L.x0, ry + Px(3), sampleX - Px(10), i == sel ? cGold : cText, r.a.c_str());
            DrawTextIn(dc, sampleX, ry + Px(3), listRight - Px(6), cDim, r.b.c_str());
        }
    }

    // the scrollbar, when the list is longer than the window
    if (total > L.rows && g.ready && !(tab == TabKinds && speakers.empty()))
    {
        FillBox(dc, L.scroll, RGB(30, 31, 40));
        const RECT th = ScrollThumb(L, total, top);
        FillBox(dc, th, (hoverZone == ZoneScroll && hoverRow == 1) || g_drag.mode == DragScroll ? cGold : RGB(96, 84, 60));
    }

    // the bottom: what just happened, and the keys
    Line(dc, Px(8), L.footerY - Px(4), rc.right - Px(8), L.footerY - Px(4), RGB(44, 45, 56), 1);
    int helpLines = 0;
    if (!help.empty())
    {
        SelectObject(dc, small);
        std::string hl[2];
        helpLines = FooterHelpLines(dc, help, rc.right - Px(24) - L.x0, hl);
        DrawTextIn(dc, L.x0, L.footerY + Px(2), rc.right - Px(24), cText, hl[0].c_str());
        if (helpLines == 2) DrawTextIn(dc, L.x0, L.footerY + Px(24), rc.right - Px(24), cText, hl[1].c_str());
    }
    else if (status[0]) DrawTextIn(dc, L.x0, L.footerY, rc.right - Px(24), cGold, status);
    SelectObject(dc, small);
    DrawHelp(dc, L.x0, L.footerY + Px(28), L.footerY + Px(50), rc.right - Px(24), tab, cDim, cFaint, helpLines == 2);
    // the corner that sizes the window
    for (int k = 1; k <= 3; ++k)
        Line(dc, rc.right - Px(5) - k * Px(4), rc.bottom - Px(4), rc.right - Px(4), rc.bottom - Px(5) - k * Px(4), hoverZone == ZoneEdge ? cGold : cEdge, 1);

    // our own pointer
    if ((g_open || target) && ptr.x >= 0 && ptr.y >= 0 && ptr.x < rc.right && ptr.y < rc.bottom)
        DrawPointer(dc, ptr, g_drag.mode == DragMove ? ZoneTitle : g_drag.mode == DragSize ? ZoneEdge : hoverZone,
                    g_drag.mode == DragSize ? g_drag.edges : hoverSub);
    SelectObject(dc, oldFont);
    DeleteObject(font);
    DeleteObject(bold);
    DeleteObject(small);
    DeleteObject(smallBold);
    BitBlt(wdc, 0, 0, rc.right, rc.bottom, dc, 0, 0, SRCCOPY);
    SelectObject(dc, oldBmp);
    DeleteObject(bmp);
    DeleteDC(dc);
    if (!target) EndPaint(wnd, &ps);
}
