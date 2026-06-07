"""Tests for core/window_manager.py.

Tests the data model, factory, and real-environment window listing.
Platform-specific backends are tested against the live system.
"""

import os
import platform
import unittest
from unittest import mock

from core.window_manager import (
    WindowInfo,
    WindowManager,
    get_window_manager,
    _LinuxCLIWindowManager,
)


class TestWindowInfo(unittest.TestCase):
    """Test the WindowInfo dataclass."""

    def test_creation_minimal(self) -> None:
        w = WindowInfo(title="test")
        self.assertEqual(w.title, "test")
        self.assertIsNone(w.pid)
        self.assertIsNone(w.app_name)
        self.assertTrue(w.is_visible)
        self.assertFalse(w.is_minimized)

    def test_creation_full(self) -> None:
        w = WindowInfo(
            title="My App",
            pid=1234,
            app_name="myapp",
            window_id=5678,
            class_name="MyClass",
            desktop=1,
            x=100,
            y=200,
            width=800,
            height=600,
            is_focused=True,
        )
        self.assertEqual(w.pid, 1234)
        self.assertEqual(w.app_name, "myapp")
        self.assertTrue(w.is_focused)

    def test_bounds_property(self) -> None:
        w = WindowInfo(title="test", x=10, y=20, width=100, height=200)
        self.assertEqual(w.bounds, {"x": 10, "y": 20, "width": 100, "height": 200})

    def test_str_representation(self) -> None:
        w = WindowInfo(title="Test", pid=42, app_name="testapp", window_id=100)
        s = str(w)
        self.assertIn("Test", s)
        self.assertIn("42", s)
        self.assertIn("testapp", s)

    def test_default_values(self) -> None:
        w = WindowInfo(title="x")
        self.assertEqual(w.desktop, 0)
        self.assertEqual(w.x, 0)
        self.assertEqual(w.y, 0)
        self.assertEqual(w.width, 0)
        self.assertEqual(w.height, 0)
        self.assertEqual(w.monitor, 0)
        self.assertEqual(w.extra, {})


class TestFactory(unittest.TestCase):
    """Test the get_window_manager() factory."""

    def test_returns_window_manager_instance(self) -> None:
        wm = get_window_manager()
        self.assertIsInstance(wm, WindowManager)

    def test_unsupported_platform_raises(self) -> None:
        with mock.patch("platform.system", return_value="FreeBSD"):
            with self.assertRaises(NotImplementedError):
                get_window_manager()

    def test_linux_detection(self) -> None:
        with mock.patch("platform.system", return_value="Linux"):
            with mock.patch.dict(os.environ, {"XDG_SESSION_TYPE": "x11"}):
                wm = get_window_manager()
                self.assertIsInstance(wm, WindowManager)


class TestLinuxCLIManager(unittest.TestCase):
    """Test the Linux CLI backend with real system."""

    @unittest.skipIf(
        platform.system() != "Linux", "Linux-only test"
    )
    def test_list_windows_returns_list(self) -> None:
        mgr = _LinuxCLIWindowManager()
        windows = mgr.list_windows()
        self.assertIsInstance(windows, list)

    @unittest.skipIf(
        platform.system() != "Linux", "Linux-only test"
    )
    def test_list_windows_returns_window_info(self) -> None:
        mgr = _LinuxCLIWindowManager()
        windows = mgr.list_windows()
        if windows:
            self.assertIsInstance(windows[0], WindowInfo)
            self.assertTrue(windows[0].title)

    @unittest.skipIf(
        platform.system() != "Linux", "Linux-only test"
    )
    def test_get_focused_returns_window_info_or_none(self) -> None:
        mgr = _LinuxCLIWindowManager()
        focused = mgr.get_focused()
        if focused is not None:
            self.assertIsInstance(focused, WindowInfo)
            self.assertTrue(focused.is_focused)

    @unittest.skipIf(
        platform.system() != "Linux", "Linux-only test"
    )
    def test_find_window_partial_match(self) -> None:
        mgr = _LinuxCLIWindowManager()
        windows = mgr.list_windows()
        if windows:
            first_title = windows[0].title
            matches = mgr.find_window(first_title[:3])
            self.assertIsInstance(matches, list)

    @unittest.skipIf(
        platform.system() != "Linux", "Linux-only test"
    )
    def test_exclude_minimized(self) -> None:
        mgr = _LinuxCLIWindowManager()
        all_windows = mgr.list_windows(exclude_minimized=False)
        visible_only = mgr.list_windows(exclude_minimized=True)
        self.assertGreaterEqual(len(all_windows), len(visible_only))

    @unittest.skipIf(
        platform.system() != "Linux", "Linux-only test"
    )
    def test_find_pids_by_name(self) -> None:
        mgr = _LinuxCLIWindowManager()
        # Search for a common process name
        pids = mgr._find_pids_by_name("bash")
        self.assertIsInstance(pids, list)

    @unittest.skipIf(
        platform.system() != "Linux", "Linux-only test"
    )
    def test_focus_by_process_ferdium(self) -> None:
        """Test process-based focus for native Wayland apps."""
        mgr = _LinuxCLIWindowManager()
        # This should not raise, even if ferdium isn't running
        result = mgr._focus_by_process("ferdium")
        self.assertIsInstance(result, bool)


class TestWindowsManager(unittest.TestCase):
    """Test the Windows backend (skipped on non-Windows)."""

    @unittest.skipIf(
        platform.system() != "Windows", "Windows-only test"
    )
    def test_list_windows_returns_list(self) -> None:
        from core.window_manager import _WindowsWindowManager

        mgr = _WindowsWindowManager()
        windows = mgr.list_windows()
        self.assertIsInstance(windows, list)

    @unittest.skipIf(
        platform.system() != "Windows", "Windows-only test"
    )
    def test_get_focused_returns_window_info_or_none(self) -> None:
        from core.window_manager import _WindowsWindowManager

        mgr = _WindowsWindowManager()
        focused = mgr.get_focused()
        if focused is not None:
            self.assertIsInstance(focused, WindowInfo)


class TestMacOSManager(unittest.TestCase):
    """Test the macOS backend (skipped on non-macOS)."""

    @unittest.skipIf(
        platform.system() != "Darwin", "macOS-only test"
    )
    def test_list_windows_returns_list(self) -> None:
        from core.window_manager import _MacOSWindowManager

        mgr = _MacOSWindowManager()
        windows = mgr.list_windows()
        self.assertIsInstance(windows, list)

    @unittest.skipIf(
        platform.system() != "Darwin", "macOS-only test"
    )
    def test_get_focused_returns_window_info_or_none(self) -> None:
        from core.window_manager import _MacOSWindowManager

        mgr = _MacOSWindowManager()
        focused = mgr.get_focused()
        if focused is not None:
            self.assertIsInstance(focused, WindowInfo)


if __name__ == "__main__":
    unittest.main()
