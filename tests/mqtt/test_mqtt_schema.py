"""Unit tests for VIDAA MQTT schema, topic validation, and payload builders."""

from __future__ import annotations

from types import SimpleNamespace

from custom_components.vidaa.mqtt.schema import (
    INDIVIDUAL_STATE_KEYS,
    build_info_payload,
    build_state_payload,
    default_topic_prefix,
    format_scalar_value,
    slugify_tv_name,
    validate_topic_prefix,
)


def test_slugify_and_default_topic_prefix() -> None:
    """Slugify normalizes TV names and falls back cleanly."""
    assert slugify_tv_name("Living Room TV!") == "living_room_tv"
    assert slugify_tv_name("   ") == "tv"
    assert slugify_tv_name(None, fallback="abc") == "abc"
    assert default_topic_prefix("Bedroom Hisense TV", "entry_1") == "vidaa/bedroom_hisense_tv"
    assert default_topic_prefix("", "entry-123") == "vidaa/entry_123"


def test_validate_topic_prefix() -> None:
    """Topic validator strips slashes and rejects wildcards, spaces, and empty values."""
    assert validate_topic_prefix("  /vidaa/living_room_tv/  ") == "vidaa/living_room_tv"
    assert validate_topic_prefix("custom/tv1") == "custom/tv1"

    for invalid in (None, "", "   ", "///", "vidaa/+", "vidaa/#", "vidaa//tv", "vidaa/my tv", "vidaa/\ntv"):
        assert validate_topic_prefix(invalid) is None


def test_build_state_payload_and_format_scalar() -> None:
    """State payload captures normalized TV fields and formats scalars cleanly."""
    client = SimpleNamespace(
        is_on=True,
        state="on",
        volume=24,
        muted=False,
        current_source="HDMI 1",
        current_source_id="HDMI1",
        connected_device="Apple TV",
        current_app="YouTube",
        current_app_id="youtube",
        current_channel="ABC",
        channel_number="2",
        current_program="News",
        picture_mode="Cinema Day",
        sound_mode="Theatre",
        backlight=80,
        brightness=50,
        contrast=55,
        hdr_mode="HDR10",
        audio_format="Dolby Digital",
        audio_output_mode="ARC",
        sleep_timer=30,
        hotel_mode=False,
    )
    payload = build_state_payload(client)
    assert payload["power"] == "on"
    assert payload["volume"] == 24
    assert payload["muted"] is False
    assert payload["source"] == "HDMI 1"
    assert payload["app"] == "YouTube"
    assert payload["audio_output"] == "ARC"
    for key in INDIVIDUAL_STATE_KEYS:
        assert key in payload

    assert format_scalar_value(True) == "true"
    assert format_scalar_value(False) == "false"
    assert format_scalar_value(None) == ""
    assert format_scalar_value(42) == "42"

    # audio_output falls back to volume_type when audio_output_mode is unset
    fallback_client = SimpleNamespace(is_on=True, volume_type=1)
    assert build_state_payload(fallback_client)["audio_output"] == "ARC / eARC"
    fallback_client.volume_type = 0
    assert build_state_payload(fallback_client)["audio_output"] == "TV Speakers"


def test_build_info_payload_excludes_sensitive_fields() -> None:
    """Info payload exposes capabilities without leaking tokens, MACs, or client_id."""
    client = SimpleNamespace(
        device_name="Bedroom TV",
        manufacturer="Hisense",
        model_name="58A53FXVT",
        firmware_version="V1.2.3",
        brand="his",
        ip="192.168.50.12",
        access_token="secret_tok",
        refresh_token="secret_ref",
        password="secret_pw",
        client_id="secret_cid",
        mac="e8:51:77:ec:98:1c",
        sources=[
            {"sourcename": "HDMI 1"},
            {"sourceName": "HDMI 2"},
            {"sourcename": "HDMI 1"},
        ],
        apps=[
            {"appName": "YouTube"},
            {"name": "Netflix"},
            {"appName": "YouTube"},
        ],
    )
    entry = SimpleNamespace(title="Bedroom Hisense TV")
    info = build_info_payload(client, entry)

    assert info["name"] == "Bedroom Hisense TV"
    assert info["manufacturer"] == "Hisense"
    assert info["model"] == "58A53FXVT"
    assert info["firmware"] == "V1.2.3"
    assert info["sources"] == ["HDMI 1", "HDMI 2"]
    assert info["apps"] == ["YouTube", "Netflix"]

    for sensitive_key in ("access_token", "refresh_token", "password", "client_id", "mac"):
        assert sensitive_key not in info
