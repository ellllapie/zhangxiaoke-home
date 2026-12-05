// 钩织台（12-05）：作品列表 → 一个作品里的图、笔记、数圈 → 整屏看图（两指放大、拖、双击放大），钩的时候屏幕不熄。
const $ = (id) => document.getElementById(id);
const app = $("app");
let projects = [], cur = null, vi = 0;

async function api(body) {
  const r = await fetch("/api/crochet", body ? { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) } : {});
  if (!r.ok) { let m = r.statusText; try { m = (await r.json()).detail || m; } catch (e) {} throw new Error(m); }
  return r.json();
}
function h(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "on") for (const [ev, f] of Object.entries(v)) e.addEventListener(ev, f);
    else if (k === "style") e.style.cssText = v;
    else e.setAttribute(k, v);
  }
  for (const k of kids.flat()) if (k != null) e.append(k);
  return e;
}
function oops(e) { alert(e.message || e); }

async function act(body) {
  const r = await api(body);
  const p = r.project;
  if (p) { projects = [p, ...projects.filter((x) => x.id !== p.id)]; if (cur && cur.id === p.id) cur = p; }
  else projects = projects.filter((x) => x.id !== body.id);
  return p;
}

// ── 列表 ──
async function showList() {
  cur = null; location.hash = "";
  try { projects = (await api()).projects; } catch (e) { app.replaceChildren(h("div", { class: "err" }, e.message)); return; }
  const add = h("div", { class: "proj add", on: { click: newProject } }, h("div", { class: "cv" }, "＋"), h("div", { class: "t" }, h("b", {}, "新作品"), h("span", { class: "small" }, "起个名字")));
  const cards = projects.map((p) => h("div", { class: "proj", on: { click: () => openProject(p.id) } },
    h("div", { class: "cv", style: p.imgs[0] ? `background-image:url("${p.imgs[0].url}")` : "" }, p.imgs[0] ? null : "🧶"),
    h("div", { class: "t" }, h("b", {}, p.name), h("span", { class: "small" }, `${p.imgs.length} 张图` + (p.count ? ` · 第 ${p.count} 圈` : "")))));
  app.replaceChildren(h("h1", {}, "🧶 钩织台"), h("div", { class: "grid" }, add, ...cards));
}
async function newProject() {
  const name = prompt("作品叫什么？比如「太阳花方块」");
  if (name == null) return;
  try { const p = await act({ action: "new", name }); openProject(p.id); } catch (e) { oops(e); }
}

// ── 一个作品 ──
function openProject(id) {
  cur = projects.find((p) => p.id === id);
  if (!cur) return showList();
  location.hash = id;
  renderProject();
}
let noteT = 0;
function renderProject() {
  const p = cur;
  const n = h("span", { class: "n" }, String(p.count));
  const setCount = (v) => { v = Math.max(0, v); p.count = v; n.textContent = v; $("vn").textContent = v; act({ action: "count", id: p.id, count: v }).catch(oops); };
  const note = h("textarea", { placeholder: "笔记：钩到哪、换了什么线、哪一圈要注意……小克拆好的图解也会放在这里" });
  note.value = p.note || "";
  note.addEventListener("input", () => { clearTimeout(noteT); noteT = setTimeout(() => act({ action: "note", id: p.id, note: note.value }).catch(oops), 800); });
  const pics = p.imgs.map((x, i) => h("div", { class: "pic", style: `background-image:url("${x.url}")`, on: { click: () => openViewer(i) } }, x.cap ? h("span", { class: "cap" }, x.cap) : null));
  app.replaceChildren(
    h("h1", {}, h("span", { class: "back", on: { click: showList } }, "‹ 全部"),
      h("span", { class: "nm", title: "点一下改名字", on: { click: rename } }, p.name)),
    h("div", { class: "bar" },
      h("button", { class: "main", on: { click: () => $("file").click() } }, "＋ 加图"),
      h("span", { class: "small", id: "upst" }, p.imgs.length ? "点图整屏看，两指放大" : "先放一张图解进来吧"),
      h("span", { style: "flex:1" }),
      h("button", { class: "ghost", on: { click: delProject } }, "删掉这个作品")),
    h("div", { class: "pics" }, pics),
    h("div", { class: "card" }, h("h3", {}, "数圈", h("span", { class: "small" }, "钩完一圈点一下 ＋")),
      h("div", { class: "counter" }, h("button", { on: { click: () => setCount(p.count - 1) } }, "−"), n, h("button", { class: "plus", on: { click: () => setCount(p.count + 1) } }, "＋"))),
    h("div", { class: "card" }, h("h3", {}, "笔记"), note));
  window._setCount = setCount;
}
async function rename() {
  const name = prompt("改个名字", cur.name);
  if (!name) return;
  try { await act({ action: "rename", id: cur.id, name }); renderProject(); } catch (e) { oops(e); }
}
async function delProject() {
  if (!confirm(`删掉「${cur.name}」？里面的图和笔记都会没了。`)) return;
  try { await act({ action: "delete", id: cur.id }); showList(); } catch (e) { oops(e); }
}

