#!/usr/bin/env python3

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import shutil
import tarfile
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
from PIL import Image

from docx import Document
from docx.shared import Inches, Pt, Mm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml.ns import qn


# ============================================================
# PATHS
# ============================================================

ROOT = Path(
    os.path.expanduser(
        "~/SemantiGuard/semantiguard_experiment_v2"
    )
).resolve()

ANALYSIS = ROOT / "results/phase9/analysis"

R1 = (
    ANALYSIS /
    "stage3br1_paired_test_correction"
)

PRIMARY = (
    R1 /
    "corrected_stage3b1_primary_analysis"
)

SENS = (
    R1 /
    "corrected_stage3b2_sensitivity_analysis"
)

STAGE2 = (
    ANALYSIS /
    "stage2_trial_level_dataset"
)

C1 = (
    ANALYSIS /
    "stage3c1_R1_manuscript_extraction"
)

C2 = (
    ANALYSIS /
    "stage3c2_R1_manuscript_figures"
)

C3 = (
    ANALYSIS /
    "stage3c3_R1_manuscript_results"
)

AUTH = (
    ANALYSIS /
    "stage3cr1_final_authorization"
)

OUT = (
    ANALYSIS /
    "stage3c4_manuscript_assets_v1"
)

FIGDIR = OUT / "figures"
TABLEDIR = OUT / "tables"
SOURCEDIR = OUT / "source_data"
PREVIEWDIR = OUT / "previews"
DOCDIR = OUT / "working_documents"
GENERATOR_DIR = OUT / "generator"


# ============================================================
# FAIL CLOSED IF VERSION ALREADY EXISTS
# ============================================================

if OUT.exists():
    raise SystemExit(
        f"""
ERROR: Stage 3C4 asset directory already exists:

    {OUT}

It is treated as an immutable versioned derivative.
Do not overwrite it.

If a later revision is scientifically required, create
stage3c4_manuscript_assets_v2 instead.
"""
    )

for path in (
    FIGDIR,
    TABLEDIR,
    SOURCEDIR,
    PREVIEWDIR,
    DOCDIR,
    GENERATOR_DIR,
):
    path.mkdir(
        parents=True,
        exist_ok=False,
    )


# ============================================================
# HELPERS
# ============================================================

def sha256(path: Path) -> str:
    h = hashlib.sha256()

    with path.open("rb") as f:
        for block in iter(
            lambda: f.read(1024 * 1024),
            b"",
        ):
            h.update(block)

    return h.hexdigest()


def save_tiff(
    fig,
    path: Path,
):
    """
    Save journal figure as RGB, white-background,
    600-dpi, LZW-compressed TIFF.
    """

    tmp = (
        PREVIEWDIR /
        f"__tmp_{path.stem}.png"
    )

    fig.savefig(
        tmp,
        dpi=600,
        bbox_inches="tight",
        facecolor="white",
    )

    plt.close(fig)

    with Image.open(tmp) as im:
        rgb = im.convert("RGB")

        rgb.save(
            path,
            format="TIFF",
            compression="tiff_lzw",
            dpi=(600, 600),
        )

    tmp.unlink()


def make_preview(
    tif_path: Path,
):
    out = (
        PREVIEWDIR /
        f"{tif_path.stem}.png"
    )

    with Image.open(tif_path) as im:
        rgb = im.convert("RGB")

        # Working-DOCX preview only.
        # The authoritative submission artwork remains TIFF.
        rgb.save(
            out,
            format="PNG",
            dpi=(300, 300),
        )

    return out


def p_text(p):
    if pd.isna(p):
        return "NA"

    p = float(p)

    if p < 0.001:
        return "<.001"

    return f"{p:.4f}".lstrip("0")


def set_doc_font(
    run,
    size=11,
    bold=False,
    italic=False,
):
    run.font.name = "Times New Roman"
    run._element.rPr.rFonts.set(
        qn("w:eastAsia"),
        "Times New Roman",
    )
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic


def style_paragraph(
    paragraph,
    size=11,
    bold=False,
    italic=False,
):
    for run in paragraph.runs:
        set_doc_font(
            run,
            size=size,
            bold=bold,
            italic=italic,
        )


def add_figure_to_doc(
    doc,
    image_path: Path,
    caption: str,
    width=6.25,
):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER

    r = p.add_run()
    r.add_picture(
        str(image_path),
        width=Inches(width),
    )

    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    rr = cap.add_run(caption)
    set_doc_font(
        rr,
        size=9,
        italic=False,
    )


def add_heading(
    doc,
    text,
    level=1,
):
    p = doc.add_paragraph()
    r = p.add_run(text)

    size = 14 if level == 1 else 12

    set_doc_font(
        r,
        size=size,
        bold=True,
    )

    return p


# ============================================================
# VERIFY FINAL AUTHORIZATION
# ============================================================

auth_path = (
    AUTH /
    "stage3cr1_final_authorization.json"
)

auth = json.loads(
    auth_path.read_text(
        encoding="utf-8"
    )
)

assert auth["pass"] is True
assert auth["failed_scientific_checks"] == 0
assert auth["primary_population_trials"] == 382
assert auth["registered_contrasts"] == 37
assert auth["holm_significant_total"] == 21

print("=" * 78)
print("PHASE 9 STAGE 3C4-F2 — MANUSCRIPT ASSET GENERATION")
print("=" * 78)
print()
print("Stage 3C-R1 final authorization: VERIFIED")
print("Frozen R1 packages modified: NO")


# ============================================================
# LOAD AUTHORITATIVE DATA
# ============================================================

contrasts = pd.read_csv(
    PRIMARY /
    "frozen_contrast_results.csv"
)

baseline = pd.read_csv(
    PRIMARY /
    "baseline_paired_effects_long.csv"
)

cost = pd.read_csv(
    PRIMARY /
    "cost_sweep_summary.csv"
)

threshold = pd.read_csv(
    PRIMARY /
    "threshold_summary.csv"
)

threshold_pairs = pd.read_csv(
    PRIMARY /
    "threshold_R99_R100_pairs.csv"
)

dynamic_summary = pd.read_csv(
    PRIMARY /
    "dynamic_refill_summary.csv"
)

pulse = pd.read_csv(
    PRIMARY /
    "pulse_trial_outcomes_15.csv"
)

mixed_summary = pd.read_csv(
    PRIMARY /
    "mixed_workload_summary.csv"
)

sensitivity = pd.read_csv(
    SENS /
    "population_sensitivity_contrast_results.csv"
)

sens_compare = pd.read_csv(
    SENS /
    "sensitivity_vs_primary_comparison.csv"
)

mixed60 = pd.read_csv(
    STAGE2 /
    "mixed_guarded_vanilla_comparisons_60.csv"
)

trials = pd.read_csv(
    STAGE2 /
    "phase9_trial_level_dataset_382.csv"
)

by_id = contrasts.set_index(
    "contrast_id"
)

assert len(contrasts) == 37
assert len(sensitivity) == 74
assert len(mixed60) == 60
assert len(trials) == 382


# ============================================================
# COPY SOURCE DATA USED
# ============================================================

source_files = [
    PRIMARY / "frozen_contrast_results.csv",
    PRIMARY / "baseline_paired_effects_long.csv",
    PRIMARY / "cost_sweep_summary.csv",
    PRIMARY / "threshold_summary.csv",
    PRIMARY / "threshold_R99_R100_pairs.csv",
    PRIMARY / "dynamic_refill_summary.csv",
    PRIMARY / "pulse_trial_outcomes_15.csv",
    PRIMARY / "mixed_workload_summary.csv",
    SENS / "population_sensitivity_contrast_results.csv",
    SENS / "sensitivity_vs_primary_comparison.csv",
    STAGE2 / "mixed_guarded_vanilla_comparisons_60.csv",
    STAGE2 / "phase9_trial_level_dataset_382.csv",
]

for src in source_files:
    shutil.copy2(
        src,
        SOURCEDIR / src.name,
    )

# Preserve existing certified reference-model figure as an
# authorized unchanged input to supplementary presentation.
shutil.copy2(
    C2 /
    "Figure_S1_Reference_Model.tif",
    SOURCEDIR /
    "Frozen_R1_Figure_S1_Reference_Model.tif",
)


# ============================================================
# FIGURE 1 — ARCHITECTURE
# ============================================================

fig, ax = plt.subplots(
    figsize=(8.0, 8.2)
)

ax.set_xlim(0, 10)
ax.set_ylim(0, 14)
ax.axis("off")

