"""
Bot news finanziario — Entry point principale.

Uso:
  python bot.py            → avvia scheduler giornaliero
  python bot.py --now      → genera e invia subito
  python bot.py --dry-run  → genera e stampa, non invia

Fix applicati:
  - Log rotation (max 5MB × 3 file)
  - require_telegram corretto per --now
  - Import datetime rimosso (inutilizzato)
  - Quality gate: LowQualityReportError gestita esplicitamente
"""

import asyncio
import logging
import logging.handlers
import argparse
import sys

import pytz
import schedule
import time

from config import load_config
from perplexity_client import PerplexityClient, LowQualityReportError
from telegram_sender import TelegramSender


# ── Logging con rotazione ────────────────────────────────────────────────────
def _setup_logging():
    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s — %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    root = logging.getLogger()
    root.setLevel(logging.INFO)

    # Console
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    root.addHandler(sh)

    # File con rotazione: max 5 MB, mantieni 3 backup
    fh = logging.handlers.RotatingFileHandler(
        "bot.log", maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    fh.setFormatter(fmt)
    root.addHandler(fh)


_setup_logging()
logger = logging.getLogger("bot")


# ── Core job ─────────────────────────────────────────────────────────────────
async def run_report(cfg, dry_run: bool = False) -> None:
    logger.info("=== Avvio generazione report ===")

    perplexity = PerplexityClient(api_key=cfg.perplexity_api_key)
    telegram   = TelegramSender(
        bot_token=cfg.telegram_bot_token,
        chat_id=cfg.telegram_chat_id,
    )

    try:
        report = await perplexity.fetch_news_report()

    except LowQualityReportError as e:
        logger.warning("Quality gate: %s", e)
        if not dry_run:
            await telegram.send_error_notification(
                f"Notizie insufficienti oggi — report non inviato.\n{e}"
            )
        return

    except Exception as e:
        logger.error("Errore Perplexity API: %s", e)
        if not dry_run:
            await telegram.send_error_notification(f"Errore API: {e}")
        return

    if dry_run:
        print("\n" + "=" * 60)
        print("DRY RUN — Report generato (non inviato su Telegram):")
        print("=" * 60)
        print(report)
        print("=" * 60 + "\n")
        return

    success = await telegram.send_report(report)
    if success:
        logger.info("Report inviato con successo su Telegram.")
    else:
        logger.error("Invio Telegram fallito dopo tutti i tentativi.")


def schedule_job(cfg) -> None:
    asyncio.run(run_report(cfg))


# ── CLI ───────────────────────────────────────────────────────────────────────
def parse_args():
    parser = argparse.ArgumentParser(description="Bot news finanziario — Perplexity + Telegram")
    parser.add_argument("--now",     action="store_true", help="Genera e invia subito")
    parser.add_argument("--dry-run", action="store_true", help="Genera e stampa, non invia")
    return parser.parse_args()


# ── Main ─────────────────────────────────────────────────────────────────────
def main():
    args = parse_args()

    # dry-run: non servono credenziali Telegram
    # --now e scheduler: Telegram obbligatorio
    cfg = load_config(require_telegram=not args.dry_run)

    if args.now or args.dry_run:
        asyncio.run(run_report(cfg, dry_run=args.dry_run))
        return

    # Scheduler
    send_time = cfg.send_time
    tz        = pytz.timezone("Europe/Rome")
    logger.info("Scheduler avviato — invio alle %s (Europe/Rome)", send_time)

    schedule.every().day.at(send_time, tz).do(schedule_job, cfg=cfg)

    next_run = schedule.next_run()
    if next_run:
        logger.info("Prossima esecuzione: %s", next_run)

    while True:
        schedule.run_pending()
        time.sleep(30)


if __name__ == "__main__":
    main()
