"""
Отправка сообщений в Telegram-чаты от имени пользователя.

Логика:
  - Round-robin по списку сообщений (если их несколько)
  - Задержка между чатами для защиты от бана
  - Логирование каждого результата (успех/ошибка)
"""

from __future__ import annotations

import asyncio
import random
from typing import List

from telethon import TelegramClient
from telethon.errors import (
    ChatWriteForbiddenError,
    UserBannedInChannelError,
    FloodWaitError,
    ChatAdminRequiredError,
    PeerFloodError,
)

from loguru import logger

from src.config_loader import AppConfig


class MessageSender:
    """Отправляет сообщения по списку чатов с задержками и ротацией."""

    def __init__(self, client: TelegramClient, config: AppConfig):
        self._client = client
        self._config = config
        self._message_index = 0  # для round-robin по сообщениям

    def _next_message(self) -> str:
        """Получить следующее сообщение (round-robin)."""
        messages = self._config.messages
        text = messages[self._message_index].text
        self._message_index = (self._message_index + 1) % len(messages)
        return text

    def _resolve_chat_id(self, chat: str) -> str | int:
        """
        Разрешить ID чата из разных форматов.

        Поддерживаемые форматы:
          - "@username"  → остаётся как есть (Telethon поймёт)
          - "https://t.me/xxx" → извлекаем username
          - "-1001234567890" → числовой ID (int)
        """
        chat = chat.strip()

        # Числовой ID
        if chat.lstrip("-").isdigit():
            return int(chat)

        # Ссылка https://t.me/xxx
        if chat.startswith("https://t.me/"):
            username = chat.split("/")[-1]
            return f"@{username}"

        # Уже username
        if chat.startswith("@"):
            return chat

        # Пытаемся как username без @
        return chat

    async def send_all(self) -> None:
        """Отправить текущее сообщение во все чаты из конфига."""
        text = self._next_message()
        chats = self._config.chats
        schedule = self._config.schedule

        logger.info("Начинаем рассылку: {} чатов, сообщение: '{}...'",
                     len(chats), text[:50])

        success_count = 0
        fail_count = 0

        for i, chat_raw in enumerate(chats):
            chat_id = self._resolve_chat_id(chat_raw)

            try:
                await self._client.send_message(chat_id, text)
                logger.info("[{}/{}] ✅ Отправлено в {}", i + 1, len(chats), chat_raw)
                success_count += 1

            except FloodWaitError as e:
                # Telegram просит подождать
                wait = e.seconds
                logger.warning(
                    "FloodWait: Telegram просит подождать {} сек. Ждём...", wait
                )
                await asyncio.sleep(wait + 5)
                # Повторная попытка
                try:
                    await self._client.send_message(chat_id, text)
                    logger.info("[{}/{}] ✅ Отправлено в {} (после FloodWait)",
                                i + 1, len(chats), chat_raw)
                    success_count += 1
                except Exception as retry_err:
                    logger.error("[{}/{}] ❌ Ошибка после FloodWait в {}: {}",
                                 i + 1, len(chats), chat_raw, retry_err)
                    fail_count += 1

            except ChatWriteForbiddenError:
                logger.error("[{}/{}] ❌ Нет прав писать в чат: {}",
                             i + 1, len(chats), chat_raw)
                fail_count += 1

            except UserBannedInChannelError:
                logger.error("[{}/{}] ❌ Пользователь забанен в чате: {}",
                             i + 1, len(chats), chat_raw)
                fail_count += 1

            except ChatAdminRequiredError:
                logger.error("[{}/{}] ❌ Требуются права админа в чате: {}",
                             i + 1, len(chats), chat_raw)
                fail_count += 1

            except PeerFloodError:
                logger.error(
                    "[{}/{}] ❌ PeerFlood: Telegram ограничил аккаунт. "
                    "Нужно сделать паузу.",
                    i + 1, len(chats), chat_raw,
                )
                fail_count += 1
                # Прерываем рассылку — аккаунт в ограничении
                break

            except Exception as e:
                logger.error("[{}/{}] ❌ Неожиданная ошибка в {}: {}",
                             i + 1, len(chats), chat_raw, e)
                fail_count += 1

            # Задержка между чатами (кроме последнего)
            if i < len(chats) - 1:
                delay = random.uniform(
                    schedule.delay_between_chats_min,
                    schedule.delay_between_chats_max,
                )
                logger.debug("Пауза {:.1f} сек перед следующим чатом", delay)
                await asyncio.sleep(delay)

        logger.info(
            "Рассылка завершена: ✅ {} успешно, ❌ {} ошибок",
            success_count, fail_count,
        )
