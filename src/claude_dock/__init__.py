"""自作の Web アプリの画面に Claude Code の会話の欄を置く部品．

- session: Claude Agent SDK のセッション（Web サーバーに依存しない）
- httpserver: 標準ライブラリの http.server につなぐ部分
- static/dock.js: 画面の部品 <claude-dock>（右の欄，または右下に浮かべて透かす）
"""

from claude_dock.session import READ_ONLY_TOOLS, Chat, DockConfig, get_chat, live_sessions

__all__ = ["READ_ONLY_TOOLS", "Chat", "DockConfig", "get_chat", "live_sessions"]
