"""Stands in for vgmstream-cli in tests: `fake_vgm.py -o out.wav in.wem` writes a small valid WAV
and counts its runs in <out folder>/../runs.txt."""
import os
import struct
import sys

out, src = sys.argv[2], sys.argv[3]
data = open(src, "rb").read()
if data[:4] != b"RIFF":
    sys.stderr.write("not a wem\n")
    sys.exit(2)
pcm = b"\0\0" * 480
hdr = b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 48000, 96000, 2, 16)
open(out, "wb").write(hdr + b"data" + struct.pack("<I", len(pcm)) + pcm)
with open(os.path.join(os.path.dirname(os.path.dirname(out)), "runs.txt"), "a") as f:
    f.write("1\n")
