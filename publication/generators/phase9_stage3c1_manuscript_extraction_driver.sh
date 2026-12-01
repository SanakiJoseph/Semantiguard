#!/usr/bin/env bash
set -Eeuo pipefail

cd "$HOME/SemantiGuard/semantiguard_experiment_v2"
source .venv/bin/activate

SAP="$PWD/results/phase9/analysis/stage3a2b_statistical_analysis_plan"
PRIMARY="$PWD/results/phase9/analysis/stage3b1_primary_analysis"
SENSITIVITY="$PWD/results/phase9/analysis/stage3b2_sensitivity_analysis"

PLAN="$SAP/FROZEN_STATISTICAL_ANALYSIS_PLAN.json"
TABLE_FIGURE_MAP="$SAP/manuscript_table_figure_map.csv"

PRIMARY_RESULTS="$PRIMARY/frozen_contrast_results.csv"
PRIMARY_VALIDATION="$PRIMARY/stage3b1_analysis_validation.json"

SENSITIVITY_RESULTS="$SENSITIVITY/population_sensitivity_contrast_results.csv"
SENSITIVITY_SUMMARY="$SENSITIVITY/population_sensitivity_summary.csv"
SENSITIVITY_VALIDATION="$SENSITIVITY/stage3b2_analysis_validation.json"

REFERENCE_SUMMARY="$SENSITIVITY/reference_model_sensitivity_summary.json"
REFERENCE_CONDITIONS="$SENSITIVITY/reference_model_sensitivity_by_condition.csv"

OUT="$PWD/results/phase9/analysis/stage3c1_manuscript_extraction"

echo "============================================================"
echo "PHASE 9 STAGE 3C1 — MANUSCRIPT EXTRACTION AND APA TABLES"
echo "============================================================"

for required in \
  "$PLAN" \
  "$TABLE_FIGURE_MAP" \
  "$PRIMARY_RESULTS" \
  "$PRIMARY_VALIDATION" \
  "$SENSITIVITY_RESULTS" \
  "$SENSITIVITY_SUMMARY" \
  "$SENSITIVITY_VALIDATION" \
  "$REFERENCE_SUMMARY" \
  "$REFERENCE_CONDITIONS" \
  "$SAP/stage3a2b_plan_sha256.txt" \
  "$PRIMARY/stage3b1_analysis_sha256.txt" \
  "$SENSITIVITY/stage3b2_analysis_sha256.txt" \
  "${PRIMARY}.tar.gz" \
  "${PRIMARY}.tar.gz.sha256" \
  "${SENSITIVITY}.tar.gz" \
  "${SENSITIVITY}.tar.gz.sha256"
do
    if [[ ! -s "$required" ]]; then
        echo "ERROR: missing or empty required input:"
        echo "$required"
        exit 10
    fi
done

python3 - <<'PY'
try:
    import docx
except ImportError as exc:
    raise SystemExit(
        "python-docx is required. Install it inside the active "
        "virtual environment with:\n"
        "python3 -m pip install python-docx"
    ) from exc

print("python-docx dependency: PRESENT")
PY

echo
echo "Verifying locked analysis inputs..."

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
  cd "$SENSITIVITY"
  sha256sum -c \
    stage3b2_analysis_sha256.txt
)

sha256sum -c \
  "${PRIMARY}.tar.gz.sha256"

sha256sum -c \
  "${SENSITIVITY}.tar.gz.sha256"

rm -rf "$OUT"
mkdir -p \
  "$OUT/apa_table_sources"

cat > "$OUT/build_phase9_manuscript_tables.py" <<'PY'
#!/usr/bin/env python3
from __future__ import annotations

import csv
import hashlib
import html
import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt


def read_csv(
    path: Path,
) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(
        newline="",
        encoding="utf-8",
    ) as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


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


def sha256_file(
    path: Path,
) -> str:
    digest = hashlib.sha256()

    with path.open("rb") as handle:
        while True:
            block = handle.read(
                1024 * 1024
            )

            if not block:
                break

            digest.update(block)

    return digest.hexdigest()


def number(
    value: Any,
) -> float | None:
    if value in {
        None,
        "",
    }:
        return None

    try:
        result = float(value)
    except (
        TypeError,
        ValueError,
    ):
        return None

    if not math.isfinite(result):
        return None

    return result


def format_number(
    value: Any,
    digits: int = 2,
) -> str:
    parsed = number(value)

    if parsed is None:
        return ""

    if abs(parsed) >= 1000:
        return f"{parsed:,.{digits}f}"

    return f"{parsed:.{digits}f}"


def format_integer(
    value: Any,
) -> str:
    parsed = number(value)

    if parsed is None:
        return ""

    return f"{int(round(parsed)):,}"


def format_percent(
    value: Any,
    digits: int = 2,
) -> str:
    parsed = number(value)

    if parsed is None:
        return ""

    return f"{parsed:.{digits}f}"


def format_proportion_percent(
    value: Any,
    digits: int = 1,
) -> str:
    parsed = number(value)

    if parsed is None:
        return ""

    return f"{100.0 * parsed:.{digits}f}%"


def format_ci(
    low: Any,
    high: Any,
    digits: int = 2,
) -> str:
    low_value = number(low)
    high_value = number(high)

    if (
        low_value is None
        or high_value is None
    ):
        return ""

    return (
        f"{low_value:.{digits}f} to "
        f"{high_value:.{digits}f}"
    )


def format_p(
    value: Any,
) -> str:
    parsed = number(value)

    if parsed is None:
        return ""

    if parsed < 0.001:
        return "< .001"

    rendered = f"{parsed:.3f}"

    if rendered.startswith("0"):
        rendered = rendered[1:]

    return rendered


def yes_no(
    value: Any,
) -> str:
    if value is True:
        return "Yes"

    if value is False:
        return "No"

    normalized = str(
        value
    ).strip().lower()

    if normalized in {
        "true",
        "1",
        "yes",
    }:
        return "Yes"

    if normalized in {
        "false",
        "0",
        "no",
    }:
        return "No"

    return str(value)


def clean_label(
    value: str,
) -> str:
    return (
        str(value)
        .replace("_", " ")
        .replace("|", "; ")
        .strip()
        .title()
    )


