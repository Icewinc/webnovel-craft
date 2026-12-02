#!/usr/bin/env python3
"""check_prose.py — 中文长篇小说稿机械检查。

检查项分三类，对应 references/de-ai-rules.md：
  1. 尺寸：章字数、段均、段长变异系数、短段占比、对话占比
  2. 标点：省略号/叹号密度、叠叹号、引号样式一致性
  3. 句式：桥接模板、不是A是B、公文词、空比喻

用法：
    python3 check_prose.py 章节.txt          # 也支持 .md
    python3 check_prose.py 章节.txt --config style/fingerprint.json
    python3 check_prose.py 目录/ --config style/fingerprint.json --md
    python3 check_prose.py 章节.txt --json

退出码：0 = 全部通过；1 = 有红灯项；2 = 参数或读取错误。

只依赖标准库。
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------- 数据模型


@dataclass
class Issue:
    """一条检查结果。level: red 必须改 / yellow 看着办 / info 仅供参考。"""

    level: str
    code: str
    message: str


@dataclass
class ChapterStats:
    chapter_id: str
    title: str
    chars: int = 0
    paragraphs: list[str] = field(default_factory=list)
    para_lens: list[int] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    segment_mode: str = "line"

    # 派生指标
    @property
    def para_count(self) -> int:
        return len(self.para_lens)

    @property
    def para_mean(self) -> float:
        return statistics.fmean(self.para_lens) if self.para_lens else 0.0

    @property
    def para_cv(self) -> float:
        """段长变异系数 = 标准差 / 均值。低于 0.6 说明段落过于均匀。"""
        if len(self.para_lens) < 3:
            return 0.0
        mean = self.para_mean
        if mean == 0:
            return 0.0
        return statistics.pstdev(self.para_lens) / mean

    @property
    def short_para_ratio(self) -> float:
        if not self.para_count:
            return 0.0
        return sum(1 for n in self.para_lens if n <= 12) / self.para_count

    @property
    def dialogue_ratio(self) -> float:
        if not self.para_count:
            return 0.0
        d = sum(1 for p in self.paragraphs if p.lstrip().startswith(("“", "「", '"')))
        return d / self.para_count

    def density(self, pattern: str) -> float:
        """每千字出现次数。"""
        if self.chars == 0:
            return 0.0
        return len(re.findall(pattern, "".join(self.paragraphs))) * 1000 / self.chars


# ---------------------------------------------------------------- 文本解析

CHAPTER_HEAD = re.compile(
    r"^\s*第[零一二三四五六七八九十百千万0-9]+章(?:\s+|　)?(?P<title>.*)$"
)


def detect_segment_mode(text: str) -> str:
    """判断该文件用什么分隔段落。

    中文小说稿有两种常见排版，混用会让统计失真：
      - "blank"：空行分隔段落（Markdown 习惯）
      - "line" ：单换行即段落（传统 txt 习惯，无空行）

    判据是空行相对非空行的比例：正常空行排版约为 1:1，单换行排版接近 0。
    """
    lines = text.splitlines()
    n_blank = sum(1 for ln in lines if not ln.strip())
    n_nonblank = len(lines) - n_blank
    if n_nonblank == 0:
        return "line"
    return "blank" if n_blank / n_nonblank > 0.5 else "line"


def to_paragraphs(lines: list[str], mode: str) -> list[str]:
    """按指定模式把行切成段落。block 内的软换行会被合并成一个段落。"""
    if mode == "line":
        return [ln.strip() for ln in lines if ln.strip()]

    paras: list[str] = []
    buf: list[str] = []
    for ln in lines:
        if ln.strip():
            buf.append(ln.strip())
        elif buf:
            paras.append("".join(buf))
            buf = []
    if buf:
        paras.append("".join(buf))
    return paras


def split_chapters(text: str, mode: str) -> list[tuple[str, str, list[str]]]:
    """按「第N章」切分。返回 [(章节标识, 标题, 段落列表)]。"""
    lines = text.splitlines()
    chunks: list[tuple[str, str, list[str]]] = []
    cur_id, cur_title, buf = "", "", []

    def flush():
        if cur_id or any(ln.strip() for ln in buf):
            paras = to_paragraphs(buf, mode)
            if paras or cur_id:
                chunks.append((cur_id or "(无标题)", cur_title, paras))

    for line in lines:
        m = CHAPTER_HEAD.match(line)
        if m:
            flush()
            cur_id = line.strip()[:20]
            cur_title = m.group("title").strip()
            buf = []
        else:
            buf.append(line)
    flush()
    return chunks


def visible_chars(s: str) -> int:
    """计字数：去掉所有空白，保留标点（中文网文字数统计惯例）。"""
    return len(re.sub(r"\s", "", s))


# ---------------------------------------------------------------- 检查规则

# 桥接模板：不携带信息、只承担段落转轴的万能句式
BRIDGE_PATTERNS = [
    (r"完了[，,].{0,6}也(?:就)?(?:上来了|上来了|跟上了|来了)", "X完了，Y也上来了"),
    (r"话音未落", "话音未落"),
    (r"话音(?:刚|才)落", "话音刚/才落"),
    (r"紧随(?:而|其)至", "紧随而至"),
    (r"(?:紧|接)接着[，,]", "紧接着，"),
]

# 对仗句式：语义重复、不给新信息，高密度时读起来像自我辩解
NOT_A_BUT_B = re.compile(r"不是[^，。？！\n]{1,20}[，,](?:而)?是")

# 公文词：跳过具体描写直接下判断
BUREAU_WORDS = [
    "意味不明", "条理清晰", "详略得当", "由衷", "此情此景", "历历在目",
    "耐人寻味", "令人不禁", "不由得", "似乎", "仿佛在诉说", "诉说着什么",
    "宛如", "如同梦幻", "如梦似幻",
]

# 空比喻：没有画面，只说"这里很美"
EMPTY_METAPHOR = [
    "像一幅画", "像在诉说", "如同梦境", "宛如仙境", "仿佛时间静止",
    "像一首诗", "美得像", "像梦一样",
]

# 情绪解释两遍的典型信号：生理描写后紧跟心理总结
EMOTION_DOUBLE = re.compile(
    r"(手心|额头|后背|鼻尖|嗓子|脸)(?:上)?(?:全|都)?(?:是|出)(?:了)?(?:汗|冷汗)[。，,]"
    r"[^。！？\n]{0,12}(?:紧张|害怕|慌|激动|不安)"
)

ELLIPSIS = re.compile(r"……|\.\.\.|。。。")
EXCLAMATION = re.compile(r"！")
DOUBLE_EXCL = re.compile(r"！！")
QUOTE_CURLY = re.compile(r"[“”]")
QUOTE_CORNER = re.compile(r"[「」『』]")
QUOTE_STRAIGHT = re.compile(r'"')


def check_chapter(ch: ChapterStats, cfg: dict) -> None:
    """就地往 ch.issues 里追加问题。"""

    def add(level, code, msg):
        ch.issues.append(Issue(level, code, msg))

    # --- 尺寸
    cw = cfg.get("chapter_words", {})
    if cw:
        lo, hi, target = cw.get("min"), cw.get("max"), cw.get("target")
        if lo and ch.chars < lo:
            add("red", "W001", f"章字数 {ch.chars} 低于下限 {lo}（目标 {target}）")
        elif hi and ch.chars > hi:
            add("red", "W002", f"章字数 {ch.chars} 高于上限 {hi}（目标 {target}）")
        elif target:
            add("info", "W003", f"章字数 {ch.chars}（目标 {target}）")

    pw = cfg.get("paragraph_words", {})
    if pw:
        lo, hi = pw.get("min"), pw.get("max")
        if lo and ch.para_mean and ch.para_mean < lo:
            add("red", "P001", f"段均 {ch.para_mean:.1f} 字，低于下限 {lo}：段落被切得过碎")
        elif hi and ch.para_mean > hi:
            add("red", "P006", f"段均 {ch.para_mean:.1f} 字，高于上限 {hi}：段落偏长，缺少对话推进")
        cv_min = pw.get("cv_min")
        if cv_min and ch.para_cv < cv_min:
            add(
                "red",
                "P002",
                f"段长变异系数 {ch.para_cv:.2f} < {cv_min}：段落长度过于均匀，"
                f"节奏缺少起伏（这是最典型的 AI 特征）",
            )
        else:
            add("info", "P003", f"段长变异系数 {ch.para_cv:.2f}")

    spr = cfg.get("short_paragraph_ratio", {})
    if spr:
        lo, hi = spr.get("min"), spr.get("max")
        if lo and ch.short_para_ratio < lo:
            add(
                "yellow",
                "P004",
                f"12字以内短段占比 {ch.short_para_ratio:.0%} 低于 {lo:.0%}："
                f"缺少单句成段的重音手法",
            )
        elif hi and ch.short_para_ratio > hi:
            add(
                "red",
                "P005",
                f"12字以内短段占比 {ch.short_para_ratio:.0%} 高于上限 {hi:.0%}："
                f"段落被切得过碎，叙述被对白挤掉（文风漂移的典型信号）",
            )

    dr = cfg.get("dialogue_ratio", {})
    if dr:
        lo, hi = dr.get("min"), dr.get("max")
        if lo and ch.dialogue_ratio < lo:
            add("yellow", "D001", f"对话段占比 {ch.dialogue_ratio:.0%} 低于 {lo:.0%}：偏叙述，可能缺对话推进")
        if hi and ch.dialogue_ratio > hi:
            add("yellow", "D002", f"对话段占比 {ch.dialogue_ratio:.0%} 高于 {hi:.0%}：叙述不足")

    # --- 标点
    epk = ch.density(ELLIPSIS.pattern)
    epk_cfg = cfg.get("ellipsis_per_kilo", {})
    if epk_cfg:
        lo, hi = epk_cfg.get("min"), epk_cfg.get("max")
        if hi and epk > hi:
            add("yellow", "S001", f"省略号密度 {epk:.1f}/千字 高于 {hi}：留白过密，反而稀释重点")
        elif lo and epk < lo:
            add("yellow", "S002", f"省略号密度 {epk:.1f}/千字 低于 {lo}：语气偏硬")
        else:
            add("info", "S003", f"省略号密度 {epk:.1f}/千字")

    xpk = ch.density(EXCLAMATION.pattern)
    xcfg = cfg.get("exclamation_per_kilo", {})
    if xcfg.get("max") is not None and xpk > xcfg["max"]:
        add("yellow", "S004", f"叹号密度 {xpk:.1f}/千字 高于 {xcfg['max']}：情绪外放")

    de_max = cfg.get("double_exclamation_max")
    n_de = len(DOUBLE_EXCL.findall("".join(ch.paragraphs)))
    if de_max is not None and n_de > de_max:
        add("red", "S005", f"叠叹号出现 {n_de} 次，上限 {de_max}")

    # 引号样式一致性
    style = cfg.get("quote_style")
    if style:
        body = "".join(ch.paragraphs)
        n_curly = len(QUOTE_CURLY.findall(body))
        n_corner = len(QUOTE_CORNER.findall(body))
        n_straight = len(QUOTE_STRAIGHT.findall(body))
        counts = {"curly": n_curly, "corner": n_corner, "straight": n_straight}
        want = counts.get(style, 0)
        others = {k: v for k, v in counts.items() if k != style and v > 0}
        if want == 0 and sum(others.values()) > 0:
            add("red", "Q001", f"要求 {style} 引号但全章未出现；实际使用：{others}")
        elif others:
            add("red", "Q002", f"引号样式混用：要求 {style}（{want} 处），另检出 {others}")

    # --- 句式
    body = "".join(ch.paragraphs)

    hits = []
    for pat, name in BRIDGE_PATTERNS:
        for m in re.finditer(pat, body):
            hits.append((name, m.start()))
    bridge_max = cfg.get("bridge_templates_max", 0)
    if len(hits) > bridge_max:
        add("red", "T001", f"桥接模板命中 {len(hits)} 处（上限 {bridge_max}）：{sorted({h[0] for h in hits})}")

    n_ab = len(NOT_A_BUT_B.findall(body))
    ab_max = cfg.get("not_a_but_b_max", 2)
    if n_ab > ab_max:
        add("red", "T002", f"「不是A，是B」句式 {n_ab} 处，上限 {ab_max}")
    elif n_ab:
        add("info", "T003", f"「不是A，是B」{n_ab} 处（上限 {ab_max}）")

    bureau_hits = [w for w in BUREAU_WORDS if w in body]
    if bureau_hits:
        add("yellow", "T004", f"公文词命中：{bureau_hits}")

    empty_hits = [w for w in EMPTY_METAPHOR if w in body]
    if empty_hits:
        add("red", "T005", f"空比喻命中：{empty_hits}")

    if EMOTION_DOUBLE.search(body):
        add("yellow", "T006", "疑似情绪解释两遍：生理反应后紧跟心理总结")


def analyze(path: Path, cfg: dict) -> list[ChapterStats]:
    text = path.read_text(encoding="utf-8", errors="replace")
    mode = cfg.get("_segment_mode") or detect_segment_mode(text)
    out = []
    for cid, title, paras in split_chapters(text, mode):
        ch = ChapterStats(chapter_id=cid, title=title)
        ch.paragraphs = paras
        ch.para_lens = [visible_chars(p) for p in paras]
        ch.chars = sum(ch.para_lens)
        ch.segment_mode = mode
        check_chapter(ch, cfg)
        out.append(ch)
    return out


# ---------------------------------------------------------------- 校准

def detect_quote_style(text: str) -> str:
    """从文本里判断主用引号样式，取出现次数最多的一种。"""
    counts = {
        "curly": len(QUOTE_CURLY.findall(text)),
        "corner": len(QUOTE_CORNER.findall(text)),
        "straight": len(QUOTE_STRAIGHT.findall(text)),
    }
    best = max(counts, key=lambda k: counts[k])
    return best if counts[best] > 0 else "curly"


def calibrate(chapters: list[ChapterStats], sample_text: str = "") -> tuple[str, dict]:
    """从样本算出各项指标的真实分布，据此推导阈值。

    不判定好坏，只回答"这本书的数字长什么样"。
    阈值的推导规则：取经验区间的外沿，再放宽 20%，避免把正常波动判成违例。
    """
    if not chapters:
        return "没有可用章节", {}

    def col(f):
        return [f(c) for c in chapters]

    def pct(vals, p):
        s = sorted(vals)
        k = (len(s) - 1) * p
        lo, hi = int(k), min(int(k) + 1, len(s) - 1)
        return s[lo] + (s[hi] - s[lo]) * (k - lo)

    chars = col(lambda c: c.chars)
    pm = col(lambda c: c.para_mean)
    cv = col(lambda c: c.para_cv)
    spr = col(lambda c: c.short_para_ratio)
    dlg = col(lambda c: c.dialogue_ratio)
    ell = col(lambda c: c.density(ELLIPSIS.pattern))
    exc = col(lambda c: c.density(EXCLAMATION.pattern))

    def span(vals, tighten=0.2):
        lo, hi = pct(vals, 0.05), pct(vals, 0.95)
        pad = (hi - lo) * tighten or max(abs(lo) * 0.2, 1)
        return round(lo - pad, 2), round(hi + pad, 2)

    cfg = {
        "chapter_words": {
            "min": int(min(chars) * 0.9),
            "max": int(max(chars) * 1.1),
            "target": int(pct(chars, 0.5)),
        },
        "paragraph_words": {"min": round(min(pm) * 0.85, 1), "max": round(max(pm) * 1.2, 1),
                            "cv_min": round(pct(cv, 0.05) * 0.9, 2)},
        "short_paragraph_ratio": {"min": round(pct(spr, 0.05) * 0.7, 3),
                                  "max": round(pct(spr, 0.95) * 1.15, 3)},
        "dialogue_ratio": {"min": round(pct(dlg, 0.05) * 0.85, 3),
                           "max": round(pct(dlg, 0.95) * 1.1, 3)},
        "ellipsis_per_kilo": {"min": round(pct(ell, 0.05) * 0.7, 2),
                              "max": round(pct(ell, 0.95) * 1.3, 2)},
        "exclamation_per_kilo": {"max": round(pct(exc, 0.95) * 1.3 + 0.2, 2)},
        "double_exclamation_max": 0,
        "quote_style": detect_quote_style(sample_text) if sample_text else "curly",
        "bridge_templates_max": 0,
        "not_a_but_b_max": 2,
    }

    def line(label, vals, unit=""):
        return (f"  {label:12} 中位 {pct(vals,0.5):8.2f}{unit}   "
                f"区间 [{pct(vals,0.05):.2f}, {pct(vals,0.95):.2f}]{unit}   "
                f"极值 [{min(vals):.2f}, {max(vals):.2f}]{unit}")

    report = "\n".join([
        f"样本：{len(chapters)} 章",
        line("章字数", chars),
        line("段均字数", pm),
        line("段长变异", cv),
        line("短段占比", spr),
        line("对话占比", dlg),
        line("省略号/千字", ell),
        line("叹号/千字", exc),
        f"  引号样式      {cfg['quote_style']}（从样本检出）",
        "",
        "推导出的阈值（已按样本 ±20% 放宽，写入 --write-config 后可复用）：",
        json.dumps(cfg, ensure_ascii=False, indent=2),
    ])
    return report, cfg


# ---------------------------------------------------------------- 输出

LEVEL_MARK = {"red": "✗", "yellow": "!", "info": "·"}


def render_text(path: Path, chapters: list[ChapterStats]) -> tuple[str, int]:
    mode = chapters[0].segment_mode if chapters else "line"
    mode_label = "空行分段" if mode == "blank" else "单换行分段"
    lines = [
        f"\n{'='*66}",
        f"文件：{path}",
        f"分段方式：{mode_label}（可在配置中用 \"_segment_mode\" 强制指定 line / blank）",
        f"{'='*66}",
    ]
    n_red = 0

    for ch in chapters:
        head = f"\n{ch.chapter_id}"
        if ch.title:
            head += f"  «{ch.title}»"
        lines.append(head)
        lines.append(
            f"  {ch.chars} 字 / {ch.para_count} 段 / 段均 {ch.para_mean:.1f} / "
            f"变异系数 {ch.para_cv:.2f} / 短段 {ch.short_para_ratio:.0%} / "
            f"对话 {ch.dialogue_ratio:.0%} / 省略号 {ch.density(ELLIPSIS.pattern):.1f}/千字"
        )
        reds = [i for i in ch.issues if i.level == "red"]
        yellows = [i for i in ch.issues if i.level == "yellow"]
        n_red += len(reds)
        if not reds and not yellows:
            lines.append("  ✓ 通过")
        for i in reds + yellows:
            lines.append(f"  {LEVEL_MARK[i.level]} [{i.code}] {i.message}")

    total_chars = sum(c.chars for c in chapters)
    total_red = sum(1 for c in chapters for i in c.issues if i.level == "red")
    total_yel = sum(1 for c in chapters for i in c.issues if i.level == "yellow")

    lines.append(f"\n{'-'*66}")
    lines.append(
        f"合计 {len(chapters)} 章 / {total_chars} 字 / "
        f"章均 {total_chars // max(len(chapters), 1)} 字"
    )
    lines.append(f"红灯 {total_red} 项（必改） · 黄灯 {total_yel} 项（看上下文判断）")
    return "\n".join(lines), total_red


def render_json(chapters: list[ChapterStats]) -> str:
    payload = {
        "chapters": [
            {
                "id": c.chapter_id,
                "title": c.title,
                "chars": c.chars,
                "paragraphs": c.para_count,
                "para_mean": round(c.para_mean, 2),
                "para_cv": round(c.para_cv, 3),
                "short_para_ratio": round(c.short_para_ratio, 3),
                "dialogue_ratio": round(c.dialogue_ratio, 3),
                "ellipsis_per_kilo": round(c.density(ELLIPSIS.pattern), 2),
                "exclamation_per_kilo": round(c.density(EXCLAMATION.pattern), 2),
                "red": sum(1 for i in c.issues if i.level == "red"),
                "yellow": sum(1 for i in c.issues if i.level == "yellow"),
                "issues": [
                    {"level": i.level, "code": i.code, "message": i.message}
                    for i in c.issues
                    if i.level != "info"
                ],
            }
            for c in chapters
        ]
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def render_md(path: Path, chapters: list[ChapterStats]) -> str:
    lines = [
        f"# 机检报告：{path.name}",
        "",
        "| 章 | 字数 | 段数 | 段均 | 变异系数 | 短段 | 对话 | 省略号/千字 | 红灯 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for c in chapters:
        reds = sum(1 for i in c.issues if i.level == "red")
        lines.append(
            f"| {c.chapter_id} | {c.chars} | {c.para_count} | {c.para_mean:.0f} | "
            f"{c.para_cv:.2f} | {c.short_para_ratio:.0%} | {c.dialogue_ratio:.0%} | "
            f"{c.density(ELLIPSIS.pattern):.1f} | {reds} |"
        )
    problems = [(c, i) for c in chapters for i in c.issues if i.level != "info"]
    if problems:
        lines += ["", "## 问题清单", ""]
        for c, i in problems:
            lines.append(f"- `{i.code}` **{c.chapter_id}** {LEVEL_MARK[i.level]} {i.message}")
    return "\n".join(lines)


# ---------------------------------------------------------------- 入口

DEFAULT_CONFIG = {
    "chapter_words": {"min": 2500, "max": 3500, "target": 3100},
    "paragraph_words": {"min": 15, "max": 60, "cv_min": 0.7},
    "short_paragraph_ratio": {"min": 0.10, "max": 0.45},
    "ellipsis_per_kilo": {"min": 4, "max": 10},
    "exclamation_per_kilo": {"max": 1.0},
    "double_exclamation_max": 0,
    "dialogue_ratio": {"min": 0.25, "max": 0.70},
    "quote_style": "curly",
    "bridge_templates_max": 0,
    "not_a_but_b_max": 2,
}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="中文小说稿机械检查（尺寸 / 标点 / AI 腔句式）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例：\n  python3 check_prose.py 第397-406章.txt --config fingerprint.json\n"
        "  python3 check_prose.py 正文/ --md > 报告.md",
    )
    ap.add_argument("target", help="章节 txt 文件或目录")
    ap.add_argument("--config", help="fingerprint.json 路径；省略则用内置默认阈值")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--md", action="store_true", help="输出 Markdown 表格")
    ap.add_argument("--calibrate", action="store_true",
                    help="只统计分布并从样本推导阈值，不做判定")
    ap.add_argument("--write-config", metavar="PATH",
                    help="配合 --calibrate：把推导出的阈值写入该 json 文件")
    args = ap.parse_args(argv)

    cfg = DEFAULT_CONFIG
    if args.config:
        try:
            cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            print(f"读取配置失败：{e}", file=sys.stderr)
            return 2
    elif not args.calibrate:
        print(
            "⚠ 未提供 --config，正在使用内置示例阈值。\n"
            "  这些阈值来自作者自己的样本，对你的书大概率不适用。\n"
            "  正确做法：先用参照文本跑 --calibrate --write-config 生成配置。\n",
            file=sys.stderr,
        )

    target = Path(args.target)
    if not target.exists():
        print(f"路径不存在：{target}", file=sys.stderr)
        return 2

    if target.is_dir():
        files = sorted(p for p in target.iterdir() if p.suffix.lower() in (".txt", ".md"))
    else:
        files = [target]
    if not files:
        print(f"目录下没有 .txt / .md 文件：{target}", file=sys.stderr)
        return 2

    # 校准模式：不做判定，只给分布与推导阈值
    if args.calibrate:
        all_ch: list[ChapterStats] = []
        sample = ""
        for f in files:
            sample += f.read_text(encoding="utf-8", errors="replace")
            all_ch.extend(analyze(f, cfg))
        report, derived = calibrate(all_ch, sample)
        print("\n" + "=" * 66)
        print(f"校准模式（不判定）：{target}")
        print("=" * 66)
        print(f"分段方式：{'空行' if all_ch and all_ch[0].segment_mode == 'blank' else '单换行'}")
        print(report)
        if args.write_config:
            Path(args.write_config).parent.mkdir(parents=True, exist_ok=True)
            Path(args.write_config).write_text(
                json.dumps(derived, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            print(f"\n已写入：{args.write_config}")
        return 0

    all_chapters: list[ChapterStats] = []
    per_file: list[tuple[Path, list[ChapterStats]]] = []
    for f in files:
        chapters = analyze(f, cfg)
        per_file.append((f, chapters))
        all_chapters.extend(chapters)

    if args.json:
        print(render_json(all_chapters))
        n_red = sum(1 for c in all_chapters for i in c.issues if i.level == "red")
    elif args.md:
        print("\n\n".join(render_md(f, chs) for f, chs in per_file))
        n_red = sum(1 for c in all_chapters for i in c.issues if i.level == "red")
    else:
        n_red = 0
        for f, chapters in per_file:
            text, r = render_text(f, chapters)
            print(text)
            n_red += r

    return 1 if n_red else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
