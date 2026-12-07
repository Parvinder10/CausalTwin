from pathlib import Path
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt


# Clean, natural editorial palette (Warm Off-White + Deep Navy + Teal + Coral)
BG_LIGHT = RGBColor(248, 250, 252)   # #F8FAFC
WHITE = RGBColor(255, 255, 255)      # #FFFFFF
SOFT_TINT = RGBColor(241, 245, 249)  # #F1F5F9
NAVY = RGBColor(15, 23, 42)          # #0F172A
BODY = RGBColor(51, 65, 85)          # #334155
MUTED = RGBColor(100, 116, 139)      # #64748B
LINE = RGBColor(226, 232, 240)       # #E2E8F0

TEAL = RGBColor(13, 148, 136)        # #0D9488
TEAL_SOFT = RGBColor(240, 253, 250)  # #F0FDFA
CORAL = RGBColor(225, 29, 72)        # #E11D48
CORAL_SOFT = RGBColor(255, 241, 242) # #FFF1F2
AMBER = RGBColor(217, 119, 6)        # #D97706
INDIGO = RGBColor(79, 70, 229)       # #4F46E5


def set_bg(slide, color=BG_LIGHT):
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = color


def add_box(slide, left, top, width, height, fill=WHITE, border=LINE, border_pt=1.0, rounded=True):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(shape_type, Inches(left), Inches(top), Inches(width), Inches(height))
    shp.fill.solid()
    shp.fill.fore_color.rgb = fill
    if border is not None:
        shp.line.color.rgb = border
        shp.line.width = Pt(border_pt)
    else:
        shp.line.fill.background()
    if rounded and len(shp.adjustments) > 0:
        shp.adjustments[0] = 0.03
    return shp


def add_text(
    slide,
    left,
    top,
    width,
    height,
    text,
    size=13,
    bold=False,
    color=NAVY,
    align=PP_ALIGN.LEFT,
    font="Calibri",
    valign=MSO_ANCHOR.TOP,
):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Inches(0.04)
    tf.margin_right = Inches(0.04)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)
    p = tf.paragraphs[0]
    p.alignment = align
    p.line_spacing = 1.18
    r = p.add_run()
    r.text = text
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = color
    r.font.name = font
    return tb


def add_clean_list(slide, left, top, width, height, lines, size=12, space_after=8):
    """Write concise, natural human-sounding points without heavy colon templates."""
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.04)
    tf.margin_right = Inches(0.04)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)

    for idx, (heading, detail) in enumerate(lines):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.space_after = Pt(space_after)
        p.line_spacing = 1.18

        if heading:
            r1 = p.add_run()
            r1.text = f"{heading}\n"
            r1.font.size = Pt(size)
            r1.font.bold = True
            r1.font.color.rgb = NAVY
            r1.font.name = "Calibri"

        r2 = p.add_run()
        r2.text = detail
        r2.font.size = Pt(size - 0.5 if heading else size)
        r2.font.color.rgb = BODY
        r2.font.name = "Calibri"
    return tb


def add_slide_chrome(slide, num, kicker, title):
    # Subtle top teal stripe
    stripe = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(0.06))
    stripe.fill.solid()
    stripe.fill.fore_color.rgb = TEAL
    stripe.line.fill.background()

    add_text(slide, 0.65, 0.28, 8.0, 0.28, f"{num:02d}  /  {kicker.upper()}", size=10.5, bold=True, color=TEAL)
    add_text(slide, 0.65, 0.56, 11.8, 0.48, title, size=24, bold=True, color=NAVY)

    # Clean hairline separator
    sep = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.65), Inches(1.12), Inches(12.03), Inches(0.015))
    sep.fill.solid()
    sep.fill.fore_color.rgb = LINE
    sep.line.fill.background()

    # Quiet footer
    add_text(
        slide,
        0.65,
        7.10,
        6.0,
        0.26,
        "CausalTwin  ·  SNH'26 Track 01 (AI)",
        size=9.5,
        color=MUTED,
    )
    add_text(
        slide,
        6.65,
        7.10,
        6.03,
        0.26,
        "Parvinder Kaur  ·  SNH-AI-01",
        size=9.5,
        color=MUTED,
        align=PP_ALIGN.RIGHT,
    )


