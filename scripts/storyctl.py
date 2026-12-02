#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""webnovel-craft 工具集。

子命令：
  status    盘点一本书的真实进度（正文、缺口、阅读版、大纲、追踪、字数异常）
  check     单章/整本书机检（字数、标点、禁词、节奏、章名）
  render    生成米黄纸质 HTML 阅读版，可选同步追踪/上下文.md
  calibrate 从已交付正文统计个人文风基线（中位数/分位数）
  titles    列出章名并检查四字对仗
  manifest  校验批次 manifest.json
  workflow  从 manifest + 模板生成长航 .dwf.ts

只依赖 Python 标准库。所有路径支持中文。
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from statistics import mean, median
from typing import Iterable, Iterator

# 仓库根：本脚本在 <repo>/scripts/ 下
ROOT = Path(__file__).resolve().parents[1]
# 配置核：默认用仓库自带 core/；私有层用 WEBNOVEL_CORE 指过去覆盖
CORE = Path(os.environ.get("WEBNOVEL_CORE") or (ROOT / "core")).resolve()
# 私有 core 里有 red-lines.json 就优先用它，否则用随仓库分发的默认红线
_PRIVATE_RED_LINES = CORE / "red-lines.json"
RED_LINES_PATH = _PRIVATE_RED_LINES if _PRIVATE_RED_LINES.exists() else CORE / "red-lines.default.json"
DEFAULT_TEMPLATE = Path(
    os.environ.get("WEBNOVEL_TEMPLATE") or (ROOT / "templates" / "batch-workflow.dwf.ts.tmpl")
)

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
CN_NUM = "零〇一二三四五六七八九十百两"
CHAPTER_HEAD_RE = re.compile(rf"^\s*#?\s*第\s*([{CN_NUM}0-9]+)\s*章[^\n]*$", re.M)
TITLE_RE = re.compile(r"^\s*#\s*(.+?)\s*$", re.M)
OUTLINE_RANGE_RE = re.compile(r"细纲_第\s*(\d+)\s*-\s*(\d+)\s*章")
OUTLINE_SINGLE_RE = re.compile(r"细纲_第\s*(\d+)\s*章")
ASCII_QUOTE_RE = re.compile(r'"')
ELLIPSIS_RE = re.compile(r"…+")

CN_DIGITS = {
    "零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
}


def cn_num_to_int(raw: str) -> int | None:
    """把「一百二十三」「十二」「三」转成整数；阿拉伯数字直接转。"""
    raw = raw.strip()
    if raw.isdigit():
        return int(raw)
    if not raw:
        return None
    total = 0
    section = 0
    number = 0
    for ch in raw:
        if ch in CN_DIGITS:
            number = CN_DIGITS[ch]
        elif ch == "十":
            section += (number or 1) * 10
            number = 0
        elif ch == "百":
            section += (number or 1) * 100
            number = 0
        else:
            return None
    return total + section + number


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def extract_num(text: str) -> int | None:
    m = re.search(rf"第\s*([{CN_NUM}0-9]+)\s*章", text)
    return cn_num_to_int(m.group(1)) if m else None


def title_of(text: str, fallback: str) -> str:
    m = TITLE_RE.search(text)
    if m:
        return m.group(1).strip()
    m = CHAPTER_HEAD_RE.search(text)
    if m:
        return m.group(0).strip().lstrip("#").strip()
    return fallback


def clean_title(title: str) -> str:
    return re.sub(rf"^第\s*[{CN_NUM}0-9]+\s*章\s*", "", title).strip()


def body_lines(text: str) -> list[str]:
    """按非空行切段；去掉标题行、章头、分隔线。"""
    out: list[str] = []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("#"):
            continue
        if s in {"---", "***", "___"}:
            continue
        if CHAPTER_HEAD_RE.match(s):
            continue
        out.append(s)
    return out


def count_cjk(text: str) -> int:
    return len(CJK_RE.findall(text))


@dataclass
class Chapter:
    num: int | None
    title: str
    text: str
    path: Path


def split_txt(path: Path) -> Iterator[Chapter]:
    text = read_text(path)
    matches = list(CHAPTER_HEAD_RE.finditer(text))
    if not matches:
        yield Chapter(extract_num(path.name), title_of(text, path.stem), text, path)
        return
    for i, m in enumerate(matches):
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        chunk = text[start:end]
        num = cn_num_to_int(m.group(1))
        yield Chapter(num, m.group(0).strip().lstrip("#").strip(), chunk, path)


