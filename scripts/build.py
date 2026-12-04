#!/usr/bin/env python3
"""skill 仓库校验：`skills/` 是唯一 skill 树，每个 skill 一个目录。

用法:
  python scripts/build.py check
  python scripts/build.py manifest

目录约定:
  skills/<name>/SKILL.md   每个 skill 的唯一源，Marvis 直接读取
  skills/marvis-persona-inject/   injector 技能包（SKILL.md + assets + scripts + bin + source）

`check` 用于 CI：skill 目录结构、frontmatter、人设字节预算、
二进制校验和与残留副本，任何一项不合格都非零退出。
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"
INJECTOR = SKILLS / "marvis-persona-inject"
PERSONA_RULES = INJECTOR / "assets" / "persona-rules-compact.md"
PERSONA_BYTE_LIMIT = 862
VERSION_FILE = INJECTOR / "VERSION"
BIN_ZIP = INJECTOR / "bin" / "opencode-tools-mcp.exe.zip"
SHA256SUMS = INJECTOR / "bin" / "SHA256SUMS"
ALLOWED_ZIPS = {BIN_ZIP}

OWN_SKILLS = (
    "marvis-persona-inject",
    "opencode-mind",
    "shell-execution",
    "engineering-method",
    "code-review",
)


def _read(path: Path) -> bytes:
    if not path.exists():
        sys.exit(f"[ERR] 缺少文件: {path}")
    return path.read_bytes()


def _frontmatter(text: str) -> dict[str, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    data: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" in line and not line.lstrip().startswith("#"):
            key, value = line.split(":", 1)
            data[key.strip()] = value.strip()
    return data


def _version() -> str:
    if not VERSION_FILE.exists():
        sys.exit(f"[ERR] 缺少版本文件: {VERSION_FILE}")
    version = VERSION_FILE.read_text(encoding="utf-8").strip()
    if not version:
        sys.exit(f"[ERR] 版本文件为空: {VERSION_FILE}")
    return version


def _persona_block() -> bytes:
    """实际注入的规则块：版本标记 + 正文，与 inject_persona.py 保持一致。"""
    marker = f"<!-- rules:v{_version()} -->"
    rules = _read(PERSONA_RULES).decode("utf-8").strip()
    return f"{marker}\n{rules}".encode("utf-8")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def skill_dirs() -> list[Path]:
    if not SKILLS.exists():
        return []
    return sorted(p for p in SKILLS.iterdir() if p.is_dir())


def _is_runtime_backup(path: Path) -> bool:
    """backups/ 是 gitignore 的运行时数据，不参与仓库残留检查。"""
    return "backups" in path.relative_to(ROOT).parts


def _check_skill(skill_dir: Path) -> list[str]:
    errors: list[str] = []
    rel = f"skills/{skill_dir.name}"
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.exists():
        return [f"{rel}: 缺少 SKILL.md"]

    meta = _frontmatter(skill_md.read_text(encoding="utf-8"))
    extra = sorted(set(meta) - {"name", "description"})
    missing = sorted({"name", "description"} - set(meta))
    if extra:
        errors.append(f"{rel}/SKILL.md: frontmatter 含无效键 {extra}")
    if missing:
        errors.append(f"{rel}/SKILL.md: frontmatter 缺少 {missing}")
    if meta.get("name") and meta["name"] != skill_dir.name:
        errors.append(
            f"{rel}/SKILL.md: name={meta['name']!r} 与目录名 {skill_dir.name!r} 不一致"
        )
    if not meta.get("description"):
        errors.append(f"{rel}/SKILL.md: description 为空")
    return errors


def check() -> list[str]:
    errors: list[str] = []

    if not SKILLS.exists():
        return [f"缺少 skills 目录: {SKILLS.relative_to(ROOT)}"]

    for entry in sorted(SKILLS.iterdir()):
        if not entry.is_dir():
            errors.append(f"skills/{entry.name}: skills/ 下只允许 skill 目录")

    dirs = skill_dirs()
    if not dirs:
        errors.append("skills/ 下没有任何 skill")

    for skill_dir in dirs:
        errors.extend(_check_skill(skill_dir))

    missing_own = [name for name in OWN_SKILLS if not (SKILLS / name / "SKILL.md").exists()]
    if missing_own:
        errors.append(f"缺少本技能 skill: {missing_own}")

    # 预算按实际注入块算（版本标记 + 正文），与 inject_persona.py 的拒绝条件一致
    size = len(_persona_block())
    if size > PERSONA_BYTE_LIMIT:
        errors.append(
            f"{PERSONA_RULES.relative_to(ROOT)}: 注入块 {size} 字节，超过 {PERSONA_BYTE_LIMIT} 上限"
        )

    # 分发二进制必须与清单一致，避免替换 zip 后忘记更新
    if BIN_ZIP.exists():
        if not SHA256SUMS.exists():
            errors.append(
                f"{SHA256SUMS.relative_to(ROOT)} 缺失（跑 python scripts/build.py manifest）"
            )
        else:
            expected = SHA256SUMS.read_text(encoding="utf-8").split()[0].lower()
            actual = _sha256(BIN_ZIP)
            if expected != actual:
                errors.append(
                    f"{SHA256SUMS.relative_to(ROOT)} 与 {BIN_ZIP.relative_to(ROOT)} 不一致"
                )

    for p in SKILLS.rglob("persona-backup-*.json"):
        if not _is_runtime_backup(p):
            errors.append(f"个人备份不应入库: {p.relative_to(ROOT)}")

    allowed = {z.resolve() for z in ALLOWED_ZIPS}
    for p in SKILLS.rglob("*.zip"):
        if _is_runtime_backup(p):
            continue
        if p.resolve() not in allowed:
            errors.append(f"重复/多余的 zip: {p.relative_to(ROOT)}")

    return errors


def manifest() -> Path:
    """写入 bin/SHA256SUMS（sha256sum 格式），供分发时校验二进制。"""
    if not BIN_ZIP.exists():
        sys.exit(f"[ERR] 缺少 {BIN_ZIP.relative_to(ROOT)}")
    line = f"{_sha256(BIN_ZIP)}  {BIN_ZIP.name}\n"
    SHA256SUMS.write_text(line, encoding="utf-8", newline="\n")
    return SHA256SUMS


def main() -> None:
    ap = argparse.ArgumentParser(description="skill 仓库校验")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("check", help="校验 skill 树、frontmatter、字节预算与残留")
    sub.add_parser("manifest", help="生成 bin/SHA256SUMS")

    args = ap.parse_args()

    if args.cmd == "check":
        errors = check()
        if errors:
            for e in errors:
                print(f"[FAIL] {e}")
            sys.exit(1)
        print(f"[OK] {len(skill_dirs())} 个 skill；frontmatter、字节预算与残留检查全部通过")
        return

    if args.cmd == "manifest":
        out = manifest()
        print(f"[OK] 写入 {out.relative_to(ROOT)}")
        return


if __name__ == "__main__":
    main()
