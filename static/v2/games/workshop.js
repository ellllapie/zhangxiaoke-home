// 工作间：列出每份活；点开看预览、改字、批注，一起发回去让工作间里的我接着改。
const $app = document.getElementById("app");
const ST = { running: "在做", queued: "排队", done: "做好了", error: "出错了" };
function el(tag, props, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (k === "on") for (const [e, f] of Object.entries(v)) n.addEventListener(e, f);
    else if (k === "class") n.className = v;
    else if (k === "style") Object.assign(n.style, v);
    else if (v !== undefined && v !== null && v !== false) n.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) if (c !== null && c !== undefined && c !== false) n.append(c);
  return n;
}
async function api(path, body) {
  const r = await fetch(path, body ? { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) } : {});
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.detail || `出错了（${r.status}）`);
  return j;
}
let timer = null;
function poll(fn, ms) { clearTimeout(timer); timer = setTimeout(fn, ms); }

// ── 列表 ──
async function list() {
  clearTimeout(timer);
  history.replaceState(null, "", location.pathname);
  const box = el("div", {}, el("div", { class: "empty" }, "在拿……"));
  const form = newForm();
  $app.replaceChildren(el("h1", {}, "🧪 工作间"), whoRow(), form, box);
  try {
    const { jobs, loose_books, live_url } = await api("/api/workshop");
    box.replaceChildren(...(jobs.length ? jobs.map((j) => jobRow(j, live_url)) : [el("div", { class: "empty" }, "还没有活。在聊天里跟小克说「去工作间做一份……」，或者在上面自己派一份。")]),
      ...(loose_books.length ? [el("div", { class: "card books" }, el("span", { class: "small" }, "🔑 别的密码本"),
        ...loose_books.map((b) => el("button", { on: { click: () => codebook(b.test) } }, `${b.test} · ${b.total - b.sent}/${b.total}`)))] : []));
    if (jobs.some((j) => j.status === "running" || j.status === "queued")) poll(list, 8000);
  } catch (e) { box.replaceChildren(el("div", { class: "err" }, e.message)); }
}
// 一份活一行：名字（✏️ 改名）、状态，下面一排：🧪 测试（用户看到的真网页）、🔑 密码本
function jobRow(j, liveUrl) {
  const stop = (f) => (e) => { e.stopPropagation(); f(); };
  const name = el("b", {}, j.title);
  const edit = el("button", { class: "mini", title: "改名字", on: { click: stop(async () => {
    const t = prompt("给这份活起个名字", j.title);
    if (t === null || !t.trim()) return;
    try { const r = await api(`/api/workshop/${j.id}/title`, { title: t.trim() }); j.title = r.title; name.textContent = r.title; }
    catch (e) { alert(e.message); }
  }) } }, "✏️");
  const url = j.live ? `${liveUrl}/?t=${j.quiz}` : `/ws/p/${j.quiz}/index.html?t=${j.quiz}`;
  const b = j.book;
  const acts = el("div", { class: "acts" },
    el("button", { on: { click: stop(() => window.open(url, "_blank")) } }, j.live ? "🧪 测试" : "🧪 测试（还没上线）"),
    el("button", { on: { click: stop(() => codebook(j.quiz)) } }, b && b.total ? `🔑 密码本 ${b.total - b.sent}/${b.total}` : "🔑 密码本"));
  return el("div", { class: "card job", on: { click: () => open(j.id) } },
    el("div", { class: "t" }, el("div", { class: "nm" }, name, edit),
      el("span", { class: "small" }, `quizzes/${j.quiz} · ${j.rounds} 轮 · ${j.updated.slice(5, 16).replace("T", " ")}`), acts),
    el("span", { class: "st " + j.status }, ST[j.status] || j.status));
}
function newForm() {
  const name = el("input", { placeholder: "文件夹名（小写英文，比如 perfume）" });
  const task = el("textarea", { placeholder: "要做什么：测什么、测谁、几种结果、价格、语气……", rows: 3 });
  const msg = el("div", { class: "small" });
  const go = el("button", { class: "main", on: { click: async () => {
    go.disabled = true; msg.textContent = "";
    try { const r = await api("/api/workshop", { quiz: name.value.trim(), task: task.value.trim() }); open(r.id); }
    catch (e) { msg.textContent = e.message; go.disabled = false; }
  } } }, "派出去");
  const body = el("div", { style: { display: "none", marginTop: "8px" } }, el("div", { class: "f" }, name), el("div", { class: "f" }, task), go, msg);
  return el("div", { class: "card" }, el("div", { class: "small", style: { cursor: "pointer" }, on: { click: () => (body.style.display = body.style.display ? "" : "none") } }, "＋ 自己派一份新活"), body);
}