def numeric_key(path: Path) -> tuple:
    n = extract_num(path.name)
    return (0, n) if n is not None else (1, path.name)


def is_chapter_file(path: Path) -> bool:
    if path.suffix.lower() == ".txt":
        return True
    if path.suffix.lower() == ".md":
        return bool(re.search(rf"第\s*[{CN_NUM}0-9]+\s*章", path.name))
    return False


def iter_chapters(target: str | Path) -> Iterator[Chapter]:
    p = Path(target)
    if not p.exists():
        return
    if p.is_file():
        if p.suffix.lower() == ".txt":
            yield from split_txt(p)
        else:
            text = read_text(p)
            yield Chapter(extract_num(p.name) or extract_num(text), title_of(text, p.stem), text, p)
        return
    if (p / "正文").is_dir():
        body = p / "正文"
        files = [f for f in body.iterdir() if f.suffix.lower() in {".md", ".txt"} and f.is_file()]
    else:
        body = p
        files = [f for f in body.iterdir() if f.is_file() and is_chapter_file(f)]
    for f in sorted(files, key=numeric_key):
        if f.suffix.lower() == ".txt":
            yield from split_txt(f)
        else:
            text = read_text(f)
            yield Chapter(extract_num(f.name) or extract_num(text), title_of(text, f.stem), text, f)


def load_red_lines() -> dict:
    if not RED_LINES_PATH.exists():
        return {"thresholds": {}, "patterns": [], "structure_checks": [], "title_rules": {}}
    return json.loads(RED_LINES_PATH.read_text(encoding="utf-8"))


def load_profile(path: str | None) -> dict:
    if not path:
        return {}
    p = Path(path)
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


