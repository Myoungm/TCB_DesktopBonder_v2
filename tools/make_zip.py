"""중간 과제 수정본 제출 ZIP 생성.
원래 제출 ZIP과 같은 구성에서 보고서·발표 자료를 수정본으로 바꾸고, 소스·데이터를 추가한다.
입력: ../제출물 (원래 제출 폴더: 영상·도면·사진·STEP), 이 저장소
출력: ../첨단 패키징_중간 레포트_20251325_정명진_수정본.zip
사용: python tools/make_zip.py"""
import os, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORIG = ROOT.parent / "제출물"
OUT = ROOT.parent / "첨단 패키징_중간 레포트_20251325_정명진_수정본.zip"
TOP = "제출물"

GUIDE = """첨단패키징 중간고사 대체 과제 (PBL) — 교육용 데스크톱 TCB, 수정본
제출자: 정명진 (20251325)

[구성]
1_최종보고서_TCB.docx / .pdf   해커톤 형식 최종 보고서
2_발표자료_TCB.pptx / .pdf     발표 10장(약 4분 30초) + 질의응답용 숨김 슬라이드 11장, 슬라이드 영어 · 발표 한국어(노트)
                               8번 슬라이드에서 웹 가상 장비로 라이브 시연
3_작동방식_영상.mp4             가상 장비 작동 영상 (1분 5초, S1 정상 / S6 플렉셔 제거 FAULT)
4_2D도면/                       가공 도면 4장 (MACOR, 수랭 자켓, Z 슬라이더, 컬럼)
5_CAD_사진모음/                 외관·내부·부분 확대·공정 자세
6_3D_CAD_STEP/                  3D 조립 STEP 4자세 + BOM
7_소스코드_데이터/              설계·계산·해석·가상 장비 코드, 계산 결과, 시나리오 로그, 발표 생성 스크립트,
                               웹 가상 장비(app/index.html 더블클릭으로 오프라인 실행)

[처음 제출본 대비 수정한 점]
- 발표 자료를 이미지 슬라이드에서 편집 가능한 슬라이드로 다시 만듦 (영어 슬라이드 + 한국어 원고)
- 플렉셔 근거 수치를 보강 후(rev B) 하중 루프 강성 6,311 N/mm 기준으로 통일 (보고서·발표 공통)
    1 μstep당 하중 변화 2.7 N → 3.5 N, 헤드 열팽창 시 하중 169 N → 218 N, 플렉셔 적용 시 15.5 mN → 15.6 mN
    이전 값은 보강 전 강성으로 계산된 값이었음. 결론(플렉셔 필요)은 같음
- 그래프를 같은 데이터에서 다시 그림 (S1/S6 하중·계면 온도 비교 추가)
- 시나리오 표의 S4·S9 설명을 데이터에 맞게 고침
- 발표 마지막 장에 기말 과제(디지털 트윈 v3)로 이어지는 결과를 추가
- 가상 장비를 웹으로 옮김: 파이썬 원본과 같은 모델, 시나리오 9종 결과 일치 (verify/check.js)
- 보고서의 나머지 본문, 도면, CAD, 영상은 처음 제출본과 같음

[GitHub]
중간 과제(수정본): https://github.com/Myoungm/TCB_DesktopBonder_v2
웹 가상 장비:      https://myoungm.github.io/TCB_DesktopBonder_v2/
기말 과제(후속):   https://github.com/Myoungm/TCB_DigitalTwin_v3
                   https://myoungm.github.io/TCB_DigitalTwin_v3/ (브라우저에서 이 장비를 'v2'로 실행)

[수치 표기]
[목표] 과제 KPI · [가정] 물성·부품 등급 · [계산] 스크립트 결과 · [모의] 가상 장비 출력. 실물 시험으로 검증한 값은 없음.
"""

files = [
    (ROOT / "report" / "TCB_DesktopBonder_v2_보고서.docx", "1_최종보고서_TCB.docx"),
    (ROOT / "report" / "TCB_DesktopBonder_v2_보고서.pdf", "1_최종보고서_TCB.pdf"),
    (ROOT / "deck" / "TCB_DesktopBonder_v2_발표.pptx", "2_발표자료_TCB.pptx"),
    (ROOT / "deck" / "TCB_DesktopBonder_v2_발표.pdf", "2_발표자료_TCB.pdf"),
    (ORIG / "3_작동방식_영상.mp4", "3_작동방식_영상.mp4"),
]
for d in ("4_2D도면", "5_CAD_사진모음", "6_3D_CAD_STEP"):
    for p in sorted((ORIG / d).rglob("*")):
        if p.is_file(): files.append((p, p.relative_to(ORIG).as_posix()))
for d in ("src", "tools", "analysis", "simulator/results_v2", "app", "verify"):
    for p in sorted((ROOT / d).rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            files.append((p, "7_소스코드_데이터/" + p.relative_to(ROOT).as_posix()))
files.append((ROOT / "README.md", "7_소스코드_데이터/README.md"))

if OUT.exists(): OUT.unlink()
with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr(f"{TOP}/00_제출안내.txt", GUIDE.encode("utf-8"))
    for src, arc in files:
        assert src.exists(), src
        z.write(src, f"{TOP}/{arc}")
print("saved", OUT, f"{OUT.stat().st_size / 1e6:.1f} MB", len(files) + 1, "files")
