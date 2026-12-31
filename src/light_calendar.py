# -*- coding: utf-8 -*-
"""
桌面日历 (Light Calendar) —— 借鉴"优效日历"的 Windows 日历组件
- 点击任务栏右下角日期时间弹出日历面板（公历+农历+节气+节日+数九+法定节假日/调休/休息日颜色区分）
- 顶部实时时钟 + Open-Meteo 免费天气
- 托盘图标：打开日历 / 开机自启 / 退出
- 单文件 PySide6 实现，PyInstaller 打包 exe
"""
import sys, os, json, ctypes, base64, threading, subprocess, time as _time
import urllib.request, urllib.error
from datetime import date, datetime, timedelta

IS_WINDOWS = (sys.platform == "win32")

# Win32 基础类型（自定义，不依赖 ctypes.wintypes——新版 Python 已移除 wintypes.LRESULT 等）
WPARAM = ctypes.c_size_t      # UINT_PTR
LPARAM = ctypes.c_ssize_t     # LONG_PTR
LRESULT = ctypes.c_ssize_t    # LONG_PTR

class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

# ---------------------------------------------------------------- Qt
from PySide6.QtCore import Qt, QTimer, QRect, QRectF, QPointF, Signal, QObject, QThread, QTime, QLocale
try:
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
except Exception:                                 # 无 QtNetwork 时跳过单实例
    QLocalServer = QLocalSocket = None
from PySide6.QtGui import (QGuiApplication, QColor, QPainter, QPen, QBrush, QFont, QFontMetricsF,
                           QPainterPath, QAction, QIcon, QPixmap, QCursor, QLinearGradient)
from PySide6.QtWidgets import (QApplication, QSystemTrayIcon, QMenu, QWidget)

APP_NAME = "桌面日历"
APP_ID = "LightCalendar"
VERSION = "1.0"

def _app_dir():
    d = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), APP_ID)
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        d = os.path.expanduser("~")
    return d

SETTINGS_FILE = os.path.join(_app_dir(), "settings.json")

def load_settings():
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def save_settings(st):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=1)
    except Exception:
        pass

# ================================================================ 节假日数据层
# 内置官方放假安排（国务院办公厅通知），兜底优先于第三方库
# 值: ("休"|"班", 节日名)
_OFFICIAL = {
    2025: {
        "01-01": ("休", "元旦"),
        "01-28": ("休", "春节"), "01-29": ("休", "春节"), "01-30": ("休", "春节"),
        "01-31": ("休", "春节"), "02-01": ("休", "春节"), "02-02": ("休", "春节"),
        "02-03": ("休", "春节"), "02-04": ("休", "春节"),
        "01-26": ("班", "春节"), "02-08": ("班", "春节"),
        "04-04": ("休", "清明节"), "04-05": ("休", "清明节"), "04-06": ("休", "清明节"),
        "05-01": ("休", "劳动节"), "05-02": ("休", "劳动节"), "05-03": ("休", "劳动节"),
        "05-04": ("休", "劳动节"), "05-05": ("休", "劳动节"),
        "04-27": ("班", "劳动节"),
        "05-31": ("休", "端午节"), "06-01": ("休", "端午节"), "06-02": ("休", "端午节"),
        "10-01": ("休", "国庆节·中秋"), "10-02": ("休", "国庆节·中秋"), "10-03": ("休", "国庆节·中秋"),
        "10-04": ("休", "国庆节·中秋"), "10-05": ("休", "国庆节·中秋"), "10-06": ("休", "国庆节·中秋"),
        "10-07": ("休", "国庆节·中秋"), "10-08": ("休", "国庆节·中秋"),
        "09-28": ("班", "国庆节·中秋"), "10-11": ("班", "国庆节·中秋"),
    },
    # 国办发明电〔2025〕7号：2026年部分节假日安排
    2026: {
        "01-01": ("休", "元旦"), "01-02": ("休", "元旦"), "01-03": ("休", "元旦"),
        "01-04": ("班", "元旦"),
        "02-15": ("休", "春节"), "02-16": ("休", "春节"), "02-17": ("休", "春节"),
        "02-18": ("休", "春节"), "02-19": ("休", "春节"), "02-20": ("休", "春节"),
        "02-21": ("休", "春节"), "02-22": ("休", "春节"), "02-23": ("休", "春节"),
        "02-14": ("班", "春节"), "02-28": ("班", "春节"),
        "04-04": ("休", "清明节"), "04-05": ("休", "清明节"), "04-06": ("休", "清明节"),
        "05-01": ("休", "劳动节"), "05-02": ("休", "劳动节"), "05-03": ("休", "劳动节"),
        "05-04": ("休", "劳动节"), "05-05": ("休", "劳动节"),
        "05-09": ("班", "劳动节"),
        "06-19": ("休", "端午节"), "06-20": ("休", "端午节"), "06-21": ("休", "端午节"),
        "09-25": ("休", "中秋节"), "09-26": ("休", "中秋节"), "09-27": ("休", "中秋节"),
        "10-01": ("休", "国庆节"), "10-02": ("休", "国庆节"), "10-03": ("休", "国庆节"),
        "10-04": ("休", "国庆节"), "10-05": ("休", "国庆节"), "10-06": ("休", "国庆节"),
        "10-07": ("休", "国庆节"),
        "09-20": ("班", "国庆节"), "10-10": ("班", "国庆节"),
    },
}

from lunar_python import Solar
try:
    from lunar_python.util import HolidayUtil as _HU
except Exception:
    _HU = None

_holiday_cache = {}
_ONLINE_HOLIDAYS = {}          # 在线刷新的官方安排（优先于内置表）
_holiday_lock = threading.Lock()

def holiday_of(d):
    """返回 (kind, name)：kind in {"休","班"}，非法定日返回 None"""
    key = "%04d-%02d-%02d" % (d.year, d.month, d.day)
    with _holiday_lock:
        if key in _holiday_cache:
            return _holiday_cache[key]
    res = None
    tbl = _ONLINE_HOLIDAYS.get(d.year) or _OFFICIAL.get(d.year)
    if tbl and key[5:] in tbl:
        res = tbl[key[5:]]
    elif _HU is not None:
        try:
            h = _HU.getHoliday(key)
            if h is not None:
                nm = h.getName() or "法定假日"
                if nm.endswith("节") and nm not in ("劳动节", "清明节", "青年节"):
                    nm = nm[:-1]
                res = ("班" if h.isWork() else "休", nm)
        except Exception:
            pass
    if len(_holiday_cache) > 4000:
        _holiday_cache.clear()
    with _holiday_lock:
        _holiday_cache[key] = res
    return res

# 自定义纪念节日（公历），补齐第三方库缺失的条目
_EXTRA_FEST = {
    (12, 20): "澳门回归",
    (12, 26): "毛泽东诞辰",
    (7, 1): "建党节",
    (8, 1): "建军节",
    (3, 12): "植树节",
    (5, 4): "青年节",
    (7, 11): "人口日",
    (9, 3): "抗战胜利日",
    (12, 4): "国家宪法日",
}
_FEST_CLEAN = {"元旦节": "元旦", "国庆节·中秋": "国庆·中秋"}
_SOLAR_WHITELIST = {"元旦", "元旦节", "情人节", "妇女节", "劳动节", "青年节", "儿童节",
                    "建党节", "建军节", "教师节", "国庆节", "平安夜", "圣诞节"}

def festival_of(d, solar, lunar):
    """显示用节日/节气/数九文本 + 类型(color key)"""
    jq = lunar.getJieQi()
    if jq:
        return jq, "jieqi"
    lf = lunar.getFestivals()          # 传统节日: 春节/除夕/端午/中秋...
    if lf:
        return lf[0], "festival"
    sf = [x for x in solar.getFestivals() if x in _SOLAR_WHITELIST]
    if sf:
        nm = sf[0]
        return _FEST_CLEAN.get(nm, nm), "festival"
    nm = _EXTRA_FEST.get((d.month, d.day))
    if nm:
        return nm, "festival"
    sj = lunar.getShuJiu()             # 数九，仅在每九第一天显示
    if sj is not None and sj.getIndex() == 1:
        return sj.toString(), "jieqi"
    return None, None

# 农历月名显示
_MONTH_CN = {1: "正月", 11: "冬月", 12: "腊月"}

def lunar_month_name(lunar):
    m = lunar.getMonthInChinese()
    leap = "闰" if lunar.getMonth() < 0 else ""
    base = _MONTH_CN.get(abs(lunar.getMonth()))
    if base:
        return leap + base
    return leap + m + "月"

def lunar_day_name(lunar):
    if lunar.getDay() == 1:
        return lunar_month_name(lunar)
    return lunar.getDayInChinese()

WEEK_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

