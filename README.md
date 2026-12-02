# Dave BG Info

Color-coded Linux desktop identity wallpapers, in the spirit of
Sysinternals BGInfo — without a resident daemon.

Each machine gets a vivid solid background and a large, centered stamp
so you can tell hosts apart from a couple of feet away in about a
second. The baker **paints a PNG, applies it as the wallpaper, and
exits.** There is no lingering process and no periodic timer.

**Scope:** Linux only. Windows PCs should continue to use official
[Sysinternals BGInfo](https://learn.microsoft.com/en-us/sysinternals/downloads/bginfo).

**License:** MIT. Copyright (c) 2026 David Howard.

## Why bake-and-exit?

Live “always on top” overlays and wallpaper daemons fight Chrome Remote
Desktop, VNC, and XRDP. They cost CPU, they can flicker when a session
reconnects, and they go stale or vanish when the compositor restarts.

Dave BG Info captures identity **once at login** (or when you run
`dave-bg-info` by hand), writes a static wallpaper, and quits. A
Chrome Remote Desktop session reset still shows the last baked stamp
because it *is* the wallpaper — not a widget sitting on top of it.

The uptime line is a **static snapshot**: the system uptime as of login
(or the manual refresh), plus the login timestamp itself, both as fixed
text. It is not a live counter.

## Stamp layout (exact field order)

Centered horizontally and vertically, extra-large high-contrast type
(about 112 pt for the hostname at 1080p, scaled to the display):

1. **Hostname** — headline
2. **Role** — directly underneath
3. **Username** — `User: demo`
4. **Tailscale IP** — `Tailscale: 100.64.0.10`
5. **LAN IP** — `LAN IP: 192.0.2.10`
6. **Uptime snapshot** — `Uptime: 2h 17m  •  Dec 2, 12:00 AM ET`  
   Static text from login (or manual refresh) time. **Not** a live counter.
7. **OS** — `OS: Ubuntu 26.04.1 LTS`

No MAC addresses, no WAN IPs, and no secrets. Text is auto-contrasted
(white or near-black) against the host color, with a subtle drop shadow.

![Sample stamp for workstation-1](samples/sample-workstation-1.png)

## Color map (examples)

Assign any saturated solid you like in `hosts.json`. The example file
ships this starter palette:

| Host id | Color name | Hex | Example role |
|---|---|---|---|
| `workstation-1` | Vivid Royal Blue | `#1565C0` | Primary Workstation |
| `workstation-2` | Vivid Emerald Green | `#2E7D32` | Build Host |
| `workstation-3` | Vivid Crimson Red | `#C62828` | Workstation |
| `lab-vm-1` | Vivid Purple | `#6A1B9A` | Headless Lab VM |
| `lab-vm-2` | Vivid Teal | `#00838F` | Headless Lab VM |
| unlisted host | Deterministic pick from the fallback palette | Burnt Orange `#D84315`, Indigo `#283593`, Magenta `#AD1457`, Cyan `#0277BD`, Olive `#558B2F` | Unlisted Linux host |

White text meets WCAG AA (normal text, 4.5:1) on the five mapped
example colors. Fallback swatches use auto-contrast (Olive picks dark
text). Hosts that are not in `hosts.json` still get a stable color
derived from the hostname, so two unlisted machines will not silently
share a swatch.

![Palette preview](samples/palette-preview.png)

## Install as a Grok Bot plugin

Add `https://github.com/howarddavidp/dave-bg-info` as a plugin in Grok Bot (or any client that loads
`.cursor-plugin/plugin.json` plugins), then tell your bot: *"Set up Dave BG Info."* It previews first
(`--render-only`, `--dry-run`) and will not change a wallpaper until you approve.

## Quick start

Requires **Python 3** and **Pillow** (`sudo apt-get install -y python3-pil`).
DejaVu Sans, Ubuntu, or Liberation Sans will be used when present.

```bash
git clone https://github.com/howarddavidp/dave-bg-info.git && cd dave-bg-info
```

```bash
# From a clone of this tree
./install.sh --dry-run    # show what would be installed
./install.sh              # current-user install, no root required

# Edit colors and roles (install.sh will not overwrite an existing file)
#   ~/.config/dave-bg-info/hosts.json

# Preview without changing the wallpaper
dave-bg-info --render-only -o /tmp/dave-bg-info.png

# Safe apply rehearsal
dave-bg-info --dry-run

# Bake and apply, then exit
dave-bg-info --apply
```

`install.sh` copies the baker to `~/.local/share/dave-bg-info/`, the
wrapper to `~/.local/bin/dave-bg-info`, seeds `hosts.json` from
`hosts.example.json` **only if it is not already present**, and installs
a login-only XDG autostart entry. Add `~/.local/bin` to your PATH if
the command is not found.

You can also run the baker straight from the tree:

```bash
# Render the generic sample (documentation IPs only)
python3 scripts/dave-bg-info.py --config hosts.example.json \
  --render-only --host-id workstation-1 --hostname workstation-1 \
  --role "Primary Workstation" --user demo \
  --tailscale-ip 100.64.0.10 --lan-ip 192.0.2.10 \
  --uptime "2h 17m" --snapshot-time "Dec 2, 12:00 AM ET" \
  --os-name "Ubuntu 26.04.1 LTS" \
  --output samples/sample-workstation-1.png

# Palette overview
python3 scripts/dave-bg-info.py --config hosts.example.json \
  --palette-preview --output samples/palette-preview.png
```

If `hosts.json` is missing entirely, the baker still runs: it uses a
built-in fallback palette and picks a deterministic color from the
hostname.

Refresh is **login only** (the autostart `.desktop` file) plus the
manual command. There is **no** systemd timer or cron job.

## Desktop Environment Support Matrix

Detection order: `--de` override, then `XDG_CURRENT_DESKTOP`, then
`DESKTOP_SESSION`, then a running-process fallback. A login or SSH
invoke with no desktop environment prefers a Chrome Remote Desktop XFCE
session when one is present, and will also update a local XFCE session
when one exists. It will **not** change a concurrent GNOME login unless
`--de gnome` is passed or the process is started from a GNOME autostart
environment. An unsupported desktop environment is reported clearly
rather than forced.

| Desktop environment | Apply method | Status |
|---|---|---|
| **XFCE** | `xfconf-query` on `/backdrop/screen0/monitor*/workspace*/last-image` and `image-style=5` (Zoomed). Creates missing properties. Covers `DUMMY0`, `Virtual-1`, and common `monitorscreen` / `monitor0` / `monitorVNC-0` / HDMI aliases. Reloads immediately with `xfdesktop --reload`. Uses the session `DBUS_SESSION_BUS_ADDRESS`. | **Verified** on Ubuntu 26.04.1 LTS / XFCE 4.20 over Chrome Remote Desktop. |
| **GNOME** | `gsettings` `org.gnome.desktop.background` `picture-uri`, `picture-uri-dark`, `picture-options=zoom` | **Implemented** from upstream `gsettings` schema; **community testing / unverified**. |
| **KDE Plasma** | `plasma-apply-wallpaperimage`, with `qdbus6`/`qdbus` `evaluateScript` fallback | **Implemented** from upstream CLI documentation; **community testing / unverified**. |
| **Cinnamon** | `gsettings` `org.cinnamon.desktop.background` `picture-uri` + `picture-options` | **Implemented** from upstream `gsettings` schema; **community testing / unverified**. |
| **MATE** | `gsettings` `org.mate.background` `picture-filename` + `picture-options` | **Implemented** from upstream `gsettings` schema; **community testing / unverified**. |
| **LXQt** | `pcmanfm-qt --set-wallpaper=<path> --wallpaper-mode=zoom` | **Implemented** from the `pcmanfm-qt` CLI; **community testing / unverified**. |

## Layout of this tree

```
dave-bg-info-public/
  LICENSE
  README.md
  .cursor-plugin/plugin.json      # Grok Bot plugin manifest
  assets/logo.svg
  skills/dave-bg-info/SKILL.md    # agent skill
  install.sh
  hosts.example.json              # copy to hosts.json and customize
  .gitignore                      # ignores local hosts.json
  scripts/dave-bg-info.py         # canonical baker + applicator
  linux/dave-bg-info              # wrapper for a source-tree checkout
  linux/autostart/dave-bg-info.desktop
  samples/sample-workstation-1.png
  samples/palette-preview.png
```

`hosts.json` is gitignored on purpose. Keep real host names, addresses,
and roles out of public forks and pull requests. The example file uses
only [RFC 5737](https://datatracker.ietf.org/doc/html/rfc5737) (`192.0.2.0/24`)
and [RFC 6598](https://datatracker.ietf.org/doc/html/rfc6598) (`100.64.0.0/10`)
documentation addresses.
