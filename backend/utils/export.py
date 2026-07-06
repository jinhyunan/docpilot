from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from openpyxl import Workbook
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _normalize_source_keys(records: Sequence[dict[str, Any]]) -> list[str]:
    keys: set[str] = set()
    for record in records:
        source_data = record.get("source_data", {}) or {}
        if isinstance(source_data, dict):
            keys.update(str(key) for key in source_data.keys())
    return sorted(keys)


def export_review_records_to_excel(records: Sequence[dict[str, Any]], output_path: str | Path) -> str:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    source_keys = _normalize_source_keys(records)

    wb = Workbook()
    ws = wb.active
    ws.title = "Review"
    headers = ["record_id", "row_index", "status", "analysis_result"] + source_keys
    ws.append(headers)

    for record in records:
        source_data = record.get("source_data", {}) or {}
        row = [
            record.get("record_id", ""),
            record.get("row_index", ""),
            record.get("status", ""),
            record.get("analysis_result", ""),
        ]
        for key in source_keys:
            row.append(source_data.get(key, "") if isinstance(source_data, dict) else "")
        ws.append(row)

    wb.save(path)
    return str(path)


def _resolve_pdf_font() -> str:
    candidates = [
        ("MalgunGothic", "C:/Windows/Fonts/malgun.ttf"),
        ("MalgunGothic-Bold", "C:/Windows/Fonts/malgunbd.ttf"),
        ("AppleSDGothicNeo", "/System/Library/Fonts/AppleSDGothicNeo.ttc"),
        ("AppleGothic", "/System/Library/Fonts/Supplemental/AppleGothic.ttf"),
        ("AppleGothicBold", "/System/Library/Fonts/Supplemental/AppleGothic-Bold.ttf"),
        ("NanumGothic", "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"),
        ("NotoSansCJK", "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"),
        ("DejaVuSans", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    for font_name, font_path in candidates:
        path = Path(font_path)
        if not path.exists():
            continue
        try:
            if font_name in pdfmetrics.getRegisteredFontNames():
                return font_name
            pdfmetrics.registerFont(TTFont(font_name, str(path)))
            return font_name
        except Exception:  # noqa: BLE001
            continue
    return "Helvetica"


def export_review_records_to_pdf(records: Sequence[dict[str, Any]], output_path: str | Path) -> str:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    document = SimpleDocTemplate(str(path), pagesize=A4)
    styles = getSampleStyleSheet()
    pdf_font = _resolve_pdf_font()
    styles["Normal"].fontName = pdf_font
    styles["Heading2"].fontName = pdf_font
    styles["Heading2"].leading = 16

    styles["Normal"].leading = 11
    styles["Normal"].fontSize = 9
    story = [Paragraph("DocPilot Review Export", styles["Heading2"]), Spacer(1, 12)]

    table_data: list[list[str]] = [["Record ID", "Row", "Status", "Analysis Result"]]
    for record in records:
        table_data.append(
            [
                str(record.get("record_id", "")),
                str(record.get("row_index", "")),
                str(record.get("status", "")),
                str(record.get("analysis_result", ""))[:500],
            ]
        )

    table = Table(table_data, colWidths=[100, 50, 70, 300], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.black),
                ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTNAME", (0, 0), (-1, 0), pdf_font),
                ("FONTNAME", (0, 1), (-1, -1), pdf_font),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
            ]
        )
    )
    story.append(table)
    document.build(story)
    return str(path)
