// <claude-dock>：アプリの画面の中で Claude Code と話す欄（tat app の shell.html から切り出した，2026-12-03）．
//
//   <script type="module" src="/claude-dock/dock.js"></script>
//   <claude-dock launcher></claude-dock>
//
// 属性
//   overlay       右下に浮かべ，背景を透かして下の画面が見えるようにする（広い盤・図の上など）．付けなければ普通の箱（右の欄など）
//   launcher      閉じている間，右下に丸い Claude のボタンを出す（アプリに自前の開くボタンが無いとき）
//   api           サーバーの道（既定 /api/chat）
//   storage-key   localStorage の名前の頭（既定 claude-dock）．開いているか・送った発言の履歴を覚える
//   readonly      読むだけ（前の会話を選んで読める．送る・切り替えるはできない）
//   no-slash      「/」で入力欄へ移る機能を切る
//   placeholder   入力欄の空のときの文（既定はキーの説明．キーボードの無い端末では「Claude への発言」）
// 会話の扱い：アプリで始めた会話だけを続ける．ターミナルなどの会話は読むだけで，「写して続ける」を押したときだけ写しを作る
// プロパティ・メソッド
//   dock.context = "書き起こし" か () => "…"   送るときに添える，開いているページの知らせ
//   dock.open() / close() / toggle()           開いた・閉じたら "dock-toggle"（detail.open）を出す
//   dock.ask("…")                              開いて送る（アプリの中のボタンから頼むとき）
//   dock.watchKeys(document)                   その文書で「/」を押すと欄を開いて入力欄へ移る（自分の document は自動．
//                                              同じオリジンの iframe の中の文書は，アプリが読み込んだときに渡す）
// 幅：欄の左の縁をドラッグで変えられる（storage-key ごとに覚える．縁をダブルクリックで元に戻す）
// サイドモード（overlay のとき）：上の縁を --dock-side-top（アプリの上段の下の縁）まで引き上げるか，上段の「⇥」で，浮かぶ窓をやめて右にそろえる（本文と重ねない）．
//   もう一度「⇥」か，上の縁を下へ引くと浮かぶ窓に戻る（storage-key ごとに覚える）．上端の位置は --dock-side-top（既定 0）．
//   そのあいだ <html> に --claude-dock-side（欄の幅．それ以外は 0px）を置き，"dock-layout"（detail: {side, width}）を出す．
//   アプリは .main { margin-right: var(--claude-dock-side, 0px) } のようにして本文を欄の左に収める
// 見た目は CSS で外から変えられる（claude-dock { --dock-width: 360px } など）．色は --dock-accent ほか（下の :host）

const LOGO = `<svg viewBox="0 0 24 24" fill="#D97757"><path d="m4.7144 15.9555 4.7174-2.6471.079-.2307-.079-.1275h-.2307l-.7893-.0486-2.6956-.0729-2.3375-.0971-2.2646-.1214-.5707-.1215-.5343-.7042.0546-.3522.4797-.3218.686.0608 1.5179.1032 2.2767.1578 1.6514.0972 2.4468.255h.3886l.0546-.1579-.1336-.0971-.1032-.0972L6.973 9.8356l-2.55-1.6879-1.3356-.9714-.7225-.4918-.3643-.4614-.1578-1.0078.6557-.7225.8803.0607.2246.0607.8925.686 1.9064 1.4754 2.4893 1.8336.3643.3035.1457-.1032.0182-.0728-.164-.2733-1.3539-2.4467-1.445-2.4893-.6435-1.032-.17-.6194c-.0607-.255-.1032-.4674-.1032-.7285L6.287.1335 6.6997 0l.9957.1336.419.3642.6192 1.4147 1.0018 2.2282 1.5543 3.0296.4553.8985.2429.8318.091.255h.1579v-.1457l.1275-1.706.2368-2.0947.2307-2.6957.0789-.7589.3764-.9107.7468-.4918.5828.2793.4797.686-.0668.4433-.2853 1.8517-.5586 2.9021-.3643 1.9429h.2125l.2429-.2429.9835-1.3053 1.6514-2.0643.7286-.8196.85-.9046.5464-.4311h1.0321l.759 1.1293-.34 1.1657-1.0625 1.3478-.8804 1.1414-1.2628 1.7-.7893 1.36.0729.1093.1882-.0183 2.8535-.607 1.5421-.2794 1.8396-.3157.8318.3886.091.3946-.3278.8075-1.967.4857-2.3072.4614-3.4364.8136-.0425.0304.0486.0607 1.5482.1457.6618.0364h1.621l3.0175.2247.7892.522.4736.6376-.079.4857-1.2142.6193-1.6393-.3886-3.825-.9107-1.3113-.3279h-.1822v.1093l1.0929 1.0686 2.0035 1.8092 2.5075 2.3314.1275.5768-.3218.4554-.34-.0486-2.2039-1.6575-.85-.7468-1.9246-1.621h-.1275v.17l.4432.6496 2.3436 3.5214.1214 1.0807-.17.3521-.6071.2125-.6679-.1214-1.3721-1.9246L14.38 17.959l-1.1414-1.9428-.1397.079-.674 7.2552-.3156.3703-.7286.2793-.6071-.4614-.3218-.7468.3218-1.4753.3886-1.9246.3157-1.53.2853-1.9004.17-.6314-.0121-.0425-.1397.0182-1.4328 1.9672-2.1796 2.9446-1.7243 1.8456-.4128.164-.7164-.3704.0667-.6618.4008-.5889 2.386-3.0357 1.4389-1.882.929-1.0868-.0062-.1579h-.0546l-6.3385 4.1164-1.1293.1457-.4857-.4554.0608-.7467.2307-.2429 1.9064-1.3114Z"/></svg>`;
// 画像を，長い辺 1568px まで縮めて base64 にする（小さい PNG・GIF・WebP はそのまま）．欄に出す見本（長い辺 160px）も作る
async function shrinkImage(file) {
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise((ok, ng) => { const i = new Image(); i.onload = () => ok(i); i.onerror = ng; i.src = url; });
    const w = img.naturalWidth, h = img.naturalHeight, LONG = 1568;
    const draw = (max, type, q) => {
      const k = Math.min(1, max / Math.max(w, h)), c = document.createElement("canvas");
      c.width = Math.max(1, Math.round(w * k)); c.height = Math.max(1, Math.round(h * k));
      const g = c.getContext("2d");
      if (type === "image/jpeg") { g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); }
      g.drawImage(img, 0, 0, c.width, c.height);
      return c.toDataURL(type, q);
    };
    const thumb = draw(160, "image/jpeg", 0.7);
    let dataUrl;
    if (Math.max(w, h) <= LONG && file.size < 3.5 * 1024 * 1024 && file.type !== "image/jpeg") {
      dataUrl = await new Promise((ok, ng) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = ng; r.readAsDataURL(file); });
    } else {
      dataUrl = draw(LONG, file.type === "image/png" && Math.max(w, h) <= LONG * 1.5 ? "image/png" : "image/jpeg", 0.9);
    }
    const [head, data] = dataUrl.split(",", 2);
    return { media_type: head.slice(5).split(";")[0], data, thumb };
  } finally { URL.revokeObjectURL(url); }
}

const CLIP = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48"/></svg>`;
const SEND = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 2 11 13"/><path d="M22 2 15 22l-4-9-9-4z"/></svg>`;
const T = {
  restartAsk: "アプリ（サーバー）を再起動しますか？　Claude が応答中の場合は，応答の完了後に再起動します", restarting: "再起動中…",
  upd: (u) => `claude-dock の更新があります（${u.where}：${u.subject}）`, updAsk: "更新する", updLater: "後で",
  updPrompt: (u) => `claude-dock の新しい版（${u.where}：${u.subject}，${u.rev.slice(0, 7)}）があります．このアプリが使っている claude-dock（submodule など）を新しい main に合わせて．作業中のブランチや未コミットの変更があれば壊さないように進め，迷えば確かめて．合わせたら外側のリポジトリで submodule の版をコミットし，アプリの再起動が要ることを伝えて`,
  connecting: "接続中…", thinking: "処理中…", waiting: "待機中", fresh: "新規チャット",
  waitPerm: "許可待ち（上のボタンで選択してください）", reconnect: "再接続中…",
  denied: "この端末からは利用できません", deniedMsg: "Claude の欄は，この PC または Tailscale で接続した端末からのみ利用できます．",
  noServer: "サーバーに接続できませんでした．", sendFail: (s) => `送信に失敗しました（${s}）`, cut: "応答が中断されました",
  pick: "チャット履歴", appGroup: "このアプリのチャット", termGroup: "他のチャット（閲覧のみ）",
  viewing: "他のチャットを閲覧中（ここからは送信できません）", copy: "複製して続ける", back: "戻る",
  attTitle: "画像を添付（入力欄への貼り付け・ドロップでも添付できます）", attRemove: "削除", attImage: "［画像］",
  copyTitle: "このチャットを複製し，このアプリのチャットとして続ける（元のチャットは変更されません）", readonly: "この PC で行われたチャットを閲覧できます（送信はできません）",
  readonlyNow: "閲覧のみ（送信はできません）", readFail: "読み込みに失敗しました", loading: "読み込み中…",
  perm: "権限の確認", allow: "許可", always: "常に許可", deny: "拒否", modeLabel: "権限：",
  answered: { allow: "許可済み", always: "常に許可に設定", deny: "拒否済み" },
  peerOut: (a) => `→ 「${a}」への依頼`, peerIn: (a) => `← 「${a}」からの依頼`, peerBack: (a) => `← 「${a}」からの結果`,
  noApps: "連携できるアプリがありません", noMatch: "該当するアプリがありません",
  noSkills: "該当するスキル・コマンドがありません", scope: { project: "プロジェクト", user: "ユーザー", plugin: "プラグイン" },
  selfMark: "（このチャット）", selfTitle: "このチャットの Claude に送信（通常の送信と同じ）",
  peerInUser: (a) => `← 「${a}」のチャットから（ユーザー）`, trace: "作業ログ", traceTitle: "相手のアプリの Claude がこの依頼で行ったこと（発言と使用したツール）を表示",
  traceNone: "作業ログがありません（相手のチャットが切り替わったか，まだ完了していません）", traceLoading: "読み込み中…",
  placeholder: "/ で入力　Enter で送信　Shift+Enter で改行",  // キーボードのある端末
  placeholderTouch: "メッセージを入力",  // スマホ・タブレット（キーの説明は使えない）
};

