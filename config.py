import os
from dotenv import load_dotenv

load_dotenv()

# Токен Telegram бота
BOT_TOKEN = os.getenv('BOT_TOKEN', '')

# Настройки БД
# В Docker используем путь из переменной окружения, иначе локальный файл
DATABASE_NAME = os.getenv('DATABASE_NAME', 'price_tracker.db')

# Ограничения
MAX_PRODUCTS_PER_USER = 5
MIN_CHECK_INTERVAL_HOURS = 1
MAX_CHECK_INTERVAL_HOURS = 24

# Настройки парсера Ozon
OZON_SEARCH_URL = 'https://www.ozon.ru/search'
OZON_PRODUCT_URL = 'https://www.ozon.ru/product'
USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
