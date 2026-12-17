import ast
import asyncio
import base64
import csv
import io
import json
import os
import re
from collections.abc import Awaitable, Callable

import aiohttp
import pymupdf
from docx import Document as DocxDocument
from docx.shared import Pt

from bot.config import GROQ_API_KEY, POLLINATIONS_API_KEY

CODE_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".css", ".scss", ".sql",
    ".java", ".kt", ".c", ".cpp", ".h", ".hpp", ".cs", ".go", ".rs", ".php", ".rb", ".sh", ".bat",
}

TEXT_EXTENSIONS = {
    ".txt", ".md", ".csv", ".json", ".xml", ".yaml", ".yml", ".ini", ".cfg", ".log",
} | CODE_EXTENSIONS

SECTION_TARGET_CHARS = 8500
MAX_SECTIONS_PER_FILE = 40
MAX_PDF_PAGES = 100
OCR_CONCURRENCY = 4

PAGE_MARKER_PREFIX = "===PAGE_BREAK_"
GARBLED_CHARS_RE = re.compile(r"[\uf000-\uf8ff\ufffd\x00-\x08\x0b\x0c\x0e-\x1f]")

BILLING_ERROR_MARKERS = (
    "This key only spends Quest balance",
    "Complete a Quest",
    "allow paid balance",
    "If this isn’t your Pollinations account",
    "If this isn't your Pollinations account",
)

TOPIC_HEADER_RE = re.compile(
    r"^(?:"
    r"#{1,4}\s+.+|"
    r"(?:Глава|Раздел|Тема|Лекция|Параграф|Часть|Модуль|Урок|Билет|Вопрос|Задание|Вариант)\s*[№#]?\s*\d+.*|"
    r"§\s*\d+.*|"
    r"\d+\.\d*\.?\s+[А-ЯA-ZЁ][^\n]{3,90}|"
    r"[IVXLCDM]+\.\s+[А-ЯA-ZЁ][^\n]{3,90}"
    r")$"
)

CODE_BLOCK_BOUNDARY_RE = re.compile(
    r"^(?:"
    r"(?:async\s+)?def\s+[A-Za-z_][A-Za-z0-9_]*\s*\(|"
    r"class\s+[A-Za-z_][A-Za-z0-9_]*|"
    r"(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+[A-Za-z_$][A-Za-z0-9_$]*|"
    r"(?:export\s+)?(?:default\s+)?class\s+[A-Za-z_$][A-Za-z0-9_$]*|"
    r"(?:public|private|protected|static|async|func|fn)\s+"
    r")"
)


def _is_billing_or_quota_error_text(txt: str) -> bool:
    if not txt:
        return False
    return any(marker in txt for marker in BILLING_ERROR_MARKERS)


def _decode_text_bytes(raw_bytes: bytes) -> str:
    for encoding in ("utf-8", "utf-8-sig", "cp1251", "latin-1"):
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("utf-8", errors="replace")


