// What is going on in the game right now: where the player is, who is there, is there a fight,
// is the game itself talking, how far the story is, what knowledge was learned, the time of day
// and the weather (re\inv\weather\FINDINGS.md), the body temperature (re\inv\temp\FINDINGS.md);
// and what the game checks when it refuses a line.
// Included by ui.inc (after line.inc). Everything here only READS the game's memory, through
// checked reads, on the plugin's background thread.
//
// Sources: re\inv\FINDINGS.md (sections a to j). Each group of values is switched on only when
//   - the byte patterns that pin its offsets down each match exactly once in this game version, and
//   - every object on the way is of the expected class (looked up by class name; on a build without class names, Steam build
//     27311695, through the game's own code: noname.inc).
// Otherwise the group reports "not available" and nothing that depends on it ever fires.
// Marked UNCONFIRMED below: values read in the program's code but not yet seen on the running game.

namespace layout
{
    const char* const kClsTransformSync = ".?AVClientTransformSyncActorComponent@pa@@";
    const char* const kClsRegionMgr     = ".?AVRegionInfoManager@pa@@";
    const char* const kClsQuestPart     = ".?AVClientSelfQuestActorComponent@pa@@";
    const char* const kClsQuestMgr      = ".?AVClientQuestManager@pa@@";
    const char* const kClsKnowPart      = ".?AVClientKnowledgeActorComponent@pa@@";
    const char* const kClsKnowMgr       = ".?AVKnowledgeInfoManager@pa@@";

    // Patterns: the game's own code that uses the offsets below. One match each = offsets unchanged.
    // (Steam build 27311695: other stack places - the last alternative; counted only)
    const char* const kPatFloor     = "41 8B 86 A4 00 00 00 89 44 24 4C 41 0F B6 86 B0 00 00 00 88 44 24 30 4D 8B BE 88 00 00 00 49 8B B6 98 00 00 00 4D 8B A6 CC 00 00 00 4C 89 64 24 38 | "
                                      "41 8B 86 A4 00 00 00 89 44 24 ?? 41 0F B6 86 B0 00 00 00 88 44 24 ?? 4D 8B BE 88 00 00 00 49 8B B6 98 00 00 00 4D 8B A6 CC 00 00 00 4C 89 64 24 ??";
    // (Steam build 27311695: the character in r12 - the last alternative; counted only)
    const char* const kPatInspect   = "49 8B 47 68 48 8B 88 50 01 00 00 48 8B 81 38 01 00 00 48 89 45 90 | "
                                      "49 8B 44 24 68 48 8B 88 50 01 00 00 48 8B 81 38 01 00 00 48 89 45 ??";
    const char* const kPatBattleA   = "41 80 F8 01 75 ?? 48 8B 49 68 48 8B 51 20 80 BA 93 02 00 00 00 75 ?? 48 8B 82 C0 03 00 00 48 0B 82 B8 03 00 00 48 3D 80 00 00 00 73 ?? 48 8B 89 90 00 00 00 E9 ?? ?? ?? ?? 32 C0 C3";
    const char* const kPatBattleB   = "40 53 48 83 EC 20 48 8B D9 B2 05 48 8B 49 08 48 8B 01 FF 90 88 01 00 00 84 C0 75 ?? 0F B6 83 64 01 00 00 48 83 C4 20 5B C3";
    // (the second alternatives below: Steam build 26949954, "2.06", re\inv\port\FINDINGS-2.06.md - the same offsets, other
    // registers; the story checks now take the key from the game's table record at +0 instead of +8)
    const char* const kPatRegion    = "49 8B 77 38 0F B7 7E 22 0F B7 5E 24 0F B7 76 26 | 4D 8B 75 38 41 0F B7 76 22 41 0F B7 5E 24 45 0F B7 76 26";
    const char* const kPatQuestMgr  = "48 8B 80 D0 00 00 00 48 85 C0 74 ?? 48 8B 40 68 48 8B 88 38 01 00 00 48 8B 59 18 EB ?? 33 DB";
    // (Steam build 27311695: the story tables sit 8 bytes earlier - the last alternative leaves their offsets open; all five are read from the match, StoryTabsFrom)
    const char* const kPatQuestDone = "83 7B 2C 00 74 ?? 8B 4B 28 85 C9 74 ?? 44 8B 48 08 33 D2 41 8B C1 F7 F1 33 C0 44 8B D2 49 C1 E2 08 4C 03 53 38 45 8B 1A 45 85 DB 74 ?? 45 39 4C C2 08 75 ?? 41 8B 54 C2 0C 48 8B 4B 40 4C 8B 04 D1 45 39 48 04 74 ?? FF C0 41 3B C3 72 ?? 32 C0 48 83 C4 20 5B C3 49 83 C0 08 74 ?? 41 80 78 48 05 0F 94 C0 | "
                                      "83 7B 2C 00 74 ?? 8B 4B 28 85 C9 74 ?? 45 8B 09 33 D2 41 8B C1 F7 F1 44 8B D2 33 D2 49 C1 E2 08 4C 03 53 38 45 8B 1A 45 85 DB 74 ?? 90 45 39 4C D2 08 75 ?? 41 8B 4C D2 0C 48 8B 43 40 4C 8B 04 C8 45 39 48 04 74 ?? FF C2 41 3B D3 72 ?? 32 C0 48 83 C4 20 5B C3 49 83 C0 08 74 ?? 41 80 78 48 05 0F 94 C0 | "
                                      "83 7B ?? 00 74 ?? 8B 4B ?? 85 C9 74 ?? 45 8B 09 33 D2 41 8B C1 F7 F1 44 8B D2 33 D2 49 C1 E2 08 4C 03 53 ?? 45 8B 1A 45 85 DB 74 ?? 90 45 39 4C D2 08 75 ?? 41 8B 4C D2 0C 48 8B 43 ?? 4C 8B 04 C8 45 39 48 04 74 ?? FF C2 41 3B D3 72 ?? 32 C0 48 83 C4 20 5B C3 49 83 C0 08 74 ?? 41 80 78 48 05 0F 94 C0";
    // (the same for the mission table)
    const char* const kPatMissionDone = "83 7B 6C 00 74 ?? 8B 4B 68 85 C9 74 ?? 44 8B 48 08 33 D2 41 8B C1 F7 F1 33 C0 44 8B D2 49 C1 E2 08 4C 03 53 78 45 8B 1A 45 85 DB 74 ?? 45 39 4C C2 08 75 ?? 41 8B 54 C2 0C 48 8B 8B 80 00 00 00 4C 8B 04 D1 45 39 48 04 74 ?? FF C0 41 3B C3 72 ?? 32 C0 48 83 C4 20 5B C3 49 83 C0 08 74 ?? 41 80 78 2C 05 0F 94 C0 | "
                                        "83 7B 6C 00 74 ?? 8B 4B 68 85 C9 74 ?? 45 8B 09 33 D2 41 8B C1 F7 F1 44 8B D2 33 D2 49 C1 E2 08 4C 03 53 78 45 8B 1A 45 85 DB 74 ?? 45 39 4C D2 08 75 ?? 41 8B 4C D2 0C 48 8B 83 80 00 00 00 4C 8B 04 C8 45 39 48 04 74 ?? FF C2 41 3B D3 72 ?? 32 C0 48 83 C4 20 5B C3 49 83 C0 08 74 ?? 41 80 78 2C 05 0F 94 C0 | "
                                        "83 7B ?? 00 74 ?? 8B 4B ?? 85 C9 74 ?? 45 8B 09 33 D2 41 8B C1 F7 F1 44 8B D2 33 D2 49 C1 E2 08 4C 03 53 ?? 45 8B 1A 45 85 DB 74 ?? 45 39 4C D2 08 75 ?? 41 8B 4C D2 0C 48 8B 43 ?? 4C 8B 04 C8 45 39 48 04 74 ?? FF C2 41 3B D3 72 ?? 32 C0 48 83 C4 20 5B C3 49 83 C0 08 74 ?? 41 80 78 2C 05 0F 94 C0";
    const char* const kPatQuestTime = "49 8D 40 08 48 85 C0 74 ?? 48 8B 40 40 48 83 C4 20 5B C3";
    const char* const kPatKnowLevel = "0F B7 03 48 8D 0C 40 48 8B 47 18 8B 14 C8 3B D6 0F 9D C3";
    const char* const kPatUiScale   = "48 8B 47 18 48 8B 88 88 00 00 00 48 8B 41 78 48 8B 18 48 8B CB E8 ?? ?? ?? ?? C5 78 28 C0 C5 FA 10 B3 80 13 03 00 | "
                                      "48 8B 47 18 48 8B 88 88 00 00 00 48 8B 41 78 48 8B 18 48 8B CB E8 ?? ?? ?? ?? C5 F8 28 F8 C5 FA 10 B3 80 13 03 00";
    // (Steam build 27311695: the step byte moved, +0x24C -> +0x254 - the last alternative leaves it open; it is read at +10 as before)
    const char* const kPatLoadStep  = "48 8B 88 C0 11 00 00 0F B6 81 4C 02 00 00 FE C8 3C 17 | "
                                      "48 8B 88 C0 11 00 00 0F B6 81 ?? ?? 00 00 FE C8 3C 17";

    // Parts of a character (slots of its parts table) and fields, as those patterns show them.
    const uint32_t kCompTarget   = 0x90;     // fight targets
    const uint32_t kCompStage    = 0xA8;     // scripted scenes (UNCONFIRMED slot)
    const uint32_t kCompQuest    = 0x138;
    const uint32_t kCompKnow     = 0x150;
    const uint32_t kStatusBlocked = 0x293, kStatusFlagsA = 0x3B8, kStatusFlagsB = 0x3C0;
    const uint32_t kTargetInBattle = 0x164;
    const uint32_t kCtlPosValid = 0x164, kCtlPos = 0x168;
    const uint32_t kSyncRegion = 0x38;       // -> region object: list at +0x10 (12-byte items), count +0x18, words +0x20..+0x26
    const uint32_t kKnowArray = 0x18, kKnowInspect = 0x138;
    const uint32_t kQuestPartMgr = 0x18;
    // quest manager tables: bucket count, entry count, buckets, records; state byte inside the entry data
    const uint32_t kQuestTab[4] = {0x28, 0x2C, 0x38, 0x40}, kQuestState = 0x48, kQuestStart = 0x38, kQuestEnd = 0x40;
    const uint32_t kMissionTab[4] = {0x68, 0x6C, 0x78, 0x80}, kMissionState = 0x2C;
    // dialogue manager
    const uint32_t kMgrLines = 0x28, kMgrExclusive = 0x88, kMgrFloor = 0x98, kMgrGap = 0xA0, kMgrPartner = 0xA4, kMgrStyle = 0xB0,
                   kMgrSpeaker = 0xB8, kMgrGroup = 0xCC;
    // the game's data tables ("info managers"), up to Steam build 26776744: index table at +0x20 (24-byte entries, record
    // pointer at +8), count at +0x28; look-up by key: bucket count +0x50, buckets +0x60, records +0x68 (record: key +4, index
    // u16 +8). From Steam build 26949954 they are laid out otherwise (InfoLayout below, ResolveInfoLayout); these are the values
    // of the earlier builds, which the plugin keeps for them
    const uint32_t kInfoIndexTab = 0x20, kInfoCount = 0x28, kInfoBuckets = 0x50, kInfoBucketArr = 0x60, kInfoRecords = 0x68;
    const uint32_t kInfoRecKey = 0x08;       // key inside a table record
    const uint32_t kRegionParent = 0x16;     // region record: parent as an index, 0xFFFF = none
    // (0.8.1) Steam build 26949954 ("2.06") makes a table's records only when the game asks for one and drops one again after
    // about 30 s unused. A table then holds 48-byte entries (+0x18, count +0x20): the key at +0 (u16 for regions, u32 for the
    // others), the record at +0x20 (empty while not made), its "drop after" time at +0x28; the key -> index map moved 8 bytes
    // earlier (+0x48). Every table look-up is one routine of the same shape for each table (kPatInfoLookup, the 138 copies
    // alike): it gives the count, the entries and where the record sits. Pinned through the game's own "is this region inside
    // that one" walk (kPatRegionParent, only in that build), which also gives the region record's parent (+0x14 there).
    const char* const kPatRegionParent = "BF FF FF 00 00 66 39 79 ?? 74 ?? 0F B7 DA 0F B7 51 ?? 3B D3 74 ?? 48 8B 0D ?? ?? ?? ?? E8 ?? ?? ?? ?? "
                                         "48 8B 0D ?? ?? ?? ?? 48 85 C0 48 0F 45 C8 66 39 79 ?? 75";
    // the look-up's start (checked where a pattern's call leads, not searched for): count +27, entries +69, 48-byte entries
    const char* const kPatInfoLookup = "48 89 5C 24 08 48 89 6C 24 18 48 89 74 24 20 57 48 83 EC 30 8B EA 48 8B F1 3B 51 ?? 0F 83 ?? ?? ?? ?? "
                                       "48 8B 49 08 E8 ?? ?? ?? ?? 84 C0 0F 84 ?? ?? ?? ?? 48 8D 3C 6D 00 00 00 00 48 03 FD 48 C1 E7 04 48 03 7E ??";
    // ... and in it, an entry whose record is there already: the record (+3) handed back
    const char* const kPatInfoLookupRec = "48 8B 47 ?? EB 02 33 C0";
    const uint32_t kInfoKeyMap2 = 0x48;      // the key -> index map in Steam build 26949954 (bucket count; buckets +0x10, records +0x18)
    // (Steam build 27311695) the key map sits 0x10 further on (bucket count +0x58, count +0x5C, buckets +0x68, records +0x70). Read from
    // the key look-up the game's AI show routine (g.fnShow) starts with: the count (+13), the bucket count (+19), the buckets (+43);
    // looked for in its first 0x80 bytes only, used only on builds other than 2.06 and 2.0.6.01 (which keep 0x48, as up to 0.4.0)
    const char* const kPatInfoKeyMapAt = "48 8B 1D ?? ?? ?? ?? 45 33 E4 44 39 63 ?? 74 ?? 44 8B 5B ?? 45 85 DB 74 ?? 33 D2 41 8B C2 41 F7 F3 44 8B DA "
                                         "49 C1 E3 08 4C 03 5B ??";
    // pause and loading (hold.inc; each is taken from the patterns at run time, these are the values of build 2.05.00 that
    // the offline checks lay their stand-in out with): hub +0x12E0 the UI holder, +0x78 its list of UI managers, float
    // +0x31380 the menu time scale; hub +0x11C0 the loading object, byte +0x24C its step. (0.7.5 looked under the root at
    // +0x88, which is another object.)
    const uint32_t kHubUi = 0x12E0, kUiList = 0x78, kUiScale = 0x31380, kHubLoading = 0x11C0, kLoadStep = 0x24C;

    const uint32_t kFirstQuest = 10001;      // "Ambush": the first quest of every playthrough
    const uint8_t kStateActive = 2, kStateDone = 5, kStyleNone = 14, kStyleAmbient = 4;

    // ---- time of day and weather (re\inv\weather\FINDINGS.md). Both live on the current field (the big map the
    // player is on, class ClientField), reached from the same root object as the dialogue manager.
    const char* const kClsField      = ".?AVClientField@pa@@";
    const char* const kClsFieldTable = ".?AVFieldInfoManager@pa@@";
    const char* const kClsWeatherIs  = ".?AVConditionData_Weather@pa@@";     // the game's condition "weather is <name>"
    const char* const kClsNightIs    = ".?AVConditionData_IsNightTime@pa@@";  // the game's condition "it is night"
    // root -> +0xC8 -> holder -> the field, in the routine that hands a character its field
    const char* const kPatDayField    = "48 8B 05 ?? ?? ?? ?? 48 8B 88 ?? ?? 00 00 48 8B 29 48 8B CD E8 ?? ?? ?? ?? 4C 8B E8 48 85 ED";
    // the field's clock, part 1: a field with a fixed time of day (field table record: switch byte, 32-byte time). The second
    // alternative (Steam build 26949954) looks the record up the new way (InfoLayout), with the field table's global in the code
    // itself: vslot +16 (as before), table +33, look-up call +37, switch byte +58, time +100
    const char* const kPatDayFixed    = "48 8B 01 48 8B FA 48 8D 54 24 70 48 8B D9 FF 50 ?? B8 FF FF 00 00 66 3B 44 24 70 74 ?? 48 8D 4C 24 70 E8 ?? ?? ?? ?? "
                                        "80 78 ?? 00 74 ?? 48 8D 4C 24 70 E8 ?? ?? ?? ?? C5 FC 10 40 ?? C5 FC 11 07 | "
                                        "48 8B 01 48 8B FA 48 8D 54 24 70 48 8B D9 FF 50 ?? 0F B7 54 24 70 81 FA FF FF 00 00 74 ?? 48 8B 0D ?? ?? ?? ?? "
                                        "E8 ?? ?? ?? ?? 48 8B 0D ?? ?? ?? ?? 48 85 C0 48 0F 45 C8 80 79 ?? 00 74 ?? 0F B7 54 24 70 48 8B 0D ?? ?? ?? ?? "
                                        "E8 ?? ?? ?? ?? 48 8B 0D ?? ?? ?? ?? 48 85 C0 48 0F 45 C8 48 8B C7 C5 FC 10 41 ?? C5 FC 11 07";
    // part 2: the stored time (the second of the two copies is the one the player's side uses), the field's
    // "time stands still" byte, the time offset, and the call to the game's millisecond counter
    const char* const kPatDayBase     = "65 48 8B 04 25 58 00 00 00 BA ?? ?? ?? ?? 48 8B 08 0F B6 04 0A 84 C0 74 ?? C5 FC 10 05 ?? ?? ?? ?? EB ?? "
                                        "C5 FC 10 05 ?? ?? ?? ?? 80 BB ?? ?? ?? ?? 00 C5 FC 11 44 24 20 C5 FC 11 44 24 40 75 ?? 48 8B 1D ?? ?? ?? ?? "
                                        "33 C9 84 C0 48 0F 45 D9 C5 F8 77 E8";
    // the millisecond counter itself: a base in milliseconds plus a count of microseconds
    const char* const kPatDayMs       = "80 3D ?? ?? ?? ?? 00 75 ?? 65 48 8B 04 25 58 00 00 00 BA ?? ?? ?? ?? 48 8B 08 80 3C 0A 00 75 ?? 4C 8B 05 ?? ?? ?? ?? "
                                        "4D 85 C0 74 ?? 48 8B 0D ?? ?? ?? ?? 48 B8 77 BE 9F 1A 2F DD 24 06 48 F7 E1";
    // the routine that sets the field's weather bits from the weather amounts (snow 2, else rain 1, else dry 0x20, ...)
    const char* const kPatWeatherBits = "C7 81 ?? ?? ?? ?? 00 00 00 00 C5 FA 10 42 04 C5 F0 57 C9 C5 F8 2F C1 76 ?? B8 02 00 00 00 EB ?? C5 FA 10 02 "
                                        "C5 F8 2F C1 B8 20 00 00 00 41 B8 01 00 00 00 41 0F 47 C0 89 81";
    // Checked at one place only (the routine a class name or one of the patterns above leads to), so they need not be
    // unique in the whole program: the field's "which field am I" answer, the field table look-up, the weather name
    // table of the "weather is" condition (7 of the game's conditions read names this way), the night hours.
    const char* const kPatFieldIndex  = "0F B7 81 ?? ?? 00 00 66 89 02 48 8B C2 C3";
    const char* const kPatFieldLookup = "48 83 EC 28 44 0F B7 01 48 8B 0D ?? ?? ?? ?? 44 3B 41 28 72 ?? 48 8B 05 ?? ?? ?? ?? 48 83 C4 28 C3 48 8B 41 20 4B 8D 14 40";
    const char* const kPatWeatherNames = "45 33 C9 4F 8B 84 CB ?? ?? ?? ?? 49 8B C2 4D 2B C2";
    const char* const kPatWeatherCount = "41 FF C1 41 83 F9 ?? 7C";
    const char* const kPatNightHours  = "8B 44 24 24 83 C0 ?? 83 F8 ?? 0F 96";
    // ---- what the game's "may this line be shown now" routine checks (image+0x5F1AA0; re\inv\fin\refusal.md)
    // a group object on a character: control part -> +0x120 -> +0x38; the speaker must be in its list and a byte set
    // (Steam build 27311695: the character in r15, a long jump, a nop, the flag test after another block - the last alternative, read at its own places)
    const char* const kPatWhyGroup = "49 8B 45 68 48 8B 48 40 48 8B 81 ?? ?? 00 00 48 8B 70 ?? 48 85 F6 74 ?? 48 8B 06 48 8B CE FF 50 ?? 84 C0 74 ?? 48 85 FF "
                                     "74 ?? 8B 47 60 44 8B C3 44 8B 8E ?? ?? 00 00 45 85 C9 74 ?? 4C 8B 56 ?? 41 8B C8 49 8B 14 CA 39 42 ?? 74 ?? 41 FF C0 "
                                     "45 3B C1 72 ?? EB ?? 38 9E ?? ?? 00 00 | "
                                     "49 8B 47 68 48 8B 48 40 48 8B 81 ?? ?? 00 00 48 8B 70 ?? 48 85 F6 0F 84 ?? ?? ?? ?? 48 8B 06 48 8B CE FF 50 ?? 84 C0 74 ?? 48 85 FF 74 ?? 8B 47 60 44 8B C3 44 8B 8E ?? ?? 00 00 45 85 C9 74 ?? 4C 8B 56 ?? 0F 1F 40 00 41 8B C8 49 8B 14 CA 39 42 ?? 74 ?? 41 FF C0 45 3B C1 72 ?? EB ?? 80 F9 01 75 ?? 84 C0 74 ?? 8B 05 ?? ?? ?? ?? 41 89 45 00 8B 05 ?? ?? ?? ?? 41 89 45 04 32 C0 E9 ?? ?? ?? ?? 38 9E ?? ?? 00 00";
    // a scene-change value (hub -> +0x1288 -> +0x1048 -> +0x38 -> float +0x288) above a limit: only a running sequence may speak
    const char* const kPatWhyScene = "48 8B 05 ?? ?? ?? ?? 4C 8B 40 20 49 8B 80 ?? ?? 00 00 48 8B 88 ?? ?? 00 00 48 8B 41 ?? C5 FA 10 80 ?? ?? 00 00 "
                                     "C5 F8 54 05 ?? ?? ?? ?? C5 F8 2F 05 ?? ?? ?? ?? 76 ?? 49 8B 88 ?? ?? 00 00 41 8B 80 ?? ?? 00 00 48 6B D0 ?? 48 03 D1";
    // the scripted-scene handles on the stage manager: exclusive (+0xA0, else +0x90) and the playing one (+0x2C0)
    const char* const kPatWhyStage = "41 F7 85 ?? ?? 00 00 FF FF FF 1F B8 ?? ?? 00 00 41 BE ?? ?? 00 00 44 0F 44 F0 4F 8B 34 2E 49 8B BD ?? ?? 00 00";
    // where the game takes the stage manager from (the field's entry 9: the character with the key at field +0x180 ->
    // part +0xA8 -> +0x18); checked inside that one routine only
    const char* const kPatFieldStageKey  = "44 8B 81 ?? ?? 00 00 48 8D 54 24";
    const char* const kPatFieldStagePart = "48 8B 48 68 48 8B 81 ?? ?? 00 00 48 8B 68 ??";
    // Field entry 9 on 2.07.03 looks up an object in a separate table, then
    // obtains its owner. Only follow this layout when both calls and the map agree.
    const char* const kPatStageTable = "48 8B 0D ?? ?? ?? ?? 48 8B 49 10 E8 ?? ?? ?? ?? 90";
    const char* const kPatStageOwner = "48 8D 54 24 ?? 48 8B 4C 24 ?? E8 ?? ?? ?? ?? 90 80 7C 24 ?? 00";
    const char* const kPatStageObject = "8B D7 48 8B 4D 08 E8 ?? ?? ?? ?? 48 8B F8 48 85 C0 74 ?? F6 40 5E 04";
    const char* const kPatStageBucket = "8B 89 88 00 00 00 85 C9 74 ?? 33 D2 41 8B C0 F7 F1 44 8B DA 33 D2 49 C1 E3 08 4D 03 9A 98 00 00 00";
    const char* const kPatStageRecord = "45 39 44 D3 08 75 ?? 41 8B 4C D3 0C 49 8B 82 A0 00 00 00 4C 8B 0C C8 45 39 41 04";
    const uint32_t kDayRecSize = 32;         // the game's time record: day, hour, minute, second, ms (u32 each), weekday, -, speed (u16), last update (u64)
    const uint64_t kGameDayCount = 75600000; // one day in the game's own time count (ms): the night (21:00 to 03:00) counts half
    const DWORD kWeatherHoldMs = 5000;       // a weather kind counts as begun / over once it has held for this long

