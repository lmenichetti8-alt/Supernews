# Bot News Finanziario — Perplexity Pro + Telegram

Bot Python che genera automaticamente un briefing quotidiano su ETF USA, ETF Corea e Criptovalute usando **Perplexity Pro API** (ricerca web in tempo reale) e lo invia su Telegram.

---

## Setup in 4 passi

### 1. Installa le dipendenze
```bash
pip install -r requirements.txt
```

### 2. Configura le variabili d'ambiente
```bash
cp .env.example .env
```
Apri `.env` e inserisci:
- `PERPLEXITY_API_KEY` → dalla dashboard [Perplexity API](https://www.perplexity.ai/settings/api)
- `TELEGRAM_BOT_TOKEN` → da [@BotFather](https://t.me/BotFather) su Telegram
- `TELEGRAM_CHAT_ID` → ID del tuo canale/gruppo/chat (vedi nota sotto)
- `SEND_TIME` → orario invio giornaliero, es. `08:00`

**Come ottenere il CHAT_ID:**
- Aggiungi il bot al canale/gruppo, poi visita:
  `https://api.telegram.org/bot<TOKEN>/getUpdates`
- Il campo `chat.id` è il tuo TELEGRAM_CHAT_ID
- Per canali pubblici usa `@nome_canale`; per privati usa l'ID numerico (es. `-100123456789`)

### 3. Test immediato (dry-run)
```bash
python bot.py --dry-run
```
Genera il report e lo stampa a schermo senza inviarlo su Telegram.

### 4. Avvia
```bash
# Invia subito un report
python bot.py --now

# Avvia lo scheduler (gira in background, invia ogni giorno all'orario in .env)
python bot.py
```

---

## Struttura file

| File | Descrizione |
|---|---|
| `bot.py` | Entry point — scheduler + CLI |
| `config.py` | Caricamento e validazione `.env` |
| `perplexity_client.py` | Chiamata API Perplexity sonar-pro |
| `telegram_sender.py` | Invio messaggi Telegram (gestisce split 4096 char) |
| `prompts.py` | System prompt e query news |
| `requirements.txt` | Dipendenze Python |
| `.env.example` | Template variabili d'ambiente |
| `bot.log` | Log automatico delle esecuzioni |

---

## Avvio come servizio systemd (Linux)

Per tenerlo attivo in background anche dopo riavvio:

```ini
# /etc/systemd/system/news-bot.service
[Unit]
Description=Bot News Finanziario
After=network.target

[Service]
WorkingDirectory=/home/king/Ricardo
ExecStart=/usr/bin/python3 /home/king/Ricardo/bot.py
Restart=always
RestartSec=60
User=king

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable news-bot
sudo systemctl start news-bot
sudo systemctl status news-bot
```

---

## Modello Perplexity usato
`sonar-pro` — accesso web in tempo reale, qualità massima.
Costo indicativo: ~$3 per 1000 richieste (ogni report = 1 richiesta).
