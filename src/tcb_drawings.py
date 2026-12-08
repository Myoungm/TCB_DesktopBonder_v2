"""2D 가공 도면 생성 (CAD 형상의 은선 처리 투상 + 치수·공차·기하공차·표면거칠기·표제란).

사용: python tcb_drawings.py [출력폴더]   → drawing_<도번>.pdf / .png
투상법: 3각법(KS B 0001). 치수 단위 mm. 일반공차 KS B ISO 2768-mK.
형상은 tcb_cad.build()의 부품을 그대로 투상하므로 3D 모델과 치수가 일치한다.
"""
import sys
from pathlib import Path
import numpy as np
import cadquery as cq
import tcb_params as P
import tcb_cad as C

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / 'TCB_design'

def plt_setup():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    names = {f.name for f in font_manager.fontManager.ttflist}
    plt.rcParams['font.family'] = [n for n in ('Malgun Gothic', 'Noto Sans CJK JP', 'DejaVu Sans') if n in names] + ['DejaVu Sans']
    plt.rcParams['axes.unicode_minus'] = False
    return plt

# ---------------------------------------------------------------- HLR
def hlr(shape, vdir, xdir):
    from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
    from OCP.HLRAlgo import HLRAlgo_Projector
    from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopoDS import TopoDS
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    algo = HLRBRep_Algo(); algo.Add(shape.wrapped)
    algo.Projector(HLRAlgo_Projector(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(*vdir), gp_Dir(*xdir))))
    algo.Update(); algo.Hide()
    h = HLRBRep_HLRToShape(algo)
    res = {'vis': [], 'hid': []}
    for key, comps in (('vis', (h.VCompound(), h.OutLineVCompound(), h.Rg1LineVCompound())), ('hid', (h.HCompound(), h.OutLineHCompound()))):
        for comp in comps:
            if comp is None or comp.IsNull():
                continue
            ex = TopExp_Explorer(comp, TopAbs_EDGE)
            while ex.More():
                e = TopoDS.Edge_s(ex.Current())
                c = BRepAdaptor_Curve(e)
                u0, u1 = c.FirstParameter(), c.LastParameter()
                n = 2 if c.GetType() == 0 else 40
                pts = [c.Value(u0 + (u1 - u0) * i / (n - 1)) for i in range(n)]
                res[key].append(np.array([[p.X(), p.Y()] for p in pts]))
                ex.Next()
    return res

VIEWS = {'front': ((0, -1, 0), (1, 0, 0)), 'top': ((0, 0, 1), (1, 0, 0)), 'right': ((1, 0, 0), (0, 1, 0))}