// ── 谁来干活（12-08）：工作间用哪个 API 预设、哪个模型，跟聊天、醒来分开选 ──
function whoRow() {
  const pre = el("select"), model = el("input", { placeholder: "模型名", list: "ws-models", style: { width: "200px" } });
  const dl = el("datalist", { id: "ws-models" }), now = el("span", { class: "small" }, "在拿……"), msg = el("span", { class: "small" });
  let P = [];
  const fill = () => {
    const p = P.find((x) => x.id === pre.value);
    dl.replaceChildren(...(p ? p.models : []).map((m) => el("option", { value: m })));
    model.disabled = !p;
    if (!p) model.value = "";
  };
  const save = el("button", { class: "main", on: { click: async () => {
    save.disabled = true; msg.textContent = "";
    try { const r = await api("/api/workshop-who", { preset: pre.value, model: model.value.trim() }); now.textContent = "现在：" + r.now; msg.textContent = "换好了，下一轮起生效"; }
    catch (e) { msg.textContent = e.message; }
    save.disabled = false;
  } } }, "换");
  pre.addEventListener("change", () => { fill(); const p = P.find((x) => x.id === pre.value); if (p) model.value = p.sonnet || p.models[0] || ""; });
  api("/api/workshop-who").then((d) => {
    P = d.presets;
    pre.replaceChildren(el("option", { value: "" }, "跟醒来一样（Sonnet）"),
      ...P.map((p) => el("option", { value: p.id, disabled: !p.ok }, p.name + (p.ok ? "" : "（没填钥匙）"))));
    pre.value = d.preset; fill(); model.value = d.model || model.value;
    now.textContent = "现在：" + d.now;
  }).catch((e) => (now.textContent = e.message));
  return el("div", { class: "card" }, el("div", { class: "genrow" }, el("span", { class: "small" }, "🤖 谁来干活"), pre, model, dl, save),
    el("div", { style: { marginTop: "6px" } }, now, " ", msg),
    el("div", { class: "small", style: { marginTop: "4px" } }, "新钥匙先在 设置 → API 加一个预设（要 Claude 格式的地址，比如 DeepSeek 的 https://api.deepseek.com/anthropic），再回这里选。"));
}

