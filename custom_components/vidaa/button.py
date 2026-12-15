"""Diagnostic utility buttons for VIDAA Smart TV."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, NoReturn

from homeassistant import config_entries
from homeassistant.components import persistent_notification
from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .client import VidaaClient
from .const import (
    CONF_ENABLE_PICTURE_CONTROLS,
    CONF_ENABLE_SOUND_CONTROLS,
    DOMAIN,
)
from .entity import VidaaEntity
from .helpers import check_client_command_readiness

if TYPE_CHECKING:
    from . import VidaaConfigEntry

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VidaaConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up VIDAA buttons based on a config entry."""
    client: VidaaClient = entry.runtime_data.client

    entities: list[ButtonEntity] = [
        VidaaForceReconnectButton(client, entry),
        VidaaSyncClockButton(client, entry),
        VidaaProbeCapabilitiesButton(client, entry),
        VidaaTriggerReauthButton(client, entry),
    ]

    async_add_entities(entities)


class VidaaBaseButton(VidaaEntity, ButtonEntity):
    """Base button for VIDAA Smart TV."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def _notification_device_name(self) -> str:
        return str(
            getattr(self._entry, "title", None)
            or getattr(self._client, "device_name", None)
            or getattr(self._client, "name", None)
            or "VIDAA TV"
        )


class VidaaForceReconnectButton(VidaaBaseButton):
    """Button to force reconnect the MQTT client."""

    _attr_translation_key = "force_reconnect"

    def __init__(self, client: VidaaClient, entry: VidaaConfigEntry) -> None:
        super().__init__(client, entry)
        self._attr_unique_id = f"{self._entry_id}_force_reconnect"

    def _raise_auth_required(self) -> NoReturn:
        raise HomeAssistantError(
            "Authentication required: Re-pair TV in Settings > Integrations.",
            translation_domain=DOMAIN,
            translation_key="auth_required",
        )

    def _raise_token_refresh_in_progress(self) -> NoReturn:
        raise HomeAssistantError(
            f"TV at {self._client.ip} rejected the session token; refreshing credentials in the background.",
            translation_domain=DOMAIN,
            translation_key="token_refresh_in_progress",
        )

    async def async_press(self) -> None:
        """Handle button press."""
        if getattr(self._client, "auth_failed", False) is True:
            self._raise_auth_required()
        _LOGGER.info("Manually forcing MQTT reconnection to TV at %s", self._client.ip)
        await self._client.async_disconnect()

        # Reset backoff counters so manual force reconnect attempts immediately
        if hasattr(self._client, "_token_manager"):
            self._client._token_manager.rejected_refresh_failures = 0
            self._client._token_manager.broker_rejection_failures = 0
            self._client._token_manager.last_refresh_attempt = 0.0
            self._client._token_manager.last_refresh_connect_rc = None
            self._client._token_manager.handling_auth_rejection = False

        try:
            await self._client.async_connect_and_run()
            # Wait briefly to confirm successful connection or surface immediate rejection
            for _ in range(30):
                if getattr(self._client, "connected", False) is True:
                    return
                if getattr(self._client, "auth_failed", False) is True:
                    self._raise_auth_required()
                token_mgr = getattr(self._client, "_token_manager", None)
                if (
                    token_mgr is not None
                    and getattr(token_mgr, "handling_auth_rejection", False) is not True
                    and getattr(token_mgr, "refreshing_token", False) is not True
                    and getattr(token_mgr, "broker_rejection_failures", 0) > 0
                ):
                    self._raise_token_refresh_in_progress()
                await asyncio.sleep(0.1)

            if getattr(self._client, "connected", False) is True:
                return
            if getattr(self._client, "auth_failed", False) is True:
                self._raise_auth_required()
            token_mgr = getattr(self._client, "_token_manager", None)
            if token_mgr is not None and (
                getattr(token_mgr, "handling_auth_rejection", False) is True
                or getattr(token_mgr, "refreshing_token", False) is True
                or getattr(token_mgr, "broker_rejection_failures", 0) > 0
            ):
                self._raise_token_refresh_in_progress()
            raise HomeAssistantError(
                f"Failed to reconnect to TV at {self._client.ip}: device unreachable",
                translation_domain=DOMAIN,
                translation_key="not_connected",
            )
        except HomeAssistantError:
            raise
        except Exception as err:
            if getattr(self._client, "auth_failed", False) is True:
                raise HomeAssistantError(
                    "Authentication required: Re-pair TV in Settings > Integrations.",
                    translation_domain=DOMAIN,
                    translation_key="auth_required",
                ) from err
            raise HomeAssistantError(
                f"Failed to reconnect to TV at {self._client.ip}: {err}",
                translation_domain=DOMAIN,
                translation_key="not_connected",
            ) from err


class VidaaSyncClockButton(VidaaBaseButton):
    """Button to query and verify the TV's UPnP clock time."""

    _attr_translation_key = "sync_clock"

    def __init__(self, client: VidaaClient, entry: VidaaConfigEntry) -> None:
        super().__init__(client, entry)
        self._attr_unique_id = f"{self._entry_id}_sync_clock"

    async def async_press(self) -> None:
        """Handle button press."""
        offset = await self._client.async_sync_clock(2.0, force=True)
        if offset is not None:
            _LOGGER.info(
                "[%s] Successfully synchronized TV clock (offset: %d s)",
                self._client.ip,
                offset,
            )
        else:
            raise HomeAssistantError(
                f"Could not fetch UPnP timestamp from TV at {self._client.ip}",
                translation_domain=DOMAIN,
                translation_key="send_key_failed",
                translation_placeholders={"key": "sync_clock", "error": "UPnP clock sync failed"},
            )


