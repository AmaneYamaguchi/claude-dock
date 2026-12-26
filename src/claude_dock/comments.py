"""アプリの画面に付けるコメントと，Claude がそれを束ねたタスク（タスクシート）．

（2026-12-03．tat app の定義・図のページのコメントと「やること」の札を汎用にしたもの）

コメント: {type: "comment", id, page, key, quote?, start?, pos?, anchor?, text, by, t, replies: [{by, t, text}], state, note?}
- page: どのページか（アプリが決める）．key: ページの中のどこか（画面の要素の data-comment-key）．
  quote・start: その要素の文字の一部を選んで付けたときの，選んだ文字と位置（本文が直っても quote で探し直す）．
  pos: {x, y} その要素の中の場所（左上を 0，右下を 1 とした割合．図や PDF のページを指すとき．部品がピンで描く）．
  anchor: アプリが決めて解釈する詳しい場所（JSON のオブジェクト．PDF のページ・手書きの線など．ANCHOR_MAX バイトまで）．
  動かしたら op "anchor" で直す（pos も一緒に直せる）
タスク: {type: "task", id, page, text, refs: [コメントの id], state, note?, replies, by, t}
- Claude がコメントを指示ごとに束ねたもの（コメント 1 つだけでもよい）．text は指示を一文で．
  確かめたいことは text を「質問：」で始める．note は Claude がしたこと
状態: open（未対応）→ review（Claude が応えた・直した．人の確認待ち）→ done（済み．人が押す）．
- 人が返事を書くと open に戻る．タスクを済みにすると束ねたコメントも済みに，開き直すと束ねたコメントも開く
- Claude の回収待ち（pending）: どのタスクにも束ねられていない未対応のコメントと，人の返事が最後の（済みでない）タスク

保存は追記専用の JSONL（1 行が 1 回の操作）．同じファイルに別のプロセス（Claude が CLI から）が書いても，読むときに読み直す．
ファイルの置き場の既定は <作業場所>/.claude-dock/comments.jsonl（.claude-dock/.gitignore を置いて Git に入れない）．

Claude はコマンドで読み書きする（アプリの会話の説明に，そのまま打てる形で入れる．claude_note）:
    python -m claude_dock.comments <ファイル> pending                    回収待ち
    python -m claude_dock.comments <ファイル> task "<指示>" --refs id,id   コメントを束ねてタスクにする
    python -m claude_dock.comments <ファイル> review <タスク> --note "<したこと>"   直したので確認待ちに
    python -m claude_dock.comments <ファイル> reply <id> "<本文>"          返事（Claude の返事は確認待ちになる）
    python -m claude_dock.comments <ファイル> state <id> review|done|open [--note したこと]
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import uuid
from pathlib import Path

CLAUDE = {"name": "Claude", "kind": "claude"}
# 人でなく AI の書き手（Claude と，Claude が呼ぶ補助役の Gemini など）．回収待ちの判定や確認待ちへの移り方で人と分ける
GEMINI = {"name": "Gemini", "kind": "gemini"}
AGENT_KINDS = ("claude", "gemini")
STATES = ("open", "review", "done")
OPS = ("add", "task", "edit", "reply", "state", "delete", "anchor")
ANCHOR_MAX = 64 * 1024


def default_path(cwd: Path) -> Path:
    return Path(cwd) / ".claude-dock" / "comments.jsonl"


def _pos(v) -> dict | None:
    """{x, y}（0〜1 の割合）．おかしければ None．"""
    try:
        x, y = float(v["x"]), float(v["y"])
    except (TypeError, KeyError, ValueError):
        return None
    if not (0 <= x <= 1 and 0 <= y <= 1):
        return None
    return {"x": round(x, 5), "y": round(y, 5)}


def _anchor(a) -> dict | None:
    if a in (None, ""):
        return None
    if not isinstance(a, dict):
        raise TypeError("anchor は JSON のオブジェクトにしてください")
    if len(json.dumps(a, ensure_ascii=False)) > ANCHOR_MAX:
        raise ValueError("anchor が大きすぎます")
    return a


class CommentStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._mtime = None
        self.items: dict[str, dict] = {}

    # ---- 読む ----
    def _load(self) -> None:
        """ファイルが変わっていれば読み直す（ほかのプロセスが書いた分も拾う）．"""
        try:
            m = self.path.stat().st_mtime_ns
        except FileNotFoundError:
            self._mtime, self.items = None, {}
            return
        if m == self._mtime:
            return
        items: dict[str, dict] = {}
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    _apply(items, json.loads(line))
                except (ValueError, KeyError, TypeError):
                    continue  # 壊れた行は飛ばす
        self._mtime, self.items = m, items

    def rev(self) -> str:
        with self._lock:
            self._load()
            return str(self._mtime or 0)

    def list(self, page: str | None = None, done: bool = True) -> list[dict]:
        """コメントとタスク（作った順）．"""
        with self._lock:
            self._load()
            out = [c for c in self.items.values() if (page is None or c["page"] == page) and (done or c["state"] != "done")]
        return sorted(out, key=lambda c: c["t"])

    def pending(self, page: str | None = None) -> list[dict]:
        """Claude の回収待ち: どのタスクにも束ねられていない未対応のコメントと，人の返事が最後の（済みでない）タスク．"""
        items = self.list(page, done=False)
        bundled = {r for c in self.list(page) if c["type"] == "task" and c["state"] != "done" for r in c.get("refs", [])}
        out = []
        for c in items:
            if c["type"] == "comment":
                if c["state"] == "open" and c["id"] not in bundled and _last_by(c).get("kind") not in AGENT_KINDS:
                    out.append(c)
            elif c["replies"] and _last_by(c).get("kind") not in AGENT_KINDS:
                out.append(c)
        return out

    # ---- 書く ----
    def apply(self, op: str, by: dict, **kw) -> dict | None:
        """操作を一つ書き足して，変わったコメント・タスクを返す（消したら None）．"""
        if op not in OPS:
            raise ValueError(f"不明な操作です（{op}）")
        ev = {"op": op, "at": time.time(), "by": {"name": str(by.get("name") or "?"), "kind": str(by.get("kind") or "other")}}
        if op == "add":
            text = (kw.get("text") or "").strip()
            if not text or not kw.get("key"):
                raise ValueError("コメントの位置と本文を指定してください")
            ev |= {"id": uuid.uuid4().hex[:12], "page": str(kw.get("page") or ""), "key": str(kw["key"]), "text": text}
            if kw.get("quote"):
                ev |= {"quote": str(kw["quote"]), "start": int(kw.get("start") or 0)}
            if kw.get("pos") is not None:
                if _pos(kw["pos"]) is None:
                    raise ValueError("場所（pos）は 0〜1 の x・y です")
                ev["pos"] = _pos(kw["pos"])
            if (a := _anchor(kw.get("anchor"))) is not None:
                ev["anchor"] = a
        elif op == "task":
            text = (kw.get("text") or "").strip()
            refs = [str(r) for r in (kw.get("refs") or [])]
            if not text:
                raise ValueError("タスクには指示（text）が要ります")
            ev |= {"id": uuid.uuid4().hex[:12], "page": str(kw.get("page") or ""), "text": text, "refs": refs}
        else:
            ev["id"] = str(kw.get("id") or "")
            if op in ("edit", "reply"):
                ev["text"] = (kw.get("text") or "").strip()
                if not ev["text"] and not (op == "edit" and kw.get("refs") is not None):
                    raise ValueError("本文を入力してください")
            if op == "edit" and kw.get("i") is not None:
                ev["i"] = int(kw["i"])  # 返事を直すとき（何番目の返事か）
            if op == "edit" and kw.get("refs") is not None:
                ev["refs"] = [str(r) for r in kw["refs"]]  # タスクに束ねるコメントを直す
            if op == "anchor":  # 場所を直す（PDF の上の書き込みを動かしたときなど）
                ev["anchor"] = _anchor(kw.get("anchor"))
                if ev["anchor"] is None:
                    raise ValueError("anchor が要ります")
                if kw.get("pos") is not None:
                    if _pos(kw["pos"]) is None:
                        raise ValueError("場所（pos）は 0〜1 の x・y です")
                    ev["pos"] = _pos(kw["pos"])
            if op == "state":
                if kw.get("state") not in STATES:
                    raise ValueError(f"不明な状態です（{kw.get('state')}）")
                ev["state"] = kw["state"]
                if kw.get("note"):
                    ev["note"] = str(kw["note"])
        with self._lock:
            self._load()
            if op == "task":
                if ev["by"]["kind"] != "claude":
                    raise PermissionError("タスクを作るのは Claude です")
                missing = [r for r in ev["refs"] if r not in self.items or self.items[r]["type"] != "comment"]
                if missing:
                    raise KeyError(",".join(missing))
                if ev["refs"]:
                    ev["page"] = ev["page"] or self.items[ev["refs"][0]]["page"]
            elif op != "add":
                c = self.items.get(ev["id"])
                if c is None:
                    raise KeyError(ev["id"])
                if op in ("edit", "delete", "anchor") and by.get("kind") not in AGENT_KINDS and _author(c, ev.get("i")) != ev["by"]["name"]:
                    raise PermissionError("自分のコメントのみ編集できます")
            self._write(ev)
            self._mtime = None  # 読み直す（その間にほかのプロセスが書いた分も入る）
            self._load()
            return self.items.get(ev["id"])

    def import_items(self, items: list[dict]) -> int:
        """ほかの仕組みのコメントを取り込む（list() と同じ形．時刻と id はそのまま．同じ id がすでにあれば飛ばす）．取り込んだ数を返す．"""
        n = 0
        with self._lock:
            self._load()
            for c in items:
                if c["id"] in self.items:
                    continue
                t = float(c.get("t") or time.time())
                self._write({"op": "add", "at": t, "by": c["by"], "id": c["id"], "page": c.get("page", ""), "key": c["key"],
                             "text": c["text"], **({"quote": c["quote"], "start": int(c.get("start") or 0)} if c.get("quote") else {}),
                             **({"pos": c["pos"]} if c.get("pos") else {}), **({"anchor": c["anchor"]} if c.get("anchor") else {})})
                for r in c.get("replies", []):
                    self._write({"op": "reply", "at": float(r.get("t") or t), "by": r["by"], "id": c["id"], "text": r["text"]})
                if c.get("state", "open") != "open" or c.get("replies"):
                    self._write({"op": "state", "at": t, "by": c["by"], "id": c["id"], "state": c.get("state", "open")})
                n += 1
            self._mtime = None
            self._load()
        return n

    def _write(self, ev: dict) -> None:
        if not self.path.parent.exists():
            self.path.parent.mkdir(parents=True)
            if self.path.parent.name == ".claude-dock":  # 既定の置き場は Git に入れない
                (self.path.parent / ".gitignore").write_text("*\n")
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")


def _last_by(c: dict) -> dict:
    return c["replies"][-1]["by"] if c["replies"] else c["by"]


def _author(c: dict, i: int | None) -> str:
    return (c["replies"][i]["by"] if i is not None else c["by"]).get("name", "")


def _apply(items: dict[str, dict], ev: dict) -> None:
    op, cid = ev["op"], ev["id"]
    if op == "add":
        items[cid] = {"type": "comment", "id": cid, "page": ev.get("page", ""), "key": ev["key"], "text": ev["text"], "by": ev["by"],
                      "t": ev["at"], "replies": [], "state": "open",
                      **({"quote": ev["quote"], "start": ev.get("start", 0)} if ev.get("quote") else {}),
                      **({"pos": ev["pos"]} if ev.get("pos") else {}),
                      **({"anchor": ev["anchor"]} if ev.get("anchor") else {})}
        return
    if op == "task":
        items[cid] = {"type": "task", "id": cid, "page": ev.get("page", ""), "text": ev["text"], "refs": list(ev.get("refs", [])),
                      "by": ev["by"], "t": ev["at"], "replies": [], "state": "open"}
        return
    c = items.get(cid)
    if c is None:
        return
    if op == "delete":
        items.pop(cid)
    elif op == "edit":
        if ev.get("i") is not None:
            c["replies"][ev["i"]]["text"] = ev["text"]
        elif ev.get("text"):
            c["text"] = ev["text"]
        if ev.get("refs") is not None and c["type"] == "task":
            c["refs"] = list(ev["refs"])
    elif op == "anchor":
        c["anchor"] = ev["anchor"]
        if ev.get("pos"):
            c["pos"] = ev["pos"]
    elif op == "reply":
        c["replies"].append({"by": ev["by"], "t": ev["at"], "text": ev["text"]})
        # Claude が応えたら確認待ち，人が書き足したら未対応に戻す
        c["state"] = "review" if ev["by"].get("kind") in AGENT_KINDS else "open"
    elif op == "state":
        c["state"] = ev["state"]
        if ev.get("note"):
            c["note"] = ev["note"]
        if c["type"] == "task" and ev["state"] in ("done", "open"):  # タスクを済み・開き直し：束ねたコメントもそろえる
            for r in c.get("refs", []):
                if r in items:
                    items[r]["state"] = ev["state"]


_stores: dict[str, CommentStore] = {}
_lock = threading.Lock()


def get_store(path: Path) -> CommentStore:
    with _lock:
        key = str(Path(path).resolve())
        if key not in _stores:
            _stores[key] = CommentStore(Path(path))
        return _stores[key]


def claude_note(path: Path) -> str:
    """アプリの会話に添える，コメントの回収の手順（そのまま打てるコマンドつき）．"""
    cmd = f"{sys.executable} -m claude_dock.comments {path}"
    return f"""
