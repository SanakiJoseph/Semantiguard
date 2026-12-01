#!/usr/bin/env bash
set -Eeuo pipefail

cd "$HOME/SemantiGuard/semantiguard_experiment_v2"
source .venv/bin/activate

SAP="$PWD/results/phase9/analysis/stage3a2b_statistical_analysis_plan"
PRIMARY="$PWD/results/phase9/analysis/stage3b1_primary_analysis"
SENS="$PWD/results/phase9/analysis/stage3b2_sensitivity_analysis"
TABLES="$PWD/results/phase9/analysis/stage3c1_manuscript_extraction"
FIGURES="$PWD/results/phase9/analysis/stage3c2_manuscript_figures"

PLAN="$SAP/FROZEN_STATISTICAL_ANALYSIS_PLAN.json"

PRIMARY_RESULTS="$PRIMARY/frozen_contrast_results.csv"
PRIMARY_VALIDATION="$PRIMARY/stage3b1_analysis_validation.json"

COST="$PRIMARY/cost_sweep_summary.csv"
COST_VALIDATION="$PRIMARY/cost_sweep_validation.json"
THRESHOLD="$PRIMARY/threshold_summary.csv"
DYNAMIC="$PRIMARY/dynamic_refill_summary.csv"
DYNAMIC_OMNIBUS="$PRIMARY/dynamic_refill_omnibus.csv"
PULSE="$PRIMARY/pulse_recovery_summary.csv"
PULSE_OMNIBUS="$PRIMARY/pulse_recovery_secondary_omnibus.csv"
MIXED="$PRIMARY/mixed_workload_summary.csv"
MIXED_OMNIBUS="$PRIMARY/mixed_workload_secondary_omnibus.csv"

SENS_RESULTS="$SENS/population_sensitivity_contrast_results.csv"
SENS_COMPARISON="$SENS/sensitivity_vs_primary_comparison.csv"
SENS_SUMMARY="$SENS/population_sensitivity_summary.csv"
SENS_VALIDATION="$SENS/stage3b2_analysis_validation.json"
REFERENCE="$SENS/reference_model_sensitivity_summary.json"
REFERENCE_CONDITION="$SENS/reference_model_sensitivity_by_condition.csv"

APA_DOCX="$TABLES/SemantiGuard_Phase9_APA_Tables.docx"
TABLE_MANIFEST="$TABLES/apa_table_manifest.csv"
TABLE_VALIDATION="$TABLES/stage3c1_extraction_validation.json"

FIGURE_MANIFEST="$FIGURES/manuscript_figure_manifest.csv"
FIGURE_VALIDATION="$FIGURES/stage3c2_figure_validation.json"

OUT="$PWD/results/phase9/analysis/stage3c3_manuscript_results"

echo "============================================================"
echo "PHASE 9 STAGE 3C3 — MANUSCRIPT-READY RESULTS EXTRACTION"
echo "============================================================"

for required in \
  "$PLAN" \
  "$PRIMARY_RESULTS" \
  "$PRIMARY_VALIDATION" \
  "$COST" \
  "$COST_VALIDATION" \
  "$THRESHOLD" \
  "$DYNAMIC" \
  "$DYNAMIC_OMNIBUS" \
  "$PULSE" \
  "$PULSE_OMNIBUS" \
  "$MIXED" \
  "$MIXED_OMNIBUS" \
  "$SENS_RESULTS" \
  "$SENS_COMPARISON" \
  "$SENS_SUMMARY" \
  "$SENS_VALIDATION" \
  "$REFERENCE" \
  "$REFERENCE_CONDITION" \
  "$APA_DOCX" \
  "$TABLE_MANIFEST" \
  "$TABLE_VALIDATION" \
  "$FIGURE_MANIFEST" \
  "$FIGURE_VALIDATION" \
  "$SAP/stage3a2b_plan_sha256.txt" \
  "$PRIMARY/stage3b1_analysis_sha256.txt" \
  "$SENS/stage3b2_analysis_sha256.txt" \
  "$TABLES/stage3c1_extraction_sha256.txt" \
  "$FIGURES/stage3c2_figure_sha256.txt" \
  "${FIGURES}.tar.gz" \
  "${FIGURES}.tar.gz.sha256"
do
    if [[ ! -s "$required" ]]; then
        echo "ERROR: missing or empty required input:"
        echo "$required"
        echo
        echo "Stage 3C3 will not run until Stage 3C2 is complete."
        exit 10
    fi
done

echo
echo "Checking document dependency..."

python3 - <<'PY'
import docx
print("python-docx:", docx.__version__)
print("DOCUMENT DEPENDENCY: PRESENT")
PY

echo
echo "Verifying all frozen upstream stages..."

(
  cd "$SAP"
  sha256sum -c \
    stage3a2b_plan_sha256.txt
)

(
  cd "$PRIMARY"
  sha256sum -c \
    stage3b1_analysis_sha256.txt
)

(
  cd "$SENS"
  sha256sum -c \
    stage3b2_analysis_sha256.txt
)

(
  cd "$TABLES"
  sha256sum -c \
    stage3c1_extraction_sha256.txt
)

(
  cd "$FIGURES"
  sha256sum -c \
    stage3c2_figure_sha256.txt
)

sha256sum -c \
  "${FIGURES}.tar.gz.sha256"

rm -rf "$OUT"

mkdir -p \
  "$OUT/source_extracts"

cat > "$OUT/build_phase9_manuscript_results.py" <<'PY'
#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import math
import re
import shutil
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt


ALPHA = 0.05


def read_csv(
    path: Path,
) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(
        newline="",
        encoding="utf-8",
    ) as handle:
        reader = csv.DictReader(handle)
        return (
            list(reader.fieldnames or []),
            list(reader),
        )


def write_csv(
    path: Path,
    fields: list[str],
    rows: Iterable[dict[str, Any]],
) -> None:
    with path.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=fields,
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(rows)


def numeric(
    value: Any,
) -> float | None:
    if value in {
        None,
        "",
    }:
        return None

    try:
        parsed = float(value)
    except (
        TypeError,
        ValueError,
    ):
        return None

    if not math.isfinite(parsed):
        return None

    return parsed


