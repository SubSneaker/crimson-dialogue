"""The browser tests' stand-in for ElevenLabs (tests\\fake_elevenlabs.py) on 127.0.0.1, so the sandbox studio can make
takes without the real service and without spending anything. Its sounds are ordinary WAV files (the sandbox studio has
the real sound converter). Prints its address on the first line, then answers until it is stopped."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fake_elevenlabs as fe  # noqa: E402

fake = fe.FakeElevenLabs(plan="pro")
fake.plain_audio = True
print(fake.url, flush=True)
while True:
    time.sleep(3600)
