// 자교(字橋) API. Cloudflare Worker + D1.

const MAX_BATCH = 50;
const MAX_LIMIT = 100;
const CACHE_SECONDS = 86400;

const INVERSE = { simplified: "traditional", traditional: "simplified", ja_new: "ja_old", ja_old: "ja_new" };

const HEADERS = {
  "content-type": "application/json; charset=utf-8",
  "access-control-allow-origin": "*",
  "access-control-allow-methods": "GET, OPTIONS",
};

function json(body, status = 200, cache = true) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      ...HEADERS,
      "cache-control": cache && status === 200 ? `public, max-age=${CACHE_SECONDS}` : "no-store",
    },
  });
}

const error = (status, code, message) => json({ error: { code, message } }, status, false);

const hex = (cp) => "U+" + cp.toString(16).toUpperCase().padStart(4, "0");

function isHan(cp) {
  return (
    (cp >= 0x3400 && cp <= 0x4dbf) || (cp >= 0x4e00 && cp <= 0x9fff) ||
    (cp >= 0xf900 && cp <= 0xfaff) || (cp >= 0x20000 && cp <= 0x3ffff)
  );
}

// '樂' | 'U+6A02' | '6A02' -> 코드포인트. 해석할 수 없으면 null.
export function parseChar(s) {
  const m = /^(?:U\+)?([0-9A-Fa-f]{4,6})$/.exec(s);
  if (m) return parseInt(m[1], 16);
  const cps = Array.from(s);
  return cps.length === 1 ? cps[0].codePointAt(0) : null;
}

const kataToHira = (s) =>
  s.replace(/[ァ-ヶ]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0x60));

const TONES = { a: "āáǎàa", e: "ēéěèe", i: "īíǐìi", o: "ōóǒòo", u: "ūúǔùu", "ü": "ǖǘǚǜü" };

// 'yue4', 'lv4' -> 'yuè', 'lǜ'. 숫자 성조가 아니면 그대로 둔다.
export function pinyinMark(s) {
  const m = /^([a-zü]+)([1-5])$/.exec(s.replace(/u:|v/g, "ü"));
  if (!m) return s;
  const syl = m[1], t = Number(m[2]) - 1;
  const put = (i) => syl.slice(0, i) + TONES[syl[i]][t] + syl.slice(i + 1);
  for (const v of ["a", "e"]) if (syl.includes(v)) return put(syl.indexOf(v));
  if (syl.includes("ou")) return put(syl.indexOf("o"));
  for (let i = syl.length - 1; i >= 0; i--) if (TONES[syl[i]]) return put(i);
  return syl;
}

export function normReading(lang, value) {
  const v = value.normalize("NFC").trim();
  if (lang === "ja") return kataToHira(v.replace(/[.\-]/g, ""));
  return lang === "zh" ? pinyinMark(v.toLowerCase()) : v;
}

const uniq = (a) => [...new Set(a)];
const marks = (n) => Array(n).fill("?").join(",");

// ---------------------------------------------------------------- 읽기 병합

// 출처별 행을 읽기 단위로 합친다. 출처는 지우지 않고 sources에 모은다.
export function mergeKo(rows) {
  const by = new Map();
  for (const r of rows) {
    const base = r.dueum_of || r.value;
    if (!by.has(base)) by.set(base, { eum: base, dueum: [], hun: [], sources: [] });
    const e = by.get(base);
    if (r.dueum_of) e.dueum.push(r.value);
    if (r.gloss) e.hun.push(r.gloss);
    e.sources.push(r.source_id);
  }
  return [...by.values()]
    .map((e) => ({ eum: e.eum, dueum: uniq(e.dueum), hun: uniq(e.hun), sources: uniq(e.sources).sort() }))
    .sort((a, b) => b.sources.length - a.sources.length || b.hun.length - a.hun.length || a.eum.localeCompare(b.eum, "ko"));
}

function mergeJa(rows, kind) {
  const by = new Map();
  for (const r of rows) {
    if (r.kind !== kind) continue;
    const key = kind === "kun" ? r.value_norm : r.value;
    if (!by.has(key)) by.set(key, { value: key, forms: [], sources: [] });
    const e = by.get(key);
    if (kind === "kun" && r.value !== key) e.forms.push(r.value);
    e.sources.push(r.source_id);
  }
  return [...by.values()]
    .map((e) => {
      const out = { value: e.value, sources: uniq(e.sources).sort() };
      if (kind === "kun") out.okurigana = uniq(e.forms); // 'たの.しむ': 점 뒤가 오쿠리가나
      return out;
    })
    .sort((a, b) => b.sources.length - a.sources.length || a.value.localeCompare(b.value, "ja"));
}

function mergeZh(rows) {
  const by = new Map();
  for (const r of rows) {
    if (!by.has(r.value)) by.set(r.value, { pinyin: r.value, primary: false, sources: [], n: 0 });
    const e = by.get(r.value);
    if (r.field === "kMandarin") e.primary = true;
    e.sources.push(r.source_id);
    e.n++;
  }
  return [...by.values()]
    .sort((a, b) => b.primary - a.primary || b.n - a.n || a.pinyin.localeCompare(b.pinyin))
    .map((e) => ({ pinyin: e.pinyin, primary: e.primary, sources: uniq(e.sources).sort() }));
}

