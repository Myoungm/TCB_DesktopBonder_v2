"""교육용 데스크톱 TCB 개념 조립 모델 (CadQuery).

사용: python tcb_cad.py [출력폴더]
산출: tcb_assembly_<pose>.step, tcb_bom.csv, interference_report.json, render_<pose>.png

주의: 미스미 부품(BSX1202-200, BSW10, BUN10, BNFB1202S-25)은 정품 STEP 미확보 상태이므로
      카탈로그 확인값 + 근사 외형('approx')으로 그린 '대체 형상'이다. 정품 CAD로 표기하지 않는다.
"""
import sys, json, csv, math
from pathlib import Path
import cadquery as cq
import tcb_params as P

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / 'TCB_design'

def box(sx, sy, sz, cx=0., cy=0., z0=0.):
    return cq.Workplane('XY').box(sx, sy, sz, centered=(True, True, False)).translate((cx, cy, z0))

def cyl_z(d, h, cx=0., cy=0., z0=0.):
    return cq.Workplane('XY').circle(d / 2).extrude(h).translate((cx, cy, z0))

def cyl_x(d, L, x0, cy, cz):
    return cq.Workplane('YZ').circle(d / 2).extrude(L).translate((x0, cy, cz))

VENDOR_DIR = Path(__file__).resolve().parent / 'vendor'
_VCACHE = {}

def vendor_parts():
    """vendor/*.stp (미스미 정품 STEP)가 4종 모두 있으면 로드. 없으면 {} → 근사 형상 사용."""
    if _VCACHE.get('done'):
        return _VCACHE['parts']
    need = ['BSX1202-200', 'BSW10', 'BUN10', 'BNFB1202S-25']
    out = {}
    if all((VENDOR_DIR / f'{n}.stp').exists() for n in need):
        bsx = cq.importers.importStep(str(VENDOR_DIR / 'BSX1202-200.stp')).val().Solids()
        bsx = sorted(bsx, key=lambda s: -s.BoundingBox().xlen)          # [나사축, 너트]
        out = dict(screw=bsx[0], nut=bsx[1],
                   BSW10=cq.importers.importStep(str(VENDOR_DIR / 'BSW10.stp')).val(),
                   BUN10=cq.importers.importStep(str(VENDOR_DIR / 'BUN10.stp')).val(),
                   **{'BNFB1202S-25': cq.importers.importStep(str(VENDOR_DIR / 'BNFB1202S-25.stp')).val()})
    if out and (VENDOR_DIR / 'SSE2B13-245.stp').exists():
        lm = cq.importers.importStep(str(VENDOR_DIR / 'SSE2B13-245.stp')).val().Solids()
        lm = sorted(lm, key=lambda s: -s.BoundingBox().xlen)                  # [레일, 블록, 블록]
        blocks = sorted(lm[1:], key=lambda s: s.BoundingBox().xmin)
        out['lm_rail'] = lm[0]; out['lm_block'] = blocks[0]
    if out and (VENDOR_DIR / 'CPLCN20-5-8.stp').exists():
        out['coupling'] = cq.importers.importStep(str(VENDOR_DIR / 'CPLCN20-5-8.stp')).val()
    if out and (VENDOR_DIR / 'BSX0802-240.stp').exists():
        imp = lambda n: cq.importers.importStep(str(VENDOR_DIR / n)).val()
        bx = sorted(imp('BSX0802-240.stp').Solids(), key=lambda s: -s.BoundingBox().xlen)
        lmx = sorted(imp('SSE2B13-470.stp').Solids(), key=lambda s: -s.BoundingBox().xlen)
        lv = sorted(imp('C-CFJFNV10-100.stp').Solids(), key=lambda s: -s.Volume())
        out.update(x_screw=bx[0], x_nut=bx[1], BSW8=imp('BSW8.stp'), BUN8=imp('BUN8.stp'), BNFB802S=imp('BNFB802S-18.stp'),
                   cpl6=imp('CPLCN20-5-6.stp'), x_rail=lmx[0], x_block=sorted(lmx[1:], key=lambda s: s.BoundingBox().xmin)[0],
                   hfs480=imp('HFS5-2020-480.stp'), hfs520=imp('HFS5-2020-520.stp'), kq2=imp('KQ2H04-M5A.stp'), level=lv[0], level_nut=lv[1])
    if out and (VENDOR_DIR / 'C-42STM02.stp').exists():
        out['motor42'] = cq.importers.importStep(str(VENDOR_DIR / 'C-42STM02.stp')).val()   # 플랜지면 x=0, 축 −x
    _VCACHE.update(done=True, parts=out)
    return out

def place(shape, R, t):
    """R: 3×3 회전(행 우선 9개), t: 이동. 전역 = R·로컬 + t"""
    from OCP.gp import gp_Trsf
    tr = gp_Trsf()
    tr.SetValues(R[0], R[1], R[2], t[0], R[3], R[4], R[5], t[1], R[6], R[7], R[8], t[2])
    return cq.Workplane('XY').add(cq.Shape.cast(shape.moved(cq.Location(tr)).wrapped))

# 상세 형상 공통 치수 (도면과 공유)
COL_DOWELS = [(-80.0, 140.0), (80.0, 140.0)]
COL_BOLTS = [(-50.0, 125.0), (50.0, 125.0), (-50.0, 155.0), (50.0, 155.0)]
COL_RISER_Z = [177.5, 227.5, 277.5, 327.5, 377.5]
BLOCK_Z = (30.0, 90.0)                                  # 슬라이더 하단 기준 LM 블록 중심 z
SLIDER_NB_HOLES = [(-20, 6), (20, 6), (-20, -8), (20, -8)]   # 슬라이더 중심 기준 (x, dz)
MACOR_HOLES = [(-11, -6), (11, -6), (-11, 6), (11, 6)]
JACKET_X_HOLES = [(-20, 15, -12), (-15, 20, 0), (-15, 20, 12)]   # (x0, x1, y): x방향 드릴
JACKET_Y_HOLES = [(15, -20, 0), (-15, 0, 20)]                    # (x, y0, y1): y방향 드릴 (끝단 플러그)

