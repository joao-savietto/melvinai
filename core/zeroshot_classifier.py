# text_classifier.py
import settings
from pydantic import BaseModel, Field
from fastllm import Agent
import json


class ClassificationResult(BaseModel):
    prediction: str = Field(..., description="The chosen class for the input text")


class ClassificationInput(BaseModel):
    """Standardized input for text classification tasks."""

    text: str = Field(None, description="The text to be classified")
    image: bytes = Field(None, description="Image data as bytes")
    classes: list[str] = Field(
        ...,
        description="List of possible classes/categories for classification",
    )
    task_description: str = Field(
        ...,
        description="Description of the classification task and its purpose",
    )


class ZeroShotClassifier:
    """Wrapper around fastllm Agent to perform generic text classification with structured output."""

    def __init__(self):
        api_key = settings.OPENAI_API_KEY
        if not api_key:
            raise RuntimeError(
                "OpenAI API key not found. Please set OPENAI_API_KEY in .env"
            )

        model = settings.OPENAI_MODEL or "gpt-4o-mini"
        base_url = settings.OPENAI_BASE_URL or "https://api.openai.com/v1/"

        # System prompt for classification tasks
        self.system_prompt = (
            "You are an AI assistant that classifies arbitrary text and images into predefined categories.\n"
            "For the given input, return a JSON object with field: prediction.\n"
            "Explain why you chose the prediction and list all candidate classes considered."
        )

        self.agent = Agent(
            model=model,
            base_url=base_url,
            api_key=api_key,
            system_prompt=self.system_prompt,
        )

    def classify(self, input_data: ClassificationInput) -> ClassificationResult:
        # Instruction for the agent using standardized input
        if input_data.image is not None:
            # For image-only or mixed classification
            instruction = (
                f"Task: {input_data.task_description}\n"
                f"Available classes: {', '.join(input_data.classes)}\n\n"
                f"The image should also be considered to make your decision."
            )
        else:
            # For text-only classification (original behavior)
            instruction = (
                f"Task: {input_data.task_description}\n"
                f"Available classes: {', '.join(input_data.classes)}\n\n"
                f" to classify:\n{input_data.text}"
            )

        response = self.agent.generate(
            message=instruction,
            image=input_data.image,
            stream=False,
            response_format=ClassificationResult,
        )

        # Extract content from Agent output
        if isinstance(response, dict) and "content" in response:
            raw_output = response["content"]
        else:
            raw_output = response

        try:
            data = json.loads(raw_output)
            return ClassificationResult(**data)
        except Exception as e:
            raise ValueError(f"Failed to parse model output: {e}")
