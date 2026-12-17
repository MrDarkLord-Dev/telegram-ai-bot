import html
import re
from datetime import datetime

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import InlineKeyboardMarkup, Message

SUPERSCRIPT_MAP = {
    "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴",
    "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹",
    "+": "⁺", "-": "⁻", "−": "⁻", "=": "⁼", "(": "⁽", ")": "⁾",
    "a": "ᵃ", "b": "ᵇ", "c": "ᶜ", "d": "ᵈ", "e": "ᵉ", "f": "ᶠ",
    "g": "ᵍ", "h": "ʰ", "i": "ⁱ", "j": "ʲ", "k": "ᵏ", "l": "ˡ",
    "m": "ᵐ", "n": "ⁿ", "o": "ᵒ", "p": "ᵖ", "r": "ʳ", "s": "ˢ",
    "t": "ᵗ", "u": "ᵘ", "v": "ᵛ", "w": "ʷ", "x": "ˣ", "y": "ʸ",
    "z": "ᶻ", " ": " ",
}

SUBSCRIPT_MAP = {
    "0": "₀", "1": "₁", "2": "₂", "3": "₃", "4": "₄",
    "5": "₅", "6": "₆", "7": "₇", "8": "₈", "9": "₉",
    "+": "₊", "-": "₋", "−": "₋", "=": "₌", "(": "₍", ")": "₎",
    "a": "ₐ", "e": "ₑ", "h": "ₕ", "i": "ᵢ", "j": "ⱼ", "k": "ₖ",
    "l": "ₗ", "m": "ₘ", "n": "ₙ", "o": "ₒ", "p": "ₚ", "r": "ᵣ",
    "s": "ₛ", "t": "ₜ", "u": "ᵤ", "v": "ᵥ", "x": "ₓ",
    "β": "ᵦ", "γ": "ᵧ", "ρ": "ᵨ", "φ": "ᵩ", "χ": "ᵪ", " ": " ",
}

