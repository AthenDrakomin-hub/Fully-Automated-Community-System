"""Windows DPAPI 封装：让 oauth_token.json 落到磁盘上是密文。

只用 ctypes 调 crypt32，不引入 pywin32。
非 Windows 或调用失败时 `available()` 为 False，调用方应退回明文并记录告警。
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import sys

MAGIC = b"DPM1"

_ENTROPY = b"lark-matrix-oauth-v1"


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> _DATA_BLOB:
    buf = ctypes.create_string_buffer(data, len(data))
    return _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))


def _blob_bytes(blob: _DATA_BLOB) -> bytes:
    return ctypes.string_at(blob.pbData, blob.cbData)


def available() -> bool:
    return sys.platform == "win32"


def protect(plaintext: bytes) -> bytes | None:
    """返回 MAGIC + DPAPI 密文；失败返回 None。"""
    if not available():
        return None
    try:
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        in_blob = _blob(plaintext)
        entropy = _blob(_ENTROPY)
        out_blob = _DATA_BLOB()
        ok = crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            None,
            ctypes.byref(entropy),
            None,
            None,
            0,
            ctypes.byref(out_blob),
        )
        if not ok:
            return None
        try:
            return MAGIC + _blob_bytes(out_blob)
        finally:
            kernel32.LocalFree(out_blob.pbData)
    except (AttributeError, OSError):
        return None


def unprotect(blob: bytes) -> bytes | None:
    """解开 MAGIC 前缀的密文；不是本格式或失败返回 None。"""
    if not available() or not blob.startswith(MAGIC):
        return None
    try:
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        in_blob = _blob(blob[len(MAGIC):])
        entropy = _blob(_ENTROPY)
        out_blob = _DATA_BLOB()
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            ctypes.byref(entropy),
            None,
            None,
            0,
            ctypes.byref(out_blob),
        )
        if not ok:
            return None
        try:
            return _blob_bytes(out_blob)
        finally:
            kernel32.LocalFree(out_blob.pbData)
    except (AttributeError, OSError):
        return None