// ── 密码本（12-08）：每份测试一本兑换码，一个码一行：复制、打勾（发出去了）、生一批新的 ──
async function copyText(t) {
  try { await navigator.clipboard.writeText(t); return true; } catch {}
  const ta = el("textarea", { style: { position: "fixed", opacity: "0" } }); ta.value = t;
  document.body.append(ta); ta.select(); let ok = false; try { ok = document.execCommand("copy"); } catch {} ta.remove(); return ok;
}
async function codebook(test) {
  clearTimeout(timer); cur = null;
  history.replaceState(null, "", "?codes=" + encodeURIComponent(test));
  const head = el("div", { class: "small" });
  const box = el("div", {}, el("div", { class: "empty" }, "在拿……"));
  const days = el("select", {}, el("option", { value: "30" }, "30 天"), el("option", { value: "365" }, "365 天"));
  const n = el("input", { type: "number", min: "1", max: "200", value: "20", style: { width: "80px" } });
  const msg = el("span", { class: "small" });
  const gen = el("button", { class: "main", on: { click: async () => {
    gen.disabled = true; msg.textContent = "";
    try { const r = await api(`/api/workshop-codes/${test}/new`, { days: +days.value, n: +n.value }); msg.textContent = `生好了 ${r.made.length} 个`; await load(); }
    catch (e) { msg.textContent = e.message; }
    gen.disabled = false;
  } } }, "生成一批");
  $app.replaceChildren(
    el("h1", {}, el("span", { class: "back", on: { click: list } }, "‹ 全部"), `🔑 ${test} 密码本`),
    el("div", { class: "card genrow" }, days, n, el("span", { class: "small" }, "个"), gen, msg), head, box);
  async function load() {
    let codes;
    try { ({ codes } = await api(`/api/workshop-codes/${test}`)); } catch (e) { box.replaceChildren(el("div", { class: "err" }, e.message)); return; }
    const own = codes.filter((c) => !c.shared), shared = codes.filter((c) => c.shared);
    const left = own.filter((c) => !c.sent).length;
    head.textContent = own.length ? `还有 ${left} 个没发 · 一共 ${own.length} 个` : "";
    box.replaceChildren(...(own.length ? own.map(line) : [el("div", { class: "empty" }, "这本还是空的，上面生一批。")]),
      ...(shared.length ? [el("div", { class: "small", style: { margin: "14px 0 6px" } }, "公用码（放在自动回复里的）"), ...shared.map((c) => line(c, true))] : []));
  }
  function line(c, isShared) {
    const code = el("span", { class: "code" }, c.code);
    const tick = el("button", { class: "tick", title: "发出去了" }, "✓");
    const cp = el("button", {}, "复制");
    const node = el("div", { class: "cline" + (c.sent ? " sent" : "") }, tick, code,
      el("span", { class: "small meta" }, `${c.days}天 · ${c.status}${c.uses ? ` · 测了${c.uses}次` : ""}`), cp);
    if (isShared) tick.style.visibility = "hidden";
    cp.addEventListener("click", async () => { cp.textContent = (await copyText(c.code)) ? "复制好了" : "复制不了"; setTimeout(() => (cp.textContent = "复制"), 1400); });
    tick.addEventListener("click", async () => {
      const to = !c.sent; tick.disabled = true;
      try { await api(`/api/workshop-codes/${test}/mark`, { code: c.code, sent: to }); c.sent = to; node.classList.toggle("sent", to); await load(); }
      catch (e) { msg.textContent = e.message; }
      tick.disabled = false;
    });
    return node;
  }
  load();
}

// ── 一份活 ──
let cur = null;           // { job, quiz: window.QUIZ（iframe 里的那份）, edits: Map, notes: Map }
async function open(id) {
  clearTimeout(timer);
  history.replaceState(null, "", "?id=" + id);
  let d;
  try { d = await api("/api/workshop/" + id); } catch (e) { $app.replaceChildren(el("div", { class: "err" }, e.message)); return; }
  const job = d.job, busy = job.status === "running" || job.status === "queued";
  const keep = cur && cur.job.id === id ? cur : null;
  cur = { job, edits: keep ? keep.edits : new Map(), notes: keep ? keep.notes : new Map(), tab: keep ? keep.tab : "results" };
  const frame = el("iframe", { src: `/ws/p/${job.quiz}/index.html?t=${job.quiz}&v=${Date.now()}` });
  const side = el("div", {}, el("div", { class: "empty" }, busy ? "工作间里的小克还在做……" : "在读这份测试……"));
  const bar = sendBar();
  $app.replaceChildren(
    el("h1", {}, el("span", { class: "back", on: { click: () => { cur = null; list(); } } }, "‹ 全部"), job.title, el("span", { class: "st " + job.status }, ST[job.status] || job.status)),
    el("div", { class: "cols" }, el("div", { class: "phone" }, frame), side), bar.node);
  frame.addEventListener("load", () => {
    const Q = frame.contentWindow && frame.contentWindow.QUIZ;
    cur.quiz = Q || null;
    side.replaceChildren(...editor(Q, job, d.log, bar));
    bar.update();
  });
  if (busy) poll(() => open(id), 8000);
}

