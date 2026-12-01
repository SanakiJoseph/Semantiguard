#!/usr/bin/env bash
set -Eeuo pipefail

cd "$HOME/SemantiGuard/semantiguard_experiment_v2"
source .venv/bin/activate

PRIMARY="$PWD/results/phase9/analysis/stage3b1_primary_analysis"
SENS="$PWD/results/phase9/analysis/stage3b2_sensitivity_analysis"
EXTRACT="$PWD/results/phase9/analysis/stage3c1_manuscript_extraction"

SPEC="$EXTRACT/FROZEN_TIFF_FIGURE_SPECIFICATION.json"

COST="$PRIMARY/cost_sweep_summary.csv"
THRESHOLD="$PRIMARY/threshold_summary.csv"
DYNAMIC="$PRIMARY/dynamic_refill_summary.csv"
PULSE_TRIALS="$PRIMARY/pulse_trial_outcomes_15.csv"
PULSE_SUMMARY="$PRIMARY/pulse_recovery_summary.csv"
MIXED_SUMMARY="$PRIMARY/mixed_workload_summary.csv"
MODEL_TRIALS="$SENS/reference_model_sensitivity_by_trial.csv"

OUT="$PWD/results/phase9/analysis/stage3c2_manuscript_figures"

echo "============================================================"
echo "PHASE 9 STAGE 3C2 — HIGH-DEFINITION MANUSCRIPT FIGURES"
echo "============================================================"

for required in \
  "$SPEC" \
  "$COST" \
  "$THRESHOLD" \
  "$DYNAMIC" \
  "$PULSE_TRIALS" \
  "$PULSE_SUMMARY" \
  "$MIXED_SUMMARY" \
  "$MODEL_TRIALS" \
  "$PRIMARY/stage3b1_analysis_sha256.txt" \
  "$SENS/stage3b2_analysis_sha256.txt" \
  "$EXTRACT/stage3c1_extraction_sha256.txt" \
  "${EXTRACT}.tar.gz" \
  "${EXTRACT}.tar.gz.sha256"
do
    if [[ ! -s "$required" ]]; then
        echo "ERROR: missing or empty required input:"
        echo "$required"
        exit 10
    fi
done

echo
echo "Checking graphics dependencies..."

python3 - <<'PY'
import matplotlib
import PIL
import numpy
import pandas

print("matplotlib:", matplotlib.__version__)
print("Pillow:", PIL.__version__)
print("numpy:", numpy.__version__)
print("pandas:", pandas.__version__)
print("GRAPHICS DEPENDENCIES: PRESENT")
PY

echo
echo "Verifying locked inputs..."

(
  cd "$PRIMARY"
  sha256sum -c stage3b1_analysis_sha256.txt
)

(
  cd "$SENS"
  sha256sum -c stage3b2_analysis_sha256.txt
)

(
  cd "$EXTRACT"
  sha256sum -c stage3c1_extraction_sha256.txt
)

sha256sum -c \
  "${EXTRACT}.tar.gz.sha256"

rm -rf "$OUT"
mkdir -p "$OUT"

cat > "$OUT/generate_phase9_manuscript_figures.py" <<'PY'
#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import math
import sys
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from PIL import Image


DPI = 600

DOUBLE_WIDTH = 7.2
DOUBLE_HEIGHT = 4.8

SINGLE_WIDTH = 3.5
SINGLE_HEIGHT = 3.2


def read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path)


def numeric(
    frame: pd.DataFrame,
    columns: list[str],
) -> pd.DataFrame:
    result = frame.copy()

    for column in columns:
        result[column] = pd.to_numeric(
            result[column],
            errors="raise",
        )

    return result


def configure_plotting() -> None:
    plt.rcParams.update(
        {
            "font.family": "serif",
            "font.serif": [
                "Times New Roman",
                "Times",
                "DejaVu Serif",
            ],
            "font.size": 9,
            "axes.labelsize": 9,
            "axes.titlesize": 10,
            "xtick.labelsize": 8,
            "ytick.labelsize": 8,
            "legend.fontsize": 8,
            "figure.dpi": DPI,
            "savefig.dpi": DPI,
            "axes.linewidth": 0.8,
            "lines.linewidth": 1.2,
            "lines.markersize": 4.5,
            "legend.frameon": False,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "savefig.facecolor": "white",
        }
    )


