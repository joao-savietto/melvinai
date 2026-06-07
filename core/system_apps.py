import os
import re
import platform
import subprocess
from typing import Any, Dict, List, Optional


class SystemAppsInfo:
    """
    Retrieves default applications and installed package managers across platforms.

    Supports Windows, macOS, and common Linux distributions (Ubuntu, Fedora, Arch,
    Debian, openSUSE, Alpine, Gentoo).
    """

    def __init__(self) -> None:
        self._platform: str = os.name
        self._system: str = _get_system_name()

    @property
    def platform(self) -> str:
        return self._platform

    @property
    def system(self) -> str:
        return self._system

    def get_all(self, max_installed: int = 100) -> Dict[str, Any]:
        """
        Returns all available information as a single dictionary.

        Args:
            max_installed: Maximum number of packages to list per package manager
                           (to avoid excessive output).

        Returns:
            dict: Complete system info with intuitive key names
        """
        result: Dict[str, Any] = {
            "operating_system": self.get_os_info(),
            "default_applications": self.get_default_apps(),
            "package_managers": self.get_package_managers(max_installed=max_installed),
        }
        return result

    def get_os_info(self) -> Dict[str, Any]:
        """
        Returns operating system identification information.

        Returns:
            dict: OS name, version, platform details
        """
        info: Dict[str, Any] = {
            "platform": self._platform,
            "system": self._system,
        }

        if self._platform == "nt":
            info["name"] = "Windows"
            info["version"] = _windows_version()

        elif self._platform == "darwin":
            info["name"] = "macOS"
            ver_lines = _subprocess_safe(["sw_vers", "-productVersion"])
            if ver_lines:
                info["version"] = ver_lines[0].strip()

        elif self._platform == "posix":
            info["name"] = self._detect_linux_distro()

        return info

    def get_default_apps(self) -> Dict[str, str]:
        """
        Returns the default applications for common categories.

        Categories: web_browser, mail_client, terminal_emulator, file_manager,
                    text_editor, media_player, shell

        Returns:
            dict: Category-to-application mapping
        """
        if self._platform == "nt":
            return self._get_windows_default_apps()
        elif self._platform == "darwin":
            return self._get_macos_default_apps()
        elif self._platform == "posix":
            return self._get_linux_default_apps()
        else:
            return {}

    def get_package_managers(self, max_installed: int = 100) -> Dict[str, Any]:
        """
        Returns detected package managers and their installed packages.

        Returns:
            dict: Package manager names mapped to dicts with 'available' (bool),
                  'version' (str or None), and optionally 'installed_packages' (list)
        """
        result: Dict[str, Any] = {}

        if self._platform == "nt":
            result.update(self._windows_package_managers(max_installed))
        elif self._platform == "darwin":
            result.update(self._macos_package_managers(max_installed))
        elif self._platform == "posix":
            result.update(self._linux_package_managers(max_installed))

        return result

    # Platform: Windows

    def _get_windows_default_apps(self) -> Dict[str, str]:
        apps: Dict[str, str] = {}

        protocols = ["http", "https", "mailto", "tel"]
        for proto in protocols:
            handler = self._windows_protocol_handler(proto)
            if handler:
                apps[proto + "_protocol"] = handler

        web = self._windows_default("html", "http")
        if web:
            apps["web_browser"] = web
        mail = self._windows_default("mailto")
        if mail:
            apps["mail_client"] = mail

        terminal = self._detect_windows_terminal()
        if terminal:
            apps["terminal_emulator"] = terminal

        file_mgr = self._windows_default("Directory")
        if file_mgr:
            apps["file_manager"] = file_mgr

        text_editor = self._windows_default("txtfile")
        if text_editor:
            apps["text_editor"] = text_editor

        shell = self._detect_windows_shell()
        if shell:
            apps["shell"] = shell

        return apps

    def _windows_default(self, ext: str, protocol: str = "") -> Optional[str]:
        """Get default application for a file extension or URL protocol."""
        try:
            import winreg  # type: ignore[import-untyped]

            reg_path = f"Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\FileExts\\.{ext}"
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path) as key:
                    user_prog, _ = winreg.QueryValueEx(key, "ProgId")
                    registered_apps = self._windows_app_from_progid(user_prog)
                    if registered_apps:
                        return registered_apps[0]
            except FilesNotFound:
                pass

            prog_id, _, _ = self._windows_get_file_extension(ext)
            if prog_id:
                registered_apps = self._windows_app_from_progid(prog_id)
                if registered_apps:
                    return registered_apps[0]

            if protocol:
                handler = self._windows_protocol_handler(protocol)
                if handler:
                    return handler
        except Exception:
            pass
        return None

    def _windows_get_file_extension(self, ext: str):
        try:
            import winreg  # type: ignore[import-untyped]

            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, f".{ext}") as key:
                return winreg.QueryValueEx(key, "")
        except Exception:
            raise FilesNotFound()

    def _windows_app_from_progid(self, prog_id):
        try:
            import winreg  # type: ignore[import-untyped]

            apps = []
            with winreg.OpenKey(
                winreg.HKEY_CLASSES_ROOT, f"{prog_id}\\shell\\open\\command"
            ) as key:
                cmd, _ = winreg.QueryValueEx(key, "")
                parts = cmd.strip().replace('"', "").split(" ")
                if parts:
                    apps.append(parts[0])
            return apps
        except Exception:
            return []

    def _windows_protocol_handler(self, protocol: str) -> Optional[str]:
        try:
            import winreg  # type: ignore[import-untyped]

            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, f"{protocol}") as key:
                _, _ = winreg.QueryValueEx(key, "")
                prog_id = _
                cmd_key_path = f"{prog_id}\\shell\\open\\command"
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, cmd_key_path) as key:
                cmd, _ = winreg.QueryValueEx(key, "")
                app = cmd.strip().replace('"', "").split(" ")[0]
                return app if app else None
        except Exception:
            return None

    def _detect_windows_terminal(self):
        env_term = os.environ.get("WT_DEFAULT_PROFILE")
        wsl_term = os.environ.get("WT_SESSION")
        if wsl_term or env_term:
            return "Windows Terminal"
        return "cmd"

    def _detect_windows_shell(self):
        shell_path = os.environ.get("COMSPEC", "C:\\Windows\\System32\\cmd.exe")
        pwshell = os.environ.get("PWD")
        if pwshell and "powershell" in pwshell.lower():
            return "PowerShell"
        if shell_path.endswith("pwsh.exe") or shell_path.endswith("powershell.exe"):
            return "PowerShell"
        return shell_path

    def _windows_package_managers(self, max_installed: int) -> Dict[str, Any]:
        result: Dict[str, Any] = {}

        wm = AppInfo()
        wm.available = _command_exists("winget")
        if wm.available:
            ver = _subprocess_safe(["winget", "--version"])
            wm.version = ver[0].strip() if ver else None
            if max_installed > 0:
                pkgs = _subprocess_safe(["winget", "list", "--exact"])
                if pkgs and len(pkgs) > 0:
                    wm.installed_packages = [p.split()[0] for p in pkgs[:max_installed]]
        result["winget"] = wm.to_dict()

        wm2 = AppInfo()
        has_scoop = os.environ.get("SCOOP") or _command_exists("scoop")
        if has_scoop:
            wm2.available = True
            ver = _subprocess_safe(["scoop", "version"])
            wm2.version = ver[0].strip() if ver else None
        result["scoop"] = wm2.to_dict()

        wm3 = AppInfo()
        if _command_exists("choco"):
            wm3.available = True
            ver = _subprocess_safe(["choco", "--version"])
            wm3.version = ver[0].strip() if ver else None
        result["chocolatey"] = wm3.to_dict()

    # Platform: macOS

    def _get_macos_default_apps(self) -> Dict[str, str]:
        apps: Dict[str, str] = {}

        candidates = ["/Applications/Safari.app", "/Applications/Chrome.app"]
        for c in candidates:
            if os.path.exists(c):
                apps["web_browser"] = os.path.basename(c).replace(".app", "")
                break

        mail_candidates = ["/Applications/Mail.app"]
        for c in mail_candidates:
            if os.path.exists(c):
                apps["mail_client"] = os.path.basename(c).replace(".app", "")
                break

        terminal_paths = ["/System/Applications/Utilities/Terminal.app"]
        for p in terminal_paths:
            if os.path.exists(p):
                apps["terminal_emulator"] = "Terminal"
                shell_path_lines = _subprocess_safe(
                    ["defaults", "read", "com.apple.Terminal", "ShellPath"]
                )
                if shell_path_lines:
                    apps["shell"] = shell_path_lines[0].strip()
                break

        file_mgr_candidates = ["/Applications/Finder.app"]
        for c in file_mgr_candidates:
            if os.path.exists(c):
                apps["file_manager"] = "Finder"
                break

        return apps

    def _macos_package_managers(self, max_installed: int) -> Dict[str, Any]:
        result: Dict[str, Any] = {}

        wm = AppInfo()
        if _command_exists("brew"):
            wm.available = True
            ver = _subprocess_safe(["brew", "--version"])
            if ver:
                wm.version = ver[0].strip()
            if max_installed > 0:
                pkgs = _subprocess_safe(["brew", "list"])
                if pkgs and len(pkgs) > 0:
                    wm.installed_packages = [p.strip() for p in pkgs[:max_installed]]
        result["homebrew"] = wm.to_dict()

        wm2 = AppInfo()
        if _command_exists("port"):
            wm2.available = True
            ver = _subprocess_safe(["port", "-v"])
            if ver:
                wm2.version = ver[0].strip()
            if max_installed > 0:
                pkgs = _subprocess_safe(["port", "list", "installed"])
                if pkgs and len(pkgs) > 0:
                    wm2.installed_packages = [
                        p.replace("|", ":").strip() for p in pkgs[:max_installed]
                    ]
        result["macports"] = wm2.to_dict()

        wm3 = AppInfo()
        if _command_exists("pkgutil"):
            wm3.available = True
            ver = _subprocess_safe(["pkgutil", "--pkgs"])
            if ver and len(ver) > 0:
                wm3.installed_packages = [p.strip() for p in ver[:max_installed]]
        result["pkgutil"] = wm3.to_dict()

    # Platform: Linux

    def _detect_linux_distro(self) -> str:
        try:
            with open("/etc/os-release", "r") as f:
                for line in f:
                    if line.startswith("PRETTY_NAME="):
                        return line.split("=", 1)[1].strip().strip('"')
        except Exception:
            pass
        name = platform.system().lower()
        if name == "linux":
            return "Linux"
        return platform.system()

    def _get_linux_default_apps(self) -> Dict[str, str]:
        apps: Dict[str, str] = {}

        browser = self._linux_xdg_handler("http", None)
        if browser:
            apps["web_browser"] = browser

        mail = self._linux_xdg_handler("mailto", None)
        if mail:
            apps["mail_client"] = mail

        file_mgr = self._linux_xdg_handler("inode/directory", None)
        if file_mgr:
            apps["file_manager"] = file_mgr

        terminal = self._get_linux_default_terminal()
        if terminal:
            apps["terminal_emulator"] = terminal

        text_editor = self._linux_xdg_handler("text/plain", None)
        if text_editor:
            apps["text_editor"] = text_editor

        shell = os.environ.get("SHELL", "/bin/bash")
        apps["shell"] = os.path.basename(shell)

        return apps

    def _linux_xdg_handler(
        self, uri_scheme: str, x_category: Optional[str]
    ) -> Optional[str]:
        # Protocol handlers for URLs use x-scheme-handler/{scheme}
        mime_types = [f"x-scheme-handler/{uri_scheme}", uri_scheme]
        if x_category:
            mime_types.append(f"X-Ubuntu-gettext-domain:{x_category}")

        for mime in mime_types:
            try:
                result = subprocess.run(
                    ["xdg-mime", "query", "default", mime],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                if result.returncode == 0 and result.stdout.strip():
                    return self._desktop_name_to_app(result.stdout.strip())
            except Exception:
                pass

        # Try gio as fallback (Ubuntu/desktop-integration path)
        try:
            result = subprocess.run(
                ["gio", "mime", uri_scheme],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0 and "default" in result.stdout.lower():
                match = re.search(r"(\S+\.desktop)", result.stdout)
                if match:
                    return self._desktop_name_to_app(match.group(1))
        except Exception:
            pass

        # Try xdg-settings (Chrome/Chromium default browser path)
        try:
            result = subprocess.run(
                ["xdg-settings", "get", "default-browser"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0 and result.stdout.strip():
                desktop_file = result.stdout.strip()
                return self._desktop_name_to_app(desktop_file)
        except Exception:
            pass

        # Try kreadconfig for KDE Plasma
        try:
            if _command_exists("kreadconfig5"):
                for section in ["DefaultApplications", "KDE"]:
                    result = subprocess.run(
                        [
                            "kreadconfig5",
                            "--group",
                            section,
                            "--key",
                            "BrowserApplication",
                        ],
                        capture_output=True,
                        text=True,
                        timeout=5,
                    )
                    if result.returncode == 0 and result.stdout.strip():
                        app_name = result.stdout.strip()
                        if _command_exists(app_name):
                            return app_name
        except Exception:
            pass

        # Last resort: scan /etc/alternatives for the scheme
        alt_path = f"/etc/alternatives/{uri_scheme}"
        if os.path.islink(alt_path) or os.path.exists(alt_path):
            target = os.readlink(alt_path) if os.path.islink(alt_path) else alt_path
            basename = os.path.basename(target).replace(".desktop", "")
            return basename

        return None

    def _desktop_name_to_app(self, desktop_file: str) -> Optional[str]:
        """Look up the exec/name key from a .desktop file."""
        paths = [
            f"/usr/share/applications/{desktop_file}",
            f"/usr/local/share/applications/{desktop_file}",
            os.path.expanduser(f"~/.local/share/applications/{desktop_file}"),
            f"/var/lib/flatpak/exports/share/applications/{desktop_file}",
        ]
        for p in paths:
            if not p.endswith(".desktop"):
                p += ".desktop"
            try:
                with open(p, "r") as f:
                    section = False
                    exec_line = None
                    name_line = None
                    clean_name = None
                    for line in f:
                        stripped = line.strip()
                        if stripped.startswith("["):
                            section = True if not stripped.startswith("#") else False
                            continue
                        if section and stripped.startswith("Exec=") and not exec_line:
                            exec_cmd = stripped[5:]
                            if exec_cmd.strip().startswith("/usr/bin/flatpak run"):
                                # Flatpak apps: skip exec parsing, use Name= key instead
                                pass  # Will fall through to read Name= below
                            else:
                                app_exec = exec_cmd.split()[0].replace("%", "")
                                clean_name = os.path.basename(app_exec)
                        elif section and stripped.startswith("Name=") and not name_line:
                            name_line = stripped[5:]
                    if clean_name:
                        return clean_name
                    if name_line:
                        return name_line
            except Exception:
                continue
        return desktop_file.replace(".desktop", "")

    def _get_linux_default_terminal(self) -> Optional[str]:
        try:
            result = subprocess.run(
                ["gio", "mime", "-q", "application/x-terminal-emulator"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0 and "terminal" in result.stdout.lower():
                return self._linux_xdg_handler("application/x-terminal-emulator", None)
        except Exception:
            pass

        # Read kitty/foot/wezterm config as fallback for recent terminals
        if os.path.exists(os.path.expanduser("~/.config/dconf/user")):
            try:
                result = subprocess.run(
                    [
                        "dconf",
                        "read",
                        "/org/gnome/desktop/default-applications/terminal/exec",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                if result.returncode == 0 and result.stdout.strip():
                    return result.stdout.strip().strip("'")
            except Exception:
                pass

        # Fallback candidates
        for candidate in [
            "gnome-terminal",
            "konsole",
            "kitty",
            "alacritty",
            "foot",
            "wezterm",
        ]:
            if _command_exists(candidate):
                return candidate

        return None

    def _linux_package_managers(self, max_installed: int) -> Dict[str, Any]:
        result: Dict[str, Any] = {}

        # apt / dpkg (Debian/Ubuntu/Mint etc.)
        wm = AppInfo()
        if _command_exists("apt"):
            wm.available = True
            ver = _subprocess_safe(["apt", "--version"])
            if ver:
                wm.version = ver[0].strip().split("\n")[0]
            if max_installed > 0:
                pkgs = _subprocess_safe(["dpkg-query", "-W", "-f=${Package}\n"])
                if pkgs and len(pkgs) > 0:
                    wm.installed_packages = [p.strip() for p in pkgs[:max_installed]]
        result["apt"] = wm.to_dict()

        # pacman (Arch/Manjaro)
        wm2 = AppInfo()
        if _command_exists("pacman"):
            wm2.available = True
            ver = _subprocess_safe(["pacman", "--version"])
            if ver:
                wm2.version = ver[0].strip()
            if max_installed > 0:
                pkgs = _subprocess_safe(["pacman", "-Qq"])
                if pkgs and len(pkgs) > 0:
                    wm2.installed_packages = [p.strip() for p in pkgs[:max_installed]]
        result["pacman"] = wm2.to_dict()

        # dnf (Fedora/RHEL/CentOS/Alma/Rocky)
        wm3 = AppInfo()
        if _command_exists("dnf"):
            wm3.available = True
            ver = _subprocess_safe(["dnf", "--version"])
            if ver:
                wm3.version = ver[0].strip() if ver else None
            if max_installed > 0:
                pkgs = _subprocess_safe(
                    ["dnf", "repoquery", "--installed", "--qf=%{name}"]
                )
                if pkgs and len(pkgs) > 0:
                    wm3.installed_packages = [p.strip() for p in pkgs[:max_installed]]
        result["dnf"] = wm3.to_dict()

        # yum (older RHEL/CentOS)
        wm4 = AppInfo()
        if _command_exists("yum"):
            wm4.available = True
            ver = _subprocess_safe(["yum", "--version"])
            if ver:
                wm4.version = str(ver[0].strip())
            if max_installed > 0:
                pkgs = _subprocess_safe(["yum", "list", "installed"])
                if pkgs and len(pkgs) > 1:
                    wm4.installed_packages = [
                        p.strip().split(".")[0] for p in pkgs[1 : max_installed + 1]
                    ]
        result["yum"] = wm4.to_dict()

        # zypper (openSUSE)
        wm5 = AppInfo()
        if _command_exists("zypper"):
            wm5.available = True
            ver = _subprocess_safe(["zypper", "--version"])
            if ver:
                wm5.version = ver[0].strip()
        result["zypper"] = wm5.to_dict()

        # apk (Alpine)
        wm6 = AppInfo()
        if _command_exists("apk"):
            wm6.available = True
            ver = _subprocess_safe(["apk", "--version"])
            if ver:
                wm6.version = ver[0].strip()
            if max_installed > 0:
                pkgs = _subprocess_safe(["apk", "list", "--installed"])
                if pkgs and len(pkgs) > 1:
                    wm6.installed_packages = [
                        p.strip().split("-")[0] for p in pkgs[1 : max_installed + 1]
                    ]
        result["apk"] = wm6.to_dict()

        # snap (cross-distro)
        wm7 = AppInfo()
        if _command_exists("snap"):
            wm7.available = True
            ver = _subprocess_safe(["snap", "--version"])
            if ver:
                wm7.version = ver[0].strip()
        result["snap"] = wm7.to_dict()

        # flatpak (cross-distro)
        wm8 = AppInfo()
        if _command_exists("flatpak"):
            wm8.available = True
            ver = _subprocess_safe(["flatpak", "--version"])
            if ver:
                wm8.version = ver[0].strip()
        result["flatpak"] = wm8.to_dict()

        # paru (Arch AUR helper)
        wm9 = AppInfo()
        if _command_exists("paru"):
            wm9.available = True
            ver = _subprocess_safe(["paru", "--version"])
            if ver:
                wm9.version = ver[0].strip()
        result["paru"] = wm9.to_dict()

        # yay (Arch AUR helper)
        wm10 = AppInfo()
        if _command_exists("yay"):
            wm10.available = True
            ver = _subprocess_safe(["yay", "--version"])
            if ver:
                wm10.version = ver[0].strip()

        # yay (Arch AUR helper)
        wm10 = AppInfo()
        if _command_exists("yay"):
            wm10.available = True
            ver = _subprocess_safe(["yay", "--version"])
            if ver:
                wm10.version = ver[0].strip()
        result["yay"] = wm10.to_dict()

        return result


class FilesNotFound(Exception):
    """Raised when Windows registry keys are not found."""

    pass


class AppInfo:
    """Internal helper to track package manager status."""

    def __init__(self) -> None:
        self.available: bool = False
        self.version: Optional[str] = None
        self.installed_packages: List[str] = []

    def to_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {
            "available": self.available,
            "version": self.version if self.version else None,
        }
        if self.installed_packages:
            d["installed_packages"] = self.installed_packages
        return d


def _get_system_name() -> str:
    name = platform.system().lower()
    if name == "linux" or name == "posix":
        return "linux"
    elif name == "windows":
        return "windows"
    elif name == "darwin":
        return "macos"
    else:
        return name


def _windows_version() -> str:
    """Get Windows version string via ctypes (Windows only)."""
    try:
        import ctypes  # type: ignore[import-untyped]

        return str(ctypes.windll.kernel32.GetVersion())  # type: ignore[union-attr]
    except Exception:
        pass
    return platform.version() if os.name == "nt" else ""


def _command_exists(cmd: str) -> bool:
    """Check if a command exists in PATH."""
    return (
        subprocess.run(
            ["which", cmd] if os.name != "nt" else ["where", cmd],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3,
        ).returncode
        == 0
    )


def _subprocess_safe(cmd: List[str]) -> Optional[List[str]]:
    """Run a command, returning stdout lines or None on failure."""
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            return None
        output = result.stdout.strip()
        if not output:
            return None
        return [line for line in output.split("\n") if line.strip()]
    except Exception:
        return None
