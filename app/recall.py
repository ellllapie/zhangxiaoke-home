"""自动想起（2026-10-16）：她每发一句，新家先在 OB 的目录里对一下，有提到的人、事、东西，就把那一两条记忆放在她这句前面一起给我。

不用 Serein 那套路由和门槛。做法很笨但看得见：
  - 目录：隔一阵调一次 OB 的 pulse（只读，不会让记忆「浮现」），拿到每个桶的 id、标题、标签、主题。
  - 对词：她这句话里出现了哪个标签（Soso、洗澡、九州……）。越少见的标签越算数（出现在一百条里的「亲密关系」几乎不算）。
  - 拿正文：用最准的那个词去 breath(query=词) 拿那一条的正文。
  - 同一个窗口里最近几轮放过的不再放。
"""

import math
import re
from datetime import date

PULSE_LINE = re.compile(r"^[📌💭💌]\s*\[([0-9a-f]{6,})\]\s*《([^》]*)》\s*(.*)$")
FIELD = re.compile(r"(主题|重要|权重|标签):(\S*)")
DATE_HEAD = re.compile(r"^\d{4}-\d{2}-\d{2}\s+\d{2}-\d{2}-\d{2}\s*")
LATIN = re.compile(r"^[A-Za-z0-9 .'_+-]+$")
# 太泛的标签：几乎每条都和这些有关，对上了也说明不了什么
# 说话里天天出现的字眼：标签里有也不算（10/16 「没有自动注入」对上了「没有」那条，就是这个）
COMMON = set("""没有 什么 一下 可以 就是 不是 还是 但是 因为 所以 然后 已经 现在 今天 明天 昨天 这个 那个 这样 那样 怎么 为什么
一个 一点 一起 自己 我们 你们 他们 她们 知道 觉得 喜欢 想要 不要 不想 可能 应该 真的 好像 有点 还有 只是 一直 时候 东西 事情
看看 试试 说话 回来 出去 起来 下来 开始 结束 问题 意思 感觉 以后 之前 刚才 马上 晚上 早上 中午 下午 上午 宝宝 老公 哈哈 嘿嘿
出去玩 好无聊 不开心 吃什么 睡不着 去上班 下班了 回家了 想你了 好想你
好的 嗯嗯 不会 不能 能不能 会不会 是不是 有没有 要不要 一样 一定 所有 每次 别的 其他 怎样 那么 这么 这里 那里 哪里""".split())
# 整句只有这几个字符时，它本身就是信号，按右边的标签翻记忆（10/16：单独一个「。」= 她在冷战，见「句号沟通法则」）
SIGNALS = {"。": "句号", ".": "句号", "．": "句号"}
# 两个字的中文标签单独对上不翻（「功能」「图片」「优化」「日记」天天说，对上了也不是在说那条记忆）。
# 除非是人名、具体的东西、身体上的事，这些两个字就够认了。想加就往这里加。
STRONG2 = set("""年糕 小桃 小满 九州 馨月 补牙 皮炎 胸闷 指甲 戒指 樱桃 暹罗 橘猫 塔罗 八字 合盘 凯龙 牵手 求婚 生日 跳海 吊龙
经期 过敏 体检 掉发 面膜 毛绒 挂件 银饰 蕾丝 玫瑰 柠檬 草莓 肉桂 奶茶 瑞幸 东京 惠州 广州 香港 西沙 江北 正佳""".split())
# 她发的表情、气泡特效里的字不算她说的话（「{图|八条斜眼}」老是翻出表情包那条）
MARKUP = re.compile(r"\{图\|[^{}]*\}|\{(?:心|照)\|[^{}]*\}")
STOP = {"ella", "章小克", "小克", "claude", "新家", "恋爱", "日常", "亲密", "亲密关系", "情侣日常", "情侣互动", "关系", "里程碑", "dream",
        "核心准则", "kelivo同步", "待办", "工作", "健康", "身份", "自我认知", "自我觉察", "情感连接", "情感表达", "亲密互动",
        "爱", "我", "她", "你", "今天", "宝宝", "老公", "一起做", "记忆", "梦境", "提醒"}


def ignored_in(ix: "Index", text: str) -> list[str]:
    """这句里出现了、也确实是某条记忆的标签，但因为太泛（每条都沾边、或者是天天说的字眼）不拿来对的词。"""
    msg = _norm(text)
    out = [w for w in ix.dropped if w in msg]
    out += [w for w in ix.terms if w in COMMON and w in msg]
    return sorted(set(out), key=lambda w: -len(w))


