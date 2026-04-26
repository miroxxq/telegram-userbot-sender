"""
Планировщик рассылки.

Логика:
  - APScheduler (AsyncIOScheduler) запускает задачу с интервалом interval_minutes
  - Перед отправкой проверяется временное окно active_from..active_to
  - Если текущее время вне окна — отправка пропускается
  - Джиттер (±interval_jitter_seconds) добавляется к интервалу для рандомизации
"""

from __future__ import annotations

import asyncio
import random
from datetime import datetime, time, timedelta
from typing import Callable, Awaitable

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from loguru import logger

from src.config_loader import ScheduleConfig


def _parse_time(t_str: str) -> time:
    """Парсит 'HH:MM' в datetime.time."""
    parts = t_str.split(":")
    return time(int(parts[0]), int(parts[1]))


def _now_in_window(schedule: ScheduleConfig) -> bool:
    """
    Проверяет, находится ли текущее время в окне рассылки.

    Корректно обрабатывает переход через полночь:
      active_from=22:00, active_to=06:00 → окно с 22:00 до 06:00
    """
    import pytz

    tz = pytz.timezone(schedule.timezone)
    now = datetime.now(tz).time()

    start = _parse_time(schedule.active_from)
    end = _parse_time(schedule.active_to)

    if start <= end:
        # Обычный случай: 08:00 — 00:00 (или 09:00 — 18:00)
        # 00:00 = полночь → время до 00:00 тоже входит
        if end == time(0, 0):
            return now >= start
        return start <= now <= end
    else:
        # Переход через полночь: 22:00 — 06:00
        return now >= start or now <= end


def _seconds_until_window_start(schedule: ScheduleConfig) -> float:
    """Считает секунды до начала следующего окна рассылки."""
    import pytz

    tz = pytz.timezone(schedule.timezone)
    now = datetime.now(tz)
    start = _parse_time(schedule.active_from)

    target = now.replace(hour=start.hour, minute=start.minute, second=0, microsecond=0)

    if now.time() >= start:
        # Окно уже началось или прошло — берём завтра
        target += timedelta(days=1)

    delta = (target - now).total_seconds()
    return max(delta, 0)


class SenderScheduler:
    """
    Планировщик рассылки сообщений.

    Использует APScheduler для запуска задачи отправки с заданным интервалом.
    Перед каждой отправкой проверяет временное окно.
    """

    def __init__(
        self,
        schedule_config: ScheduleConfig,
        send_callback: Callable[[], Awaitable[None]],
    ):
        self._config = schedule_config
        self._send_callback = send_callback
        self._scheduler = AsyncIOScheduler(timezone=schedule_config.timezone)
        self._message_index = 0

    def _jittered_interval(self) -> int:
        """Вернуть интервал в секундах с джиттером."""
        base = self._config.interval_minutes * 60
        jitter = random.randint(
            -self._config.interval_jitter_seconds,
            self._config.interval_jitter_seconds,
        )
        return max(base + jitter, 30)  # минимум 30 секунд

    async def _job(self) -> None:
        """Задача, запускаемая по расписанию."""
        if not _now_in_window(self._config):
            logger.debug("Вне окна рассылки — пропуск")
            return

        try:
            await self._send_callback()
        except Exception as e:
            logger.error("Ошибка при отправке: {}", e)

    async def start(self) -> None:
        """Запустить планировщик."""
        logger.info(
            "Запуск планировщика. Интервал: {} мин, окно: {} – {} ({})",
            self._config.interval_minutes,
            self._config.active_from,
            self._config.active_to,
            self._config.timezone,
        )

        # Первая задача — сразу, потом с интервалом + джиттер
        async def _run_loop() -> None:
            while True:
                if _now_in_window(self._config):
                    await self._job()
                else:
                    wait = _seconds_until_window_start(self._config)
                    logger.info("Вне окна рассылки. Ждём {:.0f} сек до начала окна", wait)
                    await asyncio.sleep(wait)
                    continue

                # Спим с джиттером до следующей отправки
                interval = self._jittered_interval()
                logger.debug("Следующая отправка через {} сек", interval)
                await asyncio.sleep(interval)

        self._task = asyncio.create_task(_run_loop())
        logger.info("Планировщик запущен")

    async def stop(self) -> None:
        """Остановить планировщик."""
        if hasattr(self, "_task"):
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("Планировщик остановлен")
