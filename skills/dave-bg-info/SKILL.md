---
name: dave-bg-info
description: >
  Bake and apply a color-coded Linux desktop identity wallpaper
  (hostname, role, user, Tailscale IP, LAN IP, static login-time
  uptime snapshot, OS) on XFCE, GNOME, KDE Plasma, Cinnamon, MATE,
  or LXQt, then exit. Use when a user wants Sysinternals-BGInfo-style
  host identity stamps on Linux desktops or remote-desktop sessions.
  Linux only; Windows stays on official Sysinternals BGInfo.
---

# Dave BG Info

Bake a solid-color, extra-large, centered identity wallpaper and apply
it to the current desktop session, then exit. No resident process, no
periodic timer. Refresh is login-only plus a manual command.

## When to use

- The user wants a color-coded host identity stamp on a Linux desktop
  or on a Chrome Remote Desktop / VNC / XRDP session.
- The user asks for a Linux equivalent of Sysinternals BGInfo.
- Do **not** use this skill for Windows hosts; point those at official
  Sysinternals BGInfo.

## Safety

- Never stamp secrets, tokens, passwords, MAC addresses, or WAN IPs.
- Never write a real `hosts.json` (host names, addresses, roles) into a
  public repository. Ship and commit `hosts.example.json` only.
- Do not install a systemd timer or cron job. The script is bake-and-exit.
- Do not modify a live wallpaper until the user has approved apply/rollout.
  Prefer `--render-only` and `--dry-run` first.
- Auto-detect the desktop environment. If it is unsupported, stop and
  report rather than forcing a wallpaper method.

## Stamp fields (exact order)

1. Hostname (headline)
2. Role
3. Username
4. Tailscale IP
5. LAN IP
6. Uptime snapshot — system uptime as of login (or manual refresh) plus
   the login timestamp, both as **fixed text**, never a live counter
7. OS

Placement is center-of-screen with extra-large high-contrast type. Each
mapped host gets a distinct saturated solid color; unlisted hosts get a
deterministic color from the fallback palette.

## Run

From a checkout:

```bash
./install.sh --dry-run
./install.sh
python3 scripts/dave-bg-info.py --render-only -o /tmp/dave-bg-info.png
python3 scripts/dave-bg-info.py --dry-run
python3 scripts/dave-bg-info.py --apply
```

After install:

```bash
dave-bg-info --render-only -o /tmp/dave-bg-info.png
dave-bg-info --dry-run
dave-bg-info --apply
```

User config lives in `~/.config/dave-bg-info/hosts.json` (seeded from
`hosts.example.json` only if it does not already exist). Login hook:
`linux/autostart/dave-bg-info.desktop` (installed to
`~/.config/autostart/dave-bg-info.desktop`).

The baker requires Python 3 and Pillow (`python3-pil`).

## Desktop environments

See `README.md` for the full support matrix.

- **XFCE** via `xfconf-query` is **verified** on Ubuntu 26.04.1 LTS /
  XFCE 4.20 over Chrome Remote Desktop.
- **GNOME, KDE Plasma, Cinnamon, MATE, and LXQt** are implemented from
  upstream CLI / schema documentation and are **community testing /
  unverified**.