# 부품 정의: name -> dict(shape, color, material, src, group, part_no, qty_note)
def build(zt=P.ZT_SAFE, carriage_x=0.0, optics_x=0.0):
    """zt: 툴 하단 z, carriage_x: X 캐리지 위치(0=본딩, +120=픽업), optics_x: 광학 후퇴량(0=삽입)."""
    parts = {}
    def add(name, shape, color, mat, src, group, part_no='', note=''):
        parts[name] = dict(shape=shape, color=color, mat=mat, src=src, group=group, part_no=part_no, note=note)

    B = P.BASE
    # ---- 베이스 ----
    add('base_plate', box(B['x'], B['y'], B['t'], z0=-B['t']), (0.62, 0.65, 0.70), 'Al 6061-T6', 'design', 'structure', 'TCB-ST-001', '평면도 0.02, Ra 1.6 상면')
    ribs = None
    for i in (-1, 0, 1):
        for r in (box(B['x'] - 40, B['rib_w'], B['rib_h'], cy=i * 200, z0=-B['t'] - B['rib_h']),
                  box(B['rib_w'], B['y'] - 40, B['rib_h'], cx=i * 200, z0=-B['t'] - B['rib_h'])):
            ribs = r if ribs is None else ribs.union(r)
    add('base_ribs', ribs, (0.55, 0.58, 0.63), 'Al 6061-T6', 'design', 'structure', 'TCB-ST-002', '격자 리브 3×3, 용접 대신 볼트+핀 체결')
    V0 = vendor_parts()
    for i, (sx, sy) in enumerate([(1, 1), (1, -1), (-1, 1), (-1, -1)]):
        if V0.get('level') is not None:
            zp = -5.0 - 136.0                          # 볼트 끝 z=−5 (리브+판 M10 탭), 패드 하면 z=−141
            Rv = (0, 0, -1, 0, 1, 0, 1, 0, 0)          # 로컬 x(패드→볼트) → 전역 +z
            add(f'foot_{i+1}', place(V0['level'], Rv, (sx * 240, sy * 240, zp)), (0.1, 0.1, 0.1), '강/방진고무', 'vendor', 'structure', 'C-CFJFNV10-100', '방진 레벨링 마운트 M10')
            add(f'foot_nut_{i+1}', place(V0['level_nut'], Rv, (sx * 240, sy * 240, zp - 35.0)), (0.3, 0.3, 0.3), '강', 'vendor', 'structure', 'C-CFJFNV10-100', '고정 너트 (리브 하면에 체결)')
        else:
            add(f'foot_{i+1}', cyl_z(B['foot_d'], B['foot_h'], sx * 240, sy * 240, -B['t'] - B['rib_h'] - B['foot_h']),
                (0.1, 0.1, 0.1), 'NBR 방진', 'approx', 'structure', 'TCB-ST-010', '방진 패드(시판품 등급)')

    # ---- 하부 X 축 ----
    X = P.X_AXIS
    Vx = vendor_parts()
    cx_, cy_, ct = X['carriage']
    if Vx.get('x_screw') is not None:
        az, Xs0, ry = X['axis_z'], X['screw_x0'], X['rail_y']
        Rr = (1, 0, 0, 0, 0, -1, 0, 1, 0)                     # LM: 로컬 x 길이, y 높이, z 폭
        zr = X['stack_h'] - X['rail_h']                       # 레일 하면 (라이저 상면)
        for s in (1, -1):
            nm = "R" if s > 0 else "F"
            add(f'x_riser_{nm}', box(X['rail_len'], 20, zr, cy=s * ry), (0.62, 0.65, 0.70), 'Al 6061-T6', 'design', 'x_axis', 'TCB-XA-002', f'레일 라이저 {zr:.0f} mm')
            add(f'x_rail_{nm}', place(Vx['x_rail'], Rr, (-225.0, s * ry, zr)), (0.75, 0.75, 0.78), '스테인리스', 'vendor', 'x_axis', 'SSE2B13-470', 'MISUMI 미니어처 LM 레일')
            for j in (-1, 1):
                add(f'x_block_{nm}{j}', place(Vx['x_block'], Rr, (carriage_x + j * 80 - 16.95, s * ry, zr)), (0.35, 0.40, 0.48), '스테인리스', 'vendor', 'x_axis', 'SSE2B13-470', 'LM 블록')
        Rs = (-1, 0, 0, 0, -1, 0, 0, 0, 1)                    # 볼스크류: 고정측(로컬 +x) → 전역 −x (모터 쪽)
        add('x_screw', place(Vx['x_screw'], Rs, (Xs0, 0, az)), (0.8, 0.8, 0.8), 'SCM415', 'vendor', 'x_axis', 'BSX0802-240', 'MISUMI 정밀 볼스크류 C3 Ø8 리드2')
        lx_nut = Xs0 - (carriage_x + X['nut_off'])             # 너트 중심의 나사축 로컬 x
        d = lx_nut - 30.5
        add('x_nut', place(Vx['x_nut'].moved(cq.Location(cq.Vector(d, 0, 0))), Rs, (Xs0, 0, az)), (0.55, 0.55, 0.6), 'SCM415', 'vendor', 'x_axis', 'BSX0802-240', '너트')
        xf = Xs0 - (41.5 + d)                                 # 너트 플랜지 안쪽면
        add('x_nut_bracket', place(Vx['BNFB802S'], (0, 0, -1, -1, 0, 0, 0, 1, 0), (xf + 14.0, 0, X['stack_h'] - 31.0)), (0.3, 0.3, 0.35), 'S45C', 'vendor', 'x_axis', 'BNFB802S-18', '너트 브래킷 H18')
        Rb = (-1, 0, 0, 0, 0, 1, 0, 1, 0)                     # 서포트: 로컬 y 높이 → 전역 z
        sp = X['sup_spacer']
        xw = Xs0 - 203.0 - 13.0                               # BSW8 로컬 −13면 = 나사 어깨(로컬 203)
        add('x_BSW8', place(Vx['BSW8'], Rb, (xw, 0, sp)), (0.2, 0.3, 0.6), 'S45C', 'vendor', 'x_axis', 'BSW8', '고정측 서포트')
        add('x_BUN8', place(Vx['BUN8'], Rb, (Xs0 - 4.5, 0, sp)), (0.2, 0.3, 0.6), 'S45C', 'vendor', 'x_axis', 'BUN8', '지지측 서포트')
        add('x_sup_spacers', box(26, 56, sp, cx=xw).union(box(16, 56, sp, cx=Xs0 - 4.5)), (0.62, 0.65, 0.70), 'Al 6061-T6', 'design', 'x_axis', 'TCB-XA-003', f'서포트 높이 스페이서 {sp:.0f} mm')
        xc = Xs0 - 235.0 - 26.0                               # 커플링 (나사 축단 Ø6 5 mm 삽입)
        add('x_coupling', place(Vx['cpl6'], (1, 0, 0, 0, 1, 0, 0, 0, 1), (xc, 0, az)), (0.8, 0.6, 0.2), 'Al', 'vendor', 'x_axis', 'CPLCN20-5-6', '커플링 Ø5–Ø6')
        xm = xc - 7.0                                         # 모터 플랜지면 (축 17 mm 삽입)
        add('x_motor_plate', box(6, 60, az + 25, cx=xm + 3).cut(cyl_x(23, 10, xm - 2, 0, az)), (0.62, 0.65, 0.70), 'Al 6061-T6', 'design', 'x_axis', 'TCB-XA-004', '모터 플레이트 (파일럿 Ø22 H7)')
        mot = Vx.get('motor42')
        if mot is not None:
            add('x_motor', place(mot, (-1, 0, 0, 0, 0, -1, 0, -1, 0), (xm, 0, az)), (0.15, 0.15, 0.17), '-', 'vendor', 'x_axis', 'C-42STM02', 'MISUMI 이코노미 스테핑 모터 □42 (0.4 N·m) 정품 STEP')
    else:
        for s in (1, -1):
            add(f'x_rail_{"R" if s>0 else "F"}', box(X['rail_len'], X['rail_w'], X['rail_h'], cy=s * X['rail_y']),
                (0.75, 0.75, 0.78), '베어링강', 'approx', 'x_axis', 'LM (미선정)')
        add('x_motor', cq.Workplane('YZ').rect(42, 42).extrude(45).translate((-260, 0, 21)), (0.15, 0.15, 0.17), '-', 'approx', 'x_axis', 'NEMA17 (미선정)')
    add('x_carriage', box(cx_, cy_, ct, cx=carriage_x, z0=X['stack_h']), (0.70, 0.72, 0.76), 'Al 6061-T6', 'design', 'x_axis', 'TCB-XA-001')


    # ---- UVW + 척 + 시편 ----
    U = P.UVW
    add('uvw_base', box(U['size'], U['size'], U['h'] * 0.55, cx=carriage_x, z0=P.Z_CARRIAGE_TOP), (0.30, 0.34, 0.42), '-', 'approx', 'stage', 'UVW 정렬 스테이지 (시판품 미선정)', 'U/V/W 구동부 3개 내장형 외형')
    add('uvw_table', box(U['table'], U['table'], U['h'] * 0.45, cx=carriage_x, z0=P.Z_CARRIAGE_TOP + U['h'] * 0.55), (0.45, 0.50, 0.60), '-', 'approx', 'stage', 'UVW 상판')
    C = P.CHUCK
    add('chuck_insulator', box(*C['ins'], cx=carriage_x, z0=P.Z_UVW_TOP), (0.90, 0.85, 0.65), 'PEEK 또는 MACOR', 'design', 'stage', 'TCB-SG-002', '기판 예열 열차단')
    add('vacuum_chuck', box(*C['plate'], cx=carriage_x, z0=P.Z_UVW_TOP + C['ins'][2]), (0.80, 0.55, 0.35), 'Al 6061-T6 + 필름히터', 'design', 'stage', 'TCB-SG-001', '평면도 0.005, Ra 0.4')
    add('substrate', box(P.SUBSTRATE['size'], P.SUBSTRATE['size'], P.SUBSTRATE['t'], cx=carriage_x, z0=P.Z_CHUCK_TOP), (0.15, 0.45, 0.25), 'FR-4/Si', 'design', 'work')
    # 다이 트레이
    tx = carriage_x + P.DIE_TRAY_OFFSET_X
    add('die_tray', box(60, 60, P.Z_SUB_TOP - P.Z_CARRIAGE_TOP, cx=tx, z0=P.Z_CARRIAGE_TOP), (0.25, 0.25, 0.30), 'ESD 수지', 'design', 'stage', 'TCB-SG-003')
    die_on_tool = zt <= P.ZT_SAFE + 1 and carriage_x < 60 and zt < P.ZT_MAX  # 정렬/본딩 단계: 다이는 툴에 흡착
    die_z = zt - P.DIE['t'] if die_on_tool else P.Z_SUB_TOP
    die_x = 0.0 if die_on_tool else tx
    add('die', box(P.DIE['size'], P.DIE['size'], P.DIE['t'], cx=die_x, z0=die_z), (0.20, 0.20, 0.55), 'Si', 'design', 'work')

    # ---- 컬럼 ----
    Cc = P.COLUMN
    add('column', box(Cc['x'], Cc['y'], Cc['z'], cy=Cc['y0'] + Cc['y'] / 2), (0.62, 0.65, 0.70), 'Al 6061-T6', 'design', 'structure', 'TCB-ST-003', '앞면 평면도 0.01, 베이스 직각도 0.01/100')
    G = P.GUSSET
    for s in (1, -1):
        g = (cq.Workplane('YZ').polyline([(0, 0), (G['len'], 0), (0, G['h'])]).close().extrude(G['t'])
             .translate((s * (Cc['x'] / 2 - G['t'] / 2) - G['t'] / 2, Cc['y0'] + Cc['y'], 0)))
        add(f'gusset_{"R" if s>0 else "L"}', g, (0.55, 0.58, 0.63), 'Al 6061-T6', 'design', 'structure', 'TCB-ST-004')

    # ---- Z 축 ----
    Z = P.Z_AXIS
    ay = Z['axis_y']
    for s in (1, -1):
        add(f'z_rail_{"R" if s>0 else "L"}', box(Z['rail_w'] + 8, Z['rail_stack'], Z['rail_z'][1] - Z['rail_z'][0],
            cx=s * Z['rail_x'], cy=Cc['y0'] - Z['rail_stack'] / 2, z0=Z['rail_z'][0]), (0.75, 0.75, 0.78), '베어링강+Al 라이저', 'approx', 'z_axis', 'LM 12 + 라이저 (미선정)')
    sx, sth, sz = Z['slider']
    zs0 = zt + Z['slider_z_from_tool']
    add('z_slider', box(sx, sth, sz, cy=Cc['y0'] - Z['rail_stack'] - sth / 2, z0=zs0), (0.70, 0.72, 0.76), 'Al 6061-T6', 'design', 'z_axis', 'TCB-ZA-001', '레일 체결면 평행도 0.01')
    hole = lambda d, h, z0: cyl_z(d, h, 0, ay, z0)
    z0s = Z['screw_z0']
    zc_nb = zs0 + sz / 2                              # 너트 브래킷 중심 z (슬라이더 중앙)
    V = vendor_parts()
    if V:
        # 정품 STEP (MISUMI / CADENAS PARTcommunity). 좌표 변환만 적용, 형상 무변경.
        R_ax = (0, 0, 1, 0, -1, 0, 1, 0, 0)            # 로컬 x(축)→전역 z, 로컬 y→전역 −y, 로컬 z→전역 x
        add('BSX1202_screw', place(V['screw'], R_ax, (0, ay, z0s)), (0.85, 0.85, 0.88), 'SCM', 'vendor', 'z_axis', 'BSX1202-200',
            'MISUMI 정품 STEP: 나사 Ø12 L200, 지지측 축단 Ø8, 고정측 Ø10/M10, 모터측 Ø8')
        dz_nut = zc_nb + 14 - 60.5 - z0s
        add('BSX1202_nut', place(V['nut'], R_ax, (0, ay, z0s + dz_nut)), (0.35, 0.38, 0.45), '-', 'vendor', 'z_axis', 'BSX1202-200 (너트)',
            'MISUMI 정품 STEP: 플랜지 Ø44×8, 본체 Ø25')
        add('BUN10_support', place(V['BUN10'], R_ax, (0, Cc['y0'], z0s + 6.45)), (0.20, 0.30, 0.55), '-', 'vendor', 'z_axis', 'BUN10',
            'MISUMI 정품 STEP: W70·T20·H25, 스냅링 홈 정합')
        add('BSW10_support', place(V['BSW10'], R_ax, (0, Cc['y0'], z0s + 166.7)), (0.20, 0.30, 0.55), '-', 'vendor', 'z_axis', 'BSW10',
            'MISUMI 정품 STEP: W70·T30(+로크너트)·H25, 축 단차-칼라 정합(위치 166.7 mm)')
        add('BNFB1202S_nut_bracket', place(V['BNFB1202S-25'], (-1, 0, 0, 0, -1, 0, 0, 0, 1), (0, ay + 17, zc_nb)), (0.20, 0.30, 0.55), '-', 'vendor', 'z_axis',
            'BNFB1202S-25', 'MISUMI 정품 STEP: 축심→장착면 25 mm, 두께 28')
        cz0 = z0s + 190.5
    else:
        bun = box(*Z['bun'], cy=Cc['y0'] - Z['bun'][1] / 2, z0=Z['bun_z']).cut(hole(10, 30, Z['bun_z'] - 5))
        bsw = box(*Z['bsw'], cy=Cc['y0'] - Z['bsw'][1] / 2, z0=Z['bsw_z']).cut(hole(12.5, 35, Z['bsw_z'] - 5))
        add('BUN10_support', bun, (0.20, 0.30, 0.55), '-', 'approx', 'z_axis', 'BUN10', '지지측 (catalog: 축8, H25, W70, T20)')
        add('BSW10_support', bsw, (0.20, 0.30, 0.55), '-', 'approx', 'z_axis', 'BSW10', '고정측 (catalog: 축10, H25) 외형 approx')
        screw = (cyl_z(8, 22, 0, ay, z0s).union(cyl_z(Z['screw_d'], Z['bsw_z'] - z0s - 22, 0, ay, z0s + 22))
                 .union(cyl_z(10, Z['screw_len'] - (Z['bsw_z'] - z0s), 0, ay, Z['bsw_z'])))
        add('BSX1202_screw', screw, (0.85, 0.85, 0.88), 'SCM', 'approx', 'z_axis', 'BSX1202-200', 'catalog: C3, Ø12, 리드2, L200, 예압')
        nz = zc_nb - Z['nut_bracket'][2] / 2
        nb = box(Z['nut_bracket'][0], 25 + Z['nut_bracket'][1] / 2, Z['nut_bracket'][2], cy=(ay - 25 + ay + Z['nut_bracket'][1] / 2) / 2, z0=nz).cut(hole(Z['screw_d'] + 1, 60, nz - 10))
        add('BNFB1202S_nut_bracket', nb, (0.20, 0.30, 0.55), '-', 'approx', 'z_axis', 'BNFB1202S-25', 'catalog: H25, 외형 approx (너트 포함)')
        cz0 = Z['screw_z0'] + Z['screw_len'] + 2
    if V.get('coupling') is not None:
        cz0 = z0s + 192.0                              # 나사 Ø8 축단 7.5 mm 삽입 (커플링 Ø8 보어 깊이 7.5)
        add('coupling', place(V['coupling'], (0, 0, -1, 0, -1, 0, -1, 0, 0), (0, ay, cz0 + 26)), (0.8, 0.6, 0.2), 'Al', 'vendor', 'z_axis', 'CPLCN20-5-8',
            'MISUMI 정품 STEP: Ø20×26, 보어 Ø8(나사측)/Ø5(모터측), 1 N·m')
        shaft_z0 = cz0 + 18.5
    else:
        cpl = cyl_z(20, 26, 0, ay, cz0).cut(cyl_z(8, 9.6, 0, ay, cz0 - 0.01)).cut(cyl_z(5, 16.5, 0, ay, cz0 + 9.5))
        for zz in (cz0 + 9.5, cz0 + 16.5):
            cpl = cpl.cut(box(22, 22, 0.8, cy=ay, z0=zz).cut(cyl_z(6, 1, 0, ay + 6, zz - 0.1)))
        add('coupling', cpl, (0.8, 0.6, 0.2), 'Al', 'approx', 'z_axis', 'CPLCN20-5-8 (후보)', '카탈로그 치수 Ø20×26, 슬릿 표현')
        shaft_z0 = cz0 + 10
    mz = cz0 + 34.5                                   # 모터 브래킷 상면 − 8 (C-42STM02 축 24 mm → 축 끝 = 커플링 상단 −7.5)
    add('motor_bracket', box(70, 50, 8, cy=Cc['y0'] - 25, z0=mz).cut(hole(24, 20, mz - 2)), (0.62, 0.65, 0.70), 'Al 6061-T6', 'design', 'z_axis', 'TCB-ZA-003')
    # 모터 브래킷을 컬럼에 고정하는 수직판
    add('motor_bracket_wall', box(70, 8, 24, cy=Cc['y0'] - 4, z0=mz - 24), (0.62, 0.65, 0.70), 'Al 6061-T6', 'design', 'z_axis', 'TCB-ZA-003')
    if V.get('motor42') is not None:
        add('z_motor', place(V['motor42'], (0, 0, -1, 0, 1, 0, 1, 0, 0), (0, ay, mz + 8)), (0.15, 0.15, 0.17), '-', 'vendor', 'z_axis', 'C-42STM02',
            'MISUMI 이코노미 스테핑 모터 □42 (0.4 N·m, 축 Ø5) 정품 STEP — 브레이크 없음: 정전 유지 대책 필요')
    else:
        add('z_motor_shaft', cyl_z(5, mz + 8 - shaft_z0, 0, ay, shaft_z0), (0.85, 0.85, 0.88), '-', 'approx', 'z_axis', 'NEMA17 축 Ø5')
        add('z_motor', box(*Z['motor'], cy=ay, z0=mz + 8), (0.15, 0.15, 0.17), '-', 'approx', 'z_axis', 'NEMA17 + 브레이크 (미선정)')

    # ---- 헤드 ----
    H = P.HEAD
    off = P.head_offsets()
    add('arm', box(H['arm'][0], H['arm'][1], H['arm'][2], cy=(Cc['y0'] - Z['rail_stack'] - sth) - H['arm'][1] / 2, z0=zt + off['arm']),
        (0.70, 0.72, 0.76), 'Al 6061-T6', 'design', 'head', 'TCB-HD-006')
    # arm이 슬라이더 판 하단(zt+45)보다 위(zt+60)에서 슬라이더 앞면에 체결된다
    add('compliance_flexure', box(*H['adapter'], z0=zt + off['adapter']), (0.70, 0.72, 0.76), 'SUS304', 'design', 'head', 'TCB-HD-005', '평행 판스프링 플렉셔 k≈25 N/mm (외형만 표시)')
    add('loadcell', cyl_z(H['loadcell'][0], H['loadcell'][1], z0=zt + off['loadcell']), (0.85, 0.80, 0.20), '-', 'approx', 'head', '로드셀 100 N급 (미선정)')
    jk = box(*H['jacket'], z0=zt + off['jacket'])
    add('cooling_jacket', jk, (0.30, 0.60, 0.90), 'Al 6061-T6', 'design', 'head', 'TCB-HD-004', '드릴 유로 Ø6 3패스(약 124 mm), 냉각수 1.0 L/min')
    for s in (1, -1):
        Vf = vendor_parts()
        if Vf.get('kq2') is not None:
            Rf = (0, 1, 0, 0, 0, 1, 1, 0, 0) if s > 0 else (0, -1, 0, 0, 0, 1, -1, 0, 0)
            add(f'water_fitting_{"R" if s>0 else "L"}', place(Vf['kq2'], Rf, (20 * s, 12 * s, zt + off['jacket'] + 7.5)), (0.8, 0.6, 0.2), '황동/수지', 'vendor', 'head', 'KQ2H04-M5A', 'SMC 원터치 피팅 Ø4 튜브, M5 (입구 −x / 출구 +x)')
        else:
            add(f'water_fitting_{"R" if s>0 else "L"}', cyl_x(8, 15, (20 if s > 0 else -35), 12 * s, zt + off['jacket'] + 7.5), (0.8, 0.6, 0.2), '황동', 'approx', 'head', '원터치 피팅 M5 (입구 −x / 출구 +x)')
    add('macor_insulator', box(*H['macor'], z0=zt + off['macor']), (0.96, 0.95, 0.90), 'MACOR', 'design', 'head', 'TCB-HD-003', '도면 참조')
    add('aln_heater', box(*H['heater'], z0=zt + off['heater']), (0.90, 0.35, 0.15), 'AlN', 'approx', 'head', '세라믹 펄스 히터 (시판 등급)')
    add('bond_tool', box(*H['tool'], z0=zt).cut(cyl_z(1.0, 10, z0=zt - 1)), (0.35, 0.35, 0.35), 'SiC', 'design', 'head', 'TCB-HD-001', '흡착면 평면도 0.001')

    # ---- 광학 ----
    O = P.OPTICS
    ox = optics_x
    add('optics_beam', box(*O['beam'], cx=O['beam_x0'] + O['beam'][0] / 2, cy=O['beam_y'], z0=O['beam_z0']), (0.62, 0.65, 0.70), 'Al 6061-T6', 'design', 'optics', 'TCB-OP-001')
    add('optics_beam_bracket', box(30, Cc['y0'] - O['beam_y'] + 10, 20, cx=O['beam_x0'] + 5, cy=(O['beam_y'] - 10 + Cc['y0']) / 2, z0=O['beam_z0'] + O['beam'][2]),
        (0.62, 0.65, 0.70), 'Al 6061-T6', 'design', 'optics', 'TCB-OP-002')
    zc = O['tube_zc']
    tx0 = ox + O['probe'][0] / 2 + O['relay'][0]
    cam_top = zc + O['cam'][2] / 2
    add('optics_carrier', box(90, 70, O['beam_z0'] - cam_top, cx=ox + 120, cy=15, z0=cam_top),
        (0.45, 0.50, 0.60), 'Al 6061-T6', 'design', 'optics', 'TCB-OP-003', '빔 하면 LM(미선정)')
    add('prism_probe', box(*O['probe'], cx=ox, z0=O['probe_z0']), (0.55, 0.85, 0.95), '광학유리/Al 하우징', 'approx', 'optics', '듀얼뷰 빔스플리터 프로브')
    add('relay_prism', box(*O['relay'], cx=ox + O['probe'][0] / 2 + O['relay'][0] / 2, z0=O['probe_z0']), (0.55, 0.85, 0.95), '광학유리/Al 하우징', 'approx', 'optics', '릴레이 프리즘 (프로브→렌즈 광축 상승)')
    add('telecentric_lens', cyl_x(O['tube_d'], O['tube_len'], tx0, 0, zc), (0.10, 0.10, 0.12), '-', 'approx', 'optics', '텔레센트릭 렌즈 (시판 등급)')
    add('camera', box(*O['cam'], cx=tx0 + O['tube_len'] + O['cam'][0] / 2, z0=zc - O['cam'][2] / 2), (0.20, 0.25, 0.35), '-', 'approx', 'optics', '5 MP 머신비전 카메라')
    add('coax_light', box(20, 16, 20, cx=ox + 40, cy=-23, z0=zc - 10), (0.95, 0.95, 0.50), '-', 'approx', 'optics', '동축 LED 조명')

    # ---- 안전·제어 ----
    K = P.CTRL_BOX
    add('control_box', box(K['x'], K['y'], K['z'], cx=K['x0'] + K['x'] / 2, cy=K['y0'] + K['y'] / 2), (0.25, 0.27, 0.30), 'SPCC', 'design', 'safety', 'TCB-EL-001', '드라이버·SSR·PLC/MCU·24V')
    refine(parts, add, zt, carriage_x, optics_x)
    return parts

