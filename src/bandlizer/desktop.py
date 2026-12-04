"""Register / unregister Bandlizer as a native desktop app (Start Menu & Taskbar)."""

from __future__ import annotations

import os
import struct
import subprocess
import sys
from pathlib import Path

from platformdirs import user_data_dir

from bandlizer import APP_NAME

APP_USER_MODEL_ID = "Bandlizer.Desktop.App"


def pack_ico(png_frames: list[tuple[int, bytes]]) -> bytes:
    """Pack ``[(size, png_bytes), ...]`` into a standard Windows ``.ico`` file."""
    count = len(png_frames)
    header = struct.pack("<HHH", 0, 1, count)  # reserved=0, type=1 (ICO), count
    offset = 6 + 16 * count
    entries = bytearray()
    payload = bytearray()
    for size, png in png_frames:
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset)
        payload += png
        offset += len(png)
    return bytes(header) + bytes(entries) + bytes(payload)


def _export_icon_files(data_dir: Path) -> tuple[Path, Path]:
    """Render Bandlizer's official vector logo into ``.ico`` and ``.png`` files."""
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QGuiApplication

    from bandlizer.ui.icon import render_app_icon_pixmap

    app = QGuiApplication.instance() or QGuiApplication([])
    _ = app  # keep alive during rendering

    data_dir.mkdir(parents=True, exist_ok=True)
    png_frames: list[tuple[int, bytes]] = []
    png_256 = b""
    for sz in (16, 24, 32, 48, 64, 128, 256):
        pm = render_app_icon_pixmap(sz)
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        pm.save(buf, "PNG")
        raw = bytes(buf.data())
        png_frames.append((sz, raw))
        if sz == 256:
            png_256 = raw

    ico_path = data_dir / "bandlizer.ico"
    png_path = data_dir / "bandlizer.png"
    ico_path.write_bytes(pack_ico(png_frames))
    png_path.write_bytes(png_256)
    return ico_path, png_path


def _find_launcher() -> tuple[str, str]:
    """Return ``(executable, arguments)`` for launching the GUI without a console."""
    exe_dir = Path(sys.executable).parent
    if sys.platform == "win32":
        gui_exe = exe_dir / "bandlizer-gui.exe"
        if gui_exe.is_file():
            return str(gui_exe), ""
        pythonw = exe_dir / "pythonw.exe"
        if pythonw.is_file():
            return str(pythonw), "-m bandlizer"
        return sys.executable, "-m bandlizer"
    cli_bin = exe_dir / "bandlizer-gui"
    if cli_bin.is_file():
        return str(cli_bin), ""
    cli_bin = exe_dir / "bandlizer"
    if cli_bin.is_file():
        return str(cli_bin), ""
    return sys.executable, "-m bandlizer"


def _windows_start_menu_lnk() -> Path:
    appdata = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    return appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{APP_NAME}.lnk"


def _windows_desktop_lnk() -> Path:
    return Path.home() / "Desktop" / f"{APP_NAME}.lnk"


