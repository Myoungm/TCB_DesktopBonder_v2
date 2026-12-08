"""교육용 TCB 가상 장비 v2 — 기구 동작 · 위치→하중 제어 전환 · 히터/계면 온도 · 공정 결과 판정.

실행:  python tcb_simulator_v2.py              (GUI)
       python tcb_simulator_v2.py --verify     (헤드리스 검증 + 시나리오 비교)
       python tcb_simulator_v2.py --smoke      (GUI 자동 캡처 후 종료)

v1(tcb_simulator.py)은 그대로 보존한다. v2의 변경점:
  * 기구 좌표: X 캐리지(픽업↔본딩), 광학 프로브 삽입/후퇴, Z 툴 높이 — tcb_params.py(CAD와 동일 값) 사용
  * 모터 펄스 변환: Z 0.625 μm/μstep (리드 2 mm, 200×16), X 1.5625 μm/μstep (리드 5 mm 가정), UVW 0.1 μm/pulse 가정
  * 접근: 급이송 4 mm/s → 접촉 0.5 mm 전부터 서치 0.5 mm/s → 로드셀 0.3 N 초과 시 접촉 판정 → 하중 제어 전환
  * 하중 = k_eff × (압입량 + 헤드 열팽창). k_eff는 플렉셔 직렬 시 ≈25 N/mm, 플렉셔 제거 시 ≈4.6 kN/mm (tcb_calcs 결과)
  * 로드셀 잡음 1σ 0.02 N, 16 bit 양자화
  * 열: 히터 노드(C 6.1 J/K, G 0.113 W/K) + 범프 계면 노드(C 0.56 J/K, 히터↔계면 0.164 W/K, 계면↔척 0.039 W/K)
    — tcb_calcs 1D 열해석에 맞춘 2노드 축약 모델(가정 물성 기반)
  * 인터록(모의): 도어 열림 → 축 정지, 냉각수 유량 없음 → 히터 차단 + FAULT, 420°C/55 N 초과 → FAULT
  * 공정 결과 판정: 교육용 가정 규칙 (문헌 기준값 아님)

모든 값은 모의 데이터다. 10 ms는 수치 적분 간격이며 실시간 성능의 증거가 아니다.
"""
from pathlib import Path
import sys, json, math, os, csv
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import tcb_params as P

ROOT = HERE / 'TCB_simulation_v2'
DESIGN = HERE / 'TCB_design'
os.environ.setdefault('MPLCONFIGDIR', str(ROOT / '.mplconfig'))
DT = 0.01

# ---- 모델 상수 (출처: tcb_calcs.py 결과 / 가정) ----
K_FLEX_LOOP = 24.87        # N/mm  플렉셔 포함 루프 강성 (calc)
K_RIGID_LOOP = 4755.0 * P.FORCE['k_loadcell'] / (4755.0 + P.FORCE['k_loadcell'])   # N/mm 플렉셔 없음 (calc, 로드셀 직렬)
DZ_PER_K = 38.96e-3 / 375  # mm/K  헤드 열팽창 (calc)
C_H, G_H = 6.1, 0.113      # J/K, W/K  히터 등가 (calc 회귀)
C_I, G_HI, G_IS = 0.558, 0.164, 0.039   # 계면 노드 (calc 1D 모델 적합)
Z_UM_PER_PULSE = P.Z_AXIS['lead'] / (P.Z_AXIS['motor_steps'] * P.Z_AXIS['microstep']) * 1000
X_UM_PER_PULSE = 5.0 / 3200 * 1000     # 가정: X 리드 5 mm
UVW_UM_PER_PULSE = 0.1                 # 가정
STATES_KR = dict(READY='대기', PICKUP='픽업', ALIGN='비전 정렬', APPROACH='접근', SEARCH='접촉 탐색', LOAD='하중 상승',
                 HEAT='가열', HOLD='유지', COOL='냉각', RELEASE='해제·복귀', DONE='완료', FAULT='정지(FAULT)', PAUSE='일시정지')

def vision_measure(offset, angle):
    """v1의 NCC 피듀셜 검출 함수를 재사용한다 (합성 영상)."""
    from tcb_simulator import vision
    return vision(offset, angle)

class Recipe(dict):
    DEFAULT = dict(T=300.0, F=20.0, dwell=5.0, F_melt=20.0, chuck_T=P.PROCESS['chuck_T'],
                   bump_n=P.BUMP['n'], bump_d_um=P.BUMP['d'] * 1000, ramp=15.0,
                   flexure=True, force_control=True, coolant=True, door_closed=True)
    def __init__(self, **kw):
        super().__init__(self.DEFAULT); self.update(kw)