boxes = [
    (
        3.0, 12.4, 4.0, 0.9,
        "Incoming Ethernet / IPv4 packet",
    ),
    (
        3.0, 10.9, 4.0, 1.0,
        "Parser\nEthernet -> IPv4 -> SALR (Protocol 253)",
    ),
    (
        3.0, 9.25, 4.0, 1.0,
        "Destination LPM forwarding lookup",
    ),
    (
        3.0, 7.55, 4.0, 1.1,
        "Source accounting index\nidx = srcAddr & 1023",
    ),
    (
        3.0, 5.65, 4.0, 1.35,
        "Policy cost classification\n"
        "SALR: C = 1000(R+1)\n"
        "IPv4 options: 500 | ordinary IPv4: 50",
    ),
    (
        3.0, 3.55, 4.0, 1.55,
        "Atomic per-source budget transaction\n"
        "lazy refill -> threshold test -> balance update\n"
        "timestamp advances after every packet",
    ),
]

for x, y, w, h, text in boxes:
    patch = FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle="round,pad=0.04",
        linewidth=1.2,
        edgecolor="black",
        facecolor="white",
    )

    ax.add_patch(patch)

    ax.text(
        x + w / 2,
        y + h / 2,
        text,
        ha="center",
        va="center",
        fontsize=9,
    )

# persistent state side block
state = FancyBboxPatch(
    (0.25, 3.55),
    2.1,
    1.55,
    boxstyle="round,pad=0.04",
    linewidth=1.2,
    edgecolor="black",
    facecolor="white",
)

ax.add_patch(state)

ax.text(
    1.30,
    4.33,
    "Persistent state\n"
    "b_curr\n"
    "t_last\n"
    "r_rate\n"
    "initialized",
    ha="center",
    va="center",
    fontsize=8,
)

# observability block
obs = FancyBboxPatch(
    (7.65, 3.55),
    2.1,
    1.55,
    boxstyle="round,pad=0.04",
    linewidth=1.2,
    edgecolor="black",
    facecolor="white",
)

ax.add_patch(obs)

ax.text(
    8.70,
    4.33,
    "Counters /\ntelemetry\n"
    "admit/drop\n"
    "protocol evidence",
    ha="center",
    va="center",
    fontsize=8,
)

# output boxes
admit = FancyBboxPatch(
    (2.0, 1.45),
    2.5,
    1.0,
    boxstyle="round,pad=0.04",
    linewidth=1.2,
    edgecolor="black",
    facecolor="white",
)

drop = FancyBboxPatch(
    (5.5, 1.45),
    2.5,
    1.0,
    boxstyle="round,pad=0.04",
    linewidth=1.2,
    edgecolor="black",
    facecolor="white",
)

ax.add_patch(admit)
ax.add_patch(drop)

ax.text(
    3.25,
    1.95,
    "ADMIT\nDebit C and forward",
    ha="center",
    va="center",
    fontsize=9,
)

ax.text(
    6.75,
    1.95,
    "REJECT\nPreserve refilled balance",
    ha="center",
    va="center",
    fontsize=9,
)

# arrows between vertical blocks
for y1, y2 in [
    (12.4, 11.9),
    (10.9, 10.25),
    (9.25, 8.65),
    (7.55, 7.0),
    (5.65, 5.10),
]:
    ax.add_patch(
        FancyArrowPatch(
            (5.0, y1),
            (5.0, y2),
            arrowstyle="-|>",
            mutation_scale=12,
            linewidth=1.0,
        )
    )

# state and counters connections
ax.add_patch(
    FancyArrowPatch(
        (2.35, 4.33),
        (3.0, 4.33),
        arrowstyle="<->",
        mutation_scale=10,
        linewidth=1.0,
    )
)

ax.add_patch(
    FancyArrowPatch(
        (7.0, 4.33),
        (7.65, 4.33),
        arrowstyle="->",
        mutation_scale=10,
        linewidth=1.0,
    )
)

# branch
ax.add_patch(
    FancyArrowPatch(
        (4.5, 3.55),
        (3.25, 2.45),
        arrowstyle="-|>",
        mutation_scale=12,
        linewidth=1.0,
    )
)

ax.add_patch(
    FancyArrowPatch(
        (5.5, 3.55),
        (6.75, 2.45),
        arrowstyle="-|>",
        mutation_scale=12,
        linewidth=1.0,
    )
)

ax.text(
    3.55,
    2.85,
    "B* >= C",
    fontsize=8,
)

ax.text(
    6.15,
    2.85,
    "B* < C",
    fontsize=8,
)

ax.text(
    5,
    0.45,
    "Logical architecture only; declared cost is not a measurement "
    "of physical ALU occupancy.",
    ha="center",
    va="center",
    fontsize=8,
)

ax.set_title(
    "SemantiGuard Logical Architecture and Enforcement Workflow",
    fontsize=12,
    pad=10,
)

f1 = FIGDIR / "Figure_1_SemantiGuard_Architecture.tif"

save_tiff(
    fig,
    f1,
)


# ============================================================
# TABLE 3 — FULL R/COST/BUDGET MAPPING
# ============================================================

all_R = sorted(
    set(
        cost["R"].astype(int).tolist()
    )
    |
    set(
        threshold["R"].astype(int).tolist()
    )
)

cost_lookup = (
    cost.set_index("R")
    .to_dict("index")
)

thr_lookup = (
    threshold.set_index("R")
    .to_dict("index")
)

boundary_p = float(
    by_id.loc[
        "THRESHOLD_R099_VS_R100",
        "p_holm",
    ]
)

rows = []

for R in all_R:
    assigned = 1000 * (R + 1)

    demand_pct = (
        100.0 *
        assigned /
        100000.0
    )

    admitted_from_full = (
        assigned <= 100000
    )

    actual_debit = (
        assigned
        if admitted_from_full
        else 0
    )

    retained = (
        100000 -
        actual_debit
    )

    empirical_cost_trials = (
        int(
            cost_lookup[R]["trials"]
        )
        if R in cost_lookup
        else 0
    )

    threshold_trials = (
        int(
            thr_lookup[R]["trials"]
        )
        if R in thr_lookup
        else 0
    )

    median_admission = (
        float(
            thr_lookup[R][
                "median_admission_percent"
            ]
        )
        if R in thr_lookup
        else np.nan
    )

    ci_low = (
        float(
            thr_lookup[R][
                "ci95_low"
            ]
        )
        if R in thr_lookup
        else np.nan
    )

    ci_high = (
        float(
            thr_lookup[R][
                "ci95_high"
            ]
        )
        if R in thr_lookup
        else np.nan
    )

    rows.append(
        {
            "R": R,
            "assigned_cost_units": assigned,
            "budget_demand_percent": demand_pct,
            "full_bucket_actual_debit_units": actual_debit,
            "full_bucket_retained_budget_units": retained,
            "full_bucket_decision": (
                "ADMIT"
                if admitted_from_full
                else "REJECT"
            ),
            "cost_sweep_trials": empirical_cost_trials,
            "threshold_trials": threshold_trials,
            "median_admission_percent": median_admission,
            "ci95_low": ci_low,
            "ci95_high": ci_high,
            "R99_R100_registered_holm_p": (
                boundary_p
                if R in (99, 100)
                else np.nan
            ),
        }
    )

table3_full = pd.DataFrame(rows)

table3_full.to_csv(
    TABLEDIR /
    "Table_3_R_Cost_Budget_Mapping_Full.csv",
    index=False,
)

table3_manuscript = table3_full[
    [
        "R",
        "assigned_cost_units",
        "budget_demand_percent",
        "full_bucket_actual_debit_units",
        "full_bucket_retained_budget_units",
        "full_bucket_decision",
    ]
].copy()

table3_manuscript.to_csv(
    TABLEDIR /
    "Table_3_R_Cost_Budget_Mapping_Manuscript.csv",
    index=False,
)


# ============================================================
# FIGURE 2 — COST / DEBIT / THRESHOLD
# ============================================================

fig, axes = plt.subplots(
    1,
    3,
    figsize=(12.0, 4.0),
)

# Panel A
ax = axes[0]

ax.plot(
    table3_full["R"],
    table3_full["assigned_cost_units"],
    marker="o",
    markersize=3.5,
    linewidth=1.0,
)

ax.axhline(
    100000,
    linestyle="--",
    linewidth=1.0,
)

ax.set_xlabel("Declared complexity R")
ax.set_ylabel("Assigned declared cost (units)")
ax.set_title("(a) Cost mapping")

ax.annotate(
    "Bmax = 100,000",
    xy=(125, 100000),
    xytext=(135, 125000),
    arrowprops=dict(
        arrowstyle="->",
        linewidth=0.8,
    ),
    fontsize=8,
)

# Panel B
ax = axes[1]

ax.plot(
    table3_full["R"],
    table3_full[
        "full_bucket_actual_debit_units"
    ],
    marker="o",
    markersize=3.5,
    linewidth=1.0,
    label="Actual debit",
)

