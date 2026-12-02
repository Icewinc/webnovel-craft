#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""冒烟测试：在 examples/demo-book 上跑通 storyctl 的每个子命令。

只依赖标准库 + git 仓库自带的演示书，适合直接放进 CI。
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "storyctl.py"
DEMO = ROOT / "examples" / "demo-book"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


class StoryctlSmokeTest(unittest.TestCase):
    def test_status_json(self):
        out = run("status", str(DEMO), "--json")
        self.assertEqual(out.returncode, 0, out.stderr)
        data = json.loads(out.stdout)
        self.assertEqual(data["chapters"], 2)
        self.assertEqual(data["next"], 3)

    def test_check_finds_no_must_fix_in_demo(self):
        out = run("check", str(DEMO / "正文"), "--json")
        self.assertEqual(out.returncode, 0, out.stderr)
        reports = json.loads(out.stdout)
        self.assertEqual(len(reports), 2)
        for report in reports:
            must_fix = [i for i in report["issues"] if i["severity"] in ("must_fix", "error")]
            self.assertEqual(must_fix, [], f"{report['file']} 命中必须改项")

    def test_check_flags_ai_slop(self):
        """塞一句套话，必须被 must_fix 抓到——红线清单没被改坏。"""
        sample = DEMO / "正文" / "第001章_灶上的粥.md"
        text = sample.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            dirty = Path(tmp) / "第099章_测试.md"
            dirty.write_text(text + "\n\n他眼底闪过一丝不易察觉的冷意，嘴角勾起一抹弧度。\n", encoding="utf-8")
            out = run("check", str(dirty), "--json")
            report = json.loads(out.stdout)
            if isinstance(report, list):  # 单文件给对象，目录给数组
                report = report[0]
            ids = {i["id"] for i in report["issues"] if i["severity"] in ("must_fix", "error")}
            self.assertIn("eye-bottom", ids)
            self.assertIn("mouth-corner", ids)

    def test_titles_json(self):
        out = run("titles", str(DEMO / "正文"), "--json")
        self.assertEqual(out.returncode, 0, out.stderr)
        data = json.loads(out.stdout)
        self.assertEqual([d["clean"] for d in data], ["灶上的粥", "二十文一天"])

    def test_render_writes_html(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "out.html"
            out = run(
                "render",
                str(DEMO / "正文" / "第001章_灶上的粥.md"),
                str(target),
                "--book-title", "示例书名",
            )
            self.assertEqual(out.returncode, 0, out.stderr)
            info = json.loads(out.stdout)
            self.assertTrue(info["quotes_balanced"])
            self.assertTrue(target.exists())
            self.assertIn("示例书名", target.read_text(encoding="utf-8"))

    def test_manifest_example_valid(self):
        out = run("manifest", str(ROOT / "examples" / "chapter-manifest.example.json"))
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertTrue(json.loads(out.stdout)["ok"])

    def test_manifest_rejects_missing_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text(json.dumps({"book": {"title": "x"}, "chapters": []}), encoding="utf-8")
            out = run("manifest", str(bad))
            self.assertEqual(out.returncode, 1)
            self.assertFalse(json.loads(out.stdout)["ok"])


class PortabilityTest(unittest.TestCase):
    """仓库里不许出现写死的家目录路径，也不许滴水不漏地只在自己机器上能跑。"""

    def test_no_absolute_home_paths(self):
        offenders = []
        for path in ROOT.rglob("*"):
            if not path.is_file() or path.suffix not in (".md", ".py", ".json", ".yml", ".tmpl"):
                continue
            if ".git" in path.parts or path.resolve() == Path(__file__).resolve():
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for marker in ("/Users/", "/home/", "C:\\Users"):
                if marker in text:
                    offenders.append(f"{path.relative_to(ROOT)} 含 {marker}")
        self.assertEqual(offenders, [])


class RedLinesTest(unittest.TestCase):
    def test_default_red_lines_is_valid_json(self):
        path = ROOT / "core" / "red-lines.default.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertIn("thresholds", data)
        self.assertGreaterEqual(len(data["patterns"]), 40)
        for p in data["patterns"]:
            # 每条规则都要能被 re 编译，否则 check 会在运行时炸
            import re
            re.compile(p["regex"])


if __name__ == "__main__":
    unittest.main()
