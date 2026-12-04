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
        self.assertLessEqual(
            len(build.PERSONA_RULES.read_bytes()), build.PERSONA_BYTE_LIMIT
        )


if __name__ == "__main__":
    unittest.main()