def repeat_header_row(
    row,
) -> None:
    row_properties = (
        row._tr.get_or_add_trPr()
    )

    header = OxmlElement(
        "w:tblHeader"
    )

    header.set(
        qn("w:val"),
        "true",
    )

    row_properties.append(
        header
    )


def set_cell_border(
    cell,
    *,
    top: bool = False,
    bottom: bool = False,
    size: str = "8",
) -> None:
    cell_properties = (
        cell._tc.get_or_add_tcPr()
    )

    borders = cell_properties.first_child_found_in(
        "w:tcBorders"
    )

    if borders is None:
        borders = OxmlElement(
            "w:tcBorders"
        )

        cell_properties.append(
            borders
        )

    for edge_name, enabled in (
        ("top", top),
        ("bottom", bottom),
    ):
        if not enabled:
            continue

        edge = borders.find(
            qn(
                f"w:{edge_name}"
            )
        )

        if edge is None:
            edge = OxmlElement(
                f"w:{edge_name}"
            )

            borders.append(
                edge
            )

        edge.set(
            qn("w:val"),
            "single",
        )

        edge.set(
            qn("w:sz"),
            size,
        )

        edge.set(
            qn("w:space"),
            "0",
        )

        edge.set(
            qn("w:color"),
            "000000",
        )


def set_cell_margins(
    cell,
    top: int = 40,
    start: int = 60,
    bottom: int = 40,
    end: int = 60,
) -> None:
    cell_properties = (
        cell._tc.get_or_add_tcPr()
    )

    margins = cell_properties.first_child_found_in(
        "w:tcMar"
    )

    if margins is None:
        margins = OxmlElement(
            "w:tcMar"
        )

        cell_properties.append(
            margins
        )

    for margin_name, value in (
        ("top", top),
        ("start", start),
        ("bottom", bottom),
        ("end", end),
    ):
        element = margins.find(
            qn(
                f"w:{margin_name}"
            )
        )

        if element is None:
            element = OxmlElement(
                f"w:{margin_name}"
            )

            margins.append(
                element
            )

        element.set(
            qn("w:w"),
            str(value),
        )

        element.set(
            qn("w:type"),
            "dxa",
        )


def set_run_font(
    run,
    size: float,
    *,
    bold: bool | None = None,
    italic: bool | None = None,
) -> None:
    run.font.name = (
        "Times New Roman"
    )

    run.font.size = Pt(
        size
    )

    run_properties = (
        run._element.get_or_add_rPr()
    )

    fonts = run_properties.rFonts

    if fonts is None:
        fonts = OxmlElement(
            "w:rFonts"
        )

        run_properties.append(
            fonts
        )

    fonts.set(
        qn("w:ascii"),
        "Times New Roman",
    )

    fonts.set(
        qn("w:hAnsi"),
        "Times New Roman",
    )

    fonts.set(
        qn("w:eastAsia"),
        "Times New Roman",
    )

    if bold is not None:
        run.bold = bold

    if italic is not None:
        run.italic = italic


def configure_document(
    document: Document,
) -> None:
    section = document.sections[0]

    section.orientation = (
        WD_ORIENT.LANDSCAPE
    )

    section.page_width = Inches(
        11
    )

    section.page_height = Inches(
        8.5
    )

    section.top_margin = Inches(
        0.75
    )

    section.bottom_margin = Inches(
        0.75
    )

    section.left_margin = Inches(
        0.8
    )

    section.right_margin = Inches(
        0.8
    )

    normal = document.styles[
        "Normal"
    ]

    normal.font.name = (
        "Times New Roman"
    )

    normal.font.size = Pt(
        11
    )

    normal.paragraph_format.space_after = Pt(
        0
    )

    normal.paragraph_format.line_spacing = 1.0


def add_apa_table(
    document: Document,
    table_number: int,
    title: str,
    headers: list[str],
    rows: list[list[str]],
    note: str,
) -> None:
    number_paragraph = (
        document.add_paragraph()
    )

    number_paragraph.alignment = (
        WD_ALIGN_PARAGRAPH.LEFT
    )

    number_run = (
        number_paragraph.add_run(
            f"Table {table_number}"
        )
    )

    set_run_font(
        number_run,
        11,
        bold=True,
    )

    title_paragraph = (
        document.add_paragraph()
    )

    title_run = (
        title_paragraph.add_run(
            title
        )
    )

    set_run_font(
        title_run,
        11,
        italic=True,
    )

    table = document.add_table(
        rows=1,
        cols=len(headers),
    )

    table.autofit = True
    table.alignment = 0

    header_row = table.rows[0]
    repeat_header_row(
        header_row
    )

    for index, header_text in enumerate(
        headers
    ):
        cell = header_row.cells[
            index
        ]

        cell.text = ""

        paragraph = (
            cell.paragraphs[0]
        )

        paragraph.alignment = (
            WD_ALIGN_PARAGRAPH.CENTER
        )

        run = paragraph.add_run(
            str(header_text)
        )

        set_run_font(
            run,
            9.5,
            bold=True,
        )

        cell.vertical_alignment = (
            WD_ALIGN_VERTICAL.CENTER
        )

        set_cell_margins(
            cell
        )

        set_cell_border(
            cell,
            top=True,
            bottom=True,
        )

    for row_values in rows:
        row = table.add_row()

        for index, value in enumerate(
            row_values
        ):
            cell = row.cells[
                index
            ]

            cell.text = ""

            paragraph = (
                cell.paragraphs[0]
            )

            if index == 0:
                paragraph.alignment = (
                    WD_ALIGN_PARAGRAPH.LEFT
                )
            else:
                paragraph.alignment = (
                    WD_ALIGN_PARAGRAPH.CENTER
                )

            run = paragraph.add_run(
                str(value)
            )

            set_run_font(
                run,
                9.5,
            )

            cell.vertical_alignment = (
                WD_ALIGN_VERTICAL.CENTER
            )

            set_cell_margins(
                cell
            )

    if rows:
        for cell in table.rows[
            -1
        ].cells:
            set_cell_border(
                cell,
                bottom=True,
            )

    note_paragraph = (
        document.add_paragraph()
    )

    note_paragraph.paragraph_format.space_before = Pt(
        4
    )

    note_run = note_paragraph.add_run(
        "Note. "
    )

    set_run_font(
        note_run,
        9.5,
        italic=True,
    )

    body_run = note_paragraph.add_run(
        note
    )

    set_run_font(
        body_run,
        9.5,
    )


