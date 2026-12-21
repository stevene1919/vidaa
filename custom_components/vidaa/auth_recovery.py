"""Authentication recovery and Force Reconnect helpers for VIDAA Smart TV."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Mapping
from typing import Any

from homeassistant import config_entries
from homeassistant.components import persistent_notification
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


def clear_reauth_notices(hass: Any, entry_id: str) -> None:
    """Clear reauthentication repair issues, persistent notifications, and active reauth flows."""
    if hass is None:
        return
    with contextlib.suppress(Exception):
        ir.async_delete_issue(hass, DOMAIN, f"auth_token_invalidated_{entry_id}")
    with contextlib.suppress(Exception):
        persistent_notification.async_dismiss(hass, f"vidaa_reauth_{entry_id}")

    source_reauth = getattr(config_entries, "SOURCE_REAUTH", "reauth")
    flow_mgr = getattr(getattr(hass, "config_entries", None), "flow", None)
    progress_fn = getattr(flow_mgr, "async_progress_by_handler", None)
    abort_fn = getattr(flow_mgr, "async_abort", None)
    if callable(progress_fn) and callable(abort_fn):
        with contextlib.suppress(Exception):
            try:
                flows = progress_fn(DOMAIN, match_context={"entry_id": entry_id}, include_uninitialized=True)
            except TypeError:
                flows = progress_fn(DOMAIN)
            for flow in list(flows):
                ctx = flow.get("context") if isinstance(flow, Mapping) else None
                if not isinstance(ctx, Mapping):
                    continue
                if (
                    ctx.get("entry_id") == entry_id
                    and ctx.get("source") == source_reauth
                    and (flow_id := flow.get("flow_id"))
                ):
                    abort_fn(flow_id)


async def _restore_failed_auth_state(client: Any, token_mgr: Any) -> None:
    """Cancel background retries/sessions and restore auth_failed=True after failed recovery."""
    if token_mgr is not None and hasattr(token_mgr, "cancel_rejected_retry"):
        token_mgr.cancel_rejected_retry()
    with contextlib.suppress(Exception):
        await client.async_disconnect()
    client.auth_failed = True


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

    async def _raise_if_rejected(*, include_active_refresh: bool) -> None:
        if getattr(client, "auth_failed", False) is True:
            if was_auth_failed:
                await _restore_failed_auth_state(client, token_mgr)
            _raise_auth_required()
        if token_mgr is None:
            return
        handling = getattr(token_mgr, "handling_auth_rejection", False) is True
        refreshing = getattr(token_mgr, "refreshing_token", False) is True
        if include_active_refresh and (handling or refreshing):
            _raise_refresh_in_progress()
        if not handling and not refreshing and getattr(token_mgr, "broker_rejection_failures", 0) > 0:
            if was_auth_failed:
                await _restore_failed_auth_state(client, token_mgr)
                _raise_auth_required()
            _raise_refresh_in_progress()

    try:
        await client.async_connect_and_run()
        for _ in range(30):
            if getattr(client, "connected", False) is True:
                if was_auth_failed:
                    clear_reauth_notices(hass, entry_id)
                return
            await _raise_if_rejected(include_active_refresh=False)
            await asyncio.sleep(0.1)

        if getattr(client, "connected", False) is True:
            if was_auth_failed:
                clear_reauth_notices(hass, entry_id)
            return
        await _raise_if_rejected(include_active_refresh=True)
        if was_auth_failed:
            await _restore_failed_auth_state(client, token_mgr)
        raise HomeAssistantError(
            f"Failed to reconnect to TV at {client.ip}: device unreachable",
            translation_domain=DOMAIN,
            translation_key="not_connected",
        )
    except HomeAssistantError:
        raise
    except Exception as err:
        if was_auth_failed:
            await _restore_failed_auth_state(client, token_mgr)
        if getattr(client, "auth_failed", False) is True:
            _raise_auth_required(err)
        raise HomeAssistantError(
            f"Failed to reconnect to TV at {client.ip}: {err}",
            translation_domain=DOMAIN,
            translation_key="not_connected",
        ) from err


async def async_probe_discovery_auth_recovery(hass: Any, entry: Any, client: Any) -> None:
    """Silently probe token refresh on passive discovery when auth_failed is set."""
    if getattr(client, "connected", False) is True:
        return

    token_mgr = getattr(client, "_token_manager", None)
    refresh_lock = getattr(token_mgr, "refresh_lock", None) if token_mgr is not None else None
    claimed_refresh = False
    refresh_gen = 0

    if token_mgr is not None:
        if getattr(token_mgr, "refreshing_token", False) is True or (
            getattr(token_mgr, "handling_auth_rejection", False) is True
        ):
            return
        if refresh_lock is not None:
            async with refresh_lock:
                if getattr(token_mgr, "refreshing_token", False) is True or (
                    getattr(token_mgr, "handling_auth_rejection", False) is True
                ):
                    return
                token_mgr.refreshing_token = True
                refresh_gen = getattr(token_mgr, "_refresh_generation", 0) + 1
                token_mgr._refresh_generation = refresh_gen
                claimed_refresh = True
        else:
            token_mgr.refreshing_token = True
            refresh_gen = getattr(token_mgr, "_refresh_generation", 0) + 1
            token_mgr._refresh_generation = refresh_gen
            claimed_refresh = True

    refreshed = False
    try:
        with contextlib.suppress(Exception):
            refreshed = bool(await client.async_check_and_refresh_token(force=True))
    finally:
        if claimed_refresh and token_mgr is not None:
            if refresh_lock is not None:
                async with refresh_lock:
                    if getattr(token_mgr, "_refresh_generation", 0) == refresh_gen:
                        token_mgr.refreshing_token = False
            elif getattr(token_mgr, "_refresh_generation", 0) == refresh_gen:
                token_mgr.refreshing_token = False

    if not refreshed:
        return

    if getattr(client, "connected", False) is not True:
        try:
            await client.async_connect_and_run()
        except Exception:
            return

    client.auth_failed = False
    if token_mgr is not None:
        token_mgr.broker_rejection_failures = 0
        token_mgr.rejected_refresh_failures = 0
        token_mgr.last_refresh_connect_rc = None
    clear_reauth_notices(hass, entry.entry_id)
