"""Reconfigure flow step mixin for VIDAA Smart TV."""

from __future__ import annotations

import logging
import sys
from collections.abc import Mapping
from typing import Any, cast

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.data_entry_flow import AbortFlow

from ..const import (
    AUTH_PROFILE_SELECTOR,
    BRAND_SELECTOR,
    CONF_AUTH_PROFILE,
    CONF_BRAND,
    CONF_CERTFILE,
    CONF_IP_ADDRESS,
    CONF_KEYFILE,
    CONF_MAC_ADDRESS,
    CONF_SECONDARY_MAC_ADDRESS,
    CONF_USE_SSL,
    DEFAULT_AUTH_PROFILE,
    DEFAULT_BRAND_OPTION,
    DEFAULT_USE_SSL,
)
from ._types import _FlowAttrBase
from .helpers import async_resolve_mac, normalize_ip_address

_LOGGER = logging.getLogger(__name__)


class ReconfigureFlowMixin(_FlowAttrBase):
    """Mixin providing the reconfigure flow step."""

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        """Handle reconfigure initiated from 3-dots menu in HA UI."""
        self._reauth_entry = self._get_reconfigure_entry()
        self._reauth_reason = "reconfigure_successful"
        errors: dict[str, str] = {}
        entry = self._reauth_entry
        current_data = dict(entry.data) if entry and isinstance(getattr(entry, "data", None), Mapping) else {}
        current_options = dict(entry.options) if entry and isinstance(getattr(entry, "options", None), Mapping) else {}
        self.brand = current_options.get(CONF_BRAND, current_data.get(CONF_BRAND, DEFAULT_BRAND_OPTION))
        self.use_ssl = current_options.get(CONF_USE_SSL, current_data.get(CONF_USE_SSL, DEFAULT_USE_SSL))
        self.certfile = current_options.get(CONF_CERTFILE, current_data.get(CONF_CERTFILE))
        self.keyfile = current_options.get(CONF_KEYFILE, current_data.get(CONF_KEYFILE))
        default_ip = current_data.get(CONF_IP_ADDRESS, "")
        default_profile = current_options.get(
            CONF_AUTH_PROFILE, current_data.get(CONF_AUTH_PROFILE, DEFAULT_AUTH_PROFILE)
        )
        default_brand = self.brand

        if user_input is not None:
            normalized_ip = normalize_ip_address(user_input.get(CONF_IP_ADDRESS))
            if not normalized_ip:
                errors[CONF_IP_ADDRESS] = "invalid_ip"
            else:
                self.ip_address = normalized_ip
                self.auth_profile = user_input.get(CONF_AUTH_PROFILE, DEFAULT_AUTH_PROFILE)
                self.brand = user_input.get(CONF_BRAND, default_brand)
                # [F7-leg6]: the entry may be repointed at a different TV, so the MAC
                # must be resolved for the *new* IP before the target is re-paired.
                reauth_mod = sys.modules.get("custom_components.vidaa.flow.reauth")
                fn_resolve = getattr(reauth_mod, "async_resolve_mac", async_resolve_mac)
                self.mac_address = await fn_resolve(self.hass, self.ip_address)
                if not self.mac_address and self.ip_address == current_data.get(CONF_IP_ADDRESS):
                    self.mac_address = current_data.get(CONF_MAC_ADDRESS)

                # [F7-leg6]: only the entry being reconfigured may keep this MAC or IP.
                if self._async_mac_is_configured_elsewhere():
                    return self.async_abort(reason="already_configured")

                if self.mac_address and entry is not None:
                    entry_uid = getattr(entry, "unique_id", None)
                    sec_mac = current_data.get(CONF_SECONDARY_MAC_ADDRESS)
                    uid_clean = str(entry_uid or "").replace(":", "").replace("-", "")
                    if (
                        len(uid_clean) == 12
                        and all(c in "0123456789abcdefABCDEF" for c in uid_clean)
                        and self.mac_address.lower() not in {str(entry_uid).lower(), str(sec_mac or "").lower()}
                    ):
                        await self.async_set_unique_id(self.mac_address)
                        self._abort_if_unique_id_mismatch(reason="unique_id_mismatch")

                if not self.mac_address:
                    self.mac_address = current_data.get(CONF_MAC_ADDRESS)

                if self.auth_profile in ("legacy", "static"):
                    has_certs = await self._async_resolve_ssl_certs()
                    if not has_certs:
                        self.certfile = None
                        self.keyfile = None
                elif not await self._async_resolve_ssl_certs():
                    return await self.async_step_upload()

                try:
                    return await self._async_init_client_and_auth(
                        is_reauth=True, reauth_reason="reconfigure_successful"
                    )
                except AbortFlow:
                    raise
                except Exception as e:
                    _LOGGER.warning("[%s] Failed to initiate reconfigure pairing: %s", self.ip_address, e)
                    errors["base"] = "cannot_connect"

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=cast(
                Any,
                vol.Schema(
                    {
                        vol.Required(CONF_IP_ADDRESS, default=default_ip): str,
                        vol.Optional(CONF_AUTH_PROFILE, default=default_profile): AUTH_PROFILE_SELECTOR,
                        vol.Optional(CONF_BRAND, default=default_brand): BRAND_SELECTOR,
                    }
                ),
            ),
            errors=errors,
        )
