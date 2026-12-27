"""A tiny made-up game catalogue in the shape of story.json and places.json (CONTRACT.md section 7)."""
import json
import os

import fixture  # noqa: F401  (puts the studio folder on the path)
import catalog

STORY = {
    "chapters": [{"chapter": 0, "group": 1000, "name": "Prologue", "en": "Dead of Night", "quests": [10001]},
                 {"chapter": 7, "group": 1007, "name": "Chapter_7", "en": "Homecoming", "quests": [1000579, 1000597, 1000099]}],
    "quests": [
        {"key": 10001, "name": "Quest_Intro", "en": "Ambush", "chapter": 0, "order_in_chapter": 0, "story_order": 1,
         "group_en": "Dead of Night", "missions": []},
        {"key": 1000579, "name": "Quest_Mist", "en": "Morning Mist", "chapter": 7, "order_in_chapter": 0, "story_order": 20,
         "group_en": "Homecoming", "missions": []},
        {"key": 1000597, "name": "Quest_Ludvig_Boss_Jackal", "en": "Dawn", "chapter": 7, "order_in_chapter": 1,
         "story_order": 21, "group_en": "Homecoming", "missions": [1000004, 1000207]},
        {"key": 1000099, "name": "Quest_Mjordin_Boss_LavaMountain", "en": "Decisive Battle", "chapter": 7,
         "order_in_chapter": 2, "story_order": 22, "group_en": "Homecoming", "missions": []},
        {"key": 2000001, "name": "Quest_Side_Dawn", "en": "Dawn", "chapter": None, "story_order": None,
         "group_en": "Side stories", "missions": []},
        {"key": 2000002, "name": "Quest_NoName", "en": None, "chapter": None, "story_order": None, "missions": []},
        # a boss quest: two missions with their steps (the step lists are "objectives"; FINDINGS.md section 4)
        {"key": 1000894, "name": "Quest_Node_Her_IcemoorCastleRuins_Block", "en": "Lord Amidst the Ruins", "chapter": None,
         "story_order": None, "missions": [1000147, 1000148]},
        {"key": 1000044, "name": "Quest_Node_Dem_LunarJudgment", "en": "Lunar Judgment", "chapter": None,
         "story_order": None, "missions": [1000379, 1000648]},
        {"key": 1000394, "name": "Quest_Node_Kwe_KingMountain_Kutum", "en": "Trembles from Below", "chapter": None,
         "story_order": None, "missions": [1001108, 4294900001]},
        # quests that share an English name (told apart by their first mission / by their country)
        {"key": 1000011, "name": "Quest_Faction_Urdavah_ResearchStop_Reserch_V", "en": "Halted Research", "chapter": None,
         "story_order": None, "missions": [1000600]},
        {"key": 1000031, "name": "Quest_Faction_Urdavah_ResearchStop_Reserch_IV", "en": "Halted Research", "chapter": None,
         "story_order": None, "missions": [1000601]},
        {"key": 1001029, "name": "Quest_Node_ThiefCamp_Her", "en": "Defeat enemies around the camp", "chapter": None,
         "story_order": None, "missions": []},
        {"key": 1001030, "name": "Quest_Node_ThiefCamp_Dem", "en": "Defeat enemies around the camp", "chapter": None,
         "story_order": None, "missions": []},
        {"key": 1000164, "name": "Contents_MiniGame_Seotda", "en": "Duo", "chapter": None, "story_order": None, "missions": []},
        {"key": 1000670, "name": "Func_LevelSequencerSpawn", "en": "Stage collection automatically extracted from Level",
         "chapter": None, "story_order": None, "missions": []},
    ],
    "missions": [
        {"key": 1000004, "name": "Mission_Shadows", "en": "Shadows Over Pailune", "quest": 1000597, "order_in_quest": 0,
         "story_order": [21, 0]},
        {"key": 1000207, "name": "Mission_Supply", "en": "{StaticInfo:Knowledge:Knowledge_X#Driving out the Shadows}",
         "quest": 1000597, "order_in_quest": 1, "story_order": [21, 1]},
        {"key": 4294964385, "name": "Objective_1", "en": "Talk to Tolstein", "quest": 1000597, "order_in_quest": None,
         "parent": 1000004},
        {"key": 1000147, "name": "Mission_William_Find", "en": "The Broken Trail", "quest": 1000894, "order_in_quest": 0,
         "objectives": [4294964941, 4294964940], "parent": None},
        {"key": 1000148, "name": "Mission_DeerKing_Boss", "en": "King of the Fallen Kingdom", "quest": 1000894,
         "order_in_quest": 1, "objectives": [4294964935, 4294964934], "parent": None},
        {"key": 4294964934, "name": "Mission_DeerKing_Boss_1", "en": "Obtain the artifact", "quest": 1000894, "objectives": [],
         "parent": 1000148},
        {"key": 4294964935, "name": "Mission_DeerKing_Boss_0", "en": "Defeat Saigord the Staglord", "quest": 1000894,
         "objectives": [], "parent": 1000148},
        {"key": 4294964940, "name": "Mission_William_Find_1", "en": "Search for Williem in Ivynook", "quest": 1000894,
         "objectives": [], "parent": 1000147},
        {"key": 4294964941, "name": "Mission_William_Find_0", "en": "Meet the lieutenant", "quest": 1000894,
         "objectives": [], "parent": 1000147},
        {"key": 1000379, "name": "Mission_Court_East", "en": "Eastern Court", "quest": 1000044, "order_in_quest": 0,
         "objectives": [4294965964], "parent": None},
        {"key": 1000648, "name": "Mission_Court_West", "en": "Western Court", "quest": 1000044, "order_in_quest": 1,
         "objectives": [4294965961, 4294965958], "parent": None},
        {"key": 4294965964, "name": "Mission_Court_East_0", "en": "Defeat the Full Moon Reaper", "quest": 1000044,
         "objectives": [], "parent": 1000379},
        {"key": 4294965961, "name": "Mission_Court_West_0", "en": "Defeat the Half Moon Reaper", "quest": 1000044,
         "objectives": [], "parent": 1000648},
        {"key": 4294965958, "name": "Mission_Court_West_1", "en": "Defeat the New Moon Reaper", "quest": 1000044,
         "objectives": [], "parent": 1000648},
        # a step with a small key, whose mission is known only from the step list; a mission with a big key that is no step
        {"key": 1001108, "name": "Mission_Kutum_DigSite", "en": "Beneath the Dig Site", "quest": 1000394, "order_in_quest": 0,
         "objectives": [1001748], "parent": None},
        {"key": 1001748, "name": "Mission_Kutum_DigSite_0", "en": "Defeat Kutum", "quest": 1000394, "objectives": []},
        {"key": 4294900001, "name": "Mission_Kutum_After", "en": "Report the dig site", "quest": 1000394, "order_in_quest": 1,
         "objectives": [], "parent": None},
        {"key": 1000600, "name": "Mission_Halted_RedSeaweed", "en": "Halted Red Seaweed Research", "quest": 1000011,
         "order_in_quest": 0, "objectives": [], "parent": None},
        {"key": 1000601, "name": "Mission_Halted_GoldVein", "en": "Halted Gold Vein Research", "quest": 1000031,
         "order_in_quest": 0, "objectives": [], "parent": None},
    ],
    "knowledge": [
        {"key": 1000065, "name": "Knowledge_Node_Abyssone_0001", "en": "Ethereal Pathway", "group_path": "Adventure > The Abyss"},
        {"key": 1003559, "name": "AbyssTransmitter_0001", "en": "Ethereal Pathway", "group_path": "Abyss Gate"},
        {"key": 1000424, "name": "Knowledge_Hp", "en": "Health", "group_path": "TEMP"},
    ],
}
PLACES = {"places": [
    {"key": 1, "name": "Region_Pywel", "english": "Continent of Pywel", "kind": "region.continent", "parent": None},
    {"key": 2, "name": "Region_Kweiden", "english": "Pailune", "kind": "region.country", "parent": 1},
    {"key": 12, "name": "Region_Pailunese_Territory", "english": "Tribal State of Pailune", "kind": "region.state", "parent": 2},
    {"key": 14000, "name": "Region_Pailunese", "english": "Pailune", "kind": "region.area", "parent": 12},
    {"key": 1102, "name": "Region_Pailune_Town", "english": "City of Pailune", "kind": "region.place", "parent": 14000,
     "town_flag": 1},
    {"key": 1103, "name": "Region_Pailune_Castle", "english": "Pailune Castle", "kind": "region.place", "parent": 14000,
     "town_flag": 1},
    {"key": 10149, "name": "Region_Rift", "english": "Ancient Rift", "kind": "region.nature", "parent": 12},
    {"key": 3, "name": "MainField_Multi", "english": "", "kind": "field", "parent": None},
    {"key": 50000, "name": "Node_Something", "english": "A node", "kind": "node", "parent": 1102},
]}


