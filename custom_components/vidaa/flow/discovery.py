"""Auto-discovery flow mixin for VIDAA Smart TV (SSDP & Zeroconf)."""

from __future__ import annotations

import contextlib
import logging
import ssl
import time
from typing import TYPE_CHECKING, Any

from homeassistant import config_entries
from homeassistant.components import persistent_notification
from homeassistant.data_entry_flow import AbortFlow
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from ..const import CONF_IP_ADDRESS, DOMAIN
from ..protocol import DiscoveredTvInfo, parse_ssdp_discovery, parse_zeroconf_discovery
from ._types import _FlowAttrBase
from .helpers import async_resolve_mac
from .isolation import find_conflicting_entry

if TYPE_CHECKING:
    from homeassistant.helpers.service_info.ssdp import SsdpServiceInfo
    from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

_LOGGER = logging.getLogger(__name__)

DISCOVERY_AUTH_RECOVERY_COOLDOWN = 300.0


class DiscoveryFlowMixin(_FlowAttrBase):
    """Mixin for SSDP and Zeroconf device discovery steps."""

    def _find_existing_entry_for_recovery(self, unique_id: str | None) -> config_entries.ConfigEntry | None:
        """Find an existing config entry matching unique_id, IP, or MAC for passive recovery."""
        if not hasattr(self, "_async_current_entries"):
            return None
        entries = self._async_current_entries()
        if unique_id:
            for entry in entries:
                if getattr(entry, "unique_id", None) == unique_id:
                    return entry
        existing, _ = find_conflicting_entry(
            entries,
            ip_address=getattr(self, "ip_address", None),
            macs=(getattr(self, "mac_address", None), getattr(self, "secondary_mac_address", None)),
        )
        return existing

    def _maybe_trigger_discovery_recovery(self, existing: config_entries.ConfigEntry | None) -> None:
        """Nudge reconnect or run a silent token-refresh probe on passive SSDP/Zeroconf wake."""
        if existing is None:
            return
        rt_data = getattr(existing, "runtime_data", None)
        client = getattr(rt_data, "client", None) if rt_data else None
        if client is None or getattr(client, "connected", False) is True:
            return

        if getattr(client, "auth_failed", False) is not True:
            nudge_fn = getattr(client, "nudge_reconnect", None)
            if callable(nudge_fn):
                nudge_fn()
            return

        if not getattr(client, "refresh_token", None):
            return

        now = time.monotonic()
        last_attempt = getattr(client, "_last_discovery_recovery_attempt", None)
        if isinstance(last_attempt, (int, float)) and (now - last_attempt) < DISCOVERY_AUTH_RECOVERY_COOLDOWN:
            return
        client._last_discovery_recovery_attempt = now

        async def _async_probe_recovery() -> None:
            token_mgr = getattr(client, "_token_manager", None)
            if token_mgr is not None and (
                getattr(token_mgr, "refreshing_token", False) is True
                or getattr(token_mgr, "handling_auth_rejection", False) is True
            ):
                return
            refreshed = False
            with contextlib.suppress(Exception):
                refreshed = bool(await client.async_check_and_refresh_token(force=True))
            if not refreshed:
                return
            client.auth_failed = False
            if token_mgr is not None:
                token_mgr.broker_rejection_failures = 0
                token_mgr.rejected_refresh_failures = 0
                token_mgr.last_refresh_connect_rc = None
            hass = getattr(self, "hass", None)
            if hass is not None:
                with contextlib.suppress(Exception):
                    ir.async_delete_issue(hass, DOMAIN, f"auth_token_invalidated_{existing.entry_id}")
                with contextlib.suppress(Exception):
                    persistent_notification.async_dismiss(hass, f"vidaa_reauth_{existing.entry_id}")
            if getattr(client, "connected", False) is not True:
                with contextlib.suppress(Exception):
                    await client.async_connect_and_run()

        hass = getattr(self, "hass", None)
        if hass is not None and hasattr(hass, "async_create_background_task"):
            hass.async_create_background_task(
                _async_probe_recovery(),
                f"vidaa_discovery_recovery_{existing.entry_id}",
            )
        elif hasattr(client, "_spawn"):
            client._spawn(_async_probe_recovery())

    async def _async_handle_discovery(self, parsed: DiscoveredTvInfo | None) -> config_entries.ConfigFlowResult:
        """Handle common SSDP and Zeroconf device resolution and flow routing."""
        if not parsed or not parsed.host:
            return self.async_abort(reason="not_vidaa_tv" if parsed is None else "cannot_connect")

        self.ip_address = parsed.host
        self.discovered_title = parsed.title
        self.manufacturer = getattr(parsed, "manufacturer", None)
        self.model = getattr(parsed, "model", None)
        self.brand = getattr(parsed, "brand", "his") or "his"
        self.mac_address = parsed.mac_address
        self.secondary_mac_address = getattr(parsed, "secondary_mac_address", None)
        if not self.mac_address and parsed.host:
            self.mac_address = await async_resolve_mac(self.hass, parsed.host)

        unique_id = self.mac_address or parsed.unique_id
        if unique_id:
            await self.async_set_unique_id(unique_id)
            try:
                self._abort_if_unique_id_configured(updates={CONF_IP_ADDRESS: self.ip_address})
            except AbortFlow as err:
                if err.reason == "already_configured":
                    self._maybe_trigger_discovery_recovery(self._find_existing_entry_for_recovery(unique_id))
                raise

        if hasattr(self, "_async_current_entries"):
            existing, match_reason = find_conflicting_entry(
                self._async_current_entries(),
                ip_address=self.ip_address,
                macs=(self.mac_address, self.secondary_mac_address),
            )
            if existing is not None:
                if (
                    match_reason == "mac"
                    and self.ip_address
                    and getattr(existing, "data", {}).get(CONF_IP_ADDRESS) != self.ip_address
                    and hasattr(getattr(self, "hass", None), "config_entries")
                ):
                    self.hass.config_entries.async_update_entry(
                        existing,
                        data={**existing.data, CONF_IP_ADDRESS: self.ip_address},
                    )
                self._maybe_trigger_discovery_recovery(existing)
                return self.async_abort(reason="already_configured")

        return await self.async_step_discovery_confirm()

    async def async_step_ssdp(self, discovery_info: SsdpServiceInfo) -> config_entries.ConfigFlowResult:
        """Handle SSDP discovery."""
        parsed = await self.hass.async_add_executor_job(parse_ssdp_discovery, discovery_info)
        return await self._async_handle_discovery(parsed)

    async def async_step_zeroconf(self, discovery_info: ZeroconfServiceInfo) -> config_entries.ConfigFlowResult:
        """Handle Zeroconf / mDNS discovery."""
        parsed = await self.hass.async_add_executor_job(parse_zeroconf_discovery, discovery_info)
        return await self._async_handle_discovery(parsed)

    async def async_step_discovery_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Confirm discovery setup with user."""
        errors: dict[str, str] = {}
        if user_input is not None:
            has_certs = await self._async_resolve_ssl_certs()
            if not has_certs and self.ip_address and getattr(self, "auth_profile", "auto") == "auto":
                # Check if this TV supports legacy static auth without client certs
                try:
                    from ..client import VidaaClient

                    probe_client = VidaaClient(
                        self.ip_address,
                        self.mac_address,
                        auth_profile="legacy",
                        brand=self.brand,
                        use_ssl=True,
                        session=async_get_clientsession(self.hass) if self.hass else None,
                    )
                    probe = await probe_client.async_probe_auth_methods(1.5)
                    if probe.get("legacy_static", {}).get("supported"):
                        self.auth_profile = "legacy"
                        self.certfile = None
                        self.keyfile = None
                        self.use_ssl = True
                        has_certs = True
                except Exception as probe_err:
                    _LOGGER.debug("[%s] Discovery auth probe exception: %s", self.ip_address, probe_err)

            if has_certs:
                try:
                    return await self._async_init_client_and_auth()
                except AbortFlow:
                    # HA flow control (e.g. already_configured) must never be
                    # turned into cannot_connect.
                    raise
                except ssl.SSLError as e:
                    _LOGGER.warning("[%s] SSL handshake failed with existing certificates: %s", self.ip_address, e)
                    self.certfile = None
                    self.keyfile = None
                    self._upload_error = "invalid_ssl_cert"
                    return await self.async_step_upload()
                except Exception as e:
                    _LOGGER.warning(
                        "[%s] Failed to connect or initiate auth with TV: %s",
                        self.ip_address,
                        e,
                    )
                    errors["base"] = "cannot_connect"
            else:
                return await self.async_step_upload()

        return self.async_show_form(
            step_id="discovery_confirm",
            description_placeholders={
                "name": self.discovered_title or self.ip_address or "VIDAA TV",
                "ip_address": self.ip_address or "",
            },
            errors=errors,
        )
