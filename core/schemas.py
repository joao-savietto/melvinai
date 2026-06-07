import time
from enum import Enum
from typing import List, Optional

import pyautogui
from pydantic import BaseModel, Field, field_validator


class ActionType(str, Enum):
    """Enumeration of possible action types for bounding box interactions."""

    LEFT_CLICK = "left-click"
    RIGHT_CLICK = "right-click"
    KEY_COMBINATION = "key-combination"
    TEXT_INPUT = "text-input"
    WAIT = "wait"
    MOUSE_SCROLLING = "mouse_scrolling"


class BoundingBox(BaseModel):
    """Represents a single bounding box with coordinates, action type, and optional wait time."""

    # Description of what's inside the bounding box content
    description: str = Field(
        ...,
        description="Short description of what's inside the bounding box content",
    )

    # Coordinates in format [x_min, y_min, x_max, y_max]
    coordinates: Optional[List[float]] = Field(
        default=None,
        description="Bounding box coordinates in format [x_min, y_min, x_max, y_max] (normalized 0-1000). Optional for wait and mouse_scrolling actions.",
    )

    # What needs to be done - action type
    action: ActionType = Field(
        ...,
        description="What needs to be done. The possible values are: 'left-click', 'right-click', 'key-combination', 'text-input', 'wait', 'mouse_scrolling'",
    )

    # Number of scrolling clicks
    scrolling_clicks: Optional[int] = Field(
        None,
        description="Number of scrolling clicks (positive for up, negative for down). Only used for 'mouse_scrolling' action.",
    )

    # Keyboard keys for key combinations
    keys: Optional[List[str]] = Field(
        None,
        description="The keyboard key, or key combination that needs to be pressed, represented as a list of strings compatible with PyAutoGUI 'press' function.",
    )

    # Text to be written
    write_text: Optional[str] = Field(
        None,
        description="The text that needs to be written, simulating user input.",
    )

    # Wait time in seconds before taking the next action (after this one)
    wait: Optional[float] = Field(
        None,
        ge=0.0,
        description="Number of seconds to wait after executing this action before proceeding with subsequent actions",
    )

    @field_validator("coordinates", mode="after")
    @classmethod
    def check_coordinates_order(cls, v, info):
        if v is None or (isinstance(v, list) and len(v) == 0):
            return None

        required_actions = [
            ActionType.LEFT_CLICK,
            ActionType.RIGHT_CLICK,
            ActionType.TEXT_INPUT,
            ActionType.MOUSE_SCROLLING,
        ]

        action_name = (
            info.data.get("action", ActionType.LEFT_CLICK)
            if isinstance(info.data, dict)
            else ActionType.LEFT_CLICK
        )

        if len(v) != 4:
            if action_name not in required_actions:
                return None  # optional for wait/key-combination
            raise ValueError(f"Coordinates must have exactly 4 values, got {len(v)}")

        x_min, y_min, x_max, y_max = v
        if x_min > x_max or y_min > y_max:
            raise ValueError(
                f"Invalid coordinates: x_min ({x_min}) must be <= x_max ({x_max}) "
                f"and y_min ({y_min}) must be <= y_max ({y_max})"
            )
        return v

    def get_center(self) -> tuple[float, float]:
        """Calculate and return the normalized center coordinates (x, y) of the bounding box."""
        x_min, y_min, x_max, y_max = self.coordinates
        x_center = (x_min + x_max) / 2.0
        y_center = (y_min + y_max) / 2.0
        return (x_center, y_center)

    def execute(self):
        """
        Execute the action defined in this BoundingBox instance.

        Handles all four action types: left-click, right-click, key-combination,
        and text-input using pyautogui for actual interaction with the system.
        Coordinates are scaled from 0-1000 range to actual screen resolution.
        """
        x_pixel = None
        y_pixel = None

        # Handle position-based actions (left/right click and text input needs focus)
        if self.action in [
            ActionType.LEFT_CLICK,
            ActionType.RIGHT_CLICK,
            ActionType.TEXT_INPUT,
        ]:
            x_norm, y_norm = self.get_center()
            # Scale normalized coordinates (0-1000) to actual screen size
            width, height = pyautogui.size()
            x_pixel = (x_norm / 1000.0) * width
            y_pixel = (y_norm / 1000.0) * height

        match self.action:
            case ActionType.LEFT_CLICK:
                pyautogui.click(x=x_pixel, y=y_pixel)
                time.sleep(1)  # Short wait for focus

                if self.write_text:
                    pyautogui.write(message=self.write_text)

            case ActionType.RIGHT_CLICK:
                time.sleep(1)  # Short wait for focus
                pyautogui.rightClick(x=x_pixel, y=y_pixel)

            case ActionType.KEY_COMBINATION:
                if not self.keys or len(self.keys) == 0:
                    raise ValueError(
                        "keys field is required for key-combination actions"
                    )

                # Press each key in sequence using hotkey (supports multiple keys like "ctrl+c", "alt+tab")
                pyautogui.hotkey(*self.keys)

            case ActionType.TEXT_INPUT:
                if not self.write_text or len(self.write_text) == 0:
                    raise ValueError(
                        "write_text field is required for text-input actions"
                    )

                # First click the target to ensure it has focus
                pyautogui.click(x=x_pixel, y=y_pixel)
                time.sleep(1)  # Short wait for focus

                if self.write_text:
                    pyautogui.write(message=self.write_text)

            case ActionType.WAIT:
                pass

            case ActionType.MOUSE_SCROLLING:
                if self.scrolling_clicks is None:
                    raise ValueError(
                        "scrolling_clicks field is required for mouse_scrolling actions"
                    )
                pyautogui.scroll(self.scrolling_clicks)

            case _:
                raise ValueError(f"Unsupported action type: {self.action}")

        # Wait after executing this action (if wait time specified)
        if self.wait is not None and self.wait > 0.0:
            time.sleep(self.wait)