ax.plot(
    table3_full["R"],
    table3_full[
        "full_bucket_retained_budget_units"
    ],
    marker="s",
    markersize=3.0,
    linewidth=1.0,
    linestyle="--",
    label="Retained budget",
)

ax.set_xlabel("Declared complexity R")
ax.set_ylabel("Budget units")
ax.set_title("(b) Full-bucket state transition")
ax.legend(
    frameon=False,
    fontsize=8,
)

ax.annotate(
    "R=99:\n100,000 debit",
    xy=(99, 100000),
    xytext=(55, 76000),
    arrowprops=dict(
        arrowstyle="->",
        linewidth=0.8,
    ),
    fontsize=8,
)

ax.annotate(
    "R=100:\nreject, debit=0",
    xy=(100, 0),
    xytext=(125, 28000),
    arrowprops=dict(
        arrowstyle="->",
        linewidth=0.8,
    ),
    fontsize=8,
)

# Panel C
ax = axes[2]

x = threshold["R"].astype(int).to_numpy()
y = threshold[
    "median_admission_percent"
].to_numpy()

low = threshold[
    "ci95_low"
].to_numpy()

high = threshold[
    "ci95_high"
].to_numpy()

yerr = np.vstack(
    [
        y - low,
        high - y,
    ]
)

ax.errorbar(
    x,
    y,
    yerr=yerr,
    marker="o",
    linestyle="-",
    capsize=3,
    linewidth=1.0,
)

# actual R99/R100 repetitions
for _, row in threshold_pairs.iterrows():
    ax.scatter(
        99,
        row["R99"],
        marker="o",
        s=18,
        facecolors="white",
        edgecolors="black",
        linewidths=0.7,
    )

    ax.scatter(
        100,
        row["R100"],
        marker="s",
        s=18,
        facecolors="white",
        edgecolors="black",
        linewidths=0.7,
    )

ax.set_xticks(
    list(range(95, 103))
)

ax.set_ylim(
    -5,
    105,
)

ax.set_xlabel("Declared complexity R")
ax.set_ylabel("Admission (%)")
ax.set_title("(c) Replicated admission boundary")

ax.text(
    0.02,
    0.05,
    "R99 - R100 = +100 pp\n"
    "95% CI [100, 100]\n"
    f"Holm p = {boundary_p:.4f}",
    transform=ax.transAxes,
    fontsize=8,
    va="bottom",
)

fig.suptitle(
    "Declared Cost, Budget Depletion, and the R99/R100 Admission Boundary",
    fontsize=12,
)

fig.tight_layout(
    rect=[0, 0, 1, 0.94]
)

f2 = (
    FIGDIR /
    "Figure_2_Declared_Cost_Budget_Threshold.tif"
)

save_tiff(
    fig,
    f2,
)


# ============================================================
# FIGURE 3 — BENIGN TCP SERVICE EFFECTS
# ============================================================

tcp_thr = baseline[
    baseline["contrast_id"]
    ==
    "BASELINE_TCP_THROUGHPUT"
].copy()

tcp_ret = baseline[
    baseline["contrast_id"]
    ==
    "BASELINE_TCP_RETRANSMITS"
].copy()

false_drop_ids = [
    "BASELINE_FALSE_DROP_PING",
    "BASELINE_FALSE_DROP_TCP_IPERF",
    "BASELINE_FALSE_DROP_UDP_IPERF",
]

false_drop = baseline[
    baseline["contrast_id"].isin(
        false_drop_ids
    )
].copy()

assert len(tcp_thr) == 10
assert len(tcp_ret) == 10
assert len(false_drop) == 30

fig, axes = plt.subplots(
    1,
    3,
    figsize=(11.5, 3.8),
)

# A — throughput pairs
ax = axes[0]

for _, row in tcp_thr.sort_values(
    "repetition"
).iterrows():
    ax.plot(
        [0, 1],
        [
            row["vanilla"],
            row["guarded"],
        ],
        linewidth=0.8,
        marker="o",
        markersize=3.0,
    )

ax.set_xticks(
    [0, 1],
    ["Vanilla", "Guarded"],
)

ax.set_ylabel(
    "TCP receiver throughput (Mbps)"
)

ax.set_title(
    "(a) Matched TCP throughput"
)

tcp_thr_p = float(
    by_id.loc[
        "BASELINE_TCP_THROUGHPUT",
        "p_holm",
    ]
)

tcp_thr_est = float(
    by_id.loc[
        "BASELINE_TCP_THROUGHPUT",
        "estimate",
    ]
)

ax.text(
    0.03,
    0.03,
    f"Median paired effect = {tcp_thr_est:.2f} Mbps\n"
    f"Holm p = {tcp_thr_p:.4f}",
    transform=ax.transAxes,
    fontsize=8,
    va="bottom",
)

# B — retransmits
ax = axes[1]

for _, row in tcp_ret.sort_values(
    "repetition"
).iterrows():
    ax.plot(
        [0, 1],
        [
            row["vanilla"],
            row["guarded"],
        ],
        linewidth=0.8,
        marker="s",
        markersize=3.0,
    )

ax.set_xticks(
    [0, 1],
    ["Vanilla", "Guarded"],
)

ax.set_ylabel(
    "TCP retransmissions"
)

ax.set_title(
    "(b) Matched retransmissions"
)

ret_p = float(
    by_id.loc[
        "BASELINE_TCP_RETRANSMITS",
        "p_holm",
    ]
)

ret_est = float(
    by_id.loc[
        "BASELINE_TCP_RETRANSMITS",
        "estimate",
    ]
)

ax.text(
    0.03,
    0.03,
    f"Median paired effect = {ret_est:.0f}\n"
    f"Holm p = {ret_p:.4f}",
    transform=ax.transAxes,
    fontsize=8,
    va="bottom",
)

# C — zero legitimate drops
ax = axes[2]

traffic_label = {
    "BASELINE_FALSE_DROP_PING": "Ping",
    "BASELINE_FALSE_DROP_TCP_IPERF": "TCP",
    "BASELINE_FALSE_DROP_UDP_IPERF": "UDP",
}

for pos, cid in enumerate(
    false_drop_ids
):
    temp = false_drop[
        false_drop["contrast_id"] == cid
    ]

    jitter = np.linspace(
        -0.10,
        0.10,
        len(temp),
    )

    ax.scatter(
        np.full(
            len(temp),
            pos,
        ) + jitter,
        temp[
            "guarded_minus_vanilla"
        ],
        s=18,
        marker="o",
        facecolors="white",
        edgecolors="black",
        linewidths=0.7,
    )

ax.axhline(
    0,
    linestyle="--",
    linewidth=0.8,
)

ax.set_xticks(
    range(3),
    [
        traffic_label[x]
        for x in false_drop_ids
    ],
)

ax.set_ylabel(
    "Guarded - vanilla\nlegitimate drop (pp)"
)

ax.set_ylim(
    -0.2,
    0.8,
)

ax.set_title(
    "(c) Legitimate-drop effects"
)

ax.text(
    0.03,
    0.87,
    "All 30 paired observations = 0 pp\n"
    "Holm p = 1.000 for each primary contrast",
    transform=ax.transAxes,
    fontsize=8,
    va="top",
)

fig.suptitle(
    "Benign Guarded-versus-Vanilla Service Effects",
    fontsize=12,
)

fig.tight_layout(
    rect=[0, 0, 1, 0.93]
)

f3 = (
    FIGDIR /
    "Figure_3_Benign_Service_Effects.tif"
)

save_tiff(
    fig,
    f3,
)


# ============================================================
# FIGURE 4 — DYNAMIC REFILL, TRIAL LEVEL
# ============================================================

dyn = trials[
    (
        trials["suite"]
        ==
        "dynamic_refill"
    )
    &
    (
        trials[
            "primary_population_eligible"
        ]
        == 1
    )
].copy()

dyn["R"] = dyn["R"].astype(int)

assert len(dyn) == 120

regime_order = [
    "zero",
    "low",
    "near",
    "high",
]

marker_map = {
    "zero": "o",
    "low": "s",
    "near": "^",
    "high": "D",
}

fig, axes = plt.subplots(
    1,
    3,
    figsize=(11.5, 3.8),
    sharey=True,
)

