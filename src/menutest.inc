// Offline checks for build 0.7: conditions as the automatic player and the menu see them, a
// conversation's and a rotation's details, the history of plays, finding, moving and sizing the menu,
// scrolling, and ten thousand conversations. Included by selftest.inc (after autotest.inc); run from
// RunAutoChecks, which has the stand-in world and the stand-in line routines ready.

static bool FirstFailing(const std::vector<CondItem>& items, int* at)
{
    for (size_t i = 0; i < items.size(); ++i)
        if (items[i].mark != 1)
        {
            *at = (int)i;
            return true;
        }
    *at = -1;
    return false;
}

static const CondItem* ItemNamed(const std::vector<CondItem>& items, const std::string& text)
{
    for (const CondItem& it : items)
        if (it.text == text) return &it;
    return nullptr;
}

static const ConvLine* LineNamed(const std::string& text, int kind)
{
    for (const ConvLine& l : g_lines)
        if (l.kind == kind && l.a == text) return &l;
    return nullptr;
}

static double MsSince(const LARGE_INTEGER& t0)
{
    LARGE_INTEGER t1;
    QueryPerformanceCounter(&t1);
    return QpcMs(t1.QuadPart - t0.QuadPart);
}

static void RunMenuChecks()
{
    using namespace autotest;
    // ---- one rule with every kind of condition
    Log("self-test part 3i: conditions, as the automatic player and the menu see them");
    mockline::Reset();
    mock::SetRegions(1, {4});
    Load(Conv("full", "Oongka",
              "\"trigger\":{\"kind\":\"enter_region\",\"regions\":[1102]},\"when\":{\"present\":[\"Kliff\",\"Oongka\"],\"absent\":[\"Damian\"],\"playingAs\":[\"Oongka\"],"
              "\"questsDone\":[1000597],\"questsNotDone\":[1000099],\"missionsDone\":[1000460],\"knowledgeKnown\":[7005],\"inRegions\":[2],\"notInRegions\":[43000],"
              "\"combat\":\"calm\",\"flagsSet\":[\"met\"]}") + "," +
         Conv("plain", "Kliff", "\"trigger\":{\"kind\":\"interval\",\"minMinutes\":5,\"maxMinutes\":5}"));
    Arrive();
    std::vector<Speaker> sp;
    {
        Guard lk(g_lock);
        sp = g_speakers;
    }
    // the same question in several situations: the fast answer (the player's) and the full one (the menu's) must agree
    bool agree = true;
    int scenarios = 0;
    std::string firstItemsDump;
    auto compare = [&](const char* what) {
        Situation s;
        SenseRead(s, sp, ConvNow());
        const Conversation* c = FindConv(g_dir, "full");
        if (!c) return;
        const char* w1 = "";
        const char* w2 = "";
        std::vector<CondItem> items;
        const bool fast = EvalWhen(g_dir, c->rule, s, &w1);
        const bool full = EvalWhen(g_dir, c->rule, s, &w2, &items, &sp);
        int at;
        const bool failing = FirstFailing(items, &at);
        const bool same = fast == full && fast == !failing && !strcmp(w1, w2) && items.size() == 12;
        if (!same)
        {
            Log("  conditions disagree in '%s': fast %d '%s', full %d '%s', %d items", what, fast, w1, full, w2, (int)items.size());
            for (const CondItem& it : items) Log("    %d %s | %s", it.mark, it.text.c_str(), it.value.c_str());
        }
        agree = agree && same;
        ++scenarios;
    };
    compare("as it is");
    {
        Guard lk(g_lock);
        SetFlag("met", true);
    }
    compare("flag on");
    mock::SetQuest(1000099, 2);
    compare("the next quest back in progress");
    mock::Remove(104);
    RefreshSpeakers();
    {
        Guard lk(g_lock);
        sp = g_speakers;
    }
    compare("Damiane gone");
    mock::SetRegions(1, {6});
    compare("somewhere else");
    g_dir.inFight = true;
    compare("in a fight");
    g_dir.inFight = false;
    mock::SetRegions(1, {4});
    compare("everything holds");
    Check(agree && scenarios == 7, "in seven situations the automatic player's quick answer and the menu's full list of conditions agree (same result, same first reason)");
    {
        Situation s;
        SenseRead(s, sp, ConvNow());
        const Conversation* c = FindConv(g_dir, "full");
        const char* why = "";
        std::vector<CondItem> items;
        const bool ok = c && EvalWhen(g_dir, c->rule, s, &why, &items, &sp);
        const CondItem* dawn = ItemNamed(items, "Quest 'Dawn' is done");
        const CondItem* battle = ItemNamed(items, "Quest 'Decisive Battle' is not done");
        const CondItem* dam = ItemNamed(items, "Damiane is not with you");
        const CondItem* kliff = ItemNamed(items, "Kliff is with you");
        const CondItem* as = ItemNamed(items, "You play Oongka");
        const CondItem* where = ItemNamed(items, "You are in Pailune");
        const CondItem* calm = ItemNamed(items, "Only when there is no fight");
        const CondItem* flag = ItemNamed(items, "Flag 'met' is on");
        Check(ok && dawn && dawn->mark == 1 && dawn->value == "yes - done" && battle && battle->value == "yes - in progress" && dam && dam->value == "yes - not in the world" &&
                  kliff && kliff->value == "yes" && as && as->value == "yes" && where && where->value == "yes - in Pailune" && calm && calm->value == "yes - calm" && flag &&
                  flag->value == "yes",
              "every condition is said in plain words with what the game says now: quest names, people, the place, the fight, flags");
        mock::PutBucketEntry(104, 4);
        RefreshSpeakers();
        {
            Guard lk(g_lock);
            sp = g_speakers;
        }
        SenseRead(s, sp, ConvNow());
        items.clear();
        EvalWhen(g_dir, c->rule, s, &why, &items, &sp);
        dam = ItemNamed(items, "Damiane is not with you");
        Check(dam && dam->mark == 2 && dam->value == "no - Damiane is with you" && !strcmp(why, "someone is here who should not be"), "a condition that does not hold gets a cross and says why");
    }

    // ---- the details in the menu
    Log("self-test part 3j: the details of a conversation and of a rotation; finding");
    {
        Guard lk(g_lock);
        g_tab = TabConvs;
        g_cf = ConvFilter();
        g_openIds = {"full"};
        g_selId = "full";
        g_selSub = -1;
        g_anchorSet = true;
    }
    Step(300);
    BuildLive(g_dir, g_now, PlayClockNow(), sp);
    {
        Guard lk(g_lock);
        RebuildConvLines();
        const ConvLine* right = LineNamed("If its moment came now, it would start", LCond);
        const ConvLine* dam = LineNamed("Damiane is not with you", LCond);
        const ConvLine* dawn = LineNamed("Quest 'Dawn' is done", LCond);
        const ConvLine* start = nullptr;
        for (const ConvLine& l : g_lines)
            if (l.kind == LText && l.a.find("When you come into City of Pailune") == 0) start = &l;
        Check(right && right->mark == 2 && right->b == "no - someone is here who should not be", "'Right now' says whether it would start, and the first reason it would not");
        Check(dam && dam->mark == 2 && dawn && dawn->mark == 1 && dawn->b == "yes - done", "each condition shows a tick or a cross and the game's current value, in the menu too");
        Check(start != nullptr, "how it starts is said in plain words, with the place's name");
        int entries = 0;
        for (const ConvLine& l : g_lines) entries += l.kind == LEntry;
        Check(entries == 2, "the other conversation stays a single row");
        // the plain one: its next moment
        const LiveEntry* live = LiveOf("plain");
        Check(live && live->could && live->nextInSec > 0 && live->nextInSec <= 300, "a conversation that starts every so often knows when its next moment comes");
        // for the picture: the cursor on a condition, the pointer over the buttons
        for (size_t i = 0; i < g_lines.size(); ++i)
            if (g_lines[i].kind == LCond && g_lines[i].a == "Damiane is not with you") g_sel = (int)i;
        g_top = 0;
        AnchorSelection();
        SetStatus("Acting as if its moment came: its details and the Now list show what happens");
        g_ptr = POINT{40 + 260, 40 + Px(88) + Px(28) + Px(14)};
    }
    ShotNow(6, Px(kDefaultW), Px(kDefaultH));
    {
        Guard lk(g_lock);
        g_top = 14;
        g_ptr = POINT{40 + 600, 40 + 300};
    }
    ShotNow(13, Px(kDefaultW), Px(kDefaultH));
    // a rotation and its members
    const std::string rotJson =
        ",\"rotations\":[{\"id\":\"r_road\",\"name\":\"Road chatter\",\"enabled\":true,\"trigger\":{\"kind\":\"interval\",\"minMinutes\":5,\"maxMinutes\":5},"
        "\"when\":{\"combat\":\"calm\"},\"chancePercent\":100,\"cooldownMinutes\":3,\"order\":\"shuffle\"}]";
    const char* member = "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_road\"";
    Load(Conv("m1", "controlled", member) + "," + Conv("m2", "controlled", member) + "," +
             Conv("m3", "controlled", (std::string(member) + ",\"when\":{\"flagsSet\":[\"never_set\"]}").c_str()),
         0, rotJson);
    Arrive();
    {
        Guard lk(g_lock);
        g_openIds = {"r_road"};
        g_cf = ConvFilter();
    }
    BuildLive(g_dir, g_now, PlayClockNow(), sp);
    {
        Guard lk(g_lock);
        RebuildConvLines();
        const ConvLine* m1 = LineNamed("m1", LCond);
        const ConvLine* m3 = LineNamed("m3", LCond);
        const ConvLine* order = nullptr;
        for (const ConvLine& l : g_lines)
            if (l.kind == LText && l.a.find("Order: shuffled") == 0) order = &l;
        Check(m1 && m1->mark == 1 && m3 && m3->mark == 2 && m3->b.find("a flag is off") == 0, "a rotation's details list its conversations, each with whether it can take its turn and why not");
        Check(order != nullptr, "and how it picks among them");
        g_sel = 3;
        g_top = 3;
        AnchorSelection();
        g_status[0] = 0;
        g_ptr = POINT{40 + 300, 40 + 400};
    }
    ShotNow(7, Px(kDefaultW), Px(kDefaultH));
    {
        // the smallest window, the pointer on its sizing corner; and a large one, the pointer on the title
        Guard lk(g_lock);
        g_sel = 0;
        g_top = 0;
        AnchorSelection();
        g_ptr = POINT{40 + Px(kMinW) - 4, 40 + Px(kMinH) - 4};
    }
    ShotNow(9, Px(kMinW), Px(kMinH));
    {
        Guard lk(g_lock);
        g_ptr = POINT{40 + 70, 40 + 22};
    }
    ShotNow(10, Px(1500), Px(900));
    {
        Guard lk(g_lock);
        g_openIds.clear();
        g_cf.text = "m";
        g_cf.show = 4;
        g_filterFocus = true;
        g_selId.clear();
        g_anchorSet = true;
        RebuildConvLines();
        g_sel = 1;
        AnchorSelection();
        g_ptr = POINT{40 + Px(470), 40 + Px(64)};
    }
    ShotNow(8, Px(kDefaultW), Px(kDefaultH));
    {
        Guard lk(g_lock);
        g_filterFocus = false;
        g_cf = ConvFilter();
        g_openIds = {"r_road"};
        RebuildConvLines();
        g_cf.show = 4;
        g_openIds.clear();
        RebuildConvLines();
        std::vector<std::string> ids;
        for (const ConvLine& l : g_lines) ids.push_back(l.id);
        Check(ids == std::vector<std::string>({"m1", "m2", "r_road"}), "'Could play now' shows what could start now: the rotation, and the two of its conversations that could take their turn");
        g_cf.show = 0;
        g_cf.trig = TrigRotation;
        RebuildConvLines();
        Check(g_lines.size() == 3, "'Start' picks one kind of start: the three that start when their rotation picks them");
        g_cf.trig = -1;
        g_cf.text = "M";
        RebuildConvLines();
        Check(g_lines.size() == 3, "finding by name ignores upper and lower case");
        g_cf = ConvFilter();
    }

    // ---- the history of plays
    Log("self-test part 3k: the history of plays");
    {
        Guard lk(g_lock);
        g_mem.plays.clear();
        for (int i = 0; i < 25; ++i) NotePlay("busy", "Busy one", "", HowAuto, i % 2 ? PlayPlayed : PlayChance, "");
        for (int i = 0; i < 400; ++i) NotePlay("c_" + std::to_string(i), "Other " + std::to_string(i), "", HowHand, PlayStopped, "stopped by hand");
        int busy = 0;
        for (const PlayRec& p : g_mem.plays) busy += p.id == "busy";
        Check(g_mem.plays.size() == 300 && busy == 0 && g_mem.plays[0].id == "c_399", "the history keeps the newest 300 plays");
        g_mem.plays.clear();
        for (int i = 0; i < 25; ++i) NotePlay("busy", "Busy one", "r_x", i % 2 ? HowAuto : HowTest, i % 2 ? PlayPlayed : PlayRefused, i % 2 ? "" : "the game would not let \"Kliff\" speak");
        Check(g_mem.plays.size() == 20 && g_mem.plays[0].how == HowTest && g_mem.plays[0].result == PlayRefused, "and at most 20 per conversation, newest first");
        Memory back;
        const std::string json = MemoryToJson(g_mem, g_memClock);
        const bool parsed = MemoryFromJson(json, back);
        Check(parsed && back.plays.size() == 20 && back.plays[0].reason == "the game would not let \"Kliff\" speak" && back.plays[0].rotation == "r_x" &&
                  back.plays[0].how == HowTest && back.plays[1].result == PlayPlayed && json.find("\"how\": \"test\", \"result\": \"refused\"") != std::string::npos,
              "the plays are written to the playthrough's memory file and read back the same (how it started, what happened, why)");
        std::vector<PageRow> rows;
        PageRows(TabNow, rows);
        int header = -1, first = -1;
        for (size_t i = 0; i < rows.size(); ++i)
        {
            if (rows[i].kind == RowHeader && rows[i].label.find("Latest plays") == 0 && header < 0) header = (int)i;
            if (rows[i].kind == RowPlay && rows[i].label.find("Busy one") != std::string::npos && first < 0) first = (int)i;
        }
        Check(header >= 0 && first == header + 1 && rows[first].value == "as if its moment came - the game refused" && rows[first].note.find("would not let") != std::string::npos,
              "the Now list has a 'Latest plays' section, newest first: time, conversation, how it started, what happened, why");
        NotePlay("full", "Kliff & Oongka - back in Pailune", "", HowAuto, PlayConditions, "someone is here who should not be");
        NotePlay("plain", "Kliff - on the road", "", HowAuto, PlayPlayed, "");
        NotePlay("m1", "Road remark 1", "r_road", HowAuto, PlayDropped, "the game just talked");
        NotePlay("plain", "Kliff - on the road", "", HowHand, PlayStopped, "stopped by hand");
        NotePlay("m3", "Road remark 3", "r_road", HowTool, PlayMissing, "'Road remark 3' needs Damiane here");
        g_tab = TabNow;
        g_sel = header + 1;
        g_top = std::max(0, header - 6);
        g_ptr = POINT{40 + 500, 40 + 500};
    }
    ShotNow(11, Px(kDefaultW), Px(kDefaultH));
    {
        Guard lk(g_lock);
        g_tab = TabConvs;
        // noted while the playthrough was not recognised: kept when it is
        g_mem = Memory();
        NotePlay("early", "Before the first quest", "", HowHand, PlayPlayed, "");
    }
    MemorySwitch(0x1234);
    {
        Guard lk(g_lock);
        bool kept = false;
        for (const PlayRec& p : g_mem.plays) kept = kept || p.id == "early";
        Check(kept, "what played before the playthrough was recognised joins its history once it is");
        g_mem = Memory();
    }

    // ---- moving and sizing the menu
    Log("self-test part 3l: moving and sizing the menu, scrolling");
    g_scale = 1.0f;
    g_gameRect = RECT{0, 0, 1920, 1080};
    g_drag = Drag();
    {
        Guard lk(g_lock);
        g_place = MenuPlace();
        g_menuRect = RECT{48, 220, 48 + kDefaultW, 220 + kDefaultH};
        g_ptr = POINT{48 + 60, 220 + 20};
        g_tab = TabNow;
        g_sel = g_top = 0;
    }
    UpdateHover();
    Check(g_hoverZone == ZoneTitle, "the pointer on the title bar (beside the list names) is on the part that moves the window");
    OnButton(0, true);
    MovePointerTo(POINT{48 + 60 + 100, 220 + 20 + 50});
    OnButton(0, false);
    {
        Guard lk(g_lock);
        Check(g_menuRect.left == 148 && g_menuRect.top == 270 && g_menuRect.right - g_menuRect.left == kDefaultW && g_place.has && g_place.left == 148 && g_place.top == 270,
              "dragging the title moves the window, and the new place is noted");
        g_ptr = POINT{g_menuRect.right - 3, g_menuRect.bottom - 3};
    }
    UpdateHover();
    Check(g_hoverZone == ZoneEdge && g_hoverSub == (EdgeRight | EdgeBottom), "the bottom-right corner is the part that sizes it");
    OnButton(0, true);
    MovePointerTo(POINT{g_ptr.x - 400, g_ptr.y - 400});
    OnButton(0, false);
    {
        Guard lk(g_lock);
        Check(g_menuRect.right - g_menuRect.left == kMinW && g_menuRect.bottom - g_menuRect.top == kMinH && g_menuRect.left == 148,
              "dragging the corner sizes it, never below the smallest size (720 x 440)");
        g_ptr = POINT{g_menuRect.left + 2, g_menuRect.top + 200};
    }
    UpdateHover();
    OnButton(0, true);
    MovePointerTo(POINT{g_ptr.x - 1000, g_ptr.y});
    OnButton(0, false);
    {
        Guard lk(g_lock);
        Check(g_menuRect.left == 0 && g_menuRect.right == 148 + kMinW, "the left edge sizes it too, and the window stays inside the game");
    }
    const Layout small = LayoutFor(Px(kMinW), Px(kMinH));
    Check(small.tab[TabCount - 1].right <= small.close.left && small.rows >= 6 && small.chip[0].left > small.filter.right && small.footerY > small.listY,
          "at the smallest size every list name, the close button, the filter and at least six rows still fit");
    const RECT before = g_menuRect;
    g_modCtrl = true;
    OnKeyDown(VK_RIGHT, 0);
    g_modShift = true;
    OnKeyDown(VK_DOWN, 0);
    g_modShift = g_modCtrl = false;
    {
        Guard lk(g_lock);
        Check(g_menuRect.left == before.left + 20 && g_menuRect.bottom - g_menuRect.top == (before.bottom - before.top) + 20,
              "Ctrl + arrows move it, Ctrl + Shift + arrows size it");
    }
    SaveSettings();
    const MenuPlace kept = g_place;
    {
        Guard lk(g_lock);
        g_place = MenuPlace();
    }
    LoadSettings();
    {
        Guard lk(g_lock);
        Check(g_place.has && g_place.left == kept.left && g_place.top == kept.top && g_place.width == kept.width && g_place.height == kept.height,
              "the place and size are kept in the plugin's settings file for the next session");
        std::vector<PageRow> rows;
        PageRows(TabSettings, rows);
        int row = -1;
        for (size_t i = 0; i < rows.size(); ++i)
            if (rows[i].label == "This menu's place and size") row = (int)i;
        PageActivate(TabSettings, row, +1);
        Check(row > 0 && !g_place.has, "Enter on 'This menu's place and size' in Settings puts it back to the default");
        g_menuRect = RECT{48, 220, 48 + kDefaultW, 220 + kDefaultH};
    }
    // scrolling a long list
    {
        Guard lk(g_lock);
        for (int i = 0; i < 120; ++i) NotePlay("p" + std::to_string(i), "Play " + std::to_string(i), "", HowAuto, PlayPlayed, "");
        g_tab = TabNow;
        g_sel = g_top = 0;
    }
    const int rows = VisibleRows();
    OnKey(VK_NEXT);
    Check(g_top == rows && g_sel == rows, "Page Down turns a page in a long list");
    OnWheel(120);
    Check(g_top == rows - 3, "the wheel scrolls three rows");
    {
        const Layout L = GetLayout();
        RECT th;
        {
            Guard lk(g_lock);
            th = ScrollThumb(L, RowCount(), g_top);
            g_ptr = POINT{g_menuRect.left + (th.left + th.right) / 2, g_menuRect.top + (th.top + th.bottom) / 2};
        }
        UpdateHover();
        Check(g_hoverZone == ZoneScroll && g_hoverRow == 1, "the scrollbar's thumb is found under the pointer");
        const int top0 = g_top;
        OnButton(0, true);
        MovePointerTo(POINT{g_ptr.x, g_ptr.y + 120});
        OnButton(0, false);
        Check(g_top > top0 + 5, "dragging the thumb scrolls the list");
    }
    {
        Guard lk(g_lock);
        g_mem = Memory();
        g_tab = TabKinds;
        g_sel = g_top = 0;
        g_menuRect = RECT{};
        g_place = MenuPlace();
    }
    g_gameRect = RECT{};

    {
        Guard lk(g_lock);
        g_tab = TabKinds;
        g_kf = "bump";
        g_filterFocus = true;
        g_sel = 1;
        g_top = 0;
        g_ptr = POINT{40 + 300, 40 + Px(88) + Px(14)};
    }
    ShotNow(12, Px(kDefaultW), Px(kDefaultH));
    {
        Guard lk(g_lock);
        g_kf.clear();
        g_filterFocus = false;
        g_tab = TabKinds;
        g_sel = 0;
    }

    // ---- ten thousand conversations
    Log("self-test part 3m: ten thousand conversations and two hundred rotations");
    std::string text = "{\"contract\":2,\"defaults\":{\"autoPlay\":true,\"quietAfterGameTalkSeconds\":10,\"minGapSeconds\":90,\"waitForOpeningSeconds\":20,"
                       "\"combatOverSeconds\":8,\"chanceScalePercent\":100},\"conversations\":[";
    const int kConvs = 10000, kRots = 200;
    for (int i = 0; i < kConvs; ++i)
    {
        char head[200], rest[400];
        sprintf_s(head, "%s{\"id\":\"c_big_%05d\",\"name\":\"Remark %05d about the road ahead\",\"enabled\":true,\"pack\":\"pack_%d\",\"steps\":[", i ? "," : "", i, i,
                  i % 25);
        const int kind = i % 10;
        if (kind < 4) sprintf_s(rest, "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_big_%03d\"", (i / 10) % kRots);
        else if (kind == 4) strcpy_s(rest, "\"trigger\":{\"kind\":\"interval\",\"minMinutes\":5,\"maxMinutes\":15},\"when\":{\"combat\":\"calm\"}");
        else if (kind == 5) sprintf_s(rest, "\"trigger\":{\"kind\":\"enter_region\",\"regions\":[%d]},\"repeat\":{\"mode\":\"once\"}", 2000 + i % 50);
        else if (kind == 6) strcpy_s(rest, "\"trigger\":{\"kind\":\"combat_start\"},\"chancePercent\":0");
        else if (kind == 7) strcpy_s(rest, "\"trigger\":{\"kind\":\"idle\",\"afterMinutes\":10},\"when\":{\"questsDone\":[1000597],\"flagsClear\":[\"hush\"]}");
        else if (kind == 8) sprintf_s(rest, "\"trigger\":{\"kind\":\"knowledge_learned\",\"knowledge\":[%d]}", 9000 + i % 40);
        else strcpy_s(rest, "\"trigger\":{\"kind\":\"manual\"}");
        text += head;
        text += "{\"speaker\":\"Kliff\",\"lineKey\":\"aidialogstringinfo_glance_44842\",\"voice\":\"unique_kliff\",\"text\":\"Hm. Not here, not now, not ever.\","
                "\"pauseBeforeMs\":300,\"durationMs\":1370},"
                "{\"speaker\":\"Oongka\",\"lineKey\":\"fullplatearmortroll_0110_player_00007\",\"voice\":\"unique_oongka\",\"text\":\"Where is he? Speak up.\","
                "\"pauseBeforeMs\":500,\"durationMs\":1736}],";
        text += rest;
        text += "}";
    }
    text += "],\"rotations\":[";
    for (int r = 0; r < kRots; ++r)
    {
        char item[300];
        sprintf_s(item, "%s{\"id\":\"r_big_%03d\",\"name\":\"Rotation %d\",\"enabled\":true,\"trigger\":{\"kind\":\"%s\",\"minMinutes\":8,\"maxMinutes\":15},"
                        "\"when\":{\"combat\":\"calm\"},\"chancePercent\":100,\"cooldownMinutes\":2,\"order\":\"shuffle\"}",
                  r ? "," : "", r, r, r % 2 ? "interval" : "combat_start");
        text += item;
    }
    text += "]}";
    std::vector<Conversation> list, rotations;
    std::vector<Area> areas;
    AutoSettings defaults;
    char why[200];
    double parseMs = 1e9;
    bool parsed = false;
    for (int round = 0; round < 3; ++round)
    {
        LARGE_INTEGER t0;
        QueryPerformanceCounter(&t0);
        parsed = ParseConversations(text, list, why, sizeof(why), &defaults, &areas, &rotations);
        parseMs = std::min(parseMs, MsSince(t0));
    }
    Log("  the file: %.1f MB; reading it took %.0f ms (background thread, only when the file changes)", text.size() / 1048576.0, parseMs);
    Check(parsed && list.size() == (size_t)kConvs && rotations.size() == (size_t)kRots && rotations[7].memberCount == 20,
          "a file with 10,000 conversations and 200 rotations is read in full (the limit is 10,000 of each)");
    Check(parseMs < 1500, "reading it takes well under a second and a half, on the background thread");
    {
        Guard lk(g_lock);
        g_convs = list;
        g_rotations = rotations;
        g_areas.clear();
        g_fileDefaults = defaults;
        g_player = PlayerSettings();
        g_play = Playback();
        g_testFire.clear();
        InterlockedIncrement(&g_convsVersion);
        const int seen = g_outcomeSeq;
        g_dir = Director();
        PlayClockReset();
        g_dir.testDice = true;
        g_dir.outcomeSeen = seen;
    }
    Arrive();
    // rounds of the automatic player with the situation already read, as in the game four times a second
    Situation s;
    SenseRead(s, sp, ConvNow());
    double total = 0, worst = 0;
    const int rounds = 40;
    for (int i = 0; i < rounds; ++i)
    {
        g_clockSkew += 250;
        Situation copy = s;
        LARGE_INTEGER t0;
        QueryPerformanceCounter(&t0);
        DirectorTick(g_dir, copy, PlayClockNow());
        const double ms = MsSince(t0);
        total += ms;
        worst = std::max(worst, ms);
    }
    // a fight starts: 1,000 conversations and 100 rotations have their moment at once
    Situation fight = s;
    fight.fightingRaw = true;
    LARGE_INTEGER tf;
    QueryPerformanceCounter(&tf);
    DirectorTick(g_dir, fight, PlayClockNow());
    const double fightMs = MsSince(tf);
    size_t waiting = g_dir.waiting.size();
    // what the open menu works out for every one of them, and its list
    LARGE_INTEGER tl;
    QueryPerformanceCounter(&tl);
    BuildLive(g_dir, s, ConvNow(), sp);
    const double liveMs = MsSince(tl);
    double listMs;
    int lines;
    {
        Guard lk(g_lock);
        g_tab = TabConvs;
        g_cf = ConvFilter();
        g_cf.show = 4;
        LARGE_INTEGER t0;
        QueryPerformanceCounter(&t0);
        RebuildConvLines();
        listMs = MsSince(t0);
        lines = (int)g_lines.size();
        g_cf = ConvFilter();
    }
    Log("  one round of the automatic player: %.3f ms on average, %.3f ms at most (%d rounds); the round in which a fight starts: %.1f ms (%d waiting after it); "
        "the menu's view of all of them: %.1f ms; its filtered list ('could play now', %d rows): %.2f ms",
        total / rounds, worst, rounds, fightMs, (int)waiting, liveMs, lines, listMs);
    Check(total / rounds < 1.0, "with 10,000 conversations a round of the automatic player takes under 1 ms on average (it runs four times a second, never on the game's thread)");
    Check(fightMs < 100.0, "the round in which a fight sets off a thousand of them at once stays under 100 ms");
    Check(liveMs < 50.0 && listMs < 10.0, "the open menu's view of all of them, and its filtered list, stay cheap");
    {
        Guard lk(g_lock);
        g_convs.clear();
        g_rotations.clear();
        g_live.clear();
        g_liveAt.clear();
        g_lines.clear();
        g_openIds.clear();
        g_tab = TabKinds;
        InterlockedIncrement(&g_convsVersion);
    }
    g_dir = Director();
    PlayClockReset();
    g_dir.testDice = true;
}
