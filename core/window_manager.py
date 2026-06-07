"""Cross-platform window manager for Melvin AI.

Provides window enumeration, focus management, and window information
retrieval across Windows, macOS, and Linux (X11 and Wayland).
"""

import abc
import json
import logging
import os
import platform
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from fastllm import tool

from core.schemas import (
    NoArgsRequest,
    WindowManagerFocusRequest,
    WindowManagerLaunchRequest,
    WindowManagerListRequest,
)

logger = logging.getLogger(__name__)


@dataclass
class WindowInfo:
    """Structured information about a single GUI window."""

    title: str
    pid: Optional[int] = None
    app_name: Optional[str] = None
    window_id: Optional[int] = None
    class_name: Optional[str] = None
    desktop: int = 0
    x: int = 0
    y: int = 0
    width: int = 0
    height: int = 0
    is_visible: bool = True
    is_minimized: bool = False
    is_focused: bool = False
    monitor: int = 0
    extra: Dict[str, str] = field(default_factory=dict)

    @property
    def bounds(self) -> Dict[str, int]:
        """Return window geometry as a dict."""
        return {
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
        }

    def __str__(self) -> str:
        """Human-readable summary."""
        parts = []
        if self.title:
            parts.append(f'title="{self.title}"')
        if self.app_name:
            parts.append(f'app="{self.app_name}"')
        if self.pid is not None:
            parts.append(f"pid={self.pid}")
        if self.window_id is not None:
            parts.append(f"wid={self.window_id}")
        return f"Window({', '.join(parts)})"


class WindowManager(abc.ABC):
    """Abstract base for cross-platform window managers."""

    @abc.abstractmethod
    def list_windows(
        self,
        only_visible: bool = True,
        exclude_minimized: bool = True,
        include_self: bool = False,
    ) -> List[WindowInfo]:
        """List all GUI windows.

        Args:
            only_visible: Only return windows that are currently visible.
            exclude_minimized: Skip minimized windows.
            include_self: Include this process's own windows.

        Returns:
            List of WindowInfo for each matching window.
        """

    @abc.abstractmethod
    def focus_window(self, query: str) -> bool:
        """Focus (bring to front) a window matching the query.

        Query can be:
            - A window title (partial match, case-insensitive)
            - An app name (partial match, case-insensitive)
            - A PID as a string (e.g. "1234")
            - A window ID as a string (e.g. "0x123ABC" or "12345678")

        Args:
            query: Search string for window identification.

        Returns:
            True if a window was found and focused, False otherwise.
        """

    @abc.abstractmethod
    def get_focused(self) -> Optional[WindowInfo]:
        """Get the currently focused (active) window.

        Returns:
            WindowInfo for the active window, or None if unavailable.
        """

    @abc.abstractmethod
    def launch_app(self, name: str) -> bool:
        """Launch an application by name.

        Unlike :meth:`focus_window`, this always starts the app. Callers
        should focus first and only launch when no matching window exists,
        to avoid spawning duplicate instances.

        Args:
            name: Application name or command to launch.

        Returns:
            True if a launch was successfully initiated, False otherwise.
        """

    def find_window(
        self, query: str, *, first_only: bool = True
    ) -> List[WindowInfo]:
        """Find windows matching a query string.

        Searches title and app_name (case-insensitive partial match).

        Args:
            query: Search string.
            first_only: If True, return only the first match.

        Returns:
            List of matching WindowInfo objects.
        """
        windows = self.list_windows()
        matches = [
            w for w in windows
            if query.lower() in (w.title or "").lower()
            or query.lower() in (w.app_name or "").lower()
        ]
        return [matches[0]] if first_only and matches else matches


# ---- Linux backends ----


