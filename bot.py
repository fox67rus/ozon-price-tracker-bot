import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    ConversationHandler,
    filters
)
from database import Database
from ozon_parser import OzonParser
from models import TrackedProduct
from config import (
    BOT_TOKEN,
    MAX_PRODUCTS_PER_USER,
    MIN_CHECK_INTERVAL_HOURS,
    MAX_CHECK_INTERVAL_HOURS
)
from scheduler import PriceScheduler

# Настройка логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Состояния для ConversationHandler
SEARCHING, SELECTING_PRODUCT, SETTING_TARGET_PRICE, SETTING_INTERVAL = range(4)

# Глобальные переменные
db = Database()
parser = OzonParser()
scheduler = None


def send_notification(bot_instance, user_id: int, product: TrackedProduct, old_price: float, new_price: float):
    """Отправка уведомления о снижении цены"""
    try:
        message = (
            f"🎉 Цена снизилась!\n\n"
            f"📦 Товар: {product.product_name}\n"
            f"💰 Старая цена: {old_price:.2f} ₽\n"
            f"💰 Новая цена: {new_price:.2f} ₽\n"
            f"🎯 Целевая цена: {product.target_price:.2f} ₽\n"
            f"📉 Снижение: {old_price - new_price:.2f} ₽ ({(old_price - new_price) / old_price * 100:.1f}%)\n\n"
            f"🔗 [Перейти к товару]({product.product_url})"
        )
        
        bot_instance.send_message(
            chat_id=user_id,
            text=message,
            parse_mode='Markdown',
            disable_web_page_preview=False
        )
    except Exception as e:
        logger.error(f"Ошибка при отправке уведомления: {e}")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /start"""
    user = update.effective_user
    db.add_user(user.id, user.username)
    
    welcome_text = (
        f"Привет, {user.first_name}! 👋\n\n"
        "Я бот для отслеживания цен на товары Ozon.\n\n"
        "📋 Доступные команды:\n"
        "/add_product - Добавить товар для отслеживания\n"
        "/my_products - Мои отслеживаемые товары\n"
        "/help - Справка\n\n"
        f"Вы можете отслеживать до {MAX_PRODUCTS_PER_USER} товаров одновременно."
    )
    
    await update.message.reply_text(welcome_text)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /help"""
    help_text = (
        "📖 Справка по использованию бота\n\n"
        "🔍 Добавление товара:\n"
        "1. Используйте /add_product\n"
        "2. Введите название товара для поиска\n"
        "3. Выберите товар из списка\n"
        "4. Укажите целевую цену (при которой хотите получить уведомление)\n"
        "5. Укажите интервал проверки (1-24 часа)\n\n"
        "📊 Управление товарами:\n"
        "/my_products - Просмотр всех отслеживаемых товаров\n"
        "Вы можете удалить товар через меню\n\n"
        "⚙️ Настройки:\n"
        f"• Максимум товаров: {MAX_PRODUCTS_PER_USER}\n"
        f"• Интервал проверки: {MIN_CHECK_INTERVAL_HOURS}-{MAX_CHECK_INTERVAL_HOURS} часов\n\n"
        "🔔 Уведомления:\n"
        "Вы получите уведомление, когда цена товара снизится до указанной целевой цены или ниже."
    )
    
    await update.message.reply_text(help_text)


async def add_product_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Начало процесса добавления товара"""
    user_id = update.effective_user.id
    
    # Проверка лимита товаров
    if not db.can_add_product(user_id):
        await update.message.reply_text(
            f"❌ Достигнут лимит отслеживаемых товаров ({MAX_PRODUCTS_PER_USER}).\n"
            "Удалите один из товаров через /my_products, чтобы добавить новый."
        )
        return ConversationHandler.END
    
    await update.message.reply_text(
        "🔍 Введите название товара для поиска на Ozon:"
    )
    return SEARCHING


async def search_products(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Поиск товаров по запросу"""
    query = update.message.text
    user_id = update.effective_user.id
    
    logger.info(f"Пользователь {user_id} ищет товары по запросу: '{query}'")
    
    if not query or len(query) < 3:
        await update.message.reply_text("❌ Запрос слишком короткий. Введите минимум 3 символа.")
        return SEARCHING
    
    await update.message.reply_text("🔍 Ищу товары...")
    
    # Поиск товаров
    try:
        products = await parser.search_products(query, limit=10)
        logger.info(f"Парсер вернул {len(products)} товаров для запроса '{query}'")
    except Exception as e:
        logger.error(f"Исключение при поиске товаров: {e}", exc_info=True)
        products = []
    
    if not products:
        logger.warning(f"Товары не найдены для запроса '{query}' от пользователя {user_id}")
        await update.message.reply_text(
            "❌ Товары не найдены. Попробуйте другой запрос:"
        )
        return SEARCHING
    
    # Сохраняем результаты в контексте
    context.user_data['search_results'] = products
    
    # Создаем inline-клавиатуру с результатами
    keyboard = []
    for i, product in enumerate(products[:5]):  # Показываем первые 5
        price_text = f"{product['price']:.2f} ₽" if product.get('price') else "Цена не указана"
        button_text = f"{product['name'][:40]} - {price_text}"
        keyboard.append([InlineKeyboardButton(
            button_text,
            callback_data=f"select_product_{i}"
        )])
    
    keyboard.append([InlineKeyboardButton("❌ Отмена", callback_data="cancel")])
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    message_text = "📦 Найденные товары:\n\n"
    for i, product in enumerate(products[:5]):
        price_text = f"{product['price']:.2f} ₽" if product.get('price') else "Цена не указана"
        message_text += f"{i+1}. {product['name'][:50]}\n   💰 {price_text}\n\n"
    
    await update.message.reply_text(message_text, reply_markup=reply_markup)
    return SELECTING_PRODUCT


