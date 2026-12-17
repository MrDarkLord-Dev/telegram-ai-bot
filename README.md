<div align="center">

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![aiogram](https://img.shields.io/badge/aiogram-3.13.1-2CA5E0?style=for-the-badge&logo=telegram&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-aiosqlite-003B57?style=for-the-badge&logo=sqlite&logoColor=white)
![License](https://img.shields.io/github/license/MrDarkLord-Dev/telegram-ai-bot?style=for-the-badge&color=green)
![Release](https://img.shields.io/github/v/release/MrDarkLord-Dev/telegram-ai-bot?style=for-the-badge&color=orange)

</div>

# Telegram AI Assistant Bot

Многофункциональный асинхронный Telegram-бот на базе **aiogram 3**, объединяющий текстовые LLM, генерацию и анализ изображений, распознавание голосовых сообщений, обработку документов и планировщик задач с напоминаниями.

## Возможности

- **Умный чат с памятью контекста**: ответы на любые вопросы с сохранением истории диалога в SQLite и автоматическим форматированием математических формул из LaTeX в читаемый Unicode.
- **Тематические диалоги и роли**: настройка темы разговора, системной роли ИИ-собеседника и выбор модели (`GPT-OSS 20B`, `GPT-OSS 120B`, `Qwen 3.8 27B`).
- **Генерация изображений**: перевод промптов на английский язык, выбор соотношения сторон (`1:1`, `16:9`, `9:16`), отправка превью и скачивание оригинала без сжатия одним нажатием.
- **Распознавание изображений (Vision)**: описание фотографий и ответы на вопросы по содержимому снимков.
- **Обработка документов и кода**: чтение `PDF` (включая сканы через пакетный Vision OCR), `DOCX`, `TXT`, `MD`, `CSV`, `JSON` и исходного кода (`.py`, `.js`, `.html` и др.) с умным разбиением по разделам/AST и экспортом результата в `.docx`.
- **Голосовые сообщения**: транскрибация аудио через Groq Whisper API с резервным локальным движком `faster-whisper`.
- **Список дел и напоминания**: создание, завершение и удаление задач с гибкими напоминаниями на базе `APScheduler`.

## Структура проекта

```text
├── bot/
│   ├── database/          # Подключение к SQLite и репозитории чатов/задач
│   ├── handlers/          # Обработчики команд, сообщений, медиа и меню
│   ├── keyboards/         # Reply- и Inline-клавиатуры
│   ├── services/          # Интеграции с AI API, OCR, Whisper и планировщиком
│   ├── utils/             # Форматирование Markdown/LaTeX в Telegram HTML
│   ├── config.py          # Конфигурация и загрузка переменных окружения
│   └── states.py          # Состояния FSM
├── .env.example           # Шаблон переменных окружения
├── .gitignore             # Исключения Git
├── LICENSE                # Лицензия MIT
├── README.md              # Документация проекта
├── requirements.txt       # Зависимости Python
└── run.py                 # Точка входа для запуска бота
```

## Быстрый старт

1. **Клонируйте репозиторий и перейдите в папку проекта:**
   ```bash
   git clone https://github.com/MrDarkLord-Dev/telegram-ai-bot.git
   cd telegram-ai-bot
   ```

2. **Создайте и активируйте виртуальное окружение:**
   ```bash
   python -m venv venv
   source venv/bin/activate  # для Linux/macOS
   venv\Scripts\activate     # для Windows
   ```

3. **Установите зависимости:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Настройте переменные окружения:**
   Создайте файл `.env` на основе `.env.example` и укажите ваши API-ключи:
   ```env
   BOT_TOKEN=your_telegram_bot_token_here
   GROQ_API_KEY=your_groq_api_key_here
   POLLINATIONS_API_KEY=your_pollinations_api_key_here
   ```

5. **Запустите бота:**
   ```bash
   python run.py
   ```

## Команды бота

- `/start` — запуск бота и главное меню
- `/tasks` — показать текущий список задач
- `/clear` — очистить историю обычного чата
- `/help` — справка по доступным командам
