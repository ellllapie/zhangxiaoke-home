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
  $app.replaceChildren(el("h1", {}, "🧪 工作间"), form, box);
  try {
    const { jobs } = await api("/api/workshop");
    box.replaceChildren(...(jobs.length ? jobs.map((j) => el("div", { class: "card job", on: { click: () => open(j.id) } },
      el("div", { class: "t" }, el("b", {}, j.title), el("span", { class: "small" }, `quizzes/${j.quiz} · ${j.rounds} 轮 · ${j.updated.slice(5, 16).replace("T", " ")}`)),
      el("span", { class: "st " + j.status }, ST[j.status] || j.status))) : [el("div", { class: "empty" }, "还没有活。在聊天里跟小克说「去工作间做一份……」，或者在上面自己派一份。")]));
    if (jobs.some((j) => j.status === "running" || j.status === "queued")) poll(list, 8000);
  } catch (e) { box.replaceChildren(el("div", { class: "err" }, e.message)); }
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
      await api(`/api/workshop/${cur.job.id}/send`, { edits: [...cur.edits.values()], notes: [...cur.notes].map(([where, text]) => ({ where, text })), extra: extra.value });
      cur.edits.clear(); cur.notes.clear(); open(cur.job.id);
    } catch (e) { msg.textContent = e.message; btn.disabled = false; }
  } } }, "发给小克改");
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

const id0 = new URLSearchParams(location.search).get("id");
id0 ? open(id0) : list();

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