LATEX_SYMBOLS = {
    r"\alpha": "α", r"\beta": "β", r"\gamma": "γ", r"\delta": "δ",
    r"\epsilon": "ε", r"\varepsilon": "ε", r"\zeta": "ζ", r"\eta": "η",
    r"\theta": "θ", r"\vartheta": "ϑ", r"\iota": "ι", r"\kappa": "κ",
    r"\varkappa": "ϰ", r"\lambda": "λ", r"\mu": "μ", r"\nu": "ν",
    r"\xi": "ξ", r"\omicron": "ο", r"\pi": "π", r"\varpi": "ϖ",
    r"\rho": "ρ", r"\varrho": "ϱ", r"\sigma": "σ", r"\varsigma": "ς",
    r"\tau": "τ", r"\upsilon": "υ", r"\phi": "φ", r"\varphi": "φ",
    r"\chi": "χ", r"\psi": "ψ", r"\omega": "ω",

    r"\Alpha": "Α", r"\Beta": "Β", r"\Gamma": "Γ", r"\Delta": "Δ",
    r"\Epsilon": "Ε", r"\Zeta": "Ζ", r"\Eta": "Η", r"\Theta": "Θ",
    r"\Iota": "Ι", r"\Kappa": "Κ", r"\Lambda": "Λ", r"\Mu": "Μ",
    r"\Nu": "Ν", r"\Xi": "Ξ", r"\Omicron": "Ο", r"\Pi": "Π",
    r"\Rho": "Ρ", r"\Sigma": "Σ", r"\Tau": "Τ", r"\Upsilon": "Υ",
    r"\Phi": "Φ", r"\Chi": "Χ", r"\Psi": "Ψ", r"\Omega": "Ω",

    r"\infty": "∞", r"\hbar": "ℏ", r"\ell": "ℓ", r"\Re": "Re",
    r"\Im": "Im", r"\aleph": "ℵ", r"\wp": "℘", r"\emptyset": "∅",
    r"\varnothing": "∅",

    r"\cdot": "·", r"\cdots": "⋯", r"\ldots": "…", r"\dots": "…",
    r"\vdots": "⋮", r"\ddots": "⋱", r"\times": "×", r"\div": "÷",
    r"\pm": "±", r"\mp": "∓", r"\oplus": "⊕", r"\otimes": "⊗",
    r"\odot": "⊙", r"\circ": "∘", r"\bullet": "•", r"\star": "⋆",
    r"\ast": "*", r"\propto": "∝", r"\approx": "≈", r"\sim": "~",
    r"\simeq": "≃", r"\cong": "≅", r"\equiv": "≡", r"\neq": "≠",
    r"\ne": "≠", r"\leq": "≤", r"\le": "≤", r"\geq": "≥",
    r"\ge": "≥", r"\ll": "≪", r"\gg": "≫", r"\prec": "≺",
    r"\succ": "≻", r"\perp": "⊥", r"\parallel": "∥", r"\angle": "∠",
    r"\triangle": "△",

    r"\to": "→", r"\rightarrow": "→", r"\longrightarrow": "⟶",
    r"\leftarrow": "←", r"\longleftarrow": "⟵", r"\leftrightarrow": "↔",
    r"\longleftrightarrow": "⟷", r"\Rightarrow": "⇒", r"\Longrightarrow": "⟹",
    r"\Leftarrow": "⇐", r"\Longleftarrow": "⟸", r"\Leftrightarrow": "⇔",
    r"\Longleftrightarrow": "⟺", r"\iff": "⇔", r"\implies": "⇒",
    r"\mapsto": "↦", r"\uparrow": "↑", r"\downarrow": "↓",

    r"\forall": "∀", r"\exists": "∃", r"\nexists": "∄",
    r"\neg": "¬", r"\lnot": "¬", r"\land": "∧", r"\wedge": "∧",
    r"\lor": "∨", r"\vee": "∨", r"\in": "∈", r"\notin": "∉",
    r"\ni": "∋", r"\subset": "⊂", r"\subseteq": "⊆",
    r"\supset": "⊃", r"\supseteq": "⊇", r"\cup": "∪", r"\cap": "∩",
    r"\setminus": "∖",

    r"\partial": "∂", r"\nabla": "∇", r"\Box": "□",
    r"\sum": "∑", r"\prod": "∏", r"\coprod": "∐",
    r"\oint": "∮", r"\oiint": "∯", r"\iint": "∬", r"\iiint": "∭",
    r"\int": "∫", r"\prime": "′",

    r"\arctg": "arctg", r"\arctan": "arctg", r"\arcsin": "arcsin",
    r"\arccos": "arccos", r"\arcctg": "arcctg", r"\tg": "tg",
    r"\ctg": "ctg", r"\sin": "sin", r"\cos": "cos", r"\tan": "tg",
    r"\cot": "ctg", r"\sec": "sec", r"\csc": "csc",
    r"\sinh": "sh", r"\cosh": "ch", r"\tanh": "th", r"\coth": "cth",
    r"\sh": "sh", r"\ch": "ch", r"\th": "th", r"\cth": "cth",
    r"\ln": "ln", r"\lg": "lg", r"\log": "log", r"\exp": "exp",
    r"\lim": "lim", r"\limsup": "lim sup", r"\liminf": "lim inf",
    r"\sup": "sup", r"\inf": "inf", r"\max": "max", r"\min": "min",
    r"\arg": "arg", r"\det": "det", r"\dim": "dim", r"\deg": "deg",
    r"\gcd": "gcd", r"\hom": "hom", r"\ker": "ker", r"\Pr": "Pr",
    r"\tr": "tr", r"\rank": "rank", r"\mod": "mod", r"\bmod": "mod",

    r"\quad": " ", r"\qquad": "  ", r"\,": " ", r"\:": " ",
    r"\;": " ", r"\!": "", r"\{": "{", r"\}": "}", r"\|": "‖",
}

FONT_SET_MAP = {
    "R": "ℝ", "N": "ℕ", "Z": "ℤ", "Q": "ℚ", "C": "ℂ", "P": "ℙ", "H": "ℍ",
}


