import asyncio
import json
import os
import sys
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from claude_dock import DockConfig, peers, session
from claude_dock import httpserver as hs


@pytest.fixture(autouse=True)
def apps_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(peers, "APPS", tmp_path / "apps")
    monkeypatch.setattr(session, "live_sessions", lambda: set())
    monkeypatch.setenv("CLAUDE_DOCK_REMOTES", "")  # この PC の設定（ほかの PC・中継）を混ぜない
    monkeypatch.setenv("CLAUDE_DOCK_RELAYS", str(tmp_path / "no-relays.json"))
    monkeypatch.setenv("CLAUDE_DOCK_DIRECTORY", str(tmp_path / "directory.json"))


def test_registry(tmp_path):
    tok = peers.register("論文", "http://127.0.0.1:8800/", "/x")
    f = tmp_path / "apps" / "論文.json"
    if sys.platform != "win32":  # Windows の chmod は読み取り専用かどうかしか変えない（本人だけ読めるのはユーザーフォルダの ACL による）
        assert oct(f.stat().st_mode & 0o777) == "0o600" and oct((tmp_path / "apps").stat().st_mode & 0o777) == "0o700"
    a = peers.apps()["論文"]
    assert a["url"] == "http://127.0.0.1:8800" and a["token"] == tok and a["pid"] == os.getpid()
    (tmp_path / "apps" / "dead.json").write_text(json.dumps({"name": "dead", "url": "u", "token": "t", "pid": 2**22 + 7, "cwd": "/"}))
    assert set(peers.apps()) == {"論文"}  # 止まったアプリは出さない
    peers.unregister("論文", "違う合言葉")
    assert "論文" in peers.apps()
    peers.unregister("論文", tok)
    assert peers.apps() == {}


def test_parse():
    t = peers.request_text("論文", "ab12", "図 2 を直して", 1)
    assert peers.parse(t) == (peers.TAG_IN, {"from": "論文", "id": "ab12", "depth": "1"}, "図 2 を直して")
    assert peers.parse(peers.result_text("テーマ分析", "ab12", "直した\n2 行目"))[2] == "直した\n2 行目"
    assert peers.parse("ふつうの発言") is None


class FakeChat:
    peer_token = "secret"

    def __init__(self):
        self.got = []

    def register_peer(self, port):
        pass

    def peer_request(self, data):
        self.got.append(("req", data))

    def peer_result(self, data):
        self.got.append(("res", data))


def test_peer_endpoint(monkeypatch):
    fake = FakeChat()
    monkeypatch.setattr(hs, "get_chat", lambda config: fake)
    config = DockConfig(cwd="/x", peer_name="テーマ分析")

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            if not hs.handle_post(self, config):
                self.send_error(404)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"

    def call(path, token):
        req = urllib.request.Request(base + path, data=b'{"from": "a", "id": "1", "text": "x"}',
                                     headers={"Content-Type": "application/json", **({"X-Dock-Token": token} if token else {})})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    try:
        assert call("/claude-dock/api/peer", None) == 403
        assert call("/claude-dock/api/peer", "wrong") == 403
        assert call("/claude-dock/api/peer", "secret") == 200
        assert call("/claude-dock/api/peer-result", "secret") == 200
        assert [k for k, _ in fake.got] == ["req", "res"]
    finally:
        srv.shutdown()


def _chat(tmp_path, name):
    return session.Chat(DockConfig(cwd=tmp_path / name, peer_name=name, saved=tmp_path / "s.json"))


def _run(chat, coro):
    return asyncio.run_coroutine_threadsafe(coro, chat.loop).result(10)


def test_ask_and_answer(tmp_path, monkeypatch):
    a = _chat(tmp_path, "論文")
    peers.register("テーマ分析", "http://127.0.0.1:1", "/t")
    sent = []

    def fake_post(app, path, body, timeout=10):  # 相手は受け取ったらすぐ答える
        sent.append((app["name"], path, body))
        threading.Timer(0.1, a.peer_result, args=({"from": "テーマ分析", "id": body["id"], "text": "図 2 を直した"},)).start()
        return {"ok": True}

    monkeypatch.setattr(peers, "post", fake_post)
    ans = _run(a, a._ask("テーマ分析", "図 2 の色を論文に合わせて"))
    assert ans.endswith("図 2 を直した") and sent[0][1] == "/claude-dock/api/peer" and sent[0][2]["depth"] == 1
    kinds = [it["kind"] for _, it, _ in a.items]
    assert "peer_out" in kinds and "peer_back" in kinds
    assert "動いていない" in _run(a, a._ask("ないアプリ", "x"))
    assert "動いていない" in _run(a, a._ask("論文", "自分には頼めない"))


