"""Смена аккаунта прямо в игре: горячая клавиша Ctrl+Shift+A открывает поверх окна Minecraft панель выбора.

Горячая клавиша регистрируется, только пока запущена хотя бы одна игра (иначе перехватывала бы
сочетание у других программ). Панель — второе окно pywebview без рамки, поверх всех окон;
создаётся при первом показе и дальше только прячется/показывается.
"""
import ctypes
import sys
import threading
import time
import traceback
from ctypes import wintypes

from . import accounts, config, events, game, instances
from .util import resource

TITLE = "Hvoya — смена аккаунта"
HOTKEY_ID = 0xA11C
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 1, 2, 4, 0x4000
VK_A = 0x41
WM_HOTKEY = 0x0312
WIN_W = 380

_win = None
_win_lock = threading.Lock()
_inst = None          # сборка, для которой открыта панель
_started = False
_quitting = False
_shown = False
_shown_at = 0.0


def available():
    return sys.platform == "win32"


# ------------------------------------------------------------ окна Windows
def _game_hwnd(pid):
    """Самое большое видимое окно процесса игры (запасной вариант — окно с «Minecraft» в заголовке)."""
    u32 = ctypes.windll.user32
    best = [0, 0]
    fallback = [0, 0]
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        if not u32.IsWindowVisible(hwnd):
            return True
        p = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        r = wintypes.RECT()
        u32.GetWindowRect(hwnd, ctypes.byref(r))
        area = (r.right - r.left) * (r.bottom - r.top)
        if p.value == pid:
            if area > best[1]:
                best[:] = [hwnd, area]
        else:
            buf = ctypes.create_unicode_buffer(256)
            u32.GetWindowTextW(hwnd, buf, 256)
            if buf.value.startswith("Minecraft") and area > fallback[1]:
                fallback[:] = [hwnd, area]
        return True

    u32.EnumWindows(proto(cb), 0)
    return best[0] or fallback[0]


def _scale():
    try:
        return ctypes.windll.user32.GetDpiForSystem() / 96
    except Exception:  # noqa: BLE001
        return 1.0


def _find(title):
    return ctypes.windll.user32.FindWindowW(None, title)


def _foreground(hwnd):
    u32 = ctypes.windll.user32
    # Windows разрешает SetForegroundWindow, если только что нажимали клавишу Alt
    u32.keybd_event(0x12, 0, 0, 0)
    u32.keybd_event(0x12, 0, 2, 0)
    if u32.IsIconic(hwnd):
        u32.ShowWindow(hwnd, 9)
    u32.SetForegroundWindow(hwnd)


