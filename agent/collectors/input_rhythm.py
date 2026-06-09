"""
input_rhythm.py — Low-level keyboard/mouse rhythm tracker.

Uses raw Windows hooks (WH_KEYBOARD_LL / WH_MOUSE_LL) via ctypes.
No pynput.  No extra threads.  No locks needed — the hook callbacks,
the message pump, and flush() all run on the same single thread so
there is no shared-state concurrency.
"""

import time
import ctypes
import ctypes.wintypes
import logging
from agent.config import get_collectors_config

logger = logging.getLogger(__name__)

# ── Windows API constants ────────────────────────────────────────────────────
WH_KEYBOARD_LL = 13
WH_MOUSE_LL    = 14
WM_KEYDOWN     = 0x0100
WM_SYSKEYDOWN  = 0x0104
HC_ACTION      = 0

# Mouse messages we count as "click / scroll" events (not WM_MOUSEMOVE spam)
_MOUSE_COUNTED = frozenset({
    0x0201,  # WM_LBUTTONDOWN
    0x0204,  # WM_RBUTTONDOWN
    0x0207,  # WM_MBUTTONDOWN
    0x020B,  # WM_XBUTTONDOWN
    0x020A,  # WM_MOUSEWHEEL
    0x020E,  # WM_MOUSEHWHEEL
})

PM_REMOVE = 0x0001

# ── ctypes type corrections ──────────────────────────────────────────────────
# ULONG_PTR is pointer-sized; use c_size_t which is pointer-width on all arches
_ULONG_PTR = ctypes.c_size_t


# ── Hook struct definitions ──────────────────────────────────────────────────
class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode",      ctypes.wintypes.DWORD),
        ("scanCode",    ctypes.wintypes.DWORD),
        ("flags",       ctypes.wintypes.DWORD),
        ("time",        ctypes.wintypes.DWORD),
        ("dwExtraInfo", _ULONG_PTR),           # ULONG_PTR — NOT a pointer-to-ulong
    ]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt",          ctypes.wintypes.POINT),
        ("mouseData",   ctypes.wintypes.DWORD),
        ("flags",       ctypes.wintypes.DWORD),
        ("time",        ctypes.wintypes.DWORD),
        ("dwExtraInfo", _ULONG_PTR),           # same fix
    ]


# ── Callback type signature ──────────────────────────────────────────────────
HOOKPROC = ctypes.WINFUNCTYPE(
    ctypes.c_long,          # return LRESULT
    ctypes.c_int,           # nCode
    ctypes.wintypes.WPARAM, # wParam
    ctypes.wintypes.LPARAM, # lParam
)

# ── Windows API — explicit argtypes / restype to avoid silent truncation ──────
_user32   = ctypes.windll.user32
_kernel32 = ctypes.windll.kernel32

_kernel32.GetModuleHandleW.restype  = ctypes.wintypes.HMODULE
_kernel32.GetModuleHandleW.argtypes = [ctypes.wintypes.LPCWSTR]

_user32.SetWindowsHookExW.restype  = ctypes.wintypes.HHOOK
_user32.SetWindowsHookExW.argtypes = [
    ctypes.c_int,
    HOOKPROC,
    ctypes.wintypes.HMODULE,
    ctypes.wintypes.DWORD,
]

_user32.UnhookWindowsHookEx.restype  = ctypes.wintypes.BOOL
_user32.UnhookWindowsHookEx.argtypes = [ctypes.wintypes.HHOOK]

_user32.CallNextHookEx.restype  = ctypes.c_long
_user32.CallNextHookEx.argtypes = [
    ctypes.wintypes.HHOOK,
    ctypes.c_int,
    ctypes.wintypes.WPARAM,
    ctypes.wintypes.LPARAM,
]

_user32.PeekMessageW.restype  = ctypes.wintypes.BOOL
_user32.PeekMessageW.argtypes = [
    ctypes.POINTER(ctypes.wintypes.MSG),
    ctypes.wintypes.HWND,
    ctypes.wintypes.UINT,
    ctypes.wintypes.UINT,
    ctypes.wintypes.UINT,
]

_user32.TranslateMessage.restype  = ctypes.wintypes.BOOL
_user32.TranslateMessage.argtypes = [ctypes.POINTER(ctypes.wintypes.MSG)]

_user32.DispatchMessageW.restype  = ctypes.c_long
_user32.DispatchMessageW.argtypes = [ctypes.POINTER(ctypes.wintypes.MSG)]


