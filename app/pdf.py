"""PDF reports using ReportLab + Matplotlib."""
import io
from datetime import datetime

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet  # noqa: E402
from reportlab.lib.units import cm  # noqa: E402
from reportlab.platypus import (Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,  # noqa: E402
                                TableStyle)

from .config import PASS_MARK, TOPIC_CODES, TOPIC_NAMES  # noqa: E402

INK = colors.HexColor("#17233b")
BLUE = colors.HexColor("#2446c8")
RED = colors.HexColor("#c62828")
GREEN = colors.HexColor("#1b7f4c")
AMBER = colors.HexColor("#b26a00")
LINE = colors.HexColor("#c9d1de")
PAPER = colors.HexColor("#eef2f7")

RECOMMEND = {
    "algebra": "Revise algebraic expressions, substitution and factorisation with short daily practice sets.",
    "geometri": "Use diagram-based exercises on angles, polygons and coordinate geometry; ask students to draw and label.",
    "pecahan": "Practise converting between fractions, decimals and percentages using everyday examples.",
    "statistik": "Practise reading tables and graphs and computing mean, median and mode from small data sets.",
    "nombor": "Rebuild number-operation fundamentals first - several other topics depend on them.",
    "trigonometri": "Revise sine, cosine and tangent ratios in right-angled triangles; check geometry and algebra foundations.",
    "persamaan": "Practise solving linear equations step by step; reinforce the algebra foundation underneath.",
    "nisbah": "Use ratio tables and short word problems; reinforce fractions as the prerequisite.",
}

DISCLAIMER = ("This report is a preliminary AI-based indicator to support teacher judgement. It does not replace "
              "formal assessment. Probabilities estimate the chance a student will score below "
              f"{PASS_MARK} in a topic in the next assessment, based on the latest topic scores.")


def _styles():
    ss = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=ss["Title"], fontName="Helvetica-Bold", fontSize=19, textColor=INK,
                                alignment=0, spaceAfter=2),
        "sub": ParagraphStyle("s", parent=ss["Normal"], fontSize=9.5, textColor=colors.HexColor("#56627a")),
        "h2": ParagraphStyle("h2", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=12.5, textColor=INK,
                             spaceBefore=12, spaceAfter=5),
        "body": ParagraphStyle("b", parent=ss["Normal"], fontSize=9.5, leading=13.5, textColor=INK),
        "small": ParagraphStyle("sm", parent=ss["Normal"], fontSize=8, leading=11,
                                textColor=colors.HexColor("#56627a")),
        "cell": ParagraphStyle("c", parent=ss["Normal"], fontSize=9, leading=11.5, textColor=INK),
    }


def _png(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=170, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return buf


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.HexColor("#6b7589"))
    canvas.drawString(2 * cm, 1.2 * cm, "Diagno - AI-Powered Math Weakness Detection")
    canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"Page {doc.page}")
    canvas.restoreState()


def _risk_colour(risk):
    return {"High": RED, "Medium": AMBER}.get(risk, GREEN)


def _meta_table(rows, st):
    t = Table([[Paragraph(f"<b>{k}</b>", st["cell"]), Paragraph(str(v), st["cell"])] for k, v in rows],
              colWidths=[3.6 * cm, 13.4 * cm])
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    return t