def day_cell_info(d, today):
    """某天的绘制信息"""
    solar = Solar.fromYmd(d.year, d.month, d.day)
    lunar = solar.getLunar()
    legal = holiday_of(d)
    is_weekend = d.weekday() >= 5          # 周六/周日
    badge = None
    if legal:
        badge = legal[0]
    elif is_weekend:
        badge = "休"
    if d == today:
        num_color = "#ffffff"
    elif badge == "班":
        num_color = "#e8ecf1"              # 调休上班日按工作日显示
    elif is_weekend or badge == "休":
        num_color = "#ff5c5c"
    else:
        num_color = "#e8ecf1"
    text, ttype = festival_of(d, solar, lunar)
    if not text:
        text, ttype = lunar_day_name(lunar), "lunar"
    sub_color = {"festival": "#5aa7ff", "jieqi": "#3fd0c0", "lunar": "#98a2ad"}[ttype]
    if d == today:
        sub_color = "#cfe0ff"
    lunar_txt = (lunar_month_name(lunar) + lunar.getDayInChinese()) if lunar.getDay() != 1 else lunar_month_name(lunar)
    return {
        "num": str(d.day),
        "sub": text,
        "sub_color": sub_color,
        "num_color": num_color,
        "badge": badge,
        "is_today": d == today,
        "lunar_full": "%d月%d日 %s · %s" % (d.month, d.day, WEEK_CN[d.weekday()], lunar_txt),
    }

# ================================================================ 节日倒计时
_countdown_cache = {"date": None, "val": None}

def holiday_countdown(today):
    """距下一个法定假期的倒计时文案：
      假期中 → "元旦 · 第2天"；未到 → "距元旦 3天"；45 天内无假期 → None
    """
    if _countdown_cache["date"] == today:
        return _countdown_cache["val"]
    val = None
    h_today = holiday_of(today)
    if h_today and h_today[0] == "休":
        start = today
        d = today - timedelta(days=1)
        n = 1
        while n < 30:
            h = holiday_of(d)
            if not (h and h[0] == "休"):
                break
            start = d
            n += 1
            d -= timedelta(days=1)
        days = (today - start).days + 1
        if days == 1:
            val = h_today[1] + " · 今天开始"
        else:
            val = h_today[1] + " · 第%d天" % days
    else:
        for delta in range(1, 46):
            d = today + timedelta(days=delta)
            h = holiday_of(d)
            if h and h[0] == "休":
                prev = holiday_of(d - timedelta(days=1))
                if prev and prev[0] == "休":
                    continue
                val = "距%s %d天" % (h[1], delta)
                break
    _countdown_cache["date"] = today
    _countdown_cache["val"] = val
    return val

# ================================================================ 天气
WMO = {
    0: ("晴", "sunny"), 1: ("大致晴", "cloudy"), 2: ("多云", "partly"), 3: ("阴", "overcast"),
    45: ("雾", "fog"), 48: ("雾凇", "fog"),
    51: ("毛毛雨", "rain"), 53: ("毛毛雨", "rain"), 55: ("毛毛雨", "rain"),
    56: ("冻雨", "rain"), 57: ("冻雨", "rain"),
    61: ("小雨", "rain"), 63: ("中雨", "rain"), 65: ("大雨", "rain"),
    66: ("冻雨", "rain"), 67: ("冻雨", "rain"),
    71: ("小雪", "snow"), 73: ("中雪", "snow"), 75: ("大雪", "snow"), 77: ("雪粒", "snow"),
    80: ("阵雨", "rain"), 81: ("阵雨", "rain"), 82: ("强阵雨", "rain"),
    85: ("阵雪", "snow"), 86: ("阵雪", "snow"),
    95: ("雷阵雨", "thunder"), 96: ("雷阵雨", "thunder"), 99: ("雷阵雨", "rain"),
}

class WeatherService(QObject):
    fetched = Signal(object)      # dict(city, temp, desc, icon, hi, lo) 或 None

    def __init__(self):
        super().__init__()
        self._stop = False
        self._gen = 0

    def start(self):
        t = threading.Thread(target=self._loop, daemon=True)
        t.start()

    def refresh(self):
        self._gen += 1

    def _loop(self):
        while not self._stop:
            gen = self._gen
            data = self._fetch()
            if data:
                self.fetched.emit(data)
                for _ in range(180):              # 30 分钟
                    if self._stop or self._gen != gen:
                        break
                    _time.sleep(10)
            else:
                self.fetched.emit(None)
                for _ in range(6):                # 1 分钟后重试
                    if self._stop or self._gen != gen:
                        break
                    _time.sleep(10)

    def _http(self, url, timeout=5):
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 LightCalendar"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def _fetch(self):
        # 1) 定位
        lat, lon, city = None, None, ""
        try:
            j = self._http("http://ip-api.com/json/?fields=city,lat,lon&lang=zh-CN", 4)
            lat, lon, city = j.get("lat"), j.get("lon"), j.get("city") or ""
        except Exception:
            pass
        if lat is None:
            try:
                j = self._http("https://ipapi.co/json/", 4)
                lat, lon, city = j.get("latitude"), j.get("longitude"), j.get("city") or ""
            except Exception:
                pass
        if lat is None:                          # 兜底：北京
            lat, lon, city = 39.9042, 116.4074, "北京"
        # 2) 天气
        try:
            url = ("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
                   "&current=temperature_2m,weather_code"
                   "&daily=temperature_2m_max,temperature_2m_min&forecast_days=1&timezone=auto"
                   % (lat, lon))
            j = self._http(url, 6)
            cur = j["current"]
            code = int(cur.get("weather_code", 0))
            desc, icon = WMO.get(code, ("", "unknown"))
            daily = j.get("daily", {})
            hi = daily.get("temperature_2m_max", [None])[0]
            lo = daily.get("temperature_2m_min", [None])[0]
            return {"city": city, "temp": round(cur.get("temperature_2m")),
                    "desc": desc, "icon": icon, "hi": round(hi) if hi is not None else None,
                    "lo": round(lo) if lo is not None else None}
        except Exception:
            return None

# ================================================================ 天气图标（QPainter 静态绘制）
def paint_weather_icon(p, cx, cy, r, kind):
    """以 (cx,cy) 为中心，r 为半径绘制天气图标"""
    def cloud(dx=0, dy=0, s=1.0, col="#b9c5d4"):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(col))
        path = QPainterPath()
        path.setFillRule(Qt.WindingFill)
        path.addEllipse(QPointF(cx + dx - r * 0.30 * s, cy + dy + r * 0.10 * s), r * 0.34 * s, r * 0.34 * s)
        path.addEllipse(QPointF(cx + dx + r * 0.05 * s, cy + dy - r * 0.08 * s), r * 0.44 * s, r * 0.44 * s)
        path.addEllipse(QPointF(cx + dx + r * 0.42 * s, cy + dy + r * 0.10 * s), r * 0.30 * s, r * 0.30 * s)
        path.addRoundedRect(QRectF(cx + dx - r * 0.42 * s, cy + dy + r * 0.10 * s,
                                   r * 1.05 * s, r * 0.34 * s), r * 0.15 * s, r * 0.15 * s)
        p.drawPath(path)

    def sun(dx=0, dy=0, s=1.0, col="#ffd257"):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(col))
        p.drawEllipse(QPointF(cx + dx, cy + dy), r * 0.34 * s, r * 0.34 * s)
        pen = QPen(QColor(col), r * 0.10 * s)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        for i in range(8):
            a = i * 45 * 3.14159265 / 180
            x1 = cx + dx + (r * 0.48 * s) * _cos(a)
            y1 = cy + dy + (r * 0.48 * s) * _sin(a)
            x2 = cx + dx + (r * 0.62 * s) * _cos(a)
            y2 = cy + dy + (r * 0.62 * s) * _sin(a)
            p.drawLine(QPointF(x1, y1), QPointF(x2, y2))

    if kind == "sunny":
        sun()
    elif kind == "partly":
        sun(r * 0.35, -r * 0.35, 0.8)
        cloud(r * 0.12, r * 0.12, 0.85)
    elif kind == "cloudy":
        cloud(r * 0.18, -r * 0.16, 0.62, "#9fb0c2")
        cloud()
    elif kind == "overcast":
        cloud(-r * 0.15, -r * 0.14, 0.6, "#8b9aac")
        cloud(r * 0.15, r * 0.14, 0.85, "#a9b6c6")
    elif kind == "rain":
        cloud(0, -r * 0.14, 0.95)
        pen = QPen(QColor("#6db8ff"), r * 0.10)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        for i, ox in enumerate((-0.30, 0.0, 0.30)):
            x = cx + r * ox
            y1 = cy + r * 0.30
            y2 = cy + r * 0.62
            p.drawLine(QPointF(x, y1), QPointF(x - r * 0.08, y2))
    elif kind == "snow":
        cloud(0, -r * 0.14, 0.95)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#cfe8ff"))
        for ox in (-0.30, 0.0, 0.30):
            p.drawEllipse(QPointF(cx + r * ox, cy + r * 0.46), r * 0.09, r * 0.09)
    elif kind == "thunder":
        cloud(0, -r * 0.18, 0.95)
        path = QPainterPath()
        path.setFillRule(Qt.WindingFill)
        x0, y0 = cx - r * 0.05, cy + r * 0.18
        path.moveTo(x0, y0)
        path.lineTo(x0 + r * 0.18, y0)
        path.lineTo(x0 + r * 0.02, y0 + r * 0.34)
        path.lineTo(x0 + r * 0.14, y0 + r * 0.36)
        path.lineTo(x0 - r * 0.10, y0 + r * 0.72)
        path.lineTo(x0 - r * 0.02, y0 + r * 0.34)
        path.lineTo(x0 - r * 0.16, y0 + r * 0.32)
        path.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ffd257"))
        p.drawPath(path)
    elif kind == "fog":
        cloud(0, -r * 0.18, 0.9, "#a9b6c6")
        pen = QPen(QColor("#c3cedb"), r * 0.09)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(cx - r * 0.5, cy + r * 0.34), QPointF(cx + r * 0.5, cy + r * 0.34))
        p.drawLine(QPointF(cx - r * 0.34, cy + r * 0.62), QPointF(cx + r * 0.44, cy + r * 0.62))
    else:
        cloud()