def _extract_braced(text: str, start_idx: int) -> tuple[str | None, int]:
    if start_idx >= len(text) or text[start_idx] != "{":
        return None, start_idx
    depth = 0
    for idx in range(start_idx, len(text)):
        if text[idx] == "{":
            depth += 1
        elif text[idx] == "}":
            depth -= 1
            if depth == 0:
                return text[start_idx + 1:idx], idx + 1
    return None, start_idx


def _replace_command_2args(text: str, cmd: str, formatter) -> str:
    idx = 0
    while True:
        pos = text.find(cmd, idx)
        if pos == -1:
            break
        cur = pos + len(cmd)
        while cur < len(text) and text[cur].isspace():
            cur += 1
        arg1, next_pos = _extract_braced(text, cur)
        if arg1 is None:
            idx = pos + len(cmd)
            continue
        cur2 = next_pos
        while cur2 < len(text) and text[cur2].isspace():
            cur2 += 1
        arg2, end_pos = _extract_braced(text, cur2)
        if arg2 is None:
            idx = pos + len(cmd)
            continue
        replacement = formatter(arg1, arg2)
        text = text[:pos] + replacement + text[end_pos:]
        idx = pos + len(replacement)
    return text


def _replace_command_1arg(text: str, cmd: str, formatter) -> str:
    idx = 0
    while True:
        pos = text.find(cmd, idx)
        if pos == -1:
            break
        cur = pos + len(cmd)
        while cur < len(text) and text[cur].isspace():
            cur += 1
        arg1, end_pos = _extract_braced(text, cur)
        if arg1 is None:
            idx = pos + len(cmd)
            continue
        replacement = formatter(arg1)
        text = text[:pos] + replacement + text[end_pos:]
        idx = pos + len(replacement)
    return text


def _format_frac(num: str, den: str) -> str:
    num = num.strip()
    den = den.strip()
    simple_num = re.fullmatch(r"[A-Za-zА-Яа-я0-9π∞√]+", num) is not None
    simple_den = re.fullmatch(r"[A-Za-zА-Яа-я0-9π∞√]+", den) is not None
    left = num if simple_num else f"({num})"
    right = den if simple_den else f"({den})"
    return f"{left}/{right}"


def _format_sqrt(expr: str) -> str:
    expr = expr.strip()
    if re.fullmatch(r"[A-Za-zА-Яа-я0-9π]", expr):
        return f"√{expr}"
    return f"√({expr})"


def _format_vec(expr: str) -> str:
    expr = expr.strip()
    if len(expr) == 1:
        return f"{expr}\u20d7"
    return f"({expr})\u20d7"


def _to_unicode_script(expr: str, mapping: dict[str, str], fallback_prefix: str) -> str:
    expr = expr.strip()
    if expr and all(ch in mapping for ch in expr):
        return "".join(mapping[ch] for ch in expr)
    if fallback_prefix == "_":
        return f"[{expr}]"
    return f"{fallback_prefix}({expr})"


