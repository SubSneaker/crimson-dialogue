"""Recorded lines (your own, and the ones that come with the CDBanter mod): conversion into a sound file the game
can play, and keeping them in their pack (packs.py):

    <pack>/pack.json "lines"            the list, with captions
    <pack>/originals/<id>.<ext>         the uploaded files, unchanged (your packs only)
    <pack>/sounds/<id>.wav              the converted sound as an ordinary WAV (mono, 48 kHz, 16-bit):
                                        the browser plays it, and every game file is made from it
    <pack>/game/<voice>_<lineKey>.wem   the file the game plays

Before packs (studio 0.4) they were in <data>/recordings/; packs.migrate moves them into "My lines" once.

How a file is made (see re/inv/audio/FINDINGS.md, sections B and F, and pcmwem.py there):
  decode the upload with vgmstream-cli (soundtool.py; a WAV needs none) (MP3, OGG, FLAC, M4A, WAV ...), in a temporary folder
  because vgmstream cannot open paths containing brackets; mix to mono; resample to 48 kHz; match the
  loudness of the game's own lines (about -24 LUFS, BS.1770) with peaks no higher than -6 dBFS; write
  16-bit samples.

Which exact file layout the game accepts is decided by an in-game test that has not happened yet. All of
the format-specific writing is in write_game_file(samples, rate, variant); nothing else in the studio
knows about it. If a different kind of file turns out to be needed, only that function (and
GAME_FILE_EXT) changes, and rebuild_game_files() remakes every file from the stored previews.

numpy is required. scipy is used when present (filters, resampling); without it an FFT-based resampler
and FFT-based filter of the same response are used instead.
"""
import datetime
import json
import math
import os
import re
import secrets
import shutil
import struct
import subprocess
import tempfile

import numpy as np

import soundtool
from audiotags import clean_caption, has_tags, strip_tags  # noqa: F401  (strip_tags: voice_api and the tests use it here)

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DECODER = soundtool.DEFAULT_TOOL

SPEAKERS = ["Kliff", "Damian", "Oongka", "heard"]
# "heard" is anyone else in the game: the one a dialogue answers (CONTRACT.md 6s). Who that is meant to be is the line's
# "person" ("Alustin"), a name the owner gives: each has a voice of their own under Character voices. The page and the
# voice settings name the two together: "heard:Alustin" (speaker_key, split_speaker).
HEARD = "heard"
SPEAKER_NAMES = {"Kliff": "Kliff", "Damian": "Damiane", "Oongka": "Oongka", HEARD: "Someone in the game"}
WHO_SAYS = "Pick who says it: Kliff, Damiane, Oongka or someone you added."
MAX_PERSON = 60
RATE = 48000
TARGET_LUFS = -24.0
PEAK_LIMIT_DB = -6.0
MAX_SECONDS = 60
MAX_UPLOAD_BYTES = 200 * 1024 * 1024
SOUND_FORMAT = 1                      # contract 6b: "an uncompressed recording made by the web tool"
GAME_FILE_EXT = ".wem"                # the game asks for <voice>_<lineKey> + this
VARIANTS = ("engine", "plain")        # the two layouts pcmwem.py writes
DEFAULT_VARIANT = "engine"            # the sound engine's own header style
NAME_RE = re.compile(r"^[a-z0-9_]+$")
ID_RE = re.compile(r"^rec_[0-9a-f]{8,16}$")
DEFAULT_CAPTION_LANG = "eng"
PAUSE_BEFORE_MS = 300                 # the same pause the page gives a new step
EXT_RE = re.compile(r"^[a-z0-9]{1,5}$")
EXTRA_FIELDS = ("voiceTake",)         # where a line's sound came from: its generated take (voice_api.py), on this PC only
# "voiceText": what the line's voice says, with its audio tags ([calm] ...), when that is not just its caption. Captions
# never keep audio tags: a caption written with tags is kept without them, and the words with the tags become the
# line's voiceText (its voice panel and "Make the missing voices" speak that). On this PC only, like voiceTake.


class RecordingError(Exception):
    """A problem to show the owner as it is (plain words)."""


class NotFound(RecordingError):
    pass


def split_spoken(text):
    """A caption as written -> (the caption without audio tags, the words to speak with their tags or "" when they
    are just the caption)."""
    text = str(text or "").strip()
    if not has_tags(text):
        return text, ""
    return strip_tags(text), text