# ---------------------------------------------------------------- 그리기 도구
class Sheet:
    def __init__(self, plt, title):
        self.plt = plt
        self.fig = plt.figure(figsize=(420 / 25.4, 297 / 25.4))
        self.ax = self.fig.add_axes([0, 0, 1, 1]); self.ax.set_xlim(0, 420); self.ax.set_ylim(0, 297); self.ax.set_aspect('equal'); self.ax.axis('off')
        a = self.ax
        a.add_patch(plt.Rectangle((10, 10), 400, 277, fill=False, lw=1.4))
        self.title = title
    def view(self, res, ox, oy, s, label=None):
        for pl in res['hid']:
            self.ax.plot(ox + pl[:, 0] * s, oy + pl[:, 1] * s, color='#555', lw=0.45, ls=(0, (3, 2)))
        for pl in res['vis']:
            self.ax.plot(ox + pl[:, 0] * s, oy + pl[:, 1] * s, color='k', lw=0.9)
        if label:
            xs = np.concatenate([p[:, 0] for p in res['vis']]); ys = np.concatenate([p[:, 1] for p in res['vis']])
            self.ax.text(ox + xs.mean() * s, oy + ys.min() * s - 9, label, ha='center', fontsize=8, color='#333')
    def center(self, x0, y0, x1, y1):
        self.ax.plot([x0, x1], [y0, y1], color='#c33', lw=0.4, ls=(0, (8, 2, 1, 2)))
    def _arrow(self, x0, y0, x1, y1):
        self.ax.annotate('', xy=(x1, y1), xytext=(x0, y0), arrowprops=dict(arrowstyle='<|-|>', lw=0.5, color='k', mutation_scale=7, shrinkA=0, shrinkB=0))
    def dim_h(self, xa, xb, y_part, y_dim, text):
        for x in (xa, xb):
            self.ax.plot([x, x], [y_part + np.sign(y_dim - y_part) * 1, y_dim + np.sign(y_dim - y_part) * 1.5], color='k', lw=0.35)
        self._arrow(xa, y_dim, xb, y_dim)
        self.ax.text((xa + xb) / 2, y_dim + 1.0, text, ha='center', va='bottom', fontsize=7.5)
    def dim_v(self, ya, yb, x_part, x_dim, text):
        for y in (ya, yb):
            self.ax.plot([x_part + np.sign(x_dim - x_part) * 1, x_dim + np.sign(x_dim - x_part) * 1.5], [y, y], color='k', lw=0.35)
        self._arrow(x_dim, ya, x_dim, yb)
        self.ax.text(x_dim - 1.0, (ya + yb) / 2, text, ha='right', va='center', fontsize=7.5, rotation=90)
    def note(self, x, y, xt, yt, text):
        self.ax.annotate(text, xy=(x, y), xytext=(xt, yt), fontsize=7.5, arrowprops=dict(arrowstyle='-|>', lw=0.45, color='k', mutation_scale=6),
                         va='center')
    def gdt(self, x, y, sym, tol, datums='', lead=None):
        """기하공차 기입 틀: [기호 | 공차 | 데이텀]."""
        cells = [sym, tol] + ([d for d in datums.split(',')] if datums else [])
        widths = [7, max(12, 2.2 * len(tol) + 4)] + [6] * (len(cells) - 2)
        cx = x
        for c, w in zip(cells, widths):
            self.ax.add_patch(self.plt.Rectangle((cx, y), w, 6, fill=False, lw=0.6))
            self.ax.text(cx + w / 2, y + 3, c, ha='center', va='center', fontsize=7.5, family=['DejaVu Sans'] if c == sym else None)
            cx += w
        if lead:
            self.ax.annotate('', xy=lead, xytext=(x, y + 3), arrowprops=dict(arrowstyle='-|>', lw=0.45, mutation_scale=6))
    def datum(self, x, y, letter, dx=0, dy=-8):
        self.ax.add_patch(self.plt.Polygon([[x - 2, y], [x + 2, y], [x, y - 2.5]], closed=True, color='k'))
        self.ax.plot([x, x + dx], [y - 2.5, y + dy + 3], color='k', lw=0.5)
        self.ax.add_patch(self.plt.Rectangle((x + dx - 3, y + dy - 3), 6, 6, fill=False, lw=0.6))
        self.ax.text(x + dx, y + dy, letter, ha='center', va='center', fontsize=8)
    def rough(self, x, y, text, rot=0):
        self.ax.plot([x - 2, x, x + 4.5], [y + 2.5, y, y + 6], color='k', lw=0.6)
        self.ax.plot([x - 2, x + 1.5], [y + 2.5, y + 2.5], color='k', lw=0.6)
        self.ax.text(x + 5, y + 5, text, fontsize=7, va='bottom')
    def notes(self, lines, x=16, y=95):
        self.ax.text(x, y, '주기 (NOTES)', fontsize=9, weight='bold', va='top')
        for i, l in enumerate(lines):
            self.ax.text(x, y - 6 - i * 5.2, f'{i+1}. {l}', fontsize=7.5, va='top')
    def title_block(self, dwg_no, name, mat, qty, scale, finish, extra=''):
        a = self.ax; x0, y0, w = 250, 10, 160
        rows = [('도번', dwg_no), ('품명', name), ('재질', mat), ('수량', qty), ('척도', scale), ('표면처리', finish),
                ('투상법', '3각법 (KS B 0001)'), ('일반공차', 'KS B ISO 2768-mK'), ('단위', 'mm'),
                ('프로젝트', '교육용 데스크톱 TCB (PBL 캡스톤)'), ('작성일', '2026-11-09'), ('비고', extra or '개념 설계 도면 — 실제 가공 전 검도 필요')]
        h = 5.6
        for i, (k, v) in enumerate(rows[::-1]):
            yy = y0 + i * h
            a.add_patch(self.plt.Rectangle((x0, yy), 25, h, fill=False, lw=0.6)); a.add_patch(self.plt.Rectangle((x0 + 25, yy), w - 25, h, fill=False, lw=0.6))
            a.text(x0 + 12.5, yy + h / 2, k, ha='center', va='center', fontsize=7)
            a.text(x0 + 27, yy + h / 2, v, ha='left', va='center', fontsize=7.5, weight='bold' if k in ('도번', '품명') else None)
        a.text(415, 292, self.title, ha='right', va='top', fontsize=8, color='#666')
    def save(self, stem):
        self.fig.savefig(OUT / f'{stem}.pdf'); self.fig.savefig(OUT / f'{stem}.png', dpi=110); self.plt.close(self.fig)