def build_student_pdf(path, school, cls, teacher, entry, run_at):
    st = _styles()
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.8 * cm,
                            bottomMargin=2 * cm, title=f"Diagno report - {entry['name']}")
    story = [Paragraph("Student math weakness report", st["title"]),
             Paragraph(f"{school} &nbsp;|&nbsp; Generated {datetime.now():%d %b %Y, %H:%M}", st["sub"]),
             Spacer(1, 10),
             _meta_table([("Student", entry["name"]), ("Matric", entry.get("matric") or "-"),
                          ("Class", f"{cls.name} (Form {cls.form}, {cls.year})"), ("Teacher", teacher.name),
                          ("AI analysis run", run_at), ("Student group", entry["cluster_name"])], st),
             Spacer(1, 8)]

    risk = entry["risk"]
    box = Table([[Paragraph(f"<b>Risk level: <font color='{_risk_colour(risk).hexval().replace('0x', '#')}'>{risk}</font></b>"
                            f" &nbsp;&nbsp; {entry['n_weak']} of 8 topics flagged as weak", st["body"])]],
                colWidths=[17 * cm])
    box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), PAPER), ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                             ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    story += [box, Paragraph("Topic results", st["h2"])]

    data = [["Topic", "Latest score", "AI weak-risk", "Status"]]
    for c in TOPIC_CODES:
        t = entry["topics"][c]
        data.append([TOPIC_NAMES[c], f"{t['score']:.0f}", f"{t['prob'] * 100:.0f}%", "Weak" if t["weak"] else "OK"])
    tbl = Table(data, colWidths=[7 * cm, 3.2 * cm, 3.4 * cm, 3.4 * cm])
    style = [("BACKGROUND", (0, 0), (-1, 0), INK), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
             ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 9),
             ("GRID", (0, 0), (-1, -1), 0.4, LINE), ("ALIGN", (1, 0), (-1, -1), "CENTER"),
             ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
    for i, c in enumerate(TOPIC_CODES, start=1):
        weak = entry["topics"][c]["weak"]
        style += [("TEXTCOLOR", (3, i), (3, i), RED if weak else GREEN), ("FONTNAME", (3, i), (3, i), "Helvetica-Bold")]
        if weak:
            style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#fdecec")))
    tbl.setStyle(TableStyle(style))
    story += [tbl, Spacer(1, 8)]

    fig, ax = plt.subplots(figsize=(7.2, 3.1))
    names = [TOPIC_NAMES[c] for c in TOPIC_CODES]
    vals = [entry["topics"][c]["score"] for c in TOPIC_CODES]
    cols = ["#c62828" if entry["topics"][c]["weak"] else "#2446c8" for c in TOPIC_CODES]
    ax.barh(names[::-1], vals[::-1], color=cols[::-1], height=0.62)
    ax.axvline(PASS_MARK, color="#17233b", linestyle="--", linewidth=1)
    ax.text(PASS_MARK + 1, 7.55, f"pass mark {PASS_MARK}", fontsize=7, color="#17233b")
    ax.set_xlim(0, 100)
    ax.set_xlabel("Latest score", fontsize=8)
    ax.tick_params(labelsize=8)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for i, v in enumerate(vals[::-1]):
        ax.text(v + 1, i, f"{v:.0f}", va="center", fontsize=7.5)
    story.append(Image(_png(fig), width=15.5 * cm, height=6.7 * cm))

    weak_codes = [c for c in TOPIC_CODES if entry["topics"][c]["weak"]]
    story.append(Paragraph("Why the AI flagged these topics", st["h2"]))
    if not weak_codes:
        story.append(Paragraph("No topic is flagged as weak. Keep monitoring after the next assessment.", st["body"]))
    for c in weak_codes:
        t = entry["topics"][c]
        factors = "; ".join(f"{f['name']} (score {f['score']:.0f})" for f in t["factors"]) or "overall score pattern"
        story.append(Paragraph(f"<b>{TOPIC_NAMES[c]}</b> - weak-risk {t['prob'] * 100:.0f}%. "
                               f"Main contributing scores: {factors}.", st["body"]))
        story.append(Spacer(1, 3))
    story.append(Paragraph("Recommended actions", st["h2"]))
    for c in weak_codes:
        story.append(Paragraph(f"&bull; <b>{TOPIC_NAMES[c]}:</b> {RECOMMEND[c]}", st["body"]))
    if not weak_codes:
        story.append(Paragraph("&bull; Provide enrichment exercises and peer-tutoring opportunities.", st["body"]))
    story += [Spacer(1, 14), Paragraph(DISCLAIMER, st["small"])]
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)


