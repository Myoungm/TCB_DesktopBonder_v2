"""교육용 TCB 공학 계산서 (수계산 + 간이 FEM).

사용: python tcb_calcs.py [출력폴더]
산출: calc_results.json, calc_report.md, fig_*.png

구분: [목표] 과제 KPI / [가정] 물성·부품 등급 가정 / [계산] 본 스크립트 결과.
모든 결과는 개념 설계 단계의 해석이며 실물 시험 검증이 아니다.
간이 FEM = 2D 평면 프레임(빔) 모델 + 1D 열전달 모델. 3D 솔리드 FEA를 대체하지 않는다.
"""
import sys, json, math
from pathlib import Path
import numpy as np
import tcb_params as P

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / 'TCB_design'
SIGMA = 5.670e-8
R = {}          # 결과 dict
MD = []         # 보고서 markdown 줄

def series(*ks):
    return 1.0 / sum(1.0 / k for k in ks)

REVA = dict(arm_t=15.0, slider_t=15.0, travel_mm=38.5, guide_um=0.4, uvw_um=0.3, dual_um=0.3, thermal_um=0.4)   # rev A(초기 설계) 기준값
REVB = dict(uvw_um=0.15, dual_um=0.15, thermal_um=0.25)                                                      # rev B 대책 후 [가정]

def plt_setup():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    names = {f.name for f in font_manager.fontManager.ttflist}
    plt.rcParams['font.family'] = [n for n in ('Malgun Gothic', 'Noto Sans CJK JP', 'DejaVu Sans') if n in names]
    plt.rcParams['axes.unicode_minus'] = False
    return plt

# =====================================================================
# 1. 하중 ↔ 압력
# =====================================================================
def calc_pressure():
    A_bump = P.BUMP['n'] * math.pi * P.BUMP['d'] ** 2 / 4          # mm²
    A_die = P.DIE['size'] ** 2
    rows = []
    for F in (1, 5, 10, 20, 50):
        rows.append(dict(F_N=F, bump_MPa=F / A_bump, die_avg_MPa=F / A_die, per_bump_mN=F / P.BUMP['n'] * 1e3))
    R['pressure'] = dict(A_bump_mm2=A_bump, A_die_mm2=A_die, rows=rows)
    MD.append('## 1. 하중[N]과 압력[MPa]의 구분\n')
    MD.append(f"[가정] 시험 다이 {P.DIE['size']:.0f}×{P.DIE['size']:.0f} mm, 범프 Ø{P.BUMP['d']*1000:.0f} μm × {P.BUMP['n']}개 → 범프 총 접촉면적 {A_bump:.3f} mm².\n")
    MD.append('| 하중 F [N] | 범프 평균 압력 [MPa] | 다이 면적 평균 [MPa] | 범프당 하중 [mN] |\n|---:|---:|---:|---:|')
    for r in rows:
        MD.append(f"| {r['F_N']} | {r['bump_MPa']:.1f} | {r['die_avg_MPa']:.2f} | {r['per_bump_mN']:.1f} |")
    MD.append('\n같은 50 N이라도 범프 수·지름에 따라 압력이 수십 배 달라진다. 따라서 장비 사양은 **하중 범위(1~50 N)**로, 공정 조건은 **범프 압력**으로 따로 관리한다. GUI에서 범프 수와 지름을 바꾸면 압력이 다시 계산된다.\n')

# =====================================================================
# 2. Z축 구동: 토크, 분해능, 위험속도, 하중 분해능 ↔ 컴플라이언스
# =====================================================================
def calc_z_drive(moving_mass_kg):
    Z, F = P.Z_AXIS, P.FORCE
    lead = Z['lead'] / 1000                      # m
    eta = 0.90                                   # [가정] 볼스크류 정효율
    g = 9.81
    F_bond = 50.0
    F_grav = moving_mass_kg * g                  # 하강 시 중력은 하중 방향 (보조), 상승 시 부하
    v_rapid, a_rapid = 0.020, 0.2                # [설계] 급이송 20 mm/s, 0.2 m/s²
    J_screw = math.pi * 7850 * (0.012) ** 4 * Z['screw_len'] / 1000 / 32
    J_rotor = 54e-7                              # [가정] NEMA17 회전자 관성 54 g·cm²
    J_coup = 3e-7
    J_load = moving_mass_kg * (lead / (2 * math.pi)) ** 2
    J_tot = J_screw + J_rotor + J_coup + J_load
    omega_dot = a_rapid / lead * 2 * math.pi
    T_preload = 0.02                             # [가정] 예압 너트 동토크 0.02 N·m (카탈로그 값으로 교체 필요)
    T_bond = F_bond * lead / (2 * math.pi * eta)
    T_lift = (F_grav + 5.0) * lead / (2 * math.pi * eta)     # +5 N 케이블/씰 저항 [가정]
    T_acc = J_tot * omega_dot
    T_req = max(T_bond, T_lift) + T_preload + T_acc
    rpm = v_rapid / lead * 60
    T_motor_avail = 0.25                         # [가정] NEMA17(0.4 N·m 유지) 600 rpm 풀아웃 토크
    SF = T_motor_avail / T_req
    steps = Z['motor_steps'] * Z['microstep']
    res_um = Z['lead'] / steps * 1000
    # 위험속도 (고정-지지)
    d_root = 10.2e-3                             # [가정] 골지름
    L = 0.185
    n_c = 15.1 * d_root / L ** 2 * 1e7 * 1e-3 * 1000 / 1000   # 식: f·dr/L²·10^7 (dr, L in mm) → 아래에서 mm로 재계산
    n_c = 15.1 * (d_root * 1000) / (L * 1000) ** 2 * 1e7
    # 하중 분해능: 1 마이크로스텝 이동 시 하중 변화 = k_eff × 분해능
    k_struct = R.get('frame', {}).get('k_loop_rigid_head_N_per_mm', 5000.0)
    k_no_flex = series(k_struct, F['k_loadcell'])
    k_eff = series(F['k_flex'], k_struct, F['k_loadcell'])
    dF_noflex = k_no_flex * res_um / 1000
    dF_flex = k_eff * res_um / 1000
    R['z_drive'] = dict(eta=eta, moving_mass_kg=moving_mass_kg, T_bond_Nm=T_bond, T_lift_Nm=T_lift, T_preload_Nm=T_preload,
                        T_acc_Nm=T_acc, J_total_kgm2=J_tot, T_required_Nm=T_req, rpm_rapid=rpm, T_motor_avail_Nm=T_motor_avail,
                        safety_factor=SF, res_um_per_microstep=res_um, critical_speed_rpm=n_c,
                        k_struct_N_per_mm=k_struct, k_eff_no_flex=k_no_flex, k_eff_with_flex=k_eff,
                        dF_per_ustep_no_flex_N=dF_noflex, dF_per_ustep_with_flex_N=dF_flex,
                        travel_for_50N_with_flex_mm=50 / k_eff, fullstep_freq_at_4mm_s=4 / (Z['lead'] / Z['motor_steps']),
                        fullstep_freq_at_0p5mm_s=0.5 / (Z['lead'] / Z['motor_steps']))
    MD.append('## 2. Z축 구동부 (BSX1202-200 + NEMA17)\n')
    MD.append(f"[가정] 정효율 η={eta}, Z 가동부 질량 {moving_mass_kg:.2f} kg(CAD 부피×밀도), 예압 토크 {T_preload} N·m(카탈로그 값으로 교체 필요), 급이송 20 mm/s·0.2 m/s².\n")
    MD.append('| 항목 | 값 |\n|---|---:|')
    MD.append(f'| 본딩 50 N 유지 토크 F·l/(2πη) | {T_bond*1000:.1f} mN·m |')
    MD.append(f'| 상승(자중+저항) 토크 | {T_lift*1000:.1f} mN·m |')
    MD.append(f'| 가속 토크 (J_total={J_tot*1e7:.1f} g·cm²) | {T_acc*1000:.2f} mN·m |')
    MD.append(f'| 필요 토크 합계 | **{T_req*1000:.1f} mN·m** |')
    MD.append(f'| 600 rpm 가용 토크 [가정] / 안전율 | {T_motor_avail*1000:.0f} mN·m / **{SF:.1f}** |')
    MD.append(f'| 위치 분해능 (리드 2 mm, 200 step × 16 μstep) | {res_um:.3f} μm/μstep |')
    MD.append(f'| 위험속도 (고정-지지, dr≈10.2 mm, L≈185 mm) | {n_c:,.0f} rpm ≫ {rpm:.0f} rpm |')
    MD.append('\n**하중 분해능과 컴플라이언스 (핵심 설계 판단)**\n')
    MD.append(f"스텝 모터로 위치를 움직여 하중을 만들면, 1 μstep 이동당 하중 변화는 k_eff × {res_um:.3f} μm이다.\n")
    MD.append(f"- 플렉셔 없이 강한 루프(k≈{k_no_flex:,.0f} N/mm): 1 μstep당 **{dF_noflex:.2f} N** → 1 N 하한 제어 불가")
    MD.append(f"- 플렉셔 k={F['k_flex']} N/mm 직렬 삽입(k_eff≈{k_eff:.1f} N/mm): 1 μstep당 **{dF_flex*1000:.1f} mN**, 50 N에 필요한 압입 {50/k_eff:.2f} mm")
    MD.append('\n→ 로드셀과 헤드 사이에 평행 판스프링 플렉셔를 둔다. 플렉셔는 접촉 충격 완화와 열팽창 흡수 역할도 한다. 대안은 VCM 직접 힘 구동(PDF p5 픽앤플레이스 사례)이다.\n')

