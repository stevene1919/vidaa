"""Helper functions for VIDAA Smart TV."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Mapping
from typing import Any, cast

from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.helpers.device_registry import DeviceEntry
from homeassistant.helpers.trigger import PluggableAction

from .const import (
    CONF_ENABLE_WOL,
    CONF_MAC_ADDRESS,
    CONF_SECONDARY_MAC_ADDRESS,
    DEFAULT_ENABLE_WOL,
    DEFAULT_WOL_TIMEOUT,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


@callback
def check_client_command_readiness(client: Any, *, require_on: bool = False) -> None:
    """Validate client readiness before executing an action.

    Raises HomeAssistantError with translation_key='auth_required' if authentication failed.
    Raises HomeAssistantError with translation_key='not_connected' if client is disconnected.
    Raises HomeAssistantError with translation_key='device_off' if require_on is True and TV is off.
    """
    if getattr(client, "auth_failed", False) is True:
        raise HomeAssistantError(
            "Authentication required: Re-pair TV in Settings > Integrations.",
            translation_domain=DOMAIN,
            translation_key="auth_required",
        )
    if client is None or getattr(client, "connected", True) is False:
        raise HomeAssistantError(
            "TV offline: Device unreachable.",
            translation_domain=DOMAIN,
            translation_key="not_connected",
        )
    if require_on and getattr(client, "is_on", True) is False:
        raise HomeAssistantError(
            "Cannot perform action: TV is currently turned off.",
            translation_domain=DOMAIN,
            translation_key="device_off",
        )


async def async_ensure_tv_on(
    client: Any,
    *,
    turn_on_coro: Any = None,
    timeout: float = DEFAULT_WOL_TIMEOUT,
    action_description: str | None = None,
) -> None:
    """Ensure the TV is powered on and connected before executing an action.

    If the TV is off, triggers power-on and awaits wake state before proceeding.
    Raises HomeAssistantError if power-on fails or TV does not wake up.
    """
    if getattr(client, "auth_failed", False) is True:
        raise HomeAssistantError(
            "Authentication required: Re-pair TV in Settings > Integrations.",
            translation_domain=DOMAIN,
            translation_key="auth_required",
        )

    if getattr(client, "is_on", True) is False:
        if turn_on_coro is not None:
            res = turn_on_coro() if callable(turn_on_coro) else turn_on_coro
            if asyncio.iscoroutine(res):
                await res
        elif hasattr(client, "async_turn_on"):
            await client.async_turn_on()

        wait_fn = getattr(client, "async_wait_until_awake", None)
        if wait_fn is not None and callable(wait_fn):
            res = wait_fn(timeout=timeout)
            awake = await res if (asyncio.iscoroutine(res) or isinstance(res, asyncio.Future)) else bool(res)
            if not awake:
                desc = f" before {action_description}" if action_description else ""
                raise HomeAssistantError(
                    f"Failed to power on TV{desc}: TV did not wake up",
                    translation_domain=DOMAIN,
                    translation_key="turn_on_failed",
                )
        await asyncio.sleep(0.5)

    check_client_command_readiness(client, require_on=True)


def resolve_wol_mac_targets(
    entry: Any,
    *,
    fallback_mac: str | None = None,
    client: Any = None,
) -> list[str]:
    """Return deduplicated Wake-on-LAN MAC targets for an entry, or [] when disabled."""
    options = getattr(entry, "options", None) if entry is not None else None
    options_dict = options if isinstance(options, Mapping) else {}
    if not options_dict.get(CONF_ENABLE_WOL, DEFAULT_ENABLE_WOL):
        return []

    data = getattr(entry, "data", None) if entry is not None else None
    data_dict = data if isinstance(data, Mapping) else {}

    client_mac = getattr(client, "mac", None) if client is not None else None
    client_sec_mac = getattr(client, "secondary_mac", None) if client is not None else None

    primary = fallback_mac or data_dict.get(CONF_MAC_ADDRESS) or (client_mac if isinstance(client_mac, str) else None)
    secondary = (
        options_dict.get(CONF_SECONDARY_MAC_ADDRESS)
        or data_dict.get(CONF_SECONDARY_MAC_ADDRESS)
        or (client_sec_mac if isinstance(client_sec_mac, str) else None)
    )

    targets: list[str] = []
    for candidate in (primary, secondary):
        if isinstance(candidate, str) and candidate and candidate not in targets:
            targets.append(candidate)
    return targets


async def async_turn_on_entry(
    hass: HomeAssistant | None,
    entry: Any,
    client: Any,
    *,
    fallback_mac: str | None = None,
    context: Any = None,
) -> None:
    """Turn on a TV entry via custom Turn On trigger or client Wake-on-LAN/power."""
    if getattr(client, "auth_failed", False) is True:
        raise HomeAssistantError(
            "Authentication required: Re-pair TV in Settings > Integrations.",
            translation_domain=DOMAIN,
            translation_key="auth_required",
        )

    runtime_data = getattr(entry, "runtime_data", None) if entry is not None else None
    turn_on_action = getattr(runtime_data, "turn_on", None) if runtime_data is not None else None
    if hass is not None and isinstance(turn_on_action, PluggableAction) and bool(turn_on_action):
        await turn_on_action.async_run(hass, context)
        return

    mac_targets = resolve_wol_mac_targets(entry, fallback_mac=fallback_mac, client=client)
    success = await client.async_turn_on(mac_targets)
    if success is False:
        raise HomeAssistantError(
            "Failed to turn on TV: it did not wake up.",
            translation_domain=DOMAIN,
            translation_key="turn_on_failed",
        )


def _clear_reauth_notices(hass: Any, entry_id: str) -> None:
    """Clear any persistent reauthentication repair issue or notification."""
    if hass is None:
        return
    with contextlib.suppress(Exception):
        ir.async_delete_issue(hass, DOMAIN, f"auth_token_invalidated_{entry_id}")
    with contextlib.suppress(Exception):
        persistent_notification.async_dismiss(hass, f"vidaa_reauth_{entry_id}")


async def async_force_reconnect_client(hass: Any, entry_id: str, client: Any) -> None:
    """Force an MQTT reconnection attempt, including recovery when auth_failed is set."""
    was_auth_failed = getattr(client, "auth_failed", False) is True
    if was_auth_failed:
        client.auth_failed = False

    _LOGGER.info("Manually forcing MQTT reconnection to TV at %s", client.ip)
    await client.async_disconnect()

    token_mgr = getattr(client, "_token_manager", None)
    if token_mgr is not None:
        token_mgr.rejected_refresh_failures = 0
        token_mgr.broker_rejection_failures = 0
        token_mgr.last_refresh_attempt = 0.0
        token_mgr.last_refresh_connect_rc = None
        token_mgr.handling_auth_rejection = False

    def _raise_auth_required(cause: Exception | None = None) -> Any:
        err = HomeAssistantError(
            "Authentication required: Re-pair TV in Settings > Integrations.",
            translation_domain=DOMAIN,
            translation_key="auth_required",
        )
        if cause is not None:
            raise err from cause
        raise err

    def _raise_refresh_in_progress() -> Any:
        raise HomeAssistantError(
            f"TV at {client.ip} rejected the session token; refreshing credentials in the background.",
            translation_domain=DOMAIN,
            translation_key="token_refresh_in_progress",
        )

    def _raise_if_rejected(*, include_active_refresh: bool) -> None:
        if getattr(client, "auth_failed", False) is True:
            _raise_auth_required()
        if token_mgr is None:
            return
        handling = getattr(token_mgr, "handling_auth_rejection", False) is True
        refreshing = getattr(token_mgr, "refreshing_token", False) is True
        if include_active_refresh and (handling or refreshing):
            _raise_refresh_in_progress()
        if not handling and not refreshing and getattr(token_mgr, "broker_rejection_failures", 0) > 0:
            if was_auth_failed:
                client.auth_failed = True
                _raise_auth_required()
            _raise_refresh_in_progress()

    try:
        await client.async_connect_and_run()
        for _ in range(30):
            if getattr(client, "connected", False) is True:
                if was_auth_failed:
                    _clear_reauth_notices(hass, entry_id)
                return
            _raise_if_rejected(include_active_refresh=False)
            await asyncio.sleep(0.1)

        if getattr(client, "connected", False) is True:
            if was_auth_failed:
                _clear_reauth_notices(hass, entry_id)
            return
        _raise_if_rejected(include_active_refresh=True)
        if was_auth_failed:
            client.auth_failed = True
        raise HomeAssistantError(
            f"Failed to reconnect to TV at {client.ip}: device unreachable",
            translation_domain=DOMAIN,
            translation_key="not_connected",
        )
    except HomeAssistantError:
        raise
    except Exception as err:
        if was_auth_failed:
            client.auth_failed = True
        if getattr(client, "auth_failed", False) is True:
            _raise_auth_required(err)
        raise HomeAssistantError(
            f"Failed to reconnect to TV at {client.ip}: {err}",
            translation_domain=DOMAIN,
            translation_key="not_connected",
        ) from err


@callback
def async_get_device_entry_by_device_id(hass: HomeAssistant, device_id: str) -> DeviceEntry:
    """Get Device Entry from Device Registry by device ID.

    Raises ValueError if device ID is invalid.
    """
    device_reg = dr.async_get(hass)
    device: Any = device_reg.async_get(device_id) if hasattr(device_reg, "async_get") else None
    if device is None:
        raise ValueError(f"Device {device_id} is not a valid {DOMAIN} device.")

    return cast(DeviceEntry, device)


@callback
def async_get_device_id_from_entity_id(hass: HomeAssistant, entity_id: str) -> str:
    """Get device ID from an entity ID.

    Raises HomeAssistantError if entity or device ID is invalid.
    """
    ent_reg = er.async_get(hass)
    entity_entry = ent_reg.async_get(entity_id) if hasattr(ent_reg, "async_get") else None

    device_id = getattr(entity_entry, "device_id", None) if entity_entry is not None else None
    if (
        entity_entry is None
        or not isinstance(device_id, str)
        or not device_id
        or getattr(entity_entry, "platform", None) != DOMAIN
    ):
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="invalid_entity_id",
            translation_placeholders={"entity_id": entity_id},
        )

    return device_id
