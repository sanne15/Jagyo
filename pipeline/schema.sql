-- 자교(字橋) 통합 스키마. SQLite / Cloudflare D1 공용.
-- 원칙: 모든 읽기·이체자·태그 행은 출처(source_id)와 원본 필드(field)를 가진다.

CREATE TABLE source (
  id      TEXT PRIMARY KEY,   -- 'unihan' | 'kanjidic2' | 'libhangul'
  name    TEXT NOT NULL,
  version TEXT,
  license TEXT NOT NULL,
  url     TEXT NOT NULL
);

CREATE TABLE character (
  cp            INTEGER PRIMARY KEY,  -- 유니코드 코드포인트
  char          TEXT NOT NULL,
  radical       INTEGER,              -- 강희 부수 번호 (1~214)
  extra_strokes INTEGER,              -- 부수 제외 획수
  strokes       INTEGER,              -- 총획수
  definition_en TEXT
);

-- lang/kind 조합
--   ko: eum(음)            value='락'            gloss=훈('즐거울') 또는 NULL
--   ja: on | kun | nanori  value=가나            kun은 'たの.しい'처럼 오쿠리가나 경계를 '.'로 표시
--   zh: pinyin             value=성조 부호 병음
CREATE TABLE reading (
  id        INTEGER PRIMARY KEY,
  cp        INTEGER NOT NULL REFERENCES character(cp),
  lang      TEXT NOT NULL,
  kind      TEXT NOT NULL,
  value     TEXT NOT NULL,
  value_norm TEXT NOT NULL, -- 검색용: ja는 경계 기호 제거 + 히라가나, 그 외는 value와 같음
  gloss     TEXT,
  source_id TEXT NOT NULL REFERENCES source(id),
  field     TEXT,       -- 원본 필드명 (예: kHangul, ja_kun)
  note      TEXT,       -- 원본의 부가 표기 (예: kHangul의 '0E', 사전 위치)
  dueum_of  TEXT        -- ko 전용: 두음법칙 적용형이면 본음 (낙 -> 락). 규칙으로 추정한 값
);
CREATE INDEX reading_cp ON reading(cp, lang, kind);
CREATE INDEX reading_value ON reading(lang, kind, value_norm);
CREATE INDEX reading_gloss ON reading(gloss) WHERE gloss IS NOT NULL;

CREATE TABLE variant (
  cp         INTEGER NOT NULL REFERENCES character(cp),
  variant_cp INTEGER NOT NULL,
  type       TEXT NOT NULL,  -- simplified | traditional | ja_new | ja_old | z | semantic | specialized_semantic | compatibility
  source_id  TEXT NOT NULL REFERENCES source(id),
  PRIMARY KEY (cp, variant_cp, type)
);
CREATE INDEX variant_rev ON variant(variant_cp);

-- 급수·목록 정보. key 예: ja_joyo, ja_jinmeiyo, ja_grade, ja_jlpt_old, ja_freq,
-- ko_education, ko_name, zh_tgh, hk_grade, unihan_core
CREATE TABLE tag (
  cp        INTEGER NOT NULL REFERENCES character(cp),
  key       TEXT NOT NULL,
  value     TEXT NOT NULL,
  source_id TEXT NOT NULL REFERENCES source(id),
  PRIMARY KEY (cp, key, value, source_id)
);
CREATE INDEX tag_key ON tag(key, value);
