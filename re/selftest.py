"""Run the plugin's offline checks.

    python selftest.py <CrimsonDialogue.asi> <out folder>

Writes selftest.log and menu.png to the out folder and prints the log. The game is not started;
its program file is only mapped into this Python process so the lookup code can read it.

The last part checks the link to the web tool with the web tool's own code (studio/bridge.py) on
one side and the plugin on the other, exchanging real files in a temporary folder; then (0.4.0, CONTRACT.md 6o) moving an
existing install from the old folder name, and "only one copy runs" with real copies of the plugin loaded side by side.
"""
import ctypes, os, re, shutil, struct, sys, zlib

asi, out = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
exe = r"C:\Steam\steamapps\common\Crimson Desert\bin64\CrimsonDesert.exe"
studio = os.path.join(os.path.dirname(os.path.dirname(asi)), 'studio')
os.makedirs(out, exist_ok=True)
os.environ['CDBANTER_SELFTEST'] = '1'
# The live rehearsal (part 4) injects mouse movement, clicks and keys with SendInput. While the game runs, the owner
# may be playing: those would reach the game. It is then skipped (and the run says so).
import subprocess
if 'crimsondesert.exe' in subprocess.run(['tasklist', '/FI', 'IMAGENAME eq CrimsonDesert.exe'], capture_output=True, text=True).stdout.lower():
    os.environ['CDBANTER_SELFTEST_NOLIVE'] = '1'
    print('the game is running: the live rehearsal with injected mouse and keyboard input (part 4) is skipped')
dll = ctypes.WinDLL(asi)
fn = dll.CDBanter_SelfTest
fn.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_wchar_p]
fn.restype = ctypes.c_int
log, bmp = os.path.join(out, 'selftest.log'), os.path.join(out, 'menu.bmp')
r = fn(exe, log, bmp)
print(open(log, encoding='latin1').read())
print('plugin checks returned', r)

# ---- the link to the web tool, both ends for real
failed = 0


def check(ok, what):
    global failed
    print('  PASS ' if ok else '  FAIL ', what)
    failed += 0 if ok else 1


print('link between the plugin and the web tool:')
if not os.path.isfile(os.path.join(studio, 'bridge.py')):
    check(False, 'the web tool folder (studio) is present')
