// <claude-comments>：アプリの画面にコメントを付け，Claude に回収してもらう部品（2026-12-03．tat app の定義・図のページのコメントを汎用にしたもの）．
//
//   <script type="module" src="/claude-dock/comments.js"></script>
//   <claude-comments page="定義"></claude-comments>
//   <section data-comment-key="theme1.definition" data-comment-label="テーマ 1・定義">…</section>   ← コメントを付けられる所に印（label は見出し．無ければ key）
//
// 付け方
//   - 印の付いた所の中で文字を選ぶ → そばに出るコメントのアイコン（吹き出し）を押す（選んだ文字へのコメント．textarea・input の中の選択も使える）
//   - 「コメント」を押してコメントの状態にし，印の付いた所を押す（その所全体へのコメント．Esc かもう一度押すと抜ける）
// 見え方
//   - コメントのある所の右上に件数の札（未回収は黄，Claude が応えて確認待ちは青）．押すとやりとりの欄が開く
//   - 選んだ文字には色が付く（CSS Custom Highlight API．textarea の中には付かない）
//   - 「回収 n」は Claude の回収待ちの数（アプリ全体）．押すと同じ画面か親の画面の <claude-dock> に「コメントを回収して」を送る
// 属性：api（既定 /claude-dock/api/comments），page（ページの名前．コメントはページごと），poll（読み直す間隔のミリ秒，既定 4000），
//       no-tools（左下の「コメント」「回収」を出さない．アプリが自前のボタンから compose()・collect() を呼ぶとき）
// プロパティ・メソッド：items（このページのコメント），pending（アプリ全体の回収待ちの数），compose({key, quote?, start?})，collect()
// 知らせ："claude-comments-change"（detail: {items, pending}．読み直して変わったとき）
// 位置は CSS で外から変えられる（claude-comments { left: auto; right: 16px } など．既定は左下）

const T = {
  mode: "コメント", modeOn: "コメント中", modeTitle: "押してから，コメントを付けたい所を押す（Esc で抜ける）",
  collect: (n) => `回収 ${n}`, collectTitle: "Claude にコメントを回収してもらう（回収待ちの数）",
  ask: "コメントを回収して", sel: "選んだ文字にコメント",
  newPh: "コメント（Enter で付ける．改行は Shift+Enter）", replyPh: "返事（Enter で送る）",
  states: { open: "未回収", review: "確認待ち", done: "済み" },
  done: "済みにする", reopen: "開き直す", edit: "直す", del: "消す", close: "閉じる", delAsk: "このコメントを消しますか？",
  fail: (s) => `書けませんでした（${s}）`, noDock: "Claude の欄が見つかりません",
  askName: "コメントに付ける名前を入れてください", guest: "共著者",
};

// コメントのアイコン（tat app の図のページの道具と同じ吹き出し．アプリ側のボタンにも使えるよう export する）
export const COMMENT_ICON = `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>`;

const STYLE = `
:host { position: fixed; left: 16px; bottom: 16px; z-index: 15; font-family: system-ui, "Hiragino Sans", "Noto Sans JP", sans-serif; font-size: 13px; color: #1f2328; }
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
.pop .head span { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pop .head button { width: 4.5em; font-size: 12px; padding: 2px 0; }
.c { border: 1px solid #e5e7eb; border-radius: 8px; padding: 6px 8px; display: flex; flex-direction: column; gap: 4px; }
.c.done { opacity: .6; }
.q { color: #6b7280; font-size: 12px; cursor: pointer; }
.q:hover { text-decoration: underline; }
.m { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.5; }
.m .by { font-weight: 600; margin-right: 6px; }
.m .by.claude { color: #b4532a; }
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
`;

