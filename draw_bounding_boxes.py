# Function to draw bounding boxes on an image using Pillow
from typing import List, Tuple
from PIL import Image, ImageDraw


def draw_bounding_boxes(
    input_image_path: str,
    output_image_path: str,
    bounding_boxes: List[Tuple[str, List[float]]],
) -> None:
    """
    Draws bounding boxes on an image and saves the result.

    Args:
        input_image_path (str): Path to the input image file.
        output_image_path (str): Path to save the output image with bounding boxes.
        bounding_boxes (List[Tuple[str, List[float]]]):
            List of tuples containing (name, [x_min, y_min, x_max, y_max]).
    """
    # Load the original image
    img = Image.open(input_image_path)
    draw = ImageDraw.Draw(img)

    # Get image dimensions
    width, height = img.size

    # Draw each bounding box
    for coords in bounding_boxes:
        # Assuming format [x_min, y_min, x_max, y_max] (normalized 0-1000)
        x_min_raw, y_min_raw, x_max_raw, y_max_raw = map(float, coords)

        # Scale normalized coordinates (0-1000) to image dimensions
        x_min = int(x_min_raw / 1000.0 * width)
        y_min = int(y_min_raw / 1000.0 * height)
        x_max = int(x_max_raw / 1000.0 * width)
        y_max = int(y_max_raw / 1000.0 * height)

        draw.rectangle([x_min, y_min, x_max, y_max], outline="red", width=2)

    img.save(output_image_path)
