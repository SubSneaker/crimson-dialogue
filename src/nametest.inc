// Offline checks for the name and version players see (0.4.0, CONTRACT.md 6o). Included by selftest.inc; RunNameChecks runs
// in part 1 (no game needed). The folder move and "only one copy runs" are checked by re\selftest.py through the entry points
// at the end, with real files in a folder and real copies of the plugin (and an older build) loaded side by side.

static void RunNameChecks()
{
    Log("self-test: the name and version players see (0.4.0, CONTRACT.md 6o)");
    char loaded[120];
    FormatLoadedLine(loaded, sizeof(loaded));
    Log("%s", loaded);   // as the game's log starts
    char want[120];
    sprintf_s(want, "Crimson Dialogue 0.5.0 loaded in process %lu", GetCurrentProcessId());
    Check(strcmp(loaded, want) == 0 && !strstr(loaded, "test build") && !strstr(loaded, "CDBanter"),
          "the log's first line names the mod and its public version, 'Crimson Dialogue 0.5.0 loaded in process ...' (no 'test build', "
          "no old name)");
    Check(strcmp(kModVersion, "0.5.0") == 0 && strcmp(CrimsonDialogue_Build(), "0.5.0") == 0,
          "the version the web tool reads (state.json 'plugin') and the one other copies read is 0.5.0");
    Check(wcscmp(kLogFile, L"CrimsonDialogue.log") == 0 && wcscmp(kExchangeFolder, L"CrimsonDialogue") == 0 &&
              wcscmp(kOldExchangeFolder, L"CDBanter") == 0,
          "the log is bin64\\CrimsonDialogue.log, the folder shared with the web tool bin64\\CrimsonDialogue (bin64\\CDBanter is only "
          "copied from)");

    // the menu window, made by the same routine as in the game
    const float keepScale = g_scale;
    g_scale = 1.0f;
    HWND w = CreateMenuWindow();
    wchar_t title[64] = {}, cls[64] = {};
    if (w)
    {
        GetWindowTextW(w, title, 64);
        GetClassNameW(w, cls, 64);
    }
    Check(w && wcscmp(title, L"Crimson Dialogue") == 0 && wcscmp(cls, L"CrimsonDialogueMenu") == 0,
          "the menu window is called 'Crimson Dialogue' (its class CrimsonDialogueMenu), not CDBanter");

    // the title drawn at the top of the menu: whole, in gold, before the first tab - at the smallest and the usual size
    for (const int width : {kMinW, kDefaultW})
    {
        if (!w) break;
        SetWindowPos(w, nullptr, 0, 0, width, kDefaultH, SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE);
        RECT rc;
        GetClientRect(w, &rc);
        const Layout L = LayoutFor(rc.right, rc.bottom);
        HDC wdc = GetDC(w);
        HDC dc = CreateCompatibleDC(wdc);
        BITMAPINFO bi{};
        bi.bmiHeader.biSize = sizeof(bi.bmiHeader);
        bi.bmiHeader.biWidth = rc.right;
        bi.bmiHeader.biHeight = -rc.bottom;
        bi.bmiHeader.biPlanes = 1;
        bi.bmiHeader.biBitCount = 32;
        void* bits = nullptr;
        HBITMAP bmp = CreateDIBSection(wdc, &bi, DIB_RGB_COLORS, &bits, nullptr, 0);
        HGDIOBJ old = SelectObject(dc, bmp);
        PaintMenu(w, dc);
        GdiFlush();
        // gold ink (the title's colour, 230 184 96, blended into the bar at its edges) between the gold side strip and frame
        // (left edge, top row) and the first tab
        int left = -1, right = -1;
        const uint32_t* px = (const uint32_t*)bits;
        for (int y = Px(3); bits && y < L.barH - Px(3); ++y)
            for (int x = Px(9); x < L.tab[0].left; ++x)
            {
                const uint32_t c = px[(size_t)y * rc.right + x];
                const int r = (c >> 16) & 0xFF, g = (c >> 8) & 0xFF, b = c & 0xFF;
                if (r > 120 && r > b + 50 && g > b + 20)
                {
                    if (left < 0 || x < left) left = x;
                    if (x > right) right = x;
                }
            }
        SelectObject(dc, old);
        DeleteObject(bmp);
        DeleteDC(dc);
        ReleaseDC(w, wdc);
        const int textW = TextWidthPx(kModName, L.titlePx, true);
        bool natural = true;   // every tab keeps the width its name needs
        for (int i = 0; i < TabCount; ++i)
            natural = natural && L.tab[i].right - L.tab[i].left == TextWidthPx(kTabNames[i], Px(18), false) + Px(24);
        char what[400];
        sprintf_s(what, "menu %d px wide: the title 'Crimson Dialogue' is drawn whole in gold, %d px letters (ink from x %d to %d, the text is %d px), "
                        "then a gap of %d px before the first tab (at %d); every tab keeps its full name, the last ends at %d before the close "
                        "button at %d",
                  rc.right, L.titlePx, left, right, textW, L.tab[0].left - right - 1, L.tab[0].left, L.tab[TabCount - 1].right, L.close.left);
        Check(left >= L.x0 - 2 && left <= L.x0 + Px(4) && right - left + 1 >= textW - Px(4) && L.tab[0].left - right - 1 >= Px(10) &&
                  natural && L.tab[TabCount - 1].right <= L.close.left,
              what);
    }
    if (w) DestroyWindow(w);
    g_scale = keepScale;
}

// ---- used by re/selftest.py -----------------------------------------------------------------------------------------------

// The start-up folder step (MoveOldExchangeFolder, as MainThread runs it) on a stand-in game program folder; returns how many
// files were copied. The log (the self-test's) gets the same line the game's log gets.
extern "C" __declspec(dllexport) int CDBanter_FolderMoveTest(const wchar_t* programDir)
{
    std::wstring dir = programDir ? programDir : L"";
    if (!dir.empty() && dir.back() != L'\\') dir += L'\\';
    FolderMove mv;
    MoveOldExchangeFolder(dir, &mv);
    return (int)mv.copied.size();
}

// What DllMain does in the game before anything else: 1 = this copy runs, 0 = another copy of this build already claimed
// this process, so this one stays off.
extern "C" __declspec(dllexport) int CDBanter_OneCopyTestClaim()
{
    return ClaimOnlyCopy() ? 1 : 0;
}

// What MainThread does as it starts and again before it goes to work: 1 = an older build (before 0.4.0) runs beside it, so
// this copy stays off; `out` gets the words its log gets.
extern "C" __declspec(dllexport) int CDBanter_OneCopyTestLook(char* out, int n)
{
    std::string said;
    const bool off = OlderCopyRuns(said);
    if (out && n > 0) strncpy_s(out, n, said.c_str(), _TRUNCATE);
    return off ? 1 : 0;
}
