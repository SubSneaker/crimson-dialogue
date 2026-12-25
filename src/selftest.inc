// Offline checks used while developing. Included by ui.inc; run with re/selftest.py.
//
// Part 1 maps the real game program file into this process (nothing in it runs) and runs the
//        same lookups the plugin does in game.
// Part 2 builds a small stand-in for the game's character list in our own memory, laid out the
//        way the game code reads it, and checks that the plugin finds the right speakers, names
//        them, and sends the right request.
// Part 3 drives the menu's logic directly (keys, pointer movement, clicks, wheel).
// Part 4 is a live rehearsal (livetest.inc): stand-in game windows on their own threads that
//        behave the way the game does (window replaced after start, raw mouse input), with the
//        plugin watching their messages exactly as in the game.
// Part 5 draws the menu and saves a picture of it.
//
// Parts 2 to 4 prove the plugin's own logic, not the game's behaviour.
// Returns 1 when everything passes.

namespace mock
{
    // 0 the player's user object, 1 Oongka (being played), 2 Kliff (main character, companion now),
    // 3 a townsperson, 4 Damiane (companion), 5 a camp soldier (same kind number as a companion),
    // 6 an unused slot
    const int kActors = 7;
    alignas(16) static uint64_t ctl[kActors][0x40], grp[kActors][16], nameObj[kActors][4];
    static const char* animSets[kActors] = {"", "player_oongka_player_kliff_lower", "player_kliff_player_kliff_lower", "cd_nhm_upper_cd_nhm_lower",
                                            "player_phw_player_phw_lower", "cd_nhm_upper_cd_nhm_lower", ""};
    alignas(16) static uint64_t world[16], mgr[16], map[64], records[8], worldSlot;
    alignas(16) static uint8_t buckets[4 * 0x100];
    alignas(16) static uint64_t rec[kActors][2];
    alignas(16) static uint64_t actor[kActors][0x80], comps[kActors][0x80], ai[kActors][0x120], owner[kActors][4];
    alignas(16) static uint8_t typeDesc[kActors][0x100];
    // parts the game's subtitle routine reads: status, effect -> sound source, position
    // (the transform part: the region object at +0x38; from 0.7.11 also the position the game measures a line's distance with,
    // +0xB4..+0xFB)
    alignas(16) static uint64_t status[kActors][0x80], effect[kActors][8], sound[kActors][16], transform[kActors][0x24];
    // (0.7.11) the party part: its party handle at +0x18 (bit 41 = in a party); everyone starts in the player's party
    alignas(16) static uint64_t party[kActors][4];
    const uint64_t kMyParty = (1ull << 41) | 0x77;
    // (0.7.13) following you: each character's number (status part +0x30), the companions' owner (mercenary part +0x18 = Kliff's
    // key 102), Kliff's clan part with the accompany list (32-byte items, the number first): Kliff 0, Oongka 5, Damiane 3 - all along
    alignas(16) static uint64_t merc[kActors][8], clan[kActors][0x20];
    alignas(16) static uint8_t accompany[8][32];
    static const uint16_t numbers[kActors] = {0xFFFF, 5, 0, 100, 3, 200, 0xFFFF};
    // (0.7.13) fights: a stand-in virtual table whose entry 0x188 is the game's own role test, and the AI's state object (+0x40)
    alignas(16) static uint64_t roleVt[0x40];
    alignas(16) static uint8_t aiState[kActors][0x50];
    // parts the situation reader uses: fight targets, the region object, story, knowledge
    alignas(16) static uint8_t target[kActors][0x180];
    alignas(16) static uint64_t regionObj[kActors][8];
    alignas(16) static uint8_t regionList[kActors][64 * 12];
    alignas(16) static uint64_t questPart[kActors][4], knowPart[kActors][0x30];
    // the game's tables: regions (index table + records), knowledge (index table, look-up by key, levels)
    const int kRegions = 8, kKnow = 12;
    static const uint16_t regionKeys[kRegions] = {1, 2, 12, 14000, 1102, 43000, 500, 20001};      // continent, Pailune country, state, area, City of Pailune, Pailune Castle, some other place, a forest
    static const uint16_t regionParents[kRegions] = {0xFFFF, 0, 1, 2, 3, 3, 3, 0xFFFF};          // as indexes
    alignas(16) static uint64_t regionMgr[16], regionIndex[kRegions][6], regionRec[kRegions][4], regionGlobal;
    alignas(16) static uint64_t knowMgr[16], knowIndex[kKnow][6], knowInfo[kKnow][2], knowHash[kKnow][2], knowRecs[kKnow], knowGlobal;
    alignas(16) static uint8_t knowBuckets[4 * 0x100], knowLevels[kKnow * 24];
    // the story manager: two look-up tables (quests, missions)
    const int kStory = 24;
    alignas(16) static uint64_t questMgr[0x20], questRecs[kStory], missionRecs[kStory];
    alignas(16) static uint8_t questBuckets[4 * 0x100], missionBuckets[4 * 0x100], questRec[kStory][0x60], missionRec[kStory][0x60];
    static uint32_t questCount = 0, missionCount = 0;
    // pause and loading (hold.inc): the hub's UI holder -> its list of UI managers (one) -> the menu time scale; the loading
    // object; the world clock (a flag and a count of microseconds the game moves on while its world runs, see
    // mockline::Sync); the map's observer object under the field
    alignas(16) static uint64_t uiHolder[0x20], uiSlot;
    alignas(16) static uint8_t uiMgr[0x31400], loadingObj[0x260], mapObj[0x80];
    static uint8_t worldFlag = 1;
    alignas(8) static uint64_t worldMicro = 0;
    static bool worldRuns = true;
    // time of day and weather: the current field, the field table (index 2 has a fixed time), the game's clock record and
    // its millisecond counter (the root's slot for the field is set by the checks that use it, daytest.inc)
    alignas(16) static uint8_t field[0x400], fieldRec[3][0x100], dayRecord[32];
    alignas(16) static uint64_t fieldHolder[2], fieldTable[16], fieldIndex[3][6], fieldTableGlobal, msBase, msMicro, dayOffset;

