"""발표용 영어 그림 생성: analysis/calc_results.json, simulator/results_v2/log_S*.csv, src/tcb_calcs.py
-> deck/figs/*.png, deck/shots/*.png (렌더에서 한국어 제목·각주를 잘라낸 사본)
사용: python tools/make_figures.py"""
import csv, json, os, sys
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
C = json.load(open(os.path.join(ROOT, "analysis", "calc_results.json"), encoding="utf-8"))
FIG = os.path.join(ROOT, "deck", "figs"); SHOT = os.path.join(ROOT, "deck", "shots")
os.makedirs(FIG, exist_ok=True); os.makedirs(SHOT, exist_ok=True)

BAD, GOOD, GRAY, INK, MUTE = "#E8642C", "#1F6FD1", "#9AA3AD", "#1D242C", "#6B7580"
plt.rcParams.update({"font.family": "Segoe UI", "font.size": 12, "axes.edgecolor": "#B8C0C8", "axes.labelcolor": INK,
                     "xtick.color": MUTE, "ytick.color": MUTE, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": "#E6E9EC", "grid.linewidth": 0.8, "axes.axisbelow": True,
                     "legend.frameon": False, "savefig.dpi": 200, "savefig.bbox": "tight"})


def save(fig, name):
    fig.savefig(os.path.join(FIG, name), facecolor="#FAFAF8"); plt.close(fig); print("fig", name)


def log(n):
    with open(os.path.join(ROOT, "simulator", "results_v2", f"log_{n}.csv"), encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    return {k: np.array([float(r[k]) if k != "state" else 0 for r in rows]) if k != "state" else [r[k] for r in rows] for k in rows[0]}


# 1. heater vs interface (contact transient, 400 °C recipe) ------------------------------------
import tcb_calcs, tcb_params as P
h = tcb_calcs.thermal_sim(contact=True)
t, Th, Ti = h[:, 0], h[:, 1], h[:, 2]
Tm = P.PROCESS["T_melt"]; k = np.argmax(Ti)
t_h = np.interp(Tm, Th[:np.argmax(Th)], t[:np.argmax(Th)]); t_i = np.interp(Tm, Ti[:k], t[:k])
fig, ax = plt.subplots(figsize=(7.2, 4.2))
ax.plot(t, Th, color=BAD, lw=2.2, label="Heater (what the controller sees)")
ax.plot(t, Ti, color=GOOD, lw=2.2, label="Bump interface (what bonds)")
ax.axhline(Tm, color=GRAY, lw=1, ls="--"); ax.text(t[-1], Tm + 6, f"SnAg melt {Tm:.0f} °C", ha="right", color=MUTE, fontsize=11)
ax.annotate("", xy=(t_i, Tm), xytext=(t_h, Tm), arrowprops=dict(arrowstyle="<->", color=INK, lw=1.2))
ax.text(t_i + 1.0, Tm - 22, f"melts {t_i - t_h:.1f} s later", ha="left", color=INK, fontsize=12)
dT = C["thermal"]["contact"]["heater_minus_interface_hold_K"]
xm = 40; ax.annotate("", xy=(xm, np.interp(xm, t, Ti)), xytext=(xm, np.interp(xm, t, Th)), arrowprops=dict(arrowstyle="<->", color=INK, lw=1.2))
ax.text(xm + 1.2, (np.interp(xm, t, Ti) + np.interp(xm, t, Th)) / 2, f"≈{dT:.0f} K", va="center", color=INK, fontsize=12)
ax.set_xlabel("Time [s]"); ax.set_ylabel("Temperature [°C]"); ax.set_ylim(0, 450); ax.legend(loc="lower right", fontsize=11)
save(fig, "heater_iface.png")

# 2. load cell temperature by cooling case --------------------------------------------------------
cases = C["thermal"]["steady"]
names = {0: "Design: MACOR 12 mm,\nwater 1.0 L/min", 1: "Water 0.5 L/min", 3: "MACOR 6 mm,\nwater 1.0 L/min", 2: "No cooling water"}
order = [0, 3, 1, 2]
fig, ax = plt.subplots(figsize=(6.0, 4.2))
vals = [cases[i]["T_loadcell"] for i in order]
cols = [GOOD if i == 0 else BAD if i == 2 else GRAY for i in order]
ax.barh(range(len(order)), vals, color=cols, height=0.55)
for y, v in enumerate(vals): ax.text(v + 2, y, f"{v:.0f} °C", va="center", color=INK, fontsize=12)
ax.set_yticks(range(len(order))); ax.set_yticklabels([names[i] for i in order]); ax.invert_yaxis()
ax.set_xlabel("Load cell temperature, heater held at 400 °C [°C]"); ax.set_xlim(0, 115); ax.grid(axis="y", visible=False)
save(fig, "loadcell.png")

# 3. lateral shift rev A -> rev B ----------------------------------------------------------------
a = C["align_revB"]; contrib = dict(a["lateral_contrib"])
fig, ax = plt.subplots(figsize=(5.6, 4.2))
A, B = abs(a["lateral_revA_um"]), abs(a["lateral_revB_um"])
ax.bar([0, 1], [A, B], color=[BAD, GOOD], width=0.55)
for x, v in zip([0, 1], [A, B]): ax.text(x, v + 0.12, f"{v:.2f} μm", ha="center", color=INK, fontsize=13)
ax.set_xticks([0, 1]); ax.set_xticklabels(["rev A\narm 15 mm, slider 15 mm", "rev B\narm 30 mm, slider 20 mm"])
ax.set_ylabel("Tool–substrate lateral shift at 50 N [μm]"); ax.set_ylim(0, 6.8); ax.grid(axis="x", visible=False)
save(fig, "lateral.png")

# 4. alignment budget --------------------------------------------------------------------------
r1A = a["revA_rss_1sigma_um"]; r1B = a["rss_1sigma_um"]
lv = ["1σ (68 %)", "2σ (95 %)", "3σ (99.7 %)"]
vA = [r1A, 2 * r1A, 3 * r1A]; vB = [r1B, a["rss_2sigma_um"], a["rss_3sigma_um"]]
fig, ax = plt.subplots(figsize=(6.4, 4.2))
x = np.arange(3); w = 0.36
ax.bar(x - w / 2, vA, w, color=GRAY, label="rev A"); ax.bar(x + w / 2, vB, w, color=GOOD, label="rev B")
for xi, v in zip(x + w / 2, vB): ax.text(xi, v + 0.06, f"{v:.2f}", ha="center", color=INK, fontsize=12)
for xi, v in zip(x - w / 2, vA): ax.text(xi, v + 0.06, f"{v:.2f}", ha="center", color=MUTE, fontsize=11)
ax.axhline(1.0, color=BAD, lw=1.3, ls="--"); ax.text(-0.62, 1.1, "±1 μm", ha="left", color=BAD, fontsize=11)
ax.set_xticks(x); ax.set_xticklabels(lv); ax.set_ylabel("Placement error, RSS [μm]"); ax.set_ylim(0, 3.2)
ax.legend(loc="upper left"); ax.grid(axis="x", visible=False)
save(fig, "align.png")

# 5. S1 vs S6: force and interface temperature ---------------------------------------------------
s1, s6 = log("S1"), log("S6")
T0 = 22.0  # APPROACH 시작 (픽업·정렬 구간 제외)
def win(d, key): m = d["time_s"] >= T0; return d["time_s"][m] - T0, d[key][m]
fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 3.9))
a1.plot(*win(s1, "force_true_N"), color=GOOD, lw=2, label="S1  force control, flexure in")
a1.plot(*win(s6, "force_true_N"), color=BAD, lw=2, label="S6  position hold, flexure removed")
a1.axhline(55, color=INK, lw=1, ls="--"); a1.text(0.5, 56.8, "over-force interlock 55 N", color=INK, fontsize=10.5)
a1.set_xlabel("Time from approach [s]"); a1.set_ylabel("Bond force [N]"); a1.set_ylim(0, 65); a1.set_xlim(0, 46)
a1.legend(loc="center right", fontsize=10.5)
x1, y1 = win(s1, "interface_C"); x6, y6 = win(s6, "interface_C")
a2.plot(x1, y1, color=GOOD, lw=2); a2.plot(x6, y6, color=BAD, lw=2)
a2.axhline(Tm, color=GRAY, lw=1, ls="--"); a2.text(0.5, Tm + 6, f"melt {Tm:.0f} °C", color=MUTE, fontsize=10.5)
a2.annotate(f"FAULT at {y6[-1]:.0f} °C, heater off", xy=(x6[-1], y6[-1]), xytext=(x6[-1] - 12, 150),
            color=BAD, fontsize=10.5, arrowprops=dict(arrowstyle="->", color=BAD))
