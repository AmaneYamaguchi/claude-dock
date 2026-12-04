"""claude-dock の見本のアプリ（新しいツールに組み込むときの手本．確かめにも使う）．

    pixi run python examples/demo.py [--port 8790] [--comments <ファイル>]

右下の Claude の欄（<claude-dock>）と，コメントの部品（<claude-comments>）を置いたページを一つだけ出す．
"""

from __future__ import annotations

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from claude_dock import DockConfig
from claude_dock.httpserver import handle_get, handle_post, register

PAGE = """<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>claude-dock の見本</title>
<style>
body { margin: 0; font-family: system-ui, "Hiragino Sans", "Noto Sans JP", sans-serif; background: #f7f7f5; color: #1f2328; }
main { max-width: 760px; margin: 0 auto; padding: 24px 16px 120px; line-height: 1.7; }
section { background: #fff; border: 1px solid #e2e2de; border-radius: 8px; padding: 12px 16px; margin: 12px 0; }
textarea { width: 100%; font: inherit; min-height: 5em; }
</style></head>
<body>
<main>
  <h1>見本のページ</h1>
  <section data-comment-key="intro"><h2>はじめに</h2>
    <p>このページの文字を選ぶと，そばにコメントのアイコン（吹き出し）が出てコメントを付けられます．左下の「コメント」を押してから，この枠を押すと枠全体へのコメントになります．</p></section>
  <section data-comment-key="method"><h2>方法</h2>
    <p>コメントは .claude-dock/comments.jsonl に残り，右下の Claude の欄から「コメントを回収して」と頼むと Claude が読んで応えます．</p></section>
  <section><h2>図</h2>
    <div data-comment-key="figure1" data-comment-points data-comment-label="図 1" style="height:220px;border-radius:8px;
      background:linear-gradient(135deg,#dbeafe,#fef3c7);display:flex;align-items:center;justify-content:center;color:#6b7280">
      「コメント」を押してからこの図を押すと，押した場所を指すコメントになります</div></section>
  <section data-comment-key="draft"><h2>編集できる欄</h2>
    <textarea>この中の文字を選んでもコメントを付けられます（textarea の中には色は付きません）．</textarea></section>
</main>
<script type="module" src="/claude-dock/dock.js"></script>
<script type="module" src="/claude-dock/comments.js"></script>
<claude-dock overlay launcher></claude-dock>
<claude-comments page="見本" tasks="both"></claude-comments>
<script>document.querySelector("claude-dock").context = "見本のページ";</script>
</body></html>
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--comments", type=Path, help="コメントの置き場（既定は <作業場所>/.claude-dock/comments.jsonl）")
    ap.add_argument("--peer", help="アプリどうしの会話での名前（付けると一覧に載り，ほかのアプリに頼める）")
    ap.add_argument("--cwd", type=Path, help="会話の作業場所（既定はこのリポジトリ）")
    ap.add_argument("--icon", default="", help="欄のアイコンの文字（既定は名前の頭 2 文字）")
    ap.add_argument("--color", default="", help="欄のアイコンの色（CSS の色）")
    a = ap.parse_args()
    config = DockConfig(cwd=(a.cwd or Path(__file__).resolve().parents[1]).resolve(), app_name="claude-dock の見本のアプリ",
                        comments=a.comments or True, peer_name=a.peer, peer_icon=a.icon, peer_color=a.color)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if handle_get(self, config):
                return
            if self.path == "/":
                body = PAGE.encode()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_error(HTTPStatus.NOT_FOUND)

        def do_POST(self):
            if not handle_post(self, config):
                self.send_error(HTTPStatus.NOT_FOUND)

    print(f"http://127.0.0.1:{a.port}/")
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    register(config, a.port)
    srv.serve_forever()


if __name__ == "__main__":
    main()
