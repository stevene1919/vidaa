"""Internal typing attribute bases for VIDAA config/options flow mixins."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant import config_entries

    from ..client import VidaaClient

    class _ConfigFlowBase(config_entries.ConfigFlow):
        pass

    class _OptionsFlowBase(config_entries.OptionsFlow):
        pass
else:

    class _ConfigFlowBase:
        pass

    class _OptionsFlowBase:
        pass


class _FlowAttrBase(_ConfigFlowBase):
    """Base providing TYPE_CHECKING-only attribute and method declarations for config flow mixins."""

    if TYPE_CHECKING:
        ip_address: str | None
        mac_address: str | None
        secondary_mac_address: str | None
        auth_profile: str
        certfile: str | None
        keyfile: str | None
        use_ssl: bool
        client: VidaaClient | None
        discovered_title: str | None
        model: str | None
        manufacturer: str | None
        brand: str
        brand_profile: str
        sw_version: str | None
        _reauth_entry: config_entries.ConfigEntry[Any] | None
        _reauth_reason: str
        _pairing_error: str | None
        _upload_error: str | None
        _uploaded_cert_paths: tuple[str, str] | None
        _remove_task: asyncio.Task[Any] | None

        async def async_step_auth(
            self, user_input: dict[str, Any] | None = None
        ) -> config_entries.ConfigFlowResult: ...
        async def async_step_upload(
            self, user_input: dict[str, Any] | None = None
        ) -> config_entries.ConfigFlowResult: ...
        async def async_step_certs(
            self, user_input: dict[str, Any] | None = None
        ) -> config_entries.ConfigFlowResult: ...
        async def async_step_options(
            self, user_input: dict[str, Any] | None = None
        ) -> config_entries.ConfigFlowResult: ...
        async def async_step_discovery_confirm(
            self, user_input: dict[str, Any] | None = None
        ) -> config_entries.ConfigFlowResult: ...
        async def async_step_reauth_confirm(
            self, user_input: dict[str, Any] | None = None
        ) -> config_entries.ConfigFlowResult: ...
        async def _async_resolve_ssl_certs(self) -> bool: ...
        async def _async_init_client_and_auth(
            self, is_reauth: bool = False, reauth_reason: str = "reauth_successful"
        ) -> config_entries.ConfigFlowResult: ...
        async def _async_static_pairing_step(
            self, is_reauth: bool, reauth_reason: str
        ) -> config_entries.ConfigFlowResult: ...
        async def _async_finish_reauth(self, reason: str = "reauth_successful") -> config_entries.ConfigFlowResult: ...
        async def _async_discover_device_name(self) -> None: ...
        async def _async_probe_device_capabilities(self) -> None: ...
        async def _async_disconnect_existing_client(self) -> None: ...
        def _get_client_auth_data(self) -> dict[str, Any]: ...
        def _cleanup_installed_certs(self) -> None: ...
        async def _run_executor(self, func: Any, *args: Any) -> Any: ...
        def _async_mac_is_configured_elsewhere(self) -> bool: ...
        async def _async_wake_tv_for_pairing(self) -> bool: ...
        async def _async_port_open(self, ip: str, port: int, timeout: float = 1.0) -> bool: ...


class _OptionsAttrBase(_OptionsFlowBase):
    """Base providing TYPE_CHECKING-only attribute and method declarations for options flow mixins."""