def _sin(a): 
    import math; return math.sin(a)
def _cos(a):
    import math; return math.cos(a)

# ================================================================ 在线节假日刷新（静默，失败回退内置官方表）
class HolidayRefresher(QObject):
    fetched = Signal(dict)

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            data = self._fetch()
            if data:
                self.fetched.emit(data)
                _time.sleep(86400)                # 成功后 24h 再刷
            else:
                _time.sleep(21600)                # 失败 6h 后重试

    def _fetch(self):
        years = sorted({date.today().year, date.today().year + 1})
        merged = {}
        for y in years:
            try:
                req = urllib.request.Request(
                    "https://timor.tech/api/holiday/year/%d" % y,
                    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                           "AppleWebKit/537.36 (KHTML, like Gecko) "
                                           "Chrome/120.0 Safari/537.36"})
                with urllib.request.urlopen(req, timeout=8) as r:
                    j = json.loads(r.read().decode("utf-8"))
                if j.get("code") != 0:
                    return {}
                for k, v in (j.get("holiday") or {}).items():
                    kind = "休" if v.get("holiday") else "班"
                    nm = (v.get("name") or "").strip() or "法定假日"
                    merged.setdefault(y, {})[k] = (kind, nm)
            except Exception:
                return {}
        return merged

# ================================================================ 应用图标（base64 PNG，内嵌）
_APP_ICON_B64 = ""   # 由 build 脚本注入 / 运行时用 _make_icon() 程序化生成

def _make_icon_pixmap():
    pm = QPixmap(256, 256)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(0, 0, 0, 256)
    g.setColorAt(0, QColor("#3d7bff"))
    g.setColorAt(1, QColor("#1d4ed8"))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(g))
    p.drawRoundedRect(QRectF(16, 24, 224, 216), 40, 40)
    p.setBrush(QColor("#ff5c5c"))
    p.drawRoundedRect(QRectF(16, 24, 224, 64), 40, 40)
    p.setBrush(QColor("#e8ecf1"))
    p.drawRoundedRect(QRectF(56, 8, 20, 44), 8, 8)
    p.drawRoundedRect(QRectF(180, 8, 20, 44), 8, 8)
    f = QFont("Arial", 92, QFont.Bold)
    p.setFont(f)
    p.setPen(QColor("#ffffff"))
    p.drawText(QRectF(16, 88, 224, 152), Qt.AlignCenter, "31")
    p.end()
    return pm

def get_app_icon():
    if _APP_ICON_B64:
        pm = QPixmap()
        if pm.loadFromData(base64.b64decode(_APP_ICON_B64)):
            return QIcon(pm)
    return QIcon(_make_icon_pixmap())

# ================================================================ 日历面板
PANEL_W, PANEL_H = 400, 584
# 布局常量
H_HEADER = 112
H_NAV = 42
H_WEEK = 32
H_FOOT = 26
GRID_TOP = H_HEADER + H_NAV + H_WEEK            # 186
ROW_H = 62
CELLS = 42

# 点击区（面板逻辑坐标）
R_PREV = QRect(56, H_HEADER + 2, 34, 38)
R_TITLE = QRect(90, H_HEADER + 2, 152, 38)
R_NEXT = QRect(242, H_HEADER + 2, 34, 38)
R_TODAY = QRect(306, H_HEADER + 6, 74, 30)
R_CLOSE = QRect(PANEL_W - 34, 8, 26, 26)

def _font(family_px, weight=QFont.Normal, family=None):
    f = QFont(family or "Microsoft YaHei UI")
    f.setPixelSize(family_px)
    f.setWeight(QFont.Normal if weight == QFont.Normal else weight)
    return f