async def select_product(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка выбора товара"""
    query = update.callback_query
    await query.answer()
    
    if query.data == "cancel":
        await query.edit_message_text("❌ Добавление товара отменено.")
        return ConversationHandler.END
    
    if query.data.startswith("select_product_"):
        product_index = int(query.data.split("_")[-1])
        products = context.user_data.get('search_results', [])
        
        if product_index >= len(products):
            await query.edit_message_text("❌ Ошибка: товар не найден.")
            return ConversationHandler.END
        
        selected_product = products[product_index]
        context.user_data['selected_product'] = selected_product
        
        current_price = selected_product.get('price', 0)
        if current_price == 0:
            # Пытаемся получить цену напрямую
            price = await parser.get_product_price(selected_product['url'])
            if price:
                current_price = price
                selected_product['price'] = price
        
        await query.edit_message_text(
            f"✅ Выбран товар: {selected_product['name']}\n"
            f"💰 Текущая цена: {current_price:.2f} ₽\n\n"
            f"💵 Введите целевую цену (при которой хотите получить уведомление):"
        )
        return SETTING_TARGET_PRICE
    
    return SELECTING_PRODUCT


async def set_target_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Установка целевой цены"""
    try:
        target_price = float(update.message.text.replace(',', '.'))
        
        if target_price <= 0:
            await update.message.reply_text("❌ Цена должна быть больше 0. Введите корректное значение:")
            return SETTING_TARGET_PRICE
        
        selected_product = context.user_data.get('selected_product')
        if not selected_product:
            await update.message.reply_text("❌ Ошибка: товар не найден. Начните заново с /add_product")
            return ConversationHandler.END
        
        current_price = selected_product.get('price', 0)
        if target_price >= current_price:
            await update.message.reply_text(
                f"⚠️ Целевая цена ({target_price:.2f} ₽) должна быть меньше текущей ({current_price:.2f} ₽).\n"
                "Введите целевую цену еще раз:"
            )
            return SETTING_TARGET_PRICE
        
        context.user_data['target_price'] = target_price
        
        await update.message.reply_text(
            f"✅ Целевая цена установлена: {target_price:.2f} ₽\n\n"
            f"⏰ Введите интервал проверки в часах ({MIN_CHECK_INTERVAL_HOURS}-{MAX_CHECK_INTERVAL_HOURS}):"
        )
        return SETTING_INTERVAL
        
    except ValueError:
        await update.message.reply_text("❌ Неверный формат цены. Введите число:")
        return SETTING_TARGET_PRICE


async def set_interval(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Установка интервала проверки"""
    try:
        interval = int(update.message.text)
        
        if interval < MIN_CHECK_INTERVAL_HOURS or interval > MAX_CHECK_INTERVAL_HOURS:
            await update.message.reply_text(
                f"❌ Интервал должен быть от {MIN_CHECK_INTERVAL_HOURS} до {MAX_CHECK_INTERVAL_HOURS} часов. "
                "Введите корректное значение:"
            )
            return SETTING_INTERVAL
        
        selected_product = context.user_data.get('selected_product')
        target_price = context.user_data.get('target_price')
        
        if not selected_product or not target_price:
            await update.message.reply_text("❌ Ошибка: данные не найдены. Начните заново с /add_product")
            return ConversationHandler.END
        
        # Получаем полную информацию о товаре, если нужно
        product_info = await parser.get_product_info(selected_product['url'])
        if product_info:
            product_name = product_info['name']
            current_price = product_info['price']
            image_url = product_info.get('image_url', '')
        else:
            product_name = selected_product['name']
            current_price = selected_product.get('price', 0)
            image_url = selected_product.get('image_url', '')
        
        # Создаем объект товара
        new_product = TrackedProduct(
            id=None,
            user_id=update.effective_user.id,
            product_name=product_name,
            product_url=selected_product['url'],
            current_price=current_price,
            target_price=target_price,
            check_interval_hours=interval,
            product_image_url=image_url
        )
        
        # Сохраняем в БД
        try:
            product_id = db.add_product(new_product)
            await update.message.reply_text(
                f"✅ Товар успешно добавлен!\n\n"
                f"📦 {product_name}\n"
                f"💰 Текущая цена: {current_price:.2f} ₽\n"
                f"🎯 Целевая цена: {target_price:.2f} ₽\n"
                f"⏰ Интервал проверки: {interval} ч.\n\n"
                f"Вы получите уведомление, когда цена снизится до {target_price:.2f} ₽ или ниже."
            )
        except ValueError as e:
            await update.message.reply_text(f"❌ {str(e)}")
        
        # Очищаем данные
        context.user_data.clear()
        return ConversationHandler.END
        
    except ValueError:
        await update.message.reply_text("❌ Неверный формат. Введите число от 1 до 24:")
        return SETTING_INTERVAL


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Отмена операции"""
    context.user_data.clear()
    await update.message.reply_text("❌ Операция отменена.")
    return ConversationHandler.END


async def my_products(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Просмотр отслеживаемых товаров пользователя"""
    user_id = update.effective_user.id
    products = db.get_user_products(user_id)
    
    if not products:
        await update.message.reply_text(
            "📭 У вас пока нет отслеживаемых товаров.\n"
            "Используйте /add_product для добавления."
        )
        return
    
    message_text = f"📦 Ваши отслеживаемые товары ({len(products)}/{MAX_PRODUCTS_PER_USER}):\n\n"
    
    keyboard = []
    for product in products:
        status = "✅" if product.current_price <= product.target_price else "⏳"
        message_text += (
            f"{status} {product.product_name[:50]}\n"
            f"   💰 Текущая: {product.current_price:.2f} ₽\n"
            f"   🎯 Целевая: {product.target_price:.2f} ₽\n"
            f"   ⏰ Проверка: каждые {product.check_interval_hours} ч.\n\n"
        )
        
        keyboard.append([InlineKeyboardButton(
            f"🗑️ Удалить: {product.product_name[:30]}",
            callback_data=f"remove_{product.id}"
        )])
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(message_text, reply_markup=reply_markup)


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка callback-запросов"""
    query = update.callback_query
    await query.answer()
    
    if query.data.startswith("remove_"):
        product_id = int(query.data.split("_")[1])
        user_id = update.effective_user.id
        
        if db.remove_product(product_id, user_id):
            await query.edit_message_text("✅ Товар успешно удален!")
        else:
            await query.edit_message_text("❌ Ошибка при удалении товара.")


def main():
    """Запуск бота"""
    if not BOT_TOKEN:
        logger.error("BOT_TOKEN не установлен! Создайте файл .env и добавьте BOT_TOKEN=your_token")
        return
    
    # Создаем приложение
    application = Application.builder().token(BOT_TOKEN).build()
    
    # Обработчик команды /start
    application.add_handler(CommandHandler("start", start))
    
    # Обработчик команды /help
    application.add_handler(CommandHandler("help", help_command))
    
    # Обработчик команды /my_products
    application.add_handler(CommandHandler("my_products", my_products))
    
    # ConversationHandler для добавления товара
    add_product_handler = ConversationHandler(
        entry_points=[CommandHandler("add_product", add_product_start)],
        states={
            SEARCHING: [MessageHandler(filters.TEXT & ~filters.COMMAND, search_products)],
            SELECTING_PRODUCT: [CallbackQueryHandler(select_product)],
            SETTING_TARGET_PRICE: [MessageHandler(filters.TEXT & ~filters.COMMAND, set_target_price)],
            SETTING_INTERVAL: [MessageHandler(filters.TEXT & ~filters.COMMAND, set_interval)],
        },
        fallbacks=[CommandHandler("cancel", cancel), MessageHandler(filters.COMMAND, cancel)],
    )
    application.add_handler(add_product_handler)
    
    # Обработчик callback-запросов
    application.add_handler(CallbackQueryHandler(handle_callback))
    
    # Запускаем планировщик
    global scheduler
    scheduler = PriceScheduler(bot_instance=application.bot)
    scheduler.start()
    
    # Запускаем бота
    logger.info("Бот запущен...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == '__main__':
    main()
