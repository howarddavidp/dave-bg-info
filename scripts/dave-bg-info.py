#!/usr/bin/env python3
# Copyright (c) 2026 David Howard
# SPDX-License-Identifier: MIT
"""Dave BG Info — color-coded Linux desktop identity wallpaper.

Bake a solid-color PNG stamped with host identity, apply it to the
current (or discovered Chrome Remote Desktop) desktop session, then
exit. No resident process, no periodic timer.

Linux only. Windows PCs should continue to use official Sysinternals
BGInfo.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterable
from zoneinfo import ZoneInfo

VERSION = "0.1.0"
ET = ZoneInfo("America/New_York")
XFCE_IMAGE_STYLE_ZOOMED = 5

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

def script_dir() -> Path:
    return Path(__file__).resolve().parent


BUILTIN_FALLBACK_PALETTE = [
    {"color": "#D84315", "color_name": "Burnt Orange"},
    {"color": "#283593", "color_name": "Indigo"},
    {"color": "#AD1457", "color_name": "Magenta"},
    {"color": "#0277BD", "color_name": "Cyan"},
    {"color": "#558B2F", "color_name": "Olive"},
]

BUILTIN_DEFAULTS = {
    "text_color": "auto",
    "label_color": "#E6EEF8",
    "meta_color": "#D2DCE8",
    "font_family_pref": ["DejaVu Sans", "Ubuntu", "Liberation Sans"],
    "image_style_xfce": 5,
    "picture_options": "zoom",
    "width": 1920,
    "height": 1080,
    "timezone": "America/New_York",
    "preferred_text_color": "#FFFFFF",
    "dark_text_color": "#111111",
}


def builtin_config() -> dict:
    """Used when no hosts.json is present: deterministic saturated fallback colors."""
    return {
        "version": 1,
        "project": "Dave BG Info",
        "defaults": dict(BUILTIN_DEFAULTS),
        "hosts": [],
        "fallback": {
            "id": "default",
            "role": "Unlisted Linux host",
            "color": None,
            "color_name": "Deterministic from fallback palette",
        },
        "fallback_palette": [dict(s) for s in BUILTIN_FALLBACK_PALETTE],
        "_config_path": "(built-in defaults)",
    }


def repo_root() -> Path:
    # scripts/ -> clone or install root; also allow a colocated hosts.json
    here = script_dir()
    parent = here.parent
    if (parent / "hosts.json").is_file() or (parent / "hosts.example.json").is_file():
        return parent
    share = Path.home() / ".local" / "share" / "dave-bg-info"
    if here == (share / "scripts"):
        return share
    return parent


def load_config(path: Path | None = None) -> dict:
    candidates = []
    if path:
        candidates.append(Path(path))
    env = os.environ.get("DAVE_BG_INFO_CONFIG")
    if env:
        candidates.append(Path(env))
    root = repo_root()
    candidates.extend(
        [
            Path.home() / ".config" / "dave-bg-info" / "hosts.json",
            root / "hosts.json",
            Path.home() / ".local" / "share" / "dave-bg-info" / "hosts.json",
            Path("/etc/dave-bg-info/hosts.json"),
        ]
    )
    seen: set[Path] = set()
    for cand in candidates:
        try:
            key = cand.resolve()
        except Exception:
            key = cand
        if key in seen:
            continue
        seen.add(key)
        if cand.is_file():
            with cand.open(encoding="utf-8") as fh:
                data = json.load(fh)
            data["_config_path"] = str(cand)
            return data
    print(
        "dave-bg-info: hosts.json not found; using built-in fallback palette "
        "(copy hosts.example.json to hosts.json to assign per-host colors).",
        file=sys.stderr,
    )
    return builtin_config()


# ---------------------------------------------------------------------------
# Color / contrast
# ---------------------------------------------------------------------------

def parse_hex(color: str) -> tuple[int, int, int]:
    h = color.lstrip("#")
    if len(h) != 6:
        raise ValueError(f"invalid color {color!r}")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def relative_luminance(rgb: tuple[int, int, int]) -> float:
    def chan(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (chan(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(fg: str, bg: str) -> float:
    l1 = relative_luminance(parse_hex(fg))
    l2 = relative_luminance(parse_hex(bg))
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def auto_text_color(bg: str, light: str = "#FFFFFF", dark: str = "#111111") -> str:
    """Pick light or dark text for WCAG AA normal-text contrast (>= 4.5) when possible."""
    cw = contrast_ratio(light, bg)
    cd = contrast_ratio(dark, bg)
    if cw >= 4.5:
        return light
    if cd >= 4.5:
        return dark
    return light if cw >= cd else dark


def reserved_colors(cfg: dict) -> set[str]:
    colors = {h["color"].upper() for h in cfg.get("hosts", []) if h.get("color")}
    return colors


def fallback_swatch(cfg: dict, hostname: str) -> tuple[str, str]:
    palette = cfg.get("fallback_palette") or []
    if not palette:
        return "#1B2430", "Graphite"
    reserved = reserved_colors(cfg)
    usable = [s for s in palette if s["color"].upper() not in reserved] or list(palette)
    digest = hashlib.sha256(hostname.encode("utf-8")).hexdigest()
    idx = int(digest[:8], 16) % len(usable)
    swatch = usable[idx]
    return swatch["color"], swatch["color_name"]


# ---------------------------------------------------------------------------
# Host facts
# ---------------------------------------------------------------------------

@dataclass
class Stamp:
    hostname: str
    role: str
    username: str
    tailscale_ip: str
    lan_ip: str
    uptime: str
    snapshot_et: str
    os_name: str
    host_id: str
    color: str
    color_name: str
    text_color: str


def current_hostname() -> str:
    return socket.gethostname().split(".")[0]


def current_username() -> str:
    return (
        os.environ.get("USER")
        or os.environ.get("LOGNAME")
        or (os.getlogin() if hasattr(os, "getlogin") else None)
        or "unknown"
    )


def read_os_pretty() -> str:
    path = Path("/etc/os-release")
    if not path.is_file():
        return os.uname().sysname
    pretty = ""
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("PRETTY_NAME="):
            pretty = line.split("=", 1)[1].strip().strip('"')
            break
    return pretty or os.uname().sysname


def format_uptime(seconds: float) -> str:
    total = int(seconds)
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours or days:
        parts.append(f"{hours}h")
    parts.append(f"{minutes}m")
    return " ".join(parts)


def read_uptime() -> str:
    try:
        raw = Path("/proc/uptime").read_text(encoding="utf-8").split()[0]
        return format_uptime(float(raw))
    except Exception:
        return "unknown"


def snapshot_timestamp(tz_name: str = "America/New_York") -> str:
    now = datetime.now(ZoneInfo(tz_name))
    # Example: Dec 1, 11:23 PM ET
    clock = now.strftime("%b %-d, %-I:%M %p").replace(" 0", " ")
    # %-d / %-I are POSIX; fall back if needed
    if "%" in clock:
        clock = now.strftime("%b %d, %I:%M %p").replace(" 0", " ").lstrip()
        clock = re.sub(r"^0", "", clock)
        clock = re.sub(r", 0", ", ", clock)
    return f"{clock} ET"


def list_global_ipv4() -> list[tuple[str, str]]:
    """Return (iface, ipv4) for global addresses."""
    rows: list[tuple[str, str]] = []
    try:
        out = subprocess.check_output(
            ["ip", "-4", "-o", "addr", "show", "scope", "global"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        return rows
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 4:
            iface, cidr = parts[1], parts[3]
            ip = cidr.split("/")[0]
            rows.append((iface, ip))
    return rows


def detect_tailscale_ipv4() -> str:
    ts = shutil.which("tailscale")
    if ts:
        try:
            out = subprocess.check_output(
                [ts, "ip", "-4"], text=True, stderr=subprocess.DEVNULL, timeout=5
            ).strip()
            if out and re.match(r"^\d+\.\d+\.\d+\.\d+$", out.split()[0]):
                return out.split()[0]
        except Exception:
            pass
    for iface, ip in list_global_ipv4():
        if iface.startswith("tailscale"):
            return ip
    return "—"


def detect_lan_ipv4(tailscale_ip: str) -> str:
    skip_prefixes = ("docker", "br-", "cni", "flannel", "virbr", "veth", "vxlan", "cali")
    for iface, ip in list_global_ipv4():
        if iface.startswith("tailscale") or ip == tailscale_ip:
            continue
        if iface.startswith(skip_prefixes) or iface == "docker0":
            continue
        # skip typical container/overlay nets
        if ip.startswith(("10.1.", "172.17.", "172.18.", "172.19.")):
            continue
        return ip
    return "—"


def match_host(cfg: dict, hostname: str, host_id: str | None = None) -> dict:
    hosts = cfg.get("hosts") or []
    if host_id:
        for h in hosts:
            if h["id"] == host_id or hostname.lower() in [
                x.lower() for x in h.get("match_hostnames") or []
            ]:
                if h["id"] == host_id:
                    return h
        for h in hosts:
            if h["id"] == host_id:
                return h
        # unknown id: treat as unmapped with that id
        color, color_name = fallback_swatch(cfg, host_id)
        return {
            "id": host_id,
            "role": (cfg.get("fallback") or {}).get("role", "Unlisted Linux host"),
            "color": color,
            "color_name": color_name,
            "unmapped": True,
        }
    hn = hostname.lower()
    for h in hosts:
        names = [n.lower() for n in (h.get("match_hostnames") or [])] + [h["id"].lower()]
        if hn in names:
            return h
    color, color_name = fallback_swatch(cfg, hostname)
    return {
        "id": "default",
        "role": (cfg.get("fallback") or {}).get("role", "Unlisted Linux host"),
        "color": color,
        "color_name": color_name,
        "unmapped": True,
    }


def build_stamp(cfg: dict, args: argparse.Namespace) -> Stamp:
    hostname = args.hostname or current_hostname()
    rec = match_host(cfg, hostname, args.host_id)
    defaults = cfg.get("defaults") or {}
    tz = defaults.get("timezone") or "America/New_York"
    tailscale_ip = args.tailscale_ip or detect_tailscale_ipv4()
    lan_ip = args.lan_ip or detect_lan_ipv4(tailscale_ip)
    # Allow sample renders to use verified facts from hosts.json
    if args.use_config_facts:
        if rec.get("verified_tailscale_ipv4"):
            tailscale_ip = rec["verified_tailscale_ipv4"]
        if rec.get("verified_lan_ipv4"):
            lan_ip = rec["verified_lan_ipv4"]
        if rec.get("match_hostnames"):
            hostname = args.hostname or rec["match_hostnames"][0]
    username = args.user or current_username()
    role = args.role or rec.get("role") or "Linux host"
    os_name = args.os_name or read_os_pretty()
    uptime = args.uptime or read_uptime()
    snapshot = args.snapshot_time or snapshot_timestamp(tz)
    color = rec["color"]
    color_name = rec.get("color_name") or color
    light = defaults.get("preferred_text_color") or "#FFFFFF"
    dark = defaults.get("dark_text_color") or "#111111"
    text_color = auto_text_color(color, light, dark)
    return Stamp(
        hostname=hostname,
        role=role,
        username=username,
        tailscale_ip=tailscale_ip or "—",
        lan_ip=lan_ip or "—",
        uptime=uptime,
        snapshot_et=snapshot,
        os_name=os_name,
        host_id=rec.get("id") or "default",
        color=color,
        color_name=color_name,
        text_color=text_color,
    )


# ---------------------------------------------------------------------------
# Wallpaper baker (Pillow)
# ---------------------------------------------------------------------------

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/ubuntu/Ubuntu-B.ttf",
    "/usr/share/fonts/truetype/ubuntu/Ubuntu-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]


def find_font_path() -> str | None:
    for path in FONT_CANDIDATES:
        if Path(path).is_file():
            return path
    return None


def load_font(size: int):
    from PIL import ImageFont

    path = find_font_path()
    if path:
        return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def detect_resolution(default: tuple[int, int] = (1920, 1080)) -> tuple[int, int]:
    display = os.environ.get("DISPLAY")
    if not display:
        return default
    xrandr = shutil.which("xrandr")
    if not xrandr:
        return default
    try:
        out = subprocess.check_output([xrandr], text=True, stderr=subprocess.DEVNULL, timeout=5)
    except Exception:
        return default
    # Prefer the current mode (*) on a connected output
    for line in out.splitlines():
        m = re.search(r"\s+(\d+)x(\d+)\s+\S*\*", line)
        if m:
            return int(m.group(1)), int(m.group(2))
    m = re.search(r"connected(?: primary)? (\d+)x(\d+)", out)
    if m:
        return int(m.group(1)), int(m.group(2))
    return default


def _text_size(draw, text: str, font) -> tuple[int, int]:
    box = draw.textbbox((0, 0), text, font=font)
    return box[2] - box[0], box[3] - box[1]


def _fit_font(draw, text: str, target_px: int, max_width: int, min_px: int = 28):
    size = target_px
    while size > min_px:
        font = load_font(size)
        w, _ = _text_size(draw, text, font)
        if w <= max_width:
            return font, size
        size -= 2
    return load_font(min_px), min_px


def bake_wallpaper(stamp: Stamp, width: int, height: int, dest: Path) -> Path:
    try:
        from PIL import Image, ImageDraw, ImageFilter
    except ImportError:
        raise SystemExit(
            "dave-bg-info: Python Pillow is required to bake wallpapers.\n"
            "Install it with:  sudo apt-get install -y python3-pil\n"
            "Pillow is the only baker; ImageMagick is not required."
        )

    img = Image.new("RGB", (width, height), parse_hex(stamp.color))
    # Working layer for shadow + text
    layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    scale = min(width / 1920.0, height / 1080.0)
    # 1920x1080 targets from the approved typography brief
    hostname_pt = max(72, int(round(112 * scale)))
    role_pt = max(36, int(round(52 * scale)))
    field_pt = max(32, int(round(44 * scale)))
    max_width = int(min(900 * scale, width * 0.72))

    lines: list[tuple[str, int, bool]] = [
        (stamp.hostname, hostname_pt, True),
        (stamp.role, role_pt, False),
        (f"User: {stamp.username}", field_pt, False),
        (f"Tailscale: {stamp.tailscale_ip}", field_pt, False),
        (f"LAN IP: {stamp.lan_ip}", field_pt, False),
        (f"Uptime: {stamp.uptime}  •  {stamp.snapshot_et}", field_pt, False),
        (f"OS: {stamp.os_name}", field_pt, False),
    ]

    fonts = []
    sizes = []
    # measure with a scratch draw on the same layer
    for text, pt, _heavy in lines:
        font, used = _fit_font(draw, text, pt, max_width)
        fonts.append(font)
        sizes.append((text, font, used))

    gap_after_host = int(round(18 * scale))
    gap_after_role = int(round(36 * scale))
    gap_fields = int(round(16 * scale))
    line_gaps = [
        gap_after_host,
        gap_after_role,
        gap_fields,
        gap_fields,
        gap_fields,
        gap_fields,
        0,
    ]

    total_h = 0
    measured = []
    for (text, font, _used), gap in zip(sizes, line_gaps):
        w, h = _text_size(draw, text, font)
        # Use font size as a stable line box so backgrounds look even
        line_h = max(h, int(_used * 1.15))
        measured.append((text, font, w, line_h))
        total_h += line_h + gap

    # Center the stack in the canvas (middle band)
    y = (height - total_h) // 2
    text_rgb = parse_hex(stamp.text_color)
    shadow_fill = (0, 0, 0, 150) if stamp.text_color.upper() == "#FFFFFF" else (255, 255, 255, 110)
    shadow_off = max(3, int(round(4 * scale)))

    for (text, font, w, line_h), gap in zip(measured, line_gaps):
        x = (width - w) // 2
        # vertically center glyphs in the line box
        bbox = draw.textbbox((0, 0), text, font=font)
        glyph_h = bbox[3] - bbox[1]
        ty = y + max(0, (line_h - glyph_h) // 2) - bbox[1]
        # drop shadow (two-pass offset) for no-glasses readability
        draw.text((x + shadow_off, ty + shadow_off), text, font=font, fill=shadow_fill)
        draw.text((x, ty), text, font=font, fill=text_rgb + (255,))
        y += line_h + gap

    # Subtle blur of the shadow only: split, blur alpha-ish shadow by compositing
    # A light blur of the whole layer's dark pixels makes the shadow softer.
    shadow_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    # Rebuild a shadow-only layer for blur
    sdraw = ImageDraw.Draw(shadow_layer)
    y = (height - total_h) // 2
    for (text, font, w, line_h), gap in zip(measured, line_gaps):
        x = (width - w) // 2
        bbox = sdraw.textbbox((0, 0), text, font=font)
        glyph_h = bbox[3] - bbox[1]
        ty = y + max(0, (line_h - glyph_h) // 2) - bbox[1]
        sdraw.text((x + shadow_off, ty + shadow_off), text, font=font, fill=shadow_fill)
        y += line_h + gap
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=max(1, int(round(2 * scale)))))

    text_only = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    tdraw = ImageDraw.Draw(text_only)
    y = (height - total_h) // 2
    for (text, font, w, line_h), gap in zip(measured, line_gaps):
        x = (width - w) // 2
        bbox = tdraw.textbbox((0, 0), text, font=font)
        glyph_h = bbox[3] - bbox[1]
        ty = y + max(0, (line_h - glyph_h) // 2) - bbox[1]
        tdraw.text((x, ty), text, font=font, fill=text_rgb + (255,))
        y += line_h + gap

    out = img.convert("RGBA")
    out = Image.alpha_composite(out, shadow_layer)
    out = Image.alpha_composite(out, text_only)
    dest.parent.mkdir(parents=True, exist_ok=True)
    out.convert("RGB").save(dest, "PNG", optimize=True)
    return dest


def bake_palette_preview(cfg: dict, dest: Path, width: int = 1920, height: int = 1080) -> Path:
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        raise SystemExit("dave-bg-info: Pillow is required (python3-pil).")

    hosts = list(cfg.get("hosts") or [])
    fallback = list(cfg.get("fallback_palette") or [])
    cards = []
    for h in hosts:
        cards.append((h["id"], h.get("color_name", ""), h["color"], h.get("role", "")))
    for s in fallback:
        cards.append(("fallback", s["color_name"], s["color"], "Unmapped host palette"))

    img = Image.new("RGB", (width, height), (24, 26, 30))
    draw = ImageDraw.Draw(img)
    title_font = load_font(44)
    sub_font = load_font(22)
    name_font = load_font(32)
    meta_font = load_font(20)
    draw.text((48, 36), "Dave BG Info — color palette", font=title_font, fill=(255, 255, 255))
    draw.text(
        (48, 96),
        "Mapped hosts (top) and deterministic fallback swatches (bottom). White or dark text is auto-chosen for contrast.",
        font=sub_font,
        fill=(210, 214, 220),
    )

    def draw_cards(items, top: int, bottom: int):
        n = len(items)
        if n == 0:
            return
        gap = 20
        side = 40
        card_w = (width - side * 2 - gap * (n - 1)) // n
        card_h = bottom - top
        x = side
        for host_id, color_name, color, role in items:
            rgb = parse_hex(color)
            x1, y1, x2, y2 = x, top, x + card_w, top + card_h
            draw.rounded_rectangle([x1, y1, x2, y2], radius=16, fill=rgb)
            tc = auto_text_color(color)
            trgb = parse_hex(tc)
            # simple shadow for preview labels
            cx = x1 + 24
            max_tw = card_w - 48

            def blit(tx, ty, font, text):
                draw.text((tx + 2, ty + 2), text, font=font, fill=(0, 0, 0))
                draw.text((tx, ty), text, font=font, fill=trgb)

            blit(cx, y1 + 24, name_font, host_id)
            blit(cx, y1 + 70, meta_font, color_name)
            blit(cx, y1 + 100, meta_font, color.upper())
            # Wrap long role lines so they stay inside the card
            words, lines, cur = role.split(), [], ""
            for w in words:
                trial = (cur + " " + w).strip()
                bbox = draw.textbbox((0, 0), trial, font=meta_font)
                if bbox[2] - bbox[0] <= max_tw or not cur:
                    cur = trial
                else:
                    lines.append(cur)
                    cur = w
            if cur:
                lines.append(cur)
            ty = y1 + 140
            for line in lines[:3]:
                blit(cx, ty, meta_font, line)
                ty += 26
            x += card_w + gap

    mid = 160 + (height - 180) // 2
    draw_cards(cards[:5], 160, mid - 16)
    draw_cards(cards[5:], mid + 16, height - 40)
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest, "PNG", optimize=True)
    return dest


def default_output_path(stamp: Stamp) -> Path:
    base = Path.home() / ".cache" / "dave-bg-info"
    return base / f"{stamp.host_id}-{stamp.hostname}.png"


# ---------------------------------------------------------------------------
# Desktop environment detection and wallpaper apply
# ---------------------------------------------------------------------------

KNOWN_DES = ("xfce", "gnome", "kde", "cinnamon", "mate", "lxqt")


def normalize_de(name: str | None) -> str | None:
    if not name:
        return None
    n = name.strip().lower()
    aliases = {
        "xfce": "xfce",
        "xfce4": "xfce",
        "x-cinnamon": "cinnamon",
        "cinnamon": "cinnamon",
        "gnome": "gnome",
        "ubuntu": "gnome",
        "ubuntu:gnome": "gnome",
        "unity": "gnome",
        "pop": "gnome",
        "kde": "kde",
        "plasma": "kde",
        "kdeplasma": "kde",
        "mate": "mate",
        "lxqt": "lxqt",
        "lxde": "lxqt",
    }
    if n in aliases:
        return aliases[n]
    # ubuntu:GNOME, GNOME:GNOME, etc.
    for part in re.split(r"[: ,]+", n):
        if part in aliases:
            return aliases[part]
    return None


@dataclass
class Session:
    de: str | None
    display: str = ""
    wayland: str = ""
    dbus: str = ""
    kind: str = ""  # "crd", "local", "unknown"
    pid: str = ""


def _environ_of(pid: str) -> dict[str, str]:
    env: dict[str, str] = {}
    try:
        raw = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
    except Exception:
        return env
    for item in raw:
        if b"=" in item:
            k, _, v = item.partition(b"=")
            try:
                env[k.decode()] = v.decode("utf-8", "replace")
            except Exception:
                continue
    return env


def _iter_procs() -> Iterable[tuple[str, str, str]]:
    proc = Path("/proc")
    for comm_path in proc.glob("[0-9]*/comm"):
        pid = comm_path.parent.name
        try:
            comm = comm_path.read_text(errors="replace").strip()
        except Exception:
            continue
        try:
            cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
        except Exception:
            cmd = comm
        yield pid, comm, cmd


def discover_sessions() -> list[Session]:
    sessions: list[Session] = []
    seen: set[tuple[str, str, str]] = set()
    interesting = {
        "xfce4-session": "xfce",
        "xfdesktop": "xfce",
        "xfwm4": "xfce",
        "gnome-shell": "gnome",
        "plasmashell": "kde",
        "cinnamon": "cinnamon",
        "mate-session": "mate",
        "marco": "mate",
        "lxqt-session": "lxqt",
        "pcmanfm-qt": "lxqt",
    }
    crd_displays = set()
    for pid, comm, cmd in _iter_procs():
        if "chrome-remote-desktop" in cmd or comm.startswith("chrome-remote-d"):
            env = _environ_of(pid)
            if env.get("DISPLAY"):
                crd_displays.add(env["DISPLAY"])

    for pid, comm, cmd in _iter_procs():
        de = interesting.get(comm)
        if not de:
            continue
        env = _environ_of(pid)
        display = env.get("DISPLAY") or ""
        wayland = env.get("WAYLAND_DISPLAY") or ""
        dbus = env.get("DBUS_SESSION_BUS_ADDRESS") or ""
        xdg = env.get("XDG_CURRENT_DESKTOP") or ""
        de = normalize_de(xdg) or de
        key = (de or "", display, dbus)
        if key in seen:
            continue
        seen.add(key)
        kind = "crd" if display in crd_displays or display == ":20" else "local"
        sessions.append(Session(de=de, display=display, wayland=wayland, dbus=dbus, kind=kind, pid=pid))
    return sessions


def detect_de(override: str | None = None) -> str:
    if override:
        de = normalize_de(override)
        if not de:
            raise SystemExit(f"dave-bg-info: unknown --de {override!r}. Use one of: {', '.join(KNOWN_DES)}")
        return de
    env_de = normalize_de(os.environ.get("XDG_CURRENT_DESKTOP")) or normalize_de(
        os.environ.get("DESKTOP_SESSION")
    )
    if env_de:
        return env_de
    sessions = discover_sessions()
    # Prefer a Chrome Remote Desktop XFCE session when one is running
    # alongside a local desktop login (common with CRD).
    for s in sessions:
        if s.kind == "crd" and s.de == "xfce":
            return "xfce"
    for s in sessions:
        if s.de:
            return s.de
    return "xfce"  # conservative default when no session is detected


def _run(cmd: list[str], env: dict[str, str] | None, dry_run: bool) -> int:
    printable = " ".join(cmd)
    if dry_run:
        print(f"DRY-RUN: {printable}")
        return 0
    try:
        r = subprocess.run(cmd, env=env, check=False, capture_output=True, text=True, timeout=15)
    except Exception as exc:
        print(f"dave-bg-info: command failed ({exc}): {printable}", file=sys.stderr)
        return 1
    if r.returncode != 0:
        err = (r.stderr or r.stdout or "").strip()
        print(f"dave-bg-info: command rc={r.returncode}: {printable}\n{err}", file=sys.stderr)
    return r.returncode


def _session_env(session: Session | None) -> dict[str, str]:
    env = os.environ.copy()
    if session:
        if session.display:
            env["DISPLAY"] = session.display
        if session.dbus:
            env["DBUS_SESSION_BUS_ADDRESS"] = session.dbus
        if session.wayland:
            env["WAYLAND_DISPLAY"] = session.wayland
    elif not env.get("DBUS_SESSION_BUS_ADDRESS"):
        bus = Path(f"/run/user/{os.getuid()}/bus")
        if bus.exists():
            env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus}"
    return env


def xfce_monitor_names(env: dict[str, str]) -> list[str]:
    names: list[str] = []
    xrandr = shutil.which("xrandr")
    if xrandr and env.get("DISPLAY"):
        try:
            out = subprocess.check_output(
                [xrandr], env=env, text=True, stderr=subprocess.DEVNULL, timeout=5
            )
            for line in out.splitlines():
                m = re.match(r"^(\S+)\s+connected\b", line)
                if m:
                    names.append(m.group(1))
        except Exception:
            pass
    return names


def xfce_existing_props(env: dict[str, str]) -> list[str]:
    xfconf = shutil.which("xfconf-query")
    if not xfconf:
        return []
    try:
        out = subprocess.check_output(
            [xfconf, "-c", "xfce4-desktop", "-l"],
            env=env,
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=8,
        )
        return [ln.strip() for ln in out.splitlines() if ln.strip()]
    except Exception:
        return []


def xfce_set_prop(env: dict[str, str], prop: str, typ: str, value: str, dry_run: bool) -> None:
    xfconf = shutil.which("xfconf-query")
    if not xfconf:
        print("dave-bg-info: xfconf-query not found; cannot apply XFCE wallpaper", file=sys.stderr)
        return
    # Try set first; if the property is missing, create it.
    cmd_set = [xfconf, "-c", "xfce4-desktop", "-p", prop, "-s", value]
    if dry_run:
        print(f"DRY-RUN: {' '.join(cmd_set)}   # (create -n -t {typ} if missing)")
        return
    r = subprocess.run(cmd_set, env=env, capture_output=True, text=True, timeout=8)
    if r.returncode != 0:
        cmd_new = [xfconf, "-c", "xfce4-desktop", "-p", prop, "-n", "-t", typ, "-s", value]
        _run(cmd_new, env, dry_run=False)


def apply_xfce(image: Path, session: Session | None, dry_run: bool) -> None:
    env = _session_env(session)
    if not shutil.which("xfconf-query"):
        print("dave-bg-info: xfconf-query missing on this host", file=sys.stderr)
        return
    monitors = xfce_monitor_names(env)
    # Prefer the live connected output (CRD uses DUMMY0). Only fall back to
    # common CRD aliases when xrandr did not report a connected monitor.
    if monitors:
        names = list(dict.fromkeys(monitors))
    else:
        names = ["DUMMY0", "screen", "0"]
        print("dave-bg-info: xrandr reported no connected monitors; using CRD aliases", file=sys.stderr)
    existing = xfce_existing_props(env)
    last_image_props = [p for p in existing if p.endswith("/last-image")]

    targets: list[str] = list(last_image_props)
    for mon in names:
        prop = f"/backdrop/screen0/monitor{mon}/workspace0/last-image"
        if prop not in targets:
            targets.append(prop)
    for prop in targets:
        xfce_set_prop(env, prop, "string", str(image), dry_run)
        style = prop[: -len("last-image")] + "image-style"
        xfce_set_prop(env, style, "int", str(XFCE_IMAGE_STYLE_ZOOMED), dry_run)

    # Force the running xfdesktop to redraw immediately (Xfce 4.20: -R / --reload).
    xfdesktop = shutil.which("xfdesktop")
    if xfdesktop:
        _run([xfdesktop, "--reload"], env, dry_run)
    else:
        print("dave-bg-info: xfdesktop not found; wallpaper property set but not reloaded", file=sys.stderr)


def apply_gsettings(schema: str, uri_keys: list[str], options_key: str, image: Path, session: Session | None, dry_run: bool) -> None:
    gsettings = shutil.which("gsettings")
    if not gsettings:
        print(f"dave-bg-info: gsettings not found (needed for {schema})", file=sys.stderr)
        return
    env = _session_env(session)
    uri = Path(image).resolve().as_uri()
    for key in uri_keys:
        _run([gsettings, "set", schema, key, uri], env, dry_run)
    _run([gsettings, "set", schema, options_key, "zoom"], env, dry_run)


def apply_gnome(image: Path, session: Session | None, dry_run: bool) -> None:
    apply_gsettings(
        "org.gnome.desktop.background",
        ["picture-uri", "picture-uri-dark"],
        "picture-options",
        image,
        session,
        dry_run,
    )


def apply_cinnamon(image: Path, session: Session | None, dry_run: bool) -> None:
    apply_gsettings(
        "org.cinnamon.desktop.background",
        ["picture-uri"],
        "picture-options",
        image,
        session,
        dry_run,
    )


def apply_mate(image: Path, session: Session | None, dry_run: bool) -> None:
    # MATE uses a filename, not a URI
    gsettings = shutil.which("gsettings")
    if not gsettings:
        print("dave-bg-info: gsettings not found (needed for MATE)", file=sys.stderr)
        return
    env = _session_env(session)
    _run(
        [gsettings, "set", "org.mate.background", "picture-filename", str(Path(image).resolve())],
        env,
        dry_run,
    )
    _run([gsettings, "set", "org.mate.background", "picture-options", "zoom"], env, dry_run)


def apply_lxqt(image: Path, session: Session | None, dry_run: bool) -> None:
    bin_ = shutil.which("pcmanfm-qt")
    if not bin_:
        print("dave-bg-info: pcmanfm-qt not found (needed for LXQt)", file=sys.stderr)
        return
    env = _session_env(session)
    _run([bin_, f"--set-wallpaper={image}", "--wallpaper-mode=zoom"], env, dry_run)


def apply_kde(image: Path, session: Session | None, dry_run: bool) -> None:
    env = _session_env(session)
    helper = shutil.which("plasma-apply-wallpaperimage")
    if helper:
        _run([helper, str(image)], env, dry_run)
        return
    # EvaluateScript fallback via qdbus6 / qdbus (UNVERIFIED on a live Plasma host)
    qdbus = shutil.which("qdbus6") or shutil.which("qdbus")
    if not qdbus:
        print(
            "dave-bg-info: neither plasma-apply-wallpaperimage nor qdbus/qdbus6 was found",
            file=sys.stderr,
        )
        return
    js = (
        "var allDesktops = desktops();"
        "for (i=0;i<allDesktops.length;i++) {"
        "d = allDesktops[i];"
        "d.wallpaperPlugin = 'org.kde.image';"
        "d.currentConfigGroup = Array('Wallpaper', 'org.kde.image', 'General');"
        f"d.writeConfig('Image', 'file://{Path(image).resolve()}');"
        "}"
    )
    _run(
        [qdbus, "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript", js],
        env,
        dry_run,
    )


APPLY = {
    "xfce": apply_xfce,
    "gnome": apply_gnome,
    "kde": apply_kde,
    "cinnamon": apply_cinnamon,
    "mate": apply_mate,
    "lxqt": apply_lxqt,
}


def sessions_for_apply(de: str, from_autostart: bool) -> list[Session | None]:
    """Choose which graphical sessions to update.

    Autostart / a session with XDG_CURRENT_DESKTOP set: current session only.
    Headless/SSH/manual invoke: all matching DE sessions, preferring a
    Chrome Remote Desktop XFCE session when both a local login and a CRD
    session exist. Does not touch GNOME unless --de gnome or the
    autostart environment is GNOME.
    """
    if from_autostart or os.environ.get("XDG_CURRENT_DESKTOP") or os.environ.get("DISPLAY"):
        return [None]  # use this process environment
    found = [s for s in discover_sessions() if s.de == de]
    if not found:
        return [None]
    if de == "xfce":
        crd = [s for s in found if s.kind == "crd"]
        local = [s for s in found if s.kind != "crd"]
        # Apply to CRD XFCE and also any local XFCE session (dual-seat
        # or headless VMs often have both).
        return crd + local or found
    return found


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="dave-bg-info",
        description="Bake a color-coded Linux identity wallpaper and apply it (bake-and-exit).",
    )
    p.add_argument("--version", action="version", version=f"dave-bg-info {VERSION}")
    p.add_argument("--config", type=Path, help="Path to hosts.json")
    p.add_argument("--de", help="Desktop environment override (xfce, gnome, kde, cinnamon, mate, lxqt)")
    p.add_argument("--dry-run", action="store_true", help="Print apply actions without changing any settings")
    p.add_argument("--render-only", action="store_true", help="Bake the PNG and exit (do not apply)")
    p.add_argument("--apply", action="store_true", help="Bake and apply (default when no mode flag is given)")
    p.add_argument("--output", "-o", type=Path, help="Output PNG path")
    p.add_argument("--width", type=int, help="Canvas width (default: xrandr current mode or 1920)")
    p.add_argument("--height", type=int, help="Canvas height (default: xrandr current mode or 1080)")
    p.add_argument("--host-id", help="Force a hosts.json id (for example workstation-1)")
    p.add_argument("--hostname", help="Override hostname stamped on the wallpaper")
    p.add_argument("--role", help="Override role line")
    p.add_argument("--user", help="Override username")
    p.add_argument("--tailscale-ip", help="Override Tailscale IPv4")
    p.add_argument("--lan-ip", help="Override LAN IPv4")
    p.add_argument("--uptime", help="Override uptime snapshot text (e.g. '34m' or '3d 14h 22m')")
    p.add_argument("--snapshot-time", help="Override login-time stamp (already in ET)")
    p.add_argument("--os-name", dest="os_name", help="Override OS line")
    p.add_argument(
        "--use-config-facts",
        action="store_true",
        help="Use verified LAN/Tailscale IPs (and primary hostname) from hosts.json — for sample renders",
    )
    p.add_argument("--palette-preview", action="store_true", help="Render a multi-host palette overview PNG and exit")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cfg = load_config(args.config)

    if args.palette_preview:
        dest = args.output or (repo_root() / "samples" / "palette-preview.png")
        path = bake_palette_preview(cfg, dest)
        print(f"Wrote {path}")
        return 0

    stamp = build_stamp(cfg, args)
    width = args.width
    height = args.height
    if not width or not height:
        dw, dh = detect_resolution()
        width = width or dw
        height = height or dh

    dest = args.output
    if not dest:
        base = default_output_path(stamp)
        dest = base.with_name(f"{base.stem}-{width}x{height}{base.suffix}")
    path = bake_wallpaper(stamp, width, height, dest)
    print(f"Baked {path}")
    print(
        f"  host={stamp.hostname} id={stamp.host_id} role={stamp.role!r} "
        f"color={stamp.color} ({stamp.color_name}) text={stamp.text_color} "
        f"{width}x{height}"
    )
    print(
        f"  User: {stamp.username}  Tailscale: {stamp.tailscale_ip}  "
        f"LAN IP: {stamp.lan_ip}  Uptime: {stamp.uptime}  •  {stamp.snapshot_et}  OS: {stamp.os_name}"
    )

    if args.render_only:
        return 0

    de = detect_de(args.de)
    from_autostart = bool(os.environ.get("DESKTOP_AUTOSTART_ID") or os.environ.get("XDG_CURRENT_DESKTOP"))
    sessions = sessions_for_apply(de, from_autostart=from_autostart)
    print(f"Applying to DE={de} sessions={len(sessions)} dry_run={args.dry_run}")
    fn = APPLY[de]
    rc = 0
    for sess in sessions:
        try:
            fn(path, sess, args.dry_run)
        except Exception as exc:
            print(f"dave-bg-info: apply error: {exc}", file=sys.stderr)
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