def safe(fn, shape):
    try:
        r = fn(shape)
        r.val().BoundingBox()
        return r if r.val().isValid() else shape
    except Exception:
        return shape

def grid_pts(x0, x1, y0, y1, pitch, keep=lambda x, y: True):
    pts = []
    x = x0
    while x <= x1 + 1e-6:
        y = y0
        while y <= y1 + 1e-6:
            if keep(x, y):
                pts.append((x, y))
            y += pitch
        x += pitch
    return pts

def refine(parts, add, zt, carriage_x, optics_x):
    """자체 설계 부품 상세화: 필렛·모따기·볼트 구멍·포켓, LM 블록, 커버 프레임 등."""
    S = lambda n: parts[n]['shape']
    def setp(n, shp):
        parts[n]['shape'] = shp
    B, Cc, Z, H = P.BASE, P.COLUMN, P.Z_AXIS, P.HEAD
    # 베이스: 외곽 R8, 상면 모따기, M6 탭 그리드(50 mm 피치, 교육용 브레드보드)
    bp = safe(lambda w: w.edges('|Z').fillet(8), S('base_plate'))
    bp = safe(lambda w: w.faces('>Z').edges().chamfer(1.0), bp)
    pts = grid_pts(-250, 250, -250, 250, 50, keep=lambda x, y: y < -110 or abs(x) > 200)
    holes = None
    for (x, y) in pts:
        h = cyl_z(5.0, 12, x, y, -12)
        holes = h if holes is None else holes.union(h)
    bp = safe(lambda w: w.cut(holes), bp)
    setp('base_plate', bp)
    # 컬럼: 수직 모서리 R5, 후면 경량화 포켓, 측면 탭
    col = safe(lambda w: w.edges('|Z').fillet(5), S('column'))
    pocket = box(Cc['x'] - 50, 15, Cc['z'] - 90, cy=Cc['y0'] + Cc['y'] - 7.5, z0=60)
    col = safe(lambda w: w.cut(pocket), col)
    col = safe(lambda w: w.faces('>Z').edges().chamfer(1.5), col)
    yc = Cc['y0'] + Cc['y'] / 2
    for (x, y) in COL_DOWELS:                          # 다웰핀 Ø6 H7 (베이스 위치결정)
        col = safe(lambda w: w.cut(cyl_z(6.0, 12, x, y, 0)), col)
    for (x, y) in COL_BOLTS:                           # M8 탭 (베이스 하면에서 볼트 체결)
        col = safe(lambda w: w.cut(cyl_z(6.8, 16, x, y, 0)), col)
    for x in (-Z['rail_x'], Z['rail_x']):              # 레일 라이저 M4 탭, 피치 50
        for zz in COL_RISER_Z:
            col = safe(lambda w: w.cut(cq.Workplane('XZ').circle(1.65).extrude(-10).translate((x, Cc['y0'], zz))), col)
    setp('column', col)
    # Z LM: 라이저 + 레일 + 블록(슬라이더와 함께 이동)
    for s in (1, -1):
        n = f'z_rail_{"R" if s>0 else "L"}'
        zr0, zr1 = Z['rail_z']
        V = vendor_parts()
        if V.get('lm_rail') is not None:
            riser = box(20, 37, zr1 - zr0, cx=s * Z['rail_x'], cy=Cc['y0'] - 18.5, z0=zr0)
            setp(n, riser)
            parts[n]['mat'] = 'Al 6061-T6'; parts[n]['src'] = 'design'; parts[n]['part_no'] = 'TCB-ZA-004'; parts[n]['note'] = '레일 라이저 37 mm'
            R_ax = (0, 0, 1, 0, -1, 0, 1, 0, 0)
            add(f'z_lmrail_{"R" if s>0 else "L"}', place(V['lm_rail'], R_ax, (s * Z['rail_x'], Cc['y0'] - 37, zr0 + 10)), (0.78, 0.78, 0.80), 'SUS440C', 'vendor', 'z_axis',
                'SSE2B13-245 (레일)', 'MISUMI 정품 STEP: 레일폭 12, 높이 7.5, L245, 구멍 피치 25')
            zs0 = zt + Z['slider_z_from_tool']
            for j, zb in enumerate(BLOCK_Z):
                add(f'z_block_{"R" if s>0 else "L"}{j}', place(V['lm_block'], R_ax, (s * Z['rail_x'], Cc['y0'] - 37, zs0 + zb - 16.95)), (0.35, 0.40, 0.48), 'SUS440C', 'vendor', 'z_axis',
                    'SSE2B13-245 (블록)', 'MISUMI 정품 STEP: 블록 27×33.9, H13, 탭 M3 B20×C15')
            continue
        riser = box(20, 26, zr1 - zr0, cx=s * Z['rail_x'], cy=Cc['y0'] - 13, z0=zr0)
        rail = box(12, 8, zr1 - zr0 - 4, cx=s * Z['rail_x'], cy=Cc['y0'] - 26 - 4, z0=zr0 + 2)
        rail = safe(lambda w: w.cut(box(2, 2, zr1 - zr0, cx=s * Z['rail_x'] + 6, cy=Cc['y0'] - 30, z0=zr0)).cut(box(2, 2, zr1 - zr0, cx=s * Z['rail_x'] - 6, cy=Cc['y0'] - 30, z0=zr0)), rail)
        setp(n, riser)
        parts[n]['mat'] = 'Al 6061-T6'; parts[n]['src'] = 'design'; parts[n]['part_no'] = 'TCB-ZA-004'; parts[n]['note'] = '레일 라이저'
        add(f'z_lmrail_{"R" if s>0 else "L"}', rail, (0.78, 0.78, 0.80), '베어링강', 'approx', 'z_axis', 'LM 12 레일 (미선정)', '12 mm 미니어처 레일 등급')
        zs0 = zt + Z['slider_z_from_tool']
        for j, zb in enumerate(BLOCK_Z):
            blk = box(27, 16, 33.9, cx=s * Z['rail_x'], cy=Cc['y0'] - 34 - 8, z0=zs0 + zb - 33.9 / 2)
            blk = safe(lambda w: w.edges('|Y').chamfer(1.0), blk)
            add(f'z_block_{"R" if s>0 else "L"}{j}', blk, (0.35, 0.40, 0.48), '베어링강', 'approx', 'z_axis', 'LM 12 블록 (미선정)')
    # 슬라이더: 모따기 + 카운터보어 8개
    sl = safe(lambda w: w.edges('|Y').chamfer(2.0), S('z_slider'))
    sx, sth, sz = Z['slider']; zs0 = zt + Z['slider_z_from_tool']; ys = Cc['y0'] - Z['rail_stack'] - sth
    for s in (1, -1):
        for zb in BLOCK_Z:
            for dz in (-7.5, 7.5):
                for x in (s * Z['rail_x'] - 10, s * Z['rail_x'] + 10):
                    cb = cq.Workplane('XZ').circle(3.25).extrude(-3.3).translate((x, ys, zs0 + zb + dz)).union(
                         cq.Workplane('XZ').circle(1.7).extrude(-sth).translate((x, ys, zs0 + zb + dz)))
                    sl = safe(lambda w: w.cut(cb), sl)
    for (x, dz) in SLIDER_NB_HOLES:          # 너트 브래킷 M5 체결 (BNFB1202S-25 STEP 탭 위치)
        cb = cq.Workplane('XZ').circle(4.75).extrude(-5.5).translate((x, ys, zs0 + sz / 2 + dz)).union(
             cq.Workplane('XZ').circle(2.75).extrude(-sth).translate((x, ys, zs0 + sz / 2 + dz)))
        sl = safe(lambda w: w.cut(cb), sl)
    for x in (-20, 20):                      # 암 체결 M5 탭 (암 높이)
        sl = safe(lambda w: w.cut(cq.Workplane('XZ').circle(2.1).extrude(-12).translate((x, ys, zt + P.head_offsets()['arm'] + P.HEAD['arm'][2] / 2))), sl)
    setp('z_slider', sl)
    # 암: 수직 모서리 R6, 볼트 구멍
    arm = safe(lambda w: w.edges('|Z').fillet(6), S('arm'))
    for x in (-20, 20):
        arm = safe(lambda w: w.cut(cyl_z(6.6, P.HEAD['arm'][2] + 10, x, -15, zt + P.head_offsets()['arm'] - 5)), arm)
    setp('arm', arm)
    # 플렉셔: 평행 판스프링 슬롯
    off = P.head_offsets(); zf = zt + off['adapter']
    fl = S('compliance_flexure')
    for dz in (3.0, 6.0):
        fl = safe(lambda w: w.cut(box(42, 60, 1.2, z0=zf + dz)), fl)
    fl = safe(lambda w: w.edges('|Z').fillet(2), fl)
    setp('compliance_flexure', fl)
    # 자켓·MACOR·히터 모따기, MACOR 볼트 구멍
    jk = safe(lambda w: w.edges().chamfer(1.0), S('cooling_jacket'))
    zj = zt + off['jacket'] + 7.5
    for (x0, x1, y) in JACKET_X_HOLES:
        jk = safe(lambda w: w.cut(cyl_x(6, x1 - x0, x0, y, zj)), jk)
    for (x, y0, y1) in JACKET_Y_HOLES:
        jk = safe(lambda w: w.cut(cq.Workplane('XZ').circle(3).extrude(-(y1 - y0)).translate((x, y0, zj))), jk)
    setp('cooling_jacket', jk)
    mc = safe(lambda w: w.edges('|Z').chamfer(1.0), S('macor_insulator'))
    for (x, y) in MACOR_HOLES:
        mc = safe(lambda w: w.cut(cyl_z(3.4, 20, x, y, zt + off['macor'] - 2)), mc)
    setp('macor_insulator', mc)
    setp('aln_heater', safe(lambda w: w.edges('|Z').chamfer(0.5), S('aln_heater')))
    # 로드셀 케이블
    add('loadcell_cable', cyl_x(4, 25, 15, 0, zt + off['loadcell'] + 6), (0.1, 0.1, 0.1), '-', 'approx', 'head', '로드셀 케이블')
    # X 캐리지·척 디테일
    cr = safe(lambda w: w.edges('|Z').fillet(4), S('x_carriage'))
    setp('x_carriage', cr)
    vc = S('vacuum_chuck')
    for (x, y) in [(carriage_x + a, b) for a in (-30, -15, 0, 15, 30) for b in (-30, -15, 0, 15, 30)]:
        vc = safe(lambda w: w.cut(cyl_z(1.0, 3, x, y, P.Z_CHUCK_TOP - 1)), vc)
    setp('vacuum_chuck', vc)
    tray = S('die_tray'); tx = carriage_x + P.DIE_TRAY_OFFSET_X
    for a in (-18, 0, 18):
        for b in (-18, 0, 18):
            if (a, b) != (0, 0):
                tray = safe(lambda w: w.cut(box(11, 11, 1.0, cx=tx + a, cy=b, z0=P.Z_SUB_TOP - 1.0)), tray)
    setp('die_tray', safe(lambda w: w.edges('|Z').fillet(3), tray))
    # UVW 구동부 3개 (외측 장착)
    for k, (dx, dy, w_, d_) in enumerate([(87.5, 0, 25, 30), (0, 87.5, 30, 25), (0, -87.5, 30, 25)]):
        add(f'uvw_drive_{"UVW"[k]}', box(w_, d_, 22, cx=carriage_x + dx, cy=dy, z0=P.Z_CARRIAGE_TOP), (0.18, 0.20, 0.26), '-', 'approx', 'stage', f'UVW {"UVW"[k]}축 구동부')
    # 모터 형상 (NEMA17: 모서리 모따기 + 보스)
    if parts['z_motor']['src'] != 'vendor':
        setp('z_motor', safe(lambda w: w.edges('|Z').chamfer(4), S('z_motor')))
    if parts['x_motor']['src'] != 'vendor':
        setp('x_motor', safe(lambda w: w.edges('|X').chamfer(4), S('x_motor')))
    # 제어함: 모서리 R, 전면 통풍 슬롯
    cb_ = safe(lambda w: w.edges('|Z').fillet(4), S('control_box'))
    K = P.CTRL_BOX
    for i in range(6):
        cb_ = safe(lambda w: w.cut(box(60, 4, 3, cx=K['x0'] + K['x'] / 2, cy=K['y0'] + 1, z0=70 + i * 7)), cb_)
    setp('control_box', cb_)
    # 광학: 렌즈 포커스 링, 카메라 모서리
    O = P.OPTICS; zc = O['tube_zc']; tx0 = optics_x + O['probe'][0] / 2 + O['relay'][0]
    add('lens_ring', cyl_x(O['tube_d'] + 4, 12, tx0 + 60, 0, zc).cut(cyl_x(O['tube_d'], 14, tx0 + 59, 0, zc)), (0.25, 0.25, 0.28), '-', 'approx', 'optics', '렌즈 포커스 링')
    setp('camera', safe(lambda w: w.edges('|X').fillet(3), S('camera')))
    # 안전 커버: 20×20 프로파일 프레임 + 4 mm 폴리카보네이트 패널
    Cv = P.COVER; hp = Cv['post']; Hh = Cv['h']; e = B['x'] / 2 - hp / 2
    Vc = vendor_parts()
    if Vc.get('hfs480') is not None:
        for i, (x, y) in enumerate([(e, e), (e, -e), (-e, e), (-e, -e)]):
            add(f'cover_post_{i+1}', place(Vc['hfs480'], (0, 1, 0, 0, 0, 1, 1, 0, 0), (x, y, 0)), (0.75, 0.77, 0.80), 'Al 6063', 'vendor', 'safety', 'HFS5-2020-480', '커버 기둥')
        for i, y in enumerate((e, -e)):
            add(f'cover_beam_x{i+1}', place(Vc['hfs520'], (1, 0, 0, 0, 1, 0, 0, 0, 1), (-B['x'] / 2 + hp, y, Hh - hp / 2)), (0.75, 0.77, 0.80), 'Al 6063', 'vendor', 'safety', 'HFS5-2020-520', '커버 상부 보')
        for i, x in enumerate((e, -e)):
            add(f'cover_beam_y{i+1}', place(Vc['hfs520'], (0, -1, 0, 1, 0, 0, 0, 0, 1), (x, -B['y'] / 2 + hp, Hh - hp / 2)), (0.75, 0.77, 0.80), 'Al 6063', 'vendor', 'safety', 'HFS5-2020-520', '커버 상부 보')
    else:
        frame = None
        for (x, y) in [(e, e), (e, -e), (-e, e), (-e, -e)]:
            fpost = box(hp, hp, Hh, cx=x, cy=y)
            frame = fpost if frame is None else frame.union(fpost)
        for y in (e, -e):
            frame = frame.union(box(B['x'] - 2 * hp, hp, hp, cy=y, z0=Hh - hp))
        for x in (e, -e):
            frame = frame.union(box(hp, B['y'] - 2 * hp, hp, cx=x, z0=Hh - hp))
        add('cover_frame', frame, (0.75, 0.77, 0.80), 'Al 20×20 프로파일', 'approx', 'safety', 'HFS5-2020 등급 (미선정)', '커버 프레임')
    pc = (0.70, 0.85, 1.0)
    L_in = B['x'] - 2 * hp
    panels = {
        'cover_door_front': box(L_in, Cv['t'], Hh - hp, cy=-(B['y'] / 2 - Cv['t'] / 2)),
        'cover_back': box(L_in, Cv['t'], Hh - hp, cy=(B['y'] / 2 - Cv['t'] / 2)),
        'cover_left': box(Cv['t'], L_in, Hh - hp, cx=-(B['x'] / 2 - Cv['t'] / 2)),
        'cover_right': box(Cv['t'], L_in, Hh - hp, cx=(B['x'] / 2 - Cv['t'] / 2)),
        'cover_top': box(L_in, L_in, Cv['t'], z0=Hh - Cv['t']),
    }
    for n, shp in panels.items():
        add(n, shp, pc, 'PC 4 mm', 'design', 'safety', 'TCB-SF-001', '투명 폴리카보네이트, 전면 도어 인터록')
        parts[n]['opacity'] = 0.13
    # 전면 도어 손잡이·인터록 스위치, 비상정지 (커버 바깥 전면)
    yf = -B['y'] / 2
    add('door_handle', box(100, 12, 14, cy=yf - 6, z0=250), (0.2, 0.2, 0.22), 'Al', 'approx', 'safety', '도어 손잡이')
    add('door_interlock', box(30, 18, 20, cx=150, cy=-B['y'] / 2 + 20, z0=Hh - hp - 20), (0.95, 0.75, 0.10), '-', 'approx', 'safety', '도어 인터록 스위치 (안전 등급)')
    add('estop_box', box(50, 20, 50, cx=-220, cy=yf - 10, z0=330), (0.95, 0.80, 0.10), '-', 'approx', 'safety', '비상정지 박스')
    add('estop', cq.Workplane('XZ').circle(17).extrude(12).translate((-220, yf - 20, 355)), (0.85, 0.10, 0.10), '-', 'approx', 'safety', '비상정지 버튼 (2접점, 수동 복귀)')
    add('tower_lamp', cyl_z(20, 60, 230, 230, Hh), (0.2, 0.75, 0.3), '-', 'approx', 'safety', '상태 표시등 (가열 중 적색)')

