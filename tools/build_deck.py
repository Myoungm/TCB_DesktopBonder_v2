"""중간 과제 발표 자료 생성 (슬라이드 영어, 발표 원고 한국어 노트)
입력: analysis/calc_results.json, simulator/results_v2/scenario_summary.csv, deck/figs, deck/shots
출력: deck/TCB_DesktopBonder_v2_발표.pptx
원칙: 슬라이드 하나에 주장 하나. 제목은 주장 문장, 본문은 그 근거 하나. 장식 칩·요약 띠·카드 격자 없음.
기말 과제 발표(TCB_DigitalTwin_v3/tools/build_ppt.py)와 같은 형식."""
import csv, json, os
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.oxml.ns import qn
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
C = json.load(open(os.path.join(ROOT, "analysis", "calc_results.json"), encoding="utf-8"))
FIG = lambda n: os.path.join(ROOT, "deck", "figs", n)
SHOT = lambda n: os.path.join(ROOT, "deck", "shots", n)
OUT = os.path.join(ROOT, "deck", "TCB_DesktopBonder_v2_발표.pptx")
VIDEO = os.path.join(ROOT, "simulator", "TCB_작동방식.mp4")
TWIN = "myoungm.github.io/TCB_DigitalTwin_v3"
REPO = "github.com/Myoungm/TCB_DesktopBonder_v2"
WEB = "myoungm.github.io/TCB_DesktopBonder_v2"

INK, MUTE, LINE = RGBColor(0x1D, 0x24, 0x2C), RGBColor(0x6B, 0x75, 0x80), RGBColor(0xD5, 0xDA, 0xE0)
BAD, GOOD, WHITE, DARK = RGBColor(0xE8, 0x64, 0x2C), RGBColor(0x1F, 0x6F, 0xD1), RGBColor(255, 255, 255), RGBColor(0x14, 0x19, 0x20)
SOFT, PAPER = RGBColor(0xEE, 0xF0, 0xF2), RGBColor(0xFA, 0xFA, 0xF8)
LAT, LAT_B, EA = "Segoe UI", "Segoe UI Semibold", "맑은 고딕"

prs = Presentation(); prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]


def text(s, x, y, w, h, content, size=18, color=INK, font=LAT, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, spacing=1.1, after=8):
    """content: str 또는 [str | (str, {size,color,font,after})]. '**굵게**' 지원(Semibold)."""
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)); tf = tb.text_frame
    tf.word_wrap = True; tf.vertical_anchor = anchor
    for m in ("margin_left", "margin_right", "margin_top", "margin_bottom"): setattr(tf, m, 0)
    for i, para in enumerate(content if isinstance(content, list) else [content]):
        t, o = para if isinstance(para, tuple) else (para, {})
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align; p.line_spacing = spacing; p.space_after = Pt(o.get("after", after))
        for k, part in enumerate(t.split("**")):
            if not part: continue
            r = p.add_run(); r.text = part; f = r.font
            f.name = LAT_B if k % 2 == 1 else o.get("font", font); f.size = Pt(o.get("size", size)); f.color.rgb = o.get("color", color)
            rPr = r._r.get_or_add_rPr(); rPr.append(rPr.makeelement(qn("a:ea"), {"typeface": EA}))
    return tb


def rect(s, x, y, w, h, fill, line=None, shape=MSO_SHAPE.RECTANGLE):
    sh = s.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    sh.fill.solid(); sh.fill.fore_color.rgb = fill
    if line: sh.line.color.rgb = line; sh.line.width = Pt(0.75)
    else: sh.line.fill.background()
    sp = sh._element.spPr; sp.append(sp.makeelement(qn("a:effectLst"), {}))
    return sh


