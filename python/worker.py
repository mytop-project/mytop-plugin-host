"""Internal CPython ABI adapter, to be launched by the contained native host.

This process is NOT the trust or sandbox boundary. The parent must verify the
bundle, select the granted extension, isolate the process, and broker every
host request. The process binds one plugin to this channel; identity must come
from the parent, never from the plugin's messages.
"""
import importlib.util
import json
import sys
import types

_protocol = sys.stdout
# Ordinary plugin logging must not be mistaken for an ABI frame.
sys.stdout = sys.stderr


def send(message):
    _protocol.write(json.dumps(message, separators=(",", ":")) + "\n")
    _protocol.flush()


def receive():
    line = sys.stdin.readline()
    if not line:
        raise EOFError("native host closed the channel")
    return json.loads(line)


def host_call(api, op, args=None, version=1):
    send({"type": "host_call", "request": {
        "api": api, "version": version, "op": op,
        "args": {} if args is None else args,
    }})
    frame = receive()
    if frame.get("type") != "host_reply":
        raise ValueError("expected a host reply")
    return frame["reply"]


def main(path):
    host = types.ModuleType("droidtop.host")
    host.call = host_call
    package = types.ModuleType("droidtop")
    package.__path__ = []
    package.host = host
    sys.modules["droidtop"] = package
    sys.modules["droidtop.host"] = host
    frame = receive()
    if frame.get("type") != "call":
        raise ValueError("expected an extension call")

    spec = importlib.util.spec_from_file_location("rainbow_plugin", path)
    if spec is None or spec.loader is None:
        raise ValueError("plugin entry point is unavailable")
    plugin = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = plugin
    spec.loader.exec_module(plugin)
    if hasattr(plugin, "on_load"):
        plugin.on_load()
    reply = json.loads(plugin.handle(json.dumps(frame["request"])))
    if not isinstance(reply, dict) or type(reply.get("ok")) is not bool:
        raise ValueError("invalid extension reply")
    send({"type": "reply", "reply": reply})


if __name__ == "__main__":
    main(sys.argv[1])