    // (0.8.1) A stand-in of one of the game's data tables, laid out the way this game build keeps them (g_info, sense.inc; the
    // entry arrays have room for 48-byte entries): the key goes into the entry (Steam build 26949954) or into the record (earlier).
    template <typename K>
    static void SetInfoKey(uint64_t* entries, void* rec, uint32_t i, K key)
    {
        if (g_info.onDemand) *(K*)((uint8_t*)entries + (size_t)i * g_info.entrySize) = key;
        else *(K*)((uint8_t*)rec + g_info.recKey) = key;
    }
    template <typename K>
    static void LayInfoTable(uint64_t* mgr, uintptr_t vt, uint32_t n, uint64_t* entries, void* const* recs, const K* keys)
    {
        mgr[0] = vt;
        *(uint64_t*)((uint8_t*)mgr + g_info.entries) = (uint64_t)entries;
        *(uint32_t*)((uint8_t*)mgr + g_info.count) = n;
        memset(entries, 0, (size_t)n * g_info.entrySize);
        for (uint32_t i = 0; i < n; ++i)
        {
            *(uint64_t*)((uint8_t*)entries + (size_t)i * g_info.entrySize + g_info.entryRec) = (uint64_t)recs[i];
            if (keys) SetInfoKey(entries, recs[i], i, keys[i]);
        }
    }
    // (Steam build 27311695, no class names) the user object reached through the game's own getter: [root] +userOffA -> holder
    // +userOffB -> the user object (g.userGlobal points at rootSlot while the stand-in world is in use)
    alignas(16) static uint64_t userRoot[0x40], userHolder[0x40], userRootSlot;
    // A class table of the game for the stand-ins whose class the plugin does not check by name: the animation set's. In a build
    // without class names (Steam build 27311695) that class is learned while the game runs (from these stand-ins too, ui.inc
    // LearnPackageGroup), so until then the class of a part the plugin never reads stands in (the part in slot +0x1A8).
    static uintptr_t GroupTable() { return g.vtPackageGroup ? g.vtPackageGroup : NoNamePartClass(0x1A8, nullptr); }
    static uintptr_t UserTable() { return g.vtUserActor ? g.vtUserActor : GroupTable(); }
    static const uint8_t kinds[kActors] = {0, 4, 1, 3, 4, 4, 1};
    static const bool hasAi[kActors] = {false, true, true, true, true, true, false};

    static int calls = 0;
    static uint32_t lastType = 0, lastTag = 0xFFFFFFFF;
    static void* lastComp = nullptr;
    static uint64_t lastDelay = 99;
    static DWORD lastThread = 0;

    static bool __fastcall FakeShow(void* comp, uint32_t typeKey, uint32_t tagKey, uint64_t* delay)
    {
        ++calls;
        lastComp = comp;
        lastType = typeKey;
        lastTag = tagKey;
        lastDelay = *delay;
        lastThread = GetCurrentThreadId();
        ++*(uint32_t*)((uint8_t*)comp + layout::kAiQueueCount);
        return true;
    }

    static void SetPos(int i, float x, float y, float z);
    static void SetAttached(int i, float scale, float turn, float ox, float oy, float oz, int16_t psx, int16_t psz);

    // (0.7.13) Kliff's accompany list: who follows him (character numbers)
    static void SetAccompany(std::initializer_list<uint16_t> who)
    {
        memset(accompany, 0, sizeof(accompany));
        uint32_t n = 0;
        for (uint16_t w : who) memcpy(accompany[n++], &w, 2);
        if (!g_sense.accompany) return;
        clan[2][g_sense.acList / 8] = (uint64_t)accompany;
        *(uint32_t*)((uint8_t*)clan[2] + g_sense.acCount) = n;
    }
    static void SetClock(uint32_t day, uint32_t h, uint32_t m, uint32_t s, uint64_t storedAt);

    static void PutBucketEntry(uint32_t key, uint32_t recIndex)
    {
        uint8_t* b = buckets + (key % 4) * layout::kBucketSize;
        uint32_t n;
        memcpy(&n, b, 4);
        memcpy(b + 8 + n * 8, &key, 4);
        memcpy(b + 12 + n * 8, &recIndex, 4);
        ++n;
        memcpy(b, &n, 4);
    }

