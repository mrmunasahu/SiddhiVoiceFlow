"""Active foreground application detector for context-aware dictation and history."""

from dataclasses import dataclass
import logging
import os

logger = logging.getLogger("SiddhiVoiceFlow.Context")


@dataclass(frozen=True)
class AppContext:
    """Detected foreground window details and inferred dictation mode."""

    app_name: str
    process_name: str
    window_title: str
    suggested_mode: str


_PROCESS_PROFILES = {
    "code.exe": ("VS Code", "coding"),
    "cursor.exe": ("Cursor", "coding"),
    "pycharm64.exe": ("PyCharm", "coding"),
    "idea64.exe": ("IntelliJ IDEA", "coding"),
    "windowsterminal.exe": ("Windows Terminal", "coding"),
    "wt.exe": ("Windows Terminal", "coding"),
    "powershell.exe": ("PowerShell", "coding"),
    "pwsh.exe": ("PowerShell", "coding"),
    "cmd.exe": ("Command Prompt", "coding"),
    "winword.exe": ("Microsoft Word", "formal_email"),
    "outlook.exe": ("Microsoft Outlook", "formal_email"),
    "olk.exe": ("Microsoft Outlook", "formal_email"),
    "thunderbird.exe": ("Thunderbird", "formal_email"),
    "whatsapp.exe": ("WhatsApp", "translate_en"),
    "telegram.exe": ("Telegram", "translate_en"),
    "slack.exe": ("Slack", "polish_en"),
    "discord.exe": ("Discord", "translate_en"),
    "notepad.exe": ("Notepad", "translate_en"),
    "chrome.exe": ("Google Chrome", "translate_en"),
    "msedge.exe": ("Microsoft Edge", "translate_en"),
    "firefox.exe": ("Firefox", "translate_en"),
}

_FORMAL_TITLE_HINTS = ("gmail", "outlook", "mail", "google docs", "word", "overleaf")
_CODING_TITLE_HINTS = ("github", "gitlab", "stack overflow", "terminal", "jupyter")


def classify_app(process_name: str, window_title: str) -> AppContext:
    """Classify foreground process and title into a friendly app name and mode."""
    proc_lower = (process_name or "").strip().lower()
    title_clean = (window_title or "").strip()
    title_lower = title_clean.lower()

    if proc_lower in _PROCESS_PROFILES:
        friendly, mode = _PROCESS_PROFILES[proc_lower]
    else:
        stem = os.path.splitext(proc_lower)[0] if proc_lower else "Active Application"
        friendly = stem.replace("_", " ").title() if stem != "active application" else "Active Application"
        mode = "translate_en"

    # Refine browser sessions using page title keywords.
    if proc_lower in ("chrome.exe", "msedge.exe", "firefox.exe", "brave.exe"):
        if any(hint in title_lower for hint in _CODING_TITLE_HINTS):
            mode = "coding"
        elif any(hint in title_lower for hint in _FORMAL_TITLE_HINTS):
            mode = "formal_email"

    return AppContext(
        app_name=friendly,
        process_name=proc_lower,
        window_title=title_clean,
        suggested_mode=mode,
    )


def get_active_app_context() -> AppContext:
    """Inspect the active Windows foreground window cleanly without external dependencies."""
    if os.name != "nt":
        return AppContext("Active Application", "", "", "translate_en")

    try:
        import ctypes
        import ctypes.wintypes as wintypes
        import win32gui

        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return AppContext("Active Application", "", "", "translate_en")

        title = win32gui.GetWindowText(hwnd) or ""
        pid = wintypes.DWORD(0)
        ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))

        proc_name = ""
        if pid.value:
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            if handle:
                try:
                    buf = ctypes.create_unicode_buffer(512)
                    size = wintypes.DWORD(len(buf))
                    if ctypes.windll.kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                        proc_name = os.path.basename(buf.value)
                finally:
                    ctypes.windll.kernel32.CloseHandle(handle)

        return classify_app(proc_name, title)
    except Exception as exc:
        logger.debug("Foreground detection failed: %s", exc)
        return AppContext("Active Application", "", "", "translate_en")
