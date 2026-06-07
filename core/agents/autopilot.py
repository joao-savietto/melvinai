import os
import time
import uuid

import pyautogui
from fastllm import Agent, JSONChatStorage, tool
from fastllm.store.memory_store import InMemoryChatStorage

import settings
from core.prompts import get_ui_interaction_prompt
from core.schemas import (
    ClickRequest,
    ComputerUseRequest,
    KeyComboRequest,
    ScrollRequest,
    TypeTextRequest,
    WaitRequest,
)
from core.screenshot import capture_screen_as_bytes
from core.window_manager import (
    focus_window,
    get_focused_window,
    launch_app,
    list_windows,
)


@tool(
    description="Click the mouse on a UI element identified by a bounding box. Coordinates are [x1, y1, x2, y2] in 0-1000 normalized range. The click lands at the box center. To also type text, use the type_text tool instead.",
    pydantic_model=ClickRequest,
)
def click_at(req: ClickRequest):
    x1, y1, x2, y2 = req.coordinates
    x_center = (x1 + x2) / 2.0
    y_center = (y1 + y2) / 2.0

    width, height = pyautogui.size()
    x_pixel = (x_center / 1000.0) * width
    y_pixel = (y_center / 1000.0) * height

    if req.button == "right":
        pyautogui.rightClick(x=x_pixel, y=y_pixel)
    else:
        pyautogui.click(x=x_pixel, y=y_pixel)

    return {"status": "ok", "coordinates": req.coordinates, "button": req.button}


@tool(
    description="Click a text field and type into it. Coordinates [x1, y1, x2, y2] identify the field bounding box in 0-1000 range. Automatically dismisses autocomplete dropdowns before typing.",
    pydantic_model=TypeTextRequest,
)
def type_text(req: TypeTextRequest):
    time.sleep(0.5)
    pyautogui.write(message=req.text)
    print("WROTE", req.text)
    time.sleep(0.5)
    return {"status": "ok"}


@tool(
    description="Scroll the mouse wheel. Positive clicks scroll down, negative scroll up. Values like 10/-10 are small scrolls, 20/-20 for bigger scrolls.",
    pydantic_model=ScrollRequest,
)
def scroll(req: ScrollRequest):
    pyautogui.scroll(req.clicks)
    return {"status": "ok", "clicks": req.clicks}


@tool(
    description="Press a key combination (e.g. ['ctrl', 'c'] for copy, ['enter'] to press Enter, ['alt', 'tab'] to switch windows).",
    pydantic_model=KeyComboRequest,
)
def press_keys(req: KeyComboRequest):
    pyautogui.hotkey(*req.keys)
    print("key combo", req.keys)
    return {"status": "ok", "keys": req.keys}


@tool(
    description="Wait (sleep) for the specified number of seconds before the next action.",
    pydantic_model=WaitRequest,
)
def wait(req: WaitRequest):
    time.sleep(req.seconds)
    return {"status": "ok", "seconds": req.seconds}


class Autopilot:
    def __init__(self, goal: str):
        self.ui_agent = Agent(
            base_url=settings.OPENAI_BASE_URL,
            model=settings.OPENAI_MODEL,
            api_key=settings.OPENAI_API_KEY,
            system_prompt=get_ui_interaction_prompt(),
            tools=[
                click_at,
                type_text,
                scroll,
                press_keys,
                wait,
                list_windows,
                focus_window,
                launch_app,
                get_focused_window,
            ],
        )
        storage = InMemoryChatStorage()
        chat_history = _load_chat_history()
        if chat_history[-1].get("role") not in ["assistant", "user"]:
            chat_history = chat_history[:-1]
        for msg in chat_history:
            storage.save(msg)
        self.ui_agent.store = storage
        self.goal = goal
        self._session_id: str | None = None

    def _fork_melvin_chat(self, chat_history: list) -> list:
        roles = set(["user", "agent"])
        forked_chat = [msg for msg in chat_history if msg.get("role") in roles]
        return forked_chat

    def run(self):
        self._session_id = str(uuid.uuid4())

        # --- Planning phase: observe the screen and create a plan ---
        screenshot = capture_screen_as_bytes()
        plan_prompt = (
            f"Observe the screenshot and create a step-by-step plan to "
            f"complete this task: '{self.goal}'.\n\n"
            "List concrete, ordered steps. Do NOT call any tools — the goal "
            "now is to describe the plan, not to execute it."
        )
        try:
            plan_response = self.ui_agent.generate(
                message=plan_prompt,
                image=screenshot,
                stream=False,
                session_id=self._session_id,
            )
        except Exception as e:
            print(f"Autopilot planning failed: {e}")
            return f"Planning error: {e}"

        plan = plan_response.get("content", "") or ""

        # --- Execution phase: one step per screenshot ---
        content = ""
        prompt = (
            "Begin executing your plan. Execute ONE concrete step right now. "
            "After this step I will provide a new screenshot so you can "
            "verify the result before continuing. Think briefly about which "
            "step to take and use the tools. Do NOT try to complete the "
            "entire task in one round.\n\n"
            f"Your plan:\n{plan}"
        )

        for iteration in range(settings.MAX_ITERATIONS):
            screenshot = capture_screen_as_bytes()

            try:
                response = self.ui_agent.generate(
                    message=prompt,
                    image=screenshot,
                    stream=False,
                    session_id=self._session_id,
                )
            except Exception as e:
                print(f"Autopilot generate failed: {e}")
                return f"Generation error at iteration {iteration}: {e}"

            content = response.get("content", "") or ""

            if "TASK COMPLETE" in content.upper():
                verify_screenshot = capture_screen_as_bytes()
                verify_prompt = (
                    "Verify: look at this screenshot carefully. Is the task "
                    f"'{self.goal}' truly complete? If you see the task is "
                    "NOT done, describe what still needs to be done and "
                    "continue using tools. If it IS truly done, just say "
                    "'TASK COMPLETE'."
                )
                try:
                    verify_response = self.ui_agent.generate(
                        message=verify_prompt,
                        image=verify_screenshot,
                        stream=False,
                        session_id=self._session_id,
                    )
                except Exception as e:
                    print(f"Verification failed: {e}")
                    return content

                verify_content = verify_response.get("content", "") or ""
                if "TASK COMPLETE" in verify_content.upper():
                    return content

                prompt = (
                    "The task is not yet complete. Continue executing your "
                    "plan. Use the tools."
                )
                continue

            prompt = (
                "Continue with the next step of your plan. Execute ONE step. "
                "If all steps are complete, end with 'TASK COMPLETE' and do "
                "not call tools."
            )

        return (
            f"Max iterations ({settings.MAX_ITERATIONS}) reached. "
            "Last response: " + content
        )


def _load_chat_history() -> list:
    chat_history_path = os.path.join(settings.MELVIN_HOME, "chat_history.json")
    try:
        chat_storage = JSONChatStorage(chat_history_path)
        return chat_storage.get_all()
    except Exception:
        return []


@tool(
    description="Controls the user's computer to perform a task with the Computer Use Agent.",
    pydantic_model=ComputerUseRequest,
)
def computer_use(req: ComputerUseRequest):
    autopilot = Autopilot(req.goal)
    try:
        result = autopilot.run()
        print("UI STATE:", result)

        return {"current_ui_state": result, "error": None}
    except Exception as e:
        print("CUA FAILED")
        print(e)
        return {"status": "Failed to use CUA", "error": str(e)}