def _is_page_unreadable(txt: str) -> bool:
    if not txt or len(txt.strip()) < 40:
        return True
    garbled_count = len(GARBLED_CHARS_RE.findall(txt))
    if garbled_count >= 2:
        return True
    isolated_letters = len(re.findall(r"(?<![А-Яа-яA-Za-z])[A-Za-zА-Яа-я](?![А-Яа-яA-Za-z])", txt))
    if isolated_letters > max(18, len(txt) // 18):
        return True
    return False


def _render_single_page_png_sync(raw_bytes: bytes, page_idx: int) -> bytes:
    doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
    try:
        page = doc[page_idx]
        pix = page.get_pixmap(dpi=180)
        return pix.tobytes("png")
    finally:
        doc.close()


async def _ocr_page_image_via_vision(
    session: aiohttp.ClientSession,
    png_bytes: bytes,
    page_num: int,
    poll_state: dict,
) -> str | None:
    b64_img = base64.b64encode(png_bytes).decode("utf-8")
    data_uri = f"data:image/png;base64,{b64_img}"

    prompt = (
        f"Извлеки учебный материал со страницы {page_num} в виде сухого, структурированного пересказа своими словами на русском языке. "
        "ЖЁСТКИЕ ТРЕБОВАНИЯ:\n"
        "1. Пиши максимально кратко и сухо: БЕЗ вступлений («На этой странице...»), БЕЗ итоговых резюме, БЕЗ «шпаргалок» и БЕЗ общих рассуждений.\n"
        "2. Сохраняй ТОЛЬКО заголовки разделов, определения, теоремы, правила, формулы, условия задач и их пошаговые решения с ответами.\n"
        "3. Все формулы, степени, индексы и знаки (+/−) записывай предельно внимательно и точно в Unicode "
        "(x², x³, x₀, √, ∛, ∫, ∑, ∞, ≤, ≥, ≠, →, π, α, β, Δ, ∂, ∈, ℝ). Не ставь LaTeX ($, \\frac, \\sqrt) и не ставь символы #.\n"
        "4. Не цитируй страницу дословно, излагай формулировки структурированными тезисами."
    )

    payload_messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": data_uri}},
            ],
        }
    ]

    if POLLINATIONS_API_KEY and not poll_state.get("exhausted", False):
        poll_url = "https://gen.pollinations.ai/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {POLLINATIONS_API_KEY}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": "openai",
            "messages": payload_messages,
            "temperature": 0.0,
            "max_tokens": 2500,
        }
        for attempt in range(2):
            try:
                async with session.post(poll_url, headers=headers, json=payload) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        choices = data.get("choices") or []
                        if choices:
                            txt = (choices[0].get("message", {}).get("content") or "").strip()
                            if _is_billing_or_quota_error_text(txt):
                                poll_state["exhausted"] = True
                                print("[Pollinations Vision] Исчерпан Quest-баланс ключа — переключаюсь на Groq Vision.")
                                break
                            if txt:
                                return txt
                    elif resp.status in (402, 403):
                        poll_state["exhausted"] = True
                        break
                    elif resp.status == 429 and attempt == 0:
                        await asyncio.sleep(2.5)
                        continue
            except Exception as e:
                print(f"[Vision OCR Pollinations Page {page_num}] {e}")
                if attempt == 0:
                    await asyncio.sleep(1.5)

    if GROQ_API_KEY:
        groq_url = "https://api.groq.com/openai/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {GROQ_API_KEY}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": "qwen/qwen3.8-27b",
            "messages": payload_messages,
            "temperature": 0.0,
            "max_tokens": 2500,
        }
        try:
            async with session.post(groq_url, headers=headers, json=payload) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    txt = (data["choices"][0]["message"].get("content") or "").strip()
                    if txt and not _is_billing_or_quota_error_text(txt):
                        return txt
        except Exception as e:
            print(f"[Vision OCR Groq Page {page_num}] {e}")

    return None


def _extract_pdf_text_layer_sync(raw_bytes: bytes) -> tuple[list[str], int]:
    doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
    total_pages = len(doc)
    pages_text: list[str] = []
    try:
        for page in doc[:MAX_PDF_PAGES]:
            pages_text.append((page.get_text("text") or "").strip())
    finally:
        doc.close()
    return pages_text, total_pages


def _extract_docx_sync(raw_bytes: bytes) -> str:
    doc = DocxDocument(io.BytesIO(raw_bytes))
    parts = []
    for para in doc.paragraphs:
        if para.text.strip():
            parts.append(para.text.strip())
    for table in doc.tables:
        for row in table.rows:
            row_vals = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if row_vals:
                parts.append(" | ".join(row_vals))
    return "\n\n".join(parts)


def _extract_csv_sync(raw_bytes: bytes) -> str:
    text = _decode_text_bytes(raw_bytes)
    reader = csv.reader(io.StringIO(text))
    rows = [" | ".join(row) for row in reader if any(cell.strip() for cell in row)]
    return "\n".join(rows)


def _extract_json_sync(raw_bytes: bytes) -> str:
    text = _decode_text_bytes(raw_bytes)
    try:
        parsed = json.loads(text)
        return json.dumps(parsed, ensure_ascii=False, indent=2)
    except json.JSONDecodeError:
        return text


def _detect_topic_title(block_text: str, index: int) -> str:
    for line in block_text.splitlines():
        clean_line = line.strip().lstrip("#").lstrip("*").rstrip("*").strip()
        if not clean_line or clean_line.startswith(PAGE_MARKER_PREFIX):
            continue
        if 4 <= len(clean_line) <= 95 and not GARBLED_CHARS_RE.search(clean_line):
            return clean_line
    return f"Раздел {index}"


def _detect_code_section_title(block_text: str, index: int) -> str:
    names: list[str] = []
    for line in block_text.splitlines():
        s = line.strip()
        m_py = re.match(r"^(?:async\s+)?(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)", s)
        if m_py:
            names.append(m_py.group(1))
            continue
        m_js = re.match(
            r"^(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function|class)\s+([A-Za-z_$][A-Za-z0-9_$]*)",
            s,
        )
        if m_js:
            names.append(m_js.group(1))

    if names:
        preview = ", ".join(names[:3])
        if len(names) > 3:
            preview += f" (+{len(names) - 3})"
        return f"Блок кода: {preview}"
    return f"Часть кода {index}"