else:
    sys.path.insert(0, studio)
    import bridge as sb
    folder = os.path.join(out, 'bridge')
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    # a request left over from an earlier session
    sb.write_json_atomic(os.path.join(folder, 'request.json'), {'contract': 1, 'seq': 41, 'action': 'say_kind', 'speaker': 'Kliff', 'kindKey': 1000000})
    dll.CDBanter_BridgeTestBegin.argtypes = [ctypes.c_wchar_p]
    dll.CDBanter_BridgeTestLastKind.restype = ctypes.c_uint
    calls0 = dll.CDBanter_BridgeTestBegin(folder)
    b = sb.Bridge(lambda: folder)
    st = b.status()
    expected = os.environ.get('CD_TEST_ORIGINAL_PACK')
    initial = st['state']['conversations']
    if expected:
        import json
        with open(expected, encoding='utf-8') as src:
            count = len(json.load(src)['conversations'])
        check(count > 0 and initial['count'] == count and not initial['problem'],
              f"built-in pack loads without Studio: {initial}, expected {count}")
    else:
        count = 0
    check(st['connected'] and not st['reason'], 'the web tool reads the plugin\'s status file and sees the game as connected')
    check(st['state'].get('plugin') == '0.5.0', f"the plugin tells the web tool its public version, 0.5.0: {st['state'].get('plugin')}")
    need = {'say_kind', 'say_line', 'play_conversation', 'stop', 'set_flag', 'set_var', 'branching', 'reset_played', 'set_setting', 'test_trigger', 'multi_trigger', 'trigger:enter_region',
            'trigger:combat_start', 'trigger:knowledge_learned', 'trigger:quest_completed', 'trigger:idle', 'when:questsDone', 'when:present', 'when:flagsSet'}
    need.update({'trigger:interaction:pet', 'trigger:interaction:pet_horse', 'trigger:interaction:pet_dog'})
    check(need <= set(st['supports']) and st['state']['exactLines']['ready'] is True and st['state']['contract'] == 2,
          f'the plugin tells the web tool what it can do in this game version: {len(st["supports"])} things, including horse and dog petting')
    # from here on the game's routines for exact lines are stand-ins that record what they are given
    dll.CDBanter_LineTestBegin()
    dll.CDBanter_LineTestLast.argtypes = [ctypes.c_char_p, ctypes.c_int]

    def settle():
        """a few rounds of the plugin, as in the game, where it looks at the files four times a second"""
        import time
        n = 0
        for _ in range(3):
            time.sleep(0.04)
            n = dll.CDBanter_BridgeTestTick()
        return n

    def st_supports():
        return set(b.status().get('supports') or [])

    def last_line():
        buf = ctypes.create_string_buffer(2000)
        return buf.value.decode('utf-8').split('|') if dll.CDBanter_LineTestLast(buf, 2000) else None
    names = [(s.get('name'), s.get('controlled'), s.get('canSpeak')) for s in st['speakers']]
    check(names == [('Oongka', True, True), ('Kliff', False, True), ('Damian', False, True)], f'the web tool sees who is present: {names}')
    check(dll.CDBanter_BridgeTestTick() == calls0, 'a request left over from an earlier session is not carried out')

    req, err = b.send('say_kind', speaker='Kliff', kindKey=1000000)
    check(err is None and req['seq'] == 42, 'the web tool sends a request, numbered after the old one')
    check(dll.CDBanter_BridgeTestTick() == calls0 + 1 and dll.CDBanter_BridgeTestLastSpeaker() == 2 and dll.CDBanter_BridgeTestLastKind() == 1000000,
          'the plugin carries it out: Kliff, the "Hello" kind of line')
    lr = b.status()['lastRequest']
    check(lr and lr['seq'] == 42 and lr['ok'] is True and lr['message'].startswith('Sent: Kliff'), f'the web tool sees the result: {lr}')
    check(dll.CDBanter_BridgeTestTick() == calls0 + 1, 'the same request is not carried out twice')

    req, err = b.send('say_kind', speaker='controlled', kindKey=1000001)
    check(err is None and dll.CDBanter_BridgeTestTick() == calls0 + 2 and dll.CDBanter_BridgeTestLastSpeaker() == 1,
          '"the character I control" resolves to Oongka')
    req, err = b.send('reload_everything')
    check(req is None and 'Unknown request' in (err or ''), f'the web tool refuses a request that does not exist: {err}')
    # a request the tool would not send, written by hand, is answered with a reason rather than acted on
    sb.write_json_atomic(os.path.join(folder, 'request.json'), {'contract': 1, 'seq': 99, 'action': 'say_kind', 'speaker': 'Nobody', 'kindKey': 1000000})
    n = dll.CDBanter_BridgeTestTick()
    lr = b.status()['lastRequest']
    check(n == calls0 + 2 and lr['seq'] == 99 and lr['ok'] is False and 'not in the world' in lr['message'], f'an unknown speaker is refused with a reason: {lr["message"]}')
    sb.write_json_atomic(os.path.join(folder, 'request.json'), {'contract': 1, 'seq': 100, 'action': 'say_kind', 'speaker': 'Kliff', 'kindKey': 5})
    n = dll.CDBanter_BridgeTestTick()
    lr = b.status()['lastRequest']
    check(n == calls0 + 2 and lr['ok'] is False and 'Unknown kind' in lr['message'], f'an unknown kind of line is refused with a reason: {lr["message"]}')

    # a cutscene as a test (CONTRACT.md 6za): there is no game here, so the plugin does not offer it, says so and does not do it either
    check('cutsceneTest' in b.status()['state'] and b.status()['state']['cutsceneTest'] is None and 'play_cutscene' not in st_supports(),
          'without a game nothing offers the test of a cutscene')
    seqs = [b.send('play_cutscene', cutscene='cd_seq_quest_bloodcoronation_3350_dlc#2')[1], b.send('end_cutscene_test')[1]]
    check(all('does not offer this' in (e or '') for e in seqs), f'so the web tool does not ask for it: {seqs[0]}')
    sb.write_json_atomic(os.path.join(folder, 'request.json'), {'contract': 2, 'seq': 101, 'action': 'play_cutscene', 'cutscene': 'cd_seq_quest_bloodcoronation_3350_dlc#2',
                                                                'part': 'SCENE_5', 'where': 'own'})
    dll.CDBanter_BridgeTestTick()
    lr = b.status()['lastRequest']
    check(lr['seq'] == 101 and lr['ok'] is False and 'does not allow it' in lr['message'], f'written by hand it is refused with a reason: {lr["message"]}')
    sb.write_json_atomic(os.path.join(folder, 'request.json'), {'contract': 2, 'seq': 102, 'action': 'end_cutscene_test'})
    dll.CDBanter_BridgeTestTick()
    lr = b.status()['lastRequest']
    check(lr['seq'] == 102 and lr['ok'] is True and 'saves as always' in lr['message'], f'and there is no test to end: {lr["message"]}')

    # ---- conversations made in the web tool, played by the plugin
    print('conversations from the web tool:')
    convs = [
        {'id': 'c_one', 'name': 'Kliff & Oongka \u2013 Myurdin\u2019s whereabouts', 'enabled': True, 'notes': 'n', 'steps': [
            {'speaker': 'Oongka', 'lineKey': 'fullplatearmortroll_0110_player_00007', 'voice': 'unique_oongka', 'text': 'Where is he?', 'pauseBeforeMs': 500, 'durationMs': 1736},
            {'speaker': 'Kliff', 'lineKey': 'aidialogstringinfo_glance_44842', 'voice': 'unique_kliff', 'text': 'Hm. "Not" here \u2014 caf\u00e9.', 'pauseBeforeMs': 300, 'durationMs': 1370}],
         'trigger': {'kind': 'manual'}, 'conditions': {'speakersPresent': ['Kliff', 'Oongka'], 'cooldownMinutes': 10, 'chancePercent': 100}},
        {'id': 'c_two', 'name': 'Second', 'enabled': True, 'notes': '', 'steps': [
            {'speaker': 'Damian', 'lineKey': 'd1', 'voice': 'unique_damian', 'text': 'Third voice.', 'pauseBeforeMs': 0, 'durationMs': 900}],
         'trigger': {'kind': 'manual'}, 'conditions': {'speakersPresent': [], 'cooldownMinutes': 0, 'chancePercent': 100}},
    ]
    b.write_conversations(convs)
    dll.CDBanter_BridgeTestTick()
    st = b.status()['state']
    check((st['conversations']['count'], st['conversations']['problem']) == (2, '') and st['playing'] is None, f"the plugin reads the web tool's conversations file by itself: {st['conversations']}")
    shown0 = dll.CDBanter_LineTestCount()
    req, err = b.send('play_conversation', conversationId='c_one')
    dll.CDBanter_BridgeTestTick()
    st = b.status()
    check(err is None and st['lastRequest']['ok'] is True and st['lastRequest']['message'].startswith('Playing: Kliff & Oongka'),
          f"'play this conversation' from the web tool starts it: {st['lastRequest']}")
    check(st['state']['playing'] == {'id': 'c_one', 'name': convs[0]['name'], 'line': 1, 'of': 2, 'state': 'next', 'holdWhy': None,
                                     'refusedSeconds': None, 'refusedWhy': None, 'tryingToStart': False, 'path': 'steps[0]'} and dll.CDBanter_LineTestCount() == shown0,
          'the web tool can see what is playing (line 1 of 2 comes next; from plugin 0.7.11 also whether the game refuses its line; from 0.8.0 the '
          "line's path in the file); the first line waits for its pause")
    check({'hold', 'follow_lines'} <= set(b.status()['supports']),
          "the plugin tells the web tool it can tell when the game is paused ('hold') and follows the game's own list of lines ('follow_lines')")
    dll.CDBanter_TestAdvanceClock(520)
    dll.CDBanter_BridgeTestTick()
    check(dll.CDBanter_LineTestCount() == shown0 + 1 and last_line() == ['1', 'unique_oongka_fullplatearmortroll_0110_player_00007', 'Where is he?', '0', '42', '0'],
          f'the first line is handed to the game for Oongka with its voice file and subtitle: {last_line()}')
    dll.CDBanter_TestAdvanceClock(1736)
    dll.CDBanter_BridgeTestTick()
    st = b.status()['state']
    check(dll.CDBanter_LineTestCount() == shown0 + 1 and (st['playing'] or {}).get('state') == 'saying' and (st['playing'] or {}).get('line') == 1,
          f"while the game still has Oongka's line the second waits, and the web tool sees line 1 being said: {st['playing']}")
    for ms in (320, 100, 300):      # the game takes it off its list; looked at once more; then the second line's own pause
        dll.CDBanter_TestAdvanceClock(ms)
        dll.CDBanter_BridgeTestTick()
    check(dll.CDBanter_LineTestCount() == shown0 + 2 and last_line()[:3] == ['2', 'unique_kliff_aidialogstringinfo_glance_44842', 'Hm. "Not" here \u2014 caf\u00e9.'],
          f'then the second for Kliff; quotes and non-English characters in the subtitle arrive intact: {last_line()}')
    for ms in (1700, 100):
        dll.CDBanter_TestAdvanceClock(ms)
        dll.CDBanter_BridgeTestTick()
    st = b.status()['state']
    check(st['playing'] is None and st['status'].startswith('Finished'), f"when the game is done with the last line the web tool sees that too: {st['status']}")

    req, err = b.send('play_conversation', conversationId='c_two')
    dll.CDBanter_BridgeTestTick()
    check(last_line()[:3] == ['4', 'unique_damian_d1', 'Third voice.'], f'a second conversation plays through Damiane: {last_line()}')
    stops0 = dll.CDBanter_LineTestStops()
    req, err = b.send('stop')
    dll.CDBanter_BridgeTestTick()
    lr = b.status()['lastRequest']
    check(err is None and lr['ok'] and lr['message'] == 'Stopped' and dll.CDBanter_LineTestStops() == stops0 + 1, f"'stop' from the web tool cuts the line being said: {lr}")
    req, err = b.send('stop')
    dll.CDBanter_BridgeTestTick()
    check(b.status()['lastRequest']['message'] == 'Nothing was playing' and dll.CDBanter_LineTestStops() == stops0 + 1, "'stop' with nothing playing does nothing")

    n0 = dll.CDBanter_LineTestCount()
    req, err = b.send('say_line', speaker='Kliff', lineKey='aidialogstringinfo_hello_00001', voice='unique_kliff', text='Hello there.', durationMs=1000)
    dll.CDBanter_BridgeTestTick()
    check(err is None and dll.CDBanter_LineTestCount() == n0 + 1 and last_line()[:3] == ['2', 'unique_kliff_aidialogstringinfo_hello_00001', 'Hello there.'],
          f"'say this line' from the web tool says exactly that line: {last_line()}")
    sb.write_json_atomic(os.path.join(folder, 'request.json'), {'contract': 1, 'seq': 900, 'action': 'say_line', 'speaker': 'Kliff', 'lineKey': 'x'})
    settle()
    lr = b.status()['lastRequest']
    check(lr['seq'] == 900 and lr['ok'] is False and 'voice file' in lr['message'] and dll.CDBanter_LineTestCount() == n0 + 1,
          f"a 'say this line' without a voice file (an old web tool) is refused with a reason: {lr['message']}")
    check('sound_format' in b.status()['supports'], 'the plugin tells the web tool it can play recordings in another sound format')
    sb.write_json_atomic(os.path.join(folder, 'request.json'), {'contract': 2, 'seq': 9005, 'action': 'say_line', 'speaker': 'Kliff', 'voice': 'cdb_own',
                                                                'lineKey': 'rec_0002', 'text': 'My own recording.', 'durationMs': 2000, 'soundFormat': 1})
    settle()
    lr = b.status()['lastRequest']
    check(lr['seq'] == 9005 and lr['ok'] is True and last_line()[:3] == ['2', 'cdb_own_rec_0002', 'My own recording.'] and last_line()[5] == '1',
          f"'say this line' for an own recording reaches the game with its sound format: {last_line()}")
    dll.CDBanter_TestAdvanceClock(2600)
    settle()
    sb.write_json_atomic(os.path.join(folder, 'request.json'), {'contract': 2, 'seq': 9006, 'action': 'say_line', 'speaker': 'Kliff', 'voice': 'unique_kliff',
                                                                'lineKey': 'aidialogstringinfo_hello_00001', 'text': 'Hello there.', 'durationMs': 1000})
    settle()
    check(b.status()['lastRequest']['seq'] == 9006 and last_line()[1] == 'unique_kliff_aidialogstringinfo_hello_00001' and last_line()[5] == '0',
          f'and a game recording right after it is sent without one: {last_line()}')
    dll.CDBanter_TestAdvanceClock(1600)
    settle()
    sb.write_json_atomic(os.path.join(folder, 'request.json'), {'contract': 1, 'seq': 9010, 'action': 'play_conversation', 'conversationId': 'c_gone'})
    settle()
    lr = b.status()['lastRequest']
    check(lr['ok'] is False and 'No dialogue' in lr['message'], f'an unknown conversation is refused with a reason: {lr["message"]}')

    with open(os.path.join(folder, 'conversations.json'), 'w', encoding='utf-8') as f:
        f.write('{"contract": 1, "conversations": [ {"id": "c_broken", ')
    settle()
    st = b.status()['state']
    check(st['conversations']['count'] == 2 and st['conversations']['problem'], f"a damaged conversations file does not wipe what was already read: {st['conversations']}")
    b.write_conversations(convs[:1])
    settle()
    check(b.status()['state']['conversations']['count'] == 1 and not b.status()['state']['conversations']['problem'], 'the next good file is taken again')
    os.remove(os.path.join(folder, 'conversations.json'))
    settle()
    check(b.status()['state']['conversations']['count'] == count, 'removing the Studio override restores the startup dialogue set')

    # ---- rules: what the web tool's own code writes, read by the plugin's own code
    print("rules written by the web tool, as the plugin understands them:")
    import convs as sc
    spec = sc.load_spec(os.path.join(studio, 'triggers.json'))
    dll.CDBanter_RuleTestDescribe.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]

    def understood(cid):
        buf = ctypes.create_string_buffer(4000)
        if not dll.CDBanter_RuleTestDescribe(cid.encode(), buf, 4000):
            return None
        return dict(kv.split('=', 1) if '=' in kv else ('kind', kv) for kv in buf.value.decode('utf-8').split('|'))

    step = {'speaker': 'Oongka', 'lineKey': 'fullplatearmortroll_0110_player_00007', 'voice': 'unique_oongka', 'pauseBeforeMs': 500, 'durationMs': 1736}
    made = [
        {'id': 'c_full', 'name': 'Back in Pailune', 'pack': 'story', 'steps': [step, dict(step, speaker='Kliff')],
         'trigger': {'kind': 'enter_region', 'regions': [1102, 14000]},
         'when': {'present': ['Kliff', 'Oongka'], 'absent': ['Damian'], 'playingAs': ['Oongka'], 'questsDone': [1000597], 'questsNotDone': [1000099],
                  'questsActive': [1000579], 'missionsDone': [1000460], 'missionsNotDone': [1000258], 'missionsActive': [1000210],
                  'knowledgeKnown': [7005], 'knowledgeUnknown': [7006], 'inRegions': [2], 'notInRegions': [43000], 'combat': 'calm',
                  'flagsSet': ['met.oongka'], 'flagsClear': ['pailune_talk_done']},
         'chancePercent': 80, 'repeat': {'mode': 'limited', 'times': 2, 'cooldownMinutes': 5}, 'priority': 3,
         'setFlags': ['pailune_talk_done'], 'clearFlags': ['met.oongka']},
        {'id': 'c_fight', 'name': 'During a fight', 'steps': [step], 'trigger': {'kind': 'in_combat', 'minSeconds': 20, 'maxSeconds': 45}, 'when': {'combat': 'fighting'}},
        {'id': 'c_know', 'name': 'Learned', 'steps': [step], 'trigger': {'kind': 'knowledge_learned', 'knowledge': [7005, 7009]}, 'repeat': {'mode': 'once'}},
        {'id': 'c_quest', 'name': 'Quest', 'steps': [step], 'trigger': {'kind': 'quest_completed', 'quests': [1000099], 'missions': [1000258]}},
        {'id': 'c_join', 'name': 'Joined', 'steps': [step], 'trigger': {'kind': 'companion_joined', 'who': ['Damian']}},
        {'id': 'c_idle', 'name': 'Idle', 'steps': [step], 'trigger': {'kind': 'idle', 'afterMinutes': 12}},
        {'id': 'c_every', 'name': 'Every so often', 'steps': [step], 'trigger': {'kind': 'interval', 'minMinutes': 5, 'maxMinutes': 15}},
        {'id': 'c_pet', 'name': 'Petting', 'steps': [step], 'trigger': {'kind': 'interaction', 'interaction': 'pet'}},
        # the shape the web tool saved before (version 1.x), as the author's stored conversation still is
        {'id': 'c_old', 'name': 'Old shape', 'enabled': True, 'notes': '', 'steps': [step],
         'trigger': {'kind': 'zone', 'x': 1.5, 'y': 2, 'z': -3, 'radius': 40, 'once': True},
         'conditions': {'speakersPresent': ['Kliff', 'Oongka'], 'cooldownMinutes': 10, 'chancePercent': 50}},
    ]
    try:
        cleaned = [sc.for_plugin(sc.clean(c, spec)) for c in made]
        for c in cleaned:
            for st in c['steps']:
                st['text'] = 'Hmm..'
        b.write_conversations(cleaned, sc.default_settings(spec), 2)
        ok = True
    except Exception as ex:
        print('   the web tool refused the test conversations:', getattr(ex, 'errors', ex))
        ok = False
    check(ok, "the web tool's own checks accept one conversation of every kind of start and every condition")
    if ok:
        dll.CDBanter_BridgeTestTick()
        st = b.status()['state']
        check((st['conversations']['count'], st['conversations']['problem']) == (len(made), ''), f"the plugin reads the contract 2 file the web tool wrote: {st['conversations']}")
        d = sc.default_settings(spec)
        sset = st['settings']
        check(all(sset[k] == d[k] for k in ('autoPlay', 'quietAfterGameTalkSeconds', 'minGapSeconds', 'waitForOpeningSeconds', 'combatOverSeconds', 'chanceScalePercent',
                                            'replayCutOffWithinSeconds')),
              f"the web tool's default settings arrive in the plugin: {d}")
        # plugin 0.7.12 (CONTRACT.md 6i): how far a companion can be heard
        check(sset.get('hearingRangeMeters') == d.get('hearingRangeMeters', 80) and 'hearing_range' in st_supports(),
              f"the hearing range in use is in state.json's settings ({sset.get('hearingRangeMeters')} m) and the plugin says it honours it ('hearing_range')")
        if 'hearingRangeMeters' not in d:
            print("  NOT CHECKED  the web tool does not offer the setting hearingRangeMeters yet (triggers.json 'gameSettings'), so its default is not compared")
        u = understood('c_full') or {}
        want = dict(kind='enter_region', regions='1102,14000', qDone='1000597', qNotDone='1000099', qActive='1000579', mDone='1000460', mNotDone='1000258',
                    mActive='1000210', kKnown='7005', kUnknown='7006', notIn='43000', fSet='met.oongka', fClear='pailune_talk_done', set='pailune_talk_done',
                    clear='met.oongka', pack='story', present='3', absent='4', combat='2', chance='80', repeat='1,2,300', prio='3', steps='2')
        want['as'] = '2'
        want['in'] = '2'
        wrong = {k: (u.get(k), v) for k, v in want.items() if u.get(k) != v}
        check(not wrong, f'every part of a full rule means the same on both sides (differences: {wrong})')
        u = understood('c_fight') or {}
        check(u.get('kind') == 'in_combat' and u.get('sec') == '20-45' and u.get('combat') == '1', f"'during a fight' with its two times: {u.get('kind')} {u.get('sec')}")
        u = understood('c_know') or {}
        check(u.get('kind') == 'knowledge_learned' and u.get('knowledge') == '7005,7009' and u.get('repeat', '').startswith('0,'), "'on learning something', once per playthrough")
        u = understood('c_quest') or {}
        check(u.get('kind') == 'quest_completed' and u.get('quests') == '1000099' and u.get('missions') == '1000258', "'when a quest is done' with a quest and a mission")
        u = understood('c_join') or {}
        check(u.get('kind') == 'companion_joined' and u.get('who') == '4', "'when a companion joins', Damiane")
        u = understood('c_idle') or {}
        check(u.get('kind') == 'idle' and u.get('sec') == '720-720', "'after a quiet while', 12 minutes")
        u = understood('c_every') or {}
        check(u.get('kind') == 'interval' and u.get('sec') == '300-900', "'every so often', 5 to 15 minutes")
        u = understood('c_pet') or {}
        check(u.get('kind') == 'interaction', "'on an interaction' is understood")
        u = understood('c_old') or {}
        check(u.get('kind') == 'near_point' and u.get('xyzr') == '1.5,2.0,-3.0,40.0' and u.get('present') == '3' and u.get('chance') == '50' and u.get('repeat') == '0,1,600',
              f"a conversation in the web tool's older shape, converted by the web tool, means the same in the plugin: {u.get('kind')} {u.get('repeat')}")
        # the same conversation written the old way for an old plugin must still be read by this plugin
        b.write_conversations([sc.to_contract1(sc.clean(made[-1], spec))], None, 1)
        dll.CDBanter_BridgeTestTick()
        u = understood('c_old') or {}
        check(u.get('kind') == 'near_point' and u.get('present') == '3' and u.get('chance') == '50' and u.get('repeat') == '0,1,600',
              'and the file the web tool writes for an older plugin is read the same way by this one')
        os.remove(os.path.join(folder, 'conversations.json'))
        dll.CDBanter_BridgeTestTick()
    # ---- areas drawn on the map and rotations: the web tool's file, the plugin's understanding
    print('drawn areas and rotations written by the web tool, as the plugin understands them:')
    import geom as sg
    import random
    import math
    dll.CDBanter_AreaTestContains.argtypes = [ctypes.c_char_p, ctypes.c_float, ctypes.c_float, ctypes.c_float]
    lasso = []          # a bent, lasso-like outline around Pailune with a notch cut into it
    for i in range(60):
        ang = 2 * math.pi * i / 60
        rad = 260 + 90 * math.sin(3 * ang) - (150 if 20 <= i <= 26 else 0)
        lasso.append([round(-9812 + rad * math.cos(ang), 2), round(8 + rad * math.sin(ang), 2)])
    areas_in = [
        {'id': 'a_market', 'name': 'Market square', 'shape': 'circle', 'center': [-9763.25, 174.5], 'radius': 42.5},
        {'id': 'a_town', 'name': 'Pailune, drawn by hand', 'shape': 'polygon', 'points': lasso},
        {'id': 'a_cellar', 'name': 'A cellar under the town', 'shape': 'polygon', 'points': [[-9900, -50], [-9850, -50], [-9850, 0], [-9900, 0]], 'minY': 600, 'maxY': 630},
    ]
    rot_in = {'id': 'r_road', 'name': 'Road remarks', 'enabled': True, 'trigger': {'kind': 'interval', 'minMinutes': 8, 'maxMinutes': 15},
              'when': {'combat': 'calm', 'notInAreas': ['a_town']}, 'chancePercent': 70, 'cooldownMinutes': 4, 'order': 'in_order'}
    made2 = [
        {'id': 'c_square', 'name': 'Into the square', 'steps': [step], 'trigger': {'kind': 'enter_area', 'areas': ['a_market', 'a_cellar']},
         'when': {'inAreas': ['a_town'], 'notInAreas': ['a_cellar']}},
        {'id': 'c_leave', 'name': 'Out of town', 'steps': [step], 'trigger': {'kind': 'leave_area', 'areas': ['a_town']}},
        {'id': 'c_r1', 'name': 'Road remark 1', 'steps': [step], 'trigger': {'kind': 'rotation'}, 'rotation': 'r_road'},
        {'id': 'c_r2', 'name': 'Road remark 2', 'steps': [step], 'trigger': {'kind': 'rotation'}, 'rotation': 'r_road'},
    ]
    try:
        areas_clean = [sc.clean_area(a) for a in areas_in]
        known = {'areas': {a['id'] for a in areas_clean}, 'rotations': {rot_in['id']}}
        try:
            rot_clean = sc.clean_rotation(rot_in, spec, known)
            cleaned2 = [sc.for_plugin(sc.clean(c, spec, known)) for c in made2]
        except TypeError:
            known = (known['areas'], known['rotations'])
            rot_clean = sc.clean_rotation(rot_in, spec, known)
            cleaned2 = [sc.for_plugin(sc.clean(c, spec, known)) for c in made2]
        for c in cleaned2:
            for st in c['steps']:
                st['text'] = 'Hmm..'
        b.write_conversations(cleaned2, sc.default_settings(spec), 2, areas=[sc.area_for_plugin(a) for a in areas_clean],
                              rotations=[sc.rotation_for_plugin(rot_clean)])
        ok = True
    except Exception as ex:
        print('   the web tool refused the test areas or rotation:', repr(getattr(ex, 'errors', ex)))
        ok = False
    check(ok, "the web tool's own checks accept three drawn areas, a rotation and conversations that use them")
    if ok:
        settle()
        st = b.status()['state']
        cv = st['conversations']
        check((cv['count'], cv.get('areas'), cv.get('rotations'), cv['problem']) == (4, 3, 1, ''), f'the plugin reads all of them from the file the web tool wrote: {cv}')
        u = understood('c_square') or {}
        check((u.get('kind'), u.get('areas'), u.get('inAreas'), u.get('notInAreas')) == ('enter_area', 'a_market,a_cellar', 'a_town', 'a_cellar'),
              f"'on walking into an area' with its areas and both area conditions: {u.get('kind')} {u.get('areas')} / {u.get('inAreas')} / {u.get('notInAreas')}")
        u = understood('c_leave') or {}
        check((u.get('kind'), u.get('areas')) == ('leave_area', 'a_town'), "'on leaving an area'")
        u = understood('c_r1') or {}
        check((u.get('kind'), u.get('rotation')) == ('rotation', 'r_road'), "a member knows its rotation")
        u = understood('r_road') or {}
        check((u.get('kind'), u.get('sec'), u.get('isRotation'), u.get('order'), u.get('groupWait'), u.get('chance'), u.get('combat'), u.get('notInAreas'), u.get('on')) ==
              ('interval', '480-900', '1', '2', '240', '70', '2', 'a_town', '1'),
              f"the rotation's start, chance, wait, order and conditions mean the same on both sides: {u}")
        # the same question to both sides, many times: is this point inside this area?
        rnd = random.Random(20261120)
        asked = differ = skipped = 0
        examples = []
        for a in areas_clean:
            x0, z0, x1, z1 = sg.bbox(a)
            for _ in range(4000):
                x = rnd.uniform(x0 - 30, x1 + 30)
                z = rnd.uniform(z0 - 30, z1 + 30)
                y = rnd.uniform(560, 680)
                # points closer than 5 cm to the outline may fall either way (the plugin counts in single precision)
                if a['shape'] == 'circle':
                    near = abs(math.hypot(x - a['center'][0], z - a['center'][1]) - a['radius']) < 0.05
                else:
                    p = a['points']
                    near = any(sg._seg_dist((x, z), p[i], p[(i + 1) % len(p)]) < 0.05 for i in range(len(p)))
                if near or ('minY' in a and min(abs(y - a['minY']), abs(y - a['maxY'])) < 0.05):
                    skipped += 1
                    continue
                mine = 1 if sg.area_contains(a, x, z, y) else 0
                theirs = dll.CDBanter_AreaTestContains(a['id'].encode(), x, y, z)
                asked += 1
                if mine != theirs:
                    differ += 1
                    examples.append((a['id'], round(x, 2), round(y, 2), round(z, 2), mine, theirs))
        check(asked > 11000 and differ == 0,
              f"'is this point inside?' gets the same answer from the web tool and the plugin: {asked} points asked, {differ} different {examples[:3]}")
        inside = sum(1 for a in areas_clean for _ in [0] if dll.CDBanter_AreaTestContains(a['id'].encode(), a.get('center', a.get('points', [[0, 0]])[0])[0], 615.0,
                                                                                             a.get('center', a.get('points', [[0, 0]])[0])[1]) >= 0)
        check(inside == 3 and dll.CDBanter_AreaTestContains(b'a_gone', 0.0, 0.0, 0.0) == -1, 'the plugin knows exactly the areas the web tool wrote')
    # ---- time of day and weather (web tool 0.5.2, plugin 0.7.2; CONTRACT.md 1 and 6c)
    print('time of day and weather written by the web tool, as the plugin understands them:')
    import re as rx
    not_checked = []
    hdr_path = os.path.join(os.path.dirname(studio), 'src', 'weather_data.h')
    hdr = open(hdr_path, encoding='utf-8').read() if os.path.isfile(hdr_path) else ''
    kinds_c = rx.findall(r'\{"(\w+)", "(\w+)", "([\w ]+)", "', hdr)
    phases_c = [(k, int(a), int(b)) for k, _shown, a, b in rx.findall(r'\{"(\w+)", "(\w+)", (\d+), (\d+)\}', hdr)]

    def minutes(t):
        h, m = t.split(':')
        return int(h) * 60 + int(m)
    check([(o['value'], o['game'], o['label'].lower()) for o in spec['weatherKinds']] == kinds_c and len(kinds_c) == 7,
          f"the web tool's weather kinds are the plugin's, in the same order, with the same names: {[k for k, _g, _s in kinds_c]}")
    check([(o['value'], minutes(o['from']), minutes(o['to'])) for o in spec['dayPhases']] == phases_c and len(phases_c) == 4,
          f"the web tool's parts of the day are the plugin's, with the same hours: {phases_c}")
    sup = set(b.status()['supports'])
    words = {'when:timeBetween', 'when:dayPhaseIs', 'trigger:day_phase', 'when:weatherIs', 'when:weatherIsNot', 'trigger:weather_change'}
    check(words <= sup, f"the plugin tells the web tool it can read the clock and the weather in this game version: missing {sorted(words - sup)}")
    made3 = [
        {'id': 'c_wx', 'name': 'Rain or storm begins', 'steps': [step], 'trigger': {'kind': 'weather_change', 'weather': ['storm', 'rainy']},
         'when': {'timeBetween': {'from': '19:00', 'to': '5:00'}, 'dayPhaseIs': ['night', 'dusk'], 'weatherIs': ['cloudy'], 'weatherIsNot': ['fog', 'sunny']}},
        {'id': 'c_wxany', 'name': 'Any change of weather', 'steps': [step], 'trigger': {'kind': 'weather_change'}},
        {'id': 'c_dawn', 'name': 'Dawn begins', 'steps': [step], 'trigger': {'kind': 'day_phase', 'phases': ['dawn']},
         'when': {'timeBetween': {'from': '06:00', 'to': '24:00'}}},
        {'id': 'c_phase', 'name': 'Any part of the day', 'steps': [step], 'trigger': {'kind': 'day_phase'}},
    ]
    rot3 = {'id': 'r_night', 'name': 'Night remarks', 'enabled': True, 'trigger': {'kind': 'day_phase', 'phases': ['night']},
            'when': {'weatherIsNot': ['rainy'], 'weatherIs': ['windy', 'snowy']}}
    try:
        cleaned3 = [sc.for_plugin(sc.clean(c, spec, {'areas': set(), 'rotations': set()})) for c in made3]
        rot3c = sc.clean_rotation(rot3, spec, {'areas': set(), 'rotations': set()})
        for c in cleaned3:
            for st_ in c['steps']:
                st_['text'] = 'Hmm..'
        b.write_conversations(cleaned3, sc.default_settings(spec), 2, rotations=[sc.rotation_for_plugin(rot3c)])
        ok = cleaned3[0]['when']['timeBetween'] == {'from': '19:00', 'to': '05:00'} and cleaned3[0]['trigger']['weather'] == ['rainy', 'storm']
    except Exception as ex:
        print('   the web tool refused the time and weather test:', repr(getattr(ex, 'errors', ex)))
        ok = False
    check(ok, "the web tool's own checks accept both new starts and all four new conditions (and write 5:00 as 05:00)")
    if ok:
        settle()
        cv = b.status()['state']['conversations']
        check((cv['count'], cv.get('rotations'), cv['problem']) == (4, 1, ''), f'the plugin reads all of them from the file the web tool wrote: {cv}')
        rules = {i: understood(i) or {} for i in ('c_wx', 'c_wxany', 'c_dawn', 'c_phase', 'r_night')}
        check([rules[i].get('kind') for i in rules] == ['weather_change', 'weather_change', 'day_phase', 'day_phase', 'day_phase'] and rules['r_night'].get('isRotation') == '1',
              f"'the weather turns' and 'a part of the day begins' are the same kinds of start on both sides: {[rules[i].get('kind') for i in rules]}")
        # every field, as the plugin's own description of the rule gives it (names in the plugin's order, times as HH:MM-HH:MM)
        want = {'c_wx': {'weather': 'rainy,storm', 'time': '19:00-05:00', 'phaseIs': 'dusk,night', 'weatherIs': 'cloudy', 'weatherIsNot': 'fog,sunny'},
                'c_wxany': {'weather': ''}, 'c_dawn': {'phases': 'dawn', 'time': '06:00-24:00'}, 'c_phase': {'phases': ''},
                'r_night': {'phases': 'night', 'weatherIs': 'snowy,windy', 'weatherIsNot': 'rainy'}}
        for cid, fields in want.items():
            for k, v in fields.items():
                if k not in rules[cid]:
                    not_checked.append(f'{cid}.{k}')
                    continue
                check(rules[cid][k] == v, f"{cid}: '{k}' means the same on both sides: {rules[cid][k]!r} (the web tool wrote {v!r})")
        if not_checked:
            print('  NOT CHECKED  the plugin\'s description of a rule (CDBanter_RuleTestDescribe, src\\bridgetest.inc) does not report these yet,'
                  ' so their meaning is not compared:', ', '.join(sorted({x.split('.')[1] for x in not_checked})))
        now = b.status()['state'].get('now') or {}
        check(all(k in now for k in ('time', 'weather', 'comingUp', 'heldBack')),
              f"the plugin's status file has the time of day, the weather, 'Coming up' and 'held back' the web tool shows: {sorted(k for k in ('time', 'weather', 'comingUp', 'heldBack') if k in now)}")
        os.remove(os.path.join(folder, 'conversations.json'))
        dll.CDBanter_BridgeTestTick()
    # ---- body temperature (plugin 0.7.4, CONTRACT.md). The web tool's side is written at the same time, so the rules are written
    # into the file here directly, in the shape the contract gives, instead of through the web tool's own code.
    print('body temperature in rules and in the status file, as the plugin understands them (the file written directly):')
    import json
    import re as rx
    hdr_t_path = os.path.join(os.path.dirname(studio), 'src', 'temperature_data.h')
    hdr_t = open(hdr_t_path, encoding='utf-8').read() if os.path.isfile(hdr_t_path) else ''
    stages_c = rx.findall(r'\{"(\w+)", "(\w+)", "([\w ]+)", "', hdr_t)
    keys_c = [k for k, _g, _s in stages_c]
    check(keys_c == ['frozen', 'freezing', 'cold', 'normal', 'hot', 'overheating', 'burning'] and
          [g_ for _k, g_, _s in stages_c] == ['Freeze', 'FreezePhase1', 'Cold', 'None', 'Hot', 'BurnPhase1', 'Burn'] and
          [s_ for _k, _g, s_ in stages_c] == ['frozen solid', 'freezing', 'cold', 'normal', 'hot', 'overheating', 'on fire'],
          f"the plugin's stages are the contract's: keys, the game's names, the words shown: {stages_c}")
    spec_t = spec.get('temperatureStages') if isinstance(spec, dict) else None
    if isinstance(spec_t, list) and spec_t and all(isinstance(o, dict) for o in spec_t):
        # keys always; the game's names and the words shown where the web tool lists them (any order)
        theirs = sorted((str(o.get('value', o.get('key'))), o.get('game'), str(o.get('label') or '').lower()) for o in spec_t)
        mine = sorted(stages_c)
        check(len(theirs) == 7 and [t[0] for t in theirs] == [m[0] for m in mine] and
              all((t[1] is None or t[1] == m[1]) and (not t[2] or t[2] == m[2]) for t, m in zip(theirs, mine)),
              f"the web tool's body temperature stages are the plugin's: {theirs}")
    else:
        print('  NOT CHECKED  the web tool does not list the body temperature stages yet (triggers.json "temperatureStages"), so they are not compared')
    step_t = dict(step, text='Hmm..')
    raw = {'contract': 2, 'conversations': [
        {'id': 'c_tcold', 'name': 'Freezing', 'enabled': True, 'steps': [step_t], 'trigger': {'kind': 'temperature_change', 'temperature': ['freezing', 'frozen']},
         'when': {'temperatureIs': ['freezing', 'frozen'], 'temperatureIsNot': ['burning']}},
        {'id': 'c_tany', 'name': 'Any change', 'enabled': True, 'steps': [step_t], 'trigger': {'kind': 'temperature_change', 'temperature': []}},
        {'id': 'c_tnone', 'name': 'No list', 'enabled': True, 'steps': [step_t], 'trigger': {'kind': 'temperature_change'},
         'when': {'temperatureIsNot': ['Normal', 'chilly']}},
        {'id': 'c_tunk', 'name': 'Only a name the plugin does not know', 'enabled': True, 'steps': [step_t], 'trigger': {'kind': 'manual'},
         'when': {'temperatureIs': ['chilly']}},
        {'id': 'c_tmem', 'name': 'Heat remark', 'enabled': True, 'steps': [step_t], 'trigger': {'kind': 'rotation'}, 'rotation': 'r_heat',
         'when': {'temperatureIs': ['burning', 'hot', 'overheating']}}],
        'rotations': [{'id': 'r_heat', 'name': 'Heat remarks', 'enabled': True,
                       'trigger': {'kind': 'temperature_change', 'temperature': ['hot', 'overheating', 'burning']},
                       'when': {'temperatureIsNot': ['frozen']}, 'chancePercent': 100, 'order': 'shuffle'}]}
    cpath = os.path.join(folder, 'conversations.json')
    with open(cpath + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(raw, f)
    os.replace(cpath + '.tmp', cpath)
    settle()
    cv = b.status()['state']['conversations']
    check((cv['count'], cv.get('rotations'), cv['problem']) == (5, 1, ''), f'the plugin reads all of them: {cv}')
    want = {'c_tcold': dict(kind='temperature_change', temperature='frozen,freezing', temperatureIs='frozen,freezing', temperatureIsNot='burning'),
            'c_tany': dict(kind='temperature_change', temperature='', temperatureIs='', temperatureIsNot=''),
            'c_tnone': dict(kind='temperature_change', temperature='', temperatureIsNot='normal,?'),
            'c_tunk': dict(kind='manual', temperatureIs='?'),
            'c_tmem': dict(kind='rotation', rotation='r_heat', temperatureIs='hot,overheating,burning'),
            'r_heat': dict(kind='temperature_change', isRotation='1', temperature='hot,overheating,burning', temperatureIsNot='frozen')}
    for cid, fields in want.items():
        u = understood(cid) or {}
        wrong = {k: (u.get(k), v) for k, v in fields.items() if u.get(k) != v}
        check(not wrong, f"{cid}: its body temperature parts mean what the contract says (stage keys in the plugin's order, '?' = a name it does not know): "
                         f"differences {wrong}")
    st = b.status()
    now = st['state'].get('now') or {}
    words_t = {'when:temperatureIs', 'when:temperatureIsNot', 'trigger:temperature_change'}
    check('temperature' in now and now['temperature'] is None and not (words_t & set(st['supports'])),
          "with the game's tables not checked (as here, the game not running) 'now.temperature' is null and the three words are not offered")
    dll.CDBanter_TempTestView.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int]
    dll.CDBanter_TempTestView.restype = ctypes.c_int
    found = dll.CDBanter_TempTestView(b'cold', 0, 42)
    settle()
    st = b.status()
    check(found == 1 and st['state']['now'].get('temperature') == {'stage': 'cold', 'changing': False, 'forSeconds': 42} and words_t <= set(st['supports']),
          f"once they check out: 'now.temperature' {st['state']['now'].get('temperature')}, and the supports words {sorted(words_t & set(st['supports']))}")
    dll.CDBanter_TempTestView(b'freezing', 1, 3)
    settle()
    check(b.status()['state']['now'].get('temperature') == {'stage': 'freezing', 'changing': True, 'forSeconds': 3},
          f"inside the 5-second hold 'changing' is true: {b.status()['state']['now'].get('temperature')}")
    dll.CDBanter_TempTestView(b'', 0, 0)
    settle()
    os.remove(cpath)
    dll.CDBanter_BridgeTestTick()

    # ---- Visione memories (plugin 0.7.9 / 0.7.10, web tool 0.6.7, CONTRACT.md 6g): rules written by the web tool's own code, as the plugin
    # understands them; the memory list both sides carry; now.visione / now.lastVisione and the supports words
    print('Visione memories in rules and in the status file:')
    mems_path = os.path.join(os.path.dirname(studio), 'data', 'visione.json')
    mems = json.load(open(mems_path, encoding='utf-8'))['memories'] if os.path.isfile(mems_path) else []
    hdr_v = open(os.path.join(os.path.dirname(studio), 'src', 'visione_data.h'), encoding='utf-8').read()
    plugin_keys = rx.findall(r'\{"(cd_seq_[a-z0-9_]+)", "', hdr_v)
    check(len(mems) == 412 and plugin_keys == [m['key'] for m in mems], f"the plugin's memory list is the web tool's: {len(plugin_keys)} and {len(mems)} memories")
    # plugin 0.7.10: its count of each memory's spoken lines is every line of the memory's transcript ("said") that has a voice file
    plugin_lines = [int(n) for n in rx.findall(r'\{"cd_seq_[a-z0-9_]+", "(?:[^"\\]|\\.)*", \d+u, (\d+)\},', hdr_v)]
    voiced = [sum(1 for x in m.get('said', []) if x.get('who')) for m in mems]
    short = [m['key'] for m, n, v in zip(mems, plugin_lines, voiced) if n != v]
    check(len(plugin_lines) == len(mems) and plugin_lines == [m['lines'] for m in mems] and not short,
          f"the plugin counts every voiced line of each memory ('said' in data/visione.json): {sum(plugin_lines)} lines; differing: {short[:5]}")
    if any(t.get('kind') == 'visione_memory' for t in spec.get('triggers', [])):
        made_v = [
            {'id': 'c_vsink', 'name': 'After the sinkhole', 'steps': [step],
             'trigger': {'kind': 'visione_memory', 'memories': ['cd_seq_memory_sinkhole_0001', 'cd_seq_memory_whycowdead_0001_dlc'], 'toTheEnd': True}},
            {'id': 'c_vany', 'name': 'After any memory', 'steps': [step], 'trigger': {'kind': 'visione_memory'}},
        ]
        rot_v = {'id': 'r_mem', 'name': 'Memory talk', 'enabled': True, 'trigger': {'kind': 'visione_memory', 'toTheEnd': True}}
        try:
            cleaned_v = [sc.for_plugin(sc.clean(c, spec, {'areas': set(), 'rotations': set()})) for c in made_v]
            rot_vc = sc.clean_rotation(rot_v, spec, {'areas': set(), 'rotations': set()})
            for c in cleaned_v:
                for st_ in c['steps']:
                    st_['text'] = 'Hmm..'
            b.write_conversations(cleaned_v, sc.default_settings(spec), 2, rotations=[sc.rotation_for_plugin(rot_vc)])
            ok = True
        except Exception as ex:
            print('   the web tool refused the Visione test:', repr(getattr(ex, 'errors', ex)))
            ok = False
        check(ok, "the web tool's own checks accept the start 'after watching a Visione memory' (for some memories, to the end; for any)")
        if ok:
            settle()
            cv = b.status()['state']['conversations']
            check((cv['count'], cv.get('rotations'), cv['problem']) == (2, 1, ''), f'the plugin reads them from the file the web tool wrote: {cv}')
            want = {'c_vsink': dict(kind='visione_memory', memories='cd_seq_memory_sinkhole_0001,cd_seq_memory_whycowdead_0001_dlc', toTheEnd='1'),
                    'c_vany': dict(kind='visione_memory', memories='', toTheEnd='0'),
                    'r_mem': dict(kind='visione_memory', isRotation='1', memories='', toTheEnd='1')}
            for cid, fields in want.items():
                u = understood(cid) or {}
                wrong = {k: (u.get(k), v) for k, v in fields.items() if u.get(k) != v}
                check(not wrong, f"{cid}: the start after a Visione memory means the same on both sides: differences {wrong}")
            os.remove(os.path.join(folder, 'conversations.json'))
            dll.CDBanter_BridgeTestTick()
    else:
        print("  NOT CHECKED  the web tool does not offer the start 'after watching a Visione memory' yet (triggers.json)")

    # ---- plugin 0.7.10 (CONTRACT.md 6a, 6g): the condition on the last memory watched, and a rotation member's priority deciding
    # first. The file as CONTRACT.md describes it, read by the plugin; then the same written by the web tool's own code once it
    # offers them.
    print('the last Visione memory watched, and rotation members by priority (plugin 0.7.10):')
    member = {'trigger': {'kind': 'rotation'}, 'rotation': 'r_after', 'chancePercent': 100, 'repeat': {'mode': 'always', 'times': 1, 'cooldownMinutes': 0}}
    by_hand = [
        dict(member, id='c_bark', name='General bark', steps=[dict(step, text='Hmm..')], priority=0, when={}),
        dict(member, id='c_sinkline', name='After the sinkhole', steps=[dict(step, text='Hmm..')], priority=10,
             when={'lastVisioneIs': ['cd_seq_memory_sinkhole_0001']}),
        dict(member, id='c_cowline', name='After the cow, to the end', steps=[dict(step, text='Hmm..')], priority=10,
             when={'lastVisioneIs': ['cd_seq_memory_whycowdead_0001_dlc', 'cd_seq_memory_sinkhole_0001'], 'lastVisioneToEnd': True}),
        {'id': 'c_endonly', 'name': 'Any memory to the end', 'steps': [dict(step, text='Hmm..')], 'trigger': {'kind': 'manual'},
         'when': {'lastVisioneToEnd': True}},
    ]
    rot_after = {'id': 'r_after', 'name': 'After a memory', 'enabled': True, 'trigger': {'kind': 'visione_memory', 'memories': []}, 'when': {},
                 'chancePercent': 100, 'cooldownMinutes': 0, 'order': 'shuffle'}
    b.write_conversations(by_hand, {}, 2, rotations=[rot_after])
    settle()
    cv = b.status()['state']['conversations']
    check((cv['count'], cv.get('rotations'), cv['problem']) == (4, 1, ''), f'the plugin reads a file shaped as CONTRACT.md describes: {cv}')
    want = {'c_bark': dict(kind='rotation', rotation='r_after', prio='0', lastVisioneIs='', lastVisioneToEnd='0'),
            'c_sinkline': dict(kind='rotation', rotation='r_after', prio='10', lastVisioneIs='cd_seq_memory_sinkhole_0001', lastVisioneToEnd='0'),
            'c_cowline': dict(kind='rotation', prio='10', lastVisioneIs='cd_seq_memory_whycowdead_0001_dlc,cd_seq_memory_sinkhole_0001', lastVisioneToEnd='1'),
            'c_endonly': dict(kind='manual', lastVisioneIs='', lastVisioneToEnd='1'),
            'r_after': dict(kind='visione_memory', isRotation='1', memories='')}
    for cid, fields in want.items():
        u = understood(cid) or {}
        wrong = {k: (u.get(k), v) for k, v in fields.items() if u.get(k) != v}
        check(not wrong, f"{cid}: member priority, lastVisioneIs and lastVisioneToEnd are read as written: differences {wrong}")
    os.remove(os.path.join(folder, 'conversations.json'))
    dll.CDBanter_BridgeTestTick()
    if any(c.get('name') == 'lastVisioneIs' for c in spec.get('conditions', [])):
        made_l = {'id': 'c_lv', 'name': 'After the sinkhole', 'steps': [step], 'trigger': {'kind': 'manual'},
                  'when': {'lastVisioneIs': ['cd_seq_memory_sinkhole_0001'], 'lastVisioneToEnd': True}}
        try:
            cleaned_l = sc.for_plugin(sc.clean(made_l, spec, {'areas': set(), 'rotations': set()}))
            for st_ in cleaned_l['steps']:
                st_['text'] = 'Hmm..'
            b.write_conversations([cleaned_l], sc.default_settings(spec), 2)
            ok = True
        except Exception as ex:
            print('   the web tool refused the condition on the last memory watched:', repr(getattr(ex, 'errors', ex)))
            ok = False
        check(ok, "the web tool's own checks accept the condition 'the last Visione memory watched is ... (watched to the end)'")
        if ok:
            settle()
            u = understood('c_lv') or {}
            check((u.get('lastVisioneIs'), u.get('lastVisioneToEnd')) == ('cd_seq_memory_sinkhole_0001', '1'),
                  f"it means the same on both sides: {u.get('lastVisioneIs')} / {u.get('lastVisioneToEnd')}")
            os.remove(os.path.join(folder, 'conversations.json'))
            dll.CDBanter_BridgeTestTick()
    else:
        print("  NOT CHECKED  the web tool does not offer the conditions lastVisioneIs / lastVisioneToEnd yet (triggers.json 'conditions')")
    try:
        import inspect
        has_prio = 'priority' in inspect.signature(sc.as_member_for_plugin).parameters
    except (AttributeError, TypeError, ValueError):
        has_prio = False
    if has_prio:
        m = sc.as_member_for_plugin(dict(by_hand[0], id='c_px'), 'r_after', 'c_px', priority=7)
        check(m.get('priority') == 7, f"the web tool writes a rotation member's priority: {m.get('priority')}")
    else:
        print("  NOT CHECKED  the web tool still writes every rotation member with priority 0 (convs.as_member_for_plugin)")

    st = b.status()
    now = st['state'].get('now') or {}
    words_v = {'trigger:visione_memory', 'hold_visione', 'when:lastVisioneIs', 'when:lastVisioneToEnd'}
    check(now.get('visione', 'missing') is None and now.get('lastVisione', 'missing') is None and not (words_v & set(st['supports'])),
          "with the game's special-mode table not checked (the game not running) 'now.visione' and 'now.lastVisione' are null and the words are not offered")
    dll.CDBanter_VisioneTestView.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    dll.CDBanter_VisioneTestView.restype = ctypes.c_int
    found = dll.CDBanter_VisioneTestView(b'cd_seq_memory_sinkhole_0001', 1, 42, 0)
    settle()
    st = b.status()
    vis = st['state']['now'].get('visione')
    check(found == 1 and vis == {'watching': True, 'key': 'cd_seq_memory_sinkhole_0001', 'name': 'Sinkhole', 'forSeconds': 42, 'linesSaid': 2, 'lines': 6} and
          words_v <= set(st['supports']), f"while one plays: 'now.visione' {vis}, and the supports words {sorted(words_v & set(st['supports']))}")
    dll.CDBanter_VisioneTestView(b'cd_seq_memory_whycowdead_0001_dlc', 0, 95, 0)
    settle()
    last = b.status()['state']['now'].get('lastVisione') or {}
    check(b.status()['state']['now'].get('visione') is None and last.get('name') == 'The Missing Cow' and last.get('toTheEnd') is False and
          last.get('skippedWhy') == 'only 1 of its 12 lines were said' and last.get('seconds') == 95 and last.get('lines') == 12 and
          next(m['lines'] for m in mems if m['key'] == 'cd_seq_memory_whycowdead_0001_dlc') == 12,
          f"after it: 'now.visione' is null and 'now.lastVisione' names the last one and why it counts as skipped: {last}")
    dll.CDBanter_VisioneTestView(b'', 0, 0, 0)
    settle()

    # ---- plugin 0.5.0 (CONTRACT.md 6t): only during these scenes of the game
    print('only during these scenes of the game (6t), written by the web tool, as the plugin understands it:')
    scenes = json.load(open(os.path.join(os.path.dirname(studio), 'data', 'scenes.json'), encoding='utf-8'))['scenes']
    hdr_s = re.findall(r'\{"(cd_[a-z0-9_]+)", "((?:[^"\\]|\\.)*)"\}', open(os.path.join(os.path.dirname(studio), 'src', 'scene_data.h'), encoding='utf-8').read())
    check(sorted((s['key'], s['en']) for s in scenes) == [(k, n.replace('\\"', '"')) for k, n in hdr_s], f"the plugin's scenes are the web tool's: {len(hdr_s)} and {len(scenes)}")
    bea = 'cd_seq_quest_bloodcoronation_3350_dlc'
    c_sc = sc.for_plugin(sc.clean({'id': 'c_sc', 'name': 'In the scene', 'steps': [step], 'trigger': {'kind': 'combat_start'},
                                   'when': {'duringScenes': [bea, 'cd_boss_airplane_9000']}}, spec, {'areas': set(), 'rotations': set()}))
    for st_ in c_sc['steps']:
        st_['text'] = 'Hmm..'
    c_cut = sc.for_plugin(sc.clean({'id': 'c_cut', 'name': 'After the cutscene', 'steps': [step],
                                    'trigger': {'kind': 'cutscene_ended', 'cutscenes': [bea + '#2', 'cd_boss_airplane_9000']}}, spec, {'areas': set(), 'rotations': set()}))
    c_cut['steps'][0]['text'] = 'Hmm..'
    b.write_conversations([c_sc, c_cut], sc.default_settings(spec), 2)
    settle()
    got_c = understood('c_cut') or {}
    check(got_c.get('kind') == 'cutscene_ended' and got_c.get('cutscenes') == bea + '#2,cd_boss_airplane_9000',
          f"'when a cutscene ends' (6u) arrives in the plugin: {got_c.get('kind')}, {got_c.get('cutscenes')}")
    check((understood('c_sc') or {}).get('duringScenes') == bea + ',cd_boss_airplane_9000', f"both scenes arrive in the plugin: {(understood('c_sc') or {}).get('duringScenes')}")
    os.remove(os.path.join(folder, 'conversations.json'))
    dll.CDBanter_SceneTestView.argtypes = [ctypes.c_char_p]
    dll.CDBanter_SceneTestView.restype = ctypes.c_int
    found = dll.CDBanter_SceneTestView(bea.encode())
    settle()
    st = b.status()['state']
    want_s = {'key': bea, 'name': "Discover Beatrice Azerian's Corpse", 'running': True}
    got_s = (st.get('scenesSeen') or [{}])[0]                # now.scenes needs a world: checked in src/scenetest.inc
    check(found == 1 and {k: got_s.get(k) for k in want_s} == want_s and st['now'].get('scenes', 'missing') is None,
          f"the web tool is told the scene just seen; without a world, no scene runs 'now': {got_s}")
    check([x.get('key') for x in st.get('cutscenesSeen') or []] == [bea + '#2'], f"and the cutscene that just ended: {st.get('cutscenesSeen')}")
    dll.CDBanter_SceneTestView(b'')
    settle()

    # ---- plugin 0.9.0 / web tool 0.8.0 (CONTRACT.md 6l): a dialogue in a rotation keeps its own start. The web tool's own code
    # decides each member's role (convs.member_role) and writes it (convs.as_member_for_plugin); the plugin reads the same role,
    # its own start, chance and how often - and an older plugin would still see a member that waits for its rotation.
    print('a dialogue in a rotation keeps its own start (6l), written by the web tool, as the plugin understands it:')
    rot6l = [{'id': 'r_vis6l', 'name': 'Kliff: Visione Rotation', 'enabled': True, 'trigger': {'kind': 'visione_memory', 'memories': [], 'toTheEnd': True},
              'chancePercent': 100, 'cooldownMinutes': 0, 'order': 'shuffle'},
             {'id': 'r_talk6l', 'name': 'Kliff & Companions Dialogue', 'enabled': True, 'trigger': {'kind': 'interval', 'minMinutes': 2, 'maxMinutes': 15},
              'when': {'questsDone': [1000509]}, 'chancePercent': 100, 'cooldownMinutes': 0, 'order': 'shuffle'}]
    dlg6l = {
        'c_arch': {'id': 'c_arch', 'name': 'Visione: Codex Entry 7#', 'steps': [step],
                   'trigger': {'kind': 'visione_memory', 'memories': ['cd_seq_memory_alustin_journal_0006']},
                   'chancePercent': 60, 'repeat': {'mode': 'once', 'times': 1, 'cooldownMinutes': 0}, 'priority': 2},
        'c_gen': {'id': 'c_gen', 'name': 'Kliff: Visione - Another memory...', 'steps': [step], 'trigger': {'kind': 'manual'}},
        'c_myur': {'id': 'c_myur', 'name': "Kliff & Oongka - Myurdin's whereabouts", 'steps': [step], 'trigger': {'kind': 'companion_joined', 'who': ['Oongka']}},
        'c_quiet': {'id': 'c_quiet', 'name': 'Kliff: Quiet...', 'steps': [step], 'trigger': {'kind': 'idle', 'afterMinutes': 8}},
        'c_often': {'id': 'c_often', 'name': 'Now and then', 'steps': [step], 'trigger': {'kind': 'interval', 'minMinutes': 5, 'maxMinutes': 9}},
    }
    # (member, rotation, the id it is written under, the role 6l gives it)
    plan6l = [('c_arch', 'r_vis6l', 'm_arch', 'particular'), ('c_gen', 'r_vis6l', 'm_gen', 'backup'), ('c_myur', 'r_talk6l', 'm_myur', 'own'),
              ('c_quiet', 'r_talk6l', 'm_quiet', 'own'), ('c_often', 'r_talk6l', 'm_often', 'backup')]
    try:
        known6 = {'areas': set(), 'rotations': {r['id'] for r in rot6l}}
        try:
            rots6 = {r['id']: sc.clean_rotation(r, spec, known6) for r in rot6l}
            clean6 = {k: sc.clean(c, spec, known6) for k, c in dlg6l.items()}
        except TypeError:
            known6 = (known6['areas'], known6['rotations'])
            rots6 = {r['id']: sc.clean_rotation(r, spec, known6) for r in rot6l}
            clean6 = {k: sc.clean(c, spec, known6) for k, c in dlg6l.items()}
        written6, roles6 = [], {}
        for cid, rid, gid, _want in plan6l:
            g = sc.for_plugin(clean6[cid])
            for st_ in g['steps']:
                st_['text'] = 'Hmm..'
            role = sc.member_role(clean6[cid].get('trigger'), rots6[rid].get('trigger'))
            roles6[gid] = role
            written6.append(sc.as_member_for_plugin(g, rid, gid, None, role=role, own_start=g['trigger'] if role != 'backup' else None))
        b.write_conversations(written6, sc.default_settings(spec), 2, rotations=[sc.rotation_for_plugin(r) for r in rots6.values()])
        ok6 = True
    except Exception as ex:
        print('   the web tool could not write the members:', repr(getattr(ex, 'errors', ex)))
        ok6 = False
    check(ok6, "the web tool's own code writes rotation members with their roles (convs.member_role, as_member_for_plugin)")
    if ok6:
        check({g: r for g, r in roles6.items()} == {gid: want for _c, _r, gid, want in plan6l},
              f"the web tool gives the roles 6l describes (one memory of 'any memory' = particular; by hand = backup; another kind = own; "
              f"the same timing kind = backup): {roles6}")
        check(all(w['trigger'] == {'kind': 'rotation'} and w['rotation'] for w in written6) and
              all(('rotationRole' in w) == (roles6[w['id']] != 'backup') for w in written6),
              "every member is written with the start 'when its rotation picks it' (older plugins see no change); only particular and own ones "
              "carry rotationRole and ownStart")
        settle()
        cv = b.status()['state']['conversations']
        u6 = {gid: understood(gid) or {} for _c, _r, gid, _w in plan6l}
        got = {gid: (u.get('role'), u.get('kind'), u.get('rotation')) for gid, u in u6.items()}
        want6 = {'m_arch': ('particular', 'visione_memory', 'r_vis6l'), 'm_gen': ('backup', 'rotation', 'r_vis6l'),
                 'm_myur': ('own', 'companion_joined', 'r_talk6l'), 'm_quiet': ('own', 'idle', 'r_talk6l'), 'm_often': ('backup', 'rotation', 'r_talk6l')}
        check((cv['count'], cv.get('rotations'), cv['problem']) == (5, 2, '') and got == want6,
              f"the plugin arms each by its role: particular and own by their own start, backups by their rotation: {got}")
        ua = u6['m_arch']
        check((ua.get('memories'), ua.get('toTheEnd'), ua.get('chance'), ua.get('repeat'), ua.get('prio')) ==
              ('cd_seq_memory_alustin_journal_0006', '0', '60', '0,1,0', '2') and u6['m_quiet'].get('sec') == '480-480',
              f"its own start, chance, how often and priority arrive: {(ua.get('memories'), ua.get('toTheEnd'), ua.get('chance'), ua.get('repeat'), ua.get('prio'))}, "
              f"after a quiet while {u6['m_quiet'].get('sec')} s")
        check('rotation:own_start' in b.status()['supports'], "the plugin lists 'rotation:own_start' in state.json")
        os.remove(os.path.join(folder, 'conversations.json'))
        dll.CDBanter_BridgeTestTick()
        settle()

    # ---- plugin 0.9.1 / web tool 0.8.2 (CONTRACT.md 6m): what a rotation does when the dialogue it lands on cannot play. The web
    # tool's own code keeps the choice (convs.clean_rotation) and writes it for the plugin (convs.rotation_for_plugin: only "wait" is
    # written, "another" is what every plugin does without it); the plugin reads the same choice.
    print('what a rotation does when the one it lands on cannot play (6m), written by the web tool, as the plugin understands it:')
    check('rotation:if_pick_cannot_play' in b.status()['supports'], "the plugin lists 'rotation:if_pick_cannot_play' in state.json")
    base6m = {'enabled': True, 'trigger': {'kind': 'interval', 'minMinutes': 5, 'maxMinutes': 9}, 'chancePercent': 100, 'cooldownMinutes': 0,
              'order': 'shuffle'}
    raw6m = [dict(base6m, id='r_wait6m', name='Waits', ifPickCannotPlay='wait'), dict(base6m, id='r_other6m', name='Picks another', ifPickCannotPlay='another'),
             dict(base6m, id='r_unset6m', name='Not set')]
    known6m = {'areas': set(), 'rotations': {r['id'] for r in raw6m}}
    try:
        try:
            rots6m = [sc.clean_rotation(r, spec, known6m) for r in raw6m]
            mem6m = sc.clean({'id': 'c_m6m', 'name': 'Member', 'steps': [step], 'trigger': {'kind': 'manual'}}, spec, known6m)
        except TypeError:
            known6m = (known6m['areas'], known6m['rotations'])
            rots6m = [sc.clean_rotation(r, spec, known6m) for r in raw6m]
            mem6m = sc.clean({'id': 'c_m6m', 'name': 'Member', 'steps': [step], 'trigger': {'kind': 'manual'}}, spec, known6m)
        ok6m = True
    except Exception as ex:
        print('   the web tool could not keep the rotations:', repr(getattr(ex, 'errors', ex)))
        ok6m = False
    if ok6m and 'ifPickCannotPlay' not in rots6m[0]:
        print("  NOT CHECKED  the web tool does not keep a rotation's 'ifPickCannotPlay' yet (convs.clean_rotation)")
    elif ok6m:
        check([r.get('ifPickCannotPlay') for r in rots6m] == ['wait', 'another', 'another'],
              f"the web tool keeps the choice, 'another' when it is not set: {[r.get('ifPickCannotPlay') for r in rots6m]}")
        try:
            sc.clean_rotation(dict(base6m, id='r_odd6m', name='Odd', ifPickCannotPlay='sometimes'), spec, known6m)
            odd_refused = False
        except Exception:
            odd_refused = True
        check(odd_refused, "the web tool refuses a choice that is neither 'another' nor 'wait'")
        written6m = [sc.rotation_for_plugin(r) for r in rots6m]
        check([w.get('ifPickCannotPlay') for w in written6m] == ['wait', None, None],
              f"the web tool writes 'ifPickCannotPlay' only when it is 'wait': {[w.get('ifPickCannotPlay') for w in written6m]}")
        g6m = sc.for_plugin(mem6m)
        for st_ in g6m['steps']:
            st_['text'] = 'Hmm..'
        b.write_conversations([sc.as_member_for_plugin(g6m, 'r_wait6m', 'm_m6m', None)], sc.default_settings(spec), 2, rotations=written6m)
        settle()
        cv = b.status()['state']['conversations']
        got6m = {r['id']: (understood(r['id']) or {}).get('ifPick') for r in raw6m}
        check((cv['count'], cv.get('rotations'), cv['problem']) == (1, 3, '') and
              got6m == {'r_wait6m': 'wait', 'r_other6m': 'another', 'r_unset6m': 'another'},
              f"the plugin reads each rotation's choice as the web tool meant it: {got6m}")
        os.remove(os.path.join(folder, 'conversations.json'))
        dll.CDBanter_BridgeTestTick()
        settle()

    # ---- plugin 0.9.2 / web tool 0.8.3 (CONTRACT.md 6n): multiple starts on one dialogue (standalone + rotation member)
    # and test_trigger with triggerIndex.
    print('multiple starts on one dialogue (6n), written by the web tool, as the plugin understands them:')
    check('multi_trigger' in b.status()['supports'], "the plugin lists 'multi_trigger' in state.json")
    rot6n_raw = {'id': 'r_vis6n', 'name': 'Vis6n', 'enabled': True,
                 'trigger': {'kind': 'visione_memory', 'memories': [], 'toTheEnd': True},
                 'chancePercent': 100, 'cooldownMinutes': 0, 'order': 'shuffle'}
    known6n = {'areas': set(), 'rotations': {'r_vis6n'}}
    c_multi6n_raw = {
        'id': 'c_multi6n', 'name': 'Multi standalone', 'steps': [step],
        'trigger': {'kind': 'enter_region', 'regions': [1102]},
        'extraTriggers': [
            {'kind': 'combat_start'},
            {'kind': 'knowledge_learned', 'knowledge': [7005]},
        ],
    }
    c_mem6n_raw = {
        'id': 'c_mem6n', 'name': 'Multi member', 'steps': [step],
        'trigger': {'kind': 'visione_memory', 'memories': ['cd_seq_memory_alustin_journal_0006'], 'toTheEnd': False},
        'extraTriggers': [
            {'kind': 'combat_start'},
            {'kind': 'visione_memory', 'memories': [], 'toTheEnd': True},
        ],
        'chancePercent': 100, 'repeat': {'mode': 'always', 'cooldownMinutes': 0},
    }
    rot6n = sc.clean_rotation(rot6n_raw, spec, known6n)
    c_multi6n = sc.clean(c_multi6n_raw, spec, known6n)
    c_mem6n = sc.clean(c_mem6n_raw, spec, known6n)
    g_multi6n = sc.for_plugin(c_multi6n)
    # Also verify trigger-local requireMissionsDone arrives intact on start 1
    g_multi6n['extraTriggers'][0]['requireMissionsDone'] = [1000460]
    g_mem6n = sc.for_plugin(c_mem6n)
    for g_ in (g_multi6n, g_mem6n):
        for st_ in g_['steps']:
            st_['text'] = 'Hmm..'
    rm6n = sc.member_role_multi(sc.conv_triggers(g_mem6n), rot6n['trigger'])
    check((rm6n['role'], len(rm6n['ownStarts']), rm6n['alsoBackup']) == ('particular', 2, True),
          f"the web tool classifies a multi-start member into role + ownStarts + alsoBackup: {rm6n}")
    extra_own6n = [{'role': r_, 'trigger': t_} for r_, t_ in rm6n['ownStarts'][1:]]
    mem6n_out = sc.as_member_for_plugin(
        g_mem6n, 'r_vis6n', 'm_multi6n', None,
        role=rm6n['role'], own_start=rm6n['ownStarts'][0][1],
        extra_own_starts=extra_own6n, also_backup=rm6n['alsoBackup'],
    )
    check('extraTriggers' not in mem6n_out and mem6n_out.get('alsoBackup') is True and len(mem6n_out.get('extraOwnStarts') or []) == 1,
          f"rotation member wire shape has extraOwnStarts + alsoBackup and no extraTriggers: {list(mem6n_out)}")
    b.write_conversations([g_multi6n, mem6n_out], sc.default_settings(spec), 2, rotations=[sc.rotation_for_plugin(rot6n)])
    settle()
    cv6n = b.status()['state']['conversations']
    u_multi = understood('c_multi6n') or {}
    u_mem = understood('m_multi6n') or {}
    check((cv6n['count'], cv6n.get('rotations'), cv6n['problem']) == (2, 1, ''),
          f"the plugin loads multi-start standalone and rotation member cleanly: {cv6n}")
    check((u_multi.get('kind'), u_multi.get('extra'), u_multi.get('extraKinds'), u_multi.get('reqMDone')) ==
          ('enter_region', '2', 'combat_start,knowledge_learned', '1:1000460'),
          f"the plugin reads extraTriggers and trigger-local requireMissionsDone as written: "
          f"{(u_multi.get('kind'), u_multi.get('extra'), u_multi.get('extraKinds'), u_multi.get('reqMDone'))}")
    check((u_mem.get('role'), u_mem.get('kind'), u_mem.get('extra'), u_mem.get('extraKinds'), u_mem.get('alsoBackup')) ==
          ('particular', 'visione_memory', '1', 'combat_start', '1'),
          f"the plugin reads rotation member extraOwnStarts and alsoBackup as written: "
          f"{(u_mem.get('role'), u_mem.get('kind'), u_mem.get('extra'), u_mem.get('extraKinds'), u_mem.get('alsoBackup'))}")
    req6n, err6n = b.send('test_trigger', conversationId='c_multi6n', triggerIndex=1)
    dll.CDBanter_BridgeTestTick()
    lr6n = b.status()['lastRequest']
    check(err6n is None and req6n.get('triggerIndex') == 1 and lr6n.get('ok') is True,
          f"test_trigger with triggerIndex=1 reaches the plugin and runs: req={req6n} err={err6n} lr={lr6n}")
    b.send('stop')
    dll.CDBanter_BridgeTestTick()
    os.remove(os.path.join(folder, 'conversations.json'))
    dll.CDBanter_BridgeTestTick()
    settle()

    # ---- lines that play only if, branches, variables (plugin 0.8.0, CONTRACT.md 6k): what the web tool's own code publishes, as
    # the plugin reads and plays it; the plugin's walk compared with the page's own walkPath (studio\web\branchlogic.js)
    print('lines that play only if, branches and variables written by the web tool, as the plugin understands and plays them:')
    import json as _json
    NODE = shutil.which('node')
    K = {'speaker': 'Kliff', 'lineKey': 'k1', 'voice': 'unique_kliff', 'pauseBeforeMs': 0, 'durationMs': 1500}
    O = {'speaker': 'Oongka', 'lineKey': 'o1', 'voice': 'unique_oongka', 'pauseBeforeMs': 300, 'durationMs': 1200}
    D = {'speaker': 'Damian', 'lineKey': 'd1', 'voice': 'unique_damian', 'pauseBeforeMs': 300, 'durationMs': 1100}

    def ln(base, **kw):
        return dict(base, **kw)

    def br(*ways, otherwise=None, if_none=None):
        b_ = {'type': 'branch', 'branches': [{'if': c, 'label': '', 'steps': list(st)} for c, st in ways]}
        if otherwise is not None:
            b_['else'] = {'label': '', 'steps': otherwise}
        if if_none:
            b_['ifNone'] = if_none
        return b_

    made6k = [
        # the contract's example: the user's three scenarios in one dialogue
        {'id': 'c_who', 'name': 'Who is with me', 'steps': [
            ln(K, lineKey='k1'),
            br(({'present': ['Oongka']}, [ln(O, lineKey='o1')]), ({'present': ['Damian']}, [ln(D, lineKey='d1')]), otherwise=[ln(K, lineKey='k2')],
               if_none='stop'),
            ln(D, lineKey='d2', **{'if': {'present': ['Damian']}}),
            br(({'played': 'this', 'is': '>=', 'value': 2}, [ln(K, lineKey='k3', do=[{'add': 'times_annoyed', 'by': 1}])]), if_none='continue'),
            ln(K, lineKey='k4')],
         'trigger': {'kind': 'manual'}, 'setFlags': ['met_both'], 'do': [{'set': 'mood', 'to': 'grumpy'}]},
        # the web tool's own "Listen as if..." case (studio\tests\test_branching.py)
        {'id': 'c_listen', 'name': 'Listening', 'steps': [
            ln(K, lineKey='k1'),
            br(({'present': ['Oongka']}, [ln(O, lineKey='o1')]), ({'present': ['Damian']}, [ln(D, lineKey='d1')])),
            ln(D, lineKey='d1', **{'if': {'present': ['Damian']}}),
            ln(K, lineKey='k_counted', do=[{'add': 'n', 'by': 1}]),
            br(({'var': 'n', 'is': '>=', 'value': 1}, [ln(K, lineKey='k_seen')]), if_none='continue'),
            br(({'played': 'this', 'is': '=', 'value': 2}, [ln(K, lineKey='k_third')]), if_none='continue'),
            ln(O, lineKey='o_last')], 'trigger': {'kind': 'manual'}},
        # groups, words, nested branches, an unconditional line inside a way
        {'id': 'c_groups', 'name': 'Groups', 'steps': [
            ln(K, lineKey='g0'),
            ln(K, lineKey='g1', **{'if': {'not': {'any': [{'present': ['Damian']}, {'var': 'mood', 'is': '=', 'value': 'grumpy'}]}}}),
            br(({'all': [{'present': ['Oongka']}, {'var': 'n', 'is': '<', 'value': 3}]},
                [br(({'var': 'mood', 'is': 'set'}, [ln(O, lineKey='g2')]), otherwise=[ln(O, lineKey='g3'), ln(D, lineKey='g4')])]),
               if_none='continue'),
            ln(K, lineKey='g5', **{'if': {'var': 'mood', 'is': '!=', 'value': 3}})], 'trigger': {'kind': 'manual'}},
        # Damiane's line always plays: she must be with you
        {'id': 'c_req', 'name': 'Needed', 'steps': [ln(K, lineKey='r1'), ln(D, lineKey='r2'), br(({'present': ['Oongka']}, [ln(O, lineKey='r3')]))],
         'trigger': {'kind': 'manual'}},
    ]
    try:
        clean6k = [sc.clean(c, spec) for c in made6k]
        out6k = []
        for c in clean6k:
            g = sc.for_plugin(c)
            g['steps'] = sc.map_lines(g['steps'], lambda st: dict(st, text=st['lineKey'] + '.'))
            out6k.append(g)
        b.write_conversations(out6k, sc.default_settings(spec), 2)
        ok6k = True
    except Exception as ex:          # an older web tool without 6k
        print('   the web tool refused the dialogues with branches:', getattr(ex, 'errors', ex))
        ok6k = False
    check(ok6k and all(sc.uses_branching(c) for c in clean6k[:3]),
          "the web tool's own checks accept the contract's example (the user's three scenarios), its own 'Listen as if' case, groups and nested branches")
    if ok6k:
        dll.CDBanter_BridgeTestTick()
        st = b.status()['state']
        check((st['conversations']['count'], st['conversations']['problem']) == (len(made6k), '') and 'branching' in st['supports'],
              f"the plugin lists 'branching' and reads every one of them: {st['conversations']}")
        for c in clean6k:
            u = understood(c['id']) or {}
            mine = set(filter(None, u.get('need', '').split(',')))
            theirs = set(sc.required_speakers(c['steps'])) | set((c.get('when') or {}).get('present') or [])
            check(mine == theirs and u.get('branching') == ('1' if sc.uses_branching(c) else '0') and
                  int(u.get('steps', -1)) == sc.count_lines(c['steps']),
                  f"{c['id']}: who must be with you is the web tool's own answer ({sorted(mine)} / {sorted(theirs)}); every line at any depth is read "
                  f"({u.get('steps')} of {sc.count_lines(c['steps'])})")
        u = understood('c_who') or {}
        check(u.get('do') == 'mood = \'grumpy\'' and u.get('set') == 'met_both',
              f"c_who: what it changes once it has played: '{u.get('do')}', flags on: '{u.get('set')}'")

        # the whole path, situation by situation: the plugin's walk and the page's (only who is with you, variables and how often it
        # played count here; every speaker of a line that always plays is with you, as the plugin needs them to start)
        dll.CDBanter_BranchTestWalk.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
        dll.CDBanter_BranchTestWalk.restype = ctypes.c_int

        def plugin_walk(cid, sit):
            buf = ctypes.create_string_buffer(8000)
            if not dll.CDBanter_BranchTestWalk(cid.encode(), _json.dumps(sit).encode(), buf, 8000):
                return None
            r = _json.loads(buf.value.decode('utf-8'))
            return [r['lines'], r['end']]

        sits = {
            'c_who': [{'with': []}, {'with': ['Oongka']}, {'with': ['Damian']}, {'with': ['Oongka', 'Damian']}, {'with': ['Oongka'], 'played': 2},
                      {'with': [], 'played': 3, 'vars': {'times_annoyed': 4}}],
            'c_listen': [{'with': ['Oongka']}, {'with': ['Oongka'], 'played': 2}, {'with': ['Oongka', 'Damian']}, {'with': ['Oongka'], 'vars': {'n': -5}}],
            'c_groups': [{'with': ['Oongka']}, {'with': ['Oongka'], 'vars': {'mood': 'grumpy'}}, {'with': ['Oongka', 'Damian']},
                         {'with': ['Oongka'], 'vars': {'n': 3}}, {'with': ['Oongka'], 'vars': {'mood': 3}}, {'with': [], 'vars': {'mood': True}}],
            'c_req': [{'with': ['Damian']}, {'with': ['Damian', 'Oongka']}],
        }
        # the contract's own words for its example: "With Oongka: Kliff, Oongka, (Damiane's line skipped), Kliff. With neither: Kliff,
        # 'Just me, then.', Kliff. Played twice before: the 'Again? Really?' line plays"
        want_who = {0: [['k1', 'k2', 'k4'], None], 1: [['k1', 'o1', 'k4'], None], 2: [['k1', 'd1', 'd2', 'k4'], None],
                    4: [['k1', 'o1', 'k3', 'k4'], None]}
        for i, want in want_who.items():
            got = plugin_walk('c_who', sits['c_who'][i])
            check(got == want, f"c_who as the contract says, {sits['c_who'][i]}: {got}")
        js = None
        if NODE:
            web = os.path.join(studio, 'web', 'branchlogic.js')
            script = ("const L = require(" + _json.dumps(web) + ");"
                      "const d = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
                      "const out = {};"
                      "for (const c of d.convs) out[c.id] = (d.sits[c.id] || []).map(s => {"
                      " const p = L.walkPath(c, Object.assign({vars: {}, playedOther: {}, other: true, as: 'Kliff'}, s));"
                      " return [p.lines.map(x => x.step.lineKey), p.end ? p.end.path : null]; });"
                      "out.vars = d.vars.map(([v, op, w]) => L.varHolds(v === null ? undefined : v, op, w === null ? undefined : w));"
                      "process.stdout.write(JSON.stringify(out));")
            var_cases = [(None, '<', 3), (None, '=', 0), (None, '>', 0), (None, '=', 'x'), (None, '!=', 'x'), ('high', '>', 1), ('high', '!=', 1),
                         ('high', '=', 'high'), ('high', '=', 'High'), (True, '=', True), (1, '=', True), (2, '>=', 2), (2.0, '=', 2), (2.5, '<', 3),
                         (True, 'set', None), (None, 'unset', None), (0, 'unset', None), (0, 'set', None), (True, '!=', 1), (-4, '<=', -4),
                         ('7', '=', 7), (7, '=', '7'), (1000000000000, '>', 999999999999.5)]
            nr = subprocess.run([NODE, '-e', script], input=_json.dumps({'convs': clean6k, 'sits': sits, 'vars': var_cases}), capture_output=True, text=True,
                               encoding='utf-8', timeout=60)
            if nr.returncode == 0:
                js = _json.loads(nr.stdout)
            else:
                print('   node could not run the page\'s rules:', nr.stderr[-400:])
        if js is None:
            print("  NOT CHECKED  the page's own walk (Node is not installed, or the web tool has no branchlogic.js)")
        else:
            diffs = []
            for cid, ss in sits.items():
                for k, sit in enumerate(ss):
                    mine = plugin_walk(cid, sit)
                    if mine != js[cid][k]:
                        diffs.append((cid, sit, mine, js[cid][k]))
            check(not diffs, f"the plugin walks every dialogue the way the page's 'Listen as if...' does: {sum(len(v) for v in sits.values())} "
                             f"situations, differences {diffs}")
            dll.CDBanter_VarTestHolds.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p]
            dll.CDBanter_VarTestHolds.restype = ctypes.c_int
            mine = [dll.CDBanter_VarTestHolds(_json.dumps(v).encode(), op.encode(), _json.dumps(w).encode()) == 1 for v, op, w in var_cases]
            server = [sc.var_holds(v, op, w) for v, op, w in var_cases]
            check(mine == server == js['vars'],
                  f"a variable compares the same in the plugin, the web tool and its page: {len(var_cases)} cases, differences "
                  f"{[(c, m, s_, j) for c, m, s_, j in zip(var_cases, mine, server, js['vars']) if not m == s_ == j]}")

        # playing it in the game: the path the web tool can show (playing.path)
        dll.CDBanter_LineTestBegin()
        req, err = b.send('play_conversation', conversationId='c_who')
        dll.CDBanter_BridgeTestTick()
        pl = b.status()['state'].get('playing') or {}
        check(err is None and pl.get('id') == 'c_who' and pl.get('path') == 'steps[0]' and pl.get('of') == 7,
              f"a dialogue with branches plays from the web tool; 'playing' names the line's path in the file: {pl}")
        b.send('stop')
        dll.CDBanter_BridgeTestTick()

        # variables in the memory file: the web tool's set_var, and its reading of the file (an older file's flags included)
        pid = '00000000c0ffee42'
        mem_dir = os.path.join(folder, 'memory')
        os.makedirs(mem_dir, exist_ok=True)
        sb.write_json_atomic(os.path.join(mem_dir, pid + '.json'),
                             {'contract': 2, 'playthrough': pid, 'updatedMs': 1, 'clock': 5, 'played': {},
                              'flags': {'met_oongka': {'on': True, 'ms': 1, 'clock': 3}, 'left_town': {'on': False, 'ms': 2, 'clock': 4}}})
        dll.CDBanter_MemoryTestUse.argtypes = [ctypes.c_char_p, ctypes.c_int]
        dll.CDBanter_MemoryTestUse(pid.encode(), 5)          # the loaded save is at story clock 5
        results = []
        for name, value in (('mood', 'grumpy'), ('times_annoyed', 3), ('met_hermit', True), ('left_town', None), ('ratio', 2.5)):
            req, err = b.send('set_var', name=name, value=value)
            dll.CDBanter_BridgeTestTick()
            results.append((err, b.status()['lastRequest']))
        req, err = b.send('set_var', name='bad name', value=1)
        dll.CDBanter_MemoryTestSave()
        m = b.memory(pid, 10) or {}
        got = {v['name']: v['value'] for v in m.get('vars') or []}
        check(all(e is None and lr['ok'] for e, lr in results) and results[0][1]['message'].startswith('Variable mood is now \'grumpy\'') and err,
              f"the web tool's 'set_var' sets or clears a variable in the playthrough (and refuses a name that is not usable): {[lr['message'] for _, lr in results]}")
        check(got == {'mood': 'grumpy', 'times_annoyed': 3, 'met_hermit': True, 'left_town': None, 'ratio': 2.5, 'met_oongka': True} and not m.get('flags') and
              m.get('error') == '',
              f"the web tool reads the variables from the plugin's memory file as 6k describes (an older file's flags become variables): {got}")
