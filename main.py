"""
Telegram Userbot Sender — точка входа.

Запуск:
    python main.py

При первом запуске потребуется ввести SMS-код для авторизации.
При последующих — сессия восстановится автоматически.
"""

from __future__ import annotations

import asyncio
import signal
import sys

from loguru import logger

from src.config_loader import load_config
from src.client import create_and_auth_client
from src.sender import MessageSender
from src.scheduler import SenderScheduler


# ── Настройка логирования ─────────────────────────────────────

logger.remove()
logger.add(
    sys.stderr,
    format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
           "<level>{level: <8}</level> | "
           "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
           "<level>{message}</level>",
    level="DEBUG",
)
logger.add(
    "logs/bot_{time:YYYY-MM-DD}.log",
    rotation="1 day",
    retention="7 days",
    encoding="utf-8",
    format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} | {message}",
    level="INFO",
)


async def main() -> None:
    """Главная функция приложения."""

    # 1. Загрузка конфигурации
    try:
        config = load_config("config/config.yaml")
    except (FileNotFoundError, ValueError) as e:
        logger.error("Ошибка конфигурации: {}", e)
        sys.exit(1)

    # 2. Авторизация в Telegram
    try:
        client = await create_and_auth_client(config.account)
    except Exception as e:
        logger.error("Ошибка авторизации: {}", e)
        sys.exit(1)

    # 3. Создание отправщика и планировщика
    sender = MessageSender(client, config)
    scheduler = SenderScheduler(
        schedule_config=config.schedule,
        send_callback=sender.send_all,
    )

    # 4. Graceful shutdown
    shutdown_event = asyncio.Event()

    def _signal_handler() -> None:
        logger.info("Получен сигнал остановки. Завершаем...")
        shutdown_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _signal_handler)
        except NotImplementedError:
            # Windows не поддерживает add_signal_handler
            pass

    # 5. Запуск планировщика
    await scheduler.start()

    logger.info("Бот запущен. Нажмите Ctrl+C для остановки.")

    # 6. Ждём сигнал остановки
    await shutdown_event.wait()

    # 7. Очистка
    await scheduler.stop()
    await client.disconnect()
    logger.info("Бот остановлен.")


if __name__ == "__main__":
    asyncio.run(main())