class BoundingBoxList(BaseModel):
    """Container for a list of bounding boxes."""

    # List of bounding boxes
    boxes: List[BoundingBox] = Field(default=[], description="List of bounding boxes")
    description: Optional[str]


class TaskList(BaseModel):
    """
    Represents a collection of tasks that need to be completed in sequence.

    This model contains a list of individual tasks, each with its own step
    and description. The order of tasks is important as they represent a
    sequential workflow.
    """

    tasks: List[str] = Field(
        ...,
        description="A list of task steps to complete the overall objective",
    )


class ComputerUseRequest(BaseModel):
    goal: str = Field(..., description="The main goal of the Computer Use Task")


class WindowManagerListRequest(BaseModel):
    only_visible: bool = Field(
        True,
        description="Only return windows that are currently visible",
    )
    exclude_minimized: bool = Field(
        True,
        description="Skip minimized windows",
    )


class WindowManagerFocusRequest(BaseModel):
    query: str = Field(
        ...,
        description="Search string for window identification. Can be a window title (partial match), app name, PID, or window ID",
    )


class WindowManagerLaunchRequest(BaseModel):
    name: str = Field(
        ...,
        description="Application name or command to launch (e.g. 'firefox', 'code', 'org.gnome.Calculator'). Starts a NEW instance — focus an existing window first if the app may already be open.",
    )


class ClickRequest(BaseModel):
    coordinates: List[int] = Field(
        ...,
        min_length=4,
        max_length=4,
        description="Bounding box coordinates [x1, y1, x2, y2] in 0-1000 normalized "
        "range. The click will land at the center of this box.",
    )
    button: str = Field("left", description="Mouse button: 'left' or 'right'")


class TypeTextRequest(BaseModel):
    text: str = Field(..., description="The text to type into the field")


class ScrollRequest(BaseModel):
    clicks: int = Field(
        ..., description="Number of scroll clicks (positive=down, negative=up)"
    )


class KeyComboRequest(BaseModel):
    keys: List[str] = Field(
        ...,
        description="Key combination to press (e.g. ['ctrl', 'c'] or ['enter'])",
    )


class WaitRequest(BaseModel):
    seconds: float = Field(..., ge=0.0, description="Seconds to wait")


class NoArgsRequest(BaseModel):
    """Empty model for tools that take no arguments."""