# =====================================================================
# 3. 2D 프레임 FEM (y-z 평면): 하중 루프 강성, 정렬 이동, 고유진동수
# =====================================================================
class Frame2D:
    def __init__(self):
        self.nodes, self.els, self.springs, self.masses = [], [], [], {}
    def node(self, y, z, name=None):
        self.nodes.append((y, z, name)); return len(self.nodes) - 1
    def beam(self, a, b, EA, EI, rhoA=0.0):
        self.els.append((a, b, EA, EI, rhoA))
    def spring(self, a, b, dof, k):        # dof: 0=uy, 1=uz, 2=rx; b=None → ground
        self.springs.append((a, b, dof, k))
    def mass(self, n, m):
        self.masses[n] = self.masses.get(n, 0.0) + m
    def assemble(self):
        N = 3 * len(self.nodes)
        K = np.zeros((N, N)); M = np.zeros(N)
        for a, b, EA, EI, rhoA in self.els:
            (ya, za, _), (yb, zb, _) = self.nodes[a], self.nodes[b]
            L = math.hypot(yb - ya, zb - za); c, s = (yb - ya) / L, (zb - za) / L
            k = np.zeros((6, 6))
            k[[0, 3], [0, 3]] = EA / L; k[0, 3] = k[3, 0] = -EA / L
            bb = EI / L ** 3 * np.array([[12, 6 * L, -12, 6 * L], [6 * L, 4 * L * L, -6 * L, 2 * L * L], [-12, -6 * L, 12, -6 * L], [6 * L, 2 * L * L, -6 * L, 4 * L * L]])
            idx = [1, 2, 4, 5]
            for i in range(4):
                for j in range(4):
                    k[idx[i], idx[j]] += bb[i, j]
            T = np.zeros((6, 6))
            for o in (0, 3):
                T[o:o + 2, o:o + 2] = [[c, s], [-s, c]]; T[o + 2, o + 2] = 1
            kg = T.T @ k @ T
            dofs = [3 * a, 3 * a + 1, 3 * a + 2, 3 * b, 3 * b + 1, 3 * b + 2]
            K[np.ix_(dofs, dofs)] += kg
            m = rhoA * L
            for n in (a, b):
                M[3 * n] += m / 2; M[3 * n + 1] += m / 2; M[3 * n + 2] += m / 2 * (L ** 2) / 12 / 2
        for a, b, dof, k in self.springs:
            i = 3 * a + dof
            K[i, i] += k
            if b is not None:
                j = 3 * b + dof
                K[j, j] += k; K[i, j] -= k; K[j, i] -= k
        for n, m in self.masses.items():
            M[3 * n] += m; M[3 * n + 1] += m
        M[M == 0] = 1e-9
        return K, M

