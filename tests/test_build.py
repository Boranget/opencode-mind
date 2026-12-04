#!/usr/bin/env python3
"""build.py 的单源一致性测试。"""

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import build  # noqa: E402


class BuildTest(unittest.TestCase):
    def test_check_passes(self):
        self.assertEqual(build.check(), [])

    def test_generated_skills_have_only_name_and_description(self):
        for src in build.GENERATED:
            keys = build._frontmatter_keys(src.read_text(encoding="utf-8"))
            self.assertEqual(set(keys), {"name", "description"}, src.name)

    def test_persona_within_budget(self):
        # 预算按实际注入块算（版本标记 + 正文），不是裸文件
        self.assertLessEqual(len(build._persona_block()), build.PERSONA_BYTE_LIMIT)

    def test_version_file_is_semver(self):
        self.assertRegex(build._version(), r"^\d+\.\d+\.\d+$")

    def test_persona_block_uses_inject_marker(self):
        import inject_persona as ip

        self.assertTrue(build._persona_block().startswith(ip.VERSION_MARKER.encode()))

    def test_bin_checksum_matches_manifest(self):
        if not build.BIN_ZIP.exists():
            self.skipTest("binary zip not present")
        expected = build.SHA256SUMS.read_text(encoding="utf-8").split()[0].lower()
        self.assertEqual(expected, build._sha256(build.BIN_ZIP))

    def test_vendor_skills_are_mirrored(self):
        self.assertTrue(build.VENDOR.exists())
        for src_dir in build.vendor_dirs():
            self.assertEqual(
                build._tree_diff(src_dir, build.CUSTOM / src_dir.name), [], src_dir.name
            )


if __name__ == "__main__":
    unittest.main()
