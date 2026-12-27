"""Copy a game voice (voicesample.py, mp3enc.py): a character's own lines joined into one file of at most 5 MB, and an
ElevenLabs voice made from it, through the real studio server against the fake ElevenLabs. Temporary folders only."""
import email
import os
import re
import sqlite3
import sys
import tempfile
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.dirname(HERE)
sys.path.insert(0, STUDIO)
sys.path.insert(0, HERE)
import mp3enc  # noqa: E402
import recordings as rm  # noqa: E402
import voicesample as vs  # noqa: E402
from audio import AudioError  # noqa: E402
import fake_elevenlabs as fe  # noqa: E402
from test_recordings import make_wav, speechlike  # noqa: E402
from test_voice import VoiceInStudio as _Base  # noqa: E402

BOB, KIM = "unique_bob", "nhm_adult_soldier_3"


def make_db(folder, n=40):
    c = sqlite3.connect(os.path.join(folder, "lines.db"), check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.executescript("""CREATE TABLE lines(id INTEGER PRIMARY KEY, voice TEXT, key TEXT, text TEXT, category TEXT, dur_ms INTEGER);
        CREATE TABLE speakers(voice TEXT, label TEXT, grp TEXT); CREATE TABLE audio(line_id INTEGER, lang TEXT);
        CREATE TABLE kinds(key INTEGER, name TEXT); CREATE TABLE line_kinds(line_id INTEGER, kind INTEGER);
        INSERT INTO kinds VALUES (1, 'BattleIng'), (2, 'Hello');""")
    c.executemany("INSERT INTO speakers VALUES (?,?,?)", [(BOB, "Bob Ünder", "named"), (KIM, "Adult soldier 3 (man)", "people")])
    rows = [(i, BOB, f"k{i}", f"This is sentence number {i} of mine.", "Quest dialogue", 4000) for i in range(1, n + 1)]
    rows += [(900, BOB, "g1", "Ugh.", "x", 500), (901, BOB, "g2", "", "x", 4000), (902, BOB, "g3", "This is sentence number 1 of mine!", "x", 4000),
             (903, BOB, "broken", "This one cannot be read at all.", "x", 4000), (904, BOB, "silent", "This one has no sound in it.", "x", 4000),
             (950, KIM, "f1", "You thought this would be easy, fool?", "x", 3000), (951, KIM, "t1", "Good morning to you, my friend.", "x", 3000)]
    c.executemany("INSERT INTO lines VALUES (?,?,?,?,?,?)", rows)
    c.executemany("INSERT INTO audio VALUES (?, 'en')", [(r[0],) for r in rows])
    c.executemany("INSERT INTO line_kinds VALUES (?,?)", [(950, 1), (951, 2)])
    c.commit()
    return c


class Db:
    def __init__(self, c):
        self.c = c

    def conn(self):
        return self.c

    def audio(self, line, lang):
        return {"line": line} if self.c.execute("SELECT 1 FROM audio WHERE line_id=? AND lang=?", (line, lang)).fetchone() else None


class Sound:
    """Every line: a second of silence, 4 seconds of speech at its own loudness, a second of silence."""

    def __init__(self, folder):
        self.folder = folder

    def available(self):
        return True, ""

    def wav(self, a):
        i = a["line"]
        if i == 903:
            raise AudioError("not there")
        x = np.zeros(48000) if i == 904 else np.concatenate(
            [np.zeros(48000), speechlike(4.0, 48000, 0.02 + 0.01 * (i % 7)), np.zeros(48000)])
        p = os.path.join(self.folder, f"{i}.wav")
        with open(p, "wb") as f:
            f.write(make_wav(x, 48000))
        return p


class Samples(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.c = make_db(self.tmp.name)
        self.s = vs.VoiceSamples(self.tmp.name, Db(self.c), Sound(self.tmp.name))

    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()

    def test_voices_are_counted_by_the_lines_that_can_be_used(self):
        d = self.s.voices()
        self.assertEqual([v["voice"] for v in d["items"]], [BOB, KIM])       # named characters before the people
        self.assertEqual(d["items"][1]["lines"], 2)
        self.assertLessEqual(d["maxBytes"], 5_000_000)

    def test_lines_leave_out_grunts_repeats_and_lines_without_words(self):
        d = self.s.lines(BOB)
        ids = [x["id"] for x in d["items"]]
        self.assertFalse({900, 901, 902} & set(ids))
        self.assertEqual(ids, [x["id"] for x in self.s.lines(BOB)["items"]])   # the same order every time

    def test_talking_and_fighting_are_apart(self):
        self.assertEqual([x["id"] for x in self.s.lines(KIM, "talk")["items"]], [951])
        self.assertEqual([x["id"] for x in self.s.lines(KIM, "fight")["items"]], [950])
        self.assertEqual(len(self.s.lines(KIM, "any")["items"]), 2)

    def test_the_file_is_an_even_mp3_without_the_silences(self):
        r = self.s.make(BOB, [1, 2, 3, 903, 904, 950, 2, "4", True])     # another voice's line, repeats and nonsense are left out
        self.assertEqual(r["lines"], [1, 2, 3])
        self.assertEqual((r["unreadable"], r["leftOut"]), (2, 0))
        self.assertTrue(12 < r["seconds"] < 15, r["seconds"])                  # 3 x 4 s and two pauses, not 3 x 6 s
        self.assertEqual(r["fileName"], "bob-nder-voice-sample." + r["ext"])
        data = self.s.read(self.s.get(r["id"]))
        self.assertEqual(len(data), r["bytes"])
        if r["ext"] == "mp3":
            self.assertTrue(data[:3] == b"ID3" or data[0] == 0xFF)

    def test_never_more_than_5_mb(self):
        old, vs.MAX_BYTES = vs.MAX_BYTES, 600_000                                # as if the limit were small
        try:
            r = self.s.make(BOB, list(range(1, 41)))
        finally:
            vs.MAX_BYTES = old
        self.assertLessEqual(r["bytes"], 600_000)
        self.assertGreater(r["leftOut"], 0)
        self.assertEqual(len(r["lines"]) + r["leftOut"], 40)

    def test_a_windows_without_the_encoder_gets_a_wav(self):
        old = mp3enc.encode
        mp3enc.encode = lambda *a, **k: (_ for _ in ()).throw(mp3enc.Mp3Error("none"))
        try:
            r = self.s.make(BOB, [1, 2, 3])
        finally:
            mp3enc.encode = old
        self.assertEqual(r["ext"], "wav")
        x, rate = rm.read_wav(self.s.read(r))
        self.assertAlmostEqual(len(x) / rate, r["seconds"], delta=0.2)
        self.assertTrue(-23 <= rm.lufs(x, rate) <= -18, rm.lufs(x, rate))
        self.assertLessEqual(rm.peak_db(x), -3.0)

    def test_too_little_is_said_in_plain_words(self):
        with self.assertRaisesRegex(vs.SampleError, "Tick more lines"):
            self.s.make(BOB, [1])
        with self.assertRaisesRegex(vs.SampleError, "Tick at least one"):
            self.s.make(BOB, [])
        with self.assertRaisesRegex(vs.SampleError, "Pick a character"):
            self.s.make("nobody", [1])

    def test_only_the_newest_files_are_kept(self):
        old, vs.KEEP = vs.KEEP, 2
        try:
            made = [self.s.make(BOB, [i, i + 1, i + 2])["id"] for i in (1, 4, 7)]
        finally:
            vs.KEEP = old
        self.assertEqual(len([f for f in os.listdir(self.s.dir) if f.endswith(".json")]), 2)
        self.s.get(made[-1])
        for bad in ("vs_000000000000", "../x", None):
            with self.assertRaises(vs.SampleError):
                self.s.get(bad)


class SamplesInStudio(_Base):
    def setUp(self):
        super().setUp()
        self.t2 = tempfile.TemporaryDirectory()
        c = make_db(self.t2.name)
        self.addCleanup(self.t2.cleanup)
        self.addCleanup(c.close)
        old = self.app.voice.samples
        self.addCleanup(lambda: setattr(self.app.voice, "samples", old))
        self.app.voice.samples = vs.VoiceSamples(self.t2.name, Db(c), Sound(self.t2.name))

    def make(self):
        s, d = self.call("POST", "/api/voice/samples", {"voice": BOB, "lines": [1, 2, 3, 4]})
        self.assertEqual(s, 200, d)
        return d

    def test_make_and_download_without_an_account(self):
        s, d = self.call("GET", "/api/voice/samples/voices")
        self.assertEqual((s, len(d["items"])), (200, 2))
        s, d = self.call("GET", f"/api/voice/samples/lines?voice={KIM}&style=fight")
        self.assertEqual([x["id"] for x in d["items"]], [950])
        r = self.make()
        s, body, h = self.call("GET", r["download"])
        self.assertEqual((s, len(body)), (200, r["bytes"]))
        self.assertIn('filename="bob-nder-voice-sample.', h["Content-Disposition"])
        s, body, h = self.call("GET", r["audio"])
        self.assertNotIn("Content-Disposition", h)
        self.assertEqual(self.fake.requests, [])                                 # nothing left this PC
        self.assertEqual(self.call("GET", "/api/voice/samples/vs_000000000000/audio")[0], 404)
        self.assertEqual(self.call("POST", "/api/voice/samples", {"voice": BOB, "lines": [1]})[0], 400)

    def test_the_voice_is_made_only_after_the_owner_confirmed(self):
        self.connect()
        r = self.make()
        self.fake.requests.clear()
        for rights in (None, False, "yes", 1):
            s, d = self.call("POST", f"/api/voice/samples/{r['id']}/create", {"name": "Bob", "rights": rights})
            self.assertEqual((s, d["errors"]["kind"]), (400, "rights"))
        self.assertEqual(self.fake.requests, [])
        s, d = self.call("POST", f"/api/voice/samples/{r['id']}/create", {"name": "Bob the “Old”", "rights": True})
        self.assertEqual((s, d["voiceId"], d["needsVerification"]), (200, "Copied000000000001", False), d)
        q, = self.fake.calls("/v1/voices/add")
        m = email.message_from_bytes(b"Content-Type: " + q["headers"]["content-type"].encode() + b"\r\n\r\n" + q["body"])
        parts = {re.search(r'name="([^"]+)"', p["Content-Disposition"]).group(1): p for p in m.get_payload()}
        self.assertEqual(set(parts), {"name", "files", "remove_background_noise"})
        self.assertEqual(parts["name"].get_payload(decode=True).decode("utf-8"), "Bob the “Old”")
        self.assertEqual(parts["files"].get_payload(decode=True), self.app.voice.samples.read(r))
        # the new voice can be a character's voice at once
        s, d = self.call("PUT", "/api/voice/characters", {"Oongka": {"voiceId": d["voiceId"], "voiceName": "Bob"}})
        self.assertEqual(d["characters"]["Oongka"]["voiceId"], "Copied000000000001")

    def test_refusals_in_plain_words(self):
        r = self.make()
        url = f"/api/voice/samples/{r['id']}/create"
        self.assertEqual(self.call("POST", url, {"rights": True})[1]["errors"]["kind"], "key")
        self.connect(fe.RESTRICTED)
        s, d = self.call("POST", url, {"rights": True})
        self.assertEqual((s, d["errors"]["permission"]), (403, "voices_write"))
        self.connect()
        self.fake.plan = "free"
        s, d = self.call("POST", url, {"rights": True})
        self.assertEqual((s, d["errors"]["kind"]), (403, "plan"))
        self.assertIn("download the file", d["error"])


# only the tests above, not VoiceInStudio's own ones again
for _n in [n for n in dir(_Base) if n.startswith("test_")]:
    setattr(SamplesInStudio, _n, None)
del _Base

if __name__ == "__main__":
    unittest.main()
