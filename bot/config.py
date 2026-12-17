import os

from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise ValueError("Ошибка: BOT_TOKEN не найден в файле .env!")

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
POLLINATIONS_API_KEY = os.getenv("POLLINATIONS_API_KEY")

AVAILABLE_MODELS = {
    "openai/gpt-oss-20b": "GPT-OSS 20B (быстрая)",
    "openai/gpt-oss-120b": "GPT-OSS 120B (мощная)",
    "qwen/qwen3.8-27b": "Qwen 3.8 27B (рассуждающая)",
}

DEFAULT_MODEL = "openai/gpt-oss-120b"
DEFAULT_IMAGE_MODEL = "flux"
