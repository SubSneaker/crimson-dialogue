"""Samples -> an MP3 file, with the encoder that is part of Windows (Media Foundation), standard library only.

encode(samples, rate, kbps) takes mono 16-bit samples at 48000 or 44100 and gives the bytes of an MP3. Raises Mp3Error
when this Windows has no MP3 encoder (an "N" edition without the media pack): the caller then writes a WAV instead.
"""
import ctypes
import os
import shutil
import sys
import tempfile
import uuid
from ctypes import POINTER, byref, c_int64, c_long, c_uint32, c_uint64, c_ulong, c_void_p, c_wchar_p


class Mp3Error(Exception):
    pass


class GUID(ctypes.Structure):
    _fields_ = [("b", ctypes.c_ubyte * 16)]

    def __init__(self, text):
        super().__init__((ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le))


MAJOR_TYPE = "48eba18e-f8c9-4687-bf11-0a74c9f96a8f"
SUBTYPE = "f7e34c9a-42e8-4714-b74b-cb29d72c35e5"
AUDIO = "73647561-0000-0010-8000-00aa00389b71"
PCM = "00000001-0000-0010-8000-00aa00389b71"
MP3 = "00000055-0000-0010-8000-00aa00389b71"
CHANNELS = "37e48bf5-645e-4c5b-89de-ada9e29b696a"
RATE = "5faeeae7-0290-4c31-9e8a-c534f68d9dba"
BITS = "f2deb57f-40fa-4764-aa33-ed4f2d1ff669"
ALIGN = "322de230-9eeb-43bd-ab7a-ff412251541d"
BYTES_PER_SECOND = "1aab75c8-cfef-451c-ab95-ac034b8e1731"

MF_VERSION = 0x00020070
# places in the interfaces' tables of routines
RELEASE = 2
GET_UINT32, SET_UINT32, SET_GUID = 7, 21, 24
COLLECTION_COUNT, COLLECTION_GET = 3, 4
SAMPLE_SET_TIME, SAMPLE_SET_DURATION, SAMPLE_ADD_BUFFER = 36, 38, 42
BUFFER_LOCK, BUFFER_UNLOCK, BUFFER_SET_LENGTH = 3, 4, 6
WRITER_ADD_STREAM, WRITER_SET_INPUT, WRITER_BEGIN, WRITER_WRITE, WRITER_FINALIZE = 3, 4, 5, 6, 11


def _call(obj, index, types, *args):
    table = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    hr = ctypes.WINFUNCTYPE(c_long, c_void_p, *types)(table[index])(obj, *args)
    if hr < 0:
        raise Mp3Error(f"Windows' MP3 encoder answered 0x{hr & 0xFFFFFFFF:08X}")
    return hr


class _Things:
    """Everything made is released at the end, newest first."""

    def __init__(self):
        self.all = []

    def keep(self, p):
        if not p:
            raise Mp3Error("Windows' MP3 encoder gave nothing back")
        self.all.append(p)
        return p

    def release(self):
        while self.all:
            _call(self.all.pop(), RELEASE, ())


def _need(hr, what):
    if hr < 0:
        raise Mp3Error(f"{what}: 0x{hr & 0xFFFFFFFF:08X}")


def _get(mtype, name):
    v = c_uint32()
    try:
        _call(mtype, GET_UINT32, (POINTER(GUID), POINTER(c_uint32)), byref(GUID(name)), byref(v))
    except Mp3Error:
        return 0
    return v.value


def _pick_output(mf, things, rate, kbps):
    """The encoder's own description of "MP3, mono, this rate, this many kilobits" (it refuses a homemade one)."""
    coll = c_void_p()
    mf.MFTranscodeGetAudioOutputAvailableTypes.argtypes = [POINTER(GUID), c_uint32, c_void_p, POINTER(c_void_p)]
    _need(mf.MFTranscodeGetAudioOutputAvailableTypes(byref(GUID(MP3)), 0x3F, None, byref(coll)),
          "This Windows has no MP3 encoder")
    things.keep(coll)
    n = c_ulong()
    _call(coll, COLLECTION_COUNT, (POINTER(c_ulong),), byref(n))
    best, best_kbps = None, 0
    for i in range(n.value):
        t = c_void_p()
        _call(coll, COLLECTION_GET, (c_ulong, POINTER(c_void_p)), i, byref(t))
        things.keep(t)
        k = _get(t, BYTES_PER_SECOND) * 8 // 1000
        if _get(t, CHANNELS) == 1 and _get(t, RATE) == rate and best_kbps < k <= kbps:
            best, best_kbps = t, k
    if best is None:
        raise Mp3Error("Windows' MP3 encoder does not offer this sound quality")
    return best