    static void Build()
    {
        memset(buckets, 0, sizeof(buckets));
        for (int i = 0; i < kActors; ++i)
        {
            const uint32_t key = 100 + i;
            typeDesc[i][1] = kinds[i];
            actor[i][layout::kActorTypeDesc / 8] = (uint64_t)typeDesc[i];
            actor[i][g.offComps / 8] = (uint64_t)comps[i];
            if (animSets[i][0])
            {
                comps[i][layout::kCompCharControl / 8] = (uint64_t)ctl[i];
                ctl[i][0] = g.vtCharControl;
                ctl[i][layout::kCtlPackageGroup / 8] = (uint64_t)grp[i];
                grp[i][0] = GroupTable();
                grp[i][layout::kGroupNameObject / 8] = (uint64_t)nameObj[i];
                nameObj[i][0] = (uint64_t)animSets[i];
                grp[i][layout::kGroupNameText / 8] = (uint64_t)animSets[i];
            }
            actor[i][0] = i == 0 ? UserTable() : GroupTable();   // any class table of the game will do for the others
            actor[i][0x60 / 8] = key;
            comps[i][layout::kCompStatus / 8] = (uint64_t)status[i];
            comps[i][layout::kCompEffect / 8] = (uint64_t)effect[i];
            effect[i][0x18 / 8] = (uint64_t)sound[i];
            comps[i][layout::kCompTransform / 8] = (uint64_t)transform[i];
            comps[i][layout::kCompTarget / 8] = (uint64_t)target[i];
            memset(target[i], 0, sizeof(target[i]));
            memset(status[i], 0, sizeof(status[i]));
            transform[i][0] = g_sense.vtTransformSync;
            transform[i][layout::kSyncRegion / 8] = (uint64_t)regionObj[i];
            memset(regionObj[i], 0xFF, sizeof(regionObj[i]));
            regionObj[i][0x10 / 8] = (uint64_t)regionList[i];
            regionObj[i][0x18 / 8] = 0;
            comps[i][layout::kCompQuest / 8] = (uint64_t)questPart[i];
            questPart[i][0] = g_sense.vtQuestPart;
            questPart[i][layout::kQuestPartMgr / 8] = (uint64_t)questMgr;
            comps[i][layout::kCompKnow / 8] = (uint64_t)knowPart[i];
            knowPart[i][0] = g_sense.vtKnowPart;
            knowPart[i][layout::kKnowArray / 8] = (uint64_t)knowLevels;
            knowPart[i][layout::kKnowInspect / 8] = 0;
            ((uint8_t*)ctl[i])[layout::kCtlPosValid] = 1;
            // in the world by the game's own test (0.7.11), a plain parent block (not riding, not carried)
            ((uint8_t*)actor[i])[layout::kActInWorldA] = 1;
            ((uint8_t*)actor[i])[layout::kActInWorldB] = 1;
            if (g_sense.partySlot)
            {
                comps[i][g_sense.partySlot / 8] = (uint64_t)party[i];
                party[i][0] = g_sense.vtPartyPart;
                party[i][layout::kPartyHandle / 8] = kMyParty;
            }
            SetAttached(i, 1.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0, 0);
            SetPos(i, 100.0f + i, 20.0f, -50.0f);
            if (hasAi[i])
            {
                comps[i][g.offAi / 8] = (uint64_t)ai[i];
                ai[i][0] = g.vtAiComp;
                ai[i][layout::kAiOwner / 8] = (uint64_t)owner[i];
                memset(aiState[i], 0, sizeof(aiState[i]));
                if (g_sense.aiStateObj) ai[i][g_sense.aiStateObj / 8] = (uint64_t)aiState[i];
            }
            ((uint8_t*)actor[i])[0xC8] = 0;                                  // the role byte: no (fights by the in-battle byte)
            ((uint8_t*)actor[i])[0x96] = 0;
            *(uint16_t*)((uint8_t*)status[i] + 0x30) = numbers[i];
            if (g_sense.accompany)
            {
                comps[i][g_sense.acMercSlot / 8] = (uint64_t)merc[i];
                memset(merc[i], 0, sizeof(merc[i]));
                merc[i][0] = g_sense.vtMercPart;
                *(uint32_t*)((uint8_t*)merc[i] + g_sense.acOwner) = 102;   // Kliff
                comps[i][g_sense.acClanSlot / 8] = (uint64_t)clan[i];
                memset(clan[i], 0, sizeof(clan[i]));
                clan[i][0] = g_sense.vtClanPart;
            }
            rec[i][0] = (uint64_t)key << 32;          // key sits at +4
            rec[i][1] = (uint64_t)actor[i];
            records[i] = (uint64_t)rec[i];
            PutBucketEntry(key, i);
        }
        SetAccompany({0, 5, 3});                      // Kliff (the main character) has himself, Oongka and Damiane along
        ((uint8_t*)actor[2])[0x96] = 1;               // the main character looks in his own list
        memset(roleVt, 0, sizeof(roleVt));
        roleVt[layout::kRoleEntry / 8] = g_sense.roleFn;
        actor[0][0xD0 / 8] = (uint64_t)actor[2];      // user +0xD0 -> the main character (Kliff)
        actor[0][0xD8 / 8] = (uint64_t)actor[1];      // user +0xD8 -> the body being steered (Oongka)
        actor[1][0xA0 / 8] = (uint64_t)actor[0];      // and back
        actor[2][0xA0 / 8] = (uint64_t)actor[0];
        if (!g.vtUserActor && g.userGlobal)
        {
            // (no class names) the game's getter finds the user object; laid out the way the route found in the program reads it
            memset(userRoot, 0, sizeof(userRoot));
            memset(userHolder, 0, sizeof(userHolder));
            userRoot[(g.userOffA / 8) & 0x3F] = (uint64_t)userHolder;
            userHolder[(g.userOffB / 8) & 0x3F] = (uint64_t)actor[0];
            userRootSlot = (uint64_t)userRoot;
            g.userGlobal = (uintptr_t)&userRootSlot;
        }
        uint32_t nb = 4, cnt = kActors;
        memcpy((uint8_t*)map + layout::kBucketCount, &nb, 4);
        memcpy((uint8_t*)map + layout::kCount, &cnt, 4);
        map[layout::kBuckets / 8] = (uint64_t)buckets;
        map[layout::kRecords / 8] = (uint64_t)records;
        mgr[layout::kMgrInner / 8] = (uint64_t)map;
        world[g.offManager / 8] = (uint64_t)mgr;
        worldSlot = (uint64_t)world;

        // ---- the region table
        memset(regionMgr, 0, sizeof(regionMgr));
        {
            void* recs[kRegions];
            for (int i = 0; i < kRegions; ++i)
            {
                memset(regionRec[i], 0, sizeof(regionRec[i]));
                recs[i] = regionRec[i];
                *(uint16_t*)((uint8_t*)regionRec[i] + g_info.regionParent) = regionParents[i];
            }
            LayInfoTable<uint16_t>(regionMgr, g_sense.vtRegionMgr, kRegions, &regionIndex[0][0], recs, regionKeys);
        }
        regionGlobal = (uint64_t)regionMgr;
        // ---- the knowledge table: entry i has key 7000 + i
        memset(knowMgr, 0, sizeof(knowMgr));
        memset(knowBuckets, 0, sizeof(knowBuckets));
        memset(knowLevels, 0, sizeof(knowLevels));
        {
            void* recs[kKnow];
            uint32_t keys[kKnow];
            for (int i = 0; i < kKnow; ++i)
            {
                knowInfo[i][0] = knowInfo[i][1] = 0;
                recs[i] = knowInfo[i];
                keys[i] = 7000 + i;
            }
            LayInfoTable<uint32_t>(knowMgr, g_sense.vtKnowMgr, kKnow, &knowIndex[0][0], recs, keys);   // the key in the record (+8) or the entry
        }
        *(uint32_t*)((uint8_t*)knowMgr + g_info.keyMap) = 4;
        *(uint64_t*)((uint8_t*)knowMgr + g_info.keyMap + 0x10) = (uint64_t)knowBuckets;
        *(uint64_t*)((uint8_t*)knowMgr + g_info.keyMap + 0x18) = (uint64_t)knowRecs;
        for (int i = 0; i < kKnow; ++i)
        {
            const uint32_t key = 7000 + i;
            knowHash[i][0] = (uint64_t)key << 32;                    // key at +4
            knowHash[i][1] = (uint64_t)i;                            // index (u16) at +8
            knowRecs[i] = (uint64_t)knowHash[i];
            uint8_t* b = knowBuckets + (key % 4) * 0x100;
            uint32_t n;
            memcpy(&n, b, 4);
            memcpy(b + 8 + n * 8, &key, 4);
            uint32_t idx = i;
            memcpy(b + 12 + n * 8, &idx, 4);
            ++n;
            memcpy(b, &n, 4);
        }
        knowGlobal = (uint64_t)knowMgr;
        // ---- the story manager, empty
        memset(questMgr, 0, sizeof(questMgr));
        memset(questBuckets, 0, sizeof(questBuckets));
        memset(missionBuckets, 0, sizeof(missionBuckets));
        questCount = missionCount = 0;
        questMgr[0] = g_sense.vtQuestMgr;
        // (the story tables where this build keeps them, read from the game's code: g_sense.questTab / missionTab)
        *(uint32_t*)((uint8_t*)questMgr + g_sense.questTab[0]) = 4;
        questMgr[g_sense.questTab[2] / 8] = (uint64_t)questBuckets;
        questMgr[g_sense.questTab[3] / 8] = (uint64_t)questRecs;
        *(uint32_t*)((uint8_t*)questMgr + g_sense.missionTab[0]) = 4;
        questMgr[g_sense.missionTab[2] / 8] = (uint64_t)missionBuckets;
        questMgr[g_sense.missionTab[3] / 8] = (uint64_t)missionRecs;
        // ---- pause and loading: running, in the world
        memset(uiHolder, 0, sizeof(uiHolder));
        uiHolder[layout::kUiList / 8] = (uint64_t)&uiSlot;
        *(uint32_t*)((uint8_t*)uiHolder + layout::kUiList + 8) = 1;
        uiSlot = (uint64_t)uiMgr;
        *(float*)(uiMgr + layout::kUiScale) = 1.0f;
        loadingObj[layout::kLoadStep] = 0x19;
        memset(mapObj, 0, sizeof(mapObj));
        worldFlag = 1;
        worldMicro = 0;
        worldRuns = true;
        // ---- the field: dry and cloudy, the main field (no fixed time); the clock: day 3, 14:00, speed 12
        memset(field, 0, sizeof(field));
        *(uint64_t*)field = g_sense.vtField;
        *(uint64_t*)(field + 0x70) = (uint64_t)mapObj;   // the map's observer object (hold.inc)
        fieldHolder[0] = (uint64_t)field;
        if (g_sense.weatherOff) *(uint32_t*)(field + g_sense.weatherOff) = 0x30;
        if (g_sense.fieldIndexOff) *(uint16_t*)(field + g_sense.fieldIndexOff) = 0;
        memset(fieldTable, 0, sizeof(fieldTable));
        {
            void* recs[3];
            for (int i = 0; i < 3; ++i)
            {
                memset(fieldRec[i], 0, sizeof(fieldRec[i]));
                recs[i] = fieldRec[i];
            }
            LayInfoTable<uint32_t>(fieldTable, g_sense.vtFieldTable, 3, &fieldIndex[0][0], recs, nullptr);
        }
        if (g_sense.fixedFlagOff)
        {
            fieldRec[2][g_sense.fixedFlagOff] = 1;
            GameClock fixedTime{};
            fixedTime.hour = 6;
            fixedTime.minute = 30;
            fixedTime.speed = 12;
            memcpy(fieldRec[2] + g_sense.fixedTimeOff, &fixedTime, sizeof(fixedTime));
        }
        fieldTableGlobal = (uint64_t)fieldTable;
        SetClock(3, 14, 0, 0, 1000);
        msBase = 1000;
        msMicro = 0;
        dayOffset = 0;
    }

