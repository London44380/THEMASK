#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
THEMASK — Replaces a website's homepage with an image of your choice,
just by entering the website URL or IP. Preview locally, or upload to
your hosting via FTP or SSH. Missing arguments (image, FTP/SSH username,
password) are prompted interactively; if the remote folder is read-only,
a writable one is searched automatically.

Usage:
    python3 themask.py https://example.com my_image.jpg
    python3 themask.py 192.168.1.10 my_image.jpg
    python3 themask.py https://example.com image.jpg --cover --background "#000000"
    python3 themask.py https://example.com image.jpg --html my_page.html
    python3 themask.py https://example.com image.jpg --ftp ftp.example.com user
    python3 themask.py https://example.com image.jpg --ssh user@example.com
    python3 themask.py https://example.com image.jpg --ssh example.com --key ~/.ssh/id_rsa
    python3 themask.py https://example.com image.jpg --ftp host user --remote /public_html
    python3 themask.py https://example.com image.jpg --save
    python3 themask.py https://example.com image.jpg --ftp hote user --ftps
    python3 themask.py --restore --ftp hote user
"""

import argparse
import getpass
import html
import http.server
import os
import posixpath
import shutil
import socketserver
import ssl
import sys
import urllib.parse
import urllib.request

LETTERS = {
    "T": ["█████", "  █  ", "  █  ", "  █  ", "  █  "],
    "H": ["█   █", "█   █", "█████", "█   █", "█   █"],
    "E": ["█████", "█    ", "████ ", "█    ", "█████"],
    "M": ["█   █", "██ ██", "█ █ █", "█   █", "█   █"],
    "A": [" ███ ", "█   █", "█████", "█   █", "█   █"],
    "S": [" ████", "█    ", " ███ ", "    █", "█████"],
    "K": ["█  █ ", "█ █  ", "██   ", "█ █  ", "█  █ "],
}


def strip_quotes(s: str) -> str:
    """Removes accidental surrounding quotes (defensive, e.g. when a launcher
    passes them literally instead of the shell)."""
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        s = s[1:-1].strip()
    return s


def clean_input(prompt: str) -> str:
    """Asks the user, then strips accidental surrounding quotes
    (typed quotes are NOT removed by the shell at an interactive prompt)."""
    answer = input(prompt).strip()
    if len(answer) >= 2 and answer[0] == answer[-1] and answer[0] in ("'", '"'):
        answer = answer[1:-1].strip()
    return answer


def print_banner() -> None:
    """Prints THEMASK in ASCII art, letters alternating green / purple."""
    if os.name == "nt":
        os.system("")  # enables ANSI escape codes on Windows terminals
    # 256-color codes: rendered literally by terminals, whatever the theme
    # (palette-based codes like \033[92m can be remapped to blue by some themes)
    GREEN = "\033[38;5;46m"    # pure green  #00ff00
    PURPLE = "\033[38;5;135m"  # violet      #af5fff
    END = "\033[0m"
    lines = [""] * 5
    for i, letter in enumerate("THEMASK"):
        color = GREEN if i % 2 == 0 else PURPLE
        for j in range(5):
            lines[j] += color + LETTERS[letter][j] + END + " "
    print("\n".join(lines))
    print(PURPLE + "  Homepage replacement tool — v2.14" + END)
    print()


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<style>
  html, body {{
    margin: 0; padding: 0;
    height: 100%;
    background: {background};
    font-family: system-ui, sans-serif;
  }}
  .full {{
    display: flex;
    align-items: center;
    justify-content: center;
    height: 100vh;
    width: 100%;
    overflow: hidden;
  }}
  .full img {{
    max-width: 100%;
    max-height: 100%;
    object-fit: contain;
  }}
  .full.cover img {{
    width: 100%;
    height: 100%;
    object-fit: cover;
  }}
  .bar {{
    position: fixed; bottom: 0; left: 0; right: 0;
    text-align: center;
    padding: 6px;
    font-size: 12px;
    color: #666;
    background: rgba(255,255,255,.85);
  }}
  .bar a {{ color: #0645ad; }}
</style>
</head>
<body>
  <div class="full {mode}">
    <img src="{image}" alt="Homepage">
  </div>
  <div class="bar">Local preview — original website: <a href="{origin}" target="_blank">{origin}</a></div>
</body>
</html>
"""


