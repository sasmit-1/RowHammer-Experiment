import os
import numpy as np
import matplotlib.pyplot as plt

os.makedirs("figures", exist_ok=True)
plt.rcParams["font.sans-serif"] = "DejaVu Sans"
plt.rcParams["axes.edgecolor"] = "#CBD5E1"
plt.rcParams["axes.linewidth"] = 0.8

NAVY, STEEL, TEAL, AMBER, CORAL, SLATE = "#1B365D", "#3B6998", "#2E8B8B", "#D9822B", "#C0564B", "#64748B"

# --- Figure 1: Uniform Confidentiality Sweep (Perf + Total Waste) ---
labels = ["10% Conf", "20% Conf", "50% Conf"]
x = np.arange(len(labels))
w = 0.20

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.2), dpi=300)
fig.patch.set_facecolor("white")

b_si   = ax1.bar(x - w, [0.923, 0.921, 0.923], w, label="SI", color=CORAL, edgecolor="white")
b_ssi  = ax1.bar(x,     [0.992, 0.957, 0.916], w, label="SSI", color=AMBER, edgecolor="white")
b_fssi = ax1.bar(x + w, [0.996, 0.991, 0.965], w, label="FSSI", color=NAVY, edgecolor="white")
ax1.axhline(1.0, color=SLATE, linestyle="--", linewidth=1.0, label="Baseline (1.000)")
ax1.set_ylim(0.88, 1.03)
ax1.set_xticks(x)
ax1.set_xticklabels(labels, fontweight="bold")
ax1.set_ylabel("Normalized Performance (Higher = Better)", fontweight="bold")
ax1.set_title("A. Speed Relative to Baseline", fontweight="bold", color=NAVY)
ax1.yaxis.grid(True, linestyle=":", alpha=0.6)
ax1.set_axisbelow(True)
ax1.spines[["top", "right"]].set_visible(False)
for bars in [b_si, b_ssi, b_fssi]:
    for bar in bars:
        h = bar.get_height()
        ax1.text(bar.get_x() + bar.get_width()/2, h + 0.003, f"{h:.3f}", ha="center", va="bottom", fontsize=7.5, fontweight="bold")

frag_si, frag_ssi = [8.0, 8.0, 8.2], [26.4, 26.4, 38.8]
frag_fssi, guard_fssi = [6.4, 2.2, 4.5], [1.6, 2.8, 6.4]
ax2.bar(x - w, frag_si, w, label="SI (Frag)", color=CORAL, edgecolor="white")
ax2.bar(x, frag_ssi, w, label="SSI (Frag)", color=AMBER, edgecolor="white")
ax2.bar(x + w, frag_fssi, w, label="FSSI (Frag)", color=STEEL, edgecolor="white")
ax2.bar(x + w, guard_fssi, w, bottom=frag_fssi, label="FSSI (Guard)", color=TEAL, edgecolor="white")
ax2.set_ylim(0, 46)
ax2.set_xticks(x)
ax2.set_xticklabels(labels, fontweight="bold")
ax2.set_ylabel("Unused DRAM Capacity % (Lower = Better)", fontweight="bold")
ax2.set_title("B. Memory Capacity Overhead", fontweight="bold", color=NAVY)
ax2.yaxis.grid(True, linestyle=":", alpha=0.6)
ax2.set_axisbelow(True)
ax2.spines[["top", "right"]].set_visible(False)
for i in range(len(x)):
    ax2.text(x[i] - w, frag_si[i] + 0.8, f"{frag_si[i]:.1f}%", ha="center", fontsize=7.5, fontweight="bold")
    ax2.text(x[i], frag_ssi[i] + 0.8, f"{frag_ssi[i]:.1f}%", ha="center", fontsize=7.5, fontweight="bold")
    ax2.text(x[i] + w, frag_fssi[i] + guard_fssi[i] + 0.8, f"{frag_fssi[i]+guard_fssi[i]:.1f}%", ha="center", fontsize=7.5, fontweight="bold", color=NAVY)