// 传图：先在手机上缩到长边 2400（图解要看清小字，比聊天的 1600 大），再直接传字节
function shrink(file) {
  return new Promise((ok, bad) => {
    const img = new Image();
    img.onload = () => {
      const k = Math.min(1, 2400 / Math.max(img.width, img.height));
      const c = document.createElement("canvas");
      c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
      c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(img.src);
      c.toBlob((b) => { c.width = c.height = 0; b ? ok(b) : bad(new Error("这张图读不出来")); }, "image/jpeg", 0.88);
    };
    img.onerror = () => bad(new Error("这张图读不出来，换一张试试"));
    img.src = URL.createObjectURL(file);
  });
}
$("file").addEventListener("change", async (e) => {
  const files = [...e.target.files]; e.target.value = "";
  if (!files.length || !cur) return;
  const st = $("upst"), urls = [];
  try {
    for (let i = 0; i < files.length; i++) {
      if (st) st.textContent = `在传第 ${i + 1}/${files.length} 张……`;
      const b = await shrink(files[i]);
      const r = await fetch("/api/upload/raw", { method: "POST", headers: { "content-type": "image/jpeg" }, body: b });
      if (!r.ok) throw new Error("没传上，网络断了一下，再试一次");
      urls.push((await r.json()).url);
    }
  } catch (err) { oops(err); }
  if (urls.length) { try { await act({ action: "add_imgs", id: cur.id, urls }); } catch (err) { oops(err); } }
  renderProject();
});
// ── 整屏看图 ──
const V = $("viewer"), IM = $("vimg");
let s = 1, tx = 0, ty = 0, fitS = 1, wake = null;
const pts = new Map();
let pinch = null, drag = null, lastTap = 0;
function apply() { IM.style.transform = `translate(${tx}px,${ty}px) scale(${s})`; }
function fit() {
  const w = V.clientWidth, hh = V.clientHeight, iw = IM.naturalWidth || 1, ih = IM.naturalHeight || 1;
  fitS = Math.min(w / iw, hh / ih); s = fitS;
  tx = (w - iw * s) / 2; ty = (hh - ih * s) / 2; apply();
}
function zoomAt(cx, cy, ns) {
  ns = Math.max(fitS * 0.8, Math.min(fitS * 12, ns));
  tx = cx - (cx - tx) * (ns / s); ty = cy - (cy - ty) * (ns / s); s = ns; apply();
}
async function keepAwake() { try { wake = await navigator.wakeLock?.request("screen"); } catch (e) {} }
function openViewer(i) {
  vi = i; V.classList.add("on"); show(); keepAwake();
}
function show() {
  const x = cur.imgs[vi]; if (!x) return closeViewer();
  $("vcap").textContent = `${vi + 1}/${cur.imgs.length}` + (x.cap ? ` · ${x.cap}` : "");
  $("vn").textContent = cur.count;
  IM.onload = fit; IM.src = x.url;
  if (IM.complete && IM.naturalWidth) fit();
}
function closeViewer() { V.classList.remove("on"); try { wake?.release(); } catch (e) {} wake = null; renderProject(); }
$("vclose").onclick = closeViewer;
$("vfit").onclick = fit;
$("vprev").onclick = () => { if (vi > 0) { vi--; show(); } };
$("vnext").onclick = () => { if (vi < cur.imgs.length - 1) { vi++; show(); } };
$("vplus").onclick = () => window._setCount(cur.count + 1);
$("vminus").onclick = () => window._setCount(cur.count - 1);
// 长按说明那一行：改说明 / 挪位置 / 删
$("vcap").addEventListener("click", async () => {
  const x = cur.imgs[vi];
  const c = prompt("这张图的说明（比如「第 1-4 圈」）。\n填「删」就删掉这张，填「<」「>」往前往后挪。", x.cap || "");
  if (c == null) return;
  try {
    if (c.trim() === "删") { if (!confirm("删掉这张图？")) return; await act({ action: "del_img", id: cur.id, url: x.url }); vi = Math.min(vi, cur.imgs.length - 1); if (vi < 0) return closeViewer(); }
    else if (c.trim() === "<" || c.trim() === ">") { await act({ action: "move_img", id: cur.id, url: x.url, dir: c.trim() === "<" ? -1 : 1 }); vi = cur.imgs.findIndex((y) => y.url === x.url); }
    else await act({ action: "cap", id: cur.id, url: x.url, cap: c.trim() });
    show();
  } catch (e) { oops(e); }
});
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && V.classList.contains("on")) keepAwake(); });
window.addEventListener("resize", () => { if (V.classList.contains("on")) fit(); });