print('link checks failed:', failed)
failed_link = failed

# ---- 0.4.0 (CONTRACT.md 6o): moving an existing install from bin64\CDBanter to bin64\CrimsonDialogue
print('moving an existing install to the new folder name (bin64\\CDBanter -> bin64\\CrimsonDialogue):')
import json as _json2


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        _json2.dump(data, f)


def read_bytes(path):
    with open(path, 'rb') as f:
        return f.read()


def log_text():
    return open(log, encoding='utf-8', errors='replace').read()


game = os.path.join(out, 'move', 'bin64')
shutil.rmtree(os.path.dirname(game), ignore_errors=True)
old_dir, new_dir = os.path.join(game, 'CDBanter'), os.path.join(game, 'CrimsonDialogue')
old_files = {
    'memory\\00000000c0ffee01.json': {'contract': 2, 'playthrough': '00000000c0ffee01', 'clock': 7, 'played': {'c_a': {'times': 2}},
                                      'vars': {'mood': {'value': 'grumpy'}}},
    'memory\\00000000c0ffee02.json': {'contract': 2, 'playthrough': '00000000c0ffee02', 'clock': 3, 'played': {}},
    'settings.json': {'contract': 2, 'hearingRangeMeters': 60, 'menuWidth': 1000},
    'conversations.json': {'contract': 2, 'conversations': [{'id': 'old_one', 'name': 'From the old folder', 'steps': []}]},
    'state.json': {'contract': 2, 'plugin': '0.9.2'},
    'request.json': {'contract': 2, 'seq': 77, 'action': 'stop'},
}
for name, data in old_files.items():
    write_json(os.path.join(old_dir, name), data)
