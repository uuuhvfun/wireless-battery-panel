# 无线设备电量面板（Windows）

读取 2.4G USB 接收器的厂商 HID 查询接口，在 Windows 桌面显示设备电量。

支持/适配：

| 设备 | 识别方式 | 电量读取 |
| --- | --- | --- |
| ATK 鼠标（Compx 2.4G 接收器） | VID `0x373B`，usage page `0xFF02`，17 字节报告 | 发送查询帧 `08 04 ... 49`，读取电量百分比 + 电压 |
| Razer 旋风黑鲨 V2 Pro 2020 / 2023 | VID `0x1532`，耳机 PIDs / 产品名匹配 | 根据 HID Report Descriptor 选择经典 90 字节 feature 或 PA 帧协议；同时支持充电状态 |
| 飞智 黑武士 5 Pro | VID `0x37D7` / PID `0x2401`，usage page `0xFFA0` | 发送 33 字节 `GET_INFO` 心跳，解析电量档位（20% 步进）与充电状态 |
| 八位堂手柄（2.4G 接收器） | VID `0x2DC8`，usage page `0xFF7A` / `0xFFA0` | 尝试 Ultimate 2 查询 `81 04 21 01 00 00 06` 与 Ultimate 3C+ 查询 `81 85 C0` |

> 注意：八位堂不同型号/固件差异很大。部分型号的 2.4G 接收器在原生固件下根本不转发电量查询（只支持蓝牙显示），这种情况下程序会显示“手柄未响应/固件不提供电量”。主页只会读取，不会写入设备配置。

## 运行

需要 Windows 10/11、Python 3.10+。

双击 `run.bat`，或：

```bat
py -3 -m pip install -r requirements.txt
py -3 app.py
```

命令行测试：

```bat
py -3 app.py --cli
```

列出系统 HID 设备（排查 VID/PID/usage page）：

```bat
py -3 app.py --probe
```

## 项目结构

```
app.py                         Tkinter 桌面面板 + CLI / probe
wireless_battery/
  models.py                    设备状态数据模型
  hid_io.py                    hidapi 封装
  service.py                   并行轮询四类适配器
  atk.py                       ATK / Compx 2.4G 鼠标
  razer.py                     Razer 耳机（PA / blob / classic feature 协议）
  flydigi.py                   飞智黑武士 5 Pro
  eightbitdo.py                八位堂 2.4G 手柄
tests/test_protocols.py        协议解析单元测试
```

运行测试（无需真实设备）：

```bat
py -3 -m unittest discover -s tests -v
```

## 协议参考

协议细节来自以下公开逆向/互操作资料，本项目的 Python 实现为独立编写：

- `Techxey/atk-mouse-battery`：ATK / Compx 2.4G 接收器协议说明（MIT）
- `NikolayYaroslavcev/battery-tray`：Razer HID Report Descriptor 协议选择与 PA/blob/classic feature 读取（MIT）
- `AbdullahSAhmad/blackshark-control`、OpenRazer：BlackShark V2 Pro 控制命令
- `Zeruh31/batterybar`、`vermi5/VaderBatteryTray`、`mycelo1/vader5-tray`：飞智 Vader 5 Pro 的 `GET_INFO` 电量协议
- `MiguelSanzBr/8bitdo-ultimate2-linux`、`HeyOkay/HaloBattery` 文档：8BitDo 2.4G 查询命令与字节偏移
