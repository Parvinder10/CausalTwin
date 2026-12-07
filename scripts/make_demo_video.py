from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import urllib.request
import wave

import cv2
import edge_tts
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import soundfile as sf
import torch
import torchaudio
import websockets


# Monkeypatch torchaudio.load to use soundfile (avoids torchcodec requirement on Python 3.14)
def _sf_load(path, normalize=True, **kwargs):
    data, sr = sf.read(str(path), dtype="float32")
    if data.ndim == 1:
        t = torch.from_numpy(data).unsqueeze(0)
    else:
        t = torch.from_numpy(data.mean(axis=1)).unsqueeze(0)
    return t, sr


torchaudio.load = _sf_load


CHROME_CANDIDATES = [
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
]

WIDTH, HEIGHT = 1280, 720
CHROME_BAR_H = 44
VIEW_H = HEIGHT - CHROME_BAR_H
FPS = 24
BASE_TTS_VOICE = "en-IN-NeerjaExpressiveNeural"
LIVE_URL = "https://causaltwin-nine.vercel.app"
PARVINDER_M4A = Path(
    r"C:\Users\Vishe\.gemini\antigravity\brain\03656395-87aa-486e-b54d-acd44b54375f\.user_uploaded\uploaded_media_1796683338656.m4a"
)


def _find_browser() -> Path:
    for p in CHROME_CANDIDATES:
        if p.exists():
            return p
    raise FileNotFoundError("Neither Chrome nor Edge executable was found.")


class CdpClient:
    def __init__(self, ws_url: str) -> None:
        self.ws_url = ws_url
        self._id = 0
        self.ws = None

    async def __aenter__(self):
        self.ws = await websockets.connect(self.ws_url, max_size=50_000_000)
        return self

    async def __aexit__(self, *_):
        if self.ws:
            await self.ws.close()

    async def call(self, method: str, params: dict | None = None) -> dict:
        self._id += 1
        req_id = self._id
        await self.ws.send(json.dumps({"id": req_id, "method": method, "params": params or {}}))
        while True:
            raw = await self.ws.recv()
            msg = json.loads(raw)
            if msg.get("id") == req_id:
                if "error" in msg:
                    raise RuntimeError(f"CDP {method} failed: {msg['error']}")
                return msg.get("result", {})

    async def eval_js(self, expr: str):
        res = await self.call(
            "Runtime.evaluate",
            {"expression": expr, "awaitPromise": True, "returnByValue": True},
        )
        return res.get("result", {}).get("value")

    async def screenshot(self, out_path: Path) -> None:
        res = await self.call("Page.captureScreenshot", {"format": "png"})
        out_path.write_bytes(base64.b64decode(res["data"]))

    async def mouse_move(self, x: float, y: float) -> None:
        await self.call(
            "Input.dispatchMouseEvent",
            {"type": "mouseMoved", "x": float(x), "y": float(y)},
        )

    async def mouse_click(self, x: float, y: float) -> None:
        await self.call(
            "Input.dispatchMouseEvent",
            {"type": "mouseMoved", "x": float(x), "y": float(y)},
        )
        await self.call(
            "Input.dispatchMouseEvent",
            {"type": "mousePressed", "x": float(x), "y": float(y), "button": "left", "clickCount": 1},
        )
        await self.call(
            "Input.dispatchMouseEvent",
            {"type": "mouseReleased", "x": float(x), "y": float(y), "button": "left", "clickCount": 1},
        )


async def _wait_for_text(cdp: CdpClient, needle: str, timeout: float = 25.0) -> None:
    deadline = time.time() + timeout
    expr = f"document.body && document.body.innerText.includes({json.dumps(needle)})"
    while time.time() < deadline:
        if await cdp.eval_js(expr):
            return
        await asyncio.sleep(0.25)


async def _get_btn_center(cdp: CdpClient, text_match: str) -> tuple[float, float] | None:
    pos = await cdp.eval_js(
        f"""(() => {{
            const b = Array.from(document.querySelectorAll('button, a, select')).find(
                el => el.textContent && el.textContent.includes({json.dumps(text_match)})
            );
            if (!b) return null;
            const r = b.getBoundingClientRect();
            return {{ x: r.left + r.width / 2, y: r.top + r.height / 2 }};
        }})()"""
    )
    if pos and "x" in pos and "y" in pos:
        return float(pos["x"]), float(pos["y"])
    return None