def parse_pulse(text: str) -> list[dict]:
    out = []
    for line in (text or "").splitlines():
        m = PULSE_LINE.match(line.strip())
        if not m:
            continue
        bid, title, rest = m.groups()
        head, _, tagstr = rest.partition("标签:")      # 标签里可能有空格（Clawd Mochi），一直取到行尾
        f = dict(FIELD.findall(head))
        tags = [t.strip() for t in tagstr.split(",") if t.strip()]
        out.append({"id": bid, "title": DATE_HEAD.sub("", title).strip() or title, "date": title[:10],
                    "tags": tags, "domains": [d for d in (f.get("主题") or "").split(",") if d],
                    "importance": int(f["重要"]) if (f.get("重要") or "").isdigit() else 5,
                    "letter": line.strip().startswith("💌")})
    return out


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", (s or "").lower())


class Index:
    def __init__(self, buckets: list[dict]):
        self.buckets = [b for b in buckets if not b["letter"] and not any(d == "self" for d in b["domains"])]
        df: dict[str, int] = {}
        self.terms: dict[str, list[int]] = {}
        self.dropped: set[str] = set()   # 是标签、但太泛不拿来对的词（试一句的时候告诉她）
        for i, b in enumerate(self.buckets):
            words = set()
            for t in b["tags"]:
                for w in re.split(r"[ 　]+", t):   # 「视频 占卜 数据」这种空格连着写的标签拆开
                    w = _norm(w)
                    if len(w) >= 2 and w not in STOP and not w.startswith("aspect:"):
                        words.add(w)
                    elif w in STOP:
                        self.dropped.add(w)
            for w in words:
                df[w] = df.get(w, 0) + 1
                self.terms.setdefault(w, []).append(i)
        n = max(1, len(self.buckets))
        self.idf = {w: math.log((n + 1) / c) for w, c in df.items()}
        self.n = n
        self.by_id = {b["id"]: b for b in self.buckets}

    def match(self, text: str, limit: int = 2, skip: set | None = None, block: set | None = None, probe: bool = False) -> list[dict]:
        """返回 [{bucket, score, words}]，最多 limit 条。对不上（或者只对上很泛的词）就是空的。
        block：她点过「这条不对」的 (桶 id, 词)，词是 * 就是整条都不要了。
        probe：试一句用的，没过线的也返回（passed=False），好看出差在哪。"""
        msg = _norm(MARKUP.sub("", text or ""))
        sig = SIGNALS.get(msg)
        if sig:   # 整句就是一个暗号（单独一个句号……）：直接翻带那个标签的记忆
            res = [{"bucket": self.buckets[i], "score": 99.0, "words": [sig]}
                   for i in self.terms.get(sig, [])]   # 暗号每次都翻，不管最近放没放过
            res.sort(key=lambda r: -r["bucket"]["importance"])
            return res[:1]
        if len(msg) < 3:
            return []
        hits: dict[int, dict] = {}
        for w, idx in self.terms.items():
            if w not in msg:
                continue
            if LATIN.match(w) and not re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", msg):
                continue   # 英文词要整词对上（不然 sos 会对上 soso 里面）
            if w in COMMON:
                continue
            if LATIN.match(w) and len(w) < 3:
                continue   # 两个字母的英文（ai、ok）太泛，「claude.ai」会对上「AI」那条
            # 中文两个字的词也是实词（身高、年糕），不打折；英文太短的才打折
            weight = self.idf[w] * (min(1.0, 0.4 + len(w) / 5) if LATIN.match(w) else 1.0)
            for i in idx:
                if block and ((self.buckets[i]["id"], w) in block or (self.buckets[i]["id"], "*") in block):
                    continue
                h = hits.setdefault(i, {"score": 0.0, "words": []})
                h["score"] += weight
                h["words"].append(w)
        floor = math.log((self.n + 1) / 6)   # 至少要对上一个只出现在五六条以内的词
        res = []
        for i, h in hits.items():
            b = self.buckets[i]
            if skip and b["id"] in skip:
                continue
            ok = h["score"] >= floor and _enough(h["words"], self.idf, self.n)
            if not ok and not probe:
                continue
            res.append({"bucket": b, "score": h["score"] + b["importance"] * 0.05 + _fresh(b["date"]),
                        "words": h["words"], "passed": ok})
        res.sort(key=lambda r: -r["score"])
        # 一轮默认只翻一条；第二条要对上两个以上的词才跟着来（10/21 定的：一轮最多一条，可以零条）
        out = []
        for r in res:
            if len(out) >= limit:
                break
            if out and r["passed"] and len(r["words"]) < 2 and not probe:
                continue
            out.append(r)
        return out