# Visione memories in the shape of data\visione.json (made by re\gen_visione.py; CONTRACT.md 6g)
# "said": what is said in each, in order (web tool 0.6.9)
SINKHOLE_SAID = [
    {"who": "Adult citizen 8 (woman)", "text": "Don't do this, I'm begging you!"},
    {"who": "Kliff", "text": "Who sent you here?"},
    {"who": "Adult citizen 4 (man)", "text": "Myurdin's men. They took the cow too."},
    {"who": "Adult citizen 4 (man)", "text": "There's no bottom! Fall and it's over!"},
    {"who": "Kliff / Damiane / Oongka", "text": "Hold on.", "player": True},
    {"who": "Oongka", "text": "Too late."},
]
VISIONE = {"memories": [
    {"key": "cd_seq_memory_sinkhole_0001", "en": "Sinkhole", "group": "Memory Fragments > Delesyia > Natural Disasters",
     "knowledge": 1003609, "item": 1002340, "itemName": "Visione_Chip_Sinkhole", "lines": 6, "from": "chip",
     "said": SINKHOLE_SAID},
    {"key": "cd_seq_memory_whycowdead_0001_dlc", "en": "The Missing Cow", "group": "Memory Fragments > Hernand > Incidents",
     "knowledge": 1003567, "item": 1000386, "itemName": "Visione_Chip_Bremer", "lines": 11, "from": "chip",
     "said": [{"who": "Bremer", "text": "Where did my cow go?"}, {"who": "Bremer", "text": "   "}, "not a line"]},
    {"key": "cd_seq_memory_hiddenspace_0001", "en": "Hidden Space - 0001",
     "group": "Memory Fragments > The Abyss > Hidden spaces (no knowledge entry)", "knowledge": 0, "item": 1002989,
     "itemName": "Visione_Chip_HiddenSpace_0001", "lines": 0, "from": "chip", "said": []},
    {"key": "not a scene", "en": "Left out"},
]}