def _apply_latex_conversion(text: str) -> str:
    if not text:
        return text

    text = re.sub(r"\\(?:left|right|big|Big|bigg|Bigg)\s*", "", text)

    text = _replace_command_1arg(
        text, r"\mathbb", lambda x: FONT_SET_MAP.get(x.strip(), x.strip())
    )

    for wrapper in (
        r"\text", r"\textrm", r"\textbf", r"\textit",
        r"\mathrm", r"\mathbf", r"\mathit", r"\mathcal", r"\mathfrak",
        r"\mathsf", r"\mathtt", r"\boldsymbol", r"\bm", r"\operatorname",
    ):
        text = _replace_command_1arg(text, wrapper, lambda x: x)

    text = _replace_command_1arg(text, r"\vec", _format_vec)
    text = re.sub(r"\\vec\s+([A-Za-zА-Яа-я])", lambda m: f"{m.group(1)}\u20d7", text)
    text = _replace_command_1arg(text, r"\overrightarrow", _format_vec)
    text = _replace_command_1arg(
        text, r"\overline", lambda x: f"{x}\u0304" if len(x.strip()) == 1 else f"({x})\u0304"
    )
    text = _replace_command_1arg(
        text, r"\bar", lambda x: f"{x}\u0304" if len(x.strip()) == 1 else f"({x})\u0304"
    )
    text = _replace_command_1arg(
        text, r"\hat", lambda x: f"{x}\u0302" if len(x.strip()) == 1 else f"({x})\u0302"
    )
    text = _replace_command_1arg(
        text, r"\tilde", lambda x: f"{x}\u0303" if len(x.strip()) == 1 else f"({x})\u0303"
    )
    text = _replace_command_1arg(
        text, r"\dot", lambda x: f"{x}\u0307" if len(x.strip()) == 1 else f"({x})\u0307"
    )
    text = _replace_command_1arg(
        text, r"\ddot", lambda x: f"{x}\u0308" if len(x.strip()) == 1 else f"({x})\u0308"
    )

    for cmd in sorted(LATEX_SYMBOLS.keys(), key=len, reverse=True):
        symbol = LATEX_SYMBOLS[cmd]
        if cmd[-1].isalpha():
            text = re.sub(re.escape(cmd) + r"(?![A-Za-z])", symbol, text)
        else:
            text = text.replace(cmd, symbol)

    text = re.sub(
        r"([∫∮∯∬∭∑∏])\s*_\{([^{}]+)\}\s*\^\{([^{}]+)\}",
        lambda m: f"{m.group(1)}[{m.group(2)} → {m.group(3)}]",
        text,
    )
    text = re.sub(
        r"([∫∮∯∬∭∑∏])\s*_(\S+)\s*\^(\S+)",
        lambda m: f"{m.group(1)}[{m.group(2)} → {m.group(3)}]",
        text,
    )

    text = re.sub(
        r"\]\s*_\{([^{}]+)\}\s*\^\{([^{}]+)\}",
        lambda m: f"] |[{m.group(1)} → {m.group(2)}]",
        text,
    )

    text = re.sub(
        r"\\sqrt\[([^\[\]]+)\]\{([^{}]+)\}",
        lambda m: f"{_to_unicode_script(m.group(1), SUPERSCRIPT_MAP, '^')}√({m.group(2)})",
        text,
    )

    for _ in range(5):
        prev = text
        text = _replace_command_1arg(text, r"\sqrt", _format_sqrt)
        text = _replace_command_2args(text, r"\frac", _format_frac)
        text = _replace_command_2args(text, r"\dfrac", _format_frac)
        text = _replace_command_2args(text, r"\tfrac", _format_frac)
        text = _replace_command_2args(text, r"\binom", lambda n, k: f"C({n}, {k})")
        if text == prev:
            break

    text = _replace_command_1arg(
        text, "^", lambda x: _to_unicode_script(x, SUPERSCRIPT_MAP, "^")
    )
    text = re.sub(
        r"\^\(([^()]+)\)",
        lambda m: _to_unicode_script(m.group(1), SUPERSCRIPT_MAP, "^"),
        text,
    )
    text = re.sub(
        r"\^([0-9A-Za-z+-])",
        lambda m: SUPERSCRIPT_MAP.get(m.group(1), f"^{m.group(1)}"),
        text,
    )

    text = re.sub(
        r"(?<![A-Za-z0-9_])([A-Za-zα-ωΑ-Ω])_\{([^{}]+)\}",
        lambda m: f"{m.group(1)}{_to_unicode_script(m.group(2), SUBSCRIPT_MAP, '_')}",
        text,
    )
    text = re.sub(
        r"(?<![A-Za-z0-9_])([A-Za-zα-ωΑ-Ω])_\(([^()]+)\)",
        lambda m: f"{m.group(1)}{_to_unicode_script(m.group(2), SUBSCRIPT_MAP, '_')}",
        text,
    )
    text = re.sub(
        r"(?<![A-Za-z0-9_])([A-Za-zα-ωΑ-Ω])_([0-9a-zA-Zα-ωΑ-Ω])(?![A-Za-z0-9_])",
        lambda m: f"{m.group(1)}{SUBSCRIPT_MAP.get(m.group(2), f'[{m.group(2)}]')}",
        text,
    )

    text = text.replace("$$", "")
    text = re.sub(r"(?<!\\)\$", "", text)
    text = text.replace(r"\[", "").replace(r"\]", "")
    text = text.replace(r"\(", "").replace(r"\)", "")

    text = re.sub(r"\\([A-Za-z]+)", r"\1", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def latex_to_unicode(text: str) -> str:
    if not text:
        return text

    code_placeholders: dict[str, str] = {}

    def _protect(match: re.Match) -> str:
        key = f"@@CODEPROT{len(code_placeholders)}@@"
        code_placeholders[key] = match.group(0)
        return key

    protected = re.sub(r"```.*?```", _protect, text, flags=re.DOTALL)
    protected = re.sub(r"`[^`\n]+`", _protect, protected)

    protected = re.sub(r"\b[A-Za-z_][A-Za-z0-9_]*_[A-Za-z0-9_]+\b", _protect, protected)

    converted = _apply_latex_conversion(protected)

    for key, orig in code_placeholders.items():
        converted = converted.replace(key, orig)

    return converted


def markdown_to_telegram_html(text: str) -> str:
    if not text:
        return text

    placeholders: dict[str, str] = {}

    def _store_placeholder(html_val: str) -> str:
        ph_key = f"@@PH{len(placeholders)}@@"
        placeholders[ph_key] = html_val
        return ph_key

    def _replace_code_block(match: re.Match) -> str:
        code_body = html.escape(match.group(1).strip("\n"))
        return _store_placeholder(f"<pre>{code_body}</pre>")

    def _replace_inline_code(match: re.Match) -> str:
        code_body = html.escape(match.group(1))
        return _store_placeholder(f"<code>{code_body}</code>")

    text = re.sub(r"```(?:[a-zA-Z0-9_+-]+)?\n?(.*?)```", _replace_code_block, text, flags=re.DOTALL)
    text = re.sub(r"`([^`\n]+)`", _replace_inline_code, text)

    text = html.escape(text)

    text = re.sub(r"(?m)^[ \t]*[-*_]{3,}[ \t]*$", "──────────", text)
    text = re.sub(r"(?m)^[ \t]*#{1,6}[ \t]+(.+?)[ \t]*#*$", r"<b>\1</b>", text)
    text = re.sub(r"(?m)^([ \t]*)[*-][ \t]+", r"\1• ", text)

    text = re.sub(r"\*\*\*(.+?)\*\*\*", r"<b><i>\1</i></b>", text, flags=re.DOTALL)
    text = re.sub(r"___(.+?)___", r"<b><i>\1</i></b>", text, flags=re.DOTALL)
    text = re.sub(r"\*\*_(.+?)_\*\*", r"<b><i>\1</i></b>", text, flags=re.DOTALL)
    text = re.sub(r"__\*(.+?)\*__", r"<b><i>\1</i></b>", text, flags=re.DOTALL)

    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text, flags=re.DOTALL)
    text = re.sub(r"__(.+?)__", r"<b>\1</b>", text, flags=re.DOTALL)

    text = re.sub(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)", r"<i>\1</i>", text)
    text = re.sub(r"(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)", r"<i>\1</i>", text)

    text = re.sub(r"~~(.+?)~~", r"<s>\1</s>", text, flags=re.DOTALL)

    text = text.replace("**", "")

    for ph_key, html_val in placeholders.items():
        text = text.replace(ph_key, html_val)

    return text.strip()