def _split_python_ast_units(text: str) -> list[str] | None:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None

    lines = text.splitlines()
    if not tree.body:
        return [text]

    units: list[str] = []
    prev_end = 0

    for node in tree.body:
        start_line = getattr(node, "lineno", 1) - 1
        decorator_list = getattr(node, "decorator_list", None)
        if decorator_list:
            start_line = min(start_line, decorator_list[0].lineno - 1)
        end_line = getattr(node, "end_lineno", start_line + 1)

        while start_line > prev_end and lines[start_line - 1].lstrip().startswith("#"):
            start_line -= 1

        if start_line > prev_end:
            gap = "\n".join(lines[prev_end:start_line]).strip()
            if gap:
                if units:
                    units[-1] += "\n\n" + gap
                else:
                    units.append(gap)

        unit_code = "\n".join(lines[start_line:end_line]).strip()
        if unit_code:
            units.append(unit_code)
        prev_end = end_line

    if prev_end < len(lines):
        tail = "\n".join(lines[prev_end:]).strip()
        if tail:
            if units:
                units[-1] += "\n\n" + tail
            else:
                units.append(tail)

    return units if units else [text]


def _split_generic_code_units(text: str) -> list[str]:
    lines = text.splitlines()
    units: list[str] = []
    current: list[str] = []

    for line in lines:
        is_top_level_decl = bool(line and not line[0].isspace() and CODE_BLOCK_BOUNDARY_RE.match(line))
        if is_top_level_decl and current:
            block = "\n".join(current).strip()
            if block:
                units.append(block)
            current = [line]
        else:
            current.append(line)

    if current:
        block = "\n".join(current).strip()
        if block:
            units.append(block)

    return units if units else [text]


def _split_code_smart(
    text: str,
    file_ext: str,
    target_chars: int = SECTION_TARGET_CHARS,
    max_sections: int = MAX_SECTIONS_PER_FILE,
) -> tuple[list[dict], bool, int]:
    total_chars = len(text)
    if total_chars <= target_chars:
        return [{"title": _detect_code_section_title(text, 1), "text": text}], False, total_chars

    units = _split_python_ast_units(text) if file_ext == ".py" else None
    if units is None:
        units = _split_generic_code_units(text)

    sections: list[dict] = []
    cur_units: list[str] = []
    cur_len = 0

    for unit in units:
        if len(unit) > target_chars * 1.35:
            if cur_units:
                joined = "\n\n".join(cur_units).strip()
                sections.append({"title": _detect_code_section_title(joined, len(sections) + 1), "text": joined})
                cur_units = []
                cur_len = 0

            rem = unit
            while len(rem) > target_chars * 1.25:
                split_idx = rem.rfind("\n\n", 0, target_chars)
                if split_idx < target_chars // 2:
                    split_idx = rem.rfind("\n", 0, target_chars)
                if split_idx == -1:
                    split_idx = target_chars
                part = rem[:split_idx].strip()
                sections.append({"title": _detect_code_section_title(part, len(sections) + 1), "text": part})
                rem = rem[split_idx:].lstrip()
            if rem:
                cur_units = [rem]
                cur_len = len(rem)
            continue

        if cur_units and cur_len + len(unit) + 2 > target_chars:
            joined = "\n\n".join(cur_units).strip()
            sections.append({"title": _detect_code_section_title(joined, len(sections) + 1), "text": joined})
            cur_units = [unit]
            cur_len = len(unit)
        else:
            cur_units.append(unit)
            cur_len += len(unit) + 2

    if cur_units:
        joined = "\n\n".join(cur_units).strip()
        sections.append({"title": _detect_code_section_title(joined, len(sections) + 1), "text": joined})

    if len(sections) > max_sections:
        return sections[:max_sections], True, total_chars

    return sections, False, total_chars


def _clean_page_markers(text: str) -> str:
    return re.sub(r"===PAGE_BREAK_\d+===\n?", "", text).strip()


