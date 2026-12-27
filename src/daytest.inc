// Offline checks for time of day and weather (plugin 0.7.1 / 0.7.2). Included by selftest.inc; run from RunAutoChecks
// (after RunFixChecks), with the stand-in world. The stand-ins (mock::field, mock::dayRecord, ...) are laid out the way
// the game's code reads them (re\inv\weather\FINDINGS.md); the addresses the plugin found in the real program file are
// pointed at them for these checks only.

namespace daytest
{
    static void Point()                          // the reader looks at the stand-ins
    {
        g_sense.dayRecord = (uintptr_t)mock::dayRecord;
        g_sense.msBase = (uintptr_t)&mock::msBase;
        g_sense.msMicro = (uintptr_t)&mock::msMicro;
        g_sense.dayOffset = (uintptr_t)&mock::dayOffset;
        g_sense.fieldTableGlobal = (uintptr_t)&mock::fieldTableGlobal;
        mockline::holderA[g_sense.rootFieldOff / 8] = (uint64_t)mock::fieldHolder;
    }

    static Situation Read()
    {
        std::vector<Speaker> sp;
        {
            Guard lk(g_lock);
            sp = g_speakers;
        }
        Situation s;
        SenseRead(s, sp, ConvNow());
        return s;
    }

    static void Weather(uint32_t bits) { *(uint32_t*)(mock::field + g_sense.weatherOff) = bits; }

    // the game's clock at hh:mm (day 3), the millisecond counter at the moment it was stored
    static void At(uint32_t h, uint32_t m, uint32_t s = 0)
    {
        mock::SetClock(3, h, m, s, 1000);
        mock::msBase = 1000;
        mock::msMicro = 0;
        mock::dayOffset = 0;
    }

    // did the automatic player note this for that conversation (any of its recent decisions)?
    static bool Decided(const char* id, const char* part)
    {
        for (const Decision& d : g_dir.recent)
            if (d.id == id && d.what.find(part) != std::string::npos) return true;
        return false;
    }

    static bool HasLine(const char* text, int kind, const char* value = nullptr, int mark = -1)
    {
        for (const ConvLine& l : g_lines)
            if (l.kind == kind && l.a == text && (!value || l.b == value) && (mark < 0 || l.mark == mark)) return true;
        return false;
    }
}

