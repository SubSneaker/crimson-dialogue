"""A character's own lines, joined into one sound file of at most 5 MB: the sample a voice service needs to learn a voice.

    voices()                 every voice of the game with its lines and how much usable speech it has
    lines(voice, style)      its lines, the best ones for a sample first (the page ticks from the top until long enough)
    make(voice, line ids)    decode, cut the silence at both ends, even out the loudness, join with short pauses -> a file
    get(id) / path(id)       a file made before (the newest KEEP are kept, in <data>/voice-samples)

What ElevenLabs asks of a sample (its page about instant voice cloning, read 2026-12-23): 1 to 2 minutes of clear speech, not
more than 3; one MP3; loudness between -23 and -18 LUFS, peaks at most -3 dB. The file is an MP3 made by Windows' own encoder
(mp3enc.py); a Windows without it gets a WAV that also stays under 5 MB, so it holds less.
"""
import datetime
import json
import os
import re
import secrets
from concurrent.futures import ThreadPoolExecutor

import numpy as np

import mp3enc
import recordings as rec_mod
from audio import AudioError

MAX_BYTES = 5_000_000
KBPS = 128                       # the best Windows' encoder offers for one channel
RATE = 48000
WAV_RATE = 24000                 # the fallback: half the size
LOUDNESS, PEAK_DB = -20.0, -3.5
PAUSE_S = 0.45
MIN_TOTAL_S = 10                 # ElevenLabs takes no less in all
MAX_LINES = 400
KEEP = 10
STYLES = {"talk": "Talking", "fight": "Fighting", "any": "Everything"}
FIGHT_RE = re.compile(r"^(battle|detect|warning|light_warning)", re.I)
ID_RE = re.compile(r"^vs_[0-9a-f]{12}$")


class SampleError(Exception):
    pass


def max_seconds(ext="mp3"):
    """How much speech fits (a little room is left for the file's own header)."""
    room = MAX_BYTES - 20_000
    return room * 8 / (KBPS * 1000) if ext == "mp3" else room / (WAV_RATE * 2)


def rank(ms, text):
    """Smaller is better. A sentence of 3 to 9 seconds teaches a voice most; a grunt or one word teaches nothing."""
    words = len(re.findall(r"[^\W_]+", text or ""))
    s = ms / 1000
    if s < 0.8 or s > 20 or not words:
        return None
    score = 0.0
    if s < 3:
        score += (3 - s) * 2
    if s > 9:
        score += (s - 9) * 0.5
    if words < 4 and not re.search(r"[\u3000-\u9fff\uac00-\ud7af]", text):    # Korean, Chinese, Japanese: few spaces
        score += (4 - words) * 1.5
    if "!" in text:
        score += 1.0                                 # often shouted; one steady way of speaking copies best
    if re.search(r"\.\.\.|…|\*|\(", text):
        score += 0.7
    return score


