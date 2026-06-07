import subprocess
import tempfile
import os
import io
import time


def capture_screen_as_bytes():
    """
    Attempts multiple screenshot methods in order of preference to work across different systems.
    Includes retry logic for each method as some tools might fail on the first attempt.

    Returns:
        bytes: The screenshot image as a bytes array (PNG format)

    Raises:
        RuntimeError: If all screenshot methods fail
    """

    # Try methods in order of preference
    methods = [
        ("grim", _capture_with_grim),
        ("wl-screenshot", _capture_with_wl_screenshot),
        ("spectacle", _capture_with_spectacle),
        ("pyautogui", _capture_with_pyautogui),
        ("mss", _capture_with_mss),
    ]

    max_retries = 2
    retry_delay = 0.5

    for method_name, method_func in methods:
        for attempt in range(max_retries):
            try:
                result = method_func()
                if result:  # Check if result is not None and not empty bytes
                    return result
            except Exception:
                pass

            if attempt < max_retries - 1:
                time.sleep(retry_delay)

    raise RuntimeError("All screenshot methods failed")


def _capture_with_grim():
    """Capture using grim (Wayland)"""
    result = subprocess.run(
        ["grim", "-", "-"],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return result.stdout


def _capture_with_wl_screenshot():
    """Capture using wl-screenshot (Wayland)"""
    result = subprocess.run(
        ["wl-screenshot", "-"],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return result.stdout


def _capture_with_spectacle():
    """Capture using spectacle with specified parameters"""
    # Create temporary file
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp_file:
        temp_path = tmp_file.name

    try:
        # Run spectacle with specific options
        # -n: No animation, -b: background capture, -o: output file
        subprocess.run(
            ["spectacle", "-n", "-b", "-o", temp_path],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        # Read the screenshot file as bytes
        with open(temp_path, "rb") as f:
            data = f.read()

        return data

    finally:
        # Clean up temporary file
        if os.path.exists(temp_path):
            os.unlink(temp_path)


def _capture_with_pyautogui():
    """Capture using pyautogui"""
    import pyautogui

    screenshot = pyautogui.screenshot()

    img_bytes = io.BytesIO()
    screenshot.save(img_bytes, format="PNG")
    return img_bytes.getvalue()


def _capture_with_mss():
    """Capture using mss (X11)"""
    import mss

    with mss.mss() as sct:
        monitor = sct.monitors[1]
        screenshot = sct.grab(monitor)

        img_bytes = io.BytesIO()
        import mss.tools

        mss.tools.to_png(screenshot.rgb, screenshot.size, output=img_bytes)
        return img_bytes.getvalue()
