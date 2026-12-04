#!/usr/bin/env python3
"""单源构建：`assets/` 是唯一手写源，`custom/` 下的四个 skill 是生成物。

用法:
  python scripts/build.py build
  python scripts/build.py check
  python scripts/build.py install <skills_root>

映射:
  assets/opencode-mind.md       -> custom/opencode-mind/SKILL.md
  assets/shell-execution.md     -> custom/shell-execution/SKILL.md
  assets/engineering-method.md  -> custom/engineering-method/SKILL.md
  assets/code-review.md         -> custom/code-review/SKILL.md

不要手改 `custom/` 下的这四个 SKILL.md；改完 assets 后跑 build。
`check` 用于 CI，任何漂移、死字段、超预算、残留副本都会让它非零退出。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
CUSTOM = ROOT / "custom"

GENERATED = {
    ASSETS / "opencode-mind.md": CUSTOM / "opencode-mind" / "SKILL.md",
    ASSETS / "shell-execution.md": CUSTOM / "shell-execution" / "SKILL.md",
    ASSETS / "engineering-method.md": CUSTOM / "engineering-method" / "SKILL.md",
    ASSETS / "code-review.md": CUSTOM / "code-review" / "SKILL.md",
}

PERSONA_RULES = ASSETS / "persona-rules-compact.md"
PERSONA_BYTE_LIMIT = 862
ALLOWED_ZIPS = {ROOT / "bin" / "opencode-tools-mcp.exe.zip"}


def _read(path: Path) -> bytes:
    if not path.exists():
        sys.exit(f"[ERR] 缺少文件: {path}")
    return path.read_bytes()


def _frontmatter_keys(text: str) -> list[str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return []
    keys: list[str] = []
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" in line and not line.lstrip().startswith("#"):
            keys.append(line.split(":", 1)[0].strip())
    return keys


def build(write: bool) -> list[Path]:
    changed: list[Path] = []
    for src, dst in GENERATED.items():
        data = _read(src)
        if not dst.exists() or dst.read_bytes() != data:
            changed.append(dst)
            if write:
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(data)
    return changed


def check() -> list[str]:
    errors: list[str] = []

    for dst in build(write=False):
        errors.append(
            f"生成物漂移: {dst.relative_to(ROOT)}（跑 python scripts/build.py build）"
        )

    for src in GENERATED:
        keys = _frontmatter_keys(_read(src).decode("utf-8"))
        extra = [k for k in keys if k not in {"name", "description"}]
        if extra:
            errors.append(f"{src.relative_to(ROOT)}: frontmatter 含无效键 {extra}")

    size = len(_read(PERSONA_RULES))
    if size > PERSONA_BYTE_LIMIT:
        errors.append(
            f"{PERSONA_RULES.relative_to(ROOT)}: {size} 字节，超过 {PERSONA_BYTE_LIMIT} 上限"
        )

    if (CUSTOM / "marvis-persona-inject").exists():
        errors.append(
            "custom/marvis-persona-inject 仍在：根目录已是技能包本体，不应再有快照"
        )

    for p in CUSTOM.rglob("persona-backup-*.json"):
        errors.append(f"个人备份不应入库: {p.relative_to(ROOT)}")

    allowed = {z.resolve() for z in ALLOWED_ZIPS}
    for p in list((ROOT / "bin").glob("*.zip")) + list(CUSTOM.rglob("*.zip")):
        if p.resolve() not in allowed:
            errors.append(f"重复/多余的 zip: {p.relative_to(ROOT)}")

    return errors


def install(skills_root: Path) -> list[Path]:
    """只部署运行所需的最小集合：不带 bin/、source/、backups/。"""
    target = skills_root / "marvis-persona-inject"
    written: list[Path] = []

    def copy(src: Path, dst: Path) -> None:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(_read(src))
        written.append(dst)

    copy(ROOT / "SKILL.md", target / "SKILL.md")
    for name in (
        "persona-rules-compact.md",
        "opencode-mind.md",
        "shell-execution.md",
        "engineering-method.md",
        "code-review.md",
    ):
        copy(ASSETS / name, target / "assets" / name)
    copy(ROOT / "scripts" / "inject_persona.py", target / "scripts" / "inject_persona.py")

    for src, dst in GENERATED.items():
        copy(src, skills_root / dst.parent.name / "SKILL.md")

    return written


def main() -> None:
    ap = argparse.ArgumentParser(description="marvis-persona-inject 单源构建")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("build", help="从 assets 生成 custom 下的四个 skill")
    sub.add_parser("check", help="校验生成物、frontmatter、字节预算与残留")

    ip = sub.add_parser("install", help="把精简技能包部署到 Marvis skills 目录")
    ip.add_argument("skills_root", help=r"目标 skills 目录，例如 ...\skills\custom")

    args = ap.parse_args()

    if args.cmd == "build":
        changed = build(write=True)
        if changed:
            for p in changed:
                print(f"[OK] 写入 {p.relative_to(ROOT)}")
        else:
            print("[OK] 无变化")
        return

    if args.cmd == "check":
        errors = check()
        if errors:
            for e in errors:
                print(f"[FAIL] {e}")
            sys.exit(1)
        print("[OK] 单源、frontmatter、字节预算与残留检查全部通过")
        return

    if args.cmd == "install":
        root = Path(args.skills_root).expanduser()
        if not root.exists():
            sys.exit(f"[ERR] 目标目录不存在: {root}")
        written = install(root)
        for p in written:
            print(f"[OK] {p}")
        print(f"[OK] 共 {len(written)} 个文件；接着调 refresh_skill_market")
        return


if __name__ == "__main__":
    main()