POSES = {
    'align':  dict(zt=P.ZT_SAFE, carriage_x=0.0, optics_x=0.0),          # 광학 프로브 삽입·정렬
    'bond':   dict(zt=P.ZT_BOND, carriage_x=0.0, optics_x=P.OPTICS['stroke']),
    'pickup': dict(zt=P.ZT_BOND, carriage_x=P.X_AXIS['stroke'], optics_x=P.OPTICS['stroke']),
    'home':   dict(zt=P.ZT_MAX, carriage_x=0.0, optics_x=P.OPTICS['stroke']),
}

# 의도된 접촉(볼트 체결면 등)은 부피 0이어야 하고, 축이 구멍을 관통하는 쌍만 예외로 둔다.
ALLOWED = {frozenset(p) for p in [
    ('BSX1202_screw', 'BSW10_support'),
    ('BSX1202_screw', 'BUN10_support'), ('BSX1202_screw', 'BSW10_support'), ('BSX1202_screw', 'BNFB1202S_nut_bracket'),
    ('BSX1202_screw', 'BSX1202_nut'), ('BSX1202_screw', 'coupling'), ('z_motor_shaft', 'coupling'), ('z_motor', 'coupling'),
    ('x_screw', 'x_BSW8'), ('x_screw', 'x_BUN8'), ('x_screw', 'x_nut'), ('x_screw', 'x_coupling'), ('x_motor', 'x_coupling'), ('x_nut', 'x_nut_bracket'),
    ('water_fitting_R', 'cooling_jacket'), ('water_fitting_L', 'cooling_jacket'),
    *[(f'foot_{i}', b) for i in range(1, 5) for b in ('base_ribs', 'base_plate', f'foot_nut_{i}')],
]}   # 나사 체결부(나사산 미표현)·끼워맞춤