def test_serve_request(tmp_path, monkeypatch):
    b = _chat(tmp_path, "テーマ分析")
    peers.register("論文", "http://127.0.0.1:1", "/p")
    sent, replies = [], []

    shown = []

    async def fake_send(text, show=None):
        sent.append(text)
        shown.append(show)
        b.busy = True
        return True

    monkeypatch.setattr(b, "_send", fake_send)
    monkeypatch.setattr(peers, "post", lambda app, path, body, timeout=10: replies.append((app["name"], path, body)) or {})
    _run(b, b._peer_request({"from": "論文", "id": "r1", "text": "図 2 を直して", "depth": 1}))
    _run(b, b._peer_request({"from": "論文", "id": "r2", "text": "次の頼み", "depth": 1}))
    assert len(sent) == 1 and peers.parse(sent[0])[1]["id"] == "r1"  # 二つ目は会話が空くまで待つ
    assert shown[0]["kind"] == "peer_in" and shown[0]["text"] == "図 2 を直して"  # 欄には会話につないだ後に出す
    assert any("依頼が届きました" in (it.get("text") or "") for _, it, _ in b.items)
    b.turn_text = "直した"
    b.busy = False
    _run(b, b._turn_done(False))
    assert replies[0][1:] == ("/claude-dock/api/peer-result", {"from": "テーマ分析", "id": "r1", "text": "直した"})
    assert len(sent) == 2 and b.serving["id"] == "r2"
    # 往復の上限と，待ち合い
    _run(b, b._peer_request({"from": "論文", "id": "r3", "text": "x", "depth": peers.MAX_DEPTH + 1}))
    assert "受け付けなかった" in replies[-1][2]["text"]
    b.waiting_on["w"] = "論文"
    _run(b, b._peer_request({"from": "論文", "id": "r4", "text": "x", "depth": 1}))
    assert "待っている最中" in replies[-1][2]["text"]


def test_depth_limit(tmp_path, monkeypatch):
    a = _chat(tmp_path, "論文")
    peers.register("テーマ分析", "http://127.0.0.1:1", "/t")
    a.serving = {"from": "x", "id": "1", "depth": peers.MAX_DEPTH}
    assert "段を超える" in _run(a, a._ask("テーマ分析", "さらに頼む"))


def test_history_items(tmp_path):
    c = _chat(tmp_path, "論文")

    class M:
        def __init__(self, role, content):
            self.message, self.type = {"role": role, "content": content}, role

    got = c._history_items(M("user", peers.request_text("テーマ分析", "i1", "頼み", 1)))
    assert got == [{"kind": "peer_in", "from": "テーマ分析", "id": "i1", "text": "頼み", "user": False}]
    out = c._history_items(M("assistant", [{"type": "tool_use", "name": "mcp__apps__ask_app", "input": {"app": "テーマ分析", "text": "直して"}}]))
    assert out[-1] == {"kind": "peer_out", "to": "テーマ分析", "text": "直して"}


class Msg:
    def __init__(self, role, content):
        self.message, self.type = {"role": role, "content": content}, role


def test_mention(tmp_path, monkeypatch):
    a = _chat(tmp_path, "テーマ分析")
    peers.register("論文", "http://127.0.0.1:1", "/p")
    sent = []

    def fake_post(app, path, body, timeout=10):
        sent.append(body)
        threading.Timer(0.05, a.peer_result, args=({"from": "論文", "id": body["id"], "text": "図 2 を差し替えました"},)).start()
        return {}

    monkeypatch.setattr(peers, "post", fake_post)
    sends = []

    async def fake_send(text, show=None):
        sends.append(text)
        return True

    monkeypatch.setattr(a, "_send", fake_send)
    _run(a, a._handle({"kind": "mention", "app": "論文", "text": "図 2 を差し替えて"}))
    import time

    time.sleep(0.3)
    assert sent[0]["user"] is True and sent[0]["depth"] == 1
    kinds = [(it["kind"], it.get("mention")) for _, it, _ in a.items]
    assert ("mention_out", None) in kinds and ("peer_back", True) in kinds
    assert sends == []  # 返事はこのアプリの Claude には渡さない
    _run(a, a._handle({"kind": "mention", "app": "ないアプリ", "text": "x"}))
    assert a.items[-1][1]["kind"] == "error"
    assert a.peer_apps() == [{"name": "論文", "icon": "", "color": "", "img": "", "old": []}]
    t = peers.request_text("テーマ分析", "m1", "こんにちは", 1, user=True)
    assert peers.parse(t)[1]["user"] == "1" and "利用者" in t


