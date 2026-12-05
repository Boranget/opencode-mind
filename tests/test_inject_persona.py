#!/usr/bin/env python3
"""inject_persona.py 的回归测试（标准库 unittest + 临时 SQLite）。"""

import argparse
import contextlib
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "marvis-persona-inject" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import inject_persona as ip  # noqa: E402


SCHEMA = """
CREATE TABLE user_personas (
    id INTEGER PRIMARY KEY,
    nickname TEXT,
    style TEXT,
    introduction TEXT,
    description TEXT,
    persona_keyword TEXT,
    scenario TEXT,
    hobby TEXT,
    raw_prompt TEXT,
    cloud_last_modified INTEGER,
    created_at TEXT,
    updated_at TEXT
)
"""


class InjectPersonaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db = str(self.root / "data.db")
        conn = sqlite3.connect(self.db)
        conn.executescript(SCHEMA)
        conn.execute(
            "INSERT INTO user_personas "
            "(id, nickname, style, introduction, description, cloud_last_modified) "
            "VALUES (1, '阿卢', '简洁', '简介', '原始人设', 0)"
        )
        conn.commit()
        conn.close()
        self.rules_path = self.root / "rules.md"
        self.rules_path.write_text("规则一\n规则二\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    # ---------- helpers ----------

    def desc(self):
        conn = sqlite3.connect(self.db)
        try:
            row = conn.execute("SELECT description FROM user_personas WHERE id=1").fetchone()
        finally:
            conn.close()
        return row[0]

    def apply_args(self, **over):
        base = dict(
            db=self.db,
            rules=str(self.rules_path),
            nickname=None,
            style=None,
            no_backup=True,
            dry_run=False,
            force=False,
        )
        base.update(over)
        return argparse.Namespace(**base)

    def restore_args(self, path, **over):
        base = dict(backup_json=str(path), db=self.db, force=False)
        base.update(over)
        return argparse.Namespace(**base)

    # ---------- compose ----------

    def test_compose_wraps_new_block(self):
        out = ip.compose("原始人设", "规则一")
        self.assertIn(ip.BEGIN, out)
        self.assertIn(ip.END, out)
        self.assertIn("规则一", out)
        self.assertTrue(out.startswith("原始人设"))

    def test_compose_adds_version_marker(self):
        out = ip.compose("原始人设", "规则一")
        self.assertIn(ip.VERSION_MARKER, out)

    def test_rules_version_matches_version_file(self):
        version = (SCRIPTS.parent / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(ip.RULES_VERSION, version)

    def test_compose_is_idempotent(self):
        once = ip.compose("原始人设", "规则一")
        twice = ip.compose(once, "规则一")
        self.assertEqual(once, twice)
        self.assertEqual(twice.count(ip.BEGIN), 1)

    def test_compose_replaces_existing_block(self):
        once = ip.compose("原始人设", "旧规则")
        twice = ip.compose(once, "新规则")
        self.assertIn("新规则", twice)
        self.assertNotIn("旧规则", twice)
        self.assertEqual(twice.count(ip.BEGIN), 1)

    def test_compose_strips_legacy_with_tail(self):
        legacy = "开头\n\n⚙️ 编程任务硬规则\n旧规则\n✏️ 人设调整\n尾部"
        out = ip.compose(legacy, "新规则")
        self.assertNotIn(ip.LEGACY_HEAD, out)
        self.assertIn(ip.LEGACY_TAIL, out)
        self.assertIn("新规则", out)
        self.assertIn("尾部", out)

    def test_compose_keeps_legacy_without_tail(self):
        legacy = "开头\n\n⚙️ 编程任务硬规则\n旧规则"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            out = ip.compose(legacy, "新规则")
        self.assertIn("旧规则", out)
        self.assertIn("[WARN]", buf.getvalue())
        self.assertEqual(out.count(ip.BEGIN), 1)

    def test_compose_rejects_half_marker(self):
        with self.assertRaises(ValueError):
            ip.compose("开头\n" + ip.BEGIN + "\n规则", "新规则")

    def test_compose_rejects_duplicate_marker(self):
        bad = ip.BEGIN + "\n规则\n" + ip.END + "\n" + ip.BEGIN + "\n" + ip.END
        with self.assertRaises(ValueError):
            ip.compose(bad, "新规则")

    # ---------- apply ----------

    def test_apply_is_idempotent(self):
        ip.cmd_apply(self.apply_args())
        first = self.desc()
        ip.cmd_apply(self.apply_args())
        self.assertEqual(first, self.desc())
        self.assertEqual(self.desc().count(ip.BEGIN), 1)

    def test_apply_dry_run_does_not_write(self):
        before = self.desc()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ip.cmd_apply(self.apply_args(dry_run=True))
        self.assertEqual(before, self.desc())
        self.assertIn("[DRY-RUN]", buf.getvalue())

    def test_apply_rejects_oversize(self):
        self.rules_path.write_text("规" * 300, encoding="utf-8")  # 900 字节
        with self.assertRaises(SystemExit):
            ip.cmd_apply(self.apply_args())

    def test_apply_force_allows_oversize(self):
        self.rules_path.write_text("规" * 300, encoding="utf-8")
        ip.cmd_apply(self.apply_args(force=True))
        self.assertIn("规", self.desc())

    # ---------- backup ----------

    def test_write_backup_creates_timestamped_file(self):
        out = self.root / "backups"
        fp = ip.write_backup(self.db, {"description": "原始人设"}, str(out))
        name = Path(fp).name
        self.assertRegex(name, r"^persona-backup-\d{8}-\d{6}\d{3}\.json$")
        payload = json.loads(Path(fp).read_text(encoding="utf-8"))
        self.assertEqual(payload["description"], "原始人设")
        self.assertTrue(payload["_source_db"].endswith("data.db"))

    # ---------- restore ----------

    def test_restore_valid(self):
        backup = self.root / "b.json"
        backup.write_text(
            json.dumps({"description": "还原后", "nickname": "新名"}, ensure_ascii=False),
            encoding="utf-8",
        )
        ip.cmd_restore(self.restore_args(backup))
        self.assertEqual(self.desc(), "还原后")

    def test_restore_rejects_missing_description(self):
        backup = self.root / "b.json"
        backup.write_text(json.dumps({"nickname": "新名"}), encoding="utf-8")
        with self.assertRaises(SystemExit):
            ip.cmd_restore(self.restore_args(backup))

    def test_restore_rejects_cross_db_without_force(self):
        backup = self.root / "b.json"
        backup.write_text(
            json.dumps(
                {"description": "x", "_source_db": str(self.root / "other.db")},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        with self.assertRaises(SystemExit):
            ip.cmd_restore(self.restore_args(backup))
        ip.cmd_restore(self.restore_args(backup, force=True))
        self.assertEqual(self.desc(), "x")

    # ---------- verify ----------

    def test_verify_reports_bytes_and_budget(self):
        ip.cmd_apply(self.apply_args())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ip.cmd_verify(argparse.Namespace(db=self.db, skills_root=None))
        out = buf.getvalue()
        self.assertIn("字节", out)
        self.assertIn(str(ip.PERSONA_BYTE_LIMIT), out)

    def test_verify_reports_version(self):
        ip.cmd_apply(self.apply_args())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ip.cmd_verify(argparse.Namespace(db=self.db, skills_root=None))
        self.assertIn(ip.RULES_VERSION, buf.getvalue())

    def test_verify_skills_checks_frontmatter(self):
        skills = self.root / "skills"
        for name in ("opencode-mind", "shell-execution", "engineering-method", "code-review"):
            d = skills / name
            d.mkdir(parents=True)
            (d / "SKILL.md").write_text(
                f"---\nname: {name}\ndescription: test\n---\n\n# {name}\n",
                encoding="utf-8",
            )
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ip.cmd_verify(argparse.Namespace(db=self.db, skills_root=str(skills)))
        self.assertIn("[OK]", buf.getvalue())

        (skills / "opencode-mind" / "SKILL.md").write_text("drift", encoding="utf-8")
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stdout(io.StringIO()):
                ip.cmd_verify(argparse.Namespace(db=self.db, skills_root=str(skills)))


if __name__ == "__main__":
    unittest.main()