    // ---- body temperature (re\inv\temp\FINDINGS.md, section D "Way 1": the stage only). UNCONFIRMED: read in the program's
    // code and data, not yet seen on the running game. The patterns are the ones in re\inv\temp\sig.py.
    const char* const kClsStatusPart = ".?AVClientStatusActorComponent@pa@@";
    const char* const kClsGoalCond   = ".?AVConditionData_GetElementalGoalStat@pa@@";   // the game's condition "elemental goal value"
    // in that condition (its table entry 21): the data root (player-side copy first), root +8 +0x10 +0xAA = the game's own index
    // of the Temperature status; character -> parts +0x68 -> status part +0x20 -> elemental block +0x20
    // (Steam build 26949954: the index list sits 8 bytes earlier, +0xA2, and a store before the parts is gone, so the parts,
    // the status slot and the block are read 5 bytes earlier, at +91 / +95 / +99)
    const char* const kPatTempGoal = "65 48 8B 04 25 58 00 00 00 48 8B 10 B9 ?? ?? ?? ?? 48 8B 05 ?? ?? ?? ?? 80 3C 11 00 48 0F 45 05 ?? ?? ?? ?? "
                                     "44 0F B6 45 ?? 48 8B 00 48 8B 50 ?? 48 8B 42 ?? 42 0F B7 BC 40 ?? ?? ?? ?? 48 8D 56 08 33 DB 48 85 F6 "
                                     "48 0F 44 D3 48 8B 12 48 8D 4C 24 ?? E8 ?? ?? ?? ?? 90 66 89 7C 24 ?? 48 8B 46 ?? 48 8B 48 ?? 48 8B 41 ?? "
                                     "48 8B 78 ?? 8B 40 ?? 48 8D 0C 40 48 8D 34 CF | "
                                     "65 48 8B 04 25 58 00 00 00 48 8B 10 B9 ?? ?? ?? ?? 48 8B 05 ?? ?? ?? ?? 80 3C 11 00 48 0F 45 05 ?? ?? ?? ?? "
                                     "44 0F B6 45 ?? 48 8B 00 48 8B 50 ?? 48 8B 7A ?? 42 0F B7 BC 47 ?? ?? ?? ?? 48 8D 56 08 33 DB 48 85 F6 "
                                     "48 0F 44 D3 48 8B 12 48 8D 4C 24 ?? E8 ?? ?? ?? ?? 90 48 8B 46 ?? 48 8B 48 ?? 48 8B 41 ?? "
                                     "48 8B 70 ?? 8B 40 ?? 48 8D 0C 40 4C 8D 34 CE";
    // "current elemental stage of a status kind": the status table look-up (call), the key in its record (+8), the
    // elemental block's sorted list of (u32 status key, u8 stage number) at +0x70 and its count at +0x78
    // (Steam build 26949954: the status table's global in the code, then the look-up the new way, the key at record +0: table +9,
    // call +13, count +36, list +40)
    const char* const kPatTempState = "48 8B D9 48 8D 4C 24 38 E8 ?? ?? ?? ?? 8B 40 08 8B 7B ?? 48 8B 5B ?? 45 33 C0 44 8D 4F FF 45 85 C9 78 | "
                                      "48 8B D9 0F B7 D2 48 8B 0D ?? ?? ?? ?? E8 ?? ?? ?? ?? 48 8B 15 ?? ?? ?? ?? 48 85 C0 48 0F 45 D0 8B 02 8B 7B ?? "
                                      "48 8B 5B ?? 45 33 C0 44 8D 4F FF 45 85 C9 78";
    // "name of an elemental stage number": the same data root, +8, +0x50 = the stage-name table, then the call to the look-up
    const char* const kPatTempNames = "48 8B 05 ?? ?? ?? ?? 42 80 3C 01 00 48 0F 45 05 ?? ?? ?? ?? 48 8B 00 48 8B 48 08 44 0F B6 C2 49 8B D3 48 8B 49 ?? E8";
    // inside that look-up (9 bytes in): the table's count (+0x80) and, right after the pattern, its list of names (+0x78)
    // (Steam build 26949954: the count +0x78 as a one-byte offset at +16, the list +0x70 read at +38)
    // (Steam build 27311695: count +0x88 and list +0x80, both as 4-byte offsets at +16 and +41 - the last alternative)
    const char* const kPatTempNameList = "4C 8B C9 45 33 D2 44 89 14 24 41 0F B6 C0 39 81 ?? ?? ?? ?? 73 ?? 48 8D 05 ?? ?? ?? ?? 48 89 02 EB ?? 41 0F B6 C8 49 8B 41 | "
                                         "4C 8B C9 45 33 D2 44 89 14 24 41 0F B6 C0 39 41 ?? 73 ?? 48 8D 05 ?? ?? ?? ?? 48 89 02 EB ?? 41 0F B6 C8 49 8B 41 | "
                                         "4C 8B C9 45 33 D2 44 89 14 24 41 0F B6 C0 39 81 ?? ?? ?? ?? 73 ?? 48 8D 05 ?? ?? ?? ?? 48 89 02 EB ?? 41 0F B6 C8 49 8B 81";
    const uint32_t kStatusTemperature = 1000014;   // the game's status key "Temperature"
    const uint32_t kTempMaxEntries = 16;     // a character's elemental stage list holds a few entries; a larger count is not believed
    const DWORD kTempHoldMs = 5000;          // a stage counts once it has held for this long

    // ---- Visione memories (re\inv\visione\FINDINGS.md). UNCONFIRMED: read in the program's code and the game's data, not
    // yet seen on the running game. Every memory scene switches the player into the special mode "ReadMemory" (key 102) or
    // "ReadMemory_NotMoveLimit" (109) for as long as it plays; the character's special-mode part lists the modes on now.
    const char* const kClsSpecialPart = ".?AVClientSpecialModeActorComponent@pa@@";
    const char* const kClsSpecialMgr  = ".?AVSpecialModeInfoManager@pa@@";
    // the game's "is this special mode started and complete" test for a main character (image+0x19A97D9): parts +0x68 ->
    // the special-mode part (slot +0x178) -> its table entry +0x148
    const char* const kPatSpecialSlot = "48 8B 47 68 48 8B 88 ?? ?? 00 00 48 8B 01 44 0F B6 C6 8B D3 FF 90 ?? ?? 00 00";
    // inside that entry (image+0x70EF20): the list of modes on (+0xE8, count +0xF0); each mode's u16 index into the mode table
    // at +0xC, through the table look-up (call); the "start complete" byte (+0x19). Checked in that routine only.
    const char* const kPatSpecialList  = "48 8B B9 ?? ?? 00 00 8B DA 8B 81 ?? ?? 00 00 48 8D 34 C7";
    // (Steam build 26949954: the mode table's global in the code (+6), the index +13, the look-up the new way (+14), the key
    // at record +0)
    const char* const kPatSpecialIndex = "48 8B 0F 48 83 C1 ?? E8 ?? ?? ?? ?? 39 58 08 74 ?? 48 83 C7 08 48 3B FE 75 | "
                                         "48 8B 07 48 8B 0D ?? ?? ?? ?? 0F B7 50 ?? E8 ?? ?? ?? ?? 48 8B 0D ?? ?? ?? ?? 48 85 C0 48 0F 45 C8 39 19 74 ?? "
                                         "48 83 C7 08 48 3B FE 75";
    const char* const kPatSpecialReady = "0F B6 40 ?? 48 83 C4 20 5F C3";
    // the mode table look-up it calls (image+0x57B590) is the game's usual table look-up (the same shape for every table): its
    // first bytes are compared, not searched for, and give the table's global: sub rsp,28h; movzx r8d,[rcx]; mov rcx,[global]
    const uint8_t kSpecialLookupHead[11] = {0x48, 0x83, 0xEC, 0x28, 0x44, 0x0F, 0xB7, 0x01, 0x48, 0x8B, 0x0D};
    // the part's table entry 40 (image+0x7089F0): two slots at +0x30 (0x18 bytes each: u16, 0xFFFF = empty; the handle of the
    // scene that switched the mode on at +8), compared with the stage manager's own scene (+0x48)
    const char* const kPatSpecialSlots = "48 8D 45 ?? 48 8D 48 ?? 48 3B C1 74 ?? BA FF FF 00 00 66 39 10 74 ?? 48 39 58 ?? 0F 85 ?? ?? ?? ?? 48 83 C0 ??";
    const char* const kPatStageCurrent = "48 8B 5F ?? F7 C3 FF FF FF 1F";
    // the stage manager's look-up of a scene by its handle (image+0x21C5750, called right after kPatWhyStage): its map's
    // count (+0x13C), records (+0x150; record: handle +8, scene +0x10), a scene going away (byte +0x15)
    const char* const kPatStageLookupCall = "49 8B BD ?? ?? 00 00 4C 8B 45 ?? 4D 8B 40 ?? 48 8D 54 24 ?? 49 8B CD E8";
    const char* const kPatStageMapCount   = "83 B9 ?? ?? 00 00 00 74 ?? BA 08 00 00 00 48 8D 4C 24 ?? E8 ?? ?? ?? ?? 44 8B D8 8B 8F ?? ?? 00 00";
    const char* const kPatStageMapRecs    = "48 8B 8F ?? ?? 00 00 48 8B 0C D1 48 39 41 ?? 74";
    const char* const kPatStageMapObj     = "48 C7 03 00 00 00 00 EB ?? 48 83 C1 ?? EB ?? 80 79 ?? 00";
    const uint32_t kVisioneModeKeys[2] = {102, 109};   // ReadMemory, ReadMemory_NotMoveLimit (the game's special mode table)
    const uint32_t kSpecialMaxModes = 16;    // a character has a few modes on at once; a larger count is not believed

    // Is a companion really with the player (0.7.11, re\inv\presence\FINDINGS.md; patterns from its sig.py, one match each in
    // build 2.05.00). The offsets sit in the patterns' own bytes, so a match means they are unchanged.
    // - in the world: the client actor's virtual-table entry 59 (0x1405DF1A0) is "byte +0xC2 set and byte +0xCF set"; the
    //   game's own "main mercenary summoned" check calls it on the summoned actor
    const char* const kPatActorInWorld = "80 B9 C2 00 00 00 00 75 03 32 C0 C3 0F B6 81 CF 00 00 00 C3";
    const uint32_t kActInWorldA = 0xC2, kActInWorldB = 0xCF;
    // - the position the game measures a line's distance with (getter 0x1405D8540): the transform part's x/height at +0xB4,
    //   z at +0xBC, 1000 m map squares (signed 16-bit) at +0xC0 (x) and +0xC2 (z); a parent block for a character attached to
    //   something (riding, carried): scale +0xD0 (3 floats), rotation +0xDC (x, y, z, w), offset +0xEC (3 floats), squares
    //   +0xF8 / +0xFA - plain = 1,1,1 / 0,0,0,1 / 0,0,0 / 0,0 (the game's test 0x1403E4880; the math 0x1405F0F70)
    const char* const kPatXformPos = "8B 81 BC 00 00 00 48 8B DA C5 FB 10 81 B4 00 00 00 C5 FB 10 89 F0 00 00 00 89 44 24 28 "
                                     "0F B7 81 C0 00 00 00 66 89 44 24 2C 0F B7 81 C2 00 00 00";
    const uint32_t kXfPos = 0xB4, kXfZ = 0xBC, kXfSquareX = 0xC0, kXfSquareZ = 0xC2;
    const uint32_t kXfScale = 0xD0, kXfRotation = 0xDC, kXfOffset = 0xEC, kXfParentSquares = 0xF8, kXfEnd = 0xFC;
    // - the line routine's distance (0x1405F1C0D): the listener's transform part (parts +0x1A0) through that getter, the map
    //   square number times a constant (1000.0)
    //   (Steam build 26949954 has a copy of these bytes in another routine: the first alternative adds the next instruction,
    //   which only the line routine has; it holds the second one whole, so wherever it is found the second is found too, there)
    const char* const kPatLineDist = "49 8B 4D 68 48 8D 54 24 38 48 8B 89 A0 01 00 00 E8 ?? ?? ?? ?? 0F BF 48 0E C5 F8 57 C0 "
                                     "C5 FA 2A C1 C5 FA 59 05 ?? ?? ?? ?? C5 7A 58 40 08 C5 7A 10 48 04 | "
                                     "49 8B 4D 68 48 8D 54 24 38 48 8B 89 A0 01 00 00 E8 ?? ?? ?? ?? 0F BF 48 0E C5 F8 57 C0 "
                                     "C5 FA 2A C1 C5 FA 59 05 ?? ?? ?? ?? C5 7A 58 40 08";
    // - the hearing range (0x1405F1E9F): a line's sound set-up (record +0x138) 0x28 -> setting A (30 m by default), 0x29 ->
    //   setting B (15 m), anything else -> setting C (10 m); the setting addresses are the instructions' operands
    const char* const kPatHearRange = "41 8B 45 10 83 F8 28 75 ?? C5 FA 10 05 ?? ?? ?? ?? EB ?? B9 29 00 00 00 C5 F9 6E C9 C5 F9 6E C0 "
                                      "C5 F9 76 D9 C5 FA 10 15 ?? ?? ?? ?? C5 FA 10 0D ?? ?? ?? ?? C4 E3 71 4A C2 30 49 39 75 18 75 ?? "
                                      "C5 FA 58 05 ?? ?? ?? ??";
    const float kHearDefault[3] = {30.0f, 15.0f, 10.0f};   // the settings' defaults, from the start-up code that registers them
    // - the party (0x1419A69B3, used by the game's IsInParty / CheckSameParty): the party part at parts +0x108 (class
    //   ClientPartyActorComponent), its party handle at +0x18; in a party when bit 41 of the handle is set
    const char* const kPatPartySlot = "48 8B 41 68 48 8B 88 08 01 00 00 48 85 C9 75 ?? 48 8D 05";
    const char* const kClsPartyPart = ".?AVClientPartyActorComponent@pa@@";
    const uint32_t kPartyHandle = 0x18;
    const uint64_t kPartyValidBit = 1ull << 41;
    // the user's rule (0.7.11): with you = in your current party, summoned (in the world) and within 80 m. The hold so a
    // companion does not flicker at the edge: joins at once, leaves only after being more than 5 m beyond (85 m) for 3 seconds
    const float kPresenceWithinM = 80.0f;
    const float kPresenceSlackM = 5.0f;
    const DWORD kPresenceLeaveMs = 3000;
    // a line is sent only while its speaker is within hearing range (from 0.7.12 CDBanter's own, the setting
    // hearingRangeMeters; else the game's for the line's kind); an automatic one waits this long (play time) for the speaker
    // to come near enough, then it is dropped, not counted as played
    const DWORD kTooFarWaitMs = 10000;

    // ---- (0.7.13) is a companion following you: the game's own "accompanying" test (0x141990980; its AI condition
    // CheckAccompany calls it; re\inv\presence\FINDINGS.md section 6, patterns in re\inv\fight\sig.py). A character's number is
    // its status part (+0x20) word +0x30. The main character with byte +0x96 set looks for itself in its own clan part; a
    // companion (kinds 4 to 6) in its owner's (the mercenary part +0x118, owner's key +0x18): the clan part (+0x110) holds a
    // list at +0xB8 of 32-byte items (the number in the first word), count +0xC0. Seen on the running game 2026-11-25: the
    // list empty while Oongka and Damiane stood 60 to 900 m away, in the world, in your party, not following.
    // (Steam build 27311695: other registers, character in rdi, counter in esi - the last alternative, read at the same places)
    const char* const kPatAccompany = "48 8B 46 68 48 8B 58 20 0F B7 5B 30 45 32 F6 80 FA 01 0F 85 ?? ?? ?? ?? 40 38 BE 96 00 00 00 0F 84 ?? ?? ?? ?? "
                                      "48 8D 56 08 48 85 F6 48 0F 44 D7 48 8B 12 48 8D 4D B8 E8 ?? ?? ?? ?? 90 48 89 75 C0 41 B8 01 00 00 00 "
                                      "44 89 45 B0 48 8B 46 68 48 8B 90 10 01 00 00 8B 8A C0 00 00 00 85 C9 74 ?? 48 8B 92 B8 00 00 00 0F 1F 00 "
                                      "8B C7 48 C1 E0 05 66 3B 1C 10 | "
                                      "48 8B 47 68 48 8B 58 20 0F B7 5B 30 45 32 F6 80 FA 01 0F 85 ?? ?? ?? ?? 40 38 B7 96 00 00 00 0F 84 ?? ?? ?? ?? 48 8D 57 08 48 85 FF 48 0F 44 D6 48 8B 12 48 8D 4D B8 E8 ?? ?? ?? ?? 90 48 89 7D C0 41 B8 01 00 00 00 44 89 45 B0 48 8B 47 68 48 8B 90 10 01 00 00 8B 8A C0 00 00 00 85 C9 74 ?? 48 8B 92 B8 00 00 00 0F 1F 00 8B C6 48 C1 E0 05 66 3B 1C 10";
    // (the same)
    const char* const kPatAccompanyOwner = "80 EA 04 80 FA 02 76 04 8B F7 EB ?? 48 8D 56 08 48 85 F6 48 0F 44 D7 48 8B 12 48 8D 4D 30 E8 ?? ?? ?? ?? 90 "
                                           "48 8B 46 68 48 8B 88 18 01 00 00 8B 71 18 | "
                                           "80 EA 04 80 FA 02 76 04 8B FE EB ?? 48 8D 57 08 48 85 FF 48 0F 44 D6 48 8B 12 48 8D 4D 30 E8 ?? ?? ?? ?? 90 48 8B 47 68 48 8B B8 18 01 00 00 8B 7F 18";
    // (Steam build 27311695) the accompanying test's second rule (0x141A53ED4): while a switch byte is set (switch +3, read twice:
    // +40), whether a character has an owner comes from its record in the character table (global +14, looked up by the character's
    // number through the usual table look-up, call +18; a stand-in record when there is none, +26): the word +0xA6 (+54), 0xFFFF = no
    // owner. Kinds 1 (other than the main character), 3 to 6, 8 and 9 take that rule; with the switch off the test is as before.
    // Looked for only inside the accompanying routine.
    const char* const kPatAccompanyInfo = "40 38 35 ?? ?? ?? ?? 74 ?? 8B D3 48 8B 0D ?? ?? ?? ?? E8 ?? ?? ?? ?? 48 8B 0D ?? ?? ?? ?? 48 85 C0 48 0F 45 C8 "
                                          "40 38 35 ?? ?? ?? ?? 74 ?? B8 FF FF 00 00 66 39 81 ?? ?? 00 00 74";
    const char* const kClsClanPart = ".?AVClientMercenaryClanActorComponent@pa@@";
    const char* const kClsMercPart = ".?AVClientMercenaryActorComponent@pa@@";
    const uint32_t kAccompanyMaxItems = 64;  // a leader has a few companions along; a larger count is not believed
    // a companion whose position reads as exactly yours (within 5 cm) stands on the spot the game parks a character it has not
    // placed (seen after a load in 0.7.12: Oongka "0 m away" while not summoned): not a place, so away unless it follows you
    const float kSameSpotM = 0.05f;

    // ---- (0.7.13) fights. The game's in-battle test for a character (0x1419908F0 -> the target part's test 0x142462D00) asks the
    // character's virtual-table entry 49 with 5 (0x1405DABF0: "byte +0xC8 is not 0"); when yes (Kliff on the running game:
    // +0xC8 = 1 or 2) the answer is NOT the byte +0x164 CDBanter read up to 0.7.12 but: its AI (parts +0x58 -> +0x50 -> byte +0x40)
    // is not calm (3), and one of the target lists is not empty (counts at target part +0x128, +0xA0, +0xB0, +0xC0; the game's
    // own boss check takes the enemies' keys from the lists at +0x98, +0xA8, +0xB8). That is why 0.7.12 never saw a fight.
    const char* const kPatBattleLists = "48 8B 43 08 48 8B 48 68 48 8B 41 58 48 85 C0 74 ?? 48 8B 40 50 80 78 40 03 74 ?? 32 C0 3C 01 74 ?? 0F B6 C8 "
                                        "48 03 C9 83 BC CB 28 01 00 00 00 75 ?? FE C0 3C 02 72 ?? 32 C9 80 F9 03 74 ?? 0F B6 C1 48 83 C0 0A 48 03 C0 "
                                        "83 3C C3 00 75";
    const char* const kPatRoleByte = "0F B6 81 C8 00 00 00 80 FA 05 75 06 84 C0 0F 95 C0 C3";
    const uint32_t kRoleEntry = 0x188;       // the virtual-table entry the test calls (in kPatBattleB's own bytes, checked)
    // the second signal: a character near you (within 40 m) that the game's own test puts in a fight and whose target lists hold
    // you. Looked for once a second (it walks the character list).
    const float kFightNearM = 40.0f;
    const DWORD kEnemyEveryMs = 1000;
}

// How this game build keeps its data tables (0.8.1). The defaults are the earlier builds' layout; ResolveInfoLayout switches
// to the 2.06 one when the game's code shows it.
struct InfoLayout
{
    bool onDemand = false;       // 2.06: records made on demand, the keys in the entries
    bool ok = true;              // false: the build's tables could not be pinned down - none is read
    uint32_t count = layout::kInfoCount, entries = layout::kInfoIndexTab, entrySize = 24, entryRec = 8;
    uint32_t recKey = layout::kInfoRecKey;   // the key inside a record (earlier builds; in 2.06 the key is read from the entry, +0)
    uint32_t keyMap = layout::kInfoBuckets;  // bucket count; buckets +0x10, records +0x18
    uint32_t regionParent = layout::kRegionParent;
    uintptr_t regionGlobal = 0;  // 2.06: the region table's global, from the parent walk (else found by FindGlobalOf)
};
static InfoLayout g_info;

struct SenseApi
{
    bool pet = false, bounty = false;
    uintptr_t interactionGlobal = 0, vtInteraction = 0, vtInteractionTable = 0;
    bool resolved = false;
    bool floor = false, inspect = false, battle = false, region = false, story = false, knowledge = false, clock = false;
    // the story tables in the quest manager (bucket count, entry count, buckets, records), read from the game's own code (kPatQuestDone,
    // kPatMissionDone): layout::kQuestTab / kMissionTab up to 2.0.6.01, 8 bytes earlier in Steam build 27311695
    uint32_t questTab[4] = {}, missionTab[4] = {};
    uintptr_t vtTransformSync = 0, vtRegionMgr = 0, vtQuestPart = 0, vtQuestMgr = 0, vtKnowPart = 0, vtKnowMgr = 0;
    uintptr_t regionMgrGlobal = 0, knowMgrGlobal = 0;   // found later, once the game has made its tables
    uintptr_t scanLo = 0, scanHi = 0;                   // the stretch of the game's globals searched for them
    // time of day and weather (both on the current field)
    bool daytime = false, weather = false;
    uintptr_t vtField = 0, vtFieldTable = 0;
    uint32_t rootFieldOff = 0, fieldIndexOff = 0, stillOff = 0, weatherOff = 0;
    uint8_t fixedFlagOff = 0, fixedTimeOff = 0;
    uintptr_t fieldTableGlobal = 0, dayRecord = 0, dayOffset = 0, msBase = 0, msMicro = 0;
    int gameNightFrom = -1, gameNightTo = -1;           // hours of the game's own "is it night" test, -1 = not found
    // what the game's line routine checks, for naming a refusal
    bool whyGroup = false, whyScene = false, whyStage = false, fieldStage = false;
    uint32_t grpObj = 0, grpPtr = 0, grpList = 0, grpCount = 0, grpKey = 0, grpFlag = 0;
    uint32_t sceneA = 0, sceneB = 0, sceneC = 0, sceneValue = 0, seqList = 0, seqCount = 0, seqItem = 0;
    uintptr_t sceneLimitAt = 0;
    uint32_t stageExclA = 0, stageExclB = 0, stagePlaying = 0;
    uint32_t fieldStageKeyOff = 0, stagePartSlot = 0, stageMgrOff = 0;
    uintptr_t stageTableGlobal = 0;
    // body temperature: the route, from the program (checked at start); the game's tables, checked once they can be read
    bool temperature = false;
    int tempTables = 0;                      // 0 not checked yet, 1 they check out, -1 they do not (tempWhy says why)
    char tempWhy[160] = "";
    uintptr_t vtStatusPart = 0, tempRoot = 0, tempInfoGlobal = 0;
    uint32_t tempRootA = 0, tempRootB = 0, tempIndexOff = 0, tempStatusSlot = 0, tempBlockOff = 0, tempStateList = 0, tempStateCount = 0;
    uint32_t tempInfoKeyOff = 0, tempNamesOff = 0, tempNamesList = 0, tempNamesCount = 0;
    uint8_t tempNumber[kTempStageCount] = {};   // the game's number for each of CDBanter's stages (kTempStages), from its name table
    // Visione memories: the route, from the program (checked at start); the game's mode table, checked once it can be read
    bool visione = false;
    int visTables = 0;                       // 0 not checked yet, 1 the two modes were found in the game's table, -1 they were not
    int visIndex[2] = {-1, -1};              // the game's index of ReadMemory and ReadMemory_NotMoveLimit in its mode table
    uintptr_t vtSpecialPart = 0, vtSpecialMgr = 0, specialGlobal = 0;
    uint32_t spSlot = 0, spList = 0, spCount = 0, spIndex = 0, spReady = 0, spSlots = 0, spSlotSpan = 0, spSlotHandle = 0, spSlotStride = 0;
    uint32_t stageCurrent = 0, stageMapCount = 0, stageMapRecs = 0, stageMapHandle = 0, stageMapObj = 0;
    bool stageMap = false;                   // a scene can be looked up by its handle (to tell which memory plays)
    // is a companion with the player (0.7.11): the route checked at start; the transform part's slot, the map square size,
    // the game's three hearing-range settings (sound set-up 0x28, 0x29, anything else)
    bool presence = false;
    uint32_t xfSlot = 0;
    float squareSize = 0;
    uintptr_t hearAt[3] = {};
    bool party = false;                      // the party part can be found (its slot and class)
    uint32_t partySlot = 0;
    uintptr_t vtPartyPart = 0;
    // (0.7.13) following you: the game's accompanying test (offsets from its patterns)
    bool accompany = false;
    uint32_t acStatusSlot = 0, acIndex = 0, acSelfByte = 0, acClanSlot = 0, acList = 0, acCount = 0, acItem = 0, acMercSlot = 0, acOwner = 0;
    uint8_t acKindFrom = 0, acKindSpan = 0;
    uintptr_t vtClanPart = 0, vtMercPart = 0;
    // (Steam build 27311695) the test's second rule: the switch, the character table, its stand-in record, the owner word in a record
    bool acInfo = false;
    uintptr_t acSwitch = 0, acInfoGlobal = 0, acInfoDefault = 0;
    uint32_t acInfoOwner = 0;
    // (0.7.13) fights: the whole of the game's in-battle test (the role answer, the AI's calm state, the target lists)
    bool battleFull = false;
    uintptr_t roleFn = 0;                    // the character's virtual-table entry the test asks (0x1405DABF0)
    uint32_t roleOff = 0, aiSlot = 0, aiStateObj = 0, aiStateByte = 0, listA = 0, listB = 0;
    uint8_t aiCalm = 0;
};
static SenseApi g_sense;
static DWORD g_tempCheckAt = 0;              // when the game's tables were last looked at for the body temperature (0 = due now)

