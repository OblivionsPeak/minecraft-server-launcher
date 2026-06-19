"""
Minecraft Java Server Launcher
==============================
A kid-friendly one-window app to run a Minecraft Java Edition dedicated server
from your own PC. On first run it automatically:

  * downloads a portable Java 21 runtime (no separate Java install needed),
  * downloads the latest official Minecraft server from Mojang,
  * writes a sensible server.properties,
  * asks a parent to accept Mojang's EULA (required).

Then it's just Start / Stop. The window shows the address to share with friends.

No third-party Python packages are required at runtime (standard library only),
so it packages cleanly into a single .exe with PyInstaller.
"""

import json
import os
import queue
import socket
import subprocess
import sys
import threading
import urllib.request
import webbrowser
import zipfile
import tkinter as tk
from tkinter import ttk, messagebox

APP_NAME = "Minecraft Server Launcher"
EULA_URL = "https://aka.ms/MinecraftEULA"
PLAYIT_URL = "https://playit.gg/download"
VERSION_MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
# Adoptium (Eclipse Temurin) portable JRE 21 for Windows x64.
ADOPTIUM_API = ("https://api.adoptium.net/v3/assets/latest/21/hotspot"
                "?architecture=x64&image_type=jre&os=windows&vendor=eclipse")
DEFAULT_PORT = 25565


# --------------------------------------------------------------------------- #
# Paths — everything lives next to the .exe so the whole thing is portable.
# --------------------------------------------------------------------------- #
def base_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


BASE = base_dir()
SERVER_DIR = os.path.join(BASE, "server")
JRE_DIR = os.path.join(BASE, "jre")
SERVER_JAR = os.path.join(SERVER_DIR, "server.jar")
EULA_FILE = os.path.join(SERVER_DIR, "eula.txt")
PROPS_FILE = os.path.join(SERVER_DIR, "server.properties")


# --------------------------------------------------------------------------- #
# Setup helpers (network + filesystem). All take a `log` callback for progress.
# --------------------------------------------------------------------------- #
def _http_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": APP_NAME})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def _download(url: str, dest: str, log, label: str):
    req = urllib.request.Request(url, headers={"User-Agent": APP_NAME})
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with urllib.request.urlopen(req, timeout=120) as r:
        total = int(r.headers.get("Content-Length", 0))
        done = 0
        last_pct = -5
        with open(dest, "wb") as f:
            while True:
                chunk = r.read(262144)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if total:
                    pct = int(done * 100 / total)
                    if pct >= last_pct + 5:
                        last_pct = pct
                        log(f"  {label}: {pct}%  ({done // 1048576} / {total // 1048576} MB)")
    log(f"  {label}: done.")


def find_java(log=lambda *_: None) -> str | None:
    """Return a usable java.exe path, or None. Prefer our portable JRE."""
    # 1. portable JRE we downloaded
    if os.path.isdir(JRE_DIR):
        for root, _dirs, files in os.walk(JRE_DIR):
            if "java.exe" in files:
                return os.path.join(root, "java.exe")
    # 2. system java on PATH (must be 17+)
    try:
        out = subprocess.run(["java", "-version"], capture_output=True, text=True)
        text = (out.stderr or "") + (out.stdout or "")
        # version line looks like:  version "21.0.2"  (or  "1.8.0_xxx" for old)
        import re
        m = re.search(r'version "(\d+)(?:\.(\d+))?', text)
        if m:
            major = int(m.group(1))
            if major == 1:  # old "1.8" style
                major = int(m.group(2) or 0)
            if major >= 17:
                return "java"
    except Exception:
        pass
    return None