def save_tiff(
    figure: plt.Figure,
    path: Path,
) -> None:
    figure.savefig(
        path,
        format="tiff",
        dpi=DPI,
        bbox_inches="tight",
        facecolor="white",
        transparent=False,
        pil_kwargs={
            "compression": "tiff_lzw",
        },
    )

    plt.close(figure)


def add_panel_label(
    axis: plt.Axes,
    label: str,
) -> None:
    axis.text(
        -0.10,
        1.04,
        label,
        transform=axis.transAxes,
        fontweight="bold",
        fontsize=10,
        va="bottom",
    )


def figure_1(
    cost_path: Path,
    threshold_path: Path,
    output_path: Path,
) -> None:
    cost = numeric(
        read_csv(cost_path),
        [
            "R",
            "declared_cost",
        ],
    ).sort_values("R")

    threshold = numeric(
        read_csv(threshold_path),
        [
            "R",
            "median_admission_percent",
            "ci95_low",
            "ci95_high",
        ],
    ).sort_values("R")

    figure, axes = plt.subplots(
        1,
        2,
        figsize=(
            DOUBLE_WIDTH,
            DOUBLE_HEIGHT,
        ),
    )

    axis = axes[0]

    axis.plot(
        cost["R"],
        cost["declared_cost"],
        marker="o",
    )

    axis.set_xlabel(
        "Complexity parameter, R"
    )

    axis.set_ylabel(
        "Declared packet cost"
    )

    axis.grid(
        axis="y",
        alpha=0.25,
        linewidth=0.5,
    )

    add_panel_label(
        axis,
        "A",
    )

    axis = axes[1]

    y = threshold[
        "median_admission_percent"
    ].to_numpy(float)

    lower = (
        y
        - threshold[
            "ci95_low"
        ].to_numpy(float)
    )

    upper = (
        threshold[
            "ci95_high"
        ].to_numpy(float)
        - y
    )

    lower = np.maximum(
        lower,
        0,
    )

    upper = np.maximum(
        upper,
        0,
    )

    axis.errorbar(
        threshold["R"],
        y,
        yerr=np.vstack(
            [
                lower,
                upper,
            ]
        ),
        fmt="o-",
        capsize=2.5,
    )

    axis.axvline(
        99.5,
        linestyle="--",
        linewidth=0.9,
    )

    axis.set_xlabel(
        "Complexity parameter, R"
    )

    axis.set_ylabel(
        "SALR admission (%)"
    )

    axis.set_ylim(
        -2,
        102,
    )

    axis.grid(
        axis="y",
        alpha=0.25,
        linewidth=0.5,
    )

    add_panel_label(
        axis,
        "B",
    )

    figure.tight_layout()

    save_tiff(
        figure,
        output_path,
    )


def figure_2(
    dynamic_path: Path,
    output_path: Path,
) -> None:
    data = numeric(
        read_csv(dynamic_path),
        [
            "R",
            "median_drop_percent",
            "ci95_low",
            "ci95_high",
        ],
    )

    regimes = [
        "zero",
        "low",
        "near",
        "high",
    ]

    figure, axis = plt.subplots(
        figsize=(
            DOUBLE_WIDTH,
            DOUBLE_HEIGHT,
        )
    )

    for regime in regimes:
        group = (
            data[
                data[
                    "refill_regime"
                ] == regime
            ]
            .sort_values("R")
        )

        if group.empty:
            continue

        y = group[
            "median_drop_percent"
        ].to_numpy(float)

        lower = np.maximum(
            y
            - group[
                "ci95_low"
            ].to_numpy(float),
            0,
        )

        upper = np.maximum(
            group[
                "ci95_high"
            ].to_numpy(float)
            - y,
            0,
        )

        axis.errorbar(
            group["R"],
            y,
            yerr=np.vstack(
                [
                    lower,
                    upper,
                ]
            ),
            marker="o",
            capsize=2.5,
            label=regime.title(),
        )

    axis.set_xlabel(
        "Complexity parameter, R"
    )

    axis.set_ylabel(
        "SALR drop (%)"
    )

    axis.set_ylim(
        -2,
        102,
    )

    axis.legend(
        title="Refill regime",
        ncol=2,
    )

    axis.grid(
        axis="y",
        alpha=0.25,
        linewidth=0.5,
    )

    figure.tight_layout()

    save_tiff(
        figure,
        output_path,
    )


