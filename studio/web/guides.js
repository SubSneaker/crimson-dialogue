/* Crimson Dialogue Studio: the Help window ("How do I…?", the guided tour, what is new) and the short guides it opens.
   A guide is a few steps like the tour's (tour.js shows both): where to go, what to point at, a title, a few plain
   sentences, and sometimes a small picture of the fields as they should look (demo). The last step may make the dialogue
   the guide is about (make), so only its own part is left to pick. The labels quoted in “…” are the ones on the page;
   tests/test_guides.py checks that they exist. */
'use strict';

const ON_WHEN = { tab: 'conversations', sel: '[data-tour=when]' };
const ON_ONLYIF = { tab: 'conversations', sel: '[data-tour=onlyif]' };
const GUIDES = {
  starts: {
    icon: 'clock', title: 'Decide when a dialogue plays', sub: 'What a start does, and what a condition does',
    steps: [
      Object.assign({}, ON_WHEN, { title: 'The start is the signal', text: 'Something happens in the game, and the dialogue gets its chance at that moment. Pick the event under “What starts it”.',
        demo: [['A fight begins', 'A fight starts'], ['The quest log says it is done', 'A quest or mission is finished'], ['A cutscene is over', 'When a cutscene ends'], ['A soldier shouts', 'When someone says something'], ['Nothing special', 'Now and then, anywhere']], demoHead: ['What happens', 'The start to pick'] }),
      Object.assign({}, ON_ONLYIF, { title: '“Only if…” is checked at that moment', text: 'A condition never starts anything. When the signal comes, everything here must be true, or the dialogue stays quiet this time. So the event goes into the start, and “but only when Oongka is there, after that quest” goes here.' }),
      { tab: 'conversations', sel: '[data-tour=often]', title: 'Then the chance, then how often', text: 'Last, the dice: 30 means about one time in three. “Once per playthrough” suits a moment of the story, “As often as its moment comes” suits small talk.' },
      Object.assign({}, ON_WHEN, { title: 'More than one moment', text: '“+ Add another start…” gives a dialogue a second signal; either one can play it. The conditions below count for both.' }),
      { tab: 'conversations', game: true, sel: '.drawer', title: 'Why does it not play?', text: 'With the game running, this panel shows what the game sees and what is held back. In the game, END and then Now says the same.' },
    ],
  },
  cutscene: {
    icon: 'play', title: 'Play something right after a cutscene', sub: 'The characters react as soon as they can move again',
    steps: [
      Object.assign({}, ON_WHEN, { title: 'Pick the start “When a cutscene ends”', text: 'It is in the list under “Story, bosses, knowledge and Visione memories”. It plays your dialogue as soon as the game is quiet afterwards, also when the player skipped the cutscene. To speak while it still runs, there is a guide of its own under Help.',
        demo: [['What starts it', 'When a cutscene ends'], ['Cutscenes', 'the one it should follow']] }),
      Object.assign({}, ON_WHEN, { title: 'Pick which cutscene', text: 'Click into “Cutscenes” and type a quest, a name or words that are said in it. The easiest way: play up to it with this page open. “Just seen in your game” then lists the last ones, one click each. Left empty, it follows every cutscene.' }),
      { tab: 'conversations', sel: '[data-tour=steps]', title: 'Read it while you write', text: 'Once a cutscene is picked, “What happens in the cutscene it follows” opens above your lines: who is in it, and every line in order.' },
      Object.assign({}, ON_ONLYIF, { title: 'Usually nothing is needed here', text: 'The start already says when. The characters who speak must be with the player, or the dialogue stays quiet. If the same cutscene can come again, “Once per playthrough” below keeps it to the first time.',
        make: { name: 'After a cutscene', kind: 'cutscene_ended', say: 'Now pick the cutscene, then add its lines.' } }),
    ],
  },
  during: {
    icon: 'film', title: 'Speak during a cutscene', sub: 'Lines, thoughts and changes to it. Experimental',
    steps: [
      { tab: 'cutscenes', sel: '[data-tour=cut-find]', title: 'Open the cutscene', text: 'Type a quest, a name or words that are said in it. “Just seen in your game” lists the last ones you watched. It opens with a simple 3D picture and a time line: the shots, who says what and when, and the faces. The picture is made from your game’s own files, so the first time takes a few seconds.' },
      { tab: 'cutscenes', sel: '[data-tour=cut-marker] | [data-tour=cut-find]', title: 'Set the moment, then add a line', text: 'Click the time line, then “Say something here…” or “A thought here…”. It becomes an ordinary dialogue that can have conditions and more lines. “Listen from the marker” plays it together with the game’s own lines.' },
      { tab: 'cutscenes', sel: '[data-tour=cut-move] | [data-tour=cut-marker] | [data-tour=cut-find]', title: 'Change people and cameras', text: 'Choose somebody, then a face, another movement, another place, or whether they are seen at all. You see it in the picture first. “Yours” takes a movement from Mixamo or Blender (.fbx, .glb, .bvh). “A view of your own…” places the camera. You can also cut seconds out, add time, or click a shot or a line to change it.' },
      { tab: 'cutscenes', sel: '[data-tour=cut-changes] | [data-tour=cut-find]', title: 'What you made', text: 'All of it is in this list and kept at once, in the pack chosen at the top. The pencil opens a change again, the bin takes it out; so does the × on the time line. Ctrl+Z takes back your last step. Custom lines and changes to the cutscene need the game closed: press Install, then Mount in the mod manager.' },
      { tab: 'cutscenes', sel: '[data-tour=cut-play] | [data-tour=cut-find]', title: 'Look at it in the game', text: '“Play it in the game…” lets the running game play it right away, as a test. Save first: the game does not save during the test, and loading your save puts everything back. If it looks wrong, untick “Crimson Dialogue Cutscenes” in the mod manager.' },
    ],
  },
  scene: {
    icon: 'pin', title: 'Only in one scene or one fight', sub: 'What a scene is, and how to leave a boss fight out',
    steps: [
      { title: 'What is a scene?', text: 'One piece of the story as the game runs it: a cutscene, a fight, a talk, or a cutscene together with the fight that follows. A fight on the road that belongs to no story has no scene. Fighting a boss again runs the same scene as the first time.' },
      Object.assign({}, ON_WHEN, { title: 'First the signal', text: 'A scene is a condition, so the dialogue still needs a start: what should set it off while the scene runs. For shouts during the fight, take “Again and again during a fight”.',
        demo: [['What starts it', 'Again and again during a fight'], ['Only if', 'Only during these scenes of the game: the fight you mean']] }),
      Object.assign({}, ON_ONLYIF, { title: 'Then the scene', text: 'Choose “+ Add a condition…”, then “Only during these scenes of the game”. Search by quest, person or words. Each scene shows its cast, its place on the map and what is said. It still counts for half a minute after the scene is over.' }),
      Object.assign({}, ON_ONLYIF, { title: 'A whole quest, but not its boss fight', text: '“While these quests are in progress” covers everything until the quest is done, so a quest like “Defeat Bastier” includes the fight with him. To leave the fight out, draw an area around its place on the Map tab and add “The player is inside none of these drawn areas”.',
        make: { name: 'Only in one scene', kind: 'in_combat', cond: 'duringScenes', say: 'Now pick the scene under “Only if…”, then add its lines.' } }),
    ],
  },
  answer: {
    icon: 'chat', title: 'Answer what someone says', sub: 'React to a shout or a word in passing, or let them speak too',
    steps: [
      Object.assign({}, ON_WHEN, { title: 'Pick the start “When someone says something”', text: 'It is in the list under “Fights, and what people say”. Say what counts: what kind of thing they say, who says it, or exact lines. Point at a kind to see examples of it. For a boss, take “Story lines during a fight”: most of them never shout like ordinary enemies. Once you pick who says it, the kinds they never say are dimmed.',
        demo: [['What starts it', 'When someone says something'], ['What they say', 'Shouts during a fight'], ['Who says it', 'none = anyone']] }),
      Object.assign({}, ON_WHEN, { title: 'Or pick it from your game', text: 'Play with this page open. “Just heard in your game” lists what people near you said, newest first: take that very line, anything that person says, or everything of that kind.' }),
      { tab: 'conversations', sel: '[data-tour=steps]', title: 'They can talk back', text: 'In the box that says who speaks a line, “Add someone…” adds anyone by name. In the game their lines are said by whoever the dialogue answers, so this works only with this start. You can also use lines the game already has for them.' },
      Object.assign({}, ON_WHEN, { title: 'Instead of their line', text: 'Tick “Take the place of what they said” and theirs is cut off for yours. It answers every time. For what people say often, set a wait or a lower chance under “How likely, how often”.',
        make: { name: 'Answer', kind: 'line_heard', say: 'Now say what it answers, then add its lines.' } }),
    ],
  },
  rotation: {
    icon: 'rotate', title: 'Let dialogues take turns', sub: 'What a rotation decides, and what stays with the dialogue',
    steps: [
      { tab: 'rotations', sel: '[data-tour=rule]', title: 'One moment for many', text: 'A rotation has a start and conditions of its own. Each time its moment comes, one of what is in it plays. So twenty combat shouts share one timer instead of talking over each other.' },
      { tab: 'rotations', sel: '[data-tour=members]', title: 'Two sets of conditions', text: 'The rotation’s own “Only if…” comes first, then the row’s “Only when…”. What you set inside the dialogue counts only while “Its own conditions count too” is on there. If the two can never be true together, the row warns you and names what clashes.' },
      { tab: 'rotations', sel: '[data-tour=members]', title: 'Who goes first', text: 'With “Everyone once before anyone twice”, each gets a turn before any is heard again. Priority only decides who goes first in the round; it does not keep the others out.' },
      { tab: 'rotations', sel: '[data-tour=members]', title: 'Only this one, for a while', text: 'To make one dialogue all that Damiane says for a while, open “Only when…” on its row and switch on “While this can play, Damiane says nothing else from this rotation”. When its conditions no longer hold, her other lines come back.' },
      { tab: 'rotations', sel: '[data-tour=members]', title: 'A dialogue with a start of its own', text: 'By hand, or the same start as the rotation’s: the rotation picks it in turn. Another start: it plays at its own moment, with the rotation’s conditions on top. Each row says which. “Make it a dialogue” turns a single line into one you can add to.' },
    ],
  },
  voice: {
    icon: 'wave', title: 'Give a line a voice', sub: 'Your own sound file, ElevenLabs, or a copy of a game voice',
    steps: [
      { tab: 'conversations', sel: '[data-tour=steps]', title: 'Write it first', text: '“Write a line” takes the words. A line without a voice keeps its dialogue out of the game; “Make the missing voices…” appears here until all have one.' },
      { tab: 'packs', pack: true, sel: '[data-tour=pack-lines]', title: 'From a sound file', text: 'Drop sound files here to make lines of them, or press “Use a sound file…” on a line you wrote. WAV always works; MP3, OGG, FLAC and M4A need the sound program (Settings, Listening).' },
      { tab: 'packs', voices: 'characters', sel: '.vcard | [data-tour=voices]', title: 'A voice for each character', text: 'With an ElevenLabs account of your own, each character gets a voice, a model and settings here. “Add a character” adds anyone else who speaks.' },
      { tab: 'packs', voices: 'sample', sel: '.vcard | [data-tour=voices]', title: 'Copy a game voice', text: 'This puts a character’s own lines into one file of up to 5 MB, the kind ElevenLabs asks for. Only copy a voice you have the right to use.' },
      { tab: 'packs', sel: '[data-tour=translation]', title: 'Other languages', text: '“Translation service” fills in the captions in the other languages, with a service and a key of your own. You can also type them under each line.' },
    ],
  },
  game: {
    icon: 'game', title: 'Get it into the game', sub: 'What goes there by itself, and what needs a click',
    steps: [
      { tab: 'conversations', sel: '.title .saved | .title', title: 'Words and rules: by themselves', text: 'Every change is saved and handed to the game by itself, also while it runs: starts, conditions, the order, game lines.' },
      { tab: 'packs', sel: '[data-tour=install]', title: 'New voices: with the game closed', text: 'Close the game, open “Install into the game”, press “Check what will change”, then “Install now”. After that press Mount in the mod manager, or the new lines stay silent.' },
      { tab: 'conversations', sel: '.doc-actions', title: 'Try it', text: '“Play in game” starts the open dialogue at once and ignores its rules. “Act as if its moment came” tests its start with the conditions as they are.' },
      { title: 'In the game', text: 'END opens the menu. Its page Now says what is waiting and why something is held back.' },
    ],
  },
  outlaws: {
    icon: 'flag', title: 'Talk while carrying an outlaw', sub: 'Bounty targets on your back or on your mount',
    steps: [
      Object.assign({}, ON_WHEN, { title: 'Two starts of their own', text: '“When you pick up an outlaw” and “When you load an outlaw onto your mount”, in the list under “When the player does something”. Both are for named bounty targets.' }),
      Object.assign({}, ON_ONLYIF, { title: 'Or talk on the way', text: 'For talk during the ride, start it “Now and then, anywhere” and add the condition “Transporting an outlaw”. It sees whether they are on your back or on your mount.' }),
      { tab: 'packs', sel: '.outlaw-link', title: 'Outlaw scripts', text: 'This page has a written script for each outlaw, to read, change and make takes for.' },
    ],
  },
};
const GUIDE_ORDER = ['starts', 'cutscene', 'during', 'scene', 'answer', 'rotation', 'voice', 'game', 'outlaws'];
// the start whose own guide is offered right under it
const GUIDE_OF_START = { cutscene_ended: 'cutscene', in_cutscene: 'during', line_heard: 'answer', in_combat: 'scene', bounty_pickup: 'outlaws', bounty_load: 'outlaws', rotation: 'rotation' };

