from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Iterable

from .atk import AtkAdapter
from .eightbitdo import EightBitDoAdapter
from .flydigi import FlydigiAdapter
from .models import DeviceStatus
from .razer import RazerAdapter


def adapters() -> list:
    return [AtkAdapter(), RazerAdapter(), FlydigiAdapter(), EightBitDoAdapter()]


def read_all() -> list[DeviceStatus]:
    items = adapters()
    results: list[DeviceStatus | None] = [None] * len(items)

    def run(index: int, adapter) -> None:
        try:
            results[index] = adapter.read()
        except Exception as exc:  # keep one broken device from hiding the others
            results[index] = DeviceStatus(key=adapter.key, name=adapter.name, error=str(exc))

    with ThreadPoolExecutor(max_workers=len(items)) as pool:
        futures = [pool.submit(run, i, adapter) for i, adapter in enumerate(items)]
        for future in futures:
            future.result()
    return [item for item in results if item is not None]