with open(os.path.join(old_dir, 'settings.json.tmp'), 'w') as f:      # a half-written leftover
    f.write('{')
old_before = {name: read_bytes(os.path.join(old_dir, name)) for name in list(old_files) + ['settings.json.tmp']}
# the web tool (its own writer) already put its conversations into the new folder, before the game started
newer = {'contract': 2, 'conversations': [{'id': 'new_one', 'name': 'Saved by the web tool', 'steps': []}]}
if os.path.isfile(os.path.join(studio, 'bridge.py')):
    os.makedirs(new_dir, exist_ok=True)
    sb.write_json_atomic(os.path.join(new_dir, 'conversations.json'), newer)
else:
    write_json(os.path.join(new_dir, 'conversations.json'), newer)
web_conv = read_bytes(os.path.join(new_dir, 'conversations.json'))
dll.CDBanter_FolderMoveTest.argtypes = [ctypes.c_wchar_p]
log_before = len(log_text())
moved = dll.CDBanter_FolderMoveTest(game)
said = log_text()[log_before:]
copied_ok = all(os.path.isfile(os.path.join(new_dir, n)) and read_bytes(os.path.join(new_dir, n)) == old_before[n]
                for n in old_files if n != 'conversations.json')
check(moved == 5 and copied_ok,
      f"the playthrough memories (memory\\*.json), settings.json, state.json and request.json are copied into the new folder as they "
      f"were: {moved} file(s)")