static void RunDayChecks()
{
    using namespace autotest;
    using namespace daytest;
    Log("self-test part 3q: time of day and weather - the reader, against stand-ins laid out as the game's code reads them");
    const bool ready = g_sense.daytime && g_sense.weather && g_sense.weatherOff && g_sense.fieldIndexOff && g_sense.rootFieldOff && g_sense.vtField &&
                       g_sense.vtFieldTable;
    Check(ready, "time of day and weather are pinned down in the real program file (patterns, class names, the field's own answer)");
    if (!ready) return;
    mock::Build();
    Point();
    Situation s = Read();
    Check(s.hasTime && s.timeMin == 14 * 60 && s.gameDay == 3 && !s.timeStill && !s.timeFixed && s.hasWeather && s.weatherBits == 0x30,
          "reads the game's clock (day 3, 14:00) and the weather bits (dry, clouds) from the current field");
    mock::msBase = 1000 + 60000;
    s = Read();
    Check(s.timeMin == 14 * 60 + 12, "the clock runs from the stored time by the game's millisecond counter x its speed (1 real minute = 12 game minutes)");
    mock::msBase = 1000;
    mock::msMicro = 60000000;
    const int viaMicro = Read().timeMin;
    mock::msMicro = 0;
    mock::dayOffset = 60000;
    const int viaOffset = Read().timeMin;
    mock::dayOffset = 0;
    Check(viaMicro == 14 * 60 + 12 && viaOffset == 14 * 60 + 12, "the counter's microsecond part and the game's time offset count as well");
    At(20, 0);
    mock::msBase = 1000 + 300000;
    const int at21 = Read().timeMin;
    mock::msBase = 1000 + 600000;
    const int at23 = Read().timeMin;
    Check(at21 == 21 * 60 && at23 == 23 * 60, "5 real minutes: 20:00 -> 21:00 in the day, then 21:00 -> 23:00: the night runs twice as fast, as in the game's own conversion");
    At(23, 0);
    mock::msBase = 1000 + 300000;
    s = Read();
    Check(s.timeMin == 60 && s.gameDay == 4, "past midnight: 23:00 + 5 real minutes = 01:00 of the next day");
    mock::field[g_sense.stillOff] = 1;
    s = Read();
    Check(s.hasTime && s.timeMin == 23 * 60 && s.timeStill, "when the field's clock stands still, the stored time is the time");
    mock::field[g_sense.stillOff] = 0;
    *(uint16_t*)(mock::field + g_sense.fieldIndexOff) = 2;
    s = Read();
    Check(s.hasTime && s.timeMin == 6 * 60 + 30 && s.timeFixed, "a field with its own fixed time of day (field table) has that time");
    *(uint16_t*)(mock::field + g_sense.fieldIndexOff) = 0;
    {
        // ---- "not known right now"
        mock::msBase = 0;
        const bool noCounter = !Read().hasTime;
        mock::msBase = 1000;
        Weather(0);
        const bool noWeather0 = !Read().hasWeather;
        Weather(0x80);
        const bool noWeatherOdd = !Read().hasWeather;
        Weather(0x30);
        *(uint64_t*)mock::field = g.vtAiComp;
        s = Read();
        const bool otherClass = !s.hasTime && !s.hasWeather;
        *(uint64_t*)mock::field = g_sense.vtField;
        mock::fieldHolder[0] = 0;
        s = Read();
        const bool noField = !s.hasTime && !s.hasWeather && s.inWorld;
        mock::fieldHolder[0] = (uint64_t)mock::field;
        *(uint16_t*)(mock::field + g_sense.fieldIndexOff) = 1;
        mock::fieldTable[0] = g.vtAiComp;
        const bool badTable = !Read().hasTime;
        mock::fieldTable[0] = g_sense.vtFieldTable;
        *(uint16_t*)(mock::field + g_sense.fieldIndexOff) = 0;
        mock::worldSlot = 0;
        s = Read();
        const bool notInWorld = !s.hasTime && !s.hasWeather;
        mock::worldSlot = (uint64_t)mock::world;
        Check(noCounter && noWeather0 && noWeatherOdd && otherClass && noField && badTable && notInWorld,
              "'not known right now' instead of a guess: no counter yet, weather not worked out (0) or odd, a field of another class, no field, "
              "an unreadable field table, not in the world");
        Check(Read().hasTime, "and known again once it can be read");
    }
    {
        // ---- the game's time count, both ways, and its day
        bool same = true;
        for (int m = 0; m < 1440; ++m)
        {
            GameClock c{};
            c.day = 5;
            c.hour = m / 60;
            c.minute = m % 60;
            c.second = 17;
            GameClock back{};
            CountToClock(ClockToCount(c), back);
            same = same && back.day == 5 && back.hour == c.hour && back.minute == c.minute && back.second == 17;
        }
        GameClock a{}, b{}, d{};
        a.hour = 3;
        b.hour = 21;
        d.day = 1;
        d.hour = 3;
        const uint64_t day = ClockToCount(b) - ClockToCount(a), night = ClockToCount(d) - ClockToCount(b);
        Check(same && day == 64800000 && night == 10800000, "every minute of the day converts to the game's time count and back; 03:00-21:00 counts 18 h, the night 3 h");
    }
    {
        // ---- what reading costs: the field, its weather, its clock; a few small reads
        LARGE_INTEGER f, t0, t1;
        QueryPerformanceFrequency(&f);
        const LONG q0 = rsnap::queries;
        QueryPerformanceCounter(&t0);
        const int n = 20000;
        for (int i = 0; i < n; ++i)
        {
            if (i % 4 == 0) ForgetRegions();                  // as in the game: a new pass four times a second
            Situation x;
            ReadDayAndWeather(x);
        }
        QueryPerformanceCounter(&t1);
        const double us = (t1.QuadPart - t0.QuadPart) * 1.0e6 / f.QuadPart / n;
        Log("  reading the time of day and the weather: %.2f microseconds per reading (%d readings, a new pass every 4; %ld questions to Windows)", us, n,
            rsnap::queries - q0);
        Check(us < 25.0, "reading the time of day and the weather costs a few microseconds per reading (measured, see the line above)");
    }

    Log("self-test part 3r: time of day and weather in rules");
    {
        std::vector<Conversation> list;
        char why[200];
        const bool ok = ParseConversations(
            "{\"contract\":2,\"conversations\":["
            "{\"id\":\"a\",\"name\":\"A\",\"steps\":[],\"trigger\":{\"kind\":\"weather_change\",\"weather\":[\"rainy\",\"storm\"]},"
            "\"when\":{\"timeBetween\":{\"from\":\"19:00\",\"to\":\"05:00\"},\"dayPhaseIs\":[\"dusk\",\"night\"],\"weatherIs\":[\"rainy\",\"Storm\"],\"weatherIsNot\":[\"sunny\"]}},"
            "{\"id\":\"b\",\"name\":\"B\",\"steps\":[],\"trigger\":{\"kind\":\"day_phase\",\"phases\":[\"dawn\"]},"
            "\"when\":{\"timeBetween\":{\"from\":\"25:00\",\"to\":\"5\"},\"weatherIs\":[\"sandstorm\"],\"weatherIsNot\":[\"sandstorm\"]}},"
            "{\"id\":\"c\",\"name\":\"C\",\"steps\":[],\"trigger\":{\"kind\":\"day_phase\"},\"when\":{\"timeBetween\":{\"from\":\"18:30\",\"to\":\"24:00\"}}}]}",
            list, why, sizeof(why));
        Check(ok && list.size() == 3, "reads rules with time of day and weather");
        if (ok && list.size() == 3)
        {
            const Rule& a = list[0].rule;
            const Rule& b = list[1].rule;
            const Rule& c = list[2].rule;
            Check(a.trig == TrigWeather && a.trigWeather == 0x41 && a.hasTimeWindow && !a.timeBad && a.timeFrom == 19 * 60 && a.timeTo == 5 * 60 &&
                      a.phaseIs == 0xC && a.weatherIs == 0x41 && a.weatherIsNot == 0x20,
                  "every part arrives: start on rain or storm; between 19:00 and 05:00; dusk or night; weather rain or storm (any case), not dry");
            Check(b.trig == TrigDayPhase && b.trigPhases == 1 && b.timeBad && b.weatherIs == kUnknownKind && b.weatherIsNot == kUnknownKind,
                  "times that are not understood are marked as such; a weather name the game does not have is kept as one that never matches");
            Check(c.trig == TrigDayPhase && c.trigPhases == 0 && c.timeFrom == 18 * 60 + 30 && c.timeTo == 1440 && !c.timeBad, "'24:00' is the end of the day");
        }
    }
    mock::Build();
    Point();
    mockline::Reset();
    Load(Conv("cond", "controlled",
              "\"trigger\":{\"kind\":\"manual\"},\"when\":{\"timeBetween\":{\"from\":\"19:00\",\"to\":\"05:00\"},\"dayPhaseIs\":[\"night\"],"
              "\"weatherIs\":[\"rainy\",\"storm\"],\"weatherIsNot\":[\"snowy\"]}") + "," +
         Conv("wrap", "controlled", "\"trigger\":{\"kind\":\"manual\"},\"when\":{\"timeBetween\":{\"from\":\"19:00\",\"to\":\"05:00\"}}") + "," +
         Conv("allday", "controlled", "\"trigger\":{\"kind\":\"manual\"},\"when\":{\"timeBetween\":{\"from\":\"07:00\",\"to\":\"07:00\"}}") + "," +
         Conv("bad", "controlled", "\"trigger\":{\"kind\":\"manual\"},\"when\":{\"timeBetween\":{\"from\":\"nine\",\"to\":\"10:00\"}}"));
    Arrive();
    {
        auto holds = [&](const char* id, const char** why) {
            const Conversation* c = FindConv(g_dir, id);
            const Situation x = Read();
            return c && EvalWhen(g_dir, c->rule, x, why);
        };
        const char* why = "";
        bool okWrap = true;
        const int yes[] = {19 * 60, 22 * 60 + 14, 0, 4 * 60 + 59}, no[] = {5 * 60, 14 * 60 + 2, 18 * 60 + 59};
        for (int m : yes)
        {
            At(m / 60, m % 60);
            okWrap = okWrap && holds("wrap", &why);
        }
        for (int m : no)
        {
            At(m / 60, m % 60);
            okWrap = okWrap && !holds("wrap", &why) && !strcmp(why, "it is another time of day");
        }
        Check(okWrap, "a window from 19:00 to 05:00 goes on past midnight: 19:00, 22:14, 00:00 and 04:59 are inside; 05:00, 14:02 and 18:59 are not");
        At(3, 0);
        const bool all1 = holds("allday", &why);
        At(15, 0);
        Check(all1 && holds("allday", &why), "the same time twice means the whole day (as in the game's own time condition)");
        Check(!holds("bad", &why) && !strcmp(why, "its time of day is not understood"), "a window whose times are not understood never holds, and says so");
        // the full rule: night, rain -> holds; the menu's list and the quick answer agree
        At(22, 14);
        Weather(0x11);                                        // rain, clouds
        Steps(7, 1000);                                       // the weather that counts holds for 5 seconds first
        std::vector<Speaker> sp;
        {
            Guard lk(g_lock);
            sp = g_speakers;
        }
        const Conversation* c = FindConv(g_dir, "cond");
        Situation x = Read();
        std::vector<CondItem> items;
        const char* w1 = "";
        const char* w2 = "";
        const bool fast = c && EvalWhen(g_dir, c->rule, x, &w1);
        const bool full = c && EvalWhen(g_dir, c->rule, x, &w2, &items, &sp);
        const CondItem* t = ItemNamed(items, "Time is between 19:00 and 05:00");
        const CondItem* p = ItemNamed(items, "It is night");
        const CondItem* wi = ItemNamed(items, "Weather is rain or storm");
        const CondItem* wn = ItemNamed(items, "Weather is not snow");
        Check(fast && full && t && t->mark == 1 && t->value == "yes - 22:14" && p && p->value == "yes - night, 22:14" && wi && wi->value == "yes - rain, clouds" && wn &&
                  wn->value == "yes - rain, clouds",
              "each condition is said in plain words with the game's value now: 'Time is between 19:00 and 05:00 - yes, 22:14', 'Weather is rain or storm - yes, rain, clouds'");
        At(14, 2);
        Weather(0x30);
        Steps(7, 1000);
        x = Read();
        items.clear();
        const bool fast2 = EvalWhen(g_dir, c->rule, x, &w1);
        EvalWhen(g_dir, c->rule, x, &w2, &items, &sp);
        t = ItemNamed(items, "Time is between 19:00 and 05:00");
        p = ItemNamed(items, "It is night");
        wi = ItemNamed(items, "Weather is rain or storm");
        Check(!fast2 && !strcmp(w1, w2) && !strcmp(w1, "it is another time of day") && t && t->mark == 2 && t->value == "no - 14:02" && p && p->value == "no - day, 14:02" &&
                  wi && wi->mark == 2 && wi->value == "no - dry, clouds",
              "and with a cross when it does not hold: 'no - 14:02', 'no - day, 14:02', 'Weather is rain or storm - no, dry, clouds'; the first reason is the same in both");
        // not known right now: the condition is not met, it is said so
        mock::msBase = 0;
        Weather(0);
        Steps(2, 300);
        x = Read();
        items.clear();
        const bool fast3 = EvalWhen(g_dir, c->rule, x, &w1);
        EvalWhen(g_dir, c->rule, x, &w2, &items, &sp);
        t = ItemNamed(items, "Time is between 19:00 and 05:00");
        wi = ItemNamed(items, "Weather is rain or storm");
        Check(!fast3 && !strcmp(w1, "the time of day is not known right now") && t && t->mark == 3 && t->value == "not known right now" && wi && wi->mark == 3,
              "when the time or the weather cannot be read right now, its conditions are simply not met, and the menu says 'not known right now'");
        mock::msBase = 1000;
        Weather(0x30);
        Steps(2, 300);
        // the phases: dawn 04:00, day 07:00, dusk 18:00, night 21:00
        const int marks[][2] = {{3 * 60 + 59, 3}, {4 * 60, 0}, {6 * 60 + 59, 0}, {7 * 60, 1}, {17 * 60 + 59, 1}, {18 * 60, 2}, {20 * 60 + 59, 2}, {21 * 60, 3}, {0, 3}};
        bool phases = true;
        for (const auto& m : marks) phases = phases && DayPhaseOf(m[0]) == m[1];
        Check(phases, "the parts of the day: dawn from 04:00, day from 07:00, dusk from 18:00, night from 21:00 (the game's own night) to 04:00");
    }

    Log("self-test part 3s: starting on a weather change or a part of the day");
    mock::Build();
    Point();
    mockline::Reset();
    Load(Conv("w_rain", "controlled", "\"trigger\":{\"kind\":\"weather_change\",\"weather\":[\"rainy\",\"storm\"]}") + "," +
         Conv("w_snow", "controlled", "\"trigger\":{\"kind\":\"weather_change\",\"weather\":[\"snowy\"]}") + "," +
         Conv("w_any", "controlled", "\"trigger\":{\"kind\":\"weather_change\"},\"priority\":-1"));
    Arrive();
    Check(g_dir.weatherKnown && g_dir.weather == 0x30 && g_dir.recent.empty(), "on arrival the weather is taken stock of; what is so already starts nothing");
    Weather(0x11);                                            // rain begins
    Steps(3, 1000);
    const bool notYet = !Decided("w_rain", "its moment came") && !Decided("w_any", "its moment came");
    Steps(3, 1000);
    Check(notYet && Decided("w_rain", "its moment came") && Decided("w_any", "its moment came") && !Decided("w_snow", "its moment came"),
          "rain that has held for 5 seconds starts 'when the weather turns to rain' and 'when the weather changes'; not 'turns to snow', and not before 5 seconds");
    Steps(2, 300);
    Finish();
    Steps(3, 1000);
    Finish();
    Check(Said("w_rain") == 1 && Said("w_any") == 1, "both play, one after the other");
    // a kind that flickers at its threshold starts nothing new
    Weather(0x30);
    Steps(2, 1000);
    Weather(0x11);
    Steps(8, 1000);
    Check(Said("w_rain") == 1 && g_dir.weather == 0x11, "rain that stops for 2 seconds and comes back is the same rain: nothing starts again");
    // weather not known for a while, then known with something new: taken stock of, not news
    Weather(0);
    Steps(3, 1000);
    const bool unknown = !g_dir.weatherKnown;
    Weather(0x13);                                            // snow
    Steps(8, 1000);
    Check(unknown && !Decided("w_snow", "its moment came") && g_dir.weather == 0x13, "after a spell of 'not known' the weather is taken stock of again; that is not a change");
    {
        // ---- the parts of the day
        mock::Build();
        Point();
        mockline::Reset();
        Load(Conv("p_dusk", "controlled", "\"trigger\":{\"kind\":\"day_phase\",\"phases\":[\"dusk\"]}") + "," +
             Conv("p_night", "controlled", "\"trigger\":{\"kind\":\"day_phase\",\"phases\":[\"night\"]}") + "," +
             Conv("p_any", "controlled", "\"trigger\":{\"kind\":\"day_phase\"},\"priority\":-1"));
        At(17, 59);
        Arrive();
        const bool stock = g_dir.phase == 1 && !Decided("p_dusk", "moment");
        uint8_t* mgr = (uint8_t*)mockline::manager;
        *(uint64_t*)(mgr + layout::kMgrFloor) = 0x235;      // the game is talking when dusk begins
        mock::msBase = 1000 + 5000;                           // 5 real seconds = 1 game minute: 18:00
        Steps(2, 300);
        bool waits = false;
        for (const Waiting& w : g_dir.waiting) waits = waits || (w.id == "p_dusk" && !strcmp(w.blockedBy, "a scripted talk"));
        Check(stock && Decided("p_dusk", "its moment came") && Decided("p_any", "its moment came") && !Decided("p_night", "moment") && waits && Said("p_dusk") == 0,
              "when dusk begins (18:00 on the game's clock) 'when dusk begins' and 'when a part of the day begins' start; 'night' does not; "
              "the quiet-moment rule holds them back while the game talks");
        *(uint64_t*)(mgr + layout::kMgrFloor) = 0;
        Steps(12, 1000);
        Finish();
        Check(Said("p_dusk") == 1, "and once the game has been quiet long enough, it plays");
        // the clock jumps (sleeping, a new day loaded while in the world): the part entered counts
        At(22, 30);
        Steps(2, 300);
        Check(Decided("p_night", "its moment came"), "a jump of the clock from dusk into the night starts 'when night begins'");
        // not known across a boundary: taken stock of
        Finish();
        Steps(20, 1000);
        Finish();
        mockline::Reset();
        mock::msBase = 0;
        Steps(2, 300);
        At(4, 10);
        Steps(2, 300);
        Check(g_dir.phase == 0 && !Decided("p_any", "dawn") && mockline::shown.empty() && g_dir.waiting.empty(),
              "when the clock comes back after a spell of 'not known', the part of the day is taken stock of: no start");
    }
    {
        // ---- a rotation that starts at dusk; its members take turns by their own weather conditions
        mock::Build();
        Point();
        mockline::Reset();
        const std::string rot = ",\"rotations\":[{\"id\":\"r_dusk\",\"name\":\"Dusk talk\",\"enabled\":true,\"trigger\":{\"kind\":\"day_phase\",\"phases\":[\"dusk\"]},"
                                "\"when\":{\"weatherIsNot\":[\"snowy\"]},\"chancePercent\":100,\"order\":\"in_order\"}]";
        Load(Conv("m_rain", "controlled", "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_dusk\",\"when\":{\"weatherIs\":[\"rainy\"]}") + "," +
                 Conv("m_dry", "controlled", "\"trigger\":{\"kind\":\"rotation\"},\"rotation\":\"r_dusk\",\"when\":{\"weatherIs\":[\"sunny\"]}"),
             0, rot);
        At(17, 59);
        Arrive();
        mock::msBase = 1000 + 5000;
        Steps(14, 1000);
        Finish();
        Check(Said("m_dry") == 1 && Said("m_rain") == 0, "a rotation starts at dusk too, and picks the member whose weather condition holds (dry: the dry remark)");
    }

    Log("self-test part 3t: time of day and weather in the menu, the Now list, the web tool's files");
    mock::Build();
    Point();
    mockline::Reset();
    Load(Conv("menu", "controlled",
              "\"trigger\":{\"kind\":\"day_phase\",\"phases\":[\"dusk\",\"night\"]},\"when\":{\"timeBetween\":{\"from\":\"19:00\",\"to\":\"05:00\"},"
              "\"dayPhaseIs\":[\"night\"],\"weatherIs\":[\"rainy\",\"storm\"],\"weatherIsNot\":[\"snowy\"]}") + "," +
         Conv("rainy", "controlled", "\"trigger\":{\"kind\":\"weather_change\",\"weather\":[\"rainy\",\"storm\"]}"));
    At(22, 14);
    Weather(0x30);
    Arrive();
    std::vector<Speaker> sp;
    {
        Guard lk(g_lock);
        sp = g_speakers;
        g_tab = TabConvs;
        g_cf = ConvFilter();
        g_openIds = {"menu"};
        g_selId = "menu";
        g_selSub = -1;
        g_anchorSet = true;
    }
    Step(300);
    BuildLive(g_dir, g_now, ConvNow(), sp);
    {
        Guard lk(g_lock);
        RebuildConvLines();
        bool start = false;
        for (const ConvLine& l : g_lines)
            start = start || (l.kind == LText && l.a == "When dusk or night begins (on the game's clock: dusk 18:00, night 21:00)");
        Check(start, "how it starts, in plain words: 'When dusk or night begins (on the game's clock: dusk 18:00, night 21:00)'");
        Check(HasLine("Time is between 19:00 and 05:00", LCond, "yes - 22:14", 1) && HasLine("It is night", LCond, "yes - night, 22:14", 1) &&
                  HasLine("Weather is rain or storm", LCond, "no - dry, clouds", 2) && HasLine("Weather is not snow", LCond, "yes - dry, clouds", 1),
              "the details list each new condition with its tick or cross and the game's value now");
        for (size_t i = 0; i < g_lines.size(); ++i)
            if (g_lines[i].kind == LCond && g_lines[i].a == "Weather is rain or storm") g_sel = (int)i;
        g_top = 0;
        AnchorSelection();
        g_ptr = POINT{40 + 300, 40 + 500};
        g_status[0] = 0;
    }
    ShotNow(14, Px(kDefaultW), Px(kDefaultH));
    {
        Guard lk(g_lock);
        std::vector<int> kinds;
        TriggerKindsInUse(kinds);
        Check(std::find(kinds.begin(), kinds.end(), (int)TrigWeather) != kinds.end() && std::find(kinds.begin(), kinds.end(), (int)TrigDayPhase) != kinds.end(),
              "the 'Start:' filter offers the new kinds of start");
        g_cf.trig = TrigWeather;
        g_openIds.clear();
        RebuildConvLines();
        int entries = 0;
        for (const ConvLine& l : g_lines) entries += l.kind == LEntry;
        Check(entries == 1 && StartChipText() == "Start: when the weather changes", "and filtering by 'when the weather changes' shows only that conversation");
        g_cf = ConvFilter();
        std::vector<PageRow> rows;
        PageRows(TabNow, rows);
        bool timeRow = false, weatherRow = false;
        for (const PageRow& r : rows)
        {
            timeRow = timeRow || (r.label == "Time of day" && r.value == "22:14, night");
            weatherRow = weatherRow || (r.label == "Weather" && r.value.find("dry, clouds") == 0);
        }
        Check(timeRow && weatherRow, "the Now list shows the time of day and the weather: '22:14, night', 'dry, clouds'");
    }
    {
        std::vector<std::string> words;
        SenseSupports(words);
        auto has = [&](const char* w) { return std::find(words.begin(), words.end(), w) != words.end(); };
        Check(has("when:timeBetween") && has("when:dayPhaseIs") && has("when:weatherIs") && has("when:weatherIsNot") && has("trigger:weather_change") &&
                  has("trigger:day_phase"),
              "the web tool is told the new words it can use");
        WriteState();
        std::string text;
        ReadFileAll(BridgePath(L"state.json"), text);
        Check(text.find("\"time\":{\"text\":\"22:14\",\"minutes\":1334,\"phase\":\"night\",\"day\":3,\"standsStill\":false,\"fixedHere\":false}") != std::string::npos &&
                  text.find("\"weather\":{\"kinds\":[\"cloudy\",\"sunny\"],\"changing\":false,\"forSeconds\":") != std::string::npos,
              "state.json's 'now' has the time of day and the weather (kinds by the game's own names)");
        Weather(0);
        mock::msBase = 0;
        Steps(2, 300);
        WriteState();
        ReadFileAll(BridgePath(L"state.json"), text);
        Check(text.find("\"time\":null") != std::string::npos && text.find("\"weather\":null") != std::string::npos, "and null when they are not known right now");
    }
    DeleteFileW(BridgePath(L"state.json").c_str());
    mockline::holderA[g_sense.rootFieldOff / 8] = 0;
    mockline::Reset();
}
