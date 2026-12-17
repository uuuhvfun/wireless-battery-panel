from __future__ import annotations

import argparse
import sys
import threading
import time
from datetime import datetime
from typing import Optional

from wireless_battery.models import DeviceStatus
from wireless_battery.service import read_all

APP_TITLE = "无线设备电量面板"


def format_cli(status: DeviceStatus) -> str:
    model = f" ({status.model})" if status.model else ""
    charge = ""
    if status.charging is True:
        charge = " [充电中]"
    elif status.charging is False:
        charge = " [电池]"
    detail = f" - {status.status_text()}" if status.status_text() else ""
    return f"{status.name}{model}: {status.display_percent()}{charge}{detail}"


def run_cli() -> int:
    results = read_all()
    for status in results:
        print(format_cli(status))
    return 0


def run_probe() -> int:
    try:
        import hid  # type: ignore
    except Exception as exc:
        print(f"无法导入 hidapi: {exc}\n请先运行: pip install -r requirements.txt")
        return 1
    try:
        devices = hid.enumerate()
    except Exception as exc:
        print(f"枚举 HID 失败: {exc}")
        return 1
    if not devices:
        print("未发现 HID 设备")
        return 0
    for d in devices:
        vid = d.get("vendor_id", 0)
        pid = d.get("product_id", 0)
        print(
            f"{vid:04X}:{pid:04X}  "
            f"usage_page=0x{d.get('usage_page', 0):04X} usage=0x{d.get('usage', 0):04X}  "
            f"if={d.get('interface_number', '')}  "
            f"product={d.get('product_string') or ''!r}  "
            f"manufacturer={d.get('manufacturer_string') or ''!r}"
        )
    return 0


