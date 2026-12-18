"""Configurable Win32 global hotkey parsing and non-blocking polling."""

import logging
import os
import threading
import time
from typing import Callable, Dict, Iterable, Optional, Tuple

logger = logging.getLogger("SiddhiVoiceFlow.Hotkeys")

# Canonical lowercase key names -> Win32 Virtual-Key codes.
_VK_MAP: Dict[str, Tuple[int, ...]] = {
    "ctrl": (0x11, 0xA2, 0xA3),      # VK_CONTROL, LCONTROL, RCONTROL
    "control": (0x11, 0xA2, 0xA3),
    "lctrl": (0xA2,),
    "rctrl": (0xA3,),
    "alt": (0x12, 0xA4, 0xA5),       # VK_MENU, LMENU, RMENU
    "lalt": (0xA4,),
    "left_alt": (0xA4,),
    "left alt": (0xA4,),
    "lmenu": (0xA4,),
    "ralt": (0xA5,),
    "right_alt": (0xA5,),
    "right alt": (0xA5,),
    "rmenu": (0xA5,),
    "shift": (0x10, 0xA0, 0xA1),     # VK_SHIFT, LSHIFT, RSHIFT
    "lshift": (0xA0,),
    "rshift": (0xA1,),
    "win": (0x5B, 0x5C),             # VK_LWIN, VK_RWIN
    "space": (0x20,),
    "tab": (0x09,),
    "enter": (0x0D,),
    "esc": (0x1B,),
    "escape": (0x1B,),
    "insert": (0x2D,),
    "pause": (0x13,),
    "capslock": (0x14,),
}
for _i in range(1, 13):
    _VK_MAP[f"f{_i}"] = (0x6F + _i,)  # VK_F1 .. VK_F12
for _ch in "abcdefghijklmnopqrstuvwxyz0123456789":
    _VK_MAP[_ch] = (ord(_ch.upper()),)

SUPPORTED_HOTKEY_EXAMPLES = [
    "ralt",
    "right_alt",
    "ctrl+win",
    "ctrl+alt+space",
    "ctrl+shift+space",
    "alt+space",
    "f8",
    "f9",
    "f10",
    "insert",
    "pause",
]


def parse_hotkey(spec: str) -> Tuple[Tuple[int, ...], ...]:
    """Parse a '+'-separated hotkey string into groups of acceptable VK codes."""
    parts = [p.strip().lower() for p in (spec or "").split("+") if p.strip()]
    if not parts:
        raise ValueError("Hotkey cannot be empty.")

    groups = []
    for part in parts:
        if part not in _VK_MAP:
            raise ValueError(f"Unsupported key '{part}' in hotkey '{spec}'.")
        groups.append(_VK_MAP[part])
    return tuple(groups)


def normalize_hotkey(spec: str) -> str:
    """Validate and return a clean canonical representation like 'ctrl+alt+space'."""
    parts = [p.strip().lower() for p in (spec or "").split("+") if p.strip()]
    parse_hotkey(spec)
    return "+".join(parts)


def _default_win32_key_down(vk: int) -> bool:
    if os.name != "nt":
        return False
    import win32api
    return (win32api.GetAsyncKeyState(vk) & 0x8000) != 0


def is_combo_pressed(
    vk_groups: Tuple[Tuple[int, ...], ...],
    key_down_fn: Optional[Callable[[int], bool]] = None,
) -> bool:
    """Return True only when every key group in the combo has an active pressed key."""
    if not vk_groups:
        return False
    checker = key_down_fn or _default_win32_key_down
    return all(any(checker(vk) for vk in group) for group in vk_groups)


def _mask_modifier_menu_activation(vk_groups: Tuple[Tuple[int, ...], ...]) -> None:
    """Send an unassigned mask key while Alt/Win is held so releasing it won't open app menus."""
    if os.name != "nt":
        return
    menu_vks = {0x12, 0xA4, 0xA5, 0x5B, 0x5C}
    if any(vk in menu_vks for group in vk_groups for vk in group):
        try:
            import win32api
            win32api.keybd_event(0xE8, 0, 0, 0)
            win32api.keybd_event(0xE8, 0, 2, 0)
        except Exception:
            pass


class HotkeyPoller:
    """Background global hotkey monitor supporting dynamic hotkey updates."""

    def __init__(
        self,
        on_hold_start: Callable[[], None],
        on_hold_stop: Callable[[], None],
        on_toggle: Callable[[], None],
        on_tts: Callable[[], None],
        key_down_fn: Optional[Callable[[int], bool]] = None,
    ):
        self._on_hold_start = on_hold_start
        self._on_hold_stop = on_hold_stop
        self._on_toggle = on_toggle
        self._on_tts = on_tts
        self._key_down_fn = key_down_fn

        self._lock = threading.Lock()
        self._hold_groups: Tuple[Tuple[int, ...], ...] = parse_hotkey("ralt")
        self._toggle_groups: Tuple[Tuple[int, ...], ...] = parse_hotkey("f8")
        self._tts_groups: Tuple[Tuple[int, ...], ...] = parse_hotkey("f9")

        self._hold_active = False
        self._toggle_was = False
        self._tts_was = False
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def update_hotkeys(self, hold_spec: str, toggle_spec: str, tts_spec: str) -> None:
        """Safely update configured hotkeys at runtime without restarting."""
        hold = parse_hotkey(hold_spec)
        toggle = parse_hotkey(toggle_spec)
        tts = parse_hotkey(tts_spec)
        with self._lock:
            self._hold_groups = hold
            self._toggle_groups = toggle
            self._tts_groups = tts

    def start(self) -> None:
        """Start daemon polling thread."""
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Signal polling loop to terminate."""
        self._running = False

    def step(self) -> None:
        """Evaluate one polling tick (also used directly in deterministic unit tests)."""
        with self._lock:
            hold_g = self._hold_groups
            toggle_g = self._toggle_groups
            tts_g = self._tts_groups

        held = is_combo_pressed(hold_g, self._key_down_fn)
        if held and not self._hold_active:
            self._hold_active = True
            if self._key_down_fn is None:
                _mask_modifier_menu_activation(hold_g)
            self._on_hold_start()
        elif not held and self._hold_active:
            self._hold_active = False
            self._on_hold_stop()

        toggle_now = is_combo_pressed(toggle_g, self._key_down_fn)
        if toggle_now and not self._toggle_was:
            self._on_toggle()
        self._toggle_was = toggle_now

        tts_now = is_combo_pressed(tts_g, self._key_down_fn)
        if tts_now and not self._tts_was:
            self._on_tts()
        self._tts_was = tts_now

    def _loop(self) -> None:
        while self._running:
            time.sleep(0.02)
            try:
                self.step()
            except Exception as exc:
                logger.debug("Hotkey poll step error: %s", exc)
