"""TV power actions and initial query operations for VIDAA Smart TV."""

from __future__ import annotations

import asyncio
import functools
import logging
import time

from ..const import DEFAULT_WOL_TIMEOUT
from ..protocol._types import _ClientAttrBase
from ..protocol.pairing import STATIC_AUTH_PROFILES

POWER_TOGGLE_COOLDOWN: float = 2.0
STANDBY_WAKE_SETTLE_DELAY: float = 0.3

_LOGGER = logging.getLogger(__name__)


async def async_query_initial_state(client: _ClientAttrBase, min_interval: float = 3.0) -> None:
    """Queries initial state, volume, source list, app list, and settings from TV asynchronously."""
    if not (client.connected and client.mqtt_client):
        return

    now = time.time()
    last_time = getattr(client, "_last_initial_query_time", 0.0)
    if now - last_time < min_interval:
        _LOGGER.debug(
            "[%s] Suppressing duplicate query_initial_state call (%.2fs since last query)",
            getattr(client, "ip", "unknown"),
            now - last_time,
        )
        return
    client._last_initial_query_time = now

    topics = [
        f"{client.topics.ui}actions/capability",
        f"{client.topics.platform}actions/getvolume",
        f"{client.topics.ui}actions/sourcelist",
        f"{client.topics.ui}actions/applist",
        f"{client.topics.platform}actions/getdeviceinfo",
        f"{client.topics.platform}actions/gettvinfo",
    ]
    if str(getattr(client, "auth_profile", "") or "").lower() in STATIC_AUTH_PROFILES:
        # Legacy/static firmware (e.g. MSD6886) does not push ui_service/state
        # updates until gettvstate is queried once on the session (#87). Keep this
        # gated to legacy/static profiles so modern/dynamic TVs never trigger an
        # unwanted on-screen pairing PIN prompt on reconnect (v2.10.6).
        topics.append(f"{client.topics.ui}actions/gettvstate")
    for topic in topics:
        await client.async_publish(topic, "")
        await asyncio.sleep(0.05)


def _resolve_mac_targets(client: _ClientAttrBase, mac_targets: list[str] | None) -> list[str]:
    """Return Wake-on-LAN MAC targets from explicit override or client defaults."""
    if mac_targets is not None:
        return [m for m in mac_targets if m]
    targets: list[str] = []
    mac = getattr(client, "mac", None)
    if isinstance(mac, str) and mac:
        targets.append(mac)
    sec_mac = getattr(client, "secondary_mac", None)
    if isinstance(sec_mac, str) and sec_mac and sec_mac not in targets:
        targets.append(sec_mac)
    return targets


def _is_confirmed_standby(client: _ClientAttrBase) -> bool:
    """Return True if a standby telemetry packet arrived during the current MQTT session."""
    conn_time = getattr(client, "_connected_time", 0.0)
    last_standby = getattr(client, "_last_standby_time", 0.0)
    return (
        isinstance(last_standby, (int, float)) and isinstance(conn_time, (int, float)) and last_standby >= conn_time > 0
    )


