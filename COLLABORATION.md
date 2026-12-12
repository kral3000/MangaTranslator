# 개발 참고 사항

- 실제 설정 경로는 `ui/settings_path.py`의 `CONFIG_FILE`이다. Windows에서는 `%LOCALAPPDATA%\MangaTranslator\config.json`을 쓴다. `config.public.json`은 배포용이다.
- 필요한 설정 키만 확인한다. 사용자가 설정 수정을 요청하면 실행 중인 앱이 값을 덮어쓰지 않도록 하고 변경 전 백업을 남긴다.
- 식자 문제는 [진단표](./무추론%20투스탭%20번역기에%20대한%20기능%20업데이트%20대작전.md)에서 증상과 관련된 단계부터 확인한다. 편집기 디자인은 [DESIGN.md](./DESIGN.md)를 참고한다.

## 과거 작업 기록

- 2026-08-08 (Claude): BN/BE 판정 단서를 지침에 추가. 패널을 가로지르는 큰 외침(「お任せあ〜〜れ〜〜〜」)이 BN으로 분류돼 BN 상한(28→스케일 후 31)에 걸려 작게 렌더링되던 문제. **폰트 크기 로직 문제가 아니다** — 시스템은 원문 글자 크기를 측정하지 않고 "상자에 맞추되 태그 상한을 넘지 않기"만 한다. 따라서 상한이 낮은 태그로 잘못 분류되면 작게 나온다. BN 상한을 올리는 대신(가장 흔한 태그라 부작용 범위가 넓음) 분류를 고침. BE 정의를 추상 표현에서 이미지로 확인 가능한 비교 단서(같은 페이지의 다른 대사보다 글자가 크거나 굵음/말풍선이 과대하거나 뾰족함/패널 대부분을 차지함/장음 늘임)로 교체하고, "얌전한 말투라도 크게 그려졌으면 BE"를 명시. BN 정의에도 "페이지의 통상 레터링 크기"를 추가해 기준점을 줌. 코드 변경 없음. 변경 파일: 설정 2개 (`.bak_before_be_rule` 백업 있음).
  - 재분류돼도 세로쓰기가 유지되는지 확인함(BE도 비율 기준 3.0이라 4.26에서 세로). 회귀 검사 14건 통과 유지.
  - 미검증: LLM이 실제로 BE로 분류하는지는 해당 페이지 재실행 필요.

- 2026-08-08 (Claude): 세로쓰기 판정을 태그별 설정으로 전환 + 회귀 검사 도입.
  - **문제**: 기둥형 대사 말풍선(180×767, 비율 4.26)이 가로로 나와 위쪽에 몰리고 아래가 텅 빔. 반대로 짧은 대사는 세로로 가서 어색함.
  - **원인 1**: `AUTO_VERTICAL_MIN_ASPECT_RATIO`(1.7)가 전역 상수라 대사와 효과음을 못 가름. 중간 비율(1.7~3.0)에서 대사는 가로를, 효과음은 세로를 원하는데 상수 하나로는 불가능.
  - **원인 2**: `AUTO_VERTICAL_MAX_WORDS = 1`. 띄어쓰기 없는 일본어 기준 값인데 출력은 한국어라, 띄어쓰기가 있는 거의 모든 번역문이 세로쓰기에서 배제되고 있었음 → 3으로 수정.
  - **해결**: 태그 스타일에 `세로쓰기 최소 비율` 컬럼 추가(대사 3.0 / 나머지 1.7). 설정 안 한 태그는 기존 1.7이 기본값이라 동작 불변.
  - **회귀 검사**: `regression/` 신설. 실제 세션 파일에서 뽑은 14개 케이스(`resolved_orientation` 기준)를 고정하고 실제 판정 함수를 호출해 검사. `runtime\python.exe regression\check_vertical_orientation.py`. 변경 전 실패 1건 → 변경 후 0건, 효과음 회귀 없음 확인.
  - **주의**: 스크립트 초안이 JSON을 직접 읽는 지름길을 쓰는 바람에 `ui_models.py`의 매핑 누락 버그를 못 잡았음. 실제 매핑 경로(`map_ui_to_backend_config` → `_apply_tag_style_overrides`)를 타도록 고쳤고, 매핑을 일부러 되돌려 실패가 잡히는지까지 확인함. **앞으로 이 검사에 지름길을 넣지 말 것.**
  - 미확인 1건: `진짜냐!!!` (BE, 비율 2.77)이 세로→가로로 바뀜. 사용자 판단 필요.
  - 변경 파일: `core/config.py`, `core/tag_styles.py`, `core/pipeline.py`, `core/text/text_renderer.py`, `ui/ui_models.py`, `ui/layout.py`(테이블 컬럼 9칸), 설정 2개, `regression/` 신설. (`.bak_before_vertical_policy` 백업 있음)