def test_peer_log(tmp_path, monkeypatch):
    import claude_agent_sdk

    b = _chat(tmp_path, "論文")
    b.session_id = "s1"
    msgs = [Msg("user", "前の利用者の発言"), Msg("assistant", [{"type": "text", "text": "前の返事"}]),
            Msg("user", peers.request_text("テーマ分析", "r9", "図 2 を直して", 1)),
            Msg("assistant", [{"type": "tool_use", "name": "Edit", "input": {}}]),
            Msg("assistant", [{"type": "text", "text": "直しました"}]),
            Msg("user", "次の利用者の発言"), Msg("assistant", [{"type": "text", "text": "別の話"}])]
    monkeypatch.setattr(claude_agent_sdk, "get_session_messages", lambda sid, directory: msgs)
    log = b.peer_log("r9")
    assert [x["kind"] for x in log] == ["assistant", "assistant"] and log[-1]["blocks"][0]["text"] == "直しました"
    assert b.peer_log("ない") == []


def test_history_ask_result(tmp_path):
    c = _chat(tmp_path, "論文")
    a = c._history_items(Msg("assistant", [{"type": "tool_use", "id": "tu1", "name": "mcp__apps__ask_app",
                                             "input": {"app": "テーマ分析", "text": "図を直して"}}]))
    assert a[-1]["kind"] == "peer_out"
    r = c._history_items(Msg("user", [{"type": "tool_result", "tool_use_id": "tu1",
                                        "content": [{"type": "text", "text": "「テーマ分析」の答え：\n直しました"}]}]))
    assert r[-1] == {"kind": "peer_back", "from": "テーマ分析", "id": "", "text": "直しました"}
    assert c._history_items(Msg("user", [{"type": "tool_result", "tool_use_id": "other", "content": "x"}]))[-1]["kind"] == "tool_results"


def test_reregister(tmp_path, monkeypatch):
    import time

    a = _chat(tmp_path, "論文")
    a.register_peer(8800)
    tok = a.peer_token
    assert peers.apps()["論文"]["token"] == tok
    # 同じ名前のもう一つが上書きして止まった（pid が無い）
    (tmp_path / "apps" / "論文.json").write_text(json.dumps({"name": "論文", "url": "http://127.0.0.1:8801", "token": "x", "pid": 2**22 + 9, "cwd": "/"}))
    assert "論文" not in peers.apps()
    a._peer_checked = time.monotonic() - 10
    a.register_peer(8800)
    e = peers.apps()["論文"]
    assert e["token"] == tok and e["url"] == "http://127.0.0.1:8800"  # 同じ合言葉で載り直した
    # 動いている別のものが持っているときは取り合わない
    (tmp_path / "apps" / "論文.json").write_text(json.dumps({"name": "論文", "url": "http://127.0.0.1:8802", "token": "y", "pid": os.getpid(), "cwd": "/"}))
    a._peer_checked = time.monotonic() - 10
    a.register_peer(8800)
    assert peers.apps()["論文"]["token"] == "y"
    # 消えていたら載り直す
    (tmp_path / "apps" / "論文.json").unlink()
    a._peer_checked = time.monotonic() - 10
    a.register_peer(8800)
    assert peers.apps()["論文"]["token"] == tok


