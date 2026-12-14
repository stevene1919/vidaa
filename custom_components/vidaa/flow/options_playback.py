"""Playback, sources, features, and remote options steps for VIDAA."""

from __future__ import annotations

from typing import Any, cast

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector

from ..const import (
    CONF_CHANNEL_PRESETS,
    CONF_ENABLE_APP_ICONS,
    CONF_ENABLE_AUDIO_ONLY,
    CONF_ENABLE_CEC_NAMES,
    CONF_ENABLE_MEDIA_CONTROLS,
    CONF_ENABLE_PICTURE_CONTROLS,
    CONF_ENABLE_SOUND_CONTROLS,
    CONF_INCLUDE_APPS_IN_SOURCES,
    CONF_KEY_DELAY,
    CONF_KEY_REPEAT,
    CONF_PLAYBACK_DEBOUNCE,
    CONF_SOURCES,
    DEFAULT_CHANNEL_PRESETS,
    DEFAULT_ENABLE_APP_ICONS,
    DEFAULT_ENABLE_AUDIO_ONLY,
    DEFAULT_ENABLE_CEC_NAMES,
    DEFAULT_ENABLE_MEDIA_CONTROLS,
    DEFAULT_ENABLE_PICTURE_CONTROLS,
    DEFAULT_ENABLE_SOUND_CONTROLS,
    DEFAULT_INCLUDE_APPS_IN_SOURCES,
    DEFAULT_KEY_DELAY,
    DEFAULT_KEY_REPEAT,
    DEFAULT_PLAYBACK_DEBOUNCE,
)
from ..tv.channels import format_channel_presets_text, parse_channel_presets
from ._types import _OptionsFlowBase


class OptionsPlaybackMixin(_OptionsFlowBase):
    """Mixin for playback, sources, features, and remote timing options."""

    async def async_step_playback_sources(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Media player playback, apps/sources catalog, and CEC settings."""
        if user_input is not None:
            if CONF_CHANNEL_PRESETS in user_input:
                user_input[CONF_CHANNEL_PRESETS] = format_channel_presets_text(
                    parse_channel_presets(user_input.get(CONF_CHANNEL_PRESETS))
                )
            updated_options = {**self.config_entry.options, **user_input}
            return self.async_create_entry(title="", data=updated_options)

        options = self.config_entry.options

        client = (
            getattr(self.config_entry.runtime_data, "client", None)
            if hasattr(self.config_entry, "runtime_data")
            else None
        )
        discovered_sources: list[str] = []
        if client:
            sources_dict = getattr(client, "source_dict", {}) or {}
            apps_dict = getattr(client, "app_dict", {}) or {}
            from ..tv.media import build_media_player_source_list

            discovered_sources = build_media_player_source_list(
                source_dict=sources_dict,
                app_dict=apps_dict,
                enable_cec=options.get(CONF_ENABLE_CEC_NAMES, DEFAULT_ENABLE_CEC_NAMES),
                include_apps=True,
            )

        schema_dict: dict[Any, Any] = {
            vol.Optional(
                CONF_INCLUDE_APPS_IN_SOURCES,
                default=options.get(
                    CONF_INCLUDE_APPS_IN_SOURCES,
                    DEFAULT_INCLUDE_APPS_IN_SOURCES,
                ),
            ): bool,
        }

        if discovered_sources:
            selected_sources = options.get(CONF_SOURCES)
            if not selected_sources:
                selected_sources = discovered_sources
            schema_dict[
                vol.Optional(
                    CONF_SOURCES,
                    default=selected_sources,
                )
            ] = selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=discovered_sources,
                    multiple=True,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            )

        schema_dict.update(
            {
                vol.Optional(
                    CONF_ENABLE_MEDIA_CONTROLS,
                    default=options.get(CONF_ENABLE_MEDIA_CONTROLS, DEFAULT_ENABLE_MEDIA_CONTROLS),
                ): bool,
                vol.Optional(
                    CONF_ENABLE_CEC_NAMES,
                    default=options.get(CONF_ENABLE_CEC_NAMES, DEFAULT_ENABLE_CEC_NAMES),
                ): bool,
                vol.Optional(
                    CONF_ENABLE_APP_ICONS,
                    default=options.get(CONF_ENABLE_APP_ICONS, DEFAULT_ENABLE_APP_ICONS),
                ): bool,
                vol.Optional(
                    CONF_PLAYBACK_DEBOUNCE,
                    default=options.get(CONF_PLAYBACK_DEBOUNCE, DEFAULT_PLAYBACK_DEBOUNCE),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0.0,
                        max=5.0,
                        step=0.05,
                        unit_of_measurement="s",
                        mode=selector.NumberSelectorMode.SLIDER,
                    )
                ),
                vol.Optional(
                    CONF_CHANNEL_PRESETS,
                    default=format_channel_presets_text(options.get(CONF_CHANNEL_PRESETS, DEFAULT_CHANNEL_PRESETS)),
                ): selector.TextSelector(selector.TextSelectorConfig(multiline=True)),
            }
        )

        return self.async_show_form(
            step_id="playback_sources",
            data_schema=cast(Any, vol.Schema(schema_dict)),
        )

    async def async_step_features_remote(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Entities, device features, and remote timing controls."""
        if user_input is not None:
            if CONF_KEY_REPEAT in user_input:
                try:
                    user_input[CONF_KEY_REPEAT] = round(float(user_input[CONF_KEY_REPEAT]))
                except (ValueError, TypeError):
                    user_input[CONF_KEY_REPEAT] = DEFAULT_KEY_REPEAT
            updated_options = {**self.config_entry.options, **user_input}
            return self.async_create_entry(title="", data=updated_options)

        options = self.config_entry.options

        return self.async_show_form(
            step_id="features_remote",
            data_schema=cast(
                Any,
                vol.Schema(
                    {
                        vol.Optional(
                            CONF_ENABLE_PICTURE_CONTROLS,
                            default=options.get(CONF_ENABLE_PICTURE_CONTROLS, DEFAULT_ENABLE_PICTURE_CONTROLS),
                        ): bool,
                        vol.Optional(
                            CONF_ENABLE_SOUND_CONTROLS,
                            default=options.get(CONF_ENABLE_SOUND_CONTROLS, DEFAULT_ENABLE_SOUND_CONTROLS),
                        ): bool,
                        vol.Optional(
                            CONF_ENABLE_AUDIO_ONLY,
                            default=options.get(CONF_ENABLE_AUDIO_ONLY, DEFAULT_ENABLE_AUDIO_ONLY),
                        ): bool,
                        vol.Optional(
                            CONF_KEY_DELAY,
                            default=options.get(CONF_KEY_DELAY, DEFAULT_KEY_DELAY),
                        ): selector.NumberSelector(
                            selector.NumberSelectorConfig(
                                min=0.05,
                                max=2.0,
                                step=0.05,
                                unit_of_measurement="s",
                                mode=selector.NumberSelectorMode.SLIDER,
                            )
                        ),
                        vol.Optional(
                            CONF_KEY_REPEAT,
                            default=int(options.get(CONF_KEY_REPEAT, DEFAULT_KEY_REPEAT)),
                        ): selector.NumberSelector(
                            selector.NumberSelectorConfig(
                                min=1,
                                max=10,
                                step=1,
                                mode=selector.NumberSelectorMode.BOX,
                            )
                        ),
                    }
                ),
            ),
        )
