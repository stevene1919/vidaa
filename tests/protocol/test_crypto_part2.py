"""Unit tests for crypto and certificate resolution functions."""

import os
from datetime import UTC, datetime, timedelta

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12

from custom_components.vidaa.protocol import (
    extract_and_install_certs,
    extract_pkcs12_to_pem,
    generate_initial_credentials,
    resolve_certificates,
)
from tests.protocol.test_crypto import (
    _create_test_p12_bytes,
)


def test_resolve_certificates_failed_p12_returns_none(tmp_path):
    """Test that a corrupt or unextractable .p12 archive returns (None, None) instead of falling back to raw path."""
    bad_p12 = tmp_path / "corrupt.p12"
    bad_p12.write_bytes(b"not a valid pkcs12 bundle")

    resolved_cert, resolved_key = resolve_certificates(certfile=str(bad_p12))
    assert resolved_cert is None
    assert resolved_key is None


def test_profile_cert_candidates_el_p12_membership():
    """Verify El.p12 and el.p12 exist in candidate lists for appropriate profiles."""
    from custom_components.vidaa.protocol.certs import PROFILE_CERT_CANDIDATES

    for profile in ("modern", "middle", "auto"):
        _, _, p12_names = PROFILE_CERT_CANDIDATES[profile]
        assert "El.p12" in p12_names
        assert "el.p12" in p12_names


def test_get_profile_default_cert_paths(tmp_path):
    """Test get_profile_default_cert_paths for different auth profiles."""
    from custom_components.vidaa.protocol import get_profile_default_cert_paths

    _cert, _key, cert_dir, cert_name, key_name = get_profile_default_cert_paths("modern", config_dir=str(tmp_path))
    assert cert_name == "vidaa_2024_cert.pem"
    assert key_name == "vidaa_2024_key.pem"
    assert cert_dir == str(tmp_path / "ssl")

    _cert2, _key2, _dir2, cert_name2, key_name2 = get_profile_default_cert_paths("remotenow", config_dir=str(tmp_path))
    assert cert_name2 == "remotenow_2018_cert.pem"
    assert key_name2 == "remotenow_2018_key.pem"


def test_generate_initial_credentials_oem_brands():
    """Test generating initial dynamic credentials for OEM VIDAA brands."""

    # Toshiba brand
    client_id, username, password = generate_initial_credentials(
        mac="aa:bb:cc:dd:ee:ff",
        timestamp=1700000000,
        auth_profile="modern",
        brand="tos",
    )
    assert "aa:bb:cc:dd:ee:ff$tos$" in client_id
    assert username.startswith("tos$")
    assert len(password) == 32

    # Loewe brand
    client_id, username, password = generate_initial_credentials(
        mac="aa:bb:cc:dd:ee:ff",
        timestamp=1700000000,
        auth_profile="auto",
        brand="loe",
    )
    assert "aa:bb:cc:dd:ee:ff$loe$" in client_id
    assert username.startswith("loe$")


def test_validate_ssl_certs(tmp_path):
    """Test validate_ssl_certs with missing, invalid, and empty inputs."""
    from custom_components.vidaa.protocol import validate_ssl_certs

    # None inputs
    assert validate_ssl_certs(None, None) == (True, None)

    # Missing files
    valid, err = validate_ssl_certs("/nonexistent/cert.pem", "/nonexistent/key.pem")
    assert valid is False
    assert err == "certs_not_found"

    # Corrupted / non-PEM files
    cert_file = tmp_path / "bad_cert.pem"
    key_file = tmp_path / "bad_key.pem"
    cert_file.write_text("NOT A VALID CERTIFICATE", encoding="utf-8")
    key_file.write_text("NOT A VALID KEY", encoding="utf-8")

    valid, err = validate_ssl_certs(str(cert_file), str(key_file))
    assert valid is False
    assert err is not None and "invalid_ssl_cert" in err