def calc_frame(zt=P.ZT_BOND, rigid_head=True, arm_t=None, slider_t=None):
    """단위: mm, N, t(톤) → 고유진동수 계산 시 질량 [t], 강성 [N/mm] 일관 단위."""
    E = P.MAT['Al6061']['E']; rho = P.MAT['Al6061']['rho'] * 1e-3      # t/mm³
    Fp = P.FORCE
    f = Frame2D()
    # 베이스: 판 560×20 + y방향 리브 3개(20×40). 합성 단면
    b, t, rw, rh = P.BASE['x'], P.BASE['t'], P.BASE['rib_w'], P.BASE['rib_h']
    A1, A2 = b * t, 3 * rw * rh
    c1, c2 = -t / 2, -t - rh / 2
    zc = (A1 * c1 + A2 * c2) / (A1 + A2)
    I_base = b * t ** 3 / 12 + A1 * (c1 - zc) ** 2 + 3 * rw * rh ** 3 / 12 + A2 * (c2 - zc) ** 2
    ys = [-280, -240, -140, -60, 0, 60, 140, 170, 240, 260, 280]
    bn = {y: f.node(y, zc, f'base{y}') for y in ys}
    for y0, y1 in zip(ys[:-1], ys[1:]):
        f.beam(bn[y0], bn[y1], E * (A1 + A2), E * I_base, rho * (A1 + A2))
    # x방향 리브 질량(3개)은 분포 질량으로 추가
    rib_x_mass = 3 * (b - 40) * rw * rh * rho
    for y in ys:
        f.mass(bn[y], rib_x_mass / len(ys))
    for y in (-240, 240):                         # 방진 패드(2D → 앞/뒤 2개씩 합)
        f.spring(bn[y], None, 1, 2 * 300.0)       # [가정] 패드 수직 300 N/mm
        f.spring(bn[y], None, 0, 2 * 100.0)
    # 컬럼 (y=140 중립축, 단면 200(x)×60(y))
    Cc = P.COLUMN
    yc = Cc['y0'] + Cc['y'] / 2
    A_c, I_c = Cc['x'] * Cc['y'], Cc['x'] * Cc['y'] ** 3 / 12
    zs_col = sorted({0.0, 100.0, 200.0, zt + 65, zt + 145, 342.5, 400.0})
    cn = {}
    for z in zs_col:
        cn[z] = bn[140] if z == 0.0 else f.node(yc, z, f'col{z:.0f}')
    # 베이스 노드(z=zc)와 컬럼 하단(z=0) 연결: 동일 노드로 단순화
    for z0, z1 in zip(zs_col[:-1], zs_col[1:]):
        f.beam(cn[z0], cn[z1], E * A_c, E * I_c, rho * A_c)
    # 거싯 2장 (경사 부재로 근사)
    Ag = 2 * P.GUSSET['t'] * 40
    f.beam(bn[260], cn[200.0], E * Ag, E * 2 * P.GUSSET['t'] * 40 ** 3 / 12, rho * Ag)
    # 모터·브래킷 질량
    f.mass(cn[400.0], 0.45e-3)
    # 슬라이더 판 (y=52.5), 레일 블록 2쌍, 너트 스프링
    ts = slider_t or P.Z_AXIS['slider'][1]
    ysl = Cc['y0'] - P.Z_AXIS['rail_stack'] - ts / 2
    s_b1, s_arm, s_nut, s_b2 = zt + 65, zt + 67.5, zt + 105, zt + 145
    zs_sl = [zt + 45, s_b1, s_arm, s_nut, s_b2, zt + 165]
    sn = {z: f.node(ysl, z, f'sl{z:.0f}') for z in zs_sl}
    Asl, Isl = P.Z_AXIS['slider'][0] * ts, P.Z_AXIS['slider'][0] * ts ** 3 / 12
    for z0, z1 in zip(zs_sl[:-1], zs_sl[1:]):
        f.beam(sn[z0], sn[z1], E * Asl, E * Isl, rho * Asl)
    k_guide = 2 * 60e3                            # [가정] 블록 1개 반경방향 60 N/μm, 레일 2개
    for z in (s_b1, s_b2):
        f.spring(sn[z], cn[z], 0, k_guide)        # y 방향만 구속 (z는 미끄럼)
        f.spring(sn[z], cn[z], 2, 0.0 + 1e-6)
    d_root = 10.2
    k_screw = 206e3 * math.pi * d_root ** 2 / 4 / (342.5 - s_nut)
    k_axial = series(k_screw, Fp['k_nut'], 200e3)  # 나사·너트·고정측 베어링 [가정 200 N/μm]
    bsw = f.node(ysl, 342.5, 'bsw')                  # 고정측 서포트: 컬럼에 강결합된 브래킷 (모멘트 평형을 위해 동일 축선)
    f.beam(bsw, cn[342.5], E * 2000, E * 2000 * 40 ** 2 / 12, 0)
    f.spring(sn[s_nut], bsw, 1, k_axial)
    f.mass(sn[s_nut], 0.35e-3); f.mass(sn[s_b1], 0.1e-3); f.mass(sn[s_b2], 0.1e-3)
    # 암 (60×15) → 헤드 중심 y=0
    aw, at = P.HEAD['arm'][0], (arm_t or P.HEAD['arm'][2])
    arm_mid = f.node(ysl / 2, s_arm, 'arm_mid')
    arm_end = f.node(0.0, s_arm, 'arm_end')
    f.beam(sn[s_arm], arm_mid, E * aw * at, E * aw * at ** 3 / 12, rho * aw * at)
    f.beam(arm_mid, arm_end, E * aw * at, E * aw * at ** 3 / 12, rho * aw * at)
    # 헤드 스택 (축강성 = 로드셀 [+ 플렉셔] 직렬, 굽힘은 Ø30 SUS 등가)
    k_head = series(Fp['k_loadcell'], 1e6) if rigid_head else series(Fp['k_loadcell'], Fp['k_flex'], 1e6)
    Lh = s_arm - zt
    tool = f.node(0.0, zt, 'tool')
    I_h = math.pi * 30 ** 4 / 64
    f.beam(arm_end, tool, k_head * Lh, P.MAT['SUS304']['E'] * I_h, 0)
    f.mass(arm_end, 0.6e-3); f.mass(tool, 0.25e-3)
    # 하부 스테이지 스택 (y=0): X블록 → 캐리지 → UVW → 척 → 기판
    sub = f.node(0.0, P.Z_SUB_TOP, 'substrate')
    k_stage = series(Fp['k_xblock'], Fp['k_stage'], 1e6)
    f.beam(bn[0], sub, k_stage * (P.Z_SUB_TOP - zc), E * 150 ** 4 / 12 * 0.05, 0)   # UVW 굽힘은 5% 유효[가정]
    f.mass(sub, 3.5e-3)                            # UVW·캐리지·척 [가정 3.5 kg]
    f.mass(bn[240], 2.0e-3)                        # 제어함
    K, M = f.assemble()
    # 정적: 본딩 50 N 쌍 (툴 +z, 기판 −z)
    Fv = np.zeros(K.shape[0]); F0 = 50.0
    Fv[3 * tool + 1] += F0; Fv[3 * sub + 1] -= F0
    u = np.linalg.solve(K, Fv)
    d_rel = (u[3 * tool + 1] - u[3 * sub + 1])
    k_loop = F0 / d_rel
    lat = u[3 * tool] - u[3 * sub]
    # 고유진동수
    from scipy.linalg import eigh
    w2, V = eigh(K, np.diag(M))
    fr = np.sqrt(np.clip(w2, 0, None)) / (2 * math.pi)   # 단위: K[N/mm], M[t] → (N/mm)/t = 1 s⁻²
    return f, u, dict(k_loop=k_loop, d_rel_um=d_rel * 1000, lateral_um=lat * 1000,
                      tool_dz_um=u[3 * tool + 1] * 1000, sub_dz_um=u[3 * sub + 1] * 1000,
                      k_axial_screw=k_axial, I_base=I_base, I_col=I_c), fr, V, (tool, sub)

def frame_plots(f, u, fr, V, tag):
    plt = plt_setup()
    nodes = np.array([(y, z) for y, z, _ in f.nodes])
    fig, axs = plt.subplots(1, 3, figsize=(16, 6))
    def draw(ax, disp, scale, title):
        for a, b, *_ in f.els:
            ax.plot(nodes[[a, b], 0], nodes[[a, b], 1], color='#bbb', lw=1)
            d = np.array([[disp[3 * a], disp[3 * a + 1]], [disp[3 * b], disp[3 * b + 1]]]) * scale
            ax.plot(nodes[[a, b], 0] + d[:, 0], nodes[[a, b], 1] + d[:, 1], color='#1f4e9a', lw=2)
        for a, bnode, dof, k in f.springs:
            if bnode is not None and dof < 2:
                ax.plot(nodes[[a, bnode], 0], nodes[[a, bnode], 1], ':', color='#c55', lw=1)
        ax.set_aspect('equal'); ax.set_title(title, fontsize=11); ax.set_xlabel('y [mm] (뒤 +)'); ax.set_ylabel('z [mm]'); ax.grid(alpha=.2)
    sc = 40 / np.max(np.abs(u[np.r_[0:len(u):3, 1:len(u):3]]))
    draw(axs[0], u, sc, f'50 N 본딩 하중 쌍 — 변형 ×{sc:,.0f}')
    struct = [i for i, x in enumerate(fr) if x > 60][:2]
    for ax, i in zip(axs[1:], struct):
        v = V[:, i] / np.max(np.abs(V[:, i])) * 40
        draw(ax, v, 1, f'구조 모드 f = {fr[i]:.0f} Hz')
    fig.suptitle('2D 평면 프레임 간이 FEM (y-z 단면) — 개념 설계 추정, 3D 솔리드 FEA 아님', fontsize=12)
    fig.tight_layout(); fig.savefig(OUT / f'fig_frame_fem{tag}.png', dpi=130); plt.close(fig)

