// Body temperature stages (plugin 0.7.4, CONTRACT.md; how the game keeps them: re\inv\temp\FINDINGS.md). Written by hand
// from the game's data for build 2.05.00: the seven stages of the elemental material "Player" that Kliff, Damiane and
// Oongka use, from coldest to hottest; bit i in a rule = stage i.
// key: the name in conversations.json and state.json; game: the game's own name (its name table gives each one a number at
// run time, so the plugin looks them up by this text); shown: the word the menu uses; about: what the stage does (the
// developers' comments in the game's data, translated) and its band of body temperature for the playable characters.
struct TempStage { const char* key; const char* game; const char* shown; const char* about; };
static const TempStage kTempStages[] = {
    {"frozen", "Freeze", "frozen solid", "encased in ice, slowed down, damage over time (at or below -399)"},
    {"freezing", "FreezePhase1", "freezing", "damage over time, stamina penalty (-399 to -200)"},
    {"cold", "Cold", "cold", "stamina is used faster and recovers more slowly (-200 to -40)"},
    {"normal", "None", "normal", "no effect (-40 to 140; the game calls it None)"},
    {"hot", "Hot", "hot", "stamina is used faster and recovers more slowly (140 to 200)"},
    {"overheating", "BurnPhase1", "overheating", "damage over time, stamina penalty (200 to 399)"},
    {"burning", "Burn", "on fire", "damage over time, heats the surroundings (above 399)"},
};
static const int kTempStageCount = 7;
static const int kTempNormal = 3;   // "None": also what the game uses when the character has no entry for Temperature