def build_deck(out_path: Path):
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # =========================================================================
    # SLIDE 01: Basic Information
    # =========================================================================
    s1 = prs.slides.add_slide(blank)
    set_bg(s1, WHITE)

    # Left vertical accent panel for a human editorial cover feel
    side = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(0.32), Inches(7.5))
    side.fill.solid()
    side.fill.fore_color.rgb = TEAL
    side.line.fill.background()

    add_text(
        s1,
        0.95,
        0.78,
        8.5,
        0.32,
        "SPECTOV NATIONAL HACKATHON 2026  ·  PROJECT SUBMISSION",
        size=11,
        bold=True,
        color=TEAL,
    )

    add_text(
        s1,
        0.95,
        1.32,
        11.2,
        1.15,
        "CausalTwin: AI That Discovers\nWhy a System Is Failing",
        size=38,
        bold=True,
        color=NAVY,
    )

    add_text(
        s1,
        0.95,
        2.75,
        10.3,
        0.85,
        "Most AI models only tell us that a machine or server is about to fail. CausalTwin goes a step further—finding the actual root cause, testing 'what-if' fixes safely, and recommending the smallest change that prevents the breakdown.",
        size=15.5,
        color=BODY,
    )

    # Clean horizontal metadata strip (no heavy neon borders)
    add_box(s1, 0.95, 4.05, 11.45, 1.35, fill=BG_LIGHT, border=LINE)
    meta = [
        ("Presenter", "Parvinder Kaur"),
        ("Track", "Track 01 — AI"),
        ("Project ID", "SNH-AI-01"),
        ("Registration ID", "SNH-D7BSNN78"),
    ]
    for i, (label, val) in enumerate(meta):
        x = 1.25 + i * 2.82
        add_text(s1, x, 4.24, 2.5, 0.28, label, size=10.5, bold=True, color=MUTED)
        add_text(s1, x, 4.58, 2.6, 0.45, val, size=18, bold=True, color=NAVY)

    # Links row at bottom
    add_text(s1, 0.95, 5.78, 1.8, 0.30, "Live Demo:", size=12, bold=True, color=NAVY)
    add_text(s1, 2.25, 5.78, 9.5, 0.30, "https://causaltwin-nine.vercel.app", size=12, color=TEAL, bold=True)

    add_text(s1, 0.95, 6.16, 1.8, 0.30, "GitHub Repo:", size=12, bold=True, color=NAVY)
    add_text(s1, 2.25, 6.16, 9.5, 0.30, "https://github.com/Parvinder10/CausalTwin", size=12, color=BODY)

    # =========================================================================
    # SLIDE 02: Problem & Context
    # =========================================================================
    s2 = prs.slides.add_slide(blank)
    set_bg(s2)
    add_slide_chrome(s2, 2, "Problem & Context", "Why High Accuracy Still Leads Teams to Chase the Wrong Alarm")

    # Left Column: The Core Problem + Concrete Example
    add_box(s2, 0.65, 1.38, 6.0, 3.35, fill=WHITE, border=LINE)
    add_text(s2, 0.90, 1.56, 5.5, 0.32, "The Gap in Conventional Predictive AI", size=14.5, bold=True, color=NAVY)
    add_clean_list(
        s2,
        0.90,
        1.98,
        5.5,
        2.6,
        [
            ("Correlation is easy, intervention is hard", "Standard ML spots that rising vibration, acoustic noise, and temperature happen before a breakdown—but cannot tell which lever will actually stop it."),
            ("Symptom traps waste time and money", "Because multiple variables drift together in real operations, models often rank downstream symptoms at the top of feature importance even when tuning them has zero effect."),
        ],
        size=12,
        space_after=10,
    )

    # Bottom Left Callout: Example Contrast
    add_box(s2, 0.65, 4.92, 6.0, 1.92, fill=TEAL_SOFT, border=TEAL, border_pt=1.0)
    add_text(s2, 0.90, 5.08, 5.5, 0.28, "What Operators Actually Need", size=12.5, bold=True, color=TEAL)
    add_text(
        s2,
        0.90,
        5.42,
        5.5,
        1.25,
        "Instead of:  \"Machine temperature indicates 82% failure risk.\"\n\nCausalTwin answers:  \"Reducing Spindle RPM by ~40% drops failure risk by 85%, while adjusting Acoustic Emission (r = +0.80) gives 0% improvement.\"",
        size=11.8,
        color=NAVY,
    )

    # Right Column: Who It Helps + Why It Matters + Challenge Mapping
    add_box(s2, 6.90, 1.38, 5.78, 2.75, fill=WHITE, border=LINE)
    add_text(s2, 7.15, 1.56, 5.3, 0.32, "Who Benefits & Why It Matters", size=14.5, bold=True, color=NAVY)
    add_clean_list(
        s2,
        7.15,
        1.98,
        5.3,
        2.05,
        [
            ("Plant & Reliability Engineers", "Prevent CNC spindle seizures without shutting down healthy lines."),
            ("Cloud SREs & Grid Operators", "Separate DB pool bottlenecks or transformer heat from noisy downstream alerts—cutting false escalations and downtime cost."),
        ],
        size=12,
        space_after=8,
    )

    add_box(s2, 6.90, 4.32, 5.78, 2.52, fill=WHITE, border=LINE)
    add_text(s2, 7.15, 4.50, 5.3, 0.32, "Mapped Hackathon Challenge", size=14.5, bold=True, color=NAVY)
    add_clean_list(
        s2,
        7.15,
        4.92,
        5.3,
        1.8,
        [
            ("CausalTwin: AI That Discovers Why a System Is Failing", "Built end-to-end to ingest mixed time-series & event streams, separate correlation from do-calculus causality, run what-if simulations, and recommend the smallest safe fix with confidence."),
        ],
        size=12,
    )

    # =========================================================================
    # SLIDE 03: Solution Overview
    # =========================================================================
    s3 = prs.slides.add_slide(blank)
    set_bg(s3)
    add_slide_chrome(s3, 3, "Solution Overview", "From Live Telemetry to Root-Cause Action in Five Stages")

    # 5 Clean Workflow Nodes
    flow = [
        ("1. Stream & CSV", "Continuous sensors +\ndiscrete system events"),
        ("2. Graph Discovery", "PC-Stable + temporal\nlag + bootstrap check"),
        ("3. Causal Model", "Structural equations +\nPearl do() interventions"),
        ("4. What-If & Pareto", "Counterfactual replay\n& smallest fix search"),
        ("5. Confidence Audit", "3 refutation checks +\nexportable RCA brief"),
    ]
    for i, (ft, fd) in enumerate(flow):
        x = 0.65 + i * 2.46
        fill_c = TEAL_SOFT if i == 2 else WHITE
        bord_c = TEAL if i == 2 else LINE
        add_box(s3, x, 1.40, 2.18, 1.32, fill=fill_c, border=bord_c)
        add_text(s3, x + 0.12, 1.54, 1.94, 0.32, ft, size=12, bold=True, color=TEAL if i == 2 else NAVY)
        add_text(s3, x + 0.12, 1.92, 1.94, 0.68, fd, size=11, color=BODY)
        if i < 4:
            add_text(s3, x + 2.18, 1.85, 0.28, 0.35, "→", size=16, bold=True, color=TEAL, align=PP_ALIGN.CENTER)

    # What Was Built
    add_box(s3, 0.65, 2.98, 6.85, 3.88, fill=WHITE, border=LINE)
    add_text(s3, 0.90, 3.16, 6.3, 0.32, "What We Built During the Hackathon", size=14.5, bold=True, color=NAVY)
    add_clean_list(
        s3,
        0.90,
        3.58,
        6.35,
        3.15,
        [
            ("Working Causal AI Engine", "Discovers live DAGs on a rolling 240-tick window, fits polynomial/logit structural equations, and solves for minimum-effort interventions."),
            ("3 Interactive Domain Digital Twins + CSV Upload", "Manufacturing CNC, Cloud Kubernetes DB Mesh, and HV Power Microgrid—plus custom heterogeneous CSV ingestion."),
            ("Visual Causal Console", "Interactive SVG causal graph, Correlation vs. do-ATE comparison, clickable Pareto trade-off curve, 35-tick Counterfactual Timeline Diff, and 1-click RCA report export."),
        ],
        size=11.8,
        space_after=9,
    )

    # Key Tech Stack
    add_box(s3, 7.75, 2.98, 4.93, 3.88, fill=WHITE, border=LINE)
    add_text(s3, 8.00, 3.16, 4.4, 0.32, "Technologies Leveraged", size=14.5, bold=True, color=NAVY)
    add_clean_list(
        s3,
        8.00,
        3.58,
        4.45,
        3.15,
        [
            ("Causal & Scientific Python", "NumPy, Pandas, SciPy (bounded/L-BFGS-B), scikit-learn (Ridge & Random Forest), NetworkX"),
            ("Backend & Live Streaming", "FastAPI, Uvicorn, Pydantic v2, WebSockets + serverless HTTP polling fallback"),
            ("Frontend & Visualization", "React 18, TypeScript, Vite, Tailwind CSS, custom responsive SVG charts"),
            ("Quality & Hosting", "Pytest (4/4 test suites passing), GitHub, Vercel Production"),
        ],
        size=11.5,
        space_after=9,
    )

    # =========================================================================
    # SLIDE 04: Track 01 — AI Guidance & Checklist (Table Format)
    # =========================================================================
    s4 = prs.slides.add_slide(blank)
    set_bg(s4)
    add_slide_chrome(s4, 4, "Track 01 — AI Deep Dive", "Causal Machine Learning Pipeline & AI Checklist")

    # Left: AI Approach
    add_box(s4, 0.65, 1.38, 4.45, 5.48, fill=WHITE, border=LINE)
    add_text(s4, 0.88, 1.56, 4.0, 0.32, "Our AI Approach", size=14.5, bold=True, color=NAVY)
    add_clean_list(
        s4,
        0.88,
        1.98,
        4.0,
        4.7,
        [
            ("Beyond Black-Box Prediction", "Combines Conservative PC-Stable causal discovery with Structural Causal Models (SCMs) instead of pure correlational regression."),
            ("Logit-Space Fidelity", "Maps bounded failure probabilities into logit space before independence tests so nonlinear thermal/latency cascades remain accurate."),
            ("Pearl's Abduction-Action-Prediction", "Estimates each system's current latent state before simulating do(X = x), giving 90% Monte Carlo confidence intervals."),
            ("Refutation Before Recommendation", "Every fix is stress-tested with Placebo Permutation, Random Common Cause, and 80% Subset checks."),
        ],
        size=11.3,
        space_after=9,
    )

    # Right: Clean Table for AI Track Checklist
    add_text(s4, 5.35, 1.38, 7.3, 0.32, "AI Track Checklist", size=14.5, bold=True, color=NAVY)
    rows_data = [
        ("Models Used", "Conservative PC-Stable + Fisher-Z, Degree-2 Ridge SCM, Logit Failure Model, Random Forest (baseline), SciPy Optimizer"),
        ("Model / Provider", "Native statistical & causal engine (scikit-learn, SciPy, NetworkX) — no external LLM API"),
        ("Dataset(s)", "3 multi-regime Digital Twin simulators (240-tick window) + user-uploaded CSV datasets"),
        ("Fine-Tuning / Training", "No offline training needed; online rolling-window DAG & SCM fit runs in < 0.5 seconds"),
        ("Token Usage", "0 tokens across all scenarios (deterministic math; zero API cost or hallucination)"),
        ("End-to-End Latency", "~25–150 ms per counterfactual What-If, Pareto curve, or optimization query"),
        ("GPU & Memory", "CPU-only (< 150 MB RAM; runs inside standard 1024 MB Vercel Python Function)"),
        ("RAG / Embeddings / Agents", "N/A — uses Causal Graphical Models & Structural Causal Equations instead of Vector DBs"),
    ]

    tbl_shape = s4.shapes.add_table(len(rows_data) + 1, 2, Inches(5.35), Inches(1.78), Inches(7.33), Inches(5.06))
    tbl = tbl_shape.table
    tbl.columns[0].width = Inches(2.15)
    tbl.columns[1].width = Inches(5.18)

    headers = ["Checklist Item", "CausalTwin Implementation"]
    for c_idx, h_text in enumerate(headers):
        cell = tbl.cell(0, c_idx)
        cell.fill.solid()
        cell.fill.fore_color.rgb = NAVY
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = cell.text_frame.paragraphs[0]
        r = p.add_run()
        r.text = h_text
        r.font.size = Pt(10.5)
        r.font.bold = True
        r.font.color.rgb = WHITE
        r.font.name = "Calibri"

    for r_idx, (k, v) in enumerate(rows_data, start=1):
        bg_c = WHITE if r_idx % 2 == 1 else SOFT_TINT
        for c_idx, txt in enumerate((k, v)):
            cell = tbl.cell(r_idx, c_idx)
            cell.fill.solid()
            cell.fill.fore_color.rgb = bg_c
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = Inches(0.08)
            cell.margin_right = Inches(0.08)
            p = cell.text_frame.paragraphs[0]
            p.line_spacing = 1.1
            r = p.add_run()
            r.text = txt
            r.font.size = Pt(10)
            r.font.bold = (c_idx == 0)
            r.font.color.rgb = NAVY if c_idx == 0 else BODY
            r.font.name = "Calibri"

    # =========================================================================
    # SLIDE 05: Impact & Demo Summary
    # =========================================================================
    s5 = prs.slides.add_slide(blank)
    set_bg(s5)
    add_slide_chrome(s5, 5, "Impact & Demo Summary", "Measured Risk Reduction & What to Watch in the Live Demo")

    # 3 Crisp Impact Numbers
    metrics = [
        ("85% – 93%", "Failure Risk Reduced", "Verified drop from 99.9% critical fault back under 15%", TEAL),
        ("0.0% Gain", "On Correlated Symptoms", "Proves tuning Acoustic/Vibration fails before touching hardware", CORAL),
        ("3 / 3 Pass", "Refutation Checks", "Placebo, synthetic confounder & 80% subset checks pass live", INDIGO),
    ]
    for i, (big, label, note, col) in enumerate(metrics):
        x = 0.65 + i * 4.10
        add_box(s5, x, 1.38, 3.83, 1.48, fill=WHITE, border=LINE)
        # Subtle top color accent bar inside card
        top_bar = s5.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(1.38), Inches(3.83), Inches(0.06))
        top_bar.fill.solid()
        top_bar.fill.fore_color.rgb = col
        top_bar.line.fill.background()

        add_text(s5, x + 0.18, 1.54, 3.45, 0.45, big, size=26, bold=True, color=col)
        add_text(s5, x + 0.18, 2.02, 3.45, 0.28, label, size=12.5, bold=True, color=NAVY)
        add_text(s5, x + 0.18, 2.32, 3.45, 0.42, note, size=10.5, color=MUTED)

    # Bottom Left: What Makes CausalTwin Stand Out
    add_box(s5, 0.65, 3.08, 5.85, 3.78, fill=WHITE, border=LINE)
    add_text(s5, 0.90, 3.26, 5.35, 0.32, "What Makes It Stand Out", size=14.5, bold=True, color=NAVY)
    add_clean_list(
        s5,
        0.90,
        3.68,
        5.35,
        3.0,
        [
            ("Counterfactual Timeline Diff", "Replays the last 35 ticks to show the exact alternate history—how much failure risk would have been avoided had we intervened earlier."),
            ("Interactive Pareto Trade-Off Curve", "Lets engineers pick the sweet spot between intervention effort and safety instead of guessing setpoints."),
            ("Actionable vs. Passive Guardrails", "Never suggests adjusting ambient weather or passive sensors—only real control levers."),
        ],
        size=11.5,
        space_after=9,
    )

    # Bottom Right: Jury Demo Flow
    add_box(s5, 6.75, 3.08, 5.93, 3.78, fill=WHITE, border=LINE)
    add_text(s5, 7.00, 3.26, 5.45, 0.32, "4-Step Live Demo Flow (causaltwin-nine.vercel.app)", size=14.5, bold=True, color=NAVY)
    add_clean_list(
        s5,
        7.00,
        3.68,
        5.45,
        3.0,
        [
            ("Step 1 — Baseline & Live Graph", "Watch real-time CNC telemetry (~1.7% risk) and the self-updating causal DAG with 99% bootstrap stability."),
            ("Step 2 — Click 'Run Live Demo'", "A Thermal Cascade fault pushes failure risk to 99.9% while Acoustic Emission (r = +0.80) also spikes."),
            ("Step 3 — Expose the Correlation Trap", "Simulating do(Acoustic Emission -15%) gives 0.0% improvement—proving it is just a symptom."),
            ("Step 4 — Actuate Root Fix & Export RCA", "Counterfactual timeline shows 92%+ avoided risk; actuating Spindle RPM restores safety (~2%) and exports an audit report."),
        ],
        size=11.3,
        space_after=8,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    print(f"Saved clean humanized presentation to {out_path}")


if __name__ == "__main__":
    build_deck(Path("docs/CausalTwin_SNH26_Parvinder_Kaur.pptx"))