def figure_3(
    pulse_trials_path: Path,
    pulse_summary_path: Path,
    output_path: Path,
) -> None:
    trials = numeric(
        read_csv(
            pulse_trials_path
        ),
        [
            "gap_seconds",
            "trial_median_post_gap_admission_percent",
        ],
    )

    summary = numeric(
        read_csv(
            pulse_summary_path
        ),
        [
            "gap_seconds",
            "median_trial_post_gap_admission_percent",
            "ci95_low",
            "ci95_high",
        ],
    ).sort_values(
        "gap_seconds"
    )

    figure, axis = plt.subplots(
        figsize=(
            SINGLE_WIDTH,
            SINGLE_HEIGHT,
        )
    )

    gap_values = sorted(
        trials[
            "gap_seconds"
        ].unique()
    )

    offsets = np.linspace(
        -0.025,
        0.025,
        5,
    )

    for gap in gap_values:
        group = (
            trials[
                trials[
                    "gap_seconds"
                ] == gap
            ]
            .sort_values(
                "repetition"
            )
        )

        x = np.full(
            len(group),
            gap,
            dtype=float,
        )

        if len(group) == 5:
            x = x + offsets

        axis.scatter(
            x,
            group[
                "trial_median_post_gap_admission_percent"
            ],
            s=18,
            zorder=3,
        )

    y = summary[
        "median_trial_post_gap_admission_percent"
    ].to_numpy(float)

    lower = np.maximum(
        y
        - summary[
            "ci95_low"
        ].to_numpy(float),
        0,
    )

    upper = np.maximum(
        summary[
            "ci95_high"
        ].to_numpy(float)
        - y,
        0,
    )

    axis.errorbar(
        summary[
            "gap_seconds"
        ],
        y,
        yerr=np.vstack(
            [
                lower,
                upper,
            ]
        ),
        fmt="D-",
        capsize=3,
        linewidth=1.3,
        label="Median (95% CI)",
        zorder=4,
    )

    axis.set_xscale(
        "log"
    )

    axis.set_xticks(
        [
            0.1,
            0.5,
            2.0,
        ]
    )

    axis.set_xticklabels(
        [
            "0.1",
            "0.5",
            "2.0",
        ]
    )

    axis.set_xlabel(
        "Configured inter-burst gap (s)"
    )

    axis.set_ylabel(
        "Post-gap SALR admission (%)"
    )

    axis.set_ylim(
        -2,
        102,
    )

    axis.grid(
        axis="y",
        alpha=0.25,
        linewidth=0.5,
    )

    axis.legend(
        loc="best",
    )

    figure.tight_layout()

    save_tiff(
        figure,
        output_path,
    )


def figure_4(
    mixed_path: Path,
    output_path: Path,
) -> None:
    data = numeric(
        read_csv(mixed_path),
        [
            "R",
            "median_retention_percent",
            "ci95_low",
            "ci95_high",
        ],
    )

    regimes = sorted(
        data[
            "refill_regime"
        ].unique()
    )

    figure, axis = plt.subplots(
        figsize=(
            DOUBLE_WIDTH,
            DOUBLE_HEIGHT,
        )
    )

    for regime in regimes:
        group = (
            data[
                data[
                    "refill_regime"
                ] == regime
            ]
            .sort_values(
                "R"
            )
        )

        if group.empty:
            continue

        y = group[
            "median_retention_percent"
        ].to_numpy(float)

        lower = np.maximum(
            y
            - group[
                "ci95_low"
            ].to_numpy(float),
            0,
        )

        upper = np.maximum(
            group[
                "ci95_high"
            ].to_numpy(float)
            - y,
            0,
        )

        axis.errorbar(
            group["R"],
            y,
            yerr=np.vstack(
                [
                    lower,
                    upper,
                ]
            ),
            marker="o",
            capsize=2.5,
            label=clean_regime(
                regime
            ),
        )

    axis.axhline(
        100,
        linestyle="--",
        linewidth=0.9,
        label="Vanilla reference",
    )

    axis.set_xlabel(
        "Complexity parameter, R"
    )

    axis.set_ylabel(
        "TCP throughput retention (%)"
    )

    axis.legend(
        title="Refill regime",
    )

    axis.grid(
        axis="y",
        alpha=0.25,
        linewidth=0.5,
    )

    figure.tight_layout()

    save_tiff(
        figure,
        output_path,
    )


