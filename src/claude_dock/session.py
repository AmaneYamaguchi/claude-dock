"""アプリの画面の中の Claude との会話（tat app の chat.py から切り出した，2026-12-03）．

Claude Agent SDK で，ターミナルの Claude Code と同じ設定（CLAUDE.md，記憶，許可の規則）のセッションを持つ．
Web サーバーには依存しない．SDK は別のスレッドの asyncio のループで動かし，画面へ送る項目は emit() で溜める．
Web サーバー側（http.py など）は，submit()（画面からの操作）と wait()（溜まった項目を待って受け取る）だけを使う．

- 許可の確認は画面のボタンで答える（DockConfig.pre_allowed の道具は確かめない）
- アプリの会話とターミナルの会話を分ける（利用者の判断，2026-12-03）．アプリが続けるのは，アプリで始めた会話（印 APP_TAG を付ける）だけ．
  ターミナルの会話は読むだけで，「写して続ける」と言われたときだけ写し（fork）を作る．写しが勝手に増えないように
- アプリの会話でも，別の所（ターミナルで claude --resume など）で今開かれていれば続けない（同じ記録に 2 か所から書くと枝分かれする）．
  開かれているかは Claude Code の ~/.claude/sessions/<pid>.json で見る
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
APP_TAG = "claude-dock"  # アプリで始めた会話に付ける印（Claude Code の会話の tag．記録の中に残る）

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
    # 画面のコメント（claude_dock.comments）．使うツールだけ True（置き場は既定の <作業場所>/.claude-dock/comments.jsonl）か置き場を渡す
    comments: Path | bool = False

    @property
    def comments_path(self) -> Path | None:
        from claude_dock.comments import default_path

        if self.comments is True:
            return default_path(self.cwd)
        return Path(self.comments) if self.comments else None

    def system_append(self) -> str:
        pre = "，".join(self.pre_allowed) if self.pre_allowed else "ない"
        note = BASE_NOTE.format(app_name=self.app_name, tag=CONTEXT_TAG, pre=pre)
        if self.comments_path:
            from claude_dock.comments import claude_note

            note += claude_note(self.comments_path)
        return note + self.app_note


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


def is_app_session(info, extra: set[str] = frozenset()) -> bool:
    """アプリで始めた会話か．印があるか，印を付ける前に欄で始めた会話（最初の発言にページの知らせ）か，extra に入っているか．"""
    return (info.tag == APP_TAG or (info.first_prompt or "").lstrip().startswith(f"<{CONTEXT_TAG}>")
            or info.session_id in extra)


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
        self._tagged: set[str] = set()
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

    def _mine(self) -> set[str]:
        """印がまだ無くてもアプリの会話とみなすもの: 前に覚えた最後の会話と，この起動で作った会話．"""
        last = saved_session(self.config.saved, self.config.cwd)
        return self._tagged | ({last} if last else set())

    def sessions(self) -> list[dict]:
        """この作業場所の会話の一覧．app はアプリの会話か（違うものはターミナルなどの会話で，読むだけ）．"""
        from claude_agent_sdk import list_sessions

        try:
            infos = list_sessions(directory=self.cwd, limit=30)
        except Exception:  # noqa: BLE001
            return []
        mine = self._mine()
        return [{"id": s.session_id, "title": s.custom_title or s.summary or s.first_prompt or s.session_id,
                 "t": (s.last_modified or 0) / 1000, "app": is_app_session(s, mine)} for s in infos]

    def is_app(self, sid: str) -> bool:
        from claude_agent_sdk import get_session_info

        try:
            info = get_session_info(sid, directory=self.cwd)
        except Exception:  # noqa: BLE001
            return False
        return info is not None and is_app_session(info, self._mine())

    def _tag(self, sid: str) -> None:
        """アプリの会話に印を付ける（一度だけ．記録ができる最初の返事の後に呼ぶ）．"""
        from claude_agent_sdk import get_session_info, tag_session

        if sid in self._tagged:
            return
        self._tagged.add(sid)
        with contextlib.suppress(Exception):  # 印が付かなくても，この起動の間は _tagged で見分ける
            info = get_session_info(sid, directory=self.cwd)
            if info is not None and info.tag != APP_TAG:
                tag_session(sid, APP_TAG, directory=self.cwd)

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

    async def start(self, resume: str | None = None, fork: bool = False) -> None:
        """新しい会話か，resume の会話の続き．fork なら写しを作って続け（ターミナルの会話を写すとき），そうでなければ同じ会話に書き足す．"""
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
            fork_session=bool(resume) and fork,  # 写すときは元の会話（ターミナルの会話）を書き換えない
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
            self.emit({"kind": "notice", "text": "ターミナルの会話を写しました．ここからはアプリの会話として続きます（元の会話は変わりません）"
                       if fork else "この会話の続きです"})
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
                    if self.session_id and self.session_id not in self._tagged:
                        await asyncio.to_thread(self._tag, self.session_id)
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
                if self.lost and self.lost in live_sessions():
                    self.emit({"kind": "error", "text": self._elsewhere()})
                    return
                await (self.start(resume=self.lost) if self.lost else self.start())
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
        elif kind == "resume" and data.get("id"):  # アプリの会話を続ける
            sid = data["id"]
            if sid == (self.session_id or self.lost) and self.client:
                return  # 今の会話
            if not await asyncio.to_thread(self.is_app, sid):
                self.emit({"kind": "error", "text": "ターミナルの会話はアプリからは続けられません（読むか，写して続けてください）"})
                return
            if sid in live_sessions():
                self.emit({"kind": "error", "text": self._elsewhere()})
                return
            await self.start(resume=sid)
        elif kind == "copy" and data.get("id"):  # ターミナルなどの会話を写して，アプリの会話として続ける
            await self.start(resume=data["id"], fork=True)

    @staticmethod
    def _elsewhere() -> str:
        return ("この会話は別の所（ターミナルなど）で開かれています．同じ記録に 2 か所から書くと枝分かれするので，"
                "そちらを終えて（/exit）からもう一度送ってください")


_chats: dict[str, Chat] = {}
_lock = threading.Lock()


def get_chat(config: DockConfig) -> Chat:
    """作業場所ごとに 1 つの会話（最初に呼ばれたときに作る）．"""
    key = str(config.cwd)
    with _lock:
        if key not in _chats:
            _chats[key] = Chat(config)
        return _chats[key]
