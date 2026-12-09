import json
import os

from claude_dock import peers


def test_newer_dock_from_other_app_and_upstream(tmp_path, monkeypatch):
    monkeypatch.setattr(peers, "APPS", tmp_path)
    monkeypatch.setattr(peers, "dock_version", lambda: {"rev": "a" * 40, "time": 100, "subject": "古い"})
    up = {"v": None}
    monkeypatch.setattr(peers, "upstream_version", lambda: up["v"])
    me = {"name": "私", "pid": os.getpid(), "dock": {"rev": "a" * 40, "time": 100, "subject": "古い"}}
    other = {"name": "相手", "pid": os.getpid(), "dock": {"rev": "b" * 40, "time": 200, "subject": "#15 自動で再開", "main": True}}
    wip = {"name": "作業中", "pid": os.getpid(), "dock": {"rev": "d" * 40, "time": 900, "subject": "ブランチの途中", "main": False}}
    (tmp_path / "wip.json").write_text(json.dumps(wip))  # main に入っていない版は知らせない
    (tmp_path / "me.json").write_text(json.dumps(me))
    assert peers.newer_dock("私") is None
    (tmp_path / "other.json").write_text(json.dumps(other))
    u = peers.newer_dock("私")
    assert u["rev"] == "b" * 40 and "相手" in u["where"]
    up["v"] = {"rev": "c" * 40, "time": 300, "subject": "#16"}
    assert peers.newer_dock("私")["where"] == "GitHub の main"
    up["v"] = {"rev": "a" * 40, "time": 100, "subject": "古い"}  # 自分と同じ版は知らせない
    assert peers.newer_dock("私")["rev"] == "b" * 40


def test_dock_version_reads_git():
    v = peers.dock_version()
    assert v is None or (len(v["rev"]) == 40 and v["time"] > 0)
