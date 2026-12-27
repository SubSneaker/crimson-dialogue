"""The page's buttons: a handler written without brackets (@click="writeLine") is given the click event as its first
argument. A function whose first parameter is something else (a place in the dialogue, a record) then gets the event
instead and fails; "Write a line" did that from web tool 0.7.0 to 0.7.2. Handlers that take the event itself (e, ev,
event) or a value the component sends (@pick="pick") are fine."""
import os
import re
import unittest

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
DOM_EVENTS = {"click", "mousedown", "mouseup", "dblclick", "change", "input", "keydown", "keyup", "blur", "focus",
              "submit", "scroll", "wheel", "dragstart", "dragover", "drop", "dragend", "pointerdown", "pointerup"}
EVENT_PARAMS = {"e", "ev", "evt", "event", "$event"}


def _definition(lines, before, name):
    """The nearest definition of `name` above line `before` (the component the template belongs to): its first
    parameter, '' for none, or None when not found."""
    pat = re.compile(r"(?:async\s+)?function\s+" + re.escape(name) + r"\s*\(([^)]*)\)|"
                     r"const\s+" + re.escape(name) + r"\s*=\s*(?:async\s*)?(?:\(([^)]*)\)|([A-Za-z_$][\w$]*))\s*=>")
    for i in range(before - 1, -1, -1):
        m = pat.search(lines[i])
        if m:
            params = next((g for g in m.groups() if g is not None), "")
            return params.split(",")[0].strip().split("=")[0].strip()
    return None


class BareHandlers(unittest.TestCase):
    def test_bare_dom_handlers_take_the_event_or_nothing(self):
        bad = []
        for fn in sorted(os.listdir(WEB)):
            if not fn.endswith(".js") or fn.startswith("vendor"):
                continue
            with open(os.path.join(WEB, fn), encoding="utf-8") as f:
                lines = f.read().split("\n")
            for n, line in enumerate(lines, 1):
                for m in re.finditer(r'@([a-z]+)(?:\.[a-z.]+)?="([A-Za-z_$][\w$]*)"', line):
                    event, name = m.group(1), m.group(2)
                    if event not in DOM_EVENTS:
                        continue          # a component's own event: its value is meant for the handler
                    first = _definition(lines, n, name)
                    if first and first not in EVENT_PARAMS:
                        bad.append(f"{fn}:{n} @{event}=\"{name}\" but {name}({first}) does not take the event")
        self.assertEqual(bad, [], "write these with brackets, e.g. @click=\"writeLine()\":\n" + "\n".join(bad))


E2E = os.path.join(os.path.dirname(os.path.abspath(__file__)), "e2e")


class Templates(unittest.TestCase):
    """Every template of the page compiles, its expressions are JavaScript, every call passes what the called function
    needs (also ctx.pick(...) in the branch editor), bare handlers take the event, every name and component it uses
    exists: tests\\e2e\\static-templates.js, with Vue's own compiler (web tool 0.7.5; Settings was left empty from 0.7.0 to
    0.7.4 by one broken quote). Needs Node and the browser tests' tools (tests\\e2e: npm install); skipped without them."""

    def test_every_template(self):
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node or not os.path.isdir(os.path.join(E2E, "node_modules", "@vue", "compiler-dom")):
            self.skipTest("Node or the browser tests' tools (tests\\e2e, npm install) are not installed")
        r = subprocess.run([node, os.path.join(E2E, "static-templates.js")], capture_output=True, text=True,
                           encoding="utf-8", timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
