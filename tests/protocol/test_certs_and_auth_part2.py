"""Coverage tests for protocol/certs.py, protocol/cert_extract.py, protocol/auth.py, and migration.py."""

from __future__ import annotations

import datetime
import ssl
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiomqtt.exceptions import MqttConnectError
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import NameOID

from custom_components.vidaa.const import CONF_AUTH_PROFILE, CONF_USE_SSL, DOMAIN, LEGACY_DOMAIN
from custom_components.vidaa.migration import (
    _async_check_and_manage_legacy_repair,
    _check_and_manage_legacy_repair,
    async_migrate_entry,
)
from custom_components.vidaa.protocol.auth import (
    apply_mqtt_tls,
    async_perform_token_refresh,
    async_probe_tv_auth_methods,
    build_mqtt_ssl_context,
    extract_connect_rc,
    probe_tv_auth_methods,
    test_tv_ssl_connection as run_test_tv_ssl_connection,
)
from custom_components.vidaa.protocol.cert_extract import (
    extract_and_install_certs,
)
from custom_components.vidaa.protocol.certs import validate_ssl_certs
from tests.protocol.test_certs_and_auth import (
    _generate_self_signed,
)


@pytest.mark.anyio
async def test_protocol_auth_and_migration_coverage(tmp_path) -> None:
    """Cover protocol/auth.py and migration.py remaining branches."""
    # extract_connect_rc
    assert extract_connect_rc(SimpleNamespace(reason_code=SimpleNamespace(value=135))) == 135
    assert extract_connect_rc(SimpleNamespace(rc="bad")) == -1

    # build_mqtt_ssl_context & apply_mqtt_tls
    assert build_mqtt_ssl_context(use_ssl=False) is None
    _key, _cert, ca_path, key_path = _generate_self_signed(tmp_path, "rsa")
    ctx = build_mqtt_ssl_context(certfile=str(ca_path), keyfile=str(key_path), ca_cert=str(ca_path), verify_ssl=True)
    assert ctx is not None and ctx.verify_mode == ssl.CERT_REQUIRED

    with pytest.raises(FileNotFoundError, match="Certificate"):
        build_mqtt_ssl_context(certfile=str(tmp_path / "missing.crt"), keyfile=str(key_path))
    with pytest.raises(FileNotFoundError, match="Private Key"):
        build_mqtt_ssl_context(certfile=str(ca_path), keyfile=str(tmp_path / "missing.key"))

    paho_mock = MagicMock()
    apply_mqtt_tls(paho_mock, str(ca_path), str(key_path), ca_cert=str(ca_path), verify_ssl=True, use_ssl=True)
    paho_mock.tls_set.assert_called_once()

    # async_perform_token_refresh success + error paths
    async def _token_msgs():
        yield SimpleNamespace(topic="t/1", payload=b"bad-json")
        yield SimpleNamespace(topic="t/2", payload=b'{"accesstoken": "new_tok"}')

    fake_client = MagicMock()
    fake_client.messages = _token_msgs()
    fake_client.subscribe = AsyncMock()
    fake_client.publish = AsyncMock()
    fake_cm = MagicMock()
    fake_cm.__aenter__ = AsyncMock(return_value=fake_client)
    fake_cm.__aexit__ = AsyncMock(return_value=False)

    status: dict = {}
    with patch("aiomqtt.Client", return_value=fake_cm):
        res = await async_perform_token_refresh("192.168.1.100", "cid", "u", "ref", use_ssl=False, out_status=status)
    assert res == {"accesstoken": "new_tok"}
    assert status["connect_rc"] == 0

    for exc, expected_rc in (
        (MqttConnectError(5), 5),
        (TimeoutError(), None),
        (OSError("offline"), None),
        (RuntimeError("unexpected"), None),
    ):
        err_cm = MagicMock()
        err_cm.__aenter__ = AsyncMock(side_effect=exc)
        err_cm.__aexit__ = AsyncMock(return_value=False)
        st: dict = {}
        with patch("aiomqtt.Client", return_value=err_cm):
            assert (
                await async_perform_token_refresh("192.168.1.100", "cid", "u", "ref", use_ssl=False, out_status=st)
                is None
            )
        assert st["connect_rc"] == expected_rc

    # _probe_single unexpected Exception branch
    bad_probe_cm = MagicMock()
    bad_probe_cm.__aenter__ = AsyncMock(side_effect=RuntimeError("boom"))
    bad_probe_cm.__aexit__ = AsyncMock(return_value=False)
    with patch("aiomqtt.Client", return_value=bad_probe_cm):
        probe = await async_probe_tv_auth_methods("192.168.1.100", timestamp=1700000000)
    assert probe["legacy_static"]["diagnostic"] == "no_connack"

    # Sync wrappers test_tv_ssl_connection & probe_tv_auth_methods
    with (
        patch("custom_components.vidaa.protocol.auth.asyncio.run", side_effect=[{"connected": True}, {"ok": True}]),
        patch("custom_components.vidaa.protocol.auth.async_test_tv_ssl_connection", MagicMock(return_value="C1")),
        patch("custom_components.vidaa.protocol.auth.async_probe_tv_auth_methods", MagicMock(return_value="C2")),
    ):
        assert run_test_tv_ssl_connection("192.168.1.100") == {"connected": True}
        assert probe_tv_auth_methods("192.168.1.100") == {"ok": True}

    # migration.py branches
    reg_entry = SimpleNamespace(entity_id="media_player.tv", platform=LEGACY_DOMAIN)
    ent_reg = MagicMock()
    ent_reg.async_update_entity_platform = MagicMock(side_effect=RuntimeError("immutable"))
    dev_reg = MagicMock()
    dev_reg.async_get_device.side_effect = RuntimeError("dr fail")
    hass = SimpleNamespace(config_entries=SimpleNamespace(async_update_entry=MagicMock()))
    entry = SimpleNamespace(
        entry_id="m1",
        title="TV",
        domain=LEGACY_DOMAIN,
        version=1,
        minor_version=1,
        data={CONF_AUTH_PROFILE: "legacy", CONF_USE_SSL: False},
    )
    with (
        patch("custom_components.vidaa.migration.er.async_get", return_value=ent_reg),
        patch(
            "custom_components.vidaa.migration.er.async_entries_for_config_entry",
            return_value=[reg_entry],
            create=True,
        ),
        patch("custom_components.vidaa.migration.dr.async_get", return_value=dev_reg),
    ):
        assert await async_migrate_entry(hass, entry) is True
    assert reg_entry.platform == DOMAIN
    assert hass.config_entries.async_update_entry.call_args.kwargs["data"][CONF_USE_SSL] is True

    # er.async_get raising
    with (
        patch("custom_components.vidaa.migration.er.async_get", side_effect=RuntimeError("er fail")),
        patch("custom_components.vidaa.migration.dr.async_get", side_effect=RuntimeError("dr fail")),
    ):
        assert await async_migrate_entry(hass, entry) is True

    # _async_check_and_manage_legacy_repair without async_add_executor_job + exception + sync wrapper
    bare_hass = SimpleNamespace(config=SimpleNamespace(path=lambda *_p: str(tmp_path / "missing")))
    with patch("custom_components.vidaa.migration.ir.async_delete_issue") as mock_del:
        await _async_check_and_manage_legacy_repair(bare_hass)
    mock_del.assert_called_once()

    err_hass = SimpleNamespace(config=SimpleNamespace(path=MagicMock(side_effect=RuntimeError("bad path"))))
    await _async_check_and_manage_legacy_repair(err_hass)

    sync_hass = SimpleNamespace(
        loop=SimpleNamespace(is_running=lambda: True),
        async_create_background_task=MagicMock(),
    )
    with patch("custom_components.vidaa.migration._async_check_and_manage_legacy_repair", MagicMock(return_value="C")):
        _check_and_manage_legacy_repair(sync_hass)
    sync_hass.async_create_background_task.assert_called_once()