def normalize_url(url: str) -> str:
    """Adds https:// if missing. Also brackets a bare IPv6 address."""
    if not url.startswith(("http://", "https://")):
        if url.count(":") > 1:  # bare IPv6 like ::1 or 2001:db8::1
            url = "https://[" + url + "]"
        else:
            url = "https://" + url
    return url


def download(url: str, dest_path: str) -> None:
    """Downloads a file (used when the image is a remote URL)."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp, open(dest_path, "wb") as f:
        shutil.copyfileobj(resp, f)


def resolve_url(url: str) -> str:
    """Checks that the website or IP responds. Falls back from https to http
    when needed (common for raw IP addresses and local servers).
    Returns the working URL (used for the 'original website' link)."""
    def probe(candidate, context=None):
        req = urllib.request.Request(candidate, headers={"User-Agent": "Mozilla/5.0"})
        return urllib.request.urlopen(req, timeout=10, context=context)

    candidates = [url]
    if url.startswith("https://"):
        candidates.append("http://" + url[len("https://"):])
    last_error = None
    for candidate in candidates:
        try:
            probe(candidate)
            if candidate != url:
                print(f"[i] This address only responds over {candidate.split(':')[0]}.")
            return candidate
        except Exception as e:
            reason = getattr(e, "reason", e)
            if "CERTIFICATE_VERIFY_FAILED" in str(reason):
                # The server responds, but its certificate cannot be verified
                # (self-signed cert or bare IP address): accept it for the check
                try:
                    unverified = ssl.create_default_context()
                    unverified.check_hostname = False
                    unverified.verify_mode = ssl.CERT_NONE
                    probe(candidate, context=unverified)
                    print("[i] The server uses a certificate that cannot be verified "
                          "(self-signed or IP address); continuing.")
                    return candidate
                except Exception as e2:
                    last_error = e2
                    continue
            last_error = e
    print(f"[!] Warning: the website did not respond ({last_error}).")
    print("    The local page will still be generated.")
    return url


def prepare_work_folder() -> str:
    """Creates and returns a clean local working folder (old files removed,
    so previous images are never re-uploaded to the hosting)."""
    folder = os.path.join(os.getcwd(), "site_preview")
    os.makedirs(folder, exist_ok=True)
    for name in os.listdir(folder):
        target = os.path.join(folder, name)
        if os.path.isfile(target) or os.path.islink(target):
            os.remove(target)
        elif os.path.isdir(target):
            shutil.rmtree(target)
    return folder


def prepare_image(image: str, folder: str) -> str:
    """Copies a local image or downloads a remote one; returns its filename."""
    if image.startswith(("http://", "https://")):
        name = posixpath.basename(urllib.parse.urlparse(image).path) or "remote_image"
        try:
            download(image, os.path.join(folder, name))
        except Exception as e:
            sys.exit(f"[X] Could not download the image ({e}).\n"
                     f"    Check the URL, or download it manually and pass the local file.")
        return name
    if not os.path.isfile(image):
        sys.exit(f"[X] Image not found: {image}")
    name = os.path.basename(image)
    shutil.copy2(image, os.path.join(folder, name))
    return name


def generate_page(folder: str, image_name: str, title: str, origin: str,
                  mode: str, background: str) -> str:
    """Writes the replacement index.html and returns its path."""
    html = HTML_TEMPLATE.format(
        image=image_name, title=title, origin=origin, mode=mode, background=background
    )
    path = os.path.join(folder, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    return path


def start_server(folder: str, port: int) -> None:
    """Serves the generated page on http://localhost:<port>."""
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=folder, **kwargs)

        def log_message(self, *args):
            pass

    class Server(socketserver.TCPServer):
        allow_reuse_address = True

    try:
        httpd = Server(("", port), Handler)
    except OSError as e:
        sys.exit(f"[X] Cannot use port {port} ({e}).\n"
                 f"    Is another preview still running? Try: --port 8080")
    with httpd:
        print(f"[✓] Preview available at http://localhost:{port}")
        print("    (press Ctrl+C to stop)")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n[✓] Server stopped.")


# ------------------------- FTP UPLOAD -------------------------

