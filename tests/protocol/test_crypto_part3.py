"""Unit tests for crypto and certificate resolution functions."""

from datetime import UTC, datetime, timedelta

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from custom_components.vidaa.protocol import (
    extract_and_install_certs,
    resolve_ca_certificate,
    resolve_certificates,
)
from tests.protocol.test_crypto import (
    _create_test_p12_bytes,
)


def test_extract_and_install_certs_only_crt_rejected(tmp_path):
    """Test that uploading only a certificate without private key raises ValueError."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([x509.NameAttribute(x509.oid.NameOID.COMMON_NAME, "VidaaTestCRT")])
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
    cert_file = tmp_path / "server.crt"
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))

    target_dir = tmp_path / "output_certs"
    import pytest

    with pytest.raises(
        ValueError, match="Uploaded PEM/CRT file must contain both a certificate and an unencrypted private key"
    ):
        extract_and_install_certs(cert_file, target_dir)


def test_extract_and_install_certs_zip_slip_rejected(tmp_path):
    """Test that archives containing directory traversal paths are strictly rejected."""
    import zipfile

    import pytest

    p12_bytes = _create_test_p12_bytes()
    malicious_zip = tmp_path / "malicious.zip"
    with zipfile.ZipFile(malicious_zip, "w") as z:
        z.writestr("../../etc/passwd", p12_bytes)

    target_dir = tmp_path / "installed_bad_certs"
    with pytest.raises(ValueError, match="Insecure file path detected"):
        extract_and_install_certs(malicious_zip, target_dir)


def test_extract_and_install_certs_no_keystore_rejected(tmp_path):
    """Test that an archive without compatible keystores raises a clear ValueError."""
    import zipfile

    import pytest

    empty_apk = tmp_path / "empty.apk"
    with zipfile.ZipFile(empty_apk, "w") as z:
        z.writestr("AndroidManifest.xml", b"<manifest/>")

    target_dir = tmp_path / "target_empty"
    with pytest.raises(ValueError, match="No VIDAA PKCS#12 keystore found"):
        extract_and_install_certs(empty_apk, target_dir)


def test_resolve_certificates_and_ca_with_config_dir_and_string_search_dirs(tmp_path):
    """config_dir resolves nested HA dirs and string search_dirs is treated as one dir."""
    certs_dir = tmp_path / ".storage" / "vidaa" / "certs"
    certs_dir.mkdir(parents=True)
    cert_file = certs_dir / "hisense.crt"
    key_file = certs_dir / "hisense.key"
    cert_file.write_text("CERT")
    key_file.write_text("KEY")

    ssl_dir = tmp_path / "ssl"
    ssl_dir.mkdir()
    ca_file = ssl_dir / "remote_ca.pem"
    ca_file.write_text("CA")

    resolved_cert, resolved_key = resolve_certificates("auto", None, None, None, str(tmp_path))
    assert resolved_cert == str(cert_file)
    assert resolved_key == str(key_file)
    assert resolve_ca_certificate(None, None, str(tmp_path)) == str(ca_file)

    # Single string search_dirs must not iterate character-by-character
    str_cert, str_key = resolve_certificates(auth_profile="auto", search_dirs=str(certs_dir))
    assert str_cert == str(cert_file)
    assert str_key == str(key_file)
    assert resolve_ca_certificate(search_dirs=str(ssl_dir)) == str(ca_file)