def clean_regime(
    value: Any,
) -> str:
    return (
        str(value)
        .replace("_", " ")
        .strip()
        .title()
    )


def figure_s1(
    model_path: Path,
    output_path: Path,
) -> None:
    data = numeric(
        read_csv(model_path),
        [
            "canonical_absolute_admission_error_pp",
            "historical_absolute_admission_error_pp",
        ],
    )

    suites = sorted(
        data["suite"].unique()
    )

    labels = []
    canonical = []
    historical = []

    for suite in suites:
        group = data[
            data["suite"]
            == suite
        ]

        labels.append(
            str(suite)
            .replace("_", " ")
            .title()
        )

        canonical.append(
            float(
                group[
                    "canonical_absolute_admission_error_pp"
                ].mean()
            )
        )

        historical.append(
            float(
                group[
                    "historical_absolute_admission_error_pp"
                ].mean()
            )
        )

    x = np.arange(
        len(labels)
    )

    width = 0.36

    figure, axis = plt.subplots(
        figsize=(
            DOUBLE_WIDTH,
            DOUBLE_HEIGHT,
        )
    )

    axis.bar(
        x - width / 2,
        canonical,
        width,
        label="Canonical",
    )

    axis.bar(
        x + width / 2,
        historical,
        width,
        label="Historical",
    )

    axis.set_xticks(
        x
    )

    axis.set_xticklabels(
        labels,
        rotation=15,
        ha="right",
    )

    axis.set_ylabel(
        "Mean absolute admission error "
        "(percentage points)"
    )

    axis.set_xlabel(
        "Phase 9 suite"
    )

    axis.legend()

    axis.grid(
        axis="y",
        alpha=0.25,
        linewidth=0.5,
    )

    figure.tight_layout()

    save_tiff(
        figure,
        output_path,
    )


def validate_tiff(
    path: Path,
    expected_width_class: str,
) -> dict[str, Any]:
    assert path.is_file()
    assert path.suffix.lower() == ".tif"

    with Image.open(path) as image:
        assert image.format == "TIFF"

        dpi = image.info.get(
            "dpi"
        )

        assert dpi is not None, (
            path,
            image.info,
        )

        x_dpi = float(
            dpi[0]
        )

        y_dpi = float(
            dpi[1]
        )

        assert abs(
            x_dpi - DPI
        ) <= 1.0, (
            path,
            dpi,
        )

        assert abs(
            y_dpi - DPI
        ) <= 1.0, (
            path,
            dpi,
        )

        compression = str(
            image.info.get(
                "compression",
                "",
            )
        ).lower()

        assert (
            "lzw" in compression
            or compression
            == "tiff_lzw"
        ), (
            path,
            compression,
        )

        assert image.mode in {
            "RGB",
            "RGBA",
        }, (
            path,
            image.mode,
        )

        width_pixels = int(
            image.width
        )

        height_pixels = int(
            image.height
        )

    if (
        expected_width_class
        == "double_column"
    ):
        assert width_pixels >= 3500
    elif (
        expected_width_class
        == "single_column"
    ):
        assert width_pixels >= 1800
    else:
        raise AssertionError(
            expected_width_class
        )

    return {
        "filename": path.name,
        "format": "TIFF",
        "extension": ".tif",
        "width_pixels": (
            width_pixels
        ),
        "height_pixels": (
            height_pixels
        ),
        "x_dpi": x_dpi,
        "y_dpi": y_dpi,
        "compression": compression,
        "mode": image.mode,
        "file_bytes": (
            path.stat().st_size
        ),
        "width_class": (
            expected_width_class
        ),
        "status": "PASS",
    }


