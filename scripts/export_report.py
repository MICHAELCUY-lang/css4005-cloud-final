"""Export REPORT.md as a paginated PDF and render every page for inspection."""

import html
import re
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageOps
from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus import (
    Image as PdfImage,
)

OUT = Path("output/pdf")
PREVIEW = Path("tmp/pdfs")
INK = colors.HexColor("#142b3b")


def markup(text):
    text = html.escape(text)
    text = re.sub(r"`([^`]+)`", r'<font name="Courier">\1</font>', text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\[([^\]]+)\]\((https://[^)]+)\)", r'<link href="\2" color="#126E82">\1</link>', text)
    return text


def architecture():
    drawing = Drawing(475, 356)
    drawing.add(Rect(5, 80, 465, 270, fillColor=colors.HexColor("#f4f7f9"), strokeColor=INK))
    drawing.add(String(15, 337, "AWS Academy: VPC 10.42.0.0/16", fontSize=9, fillColor=INK))
    for x, zone in [(15, "us-east-1a"), (248, "us-east-1b")]:
        drawing.add(Rect(x, 95, 212, 200, fillColor=colors.white, strokeColor=colors.HexColor("#a4b5c1")))
        drawing.add(String(x + 10, 280, zone, fontName="Helvetica-Bold", fontSize=8, fillColor=INK))
    boxes = [
        (150, 305, 175, 23, "HTTPS ALB across both public subnets"),
        (25, 227, 192, 37, "Public 10.42.0.0/24\nALB + one NAT gateway"),
        (258, 227, 192, 37, "Public 10.42.1.0/24\nALB"),
        (25, 173, 192, 34, "App 10.42.10.0/24\nk3s server + agent A, Traefik"),
        (258, 173, 192, 34, "App 10.42.11.0/24\nk3s agent B, Traefik"),
        (25, 118, 192, 34, "DB 10.42.20.0/24\nPostgreSQL primary 10.42.20.10"),
        (258, 118, 192, 34, "DB 10.42.21.0/24\nPostgreSQL replica 10.42.21.10"),
        (5, 35, 110, 30, "Private S3\nattachments + backups"),
        (124, 35, 110, 30, "ECR\nimmutable SHA images"),
        (243, 35, 110, 30, "SSM\nSecureString + access"),
        (362, 35, 108, 30, "CloudWatch\nmetrics, logs, alarms"),
        (124, 0, 229, 23, "GitHub Actions: gates, ECR push, SSM deploy"),
    ]
    for x1, y1, x2, y2 in [
        (200, 305, 121, 264),
        (275, 305, 354, 264),
        (121, 227, 121, 207),
        (354, 227, 354, 207),
        (121, 173, 121, 152),
        (354, 173, 121, 152),
        (217, 135, 258, 135),
        (60, 80, 60, 65),
        (179, 80, 179, 65),
        (298, 80, 298, 65),
        (416, 80, 416, 65),
        (179, 23, 179, 35),
        (298, 23, 298, 35),
    ]:
        drawing.add(Line(x1, y1, x2, y2, strokeColor=INK, strokeWidth=1))
    for x, y, width, height, label in boxes:
        drawing.add(Rect(x, y, width, height, fillColor=colors.HexColor("#e5edf3"), strokeColor=INK))
        lines = label.split("\n")
        for number, line in enumerate(lines):
            baseline = y + height / 2 + (len(lines) - 1) * 4 - number * 9 - 2
            drawing.add(String(x + width / 2, baseline, line, textAnchor="middle", fontSize=7.2, fillColor=INK))
    drawing.add(
        String(
            237, 102, "Primary to replica: asynchronous WAL streaming", textAnchor="middle", fontSize=7, fillColor=INK
        )
    )
    drawing.add(
        String(
            237,
            84,
            "Private egress: NAT in A; S3 uses a gateway endpoint",
            textAnchor="middle",
            fontSize=7,
            fillColor=INK,
        )
    )
    return drawing


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    PREVIEW.mkdir(parents=True, exist_ok=True)
    styles = getSampleStyleSheet()
    styles.add(
        ParagraphStyle("ReportBody", fontName="Helvetica", fontSize=9.5, leading=13.5, textColor=INK, spaceAfter=6)
    )
    styles.add(ParagraphStyle("ReportCell", parent=styles["ReportBody"], fontSize=7.8, leading=10, spaceAfter=0))
    styles["Title"].textColor = INK
    styles["Title"].fontSize = 23
    styles["Title"].leading = 29
    styles["Title"].alignment = TA_CENTER
    styles["Heading1"].fontSize = 15
    styles["Heading1"].leading = 19
    styles["Heading1"].textColor = INK
    styles["Heading1"].spaceBefore = 16
    styles["Heading1"].keepWithNext = True
    styles["Heading2"].fontSize = 11
    styles["Heading2"].textColor = INK
    styles["Heading2"].keepWithNext = True
    story = []
    lines = Path("REPORT.md").read_text(encoding="utf-8").splitlines()
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if not line:
            index += 1
            continue
        if line.startswith("|"):
            rows = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                row = [cell.strip() for cell in lines[index].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-+:?", cell) for cell in row):
                    rows.append([Paragraph(markup(cell), styles["ReportCell"]) for cell in row])
                index += 1
            widths = [475 / len(rows[0])] * len(rows[0])
            if len(rows[0]) == 3:
                widths = [116, 116, 243]
            if len(rows[0]) == 4:
                widths = [83, 176, 70, 146]
            table = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
            table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e5edf3")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#becbd4")),
                        ("LEFTPADDING", (0, 0), (-1, -1), 7),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                        ("TOPPADDING", (0, 0), (-1, -1), 6),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ]
                )
            )
            if rows[0][0].getPlainText() in {"Pillar", "Baseline component"}:
                story.append(KeepTogether([table, Spacer(1, 8)]))
            else:
                story.extend([table, Spacer(1, 8)])
            continue
        if line.startswith("# "):
            story.extend(
                [
                    Paragraph(markup(line[2:]), styles["Title"]),
                    Paragraph("MICHAEL BRYAN MANDEY | S26078853 | CSS4005-ENG1", styles["ReportBody"]),
                    HRFlowable(width="100%", thickness=1, color=INK),
                    Spacer(1, 10),
                ]
            )
        elif line.startswith("## "):
            story.append(Paragraph(markup(line[3:]), styles["Heading1"]))
        elif line.startswith("### "):
            story.append(Paragraph(markup(line[4:]), styles["Heading2"]))
            if line == "### 2.1 Diagram":
                story.append(KeepTogether([architecture(), Spacer(1, 7)]))
        elif line.startswith("!["):
            match = re.fullmatch(r"!\[([^\]]+)\]\(([^)]+)\)", line)
            if not match:
                raise ValueError("Malformed report figure")
            figure = Path(match[2]).resolve()
            figure.relative_to(Path.cwd().resolve())
            with Image.open(figure) as source:
                width, height = source.size
            story.append(
                KeepTogether(
                    [
                        PdfImage(str(figure), width=475, height=475 * height / width),
                        Paragraph(markup(match[1]), styles["ReportCell"]),
                        Spacer(1, 10),
                    ]
                )
            )
        else:
            paragraph = [line]
            while (
                index + 1 < len(lines)
                and lines[index + 1].strip()
                and not lines[index + 1].startswith(("#", "|", "- ", "!["))
            ):
                index += 1
                paragraph.append(lines[index].strip())
            text = " ".join(paragraph)
            if text.startswith("- "):
                text = "&#8226; " + markup(text[2:])
            else:
                text = markup(text)
            body = Paragraph(text, styles["ReportBody"])
            story.append(KeepTogether([body]) if text.startswith("Keep the deployment") else body)
        index += 1

    def footer(canvas, doc):
        canvas.setFillColor(INK)
        canvas.setFont("Helvetica", 7)
        canvas.drawString(20 * mm, 14 * mm, "CSS4005 | ci-bryan-final | evidence status stated in each section")
        canvas.drawRightString(A4[0] - 20 * mm, 14 * mm, str(doc.page))

    target = OUT / "REPORT.pdf"
    document = SimpleDocTemplate(
        str(target),
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=17 * mm,
        bottomMargin=22 * mm,
        title="CSS4005 Final Project - Campus Library",
        author="MICHAEL BRYAN MANDEY",
    )
    document.build(story, onFirstPage=footer, onLaterPages=footer)
    pdf = pdfium.PdfDocument(str(target))
    thumbnails = []
    for number in range(len(pdf)):
        image = pdf[number].render(scale=1.5).to_pil()
        image.save(PREVIEW / f"report-{number + 1:02d}.png")
        image.thumbnail((398, 563))
        thumbnails.append(ImageOps.expand(image, border=4, fill="gray"))
    sheet = Image.new("RGB", (3 * 410, ((len(thumbnails) + 2) // 3) * 580), "#d8e0e6")
    for i, image in enumerate(thumbnails):
        sheet.paste(image, ((i % 3) * 410, (i // 3) * 580))
    sheet.save(PREVIEW / "report-contact-sheet.png")
    print(f"Exported {target.resolve()} ({len(pdf)} pages), rendered all pages for visual inspection")


if __name__ == "__main__":
    main()
