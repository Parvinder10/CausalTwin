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
import websockets


CHROME_CANDIDATES = [
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
]

WIDTH, HEIGHT = 1280, 720
CHROME_BAR_H = 44
VIEW_H = HEIGHT - CHROME_BAR_H
FPS = 24
VOICE = "en-US-JennyNeural"
LIVE_URL = "https://causaltwin-nine.vercel.app"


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


async def _wait_for_text(cdp: CdpClient, needle: str, timeout: float = 25.0) -> None:
    deadline = time.time() + timeout
    expr = f"document.body && document.body.innerText.includes({json.dumps(needle)})"
    while time.time() < deadline:
        if await cdp.eval_js(expr):
            return
        await asyncio.sleep(0.3)


async def capture_live_website_scenes(frames_dir: Path) -> list[dict]:
    frames_dir.mkdir(parents=True, exist_ok=True)
    browser_exe = _find_browser()
    profile_dir = Path(tempfile.mkdtemp(prefix="causaltwin_live_cdp_"))
    port = 9239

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
            time.sleep(0.4)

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

            print(f"Navigating to live website: {LIVE_URL}")
            await cdp.call("Page.navigate", {"url": LIVE_URL})
            await _wait_for_text(cdp, "Dynamic Causal Graph", timeout=30.0)
            await _wait_for_text(cdp, "Inject Thermal Cascade", timeout=20.0)
            await cdp.eval_js(
                "Array.from(document.querySelectorAll('button')).find(b => b.textContent.includes('Reset Twin'))?.click()"
            )
            await asyncio.sleep(2.2)

            # Scene 1: Live Website Top Baseline (capture 3 frames across live ticks)
            await cdp.eval_js("window.scrollTo(0, 0)")
            s1_frames = []
            for k in range(3):
                p = frames_dir / f"s1_{k}.png"
                await cdp.screenshot(p)
                s1_frames.append(p)
                if k < 2:
                    await asyncio.sleep(1.9)
            scenes.append(
                {
                    "type": "web",
                    "frames": s1_frames,
                    "title": "Live Website: CausalTwin Real-Time Dashboard",
                    "caption": "Streaming live telemetry on causaltwin-nine.vercel.app at nominal ~1-2% failure risk.",
                    "speech": (
                        "Here is the live CausalTwin web application running in production on Vercel. "
                        "At the top, our Precision CNC Thermal Assembly digital twin streams live telemetry, "
                        "currently showing a safe nominal failure risk around one to two percent. "
                        "Operators can also upload custom CSV datasets or switch between Manufacturing, "
                        "Cloud Kubernetes, and Energy Microgrid twins."
                    ),
                }
            )

            # Scene 2: Dynamic Causal Graph & Correlation vs Causation
            await cdp.eval_js("window.scrollTo(0, 420)")
            await asyncio.sleep(0.8)
            p2 = frames_dir / "s2_0.png"
            await cdp.screenshot(p2)
            scenes.append(
                {
                    "type": "web",
                    "frames": [p2],
                    "title": "Dynamic Causal Graph & Correlation vs. Causality",
                    "caption": "PC-Stable discovery separates actionable root levers (Spindle RPM, Coolant) from symptoms.",
                    "speech": (
                        "Scrolling down, the Dynamic Causal Graph on the left discovers causal relationships "
                        "continuously from data using Conservative PC-Stable and temporal lag orientation. "
                        "On the right, CausalTwin compares observational correlation against true interventional "
                        "do-ATE—proving that Spindle RPM and Coolant Flow are true causal levers, while "
                        "Acoustic Emission and Vibration are merely downstream correlated symptoms."
                    ),
                }
            )

            # Scene 3: Inject Thermal Cascade Fault on Live Site
            await cdp.eval_js("window.scrollTo(0, 0)")
            await asyncio.sleep(0.3)
            await cdp.eval_js(
                "Array.from(document.querySelectorAll('button')).find(b => b.textContent.includes('Inject Thermal Cascade'))?.click()"
            )
            await _wait_for_text(cdp, "CRITICAL", timeout=20.0)
            await asyncio.sleep(0.9)
            p3 = frames_dir / "s3_0.png"
            await cdp.screenshot(p3)
            scenes.append(
                {
                    "type": "web",
                    "frames": [p3],
                    "title": "Fault Cascade Injected -> 99.9% Critical Risk",
                    "caption": "Recommends reducing Spindle RPM while rejecting Acoustic Emission (0.0% causal improvement).",
                    "speech": (
                        "Now let's inject a live Thermal Cascade fault. Immediately, failure probability surges "
                        "to ninety-nine point nine percent critical. Instead of issuing vague alerts, "
                        "our Minimum-Intervention Engine identifies the smallest actionable fix: reducing Spindle RPM, "
                        "and explicitly explains why changing correlated Acoustic Emission produces zero percent improvement."
                    ),
                }
            )

            # Scene 4: Pareto Trade-Off Frontier & 3-Test Refutation Suite
            await cdp.eval_js(
                "Array.from(document.querySelectorAll('button')).find(b => b.textContent.includes('View Pareto Trade-Off Frontier'))?.click()"
            )
            await cdp.eval_js(
                "Array.from(document.querySelectorAll('button')).find(b => b.textContent.includes('Confidence, Identifiability'))?.click()"
            )
            await _wait_for_text(cdp, "Safe Envelope", timeout=15.0)
            await _wait_for_text(cdp, "Placebo Treatment Permutation", timeout=15.0)
            await cdp.eval_js("window.scrollTo(0, 290)")
            await asyncio.sleep(0.8)
            p4 = frames_dir / "s4_0.png"
            await cdp.screenshot(p4)
            scenes.append(
                {
                    "type": "web",
                    "frames": [p4],
                    "title": "Pareto Frontier & 3-Test Statistical Refutation Suite",
                    "caption": "Effort vs. Risk curves + Placebo, Random Common Cause, and 80% Subset checks all pass.",
                    "speech": (
                        "Expanding the recommendation panel reveals two validation layers. "
                        "The interactive Pareto Frontier plots intervention effort against failure risk across every "
                        "controllable lever, marking where Spindle RPM crosses the fifteen percent safety threshold. "
                        "Below it, all three statistical refutation checks—Placebo Permutation, Random Common Cause, "
                        "and eighty percent Data Subset stability—pass live."
                    ),
                }
            )

            # Scene 5: What-If Simulator & 35-Tick Counterfactual Timeline Diff
            await cdp.eval_js(
                "Array.from(document.querySelectorAll('button')).find(b => b.textContent.includes('Load into What-If'))?.click()"
            )
            await _wait_for_text(cdp, "Counterfactual Timeline Diff", timeout=15.0)
            await cdp.eval_js(
                """(() => {
                    const el = Array.from(document.querySelectorAll('div')).reverse().find(
                        d => d.textContent && d.textContent.includes('Counterfactual Timeline Diff') && d.querySelector('svg')
                    );
                    if (el) el.scrollIntoView({ behavior: 'instant', block: 'center' });
                })()"""
            )
            await asyncio.sleep(0.8)
            p5 = frames_dir / "s5_0.png"
            await cdp.screenshot(p5)
            scenes.append(
                {
                    "type": "web",
                    "frames": [p5],
                    "title": "What-If Simulator & 35-Tick Counterfactual Timeline Diff",
                    "caption": "Pearl's do(Spindle RPM) shows avoided failure trajectory (green dashed) vs. actual spike (red).",
                    "speech": (
                        "Next, clicking Load into What-If runs Pearl's do-calculus simulation. "
                        "We see failure probability drop sharply with ninety percent confidence intervals, "
                        "alongside our Counterfactual Timeline Diff—replaying the last thirty-five ticks to show "
                        "the green dashed trajectory the system would have followed had we intervened earlier."
                    ),
                }
            )

            # Scene 6: Actuate on Live Twin & Observe Recovery
            await cdp.eval_js("window.scrollTo(0, 200)")
            await asyncio.sleep(0.4)
            await cdp.eval_js(
                "Array.from(document.querySelectorAll('button')).find(b => b.textContent.includes('Actuate on Live Twin'))?.click()"
            )
            await _wait_for_text(cdp, "INTERVENTION_APPLIED", timeout=15.0)
            await asyncio.sleep(1.5)
            await cdp.eval_js("window.scrollTo(0, 0)")
            await asyncio.sleep(0.5)
            p6_a = frames_dir / "s6_0.png"
            await cdp.screenshot(p6_a)
            await cdp.eval_js("window.scrollTo(0, 1550)")
            await asyncio.sleep(0.7)
            p6_b = frames_dir / "s6_1.png"
            await cdp.screenshot(p6_b)
            scenes.append(
                {
                    "type": "web",
                    "frames": [p6_a, p6_b],
                    "title": "Live Actuation -> Nominal Recovery & RCA Audit Log",
                    "caption": "Risk returns to nominal; recovery curve and INTERVENTION_APPLIED event logged live.",
                    "speech": (
                        "Finally, clicking Actuate on Live Twin applies the recommended control override directly "
                        "to the running system. Causal Failure Risk drops right back to nominal, and the live "
                        "trajectory chart and event log record the full recovery—ready to export as a Root-Cause Analysis report."
                    ),
                }
            )

            # Scene 7: Switch to Cloud Kubernetes Twin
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
            await _wait_for_text(cdp, "Cloud Microservices", timeout=15.0)
            await asyncio.sleep(1.2)
            p7 = frames_dir / "s7_0.png"
            await cdp.screenshot(p7)
            scenes.append(
                {
                    "type": "web",
                    "frames": [p7],
                    "title": "Multi-Domain Twin: Cloud Kubernetes & DB Mesh",
                    "caption": "Generalizes across Manufacturing, Cloud SRE, Energy Grids, and custom CSV telemetry.",
                    "speech": (
                        "With one click, the exact same causal engine adapts to Cloud Infrastructure, "
                        "analyzing Pod Replicas, Database Pool Wait, and Retry Storms—or any custom CSV dataset you upload."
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


def _make_card(title: str, subtitle: str, bullets: list[str]) -> np.ndarray:
    img = Image.new("RGB", (WIDTH, HEIGHT), (8, 12, 20))
    draw = ImageDraw.Draw(img)
    draw.rectangle([(0, 0), (WIDTH, 8)], fill=(13, 148, 136))
    draw.rounded_rectangle([(85, 85), (WIDTH - 85, HEIGHT - 85)], radius=18, fill=(15, 22, 35), outline=(37, 50, 72), width=2)

    f_k = _load_font(19, bold=True)
    f_t = _load_font(42, bold=True)
    f_s = _load_font(22, bold=False)
    f_b = _load_font(21, bold=False)

    draw.text((130, 130), "SPECTOV NATIONAL HACKATHON (SNH'26)  ·  TRACK 01 — AI", font=f_k, fill=(34, 211, 238))
    draw.text((130, 182), title, font=f_t, fill=(241, 245, 249))
    draw.text((130, 250), subtitle, font=f_s, fill=(148, 163, 184))
    draw.line([(130, 310), (WIDTH - 130, 310)], fill=(37, 50, 72), width=2)

    y = 345
    for b in bullets:
        draw.text((130, y), b, font=f_b, fill=(226, 232, 240))
        y += 48
    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def _compose_browser_frame(png_path: Path, title: str, caption: str, progress: float) -> np.ndarray:
    canvas = Image.new("RGBA", (WIDTH, HEIGHT), (15, 23, 42, 255))
    draw = ImageDraw.Draw(canvas)

    # Realistic top browser bar showing the live Vercel URL
    draw.rectangle([(0, 0), (WIDTH, CHROME_BAR_H)], fill=(17, 24, 39, 255))
    draw.line([(0, CHROME_BAR_H - 1), (WIDTH, CHROME_BAR_H - 1)], fill=(37, 50, 72, 255), width=1)
    for idx, col in enumerate([(239, 68, 68), (245, 158, 11), (16, 185, 129)]):
        cx = 22 + idx * 18
        draw.ellipse([(cx - 5, 17), (cx + 5, 27)], fill=col)

    draw.rounded_rectangle([(92, 8), (WIDTH - 240, 36)], radius=12, fill=(30, 41, 59, 255), outline=(51, 65, 85, 255))
    f_url = _load_font(14, bold=False)
    f_badge = _load_font(12, bold=True)
    draw.text((110, 13), f"LIVE   {LIVE_URL}", font=f_url, fill=(226, 232, 240, 255))
    draw.rounded_rectangle([(WIDTH - 222, 10), (WIDTH - 20, 34)], radius=10, fill=(13, 148, 136, 45), outline=(16, 185, 129, 180))
    draw.text((WIDTH - 206, 14), "SNH-AI-01 · PARVINDER KAUR", font=f_badge, fill=(110, 231, 183, 255))

    # Live screenshot viewport
    shot = Image.open(png_path).convert("RGBA").resize((WIDTH, VIEW_H), Image.Resampling.LANCZOS)
    canvas.paste(shot, (0, CHROME_BAR_H))

    # Bottom caption strip
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    bar_top = HEIGHT - 84
    odraw.rectangle([(0, bar_top), (WIDTH, HEIGHT)], fill=(8, 12, 20, 232))
    odraw.line([(0, bar_top), (WIDTH, bar_top)], fill=(34, 211, 238, 190), width=2)
    f_t = _load_font(19, bold=True)
    f_c = _load_font(15, bold=False)
    odraw.text((24, bar_top + 12), title, font=f_t, fill=(34, 211, 238, 255))
    odraw.text((24, bar_top + 41), caption, font=f_c, fill=(226, 232, 240, 255))
    odraw.rectangle([(0, HEIGHT - 4), (int(WIDTH * progress), HEIGHT)], fill=(16, 185, 129, 255))

    final_img = Image.alpha_composite(canvas, overlay).convert("RGB")
    return cv2.cvtColor(np.array(final_img), cv2.COLOR_RGB2BGR)


async def synthesize_voice_segments(scenes: list[dict], audio_dir: Path, ffmpeg_exe: str) -> list[tuple[Path, float]]:
    audio_dir.mkdir(parents=True, exist_ok=True)
    results: list[tuple[Path, float]] = []

    for idx, sc in enumerate(scenes):
        mp3_path = audio_dir / f"seg_{idx}.mp3"
        wav_path = audio_dir / f"seg_{idx}.wav"
        comm = edge_tts.Communicate(sc["speech"], VOICE, rate="+4%")
        await comm.save(str(mp3_path))

        # Convert to uniform 24kHz mono WAV to measure exact duration and concat seamlessly
        subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-i",
                str(mp3_path),
                "-ar",
                "24000",
                "-ac",
                "1",
                str(wav_path),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        with wave.open(str(wav_path), "rb") as w:
            dur = w.getnframes() / float(w.getframerate())

        # Pad each segment with 0.55s trailing pause so pacing feels natural
        padded_wav = audio_dir / f"seg_{idx}_pad.wav"
        pad_dur = dur + 0.55
        subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-i",
                str(wav_path),
                "-af",
                "apad=pad_dur=0.55",
                "-t",
                f"{pad_dur:.3f}",
                str(padded_wav),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        results.append((padded_wav, pad_dur))
    return results


def build_final_video(scenes: list[dict], audio_segs: list[tuple[Path, float]], out_mp4: Path, work_dir: Path, ffmpeg_exe: str) -> None:
    silent_avi = work_dir / "silent.mp4"
    writer = cv2.VideoWriter(str(silent_avi), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (WIDTH, HEIGHT))
    if not writer.isOpened():
        raise RuntimeError("Failed to open OpenCV VideoWriter.")

    total = len(scenes)
    prev_end_frame = None
    fade_frames = int(0.35 * FPS)
    frames_written = 0

    for idx, (sc, (_, dur)) in enumerate(zip(scenes, audio_segs)):
        # Target cumulative end frame so video stays synced to cumulative audio duration
        target_end_frame = int(round((sum(d for _, d in audio_segs[: idx + 1])) * FPS))
        n_frames = max(FPS, target_end_frame - frames_written)

        if sc["type"] == "card":
            frame_list = [_make_card(sc["title"], sc["subtitle"], sc["bullets"])]
        else:
            prog = idx / max(1, total - 1)
            frame_list = [
                _compose_browser_frame(p, sc["title"], sc["caption"], prog)
                for p in sc["frames"]
            ]

        for f_i in range(n_frames):
            sub_idx = min(len(frame_list) - 1, int((f_i / max(1, n_frames)) * len(frame_list)))
            curr_frame = frame_list[sub_idx]
            if prev_end_frame is not None and f_i < fade_frames:
                alpha = (f_i + 1) / fade_frames
                out_f = cv2.addWeighted(prev_end_frame, 1.0 - alpha, curr_frame, alpha, 0.0)
            else:
                out_f = curr_frame
            writer.write(out_f)
            frames_written += 1

        prev_end_frame = frame_list[-1]

    writer.release()

    # Concatenate all padded WAV segments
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

    # Encode browser-universal H.264 + AAC MP4
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-i",
            str(silent_avi),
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
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    work_dir = Path(tempfile.mkdtemp(prefix="causaltwin_vid_"))
    try:
        web_scenes = await capture_live_website_scenes(work_dir / "frames")

        intro_scene = {
            "type": "card",
            "title": "CausalTwin: AI That Discovers Why a System Is Failing",
            "subtitle": "Live Website Walkthrough  ·  https://causaltwin-nine.vercel.app",
            "bullets": [
                "Presenter:  Parvinder Kaur   |   Project ID:  SNH-AI-01   |   Reg ID:  SNH-D7BSNN78",
                "Track 01 — AI:  Causal Discovery + Pearl do()-Calculus + Minimum-Intervention Optimizer",
                "GitHub:  https://github.com/Parvinder10/CausalTwin",
            ],
            "speech": (
                "Hi, I am Parvinder Kaur, presenting CausalTwin for the SpectoV National Hackathon AI Track. "
                "Today I will walk you through our live website at causaltwin-nine dot vercel dot app, "
                "which discovers why a complex system is failing, rather than just predicting that it might fail."
            ),
        }
        outro_scene = {
            "type": "card",
            "title": "CausalTwin — From Correlation to Preventive Action",
            "subtitle": "Live Demo: https://causaltwin-nine.vercel.app  |  GitHub: Parvinder10/CausalTwin",
            "bullets": [
                "85%–93% Relative Failure Risk Reduction  ·  0.0% Gain on Correlated Symptoms",
                "Counterfactual Timeline Diff  ·  Interactive Pareto Frontier  ·  3-Test Refutation Audit",
                "Thank you! Project ID: SNH-AI-01  ·  Registration ID: SNH-D7BSNN78",
            ],
            "speech": (
                "That was CausalTwin—moving AI from correlation to verified preventive action. "
                "You can try the live site at causaltwin-nine dot vercel dot app or explore our code on GitHub "
                "under Parvinder10. Thank you for watching."
            ),
        }

        all_scenes = [intro_scene, *web_scenes, outro_scene]
        print(f"Synthesizing natural female voiceover ({VOICE}) across {len(all_scenes)} scenes...")
        audio_segs = await synthesize_voice_segments(all_scenes, work_dir / "audio", ffmpeg_exe)
        total_sec = sum(d for _, d in audio_segs)
        print(f"Total narrated duration: {total_sec:.1f}s")

        out_mp4 = Path("docs/CausalTwin_Live_Demo_Narrated.mp4")
        build_final_video(all_scenes, audio_segs, out_mp4, work_dir, ffmpeg_exe)
        print(f"Successfully rendered narrated live demo video: {out_mp4} ({out_mp4.stat().st_size} bytes)")
        legacy_mp4 = Path("docs/CausalTwin_SNH26_Demo.mp4")
        try:
            shutil.copy2(out_mp4, legacy_mp4)
            print(f"Also updated {legacy_mp4}")
        except PermissionError:
            print(f"Note: {legacy_mp4} is currently open in another app; use {out_mp4}")
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
