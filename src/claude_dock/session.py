"""アプリの画面の中の Claude との会話（tat app の chat.py から切り出した，2026-12-03）．

Claude Agent SDK で，ターミナルの Claude Code と同じ設定（CLAUDE.md，記憶，許可の規則）のセッションを持つ．
Web サーバーには依存しない．SDK は別のスレッドの asyncio のループで動かし，画面へ送る項目は emit() で溜める．
Web サーバー側（http.py など）は，submit()（画面からの操作）と wait()（溜まった項目を待って受け取る）だけを使う．

- 許可の確認は画面のボタンで答える（DockConfig.pre_allowed の道具は確かめない）
- 前の会話はそのまま続ける．ただし別の所（ターミナルなど）で今も開かれている会話だけは分けて続ける（fork）．
  そちらの記録と枝分かれしないように．開かれているかは Claude Code の ~/.claude/sessions/<pid>.json で見る
- 最後の会話の番号を作業場所ごとに覚えておき（saved），アプリを起動し直しても同じ会話に書き足す（会話を増やさない）
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import os
import threading
from pathlib import Path

# 確かめずに使ってよい道具の既定: 読むことと，git の状態だけ．ほかは画面で確かめる
READ_ONLY_TOOLS = (
    "Read", "Glob", "Grep",
    "Bash(ls:*)", "Bash(cat:*)", "Bash(head:*)", "Bash(tail:*)", "Bash(grep:*)", "Bash(wc:*)",
    "Bash(git status:*)", "Bash(git diff:*)", "Bash(git log:*)", "Bash(git show:*)",
)
# Claude Code から受け取る 1 通の大きさの上限．既定の 1MB では，画像を読んだ道具の結果（base64）で受け取りが止まる
MAX_BUFFER = 64 * 1024 * 1024
# 長い会話を開くときの初めの応答待ち（ミリ秒）．既定の 60 秒では足りないことがある
os.environ.setdefault("CLAUDE_CODE_STREAM_CLOSE_TIMEOUT", "180000")
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "claude-dock"
PERMISSION_MODES = {"default": "毎回確かめる", "auto": "自動（危なそうなものだけ止める）"}
CONTEXT_TAG = "app-context"  # 利用者の発言の頭に添える，開いているページの知らせ

BASE_NOTE = """
## この会話が動いている場所
あなたは {app_name} の画面にある会話の欄で動いている．
利用者はターミナルではなくアプリの画面を見ていて，iPhone などの音声入力で話しかけることも多い．
音声入力の誤認識（同音の別の語）がありうるので，文脈から読み替え，迷うときは確かめる．返事は日本語で，欄の幅が狭いので短めに．
利用者の発言の頭の <{tag}> は，そのとき利用者が開いていたアプリのページや状態．
確かめずに使える道具は {pre}．ほかは画面のボタンで利用者が許可する．
"""


@dataclasses.dataclass(frozen=True)
class DockConfig:
    """アプリごとの設定．"""

    cwd: Path  # 会話の作業場所（たいていアプリのリポジトリ）
    app_name: str = "Web アプリ"  # Claude に伝えるアプリの呼び名
    app_note: str = ""  # アプリ固有の説明（ページの構成，データの置き場所など）．BASE_NOTE の後に足す
    pre_allowed: tuple[str, ...] = READ_ONLY_TOOLS
    model: str | None = None
    default_mode: str = "auto"  # 許可の確かめ方の既定（tat では利用者の判断で自動に，2026-11-29）
    saved: Path = CACHE / "sessions.json"  # 作業場所ごとの最後の会話の番号

    def system_append(self) -> str:
        pre = "，".join(self.pre_allowed) if self.pre_allowed else "ない"
        return BASE_NOTE.format(app_name=self.app_name, tag=CONTEXT_TAG, pre=pre) + self.app_note


def _blocks(content) -> list[dict]:
    """メッセージの中身を，画面が描く形（API の content ブロックの辞書）にそろえる．"""
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    out = []
    for b in content or []:
        if isinstance(b, dict):
            out.append(b)
            continue
        kind = {"TextBlock": "text", "ThinkingBlock": "thinking", "ToolUseBlock": "tool_use",
                "ToolResultBlock": "tool_result"}.get(type(b).__name__, type(b).__name__)
        out.append({"type": kind, **dataclasses.asdict(b)})
    return out


def _jsonable(obj):
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return str(obj)


def live_sessions() -> set[str]:
    """いま動いている Claude Code（ターミナルやほかのアプリ）が開いている会話の番号．"""
    out = set()
    for f in (Path.home() / ".claude" / "sessions").glob("*.json"):
        try:
            d = json.loads(f.read_text())
            os.kill(int(d["pid"]), 0)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if d.get("sessionId"):
            out.add(d["sessionId"])
    return out


def saved_session(saved: Path, cwd: Path) -> str | None:
    try:
        return json.loads(saved.read_text()).get(str(cwd))
    except (OSError, ValueError, AttributeError):
        return None


def remember_session(saved: Path, cwd: Path, sid: str) -> None:
    try:
        d = json.loads(saved.read_text()) if saved.exists() else {}
    except (OSError, ValueError):
        d = {}
    if d.get(str(cwd)) == sid:
        return
    d[str(cwd)] = sid
    with contextlib.suppress(OSError):
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_text(json.dumps(d))


class Chat:
    """1 つの Claude のセッション．画面を開き直しても続くよう，接続とは切り離して持つ．
    スレッドから呼ぶのは submit()・sessions()・history()・wait()・state() だけ（ほかはループのスレッドで動く）．"""

    def __init__(self, config: DockConfig):
        self.config = config
        self.cwd = str(config.cwd)
        self.client = None
        self.session_id: str | None = None
        self.lost: str | None = None  # 接続が切れた会話（次に送るときにつなぎ直す）
        self.busy = False
        self.mode = config.default_mode
        self.items: list[tuple[int, dict, bool]] = []  # (番号, 画面に送るもの, 開き直したときに送り直すか)
        self.seq = 0
        self.cond = threading.Condition()
        self.pending: dict[str, asyncio.Future] = {}  # 許可の確認の答え待ち
        self._n = 0
        self._reader = None
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, name="claude-dock", daemon=True).start()
        last = saved_session(config.saved, config.cwd)
        if last and last not in live_sessions():  # 前に起動したときの会話．次に送るとそこへ書き足す
            asyncio.run_coroutine_threadsafe(self._restore(last), self.loop)

    # ---- スレッドから ----
    def submit(self, data: dict) -> None:
        asyncio.run_coroutine_threadsafe(self.handle(data), self.loop)

    def wait(self, after: int, timeout: float) -> list[tuple[int, dict]]:
        """after より後の項目．無ければ timeout 秒まで待つ．after が -1 なら残すものを最初から（流れの途中の差分は除く）．"""
        with self.cond:
            if after < 0:
                return [(n, it) for n, it, keep in self.items if keep]
            if not any(n > after for n, _, _ in self.items[-1:]):
                self.cond.wait(timeout)
            return [(n, it) for n, it, _ in self.items if n > after]

    def state(self) -> dict:
        return {"kind": "state", "session": self.session_id or self.lost, "busy": self.busy, "mode": self.mode,
                "modes": PERMISSION_MODES}

    def sessions(self) -> list[dict]:
        from claude_agent_sdk import list_sessions

        try:
            infos = list_sessions(directory=self.cwd, limit=30)
        except Exception:  # noqa: BLE001
            return []
        return [{"id": s.session_id, "title": s.custom_title or s.summary or s.first_prompt or s.session_id,
                 "t": (s.last_modified or 0) / 1000} for s in infos]

    def history(self, sid: str) -> list[dict]:
        """前の会話を読むだけ（読むだけの閲覧者用．会話をつながない）．"""
        from claude_agent_sdk import get_session_messages

        try:
            msgs = get_session_messages(sid, directory=self.cwd)
        except Exception:  # noqa: BLE001
            return []
        return [it for m in msgs for it in self._history_items(m)]

    # ---- ループのスレッドで ----
    def emit(self, item: dict, keep: bool = True) -> None:
        with self.cond:
            self.seq += 1
            self.items.append((self.seq, item, keep))
            if len(self.items) > 4000:  # 流れの途中の差分（送り直さないもの）は古いものから捨てる
                self.items = [x for x in self.items if x[2] or x[0] > self.seq - 500]
            self.cond.notify_all()

    async def ask(self, tool_name, tool_input, title, can_always) -> dict:
        self._n += 1
        rid = f"p{self._n}"
        fut = self.loop.create_future()
        self.pending[rid] = fut
        self.emit({"kind": "permission", "id": rid, "tool": tool_name, "input": _jsonable(tool_input),
                   "title": title, "can_always": can_always})
        ans = await fut
        self.emit({"kind": "permission_done", "id": rid, "answer": ans.get("answer")})
        return ans

    async def _can_use_tool(self, tool_name, tool_input, context):
        from claude_agent_sdk import PermissionResultAllow, PermissionResultDeny

        ans = await self.ask(tool_name, tool_input, getattr(context, "title", None), bool(context.suggestions))
        if ans.get("answer") == "deny":
            return PermissionResultDeny(message=ans.get("message") or "利用者が許可しなかった")
        if ans.get("answer") == "always":
            return PermissionResultAllow(updated_permissions=context.suggestions)
        return PermissionResultAllow()

    async def start(self, resume: str | None = None, fork: bool = True) -> None:
        """新しい会話か，resume の会話の続き．fork なら分けて続け，そうでなければ同じ会話に書き足す（切れた後のつなぎ直し）．"""
        from claude_agent_sdk import (
            ClaudeAgentOptions,
            ClaudeSDKClient,
            get_session_messages,
        )

        await self.stop()
        with self.cond:
            self.items = []
        self.emit({"kind": "reset"}, keep=False)
        self.session_id = None
        self.lost = None
        opts = ClaudeAgentOptions(
            cwd=self.cwd,
            setting_sources=["user", "project", "local"],
            system_prompt={"type": "preset", "preset": "claude_code", "append": self.config.system_append()},
            can_use_tool=self._can_use_tool,
            allowed_tools=list(self.config.pre_allowed),
            include_partial_messages=True,
            resume=resume,
            fork_session=bool(resume) and fork,  # 元の会話（ターミナルで動いているかもしれない）は書き換えない
            model=self.config.model,
            permission_mode=self.mode,
            max_buffer_size=MAX_BUFFER,
        )
        self.client = ClaudeSDKClient(opts)
        await self.client.connect()
        self._reader = asyncio.create_task(self._read())
        if resume:
            for m in get_session_messages(resume, directory=self.cwd):
                for item in self._history_items(m):
                    self.emit(item)
            self.emit({"kind": "notice", "text": "この会話は別の所（ターミナルなど）で開かれているので，分けて続けます" if fork
                       else "この会話の続きです"})
        self.emit(self.state(), keep=False)

    async def _restore(self, sid: str) -> None:
        """起動し直した後，前の会話を画面に出しておく（つなぐのは次に送るとき）．"""
        from claude_agent_sdk import get_session_messages

        try:
            msgs = await asyncio.to_thread(get_session_messages, sid, directory=self.cwd)
        except Exception:  # noqa: BLE001
            return
        if self.client or self.session_id:
            return
        self.lost = sid
        for m in msgs:
            for item in self._history_items(m):
                self.emit(item)
        self.emit({"kind": "notice", "text": "前の会話の続きです．送るとこの会話に書き足します（+ New で新しい会話）"})
        self.emit(self.state(), keep=False)

    async def stop(self) -> None:
        for fut in self.pending.values():
            if not fut.done():
                fut.set_result({"answer": "deny", "message": "会話を切り替えた"})
        self.pending.clear()
        if self._reader:
            self._reader.cancel()
        if self.client:
            with contextlib.suppress(Exception):
                await self.client.disconnect()
        self.client, self._reader, self.busy = None, None, False

    def _history_items(self, m) -> list[dict]:
        msg = m.message or {}
        role = msg.get("role") or m.type
        blocks = _blocks(msg.get("content"))
        if role == "user":
            if blocks and all(b.get("type") == "tool_result" for b in blocks):
                return [{"kind": "tool_results", "blocks": blocks}]
            texts = [b for b in blocks if b.get("type") == "text"]
            for b in texts:  # 頭に添えたページの知らせは，履歴には出さない
                if f"</{CONTEXT_TAG}>" in (b.get("text") or ""):
                    b["text"] = b["text"].split(f"</{CONTEXT_TAG}>", 1)[1].lstrip()
            if not texts or any("<command-" in (b.get("text") or "") or "<system-reminder>" in (b.get("text") or "")
                                for b in texts):
                return []
            return [{"kind": "user", "blocks": texts}]
        return [{"kind": "assistant", "blocks": blocks}]

    async def _read(self) -> None:
        from claude_agent_sdk import (
            AssistantMessage,
            ResultMessage,
            StreamEvent,
            SystemMessage,
            UserMessage,
        )

        try:
            async for msg in self.client.receive_messages():
                if isinstance(msg, StreamEvent):
                    ev = msg.event or {}
                    if ev.get("type") == "content_block_delta" and ev.get("delta", {}).get("type") == "text_delta":
                        self.emit({"kind": "delta", "text": ev["delta"]["text"]}, keep=False)
                elif isinstance(msg, AssistantMessage):
                    self.emit({"kind": "assistant", "blocks": _blocks(msg.content)})
                elif isinstance(msg, UserMessage):
                    blocks = _blocks(msg.content)
                    if any(b.get("type") == "tool_result" for b in blocks):
                        self.emit({"kind": "tool_results", "blocks": blocks})
                elif isinstance(msg, SystemMessage):
                    sid = (msg.data or {}).get("session_id")
                    if msg.subtype == "init" and sid:
                        self.session_id = sid
                        remember_session(self.config.saved, self.config.cwd, sid)
                        self.emit(self.state(), keep=False)
                elif isinstance(msg, ResultMessage):
                    self.busy = False
                    self.session_id = msg.session_id or self.session_id
                    self.emit({"kind": "result", "ms": msg.duration_ms, "error": msg.is_error})
                    self.emit(self.state(), keep=False)
        except asyncio.CancelledError:
            return
        except Exception as e:  # noqa: BLE001  セッションが落ちたら画面に出し，次に送るときに同じ会話へつなぎ直す
            self._lose(str(e))
            return
        self._lose("Claude Code が終わった")  # 子プロセスが落ちると，例外なしに受け取りが終わる

    def _lose(self, why: str) -> None:
        self.busy = False
        self.lost = self.session_id
        self.emit({"kind": "error", "text": f"Claude との接続が切れました：{why}"
                   + ("．次に送ると，同じ会話につなぎ直します" if self.lost else "")})
        self.emit(self.state(), keep=False)
        self.loop.create_task(self._drop())

    async def _drop(self) -> None:
        """受け取りが止まった接続を閉じる（Claude Code の子プロセスを残さない）．会話の番号は lost に残す．"""
        client, self.client, self._reader = self.client, None, None
        if client:
            with contextlib.suppress(Exception):
                await client.disconnect()

    async def handle(self, data: dict) -> None:
        try:
            await self._handle(data)
        except Exception as e:  # noqa: BLE001
            self.busy = False
            self.emit({"kind": "error", "text": f"{type(e).__name__}: {e}"})
            self.emit(self.state(), keep=False)

    async def _handle(self, data: dict) -> None:
        kind = data.get("kind")
        if kind == "prompt":
            text = (data.get("text") or "").strip()
            if not text:
                return
            if not self.client:
                await (self.start(resume=self.lost, fork=False) if self.lost else self.start())
            self.emit({"kind": "user", "blocks": [{"type": "text", "text": text}]})
            self.busy = True
            self.emit(self.state(), keep=False)
            page = (data.get("page") or "").strip()
            if text.startswith("/"):  # /compact などの命令はそのまま
                await self.client.query(text)
            else:
                await self.client.query(f"<{CONTEXT_TAG}>開いているページ: {page}</{CONTEXT_TAG}>\n\n{text}" if page else text)
        elif kind == "answer":
            fut = self.pending.pop(data.get("id"), None)
            if fut and not fut.done():
                fut.set_result(data)
        elif kind == "interrupt" and self.client:
            await self.client.interrupt()
        elif kind == "mode" and data.get("mode") in PERMISSION_MODES:
            self.mode = data["mode"]
            if self.client:
                await self.client.set_permission_mode(self.mode)
            self.emit(self.state(), keep=False)
        elif kind == "new":
            await self.start()
        elif kind == "resume" and data.get("id"):
            sid = data["id"]
            if sid == (self.session_id or self.lost) and self.client:
                return  # 今の会話
            await self.start(resume=sid, fork=sid in live_sessions() and sid != self.session_id)


_chats: dict[str, Chat] = {}
_lock = threading.Lock()


def get_chat(config: DockConfig) -> Chat:
    """作業場所ごとに 1 つの会話（最初に呼ばれたときに作る）．"""
    key = str(config.cwd)
    with _lock:
        if key not in _chats:
            _chats[key] = Chat(config)
        return _chats[key]