class Machine:
    def __init__(self, recipe=None):
        self.r = Recipe(**(recipe or {}))
        self.t = 0.0; self.state = 'READY'; self.elapsed = 0.0; self.fault = ''
        # 축 (명령 = 펄스 정수, 실제 위치 = 펄스 × 분해능)
        self.z_pulse = self._z_to_pulse(P.ZT_MAX)
        self.x_pulse = 0
        self.optics_x = P.OPTICS['stroke']        # 후퇴 상태
        self.vacuum = False; self.die_on_tool = False; self.die_bonded = False
        # 비전/정렬 (가상 오프셋: 다이-기판 상대 오차)
        self.offset = np.array([4.0, -3.0]); self.angle = 0.7; self.align_err_um = None; self.vision = None
        self.uvw_pulses = np.zeros(3, int)
        # 열·하중
        self.Th = 25.0; self.Ti = 25.0; self.heater = 0.0; self.T_sp = 25.0
        self.F = 0.0; self.F_meas = 0.0; self.F_sp = 0.0; self.contact = False; self.integ_T = 0.0; self.integ_F = 0.0
        self.k_loop = K_FLEX_LOOP if self.r['flexure'] else K_RIGID_LOOP
        self.rng = np.random.default_rng(7)
        self.rows = []; self.events = []
        self.melt_seen = False; self.tal = 0.0; self.F_max_molten = 0.0; self.result = None
        self.paused = False

    # ---------- 기구 ----------
    @staticmethod
    def _z_to_pulse(z):
        return int(round(z * 1000 / Z_UM_PER_PULSE))
    @property
    def zt(self):
        return self.z_pulse * Z_UM_PER_PULSE / 1000
    @property
    def carriage_x(self):
        return self.x_pulse * X_UM_PER_PULSE / 1000
    def move_z(self, target, speed):
        """속도 제한 위치 제어 (펄스 단위). 도착하면 True."""
        if not self.r['door_closed']:
            return False
        step = max(1, int(speed * DT * 1000 / Z_UM_PER_PULSE))
        tp = self._z_to_pulse(target); d = tp - self.z_pulse
        self.z_pulse += int(np.clip(d, -step, step))
        return self.z_pulse == tp
    def move_x(self, target, speed=40.0):
        if not self.r['door_closed']:
            return False
        step = max(1, int(speed * DT * 1000 / X_UM_PER_PULSE))
        tp = int(round(target * 1000 / X_UM_PER_PULSE)); d = tp - self.x_pulse
        self.x_pulse += int(np.clip(d, -step, step))
        return self.x_pulse == tp
    def move_optics(self, target, speed=60.0):
        if not self.r['door_closed']:
            return False
        d = target - self.optics_x
        self.optics_x += float(np.clip(d, -speed * DT, speed * DT))
        return abs(self.optics_x - target) < 1e-9

    def go(self, s, note=''):
        self.events.append((round(self.t, 2), s, note)); self.state = s; self.elapsed = 0.0; self.sub = 0

    # ---------- 물리 ----------
    def physics(self):
        r = self.r
        # 하중: 압입량 = (본딩 높이 − 툴 높이) + 헤드 열팽창 (다이가 툴에 있을 때)
        if self.die_on_tool or self.die_bonded:
            pen = (P.ZT_BOND - self.zt) + DZ_PER_K * (self.Th - 25.0)
            self.F = self.k_loop * max(0.0, pen)
        elif self.carriage_x > 60 and self.zt <= P.ZT_BOND + 1e-9:   # 픽업 시 트레이 다이와 접촉
            self.F = self.k_loop * max(0.0, P.ZT_BOND - self.zt)
        else:
            self.F = 0.0
        lsb = P.FORCE['lc_range'] / 2 ** P.FORCE['lc_bits']
        self.F_meas = round((self.F + self.rng.normal(0, P.FORCE['lc_noise'])) / lsb) * lsb
        # 열: 히터 노드 + 계면 노드
        contact = self.F > P.FORCE['contact_detect']
        g_hi = G_HI if (self.die_on_tool or self.die_bonded) else 0.0
        g_is = G_IS if contact else 0.0
        cool = 1.0 if r['coolant'] else 0.0
        loss = G_H * (self.Th - 25.0) if cool else 0.07 * (self.Th - 25.0)   # 냉각수 없음: 자켓 고온으로 손실 감소(근사)
        if self.state == 'COOL':
            loss *= 4.0                                                     # 냉각 단계: 툴 에어블로 [가정]
        self.Th += DT * (self.heater - loss - g_hi * (self.Th - self.Ti)) / C_H
        tgt = r['chuck_T'] if contact else 25.0
        self.Ti += DT * (g_hi * (self.Th - self.Ti) + (g_is if contact else 0.02) * (tgt - self.Ti)) / C_I
        # 공정 지표
        if self.Ti >= P.PROCESS['T_melt'] and self.contact:
            self.tal += DT; self.melt_seen = True
            self.F_max_molten = max(self.F_max_molten, self.F)

    def temp_control(self, active):
        if not active or not self.r['coolant']:
            self.heater = 0.0; return
        err = self.T_sp - self.Th
        cand = self.integ_T + err * DT
        raw = 6.0 * err + 0.25 * cand + 0.0
        if 0 < raw < 200 or (raw >= 200 and err < 0) or (raw <= 0 and err > 0):
            self.integ_T = cand
        self.heater = float(np.clip(6.0 * err + 0.25 * self.integ_T, 0, 200))

    def force_control(self):
        """하중 제어: 로드셀 오차 → Z 속도 명령(어드미턴스형 PI) → 펄스."""
        if not self.r['force_control']:
            return
        err = self.F_sp - self.F_meas
        kp, ki = 1.2, 0.5              # mm/s/N, mm/s/(N·s): 공칭 루프(≈25 N/mm)에서 대역폭 ≈ 5 Hz로 설계
        self.integ_F = float(np.clip(self.integ_F + err * DT, -5, 5))
        v = float(np.clip(kp * err + ki * self.integ_F, -2.0, 2.0))   # mm/s (+ → 하강)
        self.z_pulse -= int(round(v * DT * 1000 / Z_UM_PER_PULSE))   # +v → 아래로

    # ---------- 시퀀스 ----------
    def step(self):
        if self.paused or self.state in ('DONE', 'FAULT'):
            return
        r = self.r
        self.t += DT; self.elapsed += DT
        st = self.state
        if st == 'READY':
            self.go('PICKUP', '다이 트레이로 이동')
        elif st == 'PICKUP':
            if self.sub == 0 and self.move_z(P.ZT_SAFE + 20, 20) and self.move_x(P.X_AXIS['stroke']):
                self.sub = 1
            elif self.sub == 1 and self.move_z(P.ZT_BOND + 0.5, 4):
                self.sub = 3
            elif self.sub == 3:                                         # 서치 하강 → 접촉 감지 → 진공 흡착
                self.move_z(P.ZT_BOND - 1.0, 0.5)
                if self.F_meas > P.FORCE['contact_detect']:
                    self.vacuum = True; self.die_on_tool = True; self.sub = 2; self.events.append((round(self.t, 2), 'VAC', f'접촉 {self.F_meas:.2f} N → 진공 흡착'))
            elif self.sub == 2 and self.move_z(P.ZT_SAFE, 20) and self.move_x(0.0):
                self.go('ALIGN', '광학 프로브 삽입')
        elif st == 'ALIGN':
            if self.sub == 0:
                if self.move_optics(0.0):
                    self.sub = 1
            elif self.sub == 1 and round(self.elapsed / DT) % 10 == 0:
                v = vision_measure(self.offset, self.angle); self.vision = v
                A = np.array(v['affine_mm_per_pixel'])[:, :2]
                meas_px = np.linalg.solve(A, np.array(v['error_um']) / 1000)
                corr = 0.65 * meas_px
                # UVW 보정량을 펄스로 변환 (근사: dx, dy, dθ → 3 구동부)
                um = A @ corr * 1000
                w_um = math.radians(v['angle_deg'] * 0.65) * 60e3      # θ 보정을 반경 60 mm 구동점 변위로 환산 (근사)
                self.uvw_pulses += np.round(np.array([um[0], um[1], w_um]) / UVW_UM_PER_PULSE).astype(int)
                self.offset -= corr; self.angle -= 0.65 * v['angle_deg']
                self.align_err_um = float(np.max(np.abs(v['error_um'])))
                if self.align_err_um < 1.0 and abs(v['angle_deg']) < 0.02:
                    self.sub = 2
                elif self.elapsed > 8:
                    self.go('FAULT', '정렬 시간 초과'); self.fault = '정렬 실패'
            elif self.sub == 2 and self.move_optics(P.OPTICS['stroke']):
                self.go('APPROACH', '급이송 4 mm/s')
        elif st == 'APPROACH':
            if self.move_z(P.ZT_BOND + 0.5, 4.0):
                self.go('SEARCH', '서치 0.5 mm/s')
        elif st == 'SEARCH':
            self.move_z(P.ZT_BOND - 1.0, 0.5)
            if self.F_meas > P.FORCE['contact_detect']:
                self.contact = True; self.F_sp = self.F_meas; self.integ_F = 0.0
                self.go('LOAD', f'접촉 감지 {self.F_meas:.2f} N → 하중 제어 전환')
        elif st in ('LOAD', 'HEAT', 'HOLD'):
            pre_melt = self.Ti >= P.PROCESS['T_melt'] - 15 and st != 'LOAD'      # 용융 직전 하중 전환 (TCB 하중 프로파일)
            target_F = r['F_melt'] if pre_melt else r['F']
            rate = 50.0 if pre_melt else 15.0
            self.F_sp = min(target_F, self.F_sp + rate * DT) if self.F_sp < target_F else max(target_F, self.F_sp - rate * DT)
            if r['force_control']:
                self.force_control()
            elif st == 'LOAD':
                self.move_z(P.ZT_BOND - r['F'] / self.k_loop, 0.5)     # 위치 제어로 계산된 압입량까지 이동 후 고정
            if st == 'LOAD' and self.elapsed > 10:
                self.go('FAULT', '하중 수렴 실패(발진·리밋사이클)'); self.fault = '하중 수렴 실패'
            if st == 'LOAD' and abs(self.F_meas - r['F']) < 0.3 + 0.03 * r['F'] * (not r['force_control']) and self.elapsed > 0.5:
                self.go('HEAT', f"하중 {r['F']:.0f} N 도달 → 가열")
            if st in ('HEAT', 'HOLD'):
                self.T_sp = min(r['T'], self.T_sp + r['ramp'] * DT)
            if st == 'HEAT' and self.T_sp >= r['T'] and abs(self.Th - r['T']) < 2:
                self.go('HOLD', f"{r['dwell']:.0f} s 유지")
            if st == 'HOLD' and self.elapsed >= r['dwell']:
                self.go('COOL', '히터 OFF, 하중 유지 냉각')
        elif st == 'COOL':
            self.force_control()
            if self.Ti < P.PROCESS['T_melt'] - 40:
                self.vacuum = False; self.die_on_tool = False; self.die_bonded = True
                self.go('RELEASE', '진공 해제, 상승')
        elif st == 'RELEASE':
            self.die_bonded = False
            if self.move_z(P.ZT_MAX, 20):
                self.go('DONE', '공정 종료')
        self.temp_control(self.state in ('HEAT', 'HOLD'))
        self.physics()
        # 인터록 (모의)
        if not r['coolant'] and self.state in ('HEAT', 'HOLD'):
            self.heater = 0.0; self.go('FAULT', '냉각수 유량 없음 → 히터 차단'); self.fault = '냉각수 인터록'
        if self.Th > 420 or self.F > 55:
            self.heater = 0.0; self.go('FAULT', f'한계 초과 T={self.Th:.0f}°C F={self.F:.1f} N'); self.fault = '과온/과하중'
        if self.t > 400:
            self.go('FAULT', '시간 초과')
        if self.state == 'FAULT':
            self.heater = 0.0
        self.rows.append([round(self.t, 2), self.state, round(self.Th, 3), round(self.Ti, 3), round(self.T_sp, 2), round(self.F, 4), round(self.F_meas, 4),
                          round(self.F_sp, 3), round(self.heater, 2), round(self.zt, 5), self.z_pulse, round(self.carriage_x, 4), self.x_pulse,
                          round(self.optics_x, 2), int(self.vacuum), *self.uvw_pulses.tolist()])
        if self.state in ('DONE', 'FAULT') and self.result is None:
            self.evaluate()

    def evaluate(self):
        r = self.r
        A = r['bump_n'] * math.pi * (r['bump_d_um'] / 1000) ** 2 / 4
        Fs = np.array([x[5] for x in self.rows]) if self.rows else np.zeros(1)
        Ti = np.array([x[3] for x in self.rows]) if self.rows else np.zeros(1)
        Th = np.array([x[2] for x in self.rows]) if self.rows else np.zeros(1)
        p_max = float(Fs.max() / A)
        p_molten = self.F_max_molten / A
        checks = []
        Tm = P.PROCESS['T_melt']
        checks.append(('접합 온도', Ti.max() >= Tm + 20 and self.tal >= 2.0,
                       f'계면 최고 {Ti.max():.0f}°C (기준 ≥{Tm+20:.0f}), TAL {self.tal:.1f} s (기준 ≥2 s)'))
        checks.append(('과열', Ti.max() <= 320, f'계면 최고 {Ti.max():.0f}°C (기준 ≤320, 히터 최고 {Th.max():.0f}°C)'))
        checks.append(('접촉 압력', p_max >= 5.0, f'범프 최대 압력 {p_max:.1f} MPa (기준 ≥5)'))
        checks.append(('용융 중 압력', (not self.melt_seen) or p_molten <= 30.0, f'용융 중 최대 {p_molten:.1f} MPa (기준 ≤30, 범프 붕괴·브리지 위험)'))
        checks.append(('정렬', self.align_err_um is not None and self.align_err_um < 1.0,
                       f"잔차 {self.align_err_um if self.align_err_um is not None else float('nan'):.2f} μm (합성 영상 기준 <1)"))
        ok = self.state == 'DONE' and all(c[1] for c in checks)
        verdict = '양호(모의)' if ok else ('중단' if self.state == 'FAULT' else '불량 위험(모의)')
        self.result = dict(verdict=verdict, state=self.state, fault=self.fault, checks=[dict(item=a, pass_=bool(b), detail=c) for a, b, c in checks],
                           T_iface_max=float(Ti.max()), T_heater_max=float(Th.max()), TAL_s=self.tal, F_max=float(Fs.max()), p_bump_max_MPa=p_max,
                           p_molten_max_MPa=p_molten, bump_area_mm2=A, time_s=self.t, z_pulses_total=self.z_pulse, recipe=dict(self.r))
        return self.result

