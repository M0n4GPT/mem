"""A fresh process, project and vault per simulated machine. Only local Git."""
from http.server import HTTPServer
import json
import os
from pathlib import Path
import re
from threading import Thread

import pytest

import t9
from test_codex_local import Responses


def extract(text, author):
    record = text.split(f" | {author} | unverified | ", 1)[1].split("</mem-data>", 1)[0]
    body = record.split("## Completed\n", 1)[1].split("\n## Facts (auto)\n", 1)
    values = t9.values_from("## Completed\n" + body[0])
    facts = json.JSONDecoder().raw_decode(body[1])[0]
    return values[0], values[1], facts["HEAD"], values[3]


def app_reply(attachment):
    values = extract(attachment, "codex")
    suffix = re.search(r"/APP-[a-f0-9]{16}", attachment)[0]
    return t9.handoff((*values[:3], values[3] + suffix))


def respond(prompt):
    if "Current task" not in prompt:
        raise ValueError("No task")
    if "Copy these four lines" in prompt:
        fields = prompt.split("No commentary or code fences.\n")[1].splitlines()[:4]
    else:
        assert "Commit missing or shallow clone. Cannot compare" in prompt
        fields = extract(prompt, "chatgpt")
    return t9.handoff(fields)


def test_two_devices_markdown(tmp_path, monkeypatch):
    # Portable acceptance via the public file protocol. No sandbox bypass.
    relay = t9.Relay(tmp_path, Path("/bin/sh"))
    relay.setup()
    original = t9.Machine.mem
    sent = []

    def markdown(self, *args, task=None):
        if args[0] != "run":
            return original(self, *args, task=task)
        original(self, "sync")
        history = original(self, "export")
        sent.append(task)
        assert relay.challenge not in task and relay.b.head not in task
        result = respond(history + "\nCurrent task\n" + task)
        f = self.home / f"answer-{len(sent)}.md"
        f.write_text(result)
        return original(self, "import", f, "--author", "codex")

    monkeypatch.setattr(t9.Machine, "mem", markdown)
    attachment = relay.start()
    assert relay.b.head not in attachment
    reply = app_reply(attachment)
    for tampered in (reply.replace(relay.challenge, "other"),
                     reply.replace(relay.a.head, relay.b.head), reply + "\nextra", attachment):
        with pytest.raises(ValueError):
            relay.receive(tampered)
        assert not (relay.b.home / "reply.md").exists()
    relay.receive(reply)
    relay.finish()
    assert len(sent) == 2
    (relay.a.repo / "profile.md").write_text("changed")
    with pytest.raises(ValueError, match="working tree"):
        relay.audit()


def test_two_devices_real_codex(tmp_path):
    if not os.environ.get("MEM_TEST_CODEX"):
        pytest.skip("set MEM_TEST_CODEX to run real standalone CLI with a loopback service")
    relay = t9.Relay(tmp_path, Path(os.environ["MEM_TEST_CODEX"]))
    relay.setup()
    (relay.auth / "config.toml").write_text('cli_auth_credentials_store = "file"\n')
    relay.prelogin()
    with HTTPServer(("127.0.0.1", 0), Responses) as server:
        server.prompts = []

        def handler(data):
            messages = json.loads(data)
            prompt = next(block["text"] for m in messages if m.get("role") == "user"
                          for block in m["content"] if "Current task" in block.get("text", ""))
            return respond(prompt)

        server.respond = handler
        (relay.auth / "config.toml").write_text(f"""model="gpt-5.4"
model_provider="localtest"
[model_providers.localtest]
name="localtest"
base_url="http://127.0.0.1:{server.server_port}/v1"
wire_api="responses"
""")
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            relay.a.mem("doctor")
            attachment = relay.start()
            relay.receive(app_reply(attachment))
            relay.finish()
            assert len(server.prompts) == 2
            assert relay.challenge not in server.prompts[0] and relay.challenge in server.prompts[1]
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.parametrize("method", ["paste", "file"])
def test_read_reply(method, tmp_path, monkeypatch):
    values = ("done", "pending", "123", "next/APP-456")
    reply = t9.handoff(values)
    path = tmp_path / "from app.md"
    path.write_text(reply)
    lines = reply.splitlines() if method == "paste" else [str(path).replace(" ", "\\ ")]
    inputs = iter(["irrelevant", *lines])
    monkeypatch.setattr("builtins.input", lambda *args: next(inputs))
    assert t9.read_reply(values) == reply


def test_cancel_before_login(tmp_path, monkeypatch):
    report = tmp_path / "report"
    monkeypatch.setattr(t9.sys, "argv", ["t9.py", "--codex", "/usr/bin/false", "--report", str(report)])
    monkeypatch.setattr(t9.Machine, "mem", lambda *args: None)
    monkeypatch.setattr(t9.Relay, "prelogin", lambda self: None)
    monkeypatch.setattr(t9.Relay, "setup", lambda self: setattr(self, "auth", tmp_path))
    monkeypatch.setattr(t9.subprocess, "run", lambda *a, **kw: pytest.fail("unexpected login"))
    monkeypatch.setattr("builtins.input", lambda *_: "n")
    assert t9.main() == 2
    assert "cancelled" in report.read_text()