def local(shape, dx=0, dy=0, dz=0):
    return shape.val().moved(cq.Location(cq.Vector(dx, dy, dz)))

# ---------------------------------------------------------------- 1. MACOR 단열 스페이서
def drawing_macor(parts, zt, plt):
    off = P.head_offsets()
    shp = local(parts['macor_insulator']['shape'], 0, 0, -(zt + off['macor']))
    s = 3.0
    sh = Sheet(plt, 'TCB-HD-003 MACOR 단열 스페이서')
    fx, fy = 110, 140
    sh.view(hlr(shp, *VIEWS['front']), fx, fy, s, '정면도')
    sh.view(hlr(shp, *VIEWS['top']), fx, fy + 12 * s + 20 + 15 * s, s, '평면도')
    sh.view(hlr(shp, *VIEWS['right']), fx + 15 * s + 40 + 15 * s, fy, s, '우측면도')
    ty = fy + 12 * s + 20 + 15 * s
    sh.center(fx - 55, ty, fx + 55, ty); sh.center(fx, ty - 52, fx, ty + 52)
    W, T = P.HEAD['macor'][0], P.HEAD['macor'][2]
    sh.dim_h(fx - W / 2 * s, fx + W / 2 * s, fy, fy - 14, f'{W:.0f} ±0.05')
    sh.dim_v(fy, fy + T * s, fx - W / 2 * s, fx - W / 2 * s - 14, f'{T:.0f} ±0.02')
    sh.dim_h(fx - 11 * s, fx + 11 * s, ty + 6 * s, ty + 6 * s + 10, '22 ±0.05')
    sh.dim_v(ty - 6 * s, ty + 6 * s, fx + 15 * s, fx + 15 * s + 14, '12 ±0.05')
    sh.note(fx + 11 * s, ty + 6 * s, fx + 75, ty + 35, '4-Ø3.4 관통 (M3 볼트 + 세라믹 와셔)')
    sh.note(fx + 14.5 * s, ty - 14.5 * s, fx + 75, ty - 30, 'C1 (수직 모서리 4곳), 기타 모서리 C0.3')
    sh.datum(fx - 20, fy, 'A', dx=-12, dy=-6)
    sh.gdt(fx + 60, fy - 22, '⏥', '0.005', lead=(fx + 30, fy))
    sh.gdt(fx + 60, fy + T * s + 8, '∥', '0.01', 'A', lead=(fx + 30, fy + T * s))
    sh.rough(fx - 45, fy + T * s + 2, 'Ra 0.4 (상·하 접촉면)')
    sh.rough(fx + W / 2 * s + 4, fy + T * s / 2, 'Ra 1.6')
    sh.notes(['재질: MACOR 가공성 유리세라믹 (k ≈ 1.46 W/m·K, 최고 사용 800°C 등급) — 열차단 기능 부품',
              '상·하면 평면도·평행도는 히터 하중 분포와 툴 평행도를 결정한다 (하중 1~50 N 전달).',
              '가공: 초경/다이아몬드 공구, 습식, 모서리 칩핑 방지를 위해 C0.3 이상 모따기.',
              '체결: M3 SUS 볼트 + 세라믹 와셔, 토크 0.3 N·m 이하 (취성 재료 국부 파손 방지).',
              '두께 12 mm 근거: 1D 열해석에서 냉각수 1 L/min일 때 로드셀 28°C (calc_report 4절).',
              '구멍 위치는 냉각 자켓 유로(y = 0, ±12)와 겹치지 않도록 y = ±6에 배치.'])
    sh.title_block('TCB-HD-003', 'MACOR 단열 스페이서', 'MACOR (Corning)', '1', '3:1', '없음 (세척 후 건조)')
    sh.save('drawing_TCB-HD-003_MACOR')