# Scenes in the shape of data\\scenes.json (made by re\\gen_scenes.py; CONTRACT.md 6t)
SCENES = {"scenes": [
    {"key": "cd_seq_quest_dawn_9000", "en": "Fallen Greymanes", "kind": "both", "quest": 1000597, "mission": 0, "stages": [7],
     "internal": "Dawn_Boss_Battle", "cast": ["Ludvig", "Player", "Marius"], "todo": ["Defeat Ludvig."], "rematch": 1,
     "said": [{"who": "Ludvig", "text": "You again."}, {"who": "Marius", "text": "Behind you!"}],
     "cuts": [{"said": [0]}, {"said": [1], "afterFight": True}, {"said": [], "afterFight": True}],
     "pos": [10.0, 20.0, 30.0], "places": [2, 12, 14000, 1103]},
    {"key": "cd_seq_quest_dawn_0100", "en": "Arrival", "kind": "cutscene", "quest": 1000597, "mission": 0, "stages": [6],
     "internal": "Dawn_Arrival", "cast": ["Kliff"], "said": [], "cuts": [{"said": []}], "pos": [10.0, 2000.0, 30.0]},
    {"key": "cd_boss_nowhere_1", "en": "Nobody's Quest", "kind": "fight", "quest": 5, "mission": 6, "internal": "X", "cast": [], "said": []},
    {"key": "cd_seq_basecamp_milking", "en": "Milking", "kind": "cutscene", "quest": 5, "mission": 0, "internal": "Y", "cast": ["Kliff"],
     "said": [], "cuts": [{"said": []}], "pos": [10.0, 20.0, 30.0]},
    {"key": "Not A Scene", "en": "Left out"},
]}

