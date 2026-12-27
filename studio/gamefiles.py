"""Readers for Crimson Desert game files, used by the index builder.

Copied (not imported) from cdheb/paz.py, cdheb/paloc.py and witcher_armor/scripts/cdarc.py so the
studio does not break when those folders change. The daemon itself never imports this module except
for `wem_info`, which is pure standard library.

- Archive groups: <game>/<NNNN>/0.pamt lists files stored in <NNNN>/<n>.paz. DLC groups sit under
  <game>/dlc/<dlc name>/<NNNN>/.
- Storage flags: 0 stored as is, 2 one LZ4 block, 48 ChaCha20, 50 ChaCha20 then LZ4.
- Text tables (.paloc): 512-byte header + one LZ4 block of (u64 tag, key, text) records.
- Static tables (.staticinfoheader/.staticinfobody): a key -> offset list plus record bodies.
"""
import os
import struct

M = 0xFFFFFFFF


def _rot(x, k):
    return ((x << k) | (x >> (32 - k))) & M


def hashlittle(data: bytes, initval: int = 0) -> int:
    """Bob Jenkins' lookup3 hashlittle, as used by the game."""
    length = len(data)
    a = b = c = (0xDEADBEEF + length + initval) & M
    off = 0
    while length > 12:
        a = (a + int.from_bytes(data[off:off + 4], "little")) & M
        b = (b + int.from_bytes(data[off + 4:off + 8], "little")) & M
        c = (c + int.from_bytes(data[off + 8:off + 12], "little")) & M
        a = (a - c) & M; a ^= _rot(c, 4); c = (c + b) & M
        b = (b - a) & M; b ^= _rot(a, 6); a = (a + c) & M
        c = (c - b) & M; c ^= _rot(b, 8); b = (b + a) & M
        a = (a - c) & M; a ^= _rot(c, 16); c = (c + b) & M
        b = (b - a) & M; b ^= _rot(a, 19); a = (a + c) & M
        c = (c - b) & M; c ^= _rot(b, 4); b = (b + a) & M
        off += 12
        length -= 12
    if length == 0:
        return c
    tail = data[off:] + b"\0" * (12 - length)
    a = (a + int.from_bytes(tail[0:4], "little")) & M
    b = (b + int.from_bytes(tail[4:8], "little")) & M
    c = (c + int.from_bytes(tail[8:12], "little")) & M
    c ^= b; c = (c - _rot(b, 14)) & M
    a ^= c; a = (a - _rot(c, 11)) & M
    b ^= a; b = (b - _rot(a, 25)) & M
    c ^= b; c = (c - _rot(b, 16)) & M
    a ^= c; a = (a - _rot(c, 4)) & M
    b ^= a; b = (b - _rot(a, 14)) & M
    c ^= b; c = (c - _rot(b, 24)) & M
    return c


LINE_HASH_SEED = 0xC5EDE  # aidialogstringinfo stores hashlittle(text key, 0xC5EDE) for each line


# ---------------------------------------------------------------- archives

def _varint(b, pos):
    v = shift = 0
    while True:
        c = b[pos]
        pos += 1
        v |= (c & 0x7F) << shift
        if not c & 0x80:
            return v, pos
        shift += 7


def _names(block: bytes):
    raw, pos = {}, 0
    while pos < len(block):
        start = pos
        back, pos = _varint(block, pos)
        ln, pos = _varint(block, pos)
        raw[start] = (back, block[pos:pos + ln].decode("utf-8", "replace"))
        pos += ln
    out = {}
    for off, (back, s) in raw.items():
        parts, o = [s], off
        while raw[o][0]:
            o -= raw[o][0]
            parts.append(raw[o][1])
        out[off] = "".join(reversed(parts))
    return out


def read_pamt(folder: str, group: str):
    """List the files of one archive group folder. Each entry: path, ext, paz, offset, csize,
    usize, flags, group, dir (absolute folder holding the .paz files)."""
    with open(os.path.join(folder, "0.pamt"), "rb") as f:
        d = f.read()
    pos = 4
    npaz, = struct.unpack_from("<I", d, pos); pos += 8 + 12 * npaz
    ln, = struct.unpack_from("<I", d, pos); pos += 4
    dirs = _names(d[pos:pos + ln]); pos += ln
    ln, = struct.unpack_from("<I", d, pos); pos += 4
    files = _names(d[pos:pos + ln]); pos += ln
    nd, = struct.unpack_from("<I", d, pos); pos += 4
    dirrecs = [struct.unpack_from("<IIII", d, pos + 16 * i) for i in range(nd)]
    pos += 16 * nd
    nf, = struct.unpack_from("<I", d, pos); pos += 4
    recs = [struct.unpack_from("<IIIIHH", d, pos + 20 * i) for i in range(nf)]
    pos += 20 * nf
    exts = [x.decode("ascii", "replace") for x in d[pos:][5:].split(b"\0")]
    out = []
    for _h, doff, start, cnt in dirrecs:
        for i in range(start, start + cnt):
            noff, off, cs, us, pz, fl = recs[i]
            hi = fl >> 8
            out.append(dict(path=dirs.get(doff, "") + "/" + files[noff],
                            ext=exts[hi - 1] if 0 < hi <= len(exts) else "",
                            paz=pz, offset=off, csize=cs, usize=us, flags=fl & 0xFF,
                            group=group, dir=folder))
    return out


