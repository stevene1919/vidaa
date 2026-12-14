"""Non-blocking network and clock-drift formatting utilities for VIDAA Smart TV."""

from __future__ import annotations

import contextlib
import os

__all__ = [
    "format_drift_human",
    "get_arp_mac",
]


def format_drift_human(offset: int) -> str:
    """Formats a clock drift offset in seconds into a human-readable duration."""
    if offset == 0:
        return "0s"
    abs_off = abs(offset)
    days, rem = divmod(abs_off, 86400)
    hours, rem = divmod(rem, 3600)
    mins, secs = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if mins:
        parts.append(f"{mins}m")
    if secs or not parts:
        parts.append(f"{secs}s")
    sign = "+" if offset > 0 else "-"
    return f"{sign}{' '.join(parts)}"


def get_arp_mac(ip: str) -> str | None:
    """Discovers hardware MAC address via getmac or Linux ARP table."""
    with contextlib.suppress(Exception):
        from getmac import get_mac_address

        mac = get_mac_address(ip=ip)
        if isinstance(mac, str) and mac:
            return mac.lower()

    with contextlib.suppress(Exception):
        if os.path.exists("/proc/net/arp"):
            with open("/proc/net/arp") as f:
                for line in f:
                    parts = line.split()
                    if len(parts) >= 4 and parts[0] == ip:
                        mac = parts[3]
                        if mac != "00:00:00:00:00:00":
                            return mac.lower()

    return None
