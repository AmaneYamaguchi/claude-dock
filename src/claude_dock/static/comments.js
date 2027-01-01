// <claude-comments>：アプリの画面にコメントを付け，Claude に回収してもらう部品（2026-12-03．tat app の定義・図のページのコメントを汎用にしたもの）．
//
//   <script type="module" src="/claude-dock/comments.js"></script>
//   <claude-comments page="定義"></claude-comments>
//   <section data-comment-key="theme1.definition" data-comment-label="テーマ 1・定義">…</section>   ← コメントを付けられる所に印（label は見出し．無ければ key）
//
// 付け方
//   - 印の付いた所の中で文字を選ぶ → そばに出るコメントのアイコン（吹き出し）を押す（選んだ文字へのコメント．textarea・input の中の選択も使える）
//   - 「コメント」を押してコメントの状態にし，印の付いた所を押す（その所全体へのコメント．Esc かもう一度押すと抜ける）
//     印に data-comment-points も付けた所（図・PDF のページなど）では，押した場所を指すコメントになる（pos：要素の中の割合）
//   - 「ペン」を押してペンの状態にし，data-comment-points の所をなぞる（手書きのコメント．指・マウス・ペンで描ける．
//     何本か描いてから言葉を足して Enter，言葉なしでよければ「付ける」）．線は anchor {kind: "pen", color, strokes: [[[x, y], …], …]}
//     （要素の中の割合．小数 4 桁．間引いてある）．要素が <img> なら anchor.image にその src を入れる．
//     ほかのアプリが書いた anchor {kind: "pen", pts: [[x, y], …]}（1 本）も同じように描く
//   - エディタの本文など，部品が直に扱えない所は，アプリが compose({key, quote?, start?, pos?}) を呼ぶ
// 見え方
//   - コメントのある所の右上に件数の札（未回収は黄，Claude が応えて確認待ちは青）．押すとやりとりの欄が開く
//   - 選んだ文字には色が付く（CSS Custom Highlight API．textarea の中には付かない）．色の付いた文字を押すと，
//     タスクに束ねてあればタスクシートのそのタスクを，なければやりとりの欄を開く
//   - 「回収 n」は Claude の回収待ちの数（アプリ全体）．押すと同じ画面か親の画面の <claude-dock> に「コメントを回収して」を送る
//   - Claude はコメントを指示ごとに「タスク」に束ねる．「タスク n」で左にタスクシート（一覧）を開く．タスクを押すと束ねたコメントの所を光らせる．
//     tasks="cards"（または "both"）なら，束ねたコメントの所にタスクの札も浮かべる（図向け）．チェックで済みにすると束ねたコメントも閉じる
// 属性：api（既定 /claude-dock/api/comments），page（ページの名前．コメントはページごと），poll（読み直す間隔のミリ秒，既定 4000），
//       tasks（タスクの見せ方：sheet＝一覧だけ（既定．長い文書向け）／cards＝札も浮かべる（図向け）／both），
//       no-badges（選んだ文字へのコメントには右上の札を出さない．色の付いた文字を押せば開く），
//       no-tools（左下の「コメント」「回収」を出さない．アプリが自前のボタンから compose()・collect() を呼ぶとき）
// プロパティ・メソッド：items（このページのコメントとタスク），pending（アプリ全体の回収待ちの数），compose({key, quote?, start?, pos?})，
//       collect()，toggleSheet(open?, taskId?)
// 知らせ："claude-comments-change"（detail: {items, comments, tasks, pending, open}．open は済んでいないタスクの数）
// 位置は CSS で外から変えられる（claude-comments { left: auto; right: 16px } など．既定は左下）

const T = {
  mode: "コメント", modeOn: "コメントモード", modeTitle: "コメントを付ける位置をクリック（Esc で終了）．Ctrl+Alt+M でも開始（文字を選択中ならそこにコメント）",
  collect: (n) => `回収 ${n}`, collectTitle: "Claude にコメントを回収させる（未回収の件数）",
  ask: "コメントを回収して", sel: "選択した文字にコメント（Ctrl+Alt+M）",
  newPh: "コメント（Enter で追加，Shift+Enter で改行）", replyPh: "返信（Enter で送信）",
  states: { open: "未回収", review: "確認待ち", done: "対応済" },
  done: "対応済にする", reopen: "再開", edit: "編集", del: "削除", close: "閉じる", delAsk: "このコメントを削除しますか？",
  fail: (s) => `保存に失敗しました（${s}）`, noDock: "Claude のチャットを開けません",
  askName: "表示名を入力してください", guest: "共著者",
  tasks: (n) => `タスク ${n}`, tasksTitle: "Claude がコメントをまとめたタスクの一覧（タスクシート）", sheet: "タスクシート", task: "タスク", allTasks: "一覧へ",
  noTasks: "タスクはありません（「回収」で Claude がコメントをタスクにまとめます）", doneTasks: (n) => `対応済 ${n}`,
  taskStates: { open: "未対応", review: "確認待ち", done: "対応済" }, question: "質問", bundled: (n) => `→ タスク ${n}`,
  point: "位置を指定したコメント", check: "対応済にする",
  pen: "ペン", penOn: "ペンモード", penTitle: "図の上をなぞってペンでコメント（Esc で終了）", ink: "ペン",
  inkAdd: "追加", inkUndo: "元に戻す", inkDefault: "（手書き）", color: "色を変更",
};
const INK = ["#e11d48", "#2563eb", "#16a34a", "#111827"];  // 赤・青・緑・黒
export const PEN_ICON = `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/></svg>`;