async def _get_element_center(cdp: CdpClient, js_finder: str) -> tuple[float, float] | None:
    pos = await cdp.eval_js(
        f"""(() => {{
            const el = {js_finder};
            if (!el) return null;
            const r = el.getBoundingClientRect();
            return {{ x: r.left + r.width / 2, y: r.top + r.height / 2 }};
        }})()"""
    )
    if pos and "x" in pos and "y" in pos:
        return float(pos["x"]), float(pos["y"])
    return None


class LiveRecorder:
    """Captures continuous live screenshots along with cursor coordinates and click events."""

    def __init__(self, cdp: CdpClient, frames_dir: Path) -> None:
        self.cdp = cdp
        self.frames_dir = frames_dir
        self.counter = 0
        self.cx = WIDTH * 0.5
        self.cy = VIEW_H * 0.45

    async def snap(self, click_ripple: float = 0.0) -> dict:
        self.counter += 1
        p = self.frames_dir / f"f_{self.counter:04d}.png"
        await self.cdp.screenshot(p)
        return {"path": p, "cx": self.cx, "cy": self.cy, "ripple": click_ripple}

    async def smooth_scroll(self, target_y: float, steps: int = 8) -> list[dict]:
        curr_y = float(await self.cdp.eval_js("window.scrollY") or 0.0)
        captured: list[dict] = []
        for i in range(1, steps + 1):
            t = i / steps
            ease = t * t * (3.0 - 2.0 * t)
            y = curr_y + (target_y - curr_y) * ease
            await self.cdp.eval_js(f"window.scrollTo(0, {y:.1f})")
            captured.append(await self.snap())
        return captured

    async def move_cursor_to(self, tx: float, ty: float, steps: int = 7) -> list[dict]:
        sx, sy = self.cx, self.cy
        captured: list[dict] = []
        for i in range(1, steps + 1):
            t = i / steps
            ease = t * t * (3.0 - 2.0 * t)
            self.cx = sx + (tx - sx) * ease
            self.cy = sy + (ty - sy) * ease
            await self.cdp.mouse_move(self.cx, self.cy)
            captured.append(await self.snap())
        return captured

    async def click_at(self, tx: float, ty: float) -> list[dict]:
        captured = await self.move_cursor_to(tx, ty, steps=7)
        await self.cdp.mouse_click(tx, ty)
        # Expanding click ripple over 4 frames
        for r_val in (0.25, 0.55, 0.85, 0.0):
            await asyncio.sleep(0.08)
            captured.append(await self.snap(click_ripple=r_val))
        return captured

    async def hold_live(self, seconds: float, interval: float = 0.8) -> list[dict]:
        captured: list[dict] = []
        end = time.time() + seconds
        while time.time() < end:
            captured.append(await self.snap())
            await asyncio.sleep(min(interval, max(0.05, end - time.time())))
        return captured


