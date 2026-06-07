import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastllm import Agent, Node
from fastllm.utils import extract_code_blocks

import settings
from core.prompts import bbox_prompt_output, cot, image_analysis_prompt
from core.schemas import BoundingBoxList


def detect_bboxes(prompt: str, image: bytearray) -> BoundingBoxList:
    agent = Agent(
        base_url=settings.OPENAI_BASE_URL,
        model=settings.OPENAI_MODEL,
        api_key=settings.OPENAI_API_KEY,
        system_prompt=cot,
    )

    analysis_node = Node(
        instruction=image_analysis_prompt.replace("TASK", prompt), agent=agent
    )

    output_node = Node(
        instruction=bbox_prompt_output,
        agent=agent,
    )
    session = str(uuid.uuid4())
    analysis_node.connect_to(output_node)
    analysis_node.run(image=image, session_id=session)
    bboxes = extract_code_blocks(analysis_node.get_history(session)[-1]["content"])[0][
        "code"
    ]
    bboxes = json.loads(bboxes)
    return BoundingBoxList(**bboxes)


def draw_bounding_boxes(
    input_image_path: str,
    output_image_path: str,
    bounding_boxes: list,
):
    from PIL import Image, ImageDraw, ImageFont

    image = Image.open(input_image_path).convert("RGB")
    draw = ImageDraw.Draw(image)
    img_width, img_height = image.size

    try:
        font = ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 20
        )
    except (OSError, IOError):
        font = ImageFont.load_default()

    for i, box in enumerate(bounding_boxes):
        if isinstance(box, dict):
            coords = box.get("coordinates") or box.get("coords")
            label = box.get("description", f"Box {i}")
        else:
            coords = getattr(box, "coordinates", None) or getattr(box, "coords", None)
            label = getattr(box, "description", f"Box {i}")

        if coords is not None and len(coords) == 4:
            x_min, y_min, x_max, y_max = coords
            x_min = (x_min / 1000.0) * img_width
            y_min = (y_min / 1000.0) * img_height
            x_max = (x_max / 1000.0) * img_width
            y_max = (y_max / 1000.0) * img_height
            draw.rectangle([x_min, y_min, x_max, y_max], outline="red", width=2)
            draw.text((x_min + 4, y_min - 18), label, fill="red", font=font)

    image.save(output_image_path)


image_path = "browser_yt.png"

image_buffer = None
with open(image_path, "rb") as f:
    image_buffer = f.read()

parsed_boxes = detect_bboxes("play the entire album", image_buffer)

print(parsed_boxes.boxes)

bounding_boxes_for_drawing = [(box.coordinates) for box in parsed_boxes.boxes]

draw_bounding_boxes(
    input_image_path=image_path,
    output_image_path=f"bbox_{image_path}",
    bounding_boxes=bounding_boxes_for_drawing,
)
print(f"bbox_{image_path}")