// A pattern of this file (alternatives "old | new" allowed, line.inc CountAlternatives) must match exactly once; `which` gets
// the alternative that decided (0 = the first), for a reader whose places differ between game builds.
static bool OnePattern(const Section& code, const char* name, const char* sig, uintptr_t* where = nullptr, int* which = nullptr)
{
    uintptr_t at = 0;
    int k = 0;
    const int n = CountAlternatives(code, sig, &at, &k);
    if (n != 1) Log("situation: pattern '%s' found %d time(s) - need exactly one", name, n);
    if (where) *where = n == 1 ? at : 0;
    if (which) *which = k;
    return n == 1;
}

// A class's table by its name. `named` (optional) tells whether the program holds the name at all; when it does not (Steam build
// 27311695), the caller takes the class's route through the game's code (noname.inc) - and only then.
static uintptr_t ClassTable(const char* mangled, bool* named = nullptr)
{
    std::vector<uintptr_t> vt = FindVtables(mangled, named);
    return vt.empty() ? 0 : vt[0];
}

// noname.inc (included after this file): the routes through the game's code for a class whose name the program does not hold
static uintptr_t NoNamePartClass(uint32_t slot, const char* what);
static uintptr_t NoNameSpecialPart();
static uintptr_t NoNameInfoClass(uintptr_t global, const char* what);
static uintptr_t NoNameKnowledgeGlobal(uintptr_t vtKnowPart);
static uintptr_t NoNameQuestManager(uintptr_t vtQuestPart);
static uintptr_t NoNameField();
static uintptr_t NoNameWeatherRoutine();
static uintptr_t NoNameGoalRoutine(uintptr_t pGoal);

// The address an instruction's 4-byte relative field points at: the field sits `disp` bytes into the match, the
// instruction ends `end` bytes into it.
static uintptr_t RipTarget(uintptr_t at, int disp, int end)
{
    int32_t rel = 0;
    return at && Rd(at + disp, rel) ? at + end + rel : 0;
}

// Where a pattern sits in the first `span` bytes of a routine (following a first jump), or 0. Alternatives as in OnePattern.
static uintptr_t FindIn(uintptr_t fn, size_t span, const char* sig, int* which = nullptr)
{
    fn = FollowJump(fn);
    if (!InImage(fn)) return 0;
    std::vector<uint8_t> buf(span);
    if (!ReadMem(fn, buf.data(), span)) return 0;
    const int at = FindUniqueAlternatives(buf, sig, which);
    return at >= 0 ? fn + at : 0;
}

// (0.8.1) Is fn one of the game's table look-ups of the 2.06 shape (kPatInfoLookup)? Its start must match, and an entry whose
// record is there already must be handed back from where the start says entries are. Gives the count's place, the entries'
// and the record's place in an entry; 0 when not.
static uintptr_t InfoLookupShape(uintptr_t fn, uint32_t* count, uint32_t* entries, uint32_t* rec)
{
    fn = FollowJump(fn);
    if (!InImage(fn) || FindIn(fn, 0x50, layout::kPatInfoLookup) != fn) return 0;
    const uintptr_t loaded = FindIn(fn, 0x140, layout::kPatInfoLookupRec);
    uint8_t c = 0, e = 0, r = 0;
    if (!loaded || !Rd(fn + 27, c) || !Rd(fn + 69, e) || !Rd(loaded + 3, r)) return 0;
    *count = c;
    *entries = e;
    *rec = r;
    return fn;
}

// The same, and it agrees with the layout found at start-up (a look-up a pattern of another group leads to).
static bool IsInfoLookup(uintptr_t fn)
{
    uint32_t c = 0, e = 0, r = 0;
    return g_info.onDemand && g_info.ok && InfoLookupShape(fn, &c, &e, &r) && c == g_info.count && e == g_info.entries && r == g_info.entryRec;
}

// (0.8.1) Which way this game build keeps its data tables. Steam build 26949954 ("2.06") is recognised by the game's own "is this
// region inside that one" walk (kPatRegionParent): the look-up it calls must be of the new shape and gives the count, the
// entries and the record's place; the walk itself gives the region record's parent and the region table's global. Not there at
// all: the earlier builds' layout, as up to 0.8.0. There but not as expected: no table is read (the groups that need one say so).
static void ResolveInfoLayout(const Section& code)
{
    g_info = InfoLayout();
    uintptr_t at = 0;
    const int n = CountAlternatives(code, layout::kPatRegionParent, &at);
    if (n == 0)
    {
        Log("situation: the game's data tables are laid out as up to Steam build 26776744 (an index of records at +0x%X, count +0x%X, "
            "the key in the record +0x%X)", g_info.entries, g_info.count, g_info.recKey);
        return;
    }
    InfoLayout a;
    a.onDemand = true;
    a.ok = false;
    const char* why = nullptr;
    uint8_t p1 = 0, p2 = 0, p3 = 0;
    uint32_t count = 0, entries = 0, rec = 0;
    if (n != 1) why = "the game's region walk was found more than once";
    else
    {
        Rd(at + 8, p1);
        Rd(at + 17, p2);
        Rd(at + 51, p3);
        a.regionGlobal = RipTarget(at, 25, 29);
        if (!InfoLookupShape(CallTarget(at + 29), &count, &entries, &rec)) why = "the table look-up the region walk calls looks different";
        else if (!p1 || p1 != p2 || p1 != p3 || (p1 & 1) || p1 > 0x80) why = "the region record's parent is read differently";
        else if (!count || (count & 3) || !entries || (entries & 7) || count == entries || !rec || (rec & 7) || rec + 8 > 48)
            why = "the table look-up reads its entries from unexpected places";
        else if (!InImage(a.regionGlobal)) why = "the region table's global falls outside the game";
    }
    if (why)
    {
        g_info = a;
        Log("situation: the game's data tables are made on demand (Steam build 26949954 and later) but CANNOT be read: %s - regions, "
            "knowledge, Visione memories, body temperature and a field's own time of day are off", why);
        return;
    }
    a.count = count;
    a.entries = entries;
    a.entrySize = 48;
    a.entryRec = rec;
    a.recKey = 0;
    a.keyMap = layout::kInfoKeyMap2;
    {
        // (Steam build 27311695) the key map moved 0x10 further on: read from the key look-up the game's show routine starts with. 2.06 and
        // 2.0.6.01 keep 0x48 whatever it says (their proven path); any other build takes what the code says, 0x48 when the look-up is not there
        const uintptr_t km = FindIn(g.fnShow, 0x80, layout::kPatInfoKeyMapAt);
        uint8_t c = 0, bc = 0, bk = 0;
        const bool read = km && Rd(km + 13, c) && Rd(km + 19, bc) && Rd(km + 43, bk) && c == bc + 4 && bk == bc + 0x10 && !(bc & 7);
        const bool older = g_timestamp == layout::kBuild26949954 || g_timestamp == layout::kBuild27031466;
        if (read && !older) a.keyMap = bc;
        if (read && a.keyMap != bc)
            Log("situation: the key look-up at the start of the game's show routine reads a key map at +0x%X; this build keeps +0x%X (as up to 0.4.0)", bc,
                a.keyMap);
    }
    a.regionParent = p1;
    a.ok = true;
    g_info = a;
    Log("situation: the game's data tables are made on demand (as from Steam build 26949954): 48-byte entries at +0x%X (count +0x%X), "
        "the key in the entry, the record at entry +0x%X while the game keeps it; the key map at +0x%X; a region's parent at record +0x%X; "
        "the region table at image+0x%llX", a.entries, a.count, a.entryRec, a.keyMap, a.regionParent, (unsigned long long)(a.regionGlobal - g_base));
}

// The current field (the big map the player is on), or 0.
static uintptr_t CurrentField()
{
    if (!g_sense.vtField || !g_line.ready) return 0;
    const uintptr_t root = FRdPtr(g_line.mgrGlobal);
    const uintptr_t holder = IsPtr(root) ? FRdPtr(root + g_sense.rootFieldOff) : 0;
    const uintptr_t field = IsPtr(holder) ? FRdPtr(holder) : 0;
    return IsPtr(field) && FRdPtr(field) == g_sense.vtField ? field : 0;
}

// Finds what reading the time of day and the weather needs. Every step is checked; a step that fails switches
// off only its own group (time of day, weather), with the reason in the log.
static void ResolveDayAndWeather(const Section& code, SenseApi& a)
{
    auto no = [](const char* what) { Log("situation: time of day / weather: %s", what); return false; };
    bool namedField = true, namedTable = true;
    a.vtField = ClassTable(layout::kClsField, &namedField);
    a.vtFieldTable = ClassTable(layout::kClsFieldTable, &namedTable);
    if (!namedField) a.vtField = NoNameField();
    uintptr_t pField = 0, pFixed = 0, pBase = 0, pMs = 0, pBits = 0;
    bool field = g_line.ready && a.vtField && OnePattern(code, "the current field", layout::kPatDayField, &pField);
    if (field)
    {
        a.rootFieldOff = Rd32(pField + 10);
        if (RipTarget(pField, 3, 7) != g_line.mgrGlobal || !a.rootFieldOff || a.rootFieldOff > 0x10000)
            field = no("the current field does not hang under the root object the dialogue manager hangs under");
    }
    // ---- weather: the field's weather bits, and the game's names for them in the order CDBanter knows
    bool weather = field && OnePattern(code, "weather bits", layout::kPatWeatherBits, &pBits);
    if (weather)
    {
        a.weatherOff = Rd32(pBits + 2);
        if (a.weatherOff != Rd32(pBits + 57) || !a.weatherOff || a.weatherOff > 0x10000) weather = no("the weather routine looks different");
    }
    if (weather)
    {
        // the condition's routine: its class's entry 14, or (no class names) the routine that reads Crimson Dialogue's weather names
        bool named = true;
        const uintptr_t vt = ClassTable(layout::kClsWeatherIs, &named);
        const uintptr_t fn = !named ? NoNameWeatherRoutine() : vt ? RdPtr(vt + 14 * 8) : 0;
        const uintptr_t at = fn ? FindIn(fn, 0x180, layout::kPatWeatherNames) : 0;
        const uintptr_t atCount = fn ? FindIn(fn, 0x180, layout::kPatWeatherCount) : 0;
        uint8_t count = 0;
        int32_t rva = 0;
        if (!at || !atCount || !Rd(atCount + 6, count) || !Rd(at + 7, rva) || count != kWeatherKindCount || !InImage(g_base + (uint32_t)rva))
            weather = no("the game's list of weather names was not found where expected");
        for (int i = 0; weather && i < kWeatherKindCount; ++i)
        {
            char name[24] = {};
            const uintptr_t s = RdPtr(g_base + (uint32_t)rva + 8 * i);
            if (!InImage(s) || !ReadMem(s, name, sizeof(name) - 1) || strcmp(name, kWeatherKinds[i].game)) weather = no("the game's weather names differ from the ones Crimson Dialogue knows");
        }
    }
    // ---- time of day
    int wFixed = 0;
    bool day = field && OnePattern(code, "clock (fixed time of a field)", layout::kPatDayFixed, &pFixed, &wFixed) &&
               OnePattern(code, "clock (stored time)", layout::kPatDayBase, &pBase) && OnePattern(code, "clock (milliseconds)", layout::kPatDayMs, &pMs);
    if (day)
    {
        uint8_t vslot = 0;
        Rd(pFixed + 16, vslot);
        const uintptr_t getIndex = vslot && !(vslot & 7) ? FindIn(RdPtr(a.vtField + vslot), 0x10, layout::kPatFieldIndex) : 0;
        a.fieldIndexOff = getIndex ? Rd32(getIndex + 3) : 0;
        if (wFixed == 0)
        {
            Rd(pFixed + 41, a.fixedFlagOff);
            Rd(pFixed + 59, a.fixedTimeOff);
            const uintptr_t lookup = g_info.onDemand ? 0 : FindIn(RipTarget(pFixed, 35, 39), 0x30, layout::kPatFieldLookup);
            a.fieldTableGlobal = lookup ? RipTarget(lookup, 11, 15) : 0;
        }
        else
        {
            // (0.8.1, Steam build 26949954) the field table's global in the code, both look-ups of the new shape, the same table
            Rd(pFixed + 58, a.fixedFlagOff);
            Rd(pFixed + 100, a.fixedTimeOff);
            const uintptr_t table = RipTarget(pFixed, 33, 37);
            const bool same = RipTarget(pFixed, 70, 74) == table && CallTarget(pFixed + 74) == CallTarget(pFixed + 37);
            a.fieldTableGlobal = same && IsInfoLookup(CallTarget(pFixed + 37)) ? table : 0;
        }
        if (!namedTable) a.vtFieldTable = NoNameInfoClass(a.fieldTableGlobal, "the field table");
        a.dayRecord = RipTarget(pBase, 39, 43);
        a.stillOff = Rd32(pBase + 45);
        a.dayOffset = RipTarget(pBase, 67, 71);
        a.msBase = RipTarget(pMs, 35, 39);
        a.msMicro = RipTarget(pMs, 47, 51);
        if (!a.fieldIndexOff || a.fieldIndexOff > 0x10000) day = no("the field's 'which field' answer looks different");
        else if (!a.fieldTableGlobal || !InImage(a.fieldTableGlobal) || !a.vtFieldTable) day = no("the field table was not found");
        else if (RipTarget(pBase, 83, 87) != pMs) day = no("the clock does not use the millisecond counter Crimson Dialogue knows");
        else if (!InImage(a.dayRecord) || !InImage(a.dayOffset) || !InImage(a.msBase) || !InImage(a.msMicro) || !a.stillOff || a.stillOff > 0x10000)
            day = no("an address of the clock falls outside the game");
    }
    // the game's own night hours (only compared with CDBanter's, see CONTRACT.md). Without class names (Steam build 27311695) its routine
    // sits in the protected code section the plugin does not search: not read (it is used for this log line only)
    bool namedNight = true;
    if (const uintptr_t vt = ClassTable(layout::kClsNightIs, &namedNight))
        if (const uintptr_t at = FindIn(RdPtr(vt + 21 * 8), 0x80, layout::kPatNightHours))
        {
            int8_t sub = 0;
            uint8_t span = 0;
            if (Rd(at + 6, sub) && Rd(at + 9, span) && sub < 0 && -sub + span < 24)
            {
                a.gameNightTo = -sub;                  // hours from..from+span are day for the game; the rest is night
                a.gameNightFrom = -sub + span + 1;
            }
        }
    if (!namedNight) Log("situation: the game's own night hours are not read in this game version (no class names; used for the log only)");
    // ---- what the game's line routine checks, for naming a refusal (each part on its own)
    uintptr_t at = 0;
    int wGroup = 0;
    if (OnePattern(code, "refusal: group", layout::kPatWhyGroup, &at, &wGroup))
    {
        // (Steam build 27311695, the last alternative: the count, list, key and flag at other places of the match)
        const bool moved = wGroup == 1;
        a.grpObj = Rd32(at + 11);
        uint8_t b = 0;
        Rd(at + 18, b); a.grpPtr = b;
        a.grpCount = Rd32(at + (moved ? 55 : 51));
        Rd(at + (moved ? 67 : 63), b); a.grpList = b;
        Rd(at + (moved ? 81 : 73), b); a.grpKey = b;
        a.grpFlag = Rd32(at + (moved ? 132 : 88));
        a.whyGroup = a.grpObj && a.grpObj < 0x10000 && a.grpCount < 0x10000 && a.grpFlag < 0x10000;
    }
    if (OnePattern(code, "refusal: scene change", layout::kPatWhyScene, &at) && RipTarget(at, 3, 7) == g_line.mgrGlobal)
    {
        uint8_t b = 0;
        a.sceneA = Rd32(at + 14);
        a.sceneB = Rd32(at + 21);
        Rd(at + 28, b); a.sceneC = b;
        a.sceneValue = Rd32(at + 33);
        a.sceneLimitAt = RipTarget(at, 49, 53);
        a.seqList = Rd32(at + 58);
        a.seqCount = Rd32(at + 65);
        Rd(at + 72, b); a.seqItem = b;
        a.whyScene = InImage(a.sceneLimitAt) && a.seqItem >= 0x20 && a.sceneA < 0x10000 && a.sceneB < 0x10000 && a.seqList < 0x10000;
    }
    if (OnePattern(code, "refusal: scripted scene", layout::kPatWhyStage, &at))
    {
        a.stageExclA = Rd32(at + 3);
        a.stageExclB = Rd32(at + 12);
        a.stagePlaying = Rd32(at + 33);
        a.whyStage = a.stageExclA == Rd32(at + 18) && a.stagePlaying && a.stagePlaying < 0x10000;
    }
    if (a.vtField)
    {
        const uintptr_t fn = RdPtr(a.vtField + 9 * 8);
        const uintptr_t key = FindIn(fn, 0x40, layout::kPatFieldStageKey);
        const uintptr_t part = FindIn(fn, 0x90, layout::kPatFieldStagePart);
        uint8_t b = 0;
        a.fieldStageKeyOff = key ? Rd32(key + 3) : 0;
        a.stagePartSlot = part ? Rd32(part + 7) : 0;
        if (part && Rd(part + 14, b)) a.stageMgrOff = b;
        a.fieldStage = a.whyStage && a.fieldStageKeyOff && a.fieldStageKeyOff < 0x10000 && a.stagePartSlot && a.stagePartSlot < 0x1000 && a.stageMgrOff;
        if (a.fieldStage && g.offComps == 0x68)
        {
            const uintptr_t table = FindIn(fn, 0x48, layout::kPatStageTable);
            const uintptr_t owner = FindIn(fn, 0x80, layout::kPatStageOwner);
            const uintptr_t lookup = table ? CallTarget(table + 11) : 0;
            const uintptr_t getOwner = owner ? CallTarget(owner + 10) : 0;
            const uintptr_t obj = InImage(lookup) ? FindIn(lookup, 0x180, layout::kPatStageObject) : 0;
            const uintptr_t bucket = obj ? CallTarget(obj + 6) : 0;
            const uintptr_t root = RipTarget(table, 3, 7);
            if (table > key && table < owner && owner < part && InImage(root) && InImage(getOwner) && InImage(bucket) &&
                FindIn(lookup, 0x80, "25 00 00 00 30 3D 00 00 00 10") &&
                FindIn(getOwner, 0x40, "48 8B B9 D0 00 00 00 48 85 FF") &&
                FindIn(bucket, 0x80, layout::kPatStageBucket) && FindIn(bucket, 0x80, layout::kPatStageRecord) &&
                FindIn(bucket, 0x80, "49 8D 41 08 48 85 C0 74 ?? 48 8B 00"))
                a.stageTableGlobal = root;
        }
    }
    Log("situation: field scene owner: %s", a.stageTableGlobal ? "dedicated table verified" : "using character fallback");
    Log("situation: naming the game's refusals: group %s, scene change %s, scripted scene %s (through the field %s)", a.whyGroup ? "yes" : "NO",
        a.whyScene ? "yes" : "NO", a.whyStage ? "yes" : "NO", a.fieldStage ? "yes" : "NO");
    a.daytime = day;
    a.weather = weather;
    Log("situation: time of day %s, weather %s; the game's own night is %02d:00 to %02d:00 (Crimson Dialogue's night: %02d:00 to %02d:00)",
        day ? "can be read" : "CANNOT be read", weather ? "can be read" : "CANNOT be read", a.gameNightFrom, a.gameNightTo,
        kDayPhases[kDayPhaseCount - 1].from / 60, kDayPhases[kDayPhaseCount - 1].to / 60);
}

// Finds what reading the body temperature needs (re\inv\temp\FINDINGS.md, section D, way 1: the stage of the steered
// character). Four patterns, each exactly once, and everything they give checked against what the plugin already knows. When
// a check fails the temperature is "not available": the reason goes to the log and nothing that depends on it ever fires. The
// game's own tables (the stage names, the Temperature status) can only be checked once the game has made them: TempTablesCheck.
static void ResolveTemperature(const Section& code, SenseApi& a)
{
    const char* why = nullptr;
    auto no = [&](const char* w) {
        if (!why) why = w;
        return false;
    };
    uintptr_t pGoal = 0, pState = 0, pNames = 0, pList = 0;
    int wGoal = 0, wState = 0, wList = 0;    // (0.8.1) which alternative: 1 = Steam build 26949954, its places differ (sense.inc layout)
    bool namedStatus = true, namedGoal = true;
    a.vtStatusPart = ClassTable(layout::kClsStatusPart, &namedStatus);
    if (!namedStatus) a.vtStatusPart = NoNamePartClass(layout::kCompStatus, "the status part");
    bool ok = OnePattern(code, "body temperature (goal condition)", layout::kPatTempGoal, &pGoal, &wGoal);
    ok = OnePattern(code, "body temperature (stage of a status)", layout::kPatTempState, &pState, &wState) && ok;
    ok = OnePattern(code, "body temperature (stage names)", layout::kPatTempNames, &pNames) && ok;
    ok = OnePattern(code, "body temperature (stage name list)", layout::kPatTempNameList, &pList, &wList) && ok;
    if (ok && !g_info.ok) no("the game's data tables cannot be read in this game version"), ok = false;
    if (!ok) no("a pattern of its route was not found exactly once in this game version");
    else if (!a.vtStatusPart) ok = no("the class of a character's status part was not found");
    uintptr_t rootServer = 0;
    if (ok)
    {
        uint8_t rootA = 0, rootB = 0, parts = 0, slot = 0, blk = 0;
        a.tempRoot = RipTarget(pGoal, 20, 24);
        rootServer = RipTarget(pGoal, 32, 36);
        Rd(pGoal + 47, rootA);
        Rd(pGoal + 51, rootB);
        a.tempIndexOff = Rd32(pGoal + 57);
        const int shift = wGoal == 0 ? 0 : -5;   // Steam build 26949954: a 5-byte store before these is gone
        Rd(pGoal + 96 + shift, parts);
        Rd(pGoal + 100 + shift, slot);
        Rd(pGoal + 104 + shift, blk);
        a.tempRootA = rootA;
        a.tempRootB = rootB;
        a.tempStatusSlot = slot;
        a.tempBlockOff = blk;
        // the pattern must sit in the game's own condition "elemental goal value" (entry 21 of its class's table)
        const uintptr_t vt = ClassTable(layout::kClsGoalCond, &namedGoal);
        const uintptr_t fn = !namedGoal ? NoNameGoalRoutine(pGoal) : vt ? FollowJump(RdPtr(vt + 21 * 8)) : 0;
        if (!InImage(fn) || pGoal < fn || pGoal - fn > 0x100) ok = no("its first pattern is not inside the game's condition 'elemental goal value'");
        else if (!InImage(a.tempRoot) || !InImage(rootServer) || a.tempRoot == rootServer) ok = no("the game's data root falls outside the game");
        else if (parts != g.offComps || slot != layout::kCompStatus) ok = no("a character's parts are reached differently from the way Crimson Dialogue reads them");
        else if (!rootA || !rootB || !blk || (rootA & 7) || (rootB & 7) || (blk & 7) || !a.tempIndexOff || a.tempIndexOff > 0x1000 || (a.tempIndexOff & 1))
            ok = no("an offset on its route looks wrong");
    }
    if (ok)
    {
        // the stage routine: the status table it looks the record up in (a look-up of the same shape as the field table's),
        // the key in that record, the stage list and its count
        uint8_t keyOff = 0, cnt = 0, lst = 0;
        if (wState == 0)
        {
            Rd(pState + 15, keyOff);
            Rd(pState + 18, cnt);
            Rd(pState + 22, lst);
            const uintptr_t lookup = g_info.onDemand ? 0 : FindIn(RipTarget(pState, 9, 13), 0x30, layout::kPatFieldLookup);
            a.tempInfoGlobal = lookup ? RipTarget(lookup, 11, 15) : 0;
        }
        else
        {
            // (0.8.1, Steam build 26949954) the status table's global in the code, a look-up of the new shape, the key at record +0
            keyOff = 0;
            Rd(pState + 36, cnt);
            Rd(pState + 40, lst);
            a.tempInfoGlobal = IsInfoLookup(CallTarget(pState + 13)) ? RipTarget(pState, 9, 13) : 0;
        }
        a.tempInfoKeyOff = keyOff;
        a.tempStateCount = cnt;
        a.tempStateList = lst;
        if (!InImage(a.tempInfoGlobal)) ok = no("the game's status table was not found");
        else if (keyOff != g_info.recKey || !cnt || !lst || cnt == lst || (lst & 7)) ok = no("the game's routine for a character's elemental stage looks different");
    }
    if (ok)
    {
        // the stage-name look-up: the same data root (both copies), the name table, the look-up's count and list
        uint8_t namesOff = 0, listOff = 0, countOff = 0;
        Rd(pNames + 37, namesOff);
        const uintptr_t call = FollowJump(RipTarget(pNames, 39, 43));
        a.tempNamesOff = namesOff;
        if (wList == 0)
        {
            Rd(pList + 41, listOff);
            a.tempNamesCount = Rd32(pList + 16);
        }
        else if (wList == 1)
        {
            Rd(pList + 38, listOff);              // (0.8.1, Steam build 26949954) the count as a one-byte offset
            Rd(pList + 16, countOff);
            a.tempNamesCount = countOff;
        }
        else
        {
            const uint32_t list4 = Rd32(pList + 41);   // (Steam build 27311695) both as 4-byte offsets: count +0x88, list +0x80
            listOff = list4 < 0x100 ? (uint8_t)list4 : 0;
            a.tempNamesCount = Rd32(pList + 16);
        }
        a.tempNamesList = listOff;
        if (RipTarget(pNames, 3, 7) != a.tempRoot || RipTarget(pNames, 16, 20) != rootServer || a.tempRootA != 8)
            ok = no("the game's stage names hang under another data root");
        else if (pList != call + 9) ok = no("the stage-name look-up is not where its routine calls it");
        else if (!namesOff || (namesOff & 7) || !listOff || (listOff & 7) || !a.tempNamesCount || a.tempNamesCount > 0x1000 || listOff == a.tempNamesCount)
            ok = no("the game's stage-name table looks different");
    }
    a.temperature = ok;
    a.tempTables = 0;
    if (ok)
        Log("situation: body temperature can be read: the stage of the character you steer, four times a second (the game's names for its stages "
            "are checked once its tables can be read)");
    else Log("situation: body temperature CANNOT be read: %s", why ? why : "?");
}

