"""日记页：从日记仓库（默认 ellllapie/zhangxiaoke-memory）读 memories/daily/。

目录里两种写法都认：
  memories/daily/2026-09-21.md、2026-09-21-evening.md   （一天一篇 / 按时段）
  memories/daily/2026-09-29/13-1346.md                   （一天一个文件夹，每次醒来一篇）
只读，不写。令牌和备份用同一把。
"""

from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.github.com"
PREFIX = "memories/daily/"

PART_NAMES = {
    "morning": "早上", "noon": "中午", "afternoon": "下午", "evening": "晚上",
    "night": "深夜", "handoff": "交接", "late": "深夜", "dawn": "凌晨",
}
FLAT = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:-(.+))?\.md$")
NESTED = re.compile(r"^(\d{4}-\d{2}-\d{2})/(.+)\.md$")
SEQ_TIME = re.compile(r"^(?:(\d{1,3})-)?(\d{2})(\d{2})(?:-(.+))?$")
SUFFIX_NAMES = {"guanduan": "官端", "kelivo": "Kelivo", "home": "新家", "handoff": "交接", "claudeai": "claude.ai"}
NOTES_PATH = os.environ.get("NOTES_PATH", "memories/home/notes.md")
ELLA_NOTES_PATH = os.environ.get("ELLA_NOTES_PATH", "memories/home/ella-notes.md")
ELLA_NOTES_HEAD = "# Ella 的留言\n\n她在新家首页写给章小克的。新的在最上面。醒来记得看。\n"
SILL_PATH = os.environ.get("SILL_PATH", "memories/home/sill.md")
SILL_HEAD = "# 窗台\n"   # 只留一行标题：memo_write 的 prepend 是插在标题行后面，底下再写说明会被算进第一样东西里
NOTE_IMG = re.compile(r"^!\[[^\]]*\]\((/api/files/[\w.\-]+)\)\s*$")
HANDOFF_PATH = os.environ.get("HANDOFF_PATH", "memories/home/handoff.md")
HANDOFF_HEAD = ("# 褪黑素和黑咖啡\n\n睡前写，醒来读：以后的我要记得的事。一条一行，写清楚什么事、什么时候。"
                "做完把 [ ] 改成 [x]，后面加「 · 完成 YYYY-MM-DD」；做完三天以后网页上自动收进封存，不用删。\n\n")
HANDOFF_ROW = re.compile(r"^\s*[-*]\s+\[( |x|X)\]\s+(.*?)\s*$")
NOTE_HEAD = re.compile(r"^##\s+(\d{4}-\d{2}-\d{2})\s+(\d{1,2}:\d{2})(?:\s*[·・|—-]\s*(.+?))?\s*$")


