# CDBanter: what the plugin and the web tool agree on (contract 2)

The plugin (`src\`, runs inside the game) and the web tool (`studio\`, runs in a browser) never talk
directly. They exchange small JSON files in `<game>\bin64\CDBanter\`. Every file is UTF-8, written to
`<name>.tmp` and renamed, so a reader never sees half a file. Nothing here ever touches the game's save
files.

Contract 1 (plugin 0.3 / 0.4, web tool 0.1) had manual conversations only. Contract 2 adds
automatic play: when a conversation starts, under which conditions, how often, and what is remembered per
playthrough. A contract 2 plugin still reads contract 1 files; a contract 2 web tool writes contract 2.

**Words:** since web tool 0.6.2 and plugin 0.7.3, the pages and the in-game menu call a conversation a
"dialogue". Files and fields keep the key `conversations` (and every other name with "conversation" in it), so
this contract still says conversation.

| File | Written by | Read by | What |
|---|---|---|---|
| `conversations.json` | web tool | plugin (re-read when it changes) | every conversation with its rule, plus default settings |
| `request.json` | web tool | plugin | one "do this now" request with a rising `seq` |
| `state.json` | plugin, about once a second | web tool | readiness, who is present, what the plugin can do, what it sees now, what is playing |
| `settings.json` | plugin | plugin, web tool (read only) | what the player changed in the in-game menu |
| `memory\<playthrough>.json` | plugin | plugin, web tool (read only) | per playthrough: what already played, flags |

## 1. conversations.json

```json
{
 "contract": 2,
 "defaults": {
  "autoPlay": true,
  "quietAfterGameTalkSeconds": 10,
  "quietAfterLoadSeconds": 10,
  "minGapSeconds": 90,
  "waitForOpeningSeconds": 20,
  "combatOverSeconds": 8,
  "chanceScalePercent": 100,
  "replayCutOffWithinSeconds": 60,
  "hearingRangeMeters": 80
 },
 "conversations": [
  {
   "id": "c_1296",
   "name": "Kliff & Oongka - Myurdin's whereabouts",
   "enabled": true,
   "notes": "free text for the author",
   "pack": "main",
   "steps": [
    {"speaker": "Oongka", "lineKey": "fullplatearmortroll_0110_player_00007", "voice": "unique_oongka",
     "text": "Hmm..", "pauseBeforeMs": 500, "durationMs": 1736}
   ],
   "trigger": {"kind": "enter_region", "regions": [1102]},
   "when": {
    "present": ["Kliff", "Oongka"],
    "questsDone": [1000597],
    "questsNotDone": [1000099]
   },
   "chancePercent": 100,
   "repeat": {"mode": "once", "times": 1, "cooldownMinutes": 0},
   "priority": 0,
   "setFlags": [],
   "clearFlags": []
  }
 ]
}
```

**Limits (plugin 0.7.0; 0.6.x read 500 of each):** the plugin reads at most 10,000 conversations and 10,000 rotations
from this file (anything after that is left out), 200 steps per conversation, and a file of at most 64 MB. Measured
offline with 10,000 conversations and 200 rotations: reading the file 76 ms (on the plugin's background thread, only
when the file changes), one round of the automatic player 0.03 ms, the round in which a fight sets off a thousand of
them 4 ms.

### steps
As in contract 1, with `text`: `speaker` is `"Kliff"`, `"Oongka"`, `"Damian"` (Damiane) or `"controlled"`
(whoever the player steers); from plugin 0.5.0 also `"heard"`, the one who said what the dialogue answers (6s); `lineKey` + `voice` name the recording (`<voice>_<lineKey>.wem`); `text` is
the subtitle; `pauseBeforeMs` is the wait before the line; `durationMs` the length of the recording
(0 = unknown, the plugin estimates from the text). A conversation with one step is a single line that plays by itself.

### trigger: what starts it
Exactly one. `kind` plus the fields of that kind. Lists mean "any of these".

| kind | fields | starts when | supports word |
|---|---|---|---|
| `manual` | none | only by hand: menu or web tool | `play_conversation` |
| `enter_region` | `regions`: [region key] | the player comes into one of the regions (any size: place, area, state, country, nature) | `trigger:enter_region` |
| `leave_region` | `regions` | the player leaves one of them | `trigger:leave_region` |
| `near_point` | `x`, `y`, `z`, `radius` (metres) | the player comes within the radius | `trigger:near_point` |
| `combat_start` | none | a fight begins | `trigger:combat_start` |
| `combat_end` | none | a fight is over (no fighting for `combatOverSeconds`) | `trigger:combat_end` |
| `in_combat` | `minSeconds`, `maxSeconds` | again and again during a fight, at random within the range | `trigger:in_combat` |
| `knowledge_learned` | `knowledge`: [knowledge key], empty = any | the moment an entry is learned | `trigger:knowledge_learned` |
| `quest_started` | `quests`: [quest key], `missions`: [mission key] | one of them goes to "in progress" | `trigger:quest_started` |
| `quest_completed` | `quests`, `missions` | one of them goes to "completed" (the web tool's "after defeating a boss" is this start on the boss's step); from plugin 0.7.11 a reaction: it plays right after, ahead of the usual gap (6h) | `trigger:quest_completed` |
| `companion_joined` | `who`: [speaker name], empty = any | one of the three appears next to the player ("with you" as in 6h from plugin 0.7.11) | `trigger:companion_joined` |
| `companion_left` | `who` | one of them is no longer there (6h: more than 85 m away for 3 s, not summoned, not in your party, or where they are cannot be read) | `trigger:companion_left` |
| `inspect` | none | the player starts inspecting something | `trigger:inspect` |
| `bounty_pickup` | none | A named bounty target is now on your back, including after unloading a mount. | `trigger:bounty_pickup` |
| `bounty_load` | none | A named bounty target is now loaded on your own mount. | `trigger:bounty_load` |
| `interaction` | `interaction`: `"pet"`, `"pet_horse"` or `"pet_dog"` | the player pets either animal or the specified one | `trigger:interaction:<interaction>` |
| `idle` | `afterMinutes` | nothing was said by the game or the plugin, and no fight, for that long | `trigger:idle` |
| `interval` | `minMinutes`, `maxMinutes` | at a random moment in the range, counted from when it last played | `trigger:interval` |
| `weather_change` | `weather`: [weather key], empty = any | one of the listed weather kinds begins (it counts once it has held for 5 seconds; see 6c) | `trigger:weather_change` |
| `day_phase` | `phases`: [`"dawn"`, `"day"`, `"dusk"`, `"night"`], empty = every one | one of the listed parts of the day begins on the game's clock (see 6c) | `trigger:day_phase` |
| `temperature_change` | `temperature`: [stage key], empty = any change | the body temperature of the character being steered becomes one of the listed stages (it counts once it has held for 5 seconds; see 6d) | `trigger:temperature_change` |
| `line_heard` | `lines`, `lineKinds`, `voices`, `characters`, `maxDistance`, `stopLine`, `label` | someone in the game says something that fits (plugin 0.5.0, 6s); a reaction: it plays right after the voice ends, ahead of the usual gap | `trigger:line_heard` |
| `visione_memory` | `memories`: [memory key], empty = any; `toTheEnd`: true = only if watched to the end (default false) | a Visione memory the player watched is over (see 6g); from plugin 0.7.11 a reaction: it plays right after the memory, ahead of the usual gap (6h) - before, it waited for the quiet time after the game talked and the gap like any start | `trigger:visione_memory` |
| `cutscene_ended` | `cutscenes`: ["<scene key>" or "<scene key>#n"], empty = any | a cutscene of one of the game's scenes is over, watched or skipped (plugin 0.5.0, 6u); a reaction: it plays right after it, ahead of the usual gap | `trigger:cutscene_ended` |

An `in_combat` start added during a fight gets its first full interval, measured in active play time.
Saving unrelated edits keeps that timer running. Changing the interval starts a new countdown.
Loading into a fight also starts fresh timers once the clock resumes. It does not fire `combat_start`.

Contract 1's `zone` (`x`, `y`, `z`, `radius`, `once`) is read as `near_point`, with `once` → repeat mode
`once`.

The plugin lists the supports words it can really do in `state.json`. A trigger whose word is missing
never fires. Studio marks unconfirmed petting starts but still lets them be saved.
Petting uses the controlled character's Pet action. A new stroke or change of animal gives one event.
It bypasses the ambient gap and waits up to five seconds for speech to be possible. A new stroke supersedes a pending petting reaction.

### when: conditions that must all hold at that moment
Every field is optional. Supports word: `when:<field>`.

| field | meaning |
|---|---|
| `present`: [speaker name] | each of them is with the player (the one being steered counts); from plugin 0.7.11: in your current party, summoned, and within 80 m by the game's own readings - see 6h |
| `absent`: [speaker name] | none of them is |
| `playingAs`: [speaker name] | the player steers one of them |
| `questsDone`, `questsNotDone`, `questsActive`: [quest key] | every listed quest is completed / not completed / in progress |
| `missionsDone`, `missionsNotDone`, `missionsActive`: [mission key] | the same for missions (finer steps inside a quest) |
| `knowledgeKnown`, `knowledgeUnknown`: [knowledge key] | every listed entry is learned / not learned |
| `inRegions`: [region key] | the player is inside at least one of them |
| `notInRegions`: [region key] | the player is inside none of them |
| `bountyCarry` | `"player"`, `"mount"` or `"either"` requires a named bounty target within `bountyMaxDistance` metres (integer 1–5000, default 10) carried by the selected carrier. Omit or use `"any"` for no restriction. Requires `when:bountyCarry` on Steam build 27471360. |
| `combat`: `"any"`, `"fighting"`, `"calm"` | default `"any"`; for `idle` and `interval` the plugin never starts during a fight anyway |
| `timeBetween`: `{"from": "19:00", "to": "05:00"}` | the game's clock is inside the window: `from` included, `to` excluded; `to` earlier than `from` goes on past midnight; the same time twice = the whole day; `"24:00"` = the end of the day. Times the plugin cannot understand: the condition never holds |
| `dayPhaseIs`: [`"dawn"`, `"day"`, `"dusk"`, `"night"`] | it is one of these parts of the day (hours in 6c) |
| `weatherIs`: [weather key] | at least one of these weather kinds is there now |
| `weatherIsNot`: [weather key] | none of these weather kinds is there now |
| `temperatureIs`: [stage key] | the body temperature of the character being steered is at one of these stages now (6d) |
| `temperatureIsNot`: [stage key] | it is at none of these stages now (6d) |
| `lastVisioneIs`: [memory key] | the last Visione memory watched since the game was started or a save was loaded is one of these (plugin 0.7.10, 6g) |
| `lastVisioneToEnd`: true | that memory was watched to the end (with `lastVisioneIs`: one of those, watched to the end; alone: any memory) (0.7.10, 6g) |
| `duringScenes`: [scene key] | one of these scenes of the game runs around the player, or was over less than 30 s of play ago (0.5.0, 6t) |
| `flagsSet`, `flagsClear`: [flag name] | each flag is on / off in this playthrough |

A story window "after X, before Y" is `questsDone: [X]` + `questsNotDone: [Y]`. Every step's speaker must
be present whether listed or not; the plugin adds them to `present`.

Contract 1's `conditions` (`speakersPresent`, `cooldownMinutes`, `chancePercent`) is read as `present`,
`repeat.cooldownMinutes` (mode `always`) and `chancePercent`.

### chancePercent, repeat, priority, flags
- `chancePercent` 0 to 100: rolled each time the trigger fires and the conditions hold. The player's
  `chanceScalePercent` setting multiplies it.
- `repeat.mode`: `"once"` (one time per playthrough), `"limited"` (`times` times per playthrough),
  `"always"`. `cooldownMinutes`: at least this long between two plays (real minutes of play).
- `priority`: when several conversations are waiting for the same quiet moment, the highest goes first;
  equal ones are picked at random. From plugin 0.7.10 a rotation member's `priority` also decides which member its
  rotation picks (6a).
- `setFlags` / `clearFlags`: flag names switched on / off when the conversation has finished. Flag names:
  letters, digits, `_`, `-`, `.`, up to 40 characters.
- `pack`: free name to group conversations (for sharing sets and for bulk on/off). Default `"main"`.

### defaults
The web tool's values for the settings in section 5. The player's own `settings.json` wins over them.

## 2. How the plugin plays (fixed behaviour, not configurable per conversation)

1. **Only in normal play.** Nothing starts automatically while the world is not loaded, during loading,
   in a paused menu, or when no character is being steered, nor for `quietAfterLoadSeconds` (at least 5)
   after the player appeared in the world (a load, or coming back into it). From plugin 0.7.3 the timers
   ("now and then", "after a quiet while", the repeat timers in a fight, rotations' timers) count only
   while the player plays: in the world, past that quiet time, not paused, not loading. Time outside that
   does not count, so a timer with 3 minutes left before a load still has 3 minutes left after it. From plugin 0.7.6
   the plugin can tell when the game is paused, in a menu, on the map or loading (section 6e), and then holds: every
   wait of the automatic player stands still, nothing new starts, and a dialogue in progress waits for its next line.
   Each line of a dialogue starts only once the game is done with the one before (section 6e), then its own
   `pauseBeforeMs`.
2. **The game's own talk comes first.** Nothing starts while the game's own talk has the floor (cutscene,
   scripted talk, quest talk, talk with a character, inspect narration), and not for
   `quietAfterGameTalkSeconds` after it ended. Background chatter of passers-by does not count, except
   that the plugin waits until such a line is over. Independently of this, every line goes through the
   game's own "may this be shown now" check, and a refused line stops the conversation. From plugin 0.7.7 the
   game's own talk also holds like a pause (section 6e): the automatic player's timers stand still. From plugin 0.7.8 a
   dialogue in progress is cut off by it and played again from its first line once the game is quiet and
   `quietAfterGameTalkSeconds` have passed - if the interruption lasted at most `replayCutOffWithinSeconds` and its rules
   still hold - else skipped this time without counting as played (section 6f). Exception (plugin 0.7.11): a reaction to
   an event (`visione_memory`, `quest_completed`) waits only a short settle of 1.5 s instead (section 6h).
3. **One at a time**, and at least `minGapSeconds` between two automatic conversations. Starting by hand
   ignores the gap and stops whatever is playing. Exception (plugin 0.7.11): a reaction to an event ignores the gap and
   goes ahead of every other waiting conversation (section 6h); the gap after it applies to the next ordinary one.
4. **A trigger that fires makes a candidate.** The candidate waits up to `waitForOpeningSeconds` for 1 to
   3 to allow it; then it is dropped and does not count as played. Conditions are checked when the
   trigger fires and again right before the first line. (A reaction to an event counts this wait only while the player
   plays and is not held by a pause, a menu, the game's talk or a dialogue of ours: section 6h.)
5. **Counted as played when its last line was said.** A conversation that was cut short does not count,
   but its cooldown starts, so it is not retried at once. Exception (0.7.8): one the game's own talk cut off starts
   nothing at all - no count, no cooldown, no rotation turn, no `minGapSeconds`, no flags (section 6f).
6. **`autoPlay` off** means only manual starts happen; triggers are still watched so the menu can show
   what would have fired.

## 3. memory\<playthrough>.json (plugin-owned)

The plugin recognises the playthrough without reading any save file, from numbers the game holds in
memory for the story's first quests (they never change once written and are the same in every save of
one playthrough). `<playthrough>` is 16 hex digits made from them. While it cannot be recognised (title
screen, the very start of a new game) nothing is remembered and `once` conversations do not auto-play.

```json
{
 "contract": 2,
 "playthrough": "9f31c2a7d04e11b6",
 "updatedMs": 1763600000000,
 "clock": 412,
 "played": {"c_1296": {"count": 1, "lastMs": 1763600000000, "clock": 398}},
 "flags": {"met_oongka": {"on": true, "ms": 1763600000000, "clock": 120}}
}
```

`clock` is the playthrough's story progress as a number that only grows (completed quests and
missions). Each entry stores the clock at which it was written. **Loading an older save:** entries whose
clock is higher than the save's current clock are ignored (the conversation has not happened yet in that
save) but kept, so going back to the newer save finds them again.

The web tool may read these files to show what has played. It never writes them; changes go through
requests.

**Added in plugin 0.7.0 (still `"contract": 2`):** `"plays"`, the history the in-game menu shows (the Now list's
"Latest plays", and each conversation's details), newest first, at most 20 per conversation and 300 in all:

```json
"plays": [
 {"ms": 1763600000000, "clock": 412, "id": "c_1296", "name": "Kliff & Oongka - Myurdin's whereabouts", "rotation": "",
  "how": "auto", "result": "played", "reason": ""},
 {"ms": 1763599990000, "clock": 412, "id": "c_e00a", "name": "Kliff - Monologue 001", "rotation": "r_road",
  "how": "test", "result": "conditions", "reason": "a quest is not done yet"}
]
```

- `how`: `"auto"` (started by itself, or picked by its rotation), `"hand"` (from the in-game menu), `"test"` ("as if its
  moment came", from the menu or the web tool's `test_trigger`), `"tool"` (the web tool's `play_conversation`).
- `result`: `"played"` (its last line was said), `"stopped"` (cut short: by hand, by another conversation, ...),
  `"refused"` (the game would not let a line be said: by hand for 10 seconds; an automatic one from plugin 0.7.11 for 5
  seconds, or longer with a reason that clears, then not counted as played - section 6h), `"missing"` (a speaker was not there),
  `"chance"` (skipped by chance), `"conditions"` (a condition did not hold, when its moment came or right before the
  first line), `"limit"` (once / limited already used up, or the playthrough is not recognised), `"dropped"` (no quiet
  moment came in time), `"off"` (automatic conversations are switched off), `"failed"` (could not start, or the game
  did not respond); from 0.7.8 `"cutOff"` (the game's own talk cut it off; `reason` says what and where, and whether it
  was "played again from the start" or "skipped this time (...)" / "not played again (...)" - either way it does not count
  as played; section 6f).
- `reason`: plain words, may be empty. `rotation`: the rotation the conversation took its turn in, or `""`; a
  rotation's own decisions have the rotation's id as `id`.
- Unlike `played`, the history is a log in real time: it is not hidden when an older save is loaded. Plays noted
  while the playthrough was not recognised yet join the playthrough's file once it is.
- Also from 0.7.0: `played` keeps up to 10,000 conversations, `rotations` up to 10,000 rotations with up to 10,000
  ids each in `used`.

## 4. request.json

`{"contract": 2, "seq": <rising number>, "action": "...", ...}`. Contract 1 requests keep working.

| action | fields | supports word |
|---|---|---|
| `say_kind` | `speaker`, `kindKey` | `say_kind` |
| `say_line` | `speaker`, `lineKey`, `voice`, `text`, `durationMs` | `say_line` |
| `play_conversation` | `conversationId` | `play_conversation` |
| `stop` | none | `stop` |
| `set_flag` | `flag`, `on` (true / false) | `set_flag` |
| `reset_played` | `conversationId` (or `"*"` for all) | `reset_played` |
| `set_setting` | `name`, `value` (see section 5; from 0.7.3 also `quietAfterLoadSeconds`, a number, 5 to 600; from 0.7.8 also `replayCutOffWithinSeconds`, a number, 0 to 600; from 0.7.12 also `hearingRangeMeters`, a number, 10 to 200) | `set_setting` |
| `test_trigger` | `conversationId`: behave as if its trigger had just fired (conditions, chance and the quiet rule still apply) | `test_trigger` |

The answer appears in `state.json` → `lastRequest` (`seq`, `ok`, `message`).

## 5. settings.json (plugin-owned) and the setting names

```json
{"contract": 2, "lineLook": 0, "autoPlay": true, "quietAfterGameTalkSeconds": 10, "quietAfterLoadSeconds": 10,
 "minGapSeconds": 90, "waitForOpeningSeconds": 20, "combatOverSeconds": 8, "chanceScalePercent": 100,
 "replayCutOffWithinSeconds": 60, "hearingRangeMeters": 80, "disabled": ["c_ab12"], "disabledTriggers": ["interval"]}
```

Only values the player changed are stored; everything else follows `defaults` in `conversations.json`.
`disabled` lists conversations (and, from plugin 0.7.0, rotations) the player switched off in the game, at most
10,000; `disabledTriggers` whole kinds of trigger. Ranges: `quietAfterGameTalkSeconds` 0 to 120, `quietAfterLoadSeconds`
5 to 600 (from plugin 0.7.3; default 10), `minGapSeconds` 0 to 3600, `waitForOpeningSeconds` 0 to 300, `combatOverSeconds` 2 to 60, `chanceScalePercent` 0 to 300,
`replayCutOffWithinSeconds` 0 to 600 (from plugin 0.7.8; default 60; 0 = never), `hearingRangeMeters` 10 to 200 (from
plugin 0.7.12; default 80; how far a companion can be and still be heard - section 6i).

From plugin 0.7.0, where the player moved and sized the in-game menu (all four or none; missing = the default place
on the left of the game window): `"menuLeft"`, `"menuTop"` (from the game window's top-left corner), `"menuWidth"`
(at least 720), `"menuHeight"` (at least 440), all in pixels of a 1080-line game window (the plugin scales them to
the real one). They are not settings the web tool can change with `set_setting`.

## 6. state.json

Contract 1 fields stay (`contract` is now 2, `plugin`, `updatedMs`, `gameBuild`, `ready`, `problem`,
`supports`, `speakers`, `lastRequest`, `exactLines`, `conversations`, `playing`, `status`). `gameBuild` is for showing
only: `"2.05.00"`, from plugin 0.7.14 also `"Steam build 26776744"` (the update after 2.05.00), from plugin 0.8.1 also
`"2.06 (Steam build 26949954)"`, from plugin 0.9.2 also `"2.0.6.01 (Steam build 27031466)"`, from Crimson Dialogue 0.4.0 also
`"Steam build 27311695"` (6q), or `"unknown"` for a build the plugin was not checked against (every look-up is still made
and checked; `supports` says what works). New:

```json
"now": {
 "inPlay": true, "why": "",
 "playingAs": "Kliff", "present": ["Kliff", "Oongka"],
 "position": [-9763.2, 646.0, 174.5],
 "regions": [1102, 14000, 12, 2],
 "combat": false,
 "gameTalking": false, "quietForSeconds": 42,
 "inspecting": false
},
"playthrough": {"id": "9f31c2a7d04e11b6", "clock": 412, "memoryFile": "memory\\9f31c2a7d04e11b6.json"},
"settings": {"autoPlay": true, "quietAfterGameTalkSeconds": 10, "quietAfterLoadSeconds": 10, "minGapSeconds": 90,
             "waitForOpeningSeconds": 20, "combatOverSeconds": 8, "chanceScalePercent": 100, "replayCutOffWithinSeconds": 60,
             "hearingRangeMeters": 80, "lineLook": 0},
"waiting": [{"id": "c_1296", "name": "...", "forSeconds": 3, "blockedBy": "the game is talking"}],
"recent": [{"ms": 1763600000000, "id": "c_1296", "what": "played"}]
```

Any part of `now` the plugin cannot read in this game version is `null`, and the matching supports words
are missing. From plugin 0.7.1 / 0.7.2 `now` also has `time`, `weather`, `comingUp` and `heldBack` (section 6c), from
plugin 0.7.4 `temperature` (section 6d). `playthrough` is `null` while the playthrough is not recognised. `recent` holds the last 20
things the automatic player did or decided not to do (`played`, `cut short`, `dropped: no quiet moment`,
`skipped: chance`, `skipped: already played`, ...), newest first.

## 6a. Additions of plugin 0.6: drawn areas and rotations (still `"contract": 2`)

Both are optional top-level lists in `conversations.json`. A plugin that can use them lists the
supports words `areas` and `rotations`; an older contract 2 plugin ignores what it does not know.

### areas: places drawn on the map, reusable by any number of conversations

```json
"areas": [
 {"id": "a_market", "name": "Pailune market square", "shape": "circle", "center": [-9811.7, 8.0], "radius": 35},
 {"id": "a_bend", "name": "River bend", "shape": "polygon",
  "points": [[300, 0], [340, 0], [340, 40], [320, 40], [320, 20], [300, 20]], "minY": 10, "maxY": 30}
]
```

- Coordinates are the game's own ground coordinates **[x, z]** in metres, as the plugin reads the
  player's position (`state.json` → `now.position` is `[x, height, z]`).
- `shape` is `"circle"` (`center`, `radius` > 0) or `"polygon"` (`points`: 3 to 400 corners, in order;
  the page's rectangle, triangle and lasso tools all save polygons; a lasso is thinned out to at most
  400 corners). `minY` / `maxY` (both or neither) limit the area to a range of heights.
- `id`: `a_` plus letters, digits or `_`, up to 40 characters. An area that is not usable is left out.
- Trigger kinds `enter_area` and `leave_area` with `areas`: [area id] (supports words
  `trigger:enter_area`, `trigger:leave_area`). Conditions `inAreas` (inside at least one) and
  `notInAreas` (inside none): `when:inAreas`, `when:notInAreas`.
- The player counts as inside after half a second inside and as outside after a second outside.
  Cost in the game: four comparisons per area and reading for areas the player is far from; the
  exact shape is only tested for areas whose surrounding box contains the player.
- `state.json` → `now.areas` lists the ids of the areas the player is inside;
  `conversations.areas` and `conversations.rotations` say how many the plugin read.

### rotations: conversations that take turns under one shared rule

Without a rotation every conversation runs on its own: twenty conversations that each play "every 10 to
20 minutes" give one every minute. A rotation owns the rule, and each time its moment comes **one**
of its members plays.

```json
"rotations": [
 {"id": "r_road", "name": "Road chatter", "enabled": true,
  "trigger": {"kind": "interval", "minMinutes": 8, "maxMinutes": 15},
  "when": {"combat": "calm"},
  "chancePercent": 100,
  "cooldownMinutes": 0,
  "order": "shuffle"}
]
```

and in each member conversation: `"rotation": "r_road"` with `"trigger": {"kind": "rotation"}`.

- A rotation's `trigger` is any kind except `manual` and `rotation`; `when` and `chancePercent` mean
  what they mean on a conversation, checked and rolled **once per moment**, not once per member.
  `cooldownMinutes`: at least this long between two plays from this rotation.
- `order`: `"shuffle"` (every member gets a turn before any gets a second one; a new round does not
  start with the member that just spoke), `"random"`, `"in_order"` (as listed in the file). From plugin 0.7.11 every
  order goes by rounds (see the next point), so `"random"` picks at random among those that have not had their turn
  this round - in effect the same as `"shuffle"`.
- A member keeps its own `when`, `repeat` (`once` / `limited` / `always`, its own cooldown),
  `setFlags` / `clearFlags`. A member that cannot play right now (switched off, conditions, repeat
  limit, someone missing) is passed over. Its own `chancePercent` is not used.
- **Priority decides first (plugin 0.7.10).** A member's own `priority` (default 0) counts: when the rotation's
  moment comes, of the members that can play right now only those with the **highest** priority are picked from, and
  among them `order` works as above (shuffle round, at random, in turn). The pick counts as a normal turn (it goes into
  `used`; in turn, the next pick is the member after it). When none of the higher ones can play, the rest are picked
  from exactly as before. Shuffle: when the preferred ones have all had their turn in this round, a new round starts
  for them alone (the others keep their place in the round); when everyone who can play has had a turn, a new round
  starts for all, as before. Typical use: general lines at priority 0 and lines for particular moments (with their own
  `when`, e.g. `lastVisioneIs`) at a higher priority - the particular line plays whenever its condition holds, else a
  general one. A member's priority also counts when several picks and dialogues wait for the same quiet moment (as
  for any dialogue). Before 0.7.10 members were all treated alike (the web tool wrote `priority` 0 for each).
- **Priority gives way once it has played (plugin 0.7.11, the user's rule).** The pick is made among the members that
  can play **and have not had their turn in the rotation's current round**; of those, the highest priority goes first,
  then `order` works among them. When every member that can play has had its turn, a new round starts (`used` is
  emptied; the member that just spoke does not open it if there is a choice). So a priority-2 member plays first in a
  round, then the lower ones get their turns before it comes again - two priority-2 lines among 22 priority-0 members
  each play once per round of 24, not every time. A line for a particular moment (`lastVisioneIs`) still plays after its
  memory unless it already played this round. This replaces the 0.7.10 rule above ("the highest priority of all that
  can play, every time"). Log: "picked by the rotation 'X' ahead of 22 others that could play (its priority 2 is the
  highest among those that haven't had a turn this round)"; the rotation's in-game details mark a member "has had its
  turn this round - it comes again once every one that can play has had theirs".
- Web tool 0.6.12 (no plugin change): a pack row's priority is written to everything the pack brings into a rotation -
  its loose lines get the row's priority, each of its dialogues the higher of its own and the row's (a dialogue on its
  own row keeps only its own); the plugin just reads each member's `priority`.
- Whose turn it is is kept in the playthrough's memory file:
  `"rotations": {"r_road": {"used": ["c_a", "c_b"]}}` (newest last).
- `id`: `r_` plus letters, digits or `_`, up to 40 characters.
- Supports words: `rotations`, `trigger:rotation`. `test_trigger` also takes `rotationId`.
- The in-game Settings list has "Start when its rotation picks it" as the switch for all rotations.
- Note (web tool, no plugin change): the web tool keeps each rotation's members as its own list (conversations,
  single lines, whole packs) and expands it when it writes this file: every member becomes a member conversation as
  above, with only the rotation's rules (empty `when`, `chancePercent` 100, `repeat` always without cooldown,
  `priority` 0 - from plugin 0.7.10 the member's own priority in the rotation, see above; its flags stay); a single line becomes a conversation of one step; a pack its conversations and
  lines (from web tool 0.6.4 only the lines none of the pack's conversations says, and nothing that is also a member by
  itself: that comes from its own member, with its own `when`); something in two rotations is written once per rotation. A conversation keeps its own id in the first
  rotation that has it; other copies and lines get `c_m` + 12 hex digits made from the rotation and the member, the
  same on every save.
- Web tool 0.5.3 (no plugin change): a member may have its own conditions in its rotation (`"when"` on the member
  in the web tool's file: "Only when…" on its row) and a conversation or pack member may say `"ownWhen": true` (the
  conversation's own conditions count too). They are written as the member conversation's `when` above, so the
  plugin checks them on top of the rotation's own and passes over a member that cannot play. Both together are
  joined by `convs.member_when` (lists of "every one of these" are joined; for "one of these", what both allow; a
  place inside another counts as the smaller one); a member whose two sets can never hold together is not written
  (named in the save report's `leftOut`), and one the web tool cannot join exactly is named in `memberNotes`.

## 6b. Addition of plugin 0.6.1: recordings that are not the game's own (still `"contract": 2`)

**Not yet confirmed in the game** (the audio test of `re\inv\audio\testkit` decides it).

- A step in `conversations.json` and a `say_line` request may carry `"soundFormat"`: a whole number.
  `0` or missing = the game's own recordings (the default; nothing changes). `1` = an uncompressed
  recording made by the web tool. The plugin then tells the game's sound engine the format of the file
  `<voice>_<lineKey>` before the line is shown.
- Supports word: `sound_format`. Without it the web tool must not send lines with `soundFormat` other
  than 0: the plugin answers "Not sent" for them rather than risk noise.
- The file itself is not the plugin's business: the web tool puts `<voice>_<lineKey>.wem` into its own
  mod folder for the mod manager, under `files\sound\windows\<voice language>\`.

## 6c. Additions of plugins 0.7.1 and 0.7.2: time of day, weather, "Coming up" (still `"contract": 2`)

How the game keeps time and weather, and how sure each fact is: `re\inv\weather\FINDINGS.md`.

### Time of day

- The game's own clock (hours and minutes), read the way the game's code works it out. **Not yet confirmed in the
  game** (the next session confirms it with `re\inv\weather\watch.py`). In the game's code a full day takes 105 real
  minutes at its usual speed: 03:00 to 21:00 in 90 minutes, the night (21:00 to 03:00) twice as fast, in 15 minutes.
- **Parts of the day** (keys for `dayPhaseIs` and `day_phase`; the plugin's menu shows the same words):

| key | from | to | |
|---|---|---|---|
| `dawn` | 04:00 | 07:00 | CDBanter's own split |
| `day` | 07:00 | 18:00 | CDBanter's own split |
| `dusk` | 18:00 | 21:00 | CDBanter's own split |
| `night` | 21:00 | 04:00 | the game's own "is it night" test (hours 21 to 3) |

- `day_phase` starts when the clock enters a part, also when the clock jumps into it (sleeping, a load while in the
  world). After arriving in the world, and after a spell in which the clock could not be read, the part of the day is
  taken stock of: that is not a start.
- Some places (separate maps) have a fixed time of day of their own; the clock then shows that time.

### Weather

- The weather is a set of kinds that can hold at once (for example rain and clouds and wind). The keys are the game's
  own names in small letters; `src\weather_data.h` (generated by `re\gen_weather.py` from the game) lists them:

| key | game's name | shown as | means |
|---|---|---|---|
| `rainy` | Rainy | rain | rain is falling (and no snow) |
| `snowy` | Snowy | snow | snow is falling |
| `windy` | Windy | wind | strong wind |
| `fog` | Fog | fog | fog |
| `cloudy` | Cloudy | clouds | a cloudy sky |
| `sunny` | Sunny | dry | neither rain nor snow is falling (the game calls this Sunny, also at night and under clouds, fog or wind) |
| `storm` | Storm | storm | heavy rain under a heavy sky |

  There is no separate sandstorm kind in the game's weather (a desert storm shows as some of the kinds above).
- A kind **counts as begun once it has held for 5 seconds, and as over once it has been gone for 5 seconds**. Conditions
  and `weather_change` both use the weather as it counts, so a kind that flickers at its threshold does not start
  conversations over and over. `weather_change` starts when a listed kind begins (empty list: any kind begins, which
  includes `sunny` beginning when rain or snow stops). Arriving in the world, and the weather becoming readable again,
  are taken stock of, not starts.
- **Not known right now** (loading, title screen, a moment the game has not worked the weather out): every condition on
  time or weather is not met, no such start happens, the menu says "not known right now", `state.json` has `null`.
  A weather name the plugin does not know never matches (`weatherIs` with only unknown names never holds,
  `weatherIsNot` with only unknown names always holds).

### Supports words

`when:timeBetween`, `when:dayPhaseIs`, `trigger:day_phase` (when the clock can be read in this game version);
`when:weatherIs`, `when:weatherIsNot`, `trigger:weather_change` (when the weather can be read). Rotations take the same
conditions and starts.

### state.json additions

```json
"now": {
 "time": {"text": "22:14", "minutes": 1334, "phase": "night", "day": 37, "standsStill": false, "fixedHere": false},
 "weather": {"kinds": ["rainy", "cloudy"], "changing": false, "forSeconds": 42},
 "comingUp": [
  {"id": "c_1296", "name": "Kliff & Oongka - Myurdin's whereabouts", "isRotation": false,
   "text": "waiting for a quiet moment: 14 s left - held back: quiet time after the game talked: 0:06 left", "inSeconds": 0},
  {"id": "r_road", "name": "Road chatter", "isRotation": true, "text": "next turn in 3:12 (at random between 1 and 15 minutes each time)", "inSeconds": 192},
  {"id": "c_e00a", "name": "Kliff - in the rain", "isRotation": false,
   "text": "when the weather turns to rain or storm (once it has held for 5 seconds)", "inSeconds": null}
 ],
 "heldBack": "quiet time after the game talked: 0:06 left"
}
```

- `time`: `null` when not known right now. `minutes` = minutes since midnight; `phase` = a key of the table above; `day`
  = the game's day count; `standsStill` = the game's clock stands still at the moment; `fixedHere` = this place has its
  own fixed time.
- `weather`: `null` when not known right now. `kinds` = the kinds as they count (after the 5-second hold), in the order
  of the game's weather list; `changing` = the game's own value differs from what counts (a kind is beginning or ending);
  `forSeconds` = how long it has been like this.
- `comingUp` (0.7.2): what can start by itself next, the same rows as "Coming up" in the in-game menu's Now list, soonest
  first: one per rotation and per conversation that can start by itself (switched on in the web tool and in the game,
  its kind of start switched on and recognisable in this game version; members of a rotation are in their rotation's
  row). `text` says in plain words when it can next play or what it waits for, then anything else standing in the way
  ("already played once this playthrough, set to once", "its own wait: may play again in 2:10", "not now: <the first
  condition that does not hold>"), and "held back: ..." when the rule in `heldBack` stops it right now. `inSeconds`:
  seconds until it can next play by its own timer (0 = now), `null` when it waits for something to happen (entering a
  place, a fight, ...) or cannot play now. Built from the automatic player's own timers and checks, so it cannot disagree
  with what happens. At most 500 rows. From 0.7.3, while the timers' clock stands (not in the world, the quiet time
  after arriving, paused, loading) `inSeconds` and the "next turn in …" / "… to go" text show the frozen time left;
  until the clock first runs in a session a "now and then" row has no turn yet (`inSeconds` `null`, text "every so
  often (…)").
- `heldBack` (0.7.2): the rule holding every automatic start back right now, `null` when none: "the game is talking
  (a scripted talk)", "quiet time after the game talked: 0:06 left", "gap between automatic dialogues: 1:28 left",
  "just arrived in the world: 0:03 left" (from 0.7.3 it counts down max(5, `quietAfterLoadSeconds`); `waiting[].blockedBy`
  then reads "just arrived"), "another dialogue is playing", "the game is paused", "loading",
  "automatic dialogues are switched off", "not in the world". From plugin 0.7.3 the plugin's own texts say "dialogue"
  where they said "conversation" ("the last dialogue was a moment ago", "none of its dialogues can play right now",
  "would have played (automatic dialogues are off)", "No dialogue '<id>' (save it in the web tool first)", "Forgotten:
  every dialogue counts as not played yet"); the talk reason "a quest dialogue" is now "a quest talk".

## 6d. Addition of plugin 0.7.4: body temperature (still `"contract": 2`)

How the game keeps it, and how sure each fact is: `re\inv\temp\FINDINGS.md`. **Not yet confirmed in the game.**

- The game calls the feature "Climate". The place, the time of day and the weather set where the body temperature is
  heading; warm or chill clothes, food and potions slow it down or stop it. The game keeps one of 7 stages on the
  character, and that stage already counts the clothes, food and potions. An ice attack can freeze the character even in
  a warm place.
- **Whose:** the character being steered (`now.playingAs`).
- **Stages** (keys for `temperatureIs`, `temperatureIsNot` and `temperature_change`; the web tool's
  `studio\triggers.json` → `temperatureStages` has the same list):

| key | game's name | shown as | what it does in the game |
|---|---|---|---|
| `frozen` | Freeze | frozen solid | encased in ice, hurts |
| `freezing` | FreezePhase1 | freezing | stamina drains faster, hurts |
| `cold` | Cold | cold | stamina drains faster and comes back slower |
| `normal` | None | normal | neither cold nor hot |
| `hot` | Hot | hot | stamina drains faster and comes back slower |
| `overheating` | BurnPhase1 | overheating | stamina drains faster, hurts |
| `burning` | Burn | on fire | burning, hurts |

- **As it counts:** a stage counts once it has held for 5 seconds. Conditions and `temperature_change` both use the
  stage as it counts. Arriving in the world and switching to another character take stock: what is so already is not
  news (no start).
- `temperatureIs`: [stage key] = the stage is one of these now. `temperatureIsNot`: [stage key] = none of these now.
  **Not known right now** (loading, title screen, no steered character, not readable for a moment): both are not met,
  no `temperature_change` happens, `state.json` has `null` (as for the weather).
- Trigger `{"kind": "temperature_change", "temperature": [stage key]}`: an empty list = any change. It starts when the
  stage (as it counts) becomes one of the listed ones. Usable as a rotation's start too.
- A rotation member's own conditions are joined with the dialogue's own by the web tool (6a, `convs.member_when`):
  `temperatureIs` keeps what both allow (only one stage holds at a time; nothing in common = the member never plays),
  `temperatureIsNot` lists are joined, and a stage one side allows and the other rules out is taken out of
  `temperatureIs` (nothing left = never).
- **Supports words:** `when:temperatureIs`, `when:temperatureIsNot`, `trigger:temperature_change`, listed only when the
  plugin can read the temperature in this game version. Without them (an older plugin, or not readable) the web tool
  still saves such rules; `now.temperature` is then missing or `null`, and the game panel shows no row or "not known
  right now".
- **Settings:** the in-game Settings list gets "Start when the body temperature changes" (`disabledTriggers` name
  `temperature_change`).

### state.json addition

```json
"now": {
 "temperature": {"stage": "cold", "changing": false, "forSeconds": 42}
}
```

- `temperature`: `null` when not known right now. `stage` = a key of the table above, as it counts (after the 5-second
  hold); `changing` = the game's own stage differs from the one that counts (a new stage is beginning); `forSeconds` =
  how long it has been at this stage.

## 6e. Addition of plugin 0.7.6: the game paused, in a menu, on the map, loading; lines that follow the game; from 0.7.7 the game's own talk (still `"contract": 2`)

How the game keeps it, and how sure each fact is: `re\inv\pause\FINDINGS.md`. **Not yet confirmed in the game.**

- **Telling.** The plugin reads the game's world clock (it stands whenever the world does), the menu time scale the pause
  menu and other full menus pull to 0, the map's observer mode, the loading step, and whether the game's window is in
  front. Each proves itself on the running game (a value that looks right while the game runs) before it is believed;
  until then nothing is held.
- **Holding.** While the game is paused, in a menu that stops it, on the map, loading, or its world stands still: every
  wait of the automatic player stands still (now-and-then and quiet-while timers, the repeat timers in a fight,
  rotations, each dialogue's own wait between plays, `minGapSeconds`, `quietAfterLoadSeconds`, `waitForOpeningSeconds`,
  the quiet time after the game talked), nothing new starts, and a dialogue in progress sends no next line.
- **Lines follow the game.** The game keeps each line it took in its own list and counts its time on the world's clock
  (so a line stays there, standing, while the game is paused). The next line of a dialogue starts only when the game
  has taken the previous one off that list, then after its own `pauseBeforeMs` (counted while the game plays). A
  dialogue counts as played when the game is done with its last line.
- **A line cut by a pause** is not said again: the game goes on with it after the pause, as with its own lines. Only a
  line the game went on with for a second or more while the plugin held (the world ran on behind a menu) is said again,
  once, after the hold.
- **Safety.** If the game's list cannot be read, the line's `durationMs` (+0.3 s) counts, while the game plays. A line
  the game still lists 10 s past its length is not waited for any longer. A dialogue on hold for 30 minutes in a row
  stops ("the game held for 30 minutes in a row").
- **Supports words:** `hold` (the plugin can tell at least one of these in this game version), `follow_lines` (it can
  read the game's list of lines).
- **A fight inside a scripted scene does not hold (plugin 0.5.0).** A scene can keep the talking to itself after its
  cutscene, while you already play (seen: the fight after Beatrice is found). While you fight in one, and for 20 s after
  the last sign of the fight, `"exclusiveScene"` does not hold, nor does `"scriptedTalk"` when the floor is that same
  scene's; a cutscene, a story line or another scene's talk does. The game shows only lines that belong to the scene
  there, so the plugin sends its lines as part of it. Seen in the game on 2026-12-23.
- **Walking in a scripted scene (plugin 0.5.0).** The same scene also keeps the talking to itself after its last cutscene,
  while you leave the castle. There `"exclusiveScene"` does not hold once nobody of the game has spoken for 1.5 s, if a
  dialogue meant for the scene is there: one that names it (`duringScenes`, its own or its rotation's), or an answer to what
  someone said (6s). Only those start; every other one waits and its timer stands still. **Not yet seen in the game.**
- **The game's own talk holds too (plugin 0.7.7).** While a cutscene runs, an exclusive or scripted scene or a scripted
  talk has the floor, the player talks with someone, a quest talk runs, the player inspects something, or a story line
  that is not the plugin's own is on screen (the same signals that keep new dialogues from starting, section 2.2):
  every wait of the automatic player stands still as in a pause - except `waitForOpeningSeconds`, which keeps counting,
  since waiting the game's talk out is what it is for (a dialogue whose moment passed during a long scene is dropped,
  not played late) - and nothing new starts. A dialogue in progress: in 0.7.7 it sent no next line and went on after
  `quietAfterGameTalkSeconds`; **from 0.7.8 it is cut off** and played again from its first line, or skipped this time
  (section 6f). Background chatter of passers-by (`"someone nearby is talking"`) does not hold; it only keeps new
  dialogues from starting. **Supports word:** `hold_talk`. `now.gameTalkingWhy`, the
  waiting list's `blockedBy` and `heldBack` say "a cutscene is running" where they said "a scripted scene is running"
  before 0.7.7 (the same signal: the sequencer's handle the game's own AICondition_IsCutScenePlaying tests).
- **Play now in the game menu.** If the first line was waiting on a pause or the map, it waits at least
  half a second after play resumes so the game can claim the next line. A new manual request also respects
  any remaining `quietAfterGameTalkSeconds` after the game speaks. Holding Space sends a single play or stop
  request until the key is released.

### state.json additions

```json
"now": {
 "inPlay": false, "why": "the game is paused or in a menu",
 "hold": {"holding": true, "why": "the game is paused or in a menu", "whyKey": "menu", "kind": "still", "forSeconds": 12,
          "signals": {"worldClock": "still", "worldRate": 0.00, "menuTimeScale": 0.00, "mapOpen": false, "loadingStep": 25,
                      "gameWindowInFront": true}}
},
"playing": {"id": "c_1296", "name": "...", "line": 2, "of": 5, "state": "onHold", "holdWhy": "the game is paused or in a menu"}
```

- `now.inPlay` is `false` while the plugin holds; `now.why` then says why (the same words as `now.hold.why`).
- `now.hold`: `null` while no way of telling has proved itself yet (or none can be read in this game version) and the
  game is not talking (0.7.7).
  `whyKey` / `why`: `"menu"` "the game is paused or in a menu", `"map"` "the map is open", `"loading"` "loading",
  `"still"` "the game world is standing still", `"background"` "the game is in the background and stands still"; from
  0.7.7 the game's own talk: `"cutscene"` "a cutscene is running", `"exclusiveScene"` "an exclusive scene is running",
  `"scriptedTalk"` "a scripted talk is running", `"scriptedScene"` "a scripted scene is running", `"talk"` "talking with
  someone", `"questTalk"` "a quest talk is running", `"inspecting"` "inspecting something", `"storyLine"` "a story line is
  being said", from 0.7.9 `"visione"` "watching a Visione memory" (6g) (when the game stands still and talks at once, the
  standing still is named); both `""` when not holding.
  `kind` (0.7.7): `"still"` (the game stands still), `"talk"` (its own talk has the floor), `""` when not holding.
  `forSeconds`: how long it has been holding (or not). `signals`: what each way of telling says
  now, `null` for one that has not proved itself: `worldClock` `"running"` / `"still"`, `worldRate` world seconds per
  real second, `menuTimeScale` 0 to 1, `mapOpen`, `loadingStep` (1 to 24 = loading), `gameWindowInFront`.
- `playing.line` is the line being said or coming next; `playing.state`: `"next"` (waiting to say `line`), `"saying"`
  (the game is saying `line`), `"onHold"` (the game holds; `holdWhy` says why, `null` otherwise). From 0.7.7 `holdWhy`
  can also be one of the talk words above, or "quiet time after the game talked" (the dialogue's own wait after the
  game's talk; `now.hold` is not holding then).
- `heldBack` and `waiting[].blockedBy` say the hold's words instead of "the game is paused" / "loading".
  `waiting[].forSeconds` counts on the automatic player's clock (it stands while the game holds).

## 6f. Addition of plugin 0.7.8: a dialogue the game's own talk cuts off (still `"contract": 2`)

**Not yet confirmed in the game.** When the game's own talk takes the floor while its world runs (any of the talk kinds
of 6e: a cutscene, an exclusive or scripted scene, a scripted talk, a talk with someone, a quest talk, inspecting, a story
line that is not the plugin's) and a dialogue of the plugin's is playing - any line sent, or about to be - the dialogue
is **cut off**:

- The line in progress is stopped (if the game still has it), and the dialogue waits. While the game stands still
  (paused, a menu, the map, loading) nothing changes: it is held as in 6e and goes on where it was; it is cut off only if
  the game's talk still has the floor once the game runs again. A last line with under a second left when the talk begins
  counts as said: the dialogue is played through. Monologues and dialogues alike.
- **The interruption** is the time the game's talk has the floor after the cut while the game's world runs (time the game
  stands still does not count).
- **Short** (at most `replayCutOffWithinSeconds`): once the game is quiet and `quietAfterGameTalkSeconds` have passed, the
  dialogue is played again **from its first line**. An automatic one only if every rule checked when its moment came
  holds again at that moment: its switches (the web tool's, the player's, its kind of start), how often (`once` /
  `limited`), its own wait between plays, its `when`; for a rotation's pick also the rotation's switches, own wait and
  `when`, and the pick still being in that rotation ("as if its moment came" leaves out how often and the own waits, as
  it did then). Its trigger counts as fired; its chance is not rolled again; the newest version of the conversation in
  the file is played. A play by hand (`"hand"`) or from the web tool (`"tool"`) is played again with no rules checked.
- **Long, or its rules no longer hold, or `replayCutOffWithinSeconds` is 0:** skipped this time **without counting as
  played**: no `played` count, no cooldown, no rotation turn (`rotations.used` and the rotation's order do not move past
  it), no `minGapSeconds`, no `setFlags` / `clearFlags`. An automatic one comes again when its moment comes (an
  `interval` timer as it was set when it fired). A play by hand or from the web tool is dropped.
- Also not played again (and not counted): Stop, or another dialogue started meanwhile; automatic dialogues switched off;
  another playthrough loaded; no quiet moment within `waitForOpeningSeconds` after the quiet time (an automatic one waits
  out background chatter); waiting more than 30 minutes in all; cut off 3 times in a row.
- Nothing else starts by itself while one waits (`heldBack`: "a dialogue cut off by the game waits to play again").
- **History** (`memory\<playthrough>.json` `plays`, the in-game "Latest plays"): `result` `"cutOff"`, `reason` e.g.
  `"by a cutscene at line 3 of 7; played again from the start (the interruption lasted 12 s)"` (then the replay's own
  entry follows), `"by a cutscene at line 3 of 7; skipped this time (the interruption lasted 2 min); it comes again when
  its moment comes"`, `"by a talk with someone at line 1 of 4; skipped this time (its conditions no longer hold: the
  weather is different); it comes again when its moment comes"`, `"by a cutscene at line 2 of 3; not played again (the
  interruption lasted 1 min 10 s)"` (by hand). `recent` gets "cut off by a cutscene at line 3 of 7; playing it again from
  the start" / "skipped this time (...) - not counted as played".
- **Setting** `replayCutOffWithinSeconds` (section 5): seconds, 0 to 600, default 60, 0 = never play a cut-off dialogue
  again. In `conversations.json` `defaults`, the player's `settings.json`, `state.json` `settings`, `set_setting`, and the
  in-game Settings row "Replay a cut-off dialogue if the interruption lasted at most".
- **Supports word:** `replay_cut_off`.

### state.json addition

```json
"playing": null,
"cutOff": {"id": "c_1296", "name": "...", "how": "auto", "by": "a cutscene", "line": 3, "of": 7,
           "interruptedSeconds": 12, "limitSeconds": 60, "willSkip": false, "state": "quietTime",
           "text": "plays again from the start after the quiet time after the game talked, 6 s left"}
```

- `cutOff` is `null` unless a dialogue the game cut off is waiting (`playing` is `null` meanwhile). `how` as in section 3;
  `by`: "a cutscene", "an exclusive scene", "a scripted talk", "a scripted scene", "a talk with someone", "a quest talk",
  "inspecting something", "a story line"; `line` / `of`: where it was cut off; `interruptedSeconds`: the interruption so
  far; `limitSeconds`: the setting; `willSkip`: the interruption went past it (skipped once the game is quiet); `state`:
  `"waitingForGame"` (the game's talk, a pause, loading or the quiet time after arriving), `"quietTime"` (the quiet time
  after the game talked), `"waitingForQuiet"` (after it, e.g. background chatter), `"skipping"`; `text`: the same in plain
  words (the in-game Now list's "Cut off: <name>" row).

## 6g. Addition of plugin 0.7.9: Visione memories (still `"contract": 2`)

How the game plays them, and how sure each fact is: `re\inv\visione\FINDINGS.md`. **Not yet confirmed in the game**
(`re\inv\visione\watch.py` is the check for the first session).

- **What it is.** A Visione memory is a scene the game plays when the player uses a Visione chip (an item; most are also in
  the knowledge book under "Memory Fragments") or, in two story moments, by itself. While it plays the game puts the
  player into the Visione's reading mode; the player can walk about a little. It ends by itself, or when the player
  presses the exit key (skips it).
- **Memory keys** are the game's own scene names, e.g. `"cd_seq_memory_sinkhole_0001"`. The list of all 412 with their
  names, knowledge entries, chip items and number of spoken lines: `data\visione.json` (made from the game's data by
  `re\gen_visione.py`; the plugin carries the same list in `src\visione_data.h`). The web tool's catalogue has them as
  type `memory` (searchable like quests). `data\visione.json` also holds what is said in each (`said`: who says what, in
  order; web tool 0.6.9). From plugin 0.7.10 `lines` (the plugin's count, the same in `src\visione_data.h`) is the
  number of lines in `said` that have a voice file - every spoken line of the memory, narration and lines numbered
  without `_npc_` included (before, the count took only keys with `_npc_NN_` / `_player_NN_` and was short in 27
  memories). The plugin counts what was said while a memory plays from the game's own list of lines on screen, not by
  their keys, so it sees every one of those lines (background chatter aside). A line without a voice file would be left
  out of the count; in build 2.05.00 there is none.
- **Holding.** While a memory plays CDBanter holds exactly as for a cutscene (6e, 6f): every wait stands still, nothing
  new starts, a dialogue in progress is cut off and played again from its first line or skipped this time. `now.hold`
  says `"whyKey": "visione"`, `"why": "watching a Visione memory"`, `"kind": "talk"`; a cut-off dialogue's `by` is
  "a Visione memory". After the memory the quiet time after the game talked (`quietAfterGameTalkSeconds`) applies - except,
  from plugin 0.7.11, to a reaction to the memory (its `visione_memory` start), which plays 1.5 s after it (6h).
- **Which memory.** Read from the scene's own data (its name) and from the game's lines on screen (their voice files
  are named after the scene). When neither gives a name within 30 seconds the memory is still held and still ends,
  `key` / `name` are `null`, and only starts for any memory come. Voice files name the memory only for lines keyed
  `..._npc_NN_NNNNN` / `..._player_NN_NNNNN`; five memories have no such line (Azerian Manor, Memory of the Kidnapped
  Witch, Stone Lantern Keeper's Patrol, Painted Cavern, Path of Giant Bones), so for them only the scene's data names
  them.
- **Watched to the end.** The game itself tells the two endings apart only inside the scene's stage chart, which the
  plugin cannot read. CDBanter judges by what it sees: **skipped** when one of the memory's lines was taken off with
  more than 0.7 s left as it ended (the exit key stops the scene), when fewer than half of the memory's spoken lines
  were said (the list knows how many it has), or when it lasted under 3 seconds; else **watched to the end**. A memory
  without spoken lines (most "Hidden Space" memories) counts as watched to the end unless it lasted under 3 seconds.
  **From plugin 0.9.0 (6l):** when **every** spoken line of the memory was said and **only its last line** was cut off as
  it closed, with **at most 3 s** left, it counts as watched to the end (the memory closes by itself a little before its
  last line's sound runs out; the log says "watched to the end (its last line still had 2.1 s left as it closed)"); an
  earlier line cut off too, a line never said, or the last line with more than 3 s left: still skipped. And a memory that
  **could not be named** is not known to have been watched to the end (so a silent memory counts as watched to the end only
  when it was named).
- **Trigger** `{"kind": "visione_memory", "memories": [memory key], "toTheEnd": false}`: starts once a memory is over.
  `memories` empty or missing = any memory. A rule for particular memories does not start when which memory it was could
  not be read (the history says so); a `toTheEnd` rule does not start after a skipped memory (the history says so).
  Usable as a rotation's start too.
- **No "has watched" condition.** The game does not keep "this memory was watched" anywhere CDBanter found (its
  knowledge entry is learned when the chip is found, not when it is watched), so there is no "has watched" condition
  per playthrough. `knowledgeKnown` with a memory's knowledge entry means "has this memory fragment".
- **Condition `lastVisioneIs` (plugin 0.7.10)**: `"when": {"lastVisioneIs": [memory key], "lastVisioneToEnd": true}`.
  Holds when the last memory watched since the game was started or a save was loaded is one of the listed ones;
  with `lastVisioneToEnd: true` only if it was watched to the end (as judged above). `lastVisioneToEnd` alone: the last
  memory, whichever it was, was watched to the end. A memory that ends counts at once, so a start "after watching a
  Visione memory" (or a rotation with that start) already sees it. Does not hold: before the first memory, after a
  memory CDBanter could not name (for `lastVisioneIs`), for names that are not memories, and where the Visione cannot
  be read in the game version. The last memory is **forgotten when a save is loaded** (the player out of the world, no
  character steered, for 2 seconds or more: the title screen, loading a save; a moment without a character, e.g.
  switching characters, keeps it). Usable in a dialogue's `when`, a rotation's `when` and a rotation member's `when`.
  Joining a member's own conditions with the dialogue's (`convs.member_when`): `lastVisioneIs` keeps what both allow
  (only one memory is the last one; nothing in common = never), `lastVisioneToEnd` is true when either says so. The
  in-game details list it as "The last Visione memory watched is 'Sinkhole'" with "yes / no - last memory watched:
  'X', to the end / skipped" (or "none watched since the game was started or loaded").
- **The pattern it is for:** a rotation started by "after watching a Visione memory" (any) with general lines at
  `priority` 0 and lines for particular memories (`lastVisioneIs`) at a higher priority (6a): after one of those
  memories its own line plays, after any other a general one.
- **Supports words:** `trigger:visione_memory`, `hold_visione` and (0.7.10) `when:lastVisioneIs`, `when:lastVisioneToEnd`,
  listed only when the plugin can read the reading mode in this game version (its route found and the game's
  special-mode table checked, a few seconds into a session).
- **Settings:** the in-game Settings list gets "Start after watching a Visione memory" (`disabledTriggers` name
  `visione_memory`).

### state.json additions

```json
"now": {
 "visione": {"watching": true, "key": "cd_seq_memory_sinkhole_0001", "name": "Sinkhole", "forSeconds": 42, "linesSaid": 3, "lines": 6},
 "lastVisione": {"key": "cd_seq_memory_sinkhole_0001", "name": "Sinkhole", "toTheEnd": false,
                 "skippedWhy": "one of its lines was cut off with 2.5 s left as it ended", "seconds": 61, "linesSaid": 4, "lines": 6,
                 "endedSecondsAgo": 30}
}
```

- `visione`: `null` unless a memory plays now. `key` / `name` / `lines` are `null` while it is not known which one;
  `forSeconds` counts while the game runs (not while paused); `linesSaid`: the memory's lines the game said so far.
- `lastVisione`: the last memory watched since the game was started or a save was loaded (from 0.7.10 forgotten when a
  save is loaded, as for `lastVisioneIs`), `null` before the first. `toTheEnd` and `skippedWhy` ("" when
  watched to the end) as judged above; `lines` is 0 when the memory is not known.

## 6h. Additions of plugin 0.7.11: reactions to events, a line the game keeps refusing, who is with you (still `"contract": 2`)

**Not yet confirmed in the game.** Nothing in `conversations.json` changes; the web tool needs no new field.

### Reactions to an event

The user's rule: a line that reacts to an event that matters in the moment plays **right after it**. These starts make
reactions:

| Start (`trigger.kind`) | The event |
|---|---|
| `visione_memory` | a Visione memory is over (6g) |
| `quest_completed` | a quest or quest step is finished - this includes the web tool's "after defeating a boss" (`quest_completed` on the boss's step) |

A dialogue with one of these starts, and a rotation's pick when the rotation has one of these starts, is a reaction to that
event (also "as if its moment came": then to "a Visione memory" / "a finished quest"). Its own rules (switches, how often,
own wait, `when`, chance, a rotation's order and priorities) are checked as before; what changes is when it starts:

- **Not held back by `minGapSeconds`** (the gap between dialogues) **nor by `quietAfterGameTalkSeconds`.** Once the player is
  back in the game - in the world, no pause, menu, map, loading, cutscene, game talk or Visione memory, past the quiet time
  after arriving - it waits only a **settle of 1.5 s** (on the play clock), then starts.
- **Never during a hold.** It waits through a pause, menu, map, loading, cutscene, the game's talk or another memory and
  starts 1.5 s after it ends. One of the plugin's own dialogues playing when the event happens finishes first; the reaction
  starts right after it (no gap). Background chatter on screen is waited out as for any dialogue.
- **First in line.** Reactions go ahead of every other waiting dialogue whatever its priority, and ahead of a dialogue the
  game cut off (6f; that one is then skipped this time, not counted, "a reaction to ... went first"). Between several
  reactions: the higher `priority` first, then the one picked first.
- **Its wait for a quiet moment** (`waitForOpeningSeconds`) counts only while the player plays and something other than
  the above keeps it back (background chatter): not while the game holds or talks, not while a dialogue of ours plays, not
  in the settle. A reaction never waits more than 30 minutes in all.
- **Dropped** (not counted as played): when another Visione memory begins while a reaction to a memory waits (the new
  memory has its own start once it is over); when the player is out of the world for 2 seconds or more (a save loaded); its
  `when` no longer holding right before its first line; `autoPlay` off.
- **After it** the usual gap applies to the next ordinary dialogue (a reaction played counts like any play: its count, own
  wait, rotation turn, `minGapSeconds` for the others, flags).
- **What says so:** the log and `recent`: "picked by the rotation 'X' ahead of 4 others that could play (its priority 5 is
  the highest), as a reaction to 'Mother and Son' - starts right away, ahead of the usual gap" (or "its moment came as a
  reaction to the quest step 'Y' being finished - starts as soon as you're back in the game, ahead of the usual gap"), then
  "started as a reaction to 'Mother and Son'". The in-game Now list's Coming up (and `comingUp`): "reaction to 'Mother and
  Son': starts as soon as you're back in the game" (a rotation: "picked 'Z' - reaction to ...: ..."), with " - held back:
  the game is paused or in a menu" while a hold keeps it; no gap countdown. `heldBack` shows the reaction's own hold-up
  while one waits. The details of the dialogue say the same; the start's words end "(it plays right after, ahead of the
  usual gap)".

### A line the game keeps refusing

The game can refuse a line (6e, the reasons in the log). Up to plugin 0.7.10 an automatic dialogue kept trying for up to 2
minutes - and counted as playing meanwhile, so nothing else could start. From 0.7.11 (play time: time while the game holds
does not count; a dialogue played again after a cut-off (6f) goes on from what its refusals had used, with no fresh allowance):

- **Automatic** (by itself or "as if its moment came"): **dropped after 5 s** of refusals with no reason given, or with a
  reason that does not clear by itself soon (the speaker unable to speak, not in the group around the player, too far
  away to be heard); with a reason that clears (a scene change, a cutscene or scripted scene, the game's own talk, a talk
  with someone, inspecting, a quest talk, someone nearby talking) it keeps trying, but **not longer than
  `waitForOpeningSeconds`** in all. Dropped means **not counted as played**, as for a skip after a cut-off: no `played`
  count, no cooldown, no rotation turn, no `minGapSeconds`, no flags. Log and `recent`: "dropped: the game would not let
  Oongka speak (no reason given) - not counted as played" (or the reason in brackets); history `result` `"refused"`,
  `reason` the same ending "; not counted as played".
- **Trying to start:** while the game has refused its first line and none was taken yet, the dialogue holds nothing back:
  other dialogues may start (reactions first) - the one trying then gives way, dropped and not counted ("the game would not
  let X speak, and another dialogue went first"). The in-game Now list shows "Trying to start: <name> - the game refuses
  Oongka's line (3 s)" instead of a "Playing" row; Coming up: "trying to start: the game refuses Oongka's line (3 s)".
- **By hand** (the menu or the web tool): it stops after **10 s** of refusals (6 before), the reason in the menu's status
  line ("Stopped: the game would not let Oongka speak for 10 seconds: <reason>") and in the history.

### Who is "with you" (the user's rule: "in my current party, as in summoned and near, at least 80 m")

Research: `re\inv\presence\FINDINGS.md` (patterns in its `sig.py`, one match each in build 2.05.00). **Not yet confirmed in the
game** - `re\inv\presence\watch.py` is the live check (it prints a "PARTY VERDICT" per companion when stopped: whether
summoning puts them into your party). Up to 0.7.10 a companion counted as with you when it was in the game's list of
characters and either within 80 m or **its position could not be read** - so a companion far away, whose position went
unreadable, stayed "with you" all session, and its lines were refused by the game.

From 0.7.11 Damiane / Oongka / Kliff (whoever you do not play) is **with you** when all of these hold:

1. in the game's list of characters (as before);
2. **summoned** - in the world by the game's own test: the character's two bytes `+0xC2` and `+0xCF` both set (what the
   game's "main mercenary summoned" check uses);
3. **in your current party**: the party part (parts `+0x108`, class `ClientPartyActorComponent`) has the same party handle
   (`+0x18`, bit 41 = in a party) as the character you play. While your own party cannot be read (no party part, no party,
   or the part not found in the game version) this point is left out - summoned and within 80 m - and the log says so once;
4. **within 80 m**, with both positions read the way the game measures distance: the transform part (parts `+0x1A0`)
   `+0xB4`/`+0xB8`/`+0xBC` plus 1000 m map squares (`+0xC0`/`+0xC2`); for a character riding or carried, through the parent
   block as the game does. **A position that cannot be read means away.**

**The hold:** a companion joins at once; leaves only after being more than 85 m away for 3 seconds. Not summoned, not in your
party or unreadable: away at once. Where the route is not found in a game version, the 0.7.10 rule applies (the log says so).

**Hearing range - before each line.** (From plugin 0.7.12 the range is CDBanter's own, 80 m by default - section 6i; what
follows is 0.7.11, and still applies where that is not possible.) The game lets a line be heard only within its hearing range for the line's kind: its
live setting, 10 m by default for "like the game's scripted remarks" (CDBanter's default), 30 m for "like background
chatter" (image `+0x7168068` / `+0x7168108`; the default while the setting does not read as a number; CDBanter never changes
these settings). So a companion can be with you at 50 m and still not be heard. Before each line CDBanter checks the speaker's
distance the same way: beyond the range the line is **not sent**; it waits (play time only - a pause or menu does not
count), looking again four times a second, **up to 10 s** for the speaker to come near (they usually follow), then sends it.
If they do not come, an automatic dialogue is **dropped without counting as played** ("dropped: Oongka was too far away to
be heard (34 m; the game lets them be heard up to 10 m) - not counted as played"); one started by hand stops after 10 s with
the same reason in the menu. Meanwhile the Now list shows "Trying to start: <name> - Oongka is too far away to be heard (34 m;
the game lets them be heard up to 10 m) - waiting for them to come nearer (3 s of at most 10 s)", and it holds no other
dialogue back. A replay after a cut-off goes on from the time already waited.

**What shows it:** the log ("situation: Oongka is no longer with you: 95 m away (with you means within 80 m)", "... not in
your party", "... not summoned (not in the world by the game's own test)", "situation: Oongka is with you, 6 m away", "line:
Oongka's line not sent: ..."); the Now list's "With you" row (selected: each one, how far, and who is too far to be heard);
the details of a "with you" condition ("no - not in your party", "no - 95 m away (with you means within 80 m)", "no - where
they are cannot be read"). `state.json` `now.present`, the `present` / `absent` conditions and `companion_joined` /
`companion_left` follow the new rule. The refusal reason "too far away to be heard" is also measured this way now, against
the live range when the line has none of its own.

Not part of it (for the author to decide): switching the default kind of line to the 30 m one.

### state.json additions

```json
"playing": {"id": "c_1296", "name": "...", "line": 1, "of": 1, "state": "next", "holdWhy": null,
            "refusedSeconds": 3, "refusedWhy": "the game gave no reason the plugin can see (...)", "tryingToStart": true},
"waiting": [{"id": "c_80f0", "name": "...", "forSeconds": 0, "blockedBy": "the game is paused or in a menu",
             "reactionTo": "'Mother and Son'"}]
```

- `playing.refusedSeconds` / `refusedWhy`: play seconds the game has refused the current line, and its reason; `null` while
  it does not refuse. `tryingToStart`: refused and no line taken yet (it holds nothing back).
- `waiting[].reactionTo`: what a reaction reacts to ("'Mother and Son'", "the quest step 'Slay the beast' being finished",
  "a Visione memory"), `null` for an ordinary candidate. `blockedBy` for a reaction is its own hold-up ("back in the game a
  moment ago" during the settle).

## 6i. Addition of plugin 0.7.12: how far a companion can be heard (still `"contract": 2`)

The user's report: a companion falling behind (sprinting, riding, gliding) had their line refused, or cut off mid-line.
Why (`re\inv\presence\RANGE.md`, read in the game's program): the game measures the speaker's distance from the character
you play when a line starts **and every frame while it plays**, and ends the line - voice, subtitle and mouth - once the
speaker is beyond the line's hearing range. CDBanter's lines had no range of their own, so the game used its setting for their
kind: 10 m ("like the game's scripted remarks") or 30 m ("like background chatter").

From 0.7.12 **every CDBanter line carries its own hearing range** (both looks): the setting `hearingRangeMeters`, metres,
**10 to 200, default 80** (the same as "with you", section 6h). The plugin writes it, squared, into the line's record before
handing it to the game (record `+0x50`) - the way the game's own companion chatter gives its lines a range (its calls to the
player reach 50 m). Both the start check and the per-frame check then use it. **No game setting is changed**; only CDBanter's
own lines are affected.

- **Setting:** `conversations.json` `defaults.hearingRangeMeters` (the web tool's default; missing = 80), the player's own in
  `settings.json` (section 5), `set_setting` with `name` `"hearingRangeMeters"` and a number (kept within 10 to 200),
  `state.json` `settings.hearingRangeMeters` (the value in use). In the game: Settings, **"Companions can be heard up to"**
  (below "How exact lines are shown"; Enter / Right: 10, 15, 20, 30, 40, 50, 60, 80, 100, 120, 150, 200 m, Left back), with
  the sentence "How far a companion can be from you and still be heard; beyond this their line is not started, or stops."
- **Before each line** (6h) the speaker must be within this range instead of the game's 10 m: beyond it the line is not
  sent; it waits up to 10 s of play for them to come near, then an automatic dialogue is dropped without counting as played
  ("dropped: Oongka was too far away to be heard (95 m; lines are heard up to 80 m) - not counted as played"); by hand it
  stops after 10 s with the same reason. The Now list's "With you" row: "Oongka: with you, 84 m away - too far to be heard
  (lines are heard up to 80 m)".
- **While a line plays** the game ends it once the speaker is farther than this range (measured in three dimensions - height
  counts, e.g. gliding far above a companion). The plugin then goes on with the dialogue as when a line ends early.
- **"With you" is unchanged:** in your party, summoned, within 80 m (6h). The two are separate: a smaller hearing range than
  80 m means a companion can be with you and still too far to be heard.
- **Checked at start-up** in the game's program, the whole way: the record routine leaves the largest float in `+0x50`
  ("the setting for the kind"); the show routine copies `+0x50` into its question to the start check; the start check uses it
  as the squared range while it is below the largest float; the range is written back into `+0x50` before the record is
  copied into the game's list of lines; the per-frame check ends a line by `+0x50`. Six byte patterns, each found exactly
  once, and the pieces must fit together. If any does not (another game version), **CDBanter's lines keep the game's range
  for their kind, as in 0.7.11**, the setting is not used, the Settings row says "the game's own 10 m (this game version)",
  and the log says why. The log says once at start-up which range is in use: "hearing range: CDBanter's lines are heard up
  to 80 m (setting 'hearingRangeMeters', the web tool's default) - the record check passed ..." or "hearing range: the record
  check FAILED (...)". Each line in the log also names its range ("heard up to 80 m").
- **supports** word `hearing_range`: the record check passed, so `hearingRangeMeters` is honoured.

The voice is played at the speaker's position, so from far away it may be quiet even while the subtitle shows (not seen
yet in the game). Not yet seen in the game.

## 6j. Plugin 0.7.13: "summoned" means following you; fights are read by the game's whole test (still `"contract": 2`)

Nothing changes in the files or words the web tool reads or writes; what changes is when `present`, `companion_joined` /
`companion_left`, `combat`, `combat_start` / `combat_end` / `in_combat` hold. Research: `re\inv\presence\FINDINGS.md` section 6
and `re\inv\fight\FINDINGS.md` (patterns in `re\inv\fight\sig.py`, one match each in build 2.05.00).

**Who is "with you" (6h, point 2 replaced).** "Summoned" is now the game's own **accompanying** test (the one its AI condition
CheckAccompany uses): the companion's character number (status part `+0x30`) is in its leader's accompany list (the clan part
`+0x110`, list `+0xB8` of 32-byte items, count `+0xC0`; a companion's leader is its owner, mercenary part `+0x118` `+0x18`; the
main character with byte `+0x96` set looks in its own list). The in-world bytes and your party are still required; then
within 80 m with the same hold. Seen on the running game (2026-11-25): with Oongka standing 60 to 145 m away, not following,
the in-world bytes were both set and his party was yours - which is why 0.7.11 / 0.7.12 counted him "with you" - while the
accompany list was empty. Also: a companion whose position reads as **exactly your own** (within 5 cm - the spot the game parks
a character it has not placed; 0.7.12 logged "Oongka is with you, 0 m away" while he was not summoned) counts as away unless
the accompany test says it follows you. New reasons in the Now list, the condition ticks and the log: "not summoned (not
following you, by the game's own accompany list)", "whether they follow you cannot be read", "not summoned (their position reads
as exactly yours ...)". Each change is logged with the readings that decided it, e.g. "situation: Oongka is no longer with you:
not summoned (...) [not summoned: not in its owner's (A0100001) accompany list (number 5, 0 in the list); in the world 1/1; your
party; 61.0 m]". Where the accompany test is not found in a game version, 6h applies plus the same-spot rule (the log says so).
**Not yet seen with a summoned companion**: `re\inv\presence\watch.py` is the live check (the `A` line must list the companion's
number while it follows you).

**Fights.** The game's in-battle test asks the character's "role" (byte `+0xC8`, through its table entry 0x188); when the answer
is yes - Kliff on the running game: `+0xC8` = 1 or 2 - the answer is **not** the byte `+0x164` that 0.7.12 read (so 0.7.12 never
saw a fight), but: the AI is not calm (parts `+0x58` -> `+0x50` -> byte `+0x40` != 3) and one of the target lists is not empty
(counts at the target part `+0x128`, `+0xA0`, `+0xB0`, `+0xC0`). From 0.7.13 two signals, either counts: (1) that whole test for
the character you play and for the main character; (2) once a second, a character within 40 m that the game's test puts in a
fight and whose target lists hold you. `combat` reads "cannot be read" only when neither signal can be read. Where the rest of
the test is not found in a game version, the byte `+0x164` alone (as before), the second signal off. The log says "situation: a
fight started (the game's battle test for the character you play: in a fight: target lists 0/2/0/0 (role 2); nearby: ...)",
"situation: the fight is over (calm for 8 s; it lasted 40 s)", and on each change of either signal "situation: fight yes - the
game's battle test yes, characters in a fight with you nearby 2 (...)". **Not yet seen in a real fight**: `re\inv\fight\watch.py`
is the live check.

## 7. Keys and catalogues

Rules name quests, missions, knowledge entries and regions by the game's own numeric keys. The catalogues
that give them names were built from the game's data tables:

- `re\inv\story\story.json`: `chapters`, `quests` (key, internal name, English name `en`, `chapter`,
  `story_order` 1 to 41 on main-story quests, `missions`), `missions` (key, name, `en`, `quest`,
  `order_in_quest`), `knowledge` (key, name, `en`, `group_path`), built by `re\inv\story\cat.py`.
- `re\inv\world\places.json`: `places` (key, internal name, `english`, `kind` such as `region.place`,
  `parent`), built by `re\inv\world\places.py`. Only kinds starting with `region.` are usable in
  `regions` lists.

Example (main story, chapter 7): quest 1000597 "Dawn" (Pailune is retaken), quest 1000099 "Decisive
Battle" (the fight with Myurdin); region 1102 "City of Pailune", 14000 "Pailune" (area).

## 6k. Addition of web tool 0.7.0: lines that play only if, branches, variables (still `"contract": 2`)

The user's words: a line can play only if something holds ("optional and off by default"); a dialogue can split into ways
("Kliff talks, then Oongka OR Damiane with their individual lines ... and the conversation continues"; "if conditions for
neither are satisfied ... Kliff says something else in a branch made for it (otherwise it stops)"); and "flags should be able
to hold a variety of values such as strings and numbers, and we can increase them as numbers or rewrite them. For example,
when a conversation repeats for the 3rd time, Kliff gets annoyed and says something different."

**For the plugin to build.** The web tool writes all of this from 0.7.0 (`studio\convs.py`: `_clean_steps`, `_clean_cond`,
`_clean_actions`, `var_holds`, `required_speakers`; the page's copy of the rules is `studio\web\branchlogic.js`, checked
against `convs.py` by `studio\tests\test_branching.py`). Supports word: **`branching`** (everything in this section except
`set_var`, which has its own word).

### Steps: lines and branch blocks

A conversation's `steps` (and every `steps` inside a branch) is a list of:

- **A line** - as in section 1 (`speaker`, `lineKey`, `voice`, `text`, `pauseBeforeMs`, `durationMs`, `soundFormat`), plus two
  optional fields:
  - `"if": <cond>` - the line plays only if the condition holds **and its speaker is with you** (6h, 6j); otherwise it is
    **skipped**, its `pauseBeforeMs` too, and the dialogue goes on with the next step. Missing = the line always plays.
  - `"do": [<change>, ...]` - what changes once the line has been said (below).
- **A branch block**:

```json
{"type": "branch",
 "branches": [
   {"if": {"present": ["Oongka"]}, "label": "", "steps": [ ...lines and branch blocks... ]},
   {"if": {"present": ["Damian"]}, "label": "Damiane's way", "steps": [ ... ]}
 ],
 "else": {"label": "", "steps": [ ... ]},
 "ifNone": "stop"}
```

  When the dialogue reaches the block, the ways are checked in order; the **first way whose `if` holds** plays its `steps`
  (lines and further branch blocks, at any depth), then the dialogue goes on with the step **after the block**. When none
  holds: the `else` steps if there is an `else` (then on after the block); without `else`, `ifNone` decides: `"stop"` (the
  default, also when missing) - the dialogue ends there; `"continue"` - it goes on after the block. A way's `steps` may be
  empty (nothing is said there; the dialogue goes on after the block). `label` is the author's name for a way, free text up
  to 80 characters, often `""`; for the log and the menu (when it is empty, say "way 1", "way 2", "otherwise").
- A line written by an older web tool has no `type`; `"type": "line"` is allowed and means the same. Any other `type`: the
  web tool never writes it; the plugin leaves that conversation out (log says why).

**When things are checked.** A line's `if` and a block's ways are checked when the dialogue reaches them: after the line before
has ended (section 2, 6e), before the line's own `pauseBeforeMs`. Conditions see the game and the variables as they are at that
moment, so a change made by an earlier line of the same dialogue (`do`) already counts. Starting by hand
(`play_conversation`, the menu) checks them the same way.

**Limits** (the web tool never writes more; a conversation beyond them is left out by the plugin, with the reason in the log):
at most **200 steps in all**, counting every line and every branch block at every depth (this replaces section 1's "200 steps
per conversation"); branch blocks inside branch blocks at most **8** deep; at most **16** ways per block (plus `else`); a
condition at most **8** groups deep with at most **64** parts; at most **32** changes in one `do`.

### The speaker rule (the plugin's rule, unchanged; what changes is who is required)

- **A line without `if` whose speaker is not with you** when the dialogue reaches it: the dialogue **stops there**, exactly as a
  line whose speaker is missing stops it today (history `result` `"missing"`, not counted as played). This holds inside a way
  too. (The user's scenario 2: "Kliff talks, then Oongka, then Damiane IF she is present; otherwise, if the user didn't put a
  conditional, the lines from her and after get ignored.")
- **A line with `if`** never stops the dialogue for a missing speaker: it is skipped.
- **Required speakers.** Section 1 says every step's speaker is added to `present`. From this section: only the speakers of
  **lines directly in the conversation's `steps` (outside every branch block) without `if`** are added to `present` (for its
  start and for a rotation's pick, `MemberCanPlay`). A speaker whose lines are all inside branch blocks or all have `if` is
  not required. `"controlled"` is never required (as before). Example: `steps` = Kliff, then a block "If Oongka is with you:
  Oongka" / "If Damiane is with you: Damiane" -> required: Kliff only.
- The web tool makes this visible: in "With the player" the required speakers are ticked and locked ("speaks in this
  dialogue"), and a line without `if` inside a way whose speaker is not sure to be with you is marked "If Oongka isn't with
  you, the dialogue stops here." (also in the dialogue's summary and the save report: `stopWarnings`). It treats a speaker
  as sure to be with you when they are required, ticked in `when.present`, the only one in `when.playingAs`, or made sure by
  the way's condition (and, for a later way or `else`, by the earlier ways not holding).

### Conditions `<cond>`

One JSON object, one of:

| shape | holds when |
|---|---|
| an object of `when` fields, e.g. `{"present": ["Oongka"], "weatherIs": ["rainy"]}` | every field holds, with exactly the meaning it has in `when` (section 1 and every later addition: `present`, `absent`, `playingAs`, quests and missions, knowledge, `inRegions` / `notInRegions`, `inAreas` / `notInAreas`, `combat`, `timeBetween`, `dayPhaseIs`, `weatherIs` / `weatherIsNot`, `temperatureIs` / `temperatureIsNot`, `lastVisioneIs` / `lastVisioneToEnd`, `flagsSet` / `flagsClear`). The same supports words count (`when:<field>`): a field the plugin cannot read never holds. Bosses never reach the plugin: the web tool writes them as quest steps, as for `when` (`missionsDone` ...) |
| `{"all": [<cond>, ...]}` | every one holds (at least one inside) |
| `{"any": [<cond>, ...]}` | at least one holds (at least one inside) |
| `{"not": <cond>}` | it does not hold (the page's "None of these" is `{"not": {"any": [...]}}`) |
| `{"var": "<name>", "is": "<op>", "value": <value>}` | the variable compares as below; `"is"`: `"="`, `"!="`, `"<"`, `"<="`, `">"`, `">="`, `"set"` (has a value), `"unset"` (has no value); `value` is left out for `set` / `unset`, and is a number for `<`, `<=`, `>`, `>=` |
| `{"played": "this" \| "<conversation id>", "is": "<op>", "value": <n>}` | how many times that conversation has **played to the end in this playthrough, before the current play** (`memory\<playthrough>.json` -> `played[id].count` as it counts for the loaded save, section 3) compares with `n` (a whole number, 0 or more); `"is"`: `"="`, `"!="`, `"<"`, `"<="`, `">"`, `">="`. `"this"` is the conversation being played, by its id in `conversations.json` (a rotation's copy has its own id, 6a). So "the 3rd time" is `{"played": "this", "is": "=", "value": 2}`. An id that is not in the file counts as never played |

Only one of `all` / `any` / `not` / `var` / `played` per object, and nothing else beside it; an object without any of them is
a `when` object. An empty object or an empty list never comes from the web tool.

**How variables compare** (`convs.var_holds`; the same in `branchlogic.js`): a variable without a value counts as **0** when
compared with a number (`"<" 3` holds, `"=" 0` holds, `">" 0` does not); a number compares as a number (`2.0` = `2`); a word
(text) equals only the very same word (case counts); `true` equals only `true`; a variable holding a word or `true` is never
`<`, `<=`, `>`, `>=` a number and never `"="` a number (`"!="` holds); a variable without a value never equals a word or
`true` (`"!="` holds). `set` holds for any value (0 too), `unset` only when it has none.

### Variables

- **Names** as flags: letters, digits, `_`, `-`, `.`, up to 40 characters. **Values**: a number (whole or with decimals,
  between -1,000,000,000,000 and 1,000,000,000,000), a word (text, 1 to 200 characters) or `true`. "No value" is the absence
  of a value, never `false` or `null` in a change.
- **Flags are variables.** A flag that is on is a variable holding `true`; off = no value. `when.flagsSet: [x]` = x has a
  value; `when.flagsClear: [x]` = x has no value; `setFlags: [x]` = set x to `true`; `clearFlags: [x]` = clear x; the
  `set_flag` request with `on` true / false = set to `true` / clear. Everything that works with flags keeps working.
- **Kept per playthrough** by the plugin in `memory\<playthrough>.json`, never in a game save. Proposed shape (the web tool
  reads it; `studio\bridge.py` `memory`):

```json
"vars": {
 "times_annoyed": [{"value": 1, "clock": 398, "ms": 1763600000000}, {"value": 2, "clock": 412, "ms": 1763600100000}],
 "mood": [{"value": "grumpy", "clock": 412, "ms": 1763600100000}],
 "met_hermit": [{"value": true, "clock": 120, "ms": 1763590000000}, {"value": null, "clock": 300, "ms": 1763595000000}]
}
```

  Per variable its changes, oldest first, each with the story `clock` it was made at (section 3); `"value": null` = cleared.
  The value that counts is the newest change whose `clock` is not above the loaded save's clock (so loading an older save
  sees the older value, as section 3 does for flags); none = no value. Keep at most the last 20 changes per variable, and up
  to 10,000 variables. An older file's `flags` are read as variables (`"on": true` = `true`, off = no value); new changes go
  into `vars` (the web tool shows both).

### Changes `<change>`

| change | does |
|---|---|
| `{"set": "<name>", "to": <value>}` | gives the variable that value (`true` = a flag switched on) |
| `{"add": "<name>", "by": <number>}` | adds the number (a minus number takes away; never 0); a variable without a value, or holding a word or `true`, counts as 0 |
| `{"clear": "<name>"}` | takes its value away (a flag switched off) |

- **A conversation's `"do"`** (top level, next to `setFlags` / `clearFlags`) runs when the conversation **counts as played**
  (section 2 point 5), together with its flags: `setFlags`, then `clearFlags`, then `do` in order. The web tool never names a
  variable in more than one of them, nor twice in one `do`. Not when it is cut short, skipped after a cut-off (6f) or
  dropped (6h) - as for flags. A rotation's copy keeps its `do` (as its flags, 6a).
- **A line's `"do"`** runs **once that line has been said**: the game took it and it ended (also when the game ended it early,
  6i). Not when the line was skipped, refused, or not sent. It stays done even if the dialogue is cut short afterwards. When
  a dialogue cut off by the game's talk is played again from its first line (6f), the `do` of lines already said in the
  cut-off attempt is **not** run a second time.
- The web tool writes a conversation-level `do` whose every change is "set to `true`" or "clear" as `setFlags` / `clearFlags`
  instead (no `do`), so such a dialogue needs nothing new from the plugin.

### Ending, counting, what says so

- A dialogue that ends because a block found no way and its `ifNone` is `"stop"` (or simply after its last step) has ended
  normally: it **counts as played** (count, cooldown, rotation turn, `minGapSeconds`, flags and `do`) - **provided at least
  one line was said**. When no line was said at all (every line skipped, or a block stopped it before any line), it does not
  count as played: history `result` `"conditions"`, `reason` "nothing to say: no line's conditions held" (or "... none of
  the ways of the first branch holds").
- Suggested log and menu words: "line 3 skipped: only if Damiane is with you - no (Damiane is not with you)", "branch at step
  2: took 'If Oongka is with you'" (or "way 2" when the label is empty), "branch at step 2: no way holds - the dialogue ends
  here (if none: stop)", "... - carries on (if none: carry on)", "variable times_annoyed: 1 -> 2 (line 4 of 'X')", "variables
  after 'X' played: mood = 'grumpy'". `state.json` `playing` may add `"path"`: the path of the current line, in the web
  tool's words of the file (`"steps[1].branches[0].steps[0]"`); the web tool does not need it yet.
- A condition with an unknown shape or field never holds (log once per conversation); the web tool never writes one.

### Requests and state.json

- New request **`set_var`**: `{"action": "set_var", "name": "<name>", "value": <number | word | true | null>}` - sets the
  variable in the current playthrough (`null` = clear), like a change made by a line; answer in `lastRequest` as usual.
  Supports word **`set_var`**. The web tool's game panel shows every variable with its value (from the memory file) and sets
  or clears one with it.
- **`branching`** in `supports`: the plugin reads branch blocks, a line's `if` and `do`, a conversation's `do`, the `var` and
  `played` conditions, and keeps `vars`. **The web tool writes a conversation that uses any of them only when the plugin last
  seen lists `branching`**, or when no plugin was seen yet (no `state.json`). Otherwise it leaves that conversation out of
  `conversations.json` and names it in the save report (`leftOut`, "it has a branch, a line that plays only if…, or changes a
  variable, and the CDBanter last seen in your game does not know those; ..."). When `state.json` later lists `branching`,
  the web tool saves the file again by itself (on its next look at the game, about once a second while the page is open, or
  at its next start), and the plugin re-reads it as usual.

### Example (the user's three scenarios in one dialogue)

```json
{"id": "c_who", "name": "Who is with me", "enabled": true, "pack": "my_lines", "notes": "",
 "steps": [
  {"speaker": "Kliff", "lineKey": "k1", "voice": "unique_kliff", "text": "Right then.", "pauseBeforeMs": 0, "durationMs": 1500},
  {"type": "branch", "ifNone": "stop",
   "branches": [
    {"if": {"present": ["Oongka"]}, "label": "", "steps": [
      {"speaker": "Oongka", "lineKey": "o1", "voice": "unique_oongka", "text": "Where to?", "pauseBeforeMs": 300, "durationMs": 1200}]},
    {"if": {"present": ["Damian"]}, "label": "", "steps": [
      {"speaker": "Damian", "lineKey": "d1", "voice": "unique_damian", "text": "Lead on.", "pauseBeforeMs": 300, "durationMs": 1100}]}],
   "else": {"label": "", "steps": [
      {"speaker": "Kliff", "lineKey": "k2", "voice": "unique_kliff", "text": "Just me, then.", "pauseBeforeMs": 300, "durationMs": 1400}]}},
  {"speaker": "Damian", "lineKey": "d2", "voice": "unique_damian", "text": "I'm here too.", "pauseBeforeMs": 300, "durationMs": 1000,
   "if": {"present": ["Damian"]}},
  {"type": "branch", "ifNone": "continue",
   "branches": [{"if": {"played": "this", "is": ">=", "value": 2}, "label": "Third time or later", "steps": [
      {"speaker": "Kliff", "lineKey": "k3", "voice": "unique_kliff", "text": "Again? Really?", "pauseBeforeMs": 300, "durationMs": 1300,
       "do": [{"add": "times_annoyed", "by": 1}]}]}]},
  {"speaker": "Kliff", "lineKey": "k4", "voice": "unique_kliff", "text": "Let's go.", "pauseBeforeMs": 300, "durationMs": 900}
 ],
 "trigger": {"kind": "manual"}, "when": {}, "chancePercent": 100,
 "repeat": {"mode": "always", "times": 1, "cooldownMinutes": 0}, "priority": 0,
 "setFlags": ["met_both"], "clearFlags": [], "do": [{"set": "mood", "to": "grumpy"}]}
```

Required: Kliff only. With Oongka: Kliff, Oongka, (Damiane's line skipped), Kliff. With neither: Kliff, "Just me, then.",
Kliff. Played twice before: the "Again? Really?" line plays and `times_annoyed` goes up by one. Without the `else` and with
neither companion, it would end after "Right then." (and count as played: one line was said).

### Plugin 0.8.0: what the plugin does with this (the plugin's side of 6k)

Plugin 0.8.0 lists `branching` and `set_var` and does all of the above. Where 6k leaves a detail to the plugin:

- **Who is checked, and when.** The speakers of lines that always play (outside every branch, without `if`) are the required
  ones: an automatic start (and a rotation's pick) needs them with you, as `present` always did; a start by hand needs them in
  the world, as before. Their lines are not checked against "with you" again while the dialogue plays: when such a line is due
  its speaker must still be in the world and within hearing range (6h, 6i: waited for up to 10 s, then an automatic dialogue is
  dropped, a hand one stopped), exactly as in 0.7.14. Every other line is checked when the dialogue reaches it: a line with `if`
  is skipped when its speaker is not with you (6h, 6j) or its condition does not hold; a line without `if` inside a branch stops
  the dialogue when its speaker is not with you (history `"missing"`, its reason e.g. "Damiane is not with you (not summoned
  ...), and line 3 (Damiane's, step 2, way 1, step 2) has no 'only if' - the dialogue stops there").
- **A line with `if` whose speaker is gone when it is due** (after its `pauseBeforeMs`), or stays beyond hearing range for the
  10 s a line waits (6h), is skipped too - never a stop and never a drop.
- **Changes and how a play counts.** A line's `do` runs for every kind of play (by hand, from the web tool, automatic) once the
  game is done with the line, and at most once per moment: the lines whose changes were made are carried through a cut-off and
  its replay (6f). A conversation's `do` runs where its flags are set: when an automatic play counts as played (section 2 point
  5; plays by hand and from the web tool never count, as before). `{"played": "this"}` counts automatic plays only, as `repeat`
  does. A dialogue that says nothing (no line taken by the game) is not counted, and starts no own wait either: history
  `"conditions"`, reason "nothing to say: no line's conditions held" or "nothing to say: none of the ways of the branch at step
  1 holds"; the in-game status "Not played: 'X' has nothing to say right now - ...".
- **Words.** Lines are numbered in the order of the file, every line at any depth counting ("line 3 of 7"; `playing.line` /
  `of` likewise, `playing.path` the line's path). Steps are named "step 2", inside a way "step 2, way 1, step 1" (a way with a
  label: "step 2, 'Damiane's way', step 1"; the `else` way: "otherwise"). A way without a label is named by its condition in
  the log: "took the branch 'If Oongka is with you' (step 2)". The history's `reason` of a dialogue that played is the way it
  went, e.g. "took the branch 'If Oongka is with you' (step 2); skipped Damiane's line (line 3: Damiane is not with you (not
  summoned ...))", at most 400 characters (`plays[].reason` may now be up to 400 characters long; it was 200).
- **The memory file.** `vars` as above, each change written as `{"value": ..., "clock": ..., "ms": ...}`; an older file's
  `flags` are read into `vars` (a name in both: `vars` wins) and the file is written without `flags` from then on (the web tool
  shows them among the variables). A variable cleared that had no value yet is noted too (the Memory list shows it as a flag
  that is off), as `set_flag` with `on` false did.
- **A condition's when-fields** are checked by the same code as a conversation's `when` (its menu words too); a field this
  plugin does not know, or a shape it does not know, never holds, and the log names it once each time the file is read.
- **`set_var`** answers e.g. "Variable mood is now 'grumpy' (was no value)", "Variable left_town is cleared (no value) (was
  yes)", with " - for this session only: the playthrough is not recognised" when it cannot be kept.

## 6l. Plugin 0.9.0 and web tool 0.8.0: a dialogue in a rotation keeps its own start, how often and chance (still `"contract": 2`)

**The user's rule (2026-11-30):** "When does it start should be respected just like Only If, where the more specified
rule (typically the one the dialogue already has) supersedes the rotation. The rotation is only so it can serve as a
backup when nothing else satisfies but something else in the rotation can." Until now a member's own start, chance and
repeat limits were dropped (6a note: written as `trigger` rotation, `chancePercent` 100, `repeat` always), so e.g. a
dialogue made for the memory "Archive Entry #7" played after any memory, and "Once" dialogues played again and again.

### The three roles (decided by the web tool, per rotation and member dialogue)

Compare the dialogue's own `trigger` with its rotation's `trigger`:

| role | when | what it does |
|---|---|---|
| `backup` | its own start is `manual` (also `rotation` / none); or the same kind as the rotation's and it names nothing the rotation's does not (see below); or both are the same timing kind (`interval`, `idle`, `in_combat`: the numbers are the rotation's) | as before: plays when the rotation's moment comes and the rotation picks it (rounds, priority, order) |
| `particular` | the same kind as the rotation's start, and **narrower** in at least one way (below) | plays at its **own** start, **ahead of the rotation**: for that event the rotation's backup pick does not happen |
| `own` | a different kind of start from the rotation's (e.g. `companion_joined` or `enter_region` or `idle` in an `interval` rotation) | plays at its **own** start; the rotation only adds its conditions and its on/off switches |

**Narrower**, field by field of the same kind: a list field (`memories`, `knowledge`, `quests`, `missions`, `regions`,
`areas`, `who`, `weather`, `phases`, `temperature`, and any other list a start kind has) is narrower when the member's
list is not empty and is not exactly the rotation's list (empty = any); `toTheEnd` is narrower when the member says true
and the rotation false; `near_point` (a position) when the point or radius differs. Equal or wider in every field =
`backup`. A kind with no such fields (`combat_start`, `combat_end`, ...) is always `backup` when the kinds are the same.

### In `conversations.json`

A member conversation is still written with `"rotation": "<rotation id>"` and `"trigger": {"kind": "rotation"}` (so an
older plugin goes on treating it as before), now with:

- its **own** `chancePercent` and `repeat` (once / up to N / always, its own `cooldownMinutes`), no longer 100 / always;
- for `particular` and `own`: `"rotationRole": "particular"` or `"own"` and `"ownStart": {its own trigger object, exactly
  as a conversation's trigger}`. A `backup` member has neither field.

A dialogue that is `own` in a rotation is written once for that rotation (not as a backup copy too). Something in two
rotations is still written once per rotation (6a note); a dialogue that is `particular` or `own` in more than one rotation
is written as such only for the first of them, and the web tool says so on the page.

Web tool 0.8.0, how it applies the above (no change of meaning):
- The starts are compared as the web tool keeps them: "after defeating a boss" (`boss_defeated`, written for the plugin as
  `quest_completed`, section 1) is a kind of its own with the list `bosses`. `ownStart` is written as the plugin reads a
  start (a boss start already turned into quest steps); when such a start brings a condition along ("the last of the
  Lunar Reapers": all of them done), that condition is joined into the member's `when`.
- Lists compare as sets (order and repeats do not matter). A single choice that differs counts as narrower (only
  `interaction` has one, with one choice today). `near_point` compares `x`, `y`, `z` and `radius` as numbers.
- "The first of them" is in the order the rotations are written; a rotation that is not written (its pack switched off)
  does not count. In a later rotation the dialogue is written as a backup (neither field), and the save report's
  `memberNotes` names it for that rotation.
- A single line, and a custom line a whole pack brings in, has no start, chance or repeat of its own: a backup with
  `chancePercent` 100 and `repeat` always. From web tool 0.8.0 a whole pack does not bring in on its own a custom line that
  any dialogue sent to the game says (of any switched-on pack, at any depth, also inside a branch; 6a said "of the pack's
  own dialogues"): it plays through that dialogue, with its conditions. A line put in a rotation on its own row stays.

### What plugin 0.9.0 does (supports word `rotation:own_start`)

- **`particular`**: it is armed by `ownStart` exactly like a conversation with that trigger (same matching, reactions to
  Visione memories and quests as in 6h). When its start fires it is checked like any conversation (switched on, its own
  repeat and own wait, its own `when`, everyone who speaks present, its own chance) **plus** its rotation's switches (the
  rotation `enabled`, switched off in the game, "Start when its rotation picks it" does **not** apply - its own kind's
  "Start ..." switch does) and the rotation's `when`. The rotation's `chancePercent` and `cooldownMinutes` do not apply.
  When it is picked, the rotation makes **no backup pick for that same event**. Of several `particular` members of one
  rotation that fire for the same event, one plays: the highest `priority`, then the rotation's order among equals. It
  takes no turn in the rotation's round and is never held back by having had one (rounds are for the backups). If none
  of them can play (a condition, its chance, its repeat limit), the rotation's moment goes on as before and a backup is
  picked - if the rotation's own start matches that event (e.g. a `toTheEnd` rotation does not start after a skipped
  memory, while a `particular` member without `toTheEnd` does).
- **`own`**: armed by `ownStart`, checked like any conversation plus the rotation's switches and `when` (as above); it
  plays at its own moment, does not take or need a turn and never blocks the rotation's pick.
- **`backup`**: as before (6a), except that its own `chancePercent` now counts: a member whose chance roll misses is
  passed over this time like one whose conditions do not hold (the log says so). Its own `repeat` was already honoured.
- Fire order: for one event the `particular` members are handled before their rotation, so the backup knows.
- In-game texts: the dialogue's details say how it starts in its role, e.g. "When 'Archive Entry #7' (a Visione memory) is
  over - ahead of the rotation 'Kliff: Visione Rotation', whose other dialogues are the backup", "When Oongka joins (listed
  in the rotation 'Kliff & Companions Dialogue', whose conditions and switch also apply)", "When its rotation 'X' picks it
  (a backup)". The rotation's details mark its members as first for their own moment / at their own moment / backup.
  "As if its moment came" (Insert) on a `particular` or `own` member behaves as if its own start had fired.
- **Plugin-side precisions (0.9.0, same meaning):**
  - A `particular` or `own` member's play is its own: it notes no turn, does **not start the rotation's own wait**
    (`cooldownMinutes`) and does not move the rotation's "every so often" timer; while it plays, the rotation's moment is
    not held back (only a backup playing holds it back, as before). Its history entries still name the rotation in
    `rotation` (so the rotation's "Latest plays" lists them), although it took no turn there.
  - "The same event": the starts set off by one happening share it (one memory over, one entry learned, one place entered or
    left, the quest changes read in one round, one companion joining, one timer, one "as if its moment came"). A
    `particular` member still waiting from an earlier event does not keep its rotation from picking a backup for a later one.
  - Several `particular` members of one rotation for the same event with the same `priority`: in an `in_order` rotation the
    one listed first; in a `shuffle` / `random` rotation one at random. The others are noted in the log ("passed over: ...",
    "not started: ... was also made for this moment and goes first").
  - The rotation's `when` is checked when the member's start fires and again right before its first line (as its own `when`).
  - A backup's own `chancePercent` is rolled only when it is below 100, then scaled by the player's chance setting (like any
    chance); 100 % is never rolled, so a file written before web tool 0.8.0 (every member 100 %) behaves exactly as before.
  - `rotationRole` `particular` / `own` without a usable `ownStart` (missing, `manual`, `rotation`, or a kind this plugin
    does not know), or an unknown `rotationRole`: the member is a backup (the log says why), as an older plugin treats it.

### Visione: a memory the plugin could not name (plugin 0.9.0)

Seen 2026-11-30: a Visione that lasted 8 s, whose name was not found yet (naming took 12 s the first time) and of which no
spoken lines were known, was judged "watched to the end" (as a memory without spoken lines, 6g) and started a `toTheEnd`
rotation. From 0.9.0 a memory that could not be named counts as **not known to have been watched to the end**: a
`toTheEnd` rule does not start after it (the log and the history say "which memory it was is not known, so not counted
as watched to the end"); a rule for any memory without `toTheEnd` still starts. A named memory without spoken lines is
judged as in 6g.

Plugin-side precision (same meaning): it is judged so everywhere - `state.json` `now.lastVisione` has `"toTheEnd": false`
and `"skippedWhy": "which memory it was is not known, so not counted as watched to the end"`, the condition
`lastVisioneToEnd` does not hold after it, and the Now list says "not counted as watched to the end (which one it was is
not known)". A real skip found first (a line cut off, too few lines, under 3 s) keeps its own reason. A `toTheEnd` rule
not started after it gets a history entry (`result` `"conditions"`, `reason` as above).

### Visione: the last line cut off as the memory closes (plugin 0.9.0, the user's rule of 2026-11-30)

Seen 2026-11-30 (log 6110 s): "the memory 'Archive Entry #7' is over after 43 s - skipped: one of its lines was cut off with
2.1 s left as it ended (7 of its 7 spoken lines said)". Every spoken line had been said; the memory most likely closed by
itself a little before its last line's sound ran out, and the `toTheEnd` rotation did not start. From 0.9.0: when **every**
spoken line of the memory was said (it is named, so the number is known) and **only the last** of them (the one that came
last) was cut off as it closed with **at most 3 s** left, it counts as **watched to the end**; the log says "watched to the
end (its last line still had 2.1 s left as it closed)", the Now list "to the end (its last line still had 2.1 s left as it
closed)", `skippedWhy` is `""`. Still **skipped**: an earlier line cut off too (at any time while it played), a spoken line
never said, or the last line with more than 3 s left.

## 6m. Plugin 0.9.1 and web tool 0.8.2: what a rotation does when the dialogue it lands on cannot play (still `"contract": 2`)

**The user's rules (2026-11-30):** "Each dialogue's own chance and memory will never be superseded. So if it played, it
played and remembers it." And: "if a rotation lands on a dialogue and its chance didn't play, it will have an option
setting where if a line didn't play for whatever reason (condition not satisfied, chance roll not hit etc.) it can either
choose another one immediately or wait for the next round." He chose: the option is **per rotation**; the dialogue that was
landed on **uses up its turn**; dialogues that can **never play again** are **left out** of the landing.

### In `conversations.json`

A rotation may say `"ifPickCannotPlay": "another"` (the default; also when missing) or `"wait"`.

### What plugin 0.9.1 does (supports word `rotation:if_pick_cannot_play`)

- **`another`** (as in 6a / 6l, unchanged): of its backups, only those that can play right now take part in the pick
  (switched on, how often, own wait, conditions, everyone who speaks there, own chance); one of them plays.
- **`wait`**: when the rotation's moment comes (its own switches, wait, conditions and chance passed as before), it
  **lands** on one of its backups by exactly the same rules as a pick - rounds (`used`), priority, `order` - but among
  every backup that could still play some day: left out are only those switched off (in the web tool or in the game),
  whose repeat limit is used up (`once` / `limited` reached), or that have no lines. Then the landed one is checked
  like any pick (own wait, `when`, everyone who speaks there, its own chance rolled). If it can play, it plays as before.
  If not, **nothing plays this time**: the landed one's turn counts as had (it goes into `used`, exactly as a play would;
  it is not counted as played and its own memory - `played`, its own wait - does not change), and the rotation waits for
  its next moment (an `interval` rotation's timer starts again as after a pick; a reaction to an event is simply over).
  The log, the history and the in-game "Latest plays" say e.g. "'Kliff: Visione Rotation' landed on 'A memory..
  Interesting', which could not play (chance) - nothing this time; it waits for its next moment (its turn is used)".
- `particular` and `own` members (6l) are never landed on and are not affected.
- The rotation's in-game details say which it does: "If the one it lands on cannot play: it picks another right away" /
  "... nothing plays until its next moment".
- Note on priority: a higher-priority backup goes first in each round, so with `wait` one whose conditions rarely hold
  makes the rotation quiet once per round. The web tool says so where the option is set.
- **Plugin-side precisions (0.9.1, same meaning):**
  - A value other than `"another"` / `"wait"` is read as `"another"` (the log says so).
  - The history entry of a landing where nothing played is the **landed dialogue's** (its `id`, with `rotation` = the
    rotation's id, so its own and the rotation's "Latest plays" and the Now list show it), `result` `"chance"` (its own
    chance missed), `"limit"` (its own wait still runs, or the playthrough is not recognised yet) or `"conditions"` (its
    `when` or someone who speaks there), `reason` = the sentence above, e.g. "'Wait rot' landed on 'X', which could not
    play (a flag is off) - nothing this time; ...". The log line is the rotation's ("auto: 'Wait rot' - landed on ...").
  - Nothing played, so the rotation's own wait (`cooldownMinutes`) does not start. "As if its moment came" on a `wait`
    rotation lands the same way (its timer starts again too when nothing plays).
  - When every backup is left out: "its moment came, but none of its dialogues can play any more" (history `"conditions"`).
  - The rotation's details: each backup it may land on that cannot play right now says "the rotation may land on it, but
    it cannot play right now (...) - then nothing plays this time"; a left-out one "... - the rotation does not land on it".

## 6n. Plugin 0.9.2 and web tool 0.8.3: multiple starts on one dialogue (still `"contract": 2`)

**The user's rules (2026-12-01):**
1. One dialogue may have more than one start condition (up to 8 total). The starts act as an **inclusive OR**: when start A,
   start B, or both fire, the dialogue plays **once** — never twice. Each start gets a **fresh chance roll** (if start A misses
   its chance roll, start B still rolls fresh), whereas if start A already queued, started, or cut it off, start B does not start
   it again.
2. **`Only if` (`when`) is shared on the whole dialogue** (there is no per-start `when` for the author).
3. **Multi-start is on dialogues only** — including dialogues inside a rotation. Rotations themselves stay single-start.

### In `conversations.json`

- **Standalone dialogue:** keeps `"trigger"` as start 0 and may add `"extraTriggers": [ trigger, ... ]` (up to 7 extra starts,
  8 starts total; omitted when empty). Neither `"trigger"` nor any entry in `"extraTriggers"` may be `"manual"` or `"rotation"`
  when `"extraTriggers"` is present.
- **Trigger-local boss prerequisites:** when a boss trigger (`boss_defeated`, lowered by Studio to `quest_completed`) is combined
  with other starts on the same dialogue — or on a rotation member with multiple own starts or `alsoBackup` — Studio puts that
  boss's prerequisite missions/quests on the lowered `quest_completed` trigger itself (`"requireMissionsDone": [...]` and/or
  `"requireQuestsDone": [...]`) rather than merging them into the dialogue's shared `when`, so they gate only that boss start
  and never block the dialogue's other starts. Single-start dialogues keep using `when` as before.
- **Dialogue inside a rotation (6l + 6n):** each start of a member is classified against the rotation's start with the same 6l
  rule (`backup`, `particular`, or `own`):
  - If all starts are `backup`, the member is written as a plain backup (unchanged from 6l).
  - If at least one start is `particular` or `own`, the first non-backup start becomes `"rotationRole"` + `"ownStart"` as in 6l,
    any additional non-backup starts are written in `"extraOwnStarts": [ {"role": "particular" | "own", "trigger": ...}, ... ]`
    (omitted when empty), and if any other start classified as `backup`, `"alsoBackup": true` is also written (omitted when false)
    so the rotation may still pick it as a backup at the rotation's own moment.
  - `"extraTriggers"` is never written on a rotation member (older plugins ignore `"extraOwnStarts"` and `"alsoBackup"` cleanly).
- **Testing one start (`request.json`):** `test_trigger` accepts an optional integer `"triggerIndex"` (`0..7`, default `0`;
  omitted when `0`) to simulate a specific start on a multi-start dialogue. Sending `"triggerIndex" > 0` requires
  `"multi_trigger"` in `state.json` `supports`.

### What plugin 0.9.2 does (supports word `multi_trigger`)

- **Inclusive OR & fresh chance:** every start (`trigger` and each entry in `extraTriggers`, or `ownStart` and each entry in
  `extraOwnStarts`) maintains its own edge/timer/debounce state independently (e.g. an `interval` timer on start 1 does not
  affect an `enter_region` on start 0). Whichever start fires first evaluates the shared `when`, repeat/cooldown, cast presence,
  and rolls the dialogue's `chancePercent` fresh. If that start misses chance, another start firing later still rolls fresh.
- **Play once when multiple starts fire together:** if start A already has the dialogue playing, queued/waiting to play, or
  already triggered on this tick, start B does not start a second play. If an ordinary start (e.g. `interval` / `idle`) is
  waiting in the queue and a reaction start on the same dialogue fires, the waiting entry is promoted in place to a reaction
  (keeps one play, gets reaction timing).
- **Rotation members with `extraOwnStarts` / `alsoBackup`:**
  - Each `particular` start competes at the rotation's moment ahead of backups (as in 6l); each `own` start fires on its own
    event while still checking the rotation's `when` and counting toward the rotation's round (`used`) and group cooldown.
  - When `"alsoBackup": true`, the member also participates in the rotation's backup pool (subject to its own repeat, cooldown,
    `when`, and chance, and respecting `ifPickCannotPlay` from 6m).
  - Trigger-local `requireMissionsDone` / `requireQuestsDone` are checked only when that specific start fires (and again before
    the first line if that start queued the dialogue).
- **Backwards compatibility:** a file without `extraTriggers`, `extraOwnStarts`, `alsoBackup`, or `requireMissionsDone` /
  `requireQuestsDone` behaves identically to 0.9.1. Invalid extra entries (`manual`, `rotation`, unknown kind, or beyond the 8
  start cap) are skipped with a clear log note rather than failing the whole file.


## 6o. Public alpha 0.4.0: the name "Crimson Dialogue" (plugin and web tool, still `"contract": 2`)

**The user's decision (2026-12-11):** the mod is released on Nexus as **Crimson Dialogue**, an early alpha; the plugin
and the web tool are both labelled **0.4.0** (the internal numbers 0.1 to 0.9.x before this are history only). Logo and
emblem: `release\branding\` (`logo.png` and `emblem*.png` see-through, `banner.png` for the page).

### Names players see (change everywhere a player reads them)

| what | before | from 0.4.0 |
|---|---|---|
| the mod | CDBanter | Crimson Dialogue |
| the web tool | CDBanter Studio | Crimson Dialogue Studio |
| the plugin file (mod manager's `mods` folder, game's `bin64`) | `CDBanter.asi` | `CrimsonDialogue.asi` |
| the plugin's log (`bin64`) | `CDBanter.log` | `CrimsonDialogue.log` |
| the exchange folder (`bin64\...`) | `CDBanter\` | `CrimsonDialogue\` |
| in-game menu window title | Banter | Crimson Dialogue |
| the built-in packs (tier of read-only packs shipped with the mod) | the CDBanter pack(s) | the **Original Pack** ("Crimson Dialogue Original Pack") |
| mod manager folder for the built-in packs' voices | CDBanter Lines | Crimson Dialogue Lines |
| mod manager folder for the player's own lines' voices | CDBanter My Lines | Crimson Dialogue My Lines |
| version shown anywhere | 0.9.x / 0.8.x / "test build" | 0.4.0 (no word "test build") |

Text a player reads (web tool pages, tour, help, warnings, README for players, in-game menu, log lines meant for bug
reports) never names an internal version before 0.4.0 ("until plugin 0.9.1 is installed" becomes "until the Crimson
Dialogue plugin is updated"); what a plugin can do is still told by supports words, never by comparing versions.

### Kept as they are (internal, not branding)

JSON field names, ids, `"contract": 2`, supports words, the `cdb_` voice prefix of line keys and sound files, pack and
dialogue ids, Python module and file names, environment variables (`CDBANTER_SELFTEST_NOLIVE`), the repository folder.

### Moving an existing install (the user's own PC has the old names)

- **Plugin:** on start, if `bin64\CDBanter\` exists, copy every file and folder in it that `bin64\CrimsonDialogue\` does not
  have yet (per file: the playthrough memory files under `memory\`, `settings.json`, ...), then use only the new folder;
  the old folder is left as it is (the log says what was copied). The web tool may already have written
  `conversations.json` to the new folder, so the check is per file, never "the folder exists".
- **Web tool:** its exchange folder default becomes `bin64\CrimsonDialogue`; a saved setting that points at
  `...\bin64\CDBanter` is moved to `...\bin64\CrimsonDialogue`. Installing lines into the game: if the old mod manager
  folder ("CDBanter Lines" / "CDBanter My Lines") exists and the new one does not, rename it on disk (so no sound file is
  in two mods) and set its title in its `modinfo.json`; then tell the user once, in plain words, to tick the renamed mod
  in the mod manager and press Mount.
- **The mod manager's `mods` folder** keeps the old `CDBanter.asi` until it is replaced: installing 0.4.0 puts
  `CrimsonDialogue.asi` there and removes `CDBanter.asi` (two copies would both load).

## 6p. Web tool 0.4.0: lines only in the paid expansion "Charting the Unknown" (studio only, plugin unchanged)

The expansion's files sit in the game folder's `dlc\dlc_01\`, and Steam only downloads them for its owners: a player who
does not own it does not hear the expansion's voice lines (or see their subtitles). Nothing here changes
`conversations.json` or the plugin; the web tool only marks such lines, keeps them out of a search when asked, and swaps
them for custom lines of a pack that everyone hears.

### The one definition

- A game line needs the expansion when the line index says so: `studio.db`, table `lines`, column `dlc` = 1 (its voice
  file exists only in the expansion's folder, or its English subtitle only in the expansion's text table
  `sequencer.dlc_01`; `build_index.py`). Checked on the real game: no voice file exists in both base and expansion.
- The name of a line's key says nothing ("..._dlc_..." is in many base-game keys). Custom lines of packs never need it.
- One helper decides it everywhere: `linesdb.LinesDB.needs_expansion(voice, key, speaker=None)` (a step without its
  voice is looked up by its speaker), with `studio.App.needs_expansion` on top of it; without a line index nothing is
  marked. A game line from the studio (`/api/lines`, `/api/lines/<id>`, `/api/resolve`) carries it as `dlc`; the page
  only reads that. Everywhere the same words: the badge **Expansion**, explained as "Only in the Charting the Unknown
  expansion: players who don't own it won't hear this line." (`expansion.EXPLAIN`, `EXP_TIP` in `app.js`).

### Searching

- `GET /api/lines?...&baseGameOnly=1` (or `true`) leaves the expansion's lines out in the query itself
  (`lines.dlc = 0`), so `total`, `counts.game` and the pages count only what every player hears.
- The studio's own `data\settings.json` key `baseGameOnly` (default `false`): the page's "Base game only" switch in
  every line search (the Lines tab and every line picker), kept by the studio so it holds on every device that opens it.

### Where they are marked

- Search results and a line's details, a dialogue's line (also inside a branch), a rotation's single line: the badge.
- The dialogue and rotation lists: a mark with the count; the editor of each: one note with "Replace with new voice
  lines…". Adding such a line anywhere (the line picker, the Lines tab's Add, "Make it a dialogue of its own",
  "Add to a rotation…") shows one warning toast; nothing is refused.
- `POST /api/conversations/check` (and the warnings a saved dialogue comes back with): one warning per such line,
  `{"field": "<path of the line>", "expansion": true, "lineKey", "message"}`; the page shows it as the badge.
- `GET /api/packs`: each pack's `expansionUses` (how often its dialogues and rotations play such a line), and
  `"expansion": {"count", "swaps"}` for the packs you may change. The Packs tab says it per pack, warns when a pack is
  shared (Export as .zip), and opens the "Expansion lines" page from its notice.
- The release (`release\make_release.py`, `release\release_check.py --db <studio.db>`) stops when the Original Pack plays
  such a line, and also when the line index is missing (never passed unchecked).

### Uses and swaps (`studio\expansion.py`)

A **use** is one place a dialogue's step (any depth) or a rotation's single-line member plays such a line, in a pack you
may change (yours; the Original Pack's too with author mode). Its id is stable: `<pack>:<kind>:<item id>:<path>`, kind
`conversation` or `rotation`, path as the dialogue check names steps (`steps[2].branches[0].steps[1]`,
`steps[4].else.steps[0]`) or `members[<i>]`. The same line twice in one dialogue is two uses.

- `GET /api/expansion` -> `{uses, swaps, count, byPack, explain}`; `?summary=1` -> `{count, swaps, byPack}`.
  Each use: `{id, pack, packName, kind, itemId, itemName, path, position ("line 2 of way 1 in branch 3", "row 4"),
  speaker, voice, lineKey, text, lineId, lineLangs, durationMs, before: [{speaker, text}], after: [...], start (the
  item's start in a few words, or the rotation it takes turns in), voiceSpeaker, canSwap, why, takes}`. `before` /
  `after`: up to 2 lines before and after in the same list of lines (inside a branch, that way's own lines; branch
  blocks are passed over). `voiceSpeaker`: who says the new line (the step's speaker, or for "whoever you control" the
  character whose voice the game line is in); only Kliff, Oongka and Damiane (`canSwap`). `takes`: the takes made for
  this use (`forUse`, newest first). `byPack` counts every pack, also ones you may not change.
- `POST /api/voice/generate` also takes `previousText` / `nextText` (strings, at most 500 characters each, audio tags
  left out) when no `line` is given, sent like a line's own words around it and only to a model that follows on from
  them (as before); `contextName` (the dialogue they come from, for the take's note) and `forUse` (a use id, kept with
  the take). The review page sends the words of the lines just before and after.
- `POST /api/expansion/swap {use, take, text?, voice?, lineKey?}`: a new custom line in the use's pack from the take
  (the voice panel's own "make it a custom line": `voice_api.new_line_from_take`), said by `voiceSpeaker`, named with the
  game line's English words, its captions the game line's own subtitles in every language the index stores (none marked
  "translated automatically"), its words with their audio tags kept as its `voiceText`. Then that very step (or member)
  plays it: `speaker`, `lineKey`, `voice` and `durationMs` of a normal custom-line step with `soundFormat` 1; its wait,
  "Only if…", changes and every other field stay (a member keeps its priority and its own conditions). Saved through the
  normal store, so the game's file is written like any other edit (Settings' "save for the game" counts). Refused, with
  nothing made: a use whose place no longer plays that expansion line (409; `voice` / `lineKey` say what the page saw
  there), an item that is gone (404) or moved to another pack (409), a pack you may not change (403), no take (400), a
  speaker other than the three (400).
- `<data>\expansion-swaps.json`: a list of `{id ("sw_" + 10 hex), createdAt, pack, kind, itemId, itemName, path,
  speaker (the step's own, e.g. "controlled"), old: {voice, lineKey, text, durationMs}, newLine (the custom line's id),
  text (the words with their tags), takes: [take ids made for it]}`. The listing adds where it is now (`state`: `ok`,
  `moved`, `itemGone`, `lineGone`), both lines, `takeItems` (its takes and every take made for its new line) and `inUse`.
- `POST /api/expansion/swaps/<id>/take {take}`: that take becomes the new line's sound (`voice_api.use_take`: its
  length follows in every step, the game's file is written); the take joins the record and its words become `text`.
- `POST /api/expansion/swaps/<id>/undo`: the game line goes back where the new line is (its own place; when it was
  moved inside the same item, the one step that plays it), with that step's other fields kept and the original speaker;
  the new line is deleted when nothing else uses it; the record goes. Refused (409) when the item is gone, the new line
  was deleted, or the place cannot be told (the new line is at none or several places).
- `DELETE /api/expansion/swaps/<id>`: forget the record only (for a swap whose place or line is gone).

The browser tests' sandbox studio talks to a stand-in for ElevenLabs on 127.0.0.1 (`studio.py --elevenlabs-url`, which
takes nothing else), so no test reaches the real service.

## 6q. Crimson Dialogue 0.4.0 works with Steam build 27311695 (plugin only, still `"contract": 2`)

The game update of 2026-12-11 (Steam build 27311695) was built without the names of the game's own classes; the plugin
finds those classes through the game's code instead (`src\noname.inc`, `re\inv\port\FINDINGS-27311695.md`, "Port"). For
the web tool only this changes:

- `state.json` `gameBuild` is `"Steam build 27311695"` on that build (the program carries no game version text of its own).
  Every other field, request and file is as before; `supports` lists the same things as on 2.0.6.01 when every look-up
  succeeds.
- A companion's "with you" note (the in-game menu's Now list, the log's `situation:` lines) can name one new reason:
  `not summoned: its record in the character table names no owner (the game's second rule)`. It appears only while the
  game's own switch for that rule is on (new in this build; the plugin logs when it turns on or off).

## 6s. Crimson Dialogue 0.5.0: answering what people in the game say (still `"contract": 2`)

The game keeps every line it shows (an enemy's shout, an everyday remark, a scene's line) in its dialogue manager's list
while the subtitle stays, with who said it, the words and the recording's name. The plugin reads that list
(`src\heard.inc`; watched on the running game, Steam build 27471360). Reading it is seen in the game; the answers, the
lines of the one it answers and taking a line's place are checked offline only until the owner has seen them.

### The start `line_heard`

| field | meaning |
|---|---|
| `lines`: [line id] | the recording's name ends in `_<line id>` (any voice) |
| `lineKinds`: [beginning of line ids] | ... or in `_<beginning>_<number>`: `aidialogstringinfogroup_battleing` = shouts during a fight. Two words are told from the moment instead (plugin 0.5.1, `trigger:line_heard:story`; an older one never fits them): `*story` = a scene's line (cutscene, quest, talk, boss fight), `*story_fight` = one of those said while a fight goes on and no cutscene plays |
| `voices`: [voice] | who says it: the recording's name begins with the voice |
| `characters`: [`{"id", "name"}`] | ... or the speaker is this kind of character (the game's number, 1002232 = Righteous Inquisitor) |
| `maxDistance` | metres from the character being played, 1 to 200, default 25; a line whose speaker's place is not known counts |
| `stopLine` | true: cut off what was said and play this dialogue in its place |
| `label` | the web tool's words for all this, shown in the in-game menu |

What was said (`lines` or `lineKinds`) and who said it (`voices` or `characters`) must both fit; an empty side means any.
With nobody named, Kliff, Oongka and Damiane do not count, except for an exact line. With nothing named at all only shouts
and everyday remarks count, not a scene's lines; anything someone named says includes their lines in a scene. All names are compared in lower case. At most 500 lines, 100 kinds, 400
voices and 200 characters are read. The plugin's own lines never start anything.

- The answer starts when the voice has ended (told from the length of the words: the subtitle stays longer). It is not
  given any more 4 s after that; after a scene's line, whose talk is waited out first, 20 s. Time in which the game is
  paused does not count.
- One line gets one answer: the others that fit are "not said this time".
- A scene's line that comes while the answer to the one before still waits or is being said (by the same dialogue, or its
  rotation) is answered after it, in the order the lines were said (0.5.1; before, that line was lost). How often and how
  soon again the dialogue may play is checked once more then. A shout or everyday remark that falls into an answer is let go.
- The answer to a scene's line starts as soon as that line has left the screen (0.5.1; before, 1.5 s later, the settle of 6h).
- The plugin's own line is known as its own from before the game shows it until it has left the screen (0.5.1). Before, a look
  at the game in the few milliseconds until the playback knew of it took the line for a story line of the game and cut it off
  (3 of 31 lines in the owner's log of 2026-12-24).
- `stopLine` works on shouts and everyday remarks. The line has begun when the plugin sees it, so its very beginning can be
  heard. A dialogue that cannot start within 1 s leaves the line alone.
- Conditions, chance, "how often", priority and rotations count as for every start. In a rotation, `maxDistance` does not
  make a dialogue "particular" (6l): the rotation's counts.

### The speaker `heard`

A step with `"speaker": "heard"` is said by the one who said what the dialogue answers, with the voice file the step names:
a game line of any voice, or a custom line (`"voice": "cdb_heard"`). A pack's line may name who that is meant to be
(`"person": "Alustin"`, at most 60 characters): only the web tool uses it, for the name it shows and the voice it makes the
line with (`"heard:Alustin"` in `/api/voice` and wherever a request says who speaks). The plugin does not see it. The dialogue stops there (or skips the line, when it
has an `if`) when that one is gone, or was fighting and no longer is. Started by hand, it is the last one heard shortly
before. A scene's line has no speaker the plugin can use.

### `state.json`

`supports` lists `trigger:line_heard`, `trigger:line_heard:stop`, `trigger:line_heard:story` (0.5.1) and `speaker:heard`. `heard` holds the last 16 lines, newest
first: `{number, secondsAgo, character, remark (false = a scene's line), fighting, canAnswer, distance (null = not known),
file (lower case), name, text}`.

### Web tool

A dialogue keeps `remarks` (types, `triggers.json` options with their `stems`) instead of `lineKinds`;
`convs.heard_for_plugin` writes `lineKinds` and `label` for the game. Most named characters (161 of 242) have story lines
but none of the types of fight shouts, so a type and a person picked together can be a start that never goes off (the author's
Bastier, 2026-12-24). `POST /api/heard-fit` with `{"trigger"}` answers `{"types": {type: lines of it the voices picked have},
"never": why it can never go off, or ""}` (null and "" when a character without a voice is picked): the page dims the types
with 0 and shows "never"; `/api/conversations/check` gives the same as a warning with `"fit": true`. `GET /api/game` adds to every `heard` entry the game
line it is (`key`, `voice`, `voiceName`, `remarkType`). `POST /api/resolve` with `{"key", "any": true}` finds a line by its
id alone.

## 6t. Crimson Dialogue 0.5.0: only during these scenes of the game (still `"contract": 2`)

A **scene** is one script file of the game (`cd_seq_*.paseq`). It runs through parts: cutscene parts, and parts you play (a
fight, a walk, a talk). So a scene is a cutscene, a fight with its story around it, or both in a row: the one after Beatrice is
found is cutscene, fight, cutscene, then the walk out of the castle. `data\scenes.json` (made from the game's files by
`re\gen_scenes.py`; the plugin carries the names in `src\scene_data.h`) holds the 1,348 real ones out of the 54,830 names in
the game's scene table: 715 cutscenes, 228 cutscene and fight, 259 fights, 146 talks. Left out: names without a script
(passers-by, animals), shops, weather, music, close-ups, Visione memories (6g), and scenes in which nobody speaks, nobody
fights and no cutscene plays, and silent cutscenes that are only a loading screen, an effect or the moment the game turns you back. How this was found and what was seen on the running game: `re\inv\scene\FINDINGS.md`.

### Condition `duringScenes`: [scene key]

Supports word `when:duringScenes`. Holds while one of these scenes runs around the player, and for 30 seconds of play after it
is over (time in which the game stands still does not count). An empty list asks nothing; names that cannot be a scene's are
dropped, and a list of only such names never holds. At most 500 scenes.

- "Runs around the player": the game lists the scene as running, and it has the player (its cutscene plays, or it keeps the
  talking to itself) or the player is within 200 m of the box its people stand in. The game also lists scenes that wait in
  another corner of the same castle; those do not count.
- Where the player is not inside the scene's own large box, the two places cannot be compared (another field): being listed is
  enough, unless the scene was measured to be too far away less than 10 s ago.
- While a cutscene plays nothing starts, as always (6h). A dialogue for a scene that is only a cutscene comes right after it,
  which is what the 30 seconds are for.
- **Boss rematches** move the player into the story fight's own scene, so they count (`"rematch"` in `scenes.json`; 80 of
  them). To leave them out, add the condition that the boss is not beaten yet. Read from the game's files, not yet seen in the
  game.
- When the list or the names cannot be read (a game update), the condition never holds and the in-game menu says so. The way
  to a scene's name is looked for again once.

### `state.json`

`now.scenes`: the scenes that count now, `[{key, name, running, hasYou, meters, overSeconds}]` (`meters` null = cannot be
compared; `overSeconds` null = still running), or `null` when they cannot be read. `scenesSeen`: the last 40 scenes of this
session, newest first, `[{key, name, ms, running}]`, for "Just seen in your game" in the picker.

### Web tool

Catalogue type `scene` (search by name, quest or words said in it; `sceneKinds` = `cutscene,both,fight,talk`). A member's
`duringScenes` and its rotation's are merged like the other lists. Unknown scenes, and a fight start with a scene in which
nobody fights, give a warning.

## 6u. Crimson Dialogue 0.5.0: when a cutscene ends (still `"contract": 2`)

**Not yet seen in the game.** The 943 scenes with a cutscene have 1,366 of them; 264 scenes have several (`"cuts"` in `data\scenes.json`: for each, in
the order of the scene, `said` = which of the scene's lines are said in it, `afterFight` = a fight comes before it). A part of
a scene is a cutscene when it has `Timeline.set_cutScene(...)` with anything but false; parts that lead straight into each
other are one.

### Start `cutscene_ended`

`{"kind": "cutscene_ended", "cutscenes": ["cd_seq_quest_bloodcoronation_3350_dlc#2"]}`, supports word `trigger:cutscene_ended`.
`"<scene>#2"` is the scene's second cutscene; `"<scene>"` is the only one of a scene that has one, and any of them where it
has several. An empty list is any cutscene of these scenes. Impossible names are dropped, and a list of only such names never
starts anything. At most 500. Visione memories, shops and loading screens are no cutscenes here.

- **Over** = the game's cutscene handle has been gone for half a second (a change of shot does not count), or it went straight
  to another scene's. In a loading screen it counts once the player is back; away for more than a minute, it is forgotten.
- **Which one it was**, where a scene has several: the game does not say, so the lines heard during it do (`kCutLines` in
  `src\scene_data.h`). For a silent or skipped one it is the one after the last that ended; after a fight in the scene, the next
  one that follows a fight. Two silent ones in a row, or a save loaded in the middle of a scene, can be told wrong.
- It is a **reaction** (6h). It also plays in the part of the scene you walk through afterwards, sent as part of that scene.
- **It waits a minute of play** for a quiet moment, then it is dropped. Pauses, cutscenes, the game's own talk and loading
  screens do not count, and a loading screen does not drop it.

### `state.json`

`cutscenesSeen`: the last 40 cutscenes that ended in this session, newest first, `[{key, ms}]`.

### Web tool

Catalogue type `cutscene` (catalogue 7): one entry for each cutscene, with only its own lines. Silent ones of the camp and the
minigames are not listed, but keep their names. In a rotation "any cutscene", a member's own cutscene is "particular" (6l).
Scripts: `on_cutscene_end("... – 2nd cutscene")`.

## 6v. Web tool, 2026-12-23: a member that can never play, and the only thing someone says for a while (no plugin change)

### The warning on a member's row

A rotation's conditions and its member's must both hold. When they can never both be true, the member's row says "Can never
play here", names both sides and links to where the member's condition is (its row, or the dialogue). `convs.when_clash`
compares the rotation with the row's "Only when…", the rotation with the dialogue's own "Only if" (only when the row keeps it),
and those two with each other; for a backup also an `in_combat` start with "calm". It names only what is certain:

- the opposites of `convs.WHEN_OPPOSITES`, and finished against in progress (the game keeps one state per quest and mission);
  "not finished yet" goes with "in progress". An "is one of these" is ruled out only when every one of them is;
- two "one of these" that hold one at a time with nothing in common (who you play, the part of the day, the body temperature,
  the last memory), fighting and calm, an outlaw on your back and on the mount, clock windows that never meet, drawn areas whose
  surrounding boxes do not touch, and variables or play counts no value can meet;
- never two places, two kinds of weather or two scenes: these can be true at once.

The save report has them as `neverWarnings` `[{rotation, id, name, row, conversation, sides: [{who: "rotation" | "start" |
"row" | "dialogue" | "both", when}], why}]`, and `GET /api/conversations` too. `why` is set when the member was left out of the file.

### `quietOthers` on a member's row

A dialogue's or a line's row (not a whole pack's) may have `"quietOthers": true`: "While this can play, <who> says nothing else
from this rotation". The plugin gets nothing new: `convs.quiet_others` writes every other member of that rotation in which the
same person speaks so that it has something to say only while the marked one's conditions do **not** hold (`"if": {"not": …}` on
its one line, or a branch around all its lines, `ifNone` `"stop"`), and `MemberBlock` passes over a member with nothing to say.

- "Can play" = its conditions as written for the game, everyone who always speaks in it being there, and plays left when it is
  "once" or "up to N". Its chance, its wait between plays and its own branches do not count.
- Those speakers are written into the others' `present`, because a line with `if` no longer asks for its speaker.
- "Whoever you control" is a companion while you play as them (`playingAs` is added to the condition).
- Two marked members of the same person take turns with each other. Members at their own start in the rotation are quieted too.
- Other rotations, dialogues outside rotations and what the game itself makes them say are not touched.
- With `ifPickCannotPlay: "wait"` the rotation may still land on a quieted member, and then nothing plays that time.
- A plugin without the supports word `branching` gets the members as before.
- The save report's `quietNotes` `[{rotation, row, id, name, others, always, tooDeep}]` says whom it quiets; `always` = nothing
  can stop the marked one, so the others never play (a warning on the row).

### A copy of a dialogue

`POST /api/conversations/<id>/duplicate` (and the bulk "duplicate") copies the dialogue in its pack, named "… (copy)",
"… (copy 2)" and so on. In every rotation where the original has a row of its own, the copy gets a row right after it with the
same `when`, `ownWhen` and `quietOthers` (not in a rotation of a pack that cannot be changed). Two `quietOthers` rows of the
same person take turns, so a copy of "the only thing she says for a while" makes it two things. `…/copy` (into another
pack) still puts the copy in no rotation.

## 6w. Web tool, 2026-12-23: the sound program is added by the user; the Help window (no plugin change)

**vgmstream does not come with the Studio.** `studio/soundtool.py` looks for `vgmstream-cli.exe` in `tools\vgm`, up to two
folders below it, and in `tools`, and starts it once with `-V`: only an answer with its version counts (its exit code is 1 also
when all is well). The answer is kept until a name, size or time in that folder changes; one that did not start is tried again
after 10 seconds. The Studio never downloads it.

- `GET /api/sound-tool` -> `{ok, state, message, path, version, detail, folder, page, file, size}`; `state`: `ok`, `missing`,
  `arriving` (files changed less than 3 seconds ago), `packed`, `nodlls`, `wrong`, `blocked`, `failed`.
- `POST /api/sound-tool/open-folder` opens the folder in Windows' Explorer on the Studio's PC.
- An error that only the missing program causes has `"need": "soundTool"`; the page then opens the guide (`web/soundtool.js`).
- Sound already converted (`data\cache`), WAV files and the custom lines of packs do not need it.
- The release holds no program in the Studio: `make_release.py` and `release_check.py` stop at any .exe, .dll and the like.

**Help.** `web/guides.js` holds the guides and `NEWS`. A new version changes `NEWS.version` and its items
(`tests/test_guides.py` compares it with `studio.VERSION`); the setting `newsSeen` keeps which one was shown.

## 6x. Crimson Dialogue 0.6.0: lines during a cutscene (experimental, still `"contract": 2`)

**Seen in the game on 2026-12-25**: three thoughts of Kliff in the cutscene of "Unfamiliar Lands". While a cutscene plays the game shows only
lines that belong to it (record `+0x28` = the handle of the playing cutscene) with style 0 (subtitle), 2 (narration), 5 or 9
(`re\inv\FINDINGS.md`, section d, step 3). The plugin sends its lines that way, and without the mark of a scripted remark (record `+0x15F`
= 0): when a scene takes the screen the game stops every line but those with its handle and without that mark (image+0x641E20, reached
from the event handler image+0x4045C0). With the mark the first of the three was stopped 1.1 s in, at 3.0 s of the cutscene, where its
fade ends and the black bars come on. That this no longer happens is **not yet seen in the game**. When a line of the game is said in a cutscene was measured against the scene's file on 2026-12-25: 14 of 14 lines
within the second (`re\inv\cutedit\FINDINGS.md`).

### Start `in_cutscene`

`{"kind": "in_cutscene", "cutscenes": ["cd_seq_quest_bloodcoronation_3350_dlc#2"], "after": "bloodcoronation_3350_dlc_npc_01_00030", "seconds": 4.5}`,
supports word `trigger:in_cutscene`.

| field | meaning |
|---|---|
| `cutscenes` | as in `cutscene_ended` (6u), at most 500; an empty list never starts anything here |
| `after` | the moment is counted from the beginning of this line of the cutscene: a line id as in `line_heard` (the recording's name ends in `_<line id>`). Breaths and other sounds without words count too. `""` = from the beginning of the cutscene |
| `seconds` | so long after it, 0 to 600, in real time |

- It is said **at its moment**, over whatever the cutscene does: no quiet time, no gap between dialogues, no waiting for a line of
  the game to end. A moment that is missed by more than 2 s (a loading screen, another dialogue for the same moment) is gone.
- While it plays the plugin does not hold and is not cut off by that cutscene; everything else still waits. When the cutscene ends,
  the line being said ends by itself and the rest of the dialogue is dropped. It counts as played once its first line was said.
- Time while the game stands still (paused, a menu, the map) does not count, since the cutscene stands still too; a loading screen does.
  The first line's own `pauseBeforeMs` is added to the moment.
- `after` tells which cutscene it is. For `""` in a scene with several it is the one expected next (6u: after the last that ended; after a
  fight, the next that follows a fight).
- Everybody who speaks must be there; being in the cutscene is enough for a companion. The speaker `heard` is the one who said the `after` line.
- Conditions, chance, "how often", priority, rotations and several starts work as for every start. It is a start of its own kind in a rotation ("own").

### `"thought": true` on a line's step

Said as a thought (inner dialogue): in a cutscene with the game's narration style (2), and the plugin asks for no mouth movement, there and
outside a cutscene. Supports word `line:thought`. Older plugins say the line aloud.

### `state.json`

`now.cutscene`: `null`, or `{key, sure, seconds}`: the cutscene playing now, whether something said in it proved which it is, and how long it runs.

## 6y. Web tool, 2026-12-25: changing the game's cutscenes (experimental, no plugin change)

**Not yet seen in the game.** The files are whole and read back as they should; whether the game plays every change as meant is not known.
Code: `sceneio.py` (reads and writes the scene files; 3,094 of 3,094 written again without a change are the same byte for byte),
`cutedit.py` (the changes), `cutscenes.py` (the list, the mod, the API).

Only the **list of changes** is kept, never a game file, and it belongs to a **pack** like lines and dialogues do: `"cutscenes"` in its `pack.json`,
`[{"id": "<scene>#<nth>", "on", "changes", "saved"}]`. Several packs can change the same cutscene; what counts are those that are on, in packs that are on, in the
order of the packs. A pack that is off changes nothing, a read-only pack is shown and not edited, and a shared pack carries its changes along (`"on"` and
`"changes"` only) with the animations of its maker they use (`"animations"` and `motions\<file>` in the .zip). `<data>\cutscenes.json` only holds the `"basis"`:
which files of the game each scene was last installed on. (Before 2026-12-25 it held the changes; they move into "My lines" the first time.) After an
update of the game the same list is applied to the new files. Something is found again by its number and, when the game renumbered it, by what
it is and when it comes. All times are seconds of the ORIGINAL cutscene from the start of its part ("SCENE_1", "PLAY_2"…).

| change | meaning |
|---|---|
| `{"op": "cut", "part", "from", "to"}` | not shown (the game's own way of skipping) |
| `{"op": "hold", "part", "at", "seconds"}` | more time at this moment, at most 120 s. People repeat their last movement at normal speed; nothing is ever slowed down |
| `{"op": "shot", "shot", "start"?, "lens"?, "picture"?}` | when a shot begins, how close it is, or another shot's picture |
| `{"op": "face", "who", "part", "from", "to", "emotion", "strength"}` | a face |
| `{"op": "move", "who", "part", "from", "to", "file", "offset", "speed", "loop", "turn", "ahead", "side"}` | another movement of the body, begun where the person stands at that moment; `file` = an animation of the game without `.paa`, or `own/<id>` (6z). `turn` in degrees to their left, `ahead` and `side` (to their left) in metres, speed 0.1 to 4 |
| `{"op": "place", "who", "part", "from", "to", "ahead"?, "side"?, "up"?, "turn"?}` | somebody stands elsewhere for that time: metres ahead, to their left and up, degrees to their left, all seen from where they stand at `from`. Their own ways and movements go along |
| `{"op": "show", "who", "part", "from", "to", "opacity", "fade"?}` | how much of somebody is to be seen, 0 to 1, going there and back in `fade` seconds |
| `{"op": "camera", "part", "from", "to", "view", "end"?}` | a shot of its own. A view is `{"p": [x, y, z], "r": [up and down, round, tilted], "fov", "focus"?}` in the game's axes, degrees and metres; with `end` the camera glides there |
| `{"op": "line", "line", "off": true}` or `"move": seconds` | a line of the game left out or said earlier or later |
| `{"op": "next", "part", "to"}` | which part follows. Can leave a quest stuck |

At most 200 changes. The result goes to the mod folder "Crimson Dialogue Cutscenes" (`mod.json`, `files\sequencer\…`), never while the game runs;
it has to be ticked in the mod manager once, and mounted after every install.

What a movement needs in the files: the clip in the `.paseq`, the same event in the `.paseqc` (its number is its place in `_timelineEventList`, so all
after a removed one are renumbered), the number of the next animation in each clip (`_preloadAnimationNodeId`), and a place for the person, because an
animation counts from where it began (`stagepose.py`).

API: `GET /api/cutscenes` (every changed one of every pack with its state: `off`, `packOff`, `waiting`, `installed`, `changed` = the game was updated, `broken` = does
not fit any more; such a scene is left as the game has it), `GET /api/cutscenes/scene?id=<scene>#<nth>&pack=` (the cutscene, the changes of that pack, or of the first of
yours that has some, and `others`: what other packs do to it), `PUT` the same with `{"pack", "changes"?, "on"?, "strict"?}` (`strict`: refused when it does not work
together with the packs that are on), `DELETE ?id=&pack=`, `POST /move {id, from, to}` (into another pack, after what is there), `POST /check`, `POST /install` (409 while the game runs).

The cutscene in that answer also has `"chain"`: every part of its scene in order, `{"name", "cutscene", "length", "until", "first"}`. `cutscene` counts the scene's
cutscenes from 1, 0 is a stretch where the player plays; `until` is the game's own word for what ends such a stretch (empty: only its time); `first` are the first words said in it.

**The switch.** `settings.json` has `"cutscenes"` (true unless somebody switched it off in Settings, Cutscenes). Off: the tab is hidden; starts `in_cutscene` are not written into
the game's file (a dialogue with no other start is left out of it, and the report of the save says so); every change counts as `off`, so the next install takes
the changed cutscenes out of the mod folder; `POST /play` is refused. Nothing is deleted from a pack: on again brings all of it back. `GET /api/cutscenes` says `"on"`
and `"inMods"`, how many files of changed cutscenes are in the mod folder. `PUT /api/settings` with a new value saves the game's file at once and returns `"publish"`.
In the game the menu row "Start during a cutscene (experimental)" switches the lines off without the Studio.
The Original Pack of a release never has changes to cutscenes (`release\make_release.py` takes them out).

## 6z. Web tool, 2026-12-25: the 3D stage and movements (experimental, no plugin change)

A 3D picture of a cutscene above its time line: who stands where and moves how, with their faces, clothes and what they hold, and the streets, rooms,
trees and ground around them, seen through the game's cameras or freely. It is made on the user's PC from their own game files, and **nothing of the game is
shipped with the Studio**. Left out on purpose: cloth that swings, the game's light and effects, grass, and whatever is further away than 60 m.

| module | does |
|---|---|
| `stagefiles.py` | finds files in the game's archives (list in `<data>\cache`, made again after an update), what a character wears, materials and their colours, small pictures, the search for movements |
| `stageio.py` | reads skeletons (`.pab`), proportions (`.pabc`), animations (`.paa`), bodies (`.pac`) and the spaces in which a garment hides what is under it |
| `stagebody.py` | makes the packs of people (in full, or simpler for a crowd), things and places |
| `stageworld.py` | what stands around a place of the world: levels, prefabs, shapes at the detail their distance needs, trees, the ground (its own list `stage-world.db`) |
| `stagepack.py` | how a pack is written, and the second program that makes the big ones |
| `stage.py` | a cutscene as people, things, cameras; keeps the packs; the API |
| `stagepose.py`, `stagemath.py` | where somebody stands while an animation plays; turns |
| `motionfiles.py` | reads `.bvh`, `.glb`/`.gltf` (one file), binary `.fbx` |
| `stagefit.py` | which bone is which, the fit to a body of the game, writing `.paa` and `.paa_metabin` |
| `stageown.py` | the user's animations: `<data>\stage\animations.json` and the files as given |
| `web/stage.js`, `web/vendor/three.module.min.js` | the picture (three.js r160, MIT) and the list of movements |
| `web/cuttools.js` | the tools at the marker: a face, another place (dragged on the picture), seen or not, a camera view of one's own; each is tried on the picture before it is kept |

Who is to be seen (`"shown"` of a person: keys from 0 to 1, `[]` = always) comes from the curve INSIDE the game's `GameCharacterActorOpacityEventData` events; the
event's own `_opacity` only repeats its first key. Things are switched by `_isEnabled`. A shot whose camera has a `_fovDegree` curve carries it as `"zoom"`.
People are called what the game calls them (`charnames.json`, made by `re/gen_charnames.py`).

What is worn over what follows the game's own rule: every garment (`.pac`) has the spaces it hides things in, its prefab says what kind of garment it is
(`_shrinkTag`), and `partshrinkdesc.xml` which kinds hide which. What still sticks out there is pushed in by at most 3 cm. The 14 people nearest to a camera
are made in full, all others in the scene simpler. People stand on the real floor except while the scene's `_attachTerrain` is off (`"floor"` of a person).

A camera (or a thing) can go along with somebody: with one of their bones, or with the person as a whole, along with the way they walk. What it is fastened to
can also be an object nobody sees; those are in `"carriers"` of a part.

The big packs are made by `python stagepack.py <what> <key> <game> <cache>`, a program of its own with low priority, at most four at once, so that the Studio
goes on answering; when it cannot run, the server makes them itself. They are kept in `<data>\cache` (about 1 GB at most, the longest unused go first). The
lists of the game's files are made by one program at a time (`stagefiles.one_at_a_time`).

An own animation is fitted when it is used, to the body of whoever uses it: the limbs point where they point in the file, the way walked follows the length
of the legs, the feet are put on the ground, fingers the file does not have stay relaxed. In the mod it is
`character/motion/<body>/02_mission/cdb_own_<id>.paa` with its `.paa_metabin` under `actionchart/bin__/animmeta/`. Limits: 120 MB and 40 animations a file, 180 s an
animation, 500 animations.

API: `GET /api/stage/scene?id=&plain=1` (`plain` = as the game has it), `POST /api/stage/scene {id, changes}` (tried out, nothing is kept), `GET /world?id=` (what stands around it), `/person?key=&crowd=1`,
`/thing?file=`, `/clip?file=` (binary packs, described in `stagepack.py`), `GET /motions?q=&key=&like=&start=` (40 at a time), `GET /own`, `POST /own/file?name=` (the file as the body),
`DELETE /own?id=` (409 while a cutscene uses it).

The Studio's server lets 128 connections wait (Python's usual 5 made Windows refuse some of the page's files when it was busy).

## 6za. Crimson Dialogue 0.6.0 and web tool, 2026-12-25: a cutscene played in the running game as a test (experimental, still `"contract": 2`)

**Not yet seen in the game.** The game itself starts the cutscene, the way it starts a memory: for one request the plugin lends the use of one memory item the
name of another scene (`src/play.inc`; how it was found: `re\inv\playscene\FINDINGS.md`). The player needs to be in the world, with no cutscene playing.

**Nothing of it is saved.** From the moment it is asked for until a save is loaded:

- the game refuses to save, by its own rule (its "a save is being written" mark is set for that one request), whoever asks: the player, a quest, the clock;
- the plugin keeps no memory of what is said or happens; its own dialogues that start in or after that scene's cutscenes count as not played yet;
- a line at the top of the game's window says that nothing is saved (not while the cutscene plays).

Loading any save ends it: the lent records and the plugin's memory are as before. What loading a save does not take back: an achievement earned meanwhile. A save
that was asked for just before the test is still written, with what was true then. If the game does not begin the scene within 30 s of play, all is put back at once.

| request | fields | supports word |
|---|---|---|
| `play_cutscene` | `cutscene`: as in `cutscene_ended` (6u), `cd_seq_…` or `cd_seq_…#3`; `part`: the part of the scene to begin at (`"SCENE_5"`), `""` = the scene's beginning; `where`: `"own"` = its own place, `"here"` = where the player stands unless its place is within 16 m | `play_cutscene` |
| `end_cutscene_test` | none; lets the game save again without a load, for when its end was not noticed | `play_cutscene` |

`state.json`, `cutsceneTest`: `null` = not possible in this version of the game, otherwise `{phase, key, part, startedMs, savesHeldBack, note}`; `phase`: `off`,
`asked` (the game has not begun it yet), `playing`, `over` (waiting for a save to be loaded), `loading`; `note` = what happened last, in words.

**Web tool.** `POST /api/cutscenes/play {id, part?, here?}` works out the part a "#n" begins at, copies the saves
(`%LOCALAPPDATA%\Pearl Abyss\CD\save`, only read) to `<data>\saves-before-tests\<date-time>` unless the newest copy is the same (`savecopy.py`, the newest five are
kept), and sends the request; `{request, saves: {folder, files, fresh} | null}`. When the saves cannot be copied nothing is started. `POST /api/cutscenes/play/end`.
`canPlay: true` in `GET /api/cutscenes` tells the page that this Studio knows them. The page's part is `web/cutgame.js`.

The game plays the scene as it was when the game was started: changes to it and custom lines have to be installed and mounted before.