def test_extract_pkcs12_cached_on_second_call(tmp_path):
    """Test that extract_pkcs12_to_pem reuses cached PEMs without re-reading or rewriting."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=1024)
    subject = issuer = x509.Name([x509.NameAttribute(x509.oid.NameOID.COMMON_NAME, "CachedP12")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.now(UTC) - timedelta(days=1))
        .not_valid_after(datetime.now(UTC) + timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    p12_bytes = pkcs12.serialize_key_and_certificates(
        b"CachedP12",
        key,
        cert,
        None,
        serialization.BestAvailableEncryption(b"186e990688070325a1c4b0ce275d2388"),
    )

    p12_file = tmp_path / "cached.p12"
    p12_file.write_bytes(p12_bytes)

    # First call extracts PEMs
    first = extract_pkcs12_to_pem(str(p12_file), dest_dir=str(tmp_path))
    assert first is not None
    cert_path, key_path = first
    initial_mtime = os.path.getmtime(cert_path)

    # Second call uses cache immediately
    second = extract_pkcs12_to_pem(str(p12_file), dest_dir=str(tmp_path))
    assert second == (cert_path, key_path)
    assert os.path.getmtime(cert_path) == initial_mtime


def test_client_skips_cert_resolution_when_unneeded():
    """Test VidaaClient skips disk cert resolution when SSL is disabled or certs are pre-resolved."""
    from unittest.mock import patch

    from custom_components.vidaa.client import VidaaClient

    with patch("custom_components.vidaa.client.resolve_certificates") as mock_resolve:
        # Non-SSL client skips resolve_certificates
        client1 = VidaaClient("192.168.1.50", use_ssl=False)
        assert client1.use_ssl is False
        mock_resolve.assert_not_called()

        # Legacy auth profile skips resolve_certificates
        client2 = VidaaClient("192.168.1.50", auth_profile="legacy")
        assert client2.auth_profile == "legacy"
        mock_resolve.assert_not_called()

        # Pre-resolved PEM paths skip resolve_certificates
        client3 = VidaaClient(
            "192.168.1.50",
            use_ssl=True,
            certfile="/path/to/cert.pem",
            keyfile="/path/to/key.pem",
        )
        mock_resolve.assert_not_called()
        assert client3.certfile == "/path/to/cert.pem"
        assert client3.keyfile == "/path/to/key.pem"


def test_generate_initial_credentials_unique_per_tv_mac():
    """Verify distinct TV hardware MACs generate unique MQTT client IDs and topic paths to prevent broker collisions."""
    from custom_components.vidaa.protocol.crypto import generate_initial_credentials
    from custom_components.vidaa.protocol.topics import build_topic_paths

    client_id_1, _, _ = generate_initial_credentials(mac="E8:51:77:AA:BB:CC", brand="his")
    client_id_2, _, _ = generate_initial_credentials(mac="E4:3B:C9:AA:BB:CC", brand="his")
    client_id_toshiba, _, _ = generate_initial_credentials(mac="E8:51:77:AA:BB:CC", brand="toshiba")

    # Different MACs produce distinct client IDs
    assert client_id_1 != client_id_2
    assert "E8:51:77:AA:BB:CC" in client_id_1
    assert "E4:3B:C9:AA:BB:CC" in client_id_2

    # Different OEM brands produce distinct client IDs
    assert client_id_1 != client_id_toshiba
    assert "$his$" in client_id_1
    assert "$toshiba$" in client_id_toshiba

    # Unicast topic paths for mobile pushes are fully isolated
    topics_1 = build_topic_paths(client_id_1)
    topics_2 = build_topic_paths(client_id_2)
    assert topics_1.mobile != topics_2.mobile
    assert topics_1.mobile == f"/remoteapp/mobile/{client_id_1}/"
    assert topics_2.mobile == f"/remoteapp/mobile/{client_id_2}/"


def test_extract_and_install_certs_apk(tmp_path):
    """Test extracting and installing certificates from a simulated APK."""
    import zipfile

    p12_bytes = _create_test_p12_bytes()
    apk_path = tmp_path / "app.apk"
    with zipfile.ZipFile(apk_path, "w") as z:
        z.writestr("res/raw/client_mobile_android.p12", p12_bytes)
        z.writestr("AndroidManifest.xml", b"<manifest/>")

    target_dir = tmp_path / "installed_certs"
    crt_path, key_path = extract_and_install_certs(apk_path, target_dir)

    assert os.path.isfile(crt_path)
    assert os.path.isfile(key_path)
    assert crt_path == str(target_dir / "hisense.crt")
    assert key_path == str(target_dir / "hisense.key")

    # Verify key permissions (0600 on POSIX)
    key_stat = os.stat(key_path)
    assert key_stat.st_mode & 0o777 == 0o600


def test_extract_and_install_certs_xapk(tmp_path):
    """Test extracting and installing certificates from a simulated XAPK (nested APK bundle)."""
    import io
    import zipfile

    p12_bytes = _create_test_p12_bytes()
    inner_apk = io.BytesIO()
    with zipfile.ZipFile(inner_apk, "w") as z_inner:
        z_inner.writestr("res/El.p12", p12_bytes)

    xapk_path = tmp_path / "app.xapk"
    with zipfile.ZipFile(xapk_path, "w") as z_outer:
        z_outer.writestr("com.universal.remote.multi.apk", inner_apk.getvalue())
        z_outer.writestr("manifest.json", b"{}")

    target_dir = tmp_path / "installed_xapk_certs"
    crt_path, key_path = extract_and_install_certs(xapk_path, target_dir)

    assert os.path.isfile(crt_path)
    assert os.path.isfile(key_path)


def test_extract_and_install_certs_raw_p12(tmp_path):
    """Test extracting and installing directly from a raw .p12 keystore file."""
    p12_bytes = _create_test_p12_bytes()
    p12_file = tmp_path / "keystore.p12"
    p12_file.write_bytes(p12_bytes)

    target_dir = tmp_path / "installed_p12_certs"
    crt_path, key_path = extract_and_install_certs(p12_file, target_dir)

    assert os.path.isfile(crt_path)
    assert os.path.isfile(key_path)


def test_extract_and_install_certs_direct_pem(tmp_path):
    """Test installing from a concatenated PEM bundle containing certificate and private key."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([x509.NameAttribute(x509.oid.NameOID.COMMON_NAME, "VidaaTestPEM")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.now(UTC) - timedelta(days=1))
        .not_valid_after(datetime.now(UTC) + timedelta(days=1))
        .sign(key, hashes.SHA256())
    )

    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    key_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    )

    combined_pem_file = tmp_path / "bundle.pem"
    combined_pem_file.write_bytes(cert_pem + b"\n" + key_pem)

    target_dir = tmp_path / "installed_pem_certs"
    crt_path, key_path = extract_and_install_certs(combined_pem_file, target_dir)

    assert os.path.isfile(crt_path)
    assert os.path.isfile(key_path)