def ensure_java(log) -> str:
    java = find_java(log)
    if java:
        log("Java runtime found.")
        return java
    log("No suitable Java found — downloading a portable Java 21 (one-time, ~45 MB)...")
    assets = _http_json(ADOPTIUM_API)
    if not assets:
        raise RuntimeError("Could not find a Java download from Adoptium.")
    link = assets[0]["binary"]["package"]["link"]
    zpath = os.path.join(BASE, "jre.zip")
    _download(link, zpath, log, "Java")
    log("Extracting Java...")
    with zipfile.ZipFile(zpath) as z:
        z.extractall(JRE_DIR)
    os.remove(zpath)
    java = find_java(log)
    if not java:
        raise RuntimeError("Java downloaded but java.exe was not found after extraction.")
    log("Java ready.")
    return java


def ensure_server_jar(log):
    if os.path.isfile(SERVER_JAR):
        log("Server files already present.")
        return
    log("Finding the latest Minecraft server version...")
    manifest = _http_json(VERSION_MANIFEST)
    latest = manifest["latest"]["release"]
    entry = next(v for v in manifest["versions"] if v["id"] == latest)
    vjson = _http_json(entry["url"])
    server_url = vjson["downloads"]["server"]["url"]
    log(f"Downloading Minecraft server {latest}...")
    _download(server_url, SERVER_JAR, log, f"server {latest}")
    log(f"Minecraft server {latest} downloaded.")


def ensure_eula(accepted: bool):
    os.makedirs(SERVER_DIR, exist_ok=True)
    with open(EULA_FILE, "w", encoding="utf-8") as f:
        f.write("# Accepted via Minecraft Server Launcher (parent confirmed)\n")
        f.write(f"eula={'true' if accepted else 'false'}\n")


def eula_already_accepted() -> bool:
    try:
        with open(EULA_FILE, encoding="utf-8") as f:
            return "eula=true" in f.read().lower()
    except OSError:
        return False


def ensure_properties(port: int):
    if os.path.isfile(PROPS_FILE):
        return
    os.makedirs(SERVER_DIR, exist_ok=True)
    props = {
        "motd": "A friendly server!",
        "server-port": port,
        "max-players": 10,
        "difficulty": "easy",
        "gamemode": "survival",
        "pvp": "false",
        "white-list": "false",
        "online-mode": "true",
        "spawn-protection": "0",
        "enable-command-block": "true",
        "view-distance": "10",
    }
    with open(PROPS_FILE, "w", encoding="utf-8") as f:
        f.write("# Minecraft server settings — edit these to taste.\n")
        for k, v in props.items():
            f.write(f"{k}={v}\n")


def local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def public_ip() -> str:
    try:
        req = urllib.request.Request("https://api.ipify.org", headers={"User-Agent": APP_NAME})
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.read().decode().strip()
    except Exception:
        return "(check whatismyip.com)"


