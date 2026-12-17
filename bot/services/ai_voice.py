import asyncio
import os

import aiohttp
from faster_whisper import WhisperModel

from bot.config import GROQ_API_KEY

GROQ_AUDIO_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_WHISPER_MODEL = "whisper-large-v3-turbo"

_whisper_model: WhisperModel | None = None


def _get_model() -> WhisperModel:
    global _whisper_model
    if _whisper_model is None:
        _whisper_model = WhisperModel("small", device="cpu", compute_type="int8")
    return _whisper_model


def _transcribe_sync(file_path: str) -> str:
    model = _get_model()
    segments, _ = model.transcribe(
        file_path,
        language="ru",
        beam_size=5,
        vad_filter=True,
        initial_prompt="Голосовое сообщение на русском языке.",
    )
    text = " ".join(segment.text.strip() for segment in segments)
    return text.strip()


async def _transcribe_via_groq(file_path: str) -> str | None:
    if not GROQ_API_KEY or not os.path.exists(file_path):
        return None

    headers = {"Authorization": f"Bearer {GROQ_API_KEY}"}
    try:
        with open(file_path, "rb") as audio_file:
            form = aiohttp.FormData()
            form.add_field(
                "file",
                audio_file,
                filename=os.path.basename(file_path),
                content_type="audio/ogg",
            )
            form.add_field("model", GROQ_WHISPER_MODEL)
            form.add_field("language", "ru")
            form.add_field(
                "prompt",
                "Голосовое сообщение для ИИ-ассистента на русском языке с использованием терминов программирования, задач и повседневных вопросов.",
            )
            form.add_field("response_format", "json")

            async with aiohttp.ClientSession() as session:
                async with session.post(GROQ_AUDIO_URL, headers=headers, data=form, timeout=25) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        text = (data.get("text") or "").strip()
                        if text:
                            return text
                    else:
                        err = await resp.text()
                        print(f"[Groq Whisper] HTTP {resp.status}: {err[:150]}")
    except Exception as e:
        print(f"[Groq Whisper Exception] {e}")

    return None


async def transcribe_voice_file(file_path: str) -> str:
    cloud_text = await _transcribe_via_groq(file_path)
    if cloud_text:
        return cloud_text

    return await asyncio.to_thread(_transcribe_sync, file_path)
