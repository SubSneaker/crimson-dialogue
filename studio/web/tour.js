/* Crimson Dialogue Studio: "what is this?" help and the guided tour. Loaded last; it also mounts the page. */
'use strict';

// ------------------------------------------------------------------ short explanations where a word first appears
const HELP = {
  cutsave: 'Everything is kept the moment you make it; there is no save button. It goes into the pack named here: your lines as dialogues, your changes to the cutscene as a list that belongs to the pack. So it is switched on or off with that pack and goes along when you share it. The list “What you made here” shows all of it, with a pencil to change something and a bin to take it back. The game’s own files are never changed. To see it in the game, close the game, press Install, then Mount in the mod manager.',
  cutplay: 'A test in the running game, for looking at a cutscene without playing up to it. The game itself starts it, as it starts a memory. From then on the game does not save, and what you do is lost, until you load a save. The Studio copies your saves first (it only reads them). Loading does not take back an achievement you earn meanwhile. The game plays what it was started with: changes to a cutscene and custom lines have to be installed and mounted before.',
  line: 'A line is one sentence one character says. A game line is one of the game\'s own voice lines; a custom line is one you uploaded into a pack, or one that came with a pack. A line never plays on its own: it plays in a dialogue or in a rotation. A dialogue is one or more lines plus when it plays, so a single line that should play by itself (say only at night) is a dialogue with one line.',
  pack: 'A pack is where things are saved: custom lines, dialogues, rotations and drawn areas (story, road chatter, jokes…); each one shows the pack it is “Saved in”. Game lines are not saved in packs, they are already in the game: use them in a dialogue or a rotation. Switch a whole pack on or off on the Packs tab: a pack that is off sends nothing to the game. Share a pack as one .zip file, or add one someone else made. The packs of the Crimson Dialogue Original Pack can be used but not changed; everything you make goes into a pack of yours, “My lines” unless you pick another.',
  start: 'The start is the event that gives a dialogue its chance: a fight begins, a cutscene ends, someone says something, or simply some time has passed. A condition (“Only if…”) never starts anything; it is checked at that moment, and the dialogue stays quiet when it does not hold. A dialogue can have more than one start; any of them can play it.',
  onlyif: 'What must be true at the moment the start comes. All of it must hold. “Only during these scenes of the game” ties a dialogue to one cutscene, fight or talk; “While these quests are in progress” covers everything until the quest is done, also the boss fight at its end. In a rotation these conditions count only when its row there says “Its own conditions count too”; the rotation’s own “Only if…” counts as well.',
  rotation: 'A rotation holds dialogues, single lines and whole packs that take turns under one shared rule. Each time its moment comes (say every 8 to 15 minutes), one of them plays, so twenty lines do not talk over each other. A dialogue you start by hand, or with the same start as the rotation, waits for its turn. One with another start plays at its own moment, with the rotation’s conditions on top. One made for a particular moment (one Visione memory, one place…) goes first at that moment. Chance and “how often” of each count too.',
  member: '“Only when…” on a row gives it conditions of its own in this rotation, checked after the rotation’s. There you also decide whether the conditions set inside the dialogue count here, and whether it keeps that person’s other lines quiet while it can play. When the rotation’s conditions and the row’s can never be true together, the row says so: it would never play.',
  area: 'A drawn area is a place you mark yourself on the map: a circle, a rectangle, a triangle, any shape with corners, or a freehand lasso. Give it a name and use it in any number of dialogues: “entering a drawn area”, “leaving a drawn area”, or the condition “inside / not inside”.',
  weather: 'The weather in the game is a set of kinds that can hold at once, like rain, clouds and wind. “Dry” means no rain or snow is falling; the game calls it Sunny, also at night and under clouds, fog or wind. A kind counts once it has held for 5 seconds, and is over once it has been gone for 5 seconds, so a flicker starts nothing.',
  daytime: 'The game’s own clock, not your computer’s. It runs much faster than real time: a whole day takes about 105 minutes of play, and the night (21:00 to 03:00) passes twice as fast. Parts of the day: dawn 04:00 to 07:00, day 07:00 to 18:00, dusk 18:00 to 21:00, night 21:00 to 04:00. Some places have a fixed time of day of their own.',
  temperature: 'The body temperature of the character you are playing, in the game’s 7 stages: frozen solid, freezing, cold, normal, hot, overheating, on fire. The place, the time of day and the weather set where it is heading. Cold and hot make stamina drain faster; freezing, overheating, frozen solid and on fire also hurt. Clothes, food and potions are already counted by the game. An ice attack can freeze the character even in a warm place. A stage counts once it has held for 5 seconds, so a flicker starts nothing.',
  visione: 'A Visione memory is a scene from the past the game plays when you use a Visione chip (or a memory from the Visione’s own list). While one plays, nothing starts by itself and a dialogue in progress is cut off, just as in a cutscene. “After watching a Visione memory” starts a dialogue once it is over, right away, ahead of the usual gap between dialogues: for any memory, or only for the ones you pick, and if you like only when it was watched to the end. The plugin judges that itself: a memory whose line was cut off as it ended, of which under half the lines were said, or that lasted under 3 seconds counts as skipped. The game does not keep which memories you have watched, so there is no condition for that; “The player knows these entries” with a memory’s knowledge entry (Memory Fragments) means you have found that memory.',
  scene: 'A scene is one piece of the story as the game runs it: a cutscene, a fight, a talk, or a cutscene together with the fight that follows it. The list has the more than 1,300 scenes in which someone speaks, fights or a cutscene plays; the thousands of entries that only put animals and passers-by into the world are left out. A dialogue bound to a scene plays while it runs where you are, and for half a minute of play after it. While a cutscene plays nothing of yours starts, except a dialogue made for it (“During a cutscene”, experimental); everything else waits for the part you play. To play something right after one of its cutscenes, use the start “When a cutscene ends”. Fighting a boss again runs the same scene as the first time, so it counts there too; add “These bosses are not beaten yet” if you want only the first fight.',
  boss: 'The game keeps no list of beaten bosses. It marks a defeat by finishing one step of the boss’s quest (“Defeat Saigord the Staglord”), and Crimson Dialogue checks that step; the list says which one counts. A boss fought twice (Myurdin, Ludvig, Bastier, Kutum…) lets you pick the first or the later fight; the Lunar Reapers count once all three are beaten, or pick one of them. A few say why they are less certain: “counts when the whole mission ends” (the game marks no step for the fight itself, so it counts once the mission is done, a little after the fight) or “its camp can be retaken” (the enemy can take the camp back, and the fight can come again). The game keeps no record of three of them at all, so those cannot be picked. This was read from the game’s data; it has not been watched in the game yet.',
  story: 'The story window says when in the story a dialogue may play: after one quest is finished and before another one is. Leave both empty for “any time”.',
  flag: 'A flag is a name you make up (like met_the_hermit) that is either on or off. A dialogue can switch flags on or off when it has finished; other dialogues can require a flag to be on or off. Flags are remembered per playthrough, and you can flip them by hand in the game panel.',
  tags: 'Audio tags are short directions in square brackets, like [calm], [whispers] or [pause], put where the delivery should change. Eleven v4 and Eleven v3 follow them; the other models do not, so they are offered only for those two. The tags you write most are offered first, those you use for the character you are making before the rest; type [ in the text to pick one. The caption never shows them.',
  credits: 'ElevenLabs counts what you make in credits: about one per character of text for most models, half for the quick ones. Your plan gives a number each month. The studio shows the cost before you make anything and what is left after; a take you already made is played again for free.',
  hold: 'While the game is paused, in a menu, on the map or loading, the plugin waits with it: the clocks of the dialogues that start by themselves stand still, nothing new starts, and a dialogue in progress says its next line only when the game goes on. The line that was being said is left to the game, which finishes it after the pause like its own lines. Each next line also waits until the game has finished the one before. The same happens while the game talks itself: a cutscene, a scripted scene or talk, talking with someone, a quest talk, inspecting something, a story line, or watching a Visione memory. The dialogue then goes on once the game is quiet again and the quiet time after the game talked has passed; a line the scene cut short is said again. Chatter of passers-by holds nothing.',
  branch: 'A branch splits a dialogue into ways, side by side. When the dialogue gets there, the first way whose condition holds plays its lines (“If Oongka is with you”, “Otherwise, if Damiane is with you”…), then the dialogue continues below the branch. “Otherwise” plays when none of them holds; without it you pick what happens then: stop the dialogue, or carry on. A way can hold lines and more branches. A single line can also play only if something holds (the funnel on its row): it is skipped otherwise, and also when its speaker is not with you. A line that always plays (no “Only if…”, outside every branch) needs its speaker: the dialogue starts by itself only with them there, and when they are away it stops at that line.',
  variable: 'A variable is a name you make up (like times_annoyed or mood) that holds a number, a word or yes, remembered per playthrough by the plugin, never in your saves. A dialogue can set it, add to it or clear it when it has played, and a line when it is said. Lines, branches and dialogues can look at it: “is 3”, “is at least 2”, “is not angry”, “has a value”… A variable that was never set has no value, and counts as 0 when compared with a number. Flags are variables too: a flag switched on holds yes, switched off has no value. “This dialogue has played … times before” counts the times it played to the end in this playthrough, so the third time is “exactly 2 times before”.',
  playthrough: 'A playthrough is one run of the story. All your saves of the same run belong to one playthrough. The plugin remembers per playthrough what already played and which flags are on, in its own folder next to the game (never in your saves). Starting a new game starts a fresh memory.',
};
// The pop-up is placed on the page itself (fixed), next to its "?", and kept inside the window: inside a scrolling
// part or near the right edge it used to be cut off. Scrolling or resizing closes it.
const Help = {
  props: { k: String },
  setup(p) {
    const open = ref(false), el = ref(null), pop = ref(null), pos = reactive({ left: 0, top: 0 });
    const close = (e) => { if (el.value && !el.value.contains(e.target)) open.value = false; };
    const shut = () => { open.value = false; };
    const onKey = (e) => { if (e.key === 'Escape') { e.stopPropagation(); open.value = false; } };
    function place() {
      const b = el.value?.getBoundingClientRect(); if (!b) return;
      const w = pop.value?.offsetWidth || 320, h = pop.value?.offsetHeight || 120, vw = window.innerWidth, vh = window.innerHeight;
      let left = b.left - 8, top = b.bottom + 8;
      if (left + w > vw - 8) left = Math.max(8, vw - w - 8);
      if (top + h > vh - 8) top = Math.max(8, b.top - h - 8);
      pos.left = left; pos.top = top;
    }
    function listen(on) {
      const f = on ? 'addEventListener' : 'removeEventListener';
      document[f]('mousedown', close); document[f]('keydown', onKey, true); window[f]('scroll', shut, true); window[f]('resize', shut);
    }
    watch(open, (v) => { if (v) { place(); nextTick(place); setTimeout(() => listen(true), 0); } else listen(false); });
    onBeforeUnmount(() => listen(false));
    return { open, el, pop, pos, text: computed(() => HELP[p.k] || '') };
  },
  template: `<span class="help" ref="el"><button type="button" class="helpbtn" @click.stop.prevent="open = !open" :aria-expanded="open" :title="'What is this?'" aria-label="What is this?">?</button>
    <span class="helppop" ref="pop" v-if="open" role="note" :style="{left: pos.left + 'px', top: pos.top + 'px'}">{{ text }}</span></span>`,
};