# --------------------------------------------------------------------------- #
# GUI
# --------------------------------------------------------------------------- #
class LauncherApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_NAME)
        self.geometry("760x560")
        self.minsize(680, 480)
        self.configure(bg="#1b1b1f")

        self.proc: subprocess.Popen | None = None
        self.log_queue: "queue.Queue[str]" = queue.Queue()
        self.running = False

        self._build_ui()
        self.after(120, self._drain_log)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.log(f"Welcome! Files will be saved in:\n  {BASE}\n")
        self.log("Click START to set up and run the server. First run downloads "
                 "Java + the Minecraft server (a few minutes).\n")

    # ---- layout ----
    def _build_ui(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        top = tk.Frame(self, bg="#1b1b1f")
        top.pack(fill="x", padx=14, pady=(12, 6))

        tk.Label(top, text="⛏  Minecraft Server", fg="#7CFC9B", bg="#1b1b1f",
                 font=("Segoe UI", 16, "bold")).pack(side="left")

        self.status = tk.Label(top, text="● Stopped", fg="#ff6b6b", bg="#1b1b1f",
                               font=("Segoe UI", 11, "bold"))
        self.status.pack(side="right")

        btns = tk.Frame(self, bg="#1b1b1f")
        btns.pack(fill="x", padx=14, pady=4)
        self.start_btn = tk.Button(btns, text="▶  START", command=self.start,
                                   bg="#2e7d32", fg="white", font=("Segoe UI", 12, "bold"),
                                   width=12, relief="flat", cursor="hand2")
        self.start_btn.pack(side="left", padx=(0, 8))
        self.stop_btn = tk.Button(btns, text="■  STOP", command=self.stop,
                                  bg="#5a1f1f", fg="white", font=("Segoe UI", 12, "bold"),
                                  width=12, relief="flat", cursor="hand2", state="disabled")
        self.stop_btn.pack(side="left")

        # EULA acceptance
        self.eula_var = tk.IntVar(value=1 if eula_already_accepted() else 0)
        eula_row = tk.Frame(self, bg="#1b1b1f")
        eula_row.pack(fill="x", padx=14, pady=(2, 4))
        tk.Checkbutton(eula_row, variable=self.eula_var,
                       text="A parent agrees to the Minecraft EULA",
                       fg="#cfcfcf", bg="#1b1b1f", selectcolor="#1b1b1f",
                       activebackground="#1b1b1f", activeforeground="#cfcfcf").pack(side="left")
        tk.Button(eula_row, text="read EULA", relief="flat", bg="#1b1b1f", fg="#7CC4FC",
                  cursor="hand2", command=lambda: webbrowser.open(EULA_URL)).pack(side="left")

        # share box
        share = tk.LabelFrame(self, text=" Share with friends ", fg="#cfcfcf", bg="#222228",
                              font=("Segoe UI", 10, "bold"))
        share.pack(fill="x", padx=14, pady=6)
        self.share_local = tk.Label(share, text="Same Wi-Fi:  (start the server to see address)",
                                    fg="#9ad", bg="#222228", font=("Consolas", 10), anchor="w")
        self.share_local.pack(fill="x", padx=8, pady=2)
        self.share_public = tk.Label(share, text="Over internet:  start playit.gg for a shareable address",
                                     fg="#9ad", bg="#222228", font=("Consolas", 10), anchor="w")
        self.share_public.pack(fill="x", padx=8, pady=2)
        tk.Button(share, text="Get playit.gg (free internet sharing, no router setup)",
                  relief="flat", bg="#222228", fg="#7CC4FC", cursor="hand2",
                  command=lambda: webbrowser.open(PLAYIT_URL)).pack(anchor="w", padx=6, pady=(0, 4))

        # log
        logframe = tk.Frame(self, bg="#1b1b1f")
        logframe.pack(fill="both", expand=True, padx=14, pady=(2, 6))
        self.logbox = tk.Text(logframe, bg="#101014", fg="#d6d6d6", insertbackground="#d6d6d6",
                              font=("Consolas", 9), relief="flat", wrap="word")
        self.logbox.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(logframe, command=self.logbox.yview)
        sb.pack(side="right", fill="y")
        self.logbox.config(yscrollcommand=sb.set, state="disabled")

        # command entry (for ops/whitelist etc.)
        cmd = tk.Frame(self, bg="#1b1b1f")
        cmd.pack(fill="x", padx=14, pady=(0, 12))
        self.cmd_entry = tk.Entry(cmd, bg="#101014", fg="#d6d6d6", insertbackground="#d6d6d6",
                                  font=("Consolas", 10), relief="flat")
        self.cmd_entry.pack(side="left", fill="x", expand=True, ipady=4)
        self.cmd_entry.bind("<Return>", lambda _e: self.send_command())
        tk.Button(cmd, text="Send", command=self.send_command, bg="#33343a", fg="white",
                  relief="flat", width=8, cursor="hand2").pack(side="left", padx=(8, 0))

    # ---- logging ----
    def log(self, msg: str):
        self.log_queue.put(msg)

    def _drain_log(self):
        try:
            while True:
                msg = self.log_queue.get_nowait()
                self.logbox.config(state="normal")
                self.logbox.insert("end", msg.rstrip("\n") + "\n")
                self.logbox.see("end")
                self.logbox.config(state="disabled")
        except queue.Empty:
            pass
        self.after(120, self._drain_log)

    # ---- start / stop ----
    def start(self):
        if self.running:
            return
        if not self.eula_var.get():
            messagebox.showwarning(
                APP_NAME,
                "A parent needs to tick the Minecraft EULA checkbox before the "
                "server can start. Click 'read EULA' to review it.")
            return
        self.start_btn.config(state="disabled")
        self.status.config(text="● Starting…", fg="#ffcf5c")
        threading.Thread(target=self._start_worker, daemon=True).start()

    def _start_worker(self):
        try:
            ensure_eula(True)
            ensure_properties(DEFAULT_PORT)
            java = ensure_java(self.log)
            ensure_server_jar(self.log)
            self.log("\nStarting Minecraft server...\n")

            creationflags = 0
            if os.name == "nt":
                creationflags = subprocess.CREATE_NO_WINDOW

            self.proc = subprocess.Popen(
                [java, "-Xmx2G", "-Xms1G", "-jar", SERVER_JAR, "nogui"],
                cwd=SERVER_DIR,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                creationflags=creationflags,
            )
            self.running = True
            self.after(0, self._on_running)
            threading.Thread(target=self._reader, daemon=True).start()
        except Exception as e:
            self.log(f"\n[ERROR] {e}\n")
            self.after(0, lambda: self.status.config(text="● Error", fg="#ff6b6b"))
            self.after(0, lambda: self.start_btn.config(state="normal"))

    def _on_running(self):
        self.status.config(text="● Running", fg="#7CFC9B")
        self.stop_btn.config(state="normal")
        lip = local_ip()
        self.share_local.config(text=f"Same Wi-Fi:  {lip}:{DEFAULT_PORT}")
        self.share_public.config(
            text=f"Over internet:  use playit.gg  (or forward TCP {DEFAULT_PORT}; your IP is below)")
        threading.Thread(target=self._fill_public_ip, daemon=True).start()

    def _fill_public_ip(self):
        ip = public_ip()
        self.after(0, lambda: self.share_public.config(
            text=f"Over internet:  playit.gg (easy)  OR forward TCP {DEFAULT_PORT} → your IP {ip}:{DEFAULT_PORT}"))

    def _reader(self):
        assert self.proc and self.proc.stdout
        for line in self.proc.stdout:
            self.log(line)
        # process ended
        self.running = False
        self.after(0, self._on_stopped)

    def _on_stopped(self):
        self.status.config(text="● Stopped", fg="#ff6b6b")
        self.start_btn.config(state="normal")
        self.stop_btn.config(state="disabled")
        self.share_local.config(text="Same Wi-Fi:  (start the server to see address)")
        self.log("\nServer stopped.\n")

    def stop(self):
        if self.proc and self.running:
            self.log("\nStopping server (saving world)...\n")
            self.status.config(text="● Stopping…", fg="#ffcf5c")
            try:
                self.proc.stdin.write("stop\n")
                self.proc.stdin.flush()
            except Exception:
                self.proc.terminate()

    def send_command(self):
        c = self.cmd_entry.get().strip()
        if not c:
            return
        if self.proc and self.running:
            try:
                self.proc.stdin.write(c + "\n")
                self.proc.stdin.flush()
                self.log(f"> {c}")
            except Exception as e:
                self.log(f"[could not send command: {e}]")
        else:
            self.log("[server is not running]")
        self.cmd_entry.delete(0, "end")

    def _on_close(self):
        if self.running:
            if not messagebox.askyesno(APP_NAME, "The server is running. Stop it and quit?"):
                return
            self.stop()
            # give it a moment to save
            try:
                self.proc.wait(timeout=20)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
        self.destroy()


if __name__ == "__main__":
    LauncherApp().mainloop()