class _LinuxCLIWindowManager(WindowManager):
    """Linux window manager using xdotool + wmctrl CLI tools.

    Works on both X11 and Wayland (via XWayland bridge). On Wayland,
    some metadata (WM_CLASS, PID) may be incomplete for native Wayland apps.
    """

    def __init__(self) -> None:
        self._my_pid = os.getpid()
        self._check_tools()

    def _check_tools(self) -> None:
        """Verify required CLI tools are available."""
        for tool_name in ("xdotool", "wmctrl"):
            if not _command_exists(tool_name):
                logger.warning(
                    "CLI tool '%s' not found. Window management may be limited.",
                    tool_name,
                )

    def _run_cmd(self, cmd: List[str]) -> Optional[str]:
        """Run a command and return stdout, or None on failure."""
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode != 0:
                logger.debug("Command failed: %s — %s", cmd, result.stderr.strip())
                return None
            return result.stdout.strip()
        except Exception as e:
            logger.debug("Command error: %s — %s", cmd, e)
            return None

    def list_windows(
        self,
        only_visible: bool = True,
        exclude_minimized: bool = True,
        include_self: bool = False,
    ) -> List[WindowInfo]:
        """List windows via xdotool + wmctrl."""
        windows: List[WindowInfo] = []

        # Get window IDs from xdotool
        # Note: --onlyvisible flag is not supported on all xdotool versions
        # so we filter visibility manually
        search_cmd = ["xdotool", "search", "--name", ""]
        wid_str = self._run_cmd(search_cmd)
        if not wid_str:
            return windows

        # Build wmctrl lookup tables ONCE (not per-window). wmctrl -lp/-lG
        # enumerate every window, so calling them inside the loop made
        # list_windows O(n^2) in subprocess spawns. Index by window id.
        pid_by_wid: Dict[int, int] = {}
        geo_by_wid: Dict[int, tuple] = {}

        wmctrl_pid = self._run_cmd(["wmctrl", "-lp"]) or ""
        wmctrl_geo = self._run_cmd(["wmctrl", "-lG"]) or ""

        for line in wmctrl_pid.splitlines():
            parts = line.split()
            if len(parts) >= 3:
                try:
                    line_wid = int(parts[0], 16)
                    pid_by_wid[line_wid] = int(parts[2])
                except ValueError:
                    continue

        for line in wmctrl_geo.splitlines():
            parts = line.split()
            if len(parts) >= 7:
                try:
                    line_wid = int(parts[0], 16)
                    geo_by_wid[line_wid] = (
                        int(parts[1]),  # desktop
                        int(parts[2]),  # x
                        int(parts[3]),  # y
                        int(parts[4]),  # width
                        int(parts[5]),  # height
                    )
                except ValueError:
                    continue

        for wid_line in wid_str.splitlines():
            wid = wid_line.strip()
            if not wid:
                continue
            wid_int = int(wid)

            # Skip own windows
            if not include_self:
                # Heuristic: check if this window belongs to our process
                # (not perfect on Wayland, but good enough)
                pass

            # Get window title
            title = self._run_cmd(["xdotool", "getwindowname", wid]) or ""

            # Skip empty titles (internal/selection-owner windows)
            if not title.strip():
                continue

            # Skip internal Qt/system windows
            skip_patterns = [
                "Qt Selection Owner",
                "xsettingsd",
                "Chromium clipboard",
                "gmenudbusmenuproxy",
                "xembedsniproxy",
            ]
            if any(pat in title for pat in skip_patterns):
                continue

            # Get window class/description
            desc = self._run_cmd(["xdotool", "getwindowdesc", wid]) or ""
            class_name = None
            if desc:
                desc_parts = desc.splitlines()
                for part in desc_parts:
                    if "WM_CLASS" in part:
                        class_name = part.split("=", 1)[-1].strip().strip('"')
                        break

            # Look up PID and geometry from the pre-built wmctrl tables
            pid = pid_by_wid.get(wid_int)
            desktop, x, y, width, height = geo_by_wid.get(
                wid_int, (0, 0, 0, 0, 0)
            )

            # Derive app_name from class_name or PID
            app_name = self._derive_app_name(class_name, pid, title)

            # Check if minimized
            is_minimized = False
            # wmctrl -l doesn't show minimization directly, check via xprop
            xprop_min = self._run_cmd(
                ["xprop", "-id", wid, "_NET_WM_STATE"]
            ) or ""
            if "iconic" in xprop_min.lower() or "_NET_WM_STATE_HIDDEN" in xprop_min:
                is_minimized = True

            if exclude_minimized and is_minimized:
                continue

            windows.append(
                WindowInfo(
                    title=title.strip(),
                    pid=pid,
                    app_name=app_name,
                    window_id=wid_int,
                    class_name=class_name,
                    desktop=desktop,
                    x=x,
                    y=y,
                    width=width,
                    height=height,
                    is_minimized=is_minimized,
                )
            )

        return windows

    def _derive_app_name(
        self,
        class_name: Optional[str],
        pid: Optional[int],
        title: str,
    ) -> Optional[str]:
        """Derive application name from available metadata."""
        if class_name:
            return class_name.split(",")[0].strip().strip('"')
        if pid and pid > 2:  # Skip kernel PIDs (0, 1, 2)
            try:
                comm = open(f"/proc/{pid}/comm").read().strip()
                return comm if comm else None
            except (OSError, IOError):
                pass
        return None

    def focus_window(self, query: str) -> bool:
        """Focus a window by title, app name, PID, or window ID.

        Falls back to process-based activation for native Wayland apps
        that don't register windows with XWayland.
        """
        # Try exact window ID first
        wid = self._parse_window_id(query)
        if wid is not None:
            return self._focus_by_wid(wid)

        # Try PID
        try:
            pid = int(query)
        except ValueError:
            pid = None

        # Search by title/app_name — try xdotool first, fall back to process
        windows = self.list_windows()
        for w in windows:
            if pid is not None and w.pid == pid:
                if self._focus_by_wid(w.window_id):
                    return True
            if query.lower() in (w.title or "").lower() or query.lower() in (
                w.app_name or ""
            ).lower():
                if self._focus_by_wid(w.window_id):
                    return True

        # Fallback: try process-based activation for Wayland apps
        return self._focus_by_process(query)

    def _focus_by_process(self, query: str) -> bool:
        """Try to focus an *already running* window by matching process.

        This is a fallback for apps whose window title/app_name didn't match
        in the main path. It only activates existing windows — it must never
        launch a new instance (use ``launch_app`` for that).
        """
        # Search running processes for matching name
        target_pids = self._find_pids_by_name(query)
        if target_pids:
            for pid in target_pids:
                # Try xdotool search --pid (works for XWayland apps)
                pid_wids = self._run_cmd(["xdotool", "search", "--pid", str(pid)])
                if pid_wids:
                    for line in pid_wids.splitlines():
                        wid = line.strip()
                        if wid:
                            if self._focus_by_wid(int(wid)):
                                return True

        # Try wmctrl -a (activates an existing window only; never launches)
        try:
            result = subprocess.run(
                ["wmctrl", "-a", query],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0:
                return True
        except (subprocess.TimeoutExpired, Exception) as e:
            logger.debug("wmctrl -a failed: %s", e)

        return False

    def _find_pids_by_name(self, query: str) -> List[int]:
        """Find PIDs of running processes matching the query."""
        pids: List[int] = []
        try:
            # Use grep to find matching processes, then extract PIDs
            result = subprocess.run(
                ["pgrep", "-f", query],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0:
                for line in result.stdout.splitlines():
                    pid_str = line.strip()
                    if pid_str.isdigit():
                        pids.append(int(pid_str))
        except Exception as e:
            logger.debug("pgrep lookup failed: %s", e)

        # Fallback: parse ps output
        if not pids:
            try:
                result = subprocess.run(
                    ["ps", "-eo", "pid,args"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                if result.returncode == 0:
                    for line in result.stdout.splitlines()[1:]:  # Skip header
                        parts = line.split(None, 1)
                        if len(parts) == 2:
                            pid_str, args = parts
                            if query.lower() in args.lower():
                                try:
                                    pid = int(pid_str)
                                    if pid not in pids:
                                        pids.append(pid)
                                except ValueError:
                                    pass
            except Exception as e:
                logger.debug("ps args lookup failed: %s", e)

        # Filter out our own PID
        pids = [p for p in pids if p != self._my_pid]
        return pids

    def _activate_via_desktop(self, query: str) -> bool:
        """Launch an app via its .desktop file.

        Works for Flatpak, snap, and regular desktop apps. Uses gtk-launch
        which properly launches the app. NOTE: this *launches* a new
        instance — it is only used by ``launch_app``, never by the focus
        path (focusing must not spawn duplicates).
        """
        # Search common .desktop file locations
        desktop_dirs = [
            "/usr/share/applications",
            "/usr/local/share/applications",
            os.path.expanduser("~/.local/share/applications"),
            "/var/lib/flatpak/exports/share/applications",
        ]

        query_lower = query.lower()
        matched_fname: Optional[str] = None

        for ddir in desktop_dirs:
            if not os.path.isdir(ddir):
                continue
            for fname in os.listdir(ddir):
                if not fname.endswith(".desktop"):
                    continue
                # Match app name against .desktop filename
                base = fname.replace(".desktop", "").lower()
                if query_lower in base or base in query_lower:
                    matched_fname = fname
                    break
            if matched_fname:
                break

        if not matched_fname:
            return False

        # gtk-launch takes just the filename (without .desktop extension)
        app_id = matched_fname.replace(".desktop", "")
        try:
            result = subprocess.run(
                ["gtk-launch", app_id],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0:
                return True
        except (subprocess.TimeoutExpired, Exception) as e:
            logger.debug("gtk-launch failed: %s", e)

        # Fallback: kde-open5 (KDE-specific, handles .desktop correctly)
        for ddir in desktop_dirs:
            desktop_path = os.path.join(ddir, matched_fname)
            if os.path.isfile(desktop_path):
                try:
                    result = subprocess.run(
                        ["kde-open5", desktop_path],
                        capture_output=True,
                        text=True,
                        timeout=5,
                    )
                    if result.returncode == 0:
                        return True
                except (subprocess.TimeoutExpired, Exception) as e:
                    logger.debug("kde-open5 failed: %s", e)
                break

        return False

    def launch_app(self, name: str) -> bool:
        """Launch an application by name (does not focus existing windows).

        Resolution order:
          1. .desktop file via gtk-launch / kde-open5 (handles Flatpak/snap
             and proper desktop integration).
          2. Direct command execution as a fallback (e.g. ``firefox``).
        """
        if self._activate_via_desktop(name):
            return True

        # Fallback: run the name directly as a command, detached.
        try:
            subprocess.Popen(
                name.split(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True
        except Exception as e:
            logger.debug("Direct launch of %r failed: %s", name, e)
            return False

    def _parse_window_id(self, query: str) -> Optional[int]:
        """Parse a window ID from hex or decimal string."""
        if query.lower().startswith("0x"):
            try:
                return int(query, 16)
            except ValueError:
                return None
        try:
            return int(query)
        except ValueError:
            return None

    def _focus_by_wid(self, wid: Optional[int]) -> bool:
        """Activate a window by its ID.

        Avoids ``xdotool windowactivate --sync`` because on Wayland the
        ``_NET_ACTIVE_WINDOW`` confirmation event never arrives for the
        window, causing the command to block until the subprocess timeout
        (~10s). We prefer ``wmctrl -i -a`` (works on most compositors and
        returns immediately) and fall back to a non-blocking xdotool call.
        """
        if wid is None:
            return False

        # wmctrl expects a hex window ID (e.g. 0x01200007)
        if self._run_cmd(["wmctrl", "-i", "-a", hex(wid)]) is not None:
            return True

        # Fallback: non-sync activate (returns immediately, never hangs)
        if self._run_cmd(["xdotool", "windowactivate", str(wid)]) is not None:
            return True

        return False

    def get_focused(self) -> Optional[WindowInfo]:
        """Get the currently focused window."""
        wid_str = self._run_cmd(["xdotool", "getactivewindow"])
        if not wid_str:
            return None
        try:
            wid = int(wid_str)
        except ValueError:
            return None

        title = self._run_cmd(["xdotool", "getwindowname", str(wid)]) or ""
        if not title:
            return None

        desc = self._run_cmd(["xdotool", "getwindowdesc", str(wid)]) or ""
        class_name = None
        if desc:
            for line in desc.splitlines():
                if "WM_CLASS" in line:
                    class_name = line.split("=", 1)[-1].strip().strip('"')
                    break

        app_name = self._derive_app_name(class_name, None, title)

        return WindowInfo(
            title=title.strip(),
            window_id=wid,
            class_name=class_name,
            app_name=app_name,
            is_focused=True,
        )


class _KWinWindowManager(_LinuxCLIWindowManager):
    """KDE Plasma (KWin) window manager using KWin scripting over D-Bus.

    On Wayland, X11 tools (xdotool/wmctrl) are blind to native Wayland
    windows and cannot focus them (Wayland forbids cross-client focus
    stealing). KWin's own scripting API, however, can both *enumerate* and
    *activate* every window — native Wayland and XWayland alike.

    Mechanism: we inject a small JS script into KWin via the
    ``org.kde.KWin /Scripting`` D-Bus interface. KWin scripts have no
    filesystem or return-value channel, so the script reports results with
    ``console.error`` (the only log level KWin surfaces to the journal),
    tagged with a unique nonce. We then read those lines back via
    ``journalctl --user``.

    Inherits ``launch_app`` and all CLI behaviour from the base class so it
    can transparently fall back when KWin is unavailable.
    """

    _TAG = "MELVINKWIN"

    def __init__(self) -> None:
        super().__init__()
        self._qdbus = self._find_qdbus()
        self._have_journal = _command_exists("journalctl")

    @staticmethod
    def _find_qdbus() -> Optional[str]:
        for name in ("qdbus", "qdbus6", "qdbus-qt6", "qdbus-qt5"):
            if _command_exists(name):
                return name
        return None

    def available(self) -> bool:
        """Whether the KWin scripting bridge can be used."""
        if self._qdbus is None or not self._have_journal:
            return False
        # Confirm the KWin scripting service is actually reachable
        out = self._run_cmd(
            [self._qdbus, "org.kde.KWin", "/Scripting"]
        )
        return out is not None and "loadScript" in out

    def _run_kwin_script(
        self, js: str, nonce: str, timeout: float = 2.5
    ) -> Tuple[List[str], bool]:
        """Inject a KWin script and collect its tagged journal output.

        Returns (payload_lines, completed) where payload_lines are the
        strings following the ``<TAG> <nonce> `` prefix, and completed is
        True if the script's END marker was observed.
        """
        if self._qdbus is None:
            return [], False

        marker = f"{self._TAG} {nonce}"
        plugin = f"melvin_{nonce}"
        path = None
        try:
            fd, path = tempfile.mkstemp(suffix=".js", prefix="melvin_kwin_")
            with os.fdopen(fd, "w") as f:
                f.write(js)

            # Backdate the journal window slightly to avoid clock-skew misses;
            # the nonce filter guarantees we only read this call's output.
            since = time.strftime(
                "%Y-%m-%d %H:%M:%S", time.localtime(time.time() - 2)
            )

            base = [self._qdbus, "org.kde.KWin", "/Scripting"]
            loaded = self._run_cmd(
                base + ["org.kde.kwin.Scripting.loadScript", path, plugin]
            )
            if loaded is None:
                return [], False
            self._run_cmd(base + ["org.kde.kwin.Scripting.start"])

            deadline = time.time() + timeout
            payloads: List[str] = []
            completed = False
            while time.time() < deadline:
                time.sleep(0.15)
                out = self._run_cmd(
                    [
                        "journalctl",
                        "--user",
                        "-b",
                        "--since",
                        since,
                        "-o",
                        "cat",
                    ]
                )
                if out is None:
                    continue
                payloads = []
                completed = False
                for line in out.splitlines():
                    idx = line.find(marker)
                    if idx == -1:
                        continue
                    rest = line[idx + len(marker):].strip()
                    if rest == "END":
                        completed = True
                    elif rest:
                        payloads.append(rest)
                if completed:
                    break

            return payloads, completed
        except Exception as e:
            logger.debug("KWin script run failed: %s", e)
            return [], False
        finally:
            self._run_cmd(
                [
                    self._qdbus,
                    "org.kde.KWin",
                    "/Scripting",
                    "org.kde.kwin.Scripting.unloadScript",
                    plugin,
                ]
            )
            if path:
                try:
                    os.remove(path)
                except OSError:
                    pass

    @staticmethod
    def _window_dump_js(tag: str, nonce: str) -> str:
        """JS that dumps a JSON line per normal window, then END."""
        return f"""
var TAG = {json.dumps(tag + " " + nonce)};
try {{
  var wins = workspace.windowList();
  for (var i = 0; i < wins.length; i++) {{
    var w = wins[i];
    if (!w.normalWindow) continue;
    var g = w.frameGeometry || {{}};
    console.error(TAG + " WIN " + JSON.stringify({{
      caption: w.caption || "",
      pid: w.pid,
      resourceClass: "" + (w.resourceClass || ""),
      resourceName: "" + (w.resourceName || ""),
      internalId: "" + w.internalId,
      active: !!w.active,
      minimized: !!w.minimized,
      skipTaskbar: !!w.skipTaskbar,
      x: g.x | 0, y: g.y | 0, width: g.width | 0, height: g.height | 0
    }}));
  }}
}} catch (e) {{ console.error(TAG + " ERR " + e); }}
console.error(TAG + " END");
"""

    @staticmethod
    def _win_info_from_payload(data: dict) -> WindowInfo:
        cls = data.get("resourceClass") or None
        return WindowInfo(
            title=data.get("caption") or "",
            pid=data.get("pid"),
            app_name=cls,
            window_id=None,
            class_name=cls,
            x=int(data.get("x", 0) or 0),
            y=int(data.get("y", 0) or 0),
            width=int(data.get("width", 0) or 0),
            height=int(data.get("height", 0) or 0),
            is_minimized=bool(data.get("minimized", False)),
            is_focused=bool(data.get("active", False)),
            extra={"internal_id": str(data.get("internalId", ""))},
        )

    def list_windows(
        self,
        only_visible: bool = True,
        exclude_minimized: bool = True,
        include_self: bool = False,
    ) -> List[WindowInfo]:
        """List windows via KWin (covers native Wayland + XWayland)."""
        nonce = uuid.uuid4().hex[:12]
        lines, ok = self._run_kwin_script(
            self._window_dump_js(self._TAG, nonce), nonce
        )
        if not ok and not lines:
            # KWin bridge failed entirely — fall back to X11 tools.
            logger.debug("KWin list failed, falling back to CLI backend")
            return super().list_windows(
                only_visible=only_visible,
                exclude_minimized=exclude_minimized,
                include_self=include_self,
            )

        windows: List[WindowInfo] = []
        for payload in lines:
            if not payload.startswith("WIN "):
                continue
            try:
                data = json.loads(payload[4:])
            except (ValueError, json.JSONDecodeError):
                continue
            # Drop 1x1 utility/bridge windows (e.g. xwaylandvideobridge)
            if int(data.get("width", 0) or 0) <= 1 and int(
                data.get("height", 0) or 0
            ) <= 1:
                continue
            if exclude_minimized and data.get("minimized"):
                continue
            windows.append(self._win_info_from_payload(data))
        return windows

    def focus_window(self, query: str) -> bool:
        """Focus a window via KWin (works for native Wayland windows)."""
        nonce = uuid.uuid4().hex[:12]
        tag = f"{self._TAG} {nonce}"
        q_js = json.dumps(query.lower())
        js = f"""
var TAG = {json.dumps(tag)};
var q = {q_js};
try {{
  var wins = workspace.windowList();
  var hit = null;
  for (var i = 0; i < wins.length; i++) {{
    var w = wins[i];
    if (!w.normalWindow) continue;
    var hay = ((w.caption || "") + " " + (w.resourceClass || "") + " " +
               (w.resourceName || "") + " " + (w.pid || "")).toLowerCase();
    if (hay.indexOf(q) !== -1) {{ hit = w; break; }}
  }}
  if (hit) {{
    if (hit.minimized) hit.minimized = false;
    workspace.activeWindow = hit;
    console.error(TAG + " RESULT ok");
  }} else {{
    console.error(TAG + " RESULT notfound");
  }}
}} catch (e) {{ console.error(TAG + " ERR " + e); }}
console.error(TAG + " END");
"""
        lines, ok = self._run_kwin_script(js, nonce)
        if not ok and not lines:
            logger.debug("KWin focus failed, falling back to CLI backend")
            return super().focus_window(query)
        return any(line == "RESULT ok" for line in lines)

    def get_focused(self) -> Optional[WindowInfo]:
        """Get the active window via KWin."""
        nonce = uuid.uuid4().hex[:12]
        tag = f"{self._TAG} {nonce}"
        js = f"""
var TAG = {json.dumps(tag)};
try {{
  var w = workspace.activeWindow;
  if (w) {{
    var g = w.frameGeometry || {{}};
    console.error(TAG + " ACTIVE " + JSON.stringify({{
      caption: w.caption || "",
      pid: w.pid,
      resourceClass: "" + (w.resourceClass || ""),
      resourceName: "" + (w.resourceName || ""),
      internalId: "" + w.internalId,
      active: true,
      minimized: !!w.minimized,
      x: g.x | 0, y: g.y | 0, width: g.width | 0, height: g.height | 0
    }}));
  }} else {{
    console.error(TAG + " ACTIVE null");
  }}
}} catch (e) {{ console.error(TAG + " ERR " + e); }}
console.error(TAG + " END");
"""
        lines, ok = self._run_kwin_script(js, nonce)
        if not ok and not lines:
            return super().get_focused()
        for line in lines:
            if line.startswith("ACTIVE "):
                payload = line[7:]
                if payload == "null":
                    return None
                try:
                    return self._win_info_from_payload(json.loads(payload))
                except (ValueError, json.JSONDecodeError):
                    return None
        return None


# ---- Windows backend ----


class _WindowsWindowManager(WindowManager):
    """Windows window manager using ctypes + Win32 API."""

    def __init__(self) -> None:
        try:
            import ctypes  # type: ignore[import-untyped]

            self._user32 = ctypes.windll.user32  # type: ignore[union-attr]
            self._kernel32 = ctypes.windll.kernel32  # type: ignore[union-attr]
        except Exception:
            raise RuntimeError("Windows: ctypes.windll unavailable")

        self._my_pid = self._kernel32.GetCurrentProcessId()
        self._windows_cache: List[WindowInfo] = []

    def list_windows(
        self,
        only_visible: bool = True,
        exclude_minimized: bool = True,
        include_self: bool = False,
    ) -> List[WindowInfo]:
        """Enumerate windows via Win32 EnumWindows."""
        import ctypes  # type: ignore[import-untyped]
        from ctypes import wintypes  # type: ignore[import-untyped]

        results: List[WindowInfo] = []

        def enum_proc(hwnd: int, lParam: int) -> bool:
            """Callback for EnumWindows."""
            # Get PID
            pid = wintypes.DWORD()
            self._user32.GetWindowThreadProcessId(
                hwnd, ctypes.byref(pid)
            )
            pid_val = pid.value

            if not include_self and pid_val == self._my_pid:
                return True

            # Check visibility
            is_visible = bool(self._user32.IsWindowVisible(hwnd))
            if only_visible and not is_visible:
                return True

            # Check minimized
            is_minimized = bool(
                self._user32.IsIconic(hwnd)
            )
            if exclude_minimized and is_minimized:
                return True

            # Get title
            buf = ctypes.create_unicode_buffer(512)
            self._user32.GetWindowTextW(hwnd, buf, 512)
            title = buf.value or ""
            if not title:
                return True

            # Get class name
            class_buf = ctypes.create_unicode_buffer(256)
            self._user32.GetClassNameW(hwnd, class_buf, 256)
            class_name = class_buf.value or None

            # Get geometry
            rect = wintypes.RECT()
            if self._user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                x = rect.left
                y = rect.top
                width = rect.right - rect.left
                height = rect.bottom - rect.top
            else:
                x = y = width = height = 0

            # Derive app name from class or PID
            app_name = self._get_app_name(pid_val)

            results.append(
                WindowInfo(
                    title=title,
                    pid=pid_val,
                    app_name=app_name,
                    window_id=hwnd,
                    class_name=class_name,
                    x=x,
                    y=y,
                    width=width,
                    height=height,
                    is_visible=is_visible,
                    is_minimized=is_minimized,
                )
            )
            return True

        callback_type = ctypes.WINFUNCTYPE(
            ctypes.c_bool, wintypes.HWND, ctypes.c_int
        )
        enum_callback = callback_type(enum_proc)
        self._user32.EnumWindows(enum_callback, 0)

        self._windows_cache = results
        return results

    def _get_app_name(self, pid: int) -> Optional[str]:
        """Get application name from PID."""
        try:
            import ctypes  # type: ignore[import-untyped]
            from ctypes import wintypes  # type: ignore[import-untyped]

            handle = self._kernel32.OpenProcess(
                0x0410,  # PROCESS_QUERY_LIMITED_INFORMATION
                False,
                pid,
            )
            if handle:
                buf = ctypes.create_unicode_buffer(512)
                size = wintypes.DWORD(512)
                psapi = ctypes.WinDLL("psapi")
                if psapi.GetModuleFileNameExW(
                    handle, None, buf, ctypes.byref(size)
                ):
                    exe_path = buf.value
                    self._kernel32.CloseHandle(handle)
                    return os.path.basename(exe_path)
                self._kernel32.CloseHandle(handle)
        except Exception:
            pass
        return None

    def focus_window(self, query: str) -> bool:
        """Focus a window by title, app name, PID, or window ID."""
        windows = self.list_windows()

        # Try exact window ID (HWND)
        try:
            wid = int(query, 16) if query.lower().startswith("0x") else int(query)
            for w in windows:
                if w.window_id == wid:
                    return self._activate_window(w.window_id)
        except ValueError:
            pass

        # Try PID
        try:
            pid = int(query)
            for w in windows:
                if w.pid == pid:
                    return self._activate_window(w.window_id)
        except ValueError:
            pass

        # Try title/app_name partial match
        for w in windows:
            if (
                query.lower() in (w.title or "").lower()
                or query.lower() in (w.app_name or "").lower()
            ):
                return self._activate_window(w.window_id)

        return False

    def _activate_window(self, hwnd: Optional[int]) -> bool:
        """Activate a window by HWND."""
        if hwnd is None:
            return False
        try:
            # If minimized, restore first
            if self._user32.IsIconic(hwnd):
                self._user32.ShowWindow(hwnd, 9)  # RESTORE

            # Set foreground
            return bool(self._user32.SetForegroundWindow(hwnd))
        except Exception as e:
            logger.debug("Failed to activate window %d: %s", hwnd, e)
            return False

    def get_focused(self) -> Optional[WindowInfo]:
        """Get the currently focused window."""
        hwnd = self._user32.GetForegroundWindow()
        if not hwnd:
            return None

        # Get PID
        import ctypes  # type: ignore[import-untyped]
        from ctypes import wintypes  # type: ignore[import-untyped]

        pid = wintypes.DWORD()
        self._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))

        # Get title
        buf = ctypes.create_unicode_buffer(512)
        self._user32.GetWindowTextW(hwnd, buf, 512)
        title = buf.value or ""

        # Get class
        class_buf = ctypes.create_unicode_buffer(256)
        self._user32.GetClassNameW(hwnd, class_buf, 256)
        class_name = class_buf.value or None

        return WindowInfo(
            title=title,
            pid=pid.value,
            app_name=self._get_app_name(pid.value),
            window_id=hwnd,
            class_name=class_name,
            is_focused=True,
        )

    def launch_app(self, name: str) -> bool:
        """Launch an application by name on Windows."""
        try:
            os.startfile(name)  # type: ignore[attr-defined]
            return True
        except Exception:
            pass
        try:
            subprocess.Popen(
                ["cmd", "/c", "start", "", name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        except Exception as e:
            logger.debug("Windows launch of %r failed: %s", name, e)
            return False


# ---- macOS backend ----


class _MacOSWindowManager(WindowManager):
    """macOS window manager using AppleScript via subprocess.

    Note: macOS restricts direct window enumeration for security.
    This backend can list running apps and activate them, but
    detailed window metadata is limited without Accessibility permissions.
    """

    def __init__(self) -> None:
        self._my_pid = os.getpid()

    def _run_applescript(self, script: str) -> Optional[str]:
        """Run an AppleScript and return stdout."""
        try:
            result = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode != 0:
                logger.debug("AppleScript failed: %s", result.stderr.strip())
                return None
            return result.stdout.strip()
        except Exception as e:
            logger.debug("AppleScript error: %s", e)
            return None

    def list_windows(
        self,
        only_visible: bool = True,
        exclude_minimized: bool = True,
        include_self: bool = False,
    ) -> List[WindowInfo]:
        """List windows via AppleScript."""
        windows: List[WindowInfo] = []

        # Get list of apps and their windows
        script = """
        tell application "System Events"
            set appList to name of every application process whose visible is true
            return appList
        end tell
        """
        output = self._run_applescript(script)
        if not output:
            return windows

        for line in output.splitlines():
            app_name = line.strip().strip('"')
            if not app_name:
                continue
            if not include_self and app_name.lower() in ["melvin", "melvin ai"]:
                continue

            # Get PID for this app
            pid = self._get_app_pid(app_name)

            # Get window count and names
            windows_out = self._run_applescript(
                f'tell application "{app_name}" to get name of every window'
            )
            if windows_out:
                for wline in windows_out.splitlines():
                    wtitle = wline.strip().strip('"')
                    if wtitle:
                        windows.append(
                            WindowInfo(
                                title=wtitle,
                                pid=pid,
                                app_name=app_name,
                            )
                        )
            else:
                # App exists but no window list from AppleScript
                # (some apps don't support this — add as a single entry)
                windows.append(
                    WindowInfo(
                        title=app_name,
                        pid=pid,
                        app_name=app_name,
                    )
                )

        return windows

    def _get_app_pid(self, app_name: str) -> Optional[int]:
        """Get PID of a running app by name."""
        output = self._run_applescript(
            f'tell application "System Events" to get unix id '
            f'of first process whose name is "{app_name}"'
        )
        if output:
            try:
                return int(output)
            except ValueError:
                pass
        return None

    def focus_window(self, query: str) -> bool:
        """Focus an app/window by name."""
        windows = self.list_windows()

        for w in windows:
            if (
                query.lower() in (w.title or "").lower()
                or query.lower() in (w.app_name or "").lower()
            ):
                app = w.app_name or w.title
                if app:
                    script = f'tell application "{app}" to activate'
                    return self._run_applescript(script) is not None

        # Try direct activation by query string
        script = f'tell application "{query}" to activate'
        return self._run_applescript(script) is not None

    def get_focused(self) -> Optional[WindowInfo]:
        """Get the currently frontmost application."""
        output = self._run_applescript(
            'tell application "System Events" to get name of '
            "first process whose frontmost is true"
        )
        if not output:
            return None

        app_name = output.strip().strip('"')
        pid = self._get_app_pid(app_name)

        return WindowInfo(
            title=app_name,
            pid=pid,
            app_name=app_name,
            is_focused=True,
        )

    def launch_app(self, name: str) -> bool:
        """Launch an application by name on macOS via ``open``."""
        try:
            result = subprocess.run(
                ["open", "-a", name],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                return True
        except (subprocess.TimeoutExpired, Exception) as e:
            logger.debug("open -a %r failed: %s", name, e)
        # Fallback: AppleScript launch (also activates)
        return (
            self._run_applescript(f'tell application "{name}" to launch')
            is not None
        )


# ---- Factory ----


def _detect_linux_display() -> str:
    """Detect whether running on X11 or Wayland on Linux."""
    session_type = os.environ.get("XDG_SESSION_TYPE", "").lower()
    if session_type == "wayland":
        return "wayland"
    if session_type == "x11":
        return "x11"

    # Fallback: check WAYLAND_DISPLAY vs DISPLAY
    if os.environ.get("WAYLAND_DISPLAY"):
        return "wayland"
    if os.environ.get("DISPLAY"):
        return "x11"

    return "x11"


def _is_kde() -> bool:
    """Heuristic: are we running under a KDE Plasma / KWin session?"""
    for var in ("XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP", "DESKTOP_SESSION"):
        if "kde" in os.environ.get(var, "").lower():
            return True
        if "plasma" in os.environ.get(var, "").lower():
            return True
    return bool(os.environ.get("KDE_FULL_SESSION"))


def get_window_manager() -> WindowManager:
    """Factory: return the appropriate WindowManager for the current platform.

    On Linux, uses xdotool + wmctrl CLI tools. Under KDE Plasma (X11 or
    Wayland) we prefer a KWin-scripting backend, which — unlike X11 tools —
    can enumerate and focus native Wayland windows. The KWin backend falls
    back to the CLI backend automatically if the KWin D-Bus bridge is not
    reachable.

    Returns:
        A WindowManager instance for the current OS.
    """
    system = platform.system()

    if system == "Windows":
        return _WindowsWindowManager()

    if system == "Darwin":
        return _MacOSWindowManager()

    if system == "Linux":
        display = _detect_linux_display()

        # Prefer KWin scripting on KDE — it is the only reliable way to see
        # and focus native Wayland windows. Verify the bridge is live before
        # committing to it; otherwise fall through to the CLI backend.
        if _is_kde():
            try:
                kwin = _KWinWindowManager()
                if kwin.available():
                    logger.info("Using KWin scripting backend (KDE Plasma).")
                    return kwin
            except Exception as e:
                logger.debug("KWin backend unavailable: %s", e)

        if display == "wayland":
            logger.info(
                "Wayland detected: window management will be limited "
                "for native Wayland apps (XWayland apps work fully)."
            )
        return _LinuxCLIWindowManager()

    raise NotImplementedError(
        f"Platform '{system}' is not supported by the window manager."
    )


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


# ---- FastLLM tool wrappers ----


@tool(
    description="List all currently visible GUI windows on the user's screen. Returns window titles, PIDs, app names, and geometry. Use to discover what programs are open and find a specific window to focus.",
    pydantic_model=WindowManagerListRequest,
)
def list_windows(req: WindowManagerListRequest):
    """List all visible GUI windows."""
    try:
        wm = get_window_manager()
        windows = wm.list_windows(
            only_visible=req.only_visible,
            exclude_minimized=req.exclude_minimized,
        )
        result = []
        for w in windows:
            result.append({
                "title": w.title,
                "pid": w.pid,
                "app_name": w.app_name,
                "window_id": w.window_id,
                "class_name": w.class_name,
                "desktop": w.desktop,
                "x": w.x,
                "y": w.y,
                "width": w.width,
                "height": w.height,
                "is_minimized": w.is_minimized,
            })
        return {"status": "success", "windows": result, "count": len(result)}
    except Exception as e:
        logger.debug("list_windows failed: %s", e)
        return {"status": "error", "error": str(e)}


@tool(
    description="Focus (bring to front) an ALREADY-OPEN window. Query can be a window title (partial match, case-insensitive), app name, PID as string, or window ID (e.g., '0x123ABC' or '12345678'). Returns 'not_found' if no matching window is open — it will NOT launch the app. Use launch_app to start a program that isn't running.",
    pydantic_model=WindowManagerFocusRequest,
)
def focus_window(req: WindowManagerFocusRequest):
    """Focus a window by title, app name, PID, or window ID."""
    try:
        wm = get_window_manager()
        success = wm.focus_window(req.query)
        return {"status": "success" if success else "not_found", "query": req.query}
    except Exception as e:
        logger.debug("focus_window failed: %s", e)
        return {"status": "error", "error": str(e)}


@tool(
    description="Launch (start) an application by name or command. This always starts a NEW instance, so first use list_windows + focus_window to check if it is already open and avoid duplicates. Examples: 'firefox', 'code', 'org.gnome.Calculator'.",
    pydantic_model=WindowManagerLaunchRequest,
)
def launch_app(req: WindowManagerLaunchRequest):
    """Launch an application by name."""
    try:
        wm = get_window_manager()
        success = wm.launch_app(req.name)
        return {"status": "success" if success else "failed", "name": req.name}
    except Exception as e:
        logger.debug("launch_app failed: %s", e)
        return {"status": "error", "error": str(e)}


@tool(
    description="Get information about the currently focused (active) window, including its title, app name, and PID.",
    pydantic_model=NoArgsRequest,
)
def get_focused_window(req: NoArgsRequest):
    """Get the currently focused window."""
    try:
        wm = get_window_manager()
        focused = wm.get_focused()
        if focused:
            return {
                "status": "success",
                "title": focused.title,
                "pid": focused.pid,
                "app_name": focused.app_name,
                "window_id": focused.window_id,
                "class_name": focused.class_name,
            }
        return {"status": "no_focus", "message": "No focused window detected"}
    except Exception as e:
        logger.debug("get_focused_window failed: %s", e)
        return {"status": "error", "error": str(e)}