# ---------------------------------------------------------------- sound helpers
def read_wav(data):
    """bytes of a WAV -> (float32 mono samples in -1..1, rate). Same rules as pcmwem.read_wav."""
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("not a WAV file")
    pos, fmt, raw = 12, None, None
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack_from("<I", data, pos + 4)[0]
        body = data[pos + 8:pos + 8 + size]
        if cid == b"fmt " and len(body) >= 16:
            fmt = struct.unpack_from("<HHIIHH", body, 0)
            if fmt[0] == 0xFFFE and size >= 40:
                fmt = (struct.unpack_from("<H", body, 24)[0],) + fmt[1:]
        elif cid == b"data":
            raw = body
        pos += 8 + size + (size & 1)
    if not fmt or raw is None:
        raise ValueError("WAV without fmt or data chunk")
    tag, ch, rate, _bps, _align, bits = fmt
    if ch < 1 or rate < 1000:
        raise ValueError("WAV with a broken header")
    if tag == 3 and bits == 32:
        x = np.frombuffer(raw[:len(raw) // 4 * 4], "<f4").astype(np.float32)
    elif tag == 3 and bits == 64:
        x = np.frombuffer(raw[:len(raw) // 8 * 8], "<f8").astype(np.float32)
    elif tag == 1 and bits == 16:
        x = np.frombuffer(raw[:len(raw) // 2 * 2], "<i2").astype(np.float32) / 32768
    elif tag == 1 and bits == 24:
        b = np.frombuffer(raw[:len(raw) // 3 * 3], np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        x = (np.where(v >= 1 << 23, v - (1 << 24), v)).astype(np.float32) / (1 << 23)
    elif tag == 1 and bits == 32:
        x = np.frombuffer(raw[:len(raw) // 4 * 4], "<i4").astype(np.float32) / 2 ** 31
    elif tag == 1 and bits == 8:
        x = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128
    else:
        raise ValueError(f"unsupported WAV sample format (tag {tag}, {bits} bits)")
    x = x[: len(x) // ch * ch].reshape(-1, ch).mean(axis=1)
    return np.nan_to_num(x), rate


def _have_scipy():
    try:
        import scipy.signal  # noqa: F401
        return True
    except ImportError:
        return False


def resample(x, rate, to, use_scipy=None):
    """Band-limited resampling. scipy's polyphase filter when present; else an FFT resampler (whole
    signal, zero-padded so the ends do not wrap into each other), which is exact for speech lengths."""
    x = np.asarray(x, dtype=np.float32)
    if rate == to or not len(x):
        return x
    if use_scipy is None:
        use_scipy = _have_scipy()
    if use_scipy:
        from math import gcd
        from scipy.signal import resample_poly
        g = gcd(rate, to)
        return resample_poly(x, to // g, rate // g).astype(np.float32)
    pad = int(0.05 * rate)
    xp = np.concatenate([np.zeros(pad, np.float64), x.astype(np.float64), np.zeros(pad, np.float64)])
    n_out = int(round(len(xp) * to / rate))
    spec = np.fft.rfft(xp)
    keep = min(len(spec), n_out // 2 + 1)
    new = np.zeros(n_out // 2 + 1, dtype=complex)
    new[:keep] = spec[:keep]
    if to < rate and n_out % 2 == 0:
        new[-1] = new[-1].real          # the new Nyquist bin of a real signal
    y = np.fft.irfft(new, n_out) * (n_out / len(xp))
    p_out = int(round(pad * to / rate))
    want = int(round(len(x) * to / rate))
    return y[p_out:p_out + want].astype(np.float32)


# BS.1770-4 K-weighting for 48 kHz: the standard's own coefficients (as loudness.py)
_SHELF = (np.array([1.53512485958697, -2.69169618940638, 1.19839281085285]),
          np.array([1.0, -1.69065929318241, 0.73248077421585]))
_HP = (np.array([1.0, -2.0, 1.0]), np.array([1.0, -1.99004745483398, 0.99007225036621]))


def _kweight(x, use_scipy=None):
    if use_scipy is None:
        use_scipy = _have_scipy()
    if use_scipy:
        from scipy.signal import lfilter
        return lfilter(_HP[0], _HP[1], lfilter(_SHELF[0], _SHELF[1], x))
    # Same two filters applied in the frequency domain. Padding of 1 s lets their (fast-decaying)
    # responses finish, so the circular FFT gives the same result as the running filter.
    n = len(x) + RATE
    nfft = 1 << (n - 1).bit_length()
    X = np.fft.rfft(x, nfft)
    z = np.exp(-1j * np.pi * np.arange(len(X)) / (len(X) - 1))
    H = np.ones(len(X), dtype=complex)
    for b, a in (_SHELF, _HP):
        H *= (b[0] + b[1] * z + b[2] * z * z) / (a[0] + a[1] * z + a[2] * z * z)
    return np.fft.irfft(X * H, nfft)[:len(x)]


def lufs(x, rate=RATE, use_scipy=None):
    """Integrated loudness (ITU-R BS.1770, gated), as loudness.py in re/inv/audio. -99 for silence."""
    x = np.asarray(x, dtype=np.float64)
    if rate != RATE:
        x, rate = resample(x, rate, RATE, use_scipy).astype(np.float64), RATE
    if not len(x):
        return -99.0
    y = _kweight(x, use_scipy)
    blk, hop = int(0.4 * rate), int(0.1 * rate)
    if len(y) < blk:
        y = np.pad(y, (0, blk - len(y)))
    sq = np.concatenate([[0.0], np.cumsum(y * y)])
    starts = np.arange(0, len(y) - blk + 1, hop)
    z = (sq[starts + blk] - sq[starts]) / blk
    with np.errstate(divide="ignore"):
        lv = -0.691 + 10 * np.log10(z)
    z = z[lv > -70]
    if not len(z):
        return -99.0
    rel = -0.691 + 10 * np.log10(np.mean(z)) - 10
    with np.errstate(divide="ignore"):
        z2 = z[(-0.691 + 10 * np.log10(z)) > rel]
    return float(-0.691 + 10 * np.log10(np.mean(z2))) if len(z2) else -99.0


def peak_db(x):
    p = float(np.max(np.abs(x))) if len(x) else 0.0
    return 20 * np.log10(p) if p > 0 else -99.0


def to_int16(x):
    return (np.clip(x, -1, 1 - 1 / 32768) * 32767).round().astype("<i2")


def normalise(x, rate=RATE, target=TARGET_LUFS, peak_limit_db=PEAK_LIMIT_DB, use_scipy=None):
    """-> (samples, info). Loudness to `target`, then lowered if a peak would pass `peak_limit_db`."""
    before = lufs(x, rate, use_scipy)
    if before <= -70:
        raise RecordingError("This sound file is silent (or almost silent), so there is nothing to play.")
    y = x * 10 ** ((target - before) / 20)
    pk = peak_db(y)
    if pk > peak_limit_db:
        y = y * 10 ** ((peak_limit_db - pk) / 20)
    y = y.astype(np.float32)
    return y, {"before": round(before, 1), "after": round(lufs(y, rate, use_scipy), 1), "peakDb": round(peak_db(y), 1)}


def plain_wav(s16, rate=RATE):
    """An ordinary mono 16-bit WAV (the browser preview)."""
    data = np.asarray(s16, dtype="<i2").tobytes()
    fmt = struct.pack("<HHIIHH", 1, 1, rate, rate * 2, 2, 16)
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(data)) + data
    if len(data) & 1:
        body += b"\0"
    return b"RIFF" + struct.pack("<I", len(body)) + body


def write_game_file(s16, rate=RATE, variant=DEFAULT_VARIANT):
    """THE one place that knows the game file's layout. -> bytes.

    "engine": RIFF/WAVE, 'fmt ' of 24 bytes, tag 0xFFFE, 1 channel, rate, 16 bits, cbSize 6, valid bits
              16, channel layout 0x4101 in the sound engine's packed form (as the game's own voice files),
              then 'data'. pcmwem.py's default.
    "plain":  the same samples behind an ordinary 16-byte PCM 'fmt ' (tag 1). pcmwem.py --plain.
    """
    if variant not in VARIANTS:
        raise ValueError(f"unknown game file variant {variant!r}")
    data = np.asarray(s16, dtype="<i2").tobytes()
    if variant == "plain":
        fmt = struct.pack("<HHIIHH", 1, 1, rate, rate * 2, 2, 16)
    else:
        fmt = struct.pack("<HHIIHHHHI", 0xFFFE, 1, rate, rate * 2, 2, 16, 6, 16, 0x4101)
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(data)) + data
    if len(data) & 1:
        body += b"\0"
    return b"RIFF" + struct.pack("<I", len(body)) + body


# ---------------------------------------------------------------- decoding
def _bracket_free(p):
    return not any(c in p for c in "()[]{}")


def _tmp_root(data_dir):
    for c in (tempfile.gettempdir(), os.path.join(data_dir, "recordings", "tmp"),
              os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "CDBanterTmp")):
        if c and _bracket_free(os.path.abspath(c)):
            os.makedirs(c, exist_ok=True)
            return c
    raise RecordingError("No temporary folder without brackets in its name was found, and the sound "
                         "program cannot work inside such folders.")


class Decoder:
    """Runs the sound program (soundtool.py). `tool` may be a path or a command list (tests)."""

    def __init__(self, tool=None, data_dir=None):
        self.tool = soundtool.as_tool(tool)
        self.data_dir = data_dir or tempfile.gettempdir()

    def available(self):
        return self.tool.status()["ok"]

    def decode(self, data, ext):
        """bytes of any sound file -> bytes of a WAV."""
        cmd = self.tool.command()
        if not cmd:
            kind = "this WAV is of a rare kind" if ext == "wav" else f"this one is {ext.upper()}"
            raise RecordingError(f"Only WAV files work without the sound program, and {kind}. "
                                 + (self.tool.why() or soundtool.NEEDED))
        work = tempfile.mkdtemp(prefix="cdbrec_", dir=_tmp_root(self.data_dir))
        try:
            src = os.path.join(work, "in." + ext)
            out = os.path.join(work, "out.wav")
            with open(src, "wb") as f:
                f.write(data)
            try:
                r = subprocess.run(cmd + ["-i", "-o", out, src], capture_output=True, timeout=120,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except subprocess.TimeoutExpired:
                raise RecordingError("Converting this file took too long. Try a shorter sound file.")
            except OSError:
                raise RecordingError("The sound program could not be started. " + soundtool.NEEDED)
            if r.returncode != 0 or not os.path.isfile(out):
                raise RecordingError("This file could not be read as sound. Use an MP3, WAV, OGG, FLAC or "
                                     "M4A recording.")
            with open(out, "rb") as f:
                return f.read()
        finally:
            shutil.rmtree(work, ignore_errors=True)


def trim_to_speech(x, rate, trim, lead=0.06, tail=0.3, floor_db=-40.0):
    """Cut the silence before the first word and after the last one. `trim` = (start, end) of the words in seconds;
    None for a side keeps that side. A sound is never cut: the cut moves out past every 20 ms that is less than
    `floor_db` below the loudest part (a breath, a sigh after the words), and the ends fade over 5 ms."""
    a, b = trim
    n = len(x)
    win = max(1, int(0.02 * rate))
    frames = n // win
    if frames < 3:
        return x
    rms = np.sqrt(np.mean(np.asarray(x[:frames * win], dtype=np.float64).reshape(frames, win) ** 2, axis=1))
    top = float(rms.max())
    if top <= 0:
        return x
    loud = np.nonzero(rms >= top * 10 ** (floor_db / 20))[0]
    start = 0 if a is None else int(max(0.0, float(a) - lead) * rate)
    end = n if b is None else int(min(n, math.ceil((float(b) + tail) * rate)))
    start = min(start, max(0, int(loud[0]) * win - int(lead * rate)))
    end = max(end, min(n, (int(loud[-1]) + 1) * win + int(0.12 * rate)))
    if end - start < int(0.1 * rate) or (start == 0 and end >= n):
        return x
    y = np.array(x[start:end], dtype=np.float32)
    f = min(len(y) // 4, int(0.005 * rate))
    if f > 1:
        ramp = np.linspace(0.0, 1.0, f, dtype=np.float32)
        if start > 0:
            y[:f] *= ramp
        if end < n:
            y[-f:] *= ramp[::-1]
    return y


def convert(data, filename, decoder, use_scipy=None, trim=None):
    """Any upload -> (mono 48 kHz float samples, loudness info). Raises RecordingError in plain words.
    `trim`: (start, end) of the words in seconds (a generated voice: known from the service's timing of each
    character), see trim_to_speech; None keeps all of it."""
    if not data:
        raise RecordingError("The file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise RecordingError("The file is too large. A spoken line of up to a minute is far smaller.")
    ext = os.path.splitext(filename or "")[1].lower().lstrip(".")
    if not EXT_RE.match(ext):
        ext = "wav" if data[:4] == b"RIFF" else "mp3"
    x = rate = None
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        try:
            x, rate = read_wav(data)
        except ValueError:
            x = None
    if x is None:
        wav = decoder.decode(data, ext)
        try:
            x, rate = read_wav(wav)
        except ValueError:
            raise RecordingError("This file could not be read as sound. Use an MP3, WAV, OGG, FLAC or M4A "
                                 "recording.")
    if trim:
        x = trim_to_speech(x, rate, trim)
    if not len(x):
        raise RecordingError("This file contains no sound.")
    seconds = len(x) / rate
    if seconds > MAX_SECONDS:
        raise RecordingError(f"This sound file is {seconds:.0f} seconds long. The limit is {MAX_SECONDS} seconds: "
                             "the game shows one caption per line, and long lines also make the files very "
                             "large. Cut it into shorter lines and add those.")
    x = resample(x, rate, RATE, use_scipy)
    return normalise(x, RATE, use_scipy=use_scipy)


# ---------------------------------------------------------------- the store
def _now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _write_json_atomic(target, obj):
    tmp = target + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    import settings as _settings      # tried again while another program holds the file a moment (web tool 0.7.5)
    _settings.replace_retrying(tmp, target)


def voice_for(speaker):
    return "cdb_" + speaker.lower()


def clean_person(name):
    """A person's name as it is kept: one line, no spaces at its ends, at most 60 characters ("" = no name)."""
    return re.sub(r"[\s\x00-\x1f\x7f]+", " ", str(name or "")).strip()[:MAX_PERSON].strip()


def split_speaker(who):
    """"heard:Alustin" -> ("heard", "Alustin"); "Kliff" -> ("Kliff", ""). (None, "") when nobody is meant."""
    sp, _, person = str(who or "").partition(":")
    if sp not in SPEAKERS or (person and sp != HEARD):
        return None, ""
    return sp, clean_person(person)


def speaker_key(rec):
    """Who says a line, in one word: "Kliff", "heard:Alustin", or "heard" when no name was given."""
    return f"{HEARD}:{rec['person']}" if rec.get("person") and rec.get("speaker") == HEARD else rec.get("speaker")


def who_name(who):
    """The name of a speaker_key, to show."""
    sp, person = split_speaker(who)
    return person or SPEAKER_NAMES.get(sp, str(who or ""))


def game_file_name(rec):
    name = f"{rec['voice']}_{rec['lineKey']}"
    if not NAME_RE.match(name):
        raise RecordingError("The recording's file name is not valid.")
    return name + GAME_FILE_EXT


def known_languages():
    import translate
    return translate.LANGUAGES


class Store:
    """The lines of every pack (your own recordings, and the lines that come with the CDBanter mod): the same calls
    as before packs existed, but each line lives in its pack (packs.py): its entry in the pack's pack.json, its
    sounds in the pack's folder. A line of a pack you may not change (the CDBanter pack without author mode) can be
    listened to and used, not changed (convs.ReadOnlyError)."""

    def __init__(self, data_dir, decoder=None, variant=DEFAULT_VARIANT, use_scipy=None, library=None, mod_dir=None):
        import packs
        self.data_dir = data_dir
        self.library = library or packs.Library(data_dir, mod_dir=mod_dir)
        self.decoder = decoder or Decoder(data_dir=data_dir)
        self.variant = variant
        self.use_scipy = use_scipy
        self._lock = self.library.lock

    # -------------------------------------------------- reading
    def all(self):
        """Every line of every pack (switched on or off), each with "pack" and "tier"."""
        return self.library.lines()

    def _find(self, field, value):
        """The first line whose `field` is `value`, as the caller's own copy, or None. Only that line is copied (web
        tool 0.9.0: every look-up copied every line of every pack)."""
        kept = getattr(self.library, "lines_kept", None)
        if kept is None:
            return next((r for r in self.all() if r.get(field) == value), None)
        import convs
        r = next((r for r in kept()[1] if r.get(field) == value), None)
        return convs.jcopy(r) if r is not None else None

    def get(self, rid):
        r = self._find("id", rid)
        if r is None:
            raise NotFound("This custom line no longer exists.")
        return r

    def by_line_key(self, line_key):
        """The line a conversation step points at (lineKey is unique and never changes, the voice prefix changes with
        the speaker). None when it was deleted."""
        return self._find("lineKey", line_key)

    def path(self, kind, rec):
        if kind not in ("preview", "game", "original"):
            raise ValueError(kind)
        if kind == "game":
            game_file_name(rec)        # checks the name
        return self.library.line_file(rec, kind)

    def game_files(self, packs=None):
        """{file name: full path} of every line's game file (of the packs listed, or of all). A line without a voice yet
        has none."""
        return {game_file_name(r): self.path("game", r) for r in self.all()
                if (packs is None or r.get("pack") in packs) and has_sound(r)}

    def voiced(self):
        """The same lines for installing into the game: only those with a sound (VoicedView)."""
        return VoicedView(self)

    def writable(self, rec):
        return self.library.writable(rec.get("pack") or "")

    def _change(self, rec, fn):
        """Change one line's entry in its pack: fn(entry) changes it in place. Returns the new entry (with pack and
        tier)."""
        pid, rid = rec["pack"], rec["id"]

        def apply(data):
            for x in data["lines"]:
                if x.get("id") == rid:
                    fn(x)
                    return dict(x)
            raise NotFound("This custom line no longer exists.")
        out = self.library.update(pid, apply)
        return dict(out, pack=pid, tier=rec.get("tier"))

    # -------------------------------------------------- add
    def _new_key(self, items):
        used = {r.get("lineKey") for r in items}
        while True:
            k = "u" + secrets.token_hex(4)
            if k not in used:
                return k

    def add(self, data, filename, speaker="Kliff", caption="", caption_language=DEFAULT_CAPTION_LANG, name=None, pack=None,
            trim=None, extra=None):
        """A new line from an uploaded sound file, into `pack` (a pack id or name; by default "My lines"). `trim`: see
        convert(); `extra`: more fields for its entry (where a generated voice came from: "voiceTake")."""
        speaker, person = split_speaker(speaker)
        if not speaker:
            raise RecordingError(WHO_SAYS)
        if caption_language not in known_languages():
            raise RecordingError("Unknown caption language.")
        pid = self.library.resolve(pack)
        if not self.library.writable(pid):
            import convs
            raise convs.ReadOnlyError("Lines can only be added to a pack of yours (the Original Pack is read only).")
        caption, spoken = split_spoken(caption)
        x, loud = convert(data, filename, self.decoder, self.use_scipy, trim=trim)
        s16 = to_int16(x)
        ext = os.path.splitext(filename or "")[1].lower().lstrip(".")
        ext = ext if EXT_RE.match(ext) else "bin"
        base = os.path.splitext(os.path.basename((filename or "").replace("\\", "/")))[0]
        with self._lock:
            items = self.all()
            rec = {
                "id": "rec_" + secrets.token_hex(6),
                "name": (clean_caption(name or "").strip() or base or "New line").strip()[:80],
                "speaker": speaker,
                "voice": voice_for(speaker),
                "lineKey": self._new_key(items),
                "durationMs": int(round(len(s16) * 1000 / RATE)),
                "captionLanguage": caption_language,
                "captions": {caption_language: caption} if caption else {},
                "autoTranslated": [],
                "loudness": loud,
                "sourceExt": ext,
                "addedAt": _now(),
            }
            rec.update({k: v for k, v in (extra or {}).items() if k in EXTRA_FIELDS})
            if person:
                rec["person"] = person
            if spoken:
                rec["voiceText"] = spoken
            while any(r.get("id") == rec["id"] for r in items):
                rec["id"] = "rec_" + secrets.token_hex(6)
            full = dict(rec, pack=pid, tier=self.library.get(pid)["tier"])
            for kind, payload in (("original", data), ("preview", plain_wav(s16)),
                                  ("game", write_game_file(s16, RATE, self.variant))):
                p = self.path(kind, full)
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, "wb") as f:
                    f.write(payload)
            self.library.update(pid, lambda d: d["lines"].append(dict(rec)))
            return full

    def add_text(self, speaker="Kliff", caption="", caption_language=DEFAULT_CAPTION_LANG, name=None, pack=None):
        """A new line that is only written so far: who says it and its caption, no voice yet ("noSound"). It gets its
        sound later from a sound file or a generated voice (set_sound). Until then nothing that uses it goes to the
        game."""
        speaker, person = split_speaker(speaker)
        if not speaker:
            raise RecordingError(WHO_SAYS)
        if caption_language not in known_languages():
            raise RecordingError("Unknown caption language.")
        if len(str(caption or "").strip()) > 1000:
            raise RecordingError("A caption can be at most 1000 characters long.")
        caption, spoken = split_spoken(caption)       # the audio tags are spoken, never shown in the caption
        if not caption:
            raise RecordingError("Write what is said first." if not spoken else
                                 "Write the words too: audio tags alone are not a line.")
        pid = self.library.resolve(pack)
        if not self.library.writable(pid):
            import convs
            raise convs.ReadOnlyError("Lines can only be added to a pack of yours (the Original Pack is read only).")
        nm = clean_caption(str(name or "")).strip() or (caption if len(caption) <= 60 else caption[:59].rstrip() + "…")
        with self._lock:
            items = self.all()
            rec = {
                "id": "rec_" + secrets.token_hex(6),
                "name": nm[:80],
                "speaker": speaker,
                "voice": voice_for(speaker),
                "lineKey": self._new_key(items),
                "durationMs": 0,
                "captionLanguage": caption_language,
                "captions": {caption_language: caption},
                "autoTranslated": [],
                "noSound": True,
                "addedAt": _now(),
            }
            if person:
                rec["person"] = person
            if spoken:
                rec["voiceText"] = spoken
            while any(r.get("id") == rec["id"] for r in items):
                rec["id"] = "rec_" + secrets.token_hex(6)
            self.library.update(pid, lambda d: d["lines"].append(dict(rec)))
            return dict(rec, pack=pid, tier=self.library.get(pid)["tier"])

    def set_sound(self, rid, data, filename, trim=None, extra=None):
        """Give a line a new sound (a sound file, or a generated voice): converted exactly like an upload, then its
        sound for listening, its game file and its length are replaced. Its id, line id, captions and speaker stay, so
        the conversations and rotations that use it keep it. `extra`: see add()."""
        rec = self.get(rid)
        if not self.writable(rec):
            import convs
            raise convs.ReadOnlyError("This line belongs to the Original Pack, which only its maker changes.")
        x, loud = convert(data, filename, self.decoder, self.use_scipy, trim=trim)   # before the lock: may take a while
        s16 = to_int16(x)
        ext = os.path.splitext(filename or "")[1].lower().lstrip(".")
        ext = ext if EXT_RE.match(ext) else "bin"
        with self._lock:
            rec = self.get(rid)
            old_original = self.path("original", rec) if rec.get("sourceExt") else None
            new = dict(rec, durationMs=int(round(len(s16) * 1000 / RATE)), loudness=loud, sourceExt=ext)
            new.pop("noSound", None)
            for k in EXTRA_FIELDS:
                new.pop(k, None)
            new.update({k: v for k, v in (extra or {}).items() if k in EXTRA_FIELDS})
            for kind, payload in (("original", data), ("preview", plain_wav(s16)),
                                  ("game", write_game_file(s16, RATE, self.variant))):
                p = self.path(kind, new)
                os.makedirs(os.path.dirname(p), exist_ok=True)
                tmp = p + ".tmp"
                with open(tmp, "wb") as f:
                    f.write(payload)
                os.replace(tmp, p)
            if old_original and os.path.normcase(old_original) != os.path.normcase(self.path("original", new)):
                try:
                    os.remove(old_original)
                except OSError:
                    pass
            keep = {k: v for k, v in new.items() if k not in ("pack", "tier")}
            return self._change(rec, lambda e: (e.clear(), e.update(keep)))

    # -------------------------------------------------- edit
    def update(self, rid, changes):
        """changes may hold name, speaker, captionLanguage, captions ({lang: text}; "" removes one)."""
        changes = changes or {}
        langs = known_languages()
        with self._lock:
            rec = self.get(rid)
            if not self.writable(rec):
                import convs
                raise convs.ReadOnlyError("This line belongs to the Original Pack, which only its maker changes.")
            new = dict(rec)
            new["captions"] = dict(rec.get("captions") or {})
            new["autoTranslated"] = list(rec.get("autoTranslated") or [])
            if "name" in changes:
                nm = str(changes["name"] or "").strip()
                if not nm:
                    raise RecordingError("The name cannot be empty.")
                new["name"] = nm[:80]
            if "speaker" in changes:
                speaker, person = split_speaker(changes["speaker"])
                if not speaker:
                    raise RecordingError(WHO_SAYS)
                new["speaker"], new["voice"] = speaker, voice_for(speaker)
                new.pop("person", None)
                if person:
                    new["person"] = person
            if "captionLanguage" in changes:
                if changes["captionLanguage"] not in langs:
                    raise RecordingError("Unknown caption language.")
                new["captionLanguage"] = changes["captionLanguage"]
            if "captions" in changes:
                caps = changes["captions"]
                if not isinstance(caps, dict):
                    raise RecordingError("Captions must be given per language.")
                for lang, text in caps.items():
                    if lang not in langs:
                        raise RecordingError("Unknown caption language.")
                    text = str(text or "").strip()
                    if len(text) > 1000:
                        raise RecordingError("A caption can be at most 1000 characters long.")
                    text, spoken = split_spoken(text)       # audio tags never stay in a caption
                    if text:
                        new["captions"][lang] = text
                    else:
                        new["captions"].pop(lang, None)
                    if lang in new["autoTranslated"]:      # edited by hand: no longer "translated automatically"
                        new["autoTranslated"].remove(lang)
                    if lang == new["captionLanguage"]:
                        # the words its voice says: the tags written here, else what was kept while still the same words
                        if spoken:
                            new["voiceText"] = spoken
                        elif new.get("voiceText") and strip_tags(new["voiceText"]) != text:
                            new.pop("voiceText", None)
            if new["voice"] != rec["voice"] and has_sound(rec):
                old, cur = self.path("game", rec), self.path("game", new)
                if os.path.isfile(old):
                    os.replace(old, cur)
                else:
                    self._make_game_file(new)
            keep = {k: v for k, v in new.items() if k not in ("pack", "tier")}
            return self._change(rec, lambda x: (x.clear(), x.update(keep)))

    def set_translations(self, rid, texts):
        """Store captions that came from a translation service; they get the "translated automatically"
        mark. Captions edited by hand are never overwritten."""
        langs = known_languages()
        with self._lock:
            rec = self.get(rid)
            caps = dict(rec.get("captions") or {})
            auto = list(rec.get("autoTranslated") or [])
            for lang, text in texts.items():
                if lang not in langs or lang == rec["captionLanguage"]:
                    continue
                if lang in caps and lang not in auto:
                    continue
                caps[lang] = str(text).strip()[:1000]
                if lang not in auto:
                    auto.append(lang)
            return self._change(rec, lambda x: x.update(captions=caps, autoTranslated=auto))

    def needs_translation(self, rec, targets):
        """Languages of `targets` that are empty or still automatic (never hand-edited ones)."""
        caps, auto = rec.get("captions") or {}, rec.get("autoTranslated") or []
        return [l for l in targets if l != rec["captionLanguage"] and (l not in caps or l in auto)]

    def set_voice_text(self, rid, text):
        """What the line's voice says (a take made for it with audio tags or other words): kept so its voice panel
        opens with it next time. The same words as its caption keep nothing."""
        with self._lock:
            rec = self.get(rid)
            if not self.writable(rec):
                return rec
            text = str(text or "").strip()[:1000]
            keep = text if text and text != caption_for(rec, rec.get("captionLanguage")).strip() else ""
            if keep == (rec.get("voiceText") or ""):
                return rec
            return self._change(rec, lambda x: x.update(voiceText=keep) if keep else x.pop("voiceText", None))

    def delete(self, rid):
        with self._lock:
            rec = self.get(rid)
            if not self.writable(rec):
                import convs
                raise convs.ReadOnlyError("This line belongs to the Original Pack, which only its maker changes.")
            self.library.update(rec["pack"], lambda d: d.update(lines=[x for x in d["lines"] if x.get("id") != rid]))
            for kind in ("original", "preview", "game"):
                try:
                    os.remove(self.path(kind, rec))
                except OSError:
                    pass
            return True

    def move(self, rid, pack):
        """Move a line into another pack (by id or name; both packs must be ones you may change). Its line id stays,
        so the conversations and rotations that use it keep finding it. Returns the moved line."""
        import convs
        with self._lock:
            rec = self.get(rid)
            to = self.library.get(self.library.resolve(pack, create=False)) if pack else None
            if not to:
                raise RecordingError("Pick the pack to move it to.")
            if to["id"] == rec["pack"]:
                return rec
            if not self.writable(rec) or not self.library.writable(to):
                raise convs.ReadOnlyError("Lines can only be moved between packs of yours (the Original Pack is read only).")
            new = dict(rec, pack=to["id"], tier=to["tier"])
            moved = []
            for kind in ("preview", "game", "original"):
                src, dst = self.path(kind, rec), self.path(kind, new)
                if os.path.isfile(src):
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    shutil.copy2(src, dst)
                    moved.append(src)
            entry = {k: v for k, v in rec.items() if k not in ("pack", "tier")}
            self.library.update(to["id"], lambda d: d["lines"].append(dict(entry)))
            self.library.update(rec["pack"], lambda d: d.update(lines=[x for x in d["lines"] if x.get("id") != rid]))
            for src in moved:
                try:
                    os.remove(src)
                except OSError:
                    pass
            return self.get(rid)

    # -------------------------------------------------- game files
    def _make_game_file(self, rec):
        with open(self.path("preview", rec), "rb") as f:
            x, rate = read_wav(f.read())
        p = self.path("game", rec)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(write_game_file(to_int16(x), rate, self.variant))

    def rebuild_game_files(self, variant=None):
        """Remake every game file of the packs you may change (after the in-game test picks a variant)."""
        if variant:
            if variant not in VARIANTS:
                raise ValueError(f"unknown game file variant {variant!r}")
            self.variant = variant
        with self._lock:
            n = 0
            for rec in self.all():
                if self.writable(rec) and has_sound(rec):
                    self._make_game_file(rec)
                    n += 1
            return n


# ---------------------------------------------------------------- conversation steps
def lines_of(steps):
    """Every line of a dialogue's steps in play order, also inside branches (CONTRACT.md 6k: a branch block's ways one
    after the other, "otherwise" last)."""
    out = []
    for s in steps or []:
        if not isinstance(s, dict):
            continue
        if s.get("type") == "branch":
            for w in list(s.get("branches") or []) + ([s["else"]] if isinstance(s.get("else"), dict) else []):
                if isinstance(w, dict):
                    out += lines_of(w.get("steps"))
        else:
            out.append(s)
    return out


def caption_for(rec, language):
    caps = rec.get("captions") or {}
    return caps.get(language) or caps.get(rec.get("captionLanguage")) or ""


def step_for(rec, language):
    """The conversation step for this recording (CONTRACT.md section 1, plus 6b's soundFormat), with
    `texts`: every caption for the in-game language selector."""
    return {
        "speaker": rec["speaker"],
        "lineKey": rec["lineKey"],
        "voice": rec["voice"],
        "text": clean_caption(caption_for(rec, language)),         # what the game shows: never an audio tag
        "pauseBeforeMs": PAUSE_BEFORE_MS,
        "durationMs": int(rec.get("durationMs") or 0),
        "soundFormat": SOUND_FORMAT,
        "texts": {k: clean_caption(v) for k, v in (rec.get("captions") or {}).items()},
    }


def public(rec):
    """A recording as the page sees it: no file paths, no internal file names. With packs: which pack it is in and
    whether that is the CDBanter pack ("cdbanter") or yours ("yours")."""
    out = {k: rec[k] for k in ("id", "name", "speaker", "lineKey", "durationMs", "captionLanguage", "addedAt", "pack", "tier")
           if k in rec}
    if rec.get("person"):
        out["person"] = rec["person"]
    out["captions"] = dict(rec.get("captions") or {})
    out["autoTranslated"] = list(rec.get("autoTranslated") or [])
    out["loudness"] = dict(rec.get("loudness") or {})
    out["noSound"] = not has_sound(rec)
    if rec.get("voiceTake"):
        out["voiceTake"] = rec["voiceTake"]
    if rec.get("voiceText"):
        out["voiceText"] = rec["voiceText"]
    return out


def has_sound(rec):
    """False for a line that is only written so far (no voice yet)."""
    return not rec.get("noSound")


class VoicedView:
    """A store's lines that have a sound: what installing into the game works with (recordings_install reads all(),
    path() and library). A line without a voice yet has no file to install."""

    def __init__(self, store):
        self.store = store
        self.library = getattr(store, "library", None)

    def all(self):
        return [r for r in self.store.all() if has_sound(r)]

    def path(self, kind, rec):
        return self.store.path(kind, rec)

    def game_files(self, packs=None):
        return self.store.game_files(packs)