// 印の付いた所にかける色（ページの文書に入れる．::highlight は影の中からは効かない）
const DOC_CSS = `
::highlight(claude-comment) { background: rgba(250, 204, 21, .45); }
::highlight(claude-comment-review) { background: rgba(96, 165, 250, .35); }
::highlight(claude-comment-flash) { background: rgba(217, 119, 87, .55); }
html[data-claude-comment-mode] [data-comment-key] { cursor: crosshair; }
html[data-claude-comment-mode] [data-comment-key]:hover { outline: 2px dashed #d97757; outline-offset: 2px; }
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

class ClaudeComments extends HTMLElement {
  constructor() {
    super();
    this.items = [];
    this.rev = "";
    this.me = null;
    this.mode = false;
    this.openKey = null;   // やりとりの欄を開いている所
    this.draft = null;     // 書きかけの新しいコメント {key, quote, start}
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `<style>${STYLE}</style>
      <div class="tools"><button class="mode" title="${T.modeTitle}">${COMMENT_ICON}<span>${T.mode}</span></button><button class="collect" title="${T.collectTitle}">${T.collect(0)}</button></div>
      <div class="layer"><button class="selbtn" hidden title="${T.sel}" aria-label="${T.sel}">${COMMENT_ICON}</button><div class="badges"></div><div class="pop" hidden></div></div>`;
    const q = (s) => root.querySelector(s);
    this.$ = { mode: q(".mode"), collect: q(".collect"), sel: q(".selbtn"), badges: q(".badges"), pop: q(".pop") };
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
    this.onDown = (e) => this.#modeClick(e);
    this.onKey = (e) => { if (e.key === "Escape") { if (this.mode) this.setMode(false); else this.hide(); } };
    this.onMove = () => { if (!this.raf) this.raf = requestAnimationFrame(() => { this.raf = 0; this.place(); }); };
    doc.addEventListener("selectionchange", this.onSel);
    doc.addEventListener("select", this.onSel, true);  // textarea・input の中の選択
    doc.addEventListener("click", this.onDown, true);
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
    this.mode = on;
    this.$.mode.classList.toggle("on", on);
    this.$.mode.querySelector("span").textContent = on ? T.modeOn : T.mode;
    this.ownerDocument.documentElement.toggleAttribute("data-claude-comment-mode", on);
  }

  #modeClick(e) {
    if (!this.mode || e.composedPath().includes(this)) return;
    const el = e.target.closest?.("[data-comment-key]");
    if (!el) return;
    e.preventDefault();
    e.stopPropagation();
    this.compose({ key: el.dataset.commentKey });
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
    this.show(draft.key);
  }

  // ---- 見せる ----
  #el(key) { return this.ownerDocument.querySelector(`[data-comment-key="${CSS.escape(key)}"]`); }
  #active() { return this.items.filter((c) => c.state !== "done"); }

  render() {
    const n = this.pending;
    this.$.collect.textContent = T.collect(n);
    this.$.collect.classList.toggle("has", n > 0);
    this.$.collect.hidden = !this.#dock();
    this.shadowRoot.querySelector(".tools").hidden = this.hasAttribute("no-tools");
    this.dispatchEvent(new CustomEvent("claude-comments-change", { detail: { items: this.items, pending: n } }));
    const by = {};
    for (const c of this.#active()) (by[c.key] ??= []).push(c);
    this.$.badges.innerHTML = Object.entries(by).map(([k, cs]) =>
      `<button class="badge${cs.every((c) => c.state === "review") ? " review" : ""}" data-key="${escH(k)}" title="${escH(cs[0].text.slice(0, 60))}">${cs.length}</button>`).join("");
    this.#highlight();
    this.place();
    if (this.openKey) this.#renderPop();
  }

  // 札と欄を，所の今の位置に置き直す（スクロール・大きさの変化のたび）
  place() {
    for (const b of this.$.badges.children) {
      const el = this.#el(b.dataset.key);
      const r = el?.getBoundingClientRect();
      b.hidden = !r || (!r.width && !r.height) || r.bottom < 0 || r.top > innerHeight;
      if (!b.hidden) { b.style.left = `${Math.min(r.right - 12, innerWidth - 30)}px`; b.style.top = `${Math.max(2, r.top - 10)}px`; }
    }
    if (this.openKey) {
      const r = this.#el(this.openKey)?.getBoundingClientRect();
      const p = this.$.pop, w = p.offsetWidth || 360, h = p.offsetHeight || 200;
      const x = r ? Math.min(Math.max(8, r.right - w), innerWidth - w - 8) : 8;
      const below = r ? r.bottom + 6 : 8;
      p.style.left = `${x}px`;
      p.style.top = `${below + h > innerHeight - 8 ? Math.max(8, (r ? r.top : innerHeight) - h - 6) : below}px`;
    }
  }

  #highlight() {
    if (!globalThis.CSS?.highlights || typeof Highlight === "undefined") return;
    const open = [], review = [];
    for (const c of this.#active()) {
      const r = this.#range(c);
      if (r) (c.state === "review" ? review : open).push(r);
    }
    CSS.highlights.set("claude-comment", new Highlight(...open));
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

  show(key) {
    this.openKey = key;
    this.$.pop.hidden = false;
    this.#renderPop();
    this.place();
    this.$.pop.querySelector("textarea.new, textarea")?.focus();
  }

  hide() {
    this.openKey = null;
    this.draft = null;
    this.$.pop.hidden = true;
  }

  #renderPop() {
    const key = this.openKey;
    const cs = this.items.filter((c) => c.key === key);
    const mine = (by) => this.me && by.kind !== "claude" && by.name === this.me.name;
    const msg = (by, t, text, edit) => `<div class="m"><span class="by${by.kind === "claude" ? " claude" : ""}">${escH(by.name)}</span><span class="t">${fmt(t)}</span>${
      mine(by) ? `<span class="mine"><button data-a="edit" data-i="${edit}">${T.edit}</button>${edit === "" ? `<button data-a="del">${T.del}</button>` : ""}</span>` : ""}<br>${escH(text)}</div>`;
    const draft = this.draft && this.draft.key === key
      ? `<div class="c">${this.draft.quote ? `<div class="q">「${escH(this.draft.quote.slice(0, 80))}」</div>` : ""}<textarea class="new" placeholder="${T.newPh}"></textarea></div>` : "";
    const fresh = this.$.pop.querySelector("textarea.new")?.value || "";  // 書きかけは描き直しても残す
    const replies = Object.fromEntries([...this.$.pop.querySelectorAll("textarea.reply")].map((x) => [x.closest(".c").dataset.id, x.value]));
    const label = this.#el(key)?.dataset.commentLabel || key;
    this.$.pop.innerHTML = `<div class="head"><span>${escH(label)}</span><button data-a="close">${T.close}</button></div>${draft}` + cs.map((c) => `
      <div class="c ${c.state}" data-id="${escH(c.id)}">
        ${c.quote ? `<div class="q" data-a="flash">「${escH(c.quote.length > 80 ? c.quote.slice(0, 80) + "…" : c.quote)}」</div>` : ""}
        ${msg(c.by, c.t, c.text, "")}
        ${c.replies.map((r, i) => `<div class="r">${msg(r.by, r.t, r.text, String(i))}</div>`).join("")}
        ${c.note ? `<div class="note">${escH(c.note)}</div>` : ""}
        <div class="row"><span class="st">${T.states[c.state]}</span>${c.state === "done" ? `<button data-a="open">${T.reopen}</button>` : `<button data-a="done">${T.done}</button>`}</div>
        ${c.state === "done" ? "" : `<textarea class="reply" placeholder="${T.replyPh}"></textarea>`}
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
    if (a === "close") return this.hide();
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
    const id = ta.closest(".c")?.dataset.id;
    ta.disabled = true;
    if (ta.classList.contains("new")) {
      const d = this.draft;
      this.draft = null;
      const c = await this.op({ op: "add", key: d.key, quote: d.quote, start: d.start, text });
      if (!c) { this.draft = d; ta.disabled = false; }
    } else if (ta.classList.contains("fix")) {
      const i = ta.dataset.i;
      await this.op({ op: "edit", id, text, ...(i === "" ? {} : { i: +i }) });
    } else {
      await this.op({ op: "reply", id, text });
    }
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
