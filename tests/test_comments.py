import json
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from claude_dock import DockConfig
from claude_dock import comments as cm
from claude_dock import httpserver as hs

ME = {"name": "pc1", "kind": "pc"}
OTHER = {"name": "phone1", "kind": "phone"}


def test_flow(tmp_path):
    path = tmp_path / ".claude-dock" / "comments.jsonl"
    s = cm.CommentStore(path)
    c = s.apply("add", ME, page="定義", key="t1.definition", text="ここが曖昧", quote="含まない", start=4)
    assert (tmp_path / ".claude-dock" / ".gitignore").read_text() == "*\n"  # 既定の置き場は Git に入れない
    assert c["state"] == "open" and c["quote"] == "含まない" and [x["id"] for x in s.pending()] == [c["id"]]
    s.apply("reply", cm.CLAUDE, id=c["id"], text="直しました")
    assert s.list()[0]["state"] == "review" and s.pending() == []  # Claude が応えたら確認待ち
    s.apply("reply", OTHER, id=c["id"], text="まだ違う")
    assert s.list()[0]["state"] == "open" and len(s.pending()) == 1  # 人が書き足したら回収待ちに戻る
    s.apply("state", ME, id=c["id"], state="done")
    assert s.pending() == [] and s.list(done=False) == [] and s.list("定義")[0]["state"] == "done"
    assert s.list("別のページ") == []


def test_edit_rules(tmp_path):
    s = cm.CommentStore(tmp_path / "c.jsonl")
    c = s.apply("add", ME, page="p", key="k", text="a")
    with pytest.raises(PermissionError):
        s.apply("edit", OTHER, id=c["id"], text="b")  # ほかの人のものは直せない
    s.apply("edit", ME, id=c["id"], text="b")
    s.apply("reply", OTHER, id=c["id"], text="r")
    s.apply("edit", OTHER, id=c["id"], text="r2", i=0)
    assert s.list()[0]["text"] == "b" and s.list()[0]["replies"][0]["text"] == "r2"
    with pytest.raises(ValueError):
        s.apply("add", ME, page="p", key="", text="x")
    with pytest.raises(ValueError):
        s.apply("state", ME, id=c["id"], state="nope")
    with pytest.raises(KeyError):
        s.apply("reply", ME, id="none", text="x")
    s.apply("delete", ME, id=c["id"])
    assert s.list() == []


def test_other_process_and_cli(tmp_path, capsys):
    path = tmp_path / "c.jsonl"
    a = cm.CommentStore(path)
    c = a.apply("add", ME, page="p", key="k", text="a")
    cm.main([str(path), "pending"])  # Claude が CLI から読む
    assert json.loads(capsys.readouterr().out)[0]["id"] == c["id"]
    cm.main([str(path), "reply", c["id"], "応えた"])  # 別のプロセスが書いたものとして
    capsys.readouterr()
    assert a.list()[0]["replies"][0]["by"] == cm.CLAUDE and a.list()[0]["state"] == "review"  # 読み直して拾う
    path.write_text(path.read_text() + "broken line\n")
    a.apply("state", ME, id=c["id"], state="done")
    assert a.list()[0]["state"] == "done"  # 壊れた行は飛ばす


def test_config_note(tmp_path):
    assert DockConfig(cwd=tmp_path).comments_path is None
    c = DockConfig(cwd=tmp_path, comments=True)
    assert c.comments_path == tmp_path / ".claude-dock" / "comments.jsonl"
    assert "コメントを回収して" in c.system_append() and str(c.comments_path) in c.system_append()
    assert "コメントを回収して" not in DockConfig(cwd=tmp_path).system_append()
    assert DockConfig(cwd=tmp_path, comments=tmp_path / "x.jsonl").comments_path == tmp_path / "x.jsonl"


@pytest.fixture
def server(tmp_path):
    config = DockConfig(cwd=tmp_path, comments=True)
    off = DockConfig(cwd=tmp_path)
    flags = {"chat": True, "comment": True}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if not hs.handle_get(self, off if self.headers.get("X-Off") else config,
                                 allow=lambda h: flags["chat"], allow_comment=lambda h: flags["comment"], who=lambda h: ME):
                self.send_error(404, "app")

        def do_POST(self):
            if not hs.handle_post(self, config, allow=lambda h: flags["chat"], allow_comment=lambda h: flags["comment"], who=lambda h: ME):
                self.send_error(404, "app")

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}", flags, config
    srv.shutdown()


def call(url, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, None


def test_http(server):
    base, flags, _ = server
    req = urllib.request.urlopen(base + "/claude-dock/comments.js", timeout=5)
    assert req.status == 200 and b"claude-comments" in req.read()
    st, d = call(base + "/api/comments?page=p")
    assert st == 200 and d["items"] == [] and d["me"] == ME
    st, d = call(base + "/api/comments", {"op": "add", "page": "p", "key": "k", "text": "hi"})
    assert st == 200 and d["comment"]["by"] == ME
    cid = d["comment"]["id"]
    st, d = call(base + "/api/comments?page=p")
    rev = d["rev"]
    assert [x["id"] for x in d["items"]] == [cid] and d["pending"] == 1
    assert call(base + f"/api/comments?page=p&rev={rev}")[1] == {"rev": rev, "same": True}
    st, d = call(base + "/api/comments", {"op": "reply", "id": cid, "text": "ok", "as": "claude"})
    assert d["comment"]["replies"][0]["by"] == cm.CLAUDE
    assert call(base + "/api/comments", {"op": "nope", "id": cid})[0] == 400
    assert call(base + "/api/comments", {"op": "reply", "id": "zzz", "text": "x"})[0] == 404
    assert call(base + "/api/comments", {"op": "add", "key": "k", "text": "x"}, {"Origin": "https://evil.example"})[0] == 403
    # 外から招いた人：コメントは書けるが Claude としては書けない
    flags["chat"] = False
    st, d = call(base + "/api/comments", {"op": "reply", "id": cid, "text": "guest", "as": "claude"})
    assert st == 200 and d["comment"]["replies"][-1]["by"] == ME
    flags["comment"] = False
    assert call(base + "/api/comments?page=p")[0] == 403
    assert call(base + "/api/comments", {"op": "add", "key": "k", "text": "x"})[0] == 403
    # コメントを使わないアプリでは，道はアプリへ
    assert call(base + "/api/comments", headers={"X-Off": "1"})[0] == 404