    // The game's stored time: day, hh:mm:ss, speed 12, stored when its millisecond counter read `storedAt`.
    static void SetClock(uint32_t day, uint32_t h, uint32_t m, uint32_t s, uint64_t storedAt)
    {
        GameClock c{};
        c.day = day;
        c.hour = h;
        c.minute = m;
        c.second = s;
        c.speed = 12;
        c.storedAt = storedAt;
        memcpy(dayRecord, &c, sizeof(c));
    }

    // Character i's position: in its control part, and (0.7.11) in its transform part as the game measures a line's distance
    // (the same point here; map squares of 1000 m: x 2100.5 = square 2, 100.5).
    static void SetXform(int i, float x, float y, float z)
    {
        uint8_t* t = (uint8_t*)transform[i];
        const int16_t sx = (int16_t)floorf(x / 1000.0f), sz = (int16_t)floorf(z / 1000.0f);
        const float lx = x - sx * 1000.0f, lz = z - sz * 1000.0f;
        memcpy(t + layout::kXfPos, &lx, 4);
        memcpy(t + layout::kXfPos + 4, &y, 4);
        memcpy(t + layout::kXfZ, &lz, 4);
        memcpy(t + layout::kXfSquareX, &sx, 2);
        memcpy(t + layout::kXfSquareZ, &sz, 2);
    }

    static void SetPos(int i, float x, float y, float z)
    {
        float* f = (float*)((uint8_t*)ctl[i] + layout::kCtlPos);
        f[0] = x;
        f[1] = y;
        f[2] = z;
        SetXform(i, x, y, z);
    }

    // The parent block of character i's transform part: plain (scale 1, no turn, no offset) unless it rides or is carried.
    // `turn` is a turn about the vertical axis in radians.
    static void SetAttached(int i, float scale, float turn, float ox, float oy, float oz, int16_t psx, int16_t psz)
    {
        uint8_t* t = (uint8_t*)transform[i];
        const float s3[3] = {scale, scale, scale};
        const float q[4] = {0.0f, turn == 0.0f ? 0.0f : sinf(turn / 2), 0.0f, turn == 0.0f ? 1.0f : cosf(turn / 2)};
        const float o[3] = {ox, oy, oz};
        memcpy(t + layout::kXfScale, s3, 12);
        memcpy(t + layout::kXfRotation, q, 16);
        memcpy(t + layout::kXfOffset, o, 12);
        memcpy(t + layout::kXfParentSquares, &psx, 2);
        memcpy(t + layout::kXfParentSquares + 2, &psz, 2);
    }

    static void SetInWorld(int i, uint8_t a, uint8_t b)
    {
        ((uint8_t*)actor[i])[layout::kActInWorldA] = a;
        ((uint8_t*)actor[i])[layout::kActInWorldB] = b;
    }

    // Puts character i into these regions (indexes into the region table); the narrowest is the "place" word.
    static void SetRegions(int i, const std::vector<uint16_t>& idx)
    {
        uint16_t* words = (uint16_t*)((uint8_t*)regionObj[i] + 0x20);
        words[0] = words[1] = words[2] = words[3] = 0xFFFF;
        memset(regionList[i], 0, sizeof(regionList[i]));
        for (size_t k = 0; k < idx.size(); ++k) memcpy(regionList[i] + k * 12, &idx[k], 2);
        *(uint32_t*)((uint8_t*)regionObj[i] + 0x18) = (uint32_t)idx.size();
        if (!idx.empty()) words[1] = idx.back();
    }

    static void SetStory(uint8_t* buckets, uint64_t* recs, uint8_t (*rec)[0x60], uint32_t* count, uint32_t countOff, uint32_t key, uint8_t state,
                         uint32_t stateOff, uint64_t t0, uint64_t t1)
    {
        uint8_t* b = buckets + (key % 4) * 0x100;
        uint32_t n;
        memcpy(&n, b, 4);
        uint8_t* r = nullptr;
        for (uint32_t j = 0; j < n; ++j)
        {
            uint32_t k, idx;
            memcpy(&k, b + 8 + j * 8, 4);
            memcpy(&idx, b + 12 + j * 8, 4);
            if (k == key) r = rec[idx];
        }
        if (!r)
        {
            const uint32_t idx = (*count)++;
            r = rec[idx];
            memset(r, 0, 0x60);
            memcpy(r + 4, &key, 4);
            recs[idx] = (uint64_t)r;
            memcpy(b + 8 + n * 8, &key, 4);
            memcpy(b + 12 + n * 8, &idx, 4);
            ++n;
            memcpy(b, &n, 4);
            *(uint32_t*)((uint8_t*)questMgr + countOff) = *count;
        }
        r[8 + stateOff] = state;
        if (t0 || t1)
        {
            memcpy(r + 8 + layout::kQuestStart, &t0, 8);
            memcpy(r + 8 + layout::kQuestEnd, &t1, 8);
        }
    }

    static void SetQuest(uint32_t key, uint8_t state, uint64_t t0 = 0, uint64_t t1 = 0)
    {
        SetStory(questBuckets, questRecs, questRec, &questCount, g_sense.questTab[1], key, state, layout::kQuestState, t0, t1);
    }

    static void SetMission(uint32_t key, uint8_t state)
    {
        SetStory(missionBuckets, missionRecs, missionRec, &missionCount, g_sense.missionTab[1], key, state, layout::kMissionState, 0, 0);
    }

    static void SetKnowledge(int index, int32_t level)
    {
        memcpy(knowLevels + index * 24, &level, 4);
    }

    static void SetFight(int i, bool on)
    {
        target[i][layout::kTargetInBattle] = on ? 1 : 0;
    }

