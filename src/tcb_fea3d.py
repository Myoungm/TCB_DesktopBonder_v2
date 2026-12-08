"""3D 고체 FEA (scikit-fem, 20절점 세렌디피티 육면체): 프레임 정적·모달, 리브 보강 비교, 헤드 3D 열-구조 해석.

사용: python tcb_fea3d.py [출력폴더]   → fea3d_results.json, fig_fea3d_*.png
메쉬: 박스형 부품을 비균일 텐서 격자에서 골라낸 육면체 메쉬 (CAD 치수 = tcb_params).
가정: 선형 탄성, 등방성, 볼트 체결부는 완전 결합, 구매품(서포트·LM·UVW)은 집중질량·하중 경로로만 반영.
"""
import sys, json, math
from pathlib import Path
import numpy as np
import scipy.sparse as sp
from scipy.sparse.linalg import spsolve, eigsh
import skfem
from skfem import MeshHex, Basis, ElementHex1, ElementHexS2, ElementVector, BilinearForm, LinearForm, asm, condense
from skfem.helpers import dot, grad, sym_grad, trace, eye, ddot
import tcb_params as P

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / 'TCB_design'
R = {}

def plt_setup():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    names = {f.name for f in font_manager.fontManager.ttflist}
    plt.rcParams['font.family'] = [n for n in ('Malgun Gothic', 'Noto Sans CJK JP', 'DejaVu Sans') if n in names]
    plt.rcParams['axes.unicode_minus'] = False
    return plt

def grid(breaks, hmax):
    b = sorted(set(round(x, 6) for x in breaks))
    out = [b[0]]
    for a, c in zip(b[:-1], b[1:]):
        n = max(1, int(math.ceil((c - a) / hmax - 1e-9)))
        out += list(np.linspace(a, c, n + 1)[1:])
    return np.array(out)

def voxel_mesh(xs, ys, zs, inside):
    """텐서 격자에서 inside(cx,cy,cz)=True인 셀만 남김."""
    m = MeshHex.init_tensor(xs, ys, zs)
    c = m.p[:, m.t].mean(axis=1)
    keep = np.nonzero(inside(c[0], c[1], c[2]))[0]
    return m.restrict(keep)

# ---------------------------------------------------------------- 탄성 폼
def elastic_forms(E, nu):
    lam = E * nu / ((1 + nu) * (1 - 2 * nu)); mu = E / (2 * (1 + nu))
    @BilinearForm
    def a(u, v, w):
        eu, ev = sym_grad(u), sym_grad(v)
        return 2 * mu * ddot(eu, ev) + lam * trace(eu) * trace(ev)
    return a, lam, mu

@BilinearForm
def mass(u, v, w):
    return dot(u, v)

# ================================================================ A. 프레임
def frame_inside(ribs=True, gussets=True):
    B, Cc, G = P.BASE, P.COLUMN, P.GUSSET
    hx, hy = B['x'] / 2, B['y'] / 2
    def f(x, y, z):
        plate = (np.abs(x) < hx) & (np.abs(y) < hy) & (z < 0) & (z > -B['t'])
        rib = np.zeros_like(x, bool)
        if ribs:
            zr = (z < -B['t']) & (z > -B['t'] - B['rib_h'])
            for k in (-200, 0, 200):
                rib |= zr & (np.abs(y - k) < B['rib_w'] / 2) & (np.abs(x) < hx - 20)
                rib |= zr & (np.abs(x - k) < B['rib_w'] / 2) & (np.abs(y) < hy - 20)
        col = (np.abs(x) < Cc['x'] / 2) & (y > Cc['y0']) & (y < Cc['y0'] + Cc['y']) & (z > 0) & (z < Cc['z'])
        gus = np.zeros_like(x, bool)
        if gussets:
            y0 = Cc['y0'] + Cc['y']
            for s in (1, -1):
                xin = (s * x > Cc['x'] / 2 - G['t']) & (s * x < Cc['x'] / 2)
                gus |= xin & (y > y0) & (y < y0 + G['len']) & (z > 0) & (z < G['h'] * (1 - (y - y0) / G['len']))
        return plate | rib | col | gus
    return f

