import base64
import json
import os

import pytest

from claude_dock import directory, peers


@pytest.fixture(autouse=True)
def dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(peers, "APPS", tmp_path / "apps")
    monkeypatch.setenv("CLAUDE_DOCK_REMOTES", "")
    monkeypatch.setenv("CLAUDE_DOCK_RELAYS", str(tmp_path / "no.json"))
    monkeypatch.setenv("CLAUDE_DOCK_DIRECTORY", str(tmp_path / "directory.json"))
    for n in ("執筆アプリ", "GEB", "新入り"):
        peers.register(n, "http://127.0.0.1:1", "/x")


def write(tmp_path, apps):
    f = tmp_path / "t"
    f.write_text(json.dumps({"apps": apps}))
    os.replace(f, tmp_path / "directory.json")


def test_without_directory():
    assert set(peers.apps()) == {"執筆アプリ", "GEB", "新入り"}
    assert peers.find("GEB")["id"] == "GEB" and directory.aliases("GEB") == []


def test_call_and_allow(tmp_path):
    write(tmp_path, {"執筆アプリ": {"call": "論文執筆", "old": ["執筆"], "allow": True}, "GEB": {"call": "書籍勉強", "allow": False}})
    assert set(peers.apps()) == {"論文執筆"}  # 許していないもの・名簿に無いものは呼べない
    for n in ("論文執筆", "執筆アプリ", "執筆"):
        a = peers.find(n)
        assert (a["id"], a["name"]) == ("執筆アプリ", "論文執筆")
    assert peers.find("書籍勉強") is None and peers.find("新入り") is None
    assert peers.find("書籍勉強", anyone=True)["id"] == "GEB"  # 頼まれたことの結果は返せる
    assert directory.call("執筆") == "論文執筆" and directory.call("知らない") == "知らない"
    assert "「論文執筆」" in peers.note("執筆アプリ")
    write(tmp_path, {"執筆アプリ": {"call": "書く", "allow": True}})  # 起動し直さなくても変わる
    assert set(peers.apps()) == {"書く"}


def test_icon(tmp_path):
    assert directory.icon_url("GEB") == ""
    (tmp_path / "icons.json").write_text(json.dumps({"GEB": "data:image/png;base64," + base64.b64encode(b"x").decode(), "悪": "data:text/html;base64,eA=="}))
    assert directory.icon_url("GEB").startswith("/claude-dock/api/icon?id=GEB&v=")
    assert directory.icon_data("GEB") == ("image/png", b"x") and directory.icon_data("悪") is None
