"""전장·제어 구성도와 I/O 목록 (설계 제안, 형번 미선정 — '예:'는 등급 예시).

사용: python tcb_electrical.py [출력폴더] → fig_electrical.png, io_list.csv
핵심 원칙: ① 1 kHz 하중·온도 루프는 MCU에서 실행, PC는 100 Hz 기록·GUI만 담당
          ② 비상정지·도어·냉각수·과온은 소프트웨어와 독립된 하드와이어 안전 체인으로 히터·모터 전원을 차단
"""
import sys, csv
from pathlib import Path
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / 'TCB_design'

IO = [  # (신호, 장치(예시 등급), 종류, 연결, 주기·사양, 비고)
    ('Z축 STEP/DIR/EN', 'NEMA17 + 스테핑 드라이버(예: 1/16 μstep, 1.5 A)', 'DO ×3', 'MCU 타이머 출력', '최대 32 kHz 펄스(20 mm/s)', '0.625 μm/μstep'),
    ('X축 STEP/DIR/EN', 'NEMA17 + 스테핑 드라이버', 'DO ×3', 'MCU 타이머 출력', '최대 26 kHz 펄스', '리드 5 mm 가정'),
    ('UVW U·V·W STEP/DIR', 'UVW 스테이지 구동부 ×3', 'DO ×6', 'MCU 또는 스테이지 컨트롤러', '0.1 μm/pulse 가정', '정렬 보정'),
    ('원점·리밋 Z/X', '포토 센서 ×4', 'DI ×4', 'MCU 인터럽트', '—', '하한 리밋은 안전 체인에도 연결'),
    ('로드셀', '버튼형 100 N + 24 bit 브리지 ADC(예: ADS1220급)', 'SPI', 'MCU', '1 kHz 샘플', '0.0015 N/LSB(16 bit 유효)'),
    ('히터 온도', 'K형 열전대(툴 근처) + 변환 IC(예: MAX31856급)', 'SPI', 'MCU', '≥100 Hz', '냉접점 보상'),
    ('자켓·로드셀 온도', 'Pt100/서미스터 ×2', 'AI ×2', 'MCU ADC', '10 Hz', '로드셀 50°C 경고'),
    ('척 온도', '열전대 또는 Pt100', 'SPI/AI', 'MCU', '10 Hz', '기판 예열 150°C'),
    ('히터 출력', 'AlN 세라믹 히터 48 VDC 200 W + MOSFET/DC-SSR', 'PWM', 'MCU → 안전 릴레이 뒤 전원', '1 kHz PWM', '0~200 W'),
    ('척 히터 출력', '필름 히터 24 VDC + SSR', 'PWM', 'MCU', '10 Hz', '—'),
    ('냉각수 유량', '유량 스위치(≥0.8 L/min)', 'DI + 안전 체인', 'MCU + 안전 릴레이', '—', '미확인 시 히터 전원 차단'),
    ('진공 흡착', '솔레노이드 밸브 + 진공 압력 센서', 'DO + AI', 'MCU', '100 Hz', '흡착 확인 후 이송'),
    ('동축 조명', 'LED 드라이버', 'PWM', 'MCU', '—', '밝기 조절'),
    ('카메라', '5 MP 머신비전(USB3)', 'USB3', 'PC', '10~30 fps', '비전 처리는 PC'),
    ('도어 인터록', '안전 도어 스위치(2채널)', '안전 입력', '안전 릴레이', '—', '열림 시 모터·히터 전원 차단'),
    ('비상정지', '2접점 버섯형 버튼(수동 복귀)', '안전 입력', '안전 릴레이', '—', 'Stop 범주 0'),
    ('과온 차단', '바이메탈 서모스탯(자켓 60°C)', '직렬 접점', '히터 전원 라인', '—', '소프트웨어와 독립'),
    ('상태등', '적·황·녹 타워 램프', 'DO ×3', 'MCU', '—', '가열 중 적색'),
    ('PC 통신', 'USB 또는 Ethernet', '직렬/UDP', 'MCU ↔ PC', '100 Hz 상태 패킷', 'GUI·로그·레시피'),
]

