"""Archive extraction helpers for VIDAA PKCS#12 certificates."""

from __future__ import annotations

import io
import logging
import zipfile
from pathlib import Path

_LOGGER = logging.getLogger(__name__)

# Known hardcoded keystore passwords across VIDAA and RemoteNOW Android applications
KNOWN_P12_PASSWORDS: tuple[bytes, ...] = (
    b"186e990688070325a1c4b0ce275d2388",  # VIDAA 2024 / standard multi-remote app
    b"multiremote",  # RemoteNOW / legacy app
    b"",  # Empty password fallback
)

# Canonical asset paths inside official APK / XAPK distributions
P12_CANDIDATES: tuple[str, ...] = (
    "res/raw/client_mobile_android.p12",
    "res/El.p12",
    "res/el.p12",
    "res/3R.p12",
    "assets/client_mobile_android.p12",
    "assets/El.p12",
)

# Maximum allowed size for uploaded archive (150 MB safety limit against zip bombs)
MAX_UPLOAD_SIZE = 150 * 1024 * 1024


def _extract_p12_bytes_from_archive(file_path: Path) -> bytes:
    """Extract raw PKCS#12 bytes from an APK or nested XAPK archive safely."""

    def _read_keystore(z: zipfile.ZipFile, name: str, nested: bool = False) -> bytes:
        if z.getinfo(name).file_size > 10 * 1024 * 1024:
            scope = "nested " if nested else ""
            raise ValueError(f"Keystore file in {scope}archive exceeds size limit")
        return z.read(name)

    with zipfile.ZipFile(file_path, "r") as archive:
        for member in archive.infolist():
            name = member.filename
            if name.startswith(("/", "\\")) or ".." in Path(name).parts:
                raise ValueError(f"Insecure file path detected in archive: {name}")

        names = archive.namelist()
        lower_names = {n.lower(): n for n in names}

        for candidate in P12_CANDIDATES:
            if candidate.lower() in lower_names:
                return _read_keystore(archive, lower_names[candidate.lower()])

        for name in names:
            if name.lower().endswith((".p12", ".pfx")) and not name.startswith("__MACOSX"):
                return _read_keystore(archive, name)

        for name in names:
            if name.lower().endswith(".apk") and not name.startswith("__MACOSX"):
                if archive.getinfo(name).file_size > MAX_UPLOAD_SIZE:
                    continue
                try:
                    inner_bytes = archive.read(name)
                    if zipfile.is_zipfile(io.BytesIO(inner_bytes)):
                        with zipfile.ZipFile(io.BytesIO(inner_bytes), "r") as inner_apk:
                            for inner_member in inner_apk.infolist():
                                iname = inner_member.filename
                                if iname.startswith(("/", "\\")) or ".." in Path(iname).parts:
                                    raise ValueError(f"Insecure file path detected in nested archive: {iname}")
                            inner_lower = {n.lower(): n for n in inner_apk.namelist()}
                            for candidate in P12_CANDIDATES:
                                if candidate.lower() in inner_lower:
                                    return _read_keystore(inner_apk, inner_lower[candidate.lower()], nested=True)
                            for inner_name in inner_apk.namelist():
                                if inner_name.lower().endswith((".p12", ".pfx")) and not inner_name.startswith(
                                    "__MACOSX"
                                ):
                                    return _read_keystore(inner_apk, inner_name, nested=True)
                except ValueError:
                    raise
                except Exception as ex:
                    _LOGGER.debug("Skipping unreadable nested APK '%s': %s", name, ex)
                    continue

    raise ValueError("No VIDAA PKCS#12 keystore found in uploaded archive")