def run_frame():
    f, u, s, fr, V, (tool, sub) = calc_frame(rigid_head=True)
    _, _, s2, fr2, _, _ = calc_frame(rigid_head=False)
    frame_plots(f, u, fr, V, '')
    modes = [float(x) for x in fr[:10]]
    iso = [x for x in modes if x < 60]
    struct = [x for x in modes if x >= 60]
    R['frame'] = dict(k_loop_rigid_head_N_per_mm=s['k_loop'], loop_defl_50N_um=s['d_rel_um'], lateral_shift_50N_um=s['lateral_um'],
                      k_loop_with_flex_N_per_mm=s2['k_loop'], k_axial_screw_nut_N_per_mm=s['k_axial_screw'],
                      modes_Hz=modes, isolation_modes_Hz=iso, first_structural_Hz=struct[0] if struct else None)
    MD.append('## 3. 구조 강성과 모달 특성 (2D 평면 프레임 간이 FEM)\n')
    MD.append('모델: 베이스(판+리브 합성 단면, 방진 패드 스프링) – 컬럼(200×60, 거싯) – LM 블록(y 스프링) – 볼스크류·너트(z 스프링) – 슬라이더 – 암(60×15) – 헤드 스택(축 스프링) ↔ 기판 – UVW – X블록. 본딩 하중은 툴과 기판에 크기가 같고 방향이 반대인 50 N 쌍으로 넣는다(폐루프 C-프레임).\n')
    MD.append('| 항목 | 값 |\n|---|---:|')
    MD.append(f"| 구조 루프 강성 (플렉셔 제외) | {s['k_loop']:,.0f} N/mm |")
    MD.append(f"| 50 N에서 툴–기판 상대 처짐 | {s['d_rel_um']:.1f} μm |")
    MD.append(f"| 50 N에서 툴–기판 **상대 횡변위(y)** | **{s['lateral_um']:.2f} μm** |")
    MD.append(f"| 플렉셔 포함 루프 강성 | {s2['k_loop']:.1f} N/mm |")
    MD.append(f"| 방진 패드 강체 모드 | {', '.join(f'{x:.1f}' for x in iso)} Hz |")
    MD.append(f"| 1차 구조 모드 | **{struct[0]:.0f} Hz** |")
    MD.append('\n해석: 상대 횡변위는 하중 작용선(y=0)이 슬라이더(y≈52 mm)에서 떨어져 있어 생기는 모멘트로 **암(두께 15 mm)과 슬라이더 판이 굽으면서** 툴이 옆으로 밀려 생긴다(5-1절 기여도 분석). 이 값은 ±1 μm 정합 예산의 일부를 차지하며, 하중에 비례하는 체계적 성분이라 하중별 보정표로 줄일 수 있다. 1차 구조 모드와 스텝 모터 전스텝 주파수를 비교해 접근 속도를 정한다(4절).\n')
    MD.append('![frame](fig_frame_fem.png)\n')

# =====================================================================
# 4. 열: 1D 헤드 스택 열전달 (MACOR 단열·수랭 자켓·로드셀 온도), 계면 온도
# =====================================================================
def water_G(flow_lpm, d=6e-3, L=0.25):
    v = flow_lpm / 60000 / (math.pi * d * d / 4)
    Re = v * d / 0.8e-6; Pr = 5.4; k = 0.61
    if Re < 2300:
        Nu = 4.36
    else:
        fr = (0.79 * math.log(Re) - 1.64) ** -2
        Nu = (fr / 8) * (Re - 1000) * Pr / (1 + 12.7 * math.sqrt(fr / 8) * (Pr ** (2 / 3) - 1))
    h = Nu * k / d
    return h * math.pi * d * L, dict(v=v, Re=Re, Nu=Nu, h=h)

def head_chain(macor_t=12.0, G_water=None, contact=False):
    """노드 체인 생성. 반환: 노드 리스트(dict: C, side_area, z), 직렬 컨덕턴스, 히터 노드, 로드셀 노드, 계면 노드."""
    layers = []
    H = P.HEAD
    if contact:
        layers += [('substrate', 'FR4', 100e-6, 1.0e-3, 2, dict(k=P.PROCESS['k_sub'], rho=1900, cp=1100)),
                   ('bump', 'bump', 100e-6, 0.05e-3, 1, None),
                   ('die', 'Si', 100e-6, 0.5e-3, 1, dict(k=150, rho=2330, cp=700))]
    layers += [('tool', 'SiC', 100e-6, 6e-3, 3, None), ('heater', 'AlN', 400e-6, 5e-3, 3, None),
               ('macor', 'MACOR', 900e-6, macor_t * 1e-3, 4, None), ('jacket', 'Al6061', 1600e-6, 15e-3, 3, None),
               ('loadcell', 'SUS304', 707e-6, 12e-3, 2, None), ('flexure', 'SUS304', 2500e-6, 10e-3, 2, None)]
    nodes, G = [], []
    prev = None
    for name, mat, A, L, n, props in layers:
        if props is None and mat in P.MAT:
            m = P.MAT[mat]; props = dict(k=m['k'], rho=m['rho'] * 1e9, cp=m['cp'])
        if mat == 'bump':
            A_b = P.BUMP['n'] * math.pi * P.BUMP['d'] ** 2 / 4 * 1e-6
            k_eff_A = 57 * A_b + 0.2 * (A - A_b)        # 솔더 범프 + 언더필/NCF 병렬
            props = dict(kA=k_eff_A, rho=7400, cp=230)
        dz = L / n
        side = 4 * math.sqrt(A) * dz
        for i in range(n):
            C = props['rho'] * props['cp'] * A * dz
            kA = props.get('kA', props.get('k', 1) * A)
            if prev is not None:
                if prev['layer'] == name:
                    g = kA / dz
                else:
                    A_c = min(A, prev['A'])
                    g_half_prev = prev['kA'] / (prev['dz'] / 2) * (A_c / prev['A'])
                    g_half_this = kA / (dz / 2) * (A_c / A)
                    h_c = {('tool', 'heater'): 8000, ('heater', 'macor'): 3000, ('macor', 'jacket'): 3000, ('die', 'tool'): 5000}.get((prev['layer'], name), 5000)
                    g = series(g_half_prev, g_half_this, h_c * A_c)
                G.append(g)
            prev = dict(layer=name, A=A, kA=kA, dz=dz, C=C, side=side)
            nodes.append(prev)
    names = [n['layer'] for n in nodes]
    heater = names.index('heater') + 1
    lc = names.index('loadcell')
    jacket = [i for i, n in enumerate(names) if n == 'jacket']
    iface = names.index('bump') if contact else None
    sub0 = 0 if contact else None
    return nodes, G, heater, lc, jacket, iface, sub0

