import asyncio
import base64
from urllib.parse import quote, urlunparse

import aiohttp

from bot.config import GROQ_API_KEY, POLLINATIONS_API_KEY

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_VISION_MODEL = "qwen/qwen3.8-27b"

POLLINATIONS_HOST = "gen.pollinations.ai"
HORDE_HOST = "aihorde.net"

REFUSAL_MARKERS = (
    "i cannot fulfill",
    "i can't fulfill",
    "i cannot create",
    "i can't create",
    "i cannot generate",
    "i can't generate",
    "i am unable to",
    "i'm unable to",
    "as an ai",
    "safety guidelines",
    "prohibit me from",
    "cannot assist with",
    "can't assist with",
    "violates my",
    "against my guidelines",
)


def _is_refusal_response(text: str) -> bool:
    if not text:
        return True
    lower = text.lower()
    return any(marker in lower for marker in REFUSAL_MARKERS)


async def translate_prompt_to_en(prompt: str) -> str:
    clean_prompt = prompt.strip()
    if not clean_prompt:
        return ""

    if not GROQ_API_KEY:
        return clean_prompt

    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": "qwen/qwen3.8-27b",
        "reasoning_effort": "none",
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are an expert prompt engineer for Flux and Stable Diffusion image generation. "
                    "Translate the user's request into clear, descriptive English and enhance visual clarity "
                    "(lighting, composition, details) while strictly preserving every object, character, and action requested by the user. "
                    "Output ONLY the final English prompt without quotes, prefixes, or explanations."
                ),
            },
            {"role": "user", "content": clean_prompt},
        ],
        "temperature": 0.4,
        "max_tokens": 400,
    }

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(GROQ_CHAT_URL, headers=headers, json=payload, timeout=20) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    translated = (data["choices"][0]["message"].get("content") or "").strip()
                    if translated and not _is_refusal_response(translated):
                        print(f"[Prompt EN] {translated}")
                        return translated
                else:
                    err = await resp.text()
                    print(f"[Translate HTTP {resp.status}] {err[:200]}")
    except Exception as e:
        print(f"[Translate Error] {e}")

    return clean_prompt


async def _generate_with_pollinations(
    prompt: str,
    model: str = "flux",
    width: int = 1024,
    height: int = 1024,
) -> bytes | None:
    if not POLLINATIONS_API_KEY:
        return None

    encoded_prompt = quote(prompt, safe="")
    path = f"/image/{encoded_prompt}"
    query = f"model={model}&width={width}&height={height}&nologo=true"
    url = urlunparse(("https", POLLINATIONS_HOST, path, "", query, ""))

    headers = {
        "Authorization": f"Bearer {POLLINATIONS_API_KEY}",
    }

    try:
        async with aiohttp.ClientSession(headers=headers) as session:
            async with session.get(url, timeout=50) as resp:
                if resp.status == 200 and resp.content_type.startswith("image/"):
                    return await resp.read()
                err_text = await resp.text()
                print(f"[Pollinations {model}] HTTP {resp.status}: {err_text[:200]}")
    except Exception as e:
        print(f"[Pollinations {model} Exception] {e}")

    return None


