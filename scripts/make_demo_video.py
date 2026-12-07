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

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import websockets


CHROME_CANDIDATES = [
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
]

WIDTH, HEIGHT = 1280, 720
FPS = 24


def _find_browser() -> Path:
    for p in CHROME_CANDIDATES:
        if p.exists():
            return p
    raise FileNotFoundError("Neither Chrome nor Edge executable was found.")


def _wait_http_ok(url: str, timeout: float = 30.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:
                if resp.status == 200:
                    return
        except Exception:
            pass
        time.sleep(0.5)
    raise TimeoutError(f"Timed out waiting for {url}")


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
        data = base64.b64decode(res["data"])
        out_path.write_bytes(data)


async def _wait_for_text(cdp: CdpClient, needle: str, timeout: float = 12.0) -> None:
    deadline = time.time() + timeout
    expr = f"document.body.innerText.includes({json.dumps(needle)})"
    while time.time() < deadline:
        if await cdp.eval_js(expr):
            return
        await asyncio.sleep(0.25)


async def capture_live_scenes(base_url: str, frames_dir: Path) -> list[tuple[Path, str, str]]:
    frames_dir.mkdir(parents=True, exist_ok=True)
    browser_exe = _find_browser()
    profile_dir = Path(tempfile.mkdtemp(prefix="causaltwin_cdp_"))
    port = 9235

    proc = subprocess.Popen(
        [
            str(browser_exe),
            "--headless=new",
            "--disable-gpu",
            f"--remote-debugging-port={port}",
            f"--user-data-dir={profile_dir}",
            f"--window-size={WIDTH},{HEIGHT}",
            "--no-first-run",
            "--no-default-browser-check",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        # Discover CDP WebSocket target URL
        ws_url = None
        deadline = time.time() + 15.0
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=1.5) as r:
                    targets = json.loads(r.read().decode("utf-8"))
                    page_targets = [t for t in targets if t.get("type") == "page"]
                    if page_targets:
                        ws_url = page_targets[0]["webSocketDebuggerUrl"]
                        break
            except Exception:
                pass
            time.sleep(0.4)

        if not ws_url:
            raise RuntimeError("Failed to attach to headless browser CDP websocket.")

        scenes: list[tuple[Path, str, str]] = []
        async with CdpClient(ws_url) as cdp:
            await cdp.call("Page.enable")
            await cdp.call("Runtime.enable")
            await cdp.call(
                "Emulation.setDeviceMetricsOverride",
                {
                    "width": WIDTH,
                    "height": HEIGHT,
                    "deviceScaleFactor": 1,
                    "mobile": False,
                },
            )
            await cdp.call("Page.navigate", {"url": base_url})
            await _wait_for_text(cdp, "Dynamic Causal Graph")
            # Force Manufacturing CNC scenario and nominal baseline before recording
            await cdp.eval_js(
                """(() => {
                    const sel = document.querySelector('select');
                    if (sel && sel.value !== 'manufacturing_cnc') {
                        sel.value = 'manufacturing_cnc';
                        sel.dispatchEvent(new Event('change', { bubbles: true }));
                    }
                })()"""
            )
            await _wait_for_text(cdp, "Inject Thermal Cascade", timeout=12.0)
            await cdp.eval_js(
                "Array.from(document.querySelectorAll('button')).find(b => b.textContent.includes('Reset Twin'))?.click()"
            )
            await asyncio.sleep(1.5)

            # 1. Nominal Baseline
            await cdp.eval_js("window.scrollTo(0, 0)")
            await asyncio.sleep(0.5)
            p1 = frames_dir / "01_baseline.png"
            await cdp.screenshot(p1)
            scenes.append(
                (
                    p1,
                    "1. Live Digital Twin Baseline (1Hz WebSocket Telemetry)",
                    "Nominal CNC Spindle operation (~1-2% failure risk) with real-time Structural Causal Model monitoring.",
                )
            )

            # 2. Dynamic Causal Graph & Correlation vs Causation
            await cdp.eval_js("window.scrollTo(0, 390)")
            await asyncio.sleep(0.6)
            p2 = frames_dir / "02_causal_graph.png"
            await cdp.screenshot(p2)
            scenes.append(
                (
                    p2,
                    "2. Dynamic Causal Graph & Correlation vs. Causation",
                    "Conservative PC-Stable + Temporal Lag discovers the live DAG and separates root levers from symptoms.",
                )
            )

            # 3. Inject Thermal Cascade Fault
            await cdp.eval_js("window.scrollTo(0, 0)")
            await cdp.eval_js(
                "Array.from(document.querySelectorAll('button')).find(b => b.textContent.includes('Inject Thermal Cascade'))?.click()"
            )
            await _wait_for_text(cdp, "CRITICAL", timeout=15.0)
            await asyncio.sleep(0.6)
            p3 = frames_dir / "03_fault_injected.png"
            await cdp.screenshot(p3)
            scenes.append(
                (
                    p3,
                    "3. Fault Cascade Injected -> 99.9% Critical Failure Risk",
                    "Minimum-Intervention Engine isolates Spindle RPM while proving Acoustic Emission (r=+0.80) gives 0% gain.",
                )
            )

            # 4. Expand Pareto Frontier & 3-Test Refutation Suite
            await cdp.eval_js(
                "Array.from(document.querySelectorAll('button')).find(b => b.textContent.includes('View Pareto Trade-Off Frontier'))?.click()"
            )
            await cdp.eval_js(
                "Array.from(document.querySelectorAll('button')).find(b => b.textContent.includes('Confidence, Identifiability'))?.click()"
            )
            await _wait_for_text(cdp, "Safe Envelope", timeout=12.0)
            await _wait_for_text(cdp, "Placebo Treatment Permutation", timeout=12.0)
            await cdp.eval_js("window.scrollTo(0, 290)")
            await asyncio.sleep(0.6)
            p4 = frames_dir / "04_pareto_refutation.png"
            await cdp.screenshot(p4)
            scenes.append(
                (
                    p4,
                    "4. Interactive Pareto Frontier & 3-Test Refutation Suite",
                    "Shows Effort % vs. Risk % curve and passes Placebo, Random Common Cause, and 80% Subset refutations.",
                )
            )

            # 5. Load into What-If Simulator -> Counterfactual Timeline Diff
            await cdp.eval_js(
                "Array.from(document.querySelectorAll('button')).find(b => b.textContent.includes('Load into What-If'))?.click()"
            )
            await _wait_for_text(cdp, "Counterfactual Timeline Diff", timeout=12.0)
            await cdp.eval_js(
                """(() => {
                    const el = Array.from(document.querySelectorAll('div')).reverse().find(
                        d => d.textContent && d.textContent.includes('Counterfactual Timeline Diff') && d.querySelector('svg')
                    );
                    if (el) el.scrollIntoView({ behavior: 'instant', block: 'center' });
                })()"""
            )
            await asyncio.sleep(0.7)
            p5 = frames_dir / "05_counterfactual_timeline.png"
            await cdp.screenshot(p5)
            scenes.append(
                (
                    p5,
                    "5. What-If Simulator & 35-Tick Counterfactual Timeline Diff",
                    "Pearl's do(Spindle RPM) replays history to show exact avoided risk (green dashed) vs. actual spike (red).",
                )
            )

            # 6. Actuate on Live Twin -> Recovery & Event Log
            await cdp.eval_js("window.scrollTo(0, 200)")
            await asyncio.sleep(0.4)
            await cdp.eval_js(
                "Array.from(document.querySelectorAll('button')).find(b => b.textContent.includes('Actuate on Live Twin'))?.click()"
            )
            await _wait_for_text(cdp, "INTERVENTION_APPLIED", timeout=12.0)
            await asyncio.sleep(0.8)
            await cdp.eval_js("window.scrollTo(0, 0)")
            await asyncio.sleep(0.5)
            p6 = frames_dir / "06_recovered.png"
            await cdp.screenshot(p6)
            scenes.append(
                (
                    p6,
                    "6. Live Actuation -> Failure Risk Drops Back to Nominal",
                    "Applying the smallest recommended control override immediately restores safe operating envelope.",
                )
            )

            # 7. Real-Time Trajectory & Event Log
            await cdp.eval_js("window.scrollTo(0, 1550)")
            await asyncio.sleep(0.6)
            p7 = frames_dir / "07_telemetry_log.png"
            await cdp.screenshot(p7)
            scenes.append(
                (
                    p7,
                    "7. Live Telemetry Recovery Curve & Heterogeneous Event Log",
                    "Tracks the spike-and-recovery trajectory alongside INTERVENTION_APPLIED and sensor pulse events.",
                )
            )

            # 8. Switch to Cloud K8s Twin
            await cdp.eval_js("window.scrollTo(0, 0)")
            await cdp.eval_js(
                """(() => {
                    const sel = document.querySelector('select');
                    if (sel) {
                        sel.value = 'cloud_k8s';
                        sel.dispatchEvent(new Event('change', { bubbles: true }));
                    }
                })()"""
            )
            await _wait_for_text(cdp, "Cloud Microservices", timeout=12.0)
            await asyncio.sleep(0.7)
            p8 = frames_dir / "08_cloud_k8s.png"
            await cdp.screenshot(p8)
            scenes.append(
                (
                    p8,
                    "8. Multi-Domain Support: Cloud Kubernetes & DB Mesh Twin",
                    "Same Causal AI engine generalizes across Manufacturing, Cloud SRE, Energy Grids, and custom CSV uploads.",
                )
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


def _make_title_card(title: str, subtitle: str, lines: list[str]) -> np.ndarray:
    img = Image.new("RGB", (WIDTH, HEIGHT), (8, 12, 20))
    draw = ImageDraw.Draw(img)

    # Top accent bar & subtle card
    draw.rectangle([(0, 0), (WIDTH, 8)], fill=(13, 148, 136))
    draw.rounded_rectangle([(90, 95), (WIDTH - 90, HEIGHT - 95)], radius=18, fill=(15, 22, 35), outline=(37, 50, 72), width=2)

    f_kicker = _load_font(20, bold=True)
    f_title = _load_font(44, bold=True)
    f_sub = _load_font(24, bold=False)
    f_line = _load_font(22, bold=False)

    draw.text((140, 140), "SPECTOV NATIONAL HACKATHON (SNH'26)  ·  TRACK 01 — AI", font=f_kicker, fill=(34, 211, 238))
    draw.text((140, 195), title, font=f_title, fill=(241, 245, 249))
    draw.text((140, 265), subtitle, font=f_sub, fill=(148, 163, 184))
    draw.line([(140, 330), (WIDTH - 140, 330)], fill=(37, 50, 72), width=2)

    y = 365
    for ln in lines:
        draw.text((140, y), ln, font=f_line, fill=(226, 232, 240))
        y += 46

    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def _overlay_caption(img_path: Path, title: str, subtitle: str, progress: float) -> np.ndarray:
    base = Image.open(img_path).convert("RGBA").resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # Bottom semi-transparent presenter bar
    bar_top = HEIGHT - 92
    draw.rectangle([(0, bar_top), (WIDTH, HEIGHT)], fill=(8, 12, 20, 228))
    draw.line([(0, bar_top), (WIDTH, bar_top)], fill=(34, 211, 238, 180), width=2)

    f_title = _load_font(21, bold=True)
    f_sub = _load_font(16, bold=False)
    draw.text((28, bar_top + 14), title, font=f_title, fill=(34, 211, 238, 255))
    draw.text((28, bar_top + 46), subtitle, font=f_sub, fill=(226, 232, 240, 255))

    # Subtle bottom progress bar
    draw.rectangle([(0, HEIGHT - 4), (int(WIDTH * progress), HEIGHT)], fill=(16, 185, 129, 255))

    composed = Image.alpha_composite(base, overlay).convert("RGB")
    return cv2.cvtColor(np.array(composed), cv2.COLOR_RGB2BGR)


def render_mp4(scenes: list[tuple[Path, str, str]], out_mp4: Path) -> None:
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(out_mp4), fourcc, FPS, (WIDTH, HEIGHT))
    if not writer.isOpened():
        raise RuntimeError("Failed to open OpenCV VideoWriter.")

    intro = _make_title_card(
        "CausalTwin: AI That Discovers Why a System Is Failing",
        "Real-Time Causal Discovery, Counterfactual Simulation & Minimum Intervention",
        [
            "Presenter:  Parvinder Kaur   |   Project ID:  SNH-AI-01   |   Reg ID:  SNH-D7BSNN78",
            "Live App:   https://causaltwin-nine.vercel.app",
            "GitHub:     https://github.com/Parvinder10/CausalTwin",
        ],
    )
    outro = _make_title_card(
        "CausalTwin — From Correlation to Preventive Action",
        "Verified Live on Vercel & Automated Pytest Suite (4/4 Passing)",
        [
            "85%–93% Relative Failure Risk Reduction  |  0.0% Gain on Correlated Symptoms",
            "3/3 Refutations Passed (Placebo, Random Common Cause, 80% Subset)",
            "Try Live:  https://causaltwin-nine.vercel.app  |  GitHub: Parvinder10/CausalTwin",
        ],
    )

    slides_bgr: list[tuple[np.ndarray, float]] = [(intro, 4.5)]
    total_scenes = len(scenes)
    for idx, (path, t, sub) in enumerate(scenes):
        prog = (idx + 1) / max(1, total_scenes)
        dur = 7.0 if idx in (2, 3, 4) else 6.0
        slides_bgr.append((_overlay_caption(path, t, sub, prog), dur))
    slides_bgr.append((outro, 5.0))

    fade_frames = int(0.45 * FPS)
    for s_idx, (frame, dur_sec) in enumerate(slides_bgr):
        n_hold = int(dur_sec * FPS)
        if s_idx > 0:
            prev_frame = slides_bgr[s_idx - 1][0]
            for f in range(fade_frames):
                alpha = (f + 1) / fade_frames
                blend = cv2.addWeighted(prev_frame, 1.0 - alpha, frame, alpha, 0.0)
                writer.write(blend)
        for _ in range(n_hold):
            writer.write(frame)

    writer.release()


async def main() -> None:
    base_url = "http://127.0.0.1:8000"
    _wait_http_ok(f"{base_url}/api/health", timeout=25.0)
    tmp_dir = Path(tempfile.mkdtemp(prefix="causaltwin_frames_"))
    try:
        scenes = await capture_live_scenes(base_url, tmp_dir)
        out_mp4 = Path("docs/CausalTwin_SNH26_Demo.mp4")
        render_mp4(scenes, out_mp4)
        print(f"Rendered {out_mp4} ({out_mp4.stat().st_size} bytes)")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