static uintptr_t InfoRecordByIndex(uintptr_t mgr, uint32_t index);
static uint32_t InfoCount(uintptr_t mgr);
template <typename K>
static bool InfoKeyByIndex(uintptr_t mgr, uint32_t index, K* key);

// Finds what telling a Visione memory needs (re\inv\visione\FINDINGS.md): the character's special-mode part and the list of
// modes it has on, the game's special-mode table, the slots that hold the scene that switched a mode on, and the stage
// manager's map of scenes by handle (to tell which memory plays). One pattern must match exactly once in the program; the
// others are looked for only inside the routine the class name or that pattern leads to. A check that fails switches the
// Visione off ("not available", reason in the log); a failure on the way to the scene's name only loses the name. The game's
// table can only be checked once the game has made it (VisioneTablesTick).
static void ResolveVisione(const Section& code, SenseApi& a)
{
    const char* why = nullptr;
    auto no = [&](const char* w) {
        if (!why) why = w;
        return false;
    };
    bool namedPart = true, namedMgr = true;
    a.vtSpecialPart = ClassTable(layout::kClsSpecialPart, &namedPart);
    a.vtSpecialMgr = ClassTable(layout::kClsSpecialMgr, &namedMgr);
    if (!namedPart) a.vtSpecialPart = NoNameSpecialPart();
    uintptr_t pSlot = 0;
    bool ok = OnePattern(code, "Visione (special-mode part)", layout::kPatSpecialSlot, &pSlot);
    if (!ok) no("its pattern was not found exactly once in this game version");
    else if (!a.vtSpecialPart || (namedMgr && !a.vtSpecialMgr)) ok = no("the class of the special-mode part or of the special-mode table was not found");
    uint32_t method = 0;
    if (ok)
    {
        uint8_t parts = 0;
        Rd(pSlot + 3, parts);
        a.spSlot = Rd32(pSlot + 7);
        method = Rd32(pSlot + 22);
        if (parts != g.offComps) ok = no("a character's parts are reached differently from the way Crimson Dialogue reads them");
        else if (!a.spSlot || a.spSlot > 0x1000 || (a.spSlot & 7) || !method || method > 0x400 || (method & 7)) ok = no("an offset on its route looks wrong");
    }
    uintptr_t fnOn = 0, fnLookup = 0;
    if (ok)
    {
        // the routine the game's test calls must be the special-mode part's own (its class's table, the same entry)
        fnOn = FollowJump(RdPtr(a.vtSpecialPart + method));
        int wIndex = 0;
        const uintptr_t pList = FindIn(fnOn, 0x60, layout::kPatSpecialList);
        const uintptr_t pIndex = FindIn(fnOn, 0x60, layout::kPatSpecialIndex, &wIndex);
        // (0.8.1) in Steam build 26949954 the longer look-up puts it at +0x7D (it ends at +0x87): looked for further only when the
        // stretch of the earlier builds does not hold it
        uintptr_t pReady = FindIn(fnOn, 0x80, layout::kPatSpecialReady);
        if (!pReady) pReady = FindIn(fnOn, 0xA0, layout::kPatSpecialReady);
        uint8_t idx = 0, ready = 0;
        if (pIndex) Rd(pIndex + (wIndex == 0 ? 6 : 13), idx);
        if (pReady) Rd(pReady + 3, ready);
        a.spList = pList ? Rd32(pList + 3) : 0;
        a.spCount = pList ? Rd32(pList + 11) : 0;
        a.spIndex = idx;
        a.spReady = ready;
        if (wIndex == 0)
        {
            fnLookup = pIndex ? FollowJump(CallTarget(pIndex + 7)) : 0;
            uint8_t head[sizeof(layout::kSpecialLookupHead)] = {};
            if (!g_info.onDemand && InImage(fnLookup) && Rd(fnLookup, head) && !memcmp(head, layout::kSpecialLookupHead, sizeof(head)))
                a.specialGlobal = RipTarget(fnLookup + 8, 3, 7);
        }
        else
        {
            // (0.8.1, Steam build 26949954) the mode table's global in the code, a look-up of the new shape
            fnLookup = pIndex ? FollowJump(CallTarget(pIndex + 14)) : 0;
            if (IsInfoLookup(fnLookup)) a.specialGlobal = RipTarget(pIndex, 6, 10);
        }
        if (!pList || !pIndex || !pReady || !InImage(fnLookup)) ok = no("the special-mode part's own test looks different");
        else if (!a.specialGlobal) ok = no("the special-mode part's table look-up looks different");
        else if (!a.spList || a.spList > 0x1000 || (a.spList & 7) || a.spCount != a.spList + 8 || !idx || !ready)
            ok = no("the special-mode part's list of modes looks different");
        else if (!InImage(a.specialGlobal)) ok = no("the special-mode table falls outside the game");
        else if (!namedMgr && !(a.vtSpecialMgr = NoNameInfoClass(a.specialGlobal, "the special-mode table")))
            ok = no("the class of the special-mode table was not found through the game's code");
    }
    if (ok)
    {
        // the part's entry just before (40): the slots holding the scene that switched a mode on, and the stage manager's own scene
        const uintptr_t fnStage = FollowJump(RdPtr(a.vtSpecialPart + method - 8));
        const uintptr_t pSlots = FindIn(fnStage, 0x140, layout::kPatSpecialSlots);
        const uintptr_t pCur = FindIn(fnStage, 0x100, layout::kPatStageCurrent);
        uint8_t off = 0, span = 0, handle = 0, stride = 0, cur = 0;
        if (pSlots)
        {
            Rd(pSlots + 3, off);
            Rd(pSlots + 7, span);
            Rd(pSlots + 26, handle);
            Rd(pSlots + 36, stride);
        }
        if (pCur) Rd(pCur + 3, cur);
        a.spSlots = off;
        a.spSlotSpan = span;
        a.spSlotHandle = handle;
        a.spSlotStride = stride;
        a.stageCurrent = cur;
        if (!pSlots || !pCur) ok = no("the special-mode part's check of its scene looks different");
        else if (!off || (off & 7) || !span || !stride || span % stride || span / stride > 4 || handle != 8 || !cur || (cur & 7))
            ok = no("the special-mode part's slots look different");
    }
    // which memory: the stage manager's map of scenes by handle (only the name depends on it)
    uintptr_t pWhy = 0, pCall = 0, pCount = 0, pRecs = 0, pObj = 0;
    if (ok && CountAlternatives(code, layout::kPatWhyStage, &pWhy) == 1 &&
        OnePattern(code, "Visione (scene look-up call)", layout::kPatStageLookupCall, &pCall) && pCall > pWhy && pCall - pWhy < 0x60 &&
        OnePattern(code, "Visione (scene map count)", layout::kPatStageMapCount, &pCount) &&
        OnePattern(code, "Visione (scene map records)", layout::kPatStageMapRecs, &pRecs) &&
        OnePattern(code, "Visione (scene map record)", layout::kPatStageMapObj, &pObj))
    {
        // all three in the one routine the line routine calls with a scene's handle
        const uintptr_t fn = FollowJump(CallTarget(pCall + 23));
        const bool inFn = InImage(fn) && pCount >= fn && pCount - fn < 0x60 && pRecs > pCount && pRecs - fn < 0xC0 && pObj > pRecs && pObj - fn < 0x100;
        uint8_t h = 0, o = 0;
        if (inFn) Rd(pRecs + 14, h);
        if (inFn) Rd(pObj + 12, o);
        if (!inFn) pCount = pRecs = 0;
        a.stageMapCount = pCount ? Rd32(pCount + 2) : 0;
        a.stageMapRecs = pRecs ? Rd32(pRecs + 3) : 0;
        a.stageMapHandle = h;
        a.stageMapObj = o;
        a.stageMap = a.stageMapCount && a.stageMapCount < 0x1000 && a.stageMapRecs && a.stageMapRecs < 0x1000 && !(a.stageMapRecs & 7) && h == 8 && o == 0x10;
    }
    a.visione = ok;
    a.visTables = 0;
    a.visIndex[0] = a.visIndex[1] = -1;
    if (ok)
        Log("situation: Visione memories can be told (special-mode part +0x%X, modes on +0x%X, the scene that switched one on +0x%X; which memory: %s)",
            a.spSlot, a.spList, a.spSlots, a.stageMap ? "through the scene's own data and the game's lines" : "only through the game's lines on screen (the scene cannot be looked up)");
    else Log("situation: Visione memories are NOT available: %s", why ? why : "?");
}

// The game's special-mode table, once it can be read: ReadMemory (102) and ReadMemory_NotMoveLimit (109) must be in it. Their
// places in the table are what a character's list of modes holds. 1 = found, 0 = not readable yet, -1 = not in the table.
static int VisioneTablesCheck(SenseApi& a)
{
    const uintptr_t mgr = FRdPtr(a.specialGlobal);
    if (!IsPtr(mgr) || FRdPtr(mgr) != a.vtSpecialMgr) return 0;
    const uint32_t n = InfoCount(mgr);
    if (!n) return 0;
    if (n > 4096) return -1;
    int found[2] = {-1, -1};
    for (uint32_t i = 0; i < n; ++i)
    {
        uint32_t key = 0;
        if (!InfoKeyByIndex(mgr, i, &key)) return 0;
        for (int k = 0; k < 2; ++k)
            if ((key & 0xFFFF) == layout::kVisioneModeKeys[k]) found[k] = found[k] < 0 ? (int)i : -2;   // twice: not believed
    }
    if (found[0] < 0 || found[1] < 0) return -1;
    a.visIndex[0] = found[0];
    a.visIndex[1] = found[1];
    return 1;
}

static DWORD g_visCheckAt = 0;               // when the game's special-mode table was last looked at (0 = due now)

static void VisioneTablesTick(DWORD now)
{
    SenseApi& a = g_sense;
    if (!a.visione || a.visTables != 0 || (g_visCheckAt && now - g_visCheckAt < 2000)) return;
    g_visCheckAt = now ? now : 1;
    a.visTables = VisioneTablesCheck(a);
    if (a.visTables == 1)
        Log("situation: the game's special-mode table checks out: ReadMemory is its mode %d, ReadMemory_NotMoveLimit %d - Visione memories are watched",
            a.visIndex[0], a.visIndex[1]);
    else if (a.visTables < 0)
        Log("situation: the game's special-mode table does not hold the Visione's two reading modes (keys %u and %u) - Visione memories are NOT available",
            layout::kVisioneModeKeys[0], layout::kVisioneModeKeys[1]);
}

// Finds what telling whether a companion is with the player needs (0.7.11): the game's "in the world" test, the position
// it measures a line's distance with, the map square size and its hearing-range settings. Off (with the reason in the
// log) when any step fails; "with you" then falls back to the rule of 0.7.10.
static void ResolvePresence(const Section& code, SenseApi& a)
{
    const char* why = nullptr;
    uintptr_t pWorld = 0, pPos = 0, pDist = 0, pHear = 0;
    bool ok = OnePattern(code, "in the world (actor)", layout::kPatActorInWorld, &pWorld) && OnePattern(code, "position (transform part)", layout::kPatXformPos, &pPos) &&
              OnePattern(code, "a line's distance", layout::kPatLineDist, &pDist) && OnePattern(code, "hearing range", layout::kPatHearRange, &pHear);
    if (!ok) why = "a pattern was not found exactly once in this game version";
    if (ok && !a.vtTransformSync) ok = false, why = "the transform part's class was not found";
    if (ok)
    {
        uint8_t parts = 0;
        Rd(pDist + 3, parts);
        a.xfSlot = Rd32(pDist + 12);
        float square = 0;
        Rd(RipTarget(pDist, 37, 41), square);
        a.squareSize = square;
        a.hearAt[0] = RipTarget(pHear, 13, 17);    // sound set-up 0x28
        a.hearAt[1] = RipTarget(pHear, 40, 44);    // 0x29
        a.hearAt[2] = RipTarget(pHear, 48, 52);    // anything else
        if (parts != g.offComps || a.xfSlot != layout::kCompTransform) ok = false, why = "the transform part is reached differently from the way Crimson Dialogue reads it";
        else if (!(square > 1.0f && square < 100000.0f)) ok = false, why = "the map square size looks wrong";
        else
            for (int i = 0; i < 3 && ok; ++i)
                if (!InImage(a.hearAt[i]) || a.hearAt[i] == a.hearAt[(i + 1) % 3]) ok = false, why = "a hearing-range setting is not where expected";
    }
    a.presence = ok;
    // the party (the user's rule: "with me means in my current party"); without it, summoned and within 80 m
    uintptr_t pParty = 0;
    bool namedParty = true;
    a.vtPartyPart = ClassTable(layout::kClsPartyPart, &namedParty);
    a.party = ok && (a.vtPartyPart || !namedParty) && OnePattern(code, "party part", layout::kPatPartySlot, &pParty);
    if (a.party)
    {
        uint8_t parts = 0;
        Rd(pParty + 3, parts);
        a.partySlot = Rd32(pParty + 7);
        if (parts != g.offComps || !a.partySlot || a.partySlot > 0x1000 || (a.partySlot & 7)) a.party = false;
    }
    if (a.party && !namedParty) a.party = (a.vtPartyPart = NoNamePartClass(a.partySlot, "the party part")) != 0;
    char partyWords[96];
    if (a.party) sprintf_s(partyWords, "in your party (party part +0x%X)", a.partySlot);
    else strcpy_s(partyWords, "the party cannot be found in this game version (not checked)");
    if (ok)
        Log("situation: companions are told 'with you' by the game's own readings: in the world (actor +0x%X / +0x%X), %s, position from the transform "
            "part (+0x%X, map squares of %.0f m), within %.0f m; lines go only within hearing range (Crimson Dialogue's own where the record check passed; "
            "the game's settings at image+0x%llX / +0x%llX / +0x%llX)",
            layout::kActInWorldA, layout::kActInWorldB, partyWords, a.xfSlot,
            a.squareSize, layout::kPresenceWithinM, (unsigned long long)(a.hearAt[0] - g_base), (unsigned long long)(a.hearAt[1] - g_base),
            (unsigned long long)(a.hearAt[2] - g_base));
    else Log("situation: companions cannot be told by the game's own readings (%s) - 'with you' falls back to the old rule (in the character list, within 80 m)", why);

    // (0.7.13) following you: the game's own accompanying test. Off (and the 0.7.11 rule plus the same-spot rule apply) when a
    // pattern or a class is not found or an offset reads wrong.
    uintptr_t pAc = 0, pOwner = 0;
    bool namedClan = true, namedMerc = true;
    a.vtClanPart = ClassTable(layout::kClsClanPart, &namedClan);
    a.vtMercPart = ClassTable(layout::kClsMercPart, &namedMerc);
    bool ac = ok && (a.vtClanPart || !namedClan) && (a.vtMercPart || !namedMerc) &&
              OnePattern(code, "accompanying (the game's test)", layout::kPatAccompany, &pAc) &&
              OnePattern(code, "accompanying (the owner)", layout::kPatAccompanyOwner, &pOwner);
    if (ac)
    {
        uint8_t partsA = 0, partsB = 0, partsC = 0, shift = 0, from = 0, span = 0, st = 0, idx = 0, own = 0;
        Rd(pAc + 3, partsA);
        Rd(pAc + 7, st);
        Rd(pAc + 11, idx);
        Rd(pAc + 78, partsB);
        Rd(pAc + 111, shift);
        Rd(pOwner + 2, from);
        Rd(pOwner + 5, span);
        Rd(pOwner + 39, partsC);
        Rd(pOwner + 49, own);
        a.acStatusSlot = st;
        a.acIndex = idx;
        a.acSelfByte = Rd32(pAc + 27);
        a.acClanSlot = Rd32(pAc + 82);
        a.acCount = Rd32(pAc + 88);
        a.acList = Rd32(pAc + 99);
        a.acItem = shift < 8 ? 1u << shift : 0;
        a.acMercSlot = Rd32(pOwner + 43);
        a.acOwner = own;
        a.acKindFrom = from;
        a.acKindSpan = span;
        ac = partsA == g.offComps && partsB == g.offComps && partsC == g.offComps && a.acStatusSlot == layout::kCompStatus && a.acItem >= 2 &&
             a.acClanSlot && a.acClanSlot < 0x1000 && !(a.acClanSlot & 7) && a.acMercSlot && a.acMercSlot < 0x1000 && !(a.acMercSlot & 7) &&
             a.acSelfByte < 0x400 && a.acCount < 0x1000 && a.acList < 0x1000 && from >= 2 && from + span <= 9;
    }
    if (ac && !namedClan) ac = (a.vtClanPart = NoNamePartClass(a.acClanSlot, "the mercenary clan part")) != 0;
    if (ac && !namedMerc) ac = (a.vtMercPart = NoNamePartClass(a.acMercSlot, "the mercenary part")) != 0;
    // (Steam build 27311695) the test's second rule: owners from the character's record while the game's switch is on. Not there (the
    // earlier builds): the test is the one rule above. There but not as expected: the whole test is off (it could not be followed).
    a.acInfo = false;
    if (ac)
    {
        uintptr_t fb = 0, fe = 0;
        const uintptr_t at = FunctionBounds(pAc, &fb, &fe) && fe - fb < 0x1000 ? FindIn(fb, fe - fb, layout::kPatAccompanyInfo) : 0;
        if (at)
        {
            a.acSwitch = RipTarget(at, 3, 7);
            a.acInfoGlobal = RipTarget(at, 14, 18);
            a.acInfoDefault = RipTarget(at, 26, 30);
            a.acInfoOwner = Rd32(at + 54);
            a.acInfo = RipTarget(at, 40, 44) == a.acSwitch && InImage(a.acSwitch) && InImage(a.acInfoGlobal) && InImage(a.acInfoDefault) &&
                       IsInfoLookup(CallTarget(at + 18)) && a.acInfoOwner && a.acInfoOwner < 0x1000 && !(a.acInfoOwner & 1);
            if (!a.acInfo)
            {
                ac = false;
                Log("situation: the game's accompanying test has a second rule in this game version that reads differently from what Crimson Dialogue knows");
            }
            else
            {
                uint8_t on = 0;
                const bool known = Rd(a.acSwitch, on);
                Log("situation: the game's accompanying test has a second rule: while its switch (image+0x%llX, %s now) is on, a companion has an owner when "
                    "its record in the character table (image+0x%llX) names one (+0x%X)", (unsigned long long)(a.acSwitch - g_base),
                    !known ? "unreadable" : on ? "ON" : "off", (unsigned long long)(a.acInfoGlobal - g_base), a.acInfoOwner);
            }
        }
    }
    a.accompany = ac;
    if (ac)
        Log("situation: companions are told 'summoned' by the game's own accompanying test: its number (status part +0x%X), its owner (mercenary part "
            "+0x%X, key +0x%X), the leader's clan part +0x%X - list +0x%X of %u-byte items, count +0x%X (kinds %u to %u; the main character when +0x%X is set)",
            a.acIndex, a.acMercSlot, a.acOwner, a.acClanSlot, a.acList, a.acItem, a.acCount, a.acKindFrom, a.acKindFrom + a.acKindSpan, a.acSelfByte);
    else
        Log("situation: the game's accompanying test is not found in this game version - 'summoned' goes by the in-world bytes only (as older versions of this mod did), "
            "and a companion standing exactly on your spot counts as away");
}

// (0.7.13) The rest of the game's in-battle test (the role answer, the AI's calm state, the target lists). Without it fights are read
// from the byte +0x164 alone (as up to 0.7.12; that byte is the answer only for characters whose role answer is no).
static void ResolveBattleFull(const Section& code, SenseApi& a)
{
    uintptr_t pB = 0, pLists = 0, pRole = 0;
    bool ok = a.battle && OnePattern(code, "in a fight (2)", layout::kPatBattleB, &pB) && OnePattern(code, "in a fight (target lists)", layout::kPatBattleLists, &pLists) &&
              OnePattern(code, "in a fight (role)", layout::kPatRoleByte, &pRole);
    if (ok)
    {
        uint8_t ai = 0, obj = 0, byteOff = 0, calm = 0, bBase = 0;
        Rd(pLists + 11, ai);
        Rd(pLists + 20, obj);
        Rd(pLists + 23, byteOff);
        Rd(pLists + 24, calm);
        Rd(pLists + 68, bBase);
        a.aiSlot = ai;
        a.aiStateObj = obj;
        a.aiStateByte = byteOff;
        a.aiCalm = calm;
        a.listA = Rd32(pLists + 42);
        a.listB = (uint32_t)bBase * 16;
        a.roleOff = Rd32(pRole + 3);
        a.roleFn = pRole;
        // the test is right after kPatBattleB (its jump lands at +0x29) and asks entry 0x188
        ok = Rd32(pB + 20) == layout::kRoleEntry && pLists == pB + 0x29 && a.aiSlot == g.offAi && a.listA && a.listA < 0x400 && a.listB && a.listB < 0x400 &&
             a.roleOff && a.roleOff < 0x400;
    }
    a.battleFull = ok;
    if (ok)
        Log("situation: fights are read by the game's whole in-battle test: the role answer (character +0x%X, its table entry image+0x%llX), the AI's calm state "
            "(parts +0x%X -> +0x%X -> byte +0x%X = %u), the target lists (counts at target part +0x%X, +0x%X, +0x%X, +0x%X), else the byte +0x%X; and a "
            "second signal: a character within %.0f m in a fight with you",
            a.roleOff, (unsigned long long)(a.roleFn - g_base), a.aiSlot, a.aiStateObj, a.aiStateByte, a.aiCalm, a.listA, a.listB, a.listB + 0x10, a.listB + 0x20,
            layout::kTargetInBattle, layout::kFightNearM);
    else if (a.battle)
        Log("situation: the rest of the game's in-battle test is not found in this game version - fights are read from the byte +0x%X alone (as older versions of this mod did)",
            layout::kTargetInBattle);
}