def integer(
    value: Any,
) -> int:
    return int(
        round(
            float(value)
        )
    )


def fmt(
    value: Any,
    digits: int = 2,
) -> str:
    parsed = numeric(value)

    if parsed is None:
        return "NA"

    if abs(parsed) < 0.0005:
        parsed = 0.0

    return f"{parsed:.{digits}f}"


def fmt_percent(
    value: Any,
    digits: int = 2,
) -> str:
    return f"{fmt(value, digits)}%"


def fmt_pp(
    value: Any,
    digits: int = 2,
) -> str:
    return (
        f"{fmt(value, digits)} "
        "percentage points"
    )


def fmt_ci(
    low: Any,
    high: Any,
    digits: int = 2,
) -> str:
    low_value = numeric(low)
    high_value = numeric(high)

    if (
        low_value is None
        or high_value is None
    ):
        return "95% CI not estimated"

    return (
        "95% CI ["
        f"{low_value:.{digits}f}, "
        f"{high_value:.{digits}f}]"
    )


def fmt_p(
    value: Any,
) -> str:
    parsed = numeric(value)

    if parsed is None:
        return "p not estimated"

    if parsed < 0.001:
        return "p < .001"

    rendered = f"{parsed:.3f}"

    if rendered.startswith("0"):
        rendered = rendered[1:]

    return f"p = {rendered}"


def significant(
    value: Any,
) -> bool:
    parsed = numeric(value)

    return (
        parsed is not None
        and parsed < ALPHA
    )


def direction_word(
    value: Any,
) -> str:
    parsed = numeric(value)

    if parsed is None:
        return "undefined"

    if parsed > 0:
        return "positive"

    if parsed < 0:
        return "negative"

    return "zero"


def relation_word(
    value: Any,
    *,
    positive: str = "higher",
    negative: str = "lower",
) -> str:
    parsed = numeric(value)

    if parsed is None:
        return "different"

    if parsed > 0:
        return positive

    if parsed < 0:
        return negative

    return "the same as"


def clean_regime(
    value: Any,
) -> str:
    return (
        str(value)
        .replace("_", " ")
        .strip()
        .title()
    )


def set_run_font(
    run,
    *,
    size: float = 12,
    bold: bool | None = None,
    italic: bool | None = None,
) -> None:
    run.font.name = (
        "Times New Roman"
    )

    run.font.size = Pt(
        size
    )

    properties = (
        run._element.get_or_add_rPr()
    )

    fonts = properties.rFonts

    if fonts is None:
        fonts = OxmlElement(
            "w:rFonts"
        )

        properties.append(
            fonts
        )

    for key in (
        "w:ascii",
        "w:hAnsi",
        "w:eastAsia",
    ):
        fonts.set(
            qn(key),
            "Times New Roman",
        )

    if bold is not None:
        run.bold = bold

    if italic is not None:
        run.italic = italic


def configure_doc(
    document: Document,
) -> None:
    normal = document.styles[
        "Normal"
    ]

    normal.font.name = (
        "Times New Roman"
    )

    normal.font.size = Pt(
        12
    )

    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.space_after = Pt(
        6
    )

    for section in document.sections:
        section.top_margin = (
            section.bottom_margin
        ) = Pt(72)

        section.left_margin = (
            section.right_margin
        ) = Pt(72)


def add_heading(
    document: Document,
    text: str,
    level: int,
) -> None:
    paragraph = document.add_paragraph()

    paragraph.style = document.styles[
        f"Heading {level}"
    ]

    run = paragraph.add_run(
        text
    )

    set_run_font(
        run,
        size=12,
        bold=True,
    )


def add_body(
    document: Document,
    text: str,
) -> None:
    paragraph = document.add_paragraph()

    paragraph.alignment = (
        WD_ALIGN_PARAGRAPH.JUSTIFY
    )

    paragraph.paragraph_format.line_spacing = 1.5

    run = paragraph.add_run(
        text
    )

    set_run_font(
        run,
        size=12,
    )


def add_italicized_caption(
    document: Document,
    label: str,
    title: str,
) -> None:
    paragraph = document.add_paragraph()

    first = paragraph.add_run(
        label
    )

    set_run_font(
        first,
        size=11,
        bold=True,
    )

    second_paragraph = (
        document.add_paragraph()
    )

    second = second_paragraph.add_run(
        title
    )

    set_run_font(
        second,
        size=11,
        italic=True,
    )


def primary_sentence(
    row: dict[str, str],
) -> str:
    estimate = numeric(
        row["estimate"]
    )

    ci_text = fmt_ci(
        row["ci95_low"],
        row["ci95_high"],
    )

    p_text = fmt_p(
        row["p_holm"]
    )

    return (
        f"{row['comparison']} yielded an estimated effect of "
        f"{fmt(estimate)} ({ci_text}; Holm-adjusted {p_text})."
    )


def copy_sources(
    source_dir: Path,
    sources: dict[str, Path],
) -> None:
    for label, path in sources.items():
        destination = (
            source_dir /
            f"{label}__{path.name}"
        )

        shutil.copy2(
            path,
            destination,
        )


