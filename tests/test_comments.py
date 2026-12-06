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
    st, d = call(base + "/claude-dock/api/comments?page=p")
    assert st == 200 and d["items"] == [] and d["me"] == ME
    st, d = call(base + "/claude-dock/api/comments", {"op": "add", "page": "p", "key": "k", "text": "hi"})
    assert st == 200 and d["comment"]["by"] == ME
    cid = d["comment"]["id"]
    st, d = call(base + "/claude-dock/api/comments?page=p")
    rev = d["rev"]
    assert [x["id"] for x in d["items"]] == [cid] and d["pending"] == 1
    assert call(base + f"/claude-dock/api/comments?page=p&rev={rev}")[1] == {"rev": rev, "same": True}
    st, d = call(base + "/claude-dock/api/comments", {"op": "reply", "id": cid, "text": "ok", "as": "claude"})
    assert d["comment"]["replies"][0]["by"] == cm.CLAUDE
    assert call(base + "/claude-dock/api/comments", {"op": "nope", "id": cid})[0] == 400
    assert call(base + "/claude-dock/api/comments", {"op": "reply", "id": "zzz", "text": "x"})[0] == 404
    assert call(base + "/claude-dock/api/comments", {"op": "add", "key": "k", "text": "x"}, {"Origin": "https://evil.example"})[0] == 403
    # 外から招いた人：コメントは書けるが Claude としては書けない
    flags["chat"] = False
    st, d = call(base + "/claude-dock/api/comments", {"op": "reply", "id": cid, "text": "guest", "as": "claude"})
    assert st == 200 and d["comment"]["replies"][-1]["by"] == ME
    flags["comment"] = False
    assert call(base + "/claude-dock/api/comments?page=p")[0] == 403
    assert call(base + "/claude-dock/api/comments", {"op": "add", "key": "k", "text": "x"})[0] == 403
    # コメントを使わないアプリでは，道はアプリへ
    assert call(base + "/claude-dock/api/comments", headers={"X-Off": "1"})[0] == 404


def test_import_items(tmp_path):
    s = cm.CommentStore(tmp_path / "c.jsonl")
    old = [{"id": "abc12345", "page": "定義", "key": "t1|f:definition", "text": "古い", "quote": "含む", "start": 3,
            "by": ME, "t": 1000.0, "replies": [{"by": cm.CLAUDE, "t": 1100.0, "text": "直した"}], "state": "done"},
           {"id": "def67890", "page": "定義", "key": "t1|sec:title", "text": "未回収", "by": OTHER, "t": 1200.0, "replies": [], "state": "open"}]
    assert s.import_items(old) == 2
    assert s.import_items(old) == 0  # 同じ id は飛ばす
    a, b = s.list()
    assert (a["id"], a["state"], a["quote"], a["t"], a["replies"][0]["t"]) == ("abc12345", "done", "含む", 1000.0, 1100.0)
    assert b["state"] == "open" and [x["id"] for x in s.pending()] == ["def67890"]


def test_guest_name(tmp_path):
    config = DockConfig(cwd=tmp_path, comments=True)
    guest = {"name": "招いた人", "kind": "guest"}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            hs.handle_post(self, config, allow=lambda h: False, allow_comment=lambda h: True, who=lambda h: guest)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        st, d = call(f"http://127.0.0.1:{srv.server_port}/claude-dock/api/comments",
                     {"op": "add", "key": "k", "text": "x", "name": "山田", "as": "claude"})
        assert st == 200 and d["comment"]["by"] == {"name": "山田", "kind": "guest"}
    finally:
        srv.shutdown()