def encode(samples, rate=48000, kbps=192):
    if sys.platform != "win32":
        raise Mp3Error("MP3 files are made with Windows' own encoder")
    raw = memoryview(samples.astype("<i2").tobytes() if hasattr(samples, "astype") else bytes(samples))
    ole = ctypes.windll.ole32
    try:
        mf, rw = ctypes.windll.mfplat, ctypes.windll.mfreadwrite
        mft = ctypes.windll.mf
    except OSError:
        raise Mp3Error("This Windows has no media features installed") from None
    work = tempfile.mkdtemp(prefix="cdbmp3_")
    out = os.path.join(work, "out.mp3")
    things = _Things()
    com = ole.CoInitializeEx(None, 0) >= 0
    started = False
    try:
        _need(mf.MFStartup(MF_VERSION, 0), "Windows' media features did not start")
        started = True
        target = _pick_output(mft, things, rate, kbps)
        src = c_void_p()
        _need(mf.MFCreateMediaType(byref(src)), "media type")
        things.keep(src)
        for name, val in ((MAJOR_TYPE, AUDIO), (SUBTYPE, PCM)):
            _call(src, SET_GUID, (POINTER(GUID), POINTER(GUID)), byref(GUID(name)), byref(GUID(val)))
        for name, val in ((CHANNELS, 1), (RATE, rate), (BITS, 16), (ALIGN, 2), (BYTES_PER_SECOND, rate * 2)):
            _call(src, SET_UINT32, (POINTER(GUID), c_uint32), byref(GUID(name)), val)
        writer = c_void_p()
        rw.MFCreateSinkWriterFromURL.argtypes = [c_wchar_p, c_void_p, c_void_p, POINTER(c_void_p)]
        _need(rw.MFCreateSinkWriterFromURL(out, None, None, byref(writer)), "MP3 file")
        things.keep(writer)
        stream = c_ulong()
        _call(writer, WRITER_ADD_STREAM, (c_void_p, POINTER(c_ulong)), target, byref(stream))
        _call(writer, WRITER_SET_INPUT, (c_ulong, c_void_p, c_void_p), stream.value, src, None)
        _call(writer, WRITER_BEGIN, ())
        step = rate * 2                                          # a second at a time
        for pos in range(0, len(raw), step):
            part = bytes(raw[pos:pos + step])
            mine = _Things()
            try:
                buf, smp, ptr = c_void_p(), c_void_p(), c_void_p()
                _need(mf.MFCreateMemoryBuffer(c_uint32(len(part)), byref(buf)), "memory")
                mine.keep(buf)
                _call(buf, BUFFER_LOCK, (POINTER(c_void_p), c_void_p, c_void_p), byref(ptr), None, None)
                ctypes.memmove(ptr, part, len(part))
                _call(buf, BUFFER_UNLOCK, ())
                _call(buf, BUFFER_SET_LENGTH, (c_ulong,), len(part))
                _need(mf.MFCreateSample(byref(smp)), "sample")
                mine.keep(smp)
                _call(smp, SAMPLE_ADD_BUFFER, (c_void_p,), buf)
                _call(smp, SAMPLE_SET_TIME, (c_int64,), pos // 2 * 10_000_000 // rate)
                _call(smp, SAMPLE_SET_DURATION, (c_int64,), len(part) // 2 * 10_000_000 // rate)
                _call(writer, WRITER_WRITE, (c_ulong, c_void_p), stream.value, smp)
            finally:
                mine.release()
        _call(writer, WRITER_FINALIZE, ())
        things.release()
        with open(out, "rb") as f:
            data = f.read()
        if len(data) < 100:
            raise Mp3Error("Windows' MP3 encoder made an empty file")
        return data
    finally:
        things.release()
        if started:
            mf.MFShutdown()
        if com:
            ole.CoUninitialize()
        shutil.rmtree(work, ignore_errors=True)