def main() -> int:
    if len(sys.argv) != 6:
        raise SystemExit(
            "Usage: build_phase9_manuscript_results.py "
            "<primary_dir> <sensitivity_dir> "
            "<tables_dir> <figures_dir> <output_dir>"
        )

    primary_dir = Path(
        sys.argv[1]
    ).resolve()

    sensitivity_dir = Path(
        sys.argv[2]
    ).resolve()

    tables_dir = Path(
        sys.argv[3]
    ).resolve()

    figures_dir = Path(
        sys.argv[4]
    ).resolve()

    output_dir = Path(
        sys.argv[5]
    ).resolve()

    output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    source_dir = (
        output_dir /
        "source_extracts"
    )

    source_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    primary_validation = json.loads(
        (
            primary_dir /
            "stage3b1_analysis_validation.json"
        ).read_text(
            encoding="utf-8"
        )
    )

    sensitivity_validation = json.loads(
        (
            sensitivity_dir /
            "stage3b2_analysis_validation.json"
        ).read_text(
            encoding="utf-8"
        )
    )

    table_validation = json.loads(
        (
            tables_dir /
            "stage3c1_extraction_validation.json"
        ).read_text(
            encoding="utf-8"
        )
    )

    figure_validation = json.loads(
        (
            figures_dir /
            "stage3c2_figure_validation.json"
        ).read_text(
            encoding="utf-8"
        )
    )

    assert (
        primary_validation[
            "pass"
        ]
        is True
    )

    assert (
        sensitivity_validation[
            "pass"
        ]
        is True
    )

    assert (
        table_validation[
            "pass"
        ]
        is True
    )

    assert (
        figure_validation[
            "pass"
        ]
        is True
    )

    assert (
        primary_validation[
            "primary_population_trials"
        ]
        == 382
    )

    assert (
        primary_validation[
            "generated_registered_contrasts"
        ]
        == 37
    )

    assert (
        sensitivity_validation[
            "valid_only_trials"
        ]
        == 279
    )

    assert (
        sensitivity_validation[
            "generator_clean_trials"
        ]
        == 379
    )

    assert (
        sensitivity_validation[
            "reference_model_flagged_trials"
        ]
        == 102
    )

    assert (
        table_validation[
            "apa_tables"
        ]
        == 7
    )

    assert (
        figure_validation[
            "generated_figures"
        ]
        == 5
    )

    # -------------------------------------------------
    # Load primary sources.
    # -------------------------------------------------

    _, primary = read_csv(
        primary_dir /
        "frozen_contrast_results.csv"
    )

    _, cost = read_csv(
        primary_dir /
        "cost_sweep_summary.csv"
    )

    cost_validation = json.loads(
        (
            primary_dir /
            "cost_sweep_validation.json"
        ).read_text(
            encoding="utf-8"
        )
    )

    _, threshold = read_csv(
        primary_dir /
        "threshold_summary.csv"
    )

    _, dynamic = read_csv(
        primary_dir /
        "dynamic_refill_summary.csv"
    )

    _, dynamic_omnibus = read_csv(
        primary_dir /
        "dynamic_refill_omnibus.csv"
    )

    _, pulse = read_csv(
        primary_dir /
        "pulse_recovery_summary.csv"
    )

    _, pulse_omnibus = read_csv(
        primary_dir /
        "pulse_recovery_secondary_omnibus.csv"
    )

    _, mixed = read_csv(
        primary_dir /
        "mixed_workload_summary.csv"
    )

    _, mixed_omnibus = read_csv(
        primary_dir /
        "mixed_workload_secondary_omnibus.csv"
    )

    _, sensitivity = read_csv(
        sensitivity_dir /
        "population_sensitivity_contrast_results.csv"
    )

    _, sensitivity_comparison = read_csv(
        sensitivity_dir /
        "sensitivity_vs_primary_comparison.csv"
    )

    _, sensitivity_summary = read_csv(
        sensitivity_dir /
        "population_sensitivity_summary.csv"
    )

    reference = json.loads(
        (
            sensitivity_dir /
            "reference_model_sensitivity_summary.json"
        ).read_text(
            encoding="utf-8"
        )
    )

    _, reference_conditions = read_csv(
        sensitivity_dir /
        "reference_model_sensitivity_by_condition.csv"
    )

    _, table_manifest = read_csv(
        tables_dir /
        "apa_table_manifest.csv"
    )

    _, figure_manifest = read_csv(
        figures_dir /
        "manuscript_figure_manifest.csv"
    )

    assert len(primary) == 37
    assert len(cost) == 19
    assert len(threshold) == 8
    assert len(dynamic) == 12
    assert len(pulse) == 3
    assert len(mixed) == 6
    assert len(sensitivity) == 74
    assert len(table_manifest) == 7
    assert len(figure_manifest) == 5

    primary_by_id = {
        row["contrast_id"]: row
        for row in primary
    }

    # -------------------------------------------------
    # Build Results subsections.
    # -------------------------------------------------

    sections: list[
        tuple[str, list[str]]
    ] = []

    # 3.1
    sections.append(
        (
            "3.1 Analysis Population and Result Coverage",
            [
                (
                    "The primary analysis included all 382 eligible "
                    "Phase 9 trials. The frozen design comprised 57 "
                    "cost-sweep trials, 40 threshold trials, 60 benign "
                    "baseline trials, 120 dynamic-refill trials, 15 "
                    "pulse-recovery trials, and 90 mixed-workload "
                    "trials. All 37 registered primary-analysis "
                    "contrasts were estimable and were evaluated using "
                    "the prespecified trial-, repetition-, or pair-level "
                    "analysis units (Table 1)."
                ),
                (
                    "For the pulse-recovery suite, the 15 trials yielded "
                    "135 post-gap burst windows. All 135 windows had exact "
                    "100-packet accounting, invariant admitted/dropped "
                    "composition, and a unique deterministic event-aligned "
                    "telemetry pair. The nine post-gap bursts in each trial "
                    "were summarized before between-trial inference."
                ),
            ],
        )
    )

    # 3.2 baselines
    baseline_primary = [
        row
        for row in primary
        if (
            row["suite"] == "baselines"
            and row["role"] == "primary"
        )
    ]

    baseline_secondary = [
        row
        for row in primary
        if (
            row["suite"] == "baselines"
            and row["role"] == "secondary"
        )
    ]

    paragraphs = [
        (
            "Benign overhead and false-drop behaviour were assessed in "
            "30 guarded-versus-vanilla repetition-matched blocks across "
            "TCP, UDP, and ping traffic (Table 2)."
        )
    ]

    for row in sorted(
        baseline_primary,
        key=lambda item: item[
            "contrast_id"
        ],
    ):
        estimate = numeric(
            row["estimate"]
        )

        paragraphs.append(
            (
                f"For {row['comparison']}, the guarded-minus-vanilla "
                f"median difference was {fmt_pp(estimate)} "
                f"({fmt_ci(row['ci95_low'], row['ci95_high'])}; "
                f"Holm-adjusted {fmt_p(row['p_holm'])})."
            )
        )

    significant_secondary = [
        row
        for row in baseline_secondary
        if significant(
            row["p_holm"]
        )
    ]

    if significant_secondary:
        secondary_text = []

        for row in sorted(
            significant_secondary,
            key=lambda item: item[
                "contrast_id"
            ],
        ):
            secondary_text.append(
                (
                    f"{row['comparison']}: "
                    f"{fmt(row['estimate'])}, "
                    f"{fmt_ci(row['ci95_low'], row['ci95_high'])}, "
                    f"Holm-adjusted {fmt_p(row['p_holm'])}"
                )
            )

        paragraphs.append(
            (
                "Among the registered secondary benign-performance "
                "outcomes, the contrasts remaining statistically "
                "significant after Holm adjustment were "
                + "; ".join(
                    secondary_text
                )
                + "."
            )
        )
    else:
        paragraphs.append(
            (
                "None of the registered secondary benign-performance "
                "contrasts remained statistically significant after "
                "Holm adjustment."
            )
        )

    sections.append(
        (
            "3.2 Benign Baseline Performance",
            paragraphs,
        )
    )

    # 3.3 cost + threshold
    base_cost = numeric(
        cost_validation[
            "inferred_base_cost"
        ]
    )

    threshold_boundary = primary_by_id[
        "THRESHOLD_R099_VS_R100"
    ]

    threshold_rows = sorted(
        threshold,
        key=lambda row: numeric(
            row["R"]
        ),
    )

    threshold_min = threshold_rows[0]
    threshold_max = threshold_rows[-1]

    paragraphs = [
        (
            "The declared-cost sweep reproduced the prespecified linear "
            f"cost identity exactly across all 57 trials and 19 R levels, "
            f"with an inferred base cost of {fmt(base_cost, 0)} and "
            "strictly monotonic declared cost as R increased (Table 3; "
            "Figure 1A)."
        ),
        (
            "Across the threshold series, median SALR admission was "
            f"{fmt_percent(threshold_min['median_admission_percent'])} "
            f"at R = {integer(threshold_min['R'])} and "
            f"{fmt_percent(threshold_max['median_admission_percent'])} "
            f"at R = {integer(threshold_max['R'])}. The prespecified "
            "R = 99 versus R = 100 boundary contrast produced a paired "
            f"median difference of {fmt_pp(threshold_boundary['estimate'])} "
            f"({fmt_ci(threshold_boundary['ci95_low'], threshold_boundary['ci95_high'])}; "
            f"Holm-adjusted {fmt_p(threshold_boundary['p_holm'])}) "
            "(Table 3; Figure 1B)."
        ),
    ]

    sections.append(
        (
            "3.3 Declared-Cost Response and Admission Threshold",
            paragraphs,
        )
    )

    # 3.4 dynamic
    dynamic_by_r = defaultdict(list)

    for row in dynamic:
        dynamic_by_r[
            integer(
                row["R"]
            )
        ].append(row)

    paragraphs = [
        (
            "Dynamic-refill behaviour was evaluated across 12 "
            "R-by-refill cells with 10 repeated trials per cell "
            "(Table 4; Figure 2)."
        )
    ]

    for r_value in sorted(
        dynamic_by_r
    ):
        ordered = sorted(
            dynamic_by_r[r_value],
            key=lambda row: {
                "zero": 0,
                "low": 1,
                "near": 2,
                "high": 3,
            }.get(
                row[
                    "refill_regime"
                ],
                99,
            ),
        )

        cell_values = ", ".join(
            (
                f"{clean_regime(row['refill_regime'])} "
                f"{fmt_percent(row['median_drop_percent'])}"
            )
            for row in ordered
        )

        paragraphs.append(
            (
                f"At R = {r_value}, median SALR drop percentages were "
                f"{cell_values}."
            )
        )

    dynamic_contrasts = [
        row
        for row in primary
        if row["suite"]
        == "dynamic_refill"
    ]

    for row in sorted(
        dynamic_contrasts,
        key=lambda item: item[
            "contrast_id"
        ],
    ):
        paragraphs.append(
            (
                f"{row['comparison']} had a paired median difference of "
                f"{fmt_pp(row['estimate'])} "
                f"({fmt_ci(row['ci95_low'], row['ci95_high'])}; "
                f"Holm-adjusted {fmt_p(row['p_holm'])})."
            )
        )

    omnibus_texts = []

    for row in sorted(
        dynamic_omnibus,
        key=lambda item: numeric(
            item["R"]
        ),
    ):
        omnibus_texts.append(
            (
                f"R = {integer(row['R'])}: "
                f"Friedman statistic = {fmt(row['statistic'], 3)}, "
                f"{fmt_p(row['p_permutation'])}"
            )
        )

    if omnibus_texts:
        paragraphs.append(
            (
                "The prespecified within-R repeated-measures omnibus "
                "analyses yielded "
                + "; ".join(
                    omnibus_texts
                )
                + "."
            )
        )

    sections.append(
        (
            "3.4 Dynamic-Refill Behaviour",
            paragraphs,
        )
    )

    # 3.5 pulse
    pulse_sorted = sorted(
        pulse,
        key=lambda row: numeric(
            row["gap_seconds"]
        ),
    )

    trend = primary_by_id[
        "PULSE_ORDERED_GAP_TREND"
    ]

    paragraphs = [
        (
            "Pulse recovery was assessed at configured inter-burst gaps "
            "of 0.1, 0.5, and 2.0 s, with five independent trials at each "
            "gap. Trial-level outcomes were the medians of the nine "
            "event-aligned post-gap burst admission percentages "
            "(Table 5; Figure 3)."
        )
    ]

    for row in pulse_sorted:
        paragraphs.append(
            (
                f"At a {fmt(row['gap_seconds'], 1)}-s gap, the median "
                "trial-level post-gap admission was "
                f"{fmt_percent(row['median_trial_post_gap_admission_percent'])} "
                f"({fmt_ci(row['ci95_low'], row['ci95_high'])})."
            )
        )

    paragraphs.append(
        (
            "The registered ordered-gap analysis yielded Spearman "
            f"rho = {fmt(trend['estimate'], 3)} "
            f"({fmt_ci(trend['ci95_low'], trend['ci95_high'], 3)}; "
            f"Holm-adjusted {fmt_p(trend['p_holm'])})."
        )
    )

    pulse_pairwise_ids = [
        "PULSE_GAP_0P1_VS_0P5",
        "PULSE_GAP_0P1_VS_2P0",
        "PULSE_GAP_0P5_VS_2P0",
    ]

    for contrast_id in pulse_pairwise_ids:
        row = primary_by_id[
            contrast_id
        ]

        paragraphs.append(
            (
                f"{row['comparison']} yielded a median difference of "
                f"{fmt_pp(row['estimate'])} "
                f"({fmt_ci(row['ci95_low'], row['ci95_high'])}; "
                f"Holm-adjusted {fmt_p(row['p_holm'])})."
            )
        )

    if pulse_omnibus:
        row = pulse_omnibus[0]

        paragraphs.append(
            (
                "The registered secondary three-group omnibus analysis "
                f"gave H = {fmt(row['statistic'], 3)} "
                f"({fmt_p(row['p_permutation'])})."
            )
        )

    sections.append(
        (
            "3.5 Event-Aligned Pulse Recovery",
            paragraphs,
        )
    )

    # 3.6 mixed
    mixed_sorted = sorted(
        mixed,
        key=lambda row: (
            numeric(
                row["R"]
            ),
            row[
                "refill_regime"
            ],
        ),
    )

    paragraphs = [
        (
            "The mixed-workload suite comprised 30 shared-reference "
            "groups. Twenty groups contained one vanilla and one guarded "
            "trial, whereas ten groups contained one vanilla and four "
            "guarded treatment trials. Consequently, the 90 mixed trials "
            "yielded 60 guarded-versus-vanilla comparisons. Comparisons "
            "sharing the same vanilla reference were retained under a "
            "common pair_id and were not treated as fully independent "
            "observations during inferential analysis (Table 6; Figure 4)."
        )
    ]

    for row in mixed_sorted:
        r_value = integer(
            row["R"]
        )

        regime = clean_regime(
            row[
                "refill_regime"
            ]
        )

        contrast_id = (
            f"MIX_R{r_value:03d}_"
            f"{row['refill_regime'].upper()}_"
            "VS_100PCT"
        )

        contrast = primary_by_id[
            contrast_id
        ]

        paragraphs.append(
            (
                f"At R = {r_value} under the {regime} refill condition, "
                "median TCP throughput retention was "
                f"{fmt_percent(row['median_retention_percent'])} "
                f"({fmt_ci(row['ci95_low'], row['ci95_high'])}). "
                "The median deviation from the 100% vanilla reference "
                f"was {fmt_pp(contrast['estimate'])} "
                f"(Holm-adjusted {fmt_p(contrast['p_holm'])})."
            )
        )

    mixed_secondary = [
        row
        for row in primary
        if (
            row["suite"] == "mixed"
            and row["role"]
            == "secondary"
        )
    ]

    significant_mixed_secondary = [
        row
        for row in mixed_secondary
        if significant(
            row["p_holm"]
        )
    ]

    if significant_mixed_secondary:
        statements = []

        for row in sorted(
            significant_mixed_secondary,
            key=lambda item: item[
                "contrast_id"
            ],
        ):
            statements.append(
                (
                    f"{row['comparison']} "
                    f"({fmt(row['estimate'])}; "
                    f"Holm-adjusted {fmt_p(row['p_holm'])})"
                )
            )

        paragraphs.append(
            (
                "Secondary mixed-workload contrasts remaining "
                "significant after Holm adjustment were "
                + "; ".join(
                    statements
                )
                + "."
            )
        )
    else:
        paragraphs.append(
            (
                "No registered secondary mixed-workload contrast "
                "remained statistically significant after Holm adjustment."
            )
        )

    sections.append(
        (
            "3.6 Mixed-Workload Throughput Retention",
            paragraphs,
        )
    )

    # 3.7 sensitivity
    summary_by_population = {
        row[
            "analysis_population"
        ]: row
        for row in sensitivity_summary
    }

    valid_summary = summary_by_population[
        "SENSITIVITY_VALID_ONLY"
    ]

    clean_summary = summary_by_population[
        "SENSITIVITY_GENERATOR_CLEAN"
    ]

    paragraphs = [
        (
            "Prespecified sensitivity analyses were conducted in the "
            "279-trial VALID-only population and the 379-trial "
            "generator-clean population (Table 7)."
        ),
        (
            "Within the VALID-only population, "
            f"{integer(valid_summary['estimated_contrasts'])} of 37 "
            "registered contrasts were estimable and "
            f"{integer(valid_summary['suppressed_contrasts'])} were "
            "suppressed because fewer than five independent trials, "
            "pairs, or blocks remained. The suppressed contrasts were "
            "not imputed."
        ),
        (
            "Within the generator-clean population, all "
            f"{integer(clean_summary['estimated_contrasts'])} registered "
            "contrasts were estimable, with "
            f"{integer(clean_summary['suppressed_contrasts'])} "
            "suppressions."
        ),
    ]

    for summary, label in (
        (
            valid_summary,
            "VALID-only",
        ),
        (
            clean_summary,
            "generator-clean",
        ),
    ):
        paragraphs.append(
            (
                f"For the {label} analysis, "
                f"{integer(summary['direction_stable_contrasts'])} "
                "estimable contrasts retained the same effect direction "
                "as the primary analysis and "
                f"{integer(summary['holm_significance_stable_contrasts'])} "
                "retained the same Holm-adjusted significance status."
            )
        )

    criteria = reference[
        "scientific_criteria"
    ]

    paragraphs.extend(
        [
            (
                "The PCAP-driven reference-model sensitivity analysis "
                "included all 102 trials prespecified for nonzero-refill "
                "model comparison and generated 204 predictions across "
                "canonical and historical refill semantics "
                "(Table 7; Figure S1)."
            ),
            (
                "The canonical model had a global mean absolute admission "
                "error of "
                f"{fmt(criteria['canonical_global_mae_pp'], 3)} percentage "
                "points, compared with "
                f"{fmt(criteria['historical_global_mae_pp'], 3)} "
                "percentage points for the historical implementation. "
                f"Canonical error was therefore "
                f"{fmt(criteria['historical_global_mae_pp'] - criteria['canonical_global_mae_pp'] if isinstance(criteria['historical_global_mae_pp'], (int, float)) and isinstance(criteria['canonical_global_mae_pp'], (int, float)) else None, 3)} "
                "percentage points lower on this global MAE measure."
            ),
            (
                "However, PCAP and switch packet counts were not exactly "
                "matched in every flagged trial, and the prespecified "
                "confirmatory reference-model criterion did not pass in "
                "every trial. These observations are reported as "
                "sensitivity findings; BMv2 switch counters remained the "
                "primary outcome source."
            ),
        ]
    )

    sections.append(
        (
            "3.7 Sensitivity and Reference-Model Analyses",
            paragraphs,
        )
    )

    # -------------------------------------------------
    # Complete registered-contrast audit prose.
    # -------------------------------------------------

    complete_contrast_lines = [
        "# Complete Registered-Contrast Results",
        "",
        (
            "This file contains one traceable result statement for each "
            "of the 37 frozen Stage 3B1 registered contrasts."
        ),
        "",
    ]

    sentence_registry: list[
        dict[str, Any]
    ] = []

    sentence_number = 0

    for section_title, paragraphs in sections:
        for paragraph_number, text in enumerate(
            paragraphs,
            start=1,
        ):
            sentence_number += 1

            sentence_registry.append(
                {
                    "statement_id": (
                        f"RESULTS_{sentence_number:03d}"
                    ),
                    "section": section_title,
                    "paragraph": (
                        paragraph_number
                    ),
                    "statement_text": (
                        text
                    ),
                    "source_class": (
                        "validated aggregate result"
                    ),
                    "new_inference": 0,
                }
            )

    for row in sorted(
        primary,
        key=lambda item: (
            item["suite"],
            item["role"],
            item["contrast_id"],
        ),
    ):
        statement = (
            f"{row['contrast_id']}: "
            + primary_sentence(
                row
            )
        )

        complete_contrast_lines.append(
            f"- {statement}"
        )

    (
        output_dir /
        "COMPLETE_REGISTERED_CONTRAST_RESULTS.md"
    ).write_text(
        "\n".join(
            complete_contrast_lines
        ) + "\n",
        encoding="utf-8",
    )

    write_csv(
        output_dir /
        "manuscript_results_statement_registry.csv",
        [
            "statement_id",
            "section",
            "paragraph",
            "statement_text",
            "source_class",
            "new_inference",
        ],
        sentence_registry,
    )

    # -------------------------------------------------
    # Sensitivity suppression registry.
    # -------------------------------------------------

    suppressed = [
        row
        for row in sensitivity
        if row["status"]
        == "SUPPRESSED"
    ]

    assert len(suppressed) == 15

    write_csv(
        output_dir /
        "suppressed_sensitivity_contrasts_15.csv",
        [
            "analysis_population",
            "contrast_id",
            "suite",
            "role",
            "n_units",
            "suppression_reason",
        ],
        suppressed,
    )

    # -------------------------------------------------
    # Table/figure callout registry.
    # -------------------------------------------------

    callouts = [
        {
            "results_section": "3.1",
            "table_callout": "Table 1",
            "figure_callout": "",
            "purpose": (
                "Experimental design and inferential units"
            ),
        },
        {
            "results_section": "3.2",
            "table_callout": "Table 2",
            "figure_callout": "",
            "purpose": (
                "Benign baseline paired outcomes"
            ),
        },
        {
            "results_section": "3.3",
            "table_callout": "Table 3",
            "figure_callout": "Figure 1",
            "purpose": (
                "Declared-cost sweep and threshold boundary"
            ),
        },
        {
            "results_section": "3.4",
            "table_callout": "Table 4",
            "figure_callout": "Figure 2",
            "purpose": (
                "Dynamic-refill outcomes"
            ),
        },
        {
            "results_section": "3.5",
            "table_callout": "Table 5",
            "figure_callout": "Figure 3",
            "purpose": (
                "Pulse-recovery outcomes"
            ),
        },
        {
            "results_section": "3.6",
            "table_callout": "Table 6",
            "figure_callout": "Figure 4",
            "purpose": (
                "Mixed-workload throughput retention"
            ),
        },
        {
            "results_section": "3.7",
            "table_callout": "Table 7",
            "figure_callout": "Figure S1",
            "purpose": (
                "Population and reference-model sensitivity"
            ),
        },
    ]

    write_csv(
        output_dir /
        "manuscript_table_figure_callouts.csv",
        [
            "results_section",
            "table_callout",
            "figure_callout",
            "purpose",
        ],
        callouts,
    )

    # -------------------------------------------------
    # Figure legends.
    # -------------------------------------------------

    legends = [
        (
            "Figure 1",
            (
                "Declared-cost response and SALR admission threshold. "
                "(A) Declared packet cost across complexity parameter R. "
                "(B) Median SALR admission percentage with 95% bootstrap "
                "confidence intervals across the threshold series. The "
                "vertical dashed marker separates R = 99 and R = 100, "
                "the prespecified boundary contrast."
            ),
        ),
        (
            "Figure 2",
            (
                "Dynamic-refill SALR drop percentage across R and refill "
                "regimes. Points show cell medians and error bars show "
                "95% bootstrap confidence intervals. Repetition was the "
                "blocking unit for the registered within-R contrasts."
            ),
        ),
        (
            "Figure 3",
            (
                "Event-aligned post-gap SALR admission across configured "
                "inter-burst gaps. Individual points represent the 15 "
                "trial-level outcomes after summarizing nine exact "
                "post-gap burst windows per trial; diamonds and error bars "
                "show medians and 95% bootstrap confidence intervals."
            ),
        ),
        (
            "Figure 4",
            (
                "Mixed-workload TCP throughput retention relative to the "
                "shared vanilla reference. Points show median retention "
                "with 95% bootstrap confidence intervals. The horizontal "
                "reference line denotes 100% vanilla throughput. "
                "Comparisons sharing a vanilla trial were clustered by "
                "pair_id."
            ),
        ),
        (
            "Figure S1",
            (
                "PCAP reference-model timing sensitivity. Mean absolute "
                "admission error is shown for canonical and historical "
                "refill semantics across the flagged Phase 9 suites. "
                "BMv2 switch counters remained the primary outcome source."
            ),
        ),
    ]

    legend_lines = [
        "# Manuscript Figure Legends",
        "",
    ]

    for label, legend in legends:
        legend_lines.extend(
            [
                f"**{label}.** {legend}",
                "",
            ]
        )

    (
        output_dir /
        "MANUSCRIPT_FIGURE_LEGENDS.md"
    ).write_text(
        "\n".join(
            legend_lines
        ),
        encoding="utf-8",
    )

    # -------------------------------------------------
    # Main manuscript-ready markdown.
    # -------------------------------------------------

    markdown_lines = [
        "# 3. Results",
        "",
    ]

    for heading, paragraphs in sections:
        markdown_lines.extend(
            [
                f"## {heading}",
                "",
            ]
        )

        for paragraph in paragraphs:
            markdown_lines.extend(
                [
                    paragraph,
                    "",
                ]
            )

    markdown_lines.extend(
        [
            "## Reporting Note",
            "",
            (
                "All inferential statements above are derived from the "
                "frozen Stage 3B analyses. Reported p values are "
                "Holm-adjusted where the Statistical Analysis Plan "
                "prespecified multiplicity adjustment. No additional "
                "hypothesis tests, model fitting, exclusion rules, or "
                "imputation procedures were introduced during manuscript "
                "extraction."
            ),
            "",
        ]
    )

    manuscript_markdown = (
        output_dir /
        "SemantiGuard_Phase9_Manuscript_Results.md"
    )

    manuscript_markdown.write_text(
        "\n".join(
            markdown_lines
        ),
        encoding="utf-8",
    )

    # -------------------------------------------------
    # Word Results document.
    # -------------------------------------------------

    document = Document()

    configure_doc(
        document
    )

    title = document.add_paragraph()

    title.alignment = (
        WD_ALIGN_PARAGRAPH.CENTER
    )

    run = title.add_run(
        "SemantiGuard Phase 9 - Manuscript-Ready Results"
    )

    set_run_font(
        run,
        size=14,
        bold=True,
    )

    subtitle = (
        document.add_paragraph()
    )

    subtitle.alignment = (
        WD_ALIGN_PARAGRAPH.CENTER
    )

    run = subtitle.add_run(
        "Extracted from the frozen and validated Phase 9 analyses"
    )

    set_run_font(
        run,
        size=11,
        italic=True,
    )

    add_heading(
        document,
        "3. Results",
        1,
    )

    for heading, paragraphs in sections:
        add_heading(
            document,
            heading,
            2,
        )

        for paragraph in paragraphs:
            add_body(
                document,
                paragraph,
            )

    add_heading(
        document,
        "Figure Legends",
        1,
    )

    for label, legend in legends:
        add_italicized_caption(
            document,
            label,
            legend,
        )

    docx_path = (
        output_dir /
        "SemantiGuard_Phase9_Manuscript_Results.docx"
    )

    document.save(
        docx_path
    )

    # -------------------------------------------------
    # Numerical manuscript extraction summary.
    # -------------------------------------------------

    significant_primary = [
        row
        for row in primary
        if (
            row["role"]
            == "primary"
            and significant(
                row["p_holm"]
            )
        )
    ]

    significant_secondary = [
        row
        for row in primary
        if (
            row["role"]
            == "secondary"
            and significant(
                row["p_holm"]
            )
        )
    ]

    result_summary = {
        "schema_version": 1,
        "created_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "status": "PASS",
        "primary_population_trials": 382,
        "registered_primary_analysis_contrasts": 37,
        "primary_role_contrasts": sum(
            row["role"] == "primary"
            for row in primary
        ),
        "secondary_role_contrasts": sum(
            row["role"] == "secondary"
            for row in primary
        ),
        "holm_significant_primary_contrasts": len(
            significant_primary
        ),
        "holm_significant_secondary_contrasts": len(
            significant_secondary
        ),
        "valid_only_trials": 279,
        "generator_clean_trials": 379,
        "sensitivity_result_rows": 74,
        "sensitivity_estimated_contrasts": 59,
        "sensitivity_suppressed_contrasts": 15,
        "reference_model_flagged_trials": 102,
        "reference_model_prediction_rows": 204,
        "apa_tables_available": 7,
        "tiff_figures_available": 5,
        "new_inferential_analysis_performed": False,
        "causal_interpretation_generated": False,
        "discussion_generated": False,
        "pass": True,
    }

    (
        output_dir /
        "manuscript_results_extraction_summary.json"
    ).write_text(
        json.dumps(
            result_summary,
            indent=2,
            sort_keys=True,
        ) + "\n",
        encoding="utf-8",
    )

    # -------------------------------------------------
    # Source preservation.
    # -------------------------------------------------

    sources = {
        "primary_contrasts": (
            primary_dir /
            "frozen_contrast_results.csv"
        ),
        "cost_summary": (
            primary_dir /
            "cost_sweep_summary.csv"
        ),
        "threshold_summary": (
            primary_dir /
            "threshold_summary.csv"
        ),
        "dynamic_summary": (
            primary_dir /
            "dynamic_refill_summary.csv"
        ),
        "pulse_summary": (
            primary_dir /
            "pulse_recovery_summary.csv"
        ),
        "mixed_summary": (
            primary_dir /
            "mixed_workload_summary.csv"
        ),
        "sensitivity_results": (
            sensitivity_dir /
            "population_sensitivity_contrast_results.csv"
        ),
        "sensitivity_comparison": (
            sensitivity_dir /
            "sensitivity_vs_primary_comparison.csv"
        ),
        "reference_model": (
            sensitivity_dir /
            "reference_model_sensitivity_summary.json"
        ),
        "table_manifest": (
            tables_dir /
            "apa_table_manifest.csv"
        ),
        "figure_manifest": (
            figures_dir /
            "manuscript_figure_manifest.csv"
        ),
    }

    copy_sources(
        source_dir,
        sources,
    )

    # -------------------------------------------------
    # Validation.
    # -------------------------------------------------

    required_headings = [
        "3.1 Analysis Population and Result Coverage",
        "3.2 Benign Baseline Performance",
        "3.3 Declared-Cost Response and Admission Threshold",
        "3.4 Dynamic-Refill Behaviour",
        "3.5 Event-Aligned Pulse Recovery",
        "3.6 Mixed-Workload Throughput Retention",
        "3.7 Sensitivity and Reference-Model Analyses",
    ]

    markdown_text = (
        manuscript_markdown.read_text(
            encoding="utf-8"
        )
    )

    for heading in required_headings:
        assert heading in markdown_text

    for callout in [
        "Table 1",
        "Table 2",
        "Table 3",
        "Table 4",
        "Table 5",
        "Table 6",
        "Table 7",
        "Figure 1",
        "Figure 2",
        "Figure 3",
        "Figure 4",
        "Figure S1",
    ]:
        assert callout in markdown_text

    assert (
        "caused"
        not in markdown_text.lower()
    )

    assert (
        "causes"
        not in markdown_text.lower()
    )

    assert len(
        suppressed
    ) == 15

    assert len(
        sentence_registry
    ) >= 7

    reopened = Document(
        docx_path
    )

    assert len(
        reopened.paragraphs
    ) > 20

    figure_paths = list(
        figures_dir.glob(
            "*.tif"
        )
    )

    assert len(
        figure_paths
    ) == 5

    validation = {
        "schema_version": 1,
        "created_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "status": "PASS",
        "results_subsections": 7,
        "primary_trials_represented": 382,
        "registered_contrasts_available": 37,
        "sensitivity_rows_available": 74,
        "suppressed_sensitivity_rows_preserved": 15,
        "apa_tables_available": 7,
        "tiff_figures_available": 5,
        "table_callouts_registered": 7,
        "figure_callouts_registered": 5,
        "figure_legends_generated": 5,
        "complete_registered_contrast_statements": 37,
        "new_inferential_analysis_performed": False,
        "causal_claims_introduced": False,
        "discussion_section_generated": False,
        "failed_checks": 0,
        "pass": True,
    }

    (
        output_dir /
        "stage3c3_manuscript_results_validation.json"
    ).write_text(
        json.dumps(
            validation,
            indent=2,
            sort_keys=True,
        ) + "\n",
        encoding="utf-8",
    )

    summary = [
        (
            "PHASE 9 STAGE 3C3 - "
            "MANUSCRIPT-READY RESULTS EXTRACTION"
        ),
        "=" * 72,
        "Stage 3B1 primary analysis: VERIFIED",
        "Stage 3B2 sensitivity analysis: VERIFIED",
        "Stage 3C1 APA tables: VERIFIED",
        "Stage 3C2 TIFF figures: VERIFIED",
        "Primary trials represented: 382",
        "Registered contrasts available: 37",
        "Sensitivity rows represented: 74",
        "Suppressed sensitivity contrasts preserved: 15",
        "APA tables available: 7",
        "TIFF figures available: 5",
        "Results subsections generated: 7",
        "Figure legends generated: 5",
        "Complete registered-contrast statements: 37",
        "New inferential analysis performed: NO",
        "Causal claims introduced: NO",
        "Discussion generated: NO",
        "",
        (
            "PHASE 9 STAGE 3C3 "
            "MANUSCRIPT RESULTS EXTRACTION: PASS"
        ),
    ]

    (
        output_dir /
        "stage3c3_manuscript_results_summary.txt"
    ).write_text(
        "\n".join(
            summary
        ) + "\n",
        encoding="utf-8",
    )

    print(
        "\n".join(
            summary
        )
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PY

python3 -m py_compile \
  "$OUT/build_phase9_manuscript_results.py"

python3 \
  "$OUT/build_phase9_manuscript_results.py" \
  "$PRIMARY" \
  "$SENS" \
  "$TABLES" \
  "$FIGURES" \
  "$OUT"

cp "$0" \
  "$OUT/phase9_stage3c3_manuscript_results_driver.sh"

echo
echo "Capturing Stage 3C3 input hashes..."

sha256sum \
  "$PLAN" \
  "$PRIMARY_RESULTS" \
  "$PRIMARY_VALIDATION" \
  "$COST" \
  "$COST_VALIDATION" \
  "$THRESHOLD" \
  "$DYNAMIC" \
  "$DYNAMIC_OMNIBUS" \
  "$PULSE" \
  "$PULSE_OMNIBUS" \
  "$MIXED" \
  "$MIXED_OMNIBUS" \
  "$SENS_RESULTS" \
  "$SENS_COMPARISON" \
  "$SENS_SUMMARY" \
  "$SENS_VALIDATION" \
  "$REFERENCE" \
  "$REFERENCE_CONDITION" \
  "$APA_DOCX" \
  "$TABLE_MANIFEST" \
  "$TABLE_VALIDATION" \
  "$FIGURE_MANIFEST" \
  "$FIGURE_VALIDATION" \
  > "$OUT/stage3c3_input_sha256.txt"

echo
echo "Hashing Stage 3C3 outputs..."

(
  cd "$OUT"

  find . \
    -type f \
    ! -name 'stage3c3_manuscript_results_sha256.txt' \
    -printf '%P\n' |
  sort |
  while IFS= read -r file
  do
      sha256sum "$file"
  done \
    > stage3c3_manuscript_results_sha256.txt

  sha256sum -c \
    stage3c3_manuscript_results_sha256.txt
)

echo
echo "Creating Stage 3C3 archive..."

rm -f \
  "${OUT}.tar.gz" \
  "${OUT}.tar.gz.sha256"

tar -C \
  "$(dirname "$OUT")" \
  -czf \
  "${OUT}.tar.gz" \
  "$(basename "$OUT")"

sha256sum \
  "${OUT}.tar.gz" \
  > "${OUT}.tar.gz.sha256"

sha256sum -c \
  "${OUT}.tar.gz.sha256"

echo
echo "============================================================"
echo "PHASE 9 STAGE 3C3 MANUSCRIPT RESULTS: COMPLETE"
echo "============================================================"
