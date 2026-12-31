# 桌面日历 (Light Calendar)

一款 Windows 桌面日历组件，借鉴「优效日历」设计。单文件、免安装、无需 API Key。

![日历面板](docs/screenshot-panel.png)

## 功能

| 区域 | 说明 |
|---|---|
| 日历面板 | 点击任务栏时钟弹出。公历大字 + 农历小字，上/下月日期置灰可跳转 |
| 法定假日 | 内置国务院办公厅 2025/2026 官方放假安排（含全部调休补班日） |
| 颜色规则 | 红色数字 = 休息日；蓝色小字 = 节日；青色小字 = 节气/数九；「休」徽章 = 法定节假日；「班」徽章 = 调休上班日 |
| 节日倒计时 | 自动显示距下一个法定假期的天数；假期期间显示「假期名 · 第N天」 |
| 天气 | 顶部实时温度与天气（自动定位，无需 API Key） |
| 任务栏时钟 | 通过 Windows 官方机制（注册表）让原生任务栏时钟显示「时:分:秒 周几」 |
| 通知中心拦截 | 点击时钟只弹出本日历，Windows 自带日历不再弹出（低级鼠标钩子拦截） |
| 托盘常驻 | 开机自启、时钟显示开关、界面自检等均在托盘菜单 |

## 使用方法

1. 从 [Releases](../../releases) 下载 `LightCalendar-v1.0.exe`（免安装）
2. 双击运行，托盘出现日历图标
3. 点击任务栏时钟即可弹出日历面板（Esc 或点击面板外区域关闭）

> 任务栏时钟显示秒的部分功能需要重启一次资源管理器，程序会在首次设置时自动完成（桌面会闪一下，已打开的窗口不受影响）。取消勾选托盘菜单「任务栏时钟显示秒」即可恢复系统默认格式。

## 构建

依赖：Python 3.11+、PySide6、requests、pyinstaller

```bash
pip install PySide6 requests pyinstaller
pyinstaller --noconfirm --onefile --windowed --name LightCalendar src/light_calendar.py
```

Windows 专属功能（任务栏时钟、通知中心拦截、天气定位）在非 Windows 系统上自动降级，日历核心功能跨平台可用。

## 技术要点

- 纯 PySide6 自绘 UI，无边框置顶工具窗口，DPI 缩放感知
- 低级鼠标钩子（WH_MOUSE_LL）拦截任务栏时钟点击 + UIA/任务栏兜底矩形双通道定位
- 农历/节气算法纯 Python 实现，法定假日数据内置（2025/2026 官方安排）
- 任务栏秒时钟走 Windows 官方注册表机制（`ShowSecondsInSystemClock` + `sShortTime`），原值备份可一键恢复

## 许可

MIT License