# the text of knowledge entries in the shape of re\inv\story\knowledge_text.json (made by re\gen_knowledge_text.py)
KNOWLEDGE_TEXT = {"knowledge": {
    "1000065": ["The Abyss that only those who step forward with faith may cross.",
                "The true path has no form but still stands firm before faith."],
    "1000424": ["Endure damage taken during combat."],
    "1003609": ["A fragment containing the memory of being forced to use a visione."],
    "77": "not a list",
}}


# the kinds of quest in the shape of re\inv\boss\quests.json (made by build_quests.py there)
QUESTS = {"quests": [
    {"key": 10001, "kind": "main", "show": True, "description": "Escape the ambush."},
    {"key": 1000579, "kind": "main", "show": True},
    {"key": 1000597, "kind": "main", "show": True, "description": "{StaticInfo:Knowledge:K_X#Pailune} waits for dawn."},
    {"key": 1000099, "kind": "main", "show": True},
    {"key": 2000001, "kind": "side", "show": True, "description": "A side story at dawn."},
    {"key": 2000002, "kind": "internal", "show": False},
    {"key": 1000894, "kind": "territory_boss", "show": True, "description": "A soldier has asked for help looking for Middler.",
     "missions": [{"key": 1000147, "en": "The Broken Trail", "todo": "Find out where Williem went.",
                   "after": "{StaticInfo:Knowledge:K_W#Williem} was last seen near Ivynook."}]},
    {"key": 1000044, "kind": "territory_boss", "show": True},
    {"key": 1000394, "kind": "special", "show": True},
    {"key": 1000011, "kind": "research", "show": True, "missions": [{"key": 1000600, "en": "Halted Red Seaweed Research"}]},
    {"key": 1000031, "kind": "research", "show": True, "missions": [{"key": 1000601, "en": "Halted Gold Vein Research"}]},
    {"key": 1001029, "kind": "camp", "show": True},
    {"key": 1001030, "kind": "camp", "show": True},
    {"key": 1000164, "kind": "minigame", "show": True},
    {"key": 1000670, "kind": "internal", "show": False},
]}


def _marker(key, role, en, quest, quest_en, step_of=None, idx=None, kind="mission"):
    return {"kind": kind, "role": role, "key": key, "en": en, "stepOf": step_of, "stepIndex": idx, "quest": quest,
            "questEn": quest_en}