// The places of a story table in the quest manager (bucket count, entry count, buckets, records), read from the game's routine
// "is this quest / mission completed" (kPatQuestDone / kPatMissionDone; `which`: the alternative that matched). Their places in
// each alternative: count +2, bucket count +8, the buckets +36 (+35 from 2.06), the records +60 (missions: a 4-byte offset at +60,
// +59 in 2.06; one byte at +59 in Steam build 27311695), the state byte checked +95 (missions +98 / +97 / +94). In the earlier
// builds' alternatives these bytes are written out, so they read as layout::kQuestTab / kMissionTab.
static bool StoryTabsFrom(uintptr_t at, int which, bool mission, uint32_t tab[4], uint32_t stateOff)
{
    struct Places { int bucketsAt, recordsAt, recordsSize, stateAt; };
    static const Places kQuest[3] = {{36, 60, 1, 95}, {35, 60, 1, 95}, {35, 60, 1, 95}};
    static const Places kMission[3] = {{36, 60, 4, 98}, {35, 59, 4, 97}, {35, 59, 1, 94}};
    if (!at || which < 0 || which > 2) return false;
    const Places& p = (mission ? kMission : kQuest)[which];
    uint8_t count = 0, buckets = 0, bucketCount = 0, records1 = 0, state = 0;
    uint32_t records = 0;
    if (!Rd(at + 2, count) || !Rd(at + 8, bucketCount) || !Rd(at + p.bucketsAt, buckets) || !Rd(at + p.stateAt, state)) return false;
    if (p.recordsSize == 1)
    {
        if (!Rd(at + p.recordsAt, records1)) return false;
        records = records1;
    }
    else records = Rd32(at + p.recordsAt);
    if (count != bucketCount + 4 || buckets != bucketCount + 0x10 || records != buckets + 8u || state != stateOff || (bucketCount & 7)) return false;
    tab[0] = bucketCount;
    tab[1] = count;
    tab[2] = buckets;
    tab[3] = records;
    return true;
}

// The Pet action is distinct from mounting, taking in or carrying the animal.
// Check the component layout and the table used by the interaction start routine
// independently. An unfamiliar build disables only this trigger.
static void ResolvePet(const Section& code, SenseApi& a)
{
    uintptr_t start = 0, end = 0;
    if (!g_info.ok || !OnePattern(code, "interaction start",
        "48 8B 45 ?? 48 8B 48 68 48 8D 45 ?? 48 89 44 24 30 8B 45 ?? 89 44 24 28 8B 45 ?? 89 44 24 20 "
        "4C 8D 4D ?? 4C 8D 45 ?? 48 8D 55 ?? 48 8B 89 98 00 00 00 E8", &start) ||
        !OnePattern(code, "interaction end",
        "41 8B 86 ?? ?? ?? ?? 85 C0 74 ?? 41 3B 04 24 75 ?? 41 89 9E ?? ?? ?? ?? 41 8B 7E 20 41 0F B7 46 28 "
        "66 89 44 24 ?? 41 0F B6 46 ??", &end)) return;
    const uintptr_t lookup = FindIn(CallTarget(start + 50), 0x300,
        "8B 0B 4C 8B 15 ?? ?? ?? ?? 41 83 7A ?? 00 74 ?? 45 8B 42 ?? 45 85 C0 74 ?? 33 D2 8B C1 41 F7 F0 "
        "44 8B DA 49 C1 E3 08 4D 03 5A ?? 44 8B C6");
    uint8_t count = 0, buckets = 0, base = 0;
    if (!lookup || !Rd(lookup + 12, count) || !Rd(lookup + 19, base) || !Rd(lookup + 42, buckets) ||
        base != g_info.keyMap || count != base + 4 || buckets != base + 16) return;
    a.interactionGlobal = RipTarget(lookup, 5, 9);
    if (!InImage(a.interactionGlobal)) return;
    bool named = true;
    a.vtInteraction = ClassTable(".?AVClientInteractionActorComponent@pa@@", &named);
    if (!named) a.vtInteraction = NoNamePartClass(0x98, "the interaction part");
    a.vtInteractionTable = ClassTable(".?AVInteractionInfoManager@pa@@", &named);
    if (!named) a.vtInteractionTable = NoNameInfoClass(a.interactionGlobal, "the interaction table");
    a.pet = a.vtInteraction && a.vtInteractionTable;
}

static void ResolveSenseApi()
{
    g_sense = SenseApi();
    if (!g.ready) return;
    ForgetRegions();
    const Section* code = nullptr;
    for (const Section& s : g_sections)
        if (g.fnShow >= s.va && g.fnShow < s.va + s.size) code = &s;
    if (!code) return;
    SenseApi a;
    bool nTransform = true, nRegion = true, nQuestPart = true, nQuestMgr = true, nKnowPart = true, nKnowMgr = true;
    a.vtTransformSync = ClassTable(layout::kClsTransformSync, &nTransform);
    a.vtRegionMgr = ClassTable(layout::kClsRegionMgr, &nRegion);
    a.vtQuestPart = ClassTable(layout::kClsQuestPart, &nQuestPart);
    a.vtQuestMgr = ClassTable(layout::kClsQuestMgr, &nQuestMgr);
    a.vtKnowPart = ClassTable(layout::kClsKnowPart, &nKnowPart);
    a.vtKnowMgr = ClassTable(layout::kClsKnowMgr, &nKnowMgr);
    ResolveInfoLayout(*code);
    ResolvePet(*code, a);
    Log("situation: petting horses and dogs %s", a.pet ? "available" : "unavailable");
    // (Steam build 27311695, no class names) the same classes through the game's code: parts by their slots, the region and knowledge
    // tables by their globals, the quest manager by what the quest part builds
    if (!nTransform) a.vtTransformSync = NoNamePartClass(layout::kCompTransform, "the transform part");
    if (!nRegion) a.vtRegionMgr = NoNameInfoClass(g_info.regionGlobal, "the region table");
    if (!nQuestPart) a.vtQuestPart = NoNamePartClass(layout::kCompQuest, "the quest part");
    if (!nQuestMgr) a.vtQuestMgr = NoNameQuestManager(a.vtQuestPart);
    if (!nKnowPart) a.vtKnowPart = NoNamePartClass(layout::kCompKnow, "the knowledge part");
    if (!nKnowMgr) a.vtKnowMgr = a.vtKnowPart ? NoNameInfoClass(NoNameKnowledgeGlobal(a.vtKnowPart), "the knowledge table") : 0;
    a.floor = g_line.ready && OnePattern(*code, "who has the floor", layout::kPatFloor);
    a.inspect = a.vtKnowPart && OnePattern(*code, "inspecting", layout::kPatInspect);
    a.battle = OnePattern(*code, "in a fight (1)", layout::kPatBattleA) && OnePattern(*code, "in a fight (2)", layout::kPatBattleB);
    a.region = a.vtTransformSync && a.vtRegionMgr && g_info.ok && OnePattern(*code, "current region", layout::kPatRegion);
    uintptr_t pQuest = 0, pMission = 0;
    int wQuest = 0, wMission = 0;
    a.story = a.vtQuestPart && a.vtQuestMgr && OnePattern(*code, "story manager", layout::kPatQuestMgr) &&
              OnePattern(*code, "quest state", layout::kPatQuestDone, &pQuest, &wQuest) &&
              OnePattern(*code, "mission state", layout::kPatMissionDone, &pMission, &wMission) &&
              OnePattern(*code, "quest time", layout::kPatQuestTime);
    // the story tables' places, from the two patterns (their literal values in the earlier builds' alternatives: kQuestTab / kMissionTab)
    if (a.story && !(StoryTabsFrom(pQuest, wQuest, false, a.questTab, layout::kQuestState) &&
                     StoryTabsFrom(pMission, wMission, true, a.missionTab, layout::kMissionState)))
    {
        a.story = false;
        Log("situation: the story tables are read differently in this game version - story is off");
    }
    a.knowledge = a.vtKnowPart && a.vtKnowMgr && g_info.ok && OnePattern(*code, "knowledge level", layout::kPatKnowLevel);
    ResolveDayAndWeather(*code, a);
    ResolveTemperature(*code, a);
    g_tempCheckAt = 0;
    ResolveVisione(*code, a);
    g_visCheckAt = 0;
    ResolvePresence(*code, a);
    ResolveBattleFull(*code, a);
    // The carrier links and cargo slot were observed on 2.07.03 only.
    a.bounty = g_timestamp == layout::kBuild27471360 && a.presence && a.accompany && a.acInfo && g_info.ok &&
               a.vtStatusPart && a.vtMercPart && a.vtClanPart && a.acIndex == 0x30 && a.acOwner == 0x18;
    a.scanLo = g.worldGlobal > 0x2000 ? g.worldGlobal - 0x2000 : 0;
    a.scanHi = g.worldGlobal + 0x8000;
    a.resolved = true;
    g_sense = a;
    Log("situation: can read - game talking %s, inspecting %s, fight %s, region %s, story %s, knowledge %s (pause and loading: see 'hold')",
        a.floor ? "yes" : "NO", a.inspect ? "yes" : "NO", a.battle ? "yes" : "NO", a.region ? "yes" : "NO", a.story ? "yes" : "NO",
        a.knowledge ? "yes" : "NO");
}

// The address of the game's global that points at the one object of this class, searched in the
// stretch of globals around the world pointer. 0 when there is not exactly one.
static uintptr_t FindGlobalOf(uintptr_t classTable)
{
    if (!classTable || !g_sense.scanLo) return 0;
    uintptr_t found = 0;
    for (uintptr_t a = (g_sense.scanLo + 7) & ~(uintptr_t)7; a + 8 <= g_sense.scanHi; a += 8)
    {
        const uintptr_t p = FRdPtr(a);
        if (!IsPtr(p) || FRdPtr(p) != classTable) continue;
        if (found) return 0;
        found = a;
    }
    return found;
}

// ---- the game's data tables -----------------------------------------------------------------

// The number of entries of a table (0 when this build's tables cannot be read).
static uint32_t InfoCount(uintptr_t mgr)
{
    return g_info.ok ? FRd32(mgr + g_info.count) : 0;
}

// Where an entry of a table sits, or 0.
static uintptr_t InfoEntry(uintptr_t mgr, uint32_t index)
{
    if (!g_info.ok || index >= FRd32(mgr + g_info.count)) return 0;
    const uintptr_t tab = FRdPtr(mgr + g_info.entries);
    return IsPtr(tab) ? tab + (uintptr_t)index * g_info.entrySize : 0;
}

// An entry's record, or 0. From Steam build 26949954 a record is there only while the game uses it (InfoLayout).
static uintptr_t InfoRecordByIndex(uintptr_t mgr, uint32_t index)
{
    const uintptr_t e = InfoEntry(mgr, index);
    const uintptr_t rec = e ? FRdPtr(e + g_info.entryRec) : 0;
    return IsPtr(rec) ? rec : 0;
}

// An entry's key (uint16_t for regions, uint32_t for the others): in the entry itself from Steam build 26949954 (there while
// the record is not), in the record before.
template <typename K>
static bool InfoKeyByIndex(uintptr_t mgr, uint32_t index, K* key)
{
    if (g_info.onDemand)
    {
        const uintptr_t e = InfoEntry(mgr, index);
        return e && FRd(e, *key);
    }
    const uintptr_t rec = InfoRecordByIndex(mgr, index);
    return rec && FRd(rec + g_info.recKey, *key);
}

// The position of a key in a table, or -1.
static int InfoIndexByKey(uintptr_t mgr, uint32_t key)
{
    if (!g_info.ok) return -1;
    const uint32_t nb = FRd32(mgr + g_info.keyMap);
    const uintptr_t buckets = FRdPtr(mgr + g_info.keyMap + 0x10), recs = FRdPtr(mgr + g_info.keyMap + 0x18);
    if (!nb || nb > 0x100000 || !IsPtr(buckets) || !IsPtr(recs)) return -1;
    const uintptr_t bk = buckets + (uintptr_t)(key % nb) * 0x100;
    uint32_t n = 0;
    if (!FRd(bk, n) || n == 0 || n > 31) return -1;
    uint32_t ent[62];
    if (!FReadMem(bk + 8, ent, n * 8)) return -1;
    for (uint32_t j = 0; j < n; ++j)
    {
        if (ent[2 * j] != key) continue;
        const uintptr_t rec = FRdPtr(recs + (uintptr_t)ent[2 * j + 1] * 8);
        if (!IsPtr(rec) || FRd32(rec + 4) != key) return -1;
        uint16_t index = 0;
        return FRd(rec + 8, index) ? (int)index : -1;
    }
    return -1;
}

// One entry of a story table (quests or missions) by key: its data, or 0 when the save has none.
static uintptr_t StoryEntry(uintptr_t mgr, const uint32_t tab[4], uint32_t key)
{
    const uint32_t nb = FRd32(mgr + tab[0]);
    const uintptr_t buckets = FRdPtr(mgr + tab[2]), recs = FRdPtr(mgr + tab[3]);
    if (!nb || nb > 0x100000 || !IsPtr(buckets) || !IsPtr(recs)) return 0;
    const uintptr_t bk = buckets + (uintptr_t)(key % nb) * 0x100;
    uint32_t n = 0;
    if (!FRd(bk, n) || n == 0 || n > 31) return 0;
    uint32_t ent[62];
    if (!FReadMem(bk + 8, ent, n * 8)) return 0;
    for (uint32_t j = 0; j < n; ++j)
    {
        if (ent[2 * j] != key) continue;
        const uintptr_t rec = FRdPtr(recs + (uintptr_t)ent[2 * j + 1] * 8);
        if (!IsPtr(rec) || FRd32(rec + 4) != key) return 0;
        return rec + 8;
    }
    return 0;
}

// How many entries of a story table are completed.
static uint32_t CountDone(uintptr_t mgr, const uint32_t tab[4], uint32_t stateOff)
{
    const uint32_t n = FRd32(mgr + tab[1]);
    const uintptr_t recs = FRdPtr(mgr + tab[3]);
    if (!n || n > 200000 || !IsPtr(recs)) return 0;
    std::vector<uintptr_t> ptrs(n);
    if (!FReadMem(recs, ptrs.data(), (size_t)n * 8)) return 0;
    uint32_t done = 0;
    for (uintptr_t rec : ptrs)
    {
        uint8_t st = 0;
        if (IsPtr(rec) && FRd(rec + 8 + stateOff, st) && st == layout::kStateDone) ++done;
    }
    return done;
}

// ---- one reading -------------------------------------------------------------------------------

enum PetAction { PetNone, PetDog, PetHorse };
constexpr int kBountyDefaultM = 10;
struct BountyCarry
{
    uint32_t key = 0, carrier = 0;
    float distance = -1;
    bool nearPlayer(int metres = kBountyDefaultM) const { return key && carrier && distance >= 0 && distance <= metres; }
    bool same(const BountyCarry& b) const { return key == b.key && carrier == b.carrier; }
};
// (0.5.0, heard.inc) A line someone says in the game, as it appeared in the game's own list of lines.
struct HeardLine
{
    uint32_t number = 0, key = 0, character = 0;   // the game's number for the line; who said it: the actor's key (0 = a scene's line), the character's record
    uintptr_t actor = 0;
    uint8_t style = layout::kStyleNone;            // kStyleAmbient = a remark in passing or a shout in a fight
    bool fighting = false;                         // the one who said it was in a fight then
    float seconds = 0, distance = -1;              // how long the subtitle stays; metres from the character you play (-1 = not known)
    DWORD at = 0;                                  // ConvNow() when it was seen
    std::string file, name, text;                  // the recording's name in lower case, the speaker's name and the words as shown
    DWORD cutAt = 0;                               // (0.6.0) CutClock() then
};

// A scene of the game that runs around the player, or was over a moment ago (scene.inc; index into kScenes).
struct SceneNow
{
    int scene = -1;
    bool now = false;                  // it runs here: it has you, or you are near its people
    bool hasYou = false;               // its cutscene plays, or it keeps the talking to itself
    bool cut = false;                  // its cutscene plays
    float meters = -1;                 // from you to its people, -1 = cannot be told
    int overSec = -1;                  // over this long ago, in seconds of play; -1 = not over
};

// (0.6.0) The cutscene of the story that plays now (scene.inc CutTick; index into kScenes, scene -1 = none, or one that is not
// known). which: its number in a scene with several, else 0; sure: something said in it proved which, or the scene has only one.
struct CutNow
{
    int scene = -1, which = 0;
    bool sure = false;
    LONG serial = 0;                   // a number of its own for every cutscene that begins
    DWORD began = 0;                   // CutClock() when it began
    float seconds = 0;                 // how long it runs, on that clock
};

struct Situation
{
    CutNow cut;
    std::vector<HeardLine> heard;      // (0.5.0) lines begun since the previous reading, CDBanter's own left out
    BountyCarry onBack, onMount;
    PetAction pet = PetNone;
    uint32_t petTarget = 0;
    bool hasInteraction = false;
    bool inWorld = false;              // a world, the player's user object and a steered character exist
    uintptr_t steered = 0, mainChar = 0;
    uint32_t steeredKey = 0;
    int playingAs = CastNone;
    uint8_t presentMask = 0;           // bit per Cast: with the player now
    uint8_t inCutMask = 0;             // (0.6.0) bit per Cast: in the cutscene that plays; only set for a dialogue said in it (auto.inc CastInCutscene)
    // (0.7.11) how each of the three was told (PresenceWhy), its distance from the character you play as the game measures
    // it (-1 = not known), and the game's hearing range for the kind of line CDBanter sends (lines go only within it)
    uint8_t presWhy[3] = {1, 1, 1};
    float presDist[3] = {-1.0f, -1.0f, -1.0f};
    float hearRange = 0;               // (0.7.12: CDBanter's own range where the record check passed)
    bool presenceByGame = false;       // told by the game's own readings (false: the old rule, the route was not found)
    bool partyKnown = false;           // your party could be read: "with you" needed the same party
    bool hasPos = false;
    float pos[3] = {};
    bool hasRegions = false;
    std::vector<uint16_t> regions;     // keys of every region the player is inside, sorted
    bool hasBattle = false, fightingRaw = false;
    // (0.7.13) the two fight signals: the game's in-battle test for the character you play / the main character (-1 cannot be
    // read, 0 no, 1 yes), and how many characters within 40 m are in a fight with you (-1 cannot be read); in words for the log
    int fightTest = -1, fightEnemies = -1;
    char fightHow[420] = "";
    // (0.7.13) per companion: the readings that decided "with you" or not, in words for the log
    char presNote[3][300] = {};
    bool hasFloor = false;            // the dialogue manager's "who has the floor" fields
    uint32_t lines = 0, partner = 0, groupA = 0xFFFFFFFF, groupB = 0xFFFFFFFF, speakerKey = 0;
    uint8_t style = layout::kStyleNone;
    uint64_t floor = 0, exclusive = 0;
    float gameGap = 0;
    bool hasInspect = false, inspecting = false;
    bool hasCutscene = false;          // a scripted scene: the game refuses our lines while one runs (seen in game, 0.7.0 log)
    uint64_t cutscene = 0, exclusiveStage = 0;
    bool sceneFight = false;           // (0.5.0) you are fighting inside such a scene, its cutscene over (hold.inc NoteSceneFight)
    bool scenePlay = false;            // (0.5.0) ... or you walk in it: only dialogues meant for it may play (hold.inc NoteScenePlay)
    // the game's own talk holding now (hold.inc TalkKind, 0 = none; worked out after each reading, ui.inc AutoTick)
    int talk = 0;
    // CDBanter holding (hold.inc; copied in after each reading): `holding` / `holdWhy` the game standing still (paused, in
    // a menu, on the map, loading: `holdStill`) or the game's own talk; holdKnown: a way of telling the first has proved itself
    bool holdKnown = false, holding = false, holdStill = false;
    int holdWhy = 0, holdForSec = 0;
    int worldClock = -1;               // the world clock: -1 not known, 0 standing still, 1 running
    float worldRate = -1, uiScale = -1;
    int loadStep = -1, mapOpen = -1;
    bool front = true;
    bool hasStory = false;
    uintptr_t questMgr = 0;
    uint32_t storyClock = 0;           // completed quests + missions: only grows within a playthrough
    uint64_t playthrough = 0;          // 0 = not recognised
    uint64_t firstQuestTimes[2] = {};
    bool hasKnowledge = false;
    std::vector<uint32_t> learned;     // knowledge keys learned since the previous reading
    // time of day on the game's clock, and the weather where the player is ("not known right now" = has... false)
    bool hasTime = false, timeStill = false, timeFixed = false;
    uint16_t timeMin = 0;              // minutes since midnight, 0..1439
    uint8_t timeSec = 0;
    uint32_t gameDay = 0;              // the game's day count
    bool hasWeather = false;
    uint32_t weatherBits = 0;          // bit i = kWeatherKinds[i] (as the game sets them, before CDBanter's 5-second hold)
    // the body temperature of the character steered: the game's own stage (before CDBanter's 5-second hold)
    bool hasTemp = false;
    int tempStage = -1;                // index into kTempStages
    // Visione memories (visione.inc): the game's reading mode on the character steered, read now; the scene that switched it on
    bool hasVisione = false;           // the special-mode part could be read (and the game's mode table checked out)
    bool visioneOn = false, visioneReady = false;
    uint64_t visioneStage = 0;         // handle of the scene that switched the mode on, 0 = not known
    // ... and as visione.inc keeps it (filled right after the reading, before the game's talk is worked out)
    bool visioneWatching = false;      // a memory plays (on at once, over after two readings without the mode)
    bool visioneEnded = false;         // one ended with this reading
    int visioneMem = -1;               // which one (index into kVisioneMemories), -1 = not known
    bool visioneToEnd = false;         // ... watched to the end (as far as CDBanter can tell)
    int visioneSec = 0;                // ... how long it played
    // the last memory watched since the game was started or a save was loaded (0.7.10; the condition lastVisioneIs), already
    // counting the one that ended with this reading
    bool hasLastVisione = false;
    int lastVisioneMem = -1;           // index into kVisioneMemories, -1 = which one could not be read
    bool lastVisioneToEnd = false;
    // the scenes of the game (0.5.0; scene.inc fills them right after the reading)
    bool hasScenes = false;
    std::vector<SceneNow> scenes;
    // a cutscene ended with this reading (0.5.0; scene.inc CutTick): of which scene (index into kScenes) and which of its cutscenes
    // (1, 2, ...; 0 = it has only one)
    bool cutEnded = false;
    int cutScene = -1, cutWhich = 0;
    // quest and mission states asked for during this reading: each is read from the game once per reading,
    // however many conversations ask (background thread only)
    mutable std::unordered_map<uint32_t, int> questSeen, missionSeen;
};

static Situation g_now;                // guarded by g_lock; the last reading

static uint64_t Fnv64(const void* data, size_t n, uint64_t h = 1469598103934665603ull)
{
    const uint8_t* p = (const uint8_t*)data;
    for (size_t i = 0; i < n; ++i)
    {
        h ^= p[i];
        h *= 1099511628211ull;
    }
    return h;
}

static uintptr_t PartOf(uintptr_t actor, uint32_t slot, uintptr_t classTable)
{
    const uintptr_t comps = FRdPtr(actor + g.offComps);
    if (!IsPtr(comps)) return 0;
    const uintptr_t part = FRdPtr(comps + slot);
    if (!IsPtr(part)) return 0;
    if (classTable && FRdPtr(part) != classTable) return 0;
    return part;
}

static void ReadPet(Situation& s)
{
    if (!g_sense.pet || !s.steered) return;
    const uintptr_t part = PartOf(s.steered, 0x98, g_sense.vtInteraction);
    uint16_t index = 0;
    if (!part || !FRd(part + 0x28, index)) return;
    if (index == 0xffff) { s.hasInteraction = true; return; }
    const uintptr_t mgr = FRdPtr(g_sense.interactionGlobal);
    uint32_t key = 0;
    if (!IsPtr(mgr) || FRdPtr(mgr) != g_sense.vtInteractionTable || !InfoKeyByIndex(mgr, index, &key)) return;
    s.hasInteraction = true;
    if (key == 1000043) s.pet = PetHorse;
    else if (key == 1000042 || key == 1000364) s.pet = PetDog;
    else return;
    s.petTarget = FRd32(part + 0x20);
}

static bool ReadPosition(uintptr_t actor, float out[3])
{
    const uintptr_t ctl = PartOf(actor, layout::kCompCharControl, g.vtCharControl);
    uint8_t valid = 0;
    if (!ctl || !FRd(ctl + layout::kCtlPosValid, valid) || !valid) return false;
    if (!FReadMem(ctl + layout::kCtlPos, out, 12)) return false;
    for (int i = 0; i < 3; ++i)
        if (!(out[i] > -1.0e7f && out[i] < 1.0e7f)) return false;
    return true;
}

static uintptr_t CheckedActor(uintptr_t actor)
{
    uint32_t key = 0;
    if (!IsPtr(actor) || !FRd(actor + 0x60, key) || !key) return 0;
    return FindActorByKey(key) == actor ? actor : 0;
}

