#!/usr/bin/env bash
# 원천 데이터를 raw/ 아래로 내려받는다. 원천 데이터는 저장소에 커밋하지 않는다.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$ROOT/raw/unihan" "$ROOT/raw/kanjidic" "$ROOT/raw/libhangul"

# 1) Unihan (Unicode License v3)
curl -fsSL -o "$ROOT/raw/unihan/Unihan.zip" https://www.unicode.org/Public/UCD/latest/ucd/Unihan.zip
(cd "$ROOT/raw/unihan" && unzip -oq Unihan.zip)

# 2) libhangul 한자 테이블 (BSD 3-Clause)
curl -fsSL -o "$ROOT/raw/libhangul/hanja.txt" \
  https://raw.githubusercontent.com/libhangul/libhangul/main/data/hanja/hanja.txt

# 3) KANJIDIC2 (CC BY-SA 4.0)
# 현재는 npm의 JSON 변환본(kanjidic2-json 0.1.0)을 쓴다. 변환 시점이 불명확하므로
# 공식 XML(http://www.edrdg.org/kanjidic/kanjidic2.xml.gz) 파서로 교체할 예정.
curl -fsSL -o "$ROOT/raw/kanjidic/k.tgz" \
  https://registry.npmjs.org/kanjidic2-json/-/kanjidic2-json-0.1.0.tgz
tar xzf "$ROOT/raw/kanjidic/k.tgz" -C "$ROOT/raw/kanjidic" package/KANJIS.json

echo "완료. 빌드: python3 pipeline/build.py --unihan raw/unihan --kanjidic raw/kanjidic/package/KANJIS.json --libhangul raw/libhangul/hanja.txt --out build"