// ------------------------------------------------------------------ the guided tour
// Each step: where to go (tab, game panel open or not), what to point at (a CSS selector; none = in the middle),
// a title and two or three plain sentences. The jobs that need more than that ("after a cutscene"…) have guides of
// their own (guides.js), shown by the same card; the tour ends by naming them.
const TOUR = [
  { title: 'Welcome to Crimson Dialogue Studio', text: 'Here you write spoken dialogues for Kliff, Oongka and Damiane and send them to the game. Four things fit together: lines, dialogues, rotations and packs. This tour shows them in that order. “Help” at the top brings it back.' },
  { tab: 'lines', sel: '.searchbar .q', title: 'Lines', text: 'A line is one sentence one character says. Game lines are the game\'s own; custom lines are ones you or a pack added. Type a few words to find one; the round button plays it.' },
  { tab: 'lines', sel: '.filters | .filters-toggle', title: 'Narrowing the list', text: 'By source (the game\'s, the Original Pack\'s, yours), by who speaks, by the kind of line (greetings, fight shouts, replies…) or by where it comes from in the game.' },
  { tab: 'lines', sel: '.browser .detail', title: 'A line never plays on its own', text: 'It plays inside a dialogue or a rotation. The picked line says where it is used and has a button for each way: add it to a dialogue, add it to a rotation, or make it a dialogue of its own.' },
  { tab: 'conversations', sel: '[data-tour=steps]', title: 'Dialogues', text: 'One or more lines in order. “Add a line” searches all lines; “Write a line” makes a new one here. A branch splits the dialogue into ways, for example one for when Oongka is with you. Listen to all of it before the game does.' },
  { tab: 'conversations', sel: '[data-tour=when]', title: 'The start: what sets it off', text: 'Something happens in the game and the dialogue gets its chance: entering a place, a fight, a cutscene ending, someone saying something… For a line that needs no occasion, pick “Now and then, anywhere” or put it in a rotation.' },
  { tab: 'conversations', sel: '[data-tour=onlyif]', title: 'Only if…: what must be true then', text: 'Checked at that moment: who is with the player, where in the story you are, which scene or fight is running, the place, the time of day, the weather. Leave a part empty when it does not matter.' },
  { tab: 'conversations', sel: '[data-tour=often]', title: 'How likely, how often', text: 'The chance that it plays, and whether it may play once per playthrough, a few times, or every time its moment comes.' },
  { tab: 'rotations', sel: '[data-tour=members]', title: 'Rotations: taking turns', text: 'Dialogues and lines that may come up any time share one timer here, or they pile up. Each time the rotation\'s moment comes, one of them plays. A row can have conditions of its own, and says so when it can never play.' },
  { tab: 'packs', pack: true, fit: true, sel: '[data-tour=fit]', title: 'Packs hold it all', text: 'Lines, dialogues, rotations and drawn areas are saved in packs. Switch a whole pack on or off, or share it as one file. The Original Pack cannot be changed, but anything in it can be copied into yours.' },
  { tab: 'packs', sel: '[data-tour=install]', title: 'Into the game', text: 'Words and rules reach the game by themselves. New voices need this: close the game, open “Install into the game”, install, then press Mount in the mod manager.' },
  { tab: 'packs', sel: '[data-tour=voices]', title: 'Voices', text: 'Make voices with your own ElevenLabs account, give each character one, or copy a voice from the game\'s own lines. Your own sound files go straight into a pack instead.' },
  { tab: 'map', sel: '[data-tour=map-tools]', title: 'The map', text: 'Mark a place with a circle, a rectangle or any shape, then use it as a start (“Entering a drawn area”) or as a condition. With the game running, a green dot shows where you stand.' },
  { tab: 'cutscenes', sel: '[data-tour=cut-find]', title: 'Cutscenes (experimental)', text: 'Open a cutscene of the game on a time line, let your characters speak or think while it plays, or change the cutscene itself, with a simple 3D picture of it. It is an experiment: nobody can promise that the game plays every change as you mean it.' },
  { tab: 'conversations', game: true, sel: '.drawer', title: 'The game panel', text: 'What the game sees right now, what is waiting and why, what each playthrough remembers, and the plugin\'s settings. The button at the top right opens it.' },
  { title: 'In the game: the END key', text: 'END opens the mod\'s menu in the game. Its page Now says what is waiting and why; on the page Dialogues, Insert acts as if a dialogue\'s moment had just come.' },
  { sel: '[data-tour=tour-button]', title: 'That is all', text: 'Everything is saved as you type. Under “Help” are short guides for the things people ask about most: after a cutscene, only in one fight, answering people, rotations and voices. The small “?” marks explain single words.' },
];
const tourSteps = () => (S.tour.guide ? GUIDES[S.tour.guide].steps : TOUR.filter(x => x.tab !== 'cutscenes' || cutsOn()));
function startTour(guide) { S.tour.i = 0; S.tour.guide = typeof guide === 'string' ? guide : ''; S.tour.on = true; }
async function endTour() {
  const whole = !S.tour.guide;
  S.tour.on = false; S.gameOpen = false;
  if (whole && S.info && !S.info.settings.tourSeen) {     // the first start: what is new is no news to someone new
    try { const d = await api('PUT', '/api/settings', { tourSeen: true, newsSeen: NEWS.version }); S.info.settings = d.settings; } catch (e) { /* asked again next time */ }
  }
}
const Tour = {
  setup() {
    const box = reactive({ hole: null, card: { left: 0, top: 0 } });
    const cardEl = ref(null);
    let raf = 0, alive = true, scrolledFor = -1, toTop = -1;
    const steps = computed(tourSteps), step = computed(() => steps.value[S.tour.i] || steps.value[0]);
    function go(i) {
      S.tour.i = Math.max(0, Math.min(steps.value.length - 1, i));
      const st = step.value;
      if (st.tab && S.tab !== st.tab) S.tab = st.tab;
      S.gameOpen = !!st.game;
      // one with something in it, when nothing is open (or only an empty rotation: its rows are what the guide is about)
      if (st.tab === 'conversations' && !S.activeConv && S.convs.length) S.activeConv = (S.convs.find(c => c.steps?.length) || S.convs[0]).id;
      if (st.tab === 'rotations' && S.rotations.length && !S.rotations.find(r => r.id === S.activeRotation)?.members?.length)
        S.activeRotation = (S.rotations.find(r => r.members?.length) || S.rotations.find(r => r.id === S.activeRotation) || S.rotations[0]).id;
      if (st.pack) S.packFocus = { pack: S.defaultPack, keep: true };   // a pack of yours, with its lines
      if (st.voices) S.packFocus = { pack: '#voices', vtab: st.voices };
      if (st.fit) S.packFit = true;                                        // the panel it explains, open
    }
    function place() {
      if (!alive) return;
      // "a | b": the first of them that is on screen (a narrow window folds the filters behind a button)
      const st = step.value;
      const el = st.sel ? st.sel.split('|').map(x => document.querySelector(x.trim())).find(e => e && e.offsetWidth > 0 && e.offsetHeight > 0) || null : null;
      const vw = window.innerWidth, vh = window.innerHeight;
      const cw = cardEl.value?.offsetWidth || 380, ch = cardEl.value?.offsetHeight || 200;
      if (el) { // bring it into view when the step starts, and again whenever it is completely out of sight
        const r0 = el.getBoundingClientRect();
        const away = r0.bottom < 48 || r0.top > vh;
        if ((scrolledFor !== S.tour.i && (r0.top < 48 || r0.bottom > vh)) || away) el.scrollIntoView({ block: r0.height > vh * 0.5 ? 'start' : 'center' });
        scrolledFor = S.tour.i;
      }
      if (el) {
        const r = el.getBoundingClientRect(), pad = 6;
        // the part as far as it is on screen
        const t0 = Math.max(4, r.top - pad), b0 = Math.min(vh - 4, r.bottom + pad);
        const hole = { left: Math.max(4, r.left - pad), top: t0, width: Math.min(vw - 8, r.width + pad * 2), height: Math.max(0, b0 - t0) };
        // beside the highlighted part when there is room, else below or above it. A part too tall for that (a whole
        // page column) is pointed at by its top: the highlight ends above the card, so the card never covers it.
        let left, top;
        if (hole.left + hole.width + cw + 16 < vw) { left = hole.left + hole.width + 12; top = hole.top; }
        else if (hole.left - cw - 16 > 0) { left = hole.left - cw - 12; top = hole.top; }
        else if (hole.top + hole.height + ch + 16 < vh) { left = hole.left + 12; top = hole.top + hole.height + 12; }
        else if (hole.top - ch - 16 > 0) { left = hole.left + 12; top = hole.top - ch - 12; }
        else if (toTop !== S.tour.i) { toTop = S.tour.i; el.scrollIntoView({ block: 'start' }); return place(); }   // room below it, once
        else {
          hole.height = Math.max(48, vh - ch - 28 - hole.top);
          left = hole.left + 12; top = hole.top + hole.height + 12;
        }
        box.hole = hole;
        box.card = { left: Math.max(8, Math.min(vw - cw - 8, left)), top: Math.max(8, Math.min(vh - ch - 8, top)) };
      } else {
        box.hole = null;
        box.card = { left: vw / 2 - cw / 2, top: Math.max(40, vh / 2 - ch / 2) };
      }
    }
    function onKey(e) {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); endTour(); }
      else if (e.key === 'ArrowRight' || (e.key === 'Enter' && e.target.tagName !== 'BUTTON')) { e.preventDefault(); e.stopPropagation(); next(); }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); e.stopPropagation(); go(S.tour.i - 1); }
    }
    function next() { if (S.tour.i >= steps.value.length - 1) endTour(); else go(S.tour.i + 1); }
    // placed after every step change (the timer below only follows pages that move by themselves)
    watch(() => [S.tour.i, S.tab, S.gameOpen, S.packFocus], () => nextTick(() => { place(); nextTick(place); }));
    const onWin = () => place();
    window.addEventListener('resize', onWin); window.addEventListener('scroll', onWin, true);
    onBeforeUnmount(() => { window.removeEventListener('resize', onWin); window.removeEventListener('scroll', onWin, true); });
    onMounted(() => { go(S.tour.i); place(); raf = setInterval(place, 120); window.addEventListener('keydown', onKey, true); nextTick(() => cardEl.value?.querySelector('.primary')?.focus()); });
    onBeforeUnmount(() => { alive = false; clearInterval(raf); window.removeEventListener('keydown', onKey, true); });
    const missing = computed(() => step.value.sel && !box.hole);
    const guide = computed(() => (S.tour.guide ? GUIDES[S.tour.guide] : null));
    const again = () => { endTour(); openHelp(); };
    return { S, box, step, steps, guide, again, makeFromGuide, cardEl, go, next, endTour, missing, originalMissing, ORIGINAL_MISSING };
  },
  template: `<div class="tour" role="dialog" aria-modal="true" :aria-label="step.title">
    <div class="tour-shade" v-if="!box.hole"></div>
    <div class="tour-hole" v-else :style="{left: box.hole.left+'px', top: box.hole.top+'px', width: box.hole.width+'px', height: box.hole.height+'px'}"></div>
    <div class="tour-card" ref="cardEl" :style="{left: box.card.left+'px', top: box.card.top+'px'}">
      <div class="tour-progress" aria-hidden="true"><i :style="{width: ((S.tour.i + 1) / steps.length * 100) + '%'}"></i></div>
      <div class="tour-step">{{ guide ? guide.title + ' · ' : 'Step ' }}{{ S.tour.i + 1 }} of {{ steps.length }}</div>
      <h3>{{ step.title }}</h3>
      <p>{{ step.text }}</p>
      <div class="tour-demo" v-if="step.demo"><div class="tour-demo-head" v-if="step.demoHead"><span v-for="h in step.demoHead" :key="h">{{ h }}</span></div>
        <div v-for="d in step.demo" :key="d[0]"><span>{{ d[0] }}</span><b>{{ d[1] }}</b></div></div>
      <div class="tour-make" v-if="step.make"><button class="btn sm" @click="makeFromGuide(step.make)"><Icon name="plus" />Make this dialogue now</button><span class="small faint">with its start already picked</span></div>
      <p class="tour-note" v-if="!guide && S.tour.i === 0 && originalMissing()">{{ ORIGINAL_MISSING }}</p>
      <p class="small faint" v-if="missing">(This part shows once there is something in it, for example after you make your first dialogue.)</p>
      <div class="row-actions">
        <button class="btn ghost sm" @click="guide ? again() : endTour()">{{ guide ? 'Other guides' : 'Skip the tour' }}</button>
        <span class="spacer"></span>
        <button class="btn sm" @click="go(S.tour.i - 1)" :disabled="S.tour.i === 0"><Icon name="chevron-left" />Back</button>
        <button class="btn primary sm" @click="next">{{ S.tour.i === steps.length - 1 ? 'Finish' : 'Next' }}<Icon name="chevron-right" v-if="S.tour.i < steps.length - 1" /></button>
      </div>
    </div>
  </div>`,
};