def find_writable_folder(ftp, base: str, user: str = None):
    """Automatically looks for a writable folder on the FTP server.
    Tests standard web-root locations (even when not listed), the visible
    subfolders, and up to three levels of depth. Writability is tested by
    uploading (and deleting) a tiny temporary file.
    Returns the folder path, or None if nothing is writable."""
    import io

    MAX_TESTED = 60  # folder budget, to stay fast on distant servers

    state = {"tested": 0}

    def join_path(parent, entry):
        entry = entry.strip()
        if not entry or entry in (".", ".."):
            return None
        if entry.endswith("/"):
            entry = entry[:-1]
        if entry.startswith("/"):
            return entry
        return parent.rstrip("/") + "/" + entry

    def list_dir(dirpath):
        try:
            return ftp.nlst(dirpath)
        except Exception:
            return []

    def is_dir(dirpath):
        try:
            ftp.cwd(dirpath)
            return True
        except Exception:
            return False

    def writable_here():
        try:
            ftp.storbinary("STOR .themask_test", io.BytesIO(b"test"))
            try:
                ftp.delete(".themask_test")
            except Exception:
                pass
            return True
        except Exception:
            return False

    base_abs = base if base.startswith("/") else "/" + base.strip("/")

    # Well-known upload locations, tried even when hidden from listings
    standard = ["/www", "/public_html", "/htdocs", "/html", "/web",
                "/httpdocs", "/wwwroot", "/webroot", "/upload", "/uploads",
                "/incoming", "/in", "/pub", "/var/www", "/var/www/html",
                "/srv/ftp", "/srv/www"]
    if user:
        standard.append("/home/" + user.strip("/"))

    # Visible subfolders (one level below the target folder)
    level1 = [p for p in (join_path(base_abs, e) for e in list_dir(base_abs)) if p]
    level1 = [p for p in level1 if p != base_abs]

    common = ("www", "public", "html", "htdocs", "web", "httpdocs",
              "wwwroot", "upload", "pub", "incoming", "sites")
    priority = [p for p in level1 if any(c in p.lower() for c in common)]
    others = [p for p in level1 if p not in priority]

    # Order: web-like visible folders, then standard locations, then the rest
    ordered, seen = [], set()
    for candidate in priority + standard + others:
        if candidate not in seen:
            seen.add(candidate)
            ordered.append(candidate)

    # --- First pass: test every candidate, remember real folders ---
    directories = []
    for candidate in ordered:
        if state["tested"] >= MAX_TESTED:
            break
        state["tested"] += 1
        if is_dir(candidate):
            directories.append(candidate)
            if writable_here():
                return candidate, state["tested"]

    # --- Deeper passes: two more levels below the folders found ---
    frontier = directories
    for _ in range(2):
        next_frontier = []
        for parent in frontier:
            for sub in [s for s in (join_path(parent, e) for e in list_dir(parent)) if s]:
                if state["tested"] >= MAX_TESTED:
                    break
                state["tested"] += 1
                if is_dir(sub):
                    next_frontier.append(sub)
                    if writable_here():
                        return sub, state["tested"]
            if state["tested"] >= MAX_TESTED:
                break
        frontier = next_frontier
    return None, state["tested"]


def connect_ftp(host: str, port: int, user: str, password: str,
                remote: str, use_tls: bool = False):
    """Connects (plain FTP or FTPS), logs in, changes to the remote folder.
    Returns the logged-in FTP client."""
    from ftplib import FTP, FTP_TLS, Error
    import ssl

    protocol = "FTPS" if use_tls else "FTP"
    print(f"[~] Connecting via {protocol} to {host}:{port}...")
    try:
        if use_tls:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE  # many FTPS servers use self-signed certs
            ftp = FTP_TLS(context=ctx)
        else:
            ftp = FTP()
        ftp.connect(host, port, timeout=20)
        ftp.login(user, password)
        if use_tls:
            ftp.prot_p()  # encrypt the data channel too
    except Exception as e:
        sys.exit(f"[X] {protocol} connection failed: {e}")

    try:
        ftp.cwd(remote)
    except Error as e:
        sys.exit(f"[X] Cannot access the remote folder '{remote}' ({e}).\n"
                 f"    Check the folder name with --remote.")
    return ftp


