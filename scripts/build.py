#!/usr/bin/env python3
"""单源构建：`custom/` 整体是生成物（四个本技能 skill + vendor 第三方 skill）。

用法:
  python scripts/build.py build
  python scripts/build.py check
  python scripts/build.py manifest
  python scripts/build.py install <skills_root>

映射:
  assets/*.md                   -> custom/<skill>/SKILL.md   （本技能产出）
  vendor/skills/<name>/**       -> custom/<name>/**          （第三方 vendored）

不要手改 `custom/` 下的任何文件；改完 assets / vendor 后跑 build。
`check` 用于 CI，任何漂移、死字段、超预算、残留副本都会让它非零退出。
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
CUSTOM = ROOT / "custom"
VENDOR = ROOT / "vendor" / "skills"

GENERATED = {
    ASSETS / "opencode-mind.md": CUSTOM / "opencode-mind" / "SKILL.md",
    ASSETS / "shell-execution.md": CUSTOM / "shell-execution" / "SKILL.md",
    ASSETS / "engineering-method.md": CUSTOM / "engineering-method" / "SKILL.md",
    ASSETS / "code-review.md": CUSTOM / "code-review" / "SKILL.md",
}

PERSONA_RULES = ASSETS / "persona-rules-compact.md"
PERSONA_BYTE_LIMIT = 862
VERSION_FILE = ROOT / "VERSION"
BIN_ZIP = ROOT / "bin" / "opencode-tools-mcp.exe.zip"
SHA256SUMS = ROOT / "bin" / "SHA256SUMS"
ALLOWED_ZIPS = {BIN_ZIP}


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


def _iter_files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file())


def _tree_diff(src: Path, dst: Path) -> list[str]:
    """列出 dst 相对 src 的缺失、内容不一致与多余文件。"""
    if not dst.exists():
        return ["missing directory"]
    src_files = {p.relative_to(src): p for p in _iter_files(src)}
    dst_files = {p.relative_to(dst): p for p in _iter_files(dst)}
    diffs: list[str] = []
    for rel, sp in src_files.items():
        dp = dst_files.get(rel)
        if dp is None:
            diffs.append(f"missing {rel}")
        elif sp.read_bytes() != dp.read_bytes():
            diffs.append(f"differs {rel}")
    for rel in sorted(dst_files.keys() - src_files.keys()):
        diffs.append(f"extra {rel}")
    return diffs


def _sync_tree(src: Path, dst: Path) -> list[Path]:
    """把 src 目录镜像到 dst，并删除 dst 中多余的条目。"""
    written: list[Path] = []
    for sp in _iter_files(src):
        rel = sp.relative_to(src)
        dp = dst / rel
        data = sp.read_bytes()
        if not dp.exists() or dp.read_bytes() != data:
            dp.parent.mkdir(parents=True, exist_ok=True)
            dp.write_bytes(data)
        written.append(dp)
    for dp in _iter_files(dst):
        if not (src / dp.relative_to(dst)).exists():
            dp.unlink()
    for d in sorted(
        (p for p in dst.rglob("*") if p.is_dir()),
        key=lambda p: len(p.parts),
        reverse=True,
    ):
        if not any(d.iterdir()):
            d.rmdir()
    return written


def vendor_dirs() -> list[Path]:
    if not VENDOR.exists():
        return []
    return sorted(p for p in VENDOR.iterdir() if p.is_dir())


def build(write: bool) -> list[Path]:
    changed: list[Path] = []
    for src, dst in GENERATED.items():
        data = _read(src)
        if not dst.exists() or dst.read_bytes() != data:
            changed.append(dst)
            if write:
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(data)
    for src_dir in vendor_dirs():
        dst_dir = CUSTOM / src_dir.name
        if _tree_diff(src_dir, dst_dir):
            changed.append(dst_dir)
            if write:
                _sync_tree(src_dir, dst_dir)
    return changed


def check() -> list[str]:
    errors: list[str] = []

    for dst in build(write=False):
        errors.append(
            f"生成物漂移: {dst.relative_to(ROOT)}（跑 python scripts/build.py build）"
        )

    for src in list(GENERATED) + [ROOT / "SKILL.md"]:
        keys = set(_frontmatter_keys(_read(src).decode("utf-8")))
        extra = sorted(keys - {"name", "description"})
        missing = sorted({"name", "description"} - keys)
        if extra:
            errors.append(f"{src.relative_to(ROOT)}: frontmatter 含无效键 {extra}")
        if missing:
            errors.append(f"{src.relative_to(ROOT)}: frontmatter 缺少 {missing}")

    # 预算按实际注入块算（版本标记 + 正文），与 inject_persona.py 的拒绝条件一致
    size = len(_persona_block())
    if size > PERSONA_BYTE_LIMIT:
        errors.append(
            f"{PERSONA_RULES.relative_to(ROOT)}: 注入块 {size} 字节，超过 {PERSONA_BYTE_LIMIT} 上限"
        )

    # 分发二进制必须与清单一致，避免替换 zip 后忘记更新
    if BIN_ZIP.exists():
        if not SHA256SUMS.exists():
            errors.append("bin/SHA256SUMS 缺失（跑 python scripts/build.py manifest）")
        else:
            expected = SHA256SUMS.read_text(encoding="utf-8").split()[0].lower()
            actual = _sha256(BIN_ZIP)
            if expected != actual:
                errors.append("bin/SHA256SUMS 与 bin/opencode-tools-mcp.exe.zip 不一致")

    managed = {dst.parent.name for dst in GENERATED.values()} | {
        p.name for p in vendor_dirs()
    }
    if CUSTOM.exists():
        for d in sorted(CUSTOM.iterdir()):
            if d.is_dir() and d.name not in managed:
                errors.append(f"custom/{d.name} 不在生成清单里（未知目录）")

    for p in CUSTOM.rglob("persona-backup-*.json"):
        errors.append(f"个人备份不应入库: {p.relative_to(ROOT)}")

    allowed = {z.resolve() for z in ALLOWED_ZIPS}
    for p in list((ROOT / "bin").glob("*.zip")) + list(CUSTOM.rglob("*.zip")):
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

    for src_dir in vendor_dirs():
        dst_dir = skills_root / src_dir.name
        for diff in _tree_diff(src_dir, dst_dir):
            if diff.startswith("extra "):
                print(f"[WARN] 删除目标目录中的多余文件: {dst_dir / diff[6:]}")
        written.extend(_sync_tree(src_dir, dst_dir))

    return written


def main() -> None:
    ap = argparse.ArgumentParser(description="marvis-persona-inject 单源构建")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("build", help="从 assets 生成 custom 下的四个 skill")
    sub.add_parser("check", help="校验生成物、frontmatter、字节预算与残留")
    sub.add_parser("manifest", help="生成 bin/SHA256SUMS")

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

    if args.cmd == "manifest":
        out = manifest()
        print(f"[OK] 写入 {out.relative_to(ROOT)}")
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