def thermal_sim(macor_t=12.0, flow_lpm=1.0, L_ch=0.124, contact=False, T_set=400.0, hold=30.0, dt=0.01, ramp=15.0, t_end=None):
    nodes, G, ih, ilc, ijk, iif, isub = head_chain(macor_t, contact=contact)
    n = len(nodes)
    C = np.array([x['C'] for x in nodes])
    Gw = water_G(flow_lpm, L=L_ch)[0] if flow_lpm > 0 else 0.0
    T = np.full(n, 25.0)
    if contact:
        T[:2] = P.PROCESS['chuck_T']               # 기판은 예열 상태, 범프·다이는 상온에서 픽업
    T_amb = 25.0
    Tsp, integ = 25.0, 0.0
    t_end = t_end or (T_set - 25) / ramp + hold + 20
    hist = []
    t = 0.0
    Pmax = 200.0
    Gm = np.zeros((n, n))
    for i in range(n - 1):
        Gm[i, i] += G[i]; Gm[i + 1, i + 1] += G[i]; Gm[i, i + 1] -= G[i]; Gm[i + 1, i] -= G[i]
    side = np.array([x['side'] for x in nodes])
    step = 0
    while t < t_end:
        heating = t < (T_set - 25) / ramp + hold
        Tsp = min(T_set, 25 + ramp * t) if heating else 25.0
        err = Tsp - T[ih]
        Pw = 0.0
        if heating:
            integ += err * dt
            Pw = float(np.clip(3.0 * err + 0.4 * integ, 0, Pmax))
            if Pw in (0.0, Pmax):
                integ -= err * dt
        Tk = T + 273.15
        h = 10.0 + 0.8 * SIGMA * (Tk ** 2 + (T_amb + 273.15) ** 2) * (Tk + T_amb + 273.15)
        A = np.diag(C / dt) + Gm + np.diag(h * side)
        b = C / dt * T + h * side * T_amb
        b[ih] += Pw
        for jj in ijk:
            A[jj, jj] += Gw / len(ijk); b[jj] += Gw / len(ijk) * 25.0
        A[-1, -1] += 0.3; b[-1] += 0.3 * 25.0          # 플렉셔→암→컬럼 전도 [가정 0.3 W/K]
        if isub is not None:
            A[isub, isub] += 0.5; b[isub] += 0.5 * P.PROCESS['chuck_T']   # 척 접촉 [가정 0.5 W/K]
        T = np.linalg.solve(A, b)
        if step % 25 == 0:
            hist.append((t, T[ih], T[iif] if iif is not None else np.nan, T[ilc], float(np.mean(T[ijk])), Pw))
        t += dt; step += 1
    return np.array(hist)

def steady_head(macor_t=12.0, flow_lpm=1.0, L_ch=0.124, T_h=400.0):
    nodes, G, ih, ilc, ijk, *_ = head_chain(macor_t)
    n = len(nodes)
    Gw = water_G(flow_lpm, L=L_ch)[0] if flow_lpm > 0 else 0.0
    T = np.full(n, 200.0)
    for _ in range(60):                               # 복사 선형화 반복
        A = np.zeros((n, n)); b = np.zeros(n)
        for i in range(n - 1):
            A[i, i] += G[i]; A[i + 1, i + 1] += G[i]; A[i, i + 1] -= G[i]; A[i + 1, i] -= G[i]
        for i in range(n):
            Tk = T[i] + 273.15
            h = 10.0 + 0.8 * SIGMA * (Tk ** 2 + 298.15 ** 2) * (Tk + 298.15)
            A[i, i] += h * nodes[i]['side']; b[i] += h * nodes[i]['side'] * 25
        for j in ijk:
            A[j, j] += Gw / len(ijk); b[j] += Gw / len(ijk) * 25
        A[-1, -1] += 0.3; b[-1] += 0.3 * 25
        A[ih, :] = 0; A[ih, ih] = 1; b[ih] = T_h
        T = np.linalg.solve(A, b)
    # 히터 공급 열량 = 히터 노드에서 빠져나가는 열
    Q = 0.0
    for i in range(n - 1):
        if i == ih - 1:
            Q += G[i] * (T[ih] - T[i])
        if i == ih:
            Q += G[i] * (T[ih] - T[i + 1])
    Tk = T[ih] + 273.15
    Q += (10.0 + 0.8 * SIGMA * (Tk ** 2 + 298.15 ** 2) * (Tk + 298.15)) * nodes[ih]['side'] * (T[ih] - 25)
    return dict(T_loadcell=float(T[ilc]), T_jacket=float(np.mean(T[ijk])), Q_heater_W=float(Q), G_total_W_per_K=float(Q / (T_h - 25)),
                T_profile=[float(x) for x in T], layers=[x['layer'] for x in nodes])

