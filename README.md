# claude-dock

自作の Web アプリの画面に，Claude Code と話す欄を置く部品．
ターミナルの Claude Code と同じ設定（CLAUDE.md，記憶，許可の規則）で動き，前の会話を選んで続けられる．
tat app（thematic_analysis_tool）の会話の欄から切り出した．

- `claude_dock.session`：Claude Agent SDK のセッション（Web サーバーに依存しない）
- `claude_dock.httpserver`：標準ライブラリの `http.server` につなぐ部分
- `claude_dock/static/dock.js`：画面の部品 `<claude-dock>`
- `claude_dock.comments` と `static/comments.js`：画面へのコメントと Claude による回収（`<claude-comments>`）
- `examples/demo.py`：見本のアプリ（`pixi run python examples/demo.py` で http://127.0.0.1:8790/）

## 組み込み方（http.server のアプリ）

```toml
# pyproject.toml（pixi）
[tool.pixi.pypi-dependencies]
claude-dock = { path = "../claude-dock", editable = true }
```

```python
from claude_dock import DockConfig
from claude_dock.httpserver import handle_get, handle_post

CONFIG = DockConfig(cwd=REPO, app_name="〇〇のアプリ", app_note="ページの構成やデータの置き場所など")

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if handle_get(self, CONFIG):
            return
        ...
    def do_POST(self):
        if handle_post(self, CONFIG):
            return
        ...
```

```html
<script type="module" src="/claude-dock/dock.js"></script>
<claude-dock launcher></claude-dock>          <!-- 閉じている間は右下に丸いボタン -->
<claude-dock overlay launcher></claude-dock>  <!-- 開くと右下に浮かべて背景を透かす -->
<script>
  const dock = document.querySelector("claude-dock");
  dock.context = () => "いま開いているページの名前";  // 送るときに Claude に添える
  // dock.ask("コメントを回収して")                   // アプリのボタンから頼む
</script>
```

属性・メソッドの一覧は `dock.js` の頭にある．

## 画面へのコメント

```python
CONFIG = DockConfig(cwd=REPO, ..., comments=True)  # 置き場は既定の <作業場所>/.claude-dock/comments.jsonl（Git に入れない）
# comments=Path("data/comments.jsonl") のように置き場を変えられる
```

```html
<script type="module" src="/claude-dock/comments.js"></script>
<claude-comments page="定義"></claude-comments>
<section data-comment-key="theme1.definition">…</section>  <!-- コメントを付けられる所に印 -->
```

- 印の中の文字を選んで 💬，または「コメント」を押してから印の付いた所を押す
- 「回収 n」で Claude の欄に「コメントを回収して」を送る．Claude は `python -m claude_dock.comments <ファイル> pending|reply|state` で読み書きする（手順は会話の説明に自動で入る）
- 状態：未回収 → 確認待ち（Claude が応えた）→ 済み（人が押す）．人が返事を書くと未回収に戻る
- 外から招いた人にコメントだけ許すときは `handle_get(..., allow_comment=...)`

## 安全のために

- 既定では，この PC（ループバック）と Tailscale からの接続だけに使わせる（`allow=` で変えられる）．
  Claude はこの PC で道具を使うので，同じ LAN の他の人には開かない．
- `POST /api/chat` は同じオリジンの画面からの JSON だけを受ける（閲覧中の別のサイトから localhost へ送らせる手口を断る）．
- 許可の確認は欄のボタンで答える．確かめずに使える道具は `DockConfig.pre_allowed`（既定は読むことと git の状態だけ）．

## Python 以外のアプリ

画面の部品は言語を問わない．サーバー側は今のところ Python だけで，
いずれ同じ `Chat` を使う単独のサーバー（別のポートで動かす）を足す予定．そのときは別オリジンになるので，合言葉による認証が別に要る．

## ライセンス

MIT（LICENSE）
