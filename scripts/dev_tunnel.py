"""Gives your LOCAL API a public HTTPS address, so Paystack's webhooks
can reach it during development.

Paystack's servers can't call http://127.0.0.1:5000 (that's your
machine). This starts a free Cloudflare "quick tunnel" (no account
needed) that forwards https://<random-name>.trycloudflare.com to your
API, then prints the exact webhook URL to paste into the Paystack
dashboard: Settings -> API Keys & Webhooks -> Test Webhook URL.

    python scripts/dev_tunnel.py          # tunnel to the API on port 5000
    python scripts/dev_tunnel.py 5001     # another port

Keep it running while you test payments; Ctrl+C stops it. The address
changes every time it starts, so paste the new one each time.

Why this is safe to expose: /payments/webhook only acts on requests
signed with your Paystack secret key, and re-checks every event with
Paystack's API before changing anything. The rest of the API is behind
login exactly as it is locally.

Development only. In production the API has its own public HTTPS
address, and that is the URL that goes into the Live webhook setting.
"""
import platform
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent / "tools"   # git-ignored
URL_PATTERN = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
# Cloudflare's official release asset (64-bit Windows).
DOWNLOAD_URL = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"


def find_cloudflared():
    """tools/cloudflared.exe, a cloudflared already on PATH, or a fresh
    download of the official Windows build into tools/."""
    local = TOOLS / "cloudflared.exe"
    if local.exists():
        return str(local)
    try:
        subprocess.run(["cloudflared", "--version"], capture_output=True, check=True)
        return "cloudflared"
    except (OSError, subprocess.CalledProcessError):
        pass
    if platform.system() != "Windows":
        sys.exit("Install cloudflared first: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/")

    print("Downloading cloudflared (one time, ~60 MB) from Cloudflare's GitHub releases...")
    TOOLS.mkdir(exist_ok=True)
    partial = local.with_suffix(".part")
    urllib.request.urlretrieve(DOWNLOAD_URL, partial)
    partial.replace(local)   # only a complete download gets the real name
    return str(local)


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    cloudflared = find_cloudflared()
    process = subprocess.Popen(
        [cloudflared, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
    )
    print(f"Starting a tunnel to http://127.0.0.1:{port} ...")
    try:
        announced = False
        for line in process.stdout:   # cloudflared logs its address once it's up
            match = URL_PATTERN.search(line)
            if match and not announced:
                announced = True
                print("\n" + "=" * 72)
                print("  Paystack webhook URL (Settings -> API Keys & Webhooks -> Test Webhook URL):\n")
                print(f"    {match.group(0)}/payments/webhook\n")
                print("  Keep this window open while testing. Ctrl+C stops the tunnel.")
                print("=" * 72 + "\n")
            elif "ERR" in line:
                print(line.rstrip())
        process.wait()
    except KeyboardInterrupt:
        print("\nStopping the tunnel...")
        process.terminate()
        process.wait()


if __name__ == "__main__":
    main()