def _create_windows_shortcut(lnk_path: Path, target: str, args: str, icon: Path) -> None:
    """Create a Windows ``.lnk`` shortcut with AppUserModelID for clean Taskbar pinning."""
    lnk_path.parent.mkdir(parents=True, exist_ok=True)
    # Escape single quotes for PowerShell single-quoted strings
    def ps(s: str) -> str:
        return "'" + s.replace("'", "''") + "'"

    script = f"""
$ErrorActionPreference = 'Stop'
$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut({ps(str(lnk_path))})
$sc.TargetPath = {ps(target)}
$sc.Arguments = {ps(args)}
$sc.WorkingDirectory = {ps(str(Path.home()))}
$sc.Description = 'Bandlizer - Offline stem splitter, multi-track studio & Bandle game'
$sc.IconLocation = {ps(f'{icon},0')}
$sc.Save()

# Stamp System.AppUserModel.ID onto the shortcut so Windows groups & pins it with Bandlizer's icon
$code = @'
using System;
using System.Runtime.InteropServices;

public static class ShortcutAppId {{
    [StructLayout(LayoutKind.Sequential, Pack = 4)]
    public struct PROPERTYKEY {{
        public Guid fmtid;
        public uint pid;
    }}
    [StructLayout(LayoutKind.Explicit)]
    public struct PROPVARIANT {{
        [FieldOffset(0)] public ushort vt;
        [FieldOffset(8)] public IntPtr pwszVal;
    }}
    [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IPropertyStore {{
        int GetCount(out uint cProps);
        int GetAt(uint iProp, out PROPERTYKEY pkey);
        int GetValue(ref PROPERTYKEY key, out PROPVARIANT pv);
        int SetValue(ref PROPERTYKEY key, ref PROPVARIANT pv);
        int Commit();
    }}
    [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
    static extern void SHGetPropertyStoreFromParsingName(
        string pszPath, IntPtr pbc, uint flags, ref Guid riid, out IPropertyStore ppv);

    public static void Set(string path, string appId) {{
        Guid iid = new Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99");
        IPropertyStore store;
        SHGetPropertyStoreFromParsingName(path, IntPtr.Zero, 2 /* GPS_READWRITE */, ref iid, out store);
        PROPERTYKEY key = new PROPERTYKEY {{
            fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"),
            pid = 5 // System.AppUserModel.ID
        }};
        PROPVARIANT pv = new PROPVARIANT {{
            vt = 31, // VT_LPWSTR
            pwszVal = Marshal.StringToCoTaskMemUni(appId)
        }};
        try {{
            store.SetValue(ref key, ref pv);
            store.Commit();
        }} finally {{
            Marshal.FreeCoTaskMem(pv.pwszVal);
            Marshal.ReleaseComObject(store);
        }}
    }}
}}
'@
Add-Type -TypeDefinition $code -Language CSharp
[ShortcutAppId]::Set({ps(str(lnk_path))}, {ps(APP_USER_MODEL_ID)})
"""
    res = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True,
        text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if res.returncode != 0:
        raise RuntimeError(f"Failed to create Windows shortcut:\n{res.stderr.strip() or res.stdout.strip()}")


def install_desktop(desktop_shortcut: bool = False) -> list[Path]:
    """Register Bandlizer in the OS app launcher (Start Menu / .desktop)."""
    data_dir = Path(user_data_dir(APP_NAME, appauthor=False))
    ico_path, png_path = _export_icon_files(data_dir)
    target, args = _find_launcher()
    created: list[Path] = []

    if sys.platform == "win32":
        sm = _windows_start_menu_lnk()
        _create_windows_shortcut(sm, target, args, ico_path)
        created.append(sm)
        if desktop_shortcut:
            desk = _windows_desktop_lnk()
            _create_windows_shortcut(desk, target, args, ico_path)
            created.append(desk)
        return created

    if sys.platform.startswith("linux"):
        apps_dir = Path.home() / ".local" / "share" / "applications"
        apps_dir.mkdir(parents=True, exist_ok=True)
        desktop_file = apps_dir / "bandlizer.desktop"
        exec_line = f'"{target}" {args}'.strip()
        desktop_file.write_text(
            "[Desktop Entry]\n"
            "Type=Application\n"
            f"Name={APP_NAME}\n"
            "Comment=Offline stem splitter, multi-track studio & Bandle game\n"
            f"Exec={exec_line} %F\n"
            f"Icon={png_path}\n"
            "Categories=AudioVideo;Audio;Music;\n"
            "Terminal=false\n",
            encoding="utf-8",
        )
        created.append(desktop_file)
        return created

    raise RuntimeError(f"Desktop registration is not yet supported on {sys.platform}.")


def uninstall_desktop() -> list[Path]:
    """Remove Bandlizer's Start Menu / Desktop shortcuts and icon files."""
    removed: list[Path] = []
    if sys.platform == "win32":
        for p in (_windows_start_menu_lnk(), _windows_desktop_lnk()):
            if p.is_file():
                p.unlink()
                removed.append(p)
    elif sys.platform.startswith("linux"):
        p = Path.home() / ".local" / "share" / "applications" / "bandlizer.desktop"
        if p.is_file():
            p.unlink()
            removed.append(p)

    data_dir = Path(user_data_dir(APP_NAME, appauthor=False))
    for name in ("bandlizer.ico", "bandlizer.png"):
        p = data_dir / name
        if p.is_file():
            p.unlink()
            removed.append(p)
    return removed