for ax, R in zip(
    axes,
    [20, 50, 80],
):
    sub = dyn[
        dyn["R"] == R
    ]

    for j, regime in enumerate(
        regime_order
    ):
        vals = (
            sub[
                sub["refill_regime"]
                == regime
            ][
                "attack_salr_drop_percent"
            ]
            .dropna()
            .to_numpy()
        )

        assert len(vals) == 10, (
            R,
            regime,
            len(vals),
        )

        jitter = np.linspace(
            -0.13,
            0.13,
            len(vals),
        )

        ax.scatter(
            np.full(
                len(vals),
                j,
            ) + jitter,
            vals,
            s=18,
            marker=marker_map[regime],
            facecolors="white",
            edgecolors="black",
            linewidths=0.7,
        )

        summ = dynamic_summary[
            (
                dynamic_summary["R"] == R
            )
            &
            (
                dynamic_summary[
                    "refill_regime"
                ]
                == regime
            )
        ].iloc[0]

        med = float(
            summ[
                "median_drop_percent"
            ]
        )

        lo = float(
            summ["ci95_low"]
        )

        hi = float(
            summ["ci95_high"]
        )

        ax.errorbar(
            [j],
            [med],
            yerr=[
                [
                    med - lo
                ],
                [
                    hi - med
                ],
            ],
            fmt="_",
            markersize=13,
            capsize=3,
            linewidth=1.3,
        )

    ax.set_xticks(
        range(4),
        [
            "Zero",
            "Low",
            "Near",
            "High",
        ],
    )

    ax.set_ylim(
        -5,
        105,
    )

    ax.set_title(
        f"R = {R}"
    )

    ax.set_xlabel(
        "Refill regime"
    )

    for j, regime in enumerate(
        [
            "low",
            "near",
            "high",
        ],
        start=1,
    ):
        cid = (
            f"DYNAMIC_R{R:03d}_"
            f"{regime.upper()}_VS_ZERO"
        )

        p = float(
            by_id.loc[
                cid,
                "p_holm",
            ]
        )

        ax.text(
            j,
            103,
            f"p={p_text(p)}",
            ha="center",
            va="top",
            fontsize=7,
        )

axes[0].set_ylabel(
    "SALR drop (%)"
)

fig.suptitle(
    "Dynamic Refill Effects Across Declared-Cost Levels",
    fontsize=12,
)

fig.tight_layout(
    rect=[0, 0, 1, 0.93]
)

f4 = (
    FIGDIR /
    "Figure_4_Dynamic_Refill.tif"
)

save_tiff(
    fig,
    f4,
)


# ============================================================
# FIGURE 5 — MIXED TCP RETENTION, ALL 60 COMPARISONS
# ============================================================

mixed_order = [
    (20, "near"),
    (50, "high"),
    (50, "low"),
    (50, "near"),
    (50, "zero"),
    (80, "near"),
]

mixed_ids = {
    (20, "near"):
        "MIX_R020_NEAR_VS_100PCT",

    (50, "high"):
        "MIX_R050_HIGH_VS_100PCT",

    (50, "low"):
        "MIX_R050_LOW_VS_100PCT",

    (50, "near"):
        "MIX_R050_NEAR_VS_100PCT",

    (50, "zero"):
        "MIX_R050_ZERO_VS_100PCT",

    (80, "near"):
        "MIX_R080_NEAR_VS_100PCT",
}

fig, ax = plt.subplots(
    figsize=(8.3, 4.6)
)

labels = []

for j, (
    R,
    regime,
) in enumerate(
    mixed_order
):
    vals = mixed60[
        (
            mixed60["R"] == R
        )
        &
        (
            mixed60[
                "refill_regime"
            ]
            == regime
        )
    ][
        "throughput_retention_percent"
    ].to_numpy()

    assert len(vals) == 10

    jitter = np.linspace(
        -0.16,
        0.16,
        len(vals),
    )

    ax.scatter(
        np.full(
            len(vals),
            j,
        ) + jitter,
        vals,
        s=22,
        marker="o",
        facecolors="white",
        edgecolors="black",
        linewidths=0.8,
    )

    summ = mixed_summary[
        (
            mixed_summary["R"] == R
        )
        &
        (
            mixed_summary[
                "refill_regime"
            ]
            == regime
        )
    ].iloc[0]

    med = float(
        summ[
            "median_retention_percent"
        ]
    )

    lo = float(
        summ["ci95_low"]
    )

    hi = float(
        summ["ci95_high"]
    )

    ax.errorbar(
        [j],
        [med],
        yerr=[
            [med - lo],
            [hi - med],
        ],
        fmt="_",
        markersize=15,
        capsize=4,
        linewidth=1.4,
    )

    cid = mixed_ids[
        (R, regime)
    ]

    p = float(
        by_id.loc[
            cid,
            "p_holm",
        ]
    )

    ax.text(
        j,
        93,
        f"Holm p={p_text(p)}",
        ha="center",
        va="bottom",
        fontsize=7,
        rotation=90,
    )

    labels.append(
        f"R{R}\n{regime.title()}"
    )

ax.axhline(
    100,
    linestyle="--",
    linewidth=1.0,
)

ax.text(
    len(labels) - 0.55,
    101.5,
    "Matched vanilla reference = 100%",
    ha="right",
    va="bottom",
    fontsize=8,
)

ax.set_xticks(
    range(len(labels)),
    labels,
)

ax.set_ylim(
    0,
    105,
)

ax.set_ylabel(
    "TCP throughput retention (% of matched vanilla)"
)

ax.set_xlabel(
    "Guarded mixed-workload condition"
)

ax.set_title(
    "Mixed-Workload Legitimate TCP Service Retention"
)

fig.tight_layout()

f5 = (
    FIGDIR /
    "Figure_5_Mixed_TCP_Retention.tif"
)

save_tiff(
    fig,
    f5,
)


# ============================================================
# FIGURE 6 — POPULATION SENSITIVITY
# Percentage-point outcomes only
# ============================================================

sens_ids = [
    "DYNAMIC_R020_HIGH_VS_ZERO",
    "DYNAMIC_R050_HIGH_VS_ZERO",
    "DYNAMIC_R080_HIGH_VS_ZERO",
    "MIX_R020_NEAR_VS_100PCT",
    "MIX_R050_HIGH_VS_100PCT",
    "MIX_R050_LOW_VS_100PCT",
    "MIX_R050_NEAR_VS_100PCT",
    "MIX_R050_ZERO_VS_100PCT",
    "MIX_R080_NEAR_VS_100PCT",
    "THRESHOLD_R099_VS_R100",
]

sens_labels = {
    "DYNAMIC_R020_HIGH_VS_ZERO":
        "Dynamic R20: High - Zero",

    "DYNAMIC_R050_HIGH_VS_ZERO":
        "Dynamic R50: High - Zero",

    "DYNAMIC_R080_HIGH_VS_ZERO":
        "Dynamic R80: High - Zero",

    "MIX_R020_NEAR_VS_100PCT":
        "Mixed R20 Near - 100%",

    "MIX_R050_HIGH_VS_100PCT":
        "Mixed R50 High - 100%",

    "MIX_R050_LOW_VS_100PCT":
        "Mixed R50 Low - 100%",

    "MIX_R050_NEAR_VS_100PCT":
        "Mixed R50 Near - 100%",

    "MIX_R050_ZERO_VS_100PCT":
        "Mixed R50 Zero - 100%",

    "MIX_R080_NEAR_VS_100PCT":
        "Mixed R80 Near - 100%",

    "THRESHOLD_R099_VS_R100":
        "Threshold R99 - R100",
}

populations = [
    (
        "PRIMARY_ALL_ELIGIBLE",
        "Primary",
        "o",
        -0.18,
    ),
    (
        "SENSITIVITY_GENERATOR_CLEAN",
        "Generator-clean",
        "s",
        0.0,
    ),
    (
        "SENSITIVITY_VALID_ONLY",
        "VALID-only",
        "^",
        0.18,
    ),
]

fig, ax = plt.subplots(
    figsize=(8.6, 5.8)
)

y_base = np.arange(
    len(sens_ids)
)

for pop_id, label, marker, offset in populations:

    for i, cid in enumerate(
        sens_ids
    ):

        if pop_id == "PRIMARY_ALL_ELIGIBLE":

            row = by_id.loc[cid]

            est = float(
                row["estimate"]
            )

            lo = float(
                row["ci95_low"]
            )

            hi = float(
                row["ci95_high"]
            )

            p = float(
                row["p_holm"]
            )

            status = "ESTIMATED"

        else:
            temp = sensitivity[
                (
                    sensitivity[
                        "analysis_population"
                    ]
                    == pop_id
                )
                &
                (
                    sensitivity[
                        "contrast_id"
                    ]
                    == cid
                )
            ]

            assert len(temp) == 1

            row = temp.iloc[0]

            status = str(
                row["status"]
            )

            if status == "ESTIMATED":
                est = float(
                    row["estimate"]
                )
                lo = float(
                    row["ci95_low"]
                )
                hi = float(
                    row["ci95_high"]
                )
                p = float(
                    row["p_holm"]
                )
            else:
                est = np.nan
                lo = np.nan
                hi = np.nan
                p = np.nan

        y = y_base[i] + offset

        if status == "ESTIMATED":
            filled = (
                p < 0.05
            )

            ax.errorbar(
                est,
                y,
                xerr=[
                    [est - lo],
                    [hi - est],
                ],
                fmt=marker,
                markersize=5,
                capsize=2,
                linewidth=0.9,
                markerfacecolor=(
                    "black"
                    if filled
                    else "white"
                ),
                markeredgecolor="black",
            )
        else:
            ax.text(
                112,
                y,
                "supp.",
                fontsize=7,
                va="center",
                ha="center",
            )

