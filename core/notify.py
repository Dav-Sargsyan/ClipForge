"""Windows: a notification in the corner, and starting together with the system."""
import os
import subprocess
import sys
import threading
from pathlib import Path

from . import paths
from .log import log_exc

APP = "ClipForge.App"
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
NO_WINDOW = 0x08000000

# the words come through the environment, never as part of the script
TOAST = """
[void][Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]
$x=[Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent(1)
$t=$x.GetElementsByTagName('text')
[void]$t.Item(0).AppendChild($x.CreateTextNode($env:CF_TITLE))
[void]$t.Item(1).AppendChild($x.CreateTextNode($env:CF_TEXT))
$n=[Windows.UI.Notifications.ToastNotification]::new($x)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:CF_APP).Show($n)
"""


def _register():
    """Windows shows a notification only from an app it knows by name."""
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\AppUserModelId" + "\\" + APP) as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, "ClipForge")
        winreg.SetValueEx(k, "IconUri", 0, winreg.REG_SZ, str(paths.ROOT / "assets" / "clipforge.ico"))


def toast(title, text=""):
    def work():
        try:
            _register()
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", TOAST], creationflags=NO_WINDOW, timeout=30,
                           capture_output=True, env=dict(os.environ, CF_TITLE=title[:120], CF_TEXT=text[:240], CF_APP=APP))
        except Exception:
            log_exc("notification")
    threading.Thread(target=work, daemon=True).start()


def _command():
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return f'"{w if w.exists() else exe}" -X utf8 "{paths.ROOT / "main.py"}" --min'


def autostart():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN) as k:
            return bool(winreg.QueryValueEx(k, "ClipForge")[0])
    except OSError:
        return False


def set_autostart(on):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as k:
        if on:
            winreg.SetValueEx(k, "ClipForge", 0, winreg.REG_SZ, _command())
        else:
            try:
                winreg.DeleteValue(k, "ClipForge")
            except FileNotFoundError:
                pass
    return autostart()
