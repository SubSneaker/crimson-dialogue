r"""The game's data tables (gamedata/binarystaticinfo__/bin/<name>.staticinfoheader + .staticinfobody) in either layout.

Up to Steam build 26776744 the header is a count and (key, offset) per record, and each record starts with its own
internal name: u32 length, name, then key and fields. 2.06 (Steam build 26949954, re\inv\port\FINDINGS-2.06.md) moved the
names into the header: a u16 (or u32) count, then (key, u32 length, name, u32 offset, u32 size) per record, and each record is the
key, a u32 running number, then the same fields. (The same was found for the armour tables:
witcher_armor\scripts\static_table.py.)

split(h, b) gives [(key, record)] in the header's order with every record in the EARLIER layout (u32 name length, name,
key, fields), rebuilt from a 2.06 table, so the row readers written for it keep working unchanged. A table whose fields
themselves changed in 2.06 is not undone here: each reader's output is compared with the earlier one (FINDINGS-2.06.md).
layout(h) says which layout a header has ('2.06', 'old', or None).
"""
import struct


def _parse_206(h):
    for cw, kw in ((2, 4), (2, 2), (4, 4), (4, 2)):      # the count is a u16 or (questinfo, missioninfo ...) a u32
        if len(h) < cw:
            continue
        n = struct.unpack_from('<H' if cw == 2 else '<I', h, 0)[0]
        try:
            p, out = cw, []
            for _ in range(n):
                k = struct.unpack_from('<I' if kw == 4 else '<H', h, p)[0]
                ln = struct.unpack_from('<I', h, p + kw)[0]
                if ln > 4096:
                    raise ValueError
                nm = h[p + kw + 4:p + kw + 4 + ln]
                off, size = struct.unpack_from('<II', h, p + kw + 4 + ln)
                p += kw + 12 + ln
                out.append((k, nm, off, size))
            if p == len(h) and all(a[2] + a[3] == b[2] for a, b in zip(out, out[1:])):
                return out, kw
        except (struct.error, ValueError):
            pass
    return None, 0


def _parse_old(h):
    for cw, ks in ((2, 4), (4, 4), (2, 2)):
        if len(h) < cw:
            continue
        n = struct.unpack_from('<H' if cw == 2 else '<I', h, 0)[0]
        if cw + n * (ks + 4) == len(h):
            return [struct.unpack_from('<II' if ks == 4 else '<HI', h, cw + (ks + 4) * i) for i in range(n)]
    return None


def layout(h):
    if _parse_206(h)[0] is not None:
        return '2.06'
    return 'old' if _parse_old(h) is not None else None


def split(h, b, name='table'):
    """[(key, record in the earlier layout)], in the header's order"""
    ents, kw = _parse_206(h)
    if ents is not None:
        out = []
        for k, nm, off, size in ents:
            rec = b[off:off + size]
            if len(rec) < kw + 4 or struct.unpack_from('<I' if kw == 4 else '<H', rec, 0)[0] != k:
                raise ValueError(f'{name}: record {k} does not start with its key')
            out.append((k, struct.pack('<I', len(nm)) + nm + rec[:kw] + rec[kw + 4:]))
        return out
    ents = _parse_old(h)
    if ents is None:
        raise ValueError(f'{name}: unknown header layout ({len(h)} bytes)')
    offs = sorted(o for k, o in ents) + [len(b)]
    nxt = {offs[i]: offs[i + 1] for i in range(len(offs) - 1)}
    return [(k, b[o:nxt[o]]) for k, o in ents]
