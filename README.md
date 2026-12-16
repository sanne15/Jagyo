# 자교 (字橋, Jagyo)

유니코드 한자를 넣으면 한국 음·훈, 일본 음·훈, 중국 음을 출처와 함께 돌려주는 한자 DB·API.

## 현재 상태

1단계(데이터 파이프라인)의 첫 빌드가 동작한다. API와 GUI는 아직 없다.

## 빌드

```sh
./pipeline/fetch.sh
python3 pipeline/build.py --unihan raw/unihan \
  --kanjidic raw/kanjidic/package/KANJIS.json \
  --libhangul raw/libhangul/hanja.txt --out build
```

Python 3 표준 라이브러리만 쓴다. 산출물은 `build/` 아래에 생긴다.

- `jagyo.sqlite`: 통합 DB (스키마는 `pipeline/schema.sql`)
- `REPORT.md`: 규모, 커버리지, 출처 간 불일치 요약
- `conflicts.csv`: 일부 출처에만 있는 읽기 목록 (검수 대상)

## 출처와 라이선스

| 출처 | 쓰는 내용 | 라이선스 |
|---|---|---|
| Unihan | 한국 음, 일본 음훈, 병음, 이체자, 부수·획수, 각국 한자 목록 | Unicode License v3 |
| KANJIDIC2 (EDRDG) | 일본 음훈(오쿠리가나 경계), 나노리, 학년·빈도 | CC BY-SA 4.0 |
| libhangul hanja.txt | 한국 훈음 | BSD 3-Clause |

KANJIDIC2가 동일조건변경허락(SA)이므로, 통합 DB를 배포할 때는 CC BY-SA 4.0으로 내고
세 출처를 모두 표기해야 한다. 코드의 라이선스는 별도로 정할 수 있다.

## 설계 원칙

- 모든 읽기 행은 출처(`source_id`)와 원본 필드(`field`)를 가진다. 출처 없는 값은 넣지 않는다.
- 출처끼리 다른 값은 합치지 않고 각각 보존한다. 무엇을 대표값으로 보여 줄지는 API 계층에서 정한다.
- 두음법칙 적용형(낙, 여)은 `dueum_of`에 본음(락, 녀)을 적는다. 규칙으로 추정한 값이다.

## 알려진 문제

- KANJIDIC2는 임시로 npm 변환본을 쓴다. 공식 XML 파서로 바꿔야 한다.
- 한국 훈은 약 7천 자뿐이다. 교육용 1,800자 중 훈이 없는 8자는 대부분 코드포인트가
  다른 이체자(強/强, 絕/絶 등)라서, API에서 이체자 폴백이 필요하다.
- libhangul의 훈음은 검수 전이다.
