"""
Client Perplexity Pro API — architettura a due fasi:
  FASE 1: 3 chiamate di ricerca parallele (una per area), output JSON
  FASE 2: 1 chiamata di formattazione sui dati raccolti

Fix applicati:
  - FORMAT_MODEL usa "sonar" (no web, più veloce e economico)
  - Timeout su tutte le chiamate API
  - Retry automatico (3 tentativi, backoff esponenziale) sulle ricerche
  - JSON parsing robusto con fallback regex
  - Quality check: ritorna flag se notizie totali < MIN_NEWS
"""

import json
import logging
import asyncio
import re
from openai import AsyncOpenAI, APIError, APITimeoutError
from prompts import (
    SEARCH_SYSTEM, FORMAT_SYSTEM,
    QUERY_USA, QUERY_KOREA, QUERY_CRYPTO,
    build_format_query,
)

logger = logging.getLogger(__name__)

SEARCH_MODEL  = "sonar-pro"  # ricerca web real-time
FORMAT_MODEL  = "sonar"      # solo formattazione: no web, 3x più economico e deterministico

API_TIMEOUT   = 45           # secondi prima di considerare la chiamata persa
MAX_RETRIES   = 3            # tentativi per ogni ricerca
MIN_NEWS      = 2            # minimo notizie totali per inviare il report


class LowQualityReportError(Exception):
    """Sollevata quando le notizie trovate sono troppo poche per giustificare un report."""
    pass


class PerplexityClient:
    def __init__(self, api_key: str):
        self.client = AsyncOpenAI(
            api_key=api_key,
            base_url="https://api.perplexity.ai",
            timeout=API_TIMEOUT,
        )

    @staticmethod
    def _extract_json(raw: str) -> dict:
        """
        Estrae il JSON dalla risposta in modo robusto.
        Gestisce: backtick wrapper, testo prima/dopo il JSON, formato non standard.
        """
        # 1. Rimuovi wrapper backtick
        raw = re.sub(r"^```(?:json)?\s*", "", raw.strip())
        raw = re.sub(r"\s*```$", "", raw.strip())

        # 2. Prova il parse diretto
        try:
            return json.loads(raw.strip())
        except json.JSONDecodeError:
            pass

        # 3. Fallback: cerca il primo oggetto JSON valido nella risposta
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass

        raise json.JSONDecodeError("Nessun JSON valido trovato", raw, 0)

    async def _search(self, area_name: str, query: str) -> dict:
        """
        Chiamata di ricerca per una singola area con retry automatico.
        Ritorna il JSON parsato oppure struttura vuota in caso di errore persistente.
        """
        last_error = None

        for attempt in range(1, MAX_RETRIES + 1):
            try:
                logger.info("Ricerca %s (tentativo %d/%d)", area_name, attempt, MAX_RETRIES)
                response = await self.client.chat.completions.create(
                    model=SEARCH_MODEL,
                    messages=[
                        {"role": "system", "content": SEARCH_SYSTEM},
                        {"role": "user",   "content": query},
                    ],
                    temperature=0.1,
                    max_tokens=1500,
                )
                raw = response.choices[0].message.content

                data = self._extract_json(raw)
                n    = len(data.get("notizie", []))
                note = data.get("note_ricerca", "")
                logger.info("%s — %d notizie trovate%s", area_name, n, f" | {note}" if note else "")
                return data

            except json.JSONDecodeError as e:
                logger.warning("%s — JSON non parsabile al tentativo %d: %s", area_name, attempt, e)
                last_error = e
                # Non ha senso riprovare un errore di parsing — esci subito
                break

            except APITimeoutError:
                logger.warning("%s — Timeout API al tentativo %d", area_name, attempt)
                last_error = APITimeoutError("Timeout")

            except APIError as e:
                logger.warning("%s — Errore API al tentativo %d: %s", area_name, attempt, e)
                last_error = e

            # Backoff esponenziale prima del prossimo tentativo
            if attempt < MAX_RETRIES:
                wait = 2 ** attempt
                logger.info("%s — Attendo %ds prima del retry...", area_name, wait)
                await asyncio.sleep(wait)

        logger.error("%s — Fallita dopo %d tentativi: %s", area_name, MAX_RETRIES, last_error)
        return {
            "area": area_name,
            "notizie": [],
            "note_ricerca": f"Errore dopo {MAX_RETRIES} tentativi: {last_error}",
        }

    @staticmethod
    def _strip_code_fences(text: str) -> str:
        """Rimuove wrapper ```html ... ``` o ``` ... ``` che il modello aggiunge erroneamente."""
        text = text.strip()
        if text.startswith("```"):
            # Rimuovi prima riga (```html o ```)
            text = re.sub(r"^```[a-z]*\n?", "", text)
            # Rimuovi chiusura ```
            text = re.sub(r"\n?```$", "", text.strip())
        return text.strip()

    async def _format(self, raw_data: str) -> str:
        """
        Chiamata di formattazione: trasforma il JSON in testo Telegram HTML.
        Usa sonar (senza web) per evitare che aggiunga dati non verificati.
        """
        logger.info("Formattazione in corso (model: %s)...", FORMAT_MODEL)
        response = await self.client.chat.completions.create(
            model=FORMAT_MODEL,
            messages=[
                {"role": "system", "content": FORMAT_SYSTEM},
                {"role": "user",   "content": build_format_query(raw_data)},
            ],
            temperature=0.1,
            max_tokens=3000,
        )
        raw = response.choices[0].message.content
        return self._strip_code_fences(raw)

    async def fetch_news_report(self) -> str:
        """
        Pipeline completa:
          1. 3 ricerche parallele con retry
          2. Quality check: minimo MIN_NEWS notizie totali
          3. Formattazione con sonar (no web)
        """
        # FASE 1 — ricerche parallele
        logger.info("=== FASE 1: ricerche parallele ===")
        results = await asyncio.gather(
            self._search("ETF_USA",   QUERY_USA),
            self._search("ETF_KOREA", QUERY_KOREA),
            self._search("CRYPTO",    QUERY_CRYPTO),
        )

        # Riepilogo e quality check
        total_news = sum(len(r.get("notizie", [])) for r in results)
        for r in results:
            area = r.get("area", "?")
            n    = len(r.get("notizie", []))
            note = r.get("note_ricerca", "")
            logger.info("  %-12s → %d notizie%s", area, n, f" | {note}" if note else "")

        if total_news < MIN_NEWS:
            raise LowQualityReportError(
                f"Solo {total_news} notizie trovate (minimo {MIN_NEWS}). "
                "Report non inviato per evitare contenuto inutile."
            )

        # FASE 2 — formattazione
        logger.info("=== FASE 2: formattazione (%d notizie totali) ===", total_news)
        raw_json = json.dumps(results, ensure_ascii=False, indent=2)
        report   = await self._format(raw_json)

        logger.info("Report finale: %d caratteri", len(report))
        return report