def restore_ftp(host: str, user: str, password: str, remote: str,
                port: int = 21, use_tls: bool = False) -> None:
    """Puts the backed-up homepage (index_backup.html) back in place."""
    from ftplib import Error
    ftp = connect_ftp(host, port, user, password, remote, use_tls=use_tls)
    try:
        try:
            ftp.delete("index.html")
        except Error:
            pass
        ftp.rename("index_backup.html", "index.html")
        print(f"[✓] Homepage restored from index_backup.html in {remote}")
    except Error as e:
        sys.exit(f"[X] Restore failed ({e}).\n"
                 f"    Is there an index_backup.html in '{remote}'?")
    ftp.quit()


def upload_ftp(host: str, user: str, password: str, folder: str,
              remote: str, port: int = 21, use_tls: bool = False) -> None:
    """Uploads the local folder contents to the hosting via FTP (or FTPS)."""
    from ftplib import error_perm, Error

    ftp = connect_ftp(host, port, user, password, remote, use_tls=use_tls)

    def transfer(target: str) -> None:
        """Backs up the old homepage, uploads the files into 'target'."""
        backed_up = False
        try:
            try:
                ftp.delete("index_backup.html")  # remove a previous backup
            except error_perm:
                pass
            ftp.rename("index.html", "index_backup.html")
            backed_up = True
            print("[✓] Old page backed up on the server: index_backup.html")
        except error_perm:
            print("[i] No existing index.html to back up.")
        try:
            for filename in sorted(os.listdir(folder)):
                if filename == "index_backup.html":
                    continue
                path = os.path.join(folder, filename)
                if not os.path.isfile(path):
                    continue
                with open(path, "rb") as f:
                    ftp.storbinary(f"STOR {filename}", f)
                print(f"[✓] Uploaded: {filename}")
        except error_perm as e:
            # Put the original homepage back before leaving
            if backed_up:
                try:
                    ftp.rename("index_backup.html", "index.html")
                    print("[i] Original homepage restored, nothing was changed.")
                except Exception:
                    print("[!] Restore index_backup.html to index.html manually.")
            raise
        print(f"[✓] Website updated via FTP in {target}")

    try:
        transfer(remote)
    except error_perm as e:
        refusal = str(e)  # 'e' is deleted when the except block ends
    except (EOFError, ConnectionError, OSError) as e:
        sys.exit(f"[X] The connection to the FTP server was lost during the upload ({e}).\n"
                 f"    Check the server, then try again.")
    except Error as e:
        sys.exit(f"[X] The FTP server reported an error during the upload ({e}).\n"
                 f"    Check the server (passive mode, firewall), then try again.")
    else:
        ftp.quit()
        return

    # --- Automatic search for a writable folder ---
    if True:
        print(f"[~] Upload to '{remote}' was refused ({refusal}).")
        print("[~] Searching for a writable folder on the server...")
        candidate, tested = find_writable_folder(ftp, remote, user)
        if candidate:
            print(f"[✓] Writable folder found: {candidate}")
            try:
                answer = input(f"Upload to '{candidate}' instead? [Y/n] ").strip().lower()
            except EOFError:
                answer = "y"
            if answer not in ("", "y", "yes"):
                sys.exit("[i] Cancelled, nothing was uploaded.")
            try:
                ftp.cwd(candidate)
                transfer(candidate)
            except (Error, EOFError, ConnectionError, OSError) as e2:
                sys.exit(f"[X] Upload to '{candidate}' failed too: {e2}")
            ftp.quit()
            return
        try:
            listing = ", ".join(ftp.nlst(remote))
        except Exception:
            listing = "(could not list the server contents)"
        sys.exit(f"[X] The server refused the upload ({refusal}).\n"
                 f"    {tested} folders were tested automatically and none is writable:\n"
                 f"    the server (or this FTP account) does not allow uploads.\n"
                 f"    If it is your server, enable 'write_enable=YES' in its FTP config.\n"
                 f"    Folders visible on the server: {listing}")

    ftp.quit()


# ------------------------- SSH UPLOAD -------------------------