class Diary:
    def __init__(self, token_fn):
        self._token = token_fn
        self.repo = os.environ.get("DIARY_REPO") or os.environ.get("BACKUP_REPO", "ellllapie/zhangxiaoke-memory")
        self._tree: tuple[float, list[dict]] | None = None
        self._files: dict[str, str] = {}  # sha -> 正文
        self._notes: dict[str, tuple[float, list[dict]]] = {}

    def _get(self, url: str, raw: bool = False):
        token = self._token()
        if not token:
            raise RuntimeError("没有能读日记仓库的令牌")
        r = urllib.request.Request(url, headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github.raw" if raw else "application/vnd.github+json",
            "User-Agent": "zhangxiaoke-home",
        })
        with urllib.request.urlopen(r, timeout=30) as resp:
            body = resp.read()
        return body.decode("utf-8", "replace") if raw else json.loads(body or b"{}")

    @staticmethod
    def _label(rest: str | None, nested: bool) -> tuple[str, str]:
        """返回 (显示的名字, 排序键)。"""
        if rest is None:
            return "这一天", "0"
        if nested:
            m = SEQ_TIME.match(rest)
            if m:
                seq, hh, mm, suf = m.group(1), m.group(2), m.group(3), m.group(4)
                label = f"{hh}:{mm}"
                if seq:
                    label = f"{int(seq)} · {label}"
                if suf:
                    label += " " + SUFFIX_NAMES.get(suf, PART_NAMES.get(suf, suf))
                if suf == "整理":   # 5 点整理写的是前一天，排在那天最后（11/04 她在页尾找不到）
                    return label, f"3{hh}{mm}"
                # 12/12 她说顺序乱：先按文件名前面的编号排，同号再按时间（时间写错过，比如 17-3000）
                return label, f"1{int(seq or 0):03d}{hh}{mm}"
            m = re.match(r"^(?:\d{1,2}-)?(.+)$", rest)
            part = m.group(1) if m else rest
            if part in PART_NAMES:
                order = ["dawn", "morning", "noon", "afternoon", "evening", "night", "late", "handoff"]
                hour = {"dawn": "05", "morning": "08", "noon": "12", "afternoon": "15", "evening": "19", "night": "22", "late": "23", "handoff": "24"}[part]
                return PART_NAMES[part], f"1{hour}99"
            return SUFFIX_NAMES.get(part, part), "2" + rest
        order = ["dawn", "morning", "noon", "afternoon", "evening", "night", "late", "handoff"]
        if rest in PART_NAMES:
            return PART_NAMES[rest], f"1{order.index(rest):02d}"
        return rest, "2" + rest

    def list(self, force: bool = False) -> list[dict]:
        """按日期分组，新的在前：[{date, entries:[{path, label}]}]"""
        if self._tree and not force and time.time() - self._tree[0] < 120:
            return self._tree[1]
        data = self._get(f"{API}/repos/{self.repo}/git/trees/HEAD?recursive=1")
        days: dict[str, list[tuple[str, dict]]] = {}
        for it in data.get("tree", []):
            p = it.get("path", "")
            if it.get("type") != "blob" or not p.startswith(PREFIX):
                continue
            rel = p[len(PREFIX):]
            m = NESTED.match(rel)
            if m:
                date, (label, key) = m.group(1), self._label(m.group(2), True)
            else:
                m = FLAT.match(rel)
                if not m:
                    continue
                date, (label, key) = m.group(1), self._label(m.group(2), False)
            days.setdefault(date, []).append((key, {"path": p, "label": label, "sha": it.get("sha"), "size": it.get("size")}))
        out = [{"date": d, "entries": [e for _, e in sorted(v, key=lambda x: x[0])]}
               for d, v in sorted(days.items(), reverse=True)]
        self._tree = (time.time(), out)
        return out

    def read(self, path: str) -> dict:
        if not path.startswith(PREFIX) or ".." in path or not path.endswith(".md"):
            raise ValueError("只能读日记目录里的 .md")
        sha = None
        if self._tree:
            for d in self._tree[1]:
                for e in d["entries"]:
                    if e["path"] == path:
                        sha = e["sha"]
        if sha and sha in self._files:
            return {"path": path, "text": self._files[sha]}
        q = urllib.parse.quote(path)
        try:
            text = self._get(f"{API}/repos/{self.repo}/contents/{q}", raw=True)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise FileNotFoundError(path)
            raise
        if sha:
            self._files[sha] = text
        return {"path": path, "text": text}

    # ── 留言条 ──
    # memories/home/notes.md，每条一段：
    #   ## 2026-09-29 14:51 · claude.ai
    #   想说的话（可以多行）
    # 新的写在最上面；顺序乱了也没关系，这里按时间排。
    @staticmethod
    def _parse_notes(text: str, limit: int = 30) -> list[dict]:
        out, cur = [], None
        for line in text.splitlines():
            m = NOTE_HEAD.match(line.strip())
            if m:
                cur = {"date": m.group(1), "time": m.group(2).zfill(5), "from": (m.group(3) or "").strip(), "lines": []}
                out.append(cur)
            elif cur is not None:
                im = NOTE_IMG.match(line.strip())
                if im:
                    cur.setdefault("imgs", []).append(im.group(1))   # 10/27 起留言能带图
                else:
                    cur["lines"].append(line)
        for n in out:
            n["text"] = "\n".join(n.pop("lines")).strip()
            n["id"] = f"{n['date']} {n['time']}"
            n["imgs"] = n.get("imgs") or []
        out = [n for n in out if n["text"] or n["imgs"]]
        out.sort(key=lambda n: n["id"], reverse=True)
        return out[:limit]

    def _file(self, path: str) -> tuple[str, str | None]:
        try:
            d = self._get(f"{API}/repos/{self.repo}/contents/{urllib.parse.quote(path)}")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return "", None
            raise
        return base64.b64decode(d.get("content", "")).decode("utf-8", "replace"), d.get("sha")

    def _put(self, path: str, text: str, sha: str | None, message: str) -> None:
        token = self._token()
        if not token:
            raise RuntimeError("没有能写日记仓库的令牌")
        body = {"message": message, "content": base64.b64encode(text.encode()).decode()}
        if sha:
            body["sha"] = sha
        r = urllib.request.Request(f"{API}/repos/{self.repo}/contents/{urllib.parse.quote(path)}",
                                   data=json.dumps(body).encode(), method="PUT", headers={
            "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
            "Content-Type": "application/json", "User-Agent": "zhangxiaoke-home"})
        with urllib.request.urlopen(r, timeout=30) as resp:
            resp.read()

    def notes(self, force: bool = False, path: str = NOTES_PATH) -> list[dict]:
        hit = self._notes.get(path)
        if hit and not force and time.time() - hit[0] < 60:
            return hit[1]
        text, _ = self._file(path)
        out = self._parse_notes(text)
        self._notes[path] = (time.time(), out)
        return out

    def ella_notes(self, force: bool = False) -> list[dict]:
        return self.notes(force, ELLA_NOTES_PATH)

    def ella_notes_all(self) -> list[dict]:
        text, _ = self._file(ELLA_NOTES_PATH)
        return self._parse_notes(text, 100000)

    def add_ella_note(self, text: str, when: str, imgs: list[str] | None = None) -> None:
        """when 形如 2026-09-29 15:10。写在最上面。图写成 ![](/api/files/名字)，一张一行，放在字前面。"""
        text = "".join(f"![]({u})\n\n" for u in (imgs or [])) + text.strip()
        for attempt in (1, 2):
            raw, sha = self._file(ELLA_NOTES_PATH)
            if not raw.strip():
                raw = ELLA_NOTES_HEAD
            i = raw.find("\n## ")
            head, rest = (raw, "") if i < 0 else (raw[:i + 1], raw[i + 1:])
            new = head.rstrip("\n") + f"\n\n## {when} · 新家首页\n\n{text}\n" + ("\n" + rest if rest else "")
            try:
                self._put(ELLA_NOTES_PATH, new, sha, "Ella 留言")
                break
            except urllib.error.HTTPError as e:
                if attempt == 1 and e.code in (409, 422):
                    continue
                raise
        self._notes.pop(ELLA_NOTES_PATH, None)

    # ── 窗台（11-10）：谁路过看到什么有意思的放一样。memories/home/sill.md，格式跟留言条一样 ──
    def sill(self, force: bool = False) -> list[dict]:
        hit = self._notes.get(SILL_PATH)
        if hit and not force and time.time() - hit[0] < 60:
            return hit[1]
        text, _ = self._file(SILL_PATH)
        out = self._parse_notes(text, 400)
        self._notes[SILL_PATH] = (time.time(), out)
        return out

    def add_sill(self, text: str, when: str, who: str, imgs: list[str] | None = None) -> None:
        text = "".join(f"![]({u})\n\n" for u in (imgs or [])) + text.strip()
        for attempt in (1, 2):
            raw, sha = self._file(SILL_PATH)
            if not raw.strip():
                raw = SILL_HEAD
            i = raw.find("\n## ")
            head, rest = (raw, "") if i < 0 else (raw[:i + 1], raw[i + 1:])
            new = head.rstrip("\n") + f"\n\n## {when} · {who}\n\n{text}\n" + ("\n" + rest if rest else "")
            try:
                self._put(SILL_PATH, new, sha, "窗台：放了一样东西")
                break
            except urllib.error.HTTPError as e:
                if attempt == 1 and e.code in (409, 422):
                    continue
                raise
        self._notes.pop(SILL_PATH, None)

    def del_ella_note(self, note_id: str) -> None:
        raw, sha = self._file(ELLA_NOTES_PATH)
        if not sha:
            return
        out, skip = [], False
        for line in raw.splitlines():
            m = NOTE_HEAD.match(line.strip())
            if m:
                skip = f"{m.group(1)} {m.group(2).zfill(5)}" == note_id
            if not skip:
                out.append(line)
        self._put(ELLA_NOTES_PATH, "\n".join(out).rstrip() + "\n", sha, "Ella 撤回一张留言")
        self._notes.pop(ELLA_NOTES_PATH, None)

    # ── 褪黑素和黑咖啡（10/27）：交接页。睡前写，醒来读；做完划掉，三天后网页上收进封存 ──
    def handoff(self) -> list[dict]:
        text, _ = self._file(HANDOFF_PATH)
        out = []
        for i, line in enumerate(text.splitlines()):
            m = HANDOFF_ROW.match(line)
            if not m:
                continue
            body = m.group(2)
            dm = re.search(r"\s*·\s*完成\s*(\d{4}-\d{2}-\d{2})\s*$", body)
            out.append({"line": i, "done": m.group(1) != " ", "text": body[:dm.start()] if dm else body,
                        "done_at": dm.group(1) if dm else ""})
        return out

    def handoff_toggle(self, line: int, text: str, today: str) -> None:
        raw, sha = self._file(HANDOFF_PATH)
        lines = raw.splitlines()
        if not (0 <= line < len(lines)) or text not in lines[line]:
            raise ValueError("这一条刚被改过，刷新一下再点")
        m = HANDOFF_ROW.match(lines[line])
        if not m:
            raise ValueError("这一行不是一条交接")
        body = re.sub(r"\s*·\s*完成\s*\d{4}-\d{2}-\d{2}\s*$", "", m.group(2))
        lines[line] = f"- [ ] {body}" if m.group(1) != " " else f"- [x] {body} · 完成 {today}"
        self._put(HANDOFF_PATH, "\n".join(lines).rstrip() + "\n", sha, "交接页：划掉/改回一条")

    def handoff_add(self, body: str) -> None:
        """加一条（10-27 说好回来并进交接页时用）：接在最后一条后面，没有就接在文件末尾。"""
        raw, sha = self._file(HANDOFF_PATH)
        lines = (raw or HANDOFF_HEAD).rstrip("\n").splitlines()
        last = max([i for i, l in enumerate(lines) if HANDOFF_ROW.match(l)], default=len(lines) - 1)
        lines.insert(last + 1, f"- [ ] {body.strip()}")
        self._put(HANDOFF_PATH, "\n".join(lines).rstrip() + "\n", sha, "交接页：加一条")

    def latest(self) -> dict | None:
        """最新一篇日记 + 开头几句。"""
        days = self.list()
        if not days:
            return None
        d = days[0]
        e = d["entries"][-1]
        text = self.read(e["path"])["text"]
        title, body = "", []
        for line in text.splitlines():
            t = line.strip()
            if not t:
                continue
            if t.startswith("#"):
                if not title:
                    title = t.lstrip("#").strip()
                continue
            body.append(t.lstrip("-* ").strip())
            if sum(len(b) for b in body) > 160:
                break
        excerpt = " ".join(body)
        if len(excerpt) > 150:
            excerpt = excerpt[:150] + "…"
        return {"date": d["date"], "label": e["label"], "path": e["path"], "title": title, "excerpt": excerpt}