// ---- is a companion with the player (0.7.11, re\inv\presence\FINDINGS.md) ---------------------------------------------

// The characters the player steers and the main character, as last read (background thread writes; any thread reads,
// without a lock: the game's thread uses them when it names a refusal, and checks them before use).
static volatile uintptr_t g_lastSteered = 0, g_lastMain = 0;

static bool XformPosition(uintptr_t actor, float out[3], bool* attached = nullptr);
static float Distance3(const float a[3], const float b[3]);

// (0.7.13 adds PresNotFollowing: not in the game's accompany list - not summoned; PresFollowUnknown: that list cannot be read;
// PresSamePlace: the position reads as exactly yours, the spot the game parks a character it has not placed)
enum PresenceWhy { PresWith = 0, PresNotListed, PresNotInWorld, PresUnreadable, PresTooFar, PresSteered, PresNotInParty, PresNotFollowing, PresFollowUnknown,
                   PresSamePlace };

// (0.7.13) Is this character following (accompanying) its leader, by the game's own test (0x141990980)? 1 yes, 0 no, -1 cannot be
// told (the test is not found in this game version, or the character's own parts cannot be read). `why`: the deciding reading.
// Background thread (and the offline checks).
static int AccompanyOf(uintptr_t actor, char* why, size_t whyN)
{
    const SenseApi& a = g_sense;
    if (!a.accompany)
    {
        strcpy_s(why, whyN, "the game's accompany test is not found in this game version");
        return -1;
    }
    const uint8_t kind = KindOf(actor);
    const uintptr_t status = PartOf(actor, a.acStatusSlot, 0);
    uint16_t number = 0;
    if (!status || !FRd(status + a.acIndex, number))
    {
        strcpy_s(why, whyN, "its character number cannot be read");
        return -1;
    }
    uintptr_t leader = 0;
    uint8_t self = 0;
    char lead[48] = "its own";
    // (Steam build 27311695) the game's switch for its second rule: owners from the character's record
    uint8_t on = 0;
    const bool infoRule = a.acInfo && FRd(a.acSwitch, on) && on;
    {
        static int lastOn = -1;              // background thread (and the offline checks)
        const int now = !a.acInfo ? -1 : infoRule ? 1 : 0;
        if (a.acInfo && now != lastOn)
            Log("situation: the game's switch for its second 'following you' rule is %s - %s", now ? "ON" : "off",
                now ? "a companion has an owner when its record in the character table names one" : "owners go by a character's kind (4 to 6), as before");
        lastOn = now;
    }
    if (kind == 1 && FRd(actor + a.acSelfByte, self) && self) leader = actor;
    else if (infoRule ? (kind == 1 || (kind >= 3 && kind <= 9 && kind != 7)) : (kind >= a.acKindFrom && kind <= a.acKindFrom + a.acKindSpan))
    {
        if (infoRule)
        {
            // the game looks the record up by the character's number; past the end of its table it takes a stand-in record
            const uintptr_t table = FRdPtr(a.acInfoGlobal);
            const uint32_t n = IsPtr(table) ? InfoCount(table) : 0;
            const uintptr_t rec = !n ? 0 : number < n ? InfoRecordByIndex(table, number) : FRdPtr(a.acInfoDefault);
            uint16_t owner = 0;
            if (!IsPtr(rec) || !FRd(rec + a.acInfoOwner, owner))
            {
                _snprintf_s(why, whyN, _TRUNCATE, "its record in the character table cannot be read (number %u)", number);
                return -1;
            }
            if (owner == 0xFFFF)
            {
                _snprintf_s(why, whyN, _TRUNCATE, "not summoned: its record in the character table names no owner (the game's second rule)");
                return 0;
            }
        }
        const uintptr_t merc = PartOf(actor, a.acMercSlot, a.vtMercPart);
        uint32_t owner = 0;
        if (!merc || !FRd(merc + a.acOwner, owner))
        {
            strcpy_s(why, whyN, "its owner cannot be read");
            return -1;
        }
        leader = owner ? FindActorByKey(owner) : 0;
        if (!leader)
        {
            _snprintf_s(why, whyN, _TRUNCATE, "not summoned: its owner (%X) is not in the world", owner);
            return 0;                                   // the game's test says no
        }
        sprintf_s(lead, "its owner's (%X)", owner);
    }
    else
    {
        _snprintf_s(why, whyN, _TRUNCATE, "not summoned: a character of kind %u never accompanies anyone", kind);
        return 0;
    }
    const uintptr_t clan = PartOf(leader, a.acClanSlot, a.vtClanPart);
    uint32_t n = 0;
    uintptr_t list = 0;
    if (!clan || !FRd(clan + a.acCount, n) || n > layout::kAccompanyMaxItems || (n && (!FRd(clan + a.acList, list) || !IsPtr(list))))
    {
        _snprintf_s(why, whyN, _TRUNCATE, "%s accompany list cannot be read", lead);
        return -1;
    }
    for (uint32_t i = 0; i < n; ++i)
    {
        uint16_t w = 0;
        if (!FRd(list + (uintptr_t)i * a.acItem, w))
        {
            _snprintf_s(why, whyN, _TRUNCATE, "%s accompany list cannot be read", lead);
            return -1;
        }
        if (w == number)
        {
            _snprintf_s(why, whyN, _TRUNCATE, "summoned: in %s accompany list (number %u, %u in the list)", lead, number, n);
            return 1;
        }
    }
    _snprintf_s(why, whyN, _TRUNCATE, "not summoned: not in %s accompany list (number %u, %u in the list)", lead, number, n);
    return 0;
}

// (0.7.13) The game's in-battle test for one character, in full (0x1419908F0 and the target part's test 0x142462D00): 1 in a fight,
// 0 not, -1 cannot be read. `how`: the deciding reading, in words.
static int BattleTestOf(uintptr_t actor, char* how, size_t howN, uint32_t* keysOut = nullptr, uint32_t keysMax = 0, uint32_t* keysN = nullptr)
{
    const SenseApi& a = g_sense;
    if (keysN) *keysN = 0;
    const uint8_t kind = KindOf(actor);
    if (!(kind == 1 || (kind >= 3 && kind <= 9 && kind != 7)))
    {
        _snprintf_s(how, howN, _TRUNCATE, "kind %u: never in a fight by the game's test", kind);
        return 0;
    }
    const uintptr_t status = PartOf(actor, layout::kCompStatus, 0), target = PartOf(actor, layout::kCompTarget, 0);
    uint8_t blocked = 1, in = 0;
    uint64_t fa = 0, fb = 0;
    if (!status || !target || !FRd(status + layout::kStatusBlocked, blocked) || !FRd(status + layout::kStatusFlagsA, fa) ||
        !FRd(status + layout::kStatusFlagsB, fb) || !FRd(target + layout::kTargetInBattle, in))
    {
        strcpy_s(how, howN, !status ? "no status part" : !target ? "no target part" : "its status or target part cannot be read");
        return -1;
    }
    if (blocked)
    {
        strcpy_s(how, howN, "its status blocks fighting");
        return 0;
    }
    if ((fa | fb) >= 0x80)
    {
        _snprintf_s(how, howN, _TRUNCATE, "its status flags %llX rule a fight out", (unsigned long long)(fa | fb));
        return 0;
    }
    bool byLists = false, byByte = true;
    uint8_t role = 0;
    bool otherTable = false;
    if (a.battleFull)
    {
        const uintptr_t vt = FRdPtr(actor);
        const uintptr_t fn = vt ? FRdPtr(vt + layout::kRoleEntry) : 0;
        if (!FRd(actor + a.roleOff, role)) return strcpy_s(how, howN, "its role byte cannot be read"), -1;
        if (fn == a.roleFn) byLists = role != 0, byByte = role == 0;
        else byLists = byByte = true, otherTable = true;   // another kind of character: either way counts
    }
    int result = 0;
    char part[160] = "";
    if (byByte && in == 1)
    {
        result = 1;
        sprintf_s(part, "in-battle byte 1");
    }
    if (byLists && !result)
    {
        const uintptr_t ai = PartOf(actor, a.aiSlot, 0);
        const uintptr_t st = ai ? FRdPtr(ai + a.aiStateObj) : 0;
        uint8_t aiState = 0xFF;
        if (IsPtr(st) && FRd(st + a.aiStateByte, aiState) && aiState == a.aiCalm)
            sprintf_s(part, "its AI is calm (%u)", aiState);
        else
        {
            uint32_t c[4] = {};
            const uint32_t at[4] = {a.listA, a.listB, a.listB + 0x10, a.listB + 0x20};
            for (int i = 0; i < 4; ++i)
                if (!FRd(target + at[i], c[i])) return strcpy_s(how, howN, "its target lists cannot be read"), -1;
            result = (c[0] || c[1] || c[2] || c[3]) ? 1 : 0;
            sprintf_s(part, "target lists %u/%u/%u/%u", c[0], c[1], c[2], c[3]);
            if (keysOut && keysN)                              // the keys in the three lists the game's boss check reads
                for (int i = 1; i < 4; ++i)
                {
                    const uintptr_t data = FRdPtr(target + at[i] - 8);
                    for (uint32_t j = 0; j < c[i] && j < 16 && IsPtr(data) && *keysN < keysMax; ++j)
                        if (FRd(data + (uintptr_t)j * 8, keysOut[*keysN])) ++*keysN;
                }
        }
    }
    else if (!result) sprintf_s(part, "in-battle byte %u", in);
    _snprintf_s(how, howN, _TRUNCATE, "%s%s (role %u%s)", result ? "in a fight: " : "", part, role, otherTable ? ", another kind of character: both ways asked" : "");
    return result;
}

// (0.7.13) The second fight signal: how many characters within 40 m are, by the game's own test, in a fight whose target lists hold the
// character you play or the main character. -1 when it cannot be read. Walks the character list: called once a second.
static int EnemiesFighting(uintptr_t me, uintptr_t mainChar, const float mine[3], char* how, size_t howN)
{
    std::vector<ActorRef> actors;
    char why[120];
    if (!g_sense.presence || !EnumActors(actors, why, sizeof(why)))
    {
        strcpy_s(how, howN, g_sense.presence ? why : "positions cannot be read in this game version");
        return -1;
    }
    uint32_t meKey = 0, mainKey = 0;
    FRd(me + 0x60, meKey);
    if (mainChar) FRd(mainChar + 0x60, mainKey);
    int found = 0, nearby = 0;
    uint32_t firstKey = 0;
    float firstD = 0;
    for (const ActorRef& r : actors)
    {
        if (r.actor == me || r.actor == mainChar) continue;
        const uint8_t kind = KindOf(r.actor);
        if (!(kind >= 3 && kind <= 9 && kind != 7)) continue;
        float p[3];
        if (!XformPosition(r.actor, p)) continue;
        const float d = Distance3(p, mine);
        if (d > layout::kFightNearM) continue;
        ++nearby;
        char h[160];
        uint32_t keys[48];
        uint32_t nk = 0;
        if (BattleTestOf(r.actor, h, sizeof(h), keys, 48, &nk) != 1) continue;
        for (uint32_t i = 0; i < nk; ++i)
            if (keys[i] && (keys[i] == meKey || keys[i] == mainKey))
            {
                if (!found) firstKey = r.key, firstD = d;
                ++found;
                break;
            }
    }
    if (found) _snprintf_s(how, howN, _TRUNCATE, "%d character%s within %.0f m in a fight with you (the nearest found: %X, %.0f m)", found, found == 1 ? "" : "s",
                         layout::kFightNearM, firstKey, firstD);
    else _snprintf_s(how, howN, _TRUNCATE, "none of the %d characters within %.0f m is in a fight with you", nearby, layout::kFightNearM);
    return found;
}

// A character's party handle (party part +0x18), 0 when it cannot be read or the character is in no party (bit 41 clear).
static uint64_t PartyOf(uintptr_t actor)
{
    if (!g_sense.party) return 0;
    const uintptr_t part = PartOf(actor, g_sense.partySlot, g_sense.vtPartyPart);
    uint64_t h = 0;
    if (!part || !FRd(part + layout::kPartyHandle, h) || !(h & layout::kPartyValidBit)) return 0;
    return h;
}

// The position the game measures a line's distance with (its getter 0x1405D8540): the transform part's local position plus
// the map squares; for a character attached to something (riding, carried) through the parent block, as the game does. False
// when it cannot be read (or reads out of range). Any thread.
static bool XformPosition(uintptr_t actor, float out[3], bool* attached)
{
    if (attached) *attached = false;
    const SenseApi& a = g_sense;
    if (!a.presence) return false;
    const uintptr_t part = PartOf(actor, a.xfSlot, a.vtTransformSync);
    uint8_t b[layout::kXfEnd - layout::kXfPos];
    if (!part || !FReadMem(part + layout::kXfPos, b, sizeof(b))) return false;
    auto f = [&](uint32_t off) {
        float v;
        memcpy(&v, b + (off - layout::kXfPos), 4);
        return v;
    };
    auto w = [&](uint32_t off) {
        int16_t v;
        memcpy(&v, b + (off - layout::kXfPos), 2);
        return (float)v;
    };
    const float K = a.squareSize;
    const float lx = f(layout::kXfPos) + w(layout::kXfSquareX) * K, ly = f(layout::kXfPos + 4), lz = f(layout::kXfZ) + w(layout::kXfSquareZ) * K;
    const float s0 = f(layout::kXfScale), s1 = f(layout::kXfScale + 4), s2 = f(layout::kXfScale + 8);
    const float qx = f(layout::kXfRotation), qy = f(layout::kXfRotation + 4), qz = f(layout::kXfRotation + 8), qw = f(layout::kXfRotation + 12);
    const float ox = f(layout::kXfOffset), oy = f(layout::kXfOffset + 4), oz = f(layout::kXfOffset + 8);
    const float psx = w(layout::kXfParentSquares), psz = w(layout::kXfParentSquares + 2);
    const bool plain = s0 == 1.0f && s1 == 1.0f && s2 == 1.0f && qx == 0.0f && qy == 0.0f && qz == 0.0f && qw == 1.0f && ox == 0.0f && oy == 0.0f && oz == 0.0f &&
                       psx == 0.0f && psz == 0.0f;
    if (attached) *attached = !plain;
    if (plain)
    {
        out[0] = lx;
        out[1] = ly;
        out[2] = lz;
    }
    else
    {
        // rotate(rotation, scale * local) + offset + parent squares (the standard rotation by a unit quaternion)
        const float vx = lx * s0, vy = ly * s1, vz = lz * s2;
        const float tx = 2 * (qy * vz - qz * vy), ty = 2 * (qz * vx - qx * vz), tz = 2 * (qx * vy - qy * vx);
        out[0] = vx + qw * tx + (qy * tz - qz * ty) + ox + psx * K;
        out[1] = vy + qw * ty + (qz * tx - qx * tz) + oy;
        out[2] = vz + qw * tz + (qx * ty - qy * tx) + oz + psz * K;
    }
    for (int i = 0; i < 3; ++i)
        if (!(out[i] > -1.0e7f && out[i] < 1.0e7f)) return false;
    return true;
}

static float Distance3(const float a[3], const float b[3])
{
    const float dx = a[0] - b[0], dy = a[1] - b[1], dz = a[2] - b[2];
    return sqrtf(dx * dx + dy * dy + dz * dz);
}

#include "bounty.inc"

// The game's hearing range, in metres, for a line of this sound set-up (record +0x138): its live setting (0x28 -> 30 m by
// default, 0x29 -> 15 m, anything else -> 10 m); the default while the setting does not read as a sensible number. *live:
// the game's own value was used.
static float HearingRange(uint32_t kind, bool* live = nullptr)
{
    const int i = kind == 0x28 ? 0 : kind == 0x29 ? 1 : 2;
    float v = 0;
    const bool ok = g_sense.presence && g_sense.hearAt[i] && FRd(g_sense.hearAt[i], v) && v >= 1.0f && v <= 1000.0f;
    if (live) *live = ok;
    return ok ? v : layout::kHearDefault[i];
}

// ... for CDBanter's lines: from 0.7.12 their own range, the setting hearingRangeMeters (80 m by default), written into each
// line's record (line.inc); where the record check did not pass, the game's range for the kind of line CDBanter sends now
// (its "line look" setting), as in 0.7.11.
static float LineHearingRange(bool* live = nullptr)
{
    if (g_line.ownRange)
    {
        if (live) *live = true;
        return OwnHearRangeM();
    }
    return HearingRange(kLineLooks[LineLookIndex()].kind, live);
}

// The end of a "too far" sentence, in plain words: "lines are heard up to 80 m" (CDBanter's own range, the setting; 0.7.12)
// or, where the record check did not pass, "the game lets them be heard up to 10 m".
static std::string HeardUpTo(float range)
{
    char b[80];
    sprintf_s(b, g_line.ownRange ? "lines are heard up to %.0f m" : "the game lets them be heard up to %.0f m", range);
    return b;
}

// Is this speaker too far from the character you play for a line to be heard (checked before a line is sent, 0.7.11; from
// 0.7.12 against CDBanter's own range)? The game's own measure; a position that cannot be read counts as too far (*dist -1).
// False for the character you play, while no character is steered, and where the route is not found (the game decides).
// Any thread.
static bool SpeakerTooFar(uintptr_t speaker, float* dist, float* range)
{
    *dist = -1.0f;
    *range = LineHearingRange();
    if (!g_sense.presence) return false;
    const uintptr_t me = CheckedActor(g_lastSteered);
    if (!me || speaker == me) return false;
    float a[3], b[3];
    if (!XformPosition(me, a) || !XformPosition(speaker, b)) return true;
    *dist = Distance3(a, b);
    return *dist > *range;
}

// The hold per companion (background thread, SenseRead): with you once within 80 m; away only after more than 5 m beyond
// it for kPresenceLeaveMs.
struct PresenceTrack { bool with = false; DWORD farSince = 0; };
static PresenceTrack g_presTrack[3];

// How a companion stands, in plain words: "with you, 4 m away", "with you, 84 m away - too far to be heard (lines are heard
// up to 80 m)", "120 m away (with you means within 80 m)", "not in your party", ... (Now, details, the log).
static std::string PresenceWords(const Situation& s, int cast)
{
    if (cast < 0 || cast > 2) return "";
    char b[200];
    const float d = s.presDist[cast];
    switch (s.presWhy[cast])
    {
    case PresSteered: return "you are playing them";
    case PresNotListed: return "not in the world (not among the game's characters)";
    case PresNotInWorld: return "not summoned (not in the world by the game's own test)";
    case PresNotInParty: return "not in your party";
    case PresNotFollowing: return "not summoned (not following you, by the game's own accompany list)";
    case PresFollowUnknown: return "whether they follow you cannot be read";
    case PresSamePlace: return "not summoned (their position reads as exactly yours - a spot the game parks characters on, not a place)";
    case PresUnreadable: return "where they are cannot be read";
    case PresTooFar:
        sprintf_s(b, "%.0f m away (with you means within %.0f m)", d, s.presenceByGame ? layout::kPresenceWithinM : 80.0f);
        return b;
    default:
        if (d < 0) return "with you";
        if (s.presenceByGame && d > s.hearRange)
            sprintf_s(b, "with you, %.0f m away - too far to be heard (%s)", d, HeardUpTo(s.hearRange).c_str());
        else sprintf_s(b, "with you, %.0f m away", d);
        return b;
    }
}

static const char* RegionName(uint16_t key)
{
    size_t lo = 0, hi = sizeof(kPlaceNames) / sizeof(kPlaceNames[0]);
    while (lo < hi)
    {
        const size_t mid = (lo + hi) / 2;
        if (kPlaceNames[mid].key < key) lo = mid + 1;
        else hi = mid;
    }
    return lo < sizeof(kPlaceNames) / sizeof(kPlaceNames[0]) && kPlaceNames[lo].key == key ? kPlaceNames[lo].name : nullptr;
}

static int RegionKind(uint16_t key)
{
    for (const PlaceName& p : kPlaceNames)
        if (p.key == key) return p.kind;
    return -1;
}

// Knowledge levels as last read (background thread only).
static std::vector<int32_t> g_knowLevels;
static uintptr_t g_knowArray = 0;
static DWORD g_knowReadAt = 0, g_clockReadAt = 0;
static uint32_t g_clockLast = 0;
static uintptr_t g_clockMgr = 0;

static int QuestStateOf(const Situation& s, uint32_t key)      // -1 = no entry (never started)
{
    if (!s.hasStory) return -1;
    auto it = s.questSeen.find(key);
    if (it != s.questSeen.end()) return it->second;
    const uintptr_t d = StoryEntry(s.questMgr, g_sense.questTab, key);
    uint8_t st = 0;
    const int r = d && FRd(d + layout::kQuestState, st) ? st : -1;
    if (s.questSeen.size() < 20000) s.questSeen[key] = r;
    return r;
}

static int MissionStateOf(const Situation& s, uint32_t key)
{
    if (!s.hasStory) return -1;
    auto it = s.missionSeen.find(key);
    if (it != s.missionSeen.end()) return it->second;
    const uintptr_t d = StoryEntry(s.questMgr, g_sense.missionTab, key);
    uint8_t st = 0;
    const int r = d && FRd(d + layout::kMissionState, st) ? st : -1;
    if (s.missionSeen.size() < 20000) s.missionSeen[key] = r;
    return r;
}

static bool KnowledgeKnown(uint32_t key)
{
    if (!g_sense.knowMgrGlobal) return false;
    const uintptr_t mgr = FRdPtr(g_sense.knowMgrGlobal);
    if (!IsPtr(mgr) || FRdPtr(mgr) != g_sense.vtKnowMgr) return false;
    const int idx = InfoIndexByKey(mgr, key);
    return idx >= 0 && (size_t)idx < g_knowLevels.size() && g_knowLevels[idx] > 0;
}

// ---- the game's clock ------------------------------------------------------------------------------
// The game keeps the time of day as a stored time plus "when it was stored" (its millisecond counter) and a speed;
// the time now is the stored time moved on by (counter now - when stored) x speed, in the game's own time count, in
// which the night (21:00 to 03:00) counts half, so it passes twice as fast. Its routines at image+0x231A180 (the
// field's clock), +0x2307770 (time -> count) and +0x2307670 (count -> time); FINDINGS.md has the details.

struct GameClock { uint32_t day, hour, minute, second, ms; uint8_t weekday, pad; uint16_t speed; uint64_t storedAt; };
static_assert(sizeof(GameClock) == layout::kDayRecSize, "the game's time record is 32 bytes");

static uint64_t ClockToCount(const GameClock& c)
{
    const uint64_t t = ((uint64_t)(c.hour * 60 + c.minute) * 60 + c.second) * 1000 + c.ms;
    const uint64_t d = (uint64_t)c.day * layout::kGameDayCount;
    if (t < 10800000) return d + t / 2;                     // before 03:00: counts half
    if (t < 75600000) return d + t - 5400000;               // 03:00 to 21:00
    return d + (t + 64800000) / 2;                          // after 21:00: counts half
}

static void CountToClock(uint64_t total, GameClock& c)
{
    const uint64_t day = total / layout::kGameDayCount;
    uint64_t t = total - day * layout::kGameDayCount;
    if (t < 5400000) t *= 2;
    else if (t < 70200000) t += 5400000;
    else t = t * 2 - 64800000;
    c.day = (uint32_t)day;
    c.weekday = (uint8_t)(day % 7);
    c.ms = (uint32_t)(t % 1000);
    const uint64_t s = t / 1000;
    c.second = (uint32_t)(s % 60);
    c.minute = (uint32_t)(s / 60 % 60);
    c.hour = (uint32_t)(s / 3600 % 24);
}

// The time of day on the game's clock, read the way the game's own field clock works it out. False = not known now.
static bool ReadDayClock(uintptr_t field, Situation& s)
{
    const SenseApi& a = g_sense;
    uint8_t still = 0;
    uint16_t index = 0xFFFF;
    if (!FRd(field + a.stillOff, still) || !FRd(field + a.fieldIndexOff, index)) return false;
    GameClock c{};
    bool fixed = false;
    if (index != 0xFFFF)
    {
        // a field (a separate map) may have a fixed time of day of its own, in the game's field table
        const uintptr_t table = FRdPtr(a.fieldTableGlobal);
        if (!IsPtr(table) || FRdPtr(table) != a.vtFieldTable) return false;
        const uintptr_t rec = InfoRecordByIndex(table, index);
        uint8_t on = 0;
        if (rec && FRd(rec + a.fixedFlagOff, on) && on)
        {
            if (!FRd(rec + a.fixedTimeOff, c)) return false;
            fixed = true;
        }
    }
    if (!fixed)
    {
        if (!FRd(a.dayRecord, c)) return false;
        if (!still)
        {
            uint64_t base = 0, micro = 0, offset = 0;
            if (!FRd(a.msBase, base) || !FRd(a.msMicro, micro) || !FRd(a.dayOffset, offset) || !base) return false;
            const uint64_t now = base + micro / 1000 + offset;
            // (the bound only keeps the multiplication from overflowing: 2^46 ms is over 2,000 years)
            if (now > c.storedAt && now - c.storedAt < (1ull << 46)) CountToClock(ClockToCount(c) + (now - c.storedAt) * c.speed, c);
        }
    }
    if (c.hour >= 24 || c.minute >= 60 || c.second >= 60) return false;
    s.hasTime = true;
    s.timeStill = !fixed && still;
    s.timeFixed = fixed;
    s.timeMin = (uint16_t)(c.hour * 60 + c.minute);
    s.timeSec = (uint8_t)c.second;
    s.gameDay = c.day;
    return true;
}

