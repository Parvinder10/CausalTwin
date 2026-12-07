from pathlib import Path
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt


# Theme palette matching CausalTwin UI
BG_DARK = RGBColor(8, 12, 20)        # #080C14
CARD_BG = RGBColor(15, 22, 35)       # #0F1623
CARD_ALT = RGBColor(19, 28, 46)      # #131C2E
BORDER = RGBColor(37, 50, 72)        # #253248
TEXT_MAIN = RGBColor(241, 245, 249)  # #F1F5F9
TEXT_MUTED = RGBColor(148, 163, 184) # #94A3B8
CYAN = RGBColor(34, 211, 238)        # #22D3EE
EMERALD = RGBColor(16, 185, 129)     # #10B981
VIOLET = RGBColor(167, 139, 250)     # #A78BFA
ROSE = RGBColor(244, 63, 94)         # #F43F5E
AMBER = RGBColor(245, 158, 11)       # #F59E0B


def set_slide_bg(slide, color=BG_DARK):
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = color


def add_card(slide, left, top, width, height, fill_color=CARD_BG, border_color=BORDER, radius=True):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(shape_type, Inches(left), Inches(top), Inches(width), Inches(height))
    shp.fill.solid()
    shp.fill.fore_color.rgb = fill_color
    shp.line.color.rgb = border_color
    shp.line.width = Pt(1.2)
    if radius and len(shp.adjustments) > 0:
        shp.adjustments[0] = 0.04
    return shp


def add_textbox(
    slide,
    left,
    top,
    width,
    height,
    text="",
    font_size=13,
    bold=False,
    color=TEXT_MAIN,
    align=PP_ALIGN.LEFT,
    font_name="Segoe UI",
):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.06)
    tf.margin_right = Inches(0.06)
    tf.margin_top = Inches(0.04)
    tf.margin_bottom = Inches(0.04)
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.size = Pt(font_size)
    run.font.bold = bold
    run.font.color.rgb = color
    run.font.name = font_name
    return tb


def add_bullets(slide, left, top, width, height, items, font_size=12, color=TEXT_MAIN):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.06)
    tf.margin_right = Inches(0.06)
    tf.margin_top = Inches(0.04)
    tf.margin_bottom = Inches(0.04)

    for idx, (lead, body) in enumerate(items):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.space_after = Pt(6)
        p.line_spacing = 1.15

        r_dot = p.add_run()
        r_dot.text = "▸ "
        r_dot.font.size = Pt(font_size)
        r_dot.font.bold = True
        r_dot.font.color.rgb = CYAN
        r_dot.font.name = "Segoe UI"

        if lead:
            r_lead = p.add_run()
            r_lead.text = f"{lead}: "
            r_lead.font.size = Pt(font_size)
            r_lead.font.bold = True
            r_lead.font.color.rgb = TEXT_MAIN
            r_lead.font.name = "Segoe UI"

        r_body = p.add_run()
        r_body.text = body
        r_body.font.size = Pt(font_size)
        r_body.font.color.rgb = color
        r_body.font.name = "Segoe UI"
    return tb


