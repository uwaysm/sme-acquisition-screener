"""Record the offline sample. From the repository root run python scripts/record_demo.py."""

import argparse
from array import array
from contextlib import contextmanager
from html import escape
import json
from math import cos, sin, tau
from pathlib import Path
import shutil
import socket
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.error import URLError
from urllib.request import urlopen
import wave

from openpyxl import load_workbook
from PIL import ImageFont
from playwright.sync_api import Locator, Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "exports/demo_work"
MEDIA = ROOT / "docs/media"
STAGING = ROOT.parent / "_staging"
SIZE = {"width": 1600, "height": 1000}
FPS = 30


def ffmpeg(*args, report=False):
    return subprocess.run(
        ["ffmpeg", "-nostdin", "-y", "-hide_banner", "-loglevel",
         "info" if report else "error", *map(str, args)],
        cwd=WORK, check=True, text=True, stderr=subprocess.PIPE if report else None,
    ).stderr


def duration(path):
    return float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "csv=p=0", path,
    ]))


def narrate(voice):
    scenes = json.loads((ROOT / "scripts/demo_narration.json").read_text())
    model = Path(voice)
    if not model.is_file():
        model = STAGING / "voices" / model.with_suffix(".onnx")
    piper = STAGING / "tts/bin/piper"
    # Piper writes one timestamped file per line. Load the model only once.
    with TemporaryDirectory(dir=WORK) as tmp:
        subprocess.run([
            piper if piper.exists() else "piper", "-m", model.resolve(),
            "-d", tmp, "--sentence-silence", "0.13",
        ], input="\n".join(s["narration"] for s in scenes), text=True, check=True)
        clips = sorted(Path(tmp).glob("*.wav"), key=lambda p: int(p.stem))
        seconds = sum(map(duration, clips))
        # Allow for different speaking rates while keeping the pauses natural.
        padding = .8 * len(scenes)
        tempo = 1 if 62 <= seconds + padding <= 88 else seconds / (76 - padding)
        with wave.open(str(WORK / "voice.wav"), "wb") as track:
            track.setparams((1, 2, 48000, 0, "NONE", ""))
            frame = 0
            for scene, clip in zip(scenes, clips, strict=True):
                if len(scene["caption"]) > 70:
                    raise ValueError(f"Caption too long in {scene['id']}")
                path = WORK / f"{scene['id']}.wav"
                ffmpeg("-i", clip, "-af", f"atempo={tempo}" if tempo != 1 else "anull",
                       "-ar", 48000, "-ac", 1, path)
                with wave.open(str(path)) as wav:
                    n = wav.getnframes()
                    frames = round((n / 48000 + .8) * FPS)
                    scene.update(start=frame / FPS, end=(frame + frames) / FPS,
                                 narration_seconds=n / 48000)
                    frame += frames
                    lead = 14400  # 300 ms
                    track.writeframes(bytes(lead * 2))
                    track.writeframes(wav.readframes(n))
                    track.writeframes(bytes((frames * (48000 // FPS) - lead - n) * 2))
    (WORK / "timeline.json").write_text(json.dumps(scenes, indent=2) + "\n")
    return scenes


def music():
    """One seamless loop. Overlap the last two seconds of each chord with the next."""
    rate = 24000
    chords = [(48, 55, 59, 64), (45, 52, 55, 60), (41, 48, 57, 64), (43, 50, 55, 59)]
    samples = array("h", [0]) * (20 * rate)
    for index, chord in enumerate(chords):
        notes = [tau * 440 * 2 ** ((key - 69) / 12) for key in chord]
        for i in range(7 * rate):
            t = i / rate
            ramp = min(t, 2, 7 - t) / 2
            envelope = (1 - cos(tau / 2 * ramp)) / 2
            sound = sum(sin(f * t) + .09 * sin(2 * f * t) for f in notes)
            samples[(index * 5 * rate + i) % len(samples)] += round(850 * envelope * sound)
    with wave.open(str(WORK / "pad.wav"), "wb") as pad:
        pad.setparams((1, 2, rate, 0, "NONE", ""))
        pad.writeframes(samples.tobytes())


LOUDNESS = "loudnorm=I=-16:TP=-2:LRA=9"


def measure(path):
    log = ffmpeg("-i", path, "-vn", "-af", LOUDNESS + ":print_format=json",
                 "-f", "null", "-", report=True)
    return json.loads(log[log.rindex("{"):log.rindex("}") + 1])


def mix_audio(total):
    music()
    graph = (
        "[0:a]highpass=f=75,pan=stereo|c0=c0|c1=c0,asplit[voice][key];"
        f"[1:a]atrim=duration={total},lowpass=f=600,pan=stereo|c0=c0|c1=c0,"
        f"adelay=0|17,afade=in:d=2,afade=out:st={total-3}:d=3[pad];"
        "[pad][key]sidechaincompress=threshold=0.045:ratio=3:attack=40:release=650[bed];"
        "[voice][bed]amix=inputs=2:duration=first:normalize=0"
    )
    ffmpeg("-i", "voice.wav", "-stream_loop", -1, "-i", "pad.wav",
           "-filter_complex", graph, "-ar", 48000, "-c:a", "pcm_f32le", "mix.wav")
    levels = measure("mix.wav")
    params = ":".join(f"measured_{key}={levels['input_' + key.lower()]}"
                      for key in ("I", "TP", "LRA", "thresh"))
    ffmpeg("-i", "mix.wav", "-af",
           f"{LOUDNESS}:{params}:offset={levels['target_offset']}:linear=true",
           "-ar", 48000, "-ac", 2, "-c:a", "aac", "-b:a", "160k", "audio.m4a")
    return measure("audio.m4a")


@contextmanager
def serve():
    try:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
    except PermissionError:
        raise SystemExit("Recording needs a local TCP port. This environment blocks loopback sockets.") from None
    url = f"http://127.0.0.1:{port}"
    with (WORK / "streamlit.log").open("w") as log:
        process = subprocess.Popen([
            ROOT / ".venv/bin/streamlit", "run", "app/streamlit_app.py",
            "--server.port", str(port), "--server.address", "127.0.0.1",
            "--server.headless", "true", "--server.fileWatcherType", "none",
        ], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        try:
            for _ in range(120):
                if process.poll() is not None:
                    break
                try:
                    with urlopen(url + "/_stcore/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except (URLError, TimeoutError):
                    pass
                time.sleep(.25)
            else:
                raise RuntimeError(f"Streamlit startup timed out. See {log.name}")
            if process.poll() is not None:
                raise RuntimeError(f"Streamlit failed to start. See {log.name}")
            yield url
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def workbook_card(path):
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        rows = book["Shortlist"].iter_rows(max_row=6, values_only=True)
        headers = next(rows)
        table = ["<strong>shortlist.xlsx</strong><table><tr><th>Rank</th><th>Business</th>"
                 "<th>Industry</th><th>Revenue</th><th>Score</th><th>Tier</th></tr>"]
        for values in rows:
            row = dict(zip(headers, values))
            fields = [row["rank"], row["business_name"], row["industry"],
                      f"A${row['revenue_aud']/1e6:.2f}m", f"{row['score']:.2f}", row["tier"]]
            table.append("<tr>" + "".join(f"<td>{escape(str(f))}</td>" for f in fields) + "</tr>")
        table.append("</table><small>" + "　 ·　 ".join(map(escape, book.sheetnames)) + "</small>")
        return "".join(table)
    finally:
        book.close()


def scroll(container: Locator, top: float, ms=1000):
    container.evaluate("""(el, [top, ms]) => new Promise(resolve => {
        const from = el.scrollTop, start = performance.now();
        const to = Math.min(top, el.scrollHeight - el.clientHeight);
        function tick(now) {
            const t = Math.min(1, Math.max(0, (now-start)/ms));
            el.scrollTop = from + (to-from) * (1-Math.cos(Math.PI*t))/2;
            if (t < 1) requestAnimationFrame(tick);
            else resolve();
        }
        requestAnimationFrame(tick);
    })""", [top, ms])


class Walkthrough:
    def __init__(self, page: Page):
        self.page = page
        self.main = page.get_by_test_id("stMain")
        self.sidebar = page.get_by_test_id("stSidebarContent")
        self.detail = self.main.locator(".st-key-detail")
        self.pointer = (330, 185)
        self.settle()
        page.evaluate("""() => {
            const pointer = document.querySelector('#demo-pointer');
            document.addEventListener('mousemove', e => {
                pointer.style.transform = 'translate('+e.clientX+'px,'+e.clientY+'px)';
            }, true);
            document.addEventListener('mousedown', e => {
                const dot = document.createElement('div');
                dot.style.cssText = 'position:fixed;width:32px;height:32px;background:#00786e55;'
                    + 'border:2px solid #00786e;border-radius:50%;pointer-events:none;z-index:2147483644';
                dot.style.left = e.clientX-16+'px';
                dot.style.top = e.clientY-16+'px';
                document.body.append(dot);
                dot.animate([{transform:'scale(.5)'},{transform:'scale(1.5)',opacity:0}],
                            430).finished.then(() => dot.remove());
            }, true);
        }""")
        page.mouse.move(*self.pointer)
        page.wait_for_timeout(500)

    def settle(self):
        page = self.page
        page.wait_for_load_state("networkidle")
        # Streamlit reruns travel over an existing WebSocket, even on an idle network.
        page.wait_for_timeout(450)
        page.locator('[data-testid="stSpinner"]:visible, [data-stale="true"]:visible').first.wait_for(
            state="hidden")
        page.get_by_test_id("stDataFrame").wait_for()
        charts = page.get_by_test_id("stPlotlyChart")
        expect(charts).to_have_count(4, timeout=30000)
        for i in (0, 2, 3):
            charts.nth(i).locator(".barlayer path:visible").first.wait_for()
        charts.nth(1).locator(".scattergeo path.point").first.wait_for()
        page.evaluate("document.fonts.ready")

    def move(self, x, y, ms=650):
        x0, y0 = self.pointer
        start = time.monotonic()
        while True:
            t = min(1, (time.monotonic() - start) * 1000 / ms)
            k = (1 - cos(t * tau / 2)) / 2
            self.page.mouse.move(x0 + (x-x0)*k, y0 + (y-y0)*k)
            if t == 1:
                break
            self.page.wait_for_timeout(24)
        self.pointer = (x, y)

    def point(self, target, ms=600, fraction=.5, dy=0):
        target.wait_for(state="visible")
        box = target.bounding_box()
        self.move(box["x"] + box["width"] * fraction, box["y"] + box["height"]/2 + dy, ms)

    def click(self, target, ms=600):
        self.point(target, ms)
        self.page.wait_for_timeout(160)
        target.click(delay=100)

    def card(self, name, html=""):
        self.page.evaluate("""([name, html]) => {
            const card = document.querySelector('#demo-card');
            card.querySelector('section').innerHTML = html;
            card.className = name;
            card.style.opacity = '1';
        }""", [name, html])

    def title(self):
        self.page.locator("#demo-sync").evaluate("el => el.remove()")

    def open_thesis(self):
        self.page.locator("#demo-card").evaluate("el => el.style.opacity = '0'")
        self.page.wait_for_timeout(750)
        self.click(self.sidebar.get_by_text("Thesis", exact=True))
        self.page.wait_for_timeout(1100)
        self.move(263, 480, 850)

    def increase_succession(self):
        self.click(self.sidebar.get_by_text("Thesis", exact=True), 350)
        self.click(self.sidebar.get_by_text("Edit weights", exact=True), 350)
        slider = self.sidebar.get_by_test_id("stSlider").filter(has_text="Succession")
        slider.wait_for()
        self.page.wait_for_timeout(300)
        scroll(self.sidebar, slider.bounding_box()["y"] - 555, 850)
        thumb = slider.get_by_test_id("stSliderThumbValue")
        tier_a = self.main.get_by_test_id("stMetric").filter(has_text="Tier A")
        expect(tier_a.get_by_test_id("stMetricValue")).to_have_text("12")
        before = thumb.inner_text()
        # The displayed value sits inside the visible thumb, above its centre.
        self.point(thumb.locator(".."))
        self.page.mouse.down()
        self.move(self.pointer[0] + 19, self.pointer[1], 720)
        self.page.mouse.up()
        expect(thumb).not_to_have_text(before)
        expect(tier_a.get_by_test_id("stMetricValue")).to_have_text("9", timeout=15000)
        self.settle()
        # Hold the updated shortlist while the voice explains the change.
        self.page.wait_for_timeout(600)
        self.point(tier_a, 950, .35)
        self.move(653, 550, 850)
        self.page.wait_for_timeout(900)
        scroll(self.sidebar, 0, 650)
        self.click(self.sidebar.get_by_text("Edit weights", exact=True), 400)

    def run_screen(self):
        self.click(self.main.get_by_role("button", name="Run screen", exact=True), 950)
        self.settle()
        self.move(1035, 342, 850)
        self.page.wait_for_timeout(1100)
        grid = self.main.get_by_test_id("stDataFrame").locator(".dvn-scroller")
        self.move(747, 582)
        scroll(grid, 175, 1750)
        self.page.wait_for_timeout(450)
        scroll(grid, 0, 1250)
        self.move(617, 516)

    def select_target(self):
        page = self.page
        scroll(self.main, self.detail.bounding_box()["y"] - 270, 1350)
        self.click(self.detail.get_by_role("combobox"))
        option = page.get_by_role("option").filter(has_text="Quoorra Pest Control")
        self.click(option)
        # Verify the rendered scorecard after the rerun. The selectbox's text
        # node is just the hidden label, even when its input has a value.
        expect(self.detail).to_contain_text(
            "Termite inspections in Malaga. Planning retirement.", timeout=15000
        )
        self.settle()
        self.point(self.detail.get_by_text("Score breakdown", exact=True), dy=20)

    def show_reasons(self):
        reasons = self.detail.locator(".fit-reasons li")
        self.point(reasons.filter(has_text="Recurring revenue"), 800, .01)
        self.page.wait_for_timeout(1600)
        self.point(reasons.filter(has_text="Succession"), 450, .01)

    def show_charts(self):
        scroll(self.main, self.main.evaluate("el => el.scrollHeight"), 1150)
        for heading in ("Australia", "Industry mix", "Score distribution"):
            self.point(self.main.get_by_role("heading", name=heading), 850, .8, 34)
            self.page.wait_for_timeout(700)

    def download_excel(self):
        scroll(self.main, 0, 1450)
        button = self.main.get_by_role("button", name="Download Excel", exact=True)
        expect(button).to_be_in_viewport()
        self.point(button, 850)
        self.page.wait_for_timeout(450)
        with self.page.expect_download() as download:
            button.click(delay=160)
        path = WORK / "shortlist.xlsx"
        download.value.save_as(path)
        self.page.wait_for_timeout(650)
        self.card("workbook", workbook_card(path))
        self.page.wait_for_timeout(3200)

    def credits(self):
        self.card("credits")


def record(url, scenes):
    with sync_playwright() as api:
        browser = api.chromium.launch()
        context = browser.new_context(
            viewport=SIZE, device_scale_factor=1, accept_downloads=True,
            record_video_dir=WORK, record_video_size=SIZE, record_video_fps=FPS,
        )
        # Cover the dashboard as soon as the parser creates the body, before
        # Streamlit paints. Keep the card in place throughout the cold start.
        overlay = (ROOT / "scripts/demo_overlay.html").read_text()
        context.add_init_script(script="""
            if (window === window.top) {
                const observer = new MutationObserver(() => {
                    if (!document.body) return;
                    observer.disconnect();
                    document.body.insertAdjacentHTML('beforeend', %s);
                });
                observer.observe(document, {childList: true, subtree: true});
            }
        """ % json.dumps(overlay))
        page = context.new_page()
        video = page.video
        try:
            page.goto(url, wait_until="domcontentloaded")
            tour = Walkthrough(page)
            # Record actual boundaries too. A long rerun can borrow time within
            # its own shot without pushing all subsequent actions out of sync.
            start = time.monotonic()
            boundaries = [0.]
            for scene in scenes:
                print(f"Recording {scene['id']}", flush=True)
                getattr(tour, scene["action"])()
                budget = scene["end"] - scene["start"]
                remaining = start + boundaries[-1] + budget - time.monotonic()
                page.wait_for_timeout(max(250, remaining * 1000))
                boundaries.append(time.monotonic() - start)
            # Keep a still tail past Playwright's minimum final frame hold.
            page.wait_for_timeout(1250)
        finally:
            context.close()
            browser.close()
        path = video.path()
    path = path.replace(WORK / "capture.webm")
    return first_title_frame(path), boundaries


def first_title_frame(path):
    """Find the first clean frame after the grey corner marker disappears."""
    # Decode the actual recording at its native frame rate. Browser startup,
    # static-frame holds and encoder shutdown don't share the action clock.
    pixels = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(path), "-vf",
        "crop=32:32:8:8,scale=1:1,format=gray", "-fps_mode", "passthrough",
        "-f", "rawvideo", "-",
    ])
    marked = 0
    for frame, level in enumerate(pixels):
        if marked >= 3 and level > 200:
            return frame
        marked = marked + 1 if 70 <= level <= 90 else 0
    raise RuntimeError("Opening card timing marker missing from capture")


def ass_time(seconds):
    minutes, ticks = divmod(round(seconds * 100), 6000)
    return f"0:{minutes:02}:{ticks//100:02}.{ticks%100:02}"


def captions(scenes):
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1600
PlayResY: 1000
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Default,DejaVu Sans,42,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1
[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    # libass scales DejaVu Sans to its line height (42 units ≈ 36 px em).
    font = ImageFont.truetype("DejaVuSans.ttf", 36)
    with (WORK / "captions.ass").open("w", encoding="utf-8") as file:
        file.write(header)
        for scene in scenes:
            text = scene["caption"]
            if not text:
                continue
            start, end = ass_time(scene["start"] + .12), ass_time(scene["end"] - .1)
            event = f"{start},{end},Default,,0,0,0,,"
            # Two layers keep the capsule translucent and the lettering opaque.
            w = round(font.getlength(text)) + 84
            if w > SIZE["width"] - 40:
                raise ValueError(f"Caption exceeds frame width in {scene['id']}")
            shape = (f"m 34 0 l {w-34} 0 b {w+11} 0 {w+11} 68 {w-34} 68 "
                     "l 34 68 b -11 68 -11 0 34 0")
            file.write(rf"Dialogue: 0,{event}{{\an7\pos({800-w//2},891)\fad(160,160)"
                       rf"\1c&H462D10&\1a&H18&\p1}}{shape}" + "\n")
            file.write(rf"Dialogue: 1,{event}{{\pos(800,925)\fad(160,160)}}{text}" + "\n")


def render(scenes, first_frame, boundaries):
    captions(scenes)
    # Compress only overruns, linearly within each affected scene.
    pts = "PTS-STARTPTS"
    for scene, a, b in zip(scenes, boundaries[:-1], boundaries[1:], strict=True):
        extra = b - a - (scene["end"] - scene["start"])
        if abs(extra) > .001:
            pts += f"-({extra:.6f}/TB)*clip((T-STARTT-{a:.6f})/{b-a:.6f},0,1)"
    total = scenes[-1]["end"]
    filters = (f"trim=start_frame={first_frame},setpts='{pts}',fps={FPS},tpad=stop_mode=clone:stop_duration=1,"
               f"ass=captions.ass,fade=out:st={total-.45}:d=0.45")
    path = WORK / "demo.mp4"
    for crf in (23, 26, 29, 32):
        ffmpeg("-i", "capture.webm", "-i", "audio.m4a",
               "-vf", filters, "-t", total, "-c:v", "libx264", "-crf", crf,
               "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", path)
        if path.stat().st_size < 10_000_000:
            return path
    raise RuntimeError("MP4 exceeds 10 MB")


def preview(movie, scenes):
    # Take four seconds apiece, keeping transitions between captions out of the loop.
    timeline = {s["id"]: s for s in scenes}
    inputs = []
    for key in ("shortlist", "reasons", "charts"):
        scene = timeline[key]
        start = max(scene["start"], (scene["start"] + scene["end"] - 4) / 2)
        inputs.extend(["-ss", start, "-t", 4, "-i", movie])
    path = WORK / "demo-preview.gif"
    for width, colours in [(800, 256), (800, 128), (760, 96)]:
        graph = (
            "[0:v][1:v][2:v]concat=n=3:v=1:a=0,fps=10,"
            f"scale={width}:-1:flags=lanczos,split[p][v];"
            f"[p]palettegen=max_colors={colours}:stats_mode=diff[map];"
            "[v][map]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle"
        )
        ffmpeg(*inputs, "-filter_complex", graph, "-an", "-loop", 0, path)
        if path.stat().st_size < 8_000_000:
            return path
    raise RuntimeError("Preview exceeds 8 MB")


def check_stills(movie, scenes):
    """Sample the encoded movie, including frame zero and the downloaded workbook."""
    folder = WORK / "stills"
    folder.mkdir(exist_ok=True)
    times = {s["id"]: s for s in scenes}
    for i, key in enumerate(("intro", "weights", "detail", "charts", "export", "outro"), 1):
        scene = times[key]
        at = scene["end"] - 1.5
        if key == "intro":
            at = 0
        elif key == "weights":
            at = scene["start"] + .68 * (scene["end"] - scene["start"])
        ffmpeg("-ss", at, "-i", movie, "-frames:v", 1, folder / f"{i:02}-{key}.png")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--voice", default="en_GB-cori-high",
                        help="Piper model name in ../_staging/voices or a local .onnx path")
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    scenes = narrate(args.voice)
    total = scenes[-1]["end"]
    if not 60 <= total <= 90:
        raise RuntimeError(f"Narration outside the 60–90 second window ({total:.1f}s)")
    for scene in scenes:
        print(f"{scene['start']:5.2f} – {scene['end']:5.2f}s  {scene['id']}", flush=True)
    levels = mix_audio(total)
    print(f"AAC mix {levels['input_i']} LUFS, {levels['input_tp']} dBTP", flush=True)
    if abs(float(levels["input_i"]) + 16) > 1 or float(levels["input_tp"]) > -1.5:
        raise RuntimeError("Encoded audio outside the target loudness range")
    with serve() as url:
        first_frame, boundaries = record(url, scenes)
    movie = render(scenes, first_frame, boundaries)
    check_stills(movie, scenes)
    gif = preview(movie, scenes)
    MEDIA.mkdir(parents=True, exist_ok=True)
    for path in (movie, gif):
        shutil.copyfile(path, MEDIA / path.name)
        print(f"docs/media/{path.name}  {duration(path):.2f}s  {path.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
