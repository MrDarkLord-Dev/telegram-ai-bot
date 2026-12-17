import asyncio
import json
import re
import time
from pathlib import Path

import aiohttp

from bot.config import AVAILABLE_MODELS, DEFAULT_MODEL, GROQ_API_KEY, POLLINATIONS_API_KEY

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
POLLINATIONS_CHAT_URL = "https://gen.pollinations.ai/v1/chat/completions"

GROQ_BAN_STATE_FILE = Path("data/groq_ban_state.json")
GROQ_BAN_DURATION_SEC = 24 * 60 * 60

BILLING_ERROR_MARKERS = (
    "This key only spends Quest balance",
    "Complete a Quest",
    "allow paid balance",
    "If this isn’t your Pollinations account",
    "If this isn't your Pollinations account",
)

LEGACY_MODEL_MAP = {
    "gpt-4o-mini": "openai/gpt-oss-20b",
    "gpt-4o": "openai/gpt-oss-120b",
    "deepseek-chat": "openai/gpt-oss-120b",
    "claude-3.5-sonnet": "openai/gpt-oss-120b",
    "llama-3.3-70b": "openai/gpt-oss-120b",
}

MODEL_MAX_OUTPUT_CAP = {
    "openai/gpt-oss-120b": 4096,
    "openai/gpt-oss-20b": 4096,
    "qwen/qwen3.8-27b": 2048,
}

GROQ_MODEL_POOL = [
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "qwen/qwen3.8-27b",
]

POLLINATIONS_TEXT_MODELS = [
    "openai",
    "qwen-coder",
    "mistral",
]

DETAILED_KEYWORDS = (
    "подробн", "детальн", "развернут", "развёрнут", "пошагов",
    "распиши", "объясни все", "объясни всё", "статью", "эссе",
    "полный код", "напиши код", "с примерами", "максимально", "конспект",
)

FORMAT_RULES = (
    "ВАЖНО ПО ОФОРМЛЕНИЮ ТЕКСТА:\n"
    "1. НИКОГДА не используй LaTeX-разметку ($, $$, \\[, \\], \\frac, \\sqrt, \\int, \\cdot, \\deg, \\sim, \\dots и т.п.). "
    "Если в тексте встречаются формулы, записывай их символами Unicode: ∫, ∮, √, ∛, π, ∞, ², ³, ⁴, ₙ, ₘ, ·, ×, ÷, ±, ≈, ~, ≠, ≤, ≥, →, ∀, ∃, ∈, ℕ, ℝ.\n"
    "2. Для выделения текста используй ТОЛЬКО базовый Markdown:\n"
    "   • **жирный текст** для заголовков и главных мыслей;\n"
    "   • *курсив* для терминов и акцентов;\n"
    "   • ***жирный курсив*** для особо важных выводов.\n"
    "   Не ставь символы # и не рисуй таблицы из символов |. Для списков используй • или 1., 2., 3.\n"
    "3. Отвечай ТОЛЬКО на русском языке. Никогда не выводи внутренние рассуждения на английском языке."
)

MAX_HISTORY_MESSAGES = 6
MAX_TOTAL_CONTEXT_CHARS = 14000
MAX_SINGLE_MSG_CHARS = 1200
MAX_LAST_USER_MSG_CHARS = 12000


def _is_billing_or_quota_error_text(txt: str) -> bool:
    if not txt:
        return False
    return any(marker in txt for marker in BILLING_ERROR_MARKERS)


def _sanitize_model_output(text: str) -> str:
    if not text:
        return text
    if _is_billing_or_quota_error_text(text):
        return ""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    cleaned_lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(
            (
                "We need to produce",
                "Let's carefully",
                "Let's parse",
                "Let's structure",
                "Let's rewrite",
                "Let's extract",
                "Given the garbled",
                "Given the difficulty",
                "Given the confusion",
                "Given the complexity",
                "Probably they define",
                "Actually the text",
                "Actually they",
            )
        ):
            continue
        cleaned_lines.append(line)
    return "\n".join(cleaned_lines).strip()