## 画面のコメントとタスクシート
利用者はアプリの画面にコメントを付けられる（page＝ページ，key＝ページの中の場所，quote＝選んだ文字，pos＝要素の中の場所の割合）．
手書きのコメント（anchor.kind が "pen"）は，その要素（anchor.image があればその画像）の上に描いた線：strokes（または pts）は要素の幅・高さに対する 0〜1 の割合の点の列．
画像を Read で見て，線が囲んだ・指した所を読み取る（text が「（手書き）」だけなら線そのものが指示）．
Claude はコメントを指示ごとに「タスク」に束ね，タスクシート（またはコメントの場所の札）で利用者とやりとりする．
「コメントを回収して（ページ: …）」と言われたら（画面の回収のボタンで送られる）:
1. `{cmd} pending` で回収待ちを読む（type comment＝まだ束ねていないコメント，type task＝利用者が返事を書いたタスク）
2. まだ束ねていないコメントを，指示ごとにタスクにする：`{cmd} task "<指示を一文で>" --refs <コメントの id>,<id>`
   （コメント 1 つだけのタスクでもよい．同じ指示のコメントは一つのタスクに）．確かめたいことは指示を「質問：」で始める
3. 直せるものは直し（ファイルや設定を変える），`{cmd} review <タスクの id> --note "<したこと>"` で確認待ちにする．
   利用者の返事に答えるときは `{cmd} reply <タスクの id> "<答え>"`（確認待ちになる）
