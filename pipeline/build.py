#!/usr/bin/env python3
"""자교(字橋) 데이터 파이프라인: 원천 데이터 -> 통합 SQLite DB + 충돌 리포트.

사용법:
  python3 build.py --unihan RAW/unihan --kanjidic RAW/kanjidic/KANJIS.json \
      --libhangul RAW/libhangul/hanja.txt --out build/

표준 라이브러리만 사용한다.
"""
import argparse
import csv
import json
import os
import re
import sqlite3
import sys
import unicodedata
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))

SOURCES = [
    ("unihan", "Unicode Han Database (Unihan)", None, "Unicode License v3",
     "https://www.unicode.org/reports/tr38/"),
    ("kanjidic2", "KANJIDIC2 (EDRDG)", None, "CC BY-SA 4.0",
     "https://www.edrdg.org/wiki/index.php/KANJIDIC_Project"),
    ("libhangul", "libhangul hanja table", None, "BSD 3-Clause",
     "https://github.com/libhangul/libhangul"),
]

# ---------------------------------------------------------------- 공용 도구

def is_han(ch):
    cp = ord(ch)
    return (0x3400 <= cp <= 0x4DBF or 0x4E00 <= cp <= 0x9FFF or
            0xF900 <= cp <= 0xFAFF or 0x20000 <= cp <= 0x3FFFF)


def kata_to_hira(s):
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


def is_katakana(s):
    return all("ァ" <= c <= "ヺ" or c == "ー" for c in s)


# 두음법칙: 본음 -> 어두형. 해당 없으면 None.
_Y_VOWELS = {2, 6, 7, 12, 17, 20}  # ㅑ ㅕ ㅖ ㅛ ㅠ ㅣ (중성 인덱스)

def dueum(syl):
    if len(syl) != 1 or not ("가" <= syl <= "힣"):
        return None
    idx = ord(syl) - 0xAC00
    cho, jung, jong = idx // 588, (idx % 588) // 28, idx % 28
    if cho == 5:      # ㄹ
        new = 11 if jung in _Y_VOWELS else 2   # ㅇ / ㄴ
    elif cho == 2 and jung in _Y_VOWELS:       # ㄴ
        new = 11
    else:
        return None
    return chr(0xAC00 + new * 588 + jung * 28 + jong)


_TONE = {"a": "āáǎàa", "e": "ēéěèe", "i": "īíǐìi", "o": "ōóǒòo",
         "u": "ūúǔùu", "ü": "ǖǘǚǜü"}

def pinyin_num_to_mark(s):
    """'yue4' -> 'yuè', 'lu:4' -> 'lǜ'. 변환 불가면 원문 반환."""
    m = re.fullmatch(r"([a-zü:]+?)([1-5])", s.lower().replace("u:", "ü").replace("v", "ü"))
    if not m:
        return s.lower()
    syl, tone = m.group(1), int(m.group(2))
    for v in ("a", "e"):
        if v in syl:
            return syl.replace(v, _TONE[v][tone - 1], 1)
    if "ou" in syl:
        return syl.replace("o", _TONE["o"][tone - 1], 1)
    for i in range(len(syl) - 1, -1, -1):
        if syl[i] in _TONE:
            return syl[:i] + _TONE[syl[i]][tone - 1] + syl[i + 1:]
    return syl


def norm_pinyin(s):
    return unicodedata.normalize("NFC", s.strip().lower())


# ---------------------------------------------------------------- 수집기

class Collector:
    def __init__(self):
        self.chars = {}                 # cp -> dict
        self.readings = {}              # 중복 제거 키 -> 행
        self.variants = set()
        self.tags = set()
        self.versions = {}

    def reading(self, cp, lang, kind, value, source, field, gloss=None, note=None):
        value = unicodedata.normalize("NFC", value.strip())
        if not value:
            return
        gloss = gloss.strip() if gloss else None
        key = (cp, lang, kind, value, gloss, source, field)
        if key in self.readings:
            if note and note not in (self.readings[key] or ""):
                self.readings[key] = (self.readings[key] + "; " if self.readings[key] else "") + note
        else:
            self.readings[key] = note

    def tag(self, cp, key, value, source):
        self.tags.add((cp, key, str(value), source))

    def variant(self, cp, vcp, typ, source):
        if cp != vcp:
            self.variants.add((cp, vcp, typ, source))


# ---------------------------------------------------------------- Unihan

