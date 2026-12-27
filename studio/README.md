# Crimson Dialogue Studio 0.5.0

The web tool of **Crimson Dialogue** (an early alpha, released on Nexus; called "CDBanter" before 0.4.0). A small web app
that runs on your own PC. With it you can:

- browse and search every voiced line in Crimson Desert (who says it, what it says, what kind of line it is) and listen to it;
- write **dialogues** (speaker + line + pause, step by step; a dialogue can also be just one line), with **lines that play
  only if** something holds, **branches** that split a dialogue into ways side by side (one when Oongka is with you, one when
  Damiane is, "Otherwise"…), and **variables** that count and remember (the third time a dialogue plays, Kliff is annoyed);
- decide **when each dialogue starts by itself** in the game (entering a place, the weather turning, night beginning, the
  body temperature changing, a fight ending, a boss just beaten, a Visione memory just watched, a quiet spell, learning
  something, petting an animal…), **only if** what (who
  is with you, where you are in the story, which bosses are beaten, which side quests are done, the time of day on the
  game's clock, the weather, the body temperature, what you know, flags…),
  **how likely** and **how often** (once per playthrough, a few times, every time, with a pause between);
- let many dialogues **take turns in a rotation** under one shared rule, so they do not pile up: a rotation can hold
  dialogues, single lines and whole packs, in any mix; a dialogue made for a particular moment (one Visione memory of a
  rotation for "any memory") plays first at that moment, and the others are the backup;
- **draw areas on the game's map** (circle, rectangle, triangle, any shape with corners, freehand lasso) and use them as
  "entering / leaving this area" or "only inside / not inside this area"; each area is in a pack, like everything else;
- add **custom lines** (sound files you upload) for Kliff, Damiane or Oongka, with captions (translated by a service you
  pick), and use them like the game's own lines; they are found in the same search as the game lines, marked "Custom";
- **make the voices of custom lines with ElevenLabs**, on your own ElevenLabs account: a voice per character, a panel like
  ElevenLabs' own text to speech page (model, Speed, Stability, Similarity, Style exaggeration, Speaker boost, audio tags),
  takes to listen to and pick from, and "Make the missing voices" for a whole dialogue or pack (see "Voices
  (ElevenLabs)");
- keep everything in **packs**: switch a whole pack on or off, share a pack as one .zip file and add packs others made
  (the Packs tab; see "Packs and the line library");
- see what the plugin sees in the game right now, what it is waiting to play, what it remembers per playthrough, and change
  its settings;
- do all of the above from Python scripts or the command line as well, for writing many dialogues at once.

Only this computer can open it (it listens on 127.0.0.1), and other websites open in your browser cannot use it. No
internet is used while it runs, except when you press **Translate** on the Packs tab (then only the caption text goes to
the translation service you picked) and when you use **Voices (ElevenLabs)** (then only the words to speak, the voice and
its settings go to ElevenLabs).

## How it fits together

- A **line** is one sentence one character says: a **game line** (one of the game's own voice lines) or a **custom line**
  (a sound file uploaded into a pack). A line never plays on its own.
- A **dialogue** is one or more lines in order, plus when it plays (start, conditions, chance, how often). A single line
  that should play by itself (say, only at night) is a dialogue with one line.
- A **rotation** is one shared rule under which several things (dialogues, single lines, whole packs) take turns, so
  they do not pile up.
- A **pack** is where things are saved: custom lines, dialogues, rotations and drawn areas, each in exactly one pack
  (shown as **Saved in**). It is switched on or off as a whole and shared as one file. The packs that come with the mod
  are the **Original Pack** ("Crimson Dialogue Original Pack", a separate download; changed only in author mode); the rest
  are **Yours**. Game lines are not saved in packs: they
  are already in the game, and a dialogue or rotation of any pack can use them.
- A rotation is saved in a pack like everything else, and it can also play a **whole pack**, even the one it is saved in.
  Then it plays that pack's dialogues and custom lines, never the rotations saved in it, so a rotation never ends
  up inside itself.

So a line plays in one of three ways: **add it to a dialogue** (with other lines), **make it a dialogue of its own** (a
dialogue with just that line, then pick when it plays), or **add it to a rotation** (alone, or with its whole pack).
Every custom line on the Packs tab, and the picked line on the Lines tab, says where it is used ("Used in 2
dialogues and 1 rotation") or "Not used yet", with these three buttons. The Packs tab shows the same in a short
"How it fits together" panel (fold it once you know it).

## Start

Double-click **`start.bat`**. It opens <http://127.0.0.1:8765/> in your browser. Close the black window to stop the studio.
The first time, it builds the line list from the game files (about a minute) and the game catalogue (a few seconds) first.

Same thing from a terminal: `C:\Python312\python.exe studio.py` (`--no-browser`, `--port 9000`, `--data <folder>`, `--db <file>`,
`--catalog <file>` are optional).

Keys: `/` search · `↑` `↓` move · `Enter` listen · `Shift+Enter` or `A` add to the dialogue · `Alt+1` to `Alt+6` switch tabs
(Lines, Dialogues, Rotations, Map, Packs, Settings) · `Alt+G` game panel.

The first time the page opens, a **guided tour** walks through it in the order of the model: lines (game and custom),
dialogues, rotations, packs, voices, drawn areas on the map, the game panel and the menu in the game (about two minutes;
"Skip the tour" ends it). It says what each part is for and no more.

**Help** at the top (also Settings → Studio → "Help and guides") has everything else:

- **How do I…?**: short guides of three to five steps, each about one job. Decide when a dialogue plays (what a start does and
  what a condition does), play something right after a cutscene, only in one scene or one fight (what a scene is), answer
  what someone says, let dialogues take turns (what a rotation decides and what stays with the dialogue, the warning on a
  row, keeping the others quiet), give a line a voice (a file, ElevenLabs, a copy of a game voice, other languages), get it
  into the game, talk while carrying an outlaw, and listen to the game's own lines. A guide points at the real parts of the
  page; where a job starts with a new dialogue, its last step has **Make this dialogue now**, which makes one with the
  start already picked. Under a start that has a guide of its own, **Show me how** opens it.
- **New here?**: the guided tour again.
- **New in** this version: what was added, each with its guide. After an update this opens by itself, once.

That the tour and the news were seen is kept in the studio's own `data\settings.json`, not only in the browser. Small **?**
marks next to words (line, pack, rotation, start, "Only if…", drawn area, story window, flag, playthrough) explain them on
the spot. When a part the tour points at is taller than the window, the tour shows its top with the card under it, so the
card never covers what it explains.

**The sound program.** The game keeps its voices in a form a browser cannot play; the free program **vgmstream** turns them
into sound. It does not come with the studio. Add it once: open its
[download page](https://github.com/vgmstream/vgmstream/releases/tag/r2168), get `vgmstream-win64.zip` (4.6 MB) and unzip
everything in it into `tools\vgm`. The first-start page shows this while it reads the game's files (**Not now** skips it), and
so do Settings → Listening and every place that needs the program. The page starts the program to see whether it really works,
turns green by itself, and says what is wrong when only the .exe was copied, the zip was not unpacked, or it is the download
for another system. Files in a folder inside `tools\vgm` are found too. Without it you cannot listen to the game's own lines,
add MP3, OGG, FLAC or M4A files, use ElevenLabs voices that arrive as MP3, or copy a game voice; everything else works, also
playing the custom lines of packs.

When something inside the page fails (a button or a list that would otherwise silently do nothing), a red message says
what failed. Refreshing the page clears it; the message is what to report.

**The Original Pack.** Crimson Dialogue is made around its **Original Pack** ("Crimson Dialogue Original Pack"), the only
content pack that is supported and kept up to date. It is a separate download: the mod's Nexus page, under Files. Unpack it
into the folder `packs` next to the studio's program folder (Settings → Crimson Dialogue Original Pack names another). While
it is not there, the page says so on top of every page (until **Not now**, remembered in that browser), in the Packs list
and on the tour's first step.

**Coming from CDBanter.** The plugin and its exchange folder in the game's `bin64` are called `CrimsonDialogue.asi` and
`CrimsonDialogue\` now (they were `CDBanter.asi` and `CDBanter\`). A setting that named the old exchange folder is moved to
the new one by itself. The mod manager's two folders are "Crimson Dialogue Lines" and "Crimson Dialogue My Lines" (they were
"CDBanter Lines" and "CDBanter My Lines"): the next **Install into the game** renames them on disk and says, once, to tick
them in the mod manager and press Mount.

What a script (or another window) changes while the page is open shows within about 4 seconds, with the message "The
dialogues were changed outside this page". The dialogue or rotation open in the editor keeps
what is being changed in it, and its open parts stay open.

## Lines tab

Search the game lines and the custom lines of the packs together. **Source** at the top of the filters shows **All**, only
**Game** lines, only the custom lines of the **Original** Pack, or only **Yours**. A custom line is marked with a quiet
**Custom**, the name of its pack and where it is used ("used in 1 dialogue", or "not used yet"); a game line that is
used says so too. The round play button plays any line; **Add** puts it into the dialogue named under "Add to" (only
dialogues you can change are offered). The panel on the right shows everything about the picked line, where it is
used (with links), and the three ways to make it play: **Add to dialogue**, **Add to a rotation…** and **Make it a
dialogue of its own**; for a game line the languages it is spoken in and its subtitles, for a custom line its captions, its
pack and "Open its pack". The same search, filters and play buttons are the line picker of the dialogue editor ("Add
a line") and of rotations ("A line"): there is one way to add a line, whoever made it.

**Writing a line where you are adding one.** When a search finds nothing, the list offers **Write a new line: “…”** with
the words you typed (Enter does the same in a line picker); **Write a new line** in the search bar is there when lines
are found too. It opens the **Write a line** window with the words filled in, said by the speaker picked in the filters
(else as "Write a line" picks one), in the pack of the dialogue or rotation you are adding to. When it is written, the
line goes exactly where you were adding: at that place in the dialogue (also inside a branch, or instead of the line
you were changing), as a new member of the rotation, or (on the Lines tab) into the dialogue named under "Add to".

**Changing a custom line's words where it is shown.** The pencil next to a custom line's words, in a dialogue's lines
(also inside branches), on a rotation's rows and in the Lines tab's panel, turns them into a field: **Enter** or
clicking elsewhere saves, **Esc** puts them back. It does exactly what the caption box on the Packs tab does: the caption
in the line's own language is changed, the captions in other languages stay as they are (**Translate** fills the ones
marked "translated automatically" again), audio tags go to its voice only, and its voice stays as it is. Game lines and
the lines of the Original Pack cannot be changed.

## Words used here

- **Trigger**: what starts a dialogue by itself ("when does it start").
- **Condition**: something that must be true at that moment ("only if").
- **Playthrough**: one run of the story. All your saves of the same run belong to one playthrough. The plugin keeps a small
  memory per playthrough (what already played, the flags) in its own folder next to the game, never in your saves.
- **Flag**: a name you make up, switched on or off. A dialogue can switch flags when it has finished, other dialogues
  can require them, and you can flip them by hand in the game panel. Letters, digits, `_` `-` `.`, up to 40 characters.
- **Line**, **game line**, **custom line**, **dialogue**, **rotation**, **pack**: see "How it fits together"
  above. These are the only words the page uses for them ("record" and "upload" are things you do, not names of a line).
- **Line library**: every line you can use, of three kinds, found in one search: **Game** (the game lines), **Original**
  (the custom lines of the Crimson Dialogue Original Pack) and **Yours** (custom lines you added). Custom lines are marked "Custom".
- **Pack**: where custom lines, dialogues, drawn areas and rotations that belong together are saved ("Road
  chatter", "Story"…). Switch a whole pack on or off, or share it as one .zip file. Every custom line, dialogue, area
  and rotation is saved in exactly one pack (its **Saved in**); **My lines** is where new things go unless you pick another pack. The packs of the Original
  Pack can be used but not changed ("make my own copy" gives you a copy to change).
- **Author mode** (Settings): for the person who makes the Crimson Dialogue Original Pack. With it on, its packs can be
  changed. Off by default.
- **Now and then, anywhere**: the way to make something play by itself with no special occasion. After it played, it waits a
  random time between "Wait at least" and "Wait at most" (minutes of play), then plays again, wherever the player is.
- **Rotation**: dialogues, single lines and whole packs that take turns under one shared rule. Each time the rotation's
  moment comes (for example every 8 to 15 minutes), **one** of them plays. Without it, twenty dialogues that each play
  "every 10 to 20 minutes" give one every minute. **A dialogue's own start decides its part**:
  - **a backup** - its start is "only by hand", or the same as the rotation's (naming nothing the rotation's does not), or
    the same kind of timing ("now and then", "after a long silence", "again and again during a fight": the rotation's
    numbers count): it plays when the rotation's moment comes and the rotation picks it;
  - **first at its particular moment** - the same kind of start, but narrower: one memory where the rotation says any,
    "watched to the end" where the rotation says any, one place, one quest, someone in particular, another spot on the
    map…: it plays at its own start, ahead of the rotation, and for that moment the rotation's backups do not play;
  - **at its own moment** - another kind of start (a companion joining in a "now and then" rotation): it plays at its own
    start; the rotation only adds its conditions and its on/off switch.
  Its own chance and "how often" (once, up to N times, its wait) always count. Its **priority** counts too: the backups go by rounds (each one that can play gets a turn before any gets a second); in each round the
  highest-priority one that can play goes first, and once it has had its turn the others take theirs before it comes again;
  of several dialogues made for the same moment, the highest priority plays. What it does when it has played (flags) still
  happens, and everyone who speaks in it must be there. Something can be in several rotations; one that plays at its own
  start does so through the first of them only and is a backup in the others (the save report and the rotation's page say
  so). With an older Crimson Dialogue plugin in the game, dialogues in rotations still go by the rotation only (the
  game panel says so) until the plugin is updated.
- **Drawn area**: a place you mark on the Map tab yourself, saved with a name and usable in any number of dialogues and
  rotations.
- **The game's clock**: the time of day in the game, not on your computer. It runs much faster than real time (about 105
  minutes of play for a whole day; the night, 21:00 to 03:00, passes twice as fast). Some places have a fixed time of day.
- **Parts of the day**: dawn 04:00 to 07:00, day 07:00 to 18:00, dusk 18:00 to 21:00, night 21:00 to 04:00 on the game's
  clock (the night is the game's own; the rest is Crimson Dialogue's split).
- **Weather**: a set of kinds that can hold at once: Rain, Snow, Wind, Fog, Clouds, Dry, Storm. **Dry** means no rain or
  snow is falling (the game calls it Sunny, also at night and under clouds, fog or wind). A kind counts once it has held
  for 5 seconds and is over once it has been gone for 5 seconds.
- **Body temperature**: how cold or hot the character you are playing is, in the game's 7 stages: frozen solid, freezing,
  cold, normal, hot, overheating, on fire. The place, the time of day and the weather set where it is heading; warm or
  chill clothes, food and potions slow it down or stop it, and the game already counts them. Cold and hot make stamina
  drain faster; freezing, overheating, frozen solid and on fire also hurt. An ice attack can freeze the character even in a
  warm place. A stage counts once it has held for 5 seconds; arriving in the world or switching to another character
  starts nothing (what is so already is not news).
- **Visione memory**: a scene from the past the game plays when you use a Visione chip (or a memory from the Visione's own
  list): 412 of them, named as in the game's book of Memory Fragments ("Sinkhole", "The Missing Cow", "Archive Entry #1";
  the "Hidden Space" ones in the Abyss have no entry there). While one plays the plugin holds as in a cutscene: nothing
  starts by itself, a dialogue in progress is cut off. It can tell which memory plays and whether it was watched to the end
  or skipped (its own judgement: a line cut off as it ended, under half of the memory's lines said, or under 3 seconds =
  skipped). The game does not keep which memories you watched in a playthrough, so there is no condition for that; "The
  player knows these entries" with a memory's knowledge entry means you have found it. It does remember the **last memory watched** since the game was started or a save was loaded: the condition
  "The Visione memory just watched is".
- **Boss**: one of the 89 entries of the game's Bosses book (and Skevald and Black Fang). The game keeps no list of beaten
  bosses: it marks a defeat by finishing one **step** of the boss's quest ("Defeat Saigord the Staglord"), and the web tool
  checks that step (`..\re\inv\boss\FINDINGS.md`). A few bosses are fought twice (Myurdin, Ludvig, Lucian Bastier, Kutum,
  Myurdin the Avatar of Umbra): pick the first or the later fight. The Lunar Reapers count once all three are beaten, or
  pick one of them. Six are less certain and say why in a small badge ("counts when the whole mission ends": the game marks
  no step for the fight itself; "its camp can be retaken": a camp the enemy took back, whose fight can come again). Three
  (Tervis, the Clockwork Mantis, Kharzek) have no record in the game at all: they are listed greyed out and cannot be
  picked. Read from the game's data; not yet watched in the game.
- **Mission and step**: a quest is made of missions, and most missions of steps ("Defeat Saigord the Staglord" is step 1 of
  the mission "King of the Fallen Kingdom"). A step is a mission of its own to the game. What the quest log shows is often
  one of these **parts of a quest**: "The Frostwarden" is the one mission of the quest "Lantern-lit Frost". So every quest
  picker also lists the parts of quests once you type, after the quests, each with its steps right under it in the game's
  order; a part picked shows in the same field and is kept as a mission condition (`missionsDone`, `missionsNotDone`,
  `missionsActive`, the start's `missions`), as before.
- **Game catalogue**: the list of quests (with their kind: main story, side quest, faction, bounty, challenge, minigame…,
  and a one-line description), missions with their steps, knowledge entries, places, Visione memories and bosses with their
  English names, so you pick "Dawn" instead of typing 1000597, and what each is about: a quest's description and its
  missions with their steps, a mission's "what to do" text, a knowledge entry's own text from the game's book, what is
  said in each Visione memory (who says what, in order). A Visione memory's key is the game's own scene name
  (`cd_seq_memory_sinkhole_0001`), not a number; a scene's too (`..\data\scenes.json`, made by `..\re\gen_scenes.py`).
- **The pickers**: every list of quests, missions, knowledge, places, memories and bosses loads more as you
  scroll down it (or press the down arrow past its end), with the count on top ("1,226 quests · 60 shown, scroll for
  more"), so you can browse instead of remembering names. Each row carries a short hint (a quest's description, a
  mission's "what to do", a knowledge entry's text, a memory's first two lines). Beside the open list (below it when the
  field is narrow) a panel shows what the entry under the mouse or the arrow keys is about; for a place, the small map
  next to the picker does that. A picked entry has **About** (**What's said** for a memory) to open the same under the
  field. A pick made with the mouse closes the list; click in the
  field, type, or press the down arrow to open it again. A pick with Enter keeps it open for the next one.
- **Bridge folder**: the folder where the studio and the plugin leave files for each other (`<game>\bin64\CrimsonDialogue\`).

## Writing a dialogue in the page

Dialogues tab. On the left, the list: filter by name or what is said, by pack, by trigger, by who speaks, on/off. Each
dialogue shows its pack; **Group by pack** sorts the list under one heading per pack. **New** makes the dialogue in
the pack the list is filtered to (or in "My lines"); the list says where new ones go. Tick several to switch them on or
off, move them to another pack, duplicate or delete them at once.

On the right, for the open dialogue, top to bottom:

1. **Name, Switched on, Saved in** (the pack, chosen from your packs, or "New pack…"; the link button opens the pack on the Packs
   tab), **Duplicate this dialogue**, and one grey sentence that says the whole rule in words, so you can check it at a
   glance. The copy has the same lines, start, conditions and "how often". If the original has its own row in a rotation,
   the copy gets a row right after it with the same settings ("Only when…", "says nothing else…"). It opens with its name
   ready to type over and a note that can take its lines out, so you can write others under the same conditions. A custom
   line that is also said elsewhere is still one line: when you change its words, the field says where else they change
   and offers **Write a new line here instead**.
2. **Lines**: "Add a line" opens the line picker (game lines and custom lines together); click a line to change it.
   **Write a line** (at the top and at the bottom of the list, and in each way of a branch) writes a new custom line in
   the dialogue's pack and puts it there; a line search that finds nothing offers to write it too, and the new line lands
   where you were adding. The pencil next to a custom line changes its words (see "Lines tab"). The
   lines are a tree: each line
   can have its own **Only if…** (the funnel on its row) and **When this line is said** changes (the variable button), and
   **Add a branch** splits the dialogue into ways side by side.
3. **When does it start**: pick what starts it; the list is grouped ("Plays by itself from time to time", "At a place",
   "Time of day, weather and body temperature", "Fights", "Story, bosses, knowledge and Visione memories", "Companions", "When the player does
   something", "Only by hand") and its settings appear
   below it. "Now and then, anywhere" adds a sentence that says the wait in words. Below it, **Put it in a rotation** (or
   "New rotation…") puts it in a rotation. While it is in one or more rotations, the part opens with **"In the rotation
   “X”; how it plays there:"** (links to the rotation, and "Take it out of “X”") and one sentence per rotation that follows
   the start as you change it: *"Plays when “Archive Entry #7” (a Visione memory) is over, ahead of the
   rotation “Kliff: Visione Rotation”, whose other dialogues are the backup."*, *"Plays when Oongka joins, at its own
   moment; the rotation “Kliff & Companions Dialogue” adds its conditions and its on/off switch."*, *"Plays when “Kliff:
   Visione Rotation” picks it (one of its backups: when no dialogue made for that particular moment plays)."*. Its own
   "Only if" is shown greyed while no row of its rotations keeps it ("Only when…" on its row there). "Entering /
   Leaving a drawn area"
   shows an area picker: each area with its name and a small outline, and "Draw a new area on the map", which opens the Map
   tab and brings you back with the new area picked. Places, quests and knowledge are picked by typing
   part of the name; the number stays visible in small grey text. A dialogue just made from a line ("Make it a dialogue
   of its own") starts only by hand until its start is picked; the editor opens at this part and says so. **The weather
   turns** has a toggle for each kind of weather (none ticked = any change of weather); **A part of the day begins** a
   toggle for each part, with its hours (none ticked = every one); **The body temperature changes** a toggle for each
   stage, from frozen solid to on fire (none ticked = any change); **After watching a Visione memory** a picker of the
   game's memories (none picked = any memory; each shows where it is in the book and its first two lines; the panel beside
   the list shows all it says, who says each line, Kliff, Damiane and Oongka marked) and "Only if it was watched to the end
   (not skipped)". Typing finds memories by their name and also by the words said in them ("Myurdin" finds the memories
   he speaks in or is named in), the ones found by name first; the line found is shown with the words marked. While such a
   dialogue is open, the Lines part has **What is said in the memory it reacts to** (closed until you open it), with the
   picked memories' lines to read while writing the reaction. It plays right after the memory, ahead of the usual gap between
   dialogues. **After defeating a boss** has the boss picker (below); any of the bosses
   picked starts it, right after the quest step that marks the defeat is done. These starts, and **A quest or mission is
   finished**, are reactions: their descriptions say "It plays right after it, ahead of the usual gap between dialogues";
   such a dialogue waits through menus and cutscenes instead of being dropped, and goes ahead of other waiting dialogues. The Lunar Reapers' "All three (when the last falls)" waits for the last of the
   three, so it has to be the only boss in that start.
4. **Only if…**: who is with the player (in your party, summoned and within 80 m, as the plugin counts it; the page
   says so next to the ticks), who is not, who the player is playing as; the **story window** ("After finishing"
   one quest, "Before finishing" another). Click "After finishing" and the main-story quests are listed in story order with
   chapter and number; pick one; click "Before finishing" and the list starts at the next story quest. Two clicks. Type a
   name from the quest log instead and the parts of quests are listed too ("Frostwarden" finds "The Frostwarden, part of
   “Lantern-lit Frost”"). A sentence underneath says the window in words, and a warning appears if the two are the wrong way
   round. "+ Add a condition" offers the rest, in groups: quests (and their parts) in progress / finished / not finished,
   **bosses beaten / not beaten yet**,
   knowledge known / not known, inside / not inside places, **time of day, weather and body temperature**, fighting or calm,
   flags on / off, and **The Visione memory just watched is**.
   - **The Visione memory just watched is**: the memory picker (with "What's said" for each), and inside the same row the
     tick **Only if it was watched to the end (not skipped)**. It holds while the last memory the player watched is one of
     those, from the moment it ends until the next memory is watched or a save is loaded, so not only right after it.
     Leave the list empty and tick the box for "any memory, watched to the end". It is offered only when the Crimson Dialogue
     plugin in the game lists it; a dialogue that already uses it while the game's plugin does not list it says so on the
     row. Under the dialogue's lines, "What is said in the memories it reacts to" shows these memories
     too. The typical use: a rotation started by "After watching a Visione memory" with general lines at priority 0 and,
     for particular memories, lines with this condition at a higher priority.
   - **The quest pickers** of these conditions (not the story window, which stays as it is) open with a row of
     kinds over the list: Main story, Character stories, Special side stories, Territory and bosses, Side quests, Faction,
     Research, Town stories, Bounties, Camps, Ocean, Challenges, Minigames ("Every kind" when none is ticked). What the
     player never sees (the game's internal schedules and spawns, shops, territory status) stays out of the list until
     **Show all** is on; the choice is remembered. Each quest shows its one-line description, and quests that share a name
     ("Halted Research", "Defeat enemies around the camp") show what tells them apart: the country, else their first
     mission. Once you type, the parts of quests follow the quests under "Parts of quests, with their steps", each with
     its steps right under it ("Step 1 Defeat Saigord the Staglord"); typing a part's or a quest's name lists its steps
     too. The count on top says both ("0 quests and 4 parts and steps match"). A part picked gets its chip in the same
     row, after the quests; a dialogue saved before with "After these missions" and the like shows those in the quest row
     now, and "Remove this condition" takes both out. The start **A quest or mission is finished** (and **starts**) has the
     same single picker, "Quests or their parts".
   - **These bosses are beaten** / **These bosses are not beaten yet**: the boss picker, grouped by region as in the game's
     Bosses book, each boss with Story / World / Ocean boss, DLC, and where its defeat is marked ("Counts once the step
     “Defeat Saigord the Staglord” of “Lord Amidst the Ruins” is done"); chips at the top narrow it to story, world or ocean
     bosses. A boss with several fights has a small choice in its chip (First fight / Later fight; All three / one
     reaper). The dialogue keeps the bosses as picked (`bossesBeaten`, `bossesNotBeaten`, the start `boss_defeated`: each
     `{"boss": <key>, "fight": <which>}`); the game file gets the quest steps instead (`missionsDone` / `missionsNotDone`,
     the start "a quest or mission is finished"), joined with the other quest conditions, so the plugin needs nothing new
     and its menu shows them as the steps they are. "Not beaten yet" with all three Lunar Reapers means none of the three
     yet. A boss beaten and not beaten at once (directly, or through a mission condition) is refused or warned about; a
     dialogue whose boss cannot be told (no record in the game, or the catalogue not built) is left out of the game file, and the
     save result says why.
   Time of day, weather and body temperature:
   - **The game's clock is between**: two times on the 24-hour clock ("19:00" and "5:30"; "7" is read as 07:00; 24:00 is
     the end of the day). A sentence says what they mean ("From 21:00, past midnight, until 04:00."; the same time twice
     is the whole day); one click fills in a part of the day. A time that is not one says so in red.
   - **It is this part of the day**: dawn, day, dusk, night (any of them).
   - **The weather is** / **The weather is NOT**: any of the kinds (the "?" says what Dry means).
   - **The body temperature is** / **The body temperature is NOT**: any of the stages (the "?" says what each does; a
     stage's tooltip too). While the game cannot tell the temperature (loading, title screen), neither holds.
   The grey sentence at the top says them too: "When the weather turns to rain, only between 21:00 and 04:00 (past
   midnight) and at night." / "When the body temperature reaches “frozen solid” or “freezing”, only if Oongka is there,
   and only unless it snows."
5. **How likely, how often**: chance in %, priority, once per playthrough / up to N times / as often as its moment comes, and
   an extra least time between two plays. They count in a rotation too. The **Priority** box is framed there: in a rotation, the highest-priority dialogue that can play goes first
   in each round; once it has had its turn, the others take theirs before it comes again.
6. **Afterwards**: flags to switch on or off when it has finished.

**Outlaw transport (Steam 2.07.03).** Under **Who is there**, choose **Transporting an outlaw** to require a bounty on
your back, on your own mount, or either. Set **Maximum distance (metres)** for each dialogue. It defaults to 10 m and accepts whole metres from 1 to 5,000. The shorter range applies when two rules overlap. For a reaction at the moment of pickup or
loading, use **When you pick up an outlaw** or **When you load an outlaw onto your mount**. Unloading onto your back
counts as a pickup. Walking back to a loaded horse does not count as another load. A change of carrier, a drop or
leaving range cancels a waiting reaction. The check recognises 56 named targets. It does not establish whether they
are alive or whether someone lying nearby is still restrained. Start the game with a plugin that reports this feature
before using it. Earlier plugins may ignore the condition.

Everything is saved a moment after you change it, and saved for the game at the same time. Mistakes are shown in red under the
field, in words. Petting can match a horse, a dog or either. Riding and carrying do not count. Studio marks the action
as unconfirmed until the game reports support for it. **Act as if its moment came** asks the game to act as if its start had just happened (conditions,
chance and the quiet rule still apply; for a dialogue in a rotation, the rotation's moment), so you can test a rule
without walking to the place.

A dialogue of the **Original Pack** is shown but cannot be changed (unless author mode is on): listen to it, and press
**Make my own copy** to get a copy in your pack "My lines" to change.

**Settings tab → Automatic play**: the web tool's values for the plugin's settings (may dialogues start by themselves,
quiet time after the game's own talk, quiet time after loading, least time between two dialogues, how long one may wait
for a quiet moment, when
a fight counts as over, a multiplier for every chance). They are sent with the dialogues; what the player changes in
the in-game menu wins over them. A short part, **How these work with each dialogue and rotation**, says it in words: a
rotation (or a dialogue's own start) decides when its turn comes and what plays; these settings are the rules every
automatic play must still pass (the main switch; the quiet time after the game talks; the quiet time after a load,
default 10 seconds, after which the "now and then" clocks start counting; the least time between any two
automatic plays, with a rotation's own wait on top; how long a turn may wait for a quiet moment before it is skipped; the
chance for all multiplies each one's chance; the "Start …" switches of the in-game menu turn whole kinds of start on or
off). The plugin keeps what the player changed in its own `settings.json` (CONTRACT.md 5); where that differs from the
web tool's value, the setting shows both ("In the game: 30 seconds (changed in the game's menu)") with **Use the web
tool's value** (a `set_setting` request; the game must be running). Kinds of start switched off in the in-game menu are
listed below them.

When three or more switched-on dialogues each play "now and then" on their own timer, the list says once, kindly, how
often that adds up to and offers **Put them in one rotation** (it takes the shortest of their waits; change it afterwards).

### Lines that play only if, branches and variables

What the plugin does with them is in `..\CONTRACT.md` section 6k; the page's own copy of the rules is `web\branchlogic.js`
(the tests check it says the same as `convs.py`).

- **A line that plays only if.** The funnel on a line's row turns on its **Only if…** (off by default). For a line of Oongka
  or Damiane it starts as "Oongka is with you". The row then says the condition in words ("Only if Oongka is with you");
  click it to change it, or "Turn “Only if…” off". Such a line is skipped when its condition does not hold, and also when
  its speaker is not with you; the dialogue goes on.
- **A line that always plays** (no "Only if…", outside every branch) needs its speaker. In **With the player** they are
  ticked and locked, "(speaks in this dialogue)": the dialogue starts by itself only with them there, and started by hand
  without them it stops at their first such line. A line that always plays inside a branch, whose speaker is not sure to
  be there (not ticked in "With the player", not the one you play, not made sure by its way's condition), gets the warning
  **"If Oongka isn't with you, the dialogue stops here."** with a link "Play it only if Oongka is with you". The warning is
  also in the dialogue's summary sentence and in the save report (Settings → Folders, under "Save dialogues for the game
  now": "Stops early when someone is not with you").
- **Add a branch** puts a split into the dialogue (also inside a way: branches can sit inside each other). Each way is a
  lane side by side ("If Oongka is with you", "Otherwise, if Damiane is with you", "Otherwise"), with its own lines and its
  own "Add a line", "Write a line" and "Add a branch"; the lanes join again above "then the dialogue continues". The first
  way whose condition holds plays; then the dialogue goes on after the branch. A new way starts with nothing picked: it
  shows the condition picker, and its "If …" header appears once a condition is chosen. **Add another way**, **Add “Otherwise”**,
  and without "Otherwise": **If none of these: stop the dialogue / carry on** (stop by default). Click a way's condition to
  change it (and to give the way a name); the arrows check a way earlier or later. Drag a line's number (or a branch's
  head) to move it, also into or out of a branch.
- **The condition builder** (a line's "Only if…", a way's condition): **All of these / Any of these / None of these** (None
  is the way to say NOT), then condition rows: every condition of the dialogue's own "Only if" (who is with you, story,
  bosses, places, weather, memories…), **A variable…** (its name, then "is", "is not", "is more than", "is at least", "is
  less than", "is at most", "has a value", "has no value", and a number, a word or yes), **This dialogue has played …
  times before** ("exactly 2" = the third time), **Another dialogue has played … times**, and groups inside groups. The
  result is said as a sentence ("So: either Oongka or Damiane is with you").
- **Variables**: names you make up that hold a number, a word or yes, per playthrough (in the plugin's own files, never in
  saves). Flags are variables too: on = yes, off = no value; old dialogues' flags show as such changes. **When it has
  played** (the part that was "Afterwards") lists what changes once the dialogue has played to the end: **Set** a variable
  to a value, **Add to** it (a minus number takes away; no value counts as 0), **Clear** it. A line's **When this line is
  said** does the same when that line is said, so later lines of the same dialogue already see it. **Variables…** opens
  the list of every variable: what it holds (number, word, yes), which dialogues change it and which look at it, and its
  value in the game now. A variable that is looked at but changed by nothing gets a warning.
- **Listen as if…** appears above the lines of a dialogue with branches or lines that play only if: who is with you,
  playing as, how often it played before, the value of each variable it looks at, and whether everything else (story,
  places, weather…) holds. It says what you would hear ("You hear 4 lines, taking “If Oongka is with you”"), **Show which
  lines are heard** greys out the rest, and **Listen to this way** plays exactly that.
- **Checks** (they stop a save, in plain words): an empty condition, a comparison without a value, "is more than" with a
  word, a way without a condition, more than 200 lines and branches in all, branches more than 8 deep. **Warnings** (it
  saves): where it stops when someone is not with you, a way without lines, a condition that can never hold ("no value of
  “x” can meet all of: is more than 5, is less than 3"), a line that never plays, a variable nothing changes, a dialogue
  counted that does not exist, and someone who must be with you because of a line that always plays while "NOT with the
  player" says otherwise.
- **The game's file**: a dialogue with branches, lines that play only if, or changes of variables goes to the game when the
  Crimson Dialogue plugin last seen lists `branching` (or none was seen yet). Otherwise it is left out with the reason (shown in the
  dialogue and in the save report), and the file is saved again by itself as soon as the game runs a plugin that lists
  it (with this page open, or on the next start of the web tool). Changes that only switch flags on or off are written as
  `setFlags` / `clearFlags`, so they need nothing new from the plugin.
- **The game panel** shows each variable's value in this playthrough and sets or clears one by hand (`set_var`).

## Rotations tab

On the left every rotation with its pack and how many things it can pick from right now; show one pack or every pack,
and **Group by pack**. **New** makes the rotation in the pack shown (or in "My lines"). On the right, under the name and
**Saved in** (the pack, the same chooser as a dialogue's):

- a sentence that says what it will do, for example *"About every 8 to 15 minutes while no fight is on, one of these 12
  lines plays; each gets a turn before any repeats."*;
- **In this rotation**: what is in it, in order, of any kind: **Dialogues** (tick several), **A line** (the line picker:
  a game line or a custom one; when the search finds nothing, **Write a new line: “…”** writes it and puts it in),
  **Write a line** (a new custom line in the rotation's pack, put in at once; said by the speaker of the last line in the
  rotation unless you pick another) and **A whole pack** (each pack with what it brings in right now). A custom line's
  row has the pencil to change its words. A pack stands for
  its dialogues and custom lines when the game's file is written, so what is added to the pack later joins by itself;
  a custom line that a dialogue says comes in only through that dialogue (with its conditions), not again on its own,
  also when that dialogue is in another pack (else it would play without the dialogue's conditions, for example "Quite the
  rain today" in dry weather); the pack's row says how many of its lines play
  only inside dialogues; a line put in on its own row stays; the rotations saved in it never come in (a rotation may even play the pack it is saved in: its row
  says so). A dialogue or line that is in the rotation both by itself and through a whole pack comes from its own row,
  with that row's "Only when…". Taking out a row that a whole pack of the rotation still brings in says so, and how to
  take it out for good (take the pack out, or move it to another pack); a line's and a dialogue's page say "through the
  whole pack …". Drag the numbers or
  use the arrows to reorder; "Take out" removes one. Each row says its part: *"Plays first when “The
  Missing Cow” (a Visione memory) is over; this rotation's backups do not play then"*, *"Plays at its own moment, when
  Oongka joins; this rotation adds its conditions and switch"*, *"A backup: one of what this rotation picks from"*; a whole
  pack's row counts what in it plays first at its own moment, has another kind of start or is a backup ("4 play first at
  their own moment · 1 has another kind of start · 5 backups"; point at it for the names). The sentence at the top says it too ("first a dialogue
  made for that particular moment, if one of the 4 made for one fits; otherwise one of the backups…"). The same dialogue
  can be in several rotations. Something that cannot play at that moment (switched off, or someone who speaks in it is not
  there) is passed over and the next one takes the turn;
- **Priority in a rotation**: of what can play when the moment comes and
  has not had its turn in the rotation's current round, only the highest-priority ones are picked from (by the
  rotation's order among them); once they have had their turn, the others take theirs, and when every one that can play
  has had a turn a new round starts. So two priority-2 lines among 22 priority-0 ones each play once per round of 24, at
  its start. A dialogue's priority is its own **Priority** box (its "Only when…" panel shows it, with a link to the
  dialogue). A single line has a **Priority** box in its "Only when…" panel. A whole pack has one there too, and it
  applies to every line and dialogue the pack brings in; a dialogue in
  the pack with a higher priority of its own keeps it, so each dialogue plays at the higher of its own box and the pack
  row's. The dialogue's own Priority box then says so ("Raised to 2 by the pack row in “Kliff: Random barks”"). A
  dialogue that also has its own row in the rotation goes by its own box there. A row with a priority says so first
  ("priority 10 · only the Visione memory just watched is “Sinkhole”"), and the rotation's sentence mentions it when
  priorities differ;
- **A member that plays first in every round**: a member at the rotation's highest priority, higher
  than at least one other member's, with no condition that can stop it, plays first in every round. The rotation says so
  above its members in a calm note ("‘Kliff: Long road.’ has priority 2 and no conditions, so it plays first in every
  round; the others take their turns after it.") with a button that opens that member's Priority box (for a dialogue
  raised by its pack's row: that row's box, and the sentence says "from its pack's row in the rotation"), the member's
  row says it in short, and a dialogue says it under its own Priority box (also that its own conditions don't count in
  that rotation until its row keeps them). Only a note: it is saved and played as before, and the same line may be in
  several rows or rotations.
  What counts as a condition is what is written for the game for that member: its "Only when…", plus the dialogue's own
  conditions when its row keeps them. The rotation's own "Only if…" never counts (it is the same for every member), and
  neither does a condition of the member that the rotation's own already makes true ("playing as Kliff" on a member of a
  rotation that already says "playing as Kliff"). Switched-off members count on neither side. Every save's report carries
  the list (`priorityWarnings`), also when saving to the game folder is off; the page also checks once when it loads;
- **When does its moment come**: any kind of start except "only by hand" (also the weather turning, a part of the day
  beginning and the body temperature changing: "Each time dusk or night begins…", "Each time the body temperature reaches
  “overheating” or “on fire”…");
- **Only if…**: checked once each time its moment comes; it decides for everything in the rotation;
- **How likely, how often, in which order**: the chance that one plays, the least time between two plays from this rotation,
  and the order: *everyone once before anyone twice* (the default), *random, round by round* (every
  order goes by rounds, so it works the same as the first), or *in the order listed* (drag the members, or use the
  arrows, to change it); and **if the one it lands on can't play** (its conditions, its chance, someone missing…): *pick
  another one right away* (the default, as before) or *play nothing until the next time*. With the
  second, it lands on one of its backups by the same rules (rounds, priority, order) among all that could still play some
  day (not switched off, "once" or "up to N times" not used up); if that one can't play right then, nothing plays, the one
  it landed on has had its turn this round, and its own memory (played, its own wait) does not change. A dialogue with a
  higher priority goes first in each round, so if its conditions rarely hold the rotation is quiet once per round (the
  page says so under the choice). The rotation's sentence says it too ("…; if the one it lands on can't play, nothing
  plays until the next time."). With an older Crimson Dialogue plugin the game still picks another one right away until the
  plugin is updated (a short note under the choice says so while such a rotation is open). Saved as `"ifPickCannotPlay": "another"` or `"wait"`;
  rotations saved before have none and pick another, as before;
- **Act as if its moment came** asks the game to act as if the rotation's moment had come.

A rotation of the Original Pack is shown but cannot be changed (unless author mode is on); **Make my own copy** gives you a
copy with the same rule and the same things in it.

Deleting a rotation that has members says which ones and asks first; afterwards they follow their own start again.
Switching a rotation off keeps its members quiet too (they belong to it); taking them out lets them play on their own.

## Map tab and drawn areas

The game's world map, drawn from the tiles in `data\map\` (made once by `build_map.bat`; until then the page says so and
shows a plain grid in the game's own coordinates, so areas can still be drawn). Drag to move; wheel, pinch or the + / − buttons
to zoom; ⌂ shows the whole map. Type a place name (or an area name) on the left and pick it to jump there. Place names thin
out as you zoom out. The bottom bar has a scale in metres and the game coordinates (x, z) under the mouse. With the game
connected, a green dot shows where the player is, ◎ centres on it (and keeps following), and the areas the plugin says the
player is in are green.

**Places on a small map.** Next to every place picker ("The player is inside one / none of these places", "Entering /
Leaving a place") and drawn-area picker, a small map shows the picked places filled (the ones it must not be in hatched)
and, while the list is open, the place under the mouse or the arrow keys before you pick it. Under "Only if…" of a dialogue
and of a rotation, **Where this can play** puts its start and all its place conditions together (inside any of the allowed
places, minus the excluded ones; for a rotation also its members' own) and says so plainly when there is no place rule.
Click a small map to open the Map tab there with the same shapes. The outlines are the game's own region map, the one the
game uses to decide which places the player is in (made once by `build_regions.bat`, after `build_map.bat`); some places
(caves, a castle's grounds, the sky islands) have no outline there and show as a dot.

Drawing tools, above the map:

- **Circle**: press on the centre and drag outwards.
- **Rectangle**: drag from one corner to the opposite one. It is drawn straight; afterwards it is a shape with four corners,
  and dragging one corner turns or bends it.
- **Triangle**: click three corners.
- **Corners**: click each corner; click the first one again, double-click or press Enter to finish (Backspace takes back a
  corner, Esc stops).
- **Lasso**: press and draw freehand. The outline is thinned to at most 400 corners by dropping the corners that change the
  shape least (as few as needed), so it keeps its form.

Click an area to pick it; then drag it to move it, drag a corner to move that corner, drag a small round dot between two
corners to add a corner, double-click a corner (or pick it and press Delete) to remove it, drag the square on a circle's edge
(or type the radius) to change its size. Rename it on the left. **Undo** (or Ctrl+Z) takes back the last change, also a new
area. The **Ground / Sky islands** switch above the map shows either the ground or the sky islands that float above it
(same places on the map, 1,400 m and more higher up). **Where does it count?** says at which height an area counts:
**On the ground** (the default for an area drawn on the ground map; it does not count on a sky island right above it),
**On the sky islands** (the default on the sky islands map), **Only between these heights** (for places that lie above each
other, like a cave under a town; "Use my height now ± N m" fills it in when the game is connected) or **At any height**
(areas drawn before this choice existed keep that). The list on the left shows the drawn areas of the map you are looking
at, with where each is used and its pack; deleting one that is used says which dialogues and rotations use it and asks
first. **New drawn areas go into the pack** named at the top left ("Draw a new area" on the Packs tab sets it to that
pack); a picked area's pack can be changed under its name.

Areas are kept in their pack (`pack.json`, list `areas`) in the game's own ground coordinates [x, z] in metres, and
sent to the game with the dialogues.

## Packs tab

The Packs tab is where packs and custom lines live.

On the left, the packs: first the ones of the **Original Pack**, then **Yours**, each with what is in it and a switch
that sends it to the game or keeps all of it out. **New pack** makes one; **Add from a file** brings in a pack someone
shared (a .zip, or a pack folder on this PC): everything is checked first, and when you already have a pack with the same
id it asks **Replace it** or **Keep both**. Below the packs, **For every pack**: **Install into the game** and
**Translation service**.

On the right, the picked pack, under the short **How it fits together** panel: its name (type to rename it), the switch, a
sentence of what is in it, what it is for and who made it, then everything in it, part by part with its count. Each part has
its action, which makes the new thing **inside this pack**, and each thing links to where it is edited:

- **Dialogues** · **New dialogue** (opens in the editor with this pack set);
- **Rotations** · **New rotation** (opens on the Rotations tab) and **Put the whole pack in a rotation…** (everything in the
  pack takes turns, also what is added later); it also says which rotations hold the whole pack;
- **Custom lines** · drop sound files (MP3, WAV, OGG, FLAC or M4A, up to a minute each) to upload them into the pack. Each
  one is converted into a sound file the game can play and made as loud as the game's own voices. Pick who says it
  (Kliff, Damiane or Oongka), write its caption, play it, translate its captions, **Move to…** another pack of yours
  (dialogues and rotations that use it keep it), or delete it. Each line says where it is used, or **Not used yet — a
  line plays only inside a dialogue or a rotation**, with **Add to a dialogue…** (one of yours, those of this pack
  first, or a new one in this pack), **Make it a dialogue of its own** (a dialogue with just this line in this pack,
  opened so you pick when it plays) and **Add to a rotation…** (one of yours, or a new one in this pack). Deleting a line
  that dialogues or rotations use names them and asks first; it is then taken out of them;
- **Drawn areas** · **Draw a new area** (opens the map; the area goes into this pack).

**Export as .zip** shares the pack; **Delete pack** asks first and names what it holds and which rotations use it. A pack
of the Original Pack can be listened to, switched on or off and used in your dialogues and rotations, not changed (unless
author mode is on); a dialogue made from one of its lines goes into "My lines".

**Adding a line to a pack and making it play now and then**, step by step: Packs tab → pick the pack → drop the sound
file → write its caption → **Make it a dialogue of its own** → in the editor that opens, pick **Now and then, anywhere**.
Or, for several such lines: **Add to a rotation…** → "A new rotation in …" (one of them plays about every 8 to 15
minutes), or **Put the whole pack in a rotation…**.

**Settings → Crimson Dialogue Original Pack**: the **Author mode** switch (for the person who makes the Crimson Dialogue Original Pack: with it
on, the packs of the Original Pack can be changed like your own) and the folder of the Original Pack (the "packs" folder next
to the studio's program folder unless you name another).

**Captions in other languages.** **Translate** fills the empty captions (and the ones still marked "translated
automatically"; captions you edited by hand are never overwritten) through one of three services, with your own key and on
your own account: **DeepL** (free keys ending in ":fx" work), **Claude** (Anthropic) or **another AI service that works like
OpenAI's** (its address, key and model name). The key is kept on this PC only, encrypted by Windows for your Windows user, in
`%APPDATA%\Crimson Dialogue Studio\` — never in the studio's `data\` folder, the game folder or shared files, and never shown again
on the page (only its last four characters).

**Getting them into the game.** The game only hears custom lines after **Install into the game** (Packs tab): it copies the
sound files of every switched-on pack into the mod manager's mods folder, as two mods: **"Crimson Dialogue Lines"** (the lines of the
Original Pack) and **"Crimson Dialogue My Lines"** (yours). First **Check what will change** shows what it will add,
update or remove (lines of a switched-off pack are taken out). **Close the game first**: the studio refuses to install while
it runs, because changing mod files under the running game has crashed it. Then, in the mod manager, switch the mods on (the
first time) and mount them. The studio only ever touches these two folders, and the folder it used before packs, "CDBanter
Recordings": the files it put there are taken away (they are in "Crimson Dialogue My Lines" now), so remove that mod from the mod
manager's list. Both mods end up in the same game folder, so two lines may not have the same file name; importing a pack
gives its lines new names when needed, and the install says so if it still happens. A dialogue that uses a custom line
not installed yet, or changed since the last install, says so in the editor. Working out which lines are installed takes a
fraction of a second. Folders still under their names from before 0.4.0 ("CDBanter Lines", "CDBanter My Lines") count
as installed until the next install renames them (**Check what will change** says so for each).

The plugin plays custom lines because each step of one says so (CONTRACT.md 6b, `soundFormat`).

## Voices (ElevenLabs)

Packs tab → **For every pack** → **Voices (ElevenLabs)**. Custom lines can get their sound from ElevenLabs instead of a
file, on your own ElevenLabs account (you pay ElevenLabs for what you make). What was relied on, with the pages it comes
from and what is not confirmed, is in `re\inv\elevenlabs\NOTES.md`.

- **Account.** ElevenLabs has no sign-in for other programs, so you paste a key from your account's key page
  (elevenlabs.io → Developers → API Keys). The studio checks it and shows your name, plan, credits used and left and when
  they come back, and which permissions the key has. A restricted key needs at least **Text to Speech**; **Voices: Read**
  (your voices, the Voice Library), **Voices: Write** (adding a library voice), **Models: Access** (the model list),
  **User: Read** (plan and credits) and **History: Read** (bringing in what you made on elevenlabs.io) each add a part.
  The key is kept like the translation key: on this PC only, protected by Windows; never in `data\`, the game folder, a
  log, an error message or the page. **Disconnect** forgets it.
- **Character voices.** A voice, model and voice settings for Kliff, Damiane and Oongka; used for every line they say.
- **Make a voice.** ElevenLabs' text to speech page, in the studio: the text with its character count and the most one
  request takes, the voice (with its sample), the model, the voice settings each model takes (Eleven v4: Stability and
  Similarity; Eleven v3: Stability as Creative / Natural / Robust, and audio tags such as `[sighs]`; the others: Speed,
  Stability, Similarity, Style exaggeration, Speaker boost), **Reset values**, the cost before and the credits left
  after. **Generate** makes a take; the same text, voice, model and settings again plays the kept take for free;
  **Another take** makes a new one. A take can become a new custom line.
- **Audio tags**. The tags you write yourself are offered first: the studio reads every take and every written
  line (`audiotags.py`), counts each tag once per text (a re-made take is not counted again; `[ low pitch]` and `[Low
  pitch]` are `[low pitch]`), lets a use from the last weeks count a little more, and puts the tags you used for the
  character you are making before your others. The row under the text shows your top 12 and "N more", then ElevenLabs'
  starter tags you have not used, quieter; someone who has written none sees the starters. Typing `[` in the text (here,
  in a line's voice panel and in **Write a line**) opens the matching tags by the cursor: the arrow keys move, Enter or
  Tab puts the tag in with its closing bracket, Esc closes. A tag left open before the next one (`[calm[ low pitch]`) is
  pointed out, with **Close the tags**. A new tag is offered as soon as a take with it is made.
- **Voices.** Your voices (with the ones you cloned or designed on elevenlabs.io) and the **Voice Library**: search,
  filters, listen to samples, add a library voice to yours, "Use for…" a character. (The studio makes no voice clones.)
- **History.** Every take made here, kept in `data\voice-takes\` with its sound: listen, download, use for a line, make
  a new custom line, delete. **Made on elevenlabs.io** brings in what you made on the ElevenLabs website.

**A line's voice.** Every custom line of yours has **Voice…** (or, without a sound yet, **Make its voice…** and **Use a
sound file…**), on the Packs tab and in the dialogue editor. The panel starts with the line's English caption and
its speaker's voice; **Use this take** makes the take the line's sound, converted exactly like an uploaded file. The
silence before the first word and after the last is cut, using ElevenLabs' timing of every letter (never through a
sound, never at an end with an audio tag), and the line's length becomes the length of the speech. Inside a
dialogue, a line is made with the lines around it (ElevenLabs' `previous_text` / `next_text`, or the request id of
the take before it by the same character), so neighbouring lines sound connected; Eleven v3 does not use them.

**Written lines.** **Write a line** (in a pack, next to the drop area; in the dialogue editor next to **Add a
line**; on the Rotations tab next to **A line**; and from any line search that finds nothing) makes a custom line that is only written so far: who says it and the caption, no sound. Audio tags written
there are spoken but never shown: the caption keeps the words without them, and the words with the tags are kept as the
line's spoken text (`voiceText`, on this PC only), which its voice panel and **Make the missing voices** speak. A take
used for a line keeps its words the same way. Captions never carry audio tags: they are taken out when a caption is
written or edited, and again whenever a caption is written for the game. A dialogue with such
a line is not sent to the game until every line in it has its voice (the editor says so); the line plays nowhere and is
not installed. **Make the missing voices** (a pack's custom lines; a dialogue's lines) lists every line without a
voice, in order, with its voice, model and characters, the total cost and the credits left, and makes them one after
another when you say so, each following on from the lines around it.

Calls (all JSON unless said): `GET /api/voice`, `GET /api/voice/account`, `POST /api/voice/check`, `POST|DELETE
/api/voice/key`, `GET /api/voice/models`, `GET /api/voice/voices?search=&next=`, `GET /api/voice/library?…`, `POST
/api/voice/library/add`, `PUT /api/voice/characters`, `POST /api/voice/estimate`, `POST /api/voice/generate`, `GET
/api/voice/takes[?line=]`, `GET /api/voice/tags`, `DELETE /api/voice/takes/<id>`, `POST /api/voice/takes/<id>/use`, `POST
/api/voice/takes/<id>/new-line`, `POST /api/voice/missing`, `GET /api/voice/history`, `POST /api/voice/history/import`;
the sound of a take: `GET /api/voice/takes/<id>/audio[?download=1]`. A written line: `POST /api/recordings/write`; a new
sound for a line from a file: `POST /api/recordings/<id>/sound?name=<file name>` (body = the file). Every `/api/voice`
call that is not a plain read must carry the page's header `X-CDBanter-Studio: 1`.

Custom lines are kept in their pack's folder (the original upload, the converted sound, the entry with captions in
`pack.json`); see "Pack format".

**Where a line is used** comes from the server: `/api/conversations` (and every change to dialogues or rotations)
carries `usage.lineSteps` ({line: [dialogues that say it]}), `usage.lineIn` ({line: [rotations it is in by itself]})
and `usage.packIn` ({pack: [rotations that hold the whole pack]}), where a line is `custom:<line id>` or
`line:<voice>:<line id>`. `GET /api/lines/used-in?lineKey=…&custom=1` (or `&voice=…` for a game line) answers for one
line. `POST /api/conversations/from-line` with `{"line": {"lineKey", "custom": true} or {"voice", "lineKey"}, "pack"?,
"name"?, "rotation"?}` makes a dialogue of its own for the line: one line, starting only by hand, in the line's pack when that may be changed
(else "My lines"). With `rotation` (**Make it a dialogue** on a line's row on the Rotations tab) it goes into the rotation's pack
and takes the line's place there, with the line's own conditions and priority.

## Outlaw scripts

Open **Packs → Outlaw scripts** or append `#outlaws` to the Studio URL. Search the 58 names by place, crime or
dialogue. Filter by region, review status or the point in the hunt. Open **Bounty notice** for the game's text or
**Quest steps (spoilers)** to check the timing without leaving the script. Each starting script suggests one moment,
who speaks and what they say. Dante and Nabila have separate quests. The general transport condition recognises
56 outlaws and cannot distinguish one name from another when assigning a dialogue.

Edit speakers and words in place, move or add lines and mark finished scripts **Reviewed**. Changes save on
the Studio server in `data/outlaw-drafts.json` and never activate dialogue in a pack. **Restore suggestion** keeps
notes and voice takes. **Voice** shows character settings and earlier takes. **Make a take** sends that line
with adjacent dialogue for context to ElevenLabs and uses credits. Listen or download from the same row.

## Expansion lines

The paid expansion "Charting the Unknown" has game lines of its own, and players who don't own it won't hear them. The
studio knows them from its line list (never from a line's id: many base-game ids have "_dlc_" in them) and says so with
the same badge everywhere: **Expansion** ("Only in the Charting the Unknown expansion: players who don't own it won't
hear this line."), on a search row, a line's details, a dialogue's line and a rotation's row. The dialogue and rotation
lists show how many each uses, the Packs tab how many each pack uses (and says so again when a pack is shared), and
putting one into a dialogue or rotation shows a warning that never stops anything.

- **Base game only**, in every line search's bar (the Lines tab and every line picker), leaves those lines out; the
  studio keeps the choice, so it holds after a reload and on every device that opens the studio (`baseGameOnly` in
  `data\settings.json`).
- Packs tab → **For every pack** → **Expansion lines** (also from the notice on top of the Packs tab, a list's mark, or
  "Replace with new voice lines…" in a dialogue, a rotation or a pack): every place your dialogues (also inside branches)
  and rotations still use one, with the lines around it and how the dialogue starts. **Replace with a new voice line**
  opens the words to speak, started with the speaker's own most-used audio tags and the original words; **Make a take**
  makes one with that character's voice and settings (Character voices), following on from the lines around it; listen,
  pick one, **Swap in**. The new custom line goes into the same pack, keeps the game line's own subtitles in every
  language, and takes the game line's exact place (its wait, "Only if…" and changes stay). Under **Swapped**: both lines,
  the words (change them and **Make another take**), every take made for it (**Use this take**), and **Undo swap**,
  which puts the game line back and deletes the new line when nothing else uses it. Kept in `data\expansion-swaps.json`.
- A release stops when the Original Pack uses such a line (`..\release\make_release.py`, `release_check.py`).

Calls: `GET /api/expansion[?summary=1]`, `POST /api/expansion/swap`, `POST /api/expansion/swaps/<id>/take`, `POST
/api/expansion/swaps/<id>/undo`, `DELETE /api/expansion/swaps/<id>`; `GET /api/lines?...&baseGameOnly=1`;
`POST /api/voice/generate` also takes `previousText`, `nextText`, `contextName` and `forUse`. The details: `..\CONTRACT.md`
section 6p.

## Packs and the line library

**Three kinds of line, one search.** The line search (`/api/lines` with `tier`, and `cdb.py lines --tier`) finds the game
lines (**Game**), the custom lines of the Original Pack (**Original**) and your own (**Yours**) together. Each
result says which kind it is, which pack it is in, and the dialogue step it makes; picking a custom line for a
dialogue makes exactly the step the Packs tab makes. Filters: kind, speaker, pack, words, and the filters the game
lines always had (kind of line, scene, subtitle language…; the game-only ones leave custom lines out).

**Where packs are.**

- The Crimson Dialogue Original Pack: the folder `packs\` next to the studio's program folder (`..\packs`; Settings can name another
  folder). Read only, unless **Author mode** is on in Settings.
- Yours: `data\packs\<pack id>\`. Everything you make or add goes there; new things into **My lines** unless you pick
  another pack. Typing a new pack name for a dialogue makes that pack.

**Switching a pack off** sends nothing of it to the game: its dialogues, areas and rotations are left out of the game's
file, and its custom lines are taken out of the mod folders at the next install. Dialogues of other packs that use
one of its drawn areas are left out as well (the publish result lists what was left out and why). A rotation of a
switched-off pack is not sent, so what is in it follows its own start again.

**Sharing.** Export any pack as one .zip file (sound files included), and import a pack's .zip (or its folder). Importing
checks everything first and adds nothing if something is wrong, saying what in plain words. When a pack with the same id
is already there, it asks: **replace** it (its things keep their ids, so the game's memory of what played still fits), or
**keep both** (the new one gets another id and "(2)" in its name). Lines, dialogues, areas and rotations whose ids
another pack already uses get new ids, and everything in the pack that points at them follows. Nothing in a shared pack
tells about your PC: no folders, no uploaded original files, no times.

**Make my own copy.** A dialogue or rotation of the Original Pack can be copied into a pack of yours, where it can be
changed (`/api/conversations/<id>/copy`, `/api/rotations/<id>/copy`).

### Pack format

A pack is a folder named after its id (1 to 40 small letters, digits or `_`, starting with a letter or digit), shared as a
.zip that holds that folder (or the same files at the top of the .zip):

```
<pack id>\pack.json                    the description, below
<pack id>\sounds\<line id>.wav          each custom line as an ordinary WAV (mono, 48 kHz, 16-bit), for listening
<pack id>\game\<voice>_<lineKey>.wem    each custom line as the game plays it (made from the same sound)
```

```json
{
 "format": 1,
 "id": "road_chatter",
 "name": "Road chatter",
 "author": "Me",
 "description": "Lines for long rides.",
 "lines": [
  {"id": "rec_1a2b3c4d5e6f", "name": "long road", "speaker": "Kliff", "voice": "cdb_kliff", "lineKey": "u5aa55b96",
   "durationMs": 1830, "captionLanguage": "eng", "captions": {"eng": "A long road.", "ger": "Ein langer Weg."},
   "autoTranslated": ["ger"], "loudness": {"before": -31.2, "after": -24.0, "peakDb": -9.1}}
 ],
 "conversations": [ {"id": "c_1a2b", "name": "...", "steps": [...], "trigger": {...}, "when": {...}, ...} ],
 "areas": [ {"id": "a_bend", "name": "River bend", "shape": "circle", "center": [5, 5], "radius": 20} ],
 "rotations": [
  {"id": "r_road", "name": "Road chatter", "enabled": true, "trigger": {"kind": "interval", "minMinutes": 8, "maxMinutes": 15},
   "when": {"combat": "calm"}, "chancePercent": 100, "cooldownMinutes": 0, "order": "shuffle", "ifPickCannotPlay": "another",
   "members": [
    {"type": "conversation", "id": "c_1a2b"},
    {"type": "line", "speaker": "Oongka", "voice": "unique_oongka", "lineKey": "aidialogstringinfo_reply_following_43210"},
    {"type": "line", "lineKey": "u5aa55b96", "custom": true},
    {"type": "pack", "id": "road_chatter"}
   ]}
 ]
}
```

- `format`: 1. A pack with a higher number was made by a newer studio and is refused with that sentence.
- `lines`: `speaker` is `Kliff`, `Damian` (Damiane) or `Oongka`; `voice` is `cdb_` + the speaker in small letters; `lineKey`
  1 to 40 small letters or digits; `captions` per language (the language codes of the Packs tab), each up to 1000
  characters; `durationMs` the length. Both sound files must be there and readable.
- `conversations` (the dialogues; the key keeps its old name), `areas`, `rotations`: as in `..\CONTRACT.md` sections 1
  and 6a, as the studio keeps them (a dialogue's own start, conditions and "how often" stay, even when it is in a
  rotation). A rotation lists its `members` in order: a dialogue (type `conversation`, `id`), a line of the game
  (`speaker`, `voice`, `lineKey`), a custom line of a pack (`lineKey`, `custom`), or a whole pack (`id`).
  `ifPickCannotPlay`: `"another"` or `"wait"` (missing = `"another"`). Older pack files
  whose dialogues say "when its rotation picks it" are still read: those dialogues become members.
- Dialogues may use custom lines of other packs (the import warns; such a step plays only where that pack exists).
- Nothing else is read; other files in the .zip are ignored.

## The game panel

Click the round "Game" button at the top right (or `Alt+G`). With a plugin that can play by itself you see:

- **Right now**: where the player is (place names), position (click to copy; "Show on the map"), the drawn areas the player
  is in, the **time of day** on the game's clock with its part of the day and the game's day count (or "not known right
  now"; it also says when the clock stands still or the place has its own fixed time), the **weather** and for how long,
  playing as, the **body temperature** of the character being played and for how long (or "changing", or "not known right
  now"; shown when the plugin reports it), who is with the player (in your party, summoned and within 80 m), fighting or
  not, whether the game is talking and for how long it has been quiet, whether nothing can start (loading, paused menu),
  and the **Visione memory** playing now (which one, for how long, how many of its lines were said) or the last one watched
  (to the end, or skipped and why). **Dialogue playing** says which line comes next, or that the
  game won't let it be said yet and why ("the game won't let it be said yet: Oongka is too far away to be heard (34 m;
  the game lets them be heard up to 10 m), for 3 s so far"); while the game has not taken its first line the row is called
  **Trying to start** (`playing.tryingToStart`, `refusedWhy`, `refusedSeconds`): other dialogues can still
  go first, and if the game keeps refusing it gives up without counting as played.
- **Playthrough**: whether the plugin recognised which playthrough this is, and the story progress number.
- **Waiting to play** and **What the automatic player decided** (played, skipped because of the chance, dropped because no quiet
  moment came…). A reaction waiting to play (`waiting[].reactionTo`) says so instead of how long it has
  waited: "reaction to ‘Sinkhole’: starts as soon as you're back in the game", and what holds it right now (a menu…).
- **Remembered in this playthrough**: each dialogue that played, how often, when last; "Forget" one or everything. The
  flags, with a button to switch each one, and a box to switch on any flag by hand. Entries made later in the story than the
  loaded save are marked; the plugin ignores them until you are back at that point.
- **Coming up**: what the plugin expects to play next by itself (`state.json` → `now.comingUp`: dialogues and
  rotations with when, soonest first; ones without a known time last). Shown only while the game is connected and the
  plugin reports it; click one to open it. Above it, **Held back right now** (`now.heldBack`): the rule that holds every
  automatic start back at the moment ("quiet time after the game talked: 0:06 left").
- **Settings in the game**: change a setting in the running game, like the in-game menu does.

With a much older plugin (one that knows only starting by hand) the panel says so in one sentence; see "Older plugin" below.

## Scripts

Two ways, both standard Python (no extra installs), both using exactly the same checks as the page.

### The command line: `cdb.py`

```
python cdb.py list [--pack story] [--trigger idle]     every dialogue, one per line
python cdb.py show "Back in Pailune"                   one dialogue, as the game gets it (by id or name)
python cdb.py packs                                    every pack: the Original Pack's and yours, on or off, what is in it
python cdb.py pack-on road / pack-off road             switch a whole pack on or off for the game
python cdb.py export road -o road.zip                  the whole pack with its sound files, to share (pack format)
python cdb.py import shared.zip [--replace | --keep-both] [--dry-run]   add a pack (a .zip or a pack folder)
python cdb.py validate shared.zip                      check a pack, save nothing
python cdb.py export story -o story.json               the older dialogues file of one pack (or all), no sounds
python cdb.py import mypack.json [--dry-run]           add new ones / update by id, says what was added or changed
python cdb.py find quest dawn                          look up quests / missions / knowledge / regions (places)
python cdb.py lines "that was close" --speaker Kliff   search the game's voice lines
python cdb.py lines "long road" --tier all             ... and the custom lines of the packs (marked [Game],
                                                       [Original Pack], [Yours])
python cdb.py areas                                    every drawn area: id, shape, size, who uses it
python cdb.py area-add "Market" --circle -9811.7 8 35  add a drawn area as a circle (x, z, radius) - same name: update it
python cdb.py area-add "Bend" --corners "300,0 340,0 340,40 300,20" --heights 10 30   ... or by its corners
python cdb.py rotations                                every rotation: when, order, how many take turns in it
python cdb.py rotation-add "Road chatter" --dialogue "Back in Pailune" --line Kliff "We made it" \
              --my-line "long road" --pack road         put dialogues, game lines, custom lines, packs in
python cdb.py rotation-remove "Road chatter" --pack road   take them out again
python cdb.py show "Road chatter"                      a dialogue, rotation (with its members) or area
python cdb.py publish                                  save conversations.json for the game now
python cdb.py kinds                                    the words scripts use: kinds of start, conditions, weather, parts of the
                                                       day, stages of the body temperature
python cdb.py build-catalog                            (re)build the game catalogue
```

`--data <folder>` works with another data folder (for trying things out). Exit code 0 means fine, 1 means something needs
fixing (the reasons are printed in words). `--conversation` still works as the older name of `--dialogue`. A whole pack
(.zip or folder) is in the "Pack format" above. The older **dialogues file** (.json) is `{"conversations": [ ... ]}` (the
key keeps its old name) with each dialogue in the shape of `..\CONTRACT.md` section 1, plus optional `"areas": [...]` and
`"rotations": [...]` (section 6a, with `members`) for the drawn areas and rotations the dialogues use (exporting one
writes exactly those). Every dialogue in it needs an `id` (`c_` and up to 38 letters, digits or `_`), which is how
importing knows whether to add or to update; a `pack` name that does not exist yet makes a pack of yours. Importing is
all or nothing: if one dialogue has a mistake, none is saved.

### The Python module: `banter.py`

Write dialogues as code; names of places, quests and knowledge are looked up in the catalogue, lines are found by their
words (or line id). Saving merges by id; a dialogue made in a script gets its id from its pack and name, so running the
script again updates it instead of making a copy. The page notices the change within a few seconds and shows it.

The names are `banter.Dialogue` and `studio.dialogues()`. The older names `banter.Conversation` and
`studio.conversations()` still work, so scripts written before 0.6.2 run unchanged.

The three worked examples below are in `examples\three_examples.py`
(`python examples\three_examples.py`, or `--data <folder>` to try them somewhere else first):

**1. Once per playthrough, entering City of Pailune after "Dawn" and before "Decisive Battle", with Kliff and Oongka.**

```python
import banter
studio = banter.Studio()          # the studio's own data; banter.Studio(r"D:\try") for another folder

pailune = (banter.Dialogue("Back in Pailune", pack="story")
           .say("Oongka", "We've reclaimed Pailune, but our fight continues.")
           .say("Kliff", "Myurdin's whereabouts are still unknown.", best=True, pause=0.4)
           .on_enter("City of Pailune")                   # region 1102
           .only_with("Kliff", "Oongka")
           .after_quest("Dawn")                            # quest 1000597
           .before_quest("Decisive Battle")                # quest 1000099
           .once()
           .sets("pailune_talk_done"))
```

**2. A dialogue with one line, with a 30 % chance when a fight is over (at most every 5 minutes).**

```python
after_fight = (banter.Dialogue("After a fight", pack="fights")
               .say("Kliff", "That wasn't half bad.")
               .on_combat_end()
               .chance(30)
               .always().cooldown(5))
```

**3. A thought after 10 quiet minutes, outside towns.**

```python
thought = (banter.Dialogue("Quiet road thought", pack="thoughts")
           .say("Kliff", "I wonder who's making it so treacherous.")
           .on_idle(10)
           .outside_towns()          # not inside any of the 177 places the game marks as a town
           .calm()
           .cooldown(30))

report = studio.save(pailune, after_fight, thought)
print(report["added"], report["changed"], report["unchanged"], report["warnings"])
```

`.say(speaker, words)` finds the one line that speaker says with those words; if several fit, it stops and lists them, so
you can use more words, the line id, or `best=True` to take the best match. Speakers: `Kliff`, `Oongka`, `Damiane` (or
`Damian`), `controlled` (whoever you play). Every other part of a rule has a method:

| What starts it | Only if | How often, afterwards |
|---|---|---|
| `manual()` `on_enter(*places)` `on_leave(*places)` `near(x, y, z, radius)` `on_combat_start()` `on_combat_end()` `during_combat(min_s, max_s)` `on_knowledge(*entries)` `on_quest_started(*quests, missions=[])` `on_quest_completed(...)` `on_companion_joined(*who)` `on_companion_left(*who)` `on_inspect()` `on_pet()` `on_idle(minutes)` `every(min_min, max_min)` | `only_with(*who)` `without(*who)` `playing_as(*who)` `after_quest(*q)` `before_quest(*q)` `during_quest(*q)` `after_mission` `before_mission` `during_mission` `knows(*k)` `does_not_know(*k)` `inside(*places)` `outside(*places)` `outside_towns()` `fighting()` `calm()` `flags_on(*f)` `flags_off(*f)` | `chance(%)` `once()` `times(n)` `always()` `cooldown(minutes)` `priority(n)` `sets(*flags)` `clears(*flags)` |
| `on_enter_area(*areas)` `on_leave_area(*areas)` `in_rotation(rotation)` | `inside_area(*areas)` `outside_area(*areas)` | |
| `on_weather_change(*kinds)` `on_part_of_day(*parts)` | `between("19:00", "05:00")` `part_of_day(*parts)` `weather_is(*kinds)` `weather_is_not(*kinds)` | |
| `on_temperature_change(*stages)` | `temperature_is(*stages)` `temperature_is_not(*stages)` | |

Weather kinds and parts of the day are given by the names the page shows: `"rain"`, `"snow"`, `"wind"`, `"fog"`,
`"clouds"`, `"dry"`, `"storm"` (or the keys `rainy` … `sunny` …) and `"dawn"`, `"day"`, `"dusk"`, `"night"`; none given to
`on_weather_change()` / `on_part_of_day()` means any change / every part. Stages of the body temperature too:
`"frozen solid"`, `"freezing"`, `"cold"`, `"normal"`, `"hot"`, `"overheating"`, `"on fire"` (or the keys `frozen` …
`burning`, or the game's own names `Freeze` … `Burn`); none given to `on_temperature_change()` means any change.
`python cdb.py kinds` lists every kind of start, every condition, the weather kinds, the parts of the day and the stages
of the body temperature:

```python
rain_at_night = (banter.Dialogue("Rain at night").say("Kliff", "What a night")
                 .on_weather_change("rain", "storm").part_of_day("night").weather_is_not("fog"))
dusk = banter.Rotation("Dusk chatter").on_part_of_day("dusk").weather_is("dry").between("18:00", "21:00")
cold = (banter.Dialogue("So cold").say("Kliff", "My hands are numb")
        .on_temperature_change("freezing", "frozen solid").weather_is_not("snow"))
heat = (banter.Rotation("Heat chatter").every(5, 10).temperature_is("hot", "overheating")
        .add_line("Oongka", "Where to?", only=banter.When().temperature_is("overheating")))
```

Areas are `banter.Area` objects or the names / ids of areas already saved:
`banter.Area("Market", circle=(x, z, radius))`, `banter.Area("Bend", corners=[(x, z), ...], heights=(lowest, highest))`
(more than 400 corners are thinned to 400). Add `where="ground"` or `where="sky"` to make an area count only on the
ground or only on the sky islands above it, like the map page's "Where does it count?"; leaving it out (or `where="any"`)
counts at any height, as before. A `banter.Rotation(name)` has the same "what starts it" and "only if" methods as a
dialogue (default: `every(8, 15)`), plus `chance(%)`, `cooldown(minutes)`, the order `shuffle()` (default),
`random_order()`, `in_order()`, and `if_pick_cannot_play("wait")` (play nothing until the next time when the one it lands
on can't play; `"another"`, the default, picks another one right away). What is in it: `.add(dialogue)`, `.add_line(speaker, words)` (a game line),
`.add_my_line(name or caption or line id)` (a custom line of a pack), `.add_pack(name or id)` (everything in a pack);
`dialogue.in_rotation(rotation)` puts a dialogue in as well. Saving keeps the members a rotation already has and adds
the new ones at the end. Areas and rotations a dialogue uses are saved together with it.
`after_visione("Sinkhole", ..., to_the_end=False)` is the condition "The Visione memory just watched is" (on a dialogue, a
rotation or a `banter.When()`; no names with `to_the_end=True` = any memory watched to the end). `add_line`,
`add_my_line` and `add_pack` take `priority=` (higher goes first in the rotation; for a pack: its custom lines); a
dialogue's priority is `dialogue.priority(n)`.

**Lines that play only if, branches and variables** (web tool 0.7.0, CONTRACT.md 6k):

```python
c = (banter.Dialogue("Who is with me", pack="story")
     .say("Kliff", "Right then.")
     .branch(banter.If(banter.When().only_with("Oongka")).say("Oongka", "Where to?"),
             banter.If(banter.When().only_with("Damiane")).say("Damiane", "Lead on."),
             otherwise=banter.Otherwise().say("Kliff", "Just me, then."))      # without otherwise=: if_none="stop" / "continue"
     .say("Damiane", "I'm here.", only_if=banter.When().only_with("Damiane"))   # skipped when she is not with you
     .branch(banter.If(banter.Played("this") >= 2).say("Kliff", "Again?", then=[banter.add("times_annoyed")]),
             if_none="continue")
     .branch(banter.If(banter.All(banter.Var("times_annoyed") > 2, banter.NoneOf(banter.When().only_with("Oongka"))))
             .say("Kliff", "Enough."), if_none="continue")
     .when_played(banter.set_var("mood", "grumpy"), banter.clear("calm")))
```

Conditions: `banter.When()` (every "only if" method), `banter.Var(name)` compared with `==`, `!=`, `<`, `<=`, `>`, `>=` (or
`.is_(v)`, `.is_not(v)`, `.more_than(n)`, `.at_least(n)`, `.less_than(n)`, `.at_most(n)`, `.has_value()`, `.has_no_value()`),
`banter.Played("this")` or `banter.Played(dialogue)` the same way (and `.times(n)`), `banter.All(...)`, `banter.Any(...)`,
`banter.NoneOf(...)`, `banter.Not(...)`; a plain dict in the file's shape works too. Changes: `banter.set_var(name, value)`
(`True` = a flag switched on), `banter.add(name, by=1)`, `banter.clear(name)`. `If(condition, label="")` and
`Otherwise(label="")` hold lines (`.say`) and further branches (`.branch`).

**4. Twelve dialogues of one line each that take turns, about every 8 to 15 minutes, outside towns**
(`examples\road_remarks.py`):

```python
road = banter.Rotation("Road chatter").every(8, 15).outside_towns().calm()
dialogues = [banter.Dialogue(f"Road chatter {i + 1}", pack="road").say(who, line).in_rotation(road)
             for i, (who, line) in enumerate([
                 ("Kliff", "kliffstory_1500_dlc_player_00002"),      # The road vanished?
                 ("Kliff", "kliffstory_1500_dlc_player_00005"),      # I found strange stakes along the road.
                 # ... ten more, see the file
             ])]
studio.save(dialogues)  # the rotation is saved with them; each time its moment comes, one of the twelve plays
```

Other things on `Studio`: `dialogues(pack=None, trigger=None)` (older name: `conversations`), `get(id_or_name)`,
`areas()`, `area(id_or_name)`, `rotations()`, `rotation(id_or_name)`, `check(dialogue)` (returns the cleaned
dialogue and warnings, or raises `banter.ValidationError` whose `.errors` says what to fix per field),
`packs()`, `pack(id_or_name)`, `create_pack(name)`, `switch_pack(pack, on)`, `my_lines(pack=None)`, `my_line(words)`,
`import_pack(file, mode=None)` (a pack's .zip or folder; `mode="replace"` or `"keep"` when the id exists; or an older
.json file), `export_pack(pack, "file.zip")` (without a file: the older .json contents), `validate_pack(file)`,
`find(kind, name)`, `search(kind, words)`, `towns()`, `lines(words, speaker, tier=None)`, `line(speaker, words)`,
`publish()`.

## The rules file: `triggers.json`

One file describes every kind of trigger, every condition and every game setting: their names in the page, the help text,
the allowed values and the word the plugin must list before the page calls it "working". A condition with `needs` is
offered in "+ Add a condition…" only when the plugin last seen lists that word (`lastVisioneIs`, `lastVisioneToEnd`); one
with `partOf` is shown inside the row of the condition it names, never on its own (the tick "watched to the end"). The page, the checks when saving
and the scripts all read it. When the plugin gains a new kind of trigger, add it there (and to `banter.py` if scripts should
have a short method for it).

The weather kinds and the parts of the day (`weatherKinds`, `dayPhases`) are the plugin's own lists (`..\src\weather_data.h`,
CONTRACT.md 6c): the key written for the game and the name the page shows. A test checks them against that file when the
plugin's source is next to the studio, and `..\re\selftest.py` checks them against the built plugin. A field of type
`choices` takes its options from one of them (`optionsFrom`); `timewindow` is the `{"from", "to"}` of the game's clock.
The stages of the body temperature (`temperatureStages`, CONTRACT.md 6d) are a list of the same kind: the key written for
the game, the name the page shows, the game's own name and what the stage does. A test checks it against the plugin's
own list (`..\src\temperature_data.h`) when the plugin's source is next to the studio.

## After a game patch

Close the studio, double-click **`rebuild_index.bat`**, start the studio again. The builder reads the game's archive lists
directly (it does not need any other index) and prints what it found. `--english-only` skips the other 14 subtitle languages.
From 0.7.1 it also reads the game's data tables the way 2.06 (Steam build 26949954) lays them out (the names moved into the
tables' headers; `gamefiles.static_table` hands every record back in the earlier form), and the map builders take the map
square and the places' positions from where 2.06 keeps them (`..\re\inv\port\FINDINGS-2.06.md`).

If the quest and place lists were made again (`..\re\inv\story\story.json`, `..\re\inv\world\places.json`), press
**Settings → Game catalogue → Build the catalogue again**, or double-click `build_catalog.bat`. This is safe while the studio
runs. The two files can be chosen in Settings. The Visione memories come from `..\data\visione.json` (made by
`..\re\gen_visione.py`, with what is said in each), the knowledge entries' texts from
`..\re\inv\story\knowledge_text.json` (made by `..\re\gen_knowledge_text.py`), the kinds of quest, the missions' "what to
do" texts and the bosses from `..\re\inv\boss\quests.json` and `bosses.json` (made by
`build_quests.py` and `build_bosses.py` there); a catalogue built by an older web tool is built again by itself the next time
the studio starts.

Your dialogues are kept in your packs (`data\packs\`) and are not touched by either rebuild. They point at lines by voice +
line id and at quests and places by number, so something a patch removed shows a warning instead of disappearing.

## Coming from studio 0.4 (before packs)

The first start moves everything into packs, once. Before anything else it copies `data\conversations.json` and the
`data\recordings\` folder into **`data\backup-before-packs\`**. Then each pack name the dialogues had becomes a pack of
yours with that name ("main" becomes **My lines**); rotations and drawn areas go into the pack of the dialogues that use
them ("My lines" when those are in several packs or none); every recording becomes a line of "My lines" with its files. A
rotation now lists its members: the dialogues that said "when its rotation picks it" are its members (in the order they
had), and on their own they now start only by hand, so they still play only through the rotation. The game's file is the
same as before, except that each dialogue's `pack` is now the pack's id. What was moved is noted in `data\library.json`
("migrated"). An interrupted move starts again from the old files the next time.

## Coming from studio 0.1

Dialogues saved by 0.1 (in `data\conversations.json`) are read and shown in the new form at once: the characters who had to
be present become "With the player", the wait time becomes "At least this long between two plays" with "Every time", the
chance stays, and "When I enter a place" (a spot on the map) becomes "Coming near a spot on the map" (with "Only the first time"
becoming "Once per playthrough"). They are converted like this when the studio moves everything into packs (see above), and
the old file is in `data\backup-before-packs\`. (Studio 0.2 to 0.4 kept a copy as `data\conversations.v1.bak.json` instead;
that file stays where it is.) Dialogues in this old shape inside a pack file are converted the same way.

## Older plugin (0.3 / 0.4)

That plugin reads only the old file format and only starts dialogues by hand. The studio notices which version the plugin
reported last (in `state.json`, even while the game is closed) and writes `conversations.json` in the old format for it: same
dialogues, starting by hand works as before, triggers it does not know are left out. When a newer plugin shows up, the
studio writes the new format by itself. Requests to the game are sent in the version the plugin speaks too.

## Tests

`run_tests.bat` (or `python -m unittest discover -s tests -v`) runs everything against a small made-up game and a small made-up
catalogue in a temporary folder: the line index builder, the web API end to end, the bridge files with a simulated plugin
(old and new), every checking rule, the 0.1 conversion and its backup, the catalogue, the scripts and the command line, and
(`tests\test_packs.py`) the move into packs, the search over the three kinds of line, sharing packs and bad packs, author
mode, installing two packs, how rotations of dialogues, lines and packs are written for the plugin, where each line
is used, a line as a dialogue of its own, "Coming up" and the game's time, weather and body temperature in the game
panel, (`tests\test_member_conditions.py`) how a rotation member's own conditions are joined with the dialogue's, and
(`tests\test_details.py`) what is said in each memory, the lists that load in pages and the details panel, and
(`tests\test_last_visione.py`) the condition "The Visione memory just watched is" and a rotation member's priority, and
(`tests\test_priority_warnings.py`) the warning about a rotation member that shuts the others out, and
(`tests\test_rotation_roles.py`) a dialogue's part in a rotation (web tool 0.8.0): the rule for every kind of start, the
page's copy of it under Node, what is written for the game, the notes, the lines a whole pack leaves to its dialogues, and
the author's own rotations on a copy of his pack files, and
(`tests	est_if_pick_cannot_play.py`) what a rotation does when the one it lands on can't play (web tool 0.8.2): the check
and its default, a rotation saved before it, the game's file (only "wait" is written), the page's API, saving and loading,
a whole pack's .zip, the older pack file and the scripts, and
(`tests\test_speed_big.py`, with `tests\bigdata.py`) how quickly the studio answers on a made-up set five times the
size of the owner's (750 dialogues, 1,800 custom lines, 45 rotations with whole packs): a time budget for every answer
that saves or lists things, and counts of the work itself (the pack folders read a few times per answer, not once per
line; nothing copied with deepcopy; only changed dialogues worked out again for the game's file; a line search with words
and a speaker quick on 24,000 made-up lines), and that the kept work
changes nothing (the game's file byte for byte what a fresh studio writes, a change made outside the studio seen, the
JSON writer's text exactly json.dumps'), and
(`tests\test_expansion.py`) lines only in the expansion "Charting the Unknown": the one helper (the line list's own mark,
never the id's name), "Base game only" in the search (counts and pages), every place dialogues (also in branches) and
rotations use one, the dialogue check's note, swapping one for a new voice line and another take and undo (what is kept,
what is refused), and the release stopping when the Original Pack uses one, and
(`tests\test_crimson_dialogue.py`) the move to the name Crimson Dialogue (0.4.0): the exchange folder and a saved one, the
mod manager's folders renamed on install, no version before 0.4.0 on the page, and
(`tests\test_branching.py`) lines that play only if, branches and variables: the format and its checks, the speaker rule and
its warnings, flags as variables, the game's file for a plugin with and without `branching`, scripts, the page's parts, and
`web\branchlogic.js` run under Node (skipped when Node is not installed) against `convs.py`. No game needed;
the real mod package folder is never read by the tests. (`tests\test_handlers.py`) also runs the check of every template
below when Node and the browser tests' tools are installed.

**The browser tests** (`tests\e2e`, web tool 0.7.5): `run_tests.bat` runs them after the Python tests; on their own,
`tests\e2e\run_e2e.bat` (any arguments go to Playwright, for example `run_e2e.bat specs\04-pickers.spec.js`). They need
Node and Google Chrome; the first run installs the test tools (Playwright, and Vue's development build) into
`tests\e2e\node_modules` (git-ignored); no browser is downloaded. They click through the whole page in a headless Chrome,
one test at a time, with the real mouse and keyboard input of the browser, against a **sandbox**: a fresh copy of
`data\` (packs, line list, catalogue, map, settings) in a temporary folder, an empty keys folder (so nothing paid or
outside this PC can be called), temporary bridge, mods and Original Pack folders, and a studio of its own on a free port
(never 8765), started with `--no-browser` and removed afterwards (`set CDB_E2E_KEEP=1` keeps it). Settings in the copy:
saving for the game off, the bridge folder and the mods folder the temporary ones; the plugin "was seen once" (a
`state.json` written in the temporary bridge folder), and two tests run a stand-in for a running game there. Nothing
outside the temporary folder is written: not `data\`, not `studio_live`, not the game folder, not the mod manager.

Every test fails on any error in the browser's console, any Vue warning (the page runs with Vue's development build in
the tests), an uncaught error or rejected promise, the red "Something in the page failed" message, an answer 500 from
the studio, a page file that is missing, and any request the page makes outside this PC. Each checks the real outcome
in the sandbox's files (`pack.json`, `settings.json`, `library.json`, the bridge and mods folders). What they cover:

- `00-templates`: every template of the page (47) compiles, with the studio's own `web\vendor\vue.js` and with Vue's
  development build, and `static-templates.js` (also on its own: `node tests\e2e\static-templates.js`): every expression
  is JavaScript, every call passes what the called function needs (also `ctx.pick(...)` in the branch editor), a bare
  `@click="name"` goes to a function that takes the event, every name and component a template uses exists. A short
  list there names the functions whose last parameters are optional on purpose, each with why.
- `01-lines`: search, every filter, scrolling for more, listening, a line's details, copy id, "Add to dialogue",
  "Make it a dialogue of its own", "Add to a rotation…", the keys `/` `↑` `↓` `Enter` `Shift+Enter` `A` `Esc`, a narrow window.
- `02-dialogues`: new, rename, switch, "Saved in" (another pack, a new pack), the pack link, "Add a line" (top and bottom,
  by mouse and Enter), changing a line, waits, who says it, move, take out, listening, "Write a line", duplicate (also in a rotation), delete,
  "Play in game" with no game, the list's filters, group by pack, ticking several (switch, move, duplicate, delete).
- `03-branches`: ways (a new one shows its picker), another way, "Otherwise", "if none", order, take out, lines added
  and written inside a way, a branch inside a way, dragging lines into and out of a branch, a line's variable change,
  "When it has played", the Variables list, "Listen as if…", "Listen to this way", the "stops here" warning and its link.
- `04-pickers`: quests, missions, knowledge, memories, places and bosses picked with the mouse and with the keyboard,
  at 1280×800, 1920×1080 and 760×900, in the dialogue's "Only if…", the story window, the start, a line's and a way's
  condition, a rotation's own and a member's "Only when…"; a long session (many saves, a rotation changed, a change by a
  "script", the 4-second check, switching dialogues); a change from outside arriving while a pick is made; and a running
  game whose panel is updated every 1.5 s.
- `05-conditions`: every condition of "+ Add a condition…", filled, saved and removed, in the dialogue's "Only if…", a
  line's and a way's (with variables, how often it played, another dialogue, groups, All / Any / None).
- `06-starts`: every kind of start with its fields; into a rotation (new and existing) and out; chance, priority, how
  often, the wait, a mistake said in red.
- `07-rotations`, `08-map`, `09-packs`, `10-voices` (no key: every screen, nothing sent), `11-settings` (every part, in
  the sandbox), `12-game-tour-keys` (the game panel with no game and with a stand-in, "Play in game" and "Act as if…"
  writing their request into the sandbox's bridge folder, the whole tour, its first start, Alt+1..6, the theme),
  `24-help-and-sound` (the sound program: the first-start page's step, Settings, the window that opens from a play button,
  the exe alone, turning green by itself; the Help window, every guide, the dialogue a guide makes, the news once),
  `14-if-pick-cannot-play` (a rotation's "if the one it lands on can't play": the choice, the sentence and the
  explanations that follow it, saved and kept after loading again, and the note for an older plugin),
  `15-lines-inline` ("Write a new line" from a search that finds nothing, in a dialogue at that place and in a rotation as a
  member in the rotation's pack; the Rotations tab's "Write a line"; a custom line's words changed in a dialogue, inside
  a branch, on a rotation's row and on the Lines tab, shown everywhere, with the Packs tab's rules), `16-original-pack`
  (the name and logo, and the notice while the Original Pack is not installed), `17-expansion` (lines only in the
  expansion: "Base game only" in the Lines tab and a line picker, still on after a reload; the badge in the search, a
  dialogue's line and a rotation's row; the warning when one is added; the marks on the lists; the Packs tab's notice and
  a pack's count, also on sharing it; the Expansion lines page: a take made with the stand-in for ElevenLabs, swapped in,
  another take, undo, each checked in the sandbox's pack files), `18-quest-parts` ("Frostwarden" in "After finishing":
  found as a part of "Lantern-lit Frost" with its steps, picked, its chip and sentence, the quest added beside it, taken
  out again; the start's single picker; a part saved before shown in its quest row; a way of a branch, after a reload).

The sandbox studio talks to a stand-in for ElevenLabs on this PC (`tests\e2e\fake_eleven_server.py`, started with the
sandbox; `studio.py --elevenlabs-url` takes nothing but an address on 127.0.0.1), so no test can reach the real service
or spend credits.

Not covered: listening checks only that nothing fails (a headless browser plays no sound); "Build the line list" after a
game patch (it reads the whole game, about a minute); ElevenLabs and the translation services themselves (they need a key
and cost money); the in-game side (`..\src`), which has its own tests.

`python real_check.py` checks against the real line list and the real catalogue files: searches, converts real recordings to
audio, builds the catalogue, saves a dialogue (to a temporary bridge folder, never the game's).

## Files

| File | What it is |
|---|---|
| `start.bat`, `rebuild_index.bat`, `build_catalog.bat`, `run_tests.bat` | double-click helpers |
| `studio.py` | the local web server (Python 3.12, standard library only) |
| `convs.py` | dialogues, drawn areas, rotations (with their members): checks, conversion from 0.1, storage, how rotations are written for the plugin |
| `packs.py` | packs: the Crimson Dialogue Original Pack and yours, switching them on and off, the pack format, sharing (.zip), the one-time move from 0.4 |
| `geom.py` | geometry of drawn areas: thinning an outline to 400 corners, inside / outside, crossing outlines |
| `mapdata.py` | reads `data\map\map.json` and `labels.json` for the Map tab (never writes) |
| `build_regions.py` (`build_regions.bat`), `regionmap.py`, `web\placepreview.js`, `web\placepreview.css` | where the game's places are: built from the game's region map into `data\map\regions.json` + `regions.bin` (how: `..\re\inv\map\FINDINGS.md`, section D), looked up and put together for "Where this can play", the small maps next to the place pickers |
| `triggers.json` | the description of triggers, conditions and game settings (see above) |
| `catalog.py`, `build_catalog.py` | the game catalogue: built into `data\catalog.db`, searched by the page and scripts |
| `banter.py`, `cdb.py`, `examples\` | scripts: the Python module, the command line, the worked examples |
| `build_index.py`, `gamefiles.py` | read the game files and write `data\studio.db` (need `lz4` and `cryptography`, both installed) |
| `linesdb.py`, `bridge.py`, `audio.py`, `settings.py` | line search, bridge files, audio previews, settings |
| `web\img\` | the logo in the page's header (the wordmark from `..\release\branding\logo.png`, cut to its edges, 80 px high) and the emblem as the page's icon (`emblem_32.png`, `emblem_64.png`) |
| `web\` | the page (Vue 3 from `web\vendor\vue.js`, no build step): `app.js` (lines, dialogues, game panel, settings, where each line is used, the "pick one" window), `map.js` (Map tab, area picker), `rotations.js` (Rotations tab), `recordings.js` (Packs tab), `tour.js` (guided tour, help marks; mounts the page), `icons.js` (the icon set), `style.css` + `recordings.css` (the look), `branchlogic.js` + `branches.js` + `branches.css` (lines that play only if, branches, variables: the rules, the editor's parts, their look); `STYLE.md` says how to add to the page |
| `recordings.py`, `recordings_api.py`, `recordings_install.py`, `translate.py`, `keystore.py`, `web\recordings.js` | custom lines: conversion and keeping them in their pack, the page's calls, copying into the mod manager's two folders, the three translation services, the key kept by Windows, the Packs tab (packs, everything in them, custom lines, installing, translating) |
| `expansion.py`, `web\expansion.js`, `web\expansion.css` | lines only in the expansion "Charting the Unknown": where dialogues and rotations use them, swapping one for a new voice line and undoing it (`data\expansion-swaps.json`), the Packs tab's Expansion lines page |
| `elevenlabs.py`, `voice_api.py`, `audiotags.py`, `web\voices.js`, `web\voices.css` | voices made with ElevenLabs: the calls to ElevenLabs (errors in plain words, the sound quality the plan allows), the studio's side (account, character voices, takes kept in `data\voice-takes\`, a take as a line's sound, the missing voices of a dialogue or pack, your own audio tags ranked), the Voices part of the Packs tab and the voice panel of a line |
| `soundtool.py`, `web\soundtool.js`, `tools\vgm\` | the sound program vgmstream (r2168, win64, from github.com/vgmstream/vgmstream releases; not in the download, added by the user): finding it, trying it, and the guide for adding it |
| `web\guides.js` | the Help window, the short guides and what is new in this version (`NEWS`: new texts and a new version number make it open once after an update) |
| `data\` | `studio.db` (line list), `catalog.db` (game catalogue), `settings.json`, `packs\` (your packs), `library.json` (which packs are off, the default settings for automatic play), `recording-options.json` (install and translation choices), `voice-settings.json` (character voices; no key), `voice-takes\` (every ElevenLabs take with its sound), `backup-before-packs\` (after the move from 0.4), `cache\` (converted audio, safe to delete) |
| `..\packs\` | the Crimson Dialogue Original Pack's packs (outside the program folder; kept in git with their sound files) |

## Bridge with the plugin

What the studio and the plugin exchange is written down in **`..\CONTRACT.md`** (contract 2). Studio-specific points:

- `conversations.json` is written on every save (can be turned off in Settings), with each step's subtitle `text` in the
  subtitle language picked in Settings, and the `defaults` from Settings → Automatic play. Dialogues with mistakes (only
  possible by editing the file by hand) are left out of it.
- Each step also carries `voice`, the recording's voice id: a line id alone is not unique.
- Only switched-on packs are written. Drawn areas and rotations (section 6a) are written as top-level `areas` and
  `rotations`, only when there are any and only for a contract 2 plugin. Areas or rotations with mistakes (only possible by
  editing a file by hand) are left out, and so are dialogues that need them; the publish result lists what was left
  out (`leftOut`). A rotation set to play nothing until the next time when the one it lands on can't play gets
  `"ifPickCannotPlay": "wait"` (web tool 0.8.2, CONTRACT.md 6m, plugin 0.9.1); the default `"another"` is not written, so
  the file of every other rotation stays as before, and an older plugin, which does not know the word, picks another.
- **Rotation members**: every member is written as an entry of `conversations` with `"trigger": {"kind": "rotation"}` and
  `"rotation": "<id>"` (so a plugin before 0.9.0 goes on playing it only when the rotation picks it), its conditions in
  the rotation as `when`, its priority, and from web tool 0.8.0 its **own** `chancePercent` and `repeat` (before: 100 and
  "always, no wait"; a single line still gets those). A dialogue made for a particular moment of the rotation's start, or
  with another kind of start, also gets `"rotationRole": "particular"` or `"own"` and `"ownStart"`: its own start as the
  plugin reads a start (a boss start already turned into quest steps), which plugin 0.9.0 arms (CONTRACT.md 6l). That is
  written only in the first rotation where it is so; in later ones it is a backup and the publish result's `memberNotes`
  says so. Its `setFlags` / `clearFlags` stay. A single line becomes a dialogue of one step named "Speaker: words"; a
  pack its dialogues, then its custom lines that no dialogue sent to the game says; something in two rotations is written
  once per rotation. A dialogue keeps its own id in the first rotation that has it (so starting it by hand by its id still works); other copies and every line get `c_m` + 12 hex
  digits made from the rotation's id and the member, the same on every save, so the game's memory of what played and whose
  turn it is stays right. A dialogue that plays through a rotation is not written again with its own start. "In listed
  order" is the order of the members. The game reads at most 10,000 dialogues and 10,000 rotations; the publish result
  warns when more are written. For a contract 1 plugin nothing of it is written and those dialogues become "only by
  hand".
- `state.json` counts as "game connected" when it is at most 5 seconds old and its `contract` is 1 or 2.
- `request.json`: `seq` always goes up (the highest of `lastRequest.seq`, the `seq` already in `request.json`, and the last one
  sent, plus one). The studio only sends an action listed in `supports`, checks its fields first (flag names, setting ranges),
  and shows the answer when `lastRequest.seq` reaches the number it sent, or "did not answer" after 6 seconds.
- The memory files and the plugin's `settings.json` are only read, never written. Variables in the memory file (`vars`,
  CONTRACT.md 6k) are shown with the value that counts for the loaded save.
- **Branches, lines that play only if, variables** (CONTRACT.md 6k): steps can be branch blocks and lines can carry `if` and
  `do`; a dialogue can carry `do`. Written only when the plugin last seen lists `branching` (or none was seen yet); else such
  a dialogue is in `leftOut` with the reason, and the file is saved again once the plugin lists it. Changes that only switch
  flags are written as `setFlags` / `clearFlags`. The publish result also has `stopWarnings`: where a dialogue stops when
  someone is not with you.

## What the game data looked like (build 2.05.00, measured 2026-11-19)

- 75,041 lines (one per voice + line id), 72,669 with an English subtitle, 2,372 without (recordings whose text is not in any
  table; probably cut lines - they are still listed and playable).
- Recordings: English 74,966 · Korean 75,006 · Chinese 75,028 · French, German, Japanese, Spanish (Spain) 10,196 each ·
  Portuguese (Brazil) 10,190. The last five languages exist only in the expansion folders, for the expansion's lines.
- Subtitles come from 7 tables: `aidialog`, `questdialog`, `sequencer`, `stageclosedialog` and the `.dlc_01` versions of the
  first three. `narrationdialog` has no voiced lines. 14 other subtitle languages are stored for every voiced line.
- 373 voices have recordings (of 519 listed by the game), plus 13 recordings with no voice name ("Unknown speaker"). Kinds of line: 179; lists of everyday remarks: 1,693.
- 303 recordings are stereo, the rest mono; all 48 kHz. Line lengths come from the recording header and match vgmstream.
- `sound\windows\media\` holds numbered sound effects and music, not speech; it is skipped.

In 2.06 (Steam build 26949954, measured 2026-11-27): 75,077 lines, 72,703 with an English subtitle; recordings English
75,001 · Korean 75,042 · Chinese 75,063; kinds of line: 192 (13 new ones, and Kliff and Oongka have two new kinds with lines).
The expansion's subtitle tables were folded into the base game's (`aidialog`, `questdialog`); the update moved 128,001 of the
276,094 recordings inside their packages (base game and expansion), so a database built before it played the wrong sound for
those until it was built again.

## Known gaps

- Automatic play needs a plugin that speaks contract 2. With plugin 0.4 only starting by hand works (the page says so).
- "Before finishing" means "until that quest is completed". There is no condition for "before that quest has started"; the
  closest is "Before finishing" the quest that comes before it in the story.
- "Outside towns" lists all 177 town places one by one (the contract has no single "in a town" condition).
- The page's behaviour has no automated tests; `tests\test_page.py` checks its parts and its wording (no jargon, no "not
  working yet" text). It was checked by driving it in a browser (0.3.0: every drawing tool, editing, undo, areas in
  dialogues, deleting a used area, a rotation of twelve, the tour, a made-up map pyramid and a made-up game; 0.5.0: the
  line search with custom lines, the dialogue editor in a rotation and read only, rotations of dialogues, lines
  and packs, the Custom lines tab with packs, installing and adding a pack, author mode, the tour, at 1440, 1024 and 768 px
  in both themes, on a copy of the real data moved into packs; 0.5.1: the Packs tab with every part, a CDBanter pack read
  only, the "pick one" windows, where each line is used on the Lines and Packs tabs, dialogues and rotations grouped by
  pack, the pack choosers, new drawn areas into a pack, Settings with the game's own values and "Coming up" (from a
  stand-in for the plugin), the tour, and "add a line to a pack and make it play now and then" step by step, at 1440, 1024
  and 768 px in both themes, on a copy of the real data; 0.5.2: the weather and part-of-day toggles and the time window in
  the dialogue and rotation editors (made by hand, with a mistyped time first), the rule in words, the "?" of the
  weather, the game panel with the game's time, weather, "Coming up" and "held back" from a stand-in for the plugin, the
  tour, at 1440, 1024 and 768 px in both themes, on a copy of the real data; 0.6.3: the body temperature in the list of
  starts, its stage toggles as a start and as "Only if…" conditions, the rule in words, its "?", a rotation started by
  it, a rotation member's own "Only when…" with it, and the game panel's row (known, and "not known right now") from a
  stand-in for plugin 0.7.4, at 1440 px light and 768 px dark, on a copy of the real data).
- How fast the game's clock runs (105 minutes of play for a day) comes from the game's code and is not yet confirmed in the
  game (CONTRACT.md 6c); the studio only says "about".
- The body temperature (plugin 0.7.4) is read the way the game's code keeps it and is not yet confirmed in the game
  (CONTRACT.md 6d, `..\re\inv\temp\FINDINGS.md`).
- Visione memories (plugin 0.7.9) are told the way the game's code and data say and are not yet confirmed in the game
  (CONTRACT.md 6g, `..\re\inv\visione\FINDINGS.md`); "watched to the end" is the plugin's own judgement.
- Bosses (web tool 0.6.8) are told by the quest step the game's data ties to each fight; that the step turns "done" right at
  the kill is not yet watched in the game (`..\re\inv\boss\FINDINGS.md` section 6, `watch.py` there). Which country a
  same-named quest is in is read from its internal name.
- A rectangle is drawn straight on the screen; there is no rotate handle: drag its corners to turn it.
- An outline that crosses itself is allowed (the page warns); where it overlaps itself may count as outside.
- Only Kliff, Oongka, Damiane and, in a dialogue that starts when someone says something, whoever it answers can speak;
  anywhere else the editor warns that a line recorded by anyone else will probably not play.
- Kinds of line exist only for everyday remarks. Cutscene and quest lines are grouped by the scene name in their id instead.
- Speaker names for unnamed people ("Adult citizen 2 (man)") are built from the voice id; races are not named.
- Dialogue timing in the browser uses the English recording length; other languages can be longer.

## Only during a scene of the game (0.5.0)

Under **Only if**, **Only during these scenes of the game** ties a dialogue to one moment of the story or one fight. A scene
is a cutscene, a fight with its story around it, or both in a row. The list has every real scene of the game (1,348), by name,
quest or words said in it, narrowed to fights, cutscenes or talks; with the game running, **Just seen in your game** comes
first. Point at a scene to see which quest and chapter it belongs to, what you do in it, who is in it, where it is on the map
and what is said, in order. The same preview stays under the dialogue. It also holds for 30 seconds after the scene is over, because
nothing can play during a cutscene. A boss rematch runs the story fight's own scene, so it counts too: add **These bosses are
not beaten yet** to keep a line for the first time.

## Cutscenes (experimental)

**Not guaranteed to work.** The **Cutscenes** tab opens a cutscene of the game on a time line: its shots, who says what and
when, and the faces. Two different things can be done there:

- **Your own lines**, spoken or as a thought (heard without the mouth moving). They are ordinary dialogues with the start
  **During a cutscene**, played by the plugin (0.5.0 or newer); no game file is changed. Whoever speaks has to be in the cutscene or
  with you. The moment is counted from the last line of the game before it.
- **Changes to the cutscene itself**: cut seconds out, give a moment more time (people repeat their last movement at normal speed;
  nothing is slowed down), another picture or lens for a shot, faces, leaving a line out or saying another one, and what
  comes next. They are kept as a list in `data\cutscenes.json` and made again from the game's files after an update. **Install the changed
  cutscenes** writes them into the mod manager's folder as the mod **Crimson Dialogue Cutscenes** (game closed; press Mount
  afterwards). Save before the scene. If something looks wrong, untick that mod.

## When someone says something (0.5.0)

The start **When someone says something** plays a dialogue right after a shout or an everyday remark near you. Pick what counts:
a type ("Shouts during a fight"), who says it, or exact lines. Bosses and other named characters mostly say story lines in
their fights, not ordinary shouts: that is the type **Story lines during a fight** (a cutscene in the middle of the fight does not count),
and **Any story line** takes cutscenes, quests and talks too (both need plugin 0.5.1). Once you pick who says it, the types they never
say are dimmed, and a start that can never go off says so and names what they do say. With the game running, **Just heard in your game** lists what
people just said, with buttons for this line, anything this character says, or this type. That person can speak
too, with any game line or with a custom line, so a dialogue can go back and forth. A dialogue has one such person: the lines
you write for Alustin are said by whoever it answers, so pick Alustin under "who says it" in its start. **Take the place of what they said** cuts
their line off and plays the dialogue instead (shouts and everyday remarks only; its very beginning can still be heard).
**Add someone…** in every list of who says a line (or **Add a character** under **Voices (ElevenLabs) → Character voices**)
puts anyone on that list by name, each with a voice, model and settings of their own; **Copy a game voice** there puts a character's lines into one
file of at most 5 MB, to download or to make an ElevenLabs voice from.

## History (for developers)

The web tool was numbered 0.1 to 0.8.3 while the mod was called CDBanter; the public alpha **Crimson Dialogue** starts
again at **0.4.0** (CONTRACT.md 6o), so "web tool 0.x" in the code's comments, the tests and CONTRACT.md before 6o means
one of those earlier builds. Points that matter when reading them:

- 0.5: packs (before: one `conversations.json` and a recordings folder); 0.6.x: the game catalogue, Visione memories,
  bosses, priorities in rotations; 0.7.0: branches, lines that play only if, variables; 0.7.5: changes made outside the
  page are noticed; 0.8.0: a dialogue's own start decides its part in a rotation; 0.8.2: "if the one it lands on can't
  play"; 0.8.3: several starts on one dialogue.
- 0.4.0 (after 0.8.3): the name Crimson Dialogue, the logo, the Original Pack notice, the renamed folders; lines written
  and changed where they are used; and speed: saving, listing and every check around adding a line got 3 to 30 times
  quicker on the owner's data (2026-12-11) and stays quick on five times as much (`tests\test_speed_big.py`): the
  packs are read once per answer instead of once per line, kept until a pack file changes (a change made outside the
  studio is seen by its file's time, size and file id), copied with a quick JSON copy instead of deepcopy, unchanged
  dialogues are not worked out again for the game's file, and the JSON files are written without encoding unchanged
  entries again (byte for byte the same files). The page saves a picked or written line at once instead of 0.6 s later
  (a written line used to be saved twice). A line search with a speaker (or another filter) and several words, such as
  "a line of its own" with Damiane picked, took 8 to 10 seconds: the word match now runs once instead of once per line of
  that speaker (the same lines in the same order, a few milliseconds).
