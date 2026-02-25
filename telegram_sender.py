"""
Invio messaggi su Telegram.
Il formatter produce HTML diretto — il sender lo invia senza conversioni.
Fallback: plain text con tag strippati se HTML fallisce.
"""

import re
import logging
import asyncio
from telegram import Bot
from telegram.constants import ParseMode
from telegram.error import TelegramError

logger = logging.getLogger(__name__)

MAX_MSG_LEN = 4096


def _sanitize_html(text: str) -> str:
    """
    Normalizza l'HTML per Telegram:
    - <br> e <br/> → newline (Telegram non li supporta)
    - Rimuove tag non supportati lasciando il contenuto
    """
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    # Rimuovi tag non supportati da Telegram (mantieni solo b, i, code, a, s, u)
    allowed = {"b", "i", "code", "a", "s", "u", "/b", "/i", "/code", "/a", "/s", "/u"}
    def _clean_tag(m):
        tag = m.group(1).strip().split()[0].lower().lstrip("/")
        full = m.group(1).strip()
        if tag in {"b","i","code","s","u"} or full.startswith("a ") or full.startswith("/a"):
            return m.group(0)
        return ""
    text = re.sub(r"<([^>]+)>", _clean_tag, text)
    return text


def _strip_html_tags(text: str) -> str:
    """Rimuove i tag HTML per il fallback plain text."""
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return text


def _split_message(text: str, max_len: int = MAX_MSG_LEN) -> list[str]:
    """
    Divide il testo in chunk da max_len caratteri tagliando su riga vuota
    per non spezzare le schede notizie a metà.
    """
    if len(text) <= max_len:
        return [text]

    chunks, current = [], ""
    for line in text.split("\n"):
        if len(current) + len(line) + 1 > max_len:
            if current:
                chunks.append(current.rstrip())
            current = line + "\n"
        else:
            current += line + "\n"

    if current.strip():
        chunks.append(current.rstrip())
    return chunks


class TelegramSender:
    def __init__(self, bot_token: str, chat_id: str):
        self.bot     = Bot(token=bot_token)
        self.chat_id = chat_id

    async def send_report(self, report: str) -> bool:
        """
        Invia il report su Telegram come messaggi separati per sezione.
        Ogni sezione delimitata da ###SPLIT### diventa un messaggio indipendente.
        """
        # Dividi per sezione, ignora parti vuote
        sections = [s.strip() for s in report.split("###SPLIT###") if s.strip()]
        logger.info("Invio report: %d messaggi separati", len(sections))

        for i, section in enumerate(sections, 1):
            # Ogni sezione può a sua volta essere spezzata se supera 4096 char
            chunks = _split_message(_sanitize_html(section))
            success = await self._send_chunks(chunks, ParseMode.HTML)

            if not success:
                # Fallback plain text per questa sezione
                logger.warning("Sezione %d: HTML fallito — retry plain text", i)
                plain = _split_message(_strip_html_tags(section))
                await self._send_chunks(plain, parse_mode=None)

            # Pausa tra messaggi per evitare rate limit Telegram
            if i < len(sections):
                await asyncio.sleep(1)

        return True

    async def _send_chunks(self, chunks: list[str], parse_mode: str | None) -> bool:
        try:
            for i, chunk in enumerate(chunks, 1):
                await self.bot.send_message(
                    chat_id=self.chat_id,
                    text=chunk,
                    parse_mode=parse_mode,
                    disable_web_page_preview=True,
                )
                logger.info("Chunk %d/%d inviato (%s)", i, len(chunks), parse_mode or "plain")
                if i < len(chunks):
                    await asyncio.sleep(0.5)
            return True
        except TelegramError as e:
            logger.error("Errore invio (%s): %s", parse_mode or "plain", e)
            return False

    async def send_error_notification(self, error_msg: str) -> None:
        try:
            await self.bot.send_message(
                chat_id=self.chat_id,
                text=f"⚠️ <b>Bot News — Errore</b>\n\n<code>{error_msg[:500]}</code>",
                parse_mode=ParseMode.HTML,
            )
        except TelegramError:
            pass