VARIANT_FIELDS = {
    "kSimplifiedVariant": "simplified",
    "kTraditionalVariant": "traditional",
    "kJapaneseNewVariant": "ja_new",
    "kJapaneseOldVariant": "ja_old",
    "kZVariant": "z",
    "kSemanticVariant": "semantic",
    "kSpecializedSemanticVariant": "specialized_semantic",
    "kCompatibilityVariant": "compatibility",
}


def parse_unihan(c, d):
    for fn in sorted(os.listdir(d)):
        if not (fn.startswith("Unihan_") and fn.endswith(".txt")):
            continue
        with open(os.path.join(d, fn), encoding="utf-8") as f:
            for line in f:
                if line.startswith("#"):
                    m = re.search(r"Unicode Version ([\d.]+)", line)
                    if m:
                        c.versions["unihan"] = m.group(1)
                    continue
                parts = line.rstrip("\n").split("\t")
                if len(parts) != 3:
                    continue
                cp = int(parts[0][2:], 16)
                field, val = parts[1], parts[2]
                ch = c.chars.setdefault(cp, {})
                unihan_field(c, cp, ch, field, val)


def unihan_field(c, cp, ch, field, val):
    S = "unihan"
    if field == "kTotalStrokes":
        ch["strokes"] = int(val.split()[0])
    elif field == "kRSUnicode":
        rad, extra = val.split()[0].split(".")
        ch["radical"] = int(rad.rstrip("'"))
        ch["extra_strokes"] = int(extra)
    elif field == "kDefinition":
        ch["definition_en"] = val
    elif field == "kHangul":
        for tok in val.split():
            syl, _, code = tok.partition(":")
            c.reading(cp, "ko", "eum", syl, S, field, note=code or None)
    elif field == "kJapanese":
        for tok in val.split():
            if is_katakana(tok):
                c.reading(cp, "ja", "on", tok, S, field)
            else:
                c.reading(cp, "ja", "kun", tok, S, field)
    elif field == "kMandarin":
        toks = val.split()
        for i, tok in enumerate(toks):
            note = None
            if len(toks) > 1:
                note = "zh-Hans 우선" if i == 0 else "zh-Hant 우선"
            c.reading(cp, "zh", "pinyin", norm_pinyin(tok), S, field, note=note)
    elif field in ("kHanyuPinyin", "kXHC1983", "kTGHZ2013"):
        for entry in val.split():
            loc, _, pys = entry.rpartition(":")
            for py in pys.split(","):
                c.reading(cp, "zh", "pinyin", norm_pinyin(py), S, field, note=loc or None)
    elif field in VARIANT_FIELDS:
        for tok in val.split():
            m = re.match(r"U\+([0-9A-F]+)", tok)
            if m:
                c.variant(cp, int(m.group(1), 16), VARIANT_FIELDS[field], S)
    elif field == "kJoyoKanji":
        c.tag(cp, "ja_joyo", val, S)
    elif field == "kJinmeiyoKanji":
        c.tag(cp, "ja_jinmeiyo", val, S)
    elif field == "kKoreanEducationHanja":
        c.tag(cp, "ko_education", val, S)
    elif field == "kKoreanName":
        c.tag(cp, "ko_name", val, S)
    elif field == "kTGH":
        c.tag(cp, "zh_tgh", val, S)
    elif field == "kGradeLevel":
        c.tag(cp, "hk_grade", val, S)
    elif field == "kUnihanCore2020":
        c.tag(cp, "unihan_core", val, S)


# ---------------------------------------------------------------- KANJIDIC2

def parse_kanjidic(c, path):
    S = "kanjidic2"
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    for e in data:
        lit = e.get("literal") or ""
        if len(lit) != 1:
            continue
        cp = ord(lit)
        c.chars.setdefault(cp, {})
        r = e.get("readings") or {}
        for v in r.get("ja_on") or []:
            c.reading(cp, "ja", "on", v, S, "ja_on")
        for v in r.get("ja_kun") or []:
            c.reading(cp, "ja", "kun", v, S, "ja_kun")
        for v in e.get("nanoris") or []:
            c.reading(cp, "ja", "nanori", v, S, "nanori")
        for v in r.get("korean_h") or []:
            c.reading(cp, "ko", "eum", v, S, "korean_h")
        for v in (t for p in r.get("pinyin") or [] for t in p.split()):
            c.reading(cp, "zh", "pinyin", norm_pinyin(pinyin_num_to_mark(v)), S, "pinyin")
        if e.get("grade") is not None:
            c.tag(cp, "ja_grade", e["grade"], S)
        if e.get("jlpt") is not None:
            c.tag(cp, "ja_jlpt_old", e["jlpt"], S)   # 구 JLPT 4단계 기준
        if e.get("freq") is not None:
            c.tag(cp, "ja_freq", e["freq"], S)


