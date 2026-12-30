"""Native conformance only, not an installer or production grant store.

The synthetic manifest stands in for an already verified bundle. No real
plugin, signing key, games, credentials or provider network are accessed.
"""
import json
import os
import pathlib
import shutil
import selectors
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PLUGIN = '''
import json
import droidtop.host
import socket

def handle(text):
    args = json.loads(text)
    assert args["point"] == "library.updates" and args["op"] == "check"
    assert args["version"] == 1 and args["args"]["source"] == "fixture"
    response = droidtop.host.call("net", "request", {"method": "GET", "url": "https://fixture.invalid/releases", "as": "text"})
    denied = droidtop.host.call("data", "read", {"name": "secret"})
    assert denied["error"]["code"] == "PERMISSION_DENIED"
    try:
        socket.create_connection(("192.0.2.1", 80), timeout=0.1)
    except OSError:
        pass
    else:
        raise AssertionError("raw network was reachable")
    try:
        open("/private-fixture-secret")
    except OSError:
        pass
    else:
        raise AssertionError("host filesystem was reachable")
    if not response["ok"]:
        return json.dumps(response)
    return json.dumps({"ok": True, "data": {
        "answers": [{"id": item, "version": json.loads(response["data"]["body"])["version"]}
                    for item in args["args"]["ids"]]
    }})
'''
REQUEST = {"contract": 2, "callId": "fixture-check", "deadlineMs": 120000,
           "point": "library.updates", "version": 1, "op": "check",
           "caller": {"kind": "host"}, "surface": {"mode": "gaming", "place": "gamelist.options"},
           "args": {"source": "fixture", "ids": ["synthetic-42"]}}


@unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("bwrap"),
                     "native Linux bubblewrap is required")
class PythonAbiTests(unittest.TestCase):
    def run_fixture(self, grants, plugin_source=PLUGIN, request=REQUEST):
        if "provide:" + request["point"] not in grants:
            return {"ok": False, "error": {"code": "PERMISSION_DENIED"}}, []
        with tempfile.TemporaryDirectory() as folder:
            entry = pathlib.Path(folder) / "plugin.py"
            entry.write_text(plugin_source)
            command = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session",
                       "--ro-bind", "/usr", "/usr"]
            for lib in ("/lib", "/lib64"):
                if pathlib.Path(lib).exists():
                    command += ["--ro-bind", lib, lib]
            command += ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
                        "--ro-bind", str(ROOT / "python" / "worker.py"), "/worker.py",
                        "--ro-bind", str(entry), "/plugin.py", "--chdir", "/tmp",
                        "--", "/usr/bin/python3", "-I", "-S", "/worker.py", "/plugin.py"]
            process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, text=True)
            events = []
            try:
                def send(frame):
                    process.stdin.write(json.dumps(frame) + "\n")
                    process.stdin.flush()

                send({"type": "call", "request": request})
                # Fixture supplies only an exact synthetic metadata response.
                # All other calls are refused. Production policy belongs to
                # the existing Rainbow grant/permission broker.
                for _ in range(5):
                    with selectors.DefaultSelector() as selector:
                        selector.register(process.stdout, selectors.EVENT_READ)
                        self.assertTrue(selector.select(timeout=5), "fixture timed out")
                    frame = json.loads(process.stdout.readline())
                    if frame["type"] == "reply":
                        process.stdin.close()
                        self.assertEqual(process.wait(timeout=5), 0, process.stderr.read())
                        return frame["reply"], events
                    self.assertEqual(frame["type"], "host_call")
                    req = frame["request"]
                    events.append(req)
                    allowed = ("net.domains" in grants and req == {
                        "api": "net", "version": 1, "op": "request",
                        "args": {"method": "GET", "url": "https://fixture.invalid/releases", "as": "text"}})
                    reply = ({"ok": True, "data": {"status": 200, "url": "https://fixture.invalid/releases",
                                                   "headers": {}, "body": '{"version":"1.2.3"}',
                                                   "truncated": False}} if allowed else
                             {"ok": False, "error": {"code": "PERMISSION_DENIED",
                                                       "message": "fixture grant absent"}})
                    send({"type": "host_reply", "reply": reply})
                self.fail("fixture did not reply")
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
                for stream in (process.stdin, process.stdout, process.stderr):
                    stream.close()

    def test_exact_extension_and_broker(self):
        reply, events = self.run_fixture({"provide:library.updates", "net.domains"})
        self.assertEqual(reply, {"ok": True, "data": {"answers": [
            {"id": "synthetic-42", "version": "1.2.3"}]}})
        self.assertEqual([e["api"] for e in events], ["net", "data"])

    def test_declared_point_without_grant_is_never_invoked(self):
        self.assertEqual(self.run_fixture({"net.domains"}),
                         ({"ok": False, "error": {"code": "PERMISSION_DENIED"}}, []))

    def test_network_grant_absence_refuses_metadata(self):
        reply, events = self.run_fixture({"provide:library.updates"})
        self.assertEqual(reply["error"]["code"], "PERMISSION_DENIED")
        self.assertEqual([e["api"] for e in events], ["net", "data"])

    @unittest.skipUnless(os.environ.get("RAINBOW_ABI_TEMPLATE"),
                         "optional exact existing public template source")
    def test_existing_public_template(self):
        source = pathlib.Path(os.environ["RAINBOW_ABI_TEMPLATE"]).read_text()
        request = {**REQUEST, "point": "ui.facets", "op": "get",
                   "args": {"target": "settings.page"}}
        reply, events = self.run_fixture({"provide:ui.facets"}, source, request)
        self.assertTrue(reply["ok"])
        facets = reply["data"]["facets"]
        self.assertEqual([facet["id"] for facet in facets], ["enabled", "greeting", "now"])
        self.assertEqual(facets[2]["value"], "Hello!")
        self.assertEqual(events[0]["api"], "data")


if __name__ == "__main__":
    unittest.main()
