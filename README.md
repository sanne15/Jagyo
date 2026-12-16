# 자교 (字橋, Jagyo)

자교는 한국·일본·중국의 한자 읽기를 하나로 묶은 한자 데이터베이스입니다.

- **소스 코드:** https://github.com/sanne15/Jagyo
- **이슈 제보:** https://github.com/sanne15/Jagyo/issues

제공하는 것:

- 한자별 한국 음·훈, 일본 음독·훈독·나노리, 중국 병음
- 정자·신자체·간체자 등 이체자 관계
- 부수, 획수, 각국 한자 목록(교육용 기초한자, 상용한자, 通用规范汉字 등)
- 모든 값의 출처 표기와 출처 간 불일치 리포트

API와 웹 화면은 개발 중입니다.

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

## 데이터 출처

| 출처 | 라이선스 |
|---|---|
| [Unihan](https://www.unicode.org/reports/tr38/) | Unicode License v3 |
| [KANJIDIC2](https://www.edrdg.org/wiki/index.php/KANJIDIC_Project) | CC BY-SA 4.0 |
| [libhangul](https://github.com/libhangul/libhangul) | BSD 3-Clause |

통합 DB는 CC BY-SA 4.0으로 배포합니다.