// What reading the time of day and the weather costs, measured on every reading (background thread only).
static LONGLONG g_dayCostTicks = 0;
static long g_dayCostReads = 0;

// Time of day and weather: one object (the current field), a handful of small reads.
static void ReadDayAndWeather(Situation& s)
{
    if (!g_sense.daytime && !g_sense.weather) return;
    LARGE_INTEGER t0, t1;
    QueryPerformanceCounter(&t0);
    if (const uintptr_t field = CurrentField())
    {
        uint32_t bits = 0;
        // 0 = not worked out yet (the game sets one of rain, snow or dry every time it works the weather out)
        if (g_sense.weather && FRd(field + g_sense.weatherOff, bits) && bits && bits < (1u << kWeatherKindCount))
        {
            s.hasWeather = true;
            s.weatherBits = bits;
        }
        if (g_sense.daytime) ReadDayClock(field, s);
    }
    QueryPerformanceCounter(&t1);
    g_dayCostTicks += t1.QuadPart - t0.QuadPart;
    if (++g_dayCostReads == 2000)
    {
        LARGE_INTEGER f;
        QueryPerformanceFrequency(&f);
        Log("situation: reading the time of day and the weather took %.2f microseconds per reading (average of 2000 readings)",
            g_dayCostTicks * 1.0e6 / f.QuadPart / 2000.0);
    }
}

static int DayPhaseOf(int minutes)               // index into kDayPhases
{
    for (int i = 0; i < kDayPhaseCount; ++i)
    {
        const DayPhase& p = kDayPhases[i];
        if (p.from < p.to ? (minutes >= p.from && minutes < p.to) : (minutes >= p.from || minutes < p.to)) return i;
    }
    return kDayPhaseCount - 1;
}

static std::string ClockText(int minutes)
{
    char buf[8];
    sprintf_s(buf, "%02d:%02d", minutes / 60 % 24, minutes % 60);
    return buf;
}

// "rain, clouds": the weather kinds of a set of bits, in everyday words; what falls (or that nothing does) first, then
// storm, then the sky, fog and wind.
static std::string WeatherWords(uint32_t bits, const char* sep = ", ")
{
    static const char* const order[] = {"rainy", "snowy", "sunny", "storm", "cloudy", "fog", "windy"};
    std::string out;
    for (const char* key : order)
        for (int i = 0; i < kWeatherKindCount; ++i)
            if (!strcmp(kWeatherKinds[i].key, key) && (bits & (1u << i))) out += (out.empty() ? "" : sep) + std::string(kWeatherKinds[i].shown);
    return out.empty() ? "none" : out;
}

// ---- body temperature ----------------------------------------------------------------------------
// re\inv\temp\FINDINGS.md, sections B and D. The route itself was found and checked at start (ResolveTemperature).

// A short text of the game's (at most cap - 1 characters), read a page at a time so a read never reaches past where it ends.
// 1 = read, 0 = longer than that (so not a stage name), -1 = not readable.
static int ReadShortText(uintptr_t p, char* out, size_t cap)
{
    size_t got = 0;
    out[0] = 0;
    while (got + 1 < cap)
    {
        const size_t room = 0x1000 - (size_t)((p + got) & 0xFFF);
        const size_t n = std::min(room, cap - 1 - got);
        if (!FReadMem(p + got, out + got, n)) return -1;
        for (size_t i = got; i < got + n; ++i)
            if (!out[i]) return 1;
        got += n;
    }
    out[cap - 1] = 0;
    return 0;
}

// The game's own tables on the route: its index for the Temperature status must lead to the status record with key 1000014,
// and its stage-name table must hold each of the seven stage names exactly once (compared ignoring case, as the game does);
// each stage's number is its place in that table, given at run time, so it is looked up by its name. 1 = they check out,
// 0 = not readable yet, -1 = they do not (`why`).
// The global holds a pointer to the data object, whose first field points at the data root: two steps before +0x08
// (code 0x14249967F and 0x14191E159: mov rax,[global]; mov rax,[rax]; mov rdx,[rax+8]). Confirmed on the running game
// 2026-11-21 (plugin 0.7.4 skipped the second step and found no tables).
static uintptr_t TempDataRoot(const SenseApi& a)
{
    const uintptr_t obj = FRdPtr(a.tempRoot);
    return IsPtr(obj) ? FRdPtr(obj) : 0;
}

static int TempTablesCheck(SenseApi& a, char* why, size_t whyN)
{
    why[0] = 0;
    const uintptr_t root = TempDataRoot(a);
    const uintptr_t r1 = IsPtr(root) ? FRdPtr(root + a.tempRootA) : 0;
    const uintptr_t r2 = IsPtr(r1) ? FRdPtr(r1 + a.tempRootB) : 0;
    const uintptr_t names = IsPtr(r1) ? FRdPtr(r1 + a.tempNamesOff) : 0;
    const uintptr_t infoMgr = FRdPtr(a.tempInfoGlobal);
    uint16_t index = 0xFFFF;
    if (!IsPtr(r2) || !IsPtr(names) || !IsPtr(infoMgr) || !FRd(r2 + a.tempIndexOff, index)) return 0;
    uint32_t key = 0;
    if (!InfoKeyByIndex(infoMgr, index, &key)) return 0;
    if (key != layout::kStatusTemperature)
    {
        sprintf_s(why, whyN, "the game's own index for its Temperature status leads to status %u, not %u", key, layout::kStatusTemperature);
        return -1;
    }
    const uint32_t n = FRd32(names + a.tempNamesCount);
    const uintptr_t list = FRdPtr(names + a.tempNamesList);
    if (!n || !IsPtr(list)) return 0;
    if (n > 1024)
    {
        sprintf_s(why, whyN, "the game's list of stage names has an odd size (%u)", n);
        return -1;
    }
    std::vector<uintptr_t> objs(n);
    if (!FReadMem(list, objs.data(), (size_t)n * 8)) return 0;
    int at[kTempStageCount];
    for (int& x : at) x = -1;
    for (uint32_t i = 0; i < n; ++i)
    {
        const uintptr_t text = IsPtr(objs[i]) ? FRdPtr(objs[i]) : 0;    // a string object: +0 -> its characters
        char name[24];
        const int got = text >= 0x10000 ? ReadShortText(text, name, sizeof(name)) : -1;
        if (got < 0) return 0;
        if (got == 0) continue;
        for (int k = 0; k < kTempStageCount; ++k)
            if (!_stricmp(name, kTempStages[k].game))
            {
                if (at[k] >= 0)
                {
                    sprintf_s(why, whyN, "the game's list of stage names holds '%s' more than once", kTempStages[k].game);
                    return -1;
                }
                at[k] = (int)i;
            }
    }
    for (int k = 0; k < kTempStageCount; ++k)
        if (at[k] < 0 || at[k] > 255)
        {
            if (at[k] < 0) sprintf_s(why, whyN, "the game's list of stage names has no '%s'", kTempStages[k].game);
            else sprintf_s(why, whyN, "the game's number for '%s' does not fit its stage list", kTempStages[k].game);
            return -1;
        }
    for (int k = 0; k < kTempStageCount; ++k) a.tempNumber[k] = (uint8_t)at[k];
    return 1;
}

// Checks the game's tables until they check out, once a second. Before the player is in the world a check that does not pass
// is tried again (the game may still be filling them in); in the world its answer is final. Background thread.
static void TempTablesTick(bool inWorld, DWORD now)
{
    SenseApi& a = g_sense;
    if (!a.temperature || a.tempTables != 0) return;
    if (g_tempCheckAt && now - g_tempCheckAt < 1000) return;
    g_tempCheckAt = now ? now : 1;
    char why[160];
    const int r = TempTablesCheck(a, why, sizeof(why));
    static int waitedInWorld = 0;              // checks in the world that found the tables not readable (for one note in the log)
    if (r == 0 && inWorld && ++waitedInWorld == 30)
    {
        const uintptr_t root = TempDataRoot(a);
        const uintptr_t r1 = IsPtr(root) ? FRdPtr(root + a.tempRootA) : 0;
        Log("situation: body temperature - the game's tables still cannot be read after 30 seconds in the world (data root %p, +0x%X %p, names %p, "
            "status table %p); it stays 'not known'", (void*)root, a.tempRootA, (void*)r1, (void*)(IsPtr(r1) ? FRdPtr(r1 + a.tempNamesOff) : 0),
            (void*)FRdPtr(a.tempInfoGlobal));
    }
    if (r > 0)
    {
        a.tempTables = 1;
        a.tempWhy[0] = 0;
        Log("situation: body temperature - the game's tables check out: its Temperature status is key %u; its stage numbers are Freeze %u, "
            "FreezePhase1 %u, Cold %u, None %u, Hot %u, BurnPhase1 %u, Burn %u", layout::kStatusTemperature, a.tempNumber[0], a.tempNumber[1], a.tempNumber[2],
            a.tempNumber[3], a.tempNumber[4], a.tempNumber[5], a.tempNumber[6]);
    }
    else if (r < 0 && inWorld)
    {
        a.tempTables = -1;
        strcpy_s(a.tempWhy, why);
        Log("situation: body temperature CANNOT be read: %s", why);
    }
}

// The game's stage for the body temperature of the character steered: status part (checked by its class) -> elemental block
// (which points back at it) -> its sorted list of (status key, stage number). No entry for Temperature means "normal", as in
// the game. Anything unexpected (another class, a count above 16, a number that is none of the seven stages): not known now.
static void ReadTemperature(Situation& s)
{
    const SenseApi& a = g_sense;
    if (!a.temperature || a.tempTables != 1 || !s.steered) return;
    // why it is not known, once per kind of reason, for the log of the first play sessions (the route is UNCONFIRMED)
    static unsigned noted = 0;
    auto note = [](unsigned bit, const char* what, uintptr_t v) {
        if (noted & bit) return;
        noted |= bit;
        Log("situation: the body temperature is not known: %s (%p)", what, (void*)v);
    };
    const uintptr_t part = PartOf(s.steered, a.tempStatusSlot, 0);
    const uintptr_t status = part && FRdPtr(part) == a.vtStatusPart ? part : 0;
    if (!status)
    {
        if (part) note(1, ("the steered character's status part is of another class: " + ClassOf(part)).c_str(), part);
        return;
    }
    const uintptr_t block = FRdPtr(status + a.tempBlockOff);
    uint32_t n = 0;
    if (!IsPtr(block) || FRdPtr(block) != status) return note(2, "its elemental block is missing or does not point back at the status part", block);
    if (!FRd(block + a.tempStateCount, n) || n > layout::kTempMaxEntries) return note(4, "its stage list has more entries than believable (or cannot be read)", n);
    int number = -1;
    if (n)
    {
        uint8_t ent[layout::kTempMaxEntries * 8];
        const uintptr_t list = FRdPtr(block + a.tempStateList);
        if (!IsPtr(list) || !FReadMem(list, ent, (size_t)n * 8)) return note(8, "its stage list cannot be read", list);
        for (uint32_t i = 0; i < n; ++i)
        {
            uint32_t key = 0;
            memcpy(&key, ent + 8 * i, 4);
            if (key == layout::kStatusTemperature) number = ent[8 * i + 4];
        }
    }
    int stage = number < 0 ? kTempNormal : -1;
    for (int k = 0; k < kTempStageCount && stage < 0; ++k)
        if (a.tempNumber[k] == number) stage = k;
    if (stage < 0)
    {
        static int odd = -1;
        if (odd != number)
        {
            odd = number;
            Log("situation: the body temperature has the game's stage number %d, which is none of its seven stages (taken as not known)", number);
        }
        return;
    }
    s.hasTemp = true;
    s.tempStage = stage;
}

// The Visione's reading mode on the character steered (the main character as well, when another one is steered): its special-
// mode part (class checked) -> the list of modes on now; each mode holds its place in the game's mode table, compared with the
// places of ReadMemory and ReadMemory_NotMoveLimit found in that table. The part's slots name the scene that switched the mode
// on. Anything unexpected (another class, more than 16 modes): not readable now.
static void ReadVisione(Situation& s)
{
    const SenseApi& a = g_sense;
    if (!a.visione || a.visTables != 1 || !s.steered) return;
    const uintptr_t who[2] = {s.steered, s.mainChar != s.steered ? s.mainChar : 0};
    for (uintptr_t actor : who)
    {
        if (!actor) continue;
        const uintptr_t part = PartOf(actor, a.spSlot, a.vtSpecialPart);
        if (!part) continue;
        uint32_t n = 0;
        const uintptr_t list = FRdPtr(part + a.spList);
        if (!FRd(part + a.spCount, n) || n > layout::kSpecialMaxModes || (n && !IsPtr(list))) continue;
        uintptr_t modes[layout::kSpecialMaxModes] = {};
        if (n && !FReadMem(list, modes, (size_t)n * 8)) continue;
        s.hasVisione = true;
        int on = -1;
        for (uint32_t i = 0; i < n; ++i)
        {
            uint16_t idx = 0xFFFF;
            if (!IsPtr(modes[i]) || !FRd(modes[i] + a.spIndex, idx)) continue;
            if ((int)idx != a.visIndex[0] && (int)idx != a.visIndex[1]) continue;
            on = idx;
            uint8_t ready = 0;
            s.visioneReady = FRd(modes[i] + a.spReady, ready) && ready;
        }
        if (on < 0) continue;
        s.visioneOn = true;
        // the scene that switched it on: the slot holding this mode, else the only slot in use
        uint64_t only = 0;
        int used = 0;
        for (uint32_t off = 0; off + a.spSlotStride <= a.spSlotSpan; off += a.spSlotStride)
        {
            uint16_t idx = 0xFFFF;
            uint64_t h = 0;
            if (!FRd(part + a.spSlots + off, idx) || idx == 0xFFFF || !FRd(part + a.spSlots + off + a.spSlotHandle, h) || !(h & 0x1FFFFFFF)) continue;
            ++used;
            only = h;
            if ((int)idx == on) s.visioneStage = h;
        }
        if (!s.visioneStage && used == 1) s.visioneStage = only;
        return;
    }
}

// ---- the game's line routine: scripted scenes, and naming a refusal ---------------------------------

// (g_lastSteered, g_lastMain: declared with the presence reading above)

// Read only. Never call the game's object/owner accessors or retain their pointers.
// A field key names a scene object, whose owner has the stage component.
static uintptr_t FieldStageOwner(uint32_t key)
{
    if (!g_sense.stageTableGlobal || (key & 0x30000000u) != 0x10000000u) return 0;
    const uintptr_t root = FRdPtr(g_sense.stageTableGlobal);
    const uintptr_t table = IsPtr(root) ? FRdPtr(root + 0x10) : 0;
    const uintptr_t obj = FindKeyInManager(table, key);
    uint8_t flags = 0;
    if (!obj || !FRd(obj + 0x5E, flags) || !(flags & 4)) return 0;
    const uintptr_t owner = FRdPtr(obj + 0xD0);
    return IsPtr(owner) && InImage(FRdPtr(owner)) ? owner : 0;
}

static uintptr_t StageManager(uintptr_t steered)
{
    uintptr_t actor = 0;
    if (g_sense.fieldStage)
        if (const uintptr_t field = CurrentField())
        {
            const uint32_t key = FRd32(field + g_sense.fieldStageKeyOff);
            if (key) actor = g_sense.stageTableGlobal ? FieldStageOwner(key) : FindActorByKey(key);
        }
    auto managerOf = [](uintptr_t owner, uint32_t slot, uint32_t offset) -> uintptr_t {
        const uintptr_t part = owner ? PartOf(owner, slot, 0) : 0;
        const uintptr_t mgr = part ? FRdPtr(part + offset) : 0;
        return IsPtr(mgr) && InImage(FRdPtr(mgr)) ? mgr : 0;
    };
    if (const uintptr_t mgr = managerOf(actor, g_sense.stagePartSlot, g_sense.stageMgrOff)) return mgr;
    if (const uintptr_t mgr = managerOf(steered, layout::kCompStage, 0x18)) return mgr;
    const uintptr_t main = g_lastMain;
    return main && main != steered ? managerOf(CheckedActor(main), layout::kCompStage, 0x18) : 0;
}

static bool StageHandles(uintptr_t steered, uint64_t* playing, uint64_t* exclusive)
{
    const uintptr_t mgr = g_sense.whyStage ? StageManager(steered) : 0;
    uint64_t a = 0, b = 0, p = 0;
    if (!mgr || !FRd(mgr + g_sense.stagePlaying, p) || !FRd(mgr + g_sense.stageExclA, a) || !FRd(mgr + g_sense.stageExclB, b)) return false;
    *playing = p;
    *exclusive = (a & 0x1FFFFFFF) ? a : b;
    return true;
}

// (0.5.0) Game's thread: the scripted scene a line of ours has to belong to for the game to show it now, 0 = none. A scene can
// keep the talking to itself after its cutscene, while you already play (the fight after Beatrice is found: the scene's
// number stayed for the whole fight, its cutscene handle was 0). The game then lets only lines of that scene through
// (its test of the line's own scene, record +0x28); the shouts of the enemies there carry the scene's number, and so does ours.
// While a cutscene plays nothing is said, but a line meant for it (0.6.0, `inCutscene`): the game lets a line through whose scene
// is the cutscene that plays. 0 then = none plays now.
static uint64_t SceneForOurLine(bool inCutscene)
{
    uint64_t playing = 0, exclusive = 0;
    if (!StageHandles(CheckedActor(g_lastSteered), &playing, &exclusive)) return 0;
    if (inCutscene) return (playing & 0x1FFFFFFF) ? playing : 0;
    if (playing & 0x1FFFFFFF) return 0;
    return (exclusive & 0x1FFFFFFF) ? exclusive : 0;
}

// Game's thread, right after a refusal: the values the game's routine checked. Plain reads only.
static void ReadRefusalFacts(uintptr_t manager, uintptr_t speaker, float range, uint8_t check, RefusalFacts* f)
{
    *f = RefusalFacts();
    f->have = true;
    f->range = range;
    f->hearingCheck = check;
    // a line without a range of its own (the largest float - CDBanter's where the record check did not pass) is held to the
    // game's setting for its kind (0.7.11; the game compares squared distances). From 0.7.12 ours normally carry their own.
    if (range >= 3.0e38f && g_sense.presence)
    {
        const float r = LineHearingRange();
        f->range = r * r;
    }
    const SenseApi& a = g_sense;
    uint32_t speakerKey = 0;
    FRd(speaker + 0x60, speakerKey);
    if (const uintptr_t status = PartOf(speaker, layout::kCompStatus, 0))
    {
        uint8_t b = 0;
        if (FRd(status + layout::kStatusBlocked, b)) f->speakerBlocked = b ? 1 : 0;
    }
    const uintptr_t who[2] = {g_lastSteered, g_lastMain};
    for (int i = 0; i < 2 && a.whyGroup; ++i)
    {
        const uintptr_t actor = CheckedActor(who[i]);
        const uintptr_t ctl = actor ? PartOf(actor, layout::kCompCharControl, 0) : 0;
        const uintptr_t obj = ctl ? FRdPtr(ctl + a.grpObj) : 0;
        const uintptr_t grp = IsPtr(obj) ? FRdPtr(obj + a.grpPtr) : 0;
        if (!IsPtr(grp)) continue;
        f->groupSeen[i] = true;
        f->groupClass[i] = FRdPtr(grp);
        FRd(grp + a.grpFlag, f->groupFlag[i]);
        const uint32_t n = std::min<uint32_t>(FRd32(grp + a.grpCount), 64);
        const uintptr_t list = FRdPtr(grp + a.grpList);
        for (uint32_t k = 0; k < n && IsPtr(list); ++k)
        {
            const uintptr_t e = FRdPtr(list + 8 * k);
            if (IsPtr(e) && FRd32(e + a.grpKey) == speakerKey) f->groupHas[i] = true;
        }
    }
    const uintptr_t root = FRdPtr(g_line.mgrGlobal);
    const uintptr_t hub = IsPtr(root) ? FRdPtr(root + g_line.offA) : 0;
    if (a.whyScene && IsPtr(hub))
    {
        const uintptr_t p1 = FRdPtr(hub + a.sceneA);
        const uintptr_t p2 = IsPtr(p1) ? FRdPtr(p1 + a.sceneB) : 0;
        const uintptr_t p3 = IsPtr(p2) ? FRdPtr(p2 + a.sceneC) : 0;
        if (IsPtr(p3) && FRd(p3 + a.sceneValue, f->sceneValue) && FRd(a.sceneLimitAt, f->sceneLimit))
        {
            f->sceneSeen = true;
            const uintptr_t list = FRdPtr(hub + a.seqList);
            const uint32_t n = std::min<uint32_t>(FRd32(hub + a.seqCount), 64);
            for (uint32_t k = 0; k < n && IsPtr(list) && !f->sceneSequence; ++k)
            {
                uint64_t h = 0;
                if (FRd(list + (uintptr_t)k * a.seqItem + 0x18, h) && (h & 0x1FFFFFFF)) f->sceneSequence = h;
            }
        }
    }
    f->stageSeen = StageHandles(CheckedActor(g_lastSteered), &f->cutscene, &f->exclusiveStage);
    uint8_t st[0x50] = {};
    if (FReadMem(manager + 0x88, st, sizeof(st)))
    {
        f->managerSeen = true;
        memcpy(&f->exclusive, st, 8);
        memcpy(&f->floor, st + 0x10, 8);
        memcpy(&f->partner, st + 0x1C, 4);
        f->style = st[0x28];
        memcpy(&f->groupA, st + 0x44, 4);
        memcpy(&f->groupB, st + 0x48, 4);
    }
    if (a.inspect)
        if (const uintptr_t know = PartOf(CheckedActor(g_lastMain), layout::kCompKnow, a.vtKnowPart))
        {
            uintptr_t p = 0;
            if (FRd(know + layout::kKnowInspect, p)) f->inspecting = p ? 1 : 0;
        }
    float ps[3], pl[3];
    const uintptr_t listener = CheckedActor(g_lastSteered);
    // the distance the way the game measures it (the transform parts, 0.7.11); the control parts where that route is not found
    if (listener && (g_sense.presence ? XformPosition(speaker, ps) && XformPosition(listener, pl) : ReadPosition(speaker, ps) && ReadPosition(listener, pl)))
    {
        const float dx = ps[0] - pl[0], dy = ps[1] - pl[1], dz = ps[2] - pl[2];
        f->distance = sqrtf(dx * dx + dy * dy + dz * dz);
        f->distanceSeen = true;
    }
}