check(read_bytes(os.path.join(new_dir, 'conversations.json')) == web_conv,
      'conversations.json the web tool already wrote to the new folder is left as it is (each file is checked, not the folder)')
check(not os.path.exists(os.path.join(new_dir, 'settings.json.tmp')), 'a half-written leftover (*.tmp) is not copied')
check(all(read_bytes(os.path.join(old_dir, n)) == b for n, b in old_before.items()) and
      sorted(os.listdir(os.path.join(old_dir, 'memory'))) == ['00000000c0ffee01.json', '00000000c0ffee02.json'],
      'the old folder is left as it is')
line = next((l for l in said.splitlines() if 'folder: moving to the new name' in l), '')
check('copied 5 file(s) from the old folder bin64\\CDBanter to bin64\\CrimsonDialogue' in line and
      'memory\\00000000c0ffee01.json' in line and 'memory\\00000000c0ffee02.json' in line and 'settings.json' in line and
      'left as they are there: conversations.json' in line and 'only bin64\\CrimsonDialogue is used' in line,
      f"the log says what was copied and what was kept: {line.strip()[:400]}")
log_before = len(log_text())
again = dll.CDBanter_FolderMoveTest(game)
said = log_text()[log_before:]
check(again == 0 and 'nothing was copied' in said and read_bytes(os.path.join(new_dir, 'conversations.json')) == web_conv,
      f"the next start copies nothing again, and says so once: {said.strip()[:200]}")