ax1.legend(loc="lower left", fontsize=8, frameon=True, facecolor="white")
ax2.legend(loc="upper left", ncol=2, fontsize=7.5, frameon=True, facecolor="white")
plt.tight_layout()
plt.savefig("figures/fig1_uniform_sweep.png", dpi=300, bbox_inches="tight")
plt.close()

# --- Figure 2: Active RowHammer Attack Scaling (T_RH = 500 vs 128) ---
strats = ["AQUA\n(Tracker)", "Graphene*\n(DDR4_VRR)", "SI", "SSI", "FSSI\n(No Tracker)"]
sx = np.arange(len(strats))
w2 = 0.34

perf_500 = [0.906, 0.999, 0.738, 0.950, 0.989]
perf_128 = [0.656, 0.995, 0.738, 0.950, 0.989]
enrg_500 = [1.023, 1.000, 0.908, 1.001, 1.005]
enrg_128 = [1.116, 0.999, 0.908, 1.001, 1.005]

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.2), dpi=300)
fig.patch.set_facecolor("white")

r1 = ax1.bar(sx - w2/2, perf_500, w2, label="Attack (T_RH = 500)", color=STEEL, edgecolor="white")
r2 = ax1.bar(sx + w2/2, perf_128, w2, label="Attack (T_RH = 128)", color=NAVY, edgecolor="white")
ax1.axhline(1.0, color=SLATE, linestyle="--", linewidth=0.9)
ax1.set_ylim(0.55, 1.08)
ax1.set_xticks(sx)
ax1.set_xticklabels(strats, fontsize=8.5, fontweight="bold")
ax1.set_ylabel("Normalized Performance (Higher = Better)", fontweight="bold")
ax1.set_title("A. Performance Under Active Attack", fontweight="bold", color=NAVY)
ax1.yaxis.grid(True, linestyle=":", alpha=0.6)
ax1.set_axisbelow(True)
ax1.spines[["top", "right"]].set_visible(False)
for bars in [r1, r2]:
    for bar in bars:
        h = bar.get_height()
        ax1.text(bar.get_x() + bar.get_width()/2, h + 0.01, f"{h:.3f}", ha="center", fontsize=7.2, fontweight="bold")

e1 = ax2.bar(sx - w2/2, enrg_500, w2, label="Attack (T_RH = 500)", color=AMBER, edgecolor="white")
e2 = ax2.bar(sx + w2/2, enrg_128, w2, label="Attack (T_RH = 128)", color=CORAL, edgecolor="white")
ax2.axhline(1.0, color=SLATE, linestyle="--", linewidth=0.9)
ax2.set_ylim(0.85, 1.18)
ax2.set_xticks(sx)
ax2.set_xticklabels(strats, fontsize=8.5, fontweight="bold")
ax2.set_ylabel("Normalized DRAM Energy (Lower = Better)", fontweight="bold")
ax2.set_title("B. Estimated DDR4 Energy Under Attack", fontweight="bold", color=NAVY)
ax2.yaxis.grid(True, linestyle=":", alpha=0.6)
ax2.set_axisbelow(True)
ax2.spines[["top", "right"]].set_visible(False)
for bars in [e1, e2]:
    for bar in bars:
        h = bar.get_height()
        ax2.text(bar.get_x() + bar.get_width()/2, h + 0.005, f"{h:.3f}", ha="center", fontsize=7.2, fontweight="bold")

ax1.legend(loc="lower right", fontsize=8, frameon=True, facecolor="white")
ax2.legend(loc="upper right", fontsize=8, frameon=True, facecolor="white")
plt.tight_layout()
plt.savefig("figures/fig2_attack_trh.png", dpi=300, bbox_inches="tight")
plt.close()
print("Saved figures/fig1_uniform_sweep.png and figures/fig2_attack_trh.png")