def group_folders(game: str):
    """Yield (relative folder, group, is_dlc) for every archive group of the game and its DLCs."""
    for name in sorted(os.listdir(game)):
        if name.isdigit() and os.path.isfile(os.path.join(game, name, "0.pamt")):
            yield name, name, False
    dlc = os.path.join(game, "dlc")
    if os.path.isdir(dlc):
        for pack in sorted(os.listdir(dlc)):
            for name in sorted(os.listdir(os.path.join(dlc, pack))):
                if name.isdigit() and os.path.isfile(os.path.join(dlc, pack, name, "0.pamt")):
                    yield f"dlc/{pack}/{name}", name, True


def read_raw(e):
    with open(os.path.join(e["dir"], f"{e['paz']}.paz"), "rb") as f:
        f.seek(e["offset"])
        return f.read(e["csize"])


def _chacha(data: bytes, filename: str) -> bytes:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms  # only text tables need it
    seed = hashlittle(os.path.basename(filename).lower().encode("utf-8"), 0x000C5EDE)
    iv = struct.pack("<I", seed) * 4
    kb = seed ^ 0x60616263
    deltas = [0, 0x0A0A0A0A, 0x0C0C0C0C, 0x06060606, 0x0E0E0E0E, 0x0A0A0A0A, 0x06060606, 0x02020202]
    key = b"".join(struct.pack("<I", kb ^ x) for x in deltas)
    return Cipher(algorithms.ChaCha20(key, iv), mode=None).encryptor().update(data)