def frame_mesh(ribs=True, gussets=True):
    B, Cc, G = P.BASE, P.COLUMN, P.GUSSET
    hx, hy = B['x'] / 2, B['y'] / 2
    xb = [-hx, hx, -hx + 20, hx - 20, -Cc['x'] / 2, Cc['x'] / 2, -Cc['x'] / 2 + G['t'], Cc['x'] / 2 - G['t'], -240, 240, -75, 75, -55, 55, 0]
    for k in (-200, 0, 200):
        xb += [k - 10, k + 10]
    yb = [-hy, hy, -hy + 20, hy - 20, Cc['y0'], Cc['y0'] + Cc['y'], Cc['y0'] + Cc['y'] + G['len'], -240, 240, -60, 60, -75, 75, 0]
    for k in (-200, 0, 200):
        yb += [k - 10, k + 10]
    zb = [-B['t'] - B['rib_h'], -B['t'], 0, Cc['z'], G['h'], 171.5, 231.5, 311.7, 347.2]
    xb += [-68.5, -41.5, 41.5, 68.5, -35, 35]
    xs = np.unique(np.concatenate([grid([v for v in xb if abs(v) >= 100], 30.0), grid([v for v in xb if abs(v) <= 100], 12.0)]))
    ys = grid(yb, 30.0)
    zs = np.unique(np.concatenate([grid([-60, -40, -20], 20.0), grid([-20, -10, 0], 10.0),
                                   grid([0, 154.5, 188.4, 214.5, 248.4, 311.7, 347.2, 400, 200], 12.0)]))
    return voxel_mesh(xs, ys, zs, frame_inside(ribs, gussets))

