"""Coverage tests for protocol/certs.py, protocol/cert_extract.py, protocol/auth.py, and migration.py."""

from __future__ import annotations

import datetime
import io
import ssl
import zipfile
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from custom_components.vidaa.protocol.cert_extract import (
    MAX_UPLOAD_SIZE,
    _extract_p12_bytes_from_archive,
    extract_and_install_certs,
    extract_pkcs12_to_pem,
)
from custom_components.vidaa.protocol.certs import check_certs_exist, validate_ssl_certs


def _generate_self_signed(tmp_path, key_type: str = "rsa"):
    if key_type == "ec":
        key = ec.generate_private_key(ec.SECP256R1())
    else:
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "VIDAA Test")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=30))
        .sign(key, hashes.SHA256())
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    key_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    )
    c_path = tmp_path / f"{key_type}.crt"
    k_path = tmp_path / f"{key_type}.key"
    c_path.write_bytes(cert_pem)
    k_path.write_bytes(key_pem)
    return key, cert, c_path, k_path


def test_certs_validation_and_extraction_branches(tmp_path) -> None:
    """Cover check_certs_exist, validate_ssl_certs cryptography fallbacks, and cert_extract error paths."""
    assert check_certs_exist(None, None) is False
    p12_path = tmp_path / "bundle.p12"
    p12_path.write_bytes(b"not-a-p12")
    assert check_certs_exist(str(p12_path), None) is True
    empty_crt = tmp_path / "only.crt"
    empty_crt.write_text("x")
    assert check_certs_exist(str(empty_crt), None) is False

    with patch("custom_components.vidaa.protocol.certs.extract_pkcs12_to_pem", return_value=None):
        ok, err = validate_ssl_certs(str(p12_path), None)
    assert not ok and "failed to extract" in (err or "")

    # RSA and EC cryptography fallback validation when SSLContext.load_cert_chain raises
    rsa_key, rsa_cert, rsa_c, rsa_k = _generate_self_signed(tmp_path, "rsa")
    _ec_key, _ec_cert, ec_c, ec_k = _generate_self_signed(tmp_path, "ec")

    with patch("ssl.SSLContext.load_cert_chain", side_effect=ssl.SSLError("sec level")):
        assert validate_ssl_certs(str(rsa_c), str(rsa_k)) == (True, None)
    with patch("ssl.SSLContext.load_cert_chain", side_effect=RuntimeError("unexpected")):
        assert validate_ssl_certs(str(ec_c), str(ec_k)) == (True, None)

    # Unsupported key type branch
    with (
        patch("ssl.SSLContext.load_cert_chain", side_effect=ssl.SSLError("fail")),
        patch("cryptography.hazmat.primitives.serialization.load_pem_private_key", return_value=object()),
    ):
        ok_unk, err_unk = validate_ssl_certs(str(rsa_c), str(rsa_k))
    assert not ok_unk and "Unsupported key type" in (err_unk or "")

    # extract_pkcs12_to_pem branches
    assert extract_pkcs12_to_pem(str(tmp_path / "missing.p12")) is None

    # Cache probe OSError branch + Path.read_bytes OSError
    with patch("os.path.getsize", side_effect=OSError("stat fail")):
        assert extract_pkcs12_to_pem(str(p12_path)) is None

    with patch("pathlib.Path.read_bytes", side_effect=OSError("read fail")):
        assert extract_pkcs12_to_pem(str(p12_path)) is None

    # Create a real encrypted PKCS12 with custom password
    p12_bytes = pkcs12.serialize_key_and_certificates(
        b"vidaa", rsa_key, rsa_cert, None, serialization.BestAvailableEncryption(b"custompass")
    )
    real_p12 = tmp_path / "real.p12"
    real_p12.write_bytes(p12_bytes)

    # Explicit str password + unwritable out_dir fallback
    import os

    real_makedirs = os.makedirs
    with (
        patch("tempfile.gettempdir", return_value=str(tmp_path / "temp_certs")),
        patch(
            "os.makedirs",
            side_effect=[PermissionError("ro"), real_makedirs(tmp_path / "temp_certs" / "vidaa_certs", exist_ok=True)],
        ),
    ):
        res_pem = extract_pkcs12_to_pem(str(real_p12), password="custompass", dest_dir=str(tmp_path / "ro"))
    assert res_pem is not None

    # load_key_and_certificates raises unexpected Exception
    with patch(
        "custom_components.vidaa.protocol.cert_extract.pkcs12.load_key_and_certificates",
        side_effect=RuntimeError("unexpected"),
    ):
        assert extract_pkcs12_to_pem(str(real_p12)) is None

    # Write failure saving PEMs
    fresh_p12 = tmp_path / "fresh.p12"
    fresh_p12.write_bytes(p12_bytes)
    with patch("custom_components.vidaa.protocol.cert_extract._write_file_atomic", side_effect=OSError("disk full")):
        assert extract_pkcs12_to_pem(str(fresh_p12), password=b"custompass", dest_dir=str(tmp_path / "wfail")) is None

    # _extract_p12_bytes_from_archive branches
    big_zip = tmp_path / "big_member.zip"
    with zipfile.ZipFile(big_zip, "w") as zf:
        zf.writestr("custom/nested.p12", b"abc")
    with patch("zipfile.ZipInfo.file_size", 20 * 1024 * 1024, create=True):
        pass
    with zipfile.ZipFile(big_zip, "r") as zf:
        orig_getinfo = zipfile.ZipFile.getinfo
        with (
            patch.object(
                zipfile.ZipFile,
                "getinfo",
                lambda self_z, n: SimpleNamespace(file_size=20 * 1024 * 1024),
            ),
            pytest.raises(ValueError, match="exceeds size limit"),
        ):
            _extract_p12_bytes_from_archive(big_zip)
        _ = orig_getinfo

    # Non-canonical .p12 inside archive
    assert _extract_p12_bytes_from_archive(big_zip) == b"abc"

    # Nested .apk with non-canonical .p12, bad nested apk, traversal, and oversized inner apk
    nested_zip = tmp_path / "bundle.xapk"
    inner_buf = io.BytesIO()
    with zipfile.ZipFile(inner_buf, "w") as izf:
        izf.writestr("other/key.pfx", b"INNER_PFX")
    with zipfile.ZipFile(nested_zip, "w") as zf:
        zf.writestr("corrupt.apk", b"not-a-zip")
        zf.writestr("inner.apk", inner_buf.getvalue())
    assert _extract_p12_bytes_from_archive(nested_zip) == b"INNER_PFX"

    # Nested apk path traversal
    trav_buf = io.BytesIO()
    with zipfile.ZipFile(trav_buf, "w") as izf:
        izf.writestr("../evil.p12", b"bad")
    trav_xapk = tmp_path / "trav.xapk"
    with zipfile.ZipFile(trav_xapk, "w") as zf:
        zf.writestr("evil.apk", trav_buf.getvalue())
    with pytest.raises(ValueError, match="Insecure file path"):
        _extract_p12_bytes_from_archive(trav_xapk)

    # Oversized nested apk skipped -> no keystore found
    with (
        patch.object(
            zipfile.ZipFile,
            "getinfo",
            lambda self_z, n: SimpleNamespace(file_size=MAX_UPLOAD_SIZE + 1),
        ),
        pytest.raises(ValueError, match="No VIDAA PKCS#12"),
    ):
        _extract_p12_bytes_from_archive(nested_zip)

    # extract_and_install_certs error classifications
    dest = tmp_path / "inst"
    with pytest.raises(ValueError, match="Uploaded file not found"):
        extract_and_install_certs(tmp_path / "nope.p12", dest)

    fake_stat = SimpleNamespace(st_size=MAX_UPLOAD_SIZE + 1)
    with patch("pathlib.Path.stat", return_value=fake_stat), pytest.raises(ValueError, match="exceeds maximum limit"):
        extract_and_install_certs(real_p12, dest)

    fake_non_zip_stat = SimpleNamespace(st_size=11 * 1024 * 1024)
    with patch("pathlib.Path.stat", return_value=fake_non_zip_stat), pytest.raises(ValueError, match="10 MB"):
        extract_and_install_certs(real_p12, dest)

    bad_key_end = tmp_path / "bad_key_end.pem"
    bad_key_end.write_text(
        "-----BEGIN CERTIFICATE-----\nAA==\n-----END CERTIFICATE-----\n-----BEGIN PRIVATE KEY-----\n"
    )
    with pytest.raises(ValueError, match="Malformed private key"):
        extract_and_install_certs(bad_key_end, dest)

    bad_key_parse = tmp_path / "bad_key_parse.pem"
    bad_key_parse.write_text(
        "-----BEGIN CERTIFICATE-----\nAA==\n-----END CERTIFICATE-----\n"
        "-----BEGIN PRIVATE KEY-----\nNOT_VALID\n-----END PRIVATE KEY-----\n"
    )
    with pytest.raises(ValueError, match="Failed parsing uploaded private key"):
        extract_and_install_certs(bad_key_parse, dest)

    bad_cert_parse = tmp_path / "bad_cert_parse.pem"
    bad_cert_parse.write_bytes(b"-----BEGIN CERTIFICATE-----\nBAD\n-----END CERTIFICATE-----\n" + rsa_k.read_bytes())
    with pytest.raises(ValueError, match="Malformed certificate"):
        extract_and_install_certs(bad_cert_parse, dest)

    # Wrong password on real P12 + str password
    with pytest.raises(ValueError, match="Failed to decrypt PKCS#12"):
        extract_and_install_certs(real_p12, dest, password="wrong")

    # Successful str password
    c_out, k_out = extract_and_install_certs(real_p12, dest, password="custompass")
    assert c_out.endswith("hisense.crt") and k_out.endswith("hisense.key")
