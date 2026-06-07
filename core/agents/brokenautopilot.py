import json
import os
import uuid

from fastllm import Agent, JSONChatStorage, run_bash, tool
from fastllm.store.memory_store import InMemoryChatStorage
from fastllm.utils import extract_code_blocks

import settings
from core.prompts import (
    get_melvin_prompt,
    ui_interaction_system,
)
from core.schemas import BoundingBoxList, ComputerUseRequest
from core.screenshot import capture_screen_as_bytes
from core.window_manager import (
    focus_window,
    get_focused_window,
    launch_app,
    list_windows,
)


class Autopilot:
    def __init__(self, goal: str):
        self.ui_agent = Agent(
            base_url=settings.OPENAI_BASE_URL,
            model=settings.OPENAI_MODEL,
            api_key=settings.OPENAI_API_KEY,
            system_prompt=ui_interaction_system,
            tools=[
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
        first_instruction = f"We are now running in an agentic CUA workflow. Given the state of the user's computer in the screenshot, follow our CUA methodology to achieve our main goal: '{self.goal}'. Use the conversation with the user as context. After launching an app/software, always remember to put it on focus. Also, remember that you must output the 'boxes' JSON to control mouse and keyboard, like you were shown in previous message."
        self._session_id = str(uuid.uuid4())
        max_retries = 3

        def run_action_batch(
            prompt: str, retry_count: int = max_retries
        ) -> BoundingBoxList:
            """Execute one UI interaction batch with bounded retry on parse failure.

            Returns BoundingBoxList on success (empty or populated).
            Raises RuntimeError after exceeding retry limit if JSON still cannot be parsed.
            """
            screenshot = capture_screen_as_bytes()

            for attempt in range(retry_count):
                try:
                    response = self.ui_agent.generate(
                        image=screenshot,
                        message=prompt,
                        stream=False,
                        session_id=self._session_id,
                    )
                    bboxes = extract_code_blocks(response["content"])[0]["code"]
                    parsed = json.loads(bboxes)
                    if isinstance(parsed, list):
                        parsed = parsed[0]
                    bboxes = BoundingBoxList(**parsed)

                    for box in bboxes.boxes:
                        box.execute()

                    return bboxes

                except IndexError:
                    boxes = BoundingBoxList(boxes=[], description=response["content"])
                    return boxes
                except Exception as e:
                    # Print response content only on the last attempt to aid debugging
                    import traceback

                    print(traceback.format_exc())
                    print(response["content"])
                    if attempt == retry_count - 1:
                        raise RuntimeError(
                            f"Failed to parse JSON after {retry_count} retries.\n"
                            f"Response content:\n{response['content']}"
                        ) from e

            raise RuntimeError(f"run_action_batch exhausted all {retry_count} retries")

        # First instruction — always execute at least once
        boxes = run_action_batch(first_instruction)

        iteration = 1

        box_prompt = (
            "Analyse the new state of the screen and take the next step to achieve the goal. "
            "If the task is completed, send a message in natural language, without any JSON, "
            "explaining what you are seeing in the screenshot. Also, explain if the task was completed."
        )

        while len(boxes.boxes) > 0:
            # Safety limit — prevent infinite loops when agent never converges
            if iteration >= settings.MAX_ITERATIONS:
                print(
                    f"Hit max iterations ({settings.MAX_ITERATIONS}), stopping auto-pilot."
                )
                return boxes.description

            try:
                boxes = run_action_batch(box_prompt)
            except RuntimeError as e:
                import traceback

                print(f"Autopilot stopped due to JSON parse failure: {e}")
                traceback.print_exc()
                return "Failed to generate valid bounding boxes after retries" + (
                    f"\n{boxes.description}" if boxes.description else ""
                )

            iteration += 1

            # # Prune session context periodically — keeps API calls bounded
            # if len(boxes.boxes) == 0:
            #     times_verified += 1
            #     if settings.AUTOPILOT_VERIFICATION_STEP and times_verified >= 2:
            #         boxes = run_action_batch(box_prompt)
            #         print("Running final verification")
            # else:
            #     # Task not done yet — an empty-boxes response may have been a transitional state.
            #     # Reset counter so we keep iterating while there is work to do.
            #     times_verified = 0

        return boxes.description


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

        return {"status": result, "error": None}
    except Exception as e:
        print("CUA FAILED")
        print(e)
        return {"status": "Failed to use CUA", "error": str(e)}
