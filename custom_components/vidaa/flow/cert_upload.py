"""Uploaded certificate bundle processing helpers for VIDAA config/repair flows."""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path
from typing import Any, cast

from homeassistant.core import HomeAssistant

try:
    from homeassistant.components.file_upload import process_uploaded_file
except ImportError:
    from collections.abc import Iterator
    from contextlib import contextmanager

    @contextmanager
    def process_uploaded_file(hass: Any, file_id: str) -> Iterator[Path]:
        yield Path(file_id)


from ..protocol import detect_brand_from_cert_paths, extract_and_install_certs
from .isolation import sanitize_cert_scope

_LOGGER = logging.getLogger(__name__)


class UploadedCertProcessingError(Exception):
    """Exception raised when processing an uploaded certificate file fails with an error translation key."""

    def __init__(self, error_key: str, message: str | None = None) -> None:
        super().__init__(message or error_key)
        self.error_key = error_key


async def async_process_uploaded_cert_file(
    hass: HomeAssistant,
    uploaded_file_id: str,
    *,
    scope: str | None = None,
) -> tuple[str, str, str | None]:
    """Process an uploaded certificate bundle/archive and extract client certificates.

    Returns:
        (cert_path, key_path, brand_hint)

    Raises:
        UploadedCertProcessingError: if file extraction or decryption fails.
    """
    base_dir = (
        Path(hass.config.path(".storage", "vidaa", "certs"))
        if hasattr(hass, "config") and hasattr(hass.config, "path")
        else Path("/config/.storage/vidaa/certs")
    )
    safe_scope = sanitize_cert_scope(scope)
    storage_dir = base_dir / safe_scope if safe_scope else base_dir

    def _extract() -> tuple[str, str, str | None]:
        repairs_mod = sys.modules.get("custom_components.vidaa.repairs")
        helpers_mod = sys.modules.get("custom_components.vidaa.flow.helpers")
        fn_process: Any = getattr(repairs_mod, "process_uploaded_file", None) or getattr(
            helpers_mod, "process_uploaded_file", process_uploaded_file
        )
        fn_extract: Any = getattr(repairs_mod, "extract_and_install_certs", None) or getattr(
            helpers_mod, "extract_and_install_certs", extract_and_install_certs
        )
        with fn_process(hass, uploaded_file_id) as uploaded_path:
            cert_p, key_p = fn_extract(uploaded_path, storage_dir)
            hint = detect_brand_from_cert_paths(cert_p, key_p, str(uploaded_path), uploaded_file_id)
            return cert_p, key_p, hint

    try:
        if hasattr(hass, "async_add_executor_job") and callable(hass.async_add_executor_job):
            res: Any = hass.async_add_executor_job(_extract)
            if asyncio.iscoroutine(res) or isinstance(res, asyncio.Future):
                return cast(tuple[str, str, str | None], await res)
            # If hass is a MagicMock whose async_add_executor_job returns a MagicMock
            # that is not awaitable and not a tuple, fall back to executing _extract()
            if isinstance(res, tuple):
                return res
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, _extract)
    except ValueError as ex:
        _LOGGER.warning("Failed to extract certificates from upload: %s", ex)
        err_msg = str(ex).lower()
        if "size limit" in err_msg or "exceeds maximum" in err_msg:
            raise UploadedCertProcessingError("file_too_large", str(ex)) from ex
        if "decrypt" in err_msg:
            raise UploadedCertProcessingError("p12_decrypt_failed", str(ex)) from ex
        if (
            "both a certificate and" in err_msg
            or "both a client certificate and" in err_msg
            or "malformed" in err_msg
            or "failed parsing" in err_msg
            or "does not match" in err_msg
        ):
            raise UploadedCertProcessingError("invalid_pem_bundle", str(ex)) from ex
        if "no vidaa pkcs#12" in err_msg:
            raise UploadedCertProcessingError("no_p12_found", str(ex)) from ex
        raise UploadedCertProcessingError("invalid_cert_archive", str(ex)) from ex
    except Exception as ex:
        _LOGGER.warning("Unexpected error during certificate extraction: %s", ex)
        raise UploadedCertProcessingError("invalid_cert_archive", str(ex)) from ex