shutil.rmtree(new_dir)
fresh = dll.CDBanter_FolderMoveTest(game)
check(fresh == 6 and read_bytes(os.path.join(new_dir, 'conversations.json')) == old_before['conversations.json'],
      f'with no new folder yet (the web tool not started since), it is made and everything is copied, conversations.json too: {fresh}')
lone = os.path.join(out, 'move', 'fresh_install')
os.makedirs(lone, exist_ok=True)
log_before = len(log_text())
none_copied = dll.CDBanter_FolderMoveTest(lone)
check(none_copied == 0 and os.path.isdir(os.path.join(lone, 'CrimsonDialogue')) and not os.path.exists(os.path.join(lone, 'CDBanter'))
      and 'folder:' not in log_text()[log_before:],
      'a new install (no old folder) just gets bin64\\CrimsonDialogue, with nothing about moving in the log')

# ---- 0.4.0 (CONTRACT.md 6o): only one copy runs in the game
print('only one copy of the plugin runs in the game:')
two = os.path.join(out, 'twocopies')
shutil.rmtree(two, ignore_errors=True)
os.makedirs(os.path.join(two, 'bin64'))
os.makedirs(os.path.join(two, 'mods'))
a_path, b_path = os.path.join(two, 'bin64', 'CrimsonDialogue.asi'), os.path.join(two, 'bin64', 'CDBanter.asi')
shutil.copyfile(asi, a_path)
shutil.copyfile(asi, b_path)                        # this build under the old file name
A, B = ctypes.WinDLL(a_path), ctypes.WinDLL(b_path)
check(len({A._handle, B._handle, dll._handle}) == 3, 'two more copies of this build load side by side in one process')
for m in (A, B):
    m.CDBanter_OneCopyTestLook.argtypes = [ctypes.c_char_p, ctypes.c_int]