class CalendarPanel(QWidget):
    """无边框深色日历面板，整卡 QPainter 绘制"""
    def __init__(self, settings):
        super().__init__(None)
        self.settings = settings
        self.setWindowTitle(APP_NAME)
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.resize(PANEL_W, PANEL_H)
        self.setMouseTracking(True)

        self.view_year, self.view_month = 0, 0
        self.weather = None
        self._drag_off = None
        self.cells = []                      # [(date, dim)]
        self.today = date.today()

        self.setFixedSize(PANEL_W, PANEL_H)
        self.jump_to(date.today())

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._on_tick)
        self.timer.start(250)              # 250ms 刷新对齐秒边界（1000ms 相位漂移会造成跳秒）

    # ---------- 月份导航 ----------
    def jump_to(self, d):
        self.view_year, self.view_month = d.year, d.month
        self._rebuild()

    def _shift(self, n):
        y, m = self.view_year, self.view_month + n
        if m < 1: y, m = y - 1, 12
        if m > 12: y, m = y + 1, 1
        self.view_year, self.view_month = y, m
        self._rebuild()

    def _rebuild(self):
        self.today = date.today()
        first = date(self.view_year, self.view_month, 1)
        offset = first.weekday()             # Monday=0
        start = first - timedelta(days=offset)
        self.cells = [(start + timedelta(days=i), (start + timedelta(days=i)).month != self.view_month)
                      for i in range(CELLS)]
        self.update()

    def _on_tick(self):
        if not self.isVisible():
            return                          # 面板隐藏时休眠，不消耗 CPU
        d = date.today()
        if d != self.today:
            self.jump_to(d)
        self.update()

    def set_weather(self, w):
        self.weather = w
        self.update()

    # ---------- 显示/隐藏 ----------
    def show_at(self, clock_rect_phys, dpr):
        geo = self.frameGeometry()
        scr = QGuiApplication.primaryScreen().availableGeometry()
        if clock_rect_phys:
            x = (clock_rect_phys[0] + clock_rect_phys[2]) / dpr - PANEL_W   # 右缘对齐时钟右缘
            y = clock_rect_phys[1] / dpr - PANEL_H - 8
        else:
            x = scr.right() - PANEL_W - 8
            y = scr.bottom() - PANEL_H - 8
        dx = self.settings.get("anchor_dx", 0)
        dy = self.settings.get("anchor_dy", 0)
        x, y = x + dx, y + dy
        x = max(scr.left(), min(x, scr.right() - PANEL_W))
        y = max(scr.top(), min(y, scr.bottom() - PANEL_H))
        self.move(int(x), int(y))
        self.show()
        self.raise_()
        self.activateWindow()

    # ---------- 事件 ----------
    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            app_ref().hide_panel()
        else:
            super().keyPressEvent(e)

    def mousePressEvent(self, e):
        pos = e.position().toPoint()
        if e.button() == Qt.LeftButton:
            if R_CLOSE.contains(pos):
                app_ref().hide_panel(); return
            if R_PREV.contains(pos):
                self._shift(-1); return
            if R_NEXT.contains(pos):
                self._shift(1); return
            if R_TODAY.contains(pos):
                self.jump_to(date.today()); return
            if R_TITLE.contains(pos):
                self._show_menu(); return
            if pos.y() < H_HEADER or pos.y() < GRID_TOP:
                self._drag_off = pos - self.frameGeometry().topLeft()
                return
            if pos.y() >= GRID_TOP:
                # 点击非当月格子跳月
                col, row = pos.x() * 7 // PANEL_W, (pos.y() - GRID_TOP) // ROW_H
                idx = int(row * 7 + col)
                if 0 <= idx < CELLS and self.cells[idx][1]:
                    self.jump_to(self.cells[idx][0])
                    return
        self._drag_off = None

    def mouseMoveEvent(self, e):
        if self._drag_off is not None:
            g = e.globalPosition().toPoint() - self._drag_off
            self.move(g)
            self._moved = True
            # 同步钩子用的物理矩形（用面板所在屏 DPR）
            rt = getattr(app_ref(), "router", None)
            if rt is not None:
                dpr = app_ref()._panel_dpr()
                fg = self.frameGeometry()
                rt.panel_phys = [fg.x() * dpr, fg.y() * dpr, fg.width() * dpr, fg.height() * dpr]

    def mouseReleaseEvent(self, e):
        if self._drag_off is not None and getattr(self, "_moved", False):
            self._drag_off = None
            self._moved = False
            scr = QGuiApplication.primaryScreen().availableGeometry()
            geo = self.frameGeometry().topLeft()
            base = self._base_pos()
            self.settings["anchor_dx"] = int(geo.x() - base.x())
            self.settings["anchor_dy"] = int(geo.y() - base.y())
            save_settings(self.settings)
        self._drag_off = None

    def _base_pos(self):
        clock = getattr(app_ref(), "clock_rect", None)
        dpr = QGuiApplication.primaryScreen().devicePixelRatio()
        scr = QGuiApplication.primaryScreen().availableGeometry()
        if clock:
            x = (clock[0] + clock[2]) / dpr - PANEL_W
            y = clock[1] / dpr - PANEL_H - 8
        else:
            x = scr.right() - PANEL_W - 8
            y = scr.bottom() - PANEL_H - 8
        x = max(scr.left(), min(x, scr.right() - PANEL_W))
        y = max(scr.top(), min(y, scr.bottom() - PANEL_H))
        from PySide6.QtCore import QPoint
        return QPoint(int(x), int(y))

    def _show_menu(self):
        m = QMenu(self)
        y0, y1 = self.today.year - 1, self.today.year + 1
        for y in range(y1, y0 - 1, -1):
            sub = m.addMenu("%d年" % y)
            for mo in range(1, 13):
                act = sub.addAction("%d月" % mo)
                act.triggered.connect(lambda _=False, yy=y, mm=mo: self.jump_to(date(yy, mm, 1)))
        # 弹在标题下方
        m.exec(self.mapToGlobal(R_TITLE.bottomLeft()))

    def leaveEvent(self, e):
        self.setCursor(Qt.ArrowCursor)
        super().leaveEvent(e)

    def mouseDoubleClickEvent(self, e):
        pos = e.position().toPoint()
        if pos.y() >= GRID_TOP:
            col = pos.x() * 7 // PANEL_W
            row = (pos.y() - GRID_TOP) // ROW_H
            idx = int(row * 7 + col)
            if 0 <= idx < CELLS:
                pass  # 保留：未来可加提醒/备注

    # ---------- 绘制 ----------
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        # 卡片底
        p.setPen(QPen(QColor(255, 255, 255, 28), 1))
        p.setBrush(QColor("#1c2130"))
        p.drawRoundedRect(QRectF(0.5, 0.5, PANEL_W - 1, PANEL_H - 1), 16, 16)

        self._paint_header(p)
        self._paint_nav(p)
        self._paint_grid(p)
        self._paint_footer(p)
        p.end()

    def _paint_header(self, p):
        now = QTime.currentTime()
        tstr = now.toString("HH:mm:ss")
        d = self.today
        info = day_cell_info(d, d)
        # 大时间
        p.setPen(QColor("#f2f5f9"))
        p.setFont(_font(38, QFont.Bold))
        p.drawText(QRect(22, 8, 250, 54), Qt.AlignLeft | Qt.AlignVCenter, tstr)
        # 日期 + 农历
        p.setPen(QColor("#98a2ad"))
        p.setFont(_font(13))
        p.drawText(QRect(24, 62, 240, 24), Qt.AlignLeft | Qt.AlignVCenter, info["lunar_full"])
        # 节日倒计时
        cd = holiday_countdown(d)
        if cd:
            p.setPen(QColor("#5aa7ff"))
            p.setFont(_font(11, QFont.DemiBold))
            p.drawText(QRect(PANEL_W - 138, 62, 118, 24), Qt.AlignRight | Qt.AlignVCenter, cd)
        # 关闭按钮
        p.setPen(QPen(QColor("#7c8695"), 1.6))
        cx, cy = R_CLOSE.center().x(), R_CLOSE.center().y()
        p.drawLine(cx - 5, cy - 5, cx + 5, cy + 5)
        p.drawLine(cx - 5, cy + 5, cx + 5, cy - 5)
        # 天气
        if self.weather:
            w = self.weather
            paint_weather_icon(p, PANEL_W - 86, 29, 13, w.get("icon", "unknown"))
            p.setPen(QColor("#f2f5f9"))
            p.setFont(_font(17, QFont.Bold))
            p.drawText(QRect(PANEL_W - 68, 16, 54, 26), Qt.AlignLeft | Qt.AlignVCenter, "%d°" % w["temp"])
            p.setPen(QColor("#98a2ad"))
            p.setFont(_font(11))
            rng = ""
            if w.get("hi") is not None and w.get("lo") is not None:
                rng = " %d°/%d°" % (w["lo"], w["hi"])
            txt = (w["desc"] or "") + rng
            p.drawText(QRect(PANEL_W - 118, 42, 100, 16), Qt.AlignRight | Qt.AlignVCenter, txt)
        else:
            p.setPen(QColor("#98a2ad"))
            p.setFont(_font(13))
            p.drawText(QRect(PANEL_W - 96, 20, 80, 26), Qt.AlignLeft | Qt.AlignVCenter, "--°")
            p.setFont(_font(10))
            p.drawText(QRect(PANEL_W - 118, 46, 100, 18), Qt.AlignRight | Qt.AlignVCenter, "天气获取中")

    def _paint_nav(self, p):
        # ‹ ›
        p.setPen(QColor("#e8ecf1"))
        f = _font(16, QFont.Bold)
        p.setFont(f)
        p.drawText(R_PREV, Qt.AlignCenter, "‹")
        p.drawText(R_NEXT, Qt.AlignCenter, "›")
        # 标题
        p.setPen(QColor("#f2f5f9"))
        p.setFont(_font(15, QFont.Bold))
        p.drawText(R_TITLE, Qt.AlignCenter, "%d年%d月" % (self.view_year, self.view_month))
        # 今天按钮
        is_cur = (self.view_year == self.today.year and self.view_month == self.today.month)
        p.setPen(QPen(QColor("#3aa0ff") if not is_cur else QColor(255, 255, 255, 36), 1))
        p.setBrush(QColor("#2b3550") if not is_cur else Qt.NoBrush)
        p.drawRoundedRect(R_TODAY, 15, 15)
        p.setPen(QColor("#7fb9ff") if not is_cur else QColor("#8a93a1"))
        p.setFont(_font(12))
        p.drawText(R_TODAY, Qt.AlignCenter, "今天")

    def _paint_grid(self, p):
        # 星期表头
        p.setPen(QColor("#7c8695"))
        p.setFont(_font(12))
        for i, nm in enumerate("一二三四五六日"):
            r = QRect(int(i * PANEL_W / 7), H_HEADER + H_NAV, PANEL_W // 7, H_WEEK)
            p.drawText(r, Qt.AlignCenter, nm)
        # 日期格子
        for idx, (d, dim) in enumerate(self.cells):
            info = day_cell_info(d, self.today)
            cx0 = int(idx % 7 * PANEL_W / 7)
            cy0 = GRID_TOP + int(idx // 7) * ROW_H
            cell = QRect(cx0, cy0, PANEL_W // 7, ROW_H)
            cxc = cell.center().x()
            if dim:
                p.setOpacity(0.38)
            if info["is_today"]:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#2b6bff"))
                p.drawEllipse(QPointF(cxc, cy0 + 21), 17, 17)
            # 日数字
            p.setPen(QColor(info["num_color"]))
            p.setFont(_font(16, QFont.Bold if info["is_today"] else QFont.DemiBold))
            p.drawText(QRect(cell.left(), cy0 + 4, cell.width(), 34), Qt.AlignCenter, info["num"])
            # 小字
            p.setPen(QColor(info["sub_color"]))
            p.setFont(_font(10))
            p.drawText(QRect(cell.left(), cy0 + 36, cell.width(), 16), Qt.AlignCenter, info["sub"])
            # 休/班徽章
            if info["badge"]:
                bx, by = cell.right() - 20, cy0 + 5
                br = QRect(bx, by, 16, 13)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#ff9f43") if info["badge"] == "班" else QColor("#3aa0ff"))
                p.drawRoundedRect(br, 3, 3)
                p.setPen(QColor("#ffffff"))
                p.setFont(_font(9, QFont.Bold))
                p.drawText(br, Qt.AlignCenter, info["badge"])
            if dim:
                p.setOpacity(1.0)

    def _paint_footer(self, p):
        p.setPen(QColor("#5f6b7a"))
        p.setFont(_font(10))
        txt = "红=休息 · 蓝=节日 · 青=节气 · 休=法定假 · 班=调休上班 · Esc 关闭"
        p.drawText(QRect(0, PANEL_H - H_FOOT, PANEL_W, H_FOOT - 6), Qt.AlignCenter, txt)

# ================================================================ 原生任务栏时钟（注册表方案：显示 时:分:秒 + 周几）
# Windows 官方机制：HKCU\...\Advanced\ShowSecondsInSystemClock=1 让任务栏时间带秒；
# HKCU\Control Panel\International\sShortTime 控制时间格式（可加周几 ddd）。
# 相比覆盖层方案：零遮挡、零 z 序战争、Explorer 原生渲染，100% 可靠。原值记录可随时恢复。

def _reg_read(path, name):
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path)
        try:
            v, t = winreg.QueryValueEx(k, name)
            return v, t
        finally:
            winreg.CloseKey(k)
    except FileNotFoundError:
        return None, None
    except Exception:
        return None, None

def _reg_write(path, name, value, vtype):
    try:
        import winreg
        k = winreg.CreateKey(winreg.HKEY_CURRENT_USER, path)
        try:
            winreg.SetValueEx(k, name, 0, vtype, value)
        finally:
            winreg.CloseKey(k)
        return True
    except Exception as e:
        _write_log("reg write fail %s\\%s: %r" % (path, name, e))
        return False

def _reg_delete(path, name):
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE)
        try:
            winreg.DeleteValue(k, name)
        finally:
            winreg.CloseKey(k)
        return True
    except Exception:
        return False

def _broadcast_settings():
    """广播系统设置变更，让 Explorer 立即重读时间格式"""
    if not IS_WINDOWS:
        return
    try:
        user32 = ctypes.windll.user32
        HWND_BROADCAST, WM_SETTINGCHANGE, SMTO_ABORTIFHUNG = 0xFFFF, 0x001A, 0x0002
        res = ctypes.c_ulong(0)
        for section in ("International", "Explorer\\Advanced", "TraySettings"):
            buf = ctypes.create_unicode_buffer(section)
            user32.SendMessageTimeoutW(HWND_BROADCAST, WM_SETTINGCHANGE, 0,
                                       ctypes.cast(buf, ctypes.c_void_p),
                                       SMTO_ABORTIFHUNG, 1000, ctypes.byref(res))
    except Exception:
        pass

def _restart_explorer():
    """重启资源管理器（秒数设置需要它生效；桌面会闪一下，窗口不受影响）"""
    if not IS_WINDOWS:
        return
    try:
        import subprocess
        subprocess.Popen(["taskkill", "/f", "/im", "explorer.exe"],
                         creationflags=0x08000000)  # CREATE_NO_WINDOW
        _time.sleep(1.2)
        subprocess.Popen(["explorer.exe"], creationflags=0x08000000)
        _write_log("explorer restarted")
    except Exception as e:
        _write_log("explorer restart fail: %r" % e)

def _native_clock_format(base_fmt):
    """把原时间格式改造为 时:分:秒 + 周几（保留 12h 的 AM/PM 位置）"""
    fmt = (base_fmt or "HH:mm").strip() or "HH:mm"
    if "ss" not in fmt:
        i = fmt.find("mm")
        if i >= 0:
            fmt = fmt[:i + 2] + ":ss" + fmt[i + 2:]
        else:
            fmt = fmt + ":ss"
    if "ddd" not in fmt.lower():
        fmt = fmt + " ddd"
    return fmt

def _apply_native_clock(app, enable):
    """开启：检测注册表格式，未达标则写入（秒+周几）并广播；写入发生时自动重启 Explorer
    确保生效（一次性，注册表已达标则不再重启）。关闭：恢复用户原始设置。"""
    if not IS_WINDOWS:
        return
    P_ADV = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
    P_INTL = r"Control Panel\International"
    try:
        if enable:
            cur_fmt, _ = _reg_read(P_INTL, "sShortTime")
            cur_sec, _ = _reg_read(P_ADV, "ShowSecondsInSystemClock")
            target_fmt = _native_clock_format(cur_fmt)
            need_write = (cur_fmt != target_fmt) or (cur_sec != 1)
            if need_write:
                # 仅首次启用时记录原值，用于恢复
                if app is not None and not app.settings.get("_native_orig_fmt"):
                    app.settings["_native_orig_fmt"] = cur_fmt if cur_fmt else ""
                    app.settings["_native_orig_sec"] = cur_sec
                    save_settings(app.settings)
                ok1 = _reg_write(P_INTL, "sShortTime", target_fmt, winreg_type_str())
                ok2 = _reg_write(P_ADV, "ShowSecondsInSystemClock", 1, winreg_type_dword())
                _broadcast_settings()
                _write_log("native clock ON: cur=%r -> target=%r, sec flag=%r -> 1, ok=%s/%s"
                           % (cur_fmt, target_fmt, cur_sec, ok1, ok2))
                if (ok1 or ok2) and (app is None or not getattr(app, "smoke", False)):
                    # 秒数开关需要 Explorer 重启才渲染；格式广播虽即时，但一并重启确保万无一失
                    _write_log("native clock: auto-restart explorer")
                    _restart_explorer()
            else:
                _write_log("native clock already OK: fmt=%r sec=%r (no write, no restart)"
                           % (cur_fmt, cur_sec))
        else:
            orig_fmt = app.settings.get("_native_orig_fmt") if app is not None else ""
            if orig_fmt:
                _reg_write(P_INTL, "sShortTime", orig_fmt, winreg_type_str())
            else:
                _reg_write(P_INTL, "sShortTime", "HH:mm", winreg_type_str())
            orig_sec = app.settings.get("_native_orig_sec") if app is not None else 0
            if orig_sec is None:
                _reg_delete(P_ADV, "ShowSecondsInSystemClock")
            else:
                _reg_write(P_ADV, "ShowSecondsInSystemClock", int(orig_sec) if orig_sec else 0,
                           winreg_type_dword())
            _broadcast_settings()
            _write_log("native clock OFF: restored fmt=%r sec=%r" % (orig_fmt, orig_sec))
    except Exception as e:
        _write_log("native clock error: %r" % e)

def winreg_type_str():
    import winreg
    return winreg.REG_SZ

def winreg_type_dword():
    import winreg
    return winreg.REG_DWORD

# ================================================================ 任务栏秒时钟（覆盖原生时钟显示 HH:mm:ss）
_user32_typed = [False]

def _setup_user32_types():
    """显式声明句柄为 c_void_p：防止 >0x7FFFFFFF 的窗口句柄经 c_int 溢出为负导致 API 静默失败"""
    if _user32_typed[0]:
        return
    u = ctypes.windll.user32
    u.FindWindowExW.restype = ctypes.c_void_p
    u.FindWindowExW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p]
    u.SetParent.restype = ctypes.c_void_p
    u.SetParent.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    u.GetParent.restype = ctypes.c_void_p
    u.GetParent.argtypes = [ctypes.c_void_p]
    u.SetWindowPos.restype = ctypes.c_int
    u.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p] + [ctypes.c_int] * 4 + [ctypes.c_uint]
    u.MoveWindow.restype = ctypes.c_int
    u.MoveWindow.argtypes = [ctypes.c_void_p] + [ctypes.c_int] * 4 + [ctypes.c_int]
    u.GetWindowRect.restype = ctypes.c_int
    u.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(RECT)]
    u.IsWindowVisible.restype = ctypes.c_int
    u.IsWindowVisible.argtypes = [ctypes.c_void_p]
    _user32_typed[0] = True