class BatteryPanelApp:
    BG = "#0f1115"
    CARD = "#181b21"
    CARD_BORDER = "#2a2f39"
    TEXT = "#e8ecf3"
    MUTED = "#8b94a5"
    ACCENT = "#4ade80"
    YELLOW = "#facc15"
    RED = "#f87171"
    BLUE = "#60a5fa"
    BUTTON = "#2563eb"
    BUTTON_ACTIVE = "#1d4ed8"

    def __init__(self, root, interval: int = 20):
        import tkinter as tk
        from tkinter import font as tkfont

        self.tk = tk
        self.root = root
        self.interval = interval
        self.loading = False
        self.cards: dict[str, object] = {}
        self.percent_labels = {}
        self.model_labels = {}
        self.detail_labels = {}
        self.bars = {}
        self.dots = {}
        self.last_refresh = "尚未刷新"

        root.title(APP_TITLE)
        root.configure(bg=self.BG)
        root.geometry("820x590")
        root.minsize(720, 520)

        family = "Microsoft YaHei UI"
        try:
            available = set(tkfont.families(root))
            if family not in available:
                family = "Microsoft YaHei" if "Microsoft YaHei" in available else "Segoe UI"
        except Exception:
            pass
        self.font_title = tkfont.Font(root=root, family=family, size=20, weight="bold")
        self.font_sub = tkfont.Font(root=root, family=family, size=10)
        self.font_name = tkfont.Font(root=root, family=family, size=13, weight="bold")
        self.font_model = tkfont.Font(root=root, family=family, size=9)
        self.font_big = tkfont.Font(root=root, family=family, size=30, weight="bold")
        self.font_small = tkfont.Font(root=root, family=family, size=9)
        self.font_button = tkfont.Font(root=root, family=family, size=10, weight="bold")

        self._build_layout()
        self.root.after(100, self.refresh)
        self.root.after(self.interval * 1000, self._auto_refresh)

    def _build_layout(self) -> None:
        tk = self.tk
        header = tk.Frame(self.root, bg=self.BG)
        header.pack(fill="x", padx=28, pady=(22, 10))
        left = tk.Frame(header, bg=self.BG)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text=APP_TITLE, font=self.font_title, fg=self.TEXT, bg=self.BG).pack(anchor="w")
        tk.Label(
            left,
            text="直读 2.4G USB 接收器 · 每 %d 秒自动刷新" % self.interval,
            font=self.font_sub,
            fg=self.MUTED,
            bg=self.BG,
        ).pack(anchor="w", pady=(4, 0))
        self.refresh_btn = tk.Button(
            header,
            text="立即刷新",
            font=self.font_button,
            fg="#ffffff",
            bg=self.BUTTON,
            activebackground=self.BUTTON_ACTIVE,
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            padx=16,
            pady=8,
            cursor="hand2",
            command=self.refresh,
        )
        self.refresh_btn.pack(side="right", anchor="e")

        grid = tk.Frame(self.root, bg=self.BG)
        grid.pack(fill="both", expand=True, padx=24, pady=6)
        grid.grid_columnconfigure(0, weight=1, uniform="card")
        grid.grid_columnconfigure(1, weight=1, uniform="card")
        grid.grid_rowconfigure(0, weight=1, uniform="card")
        grid.grid_rowconfigure(1, weight=1, uniform="card")

        placeholders = [
            ("atk", "ATK 鼠标"),
            ("razer", "雷蛇 旋风黑鲨 V2 Pro"),
            ("flydigi", "飞智 黑武士 5 Pro"),
            ("eightbitdo", "八位堂手柄"),
        ]
        for idx, (key, title) in enumerate(placeholders):
            self._make_card(grid, key, title, idx // 2, idx % 2)

        footer = tk.Frame(self.root, bg=self.BG)
        footer.pack(fill="x", padx=28, pady=(4, 18))
        self.footer_label = tk.Label(footer, text=self.last_refresh, font=self.font_small, fg=self.MUTED, bg=self.BG)
        self.footer_label.pack(anchor="w")

    def _make_card(self, parent, key: str, title: str, row: int, col: int) -> None:
        tk = self.tk
        card = tk.Frame(parent, bg=self.CARD, highlightbackground=self.CARD_BORDER, highlightthickness=1)
        card.grid(row=row, column=col, sticky="nsew", padx=8, pady=8)
        self.cards[key] = card

        top = tk.Frame(card, bg=self.CARD)
        top.pack(fill="x", padx=18, pady=(16, 4))
        dot = tk.Label(top, text="●", font=self.font_sub, fg=self.CARD_BORDER, bg=self.CARD)
        dot.pack(side="left", padx=(0, 8))
        self.dots[key] = dot
        tk.Label(top, text=title, font=self.font_name, fg=self.TEXT, bg=self.CARD).pack(side="left")

        model = tk.Label(card, text="等待检测…", font=self.font_model, fg=self.MUTED, bg=self.CARD, anchor="w")
        model.pack(fill="x", padx=18, pady=(0, 10))
        self.model_labels[key] = model

        body = tk.Frame(card, bg=self.CARD)
        body.pack(fill="x", padx=18)
        percent = tk.Label(body, text="--", font=self.font_big, fg=self.TEXT, bg=self.CARD, anchor="w")
        percent.pack(side="left")
        self.percent_labels[key] = percent

        bar_wrap = tk.Frame(card, bg=self.CARD)
        bar_wrap.pack(fill="x", padx=18, pady=(8, 6))
        bar = tk.Canvas(bar_wrap, height=10, bg="#262b35", highlightthickness=0, bd=0)
        bar.pack(fill="x")
        self.bars[key] = bar

        detail = tk.Label(card, text="", font=self.font_small, fg=self.MUTED, bg=self.CARD, anchor="w", justify="left", wraplength=330)
        detail.pack(fill="x", padx=18, pady=(0, 14))
        self.detail_labels[key] = detail

    def _auto_refresh(self) -> None:
        self.refresh(silent=True)
        self.root.after(self.interval * 1000, self._auto_refresh)

    def refresh(self, silent: bool = False) -> None:
        if self.loading:
            return
        self.loading = True
        self.refresh_btn.config(state="disabled", text="刷新中…")
        if not silent:
            self.footer_label.config(text="正在读取设备…")
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self) -> None:
        try:
            results = read_all()
        except Exception as exc:
            results = [DeviceStatus(key="error", name="错误", error=str(exc))]
        self.root.after(0, lambda: self._apply(results))

    def _apply(self, results: list[DeviceStatus]) -> None:
        for status in results:
            if status.key not in self.cards:
                continue
            self._update_card(status)
        self.loading = False
        self.refresh_btn.config(state="normal", text="立即刷新")
        self.footer_label.config(text=f"上次刷新：{datetime.now().strftime('%H:%M:%S')}")

    def _color_for(self, status: DeviceStatus) -> str:
        if status.percent is None:
            return self.MUTED
        if status.percent <= 20:
            return self.RED
        if status.percent <= 50:
            return self.YELLOW
        return self.ACCENT

    def _update_card(self, status: DeviceStatus) -> None:
        tk = self.tk
        card = self.cards[status.key]
        percent_label = self.percent_labels[status.key]
        model_label = self.model_labels[status.key]
        detail_label = self.detail_labels[status.key]
        bar = self.bars[status.key]
        dot = self.dots[status.key]

        model_label.config(
            text=status.model if status.model else ("正在查找接收器…" if not status.error else "未找到设备"),
        )
        percent_label.config(text=status.display_percent(), fg=self._color_for(status))
        if status.charging is True:
            dot.config(fg=self.BLUE)
        elif status.online and status.percent is not None:
            dot.config(fg=self.ACCENT)
        elif status.online:
            dot.config(fg=self.YELLOW)
        else:
            dot.config(fg=self.CARD_BORDER)

        detail_label.config(text=status.status_text(), fg=self.RED if status.error else self.MUTED)

        bar.delete("all")
        bar.update_idletasks()
        width = max(bar.winfo_width(), 260)
        bar.create_rectangle(0, 0, width, 10, fill="#262b35", outline="")
        if status.online and status.percent is not None:
            fill = max(0, min(100, status.percent)) / 100.0 * width
            bar.create_rectangle(0, 0, fill, 10, fill=self._color_for(status), outline="")
        elif status.online:
            bar.create_rectangle(0, 0, width * 0.25, 10, fill=self.YELLOW, outline="")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=APP_TITLE)
    parser.add_argument("--cli", action="store_true", help="只打印一次读数后退出")
    parser.add_argument("--probe", action="store_true", help="列出系统 HID 设备，便于排查 VID/PID 与 usage page")
    parser.add_argument("--interval", type=int, default=20, help="GUI 自动刷新间隔（秒）")
    args = parser.parse_args(argv)

    if args.probe:
        return run_probe()
    if args.cli:
        return run_cli()

    import tkinter as tk

    root = tk.Tk()
    BatteryPanelApp(root, interval=max(5, args.interval))
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