# bosses in the shape of re\inv\boss\bosses.json (made by build_bosses.py there)
BOSSES = {"bosses": [
    {"key": 2147483241, "internalName": "Knowledge_DeerKing", "name": "Saigord the Staglord", "region": "Hernand",
     "dlc": False, "kind": "world", "confidence": "high", "note": "",
     "defeatedWhen": {"kind": "mission", "key": 4294964935, "role": "defeat step"},
     "markers": [_marker(4294964935, "defeat step", "Defeat Saigord the Staglord", 1000894, "Lord Amidst the Ruins", 1000148, 0),
                 _marker(1003710, "fight stage", "The Lord of the Ruined Castle", 1000894, "Lord Amidst the Ruins", kind="stage"),
                 _marker(4294966755, "challenge", "Defeat the Staglord", 1001028, "New Power", 1000832, 1)]},
    {"key": 2147483244, "internalName": "Knowledge_SkullKnight", "name": "Skull Knight", "region": "Hernand", "dlc": False,
     "kind": "world", "confidence": "medium", "note": "the whole mission",
     "defeatedWhen": {"kind": "mission", "key": 1000141, "role": "fight mission"},
     "markers": [_marker(1000141, "fight mission", "The Frostwarden", 1000861, "Lantern-lit Frost")]},
    {"key": 2147483271, "internalName": "Knowledge_Tervis", "name": "Tervis, the Forestwalker", "region": "Pailune",
     "dlc": False, "kind": "world", "confidence": "none", "note": "no record", "defeatedWhen": None, "markers": []},
    {"key": 10, "internalName": "Knowledge_Myurdin", "name": "Myurdin", "region": "Pailune", "dlc": False, "kind": "story",
     "confidence": "high (fight step)", "note": "",
     "defeatedWhen": {"kind": "mission", "key": 4294964331, "role": "fight step"},
     "markers": [_marker(4294964331, "fight step", "Find Myurdin's whereabouts", 1000099, "Decisive Battle", 1000258, 1),
                 _marker(1004336, "later fight", "Investigate the castle interior", 1000459, "Bloodstained Throne", 1004062, 5)]},
    {"key": 1000543, "internalName": "Knowledge_LunarReapers", "name": "The Lunar Reapers", "region": "Demeniss",
     "dlc": False, "kind": "world", "confidence": "high", "note": "",
     "defeatedWhen": {"kind": "mission", "key": 4294965964, "role": "defeat step"},
     "markers": [_marker(4294965964, "defeat step", "Defeat the Full Moon Reaper", 1000044, "Lunar Judgment", 1000379, 0),
                 _marker(4294965961, "defeat step", "Defeat the Half Moon Reaper", 1000044, "Lunar Judgment", 1000648, 0),
                 _marker(4294965958, "defeat step", "Defeat the New Moon Reaper", 1000044, "Lunar Judgment", 1000648, 1)]},
    {"key": 1006033, "internalName": "Knowledge_Geago", "name": "Geago the Flamecrazed", "region": "Demeniss", "dlc": True,
     "kind": "world", "confidence": "medium", "note": "camp",
     "defeatedWhen": {"kind": "mission", "key": 1004245, "role": "fight step"},
     "markers": [_marker(1004245, "fight step", None, 1000537, "Re-blockaded - Ghadir-jahr Camp", 1004179, 0)]},
    {"key": 2147483275, "internalName": "Knowledge_Kutum", "name": "Kutum", "region": "Continent of Pywel", "dlc": False,
     "kind": "world", "confidence": "high", "note": "",
     "defeatedWhen": {"kind": "mission", "key": 1001748, "role": "defeat step"},
     "markers": [_marker(1001748, "defeat step", "Defeat Kutum", 1000394, "Trembles from Below", 1001108, 0),
                 _marker(1001689, "later fight", "Defeat Kutum", 1000038, "The Abyss", 1000934, 2)]},
    {"key": 1001079, "internalName": "Knowledge_Umbra", "name": "Umbra", "region": "Continent of Pywel", "dlc": False,
     "kind": "story", "confidence": "high (fight step)", "note": "the ending runs in the same mission",
     "defeatedWhen": {"kind": "mission", "key": 4294964520, "role": "fight step"},
     "markers": [_marker(4294964520, "fight step", "Chase the unknown", 1000726, "The Void", 1000108, 0),
                 _marker(1001840, "later fight", "Umbra Ending Effect", 1000726, "The Void", 1000108, 1)]},
    {"key": 1006029, "internalName": "Knowledge_Leviakan", "name": "Leviakan", "region": "Great Ocean", "dlc": True,
     "kind": "ocean (DLC)", "confidence": "high", "note": "",
     "defeatedWhen": {"kind": "mission", "key": 1005141, "role": "defeat step"},
     "markers": [_marker(1005141, "defeat step", "Slay the awakened giant serpent", 1000746, "Mistbound Sea", 1004559, 1)]},
    {"key": "bad", "name": "Left out"},
]}


def write_sources(folder):
    os.makedirs(folder, exist_ok=True)
    s, p = os.path.join(folder, "story.json"), os.path.join(folder, "places.json")
    with open(s, "w", encoding="utf-8") as f:
        json.dump(STORY, f)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(PLACES, f)
    with open(os.path.join(folder, "visione.json"), "w", encoding="utf-8") as f:
        json.dump(VISIONE, f)
    with open(os.path.join(folder, "scenes.json"), "w", encoding="utf-8") as f:
        json.dump(SCENES, f)
    with open(os.path.join(folder, "quests.json"), "w", encoding="utf-8") as f:
        json.dump(QUESTS, f)
    with open(os.path.join(folder, "bosses.json"), "w", encoding="utf-8") as f:
        json.dump(BOSSES, f)
    with open(os.path.join(folder, "knowledge_text.json"), "w", encoding="utf-8") as f:
        json.dump(KNOWLEDGE_TEXT, f)
    return s, p


def build_catalog(folder, db_path):
    s, p = write_sources(folder)
    catalog.build(db_path, s, p, log=lambda *a: None, visione_path=os.path.join(folder, "visione.json"),
                  quest_kinds_path=os.path.join(folder, "quests.json"), bosses_path=os.path.join(folder, "bosses.json"),
                  knowledge_text_path=os.path.join(folder, "knowledge_text.json"),
                  scenes_path=os.path.join(folder, "scenes.json"))
    return s, p