    // Takes one character out of the world's list.
    static void Remove(uint32_t key)
    {
        uint8_t* b = buckets + (key % 4) * layout::kBucketSize;
        uint32_t n;
        memcpy(&n, b, 4);
        for (uint32_t i = 0; i < n; ++i)
        {
            uint32_t k;
            memcpy(&k, b + 8 + i * 8, 4);
            if (k != key) continue;
            memmove(b + 8 + i * 8, b + 8 + (i + 1) * 8, (n - i - 1) * 8);
            --n;
            memcpy(b, &n, 4);
            return;
        }
    }
}

static int g_checksFailed = 0;

static void Check(bool ok, const char* what)
{
    Log("  %s  %s", ok ? "PASS" : "FAIL", what);
    if (!ok) ++g_checksFailed;
}

static void RunMockChecks()
{
    Log("self-test part 2: stand-in character list");
    const Game real = g;
    mock::Build();
    g.worldGlobal = (uintptr_t)&mock::worldSlot;
    g.fnShow = (uintptr_t)&mock::FakeShow;

    std::vector<Speaker> sp;
    char why[200] = {};
    bool built = BuildSpeakers(sp, why, sizeof(why));
    Check(g.vtCharControl && g.vtPackageGroup, real.learnGroup
              ? "(no class names) the character-control part is found through the game's code, the animation set's class is learned from the user's "
                "own characters"
              : "finds the two game classes a character's identity is read through");
    Check(built && sp.size() == 3, "finds three speakers; leaves out the user object, the townsperson, the camp soldier and the unused slot");
    if (built && sp.size() == 3)
    {
        Check(sp[0].controlled && !strcmp(sp[0].label, "Oongka (you)"), "the character being played comes first, named from its animation set: 'Oongka (you)'");
        Check(!strcmp(sp[1].label, "Kliff") && !strcmp(sp[2].label, "Damiane"), "the companions are named Kliff and Damiane");
        Check(sp[0].cast == CastOongka && sp[1].cast == CastKliff && sp[2].cast == CastDamian,
              "each of the three main characters gets its own list of line kinds");

        mock::nameObj[5][0] = (uint64_t)"player_newcomer_upper";            // a playable character the plugin has no name for
        mock::grp[5][layout::kGroupNameText / 8] = mock::nameObj[5][0];
        mock::nameObj[1][0] = 0;                                              // the played character's name unreadable
        mock::grp[1][layout::kGroupNameText / 8] = 0;
        std::vector<Speaker> odd;
        BuildSpeakers(odd, why, sizeof(why));
        Check(odd.size() == 4 && !strcmp(odd[0].label, "You") && !strcmp(odd[3].label, "Companion 1"),
              "an unreadable or unknown identity is still listed, as 'You' and 'Companion 1'");
        mock::nameObj[5][0] = (uint64_t)mock::animSets[5];
        mock::grp[5][layout::kGroupNameText / 8] = mock::nameObj[5][0];
        mock::nameObj[1][0] = (uint64_t)mock::animSets[1];
        mock::grp[1][layout::kGroupNameText / 8] = mock::nameObj[1][0];
        mock::nameObj[4][0] = 0;                                              // the second way to the name still works
        std::vector<Speaker> alt;
        BuildSpeakers(alt, why, sizeof(why));
        Check(alt.size() == 3 && !strcmp(alt[2].label, "Damiane"), "the name is still found through the second route when the first is missing");
        mock::nameObj[4][0] = (uint64_t)mock::animSets[4];

        if (real.learnGroup)
        {
            // (Steam build 27311695, no class names) the animation set's class is learned only from a character the user object points
            // at whose set is named "player_..."; the user object only through the game's getter, and only while it is in the list
            const uintptr_t learned = g.vtPackageGroup;
            g.vtPackageGroup = 0;
            mock::nameObj[1][0] = mock::nameObj[2][0] = (uint64_t)"cd_nhm_upper_cd_nhm_lower";
            mock::grp[1][layout::kGroupNameText / 8] = mock::grp[2][layout::kGroupNameText / 8] = mock::nameObj[1][0];
            std::vector<Speaker> none;
            BuildSpeakers(none, why, sizeof(why));
            const bool notFromOthers = g.vtPackageGroup == 0;          // Damiane (player_phw) is not one the user object points at
            mock::nameObj[1][0] = (uint64_t)mock::animSets[1];
            mock::grp[1][layout::kGroupNameText / 8] = mock::nameObj[1][0];
            mock::nameObj[2][0] = (uint64_t)mock::animSets[2];
            mock::grp[2][layout::kGroupNameText / 8] = mock::nameObj[2][0];
            std::vector<Speaker> again;
            BuildSpeakers(again, why, sizeof(why));
            Check(notFromOthers && g.vtPackageGroup == learned && again.size() == 3,
                  "(no class names) the animation set's class is learned only from a character your user object points at whose set is named "
                  "'player_...', not from any other character");
            mock::userHolder[(g.userOffB / 8) & 0x3F] = (uint64_t)mock::actor[6];   // the getter points at something not in the list
            mock::Remove(106);
            std::vector<Speaker> noUser;
            BuildSpeakers(noUser, why, sizeof(why));
            bool anyControlled = false;
            for (const Speaker& x : noUser) anyControlled = anyControlled || x.controlled;
            mock::userHolder[(g.userOffB / 8) & 0x3F] = (uint64_t)mock::actor[0];
            mock::PutBucketEntry(106, 6);
            Check(!anyControlled && g_userActor == 0, "(no class names) a user object the game's getter points at that is not in the character list is not taken");
            BuildSpeakers(again, why, sizeof(why));
        }

        char status[200] = {};
        DoSpeak(sp[0], kBarksOongka[3], status, sizeof(status));
        Check(mock::calls == 1 && mock::lastComp == (void*)mock::ai[1] && mock::lastType == kBarksOongka[3].typeKey &&
              mock::lastTag == 0 && mock::lastDelay == 0 && !strncmp(status, "Sent", 4),
              "speaking sends one request to Oongka's speech component with the chosen line type, no tag, no delay");
        Check(*(uint32_t*)((uint8_t*)mock::ai[1] + layout::kAiQueueCount) == 1, "the request lands in that component's queue");

        LARGE_INTEGER a, b, f;
        QueryPerformanceFrequency(&f);
        QueryPerformanceCounter(&a);
        std::vector<Speaker> tmp;
        for (int i = 0; i < 200; ++i) BuildSpeakers(tmp, why, sizeof(why));
        QueryPerformanceCounter(&b);
        const double each = (b.QuadPart - a.QuadPart) * 1000.0 / f.QuadPart / 200;
        Log("  building the speaker list takes %.3f ms here", each);
        Check(each < 2.0, "building the speaker list is fast enough to never hold anything up");
    }

    // ---- part 3: the menu's logic, driven directly
    Log("self-test part 3: menu logic");
    g.ready = true;
    g_scale = 1.0f;
    const Layout L = GetLayout();
    {
        Guard lk(g_lock);
        g_menuRect = RECT{200, 100, 200 + L.w, 100 + L.h};
        g_ptr = POINT{210, 110};
    }
    {
        Guard lk(g_lock);
        g_tab = TabKinds;
        g_tabChosen = false;
        g_sel = g_top = 0;
    }
    g_testNoDebounce = true;
    RefreshSpeakers();
    g_open = true;
    const int callsBefore = mock::calls;
    OnKey(VK_DOWN);
    OnKey(VK_DOWN);
    Check(g_sel == 2 && g_speakerIdx == 0, "Down twice selects the third line kind");
    OnKey(VK_RIGHT);
    Check(g_speakerIdx == 1 && g_sel == 0, "Right moves to the next speaker and starts at the top of the list");
    OnKey(VK_RETURN);
    Check(mock::calls == callsBefore + 1 && mock::lastComp == (void*)mock::ai[2] && mock::lastType == kBarksKliff[0].typeKey,
          "Enter makes the selected speaker (Kliff) say the selected kind of line");
    Check(!strncmp(g_status, "Sent: Kliff", 11), "the menu reports what was sent");

    MovePointerTo(POINT{200 + L.w / 2, 100 + L.listY + 3 * L.rowH + L.rowH / 2});
    Check(g_hoverZone == ZoneRow && g_hoverRow == 3, "moving the pointer over the fourth row highlights it");
    OnClick();
    Check(mock::calls == callsBefore + 2 && mock::lastType == kBarksKliff[3].typeKey && g_sel == 3, "clicking a row says that kind of line");
    const LONG x0 = g_ptr.x;
    g_ptrFracX = g_ptrFracY = 0;
    OnPointerDelta(0.4f, 0);
    OnPointerDelta(0.4f, 0);
    const LONG xMid = g_ptr.x;
    OnPointerDelta(0.4f, 0);
    Check(xMid == x0 && g_ptr.x == x0 + 1, "slow mouse movement adds up instead of being lost");
    OnPointerDelta(-100000.0f, 0);
    Check(g_ptr.x == 202, "the pointer cannot leave the menu");
    MovePointerTo(POINT{200 + (L.next.left + L.next.right) / 2, 100 + (L.next.top + L.next.bottom) / 2});
    OnClick();
    Check(g_speakerIdx == 2, "clicking the > button changes the speaker");
    OnWheel(-120);
    Check(g_top == 3, "the wheel scrolls the list");
    MovePointerTo(POINT{200 + (L.close.left + L.close.right) / 2, 100 + (L.close.top + L.close.bottom) / 2});
    OnClick();
    Check(InterlockedExchange(&g_wantClose, 0) == 1, "clicking X asks the menu to close");
    OnKey(VK_ESCAPE);
    Check(InterlockedExchange(&g_wantClose, 0) == 1, "Esc asks the menu to close");
    DWORD t = 0;
    int w = 0;
    Check(Fresh(&t, &w, 5, 25) && !Fresh(&t, &w, 5, 25) && Fresh(&t, &w, 6, 25), "a click that arrives twice in a row is only acted on once");
    g_open = false;

    // ---- back to the stand-in list: things that must not send anything
    {
        Guard lk(g_lock);
        sp = g_speakers;
    }
    char status[200] = {};
    const int callsNow = mock::calls;
    if (sp.size() == 3)
    {
        memset(mock::buckets + (104 % 4) * layout::kBucketSize, 0, 4);   // Damiane leaves the world
        DoSpeak(sp[2], kBarksDamian[0], status, sizeof(status));
        Check(mock::calls == callsNow && strstr(status, "no longer in the world"), "nothing is sent for a character that has left the world");
        mock::ai[1][layout::kAiOwner / 8] = 0;                             // a half-built component
        DoSpeak(sp[0], kBarksOongka[0], status, sizeof(status));
        Check(mock::calls == callsNow && !strncmp(status, "Not sent", 8), "nothing is sent when the speech component is not fully set up");
    }
    uint32_t zero = 0;
    memcpy((uint8_t*)mock::map + layout::kBucketCount, &zero, 4);
    Check(!BuildSpeakers(sp, why, sizeof(why)) && why[0], "a broken character list is refused with a reason instead of being read");
    mock::worldSlot = 0;
    Check(!BuildSpeakers(sp, why, sizeof(why)) && strstr(why, "not loaded"), "no game world yet is reported plainly");
    Check(!Readable(0x10, 8) && !Readable(0x7FFFFFFFFFF0ull, 8) && Readable((uintptr_t)&zero, 4), "memory that cannot be read is recognised before it is touched");

    const CastBark* list;
    int n;
    bool tablesOk = true;
    for (int c = CastKliff; c <= CastDamian; ++c)
    {
        Speaker s;
        s.cast = c;
        BarksFor(&s, &list, &n);
        for (int i = 0; i < n; ++i)
        {
            bool known = false;
            for (const BarkType& bt : kBarkTypes) known = known || bt.key == list[i].typeKey;
            tablesOk = tablesOk && known && list[i].lines > 0 && list[i].sample[0];
        }
        tablesOk = tablesOk && n > 40;
    }
    Check(tablesOk, "every line type offered in the menu exists in the game's own list of line types");
    g_testNoDebounce = false;
    g = real;
}