def test_tasks(tmp_path):
    s = cm.CommentStore(tmp_path / "c.jsonl")
    a = s.apply("add", ME, page="図", key="fig1", text="ここの色を変えて", pos={"x": 0.25, "y": 0.5})
    b = s.apply("add", ME, page="図", key="fig1", text="こっちも同じ色に", pos={"x": 0.7, "y": 0.1})
    c = s.apply("add", OTHER, page="本文", key="sec1", text="言い回し", quote="ここ", start=3)
    assert a["pos"] == {"x": 0.25, "y": 0.5} and a["type"] == "comment"
    with pytest.raises(ValueError):
        s.apply("add", ME, page="図", key="fig1", text="x", pos={"x": 2, "y": 0})
    assert {x["id"] for x in s.pending()} == {a["id"], b["id"], c["id"]}
    with pytest.raises(PermissionError):
        s.apply("task", ME, text="人はタスクを作れない", refs=[a["id"]])
    with pytest.raises(KeyError):
        s.apply("task", cm.CLAUDE, text="ないコメント", refs=["nope"])
    t1 = s.apply("task", cm.CLAUDE, text="図 1 の 2 か所の色をそろえる", refs=[a["id"], b["id"]])
    assert t1["type"] == "task" and t1["page"] == "図" and t1["state"] == "open"
    assert [x["id"] for x in s.pending()] == [c["id"]]  # 束ねたコメントは回収待ちから外れる
    s.apply("state", cm.CLAUDE, id=t1["id"], state="review", note="色を #138a07 に")
    s.apply("reply", ME, id=t1["id"], text="もう少し明るく")
    got = s.pending()
    assert t1["id"] in [x["id"] for x in got] and s.list()[3]["state"] == "open"  # 人の返事でタスクが回収待ちに戻る
    s.apply("reply", cm.CLAUDE, id=t1["id"], text="明るくしました")
    assert t1["id"] not in [x["id"] for x in s.pending()]
    s.apply("state", ME, id=t1["id"], state="done")  # 人が済みに：束ねたコメントも済み
    st = {x["id"]: x["state"] for x in s.list()}
    assert st[a["id"]] == st[b["id"]] == "done"
    s.apply("state", ME, id=t1["id"], state="open")  # 開き直すと束ねたコメントも開く
    assert {x["id"]: x["state"] for x in s.list()}[a["id"]] == "open"
    s.apply("edit", cm.CLAUDE, id=t1["id"], refs=[a["id"]])
    assert [x["id"] for x in s.pending()] == [b["id"], c["id"]]  # 外したコメントは回収待ちに戻る


def test_task_cli(tmp_path, capsys):
    path = tmp_path / "c.jsonl"
    s = cm.CommentStore(path)
    a = s.apply("add", ME, page="p", key="k", text="直して")
    cm.main([str(path), "task", "質問：どちらの案にしますか", "--refs", a["id"]])
    tid = json.loads(capsys.readouterr().out)["id"]
    cm.main([str(path), "review", tid, "--note", "案 A にした"])
    capsys.readouterr()
    t = next(x for x in s.list() if x["id"] == tid)
    assert t["state"] == "review" and t["note"] == "案 A にした" and t["text"].startswith("質問：")


def test_anchor(tmp_path):
    s = cm.CommentStore(tmp_path / "c.jsonl")
    a = {"kind": "pen", "page": 2, "pts": [[0.1, 0.2], [0.3, 0.4]], "color": "#f24822"}
    c = s.apply("add", ME, page="p:main.pdf", key="p2", text="ここ", anchor=a, pos={"x": 0.1, "y": 0.2})
    assert c["anchor"] == a and c["pos"] == {"x": 0.1, "y": 0.2}  # anchor（アプリ用）と pos（部品が描く点）は両方持てる
    assert cm.CommentStore(tmp_path / "c.jsonl").list()[0]["anchor"] == a  # 読み直しても残る
    assert "anchor" not in s.apply("add", ME, page="p", key="k", text="なし")
    with pytest.raises(TypeError):
        s.apply("add", ME, page="p", key="k", text="x", anchor=[1, 2])
    with pytest.raises(ValueError):
        s.apply("add", ME, page="p", key="k", text="x", anchor={"pts": "x" * (cm.ANCHOR_MAX + 1)})
    moved = {**a, "pts": [[0.2, 0.3], [0.4, 0.5]]}
    c2 = s.apply("anchor", ME, id=c["id"], anchor=moved, pos={"x": 0.2, "y": 0.3})  # 動かす
    assert c2["anchor"] == moved and c2["pos"] == {"x": 0.2, "y": 0.3}
    with pytest.raises(PermissionError):
        s.apply("anchor", OTHER, id=c["id"], anchor=a)  # 動かせるのは書いた人（と Claude）だけ
    t = cm.CommentStore(tmp_path / "d.jsonl")
    assert t.import_items(s.list()) == 2 and t.list()[0]["anchor"] == moved
