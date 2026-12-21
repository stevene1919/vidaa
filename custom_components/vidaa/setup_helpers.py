"""Entry setup helpers for VIDAA Smart TV."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from .const import (
    CONF_ACCESS_TOKEN,
    CONF_ACCESS_TOKEN_DURATION,
    CONF_ACCESS_TOKEN_TIME,
    CONF_AUTH_PROFILE,
    CONF_BRAND,
    CONF_CLIENT_ID,
    CONF_IP_ADDRESS,
    CONF_PASSWORD,
    CONF_REFRESH_TOKEN,
    CONF_REFRESH_TOKEN_DURATION,
    CONF_REFRESH_TOKEN_TIME,
    CONF_SECONDARY_MAC_ADDRESS,
    CONF_USE_SSL,
    CONF_USERNAME,
    DEFAULT_BRAND,
    DEFAULT_BRAND_OPTION,
    DEFAULT_USE_SSL,
    DOMAIN,
)
from .lifecycle import async_ensure_entry_mac, async_resolve_entry_tls

if TYPE_CHECKING:
    from .client import VidaaClient

_LOGGER = logging.getLogger(__name__)


def update_entry_tokens(hass: Any, entry: Any, refreshed_client: VidaaClient) -> None:
    """Persist refreshed authentication tokens into the config entry."""
    hass.config_entries.async_update_entry(
        entry,
        data={
            **entry.data,
            CONF_ACCESS_TOKEN: refreshed_client.access_token,
            CONF_ACCESS_TOKEN_TIME: refreshed_client.access_token_time,
            CONF_ACCESS_TOKEN_DURATION: refreshed_client.access_token_duration,
            CONF_REFRESH_TOKEN: refreshed_client.refresh_token,
            CONF_REFRESH_TOKEN_TIME: refreshed_client.refresh_token_time,
            CONF_REFRESH_TOKEN_DURATION: refreshed_client.refresh_token_duration,
        },
    )


async def async_build_entry_client(
    hass: Any,
    entry: Any,
    *,
    client_cls: Any,
    session: Any,
    resolve_certificates_fn: Any,
    resolve_ca_certificate_fn: Any,
) -> tuple[VidaaClient, bool, str]:
    """Build and configure VidaaClient from a config entry, syncing resolved brand/ID."""
    data: Mapping[str, Any] = entry.data
    mac = await async_ensure_entry_mac(hass, entry)
    sec_mac = entry.options.get(CONF_SECONDARY_MAC_ADDRESS) or data.get(CONF_SECONDARY_MAC_ADDRESS)
    auth_profile = entry.options.get(CONF_AUTH_PROFILE, data.get(CONF_AUTH_PROFILE, "auto"))
    use_ssl = entry.options.get(CONF_USE_SSL, data.get(CONF_USE_SSL, DEFAULT_USE_SSL))
    use_ssl, certfile, keyfile, ca_cert = await async_resolve_entry_tls(
        hass,
        entry,
        auth_profile,
        use_ssl,
        resolve_certificates_fn=resolve_certificates_fn,
        resolve_ca_certificate_fn=resolve_ca_certificate_fn,
    )

    brand_pref = entry.options.get(CONF_BRAND, data.get(CONF_BRAND, DEFAULT_BRAND_OPTION))
    client_brand = (
        (data.get("resolved_brand") or data.get("detected_brand") or DEFAULT_BRAND)
        if brand_pref == "auto"
        else brand_pref
    )

    client: VidaaClient = client_cls(
        ip=data[CONF_IP_ADDRESS],
        mac=mac,
        secondary_mac=sec_mac,
        client_id=data.get(CONF_CLIENT_ID),
        username=data.get(CONF_USERNAME),
        password=data.get(CONF_PASSWORD),
        access_token=data.get(CONF_ACCESS_TOKEN),
        access_token_time=data.get(CONF_ACCESS_TOKEN_TIME),
        access_token_duration=data.get(CONF_ACCESS_TOKEN_DURATION),
        refresh_token=data.get(CONF_REFRESH_TOKEN),
        refresh_token_time=data.get(CONF_REFRESH_TOKEN_TIME),
        refresh_token_duration=data.get(CONF_REFRESH_TOKEN_DURATION),
        auth_profile=auth_profile,
        certfile=certfile,
        keyfile=keyfile,
        ca_cert=ca_cert,
        use_ssl=use_ssl,
        brand=client_brand,
        session=session,
    )
    client._loop = hass.loop

    brand_changed = (brand_pref != "auto" and client.brand != data.get(CONF_BRAND)) or (
        brand_pref == "auto" and client.brand != data.get("resolved_brand")
    )
    if client.client_id != data.get(CONF_CLIENT_ID) or brand_changed:
        new_data = {
            **data,
            CONF_CLIENT_ID: client.client_id,
            CONF_USERNAME: client.username,
            CONF_PASSWORD: client.password,
            CONF_ACCESS_TOKEN: client.access_token,
            CONF_REFRESH_TOKEN: client.refresh_token,
            "resolved_brand": client.brand,
        }
        if brand_pref != "auto":
            new_data[CONF_BRAND] = client.brand
        hass.config_entries.async_update_entry(entry, data=new_data)

    return client, use_ssl, auth_profile


def register_client_auth_callbacks(
    hass: Any,
    entry: Any,
    client: VidaaClient,
    issue_registry: Any,
) -> None:
    """Attach token refresh and auth-failed callbacks to VidaaClient."""
    client.register_token_refreshed_callback(lambda c: update_entry_tokens(hass, entry, c))

    def _handle_auth_failed(_failed_client: VidaaClient) -> None:
        issue_registry.async_delete_issue(hass, DOMAIN, f"auth_token_invalidated_{entry.entry_id}")
        entry.async_start_reauth(hass)

    client.register_auth_failed_callback(_handle_auth_failed)