# --- Figure 3: Static FSSI vs. Adaptive FSSI (AFSSI) Capacity Waste & Speed ---
w_labels = ["HETERO\n(4 Mixed Apps)", "ATTACK\n(T_RH = 128)", "MICRO\n(8 Services)"]
wx = np.arange(len(w_labels))
ww = 0.28

fssi_frag,  fssi_guard  = [15.0, 20.6, 26.1], [3.0, 2.4, 2.5]
afssi_frag, afssi_guard = [6.2,  8.1,  6.6],  [3.9, 4.3, 6.8]
fssi_perf,  afssi_perf  = [0.988, 0.989, 0.998], [0.991, 0.990, 0.999]

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.2), dpi=300)
fig.patch.set_facecolor("white")

ax1.bar(wx - ww/2, fssi_frag,  ww, label="FSSI (Frag)",  color=CORAL, edgecolor="white")
ax1.bar(wx - ww/2, fssi_guard, ww, bottom=fssi_frag, label="FSSI (Guard)", color=AMBER, edgecolor="white")
ax1.bar(wx + ww/2, afssi_frag,  ww, label="AFSSI (Frag)",  color=NAVY, edgecolor="white")
ax1.bar(wx + ww/2, afssi_guard, ww, bottom=afssi_frag, label="AFSSI (Guard)", color=TEAL, edgecolor="white")
ax1.set_ylim(0, 35)
ax1.set_xticks(wx)
ax1.set_xticklabels(w_labels, fontweight="bold", fontsize=8.5)
ax1.set_ylabel("Unused DRAM Capacity % (Lower = Better)", fontweight="bold")
ax1.set_title("A. Total Memory Waste (FSSI vs. AFSSI)", fontweight="bold", color=NAVY)
ax1.yaxis.grid(True, linestyle=":", alpha=0.6)
ax1.set_axisbelow(True)
ax1.spines[["top", "right"]].set_visible(False)
for i in range(len(wx)):
    ft = fssi_frag[i] + fssi_guard[i]
    at = afssi_frag[i] + afssi_guard[i]
    ax1.text(wx[i] - ww/2, ft + 0.7, f"{ft:.1f}%", ha="center", fontsize=8, fontweight="bold", color=CORAL)
    ax1.text(wx[i] + ww/2, at + 0.7, f"{at:.1f}%", ha="center", fontsize=8, fontweight="bold", color=NAVY)
ax1.legend(loc="upper left", ncol=2, fontsize=7.5, frameon=True, facecolor="white")

p1 = ax2.bar(wx - ww/2, fssi_perf,  ww, label="Static FSSI", color=STEEL, edgecolor="white")
p2 = ax2.bar(wx + ww/2, afssi_perf, ww, label="Adaptive FSSI (AFSSI)", color=NAVY, edgecolor="white")
ax2.axhline(1.0, color=SLATE, linestyle="--", linewidth=0.9, label="Baseline (1.000)")
ax2.set_ylim(0.96, 1.015)
ax2.set_xticks(wx)
ax2.set_xticklabels(w_labels, fontweight="bold", fontsize=8.5)
ax2.set_ylabel("Normalized Performance (Higher = Better)", fontweight="bold")
ax2.set_title("B. Performance Preservation (Zero RH Violations)", fontweight="bold", color=NAVY)
ax2.yaxis.grid(True, linestyle=":", alpha=0.6)
ax2.set_axisbelow(True)
ax2.spines[["top", "right"]].set_visible(False)
for bars in [p1, p2]:
    for bar in bars:
        h = bar.get_height()
        ax2.text(bar.get_x() + bar.get_width()/2, h + 0.0012, f"{h:.3f}", ha="center", fontsize=8, fontweight="bold")
ax2.legend(loc="lower right", fontsize=8, frameon=True, facecolor="white")

plt.tight_layout()
plt.savefig("figures/fig3_afssi_comparison.png", dpi=300, bbox_inches="tight")
plt.close()
print("Saved figures/fig3_afssi_comparison.png")
