#!/usr/bin/env bash
# THEMASK demo recording: captures REAL output of themask.py against
# local-only (127.0.0.1) throwaway targets with fully fictitious files,
# set up and torn down by this script - never a real external host:
#   - a throwaway fake website (the site being masked), plain HTTP;
#   - a throwaway FTP "hosting" (pyftpdlib, venv ~/.venvs/themask-demo)
#     with a fake old homepage in /www.
# No sudo needed: everything runs as the normal user.
#
# Run:  bash ~/themask/themask-demo.sh
# Writes docs/demo_preview.ansi and docs/demo_ftp.ansi, ready for:
#   python3 docs/make_demo.py
set -euo pipefail

REPO=/home/london/themask
DOCS="$REPO/docs"
VENV=/home/london/.venvs/themask-demo/bin/python
DEMO=/tmp/themask-demo
SITE_PORT=8899
FTP_PORT=2221
SITE_LOG=/tmp/themask-demo-site.log
FTP_LOG=/tmp/themask-demo-ftp.log

port_open() {
    # TCP probe, immune to any ss output format: is something serving?
    timeout 1 bash -c "echo > /dev/tcp/127.0.0.1/$1" 2>/dev/null
}

wait_port() {
    # never record against a half-started server
    for _ in $(seq 1 60); do
        port_open "$1" && return 0
        sleep 0.5
    done
    return 1
}

cleanup() {
    pkill -f "http[.]server.*themask-demo" 2>/dev/null || true
    pkill -f "pyftpdli[b].*themask-demo" 2>/dev/null || true
    rm -rf "$DEMO"
    rm -f "$SITE_LOG" "$FTP_LOG"
    rm -rf "$REPO/site_preview"   # work artifact of the recorded runs
}
trap cleanup EXIT

[ -x "$VENV" ] || { echo "Missing $VENV (python3 -m venv + pip install pyftpdlib)." ; exit 1; }

# leftovers from a previous run would hold the ports (and serve a
# deleted directory); kill them before starting fresh
pkill -f "http[.]server.*themask-demo" 2>/dev/null || true
pkill -f "pyftpdli[b].*themask-demo" 2>/dev/null || true
sleep 0.5
for p in "$SITE_PORT" "$FTP_PORT"; do
    port_open "$p" && { echo "ERROR: port $p is held by something else." >&2; exit 1; }
done

# --- throwaway targets, fully fictitious content ---
rm -rf "$DEMO"
mkdir -p "$DEMO/site" "$DEMO/ftp-root/www"

cat > "$DEMO/site/index.html" <<'EOF'
<!DOCTYPE html><html><head><title>Fictional Demo Site</title></head>
<body><h1>Fictional Demo Site</h1><p>Throwaway homepage, fictitious content.</p></body></html>
EOF

cat > "$DEMO/ftp-root/www/index.html" <<'EOF'
<!DOCTYPE html><html><head><title>Old hosting homepage</title></head>
<body><h1>Old homepage on the throwaway demo hosting</h1></body></html>
EOF

# fictitious replacement image, generated locally
rm -f "$DEMO/mask.png"   # stale file would refuse the redirect (protected_regular on /tmp)
python3 - <<'EOF'
from PIL import Image, ImageDraw
im = Image.new("RGB", (480, 320), (20, 18, 28))
d = ImageDraw.Draw(im)
for y in range(0, 320, 12):
    d.line([(0, y), (480, y)], fill=(34, 30, 46))
for x in range(0, 480, 12):
    d.line([(x, 0), (x, 320)], fill=(34, 30, 46))
d.ellipse([160, 60, 320, 260], fill=(175, 95, 255))
d.ellipse([190, 90, 290, 190], fill=(0, 255, 0))
d.rectangle([220, 150, 260, 170], fill=(20, 18, 28))
im.save("/tmp/themask-demo/mask.png")
EOF

rm -f "$SITE_LOG" "$FTP_LOG"
setsid python3 -m http.server "$SITE_PORT" --bind 127.0.0.1 \
    --directory "$DEMO/site" > "$SITE_LOG" 2>&1 < /dev/null &
setsid "$VENV" -m pyftpdlib -i 127.0.0.1 -p "$FTP_PORT" \
    -u demo -P demo -d "$DEMO/ftp-root" -w > "$FTP_LOG" 2>&1 < /dev/null &
for entry in "$SITE_PORT:$SITE_LOG" "$FTP_PORT:$FTP_LOG"; do
    p="${entry%%:*}"; log="${entry#*:}"
    wait_port "$p" || { echo "ERROR: throwaway server on port $p never started:" >&2; cat "$log" >&2; exit 1; }
done
echo "--- throwaway targets ready (fake site :$SITE_PORT, FTP hosting :$FTP_PORT)"

echo "--- recording real runs ..."

# 1) interactive run + local preview (real run of themask.py, Ctrl+C to stop)
python3 "$DOCS/demo_recorder.py" preview "$REPO" > "$DOCS/demo_preview.ansi"
for expected in "page generated" "Preview available at http://localhost:8000" "Server stopped"; do
    grep -aq "$expected" "$DOCS/demo_preview.ansi" || {
        echo "ERROR: the preview recording is missing '$expected' - refusing to use it:" >&2
        cat "$DOCS/demo_preview.ansi" >&2
        exit 1
    }
done
echo "--- demo_preview.ansi recorded (page generated, preview served, stopped)"

# 2) FTP upload with automatic backup (real run of themask.py)
python3 "$DOCS/demo_recorder.py" ftp "$REPO" > "$DOCS/demo_ftp.ansi"
for expected in "Old page backed up on the server" "Uploaded: index.html" \
               "Uploaded: mask.png" "Website updated via FTP in /www"; do
    grep -aq "$expected" "$DOCS/demo_ftp.ansi" || {
        echo "ERROR: the ftp recording is missing '$expected' - refusing to use it:" >&2
        cat "$DOCS/demo_ftp.ansi" >&2
        cat "$FTP_LOG" >&2
        exit 1
    }
done
# the upload must have really happened on the throwaway hosting
[ -f "$DEMO/ftp-root/www/index_backup.html" ] || { echo "ERROR: no index_backup.html on the throwaway hosting." >&2; exit 1; }
grep -aq "mask.png" "$DEMO/ftp-root/www/index.html" || { echo "ERROR: the hosting homepage was not replaced." >&2; exit 1; }
echo "--- demo_ftp.ansi recorded (old page backed up, files uploaded)"

echo "OK. Generate the gif with: python3 $DOCS/make_demo.py"