def run_thermal():
    plt = plt_setup()
    cases = [('설계: MACOR 12 mm + 수랭 1.0 L/min, Ø6 3패스 유로 124 mm', 12, 1.0, 0.124),
             ('수랭 0.5 L/min (층류), 같은 유로', 12, 0.5, 0.124),
             ('냉각수 없음 (자연대류)', 12, 0.0, 0.124),
             ('MACOR 6 mm + 수랭 1.0 L/min', 6, 1.0, 0.124),
             ('MACOR 20 mm + 수랭 1.0 L/min', 20, 1.0, 0.124)]
    steady = []
    for label, mt, fl, L in cases:
        s = steady_head(mt, fl, L)
        gw = water_G(fl, L=L) if fl > 0 else (0, dict(Re=0, h=0))
        steady.append(dict(case=label, macor_mm=mt, flow_lpm=fl, G_water=gw[0], Re=gw[1]['Re'], h_water=gw[1]['h'], **{k: v for k, v in s.items() if k not in ('T_profile', 'layers')}))
    # 과도: 비접촉(히터 램프) & 접촉(계면 온도)
    h_free = thermal_sim(contact=False)
    h_cont = thermal_sim(contact=True)
    # 유효 1차 모델 (시뮬레이터 가정 검증): 램프 구간 P ≈ C·dT/dt + G·ΔT
    t, Th, Pw = h_free[:, 0], h_free[:, 1], h_free[:, 5]
    m = (t > 2) & (t < 23)
    dTdt = np.gradient(Th, t)
    X = np.c_[dTdt[m], Th[m] - 25]
    C_fit, G_fit = np.linalg.lstsq(X, Pw[m], rcond=None)[0]
    tc, Thc, Tic = h_cont[:, 0], h_cont[:, 1], h_cont[:, 2]
    hold_mask = tc > (400 - 25) / 15 + 5
    dT_iface = float(np.mean((Thc - Tic)[hold_mask & (tc < (400 - 25) / 15 + 30)]))
    Tm = P.PROCESS['T_melt']
    above = tc[Tic > Tm]
    lag = float(np.interp(Tm, Tic[: np.argmax(Tic)], tc[: np.argmax(Tic)]) - np.interp(Tm, Thc[: np.argmax(Thc)], tc[: np.argmax(Thc)]))
    R['thermal'] = dict(steady=steady, lumped_fit=dict(C_J_per_K=float(C_fit), G_W_per_K=float(G_fit)),
                        contact=dict(heater_minus_interface_hold_K=dT_iface, lag_at_melt_s=lag,
                                     T_iface_max=float(np.nanmax(Tic)), T_heater_max=float(np.max(Thc))),
                        loadcell_max_transient_C=float(np.max(h_free[:, 3])))
    # 열팽창
    Hh = P.HEAD
    dz_tool = P.MAT['SiC']['cte'] * Hh['tool'][2] * (390 - 25)
    dz_heat = P.MAT['AlN']['cte'] * Hh['heater'][2] * (400 - 25)
    dz_mac = P.MAT['MACOR']['cte'] * Hh['macor'][2] * ((400 + 40) / 2 - 25)
    dz_total = dz_tool + dz_heat + dz_mac
    k_struct = R['frame']['k_loop_rigid_head_N_per_mm']
    kf = series(P.FORCE['k_flex'], k_struct, P.FORCE['k_loadcell'])
    k_nf = series(k_struct, P.FORCE['k_loadcell'])
    sub_shift = P.PROCESS['cte_sub'] * (P.SUBSTRATE['size'] / 2) * (P.PROCESS['chuck_T'] - 25)
    die_edge = 5.0 * (P.PROCESS['cte_sub'] * (dT_s := (P.PROCESS['chuck_T'] + 60 - 25)) - P.PROCESS['cte_die'] * (360 - 25))
    R['expansion'] = dict(dz_head_um=dz_total * 1000, dF_position_hold_with_flex_N=kf * dz_total, dF_position_hold_no_flex_N=k_nf * dz_total,
                          substrate_edge_shift_preheat_um=sub_shift * 1000, die_edge_mismatch_um=die_edge * 1000,
                          tool_xy_growth_um=P.MAT['SiC']['cte'] * Hh['tool'][0] * (390 - 25) * 1000)
    # 그림
    fig, axs = plt.subplots(1, 2, figsize=(15, 5.2))
    axs[0].plot(h_free[:, 0], h_free[:, 1], label='히터 (비접촉)')
    axs[0].plot(h_free[:, 0], h_free[:, 4], label='냉각 자켓')
    axs[0].plot(h_free[:, 0], h_free[:, 3], label='로드셀')
    ax2 = axs[0].twinx(); ax2.plot(h_free[:, 0], h_free[:, 5], color='#999', lw=.8, label='히터 전력'); ax2.set_ylabel('히터 전력 [W]')
    axs[0].set_title('헤드 스택 1D 과도 열해석 (설계 조건)'); axs[0].set_xlabel('시간 [s]'); axs[0].set_ylabel('온도 [°C]'); axs[0].legend(loc='center right'); axs[0].grid(alpha=.2)
    axs[1].plot(tc, Thc, label='히터 온도 (제어 대상)')
    axs[1].plot(tc, Tic, label='범프 접합 계면 온도')
    axs[1].axhline(Tm, color='r', ls='--', lw=1, label=f'SnAg 융점 {Tm:.0f}°C')
    axs[1].set_title(f'접촉 상태: 히터 ≠ 계면 (유지 중 차이 ≈ {dT_iface:.0f} K)'); axs[1].set_xlabel('시간 [s]'); axs[1].set_ylabel('온도 [°C]'); axs[1].legend(); axs[1].grid(alpha=.2)
    fig.suptitle('1D 열 네트워크 모델 — 접촉 열저항·물성은 가정값', fontsize=11)
    fig.tight_layout(); fig.savefig(OUT / 'fig_thermal.png', dpi=130); plt.close(fig)
    MD.append('## 4. 열전달: MACOR 단열 · 수랭 자켓 · 히터/계면 온도\n')
    MD.append('모델: 툴(SiC 6) – AlN 히터(5) – MACOR – 수랭 자켓(Al 15) – 로드셀 – 플렉셔를 1D 노드 체인으로 둔다. 측면은 대류 10 W/m²K와 복사(ε=0.8, 선형화)로 손실을 계산하고, 층간 접촉 열전달계수는 3000~8000 W/m²K로 가정한다. 냉각수 측 열전달은 Gnielinski 또는 층류 Nu=4.36으로 계산한다.\n')
    MD.append('**정상상태 (히터 400°C 연속 유지, 최악 조건)**\n')
    MD.append('| 조건 | Re | 냉각 G [W/K] | 자켓 [°C] | 로드셀 [°C] | 히터 공급 [W] |\n|---|---:|---:|---:|---:|---:|')
    for s in steady:
        MD.append(f"| {s['case']} | {s['Re']:.0f} | {s['G_water']:.2f} | {s['T_jacket']:.0f} | **{s['T_loadcell']:.0f}** | {s['Q_heater_W']:.0f} |")
    MD.append("\n- 냉각수가 없으면 연속 400°C 유지 시 로드셀이 약 {nw:.0f}°C에 이른다. 일반적인 로드셀 온도보상 범위(가정 ≤50°C)를 넘어 영점 드리프트와 손상 위험이 생기므로 **수랭 자켓은 필수**다. 층류(0.5 L/min)에서는 {lam:.0f}°C로 여유가 작다. 따라서 Ø6 드릴 3패스 유로와 1 L/min(난류)을 설계값으로 정하고, 냉각수 유량 인터록(유량 스위치 미확인 시 히터 차단)을 안전 설계에 넣는다.".format(nw=steady[2]["T_loadcell"], lam=steady[1]["T_loadcell"]))
    MD.append(f"- 설계 조건의 등가 1차 모델: 램프 구간 회귀 C ≈ **{C_fit:.1f} J/K**(G 회귀 {G_fit:.2f} W/K는 MACOR가 열을 흡수하는 과도 효과 포함), 정상상태 G = **{steady[0]['G_total_W_per_K']:.3f} W/K**. 시뮬레이터 v1의 가정(8 J/K, 0.12 W/K)과 같은 크기 수준이다. v2는 C={C_fit:.1f} J/K, G={steady[0]['G_total_W_per_K']:.3f} W/K와 계면 노드를 사용한다.")
    MD.append(f"- 접촉 상태에서는 범프 계면이 히터보다 **≈{dT_iface:.0f} K 낮고**, 융점 통과도 **≈{lag:.1f} s 늦다**. 장비 표시 온도(히터)와 접합 온도(계면)를 구분해야 하는 정량적 이유다.\n")
    MD.append('![thermal](fig_thermal.png)\n')
    MD.append('### 열팽창\n')
    e = R['expansion']
    MD.append('| 항목 | 값 | 의미 |\n|---|---:|---|')
    MD.append(f"| 헤드(툴+히터+MACOR) Z 신장 | {e['dz_head_um']:.0f} μm | 위치 유지 시 하중 증가 |")
    MD.append(f"| ↳ 위치 고정 시 하중 증가 (플렉셔 없음) | **{e['dF_position_hold_no_flex_N']:.0f} N** | 과하중/다이 크랙 위험 |")
    MD.append(f"| ↳ 위치 고정 시 하중 증가 (플렉셔 있음) | {e['dF_position_hold_with_flex_N']:.2f} N | 하중 제어로 보상 가능 |")
    MD.append(f"| 기판 예열(150°C) 시 기판 끝 패드 이동 (반폭 15 mm) | {e['substrate_edge_shift_preheat_um']:.0f} μm | **정렬은 공정 온도에서 수행** |")
    MD.append(f"| 다이 끝 범프의 CTE 불일치 (5 mm 위치) | {e['die_edge_mismatch_um']:.1f} μm | 냉각 후 잔류응력·휨 원인 |")
    MD.append(f"| SiC 툴 XY 팽창 (10 mm) | {e['tool_xy_growth_um']:.1f} μm | 대칭 팽창이라 중심 이동은 작음 |\n")

