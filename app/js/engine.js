/* TCB Desktop Bonder v2 — 가상 장비 엔진 (브라우저·Node 공용)
 * src/tcb_simulator_v2.py 의 Machine 을 그대로 옮긴 것. 상수·상태기계·판정 규칙이 같다.
 * 다른 점 두 가지:
 *   1) 비전 정렬: 파이썬판은 합성 영상에 NCC 를 돌린다. 여기서는 같은 결과(잔차 < 1 μm, 0.1 s 주기, 65 % 보정)를
 *      내는 간단한 측정 모델(오차 + 잡음 0.1 μm)로 대신한다.
 *   2) 로드셀 잡음 난수: numpy 와 생성기가 달라 로그가 비트 단위로 같지는 않다. 판정 지표는 verify/check.js 로 비교한다.
 * 모든 값은 모의 데이터다. 10 ms 는 수치 적분 간격이며 실시간 성능의 증거가 아니다. */
(function (root) {
  'use strict';
  // ---- tcb_params.py 값 (CAD 와 같은 좌표, mm) ----
  const P = {
    Z_SUB_TOP: 112.0, ZT_BOND: 112.5, ZT_SAFE: 131.0, ZT_MAX: 170.0, X_STROKE: 120.0, OPT_STROKE: 100.0,
    Z_LEAD: 2.0, Z_STEPS: 200, Z_MICRO: 16,
    K_LOADCELL: 50e3, CONTACT: 0.3, LC_NOISE: 0.02, LC_BITS: 16, LC_RANGE: 100.0,
    CHUCK_T: 150.0, T_MELT: 221.0, BUMP_N: 400, BUMP_D_UM: 50,
  };
  const DT = 0.01;
  // ---- 모델 상수 (tcb_simulator_v2.py 와 동일) ----
  const K_FLEX_LOOP = 24.87;
  const K_RIGID_LOOP = 4755.0 * P.K_LOADCELL / (4755.0 + P.K_LOADCELL);
  const DZ_PER_K = 38.96e-3 / 375;
  const C_H = 6.1, G_H = 0.113, C_I = 0.558, G_HI = 0.164, G_IS = 0.039;
  const Z_UM = P.Z_LEAD / (P.Z_STEPS * P.Z_MICRO) * 1000;     // 0.625 μm/pulse
  const X_UM = 5.0 / 3200 * 1000;
  const UVW_UM = 0.1;
  const STATES_KR = { READY: '대기', PICKUP: '픽업', ALIGN: '비전 정렬', APPROACH: '접근', SEARCH: '접촉 탐색', LOAD: '하중 상승',
    HEAT: '가열', HOLD: '유지', COOL: '냉각', RELEASE: '해제·복귀', DONE: '완료', FAULT: '정지(FAULT)' };
  const DEFAULT_RECIPE = { T: 300, F: 20, dwell: 5, F_melt: 20, chuck_T: P.CHUCK_T, bump_n: P.BUMP_N, bump_d_um: P.BUMP_D_UM, ramp: 15,
    flexure: true, force_control: true, coolant: true, door_closed: true };
  const SCENARIOS = [
    ['S1', '기준 300 °C · 20 N', { T: 300, F: 20, dwell: 5, F_melt: 20 }],
    ['S2', '저온 250 °C', { T: 250, F: 20, dwell: 5, F_melt: 20 }],
    ['S3', '400 °C · 50 N', { T: 400, F: 50, dwell: 5, F_melt: 50 }],
    ['S4', '330 °C · 50→10 N 용융 전 하중 감소', { T: 330, F: 50, dwell: 5, F_melt: 10 }],
    ['S5', '위치 유지 (플렉셔 있음)', { T: 300, F: 20, dwell: 5, F_melt: 20, force_control: false }],
    ['S6', '위치 유지 + 플렉셔 제거', { T: 300, F: 20, dwell: 5, F_melt: 20, force_control: false, flexure: false }],
    ['S7', '하중 제어 + 플렉셔 제거', { T: 300, F: 20, dwell: 5, F_melt: 20, flexure: false }],
    ['S8', '냉각수 없음', { T: 300, F: 20, dwell: 5, F_melt: 20, coolant: false }],
    ['S9', '범프 100개 · Ø80 μm · 5 N', { T: 300, F: 5, dwell: 5, F_melt: 5, bump_n: 100, bump_d_um: 80 }],
  ];
  const clip = (v, a, b) => (v < a ? a : v > b ? b : v);
  const pyround = v => { const f = Math.floor(v), d = v - f; return d > 0.5 ? f + 1 : d < 0.5 ? f : (f % 2 === 0 ? f : f + 1); }; // 파이썬 round (짝수 반올림)

  function RNG(seed) {                                  // xorshift32 + Box-Muller (결정적)
    let s = (seed >>> 0) || 1, spare = null;
    const u = () => { s ^= s << 13; s >>>= 0; s ^= s >>> 17; s ^= s << 5; s >>>= 0; return (s + 0.5) / 4294967296; };
    this.normal = (mu, sd) => {
      if (spare !== null) { const z = spare; spare = null; return mu + sd * z; }
      const r = Math.sqrt(-2 * Math.log(u())), th = 2 * Math.PI * u();
      spare = r * Math.sin(th); return mu + sd * r * Math.cos(th);
    };
  }

  function Machine(recipe, seed) {
    this.r = Object.assign({}, DEFAULT_RECIPE, recipe || {});
    this.t = 0; this.state = 'READY'; this.elapsed = 0; this.sub = 0; this.fault = '';
    this.z_pulse = this.zToPulse(P.ZT_MAX); this.x_pulse = 0; this.optics_x = P.OPT_STROKE;
    this.vacuum = false; this.die_on_tool = false; this.die_bonded = false; this.placed = false;
    this.offset = [4.0, -3.0]; this.angle = 0.7; this.align_err_um = null; this.uvw = [0, 0, 0];
    this.Th = 25; this.Ti = 25; this.heater = 0; this.T_sp = 25;
    this.F = 0; this.F_meas = 0; this.F_sp = 0; this.contact = false; this.integ_T = 0; this.integ_F = 0;
    this.k_loop = this.r.flexure ? K_FLEX_LOOP : K_RIGID_LOOP;
    this.rng = new RNG(seed || 7);
    this.rows = []; this.events = [];
    this.melt_seen = false; this.tal = 0; this.F_max_molten = 0; this.result = null;
    this.Tmax_i = 25; this.Tmax_h = 25; this.Fmax = 0;
  }
  const M = Machine.prototype;
  M.zToPulse = z => Math.round(z * 1000 / Z_UM);
  Object.defineProperty(M, 'zt', { get() { return this.z_pulse * Z_UM / 1000; } });
  Object.defineProperty(M, 'cx', { get() { return this.x_pulse * X_UM / 1000; } });
  M.moveZ = function (target, speed) {
    if (!this.r.door_closed) return false;
    const step = Math.max(1, Math.trunc(speed * DT * 1000 / Z_UM)), tp = this.zToPulse(target), d = tp - this.z_pulse;
    this.z_pulse += clip(d, -step, step); return this.z_pulse === tp;
  };
  M.moveX = function (target, speed = 40) {
    if (!this.r.door_closed) return false;
    const step = Math.max(1, Math.trunc(speed * DT * 1000 / X_UM)), tp = Math.round(target * 1000 / X_UM), d = tp - this.x_pulse;
    this.x_pulse += clip(d, -step, step); return this.x_pulse === tp;
  };
  M.moveOptics = function (target, speed = 60) {
    if (!this.r.door_closed) return false;
    this.optics_x += clip(target - this.optics_x, -speed * DT, speed * DT); return Math.abs(this.optics_x - target) < 1e-9;
  };
  M.go = function (s, note) { this.events.push([+this.t.toFixed(2), s, note || '']); this.state = s; this.elapsed = 0; this.sub = 0; };
  M.ev = function (tag, note) { this.events.push([+this.t.toFixed(2), tag, note]); };

  M.physics = function () {
    const r = this.r;
    if (this.die_on_tool || this.die_bonded) {
      const pen = (P.ZT_BOND - this.zt) + DZ_PER_K * (this.Th - 25);
      this.F = this.k_loop * Math.max(0, pen);
    } else if (this.cx > 60 && this.zt <= P.ZT_BOND + 1e-9) {
      this.F = this.k_loop * Math.max(0, P.ZT_BOND - this.zt);
    } else this.F = 0;
    const lsb = P.LC_RANGE / 2 ** P.LC_BITS;
    this.F_meas = pyround((this.F + this.rng.normal(0, P.LC_NOISE)) / lsb) * lsb;
    const contact = this.F > P.CONTACT;
    const g_hi = (this.die_on_tool || this.die_bonded) ? G_HI : 0, g_is = contact ? G_IS : 0;
    let loss = r.coolant ? G_H * (this.Th - 25) : 0.07 * (this.Th - 25);
    if (this.state === 'COOL') loss *= 4.0;
    this.Th += DT * (this.heater - loss - g_hi * (this.Th - this.Ti)) / C_H;
    const tgt = contact ? r.chuck_T : 25;
    this.Ti += DT * (g_hi * (this.Th - this.Ti) + (contact ? g_is : 0.02) * (tgt - this.Ti)) / C_I;
    if (this.Ti >= P.T_MELT && this.contact) { this.tal += DT; this.melt_seen = true; this.F_max_molten = Math.max(this.F_max_molten, this.F); }
  };
  M.tempControl = function (active) {
    if (!active || !this.r.coolant) { this.heater = 0; return; }
    const err = this.T_sp - this.Th, cand = this.integ_T + err * DT, raw = 6 * err + 0.25 * cand;
    if ((raw > 0 && raw < 200) || (raw >= 200 && err < 0) || (raw <= 0 && err > 0)) this.integ_T = cand;
    this.heater = clip(6 * err + 0.25 * this.integ_T, 0, 200);
  };
  M.forceControl = function () {
    if (!this.r.force_control) return;
    const err = this.F_sp - this.F_meas;
    this.integ_F = clip(this.integ_F + err * DT, -5, 5);
    const v = clip(1.2 * err + 0.5 * this.integ_F, -2, 2);
    this.z_pulse -= pyround(v * DT * 1000 / Z_UM);
  };
  M.vision = function () {                              // 측정 모델: 오차 + 잡음 (합성 영상 NCC 의 대체)
    const e = [this.offset[0] + this.rng.normal(0, 0.1), this.offset[1] + this.rng.normal(0, 0.1)];
    return { error_um: e, angle_deg: this.angle + this.rng.normal(0, 0.002) };
  };

  M.step = function () {
    if (this.state === 'DONE' || this.state === 'FAULT') return;
    const r = this.r;
    this.t += DT; this.elapsed += DT;
    const st = this.state;
    if (st === 'READY') this.go('PICKUP', '다이 트레이로 이동');
    else if (st === 'PICKUP') {
      if (this.sub === 0) { const a = this.moveZ(P.ZT_SAFE + 20, 20); if (a && this.moveX(P.X_STROKE)) this.sub = 1; }
      else if (this.sub === 1) { if (this.moveZ(P.ZT_BOND + 0.5, 4)) this.sub = 3; }
      else if (this.sub === 3) {
        this.moveZ(P.ZT_BOND - 1.0, 0.5);
        if (this.F_meas > P.CONTACT) { this.vacuum = true; this.die_on_tool = true; this.sub = 2; this.ev('VAC', `접촉 ${this.F_meas.toFixed(2)} N → 진공 흡착`); }
      } else if (this.sub === 2) { const a = this.moveZ(P.ZT_SAFE, 20); if (a && this.moveX(0)) this.go('ALIGN', '광학 프로브 삽입'); }
    } else if (st === 'ALIGN') {
      if (this.sub === 0) { if (this.moveOptics(0)) this.sub = 1; }
      else if (this.sub === 1 && Math.round(this.elapsed / DT) % 10 === 0) {
        const v = this.vision();
        const cx = 0.65 * v.error_um[0], cy = 0.65 * v.error_um[1], ca = 0.65 * v.angle_deg;
        const w_um = ca * Math.PI / 180 * 60e3;
        this.uvw[0] += Math.round(cx / UVW_UM); this.uvw[1] += Math.round(cy / UVW_UM); this.uvw[2] += Math.round(w_um / UVW_UM);
        this.offset = [this.offset[0] - cx, this.offset[1] - cy]; this.angle -= ca;
        this.align_err_um = Math.max(Math.abs(v.error_um[0]), Math.abs(v.error_um[1]));
        this.lastVision = v;
        if (this.align_err_um < 1.0 && Math.abs(v.angle_deg) < 0.02) this.sub = 2;
        else if (this.elapsed > 8) { this.go('FAULT', '정렬 시간 초과'); this.fault = '정렬 실패'; }
      } else if (this.sub === 2) { if (this.moveOptics(P.OPT_STROKE)) this.go('APPROACH', '급이송 4 mm/s'); }
    } else if (st === 'APPROACH') {
      if (this.moveZ(P.ZT_BOND + 0.5, 4.0)) this.go('SEARCH', '서치 0.5 mm/s');
    } else if (st === 'SEARCH') {
      this.moveZ(P.ZT_BOND - 1.0, 0.5);
      if (this.F_meas > P.CONTACT) { this.contact = true; this.F_sp = this.F_meas; this.integ_F = 0; this.go('LOAD', `접촉 감지 ${this.F_meas.toFixed(2)} N → 하중 제어 전환`); }
    } else if (st === 'LOAD' || st === 'HEAT' || st === 'HOLD') {
      const pre = this.Ti >= P.T_MELT - 15 && st !== 'LOAD';
      const tF = pre ? r.F_melt : r.F, rate = pre ? 50 : 15;
      this.F_sp = this.F_sp < tF ? Math.min(tF, this.F_sp + rate * DT) : Math.max(tF, this.F_sp - rate * DT);
      if (r.force_control) this.forceControl();
      else if (st === 'LOAD') this.moveZ(P.ZT_BOND - r.F / this.k_loop, 0.5);
      if (st === 'LOAD' && this.elapsed > 10) { this.go('FAULT', '하중 수렴 실패(발진·리밋사이클)'); this.fault = '하중 수렴 실패'; }
      if (this.state === 'LOAD' && Math.abs(this.F_meas - r.F) < 0.3 + 0.03 * r.F * (r.force_control ? 0 : 1) && this.elapsed > 0.5) this.go('HEAT', `하중 ${r.F.toFixed(0)} N 도달 → 가열`);
      if (st === 'HEAT' || st === 'HOLD') this.T_sp = Math.min(r.T, this.T_sp + r.ramp * DT);
      if (st === 'HEAT' && this.T_sp >= r.T && Math.abs(this.Th - r.T) < 2) this.go('HOLD', `${r.dwell} s 유지`);
      if (st === 'HOLD' && this.elapsed >= r.dwell) this.go('COOL', '히터 OFF, 하중 유지 냉각');
    } else if (st === 'COOL') {
      this.forceControl();
      if (this.Ti < P.T_MELT - 40) { this.vacuum = false; this.die_on_tool = false; this.die_bonded = true; this.placed = true; this.go('RELEASE', '진공 해제, 상승'); }
    } else if (st === 'RELEASE') {
      this.die_bonded = false;
      if (this.moveZ(P.ZT_MAX, 20)) this.go('DONE', '공정 종료');
    }
    this.tempControl(this.state === 'HEAT' || this.state === 'HOLD');
    this.physics();
    if (!r.coolant && (this.state === 'HEAT' || this.state === 'HOLD')) { this.heater = 0; this.go('FAULT', '냉각수 유량 없음 → 히터 차단'); this.fault = '냉각수 인터록'; }
    if (this.Th > 420 || this.F > 55) { this.heater = 0; this.go('FAULT', `한계 초과 T=${this.Th.toFixed(0)}°C F=${this.F.toFixed(1)} N`); this.fault = '과온/과하중'; }
    if (this.t > 400) this.go('FAULT', '시간 초과');
    if (this.state === 'FAULT') this.heater = 0;
    this.Tmax_i = Math.max(this.Tmax_i, this.Ti); this.Tmax_h = Math.max(this.Tmax_h, this.Th); this.Fmax = Math.max(this.Fmax, this.F);
    this.rows.push([+this.t.toFixed(2), this.state, +this.Th.toFixed(3), +this.Ti.toFixed(3), +this.T_sp.toFixed(2), +this.F.toFixed(4), +this.F_meas.toFixed(4),
      +this.F_sp.toFixed(3), +this.heater.toFixed(2), +this.zt.toFixed(5), this.z_pulse, +this.cx.toFixed(4), this.x_pulse, +this.optics_x.toFixed(2), this.vacuum ? 1 : 0, ...this.uvw]);
    if ((this.state === 'DONE' || this.state === 'FAULT') && !this.result) this.evaluate();
  };

  M.evaluate = function () {
    const r = this.r, Tm = P.T_MELT;
    const A = r.bump_n * Math.PI * (r.bump_d_um / 1000) ** 2 / 4;
    const p_max = this.Fmax / A, p_molten = this.F_max_molten / A;
    const Ti = this.Tmax_i, Th = this.Tmax_h;
    const checks = [
      ['접합 온도', Ti >= Tm + 20 && this.tal >= 2.0, `계면 최고 ${Ti.toFixed(0)}°C (기준 ≥${Tm + 20}), TAL ${this.tal.toFixed(1)} s (기준 ≥2 s)`],
      ['과열', Ti <= 320, `계면 최고 ${Ti.toFixed(0)}°C (기준 ≤320, 히터 최고 ${Th.toFixed(0)}°C)`],
      ['접촉 압력', p_max >= 5.0, `범프 최대 압력 ${p_max.toFixed(1)} MPa (기준 ≥5)`],
      ['용융 중 압력', !this.melt_seen || p_molten <= 30.0, `용융 중 최대 ${p_molten.toFixed(1)} MPa (기준 ≤30, 범프 붕괴·브리지 위험)`],
      ['정렬', this.align_err_um !== null && this.align_err_um < 1.0, `잔차 ${this.align_err_um === null ? '—' : this.align_err_um.toFixed(2)} μm (합성 기준 <1)`],
    ];
    const ok = this.state === 'DONE' && checks.every(c => c[1]);
    const verdict = ok ? '양호(모의)' : (this.state === 'FAULT' ? '중단' : '불량 위험(모의)');
    this.result = { verdict, state: this.state, fault: this.fault, checks: checks.map(([item, pass, detail]) => ({ item, pass, detail })),
      T_iface_max: Ti, T_heater_max: Th, TAL_s: this.tal, F_max: this.Fmax, p_bump_max_MPa: p_max, p_molten_max_MPa: p_molten, bump_area_mm2: A, time_s: this.t };
    return this.result;
  };

  const COLS = ['time_s', 'state', 'heater_C', 'interface_C', 'temp_setpoint_C', 'force_true_N', 'force_meas_N', 'force_setpoint_N', 'heater_W',
    'tool_z_mm', 'z_pulse', 'carriage_x_mm', 'x_pulse', 'optics_x_mm', 'vacuum', 'uvw_u_pulse', 'uvw_v_pulse', 'uvw_w_pulse'];
  function run(recipe, seed, maxT = 400) {
    const m = new Machine(recipe, seed);
    while (m.state !== 'DONE' && m.state !== 'FAULT' && m.t < maxT) m.step();
    if (!m.result) m.evaluate();
    return m;
  }
  const API = { P, DT, Machine, run, STATES_KR, DEFAULT_RECIPE, SCENARIOS, COLS, K_FLEX_LOOP, K_RIGID_LOOP };
  if (typeof module !== 'undefined' && module.exports) module.exports = API;
  else root.TCB = API;
})(typeof self !== 'undefined' ? self : this);