class ClockOverlay(QWidget):
    """贴在任务栏时钟上的自绘时钟：显示时:分:秒，不拦截鼠标（点击穿透到原生按钮）。
    窗口 SetParent 到 Shell_TrayWnd 内（TrafficMonitor 同款），z 序永远跟随任务栏、不会被盖住；
    背景色取样任务栏真实屏幕像素，视觉上无缝替换。reparent 失败则回退置顶窗口模式。"""
    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)   # 显示时不抢焦点
        if IS_WINDOWS:
            try:
                _setup_user32_types()
            except Exception:
                pass
        self._rect = None           # 物理 px（屏幕坐标）
        self._dpr = 1.0
        self._bg = QColor("#202020")
        self._fg = QColor("#ffffff")
        self._enabled = True
        self._hwnd = None
        self._tray_hwnd = None
        self._reparented = False
        self._last_topmost = 0.0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(250)

    def set_enabled(self, on):
        self._enabled = bool(on)
        if not on:
            self.hide()
        elif self._rect:
            self._apply()

    def set_rect(self, rect_phys, dpr):
        self._rect = rect_phys
        self._dpr = dpr or 1.0
        self._sample_colors()
        if self._enabled and self._rect:
            self._apply()

    # ---- 任务栏内嵌（SetParent 到 Shell_TrayWnd）----
    def _ensure_reparent(self):
        if not IS_WINDOWS:
            return False
        try:
            user32 = ctypes.windll.user32
            if self._reparented and self._tray_hwnd:
                if self._hwnd and user32.GetParent(self._hwnd) == self._tray_hwnd:
                    return True
                self._reparented = False     # Explorer 重启导致父窗失效，需重新挂载
                _write_log("reparent lost: parent=%s tray=%s" % (
                    user32.GetParent(self._hwnd), self._tray_hwnd))
            tray = user32.FindWindowExW(None, None, "Shell_TrayWnd", None)
            if not tray:
                _write_log("reparent fail: Shell_TrayWnd not found")
                return False
            if not self._hwnd:
                self._hwnd = int(self.winId())
            if not self._hwnd:
                _write_log("reparent fail: overlay hwnd unavailable")
                return False
            prev = user32.SetParent(self._hwnd, tray)
            got = user32.GetParent(self._hwnd)
            if got == tray:
                self._tray_hwnd = tray
                self._reparented = True
                # 提为任务栏子窗口最上层（盖住 XAML 内容层）
                user32.SetWindowPos(self._hwnd, None, 0, 0, 0, 0,
                                    0x0001 | 0x0002 | 0x0010)  # SWP_NOSIZE|NOMOVE|NOACTIVATE
                _write_log("reparent OK: tray=%s hwnd=%s prev=%s" % (tray, self._hwnd, prev))
                return True
            _write_log("reparent FAIL: SetParent prev=%s GetParent=%s tray=%s" % (prev, got, tray))
        except Exception as e:
            _write_log("reparent error: %r" % e)
        return False

    def _tick(self):
        """250ms：秒刷新 + 周期性自检（父窗丢失/z 序/回退模式抢位）"""
        if self._enabled and self._rect:
            if self._reparented and IS_WINDOWS and self._hwnd:
                try:
                    user32 = ctypes.windll.user32
                    # Explorer 重启会让父窗失效，250ms 内检测并自动重挂
                    if user32.GetParent(self._hwnd) != self._tray_hwnd:
                        self._reparented = False
                        self._tray_hwnd = None
                    # 每 2s 在任务栏子窗口内重夺最顶层（防止 XAML 内容层被提顶盖住）
                    elif _time.time() - self._last_topmost > 2.0:
                        user32.SetWindowPos(self._hwnd, 0, 0, 0, 0, 0,
                                            0x0001 | 0x0002 | 0x0010)  # HWND_TOP
                        self._last_topmost = _time.time()
                except Exception:
                    pass
            if not self._reparented:
                self._ensure_reparent()
                if self._reparented:
                    self._apply()            # 成功内嵌后重新定位
                elif IS_WINDOWS and _time.time() - self._last_topmost > 1.5:
                    # 回退模式：周期性重夺置顶位，防止被任务栏盖住
                    try:
                        user32 = ctypes.windll.user32
                        if self._hwnd:
                            user32.SetWindowPos(self._hwnd, -1, 0, 0, 0, 0,
                                                0x0001 | 0x0002 | 0x0010)  # HWND_TOPMOST
                            self._last_topmost = _time.time()
                    except Exception:
                        pass
            self.update()

    def _apply(self):
        if not self._rect:
            return
        r = self._rect
        if self._reparented and IS_WINDOWS and self._hwnd:
            # 已内嵌任务栏：坐标相对任务栏窗口，物理像素；显示状态仍由 Qt 管理（保证绘制）
            try:
                user32 = ctypes.windll.user32
                rc = RECT()
                if user32.GetWindowRect(self._tray_hwnd, ctypes.byref(rc)):
                    x = int(r[0] - rc.left)
                    y = int(r[1] - rc.top)
                    w = int(max(40, r[2]))
                    h = int(max(14, r[3]))
                    user32.MoveWindow(self._hwnd, x, y, w, h, True)
                    if not self.isVisible():
                        self.setVisible(True)      # WA_ShowWithoutActivating：不抢焦点
                    self._log_mode("embedded", x, y, w, h)
                    return
            except Exception:
                self._reparented = False
        # 回退：普通置顶窗口（逻辑坐标）
        x = r[0] / self._dpr
        y = r[1] / self._dpr
        w = max(40, r[2] / self._dpr)
        h = max(14, r[3] / self._dpr)
        self.setGeometry(int(x), int(y), int(w), int(h))
        self.setVisible(True)
        self.raise_()
        self._log_mode("topmost-fallback", int(x), int(y), int(w), int(h))

    def _log_mode(self, mode, x, y, w, h):
        """模式/几何变化时记录日志（同模式同几何只记一次），便于真机诊断"""
        key = (mode, x, y, w, h)
        if getattr(self, "_last_log_key", None) == key:
            return
        self._last_log_key = key
        _write_log("overlay %s geom=(%d,%d %dx%d) bg=%s fg=%s" % (
            mode, x, y, w, h, self._bg.name(), self._fg.name()))

    def _sample_colors(self):
        """从屏幕上时钟矩形区域取样任务栏背景色（grabWindow 用逻辑坐标）；失败按系统主题"""
        r = self._rect
        dark_bg, light_bg = QColor("#202020"), QColor("#F3F3F3")
        dark_fg, light_fg = QColor("#ffffff"), QColor("#1A1A1A")
        try:
            scr = QGuiApplication.primaryScreen()
            if IS_WINDOWS and r and scr:
                # grabWindow 坐标为逻辑像素，需把物理矩形除以 dpr
                x = int(r[0] / self._dpr)
                y = int(r[1] / self._dpr)
                w = max(4, int(r[2] / self._dpr))
                h = max(4, int(r[3] / self._dpr))
                pm = scr.grabWindow(0, x, y, w, h)
                img = pm.toImage()
                counts = {}
                total = 0
                for yy in range(0, img.height(), 2):
                    for xx in range(0, img.width(), 2):
                        c = img.pixelColor(xx, yy)
                        key = (c.red() // 8, c.green() // 8, c.blue() // 8)
                        counts[key] = counts.get(key, 0) + 1
                        total += 1
                if total >= 12:
                    key = max(counts, key=counts.get)
                    if counts[key] >= total * 0.5:      # 众数占比过半才可信
                        bg = QColor(key[0] * 8 + 4, key[1] * 8 + 4, key[2] * 8 + 4)
                        lum = 0.299 * bg.red() + 0.587 * bg.green() + 0.114 * bg.blue()
                        self._bg = bg
                        self._fg = dark_fg if lum < 128 else light_fg
                        return
        except Exception:
            pass
        dark = True
        try:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                               r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
            v, _ = winreg.QueryValueEx(k, "SystemUsesLightTheme")
            dark = (v == 0)
        except Exception:
            pass
        self._bg = dark_bg if dark else light_bg
        self._fg = dark_fg if dark else light_fg

    def _overlay_texts(self):
        """秒时钟显示文本：时分秒 + 周几（跟随系统区域格式）"""
        loc = QLocale.system()
        fmt = loc.timeFormat(QLocale.ShortFormat)
        if "ss" not in fmt:
            fmt = fmt.replace("mm", "mm:ss")
        tstr = loc.toString(QTime.currentTime(), fmt)
        wd = loc.dayName(datetime.now().weekday() + 1, QLocale.ShortFormat)
        return tstr, wd

    def paintEvent(self, e):
        if not self._rect:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, self._bg)
        tstr, wd = self._overlay_texts()
        two_rows = h >= 36
        lines = [tstr, wd] if two_rows else [tstr + " " + wd]
        line_h = h / len(lines)
        for i, txt in enumerate(lines):
            size = max(6, line_h * 0.58)
            f = QFont("Segoe UI")
            f.setPixelSize(int(size))
            f.setWeight(QFont.DemiBold)
            # 宽度自适应：超宽则缩字号
            for _ in range(12):
                fm = QFontMetricsF(f)
                if fm.horizontalAdvance(txt) <= w * 0.96 or size <= 6:
                    break
                size -= 0.5
                f.setPixelSize(max(6, int(size)))
            p.setFont(f)
            p.setPen(self._fg)
            p.drawText(QRectF(0, i * line_h, w, line_h), Qt.AlignCenter, txt)
        p.end()

