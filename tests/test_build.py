#!/usr/bin/env python3
"""skill 仓库结构与单源一致性测试。"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
INJECTOR_SCRIPTS = ROOT / "skills" / "marvis-persona-inject" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(INJECTOR_SCRIPTS))

import build  # noqa: E402
import inject_persona as ip  # noqa: E402


class BuildTest(unittest.TestCase):
    def test_check_passes(self):
        self.assertEqual(build.check(), [])

    def test_own_skills_present(self):
        for name in build.OWN_SKILLS:
            self.assertTrue((build.SKILLS / name / "SKILL.md").exists(), name)

    def test_every_skill_has_valid_frontmatter(self):
        for skill_dir in build.skill_dirs():
            meta = build._frontmatter(
                (skill_dir / "SKILL.md").read_text(encoding="utf-8")
            )
            self.assertEqual(set(meta), {"name", "description"}, skill_dir.name)
            self.assertEqual(meta["name"], skill_dir.name)
            self.assertTrue(meta["description"])

    def test_missing_skill_md_is_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = Path(tmp) / "broken"
            skill_dir.mkdir()
            self.assertTrue(any("缺少 SKILL.md" in e for e in build._check_skill(skill_dir)))

    def test_name_mismatch_is_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = Path(tmp) / "broken"
            skill_dir.mkdir()
            (skill_dir / "SKILL.md").write_text(
                "---\nname: other\ndescription: x\n---\n", encoding="utf-8"
            )
            self.assertTrue(
                any("不一致" in e for e in build._check_skill(skill_dir))
            )

    def test_persona_within_budget(self):
        # 预算按实际注入块算（版本标记 + 正文），不是裸文件
        self.assertLessEqual(len(build._persona_block()), build.PERSONA_BYTE_LIMIT)

    def test_version_file_is_semver(self):
        self.assertRegex(build._version(), r"^\d+\.\d+\.\d+$")

    def test_persona_block_uses_inject_marker(self):
        self.assertTrue(build._persona_block().startswith(ip.VERSION_MARKER.encode()))

    def test_bin_checksum_matches_manifest(self):
        if not build.BIN_ZIP.exists():
            self.skipTest("binary zip not present")
        expected = build.SHA256SUMS.read_text(encoding="utf-8").split()[0].lower()
        self.assertEqual(expected, build._sha256(build.BIN_ZIP))


if __name__ == "__main__":
    unittest.main()