def write_csv_rows(
    path: Path,
    rows: list[dict[str, Any]],
) -> None:
    assert rows

    with path.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=list(
                rows[0].keys()
            ),
        )

        writer.writeheader()
        writer.writerows(
            rows
        )


def main() -> int:
    if len(sys.argv) != 10:
        raise SystemExit(
            "Usage: generate_phase9_manuscript_figures.py "
            "<spec.json> "
            "<cost.csv> "
            "<threshold.csv> "
            "<dynamic.csv> "
            "<pulse_trials.csv> "
            "<pulse_summary.csv> "
            "<mixed.csv> "
            "<model.csv> "
            "<output_dir>"
        )

    spec_path = Path(
        sys.argv[1]
    ).resolve()

    cost_path = Path(
        sys.argv[2]
    ).resolve()

    threshold_path = Path(
        sys.argv[3]
    ).resolve()

    dynamic_path = Path(
        sys.argv[4]
    ).resolve()

    pulse_trials_path = Path(
        sys.argv[5]
    ).resolve()

    pulse_summary_path = Path(
        sys.argv[6]
    ).resolve()

    mixed_path = Path(
        sys.argv[7]
    ).resolve()

    model_path = Path(
        sys.argv[8]
    ).resolve()

    output_dir = Path(
        sys.argv[9]
    ).resolve()

    output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    spec = json.loads(
        spec_path.read_text(
            encoding="utf-8"
        )
    )

    assert (
        spec["status"]
        == "FROZEN_NOT_GENERATED"
    )

    assert (
        spec[
            "output_extension"
        ]
        == ".tif"
    )

    assert (
        spec[
            "resolution_dpi"
        ]
        == 600
    )

    assert (
        spec["compression"]
        == "tiff_lzw"
    )

    assert len(
        spec[
            "required_figures"
        ]
    ) == 5

    configure_plotting()

    expected = {
        item["figure_id"]: item
        for item in spec[
            "required_figures"
        ]
    }

    assert set(expected) == {
        "FIGURE_1",
        "FIGURE_2",
        "FIGURE_3",
        "FIGURE_4",
        "FIGURE_S1",
    }

    figure_1(
        cost_path,
        threshold_path,
        output_dir /
        expected[
            "FIGURE_1"
        ][
            "filename"
        ],
    )

    figure_2(
        dynamic_path,
        output_dir /
        expected[
            "FIGURE_2"
        ][
            "filename"
        ],
    )

    figure_3(
        pulse_trials_path,
        pulse_summary_path,
        output_dir /
        expected[
            "FIGURE_3"
        ][
            "filename"
        ],
    )

    figure_4(
        mixed_path,
        output_dir /
        expected[
            "FIGURE_4"
        ][
            "filename"
        ],
    )

    figure_s1(
        model_path,
        output_dir /
        expected[
            "FIGURE_S1"
        ][
            "filename"
        ],
    )

    validation_rows = []

    for figure_id in [
        "FIGURE_1",
        "FIGURE_2",
        "FIGURE_3",
        "FIGURE_4",
        "FIGURE_S1",
    ]:
        definition = expected[
            figure_id
        ]

        path = (
            output_dir /
            definition[
                "filename"
            ]
        )

        result = validate_tiff(
            path,
            definition[
                "width_class"
            ],
        )

        result = {
            "figure_id": (
                figure_id
            ),
            "content": (
                definition[
                    "content"
                ]
            ),
            **result,
        }

        validation_rows.append(
            result
        )

    write_csv_rows(
        output_dir /
        "figure_quality_validation.csv",
        validation_rows,
    )

    generated = sorted(
        output_dir.glob(
            "*.tif"
        )
    )

    assert len(generated) == 5

    assert {
        path.name
        for path in generated
    } == {
        item["filename"]
        for item in spec[
            "required_figures"
        ]
    }

    validation = {
        "schema_version": 1,
        "status": "PASS",
        "required_figures": 5,
        "generated_figures": 5,
        "all_extensions_tif": all(
            path.suffix.lower()
            == ".tif"
            for path in generated
        ),
        "all_600_dpi": all(
            abs(
                float(
                    row[
                        "x_dpi"
                    ]
                )
                - 600
            )
            <= 1
            and abs(
                float(
                    row[
                        "y_dpi"
                    ]
                )
                - 600
            )
            <= 1
            for row
            in validation_rows
        ),
        "all_lzw_compressed": all(
            "lzw"
            in str(
                row[
                    "compression"
                ]
            ).lower()
            for row
            in validation_rows
        ),
        "figure_specification_followed": True,
        "new_inferential_analysis_performed": False,
        "manuscript_interpretation_generated": False,
        "failed_checks": 0,
        "pass": True,
    }

    (
        output_dir /
        "stage3c2_figure_validation.json"
    ).write_text(
        json.dumps(
            validation,
            indent=2,
            sort_keys=True,
        ) + "\n",
        encoding="utf-8",
    )

    manifest = []

    for definition in spec[
        "required_figures"
    ]:
        filename = definition[
            "filename"
        ]

        manifest.append(
            {
                "figure_id": (
                    definition[
                        "figure_id"
                    ]
                ),
                "filename": filename,
                "content": (
                    definition[
                        "content"
                    ]
                ),
                "width_class": (
                    definition[
                        "width_class"
                    ]
                ),
                "format": "TIFF",
                "extension": ".tif",
                "resolution_dpi": 600,
                "compression": (
                    "tiff_lzw"
                ),
            }
        )

    write_csv_rows(
        output_dir /
        "manuscript_figure_manifest.csv",
        manifest,
    )

    summary_lines = [
        (
            "PHASE 9 STAGE 3C2 — "
            "HIGH-DEFINITION MANUSCRIPT FIGURES"
        ),
        "=" * 72,
        "Frozen TIFF specification: VERIFIED",
        "Required figures: 5",
        "Generated figures: 5",
        "Output extension: .tif",
        "Output format: TIFF",
        "Resolution: 600 dpi",
        "Compression: LZW",
        "New inferential analysis performed: NO",
        "Manuscript interpretation generated: NO",
        "",
    ]

    for row in validation_rows:
        summary_lines.append(
            (
                f"{row['figure_id']} | "
                f"{row['filename']} | "
                f"{row['width_pixels']}x"
                f"{row['height_pixels']} px | "
                f"{row['x_dpi']:.1f} dpi | "
                f"{row['compression']} | PASS"
            )
        )

    summary_lines.extend(
        [
            "",
            (
                "PHASE 9 STAGE 3C2 "
                "MANUSCRIPT FIGURES: PASS"
            ),
        ]
    )

    (
        output_dir /
        "stage3c2_figure_summary.txt"
    ).write_text(
        "\n".join(
            summary_lines
        ) + "\n",
        encoding="utf-8",
    )

    print(
        "\n".join(
            summary_lines
        )
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PY

python3 -m py_compile \
  "$OUT/generate_phase9_manuscript_figures.py"

python3 \
  "$OUT/generate_phase9_manuscript_figures.py" \
  "$SPEC" \
  "$COST" \
  "$THRESHOLD" \
  "$DYNAMIC" \
  "$PULSE_TRIALS" \
  "$PULSE_SUMMARY" \
  "$MIXED_SUMMARY" \
  "$MODEL_TRIALS" \
  "$OUT"

cp "$0" \
  "$OUT/phase9_stage3c2_generate_figures_driver.sh"

echo
echo "Capturing Stage 3C2 input hashes..."

sha256sum \
  "$SPEC" \
  "$COST" \
  "$THRESHOLD" \
  "$DYNAMIC" \
  "$PULSE_TRIALS" \
  "$PULSE_SUMMARY" \
  "$MIXED_SUMMARY" \
  "$MODEL_TRIALS" \
  > "$OUT/stage3c2_input_sha256.txt"

echo
echo "Hashing Stage 3C2 outputs..."

(
  cd "$OUT"

  find . \
    -maxdepth 1 \
    -type f \
    ! -name 'stage3c2_figure_sha256.txt' \
    -printf '%f\n' |
  sort |
  while IFS= read -r file
  do
      sha256sum "$file"
  done \
    > stage3c2_figure_sha256.txt

  sha256sum -c \
    stage3c2_figure_sha256.txt
)

echo
echo "Creating Stage 3C2 archive..."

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
echo "PHASE 9 STAGE 3C2 MANUSCRIPT FIGURES: COMPLETE"
echo "============================================================"
