/* TCB Desktop Bonder v2 — 화면 로직 */
(function () {
  'use strict';
  const T = window.TCB, P = T.P;
  const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
  const TM = P.T_MELT;

  // ------------------------------------------------------------ 레시피
  const FIELDS = [
    ['T', '히터 설정 [°C]', 150, 415, 5], ['F', '본딩 하중 [N]', 1, 50, 1], ['dwell', '유지 시간 [s]', 1, 30, 1],
    ['F_melt', '용융 직전 하중 [N]', 1, 50, 1], ['ramp', '승온 속도 [K/s]', 5, 40, 1], ['chuck_T', '기판 예열 [°C]', 25, 200, 5],
    ['bump_n', '범프 수', 25, 1600, 25], ['bump_d_um', '범프 지름 [μm]', 20, 120, 5],
  ];
  const SW = [['force_control', '하중 제어', '끄면 계산한 압입량까지 내려가 위치를 고정'], ['flexure', '플렉셔 (25 N/mm)', '끄면 하중 루프가 약 4.3 kN/mm로 단단해짐'],
    ['coolant', '냉각수 유량', '끄면 가열 단계에서 히터 차단'], ['door_closed', '안전 도어 닫힘', '열면 모든 축 정지 (공정 중 변경 가능)']];
  let recipe = Object.assign({}, T.DEFAULT_RECIPE);
  function buildRecipe() {
    const el = $('#recipe'); el.innerHTML = '';
    for (const [k, label, mn, mx, st] of FIELDS) {
      const lab = document.createElement('label'); lab.textContent = label; el.appendChild(lab);
      const inp = document.createElement('input'); inp.type = 'number'; inp.min = mn; inp.max = mx; inp.step = st; inp.value = recipe[k]; inp.id = 'r_' + k;
      inp.onchange = () => { recipe[k] = Math.min(mx, Math.max(mn, +inp.value)); inp.value = recipe[k]; updPress(); };
      el.appendChild(inp);
    }
    const sw = $('#switches'); sw.innerHTML = '';
    for (const [k, t, d] of SW) {
      const lab = document.createElement('label');
      lab.innerHTML = `<input type="checkbox" ${recipe[k] ? 'checked' : ''}><span>${t}<small>${d}</small></span>`;
      lab.querySelector('input').onchange = e => {
        recipe[k] = e.target.checked;
        if (m && running && (k === 'door_closed' || k === 'coolant')) { m.r[k] = recipe[k]; m.ev('IO', `${t} → ${recipe[k] ? 'ON' : 'OFF'}`); }
      };
      sw.appendChild(lab);
    }
    updPress();
  }
  function updPress() {
    const A = recipe.bump_n * Math.PI * (recipe.bump_d_um / 1000) ** 2 / 4;
    $('#pressBox').innerHTML = `범프 접촉 면적 <b>${A.toFixed(3)} mm²</b> (${recipe.bump_n}개 × Ø${recipe.bump_d_um} μm)<br>` +
      `본딩 하중 ${recipe.F} N → 범프 압력 <b>${(recipe.F / A).toFixed(1)} MPa</b><br>` +
      `용융 직전 하중 ${recipe.F_melt} N → <b>${(recipe.F_melt / A).toFixed(1)} MPa</b> <span style="color:${recipe.F_melt / A > 30 ? '#c0392b' : '#5d6a80'}">(기준 ≤ 30)</span><br>` +
      `<span style="color:#5d6a80">같은 ${recipe.F} N을 10×10 mm 다이 전체로 나누면 ${(recipe.F / 100).toFixed(2)} MPa</span>`;
  }

  // ------------------------------------------------------------ 시나리오 버튼
  const sb = $('#scenBtns');
  for (const [k, name, rec] of T.SCENARIOS) {
    const b = document.createElement('button'); b.innerHTML = `<b>${k}</b> ${name}`;
    b.onclick = () => { recipe = Object.assign({}, T.DEFAULT_RECIPE, rec); buildRecipe(); start(); };
    sb.appendChild(b);
  }

  // ------------------------------------------------------------ 장면
  // scene.js 는 기말 디지털 트윈과 같은 모듈 → 필요한 필드만 맞춰 준다
  T.P.Z_SUB_TOP = window.TCB_MESH.ref.Z_SUB_TOP;
  const scene = new window.TwinScene($('#viewer'));
  scene.onPick = null;
  $$('[data-cam]').forEach(b => b.onclick = () => scene.setCam(b.dataset.cam));
  $('#showCover').onchange = e => scene.showCover(e.target.checked);
  function view(m) {
    return { zt: m.zt, x: m.cx, optics: m.optics_x, dieOnTool: m.die_on_tool, dieBonded: m.die_bonded || m.placed, contact: m.contact && m.die_on_tool,
      Ti: m.Ti, Th: m.Th, dieT: 0.5, k: 0, N: 1, joints: m.placed ? [{ T: m.Ti }] : [] };
  }
  const idle = { zt: P.ZT_MAX, x: 0, optics: P.OPT_STROKE, dieOnTool: false, dieBonded: false, contact: false, Ti: 25, Th: 25, dieT: 0.5, k: 0, N: 1, joints: [] };

  // ------------------------------------------------------------ 운전
  let m = null, running = false, speed = 10, last = performance.now();
  function start() {
    $$('.tab').forEach(t => t.classList.toggle('on', t.id === 'tab-run')); $$('#tabs button').forEach(b => b.classList.toggle('on', b.dataset.tab === 'run'));
    m = new T.Machine(recipe, 7); running = true; $('#resultBox').innerHTML = '진행 중…'; $('#bPause').textContent = '⏸ 일시정지';
    scene.setCam('iso');
  }
  $('#bStart').onclick = start;
  $('#bPause').onclick = () => { if (!m || m.result) return; running = !running; $('#bPause').textContent = running ? '⏸ 일시정지' : '▶ 계속'; };
  $('#bEstop').onclick = () => { if (!m || m.result) return; m.heater = 0; m.go('FAULT', '비상정지 버튼 (모의) — 실제 안전 회로를 대신하지 않음'); m.fault = '비상정지'; m.evaluate(); };
  $('#speed').oninput = e => { speed = +e.target.value; $('#speedV').textContent = speed + '×'; };
  $('#bCsv').onclick = () => {
    if (!m) return;
    const txt = '﻿' + [T.COLS.join(',')].concat(m.rows.map(r => r.join(','))).join('\n');
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([txt], { type: 'text/csv' })); a.download = 'tcb_v2_run.csv'; a.click();
  };

  const FLOW = ['PICKUP', 'ALIGN', 'APPROACH', 'SEARCH', 'LOAD', 'HEAT', 'HOLD', 'COOL', 'RELEASE', 'DONE'];
  function frame(now) {
    const dt = Math.min(0.1, (now - last) / 1000); last = now;
    if (m && running && !m.result) {
      const n = Math.round(speed * dt / T.DT);
      for (let i = 0; i < n && !m.result; i++) m.step();
      if (m.result) { running = false; showResult(); }
    }
    draw();
    scene.render();
    requestAnimationFrame(frame);
  }

  let lastDraw = 0;
  function draw() {
    scene.update(m ? view(m) : idle);
    const st = m ? m.state : 'READY';
    const chip = $('#stateChip'); chip.textContent = T.STATES_KR[st] || st;
    chip.className = 'chip' + (st === 'FAULT' ? ' fault' : st === 'DONE' ? ' done' : (m && !running && !m.result) ? ' pause' : '');
    const r = m ? m.r : recipe;
    $('#modeChip').textContent = `${r.force_control ? '하중 제어' : '위치 유지'} · ${r.flexure ? '플렉셔 있음' : '플렉셔 없음'}${r.coolant ? '' : ' · 냉각수 없음'}${r.door_closed ? '' : ' · 도어 열림'}`;
    if (m) {
      const A = r.bump_n * Math.PI * (r.bump_d_um / 1000) ** 2 / 4;
      $('#readout').innerHTML = `<span>시간</span><b>${m.t.toFixed(1)} s</b><span>히터</span><b>${m.Th.toFixed(0)} °C</b><span>범프 계면</span><b>${m.Ti.toFixed(0)} °C</b>` +
        `<span>하중 (측정)</span><b>${m.F_meas.toFixed(2)} N</b><span>범프 압력</span><b>${(m.F / A).toFixed(1)} MPa</b><span>툴 Z</span><b>${m.zt.toFixed(3)} mm</b>` +
        `<span>Z 펄스</span><b>${m.z_pulse.toLocaleString()}</b><span>히터 출력</span><b>${m.heater.toFixed(0)} W</b>`;
    } else $('#readout').innerHTML = '<span>상태</span><b>대기</b>';
    const seen = m ? new Set(m.rows.map(x => x[1])) : new Set();
    $('#flow').innerHTML = FLOW.map(s => `<div class="${s === st ? 'on' : (st === 'FAULT' && seen.has(s) && s === [...seen].filter(x => x !== 'FAULT').pop()) ? 'bad' : seen.has(s) ? 'done' : ''}">${T.STATES_KR[s]}</div>`).join('');
    const now = performance.now(); if (now - lastDraw < 120 && running) return; lastDraw = now;
    if (!m || (!running && m._drawn === m.rows.length)) return; m._drawn = m.rows.length;
    const rows = m.rows, x1 = Math.max(70, m.t);
    const s = (i) => rows.map(x => [x[0], x[i]]);
    Charts.draw($('#cT'), { x0: 0, x1, y0: 0, y1: Math.max(320, m.Tmax_h + 20), xunit: 's', series: [{ data: s(4), color: '#555', dash: 1, width: 1 }, { data: s(2), color: '#e4572e' }, { data: s(3), color: '#1f6feb' }],
      hlines: [{ y: TM, color: '#c62828', dash: 1, label: `융점 ${TM} · 판정 기준 ${TM + 20} °C` }, { y: TM + 20, color: '#e08e0b', dash: 1 }] });
    Charts.draw($('#cF'), { x0: 0, x1, y0: 0, y1: Math.max(25, m.Fmax * 1.15, r.F * 1.2), xunit: 's', series: [{ data: s(6), color: '#9ccc65', width: 1 }, { data: s(7), color: '#555', dash: 1, width: 1 }, { data: s(5), color: '#2e7d32' }],
      hlines: [{ y: 55, color: '#c62828', dash: 1, label: '과하중 인터록 55 N' }] });
    Charts.draw($('#cZ'), { x0: 0, x1, y0: 105, y1: 175, xunit: 's', series: [{ data: s(9), color: '#00897b' }], hlines: [{ y: P.ZT_BOND, color: '#c62828', dash: 1, label: '접촉 112.5 mm' }] });
    $('#eventLog').innerHTML = m.events.slice().reverse().map(([t, k, n]) => `<div class="${k === 'FAULT' ? 'a' : ''}">${t.toFixed(2).padStart(6)} s  ${T.STATES_KR[k] || k}  ${n}</div>`).join('');
  }

  function showResult() {
    const R = m.result, cls = R.verdict.startsWith('양호') ? 'ok' : R.state === 'FAULT' ? 'stop' : 'bad';
    let html = `<div class="verdict ${cls}">${R.verdict}</div>`;
    if (R.fault) html += `<div>중단 원인: <b>${R.fault}</b></div>`;
    html += '<table><tr><th style="text-align:left">항목</th><th>결과</th></tr>' +
      R.checks.map(c => `<tr><td style="text-align:left">${c.item}<br><span style="color:#5d6a80">${c.detail}</span></td><td class="${c.pass ? '' : 'd'}">${c.pass ? '통과' : '불합격'}</td></tr>`).join('') + '</table>';
    html += `<p class="hint">공정 시간 ${R.time_s.toFixed(1)} s · 최대 하중 ${R.F_max.toFixed(1)} N · TAL ${R.TAL_s.toFixed(1)} s</p>`;
    $('#resultBox').innerHTML = html;
    if (R.state === 'FAULT') scene.setCam('head');
  }

  // ------------------------------------------------------------ 시나리오 9종
  const COL = ['#1f6feb', '#e08e0b', '#c0392b', '#8e44ad', '#16a085', '#e4572e', '#7f8c8d', '#2c3e50', '#27ae60'];
  $('#bScn').onclick = () => {
    $('#scnTable').innerHTML = '실행 중…';
    setTimeout(() => {
      const runs = T.SCENARIOS.map(([k, name, rec]) => ({ k, name, m: T.run(rec, 7) }));
      const vcls = v => v.startsWith('양호') ? 'ok' : v === '중단' ? 'stop' : 'bad';
      $('#scnTable').innerHTML = '<table><tr><th style="text-align:left">시나리오</th><th>판정</th><th>계면 최고</th><th>히터 최고</th><th>TAL</th><th>최대 하중</th><th>용융 중 압력</th><th style="text-align:left">사유</th></tr>' +
        runs.map(({ k, name, m }) => {
          const R = m.result, why = (R.fault ? R.fault + ' · ' : '') + R.checks.filter(c => !c.pass).map(c => c.item).join(', ');
          return `<tr><td style="text-align:left"><b>${k}</b> ${name}</td><td><span class="${vcls(R.verdict)}" style="font-weight:700">${R.verdict}</span></td><td>${R.T_iface_max.toFixed(0)} °C</td><td>${R.T_heater_max.toFixed(0)} °C</td>` +
            `<td>${R.TAL_s.toFixed(1)} s</td><td>${R.F_max.toFixed(1)} N</td><td>${R.p_molten_max_MPa ? R.p_molten_max_MPa.toFixed(1) + ' MPa' : '—'}</td><td style="text-align:left;color:#5d6a80">${why || '—'}</td></tr>`;
        }).join('') + '</table>';
      const tmax = Math.max(...runs.map(r => r.m.t));
      const lg = runs.map((r, i) => `<i style="--c:${COL[i]}"></i>${r.k}`).join(' ');
      $('#scnLgT').innerHTML = lg; $('#scnLgF').innerHTML = lg;
      Charts.draw($('#sT'), { x0: 0, x1: tmax, y0: 0, y1: 370, xunit: 's', series: runs.map((r, i) => ({ data: r.m.rows.map(x => [x[0], x[3]]), color: COL[i] })), hlines: [{ y: TM, color: '#c62828', dash: 1, label: `융점 ${TM} °C` }] });
      Charts.draw($('#sF'), { x0: 0, x1: tmax, y0: 0, y1: 60, xunit: 's', series: runs.map((r, i) => ({ data: r.m.rows.map(x => [x[0], x[5]]), color: COL[i] })), hlines: [{ y: 55, color: '#c62828', dash: 1, label: '55 N' }] });
    }, 30);
  };

  // ------------------------------------------------------------ 탭 · 시작
  $$('#tabs button').forEach(b => b.onclick = () => {
    $$('#tabs button').forEach(x => x.classList.toggle('on', x === b));
    $$('.tab').forEach(t => t.classList.toggle('on', t.id === 'tab-' + b.dataset.tab));
    if (b.dataset.tab === 'scn' && !$('#scnTable').innerHTML) $('#bScn').click();
    scene.resize();
  });
  buildRecipe();
  const q = new URLSearchParams(location.search);
  if (q.get('s')) { const sc = T.SCENARIOS.find(x => x[0].toLowerCase() === q.get('s').toLowerCase()); if (sc) { recipe = Object.assign({}, T.DEFAULT_RECIPE, sc[2]); buildRecipe(); } }
  if (q.get('speed')) { speed = +q.get('speed'); $('#speed').value = speed; $('#speedV').textContent = speed + '×'; }
  if (q.get('tab') === 'scn') $('#tabs button[data-tab=scn]').click();
  if (q.get('autostart')) start();
  requestAnimationFrame(frame);
  window.APP = { get m() { return m; }, start, scene, setSpeed: s => { speed = s; } };
})();