def _load_groq_ban_state() -> dict[str, float]:
    if not GROQ_BAN_STATE_FILE.exists():
        return {}
    try:
        with open(GROQ_BAN_STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return {k: float(v) for k, v in data.items()}
    except Exception:
        return {}


def _save_groq_ban_state(state: dict[str, float]) -> None:
    try:
        GROQ_BAN_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(GROQ_BAN_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[Groq Ban State Save Error] {e}")


def _is_groq_model_suspended(model_name: str) -> bool:
    state = _load_groq_ban_state()
    ban_until = state.get(model_name, 0.0)
    if ban_until <= 0:
        return False
    if time.time() < ban_until:
        return True
    state.pop(model_name, None)
    _save_groq_ban_state(state)
    print(f"[Groq Probe] 24 часа истекли, возвращаю {model_name} в проверку.")
    return False


def _suspend_groq_model(model_name: str, duration_sec: float = GROQ_BAN_DURATION_SEC) -> None:
    state = _load_groq_ban_state()
    state[model_name] = time.time() + duration_sec
    _save_groq_ban_state(state)
    hours = duration_sec / 3600.0
    print(f"[Groq Suspended] Модель {model_name} отстранена на {hours:.1f} ч. до следующей проверки.")


def _is_detailed_request(messages: list[dict]) -> bool:
    last_user_msg = ""
    for msg in reversed(messages):
        if msg.get("role") == "user":
            last_user_msg = msg.get("content", "").lower()
            break
    return any(word in last_user_msg for word in DETAILED_KEYWORDS)


def _trim_messages_for_rate_limit(messages: list[dict], max_last_chars: int = MAX_LAST_USER_MSG_CHARS) -> list[dict]:
    if not messages:
        return []

    system_msgs = [dict(m) for m in messages if m.get("role") == "system"]
    dialog_msgs = [dict(m) for m in messages if m.get("role") != "system"]

    dialog_msgs = dialog_msgs[-MAX_HISTORY_MESSAGES:]

    if dialog_msgs:
        last_content = dialog_msgs[-1].get("content", "")
        if len(last_content) > max_last_chars:
            dialog_msgs[-1]["content"] = (
                last_content[:max_last_chars]
                + "\n… [часть текста сокращена под лимит контекста]"
            )

    for idx in range(len(dialog_msgs) - 1):
        content = dialog_msgs[idx].get("content", "")
        if len(content) > MAX_SINGLE_MSG_CHARS:
            dialog_msgs[idx]["content"] = content[:MAX_SINGLE_MSG_CHARS] + "… [сокращено]"

    while len(dialog_msgs) > 1:
        total_chars = sum(len(m.get("content", "")) for m in system_msgs + dialog_msgs)
        if total_chars <= MAX_TOTAL_CONTEXT_CHARS:
            break
        dialog_msgs.pop(0)

    return system_msgs + dialog_msgs


def _prepare_payload_messages(
    messages: list[dict],
    detailed: bool,
    max_last_chars: int = MAX_LAST_USER_MSG_CHARS,
    strict_factual: bool = False,
) -> list[dict]:
    if strict_factual:
        length_rule = (
            "Выполни задачу пользователя строго по приведённому материалу на русском языке. "
            "Пиши максимально сухо, чётко и без воды: БЕЗ вступительных фраз, БЕЗ общих рассуждений, БЕЗ повторяющихся выводов и БЕЗ «шпаргалок». "
            "КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО придумывать факты, примеры или формулы, которых нет в исходном тексте. "
            "Убери дублирование, если два фрагмента повторяют одну и ту же мысль, и сохрани все определения, теоремы, формулы, знаки (+/−) и решения задач точно по источнику."
        )
    elif detailed:
        length_rule = (
            "Дай подробный, глубокий и хорошо структурированный ответ. Обязательно логически заверши текст до конца."
        )
    else:
        length_rule = (
            "Отвечай ёмко, чётко и по делу (обычно 1–3 небольших абзаца или аккуратный список), обязательно доводя мысль до конца."
        )

    system_addon = f"Формат ответа: {length_rule}\n{FORMAT_RULES}"

    prepared = _trim_messages_for_rate_limit(messages, max_last_chars=max_last_chars)
    if prepared and prepared[0]["role"] == "system":
        prepared[0]["content"] += f"\n\n{system_addon}"
    else:
        prepared.insert(0, {"role": "system", "content": system_addon})
    return prepared


def _parse_duration_seconds(raw: str | None) -> float:
    if not raw:
        return 0.0
    match = re.search(r"(?:([0-9]+)m)?([0-9.]+)(ms|s)", str(raw))
    if not match:
        try:
            return float(raw)
        except ValueError:
            return 0.0
    mins = float(match.group(1)) if match.group(1) else 0.0
    val = float(match.group(2))
    unit = match.group(3)
    secs = (val / 1000.0) if unit == "ms" else val
    return mins * 60.0 + secs


def _parse_retry_after_seconds(err_msg: str, retry_after_header: str | None = None) -> float:
    if retry_after_header:
        parsed_header = _parse_duration_seconds(retry_after_header)
        if parsed_header > 0:
            return parsed_header + 0.5
    match = re.search(r"try again in (?:([0-9]+)m)?([0-9.]+)(ms|s)", err_msg)
    if not match:
        return 5.0
    mins = float(match.group(1)) if match.group(1) else 0.0
    val = float(match.group(2))
    unit = match.group(3)
    secs = (val / 1000.0) if unit == "ms" else val
    return mins * 60.0 + secs + 0.5


async def _ask_groq(
    messages: list[dict],
    model_name: str,
    max_wait_sec: float = 0.0,
    custom_max_tokens: int | None = None,
    force_detailed: bool = False,
    strict_factual: bool = False,
) -> tuple[str | None, int | None, float]:
    if not GROQ_API_KEY or _is_groq_model_suspended(model_name):
        return None, 0, 0.0

    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json",
    }

    detailed = force_detailed or strict_factual or _is_detailed_request(messages)
    raw_max_tokens = custom_max_tokens if custom_max_tokens is not None else (3800 if detailed else 1600)
    model_cap = MODEL_MAX_OUTPUT_CAP.get(model_name, 3800)
    max_tokens = min(raw_max_tokens, model_cap)

    prepared_messages = _prepare_payload_messages(
        messages,
        detailed=detailed,
        max_last_chars=7500,
        strict_factual=strict_factual,
    )

    payload: dict = {
        "model": model_name,
        "messages": prepared_messages,
        "temperature": 0.05 if strict_factual else (0.3 if detailed else 0.6),
        "max_tokens": max_tokens,
    }
    if model_name.startswith("qwen/"):
        payload["reasoning_effort"] = "none"

    for net_attempt in range(2):
        try:
            timeout_cfg = aiohttp.ClientTimeout(total=45, connect=15)
            async with aiohttp.ClientSession(timeout=timeout_cfg) as session:
                async with session.post(GROQ_CHAT_URL, headers=headers, json=payload) as resp:
                    rem_raw = resp.headers.get("x-ratelimit-remaining-tokens")
                    reset_raw = resp.headers.get("x-ratelimit-reset-tokens")
                    rem_tokens = int(rem_raw) if rem_raw and rem_raw.isdigit() else None
                    reset_sec = _parse_duration_seconds(reset_raw)

                    if resp.status == 200:
                        data = await resp.json()
                        choice = data["choices"][0]
                        msg_obj = choice.get("message") or {}
                        content = _sanitize_model_output((msg_obj.get("content") or "").strip())
                        finish_reason = choice.get("finish_reason")
                        if content:
                            if finish_reason == "length":
                                content += "\n\n⚠️ *Ответ упёрся в лимит длины за один запрос — напишите «продолжи», чтобы дочитать остаток.*"
                            return content, rem_tokens, reset_sec
                        return None, rem_tokens, reset_sec
                    elif resp.status == 413:
                        if len(prepared_messages) > 2:
                            minimal_msgs = [prepared_messages[0], prepared_messages[-1]]
                            minimal_msgs[-1]["content"] = minimal_msgs[-1]["content"][:3500]
                            return await _ask_groq(
                                minimal_msgs,
                                model_name,
                                max_wait_sec=0,
                                custom_max_tokens=1500,
                                force_detailed=detailed,
                                strict_factual=strict_factual,
                            )
                        return None, rem_tokens, reset_sec
                    elif resp.status == 429:
                        data = await resp.json()
                        err_msg = data.get("error", {}).get("message", "")
                        if "tokens per day (TPD)" in err_msg or "exceed the enforced limit" in err_msg:
                            _suspend_groq_model(model_name, GROQ_BAN_DURATION_SEC)
                            return None, 0, reset_sec
                        if max_wait_sec > 0:
                            wait_sec = _parse_retry_after_seconds(err_msg, resp.headers.get("Retry-After"))
                            if wait_sec <= max_wait_sec:
                                print(f"[Groq Cooldown] {model_name}: пауза {wait_sec:.1f}с до сброса лимита токенов...")
                                await asyncio.sleep(wait_sec)
                                return await _ask_groq(
                                    messages,
                                    model_name,
                                    max_wait_sec=0,
                                    custom_max_tokens=max_tokens,
                                    force_detailed=detailed,
                                    strict_factual=strict_factual,
                                )
                        return None, 0, reset_sec
                    else:
                        err_body = await resp.text()
                        print(f"[Groq Text {model_name}] HTTP {resp.status}: {err_body[:200]}")
                        return None, rem_tokens, reset_sec
        except Exception as e:
            print(f"[Groq Text Exception ({model_name}, попытка {net_attempt + 1})] {type(e).__name__}: {e!r}")
            if net_attempt == 0:
                await asyncio.sleep(1.5)
                continue

    return None, None, 0.0


async def _ask_pollinations(
    messages: list[dict],
    custom_max_tokens: int | None = None,
    force_detailed: bool = False,
    strict_factual: bool = False,
) -> str | None:
    detailed = force_detailed or strict_factual or _is_detailed_request(messages)
    max_tokens = custom_max_tokens if custom_max_tokens is not None else (4096 if detailed else 1600)
    prepared_messages = _prepare_payload_messages(
        messages,
        detailed=detailed,
        max_last_chars=12000,
        strict_factual=strict_factual,
    )

    headers = {"Content-Type": "application/json"}
    if POLLINATIONS_API_KEY:
        headers["Authorization"] = f"Bearer {POLLINATIONS_API_KEY}"

    timeout_cfg = aiohttp.ClientTimeout(total=60, connect=15)
    for model_name in POLLINATIONS_TEXT_MODELS:
        payload = {
            "model": model_name,
            "messages": prepared_messages,
            "temperature": 0.05 if strict_factual else (0.3 if detailed else 0.6),
            "max_tokens": max_tokens,
        }
        try:
            async with aiohttp.ClientSession(timeout=timeout_cfg) as session:
                async with session.post(POLLINATIONS_CHAT_URL, headers=headers, json=payload) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        choices = data.get("choices") or []
                        if choices:
                            raw_content = (choices[0].get("message", {}).get("content") or "").strip()
                            if _is_billing_or_quota_error_text(raw_content):
                                print(f"[Pollinations Text {model_name}] Исчерпан Quest-баланс ключа!")
                                return None
                            content = _sanitize_model_output(raw_content)
                            if content:
                                return content
                    else:
                        err_body = await resp.text()
                        print(f"[Pollinations Text {model_name}] HTTP {resp.status}: {err_body[:180]}")
        except Exception as e:
            print(f"[Pollinations Text Exception ({model_name})] {type(e).__name__}: {e!r}")

    return None


async def ask_gpt(
    messages: list[dict],
    preferred_model: str = DEFAULT_MODEL,
    custom_max_tokens: int | None = None,
    force_detailed: bool = False,
    strict_factual: bool = False,
) -> str:
    target_model = LEGACY_MODEL_MAP.get(preferred_model, preferred_model)
    if target_model not in AVAILABLE_MODELS:
        target_model = DEFAULT_MODEL

    ordered_models = [target_model] + [m for m in GROQ_MODEL_POOL if m != target_model]

    for model_name in ordered_models:
        if _is_groq_model_suspended(model_name):
            continue
        quick_ans, _, _ = await _ask_groq(
            messages,
            model_name,
            max_wait_sec=0,
            custom_max_tokens=custom_max_tokens,
            force_detailed=force_detailed,
            strict_factual=strict_factual,
        )
        if quick_ans:
            return quick_ans

    for model_name in ordered_models:
        if _is_groq_model_suspended(model_name):
            continue
        waited_ans, _, _ = await _ask_groq(
            messages,
            model_name,
            max_wait_sec=12.0,
            custom_max_tokens=custom_max_tokens,
            force_detailed=force_detailed,
            strict_factual=strict_factual,
        )
        if waited_ans:
            return waited_ans

    pollinations_ans = await _ask_pollinations(
        messages,
        custom_max_tokens=custom_max_tokens,
        force_detailed=force_detailed,
        strict_factual=strict_factual,
    )
    if pollinations_ans:
        return pollinations_ans

    return (
        "⚠️ У подключённых нейросетей (Groq и Pollinations) исчерпан дневной/квестовый лимит токенов. "
        "Пополните Quest-баланс ключа на enter.pollinations.ai или дождитесь обновления суточных лимитов."
    )


async def process_document_section(
    section_text: str,
    section_title: str,
    part_num: int,
    total_parts: int,
    file_name: str,
    user_task: str,
    preferred_model: str = DEFAULT_MODEL,
    system_prompt: str | None = None,
) -> str:
    messages: list[dict] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})

    prompt = (
        f"Документ: «{file_name}» (Раздел {part_num} из {total_parts}: «{section_title}»).\n"
        f"Задача пользователя: {user_task}\n\n"
        f"ЖЁСТКИЕ ПРАВИЛА ОФОРМЛЕНИЯ И ТОЧНОСТИ:\n"
        f"1. Пиши максимально сухо, компактно и по делу: БЕЗ вступлений («В этом разделе...»), БЕЗ общих рассуждений, БЕЗ повторяющихся резюме и БЕЗ «шпаргалок».\n"
        f"2. Если в исходном материале несколько соседних страниц повторяют одно и то же определение или шаг — объедини их и убери дублирование.\n"
        f"3. Опирайся ТОЛЬКО на приведённый ниже текст. Не выдумывай примеры, факты или задачи.\n"
        f"4. Сохраняй все определения, теоремы, формулы, знаки (+/−), степени, индексы и решения задач точно по материалу.\n"
        f"5. Используй чёткие жирные подзаголовки и маркированные списки.\n\n"
        f"МАТЕРИАЛ РАЗДЕЛА {part_num}/{total_parts}:\n{section_text}"
    )
    messages.append({"role": "user", "content": prompt})

    return await ask_gpt(
        messages,
        preferred_model=preferred_model,
        custom_max_tokens=4096,
        force_detailed=True,
        strict_factual=True,
    )