# ================================================================ Windows 任务栏时钟点击 (WH_MOUSE_LL)
class ClockRouter:
    """决定鼠标点击行为（在钩子回调内调用，必须快）"""
    def __init__(self):
        self.clock_rect = None       # 物理像素 [x, y, w, h] 或 None
        self.panel_phys = None       # 面板矩形（物理）
        self.panel_visible = False
        self.can_eat = False         # UIA 精确矩形时才吞点击

    def decide(self, x, y, msg):
        cr = self.clock_rect
        if cr:
            pad = 10                                      # 时钟矩形外扩，覆盖点击边缘
            if cr[0] - pad <= x <= cr[0] + cr[2] + pad and cr[1] - pad <= y <= cr[1] + cr[3] + pad:
                return ("toggle", self.can_eat)           # UIA 精确矩形（含外扩）才吞点击
        if self.panel_visible and self.panel_phys:
            px, py, pw, ph = self.panel_phys
            pad = 6                                        # 物理容差，防坐标取整误判
            if not (px - pad <= x <= px + pw + pad and py - pad <= y <= py + ph + pad):
                return ("hide", False)                   # 点面板外 → 收起（不吞）
        return (None, False)

class WinMouseHook:
    WH_MOUSE_LL = 14
    WM_LBUTTONDOWN = 0x201
    WM_LBUTTONUP = 0x202

    def __init__(self, router, on_action):
        self.router = router
        self.on_action = on_action
        self.pending = []
        self.hook = None
        if not IS_WINDOWS:
            return
        self._proc = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, WPARAM, LPARAM)(self._cb)
        user32 = ctypes.windll.user32
        self.hook = user32.SetWindowsHookExW(self.WH_MOUSE_LL, self._proc, None, 0)

    def _cb(self, nCode, wParam, lParam):
        try:
            if nCode == 0 and wParam in (self.WM_LBUTTONDOWN, self.WM_LBUTTONUP):
                if wParam == self.WM_LBUTTONDOWN:
                    ms = ctypes.cast(lParam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                    action, eat = self.router.decide(ms.pt.x, ms.pt.y, wParam)
                    if action:
                        self.pending.append((action, ms.pt.x, ms.pt.y))
                        if eat:
                            return 1
        except Exception:
            pass
        return ctypes.windll.user32.CallNextHookEx(self.hook, nCode, wParam, lParam)

    def run_pending(self):
        while self.pending:
            action, x, y = self.pending.pop(0)
            self.on_action(action, x, y)

class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", POINT), ("mouseData", ctypes.c_ulong),
                ("flags", ctypes.c_ulong), ("time", ctypes.c_ulong),
                ("dwExtraInfo", ctypes.c_void_p)]