// ---------------------------------------------------------------- 조회

async function all(db, sql, params) {
  return (await db.prepare(sql).bind(...params).all()).results;
}

async function fetchEntries(db, cps) {
  const q = marks(cps.length);
  const [chars, readings, vOut, vIn, tags] = await Promise.all([
    all(db, `SELECT * FROM character WHERE cp IN (${q})`, cps),
    all(db, `SELECT cp,lang,kind,value,value_norm,gloss,source_id,field,dueum_of FROM reading WHERE cp IN (${q})`, cps),
    all(db, `SELECT cp,variant_cp,type FROM variant WHERE cp IN (${q})`, cps),
    all(db, `SELECT cp,variant_cp,type FROM variant WHERE variant_cp IN (${q})`, cps),
    all(db, `SELECT cp,key,value FROM tag WHERE cp IN (${q})`, cps),
  ]);

  const entries = new Map();
  for (const c of chars) {
    entries.set(c.cp, {
      char: c.char, codepoint: hex(c.cp), radical: c.radical, strokes: c.strokes,
      extra_strokes: c.extra_strokes, definition_en: c.definition_en,
      _r: [], _v: new Map(), tags: {},
    });
  }
  for (const r of readings) entries.get(r.cp)?._r.push(r);
  for (const v of vOut) entries.get(v.cp)?._v.set(`${v.variant_cp}:${v.type}`, [v.variant_cp, v.type]);
  for (const v of vIn) {
    const type = INVERSE[v.type] || v.type;
    entries.get(v.variant_cp)?._v.set(`${v.cp}:${type}`, [v.cp, type]);
  }
  for (const t of tags) {
    const e = entries.get(t.cp);
    if (e) (e.tags[t.key] ||= []).push(t.value);
  }

  // 한국 훈이 없는 글자는 이체자의 훈음을 따로 붙인다 (예: 強 -> 强).
  const need = new Map();
  for (const [cp, e] of entries) {
    e.ko = mergeKo(e._r.filter((r) => r.lang === "ko"));
    if (!e.ko.some((k) => k.hun.length) && e._v.size) {
      need.set(cp, uniq([...e._v.values()].map((v) => v[0])).slice(0, 8));
    }
  }
  const vcps = uniq([...need.values()].flat()).slice(0, 90);
  const vRows = vcps.length
    ? await all(db, `SELECT cp,value,gloss,source_id,dueum_of FROM reading WHERE lang='ko' AND cp IN (${marks(vcps.length)})`, vcps)
    : [];

  for (const [cp, e] of entries) {
    e.ja = { on: mergeJa(e._r, "on"), kun: mergeJa(e._r, "kun"), nanori: mergeJa(e._r, "nanori") };
    e.zh = mergeZh(e._r.filter((r) => r.lang === "zh"));
    e.variants = [...e._v.values()]
      .map(([vcp, type]) => ({ char: String.fromCodePoint(vcp), codepoint: hex(vcp), type }))
      .sort((a, b) => a.type.localeCompare(b.type) || a.codepoint.localeCompare(b.codepoint));
    if (need.has(cp)) {
      const from = need.get(cp)
        .map((vcp) => ({ char: String.fromCodePoint(vcp), ko: mergeKo(vRows.filter((r) => r.cp === vcp)).filter((k) => k.hun.length) }))
        .filter((x) => x.ko.length);
      if (from.length) e.ko_from_variants = from;
    }
    delete e._r;
    delete e._v;
  }
  return entries;
}

async function handleChar(db, raw) {
  let s;
  try { s = decodeURIComponent(raw); } catch { return error(400, "bad_request", "잘못된 URL 인코딩입니다."); }
  const cp = parseChar(s);
  if (cp === null) return error(400, "bad_request", "한자 한 글자 또는 U+XXXX 형식의 코드포인트를 넣어 주세요.");
  if (!isHan(cp)) return error(400, "not_han", "한자 영역의 글자가 아닙니다.");
  const e = (await fetchEntries(db, [cp])).get(cp);
  return e ? json(e) : error(404, "not_found", "DB에 없는 글자입니다.");
}

async function handleChars(db, url) {
  const q = url.searchParams.get("q") || "";
  const cps = uniq(Array.from(q.normalize("NFC")).map((c) => c.codePointAt(0)).filter(isHan));
  if (!cps.length) return error(400, "bad_request", "q에 한자가 없습니다.");
  if (cps.length > MAX_BATCH) return error(400, "too_many", `서로 다른 한자는 한 번에 ${MAX_BATCH}자까지입니다.`);
  const entries = await fetchEntries(db, cps);
  return json({ count: entries.size, results: cps.map((cp) => entries.get(cp)).filter(Boolean) });
}