// Draws the menu as it is now into a picture file.
static void SaveMenuShot(const wchar_t* path)
{
    RECT rc;
    GetClientRect(g_menuWnd, &rc);
    HDC wdc = GetDC(g_menuWnd);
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
    PaintMenu(g_menuWnd, dc);
    GdiFlush();
    FILE* f = nullptr;
    _wfopen_s(&f, path, L"wb");
    if (f && bits)
    {
        BITMAPFILEHEADER fh{};
        fh.bfType = 0x4D42;
        fh.bfOffBits = sizeof(fh) + sizeof(bi.bmiHeader);
        fh.bfSize = fh.bfOffBits + rc.right * rc.bottom * 4;
        fwrite(&fh, sizeof(fh), 1, f);
        fwrite(&bi.bmiHeader, sizeof(bi.bmiHeader), 1, f);
        fwrite(bits, 4, (size_t)rc.right * rc.bottom, f);
        fclose(f);
    }
    SelectObject(dc, old);
    DeleteObject(bmp);
    DeleteDC(dc);
    ReleaseDC(g_menuWnd, wdc);
}

static std::wstring g_shotBase;          // where the offline run puts its menu pictures ("" = none)

// A picture of the menu at a given size, drawn as the menu thread would draw it: <base>.<n>.bmp
static void ShotNow(int n, int w, int h)
{
    if (g_shotBase.empty()) return;
    WNDCLASSEXW wc{sizeof(wc)};
    RegisterMenuClass(wc);
    HWND keep = g_menuWnd;
    RECT keepRect;
    {
        Guard lk(g_lock);
        keepRect = g_menuRect;
        g_menuRect = RECT{40, 40, 40 + w, 40 + h};
    }
    g_menuWnd = CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, kMenuClass, kMenuWindowTitle, WS_POPUP, -32000, -32000, w, h, nullptr, nullptr,
                                GetModuleHandleW(nullptr), nullptr);
    UpdateHover();
    SaveMenuShot((g_shotBase + L"." + std::to_wstring(n) + L".bmp").c_str());
    DestroyWindow(g_menuWnd);
    g_menuWnd = keep;
    Guard lk(g_lock);
    g_menuRect = keepRect;
}

