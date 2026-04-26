"""
Инициализация и авторизация Telethon-клиента.

Процесс авторизации:
  1. Если .session-файл существует — подхватываем сессию автоматически.
  2. Если сессии нет — запрашиваем SMS-код:
     - Бот отправляет код на номер телефона
     - Пользователь вводит код вручную в консоль
     - После ввода кода авторизация завершена
  3. .session-файл сохраняется — при следующем запуске код не нужен.
"""

from __future__ import annotations

from getpass import getpass

from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError

from loguru import logger

from src.config_loader import AccountConfig


async def create_and_auth_client(account: AccountConfig) -> TelegramClient:
    """
    Создать Telethon-клиент и пройти авторизацию.

    При первом запуске потребуется ввести SMS-код.
    При последующих — сессия восстановится автоматически.
    """
    client = TelegramClient(
        account.session_name,
        account.api_id,
        account.api_hash,
    )

    await client.connect()
    logger.info("Подключение к Telegram API...")

    if await client.is_user_authorized():
        me = await client.get_me()
        logger.info(
            "Сессия восстановлена. Авторизован как: {} (id={})",
            me.first_name,
            me.id,
        )
        return client

    # ── Первый запуск — нужна авторизация ──
    logger.info("Сессия не найдена. Начинаем авторизацию по номеру {}", account.phone)

    # Шаг 1: отправляем код на телефон
    await client.send_code_request(account.phone)
    logger.info("SMS-код отправлен на номер {}. Проверь Telegram или SMS.", account.phone)

    # Шаг 2: пользователь вводит код вручную
    code = input("Введите код из SMS/Telegram: ").strip()
    if not code:
        raise RuntimeError("Код не введён — авторизация прервана")

    # Шаг 3: логинимся с кодом
    try:
        await client.sign_in(account.phone, code)
    except SessionPasswordNeededError:
        # У аккаунта включена двухфакторная аутентификация (cloud-password)
        logger.warning(
            "На аккаунте включена двухфакторная аутентификация. "
            "Необходимо ввести облачный пароль."
        )
        password = getpass("Введите облачный пароль (2FA): ")
        await client.sign_in(password=password)

    me = await client.get_me()
    logger.info(
        "Авторизация успешна! Пользователь: {} (id={})",
        me.first_name,
        me.id,
    )
    logger.info("Сессия сохранена в файл {}.session", account.session_name)

    return client
