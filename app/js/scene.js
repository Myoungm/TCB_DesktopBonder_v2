/* 3D 장면: 중간 CAD(97부품) + 공정 상태 애니메이션 */
(function (root) {
  'use strict';
  const T3 = root.THREE;
  const v = (x, y, z) => new T3.Vector3(x, z, -y);      // CAD(z-up, mm) → three(y-up)

  function decode(part) {
    const q = new Int16Array(Uint8Array.from(atob(part.p), c => c.charCodeAt(0)).buffer);
    const idx = new Uint32Array(Uint8Array.from(atob(part.i), c => c.charCodeAt(0)).buffer);
    const [lx, ly, lz, sx, sy, sz] = part.b, pos = new Float32Array(q.length);
    for (let i = 0; i < q.length; i += 3) {
      pos[i] = lx + (q[i] + 32767) / 65534 * sx; pos[i + 1] = ly + (q[i + 1] + 32767) / 65534 * sy; pos[i + 2] = lz + (q[i + 2] + 32767) / 65534 * sz;
    }
    const g = new T3.BufferGeometry();
    g.setAttribute('position', new T3.BufferAttribute(pos, 3)); g.setIndex(new T3.BufferAttribute(idx, 1)); g.computeVertexNormals();
    return g;
  }

  function Scene(el) {
    const W = el.clientWidth, H = el.clientHeight;
    this.el = el;
    this.renderer = new T3.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
    this.renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
    this.renderer.setSize(W, H); el.appendChild(this.renderer.domElement);
    this.scene = new T3.Scene();
    this.camera = new T3.PerspectiveCamera(32, W / H, 5, 8000);
    this.scene.add(new T3.HemisphereLight(0xffffff, 0x8a96a8, 1.05));
    const d1 = new T3.DirectionalLight(0xffffff, 1.25); d1.position.set(600, 900, 700); this.scene.add(d1);
    const d2 = new T3.DirectionalLight(0xcfe0ff, 0.45); d2.position.set(-700, 300, -500); this.scene.add(d2);

    this.root = new T3.Group(); this.scene.add(this.root);
    this.groups = { fixed: new T3.Group(), z: new T3.Group(), x: new T3.Group(), optics: new T3.Group() };
    for (const g of Object.values(this.groups)) this.root.add(g);
    this.parts = {}; this.coverMeshes = [];
    const cover = new Set(root.TCB_MESH.ref.cover);
    for (const p of root.TCB_MESH.parts) {
      const isCover = cover.has(p.n);
      const mat = new T3.MeshStandardMaterial({
        color: new T3.Color(p.c[0], p.c[1], p.c[2]), metalness: 0.25, roughness: 0.55,
        transparent: isCover || /prism|relay/.test(p.n), opacity: isCover ? 0.18 : (/prism|relay/.test(p.n) ? 0.7 : 1),
        depthWrite: !isCover,
      });
      const m = new T3.Mesh(decode(p), mat);
      m.userData = p; m.name = p.n;
      // 좌표 변환: CAD 좌표 그대로 넣고 루트에서 회전
      this.groups[p.m].add(m); this.parts[p.n] = m;
      if (isCover) { this.coverMeshes.push(m); m.visible = false; }
    }
    this.root.rotation.x = -Math.PI / 2;      // CAD z-up → y-up
    // CAD의 'die'는 중간 도면에서 툴 아래 고정 위치(z 131)에 그린 표시용 형상 → 공정 다이는 아래 dieTool/stackMeshes가 그리므로 숨김
    if (this.parts.die) this.parts.die.visible = false;

    // 공정 소품: 다이(툴에 흡착), 적층 다이, 트레이 다이
    this.dieMat = new T3.MeshStandardMaterial({ color: 0x3a4a63, metalness: 0.5, roughness: 0.35 });
    this.dieTool = new T3.Mesh(new T3.BoxGeometry(10, 10, 0.5), this.dieMat.clone()); this.dieTool.visible = false; this.groups.z.add(this.dieTool);
    this.stackMeshes = []; this.trayDies = [];
    this.heatOrig = {};
    for (const n of ['aln_heater', 'bond_tool']) if (this.parts[n]) this.heatOrig[n] = this.parts[n].material.color.clone();

    // 카메라 조작
    this.target = v(0, 0, 150); this.sph = { r: 1350, th: 0.75, ph: 1.05 };
    this.setCam('iso', true);
    this._bindOrbit();
    this.ray = new T3.Raycaster(); this.onPick = null;
    window.addEventListener('resize', () => this.resize());
  }

  Scene.prototype.resize = function () {
    const W = this.el.clientWidth, H = this.el.clientHeight;
    this.renderer.setSize(W, H); this.camera.aspect = W / H; this.camera.updateProjectionMatrix();
  };
  Scene.prototype.setCam = function (name, instant) {
    const presets = {
      iso: { t: v(0, 0, 150), r: 1350, th: 0.75, ph: 1.05 },
      head: { t: v(0, 0, 110), r: 230, th: 0.62, ph: 1.25 },
      front: { t: v(0, 0, 170), r: 1250, th: 0.0, ph: 1.42 },
      stack: { t: v(0, 0, 98), r: 75, th: 0.35, ph: 1.38 },
    };
    const p = presets[name] || presets.iso;
    this.camGoal = { t: p.t.clone(), r: p.r, th: p.th, ph: p.ph };
    if (instant) { this.target.copy(p.t); Object.assign(this.sph, { r: p.r, th: p.th, ph: p.ph }); }
  };
  Scene.prototype._bindOrbit = function () {
    const c = this.renderer.domElement; let drag = null;
    c.addEventListener('contextmenu', e => e.preventDefault());
    c.addEventListener('pointerdown', e => { drag = { x: e.clientX, y: e.clientY, b: e.button, moved: false }; c.setPointerCapture(e.pointerId); this.camGoal = null; });
    c.addEventListener('pointermove', e => {
      if (!drag) return;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y; drag.x = e.clientX; drag.y = e.clientY;
      if (Math.abs(dx) + Math.abs(dy) > 2) drag.moved = true;
      if (drag.b === 0 && !e.shiftKey) { this.sph.th -= dx * 0.006; this.sph.ph = Math.min(3.0, Math.max(0.1, this.sph.ph - dy * 0.006)); }
      else {
        const k = this.sph.r * 0.0015;
        const right = new T3.Vector3().setFromMatrixColumn(this.camera.matrix, 0), up = new T3.Vector3().setFromMatrixColumn(this.camera.matrix, 1);
        this.target.addScaledVector(right, -dx * k).addScaledVector(up, dy * k);
      }
    });
    c.addEventListener('pointerup', e => {
      if (drag && !drag.moved) this._pick(e);
      drag = null;
    });
    c.addEventListener('wheel', e => { e.preventDefault(); this.camGoal = null; this.sph.r = Math.min(4000, Math.max(30, this.sph.r * (e.deltaY > 0 ? 1.12 : 0.89))); }, { passive: false });
  };
  Scene.prototype._pick = function (e) {
    const r = this.renderer.domElement.getBoundingClientRect();
    const m = new T3.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    this.ray.setFromCamera(m, this.camera);
    const hits = this.ray.intersectObjects(Object.values(this.parts).filter(p => p.visible), false);
    if (this.onPick) this.onPick(hits.length ? hits[0].object.userData : null);
  };
  Scene.prototype.showCover = function (on) { for (const m of this.coverMeshes) m.visible = on; };

  // 온도 → 색 (상온 회색 → 적열)
  function heatColor(T, base) {
    const a = Math.max(0, Math.min(1, (T - 60) / 340));
    const hot = new T3.Color().setHSL(0.08 - 0.08 * a, 1, 0.35 + 0.25 * a);
    return base.clone().lerp(hot, a);
  }
  function jointColor(T) {
    const a = Math.max(0, Math.min(1, (T - 25) / 260));
    return new T3.Color().setHSL(0.62 - 0.62 * a, 0.85, 0.5);
  }

  /** 엔진 상태를 장면에 반영 */
  Scene.prototype.update = function (m) {
    const P = root.TCB.P, ref = root.TCB_MESH.ref;
    const tv = 0.5;                                          // 화면용 다이 두께 (박형 다이도 0.5 mm로 과장 표시)
    const OFF = ref.Z_SUB_TOP - P.Z_SUB_TOP;                 // 엔진 z 기준(기판 윗면 96 mm) → CAD z 기준(112 mm) 보정
    const carrying = m.dieOnTool || m.dieBonded;
    const visExtra = carrying ? (m.joints.length + 1) * (tv - m.dieT) : 0;   // 화면 두께 과장분만큼 툴 높이 보정
    this.groups.z.position.set(0, 0, Math.min(m.zt + OFF, ref.ZT_MAX) + visExtra - ref.ZT_SAFE);   // 원점 170 mm는 CAD 행정 끝으로 제한
    this.groups.x.position.set(m.x, 0, 0);
    this.groups.optics.position.set(m.optics, 0, 0);
    // 툴의 다이
    this.dieTool.visible = !!m.dieOnTool;
    this.dieTool.position.set(0, 0, ref.ZT_SAFE - tv / 2);
    this.dieTool.material.color.copy(m.dieOnTool && m.contact ? jointColor(m.Ti) : new T3.Color(0x3a4a63));
    // 적층 다이 (x 그룹, 기판 위)
    const want = m.joints.length + (m.dieBonded && !m.dieOnTool && m.joints.length === m.k ? 1 : 0);
    while (this.stackMeshes.length < want) {
      const s = new T3.Mesh(new T3.BoxGeometry(10, 10, tv), this.dieMat.clone()); this.groups.x.add(s); this.stackMeshes.push(s);
    }
    while (this.stackMeshes.length > want) { const s = this.stackMeshes.pop(); this.groups.x.remove(s); }
    this.stackMeshes.forEach((s, i) => { s.position.set(0, 0, ref.Z_SUB_TOP + tv * i + tv / 2); s.material.color.copy(jointColor(i < m.joints.length ? m.joints[i].T : m.Ti)); });
    // 트레이 다이 (남은 개수)
    const left = m.N - m.joints.length - (carrying ? 1 : 0);
    const nTray = Math.max(0, Math.min(8, left));
    while (this.trayDies.length < nTray) { const s = new T3.Mesh(new T3.BoxGeometry(10, 10, tv), this.dieMat.clone()); this.groups.x.add(s); this.trayDies.push(s); }
    while (this.trayDies.length > nTray) { const s = this.trayDies.pop(); this.groups.x.remove(s); }
    this.trayDies.forEach((s, i) => { s.position.set(ref.DIE_TRAY_OFFSET_X + (i === 0 ? 0 : 0), i === 0 ? 0 : 14 * i, ref.Z_SUB_TOP + tv / 2); });
    // 히터·툴 발열 색
    for (const n in this.heatOrig) this.parts[n].material.color.copy(heatColor(m.Th, this.heatOrig[n]));
  };

  Scene.prototype.render = function () {
    if (this.camGoal) {
      const g = this.camGoal, k = 0.12;
      this.target.lerp(g.t, k); this.sph.r += (g.r - this.sph.r) * k; this.sph.th += (g.th - this.sph.th) * k; this.sph.ph += (g.ph - this.sph.ph) * k;
      if (Math.abs(g.r - this.sph.r) < 0.5) this.camGoal = null;
    }
    const s = this.sph;
    this.camera.position.set(this.target.x + s.r * Math.sin(s.ph) * Math.sin(s.th), this.target.y + s.r * Math.cos(s.ph), this.target.z + s.r * Math.sin(s.ph) * Math.cos(s.th));
    this.camera.lookAt(this.target);
    this.renderer.render(this.scene, this.camera);
  };

  root.TwinScene = Scene;
})(window);
