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

入れ方は下の「運用」（submodule）を参照．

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

属性・メソッドの一覧は `dock.js` の頭にある．欄の幅は左の縁をドラッグで変えられる（storage-key ごとに覚える．ダブルクリックで元に戻す）．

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
- Claude は「回収」でコメントを指示ごとに**タスク**に束ねる（`python -m claude_dock.comments <ファイル> task "<指示>" --refs id,id`）．
  直したら `review <タスク> --note "<したこと>"`．確かめたいことは指示を「質問：」で始める
- 状態：未対応 → 確認待ち（Claude が応えた・直した）→ 対応済（人がチェック）．人が返事を書くと未対応に戻る．タスクを対応済にすると束ねたコメントも対応済
- 「タスク n」でタスクシート（左の一覧）．`<claude-comments tasks="cards">`（または `both`）で束ねたコメントの所に札も浮かべる（図向け）
- `data-comment-points` を付けた要素（図・PDF のページ）では，押した場所を指すコメント（ピン）になる．
- `data-comment-points` を付けた要素があるページでは「ペン」が出て，その上をなぞって手書きのコメントを付けられる（指・マウス・ペン．色は 4 色）．線は `anchor: {kind: "pen", color, strokes: [[[x, y], …], …]}`（要素の中の割合）．`<img>` なら `anchor.image` にその src．
  エディタの本文などは，アプリが `compose({key, quote, start})` を呼ぶ
- 外から招いた人にコメントだけ許すときは `handle_get(..., allow_comment=...)`

## アプリどうしの会話

```python
CONFIG = DockConfig(cwd=REPO, ..., peer_name="論文")  # ほかのアプリはこの名前で頼む
register(CONFIG, port)  # サーバーを起動したときに一覧に載せる（claude_dock.httpserver.register）
```

- 同じ PC で動いているアプリは `~/.cache/claude-dock/apps/<名前>.json`（本人だけ読める）に名前・URL・合言葉を載せる
- 各アプリの Claude は道具 `mcp__apps__list_apps`・`mcp__apps__ask_app(app, text)` を持つ．頼むと相手の会話に発言として入り，
  相手が終えるまで（最大 10 分）待って，相手の最後の返事が結果になる．間に合わなければ，後から結果が会話に届く
- 両方の欄にやりとり（→ 頼んだこと，← 頼み・結果）が出る．頼まれた側が利用者と話している最中なら，終わるまで待つ
- 頼みの往復は 2 段まで．相手の答えを待っている最中に，その相手から頼まれたら断る（待ち合って止まらないように）
- 受け口（`/claude-dock/api/peer`・`/peer-result`）はこの PC から，合言葉が合うときだけ受ける
- 利用者は欄の入力で `@アプリ名 …` と書くと，そのアプリの Claude に直接話しかけられる（「@」で候補が出る）．
  返事はアプリ名と色の付いた吹き出しで出る．相手の欄にも「〜の欄から（利用者）」として出る
- ほかのアプリからの返事・結果の「経過」で，相手の Claude がその件でしたこと（発言と使った道具）を相手から取り寄せて見られる
- @ で話しかけたやりとりは，このアプリの Claude の会話には入らない（アプリを起動し直すと欄から消える．相手の会話には残る）
- ほかの PC（Tailscale）のアプリにも頼める．`~/.config/claude-dock/remotes.json` に
  `{"remotes": ["http://<ほかの PC の Tailscale の名前>:<そこで動いているどれか一つのアプリのポート>"]}`
  （または環境変数 `CLAUDE_DOCK_REMOTES` にカンマ区切り）を書くと，その PC のアプリが「名前@ホスト」として一覧に出る．
  一覧（`GET /claude-dock/api/peer-apps`）と頼みは，この PC か同じ Tailscale の利用者の端末（`tailscale whois`）からだけ受ける．
  結果は頼みに添えた返し先へ返すので，片方の PC に書くだけで往復できる．相手のアプリは Tailscale から届くアドレスで待ち受けていること
- 名簿：`~/.config/claude-dock/directory.json` に `{"apps": {"<登録名>": {"call": "呼び方", "old": ["前の呼び方"], "allow": true}}}` と書くと，
  呼び方と，呼んでよいアプリを 1 か所で決められる（`claude_dock.directory`．起動し直さなくても効く）．名簿があるときは，`allow` が true のアプリだけを呼べる．
  隣の `icons.json`（登録名 → data: の URL）にアイコンがあれば，吹き出しとブラウザのタブの両方に使う．書くのはアプリのハブ（app-hub）
- 中継の相手：claude-dock の外にいる相手（ほかのエージェントなど）も，命令を一つ書けば一覧に出て，@ や ask_app で頼める．
  `~/.config/claude-dock/relays.json`（または環境変数 `CLAUDE_DOCK_RELAYS` にその場所）に
  `{"relays": [{"name": "相手", "command": ["python", "/path/to/relay.py"], "note": "相手の説明"}]}` と書く．
  命令は標準入力に `{"from", "id", "text", "url"}` の JSON を受けて相手に渡し，標準出力に短い知らせを書いて 0 で終える．待たない．
  相手は結果を後から頼んだアプリの `POST /claude-dock/api/peer-result`（`{"from": 相手, "id", "text"}`，合言葉つき）に返す．
  利用者が欄で「@相手 …」と書くと，相手にはそのまま送らず，この欄の Claude が会話の文脈をまとめて渡す（相手はこの会話を見られないので）
- 見本：`examples/demo.py --peer 見本A --cwd <場所> --port 8791` と `--peer 見本B ... --port 8792` を立て，見本A に「見本B に〜と頼んで」

## 運用：各リポジトリに submodule として入れる

```sh
git submodule add https://github.com/AmaneYamaguchi/claude-dock external/claude-dock
```

```toml
# pyproject.toml（pixi）
[tool.pixi.pypi-dependencies]
claude-dock = { path = "external/claude-dock", editable = true }
```

取り出すときは `git clone --recursive`（取り出し済みなら `git submodule update --init`）．

**使う側のリポジトリで claude-dock を直すときは，submodule の中で必ずブランチを切る**（main に直に積まない）．
複数のリポジトリが同じ claude-dock を使うので，あるアプリの都合の変更が，ほかのアプリに確かめないまま入らないようにするため．

1. submodule の中で `git switch -c <使う側のリポジトリ名>/<内容>`（例：`tat/comment-labels`）
   （取り出した直後の submodule はブランチに乗っていないので，そのまま直すとコミットが宙に浮く）
2. 直して，submodule の中でコミットし，そのブランチを push する
3. 外側のリポジトリで，submodule の版（どのコミットを使うか）をコミットする（ブランチのコミットを指したままでよい）
4. ほかのアプリでも問題ないと確かめてから，claude-dock の main に取り込む（Pull Request）
5. ほかのリポジトリは `git submodule update --remote external/claude-dock` で main の新しい版を取り込み，その版をコミットする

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
