#!/usr/bin/env python3
"""jagyo.sqlite -> Cloudflare D1 import용 SQL.

사용법: python3 export_d1.py --db build/jagyo.sqlite --out build/d1.sql
D1은 BEGIN/COMMIT을 받지 않으므로 넣지 않는다. 다시 넣을 수 있게 DROP부터 시작한다.
"""
import argparse
import os
import sqlite3

HERE = os.path.dirname(os.path.abspath(__file__))
TABLES = ["source", "character", "reading", "variant", "tag"]
BATCH = 200


def lit(v):
    if v is None:
        return "NULL"
    if isinstance(v, (int, float)):
        return str(v)
    return "'" + str(v).replace("'", "''") + "'"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    db = sqlite3.connect(a.db)
    with open(a.out, "w", encoding="utf-8") as f:
        for t in reversed(TABLES):
            f.write(f"DROP TABLE IF EXISTS {t};\n")
        with open(os.path.join(HERE, "schema.sql"), encoding="utf-8") as s:
            # 주석을 뺀다. D1 import는 문장 단위로 실행한다.
            f.write("\n".join(l.split("--")[0].rstrip() for l in s if l.split("--")[0].strip()) + "\n")
        for t in TABLES:
            cols = [r[1] for r in db.execute(f"PRAGMA table_info({t})")]
            head = f"INSERT INTO {t} ({','.join(cols)}) VALUES\n"
            buf = []
            for row in db.execute(f"SELECT * FROM {t}"):
                buf.append("(" + ",".join(lit(v) for v in row) + ")")
                if len(buf) == BATCH:
                    f.write(head + ",\n".join(buf) + ";\n")
                    buf = []
            if buf:
                f.write(head + ",\n".join(buf) + ";\n")
    print(f"{a.out}: {os.path.getsize(a.out)/1e6:.1f} MB")


if __name__ == "__main__":
    main()