function editor(Q, job, log, bar) {
  const busy = job.status === "running" || job.status === "queued";
  const tabs = [["results", "结果"], ["questions", "题目"], ["rounds", "汇报"], ["log", "日志"]];
  const pane = el("div");
  const tb = el("div", { class: "tabs" }, ...tabs.map(([k, n]) => el("button", { class: cur.tab === k ? "on" : "", on: { click: () => { cur.tab = k; show(); } } }, n)));
  function show() {
    [...tb.children].forEach((b, i) => b.className = tabs[i][0] === cur.tab ? "on" : "");
    if (cur.tab === "rounds") pane.replaceChildren(...rounds(job));
    else if (cur.tab === "log") pane.replaceChildren(logView(log));
    else if (!Q) pane.replaceChildren(el("div", { class: "empty" }, busy ? "还在做，文件写好了这里会出来。" : "这份还没有 data.js，或者读不出来。去「汇报」看看。"));
    else pane.replaceChildren(...(cur.tab === "results" ? resultItems(Q, bar) : questionItems(Q, bar)));
  }
  show();
  return [tb, pane];
}

// 一个能改的字段：改了就记进 edits，同时改 iframe 里那份 QUIZ，再点一次「再测一次」就能看到
function field(label, where, get, set, bar, rows) {
  const old = String(get() ?? "");
  const ta = el("textarea", { rows: rows || 1 });
  const e = cur.edits.get(where);
  ta.value = e ? e.new : old;
  if (e) ta.classList.add("changed");
  ta.addEventListener("input", () => {
    const orig = cur.edits.get(where)?.old ?? old;
    if (ta.value === orig) cur.edits.delete(where); else cur.edits.set(where, { where, old: orig, new: ta.value });
    ta.classList.toggle("changed", ta.value !== orig);
    try { set(ta.value); } catch {}
    bar.update();
  });
  return el("div", { class: "f" }, el("label", {}, label), ta);
}
function noteBox(where, bar) {
  const ta = el("textarea", { rows: 1, placeholder: "批注：想让小克怎么改这一块……" });
  ta.value = cur.notes.get(where) || "";
  ta.classList.toggle("has", !!ta.value.trim());
  ta.addEventListener("input", () => {
    if (ta.value.trim()) cur.notes.set(where, ta.value); else cur.notes.delete(where);
    ta.classList.toggle("has", !!ta.value.trim());
    bar.update();
  });
  return el("div", { class: "note" }, ta);
}
function resultItems(Q, bar) {
  return Object.entries(Q.results || {}).map(([k, r]) => {
    const w = (f) => `结果 ${k}（${r.name}）· ${f}`;
    return el("div", { class: "item" },
      el("div", { class: "hd" }, el("i", { style: { background: r.color || "#ccc" } }), `${r.name}`, el("span", { class: "small" }, k)),
      field("标题", w("title"), () => r.title, (v) => (r.title = v), bar),
      field("标签（逗号隔开）", w("tags"), () => (r.tags || []).join("，"), (v) => (r.tags = v.split(/[,，]/).map((s) => s.trim()).filter(Boolean)), bar),
      field("金句", w("quote"), () => r.quote, (v) => (r.quote = v), bar),
      field("正文", w("desc"), () => r.desc, (v) => (r.desc = v), bar, 5),
      r.friend ? field(`合得来：${r.friend.id}`, w("friend.why"), () => r.friend.why, (v) => (r.friend.why = v), bar) : null,
      r.foe ? field(`相冲：${r.foe.id}`, w("foe.why"), () => r.foe.why, (v) => (r.foe.why = v), bar) : null,
      r.rare !== undefined ? field("稀有度", w("rare"), () => r.rare, (v) => (r.rare = v), bar) : null,
      noteBox(`结果 ${k}（${r.name}）`, bar));
  });
}
function questionItems(Q, bar) {
  return (Q.questions || []).map((q, i) => el("div", { class: "item" },
    el("div", { class: "hd" }, `第 ${i + 1} 题`),
    field("题目", `第 ${i + 1} 题 · 题目`, () => q.q, (v) => (q.q = v), bar, 2),
    ...q.options.map((o, j) => field(`选项 ${j + 1} → ${Object.keys(o.add || {}).join("、")}`, `第 ${i + 1} 题 · 选项 ${j + 1}`, () => o.text, (v) => (o.text = v), bar)),
    noteBox(`第 ${i + 1} 题`, bar)));
}
function rounds(job) {
  return job.rounds.map((r, i) => el("div", { class: "card" },
    el("div", { class: "small" }, `第 ${i + 1} 轮 · ${r.kind === "task" ? "任务" : "改动和批注"} · ${r.at.slice(5, 16).replace("T", " ")}`),
    el("div", { class: "rd" }, el("div", { class: "k" }, "交代的"), r.input),
    el("div", { class: "rd" }, el("div", { class: "k" }, "交回的汇报"), r.report || "（还没交回）"))).reverse();
}
function logView(log) {
  const box = el("div", { class: "card log" }, ...(log.length ? log.map((x) => el("div", { class: x.t }, `${x.at}  ${x.t === "tool" ? "· " : ""}${x.s}`)) : [el("div", { class: "empty" }, "还没有日志")]));
  setTimeout(() => (box.scrollTop = box.scrollHeight), 0);
  return box;
}

