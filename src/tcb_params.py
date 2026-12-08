"""교육용 데스크톱 TCB 공통 파라미터 (CAD · 계산 · 시뮬레이터가 같은 값을 공유).

좌표계: x = 좌우(오른쪽 +), y = 앞뒤(뒤쪽 +, 컬럼이 있는 쪽), z = 위(+). 원점 = 베이스 상면 중앙.
단위: mm, N, s, °C.

출처 구분 (SRC):
  'catalog'  : 미스미 웹 카탈로그/선정 기록에서 확인한 값 (selection_status.md)
  'approx'   : 정품 CAD 미확보로 일반 치수를 가정한 근사 외형 — 정품 STEP 대조 필요
  'design'   : 본 프로젝트에서 정한 설계값
  'assumed'  : 물성/모델 가정값
"""

# ---------------- 전체 ----------------
FOOTPRINT_LIMIT = (600.0, 600.0)          # design: 과제 KPI
BASE = dict(x=560.0, y=560.0, t=20.0, rib_w=20.0, rib_h=40.0, foot_d=40.0, foot_h=30.0)  # design, Al 6061-T6

# ---------------- 하부 X 이송축 (픽업 위치 ↔ 본딩 위치) ----------------
X_AXIS = dict(rail_y=60.0, rail_w=12.0, rail_h=13.0, rail_len=470.0,      # catalog: SSE2B13-470 (레일+블록 높이 13)
              block_w=27.0, block_l=33.9, stack_h=40.0,                   # stack_h = 나사축 22 + BNFB802S-18 H18
              axis_z=22.0, sup_spacer=5.0,                                # design: BSW8/BUN8 중심높이 17 + 스페이서 5
              screw_x0=121.0, nut_off=-30.0,                              # design: BSX0802-240 배치, 너트 = 캐리지 중심 −30
              carriage=(280.0, 180.0, 15.0),                              # design
              stroke=120.0)                                               # design: 0 = 본딩, +120 = 픽업
DIE_TRAY_OFFSET_X = -120.0               # design: 캐리지 기준 다이 트레이 위치 → 캐리지 +120 이동 시 헤드 아래
UVW = dict(size=150.0, h=40.0, table=120.0)        # approx: 상용 UVW 정렬 스테이지 외형 등급
CHUCK = dict(ins=(100.0, 100.0, 6.0), plate=(100.0, 100.0, 10.0))   # design: 단열(PEEK/세라믹) + 진공·예열 척

# Z 스택 높이 (베이스 상면 기준)
Z_CARRIAGE_TOP = X_AXIS['stack_h'] + X_AXIS['carriage'][2]          # 39
Z_UVW_TOP = Z_CARRIAGE_TOP + UVW['h']                               # 79
Z_CHUCK_TOP = Z_UVW_TOP + CHUCK['ins'][2] + CHUCK['plate'][2]       # 95
SUBSTRATE = dict(size=30.0, t=1.0)                                  # design: 교육용 시편
Z_SUB_TOP = Z_CHUCK_TOP + SUBSTRATE['t']                            # 96
DIE = dict(size=10.0, t=0.5)                                        # design: 10×10 mm 시험 다이
BUMP = dict(n=400, d=0.05)                                          # design: Ø50 μm × 400개 (교육용 가정)

# ---------------- 본딩 헤드 스택 (툴 하단 zt 기준 상대 높이) ----------------
HEAD = dict(
    tool=(10.0, 10.0, 6.0),        # design: SiC/세라믹 본딩 툴(진공 콜렛)
    heater=(20.0, 20.0, 5.0),      # design: AlN 세라믹 펄스 히터
    macor=(30.0, 30.0, 12.0),      # design: MACOR 단열 스페이서
    jacket=(40.0, 40.0, 15.0),     # design: 수랭 자켓(Al 6061 또는 Cu)
    loadcell=(30.0, 12.0),         # approx: 버튼형 압축 로드셀 Ø30×12, 정격 100 N급
    adapter=(50.0, 50.0, 10.0),    # design: 컴플라이언스 플렉셔(평행 판스프링) 외형 — 하중 분해능 확보용
    arm=(60.0, 75.0, 30.0),        # design rev B: 슬라이더→헤드 수평 암 (x폭, y길이, 두께 15→30: 하중 횡변위 저감)
)
HEAD_STACK = ['tool', 'heater', 'macor', 'jacket', 'loadcell', 'adapter', 'arm']

def head_offsets():
    """각 헤드 부품의 하단 z (툴 하단 = 0)."""
    z, out = 0.0, {}
    for k in HEAD_STACK:
        out[k] = z
        z += HEAD[k][2] if k != 'loadcell' else HEAD[k][1]
    out['top'] = z
    return out

# Z 위치(툴 하단 절대 z)
ZT_BOND = Z_SUB_TOP + DIE['t']        # 96.5: 다이 하면이 기판에 닿는 높이
ZT_SAFE = ZT_BOND + 18.5              # design rev B: 광학 프로브 상면 위 4 mm 대기 높이 (rev A는 +38.5)
ZT_MAX = 170.0                        # design: 정비 상한 (볼스크류 나사부·BSW10 간격으로 제한)

