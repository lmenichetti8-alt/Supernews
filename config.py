"""
Caricamento e validazione configurazione da .env
"""

import os
import logging
from dataclasses import dataclass
from dotenv import load_dotenv

logger = logging.getLogger(__name__)


@dataclass
class Config:
    perplexity_api_key: str
    telegram_bot_token: str
    telegram_chat_id: str
    send_time: str  # formato "HH:MM"


def load_config(require_telegram: bool = True) -> Config:
    load_dotenv()

    errors = []

    perplexity_api_key = os.getenv("PERPLEXITY_API_KEY", "").strip()
    if not perplexity_api_key:
        errors.append("PERPLEXITY_API_KEY mancante in .env")

    telegram_bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    telegram_chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()

    if require_telegram:
        if not telegram_bot_token:
            errors.append("TELEGRAM_BOT_TOKEN mancante in .env")
        if not telegram_chat_id:
            errors.append("TELEGRAM_CHAT_ID mancante in .env")
    else:
        if not telegram_bot_token:
            logger.warning("TELEGRAM_BOT_TOKEN non impostato (dry-run: ignorato)")
        if not telegram_chat_id:
            logger.warning("TELEGRAM_CHAT_ID non impostato (dry-run: ignorato)")

    send_time = os.getenv("SEND_TIME", "08:00").strip()
    try:
        h, m = send_time.split(":")
        assert 0 <= int(h) <= 23 and 0 <= int(m) <= 59
    except Exception:
        errors.append(f"SEND_TIME '{send_time}' non valido — usa formato HH:MM (es. 08:00)")

    if errors:
        for err in errors:
            logger.error("Config: %s", err)
        raise ValueError("Configurazione incompleta:\n" + "\n".join(errors))

    logger.info("Configurazione caricata — invio giornaliero alle %s", send_time)

    return Config(
        perplexity_api_key=perplexity_api_key,
        telegram_bot_token=telegram_bot_token,
        telegram_chat_id=telegram_chat_id,
        send_time=send_time,
    )