ax.axvline(
    0,
    linestyle="--",
    linewidth=0.8,
)

ax.set_xlim(
    -112,
    122,
)

ax.set_yticks(
    y_base,
    [
        sens_labels[x]
        for x in sens_ids
    ],
)

ax.invert_yaxis()

ax.set_xlabel(
    "Effect estimate (percentage points)"
)

ax.set_title(
    "Robustness of Key Percentage-Point Effects Across Analysis Populations"
)

# Manual legend
for _, label, marker, _ in populations:
    ax.scatter(
        [],
        [],
        marker=marker,
        s=25,
        facecolors="white",
        edgecolors="black",
        label=label,
    )

ax.scatter(
    [],
    [],
    marker="o",
    s=25,
    facecolors="black",
    edgecolors="black",
    label="Holm p < .05",
)

ax.legend(
    frameon=False,
    fontsize=8,
    loc="lower right",
)

fig.tight_layout()

f6 = (
    FIGDIR /
    "Figure_6_Population_Sensitivity.tif"
)

save_tiff(
    fig,
    f6,
)


# ============================================================
# SUPPLEMENTARY FIGURE S1 — PULSE
# ============================================================

fig, ax = plt.subplots(
    figsize=(6.8, 4.3)
)

gap_order = [
    0.1,
    0.5,
    2.0,
]

for j, gap in enumerate(
    gap_order
):
    vals = pulse[
        np.isclose(
            pulse["gap_seconds"],
            gap,
        )
    ][
        "trial_median_post_gap_admission_percent"
    ].to_numpy()

    assert len(vals) == 5

    jitter = np.linspace(
        -0.07,
        0.07,
        len(vals),
    )

    ax.scatter(
        np.full(
            len(vals),
            gap,
        ) + jitter,
        vals,
        s=28,
        facecolors="white",
        edgecolors="black",
        linewidths=0.8,
    )

    med = float(
        np.median(vals)
    )

    ax.scatter(
        [gap],
        [med],
        marker="_",
        s=220,
        linewidths=1.5,
    )

pulse_trend = by_id.loc[
    "PULSE_ORDERED_GAP_TREND"
]

ax.set_xticks(
    gap_order,
    [
        "0.1",
        "0.5",
        "2.0",
    ],
)

ax.set_xlabel(
    "Inter-burst gap (s)"
)

ax.set_ylabel(
    "Trial median post-gap admission (%)"
)

ax.set_title(
    "Event-Aligned Pulse Behaviour"
)

ax.text(
    0.03,
    0.04,
    f"Registered ordered-gap Holm p = "
    f"{p_text(float(pulse_trend['p_holm']))}",
    transform=ax.transAxes,
    fontsize=8,
)

fig.tight_layout()

fs1 = (
    FIGDIR /
    "Figure_S1_Pulse_Recovery.tif"
)

save_tiff(
    fig,
    fs1,
)


# ============================================================
# SUPPLEMENTARY FIGURE S2 — REFERENCE MODEL
# Reuse certified unchanged R1 pixels.
# ============================================================

fs2 = (
    FIGDIR /
    "Figure_S2_Reference_Model.tif"
)

shutil.copy2(
    C2 /
    "Figure_S1_Reference_Model.tif",
    fs2,
)


# ============================================================
# SUPPLEMENTARY FIGURE S3 — RATE CALIBRATION
# Requested vs achieved generator vs switch-accounted.
# ============================================================

rate = trials[
    (
        trials["suite"]
        ==
        "dynamic_refill"
    )
    &
    (
        trials[
            "primary_population_eligible"
        ]
        == 1
    )
    &
    (
        pd.to_numeric(
            trials["rate_pps"],
            errors="coerce",
        )
        == 1350
    )
].copy()

rate["generator_elapsed_seconds"] = pd.to_numeric(
    rate["generator_elapsed_seconds"],
    errors="coerce",
)

rate["attack_salr_packets"] = pd.to_numeric(
    rate["attack_salr_packets"],
    errors="coerce",
)

rate["generator_rate_pps"] = pd.to_numeric(
    rate["generator_rate_pps"],
    errors="coerce",
)

rate = rate[
    (
        rate[
            "generator_elapsed_seconds"
        ]
        > 0
    )
    &
    (
        rate[
            "attack_salr_packets"
        ]
        .notna()
    )
].copy()

assert len(rate) >= 100, len(rate)

rate[
    "switch_accounted_salr_pps"
] = (
    rate[
        "attack_salr_packets"
    ]
    /
    rate[
        "generator_elapsed_seconds"
    ]
)

generator_median = float(
    rate[
        "generator_rate_pps"
    ].median()
)

switch_median = float(
    rate[
        "switch_accounted_salr_pps"
    ].median()
)

# Fail closed if the resulting rate is clearly not the
# intended calibration quantity.
assert (
    850
    <= switch_median
    <= 1200
), (
    "Unexpected switch-accounted rate median:",
    switch_median,
)

rate_summary = pd.DataFrame(
    [
        {
            "quantity":
                "Configured request",
            "median_pps":
                1350.0,
            "n":
                len(rate),
        },
        {
            "quantity":
                "Achieved generator rate",
            "median_pps":
                generator_median,
            "n":
                len(rate),
        },
        {
            "quantity":
                "Switch-accounted SALR rate",
            "median_pps":
                switch_median,
            "n":
                len(rate),
        },
    ]
)

rate_summary.to_csv(
    TABLEDIR /
    "Supplementary_Rate_Calibration_Summary.csv",
    index=False,
)

fig, ax = plt.subplots(
    figsize=(6.8, 4.3)
)

# request
ax.scatter(
    np.zeros(
        len(rate)
    ),
    np.full(
        len(rate),
        1350.0,
    ),
    s=10,
    marker="_",
)

# achieved generator
jitter1 = np.linspace(
    -0.12,
    0.12,
    len(rate),
)

ax.scatter(
    np.full(
        len(rate),
        1,
    ) + jitter1,
    rate[
        "generator_rate_pps"
    ],
    s=10,
    facecolors="white",
    edgecolors="black",
    linewidths=0.5,
)

# switch
jitter2 = np.linspace(
    -0.12,
    0.12,
    len(rate),
)

ax.scatter(
    np.full(
        len(rate),
        2,
    ) + jitter2,
    rate[
        "switch_accounted_salr_pps"
    ],
    s=10,
    facecolors="white",
    edgecolors="black",
    linewidths=0.5,
)

for j, med in enumerate(
    [
        1350.0,
        generator_median,
        switch_median,
    ]
):
    ax.scatter(
        [j],
        [med],
        marker="_",
        s=280,
        linewidths=1.6,
    )

ax.set_xticks(
    [0, 1, 2],
    [
        "Requested\nconfiguration",
        "Achieved\ngenerator",
        "Switch-accounted\nSALR",
    ],
)

ax.set_ylabel(
    "Packets per second"
)

ax.set_title(
    "Requested, Achieved, and Switch-Accounted SALR Rates"
)

ax.text(
    0.02,
    0.03,
    f"n = {len(rate)} dynamic-refill trials\n"
    f"Generator median = {generator_median:.1f} pps\n"
    f"Switch-accounted median = {switch_median:.1f} pps",
    transform=ax.transAxes,
    fontsize=8,
    va="bottom",
)

fig.tight_layout()

fs3 = (
    FIGDIR /
    "Figure_S3_Rate_Calibration.tif"
)

save_tiff(
    fig,
    fs3,
)


# ============================================================
# TABLE 4 — PRINCIPAL REGISTERED EFFECTS
# ============================================================

principal_ids = [
    "BASELINE_TCP_THROUGHPUT",
    "BASELINE_TCP_RETRANSMITS",
    "THRESHOLD_R099_VS_R100",

    "DYNAMIC_R020_HIGH_VS_ZERO",
    "DYNAMIC_R050_HIGH_VS_ZERO",
    "DYNAMIC_R080_HIGH_VS_ZERO",

    "MIX_R020_NEAR_VS_100PCT",
    "MIX_R050_HIGH_VS_100PCT",
    "MIX_R050_LOW_VS_100PCT",
    "MIX_R050_NEAR_VS_100PCT",
    "MIX_R050_ZERO_VS_100PCT",
    "MIX_R080_NEAR_VS_100PCT",

    "PULSE_ORDERED_GAP_TREND",
]

