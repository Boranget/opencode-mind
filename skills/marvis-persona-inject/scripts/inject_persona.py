#!/usr/bin/env python3
"""把规则基线注入 Marvis 人设 description（跨机器复用）。

Marvis 会话起始会把 user_personas.description 全文注入 system prompt 的
user_persona 段，这是唯一能让自定义规则"进上下文"的用户侧通道。本脚本用
它承载 opencode-mind / shell-execution 这类行为基线。

用法:
  python inject_persona.py list
  python inject_persona.py verify   [--db PATH] [--skills-root DIR]
  python inject_persona.py backup   [--db PATH] [--out DIR]
  python inject_persona.py apply    [--db PATH] [--rules FILE]
                                    [--nickname N] [--style S] [--no-backup]
                                    [--dry-run] [--force]
  python inject_persona.py restore  BACKUP_JSON [--db PATH] [--force]

不传 --db 时自动扫描 %APPDATA%\\Tencent\\Marvis\\User\\*\\database\\data.db。
"""

import argparse
import glob
import json
import os
import re
import sqlite3
import sys
import time
from datetime import datetime

BEGIN = "<!-- marvis-persona-inject:begin -->"
END = "<!-- marvis-persona-inject:end -->"

# 与 skills/marvis-persona-inject/VERSION 保持一致；verify 会打印注入块版本
RULES_VERSION = "0.2.1"
VERSION_MARKER = f"<!-- rules:v{RULES_VERSION} -->"

# 实测 851 字节可完整注入，862 是接近上限的安全线
PERSONA_BYTE_LIMIT = 862

# 无标记时代手工插入的段首锚点，用于幂等清理
LEGACY_HEAD = "⚙️ 编程任务硬规则"
LEGACY_TAIL = "✏️ 人设调整"


# ---------- 定位与读写 ----------

def find_dbs():
    """扫描所有 Marvis 用户目录下的 data.db。"""
    roots = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        roots.append(appdata)
    local = os.environ.get("LOCALAPPDATA")
    if local:
        roots.append(local)
    hits = []
    for r in roots:
        hits.extend(glob.glob(os.path.join(r, "Tencent", "Marvis", "User", "*", "database", "data.db")))
    # 去重并按修改时间倒序
    seen, out = set(), []
    for p in hits:
        rp = os.path.abspath(p)
        if rp not in seen and os.path.exists(rp):
            seen.add(rp)
            out.append(rp)
    out.sort(key=lambda x: os.path.getmtime(x), reverse=True)
    return out


def pick_db(explicit):
    if explicit:
        if not os.path.exists(explicit):
            sys.exit(f"[ERR] data.db 不存在: {explicit}")
        return explicit
    dbs = find_dbs()
    if not dbs:
        sys.exit("[ERR] 未找到 data.db，请用 --db 指定")
    if len(dbs) > 1:
        print(f"[WARN] 找到 {len(dbs)} 个 data.db，使用最新的一个；其余请用 --db 逐个处理:")
        for d in dbs:
            print("   -", d)
    return dbs[0]


