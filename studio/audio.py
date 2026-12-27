"""Voice previews: read a voice file straight from the game archive and turn it into a .wav the
browser can play, using vgmstream-cli (soundtool.py). Results are cached in data/cache."""
import hashlib
import os
import subprocess
import threading

import soundtool


class AudioError(Exception):
    pass


class Audio:
    def __init__(self, cache_dir, game_dir_fn, tool=None):
        self.cache_dir = cache_dir
        self.game_dir_fn = game_dir_fn
        self.tool = soundtool.as_tool(tool)
        self._locks = {}
        self._guard = threading.Lock()

    def available(self):
        why = self.tool.why()
        return not why, why

    def _lock(self, name):
        with self._guard:
            return self._locks.setdefault(name, threading.Lock())

    def read_voice_file(self, a):
        path = os.path.join(self.game_dir_fn(), *a["dir"].split("/"), f"{a['paz']}.paz")
        try:
            with open(path, "rb") as f:
                f.seek(a["offset"])
                data = f.read(a["size"])
        except OSError as ex:
            raise AudioError(f"Could not read the game archive {path}: {ex.strerror or ex}")
        if len(data) != a["size"] or data[:4] != b"RIFF":
            raise AudioError("The voice file in the game archive is not where the index says. "
                             "The game was probably patched: rebuild the index.")
        return data

    def wav(self, a):
        """a: audio row (lang, dir, paz, offset, size). Returns the path of a cached .wav."""
        ident = f"{a['lang']}|{a['dir']}|{a['paz']}|{a['offset']}|{a['size']}"
        name = hashlib.sha1(ident.encode()).hexdigest()[:20]
        sub = os.path.join(self.cache_dir, name[:2])
        out = os.path.join(sub, name + ".wav")
        if os.path.isfile(out):
            return out
        cmd = self.tool.command()
        if not cmd:
            raise AudioError(self.tool.why() or soundtool.NEEDED)
        with self._lock(name):
            if os.path.isfile(out):
                return out
            os.makedirs(sub, exist_ok=True)
            data = self.read_voice_file(a)
            src = os.path.join(sub, name + ".wem")
            tmp = os.path.join(sub, name + ".part.wav")
            with open(src, "wb") as f:
                f.write(data)
            try:
                r = subprocess.run(cmd + ["-o", tmp, src], capture_output=True, timeout=60,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if r.returncode != 0 or not os.path.isfile(tmp):
                    err = (r.stderr or r.stdout or b"").decode("utf-8", "replace").strip()[-300:]
                    raise AudioError(f"The sound program could not read this voice file: {err or r.returncode}")
                os.replace(tmp, out)
            except subprocess.TimeoutExpired:
                raise AudioError("The sound program took too long.")
            finally:
                for p in (src, tmp):
                    try:
                        os.remove(p)
                    except OSError:
                        pass
            return out

    def cache_size(self):
        total = n = 0
        for root, _d, files in os.walk(self.cache_dir):
            for f in files:
                total += os.path.getsize(os.path.join(root, f))
                n += 1
        return n, total

    def clear_cache(self):
        n = 0
        for root, _d, files in os.walk(self.cache_dir):
            for f in files:
                if f.endswith(".wav"):
                    try:
                        os.remove(os.path.join(root, f))
                        n += 1
                    except OSError:
                        pass
        return n
