"""アプリの画面に付けるコメントと，Claude による回収（2026-12-03．tat app の定義・図のページのコメントを汎用にしたもの）．

1 件のコメント: {id, page, key, quote?, start?, text, by, t, replies: [{by, t, text}], state, note?}
- page: どのページか（アプリが決める．"定義" など）．key: ページの中のどこか（画面の要素の data-comment-key）．
  quote・start: その要素の文字の一部を選んで付けたときの，選んだ文字と位置（本文が直っても quote で探し直す）
- state: open（未回収）→ review（Claude が応えた・直した．人の確認待ち）→ done（済み）．人が返事を書くと open に戻る
- by: {name, kind}．kind は pc・phone・tablet・guest・claude など

保存は追記専用の JSONL（1 行が 1 回の操作）．同じファイルに別のプロセス（Claude が CLI から）が書いても，読むときに読み直す．
ファイルの置き場の既定は <作業場所>/.claude-dock/comments.jsonl（.claude-dock/.gitignore を置いて Git に入れない）．

Claude はコマンドで読み書きする（アプリの会話の説明に，そのまま打てる形で入れる）:
    python -m claude_dock.comments <ファイル> pending          回収待ち（Claude がまだ応えていないもの）
    python -m claude_dock.comments <ファイル> reply <id> <本文> 返事（state は review になる）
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
STATES = ("open", "review", "done")
OPS = ("add", "edit", "reply", "state", "delete")


def default_path(cwd: Path) -> Path:
    return Path(cwd) / ".claude-dock" / "comments.jsonl"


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
        with self._lock:
            self._load()
            out = [c for c in self.items.values() if (page is None or c["page"] == page) and (done or c["state"] != "done")]
        return sorted(out, key=lambda c: c["t"])

    def pending(self, page: str | None = None) -> list[dict]:
        """Claude の回収待ち: 未回収（open）で，最後の書き込みが Claude でないもの．"""
        return [c for c in self.list(page, done=False) if c["state"] == "open" and _last_by(c).get("kind") != "claude"]

    # ---- 書く ----
    def apply(self, op: str, by: dict, **kw) -> dict | None:
        """操作を一つ書き足して，変わったコメントを返す（消したら None）．"""
        if op not in OPS:
            raise ValueError(f"知らない操作 {op}")
        ev = {"op": op, "at": time.time(), "by": {"name": str(by.get("name") or "?"), "kind": str(by.get("kind") or "other")}}
        if op == "add":
            text = (kw.get("text") or "").strip()
            if not text or not kw.get("key"):
                raise ValueError("新しいコメントには場所（key）と本文が要ります")
            ev |= {"id": uuid.uuid4().hex[:12], "page": str(kw.get("page") or ""), "key": str(kw["key"]), "text": text}
            if kw.get("quote"):
                ev |= {"quote": str(kw["quote"]), "start": int(kw.get("start") or 0)}
        else:
            ev["id"] = str(kw.get("id") or "")
            if op in ("edit", "reply"):
                ev["text"] = (kw.get("text") or "").strip()
                if not ev["text"]:
                    raise ValueError("本文が空です")
            if op == "edit" and kw.get("i") is not None:
                ev["i"] = int(kw["i"])  # 返事を直すとき（何番目の返事か）
            if op == "state":
                if kw.get("state") not in STATES:
                    raise ValueError(f"知らない状態 {kw.get('state')}")
                ev["state"] = kw["state"]
                if kw.get("note"):
                    ev["note"] = str(kw["note"])
        with self._lock:
            self._load()
            if op != "add":
                c = self.items.get(ev["id"])
                if c is None:
                    raise KeyError(ev["id"])
                if op in ("edit", "delete") and by.get("kind") != "claude" and _author(c, ev.get("i")) != ev["by"]["name"]:
                    raise PermissionError("自分の書いたものだけ直せます")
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
                             "text": c["text"], **({"quote": c["quote"], "start": int(c.get("start") or 0)} if c.get("quote") else {})})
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
        items[cid] = {"id": cid, "page": ev.get("page", ""), "key": ev["key"], "text": ev["text"], "by": ev["by"], "t": ev["at"],
                      "replies": [], "state": "open", **({"quote": ev["quote"], "start": ev.get("start", 0)} if ev.get("quote") else {})}
        return
    c = items.get(cid)
    if c is None:
        return
    if op == "delete":
        items.pop(cid)
    elif op == "edit":
        if ev.get("i") is not None:
            c["replies"][ev["i"]]["text"] = ev["text"]
        else:
            c["text"] = ev["text"]
    elif op == "reply":
        c["replies"].append({"by": ev["by"], "t": ev["at"], "text": ev["text"]})
        # Claude が応えたら確認待ち，人が書き足したら未回収に戻す
        c["state"] = "review" if ev["by"].get("kind") == "claude" else "open"
    elif op == "state":
        c["state"] = ev["state"]
        if ev.get("note"):
            c["note"] = ev["note"]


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
## 画面のコメント
利用者はアプリの画面の要素や文字にコメントを付けられる（page＝ページ，key＝ページの中の場所，quote＝選んだ文字）．
「コメントを回収して（ページ: …）」と言われたら（画面のコメントの回収のボタンで送られる）:
1. `{cmd} pending` で回収待ちを読む（Claude がまだ応えていないもの．返事の流れ replies も入っている）
2. 一件ずつ，直せるものは直し（ファイルや設定を変える），`{cmd} reply <id> "<したこと・答え>"` で返事を書く（状態は確認待ち review になる）
   直さず質問で返すときも reply でよい．利用者が返事を書くと回収待ちに戻る
3. 済みにするのは利用者（画面のボタン）．Claude は done にしない
4. 終わったら，何件に応えたかと，画面を読み込み直す必要があるかを短く伝える
"""


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m claude_dock.comments", description="画面のコメントを読み書きする（Claude 用）")
    ap.add_argument("file", type=Path)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pending", help="回収待ち")
    p.add_argument("--page")
    p = sub.add_parser("list", help="全部（済みを含む）")
    p.add_argument("--page")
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
    elif a.cmd == "reply":
        out = store.apply("reply", CLAUDE, id=a.id, text=a.text)
    else:
        out = store.apply("state", CLAUDE, id=a.id, state=a.state, note=a.note)
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