// ------------------------------------------------------------------ mount
app.component('Icon', CDBIcon);
app.component('Help', Help);
app.component('AreaPicker', AreaPicker);
app.component('AreaShape', AreaShape);
app.component('SpecField', SpecField);
// the start "When someone says something" (heard.js)
for (const [name, c] of Object.entries({ VoicesPicker, HeardLinesPicker, JustHeard, WhoSelect, AddPerson })) app.component(name, c);
app.component('MapPage', MapPage);
app.component('RotationsPage', RotationsPage);
app.component('PacksPage', PacksPage);
app.component('LineUse', LineUse);
app.component('LineText', LineText);
// lines that play only if, branches and variables (branches.js, web tool 0.7.0)
for (const [name, c] of Object.entries({ StepList, CondBuilder, ChangeList, ListenAs, VariablesDrawer, SpeakerChecksLocked, WhenVarPlayed })) app.component(name, c);
// voices made with ElevenLabs (voices.js)
for (const [name, c] of Object.entries({ VoiceHub, VoiceGen, VoiceDrawer, MissingVoices, WriteLineDialog, VoicePickDialog,
  VoiceBrowser, VoiceChoice, VoiceSliders, PreviewButton, TagText, TagRow })) app.component(name, c);
// lines only in the expansion "Charting the Unknown" (expansion.js, CONTRACT.md 6p)
app.component('ExpBadge', ExpBadge);
app.component('ExpansionReview', ExpansionReview);
app.component('DialogueEditor', DialogueEditor);
app.component('OutlawReview', OutlawReview);
// one cutscene on a time line (cutscenes.js, stage.js, CONTRACT.md 6x to 6z)
app.component('CutscenesPage', CutscenesPage);
app.component('CutLineSelect', CutLineSelect);
app.component('Tour', Tour);
app.component('HelpHub', HelpHub);
app.component('GuideLink', GuideLink);
app.component('SoundSetup', SoundSetup);
app.component('SoundDialog', SoundDialog);
app.component('SoundNote', SoundNote);
app.mount('#app');
