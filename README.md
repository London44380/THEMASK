# THEMASK

> Replace a website's homepage with an image of your choice — local preview, FTP or SSH upload, automatic backup and one-command restore.

```
█████ █   █ █████ █   █  ███   ████ █  █
  █   █   █ █     ██ ██ █   █ █     █ █
  █   █████ ████  █ █ █ █████  ███  ██
  █   █   █ █     █   █ █   █     █ █ █
  █   █   █ █████ █   █ █   █ █████ █  █
```

![Demo: interactive run with local preview, then FTP upload with automatic backup on a local-only throwaway hosting with fictitious files](docs/demo.gif)

## ⚠️ Warning

**Only use this tool on websites you own or are explicitly authorized to modify.** Replacing the homepage of a third-party website without authorization is illegal in most jurisdictions. The authors are not responsible for unauthorized use.

## What it does

You give it a website (URL or IP) and an image (local file or remote URL); THEMASK generates a replacement homepage that displays your image full-screen, and lets you either preview it locally or put it online on your own hosting.

Missing arguments are prompted interactively — run it without arguments and answer the questions, or type everything on the command line:

```bash
python3 themask.py https://example.com my_image.jpg
```

- The two positional arguments can be typed in any order (the tool tells an image path from a website address).
- `--cover` makes the image cover the whole screen (cropped) instead of being fully contained; `--background` sets the surrounding color; `--title` sets the page title.
- `--html my_page.html` uses your own HTML file as the homepage instead of the generated image page (the image is still uploaded next to it, so you can reference it).
- The site is checked first (https, with a fallback to plain http — common for raw IPs and local servers; self-signed certificates and bare-IP certificates are accepted with a notice). If the site does not respond, the page is still generated, with a warning.

### Local preview

Without upload options, the generated page is served immediately:

```bash
python3 themask.py https://example.com my_image.jpg          # preview on http://localhost:8000
python3 themask.py https://example.com my_image.jpg --port 8080
python3 themask.py https://example.com my_image.jpg --save    # just write site_preview/, no server
```

The preview page keeps a small bottom bar linking back to the original website.

### Upload to your hosting

```bash
python3 themask.py https://example.com image.jpg --ftp ftp.example.com user
python3 themask.py https://example.com image.jpg --ftp ftp.example.com user --ftps --remote /public_html
python3 themask.py https://example.com image.jpg --ssh user@example.com
python3 themask.py https://example.com image.jpg --ssh example.com --key ~/.ssh/id_rsa
```

- FTP, FTPS (`--ftps`), and SSH/SFTP are supported; usernames and passwords are prompted if missing (the password is never displayed as you type it).
- A confirmation is required before anything is overwritten on the server (`--yes` skips it, for scripts).
- If the remote folder (`--remote`, default `/`) refuses the upload, THEMASK automatically searches the server for a writable folder (standard web-root locations, visible subfolders, up to three levels deep, writability proven by uploading and deleting a tiny temporary file) and asks before using it.
- Over SSH, `paramiko` is used if installed; otherwise the system `scp` command is the fallback (your SSH key, or a password typed in the terminal).

### Automatic backup and restore

- Before replacing anything, the existing homepage is backed up on the server as `index_backup.html` (a previous backup is removed first).
- If any file fails to upload mid-way, the original homepage is restored automatically before the tool gives up — the site is never left without an index.
- To put the original homepage back:

```bash
python3 themask.py --restore --ftp ftp.example.com user
python3 themask.py --restore --ssh user@example.com --remote /www
```

## Installation

No installation: a single file, standard library only (Python 3.6+).

```bash
git clone https://forgejo.london.li/London088/THEMASK.git
# or, from the GitHub mirror:
git clone https://github.com/London44380/THEMASK.git
cd THEMASK
```

Optional, for SSH uploads with a password:

```bash
pip install paramiko
```

Without paramiko, SSH uploads go through the system `ssh`/`scp` commands instead.

## Security and best practices

- FTP sends the password and the files in clear text. Use `--ftps` or SSH whenever the hosting allows it.
- FTPS deliberately accepts unverifiable certificates (many FTPS servers use self-signed ones); over SSH the server key is accepted on first use (`AutoAddPolicy`). Prefer key-based SSH on hostings you control.
- The password can be passed with `--password` for automation, but it then becomes visible in the process list and the shell history — prefer the interactive prompt, which hides it.
- Nothing is ever deleted on the server: the old homepage is renamed (not removed) to `index_backup.html`; the only deletions are the masked page itself during `--restore`, after your confirmation, and a stale `index_backup.html` right before a new backup is made.
- The local work folder (`site_preview/`) is wiped at each run, so files from a previous image are never re-uploaded to your hosting.

## Known limitations

- Uploads the files of one flat folder to one remote folder (`--remote`); no recursive subfolder upload.
- The image is not validated locally: whatever the browser can display works.
- The preview server listens on all network interfaces (`0.0.0.0`), not just localhost — anyone on the same network can see the preview while it runs; stop it with `Ctrl+C`.
- The website is only probed to build the "original website" link: a site that does not respond still gets a replacement page (with a warning).

## License

All rights reserved. No license is granted to use, copy, modify, or
distribute this software.