async def record_live_website(frames_dir: Path) -> list[dict]:
    frames_dir.mkdir(parents=True, exist_ok=True)
    browser_exe = _find_browser()
    profile_dir = Path(tempfile.mkdtemp(prefix="causaltwin_rec_"))
    port = 9241

    proc = subprocess.Popen(
        [
            str(browser_exe),
            "--headless=new",
            "--disable-gpu",
            f"--remote-debugging-port={port}",
            f"--user-data-dir={profile_dir}",
            f"--window-size={WIDTH},{VIEW_H}",
            "--no-first-run",
            "--no-default-browser-check",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        ws_url = None
        deadline = time.time() + 15.0
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=1.5) as r:
                    targets = json.loads(r.read().decode("utf-8"))
                    pages = [t for t in targets if t.get("type") == "page"]
                    if pages:
                        ws_url = pages[0]["webSocketDebuggerUrl"]
                        break
            except Exception:
                pass
            time.sleep(0.35)

        if not ws_url:
            raise RuntimeError("Could not connect to headless browser CDP.")

        scenes: list[dict] = []
        async with CdpClient(ws_url) as cdp:
            await cdp.call("Page.enable")
            await cdp.call("Runtime.enable")
            await cdp.call(
                "Emulation.setDeviceMetricsOverride",
                {"width": WIDTH, "height": VIEW_H, "deviceScaleFactor": 1, "mobile": False},
            )

            print(f"Opening live website: {LIVE_URL}")
            await cdp.call("Page.navigate", {"url": LIVE_URL})
            await _wait_for_text(cdp, "Dynamic Causal Graph", timeout=30.0)
            await _wait_for_text(cdp, "Inject Thermal Cascade", timeout=20.0)
            await cdp.eval_js(
                "Array.from(document.querySelectorAll('button')).find(b => b.textContent.includes('Reset Twin'))?.click()"
            )
            await asyncio.sleep(2.0)

            rec = LiveRecorder(cdp, frames_dir)

            # SCENE 0: Parvinder's REAL voice clip intro + live landing screen
            await cdp.eval_js("window.scrollTo(0, 0)")
            s0_frames = await rec.hold_live(2.5, interval=0.9)
            scenes.append(
                {
                    "type": "real_audio_intro",
                    "frames": s0_frames,
                    "title": "CausalTwin — Live Website Walkthrough",
                    "caption": "Presented by Parvinder Kaur  ·  SNH-AI-01  ·  https://causaltwin-nine.vercel.app",
                    "speech": "",
                }
            )

            # SCENE 1: Overview of Live Dashboard & Real-Time Streaming
            s1_frames: list[dict] = []
            pos_kpi = await _get_element_center(cdp, "document.querySelector('section')")
            if pos_kpi:
                s1_frames.extend(await rec.move_cursor_to(pos_kpi[0] * 0.4, pos_kpi[1], steps=6))
            s1_frames.extend(await rec.hold_live(3.8, interval=1.2))
            scenes.append(
                {
                    "type": "web",
                    "frames": s1_frames,
                    "title": "1. Live Real-Time Dashboard (causaltwin-nine.vercel.app)",
                    "caption": "Continuous telemetry streaming at nominal ~1-4% failure risk across CNC assembly sensors.",
                    "speech": (
                        "You are now looking at our live CausalTwin website running on Vercel. "
                        "At the top, the Precision CNC digital twin streams real-time sensor telemetry, "
                        "currently showing a safe nominal failure risk below five percent."
                    ),
                }
            )

            # SCENE 2: Smooth Scroll to Dynamic Causal Graph & Hover Edge + Correlation vs Causation
            s2_frames: list[dict] = []
            s2_frames.extend(await rec.smooth_scroll(430, steps=9))
            # Hover over an edge/node inside the Dynamic Causal Graph SVG to display live tooltip
            svg_pt = await _get_element_center(
                cdp,
                "document.querySelector('svg g.cursor-pointer path')",
            )
            if svg_pt:
                s2_frames.extend(await rec.move_cursor_to(svg_pt[0], svg_pt[1], steps=7))
                s2_frames.extend(await rec.hold_live(1.8, interval=0.9))
            corr_pt = await _get_element_center(
                cdp,
                "Array.from(document.querySelectorAll('span')).find(s => s.textContent.includes('Correlated Symptom'))",
            )
            if corr_pt:
                s2_frames.extend(await rec.move_cursor_to(corr_pt[0], corr_pt[1], steps=7))
            s2_frames.extend(await rec.hold_live(2.0, interval=1.0))
            scenes.append(
                {
                    "type": "web",
                    "frames": s2_frames,
                    "title": "2. Dynamic Causal Graph & Correlation vs. Intervention Causality",
                    "caption": "Hovering causal edges shows partial correlation & stability; right panel separates root levers from symptoms.",
                    "speech": (
                        "Scrolling down, our Dynamic Causal Graph learns causal links directly from live data. "
                        "Hovering any edge reveals its exact weight and bootstrap stability. "
                        "On the right, CausalTwin separates true causal levers like Spindle RPM and Coolant Flow "
                        "from downstream correlated symptoms such as Acoustic Emission and Vibration."
                    ),
                }
            )

            # SCENE 3: Scroll Back Up, Move Cursor to Inject Thermal Cascade, Click & Watch Risk Spike
            s3_frames: list[dict] = []
            s3_frames.extend(await rec.smooth_scroll(0, steps=8))
            btn_fault = await _get_btn_center(cdp, "Inject Thermal Cascade")
            if btn_fault:
                s3_frames.extend(await rec.click_at(btn_fault[0], btn_fault[1]))
            await _wait_for_text(cdp, "CRITICAL", timeout=20.0)
            s3_frames.extend(await rec.hold_live(2.8, interval=0.8))
            scenes.append(
                {
                    "type": "web",
                    "frames": s3_frames,
                    "title": "3. Clicking 'Inject Thermal Cascade' -> 99.9% Critical Failure Risk",
                    "caption": "Minimum-Intervention Engine recommends reducing Spindle RPM while rejecting Acoustic Emission.",
                    "speech": (
                        "Now watch as we click Inject Thermal Cascade. Immediately, failure probability jumps "
                        "to ninety-nine point nine percent critical. Our Minimum-Intervention Engine pinpoints "
                        "reducing Spindle RPM as the smallest fix, while proving that adjusting Acoustic Emission "
                        "gives zero percent improvement."
                    ),
                }
            )

            # SCENE 4: Click Pareto Trade-Off Frontier & 3-Test Refutation Suite + Hover Pareto Dot
            s4_frames: list[dict] = []
            s4_frames.extend(await rec.smooth_scroll(270, steps=6))
            btn_pareto = await _get_btn_center(cdp, "View Pareto Trade-Off Frontier")
            if btn_pareto:
                s4_frames.extend(await rec.click_at(btn_pareto[0], btn_pareto[1]))
            await _wait_for_text(cdp, "Safe Envelope", timeout=15.0)
            btn_conf = await _get_btn_center(cdp, "Confidence, Identifiability")
            if btn_conf:
                s4_frames.extend(await rec.click_at(btn_conf[0], btn_conf[1]))
            await _wait_for_text(cdp, "Placebo Treatment Permutation", timeout=15.0)
            s4_frames.extend(await rec.smooth_scroll(320, steps=4))
            dot_pt = await _get_element_center(
                cdp,
                "Array.from(document.querySelectorAll('svg circle')).find(c => parseFloat(c.getAttribute('r') || '0') >= 3.5)",
            )
            if dot_pt:
                s4_frames.extend(await rec.move_cursor_to(dot_pt[0], dot_pt[1], steps=7))
            s4_frames.extend(await rec.hold_live(2.0, interval=1.0))
            scenes.append(
                {
                    "type": "web",
                    "frames": s4_frames,
                    "title": "4. Interactive Pareto Frontier & 3-Test Refutation Suite",
                    "caption": "Hovering/clicking Pareto effort points & inspecting Placebo, Random Common Cause, and Subset checks.",
                    "speech": (
                        "Opening the Pareto Trade-Off Frontier shows intervention effort versus failure risk, "
                        "highlighting where Spindle RPM crosses the fifteen percent safety envelope. "
                        "Below it, all three statistical refutation tests—Placebo Permutation, Random Common Cause, "
                        "and eighty percent Subset stability—pass live."
                    ),
                }
            )

            # SCENE 5: Click Load into What-If -> Scroll Smoothly to Counterfactual Timeline Diff
            s5_frames: list[dict] = []
            s5_frames.extend(await rec.smooth_scroll(180, steps=5))
            btn_wi = await _get_btn_center(cdp, "Load into What-If")
            if btn_wi:
                s5_frames.extend(await rec.click_at(btn_wi[0], btn_wi[1]))
            await _wait_for_text(cdp, "Counterfactual Timeline Diff", timeout=15.0)
            target_y = await cdp.eval_js(
                """(() => {
                    const el = Array.from(document.querySelectorAll('div')).reverse().find(
                        d => d.textContent && d.textContent.includes('Counterfactual Timeline Diff') && d.querySelector('svg')
                    );
                    if (!el) return 1150;
                    const r = el.getBoundingClientRect();
                    return Math.max(0, window.scrollY + r.top - 150);
                })()"""
            )
            s5_frames.extend(await rec.smooth_scroll(float(target_y or 1150), steps=10))
            s5_frames.extend(await rec.hold_live(2.5, interval=0.9))
            scenes.append(
                {
                    "type": "web",
                    "frames": s5_frames,
                    "title": "5. What-If Counterfactual Simulator & 35-Tick Timeline Diff",
                    "caption": "Compares the actual failure spike (red) against the counterfactual trajectory (green dashed).",
                    "speech": (
                        "Clicking Load into What-If simulates Pearl's do-calculus intervention. "
                        "The Counterfactual Timeline Diff replays the last thirty-five ticks, showing in green "
                        "the low-risk path the system would have taken instead of spiking into failure."
                    ),
                }
            )

            # SCENE 6: Scroll Up, Click Actuate on Live Twin -> Watch Recovery & Switch to Cloud K8s
            s6_frames: list[dict] = []
            s6_frames.extend(await rec.smooth_scroll(200, steps=8))
            btn_act = await _get_btn_center(cdp, "Actuate on Live Twin")
            if btn_act:
                s6_frames.extend(await rec.click_at(btn_act[0], btn_act[1]))
            await _wait_for_text(cdp, "INTERVENTION_APPLIED", timeout=15.0)
            s6_frames.extend(await rec.smooth_scroll(0, steps=6))
            s6_frames.extend(await rec.hold_live(2.0, interval=0.9))
            # Switch scenario live to Cloud K8s
            sel_pt = await _get_element_center(cdp, "document.querySelector('select')")
            if sel_pt:
                s6_frames.extend(await rec.click_at(sel_pt[0], sel_pt[1]))
            await cdp.eval_js(
                """(() => {
                    const sel = document.querySelector('select');
                    if (sel) {
                        sel.value = 'cloud_k8s';
                        sel.dispatchEvent(new Event('change', { bubbles: true }));
                    }
                })()"""
            )
            await _wait_for_text(cdp, "Cloud Microservices", timeout=15.0)
            s6_frames.extend(await rec.hold_live(2.2, interval=0.9))
            scenes.append(
                {
                    "type": "web",
                    "frames": s6_frames,
                    "title": "6. Live Actuation Recovery & Switching to Cloud Kubernetes Twin",
                    "caption": "Risk recovers to nominal after actuation, then switches live to Cloud Microservices & DB Mesh.",
                    "speech": (
                        "Finally, clicking Actuate on Live Twin applies the fix in real time and brings failure risk "
                        "right back to nominal. And from the top menu, we can switch seamlessly to our Cloud "
                        "Kubernetes twin—or upload any custom CSV dataset. Thank you for watching."
                    ),
                }
            )

        return scenes
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        shutil.rmtree(profile_dir, ignore_errors=True)


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\calibrib.ttf", r"C:\Windows\Fonts\arialbd.ttf"]
        if bold
        else [r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\calibri.ttf", r"C:\Windows\Fonts\arial.ttf"]
    )
    for c in candidates:
        if Path(c).exists():
            return ImageFont.truetype(c, size)
    return ImageFont.load_default()


def _draw_cursor_and_ripple(draw: ImageDraw.ImageDraw, x: float, y: float, ripple: float) -> None:
    if ripple > 0.0:
        rad = int(10 + ripple * 24)
        alpha = int(220 * (1.0 - ripple * 0.7))
        draw.ellipse([(x - rad, y - rad), (x + rad, y + rad)], outline=(34, 211, 238, alpha), width=3)

    # Crisp arrow cursor with dark border + white fill
    pts = [
        (x, y),
        (x, y + 20),
        (x + 5, y + 15),
        (x + 10, y + 24),
        (x + 13, y + 22),
        (x + 8, y + 13),
        (x + 15, y + 13),
    ]
    draw.polygon([(px + 1, py + 1) for px, py in pts], fill=(0, 0, 0, 140))
    draw.polygon(pts, fill=(255, 255, 255, 255), outline=(15, 23, 42, 255))


def _compose_live_frame(frame_meta: dict, title: str, caption: str, progress: float) -> np.ndarray:
    canvas = Image.new("RGBA", (WIDTH, HEIGHT), (15, 23, 42, 255))
    draw = ImageDraw.Draw(canvas)

    # Realistic browser bar showing https://causaltwin-nine.vercel.app
    draw.rectangle([(0, 0), (WIDTH, CHROME_BAR_H)], fill=(17, 24, 39, 255))
    draw.line([(0, CHROME_BAR_H - 1), (WIDTH, CHROME_BAR_H - 1)], fill=(37, 50, 72, 255), width=1)
    for idx, col in enumerate([(239, 68, 68), (245, 158, 11), (16, 185, 129)]):
        cx = 22 + idx * 18
        draw.ellipse([(cx - 5, 17), (cx + 5, 27)], fill=col)

    draw.rounded_rectangle([(92, 8), (WIDTH - 245, 36)], radius=12, fill=(30, 41, 59, 255), outline=(51, 65, 85, 255))
    f_url = _load_font(14, bold=False)
    f_badge = _load_font(12, bold=True)
    draw.text((110, 13), f"LIVE   {LIVE_URL}", font=f_url, fill=(226, 232, 240, 255))
    draw.rounded_rectangle([(WIDTH - 228, 10), (WIDTH - 18, 34)], radius=10, fill=(13, 148, 136, 45), outline=(16, 185, 129, 180))
    draw.text((WIDTH - 212, 14), "SNH-AI-01 · PARVINDER KAUR", font=f_badge, fill=(110, 231, 183, 255))

    shot = Image.open(frame_meta["path"]).convert("RGBA").resize((WIDTH, VIEW_H), Image.Resampling.LANCZOS)
    canvas.paste(shot, (0, CHROME_BAR_H))

    # Overlay cursor, click ripple & clean bottom subtitle bar
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    _draw_cursor_and_ripple(
        odraw,
        frame_meta["cx"],
        CHROME_BAR_H + frame_meta["cy"],
        frame_meta["ripple"],
    )

    bar_top = HEIGHT - 76
    odraw.rectangle([(0, bar_top), (WIDTH, HEIGHT)], fill=(8, 12, 20, 224))
    odraw.line([(0, bar_top), (WIDTH, bar_top)], fill=(34, 211, 238, 180), width=2)
    f_t = _load_font(18, bold=True)
    f_c = _load_font(14, bold=False)
    odraw.text((22, bar_top + 10), title, font=f_t, fill=(34, 211, 238, 255))
    odraw.text((22, bar_top + 37), caption, font=f_c, fill=(226, 232, 240, 255))
    odraw.rectangle([(0, HEIGHT - 4), (int(WIDTH * progress), HEIGHT)], fill=(16, 185, 129, 255))

    final_img = Image.alpha_composite(canvas, overlay).convert("RGB")
    return cv2.cvtColor(np.array(final_img), cv2.COLOR_RGB2BGR)


async def prepare_parvinder_voice_segments(
    scenes: list[dict], work_dir: Path, ffmpeg_exe: str
) -> list[tuple[Path, float]]:
    audio_dir = work_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)

    # 1. Clean & trim silence from Parvinder's real uploaded audio reference (for kNN-VC matching set)
    ref_raw_wav = audio_dir / "parvinder_real_24k.wav"
    ref_clean_16k = audio_dir / "parvinder_ref_16k.wav"
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-i",
            str(PARVINDER_M4A),
            "-af",
            "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar",
            "24000",
            "-ac",
            "1",
            str(ref_raw_wav),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-i",
            str(PARVINDER_M4A),
            "-af",
            "silenceremove=start_periods=1:start_silence=0.1:start_threshold=-40dB:stop_periods=-1:stop_duration=0.15:stop_threshold=-40dB",
            "-ar",
            "16000",
            "-ac",
            "1",
            str(ref_clean_16k),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    print("Loading kNN-VC speaker conversion model (using Parvinder's real voice sample)...")
    knn_vc = torch.hub.load(
        "bshall/knn-vc",
        "knn_vc",
        prematched=True,
        trust_repo=True,
        pretrained=True,
        device="cpu",
    )
    matching_set = knn_vc.get_matching_set([str(ref_clean_16k)])

    results: list[tuple[Path, float]] = []
    for idx, sc in enumerate(scenes):
        if sc["type"] == "real_audio_intro":
            # Use Parvinder's EXACT real voice recording for Scene 0!
            pad_wav = audio_dir / f"seg_{idx}_pad.wav"
            with wave.open(str(ref_raw_wav), "rb") as w:
                dur = w.getnframes() / float(w.getframerate())
            pad_dur = dur + 0.45
            subprocess.run(
                [
                    ffmpeg_exe,
                    "-y",
                    "-i",
                    str(ref_raw_wav),
                    "-af",
                    "apad=pad_dur=0.45",
                    "-t",
                    f"{pad_dur:.3f}",
                    str(pad_wav),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            results.append((pad_wav, pad_dur))
            continue

        # Synthesize Indian English speech guide -> convert voice timbre to Parvinder's voice via kNN-VC
        src_mp3 = audio_dir / f"src_{idx}.mp3"
        src_16k = audio_dir / f"src_{idx}_16k.wav"
        cloned_16k = audio_dir / f"cloned_{idx}_16k.wav"
        pad_24k = audio_dir / f"seg_{idx}_pad.wav"

        comm = edge_tts.Communicate(sc["speech"], BASE_TTS_VOICE, rate="+2%")
        await comm.save(str(src_mp3))

        subprocess.run(
            [ffmpeg_exe, "-y", "-i", str(src_mp3), "-ar", "16000", "-ac", "1", str(src_16k)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        query_seq = knn_vc.get_features(str(src_16k))
        out_wav = knn_vc.match(query_seq, matching_set, topk=6)
        sf.write(str(cloned_16k), out_wav.cpu().numpy(), 16000)

        with wave.open(str(cloned_16k), "rb") as w:
            dur = w.getnframes() / float(w.getframerate())
        pad_dur = dur + 0.50

        subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-i",
                str(cloned_16k),
                "-af",
                "loudnorm=I=-16:TP=-1.5:LRA=11,apad=pad_dur=0.50",
                "-ar",
                "24000",
                "-ac",
                "1",
                "-t",
                f"{pad_dur:.3f}",
                str(pad_24k),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        results.append((pad_24k, pad_dur))
        print(f"Converted scene {idx} audio to Parvinder's voice ({pad_dur:.1f}s)")

    return results


def build_final_video(
    scenes: list[dict],
    audio_segs: list[tuple[Path, float]],
    out_mp4: Path,
    work_dir: Path,
    ffmpeg_exe: str,
) -> None:
    silent_mp4 = work_dir / "silent.mp4"
    writer = cv2.VideoWriter(str(silent_mp4), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (WIDTH, HEIGHT))
    if not writer.isOpened():
        raise RuntimeError("Failed to open OpenCV VideoWriter.")

    total = len(scenes)
    frames_written = 0

    for idx, (sc, (_, dur)) in enumerate(zip(scenes, audio_segs)):
        target_end_frame = int(round(sum(d for _, d in audio_segs[: idx + 1]) * FPS))
        n_frames = max(FPS, target_end_frame - frames_written)

        raw_frames = sc["frames"]
        prog = (idx + 1) / max(1, total)

        # Render unique composed frames first, then distribute smoothly over scene duration
        composed = [
            _compose_live_frame(fm, sc["title"], sc["caption"], prog)
            for fm in raw_frames
        ]

        # Give action/motion frames proportional pacing, holding the final settled frame for remainder
        n_motion = len(composed)
        for f_i in range(n_frames):
            # Play motion frames at ~4-6 fps natural pace at start/middle, then settle cleanly on final frame
            motion_idx = min(n_motion - 1, int(f_i / max(1, (n_frames * 0.65) / max(1, n_motion))))
            writer.write(composed[motion_idx])
            frames_written += 1

    writer.release()

    concat_txt = work_dir / "concat.txt"
    concat_txt.write_text(
        "\n".join(f"file '{wav.as_posix()}'" for wav, _ in audio_segs),
        encoding="utf-8",
    )
    full_wav = work_dir / "narration.wav"
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_txt),
            "-c",
            "copy",
            str(full_wav),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-i",
            str(silent_mp4),
            "-i",
            str(full_wav),
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "21",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            "-shortest",
            str(out_mp4),
        ],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({res.returncode}):\n{res.stderr}")


async def main() -> None:
    if not PARVINDER_M4A.exists():
        raise FileNotFoundError(f"Missing Parvinder voice sample: {PARVINDER_M4A}")

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    work_dir = Path(tempfile.mkdtemp(prefix="causaltwin_realvoice_"))
    try:
        scenes = await record_live_website(work_dir / "frames")
        audio_segs = await prepare_parvinder_voice_segments(scenes, work_dir, ffmpeg_exe)
        total_sec = sum(d for _, d in audio_segs)
        print(f"Total live walkthrough duration: {total_sec:.1f}s")

        out_mp4 = Path("docs/CausalTwin_Live_Website_Parvinder_Voice.mp4")
        build_final_video(scenes, audio_segs, out_mp4, work_dir, ffmpeg_exe)
        print(f"Rendered final live video: {out_mp4} ({out_mp4.stat().st_size} bytes)")
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