def to_assembly(parts):
    a = cq.Assembly(name='TCB')
    for n, p in parts.items():
        a.add(p['shape'], name=n, color=cq.Color(*p['color']))
    return a

def bbox_all(parts):
    xs, ys, zs = [], [], []
    for p in parts.values():
        b = p['shape'].val().BoundingBox()
        xs += [b.xmin, b.xmax]; ys += [b.ymin, b.ymax]; zs += [b.zmin, b.zmax]
    return dict(x=(min(xs), max(xs)), y=(min(ys), max(ys)), z=(min(zs), max(zs)))

def interference(parts, tol=1e-3):
    names = list(parts)
    solids = {n: parts[n]['shape'].val() for n in names}
    bbs = {n: solids[n].BoundingBox() for n in names}
    hits = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            A, Bb = bbs[a], bbs[b]
            if A.xmax <= Bb.xmin or Bb.xmax <= A.xmin or A.ymax <= Bb.ymin or Bb.ymax <= A.ymin or A.zmax <= Bb.zmin or Bb.zmax <= A.zmin:
                continue
            v = solids[a].intersect(solids[b]).Volume()
            if v > tol:
                hits.append(dict(a=a, b=b, volume_mm3=round(v, 3), allowed=frozenset((a, b)) in ALLOWED))
    return hits

