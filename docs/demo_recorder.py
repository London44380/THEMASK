#!/usr/bin/env python3
"""Records real THEMASK output to a raw .ansi file, for make_demo.py.

Runs the tool inside a pty (so colors are on), with terminal echo
turned OFF: the keystrokes fed by this recorder appear in the .ansi
only as the tool's own output, never echoed - make_demo.py replays them
as typed animation frames. The getpass password prompt stays hidden,
exactly as in a real terminal.

Usage: python3 demo_recorder.py <preview|ftp> <themask_dir>
Writes the raw capture to stdout; exit 0 only if every expected
keystroke was actually accepted.
"""
import fcntl
import os
import pty
import select
import struct
import sys
import termios
import time


def feed_sequence(mode):
    """Marker on screen -> key to send when it appears."""
    if mode == "preview":
        # interactive prompts for the site and the image, then Ctrl+C
        # to stop the local preview server
        return [
            ("Website URL or IP:", "127.0.0.1:8899\n"),
            ("Path to the image:", "/tmp/themask-demo/mask.png\n"),
            ("press Ctrl+C to stop", "\x03"),
        ]
    if mode == "ftp":
        # upload confirmation, then the (hidden) FTP password
        return [
            ("[y/N]", "y\n"),
            ("Password:", "demo\n"),
        ]
    print(f"unknown mode: {mode}", file=sys.stderr)
    sys.exit(2)


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    mode, tool_dir = sys.argv[1:3]

    if mode == "preview":
        cmd = ["python3", "themask.py"]
    else:
        cmd = ["python3", "themask.py",
               "127.0.0.1:8899", "/tmp/themask-demo/mask.png",
               "--ftp", "127.0.0.1", "demo",
               "--ftp-port", "2221", "--remote", "/www"]
    seq = feed_sequence(mode)

    pid, fd = pty.fork()
    if pid == 0:
        os.chdir(tool_dir)
        os.environ.pop("NO_COLOR", None)
        os.execvp(cmd[0], cmd)
        os._exit(127)

    # 125x24, like the terminal drawn by make_demo.py; echo OFF so the
    # fed keys never appear in the capture (getpass hides its own input)
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 125, 0, 0))
    attrs = termios.tcgetattr(fd)
    attrs[3] &= ~termios.ECHO  # lflags
    termios.tcsetattr(fd, termios.TCSANOW, attrs)

    out = bytearray()
    buf = b""
    step = 0
    # the longest step is the local preview server, stopped manually by
    # the fed Ctrl+C; everything else ends on its own
    deadline = time.monotonic() + 120
    while True:
        if time.monotonic() > deadline:
            os.kill(pid, 9)
            print("recorder: timeout", file=sys.stderr)
            sys.exit(1)
        r, _, _ = select.select([fd], [], [], 1.0)
        if not r:
            if os.waitpid(pid, os.WNOHANG)[0] != 0:
                break
            continue
        try:
            chunk = os.read(fd, 4096)
        except OSError:
            break
        if not chunk:
            break
        out += chunk
        buf += chunk
        # keep a sliding tail big enough to hold a marker
        buf = buf[-200:]
        if step < len(seq):
            marker, key = seq[step]
            if marker in buf.decode(errors="replace"):
                time.sleep(0.3)  # let the tool's prompt settle
                os.write(fd, key.encode())
                step += 1
                buf = b""
        else:
            # all keys sent: wait for the child to end on its own
            if os.waitpid(pid, os.WNOHANG)[0] != 0:
                # drain what's left
                while True:
                    r, _, _ = select.select([fd], [], [], 0.5)
                    if not r:
                        break
                    try:
                        chunk = os.read(fd, 4096)
                    except OSError:
                        break
                    if not chunk:
                        break
                    out += chunk
                break

    os.close(fd)
    try:
        os.waitpid(pid, 0)
    except ChildProcessError:
        pass  # already reaped by the WNOHANG probe above
    if step != len(seq):
        print(f"recorder: only {step}/{len(seq)} keystrokes accepted", file=sys.stderr)
        sys.exit(1)
    # the pty adds \r before each \n (ONLCR): make_demo.py's parser would
    # render the \r as an end-of-line character, so normalize to \n
    sys.stdout.buffer.write(bytes(out).replace(b"\r\n", b"\n"))


if __name__ == "__main__":
    main()
