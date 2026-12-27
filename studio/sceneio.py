"""Reads and writes the game's scene files: .paseq (the timeline of a scene) and .paseqc (its gameplay half).

    f = SceneFile(data)      # raises SceneError when anything in it is not understood
    f.write() == data        # always, for a file that was not changed
    f.root                   # Obj; f.objects() walks all of them

Both are one tree of objects behind a description of their own classes (names, types and flags of every field), so nothing here is
tied to one version of the game: a class with one field more after a game update still reads.

    header   [16 bytes, .paseq only] ff ff 04 00 ... (18 bytes), u16 number of classes, the classes, two lists of texts
    object   u16 length of the mask, the mask (which fields are written), u16 class, u8 kind (1 = a change to a preset),
             u64 number in its list (ff = not in a list; 12 bytes long in some lists), u32 the place after it, u16 version,
             u16 number of extra names, the names, the values, u32 size of all since the names
    root     the same in another order (_root), then usually an empty container of 36 bytes
    a text   u32 its number in the list; ff ff ff ff = the text follows in place (.paseqc: always in place, without the ff)
    a list   u8 1 = empty (written for fields with the flag 0x1000 even when the mask leaves them out), or 0, u32 count, ...

Pure standard library. The research behind it: re\\inv\\cutedit\\FINDINGS.md.
"""
import struct

U16, U32 = struct.Struct('<H'), struct.Struct('<I')
MAGIC = b'\xff\xff\x04\x00'
HEAD = 18
EMPTY = object()            # an empty list the mask leaves out, written as the byte 1 (None = one the mask has)
LISTS = (3, 6, 7, 10)
_FMT = {'int32': '<i', 'int': '<i', 'uint32': '<I', 'uint': '<I', 'float': '<f', 'bool': '<B', 'uint8': '<B', 'uint16': '<H',
        'uint64': '<Q', 'float2': '<2f', 'float3': '<3f', 'float4': '<4f', 'Transform': '<10f'}


class SceneError(ValueError):
    pass


class Text:
    """A text written in place instead of by its number."""
    __slots__ = ('raw',)

    def __init__(self, raw): self.raw = raw


class Obj:
    """One object. f[name] / f[name] = value for numbers and texts, .get(name), .child(name), .items(name) for what hangs on it."""
    __slots__ = ('file', 'cls', 'kind', 'number', 'extra', 'vals', 'mask_len', 'unmasked', 'version')

    def __init__(self, file, cls, kind=0, number=b'\xff' * 8, extra=()):
        self.file, self.cls, self.kind, self.number, self.extra, self.vals = file, cls, kind, number, list(extra), {}
        self.version = 0
        self.mask_len = (len(file.classes[cls][1]) + 7) // 8
        self.unmasked = set()              # lists that are written although the mask leaves them out (changes to a preset)

    @property
    def name(self): return self.file.classes[self.cls][0]

    def field(self, name): return self.file.fields[self.cls].get(name)

    def has(self, name):
        i = self.field(name)
        return i is not None and self.vals.get(i, EMPTY) not in (EMPTY, None)

    def get(self, name, default=None):
        i = self.field(name)
        if i is None or i not in self.vals: return default
        v = self.vals[i]
        if v is EMPTY or v is None: return default
        _n, typ, kind, size, _f = self.file.classes[self.cls][1][i]
        if kind in (0, 2):
            fmt = _FMT.get(typ) or {1: '<B', 2: '<H', 4: '<I', 8: '<Q'}.get(size)
            if not fmt: return v
            t = struct.unpack(fmt, v)
            return t[0] if len(t) == 1 else t
        if kind == 1: return self.file.text(v)
        if kind == 10: return [self.file.text(x) for x in v]
        if kind == 3 and typ in _FMT and struct.calcsize(_FMT[typ]) == size:
            t = [struct.unpack_from(_FMT[typ], v, k) for k in range(0, len(v), size)]
            return [x[0] if len(x) == 1 else x for x in t]
        return v

    def __getitem__(self, name): return self.get(name)

    def __setitem__(self, name, value):
        i = self.field(name)
        if i is None: raise SceneError('%s has no %s in this file' % (self.name, name))
        _n, typ, kind, size, _f = self.file.classes[self.cls][1][i]
        if kind in (0, 2):
            fmt = _FMT.get(typ) or {1: '<B', 2: '<H', 4: '<I', 8: '<Q'}.get(size)
            if isinstance(value, bytes): raw = value
            elif not fmt: raise SceneError('%s.%s cannot be set' % (self.name, name))
            else: raw = struct.pack(fmt, *(value if isinstance(value, (tuple, list)) else (value,)))
            if len(raw) != size: raise SceneError('%s.%s: wrong size' % (self.name, name))
            self.vals[i] = raw
        elif kind == 1: self.vals[i] = self.file.add_text(value)
        elif kind == 10: self.vals[i] = [self.file.add_text(x) for x in value]
        elif kind == 3:
            fmt = _FMT.get(typ)
            if not fmt or struct.calcsize(fmt) != size: raise SceneError('%s.%s cannot be set' % (self.name, name))
            self.vals[i] = b''.join(struct.pack(fmt, *(x if isinstance(x, (tuple, list)) else (x,))) for x in value)
        else: self.vals[i] = value

    def drop(self, name):
        i = self.field(name)
        if i is None or i not in self.vals: return
        _n, _t, kind, _z, flags = self.file.classes[self.cls][1][i]
        if kind in LISTS and flags & 0x1000 and not flags & 0x82: self.vals[i] = EMPTY
        else: del self.vals[i]

    def child(self, name):
        v = self.get(name)
        return v if isinstance(v, Obj) else None

    def items(self, name):
        """The list itself: changing it changes the file."""
        i = self.field(name)
        v = self.vals.get(i) if i is not None else None
        return v.objs if isinstance(v, ObjList) else []

    def set_items(self, name, objs):
        """Puts these objects in the list, in this order, and numbers them the way the game's files do: from 0 on, only in
        _childNodeList each has the number of the one before it."""
        i = self.field(name)
        if i is None: raise SceneError('%s has no %s in this file' % (self.name, name))
        if not objs: self.drop(name); return
        nodes, old = name == '_childNodeList', self.vals.get(i)
        if isinstance(old, ObjList): head = old.head
        else:
            head = b'\0' + U32.pack(0xFFFFF if nodes else 0) + bytes(8)
            self.unmasked.discard(i)
        if not nodes: head = head[:1] + U32.pack(len(objs) - 1) + head[5:]
        for k, o in enumerate(objs): o.number = struct.pack('<Q', (k - 1) & 0xFFFFF if nodes else k)
        self.vals[i] = ObjList(head, list(objs))

    def children(self):
        for v in self.vals.values():
            if isinstance(v, Obj): yield v
            elif isinstance(v, ObjList): yield from v.objs


