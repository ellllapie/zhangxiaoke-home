# 钩织台（12-05 Ella 说做）：一个作品一个文件夹，里面放图（图解、成品、钩到一半拍的），
# 每个作品一段笔记（她自己写的、我拆的图解都放这）和一个圈数计数器。
# 图本身走 /api/upload/raw 存进 uploads，这里只记 url。
import json
import time
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")
FILE: Path | None = None


def init(data_dir: Path) -> None:
    global FILE
    FILE = data_dir / "crochet.json"


def _now() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def load() -> list:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))["projects"]
    except Exception:
        return []


def save(ps: list) -> None:
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"projects": ps}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(FILE)


def get(ps: list, pid: str) -> dict:
    for p in ps:
        if p["id"] == pid:
            return p
    raise KeyError("没有这个作品")


def find(key: str) -> dict | None:
    """按编号或名字找（给我的工具用）。"""
    key = (key or "").strip()
    ps = load()
    for p in ps:
        if p["id"] == key or p["name"] == key:
            return p
    for p in ps:
        if key and key in p["name"]:
            return p
    return None


def _clean_url(u) -> str:
    u = str(u or "")
    return u if u.startswith("/api/files/") and len(u) < 80 else ""


def do(b: dict, by: str = "Ella") -> dict:
    """网页和工具共用的改动入口。返回改完以后那个作品（删了就返回 None）。"""
    act = str(b.get("action") or "")
    ps = load()
    if act == "new":
        name = str(b.get("name") or "").strip()[:40] or "新作品"
        p = {"id": uuid.uuid4().hex[:8], "name": name, "imgs": [], "note": "", "count": 0,
             "created": _now(), "updated": _now()}
        ps.insert(0, p)
        save(ps)
        return {"project": p}
    p = get(ps, str(b.get("id") or ""))
    if act == "rename":
        p["name"] = str(b.get("name") or "").strip()[:40] or p["name"]
    elif act == "delete":
        ps = [x for x in ps if x["id"] != p["id"]]
        save(ps)
        return {"project": None}
    elif act == "add_imgs":
        for u in (b.get("urls") or [])[:30]:
            u = _clean_url(u)
            if u:
                p["imgs"].append({"url": u, "cap": "", "at": _now()})
    elif act == "del_img":
        u = str(b.get("url") or "")
        p["imgs"] = [x for x in p["imgs"] if x["url"] != u]
    elif act == "cap":
        for x in p["imgs"]:
            if x["url"] == b.get("url"):
                x["cap"] = str(b.get("cap") or "")[:200]
    elif act == "move_img":
        u, d = str(b.get("url") or ""), int(b.get("dir") or 0)
        i = next((k for k, x in enumerate(p["imgs"]) if x["url"] == u), -1)
        j = i + d
        if i >= 0 and 0 <= j < len(p["imgs"]):
            p["imgs"][i], p["imgs"][j] = p["imgs"][j], p["imgs"][i]
    elif act == "note":
        p["note"] = str(b.get("note") or "")[:20000]
    elif act == "append_note":
        add = str(b.get("note") or "").strip()[:8000]
        if add:
            stamp = datetime.now(TZ).strftime("%m-%d %H:%M")
            p["note"] = (p["note"].rstrip() + "\n\n" if p["note"].strip() else "") + f"【{by} · {stamp}】\n{add}"
    elif act == "count":
        p["count"] = max(0, min(9999, int(b.get("count") or 0)))
    else:
        raise KeyError(f"不认识的动作 {act}")
    p["updated"] = _now()
    # 刚动过的作品排到最前面
    ps = [p] + [x for x in ps if x["id"] != p["id"]]
    save(ps)
    return {"project": p}
