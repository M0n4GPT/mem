"""Optional real Codex binary + synthetic Responses endpoint, no API credentials."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
from threading import Thread

import pytest
from typer.testing import CliRunner

from mem import config, gitsync
from mem.cli import app
from test_run import REPLY, batch


class Responses(BaseHTTPRequestHandler):
    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        prompt = json.dumps(data["input"], ensure_ascii=False)
        self.server.prompts.append(prompt)
        if getattr(self.server, "reject", False):
            self.send_response(403)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"error":{"message":"forbidden private-test-detail"}}')
            return
        reply = self.server.respond(prompt) if hasattr(self.server, "respond") else REPLY
        item = dict(id="msg_1", type="message", role="assistant",
                    content=[dict(type="output_text", text=reply)])
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for event in [
            dict(type="response.created", response=dict(id="resp_1")),
            dict(type="response.output_item.added", output_index=0, item=dict(item, content=[])),
            dict(type="response.output_item.done", output_index=0, item=item),
            dict(type="response.completed", response=dict(id="resp_1", status="completed", output=[item]))
        ]:
            self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())


def test_real_cli_loopback(setup):
    if not os.getenv("MEM_TEST_CODEX"):
        pytest.skip("supply an absolute standalone CLI path in MEM_TEST_CODEX")
    exe = Path(os.environ["MEM_TEST_CODEX"]).resolve(strict=True)
    gitsync.sync(True)
    with config.config_file().open("a") as f:
        f.write(f'[codex]\nexecutable = {json.dumps(str(exe))}\n')
    auth = config.directory(config.config_file().parent / "codex-home")
    with HTTPServer(("127.0.0.1", 0), Responses) as server:
        server.prompts = []
        (auth / "config.toml").write_text(f"""model="gpt-5.4"
model_provider="localtest"
[model_providers.localtest]
name="localtest"
base_url="http://127.0.0.1:{server.server_port}/v1"
wire_api="responses"
""")
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for task in ("FIRST", "SECOND"):
                r = batch(CliRunner(), task)
                assert r.exit_code == 0 and "inbox/" in r.output, r.output
                assert task in server.prompts[-1]
            assert "test-785" not in server.prompts[0]
            assert "test-785" in server.prompts[-1] and "Facts (auto)" in server.prompts[-1]
            server.reject = True
            r = batch(CliRunner(), "denied")
            assert r.exit_code and "CX-FORBIDDEN" in r.output, r.output
            assert "private-test-detail" not in r.output
            assert len(list((setup[0] / "inbox").glob("*.md"))) == 2
        finally:
            server.shutdown()
            thread.join()