# ---------------------------------------------------------------- 2. 수랭 자켓
def drawing_jacket(parts, zt, plt):
    off = P.head_offsets()
    shp = local(parts['cooling_jacket']['shape'], 0, 0, -(zt + off['jacket']))
    s = 2.5
    sh = Sheet(plt, 'TCB-HD-004 수랭 자켓')
    fx, fy = 105, 125
    W, T = P.HEAD['jacket'][0], P.HEAD['jacket'][2]
    sh.view(hlr(shp, *VIEWS['front']), fx, fy, s, '정면도')
    ty = fy + T * s + 22 + W / 2 * s
    sh.view(hlr(shp, *VIEWS['top']), fx, ty, s, '평면도 (은선: 냉각 유로)')
    rx = fx + W / 2 * s + 45 + W / 2 * s
    sh.view(hlr(shp, *VIEWS['right']), rx, fy, s, '우측면도')
    sh.dim_h(fx - W / 2 * s, fx + W / 2 * s, fy, fy - 14, f'{W:.0f} ±0.1')
    sh.dim_v(fy, fy + T * s, fx - W / 2 * s, fx - W / 2 * s - 14, f'{T:.0f} ±0.05')
    sh.dim_v(fy, fy + 7.5 * s, fx + W / 2 * s, fx + W / 2 * s + 10, '7.5')
    sh.dim_v(ty - 12 * s, ty, fx + W / 2 * s, fx + W / 2 * s + 12, '12')
    sh.dim_v(ty, ty + 12 * s, fx + W / 2 * s, fx + W / 2 * s + 12, '12')
    sh.dim_h(fx - 15 * s, fx + 15 * s, ty - W / 2 * s, ty - W / 2 * s - 8, '30 (교차 드릴 위치)')
    sh.note(fx - 20 * s, ty - 12 * s, fx - 88, ty - 32, 'IN: M5 피팅\n(−x면, y=−12)')
    sh.note(fx + 20 * s, ty + 12 * s, fx + 75, ty + 40, 'OUT: M5 원터치 피팅 (+x면, y=+12)')
    sh.note(fx + 15 * s, ty - W / 2 * s, fx + 75, ty - 20, 'Ø6 교차 드릴 2곳 — 끝단 플러그 + 실란트')
    sh.datum(fx + 12, fy, 'A', dx=12, dy=-6)
    sh.gdt(fx + 120, fy + T * s + 6, '⏥', '0.01', lead=(fx + 40, fy + T * s))
    sh.gdt(fx + 120, fy - 18, '∥', '0.02', 'A', lead=(fx + 35, fy))
    sh.rough(fx - 50, fy + T * s + 2, 'Ra 0.8 (MACOR·로드셀 접촉면)')
    sh.notes(['유로: Ø6 드릴 3패스(총 약 124 mm), 1.0 L/min에서 Re≈4400 난류, h≈3300 W/m²K (calc_report 4절).',
              '정상상태 400°C 히터 연속 유지 시 자켓 ≈29°C, 로드셀 ≈28°C (1D 열해석, 가정 물성).',
              '조립 후 0.5 MPa 공기 누설 시험 1분, 누설 없을 것.',
              '냉각수 유량 스위치(인터록) 미확인 시 히터 전원 차단 — 안전 회로와 연동.',
              '상면 M4 탭 4곳(로드셀 어댑터), 하면 M3 탭 4곳(MACOR 체결, y=±6) — 세부 탭 위치는 조립도 참조.',
              '버 제거 후 유로 내부 세척(칩 잔류 금지).'])
    sh.title_block('TCB-HD-004', '수랭 자켓', 'Al 6061-T6', '1', '5:2', '백색 아노다이징 (유로 내부 제외)')
    sh.save('drawing_TCB-HD-004_cooling_jacket')