V.addEventListener("pointerdown", (e) => {
  if (e.target.closest("button, .cap")) return;
  V.setPointerCapture(e.pointerId);
  pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
  if (pts.size === 2) {
    const [a, b] = [...pts.values()];
    pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), s, cx: (a.x + b.x) / 2, cy: (a.y + b.y) / 2, tx, ty };
    drag = null;
  } else if (pts.size === 1) {
    drag = { x: e.clientX, y: e.clientY, tx, ty, moved: false };
  }
});
V.addEventListener("pointermove", (e) => {
  if (!pts.has(e.pointerId)) return;
  pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
  if (pinch && pts.size >= 2) {
    const [a, b] = [...pts.values()];
    const d = Math.hypot(a.x - b.x, a.y - b.y), cx = (a.x + b.x) / 2, cy = (a.y + b.y) / 2;
    const ns = Math.max(fitS * 0.8, Math.min(fitS * 12, pinch.s * d / pinch.d));
    // 以开始时两指中点为准缩放，再跟着中点平移
    tx = cx - (pinch.cx - pinch.tx) * (ns / pinch.s); ty = cy - (pinch.cy - pinch.ty) * (ns / pinch.s); s = ns; apply();
  } else if (drag) {
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 6) drag.moved = true;
    tx = drag.tx + dx; ty = drag.ty + dy; apply();
  }
});
function up(e) {
  if (!pts.has(e.pointerId)) return;
  pts.delete(e.pointerId);
  if (pts.size < 2) pinch = null;
  if (pts.size === 1) { const [p] = [...pts.values()]; drag = { x: p.x, y: p.y, tx, ty, moved: true }; return; }
  if (drag && !drag.moved) {
    const now = Date.now();
    if (now - lastTap < 300) { s > fitS * 1.2 ? fit() : zoomAt(e.clientX, e.clientY, fitS * 2.5); lastTap = 0; }
    else { lastTap = now; setTimeout(() => { if (lastTap === now) V.classList.toggle("lockui"); }, 310); }
  } else if (drag && s <= fitS * 1.05) {
    // 没放大的时候左右划翻页
    const dx = e.clientX - drag.x;
    if (dx < -60 && vi < cur.imgs.length - 1) { vi++; show(); }
    else if (dx > 60 && vi > 0) { vi--; show(); }
    else fit();
  }
  drag = null;
}
V.addEventListener("pointerup", up);
V.addEventListener("pointercancel", up);
V.addEventListener("wheel", (e) => { e.preventDefault(); zoomAt(e.clientX, e.clientY, s * (e.deltaY < 0 ? 1.15 : 1 / 1.15)); }, { passive: false });

// 进来的时候：链接里带着作品编号就直接打开那个
document.addEventListener("gesturestart", (e) => e.preventDefault());   // iPhone 别把整页一起放大
(async () => {
  const id = location.hash.slice(1);
  await showList();
  if (id && projects.some((p) => p.id === id)) openProject(id);
})();