def test_remote_apps(tmp_path, monkeypatch):
    """ほかの PC の入口に一覧を聞き，「名前@ホスト」として混ぜる．受け口は同じ Tailscale の利用者だけに答える．"""
    peers.register("テーマ分析", "http://127.0.0.1:8765", "/t")
    config = DockConfig(cwd="/x", peer_name="テーマ分析")
    monkeypatch.setattr(hs, "get_chat", lambda config: FakeChat())
    allowed = {"v": True}
    monkeypatch.setattr(hs, "_peer_host_ok", lambda h: allowed["v"])

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if not hs.handle_get(self, config):
                self.send_error(404)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        monkeypatch.setenv("CLAUDE_DOCK_REMOTES", f"http://localhost:{srv.server_port}")
        monkeypatch.setitem(peers._remote, "t", -1e9)
        got = peers.apps()
        assert got["テーマ分析@localhost"]["url"] == "http://localhost:8765" and got["テーマ分析@localhost"]["remote"] == "localhost"
        assert "テーマ分析" in got  # この PC の分はそのままの名前
        allowed["v"] = False
        monkeypatch.setitem(peers._remote, "t", -1e9)
        assert set(peers.apps()) == {"テーマ分析"}  # 断られたら混ぜない
        monkeypatch.setenv("CLAUDE_DOCK_REMOTES", "")
        assert peers.remote_apps() == {}
    finally:
        srv.shutdown()


def test_remote_request_gets_back(tmp_path, monkeypatch):
    """ほかの PC からの頼みは送り手を「名前@ホスト」にし，結果は添えられた返し先に返す．"""
    class Fake:
        client_address = ("100.100.1.2", 5000)

    monkeypatch.setattr(hs, "default_who", lambda host: {"name": "other-pc", "kind": "pc"})
    d = hs._peer_from_remote(Fake(), {"from": "論文", "id": "r1", "text": "x", "back_port": 8800, "back_token": "tk"}, hs.PEER)
    assert d["from"] == "論文@other-pc" and d["back"] == {"name": "論文@other-pc", "url": "http://100.100.1.2:8800", "token": "tk"}
    assert "back_port" not in d

    class Local:
        client_address = ("127.0.0.1", 5000)

    assert hs._peer_from_remote(Local(), {"from": "論文", "back_port": 1}, hs.PEER)["from"] == "論文"

    b = _chat(tmp_path, "テーマ分析")
    replies = []
    monkeypatch.setattr(peers, "post", lambda app, path, body, timeout=10: replies.append((app["url"], path, body)) or {})
    b.back["r1"] = d["back"]
    _run(b, b._reply("論文@other-pc", "r1", "直した"))
    assert replies == [("http://100.100.1.2:8800", "/claude-dock/api/peer-result", {"from": "テーマ分析", "id": "r1", "text": "直した"})]
    b.peer_url, b.peer_token = "http://127.0.0.1:8765", "me"
    assert b._back_info() == {"back_port": 8765, "back_token": "me"}


def test_relay(tmp_path, monkeypatch):
    got = tmp_path / "got.json"
    script = tmp_path / "relay.py"
    script.write_text(f"import sys, pathlib\npathlib.Path({str(got)!r}).write_text(sys.stdin.read())\nprint('受付 #7')\n")
    conf = tmp_path / "relays.json"
    conf.write_text(json.dumps({"relays": [{"name": "秘書", "command": [sys.executable, str(script)], "note": "外の秘書"},
                                           {"name": "壊れ", "command": "文字列は不可"}]}))
    monkeypatch.setenv("CLAUDE_DOCK_RELAYS", str(conf))
    assert set(peers.apps()) == {"秘書"} and peers.apps()["秘書"]["cwd"] == "外の秘書"
    a = _chat(tmp_path, "テーマ分析")
    out = _run(a, a._ask("秘書", "表を直して"))
    assert "受付 #7" in out and "待たない" in out
    body = json.loads(got.read_text())
    assert body["from"] == "テーマ分析" and body["text"] == "表を直して" and body["id"]
    assert ("peer_out", "秘書") in [(it["kind"], it.get("to")) for _, it, _ in a.items]
    sends = []

    async def fake_send(text, show=None):
        sends.append((text, show))
        return True

    monkeypatch.setattr(a, "_send", fake_send)
    _run(a, a._handle({"kind": "mention", "app": "秘書", "text": "@秘書 予定を調べて"}))  # @ の頼みは，この欄の Claude が文脈を添えて渡す
    assert len(sends) == 1 and "ask_app" in sends[0][0] and sends[0][1]["blocks"][0]["text"] == "@秘書 予定を調べて"
    script.write_text("import sys\nsys.exit('gh が無い')\n")
    assert "渡せなかった" in _run(a, a._ask("秘書", "x"))