4. 済みにするのは利用者（画面のチェック）．Claude は done にしない
5. 終わったら，いくつのタスクにしたか・直したか・質問したかを短く伝える（画面を読み込み直す必要があればそれも）
"""


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m claude_dock.comments", description="画面のコメントとタスクを読み書きする（Claude 用）")
    ap.add_argument("file", type=Path)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pending", help="回収待ち")
    p.add_argument("--page")
    p = sub.add_parser("list", help="全部（済みを含む）")
    p.add_argument("--page")
    p = sub.add_parser("task", help="コメントを束ねてタスクにする")
    p.add_argument("text")
    p.add_argument("--refs", default="", help="束ねるコメントの id（カンマ区切り）")
    p.add_argument("--page")
    p = sub.add_parser("review", help="直したので確認待ちにする")
    p.add_argument("id")
    p.add_argument("--note", required=True)
    p = sub.add_parser("reply", help="Claude として返事を書く")
    p.add_argument("id")
    p.add_argument("text")
    p = sub.add_parser("state", help="状態を変える")
    p.add_argument("id")
    p.add_argument("state", choices=STATES)
    p.add_argument("--note")
    a = ap.parse_args(argv)
    store = CommentStore(a.file)
    if a.cmd in ("pending", "list"):
        out = store.pending(a.page) if a.cmd == "pending" else store.list(a.page)
    elif a.cmd == "task":
        out = store.apply("task", CLAUDE, text=a.text, refs=[r for r in a.refs.split(",") if r.strip()], page=a.page)
    elif a.cmd == "review":
        out = store.apply("state", CLAUDE, id=a.id, state="review", note=a.note)
    elif a.cmd == "reply":
        out = store.apply("reply", CLAUDE, id=a.id, text=a.text)
    else:
        out = store.apply("state", CLAUDE, id=a.id, state=a.state, note=a.note)
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