class ObjList:
    __slots__ = ('head', 'objs')

    def __init__(self, head, objs): self.head, self.objs = head, objs


class SceneFile:
    def __init__(self, data):
        self.data = data
        at = 16 if data[16:20] == MAGIC else 0
        if data[at:at + 4] != MAGIC: raise SceneError('not a scene file')
        self.prefix, self.base = data[:at + HEAD], at          # places in the file are counted from the inner header
        p = at + HEAD
        try:
            p = self._header(p)
            self._root(p)
        except (struct.error, IndexError, UnicodeDecodeError) as x:
            raise SceneError('the file ends too early (%s)' % x)
        self.data = None

    # ---- the description of the classes and the texts

    def _header(self, p):
        d = self.data

        def s():
            nonlocal p
            n = U32.unpack_from(d, p)[0]; p += 4
            if n > len(d): raise SceneError('bad text at %x' % p)
            t = d[p:p + n]; p += n
            return t
        n = U16.unpack_from(d, p)[0]; p += 2
        self.classes = []
        for _ in range(n):
            name = s().decode(); m = U16.unpack_from(d, p)[0]; p += 2
            fields = []
            for _ in range(m):
                a, b = s().decode(), s().decode()
                k, z, f = struct.unpack_from('<HHI', d, p); p += 8
                fields.append((a, b, k, z, f))
            self.classes.append((name, fields))
        self.fields = [{f[0]: i for i, f in enumerate(c[1])} for c in self.classes]
        n = U32.unpack_from(d, p)[0]; p += 4
        self.indexed = [s() for _ in range(n)]
        n = U32.unpack_from(d, p)[0]; p += 4
        self.texts = {}
        for _ in range(n):
            i = U32.unpack_from(d, p)[0]; p += 4
            self.texts[i] = s()
        if len(self.texts) != n: raise SceneError('a text number is used twice')
        self._by_text = None
        return p

    def text(self, v):
        return (v.raw if isinstance(v, Text) else self.texts.get(v, b'')).decode('utf-8', 'replace')

    def add_text(self, t):
        """The number of a text in the file's list; adds it when it is new."""
        if isinstance(t, Text): return t
        raw = t.encode() if isinstance(t, str) else t
        if not self.base: return Text(raw)
        if self._by_text is None: self._by_text = {x: i for i, x in reversed(list(self.texts.items()))}
        if raw not in self._by_text:
            i = max(self.texts, default=-1) + 1
            self.texts[i] = raw; self._by_text[raw] = i
        return self._by_text[raw]

    def class_id(self, name):
        return next((i for i, c in enumerate(self.classes) if c[0] == name), None)

    def borrow(self, other, name):
        """Takes over the description of a class from another scene file (a file only describes the classes it uses)."""
        if self.class_id(name) is not None: return
        i = other.class_id(name)
        if i is None: raise SceneError('no %s there either' % name)
        self.classes.append((name, list(other.classes[i][1])))
        self.fields.append(dict(other.fields[i]))

    def make(self, name, **values):
        """A new object with nothing in it but `values`: what is left out has the game's own standard value."""
        i = self.class_id(name)
        if i is None: raise SceneError('this file does not know %s' % name)
        o = Obj(self, i)
        for k, (_n, _t, kind, _z, flags) in enumerate(self.classes[i][1]):
            if kind in LISTS and flags & 0x1000 and not flags & 0x82: o.vals[k] = EMPTY
        for k, v in values.items(): o[k] = v
        return o

    # ---- reading

    def _str(self, p):
        if self.base:
            i = U32.unpack_from(self.data, p)[0]; p += 4
            if i != 0xFFFFFFFF: return i, p
        n = U32.unpack_from(self.data, p)[0]; p += 4
        if p + n > len(self.data): raise SceneError('bad text at %x' % p)
        return Text(self.data[p:p + n]), p + n

    def _root(self, p):
        d = self.data
        self.start, self.gap, end = b'', b'', None
        q = p
        if self.base:                                                   # .paseq: u32 1, u32 the end, u32 0
            self.start = d[p:p + 4]; end = U32.unpack_from(d, p + 4)[0]; self.gap = d[p + 8:p + 12]
            q = p + 12
        number = d[q:q + 8]
        own, size = struct.unpack_from('<II', d, q + 8)
        if own != q + 16 - self.base or end not in (None, own + size): raise SceneError('bad start of the tree at %x' % q)
        q += 16
        n = U16.unpack_from(d, q)[0]; mask = d[q + 2:q + 2 + n]; q += 2 + n
        cls, self.root_pad = struct.unpack_from('<HH', d, q); q += 4
        self.root = Obj(self, cls, 0, number)
        q = self._values(self.root, mask, q)
        end = own + size + self.base
        if q != end: raise SceneError('%d bytes left over at %x' % (end - q, q))
        self.tail = d[q:]

    def _object(self, p):
        d = self.data
        n = U16.unpack_from(d, p)[0]
        if n > 16: raise SceneError('bad object at %x' % p)
        mask = d[p + 2:p + 2 + n]; q = p + 2 + n
        cls, kind = struct.unpack_from('<HB', d, q)
        if cls >= len(self.classes): raise SceneError('unknown class %d at %x' % (cls, p))
        e = q + 11 if U32.unpack_from(d, q + 11)[0] == q + 15 - self.base else q + 15
        o = Obj(self, cls, kind, d[q + 3:e])
        own, o.version, extra = struct.unpack_from('<IHH', d, e); e += 8
        if own != e - 4 - self.base: raise SceneError('bad object at %x (%s)' % (p, o.name))
        first = e
        if extra > 64: raise SceneError('bad object at %x (%s)' % (p, o.name))
        for _ in range(extra):
            k, m = struct.unpack_from('<HI', d, e)
            if m > 4096: raise SceneError('bad object at %x (%s)' % (p, o.name))
            o.extra.append((k, d[e + 6:e + 6 + m])); e += 6 + m
        e = self._values(o, mask, e)
        if U32.unpack_from(d, e)[0] != e + 4 - first: raise SceneError('%s at %x does not end where it says' % (o.name, p))
        return o, e + 4

    def _values(self, o, mask, p):
        d = self.data
        fields = self.classes[o.cls][1]
        o.mask_len = len(mask)
        if int.from_bytes(mask, 'little') >> len(fields): raise SceneError('bad mask at %x' % p)
        for i, (name, _typ, kind, size, flags) in enumerate(fields):
            there = i >> 3 < len(mask) and mask[i >> 3] >> (i & 7) & 1
            if kind in LISTS:
                if not there and (not flags & 0x1000 or flags & 0x82): continue
                b = d[p]
                if b == 1: p += 1; o.vals[i] = EMPTY if not there else None; continue
                if b: raise SceneError('%s.%s: bad list at %x' % (o.name, name, p))
                n = U32.unpack_from(d, p + 1)[0]; p += 5
                if n > 1000000: raise SceneError('%s.%s: bad list at %x' % (o.name, name, p))
                if not there: o.unmasked.add(i)
                if kind == 3:
                    if p + n * size > len(d): raise SceneError('%s.%s: bad list at %x' % (o.name, name, p))
                    o.vals[i] = d[p:p + n * size]; p += n * size
                elif kind == 10:
                    t = []
                    for _ in range(n): x, p = self._str(p); t.append(x)
                    o.vals[i] = t
                else:
                    head = d[p:p + 13]; p += 13; objs = []
                    for _ in range(n): x, p = self._object(p); objs.append(x)
                    o.vals[i] = ObjList(head, objs)
            elif not there: continue
            elif kind in (0, 2): o.vals[i] = d[p:p + size]; p += size
            elif kind == 1: o.vals[i], p = self._str(p)
            elif kind == 4: o.vals[i], p = self._object(p)
            elif kind == 5:
                b = d[p]; p += 1
                if b == 1: o.vals[i], p = self._object(p)
                elif b == 0: o.vals[i] = None
                else: raise SceneError('%s.%s: bad pointer at %x' % (o.name, name, p))
            else: raise SceneError('%s.%s: unknown kind %d' % (o.name, name, kind))
        return p

    # ---- writing

    def write(self):
        w = bytearray(self.prefix)

        def s(b): w.extend(U32.pack(len(b)) + b)
        w += U16.pack(len(self.classes))
        for name, fields in self.classes:
            s(name.encode()); w.extend(U16.pack(len(fields)))
            for a, b, k, z, f in fields: s(a.encode()); s(b.encode()); w.extend(struct.pack('<HHI', k, z, f))
        w += U32.pack(len(self.indexed))
        for t in self.indexed: s(t)
        w += U32.pack(len(self.texts))
        for i, t in self.texts.items(): w.extend(U32.pack(i)); s(t)
        p = len(w)
        if self.base: w += self.start + bytes(4) + self.gap
        q = len(w)
        w += self.root.number + U32.pack(q + 16 - self.base) + bytes(4)
        m = self._mask(self.root)
        w += U16.pack(len(m)) + m + struct.pack('<HH', self.root.cls, self.root_pad)
        self._write_values(w, self.root)
        if self.base: U32.pack_into(w, p + 4, len(w) - self.base)
        U32.pack_into(w, q + 12, len(w) - q - 16)
        return bytes(w) + self.tail

    @staticmethod
    def _mask(o):
        bits = 0
        for i, v in o.vals.items():
            if v is not EMPTY and i not in o.unmasked: bits |= 1 << i
        return bits.to_bytes(max(o.mask_len, (bits.bit_length() + 7) // 8), 'little')

    def _write_str(self, w, v):
        if isinstance(v, Text): w.extend((b'\xff\xff\xff\xff' if self.base else b'') + U32.pack(len(v.raw)) + v.raw)
        else: w.extend(U32.pack(v))

    def _write_object(self, w, o):
        m = self._mask(o)
        w += U16.pack(len(m)) + m
        w += struct.pack('<HB', o.cls, o.kind) + o.number
        w += struct.pack('<IHH', len(w) + 4 - self.base, o.version, len(o.extra))
        first = len(w)
        for k, t in o.extra: w.extend(struct.pack('<HI', k, len(t)) + t)
        self._write_values(w, o)
        w += U32.pack(len(w) + 4 - first)

    def _write_values(self, w, o):
        for i, (_n, _t, kind, size, _f) in enumerate(self.classes[o.cls][1]):
            if i not in o.vals: continue
            v = o.vals[i]
            if kind in LISTS:
                if v is EMPTY or v is None: w.append(1); continue
                w.append(0)
                if kind == 3: w.extend(U32.pack(len(v) // size) + v)
                elif kind == 10:
                    w.extend(U32.pack(len(v)))
                    for x in v: self._write_str(w, x)
                else:
                    w.extend(U32.pack(len(v.objs)) + v.head)
                    for x in v.objs: self._write_object(w, x)
            elif kind in (0, 2): w.extend(v)
            elif kind == 1: self._write_str(w, v)
            elif kind == 4: self._write_object(w, v)
            elif v is None: w.append(0)
            else: w.append(1); self._write_object(w, v)

    # ---- walking

    def objects(self, of=None):
        """Every object of the tree in the file's order; only those of one class name when given."""
        stack = [self.root]
        while stack:
            o = stack.pop()
            if of is None or o.name == of: yield o
            stack.extend(reversed(list(o.children())))

    def copy(self, o):
        """A copy of an object of this file with everything under it."""
        c = Obj(self, o.cls, o.kind, o.number, o.extra)
        c.mask_len, c.unmasked, c.version = o.mask_len, set(o.unmasked), o.version
        for i, v in o.vals.items():
            c.vals[i] = self.copy(v) if isinstance(v, Obj) else ObjList(v.head, [self.copy(x) for x in v.objs]) if isinstance(v, ObjList) \
                else list(v) if isinstance(v, list) else v
        return c
