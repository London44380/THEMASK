#!/usr/bin/env python3
"""Generate docs/demo.gif: a fake terminal drawn with Pillow from REAL
THEMASK output recorded in docs/demo_preview.ansi and docs/demo_ftp.ansi
(no screen capture, no metadata in the GIF). Targets are local-only
(127.0.0.1) throwaway servers (a fake website to mask, and a fake FTP
hosting with an old homepage in /www) with fully fictitious files, set
up and torn down by ../themask-demo.sh - never a real external host.

Re-record the outputs: run `bash themask-demo.sh` (see that script for
the exact setup/teardown it performs), which writes the .ansi files
into this docs/ folder.

Usage: python3 docs/make_demo.py   (needs Pillow)
"""
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
FONT = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 13)
CW, CH = 8, 17
COLS, ROWS = 125, 24
W, H = COLS * CW + 20, ROWS * CH + 44
BG, FG, BAR = (14, 20, 16), (205, 212, 205), (32, 40, 34)
LIGHT = (170, 230, 150)
ANSI = re.compile(r"\x1b\[([0-9;]*)m")


def xterm256(n):
    if n < 16:
        base = [(0, 0, 0), (205, 49, 49), (13, 188, 121), (229, 229, 16), (36, 114, 200),
                (188, 63, 188), (17, 168, 205), (229, 229, 229)]
        return base[n % 8]
    if n >= 232:
        v = 8 + (n - 232) * 10
        return (v, v, v)
    n -= 16
    lv = [0, 95, 135, 175, 215, 255]
    return (lv[n // 36], lv[(n // 6) % 6], lv[n % 6])


def parse(text):
    lines, cur, col, pos = [], [], FG, 0

    def put(chunk):
        nonlocal cur
        for ch in chunk:
            if ch == "\n":
                lines.append(cur)
                cur = []
            else:
                cur.append((ch, col))

    for m in ANSI.finditer(text):
        put(text[pos:m.start()])
        pos = m.end()
        p = m.group(1)
        if p in ("0", ""):
            col = FG
        elif p.startswith("38;5;"):
            col = xterm256(int(p.split(";")[2]))
    put(text[pos:])
    if cur:
        lines.append(cur)
    wrapped = []
    for ln in lines:
        if not ln:
            wrapped.append(ln)
            continue
        for i in range(0, len(ln), COLS):
            wrapped.append(ln[i:i + COLS])
    return wrapped


def render(lines, cursor=True):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 24], fill=BAR)
    for i, c in enumerate([(200, 70, 60), (210, 180, 60), (107, 142, 35)]):
        d.ellipse([10 + i * 18, 7, 20 + i * 18, 17], fill=c)
    d.text((W // 2 - 60, 5), "themask - demo", font=FONT, fill=(190, 205, 180))
    lines = lines[-ROWS:]
    for y, line in enumerate(lines):
        for x, (ch, col) in enumerate(line[:COLS]):
            d.text((10 + x * CW, 32 + y * CH), ch, font=FONT, fill=col)
    if cursor and lines:
        x0 = 10 + min(len(lines[-1]), COLS) * CW
        y0 = 32 + (len(lines) - 1) * CH
        d.rectangle([x0, y0, x0 + CW - 2, y0 + CH - 3], fill=(140, 200, 120))
    return im


frames, durs = [], []


def add(lines, ms, cursor=True):
    frames.append(render(lines, cursor))
    durs.append(ms)


def typed(lines, text, ms=140):
    for i in range(1, len(text) + 1):
        add(lines[:-1] + [lines[-1] + [(c, LIGHT) for c in text[:i]]], ms)
    lines[-1] = lines[-1] + [(c, LIGHT) for c in text]


def split_prompts(raw, prompts):
    """Split a capture at plain-text prompt markers: returns the text
    before the first prompt, then (prompt, following_text) pairs. The
    typed keystrokes never appear in the capture (echo was off); the
    caller replays them."""
    cuts, pos = [], 0
    for m in prompts:
        i = raw.index(m, pos)
        cuts.append((i, i + len(m)))
        pos = i + len(m)
    head = raw[:cuts[0][0]]
    pairs = []
    for k, (a, b) in enumerate(cuts):
        end = cuts[k + 1][0] if k + 1 < len(cuts) else len(raw)
        pairs.append((raw[a:b], raw[b:end]))
    return head, pairs


def play_lines(lines, ms=150, cursor=False):
    for ln in lines:
        screen.append(ln)
        add(screen, ms, cursor)


# ------------------------------------------------------------------
# 1) interactive run + local preview (real output, keystrokes replayed)
raw = (HERE / "demo_preview.ansi").read_text()
head, pairs = split_prompts(raw, ["Website URL or IP: ", "Path to the image: "])

screen = [[(c, (160, 185, 150)) for c in "$ python3 themask.py"], []]
add(screen, 900)
play_lines(parse(head), 160)

keys = ["127.0.0.1:8899", "/tmp/themask-demo/mask.png"]
for k, (prompt, seg) in enumerate(pairs):
    screen.append(parse(prompt)[0])  # the prompt itself, as its own line
    add(screen, 300)
    if k < len(keys):
        typed(screen, keys[k])
    add(screen, 350, False)
    if k == 1:
        # the preview server runs here; a real terminal echoes Ctrl+C as
        # ^C, then the tool prints its stop message - replay exactly that
        stop = seg[seg.index("[✓] Server stopped."):]
        before = seg[:seg.index("\n\n[✓] Server stopped.") + 1]
        play_lines(parse(before), 160)
        screen.append([])
        add(screen, 600)              # server running, cursor waiting
        typed(screen, "^C")
        add(screen, 500, False)
        play_lines(parse(stop), 160)
    else:
        play_lines([l for l in parse(seg) if l], 150)

screen.append([])
screen.append([(c, (130, 150, 125))
               for c in "# local-only throwaway site (127.0.0.1:8899), fictitious image"])
add(screen, 2600)

# ------------------------------------------------------------------
# 2) FTP upload with automatic backup (real output, keystrokes replayed)
raw = (HERE / "demo_ftp.ansi").read_text()
head, pairs = split_prompts(
    raw,
    ["Upload and replace the homepage in '/www'? [y/N] ", "Password: "])

screen.append([(c, (160, 185, 150)) for c in
               "$ python3 themask.py 127.0.0.1:8899 /tmp/themask-demo/mask.png "
               "--ftp 127.0.0.1 demo --ftp-port 2221 --remote /www"])
screen.append([])
add(screen, 900)
play_lines(parse(head), 150)

# upload confirmation: "y" typed; password prompt: hidden (nothing echoed)
screen.append(parse(pairs[0][0])[0])
add(screen, 300)
typed(screen, "y")
add(screen, 350, False)
screen.append(parse(pairs[1][0])[0])  # "Password: "
add(screen, 800)                     # hidden input: cursor, nothing typed
play_lines([l for l in parse(pairs[1][1]) if l], 150)

screen.append([])
screen.append([(c, (130, 150, 125))
               for c in "# throwaway FTP hosting on 127.0.0.1, torn down right after recording"])
add(screen, 3200, False)

frames[0].save(HERE / "demo.gif", save_all=True, append_images=frames[1:],
               duration=durs, loop=0, optimize=True)
print(f"{len(frames)} frames -> docs/demo.gif")