def split_document_by_topics(
    text: str,
    target_chars: int = SECTION_TARGET_CHARS,
    max_sections: int = MAX_SECTIONS_PER_FILE,
    file_name: str = "",
) -> tuple[list[dict], bool, int]:
    ext = os.path.splitext(file_name.lower())[1]
    if ext in CODE_EXTENSIONS:
        return _split_code_smart(text, ext, target_chars=target_chars, max_sections=max_sections)

    clean_total_chars = len(_clean_page_markers(text))
    if clean_total_chars <= target_chars:
        cleaned = _clean_page_markers(text)
        return [{"title": _detect_topic_title(cleaned, 1), "text": cleaned}], False, clean_total_chars

    if PAGE_MARKER_PREFIX in text:
        raw_pages = [
            _clean_page_markers(p)
            for p in re.split(r"===PAGE_BREAK_\d+===", text)
            if _clean_page_markers(p)
        ]
        sections: list[dict] = []
        cur_pages: list[str] = []
        cur_len = 0

        for page_str in raw_pages:
            first_line = (
                page_str.splitlines()[0].strip().lstrip("#").lstrip("*").rstrip("*").strip()
                if page_str.splitlines()
                else ""
            )
            starts_new_topic = bool(first_line and len(first_line) <= 95 and TOPIC_HEADER_RE.match(first_line))

            if cur_pages and (cur_len + len(page_str) > target_chars or (starts_new_topic and cur_len >= 3000)):
                joined_block = "\n\n".join(cur_pages).strip()
                sections.append(
                    {
                        "title": _detect_topic_title(joined_block, len(sections) + 1),
                        "text": joined_block,
                    }
                )
                cur_pages = [page_str]
                cur_len = len(page_str)
            else:
                cur_pages.append(page_str)
                cur_len += len(page_str) + 2

        if cur_pages:
            joined_block = "\n\n".join(cur_pages).strip()
            sections.append(
                {
                    "title": _detect_topic_title(joined_block, len(sections) + 1),
                    "text": joined_block,
                }
            )

        if len(sections) > max_sections:
            return sections[:max_sections], True, clean_total_chars
        return sections, False, clean_total_chars

    lines = text.splitlines()
    raw_topics: list[str] = []
    current_lines: list[str] = []

    for line in lines:
        stripped = line.strip()
        is_header = bool(stripped and len(stripped) <= 100 and TOPIC_HEADER_RE.match(stripped))
        if is_header and len("\n".join(current_lines)) >= 2000:
            raw_topics.append("\n".join(current_lines).strip())
            current_lines = [line]
        else:
            current_lines.append(line)

    if current_lines:
        tail = "\n".join(current_lines).strip()
        if tail:
            raw_topics.append(tail)

    sections = []
    buffer_text = ""

    def _flush_buffer(buf: str):
        buf = buf.strip()
        if not buf:
            return
        while len(buf) > target_chars * 1.25:
            split_idx = buf.rfind("\n\n", 0, target_chars)
            if split_idx < target_chars // 2:
                split_idx = buf.rfind("\n", 0, target_chars)
            if split_idx == -1:
                split_idx = target_chars
            part = buf[:split_idx].strip()
            sections.append({"title": _detect_topic_title(part, len(sections) + 1), "text": part})
            buf = buf[split_idx:].lstrip()
        if buf:
            sections.append({"title": _detect_topic_title(buf, len(sections) + 1), "text": buf})

    for topic_block in raw_topics:
        if not buffer_text:
            buffer_text = topic_block
        elif len(buffer_text) + len(topic_block) + 2 <= target_chars:
            buffer_text += "\n\n" + topic_block
        else:
            _flush_buffer(buffer_text)
            buffer_text = topic_block

    if buffer_text:
        _flush_buffer(buffer_text)

    if len(sections) > max_sections:
        return sections[:max_sections], True, clean_total_chars

    return sections, False, clean_total_chars


def _clean_markdown_artifacts_for_docx(text: str) -> str:
    text = re.sub(r"`([^`\n]+)`", r"\1", text)
    text = re.sub(r"(?m)^[ \t]*-{3,}[ \t]*$", "", text)
    text = re.sub(r"\*{1,3}(.+?)\*{1,3}", r"\1", text)
    return text