table4 = (
    contrasts[
        contrasts[
            "contrast_id"
        ].isin(
            principal_ids
        )
    ][
        [
            "contrast_id",
            "suite",
            "role",
            "comparison",
            "n_units",
            "effect_name",
            "estimate",
            "ci95_low",
            "ci95_high",
            "p_raw",
            "p_holm",
            "test_method",
        ]
    ]
    .copy()
)

order_map = {
    cid: i
    for i, cid
    in enumerate(
        principal_ids
    )
}

table4[
    "__order"
] = table4[
    "contrast_id"
].map(
    order_map
)

table4 = (
    table4
    .sort_values(
        "__order"
    )
    .drop(
        columns="__order"
    )
)

assert len(table4) == len(
    principal_ids
)

table4.to_csv(
    TABLEDIR /
    "Table_4_Principal_Registered_Effects.csv",
    index=False,
)


# ============================================================
# FIGURE MANIFEST
# ============================================================

figure_rows = [
    {
        "figure_id": "Figure 1",
        "filename": f1.name,
        "section":
            "4. SemantiGuard Architecture",
        "main_or_supplementary": "main",
        "importance": "10/10",
        "source":
            "architecture derived from accepted P4 logic",
    },
    {
        "figure_id": "Figure 2",
        "filename": f2.name,
        "section":
            "6.2 Declared-Cost Correctness and Admission Boundary",
        "main_or_supplementary": "main",
        "importance": "10/10",
        "source":
            "cost_sweep_summary + threshold_summary + R1 threshold contrast",
    },
    {
        "figure_id": "Figure 3",
        "filename": f3.name,
        "section":
            "6.3 Benign Baseline and Service Cost",
        "main_or_supplementary": "main",
        "importance": "10/10",
        "source":
            "baseline_paired_effects_long + R1 contrasts",
    },
    {
        "figure_id": "Figure 4",
        "filename": f4.name,
        "section":
            "6.4 Dynamic Refill Behaviour",
        "main_or_supplementary": "main",
        "importance": "10/10",
        "source":
            "382-trial dataset + dynamic_refill_summary + R1 contrasts",
    },
    {
        "figure_id": "Figure 5",
        "filename": f5.name,
        "section":
            "6.5 Mixed-Workload Service Retention",
        "main_or_supplementary": "main",
        "importance": "10/10",
        "source":
            "mixed_guarded_vanilla_comparisons_60 + R1 contrasts",
    },
    {
        "figure_id": "Figure 6",
        "filename": f6.name,
        "section":
            "6.6 Temporal Behaviour and Robustness",
        "main_or_supplementary": "main",
        "importance": "8.5/10",
        "source":
            "primary + generator-clean + VALID-only R1 estimates",
    },
    {
        "figure_id": "Figure S1",
        "filename": fs1.name,
        "section":
            "Supplementary; cited in 6.6",
        "main_or_supplementary": "supplementary",
        "importance": "7.5/10",
        "source":
            "pulse_trial_outcomes_15 + R1 pulse contrasts",
    },
    {
        "figure_id": "Figure S2",
        "filename": fs2.name,
        "section":
            "Supplementary; cited in 6.6",
        "main_or_supplementary": "supplementary",
        "importance": "7/10",
        "source":
            "byte-identical reuse of certified R1 reference-model figure",
    },
    {
        "figure_id": "Figure S3",
        "filename": fs3.name,
        "section":
            "Supplementary; cited in Methodology and Threats to Validity",
        "main_or_supplementary": "supplementary",
        "importance": "8/10",
        "source":
            "dynamic-refill rate_pps + generator_rate_pps + switch attack counter",
    },
]

figure_manifest = pd.DataFrame(
    figure_rows
)

figure_manifest.to_csv(
    OUT /
    "figure_manifest.csv",
    index=False,
)


# ============================================================
# TABLE MANIFEST
# ============================================================

table_manifest = pd.DataFrame(
    [
        {
            "table_id":
                "Table 3",
            "filename":
                "Table_3_R_Cost_Budget_Mapping_Manuscript.csv",
            "section":
                "6.2 Declared-Cost Correctness and Admission Boundary",
            "purpose":
                "Exact R-to-cost, budget demand, debit, retained balance, and decision mapping",
        },
        {
            "table_id":
                "Table 4",
            "filename":
                "Table_4_Principal_Registered_Effects.csv",
            "section":
                "6. Results and Discussion",
            "purpose":
                "Compact manuscript-critical registered effects from R1",
        },
    ]
)

table_manifest.to_csv(
    OUT /
    "table_manifest.csv",
    index=False,
)


# ============================================================
# RESULTS & DISCUSSION STRUCTURE MAP
# ============================================================

structure = """# Stage 3C4 Results and Discussion Structure

This document is a presentation derivative of the frozen Stage 3C-R1
evidence. It does not modify or supersede the frozen statistical
analysis.

## 6.1 Analysis Population and Evidence Coverage

Report:
- 382 primary-population trials.
- 279 VALID.
- 103 VALID_WITH_WARNING.
- 0 invalid/incomplete primary trials.
- 37 registered contrasts.
- 21 Holm-significant contrasts after the authorized R1 correction.

No large figure is required.

## 6.2 Declared-Cost Correctness and Admission Boundary

Insert:
- Table 3. Declared Cost, Budget Demand, Retained Balance and
  Full-Bucket Admission Across R.
- Figure 2. Declared Cost, Budget Depletion, and the R99/R100
  Admission Boundary.

Required interpretation:
- deterministic C(R)=1000(R+1);
- exact cost mapping across all 57 cost-sweep trials;
- R=99 exactly consumes a full 100,000-unit budget;
- R=100 exceeds the full bucket and is rejected without overdraft;
- R99-R100 effect = +100 percentage points, 95% CI [100,100],
  Holm p=.0625;
- p=.0625 reflects exact-test resolution with five paired blocks,
  not absence of the observed deterministic boundary.

## 6.3 Benign Baseline and Service Cost

Insert:
- Figure 3. Benign Guarded-versus-Vanilla Service Effects.

Required interpretation:
- zero legitimate-drop difference in evaluated ping/TCP/UDP
  baseline conditions;
- TCP receiver throughput median paired effect = -17.54 Mbps;
- Holm p=.013671875;
- retransmission effect remains non-significant after Holm adjustment;
- do not describe SemantiGuard as zero-overhead.

## 6.4 Dynamic Refill Behaviour

Insert:
- Figure 4. Dynamic Refill Effects Across Declared-Cost Levels.

Required interpretation:
- 120 independent trials;
- R={20,50,80};
- Zero/Low/Near/High refill regimes;
- all nine registered refill-vs-zero paired contrasts are
  Holm-significant after R1;
- mechanism response is strongly refill-dependent;
- do not interpret R as physical ALU work.

## 6.5 Mixed-Workload Service Retention

Insert:
- Figure 5. Mixed-Workload Legitimate TCP Service Retention.

Required interpretation:
- 60 guarded-versus-vanilla comparisons;
- approximately 69-70% TCP throughput retention;
- approximately 30-percentage-point service penalty;
- six retention-vs-100% registered contrasts are Holm-significant;
- this is a material deployment trade-off.

## 6.6 Temporal Behaviour and Robustness

Pulse:
- concise text in main paper;
- Figure S1 in supplementary material;
- no statistically established ordered gap effect;
- no self-healing claim.

Sensitivity:
- Figure 6 in main paper;
- primary, generator-clean and VALID-only populations;
- 74 sensitivity rows;
- 59 estimated;
- 15 suppressed;
- suppressed contrasts must be shown as not estimable, never as zero.

Reference model:
- Figure S2 supplementary.
- Canonical model has lower global error than the historical model,
  but agreement is heterogeneous and is not hardware validation.

Rate calibration:
- Figure S3 supplementary.
- distinguish requested 1,350 pps from achieved generator and
  switch-accounted rates.

## Table 4

Use Table 4 as a compact evidence table containing only the
manuscript-critical registered contrasts.

The complete 37-contrast R1 registry remains supporting evidence and
must not be replaced by this compact table.
"""

(
    OUT /
    "STAGE3C4_RESULTS_DISCUSSION_MAP.md"
).write_text(
    structure,
    encoding="utf-8",
)


# ============================================================
# WORKING RESULTS & DISCUSSION DOCX
# ============================================================

preview_paths = {}

for fig_path in [
    f2,
    f3,
    f4,
    f5,
    f6,
    fs1,
    fs3,
]:
    preview_paths[
        fig_path.name
    ] = make_preview(
        fig_path
    )

doc = Document()

section = doc.sections[0]

section.page_width = Mm(210)
section.page_height = Mm(297)

section.top_margin = Mm(30)
section.bottom_margin = Mm(30)
section.left_margin = Mm(30)
section.right_margin = Mm(30)