def draw():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch
    from matplotlib import font_manager
    names = {f.name for f in font_manager.fontManager.ttflist}
    plt.rcParams['font.family'] = [n for n in ('Malgun Gothic', 'Noto Sans CJK JP', 'DejaVu Sans') if n in names]
    fig, ax = plt.subplots(figsize=(16, 7.6)); ax.set_xlim(0, 160); ax.set_ylim(14, 95); ax.axis('off')
    def box(x, y, w, h, title, lines, fc, ec):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle='round,pad=0.4,rounding_size=1.2', fc=fc, ec=ec, lw=1.4))
        ax.text(x + w / 2, y + h - 2.2, title, ha='center', va='top', fontsize=11, weight='bold', color='#14213d')
        for i, l in enumerate(lines):
            ax.text(x + 1.2, y + h - 6.2 - i * 2.9, l, ha='left', va='top', fontsize=8.6, color='#1d2433')
    def arrow(x0, y0, x1, y1, t='', c='#2a62a8', ls='-', lw=1.6):
        ax.annotate('', xy=(x1, y1), xytext=(x0, y0), arrowprops=dict(arrowstyle='-|>', color=c, lw=lw, ls=ls, mutation_scale=12))
        if t:
            ax.text((x0 + x1) / 2, (y0 + y1) / 2 + 1.0, t, ha='center', fontsize=8, color=c, bbox=dict(fc='white', ec='none', pad=0.3))
    BL, OR, RD = '#e7f1fb', '#f9ece7', '#fbebeb'
    box(2, 68, 34, 24, 'PC (Windows, Python GUI)', ['· 레시피 입력·공정 시작', '· 비전: NCC·아핀 → 보정량', '· 100 Hz 상태 수신·그래프', '· CSV 로그·판정', '※ 실시간 제어 아님'], '#f0efec', '#5b6472')
    box(52, 64, 44, 28, 'MCU 실시간 제어기 (예: STM32급)', ['· 1 kHz: 하중 PI → Z 속도 → STEP 펄스', '· 1 kHz: 히터 온도 PI → PWM', '· 상태기계: PICKUP→…→RELEASE', '· 접촉 감지 0.3 N → 하중 제어 전환', '· 소프트 한계: 420°C, 55 N, 시간 초과', '· 펄스 카운트·원점·리밋', '· 100 Hz 상태 패킷 → PC'], BL, '#2a62a8')
    box(112, 74, 46, 18, '센서', ['· 로드셀 100 N → 24 bit ADC (SPI, 1 kHz)', '· K형 열전대 → 변환 IC (SPI)', '· Pt100: 자켓·로드셀·척', '· 진공 압력, 원점·리밋'], BL, '#2a62a8')
    box(112, 48, 46, 21, '구동기', ['· Z/X 스테핑 드라이버 (1/16 μstep)', '· UVW 구동부 ×3', '· AlN 히터 48 V 200 W ← MOSFET PWM', '· 척 필름 히터 ← SSR', '· 진공 밸브, 동축 LED'], OR, '#c4561a')
    box(2, 40, 40, 21, '전원', ['· 48 VDC 300 W: 히터', '· 24 VDC 150 W: 모터·밸브·척', '· 5/3.3 V: MCU·센서', '· 모터·히터 전원은 안전 릴레이 접점', '  뒤에서 공급'], '#f9eeda', '#b58a1a')
    box(52, 17, 106, 22, '하드와이어 안전 체인 (소프트웨어와 독립)', ['· 비상정지(2채널) · 도어 인터록(2채널) → 안전 릴레이 → 모터 드라이버·히터 전원 차단 (Stop 범주 0)',
        '· 냉각수 유량 스위치 + 바이메탈 서모스탯(자켓 60°C) → 히터 전원 라인에 직렬',
        '· Z 하한 리밋 스위치 → 모터 드라이버 Enable 차단',
        '· 리셋은 수동 복귀 버튼으로만 가능, 안전 릴레이 상태는 MCU가 읽어 GUI에 표시',
        '※ GUI의 "비상정지(모의)"는 이 체인을 대신하지 않음'], RD, '#b42318')
    arrow(36, 84, 52, 84, 'USB/Ethernet 레시피·명령'); arrow(52, 76, 36, 76, '100 Hz 상태')
    arrow(112, 83, 96, 83, 'SPI·ADC'); arrow(96, 67, 112, 62, 'STEP·PWM', '#c4561a')
    arrow(42, 46, 112, 50, '전원 (안전 릴레이 경유)', '#b58a1a')
    arrow(135, 39, 135, 48, '전원 차단', '#b42318', '--')
    arrow(60, 39, 60, 64, '안전 상태 입력', '#b42318', '--')
    ax.text(2, 96, '전장·제어 구성도 (설계 제안, 형번 미선정 — "예:"는 등급 예시)', fontsize=13, weight='bold', va='top', color='#14213d')
    ax.text(2, 34, '카메라(USB3) → PC', fontsize=9, color='#5b6472')
    fig.tight_layout(); fig.savefig(OUT / 'fig_electrical.png', dpi=130); plt.close(fig)

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / 'io_list.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f); w.writerow(['신호', '장치(예시 등급)', '종류', '연결', '주기·사양', '비고']); w.writerows(IO)
    draw(); print('ok', len(IO))

if __name__ == '__main__':
    main()