const KINDS = { ko: ["eum"], ja: ["on", "kun", "nanori"], zh: ["pinyin"] };
const COMMON = { ko: ["ko_education", "ko_name"], ja: ["ja_joyo", "ja_jinmeiyo"], zh: ["zh_tgh", "unihan_core"] };

async function handleSearch(db, url) {
  const p = url.searchParams;
  const lang = p.get("lang");
  if (!KINDS[lang]) return error(400, "bad_request", "lang은 ko, ja, zh 중 하나입니다.");
  const limit = Math.min(Math.max(parseInt(p.get("limit") || "50", 10) || 50, 1), MAX_LIMIT);
  const offset = Math.max(parseInt(p.get("offset") || "0", 10) || 0, 0);

  let where, params;
  const hun = p.get("hun");
  if (lang === "ko" && hun) {
    where = "r.lang='ko' AND r.gloss = ?";
    params = [hun.normalize("NFC").trim()];
  } else {
    const value = p.get("value");
    if (!value) return error(400, "bad_request", "value가 필요합니다. 한국 훈으로 찾으려면 lang=ko&hun=을 쓰세요.");
    const kind = p.get("kind");
    if (kind && !KINDS[lang].includes(kind)) return error(400, "bad_request", `kind는 ${KINDS[lang].join(", ")} 중 하나입니다.`);
    const kinds = kind ? [kind] : KINDS[lang];
    where = `r.lang = ? AND r.kind IN (${marks(kinds.length)}) AND r.value_norm = ?`;
    params = [lang, ...kinds, normReading(lang, value)];
  }

  // 그 언어권의 기본 한자 목록에 든 글자를 먼저, 그다음 획수순.
  const [first, second] = COMMON[lang];
  const has = (key) => `EXISTS (SELECT 1 FROM tag t WHERE t.cp = c.cp AND t.key = '${key}')`;
  const base = `FROM reading r JOIN character c ON c.cp = r.cp WHERE ${where}`;
  const [rows, total] = await Promise.all([
    all(db, `SELECT c.cp, c.char, c.strokes, group_concat(DISTINCT r.kind) AS kinds,
               CASE WHEN ${has(first)} THEN 0 WHEN ${has(second)} THEN 1 ELSE 2 END AS rank
             ${base} GROUP BY c.cp ORDER BY rank, c.strokes, c.cp LIMIT ? OFFSET ?`, [...params, limit, offset]),
    all(db, `SELECT COUNT(DISTINCT r.cp) AS n ${base}`, params),
  ]);
  return json({
    total: total[0].n, limit, offset,
    results: rows.map((r) => ({ char: r.char, codepoint: hex(r.cp), strokes: r.strokes, kinds: r.kinds.split(","), common: r.rank === 0 })),
  });
}

const INDEX = {
  name: "자교 (字橋, Jagyo) API",
  source: "https://github.com/sanne15/Jagyo",
  data_license: "CC BY-SA 4.0",
  endpoints: {
    "/v1/char/{한자 | U+XXXX}": "한 글자의 한·일·중 읽기, 이체자, 태그",
    "/v1/chars?q={문자열}": `문자열에 든 한자 일괄 조회 (서로 다른 ${MAX_BATCH}자까지)`,
    "/v1/search?lang={ko|ja|zh}&value={읽기}[&kind=]": "읽기로 한자 찾기",
    "/v1/search?lang=ko&hun={훈}": "한국 훈으로 한자 찾기",
    "/v1/sources": "데이터 출처와 라이선스",
  },
};

async function route(request, env) {
  const url = new URL(request.url);
  const path = url.pathname.replace(/\/+$/, "") || "/";
  if (path === "/" || path === "/v1") return json(INDEX);
  if (path === "/v1/sources") return json({ results: await all(env.DB, "SELECT * FROM source ORDER BY id", []) });
  if (path === "/v1/chars") return handleChars(env.DB, url);
  if (path === "/v1/search") return handleSearch(env.DB, url);
  const m = /^\/v1\/char\/([^/]+)$/.exec(path);
  if (m) return handleChar(env.DB, m[1]);
  return error(404, "not_found", "없는 경로입니다. 목록은 / 에 있습니다.");
}

export default {
  async fetch(request, env, ctx) {
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: HEADERS });
    if (request.method !== "GET" && request.method !== "HEAD") return error(405, "method_not_allowed", "GET만 지원합니다.");

    const cache = caches.default;
    const hit = await cache.match(request);
    if (hit) return hit;

    if (env.RATE_LIMITER) {
      const ip = request.headers.get("cf-connecting-ip") || "unknown";
      const { success } = await env.RATE_LIMITER.limit({ key: ip });
      if (!success) return error(429, "rate_limited", "요청이 너무 많습니다. 잠시 뒤에 다시 시도해 주세요.");
    }

    try {
      const res = await route(request, env);
      if (res.status === 200) ctx.waitUntil(cache.put(request, res.clone()));
      return res;
    } catch (e) {
      console.error(e);
      return error(500, "internal", "서버 오류입니다.");
    }
  },
};