// These builds share the layouts without class names. Check each lookup against the
// corresponding executable independently (handread_27311695.py and classfind.py).
// The entry points and tables checked below have the same RVAs in 2.07.02 and 2.07.03.
static bool Shares20702Addresses()
{
    return g_timestamp == layout::kBuild27464221 || g_timestamp == layout::kBuild27471360;
}

static bool TestedWithoutClassNames()
{
    return g_timestamp == layout::kBuild27311695 || Shares20702Addresses();
}

static uintptr_t ExpectedAddress(uint32_t rva27311695, uint32_t rva27464221)
{
    return g_base + (Shares20702Addresses() ? rva27464221 : rva27311695);
}

#include "linetest.inc"
#include "autotest.inc"
#include "menutest.inc"
#include "livetest.inc"
#include "fixtest.inc"
#include "daytest.inc"
#include "comingtest.inc"
#include "loadtest.inc"
#include "bridgetest.inc"
#include "temptest.inc"
#include "holdtest.inc"
#include "visionetest.inc"
#include "presencetest.inc"
#include "fighttest.inc"
#include "branchtest.inc"
#include "roletest.inc"
#include "picktest.inc"
#include "multitrigtest.inc"
#include "nametest.inc"
#include "heardtest.inc"
#include "scenetest.inc"
#include "cutlinetest.inc"
#include "playtest.inc"