# ---------------------------------------------------------------- 3. Z 슬라이더 판
def drawing_slider(parts, zt, plt):
    Z = P.Z_AXIS; sx, sth, sz = Z['slider']
    zs0 = zt + Z['slider_z_from_tool']; ys = P.COLUMN['y0'] - Z['rail_stack'] - sth
    shp = local(parts['z_slider']['shape'], 0, -ys, -zs0)
    s = 1.0
    sh = Sheet(plt, 'TCB-ZA-001 Z 슬라이더 판')
    fx, fy = 110, 118
    sh.view(hlr(shp, *VIEWS['front']), fx, fy, s, '정면도 (전면 = 헤드 암 체결면)')
    rx = fx + sx / 2 * s + 45
    sh.view(hlr(shp, *VIEWS['right']), rx, fy, s, '우측면도')
    sh.dim_h(fx - sx / 2 * s, fx + sx / 2 * s, fy, fy - 14, f'{sx:.0f} ±0.1')
    sh.dim_v(fy, fy + sz * s, fx - sx / 2 * s, fx - sx / 2 * s - 16, f'{sz:.0f} ±0.1')
    sh.dim_h(fx - (Z['rail_x'] + 10) * s, fx + (Z['rail_x'] + 10) * s, fy + sz * s, fy + sz * s + 10, f"{2*(Z['rail_x']+10):.0f}")
    sh.dim_h(fx + (Z['rail_x'] - 10) * s, fx + (Z['rail_x'] + 10) * s, fy, fy - 26, '20')
    sh.dim_v(fy, fy + C.BLOCK_Z[0] * s, fx + sx / 2 * s, fx + sx / 2 * s + 10, f'{C.BLOCK_Z[0]:.0f}')
    sh.dim_v(fy + C.BLOCK_Z[0] * s, fy + C.BLOCK_Z[1] * s, fx + sx / 2 * s, fx + sx / 2 * s + 18, f'{C.BLOCK_Z[1]-C.BLOCK_Z[0]:.0f}')
    sh.dim_v(fy + (C.BLOCK_Z[0] - 7.5) * s, fy + (C.BLOCK_Z[0] + 7.5) * s, fx - sx / 2 * s, fx - sx / 2 * s - 6, '15')
    sh.dim_h(rx, rx + sth * s, fy, fy - 14, f'{sth:.0f} ±0.02')
    sh.note(fx + (Z['rail_x'] + 10) * s, fy + (C.BLOCK_Z[1] + 7.5) * s, 268, 265, '16-Ø3.4 관통, 카운터보어 Ø6.5 깊이 3.3 (M3, LM 블록 SSE2B13: B20×C15)')
    sh.note(fx + 20 * s, fy + (sz / 2 + 6) * s, 268, 245, '4-Ø5.5 관통, 카운터보어 Ø9.5 깊이 5.5 (M5, 너트 브래킷 BNFB1202S-25)')
    sh.note(fx - 20 * s, fy + 22.5 * s, 268, 225, '2-M5 탭 깊이 12 (헤드 암 체결)')
    sh.datum(rx + sth * s, fy + sz * s * 0.25, 'A', dx=14, dy=0)
    sh.datum(fx - sx / 2 * s, fy + 10, 'B', dx=-10, dy=-4)
    sh.datum(fx - 30, fy, 'C', dx=0, dy=-8)
    sh.gdt(268, 180, '⏥', '0.01', lead=(rx + sth * s, fy + sz * s * 0.5))
    sh.gdt(268, 165, '∥', '0.02', 'A', lead=(rx, fy + sz * s * 0.8))
    sh.gdt(268, 205, '⌖', 'Ø0.05', 'A,B,C'); sh.ax.text(268, 200, '↑ 위 구멍 전체 위치도', fontsize=7, va='top')
    sh.gdt(16, fy + sz * s + 8, '⟂', '0.02', 'A', lead=(fx - sx / 2 * s, fy + sz * s * 0.9))
    sh.rough(rx + sth * s + 3, fy + 2, 'Ra 0.8 (블록 체결면 A)')
    sh.rough(fx + sx / 2 * s - 25, fy + sz * s + 18, 'Ra 1.6 (지시 없는 면)')
    sh.notes(['체결면 A(후면)는 LM 블록 4개가 동시에 닿는 기준면 — 평면도 0.01, 연삭 또는 정밀 플라이컷.',
              'LM 블록 구멍 위치는 미스미 SSE2B13-245 정품 STEP의 M3 탭 위치(B20×C15)와 일치 확인.',
              '너트 브래킷 구멍은 미스미 BNFB1202S-25 정품 STEP의 M5 탭 위치에서 가져옴 (±20, +6/−8).',
              '볼스크류 축심(y = 85)은 슬라이더 후면에서 25 mm — BNFB1202S-25 H=25와 BSW10/BUN10 중심높이 25로 일치 확인.',
              '응력 제거 후 마무리 가공, 날카로운 모서리 C0.5.',
              '헤드 하중 50 N, 암 모멘트 ≈3.5 N·m — 블록 허용 모멘트 대비 충분 (calc_report 3절).'], y=82)
    sh.title_block('TCB-ZA-001', 'Z 슬라이더 판', 'Al 6061-T6', '1', '1:1 (A3)', '백색 아노다이징')
    sh.save('drawing_TCB-ZA-001_Z_slider')