// The first reason the game's routine would give, in its own order, in plain words; and every value it checked (for
// the log). *clears (0.7.11): the reason goes away by itself soon - a scene change, a cutscene or scripted scene, the game's
// own talk, a talk with someone, inspecting, a quest talk; not so: the speaker unable to speak, not in the group around the
// player, too far away, or no reason given. Our own threads.
static std::string RefusalWords(const RefusalFacts& f, const char* who, std::string* values = nullptr, bool* clears = nullptr)
{
    bool scratch = false;
    bool& clear = clears ? *clears : scratch;
    clear = false;
    char buf[900];
    sprintf_s(buf, "speaker blocked %d; group (steered) seen %d has %d flag %u class %s; group (main) seen %d has %d flag %u class %s; scene change %s %.3f (limit %.3f, "
                   "running sequence %llX); scripted scene %s %llX, exclusive %llX; manager %s: exclusive %llX, floor %llX, partner %X, style %u, group %X/%X; "
                   "inspecting %d; distance %s %.1f m, hearing range value %g (test %s)",
              f.speakerBlocked, f.groupSeen[0], f.groupHas[0], f.groupFlag[0], f.groupClass[0] ? ClassOf((uintptr_t)&f.groupClass[0]).c_str() : "-", f.groupSeen[1],
              f.groupHas[1], f.groupFlag[1], f.groupClass[1] ? ClassOf((uintptr_t)&f.groupClass[1]).c_str() : "-", f.sceneSeen ? "read" : "not read", f.sceneValue,
              f.sceneLimit, (unsigned long long)f.sceneSequence, f.stageSeen ? "read" : "not read", (unsigned long long)f.cutscene,
              (unsigned long long)f.exclusiveStage, f.managerSeen ? "read" : "not read", (unsigned long long)f.exclusive, (unsigned long long)f.floor, f.partner,
              f.style, f.groupA, f.groupB, f.inspecting, f.distanceSeen ? "read" : "not read", f.distance, f.range, f.hearingCheck ? "on" : "off");
    if (values) *values = buf;
    std::string w = who;
    if (f.speakerBlocked == 1) return "the game marks " + w + " as unable to speak right now";
    for (int i = 0; i < 2; ++i)
        if (f.groupSeen[i] && (!f.groupHas[i] || !f.groupFlag[i]))
        {
            // (the group's class name, where the program still holds class names - Steam build 27311695 does not)
            const std::string& cls = ClassOf((uintptr_t)&f.groupClass[i]);
            return "a group around the character you play does not include " + w + " as a speaker" + (cls.empty() ? std::string() : " (the game's '" + cls + "')");
        }
    clear = true;                                 // the reasons from here to the distance clear by themselves
    if (f.sceneSeen && fabsf(f.sceneValue) > f.sceneLimit && !(f.sceneSequence & 0x1FFFFFFF)) return "a scene change is under way";
    if (f.sceneSeen && fabsf(f.sceneValue) > f.sceneLimit) return "a scripted sequence is running during a scene change";
    const bool itsOwn = f.stageSeen && (f.cutscene & 0x1FFFFFFF) && f.lineScene == f.cutscene;   // (0.6.0) sent as part of that cutscene
    if (f.stageSeen && (f.cutscene & 0x1FFFFFFF) && !itsOwn)
    {
        sprintf_s(buf, "a cutscene is running (number %llu); only its own lines may be shown", (unsigned long long)(f.cutscene & 0x1FFFFFFF));
        return buf;
    }
    if (f.stageSeen && (f.exclusiveStage & 0x1FFFFFFF) && f.lineScene != f.exclusiveStage && !itsOwn) return "an exclusive scene is running";
    if (f.managerSeen && (f.exclusive & 0x1FFFFFFF)) return "a scripted sequence has the floor to itself";
    if (f.managerSeen && (f.style == 6 || f.style == 10 || f.style == 11)) return "a character's own talk is on screen";
    if (f.managerSeen && f.partner) return "you are talking with someone";
    if (f.managerSeen && (f.floor & 0x1FFFFFFF) && f.lineScene != f.floor) return "a scripted talk has the floor";
    if (f.inspecting == 1) return "you are inspecting something";
    if (f.managerSeen && f.groupA != 0xFFFFFFFF && f.groupB != 0xFFFFFFFF) return "a quest talk is running";
    clear = false;
    // the record's range: the largest float means "the game's own setting for this kind of line" (not read); otherwise
    // the game compares the squared distance with it (image+0x5F1E6E, +0x5F217C)
    if (f.distanceSeen && f.hearingCheck && f.range < 3.0e38f && f.distance * f.distance > f.range)
    {
        sprintf_s(buf, "%s is too far away to be heard (%.0f m; the line carries %.0f m)", who, f.distance, sqrtf(std::max(0.0f, f.range)));
        return buf;
    }
    if (!f.stageSeen) return "the game gave no reason the plugin can see (scripted scene state unavailable)";
    return "the game gave no reason the plugin can see";
}

// Reads everything. Background thread. `speakers` is the current list of main characters in the world.
static void SenseRead(Situation& s, const std::vector<Speaker>& speakers, DWORD now)
{
    s = Situation();
    if (!g.ready || !g_sense.resolved) return;
    static DWORD mapAt = 0;
    const DWORD real = GetTickCount();
    if (!mapAt || real - mapAt >= 1000)     // what we learned about the memory map is kept for a second
    {
        mapAt = real ? real : 1;
        ForgetRegions();
    }

    // ---- the player's characters
    uintptr_t user;
    uint32_t userKey, offSteered, offMain;
    {
        Guard lk(g_lock);
        user = g_userActor;
        userKey = g_userKey;
        offSteered = g_userOffSteered;
        offMain = g_userOffMain;
    }
    if (user && userKey && FindActorByKey(userKey) == user && IsUserObject(user))
    {
        s.steered = CheckedActor(FRdPtr(user + offSteered));
        s.mainChar = offMain ? CheckedActor(FRdPtr(user + offMain)) : 0;
        if (!s.mainChar) s.mainChar = s.steered;
    }
    s.inWorld = s.steered != 0;
    g_lastSteered = s.steered;
    g_lastMain = s.mainChar;

    // ---- who has the floor (does not need a character)
    const uintptr_t mgr = g_sense.floor ? DialogManager() : 0;
    uint8_t m[0xE0];
    if (mgr && FReadMem(mgr, m, sizeof(m)))
    {
        s.hasFloor = true;
        memcpy(&s.lines, m + layout::kMgrLines, 4);
        memcpy(&s.exclusive, m + layout::kMgrExclusive, 8);
        memcpy(&s.floor, m + layout::kMgrFloor, 8);
        memcpy(&s.gameGap, m + layout::kMgrGap, 4);
        memcpy(&s.partner, m + layout::kMgrPartner, 4);
        s.style = m[layout::kMgrStyle];
        memcpy(&s.speakerKey, m + layout::kMgrSpeaker, 4);
        memcpy(&s.groupA, m + layout::kMgrGroup, 4);
        memcpy(&s.groupB, m + layout::kMgrGroup + 4, 4);
    }
    // ---- pause and loading: hold.inc reads those (HoldTick), the reading gets them after this (HoldIntoSituation)
    // ---- the game's tables for the body temperature, checked once they can be read (also before a save is loaded)
    TempTablesTick(s.inWorld, now);
    VisioneTablesTick(now);
    if (!s.inWorld) return;
    FRd(s.steered + 0x60, s.steeredKey);

    // ---- time of day and weather, body temperature
    ReadDayAndWeather(s);
    ReadTemperature(s);
    ReadVisione(s);

    // ---- who is there. From 0.7.11 (re\inv\presence\FINDINGS.md; the user's rule: "with me means in my current party, as in
    // summoned and near, at least 80 m") a companion is with you when it is in the game's list of characters, summoned (in
    // the world by the game's own test: two bytes of the actor), in your party (the same party handle as the character you
    // play), and within 80 m - its position and yours read the way the game measures distance. A position that cannot be
    // read means away (0.7.10 counted it as with you). The hold: joins at once, leaves only after more than 85 m for 3
    // seconds. While your own party cannot be read: summoned and within 80 m (logged once). Where the route is not found in
    // the game version, the rule of 0.7.10 (within 80 m). (Lines are sent only within the game's hearing range: convo.inc.)
    // From 0.7.13 "summoned" is the game's own accompanying test (AccompanyOf; the in-world bytes and the party alone held for an
    // Oongka who was not following, seen on the running game), and a position exactly on yours counts as away unless that test
    // says the companion follows you.
    s.hasPos = ReadPosition(s.steered, s.pos);
    s.presenceByGame = g_sense.presence;
    s.hearRange = LineHearingRange();
    float mine[3];
    const bool mineOk = g_sense.presence && XformPosition(s.steered, mine);
    const uint64_t myParty = g_sense.presence ? PartyOf(s.steered) : 0;
    s.partyKnown = myParty != 0;
    if (g_sense.presence)
    {
        static int partyLogged = 0;          // 1: said it can be read, 2: said it cannot (each once)
        if (!myParty && !(partyLogged & 2))
        {
            partyLogged |= 2;
            Log("situation: your party cannot be read right now (%s) - 'with you' goes by summoned and within %.0f m until it can",
                !g_sense.party ? "its part is not found in this game version" : "no party part, or no party, on the character you play",
                layout::kPresenceWithinM);
        }
        else if (myParty && !(partyLogged & 1))
        {
            partyLogged |= 1;
            Log("situation: your party can be read (party %llX) - 'with you' needs the same party, summoned and within %.0f m",
                (unsigned long long)myParty, layout::kPresenceWithinM);
        }
    }
    bool listed[3] = {};
    for (const Speaker& sp : speakers)
    {
        if (sp.cast < 0 || sp.cast > 2) continue;
        const int c = sp.cast;
        const uintptr_t actor = FindActorByKey(sp.key) == sp.actor ? sp.actor : 0;
        if (!actor) continue;
        listed[c] = true;
        PresenceTrack& t = g_presTrack[c];
        if (actor == s.steered)
        {
            s.playingAs = sp.cast;
            s.presentMask |= 1u << c;
            s.presWhy[c] = PresSteered;
            s.presDist[c] = 0;
            t = PresenceTrack();
            continue;
        }
        if (!g_sense.presence)
        {
            float theirs[3];
            s.presWhy[c] = PresWith;
            if (s.hasPos && ReadPosition(actor, theirs))
            {
                s.presDist[c] = Distance3(theirs, s.pos);
                if (s.presDist[c] > 80.0f)
                {
                    s.presWhy[c] = PresTooFar;
                    continue;
                }
            }
            s.presentMask |= 1u << c;
            continue;
        }
        uint8_t inA = 0, inB = 0;
        float theirs[3];
        const bool readA = FRd(actor + layout::kActInWorldA, inA), readB = FRd(actor + layout::kActInWorldB, inB);
        const uint64_t theirParty = PartyOf(actor);
        // (0.7.13) summoned = following you by the game's own accompany test; the readings that decide go into the log on a change
        char acc[120] = "";
        const int follows = AccompanyOf(actor, acc, sizeof(acc));
        float d = -1.0f;
        bool riding = false;
        const bool posOk = mineOk && XformPosition(actor, theirs, &riding);
        if (posOk) d = Distance3(theirs, mine);
        char where[48];
        if (posOk) sprintf_s(where, "%.1f m%s", d, riding ? " (riding or carried)" : "");
        else strcpy_s(where, "position not read");
        _snprintf_s(s.presNote[c], sizeof(s.presNote[c]), _TRUNCATE, "%s; in the world %u/%u; %s; %s", acc, readA ? inA : 9, readB ? inB : 9,
                  !myParty ? "your party not read" : theirParty == myParty ? "your party" : "not your party", where);
        if (!readA || !readB || !inA || !inB)
        {
            s.presWhy[c] = PresNotInWorld;
            t = PresenceTrack();
            continue;
        }
        if (myParty && theirParty != myParty)
        {
            s.presWhy[c] = PresNotInParty;
            t = PresenceTrack();
            continue;
        }
        if (g_sense.accompany && follows != 1)
        {
            s.presWhy[c] = follows == 0 ? PresNotFollowing : PresFollowUnknown;
            s.presDist[c] = d;
            t = PresenceTrack();
            continue;
        }
        if (!posOk)
        {
            s.presWhy[c] = PresUnreadable;
            t = PresenceTrack();
            continue;
        }
        s.presDist[c] = d;
        // exactly your spot: where the game parks a character it has not placed - away unless the accompany test says it follows you
        if (d < layout::kSameSpotM && follows != 1)
        {
            s.presWhy[c] = PresSamePlace;
            t = PresenceTrack();
            continue;
        }
        if (d <= layout::kPresenceWithinM)
        {
            t.with = true;
            t.farSince = 0;
        }
        else if (t.with && d > layout::kPresenceWithinM + layout::kPresenceSlackM)
        {
            if (!t.farSince) t.farSince = now ? now : 1;
            if (now - t.farSince >= layout::kPresenceLeaveMs) t = PresenceTrack();
        }
        else if (t.with) t.farSince = 0;     // within the 5 m beyond 80 m: still with you
        if (!t.with)
        {
            s.presWhy[c] = PresTooFar;
            continue;
        }
        s.presWhy[c] = PresWith;
        s.presentMask |= 1u << c;
    }
    for (int c = 0; c < 3; ++c)
        if (!listed[c]) g_presTrack[c] = PresenceTrack();

    // ---- named regions
    if (g_sense.region)
    {
        static DWORD lastSearch = 0;       // looking for the table costs a little; not on every reading
        if (!g_sense.regionMgrGlobal && (!lastSearch || now - lastSearch > 5000))
        {
            lastSearch = now ? now : 1;
            g_sense.regionMgrGlobal = FindGlobalOf(g_sense.vtRegionMgr);
            if (g_sense.regionMgrGlobal) Log("situation: the region table is at image+0x%llX", (unsigned long long)(g_sense.regionMgrGlobal - g_base));
        }
        const uintptr_t table = g_sense.regionMgrGlobal ? FRdPtr(g_sense.regionMgrGlobal) : 0;
        const uintptr_t sync = PartOf(s.steered, layout::kCompTransform, g_sense.vtTransformSync);
        const uintptr_t robj = sync ? FRdPtr(sync + layout::kSyncRegion) : 0;
        if (IsPtr(table) && FRdPtr(table) == g_sense.vtRegionMgr && IsPtr(robj))
        {
            std::vector<uint16_t> idx;
            uint16_t words[4] = {};
            if (FReadMem(robj + 0x20, words, 8))
            {
                for (uint16_t w : words)
                    if (w != 0xFFFF) idx.push_back(w);
                const uint32_t n = FRd32(robj + 0x18);
                const uintptr_t list = FRdPtr(robj + 0x10);
                if (n && n <= 64 && IsPtr(list))
                {
                    uint8_t items[64 * 12];
                    if (FReadMem(list, items, (size_t)n * 12))
                        for (uint32_t i = 0; i < n; ++i)
                        {
                            uint16_t w;
                            memcpy(&w, items + i * 12, 2);
                            if (w != 0xFFFF) idx.push_back(w);
                        }
                }
                s.hasRegions = true;
                for (size_t i = 0; i < idx.size() && idx.size() < 200; ++i)   // add the regions each one lies in
                {
                    uint16_t key = 0, parent = 0xFFFF;
                    if (!InfoKeyByIndex(table, idx[i], &key)) continue;
                    if (std::find(s.regions.begin(), s.regions.end(), key) == s.regions.end()) s.regions.push_back(key);
                    // the parent is in the record; from Steam build 26949954 that is there only while the game uses it
                    const uintptr_t rec = InfoRecordByIndex(table, idx[i]);
                    if (rec && FRd(rec + g_info.regionParent, parent) && parent != 0xFFFF && std::find(idx.begin(), idx.end(), parent) == idx.end())
                        idx.push_back(parent);
                }
                std::sort(s.regions.begin(), s.regions.end());
            }
        }
    }

    // ---- fight (0.7.13): two signals, either counts. (1) The game's own in-battle test, in full, for the character you play and the
    // main character (up to 0.7.12 only its last byte, which is not the answer for Kliff: re\inv\fight\FINDINGS.md). (2) Once a second:
    // a character within 40 m that the game's test puts in a fight with you (its target lists hold you). "Cannot be read" only when
    // neither can be read.
    if (g_sense.battle)
    {
        const uintptr_t who[2] = {s.steered, s.mainChar != s.steered ? s.mainChar : 0};
        char how[2][160] = {};
        int res[2] = {-1, -1};
        for (int i = 0; i < 2; ++i)
            if (who[i]) res[i] = BattleTestOf(who[i], how[i], sizeof(how[i]));
        s.fightTest = res[0] == 1 || res[1] == 1 ? 1 : res[0] == 0 || res[1] == 0 ? 0 : -1;
        static DWORD enemyAt = 0;
        static int enemyLast = -1;
        static char enemyHow[200] = "";
        if (g_sense.battleFull && mineOk && (!enemyAt || now - enemyAt >= layout::kEnemyEveryMs || now < enemyAt))
        {
            enemyAt = now ? now : 1;
            enemyLast = EnemiesFighting(s.steered, s.mainChar, mine, enemyHow, sizeof(enemyHow));
        }
        else if (!g_sense.battleFull || !mineOk)
        {
            enemyLast = -1;
            strcpy_s(enemyHow, g_sense.battleFull ? "your position cannot be read" : "not available in this game version");
        }
        s.fightEnemies = enemyLast;
        s.hasBattle = s.fightTest >= 0 || s.fightEnemies >= 0;
        s.fightingRaw = s.fightTest == 1 || s.fightEnemies > 0;
        const int shown = res[0] == 1 || res[1] != 1 ? 0 : 1;   // the character whose answer decided
        _snprintf_s(s.fightHow, sizeof(s.fightHow), _TRUNCATE, "the game's battle test for the %s: %s; nearby: %s", shown == 0 ? "character you play" : "main character",
                  res[shown] < 0 && res[1 - shown] >= 0 ? how[1 - shown] : how[shown], enemyHow);
    }

    ReadPet(s);
    ReadBounties(s);
    // ---- inspecting, scripted scene
    if (g_sense.inspect)
    {
        const uintptr_t know = PartOf(s.mainChar, layout::kCompKnow, g_sense.vtKnowPart);
        uintptr_t p = 0;
        if (know && FRd(know + layout::kKnowInspect, p))
        {
            s.hasInspect = true;
            s.inspecting = p != 0;
        }
    }
    {
        // the scripted-scene handles where the game's line routine reads them (it refuses our lines while one is set)
        uint64_t playing = 0, exclusive = 0;
        if (StageHandles(s.steered, &playing, &exclusive))
        {
            s.hasCutscene = true;
            s.cutscene = playing & 0x1FFFFFFF;
            s.exclusiveStage = exclusive & 0x1FFFFFFF;
        }
    }

    // ---- story
    if (g_sense.story)
    {
        uintptr_t qp = PartOf(s.steered, layout::kCompQuest, g_sense.vtQuestPart);
        if (!qp) qp = PartOf(s.mainChar, layout::kCompQuest, g_sense.vtQuestPart);
        const uintptr_t qm = qp ? FRdPtr(qp + layout::kQuestPartMgr) : 0;
        if (IsPtr(qm) && FRdPtr(qm) == g_sense.vtQuestMgr)
        {
            s.hasStory = true;
            s.questMgr = qm;
            if (qm != g_clockMgr || now - g_clockReadAt >= 1000 || !g_clockReadAt)
            {
                g_clockMgr = qm;
                g_clockReadAt = now ? now : 1;
                g_clockLast = CountDone(qm, g_sense.questTab, layout::kQuestState) + CountDone(qm, g_sense.missionTab, layout::kMissionState);
            }
            s.storyClock = g_clockLast;
            const uintptr_t first = StoryEntry(qm, g_sense.questTab, layout::kFirstQuest);
            uint8_t st = 0;
            if (first && FRd(first + layout::kQuestState, st) && st == layout::kStateDone && FRd(first + layout::kQuestStart, s.firstQuestTimes[0]) &&
                FRd(first + layout::kQuestEnd, s.firstQuestTimes[1]) && (s.firstQuestTimes[0] || s.firstQuestTimes[1]))
            {
                s.playthrough = Fnv64(s.firstQuestTimes, sizeof(s.firstQuestTimes));
                if (!s.playthrough) s.playthrough = 1;
            }
        }
    }

    // ---- knowledge: once a second, compare with the last reading
    if (g_sense.knowledge)
    {
        static DWORD lastSearch = 0;
        if (!g_sense.knowMgrGlobal && (!lastSearch || now - lastSearch > 5000))
        {
            lastSearch = now ? now : 1;
            g_sense.knowMgrGlobal = FindGlobalOf(g_sense.vtKnowMgr);
            if (g_sense.knowMgrGlobal) Log("situation: the knowledge table is at image+0x%llX", (unsigned long long)(g_sense.knowMgrGlobal - g_base));
        }
        const uintptr_t table = g_sense.knowMgrGlobal ? FRdPtr(g_sense.knowMgrGlobal) : 0;
        const uintptr_t know = PartOf(s.mainChar, layout::kCompKnow, g_sense.vtKnowPart);
        const uintptr_t arr = know ? FRdPtr(know + layout::kKnowArray) : 0;
        const uint32_t n = IsPtr(table) && FRdPtr(table) == g_sense.vtKnowMgr ? InfoCount(table) : 0;
        // (0.8.1) the tables made on demand (Steam build 26949954): once per table, the keys in its entries must be found again
        // through its key map at their own places - the two parts of the layout that are not read from the game's code
        static uintptr_t checkedTable = 0;
        static bool tableAgrees = false;
        if (g_info.onDemand && n && n <= 60000 && table != checkedTable)
        {
            int agree = 0, tried = 0;
            for (uint32_t i = 0; i < n && tried < 8; i += 1 + n / 8)
            {
                uint32_t key = 0;
                if (!InfoKeyByIndex(table, i, &key) || !key) continue;
                ++tried;
                if (InfoIndexByKey(table, key) == (int)i) ++agree;
            }
            if (tried)
            {
                checkedTable = table;
                tableAgrees = agree == tried;
                Log("situation: the knowledge table %s (%d of %d entries' keys found again at their places through its key map)",
                    tableAgrees ? "checks out" : "does NOT check out - knowledge is not read", agree, tried);
            }
        }
        if (IsPtr(arr) && n && n <= 60000 && (!g_info.onDemand || (table == checkedTable && tableAgrees)))
        {
            s.hasKnowledge = true;
            if (arr != g_knowArray || g_knowLevels.size() != n || now - g_knowReadAt >= 1000)
            {
                std::vector<uint8_t> raw((size_t)n * 24);
                if (FReadMem(arr, raw.data(), raw.size()))
                {
                    const bool compare = arr == g_knowArray && g_knowLevels.size() == n;
                    std::vector<int32_t> levels(n);
                    for (uint32_t i = 0; i < n; ++i) memcpy(&levels[i], raw.data() + (size_t)i * 24, 4);
                    if (compare)
                        for (uint32_t i = 0; i < n && s.learned.size() < 64; ++i)
                            if (g_knowLevels[i] <= 0 && levels[i] > 0)
                            {
                                uint32_t key = 0;
                                if (InfoKeyByIndex(table, i, &key) && key) s.learned.push_back(key);
                            }
                    {
                        // (0.8.0) a dialogue's lines and branches check knowledge on the thread that plays it (auto.inc CondEval,
                        // under g_lock): the table is swapped under the same lock
                        Guard lk(g_lock);
                        g_knowLevels.swap(levels);
                    }
                    g_knowArray = arr;
                    g_knowReadAt = now;
                }
            }
        }
    }
}

// The supports words for what can be read in this game version (see CONTRACT.md).
static void SenseSupports(std::vector<std::string>& out)
{
    const SenseApi& a = g_sense;
    if (!a.resolved || !g_line.ready) return;
    out.push_back("when:present");
    out.push_back("when:absent");
    out.push_back("when:playingAs");
    out.push_back("when:flagsSet");
    out.push_back("when:flagsClear");
    out.push_back("trigger:interval");
    out.push_back("trigger:companion_joined");
    out.push_back("trigger:companion_left");
    out.push_back("trigger:near_point");
    for (const char* w : {"areas", "trigger:enter_area", "trigger:leave_area", "when:inAreas", "when:notInAreas", "rotations", "trigger:rotation"}) out.push_back(w);
    out.push_back("rotation:own_start");   // (0.9.0, CONTRACT.md 6l) a rotation member keeps its own start, chance and how often
    out.push_back("rotation:if_pick_cannot_play");   // (0.9.1, CONTRACT.md 6m) a rotation's "ifPickCannotPlay": "another" or "wait"
    out.push_back("line:thought");                   // (0.6.0, CONTRACT.md 6x) "thought" on a line: no mouth movement; in a cutscene the narration style
    out.push_back("multi_trigger");                  // (0.9.2, CONTRACT.md 6n) more than one start on a dialogue ("extraTriggers", "extraOwnStarts", "alsoBackup")
    if (a.floor) out.push_back("trigger:idle");
    if (a.region)
    {
        out.push_back("trigger:enter_region");
        out.push_back("trigger:leave_region");
        out.push_back("when:inRegions");
        out.push_back("when:notInRegions");
    }
    if (a.battle)
    {
        out.push_back("trigger:combat_start");
        out.push_back("trigger:combat_end");
        out.push_back("trigger:in_combat");
        out.push_back("when:combat");
    }
    if (a.story)
    {
        out.push_back("trigger:quest_started");
        out.push_back("trigger:quest_completed");
        for (const char* w : {"when:questsDone", "when:questsNotDone", "when:questsActive", "when:missionsDone", "when:missionsNotDone", "when:missionsActive"})
            out.push_back(w);
    }
    if (a.knowledge)
    {
        out.push_back("trigger:knowledge_learned");
        out.push_back("when:knowledgeKnown");
        out.push_back("when:knowledgeUnknown");
    }
    if (a.bounty)
        for (const char* w : {"trigger:bounty_pickup", "trigger:bounty_load", "when:bountyCarry", "when:bountyMaxDistance"}) out.push_back(w);
    if (a.inspect) out.push_back("trigger:inspect");
    if (a.pet)
        for (const char* w : {"trigger:interaction:pet", "trigger:interaction:pet_horse", "trigger:interaction:pet_dog"}) out.push_back(w);
    if (a.daytime)
        for (const char* w : {"when:timeBetween", "when:dayPhaseIs", "trigger:day_phase"}) out.push_back(w);
    if (a.weather)
        for (const char* w : {"when:weatherIs", "when:weatherIsNot", "trigger:weather_change"}) out.push_back(w);
    // the body temperature: only once its route was found and the game's own tables checked out
    if (a.temperature && a.tempTables == 1)
        for (const char* w : {"when:temperatureIs", "when:temperatureIsNot", "trigger:temperature_change"}) out.push_back(w);
    // Visione memories: once the route was found and the game's mode table checked out
    if (a.visione && a.visTables == 1)
        for (const char* w : {"trigger:visione_memory", "hold_visione", "when:lastVisioneIs", "when:lastVisioneToEnd"}) out.push_back(w);
    // the scenes that run (0.5.0): the scene manager's list
    if (a.stageMap && a.whyStage)
        for (const char* w : {"when:duringScenes", "trigger:cutscene_ended"}) out.push_back(w);
}