def add_header(slide, slide_num, title, subtitle):
    # Top accent bar
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(0.06))
    bar.fill.solid()
    bar.fill.fore_color.rgb = CYAN
    bar.line.fill.background()

    # Slide number pill
    pill = add_card(slide, 0.5, 0.28, 0.72, 0.36, fill_color=CARD_ALT, border_color=CYAN)
    tf = pill.text_frame
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = f"{slide_num:02d}"
    r.font.size = Pt(13)
    r.font.bold = True
    r.font.color.rgb = CYAN
    r.font.name = "Consolas"

    add_textbox(slide, 1.35, 0.22, 9.5, 0.44, title, font_size=24, bold=True, color=TEXT_MAIN)
    add_textbox(slide, 1.35, 0.65, 11.4, 0.32, subtitle, font_size=12, color=TEXT_MUTED)

    # Footer
    add_textbox(
        slide,
        0.5,
        7.12,
        12.33,
        0.28,
        "SpectoV National Hackathon (SNH'26)  |  Project ID: SNH-AI-01  |  CausalTwin — Parvinder Kaur",
        font_size=9.5,
        color=TEXT_MUTED,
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
    set_slide_bg(s1)

    bar = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(0.08))
    bar.fill.solid()
    bar.fill.fore_color.rgb = CYAN
    bar.line.fill.background()

    badge = add_card(s1, 0.7, 0.55, 3.65, 0.42, fill_color=CARD_ALT, border_color=CYAN)
    btf = badge.text_frame
    btf.vertical_anchor = MSO_ANCHOR.MIDDLE
    bp = btf.paragraphs[0]
    bp.alignment = PP_ALIGN.CENTER
    br = bp.add_run()
    br.text = "SPECTOV NATIONAL HACKATHON · SNH'26"
    br.font.size = Pt(11)
    br.font.bold = True
    br.font.color.rgb = CYAN
    br.font.name = "Consolas"

    add_textbox(
        s1,
        0.7,
        1.18,
        11.9,
        0.95,
        "CausalTwin: AI That Discovers Why a System Is Failing",
        font_size=34,
        bold=True,
        color=TEXT_MAIN,
    )
    add_textbox(
        s1,
        0.7,
        2.15,
        11.5,
        0.75,
        "A real-time Causal Digital Twin AI engine that separates observational correlation from intervention-based causality (do-calculus), simulates counterfactual timelines, and recommends the smallest fix to prevent failure.",
        font_size=15,
        color=TEXT_MUTED,
    )

    # 4 Info Cards (Full Name, Track Name, Project ID, Registration ID)
    meta_cards = [
        ("FULL NAME", "Parvinder Kaur", CYAN),
        ("TRACK NAME", "Track 01 — AI", VIOLET),
        ("PROJECT ID", "SNH-AI-01", EMERALD),
        ("REGISTRATION ID", "SNH-D7BSNN78", AMBER),
    ]
    for i, (k, v, accent) in enumerate(meta_cards):
        x = 0.7 + i * 3.02
        add_card(s1, x, 3.35, 2.82, 1.35, fill_color=CARD_BG, border_color=accent)
        add_textbox(s1, x + 0.16, 3.52, 2.5, 0.3, k, font_size=10, bold=True, color=accent, font_name="Consolas")
        add_textbox(s1, x + 0.16, 3.92, 2.5, 0.55, v, font_size=18, bold=True, color=TEXT_MAIN)

    # Live URLs Card
    add_card(s1, 0.7, 5.05, 11.9, 1.75, fill_color=CARD_ALT, border_color=BORDER)
    add_textbox(s1, 0.9, 5.20, 4.0, 0.3, "DEPLOYED ARTIFACTS & LINKS", font_size=10.5, bold=True, color=CYAN, font_name="Consolas")
    add_bullets(
        s1,
        0.9,
        5.55,
        11.5,
        1.15,
        [
            ("Live Web Application (Vercel)", "https://causaltwin-nine.vercel.app"),
            ("Source Code Repository (GitHub)", "https://github.com/Parvinder10/CausalTwin"),
            ("Core Value", "\"Reducing Spindle RPM by 40.6% lowers failure risk by 85.4%, whereas changing correlated Acoustic Emission (r=+0.80) produces 0.0% improvement.\""),
        ],
        font_size=12,
        color=TEXT_MAIN,
    )

    # =========================================================================
    # SLIDE 02: Problem & Context
    # =========================================================================
    s2 = prs.slides.add_slide(blank)
    set_slide_bg(s2)
    add_header(
        s2,
        2,
        "Problem & Context",
        "Why predictive correlation fails under complex simultaneous variable drifts",
    )

    # Left Card: Problem Statement + Mapped Challenge
    add_card(s2, 0.5, 1.18, 6.05, 3.2, fill_color=CARD_BG, border_color=ROSE)
    add_textbox(s2, 0.7, 1.32, 5.6, 0.32, "THE PROBLEM STATEMENT", font_size=11, bold=True, color=ROSE, font_name="Consolas")
    add_bullets(
        s2,
        0.7,
        1.70,
        5.65,
        2.55,
        [
            ("Prediction ≠ Root Cause", "Conventional ML accurately predicts failure probability from correlations, but cannot distinguish 'Sensor X correlates with failure' from 'Changing Sensor X prevents failure'."),
            ("Symptom & Confounder Trap", "In complex systems, dozens of sensors drift together. Models assign high feature importance to downstream symptoms (e.g., vibration, acoustic noise, error log volume) that cannot fix the fault."),
            ("Example Gap", "Instead of 'Temperature indicates 82% failure risk', operators need 'Reducing Spindle RPM by X% cuts risk by Y%, while adjusting Acoustic dB yields ~0% change'."),
        ],
        font_size=11.5,
    )

    # Bottom Left: Mapped Challenge
    add_card(s2, 0.5, 4.55, 6.05, 2.35, fill_color=CARD_ALT, border_color=CYAN)
    add_textbox(s2, 0.7, 4.68, 5.6, 0.32, "MAPPED HACKATHON CHALLENGE", font_size=11, bold=True, color=CYAN, font_name="Consolas")
    add_bullets(
        s2,
        0.7,
        5.04,
        5.65,
        1.75,
        [
            ("Challenge", "CausalTwin: AI That Discovers Why a System Is Failing (Track 01 — AI)."),
            ("Core Requirements", "Ingest heterogeneous time-series & events, discover causal DAGs, separate correlation from do-calculus causality, simulate what-ifs, and recommend the smallest preventive intervention with confidence."),
        ],
        font_size=11.5,
    )

    # Right Top: Target Users / Stakeholders
    add_card(s2, 6.8, 1.18, 6.03, 2.75, fill_color=CARD_BG, border_color=VIOLET)
    add_textbox(s2, 7.0, 1.32, 5.6, 0.32, "TARGET USERS & STAKEHOLDERS", font_size=11, bold=True, color=VIOLET, font_name="Consolas")
    add_bullets(
        s2,
        7.0,
        1.70,
        5.65,
        2.1,
        [
            ("Manufacturing & Reliability Engineers", "CNC spindle cells, thermal assembly lines, and predictive maintenance teams preventing unplanned equipment seizure."),
            ("Cloud SRE & Platform Teams", "Diagnosing database pool saturation vs. retry storms vs. downstream log spikes in distributed Kubernetes clusters."),
            ("Energy & Grid Operators", "Managing HV substation transformer oil runaway and inverter harmonics without false relay trips."),
        ],
        font_size=11.5,
    )

    # Right Bottom: Why This Problem Matters
    add_card(s2, 6.8, 4.10, 6.03, 2.80, fill_color=CARD_BG, border_color=EMERALD)
    add_textbox(s2, 7.0, 4.24, 5.6, 0.32, "WHY THIS MATTERS (BUSINESS & OPS RELEVANCE)", font_size=11, bold=True, color=EMERALD, font_name="Consolas")
    add_bullets(
        s2,
        7.0,
        4.62,
        5.65,
        2.15,
        [
            ("Eliminates Wasted Interventions", "Stops operators from throttling or tuning downstream symptoms that consume cost and downtime without lowering failure risk."),
            ("Minimal-Effort Safety", "Finds the smallest operational adjustment (e.g. coolant flow or pod scaling) to restore safety rather than halting entire production lines."),
            ("Auditability & Trust", "Provides statistical refutation checks and confidence bounds required in mission-critical industrial and enterprise operations."),
        ],
        font_size=11.5,
    )

    # =========================================================================
    # SLIDE 03: Solution Overview
    # =========================================================================
    s3 = prs.slides.add_slide(blank)
    set_slide_bg(s3)
    add_header(
        s3,
        3,
        "Solution Overview",
        "End-to-end architecture: streaming telemetry → causal discovery → counterfactual optimization",
    )

    # Architecture Pipeline Row (5 horizontal connected blocks)
    steps = [
        ("1. Telemetry & Events", "1Hz continuous sensors + discrete event logs + CSV upload", VIOLET),
        ("2. Causal Discovery", "Conservative PC-Stable + Temporal Lag + Meek R1 + Bootstrap", CYAN),
        ("3. Structural Causal Model", "Degree-2 Ridge & Logit SCM + Pearl do() graph mutilation", EMERALD),
        ("4. What-If & Optimizer", "Abduction-Action-Prediction + Pareto & Min-Effort Solver", AMBER),
        ("5. Refutation & Live UI", "3-Test Refutation Suite + Timeline Diff + RCA Export", ROSE),
    ]
    for i, (st_title, st_desc, st_col) in enumerate(steps):
        x = 0.5 + i * 2.52
        add_card(s3, x, 1.20, 2.28, 1.48, fill_color=CARD_ALT, border_color=st_col)
        add_textbox(s3, x + 0.10, 1.32, 2.08, 0.35, st_title, font_size=11, bold=True, color=st_col)
        add_textbox(s3, x + 0.10, 1.72, 2.08, 0.85, st_desc, font_size=10, color=TEXT_MAIN)
        if i < 4:
            add_textbox(s3, x + 2.27, 1.70, 0.28, 0.4, "→", font_size=18, bold=True, color=CYAN, align=PP_ALIGN.CENTER)

    # Bottom Left: What Was Built During Hackathon
    add_card(s3, 0.5, 2.95, 6.85, 3.95, fill_color=CARD_BG, border_color=BORDER)
    add_textbox(s3, 0.7, 3.09, 6.4, 0.32, "WHAT WAS BUILT DURING THE HACKATHON", font_size=11, bold=True, color=CYAN, font_name="Consolas")
    add_bullets(
        s3,
        0.7,
        3.46,
        6.45,
        3.35,
        [
            ("Real-Time Causal AI Engine", "Custom Python discovery + SCM + counterfactual + minimum-intervention optimizer (backend/causal/)."),
            ("3 Multi-Domain Digital Twins", "Manufacturing CNC Assembly, Cloud Kubernetes DB Mesh, and HV Substation Microgrid with fault injection & live actuation."),
            ("Heterogeneous CSV Ingestion", "Upload any external CSV with mixed sensor/event columns; auto-infers schema, discovers DAG, and computes optimal levers."),
            ("Interactive Causal Console", "Dynamic SVG DAG, Correlation vs. do-ATE bar comparison, Pareto Frontier, 35-tick Counterfactual Timeline Diff, Live Demo Tour, & Markdown RCA export."),
        ],
        font_size=11.3,
    )

    # Bottom Right: Key Technologies / Frameworks
    add_card(s3, 7.6, 2.95, 5.23, 3.95, fill_color=CARD_BG, border_color=BORDER)
    add_textbox(s3, 7.8, 3.09, 4.8, 0.32, "KEY TECHNOLOGIES & FRAMEWORKS", font_size=11, bold=True, color=EMERALD, font_name="Consolas")
    add_bullets(
        s3,
        7.8,
        3.46,
        4.85,
        3.35,
        [
            ("Causal & ML Stack", "Python 3.12, NumPy, Pandas, SciPy (bounded/L-BFGS-B), scikit-learn (Ridge, PolynomialFeatures, Random Forest), NetworkX."),
            ("Backend & Streaming", "FastAPI, Uvicorn, Pydantic v2, WebSockets + serverless HTTP step fallback."),
            ("Frontend & Visualization", "React 18, TypeScript, Vite, Tailwind CSS, Lucide Icons, custom responsive SVG DAG & time-series charts."),
            ("Testing & Deployment", "Pytest automated test suite (4/4 passing), GitHub, Vercel Production deployment."),
        ],
        font_size=11.3,
    )

    # =========================================================================
    # SLIDE 04: Track-Specific Guidance & AI Checklist (Track 01: AI)
    # =========================================================================
    s4 = prs.slides.add_slide(blank)
    set_slide_bg(s4)
    add_header(
        s4,
        4,
        "Track 01 — AI Architecture & Technical Checklist",
        "Causal Discovery, Structural Causal Models, Counterfactual Inference & Statistical Refutation",
    )

    # Left: Track-Specific Guidance (AI Approach & AI-Powered Components)
    add_card(s4, 0.5, 1.18, 5.45, 5.72, fill_color=CARD_BG, border_color=VIOLET)
    add_textbox(s4, 0.7, 1.32, 5.0, 0.32, "AI APPROACH & AI-POWERED COMPONENTS", font_size=11, bold=True, color=VIOLET, font_name="Consolas")
    add_bullets(
        s4,
        0.7,
        1.70,
        5.05,
        5.05,
        [
            ("AI Paradigm", "Causal Structure Learning (Conservative PC-Stable + Temporal Lag) paired with Structural Causal Models (SCMs) & Pearl's do-calculus—not black-box correlation."),
            ("Logit-Space Discovery", "Transforms bounded failure probabilities via logit(p) so Fisher-Z partial correlations remain faithful across nonlinear sigmoid regimes."),
            ("Counterfactual Abduction", "Infers latent exogenous noise ε = X - f(Pa(X)) for the current system instance before propagating mutilated interventions with 120-draw Monte Carlo 90% CIs."),
            ("Correlation vs. do-ATE", "Contrasts Random Forest importance & Pearson r against E[Y|do(+1σ)] - E[Y|do(-1σ)] to expose non-causal symptoms."),
            ("3-Test Refutation Layer", "Placebo Permutation (<0.22), Random Common Cause invariance (β drift <0.15), and 80% Data Subset Stability (<0.25)."),
        ],
        font_size=11,
    )

    # Right: AI Track Checklist Grid
    add_card(s4, 6.2, 1.18, 6.63, 5.72, fill_color=CARD_ALT, border_color=CYAN)
    add_textbox(s4, 6.4, 1.32, 6.2, 0.32, "AI TRACK VERIFICATION CHECKLIST", font_size=11, bold=True, color=CYAN, font_name="Consolas")
    add_bullets(
        s4,
        6.4,
        1.70,
        6.25,
        5.05,
        [
            ("Models Used", "Conservative PC-Stable + Fisher-Z, Degree-2 Polynomial Ridge Structural Equations, Logit Failure Mechanism, Random Forest baseline (40 trees), SciPy Minimize/L-BFGS-B."),
            ("Model / Provider", "Custom native statistical & causal engine (scikit-learn, SciPy, NetworkX, NumPy) — zero external LLM API calls."),
            ("Dataset(s)", "3 live multi-regime Digital Twin simulators (240-tick rolling window across Manufacturing, Cloud K8s, Energy Grid) + user-uploaded heterogeneous CSVs."),
            ("Fine-Tuning & Training Time", "No offline pre-training/fine-tuning; online rolling-window DAG discovery + SCM fit completes in < 0.5 seconds."),
            ("Token Usage (2–3 Scenarios)", "0 tokens across Manufacturing CNC, Cloud K8s, and Energy Microgrid (fully deterministic math & causal inference)."),
            ("End-to-End Latency", "~25–150 ms per counterfactual What-If, Pareto curve, or minimum-intervention request; 1Hz live stream."),
            ("GPU & Memory", "CPU-only execution (< 150 MB active memory); no GPU/VRAM required; runs in standard 1024 MB Vercel Python Function."),
            ("Embedding / RAG / Agents", "N/A — relies on Structural Causal Graphs & SCM inference instead of Vector DBs or RAG pipelines."),
        ],
        font_size=10.6,
    )

    # =========================================================================
    # SLIDE 05: Impact & Demo Summary
    # =========================================================================
    s5 = prs.slides.add_slide(blank)
    set_slide_bg(s5)
    add_header(
        s5,
        5,
        "Impact, Innovation & Live Demo Summary",
        "Quantified failure mitigation, differentiators, and guided jury walkthrough",
    )

    # Top KPI Strip (3 bold impact cards)
    kpis = [
        ("85% – 93%", "Relative Failure Risk Reduction", "Verified on live fault cascades (99.9% → <15%)", EMERALD),
        ("0.0% Trap", "Correlated Symptoms Rejected", "Proves Acoustic/Vibration fixes fail before acting", ROSE),
        ("3 / 3 PASS", "Statistical Refutation Audit", "Placebo, Random Common Cause & Subset checks", CYAN),
    ]
    for i, (num, title, sub, col) in enumerate(kpis):
        x = 0.5 + i * 4.18
        add_card(s5, x, 1.20, 3.98, 1.38, fill_color=CARD_ALT, border_color=col)
        add_textbox(s5, x + 0.16, 1.30, 3.65, 0.50, num, font_size=26, bold=True, color=col, font_name="Consolas")
        add_textbox(s5, x + 0.16, 1.82, 3.65, 0.30, title, font_size=12, bold=True, color=TEXT_MAIN)
        add_textbox(s5, x + 0.16, 2.12, 3.65, 0.36, sub, font_size=10, color=TEXT_MUTED)

    # Bottom Left: Key Differentiators / Innovation
    add_card(s5, 0.5, 2.82, 5.95, 4.05, fill_color=CARD_BG, border_color=VIOLET)
    add_textbox(s5, 0.7, 2.96, 5.5, 0.32, "KEY DIFFERENTIATORS & INNOVATION", font_size=11, bold=True, color=VIOLET, font_name="Consolas")
    add_bullets(
        s5,
        0.7,
        3.34,
        5.55,
        3.4,
        [
            ("Counterfactual Timeline Diff", "Replays Pearl's Abduction-Action-Prediction across the past 35 ticks—visualizing 'What Would Have Happened' (92.3% avg risk avoided, critical ticks prevented)."),
            ("Interactive Pareto Frontier", "Plots Effort % vs. Failure Risk % across every controllable lever; clicking any node along the curve simulates that exact setpoint."),
            ("Actionable vs. Non-Actionable", "Never recommends changing passive sensors or external ambient weather; optimizes strictly over controllable actuators."),
            ("1-Click RCA Post-Mortem", "Exports a complete Markdown root-cause audit report with discovered edges, refutation scores, and Pareto reachability."),
        ],
        font_size=11,
    )

    # Bottom Right: Demo Flow Overview
    add_card(s5, 6.7, 2.82, 6.13, 4.05, fill_color=CARD_BG, border_color=EMERALD)
    add_textbox(s5, 6.9, 2.96, 5.7, 0.32, "DEMO FLOW OVERVIEW (WHAT THE JURY SHOULD NOTICE)", font_size=11, bold=True, color=EMERALD, font_name="Consolas")
    add_bullets(
        s5,
        6.9,
        3.34,
        5.75,
        3.4,
        [
            ("1. Live Baseline & Dynamic DAG", "Open https://causaltwin-nine.vercel.app — observe real-time telemetry (~1.7% risk) and bootstrap edge stabilities (99%)."),
            ("2. Click 'Run Live Demo' (Step 1/4)", "Injects Thermal Cascade fault: failure risk spikes to 99.9% alongside correlated Acoustic Emission (r=+0.80) and Vibration."),
            ("3. Naive Symptom Rejection (Step 2/4)", "Simulating do(Acoustic Emission -15%) yields 0.0% improvement—proving correlation ≠ intervention causality."),
            ("4. Causal Fix & Recovery (Steps 3–4/4)", "Counterfactual Timeline Diff shows 92%+ avoided risk; actuating do(Spindle RPM) drops live risk back to nominal (~2%) in seconds."),
        ],
        font_size=11,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    print(f"Saved presentation to {out_path}")


if __name__ == "__main__":
    build_deck(Path("docs/CausalTwin_SNH26_Parvinder_Kaur.pptx"))
