#!/usr/bin/env python3
"""Release-gate tests for course-knowledge-curator (stdlib unittest).

Run (from skill dir):
  python -m unittest discover -s tests -p 'test_*.py' -v
Or from anywhere:
  python -m unittest discover -s <skill-dir>/tests -p 'test_*.py' -v
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import ckw_utils  # noqa: E402
import transforms  # noqa: E402


class UtilsTests(unittest.TestCase):
    def test_atomic_write_and_within(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "root"
            p = root / "a" / "b.md"
            ckw_utils.atomic_write_text(p, "hello\n")
            self.assertEqual(p.read_text(encoding="utf-8"), "hello\n")
            self.assertEqual(ckw_utils.ensure_within(p, root), p.resolve())
            with self.assertRaises(ValueError):
                ckw_utils.ensure_within(root / ".." / "outside.md", root)

    def test_python_supported_returns_tuple(self):
        ok, version, hint = ckw_utils.python_supported()
        self.assertIsInstance(ok, bool)
        self.assertTrue(version)
        self.assertIsInstance(hint, str)


class TransformTests(unittest.TestCase):
    def test_plain_text_untouched(self):
        s = "省略 pmt 参数就不能省略 fv 参数；回归系数为 0"
        out, changed = transforms.convert_inline_math(s)
        self.assertFalse(changed)
        self.assertEqual(out, s)

    def test_inline_math_conversion(self):
        out, changed = transforms.convert_inline_math("若 P(A)>0、P(B)>0 则独立与互斥不能同时成立")
        self.assertTrue(changed)
        self.assertIn("$P(A)>0$", out)
        self.assertIn("$P(B)>0$", out)
        out2, changed2 = transforms.convert_inline_math("已有 $x^2$ 公式不改")
        self.assertFalse(changed2)
        self.assertEqual(out2, "已有 $x^2$ 公式不改")

    def test_transform_script_dry_run_and_write(self):
        with tempfile.TemporaryDirectory() as td:
            syn = Path(td) / "synthesis.json"
            syn.write_text(json.dumps({
                "course": "测试", "concepts": [
                    {"id": "c1", "name": "概念", "key_points": ["P(A)>0"]}
                ],
            }, ensure_ascii=False), encoding="utf-8")
            r = subprocess.run([sys.executable, str(SCRIPTS / "transform_synthesis.py"),
                                str(syn), "--transform", "key_points_inline_math", "--json"],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            data = json.loads(r.stdout)
            self.assertEqual(data["changes"], 1)
            self.assertFalse(data["written"])
            self.assertIn("P(A)>0", syn.read_text(encoding="utf-8"))
            r2 = subprocess.run([sys.executable, str(SCRIPTS / "transform_synthesis.py"),
                                 str(syn), "--transform", "key_points_inline_math", "--write", "--json"],
                                capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stderr)
            data2 = json.loads(r2.stdout)
            self.assertTrue(data2["written"])
            self.assertTrue(Path(data2["backup"]).exists())
            self.assertIn("$P(A)>0$", syn.read_text(encoding="utf-8"))


class BuildSafetyTests(unittest.TestCase):
    def _minimal_synthesis(self, td: Path):
        (td / "ext").mkdir()
        syn = td / "synthesis.json"
        syn.write_text(json.dumps({
            "course": "测试课", "course_slug": "test",
            "concepts": [{
                "id": "c1", "name": "概念A", "type": "DEFINITION",
                "definition": "定义", "sources": [{"file": "a.pptx", "page": 1}],
                "key_points": ["P(A)>0"], "needs_review": False,
            }],
            "relations": [], "chapters": [], "examples": [],
        }, ensure_ascii=False), encoding="utf-8")
        return syn

    def test_default_is_draft_and_explicit_publish(self):
        with tempfile.TemporaryDirectory() as td_s:
            td = Path(td_s)
            syn = self._minimal_synthesis(td)
            vault = td / "vault"
            r = subprocess.run([sys.executable, str(SCRIPTS / "build_obsidian.py"),
                                "--synthesis", str(syn), "--extractions", str(td / "ext"),
                                "--vault", str(vault)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue((vault / "99_待审核/drafts/02_知识点/概念A.md").exists())
            self.assertFalse((vault / "02_知识点/概念A.md").exists())
            r2 = subprocess.run([sys.executable, str(SCRIPTS / "build_obsidian.py"),
                                 "--synthesis", str(syn), "--extractions", str(td / "ext"),
                                 "--vault", str(vault), "--publish"], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertTrue((vault / "02_知识点/概念A.md").exists())

    def test_unsafe_course_name_rejected(self):
        with tempfile.TemporaryDirectory() as td_s:
            td = Path(td_s)
            syn = self._minimal_synthesis(td)
            data = json.loads(syn.read_text(encoding="utf-8"))
            data["course"] = "../evil"
            syn.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            r = subprocess.run([sys.executable, str(SCRIPTS / "build_obsidian.py"),
                                "--synthesis", str(syn), "--extractions", str(td / "ext"),
                                "--vault", str(td / "vault")], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)


class PipelineTests(unittest.TestCase):
    def _minimal_synthesis(self, td: Path):
        (td / "ext").mkdir(exist_ok=True)
        syn = td / "synthesis.json"
        syn.write_text(json.dumps({
            "course": "测试课", "course_slug": "test",
            "concepts": [{
                "id": "c1", "name": "概念A", "type": "DEFINITION",
                "definition": "定义", "sources": [{"file": "a.pptx", "page": 1}],
                "key_points": ["P(A)>0"], "needs_review": False,
            }],
            "relations": [], "chapters": [], "examples": [],
        }, ensure_ascii=False), encoding="utf-8")
        return syn

    def test_batch_parse_failure_nonzero(self):
        with tempfile.TemporaryDirectory() as td:
            r = subprocess.run([sys.executable, str(SCRIPTS / "batch_parse.py"),
                                "--input", str(Path(td) / "missing.pptx"),
                                "--out", str(Path(td) / "out")], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)

    def test_vault_of_rejects_escape(self):
        import course as course_mod
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            kb = ws / "kb"
            (kb / "课程知识库").mkdir(parents=True)
            reg = {"knowledge_base": "kb/课程知识库"}
            with self.assertRaises(ValueError):
                course_mod.vault_of(ws, reg, {"vault_dir": "../../escape"})


    def test_doctor_reports_uninitialized_workspace_reminder(self):
        with tempfile.TemporaryDirectory() as td:
            r = subprocess.run([sys.executable, str(SCRIPTS / "course.py"),
                                "--workspace", td, "doctor", "--json"],
                               capture_output=True, text=True)
            data = json.loads(r.stdout)
            self.assertFalse(data["workspace"]["initialized"])
            self.assertTrue(any("not initialized" in h for h in data["hints"]))

    def test_init_nonempty_workspace_warning_and_force_backup(self):
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "keep.txt").write_text("keep\n", encoding="utf-8")
            src = ws / "src"
            src.mkdir()
            (src / "a.pptx").write_bytes(b"placeholder")
            cmd = [sys.executable, str(SCRIPTS / "course.py"), "--workspace", str(ws),
                   "init", "--id", "demo", "--name", "示例课程", "--source", str(src), "--json"]
            r = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
            data = json.loads(r.stdout)
            self.assertTrue(any("non-empty" in w for w in data["warnings"]))
            self.assertTrue((ws / "keep.txt").exists())
            self.assertTrue((ws / "registry.yaml").exists())
            r2 = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(r2.returncode, 0)
            r3 = subprocess.run(cmd + ["--force"], capture_output=True, text=True)
            self.assertEqual(r3.returncode, 0, r3.stderr + r3.stdout)
            data3 = json.loads(r3.stdout)
            self.assertTrue(data3["backups"])
            self.assertTrue(all(Path(b).exists() for b in data3["backups"]))

    def test_init_requires_empty_source_opt_in(self):
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            missing_src = ws / "missing-source"
            base = [sys.executable, str(SCRIPTS / "course.py"), "--workspace", str(ws),
                    "init", "--id", "demo", "--name", "示例课程", "--source", str(missing_src), "--json"]
            r = subprocess.run(base, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            data = json.loads(r.stdout)
            self.assertFalse(data["ok"])
            self.assertIn("allow-empty-source", data["error"])
            self.assertFalse((ws / "registry.yaml").exists())
            r2 = subprocess.run(base + ["--allow-empty-source"], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stderr + r2.stdout)
            data2 = json.loads(r2.stdout)
            self.assertTrue(data2["ok"])
            self.assertTrue(any("allow-empty-source" in w for w in data2["warnings"]))
            self.assertTrue((ws / "registry.yaml").exists())

    def test_config_validation_rejects_unsafe_paths(self):
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "registry.yaml").write_text(
                "version: 1\nknowledge_base: ../outside\ncourses: []\n", encoding="utf-8")
            r = subprocess.run([sys.executable, str(SCRIPTS / "course.py"),
                                "--workspace", str(ws), "index", "--json"],
                               capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            data = json.loads(r.stdout)
            self.assertFalse(data["ok"])
            self.assertIn("knowledge_base", data["error"])
            import course as course_mod
            with self.assertRaises(course_mod.ConfigError):
                course_mod.ensure_slug_map(ws, {"id": "demo", "slug_map": "../evil.json"}, [], write=False)

    def test_build_force_writes_backup(self):
        with tempfile.TemporaryDirectory() as td_s:
            td = Path(td_s)
            syn = self._minimal_synthesis(td)
            vault = td / "vault"
            cmd = [sys.executable, str(SCRIPTS / "build_obsidian.py"),
                   "--synthesis", str(syn), "--extractions", str(td / "ext"),
                   "--vault", str(vault), "--publish"]
            r = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            note = vault / "02_知识点/概念A.md"
            original = note.read_text(encoding="utf-8")
            note.write_text(original + "\nmanual drift\n", encoding="utf-8")
            report = td / "report.json"
            r2 = subprocess.run(cmd + ["--force", "--report", str(report)],
                                capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stderr)
            data = json.loads(report.read_text(encoding="utf-8"))
            self.assertTrue(data["force_used"])
            self.assertIn("02_知识点/概念A.md", data["force_backups"])
            self.assertTrue((vault / "99_待审核/backups/force/02_知识点/概念A.md").exists())

    def test_sync_vault_apply_creates_backup(self):
        with tempfile.TemporaryDirectory() as td_s:
            ws = Path(td_s)
            kb = ws / "kb" / "课程知识库"
            course_dir = kb / "演示"
            (course_dir / "02_知识点").mkdir(parents=True)
            (course_dir / "02_知识点" / "A.md").write_text("# A\n\n[[A]]\n", encoding="utf-8")
            target = ws / "target"
            (target / "演示" / "02_知识点").mkdir(parents=True)
            (target / "演示" / "02_知识点" / "A.md").write_text("old\n", encoding="utf-8")
            (ws / "courses" / "demo").mkdir(parents=True)
            (ws / "courses" / "demo" / "course.yaml").write_text(
                "id: demo\nname: 演示\nsource_dir: .\nwork_dir: courses/demo/work\nvault_dir: 课程知识库/演示\n",
                encoding="utf-8")
            (ws / "registry.yaml").write_text(
                "version: 1\nknowledge_base: kb/课程知识库\nvault_target: target\ncourses:\n- id: demo\n  name: 演示\n",
                encoding="utf-8")
            cmd = [sys.executable, str(SCRIPTS / "course.py"), "--workspace", str(ws),
                   "sync-vault", "--course", "demo", "--apply", "--json"]
            r = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
            data = json.loads(r.stdout)
            self.assertTrue(data["applied"])
            self.assertTrue(data["backup"] and Path(data["backup"]).exists())
            self.assertIn("[[A]]", (target / "演示" / "02_知识点" / "A.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