def format_ai_response(text: str) -> str:
    return markdown_to_telegram_html(latex_to_unicode(text))


def format_tasks_list(tasks: list[dict]) -> str:
    if not tasks:
        return "📭 Список задач пуст"

    completed_count = sum(1 for task in tasks if task["completed"])
    tasks_text = f"📋 Ваши задачи ({completed_count}/{len(tasks)} выполнено):\n\n"

    for task in tasks:
        status = "✅" if task["completed"] else "⏳"
        tasks_text += f"{task['display_id']}. {status} {task['text']}\n"
        tasks_text += f"   📅 Создано: {task['created_at']}\n"
        if task.get("remind_at"):
            try:
                dt = datetime.strptime(task["remind_at"], "%Y-%m-%d %H:%M")
                pretty_remind = dt.strftime("%d.%m.%Y %H:%M")
            except ValueError:
                pretty_remind = task["remind_at"]
            tasks_text += f"   ⏰ Напомнить: {pretty_remind}\n"
        tasks_text += "\n"

    return tasks_text.strip()


def _balance_html_chunks(chunks: list[str]) -> list[str]:
    tag_re = re.compile(r"<(/?)(b|i|s|code|pre)>")
    open_tags: list[str] = []
    balanced: list[str] = []

    for chunk in chunks:
        prefix = "".join(f"<{tag}>" for tag in open_tags)
        current = prefix + chunk

        for match in tag_re.finditer(chunk):
            is_closing, tag_name = match.group(1), match.group(2)
            if not is_closing:
                open_tags.append(tag_name)
            elif tag_name in open_tags:
                idx = len(open_tags) - 1 - open_tags[::-1].index(tag_name)
                open_tags.pop(idx)

        suffix = "".join(f"</{tag}>" for tag in reversed(open_tags))
        balanced.append(current + suffix)

    return balanced


