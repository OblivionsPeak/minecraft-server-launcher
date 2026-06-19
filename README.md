# ⛏ Minecraft Server Launcher

A simple, kid-friendly Windows app to run your own **Minecraft: Java Edition** server from your PC. One window: **Start** and **Stop**. No command line, no separate Java install.

On the **first Start** it automatically:
- downloads a **portable Java 21** runtime (no system Java needed),
- downloads the **latest official Minecraft server** from Mojang,
- writes a sensible `server.properties` (easy difficulty, PvP off, 10 players),
- asks a **parent to accept Mojang's EULA** (required by Minecraft).

After that, it's just press **Start** to play and **Stop** when you're done (it saves the world on stop).

## 📥 For players: how to download & run

1. Go to the [**Releases**](../../releases) page and download `MinecraftServerLauncher.exe`.
2. Put it in its own folder (e.g. `Documents\MinecraftServer\`) — it creates `server\` and `jre\` folders next to itself.
3. Double-click it. (Windows SmartScreen may warn about an unknown publisher — click **More info → Run anyway**; it's unsigned because it's a homemade tool.)
4. Tick the **EULA** box (a parent should do this), then click **START**. First start takes a few minutes to download Java + the server.

## 🎮 How friends join

The window shows two addresses once the server is running:

- **Same Wi-Fi (same house):** friends open Minecraft → Multiplayer → Add Server → type the `Same Wi-Fi` address shown (like `192.168.x.x:25565`).
- **Over the internet (friends elsewhere):** easiest is the **playit.gg** tunnel — no router changes:
  1. Click **Get playit.gg** in the app (or visit <https://playit.gg/download>).
  2. Install and run it, create a free **Minecraft Java** tunnel pointing at `127.0.0.1:25565`.
  3. playit.gg gives you an address like `yourname.playit.gg` — share **that** with friends.

  Advanced alternative (only if you'd rather not use a tunnel): forward **TCP port 25565** on your router to this PC's local IP, then share your public IP shown in the app. Tunnels are recommended for kids because they don't expose your home IP or require router changes.

## ⚙ Changing settings

Edit `server\server.properties` (created on first run) — difficulty, gamemode, max players, MOTD, whitelist, etc. Restart the server to apply.

Type server commands in the box at the bottom of the window, e.g.:
- `op YourMinecraftName` — make yourself an operator (admin)
- `whitelist on` then `whitelist add Name` — restrict who can join
- `say Hello!` — broadcast a message

## 🛠 Building the EXE yourself

Requires Python 3.10+ on Windows:

```bat
build_exe.bat
```

Produces `dist\MinecraftServerLauncher.exe`. The launcher itself uses only the Python standard library; PyInstaller is the only build dependency.

## Files

| File | Purpose |
|------|---------|
| `launcher.py` | The whole app (GUI + auto-setup + server control) |
| `build_exe.bat` | One-click PyInstaller build |
| `requirements.txt` | Build dependency (PyInstaller) |

## Notes & safety

- The world, Java, and server files are downloaded **next to the exe** and are **not** committed to git.
- Mojang's EULA must be accepted to run any Minecraft server — the app records this in `server\eula.txt`.
- Not affiliated with Mojang or Microsoft. "Minecraft" is a trademark of Mojang Studios.