styles = doc.styles

styles["Normal"].font.name = (
    "Times New Roman"
)

styles["Normal"]._element.rPr.rFonts.set(
    qn("w:eastAsia"),
    "Times New Roman",
)

styles["Normal"].font.size = Pt(11)

add_heading(
    doc,
    "6. RESULTS AND DISCUSSION",
    level=1,
)

p = doc.add_paragraph()

r = p.add_run(
    "Stage 3C4 working derivative. "
    "All numerical statements in this document are anchored to the "
    "final Stage 3C-R1 authorization. The frozen R1 statistical "
    "packages remain unchanged."
)

set_doc_font(
    r,
    size=10,
    italic=True,
)

# ------------------------------------------------------------
# 6.1
# ------------------------------------------------------------

add_heading(
    doc,
    "6.1 Analysis Population and Evidence Coverage",
    level=2,
)

p = doc.add_paragraph()

r = p.add_run(
    "The Phase 9 production campaign contributed 382 eligible "
    "trial-level observations to the primary analysis. Of these, "
    "279 were classified VALID and 103 VALID_WITH_WARNING; no "
    "primary trial was invalid or incomplete. The frozen analysis "
    "contained 37 registered contrasts, of which 21 were "
    "Holm-significant after the authorized Stage 3B-R1 paired-test "
    "implementation correction."
)

set_doc_font(r)


# ------------------------------------------------------------
# 6.2
# ------------------------------------------------------------

add_heading(
    doc,
    "6.2 Declared-Cost Correctness and Admission Boundary",
    level=2,
)

p = doc.add_paragraph()

r = p.add_run(
    "Declared SALR cost followed C(R)=1000(R+1). The deterministic "
    "mapping was exact in all 57 cost-sweep trials. With "
    "Bmax=100,000, R=99 requests exactly the full budget, whereas "
    "R=100 requests 101,000 units and is rejected from a full "
    "bucket without creating a negative balance."
)

set_doc_font(r)

# Table 3
cap = doc.add_paragraph()
cap.alignment = WD_ALIGN_PARAGRAPH.CENTER

rr = cap.add_run(
    "Table 3. Declared cost, budget demand, retained balance, "
    "and full-bucket decision across tested R values."
)

set_doc_font(
    rr,
    size=9,
)

t = doc.add_table(
    rows=1,
    cols=6,
)

t.alignment = WD_TABLE_ALIGNMENT.CENTER
t.style = "Table Grid"

headers = [
    "R",
    "Cost",
    "% Bmax",
    "Debit",
    "Retained",
    "Decision",
]

for j, text in enumerate(
    headers
):
    cell = t.rows[0].cells[j]
    cell.text = text
    cell.vertical_alignment = (
        WD_CELL_VERTICAL_ALIGNMENT.CENTER
    )

    for paragraph in cell.paragraphs:
        paragraph.alignment = (
            WD_ALIGN_PARAGRAPH.CENTER
        )
        style_paragraph(
            paragraph,
            size=8,
            bold=True,
        )

for _, row in table3_manuscript.iterrows():
    cells = t.add_row().cells

    values = [
        str(int(row["R"])),
        f"{int(row['assigned_cost_units']):,}",
        f"{row['budget_demand_percent']:.0f}",
        f"{int(row['full_bucket_actual_debit_units']):,}",
        f"{int(row['full_bucket_retained_budget_units']):,}",
        row["full_bucket_decision"],
    ]

    for j, value in enumerate(
        values
    ):
        cells[j].text = value

        for paragraph in cells[j].paragraphs:
            paragraph.alignment = (
                WD_ALIGN_PARAGRAPH.CENTER
            )

            style_paragraph(
                paragraph,
                size=8,
            )

note = doc.add_paragraph()

rr = note.add_run(
    "Note. Individual R levels do not receive separate inferential "
    "p-values because assigned cost is deterministic. The registered "
    "R99-versus-R100 admission contrast was +100 percentage points "
    "(95% CI [100,100], Holm p=.0625)."
)

set_doc_font(
    rr,
    size=9,
    italic=True,
)

add_figure_to_doc(
    doc,
    preview_paths[f2.name],
    "Figure 2. Declared cost, budget depletion, and the "
    "R99/R100 admission boundary.",
)


# ------------------------------------------------------------
# 6.3
# ------------------------------------------------------------

add_heading(
    doc,
    "6.3 Benign Baseline and Service Cost",
    level=2,
)

p = doc.add_paragraph()

r = p.add_run(
    "No legitimate-drop difference was observed in the evaluated "
    "ping, TCP, or UDP baseline pairs. However, benign TCP service "
    "was not cost-free: the median guarded-minus-vanilla receiver "
    "throughput difference was -17.54 Mbps "
    "(Holm p=.013671875)."
)

set_doc_font(r)

add_figure_to_doc(
    doc,
    preview_paths[f3.name],
    "Figure 3. Benign guarded-versus-vanilla service effects.",
)


# ------------------------------------------------------------
# 6.4
# ------------------------------------------------------------

add_heading(
    doc,
    "6.4 Dynamic Refill Behaviour",
    level=2,
)

p = doc.add_paragraph()

r = p.add_run(
    "The dynamic-refill suite comprised 120 independent trials "
    "across R=20, 50, and 80 and four refill regimes. All nine "
    "registered Low/Near/High-versus-Zero paired contrasts were "
    "Holm-significant after the R1 correction, demonstrating strong "
    "dependence of admitted declared cost on the configured refill "
    "regime."
)

set_doc_font(r)

add_figure_to_doc(
    doc,
    preview_paths[f4.name],
    "Figure 4. Dynamic refill effects across declared-cost levels.",
)


# ------------------------------------------------------------
# 6.5
# ------------------------------------------------------------

add_heading(
    doc,
    "6.5 Mixed-Workload Service Retention",
    level=2,
)

p = doc.add_paragraph()

r = p.add_run(
    "Across 60 guarded-versus-vanilla mixed-workload comparisons, "
    "legitimate TCP throughput retention clustered around "
    "approximately 69-70% of matched vanilla throughput. The six "
    "registered retention-versus-100% contrasts were "
    "Holm-significant, indicating an approximately 30-percentage-"
    "point service penalty under the evaluated mixed conditions."
)

set_doc_font(r)

add_figure_to_doc(
    doc,
    preview_paths[f5.name],
    "Figure 5. Mixed-workload legitimate TCP throughput retention.",
)


# ------------------------------------------------------------
# 6.6
# ------------------------------------------------------------

add_heading(
    doc,
    "6.6 Temporal Behaviour and Robustness",
    level=2,
)

p = doc.add_paragraph()

r = p.add_run(
    "The pulse experiment did not establish a material ordered "
    "association between inter-burst gap and the registered "
    "post-gap recovery outcome; consequently, no self-healing claim "
    "is made. Population-sensitivity analysis contained 74 rows: "
    "59 estimable contrasts and 15 prespecified suppressions. "
    "Suppressed VALID-only contrasts are treated as not estimable, "
    "not as null effects."
)

set_doc_font(r)

add_figure_to_doc(
    doc,
    preview_paths[f6.name],
    "Figure 6. Robustness of key percentage-point effects across "
    "primary, generator-clean, and VALID-only populations.",
)

p = doc.add_paragraph()

r = p.add_run(
    "Supplementary Figure S1 presents the pulse observations; "
    "Figure S2 presents the reference-model sensitivity analysis; "
    "and Figure S3 distinguishes the configured 1,350-pps request "
    "from achieved generator and switch-accounted SALR rates."
)

set_doc_font(r)


# Table 4
cap = doc.add_paragraph()
cap.alignment = WD_ALIGN_PARAGRAPH.CENTER

rr = cap.add_run(
    "Table 4. Principal registered effects retained for the "
    "main manuscript."
)

set_doc_font(
    rr,
    size=9,
)

t4 = doc.add_table(
    rows=1,
    cols=7,
)

t4.alignment = WD_TABLE_ALIGNMENT.CENTER
t4.style = "Table Grid"

headers4 = [
    "Contrast",
    "Role",
    "n",
    "Estimate",
    "95% CI low",
    "95% CI high",
    "Holm p",
]

for j, text in enumerate(
    headers4
):
    cell = t4.rows[0].cells[j]
    cell.text = text

    for paragraph in cell.paragraphs:
        paragraph.alignment = (
            WD_ALIGN_PARAGRAPH.CENTER
        )

        style_paragraph(
            paragraph,
            size=7.5,
            bold=True,
        )