COLS = ['time_s', 'state', 'heater_C', 'interface_C', 'temp_setpoint_C', 'force_true_N', 'force_meas_N', 'force_setpoint_N', 'heater_W',
        'tool_z_mm', 'z_pulse', 'carriage_x_mm', 'x_pulse', 'optics_x_mm', 'vacuum', 'uvw_u_pulse', 'uvw_v_pulse', 'uvw_w_pulse']

def run(recipe, max_t=400):
    m = Machine(recipe)
    while m.state not in ('DONE', 'FAULT') and m.t < max_t:
        m.step()
    if m.result is None:
        m.evaluate()
    return m

def save_log(m, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f); w.writerow(COLS); w.writerows(m.rows)

SCENARIOS = [
    ('S1 기준 300°C·20 N', dict(T=300, F=20, dwell=5, F_melt=20)),
    ('S2 저온 250°C', dict(T=250, F=20, dwell=5, F_melt=20)),
    ('S3 400°C·50 N', dict(T=400, F=50, dwell=5, F_melt=50)),
    ('S4 330°C·50→10 N 용융 전 하중 감소', dict(T=330, F=50, dwell=5, F_melt=10)),
    ('S5 위치 유지(플렉셔 있음)', dict(T=300, F=20, dwell=5, F_melt=20, force_control=False)),
    ('S6 위치 유지 + 플렉셔 제거', dict(T=300, F=20, dwell=5, F_melt=20, force_control=False, flexure=False)),
    ('S7 하중 제어 + 플렉셔 제거', dict(T=300, F=20, dwell=5, F_melt=20, flexure=False)),
    ('S8 냉각수 없음', dict(T=300, F=20, dwell=5, F_melt=20, coolant=False)),
    ('S9 범프 100개·Ø80 μm·5 N', dict(T=300, F=5, dwell=5, F_melt=5, bump_n=100, bump_d_um=80)),
]