class VoiceSamples:
    def __init__(self, data_dir, db, audio):
        """db: linesdb (conn(), audio(line, lang)). audio: audio.Audio."""
        self.dir = os.path.join(data_dir, "voice-samples")
        self.db, self.audio = db, audio

    # ------------------------------------------------------------------ what there is
    def voices(self, lang="en"):
        rows = self.db.conn().execute(
            "SELECT s.voice, s.label, s.grp, COUNT(*) n, SUM(l.dur_ms) ms FROM lines l JOIN speakers s ON s.voice = l.voice "
            "JOIN audio a ON a.line_id = l.id AND a.lang = ? WHERE l.text != '' AND l.dur_ms BETWEEN 800 AND 20000 "
            "GROUP BY s.voice", (lang,)).fetchall()
        order = {"main": 0, "named": 1, "people": 2}
        out = [{"voice": r["voice"], "name": r["label"], "group": r["grp"], "lines": r["n"], "seconds": round((r["ms"] or 0) / 1000)}
               for r in rows]
        out.sort(key=lambda v: (order.get(v["group"], 3), v["name"].lower()))
        return {"items": out, "styles": [{"id": k, "name": v} for k, v in STYLES.items()],
                "maxSeconds": round(max_seconds()), "maxBytes": MAX_BYTES, "pauseMs": round(PAUSE_S * 1000)}

    def lines(self, voice, style="talk", lang="en"):
        style = style if style in STYLES else "talk"
        rows = self.db.conn().execute(
            "SELECT l.id, l.text, l.dur_ms, l.category, (SELECT GROUP_CONCAT(k.name) FROM line_kinds lk JOIN kinds k "
            "ON k.key = lk.kind WHERE lk.line_id = l.id) kinds FROM lines l JOIN audio a ON a.line_id = l.id AND a.lang = ? "
            "WHERE l.voice = ? AND l.text != ''", (lang, str(voice or ""))).fetchall()
        seen, items, fights = set(), [], 0
        for r in rows:
            score = rank(r["dur_ms"] or 0, r["text"])
            words = " ".join(re.findall(r"[^\W_]+", r["text"].lower()))
            if score is None or words in seen:
                continue
            seen.add(words)
            fight = any(FIGHT_RE.match(k) for k in (r["kinds"] or "").split(","))
            fights += fight
            if style == "any" or fight == (style == "fight"):
                items.append((round(score, 2), r["id"], {"id": r["id"], "text": r["text"], "ms": r["dur_ms"]}))
        # equal ones in an order that mixes the scenes they come from, and is the same every time
        items.sort(key=lambda x: (x[0], x[1] * 2654435761 % 2 ** 32))
        return {"voice": voice, "style": style, "items": [x[2] for x in items[:MAX_LINES]], "total": len(items),
                "fightLines": fights, "talkLines": len(seen) - fights}

    # ------------------------------------------------------------------ making the file
    def _sound(self, a):
        """One line's voice file (its audio row), ready to join: samples at RATE, or None when it cannot be used."""
        if not a:
            return None
        try:
            with open(self.audio.wav(a), "rb") as f:
                x, rate = rec_mod.read_wav(f.read())
        except (AudioError, OSError, ValueError):
            return None
        if not len(x):
            return None
        x = rec_mod.trim_to_speech(x, rate, (len(x) / rate, 0.0), lead=0.05)
        try:
            y, _info = rec_mod.normalise(rec_mod.resample(x, rate, RATE), RATE, LOUDNESS, PEAK_DB)
        except rec_mod.RecordingError:                   # silent
            return None
        return y

    def make(self, voice, ids, lang="en"):
        ok, msg = self.audio.available()
        if not ok:
            raise SampleError(msg)
        c = self.db.conn()
        sp = c.execute("SELECT voice, label FROM speakers WHERE voice = ?", (str(voice or ""),)).fetchone()
        if not sp:
            raise SampleError("Pick a character first.")
        want = []
        for i in ids or []:
            if isinstance(i, int) and not isinstance(i, bool) and i not in want:
                want.append(i)
        have = {r[0] for r in c.execute("SELECT id FROM lines WHERE voice = ?", (sp["voice"],))}
        want = [i for i in want if i in have][:MAX_LINES]
        if not want:
            raise SampleError("Tick at least one line.")
        files = [self.db.audio(i, lang) for i in want]        # here: a database connection belongs to one thread
        with ThreadPoolExecutor(max_workers=3) as pool:
            sounds = list(pool.map(self._sound, files))
        ext, data = "mp3", None
        parts, used, left_out, bad = self._fit(want, sounds, max_seconds("mp3"))
        total = self._seconds(parts)
        if total < MIN_TOTAL_S:
            if bad:
                raise SampleError("The game's files of these lines could not be read, so there is too little to make a "
                                  "sample of. If the game was just updated, rebuild the list of lines first.")
            raise SampleError(f"That is only {total:.0f} seconds of speech. A voice service needs at least {MIN_TOTAL_S}, "
                              "and copies a voice well from 1 to 2 minutes. Tick more lines.")
        try:
            data = mp3enc.encode(rec_mod.to_int16(np.concatenate(parts)), RATE, KBPS)
        except mp3enc.Mp3Error:
            ext = "wav"
            parts, used, left_out, bad = self._fit(want, sounds, max_seconds("wav"))
            total = self._seconds(parts)
            data = rec_mod.plain_wav(rec_mod.to_int16(rec_mod.resample(np.concatenate(parts), RATE, WAV_RATE)), WAV_RATE)
        if len(data) > MAX_BYTES:
            raise SampleError("The file came out larger than 5 MB. Tick fewer lines.")
        rec = {"id": "vs_" + secrets.token_hex(6), "voice": sp["voice"], "name": sp["label"], "ext": ext, "bytes": len(data),
               "seconds": round(total, 1), "lines": used, "leftOut": left_out, "unreadable": bad, "lang": lang,
               "createdAt": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
        os.makedirs(self.dir, exist_ok=True)
        with open(self.path(rec), "wb") as f:
            f.write(data)
        rec_mod._write_json_atomic(os.path.join(self.dir, rec["id"] + ".json"), rec)
        self._forget_old()
        return self.public(rec)

    @staticmethod
    def _seconds(parts):
        return sum(len(p) for p in parts) / RATE

    @staticmethod
    def _fit(ids, sounds, limit):
        """The lines in order with a pause between them, as many as fit -> (parts, used ids, how many had no room, how many
        could not be read)."""
        gap = np.zeros(int(PAUSE_S * RATE), np.float32)
        parts, used, n, left_out, bad = [], [], 0, 0, 0
        for i, x in zip(ids, sounds):
            if x is None:
                bad += 1
            elif n + len(gap) + len(x) > limit * RATE:
                left_out += 1
            else:
                add = [gap, x] if parts else [x]
                parts += add
                n += sum(len(p) for p in add)
                used.append(i)
        return parts, used, left_out, bad

    # ------------------------------------------------------------------ files made before
    def path(self, rec):
        return os.path.join(self.dir, f"{rec['id']}.{'wav' if rec.get('ext') == 'wav' else 'mp3'}")

    def get(self, sid):
        if ID_RE.match(str(sid or "")):
            try:
                with open(os.path.join(self.dir, sid + ".json"), encoding="utf-8") as f:
                    return json.load(f)
            except (OSError, ValueError):
                pass
        raise SampleError("This file no longer exists. Make it again.")

    def read(self, rec):
        try:
            with open(self.path(rec), "rb") as f:
                return f.read()
        except OSError:
            raise SampleError("This file no longer exists. Make it again.") from None

    @staticmethod
    def file_name(rec):
        words = re.sub(r"[^a-z0-9]+", "-", str(rec.get("name") or "voice").lower()).strip("-") or "voice"
        return f"{words}-voice-sample.{'wav' if rec.get('ext') == 'wav' else 'mp3'}"

    @staticmethod
    def public(rec):
        url = f"/api/voice/samples/{rec['id']}/audio"
        return dict(rec, audio=url, download=url + "?download=1", fileName=VoiceSamples.file_name(rec))

    def _forget_old(self):
        try:
            names = [f for f in os.listdir(self.dir) if f.endswith(".json") and ID_RE.match(f[:-5])]
            names.sort(key=lambda f: os.path.getmtime(os.path.join(self.dir, f)), reverse=True)
            for f in names[KEEP:]:
                for ext in (".json", ".mp3", ".wav"):
                    try:
                        os.remove(os.path.join(self.dir, f[:-5] + ext))
                    except OSError:
                        pass
        except OSError:
            pass