def connect(db):
    conn = sqlite3.connect(db, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def read_persona(db):
    conn = connect(db)
    try:
        row = conn.execute("SELECT * FROM user_personas WHERE id=1").fetchone()
    finally:
        conn.close()
    return dict(row) if row else None


def write_persona(db, fields):
    """fields: dict，仅更新给定列，并刷新同步水位。"""
    if not fields:
        return 0
    fields = dict(fields)
    fields["cloud_last_modified"] = int(time.time())
    fields["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S") + ".000000"
    cols = ", ".join(f"{k}=?" for k in fields)
    conn = connect(db)
    try:
        cur = conn.execute(f"UPDATE user_personas SET {cols} WHERE id=1", list(fields.values()))
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


# ---------- 规则块拼装 ----------

def strip_legacy(desc):
    """清理无标记的旧规则段，保证重复 apply 不叠加。

    找不到尾部锚点时只警告并跳过，绝不把锚点之后的内容整段删掉。
    """
    if LEGACY_HEAD not in desc:
        return desc
    i = desc.index(LEGACY_HEAD)
    j = desc.find(LEGACY_TAIL, i)
    if j < 0:
        print("[WARN] 发现旧规则段首但找不到尾部锚点，跳过清理，保留原文")
        return desc
    return (desc[:i].rstrip() + "\n\n" + desc[j:]).strip() + "\n"


def compose(desc, rules):
    """把规则块放进标记区；已存在则原地替换。

    标记区不完整或重复时直接报错，不做猜测性修复，避免重复追加。
    """
    desc = desc or ""
    has_begin, has_end = BEGIN in desc, END in desc
    if has_begin != has_end:
        raise ValueError("标记区不完整：BEGIN 与 END 必须同时存在，请先手工修复")
    if desc.count(BEGIN) > 1 or desc.count(END) > 1:
        raise ValueError("标记区重复：BEGIN/END 出现多次，请先手工修复")
    body = VERSION_MARKER + "\n" + rules.strip()
    if has_begin:
        pre = desc[: desc.index(BEGIN)]
        post = desc[desc.index(END) + len(END):]
        merged = pre.rstrip() + "\n\n" + BEGIN + "\n" + body + "\n" + END + post
        return merged.strip() + "\n"
    desc = strip_legacy(desc)
    # 插到人设调整段之前，保持展示结构
    if LEGACY_TAIL in desc:
        i = desc.index(LEGACY_TAIL)
        return (desc[:i].rstrip() + "\n\n" + BEGIN + "\n" + body + "\n" + END
                + "\n\n" + desc[i:]).strip() + "\n"
    return (desc.rstrip() + "\n\n" + BEGIN + "\n" + body + "\n" + END).strip() + "\n"


# ---------- 命令 ----------

def cmd_list(args):
    dbs = find_dbs()
    if not dbs:
        print("未找到任何 data.db")
        return
    for i, db in enumerate(dbs, 1):
        p = read_persona(db)
        print(f"[{i}] {db}")
        if not p:
            print("     (user_personas 无 id=1 行)")
            continue
        desc = p.get("description") or ""
        marked = "已注入" if BEGIN in desc else ("旧式未标记" if LEGACY_HEAD in desc else "未注入")
        print(f"     nickname={p.get('nickname')!r} style={p.get('style')!r}")
        print(f"     description={len(desc)} 字符 / {len(desc.encode('utf-8'))} 字节 | {marked} | updated_at={p.get('updated_at')}")


def _check_skills(skills_root):
    """检查四个 skill 是否落盘，且 SKILL.md 的 name/description 合法。"""
    root = os.path.abspath(skills_root)
    ok = True
    for name in ("opencode-mind", "shell-execution", "engineering-method", "code-review"):
        target = os.path.join(root, name, "SKILL.md")
        if not os.path.exists(target):
            print(f"[FAIL] 缺少 {target}")
            ok = False
            continue
        with open(target, encoding="utf-8") as f:
            head = f.read(2048)
        lines = head.splitlines()
        if not lines or lines[0].strip() != "---":
            print(f"[FAIL] {target} 缺少 frontmatter")
            ok = False
            continue
        meta = {}
        for line in lines[1:]:
            if line.strip() == "---":
                break
            if ":" in line and not line.lstrip().startswith("#"):
                key, value = line.split(":", 1)
                meta[key.strip()] = value.strip()
        if meta.get("name") != name or not meta.get("description"):
            print(f"[FAIL] {target} 的 name/description 不合法")
            ok = False
        else:
            print(f"[OK] {target}")
    return ok


def cmd_verify(args):
    db = pick_db(args.db)
    p = read_persona(db)
    if not p:
        sys.exit("[ERR] user_personas 无 id=1 行")
    desc = p.get("description") or ""
    print(f"DB: {db}")
    print(f"nickname        = {p.get('nickname')}")
    print(f"style           = {p.get('style')}")
    print(f"introduction    = {p.get('introduction')}")
    print(f"description     = {len(desc)} 字符 / {len(desc.encode('utf-8'))} 字节")
    print(f"标记区          = {'存在' if BEGIN in desc and END in desc else '缺失'}")
    if BEGIN in desc and END in desc:
        body = desc[desc.index(BEGIN) + len(BEGIN): desc.index(END)].strip()
        body_bytes = len(body.encode("utf-8"))
        remain = PERSONA_BYTE_LIMIT - body_bytes
        m = re.search(r"<!-- rules:v([^\s]+) -->", body)
        print(f"规则版本        = {m.group(1) if m else '缺失'}")
        print(f"规则块          = {len(body)} 字符 / {body_bytes} 字节（预算 {PERSONA_BYTE_LIMIT}，余 {remain}）")
        print(f"                首行: {body.splitlines()[0] if body else '(空)'}")
    print(f"cloud_last_modified = {p.get('cloud_last_modified')}  updated_at = {p.get('updated_at')}")
    if getattr(args, "skills_root", None):
        if not _check_skills(args.skills_root):
            sys.exit(1)


def write_backup(db, p, out_dir=None):
    """写 JSON 备份，并记录来源 DB 以便 restore 校验。"""
    out_dir = out_dir or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backups")
    os.makedirs(out_dir, exist_ok=True)
    # strftime 不支持 %f（毫秒），只有 datetime.strftime 支持
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S%f")[:-3]
    fp = os.path.join(out_dir, "persona-backup-" + stamp + ".json")
    payload = dict(p)
    payload["_source_db"] = os.path.abspath(db)
    with open(fp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return fp


def cmd_backup(args):
    db = pick_db(args.db)
    p = read_persona(db)
    if not p:
        sys.exit("[ERR] user_personas 无 id=1 行")
    fp = write_backup(db, p, args.out)
    print(f"[OK] 备份 {len(p.get('description') or '')} 字符 → {os.path.abspath(fp)}")


def cmd_apply(args):
    db = pick_db(args.db)
    rules_path = args.rules or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "assets", "persona-rules-compact.md")
    if not os.path.exists(rules_path):
        sys.exit(f"[ERR] 规则文件不存在: {rules_path}")
    with open(rules_path, encoding="utf-8") as f:
        rules = f.read()
    if not rules.strip():
        sys.exit("[ERR] 规则文件为空")

    body = VERSION_MARKER + "\n" + rules.strip()
    size = len(body.encode("utf-8"))
    if size > PERSONA_BYTE_LIMIT and not getattr(args, "force", False):
        sys.exit(f"[ERR] 规则块 {size} 字节，超过 {PERSONA_BYTE_LIMIT} 上限；确认要超限请加 --force")

    p = read_persona(db)
    if not p:
        sys.exit("[ERR] user_personas 无 id=1 行")

    old_desc = p.get("description") or ""
    try:
        new_desc = compose(old_desc, rules)
    except ValueError as e:
        sys.exit(f"[ERR] {e}")

    if getattr(args, "dry_run", False):
        print(f"[DRY-RUN] description {len(old_desc)} → {len(new_desc)} 字符，未写库")
        return

    if not args.no_backup:
        fp = write_backup(db, p)
        print(f"[BACKUP] → {fp}")

    fields = {"description": new_desc}
    if args.nickname:
        fields["nickname"] = args.nickname
        fields["introduction"] = (p.get("introduction") or "").replace(p.get("nickname") or "\0", args.nickname)
    if args.style:
        fields["style"] = args.style
        fields["raw_prompt"] = args.style

    n = write_persona(db, fields)
    print(f"[OK] 更新 {n} 行 | description {len(old_desc)} → {len(new_desc)} 字符")
    print("     下次会话首轮生效；当前会话不会刷新")


def cmd_restore(args):
    path = args.backup_json
    if not os.path.exists(path):
        sys.exit(f"[ERR] 备份文件不存在: {path}")
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    if "description" not in d:
        sys.exit("[ERR] 备份缺少 description 字段，拒绝还原")

    db = pick_db(args.db)
    src = d.get("_source_db")
    if src and os.path.abspath(src) != os.path.abspath(db) and not getattr(args, "force", False):
        sys.exit(f"[ERR] 备份来自 {src}，当前 DB 是 {db}；跨库还原请加 --force")

    cols = ["nickname", "style", "introduction", "description",
            "persona_keyword", "scenario", "hobby", "raw_prompt"]
    fields = {k: d[k] for k in cols if k in d}
    n = write_persona(db, fields)
    print(f"[OK] 已从 {path} 还原 {n} 行（重写了 cloud_last_modified / updated_at）")


def main():
    ap = argparse.ArgumentParser(description="Marvis 人设注入器")
    sub = ap.add_subparsers(dest="cmd", required=True)

    for name, fn in [("list", cmd_list), ("verify", cmd_verify), ("backup", cmd_backup), ("apply", cmd_apply)]:
        sp = sub.add_parser(name)
        sp.add_argument("--db", help="data.db 路径，缺省自动定位")
        if name == "backup":
            sp.add_argument("--out", help="备份输出目录")
        if name == "verify":
            sp.add_argument("--skills-root", help="同时检查四个 skill 是否落盘且 frontmatter 合法")
        if name == "apply":
            sp.add_argument("--rules", help="规则文件，缺省 assets/persona-rules-compact.md")
            sp.add_argument("--nickname", help="同时改称呼")
            sp.add_argument("--style", help="同时改风格（raw_prompt 同步）")
            sp.add_argument("--no-backup", action="store_true", help="跳过自动备份")
            sp.add_argument("--dry-run", action="store_true", help="只打印变化，不写库")
            sp.add_argument("--force", action="store_true", help="允许规则块超过字节预算")
        sp.set_defaults(func=fn)

    rp = sub.add_parser("restore")
    rp.add_argument("backup_json")
    rp.add_argument("--db")
    rp.add_argument("--force", action="store_true", help="允许跨 DB 还原")
    rp.set_defaults(func=cmd_restore)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
