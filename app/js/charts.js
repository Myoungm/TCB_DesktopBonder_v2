/* 경량 캔버스 선 그래프 (외부 라이브러리 없이 file://에서 동작) */
(function (root) {
  'use strict';
  function fit(cv) {
    const r = cv.getBoundingClientRect(), d = window.devicePixelRatio || 1;
    const w = Math.max(50, Math.round(r.width * d)), h = Math.max(50, Math.round(r.height * d));
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
    return d;
  }
  function niceStep(span, n) {
    const raw = span / n, p = Math.pow(10, Math.floor(Math.log10(raw))), m = raw / p;
    return (m < 1.5 ? 1 : m < 3 ? 2 : m < 7 ? 5 : 10) * p;
  }
  /**
   * draw(canvas, {x0,x1,y0,y1, series:[{data:[[x,y],...], color, dash, width}], hlines:[{y,color,dash,label}], xlabel, bands:[{x0,x1,color}]})
   */
  function draw(cv, o) {
    const d = fit(cv), ctx = cv.getContext('2d'), W = cv.width, H = cv.height;
    const L = 38 * d, R = 8 * d, T = 8 * d, B = 20 * d, pw = W - L - R, ph = H - T - B;
    ctx.clearRect(0, 0, W, H);
    let { x0, x1, y0, y1 } = o;
    if (!(x1 > x0)) x1 = x0 + 1; if (!(y1 > y0)) y1 = y0 + 1;
    const X = x => L + (x - x0) / (x1 - x0) * pw, Y = y => T + ph - (y - y0) / (y1 - y0) * ph;
    ctx.font = `${10 * d}px Malgun Gothic, sans-serif`; ctx.fillStyle = '#7b8798'; ctx.strokeStyle = '#eef1f5'; ctx.lineWidth = 1 * d;
    for (const b of (o.bands || [])) { ctx.fillStyle = b.color; ctx.fillRect(X(Math.max(x0, b.x0)), T, X(Math.min(x1, b.x1)) - X(Math.max(x0, b.x0)), ph); }
    ctx.fillStyle = '#7b8798';
    const ys = niceStep(y1 - y0, 4);
    for (let y = Math.ceil(y0 / ys) * ys; y <= y1 + 1e-9; y += ys) {
      ctx.beginPath(); ctx.moveTo(L, Y(y)); ctx.lineTo(L + pw, Y(y)); ctx.stroke();
      ctx.textAlign = 'right'; ctx.fillText(+y.toFixed(3) + '', L - 4 * d, Y(y) + 3 * d);
    }
    const xs = niceStep(x1 - x0, 6);
    for (let x = Math.ceil(x0 / xs) * xs; x <= x1 + 1e-9; x += xs) {
      ctx.textAlign = 'center'; ctx.fillText(+x.toFixed(1) + (o.xunit || ''), X(x), H - 6 * d);
    }
    for (const h of (o.hlines || [])) {
      ctx.save(); ctx.strokeStyle = h.color; ctx.setLineDash(h.dash ? [5 * d, 4 * d] : []); ctx.beginPath(); ctx.moveTo(L, Y(h.y)); ctx.lineTo(L + pw, Y(h.y)); ctx.stroke();
      if (h.label) { ctx.fillStyle = h.color; ctx.textAlign = 'left'; ctx.fillText(h.label, L + 4 * d, Y(h.y) - 3 * d); }
      ctx.restore();
    }
    ctx.save(); ctx.beginPath(); ctx.rect(L, T, pw, ph); ctx.clip();
    for (const s of o.series) {
      const data = s.data; if (!data || data.length < 2) continue;
      ctx.strokeStyle = s.color; ctx.lineWidth = (s.width || 1.6) * d; ctx.setLineDash(s.dash ? [5 * d, 4 * d] : []);
      ctx.beginPath();
      // 픽셀당 1점으로 솎아내기 (구간 최소/최대 유지)
      const step = Math.max(1, Math.floor(data.length / (pw / 1.0)));
      let first = true;
      for (let i = 0; i < data.length; i += step) {
        let lo = data[i], hi = data[i];
        for (let j = i + 1; j < Math.min(data.length, i + step); j++) { if (data[j][1] == null) continue; if (lo[1] == null || data[j][1] < lo[1]) lo = data[j]; if (hi[1] == null || data[j][1] > hi[1]) hi = data[j]; }
        for (const p of (step > 1 ? [lo, hi] : [data[i]])) {
          if (p[1] == null || Number.isNaN(p[1])) { first = true; continue; }
          const px = X(p[0]), py = Y(p[1]);
          if (first) { ctx.moveTo(px, py); first = false; } else ctx.lineTo(px, py);
        }
      }
      ctx.stroke();
    }
    ctx.restore();
    ctx.strokeStyle = '#c9d1dd'; ctx.setLineDash([]); ctx.strokeRect(L, T, pw, ph);
  }
  root.Charts = { draw, fit };
})(window);
