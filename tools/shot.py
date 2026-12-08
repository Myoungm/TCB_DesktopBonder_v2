"""헤드리스 Edge로 트윈 페이지를 열어 콘솔 오류 확인 + 스크린샷.
사용: python tools/shot.py <출력png> [쿼리] [대기초] [js 실행문...]
"""
import sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
out = sys.argv[1]; query = sys.argv[2] if len(sys.argv) > 2 else ''
wait = float(sys.argv[3]) if len(sys.argv) > 3 else 4
scripts = sys.argv[4:]
url = (root / 'app' / 'index.html').as_uri() + (('?' + query) if query else '')
with sync_playwright() as p:
    b = p.chromium.launch(channel='msedge', headless=True, args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
    pg = b.new_page(viewport={'width': 1680, 'height': 1000}, device_scale_factor=1)
    errs = []
    pg.on('console', lambda m: errs.append(f'{m.type}: {m.text}') if m.type in ('error', 'warning') else None)
    pg.on('pageerror', lambda e: errs.append(f'pageerror: {e}'))
    pg.goto(url); time.sleep(1.5)
    for s in scripts:
        if s.startswith('sleep:'):
            time.sleep(float(s[6:])); continue
        r = pg.evaluate(s)
        if r is not None: print('eval ->', str(r)[:500])
    time.sleep(wait)
    pg.screenshot(path=out, full_page=True)
    for e in errs: print(e)
    b.close()
print('saved', out)
