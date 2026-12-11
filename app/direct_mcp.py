"""网页自己直接调 MCP 工具（不经过我），给心潮 / OB 面板用。

只用 config/mcp.json 里「自己配的」HTTP 类型服务器（claude.ai 连接器从这里够不着）。
不用写死哪个是心潮哪个是 OB：谁有 xinchao_context 谁就是心潮，谁有 breath 谁就是 OB。
面板只调读的工具：xinchao_context(inspect)、pulse、breath、breath_search。
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path


class ToolMissing(Exception):
    pass


class DirectMCP:
    def __init__(self, config: Path):
        self.config = config
        self._sessions: dict[str, str | None] = {}
        # 小克页三样一起去问同一个服务器时，别三个一起去握手、互相把会话号盖掉
        self._locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()
        self._tools: dict[str, tuple[float, set[str]]] = {}
        # 问不通的服务器记一下，10 分钟内找工具先跳过它（12-11：163 邮箱卡死，每次白等 40 秒）
        self._dead: dict[str, tuple[float, str]] = {}
        # claude.ai 连接器的地址（服务器那边从 Claude Code 问来的）。不带令牌，能直接连上的才用得了。
        self.extra: dict[str, dict] = {}

    def _servers(self) -> dict[str, dict]:
        try:
            d = json.loads((self.config / "mcp.json").read_text(encoding="utf-8"))
        except Exception:
            return {}
        d = d.get("mcpServers", d) if isinstance(d, dict) else {}
        mine = {k: v for k, v in d.items()
                if isinstance(v, dict) and v.get("url") and (v.get("type") or "http") == "http"}
        urls = {v["url"].rstrip("/") for v in mine.values()}
        for k, v in self.extra.items():
            if v["url"].rstrip("/") not in urls:
                mine.setdefault(k, v)
        return mine

    def _rpc(self, name: str, conf: dict, method: str, params: dict | None, rid: int | None, timeout: float = 40):
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                   "User-Agent": "zhangxiaoke-home"}
        headers.update({str(k): str(v) for k, v in (conf.get("headers") or {}).items()})
        sid = self._sessions.get(name)
        if sid:
            headers["Mcp-Session-Id"] = sid
        body = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if rid is not None:
            body["id"] = rid
        req = urllib.request.Request(conf["url"], data=json.dumps(body).encode(), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                new_sid = resp.headers.get("mcp-session-id")
                if new_sid:
                    self._sessions[name] = new_sid
                ctype = resp.headers.get("content-type", "")
                raw = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            txt = e.read().decode("utf-8", "replace")[:200]
            raise RuntimeError(f"{name} HTTP {e.code}: {txt}")
        if rid is None:
            return None
        if "text/event-stream" in ctype:
            last = None
            for line in raw.splitlines():
                if line.startswith("data:"):
                    last = line[5:].strip()
            if not last:
                raise RuntimeError(f"{name} 没回东西")
            raw = last
        res = json.loads(raw) if raw.strip() else {}
        if res.get("error"):
            raise RuntimeError(f"{name}: {res['error'].get('message') or res['error']}")
        return res.get("result")

    def _init(self, name: str, conf: dict, timeout: float = 40) -> None:
        self._sessions[name] = None
        self._rpc(name, conf, "initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                             "clientInfo": {"name": "zhangxiaoke-home-panel", "version": "1"}}, 1,
                  timeout=timeout)
        try:
            self._rpc(name, conf, "notifications/initialized", {}, None, timeout=8)
        except Exception:
            pass

    def _lock(self, name: str) -> threading.Lock:
        with self._locks_guard:
            return self._locks.setdefault(name, threading.Lock())

    def _call_rpc(self, name: str, conf: dict, method: str, params: dict, timeout: float = 40):
        with self._lock(name):
            if name not in self._sessions:
                self._init(name, conf, timeout)
        seen = self._sessions.get(name)
        try:
            return self._rpc(name, conf, method, params, int(time.time() * 1000) % 1_000_000_000, timeout)
        except Exception as e:
            msg = str(e).lower()
            if "session" in msg or "http 404" in msg or "http 400" in msg or "initialized" in msg:
                with self._lock(name):
                    if self._sessions.get(name) == seen:   # 别人已经重新握过手了就不用再握
                        self._init(name, conf, timeout)
                return self._rpc(name, conf, method, params, int(time.time() * 1000) % 1_000_000_000, timeout)
            raise

    PROBE_TIMEOUT = 5    # 问「你有哪些工具」最多等几秒
    DEAD_FOR = 600       # 问不通的跳过多久

    def tools_of(self, name: str, conf: dict, retry_dead: bool = False) -> set[str]:
        hit = self._tools.get(name)
        if hit and time.time() - hit[0] < 600:
            return hit[1]
        dead = self._dead.get(name)
        if dead and not retry_dead and time.time() - dead[0] < self.DEAD_FOR:
            raise RuntimeError(f"刚才问不通，先跳过（{dead[1]}）")
        try:
            res = self._call_rpc(name, conf, "tools/list", {}, timeout=self.PROBE_TIMEOUT) or {}
        except Exception as e:
            self._dead[name] = (time.time(), str(e)[:120])
            self._sessions.pop(name, None)   # 下次重新握手，别拿着半截会话号
            raise
        self._dead.pop(name, None)
        names = {t.get("name") for t in res.get("tools", [])}
        self._tools[name] = (time.time(), names)
        return names

    def is_real_ob(self, tool: str = "breath") -> bool:
        """有 tool 的那个服务器是不是 OB 本体（不是心潮里带的那份）。"""
        try:
            name, conf = self.find(tool)
            t = self.tools_of(name, conf)
            return "breath_search" in t or ("letter_read" in t and "xinchao_context" not in t)
        except Exception:
            return False

    def has(self, tool: str) -> bool:
        try:
            self.find(tool)
            return True
        except Exception:
            return False

    def find(self, tool: str) -> tuple[str, dict]:
        """有好几个服务器都有这个工具时（比如心潮自带一份旧的 OB），优先真正的 OB。
        以前认「有 breath_search 的那个」，可现在的 OB 没有 breath_search 了（10/16 发现），于是一直落到心潮那份上。
        现在按：有 breath_search 最先；其次有信件（letter_read）、又不是心潮（没有 xinchao_context）的那个。"""
        errs, hits, skipped = [], [], []
        servers = self._servers()

        def probe(name, conf, retry_dead=False):
            d = self._dead.get(name)
            was_skipped = (not retry_dead and d is not None and time.time() - d[0] < self.DEAD_FOR)
            try:
                tools = self.tools_of(name, conf, retry_dead)
            except Exception as e:
                errs.append(f"{name}：{e}")
                if was_skipped:          # 这次是直接跳过的，没真去问；刚问过才失败的不再敲第二遍
                    skipped.append(name)
                return
            if tool in tools:
                rank = 2 if "breath_search" in tools else 1 if ("letter_read" in tools and "xinchao_context" not in tools) else 0
                hits.append((name, conf, rank))

        for name, conf in servers.items():
            probe(name, conf)
        # 活着的里面都没有，才回头再敲一次被跳过的（可能它只是刚才冷启动慢）
        if not hits and skipped:
            errs.clear()
            for name in skipped:
                probe(name, servers[name], retry_dead=True)
        if hits:
            hits.sort(key=lambda h: -h[2])
            return hits[0][0], hits[0][1]
        hint = "；连不上的：" + "；".join(errs) if errs else ""
        if not self.extra:
            hint += "（claude.ai 连接器的地址还没问到）"
        raise ToolMissing(f"没找到有 {tool} 的 MCP。要在「工具（MCP）」里用「＋ 加一个 MCP」把它的地址和令牌配进来（claude.ai 连接器网页这边够不着）{hint}")

    def call(self, tool: str, args: dict | None = None) -> str:
        name, conf = self.find(tool)
        res = self._call_rpc(name, conf, "tools/call", {"name": tool, "arguments": args or {}}) or {}
        parts = []
        for c in res.get("content") or []:
            if isinstance(c, dict):
                parts.append(c.get("text") if c.get("type") == "text" else json.dumps(c, ensure_ascii=False))
        text = "\n".join(p for p in parts if p)
        if res.get("isError"):
            raise RuntimeError(text[:300] or f"{tool} 报错了")
        return text