const STYLE = `
:host {
  --dock-bg: #ffffff; --dock-fg: #1f2328; --dock-muted: #6b7280; --dock-line: #e2e2de; --dock-bar: #efefeb;
  --dock-accent: #d97757; --dock-bubble: #f3f4f6; --dock-width: 420px;
  position: relative; display: flex; flex-direction: column; width: var(--dock-width); flex: none; min-height: 0;
  border-left: 1px solid var(--dock-line); background: var(--dock-bg); color: var(--dock-fg);
  font-family: system-ui, "Hiragino Sans", "Noto Sans JP", sans-serif; font-size: 14px; box-sizing: border-box;
}
:host(:not([open])) { display: none; }
:host(:not([open])[launcher]) { display: block; position: fixed; right: 16px; bottom: 16px; width: auto; border: 0; background: none; z-index: 20; }
:host(:not([open])) .panel { display: none; }
:host([open]) .launch { display: none; }
* { box-sizing: border-box; }
.panel { display: flex; flex-direction: column; flex: 1; min-height: 0; }
.launch { width: 48px; height: 48px; border-radius: 50%; padding: 0; display: flex; align-items: center; justify-content: center;
  background: #fff; border: 1px solid var(--dock-line); box-shadow: 0 4px 14px rgba(0,0,0,.18); }
.launch svg { width: 26px; height: 26px; }
button { font: inherit; cursor: pointer; border: 1px solid var(--dock-line); background: var(--dock-bg); color: inherit; border-radius: 4px; padding: 2px 0; }
button:hover { background: #f0f0ec; }
button:disabled { cursor: default; opacity: .4; background: var(--dock-bg); }
[hidden] { display: none !important; }
.bar { position: relative; display: flex; gap: 4px; align-items: center; padding: 6px 40px 6px 8px; border-bottom: 1px solid var(--dock-line); background: var(--dock-bar); flex-wrap: wrap; }
.bar .mode { display: inline-flex; align-items: center; gap: 3px; font-size: 12px; white-space: nowrap; cursor: pointer; user-select: none; }
.bar button { width: 4.5em; font-size: 13px; }
.bar select { font: inherit; font-size: 12px; }
.bar .sess { width: 9em; }
.bar .grow { flex: 1; }
.bar .x { position: absolute; top: 6px; right: 8px; width: 26px; height: 24px; padding: 0; line-height: 1; }  /* いつも右上 */
.bar .x { background: #c62828; color: #fff; border-color: #c62828; font-weight: 700; }  /* 閉じるは赤地に白 */
.bar .x:hover { background: #a31f1f; border-color: #a31f1f; }
/* ターミナルなどの会話を読んでいる間の帯 */
.view { display: flex; gap: 6px; align-items: center; padding: 5px 8px; background: #fffbeb; border-bottom: 1px solid #f59e0b; font-size: 12px; color: #92400e; }
.view span { flex: 1; }
.view button { width: 7.5em; font-size: 12px; }
/* Claude の今の様子は入力欄のすぐ上に */
.upd { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin: 6px 8px 0; padding: 6px 8px; border-radius: 8px; font-size: 12px;
  background: color-mix(in srgb, #0d99ff 10%, var(--dock-bg, white)); border: 1px solid color-mix(in srgb, #0d99ff 40%, transparent); }
.upd[hidden] { display: none; }
.upd span { flex: 1; min-width: 10em; }
.upd button { font-size: 12px; padding: 1px 8px; border-radius: 6px; }
.stat { padding: 3px 10px 0; color: var(--dock-muted); font-size: 12px; min-height: 1.4em; }
.stat.busy::before { content: ""; display: inline-block; width: 7px; height: 7px; margin-right: 6px; border-radius: 50%;
  background: var(--dock-accent); vertical-align: 1px; animation: pulse 1s ease-in-out infinite alternate; }
@keyframes pulse { from { opacity: .25; } to { opacity: 1; } }
/* 止めるボタンは直前の自分の発言の左下に（返事を作っている間だけ） */
.log .u { position: relative; }
.stop { position: absolute; left: -34px; bottom: 0; width: 26px; height: 26px; padding: 0; border-radius: 50%;
  display: flex; align-items: center; justify-content: center; background: #fff; color: #b91c1c; border-color: #fca5a5; }
.stop:hover { background: #fee2e2; }
.stop svg { width: 11px; height: 11px; }
.log { flex: 1; overflow-x: hidden; overflow-y: auto; overscroll-behavior-x: none; padding: 10px; display: flex; flex-direction: column; gap: 8px; }
/* 横にはみ出す中身（表・長い URL・コード）は欄を横に動かさず，その要素の中だけで収める */
.log > * { min-width: 0; }
.log table { display: block; max-width: 100%; overflow-x: auto; }
.log img, .log video { max-width: 100%; height: auto; }
.log .u { align-self: flex-end; background: #1f2328; color: #fff; border-radius: 10px 10px 2px 10px; padding: 6px 10px; max-width: 88%; white-space: pre-wrap; overflow-wrap: anywhere; }
.log .a { background: var(--dock-bubble); border-radius: 10px 10px 10px 2px; padding: 6px 10px; max-width: 96%; overflow-wrap: anywhere; line-height: 1.55; }
.log .a p { margin: 0 0 6px; } .log .a p:last-child { margin: 0; }
.log .a ul, .log .a ol { margin: 2px 0 6px; padding-left: 1.3em; }
.log .a li > ul, .log .a li > ol { margin: 1px 0 2px; padding-left: 1.1em; }
.log .a li > ul { list-style: circle; }
.log .a a { color: #2563eb; text-decoration: underline; }
.log .a h4 { margin: 6px 0 4px; font-size: 1em; }
.log .a blockquote { margin: 4px 0 6px; padding: 2px 0 2px 10px; border-left: 3px solid color-mix(in srgb, var(--dock-accent) 45%, white); color: #374151; }
.log .a blockquote p { margin: 2px 0; }
.log .a code { background: #e5e7eb; border-radius: 3px; padding: 0 3px; font-size: 0.92em; }
.log .a pre { background: #e5e7eb; padding: 6px; border-radius: 4px; overflow: auto; white-space: pre-wrap; }
.log .a .codeblk { position: relative; }
.log .a .codeblk .cpy { position: absolute; top: 4px; right: 4px; font-size: 11px; padding: 1px 8px; border: 1px solid #c4c4c4; border-radius: 6px; background: #fff; color: #374151; cursor: pointer; opacity: .85; }
.log .a .codeblk .cpy:hover { opacity: 1; border-color: #9ca3af; }
.log .a .codeblk .cpy.done { color: #15803d; border-color: #86efac; }
.log .a table { border-collapse: collapse; font-size: 0.92em; margin: 4px 0; }
.log .a td, .log .a th { border: 1px solid #d1d5db; padding: 2px 5px; vertical-align: top; }
.log .t { color: var(--dock-muted); font-size: 12px; overflow-wrap: anywhere; }
.log .n { color: #92400e; font-size: 12px; }
.log .e { color: #b91c1c; font-size: 12px; }
/* 吹き出しの行：左上にアプリのアイコン（どの吹き出しにも出す．長い吹き出しを読み進めても欄の上端に残る） */
.log .row { display: flex; gap: 6px; align-items: flex-start; align-self: flex-start; max-width: 100%; min-width: 0; }
.log .row > :not(.av) { min-width: 0; max-width: calc(100% - 32px); align-self: auto; }
.log .row .av img { width: 100%; height: 100%; object-fit: contain; border-radius: inherit; display: block; }
.log .row .av { flex: none; width: 26px; height: 26px; border-radius: 6px; color: #fff; font-size: 11px; font-weight: 700; letter-spacing: -.02em;
  display: flex; align-items: center; justify-content: center; font-family: Georgia, "Times New Roman", serif; margin-top: 1px;
  align-self: flex-start; position: sticky; top: 0; z-index: 1; }
.log .row .peer.out { align-self: auto; }
/* @ で話しかけたほかのアプリ：宛先の札，相手の返事の吹き出し（色はアプリごと），候補の一覧 */
.log .u .to { display: inline-block; margin-right: 6px; padding: 0 6px; border-radius: 8px; font-size: 12px; background: color-mix(in srgb, var(--c) 22%, white); color: color-mix(in srgb, var(--c) 70%, black); }
.log .other { align-self: flex-start; max-width: 96%; border-radius: 10px 10px 10px 2px; padding: 6px 10px; line-height: 1.55; overflow-wrap: anywhere;
  background: color-mix(in srgb, var(--c) 8%, white); border: 1px solid color-mix(in srgb, var(--c) 35%, white); }
.log .other > .h { font-size: 12px; font-weight: 600; color: color-mix(in srgb, var(--c) 80%, black); margin-bottom: 2px; }
.log .other p { margin: 0 0 6px; } .log .other p:last-child { margin: 0; }
.trace { margin-top: 4px; font-size: 11px; padding: 0 8px; border-radius: 10px; color: var(--dock-muted); }
.tracebox { margin-top: 6px; padding: 6px 8px; border-left: 2px solid #d6d6d0; font-size: 12px; color: #374151; background: rgba(255,255,255,.6); }
.tracebox .tl { color: var(--dock-muted); }
.tracebox p { margin: 0 0 4px; }
.mention { display: flex; flex-wrap: wrap; gap: 4px; padding: 4px 8px 0; }
.mention button { padding: 1px 8px; border-radius: 10px; font-size: 12px; background: color-mix(in srgb, var(--c) 12%, white);
  border-color: color-mix(in srgb, var(--c) 45%, white); color: color-mix(in srgb, var(--c) 75%, black); }
.mention button.on { outline: 2px solid var(--c); }
.mention .none { color: var(--dock-muted); font-size: 12px; }
.mention.slash { flex-direction: column; flex-wrap: nowrap; max-height: 15em; overflow-y: auto; gap: 0; margin: 0 8px; padding: 4px 0;
  border: 1px solid var(--dock-line); border-radius: 8px; background: var(--dock-bg); box-shadow: 0 2px 8px rgba(0,0,0,.08); }
.mention.slash button { flex: none; display: flex; align-items: baseline; gap: 10px; width: 100%; text-align: left; border: 0; border-radius: 0; outline: 0;
  padding: 3px 10px; background: none; font-size: 12.5px; white-space: nowrap; overflow: hidden; cursor: pointer; }
.mention.slash button.on { outline: 0; background: color-mix(in srgb, var(--dock-accent) 14%, white); }
.mention.slash button .n { flex: none; color: var(--dock-fg); font-weight: 600; }
.mention.slash button .d { min-width: 0; overflow: hidden; text-overflow: ellipsis; color: var(--dock-muted); font-size: 11.5px; }
/* ほかのアプリとのやりとり（→ 頼んだこと，← 頼まれたこと・結果） */
.log .peer { border: 1px solid #c4b5fd; background: #f5f3ff; border-radius: 8px; padding: 6px 10px; font-size: 13px; overflow-wrap: anywhere; line-height: 1.5; }
.log .peer.out { align-self: flex-end; max-width: 92%; border-color: #a5b4fc; background: #eef2ff; }
.log .peer .h { color: #6d28d9; font-size: 12px; font-weight: 600; margin-bottom: 2px; }
.log .peer.out .h { color: #4338ca; }
.log .peer p { margin: 0 0 4px; } .log .peer p:last-child { margin: 0; }
.log .p { border: 1px solid #f59e0b; background: #fffbeb; border-radius: 8px; padding: 8px; font-size: 13px; }
.log .p pre { margin: 4px 0; white-space: pre-wrap; overflow-wrap: anywhere; font-size: 12px; max-height: 12em; overflow: auto; }
.log .p .btns { display: flex; gap: 6px; margin-top: 6px; }
.log .p .btns button { width: 7em; }
.in { display: flex; gap: 6px; padding: 4px 8px 8px; align-items: flex-end; }
/* 入力欄は中身に合わせて伸び縮みする（上限は欄の高さの 4 割．#fit） */
.in textarea { flex: 1; font: inherit; color: inherit; resize: none; overflow-y: hidden; min-height: 4.2em; padding: 6px; border: 1px solid var(--dock-line); border-radius: 6px; }
.in button { width: 42px; height: 38px; padding: 0; background: #1f2328; color: #fff; border-color: #1f2328; display: flex; align-items: center; justify-content: center; }
.in button:hover { background: #374151; }
/* 画像を添える（貼る・落とす・📎で選ぶ．2026-12-24） */
.in button.att { width: 34px; background: transparent; color: var(--dock-muted); border-color: var(--dock-line); }
.in button.att:hover { background: rgba(0,0,0,.05); color: var(--dock-fg); }
.atts { display: flex; flex-wrap: wrap; gap: 6px; padding: 4px 8px 0; }
.atts[hidden] { display: none; }
.atts .a { position: relative; width: 56px; height: 56px; border: 1px solid var(--dock-line); border-radius: 6px; overflow: hidden; background: #fff; }
.atts .a img { width: 100%; height: 100%; object-fit: cover; display: block; }
.atts .a button { position: absolute; top: 1px; right: 1px; width: 18px; height: 18px; padding: 0; border-radius: 50%; border: 0; background: rgba(0,0,0,.6); color: #fff; font-size: 12px; line-height: 18px; cursor: pointer; }
.atts .a.busy::after { content: "…"; position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; background: rgba(255,255,255,.7); }
:host(.dragover) .panel { outline: 2px dashed #6b7280; outline-offset: -6px; }
.log .u .imgs { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }
.log .u .imgs img { max-width: 120px; max-height: 120px; border-radius: 4px; display: block; }
.log .u .imgs .noimg { font-size: 12px; opacity: .8; }
.in button svg { width: 18px; height: 18px; }
.log.replay { overflow: hidden; }
/* 残っている会話を流し込んで一番下まで送る間は，欄全体を薄くして操作できないことを示す */
:host(.replay)::after { content: attr(data-loading); position: absolute; inset: 0; z-index: 30; display: flex; align-items: center; justify-content: center;
  background: rgba(247,247,245,.7); color: var(--dock-muted); font-size: 13px; cursor: progress; }
/* 左の縁：ドラッグで幅を変える */
.grip { display: none; position: absolute; left: 0; top: 0; bottom: 0; width: 6px; z-index: 25; cursor: col-resize; touch-action: none; }
:host([open]) .grip { display: block; }
.vgrip { display: none; position: absolute; left: 0; right: 0; top: 0; height: 6px; z-index: 26; cursor: row-resize; touch-action: none; }
:host([overlay][open]) .vgrip { display: block; }
.vgrip:hover, .vgrip.drag { background: color-mix(in srgb, var(--dock-accent) 40%, transparent); }
.grip:hover, .grip.drag { background: color-mix(in srgb, var(--dock-accent) 40%, transparent); }
:host(.resizing) { user-select: none; }
/* 重ねるとき：右下に浮かべ，背景を半透明にして下の画面が透けて見えるようにする */
:host([overlay][open]) { position: fixed; right: 12px; bottom: 12px; height: var(--dock-height, min(72vh, 680px)); z-index: 10;
  border: 1px solid rgba(0,0,0,.12); border-radius: 12px; overflow: hidden; background: rgba(255,255,255,.3);
  -webkit-backdrop-filter: blur(1.5px); backdrop-filter: blur(1.5px); box-shadow: 0 6px 24px rgba(0,0,0,.14); }
:host([overlay]) .bar { background: rgba(239,239,235,.45); }
:host([overlay]) .in textarea { background: rgba(255,255,255,.8); }
:host([overlay]) .log .a { background: rgba(243,244,246,.82); }
/* サイドモード：右にそろえて上から下まで（本文と重ねないので透かさない） */
@media (min-width: 761px) {
  :host([overlay][open][side]) { top: var(--dock-side-top, 0px); right: 0; bottom: 0; height: auto; border: 0; border-left: 1px solid var(--dock-line);
    border-radius: 0; box-shadow: none; background: var(--dock-bg); -webkit-backdrop-filter: none; backdrop-filter: none; }
  :host([side]) .bar { background: var(--dock-bar); }
  :host([side]) .in textarea { background: #fff; }
  :host([side]) .log .a { background: var(--dock-bubble); }
}
.bar .side { position: absolute; top: 6px; right: 38px; width: 26px; height: 24px; padding: 0; line-height: 1; display: none; }
:host([overlay]) .bar .side { display: block; }
:host([side]) .bar .side { background: var(--dock-bar); border-color: var(--dock-accent); color: var(--dock-accent); }
:host([overlay]) .bar { padding-right: 70px; }
/* 狭い画面：下から出る板にする */
@media (max-width: 760px) {
  .bar .side { display: none !important; }
  :host([overlay]) .bar { padding-right: 40px; }
  :host([open]), :host([overlay][open]) { position: fixed; inset: auto 0 0 0; height: 70vh; width: auto; z-index: 20; border: 0; border-radius: 0;
    border-top: 2px solid #1f2328; box-shadow: 0 -4px 16px rgba(0,0,0,.15); background: var(--dock-bg); backdrop-filter: none; }
  :host([open]) .grip { display: none; }
  .bar .x, .bar .rs { width: 44px; height: 40px; font-size: 22px; }  /* 指で押しやすく（2026-12-13） */
  /* 吹き出しの横幅を揃え，はみ出させない．入力欄は 16px 以上にして，iPhone が触ったときに拡大しないように（2026-12-13） */
  :host([open]) { touch-action: pan-y; }
  .log { overflow-x: hidden; }
  .log .u, .log .a, .log .other, .log .peer, .log .t { width: 100%; max-width: 100%; box-sizing: border-box; }
  .log .row { width: 100%; } .log .row > :not(.av) { flex: 1; }
  .log .a table { display: block; overflow-x: auto; max-width: 100%; }
  .log .a pre { max-width: 100%; box-sizing: border-box; }
  textarea, input, select { font-size: 16px !important; }
}
/* タッチの端末：iOS は 16px 未満の入力欄に触れると拡大するので，入力欄だけ 16px に */
@media (hover: none) and (pointer: coarse) {
  textarea, input, select { font-size: 16px !important; }
}
`;