# =====================================================================
# 5. 비전 정합 오차 예산
# =====================================================================
def calc_vision():
    O = P.OPTICS
    fov = (O['fov_px'][0] * O['px_um'] / 1000, O['fov_px'][1] * O['px_um'] / 1000)
    travel = P.ZT_SAFE - P.ZT_BOND
    items = [  # (항목, 1σ μm, 성격, 근거) — rev B 설계 기준
        ('피듀셜 검출 (NCC 서브픽셀 1/20 px)', O['px_um'] / 20, '랜덤', '[가정] 2 μm/px, 고대비 마크'),
        ('아핀 캘리브레이션 잔차', 0.15, '체계(보정 후 잔여)', '[가정] 기준 글라스 스케일'),
        ('듀얼뷰 상·하 광축 오프셋 드리프트', REVB['dual_um'], '랜덤/드리프트', '[가정] 기준 다이 재보정 주기 단축 + 접합 결과 오프셋 학습'),
        ('UVW 스테이지 반복정밀도', REVB['uvw_um'], '랜덤', '[가정] 리니어 엔코더 폐루프 UVW 등급'),
        (f'Z 하강 {travel:.1f} mm 중 가이드 진직도 재현성', REVA['guide_um'] * travel / REVA['travel_mm'], '랜덤', f"[가정] rev A {REVA['guide_um']} μm/{REVA['travel_mm']} mm에서 거리 비례"),
        ('하중에 의한 C-프레임 횡변위 (보정 후 잔여 10%)', abs(R['frame']['lateral_shift_50N_um']) * 0.1, '체계(보정 후 잔여)', '3절 FEM'),
        ('열 드리프트 (사이클 내, 수랭)', REVB['thermal_um'], '랜덤/드리프트', '[가정] 하강 시간 단축 + 정렬 전 열평형 대기'),
        ('진동 (1차 모드 vs 바닥 진동)', 0.1, '랜덤', '[가정] 방진 패드'),
    ]
    rss = math.sqrt(sum(x[1] ** 2 for x in items))
    R['vision'] = dict(fov_mm=fov, items=[dict(name=a, sigma_um=b, kind=c, basis=d) for a, b, c, d in items], rss_1sigma_um=rss,
                       rss_3sigma_um=3 * rss, tilt_lateral_uncorrected_um=R['frame']['lateral_shift_50N_um'])
    MD.append('## 5. 광학 정합 오차 예산 (±1 μm 목표 대비)\n')
    MD.append(f"[가정] 물체면 픽셀 {O['px_um']} μm, 5 MP → 시야 {fov[0]:.1f}×{fov[1]:.1f} mm. 듀얼뷰 빔스플리터 프로브가 툴(다이)과 기판 사이에 들어가 두 피듀셜을 동시에 관찰한 뒤 후퇴한다.\n")
    MD.append('| 오차 요인 | 1σ [μm] | 성격 | 근거 |\n|---|---:|---|---|')
    for a, b, c, d in items:
        MD.append(f'| {a} | {b:.2f} | {c} | {d} |')
    MD.append(f'| **RSS 합계** | **{rss:.2f} (1σ)** | 3σ = {3*rss:.2f} | |')
    MD.append(f"\n해석(rev B): 1σ {rss:.2f} μm → 2σ {2*rss:.2f} μm로 ±1 μm를 95% 기준으로 만족하고, 3σ({3*rss:.2f} μm)로는 넘는다. 합성 영상 시뮬레이션의 서브마이크론 잔차는 첫 항목(검출)만 보여 줄 뿐 장비 반복정밀도를 입증하지 않는다. 남은 지배 요인은 열 드리프트와 Z 하강 진직도로, 실측 검증 대상이다. rev A 대비 변경은 5-1절.\n")


# =====================================================================
# 5-1. 정합 개선안 (rev B): 횡변위 원인 분해 → 오차 예산 재산정
# =====================================================================

def calc_alignment_revB():
    """rev A(초기) vs rev B(현재 설계) 정합 오차 비교와 횡변위 원인 분해."""
    V1 = R['vision']; lat1 = R['frame']['lateral_shift_50N_um']
    fA = calc_frame(arm_t=REVA['arm_t'], slider_t=REVA['slider_t'])[2]
    latA = fA['lateral_um']
    contrib = []
    for lab, kw in [('암 (60×15)', dict(arm_t=REVA['arm_t'] * 10 ** (1 / 3), slider_t=REVA['slider_t'])),
                    ('슬라이더 판 (15 mm)', dict(arm_t=REVA['arm_t'], slider_t=REVA['slider_t'] * 10 ** (1 / 3)))]:
        contrib.append((lab, latA - calc_frame(**kw)[2]['lateral_um']))
    travel1 = P.ZT_SAFE - P.ZT_BOND
    names = [d['name'] for d in V1['items']]
    new_vals = [d['sigma_um'] for d in V1['items']]
    old_vals = [new_vals[0], new_vals[1], REVA['dual_um'], REVA['uvw_um'], REVA['guide_um'], abs(latA) * 0.1, REVA['thermal_um'], new_vals[7]]
    measures = ['유지', '유지', '기준 다이 재보정 주기 단축 + 접합 결과 오프셋 학습 [가정]', '리니어 엔코더 폐루프 UVW 등급 [가정]',
                f"박형 프리즘 프로브 30→{P.OPTICS['probe'][2]:.0f} mm, 하강 {REVA['travel_mm']:.1f}→{travel1:.1f} mm (거리 비례 [가정])",
                f"암 {REVA['arm_t']:.0f}→{P.HEAD['arm'][2]:.0f} mm, 슬라이더 {REVA['slider_t']:.0f}→{P.Z_AXIS['slider'][1]:.0f} mm: 횡변위 {abs(latA):.2f}→{abs(lat1):.2f} μm [계산], 보정 후 10%",
                '하강 시간 단축 + 정렬 전 열평형 대기 [가정]', '유지']
    rows = [dict(name=n, old=o, new=v, measure=m) for n, o, v, m in zip(names, old_vals, new_vals, measures)]
    rssA = math.sqrt(sum(v ** 2 for v in old_vals)); rss1 = V1['rss_1sigma_um']
    dm = (P.HEAD['arm'][2] - REVA['arm_t']) * 60 * 75 * 2.7e-6 + (P.Z_AXIS['slider'][1] - REVA['slider_t']) * 140 * 120 * 2.7e-6
    R['align_revB'] = dict(rows=rows, revA_rss_1sigma_um=rssA, rss_1sigma_um=rss1, rss_2sigma_um=2 * rss1, rss_3sigma_um=3 * rss1, lateral_contrib=contrib,
                          lateral_revA_um=latA, lateral_revB_um=lat1, k_loop_revA=fA['k_loop'], travel_mm=[REVA['travel_mm'], travel1], added_mass_kg=dm)
    MD.append('## 5-1. 정합 개선: rev A(초기) → rev B(현재 설계)\n')
    MD.append(f"**횡변위 원인 분해 (rev A)** — 부품 하나의 굽힘 강성만 10배로 올렸을 때 50 N 횡변위({abs(latA):.2f} μm)가 줄어드는 양:\n")
    MD.append('| 부품 | 감소량 [μm] |\n|---|---:|')
    for lab, d in contrib:
        MD.append(f'| {lab} | {abs(d):.2f} |')
    MD.append('\n레일 예압 2배, 블록 간격 80→95 mm, UVW 강성 2배는 0.4 μm 이하만 줄였다. 횡변위의 주원인은 LM 가이드가 아니라 **하중선과 슬라이더 사이를 잇는 암과 슬라이더 판의 굽힘**이다.\n')
    MD.append('| 오차 요인 | rev A 1σ [μm] | rev B 1σ [μm] | 대책 |\n|---|---:|---:|---|')
    for r in rows:
        MD.append(f"| {r['name']} | {r['old']:.2f} | {r['new']:.2f} | {r['measure']} |")
    MD.append(f"| **RSS** | **{rssA:.2f}** | **{rss1:.2f}** | 3σ {3*rssA:.2f} → {3*rss1:.2f} μm |")
    MD.append(f"\n결론: rev B는 1σ {rss1:.2f} μm로 ±1 μm를 2σ(95%, {2*rss1:.2f} μm) 기준으로 만족하지만 3σ({3*rss1:.2f} μm)로는 아직 넘는다. 남은 지배 항목은 열 드리프트와 Z 진직도이며, 이 둘은 실측 없이는 더 줄였다고 주장할 수 없다. 가동 질량은 {dm*1000:.0f} g 늘었다.\n")
    plt = plt_setup()
    if plt is not None:
        fig, ax = plt.subplots(1, 2, figsize=(13, 4.6), gridspec_kw=dict(width_ratios=[1.6, 1]))
        lab = [r['name'].split(' (')[0] for r in rows]
        y = np.arange(len(rows))
        ax[0].barh(y + 0.2, [r['old'] for r in rows], 0.4, color='#9aa5b1', label=f"rev A 초기 (RSS 1σ {rssA:.2f})")
        ax[0].barh(y - 0.2, [r['new'] for r in rows], 0.4, color='#2a62a8', label=f'rev B 현재 (RSS 1σ {rss1:.2f})')
        ax[0].set_yticks(y); ax[0].set_yticklabels(lab, fontsize=9); ax[0].invert_yaxis(); ax[0].set_xlabel('1σ [μm]'); ax[0].legend(fontsize=9)
        ax[0].set_title('정합 오차 항목별 1σ: rev A vs rev B [가정·계산]')
        s1 = [rssA, rss1]; xs = np.arange(2)
        ax[1].bar(xs - 0.25, s1, 0.25, color='#9aa5b1', label='1σ'); ax[1].bar(xs, [2 * v for v in s1], 0.25, color='#6c8fc4', label='2σ'); ax[1].bar(xs + 0.25, [3 * v for v in s1], 0.25, color='#c4561a', label='3σ')
        ax[1].axhline(1.0, color='k', ls='--', lw=1); ax[1].text(1.45, 1.03, 'KPI ±1 μm', ha='right', fontsize=9)
        ax[1].set_xticks(xs); ax[1].set_xticklabels(['rev A', 'rev B']); ax[1].set_ylabel('μm'); ax[1].legend(fontsize=9); ax[1].set_title('RSS 합계')
        fig.tight_layout(); fig.savefig(OUT / 'fig_align_budget.png', dpi=150); plt.close(fig)
    MD.append('![align](fig_align_budget.png)\n')

