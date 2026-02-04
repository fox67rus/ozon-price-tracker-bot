import unittest
from unittest.mock import Mock, patch, AsyncMock, MagicMock
from telegram import Update, Message, User, CallbackQuery, Chat
from telegram.ext import ContextTypes
from bot import (
    send_notification,
    start,
    help_command,
    add_product_start,
    search_products,
    select_product,
    set_target_price,
    set_interval,
    my_products,
    handle_callback,
    SEARCHING,
    SELECTING_PRODUCT,
    SETTING_TARGET_PRICE,
    SETTING_INTERVAL
)
from models import TrackedProduct
from config import MAX_PRODUCTS_PER_USER, MIN_CHECK_INTERVAL_HOURS, MAX_CHECK_INTERVAL_HOURS


class TestBotHandlers(unittest.IsolatedAsyncioTestCase):
    """Тесты для обработчиков бота"""
    
    def setUp(self):
        """Создание моков для каждого теста"""
        self.mock_user = Mock(spec=User)
        self.mock_user.id = 12345
        self.mock_user.username = "test_user"
        self.mock_user.first_name = "Test"
        
        self.mock_chat = Mock(spec=Chat)
        self.mock_chat.id = 12345
        
        self.mock_message = Mock(spec=Message)
        self.mock_message.text = "/start"
        self.mock_message.reply_text = AsyncMock()
        self.mock_message.chat = self.mock_chat
        self.mock_message.from_user = self.mock_user
        
        self.mock_update = Mock(spec=Update)
        self.mock_update.effective_user = self.mock_user
        self.mock_update.message = self.mock_message
        
        self.mock_context = Mock(spec=ContextTypes.DEFAULT_TYPE)
        self.mock_context.user_data = {}
    
    @patch('bot.db')
    async def test_start(self, mock_db):
        """Тест обработчика команды /start"""
        mock_db.add_user = Mock()
        
        await start(self.mock_update, self.mock_context)
        
        # Проверяем, что пользователь был добавлен
        mock_db.add_user.assert_called_once_with(12345, "test_user")
        
        # Проверяем, что было отправлено сообщение
        self.mock_message.reply_text.assert_called_once()
        call_args = self.mock_message.reply_text.call_args[0][0]
        self.assertIn("Привет", call_args)
        # В приветствии используется first_name, а не username
        self.assertIn("Test", call_args or "")
    
    async def test_help_command(self):
        """Тест обработчика команды /help"""
        await help_command(self.mock_update, self.mock_context)
        
        self.mock_message.reply_text.assert_called_once()
        call_args = self.mock_message.reply_text.call_args[0][0]
        self.assertIn("Справка", call_args)
        self.assertIn("Добавление товара", call_args)
    
    @patch('bot.db')
    async def test_add_product_start_success(self, mock_db):
        """Тест начала добавления товара (успешный случай)"""
        mock_db.can_add_product.return_value = True
        
        result = await add_product_start(self.mock_update, self.mock_context)
        
        self.assertEqual(result, SEARCHING)
        mock_db.can_add_product.assert_called_once_with(12345)
        self.mock_message.reply_text.assert_called_once()
    
    @patch('bot.db')
    async def test_add_product_start_limit_reached(self, mock_db):
        """Тест начала добавления товара (лимит достигнут)"""
        mock_db.can_add_product.return_value = False
        
        result = await add_product_start(self.mock_update, self.mock_context)
        
        self.assertEqual(result, -1)  # ConversationHandler.END
        self.mock_message.reply_text.assert_called_once()
        call_args = self.mock_message.reply_text.call_args[0][0]
        self.assertIn("лимит", call_args.lower())
    
    @patch('bot.parser')
    async def test_search_products_success(self, mock_parser):
        """Тест поиска товаров (успешный случай)"""
        self.mock_message.text = "телефон"
        
        mock_products = [
            {"name": "Product 1", "url": "https://ozon.ru/product/1", "price": 1000.0},
            {"name": "Product 2", "url": "https://ozon.ru/product/2", "price": 2000.0},
        ]
        mock_parser.search_products.return_value = mock_products
        
        result = await search_products(self.mock_update, self.mock_context)
        
        self.assertEqual(result, SELECTING_PRODUCT)
        self.assertIn('search_results', self.mock_context.user_data)
        self.mock_message.reply_text.assert_called()
    
    @patch('bot.parser')
    async def test_search_products_short_query(self, mock_parser):
        """Тест поиска товаров (слишком короткий запрос)"""
        self.mock_message.text = "ab"
        
        result = await search_products(self.mock_update, self.mock_context)
        
        self.assertEqual(result, SEARCHING)
        self.mock_message.reply_text.assert_called_once()
        call_args = self.mock_message.reply_text.call_args[0][0]
        self.assertIn("короткий", call_args.lower())
    
    @patch('bot.parser')
    async def test_search_products_not_found(self, mock_parser):
        """Тест поиска товаров (товары не найдены)"""
        self.mock_message.text = "nonexistent product"
        mock_parser.search_products.return_value = []
        
        result = await search_products(self.mock_update, self.mock_context)
        
        self.assertEqual(result, SEARCHING)
        self.mock_message.reply_text.assert_called()
    
    @patch('bot.parser')
    async def test_select_product(self, mock_parser):
        """Тест выбора товара"""
        mock_callback_query = Mock(spec=CallbackQuery)
        mock_callback_query.data = "select_product_0"
        mock_callback_query.answer = AsyncMock()
        mock_callback_query.edit_message_text = AsyncMock()
        
        self.mock_update.callback_query = mock_callback_query
        
        mock_products = [
            {"name": "Product 1", "url": "https://ozon.ru/product/1", "price": 1000.0},
        ]
        self.mock_context.user_data['search_results'] = mock_products
        mock_parser.get_product_price.return_value = 1000.0
        
        result = await select_product(self.mock_update, self.mock_context)
        
        self.assertEqual(result, SETTING_TARGET_PRICE)
        self.assertIn('selected_product', self.mock_context.user_data)
        mock_callback_query.answer.assert_called_once()
    
    async def test_set_target_price_valid(self):
        """Тест установки целевой цены (валидная цена)"""
        self.mock_message.text = "800"
        
        self.mock_context.user_data['selected_product'] = {
            "name": "Product 1",
            "url": "https://ozon.ru/product/1",
            "price": 1000.0
        }
        
        result = await set_target_price(self.mock_update, self.mock_context)
        
        self.assertEqual(result, SETTING_INTERVAL)
        self.assertEqual(self.mock_context.user_data['target_price'], 800.0)
        self.mock_message.reply_text.assert_called()
    
    async def test_set_target_price_invalid_format(self):
        """Тест установки целевой цены (неверный формат)"""
        self.mock_message.text = "не число"
        
        result = await set_target_price(self.mock_update, self.mock_context)
        
        self.assertEqual(result, SETTING_TARGET_PRICE)
        self.mock_message.reply_text.assert_called_once()
    
    async def test_set_target_price_too_high(self):
        """Тест установки целевой цены (цена выше текущей)"""
        self.mock_message.text = "1500"
        
        self.mock_context.user_data['selected_product'] = {
            "name": "Product 1",
            "url": "https://ozon.ru/product/1",
            "price": 1000.0
        }
        
        result = await set_target_price(self.mock_update, self.mock_context)
        
        self.assertEqual(result, SETTING_TARGET_PRICE)
        self.mock_message.reply_text.assert_called_once()
        call_args = self.mock_message.reply_text.call_args[0][0]
        self.assertIn("меньше", call_args.lower())
    
    @patch('bot.db')
    @patch('bot.parser')
    async def test_set_interval_valid(self, mock_parser, mock_db):
        """Тест установки интервала (валидный интервал)"""
        self.mock_message.text = "2"
        
        mock_db.add_product.return_value = 1
        
        self.mock_context.user_data['selected_product'] = {
            "name": "Product 1",
            "url": "https://ozon.ru/product/1",
            "price": 1000.0
        }
        self.mock_context.user_data['target_price'] = 800.0
        
        mock_parser.get_product_info.return_value = {
            "name": "Product 1",
            "price": 1000.0,
            "image_url": "https://example.com/image.jpg"
        }
        
        result = await set_interval(self.mock_update, self.mock_context)
        
        self.assertEqual(result, -1)  # ConversationHandler.END
        mock_db.add_product.assert_called_once()
        self.mock_message.reply_text.assert_called()
    
    async def test_set_interval_invalid(self):
        """Тест установки интервала (неверный формат)"""
        self.mock_message.text = "abc"
        
        result = await set_interval(self.mock_update, self.mock_context)
        
        self.assertEqual(result, SETTING_INTERVAL)
        self.mock_message.reply_text.assert_called_once()
    
    async def test_set_interval_out_of_range(self):
        """Тест установки интервала (вне допустимого диапазона)"""
        self.mock_message.text = "25"  # Больше MAX_CHECK_INTERVAL_HOURS
        
        result = await set_interval(self.mock_update, self.mock_context)
        
        self.assertEqual(result, SETTING_INTERVAL)
        self.mock_message.reply_text.assert_called_once()
    
    @patch('bot.db')
    async def test_my_products_with_products(self, mock_db):
        """Тест просмотра товаров (есть товары)"""
        mock_products = [
            TrackedProduct(
                id=1,
                user_id=12345,
                product_name="Product 1",
                product_url="https://ozon.ru/product/1",
                current_price=1000.0,
                target_price=800.0,
                check_interval_hours=1
            ),
            TrackedProduct(
                id=2,
                user_id=12345,
                product_name="Product 2",
                product_url="https://ozon.ru/product/2",
                current_price=2000.0,
                target_price=1500.0,
                check_interval_hours=2
            ),
        ]
        mock_db.get_user_products.return_value = mock_products
        
        await my_products(self.mock_update, self.mock_context)
        
        self.mock_message.reply_text.assert_called_once()
        call_args = self.mock_message.reply_text.call_args
        self.assertIn("Product 1", call_args[0][0])
        self.assertIn("Product 2", call_args[0][0])
    
    @patch('bot.db')
    async def test_my_products_empty(self, mock_db):
        """Тест просмотра товаров (нет товаров)"""
        mock_db.get_user_products.return_value = []
        
        await my_products(self.mock_update, self.mock_context)
        
        self.mock_message.reply_text.assert_called_once()
        call_args = self.mock_message.reply_text.call_args[0][0]
        self.assertIn("нет отслеживаемых товаров", call_args.lower())
    
    @patch('bot.db')
    async def test_handle_callback_remove(self, mock_db):
        """Тест обработки callback для удаления товара"""
        mock_callback_query = Mock(spec=CallbackQuery)
        mock_callback_query.data = "remove_1"
        mock_callback_query.answer = AsyncMock()
        mock_callback_query.edit_message_text = AsyncMock()
        
        self.mock_update.callback_query = mock_callback_query
        mock_db.remove_product.return_value = True
        
        await handle_callback(self.mock_update, self.mock_context)
        
        mock_callback_query.answer.assert_called_once()
        mock_callback_query.edit_message_text.assert_called_once()
        mock_db.remove_product.assert_called_once_with(1, 12345)
    
    @patch('bot.db')
    async def test_handle_callback_remove_error(self, mock_db):
        """Тест обработки callback для удаления товара (ошибка)"""
        mock_callback_query = Mock(spec=CallbackQuery)
        mock_callback_query.data = "remove_1"
        mock_callback_query.answer = AsyncMock()
        mock_callback_query.edit_message_text = AsyncMock()
        
        self.mock_update.callback_query = mock_callback_query
        mock_db.remove_product.return_value = False
        
        await handle_callback(self.mock_update, self.mock_context)
        
        mock_callback_query.edit_message_text.assert_called_once()
        call_args = mock_callback_query.edit_message_text.call_args[0][0]
        self.assertIn("Ошибка", call_args)


if __name__ == '__main__':
    unittest.main()