# ---------------------------------------------------------------- 4. 컬럼 (끼워맞춤·직각도)
def drawing_column(parts, plt):
    Cc = P.COLUMN
    shp = local(parts['column']['shape'], 0, -Cc['y0'], 0)          # 앞면 y=0, 하면 z=0
    s = 0.5
    sh = Sheet(plt, 'TCB-ST-003 컬럼')
    fx, fy = 110, 62
    sh.view(hlr(shp, *VIEWS['front']), fx, fy, s, '')
    sh.ax.text(fx, fy - 26, '정면도 (앞면 A = Z축 레일·서포트 장착면)', ha='center', fontsize=8, color='#333')
    rx = fx + Cc['x'] / 2 * s + 45
    sh.view(hlr(shp, *VIEWS['right']), rx, fy, s, '')
    sh.ax.text(rx + 15, fy - 26, '우측면도', ha='center', fontsize=8, color='#333')
    sh.dim_h(fx - Cc['x'] / 2 * s, fx + Cc['x'] / 2 * s, fy, fy - 12, f"{Cc['x']:.0f} ±0.1")
    sh.dim_v(fy, fy + Cc['z'] * s, fx - Cc['x'] / 2 * s, fx - Cc['x'] / 2 * s - 14, f"{Cc['z']:.0f} ±0.05")
    sh.dim_h(rx, rx + Cc['y'] * s, fy, fy - 12, f"{Cc['y']:.0f} ±0.05")
    sh.dim_h(fx - P.Z_AXIS['rail_x'] * s, fx + P.Z_AXIS['rail_x'] * s, fy + Cc['z'] * s, fy + Cc['z'] * s + 8, f"{2*P.Z_AXIS['rail_x']:.0f} ±0.02 (레일 간격)")
    sh.note(fx + P.Z_AXIS['rail_x'] * s, fy + 377.5 * s, 175, 288 - 6, '20-M4 깊이 10, 피치 50 (레일 라이저)')
    sh.note(fx - 80 * s, fy + 1, 20, fy - 40, '2-Ø6 H7 깊이 12 (다웰핀, 하면)')
    sh.note(fx + 50 * s, fy + 1, 130, fy - 40, '4-M8 깊이 16 (하면)')
    sh.datum(rx, fy + Cc['z'] * s * 0.55, 'A', dx=-12, dy=0)
    sh.datum(fx + 30 * s, fy, 'B', dx=22, dy=-6)
    sh.gdt(rx + 20, fy + Cc['z'] * s * 0.75, '⏥', '0.01', lead=(rx, fy + Cc['z'] * s * 0.7))
    sh.gdt(rx + 20, fy + Cc['z'] * s * 0.6, '⟂', '0.01', 'B', lead=(rx, fy + Cc['z'] * s * 0.45))
    sh.gdt(rx + 20, fy + 20, '⏥', '0.01', lead=(rx + Cc['y'] * s / 2, fy))
    sh.rough(rx + 3, fy + Cc['z'] * s - 10, 'Ra 0.8 (A면, 하면 B)')
    # 끼워맞춤 표
    a = sh.ax; x0, y0 = 250, 200
    rows = [('위치', '끼워맞춤', '공차 [μm]', '목적'),
            ('다웰핀 구멍 Ø6 (컬럼·베이스)', 'H7 / m6', '구멍 0~+12, 핀 +4~+12', '재조립 시 위치 재현'),
            ('모터 파일럿 Ø22 (모터 브래킷)', 'H7 / g6', '구멍 0~+21, 보스 −7~−20', 'Z축 동심 정렬'),
            ('BSW10 축 Ø10 (베어링)', '제조사 지정', '미스미 사양', '예압 베어링'),
            ('툴 홀더 Ø3 핀 (헤드)', 'H7 / g6', '구멍 0~+10, 핀 −2~−8', '툴 교체 재현성')]
    cw = [52, 22, 42, 38]
    for i, r in enumerate(rows):
        cx = x0
        for j, c in enumerate(r):
            a.add_patch(plt.Rectangle((cx, y0 - i * 7), cw[j], 7, fill=(i == 0), fc='#e7f1fb', ec='k', lw=0.6))
            a.text(cx + 1.2, y0 - i * 7 + 3.5, c, fontsize=6.6, va='center', weight='bold' if i == 0 else None)
            cx += cw[j]
    a.text(x0, y0 + 10, '끼워맞춤 지정 (KS B ISO 286)', fontsize=8.5, weight='bold')
    sh.notes(['A면(앞면): LM 레일·BSW10·BUN10 기준면, 평면도 0.01',
              'A면은 하면 B에 대해 직각도 0.01 (Z축 진직도·Abbe 오차 관리)',
              '하면 B: 다웰핀 2개로 위치결정 후 M8 4개 체결 → 재조립 재현',
              '후면 포켓 150×310 깊이 15 (경량화, 3D FEA로 강성 확인)',
              '응력 제거 후 A·B면 연삭/정밀 플라이컷, 백색 아노다이징',
              '두 레일 평행도는 조립 시 직선자로 0.005 이내 조정'], x=250, y=158)
    sh.title_block('TCB-ST-003', '컬럼', 'Al 6061-T6', '1', '1:2 (A3)', '백색 아노다이징')
    sh.save('drawing_TCB-ST-003_column')

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    plt = plt_setup()
    zt = P.ZT_SAFE
    parts = C.build(zt=zt, carriage_x=0.0, optics_x=P.OPTICS['stroke'])
    drawing_macor(parts, zt, plt)
    drawing_jacket(parts, zt, plt)
    drawing_slider(parts, zt, plt)
    drawing_column(parts, plt)
    print('drawings done')

if __name__ == '__main__':
    main()
