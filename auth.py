"""
Скрипт первичной авторизации.

Использование:
    python auth.py

Этот скрипт нужен только ОДИН РАЗ — для создания .session-файла.
После авторизации сессия сохраняется в /data/ (Railway Volume)
и при последующих запусках main.py код вводить не нужно.

На Railway:
    1. Зайди в Web Terminal проекта
    2. Запусти: python auth.py
    3. Введи SMS-код
    4. Готово — сессия сохранена в /data/userbot_session.session
"""

from __future__ import annotations

import asyncio
import os
import sys

from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError
from loguru import logger


async def main() -> None:
    # Настройки из окружения
    phone = os.environ.get("TG_PHONE", "")
    api_id = os.environ.get("TG_API_ID", "")
    api_hash = os.environ.get("TG_API_HASH", "")
    session_name = os.environ.get("TG_SESSION_NAME", "userbot_session")

    # Если окружение не задано — пробуем YAML
    if not phone or not api_id or not api_hash:
        try:
            from src.config_loader import load_config
            config = load_config()
            phone = config.account.phone
            api_id = str(config.account.api_id)
            api_hash = config.account.api_hash
            session_name = config.account.session_name
        except Exception as e:
            logger.error("Не удалось загрузить конфиг: {}", e)
            logger.info("Установите переменные: TG_PHONE, TG_API_ID, TG_API_HASH")
            sys.exit(1)

    logger.info("Авторизация для номера: {}", phone)
    logger.info("Сессия будет сохранена: {}.session", session_name)

    client = TelegramClient(session_name, int(api_id), api_hash)
    await client.connect()

    if await client.is_user_authorized():
        me = await client.get_me()
        logger.info("Уже авторизован как: {} (id={})", me.first_name, me.id)
        await client.disconnect()
        return

    # Отправляем код
    await client.send_code_request(phone)
    logger.info("SMS-код отправлен на {}", phone)

    code = input("Введите код из SMS/Telegram: ").strip()
    if not code:
        logger.error("Код не введён")
        sys.exit(1)

    try:
        await client.sign_in(phone, code)
    except SessionPasswordNeededError:
        password = input("Введите облачный пароль (2FA): ").strip()
        await client.sign_in(password=password)

    me = await client.get_me()
    logger.info("✅ Авторизация успешна! Пользователь: {} (id={})", me.first_name, me.id)
    logger.info("Сессия сохранена в {}.session", session_name)

    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