function sendBar() {
  const cnt = el("span", { class: "cnt" });
  const extra = el("input", { placeholder: "另外想说的（可不填）", style: { maxWidth: "360px" } });
  const msg = el("span", { class: "err" });
  const btn = el("button", { class: "main", on: { click: async () => {
    btn.disabled = true; msg.textContent = "";
    try {
      const r = await api(`/api/workshop/${cur.job.id}/send`, { edits: [...cur.edits.values()], notes: [...cur.notes].map(([where, text]) => ({ where, text })), extra: extra.value });
      cur.edits.clear(); cur.notes.clear();
      if (r.direct && !r.ai) alert(`直接改好了 ${r.direct} 处，没叫 AI`);
      open(cur.job.id);
    } catch (e) { msg.textContent = e.message; btn.disabled = false; }
  } } }, "发出去");
  const node = el("div", { class: "bar" }, cnt, extra, btn, msg);
  const self = { node, update() {
    const busy = cur && (cur.job.status === "running" || cur.job.status === "queued");
    const a = cur ? cur.edits.size : 0, b = cur ? cur.notes.size : 0;
    cnt.textContent = busy ? "这一轮还在做" : `改了 ${a} 处 · 批注 ${b} 条`;
    btn.disabled = busy || (!a && !b && !extra.value.trim());
  } };
  extra.addEventListener("input", () => self.update());
  return self;
}

const qs0 = new URLSearchParams(location.search), id0 = qs0.get("id"), cb0 = qs0.get("codes");
cb0 ? codebook(cb0) : id0 ? open(id0) : list();

// 12-04 输入框跟着键盘：外面那个窗会跟着键盘变矮（core.js openGame），这里等它变完，只滚一次，
// 而且只在框真的被挡住时才滚。底栏里的「另外想说的」本来就贴着底，不用滚
(function () {
  let t = 0;
  const show = (n) => {
    if (document.activeElement !== n || n.closest(".bar")) return;
    const r = n.getBoundingClientRect(), barH = (document.querySelector(".bar") || {}).offsetHeight || 0;
    const room = window.innerHeight - barH;
    // 20:23 她说还会从上一次的位置滑到新位置：不再平滑滚、也不再挪到三分之一处，被挡了就一下挪到刚好露出来
    if (r.bottom > room - 8) window.scrollBy(0, r.bottom - room + 16);
    else if (r.top < 8) window.scrollBy(0, r.top - 16);
  };
  document.addEventListener("focusin", (e) => {
    if (!/^(TEXTAREA|INPUT)$/.test(e.target.tagName)) return;
    clearTimeout(t); t = setTimeout(() => show(e.target), 450);
  });
  window.addEventListener("resize", () => { const a = document.activeElement; if (a && /^(TEXTAREA|INPUT)$/.test(a.tagName)) { clearTimeout(t); t = setTimeout(() => show(a), 120); } });
})();