// メンション：「@」の前が文の先頭・空白・英数字以外（日本語の直後でもよい．メールアドレスの「@」は除く）
const MENTION_AT = /(?:^|[^A-Za-z0-9._%+-])@([^\s@]*)$/;
const SLASH_AT = /^\s*\/([^\s\/]*)$/;  // 入力欄の頭の「/名前」（スキル・コマンド）
const MENTION_ALL = /(?:^|[^A-Za-z0-9._%+-])@([^\s@]+)/g;
// アプリの名前から色相（同じアプリはいつも同じ色）
const hue = (name) => [...String(name)].reduce((h, c) => (h * 31 + c.codePointAt(0)) % 360, 7);
// 経過の中の道具の使い方を短く（ファイル名や命令の頭）
const toolHint = (x) => { const v = x && (x.file_path || x.command || x.pattern || x.app); return v ? `：${String(v).slice(0, 80).replace(/[<>&"]/g, "")}` : ""; };

const escH = (t) => String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// http(s) の URL をリンクにする（ほかは文字のまま）．URL は ASCII のみ，末尾の句読点・閉じ括弧（対のないもの）は含めない
// [文字](/ページ) の形の同じサイトの中のリンクは，同じタブで開く
const LINK = /\[([^\]\n]+)\]\((https?:\/\/[^\s()<>"]+|\/(?!\/)[^\s()<>"]*)\)|(https?:\/\/[^\s<>"`*\x00-\x20\x7f-\uffff]*[^\s<>"'`*.,;:!?)\]}\x00-\x20\x7f-\uffff])/g;
const aTag = (url, label) => url.startsWith("/") ? `<a href="${escH(url)}">${label}</a>`
  : `<a href="${escH(url)}" target="_blank" rel="noopener noreferrer">${label}</a>`;
// 文字をクリップボードへ．http で開いた画面（Tailscale など）では clipboard API が使えないので，昔のやり方に落とす
async function copyText(t) {
  try { await navigator.clipboard.writeText(t); return true; } catch { /* 下へ */ }
  const ta = document.createElement("textarea");
  ta.value = t; ta.setAttribute("readonly", ""); ta.style.cssText = "position:fixed;top:-1000px;opacity:0";
  document.body.append(ta); ta.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch { ok = false; }
  ta.remove();
  return ok;
}

function linkify(t) {
  let h = "", last = 0;
  for (const m of t.matchAll(LINK)) {
    h += escH(t.slice(last, m.index));
    let end = m.index + m[0].length, url = m[3];
    if (url && t[end] === ")" && url.split("(").length > url.split(")").length) { url += ")"; end++; }  // https://…/a_(b) の閉じ括弧
    h += m[2] ? aTag(m[2], escH(m[1])) : aTag(url, escH(url));
    last = end;
  }
  return h + escH(t.slice(last));
}

// 返事の Markdown を軽く整える（見出し・箇条書き・引用・表・コード・太字）
export function md(text) {
  const out = [];
  const lines = String(text).split("\n");
  let i = 0;
  // 行内: `コード` はそのまま，[文字](URL) と裸の URL は新しいタブで開くリンクに，**太字**
  const inl = (t) => String(t).split(/(`[^`]+`)/).map((seg, k) => k % 2 ? `<code>${escH(seg.slice(1, -1))}</code>`
    : linkify(seg).replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")).join("");
  while (i < lines.length) {
    const l = lines[i];
    if (l.startsWith("```")) {
      const buf = [];
      for (i++; i < lines.length && !lines[i].startsWith("```"); i++) buf.push(lines[i]);
      // コードの塊にはコピーのボタンを付ける（そのまま貼れるように．2026-12-09）
      out.push(`<div class="codeblk"><button type="button" class="cpy" title="この塊をコピー">コピー</button><pre>${escH(buf.join("\n"))}</pre></div>`); i++; continue;
    }
    if (/^\s*\|/.test(l)) {
      const rows = [];
      for (; i < lines.length && /^\s*\|/.test(lines[i]); i++) if (!/^\s*\|[\s|:-]+\|\s*$/.test(lines[i])) rows.push(lines[i]);
      out.push("<table>" + rows.map((r) => "<tr>" + r.trim().replace(/^\||\|$/g, "").split("|").map((c) => `<td>${inl(c.trim())}</td>`).join("") + "</tr>").join("") + "</table>");
      continue;
    }
    if (/^\s*([-*]|\d+\.)\s+/.test(l)) {  // 箇条書き．字下げで入れ子にする（深い行は直前の項目の中へ）
      // 字下げした続きの行は直前の項目の中へ．項目の間の空行では一覧を切らない（番号が 1. に戻らないように）
      const LI = /^(\s*)([-*]|\d+\.)\s+(.*)$/, CONT = /^\s+\S/;
      const items = [];
      for (; i < lines.length; i++) {
        const ln = lines[i];
        if (LI.test(ln)) {
          const [, sp, mk, body] = ln.match(LI);
          items.push({ d: sp.replace(/\t/g, "    ").length, ol: /\d/.test(mk), n: parseInt(mk, 10), html: inl(body) });
        } else if (CONT.test(ln)) {
          items[items.length - 1].html += "<br>" + inl(ln.trim());
        } else if (!ln.trim()) {
          let k = i + 1;
          while (k < lines.length && !lines[k].trim()) k++;
          if (k < lines.length && (LI.test(lines[k]) || CONT.test(lines[k]))) i = k - 1; else break;
        } else break;
      }
      const build = (from, to) => {
        let h = "", j = from;
        const it0 = items[from], tag = it0.ol ? "ol" : "ul";
        const start = it0.ol && it0.n > 1 ? ` start="${it0.n}"` : "";
        while (j < to) {
          let k = j + 1;
          while (k < to && items[k].d > items[j].d) k++;
          h += `<li>${items[j].html}${k > j + 1 ? build(j + 1, k) : ""}</li>`;
          j = k;
        }
        return `<${tag}${start}>${h}</${tag}>`;
      };
      out.push(build(0, items.length)); continue;
    }
    if (/^\s*>/.test(l)) {  // 引用（「>」の続く行）．中身はもう一度 Markdown として読む（入れ子の引用・箇条書きも）
      const buf = [];
      for (; i < lines.length && /^\s*>/.test(lines[i]); i++) buf.push(lines[i].replace(/^\s*>\s?/, ""));
      out.push(`<blockquote>${md(buf.join("\n"))}</blockquote>`); continue;
    }
    if (/^#{1,6}\s/.test(l)) { out.push(`<h4>${inl(l.replace(/^#+\s*/, ""))}</h4>`); i++; continue; }
    if (!l.trim()) { i++; continue; }
    const para = [];
    for (; i < lines.length && lines[i].trim() && !/^(```|#{1,6}\s|\s*\||\s*>|\s*([-*]|\d+\.)\s)/.test(lines[i]); i++) para.push(inl(lines[i]));
    out.push(`<p>${para.join("<br>")}</p>`);
  }
  return out.join("");
}

class ClaudeDock extends HTMLElement {
  static observedAttributes = ["readonly", "placeholder"];

  constructor() {
    super();
    this.context ??= "";  // 部品が定義される前に入れられた値はそのまま使う
    this.s = { es: null, cur: null, curText: "", busy: false, ok: null, replay: false, session: null, state: "", hi: null, draft: "" };
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `<style>${STYLE}</style>
      <button class="launch" title="Claude と話す" aria-label="Claude と話す">${LOGO}</button>
      <div class="grip" title="ドラッグで幅を調整（ダブルクリックで元に戻す）"></div>
      <div class="vgrip" title="ドラッグで高さを調整（ダブルクリックで元に戻す）"></div>
      <div class="panel">
        <div class="bar">
          <button class="new" title="新規チャットを開始">+ New</button>
          <select class="sess" title="このアプリのチャットを選んで再開．他のチャットは閲覧のみ（複製して続けることはできます）"><option value="">${T.pick}</option></select>
          <label class="mode" title="自動モード：危なそうな操作だけ確認する（オフにすると毎回確認．Shift+Tab）"><input type="checkbox"> 自動モード</label>
          <span class="grow"></span>
          <button class="side" title="右にそろえる（本文と重ねない）" aria-label="右にそろえる">⇥</button>
          <button class="x" title="閉じる" aria-label="閉じる">−</button>
        </div>
        <div class="view" hidden><span>${T.viewing}</span><button class="copy" title="${T.copyTitle}">${T.copy}</button><button class="back">${T.back}</button></div>
        <div class="upd" hidden><span></span><button class="upd-ask">${T.updAsk}</button><button class="upd-later">${T.updLater}</button></div>
        <div class="log"></div>
        <div class="stat">${T.connecting}</div>
        <div class="mention" hidden></div>
        <div class="atts" hidden></div>
        <div class="in">
          <button class="att" title="${T.attTitle}" aria-label="${T.attTitle}">${CLIP}</button>
          <input class="file" type="file" accept="image/png,image/jpeg,image/gif,image/webp" multiple hidden>
          <textarea></textarea>
          <button class="send" title="送信（Enter）" aria-label="送信">${SEND}</button>
        </div>
      </div>`;
    this.dataset.loading = T.loading;
    const q = (s) => root.querySelector(s);
    this.$ = { log: q(".log"), stat: q(".stat"), text: q("textarea"), send: q(".send"), sess: q(".sess"), mode: q(".mode input"), panel: q(".panel"), neu: q(".new"), view: q(".view"), copy: q(".copy"), mention: q(".mention"), upd: q(".upd"), att: q(".att"), file: q(".file"), atts: q(".atts") };
    q(".upd-ask").addEventListener("click", () => { const u = this.s.update; if (!u) return; this.#dismissUpdate(u); this.#post({ kind: "prompt", text: T.updPrompt(u), page: this.#page() }); });
    q(".upd-later").addEventListener("click", () => { if (this.s.update) this.#dismissUpdate(this.s.update); });
    q(".launch").addEventListener("click", () => this.open());
    q(".x").addEventListener("click", () => this.close());
    q(".side").addEventListener("click", () => this.setSide(!this.side));
    this.$.send.addEventListener("click", () => this.#sendInput());
    this.$.text.addEventListener("keydown", (e) => this.#key(e));
    this.$.text.addEventListener("input", () => this.#fit());
    // 画像を添える：📎で選ぶ，入力欄に貼る，欄に落とす（2026-12-24）
    this.atts = [];
    this.$.att.addEventListener("click", () => this.$.file.click());
    this.$.file.addEventListener("change", () => { this.#addFiles(this.$.file.files); this.$.file.value = ""; });
    this.$.text.addEventListener("paste", (e) => {
      const fs = [...(e.clipboardData?.files || [])].filter((f) => f.type.startsWith("image/"));
      if (fs.length) { e.preventDefault(); this.#addFiles(fs); }
    });
    this.$.panel.addEventListener("dragover", (e) => { if ([...(e.dataTransfer?.types || [])].includes("Files")) { e.preventDefault(); this.classList.add("dragover"); } });
    this.$.panel.addEventListener("dragleave", (e) => { if (!this.$.panel.contains(e.relatedTarget)) this.classList.remove("dragover"); });
    this.$.panel.addEventListener("drop", (e) => {
      this.classList.remove("dragover");
      const fs = [...(e.dataTransfer?.files || [])].filter((f) => f.type.startsWith("image/"));
      if (fs.length) { e.preventDefault(); this.#addFiles(fs); }
    });
    this.$.log.addEventListener("click", (e) => {
      if (e.target.closest(".stop")) this.#post({ kind: "interrupt" });
      const cb = e.target.closest(".cpy");
      if (cb) copyText(cb.nextElementSibling?.textContent || "").then((ok) => {
        cb.textContent = ok ? "コピーしました" : "コピーできません";
        cb.classList.toggle("done", ok);
        setTimeout(() => { cb.textContent = "コピー"; cb.classList.remove("done"); }, 1500);
      });
      const tb = e.target.closest(".trace");
      if (tb) this.#trace(tb);
    });
    this.$.text.addEventListener("input", () => this.#suggest());
    this.$.text.addEventListener("click", () => this.#suggest());
    this.$.mention.addEventListener("mousedown", (e) => e.preventDefault());
    // 「@」の候補は，入力欄と候補の外を押したら閉じる（2026-12-06，residual-dof-autonomy の著者）
    document.addEventListener("click", (e) => {
      const path = e.composedPath();
      if (!this.$.mention.hidden && !path.includes(this.$.mention) && !path.includes(this.$.text)) { this.$.mention.hidden = true; this.mentionAt = null; }
    }, true);
    this.$.mention.addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) this.#pickAny(b); });
    this.$.neu.addEventListener("click", () => { this.#leaveView(); this.#post({ kind: "new" }); });  // 今の会話は「会話を選ぶ」から開ける
    this.$.copy.addEventListener("click", () => { const id = this.s.viewing; this.#leaveView(); this.#post({ kind: "copy", id }); });
    q(".back").addEventListener("click", () => this.#leaveView());
    this.$.mode.addEventListener("change", (e) => this.#post({ kind: "mode", mode: e.target.checked ? "auto" : "default" }));
    this.$.sess.addEventListener("change", (e) => this.#pickSession(e.target.value));
    this.#grip(q(".grip"));
    this.#vgrip(q(".vgrip"));
  }

  // アプリの再起動（ボタンは各アプリの上段に置く．claude-dock の中には置かない）
  restart() { if (confirm(T.restartAsk)) this.#post({ kind: "restart" }); }

  // 左の縁をドラッグして幅を変える（ポインタを捕まえるので，下の iframe の上を通っても途切れない）
  #grip(g) {
    let x0 = 0, w0 = 0;
    const move = (e) => this.#setWidth(w0 + (x0 - e.clientX));
    g.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      x0 = e.clientX; w0 = this.getBoundingClientRect().width;
      g.setPointerCapture(e.pointerId);
      g.classList.add("drag"); this.classList.add("resizing");
      g.addEventListener("pointermove", move);
    });
    const end = () => {
      if (!g.classList.contains("drag")) return;
      g.removeEventListener("pointermove", move);
      g.classList.remove("drag"); this.classList.remove("resizing");
      this.#store("width", Math.round(this.getBoundingClientRect().width));
      this.dispatchEvent(new CustomEvent("dock-resize", { detail: { width: this.getBoundingClientRect().width } }));
    };
    g.addEventListener("pointerup", end);
    g.addEventListener("pointercancel", end);
    g.addEventListener("dblclick", () => { this.style.removeProperty("--dock-width"); this.#store("width", null); });
  }

  // 重ねるとき：上の縁をドラッグして高さを変える．上端まで引き上げたらサイドモード，サイドモードで下へ引けば浮かぶ窓に戻る
  #vgrip(g) {
    let y0 = 0, h0 = 0;
    const move = (e) => {
      if (this.side) {
        if (e.clientY - y0 > 40) { this.setSide(false); y0 = e.clientY; h0 = this.getBoundingClientRect().height; }
        return;
      }
      this.#setHeight(h0 + (y0 - e.clientY));
      if (this.getBoundingClientRect().top <= this.#sideTop() + 4) { this.setSide(true); y0 = e.clientY; }  // アプリの上段の下の縁まで引き上げた
    };
    g.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      y0 = e.clientY; h0 = this.getBoundingClientRect().height;
      g.setPointerCapture(e.pointerId);
      g.classList.add("drag"); this.classList.add("resizing");
      g.addEventListener("pointermove", move);
    });
    const end = () => {
      if (!g.classList.contains("drag")) return;
      g.removeEventListener("pointermove", move);
      g.classList.remove("drag"); this.classList.remove("resizing");
      if (this.side) return;
      this.#store("height", Math.round(this.getBoundingClientRect().height));
    };
    g.addEventListener("pointerup", end);
    g.addEventListener("pointercancel", end);
    g.addEventListener("dblclick", () => { this.style.removeProperty("--dock-height"); this.#store("height", null); });
  }

  // サイドモードの上端（--dock-side-top．アプリの上段の下の縁）．引き上げてここに届いたらサイドモード
  #sideTop() { return parseFloat(getComputedStyle(this).getPropertyValue("--dock-side-top")) || 0; }

  #setHeight(h) {
    const max = window.innerHeight - 12 - Math.max(0, this.#sideTop() - 4);  // 上段より上には伸ばさない（そこでサイドモードに切り替わる）
    this.style.setProperty("--dock-height", `${Math.round(Math.min(max, Math.max(240, h)))}px`);
  }

  #setWidth(w) {
    const max = Math.max(320, window.innerWidth - 240);  // 左のページが少しは残るように
    this.style.setProperty("--dock-width", `${Math.round(Math.min(max, Math.max(280, w)))}px`);
    this.#layout();
  }

  // サイドモード（overlay のときだけ）
  get side() { return this.hasAttribute("side"); }
  setSide(on) {
    on = !!on && this.hasAttribute("overlay");
    this.toggleAttribute("side", on);
    this.#store("side", on);
    this.shadowRoot.querySelector(".side").title = on ? "浮かぶ窓に戻す" : "右にそろえる（本文と重ねない）";
    this.#layout();
  }
  // 本文を欄の左に収めるための幅を <html> に置く（サイドモードで開いていて，広い画面のときだけ）
  #layout() {
    const on = this.side && this.isOpen && window.matchMedia("(min-width: 761px)").matches;
    const w = on ? Math.round(this.getBoundingClientRect().width) : 0;
    if (this.s && this.s.sideW === w) return;
    if (this.s) this.s.sideW = w;
    document.documentElement.style.setProperty("--claude-dock-side", `${w}px`);
    this.dispatchEvent(new CustomEvent("dock-layout", { detail: { side: on, width: w } }));
    window.dispatchEvent(new Event("resize"));  // 図・PDF など，幅で描き直す部品のために
  }

  get api() { return this.getAttribute("api") || "/api/chat"; }
  get readonly() { return this.hasAttribute("readonly"); }
  set readonly(v) { this.toggleAttribute("readonly", !!v); }
  get isOpen() { return this.hasAttribute("open"); }

  #store(k, v) {
    const key = `${this.getAttribute("storage-key") || "claude-dock"}.${k}`;
    try {
      if (v === undefined) { const x = localStorage.getItem(key); return x === null ? undefined : JSON.parse(x); }
      localStorage.setItem(key, JSON.stringify(v));
    } catch { /* 使えない環境（プライベートなど）では覚えない */ }
  }

  connectedCallback() {
    if (Object.hasOwn(this, "readonly")) {  // 部品が定義される前に入れられた値を，属性に移す
      const v = this.readonly;
      delete this.readonly;
      this.readonly = v;
    }
    if (!this.hasAttribute("no-slash")) this.watchKeys(document);
    this.#placeholder();
    const w = this.#store("width");
    if (typeof w === "number") this.#setWidth(w);
    const h = this.#store("height");
    if (typeof h === "number") this.#setHeight(h);
    if (this.#store("chat") && !this.isOpen) this.open();
    if (this.#store("side")) this.setSide(true);
    window.addEventListener("resize", () => this.#layout());
  }

  // 「/」で欄を開いて入力欄へ移る（文字を打つ所にいるときは，ふつうに「/」を打てるように何もしない）
  watchKeys(doc) {
    this.watched ??= new WeakSet();
    if (!doc || this.watched.has(doc)) return;
    this.watched.add(doc);
    doc.addEventListener("keydown", (e) => {
      if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey || e.isComposing || e.defaultPrevented) return;
      const el = e.composedPath()[0];
      if (el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName))) return;
      if (this.hasAttribute("no-slash")) return;
      e.preventDefault();
      this.open();
    });
  }

  // 入力欄の高さを中身に合わせる．欄の高さの 4 割を超えたら，そこで止めて入力欄の中でスクロールする
  #fit() {
    const ta = this.$.text;
    ta.style.height = "auto";
    const edge = ta.offsetHeight - ta.clientHeight;  // 上下の枠線
    const max = Math.max(60, Math.round(this.$.panel.clientHeight * 0.4));
    const want = ta.scrollHeight + edge;
    ta.style.height = `${Math.min(want, max)}px`;
    ta.style.overflowY = want > max ? "auto" : "hidden";
  }

  #placeholder() {
    const touch = matchMedia("(hover: none) and (pointer: coarse)").matches;
    this.$.text.placeholder = this.getAttribute("placeholder") ?? (touch || this.hasAttribute("no-slash") ? T.placeholderTouch : T.placeholder);
  }

  attributeChangedCallback(name) {
    if (name === "placeholder") { this.#placeholder(); return; }
    if (name !== "readonly") return;
    const ro = this.readonly;
    for (const el of [this.$.neu, this.$.send, this.$.mode, this.$.text, this.$.att]) { el.disabled = ro; el.hidden = ro; }
    if (ro) { this.#stat(T.readonly); this.s.es?.close(); this.s.es = null; }
  }

  open() {
    if (!this.isOpen) {
      this.setAttribute("open", "");
      this.#store("chat", true);
      setTimeout(() => this.#layout(), 0);
      this.dispatchEvent(new CustomEvent("dock-toggle", { detail: { open: true } }));
    }
    this.#connect();
    setTimeout(() => { this.$.text.focus(); this.#fit(); }, 0);
  }

  close() {
    if (!this.isOpen) return;
    this.removeAttribute("open");
    this.#store("chat", false);
    this.#layout();
    this.dispatchEvent(new CustomEvent("dock-toggle", { detail: { open: false } }));
  }

  toggle(open = !this.isOpen) { open ? this.open() : this.close(); }

  // アプリの中のボタン（コメントの回収など）から Claude に頼む．欄が閉じていれば開く
  async ask(text, page) {
    this.open();
    await this.#connect();
    if (!this.s.ok || this.readonly) return;
    this.#post({ kind: "prompt", text, page: page ?? this.#page() });
  }

  #page() {
    try { return String((typeof this.context === "function" ? this.context() : this.context) ?? ""); } catch { return ""; }
  }

  // この端末から使えるかを一度だけ確かめる（同時に呼ばれても確かめは 1 回．使えなければ次に開いたときにもう一度）
  async #check() {
    const r = await fetch(`${this.api}/sessions`).catch(() => null);
    if (r && r.ok) return true;
    this.#stat(T.denied);
    this.#log("e", r && r.status === 403 ? T.deniedMsg : T.noServer);
    for (const el of [this.$.neu, this.$.sess, this.$.send, this.$.mode]) el.disabled = true;
    return false;
  }

  async #connect() {
    const s = this.s;
    this.checking ??= this.#check();
    s.ok = await this.checking;
    if (!s.ok) { this.checking = null; return; }
    if (!this.readonly && !s.es && !s.viewing) this.#listen();
    this.#loadSessions();
    this.#loadApps();
  }

  // ---- @ でほかのアプリの Claude に話しかける ----
  async #loadApps() {
    const r = await fetch(`${this.api}/apps`).catch(() => null);
    const list = r && r.ok ? await r.json() : [];
    const xs = list.map((x) => typeof x === "string" ? { name: x } : x);  // 古いサーバーは名前だけ
    this.peerApps = xs.map((x) => x.name);
    this.appInfo = Object.fromEntries(xs.flatMap((x) => [...(x.old || []), x.name].map((n) => [n, x])));  // 前の呼び方でも引ける
    this.#refreshAvatars();
  }

  // 入力位置の直前が「@名前」（文中のどこでもよい）の間，アプリの候補を入力欄の上に出す
  async #suggest() {
    const ta = this.$.text, box = this.$.mention;
    const before = ta.value.slice(0, ta.selectionStart);
    if (await this.#suggestSlash(before)) return;
    box.classList.remove("slash");
    const m = ta.selectionStart === ta.selectionEnd && before.match(MENTION_AT);
    if (!m) { box.hidden = true; this.mentionAt = null; return; }
    const snapshot = ta.value;
    if (!m[1] || !this.peerApps) await this.#loadApps();  // 「@」を打つたびに取り寄せ直す（後から起動したアプリも出す）
    if (ta.value !== snapshot) return;  // 取り寄せている間に打ち変わった
    this.mentionAt = [before.length - m[1].length - 1, before.length];  // 置き換える範囲（「@」から入力位置まで）
    // 候補：ほかのアプリ，最後にこの欄のアプリ（この欄の Claude に送るのと同じ）
    const all = [...(this.peerApps || []), ...(this.self ? [this.self] : [])];
    const hits = all.filter((a) => a.startsWith(m[1]));
    box.hidden = false;
    box.innerHTML = hits.length
      ? hits.map((a, i) => `<button data-app="${escH(a)}" class="${i ? "" : "on"}" style="--c:${escH(this.#info(a).color)}" title="${a === this.self ? T.selfTitle : ""}">@${escH(a)}${a === this.self ? T.selfMark : ""}</button>`).join("")
      : `<span class="none">${all.length ? T.noMatch : T.noApps}</span>`;
  }

  // 入力欄の頭が「/名前」の間，スキル・コマンドの候補を縦に並べて出す（名前の頭が合うものを先に，含むものを後に）
  async #suggestSlash(before) {
    const ta = this.$.text, box = this.$.mention;
    const m = ta.selectionStart === ta.selectionEnd && !this.readonly && before.match(SLASH_AT);
    if (!m) { if (this.slashAt) { this.slashAt = null; box.hidden = true; } return false; }
    const snapshot = ta.value;
    if (!m[1] || !this.skills) {  // 「/」を打つたびに取り寄せ直す（入れたばかりのスキルも出す）
      const r = await fetch(`${this.api}/skills`).catch(() => null);
      this.skills = r && r.ok ? await r.json() : [];
    }
    if (ta.value !== snapshot) return true;
    this.slashAt = [before.length - m[1].length - 1, before.length];
    this.mentionAt = null;
    const q = m[1].toLowerCase(), xs = this.skills || [];
    // 並び：よく使うもの → 作業場所・利用者・プラグインの順 → 名前の順．名前の頭が合うものを，含むものより先に
    const used = this.#store("slashUse") || {}, sc = { project: 0, user: 1, plugin: 2 };
    const order = (a) => [...a].sort((x, y) => (used[y.name] || 0) - (used[x.name] || 0) || (sc[x.scope] ?? 3) - (sc[y.scope] ?? 3) || x.name.localeCompare(y.name));
    const hits = [...order(xs.filter((x) => x.name.toLowerCase().startsWith(q))), ...order(xs.filter((x) => !x.name.toLowerCase().startsWith(q) && x.name.toLowerCase().includes(q)))];
    box.classList.add("slash");
    box.hidden = false;
    box.innerHTML = hits.length
      ? hits.map((x, i) => `<button data-skill="${escH(x.name)}" class="${i ? "" : "on"}" title="${escH(`${x.description}（${T.scope[x.scope] || x.scope}）`)}"><span class="n">/${escH(x.name)}</span><span class="d">${escH(x.description)}</span></button>`).join("")
      : `<span class="none">${T.noSkills}</span>`;
    box.scrollTop = 0;
    return true;
  }

  #pickAny(b) {
    if (b.dataset.skill != null) this.#pickSkill(b.dataset.skill);
    else this.#pick(b.dataset.app);
  }

  #pickSkill(name) {
    const ta = this.$.text, [a, z] = this.slashAt || [0, 0];
    const used = this.#store("slashUse") || {};
    used[name] = (used[name] || 0) + 1;
    this.#store("slashUse", used);
    ta.setRangeText(`/${name} `, a, z, "end");
    this.$.mention.hidden = true;
    this.$.mention.classList.remove("slash");
    this.slashAt = null;
    ta.focus();
    this.#fit();
  }

  #pick(app) {
    const ta = this.$.text, [a, z] = this.mentionAt || [0, 0];
    ta.setRangeText(`@${app} `, a, z, "end");
    this.$.mention.hidden = true;
    this.mentionAt = null;
    ta.focus();
    this.#fit();
  }

  // 候補の選びを ←→（↑↓）で動かす
  #moveMention(d) {
    const bs = [...this.$.mention.querySelectorAll("button")];
    if (!bs.length) return;
    const i = bs.findIndex((b) => b.classList.contains("on"));
    const j = (i + d + bs.length) % bs.length;
    bs.forEach((b, k) => b.classList.toggle("on", k === j));
    bs[j].scrollIntoView({ block: "nearest" });
  }

  // 文の中のメンション（知っているアプリの名前で始まる「@〜」）．名前の直後に空白が無くてもよい（長い名前を先に当てる）
  #mentions(text) {
    const names = [...(this.peerApps || []), ...Object.keys(this.appInfo || {}), ...(this.self ? [this.self, ...(this.selfInfo?.old || [])] : [])].sort((x, y) => y.length - x.length);
    const out = new Set();
    for (const m of text.matchAll(MENTION_ALL)) {
      const hit = names.find((n) => m[1].startsWith(n));
      if (hit) out.add(this.selfInfo?.old?.includes(hit) ? this.self : this.appInfo?.[hit]?.name || hit);  // 前の呼び方は今の呼び方に
    }
    return out;
  }

  // 相手のアプリの Claude がその件でしたこと（発言と道具）を取り寄せて，吹き出しの下に開く
  async #trace(btn) {
    const host = btn.parentElement, open = host.querySelector(".tracebox");
    if (open) { open.remove(); return; }
    const box = document.createElement("div");
    box.className = "tracebox";
    box.textContent = T.traceLoading;
    host.appendChild(box);
    const r = await fetch(`${this.api}/peer-log?app=${encodeURIComponent(btn.dataset.app)}&id=${encodeURIComponent(btn.dataset.id)}`).catch(() => null);
    const items = r && r.ok ? await r.json() : [];
    box.innerHTML = items.length ? items.map((it) => it.kind === "peer_out" ? `<div class="tl">→ 「${escH(it.to)}」に頼んだ：${escH(String(it.text).slice(0, 200))}</div>`
      : (it.blocks || []).map((b) => b.type === "text" && b.text ? md(b.text) : b.type === "tool_use" ? `<div class="tl">・${escH(b.name)}${toolHint(b.input)}</div>` : "").join("")).join("")
      : escH(T.traceNone);
  }

  // アプリの会話の流れを受け取る．つなぐたびに，残っている会話を最初から受け取り直す
  #listen() {
    const s = this.s;
    s.es?.close();
    s.es = new EventSource(`${this.api}/stream`);
    s.es.onmessage = (e) => { try { this.#onItem(JSON.parse(e.data)); } catch (err) { console.error(err); } };
    s.es.onerror = () => this.#stat(s.restarting ? T.restarting : T.reconnect, true);
    s.es.onopen = () => { if (s.restarting) location.reload(); };  // 起動し直したサーバーにつながった：画面ごと読み込み直す
  }

  // ターミナルなどの会話（または読むだけの人の閲覧）を読む．アプリの会話の流れは止めておき，戻るときにつなぎ直す
  async #view(id) {
    const s = this.s;
    const r = await fetch(`${this.api}/history?id=${encodeURIComponent(id)}`).catch(() => null);
    if (!r || !r.ok) { this.#log("e", T.readFail); return; }
    s.es?.close();
    s.es = null;
    s.viewing = id;
    this.#onItem({ kind: "reset" });
    for (const it of await r.json()) this.#onItem(it);
    this.#endReplay();  // 読み込みの暗転を解く（アプリの会話の番号や許可の確かめ方は変えない）
    this.#loadSessions();
    this.$.view.hidden = this.readonly;
    for (const el of [this.$.text, this.$.send]) el.disabled = true;
    this.#stat(this.readonly ? T.readonlyNow : T.viewing);
  }

  #leaveView() {
    const s = this.s;
    if (!s.viewing) return;
    s.viewing = null;
    this.$.view.hidden = true;
    this.#loadSessions();
    for (const el of [this.$.text, this.$.send]) el.disabled = this.readonly;
    if (!this.readonly) this.#listen();
  }

  async #post(data) {
    const r = await fetch(this.api, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) }).catch(() => null);
    if (!r || !r.ok) this.#log("e", T.sendFail(r ? r.status : "-"));
  }

  // claude-dock の新しい版の帯（「あとで」を押した版は出さない．storage-key ごとに覚える）
  #showUpdate(u) {
    this.s.update = u || null;
    const key = `claude-dock.updSeen.${this.getAttribute("storage-key") || ""}`;
    const show = !!u && localStorage.getItem(key) !== u.rev;
    this.$.upd.hidden = !show;
    if (show) this.$.upd.querySelector("span").textContent = T.upd(u);
  }
  #dismissUpdate(u) {
    localStorage.setItem(`claude-dock.updSeen.${this.getAttribute("storage-key") || ""}`, u.rev);
    this.$.upd.hidden = true;
  }

  #stat(t, busy) { this.$.stat.textContent = t; this.$.stat.classList.toggle("busy", !!busy); }

  // 欄に一つ足す．speaker（アプリの名前）があれば，左上にそのアプリのアイコンを付けた吹き出しの行にする．
  // 返すのは吹き出しそのもの（流れの途中で中身を書き換える）
  #log(cls, html, speaker) {
    const box = this.$.log;
    const near = this.s.replay || box.scrollHeight - box.scrollTop - box.clientHeight < 80;
    const d = document.createElement("div");
    d.className = cls;
    d.innerHTML = html;
    if (speaker) {
      const row = document.createElement("div");
      row.className = "row";
      row.innerHTML = this.#avatar(speaker);
      row.appendChild(d);
      box.appendChild(row);
    } else box.appendChild(d);
    if (near) box.scrollTop = box.scrollHeight;
    return d;
  }

  #setSelf(it) {
    if (it.peer === undefined) return;
    const changed = this.self !== it.peer || this.selfInfo?.icon !== it.icon || this.selfInfo?.color !== it.color || this.selfInfo?.img !== it.img;
    this.self = it.peer;
    this.selfInfo = { icon: it.icon, color: it.color, img: it.img, old: it.old };
    if (changed && it.img) this.#favicon(it.img);
    if (changed) this.#refreshAvatars();
  }

  // 名簿にアイコンがあれば，ブラウザのタブのアイコンもそれにそろえる（吹き出しと同じ絵になる）
  #favicon(src) {
    for (const l of document.querySelectorAll('link[rel~="icon"]')) l.remove();
    const l = document.createElement("link");
    l.rel = "icon"; l.href = src;
    document.head.appendChild(l);
  }

  // アプリのアイコン（名簿の絵．無ければ角丸の四角に短い文字．文字と色はアプリの設定．無ければ名前の頭と名前から決まる色）
  #info(name) {
    const x = name === this.self || this.selfInfo?.old?.includes(name) ? this.selfInfo : this.appInfo?.[name];
    return { img: x?.img || "", icon: x?.icon || [...String(name)].slice(0, 2).join(""), color: x?.color || `hsl(${hue(name)} 55% 42%)` };
  }

  #avatar(name) {
    const { img, icon, color } = this.#info(name);
    return `<span class="av" data-app="${escH(name)}" title="${escH(name)}" style="background:${img ? "none" : escH(color)}">${img ? `<img src="${escH(img)}" alt="">` : escH(icon)}</span>`;
  }

  // アプリの設定（文字・色）が後から届いたら，出ているアイコンを描き直す
  #refreshAvatars() {
    for (const el of this.$.log.querySelectorAll(".av")) {
      const { img, icon, color } = this.#info(el.dataset.app);
      if (img) el.innerHTML = `<img src="${escH(img)}" alt="">`; else el.textContent = icon;
      el.style.background = img ? "none" : color;
      const bubble = el.parentElement.querySelector(".other");  // @ で話しかけた相手の吹き出しの色もアイコンにそろえる
      if (bubble) bubble.style.setProperty("--c", color);
    }
    for (const el of this.$.log.querySelectorAll(".u .to[data-app]")) el.style.setProperty("--c", this.#info(el.dataset.app).color);
  }

  // 返事を作っている間，直前の自分の発言の左下に止めるボタンを出す（会話を開き直すと発言が作り直されるので，毎回置き直す）
  #placeStop() {
    this.shadowRoot.querySelector(".stop")?.remove();
    const us = this.$.log.querySelectorAll(".u");
    if (!this.s.busy || !us.length) return;
    us[us.length - 1].insertAdjacentHTML("beforeend", `<button class="stop" title="応答を停止（Esc）" aria-label="停止"><svg viewBox="0 0 10 10"><rect width="10" height="10" rx="1.5" fill="currentColor"/></svg></button>`);
  }

  #endReplay() {
    const s = this.s, box = this.$.log;
    box.scrollTop = box.scrollHeight;
    requestAnimationFrame(() => { box.scrollTop = box.scrollHeight; s.replay = false; box.classList.remove("replay"); this.classList.remove("replay"); });
  }

  #onItem(it) {
    const s = this.s, k = it.kind, box = this.$.log;
    // つないだ直後は残っている会話がまとめて届く（reset → 記録 → state）．一番下に着くまで手でのスクロールを止める
    if (k === "restarting") { s.restarting = true; this.#stat(T.restarting, true); return; }
    if (k === "self") { this.#setSelf(it); return; }  // このアプリの名前とアイコン（つないだ直後に届く）
    if (k === "reset") { box.innerHTML = ""; s.cur = null; s.replay = true; box.classList.add("replay"); this.classList.add("replay"); return; }
    if (k === "state") {
      if (s.replay) this.#endReplay();
      if (it.session !== s.session) { s.session = it.session; this.#loadSessions(); }
      this.#setSelf(it);
      s.busy = it.busy;
      s.state = it.busy ? T.thinking : (it.session ? T.waiting : T.fresh);
      this.#stat(box.querySelector(".p:not(.done)") ? T.waitPerm : s.state, it.busy);
      this.$.mode.checked = it.mode === "auto";
      this.#placeStop();
      this.#showUpdate(it.update);
      return;
    }
    if (k === "user") {
      s.cur = null;
      const bl = it.blocks || [], imgs = bl.filter((b) => b.type === "image");
      const pics = imgs.map((b) => /^data:image\/(png|jpeg|gif|webp);base64,[A-Za-z0-9+/=]+$/.test(b.thumb || "") ? `<img src="${b.thumb}" alt="">` : `<span class="noimg">${T.attImage}</span>`).join("");
      this.#log("u", escH(bl.filter((b) => b.type !== "image").map((b) => b.text || "").join("\n")) + (pics ? `<div class="imgs">${pics}</div>` : ""));
      this.#placeStop();
      return;
    }
    if (k === "delta") {
      if (!s.cur) { s.cur = this.#log("a", "", this.self); s.curText = ""; }
      s.curText += it.text;
      s.cur.innerHTML = md(s.curText);
      if (box.scrollHeight - box.scrollTop - box.clientHeight < 160) box.scrollTop = box.scrollHeight;
      return;
    }
    if (k === "assistant") {
      for (const b of it.blocks || []) {
        if (b.type === "text" && b.text) {
          if (s.cur) { s.cur.innerHTML = md(b.text); s.cur = null; } else this.#log("a", md(b.text), this.self);
        } else if (b.type === "tool_use") s.cur = null;  // 道具の使用は欄に出さない（発言だけ）
      }
      return;
    }
    if (k === "permission") {
      s.cur = null;
      const x = it.input || {};
      const body = x.command || x.file_path || JSON.stringify(x, null, 1);
      const d = this.#log("p", `<div><b>${T.perm}</b>：${escH(it.title || it.tool)}</div><pre>${escH(String(body).slice(0, 2000))}</pre>
        <div class="btns"><button data-a="allow">${T.allow}</button>${it.can_always ? `<button data-a="always">${T.always}</button>` : ""}<button data-a="deny">${T.deny}</button></div>`);
      d.dataset.perm = it.id;
      this.#stat(T.waitPerm, true);
      d.addEventListener("click", (e) => {
        const b = e.target.closest("button"); if (!b) return;
        this.#post({ kind: "answer", id: it.id, answer: b.dataset.a });
      });
      return;
    }
    if (k === "permission_done") {
      const d = [...box.querySelectorAll(".p")].find((x) => x.dataset.perm === it.id);
      if (d) {
        d.classList.add("done");
        d.querySelectorAll("button").forEach((b) => (b.disabled = true));
        d.insertAdjacentHTML("beforeend", `<div class="t">→ ${T.answered[it.answer] || escH(it.answer)}</div>`);
      }
      this.#stat(s.state || "", s.busy);
      return;
    }
    if (k === "result") { s.cur = null; if (it.error) this.#log("e", T.cut); return; }
    if (k === "error") { s.cur = null; this.#log("e", escH(it.text)); return; }
    if (k === "notice") { this.#log("n", escH(it.text)); return; }
    if (k === "mention_out") {  // 利用者が @ で話しかけた発言
      s.cur = null;
      this.#log("u", `<span class="to" data-app="${escH(it.to)}" style="--c:${escH(this.#info(it.to).color)}">@${escH(it.to)}</span>${escH(it.text)}`);
      return;
    }
    const traceBtn = (app) => it.id ? `<button class="trace" data-app="${escH(app)}" data-id="${escH(it.id)}" title="${T.traceTitle}">${T.trace}</button>` : "";
    if (k === "peer_back" && it.mention) {  // @ で話しかけた相手の返事
      s.cur = null;
      const d = this.#log("other", `<div class="h">${escH(it.from)}</div>${md(it.text || "")}${traceBtn(it.from)}`, it.from);
      d.style.setProperty("--c", this.#info(it.from).color);
      return;
    }
    if (k === "peer_out" || k === "peer_in" || k === "peer_back") {  // ほかのアプリとのやりとり
      s.cur = null;
      const head = k === "peer_out" ? T.peerOut(it.to) : k === "peer_in" ? (it.user ? T.peerInUser(it.from) : T.peerIn(it.from)) : T.peerBack(it.from);
      this.#log(`peer${k === "peer_out" ? " out" : ""}`, `<div class="h">${escH(head)}</div>${md(it.text || "")}${k === "peer_back" ? traceBtn(it.from) : ""}`,
        k === "peer_out" ? this.self : it.from);
      return;
    }
  }

  // 前の会話のプルダウン．欄を開いたときと会話が変わったときに一覧を入れ替える
  async #loadSessions() {
    const r = await fetch(`${this.api}/sessions`).catch(() => null);
    if (!r || !r.ok) return;
    const list = await r.json();
    this.apps = new Set(list.filter((x) => x.app).map((x) => x.id));
    const fmt = (t) => new Date(t * 1000).toLocaleString("ja-JP", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
    const cur = this.s.viewing || this.s.session;
    const opts = (xs) => xs.map((x) =>
      `<option value="${escH(x.id)}"${x.id === cur ? " selected" : ""}>${fmt(x.t)}　${escH(String(x.title).slice(0, 60))}</option>`).join("");
    const app = list.filter((x) => x.app), term = list.filter((x) => !x.app);
    this.$.sess.innerHTML = `<option value="">${T.pick}</option>`
      + (app.length ? `<optgroup label="${T.appGroup}">${opts(app)}</optgroup>` : "")
      + (term.length ? `<optgroup label="${T.termGroup}">${opts(term)}</optgroup>` : "");
  }

  async #pickSession(id) {
    if (!id) return;
    if (this.readonly || !this.apps?.has(id)) { this.#view(id); return; }  // 読むだけの人と，ターミナルなどの会話：中身を出すだけ
    const was = this.s.session;
    this.#leaveView();
    if (id !== was) this.#post({ kind: "resume", id });
  }

  // 添える画像を縮めて（長い辺 1568px まで．Claude が読む大きさ），入力欄の上に小さく並べる
  async #addFiles(files) {
    if (this.readonly) return;
    for (const f of [...files].filter((x) => /^image\/(png|jpeg|gif|webp)$/.test(x.type)).slice(0, Math.max(0, 8 - this.atts.length))) {
      const a = { id: Math.random().toString(36).slice(2), busy: true };
      this.atts.push(a);
      this.#drawAtts();
      try { Object.assign(a, await shrinkImage(f), { busy: false }); }
      catch { this.atts = this.atts.filter((x) => x !== a); }
      this.#drawAtts();
    }
  }

  #drawAtts() {
    const box = this.$.atts;
    box.hidden = !this.atts.length;
    box.innerHTML = this.atts.map((a) => `<div class="a${a.busy ? " busy" : ""}" data-id="${a.id}">${a.thumb ? `<img src="${a.thumb}" alt="">` : ""}<button title="${T.attRemove}" aria-label="${T.attRemove}">×</button></div>`).join("");
    for (const b of box.querySelectorAll("button")) b.addEventListener("click", () => {
      const id = b.parentElement.dataset.id;
      this.atts = this.atts.filter((x) => x.id !== id);
      this.#drawAtts();
    });
  }

  #sendInput() {
    const ta = this.$.text, t = ta.value.trim();
    if ((!t && !this.atts.length) || this.readonly) return;
    if (this.atts.some((a) => a.busy)) return;  // 縮めている途中は待つ
    const images = this.atts.map(({ media_type, data, thumb }) => ({ media_type, data, thumb }));
    // メンション：文の先頭が @（宛先をはっきり決めた発言）なら，ほかのアプリにはそれぞれ全文を直接送る（この欄のアプリ宛てを含めばこの欄にも）．
    // 文の途中の @ だけなら，この欄の Claude への発言（相手に触れただけ）としてこの欄にだけ送る．相手に伝える必要があればこの欄の Claude が話しかける
    const to = this.#mentions(t), others = [...to].filter((a) => a !== this.self);
    const addressed = others.length && this.#mentions(t.match(/^\s*(@[^\s@]+)/)?.[1] || "").size > 0;
    if (addressed) for (const app of others) this.#post({ kind: "mention", app, text: t, page: this.#page() });
    if (!addressed || to.has(this.self)) this.#post({ kind: "prompt", text: t, page: this.#page(), ...(images.length ? { images } : {}) });
    this.$.mention.hidden = true;
    this.atts = []; this.#drawAtts();
    if (t) {
      const hist = (this.#store("chatHist") || []).filter((x) => x !== t);
      hist.push(t);
      this.#store("chatHist", hist.slice(-100));
    }
    this.s.hi = null;
    ta.value = "";
    this.#fit();
  }

  // Claude Code と同じキー: Enter で送る（かな漢字変換の確定では送らない），Shift+Enter・Ctrl+J で改行，
  // Esc で返事を止める，Shift+Tab で許可の確かめ方を切り替える，先頭で ↑・末尾で ↓ で前に送った発言をたどる
  #key(e) {
    const ta = e.target, s = this.s;
    if (e.isComposing || e.keyCode === 229) return;
    if ((e.key === "Enter" && e.shiftKey) || (e.ctrlKey && (e.key === "j" || e.key === "J"))) {
      e.preventDefault();
      ta.setRangeText("\n", ta.selectionStart, ta.selectionEnd, "end");
      this.#fit();
      return;
    }
    if (!this.$.mention.hidden) {  // @ の候補（横に並ぶ）：←→（↑↓ でも）で選び，Enter・Tab で決め，Esc で閉じる
      const step = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: 1, ArrowUp: -1 }[e.key];
      if (step && !e.shiftKey && !e.altKey && !e.ctrlKey && !e.metaKey && this.$.mention.querySelector("button")) {
        e.preventDefault(); this.#moveMention(step); return;
      }
      if (e.key === "Escape") { e.preventDefault(); this.$.mention.hidden = true; return; }
      if ((e.key === "Enter" || e.key === "Tab") && !e.shiftKey) {
        const b = this.$.mention.querySelector("button.on");
        if (b) { e.preventDefault(); this.#pickAny(b); return; }
      }
    }
    if (e.key === "Enter" && !e.altKey && !e.ctrlKey && !e.metaKey) { e.preventDefault(); this.#sendInput(); return; }
    if (e.key === "Escape" && s.busy) { e.preventDefault(); this.#post({ kind: "interrupt" }); return; }
    if (e.key === "Tab" && e.shiftKey) {
      e.preventDefault();
      this.#post({ kind: "mode", mode: this.$.mode.checked ? "default" : "auto" });
      return;
    }
    const hist = this.#store("chatHist") || [];
    if (e.key === "ArrowUp" && ta.selectionStart === 0 && ta.selectionEnd === 0 && hist.length) {
      e.preventDefault();
      if (s.hi === null) { s.draft = ta.value; s.hi = hist.length; }
      s.hi = Math.max(0, s.hi - 1);
      ta.value = hist[s.hi];
      this.#fit();
      ta.setSelectionRange(0, 0);
      return;
    }
    if (e.key === "ArrowDown" && s.hi !== null && ta.selectionStart === ta.value.length) {
      e.preventDefault();
      s.hi += 1;
      if (s.hi >= hist.length) { ta.value = s.draft || ""; s.hi = null; } else ta.value = hist[s.hi];
      this.#fit();
      ta.setSelectionRange(ta.value.length, ta.value.length);
    }
  }
}

if (!customElements.get("claude-dock")) customElements.define("claude-dock", ClaudeDock);
export { ClaudeDock };