def calc_modal_speed():
    f1 = R['frame']['first_structural_Hz']
    z = R['z_drive']
    MD.append('## 6. 접근 속도와 공진 회피\n')
    ms = [x for x in R['frame']['modes_Hz'] if x >= 60][:3]
    MD.append(f"스텝 모터 전스텝 주파수는 v/(리드/200)이다. 급이송 4 mm/s에서는 **{z['fullstep_freq_at_4mm_s']:.0f} Hz**로 구조 모드 대역({', '.join(f'{x:.0f}' for x in ms)} Hz)과 겹치므로 **최종 접근(접촉 0.5 mm 전부터)은 0.5 mm/s({z['fullstep_freq_at_0p5mm_s']:.0f} Hz)로 감속**한다. 마이크로스텝 구동으로 가진 진폭은 줄지만 공진 근처의 정속 운전은 피한다. 시뮬레이터 v2는 '급이송 → 서치 감속 → 접촉 감지(0.3 N) → 하중 제어 전환' 순서로 동작한다.\n")

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        rep = json.loads((OUT / 'interference_report.json').read_text(encoding='utf-8'))
        mz = rep['moving_mass_z_g'] / 1000
    except Exception:
        mz = 1.4
    MD.append('# 교육용 데스크톱 TCB 공학 계산서\n')
    MD.append('> 생성: tcb_calcs.py (tcb_params.py 공통 파라미터). [목표]=과제 KPI, [가정]=물성·부품 등급 가정, 나머지=계산 결과. 개념 설계 단계의 해석이며 실물 시험 검증이 아니다.\n')
    calc_pressure()
    run_frame()
    calc_z_drive(mz)
    run_thermal()
    calc_vision()
    calc_alignment_revB()
    calc_modal_speed()
    MD.append('## 7. KPI 대응 요약\n')
    f = R['frame']; z = R['z_drive']; t = R['thermal']; v = R['vision']
    rows = [('풋프린트 ≤ 600×600 mm', '베이스 560×560 (+커버 5 mm) = 570×570 mm', 'CAD 외곽 측정'),
            ('히터 최고 400°C', f"AlN 펄스 히터 0~200 W, 400°C 유지 {t['steady'][0]['Q_heater_W']:.0f} W, 로드셀 {t['steady'][0]['T_loadcell']:.0f}°C", '1D 열해석(가정 물성)'),
            ('하중 1~50 N', f"토크 안전율 {z['safety_factor']:.1f}, 플렉셔 적용 시 μstep당 {z['dF_per_ustep_with_flex_N']*1000:.0f} mN", '수계산'),
            ('정합 ±1 μm', f"오차 예산 1σ {v['rss_1sigma_um']:.2f} μm / 3σ {v['rss_3sigma_um']:.1f} μm", '가정 등급 기반 예산 — 미검증'),
            ('피드백 10 ms', '시뮬레이터 적분 간격 10 ms (실시간 성능 아님), 실제는 MCU/PLC 1 kHz 루프 + 100 Hz 로깅 제안', '설계 제안'),
            ('강성·모달', f"루프 강성 {f['k_loop_rigid_head_N_per_mm']:,.0f} N/mm, 1차 구조 모드 {f['first_structural_Hz']:.0f} Hz", '2D 프레임 간이 FEM')]
    MD.append('| KPI | 설계 대응 | 근거 수준 |\n|---|---|---|')
    for a, b, c in rows:
        MD.append(f'| {a} | {b} | {c} |')
    MD.append('\n## 8. 한계와 후속 검증\n- 2D 프레임 모델은 비틀림·x방향 굽힘과 판 국부 모드를 포함하지 않는다. 3D 솔리드 FEA(베이스 리브, 컬럼 거싯)로 확인할 필요가 있다.\n- 접촉 열저항, 로드셀 강성, UVW 강성, 예압 토크는 가정값이다. 정품 데이터시트와 STEP으로 교체해야 한다.\n- Z축 미스미 6종(BSX1202-200, BSW10, BUN10, BNFB1202S-25, CPLCN20-5-8, SSE2B13-245)은 정품 STEP으로 장착 치수를 대조했다. X축 LM·UVW 스테이지·로드셀·히터·카메라·렌즈는 형번 미선정 근사 외형이다.\n')
    (OUT / 'calc_report.md').write_text('\n'.join(MD), encoding='utf-8')
    (OUT / 'calc_results.json').write_text(json.dumps(R, ensure_ascii=False, indent=2, default=float), encoding='utf-8')
    print(json.dumps({k: (v if k != 'thermal' else {kk: vv for kk, vv in v.items() if kk != 'steady'}) for k, v in R.items()}, ensure_ascii=False, indent=1, default=float)[:6000])

if __name__ == '__main__':
    main()