// what is new for someone who used an older studio: shown once after an update, later under Help
const NEWS = {
  version: '0.5.0',
  items: [
    { guide: 'during', title: 'During a cutscene (experimental)', text: 'A new tab, Cutscenes: let your characters speak or think while a cutscene plays, or change the cutscene itself: its length, shots, faces, how people move and what comes next. A simple 3D picture shows what it will look like, and the running game can play it as a test. Not guaranteed to work; the Settings can switch it off.' },
    { guide: 'cutscene', title: 'Right after a cutscene', text: 'A new start, “When a cutscene ends”, with every cutscene of the game to pick from.' },
    { guide: 'scene', title: 'Only in one scene or fight', text: 'Tie a dialogue to one of more than 1,300 scenes and read what happens in it first.' },
    { guide: 'answer', title: 'Answer people', text: 'Start a dialogue when someone says something, also a boss in the middle of a fight, and let them speak in it too. The studio warns you when the person you picked never says such a thing.' },
    { guide: 'voice', title: 'More voices', text: 'Any character can have a voice, and you can copy one from the game’s own lines.' },
    { guide: 'rotation', title: 'Clearer rotations', text: 'A row warns when it can never play, one dialogue can keep that person’s others quiet for a while, and a line becomes a dialogue with one click.' },
    { sound: true, title: 'The sound program is separate now', text: 'The program that plays the game’s own lines no longer comes with the studio. Settings, Listening shows whether you have it and how to add it.' },
  ],
};