def build_class_pdf(path, school, cls, teacher, run):
    st = _styles()
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.8 * cm,
                            bottomMargin=2 * cm, title=f"Diagno class report - {cls.name}")
    rows = run["students"]
    story = [Paragraph("Class math weakness report", st["title"]),
             Paragraph(f"{school} &nbsp;|&nbsp; Generated {datetime.now():%d %b %Y, %H:%M}", st["sub"]),
             Spacer(1, 10),
             _meta_table([("Class", f"{cls.name} (Form {cls.form}, {cls.year})"), ("Teacher", teacher.name),
                          ("AI analysis run", run["run_at"]),
                          ("Students analysed", run["n_analysed"]),
                          ("High risk (4+ weak topics)", run["n_high_risk"]),
                          ("Not analysed (missing scores)", ", ".join(run["incomplete"]) or "none")], st),
             Paragraph("Weak students per topic", st["h2"])]

    counts = [run["topic_weak_counts"][c] for c in TOPIC_CODES]
    order = np.argsort(counts)
    fig, ax = plt.subplots(figsize=(7.2, 3.0))
    ax.barh([TOPIC_NAMES[TOPIC_CODES[i]] for i in order], [counts[i] for i in order], color="#2446c8", height=0.62)
    for k, i in enumerate(order):
        ax.text(counts[i] + 0.2, k, str(counts[i]), va="center", fontsize=8)
    ax.set_xlabel("Number of students flagged weak", fontsize=8)
    ax.tick_params(labelsize=8)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    story.append(Image(_png(fig), width=15.5 * cm, height=6.5 * cm))

    story.append(Paragraph("Teaching priorities for this class", st["h2"]))
    for i in np.argsort(counts)[::-1][:3]:
        if counts[i] > 0:
            c = TOPIC_CODES[i]
            story.append(Paragraph(f"&bull; <b>{TOPIC_NAMES[c]}</b> ({counts[i]} students): {RECOMMEND[c]}", st["body"]))

    story.append(Paragraph("Student groups (K-Means)", st["h2"]))
    data = [["Group", "Students", "Names"]]
    for c in run["clusters"]:
        names = ", ".join(c["students"][:8]) + (f" +{len(c['students']) - 8} more" if len(c["students"]) > 8 else "")
        data.append([Paragraph(c["name"], st["cell"]), str(len(c["students"])), Paragraph(names, st["cell"])])
    t = Table(data, colWidths=[5.6 * cm, 2 * cm, 9.4 * cm], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), INK), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("FONTSIZE", (0, 0), (-1, -1), 9), ("GRID", (0, 0), (-1, -1), 0.4, LINE),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(t)

    story.append(Paragraph("Students needing attention", st["h2"]))
    data = [["Student", "Risk", "Weak topics"]]
    for r in [x for x in rows if x["n_weak"] > 0][:15]:
        data.append([Paragraph(r["name"], st["cell"]), r["risk"],
                     Paragraph(", ".join(TOPIC_NAMES[c] for c in r["weak_topics"]), st["cell"])])
    if len(data) == 1:
        data.append(["No students flagged", "", ""])
    t = Table(data, colWidths=[5.6 * cm, 2 * cm, 9.4 * cm], repeatRows=1)
    ts = [("BACKGROUND", (0, 0), (-1, 0), INK), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
          ("FONTSIZE", (0, 0), (-1, -1), 9), ("GRID", (0, 0), (-1, -1), 0.4, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP")]
    for i, r in enumerate([x for x in rows if x["n_weak"] > 0][:15], start=1):
        ts.append(("TEXTCOLOR", (1, i), (1, i), _risk_colour(r["risk"])))
        ts.append(("FONTNAME", (1, i), (1, i), "Helvetica-Bold"))
    t.setStyle(TableStyle(ts))
    story += [t, Spacer(1, 10), Paragraph(DISCLAIMER, st["small"])]

    # heatmap on its own page
    story += [PageBreak(), Paragraph("Class heatmap - latest scores per topic", st["h2"]),
              Paragraph("Colour shows the score (red low, green high). A black outline marks topics the AI flags as weak.",
                        st["small"]), Spacer(1, 6)]
    n = len(rows)
    M = np.array([[r["topics"][c]["score"] for c in TOPIC_CODES] for r in rows]) if n else np.zeros((1, 8))
    fig_h = min(max(2.5, 0.27 * n + 1.2), 9.2)
    fig, ax = plt.subplots(figsize=(7.4, fig_h))
    ax.imshow(M, cmap="RdYlGn", vmin=0, vmax=100, aspect="auto")
    ax.set_xticks(range(8))
    ax.set_xticklabels([TOPIC_NAMES[c].replace(" & ", "\n& ").replace(" ", "\n", 1) if len(TOPIC_NAMES[c]) > 12
                        else TOPIC_NAMES[c] for c in TOPIC_CODES], fontsize=6.5)
    ax.xaxis.tick_top()
    ax.set_yticks(range(n))
    ax.set_yticklabels([r["name"][:26] for r in rows], fontsize=6.5)
    for i, r in enumerate(rows):
        for j, c in enumerate(TOPIC_CODES):
            ax.text(j, i, f"{M[i, j]:.0f}", ha="center", va="center", fontsize=6.5, color="#111")
            if r["topics"][c]["weak"]:
                ax.add_patch(plt.Rectangle((j - 0.5, i - 0.5), 1, 1, fill=False, edgecolor="black", linewidth=1.3))
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    w_cm = 16.5
    story.append(Image(_png(fig), width=w_cm * cm, height=w_cm * cm * fig_h / 7.4))
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
