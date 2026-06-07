import json
import os
import uuid

from fastllm import Agent, JSONChatStorage, run_bash, tool
from fastllm.utils import extract_code_blocks, strip_think_tags

import settings
from core.prompts import (
    image_analysis_prompt,
    melvin_prompt,
    ui_interaction_system,
)
from core.schemas import BoundingBoxList, ComputerUseRequest
from core.screenshot import capture_screen_as_bytes
from core.utils import get_environment_context
from core.window_manager import focus_window, get_focused_window, list_windows


class Autopilot:
    def __init__(self):
        ui_sys = ui_interaction_system.replace(
            "{%SYSTEM_CONTEXT%}", get_environment_context()
        )
        self.ui_agent = Agent(
            base_url=settings.OPENAI_BASE_URL,
            model=settings.OPENAI_MODEL,
            api_key=settings.OPENAI_API_KEY,
            system_prompt=ui_sys,
            tools=[run_bash, list_windows, focus_window, get_focused_window],
        )
        self.instruction = ""
        self._session_id: str | None = None

    def _generate_instruction_from_history(self, chat_history: list) -> str:
        instruction_agent = Agent(
            base_url=settings.OPENAI_BASE_URL,
            model=settings.OPENAI_MODEL,
            api_key=settings.OPENAI_API_KEY,
            system_prompt=melvin_prompt,
        )
        roles = set(["user", "agent"])
        # FORK CONTEXT, WITHOUT TOOL CALLS
        debug_acum = 0
        for msg in chat_history:
            if msg.get("role") in roles:
                instruction_agent.store.save(msg)
                debug_acum += 1
        print("MESSAGE COUNT =", debug_acum)
        response = instruction_agent.generate(
            message="<instrução do sistema> Com base na conversa com o usuário, escreva um parágrafo contendo o detalhamento da tarefa que o usuário deseja realizar, incluindo todo contexto necessário </instrução do sistema>",
            stream=False,
        )
        print(response)
        # Clear instruction agent's accumulated context — not needed further
        instruction_agent.store.del_all_sessions()

        return strip_think_tags(response["content"])

    def _prune_session(self) -> None:
        """Prune old messages from the UI agent session to prevent context rot.

        When a task requires many iterations, screenshots and responses accumulate
        in the session context, making each subsequent API call heavier and more
        expensive (~O(n) token growth with iteration count). Keeps recent N
        messages while preserving the system prompt at index 0.
        """
        if self._session_id is None:
            return

        try:
            messages = self.ui_agent.store.get_all(session_id=self._session_id)
        except Exception:
            return

        if len(messages) <= settings._PRUNE_AFTER:
            return

        # Delete oldest messages beyond the keep threshold (skip index 0 — system prompt)
        num_to_delete = len(messages) - settings._KEEP_LAST
        for i in range(1, num_to_delete + 1):
            try:
                self.ui_agent.store.del_message(index=1, session_id=self._session_id)
            except Exception:
                break

    def run(self):
        chat_history = _load_chat_history()
        self.instruction = self._generate_instruction_from_history(chat_history)

        first_instruction = image_analysis_prompt.replace("%TASK%", self.instruction)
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

                except Exception as e:
                    # Print response content only on the last attempt to aid debugging
                    if attempt == retry_count - 1:
                        raise RuntimeError(
                            f"Failed to parse JSON after {retry_count} retries.\n"
                            f"Response content:\n{response['content']}"
                        ) from e

            raise RuntimeError(f"run_action_batch exhausted all {retry_count} retries")

        # First instruction — always execute at least once
        boxes = run_action_batch(first_instruction)

        times_verified = 0
        iteration = 1

        box_prompt = (
            "Analyse the new state of the screen and take the next step to achieve the goal. "
            "If the task is completed, **and only if the task is completed** output an empty bounding boxes "
            "list and a short paragraph ('description'), in prose, detailing the current state of the UI, "
            "explaning if the task was successful. The field 'description' must be an empty string if there's "
            "still bounding boxes to interact with."
        )

        while len(boxes.boxes) > 0 and times_verified == 0:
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

            # Prune session context periodically — keeps API calls bounded
            self._prune_session()

            if len(boxes.boxes) == 0:
                times_verified += 1
                if settings.AUTOPILOT_VERIFICATION_STEP and times_verified >= 2:
                    boxes = run_action_batch(box_prompt)
                    print("Running final verification")
            else:
                # Task not done yet — an empty-boxes response may have been a transitional state.
                # Reset counter so we keep iterating while there is work to do.
                times_verified = 0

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
    autopilot = Autopilot()
    try:
        result = autopilot.run()
        print("UI STATE:", result)

        return {"status": result, "error": None}
    except Exception as e:
        print("CUA FAILED")
        print(e)
        return {"status": "Failed to use CUA", "error": str(e)}