UIA_PS1 = r'''
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$root=[System.Windows.Automation.AutomationElement]::RootElement
$cond=New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ClassNameProperty,'Shell_TrayWnd')
$tray=$root.FindFirst([System.Windows.Automation.TreeScope]::Children,$cond)
if($tray -eq $null){ Write-Output 'ERR no-tray'; exit }
$tb=$tray.BoundingRectangle
$clock=$null
# 1) 任务栏托盘按钮常见类名快速查找
$classnames=@('SystemTray.NormalButton','SystemTray.TextIconButton','SystemTray.IconButton')
foreach($cn in $classnames){
  if($clock -ne $null){ break }
  $c2=New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ClassNameProperty,$cn)
  $btns=$tray.FindAll([System.Windows.Automation.TreeScope]::Descendants,$c2)
  foreach($e in $btns){
    try{
      $n=$e.Current.Name; $r=$e.BoundingRectangle
      if($r.Width -ge 36 -and $r.Width -le 280 -and $r.Height -ge 14 -and $r.Height -le 76 -and $r.X -ge $tb.X+$tb.Width*0.5){
        if($n -match '\d{4}[/-]\d{1,2}[/-]\d{1,2}' -or $n -match '\d{1,2}:\d{2}'){
          $clock=$e; break
        }
      }
    }catch{}
  }
}
# 2) 全量遍历兜底（启发式：右半区 + 合理宽高 + 名称含日期或时间）
if($clock -eq $null){
  $all=$tray.FindAll([System.Windows.Automation.TreeScope]::Descendants,[System.Windows.Automation.Condition]::TrueCondition)
  foreach($e in $all){
    try{
      $n=$e.Current.Name; $r=$e.BoundingRectangle
      if($r.Width -ge 36 -and $r.Width -le 280 -and $r.Height -ge 14 -and $r.Height -le 76 -and $r.X -ge $tb.X+$tb.Width*0.5){
        if($n -match '\d{4}[/-]\d{1,2}[/-]\d{1,2}' -or ($n -match '\d{1,2}:\d{2}' -and $n -match '[/\d]')){
          $clock=$e; break
        }
      }
    }catch{}
  }
}
if($clock -eq $null){ Write-Output 'ERR no-clock'; exit }
$r=$clock.BoundingRectangle
Write-Output ("CLOCK {0},{1},{2},{3}" -f $r.X,$r.Y,$r.Width,$r.Height)
Write-Output ("TRAY {0},{1},{2},{3}" -f $tb.X,$tb.Y,$tb.Width,$tb.Height)
Write-Output ("NAME {0}" -f $clock.Current.Name)
Write-Output ("CLS {0}" -f $clock.Current.ClassName)
'''

class ClockLocator(QObject):
    """后台线程：UIA(PowerShell) 精确定位时钟矩形 + FindWindowEx 兜底"""
    ready = Signal(list, bool)      # rect(物理), can_eat

    def __init__(self):
        super().__init__()
        self._stop = False
        self._ps1_path = os.path.join(_app_dir(), "clock_uia.ps1")
        self._log_path = os.path.join(_app_dir(), "clock_locate.log")

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def stop(self):
        self._stop = True

    def _log(self, msg):
        try:
            if os.path.exists(self._log_path) and os.path.getsize(self._log_path) > 65536:
                with open(self._log_path, "r", encoding="utf-8", errors="ignore") as f:
                    tail = f.readlines()[-40:]
                with open(self._log_path, "w", encoding="utf-8") as f:
                    f.writelines(tail)
            with open(self._log_path, "a", encoding="utf-8") as f:
                f.write("%s %s\n" % (datetime.now().strftime("%m-%d %H:%M:%S"), msg))
        except Exception:
            pass

    def _loop(self):
        first = True
        while not self._stop:
            try:
                rect, eat, src, info = self._locate()
                if rect:
                    self.ready.emit(rect, eat)
                    self._log("OK src=%s rect=%s %s" % (src, [round(v) for v in rect], info))
                else:
                    fb = self._fallback()
                    # 兜底矩形也吞点击：点击任务栏时钟区域时彻底禁止通知中心弹出
                    self.ready.emit(fb, True)
                    self._log("MISS src=%s %s -> fallback=%s (eat)" % (src, info, [round(v) for v in fb] if fb else None))
                wait = 5 if first else (300 if rect else 60)   # 失败时 60s 快速重试
                first = False
                for _ in range(wait):
                    if self._stop:
                        return
                    _time.sleep(1)
            except Exception as e:
                self._log("loop error: %r" % e)
                _time.sleep(10)                 # 任何异常不让定位线程死亡

    def _locate(self):
        if not IS_WINDOWS:
            return None, False, "off", ""
        try:
            with open(self._ps1_path, "w", encoding="utf-8-sig") as f:
                f.write(UIA_PS1)
            out = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                 "-File", self._ps1_path],
                capture_output=True, text=True, timeout=15,
                creationflags=0x08000000).stdout
            clock = tray = None
            name = cls = ""
            for line in out.splitlines():
                line = line.strip()
                if line.startswith("CLOCK"):
                    try:
                        clock = [float(v) for v in line.split()[1].split(",")]
                    except Exception:
                        clock = None
                elif line.startswith("TRAY"):
                    try:
                        tray = [float(v) for v in line.split()[1].split(",")]
                    except Exception:
                        tray = None
                elif line.startswith("NAME "):
                    name = line[5:].strip()
                elif line.startswith("CLS "):
                    cls = line[4:].strip()
                elif line.startswith("ERR "):
                    info_err = line[4:].strip()
            if clock is None:
                return None, False, "uia", "err=%s out=%r" % (
                    locals().get("info_err", "-"), out[-120:] if out else "")
            if clock and tray and tray[2] > 0:
                # UIA 输出为 DIP，换算物理像素
                phys_tray = self._tray_phys()
                if phys_tray:
                    scale = phys_tray[2] / tray[2]
                    return ([clock[0] * scale, clock[1] * scale,
                             clock[2] * scale, clock[3] * scale], True, "uia",
                            "name=%r cls=%r scale=%.2f" % (name, cls, scale))
                return None, False, "uia", "no-tray-phys name=%r" % name
        except Exception as e:
            return None, False, "uia", "exception=%r" % e
        return None, False, "uia", "unknown"

    def _tray_phys(self):
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.FindWindowExW(None, None, "Shell_TrayWnd", None)
            if not hwnd:
                return None
            rc = RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rc))
            return [rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top]
        except Exception:
            return None

    def _fallback(self):
        """TrayNotifyWnd 右侧窄条近似时钟区（也吞点击，彻底禁止通知中心弹出；
        窄矩形避免误吞音量图标；Win10 额外避开最右侧"显示桌面"竖条）"""
        if not IS_WINDOWS:
            return None
        try:
            user32 = ctypes.windll.user32
            tray = user32.FindWindowExW(None, None, "Shell_TrayWnd", None)
            if not tray:
                return None
            notify = user32.FindWindowExW(tray, None, "TrayNotifyWnd", None)
            if not notify:
                return None
            rc = RECT()
            user32.GetWindowRect(notify, ctypes.byref(rc))
            w = rc.right - rc.left
            cw = min(110, w)
            if _is_win11():
                x = rc.right - cw                  # Win11 无"显示桌面"竖条，贴右缘
            else:
                x = rc.right - 16 - cw             # Win10 避开最右侧竖条
            return [x, rc.top, cw, rc.bottom - rc.top]
        except Exception:
            return None

def _is_win11():
    try:
        return sys.getwindowsversion().build >= 22000
    except Exception:
        return True

# ================================================================ 开机自启
def autostart_enabled():
    if not IS_WINDOWS:
        return False
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                           r"Software\Microsoft\Windows\CurrentVersion\Run")
        winreg.QueryValueEx(k, APP_ID)
        winreg.CloseKey(k)
        return True
    except Exception:
        return False

def set_autostart(on):
    if not IS_WINDOWS:
        return
    import winreg
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE)
        if on:
            exe = sys.executable if getattr(sys, "frozen", False) else sys.argv[0]
            winreg.SetValueEx(k, APP_ID, 0, winreg.REG_SZ, '"%s"' % os.path.abspath(exe))
        else:
            try:
                winreg.DeleteValue(k, APP_ID)
            except FileNotFoundError:
                pass
        winreg.CloseKey(k)
    except Exception:
        pass

# ================================================================ 主应用
_app = None

def _write_log(msg):
    """通用诊断日志（与定位日志同文件）"""
    try:
        path = os.path.join(_app_dir(), "clock_locate.log")
        if os.path.exists(path) and os.path.getsize(path) > 131072:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                tail = f.readlines()[-60:]
            with open(path, "w", encoding="utf-8") as f:
                f.writelines(tail)
        with open(path, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (datetime.now().strftime("%m-%d %H:%M:%S"), msg))
    except Exception:
        pass

def app_ref():
    return _app

