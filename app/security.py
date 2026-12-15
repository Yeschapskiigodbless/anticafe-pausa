import base64
import binascii
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from flask import current_app


class EncryptionConfigurationError(RuntimeError):
    pass


def _get_aesgcm() -> AESGCM:
    key_text = current_app.config.get("DATA_ENCRYPTION_KEY", "") or os.getenv("DATA_ENCRYPTION_KEY", "")
    if not key_text:
        raise EncryptionConfigurationError(
            "Не настроен DATA_ENCRYPTION_KEY. Администратор должен добавить ключ шифрования в .env."
        )
    try:
        key = base64.urlsafe_b64decode(key_text.encode("ascii"))
    except (ValueError, UnicodeEncodeError, binascii.Error) as exc:
        raise EncryptionConfigurationError("DATA_ENCRYPTION_KEY имеет неверный формат.") from exc
    if len(key) != 32:
        raise EncryptionConfigurationError("DATA_ENCRYPTION_KEY должен содержать 32 случайных байта в Base64.")
    return AESGCM(key)


def encrypt_text(value: str | None) -> bytes | None:
    if value is None or value == "":
        return None
    aesgcm = _get_aesgcm()
    nonce = os.urandom(12)
    ciphertext = aesgcm.encrypt(nonce, value.encode("utf-8"), None)
    return nonce + ciphertext


def decrypt_text(value: bytes | None) -> str | None:
    if value is None:
        return None
    aesgcm = _get_aesgcm()
    nonce, ciphertext = value[:12], value[12:]
    return aesgcm.decrypt(nonce, ciphertext, None).decode("utf-8")