function openHelp(news) { S.help = { news: !!news }; }
async function closeHelp() { S.help = null; await newsWereSeen(); }
async function newsWereSeen() {
  if (!S.info || S.info.settings.newsSeen === NEWS.version) return;
  try { const d = await api('PUT', '/api/settings', { newsSeen: NEWS.version }); S.info.settings = d.settings; } catch (e) { /* shown again next time */ }
}
function startGuide(id) { closeHelp(); startTour(id); }

// The end of a guide: a dialogue with its start (and the condition's box open), in a pack of yours, ready to fill in.
async function makeFromGuide(m) {
  try {
    const body = { name: m.name, steps: [], pack: S.defaultPack, trigger: makeTrig(m.kind) };
    const d = await api('POST', '/api/conversations', body);
    S.convs.push(fillConv(d.item)); S.lastPublish = d.publish;
    S.openCond = m.cond ? { id: d.item.id, name: m.cond } : null;
    S.tab = 'conversations'; S.activeConv = d.item.id;
    await endTour();
    toast(`Made “${d.item.name}” in “${packName(d.item.pack)}”. ${m.say}`, false, 9000);
    const at = m.cond ? '[data-tour=onlyif]' : '[data-tour=when]';
    nextTick(() => setTimeout(() => document.querySelector(at)?.scrollIntoView({ block: 'start' }), 60));
  } catch (e) { toast(e.message, true); }
}