claims = (A.CDBanter_OneCopyTestClaim(), B.CDBanter_OneCopyTestClaim(), A.CDBanter_OneCopyTestClaim())
check(claims == (1, 0, 1), f'the first copy to load runs; the second copy (CDBanter.asi, this build) stays off and does nothing: {claims}')


def look(m):
    buf = ctypes.create_string_buffer(4000)
    off = m.CDBanter_OneCopyTestLook(buf, 4000)
    return off, buf.value.decode('utf-8', 'replace')


off, said = look(A)
check(off == 0 and 'Another copy of Crimson Dialogue is loaded too' in said and 'bin64\\CDBanter.asi' in said and 'stays off' in said,
      f"the copy that runs keeps running and its log names the other copy and that it stays off: {said[:300]}")
check(two not in said and os.path.expanduser('~') not in said, 'the log names the other copy by its file and folder only (no full path)')
old_build = next((p for p in (os.path.join(os.path.dirname(asi), 'CDBanter-0.9.2-ready.asi'), os.path.join(os.path.dirname(asi), 'CDBanter.asi'))
                  if os.path.isfile(p) and b'CrimsonDialogue_Build' not in read_bytes(p) and b'CDBanter_SelfTest' in read_bytes(p)), None)
if old_build:
    o_path = os.path.join(two, 'mods', 'CDBanter.asi')
    shutil.copyfile(old_build, o_path)
    O = ctypes.WinDLL(o_path)                       # its DllMain does nothing here (CDBANTER_SELFTEST is set)
    off, said = look(A)
    check(off == 1 and 'mods\\CDBanter.asi' in said and 'an older version from before the name Crimson Dialogue' in said and
          'this copy (Crimson Dialogue 0.5.0) stays off' in said and 'remove the old CDBanter.asi' in said,
          f"with an older CDBanter.asi ({os.path.basename(old_build)}) loaded beside it - which always runs - this copy stays off and "
          f"its log says why and what to do: {said[:500]}")
