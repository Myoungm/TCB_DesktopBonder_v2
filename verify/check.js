/* 웹 엔진(app/js/engine.js)과 파이썬 원본(simulator/results_v2/scenario_summary.csv)의 시나리오 결과 비교
   사용: node verify/check.js */
const fs = require('fs'), path = require('path');
const T = require('../app/js/engine.js');
const csv = fs.readFileSync(path.join(__dirname, '../simulator/results_v2/scenario_summary.csv'), 'utf8').replace(/^﻿/, '').trim().split(/\r?\n/);
const py = {};
for (const line of csv.slice(1)) {
  const c = line.match(/("([^"]|"")*"|[^,]*)(,|$)/g).map(s => s.replace(/,$/, '').replace(/^"|"$/g, ''));
  py[c[0].split(' ')[0]] = { state: c[1], verdict: c[2], Ti: +c[3], Th: +c[4], TAL: +c[5], Fmax: +c[6], pm: +c[8], t: +c[9] };
}
const tol = { Ti: 1, Th: 1, TAL: 0.2, Fmax: 0.6, pm: 0.3 };
let bad = 0;
console.log('시나리오  상태(py/js)      판정(py/js)                계면최고   히터최고   TAL      최대하중   용융압력');
for (const [k, , rec] of T.SCENARIOS) {
  const m = T.run(rec), r = m.result, p = py[k];
  const js = { Ti: r.T_iface_max, Th: r.T_heater_max, TAL: r.TAL_s, Fmax: r.F_max, pm: r.p_molten_max_MPa };
  const ok = p.state === r.state && p.verdict === r.verdict && Object.keys(tol).every(q => Math.abs(js[q] - p[q]) <= tol[q]);
  if (!ok) bad++;
  const f = q => `${p[q]}/${js[q].toFixed(q === 'TAL' || q === 'Fmax' || q === 'pm' ? 1 : 0)}`.padEnd(10);
  console.log(`${k.padEnd(8)}${(p.state + '/' + r.state).padEnd(16)}${(p.verdict + '/' + r.verdict).padEnd(26)}${f('Ti')}${f('Th')}${f('TAL')}${f('Fmax')}${f('pm')}${ok ? 'OK' : '<-- 차이'}`);
}
console.log(bad ? `차이 ${bad}건` : '9개 시나리오 모두 파이썬 원본과 일치 (허용 오차: 온도 1 °C, TAL 0.2 s, 하중 0.6 N, 압력 0.3 MPa)');
process.exit(bad ? 1 : 0);
