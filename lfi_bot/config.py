import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=True)

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_ALLOWED_USER_ID = os.getenv("TELEGRAM_ALLOWED_USER_ID")
SPORTMONKS_API_TOKEN = os.getenv("SPORTMONKS_API_TOKEN")

if not TELEGRAM_BOT_TOKEN: raise ValueError("Telegram token missing from .env")
if not TELEGRAM_ALLOWED_USER_ID: raise ValueError("Telegram user ID missing from .env")
if not SPORTMONKS_API_TOKEN: raise ValueError("Sportmonks API token missing from .env")

TELEGRAM_ALLOWED_USER_ID = int(TELEGRAM_ALLOWED_USER_ID)

ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")