def plt_setup():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    names = {f.name for f in font_manager.fontManager.ttflist}
    plt.rcParams['font.family'] = [n for n in ('Malgun Gothic', 'Noto Sans CJK JP', 'DejaVu Sans') if n in names]
    plt.rcParams['axes.unicode_minus'] = False
    return plt

def verify():
    ROOT.mkdir(parents=True, exist_ok=True)
    plt = plt_setup()
    results = []
    runs = {}
    for name, rec in SCENARIOS:
        m = run(rec)
        runs[name] = m
        save_log(m, ROOT / f"log_{name.split()[0]}.csv")
        res = m.result
        results.append(dict(scenario=name, **{k: v for k, v in res.items() if k not in ('recipe',)}, events=m.events))
        print(f"{name:28s} {res['state']:6s} {res['verdict']:10s} Ti_max={res['T_iface_max']:.0f} TAL={res['TAL_s']:.1f} Fmax={res['F_max']:.1f} p={res['p_bump_max_MPa']:.1f} {res['fault']}")
    # 기본 검증 assert
    s1 = runs['S1 기준 300°C·20 N']
    states = list(dict.fromkeys(r[1] for r in s1.rows))
    assert s1.state == 'DONE', s1.state
    for x in ['PICKUP', 'ALIGN', 'APPROACH', 'SEARCH', 'LOAD', 'HEAT', 'HOLD', 'COOL', 'RELEASE', 'DONE']:
        assert x in states, x
    assert runs['S8 냉각수 없음'].state == 'FAULT'; assert runs['S6 위치 유지 + 플렉셔 제거'].state == 'FAULT'; assert runs['S7 하중 제어 + 플렉셔 제거'].state == 'FAULT'
    assert runs['S4 330°C·50→10 N 용융 전 하중 감소'].result['verdict'] == '양호(모의)'
    assert runs['S2 저온 250°C'].result['verdict'] != '양호(모의)'
    # 비교 그림
    fig, axs = plt.subplots(3, 1, figsize=(13, 11), sharex=True)
    for name in ['S1 기준 300°C·20 N', 'S2 저온 250°C', 'S3 400°C·50 N', 'S4 330°C·50→10 N 용융 전 하중 감소']:
        a = runs[name].rows; t = [x[0] for x in a]
        axs[0].plot(t, [x[3] for x in a], label=name + ' (계면)')
        axs[1].plot(t, [x[5] for x in a], label=name)
    axs[0].axhline(P.PROCESS['T_melt'], color='r', ls='--', lw=1, label='SnAg 융점')
    axs[0].set_ylabel('범프 계면 온도 [°C]'); axs[0].legend(fontsize=8, ncol=2); axs[0].grid(alpha=.2)
    axs[1].set_ylabel('하중 [N]'); axs[1].legend(fontsize=8); axs[1].grid(alpha=.2)
    for name in ['S1 기준 300°C·20 N', 'S5 위치 유지(플렉셔 있음)', 'S6 위치 유지 + 플렉셔 제거', 'S7 하중 제어 + 플렉셔 제거']:
        a = runs[name].rows
        axs[2].plot([x[0] for x in a], [x[5] for x in a], label=name)
    axs[2].set_ylabel('하중 [N]'); axs[2].set_xlabel('시뮬레이션 시간 [s] (dt = 10 ms, 모의 데이터)'); axs[2].legend(fontsize=8); axs[2].grid(alpha=.2)
    fig.suptitle('공정 시나리오 비교 — 가정 모델 기반 모의 결과 (실물 검증 아님)')
    fig.tight_layout(); fig.savefig(ROOT / 'scenario_compare.png', dpi=130); plt.close(fig)
    # 기준 공정 상세 그림
    a = s1.rows; t = np.array([x[0] for x in a])
    fig, axs = plt.subplots(4, 1, figsize=(13, 12), sharex=True)
    axs[0].plot(t, [x[2] for x in a], label='히터 (제어 대상)'); axs[0].plot(t, [x[3] for x in a], label='범프 계면'); axs[0].plot(t, [x[4] for x in a], '--', label='설정값')
    axs[0].axhline(P.PROCESS['T_melt'], color='r', ls=':', lw=1); axs[0].set_ylabel('온도 [°C]'); axs[0].legend(fontsize=8)
    axs[1].plot(t, [x[6] for x in a], lw=.6, label='로드셀 측정'); axs[1].plot(t, [x[7] for x in a], '--', label='하중 설정'); axs[1].set_ylabel('하중 [N]'); axs[1].legend(fontsize=8)
    axs[2].plot(t, [x[9] for x in a], label='툴 높이 Z'); axs[2].set_ylabel('Z [mm]')
    ax2 = axs[2].twinx(); ax2.plot(t, [x[11] for x in a], color='#c80', label='X 캐리지'); ax2.set_ylabel('X [mm]', color='#c80')
    axs[3].plot(t, [x[13] for x in a], label='광학 프로브 후퇴량'); axs[3].set_ylabel('광학 x [mm]')
    for ax in axs:
        ax.grid(alpha=.2)
    ylim = axs[0].get_ylim()
    for tt, s, _ in s1.events:
        for ax in axs:
            ax.axvline(tt, color='#999', lw=.5)
        axs[0].text(tt, ylim[1] * 0.97, STATES_KR.get(s, s), fontsize=7, rotation=90, va='top')
    axs[3].set_xlabel('시뮬레이션 시간 [s]')
    fig.suptitle('기준 공정 S1 (300°C · 20 N · 5 s) — 버튼 → 기구 동작 → 온도·하중 → 결과')
    fig.tight_layout(); fig.savefig(ROOT / 'baseline_timeline.png', dpi=130); plt.close(fig)
    with open(ROOT / 'scenario_summary.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['시나리오', '종료 상태', '판정(모의)', '계면 최고[°C]', '히터 최고[°C]', 'TAL[s]', '최대 하중[N]', '범프 최대 압력[MPa]', '용융 중 최대 압력[MPa]', '공정 시간[s]', '불합격/중단 사유'])
        for r in results:
            fails = '; '.join(c['item'] + ': ' + c['detail'] for c in r['checks'] if not c['pass_'])
            w.writerow([r['scenario'], r['state'], r['verdict'], f"{r['T_iface_max']:.0f}", f"{r['T_heater_max']:.0f}", f"{r['TAL_s']:.1f}", f"{r['F_max']:.1f}",
                        f"{r['p_bump_max_MPa']:.1f}", f"{r['p_molten_max_MPa']:.1f}", f"{r['time_s']:.1f}", (r['fault'] + ' ' + fails).strip()])
    (ROOT / 'verification_v2.json').write_text(json.dumps(dict(results=results, constants=dict(
        K_FLEX_LOOP=K_FLEX_LOOP, K_RIGID_LOOP=K_RIGID_LOOP, DZ_PER_K=DZ_PER_K, C_H=C_H, G_H=G_H, C_I=C_I, G_HI=G_HI, G_IS=G_IS,
        Z_um_per_pulse=Z_UM_PER_PULSE, X_um_per_pulse=X_UM_PER_PULSE, UVW_um_per_pulse=UVW_UM_PER_PULSE),
        note='모의 데이터. 판정 기준은 교육용 가정 규칙이며 문헌/양산 기준이 아니다.'), ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    return runs

# =====================================================================
# GUI
# =====================================================================
POSE_OF = dict(READY='home', PICKUP='pickup', ALIGN='align', APPROACH='bond', SEARCH='bond', LOAD='bond', HEAT='bond', HOLD='bond',
               COOL='bond', RELEASE='home', DONE='home', FAULT='home')

def gui(smoke=False):
    from PyQt5 import QtCore, QtGui, QtWidgets
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg
    app = QtWidgets.QApplication(sys.argv)
    font_path = Path('C:/Windows/Fonts/malgun.ttf')
    if font_path.exists():
        fid = QtGui.QFontDatabase.addApplicationFont(str(font_path))
        fam = QtGui.QFontDatabase.applicationFontFamilies(fid)
        if fam:
            app.setFont(QtGui.QFont(fam[0], 9))
    import matplotlib
    from matplotlib import font_manager
    names = {f.name for f in font_manager.fontManager.ttflist}
    matplotlib.rcParams['font.family'] = [n for n in ('Malgun Gothic', 'Noto Sans CJK JP', 'DejaVu Sans') if n in names]
    matplotlib.rcParams['axes.unicode_minus'] = False

    class Window(QtWidgets.QWidget):
        def __init__(self):
            super().__init__()
            self.setWindowTitle('교육용 TCB 가상 장비 v2 | 기구·비전·온도·하중 (모의)'); self.resize(1500, 950)
            self.m = Machine(); self.running = False
            self.pose_imgs = {k: QtGui.QPixmap(str(DESIGN / f'render_{k}.png')) for k in ('home', 'pickup', 'align', 'bond')}
            L = QtWidgets.QVBoxLayout(self)
            banner = QtWidgets.QLabel('모의 데이터 · 실제 하드웨어 연결 없음 · 계산 간격 10 ms(실시간 성능 아님) · 판정은 교육용 가정 규칙')
            banner.setStyleSheet('background:#fff3cd;padding:4px;'); L.addWidget(banner)
            # 레시피 입력
            g = QtWidgets.QGridLayout(); L.addLayout(g)
            self.spins = {}
            fields = [('T', '히터 설정 [°C]', 60, 400, 300, 0), ('F', '본딩 하중 [N]', 1, 50, 20, 1), ('dwell', '유지 [s]', 1, 30, 5, 0),
                      ('F_melt', '용융 후 하중 [N]', 1, 50, 20, 1), ('chuck_T', '기판 예열 [°C]', 25, 200, 150, 0),
                      ('bump_n', '범프 수', 10, 2000, 400, 0), ('bump_d_um', '범프 지름 [μm]', 20, 200, 50, 0), ('speed', '배속', 1, 20, 5, 0)]
            for i, (k, lab, lo, hi, val, dec) in enumerate(fields):
                g.addWidget(QtWidgets.QLabel(lab), 0, i)
                sp = QtWidgets.QDoubleSpinBox(); sp.setRange(lo, hi); sp.setDecimals(dec); sp.setValue(val); g.addWidget(sp, 1, i); self.spins[k] = sp
            self.checks = {}
            for i, (k, lab, val) in enumerate([('force_control', '하중 제어 ON', True), ('flexure', '컴플라이언스 플렉셔', True),
                                                ('coolant', '냉각수 유량 정상', True), ('door_closed', '안전 도어 닫힘', True)]):
                c = QtWidgets.QCheckBox(lab); c.setChecked(val); g.addWidget(c, 2, i); self.checks[k] = c
            self.checks['coolant'].stateChanged.connect(self.live_flags); self.checks['door_closed'].stateChanged.connect(self.live_flags)
            for i, (lab, fn) in enumerate([('▶ 새 공정 시작', self.start), ('⏸ 일시정지/재개', self.pause), ('■ 비상정지(모의)', self.estop), ('로그 저장', self.save)]):
                b = QtWidgets.QPushButton(lab); b.clicked.connect(fn); g.addWidget(b, 2, 4 + i)
            self.status = QtWidgets.QLabel(); self.status.setStyleSheet('font-size:13px;font-weight:bold;padding:4px;'); L.addWidget(self.status)
            row = QtWidgets.QHBoxLayout(); L.addLayout(row)
            self.schem = QtWidgets.QLabel(); self.schem.setFixedSize(470, 360); row.addWidget(self.schem)
            self.cad = QtWidgets.QLabel(); self.cad.setFixedSize(420, 360); self.cad.setScaledContents(False); row.addWidget(self.cad)
            self.cam = QtWidgets.QLabel(); self.cam.setFixedSize(480, 300);
            right = QtWidgets.QVBoxLayout(); right.addWidget(self.cam)
            self.info = QtWidgets.QLabel(); self.info.setWordWrap(True); self.info.setStyleSheet('font-size:11px;'); right.addWidget(self.info)
            row.addLayout(right)
            self.fig = Figure(figsize=(14, 3.6)); self.canvas = FigureCanvasQTAgg(self.fig); L.addWidget(self.canvas)
            self.ax = self.fig.subplots(1, 3)
            self.timer = QtCore.QTimer(self); self.timer.timeout.connect(self.tick); self.timer.start(50)
            self.refresh(force_plot=True)

        def recipe(self):
            r = {k: s.value() for k, s in self.spins.items() if k != 'speed'}
            r.update({k: c.isChecked() for k, c in self.checks.items()})
            return r
        def start(self):
            self.m = Machine(self.recipe()); self.running = True
        def pause(self):
            if self.m.state not in ('DONE', 'FAULT'):
                self.m.paused = not self.m.paused
        def estop(self):
            self.m.heater = 0.0; self.m.go('FAULT', '비상정지(모의) — 실제 안전회로 아님'); self.m.fault = '비상정지'; self.m.result = None; self.m.evaluate(); self.running = False; self.refresh(True)
        def live_flags(self):
            self.m.r['coolant'] = self.checks['coolant'].isChecked(); self.m.r['door_closed'] = self.checks['door_closed'].isChecked()
        def save(self):
            ROOT.mkdir(parents=True, exist_ok=True); save_log(self.m, ROOT / 'gui_last_run.csv')
            if self.m.result:
                (ROOT / 'gui_last_result.json').write_text(json.dumps(self.m.result, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
        def tick(self):
            if self.running and not self.m.paused:
                for _ in range(int(5 * self.spins['speed'].value())):
                    self.m.step()
                    if self.m.state in ('DONE', 'FAULT'):
                        self.running = False; self.save(); break
                self.refresh()

        def draw_schematic(self):
            m = self.m
            pm = QtGui.QPixmap(470, 360); pm.fill(QtGui.QColor('#0f172a'))
            p = QtGui.QPainter(pm); p.setRenderHint(QtGui.QPainter.Antialiasing)
            f = p.font(); f.setPixelSize(11); p.setFont(f)
            s = 1.15                                   # px/mm (정면도, x-z)
            ox, oz = 205, 330
            X = lambda x: ox + x * s
            Zp = lambda z: oz - z * s
            def rect(x0, z0, w, h, col, label=None):
                p.fillRect(QtCore.QRectF(X(x0), Zp(z0 + h), w * s, h * s), QtGui.QColor(col))
                if label:
                    p.setPen(QtGui.QColor('#e2e8f0')); p.drawText(QtCore.QPointF(X(x0 + w) + 3, Zp(z0 + h / 2) + 4), label)
            p.setPen(QtGui.QColor('#94a3b8')); p.drawText(8, 14, '정면 개략도 (tcb_params 실치수, x–z, 1 px ≈ 0.87 mm)')
            rect(-170, -20, 340, 20, '#475569')
            cx = m.carriage_x
            rect(cx - 140, P.X_AXIS['stack_h'], 280, P.X_AXIS['carriage'][2], '#64748b')
            rect(cx - 75, P.Z_CARRIAGE_TOP, 150, P.UVW['h'], '#334155')
            rect(cx - 50, P.Z_UVW_TOP, 100, P.CHUCK['ins'][2] + P.CHUCK['plate'][2], '#b45309' if m.r['chuck_T'] > 60 else '#78716c')
            rect(cx - 15, P.Z_CHUCK_TOP, 30, 1.0, '#16a34a')
            tx = cx + P.DIE_TRAY_OFFSET_X
            rect(tx - 30, P.Z_CARRIAGE_TOP, 60, P.Z_SUB_TOP - P.Z_CARRIAGE_TOP, '#1e293b')
            if not m.die_on_tool and not m.die_bonded and m.state in ('READY', 'PICKUP'):
                rect(tx - 5, P.Z_SUB_TOP, 10, 1.5, '#6366f1')
            # 헤드
            zt = m.zt; off = P.head_offsets(); H = P.HEAD
            hot = QtGui.QColor.fromHsv(max(0, 30 - int((m.Th - 25) / 375 * 30)), 230, 255) if m.Th > 40 else QtGui.QColor('#9ca3af')
            rect(-5, zt, 10, 6, '#52525b'); rect(-10, zt + off['heater'], 20, 5, hot.name()); rect(-15, zt + off['macor'], 30, 12, '#f5f5f4')
            rect(-20, zt + off['jacket'], 40, 15, '#3b82f6' if m.r['coolant'] else '#ef4444'); rect(-15, zt + off['loadcell'], 30, 12, '#eab308')
            rect(-25, zt + off['adapter'], 50, 10, '#a1a1aa'); rect(-30, zt + off['arm'], 60, P.HEAD['arm'][2], '#cbd5e1')
            if m.die_on_tool or m.die_bonded:
                rect(-5, zt - 0.5 if m.die_on_tool else P.Z_SUB_TOP, 10, 1.5, '#6366f1')
            # 광학
            o = m.optics_x
            Op = P.OPTICS; rect(o - 12, Op['probe_z0'], 24, Op['probe'][2], '#67e8f9'); rect(o + 12, Op['probe_z0'], Op['relay'][0], Op['relay'][2], '#67e8f9'); rect(o + 12 + Op['relay'][0], Op['tube_zc'] - 15, 110, 30, '#111827'); rect(o + 122 + Op['relay'][0], Op['tube_zc'] - 20, 40, 40, '#1e3a8a')
            # 표시
            p.setPen(QtGui.QColor('#fbbf24'))
            p.drawText(8, 30, f'툴 Z {zt:7.3f} mm  ({m.z_pulse:,} μstep @ {Z_UM_PER_PULSE:.3f} μm)')
            p.drawText(8, 44, f'X 캐리지 {cx:6.1f} mm ({m.x_pulse:,} pulse)   광학 후퇴 {o:5.1f} mm')
            p.drawText(8, 58, f'UVW 보정 펄스 U/V/W = {m.uvw_pulses.tolist()} (@{UVW_UM_PER_PULSE} μm)')
            p.setPen(QtGui.QColor('#f87171' if m.F > 0.3 else '#94a3b8'))
            p.drawText(8, 72, f'하중 {m.F_meas:6.2f} N  진공 {"ON" if m.vacuum else "OFF"}  모드: {"하중 제어" if m.contact and m.state in ("LOAD","HEAT","HOLD","COOL") else "위치 제어"}')
            p.end(); self.schem.setPixmap(pm)

        def refresh(self, force_plot=False):
            m = self.m
            self.status.setText(f"[{STATES_KR.get(m.state, m.state)}] t={m.t:6.2f} s | 히터 {m.Th:6.1f} °C | 계면 {m.Ti:6.1f} °C | 하중 {m.F_meas:6.2f} N "
                                f"(설정 {m.F_sp:5.1f}) | 히터 {m.heater:5.1f} W" + (f" | ⚠ {m.fault}" if m.fault else '') + (' | ⏸' if m.paused else ''))
            self.draw_schematic()
            pm = self.pose_imgs.get(POSE_OF.get(m.state, 'home'))
            if pm is not None and not pm.isNull():
                self.cad.setPixmap(pm.scaled(420, 360, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation))
            else:
                self.cad.setText('TCB_design/render_*.png 없음 (tcb_cad.py 실행 필요)')
            if m.vision is not None and m.state == 'ALIGN' or (force_plot and m.vision is None):
                v = m.vision if m.vision is not None else vision_measure(m.offset, m.angle)
                im = np.ascontiguousarray(v['image'])
                q = QtGui.QImage(im.data, im.shape[1], im.shape[0], im.strides[0], QtGui.QImage.Format_RGB888).copy()
                self.cam.setPixmap(QtGui.QPixmap.fromImage(q).scaled(480, 300, QtCore.Qt.KeepAspectRatio))
            A = m.r['bump_n'] * math.pi * (m.r['bump_d_um'] / 1000) ** 2 / 4
            txt = (f"범프 면적 {A:.3f} mm² → 현재 범프 압력 {m.F / A:.1f} MPa (하중 ≠ 압력)\n"
                   f"정렬 잔차 {('%.2f μm' % m.align_err_um) if m.align_err_um is not None else '-'} (합성 영상, 실제 ±1 μm 증거 아님)\n"
                   f"TAL(계면>{P.PROCESS['T_melt']:.0f}°C) {m.tal:.1f} s · 루프 강성 {m.k_loop:,.0f} N/mm\n")
            if m.result:
                txt += f"\n■ 공정 결과(모의): {m.result['verdict']}\n" + '\n'.join(('✔ ' if c['pass_'] else '✘ ') + c['item'] + ' — ' + c['detail'] for c in m.result['checks'])
            self.info.setText(txt)
            if m.rows and (force_plot or int(m.t / DT) % 20 == 0 or m.state in ('DONE', 'FAULT')):
                a = m.rows[::10]
                t = [x[0] for x in a]
                for ax in self.ax:
                    ax.clear(); ax.grid(alpha=.2)
                self.ax[0].plot(t, [x[2] for x in a], label='히터'); self.ax[0].plot(t, [x[3] for x in a], label='계면'); self.ax[0].plot(t, [x[4] for x in a], '--', label='설정')
                self.ax[0].axhline(P.PROCESS['T_melt'], color='r', ls=':', lw=1); self.ax[0].set_title('온도 [°C]', fontsize=9); self.ax[0].legend(fontsize=7)
                self.ax[1].plot(t, [x[6] for x in a], lw=.7, label='측정'); self.ax[1].plot(t, [x[7] for x in a], '--', label='설정'); self.ax[1].set_title('하중 [N]', fontsize=9); self.ax[1].legend(fontsize=7)
                self.ax[2].plot(t, [x[9] for x in a], label='툴 Z'); self.ax[2].set_title('툴 높이 Z [mm]', fontsize=9)
                self.fig.tight_layout(); self.canvas.draw_idle()

    w = Window(); w.show()
    if smoke:
        w.spins['speed'].setValue(20); w.start()
        def cap():
            ROOT.mkdir(parents=True, exist_ok=True); w.refresh(True); w.grab().save(str(ROOT / f'gui_v2_{w.m.state}.png'))
        for ms in (2500, 6000, 12000):
            QtCore.QTimer.singleShot(ms, cap)
        QtCore.QTimer.singleShot(12500, app.quit)
    app.exec_()

if __name__ == '__main__':
    if '--verify' in sys.argv:
        verify()
    else:
        gui('--smoke' in sys.argv)