else:
    print('  NOT CHECKED  an older build to load beside it (out\\CDBanter-0.9.2-ready.asi) is not there')

failed_new = failed - failed_link
print('name and one-copy checks failed:', failed_new)
print('link checks failed:', failed)



def chunk(t, d):
    return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)


def to_png(src, dst):
    """BMP (32-bit, top-down) -> PNG, without extra libraries"""
    b = open(src, 'rb').read()
    off = struct.unpack_from('<I', b, 10)[0]
    w, h = struct.unpack_from('<ii', b, 18)
    h = abs(h)
    rows = []
    for y in range(h):
        row = b[off + y * w * 4: off + (y + 1) * w * 4]
        rgb = bytearray(w * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = row[2::4], row[1::4], row[0::4]
        rows.append(b'\0' + bytes(rgb))
    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(b''.join(rows))) + chunk(b'IEND', b'')
    open(dst, 'wb').write(png)
    print('menu picture', os.path.basename(dst), w, 'x', h)


if os.path.isfile(bmp):   # a run of one part (CDBANTER_SELFTEST_PART) may leave the pictures out
    to_png(bmp, os.path.join(out, 'menu.png'))
for n, name in ((2, 'conversations'), (3, 'now'), (4, 'memory'), (5, 'settings'), (6, 'details'), (13, 'details_more'), (7, 'rotation'),
                (8, 'filter'), (9, 'smallest'), (10, 'large'), (11, 'plays'), (12, 'kinds_filter'),
                (14, 'time_weather'), (15, 'coming_up'), (16, 'settings_explained'), (17, 'settings_load_quiet'),
                (18, 'now_temperature'), (19, 'settings_temperature')):
    if os.path.isfile(f'{bmp}.{n}.bmp'):
        to_png(f'{bmp}.{n}.bmp', os.path.join(out, f'menu_{name}.png'))
sys.exit(0 if r == 1 and failed == 0 else 1)
