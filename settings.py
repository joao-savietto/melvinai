import json
import os

from dotenv import load_dotenv


# Create .env file if it doesn't exist
def create_default_env_file():
    """Cria arquivo .env com valores padrão se não existir"""
    env_path = os.path.join(MELVIN_HOME, ".env")
    if not os.path.exists(env_path):
        default_content = f"""# Default configuration - created automatically\nOPENAI_BASE_URL=http://localhost:1234/v1\nOPENAI_MODEL=qwen3.5-4b\nOPENAI_API_KEY=lms\n"""
        with open(env_path, "w", encoding="utf-8") as f:
            f.write(default_content)


# Load environment variables from .env file
load_dotenv()

# App Paths
MELVIN_HOME = os.path.expanduser("~/.melvin")
os.makedirs(MELVIN_HOME, exist_ok=True)

# Create default .env after MELVIN_HOME is defined
create_default_env_file()
MCP_PATH = os.path.join(MELVIN_HOME, "mcp.json")
API_CONFIG_PATH = os.path.join(MELVIN_HOME, "api.json")
WHISPER_MODEL_PATH = os.path.join(MELVIN_HOME, "whisper-large-v3-f16.gguf")


# Load API config from api.json if it exists (takes precedence over .env)
def load_api_config_from_file():
    """Carrega configurações da API do arquivo api.json"""
    if os.path.exists(API_CONFIG_PATH):
        try:
            with open(API_CONFIG_PATH, "r", encoding="utf-8") as f:
                config = json.load(f)
                return {
                    "base_url": config.get("base_url"),
                    "api_key": config.get("api_key"),
                    "model": config.get("model"),
                }
        except (json.JSONDecodeError, IOError):
            pass
    return None


# OpenAI / FastLLM Settings - priority: api.json > .env file
api_config = load_api_config_from_file()

OPENAI_BASE_URL = (
    api_config.get("base_url") if api_config else os.environ.get("OPENAI_BASE_URL")
)
OPENAI_MODEL = api_config.get("model") if api_config else os.environ.get("OPENAI_MODEL")
OPENAI_API_KEY = (
    api_config.get("api_key") if api_config else os.environ.get("OPENAI_API_KEY")
)

AUTOPILOT_MEMORY = True
AUTOPILOT_VERIFICATION_STEP = False

# Autopilot iteration and pruning limits
MAX_ITERATIONS = 100
_PRUNE_AFTER = 40
_KEEP_LAST = 10
