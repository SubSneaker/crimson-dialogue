# Crimson Dialogue Studio: how the page looks

Read this before adding anything to the page. Everything here lives in `style.css` (tokens and shared parts),
`icons.js` (the icons), `recordings.css` (only what is special to the Packs page), `voices.css` (only what is special to
the voice parts, `voices.js`), `cutscenes.css` (the time line of the Cutscenes tab), `stage.css` (its 3D picture, the list of movements and the other tools at the marker, `stage.js`, `cuttools.js`),
`placepreview.css` (the small maps of places, `placepreview.js`) and `expansion.css` (the
Packs tab's "Expansion lines" page, `expansion.js`).

## The idea in three lines

- A calm work tool for a dark-fantasy game: warm "ink" darks and a "parchment" light theme, one crimson accent.
- Spoken lines are set like a script, in a book serif (Crimson Pro); everything you operate is in a clean sans
  (Source Sans 3); ids and keys are in a monospace (Source Code Pro). All three are bundled in `vendor/fonts`.
- Structure comes from type, spacing and hairlines, not from boxes. Colour is spent on meaning: crimson for the
  main action, the current tab and the selection; green / amber / orange-red only for "works", "check this", "error".

## Tokens (CSS custom properties on `:root`)

Always use the token, never a raw colour or size. Both themes set the same names: light in `:root`, dark in
`@media (prefers-color-scheme: dark)` and in `:root[data-theme="dark"]` (the toggle in the header).

| Group | Names | Use |
|---|---|---|
| Surfaces | `--bg` (recessed: header, side lists), `--surface` (work area), `--surface-2` (controls, raised boxes, pop-ups), `--surface-3` (tags, pressed), `--hover` (a see-through tint for hover, works on any surface) | |
| Lines | `--border`, `--border-strong` | hairlines between rows and sections; control borders |
| Text | `--text`, `--text-2` (secondary), `--text-3` (hints, meta) | all three reach 4.5:1 on `--bg`, `--surface` and `--surface-2` in both themes; on `--surface-3` use `--text-2` or darker |
| Accent | `--accent` (fills), `--accent-hover`, `--accent-ink` (crimson text or icon on a surface), `--accent-soft` (tint), `--accent-text` (text on a fill), `--sel` (selected row) | |
| Meaning | `--ok`, `--warn`, `--bad` and their `-soft` tints | only for real states |
| Characters | `--c-kliff`, `--c-oongka`, `--c-damian`, `--c-any`; set `data-who="Kliff"` (`Oongka`, `Damian`, `controlled`) on an element and use `var(--who)` | the small coloured mark next to who speaks |
| Type | `--font-sans`, `--font-serif`, `--font-mono`; sizes `--fs-xs` 11.5, `--fs-sm` 13, `--fs-md` 14.5 (body), `--fs-lg` 16, `--fs-xl` 20, `--fs-line` 16.5 (a spoken line) | |
| Space | `--sp-1`..`--sp-10` = 4, 8, 12, 16, 20, 24, 32, 40 px | gaps and padding come from this scale |
| Shape | `--r-sm` 4 (tags), `--r-md` 6 (buttons, fields), `--r-lg` 10 (pop-ups, panels), `--r-full`; heights `--h-sm` 26, `--h-md` 32, `--h-lg` 38 | |
| Depth | `--shadow-1` (a primary button), `--shadow-pop` (dropdowns, help, floating map controls), `--shadow-overlay` (drawer, dialogs, tour, toasts), `--scrim` | nothing that sits in the page gets a shadow |
| Motion | `--t-fast` .12s, `--t-med` .22s, `--ease` | all motion is switched off by `prefers-reduced-motion` |

Older names (`--panel`, `--panel2`, `--line`, `--muted`, `--faint`, `--accent-weak`...) still resolve to the new ones
so nothing breaks; do not use them in new code.

Type scale in use: page title serif 28 (`.page-head h1`), editor title serif 27, section title serif 19
(`.card > h3`), list title serif 19 (`.list-title h2`), body sans 14.5, meta 13, eyebrow 11.5 uppercase
(`.eyebrow`, and `h4` in filters, the detail panel and the drawer). Weights: 400 text, 550 buttons and tabs,
600 names and labels, 650 strong.

## Shared parts (use these; do not restyle them locally)

- **Buttons** `.btn` (secondary) · `.btn.primary` (one main action per area) · `.btn.ghost` (quiet, tool bars,
  "Not now") · `.btn.danger` (combine with `.ghost` for Delete) · `.btn.sm` · `.btn.icon` (square, icon only:
  give it `title` and `aria-label`) · `.btn.play` (the round listen button) · `.btn.on` (a pressed toggle).
  A label with an icon: `<button class="btn"><Icon name="plus" />Add a line</button>`; no "+" or arrows typed
  into labels.
- **Icons** `<Icon name="…" />` in Vue templates, `CDBIcons.el('…')` in plain scripts. 24-grid line icons,
  16 px in buttons (14 in `.sm`). The set is in `icons.js`; add new ones there in the same style. No emoji or
  Unicode symbols as icons.
- **Fields** plain `input`, `select`, `textarea` are styled globally (32 px, focus ring). Label + control:
  `<label class="field"><span>Label</span><input …></label>`; a search box with the magnifier:
  `<div class="searchfield"><Icon name="search" /><input type="search"></div>`; an on/off checkbox:
  `<input type="checkbox" class="switch">`. Labels are sentence case, no colons.
- **Lists** side lists: `.clist` > `.head` (with `.list-title`) + `.items` > `.citem` (`.n` name, `.sub` meta
  line, `.tag` for a pack). Dense rows: `.row` (Lines). Rows truncate with an ellipsis and carry the full text in
  `title`. Hover uses `--hover`, selection uses `--sel` plus the 2 px crimson bar.
- **Editor pages** `.editor` gives one centred column (max 1080 px). Inside: `.title` (big serif name, then the
  switch, pack and `.saved` status), `.summary` (the rule in words, serif italic), then sections `.card` with an
  `h3` title (`.small` after the title for its short subtitle, `.sec-actions` for its buttons), and
  `.doc-actions` at the end (sticks to the bottom). Sections are separated by hairlines, not boxes.
- **Help text** keep it quiet: `.hint` (or `.small.faint`) for a one-line explanation under a field; `<Help k="…" />`
  for a "?" pop-up (texts in `tour.js` `HELP`); `.plain` for a sentence that spells out a rule in words.
- **Notices** `.note` only when something needs attention: plain `.note` = check this (amber), `.note.bad` =
  error, `.note.ok` = done, `.note.info` = neutral status (no tint). The icon comes from the class. Never use a
  notice for an ordinary explanation.
- **Tags** `.chip` (neutral), `.chip.own` (the owner's own recording), `.chip.main` (green), `.tag` (outlined,
  e.g. a pack), `.kchip` inside pickers (`.kp-box`, `.kp-drop`, `.kp-item`).
- **Dialogs** side panel `.drawer` > `.drawer-head` + `.drawer-body`; centred `.modal` > `header` + `.body`;
  `.scrim` behind both; `.toast` (bottom centre). Escape closes them.
- **States** `.empty` (icon + one or two sentences; the icon follows the place it is in), `.loading` (spinner),
  `.state` (a full-page problem: serif title, `.note.bad`, one primary button).
- **Read only** (a dialogue or rotation of the Original Pack without author mode): wrap the editable parts in
  `<fieldset class="ro-set" :disabled="ro">` (it keeps the layout; keep play buttons outside it so listening still
  works) and open the editor with a `.note.info.ro-note` that has the "Make my own copy" button.
- **Kept, not used** `.kept.on` shows a part quieter that is kept for later (a dialogue's own "Only if…" while no row of
  its rotation keeps it). A dialogue in a rotation: the `.inrot` box in "When does it start" says, per rotation, how it
  plays there (`.inrot-role`, worked out live from its start: first at its particular moment, at its own moment, or a
  backup; web tool 0.8.0) - its start, chance and "how often" always count, so they are never quieter. Its Priority box
  gets a frame (`.field.prio.counts`: it decides among the rotation's backups). A rotation whose whole pack row raises
  that priority says so under the box in plain text (`.raised`). On the Rotations tab each member row says its part in
  one quiet line (`.mrole`).
- **A condition inside another's row**: a condition with `partOf` in triggers.json goes in the `SpecField` slot of the
  one it names (the tick "watched to the end" in "The Visione memory just watched is"), never on its own; one with
  `needs` is offered only when `condOffered` (the plugin last seen lists the word).
- **Custom lines** among the game lines: `.chip.custom` ("Custom", quiet and outlined) followed by a `.tag` with the pack
  name. A segmented choice in the filters: `.quick.src` (one row).
- **Members of any kind** `.member.any`: number, the kind's icon (or the play button for a line), the text, the tools.
  Something about one member that needs attention goes on its row as `.mwarn` (the `alert` icon in `--warn`, one short
  line, a "change it" link), with the full sentence as a `.note` above the members (`.note.shutout`: a member that shuts
  the others out of its rotation, web tool 0.6.11).
- **Small dialog** `.modal.dialog` for one question or a short result (adding a pack: replace or keep both).
- **Pick one** `S.choose = {title, intro, items, newLabel, onPick}` opens `ChooseDialog` (`.modal.dialog.choose`, rows
  `.choose-row`, the "new" row first): a dialogue or rotation to add a line to, or a new one. Do not build another.
- **Words for the things** line, game line, custom line, dialogue, rotation, pack, drawn area; "record" and "upload"
  are actions, never the name of a line. A dialogue is one or more lines plus when it plays: one line that plays by
  itself is a dialogue with one line, never a "remark" ("everyday remark" is a kind of game line). The game's own
  talking is "the game's own talk", never "dialogue". Each list page opens with one `.pagedef` sentence that says what its thing is.
- **Where a line is used** `<LineUse :line="…" />` (the shape from `lineRefOfRec` / `lineRefOfItem`): "Used in …" with
  links, or "Not used yet — a line plays only inside a dialogue or a rotation". Put the three actions next to it
  ("Add to a dialogue…", "Make it a dialogue of its own", "Add to a rotation…").
- **Grouped lists** `.groupname.eyebrow` (with `.gcount`) between groups of `.citem`s; "Group by pack" is a `.groupby`
  checkbox. The pack of an item is a `.tag` in its `.sub` line (left out while grouped).
- **The game's value** `.ingame` under a setting when the game uses another value than the web tool's.
- **Several of a fixed list** (weather kinds, parts of the day, stages of the body temperature) `ChoiceChips`: one
  `.quick.chips` toggle per option, a part of the day with its hours in `small`, what an option means in its `title`, and
  one `Help` for the whole list (`CHOICE_HELP`); a `choices` field of triggers.json gets it through `SpecField`. Stage
  names in a sentence go in curly quotes, as in: When the body temperature reaches “frozen solid” or “freezing”.
- **A window on the game's clock** `TimeWindow`: two short 24-hour text fields (not `type="time"`, which shows AM/PM in
  some languages), the meaning in a `.plain` sentence ("From 21:00, past midnight, until 04:00."), a mistyped time in
  `.err`.

- **Sections inside one page** `.vtabs` (a row of quiet tabs with an icon, the current one underlined in crimson; icons
  drop below 820 px). Used by the Voices part of the Packs tab; do not use `.quick` for page sections (it is for choices).
- **Any sound by its address** `<PreviewButton :url :pid />` (a voice's sample, a take): the same round listen button and
  the same one-at-a-time player as `PlayButton`.
- **Voice parts** (`voices.js`): `VoiceChoice` (the chosen voice: a monogram, its name, a chevron, its sample; opens
  `VoicePickDialog` through `V.pick`), `VoiceSliders` (only the settings the model takes, with ElevenLabs' names, the two
  ends in words and one plain hint under each; Eleven v3's stability as three stops), `VoiceGen` (the text on a raised
  sheet in the book serif, the cost and **Generate** right under it, the settings beside it, the takes below; `compact`
  stacks it for a drawer). Words to speak go in `TagText` (a textarea that offers the audio tags by the cursor when `[`
  is typed; `speaker` puts that character's tags first) and the tags under it in `TagRow` (`.vtag.mine` solid for the
  owner's own, "N more", then `.vtag.starter` dashed and quieter). A take row is `.vtake`; a written line without a voice shows `.recp-novoice` with its two ways
  to get one. The line's voice panel is a wide drawer (`.drawer.vdrawer`).
- **Panels that sit beside a list** lay themselves out by their own width with container queries (`container-type:
  inline-size` on the card or drawer body), not by the window's: the Packs list takes room the window size does not show.
- **Places on a small map** (`placepreview.js`): a place or drawn-area field of triggers.json gets `PlaceField` through
  `SpecField` (the picker with its `PlacePreview` beside it, above it when narrow, so the open list never covers it);
  `PlayWhere` is the "Where this can play" section. On the map picture (parchment and sea in both themes) shapes use
  `--map-pick` (picked, crimson fill), `--map-ink` (hatched: "inside none of these"; outline only: the place under the
  mouse) and `--map-ok` (where it can play); names on the map use the page's text colours with a halo, like the Map page.
  A click opens the Map tab there with the same shapes (`S.mapShow`, "Hide" on the map).
- **Catalogue pickers** (`KeyPicker`, `BossPicker`; web tool 0.6.9): the open list (`.kp-drop.kp-panes`) loads 60 at a
  time as it is scrolled or arrowed past its end (`.kp-more` "Loading more…"), with the count on top (`.kp-count`); never
  "type to see more". Each row carries one short hint (`.kp-desc`; a memory's first two lines as `.kp-said`, a line found
  by its words with them in `mark`). The details panel `.kp-info` sits beside the list, below it when the picker is under
  600 px (a container query on the drop); a picked chip's `.kchip-info` button ("About", "What's said" for a memory) opens
  the same as `.kp-card` under the field. The list hangs from `.kp-anchor`, so it opens right under the field. A place
  picker has no panel of its own: its `PlacePreview` beside it is that (`:info="false"`).
  A quest picker with parts of quests (`parts`, triggers.json) puts them after its quests under the heading `.kp-sep`,
  each row `.kp-part` (a step also `.kp-nested`); their chips follow the quests' chips with `.kchip.part`.
- **What one catalogue entry is about** `<CatInfo :type :k />`: title, where it is, then by type (a memory's lines, a
  quest's missions and steps, a mission's quest, "what to do" and the steps around it with this one marked, a knowledge
  entry's text, a place on its small map, a boss's region and the step that counts). Use it wherever an entry needs
  explaining; do not build another.
- **What is said in a memory** `<SaidList :said />` (`.said`): set like a script, the speaker's name only where the
  speaker changes, the lines in the book serif; Kliff, Damiane and Oongka carry their colour mark (a line all three have
  a voice for is said by whoever is played: `data-who="controlled"`). Under 340 px of room the name goes above the line.
- **Read-along in the editor** `.memsaid`: a closed `<details>` in the Lines part with the picked memories' `CatInfo`,
  for writing reactions; it opens only when asked.
- **The name and logo** (0.4.0): the header shows the Crimson Dialogue wordmark (`img/logo.png`, 40 px high; a deeper
  gold on the light theme through a CSS filter, the gold as it is on the dark one) and, below 1000 px, only the emblem
  (`img/emblem_64.png`); the emblem is the page's icon. Text calls the mod "Crimson Dialogue", the web tool "Crimson
  Dialogue Studio", the read-only packs that come with it "the Original Pack" (its tier is still `cdbanter` inside). While
  it is not installed, a `.note.banner.noorig` on top of every page (not the Packs tab, whose list has `.note.noorig-pack`)
  and a `.tour-note` on the tour's first step say so, in one sentence kept in `ORIGINAL_MISSING`.
- **A custom line's words where they are shown** `<LineText :rec :ro :empty :fallback />` (`.ltext`): the words, then a
  quiet pencil (`.ltext-edit`) that turns them into a field (`.ltext-in`, in the same font); Enter or leaving it saves,
  Esc puts them back. Use it wherever a custom line's words are shown (a dialogue's line, a rotation's row, the Lines
  tab's panel); rows that can be dragged stop being draggable while `S.lineEditing` is set.
- **Writing a line from a search** a line search that finds nothing shows `.writenew` ("Write a new line: “…”") in its
  empty state, and `.writenew-q` ("Write a new line") sits in its search bar; both open the Write a line window
  (`S.writeLine` with `caption`, `speaker`, `pack`, `onDone`, `doneText`), and `onDone` puts the new line where the line
  was being added.
- **Lines only in the expansion** (“Charting the Unknown”, CONTRACT.md 6p): one badge everywhere, `<ExpBadge />`
  (`.chip.exp`, the `alert` icon in `--warn`, the word “Expansion”, `EXP_TIP` as its `title`): a search row, a line's
  details, a dialogue's line, a rotation's row. A list row gets `.expmark` (the count; a click opens the Expansion lines
  page on that item), an editor one `.note.expnote` with “Replace with new voice lines…”. Adding one shows a toast with
  `toast(msg, 'warn')` (`.toast.warn`: the `alert` icon in `--toast-warn`); it never stops anything. “Base game only” is
  the `.basegame` switch in a line search's bar, kept in the studio's settings. Say it with the same words
  (`EXP_TIP`, `expCountText`); never call the expansion “DLC”.
- **The Expansion lines page** (`ExpansionReview`, `.expreview`): each place set like a script (`.exp-ctx` lines around
  it, quiet; `.exp-line` the expansion's line with its badge), grouped by dialogue or rotation (`.exp-group`); making a
  take uses `TagText` and `TagRow`, takes are `.exp-take` rows (a radio to pick before “Swap in”; after a swap, “Use this
  take” / “In use”). A swap shows `.exp-was` and `.exp-now` side by side (stacked when narrow). It lays itself out by its
  own width, and below 640 px the Packs tab gives it the whole width (`.exp-back` leads back to the packs).
- **Words for ElevenLabs** its own control names (Stability, Similarity, Style exaggeration, Speaker boost, Voice Library,
  audio tags) are fine with a plain hint under each; its "API key" is just "key" here (the page never says "API").

## Checking a change in a browser

Never against the owner's data or port 8765. Copy `studio\data` (without `studio.db`) to a temporary folder, point its
`settings.json` game, bridge and mod-package folders and `recordings\options.json` mods folder at temporary folders, and
run `python studio.py --data <copy> --db studio\data\studio.db --port 8793 --no-browser --keys <temp>` from `studio\`
(the page files are read per request, so edits show at once). The first start moves the copy into packs. Screenshots with
Playwright using the installed Edge (`chromium.launch(channel="msedge")`) at 1440, 1024 and 768 px in both themes; game
voice lines cannot play there (no game archive), recorded lines can.

## Rules

1. One primary button per area. Secondary actions are `.btn`, rare or destructive ones `.btn.ghost`.
2. Crimson is for action and selection. Do not use it for decoration, headings or tags.
3. Hierarchy from type and space: section title (serif) > label (600) > text > hint (`--text-3`). No bold
   labels with colons, no coloured boxes for help, no cards inside cards.
4. Long names never break the layout: `min-width: 0` on grid/flex children, `.ellip` or `-webkit-line-clamp`, full
   text in `title`.
5. Every interactive element shows `:focus-visible` (global outline, or the field ring). Icon-only buttons have
   `aria-label`.
6. Widths: designed for 1920 to 1024 px, usable at 768 px. Breakpoints in `style.css`: 1440, 1279, 1100, 999, 820.
   Check new parts at 1024 and 768 in both themes.
7. Pop-ups that can sit near an edge or inside a scrolling part are placed with `position: fixed` and kept inside
   the window (see `Help` in `tour.js`).
8. Wording stays in everyday words; no "not working yet" notices.
