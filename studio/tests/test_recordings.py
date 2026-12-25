"""Own recordings: conversion, store, install into a temporary mod folder, translation through stand-in
services, and the key store. Never touches the network, the game folder or the real mod manager folder."""
import importlib.util
import io
import json
import os
import struct
import sys
import tempfile
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.dirname(HERE)
sys.path.insert(0, STUDIO)
import fixture  # noqa: E402,F401  (tests never see the real mod package)
import recordings as rm  # noqa: E402
import recordings_install as inst  # noqa: E402
import translate as tr  # noqa: E402
from keystore import KeyStore  # noqa: E402
from recordings_api import RecApiError, RecordingsApi  # noqa: E402

AUDIO_RE = os.path.abspath(os.path.join(STUDIO, "..", "re", "inv", "audio"))
REAL_VGM = rm.DEFAULT_DECODER
HAVE_VGM = os.path.isfile(REAL_VGM)
SECRET = "sk-test-SECRET-0123456789-abcd"


def rb(p):
    with open(p, "rb") as f:
        return f.read()


def load_wemtool():
    p = os.path.join(AUDIO_RE, "wemtool.py")
    if not os.path.isfile(p):
        return None
    spec = importlib.util.spec_from_file_location("wemtool_ro", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def make_wav(x, rate=44100, channels=1, bits=16):
    x = np.asarray(x, dtype=np.float64)
    if channels > 1:
        x = np.repeat(x[:, None], channels, axis=1).reshape(-1)
    if bits == 16:
        raw = (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()
    elif bits == 24:
        v = (np.clip(x, -1, 1) * 8388607).astype(np.int32)
        b = np.stack([v & 255, (v >> 8) & 255, (v >> 16) & 255], axis=1).astype(np.uint8)
        raw = b.tobytes()
    else:
        raw = x.astype("<f4").tobytes()
    tag = 3 if bits == 32 else 1
    fmt = struct.pack("<HHIIHH", tag, channels, rate, rate * channels * bits // 8, channels * bits // 8, bits)
    body = b"WAVE" + b"fmt " + struct.pack("<I", 16) + fmt + b"data" + struct.pack("<I", len(raw)) + raw
    if len(raw) & 1:
        body += b"\0"
    return b"RIFF" + struct.pack("<I", len(body)) + body


def speechlike(seconds=2.0, rate=44100, level=0.1):
    t = np.arange(int(seconds * rate)) / rate
    env = 0.5 + 0.5 * np.sin(2 * np.pi * 3 * t) ** 2
    return level * env * (np.sin(2 * np.pi * 220 * t) + 0.5 * np.sin(2 * np.pi * 660 * t))


class FakeDecoder:
    """Stands in for vgmstream: "decodes" bytes that start with DEC: by returning the WAV after it."""

    def __init__(self, ok=True):
        self.ok = ok
        self.calls = 0

    def available(self):
        return self.ok

    def decode(self, data, ext):
        self.calls += 1
        if not self.ok:
            return rm.Decoder(tool=os.path.join(tempfile.gettempdir(), "no_such_tool.exe")).decode(data, ext)
        if data[:4] != b"DEC:":
            raise rm.RecordingError("This file could not be read as sound. Use an MP3, WAV, OGG, FLAC or M4A recording.")
        return data[4:]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = os.path.join(self.tmp.name, "data")
        self.dec = FakeDecoder()
        self.store = rm.Store(self.data, decoder=self.dec)

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, speaker="Kliff", caption="Hello there.", **kw):
        return self.store.add(make_wav(speechlike()), "my line.wav", speaker=speaker, caption=caption, **kw)


class Conversion(Base):
    def test_wav_is_converted_and_header_reads_back(self):
        wt = load_wemtool()
        for bits, ch in ((16, 1), (24, 2), (32, 2)):
            x = speechlike(1.5, 44100)
            r = self.store.add(make_wav(x, 44100, ch, bits), f"t{bits}.wav", "Oongka", "Test")
            game = rb(self.store.path("game", r))
            self.assertAlmostEqual(r["durationMs"], 1500, delta=2)
            if wt:
                d = wt.info(game)
                self.assertEqual((d["codec"], d["channels"], d["rate"], d["bits"], d["fmtSize"]), (0xFFFE, 1, 48000, 16, 24))
                self.assertEqual(d["channelMask"], 0x4101)
                self.assertAlmostEqual(d["seconds"], 1.5, delta=0.002)
            prev, rate = rm.read_wav(rb(self.store.path("preview", r)))
            self.assertEqual(rate, 48000)
            self.assertEqual(self.dec.calls, 0)   # WAV needs no decoder

    def test_loudness_target_and_peak_limit(self):
        r = self.add()
        x, rate = rm.read_wav(rb(self.store.path("preview", r)))
        self.assertAlmostEqual(rm.lufs(x, rate), rm.TARGET_LUFS, delta=0.3)
        self.assertLessEqual(rm.peak_db(x), rm.PEAK_LIMIT_DB + 0.05)
        self.assertAlmostEqual(r["loudness"]["after"], -24, delta=0.3)
        # a quiet line with one loud click: the peak rule wins, loudness ends below the target
        y = speechlike(2, 48000, 0.01)
        y[1000] = 0.9
        r2 = self.store.add(make_wav(y, 48000), "click.wav", "Kliff")
        x2, _ = rm.read_wav(rb(self.store.path("preview", r2)))
        self.assertLessEqual(rm.peak_db(x2), rm.PEAK_LIMIT_DB + 0.05)
        self.assertLess(rm.lufs(x2), rm.TARGET_LUFS)

    def test_plain_variant_and_rebuild(self):
        r = self.add()
        self.assertEqual(self.store.rebuild_game_files("plain"), 1)
        wt = load_wemtool()
        game = rb(self.store.path("game", r))
        if wt:
            d = wt.info(game)
            self.assertEqual((d["codec"], d["fmtSize"], d["rate"], d["channels"]), (1, 16, 48000, 1))
        with self.assertRaises(ValueError):
            rm.write_game_file(np.zeros(10, "<i2"), 48000, "vorbis")

    def test_without_scipy_matches(self):
        x = speechlike(2, 44100).astype(np.float32)
        a = rm.resample(x, 44100, 48000, use_scipy=False)
        self.assertEqual(len(a), 96000)
        self.assertAlmostEqual(rm.lufs(a, 48000, use_scipy=False), rm.lufs(x, 44100, use_scipy=True), delta=0.15)
        t = np.arange(48000) / 48000
        s = (0.5 * np.sin(2 * np.pi * 1000 * t)).astype(np.float32)
        self.assertAlmostEqual(rm.lufs(s, 48000, use_scipy=False), rm.lufs(s, 48000, use_scipy=True), delta=0.05)
        down = rm.resample(s, 48000, 24000, use_scipy=False)
        self.assertAlmostEqual(float(np.max(np.abs(down[1000:-1000]))), 0.5, delta=0.01)

    def test_errors_in_plain_words(self):
        cases = [
            (b"", "x.mp3", "empty"),
            (make_wav(np.zeros(48000), 48000), "silent.wav", "silent"),
            (make_wav(speechlike(61, 8000), 8000), "long.wav", "60 seconds"),
            (b"this is not sound at all", "x.mp3", "could not be read as sound"),
        ]
        for data, name, words in cases:
            with self.assertRaises(rm.RecordingError) as c:
                self.store.add(data, name, "Kliff")
            self.assertIn(words, str(c.exception))
            for bad in ("LUFS", "PCM", "codec", "wem", "dBFS"):
                self.assertNotIn(bad, str(c.exception))
        self.assertEqual(self.store.all(), [])
        missing = rm.Store(os.path.join(self.tmp.name, "d2"), decoder=rm.Decoder(os.path.join(self.tmp.name, "nope.exe")))
        with self.assertRaises(rm.RecordingError) as c:
            missing.add(b"ID3 fake mp3", "a.mp3", "Kliff")
        self.assertIn("Only WAV files work without the sound program, and this one is MP3", str(c.exception))
        self.assertIn("Settings, Listening", str(c.exception))
        # through the fake decoder (an "MP3")
        before = self.dec.calls
        r = self.store.add(b"DEC:" + make_wav(speechlike(1, 22050), 22050), "line.mp3", "Damian")
        self.assertEqual(self.dec.calls, before + 1)
        self.assertEqual(r["sourceExt"], "mp3")

    @unittest.skipUnless(HAVE_VGM, "the bundled decoder is not present")
    def test_real_decoder_mp3_ogg(self):
        work = os.path.join(AUDIO_RE, "work")
        data_dir = os.path.join(self.tmp.name, "data (with brackets)")
        st = rm.Store(data_dir)
        done = 0
        for name in ("fmt_test.mp3", "fmt_test.ogg", "fmt_test.flac", "fmt_test.m4a"):
            p = os.path.join(work, name)
            if not os.path.isfile(p):
                continue
            r = st.add(rb(p), name, "Kliff", "x")
            self.assertGreater(r["durationMs"], 200)
            self.assertAlmostEqual(r["loudness"]["after"], -24, delta=0.5)
            done += 1
        if not done:   # make an MP3-less check at least: a WAV renamed .ogg goes through vgmstream too
            r = st.add(make_wav(speechlike()), "x.ogg", "Kliff")
            self.assertGreater(r["durationMs"], 1000)
        with self.assertRaises(rm.RecordingError) as c:
            st.add(b"\xff\xfb" + os.urandom(3000), "broken.mp3", "Kliff")
        # random bytes sometimes decode as a near-silent sound: refused either way, in plain words
        self.assertRegex(str(c.exception), "could not be read as sound|is silent")


class StoreEditing(Base):
    def test_names_follow_the_rules(self):
        a, b = self.add("Kliff"), self.add("Oongka")
        for r in (a, b):
            name = os.path.basename(self.store.path("game", r))
            self.assertRegex(name, r"^[a-z0-9_]+\.wem$")
            self.assertTrue(name.startswith(f"cdb_{r['speaker'].lower()}_"))
        self.assertNotEqual(a["lineKey"], b["lineKey"])
        with self.assertRaises(rm.RecordingError):
            rm.game_file_name({"voice": "cdb_Kliff", "lineKey": "x"})
        with self.assertRaises(rm.RecordingError):
            self.add("Bob")

    def test_edit_and_delete(self):
        r = self.add()
        old_game = self.store.path("game", r)
        r2 = self.store.update(r["id"], {"name": "Greeting", "speaker": "Damian"})
        self.assertEqual((r2["name"], r2["voice"]), ("Greeting", "cdb_damian"))
        self.assertFalse(os.path.exists(old_game))
        self.assertTrue(os.path.isfile(self.store.path("game", r2)))
        self.store.set_translations(r["id"], {"ger": "Hallo.", "fre": "Bonjour.", "eng": "ignored"})
        r3 = self.store.get(r["id"])
        self.assertEqual(sorted(r3["autoTranslated"]), ["fre", "ger"])
        self.assertEqual(r3["captions"]["eng"], "Hello there.")
        r4 = self.store.update(r["id"], {"captions": {"ger": "Hallo du.", "fre": ""}})
        self.assertEqual(r4["autoTranslated"], [])
        self.assertNotIn("fre", r4["captions"])
        self.store.set_translations(r["id"], {"ger": "machine"})   # hand-edited text stays
        self.assertEqual(self.store.get(r["id"])["captions"]["ger"], "Hallo du.")
        self.assertEqual(self.store.needs_translation(r4, ["eng", "ger", "fre", "ita"]), ["fre", "ita"])
        with self.assertRaises(rm.RecordingError):
            self.store.update(r["id"], {"name": " "})
        paths = [self.store.path(k, r4) for k in ("original", "preview", "game")]
        self.assertTrue(all(os.path.isfile(p) for p in paths))
        self.store.delete(r["id"])
        self.assertFalse(any(os.path.exists(p) for p in paths))
        self.assertEqual(self.store.all(), [])
        with self.assertRaises(rm.NotFound):
            self.store.delete(r["id"])

    def test_step_for(self):
        r = self.add("Oongka", "Strong words.")
        self.store.set_translations(r["id"], {"ger": "Starke Worte."})
        r = self.store.get(r["id"])
        st = rm.step_for(r, "ger")
        self.assertEqual(set(st), {"speaker", "lineKey", "voice", "text", "pauseBeforeMs", "durationMs", "soundFormat", "texts"})
        self.assertEqual((st["speaker"], st["voice"], st["text"], st["soundFormat"]), ("Oongka", "cdb_oongka", "Starke Worte.", 1))
        self.assertEqual(st["texts"], {"eng": "Strong words.", "ger": "Starke Worte."})
        self.assertEqual(rm.step_for(r, "jpn")["text"], "Strong words.")   # falls back to the written language
        self.assertEqual(f"{st['voice']}_{st['lineKey']}.wem", os.path.basename(self.store.path("game", r)))
        self.assertGreater(st["durationMs"], 0)
        self.assertEqual(self.store.by_line_key(st["lineKey"])["id"], r["id"])
        self.assertIsNone(self.store.by_line_key("nope"))


class Install(Base):
    def setUp(self):
        super().setUp()
        self.mods = os.path.join(self.tmp.name, "mods")
        os.makedirs(os.path.join(self.mods, "Other Mod"))
        with open(os.path.join(self.mods, "Other Mod", "keep.wem"), "wb") as f:
            f.write(b"other")

    def test_plan_install_remove(self):
        a, b = self.add(), self.add("Oongka")
        langs = ["english(us)", "korean"]
        p = inst.plan(self.store, self.mods, langs)
        self.assertEqual(len(p["write"]), 4)
        self.assertTrue(p["firstTime"] and p["modJson"])
        res = inst.install(self.store, self.mods, langs, is_game_running=lambda: False)
        self.assertTrue(res["ok"])
        self.assertIn("mod manager", res["message"])
        self.assertIn("mount", res["message"])
        root = os.path.join(self.mods, "Crimson Dialogue My Lines")
        with open(os.path.join(root, "mod.json"), encoding="utf-8") as f:
            mj = json.load(f)
        self.assertEqual(mj["modinfo"]["title"], "Crimson Dialogue My Lines")
        self.assertFalse(os.path.exists(os.path.join(self.mods, "Crimson Dialogue Lines")))   # no Original Pack lines: not made
        f = os.path.join(root, "files", "sound", "windows", "korean", os.path.basename(self.store.path("game", a)))
        self.assertEqual(rb(f), rb(self.store.path("game", a)))
        self.assertTrue(inst.plan(self.store, self.mods, langs)["nothingToDo"])
        # speaker change -> one new name per language, old ones removed; deletion removes
        self.store.update(a["id"], {"speaker": "Damian"})
        self.store.delete(b["id"])
        p = inst.plan(self.store, self.mods, langs)
        self.assertEqual((len(p["write"]), len(p["remove"])), (2, 4))
        inst.install(self.store, self.mods, ["english(us)"], is_game_running=lambda: False)
        left = sorted(os.path.relpath(os.path.join(d, n), root) for d, _x, ns in os.walk(root) for n in ns)
        self.assertEqual(len(left), 2)   # mod.json + one file
        self.assertFalse(os.path.exists(os.path.join(root, "files", "sound", "windows", "korean")))
        self.assertEqual(rb(os.path.join(self.mods, "Other Mod", "keep.wem")), b"other")

    def test_refuses_while_game_runs(self):
        self.add()
        with self.assertRaises(inst.InstallError) as c:
            inst.install(self.store, self.mods, is_game_running=lambda: True)
        self.assertIn("Close the game first", str(c.exception))
        self.assertFalse(os.path.exists(os.path.join(self.mods, "Crimson Dialogue My Lines")))

        def unknown():
            raise inst.InstallError("Could not check whether the game is running, so nothing was changed.")
        with self.assertRaises(inst.InstallError):
            inst.install(self.store, self.mods, is_game_running=unknown)
        self.assertFalse(os.path.exists(os.path.join(self.mods, "Crimson Dialogue My Lines")))
        with self.assertRaises(inst.InstallError):
            inst.install(self.store, os.path.join(self.tmp.name, "no mods here"), is_game_running=lambda: False)

    def test_real_check_returns_answer(self):
        self.assertIn(inst.game_running(), (True, False))


# ------------------------------------------------------------------ translation
class FakeService:
    def __init__(self, status=200, body=None, fail=False):
        self.status, self.body, self.fail = status, body, fail
        self.requests = []

    def __call__(self, method, url, headers, body, timeout):
        self.requests.append({"url": url, "headers": headers, "body": json.loads(body)})
        if self.fail:
            raise tr.TransportError()
        b = self.body(self.requests[-1]) if callable(self.body) else self.body
        return self.status, json.dumps(b).encode() if not isinstance(b, bytes) else b


def keys(k=SECRET):
    return lambda service: k


class Translation(unittest.TestCase):
    def tr(self, service, fake, key=SECRET, **cfg):
        return tr.Translator(dict(service=service, **cfg), keys(key), fake)

    def assertClean(self, text):
        self.assertNotIn(SECRET, text)
        self.assertNotIn(SECRET[-10:], text)

    def test_deepl(self):
        fake = FakeService(200, lambda r: {"translations": [{"text": r["body"]["target_lang"] + ":" + r["body"]["text"][0]}]})
        out = self.tr("deepl", fake, key="abc:fx").translate("Hello.", "eng", ["ger", "zho-cn", "eng"], "Spoken by Kliff")
        self.assertEqual(out, {"ger": "DE:Hello.", "zho-cn": "ZH-HANS:Hello."})
        self.assertTrue(fake.requests[0]["url"].startswith("https://api-free.deepl.com/"))
        self.assertEqual(fake.requests[0]["headers"]["Authorization"], "DeepL-Auth-Key abc:fx")
        self.assertEqual(fake.requests[0]["headers"]["User-Agent"], "CDBanterStudio")
        fake2 = FakeService(200, {"translations": [{"text": "x"}]})
        self.tr("deepl", fake2, key="pro-key").translate("Hi", "eng", ["fre"])
        self.assertTrue(fake2.requests[0]["url"].startswith("https://api.deepl.com/"))
        for status, words in ((403, "did not accept the key"), (456, "no credit"), (429, "too many requests"), (503, "busy")):
            with self.assertRaises(tr.TranslateError) as c:
                self.tr("deepl", FakeService(status, {"message": SECRET})).translate("Hi", "eng", ["fre"])
            self.assertIn(words, str(c.exception))
            self.assertClean(str(c.exception))

    def test_claude(self):
        def answer(r):
            return {"stop_reason": "end_turn", "content": [{"type": "text", "text": '```json\n{"ger": "Hallo.", "jpn": "こんにちは。"}\n```'}]}
        fake = FakeService(200, answer)
        out = self.tr("anthropic", fake, claudeModel="claude-opus-5-5").translate("Hello.", "eng", ["ger", "jpn"], "Spoken by Oongka")
        self.assertEqual(out, {"ger": "Hallo.", "jpn": "こんにちは。"})
        req = fake.requests[0]
        self.assertEqual(req["url"], "https://api.anthropic.com/v1/messages")
        self.assertEqual(req["headers"]["x-api-key"], SECRET)
        self.assertIn("anthropic-version", req["headers"])
        self.assertEqual(req["body"]["model"], "claude-opus-5-5")
        self.assertNotIn("temperature", req["body"])
        self.assertNotIn(SECRET, json.dumps(req["body"]))
        user = json.loads(req["body"]["messages"][0]["content"])
        self.assertEqual(set(user["translate_into"]), {"ger", "jpn"})
        self.assertEqual(len(fake.requests), 1)      # one request for all languages
        self.assertEqual(self.tr("anthropic", FakeService(200, answer), claudeModel="bogus").config["claudeModel"], "claude-opus-5-5")
        cases = [(401, {}, "did not accept the key"), (402, {}, "no credit"),
                 (400, {"error": {"message": "Your credit balance is too low"}}, "no credit"),
                 (429, {}, "too many"), (529, {}, "busy"), (404, {}, "model")]
        for status, body, words in cases:
            with self.assertRaises(tr.TranslateError) as c:
                self.tr("anthropic", FakeService(status, body)).translate("Hi", "eng", ["fre"])
            self.assertIn(words, str(c.exception))
        with self.assertRaises(tr.TranslateError) as c:
            self.tr("anthropic", FakeService(200, {"stop_reason": "refusal", "content": []})).translate("Hi", "eng", ["fre"])
        self.assertIn("declined", str(c.exception))
        with self.assertRaises(tr.TranslateError) as c:
            self.tr("anthropic", FakeService(200, {"content": [{"type": "text", "text": "Sure! Here you go"}]})).translate("Hi", "eng", ["fre"])
        self.assertIn("did not understand", str(c.exception))
        with self.assertRaises(tr.TranslateError) as c:
            self.tr("anthropic", FakeService(fail=True)).translate("Hi", "eng", ["fre"])
        self.assertIn("Could not reach", str(c.exception))

    def test_openai_compatible(self):
        fake = FakeService(200, {"choices": [{"message": {"content": '{"translations": {"ita": "Ciao."}}'}}]})
        t = self.tr("openai", fake, openaiUrl="https://example.invalid/v1/", openaiModel="some-model")
        self.assertEqual(t.translate("Hi.", "eng", ["ita"]), {"ita": "Ciao."})
        self.assertEqual(fake.requests[0]["url"], "https://example.invalid/v1/chat/completions")
        self.assertEqual(fake.requests[0]["headers"]["Authorization"], "Bearer " + SECRET)
        for status, body, words in ((401, {}, "did not accept"), (429, {"error": {"code": "insufficient_quota"}}, "no credit"),
                                    (429, {"error": {"code": "rate_limit"}}, "too many")):
            with self.assertRaises(tr.TranslateError) as c:
                self.tr("openai", FakeService(status, body), openaiUrl="https://x.invalid/v1", openaiModel="m").translate("Hi", "eng", ["ita"])
            self.assertIn(words, str(c.exception))
        with self.assertRaises(tr.TranslateError) as c:
            self.tr("openai", FakeService()).translate("Hi", "eng", ["ita"])
        self.assertIn("service address", str(c.exception))
        with self.assertRaises(tr.TranslateError):
            tr.clean_config({"service": "openai", "openaiUrl": "file:///etc"})

    def test_no_key_no_text(self):
        with self.assertRaises(tr.TranslateError) as c:
            self.tr("deepl", FakeService(), key="").translate("Hi", "eng", ["ger"])
        self.assertIn("No key is saved", str(c.exception))
        with self.assertRaises(tr.TranslateError):
            self.tr("deepl", FakeService()).translate("  ", "eng", ["ger"])

    def test_key_scrubbed_from_errors(self):
        class Echo(tr.Translator):
            def _deepl(self, key, *a):
                raise tr.TranslateError("service said: bad key " + key)
        with self.assertRaises(tr.TranslateError) as c:
            Echo({"service": "deepl"}, keys(), FakeService()).translate("Hi", "eng", ["ger"])
        self.assertClean(str(c.exception))

    def test_language_tables_complete(self):
        for table in (tr.DEEPL_TARGET, tr.DEEPL_SOURCE, tr.AI_NAMES):
            self.assertEqual(set(table), set(tr.LANGUAGES))
        sys.path.insert(0, STUDIO)
        import build_index
        self.assertEqual(set(build_index.TEXT_LANGS), set(tr.LANGUAGES))


# ------------------------------------------------------------------ keys and the page's API
class Keys(unittest.TestCase):
    def test_saved_encrypted_and_deletable(self):
        with tempfile.TemporaryDirectory() as d:
            ks = KeyStore(d)
            self.assertEqual(ks.status("deepl"), {"service": "deepl", "saved": False, "last4": ""})
            st = ks.save("deepl", SECRET)
            self.assertEqual(st, {"service": "deepl", "saved": True, "last4": "abcd"})
            raw = rb(os.path.join(d, "keys.dat"))
            self.assertNotIn(SECRET.encode(), raw)
            self.assertNotIn(SECRET.encode("utf-16-le"), raw)
            self.assertEqual(KeyStore(d).get("deepl"), SECRET)
            ks.save("anthropic", "other-key-1234")
            ks.delete("deepl")
            self.assertFalse(ks.status("deepl")["saved"])
            self.assertTrue(ks.status("anthropic")["saved"])
            ks.delete("anthropic")
            self.assertFalse(os.path.exists(os.path.join(d, "keys.dat")))
            with self.assertRaises(Exception):
                ks.save("deepl", "has space")


class FakeHandler:
    def __init__(self, body=b""):
        self.headers = {"Content-Length": str(len(body))}
        self.rfile = io.BytesIO(body)
        self.sent = None

    def _send(self, status, body, ctype="application/json"):
        self.sent = (status, body, ctype)

    def _error(self, status, message, errors=None):
        self.sent = (status, {"error": message}, "application/json")


class Api(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = os.path.join(self.tmp.name, "data")
        self.keydir = os.path.join(self.tmp.name, "appdata", "CDBanter Studio")
        self.mods = os.path.join(self.tmp.name, "mods")
        os.makedirs(self.mods)
        self.running = False
        self.fake = FakeService(200, lambda r: {"translations": [{"text": "T-" + r["body"]["target_lang"]}]})
        self.api = RecordingsApi(self.data, decoder_tool=os.path.join(self.tmp.name, "none.exe"), keys_folder=self.keydir,
                                 transport=self.fake, is_game_running=lambda: self.running)
        self.api.store.decoder = FakeDecoder()
        self.api.set_options({"modsDir": self.mods, "translateInto": ["ger", "fre"]})

    def tearDown(self):
        self.tmp.cleanup()

    def upload(self, name="hello.wav", data=None, **q):
        h = FakeHandler(data if data is not None else make_wav(speechlike()))
        query = {"name": [name], "speaker": [q.get("speaker", "Kliff")], "lang": ["eng"], "caption": [q.get("caption", "Hello.")]}
        self.api.serve_raw(h, "POST", "/api/recordings/upload", query)
        return h.sent

    def test_whole_flow_and_no_key_leaks(self):
        s, rec, _ = self.upload()
        self.assertEqual(s, 200)
        self.assertEqual(rec["name"], "hello")
        self.assertNotIn("voice", rec)                # no file names on the page (the line key matches steps)
        self.assertFalse(any("\\" in str(v) or ".wem" in str(v) for v in rec.values()))
        s, body, _ = self.upload(data=b"")
        self.assertEqual(s, 400)
        self.assertIn("empty", body["error"])
        h = FakeHandler()
        self.api.serve_raw(h, "GET", f"/api/recordings/{rec['id']}/sound", {})
        self.assertEqual((h.sent[0], h.sent[2]), (200, "audio/wav"))
        self.assertEqual(h.sent[1][:4], b"RIFF")
        self.assertTrue(self.api.is_raw("/api/recordings/upload"))
        self.assertFalse(self.api.is_raw("/api/recordings"))

        with self.assertRaises(RecApiError) as c:
            self.api.route("POST", f"/api/recordings/{rec['id']}/translate", {}, {})
        self.assertIn("No key is saved", c.exception.message)
        st = self.api.route("POST", "/api/recordings/key", {}, {"service": "deepl", "key": SECRET})
        self.assertEqual(st["last4"], "abcd")
        r = self.api.route("POST", f"/api/recordings/{rec['id']}/translate", {}, {})
        self.assertEqual(r["captions"], {"eng": "Hello.", "ger": "T-DE", "fre": "T-FR"})
        self.assertEqual(sorted(r["autoTranslated"]), ["fre", "ger"])
        r = self.api.route("PUT", f"/api/recordings/{rec['id']}", {}, {"captions": {"ger": "Hallo!"}})
        self.assertEqual(r["autoTranslated"], ["fre"])
        all_ = self.api.route("POST", "/api/recordings/translate-all", {}, {})
        self.assertEqual(all_["problems"], [])
        self.assertEqual(all_["items"][0]["captions"]["ger"], "Hallo!")
        step = self.api.route("GET", f"/api/recordings/{rec['id']}/step", {"lang": ["ger"]}, None)
        self.assertEqual((step["text"], step["soundFormat"]), ("Hallo!", 1))

        p = self.api.route("GET", "/api/recordings/install-plan", {}, None)
        self.assertEqual((len(p["write"]), p["gameRunning"]), (8, False))
        self.running = True
        with self.assertRaises(RecApiError) as c:
            self.api.route("POST", "/api/recordings/install", {}, None)
        self.assertIn("Close the game first", c.exception.message)
        self.assertEqual(os.listdir(self.mods), [])
        self.running = False
        res = self.api.route("POST", "/api/recordings/install", {}, None)
        self.assertEqual(res["written"], 8)

        everything = json.dumps(self.api.route("GET", "/api/recordings", {}, None), ensure_ascii=False)
        everything += json.dumps(self.api.route("GET", "/api/recordings/key", {}, None))
        everything += json.dumps(self.api.route("GET", "/api/recordings/options", {}, None))
        self.assertNotIn(SECRET, everything)
        self.assertIn("abcd", everything)
        for root in (self.data, self.mods):
            for d, _x, names in os.walk(root):
                for n in names:
                    b = rb(os.path.join(d, n))
                    self.assertNotIn(SECRET.encode(), b, os.path.join(d, n))
        # an error from the service never carries the key
        self.api.transport = FakeService(403, {"message": "bad key " + SECRET})
        self.api.store.update(rec["id"], {"captions": {"fre": ""}})
        with self.assertRaises(RecApiError) as c:
            self.api.route("POST", f"/api/recordings/{rec['id']}/translate", {}, {})
        self.assertNotIn(SECRET, c.exception.message)
        self.api.route("DELETE", "/api/recordings/key", {"service": ["deepl"]}, None)
        self.assertFalse(self.api.route("GET", "/api/recordings/key", {}, None)["saved"])
        self.api.route("DELETE", f"/api/recordings/{rec['id']}", {}, None)
        self.assertEqual(self.api.route("GET", "/api/recordings", {}, None)["items"], [])
        with self.assertRaises(RecApiError) as c:
            self.api.route("DELETE", f"/api/recordings/{rec['id']}", {}, None)
        self.assertEqual(c.exception.status, 404)

    def test_options(self):
        o = self.api.route("PUT", "/api/recordings/options", {}, {"service": "anthropic", "claudeModel": "claude-haiku-5-5", "secret": "x"})
        self.assertEqual((o["service"], o["claudeModel"]), ("anthropic", "claude-haiku-5-5"))
        self.assertNotIn("secret", o)
        with self.assertRaises(RecApiError):
            self.api.route("PUT", "/api/recordings/options", {}, {"voiceFolders": ["klingon"]})
        with self.assertRaises(RecApiError):
            self.api.route("PUT", "/api/recordings/options", {}, {"service": "nope"})


class PageWording(unittest.TestCase):
    """What the owner can read on the page uses everyday words."""

    def test_no_jargon_in_page_text(self):
        p = os.path.join(STUDIO, "web", "recordings.js")
        with open(p, encoding="utf-8") as f:
            src = f.read()
        import re
        visible = " ".join(re.findall(r"T\(\s*'((?:[^'\\]|\\.)*)'", src) + re.findall(r'T\(\s*"((?:[^"\\]|\\.)*)"', src)
                           + re.findall(r"T\(\s*`((?:[^`\\]|\\.)*)`", src))
        self.assertGreater(len(visible), 500)
        for bad in ("wem", "codec", "PCM", "LUFS", "dBFS", "bitrate", "sample rate", "DPAPI", "API", "JSON"):
            self.assertNotRegex(visible, r"(?i)\b" + re.escape(bad) + r"\b", bad)
        for want in ("Saved on this PC only, protected by Windows. It is never put in the game folder or in shared files.",
                     "Your file was converted so the game can play it", "Made as loud as the game's own voices"):
            self.assertIn(want, src)


if __name__ == "__main__":
    unittest.main()