// CDBANTER_SELFTEST_PART = 1 (the first half of the lookups in the real program file), 3 (the second half) or 2 (everything with
// stand-ins, and the pictures): only that part, so three processes can do them side by side. Each lookup check ends with the program
// restored and looked up afresh, so the parts need nothing of each other. Not set: all of it, in one run.
extern "C" __declspec(dllexport) int CDBanter_SelfTest(const wchar_t* exePath, const wchar_t* logPath, const wchar_t* shotPath)
{
    wchar_t partText[8] = {};
    const int part = GetEnvironmentVariableW(L"CDBANTER_SELFTEST_PART", partText, 8) ? _wtoi(partText) : 0;
    auto does = [&](int p) { return !part || part == p; };
    OpenLog(logPath);
    InitState();
    g_shotBase = shotPath ? shotPath : L"";
    {
        // the game's manifest declares it per-monitor DPI aware ("True/PM"): this process is made the same, so screen
        // coordinates mean what they mean in the game (real pixels)
        typedef BOOL(WINAPI * SetProcCtxFn)(DPI_AWARENESS_CONTEXT);
        SetProcCtxFn fn = (SetProcCtxFn)GetProcAddress(GetModuleHandleW(L"user32.dll"), "SetProcessDpiAwarenessContext");
        if (fn) fn(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE);
    }
    Log("self-test part 1: lookups against the real game program file");
    HMODULE img = LoadLibraryExW(exePath, nullptr, DONT_RESOLVE_DLL_REFERENCES);
    if (!img)
    {
        Log("  FAIL  could not map the program file (error %lu)", GetLastError());
        return 0;
    }
    if (!LoadImageInfo((uintptr_t)img)) return 0;
    Log("image at %p, size 0x%llX, timestamp 0x%08X, %u functions", (void*)g_base, (unsigned long long)g_imageSize, g_timestamp,
        g_pdataCount);
    const bool ok = ResolveGame();
    Check(ok, "finds the game's dialogue routine and the offsets it needs");
    Check(KnownBuildName(g_timestamp) != nullptr,
          "the program file is a build this was checked against (2.05.00, Steam build 26776744, 2.06, 2.0.6.01, Steam build 27311695, 2.07.02 or 2.07.03)");
    char why[200] = {};
    std::vector<Speaker> none;
    Check(ok && !BuildSpeakers(none, why, sizeof(why)), "with the game not running, reports that there is no world instead of guessing");
    if (does(1)) RunNameChecks();
    if (ok && does(1)) RunLineLookupChecks();
    if (ok && does(1)) RunSenseLookupChecks();
    if (ok && part > 1)
    {
        Log("self-test: only part %d of 3 (CDBANTER_SELFTEST_PART)", part);
        Check(ResolveLineApi(), "the lookups this part builds on succeed");
        ResolveSenseApi();
    }
    if (ok && does(3)) RunMoreLookupChecks();
    if (ok && does(3)) RunPlayLookupChecks();
    g_testVtMgr = g_line.vtMgr;
    if (ok && does(2)) RunMockChecks();
    if (ok && g_testVtMgr && does(2)) RunLineChecks(g_testVtMgr);
    if (ok && g_testVtMgr && does(2)) RunAutoChecks(g_testVtMgr);
    wchar_t noLive[8] = {};
    if (GetEnvironmentVariableW(L"CDBANTER_SELFTEST_NOLIVE", noLive, 8))
        Log("self-test part 4 SKIPPED: the game is running, and the live rehearsal injects mouse and keyboard input");
    else if (ok && does(2)) RunLiveChecks();

    if (shotPath && does(2))
    {
        WNDCLASSEXW wc{sizeof(wc)};
        RegisterMenuClass(wc);
        g_scale = 1.0f;
        const Layout L = GetLayout();
        g_menuWnd = CreateWindowExW(WS_EX_TOPMOST | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW, kMenuClass, kMenuWindowTitle, WS_POPUP, 40, 40, L.w,
                                    L.h, nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
        Speaker a, b, c;
        a.key = 1; a.cast = CastKliff; a.controlled = true; a.ai = 1; strcpy_s(a.label, "Kliff (you)");
        b.key = 2; b.cast = CastNone; b.ai = 1; strcpy_s(b.label, "Yann");
        c.key = 3; c.cast = CastOongka; c.ai = 1; strcpy_s(c.label, "Oongka");
        {
            Guard lk(g_lock);
            g_speakers = {a, b, c};
            g_speakerIdx = 2;
            g_sel = 3;
            g_top = 0;
            g_hoverZone = ZoneRow;
            g_hoverRow = 6;
            strcpy_s(g_status, "Sent: Oongka - Bump Angry");
            g_menuRect = RECT{40, 40, 40 + L.w, 40 + L.h};
            g_ptr = POINT{40 + Px(250), 40 + L.listY + 6 * L.rowH + Px(12)};
        }
        g.ready = true;
        SaveMenuShot(shotPath);

        // second picture: the Conversations list, one conversation playing, one that lacks a speaker
        std::vector<Conversation> convs;
        char why[200];
        ParseConversations(kTestConversations, convs, why, sizeof(why));
        {
            Guard lk(g_lock);
            g_convs = convs;
            g_tab = TabConvs;
            g_sel = 0;
            g_top = 0;
            g_hoverRow = 1;
            if (!g_convs.empty())
            {
                g_play.active = true;
                g_play.conv = g_convs[0];
                g_play.step = 1;
            }
            a.contractName = "Kliff";
            c.contractName = "Oongka";
            c.controlled = true;
            a.controlled = false;
            g_speakers = {c, a};
            strcpy_s(g_status, "Playing: Kliff & Oongka \xE2\x80\x93 Myurdin\xE2\x80\x99s whereabouts (line 2 of 3)");
            g_ptr = POINT{40 + Px(250), 40 + L.listY + 1 * L.rowH + Px(12)};
        }
        g_line.ready = true;
        SaveMenuShot((std::wstring(shotPath) + L".2.bmp").c_str());

        // more pictures: the Now, Memory and Settings lists with plausible content
        const bool keepTemp = g_sense.temperature;
        const int keepTempTables = g_sense.tempTables;
        {
            Guard lk(g_lock);
            g_play = Playback();
            g_sense.resolved = true;
            g_sense.region = g_sense.battle = g_sense.story = g_sense.knowledge = g_sense.floor = g_sense.inspect = true;
            Situation& s = g_now;
            s = Situation();
            s.inWorld = s.hasPos = s.hasRegions = s.hasBattle = s.hasFloor = s.hasStory = s.holdKnown = s.hasKnowledge = true;
            s.playingAs = CastOongka;
            s.presentMask = 3;
            s.pos[0] = -9763.2f;
            s.pos[1] = 646.0f;
            s.pos[2] = 174.5f;
            s.regions = {1, 2, 12, 1102, 14000};
            s.playthrough = 0x9f31c2a7d04e11b6ull;
            s.storyClock = 412;
            g_dirView = DirectorView();
            g_dirView.pauseKnown = true;
            g_dirView.quietForSec = 42;
            Waiting w;
            w.id = "c_one";
            w.name = g_convs.empty() ? "?" : g_convs[0].name;
            w.firedAt = 0;
            strcpy_s(w.blockedBy, "the game just talked");
            g_dirView.waiting.push_back(w);
            g_dirView.recent.push_back(Decision{0, "c_one", w.name, "its moment came; waiting for a quiet moment", 0});
            g_dirView.recent.push_back(Decision{0, "c_two", "Needs Damiane", "skipped: someone it needs is not here", 0});
            g_dirView.recent.push_back(Decision{0, "c_x", "After the fight", "played", 0});
            g_sense.daytime = g_sense.weather = true;
            s.hasTime = true;
            s.timeMin = 22 * 60 + 14;
            s.hasWeather = true;
            s.weatherBits = 0x51;
            g_dirView.weatherKnown = true;
            g_dirView.weather = 0x51;
            g_dirView.weatherForSec = 300;
            g_sense.temperature = true;
            g_sense.tempTables = 1;
            s.hasTemp = true;
            s.tempStage = 2;
            g_dirView.tempKnown = true;
            g_dirView.temp = g_dirView.tempRaw = 2;          // cold, for 0:42
            g_dirView.tempForSec = 42;
            g_coming.clear();
            auto coming = [](const char* id, const char* name, bool rot, const char* text, int inSec, int order) {
                ComingRow r;
                r.id = id;
                r.name = name;
                r.rotation = rot;
                r.text = text;
                r.inSec = inSec;
                r.order = order;
                g_coming.push_back(r);
            };
            coming("c_one", w.name.c_str(), false, "waiting for a quiet moment: 14 s left - held back: quiet time after the game talked: 0:06 left", 0, 1);
            coming("r_road", "Road chatter", true, "next turn in 3:12 (at random between 1 and 15 minutes each time)", 192, 2);
            coming("c_rain", "Kliff - in the rain", false, "when the weather turns to rain or storm (once it has held for 5 seconds)", -1, 3);
            coming("c_two", "Needs Damiane", false, "when Oongka joins you - already played once this playthrough, set to once", -1, 4);
            g_comingHold = "quiet time after the game talked: 0:06 left";
            g_mem = Memory();
            g_mem.playthrough = s.playthrough;
            g_memClock = 412;
            VarEntry on;
            on.v.t = VTrue;
            on.clock = 100;
            g_mem.vars.emplace_back("seen_pailune", std::vector<VarEntry>{on});
            g_mem.vars.emplace_back("met_the_smith", std::vector<VarEntry>{VarEntry()});
            VarEntry three;
            three.v.t = VNum;
            three.v.n = 3;
            three.clock = 300;
            g_mem.vars.emplace_back("times_annoyed", std::vector<VarEntry>{three});
            MemPlayed pl;
            pl.count = 1;
            pl.clock = 398;
            g_mem.played.emplace_back("c_one", pl);
            pl.count = 3;
            pl.clock = 500;
            g_mem.played.emplace_back("c_two", pl);
            g_hoverRow = -1;
            g_hoverZone = ZoneNone;
            g_status[0] = 0;
            g_tab = TabNow;
            g_sel = 0;
        }
        SaveMenuShot((std::wstring(shotPath) + L".3.bmp").c_str());
        {
            // the same list while the game is paused in the middle of a dialogue (plugin 0.7.6)
            Guard lk(g_lock);
            g_now.holding = g_now.holdStill = true;
            g_now.holdWhy = HoldMenu;
            g_now.holdForSec = 12;
            g_now.worldClock = 0;
            g_now.uiScale = 0.0f;
            g_now.mapOpen = 0;
            if (!g_convs.empty())
            {
                g_play.active = true;
                g_play.conv = g_convs[0];
                g_play.step = 1;
                g_play.following = true;
                g_play.holding = true;
                g_play.holdWhy = HoldMenu;
            }
            g_comingHold = HoldWords(HoldMenu);
        }
        SaveMenuShot((std::wstring(shotPath) + L".3h.bmp").c_str());
        {
            Guard lk(g_lock);
            g_now.holding = g_now.holdStill = false;
            g_now.holdWhy = 0;
            g_now.worldClock = 1;
            g_now.uiScale = 1.0f;
            g_play = Playback();
            g_comingHold = "quiet time after the game talked: 0:06 left";
            g_tab = TabMemory;
            g_sel = 1;
        }
        SaveMenuShot((std::wstring(shotPath) + L".4.bmp").c_str());
        {
            Guard lk(g_lock);
            g_tab = TabSettings;
            g_sel = 1;
        }
        SaveMenuShot((std::wstring(shotPath) + L".5.bmp").c_str());
        {
            Guard lk(g_lock);
            g_play = Playback();
            g_convs.clear();
            g_mem = Memory();
            g_now = Situation();
            g_dirView = DirectorView();
            g_coming.clear();
            g_comingHold.clear();
            g_tab = TabKinds;
            g_sense.temperature = keepTemp;
            g_sense.tempTables = keepTempTables;
        }
        DestroyWindow(g_menuWnd);
        g_menuWnd = nullptr;
    }
    Log("self-test finished: %d check(s) failed", g_checksFailed);
    return ok && g_checksFailed == 0 ? 1 : 0;
}
