# 자교 (字橋, Jagyo)

자교는 한국·일본·중국의 한자 읽기를 하나로 묶은 한자 데이터베이스입니다.

- **소스 코드:** https://github.com/sanne15/Jagyo
- **이슈 제보:** https://github.com/sanne15/Jagyo/issues

제공하는 것:

- 한자별 한국 음·훈, 일본 음독·훈독·나노리, 중국 병음
- 정자·신자체·간체자 등 이체자 관계
- 부수, 획수, 각국 한자 목록(교육용 기초한자, 상용한자, 通用规范汉字 등)
- 모든 값의 출처 표기와 출처 간 불일치 리포트

웹 화면은 개발 중입니다.

## 빌드

Python 3만 있으면 됩니다.

```sh
./pipeline/fetch.sh
python3 pipeline/build.py --unihan raw/unihan \
  --kanjidic raw/kanjidic/package/KANJIS.json \
  --libhangul raw/libhangul/hanja.txt --out build
```

| 산출물 | 내용 |
|---|---|
| `build/jagyo.sqlite` | 통합 DB (스키마: `pipeline/schema.sql`) |
| `build/REPORT.md` | 규모와 커버리지 |
| `build/conflicts.csv` | 출처 간 불일치 목록 |

## API

| 경로 | 내용 |
|---|---|
| `/v1/char/{한자 \| U+XXXX}` | 한 글자의 읽기, 이체자, 태그 |
| `/v1/chars?q={문자열}` | 문자열 속 한자 일괄 조회 (50자까지) |
| `/v1/search?lang={ko\|ja\|zh}&value={읽기}` | 읽기로 한자 찾기 |
| `/v1/search?lang=ko&hun={훈}` | 한국 훈으로 한자 찾기 |
| `/v1/sources` | 출처와 라이선스 |

```sh
curl https://<배포 주소>/v1/char/樂
```

```json
{
  "char": "樂",
  "ko": [{ "eum": "락", "dueum": ["낙"], "hun": ["즐길", "즐거울"], "sources": ["kanjidic2", "libhangul", "unihan"] }],
  "ja": { "on": [{ "value": "ガク", "sources": ["kanjidic2", "unihan"] }], "kun": [{ "value": "たのしむ", "okurigana": ["たの.しむ"] }] },
  "zh": [{ "pinyin": "lè", "primary": true }],
  "variants": [{ "char": "楽", "type": "ja_new" }]
}
```

Cloudflare Workers와 D1에 배포합니다.

```sh
python3 pipeline/export_d1.py --db build/jagyo.sqlite --out build/d1.sql
cd api && npm install
npx wrangler d1 create jagyo        # 출력된 database_id를 wrangler.toml에 넣는다
npm run seed:remote
npm run deploy
```

로컬 실행은 `npm run seed:local && npm run dev`입니다.

## 데이터 출처

| 출처 | 라이선스 |
|---|---|
| [Unihan](https://www.unicode.org/reports/tr38/) | Unicode License v3 |
| [KANJIDIC2](https://www.edrdg.org/wiki/index.php/KANJIDIC_Project) | CC BY-SA 4.0 |
| [libhangul](https://github.com/libhangul/libhangul) | BSD 3-Clause |

통합 DB는 CC BY-SA 4.0으로 배포합니다.