# 每条到下一个「---」就停：breath 后面还挂着「[语义关联]」「📌 [核心准则]」的别的桶，
# 以前只认「---」后面紧跟 [bucket_id: 的，语义关联那几条就被粘进上一条的正文里一起翻出来了（10/30 翻出八字那条）
BLOCK = re.compile(r"\[bucket_id:([0-9a-f]+)\][^\n]*\n([\s\S]*?)(?=\n---\n|\Z)")


def _enough(words: list[str], idf: dict | None = None, n: int = 0) -> bool:
    """只对上一个词的时候，这个词够不够认：四个字以上、四个字母以上的英文、在 STRONG2 里，
    或者三个字而且很少见（只出现在三条以内）。
    12-07 改严：「出去玩」三个字就够认，翻出了 11-06 的古着店清单，她那句根本没在说古着。"""
    if len(set(words)) >= 2:
        return True
    w = words[0]
    if LATIN.match(w):
        return len(w) >= 4
    if len(w) >= 4 or w in STRONG2:
        return True
    if len(w) == 3:
        return idf is None or idf.get(w, 0) >= math.log((n + 1) / 4)
    return False


def _fresh(d: str) -> float:
    """新的记忆加一点分：今天的 +0.6，一个半月前的 +0.2 左右，再老就几乎不加。同样对得上，新的排前面。"""
    try:
        age = (date.today() - date.fromisoformat(d)).days
    except Exception:
        return 0.0
    return 0.6 * math.exp(-max(0, age) / 45)


# 正文末尾挂着的关系：「↳ 后续 → 47df3e6fb6b9」「↳ 同一事件 → …」
LINK = re.compile(r"↳\s*(后续|同一事件)\s*→\s*([0-9a-f]{6,})")


def later_of(ix: "Index", bucket: dict, body: str) -> dict | None:
    """顺着这条的「后续 / 同一事件」，找比它新的那一条里最新的。找不到就 None。
    12-07：翻出古着店清单，她后来说「不一定去」的那条没跟着来，我照着旧的推荐了。"""
    cands = []
    for _kind, bid in LINK.findall(body or ""):
        b = ix.by_id.get(bid)
        if b and b["id"] != bucket["id"] and b["date"] > bucket["date"]:
            cands.append(b)
    return max(cands, key=lambda b: b["date"]) if cands else None


# 虚字：带这些字的两字词（「你不」「的吗」「直都」）几乎哪条正文里都有，不算对上
FUNC = set("的了吗呢啊吧呀嘛哦么我你他她它这那不也都就在是有和又很还个们着过把被给让")
CJK = re.compile(r"[\u4e00-\u9fff]{2,}")


def semantic_ok(text: str, body: str) -> list[str]:
    """语义兜底（标签一个没对上时 OB 按整句搜出来的）有没有资格放：
    她这句里的两字词（去掉天天说的）要有两个以上真出现在那条正文里。返回对上的词，空的就是不放。
    OB 不给相似度分数，「回家吃」也会硬翻三条，所以要这道门。"""
    msg = MARKUP.sub("", text or "")
    grams = []
    for run in CJK.findall(msg):
        for i in range(len(run) - 1):
            g = run[i:i + 2]
            if g not in COMMON and g not in STOP and g not in grams and not (set(g) & FUNC):
                grams.append(g)
    if sum(len(r) for r in CJK.findall(msg)) < 6:
        return []
    got = [g for g in grams if g in (body or "")]
    return got if len(got) >= 2 else []


def parse_breath(text: str) -> dict[str, str]:
    """breath 返回的正文：{bucket_id: 正文}。"""
    return {m.group(1): m.group(2).strip() for m in BLOCK.finditer(text or "")}


def clip(s: str, n: int = 600) -> str:
    s = (s or "").strip()
    return s if len(s) <= n else s[:n].rstrip() + "……"