// コメントのアイコン（tat app の図のページの道具と同じ吹き出し．アプリ側のボタンにも使えるよう export する）
const CHECK_ICON = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>`;
// 人でなく AI の書き手（Claude と，Claude が呼ぶ補助役の Gemini）
export const AGENT_KINDS = ["claude", "gemini"];
export const COMMENT_ICON = `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>`;

const STYLE = `
:host { position: fixed; left: 16px; bottom: 16px; z-index: 9;  /* 開いた Claude の欄（overlay は 10）より下に描く */ font-family: system-ui, "Hiragino Sans", "Noto Sans JP", sans-serif; font-size: 13px; color: #1f2328; }
* { box-sizing: border-box; }
[hidden] { display: none !important; }
button { font: inherit; cursor: pointer; border: 1px solid #e2e2de; background: #fff; color: inherit; border-radius: 6px; padding: 4px 0; }
button:hover { background: #f0f0ec; }
.tools { display: flex; gap: 6px; }
.tools button { width: 7.5em; box-shadow: 0 2px 8px rgba(0,0,0,.12); display: inline-flex; align-items: center; justify-content: center; gap: 5px; }
.ic { width: 16px; height: 16px; flex: none; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
.tools .mode.on { background: #1f2328; color: #fff; border-color: #1f2328; }
.tools .collect.has { border-color: #d97757; color: #b4532a; }
.layer { position: fixed; inset: 0; pointer-events: none; }
.badge { position: fixed; pointer-events: auto; min-width: 22px; height: 20px; padding: 0 6px; border-radius: 10px; font-size: 12px; line-height: 18px;
  text-align: center; border: 1px solid #f59e0b; background: #fffbeb; color: #92400e; box-shadow: 0 1px 4px rgba(0,0,0,.15); }
.badge.review { border-color: #60a5fa; background: #eff6ff; color: #1d4ed8; }
.selbtn { position: fixed; pointer-events: auto; width: 30px; height: 26px; padding: 0; box-shadow: 0 2px 8px rgba(0,0,0,.18); display: flex; align-items: center; justify-content: center; }
.pop { position: fixed; pointer-events: auto; width: min(360px, calc(100vw - 24px)); max-height: min(70vh, 560px); overflow: auto; background: #fff;
  border: 1px solid #d6d6d0; border-radius: 10px; box-shadow: 0 8px 28px rgba(0,0,0,.18); padding: 8px; display: flex; flex-direction: column; gap: 8px; }
.pop .head { display: flex; align-items: center; gap: 6px; color: #6b7280; font-size: 12px; }
/* 閉じられる欄は，右上に閉じるボタン「−」をいつも出す（見出しを欄の上に貼り付ける）．2026-12-06，residual-dof-autonomy の著者 */
.pop .head, .sheet .head { position: sticky; top: -8px; z-index: 1; background: #fff; margin: -8px -8px 0; padding: 8px 8px 4px; }
button.x { flex: none; width: 26px !important; height: 24px; padding: 0 !important; font-size: 16px !important; line-height: 1; }
/* タスクを済みにするボタン：緑の枠のチェック */
button.ok { flex: none; width: 26px; height: 24px; padding: 0; border: 1.5px solid #2fa84f; color: #1d7a36; background: #f1fbf3; display: inline-flex; align-items: center; justify-content: center; }
button.ok:hover { background: #dcf3e1; }
button.ok svg { width: 16px; height: 16px; fill: none; stroke: currentColor; stroke-width: 2.6; stroke-linecap: round; stroke-linejoin: round; }
.task .tt .ok { margin-left: auto; }
.pop .head span { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pop .head button { width: 4.5em; font-size: 12px; padding: 2px 0; }
.c { border: 1px solid #e5e7eb; border-radius: 8px; padding: 6px 8px; display: flex; flex-direction: column; gap: 4px; }
.c.focus { border-color: #d97757; box-shadow: 0 0 0 2px rgba(217, 119, 87, .25); }
.c.done { opacity: .6; }
.q { color: #6b7280; font-size: 12px; cursor: pointer; }
.q:hover { text-decoration: underline; }
.m { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.5; }
.m .by { font-weight: 600; margin-right: 6px; }
.m .by.claude { color: #b4532a; }
.m .by.gemini { color: #1a62c9; }
.m .t { color: #9ca3af; font-size: 11px; margin-left: 4px; }
.m .mine { display: inline-flex; gap: 4px; margin-left: 6px; }
.m .mine button { width: 3.5em; font-size: 11px; padding: 0; }
.r { margin-left: 10px; padding-left: 8px; border-left: 2px solid #e5e7eb; }
.note { color: #1d4ed8; font-size: 12px; }
.row { display: flex; gap: 6px; align-items: center; }
.row .st { flex: 1; font-size: 12px; color: #6b7280; }
.row button { width: 6.5em; font-size: 12px; padding: 2px 0; }
textarea { width: 100%; font: inherit; resize: none; min-height: 2.6em; padding: 5px 6px; border: 1px solid #d6d6d0; border-radius: 6px; }
.err { color: #b91c1c; font-size: 12px; }
.tools .tasksbtn.has { border-color: #7c3aed; color: #6d28d9; }
.badge.bundled { border-color: #a78bfa; background: #f5f3ff; color: #6d28d9; }
/* 束ねた文字の横（文書の脇）に出すタスクの番号 */
.mark { position: fixed; pointer-events: auto; height: 18px; padding: 0 6px; border-radius: 9px; font-size: 11px; font-weight: 700; line-height: 18px;
  border: none; color: #fff; background: #6d28d9; cursor: pointer; box-shadow: 0 1px 4px rgba(0,0,0,.2); }
.mark.review { background: #3b82f6; }
/* 手書きの線（ペン） */
.tools .pen.on { background: #1f2328; color: #fff; border-color: #1f2328; }
.tools .swatch { width: 30px; padding: 0; display: inline-flex; align-items: center; justify-content: center; }
.tools .swatch i { width: 14px; height: 14px; border-radius: 50%; display: block; }
.ink { position: fixed; pointer-events: none; overflow: visible; }
.ink polyline { fill: none; stroke-width: 3; stroke-linecap: round; stroke-linejoin: round; vector-effect: non-scaling-stroke; }
.ink.review polyline { stroke-dasharray: 6 4; }
.ink.flash polyline { stroke-width: 6; }
.pop .inkrow { display: flex; gap: 6px; justify-content: flex-end; }
.pop .inkrow button { width: 6em; font-size: 12px; padding: 2px 0; }
/* 場所を指したコメントのピン */
.pin { position: fixed; pointer-events: auto; width: 18px; height: 18px; margin: -9px 0 0 -9px; padding: 0; border-radius: 50%;
  border: 2px solid #fff; background: #f59e0b; box-shadow: 0 1px 4px rgba(0,0,0,.35); }
.pin.review { background: #3b82f6; } .pin.bundled { background: #8b5cf6; }
.pin.flash, .badge.flash { outline: 3px solid #d97757; outline-offset: 2px; }
/* タスクシート（左の一覧） */
.sheet { position: fixed; pointer-events: auto; left: 16px; bottom: 56px; width: min(380px, calc(100vw - 32px)); max-height: min(68vh, 620px); overflow: auto;
  background: #fff; border: 1px solid #d6d6d0; border-radius: 10px; box-shadow: 0 8px 28px rgba(0,0,0,.18); padding: 8px; display: flex; flex-direction: column; gap: 8px; }
.sheet .head { display: flex; align-items: center; gap: 6px; font-weight: 600; }
.sheet .head span { flex: 1; }
.sheet .head button { width: 4.5em; font-size: 12px; padding: 2px 0; font-weight: 400; }
.task { border: 1px solid #e5e7eb; border-left: 4px solid #f59e0b; border-radius: 8px; padding: 6px 8px; display: flex; flex-direction: column; gap: 4px; }
.task.review { border-left-color: #3b82f6; } .task.done { border-left-color: #9ca3af; opacity: .7; }
.task.focus { box-shadow: 0 0 0 2px #d97757; }
.task .tt { display: flex; gap: 6px; align-items: baseline; cursor: pointer; }
.task .no { flex: none; font-size: 11px; font-weight: 700; color: #fff; background: #6d28d9; border-radius: 8px; padding: 0 6px; }
.task .tx { flex: 1; white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.5; }
.task .qmark { font-size: 11px; color: #b45309; border: 1px solid #f59e0b; border-radius: 6px; padding: 0 4px; margin-right: 4px; }
.task .refs { display: flex; flex-direction: column; gap: 2px; font-size: 12px; color: #6b7280; }
.task .refs a { cursor: pointer; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.task .refs a:hover { text-decoration: underline; }
.donebox summary { cursor: pointer; color: #6b7280; font-size: 12px; }
.empty { color: #6b7280; font-size: 12px; }
/* 番号（#N）を押して，その場に出す1つのタスク（2026-12-17，residual-dof-autonomy の著者） */
.tpop { position: fixed; pointer-events: auto; width: min(360px, calc(100vw - 24px)); max-height: min(60vh, 480px); overflow: auto; background: #fff;
  border: 1px solid #d6d6d0; border-radius: 10px; box-shadow: 0 8px 28px rgba(0,0,0,.18); padding: 8px; display: flex; flex-direction: column; gap: 8px; z-index: 1; }
.tpop .head { position: sticky; top: -8px; z-index: 1; background: #fff; margin: -8px -8px 0; padding: 8px 8px 4px; display: flex; align-items: center; gap: 6px; color: #6b7280; font-size: 12px; }
.tpop .head span { flex: 1; }
.tpop .head button.all { width: auto; font-size: 12px; padding: 2px 8px; }
/* タスクの札（tasks="cards"） */
.card { position: fixed; pointer-events: auto; max-width: 240px; padding: 4px 8px; border-radius: 8px; font-size: 12px; text-align: left; line-height: 1.4;
  border: 1px solid #c4b5fd; border-left: 4px solid #f59e0b; background: #fff; box-shadow: 0 2px 10px rgba(0,0,0,.18); display: flex; gap: 6px; align-items: baseline; }
.card.review { border-left-color: #3b82f6; }
.card .no { flex: none; font-size: 11px; font-weight: 700; color: #fff; background: #6d28d9; border-radius: 8px; padding: 0 6px; }
`;

// 印の付いた所にかける色（ページの文書に入れる．::highlight は影の中からは効かない）
const DOC_CSS = `
::highlight(claude-comment) { background: rgba(250, 204, 21, .45); }
::highlight(claude-comment-review) { background: rgba(96, 165, 250, .35); }
::highlight(claude-comment-replied) { background: rgba(167, 139, 250, .38); }
::highlight(claude-comment-flash) { background: rgba(217, 119, 87, .55); }
html[data-claude-comment-mode] [data-comment-key] { cursor: crosshair; }
html[data-claude-comment-mode] [data-comment-key]:hover { outline: 2px dashed #d97757; outline-offset: 2px; }
html[data-claude-pen-mode] [data-comment-points] { cursor: crosshair; touch-action: none; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
html[data-claude-pen-mode] [data-comment-points]:hover { outline: 2px dashed #e11d48; outline-offset: 2px; }
`;

const escH = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const isField = (el) => el && /^(TEXTAREA|INPUT)$/.test(el.tagName);
const fmt = (t) => new Date(t * 1000).toLocaleString("ja-JP", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });

// textarea・input の中の index 文字目の画面上の位置（同じ体裁の見えない写しの箱に文字を並べて測る）
function caretRect(ta, index) {
  const doc = ta.ownerDocument, cs = getComputedStyle(ta), m = doc.createElement("div");
  for (const k of ["boxSizing", "width", "fontFamily", "fontSize", "fontWeight", "fontStyle", "letterSpacing", "lineHeight", "textTransform",
    "wordSpacing", "textIndent", "paddingTop", "paddingRight", "paddingBottom", "paddingLeft", "borderTopWidth", "borderRightWidth",
    "borderBottomWidth", "borderLeftWidth", "borderStyle", "tabSize"]) m.style[k] = cs[k];
  Object.assign(m.style, { position: "absolute", visibility: "hidden", top: "0", left: "-9999px", overflow: "hidden",
    whiteSpace: ta.tagName === "INPUT" ? "pre" : "pre-wrap", overflowWrap: "break-word", wordBreak: cs.wordBreak });
  m.textContent = ta.value.slice(0, index);
  const mark = doc.createElement("span");
  mark.textContent = ta.value.slice(index, index + 1) || "\u200b";
  m.appendChild(mark);
  doc.body.appendChild(m);
  const r = ta.getBoundingClientRect(), x = mark.offsetLeft - ta.scrollLeft, y = mark.offsetTop - ta.scrollTop, h = mark.offsetHeight;
  m.remove();
  const left = r.left + Math.min(x, r.width), top = r.top + Math.max(0, Math.min(y, r.height - h));
  return { right: left, top, bottom: top + h };
}

// 線の点を間引く（Ramer–Douglas–Peucker．eps は割合の座標での許すずれ）
function simplify(pts, eps) {
  if (pts.length < 3) return pts.slice();
  const keep = new Uint8Array(pts.length);
  keep[0] = keep[pts.length - 1] = 1;
  const stack = [[0, pts.length - 1]];
  while (stack.length) {
    const [a, b] = stack.pop();
    const [ax, ay] = pts[a], [bx, by] = pts[b], dx = bx - ax, dy = by - ay, L = Math.hypot(dx, dy);
    let far = -1, dmax = 0;
    for (let i = a + 1; i < b; i++) {  // 両端が重なる（丸く囲んだ）ときは端からの距離
      const d = L < 1e-9 ? Math.hypot(pts[i][0] - ax, pts[i][1] - ay) : Math.abs(dy * (pts[i][0] - ax) - dx * (pts[i][1] - ay)) / L;
      if (d > dmax) { dmax = d; far = i; }
    }
    if (dmax > eps) { keep[far] = 1; stack.push([a, far], [far, b]); }
  }
  return pts.filter((_, i) => keep[i]);
}

class ClaudeComments extends HTMLElement {
  constructor() {
    super();
    this.items = [];
    this.rev = "";
    this.me = null;
    this.mode = false;
    this.openKey = null;   // やりとりの欄を開いている所
    this.draft = null;     // 書きかけの新しいコメント {key, quote, start, pos, anchor}
    this.pen = false;
    this.inkColor = INK[0];
    this.stroke = null;    // なぞっている線 {el, key, pts}
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `<style>${STYLE}</style>
      <div class="tools"><button class="mode" title="${T.modeTitle}">${COMMENT_ICON}<span>${T.mode}</span></button><button class="pen" title="${T.penTitle}" hidden>${PEN_ICON}<span>${T.pen}</span></button><button class="swatch" title="${T.color}" hidden><i></i></button><button class="tasksbtn" title="${T.tasksTitle}">${T.tasks(0)}</button><button class="collect" title="${T.collectTitle}">${T.collect(0)}</button></div>
      <div class="layer"><button class="selbtn" hidden title="${T.sel}" aria-label="${T.sel}">${COMMENT_ICON}</button><div class="inks"></div><div class="pins"></div><div class="badges"></div><div class="marks"></div><div class="cards"></div><div class="pop" hidden></div><div class="sheet" hidden></div><div class="tpop" hidden></div></div>`;
    const q = (s) => root.querySelector(s);
    this.$ = { mode: q(".mode"), collect: q(".collect"), sel: q(".selbtn"), badges: q(".badges"), pop: q(".pop"),
      pins: q(".pins"), marks: q(".marks"), cards: q(".cards"), sheet: q(".sheet"), tpop: q(".tpop"), tasksbtn: q(".tasksbtn"),
      pen: q(".pen"), swatch: q(".swatch"), inks: q(".inks") };
    this.$.pen.addEventListener("click", () => this.setPen(!this.pen));
    this.$.swatch.addEventListener("click", () => { this.inkColor = INK[(INK.indexOf(this.inkColor) + 1) % INK.length]; this.#swatch(); });
    this.#swatch();
    this.$.tasksbtn.addEventListener("click", () => this.toggleSheet());
    this.$.pins.addEventListener("click", (e) => { const b = e.target.closest(".pin"); if (b) this.show(b.dataset.key); });
    this.$.cards.addEventListener("click", (e) => { const b = e.target.closest(".card"); if (b) this.showTask(b.dataset.task); });
    this.$.marks.addEventListener("click", (e) => { const b = e.target.closest(".mark"); if (b) this.showTask(b.dataset.task); });
    this.$.tpop.addEventListener("click", (e) => this.#tpopClick(e));
    this.$.tpop.addEventListener("keydown", (e) => this.#popKey(e));
    this.$.tpop.addEventListener("input", (e) => { if (e.target.tagName === "TEXTAREA") this.#grow(e.target); });
    this.$.sheet.addEventListener("click", (e) => this.#sheetClick(e));
    this.$.sheet.addEventListener("keydown", (e) => this.#popKey(e));
    this.$.sheet.addEventListener("input", (e) => { if (e.target.tagName === "TEXTAREA") this.#grow(e.target); });
    this.$.mode.addEventListener("click", () => this.setMode(!this.mode));
    this.$.collect.addEventListener("click", () => this.collect());
    this.$.sel.addEventListener("mousedown", (e) => e.preventDefault());  // 選択を消さない
    this.$.sel.addEventListener("click", () => { if (this.sel) this.compose(this.sel); });
    this.$.badges.addEventListener("click", (e) => { const b = e.target.closest(".badge"); if (b) this.show(b.dataset.key); });
    this.$.pop.addEventListener("click", (e) => this.#popClick(e));
    this.$.pop.addEventListener("keydown", (e) => this.#popKey(e));
    this.$.pop.addEventListener("input", (e) => { if (e.target.tagName === "TEXTAREA") this.#grow(e.target); });
  }

  get api() { return this.getAttribute("api") || "/claude-dock/api/comments"; }
  get page() { return this.getAttribute("page") || ""; }

  connectedCallback() {
    const doc = this.ownerDocument;
    if (!doc.getElementById("claude-comments-style")) {
      const st = doc.createElement("style");
      st.id = "claude-comments-style";
      st.textContent = DOC_CSS;
      doc.head.appendChild(st);
    }
    this.onSel = () => this.#selection();
    this.onDown = (e) => { this.#outsideTask(e); this.#outsideClick(e); this.#modeClick(e); this.#quoteClick(e); };
    this.onKey = (e) => {
      if (e.key === "Escape") { if (this.mode) this.setMode(false); else if (this.pen) this.setPen(false); else { this.hide(); this.hideTask(); } }
      // Ctrl+Alt+M：選んだ文字があればそこにコメントを書く．無ければ「コメント」の札（押した所に書く）を入れる・外す．2026-12-07，residual-dof-autonomy の著者
      if (e.ctrlKey && e.altKey && !e.shiftKey && !e.metaKey && e.code === "KeyM") {
        e.preventDefault();
        this.#selection();
        if (this.sel) this.compose(this.sel); else this.setMode(!this.mode);
      }
    };
    this.onPenDown = (e) => this.#penDown(e);
    this.onPenMove = (e) => this.#penMove(e);
    this.onPenUp = (e) => this.#penUp(e);
    this.onDrag = (e) => { if (this.pen && e.target.closest?.("[data-comment-points]")) e.preventDefault(); };
    this.onMove = () => { if (!this.raf) this.raf = requestAnimationFrame(() => { this.raf = 0; this.place(); }); };
    doc.addEventListener("selectionchange", this.onSel);
    doc.addEventListener("select", this.onSel, true);  // textarea・input の中の選択
    doc.addEventListener("click", this.onDown, true);
    doc.addEventListener("pointerdown", this.onPenDown, true);
    doc.addEventListener("pointermove", this.onPenMove, true);
    doc.addEventListener("pointerup", this.onPenUp, true);
    doc.addEventListener("pointercancel", this.onPenUp, true);
    doc.addEventListener("dragstart", this.onDrag, true);
    doc.addEventListener("keydown", this.onKey);
    doc.addEventListener("scroll", this.onMove, true);
    doc.defaultView.addEventListener("resize", this.onMove);
    this.mo = new MutationObserver(this.onMove);
    this.mo.observe(doc.body, { childList: true, subtree: true, characterData: true });
    this.load();
    this.timer = setInterval(() => { if (doc.visibilityState === "visible") this.load(); }, +(this.getAttribute("poll") || 4000));
  }

  disconnectedCallback() {
    const doc = this.ownerDocument;
    doc.removeEventListener("selectionchange", this.onSel);
    doc.removeEventListener("select", this.onSel, true);
    doc.removeEventListener("click", this.onDown, true);
    doc.removeEventListener("pointerdown", this.onPenDown, true);
    doc.removeEventListener("pointermove", this.onPenMove, true);
    doc.removeEventListener("pointerup", this.onPenUp, true);
    doc.removeEventListener("pointercancel", this.onPenUp, true);
    doc.removeEventListener("dragstart", this.onDrag, true);
    doc.removeEventListener("keydown", this.onKey);
    doc.removeEventListener("scroll", this.onMove, true);
    doc.defaultView?.removeEventListener("resize", this.onMove);
    this.mo?.disconnect();
    clearInterval(this.timer);
  }

  // ---- サーバー ----
  async load(force = false) {
    const u = `${this.api}?page=${encodeURIComponent(this.page)}${force ? "" : `&rev=${encodeURIComponent(this.rev)}`}`;
    const r = await fetch(u).catch(() => null);
    if (!r || !r.ok) { this.hidden = !!r && r.status === 403; return; }
    const d = await r.json();
    if (d.same) return;
    this.rev = d.rev;
    this.items = d.items || [];
    this.me = d.me || this.me;
    this.pending = d.pending || 0;
    this.render();
  }

  async op(data) {
    const name = this.#guestName();
    const r = await fetch(this.api, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ page: this.page, ...(name ? { name } : {}), ...data }) }).catch(() => null);
    if (!r || !r.ok) {
      const msg = r ? ((await r.json().catch(() => ({}))).error || r.status) : "-";
      this.$.pop.insertAdjacentHTML("beforeend", `<div class="err">${escH(T.fail(msg))}</div>`);
      return null;
    }
    const c = (await r.json()).comment;
    await this.load(true);
    return c;
  }

  // 外から招いた人は，名前を一度聞いて覚える（書いた人として出す）
  #guestName() {
    if (this.me?.kind !== "guest") return "";
    let nm = "";
    try { nm = localStorage.getItem("claude-comments.name") || ""; } catch { /* 覚えられない環境 */ }
    if (!nm) {
      nm = (prompt(T.askName) || "").trim() || T.guest;
      try { localStorage.setItem("claude-comments.name", nm); } catch { /* 覚えられない環境 */ }
    }
    this.me = { ...this.me, name: nm };
    return nm;
  }

  // ---- 付ける ----
  setMode(on) {
    if (on && this.pen) this.setPen(false);
    this.mode = on;
    this.$.mode.classList.toggle("on", on);
    this.$.mode.querySelector("span").textContent = on ? T.modeOn : T.mode;
    this.ownerDocument.documentElement.toggleAttribute("data-claude-comment-mode", on);
  }

  // 欄の外を押したら欄を閉じる（書きかけの新しいコメントがあるときは閉じない）．2026-12-06，residual-dof-autonomy の著者
  // タスクシートも同じ（返事を書きかけのときは閉じない）．2026-12-06，著者「タスクシートなども関係ないところを押したら閉じる」
  #outsideClick(e) {
    if (this.mode || this.pen || e.composedPath().includes(this)) return;  // ペンでなぞり終えた後のクリックで，開いたばかりの欄を閉じない
    if (this.openKey && !this.$.pop.querySelector("textarea.new")?.value.trim()) this.hide();
    if (!this.$.sheet.hidden && ![...this.$.sheet.querySelectorAll("textarea")].some((x) => x.value.trim())) this.toggleSheet(false);
  }

  // その場のタスクは，その外（番号の印を除く）を押したら閉じる．書きかけがあれば閉じない
  #outsideTask(e) {
    if (!this.tpopTask) return;
    const path = e.composedPath();
    if (path.includes(this.$.tpop) || path.includes(this.$.marks) || path.includes(this.$.cards)) return;
    if (![...this.$.tpop.querySelectorAll("textarea")].some((x) => x.value.trim())) this.hideTask();
  }

  // 色の付いた文字（コメントの印）を押したら，そのコメントのカードをその場に開く．2026-12-07，residual-dof-autonomy の著者
  #quoteClick(e) {
    if (this.mode || this.pen || e.composedPath().includes(this)) return;
    const sel = this.ownerDocument.getSelection?.();
    if (sel && !sel.isCollapsed) return;  // 文字を選んだだけのとき
    for (const c of this.#active()) {
      const r = this.#range(c);
      if (!r) continue;
      for (const b of r.getClientRects()) {
        if (e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom) continue;
        // タスクに束ねたコメントの文字なら，そのタスクをその場に出す（番号を押したときと同じ．2026-12-17，residual-dof-autonomy の著者）
        const t = this.#bundle()[c.id];
        if (t) this.showTask(t.id, { range: r }); else this.show(c.key, { range: r, focus: c.id });
        return;
      }
    }
  }

  #modeClick(e) {
    // 色の付いた文字を押したときは #quoteClick が受け持つ（main の #markClick と同じ働き．その場にタスクを出すこちらを使う）
    if (!this.mode || e.composedPath().includes(this)) return;
    const el = e.target.closest?.("[data-comment-key]");
    if (!el) return;
    e.preventDefault();
    e.stopPropagation();
    if (el.hasAttribute("data-comment-points")) {  // 図・PDF のページなど：押した場所を指す
      const r = el.getBoundingClientRect();
      const pos = { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) };
      this.compose({ key: el.dataset.commentKey, pos });
    } else this.compose({ key: el.dataset.commentKey });
  }

  // 色の付いた文字（選んだ文字へのコメント）を押したとき：タスクに束ねてあればタスクシート，なければやりとりの欄を開く
  #markClick(e) {
    const sel = this.ownerDocument.getSelection();
    if (sel && !sel.isCollapsed) return;  // 文字を選んでいるとき
    const hit = (r) => [...r.getClientRects()].some((b) => e.clientX >= b.left && e.clientX <= b.right && e.clientY >= b.top && e.clientY <= b.bottom);
    const c = this.#active().find((x) => { const r = this.#range(x); return r && hit(r); });
    if (!c) return;
    const t = this.#bundle()[c.id];
    if (t) this.toggleSheet(true, t.id); else this.show(c.key);
  }

  // ---- ペン（手書きのコメント） ----
  setPen(on) {
    if (on && this.mode) this.setMode(false);
    this.pen = on;
    this.$.pen.classList.toggle("on", on);
    this.$.pen.querySelector("span").textContent = on ? T.penOn : T.pen;
    this.$.swatch.hidden = !on;
    this.ownerDocument.documentElement.toggleAttribute("data-claude-pen-mode", on);
  }

  #swatch() { this.$.swatch.querySelector("i").style.background = this.inkColor; }

  #penDown(e) {
    if (!this.pen || e.composedPath().includes(this) || (e.pointerType === "mouse" && e.button !== 0)) return;
    const el = e.target.closest?.("[data-comment-points]");
    if (!el || !el.dataset.commentKey) return;
    e.preventDefault();
    e.stopPropagation();
    // 別の所に書きかけがあれば，そちらは捨てて描き始める
    if (this.draft && (this.draft.key !== el.dataset.commentKey || !this.draft.anchor)) this.hide();
    this.stroke = { el, key: el.dataset.commentKey, pts: [], id: e.pointerId };
    try { e.target.setPointerCapture?.(e.pointerId); } catch { /* 捕まえられない要素 */ }
    this.#penAdd(e);
  }

  #penAdd(e) {
    const s = this.stroke, r = s.el.getBoundingClientRect();
    if (!r.width || !r.height) return;
    s.pts.push([Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (e.clientY - r.top) / r.height))]);
    this.#drawInks();
  }

  #penMove(e) {
    if (!this.stroke || e.pointerId !== this.stroke.id) return;
    e.preventDefault();
    for (const ev of e.getCoalescedEvents?.() || [e]) this.#penAdd(ev);
  }

  #penUp(e) {
    const s = this.stroke;
    if (!s || e.pointerId !== s.id) return;
    this.stroke = null;
    const r = s.el.getBoundingClientRect();
    const pts = simplify(s.pts, 2 / Math.max(r.width, r.height, 1)).map(([x, y]) => [+x.toFixed(4), +y.toFixed(4)]);
    if (pts.length < 2) { this.#drawInks(); return; }  // 点を打っただけ
    const d = this.draft && this.draft.key === s.key && this.draft.anchor?.kind === "pen" ? this.draft : null;
    if (d) { d.anchor.strokes.push(pts); this.#renderPop(); this.#drawInks(); return; }
    const last = pts[pts.length - 1];
    const anchor = { kind: "pen", color: this.inkColor, strokes: [pts] };
    if (s.el.tagName === "IMG") anchor.image = s.el.getAttribute("src");
    this.compose({ key: s.key, pos: { x: last[0], y: last[1] }, anchor });
  }

  async #addInk() {
    const d = this.draft, ta = this.$.pop.querySelector("textarea.new");
    if (!d) return;
    const text = ta?.value.trim() || T.inkDefault;
    this.draft = null;
    const c = await this.op({ op: "add", key: d.key, pos: d.pos, anchor: d.anchor, text });
    if (!c) this.draft = d;
    this.#drawInks();
  }

  // 手書きの線を，その要素の今の位置に重ねる（保存したもの・書きかけ・なぞっているもの）
  #drawInks() {
    const svg = this.$.inks, ns = "http://www.w3.org/2000/svg";
    const bundle = this.#bundle();
    const list = this.#active().filter((c) => c.anchor?.kind === "pen")
      .map((c) => ({ id: c.id, key: c.key, color: c.anchor.color || INK[0], strokes: c.anchor.strokes || (c.anchor.pts ? [c.anchor.pts] : []),
        cls: bundle[c.id] ? "" : c.state === "review" ? "review" : "" }));
    if (this.draft?.anchor?.kind === "pen") list.push({ id: "draft", key: this.draft.key, color: this.draft.anchor.color, strokes: this.draft.anchor.strokes, cls: "" });
    if (this.stroke) list.push({ id: "live", key: this.stroke.key, color: this.inkColor, strokes: [this.stroke.pts], cls: "" });
    svg.replaceChildren(...list.map((it) => {
      const r = this.#el(it.key)?.getBoundingClientRect();
      const g = document.createElementNS(ns, "svg");
      g.setAttribute("class", `ink ${it.cls}`);
      g.dataset.id = it.id;
      if (!r || !r.width || !r.height || r.bottom < 0 || r.top > innerHeight) { g.style.display = "none"; return g; }
      g.setAttribute("viewBox", "0 0 1 1");
      g.setAttribute("preserveAspectRatio", "none");
      Object.assign(g.style, { left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px`, height: `${r.height}px` });
      for (const pts of it.strokes) {
        const pl = document.createElementNS(ns, "polyline");
        pl.setAttribute("points", pts.map((p) => p.join(",")).join(" "));
        pl.style.stroke = it.color;
        g.appendChild(pl);
      }
      return g;
    }));
  }

  // 印の付いた所の中で文字を選んだら，そばにコメントのアイコンを出す
  #selection() {
    const doc = this.ownerDocument;
    let sel = null, rect = null;
    const act = doc.activeElement;
    if (isField(act) && act.closest("[data-comment-key]") && act.selectionEnd > act.selectionStart) {
      const el = act.closest("[data-comment-key]");
      sel = { key: el.dataset.commentKey, quote: act.value.slice(act.selectionStart, act.selectionEnd), start: act.selectionStart };
      rect = caretRect(act, act.selectionEnd);  // 選んだ文字の終わりの位置
    } else {
      const s = doc.getSelection();
      if (s && s.rangeCount && !s.isCollapsed) {
        const range = s.getRangeAt(0);
        const el = (range.commonAncestorContainer.nodeType === 1 ? range.commonAncestorContainer : range.commonAncestorContainer.parentElement)?.closest("[data-comment-key]");
        const quote = range.toString();
        if (el && quote.trim()) {
          const pre = doc.createRange();
          pre.setStart(el, 0);
          pre.setEnd(range.startContainer, range.startOffset);
          sel = { key: el.dataset.commentKey, quote, start: pre.toString().length };
          const rs = range.getClientRects();  // 選んだ範囲の最後の行の右端
          rect = rs.length ? rs[rs.length - 1] : range.getBoundingClientRect();
        }
      }
    }
    this.sel = sel;
    const b = this.$.sel;
    b.hidden = !sel;
    if (sel) {  // 選んだ文字の終わりのすぐ上（上に余地がなければすぐ下）
      b.style.left = `${Math.max(4, Math.min(rect.right + 2, innerWidth - 36))}px`;
      b.style.top = `${rect.top - 30 >= 4 ? rect.top - 30 : rect.bottom + 4}px`;
    }
  }

  compose(draft) {
    this.draft = draft;
    this.$.sel.hidden = true;
    // 文字を選んで書くときは，入力欄をその文字のそばに出す（2026-12-07，residual-dof-autonomy の著者）
    this.show(draft.key, { range: draft.quote ? this.#range(draft) : null });
  }

  // ---- 見せる ----
  #el(key) { return this.ownerDocument.querySelector(`[data-comment-key="${CSS.escape(key)}"]`); }
  #comments() { return this.items.filter((c) => (c.type || "comment") === "comment"); }
  #tasks() { return this.items.filter((c) => c.type === "task"); }
  #active() { return this.#comments().filter((c) => c.state !== "done"); }
  get #mode() { return this.getAttribute("tasks") || "sheet"; }
  // 束ねられているコメント → タスク（済んでいないもの）．タスクの番号は作った順
  #bundle() {
    const m = {};
    this.#tasks().forEach((t, i) => { t.no = i + 1; if (t.state !== "done") for (const r of t.refs || []) m[r] = t; });
    return m;
  }

  render() {
    const n = this.pending;
    this.$.collect.textContent = T.collect(n);
    this.$.collect.classList.toggle("has", n > 0);
    this.$.collect.hidden = !this.#dock();
    this.shadowRoot.querySelector(".tools").hidden = this.hasAttribute("no-tools");
    this.$.pen.hidden = !this.ownerDocument.querySelector("[data-comment-points]");
    const bundle = this.#bundle(), cards = this.#mode !== "sheet";
    const open = this.#tasks().filter((t) => t.state !== "done");
    this.$.tasksbtn.textContent = T.tasks(open.length);
    this.$.tasksbtn.classList.toggle("has", open.length > 0);
    this.dispatchEvent(new CustomEvent("claude-comments-change", {
      detail: { items: this.items, comments: this.#comments(), tasks: this.#tasks(), pending: n, open: open.length } }));
    const by = {};
    // 文字を選んで付け，タスクに束ねたコメントは，その文字の横（文書の脇）にタスクの番号を出す
    const marked = cards ? [] : this.#active().filter((c) => !c.pos && c.quote && bundle[c.id]);
    const markedIds = new Set(marked.map((c) => c.id));
    const nob = this.hasAttribute("no-badges");
    for (const c of this.#active()) if (!c.pos && !(cards && bundle[c.id]) && !markedIds.has(c.id) && !(nob && this.#range(c))) (by[c.key] ??= []).push(c);  // 場所を指したものはピンで出す
    this.$.badges.innerHTML = Object.entries(by).map(([k, cs]) => {
      const tied = cs.every((c) => bundle[c.id]);
      return `<button class="badge${tied ? " bundled" : cs.every((c) => c.state === "review") ? " review" : ""}" data-key="${escH(k)}" title="${escH(cs[0].text.slice(0, 60))}">${
        tied ? [...new Set(cs.map((c) => "#" + bundle[c.id].no))].join(" ") : cs.length}</button>`;
    }).join("");
    this.$.pins.innerHTML = this.#active().filter((c) => c.pos && !(cards && bundle[c.id])).map((c) =>
      `<button class="pin ${bundle[c.id] ? "bundled" : c.state}" data-key="${escH(c.key)}" data-id="${escH(c.id)}" title="${escH(c.text.slice(0, 60))}"></button>`).join("");
    this.$.marks.innerHTML = marked.map((c) => { const t = bundle[c.id];
      return `<button class="mark ${t.state}" data-id="${escH(c.id)}" data-task="${escH(t.id)}" title="${escH(t.text.slice(0, 80))}">#${t.no}</button>`; }).join("");
    this.$.cards.innerHTML = cards ? open.map((t) =>
      `<button class="card ${t.state}" data-task="${escH(t.id)}" title="${escH(t.text)}"><span class="no">#${t.no}</span><span>${escH(t.text.length > 60 ? t.text.slice(0, 60) + "…" : t.text)}</span></button>`).join("") : "";
    this.#highlight();
    this.place();
    if (this.openKey) this.#renderPop();
    if (!this.$.sheet.hidden) this.#renderSheet();
    if (this.tpopTask) this.#renderTpop();
  }

  // 札と欄を，所の今の位置に置き直す（スクロール・大きさの変化のたび）
  // コメントの指す所の画面上の位置（場所を指したものはその点，ほかは要素の右上）
  #anchor(c) {
    const r = this.#el(c.key)?.getBoundingClientRect();
    if (!r || (!r.width && !r.height)) return null;
    return c.pos ? { x: r.left + c.pos.x * r.width, y: r.top + c.pos.y * r.height } : { x: r.right - 12, y: r.top - 10 };
  }

  place() {
    this.#drawInks();
    for (const p of this.$.pins.children) {
      const c = this.items.find((x) => x.id === p.dataset.id), a = c && this.#anchor(c);
      p.hidden = !a || a.y < 0 || a.y > innerHeight;
      if (!p.hidden) { p.style.left = `${a.x}px`; p.style.top = `${a.y}px`; }
    }
    for (const k of this.$.cards.children) {  // タスクの札：束ねた最初のコメントの所
      const t = this.items.find((x) => x.id === k.dataset.task);
      const c = t && (t.refs || []).map((r) => this.items.find((x) => x.id === r)).find(Boolean);
      const a = c && this.#anchor(c);
      k.hidden = !a || a.y < 0 || a.y > innerHeight;
      if (!k.hidden) { k.style.left = `${Math.min(a.x + (c.pos ? 12 : -200), innerWidth - 250)}px`; k.style.top = `${Math.max(2, a.y - 10)}px`; }
    }
    // タスクの番号：束ねた文字の高さで，文書（所の要素）の左脇に．重なれば下へずらす
    const ms = [...this.$.marks.children].map((m) => {
      const c = this.items.find((x) => x.id === m.dataset.id);
      const er = c && this.#el(c.key)?.getBoundingClientRect();
      // 本文が直って文字が見つからないときは，所の頭の高さに
      const r = (c && this.#range(c)?.getClientRects()[0]) || (er && (er.width || er.height) ? { top: er.top, bottom: er.top + 18 } : null);
      return { m, r, er };
    }).sort((a, b) => (a.r?.top ?? 1e9) - (b.r?.top ?? 1e9));
    const last = {};
    for (const { m, r, er } of ms) {
      m.hidden = !r || !er || r.bottom < 0 || r.top > innerHeight;
      if (m.hidden) continue;
      // 左脇に（右は Claude の欄とかぶる．2026-12-07）．左に入らなければ右脇
      const w = m.offsetWidth || 28, left = er.left - w - 8 >= 2;
      const x = left ? er.left - w - 8 : Math.min(er.right + 8, innerWidth - w - 4), side = left ? "l" : "r";
      const y = Math.max(r.top, (last[side] ?? -1e9) + 20);
      last[side] = y;
      m.style.left = `${x}px`; m.style.top = `${y}px`;
    }
    if (this.tpopTask) {  // その場のタスク：押した番号の下に（入らなければ上に）
      const m = this.tpopRange || [...this.$.marks.children, ...this.$.cards.children].find((x) => x.dataset.task === this.tpopTask && !x.hidden);
      const r = m?.getBoundingClientRect(), p = this.$.tpop, w = p.offsetWidth || 360, h = p.offsetHeight || 200;
      if (r && (r.width || r.height)) {
        p.style.left = `${Math.min(Math.max(8, r.left), innerWidth - w - 8)}px`;
        p.style.top = `${r.bottom + 6 + h <= innerHeight - 8 ? r.bottom + 6 : Math.max(8, r.top - h - 6)}px`;
      }
    }
    for (const b of this.$.badges.children) {
      const el = this.#el(b.dataset.key);
      const r = el?.getBoundingClientRect();
      b.hidden = !r || (!r.width && !r.height) || r.bottom < 0 || r.top > innerHeight;
      if (!b.hidden) { b.style.left = `${Math.min(r.right - 12, innerWidth - 30)}px`; b.style.top = `${Math.max(2, r.top - 10)}px`; }
    }
    if (this.openKey) {
      const el = this.#el(this.openKey), rr = (this.openRange || el)?.getBoundingClientRect();  // 印を押して開いたときは，その文字のそばに
      const r = rr && (rr.width || rr.height) ? rr : null;
      if (!r && this.openHad) { this.hide(); return; }  // 開いた所が消えた（閉じた欄の中など）：欄も閉じる
      const p = this.$.pop, w = p.offsetWidth || 360, h = p.offsetHeight || 200;
      let x = r ? Math.min(Math.max(8, r.right - w), innerWidth - w - 8) : 8;
      const below = r ? r.bottom + 6 : 8, above = r ? r.top - h - 6 : -1;
      let y = below + h <= innerHeight - 8 ? below : above >= 8 ? above : null;
      if (y === null && r) {  // 上下に入らない（縦に長い所）：所の横に置いて，所に重ねない
        if (r.left - w - 8 >= 8) x = r.left - w - 8;
        else if (r.right + w + 8 <= innerWidth - 8) x = r.right + 8;
        y = Math.min(Math.max(8, r.top), Math.max(8, innerHeight - h - 8));
      }
      p.style.left = `${x}px`;
      p.style.top = `${y ?? Math.max(8, innerHeight - h - 8)}px`;
    }
  }

  #highlight() {
    if (!globalThis.CSS?.highlights || typeof Highlight === "undefined") return;
    // 黄＝まだ，青＝Claude が応えて確認待ち（コメントかその束ねたタスク），紫＝Claude の返事の後に人が書き足した
    const open = [], replied = [], review = [];
    const bundle = this.#bundle();
    for (const c of this.#active()) {
      const r = this.#range(c);
      if (!r) continue;
      const t = bundle[c.id];  // 束ねたタスク
      if (c.state === "review" || t?.state === "review") review.push(r);
      else if ([...(c.replies || []), ...(t?.replies || [])].some((x) => AGENT_KINDS.includes(x.by?.kind))) replied.push(r);
      else open.push(r);
    }
    CSS.highlights.set("claude-comment", new Highlight(...open));
    CSS.highlights.set("claude-comment-replied", new Highlight(...replied));
    CSS.highlights.set("claude-comment-review", new Highlight(...review));
  }

  // 選んだ文字の今の位置（本文が直っていれば quote で探し直す）
  #range(c) {
    const el = c.quote && this.#el(c.key);
    if (!el || isField(el) || el.querySelector("textarea, input")) return null;
    const text = el.textContent;
    let i = text.slice(c.start, c.start + c.quote.length) === c.quote ? c.start : text.indexOf(c.quote);
    if (i < 0) return null;
    const doc = this.ownerDocument, w = doc.createTreeWalker(el, NodeFilter.SHOW_TEXT), r = doc.createRange();
    let pos = 0, n, set = false;
    const end = i + c.quote.length;
    while ((n = w.nextNode())) {
      const len = n.data.length;
      if (!set && i <= pos + len) { r.setStart(n, i - pos); set = true; }
      if (set && end <= pos + len) { r.setEnd(n, end - pos); return r; }
      pos += len;
    }
    return null;
  }

  show(key, { range = null, focus = null } = {}) {
    this.openKey = key;
    this.openRange = range;    // 印の文字を押して開いたとき：カードをその文字のそばに置く
    this.focusComment = focus; // そのとき押したコメント（目立たせて見える所へ）
    this.openHad = !!this.#el(key);
    this.$.pop.hidden = false;
    this.#renderPop();
    this.place();
    const card = focus && this.$.pop.querySelector(`.c[data-id="${CSS.escape(focus)}"]`);
    if (card) { card.scrollIntoView({ block: "nearest" }); return; }
    this.$.pop.querySelector("textarea.new, textarea")?.focus();
  }

  hide() {
    this.openKey = null;
    this.openRange = null;
    this.focusComment = null;
    this.draft = null;
    this.$.pop.hidden = true;
  }

  #renderPop() {
    const key = this.openKey;
    // 文字のそばに開いたとき（印を押した・文字を選んで書く）は，その一件だけを出す（同じ所のほかのコメントは並べない）．2026-12-07
    const cs = this.#comments().filter((c) => c.key === key && (!this.openRange || c.id === this.focusComment)), bundle = this.#bundle();
    const mine = (by) => this.me && !AGENT_KINDS.includes(by.kind) && by.name === this.me.name;
    const msg = (by, t, text, edit) => `<div class="m"><span class="by${AGENT_KINDS.includes(by.kind) ? ` ${by.kind}` : ""}">${escH(by.name)}</span><span class="t">${fmt(t)}</span>${
      mine(by) ? `<span class="mine"><button data-a="edit" data-i="${edit}">${T.edit}</button>${edit === "" ? `<button data-a="del">${T.del}</button>` : ""}</span>` : ""}<br>${escH(text)}</div>`;
    const draft = this.draft && this.draft.key === key
      ? `<div class="c">${this.draft.quote ? `<div class="q">「${escH(this.draft.quote.slice(0, 80))}」</div>` : this.draft.anchor?.kind === "pen" ? `<div class="q">${T.ink}（${this.draft.anchor.strokes.length}）</div>` : this.draft.pos ? `<div class="q">${T.point}</div>` : ""}<textarea class="new" placeholder="${T.newPh}"></textarea>${
        this.draft.anchor?.kind === "pen" ? `<div class="inkrow"><button data-a="inkundo">${T.inkUndo}</button><button data-a="inkadd">${T.inkAdd}</button></div>` : ""}</div>` : "";
    const fresh = this.$.pop.querySelector("textarea.new")?.value || "";  // 書きかけは描き直しても残す
    const replies = Object.fromEntries([...this.$.pop.querySelectorAll("textarea.reply")].map((x) => [x.closest(".c").dataset.id, x.value]));
    const label = this.#el(key)?.dataset.commentLabel || key;
    this.$.pop.innerHTML = `<div class="head"><span>${escH(label)}</span><button class="x" data-a="close" title="${T.close}" aria-label="${T.close}">−</button></div>${draft}` + cs.map((c) => `
      <div class="c ${c.state}${c.id === this.focusComment ? " focus" : ""}" data-id="${escH(c.id)}">
        ${c.quote ? `<div class="q" data-a="flash">「${escH(c.quote.length > 80 ? c.quote.slice(0, 80) + "…" : c.quote)}」</div>` : ""}
        ${msg(c.by, c.t, c.text, "")}
        ${c.replies.map((r, i) => `<div class="r">${msg(r.by, r.t, r.text, String(i))}</div>`).join("")}
        ${c.note ? `<div class="note">${escH(c.note)}</div>` : ""}
        ${bundle[c.id] ? `<div class="note"><a data-a="task" data-task="${escH(bundle[c.id].id)}">${escH(T.bundled(bundle[c.id].no))}：${escH(bundle[c.id].text.slice(0, 40))}</a></div>`
          : `<div class="row"><span class="st">${T.states[c.state]}</span>${c.state === "done" ? `<button data-a="open">${T.reopen}</button>` : `<button data-a="done">${T.done}</button>`}</div>
        ${c.state === "done" ? "" : `<textarea class="reply" placeholder="${T.replyPh}"></textarea>`}`}
      </div>`).join("");
    const nt = this.$.pop.querySelector("textarea.new");
    if (nt) nt.value = fresh;
    for (const x of this.$.pop.querySelectorAll("textarea.reply")) x.value = replies[x.closest(".c").dataset.id] || "";
  }

  #grow(ta) { ta.style.height = "auto"; ta.style.height = `${Math.min(ta.scrollHeight + 2, 200)}px`; }

  async #popClick(e) {
    const b = e.target.closest("[data-a]");
    if (!b) return;
    const a = b.dataset.a, id = b.closest(".c")?.dataset.id, c = this.items.find((x) => x.id === id);
    if (a === "close") { this.hide(); return this.#drawInks(); }
    if (a === "inkadd") return this.#addInk();
    if (a === "inkundo" && this.draft?.anchor) {
      this.draft.anchor.strokes.pop();
      if (!this.draft.anchor.strokes.length) this.hide(); else this.#renderPop();
      return this.#drawInks();
    }
    if (a === "task") return this.toggleSheet(true, b.dataset.task);
    if (a === "done") return this.op({ op: "state", id, state: "done" });
    if (a === "open") return this.op({ op: "state", id, state: "open" });
    if (a === "del" && confirm(T.delAsk)) return this.op({ op: "delete", id });
    if (a === "flash" && c) {
      const r = this.#range(c), el = this.#el(c.key);
      el?.scrollIntoView({ block: "center", behavior: "smooth" });
      if (r && globalThis.CSS?.highlights) { CSS.highlights.set("claude-comment-flash", new Highlight(r)); setTimeout(() => CSS.highlights.delete("claude-comment-flash"), 1500); }
      if (isField(el) && c.quote) { const i = el.value.indexOf(c.quote); if (i >= 0) { el.focus(); el.setSelectionRange(i, i + c.quote.length); } }
    }
    if (a === "edit" && c) {  // その場で直す欄に変える
      const i = b.dataset.i, old = i === "" ? c.text : c.replies[+i].text;
      const m = b.closest(".m");
      m.innerHTML = `<textarea class="fix" data-i="${i}">${escH(old)}</textarea>`;
      const ta = m.querySelector("textarea");
      this.#grow(ta);
      ta.focus();
    }
  }

  // Enter で送る（かな漢字変換の確定では送らない）．Shift+Enter で改行
  async #popKey(e) {
    const ta = e.target;
    if (ta.tagName !== "TEXTAREA" || e.key !== "Enter" || e.shiftKey || e.isComposing || e.keyCode === 229) return;
    e.preventDefault();
    const text = ta.value.trim();
    if (!text) return;
    const id = (ta.closest(".c") || ta.closest(".task"))?.dataset.id;
    ta.disabled = true;
    if (ta.classList.contains("new")) {
      const d = this.draft;
      this.draft = null;
      const c = await this.op({ op: "add", key: d.key, quote: d.quote, start: d.start, pos: d.pos, ...(d.anchor ? { anchor: d.anchor } : {}), text });
      if (!c) { this.draft = d; ta.disabled = false; }
    } else if (ta.classList.contains("fix")) {
      const i = ta.dataset.i;
      await this.op({ op: "edit", id, text, ...(i === "" ? {} : { i: +i }) });
    } else {  // 送ったら欄を空にする（描き直しても書きかけとして戻さない）．送れなかったら戻す．2026-12-06
      const was = ta.value;
      ta.value = "";
      if (!(await this.op({ op: "reply", id, text }))) { ta.value = was; ta.disabled = false; }
    }
  }

  // ---- タスクシート ----
  toggleSheet(open = this.$.sheet.hidden, taskId = null) {
    this.$.sheet.hidden = !open;
    this.focusTask = taskId || (open ? this.focusTask : null);
    if (open) {
      this.#renderSheet();
      if (taskId) { this.$.sheet.querySelector(`.task[data-id="${CSS.escape(taskId)}"]`)?.scrollIntoView({ block: "nearest" }); this.#flashTask(taskId); }
    }
  }

  #renderSheet() {
    const tasks = this.#tasks(), byId = Object.fromEntries(this.items.map((x) => [x.id, x]));
    this.#bundle();
    const drafts = Object.fromEntries([...this.$.sheet.querySelectorAll("textarea.reply")].map((x) => [x.closest(".task").dataset.id, x.value]));
    const wasOpen = this.$.sheet.querySelector(".donebox")?.open;
    const one = (t) => this.#taskHtml(t, byId);
    const live = tasks.filter((t) => t.state !== "done"), done = tasks.filter((t) => t.state === "done");
    this.$.sheet.innerHTML = `<div class="head"><span>${T.sheet}（${live.length}）</span><button class="x" data-a="sheetclose" title="${T.close}" aria-label="${T.close}">−</button></div>`
      + (live.length ? live.map(one).join("") : `<div class="empty">${T.noTasks}</div>`)
      + (done.length ? `<details class="donebox"${wasOpen ? " open" : ""}><summary>${T.doneTasks(done.length)}</summary>${done.map(one).join("")}</details>` : "");
    for (const x of this.$.sheet.querySelectorAll("textarea.reply")) x.value = drafts[x.closest(".task").dataset.id] || "";
  }

  // 1つのタスク（シートとその場の欄で同じ形）
  #taskHtml(t, byId) {
    const msg = (by, tm, text) => `<div class="m"><span class="by${AGENT_KINDS.includes(by.kind) ? ` ${by.kind}` : ""}">${escH(by.name)}</span><span class="t">${fmt(tm)}</span><br>${escH(text)}</div>`;
    const refLabel = (c) => {
      const label = this.#el(c.key)?.dataset.commentLabel || c.key;
      return `${label}：${c.quote ? `「${c.quote.slice(0, 30)}」` : c.anchor?.kind === "pen" ? T.ink : c.pos ? T.point : ""} ${c.text.slice(0, 40)}`;
    };
    const q = t.text.startsWith("質問：");
    return `<div class="task ${t.state}${t.id === this.focusTask ? " focus" : ""}" data-id="${escH(t.id)}">
        <div class="tt" data-a="flash"><span class="no">#${t.no}</span><span class="tx">${q ? `<span class="qmark">${T.question}</span>${escH(t.text.slice(3))}` : escH(t.text)}</span>${t.state === "done" ? "" : `<button class="ok" data-a="done" title="${T.check}" aria-label="${T.check}">${CHECK_ICON}</button>`}</div>
        ${t.note ? `<div class="note">${escH(t.note)}</div>` : ""}
        <div class="refs">${(t.refs || []).map((r) => byId[r]).filter(Boolean).map((c) => `<a data-a="ref" data-ref="${escH(c.id)}" title="${escH(c.text)}">${escH(refLabel(c))}</a>`).join("")}</div>
        ${t.replies.map((r) => `<div class="r">${msg(r.by, r.t, r.text)}</div>`).join("")}
        <div class="row"><span class="st">${T.taskStates[t.state]}</span>${t.state === "done" ? `<button data-a="open">${T.reopen}</button>` : ""}</div>
        ${t.state === "done" ? "" : `<textarea class="reply" placeholder="${T.replyPh}"></textarea>`}
      </div>`;
  }

  // ---- その場のタスク（番号を押したとき） ----
  showTask(id, { range = null } = {}) {
    this.hide();
    this.tpopTask = id;
    this.tpopRange = range;  // 文字を押して開いたとき：その文字の下に出す
    this.$.tpop.hidden = false;
    this.#renderTpop();
    this.place();
  }

  hideTask() {
    this.tpopTask = null;
    this.tpopRange = null;
    this.$.tpop.hidden = true;
  }

  #renderTpop() {
    const t = this.#tasks().find((x) => x.id === this.tpopTask);
    if (!t) return this.hideTask();
    this.#bundle();
    const byId = Object.fromEntries(this.items.map((x) => [x.id, x]));
    const draft = this.$.tpop.querySelector("textarea.reply")?.value || "";
    this.$.tpop.innerHTML = `<div class="head"><span>${T.task}</span><button class="all" data-a="all">${T.allTasks}</button><button class="x" data-a="tpclose" title="${T.close}" aria-label="${T.close}">−</button></div>`
      + this.#taskHtml(t, byId).replace(' focus"', '"');
    const ta = this.$.tpop.querySelector("textarea.reply");
    if (ta) ta.value = draft;
  }

  async #tpopClick(e) {
    const b = e.target.closest("[data-a]");
    if (!b) return;
    const a = b.dataset.a, id = this.tpopTask;
    if (a === "tpclose") return this.hideTask();
    if (a === "all") { this.hideTask(); return this.toggleSheet(true, id); }
    if (a === "done") { const r = await this.op({ op: "state", id, state: "done" }); if (r) this.hideTask(); return r; }
    if (a === "open") return this.op({ op: "state", id, state: "open" });
    if (a === "flash") return this.#flashTask(id);
    if (a === "ref") return this.#flashComments([b.dataset.ref]);
  }

  async #sheetClick(e) {
    const b = e.target.closest("[data-a]");
    if (!b) return;
    const a = b.dataset.a, id = b.closest(".task")?.dataset.id;
    if (a === "sheetclose") return this.toggleSheet(false);
    if (a === "done") return this.op({ op: "state", id, state: "done" });
    if (a === "open") return this.op({ op: "state", id, state: "open" });
    if (a === "flash") { this.focusTask = id; this.#renderSheet(); return this.#flashTask(id); }
    if (a === "ref") return this.#flashComments([b.dataset.ref]);
  }

  // タスクに束ねたコメントの所まで送って光らせる
  #flashTask(id) {
    const t = this.items.find((x) => x.id === id);
    if (t) this.#flashComments(t.refs || []);
  }

  #flashComments(ids) {
    const cs = ids.map((r) => this.items.find((x) => x.id === r)).filter(Boolean);
    if (!cs.length) return;
    this.#el(cs[0].key)?.scrollIntoView({ block: "center", behavior: "smooth" });
    const ranges = cs.map((c) => this.#range(c)).filter(Boolean);
    if (ranges.length && globalThis.CSS?.highlights) {
      CSS.highlights.set("claude-comment-flash", new Highlight(...ranges));
      setTimeout(() => CSS.highlights.delete("claude-comment-flash"), 1800);
    }
    const marks = [...this.$.pins.querySelectorAll(".pin"), ...this.$.badges.querySelectorAll(".badge")]
      .filter((m) => cs.some((c) => m.dataset.id === c.id || (!c.pos && m.dataset.key === c.key)));
    for (const g of this.$.inks.children) if (cs.some((c) => c.id === g.dataset.id)) marks.push(g);
    marks.forEach((m) => m.classList.add("flash"));
    setTimeout(() => marks.forEach((m) => m.classList.remove("flash")), 1800);
    setTimeout(() => this.place(), 400);
  }

  // ---- 回収 ----
  #dock() {
    try {
      return this.ownerDocument.querySelector("claude-dock") || (window.parent !== window && window.parent.document.querySelector("claude-dock")) || null;
    } catch { return null; }  // 別のオリジンの親
  }

  collect() {
    const dock = this.#dock();
    if (!dock) { alert(T.noDock); return; }
    dock.ask(this.page ? `${T.ask}（ページ: ${this.page}）` : T.ask);
  }
}

if (!customElements.get("claude-comments")) customElements.define("claude-comments", ClaudeComments);
export { ClaudeComments };