# ── Tracker ──────────────────────────────────────────────────────────────────
class InputTracker:
    """
    Tracks keystrokes and meaningful mouse events via low-level Windows hooks.

    Threading model
    ---------------
    ALL of the following run on a single thread (the message-pump thread):
      • _on_keyboard / _on_mouse  — called by Windows synchronously inside
        PeekMessageW / DispatchMessageW
      • flush()                   — called by the same loop between pump iterations

    Because everything is single-threaded, NO lock is required.  Adding one
    would be at best wasteful and at worst a deadlock source.
    """

    def __init__(self, event_queue, flush_interval: int):
        self.event_queue    = event_queue
        self.flush_interval = flush_interval

        self._kb_hook    = None
        self._mouse_hook = None
        # Hold HOOKPROC references — Python's GC would otherwise collect them
        # while Windows still calls back into them → hard crash.
        self._kb_proc    = None
        self._mouse_proc = None

        self._reset_stats()

    # ── Stat tracking (no lock — single-thread only) ─────────────────────────

    def _reset_stats(self):
        self._session_start   = int(time.time())
        self._keystroke_count = 0
        self._mouse_events    = 0
        self._last_activity   = self._session_start
        # Ring of recent activity timestamps; pruned on flush to avoid unbounded growth
        self._activity_times  = [self._session_start]

    # ── Hook callbacks ───────────────────────────────────────────────────────

    def _on_keyboard(self, nCode: int, wParam: int, lParam: int) -> int:
        if nCode == HC_ACTION and wParam in (WM_KEYDOWN, WM_SYSKEYDOWN):
            now = int(time.time())
            self._keystroke_count += 1
            self._last_activity    = now
            self._activity_times.append(now)
        return _user32.CallNextHookEx(self._kb_hook, nCode, wParam, lParam)

    def _on_mouse(self, nCode: int, wParam: int, lParam: int) -> int:
        if nCode == HC_ACTION and wParam in _MOUSE_COUNTED:
            now = int(time.time())
            self._mouse_events += 1
            self._last_activity  = now
            self._activity_times.append(now)
        return _user32.CallNextHookEx(self._mouse_hook, nCode, wParam, lParam)

    # ── Hook lifecycle ────────────────────────────────────────────────────────

    def install_hooks(self) -> bool:
        """Install low-level keyboard and mouse hooks.  Returns True on full success."""
        hmod = _kernel32.GetModuleHandleW(None)

        self._kb_proc    = HOOKPROC(self._on_keyboard)
        self._mouse_proc = HOOKPROC(self._on_mouse)

        self._kb_hook = _user32.SetWindowsHookExW(
            WH_KEYBOARD_LL, self._kb_proc, hmod, 0
        )
        self._mouse_hook = _user32.SetWindowsHookExW(
            WH_MOUSE_LL, self._mouse_proc, hmod, 0
        )

        ok = True
        if not self._kb_hook:
            logger.error("Failed to install keyboard hook (SetWindowsHookExW returned NULL).")
            ok = False
        if not self._mouse_hook:
            logger.error("Failed to install mouse hook (SetWindowsHookExW returned NULL).")
            ok = False
        return ok

    def remove_hooks(self):
        """Uninstall hooks; safe to call even if hooks were never installed."""
        if self._kb_hook:
            _user32.UnhookWindowsHookEx(self._kb_hook)
            self._kb_hook = None
        if self._mouse_hook:
            _user32.UnhookWindowsHookEx(self._mouse_hook)
            self._mouse_hook = None
        # Drop HOOKPROC references only after unhooking
        self._kb_proc    = None
        self._mouse_proc = None

    # ── Flush ─────────────────────────────────────────────────────────────────

    def flush(self):
        """
        Compute session stats and push an input_rhythm event onto the queue.
        Called on the message-pump thread every flush_interval seconds.
        """
        now = int(time.time())
        self._activity_times.append(now)

        # Prune old timestamps (keep only those within the current session window)
        cutoff = self._session_start
        self._activity_times = [t for t in self._activity_times if t >= cutoff]

        # Idle = sum of inter-event gaps > 60 s
        idle_seconds = 0
        sorted_times = sorted(set(self._activity_times))
        for i in range(1, len(sorted_times)):
            gap = sorted_times[i] - sorted_times[i - 1]
            if gap > 60:
                idle_seconds += gap

        total_time     = max(now - self._session_start, 1)
        active_seconds = max(total_time - idle_seconds, 0)

        # WPM: (keystrokes / 5) / active_minutes
        active_mins = max(active_seconds / 60.0, 0.1)
        wpm = (self._keystroke_count / 5.0) / active_mins

        data = {
            "timestamp":       now,
            "session_start":   self._session_start,
            "session_end":     now,
            "avg_wpm":         round(wpm, 2),
            "keystroke_count": self._keystroke_count,
            "mouse_events":    self._mouse_events,
            "active_seconds":  active_seconds,
            "idle_seconds":    idle_seconds,
        }

        self.event_queue.put({"type": "input_rhythm", "data": data})
        logger.debug(
            "Input flush — WPM: %.1f, keys: %d, mouse: %d",
            wpm, self._keystroke_count, self._mouse_events,
        )
        self._reset_stats()


# ── Public entry point ────────────────────────────────────────────────────────

def run_input_monitor(event_queue, stop_event):
    """
    Entry point called by main.py in its own daemon thread.

    Installs WH_KEYBOARD_LL / WH_MOUSE_LL hooks, then runs a Windows
    message pump on *this* thread (mandatory — hooks only deliver to the
    thread that installed them).  Flushes stats every flush_interval seconds.

    The loop uses PeekMessageW (non-blocking) + a short sleep so we can
    respond to stop_event promptly without burning CPU.
    """
    interval = get_collectors_config().get("input_flush_interval", 300)
    tracker  = InputTracker(event_queue, interval)

    if not tracker.install_hooks():
        logger.error("Input monitor could not install hooks — aborting.")
        return

    logger.info("Input monitor started (Windows native hooks, no pynput).")

    msg        = ctypes.wintypes.MSG()
    msg_ptr    = ctypes.byref(msg)
    last_flush = time.monotonic()

    try:
        while not stop_event.is_set():
            # Drain the Windows message queue — this is what triggers hook callbacks
            while _user32.PeekMessageW(msg_ptr, None, 0, 0, PM_REMOVE):
                _user32.TranslateMessage(msg_ptr)
                _user32.DispatchMessageW(msg_ptr)

            # Periodic flush
            now = time.monotonic()
            if now - last_flush >= interval:
                tracker.flush()
                last_flush = now

            time.sleep(0.01)   # 10 ms — low CPU, hooks still fire promptly

    finally:
        tracker.flush()         # capture final partial window
        tracker.remove_hooks()
        logger.info("Input monitor stopped.")