# ---------------------------------------------------------------- libhangul

def parse_libhangul(c, path):
    """형식: 음:漢字:훈음 설명. 한 글자 항목만 쓴다 (단어 항목은 추후 단어 사전용)."""
    S = "libhangul"
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("#") or ":" not in line:
                continue
            parts = line.rstrip("\n").split(":", 2)
            if len(parts) < 2:
                continue
            key, hanja = parts[0], parts[1]
            comment = parts[2] if len(parts) > 2 else ""
            if len(hanja) != 1 or len(key) != 1 or not is_han(hanja):
                continue
            cp = ord(hanja)
            c.chars.setdefault(cp, {})
            got = False
            for piece in re.split(r"[,;/]", comment):
                piece = piece.strip()
                if not piece:
                    continue
                # '즐거울 락' -> 훈='즐거울', 음='락'
                # 표제가 두음법칙 적용형(여)이고 설명은 본음(계집 녀)인 경우도 훈으로 인정
                last = piece.split()[-1]
                if last == key or dueum(last) == key:
                    gloss = piece[: -len(last)].strip() or None
                    c.reading(cp, "ko", "eum", key, S, "hanja.txt", gloss=gloss)
                    got = True
                else:
                    # 음이 표제와 다르게 적힌 설명은 훈으로 단정하지 않고 note로 보존
                    c.reading(cp, "ko", "eum", key, S, "hanja.txt", note="원문: " + piece)
                    got = True
            if not got:
                c.reading(cp, "ko", "eum", key, S, "hanja.txt")


# ---------------------------------------------------------------- DB 기록