def split_text(text: str, max_length: int = 3900) -> list[str]:
    if len(text) <= max_length:
        return [text]

    raw_chunks = []
    while text:
        if len(text) <= max_length:
            raw_chunks.append(text)
            break

        split_idx = text.rfind("\n", 0, max_length)
        if split_idx == -1:
            split_idx = text.rfind(" ", 0, max_length)
        if split_idx == -1:
            split_idx = max_length

        last_lt = text.rfind("<", 0, split_idx)
        last_gt = text.rfind(">", 0, split_idx)
        if last_lt > last_gt and last_lt > 0:
            split_idx = last_lt

        raw_chunks.append(text[:split_idx].rstrip())
        text = text[split_idx:].lstrip()

    return _balance_html_chunks(raw_chunks)


async def send_long_answer(
    status_msg: Message,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    clean_text = format_ai_response(text)
    chunks = split_text(clean_text, max_length=3900)

    first_markup = reply_markup if len(chunks) == 1 else None
    try:
        await status_msg.edit_text(chunks[0], reply_markup=first_markup, parse_mode="HTML")
    except TelegramBadRequest as e:
        if "message can't be edited" in str(e).lower():
            try:
                await status_msg.delete()
            except Exception:
                pass
            await status_msg.answer(chunks[0], reply_markup=first_markup, parse_mode="HTML")
        else:
            fallback_chunks = split_text(latex_to_unicode(text), max_length=3900)
            try:
                await status_msg.edit_text(
                    fallback_chunks[0],
                    reply_markup=reply_markup if len(fallback_chunks) == 1 else None,
                )
            except TelegramBadRequest:
                try:
                    await status_msg.delete()
                except Exception:
                    pass
                await status_msg.answer(
                    fallback_chunks[0],
                    reply_markup=reply_markup if len(fallback_chunks) == 1 else None,
                )
            for idx, chunk in enumerate(fallback_chunks[1:], start=1):
                is_last = idx == len(fallback_chunks) - 1
                await status_msg.answer(chunk, reply_markup=reply_markup if is_last else None)
            return

    for idx, chunk in enumerate(chunks[1:], start=1):
        is_last = idx == len(chunks) - 1
        try:
            await status_msg.answer(chunk, reply_markup=reply_markup if is_last else None, parse_mode="HTML")
        except TelegramBadRequest:
            await status_msg.answer(re.sub(r"<[^>]+>", "", chunk), reply_markup=reply_markup if is_last else None)