const HelpHub = {
  setup() {
    const el = ref(null);
    onMounted(() => nextTick(() => el.value?.querySelector('.hub-row')?.focus()));
    const newsClick = (n) => { if (n.sound) { closeHelp(); openSoundGuide(); } else startGuide(n.guide); };
    return { S, el, GUIDES, GUIDE_ORDER, NEWS, cutsOn, closeHelp, startGuide, newsClick, tour: () => { closeHelp(); startTour(); }, sound: () => { closeHelp(); openSoundGuide(); } };
  },
  template: `<div class="scrim" @click="closeHelp"></div>
  <div class="modal dialog helphub" :class="{news: S.help.news}" role="dialog" aria-label="Help" ref="el" @keydown.esc.stop="closeHelp">
    <header><b>{{ S.help.news ? 'New in ' + NEWS.version : 'Help' }}</b><span class="spacer"></span><button class="btn ghost icon" @click="closeHelp" aria-label="Close" title="Close (Esc)"><Icon name="x" /></button></header>
    <div class="body">
      <section class="hub-news"><h4 class="eyebrow" v-if="!S.help.news">New in {{ NEWS.version }}</h4>
        <p class="small muted" v-else>This studio is newer than the one you used before. Click one to see how it works; all of it stays under Help at the top.</p>
        <button type="button" class="hub-row" v-for="n in NEWS.items.filter(n => n.guide !== 'during' || cutsOn())" :key="n.title" @click="newsClick(n)"><span><b>{{ n.title }}</b><span>{{ n.text }}</span></span><Icon name="chevron-right" /></button></section>
      <section class="hub-how"><h4 class="eyebrow">How do I…?</h4>
        <button type="button" class="hub-row" v-for="g in GUIDE_ORDER.filter(g => g !== 'during' || cutsOn())" :key="g" :data-guide="g" @click="startGuide(g)"><Icon :name="GUIDES[g].icon" /><span><b>{{ GUIDES[g].title }}</b><span>{{ GUIDES[g].sub }}</span></span><Icon name="chevron-right" /></button>
        <button type="button" class="hub-row" data-guide="sound" @click="sound"><Icon name="mic" /><span><b>Listen to the game’s own lines</b><span>{{ S.info.audio.ok ? 'The sound program is there and works' : 'Add the sound program, once' }}</span></span><Icon name="chevron-right" /></button></section>
      <section class="hub-tour"><h4 class="eyebrow">New here?</h4>
        <button type="button" class="hub-row" data-guide="tour" @click="tour"><Icon name="help" /><span><b>The guided tour</b><span>Every part of the page, in about two minutes</span></span><Icon name="chevron-right" /></button></section>
    </div>
  </div>`,
};

// "Show me how": a link to a guide, right where its subject is
const GuideLink = {
  props: { g: String },
  setup(p) { return { guide: computed(() => (p.g === 'during' && !cutsOn() ? null : GUIDES[p.g])), go: () => startTour(p.g) }; },
  template: `<a href="#" class="guidelink" v-if="guide" @click.prevent="go" :title="'A short guide: ' + guide.title">Show me how</a>`,
};