def table_filename(
    number_value: int,
    title: str,
) -> str:
    slug = re.sub(
        r"[^A-Za-z0-9]+",
        "_",
        title,
    ).strip("_")

    return (
        f"APA_Table_{number_value}_"
        f"{slug}.csv"
    )


def create_html(
    tables: list[dict[str, Any]],
) -> str:
    parts = [
        "<!doctype html>",
        "<html>",
        "<head>",
        '<meta charset="utf-8">',
        "<title>SemantiGuard Phase 9 APA Tables</title>",
        "<style>",
        "body {",
        "  font-family: 'Times New Roman', serif;",
        "  font-size: 12pt;",
        "  margin: 1in;",
        "  color: #000;",
        "}",
        ".apa-table {",
        "  margin-bottom: 42px;",
        "  page-break-after: always;",
        "}",
        ".table-number {",
        "  font-weight: bold;",
        "  margin-bottom: 2px;",
        "}",
        ".table-title {",
        "  font-style: italic;",
        "  margin-top: 0;",
        "  margin-bottom: 8px;",
        "}",
        "table {",
        "  width: 100%;",
        "  border-collapse: collapse;",
        "  border-top: 1.5px solid #000;",
        "  border-bottom: 1.5px solid #000;",
        "  font-size: 10pt;",
        "}",
        "th {",
        "  border-bottom: 1px solid #000;",
        "  font-weight: bold;",
        "  text-align: center;",
        "  padding: 4px 6px;",
        "}",
        "td {",
        "  border: none;",
        "  padding: 4px 6px;",
        "  text-align: center;",
        "  vertical-align: top;",
        "}",
        "td:first-child {",
        "  text-align: left;",
        "}",
        ".note {",
        "  font-size: 10pt;",
        "  margin-top: 5px;",
        "}",
        ".note-label {",
        "  font-style: italic;",
        "}",
        "</style>",
        "</head>",
        "<body>",
    ]

    for table in tables:
        parts.append(
            '<section class="apa-table">'
        )

        parts.append(
            '<div class="table-number">'
            f"Table {table['number']}"
            "</div>"
        )

        parts.append(
            '<div class="table-title">'
            f"{html.escape(table['title'])}"
            "</div>"
        )

        parts.append("<table>")
        parts.append("<thead><tr>")

        for header_text in table[
            "headers"
        ]:
            parts.append(
                "<th>"
                f"{html.escape(str(header_text))}"
                "</th>"
            )

        parts.append("</tr></thead>")
        parts.append("<tbody>")

        for row in table["rows"]:
            parts.append("<tr>")

            for value in row:
                parts.append(
                    "<td>"
                    f"{html.escape(str(value))}"
                    "</td>"
                )

            parts.append("</tr>")

        parts.append("</tbody></table>")

        parts.append(
            '<div class="note">'
            '<span class="note-label">'
            "Note.</span> "
            f"{html.escape(table['note'])}"
            "</div>"
        )

        parts.append("</section>")

    parts.extend(
        [
            "</body>",
            "</html>",
        ]
    )

    return "\n".join(parts)