def frame_analysis(ribs=True, gussets=True, tag=''):
    Al = P.MAT['Al6061']
    E = Al['E'] * 1e6; nu = 0.33; rho = Al['rho'] * 1e9     # SI: Pa, kg/m3
    m = frame_mesh(ribs, gussets).scaled(1e-3)               # m
    e = ElementVector(ElementHexS2())
    ib = Basis(m, e, intorder=4)
    a, lam, mu = elastic_forms(E, nu)
    K = asm(a, ib).tocsr()
    M = (rho * asm(mass, ib)).tocsr()
    X = ib.doflocs                                           # (3, ndof) 좌표 (m)
    comp = np.tile([0, 1, 2], X.shape[1] // 3) if False else None
    nd = ib.N
    # 성분 판별
    dofx = ib.nodal_dofs[0]; dofy = ib.nodal_dofs[1]; dofz = ib.nodal_dofs[2]
    pts = m.p                                                # 꼭짓점 좌표 (m), nodal_dofs는 꼭짓점 기준
    def near(cond):
        return np.nonzero(cond(pts[0] * 1e3, pts[1] * 1e3, pts[2] * 1e3))[0]
    # 방진 패드: 리브 하면 모서리 근처 (z = -60), 수직 300 N/mm, 수평 100 N/mm (각 패드)
    zbot = pts[2].min() * 1e3
    Kp = sp.lil_matrix((nd, nd))
    for sx in (1, -1):
        for sy in (1, -1):
            idx = near(lambda x, y, z: (np.abs(x - sx * 240) < 25) & (np.abs(y - sy * 240) < 25) & (np.abs(z - zbot) < 1e-6))
            if len(idx) == 0:
                idx = near(lambda x, y, z: (np.abs(z - zbot) < 1e-6) & ((x - sx * 240) ** 2 + (y - sy * 240) ** 2 < 60 ** 2))
            for dofs, kk in ((dofz, 300e3), (dofx, 100e3), (dofy, 100e3)):
                for i in idx:
                    Kp[dofs[i], dofs[i]] += kk / len(idx)
    Kf = (K + Kp.tocsr()).tocsr()
    # 집중 질량
    Mx = sp.lil_matrix((nd, nd))
    def addmass(mass_kg, cond):
        idx = near(cond)
        for d in (dofx, dofy, dofz):
            for i in idx:
                Mx[d[i], d[i]] += mass_kg / len(idx)
        return len(idx)
    face = P.COLUMN['y0']
    addmass(1.78 + 0.6, lambda x, y, z: (np.abs(y - face) < 1e-6) & (np.abs(x) < 70) & (z > 150) & (z < 360))   # Z 가동부 + 서포트·레일
    addmass(0.45, lambda x, y, z: (np.abs(z - 400) < 1e-6) & (np.abs(x) < 40))                                  # 모터
    addmass(3.5, lambda x, y, z: (np.abs(z) < 1e-6) & (np.abs(x) < 140) & (np.abs(np.abs(y) - 60) < 15))       # X축·UVW·척
    addmass(2.0, lambda x, y, z: (np.abs(z) < 1e-6) & (x > 100) & (x < 250) & (y > 185) & (y < 270))           # 제어함
    addmass(3.0, lambda x, y, z: (np.abs(z) < 1e-6) & ((np.abs(np.abs(x) - 270) < 12) | (np.abs(np.abs(y) - 270) < 12)))  # 커버
    Mt = (M + Mx.tocsr()).tocsr()
    # ---- 정적: 50 N 본딩 하중 쌍 (Z 어셈블리 자유물체도로 컬럼면에 전달)
    f = np.zeros(nd)
    def addforce(Fv, comp, cond):
        idx = near(cond)
        d = (dofx, dofy, dofz)[comp]
        for i in idx:
            f[d[i]] += Fv / len(idx)
        return idx
    # 하중은 실제 체결 면적에 분포: BSW10 장착면(70×35), LM 블록 4개(27×33.9, 블록 중심 z 171.5/231.5, x ±55)
    i_bsw = addforce(+50.0, 2, lambda x, y, z: (np.abs(y - face) < 1e-6) & (np.abs(x) <= 35 + 1e-6) & (z >= 311.7 - 1e-6) & (z <= 347.2 + 1e-6))
    Fy = 50.0 * 85.0 / 60.0
    blk = lambda zc: (lambda x, y, z: (np.abs(y - face) < 1e-6) & (np.abs(np.abs(x) - 55) <= 13.5 + 1e-6) & (np.abs(z - zc) <= 16.95 + 1e-6))
    # 자유물체도: 어셈블리에 툴 +50 N(y=0), 나사 −50 N(y=85) → 레일 반력 우력. 컬럼은 그 반작용(아래 −, 위 +)을 받음
    i_r1 = addforce(-Fy, 1, blk(171.5))
    i_r2 = addforce(+Fy, 1, blk(231.5))
    # BSW 하중 작용선(y=85)과 장착면(y=110) 차이 보정 우력 50 N × 25 mm
    Fc = 50.0 * 25.0 / (347.2 - 311.7)
    addforce(-Fc, 1, lambda x, y, z: (np.abs(y - face) < 1e-6) & (np.abs(x) <= 35 + 1e-6) & (np.abs(z - 311.7) < 1e-6))
    addforce(+Fc, 1, lambda x, y, z: (np.abs(y - face) < 1e-6) & (np.abs(x) <= 35 + 1e-6) & (np.abs(z - 347.2) < 1e-6))
    i_sub = addforce(-50.0, 2, lambda x, y, z: (np.abs(z) < 1e-6) & (np.abs(x) < 60) & (np.abs(np.abs(y) - 60) < 15))
    u = spsolve(Kf.tocsc(), f)
    ux, uy, uz = u[dofx], u[dofy], u[dofz]
    avg = lambda arr, idx: float(np.mean(arr[idx]))
    uz_bsw = avg(uz, i_bsw); uy1 = avg(uy, i_r1); uy2 = avg(uy, i_r2); uz_sub = avg(uz, i_sub); uy_sub = avg(uy, i_sub)
    th = -(uy2 - uy1) / ((231.5 - 171.5) * 1e-3)
    y_tool, y_bsw, z_tool, z_mid = 0.0, 85.0, P.ZT_BOND, (171.5 + 231.5) / 2
    uz_tool = uz_bsw + th * (y_tool - y_bsw) * 1e-3
    uy_tool = (uy1 + uy2) / 2 - th * (z_tool - z_mid) * 1e-3
    d_rel = (uz_tool - uz_sub)             # m, 툴이 기판에서 멀어지는 쪽 +
    lat = uy_tool - uy_sub
    # ---- 모달
    nev = 10
    w2, V = eigsh(Kf.tocsc(), k=nev, M=Mt.tocsc(), sigma=0, which='LM')
    order = np.argsort(w2); w2 = w2[order]; V = V[:, order]
    fr = np.sqrt(np.clip(w2, 0, None)) / (2 * np.pi)
    desc = []
    for k in range(nev):
        v = V[:, k]
        top = near(lambda x, y, z: (np.abs(z - 400) < 1e-6))
        base = near(lambda x, y, z: (np.abs(z) < 1e-6))
        a_top = np.array([np.mean(np.abs(v[dofx][top])), np.mean(np.abs(v[dofy][top])), np.mean(np.abs(v[dofz][top]))])
        a_base = np.array([np.mean(np.abs(v[dofx][base])), np.mean(np.abs(v[dofy][base])), np.mean(np.abs(v[dofz][base]))])
        rz = np.std(v[dofz][base]) / (np.mean(np.abs(v[dofz][base])) + 1e-12)
        if fr[k] < 60:
            kind = '방진 패드 위 강체 모드'
        elif a_top.max() > 3 * a_base.max():
            kind = '컬럼 ' + ['좌우(x) 굽힘', '앞뒤(y) 굽힘', '수직'][int(np.argmax(a_top))]
        elif rz > 0.8:
            kind = '베이스 판 굽힘/비틀림'
        else:
            kind = '방진 패드 위 강체 운동'
        desc.append(kind)
    res = dict(n_elements=int(m.nelements), n_dof=int(nd), k_frame_N_per_mm=50.0 / (d_rel * 1e3) if d_rel != 0 else None,
               defl_rel_um=d_rel * 1e6, lateral_rel_um=lat * 1e6, uz_tool_um=uz_tool * 1e6, uz_sub_um=uz_sub * 1e6,
               modes_Hz=[float(x) for x in fr], dbg=dict(uy1_um=uy1*1e6, uy2_um=uy2*1e6, theta_urad=th*1e6, uy_sub_um=uy_sub*1e6, uz_bsw_um=uz_bsw*1e6), mode_kind=desc, frame_mass_kg=float(rho * m.volume() if hasattr(m, 'volume') else 0))
    if tag == '':
        plot_frame(m, ib, u, V, fr, desc, dofx, dofy, dofz)
    return res

def plot_frame(m, ib, u, V, fr, desc, dofx, dofy, dofz):
    plt = plt_setup()
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    bnd = m.boundary_facets()
    F = m.facets[:, bnd]                                     # 4 정점 (hex 면)
    P0 = m.p.T * 1e3
    def draw(ax, disp, scale, title, col):
        D = np.stack([disp[0], disp[1], disp[2]], 1) * 1e3 * scale
        polys = [(P0[q] + D[q])[[0, 1, 3, 2]] for q in F.T]
        mag = np.linalg.norm(np.stack([disp[0], disp[1], disp[2]], 1), axis=1)
        val = np.array([mag[q].mean() for q in F.T]); val = val / (val.max() + 1e-30)
        cm = plt.get_cmap(col)
        pc = Poly3DCollection(polys, facecolors=cm(0.15 + 0.8 * val), edgecolors=(0, 0, 0, 0.08), linewidths=0.2)
        ax.add_collection3d(pc)
        ax.set_xlim(-300, 300); ax.set_ylim(-300, 300); ax.set_zlim(-100, 450); ax.set_box_aspect((600, 600, 550))
        ax.view_init(18, -60); ax.set_title(title, fontsize=10); ax.set_axis_off()
    fig = plt.figure(figsize=(16, 6))
    us = (u[dofx], u[dofy], u[dofz])
    sc = 25.0 / (max(np.abs(np.concatenate(us)).max(), 1e-30) * 1e3)
    ax = fig.add_subplot(1, 3, 1, projection='3d'); draw(ax, us, sc, f'50 N 본딩 하중 쌍 변형 (×{sc:,.0f})', 'viridis')
    struct = [k for k in range(len(fr)) if fr[k] >= 60][:2]
    for j, k in enumerate(struct):
        v = V[:, k]; vs = (v[dofx], v[dofy], v[dofz]); s2 = 30.0 / (max(np.abs(np.concatenate(vs)).max(), 1e-30) * 1e3)
        ax = fig.add_subplot(1, 3, 2 + j, projection='3d'); draw(ax, vs, s2, f'모드 {k+1}: {fr[k]:.0f} Hz ({desc[k]})', 'plasma')
    fig.suptitle('3D 고체 FEA (20절점 육면체, 베이스+리브+컬럼+거싯, 방진 패드 스프링, 집중질량) — 가정: 선형 탄성·완전 결합', fontsize=11)
    fig.tight_layout(); fig.savefig(OUT / 'fig_fea3d_frame.png', dpi=120); plt.close(fig)

# ================================================================ B. 헤드 3D 열-구조
def head_analysis():
    H = P.HEAD; off = P.head_offsets()
    mats = {'tool': 'SiC', 'heater': 'AlN', 'macor': 'MACOR', 'jacket': 'Al6061', 'loadcell': 'SUS304'}
    sizes = {'tool': H['tool'][:2], 'heater': H['heater'][:2], 'macor': H['macor'][:2], 'jacket': H['jacket'][:2], 'loadcell': (26.6, 26.6)}
    zr = {k: (off[k], off[k] + (H[k][2] if k != 'loadcell' else H[k][1])) for k in mats}
    xb = [0.0]
    for k, (a, b) in sizes.items():
        xb += [a / 2]
    xb += [12, 3, 15]                                        # 유로 위치(y = 0, ±12, Ø6) 근사
    xs = grid(sorted(set(xb)), 2.0); xs = np.unique(np.concatenate([-xs, xs]))
    zb = sorted({v for ab in zr.values() for v in ab} | {zr['jacket'][0] + 4.5, zr['jacket'][0] + 10.5})
    zs = grid(zb, 1.0)
    def which(x, y, z):
        lab = np.full(x.shape, -1)
        for i, k in enumerate(mats):
            hx, hy = sizes[k][0] / 2, sizes[k][1] / 2
            inside = (np.abs(x) < hx) & (np.abs(y) < hy) & (z > zr[k][0]) & (z < zr[k][1])
            lab[inside] = i
        return lab
    m0 = MeshHex.init_tensor(xs, xs, zs)
    c = m0.p[:, m0.t].mean(axis=1)
    lab = which(c[0], c[1], c[2])
    # 유로(y=0,±12 / Ø6 ≈ 6×6 정사각) 셀 제거
    zc0 = zr['jacket'][0] + 7.5
    chan = (lab == 3) & (np.abs(c[2] - zc0) < 3) & ((np.abs(c[1]) < 3) | (np.abs(np.abs(c[1]) - 12) < 3)) & (np.abs(c[0]) < 17)
    keep = np.nonzero((lab >= 0) & ~chan)[0]
    m = m0.restrict(keep).scaled(1e-3)
    lab = lab[keep]
    names = list(mats)
    # 열전도: P1 육면체
    e1 = ElementHex1()
    @BilinearForm
    def lap(u, v, w):
        return dot(grad(u), grad(v))
    Kt = sp.csr_matrix((m.nvertices, m.nvertices))
    for i, k in enumerate(names):
        idx = np.nonzero(lab == i)[0]
        if len(idx):
            Kt = Kt + P.MAT[mats[k]]['k'] * asm(lap, Basis(m, e1, elements=idx))
    # 경계: 유로 벽 → 물(25°C) h_w, 외표면 → 대류+복사 등가 h=25 W/m2K(25°C), 히터 층 정점 = 400°C (Dirichlet)
    from skfem import FacetBasis
    @BilinearForm
    def robin(u, v, w):
        return w.h * u * v
    @LinearForm
    def robin_rhs(v, w):
        return w.h * w.Tinf * v
    bf = m.boundary_facets()
    fc = m.p[:, m.facets[:, bf]].mean(axis=1) * 1e3
    in_chan = (np.abs(fc[2] - zc0) <= 3.01) & (np.abs(fc[0]) <= 17.01) & ((np.abs(fc[1]) <= 3.01) | (np.abs(np.abs(fc[1]) - 12) <= 3.01)) & (np.abs(fc[0]) < 19.9) & (np.abs(fc[1]) < 19.9)
    hw = 3284.0                                             # 1 L/min 난류 (tcb_calcs)
    fb_w = FacetBasis(m, e1, facets=bf[in_chan]); fb_a = FacetBasis(m, e1, facets=bf[~in_chan])
    A = Kt + asm(robin, fb_w, h=hw) + asm(robin, fb_a, h=25.0)
    rhs = asm(robin_rhs, fb_w, h=hw, Tinf=25.0) + asm(robin_rhs, fb_a, h=25.0, Tinf=25.0)
    zh = (zr['heater'][0] + zr['heater'][1]) / 2 * 1e-3
    pz = m.p[2]
    hn = np.nonzero((np.abs(pz - zh) < 0.6e-3) & (np.abs(m.p[0]) <= 0.010 + 1e-9) & (np.abs(m.p[1]) <= 0.010 + 1e-9))[0]
    T = np.zeros(m.nvertices); T[hn] = 400.0
    T = T + 0
    Tsol = skfem.solve(*condense(A, rhs, x=T, D=hn))
    # 열팽창 구조해석 (P1 벡터, 재료별)
    ev = ElementVector(ElementHex1())
    vb = Basis(m, ev)
    tb = Basis(m, e1)
    Ks = sp.csr_matrix((vb.N, vb.N)); fth = np.zeros(vb.N)
    Tf = tb.interpolate(Tsol)
    for i, k in enumerate(names):
        idx = np.nonzero(lab == i)[0]
        if not len(idx):
            continue
        mt = P.MAT[mats[k]]; E = mt['E'] * 1e6; nu = 0.25 if k in ('tool', 'heater', 'macor') else 0.3; al = mt['cte']
        a, lam, mu = elastic_forms(E, nu)
        b_i = Basis(m, ev, elements=idx); t_i = Basis(m, e1, elements=idx)
        Ks = Ks + asm(a, b_i)
        @LinearForm
        def th(v, w):
            dT = w.T - 25.0
            return (3 * lam + 2 * mu) * al * dT * trace(sym_grad(v))
        fth = fth + asm(th, b_i, T=t_i.interpolate(Tsol))
    # 구속: 상단(로드셀 윗면) 고정
    top = np.nonzero(np.abs(m.p[2] - m.p[2].max()) < 1e-9)[0]
    D = vb.nodal_dofs[:, top].ravel()
    usol = skfem.solve(*condense(Ks, fth, D=D))
    uzv = usol[vb.nodal_dofs[2]]
    bot = np.nonzero(np.abs(m.p[2] - m.p[2].min()) < 1e-9)[0]         # 툴 하면
    tool_dz = float(-np.mean(uzv[bot]) * 1e6)                            # 아래로 늘어나는 양 (μm)
    tilt = float((uzv[bot].max() - uzv[bot].min()) * 1e6)
    lc = np.nonzero((m.p[2] * 1e3 > zr['loadcell'][0] - 1e-6))[0]
    jk = np.nonzero((m.p[2] * 1e3 > zr['jacket'][0]) & (m.p[2] * 1e3 < zr['jacket'][1]))[0]
    toolT = np.nonzero(m.p[2] * 1e3 < zr['tool'][1] + 1e-6)[0]
    res = dict(n_cells=int(m.nelements), T_loadcell_max=float(Tsol[lc].max()), T_jacket_max=float(Tsol[jk].max()),
               T_tool_bottom=float(Tsol[bot].mean()), tool_growth_um=tool_dz, tool_face_nonflat_um=tilt,
               Q_note='히터 정점 400°C 고정, 유로 벽 h=3,284 W/m2K(25°C), 외표면 h=25 W/m2K 등가')
    plot_head(m, Tsol, usol, vb, zr)
    return res

def plot_head(m, T, u, vb, zr):
    plt = plt_setup()
    fig, axs = plt.subplots(1, 2, figsize=(14, 6))
    # y=0 근처 단면의 셀 중심 온도
    c = m.p[:, m.t].mean(axis=1) * 1e3
    Tc = T[m.t].mean(axis=0)
    sel = np.abs(c[1]) < 1.5
    sc = axs[0].scatter(c[0][sel], c[2][sel], c=Tc[sel], cmap='inferno', s=18, marker='s')
    fig.colorbar(sc, ax=axs[0], label='온도 [°C]')
    axs[0].set_title('헤드 단면(y≈0) 3D 정상상태 온도 — 히터 400°C, 수랭 1 L/min'); axs[0].set_xlabel('x [mm]'); axs[0].set_ylabel('z [mm] (툴 하면 = 0)')
    axs[0].set_aspect('equal')
    uz = u[vb.nodal_dofs[2]] * 1e6
    uc = uz[m.t].mean(axis=0)
    sc2 = axs[1].scatter(c[0][sel], c[2][sel], c=uc[sel], cmap='coolwarm', s=18, marker='s')
    fig.colorbar(sc2, ax=axs[1], label='z 변위 [μm] (상단 고정)')
    axs[1].set_title('열팽창 z 변위 (음수 = 아래로 신장)'); axs[1].set_xlabel('x [mm]'); axs[1].set_aspect('equal')
    for ax in axs:
        for k, (a, b) in zr.items():
            ax.axhline(b, color='w' if ax is axs[0] else 'k', lw=0.3, alpha=0.5)
    fig.suptitle('헤드 스택 3D 열-구조 해석 (P1 육면체, 재료별: SiC·AlN·MACOR·Al·SUS) — 가정 물성, 접촉 열저항 무시(완전 결합)', fontsize=11)
    fig.tight_layout(); fig.savefig(OUT / 'fig_fea3d_head.png', dpi=120); plt.close(fig)

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    import time
    t0 = time.time()
    R['frame'] = frame_analysis(True, True, '')
    print('frame', round(time.time() - t0, 1), 's', {k: v for k, v in R['frame'].items() if k != 'mode_kind'})
    R['frame_no_ribs'] = frame_analysis(False, True, 'noribs')
    R['frame_no_gussets'] = frame_analysis(True, False, 'nogus')
    print('variants', round(time.time() - t0, 1))
    R['head'] = head_analysis()
    print('head', R['head'])
    (OUT / 'fea3d_results.json').write_text(json.dumps(R, ensure_ascii=False, indent=1), encoding='utf-8')

if __name__ == '__main__':
    main()