async def _generate_with_ai_horde(prompt: str, width: int = 512, height: int = 512) -> bytes | None:
    async_url = urlunparse(("https", HORDE_HOST, "/api/v2/generate/async", "", "", ""))
    headers = {
        "apikey": "0000000000",
        "Client-Agent": "aiogram-tg-bot:1.0:user",
        "Content-Type": "application/json",
    }
    safe_w = max(512, (width // 2 // 64) * 64)
    safe_h = max(512, (height // 2 // 64) * 64)

    payload = {
        "prompt": prompt,
        "params": {
            "width": safe_w,
            "height": safe_h,
            "steps": 20,
            "n": 1,
        },
        "nsfw": False,
        "censor_nsfw": True,
        "r2": True,
    }

    try:
        async with aiohttp.ClientSession(headers=headers) as session:
            async with session.post(async_url, json=payload, timeout=20) as resp:
                if resp.status != 202:
                    err_text = await resp.text()
                    print(f"[AI Horde Submit] HTTP {resp.status}: {err_text[:200]}")
                    return None
                submit_data = await resp.json()
                job_id = submit_data.get("id")
                if not job_id:
                    return None

            check_url = urlunparse(("https", HORDE_HOST, f"/api/v2/generate/check/{job_id}", "", "", ""))
            status_url = urlunparse(("https", HORDE_HOST, f"/api/v2/generate/status/{job_id}", "", "", ""))

            for _ in range(25):
                await asyncio.sleep(3)
                async with session.get(check_url, timeout=15) as check_resp:
                    if check_resp.status != 200:
                        continue
                    check_data = await check_resp.json()
                    if check_data.get("faulted"):
                        print("[AI Horde] Job faulted")
                        return None
                    if check_data.get("done"):
                        break
            else:
                print("[AI Horde] Timeout waiting for worker")
                return None

            async with session.get(status_url, timeout=20) as status_resp:
                if status_resp.status != 200:
                    return None
                status_data = await status_resp.json()
                generations = status_data.get("generations", [])
                if not generations:
                    return None

                img_data = generations[0].get("img")
                if not img_data:
                    return None

                if img_data.startswith("http"):
                    async with session.get(img_data, timeout=25) as img_resp:
                        if img_resp.status == 200:
                            return await img_resp.read()
                else:
                    return base64.b64decode(img_data)

    except Exception as e:
        print(f"[AI Horde Exception] {e}")

    return None


async def generate_image_bytes(
    prompt: str,
    width: int = 1024,
    height: int = 1024,
) -> tuple[bytes | None, str | None]:
    clean_prompt = prompt.strip()
    if not clean_prompt:
        return None, "⚠️ Промпт оказался пустым. Опишите картинку текстом."

    if POLLINATIONS_API_KEY:
        for model_name in ("flux", "zimage", "turbo"):
            img = await _generate_with_pollinations(
                clean_prompt,
                model=model_name,
                width=width,
                height=height,
            )
            if img:
                return img, None

    horde_img = await _generate_with_ai_horde(clean_prompt, width=width, height=height)
    if horde_img:
        return horde_img, None

    return None, "⚠️ Все сервисы генерации сейчас перегружены. Попробуйте повторить запрос чуть позже."


async def analyze_image_bytes(image_bytes: bytes, caption: str | None = None) -> tuple[str, str]:
    if not GROQ_API_KEY:
        err = (
            "⚠️ Ключ GROQ_API_KEY не найден в файле .env.\n"
            "Добавьте его в .env, чтобы включить распознавание изображений."
        )
        return err, ""

    user_task = (
        f"Запрос пользователя к фото: «{caption.strip()}». Ответь на него кратко (до 3–4 предложений)."
        if caption and caption.strip()
        else "Кратко опиши, что изображено на картинке (до 3–4 предложений)."
    )

    system_prompt = (
        "Ты анализируешь изображение для Telegram-бота. Отвечай на русском языке строго в двух частях, "
        "разделённых строкой ===DETAILS===:\n"
        "1) До разделителя ===DETAILS=== — лаконичный и понятный ответ пользователю.\n"
        "2) После разделителя ===DETAILS=== — максимально подробный визуальный каталог всего, что есть на фото "
        "(объекты, люди, цвета, одежда, текст/надписи, фон, окружение, расположение деталей), "
        "чтобы текстовый ассистент мог ответить на любые уточняющие вопросы пользователя без повторного просмотра фото."
    )

    b64_image = base64.b64encode(image_bytes).decode("utf-8")
    data_uri = f"data:image/jpeg;base64,{b64_image}"

    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": GROQ_VISION_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_task},
                    {"type": "image_url", "image_url": {"url": data_uri}},
                ],
            },
        ],
        "temperature": 0.4,
        "max_tokens": 900,
    }

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(GROQ_CHAT_URL, headers=headers, json=payload, timeout=35) as resp:
                data = await resp.json()
                if resp.status != 200:
                    err_msg = data.get("error", {}).get("message", f"HTTP {resp.status}")
                    return f"⚠️ Ошибка Groq Vision API: {err_msg}", ""

                raw_text = (data["choices"][0]["message"]["content"] or "").strip()
                if "===DETAILS===" in raw_text:
                    short_part, details_part = raw_text.split("===DETAILS===", 1)
                    return short_part.strip(), details_part.strip()
                return raw_text, raw_text
    except Exception as e:
        return f"⚠️ Не удалось связаться с Groq API: {e}", ""