def test_validate_ssl_certs_mismatched_key_algorithms(tmp_path) -> None:
    """validate_ssl_certs rejects mismatched RSA/EC key and certificate algorithms cleanly."""
    import datetime

    ec_key = ec.generate_private_key(ec.SECP256R1())
    rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "vidaa-test")])
    now = datetime.datetime.now(datetime.UTC)
    ec_cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(ec_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .sign(ec_key, hashes.SHA256())
    )

    cert_file = tmp_path / "ec.crt"
    key_file = tmp_path / "rsa.key"
    cert_file.write_bytes(ec_cert.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(
        rsa_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )

    valid, reason = validate_ssl_certs(str(cert_file), str(key_file))
    assert valid is False
    assert reason is not None
    assert "does not match RSA private key" in reason


def test_extract_and_install_certs_atomic_key_permissions(tmp_path) -> None:
    """Private key is written atomically with 0o600 mode and no leftover temp files."""
    import stat
    from pathlib import Path

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "vidaa-atomic-test")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    bundle = tmp_path / "bundle.pem"
    bundle.write_bytes(
        cert.public_bytes(serialization.Encoding.PEM)
        + b"\n"
        + key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        )
    )

    dest = tmp_path / "certs_out"
    out_crt, out_key = extract_and_install_certs(bundle, dest)
    assert Path(out_crt).exists()
    assert Path(out_key).exists()
    assert stat.S_IMODE(Path(out_key).stat().st_mode) == 0o600
    assert not list(dest.glob("*.tmp"))


@pytest.mark.anyio
async def test_verify_ssl_fail_closed_and_empty_token_refresh(tmp_path):
    """verify_ssl=True fails closed on missing CA and refresh ignores empty accesstoken / SSL errors."""
    with pytest.raises(FileNotFoundError, match="CA Certificate"):
        build_mqtt_ssl_context(verify_ssl=True, ca_cert=None)
    with pytest.raises(FileNotFoundError, match="CA Certificate"):
        build_mqtt_ssl_context(verify_ssl=True, ca_cert=str(tmp_path / "missing_ca.crt"))

    async def _empty_token_msgs():
        yield SimpleNamespace(topic="t/1", payload=b'{"accesstoken": ""}')

    empty_client = MagicMock()
    empty_client.messages = _empty_token_msgs()
    empty_client.subscribe = AsyncMock()
    empty_client.publish = AsyncMock()
    empty_cm = MagicMock()
    empty_cm.__aenter__ = AsyncMock(return_value=empty_client)
    empty_cm.__aexit__ = AsyncMock(return_value=False)
    with patch("aiomqtt.Client", return_value=empty_cm):
        assert await async_perform_token_refresh("192.168.1.100", "cid", "u", "ref", use_ssl=False) is None

    assert (
        await async_perform_token_refresh(
            "192.168.1.100",
            "cid",
            "u",
            "ref",
            certfile=str(tmp_path / "missing.crt"),
            keyfile=str(tmp_path / "missing.key"),
            use_ssl=True,
        )
        is None
    )