def build_docx_from_text_sync(title: str, content: str) -> bytes:
    doc = DocxDocument()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)

    heading = doc.add_heading(title, level=1)
    heading.alignment = 0

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line in ("──────────", "---", "———"):
            doc.add_paragraph("—" * 35)
            continue

        md_heading_match = re.match(r"^(#{1,4})\s+(.+?)\s*#*$", line)
        if md_heading_match:
            hashes_count = len(md_heading_match.group(1))
            clean_title = _clean_markdown_artifacts_for_docx(md_heading_match.group(2)).strip()
            lvl = 2 if hashes_count <= 2 else 3
            doc.add_heading(clean_title, level=lvl)
            continue

        clean_line = _clean_markdown_artifacts_for_docx(line).strip()
        if not clean_line:
            continue

        if line.startswith(("📑 ", "📌 ", "Глава ", "Тема ", "Раздел ", "Блок кода:")) or (
            line.startswith("**") and line.endswith("**") and len(line) < 110
        ):
            doc.add_heading(clean_line, level=2)
        elif line.startswith(("• ", "- ", "* ", "– ")):
            item_text = clean_line.lstrip("•-*– ").strip()
            p = doc.add_paragraph(item_text, style="List Bullet")
            p.paragraph_format.space_after = Pt(3)
        else:
            p = doc.add_paragraph(clean_line)
            p.paragraph_format.space_after = Pt(5)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


async def extract_document_text(
    file_bytes: bytes,
    file_name: str,
    on_ocr_progress: Callable[[str], Awaitable[None]] | None = None,
) -> tuple[str | None, str | None]:
    ext = os.path.splitext(file_name.lower())[1]

    try:
        if ext == ".pdf":
            pages_text, total_pages = await asyncio.to_thread(_extract_pdf_text_layer_sync, file_bytes)
            unreadable_indices = [idx for idx, txt in enumerate(pages_text) if _is_page_unreadable(txt)]

            if unreadable_indices:
                total_scan = len(unreadable_indices)
                if on_ocr_progress:
                    await on_ocr_progress(
                        f"👁 Обнаружены страницы со сложным оформлением или сканами (<b>{total_scan} стр.</b>) — "
                        f"распознаю содержимое пакетами..."
                    )

                semaphore = asyncio.Semaphore(OCR_CONCURRENCY)
                completed_count = 0
                lock = asyncio.Lock()
                poll_state = {"exhausted": False}
                timeout_cfg = aiohttp.ClientTimeout(total=50, connect=15)

                async with aiohttp.ClientSession(timeout=timeout_cfg) as session:

                    async def _process_one_page(page_idx: int):
                        nonlocal completed_count
                        async with semaphore:
                            png_bytes = await asyncio.to_thread(_render_single_page_png_sync, file_bytes, page_idx)
                            vision_txt = await _ocr_page_image_via_vision(
                                session, png_bytes, page_idx + 1, poll_state
                            )
                            if vision_txt:
                                pages_text[page_idx] = vision_txt

                            async with lock:
                                completed_count += 1
                                current_done = completed_count

                            if on_ocr_progress and (
                                current_done == 1
                                or current_done % 4 == 0
                                or current_done == total_scan
                            ):
                                await on_ocr_progress(
                                    f"👁 Распознано страниц документа: <b>{current_done} из {total_scan}</b>..."
                                )

                    await asyncio.gather(*(_process_one_page(idx) for idx in unreadable_indices))

            marked_pages = []
            for idx, page_body in enumerate(pages_text, start=1):
                if page_body.strip():
                    marked_pages.append(f"{PAGE_MARKER_PREFIX}{idx}===\n{page_body.strip()}")

            text = "\n\n".join(marked_pages)
            if total_pages > MAX_PDF_PAGES:
                text += f"\n\n[Примечание: в PDF всего {total_pages} стр., обработаны первые {MAX_PDF_PAGES} стр.]"
        elif ext == ".docx":
            text = await asyncio.to_thread(_extract_docx_sync, file_bytes)
        elif ext == ".csv":
            text = await asyncio.to_thread(_extract_csv_sync, file_bytes)
        elif ext == ".json":
            text = await asyncio.to_thread(_extract_json_sync, file_bytes)
        elif ext in TEXT_EXTENSIONS:
            text = _decode_text_bytes(file_bytes)
        else:
            return (
                None,
                f"⚠️ Формат <b>{ext or 'без расширения'}</b> пока не поддерживается.\n"
                "Поддерживаются: <b>PDF, DOCX, TXT, MD, CSV, JSON</b> и файлы с кодом (<b>.py, .js, .html, .css, .sql</b> и др.).",
            )
    except Exception as e:
        return None, f"⚠️ Не удалось прочитать файл «{file_name}»: {e}"

    clean_text = (text or "").strip()
    if not clean_text:
        return (
            None,
            f"⚠️ В файле «{file_name}» не найдено читаемого текста.",
        )

    return clean_text, None
