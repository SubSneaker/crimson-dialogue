"""Static-analysis helpers for CrimsonDesert.exe (read from disk; the main code section is not encrypted).

Usage: import cdre; x = cdre.Exe()   # then x.rtti_td(...), x.vtables_for_td(...), x.dis(va, n) ...
"""
import struct, mmap, re, bisect, sys
import numpy as np
from capstone import Cs, CS_ARCH_X86, CS_MODE_64

EXE = r"C:\Steam\steamapps\common\Crimson Desert\bin64\CrimsonDesert.exe"


class Exe:
    def __init__(self, path=EXE):
        self.f = open(path, 'rb')
        self.m = mmap.mmap(self.f.fileno(), 0, access=mmap.ACCESS_READ)
        m = self.m
        pe = struct.unpack_from('<I', m, 0x3c)[0]
        nsec = struct.unpack_from('<H', m, pe + 6)[0]
        opt = struct.unpack_from('<H', m, pe + 20)[0]
        self.base = struct.unpack_from('<Q', m, pe + 24 + 24)[0]
        self.secs = []
        so = pe + 24 + opt
        for i in range(nsec):
            name, vs, va, rs, ro = struct.unpack_from('<8sIIII', m, so + 40 * i)
            ch = struct.unpack_from('<I', m, so + 40 * i + 36)[0]
            self.secs.append((name.rstrip(b'\0').decode(), va, vs, ro, rs, ch))
        dd = pe + 24 + 112
        self.pdata_rva, self.pdata_size = struct.unpack_from('<II', m, dd + 8 * 3)
        self.code = self.secs[0]            # first section (named .reloc) is the real code
        self.md = Cs(CS_ARCH_X86, CS_MODE_64)
        self._funcs = None

    # ---- address conversion
    def rva2off(self, rva):
        for n, va, vs, ro, rs, ch in self.secs:
            if va <= rva < va + max(vs, rs):
                return ro + (rva - va) if rva - va < rs else None
        return None

    def off2rva(self, off):
        for n, va, vs, ro, rs, ch in self.secs:
            if ro <= off < ro + rs:
                return va + (off - ro)
        return None

    def va2off(self, va):
        return self.rva2off(va - self.base)

    def off2va(self, off):
        r = self.off2rva(off)
        return None if r is None else r + self.base

    def read(self, va, n):
        o = self.va2off(va)
        return self.m[o:o + n]

    def u32(self, va):
        return struct.unpack('<I', self.read(va, 4))[0]

    def u64(self, va):
        return struct.unpack('<Q', self.read(va, 8))[0]

    def cstr(self, va, n=200):
        return self.read(va, n).split(b'\0')[0].decode('latin1')

    def in_code(self, va):
        n, sva, vs, ro, rs, ch = self.code
        return self.base + sva <= va < self.base + sva + vs

    # ---- functions from the exception table
    def funcs(self):
        if self._funcs is None:
            o = self.rva2off(self.pdata_rva)
            n = self.pdata_size // 12
            a = np.frombuffer(self.m, dtype='<u4', count=n * 3, offset=o).reshape(n, 3)
            self._funcs = (a[:, 0].copy(), a[:, 1].copy())
        return self._funcs

    def func_of(self, va):
        s, e = self.funcs()
        rva = va - self.base
        i = bisect.bisect_right(s, rva) - 1
        if i >= 0 and s[i] <= rva < e[i]:
            return self.base + int(s[i]), self.base + int(e[i])
        return None

    # ---- disassembly
    def dis(self, va, nbytes=400, stop_ret=False):
        lines = []
        for ins in self.md.disasm(self.read(va, nbytes), va):
            t = f'{ins.address:x}: {ins.mnemonic} {ins.op_str}'
            mm = re.search(r'rip ([+-]) (0x[0-9a-f]+)', ins.op_str)
            if mm:
                d = int(mm.group(2), 16)
                tgt = ins.address + ins.size + (d if mm.group(1) == '+' else -d)
                t += f'   ; -> {tgt:x}' + self.describe(tgt)
            elif ins.mnemonic in ('call', 'jmp') and ins.op_str.startswith('0x'):
                pass
            lines.append(t)
            if stop_ret and ins.mnemonic in ('ret', 'int3'):
                break
        return lines

    def dis_func(self, va, maxbytes=6000):
        f = self.func_of(va)
        if not f:
            return self.dis(va, 300, stop_ret=True)
        return [f'; function {f[0]:x}..{f[1]:x} ({f[1] - f[0]} bytes)'] + self.dis(f[0], min(f[1] - f[0], maxbytes))

    def describe(self, va):
        if not (self.base <= va < self.base + 0x15000000):
            return ''
        o = self.va2off(va)
        if o is None:
            return ''
        b = self.m[o:o + 64]
        s = b.split(b'\0')[0]
        if len(s) >= 4 and all(32 <= c < 127 for c in s):
            return f' "{s.decode()}"'
        if len(b) >= 8:
            q = struct.unpack_from('<Q', b)[0]
            if self.in_code(q):
                return f' [ptr {q:x}]'
        return ''

    # ---- RTTI
    def rtti_td(self, name_substr):
        """type descriptors whose mangled name contains the text -> [(mangled, td_rva)]"""
        out = []
        pat = rb'\.\?A[VU][^\0]{0,300}?' + re.escape(name_substr.encode()) + rb'[^\0]{0,300}\0'
        for x in re.finditer(pat, self.m):
            out.append((x.group()[:-1].decode('latin1'), self.off2rva(x.start()) - 16))
        return out

    def vtables_for_td(self, td_rva):
        """find object locators referencing the type descriptor, then vtables pointing at each locator"""
        res = []
        pat = struct.pack('<I', td_rva)
        for n, va, vs, ro, rs, ch in self.secs[1:4]:
            blk = self.m[ro:ro + rs]
            i = 0
            while True:
                i = blk.find(pat, i)
                if i < 0:
                    break
                col_off = ro + i - 12
                sig, offs, cd, td, cdsc, selfr = struct.unpack_from('<IIIIII', self.m, col_off)
                if sig == 1 and selfr == self.off2rva(col_off):
                    p2 = struct.pack('<Q', self.base + selfr)
                    for n2, va2, vs2, ro2, rs2, ch2 in self.secs[1:4]:
                        b2 = self.m[ro2:ro2 + rs2]
                        j = 0
                        while True:
                            j = b2.find(p2, j)
                            if j < 0:
                                break
                            res.append((self.base + va2 + j + 8, offs))
                            j += 8
                i += 4
        return res

    def vtable_entries(self, vt_va, maxn=64):
        out = []
        for k in range(maxn):
            q = self.u64(vt_va + 8 * k)
            if not self.in_code(q):
                break
            out.append(q)
        return out

    # ---- cross references (rip-relative operand at the end of an instruction, or followed by `tail` immediate bytes)
    def xrefs(self, target_va, tails=(0,)):
        n, sva, vs, ro, rs, ch = self.code
        hits = []
        for tail in tails:
            for al in range(4):
                cnt = (rs - al) // 4
                d = np.frombuffer(self.m, dtype='<i4', count=cnt, offset=ro + al).astype(np.int64)
                pos = np.arange(cnt, dtype=np.int64) * 4 + al
                tgt = self.base + sva + pos + 4 + tail + d
                for p in pos[tgt == target_va]:
                    hits.append(self.base + sva + int(p))
        return sorted(set(hits))

    def find_str(self, s, exact=True):
        pat = (b'\0' + s.encode() + b'\0') if exact else s.encode()
        return [self.off2va(x.start() + (1 if exact else 0)) for x in re.finditer(re.escape(pat), self.m)]

    def callers(self, func_va):
        """direct call/jmp rel32 sites targeting func_va"""
        n, sva, vs, ro, rs, ch = self.code
        buf = np.frombuffer(self.m, dtype=np.uint8, count=rs, offset=ro)
        out = []
        for op in (0xE8, 0xE9):
            idx = np.nonzero(buf[:-5] == op)[0]
            for chunk in np.array_split(idx, max(1, len(idx) // 2000000)):
                d = np.zeros(len(chunk), dtype=np.int64)
                for k in range(4):
                    d |= buf[chunk + 1 + k].astype(np.int64) << (8 * k)
                d = np.where(d >= 2 ** 31, d - 2 ** 32, d)
                tgt = self.base + sva + chunk + 5 + d
                for p in chunk[tgt == func_va]:
                    out.append((self.base + sva + int(p), 'call' if op == 0xE8 else 'jmp'))
        return sorted(out)