def lz4_block(raw: bytes, size: int) -> bytes:
    """One LZ4 block unpacked: with the lz4 module where it is installed, else in plain Python (a shipped Studio has only
    the standard library)."""
    try:
        import lz4.block
        return lz4.block.decompress(raw, uncompressed_size=size)
    except ImportError:
        pass
    out, p, end = bytearray(), 0, len(raw)
    while p < end:
        t = raw[p]; p += 1
        n = t >> 4
        if n == 15:
            while True:
                b = raw[p]; p += 1; n += b
                if b != 255: break
        out += raw[p:p + n]; p += n
        if p >= end: break
        back = raw[p] | raw[p + 1] << 8; p += 2
        if not 0 < back <= len(out): raise ValueError("a packed file of the game is damaged")
        n = (t & 15) + 4
        if n == 19:
            while True:
                b = raw[p]; p += 1; n += b
                if b != 255: break
        at = len(out) - back
        if back >= n: out += out[at:at + n]
        else: out += (out[at:] * (n // back + 1))[:n]
    if len(out) != size: raise ValueError("a packed file of the game is damaged")
    return bytes(out)


def read(e) -> bytes:
    raw = read_raw(e)
    fl = e["flags"]
    if fl in (48, 50):
        raw = _chacha(raw, e["path"].split("/")[-1] + e["ext"])
    if fl in (2, 50) and e["csize"] != e["usize"]:
        raw = lz4_block(raw, e["usize"])
    return raw


# ---------------------------------------------------------------- tables

def paloc_decode(data: bytes):
    """Text table bytes -> list of (tag, key, text)."""
    import lz4.block
    assert data[:5] == b"paloc", data[:16]
    cs, us = struct.unpack_from("<II", data, 9)
    payload = lz4.block.decompress(data[512:], uncompressed_size=us)
    out, pos, end = [], 0, len(payload) - 4
    while pos < end:
        tag, kl = struct.unpack_from("<QI", payload, pos)
        pos += 12
        key = payload[pos:pos + kl].decode("ascii")
        pos += kl
        tl, = struct.unpack_from("<I", payload, pos)
        pos += 4
        out.append((tag, key, payload[pos:pos + tl].decode("utf-8")))
        pos += tl
    return out


def _static_table_206(header: bytes, body: bytes):
    """The layout of game 2.06 (Steam build 26949954): u16 (or u32) count, then (key, u32 name length, name, u32 offset, u32 size) per
    record; a record is the key, a u32 running number, then its fields. Returns the records rebuilt in the earlier layout
    (u32 name length, name, key, fields) so every reader here keeps working, or None for another layout."""
    for cw, kw in ((2, 4), (2, 2), (4, 4), (4, 2)):      # the count is a u16 or (questinfo, missioninfo ...) a u32
        if len(header) < cw:
            continue
        n = struct.unpack_from("<H" if cw == 2 else "<I", header, 0)[0]
        try:
            p, ents = cw, []
            for _ in range(n):
                k = struct.unpack_from("<I" if kw == 4 else "<H", header, p)[0]
                ln = struct.unpack_from("<I", header, p + kw)[0]
                if ln > 4096:
                    raise ValueError
                nm = header[p + kw + 4:p + kw + 4 + ln]
                off, size = struct.unpack_from("<II", header, p + kw + 4 + ln)
                p += kw + 12 + ln
                ents.append((k, nm, off, size))
            if p == len(header) and all(a[2] + a[3] == b[2] for a, b in zip(ents, ents[1:])):
                out = []
                for k, nm, off, size in ents:
                    rec = body[off:off + size]
                    if len(rec) < kw + 4 or struct.unpack_from("<I" if kw == 4 else "<H", rec, 0)[0] != k:
                        raise ValueError(f"record {k} does not start with its key")
                    out.append((k, struct.pack("<I", len(nm)) + nm + rec[:kw] + rec[kw + 4:]))
                return out
        except (struct.error, ValueError):
            pass
    return None


def static_table(header: bytes, body: bytes):
    """Static table -> list of (key, record bytes), in either layout (game 2.06 moved the names into the header; the
    records come back in the earlier layout either way)."""
    rows = _static_table_206(header, body)
    if rows is not None:
        return rows
    for cw, ks in ((2, 4), (4, 4), (2, 2)):
        n = struct.unpack_from("<H" if cw == 2 else "<I", header, 0)[0]
        if cw + n * (ks + 4) == len(header):
            ents = [struct.unpack_from("<II" if ks == 4 else "<HI", header, cw + (ks + 4) * i)
                    for i in range(n)]
            offs = sorted(o for _k, o in ents) + [len(body)]
            nxt = {o: offs[i + 1] for i, o in enumerate(offs[:-1])}
            return [(k, body[o:nxt[o]]) for k, o in ents]
    raise ValueError(f"unknown static table header layout ({len(header)} bytes)")


def record_name(rec: bytes):
    """Records start with u32 length + ascii name. Returns (name, position after it)."""
    ln = struct.unpack_from("<I", rec, 0)[0]
    return rec[4:4 + ln].decode("ascii", "replace"), 4 + ln


def line_list(rec: bytes, hashes: dict):
    """One aidialogstringinfo record -> (list name, kind key, [text keys]).
    Layout: u32 name length, name, u32 key, 6 bytes, u32 kind key, then data in which each line
    appears as hashlittle(text key, 0xC5EDE). `hashes` maps those hashes back to text keys."""
    name, p = record_name(rec)
    kind = struct.unpack_from("<I", rec, p + 10)[0] if len(rec) >= p + 14 else 0
    keys, seen = [], set()
    for i in range(p, len(rec) - 3):
        k = hashes.get(struct.unpack_from("<I", rec, i)[0])
        if k and k not in seen:
            seen.add(k)
            keys.append(k)
    return name, kind, keys


# ---------------------------------------------------------------- voice files

def wem_info(head: bytes):
    """Read a Wwise .wem (RIFF/WAVE) header. Returns dict(rate, channels, samples, ms) or None.
    For format 0xFFFF (Wwise Vorbis) the sample count is the u32 at fmt+0x18 (checked against
    vgmstream on real files); for other formats it is estimated from the data size."""
    if len(head) < 12 or head[:4] != b"RIFF" or head[8:12] != b"WAVE":
        return None
    pos, fmt, data_size = 12, None, None
    while pos + 8 <= len(head):
        cid = head[pos:pos + 4]
        size = struct.unpack_from("<I", head, pos + 4)[0]
        if cid == b"fmt ":
            fmt = head[pos + 8:pos + 8 + size]
        elif cid == b"data":
            data_size = size
            break
        pos += 8 + size + (size & 1)
    if not fmt or len(fmt) < 16:
        return None
    tag, ch, rate, avg = struct.unpack_from("<HHII", fmt, 0)
    samples = None
    if tag == 0xFFFF and len(fmt) >= 0x1C:
        samples = struct.unpack_from("<I", fmt, 0x18)[0]
    elif data_size is not None and avg:
        samples = int(data_size / avg * rate)
    if not samples or not rate:
        return None
    return dict(rate=rate, channels=ch, samples=samples, ms=round(samples * 1000 / rate))