a2.set_xlabel("Time from approach [s]"); a2.set_ylabel("Interface temperature [°C]"); a2.set_ylim(0, 320); a2.set_xlim(0, 46)
fig.tight_layout(w_pad=3); save(fig, "s1_s6.png")


# 6. 렌더 자르기 (한국어 제목·하단 각주 제거) ------------------------------------------------------
def crop(src, dst, box):
    im = Image.open(os.path.join(ROOT, src)).convert("RGB"); W, H = im.size
    im.crop((int(box[0] * W), int(box[1] * H), int(box[2] * W), int(box[3] * H))).save(os.path.join(SHOT, dst)); print("shot", dst)


ph = "design/photos/"
crop(ph + "00_대표_외관.png", "exterior.png", (0, 0.075, 1, 0.955))
crop(ph + "내부_커버숨김/06_등각_앞왼쪽.png", "interior.png", (0, 0.075, 1, 0.955))
for p in ("PICKUP", "ALIGN", "BOND", "HOME"):
    crop(ph + f"공정자세/{p}.png", f"pose_{p.lower()}.png", (0.04, 0.10, 0.96, 0.955))
crop(ph + "상세_부분확대/01_본딩헤드_확대.png", "head.png", (0, 0.075, 1, 0.955))
crop(ph + "상세_부분확대/03_Z축_미스미정품.png", "zaxis.png", (0, 0.075, 1, 0.955))
crop("analysis/fig_fea3d_frame.png", "fea3d.png", (0.03, 0.12, 0.31, 0.86))
crop("simulator/results_v2/gui_v2_COOL.png", "gui.png", (0, 0, 1, 1))
crop("design/drawings/drawing_TCB-HD-003_MACOR.png", "dwg_macor.png", (0, 0, 1, 1))
crop("design/drawings/drawing_TCB-ZA-001_Z_slider.png", "dwg_slider.png", (0, 0, 1, 1))