def _tool_window(hwnd):
    """Без кнопки на панели задач."""
    u32 = ctypes.windll.user32
    GWL_EXSTYLE, WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = -20, 0x80, 0x40000
    st = u32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    u32.SetWindowLongW(hwnd, GWL_EXSTYLE, (st | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW)


def _running_game(require_focus=False):
    """(inst_id, pid) запущенной игры. С require_focus — только если окно игры сейчас в фокусе."""
    ids = game.running_ids()
    if not ids:
        return None, None
    u32 = ctypes.windll.user32
    fg = u32.GetForegroundWindow()
    fg_pid = wintypes.DWORD()
    u32.GetWindowThreadProcessId(fg, ctypes.byref(fg_pid))
    for i in ids:
        p = game._running.get(i)  # noqa: SLF001
        if p and (p.pid == fg_pid.value or (fg and _game_hwnd(p.pid) == fg)):
            return i, p.pid
    if require_focus:
        return None, None
    p = game._running.get(ids[0])  # noqa: SLF001
    return ids[0], (p.pid if p else None)


# ------------------------------------------------------------ панель
def height_for(n):
    return min(200 + 62 * max(n, 1), 640)


def data():
    """Для страницы панели."""
    accs = accounts.list_accounts()
    inst = None
    if _inst:
        try:
            inst = instances.get(_inst)["name"]
        except Exception:  # noqa: BLE001
            inst = _inst
    return {"accounts": accs["accounts"], "selected": accs["selected"], "inst": inst,
            "accent": config.load().get("accent") or ""}


def _on_closing():
    """Alt+F4 и т. п. по панели — только прячем, окно нужно для следующего раза."""
    if _quitting:
        return True
    hide()
    return False


def shutdown(*_):
    """Закрыли главное окно лаунчера: скрытое окно панели иначе не даст процессу завершиться."""
    global _quitting, _win
    _quitting = True
    w, _win = _win, None
    if w is not None:
        try:
            w.destroy()
        except Exception:  # noqa: BLE001
            pass


def hide():
    global _shown
    w = _win
    _shown = False
    if w is not None:
        try:
            w.hide()
        except Exception:  # noqa: BLE001
            pass


def toggle():
    if _shown and time.time() - _shown_at > 0.3:
        hide()
    else:
        show()


def show():
    global _win, _inst, _shown, _shown_at
    import webview
    inst, pid = _running_game(require_focus=True)
    if not inst:
        return      # хоткей глобальный: если игра не в фокусе, это нажатие не для нас
    _inst = inst
    n = len(accounts.list_accounts()["accounts"])
    h = height_for(n)
    # по центру окна игры
    x = y = None
    hwnd = _game_hwnd(pid) if pid else 0
    if hwnd:
        r = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r))
        sc = _scale()      # окно pywebview принимает логические координаты, окно игры — физические
        x = int((r.left + (r.right - r.left - WIN_W * sc) / 2) / sc)
        y = int((r.top + (r.bottom - r.top - h * sc) / 2) / sc)
    with _win_lock:
        if _win is not None and _quitting:
            return
        if _win is not None and not _find(TITLE):
            _win = None            # окно уничтожено (например, Alt+F4) — создадим заново
        if _win is None:
            with open(resource("ui", "overlay.html"), encoding="utf-8") as f:
                html = f.read()
            _win = webview.create_window(
                TITLE, html=html, js_api=OverlayApi(), width=WIN_W, height=h, x=x, y=y,
                frameless=True, on_top=True, easy_drag=False, resizable=False, shadow=True,
                background_color="#1b1e21", text_select=False)
            for _ in range(100):      # ждём, пока окно появится
                time.sleep(0.1)
                if _find(TITLE):
                    break
            _tool_window(_find(TITLE))
            _win.events.closing += _on_closing
            if x is not None:
                _win.move(x, y)
        else:
            _win.resize(WIN_W, h)
            if x is not None:
                _win.move(x, y)
            _win.show()
            try:
                _win.evaluate_js("window.ovReload && window.ovReload()")
            except Exception:  # noqa: BLE001
                pass
    _shown = True
    _shown_at = time.time()
    hw = _find(TITLE)
    if hw:
        _foreground(hw)


def refocus_game():
    """После закрытия панели возвращаем фокус игре."""
    p = game._running.get(_inst) if _inst else None  # noqa: SLF001
    hwnd = _game_hwnd(p.pid) if p else 0
    if hwnd:
        _foreground(hwnd)


# ------------------------------------------------------------ горячая клавиша
def _loop():
    u32 = ctypes.windll.user32
    registered = False
    msg = wintypes.MSG()
    want, checked = False, 0.0
    while True:
        try:
            if time.time() - checked > 1:
                checked = time.time()
                want = bool(config.load().get("overlayHotkey", True)) and bool(game.running_ids())
            if want and not registered:
                registered = bool(u32.RegisterHotKey(None, HOTKEY_ID, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, VK_A))
                if not registered:
                    time.sleep(3)      # сочетание занято другой программой — пробуем позже
            elif not want and registered:
                u32.UnregisterHotKey(None, HOTKEY_ID)
                registered = False
                hide()
            while u32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                    threading.Thread(target=_safe_toggle, daemon=True).start()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        time.sleep(0.05)


def _safe_toggle():
    try:
        toggle()
    except Exception:  # noqa: BLE001
        traceback.print_exc()


def start():
    global _started
    if _started or not available():
        return
    _started = True
    threading.Thread(target=_loop, daemon=True).start()


class OverlayApi:
    """Методы для страницы панели (ui/overlay.html)."""

    def data(self):
        return data()

    def pick(self, acc_id):
        """Выбрать аккаунт и перезапустить игру, из которой открыта панель."""
        inst_id = _inst
        hide()
        if not inst_id:
            return False
        accounts.select(acc_id)
        events.emit("accounts", accounts=accounts.list_accounts())
        title = instances.get(inst_id)["name"]
        events.run_task(f"Запуск «{title}»", lambda t: game.relaunch(inst_id, t), inst_id)
        return True

    def dismiss(self):
        """Панель потеряла фокус (кликнули в игру) — просто спрятать."""
        if time.time() - _shown_at < 1.0:     # запоздалый blur от прошлого скрытия
            return False
        hide()
        return True

    def close(self):
        hide()
        refocus_game()
        return True
