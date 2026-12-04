#!/usr/bin/env python3
"""把规则基线注入 Marvis 人设 description（跨机器复用）。

Marvis 会话起始会把 user_personas.description 全文注入 system prompt 的
user_persona 段，这是唯一能让自定义规则"进上下文"的用户侧通道。本脚本用
它承载 opencode-mind / shell-execution 这类行为基线。

用法:
  python inject_persona.py list
  python inject_persona.py verify   [--db PATH]
  python inject_persona.py backup   [--db PATH] [--out DIR]
  python inject_persona.py apply    [--db PATH] [--rules FILE]
                                    [--nickname N] [--style S] [--no-backup]
  python inject_persona.py restore  BACKUP_JSON [--db PATH]

不传 --db 时自动扫描 %APPDATA%\\Tencent\\Marvis\\User\\*\\database\\data.db。
"""

import argparse
import glob
import json
import os
import sqlite3
import sys
import time

BEGIN = "<!-- marvis-persona-inject:begin -->"
END = "<!-- marvis-persona-inject:end -->"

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
    """清理无标记的旧规则段，保证重复 apply 不叠加。"""
    if LEGACY_HEAD not in desc:
        return desc
    i = desc.index(LEGACY_HEAD)
    j = desc.find(LEGACY_TAIL, i)
    tail = desc[j:] if j >= 0 else ""
    return (desc[:i].rstrip() + "\n\n" + tail).strip() + "\n"


def compose(desc, rules):
    """把规则块放进标记区；已存在则原地替换。"""
    desc = desc or ""
    if BEGIN in desc and END in desc:
        pre = desc[: desc.index(BEGIN)]
        post = desc[desc.index(END) + len(END):]
        merged = pre.rstrip() + "\n\n" + BEGIN + "\n" + rules.strip() + "\n" + END + post
        return merged.strip() + "\n"
    desc = strip_legacy(desc)
    # 插到人设调整段之前，保持展示结构
    if LEGACY_TAIL in desc:
        i = desc.index(LEGACY_TAIL)
        return (desc[:i].rstrip() + "\n\n" + BEGIN + "\n" + rules.strip() + "\n" + END
                + "\n\n" + desc[i:]).strip() + "\n"
    return (desc.rstrip() + "\n\n" + BEGIN + "\n" + rules.strip() + "\n" + END).strip() + "\n"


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
        print(f"     description={len(desc)} 字符 | {marked} | updated_at={p.get('updated_at')}")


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
    print(f"description     = {len(desc)} 字符")
    print(f"标记区          = {'存在' if BEGIN in desc and END in desc else '缺失'}")
    if BEGIN in desc and END in desc:
        body = desc[desc.index(BEGIN) + len(BEGIN): desc.index(END)].strip()
        print(f"规则块          = {len(body)} 字符, {len(body.splitlines())} 行")
        print(f"                首行: {body.splitlines()[0] if body else '(空)'}")
    print(f"cloud_last_modified = {p.get('cloud_last_modified')}  updated_at = {p.get('updated_at')}")


def cmd_backup(args):
    db = pick_db(args.db)
    p = read_persona(db)
    if not p:
        sys.exit("[ERR] user_personas 无 id=1 行")
    out_dir = args.out or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backups")
    os.makedirs(out_dir, exist_ok=True)
    fp = os.path.join(out_dir, "persona-backup-" + time.strftime("%Y%m%d-%H%M%S%f")[:-3] + ".json")
    with open(fp, "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False, indent=2)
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

    p = read_persona(db)
    if not p:
        sys.exit("[ERR] user_personas 无 id=1 行")

    if not args.no_backup:
        out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backups")
        os.makedirs(out_dir, exist_ok=True)
        fp = os.path.join(out_dir, "persona-backup-" + time.strftime("%Y%m%d-%H%M%S%f")[:-3] + ".json")
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(p, f, ensure_ascii=False, indent=2)
        print(f"[BACKUP] → {fp}")

    old_desc = p.get("description") or ""
    new_desc = compose(old_desc, rules)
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
    cols = ["nickname", "style", "introduction", "description",
            "persona_keyword", "scenario", "hobby", "raw_prompt"]
    fields = {k: d[k] for k in cols if k in d}
    db = pick_db(args.db)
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
        if name == "apply":
            sp.add_argument("--rules", help="规则文件，缺省 assets/persona-rules-compact.md")
            sp.add_argument("--nickname", help="同时改称呼")
            sp.add_argument("--style", help="同时改风格（raw_prompt 同步）")
            sp.add_argument("--no-backup", action="store_true", help="跳过自动备份")
        sp.set_defaults(func=fn)

    rp = sub.add_parser("restore")
    rp.add_argument("backup_json")
    rp.add_argument("--db")
    rp.set_defaults(func=cmd_restore)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
