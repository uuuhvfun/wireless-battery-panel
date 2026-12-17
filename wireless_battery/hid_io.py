from __future__ import annotations

from typing import Any, Iterable, Optional

try:  # hidapi is only needed on the Windows machine running the app
    import hid  # type: ignore
except Exception:  # pragma: no cover - allows tests to import parsers without hidapi
    hid = None


def require_hid():
    if hid is None:
        raise RuntimeError("缺少 hidapi，请先运行: pip install -r requirements.txt")
    return hid


def enumerate_vid(vid: int) -> list[dict[str, Any]]:
    h = require_hid()
    try:
        return list(h.enumerate(vid))
    except Exception:
        return []


def open_device(path: bytes | str):
    h = require_hid()
    dev = h.device()
    dev.open_path(path)
    return dev


def close_quietly(dev) -> None:
    if dev is None:
        return
    try:
        dev.close()
    except Exception:
        pass


def drain(dev, size: int = 64, tries: int = 16, timeout_ms: int = 2) -> None:
    for _ in range(tries):
        try:
            if not dev.read(size, timeout_ms):
                break
        except Exception:
            break


def safe_product(entry: dict[str, Any]) -> str:
    value = entry.get("product_string") or ""
    return "".join(ch for ch in str(value) if ch.isprintable()).strip()


def candidate_entries(entries: Iterable[dict[str, Any]], pages: set[int], usage: Optional[int] = None) -> list[dict[str, Any]]:
    """Pick vendor HID collections; fall back to all entries when the backend lacks usage fields."""
    out = []
    for entry in entries:
        page = entry.get("usage_page")
        use = entry.get("usage")
        if page is None:
            out.append(entry)
            continue
        if page in pages and (usage is None or use == usage):
            out.append(entry)
    return out


def descriptor_for(dev) -> bytes:
    try:
        desc = dev.get_report_descriptor()
        return bytes(desc) if desc else b""
    except Exception:
        return b""