class VidaaProbeCapabilitiesButton(VidaaBaseButton):
    """Button to actively query and probe live TV picture and sound menu capabilities."""

    _attr_translation_key = "probe_capabilities"
    _attr_entity_registry_enabled_default = False

    def __init__(self, client: VidaaClient, entry: VidaaConfigEntry) -> None:
        super().__init__(client, entry)
        self._attr_unique_id = f"{self._entry_id}_probe_capabilities"

    @property
    def available(self) -> bool:
        """Return True when TV MQTT connection is active."""
        return super().available and bool(self._client and self._client.connected)

    async def async_added_to_hass(self) -> None:
        """Register connection callbacks when added."""
        self._client.register_connected_callback(self._handle_connection_change)
        self._client.register_disconnected_callback(self._handle_connection_change)
        self._client.register_auth_failed_callback(self._handle_connection_change)

    async def async_will_remove_from_hass(self) -> None:
        """Unregister connection callbacks."""
        self._client.unregister_connected_callback(self._handle_connection_change)
        self._client.unregister_disconnected_callback(self._handle_connection_change)
        self._client.unregister_auth_failed_callback(self._handle_connection_change)

    def _handle_connection_change(self, *args: object) -> None:
        self._schedule_ha_update()

    async def async_press(self) -> None:
        """Handle button press to probe capabilities."""
        check_client_command_readiness(self._client, require_on=True)

        _LOGGER.info("[%s] Probing TV picture and sound menu capabilities over MQTT...", self._client.ip)
        await self._client.async_get_picture_settings()
        await self._client.async_get_sound_settings()
        await asyncio.sleep(2.0)

        pic_supported = bool(self._client.picture_settings)
        sound_supported = bool(self._client.sound_settings)
        pic_count = len(self._client.picture_settings) if pic_supported else 0
        sound_count = len(self._client.sound_settings) if sound_supported else 0
        pic_status = f"Supported ({pic_count} items)" if pic_supported else "Unsupported (0 items)"
        sound_status = f"Supported ({sound_count} items)" if sound_supported else "Unsupported (0 items)"

        _LOGGER.info(
            "[%s] Capability probe complete: Picture Menu: %s (%d items), Sound Menu: %s (%d items)",
            self._client.ip,
            "Supported" if pic_supported else "Unsupported",
            pic_count,
            "Supported" if sound_supported else "Unsupported",
            sound_count,
        )

        if pic_supported or sound_supported:
            opts = self._entry.options
            new_options = {
                **opts,
                CONF_ENABLE_PICTURE_CONTROLS: pic_supported or opts.get(CONF_ENABLE_PICTURE_CONTROLS, False),
                CONF_ENABLE_SOUND_CONTROLS: sound_supported or opts.get(CONF_ENABLE_SOUND_CONTROLS, False),
            }
            options_changed = new_options != dict(opts)
            self.hass.config_entries.async_update_entry(self._entry, options=new_options)
            if options_changed and hasattr(config_entries, "OptionsFlowWithReload"):
                self.hass.config_entries.async_schedule_reload(self._entry.entry_id)
            summary = "Supported controls have been enabled automatically in the integration options."
        else:
            summary = "This TV did not report any picture or sound menu items over MQTT."

        device_name = self._notification_device_name()
        persistent_notification.async_create(
            self.hass,
            message=(
                f"Capability probe finished for **{device_name}** (`{self._client.ip}`):\n\n"
                f"- **Picture Menu:** {pic_status}\n"
                f"- **Sound Menu:** {sound_status}\n\n"
                f"{summary}"
            ),
            title=f"{device_name}: Capability Probe Complete",
            notification_id=f"vidaa_probe_{self._entry_id}",
        )


class VidaaTriggerReauthButton(VidaaBaseButton):
    """Button to manually initiate re-pairing and re-authentication with the TV."""

    _attr_translation_key = "trigger_reauth"

    def __init__(self, client: VidaaClient, entry: VidaaConfigEntry) -> None:
        super().__init__(client, entry)
        self._attr_unique_id = f"{self._entry_id}_trigger_reauth"

    async def async_press(self) -> None:
        """Handle button press to trigger re-authentication flow."""
        _LOGGER.info("[%s] Manually triggering re-pairing flow for TV", self._client.ip)
        if hasattr(self._client, "_dispatch_auth_failed"):
            self._client._dispatch_auth_failed()
        else:
            self._entry.async_start_reauth(self.hass)
        device_name = self._notification_device_name()
        persistent_notification.async_create(
            self.hass,
            message=(
                f"Re-authentication requested for **{device_name}** (`{self._client.ip}`).\n\n"
                f"Open [Settings > System > Repairs](/config/repairs) or "
                f"[Settings > Devices & Services](/config/integrations) and click **Re-authenticate** "
                f"to display the 4-digit PIN on your TV and complete pairing."
            ),
            title=f"{device_name}: Re-authentication Requested",
            notification_id=f"vidaa_reauth_{self._entry_id}",
        )


# Backwards-compatible aliases during migration
HisenseVidaaBaseButton = VidaaBaseButton
HisenseVidaaForceReconnectButton = VidaaForceReconnectButton
HisenseVidaaSyncClockButton = VidaaSyncClockButton
HisenseVidaaProbeCapabilitiesButton = VidaaProbeCapabilitiesButton
HisenseVidaaTriggerReauthButton = VidaaTriggerReauthButton
