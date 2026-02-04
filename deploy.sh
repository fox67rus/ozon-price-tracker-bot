#!/bin/bash

# Скрипт для развертывания бота на сервере

set -e

echo "🚀 Начинаю развертывание Telegram бота для отслеживания цен Ozon..."

# Проверяем наличие .env файла
if [ ! -f .env ]; then
    echo "❌ Файл .env не найден!"
    echo "Создайте файл .env с содержимым:"
    echo "BOT_TOKEN=your_telegram_bot_token_here"
    exit 1
fi

# Создаем директорию для данных
mkdir -p data

# Останавливаем и удаляем старый контейнер (если есть)
echo "🛑 Останавливаю старый контейнер..."
docker-compose down || true

# Собираем образ
echo "🔨 Собираю Docker образ..."
docker-compose build

# Запускаем контейнер
echo "▶️  Запускаю контейнер..."
docker-compose up -d

# Показываем логи
echo "📋 Логи контейнера:"
docker-compose logs -f --tail=50