async def async_turn_on_tv(
    client: _ClientAttrBase,
    mac_targets: list[str] | None = None,
    timeout: float = DEFAULT_WOL_TIMEOUT,
    settle_delay: float = STANDBY_WAKE_SETTLE_DELAY,
) -> bool:
    """Powers on or wakes the TV safely and idempotently asynchronously."""
    if client.connected and client.is_on:
        client.is_on = True
        _LOGGER.debug(
            "[%s] TV already connected and running. Skipping KEY_POWER to prevent powering down",
            getattr(client, "ip", "unknown"),
        )
        return True

    targets = _resolve_mac_targets(client, mac_targets)

    if client.connected:
        now = time.time()
        last_wake = getattr(client, "_last_wake_time", 0.0)
        if isinstance(last_wake, (int, float)) and now - last_wake < 3.0:
            client.is_on = True
            _LOGGER.debug(
                "[%s] TV waking broadcast arrived recently (%.2fs ago). Skipping KEY_POWER to prevent inverting power",
                getattr(client, "ip", "unknown"),
                now - last_wake,
            )
            return True

        last_toggle = getattr(client, "_last_power_toggle_time", 0.0)
        if isinstance(last_toggle, (int, float)) and now - last_toggle < POWER_TOGGLE_COOLDOWN:
            client.is_on = True
            _LOGGER.debug(
                "[%s] Suppressing duplicate KEY_POWER toggle within %.1fs cooldown",
                getattr(client, "ip", "unknown"),
                POWER_TOGGLE_COOLDOWN,
            )
            return True

        if settle_delay > 0:
            await asyncio.sleep(settle_delay)

        now_after = time.time()
        lw_check = getattr(client, "_last_wake_time", 0.0)
        recent_wake = isinstance(lw_check, (int, float)) and (now_after - lw_check < 3.0)
        if client.is_on or recent_wake:
            client.is_on = True
            _LOGGER.debug(
                "[%s] TV waking broadcast arrived during settle window. Skipping KEY_POWER",
                getattr(client, "ip", "unknown"),
            )
            return True

        last_toggle_after = getattr(client, "_last_power_toggle_time", 0.0)
        if isinstance(last_toggle_after, (int, float)) and now_after - last_toggle_after < POWER_TOGGLE_COOLDOWN:
            client.is_on = True
            _LOGGER.debug(
                "[%s] Suppressing duplicate KEY_POWER toggle within %.1fs cooldown",
                getattr(client, "ip", "unknown"),
                POWER_TOGGLE_COOLDOWN,
            )
            return True

        _LOGGER.debug(
            "[%s] TV connected in standby/fake_sleep. Sending KEY_POWER to wake screen",
            getattr(client, "ip", "unknown"),
        )
        client._last_power_toggle_time = time.time()
        res = await client.async_send_key("KEY_POWER")
        if res is not False:
            client.is_on = True
            return True
        client._last_power_toggle_time = 0.0
        if client.connected:
            return False

    if targets:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(
            None, functools.partial(client.send_wake_on_lan, targets, ip=getattr(client, "ip", None))
        )

    _LOGGER.debug(
        "[%s] TV MQTT not connected. Attempting reconnect to check power state",
        getattr(client, "ip", "unknown"),
    )
    if hasattr(client, "nudge_reconnect"):
        client.nudge_reconnect()
    try:
        if hasattr(client, "async_ensure_connected"):
            await client.async_ensure_connected()
    except Exception as e:
        _LOGGER.debug("[%s] Reconnect check during turn on: %s", getattr(client, "ip", "unknown"), e)

    max_wait = max(1.0, timeout)
    deadline = time.monotonic() + max_wait
    while time.monotonic() < deadline:
        if bool(getattr(client, "connected", False)):
            # Wait for the TV's initial state broadcast (ui_service/state, gettvinfo)
            # before deciding whether KEY_POWER is needed, preventing a race where
            # a TV waking from deep sleep via WoL is toggled right back off.
            await asyncio.sleep(1.0)
            now = time.time()
            lw_check = getattr(client, "_last_wake_time", 0.0)
            recent_wake = isinstance(lw_check, (int, float)) and (now - lw_check < 3.0)
            if client.is_on or recent_wake:
                _LOGGER.debug(
                    "[%s] TV reconnected and is already awake. Skipping KEY_POWER to prevent powering down",
                    getattr(client, "ip", "unknown"),
                )
                client.is_on = True
                return True

            last_toggle = getattr(client, "_last_power_toggle_time", 0.0)
            if isinstance(last_toggle, (int, float)) and now - last_toggle < POWER_TOGGLE_COOLDOWN:
                _LOGGER.debug(
                    "[%s] Suppressing duplicate KEY_POWER toggle within %.1fs cooldown",
                    getattr(client, "ip", "unknown"),
                    POWER_TOGGLE_COOLDOWN,
                )
                client.is_on = True
                return True

            if _is_confirmed_standby(client):
                _LOGGER.debug(
                    "[%s] TV reconnected in standby/fake_sleep. Sending KEY_POWER to wake screen",
                    getattr(client, "ip", "unknown"),
                )
                client._last_power_toggle_time = time.time()
                res = await client.async_send_key("KEY_POWER")
                if res is not False:
                    client.is_on = True
                    return True
                break

            _LOGGER.debug(
                "[%s] TV reconnected after WoL/cold-boot. No standby signal received; skipping KEY_POWER to allow boot to complete",
                getattr(client, "ip", "unknown"),
            )
            client.is_on = True
            return True
        await asyncio.sleep(0.1)

    return bool(getattr(client, "connected", False) and getattr(client, "is_on", False))


async def async_turn_off_tv(client: _ClientAttrBase) -> bool:
    """Powers off the TV safely asynchronously."""
    if client.connected and client.is_on:
        res = await client.async_send_key("KEY_POWER")
        if res is not False:
            client.is_on = False
            client._last_standby_time = time.time()
            client._last_power_toggle_time = 0.0
            return True
        return False
    client.is_on = False
    client._last_standby_time = time.time()
    client._last_power_toggle_time = 0.0
    return True


class TvPowerActionsMixin(_ClientAttrBase):
    """Mixin providing TV power lifecycle and state query operations."""

    async def async_query_initial_state(self, min_interval: float = 3.0) -> None:
        """Queries initial state, volume, source list, app list, and settings asynchronously."""
        await async_query_initial_state(self, min_interval=min_interval)

    async def async_turn_on(
        self,
        mac_targets: list[str] | None = None,
        timeout: float = DEFAULT_WOL_TIMEOUT,
        settle_delay: float = STANDBY_WAKE_SETTLE_DELAY,
    ) -> bool:
        """Powers on or wakes the TV safely and idempotently asynchronously."""
        return await async_turn_on_tv(
            self,
            mac_targets=mac_targets,
            timeout=timeout,
            settle_delay=settle_delay,
        )

    async def async_turn_off(self) -> bool:
        """Powers off the TV safely asynchronously."""
        return await async_turn_off_tv(self)