def write_db(c, out):
    db_path = os.path.join(out, "jagyo.sqlite")
    if os.path.exists(db_path):
        os.remove(db_path)
    db = sqlite3.connect(db_path)
    with open(os.path.join(HERE, "schema.sql"), encoding="utf-8") as f:
        db.executescript(f.read())
    db.executemany("INSERT INTO source VALUES (?,?,?,?,?)",
                   [(i, n, c.versions.get(i, v), l, u) for i, n, v, l, u in SOURCES])
    db.executemany(
        "INSERT INTO character VALUES (?,?,?,?,?,?)",
        [(cp, chr(cp), d.get("radical"), d.get("extra_strokes"), d.get("strokes"),
          d.get("definition_en")) for cp, d in sorted(c.chars.items())])

    # 두음법칙 적용형 표시: 같은 글자에 본음 R이 있고 dueum(R) == 값이면 표시
    eums = defaultdict(set)
    for (cp, lang, kind, value, *_rest) in c.readings:
        if lang == "ko":
            eums[cp].add(value)
    rows = []
    for (cp, lang, kind, value, gloss, source, field), note in sorted(
            c.readings.items(), key=lambda kv: tuple("" if x is None else x for x in kv[0])):
        dueum_of = None
        if lang == "ko":
            for base in eums[cp]:
                if base != value and dueum(base) == value:
                    dueum_of = base
        rows.append((cp, lang, kind, value, norm_for_compare(lang, kind, value), gloss,
                     source, field, note, dueum_of))
    db.executemany(
        "INSERT INTO reading (cp,lang,kind,value,value_norm,gloss,source_id,field,note,dueum_of) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    db.executemany("INSERT OR IGNORE INTO variant VALUES (?,?,?,?)", sorted(c.variants))
    db.executemany("INSERT OR IGNORE INTO tag VALUES (?,?,?,?)", sorted(c.tags))
    db.commit()
    db.execute("VACUUM")
    db.close()
    return db_path


# ---------------------------------------------------------------- 충돌 리포트

def norm_for_compare(lang, kind, value):
    if lang == "ja":
        v = value.replace(".", "").replace("-", "")
        return kata_to_hira(v)
    return value


def conflict_report(db_path, out):
    """두 개 이상의 출처가 다루는 (글자, 언어, 종류)에서 일부 출처에만 있는 읽기를 뽑는다.

    일본어 훈독은 오쿠리가나를 떼고 비교하지 않는다. Unihan은 어간+어미 전체를,
    KANJIDIC2는 경계 표시를 주므로 전체 문자열(경계 기호 제거)로 비교한다.
    """
    db = sqlite3.connect(db_path)
    data = defaultdict(lambda: defaultdict(set))   # (cp,lang,kind) -> source -> {값}
    for cp, lang, kind, value, source, dueum_of in db.execute(
            "SELECT cp,lang,kind,value,source_id,dueum_of FROM reading WHERE kind != 'nanori'"):
        if dueum_of:          # 두음법칙 적용형은 본음과 같은 것으로 본다
            value = dueum_of
        data[(cp, lang, kind)][source].add(norm_for_compare(lang, kind, value))
    rows, stats = [], defaultdict(lambda: [0, 0])
    for (cp, lang, kind), by_src in sorted(data.items()):
        if len(by_src) < 2:
            continue
        stats[(lang, kind)][0] += 1
        allv = set().union(*by_src.values())
        bad = False
        for v in sorted(allv):
            have = sorted(s for s, vals in by_src.items() if v in vals)
            miss = sorted(s for s in by_src if s not in have)
            if miss:
                bad = True
                rows.append((f"U+{cp:04X}", chr(cp), lang, kind, v, "|".join(have), "|".join(miss)))
        if bad:
            stats[(lang, kind)][1] += 1
    with open(os.path.join(out, "conflicts.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["codepoint", "char", "lang", "kind", "value", "present_in", "missing_in"])
        w.writerows(rows)

    q = lambda sql: db.execute(sql).fetchall()
    lines = ["# 자교 빌드 리포트", ""]
    lines += ["## 규모", ""]
    lines.append(f"- 글자: {q('SELECT COUNT(*) FROM character')[0][0]:,}")
    lines.append(f"- 읽기 행: {q('SELECT COUNT(*) FROM reading')[0][0]:,}")
    lines.append(f"- 이체자 관계: {q('SELECT COUNT(*) FROM variant')[0][0]:,}")
    lines.append(f"- 태그: {q('SELECT COUNT(*) FROM tag')[0][0]:,}")
    lines += ["", "## 읽기가 있는 글자 수 (언어·종류·출처별)", "",
              "| 언어 | 종류 | 출처 | 글자 수 |", "|---|---|---|---|"]
    for lang, kind, src, n in q(
            "SELECT lang,kind,source_id,COUNT(DISTINCT cp) FROM reading GROUP BY 1,2,3 ORDER BY 1,2,3"):
        lines.append(f"| {lang} | {kind} | {src} | {n:,} |")
    n_hun = q("SELECT COUNT(DISTINCT cp) FROM reading WHERE lang='ko' AND gloss IS NOT NULL")[0][0]
    lines += ["", f"한국 훈(새김)이 있는 글자: {n_hun:,}", ""]
    for key, label in (("ko_education", "한국 교육용 기초한자"), ("ja_joyo", "일본 상용한자")):
        tot = q(f"SELECT COUNT(DISTINCT cp) FROM tag WHERE key='{key}'")[0][0]
        miss = q(f"SELECT COUNT(DISTINCT t.cp) FROM tag t WHERE t.key='{key}' AND NOT EXISTS "
                 "(SELECT 1 FROM reading r WHERE r.cp=t.cp AND r.lang='ko' AND r.gloss IS NOT NULL)")[0][0]
        lines.append(f"- {label} {tot:,}자 중 한국 훈 없음: {miss:,}자")
    lines += ["", "## 출처 간 불일치", "",
              "두 출처 이상이 다루는 글자 중, 일부 출처에만 있는 읽기를 가진 글자 수입니다. "
              "상세는 conflicts.csv에 있습니다.", "",
              "| 언어 | 종류 | 비교 대상 글자 | 불일치 글자 |", "|---|---|---|---|"]
    for (lang, kind), (tot, bad) in sorted(stats.items()):
        lines.append(f"| {lang} | {kind} | {tot:,} | {bad:,} |")
    with open(os.path.join(out, "REPORT.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    db.close()
    return len(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--unihan", required=True)
    ap.add_argument("--kanjidic", required=True)
    ap.add_argument("--libhangul", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    c = Collector()
    parse_unihan(c, a.unihan)
    parse_kanjidic(c, a.kanjidic)
    parse_libhangul(c, a.libhangul)
    db_path = write_db(c, a.out)
    n = conflict_report(db_path, a.out)
    print(f"DB: {db_path} ({os.path.getsize(db_path)/1e6:.1f} MB), 불일치 행 {n:,}", file=sys.stderr)


if __name__ == "__main__":
    main()