def find_writable_folder_ssh(sftp, base: str):
    """SSH counterpart of find_writable_folder: automatically looks for a
    writable folder over SFTP. Returns its path, or None."""
    from stat import S_ISDIR

    def list_dir(dirpath):
        try:
            return sftp.listdir(dirpath)
        except Exception:
            return []

    def is_dir(dirpath):
        try:
            return S_ISDIR(sftp.stat(dirpath).st_mode)
        except Exception:
            return False

    def writable(dirpath):
        try:
            with sftp.open(posixpath.join(dirpath, ".themask_test"), "w") as f:
                f.write("t")
            try:
                sftp.remove(posixpath.join(dirpath, ".themask_test"))
            except Exception:
                pass
            return True
        except Exception:
            return False

    base_abs = base if base.startswith("/") else "/" + base.strip("/")

    standard = ["/www", "/public_html", "/htdocs", "/html", "/web",
                "/httpdocs", "/wwwroot", "/webroot", "/upload", "/uploads",
                "/incoming", "/in", "/pub", "/var/www", "/var/www/html",
                "/srv/ftp", "/srv/www"]
    level1 = [posixpath.join(base_abs, e) for e in list_dir(base_abs)
              if e not in (".", "..")]
    level1 = [p for p in level1 if p != base_abs]

    common = ("www", "public", "html", "htdocs", "web", "httpdocs",
              "wwwroot", "upload", "pub", "incoming", "sites")
    priority = [p for p in level1 if any(c in p.lower() for c in common)]
    others = [p for p in level1 if p not in priority]

    ordered, seen = [], set()
    for candidate in priority + standard + others:
        if candidate not in seen:
            seen.add(candidate)
            ordered.append(candidate)

    directories = []
    for candidate in ordered:
        if is_dir(candidate):
            directories.append(candidate)
            if writable(candidate):
                return candidate

    for parent in directories[:5]:
        for sub in [posixpath.join(parent, e) for e in list_dir(parent)
                    if e not in (".", "..")]:
            if is_dir(sub) and writable(sub):
                return sub
    return None


def upload_ssh(dest: str, folder: str, remote: str, password: str = None,
               key: str = None, port: int = 22) -> None:
    """Uploads the files via SSH/SFTP. Uses paramiko if installed,
    otherwise falls back to the system scp command."""
    if "@" not in dest:
        sys.exit("[X] Expected --ssh format: user@host")
    user, host = dest.split("@", 1)

    try:
        import paramiko
    except ImportError:
        return _upload_scp(host, user, folder, remote, port)

    print(f"[~] Connecting via SSH to {host}:{port}...")
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        client.connect(host, port=port, username=user,
                       password=password, key_filename=key, timeout=20)
    except Exception as e:
        sys.exit(f"[X] SSH connection failed: {e}")

    sftp = client.open_sftp()

    def transfer(target: str) -> None:
        """Backs up the old homepage, uploads the files into 'target'."""
        try:
            remote_files = sftp.listdir(target)
        except Exception:
            sys.exit(f"[X] Remote folder not found: {target}")
        remote_index = posixpath.join(target, "index.html")
        remote_backup = posixpath.join(target, "index_backup.html")
        backed_up = False
        if "index.html" in remote_files:
            try:
                sftp.remove(remote_backup)
            except Exception:
                pass
            sftp.rename(remote_index, remote_backup)
            backed_up = True
            print("[✓] Old page backed up on the server: index_backup.html")
        else:
            print("[i] No existing index.html to back up.")
        try:
            for filename in sorted(os.listdir(folder)):
                path = os.path.join(folder, filename)
                if not os.path.isfile(path):
                    continue
                sftp.put(path, posixpath.join(target, filename))
                print(f"[✓] Uploaded: {filename}")
        except Exception as e:
            if backed_up:
                try:
                    sftp.rename(remote_backup, remote_index)
                    print("[i] Original homepage restored, nothing was changed.")
                except Exception:
                    print("[!] Restore index_backup.html to index.html manually.")
            raise
        print(f"[✓] Website updated via SSH in {target}")

    try:
        transfer(remote)
    except Exception as e:
        if "ermission" not in str(e):
            sys.exit(f"[X] The SSH server reported an error during the upload ({e}).")
        # --- Automatic search for a writable folder ---
        print(f"[~] Upload to '{remote}' was refused ({e}).")
        print("[~] Searching for a writable folder on the server...")
        candidate = find_writable_folder_ssh(sftp, remote)
        if candidate:
            print(f"[✓] Writable folder found: {candidate}")
            try:
                answer = input(f"Upload to '{candidate}' instead? [Y/n] ").strip().lower()
            except EOFError:
                answer = "y"
            if answer not in ("", "y", "yes"):
                sys.exit("[i] Cancelled, nothing was uploaded.")
            try:
                transfer(candidate)
            except Exception as e2:
                sys.exit(f"[X] Upload to '{candidate}' failed too: {e2}")
        else:
            try:
                listing = ", ".join(sftp.listdir(remote))
            except Exception:
                listing = "(could not list the server contents)"
            sys.exit(f"[X] The server refused the upload ({e}).\n"
                     f"    No writable folder was found automatically.\n"
                     f"    Point to one with --remote, e.g. --remote /var/www/html\n"
                     f"    Folders visible there: {listing}")
    finally:
        sftp.close()
        client.close()


