import json
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from claude_dock import DockConfig, session
from claude_dock import httpserver as hs


def test_saved_session(tmp_path):
    saved = tmp_path / "x" / "sessions.json"
    assert session.saved_session(saved, tmp_path) is None
    session.remember_session(saved, tmp_path, "abc")
    assert session.saved_session(saved, tmp_path) == "abc"
    session.remember_session(saved, tmp_path / "other", "def")  # 作業場所ごとに覚える
    assert session.saved_session(saved, tmp_path) == "abc"


def test_live_sessions(tmp_path, monkeypatch):
    import os

    monkeypatch.setattr(session.Path, "home", lambda: tmp_path)
    d = tmp_path / ".claude" / "sessions"
    d.mkdir(parents=True)
    (d / "1.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": "live"}))
    (d / "2.json").write_text(json.dumps({"pid": 2**22 + 12345, "sessionId": "dead"}))
    (d / "3.json").write_text("broken")
    assert session.live_sessions() == {"live"}


def test_system_append():
    c = DockConfig(cwd="/x", app_name="テストのアプリ", app_note="\n固有の説明", pre_allowed=("Read",))
    s = c.system_append()
    assert "テストのアプリ" in s and "<app-context>" in s and "Read" in s and s.endswith("固有の説明")


def test_is_local_or_tailscale():
    f = hs.is_local_or_tailscale
    assert f("127.0.0.1") and f("::1") and f("100.101.102.103") and f("::ffff:100.64.0.1")
    assert not f("192.168.1.20") and not f("8.8.8.8") and not f("nope")


class FakeChat:
    def __init__(self):
        self.got = []

    def submit(self, data):
        self.got.append(data)

    def sessions(self):
        return [{"id": "s1", "title": "t", "t": 0}]

    def history(self, sid):
        return [{"kind": "user", "blocks": [{"type": "text", "text": sid}]}]


@pytest.fixture
def server(monkeypatch):
    fake = FakeChat()
    monkeypatch.setattr(hs, "get_chat", lambda config: fake)
    config = DockConfig(cwd="/x")
    allowed = {"ok": True}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if not hs.handle_get(self, config, allow=lambda h: allowed["ok"]):
                self.send_error(404, "app")

        def do_POST(self):
            if not hs.handle_post(self, config, allow=lambda h: allowed["ok"]):
                self.send_error(404, "app")

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    yield base, fake, allowed
    srv.shutdown()


def call(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""


def test_routes(server):
    base, _, allowed = server
    assert call(base + "/claude-dock/dock.js")[0] == 200
    assert call(base + "/claude-dock/nope.js")[0] == 404
    assert call(base + "/other")[0] == 404  # アプリの道はアプリへ
    st, body = call(base + "/api/chat/sessions")
    assert st == 200 and json.loads(body)[0]["id"] == "s1"
    assert call(base + "/api/chat/history?id=bad!")[0] == 400
    assert json.loads(call(base + "/api/chat/history?id=abcdef12")[1])[0]["blocks"][0]["text"] == "abcdef12"
    allowed["ok"] = False
    assert call(base + "/api/chat/sessions")[0] == 403
    assert call(base + "/api/chat", b"{}", {"Content-Type": "application/json"})[0] == 403
    assert call(base + "/claude-dock/dock.js")[0] == 200  # 部品の JS は誰にでも出す（中身は秘密ではない）


def test_post_origin(server):
    base, fake, _ = server
    host = base.removeprefix("http://")
    js = {"Content-Type": "application/json"}
    assert call(base + "/api/chat", b'{"kind":"new"}', js)[0] == 200
    assert call(base + "/api/chat", b'{"kind":"new"}', {**js, "Origin": f"http://{host}"})[0] == 200
    assert call(base + "/api/chat", b'{"kind":"x"}', {**js, "Origin": "https://evil.example"})[0] == 403
    assert call(base + "/api/chat", b'{"kind":"x"}', {"Content-Type": "text/plain"})[0] == 415  # フォームからの送信
    assert call(base + "/api/chat", b"[1]", js)[0] == 400
    assert fake.got == [{"kind": "new"}, {"kind": "new"}]


def _info(sid, tag=None, first=""):
    from claude_agent_sdk import SDKSessionInfo

    return SDKSessionInfo(session_id=sid, summary="s", last_modified=1000, file_size=1, custom_title=None,
                          first_prompt=first, git_branch=None, cwd="/x", tag=tag, created_at=None)


def test_is_app_session():
    assert session.is_app_session(_info("a", tag=session.APP_TAG))
    assert session.is_app_session(_info("b", first="<app-context>開いているページ: 図</app-context>  こんにちは"))
    assert session.is_app_session(_info("c"), {"c"})  # 前に覚えた最後の会話（印を付ける前に写したもの）
    assert not session.is_app_session(_info("d", first="ターミナルで始めた会話"))


def test_sessions_marks_app(tmp_path, monkeypatch):
    import claude_agent_sdk

    infos = [_info("app1", tag=session.APP_TAG), _info("term1", first="ターミナル"), _info("last")]
    monkeypatch.setattr(claude_agent_sdk, "list_sessions", lambda directory, limit: infos)
    saved = tmp_path / "s.json"
    session.remember_session(saved, tmp_path, "last")
    monkeypatch.setattr(session, "live_sessions", lambda: {"last"})  # 起動時に前の会話を開きにいかない
    chat = session.Chat(DockConfig(cwd=tmp_path, saved=saved))
    assert {x["id"]: x["app"] for x in chat.sessions()} == {"app1": True, "term1": False, "last": True}


def test_images_filter():
    """画面から届いた画像は，種類・大きさ・枚数を確かめて，合わないものを捨てる（2026-12-24）．"""
    from claude_dock.session import IMAGE_BYTES, IMAGE_MAX, _images

    ok = {"media_type": "image/png", "data": "iVBORw0KGgo=", "thumb": "data:image/jpeg;base64,AAAA"}
    assert _images([ok]) == [ok]
    assert _images([{**ok, "media_type": "image/svg+xml"}]) == []  # 種類が違う
    assert _images([{**ok, "data": ""}]) == []
    assert _images([{**ok, "data": "A" * (IMAGE_BYTES + 1)}]) == []  # 大きすぎる
    assert _images([{**ok, "thumb": 3}])[0]["thumb"] == ""
    assert len(_images([ok] * (IMAGE_MAX + 3))) == IMAGE_MAX
    assert _images("x") == [] and _images(None) == []