- 2026-08-07 (Claude): 글꼴 선택창에 개별 글꼴 **파일**도 노출. 기존에는 `fonts/` 하위 **폴더**만 선택 가능해서, 특정 굵기(예: Bold)로 렌더링하려면 파일 하나만 든 폴더를 따로 만들어야 했음(`OE` 태그의 `Hahmlet`이 그 사례). 백엔드 `find_font_variants()`는 원래 파일 경로도 받게 돼 있어서(`font_manager.py:337`) 선택지 노출과 폴더 전제 검증만 손보면 됐음. 선택값은 `<팩>/<파일>` 상대 경로라 기존 폴더 값과 저장 형식이 호환됨(마이그레이션 불필요). 선택지 26 → 75개. 변경 파일: `ui/utils.py`(선택지 열거 + `validate_font_directory`), `core/validation.py`, `core/editor_session.py` (`.bak_before_fontfile_choices` 백업 있음).
  - 검증: 폴더/TTF/OTF 선택 각각 `validate_core_inputs` 통과 + `render_text_skia` 실제 렌더 성공, 없는 경로는 여전히 `FileNotFoundError`로 차단됨. 폴더 선택은 굵기 자동 감지(강조 `**...**`용)라 파일 선택과 용도가 달라 둘 다 남겨둠.

- 2026-08-07 (Claude): 일본어 방점(傍点) 강조 처리. 모델이 방점을 정확히 감지하는데 표현 통로가 없어 `·`를 본문에 삽입하던 문제(세로쓰기에서 점이 독립 글자 칸을 차지해 글자 수가 배로 늘고 폰트가 작아짐). 렌더러의 `**...**` 인라인 강조 + `emphasis_font_dir`는 이미 구현돼 있었으나 프롬프트가 마커 존재를 안 알려주고 `emphasis_font_pack`도 비어 있어 통로 전체가 잠들어 있었음. `emphasis_font_pack`을 `Nanum_Gothic`(bold 슬롯이 ExtraBold로 잡힘)으로 설정하고, 지침에 방점→`**...**` 규칙을 6번 섹션으로 추가. 코드 변경 없음. 변경 파일: 라이브 `%LOCALAPPDATA%\MangaTranslator\config.json`, `config.public.json` (`.bak_before_emphasis` 백업 있음).
  - 68페이지 실측 검증 완료: 방점 있는 `히·나·양!!!!`→`**히나**!!!!`, `...히·나·?`→`...**히나**?`, 방점 **없는** `히나`엔 별표 안 붙음(오탐 없음). 세션 파일에서 두 강조 항목 모두 `emphasis_font_dir` 적용 확인.
  - 후속: 말풍선 밖(OSB) 태그는 `outside_text_osb_emphasis_font_pack`이라는 별도 설정을 쓰는데 비어 있어서 강조가 무시되고 있었음(`placeholders.py:110`). 같은 값(`Nanum_Gothic`)으로 설정. 백업 `.bak_before_osb_emphasis`. OSB 방점은 아직 실측 미검증.

- 2026-08-06 (Claude): `core/pipeline.py`의 `detect_panels()` 중복 호출 제거. 패널 정렬 사용 시 이미지 1장당 `detect_panels()`가 두 번(사전 정렬용 + 최종 정렬용) 호출되던 것을, 첫 호출 결과(`_panels_detected_early`)를 재사용하도록 수정. `ENABLE_COMPONENT_ORDER_DEBUG` 디버그 경로는 건드리지 않음(그쪽은 여전히 별도로 재탐지). 변경 파일: `core/pipeline.py`.

## 커밋 규칙

커밋 메시지에 작업 에이전트를 명시하는 규칙은 [`CLAUDE.md`](./CLAUDE.md)/[`AGENTS.md`](./AGENTS.md)에 있다.