def restore_ssh(dest: str, remote: str, password: str = None,
                key: str = None, port: int = 22) -> None:
    """Puts the backed-up homepage (index_backup.html) back in place, via SSH."""
    if "@" not in dest:
        sys.exit("[X] Expected --ssh format: user@host")
    user, host = dest.split("@", 1)

    try:
        import paramiko
    except ImportError:
        import subprocess
        cmd = ["ssh", "-p", str(port), f"{user}@{host}",
               f"cd '{remote}' && mv -f index_backup.html index.html"]
        r = subprocess.run(cmd)
        if r.returncode != 0:
            sys.exit(f"[X] Restore failed. Is there an index_backup.html in '{remote}'?")
        print(f"[✓] Homepage restored from index_backup.html in {remote}")
        return

    print(f"[~] Connecting via SSH to {host}:{port}...")
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        client.connect(host, port=port, username=user,
                       password=password, key_filename=key, timeout=20)
    except Exception as e:
        sys.exit(f"[X] SSH connection failed: {e}")
    sftp = client.open_sftp()
    try:
        remote_index = posixpath.join(remote, "index.html")
        remote_backup = posixpath.join(remote, "index_backup.html")
        try:
            sftp.remove(remote_index)
        except Exception:
            pass
        sftp.rename(remote_backup, remote_index)
        print(f"[✓] Homepage restored from index_backup.html in {remote}")
    except Exception as e:
        sys.exit(f"[X] Restore failed ({e}).\n"
                 f"    Is there an index_backup.html in '{remote}'?")
    finally:
        sftp.close()
        client.close()


def _upload_scp(host: str, user: str, folder: str, remote: str, port: int) -> None:
    """Fallback: uses the system scp command (SSH key configured, or
    password typed in the terminal)."""
    import subprocess
    print("[i] paramiko not installed, using the system scp command.")
    target = f"{user}@{host}:{remote}"
    backup = ["ssh", "-p", str(port), f"{user}@{host}",
              f"cd '{remote}' && [ -f index.html ] && cp index.html index_backup.html || true"]
    copy = ["scp", "-P", str(port)] + [
        os.path.join(folder, f) for f in sorted(os.listdir(folder))
        if os.path.isfile(os.path.join(folder, f))
    ] + [target]
    for cmd in (backup, copy):
        r = subprocess.run(cmd)
        if r.returncode != 0:
            sys.exit(f"[X] Command failed: {' '.join(cmd)}")
    print("[✓] Website updated via scp.")


def paramiko_available() -> bool:
    """Returns True if paramiko is installed (needed to send the password
    programmatically; the scp fallback prompts for it itself)."""
    try:
        import paramiko
        return True
    except ImportError:
        return False


# ------------------------- MAIN PROGRAM -------------------------