NOTE = ('MISUMI 정품 STEP(형상 무변경): X·Z축 볼스크류·서포트·너트 브래킷·커플링·LM 가이드, 스테핑 모터, 레벨링 마운트, 프레임, 피팅. UVW·로드셀·히터·광학·안전기기는 등급 근사 외형.'
        if (VENDOR_DIR / 'BSX1202-200.stp').exists() else '개념 모델: 미스미 부품은 카탈로그 치수 + 근사 외형의 대체 형상(정품 STEP 아님).')
COVER_PARTS = ('cover_frame', 'cover_post_1', 'cover_post_2', 'cover_post_3', 'cover_post_4', 'cover_beam_x1', 'cover_beam_x2', 'cover_beam_y1', 'cover_beam_y2', 'cover_door_front', 'cover_back', 'cover_left', 'cover_right', 'cover_top', 'door_handle', 'door_interlock', 'estop_box', 'estop', 'tower_lamp')
def nocover(parts):
    return {k: v for k, v in parts.items() if k not in COVER_PARTS}

def render(parts, path, title, view='iso', zoom=1.0, focal=None, cover=False):
    from tcb_render import render_parts, save_with_title
    if not cover:
        parts = nocover(parts)
        title = title + ' (안전 커버 숨김)'
    save_with_title(render_parts(parts, view=view, zoom=zoom, focal=focal), path, title, NOTE)

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    report = dict(poses={}, footprint_limit=P.FOOTPRINT_LIMIT)
    labels = dict(align='ALIGN: 프로브 삽입, 툴 대기 높이', bond='BOND: 프로브 후퇴, 툴 접촉 높이',
                  pickup='PICKUP: 캐리지 +120 mm, 다이 트레이 위', home='HOME: Z 상한')
    for name, pose in POSES.items():
        parts = build(**pose)
        bb = bbox_all(parts)
        hits = interference(parts)
        report['poses'][name] = dict(pose=pose, bbox={k: [round(v[0], 1), round(v[1], 1)] for k, v in bb.items()},
                                     size_mm=[round(bb[k][1] - bb[k][0], 1) for k in 'xyz'],
                                     unexpected_interference=[h for h in hits if not h['allowed']],
                                     allowed_overlaps=[h for h in hits if h['allowed']])
        to_assembly(parts).save(str(OUT / f'tcb_assembly_{name}.step'))
        render(parts, OUT / f'render_{name}.png', f'교육용 데스크톱 TCB — {labels[name]}')
        print(name, report['poses'][name]['size_mm'], 'unexpected:', len(report['poses'][name]['unexpected_interference']))
    parts = build(**POSES['align'])
    render(parts, OUT / 'render_exterior.png', '외관 — 투명 PC 커버·도어 인터록·비상정지·상태등', cover=True)
    render(parts, OUT / 'render_front.png', '정면 — 관찰 개방면', view='front')
    render(parts, OUT / 'render_side.png', '측면 — C-프레임 하중 경로', view='side')
    render(parts, OUT / 'render_head_closeup.png', '헤드·광학 확대 (ALIGN 자세)', view='iso_r', zoom=3.2, focal=(20, 10, P.ZT_BOND + 53.5))
    zparts = {k: v for k, v in parts.items() if v['group'] in ('z_axis',) or k in ('column', 'gusset_R', 'gusset_L')}
    zparts = {k: v for k, v in zparts.items() if k not in ('z_slider',)}
    render(zparts, OUT / 'render_zaxis_vendor.png', 'Z축 — 미스미 정품 STEP 7종 조립 (슬라이더 숨김)', view='iso_r', zoom=2.3, focal=(0, 85, 260))
    xparts = {k: v for k, v in parts.items() if (v['group'] == 'x_axis' and k != 'x_carriage') or k in ('base_plate',) or k.startswith('foot')}
    render(xparts, OUT / 'render_xaxis_vendor.png', 'X축 — 미스미 정품 STEP 조립 (캐리지·스테이지 숨김)', view='iso', zoom=1.8, focal=(-20, 0, 10))
    pb = build(**POSES['bond'])
    render(pb, OUT / 'render_head_bond.png', '헤드 확대 (BOND 자세)', view='front', zoom=3.0, focal=(0, 0, P.ZT_BOND + 43.5))
    # 헤드 확대
    head = {k: v for k, v in parts.items() if v['group'] in ('head', 'optics', 'stage', 'work')}
    with open(OUT / 'tcb_bom.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['그룹', '부품명', '형번/도번', '재질', '형상 출처', '부피[cm3]', '질량[g](추정)', '비고'])
        dens = {'Al 6061-T6': 2.70, 'SUS304': 7.93, 'MACOR': 2.52, 'AlN': 3.26, 'SiC': 3.21}
        for n, p in parts.items():
            vol = p['shape'].val().Volume() / 1000
            m = dens.get(p['mat'])
            w.writerow([p['group'], n, p['part_no'], p['mat'], p['src'], round(vol, 2), round(vol * m, 1) if m else '', p['note']])
    report['moving_mass_z_g'] = round(sum(p['shape'].val().Volume() / 1000 * {'Al 6061-T6': 2.7, 'SUS304': 7.93, 'MACOR': 2.52, 'AlN': 3.26, 'SiC': 3.21, '베어링강': 7.8}.get(p['mat'], 7.8 if p['src'] == 'vendor' else 2.0)
                                          for n, p in parts.items() if p['group'] == 'head' or n in ('z_slider', 'BNFB1202S_nut_bracket', 'BSX1202_nut') or n.startswith('z_block')), 1)
    report['part_count'] = len(parts)
    report['note'] = '미스미 4종은 카탈로그 확인값+근사 외형으로 만든 대체 형상이다. 간섭 검사는 이 개념 형상 기준이다.'
    (OUT / 'interference_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

if __name__ == '__main__':
    main()