def main() -> int:
    if len(sys.argv) != 5:
        raise SystemExit(
            "Usage: build_phase9_manuscript_tables.py "
            "<primary_dir> <sensitivity_dir> "
            "<sap_dir> <output_dir>"
        )

    primary_dir = Path(
        sys.argv[1]
    ).resolve()

    sensitivity_dir = Path(
        sys.argv[2]
    ).resolve()

    sap_dir = Path(
        sys.argv[3]
    ).resolve()

    output_dir = Path(
        sys.argv[4]
    ).resolve()

    source_dir = (
        output_dir /
        "apa_table_sources"
    )

    output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    source_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    plan_path = (
        sap_dir /
        "FROZEN_STATISTICAL_ANALYSIS_PLAN.json"
    )

    primary_validation_path = (
        primary_dir /
        "stage3b1_analysis_validation.json"
    )

    sensitivity_validation_path = (
        sensitivity_dir /
        "stage3b2_analysis_validation.json"
    )

    plan = json.loads(
        plan_path.read_text(
            encoding="utf-8"
        )
    )

    primary_validation = json.loads(
        primary_validation_path.read_text(
            encoding="utf-8"
        )
    )

    sensitivity_validation = json.loads(
        sensitivity_validation_path.read_text(
            encoding="utf-8"
        )
    )

    assert plan["status"] == "FROZEN"
    assert plan["trial_rows"] == 382
    assert primary_validation["pass"] is True
    assert sensitivity_validation["pass"] is True
    assert primary_validation[
        "generated_registered_contrasts"
    ] == 37
    assert sensitivity_validation[
        "population_sensitivity_rows"
    ] == 74

    _, primary_results = read_csv(
        primary_dir /
        "frozen_contrast_results.csv"
    )

    _, baseline_results = read_csv(
        primary_dir /
        "baseline_paired_effects_long.csv"
    )

    _, cost_summary = read_csv(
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

    _, threshold_summary = read_csv(
        primary_dir /
        "threshold_summary.csv"
    )

    _, dynamic_summary = read_csv(
        primary_dir /
        "dynamic_refill_summary.csv"
    )

    _, pulse_summary = read_csv(
        primary_dir /
        "pulse_recovery_summary.csv"
    )

    _, mixed_summary = read_csv(
        primary_dir /
        "mixed_workload_summary.csv"
    )

    _, sensitivity_results = read_csv(
        sensitivity_dir /
        "population_sensitivity_contrast_results.csv"
    )

    _, sensitivity_summary = read_csv(
        sensitivity_dir /
        "population_sensitivity_summary.csv"
    )

    reference_summary = json.loads(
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

    assert len(primary_results) == 37
    assert len(sensitivity_results) == 74
    assert len(cost_summary) == 19
    assert len(threshold_summary) == 8
    assert len(dynamic_summary) == 12
    assert len(pulse_summary) == 3
    assert len(mixed_summary) == 6

    primary_by_id = {
        row["contrast_id"]: row
        for row in primary_results
    }

    assert len(primary_by_id) == 37

    # -------------------------------------------------
    # Unified manuscript result registry.
    # -------------------------------------------------

    registry_rows: list[
        dict[str, Any]
    ] = []

    for row in primary_results:
        registry_rows.append(
            {
                "source_stage": (
                    "Stage 3B1"
                ),
                "analysis_population": (
                    "PRIMARY_ALL_ELIGIBLE"
                ),
                "contrast_id": row[
                    "contrast_id"
                ],
                "suite": row["suite"],
                "role": row["role"],
                "status": "ESTIMATED",
                "n_units": row[
                    "n_units"
                ],
                "estimate": row[
                    "estimate"
                ],
                "ci95_low": row[
                    "ci95_low"
                ],
                "ci95_high": row[
                    "ci95_high"
                ],
                "p_raw": row[
                    "p_raw"
                ],
                "p_holm": row[
                    "p_holm"
                ],
                "comparison": row[
                    "comparison"
                ],
            }
        )

    for row in sensitivity_results:
        registry_rows.append(
            {
                "source_stage": (
                    "Stage 3B2"
                ),
                "analysis_population": row[
                    "analysis_population"
                ],
                "contrast_id": row[
                    "contrast_id"
                ],
                "suite": row["suite"],
                "role": row["role"],
                "status": row[
                    "status"
                ],
                "n_units": row[
                    "n_units"
                ],
                "estimate": row[
                    "estimate"
                ],
                "ci95_low": row[
                    "ci95_low"
                ],
                "ci95_high": row[
                    "ci95_high"
                ],
                "p_raw": row[
                    "p_raw"
                ],
                "p_holm": row[
                    "p_holm"
                ],
                "comparison": row[
                    "comparison"
                ],
            }
        )

    write_csv(
        output_dir /
        "manuscript_result_registry.csv",
        [
            "source_stage",
            "analysis_population",
            "contrast_id",
            "suite",
            "role",
            "status",
            "n_units",
            "estimate",
            "ci95_low",
            "ci95_high",
            "p_raw",
            "p_holm",
            "comparison",
        ],
        registry_rows,
    )

    # -------------------------------------------------
    # Table 1.
    # -------------------------------------------------

    table1_rows = [
        [
            "Cost sweep",
            "57",
            "19 R levels; 3 trials per level",
            "Declared packet cost",
            "Trial",
        ],
        [
            "Threshold",
            "40",
            "8 R levels; 5 repetition blocks",
            "SALR admission percentage",
            "Trial; repetition used as block",
        ],
        [
            "Benign baselines",
            "60",
            "30 guarded-versus-vanilla paired blocks",
            "Legitimate drop percentage",
            "Traffic-by-repetition pair",
        ],
        [
            "Dynamic refill",
            "120",
            "12 R-by-refill cells; 10 repetition blocks",
            "SALR drop percentage",
            "Trial; repetition used as block",
        ],
        [
            "Pulse recovery",
            "15",
            "3 gap levels; 5 trials per gap; 135 burst windows",
            "Median post-gap admission percentage",
            "Trial after within-trial burst summarization",
        ],
        [
            "Mixed workload",
            "90",
            "30 shared-reference groups; 60 guarded comparisons",
            "TCP throughput retention",
            "Comparison clustered by pair_id",
        ],
    ]

    table1 = {
        "number": 1,
        "title": (
            "Experimental Design, Analytical Units, "
            "and Analysis Populations"
        ),
        "headers": [
            "Suite",
            "Trials",
            "Design structure",
            "Primary outcome",
            "Inferential unit",
        ],
        "rows": table1_rows,
        "note": (
            "The primary population contained all 382 eligible trials. "
            "Sensitivity populations contained 279 VALID-only trials and "
            "379 generator-clean trials. Telemetry observations and pulse "
            "bursts were not treated as independent inferential units."
        ),
    }

    # -------------------------------------------------
    # Table 2.
    # -------------------------------------------------

    baseline_labels = {
        "BASELINE_FALSE_DROP_TCP_IPERF": (
            "TCP",
            "Legitimate drop percentage",
        ),
        "BASELINE_FALSE_DROP_UDP_IPERF": (
            "UDP",
            "Legitimate drop percentage",
        ),
        "BASELINE_FALSE_DROP_PING": (
            "Ping",
            "Legitimate drop percentage",
        ),
        "BASELINE_TCP_THROUGHPUT": (
            "TCP",
            "Receiver throughput",
        ),
        "BASELINE_TCP_RETRANSMITS": (
            "TCP",
            "Retransmissions",
        ),
        "BASELINE_UDP_THROUGHPUT": (
            "UDP",
            "Receiver throughput",
        ),
        "BASELINE_UDP_LOSS": (
            "UDP",
            "Packet loss percentage",
        ),
        "BASELINE_UDP_JITTER": (
            "UDP",
            "Jitter",
        ),
        "BASELINE_PING_RTT": (
            "Ping",
            "Average round-trip time",
        ),
        "BASELINE_PING_LOSS": (
            "Ping",
            "Packet loss percentage",
        ),
    }

    baseline_order = list(
        baseline_labels
    )

    table2_rows = []

    for contrast_id in baseline_order:
        result = primary_by_id[
            contrast_id
        ]

        traffic, outcome = baseline_labels[
            contrast_id
        ]

        table2_rows.append(
            [
                traffic,
                outcome,
                result["role"].title(),
                format_integer(
                    result["n_units"]
                ),
                format_number(
                    result["estimate"]
                ),
                format_ci(
                    result["ci95_low"],
                    result["ci95_high"],
                ),
                format_p(
                    result["p_holm"]
                ),
            ]
        )

    table2 = {
        "number": 2,
        "title": (
            "Guarded-versus-Vanilla Benign Baseline Effects"
        ),
        "headers": [
            "Traffic",
            "Outcome",
            "Role",
            "Pairs",
            "Median difference",
            "95% CI",
            "Holm-adjusted p",
        ],
        "rows": table2_rows,
        "note": (
            "Differences are guarded minus vanilla. Positive values do "
            "not have a uniform interpretation across outcomes; for "
            "example, positive throughput differences and positive "
            "latency or loss differences represent different directions "
            "of performance. Confidence intervals are percentile "
            "bootstrap intervals based on paired repetition blocks."
        ),
    }

    # -------------------------------------------------
    # Table 3.
    # -------------------------------------------------

    table3_rows = [
        [
            "Cost sweep",
            "R = 0-255",
            "57",
            (
                f"Cost = "
                f"{format_number(cost_validation['inferred_base_cost'], 0)} "
                "x (R + 1); exact for every trial"
            ),
            "",
            "",
        ]
    ]

    for row in sorted(
        threshold_summary,
        key=lambda item: float(
            item["R"]
        ),
    ):
        table3_rows.append(
            [
                "Threshold conditions",
                f"R = {format_integer(row['R'])}",
                format_integer(
                    row["trials"]
                ),
                (
                    f"{format_percent(row['median_admission_percent'])}%"
                ),
                format_ci(
                    row["ci95_low"],
                    row["ci95_high"],
                ),
                "",
            ]
        )

    threshold_result = primary_by_id[
        "THRESHOLD_R099_VS_R100"
    ]

    table3_rows.append(
        [
            "Primary boundary contrast",
            "R = 99 minus R = 100",
            format_integer(
                threshold_result[
                    "n_units"
                ]
            ),
            format_number(
                threshold_result[
                    "estimate"
                ]
            ),
            format_ci(
                threshold_result[
                    "ci95_low"
                ],
                threshold_result[
                    "ci95_high"
                ],
            ),
            format_p(
                threshold_result[
                    "p_holm"
                ]
            ),
        ]
    )

    table3 = {
        "number": 3,
        "title": (
            "Declared-Cost Sweep and SALR Admission Boundary"
        ),
        "headers": [
            "Panel",
            "Condition or contrast",
            "n",
            "Estimate",
            "95% CI",
            "Holm-adjusted p",
        ],
        "rows": table3_rows,
        "note": (
            "Threshold-condition estimates are median SALR admission "
            "percentages. The boundary contrast is the paired median "
            "percentage-point difference between R = 99 and R = 100. "
            "The deterministic declared-cost identity was evaluated "
            "without an inferential p value."
        ),
    }

    # -------------------------------------------------
    # Table 4.
    # -------------------------------------------------

    table4_rows = []

    for row in sorted(
        dynamic_summary,
        key=lambda item: (
            float(
                item["R"]
            ),
            item[
                "refill_regime"
            ],
        ),
    ):
        table4_rows.append(
            [
                "Condition",
                format_integer(
                    row["R"]
                ),
                clean_label(
                    row[
                        "refill_regime"
                    ]
                ),
                format_integer(
                    row["trials"]
                ),
                (
                    f"{format_percent(row['median_drop_percent'])}%"
                ),
                format_ci(
                    row["ci95_low"],
                    row["ci95_high"],
                ),
                "",
            ]
        )

    dynamic_contrasts = [
        row
        for row in primary_results
        if row["suite"]
        == "dynamic_refill"
    ]

    for row in sorted(
        dynamic_contrasts,
        key=lambda item: item[
            "contrast_id"
        ],
    ):
        matched = re.search(
            r"R(\d{3})_(LOW|NEAR|HIGH)_VS_ZERO",
            row["contrast_id"],
        )

        if matched is None:
            raise AssertionError(
                row["contrast_id"]
            )

        table4_rows.append(
            [
                "Planned contrast",
                str(
                    int(
                        matched.group(1)
                    )
                ),
                (
                    f"{matched.group(2).title()} "
                    "minus Zero"
                ),
                format_integer(
                    row["n_units"]
                ),
                format_number(
                    row["estimate"]
                ),
                format_ci(
                    row["ci95_low"],
                    row["ci95_high"],
                ),
                format_p(
                    row["p_holm"]
                ),
            ]
        )

    table4 = {
        "number": 4,
        "title": (
            "Dynamic-Refill SALR Drop Outcomes"
        ),
        "headers": [
            "Panel",
            "R",
            "Refill condition or contrast",
            "n",
            "Estimate",
            "95% CI",
            "Holm-adjusted p",
        ],
        "rows": table4_rows,
        "note": (
            "Condition estimates are median SALR drop percentages. "
            "Planned contrasts are paired median percentage-point "
            "differences between each nonzero refill regime and zero "
            "refill at the same R value. Repetition was retained as the "
            "blocking unit."
        ),
    }

    # -------------------------------------------------
    # Table 5.
    # -------------------------------------------------

    table5_rows = []

    for row in sorted(
        pulse_summary,
        key=lambda item: float(
            item[
                "gap_seconds"
            ]
        ),
    ):
        table5_rows.append(
            [
                "Gap condition",
                (
                    f"{format_number(row['gap_seconds'], 1)} s"
                ),
                format_integer(
                    row["trials"]
                ),
                (
                    f"{format_percent(row['median_trial_post_gap_admission_percent'])}%"
                ),
                format_ci(
                    row["ci95_low"],
                    row["ci95_high"],
                ),
                "",
            ]
        )

    pulse_contrasts = [
        row
        for row in primary_results
        if row["suite"]
        == "pulse_recovery"
    ]

    pulse_order = [
        "PULSE_ORDERED_GAP_TREND",
        "PULSE_GAP_0P1_VS_0P5",
        "PULSE_GAP_0P1_VS_2P0",
        "PULSE_GAP_0P5_VS_2P0",
    ]

    for contrast_id in pulse_order:
        row = primary_by_id[
            contrast_id
        ]

        if contrast_id == (
            "PULSE_ORDERED_GAP_TREND"
        ):
            label = (
                "Ordered association with log10 gap"
            )
        else:
            label = (
                row["comparison"]
                .replace(
                    "gap ",
                    "",
                )
            )

        table5_rows.append(
            [
                "Registered contrast",
                label,
                format_integer(
                    row["n_units"]
                ),
                format_number(
                    row["estimate"],
                    3,
                ),
                format_ci(
                    row["ci95_low"],
                    row["ci95_high"],
                    3,
                ),
                format_p(
                    row["p_holm"]
                ),
            ]
        )

    table5 = {
        "number": 5,
        "title": (
            "Event-Aligned Pulse-Recovery Outcomes"
        ),
        "headers": [
            "Panel",
            "Gap or contrast",
            "n",
            "Estimate",
            "95% CI",
            "Holm-adjusted p",
        ],
        "rows": table5_rows,
        "note": (
            "Each trial-level outcome is the median admission percentage "
            "across its nine event-aligned post-gap bursts. All 135 burst "
            "windows had a unique deterministic telemetry pair, invariant "
            "admitted/dropped composition, and exact 100-packet accounting. "
            "The ordered-association estimate is Spearman rho; pairwise "
            "estimates are median differences between gap groups."
        ),
    }

    # -------------------------------------------------
    # Table 6.
    # -------------------------------------------------

    table6_rows = []

    for row in sorted(
        mixed_summary,
        key=lambda item: (
            float(
                item["R"]
            ),
            item[
                "refill_regime"
            ],
        ),
    ):
        contrast_id = (
            f"MIX_R"
            f"{int(float(row['R'])):03d}_"
            f"{row['refill_regime'].upper()}_"
            "VS_100PCT"
        )

        contrast = primary_by_id[
            contrast_id
        ]

        table6_rows.append(
            [
                "Condition",
                format_integer(
                    row["R"]
                ),
                clean_label(
                    row[
                        "refill_regime"
                    ]
                ),
                format_integer(
                    row[
                        "comparisons"
                    ]
                ),
                (
                    f"{format_percent(row['median_retention_percent'])}%"
                ),
                format_ci(
                    row["ci95_low"],
                    row["ci95_high"],
                ),
                format_p(
                    contrast[
                        "p_holm"
                    ]
                ),
            ]
        )

    mixed_secondary = [
        row
        for row in primary_results
        if (
            row["suite"] == "mixed"
            and row["role"]
            == "secondary"
        )
    ]

    for row in sorted(
        mixed_secondary,
        key=lambda item: item[
            "contrast_id"
        ],
    ):
        table6_rows.append(
            [
                "Secondary contrast",
                "",
                row["comparison"],
                format_integer(
                    row["n_units"]
                ),
                format_number(
                    row["estimate"]
                ),
                format_ci(
                    row["ci95_low"],
                    row["ci95_high"],
                ),
                format_p(
                    row["p_holm"]
                ),
            ]
        )

    table6 = {
        "number": 6,
        "title": (
            "Mixed-Workload TCP Throughput Retention"
        ),
        "headers": [
            "Panel",
            "R",
            "Refill condition or contrast",
            "n",
            "Estimate",
            "95% CI",
            "Holm-adjusted p",
        ],
        "rows": table6_rows,
        "note": (
            "Condition estimates are guarded receiver throughput as a "
            "percentage of the shared vanilla reference. Condition p "
            "values test deviation from 100%. The 60 guarded comparisons "
            "were clustered within 30 pair_id reference groups; shared "
            "vanilla trials were not treated as independent observations."
        ),
    }

    # -------------------------------------------------
    # Table 7.
    # -------------------------------------------------

    table7_rows = []

    for row in sensitivity_summary:
        population_label = {
            "SENSITIVITY_VALID_ONLY": (
                "VALID-only"
            ),
            "SENSITIVITY_GENERATOR_CLEAN": (
                "Generator-clean"
            ),
        }.get(
            row[
                "analysis_population"
            ],
            row[
                "analysis_population"
            ],
        )

        table7_rows.append(
            [
                "Population sensitivity",
                population_label,
                format_integer(
                    row["trials"]
                ),
                (
                    f"{format_integer(row['estimated_contrasts'])} "
                    "estimated; "
                    f"{format_integer(row['suppressed_contrasts'])} "
                    "suppressed"
                ),
                (
                    f"Direction stable: "
                    f"{format_integer(row['direction_stable_contrasts'])}; "
                    f"Holm-status stable: "
                    f"{format_integer(row['holm_significance_stable_contrasts'])}"
                ),
                "",
            ]
        )

    criteria = reference_summary[
        "scientific_criteria"
    ]

    table7_rows.append(
        [
            "Reference model",
            "Overall",
            format_integer(
                reference_summary[
                    "reference_model_flagged_trials"
                ]
            ),
            (
                "Canonical MAE = "
                f"{format_number(criteria['canonical_global_mae_pp'], 3)} pp"
            ),
            (
                "Historical MAE = "
                f"{format_number(criteria['historical_global_mae_pp'], 3)} pp"
            ),
            (
                "PCAP/switch exact for all: "
                f"{yes_no(criteria['pcap_switch_count_exact_all'])}; "
                "all criteria passed: "
                f"{yes_no(criteria['confirmatory_criteria_all_pass'])}"
            ),
        ]
    )

    for row in sorted(
        reference_conditions,
        key=lambda item: (
            item["suite"],
            item[
                "refill_regime"
            ],
        ),
    ):
        table7_rows.append(
            [
                "Reference-model condition",
                (
                    f"{clean_label(row['suite'])}; "
                    f"{clean_label(row['refill_regime'])}"
                ),
                format_integer(
                    row["trials"]
                ),
                (
                    "Canonical exact-count rate: "
                    f"{format_proportion_percent(row['canonical_exact_count_rate'])}"
                ),
                (
                    "Canonical MAE: "
                    f"{format_number(row['canonical_mean_absolute_admission_error_pp'], 3)} pp; "
                    "historical MAE: "
                    f"{format_number(row['historical_mean_absolute_admission_error_pp'], 3)} pp"
                ),
                (
                    "Criterion pass rate: "
                    f"{format_proportion_percent(row['criterion_pass_rate'])}"
                ),
            ]
        )

    table7 = {
        "number": 7,
        "title": (
            "Population Sensitivity and PCAP Reference-Model Results"
        ),
        "headers": [
            "Panel",
            "Population or condition",
            "n",
            "Primary result",
            "Comparison result",
            "Additional status",
        ],
        "rows": table7_rows,
        "note": (
            "Suppressed sensitivity contrasts had fewer than five "
            "independent trials, pairs, or blocks and were not imputed. "
            "The reference-model analysis used ingress PCAP timing as a "
            "sensitivity source; BMv2 switch counters remained the primary "
            "outcome source. Failure of universal agreement criteria is a "
            "scientific sensitivity result, not an execution failure. "
            "MAE = mean absolute admission error; pp = percentage points."
        ),
    }

    tables = [
        table1,
        table2,
        table3,
        table4,
        table5,
        table6,
        table7,
    ]

    assert [
        table["number"]
        for table in tables
    ] == list(
        range(1, 8)
    )

    # -------------------------------------------------
    # Write APA table source CSVs.
    # -------------------------------------------------

    table_manifest_rows = []

    for table in tables:
        filename = table_filename(
            table["number"],
            table["title"],
        )

        path = (
            source_dir /
            filename
        )

        source_rows = [
            dict(
                zip(
                    table[
                        "headers"
                    ],
                    row,
                )
            )
            for row in table[
                "rows"
            ]
        ]

        write_csv(
            path,
            table["headers"],
            source_rows,
        )

        table_manifest_rows.append(
            {
                "table_number": (
                    table["number"]
                ),
                "title": table[
                    "title"
                ],
                "source_csv": (
                    str(
                        path.relative_to(
                            output_dir
                        )
                    )
                ),
                "data_rows": len(
                    table["rows"]
                ),
                "note": table[
                    "note"
                ],
            }
        )

    write_csv(
        output_dir /
        "apa_table_manifest.csv",
        [
            "table_number",
            "title",
            "source_csv",
            "data_rows",
            "note",
        ],
        table_manifest_rows,
    )

    # -------------------------------------------------
    # Combined Word document.
    # -------------------------------------------------

    document = Document()
    configure_document(
        document
    )

    heading = document.add_paragraph()

    heading.alignment = (
        WD_ALIGN_PARAGRAPH.CENTER
    )

    heading_run = heading.add_run(
        "SemantiGuard Phase 9 APA Tables"
    )

    set_run_font(
        heading_run,
        14,
        bold=True,
    )

    subtitle = document.add_paragraph()

    subtitle.alignment = (
        WD_ALIGN_PARAGRAPH.CENTER
    )

    subtitle_run = subtitle.add_run(
        "Manuscript extraction from the frozen "
        "Stage 3B analyses"
    )

    set_run_font(
        subtitle_run,
        11,
        italic=True,
    )

    document.add_page_break()

    for index, table in enumerate(
        tables
    ):
        add_apa_table(
            document,
            table["number"],
            table["title"],
            table["headers"],
            table["rows"],
            table["note"],
        )

        if index < len(tables) - 1:
            document.add_page_break()

    docx_path = (
        output_dir /
        "SemantiGuard_Phase9_APA_Tables.docx"
    )

    document.save(
        docx_path
    )

    # -------------------------------------------------
    # HTML preview.
    # -------------------------------------------------

    html_path = (
        output_dir /
        "SemantiGuard_Phase9_APA_Tables.html"
    )

    html_path.write_text(
        create_html(
            tables
        ),
        encoding="utf-8",
    )

    # -------------------------------------------------
    # Neutral manuscript extraction fact sheet.
    # -------------------------------------------------

    fact_lines = [
        "# SemantiGuard Phase 9 Results Extraction Fact Sheet",
        "",
        "## Analysis status",
        "",
        "- Frozen primary population: 382 trials.",
        "- Frozen registered primary-analysis contrasts: 37.",
        "- VALID-only sensitivity population: 279 trials.",
        "- Generator-clean sensitivity population: 379 trials.",
        "- Reference-model sensitivity population: 102 flagged trials.",
        "- Pulse-recovery derivation: 135 exact event-aligned burst windows summarized into 15 trial-level outcomes.",
        "- Mixed-workload structure: 60 guarded comparisons clustered within 30 shared-reference groups.",
        "",
        "## Manuscript tables",
        "",
    ]

    for table in tables:
        fact_lines.append(
            f"- Table {table['number']}: "
            f"{table['title']} "
            f"({len(table['rows'])} data rows)."
        )

    fact_lines.extend(
        [
            "",
            "## Interpretation boundary",
            "",
            "This extraction contains validated numerical results and "
            "table-ready labels. It does not contain discussion, causal "
            "interpretation, or claims beyond the frozen analyses.",
            "",
            "## Figure-production status",
            "",
            "No figures were generated during Stage 3C1. Figure generation "
            "is reserved for Stage 3C2 under the frozen TIFF specification.",
        ]
    )

    (
        output_dir /
        "MANUSCRIPT_RESULTS_FACT_SHEET.md"
    ).write_text(
        "\n".join(
            fact_lines
        ) + "\n",
        encoding="utf-8",
    )

    # -------------------------------------------------
    # Freeze high-definition TIFF specification.
    # -------------------------------------------------

    figure_specification = {
        "schema_version": 1,
        "status": (
            "FROZEN_NOT_GENERATED"
        ),
        "generation_stage": (
            "Stage 3C2"
        ),
        "output_extension": ".tif",
        "output_format": "TIFF",
        "resolution_dpi": 600,
        "compression": "tiff_lzw",
        "background": "white",
        "color_mode": "RGB",
        "font_family": (
            "Times New Roman"
        ),
        "minimum_font_size_pt": 9,
        "single_column_width_inches": 3.5,
        "double_column_width_inches": 7.2,
        "line_width_points_minimum": 0.8,
        "antialiasing": True,
        "transparent_background": False,
        "required_figures": [
            {
                "figure_id": "FIGURE_1",
                "filename": (
                    "Figure_1_Cost_Threshold.tif"
                ),
                "width_class": (
                    "double_column"
                ),
                "content": (
                    "Declared cost and admission "
                    "boundary across R."
                ),
            },
            {
                "figure_id": "FIGURE_2",
                "filename": (
                    "Figure_2_Dynamic_Refill.tif"
                ),
                "width_class": (
                    "double_column"
                ),
                "content": (
                    "Dynamic-refill SALR drop "
                    "percentage by R and regime."
                ),
            },
            {
                "figure_id": "FIGURE_3",
                "filename": (
                    "Figure_3_Pulse_Recovery.tif"
                ),
                "width_class": (
                    "single_column"
                ),
                "content": (
                    "Trial-level pulse recovery "
                    "by configured inter-burst gap."
                ),
            },
            {
                "figure_id": "FIGURE_4",
                "filename": (
                    "Figure_4_Mixed_Throughput_Retention.tif"
                ),
                "width_class": (
                    "double_column"
                ),
                "content": (
                    "Clustered mixed-workload TCP "
                    "throughput retention."
                ),
            },
            {
                "figure_id": "FIGURE_S1",
                "filename": (
                    "Figure_S1_Reference_Model.tif"
                ),
                "width_class": (
                    "double_column"
                ),
                "content": (
                    "Canonical and historical PCAP "
                    "reference-model agreement."
                ),
            },
        ],
        "matplotlib_save_rule": (
            "savefig(path, format='tiff', dpi=600, "
            "bbox_inches='tight', facecolor='white', "
            "pil_kwargs={'compression': 'tiff_lzw'})"
        ),
    }

    (
        output_dir /
        "FROZEN_TIFF_FIGURE_SPECIFICATION.json"
    ).write_text(
        json.dumps(
            figure_specification,
            indent=2,
            sort_keys=True,
        ) + "\n",
        encoding="utf-8",
    )

    # -------------------------------------------------
    # Validate document structure.
    # -------------------------------------------------

    reopened = Document(
        docx_path
    )

    assert len(
        reopened.tables
    ) == 7

    tif_files = list(
        output_dir.rglob(
            "*.tif"
        )
    )

    assert len(
        tif_files
    ) == 0

    assert figure_specification[
        "resolution_dpi"
    ] == 600

    assert figure_specification[
        "compression"
    ] == "tiff_lzw"

    assert figure_specification[
        "output_extension"
    ] == ".tif"

    validation = {
        "schema_version": 1,
        "created_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "status": "PASS",
        "frozen_primary_analysis_verified": True,
        "frozen_sensitivity_analysis_verified": True,
        "primary_trials": 382,
        "primary_contrasts": 37,
        "sensitivity_result_rows": 74,
        "apa_tables": 7,
        "docx_tables": len(
            reopened.tables
        ),
        "table_source_csv_files": len(
            list(
                source_dir.glob(
                    "*.csv"
                )
            )
        ),
        "figures_generated": len(
            tif_files
        ),
        "figure_format_frozen": "TIFF",
        "figure_extension_frozen": ".tif",
        "figure_resolution_dpi_frozen": 600,
        "figure_compression_frozen": (
            "tiff_lzw"
        ),
        "manuscript_interpretation_generated": False,
        "failed_checks": 0,
        "pass": True,
    }

    (
        output_dir /
        "stage3c1_extraction_validation.json"
    ).write_text(
        json.dumps(
            validation,
            indent=2,
            sort_keys=True,
        ) + "\n",
        encoding="utf-8",
    )

    summary_lines = [
        (
            "PHASE 9 STAGE 3C1 — "
            "MANUSCRIPT EXTRACTION AND APA TABLES"
        ),
        "=" * 72,
        "Frozen primary analysis: VERIFIED",
        "Frozen sensitivity analysis: VERIFIED",
        "Primary trials represented: 382",
        "Primary contrasts represented: 37",
        "Sensitivity result rows represented: 74",
        "APA manuscript tables generated: 7",
        "Combined DOCX tables: 7",
        (
            "Machine-readable table CSV files: "
            f"{len(list(source_dir.glob('*.csv')))}"
        ),
        "Figures generated in Stage 3C1: 0",
        "Future figure format: TIFF (.tif)",
        "Future figure resolution: 600 dpi",
        "Future TIFF compression: LZW",
        "Manuscript interpretation generated: NO",
        "",
        (
            "PHASE 9 STAGE 3C1 "
            "MANUSCRIPT EXTRACTION: PASS"
        ),
    ]

    (
        output_dir /
        "stage3c1_extraction_summary.txt"
    ).write_text(
        "\n".join(
            summary_lines
        ) + "\n",
        encoding="utf-8",
    )

    source_hashes = {
        "frozen_plan": sha256_file(
            plan_path
        ),
        "primary_validation": sha256_file(
            primary_validation_path
        ),
        "sensitivity_validation": sha256_file(
            sensitivity_validation_path
        ),
        "primary_results": sha256_file(
            primary_dir /
            "frozen_contrast_results.csv"
        ),
        "sensitivity_results": sha256_file(
            sensitivity_dir /
            "population_sensitivity_contrast_results.csv"
        ),
        "reference_model_summary": sha256_file(
            sensitivity_dir /
            "reference_model_sensitivity_summary.json"
        ),
    }

    (
        output_dir /
        "stage3c1_source_fingerprints.json"
    ).write_text(
        json.dumps(
            source_hashes,
            indent=2,
            sort_keys=True,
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
  "$OUT/build_phase9_manuscript_tables.py"

python3 \
  "$OUT/build_phase9_manuscript_tables.py" \
  "$PRIMARY" \
  "$SENSITIVITY" \
  "$SAP" \
  "$OUT"

cp "$0" \
  "$OUT/phase9_stage3c1_manuscript_extraction_driver.sh"

echo
echo "Capturing Stage 3C1 input hashes..."

sha256sum \
  "$PLAN" \
  "$TABLE_FIGURE_MAP" \
  "$PRIMARY_RESULTS" \
  "$PRIMARY_VALIDATION" \
  "$SENSITIVITY_RESULTS" \
  "$SENSITIVITY_SUMMARY" \
  "$SENSITIVITY_VALIDATION" \
  "$REFERENCE_SUMMARY" \
  "$REFERENCE_CONDITIONS" \
  > "$OUT/stage3c1_input_sha256.txt"

echo
echo "Hashing Stage 3C1 outputs..."

(
  cd "$OUT"

  find . \
    -type f \
    ! -name 'stage3c1_extraction_sha256.txt' \
    -printf '%P\n' |
  sort |
  while IFS= read -r file
  do
      sha256sum "$file"
  done \
    > stage3c1_extraction_sha256.txt

  sha256sum -c \
    stage3c1_extraction_sha256.txt
)

echo
echo "Creating Stage 3C1 archive..."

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
echo "PHASE 9 STAGE 3C1 MANUSCRIPT EXTRACTION: COMPLETE"
echo "============================================================"
