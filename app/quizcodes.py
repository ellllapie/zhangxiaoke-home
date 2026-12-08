# 密码本（12-08 Ella 要的）：工作间里每份测试一本兑换码。
# 码存在 quiz-lab 兑换服务那个 SQLite 里（quiz-lab/server/codes.db），这里直接读写同一个库：
# 看码、生一批新码、打勾记「已经发出去了」。打勾只是她自己记账用的 sent 列，兑换服务不看它。
import os
import secrets
import sqlite3
import time
from pathlib import Path

from app.workshop import LAB, NAME_RE

DB = Path(os.environ.get("QUIZ_DB", str(LAB / "server" / "codes.db")))
DAY = 86400
ALPHA = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # 跟 codes.py 一样：去掉 0/O、1/I/L


def _db() -> sqlite3.Connection:
    c = sqlite3.connect(DB, timeout=5)
    c.execute("""create table if not exists codes(
        code text primary key, test text not null, days integer not null,
        created integer not null, activated integer, last_used integer, uses integer default 0, note text)""")
    cols = {r[1] for r in c.execute("pragma table_info(codes)")}
    if "sent" not in cols:
        c.execute("alter table codes add column sent integer")
    return c


def _fmt(code: str) -> str:
    return code[:4] + "-" + code[4:]


def _gen() -> str:
    return "".join(secrets.choice(ALPHA) for _ in range(8))


def books() -> list:
    """每份测试一本：quiz-lab/quizzes 下的文件夹，加上库里已经有码的。"""
    names = set()
    qd = LAB / "quizzes"
    if qd.is_dir():
        names |= {p.name for p in qd.iterdir() if p.is_dir() and NAME_RE.match(p.name)}
    with _db() as c:
        stat = {t: (n, s) for t, n, s in c.execute(
            "select test, count(*), sum(case when sent is not null then 1 else 0 end) from codes "
            "where coalesce(note,'')!='shared' group by test")}
    names |= set(stat)
    return [{"test": t, "total": stat.get(t, (0, 0))[0], "sent": stat.get(t, (0, 0))[1] or 0} for t in sorted(names)]


def codes(test: str) -> list:
    now = time.time()
    out = []
    with _db() as c:
        rows = c.execute("select code, days, created, activated, uses, note, sent from codes "
                         "where test=? order by created, rowid", (test,)).fetchall()
    for code, days, created, act, uses, note, sent in rows:
        if act is None:
            st = "没用过"
        elif now > act + days * DAY:
            st = "已过期"
        else:
            st = "用到 " + time.strftime("%m-%d", time.localtime(act + days * DAY))
        out.append({"code": _fmt(code), "days": days, "created": created, "status": st, "uses": uses or 0,
                    "shared": note == "shared", "sent": bool(sent)})
    return out


def new_batch(test: str, days: int, n: int) -> list:
    made = []
    now = int(time.time())
    with _db() as c:
        while len(made) < n:
            code = _gen()
            try:
                c.execute("insert into codes(code,test,days,created,note) values(?,?,?,?,?)", (code, test, days, now, "book"))
                made.append(_fmt(code))
            except sqlite3.IntegrityError:
                pass
    return made


def mark(test: str, code: str, sent: bool) -> bool:
    code = "".join(ch for ch in code.upper() if ch.isalnum())
    with _db() as c:
        cur = c.execute("update codes set sent=? where code=? and test=?", (int(time.time()) if sent else None, code, test))
        return cur.rowcount > 0