def auto_profile(book_dir: Path) -> dict:
    """按书目录名匹配 core/profiles/*.json 的 book 字段。"""
    profiles_dir = CORE / "profiles"
    if not profiles_dir.is_dir():
        return {}
    name = book_dir.name
    for f in sorted(profiles_dir.glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        book = data.get("book", "")
        if book and (book == name or book in name or name in book):
            return data
    return {}


def profile_from_book_card(start: Path) -> dict:
    """从 00_作品卡.md 里找文风基线路径；找不到再按目录名匹配。"""
    cur = start if start.is_dir() else start.parent
    for _ in range(5):
        card = cur / "00_作品卡.md"
        if card.exists():
            text = card.read_text(encoding="utf-8")
            m = re.search(r"`([^`]*core/profiles/[^`]+\.json)`", text)
            if m:
                raw = m.group(1)
                if raw.startswith("/"):
                    return load_profile(raw)
                idx = raw.find("core/profiles/")
                if idx >= 0:
                    return load_profile(str(CORE.parent / raw[idx:]))
            return auto_profile(cur)
        if cur.parent == cur:
            break
        cur = cur.parent
    return {}


def merged_thresholds(red: dict, profile: dict) -> dict:
    thresholds = {k: dict(v) if isinstance(v, dict) else v
                  for k, v in red.get("thresholds", {}).items()}
    for key, value in (profile.get("thresholds") or {}).items():
        if isinstance(value, dict) and isinstance(thresholds.get(key), dict):
            thresholds[key] = {**thresholds[key], **value}
        else:
            thresholds[key] = value
    return thresholds


def per_kilo(n: int | float, cjk: int) -> float:
    return round(n / cjk * 1000, 2) if cjk else 0.0


def metrics(text: str) -> dict:
    paras = body_lines(text)
    body = "\n".join(paras)
    cjk = count_cjk(body)
    para_lens = [count_cjk(p) for p in paras if count_cjk(p) > 0]
    para_mean = round(mean(para_lens), 2) if para_lens else 0.0
    short = sum(1 for n in para_lens if n <= 20)
    dialogue = sum(1 for p in paras if "“" in p or "「" in p or '"' in p)
    exclamation = body.count("！") + body.count("!")
    ellipsis = len(ELLIPSIS_RE.findall(body))
    left = body.count("“") + body.count("「")
    right = body.count("”") + body.count("」")
    ascii_quotes = len(ASCII_QUOTE_RE.findall(body))
    full_balanced = left == right and left > 0
    ascii_balanced = ascii_quotes > 0 and ascii_quotes % 2 == 0
    balanced = full_balanced or (left == 0 and right == 0 and ascii_balanced)
    return {
        "cjk": cjk,
        "paragraphs": len(para_lens),
        "para_mean": para_mean,
        "short_para_ratio": round(short / len(para_lens), 3) if para_lens else 0.0,
        "dialogue_ratio": round(dialogue / len(para_lens), 3) if para_lens else 0.0,
        "exclamation": exclamation,
        "exclamation_per_kilo": per_kilo(exclamation, cjk),
        "ellipsis": ellipsis,
        "ellipsis_per_kilo": per_kilo(ellipsis, cjk),
        "question": body.count("？") + body.count("?"),
        "quotes_left": left,
        "quotes_right": right,
        "quotes_balanced": balanced,
        "full_quotes_balanced": full_balanced,
        "ascii_quotes": ascii_quotes,
        "ascii_quotes_balanced": ascii_balanced,
        "english_letters": len(re.findall(r"[A-Za-z]", body)),
    }


def scan_patterns(text: str, red: dict) -> list[dict]:
    issues: list[dict] = []
    lines = text.splitlines()
    for pat in red.get("patterns", []):
        try:
            rx = re.compile(pat.get("regex", ""))
        except re.error:
            continue
        hits: list[tuple[int, str, str]] = []
        for i, line in enumerate(lines, 1):
            for m in rx.finditer(line):
                hits.append((i, m.group(0), line.strip()))
        if not hits:
            continue
        max_per = pat.get("max_per_chapter")
        severity = pat.get("severity", "warning")
        if max_per is not None and len(hits) <= max_per:
            continue
        if max_per is not None and len(hits) > max_per:
            severity = "must_fix"
        if severity not in {"must_fix", "context", "warning"}:
            continue
        seen: list[str] = []
        samples: list[str] = []
        for _, matched, line in hits:
            if line not in seen:
                seen.append(line)
                samples.append(line[:90] + ("…" if len(line) > 90 else ""))
            if len(samples) >= 3:
                break
        issues.append({
            "id": pat.get("id", ""),
            "label": pat.get("label", pat.get("id", "")),
            "severity": severity,
            "category": pat.get("category", ""),
            "count": len(hits),
            "lines": sorted({h[0] for h in hits})[:12],
            "samples": samples,
            "note": pat.get("note", ""),
            "fix": pat.get("fix", ""),
        })
    order = {"must_fix": 0, "context": 1, "warning": 2}
    issues.sort(key=lambda x: (order.get(x["severity"], 3), -x["count"]))
    return issues


def check_titles(title: str, red: dict) -> list[dict]:
    rules = red.get("title_rules", {})
    issues: list[dict] = []
    clean = clean_title(title)
    if not clean:
        return issues
    if clean in rules.get("ban_examples", []):
        issues.append({"severity": "must_fix", "label": "章名黑名单", "detail": clean})
    parts = re.split(r"[，,]", clean)
    if len(parts) == 2 and all(len(p.strip()) == 4 for p in parts if p.strip()):
        issues.append({"severity": "must_fix", "label": "四字对仗章名", "detail": clean})
    if len(clean) > int(rules.get("max_chars", 14)):
        issues.append({"severity": "warning", "label": "章名偏长", "detail": f"{len(clean)} 字：{clean}"})
    return issues


def check_text(chapter: Chapter, red: dict, profile: dict | None = None) -> dict:
    profile = profile or {}
    m = metrics(chapter.text)
    issues = scan_patterns(chapter.text, red)
    thresholds = merged_thresholds(red, profile)
    flags = profile.get("flags") or {}

    def add(severity: str, label: str, detail: str, fix: str = "") -> None:
        issues.append({"id": label, "label": label, "severity": severity, "count": 1,
                       "lines": [], "samples": [detail], "note": "", "fix": fix})

    ch_range = thresholds.get("chapter_cjk")
    if isinstance(ch_range, dict) and m["cjk"]:
        lo, hi = ch_range.get("min"), ch_range.get("max")
        if (lo is not None and m["cjk"] < lo) or (hi is not None and m["cjk"] > hi):
            add("warning", "字数区间", f"{m['cjk']} 字（参考 {lo}-{hi}）",
                "按剧情自然断章，不为凑字数注水或硬掐。")

    exc = thresholds.get("exclamation_per_kilo")
    if isinstance(exc, dict):
        if exc.get("fail") is not None and m["exclamation_per_kilo"] > exc["fail"]:
            add("must_fix", "感叹号超标", f"{m['exclamation']} 个（{m['exclamation_per_kilo']}/千字）",
                "非生死怒吼改句号/逗号/问号，目标压到 5/千字以下。")
        elif exc.get("warn") is not None and m["exclamation_per_kilo"] > exc["warn"]:
            add("warning", "感叹号偏多", f"{m['exclamation']} 个（{m['exclamation_per_kilo']}/千字）")

    ell = thresholds.get("ellipsis_per_kilo")
    if isinstance(ell, dict) and m["cjk"]:
        low, high = ell.get("warn_low"), ell.get("warn_high")
        if low is not None and m["ellipsis_per_kilo"] < low:
            add("warning", "省略号偏少", f"{m['ellipsis_per_kilo']}/千字（参考 ≥{low}）")
        elif high is not None and m["ellipsis_per_kilo"] > high:
            add("warning", "省略号偏多", f"{m['ellipsis_per_kilo']}/千字（参考 ≤{high}）")

    para = thresholds.get("paragraph_mean")
    if isinstance(para, dict):
        low, high = para.get("warn_low"), para.get("warn_high")
        if (low is not None and m["para_mean"] < low) or (high is not None and m["para_mean"] > high):
            add("warning", "段均字数异常", f"{m['para_mean']} 字/段")

    dia = thresholds.get("dialogue_ratio")
    if isinstance(dia, dict):
        low, high = dia.get("warn_low"), dia.get("warn_high")
        if (low is not None and m["dialogue_ratio"] < low) or (high is not None and m["dialogue_ratio"] > high):
            add("warning", "对话占比异常", f"{round(m['dialogue_ratio']*100)}%")

    short = thresholds.get("short_para_ratio")
    if isinstance(short, dict):
        low, high = short.get("warn_low"), short.get("warn_high")
        if (low is not None and m["short_para_ratio"] < low) or (high is not None and m["short_para_ratio"] > high):
            add("warning", "短段占比异常", f"{round(m['short_para_ratio']*100)}%")

    no_quotes = m["quotes_left"] == 0 and m["quotes_right"] == 0 and m["ascii_quotes"] == 0
    if no_quotes:
        if not flags.get("allow_no_quotes"):
            add("warning", "全文无引号", "正文没有任何对话引号",
                "若本章有对话，补齐全角引号；若纯叙述，忽略。")
    elif not m["quotes_balanced"]:
        add("must_fix", "引号不配平", f"左 {m['quotes_left']} / 右 {m['quotes_right']}；半角 {m['ascii_quotes']}",
            "补齐或删掉落单的引号。")
    if m["ascii_quotes"]:
        severity = "must_fix" if flags.get("ascii_quotes") == "forbid" else "warning"
        add(severity, "半角引号", f"{m['ascii_quotes']} 个",
            "统一改成全角「“”」。")
    if m["english_letters"]:
        add("warning", "正文含英文字母", f"{m['english_letters']} 个",
            "改成中文或删掉（书名/专名确需保留时说明）。")

    title_issues = check_titles(chapter.title, red)

    return {
        "file": str(chapter.path),
        "num": chapter.num,
        "title": chapter.title,
        "clean_title": clean_title(chapter.title),
        "metrics": m,
        "issues": issues,
        "title_issues": title_issues,
        "must_fix": sum(1 for i in issues if i["severity"] == "must_fix") + len(title_issues),
        "warnings": sum(1 for i in issues if i["severity"] == "warning"),
    }


def format_check(result: dict, brief: bool = False) -> str:
    m = result["metrics"]
    if brief:
        return (f"{result['title']}：{m['cjk']} 字，必须改 {result['must_fix']}，"
                f"可改 {result['warnings']}")
    no_quotes = m["quotes_left"] == 0 and m["quotes_right"] == 0 and m["ascii_quotes"] == 0
    if no_quotes:
        quote_line = "  引号：无"
    else:
        quote_line = f"  引号 {m['quotes_left']}/{m['quotes_right']} {'配平' if m['quotes_balanced'] else '不配平'}"
    if m["ascii_quotes"]:
        quote_line += f" · 半角 {m['ascii_quotes']}（{'偶数' if m['ascii_quotes_balanced'] else '奇数'}）"
    lines = [
        f"{result['title']}",
        f"  字数 {m['cjk']} · 段 {m['paragraphs']} · 段均 {m['para_mean']} · "
        f"短段 {round(m['short_para_ratio']*100)}% · 对话 {round(m['dialogue_ratio']*100)}% · "
        f"叹号 {m['exclamation']} ({m['exclamation_per_kilo']}/千) · "
        f"省略号 {m['ellipsis']} ({m['ellipsis_per_kilo']}/千)",
        quote_line,
    ]
    if result["must_fix"]:
        lines.append(f"  必须改 {result['must_fix']} 项：")
        for issue in result["issues"]:
            if issue["severity"] != "must_fix":
                continue
            where = f" · L{','.join(map(str, issue['lines'][:5]))}" if issue.get("lines") else ""
            sample = f" · {issue['samples'][0]}" if issue.get("samples") else ""
            lines.append(f"    [{issue['label']}] {issue['count']} 处{where}{sample}")
        for issue in result["title_issues"]:
            lines.append(f"    [{issue['label']}] {issue['detail']}")
    if result["warnings"]:
        lines.append(f"  可改 {result['warnings']} 项：")
        for issue in result["issues"]:
            if issue["severity"] != "warning":
                continue
            sample = f" · {issue['samples'][0]}" if issue.get("samples") else ""
            lines.append(f"    [{issue['label']}] {issue['count']} 处{sample}")
    if not result["must_fix"] and not result["warnings"]:
        lines.append("  全部通过。")
    return "\n".join(lines)


def render_html(md_path: Path, html_path: Path, book_title: str | None,
                chapter_title: str | None) -> dict:
    text = read_text(md_path)
    title = chapter_title or title_of(text, md_path.stem)
    m = metrics(text)
    paras = body_lines(text)
    book = book_title or md_path.parent.parent.name
    body_html = "\n".join(f"<p>{html.escape(p)}</p>" for p in paras)
    doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{html.escape(title)} - {html.escape(book)}</title>
<style>
  body {{
    background-color: #f7f5ef;
    color: #2b2b2b;
    font-family: -apple-system, "Songti SC", "STSong", "Source Han Serif SC", "SimSun", serif;
    font-size: 19px;
    line-height: 1.88;
    margin: 0;
    padding: 50px 24px 100px 24px;
    display: flex;
    justify-content: center;
  }}
  .container {{ max-width: 720px; width: 100%; }}
  .header {{
    text-align: center;
    margin-bottom: 40px;
    padding-bottom: 20px;
    border-bottom: 1px solid #dcd7ca;
  }}
  h1 {{ font-size: 26px; color: #1a1a1a; margin: 0 0 10px 0; font-weight: 600; }}
  .meta {{ font-size: 14px; color: #8c8275; letter-spacing: 1px; }}
  p {{ text-indent: 2em; margin: 0 0 1.25em 0; text-align: justify; word-break: break-word; }}
  .footer {{
    margin-top: 50px;
    padding-top: 20px;
    border-top: 1px dashed #dcd7ca;
    text-align: center;
    font-size: 14px;
    color: #a09587;
  }}
</style>
</head>
<body>
<div class="container">
  <div class="header">
    <h1>{html.escape(title)}</h1>
    <div class="meta">{html.escape(book)} · 纯字数：{m['cjk']}字 · macOS空格优雅阅读版</div>
  </div>
  {body_html}
  <div class="footer">— 本章完 —</div>
</div>
</body>
</html>"""
    html_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.write_text(doc, encoding="utf-8")
    return {"char_count": m["cjk"], "quotes_balanced": m["quotes_balanced"],
            "html_path": str(html_path), "title": title}


def update_context(context_path: Path, num: int | None, cjk: int) -> None:
    if not context_path.exists() or num is None:
        return
    text = context_path.read_text(encoding="utf-8")
    new_line = f"当前章：第{num}章（纯字数：{cjk}字）"
    if re.search(r"当前章：第\d+章.*", text):
        text = re.sub(r"当前章：第\d+章.*", new_line, text, count=1)
    else:
        text = text.rstrip() + "\n\n" + new_line + "\n"
    context_path.write_text(text, encoding="utf-8")


def ranges(nums: Iterable[int]) -> list[str]:
    nums = sorted(set(nums))
    if not nums:
        return []
    out: list[str] = []
    start = prev = nums[0]
    for n in nums[1:]:
        if n == prev + 1:
            prev = n
            continue
        out.append(str(start) if start == prev else f"{start}-{prev}")
        start = prev = n
    out.append(str(start) if start == prev else f"{start}-{prev}")
    return out


def pick_outline(outline_dir: Path, next_num: int | None) -> tuple[Path | None, str]:
    """优先选覆盖下一章的细纲，其次选章号最大的细纲，最后退回卷纲/大纲。"""
    if not outline_dir.is_dir():
        return None, ""
    detailed: list[tuple[int, int, Path]] = []
    for f in outline_dir.glob("细纲_*.md"):
        m = OUTLINE_RANGE_RE.search(f.name)
        if m:
            detailed.append((int(m.group(1)), int(m.group(2)), f))
            continue
        m = OUTLINE_SINGLE_RE.search(f.name)
        if m:
            n = int(m.group(1))
            detailed.append((n, n, f))
    if detailed:
        if next_num is not None:
            for start, end, f in detailed:
                if start <= next_num <= end:
                    return f, "覆盖下一章"
        start, end, f = max(detailed, key=lambda x: (x[1], x[0]))
        note = f"下一章第{next_num}章不在此细纲内，需补纲" if next_num and next_num > end else ""
        return f, note
    volumes = sorted(outline_dir.glob("卷纲_*.md"))
    if volumes:
        return volumes[-1], "只有卷纲，细纲待补"
    main = outline_dir / "大纲.md"
    if main.exists():
        return main, "只有全书大纲，卷纲/细纲待补"
    return None, ""


def cmd_status(args: argparse.Namespace) -> int:
    p = Path(args.book_dir)
    chapters = list(iter_chapters(p))
    nums = [c.num for c in chapters if c.num is not None]
    latest = max(nums) if nums else None
    all_nums = set(range(min(nums), latest + 1)) if nums else set()
    missing = sorted(all_nums - set(nums))

    html_dir = p / "阅读版"
    html_nums: set[int] = set()
    if html_dir.is_dir():
        for f in html_dir.glob("*.html"):
            n = extract_num(f.name)
            if n is not None:
                html_nums.add(n)
    missing_html = sorted(set(nums) - html_nums)

    outline_path, outline_note = pick_outline(p / "大纲", (latest + 1) if latest else None)
    tracking = p / "追踪" / "上下文.md"

    red = load_red_lines()
    profile = load_profile(getattr(args, "profile", None)) if getattr(args, "profile", None) else profile_from_book_card(p)
    thresholds = merged_thresholds(red, profile)
    ch_range = thresholds.get("chapter_cjk") or {}
    lo = ch_range.get("min", 2200)
    hi = ch_range.get("max", 3800)
    anomalies: list[dict] = []
    for c in chapters:
        m = metrics(c.text)
        if m["cjk"] and not (lo <= m["cjk"] <= hi):
            anomalies.append({"num": c.num, "title": clean_title(c.title), "cjk": m["cjk"]})

    result = {
        "book_dir": str(p),
        "profile": profile.get("book"),
        "chapters": len(nums),
        "range": [min(nums), latest] if nums else None,
        "latest": latest,
        "next": (latest + 1) if latest else 1,
        "missing": missing,
        "missing_ranges": ranges(missing),
        "html_count": len(html_nums),
        "missing_html": missing_html,
        "missing_html_ranges": ranges(missing_html),
        "latest_outline": outline_path.name if outline_path else None,
        "latest_outline_path": str(outline_path) if outline_path else None,
        "latest_outline_note": outline_note,
        "tracking": str(tracking) if tracking.exists() else None,
        "anomalies": anomalies,
    }

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    print(f"书：{p.name}")
    if nums:
        print(f"正文：{len(nums)} 章（{min(nums)}-{latest}）")
        if missing:
            print(f"缺口：{', '.join(result['missing_ranges'])}")
        print(f"阅读版：{len(html_nums)} 个" + (f"，缺 {', '.join(result['missing_html_ranges'])}" if missing_html else "，齐全"))
        print(f"下一章：第{latest + 1}章")
    else:
        print("正文：未找到章节")
    if outline_path:
        suffix = f"（{outline_note}）" if outline_note else ""
        print(f"最新细纲：{outline_path.name}{suffix}")
    if tracking.exists():
        tail = [l for l in tracking.read_text(encoding="utf-8").splitlines() if l.strip()][-3:]
        print("追踪末尾：" + " / ".join(tail))
    if anomalies:
        print(f"字数异常：{len(anomalies)} 章")
        for a in anomalies[:8]:
            print(f"  第{a['num']}章 {a['title']}：{a['cjk']} 字")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    red = load_red_lines()
    p = Path(args.target)
    if args.profile:
        profile = load_profile(args.profile)
    else:
        profile = profile_from_book_card(p)
    chapters = list(iter_chapters(p))
    if not chapters:
        print(json.dumps({"error": f"没有找到章节：{p}"}, ensure_ascii=False))
        return 2
    results = [check_text(c, red, profile) for c in chapters]
    if args.json:
        print(json.dumps(results if len(results) > 1 else results[0], ensure_ascii=False, indent=2))
    else:
        brief = len(results) > 1 and not args.full
        for i, r in enumerate(results):
            if i:
                print()
            print(format_check(r, brief=brief))
        if brief:
            total_must = sum(r["must_fix"] for r in results)
            total_warn = sum(r["warnings"] for r in results)
            print(f"\n合计：{len(results)} 章，必须改 {total_must}，可改 {total_warn}。"
                  f"要看逐章明细加 --full。")
    if args.strict and any(r["must_fix"] for r in results):
        return 1
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    md = Path(args.md)
    out = Path(args.html)
    if not md.exists():
        print(json.dumps({"error": f"文件不存在：{md}"}, ensure_ascii=False))
        return 2
    result = render_html(md, out, args.book_title, args.chapter_title)
    if args.context:
        update_context(Path(args.context), extract_num(md.name) or extract_num(read_text(md)), result["char_count"])
    print(json.dumps(result, ensure_ascii=False))
    return 0


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    values = sorted(values)
    idx = (len(values) - 1) * p
    lo = int(idx)
    hi = min(lo + 1, len(values) - 1)
    return round(values[lo] + (values[hi] - values[lo]) * (idx - lo), 2)


def cmd_calibrate(args: argparse.Namespace) -> int:
    chapters = list(iter_chapters(args.target))
    if args.last:
        chapters = chapters[-int(args.last):]
    if not chapters:
        print(json.dumps({"error": f"没有找到章节：{args.target}"}, ensure_ascii=False))
        return 2
    red = load_red_lines()
    rows: list[dict] = []
    banned_hits = 0
    for c in chapters:
        m = metrics(c.text)
        if not m["cjk"]:
            continue
        issues = scan_patterns(c.text, red)
        hits = sum(i["count"] for i in issues if i["severity"] == "must_fix")
        banned_hits += hits
        rows.append({**m, "banned_hits": hits, "title": c.title, "num": c.num})
    if not rows:
        print(json.dumps({"error": "没有有效正文"}, ensure_ascii=False))
        return 2
    fields = ["cjk", "para_mean", "short_para_ratio", "dialogue_ratio",
              "exclamation_per_kilo", "ellipsis_per_kilo", "banned_hits"]
    summary = {}
    for f in fields:
        vals = [r[f] for r in rows]
        summary[f] = {
            "median": round(median(vals), 2),
            "mean": round(mean(vals), 2),
            "p10": percentile(vals, 0.10),
            "p25": percentile(vals, 0.25),
            "p75": percentile(vals, 0.75),
            "p90": percentile(vals, 0.90),
            "min": round(min(vals), 2),
            "max": round(max(vals), 2),
        }
    result = {"target": str(args.target), "chapters": len(rows),
              "total_cjk": sum(r["cjk"] for r in rows),
              "total_banned_hits": banned_hits,
              "summary": summary}
    if args.write:
        Path(args.write).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_titles(args: argparse.Namespace) -> int:
    chapters = list(iter_chapters(args.target))
    red = load_red_lines()
    rows = []
    for c in chapters:
        issues = check_titles(c.title, red)
        rows.append({"num": c.num, "title": c.title, "clean": clean_title(c.title),
                     "length": len(clean_title(c.title)), "issues": issues})
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        for r in rows:
            flag = " ⚠" if r["issues"] else ""
            print(f"{r['num']:>4}  {r['clean']}  ({r['length']}字){flag}")
    return 0


def validate_manifest(data: dict) -> list[str]:
    errors: list[str] = []
    book = data.get("book")
    if not isinstance(book, dict):
        errors.append("缺少 book 对象")
        return errors
    for key in ["title", "baseDir", "scriptPath", "coreDir", "writeSkillDir",
                "reviewSkillDir", "polishSkillDir", "dashboardId", "dashboardTitle"]:
        if not book.get(key):
            errors.append(f"book.{key} 缺失")
    chapters = data.get("chapters")
    if not isinstance(chapters, list) or not chapters:
        errors.append("chapters 必须是非空数组")
        return errors
    nums = set()
    for i, ch in enumerate(chapters):
        for key in ["num", "filename", "title", "craftFile", "functionDesc", "outline"]:
            if ch.get(key) in (None, ""):
                errors.append(f"chapters[{i}].{key} 缺失")
        if ch.get("num") in nums:
            errors.append(f"chapters[{i}].num 重复：{ch.get('num')}")
        nums.add(ch.get("num"))
    return errors


def cmd_manifest(args: argparse.Namespace) -> int:
    data = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    errors = validate_manifest(data)
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps({"ok": True, "chapters": len(data["chapters"])}, ensure_ascii=False))
    return 0


def cmd_workflow(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest)
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    errors = validate_manifest(data)
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, ensure_ascii=False, indent=2))
        return 1
    template_path = Path(args.template) if args.template else DEFAULT_TEMPLATE
    if not template_path.exists():
        print(json.dumps({"error": f"模板不存在：{template_path}"}, ensure_ascii=False))
        return 2
    template = template_path.read_text(encoding="utf-8")
    config_keys = [
        "title", "baseDir", "scriptPath", "coreDir", "writeSkillDir",
        "reviewSkillDir", "polishSkillDir", "profilePath", "dashboardId",
        "dashboardTitle", "pipelineNote",
    ]
    config = {k: data["book"][k] for k in config_keys if k in data["book"]}
    chapters_json = json.dumps(data["chapters"], ensure_ascii=False, indent=2)
    config_json = json.dumps(config, ensure_ascii=False, indent=2)
    out_text = template.replace("{{CONFIG_JSON}}", config_json).replace("{{CHAPTERS_JSON}}", chapters_json)
    dashboard_id = data["book"].get("dashboardId", "progress")
    out_text = out_text.replace('"{{DASHBOARD_ID}}"', json.dumps(dashboard_id, ensure_ascii=False))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(out_text, encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(out), "chapters": len(data["chapters"])}, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="webnovel-craft 成书层工具")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("status", help="盘点一本书的真实进度")
    p.add_argument("book_dir")
    p.add_argument("--json", action="store_true")
    p.add_argument("--profile", default=None, help="本书 profile JSON（默认按目录名自动匹配）")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("check", help="机检单章或整本书")
    p.add_argument("target")
    p.add_argument("--json", action="store_true")
    p.add_argument("--strict", action="store_true", help="有必须改项时退出码 1")
    p.add_argument("--full", action="store_true", help="整本书检查时也输出逐章明细")
    p.add_argument("--profile", default=None, help="本书 profile JSON（覆盖默认阈值）")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("render", help="生成米黄 HTML 阅读版")
    p.add_argument("md")
    p.add_argument("html")
    p.add_argument("--book-title", default=None)
    p.add_argument("--chapter-title", default=None)
    p.add_argument("--context", default=None, help="同步追踪/上下文.md 的当前章")
    p.set_defaults(func=cmd_render)

    p = sub.add_parser("calibrate", help="统计个人文风基线")
    p.add_argument("target")
    p.add_argument("--last", default=None, help="只统计最后 N 章")
    p.add_argument("--write", default=None)
    p.set_defaults(func=cmd_calibrate)

    p = sub.add_parser("titles", help="检查章名")
    p.add_argument("target")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_titles)

    p = sub.add_parser("manifest", help="校验批次 manifest")
    p.add_argument("manifest")
    p.set_defaults(func=cmd_manifest)

    p = sub.add_parser("workflow", help="从 manifest 生成长航工作流")
    p.add_argument("manifest")
    p.add_argument("out")
    p.add_argument("--template", default=None)
    p.set_defaults(func=cmd_workflow)

    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