# ---------------- 컬럼 · Z축 ----------------
COLUMN = dict(x=200.0, y=60.0, z=400.0, y0=110.0)          # design: 컬럼 앞면 y=110, Al 6061-T6
GUSSET = dict(t=15.0, len=90.0, h=200.0)                   # design: 컬럼 후면 보강 리브
Z_AXIS = dict(
    screw_d=12.0, lead=2.0, screw_len=200.0,               # catalog: BSX1202-200 (C3, 예압)
    axis_y=85.0,                                           # design: 컬럼면(110) − 서포트 중심높이 25
    support_h=25.0,                                        # catalog: BSW10/BUN10 중심높이 25
    bsw=(60.0, 43.0, 25.0),                                # approx 외형 (x, y, z)
    bun=(70.0, 43.0, 20.0),                                # catalog 폭70·두께20, 높이 approx
    nut_bracket=(50.0, 35.0, 40.0),                        # catalog H=25 (BNFB1202S-25), 나머지 approx
    rail_x=55.0, rail_stack=50.0, rail_w=12.0,             # design/approx: 라이저 + 12 mm 미니어처 LM
    rail_z=(152.5, 397.5),                                 # SSE2B13-245 레일 길이 245 (vendor)
    slider=(140.0, 20.0, 120.0),                           # design rev B: 슬라이더 판 (x, y두께 15→20, z높이)
    slider_z_from_tool=45.0,                               # design: 슬라이더 하단 = zt + 45
    bun_z=155.0, bsw_z=330.0,                              # design: 서포트 하단 z
    screw_z0=157.0,
    motor=(42.0, 42.0, 48.0),                              # approx: NEMA17 스테핑 모터
    motor_steps=200, microstep=16,                         # design
)

# ---------------- 광학 (듀얼 뷰 프리즘 + 텔레센트릭 + 동축 조명) ----------------
OPTICS = dict(
    probe=(24.0, 24.0, 10.0),      # approx rev B: 박형 듀얼뷰 프리즘 프로브 (x, y, z 30→10)
    relay=(10.0, 24.0, 20.0),      # approx rev B: 프로브→렌즈 릴레이 프리즘 (x, y, z)
    tube_zc=Z_SUB_TOP + 20.0,      # design: 렌즈·카메라 광축 높이 (기판 위 20 mm)
    probe_z0=Z_SUB_TOP + 5.0,      # design: 하면 z (기판 위 5 mm)
    tube_d=30.0, tube_len=110.0,   # approx: 텔레센트릭 렌즈 경통
    cam=(40.0, 40.0, 40.0),        # approx: 머신비전 카메라 바디
    stroke=100.0,                  # design rev B: 삽입(0) ↔ 후퇴(+100) (릴레이 프리즘만큼 단축)
    beam=(190.0, 20.0, 20.0), beam_x0=80.0, beam_y=40.0, beam_z0=Z_SUB_TOP + 64.0,   # design: 광학 이송 빔
    px_um=2.0,                     # assumed: 물체면 픽셀 크기(2 μm/px, 0.5× 텔레센트릭 + 1 μm 셀 등급)
    fov_px=(2448, 2048),           # assumed: 5 MP 카메라
)

# ---------------- 안전 · 기타 ----------------
COVER = dict(t=4.0, h=480.0, post=20.0)   # design: 20×20 알루미늄 프로파일 + 4 mm 폴리카보네이트(인터록 도어)
CTRL_BOX = dict(x=150.0, y=85.0, z=120.0, x0=100.0, y0=185.0)   # design

# ---------------- 물성 (assumed, 일반 핸드북 값) ----------------
MAT = {
    'Al6061':  dict(E=68.9e3, rho=2.70e-6, k=167.0, cte=23.6e-6, cp=896.0),   # E[MPa], rho[kg/mm3], k[W/mK], cp[J/kgK]
    'MACOR':   dict(E=66.9e3, rho=2.52e-6, k=1.46,  cte=9.3e-6,  cp=790.0),
    'AlN':     dict(E=320e3,  rho=3.26e-6, k=170.0, cte=4.5e-6,  cp=740.0),
    'SiC':     dict(E=410e3,  rho=3.21e-6, k=120.0, cte=4.0e-6,  cp=750.0),
    'SUS304':  dict(E=193e3,  rho=7.93e-6, k=16.2,  cte=17.3e-6, cp=500.0),
    'Cu':      dict(E=117e3,  rho=8.96e-6, k=390.0, cte=16.5e-6, cp=385.0),
}

def footprint():
    """설치 풋프린트(베이스 외곽) — 커버 포함."""
    return BASE['x'], BASE['y'] + 20.0   # 커버는 베이스 위, 전면 비상정지 박스 20 mm 돌출

# ---------------- 하중 경로 · 공정 (design / assumed) ----------------
FORCE = dict(
    k_flex=25.0,          # design: 컴플라이언스 플렉셔 강성 [N/mm] → 50 N에서 2 mm 처짐
    k_loadcell=50e3,      # assumed: 버튼형 로드셀 강성 [N/mm] (50 N/μm 등급)
    k_stage=20e3,         # assumed: UVW 스테이지 수직 강성 [N/mm]
    k_xblock=100e3,       # assumed: X LM 블록 4개 합성 수직 강성 [N/mm]
    k_nut=150e3,          # assumed: 예압 너트 축방향 강성 [N/mm]
    contact_detect=0.3,   # design: 접촉 판정 하중 [N]
    lc_noise=0.02,        # assumed: 로드셀 잡음 1σ [N]
    lc_bits=16, lc_range=100.0,   # assumed: ADC 16 bit, 정격 100 N
)
PROCESS = dict(
    chuck_T=150.0,        # design: 기판 예열 온도 [°C]
    T_melt=221.0,         # 문헌: Sn-3.5Ag 공정 융점
    substrate='유기 기판(FR-4/BT) 1 mm', k_sub=0.3,   # assumed [W/mK]
    cte_sub=16e-6, cte_die=2.6e-6,                   # assumed
)
