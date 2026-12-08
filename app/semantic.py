"""召回 2.0 的语义那一半（2026-12-07）。

OB 自己有语义检索，但 breath 不把相似度交出来，总分里又掺了重要度和新旧，「回家吃」也能凑出三条。
所以这里直接只读 OB 的向量库（embeddings.db），用同一个模型（OB 的 ob.env 里配的）把她的话也变成向量，
自己算余弦相似度，只看「意思像不像」这一个数。

12-07 拿真库试出来的：
  - gemini-embedding-001 的分数挤在 0.60–0.72 之间，不相干的也有 0.66。绝对分数要 0.685 以上才算像。
  - 只拿她一句话搜不够：「做又做不了，玩又很负罪」排第 173；带上她上一句「好无聊，快要到崩溃边缘了」一起搜，抑郁那条排第一。
  - 第一名比第二名高出 0.03 以上，就算没到 0.685 也说明它是真的突出。
不碰 OB 的库：只读打开（mode=ro），库文件变了才重读。没有 numpy，用 array 算，611 条 3072 维一次 0.1 秒。
"""

from __future__ import annotations

import array
import json
import math
import os
import sqlite3
from pathlib import Path

import httpx

DB = Path(os.environ.get("OB_EMBED_DB", "/srv/mind/ob-buckets/embeddings.db"))
ENV = Path(os.environ.get("OB_ENV", "/srv/mind/ob.env"))
STRONG = 0.685   # 到这个分就算像
GAP = 0.03       # 没到 STRONG，但比第二名高这么多，也算
SECOND = 0.70    # 第二条要更像才跟着来

_vecs: dict[str, tuple[array.array, float]] = {}
_mtime = 0.0
_env: dict[str, str] = {}


def _load_env() -> dict[str, str]:
    global _env
    if not _env:
        for line in ENV.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, _, v = line.partition("=")
                _env[k.strip()] = v.strip()
    return _env


def _decode(raw) -> array.array:
    v = array.array("f")
    if isinstance(raw, (bytes, bytearray)):
        v.frombytes(raw)
    else:
        v = array.array("f", json.loads(raw))
    return v


def _load() -> None:
    global _vecs, _mtime
    m = DB.stat().st_mtime
    if _vecs and m == _mtime:
        return
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=5)
    try:
        out = {}
        for bid, raw in c.execute("select bucket_id, embedding from embeddings"):
            try:
                v = _decode(raw)
            except Exception:
                continue
            out[bid] = (v, math.sqrt(sum(x * x for x in v)) or 1.0)
    finally:
        c.close()
    _vecs, _mtime = out, m


def _embed(text: str) -> list[float]:
    e = _load_env()
    r = httpx.post(e["OMBRE_EMBED_BASE_URL"].rstrip("/") + "/embeddings",
                   headers={"Authorization": "Bearer " + e["OMBRE_EMBED_API_KEY"]},
                   json={"model": e["OMBRE_EMBED_MODEL"], "input": text[:2000]}, timeout=10)
    r.raise_for_status()
    return r.json()["data"][0]["embedding"]


def rank(text: str, top: int = 5) -> list[tuple[float, str]]:
    """[(相似度, 桶 id)]，从像到不像。同步的，调用方放到线程里跑。"""
    _load()
    q = _embed(text)
    qn = math.sqrt(sum(x * x for x in q)) or 1.0
    sc = [(sum(a * b for a, b in zip(q, v)) / (qn * n), bid) for bid, (v, n) in _vecs.items()]
    sc.sort(reverse=True)
    return sc[:top]


def pick(scored: list[tuple[float, str]], ok=lambda bid: True, limit: int = 2) -> list[tuple[float, str]]:
    """从 rank 的结果里挑够格的：第一条要到 STRONG 或者比第二名高出 GAP；第二条要到 SECOND。
    ok：这个 id 能不能放（窗口里刚放过的、她点过不对的、信件……返回 False）。"""
    cand = [(s, b) for s, b in scored if ok(b)]
    if not cand:
        return []
    s1 = cand[0][0]
    s2 = cand[1][0] if len(cand) > 1 else 0.0
    if s1 < STRONG and s1 - s2 < GAP:
        return []
    out = [cand[0]]
    for s, b in cand[1:]:
        if len(out) >= limit:
            break
        if s >= SECOND:
            out.append((s, b))
    return out
