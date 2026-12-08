# TCB Desktop Bonder v2 — 교육용 탁상형 열압착 본더 (중간 과제)

첨단패키징 2026-2 중간고사 대체 과제(PBL). 내부가 보이는 교육용 TC 본더를 설계하고, 계산·해석과 가상 장비(v2)로 검증했다.
실물은 만들지 않았다. 모든 수치는 계산값 또는 가상 장비의 모의 결과다.

- 발표 자료: [deck/TCB_DesktopBonder_v2_발표.pptx](deck/TCB_DesktopBonder_v2_발표.pptx) (PDF: [deck/TCB_DesktopBonder_v2_발표.pdf](deck/TCB_DesktopBonder_v2_발표.pdf))
  슬라이드는 영어, 발표 원고는 슬라이드 노트에 한국어로 들어 있다. 시연 영상(1분 5초)이 14번 슬라이드에 들어 있다.
- 후속(기말 과제): 이 장비를 디지털 트윈으로 옮겨 시험하고 HBM 적층으로 확장했다.
  https://github.com/Myoungm/TCB_DigitalTwin_v3 · 브라우저 실행 https://myoungm.github.io/TCB_DigitalTwin_v3/ (제어기 v2가 이 장비)

## 발표 자료 수정하기

슬라이드는 손으로 그린 것이 아니라 스크립트가 데이터에서 만든다. 문구·숫자를 고치려면 스크립트를 고치고 다시 생성한다.

```
python tools/make_figures.py      # analysis/·simulator/ 데이터 → deck/figs/*.png, 렌더 크롭 → deck/shots/*.png
python tools/build_deck.py        # → deck/TCB_DesktopBonder_v2_발표.pptx
python tools/to_pdf.py deck/TCB_DesktopBonder_v2_발표.pptx   # PowerPoint로 PDF (Windows)
```

필요 패키지: python-pptx, matplotlib, numpy, pillow (PDF 변환은 pywin32 + PowerPoint).
슬라이드 숫자는 `analysis/calc_results.json`, `analysis/fea3d_results.json`, `simulator/results_v2/scenario_summary.csv`에서 읽는다. 계산을 다시 돌려 JSON이 바뀌면 슬라이드 숫자도 같이 바뀐다.
PowerPoint에서 직접 고쳐도 된다. 모든 글자와 도형은 편집 가능한 개체다(그림은 deck/figs의 PNG).

## 폴더

| 폴더 | 내용 |
|---|---|
| deck/ | 발표 pptx·pdf, 발표용 영어 그림(figs), 렌더 크롭(shots) |
| report/ | 중간 보고서 docx·pdf (해커톤 형식, 플렉셔 수치 rev B 기준으로 수정) |
| tools/ | 그림·발표 자료 생성 스크립트 |
| analysis/ | 계산서(calc_report.md), 계산 결과 JSON, 3D FEA 결과, I/O 목록, 원본 그림(한국어) |
| simulator/ | 가상 장비 v2 결과: 시나리오 S1–S9 로그·요약, GUI 화면, 작동 영상 |
| design/ | BOM(97개 부품), 간섭 검사 결과, 렌더, 사진 모음, 2D 도면 4장(PDF·PNG) |
| src/ | 설계·계산·해석·시뮬레이터 원본 코드(tcb_params.py가 모든 치수·물성의 단일 출처) |

## 코드 다시 돌리기

```
cd src
python tcb_calcs.py ../analysis_new       # 압력·구동·프레임·열·정합 계산 (numpy, matplotlib)
python tcb_simulator_v2.py --verify       # 가상 장비 시나리오 9종 (헤드리스)
python tcb_simulator_v2.py                # 가상 장비 GUI (PyQt5)
```

CAD 생성(tcb_cad.py)은 cadquery가 필요하다. 미스미 정품 STEP 파일은 배포 조건 때문에 저장소에 넣지 않았다(src/vendor/ 없음). 없으면 근사 형상으로 대체된다.
`src/*.cmd`는 원래 작업 폴더의 가상환경 경로(..\work\cad-env)를 가리키므로 그대로는 실행되지 않는다.

## 중간 제출본 대비 바뀐 점

- 발표 자료를 이미지 슬라이드에서 편집 가능한 슬라이드로 다시 만들었다(영어 슬라이드 + 한국어 원고, 주장 한 문장 + 근거 한 장).
- 플렉셔 근거 수치를 보강 후(rev B) 하중 루프 강성 6,311 N/mm 기준으로 통일했다. 1 μstep당 2.7 N → 3.5 N, 열팽창 시 169 N → 218 N. 이전 값은 보강 전 강성으로 계산된 것이었다.
- 그래프를 같은 데이터에서 영어로 다시 그렸다. S1/S6 비교, 히터·계면 온도, 로드셀 온도, 횡변위, 정합 예산.
- 같은 수정을 중간 보고서(report/)에도 반영했다. 2.7 N → 3.5 N, 169 N → 218 N, 15.5 mN → 15.6 mN.
- 마지막 슬라이드에 기말 과제(디지털 트윈 v3)로 이어지는 결과를 추가했다.

## 수치 표기

[목표] 과제 KPI · [가정] 물성·부품 등급 · [계산] 스크립트 결과 · [모의] 가상 장비 출력. 실물 시험으로 검증한 값은 없다.
판정 기준(계면 ≥ 241 °C, TAL ≥ 2 s, ≤ 320 °C, 용융 중 ≤ 30 MPa)은 교육용 규칙이며 품질 규격이 아니다.