def label(sh, t, size=11, color=INK, font=LAT):
    tf = sh.text_frame; tf.word_wrap = True
    for m in ("margin_left", "margin_right", "margin_top", "margin_bottom"): setattr(tf, m, Inches(0.05))
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    for i, line in enumerate(t.split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph(); p.alignment = PP_ALIGN.CENTER
        r = p.add_run(); r.text = line; r.font.size = Pt(size if i == 0 else size - 2)
        r.font.color.rgb = color; r.font.name = font if i == 0 else LAT


def arrow(s, x1, y1, x2, y2, color=MUTE):
    c = s.shapes.add_connector(1, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = color; c.line.width = Pt(1.25)
    ln = c.line._get_or_add_ln(); ln.append(ln.makeelement(qn("a:tailEnd"), {"type": "triangle"}))


def pic(s, path, x, y, maxw, maxh, center=True):
    im = Image.open(path); ar = im.height / im.width
    w = maxw; h = w * ar
    if h > maxh: h = maxh; w = h / ar
    if center: x += (maxw - w) / 2
    s.shapes.add_picture(path, Inches(x), Inches(y), Inches(w), Inches(h))
    return x, y, w, h


def table(s, x, y, w, rows, widths, size=12.5, rowh=0.42, bold_first_col=False, color_col=None):
    """세 줄 표: 머리글 위·아래 선과 마지막 선만. color_col: (열 번호, {값: 색})."""
    rect(s, x, y, w, 0.018, INK)
    cx = x
    for j, (hd, cw) in enumerate(zip(rows[0], widths)):
        text(s, cx + 0.05, y + 0.1, cw - 0.12, rowh, hd, size - 0.5, MUTE, LAT_B, after=0); cx += cw
    yy = y + rowh + 0.04; rect(s, x, yy - 0.02, w, 0.012, LINE)
    for r in rows[1:]:
        cx = x
        for j, (v, cw) in enumerate(zip(r, widths)):
            col = INK
            if color_col and j == color_col[0]: col = color_col[1].get(v, INK)
            text(s, cx + 0.05, yy + 0.07, cw - 0.12, rowh, v, size, col, LAT_B if (bold_first_col and j == 0) else LAT, after=0, spacing=1.0)
            cx += cw
        yy += rowh
    rect(s, x, yy + 0.02, w, 0.018, INK)
    return yy


def new(dark=False):
    s = prs.slides.add_slide(BLANK)
    f = s.background.fill; f.solid(); f.fore_color.rgb = DARK if dark else PAPER
    return s


def head(s, claim, section=None):
    if section: text(s, 0.7, 0.42, 6, 0.3, section.upper(), 11, MUTE, after=0)
    text(s, 0.7, 0.72, 11.9, 1.2, claim, 30, INK, LAT_B, spacing=1.0, after=0)


NUMS = {}
def num(s):
    NUMS[s.slide_id] = text(s, 11.9, 7.0, 0.8, 0.3, "", 10, MUTE, align=PP_ALIGN.RIGHT, after=0)


def src(s, t, x=0.7, y=6.95):
    text(s, x, y, 10.8, 0.3, t, 10.5, MUTE, after=0)


def notes(s, t): s.notes_slide.notes_text_frame.text = t


Z, TH, EX, AL, FR = C["z_drive"], C["thermal"], C["expansion"], C["align_revB"], C["frame"]
PR = C["pressure"]; p50 = [r for r in PR["rows"] if r["F_N"] == 50][0]
steady = {r["flow_lpm"] if r["macor_mm"] == 12 else -r["macor_mm"]: r for r in TH["steady"]}
lc_design, lc_dry = steady[1.0]["T_loadcell"], steady[0.0]["T_loadcell"]
dT_if, lag = TH["contact"]["heater_minus_interface_hold_K"], TH["contact"]["lag_at_melt_s"]
dF0, dF1 = Z["dF_per_ustep_no_flex_N"], Z["dF_per_ustep_with_flex_N"] * 1000
exp0, exp1 = EX["dF_position_hold_no_flex_N"], EX["dF_position_hold_with_flex_N"]
latA, latB = abs(AL["lateral_revA_um"]), abs(AL["lateral_revB_um"])
arm, slider = [abs(v) for _, v in AL["lateral_contrib"]]
r1, r2, r3 = AL["rss_1sigma_um"], AL["rss_2sigma_um"], AL["rss_3sigma_um"]
FEA3 = json.load(open(os.path.join(ROOT, "analysis", "fea3d_results.json"), encoding="utf-8"))["frame"]
with open(os.path.join(ROOT, "simulator", "results_v2", "scenario_summary.csv"), encoding="utf-8-sig") as f:
    SC = {r["시나리오"].split()[0]: r for r in csv.DictReader(f)}

# 1 ------------------------------------------------------------------ title
s = new(True)
pic(s, SHOT("exterior.png"), 7.1, 1.1, 5.6, 5.3)
text(s, 0.8, 0.9, 5.8, 0.4, "Advanced Packaging · Mid-term project (PBL)", 14, RGBColor(0x9A, 0xA3, 0xAD))
text(s, 0.8, 1.6, 5.9, 3.0, "A desktop TCB bonder you can see inside", 40, WHITE, LAT_B, spacing=1.0)
text(s, 0.8, 3.75, 5.6, 1.2, "Design, calculations and a virtual machine for teaching thermocompression bonding", 17, RGBColor(0xC9, 0xD1, 0xDA), spacing=1.15)
text(s, 0.8, 6.45, 5.8, 0.4, "정명진 · 20251325", 14, WHITE)
notes(s, "안녕하세요, 정명진입니다. 중간 과제로 교육용 탁상형 열압착 본더, TCB를 설계하고 가상 장비로 돌려 봤습니다. "
         "슬라이드는 영어로 만들었고 설명은 한국어로 드리겠습니다. 실물은 만들지 않았기 때문에, 오늘 나오는 숫자는 모두 계산값이거나 가상 장비의 모의 결과라는 점을 먼저 말씀드립니다.")

# 2 ------------------------------------------------------------------ why
s = new()
head(s, "Production TC bonders are sealed boxes, so students never see a bond form", "Why build this")
steps = [("Press start", "recipe: temperature,\nforce, hold, bumps"), ("Machine moves", "pick up, align,\napproach, press"),
         ("T and F change", "heater and interface\ntemperature, force"), ("Data is kept", "pass / fail with the\nreason, CSV log")]
for i, (a, b) in enumerate(steps):
    x = 0.7 + i * 3.1
    sh = rect(s, x, 2.55, 2.55, 1.5, SOFT); label(sh, f"{a}\n{b}", 18, INK, LAT_B)
    if i < 3: arrow(s, x + 2.6, 3.3, x + 3.05, 3.3)
text(s, 0.7, 4.55, 11.8, 2.0, [
    "A production bonder costs billions of won and runs fixed recipes behind a cover. You see the die go in and come out.",
    "I wanted one screen where a student changes one input, watches the machine respond, and sees which defect it causes."], 17, INK, spacing=1.15, after=10)
num(s)
notes(s, "양산용 TC 본더는 수십억 원짜리 장비이고, 정해진 레시피로만 돌고, 안이 보이지 않습니다. 칩이 들어가고 나오는 것만 볼 수 있습니다. "
         "그래서 목표를 이 네 단계로 잡았습니다. 버튼을 누르면 장비가 움직이고, 온도와 하중이 바뀌고, 결과가 데이터로 남습니다. "
         "학생이 조건을 하나 바꾸고, 장비가 어떻게 반응하는지 보고, 그게 어떤 불량으로 이어지는지까지 한 화면에서 보는 게 목표였습니다.")

# 3 ------------------------------------------------------------------ KPI
s = new()
head(s, "Every course target has a design answer and a way I checked it", "Targets")
rows = [["Target", "Design answer", "How it was checked"],
        ["Footprint ≤ 600 × 600 mm", "560 × 592 mm, including the E-stop box", "CAD bounding box"],
        ["Heater up to 400 °C", f"AlN pulse heater 0–200 W; load cell held at {lc_design:.0f} °C", "1D thermal model"],
        ["Force 1–50 N", f"Torque safety factor {Z['safety_factor']:.1f}; {dF1:.1f} mN per microstep", "Hand calculation"],
        ["Placement ±1 μm", f"rev B budget {r1:.2f} / {r2:.2f} / {r3:.2f} μm at 1σ / 2σ / 3σ", "Assumed part grades + calculation"],
        ["Feedback 10 ms", "MCU loops at 1 kHz, PC logging at 100 Hz", "Design proposal"],
        ["Stiffness", f"Load loop {FR['k_loop_rigid_head_N_per_mm']:,.0f} N/mm; frame first mode {FEA3['modes_Hz'][6]:.0f} Hz", "2D frame FEM, 3D solid FEA"]]
table(s, 0.7, 2.1, 11.9, rows, [3.1, 5.4, 3.4], 14, 0.55, bold_first_col=True)
num(s)
notes(s, "과제에서 주어진 목표마다 어떻게 대응했고 무엇으로 확인했는지 정리한 표입니다. "
         "크기, 온도, 하중은 목표를 만족합니다. 정합은 95% 기준으로는 만족하지만 99.7% 기준으로는 아직 넘습니다. 뒤에서 다시 말씀드리겠습니다. "
         "오른쪽 열을 보시면, 실측은 없고 전부 계산이나 해석, 설계 제안 수준이라는 걸 같이 적어 두었습니다.")

# 4 ------------------------------------------------------------------ force vs pressure
s = new()
head(s, f"The same 50 N is {p50['bump_MPa']:.1f} MPa on the bumps and {p50['die_avg_MPa']:.1f} MPa on the die", "Force is not pressure")
text(s, 0.7, 2.25, 5.6, 1.4, f"{p50['bump_MPa']:.1f} MPa", 72, BAD, LAT_B, after=0)
text(s, 0.75, 3.55, 5.6, 0.8, f"on the bumps: 400 × Ø50 μm = {PR['A_bump_mm2']:.3f} mm²", 15, MUTE)
text(s, 0.7, 4.35, 5.6, 1.4, f"{p50['die_avg_MPa']:.1f} MPa", 72, GOOD, LAT_B, after=0)
text(s, 0.75, 5.65, 5.6, 0.8, "averaged over the 10 × 10 mm die", 15, MUTE)
rect(s, 6.9, 2.35, 0.012, 3.9, LINE)
text(s, 7.3, 2.3, 5.3, 4.0, [
    "TC-NCF bonding presses each die at 250–300 °C. Only the bump tops carry the load, so the die-average number hides a 100-fold difference.",
    "**So I specify the machine in force and run the process in pressure.** Scenario limits are written in bump pressure, not newtons."], 17, INK, spacing=1.15, after=16)
src(s, "Calculated. Bump count and size are the default recipe (400 bumps, Ø50 μm Cu pillar + SnAg cap).")
num(s)
notes(s, "TCB는 칩을 잡고 정렬한 다음 열과 압력을 동시에 줘서 범프를 녹여 붙이는 공정입니다. "
         "여기서 짚고 싶은 건 하중과 압력이 다르다는 점입니다. 같은 50 뉴턴이라도 실제로 닿는 범프 면적으로 나누면 63.7 메가파스칼, 다이 전체로 나누면 0.5 메가파스칼입니다. 100배가 넘게 차이 납니다. "
         "그래서 장비 사양은 하중으로 정하고, 공정 조건과 판정 기준은 범프 압력으로 관리했습니다.")

# 5 ------------------------------------------------------------------ machine
s = new()
head(s, "A rear-column C-frame leaves the front and both sides open", "The machine")
pic(s, SHOT("interior.png"), 0.6, 1.85, 6.6, 4.9, center=False)
items = [("Z axis", "ball screw, LM guide, stepper (MISUMI)"), ("X carriage", "die pickup, 120 mm stroke"),
         ("Head", "SiC tool · AlN heater · MACOR · water jacket · load cell · flexure"), ("Optics", "dual-view prism, 5 MP camera"),
         ("Stage", "UVW alignment, vacuum chuck with preheat"), ("Safety", "PC cover, door interlock, E-stop")]
text(s, 7.6, 2.0, 5.1, 4.6, [(f"**{a}**   {b}", {"after": 11}) for a, b in items], 15, INK, spacing=1.1)
src(s, "97 parts modelled. 44 of them (17 MISUMI part numbers) are vendor STEP files used without modification; the rest are my own parts or grade-level approximations.")
num(s)
notes(s, "장비는 뒤쪽 기둥에 헤드를 매단 C자 구조입니다. 앞과 옆이 열려 있어서 학생이 공정을 직접 볼 수 있습니다. "
         "헤드는 위에서부터 로드셀, 수랭 자켓, 단열용 MACOR, 히터, 툴 순서로 쌓았고, 로드셀 아래에 플렉셔가 들어갑니다. 이 플렉셔가 첫 번째 설계 판단입니다. "
         "부품은 97개를 모델링했고, 그중 44개는 미스미 정품 17개 형번의 STEP 파일을 수정 없이 썼습니다.")

# 6 ------------------------------------------------------------------ poses
s = new()
head(s, "All four process poses clear each other, with zero interferences", "The machine")
for i, (p, cap) in enumerate([("pickup", "PICKUP  carriage +120 mm"), ("align", "ALIGN  prism in, tool at 131 mm"),
                              ("bond", "BOND  prism out, tool down"), ("home", "HOME  safe height")]):
    x = 0.7 + i * 3.0
    _, _, _, ph_ = pic(s, SHOT(f"pose_{p}.png"), x, 2.6, 2.8, 3.6)
    text(s, x, 2.6 + ph_ + 0.2, 2.8, 0.6, cap, 14, INK, align=PP_ALIGN.CENTER)
src(s, "Interference checked part by part in each pose. Only designed contacts (feet, fasteners) overlap.")
num(s)
notes(s, "픽업, 정렬, 본딩, 원점 네 자세에서 부품끼리 부딪히지 않는지 하나씩 확인했고, 의도한 접촉 말고는 간섭이 0건입니다.")

# 7 ------------------------------------------------------------------ flexure
s = new()
head(s, f"A 25 N/mm flexure turns {dF0:.1f} N steps into {dF1:.1f} mN steps", "Decision 1 · Force")
grid = [("One microstep (0.625 μm), no flexure", f"{dF0:.1f} N", BAD), ("One microstep, with flexure", f"{dF1:.1f} mN", GOOD),
        (f"{EX['dz_head_um']:.0f} μm thermal growth, no flexure", f"{exp0:.0f} N", BAD),
        (f"{EX['dz_head_um']:.0f} μm thermal growth, with flexure", f"{exp1:.2f} N", GOOD)]
for i, (cap, v, col) in enumerate(grid):
    x = 0.7 + (i % 2) * 4.6; y = 2.15 + (i // 2) * 2.05
    text(s, x, y, 4.3, 0.4, cap, 14, MUTE, after=0)
    text(s, x, y + 0.42, 4.3, 1.2, v, 54, col, LAT_B, after=0)
rect(s, 9.75, 2.25, 0.012, 3.8, LINE)
text(s, 10.05, 2.2, 2.7, 4.0, [
    "The force target starts at 1 N. A stiff loop makes every step larger than that.",
    f"**Cost:** {Z['travel_for_50N_with_flex_mm']:.1f} mm of travel for 50 N, and a slower force loop.",
    "**Alternative:** a voice-coil actuator."], 14, INK, spacing=1.12, after=12)
src(s, f"Calculated with the rev B load loop ({FR['k_loop_rigid_head_N_per_mm']:,.0f} N/mm). The first version of these slides used an older loop stiffness (2.7 N, 169 N).")
num(s)
notes(s, "지금부터 가장 고민했던 설계 판단 세 가지를 말씀드리겠습니다. 첫 번째는 하중을 어떻게 섬세하게 제어하느냐입니다. "
         "스텝 모터로 단단한 구조를 바로 누르면, 모터가 한 스텝만 움직여도 하중이 3.5 뉴턴씩 튑니다. 목표 하한이 1 뉴턴이라 이걸로는 제어가 안 됩니다. "
         "그래서 로드셀 아래에 25 N/mm짜리 판스프링, 플렉셔를 넣었습니다. 그러면 같은 한 스텝에 15.6 밀리뉴턴만 변합니다. "
         "덤으로, 가열하면서 헤드가 39 마이크로미터 늘어나도 하중이 218 뉴턴이 아니라 1 뉴턴 정도만 변해서 열팽창도 흡수해 줍니다. 이건 뒤에 영상에서 직접 보여 드리겠습니다. "
         "참고로 중간 발표 때는 2.7 뉴턴, 169 뉴턴이라고 했는데, 보강 전 강성으로 계산한 값이었습니다. 보강한 rev B 강성으로 다시 계산하면 오히려 차이가 더 커집니다.")

# 8 ------------------------------------------------------------------ lateral shift
s = new()
head(s, f"Under 50 N the tool slid {latA:.1f} μm sideways, and the cause was the arm, not the LM guide", "Decision 2 · Stiffness")
pic(s, FIG("lateral.png"), 0.6, 1.95, 5.6, 4.6, center=False)
text(s, 6.7, 2.05, 6.0, 4.6, [
    "I made one part rigid at a time and watched the shift.",
    f"**Arm** removed {arm:.1f} μm, **slider plate** {slider:.1f} μm. The LM guide I suspected first was a minor term.",
    f"rev B thickens only those two: arm 15 → 30 mm, slider 15 → 20 mm, +{AL['added_mass_kg']:.2f} kg. Loop stiffness {AL['k_loop_revA']:,.0f} → {FR['k_loop_rigid_head_N_per_mm']:,.0f} N/mm.",
    f"The frame itself is not the problem: 3D solid FEA gives {round(FEA3['k_frame_N_per_mm'], -2):,.0f} N/mm, {FEA3['k_frame_N_per_mm'] / FR['k_loop_rigid_head_N_per_mm']:.0f}× the loop."],
    15.5, INK, spacing=1.12, after=12)
src(s, "Calculated. 2D frame FEM with bolted joints and LM guides as springs; 3D frame FEA, linear elastic, fully bonded.")
num(s)
notes(s, "두 번째는 누를 때 툴이 옆으로 밀리는 문제입니다. 처음 설계에서는 50 뉴턴을 누르면 툴과 기판이 5.9 마이크로미터 어긋났습니다. 정합 목표가 ±1 마이크로미터니까 훨씬 큽니다. "
         "원인을 찾으려고 부품을 하나씩 단단하게 바꿔 봤더니, 예상했던 LM 가이드가 아니라 헤드를 잡는 암과 슬라이더 판이 휘는 게 주원인이었습니다. "
         "이 두 부품만 두껍게 한 rev B에서 1.36 마이크로미터까지 줄였습니다. 프레임 자체는 3D 해석으로 따로 봤는데, 하중 루프보다 7배 넘게 단단해서 문제가 아니었습니다.")

# 9 ------------------------------------------------------------------ cooling
s = new()
head(s, f"Without cooling water the load cell reaches {lc_dry:.0f} °C, so water flow is interlocked", "Decision 3 · Heat")
pic(s, FIG("loadcell.png"), 0.6, 1.95, 6.6, 4.6, center=False)
text(s, 7.7, 2.1, 5.0, 4.4, [
    "The load cell sits about 30 mm above a 400 °C heater. Its temperature compensation is good to about 50 °C (assumed).",
    f"12 mm of MACOR plus a water jacket at 1 L/min keeps it at {lc_design:.0f} °C. At 0.5 L/min the flow turns laminar and the margin is small.",
    "**A flow switch is wired into the heater power line.** No flow, no heat."], 15.5, INK, spacing=1.12, after=12)
src(s, "Calculated. 1D thermal chain, steady state at 400 °C; contact conductances and properties assumed.")
num(s)
notes(s, "세 번째는 열입니다. 히터를 400도까지 올리는데, 바로 위에 하중을 재는 로드셀이 있습니다. "
         "냉각수가 없으면 로드셀이 98도까지 올라가서 측정값을 믿을 수 없습니다. MACOR 단열재 12 밀리미터와 분당 1리터 수랭이면 28도로 유지됩니다. "
         "그래서 수랭은 필수로 두고, 유량 스위치를 히터 전원선에 직렬로 넣었습니다. 물이 안 돌면 히터가 아예 켜지지 않습니다.")

# 10 ----------------------------------------------------------------- heater vs interface
s = new()
head(s, f"The joint runs about {dT_if:.0f} K below the heater and melts {lag:.1f} s later", "Decision 3 · Heat")
pic(s, FIG("heater_iface.png"), 0.6, 1.95, 7.0, 4.6, center=False)
text(s, 8.1, 2.1, 4.6, 4.4, [
    "The controller regulates the heater. The solder only knows the interface.",
    f"Without cooling water the load cell above the heater reaches {lc_dry:.0f} °C, so water flow is interlocked to the heater.",
    "**So the virtual machine plots both, and the pass/fail rule uses the interface.**"], 15.5, INK, spacing=1.12, after=12)
src(s, "Calculated. Transient 1D model with the die and bumps in contact, 400 °C recipe, chuck preheated to 150 °C.")
num(s)
notes(s, "열에서 하나 더 있습니다. 왼쪽 그래프처럼, 실제로 범프가 닿는 계면은 히터보다 약 50도 낮고, 녹는 시점도 3.8초 늦습니다. "
         "제어기는 히터 온도를 맞추지만, 솔더가 느끼는 건 계면 온도입니다. 화면에 히터 온도만 보여 주면 학생은 그게 접합부 온도라고 생각하게 됩니다. "
         "그래서 가상 장비에서는 두 온도를 따로 보여 주고, 판정은 계면 온도로 합니다.")

# 11 ----------------------------------------------------------------- alignment budget
s = new()
head(s, f"rev B meets ±1 μm at 2σ ({r2:.2f} μm) but not yet at 3σ ({r3:.2f} μm)", "Placement")
pic(s, FIG("align.png"), 0.6, 1.95, 6.6, 4.6, center=False)
text(s, 7.6, 2.1, 5.1, 4.4, [
    "Eight error sources added as root-sum-square: fiducial detection, calibration, optical axis drift, UVW repeatability, guide straightness, frame shift, thermal drift, vibration.",
    "rev B changes: thinner prism probe and shorter descent (38.5 → 18.5 mm), encoder-closed UVW stage, the stiffer arm and slider.",
    "**The 3σ number depends on grades I assumed. It needs measurement.**"], 15, INK, spacing=1.12, after=12)
src(s, "Budget built from assumed component grades and the calculated frame shift (10 % residual after correction).")
num(s)
notes(s, "이렇게 보강한 결과를 정합 오차로 합쳐 봤습니다. 피듀셜 검출부터 진동까지 여덟 개 오차를 제곱합으로 더했습니다. "
         "rev B에서 95% 기준 0.91 마이크로미터로 ±1 목표를 만족합니다. 다만 99.7% 기준으로는 1.36이라 아직 넘습니다. "
         "그리고 이 값은 제가 가정한 부품 등급에 기대고 있어서, 실측으로 확인해야 하는 부분입니다. 이 1.36이라는 숫자는 마지막에 한 번 더 나옵니다.")

# 12 ----------------------------------------------------------------- control
s = new()
head(s, "The head moves by position until contact, then switches to force control", "Control")
ph = [("APPROACH", "position", "4 mm/s"), ("SEARCH", "position", "0.5 mm/s,\ncontact at 0.3 N"), ("LOAD", "force", "PI → Z speed"),
      ("HEAT", "force + temp.", "15 K/s ramp"), ("HOLD", "force + temp.", "force down\nbefore melt"), ("COOL", "force", "heater off"), ("RELEASE", "position", "vacuum off, lift")]
for i, (a, m, d) in enumerate(ph):
    x = 0.7 + i * 1.72
    force = "force" in m
    sh = rect(s, x, 2.3, 1.58, 1.0, GOOD if force else SOFT); label(sh, f"{a}\n{m}", 14, WHITE if force else INK, LAT_B)
    text(s, x, 3.42, 1.58, 0.9, d, 13, MUTE, align=PP_ALIGN.CENTER, spacing=1.05)
text(s, 0.7, 4.65, 5.6, 2.0, [("**Force loop**", {"after": 4}),
     "Load-cell error → PI → Z speed → step pulses. Speed limited to ±2 mm/s, one pulse is 0.625 μm."], 15, INK, spacing=1.12)
text(s, 6.9, 4.65, 5.7, 2.0, [("**Temperature loop**", {"after": 4}),
     "Heater PI, 0–200 W with anti-windup. Soft limits: 420 °C, 55 N, step time-outs."], 15, INK, spacing=1.12)
src(s, "Proposed: both loops on an MCU at 1 kHz. The PC handles vision, the screen and logging at 100 Hz; Python timing is not real-time.")
num(s)
notes(s, "제어는 위치로 빠르게 내려오다가, 천천히 탐색하면서 로드셀이 0.3 뉴턴을 감지하는 순간 하중 제어로 넘어갑니다. 파란 칸이 하중 제어 구간입니다. "
         "솔더가 녹기 직전에 하중을 줄여서 범프가 너무 눌리지 않게 했습니다. 이 흐름은 뒤에 영상에서 다시 보입니다. "
         "실제 장비라면 두 제어 루프는 MCU에서 1 킬로헤르츠로 돌리고, PC는 비전과 화면, 기록만 맡는 구조로 제안했습니다.")

# 13 ----------------------------------------------------------------- safety
s = new()
head(s, "E-stop, door, water flow and over-temperature cut power without the software", "Safety")
ins = ["E-stop, 2 channels", "Door interlock, 2 channels", "Water flow switch", "Jacket thermostat 60 °C"]
for i, t in enumerate(ins):
    sh = rect(s, 0.7, 2.15 + i * 0.95, 3.3, 0.72, SOFT); label(sh, t, 15, INK, LAT_B)
    arrow(s, 4.05, 2.51 + i * 0.95, 5.0, 3.85)
sh = rect(s, 5.05, 3.35, 2.6, 1.0, INK); label(sh, "Safety relay\nStop category 0", 16, WHITE, LAT_B)
arrow(s, 7.7, 3.7, 8.7, 2.95); arrow(s, 7.7, 4.0, 8.7, 4.75)
sh = rect(s, 8.75, 2.5, 3.9, 0.9, SOFT); label(sh, "Motor driver power", 15, INK, LAT_B)
sh = rect(s, 8.75, 4.3, 3.9, 0.9, SOFT); label(sh, "Heater power", 15, INK, LAT_B)
text(s, 0.7, 6.0, 11.9, 0.9, "The MCU only reads the relay state and shows it. Reset needs the manual button. The software E-stop on screen does not replace this chain.", 15, INK, spacing=1.12)
src(s, "Design proposal at block-diagram level. Part numbers not selected; 19 I/O signals listed in analysis/io_list.csv.")
num(s)
notes(s, "가장 중요한 건, 비상정지, 도어, 냉각수, 과온 차단이 소프트웨어를 거치지 않고 안전 릴레이로 모터와 히터 전원을 직접 끊는다는 점입니다. "
         "MCU는 릴레이 상태를 읽어서 보여 주기만 하고, 복귀는 수동 버튼으로만 됩니다. 화면에 있는 비상정지 버튼은 이 체인을 대신하지 않습니다.")

# 14 ----------------------------------------------------------------- virtual machine video
s = new()
head(s, "The virtual machine puts the button, the motion and the data on one screen", "Virtual machine")
vw = 8.6; vx, vy = (13.333 - vw) / 2, 1.95; vh = vw * 900 / 1600
s.shapes.add_movie(VIDEO, Inches(vx), Inches(vy), Inches(vw), Inches(vh), poster_frame_image=SHOT("gui.png"), mime_type="video/mp4")
src(s, "Virtual machine v2, Python. 1 min 5 s: S1 normal recipe, then S6 with the flexure removed. Click to play.")
num(s)
notes(s, "이제 이 설계를 실제로 돌려 볼 수 있게 만든 가상 장비를 보여 드리겠습니다. (클릭해서 재생, 1분 5초)\n\n"
         "[0:05] 먼저 정상 조건, 300도 20 뉴턴입니다. 다이를 집어 오고, 카메라 프리즘이 들어가서 위치를 맞춥니다.\n"
         "[0:15] 천천히 내려가다가, 닿는 순간 하중 제어로 바뀝니다.\n"
         "[0:22] 오른쪽 위 그래프를 보시면, 주황색 히터보다 파란색 계면 온도가 낮고 늦게 따라갑니다. 앞에서 말씀드린 그 차이입니다.\n"
         "[0:36] 식힌 다음 올라가고, 판정은 양호입니다.\n"
         "[0:43] 이번엔 같은 조건에서 플렉셔만 뺐습니다. 하중 그래프를 봐 주세요.\n"
         "[0:54] 가열하면서 헤드가 늘어나니까 하중이 55 뉴턴까지 치솟고, 인터록이 장비를 멈춥니다.\n\n"
         "[영상이 안 나올 때] 위에서 조건을 바꾸고 시작을 누르면, 왼쪽 그림이 실제 치수대로 움직이고, 가운데에는 지금 단계의 CAD가, 오른쪽에는 비전 정렬 결과가 나옵니다. 아래 그래프에서 히터와 계면 온도가 다르게 움직입니다.")

# 15 ----------------------------------------------------------------- S1 vs S6
s = new()
s6 = SC["S6"]
head(s, f"Remove the flexure and the same recipe trips the over-force interlock at {float(s6['최대 하중[N]']):.0f} N", "Virtual machine")
pic(s, FIG("s1_s6.png"), 0.6, 2.0, 12.1, 4.5)
src(s, "Virtual-machine simulation, logs S1 and S6. Time starts at the approach; pickup and alignment are cut.")
num(s)
notes(s, "방금 영상의 두 경우를 그래프로 겹쳐 봤습니다. 파란색이 플렉셔가 있는 정상 조건이고, 주황색이 플렉셔를 뺀 경우입니다. "
         "왼쪽 하중을 보면, 플렉셔가 없으면 닿는 순간부터 하중이 튀고, 가열하면서 헤드가 늘어나니까 하중이 계속 올라가서 55 뉴턴에서 인터록이 걸립니다. "
         "오른쪽을 보면 그때 계면은 84도라서 솔더가 녹지도 않았습니다. 플렉셔가 왜 필요한지 보여 주는 장면입니다.")

# 16 ----------------------------------------------------------------- scenarios
s = new()
head(s, "Each scenario changes one input, so the cause is visible", "Virtual machine")
lab = {"S1": "Baseline 300 °C · 20 N", "S2": "Heater 250 °C", "S3": "400 °C · 50 N", "S4": "330 °C · 50 → 10 N before melt", "S5": "Position hold, flexure in",
       "S6": "Position hold, no flexure", "S7": "Force control, no flexure", "S8": "No cooling water", "S9": "100 bumps · Ø80 μm · 5 N"}
why = {"S1": "reference", "S2": f"interface {SC['S2']['계면 최고[°C]']} °C, below 241 °C → non-wet", "S3": "too hot, 63.7 MPa while molten → collapse",
       "S4": "force cut before melt keeps 12.8 MPa", "S5": "flexure absorbs thermal growth", "S6": "thermal growth → 55 N, interlock",
       "S7": "stiff loop, force never settles", "S8": "interlock stops before heating", "S9": "fewer, larger bumps bond at 5 N"}
res = {"양호(모의)": "Pass", "불량 위험(모의)": "Defect risk", "중단": "FAULT"}
rows = [["Scenario", "Result", "Interface max", "Pressure in melt", "What it shows"]]
for k in lab:
    r = SC[k]; pm = r["용융 중 최대 압력[MPa]"]
    rows.append([f"{k}  {lab[k]}", res[r["판정(모의)"]], f"{r['계면 최고[°C]']} °C", "—" if float(pm) == 0 else f"{float(pm):.1f} MPa", why[k]])
table(s, 0.7, 1.95, 11.9, rows, [3.6, 1.45, 1.55, 1.75, 3.55], 12.5, 0.44, color_col=(1, {"FAULT": BAD, "Defect risk": BAD, "Pass": GOOD}))
src(s, "Virtual-machine simulation. Pass rule (teaching rule, not a qualification spec): interface ≥ 241 °C, TAL ≥ 2 s, ≤ 320 °C, ≤ 30 MPa while molten.")
num(s)
notes(s, "영상의 두 경우 말고도, 조건을 하나씩만 바꾼 시나리오 아홉 개를 준비했습니다. "
         "예를 들어 히터를 250도로 낮추면 계면이 228도에 그쳐서 미접합 위험이 나오고, 400도에 50 뉴턴이면 녹은 상태에서 63.7 메가파스칼이 걸려서 범프가 무너집니다. "
         "반대로 330도에 50 뉴턴으로 눌러도, 녹기 직전에 10 뉴턴으로 줄이면 녹은 상태의 압력이 12.8 메가파스칼로 내려가서 양호가 나옵니다. 냉각수를 끄면 공정 시작 전에 인터록이 멈춥니다. "
         "판정 기준은 교육용 규칙이고 실제 품질 규격은 아니라는 점도 같이 적어 두었습니다.")

# 17 ----------------------------------------------------------------- lecture defects
s = new()
head(s, "Defects from the lectures can be produced on purpose", "Teaching use")
rows = [["Defect", "From the lecture", "What the student changes", "What shows it"],
        ["Non-wet", "reflow profile, process p148", "heater down, shorter hold (S2)", "interface max, TAL"],
        ["Bump collapse, bridging", "NCF flow, 2.5D/3D p96", "high force while molten (S3)", "pressure in melt"],
        ["Excess IMC", "TC-NCF temperature, p86", "heater 400 °C (S3)", "interface max"],
        ["Die crack", "impact and handling, defects p51, p54", "remove flexure (S6, S7)", "peak force, FAULT"],
        ["Die shift", "placement, defects p73", "initial offset", "ΔX, ΔY, Δθ"],
        ["Warpage, edge mismatch", "CTE mismatch, process p82", "substrate preheat", "edge mismatch ~10 μm"],
        ["Void", "NCF lamination, p96", "not modelled", "—"]]
table(s, 0.7, 1.95, 11.9, rows, [2.9, 3.3, 3.2, 2.5], 13.5, 0.5, bold_first_col=True)
num(s)
notes(s, "이렇게 수업에서 배운 미접합, 범프 붕괴, 다이 크랙 같은 불량을 장비 조작으로 직접 만들어 볼 수 있게 연결했습니다. "
         "각 줄마다 강의 어느 쪽에서 나온 내용인지, 학생이 무엇을 바꾸면 되는지, 어떤 지표에서 보이는지를 적었습니다. 보이드는 아직 모델에 없습니다.")

# 18 ----------------------------------------------------------------- drawings
s = new()
head(s, "Four critical parts are drawn for machining, with fits chosen for repositioning", "Drawings")
pic(s, SHOT("dwg_macor.png"), 0.6, 1.95, 4.1, 3.0, center=False)
pic(s, SHOT("dwg_slider.png"), 4.9, 1.95, 4.1, 3.0, center=False)
text(s, 9.4, 2.0, 3.3, 3.2, [("**HD-003** MACOR insulator, thickness 12 ± 0.02", {"after": 6}), ("**HD-004** water jacket, flatness 0.01", {"after": 6}),
                              ("**ZA-001** Z slider, bore position Ø0.05", {"after": 6}), ("**ST-003** column, squareness 0.01", {"after": 6})], 13.5, INK, spacing=1.08)
rows = [["Fit", "Where", "Why"], ["Ø6 H7/m6 dowel", "head ↔ base", "same position after re-assembly"],
        ["Ø22 H7/g6 pilot", "motor flange", "Z-axis coaxiality"], ["Ø3 H7/g6 pin", "tool holder", "repeatable tool change"]]
table(s, 0.7, 5.15, 11.9, rows, [3.0, 3.4, 5.5], 13, 0.36)
src(s, "Third-angle projection, general tolerances KS B ISO 2768-mK.")
num(s)
notes(s, "핵심 부품 네 개는 2D 가공 도면까지 만들었습니다. 단열재, 수랭 자켓, Z 슬라이더, 기둥입니다. 다시 조립해도 같은 위치가 나오도록 맞춤 공차도 정했습니다.")

# 19 ----------------------------------------------------------------- limits
s = new()
head(s, "What this design hasn't proven yet", "Limits")
items = [("No hardware.", "Every number is a calculation or a simulation. Material properties, contact conductances and part grades are assumed."),
         ("Simple models.", "FEA is linear and fully bonded; bolted joints and LM guides are springs. The vision is a synthetic image."),
         ("Teaching rules.", "The pass/fail rule is for teaching, not a qualification spec. Electrical design is at block-diagram level.")]
for i, (a, b) in enumerate(items):
    text(s, 0.7, 2.1 + i * 1.0, 11.9, 0.9, f"**{a}**  {b}", 17, INK, spacing=1.1)
rect(s, 0.7, 5.25, 11.9, 0.012, LINE)
text(s, 0.7, 5.45, 11.9, 1.2, "**Next:** pick the load cell, heater and UVW stage; measure thermal drift and guide straightness for the 3σ budget; measure contact thermal resistance; prototype the firmware and safety relay.", 16, INK, spacing=1.12)
num(s)
notes(s, "한계는 분명합니다. 실물이 없어서 모든 숫자가 계산이나 시뮬레이션이고, 물성과 부품 등급은 가정입니다. 해석은 간이 모델이고, 판정 기준도 교육용입니다. "
         "다음 단계로는 로드셀, 히터, UVW 스테이지를 선정하고, 99.7% 기준 정합에 필요한 열 드리프트와 진직도를 실측하는 것입니다.")

# 20 ----------------------------------------------------------------- what came next
s = new(True)
text(s, 0.8, 0.55, 8, 0.35, "WHAT CAME NEXT", 11, RGBColor(0x9A, 0xA3, 0xAD), after=0)
text(s, 0.8, 0.85, 11.8, 1.2, "In the final project I put this exact machine into a digital twin and tried to break it", 30, WHITE, LAT_B, spacing=1.0)
cols = [("13", "defects found", "Ten were controller and safety problems I never tested here: sensor faults, noise, recovery. Three came from stacking HBM."),
        ("2.25 → 0.21 μm", "worst-layer placement, 4-high", f"The {latB:.2f} μm side shift shown earlier adds up when each die is aligned to the one below. Aligning to the substrate and offsetting the shift fixed it."),
        ("v2", "runs in a browser", f"The twin keeps this machine as \"v2\" next to the improved controller.\n{TWIN}")]
for i, (big, cap, body) in enumerate(cols):
    x = 0.8 + i * 4.05
    text(s, x, 2.55, 3.8, 0.9, big, 34, WHITE, LAT_B, after=0)
    text(s, x, 3.4, 3.8, 0.4, cap, 14, RGBColor(0x9A, 0xA3, 0xAD), after=0)
    text(s, x, 3.95, 3.7, 2.2, body, 14.5, RGBColor(0xC9, 0xD1, 0xDA), spacing=1.15)
text(s, 0.8, 6.55, 11.8, 0.4, f"This deck and its data: {REPO}", 13, WHITE)
notes(s, "마지막으로, 이 장비가 그다음에 어떻게 됐는지 짧게 말씀드리겠습니다. 기말 과제에서 이 장비를 그대로 디지털 트윈에 옮겨서 일부러 망가뜨려 봤습니다. "
         "그랬더니 결함이 13개 나왔습니다. 열 개는 오늘 보여 드린 범위에서는 시험하지 않았던 센서 고장, 잡음, 복구 같은 제어와 안전 문제였고, 세 개는 HBM처럼 칩을 쌓을 때 생기는 문제였습니다. "
         "특히 오늘 말씀드린 1.36 마이크로미터 밀림은, 칩 한 장일 때는 괜찮았지만 아래 칩을 기준으로 쌓으면 층마다 더해져서 결함이 됐습니다. 기판 기준으로 정렬을 바꿔서 해결했습니다. "
         "이 장비는 지금 브라우저에서 v2라는 이름으로 그대로 돌려 볼 수 있습니다. 감사합니다.")

# 21 ----------------------------------------------------------------- live demo
s = new()
head(s, "Live: change one input and watch what it causes", "Virtual machine")
pic(s, SHOT("web.png"), 0.6, 1.95, 7.9, 4.6, center=False)
text(s, 8.9, 1.95, 3.9, 0.7, [("myoungm.github.io/", {"after": 0}), ("TCB_DesktopBonder_v2", {"after": 0})], 15, GOOD, LAT_B, spacing=1.0)
text(s, 8.9, 2.68, 3.9, 0.6, "Runs in a browser, no install. Same engine as the Python simulator; all nine scenarios match.", 12.5, MUTE, spacing=1.08, after=0)
steps = [("1", "S1  normal recipe", "contact → force control, interface lags the heater, Pass"),
         ("2", "Force control off, flexure off", f"thermal growth → {float(SC['S6']['최대 하중[N]']):.0f} N, interlock FAULT"),
         ("3", "Heater 250 °C", f"interface {SC['S2']['계면 최고[°C]']} °C < 241 °C → non-wet risk")]
for i, (n_, a, b) in enumerate(steps):
    y = 3.45 + i * 1.0
    sh = rect(s, 8.9, y, 0.42, 0.42, INK, shape=MSO_SHAPE.OVAL); label(sh, n_, 13, WHITE, LAT_B)
    text(s, 9.5, y - 0.02, 3.3, 0.9, [(f"**{a}**", {"after": 1}), (b, {"size": 12.5, "color": MUTE})], 14, INK, spacing=1.05)
num(s)

# 22 ----------------------------------------------------------------- v1 -> v2 -> v3
s = new(True)
GREY, PALE = RGBColor(0x9A, 0xA3, 0xAD), RGBColor(0xC9, 0xD1, 0xDA)
text(s, 0.8, 0.55, 8, 0.35, "HOW IT GREW", 11, GREY, after=0)
text(s, 0.8, 0.85, 11.8, 1.2, "Each version was built to show what the one before it couldn't", 30, WHITE, LAT_B, spacing=1.0)
evo = [("v1", "Mid-term, first draft",
        "One temperature and a force PID. Synthetic-image vision alignment. One fixed recipe, 400 °C / 50 N.",
        "Showed curves, not causes: no interface temperature, no pass / fail, no machine motion."),
       ("v2", "Mid-term, this talk",
        "Motion from the CAD. Contact switches to force control. Flexure and thermal growth, heater vs interface, interlocks. A pass / fail verdict, 9 scenarios, a browser version.",
        "Tested only the recipes I expected, and only one die."),
       ("v3", "Final project",
        "Same machine, new controller. Fault injection, noise and Monte Carlo found 13 defects. 4-high HBM stack: worst layer 2.25 → 0.21 μm.",
        "Next: real hardware and measured data.")]
for i, (v, tag, did, gap) in enumerate(evo):
    x = 0.8 + i * 4.15
    text(s, x, 2.2, 3.6, 0.8, v, 40, WHITE, LAT_B, after=0)
    text(s, x, 2.95, 3.6, 0.4, tag, 14, GREY, after=0)
    text(s, x, 3.5, 3.55, 1.9, did, 14, PALE, spacing=1.12)
    rect(s, x, 5.35, 3.55, 0.012, RGBColor(0x3A, 0x44, 0x50))
    text(s, x, 5.45, 3.55, 0.9, gap, 13, RGBColor(0xF2, 0xA0, 0x7B) if i < 2 else WHITE, spacing=1.1)
    if i < 2: arrow(s, x + 3.55, 2.62, x + 4.0, 2.62, GREY)
text(s, 0.8, 6.55, 11.8, 0.4, f"Run both: {WEB}  ·  {TWIN}", 13, WHITE)

# ---- 순서: 본 발표 10장(약 4분 55초) + 질의응답용 숨김 슬라이드 ----
MAIN = [1, 2, 5, 7, 8, 10, 11, 21, 19, 22]
BACKUP = [3, 4, 6, 9, 12, 13, 14, 15, 16, 17, 18, 20]
lst = prs.slides._sldIdLst; ids = list(lst)
for el in ids: lst.remove(el)
for i in MAIN + BACKUP: lst.append(ids[i - 1])
for k, sl in enumerate(prs.slides):
    if k >= len(MAIN): sl._element.set("show", "0")            # 숨김: 슬라이드 쇼에서 건너뜀
    tb = NUMS.get(sl.slide_id)
    if tb:
        r = tb.text_frame.paragraphs[0].add_run(); r.text = str(k + 1) if k < len(MAIN) else f"Backup {k + 1 - len(MAIN)}"
        r.font.size = Pt(10); r.font.color.rgb = MUTE; r.font.name = LAT

TIMED = {
 1: "(0:00~0:15) 안녕하세요, 정명진입니다.\n\n"
    "저는 이번 중간 과제로 교육용 탁상형 열압착 본더, TCB를 설계하고 이를 가상 장비로 구현해 보았습니다.\n\n"
    "장비를 설계하면서 중요하게 고려했던 세 가지 요소를 먼저 설명드리고, 실제 시뮬레이션을 통해 확인해 보겠습니다. 마지막으로 버전별 발전 과정에 대해서도 말씀드리겠습니다.",
 2: "(0:15~0:30) 먼저 제가 이 장비를 설계한 이유입니다.\n\n"
    "실제 양산용 TC 본더는 장비 내부에서 어떤 과정이 이루어지는지 직접 확인하기 어렵습니다.\n\n"
    "그래서 학생들이 장비의 움직임뿐만 아니라 공정 중 온도와 하중이 어떻게 변하는지, 또 어떤 이유로 불량이 발생하는지까지 직관적으로 확인할 수 있는 교육용 장비를 만들고자 했습니다.",
 5: "(0:30~0:50) 전체적인 장비 구조는 다음과 같습니다.\n\n"
    "앞과 옆에서 공정 과정을 쉽게 관찰할 수 있도록 C자형 프레임을 채택했습니다.\n\n"
    "Z축은 볼스크류와 LM 가이드, 스테핑 모터로 구성했고, 헤드 부분은 아래에서부터 SiC 툴, AlN 히터, MACOR 단열재, 수랭 자켓, 로드셀, 플렉셔 순으로 구성했습니다.\n\n"
    "전체 부품은 97개이며, 이 중 44개는 실제 미스미에서 제공하는 STEP 파일을 활용했습니다.",
 7: "(0:50~1:25) 설계 과정에서 첫 번째로 고려한 부분은 하중 제어입니다.\n\n"
    "스테핑 모터로 강성이 높은 구조를 그대로 누르게 되면, 모터가 한 스텝 움직일 때마다 하중이 약 3.5뉴턴씩 변하게 됩니다. 제가 설정한 최소 하중이 1뉴턴이라는 점을 고려하면 정밀한 제어가 어렵습니다.\n\n"
    "이를 해결하기 위해 로드셀 아래에 강성이 25N/mm인 플렉셔를 추가했습니다. 그 결과 한 스텝당 하중 변화량을 15.6밀리뉴턴까지 줄일 수 있었습니다.\n\n"
    "열팽창에 의한 문제도 함께 개선할 수 있었습니다. 헤드가 가열되면서 39마이크로미터 팽창하더라도, 하중 변화량을 218뉴턴에서 약 1뉴턴으로 줄일 수 있었습니다.\n\n"
    "물론 50뉴턴의 하중을 가하기 위해 2밀리미터를 추가로 이동해야 하고, 제어 응답이 느려진다는 단점도 있습니다.\n\n"
    "플렉셔의 유무에 따른 차이는 뒤에서 시뮬레이션을 통해 보여 드리겠습니다.",
 8: "(1:25~1:50) 두 번째는 장비의 구조적 강성입니다.\n\n"
    "초기 설계에서는 50뉴턴의 하중을 가했을 때 툴이 옆으로 약 5.9마이크로미터 밀리는 문제가 있었습니다.\n\n"
    "처음에는 LM 가이드가 원인일 것이라고 생각했습니다. 그런데 각 부품의 강성을 하나씩 높여 가며 비교해 보니, 실제로는 암과 슬라이더 판의 영향이 가장 컸습니다.\n\n"
    "따라서 장비 전체를 보강하는 대신, 문제가 되는 두 부품만 두껍게 설계했습니다.\n\n"
    "그 결과 무게는 0.41킬로그램 증가했지만, 툴의 변위는 1.36마이크로미터까지 줄일 수 있었습니다.",
 10: "(1:50~2:20) 세 번째로 고려한 부분은 열 관리입니다.\n\n"
     "냉각 시스템이 없는 상태에서는 히터에서 전달되는 열로 인해 로드셀의 온도가 98도까지 올라갔습니다. 이 경우 정확한 하중 측정이 어려워질 수 있습니다.\n\n"
     "그래서 수랭 시스템을 추가하고, 냉각수가 흐르지 않으면 히터가 작동하지 않도록 인터록을 적용했습니다.\n\n"
     "또 한 가지 중요하게 고려한 것은 히터와 범프 계면의 온도 차이입니다.\n\n"
     "왼쪽 그래프를 보시면 범프 계면의 온도는 히터보다 약 50도 낮고, 용융 시점도 3.8초 정도 늦어지는 것을 확인할 수 있습니다.\n\n"
     "결국 히터의 온도가 충분히 높다고 해서 솔더가 반드시 녹는 것은 아닙니다.\n\n"
     "그래서 시뮬레이터에서는 두 온도를 구분해서 표시하고, 공정 결과 역시 계면 온도를 기준으로 판정하도록 설계했습니다.",
 11: "(2:20~2:40) 다음으로 장비에서 발생할 수 있는 정합 오차를 종합적으로 분석했습니다.\n\n"
     "총 여덟 가지 오차 요인을 고려하여 계산한 결과, 95% 신뢰 수준에서는 0.91마이크로미터로 목표인 ±1마이크로미터를 만족했습니다.\n\n"
     "다만 99.7% 수준에서는 1.36마이크로미터로 목표치를 초과했습니다.\n\n"
     "아직은 가정한 부품의 정밀도를 바탕으로 계산한 결과이기 때문에, 실제 장비를 제작한 후 검증이 필요한 부분입니다.",
 21: "(2:40~4:05) 지금까지 설명드린 설계 요소들이 실제 공정에서 어떤 영향을 미치는지 시뮬레이션을 통해 보여 드리겠습니다.\n\n"
     "기존에 파이썬으로 구현한 시뮬레이션 엔진을 웹으로 옮겨, 별도의 프로그램 설치 없이 실행할 수 있도록 만들었습니다.\n\n"
     "[브라우저 화면으로 전환 — 미리 열어 둔 탭, 배속 4×]\n\n"
     "① 정상 공정\n"
     "[기본 레시피에서 ▶ 공정 시작 클릭, 약 18초]\n"
     "먼저 히터 온도 300도, 하중 20뉴턴의 기본 조건에서 실행해 보겠습니다.\n"
     "보시는 것처럼 다이를 집어 온 뒤, 프리즘을 이용해 정렬하고 본딩 위치로 이동합니다.\n"
     "여기서 툴이 접촉하는 순간 위치 제어에서 하중 제어로 전환됩니다.\n"
     "온도 그래프를 보시면 앞서 말씀드렸던 것처럼 파란색 계면 온도가 주황색 히터 온도보다 낮고, 시간적으로도 늦게 따라오는 것을 확인할 수 있습니다.\n"
     "최종적으로는 모든 판정 기준을 만족하여 양호한 결과가 나왔습니다.\n\n"
     "② 하중 제어 및 플렉셔 제거\n"
     "[왼쪽 아래 '하중 제어', '플렉셔' 체크 해제 후 ▶ 공정 시작, 약 10초]\n"
     "이번에는 다른 조건은 그대로 유지하고, 하중 제어와 플렉셔만 제거해 보겠습니다.\n"
     "가열이 시작되면서 헤드가 열팽창하고, 이에 따라 하중이 급격하게 증가합니다.\n"
     "결국 하중이 55뉴턴까지 올라가면서 인터록이 작동해 공정이 중단됩니다.\n"
     "오른쪽을 보시면 계면 온도는 아직 84도입니다. 솔더가 녹기도 전에 공정이 중단된 것입니다.\n"
     "앞서 설명드린 열팽창에 의한 하중 증가 문제를 확인할 수 있는 사례입니다.\n\n"
     "③ 히터 온도 변경\n"
     "[하중 제어와 플렉셔 다시 체크, 히터 설정 300 → 250으로 변경 후 ▶ 공정 시작, 약 17초]\n"
     "마지막으로 하중 제어와 플렉셔는 다시 적용하고, 히터 온도만 250도로 낮춰 보겠습니다.\n"
     "이번에는 장비 자체는 정상적으로 작동하지만, 계면 온도가 228도에 그치면서 판정 기준인 241도에 도달하지 못합니다.\n"
     "결과적으로 불량 위험이 표시되고, 오른쪽에서는 어떤 조건을 만족하지 못했는지도 확인할 수 있습니다.\n"
     "이처럼 공정 조건을 직접 변경하면서 각각의 설계 요소가 공정 결과에 어떤 영향을 미치는지 확인할 수 있도록 구현했습니다.\n\n"
     "[PPT 화면으로 복귀]\n\n"
     "[인터넷이 안 될 때] 저장소의 app/index.html을 더블클릭하면 오프라인으로 열립니다. 그것도 안 되면 숨김 슬라이드 Backup 7의 영상을 씁니다.",
 19: "(4:05~4:20) 물론 이번 설계에도 한계가 있습니다.\n\n"
     "아직 실제 장비를 제작하지 않았기 때문에 물성과 부품의 정밀도는 가정한 값이며, 해석 모델과 공정 판정 기준 역시 교육용으로 단순화되어 있습니다.\n\n"
     "향후 실제 부품을 선정하고, 열 드리프트와 진직도 등을 측정하여 설계 결과를 검증할 필요가 있습니다.",
 22: "(4:20~4:55) 마지막으로 시뮬레이터의 발전 과정입니다.\n\n"
     "처음 제작한 v1에서는 온도 변화와 PID 기반 하중 제어를 구현했습니다. 하지만 그래프를 확인하는 것 외에는 실제 장비가 어떻게 움직이고, 어떤 이유로 불량이 발생하는지 알기 어려웠습니다.\n\n"
     "이러한 부분을 개선하기 위해 오늘 보여 드린 v2에서는 CAD 모델을 기반으로 장비의 움직임을 구현하고, 플렉셔와 열팽창, 계면 온도, 인터록, 공정 판정 기능을 추가했습니다.\n\n"
     "다만 v2 역시 제가 예상한 공정 조건과 단일 칩 본딩을 중심으로 설계했다는 한계가 있었습니다.\n\n"
     "그래서 기말 과제인 v3에서는 의도적으로 고장과 잡음을 발생시켜 시뮬레이터의 안정성을 검증했고, 그 과정에서 총 13개의 결함을 찾아 개선했습니다.\n\n"
     "또한 단일 칩 본딩에서 4단 적층 공정으로 확장하여 정렬 오차를 2.25마이크로미터에서 0.21마이크로미터까지 줄였습니다.\n\n"
     "이상으로 발표를 마치겠습니다. 감사합니다.",
}
by_id = {sl.slide_id: sl for sl in prs.slides}
orig = [int(e.get("id")) for e in ids]
for i, t in TIMED.items(): notes(by_id[orig[i - 1]], t)

prs.save(OUT); print("saved", OUT, len(prs.slides), "slides,", len(MAIN), "shown")