for _, row in table4.iterrows():
    cells = t4.add_row().cells

    values = [
        row["contrast_id"],
        row["role"],
        str(int(row["n_units"])),
        f"{float(row['estimate']):.3f}",
        f"{float(row['ci95_low']):.3f}",
        f"{float(row['ci95_high']):.3f}",
        (
            f"{float(row['p_holm']):.4f}"
            if not pd.isna(
                row["p_holm"]
            )
            else "NA"
        ),
    ]

    for j, value in enumerate(
        values
    ):
        cells[j].text = value

        for paragraph in cells[j].paragraphs:
            style_paragraph(
                paragraph,
                size=7.2,
            )

docx_path = (
    DOCDIR /
    "SemantiGuard_Phase9_Stage3C4_Results_and_Discussion_Working.docx"
)

doc.save(
    docx_path
)


# ============================================================
# VALIDATION
# ============================================================

tiff_files = sorted(
    FIGDIR.glob("*.tif")
)

assert len(tiff_files) == 9

figure_validation = []

for path in tiff_files:
    with Image.open(path) as im:

        assert im.format == "TIFF"

        dpi = im.info.get(
            "dpi"
        )

        assert dpi is not None

        assert abs(
            float(dpi[0]) - 600
        ) <= 1

        assert abs(
            float(dpi[1]) - 600
        ) <= 1

        compression = str(
            im.info.get(
                "compression"
            )
        ).lower()

        assert "lzw" in compression

        figure_validation.append(
            {
                "filename":
                    path.name,
                "dpi_x":
                    float(dpi[0]),
                "dpi_y":
                    float(dpi[1]),
                "compression":
                    compression,
                "sha256":
                    sha256(path),
                "width_px":
                    im.width,
                "height_px":
                    im.height,
            }
        )

pd.DataFrame(
    figure_validation
).to_csv(
    OUT /
    "figure_quality_validation.csv",
    index=False,
)

validation = {
    "schema_version": 1,
    "status": "PASS",
    "stage3c_r1_authorization_verified": True,
    "frozen_r1_modified": False,

    "primary_trials": 382,
    "registered_contrasts": 37,
    "holm_significant_total": 21,

    "main_figures": 6,
    "supplementary_figures": 3,
    "total_tiff_figures": 9,

    "main_manuscript_tables_created": 2,
    "working_results_discussion_docx_created": True,

    "mixed_comparisons_plotted": 60,
    "dynamic_refill_trials_plotted": 120,
    "pulse_trials_plotted": 15,

    "table3_R_levels": len(
        table3_full
    ),

    "table4_principal_contrasts": len(
        table4
    ),

    "all_tiff_600dpi_lzw": True,

    "reference_model_pixels_reused_from_r1": True,

    "new_inferential_analysis_performed": False,

    "pass": True,
}

(
    OUT /
    "stage3c4_asset_validation.json"
).write_text(
    json.dumps(
        validation,
        indent=2,
        sort_keys=True,
    ) + "\n",
    encoding="utf-8",
)


# ============================================================
# README
# ============================================================

readme = f"""SEMANTIGUARD STAGE 3C4 MANUSCRIPT ASSETS — VERSION 1

STATUS: PRESENTATION DERIVATIVE OF FINAL STAGE 3C-R1 EVIDENCE

Frozen R1 packages modified: NO
New inferential analysis performed: NO

AUTHORITATIVE INPUT COUNTS
- Primary trials: 382
- Registered contrasts: 37
- Holm-significant contrasts: 21
- Sensitivity rows: 74
- Mixed comparisons: 60

MAIN FIGURES
1. Figure_1_SemantiGuard_Architecture.tif
2. Figure_2_Declared_Cost_Budget_Threshold.tif
3. Figure_3_Benign_Service_Effects.tif
4. Figure_4_Dynamic_Refill.tif
5. Figure_5_Mixed_TCP_Retention.tif
6. Figure_6_Population_Sensitivity.tif

SUPPLEMENTARY FIGURES
S1. Figure_S1_Pulse_Recovery.tif
S2. Figure_S2_Reference_Model.tif
S3. Figure_S3_Rate_Calibration.tif

TABLES
- Table_3_R_Cost_Budget_Mapping_Manuscript.csv
- Table_3_R_Cost_Budget_Mapping_Full.csv
- Table_4_Principal_Registered_Effects.csv

WORKING DOCUMENT
- SemantiGuard_Phase9_Stage3C4_Results_and_Discussion_Working.docx

IMPORTANT
This package does not replace or rewrite the frozen Stage 3C-R1
analysis. It is a journal-presentation derivative for Stage 3C4.

R99/R100:
- effect = +100 percentage points
- 95% CI = [100,100]
- Holm p = .0625

Benign TCP:
- median guarded-minus-vanilla throughput effect = -17.54 Mbps
- Holm p = .013671875

Rate calibration used in Figure S3:
- configured request = 1350 pps
- achieved generator median = {generator_median:.3f} pps
- switch-accounted SALR median = {switch_median:.3f} pps
"""

(
    OUT /
    "README_STAGE3C4_ASSETS.txt"
).write_text(
    readme,
    encoding="utf-8",
)


# ============================================================
# PRESERVE GENERATOR
# ============================================================

try:
    shutil.copy2(
        Path(__file__).resolve(),
        GENERATOR_DIR /
        "phase9_stage3c4_f2_generate_assets.py",
    )
except Exception:
    pass


# ============================================================
# FILE MANIFEST + HASHES
# ============================================================

manifest_files = sorted(
    [
        p
        for p in OUT.rglob("*")
        if p.is_file()
    ]
)

with (
    OUT /
    "FILE_MANIFEST.txt"
).open(
    "w",
    encoding="utf-8",
) as f:
    for path in manifest_files:
        f.write(
            str(
                path.relative_to(
                    OUT
                )
            )
            +
            "\n"
        )

# Recompute after manifest creation.
hash_targets = sorted(
    [
        p
        for p in OUT.rglob("*")
        if (
            p.is_file()
            and
            p.name
            !=
            "stage3c4_asset_sha256.txt"
        )
    ]
)

with (
    OUT /
    "stage3c4_asset_sha256.txt"
).open(
    "w",
    encoding="utf-8",
) as f:
    for path in hash_targets:
        f.write(
            f"{sha256(path)}  "
            f"{path.relative_to(OUT)}\n"
        )


# ============================================================
# ARCHIVE + WINDOWS ZIP
# ============================================================

tar_path = Path(
    str(OUT) +
    ".tar.gz"
)

zip_path = Path(
    str(OUT) +
    ".zip"
)

for path in (
    tar_path,
    zip_path,
    Path(
        str(tar_path) +
        ".sha256"
    ),
    Path(
        str(zip_path) +
        ".sha256"
    ),
):
    if path.exists():
        path.unlink()

with tarfile.open(
    tar_path,
    "w:gz",
) as tf:
    tf.add(
        OUT,
        arcname=OUT.name,
    )

with zipfile.ZipFile(
    zip_path,
    "w",
    compression=zipfile.ZIP_DEFLATED,
) as zf:
    for path in sorted(
        OUT.rglob("*")
    ):
        if path.is_file():
            zf.write(
                path,
                arcname=str(
                    Path(
                        OUT.name
                    )
                    /
                    path.relative_to(
                        OUT
                    )
                ),
            )

Path(
    str(tar_path) +
    ".sha256"
).write_text(
    f"{sha256(tar_path)}  "
    f"{tar_path.name}\n",
    encoding="utf-8",
)

Path(
    str(zip_path) +
    ".sha256"
).write_text(
    f"{sha256(zip_path)}  "
    f"{zip_path.name}\n",
    encoding="utf-8",
)


# ============================================================
# FINAL SUMMARY
# ============================================================

print()
print("=" * 78)
print("STAGE 3C4-F2 ASSET GENERATION SUMMARY")
print("=" * 78)

print(
    "Main figures:",
    6,
)

print(
    "Supplementary figures:",
    3,
)

print(
    "Total 600-dpi LZW TIFFs:",
    len(tiff_files),
)

print(
    "R values in Table 3:",
    len(table3_full),
)

print(
    "Principal contrasts in Table 4:",
    len(table4),
)

print(
    "Dynamic-refill trial points:",
    len(dyn),
)

print(
    "Mixed comparisons plotted:",
    len(mixed60),
)

print(
    "Pulse trials plotted:",
    len(pulse),
)

print(
    "Rate calibration trials:",
    len(rate),
)

print(
    "Achieved generator median pps:",
    round(
        generator_median,
        3,
    ),
)

print(
    "Switch-accounted median pps:",
    round(
        switch_median,
        3,
    ),
)

print(
    "Working Results & Discussion DOCX:",
    docx_path,
)

print(
    "ZIP:",
    zip_path,
)

print(
    "Frozen R1 packages modified: NO"
)

print(
    "New inferential analysis performed: NO"
)

print()
print(
    "PHASE 9 STAGE 3C4-F2 MANUSCRIPT ASSETS: PASS"
)