def main() -> None:
    p = argparse.ArgumentParser(
        prog="THEMASK",
        description="THEMASK — Replace a website's homepage with an image "
                    "(local preview, FTP or SSH upload)."
    )
    p.add_argument("inputs", nargs="*", metavar="SITE IMAGE",
                   help="Website URL (or IP) and image path, in any order "
                        "(e.g. example.com /home/user/picture.jpg)")
    p.add_argument("--port", type=int, default=8000, help="Local server port (default: 8000)")
    p.add_argument("--title", default="Preview", help="Title of the generated page")
    p.add_argument("--html", metavar="FILE",
                   help="Use your own HTML file as the homepage instead of the "
                        "generated image page (the image is still uploaded "
                        "next to it, so you can reference it in your HTML)")
    p.add_argument("--cover", action="store_true",
                   help="Image covers the whole screen (cropped) instead of being contained")
    p.add_argument("--background", default="#ffffff", help="Background color (default: #ffffff)")
    p.add_argument("--save", action="store_true",
                   help="Generate the HTML page without starting the server")
    p.add_argument("--ftp", nargs="+", metavar=("HOST", "USER"),
                   help="Upload via FTP: host and username (username is "
                        "prompted if omitted; the port goes in --ftp-port)")
    p.add_argument("--ftp-port", type=int, default=21, help="FTP port (default: 21)")
    p.add_argument("--ssh", metavar="[USER@]HOST",
                   help="Upload via SSH/SFTP (username is prompted if omitted)")
    p.add_argument("--ssh-port", type=int, default=22, help="SSH port (default: 22)")
    p.add_argument("--key", help="Path to the SSH private key (optional)")
    p.add_argument("--password", help="Password (otherwise prompted securely)")
    p.add_argument("--remote", default="/",
                   help="Remote folder on the hosting (default: /)")
    p.add_argument("--ftps", action="store_true",
                   help="Use FTP over TLS (FTPS) instead of plain FTP")
    p.add_argument("--restore", action="store_true",
                   help="Restore the backed-up homepage (index_backup.html) "
                        "instead of uploading a new one; requires --ftp or --ssh")
    p.add_argument("--yes", "-y", action="store_true",
                   help="Skip the upload confirmation prompt")
    p.add_argument("--version", action="version", version="THEMASK 2.14")
    args, extras = p.parse_known_args()

    print_banner()

    # Tokens without a leading dash that argparse could not place (e.g. the
    # image typed after the options) are re-interpreted as positional arguments.
    stray_positionals = [e for e in extras if not e.startswith("-")]
    unknown_options = [e for e in extras if e.startswith("-")]
    if unknown_options:
        p.error(f"unrecognized options: {' '.join(unknown_options)}\n"
                f"  Check the exact names with: python3 themask.py --help")

    inputs = args.inputs + stray_positionals

    if args.ftp and len(args.ftp) > 2:
        p.error(f"too many values for --ftp: {' '.join(args.ftp)}\n"
                f"  --ftp takes the host and the username, not the port\n"
                f"  (the port goes in --ftp-port, which already defaults to 21)")
    if args.ftp and len(args.ftp) == 2 and args.ftp[1].isdigit():
        p.error(f"'{args.ftp[1]}' looks like a port number, not an FTP username\n"
                f"  --ftp takes the host and the username: --ftp ftp.example.com myuser\n"
                f"  (the port goes in --ftp-port, which already defaults to 21)")

    if args.ftp and len(args.ftp) == 1:
        try:
            ftp_user = clean_input(f"FTP username for {args.ftp[0]}: ")
        except EOFError:
            ftp_user = ""
        if not ftp_user:
            sys.exit("[X] An FTP username is required, e.g. --ftp ftp.example.com myuser")
        args.ftp.append(ftp_user)

    if args.key:
        args.key = strip_quotes(args.key)

    if args.ssh and "@" not in args.ssh:
        default_user = getpass.getuser()
        try:
            ssh_user = clean_input(f"SSH username for {args.ssh} [{default_user}]: ")
        except EOFError:
            ssh_user = ""
        ssh_user = ssh_user or default_user
        if not ssh_user:
            sys.exit("[X] An SSH username is required, e.g. --ssh myuser@example.com")
        args.ssh = f"{ssh_user}@{args.ssh}"

    # --- Restore mode: put the backed-up homepage back in place ---
    if args.restore:
        if not (args.ftp or args.ssh):
            p.error("--restore requires --ftp or --ssh, e.g.:\n"
                    "  python3 themask.py --restore --ftp ftp.example.com myuser")
        if not args.yes:
            try:
                answer = input(f"Restore the backed-up homepage in '{args.remote}'? [y/N] ")
            except EOFError:
                answer = "n"
            if answer.strip().lower() not in ("y", "yes"):
                sys.exit("[i] Cancelled, nothing was restored.")
        password = args.password
        need_pw = args.ftp or (args.ssh and not args.key and paramiko_available())
        if not password and need_pw:
            password = getpass.getpass("Password: ")
        if args.ftp:
            restore_ftp(args.ftp[0], args.ftp[1], password, args.remote,
                        port=args.ftp_port, use_tls=args.ftps)
        if args.ssh:
            restore_ssh(args.ssh, args.remote, password=password,
                        key=args.key, port=args.ssh_port)
        return


    def looks_like_image(s):
        return s.lower().endswith((".jpg", ".jpeg", ".png", ".gif", ".webp",
                                   ".bmp", ".svg", ".tiff", ".ico"))

    if len(inputs) == 0:
        try:
            site_input = clean_input("Website URL or IP: ")
            image_input = clean_input("Path to the image: ")
            inputs = [site_input, image_input]
        except EOFError:
            site_input = image_input = ""
        if not (site_input and image_input):
            p.error("missing arguments: you must provide the website (or IP) and the image, e.g.\n"
                    "  python3 themask.py https://example.com /home/user/picture.jpg")
    elif len(inputs) == 1:
        solo = inputs[0]
        try:
            if looks_like_image(solo):
                other = clean_input("Website URL or IP for the image: ")
            else:
                other = clean_input("Path to the image: ")
        except EOFError:
            other = ""
        if not other:
            p.error(f"missing one argument: you provided only '{solo}'.\n"
                    f"  Both the website and the image are required, e.g.\n"
                    f"  python3 themask.py https://example.com /home/user/picture.jpg")
        if looks_like_image(solo):
            inputs = [other, solo]
        else:
            inputs = [solo, other]
    if len(inputs) > 2:
        p.error(f"too many arguments: {' '.join(inputs)}\n"
                f"  THEMASK takes exactly 2 arguments: the website and the image, e.g.\n"
                f"  python3 themask.py https://example.com /home/user/picture.jpg")

    site_input = strip_quotes(inputs[0])
    image_input = strip_quotes(inputs[1])
    if looks_like_image(site_input) and looks_like_image(image_input):
        p.error("both arguments look like images: please provide the website (or IP) "
                "and only one image, e.g.\n"
                "  python3 themask.py https://example.com /home/user/picture.jpg")
    if looks_like_image(site_input) and not looks_like_image(image_input):
        site_input, image_input = image_input, site_input  # order swapped: fix it

    url = resolve_url(normalize_url(site_input))

    folder = prepare_work_folder()
    image_name = prepare_image(image_input, folder)
    if args.html:
        args.html = strip_quotes(args.html)
        if not os.path.isfile(args.html):
            sys.exit(f"[X] HTML file not found: {args.html}")
        shutil.copy2(args.html, os.path.join(folder, "index.html"))
        print(f"[✓] THEMASK — custom homepage used: {args.html}")
        print(f"[✓] Image uploaded alongside it: {image_name}")
    else:
        page = generate_page(
            folder, image_name, html.escape(args.title), url,
            mode="cover" if args.cover else "", background=args.background
        )
        print(f"[✓] THEMASK — page generated: {page}")

    if args.ftp or args.ssh:
        # Safety confirmation before overwriting the live homepage
        if not args.yes:
            try:
                answer = input(f"Upload and replace the homepage in '{args.remote}'? [y/N] ")
            except EOFError:
                answer = "n"  # no interactive input available
            if answer.strip().lower() not in ("y", "yes"):
                sys.exit("[i] Cancelled, nothing was uploaded.")
        # Password is only needed for FTP, or for SSH without a private key
        # (and with paramiko installed; the scp fallback asks for it itself)
        password = args.password
        need_pw = args.ftp or (args.ssh and not args.key and paramiko_available())
        if not password and need_pw:
            password = getpass.getpass("Password: ")
        if args.ftp:
            upload_ftp(args.ftp[0], args.ftp[1], password, folder,
                      args.remote, port=args.ftp_port, use_tls=args.ftps)
        if args.ssh:
            upload_ssh(args.ssh, folder, args.remote,
                       password if not args.key else None,
                       key=args.key, port=args.ssh_port)
    elif args.save:
        print("[✓] Done (save mode).")
    else:
        start_server(folder, args.port)


if __name__ == "__main__":
    main()
