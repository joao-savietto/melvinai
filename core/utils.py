import platform
import os
import sys
from typing import Any, Dict, List


def get_system_info() -> Dict[str, Any]:
    """
    Gather comprehensive system information based on the operating platform.

    Returns:
        dict: Dictionary containing detailed system information
    """
    info = {}

    # Basic platform identification
    info["platform"] = sys.platform
    info["system"] = platform.system()
    info["release"] = platform.release()
    info["version"] = platform.version()
    info["machine"] = platform.machine()
    info["processor"] = platform.processor()
    info["architecture"] = platform.architecture()[0]

    system_name = platform.system().lower()

    # Get uname information (available on all platforms)
    try:
        uname_info = platform.uname()
        info["uname"] = {
            "system": uname_info.system,
            "node": uname_info.node,
            "release": uname_info.release,
            "version": uname_info.version,
            "machine": uname_info.machine,
            "processor": uname_info.processor,
        }
    except Exception as e:
        info["uname_error"] = str(e)

    # Platform-specific information gathering
    if system_name == "linux":
        # Try to get OS release info using freedesktop_os_release (Python 3.10+)
        try:
            if hasattr(platform, "freedesktop_os_release"):
                os_release_data = platform.freedesktop_os_release()
                info["os_release_info"] = os_release_data
        except Exception:
            pass

        # Parse /etc/os-release manually (fallback method)
        try:
            os_release_path = "/etc/os-release"
            if os.path.exists(os_release_path):
                os_release_info = {}
                with open(os_release_path, "r") as f:
                    for line in f:
                        if "=" in line and not line.startswith("#"):
                            key, value = line.strip().split("=", 1)
                            os_release_info[key] = value.strip('"')
                info["os_details"] = os_release_info
        except Exception as e:
            info["os_release_error"] = str(e)

    elif system_name == "windows":
        # Windows specific information
        try:
            win_ver = platform.win32_ver()
            info["win32_version"] = {
                "version": win_ver[0],
                "service_pack": win_ver[1],
                "type": win_ver[2],
            }

            # Architecture from environment
            info["windows_architecture"] = os.environ.get(
                "PROCESSOR_ARCHITECTURE", "Unknown"
            )

        except Exception as e:
            info["win32_error"] = str(e)

    elif system_name == "darwin":  # macOS
        try:
            mac_ver = platform.mac_ver()
            info["macos_version_info"] = {
                "version": mac_ver[0],
                "service_pack": mac_ver[1],
                "machine": mac_ver[2],
            }

            # Try to get more detailed macOS information using sw_vers
            try:
                import subprocess

                product_name = subprocess.run(
                    ["sw_vers", "-productName"],
                    capture_output=True,
                    text=True,
                )
                if product_name.returncode == 0:
                    info["macos_product"] = product_name.stdout.strip()

                version_number = subprocess.run(
                    ["sw_vers", "-productVersion"],
                    capture_output=True,
                    text=True,
                )
                if version_number.returncode == 0:
                    info["macos_version_number"] = version_number.stdout.strip()
            except Exception:
                pass

        except Exception as e:
            info["macos_error"] = str(e)

    # Additional platform-specific details
    try:
        # Get Python information
        info["python_version"] = sys.version

        # Get system memory if available (Unix-like systems)
        if hasattr(os, "sysconf"):
            try:
                info["total_memory"] = os.sysconf("SC_PAGE_SIZE") * os.sysconf(
                    "SC_PHYS_PAGES"
                )
            except Exception:
                pass

    except Exception as e:
        info["additional_info_error"] = str(e)

    return info


def _format_bytes(size: int) -> str:
    """Format bytes into human-readable string."""
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} PB"


def get_environment_context() -> str:
    """
    Aggregate system info and default apps into a formatted string for system prompts.

    Combines low-level platform details (architecture, memory, Python version) from
    get_system_info() with OS name and default applications from SystemAppsInfo.

    Returns:
        str: Formatted multiline string suitable for injection into LLM system prompts.
    """
    sys_info = get_system_info()

    # Import here to avoid circular dependency at module level
    from core.system_apps import SystemAppsInfo

    apps = SystemAppsInfo().get_all(max_installed=0)
    os_info = apps["operating_system"]
    default_apps = apps["default_applications"]

    lines: List[str] = []

    # OS identification
    os_name = os_info.get("name", platform.system())
    os_version = os_info.get("version", sys_info.get("release", ""))
    lines.append(f"OS: {os_name} ({os_version})")

    # Hardware / platform details
    arch = sys_info.get("architecture", "")
    machine = sys_info.get("machine", "")
    hardware_parts: List[str] = []
    if arch:
        hardware_parts.append(arch)
    if machine and machine not in (arch, ""):
        hardware_parts.append(machine)
    if hardware_parts:
        lines.append(f"Architecture: {', '.join(hardware_parts)}")

    # Memory
    total_mem = sys_info.get("total_memory")
    if total_mem:
        lines.append(f"Memory: {_format_bytes(total_mem)}")

    # Python
    python_ver = sys_info.get("python_version", "")
    if python_ver:
        # Extract version number from "3.10.12 (main, ...)" style string
        py_short = python_ver.split("\n")[0].split()[0] if python_ver else ""
        if py_short:
            lines.append(f"Python: {py_short}")

    # Default applications
    if default_apps:
        lines.append("Default applications:")
        for key, value in default_apps.items():
            lines.append(f"  - {key}: {value}")

    return "\n".join(lines)
