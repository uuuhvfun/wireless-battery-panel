from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Optional


@dataclass
class DeviceStatus:
    key: str
    name: str
    model: str = ""
    percent: Optional[int] = None
    charging: Optional[bool] = None
    online: bool = False
    detail: str = ""
    error: str = ""
    updated_at: float = field(default_factory=time.time)

    def display_percent(self) -> str:
        if self.percent is None:
            return "--"
        return f"{max(0, min(100, int(self.percent)))}%"

    def status_text(self) -> str:
        if self.error:
            return self.error
        if not self.online:
            return self.detail or "未检测到设备"
        if self.percent is None:
            return self.detail or "已连接，电量未知"
        parts = []
        if self.charging is True:
            parts.append("充电中")
        elif self.charging is False:
            parts.append("使用电池")
        if self.detail:
            parts.append(self.detail)
        return " · ".join(parts) if parts else "已连接"
