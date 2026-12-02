"""
utils/crypto_sync.py - Sıfır-Bilgi (Zero-Knowledge) AES-256-GCM & SHA-256 Kriptografi Katmanı
Python masaüstü ve Flutter/Dart Android istemcisi arasında %100 uyumlu wire format sağlar.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import os
import re

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MASTER_KEY_BYTES = 32
NONCE_BYTES = 12
GCM_TAG_BYTES = 16
CHUNK_SIZE = 512 * 1024  # 524288 bytes

_B64URL_UNPADDED_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_B64URL_PADDED_RE = re.compile(r"^[A-Za-z0-9_-]+={1,2}$")


def generate_master_key() -> str:
    """256-bit (32 byte) rastgele Base64URL master anahtar üretir."""
    return base64.urlsafe_b64encode(os.urandom(MASTER_KEY_BYTES)).decode("ascii")


def decode_master_key(key_b64: str) -> bytes:
    """
    Base64URL kodlu master anahtarı sıkı doğrulama ile çözer.
    Eksik '=' padding karakterlerini otomatik tamamlar ve tam 32 byte olduğunu doğrular.
    """
    if not isinstance(key_b64, str):
        raise ValueError("Master key metin formatında olmalıdır.")

    cleaned = key_b64.strip()
    if not cleaned:
        raise ValueError("Master key boş olamaz.")

    if "=" in cleaned:
        if len(cleaned) % 4 != 0 or not _B64URL_PADDED_RE.fullmatch(cleaned):
            raise ValueError("Geçersiz Base64URL master key formatı.")
        padded = cleaned
    else:
        if not _B64URL_UNPADDED_RE.fullmatch(cleaned):
            raise ValueError("Geçersiz Base64URL master key karakterleri.")
        pad_len = (-len(cleaned)) % 4
        if pad_len == 3:
            raise ValueError("Geçersiz Base64URL master key uzunluğu.")
        padded = cleaned + ("=" * pad_len)

    try:
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Master key Base64URL olarak çözülemedi.") from exc

    if len(raw) != MASTER_KEY_BYTES:
        raise ValueError(
            f"Master key tam {MASTER_KEY_BYTES} byte olmalıdır (bulunan: {len(raw)})."
        )
    return raw


def encrypt_bytes(
    plaintext: bytes | bytearray | memoryview,
    key_b64: str,
    nonce: bytes | bytearray | memoryview | None = None,
) -> tuple[bytes, bytes]:
    """
    Veriyi AES-256-GCM (boş AAD, 12-byte nonce) ile şifreler.
    Dönüş: (nonce_12B, ciphertext || tag_16B)
    """
    if not isinstance(plaintext, (bytes, bytearray, memoryview)):
        raise TypeError("Şifrelenecek veri bytes benzeri olmalıdır.")

    key = decode_master_key(key_b64)
    if nonce is None:
        nonce_bytes = os.urandom(NONCE_BYTES)
    else:
        if not isinstance(nonce, (bytes, bytearray, memoryview)):
            raise TypeError("Nonce bytes benzeri olmalıdır.")
        nonce_bytes = bytes(nonce)
        if len(nonce_bytes) != NONCE_BYTES:
            raise ValueError(f"Nonce tam {NONCE_BYTES} byte olmalıdır.")

    ciphertext_with_tag = AESGCM(key).encrypt(nonce_bytes, bytes(plaintext), None)
    return nonce_bytes, ciphertext_with_tag


def decrypt_bytes(
    nonce: bytes | bytearray | memoryview,
    ciphertext: bytes | bytearray | memoryview,
    key_b64: str,
) -> bytes:
    """
    AES-256-GCM şifreli veriyi (ciphertext || tag_16B) doğrular ve çözer.
    Yanlış anahtar veya tek bitlik bozulmada cryptography.exceptions.InvalidTag fırlatır.
    """
    if not isinstance(nonce, (bytes, bytearray, memoryview)):
        raise TypeError("Nonce bytes benzeri olmalıdır.")
    if not isinstance(ciphertext, (bytes, bytearray, memoryview)):
        raise TypeError("Şifreli veri bytes benzeri olmalıdır.")

    nonce_bytes = bytes(nonce)
    ct_bytes = bytes(ciphertext)

    if len(nonce_bytes) != NONCE_BYTES:
        raise ValueError(f"Nonce tam {NONCE_BYTES} byte olmalıdır.")
    if len(ct_bytes) < GCM_TAG_BYTES:
        raise ValueError(
            f"Şifreli veri en az {GCM_TAG_BYTES} byte doğrulama etiketi içermelidir."
        )

    key = decode_master_key(key_b64)
    return AESGCM(key).decrypt(nonce_bytes, ct_bytes, None)


def hash_rel_path(rel_path: str) -> str:
    """
    Göreli dosya yolunu normalleştirip UTF-8 SHA-256 küçük harf hex özetine dönüştürür.
    """
    if not isinstance(rel_path, str):
        raise ValueError("Göreli dosya yolu metin olmalıdır.")
    norm = (rel_path or "").replace("\\", "/").strip().lstrip("/")
    if not norm:
        raise ValueError("Göreli dosya yolu boş olamaz.")
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes | bytearray | memoryview) -> str:
    """Ham bayt dizisinin küçük harf SHA-256 hex özetini döndürür."""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("Özetlenecek veri bytes benzeri olmalıdır.")
    return hashlib.sha256(bytes(data)).hexdigest()