class TrayApp(QApplication):
    def __init__(self, argv, selftest=None, smoke=False):
        super().__init__(argv)
        self.clock_rect = None   # 时钟矩形（物理 px，定位线程产出）
        global _app
        _app = self
        self.setApplicationName(APP_NAME)
        self.setQuitOnLastWindowClosed(False)
        self.settings = load_settings()
        self.selftest = selftest
        self.smoke = smoke

        self.panel = CalendarPanel(self.settings)
        self.setWindowIcon(get_app_icon())

        if selftest:
            self._do_selftest(selftest)
            return

        # 托盘
        self.tray = QSystemTrayIcon(get_app_icon())
        menu = QMenu()
        act_open = QAction("打开/隐藏日历", menu)
        act_open.triggered.connect(self.toggle_panel)
        menu.addAction(act_open)
        self.act_auto = QAction("开机自动启动", menu, checkable=True)
        self.act_auto.setChecked(autostart_enabled())
        self.act_auto.toggled.connect(lambda on: set_autostart(on))
        menu.addAction(self.act_auto)
        self.act_seconds = QAction("任务栏时钟显示秒", menu, checkable=True)
        self.act_seconds.setChecked(self.settings.get("clock_seconds", True))
        self.act_seconds.toggled.connect(self._toggle_seconds)
        menu.addAction(self.act_seconds)
        if IS_WINDOWS:
            act_rex = QAction("重启资源管理器（秒数未显示时点这里）", menu)
            act_rex.triggered.connect(self._restart_explorer_action)
            menu.addAction(act_rex)
        menu.addSeparator()
        act_quit = QAction("退出", menu)
        act_quit.triggered.connect(self.quit)
        menu.addAction(act_quit)
        self.tray.setContextMenu(menu)
        self.tray.setToolTip("%s · 点击任务栏时间打开日历" % APP_NAME)
        self.tray.activated.connect(self._on_tray)
        self.tray.show()

        # 天气
        self.weather = WeatherService()
        self.weather.fetched.connect(self._on_weather)
        self.weather.start()

        # 在线节假日刷新
        self._refresher = HolidayRefresher()
        self._refresher.fetched.connect(self._on_online_holidays)
        self._refresher.start()

        # 时钟定位
        self.router = ClockRouter()
        self.clock_rect = None
        self.locator = ClockLocator()
        self.locator.ready.connect(self._on_clock_rect)
        self.locator.start()

        # 任务栏时钟：注册表方案（原生显示 时:分:秒 + 周几，100% 可靠）
        self.overlay = ClockOverlay()
        self.overlay.set_enabled(False)      # 覆盖层闲置（保留作备用）
        # 自愈：除非用户明确关闭过（_native_user_off），否则确保注册表格式达标
        if self.settings.get("clock_seconds", True) or not self.settings.get("_native_user_off"):
            _apply_native_clock(self, True)
            if not self.settings.get("clock_seconds", True):
                self.settings["clock_seconds"] = True
                save_settings(self.settings)
                if hasattr(self, "act_seconds"):
                    self.act_seconds.blockSignals(True)   # 避免触发 toggled 递归
                    self.act_seconds.setChecked(True)
                    self.act_seconds.blockSignals(False)

        # 通知中心由"点击拦截"机制保证不弹（钩子吞掉时钟区域点击），无需额外看门狗：
        # 日志证实点击 100% 命中拦截矩形，主动关窗口反而会误伤系统窗口抢焦点，故彻底移除。

        # 秒时钟显示兜底：启动 60s 后若定位仍未就绪（线程异常等），直接用任务栏兜底矩形显示
        QTimer.singleShot(60000, self._overlay_failsafe)

        # 鼠标钩子
        self.hook = WinMouseHook(self.router, self._on_hook_action)
        self.hook_timer = QTimer(self)
        self.hook_timer.timeout.connect(self.hook.run_pending if IS_WINDOWS else lambda: None)
        self.hook_timer.start(25)

        # 单实例
        if QLocalServer is not None:
            self._server = QLocalServer(self)
            QLocalServer.removeServer(APP_ID)
            self._server.listen(APP_ID)
            self._server.newConnection.connect(self._on_pipe)
        self.pipe_toggle = False

        # 首次运行提示
        if not self.settings.get("welcomed"):
            self.tray.showMessage(APP_NAME, "已启动：点击任务栏右下角时间即可打开日历面板",
                                  QSystemTrayIcon.Information, 6000)
            self.settings["welcomed"] = True
            save_settings(self.settings)
            QTimer.singleShot(1500, self.show_panel)

        # 冒烟自检：完整初始化（含钩子/托盘/定位）后自动验证显隐并退出
        if smoke:
            QTimer.singleShot(2500, self._smoke_sequence)

    # ---------- 冒烟自检 ----------
    def _smoke_sequence(self):
        self.show_panel()
        QTimer.singleShot(500, self.hide_panel)
        QTimer.singleShot(900, self._smoke_quit)

    def _smoke_quit(self):
        print("SMOKE_OK hook_installed=%s clock_found=%s" % (
            bool(self.hook and getattr(self.hook, "hook", None)),
            bool(self.clock_rect)), flush=True)
        self.quit()

    # ---------- 托盘/面板 ----------
    def _on_tray(self, reason):
        if reason == QSystemTrayIcon.Trigger or reason == QSystemTrayIcon.DoubleClick:
            self.toggle_panel()

    def toggle_panel(self):
        if self.panel.isVisible():
            self.hide_panel()
        else:
            self.show_panel()

    def _panel_dpr(self):
        """面板实际所在屏的 DPR（多屏/缩放混合时比主屏更准确）"""
        try:
            scr = QGuiApplication.screenAt(self.panel.frameGeometry().center())
        except Exception:
            scr = None
        return (scr or QGuiApplication.primaryScreen()).devicePixelRatio()

    def show_panel(self):
        self.router.panel_visible = True
        dpr = self._panel_dpr()
        self.panel.show_at(self.clock_rect, dpr)
        g = self.panel.frameGeometry()
        self.router.panel_phys = [g.x() * dpr, g.y() * dpr, g.width() * dpr, g.height() * dpr]

    def hide_panel(self):
        self.router.panel_visible = False
        self.panel.hide()

    def _on_pipe(self):
        sock = self._server.nextPendingConnection()
        if sock:
            sock.readyRead.connect(lambda: self.toggle_panel())

    # ---------- 数据回调 ----------
    def _on_weather(self, w):
        if w:
            self.panel.set_weather(w)

    def _on_online_holidays(self, tbl):
        try:
            for y, d in tbl.items():
                _ONLINE_HOLIDAYS[y] = d
            with _holiday_lock:
                _holiday_cache.clear()
            self.panel.update()
        except Exception:
            pass

    def _on_clock_rect(self, rect, can_eat):
        self.clock_rect = rect
        self.router.clock_rect = rect
        self.router.can_eat = can_eat
        if rect and self.settings.get("clock_seconds", True):
            dpr = QGuiApplication.primaryScreen().devicePixelRatio()
            self.overlay.set_rect(rect, dpr)

    def _toggle_seconds(self, on):
        on = bool(on)
        self.settings["clock_seconds"] = on
        self.settings["_native_user_off"] = not on
        save_settings(self.settings)
        self.overlay.set_enabled(False)      # 注册表方案接管后覆盖层不再需要
        _apply_native_clock(self, on)
        if on:
            self.tray.showMessage(
                "任务栏时间已设置",
                "时间将显示为 时:分:秒 + 周几。\n若秒数未立即出现，请点击托盘菜单"
                "\"重启资源管理器\"（桌面会闪一下，打开的窗口不受影响）。",
                QSystemTrayIcon.Information, 6000)

    def _restart_explorer_action(self):
        _restart_explorer()
        self.tray.showMessage("资源管理器已重启",
                              "任务栏时钟现在应显示 时:分:秒 + 周几。",
                              QSystemTrayIcon.Information, 5000)

    def _overlay_failsafe(self):
        """60s 兜底：定位线程迟迟没产出 rect 时，主动用任务栏兜底矩形显示秒时钟"""
        try:
            if self.clock_rect or not self.settings.get("clock_seconds", True):
                return
            fb = self.locator._fallback()
            if fb:
                _write_log("overlay failsafe after 60s -> %s" % [round(v) for v in fb])
                self._on_clock_rect(fb, True)
        except Exception:
            pass

    # ---------- 钩子动作 ----------
    def _on_hook_action(self, action, x, y):
        if action == "toggle":
            _write_log("CLICK clock at (%d,%d) rect=%s eat=%s" % (
                x, y, [round(v) for v in self.clock_rect] if self.clock_rect else None,
                self.router.can_eat))
            if self.panel.isVisible():
                self.hide_panel()
            else:
                self.show_panel()
        elif action == "hide":
            self.hide_panel()

    # ---------- 自检 ----------
    def _do_selftest(self, mode):
        # mode: "cal" 当前月; "2026-02" 春节; "2026-10" 国庆; 天气 demo: sunny/rain/thunder
        if mode.startswith("20"):
            y, mo = int(mode[:4]), int(mode[4:6])
            self.panel.jump_to(date(y, mo, 1))
            self.panel.today = date.today()
        if mode == "sunny":
            self.panel.set_weather({"city": "北京", "temp": 11, "desc": "晴", "icon": "sunny", "hi": 6, "lo": -2})
        elif mode == "rain":
            self.panel.set_weather({"city": "上海", "temp": 22, "desc": "中雨", "icon": "rain", "hi": 25, "lo": 19})
        elif mode == "thunder":
            self.panel.set_weather({"city": "广州", "temp": 31, "desc": "雷阵雨", "icon": "thunder", "hi": 33, "lo": 26})
        elif mode == "cal":
            self.panel.set_weather({"city": "北京", "temp": -3, "desc": "多云", "icon": "partly", "hi": 1, "lo": -8})
        self.panel.show()
        QTimer.singleShot(900, self._snap)

    def _snap(self):
        pm = self.panel.grab()
        out = os.environ.get("SELFTEST_OUT", "selftest.png")
        pm.save(out)
        print("SAVED:" + out, flush=True)
        self.quit()

# ================================================================ 入口
def main():
    args = sys.argv[1:]
    selftest = None
    if "--selftest" in args:
        i = args.index("--selftest")
        selftest = args[i + 1] if i + 1 < len(args) else "cal"
    smoke = "--smoke" in args

    # 单实例：第二个实例 → 发送 toggle 后退出（自检/冒烟模式跳过）
    if (not selftest and not smoke and QLocalSocket is not None
            and not os.environ.get("ALLOW_MULTI")):
        sock = QLocalSocket()
        sock.connectToServer(APP_ID)
        if sock.waitForConnected(300):
            sock.write(b"toggle")
            sock.flush()
            sock.waitForBytesWritten(200)
            sock.disconnectFromServer()
            return 0

    if os.environ.get("QT_QPA_PLATFORM") is None and IS_WINDOWS:
        pass  # Windows 上使用默认平台

    app = TrayApp(sys.argv, selftest=selftest, smoke=smoke)
    if selftest:
        return app.exec()
    return app.exec()

if __name__ == "__main__":
    sys.exit(main())
