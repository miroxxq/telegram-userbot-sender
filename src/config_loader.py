"""
Загрузка и валидация конфигурации.

Приоритет источников:
  1. Переменные окружения (TG_*) — для Railway / Docker
  2. config/config.yaml — для локального запуска

Если есть хотя бы одна переменная TG_PHONE — считается, что
конфиг идёт через окружение, и YAML не нужен.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

import yaml
from loguru import logger


# ── Data-классы конфигурации ──────────────────────────────────

@dataclass
class AccountConfig:
    phone: str
    api_id: int
    api_hash: str
    session_name: str = "userbot_session"


@dataclass
class MessageConfig:
    text: str


@dataclass
class ScheduleConfig:
    interval_minutes: int = 2
    active_from: str = "08:00"
    active_to: str = "00:00"
    timezone: str = "Europe/Moscow"
    delay_between_chats_min: int = 3
    delay_between_chats_max: int = 8
    interval_jitter_seconds: int = 30


@dataclass
class AppConfig:
    account: AccountConfig
    messages: List[MessageConfig] = field(default_factory=list)
    chats: List[str] = field(default_factory=list)
    schedule: ScheduleConfig = field(default_factory=ScheduleConfig)


# ── Валидация ─────────────────────────────────────────────────

_TIME_RE = re.compile(r"^\d{2}:\d{2}$")


def _validate_time(value: str, field_name: str) -> str:
    if not _TIME_RE.match(value):
        raise ValueError(f"{field_name} должно быть в формате HH:MM, получено: {value!r}")
    hours, minutes = int(value[:2]), int(value[3:])
    if hours > 23 or minutes > 59:
        raise ValueError(f"{field_name} содержит некорректное время: {value!r}")
    return value


def _validate_phone(phone: str) -> str:
    if not re.match(r"^\+\d{7,15}$", phone):
        raise ValueError(
            f"Номер телефона должен быть в формате +XXXXXXXXXXX, получено: {phone!r}"
        )
    return phone


# ── Загрузка ──────────────────────────────────────────────────

def _load_from_env() -> AppConfig | None:
    """
    Попробовать загрузить конфиг из переменных окружения.

    Переменные:
      TG_PHONE           — номер телефона (обязательный триггер)
      TG_API_ID          — api_id
      TG_API_HASH        — api_hash
      TG_SESSION_NAME    — имя сессии (по умолчанию userbot_session)
      TG_MESSAGES        — сообщения через ;;  (напр: "Привет;;Как дела")
      TG_CHATS           — чаты через ;;  (напр: "@chan1;;https://t.me/chan2;;-100123")
      TG_INTERVAL_MIN    — интервал в минутах
      TG_ACTIVE_FROM     — начало окна (HH:MM)
      TG_ACTIVE_TO       — конец окна (HH:MM)
      TG_TIMEZONE        — таймзона
      TG_DELAY_MIN       — мин. задержка между чатами (сек)
      TG_DELAY_MAX       — макс. задержка между чатами (сек)
      TG_JITTER          — джиттер интервала (сек)
    """
    phone = os.environ.get("TG_PHONE", "").strip()
    if not phone:
        return None  # Окружение не настроено — используем YAML

    logger.info("Загрузка конфигурации из переменных окружения")

    api_id = os.environ.get("TG_API_ID", "")
    api_hash = os.environ.get("TG_API_HASH", "")
    if not api_id or not api_hash:
        raise ValueError("TG_API_ID и TG_API_HASH обязательны при использовании TG_PHONE")

    session_name = os.environ.get("TG_SESSION_NAME", "userbot_session")

    # Если указан путь с / — используем как есть (для Railway Volume: /data/session)
    # Иначе — просто имя файла
    account = AccountConfig(
        phone=_validate_phone(phone),
        api_id=int(api_id),
        api_hash=api_hash,
        session_name=session_name,
    )

    # Сообщения
    msgs_str = os.environ.get("TG_MESSAGES", "")
    if msgs_str:
        messages = [MessageConfig(text=t.strip()) for t in msgs_str.split(";;") if t.strip()]
    else:
        raise ValueError("TG_MESSAGES обязательно (разделяйте сообщения через ;;)")

    # Чаты
    chats_str = os.environ.get("TG_CHATS", "")
    if chats_str:
        chats = [c.strip() for c in chats_str.split(";;") if c.strip()]
    else:
        raise ValueError("TG_CHATS обязательно (разделяйте чаты через ;;)")

    # Расписание
    schedule = ScheduleConfig(
        interval_minutes=int(os.environ.get("TG_INTERVAL_MIN", "2")),
        active_from=_validate_time(os.environ.get("TG_ACTIVE_FROM", "08:00"), "active_from"),
        active_to=_validate_time(os.environ.get("TG_ACTIVE_TO", "00:00"), "active_to"),
        timezone=os.environ.get("TG_TIMEZONE", "Europe/Moscow"),
        delay_between_chats_min=int(os.environ.get("TG_DELAY_MIN", "3")),
        delay_between_chats_max=int(os.environ.get("TG_DELAY_MAX", "8")),
        interval_jitter_seconds=int(os.environ.get("TG_JITTER", "30")),
    )

    return AppConfig(account=account, messages=messages, chats=chats, schedule=schedule)


def load_config(config_path: str | Path = "config/config.yaml") -> AppConfig:
    """Загрузить, распарсить и провалидировать конфиг."""

    # Приоритет 1: переменные окружения
    env_config = _load_from_env()
    if env_config is not None:
        logger.info("Конфигурация из окружения: телефон={}, чатов={}, сообщений={}",
                    env_config.account.phone, len(env_config.chats), len(env_config.messages))
        return env_config

    # Приоритет 2: YAML-файл
    config_path = Path(config_path)

    if not config_path.exists():
        raise FileNotFoundError(
            f"Конфиг не найден: {config_path}. "
            "Укажите настройки через переменные окружения (TG_*) или создайте config.yaml"
        )

    logger.info("Загрузка конфигурации из {}", config_path)

    with open(config_path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f)

    if not raw:
        raise ValueError("Конфиг пуст")

    # ── Account ──
    acc_raw = raw.get("account", {})
    account = AccountConfig(
        phone=_validate_phone(acc_raw["phone"]),
        api_id=int(acc_raw["api_id"]),
        api_hash=str(acc_raw["api_hash"]),
        session_name=acc_raw.get("session_name", "userbot_session"),
    )

    # ── Messages ──
    msg_raw = raw.get("messages", [])
    if not msg_raw:
        raise ValueError("В конфиге должен быть хотя бы один message с полем text")
    messages = [MessageConfig(text=m["text"]) for m in msg_raw]

    # ── Chats ──
    chats = raw.get("chats", [])
    if not chats:
        raise ValueError("В конфиге должен быть хотя бы один chat")

    # ── Schedule ──
    sch_raw = raw.get("schedule", {})
    schedule = ScheduleConfig(
        interval_minutes=int(sch_raw.get("interval_minutes", 2)),
        active_from=_validate_time(sch_raw.get("active_from", "08:00"), "active_from"),
        active_to=_validate_time(sch_raw.get("active_to", "00:00"), "active_to"),
        timezone=sch_raw.get("timezone", "Europe/Moscow"),
        delay_between_chats_min=int(sch_raw.get("delay_between_chats_min", 3)),
        delay_between_chats_max=int(sch_raw.get("delay_between_chats_max", 8)),
        interval_jitter_seconds=int(sch_raw.get("interval_jitter_seconds", 30)),
    )

    if schedule.interval_minutes < 1:
        raise ValueError("interval_minutes должен быть >= 1")

    if schedule.delay_between_chats_min >= schedule.delay_between_chats_max:
        raise ValueError("delay_between_chats_min должен быть < delay_between_chats_max")

    config = AppConfig(
        account=account,
        messages=messages,
        chats=chats,
        schedule=schedule,
    )

    logger.info("Конфигурация загружена: телефон={}, чатов={}, сообщений={}",
                account.phone, len(chats), len(messages))
    return config
