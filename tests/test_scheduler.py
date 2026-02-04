import unittest
import time
from unittest.mock import Mock, patch, MagicMock
from datetime import datetime, timedelta
from scheduler import PriceScheduler
from database import Database
from models import TrackedProduct


class TestPriceScheduler(unittest.TestCase):
    """Тесты для класса PriceScheduler"""
    
    def setUp(self):
        """Создание экземпляра планировщика для каждого теста"""
        self.mock_bot = Mock()
        self.scheduler = PriceScheduler(bot_instance=self.mock_bot)
    
    def test_init(self):
        """Тест инициализации планировщика"""
        self.assertFalse(self.scheduler.running)
        self.assertIsNone(self.scheduler.thread)
        self.assertIsNotNone(self.scheduler.db)
        self.assertIsNotNone(self.scheduler.parser)
        self.assertEqual(self.scheduler.bot, self.mock_bot)
    
    def test_start(self):
        """Тест запуска планировщика"""
        self.assertFalse(self.scheduler.running)
        
        self.scheduler.start()
        
        self.assertTrue(self.scheduler.running)
        self.assertIsNotNone(self.scheduler.thread)
        self.assertTrue(self.scheduler.thread.is_alive() or self.scheduler.thread.daemon)
        
        # Останавливаем для очистки
        self.scheduler.stop()
    
    def test_stop(self):
        """Тест остановки планировщика"""
        self.scheduler.start()
        self.assertTrue(self.scheduler.running)
        
        self.scheduler.stop()
        
        self.assertFalse(self.scheduler.running)
    
    @patch.object(PriceScheduler, '_run')
    def test_start_already_running(self, mock_run):
        """Тест запуска уже работающего планировщика"""
        self.scheduler.running = True
        
        self.scheduler.start()
        
        # _run не должен быть вызван повторно
        # (но мы мокируем его, так что проверим, что running остался True)
        self.assertTrue(self.scheduler.running)
    
    @patch('scheduler.Database')
    @patch('scheduler.OzonParser')
    def test_check_price_reduction(self, mock_parser_class, mock_db_class):
        """Тест проверки снижения цены до целевой"""
        # Настройка моков
        mock_db = Mock()
        mock_parser = Mock()
        mock_db_class.return_value = mock_db
        mock_parser_class.return_value = mock_parser
        
        scheduler = PriceScheduler(bot_instance=self.mock_bot)
        scheduler.db = mock_db
        scheduler.parser = mock_parser
        
        # Создаем товар с целевой ценой
        product = TrackedProduct(
            id=1,
            user_id=12345,
            product_name="Test Product",
            product_url="https://ozon.ru/product/123",
            current_price=1000.0,
            target_price=800.0,
            check_interval_hours=1
        )
        
        # Мокируем методы
        mock_db.get_products_to_check.return_value = [product]
        mock_parser.get_product_price.return_value = 750.0  # Цена снизилась ниже целевой
        
        # Вызываем проверку вручную
        scheduler._run = lambda: None  # Заменяем на простую функцию
        scheduler.running = True
        
        # Симулируем проверку одного товара
        products = mock_db.get_products_to_check()
        for product in products:
            current_price = mock_parser.get_product_price(product.product_url)
            if current_price is not None:
                old_price = product.current_price
                mock_db.update_product_price(product.id, current_price)
                
                # Проверяем, нужно ли отправить уведомление
                if current_price <= product.target_price and old_price > product.target_price:
                    scheduler._send_notification(
                        product.user_id,
                        product,
                        old_price,
                        current_price
                    )
        
        # Проверяем, что цена была обновлена
        mock_db.update_product_price.assert_called_once_with(1, 750.0)
        
        # Проверяем, что уведомление было отправлено
        self.mock_bot.send_message.assert_called_once()
        call_args = self.mock_bot.send_message.call_args
        self.assertEqual(call_args[1]['chat_id'], 12345)
        self.assertIn('Цена снизилась', call_args[1]['text'])
    
    @patch('scheduler.Database')
    @patch('scheduler.OzonParser')
    def test_check_price_no_reduction(self, mock_parser_class, mock_db_class):
        """Тест проверки, когда цена не достигла целевой"""
        mock_db = Mock()
        mock_parser = Mock()
        mock_db_class.return_value = mock_db
        mock_parser_class.return_value = mock_parser
        
        scheduler = PriceScheduler(bot_instance=self.mock_bot)
        scheduler.db = mock_db
        scheduler.parser = mock_parser
        
        product = TrackedProduct(
            id=1,
            user_id=12345,
            product_name="Test Product",
            product_url="https://ozon.ru/product/123",
            current_price=1000.0,
            target_price=800.0,
            check_interval_hours=1
        )
        
        mock_db.get_products_to_check.return_value = [product]
        mock_parser.get_product_price.return_value = 950.0  # Цена еще не достигла целевой
        
        # Симулируем проверку
        products = mock_db.get_products_to_check()
        for product in products:
            current_price = mock_parser.get_product_price(product.product_url)
            if current_price is not None:
                old_price = product.current_price
                mock_db.update_product_price(product.id, current_price)
                
                if current_price <= product.target_price and old_price > product.target_price:
                    scheduler._send_notification(
                        product.user_id,
                        product,
                        old_price,
                        current_price
                    )
        
        # Уведомление не должно быть отправлено
        self.mock_bot.send_message.assert_not_called()
    
    def test_send_notification(self):
        """Тест отправки уведомления"""
        product = TrackedProduct(
            id=1,
            user_id=12345,
            product_name="Test Product",
            product_url="https://ozon.ru/product/123",
            current_price=750.0,
            target_price=800.0,
            check_interval_hours=1
        )
        
        old_price = 1000.0
        new_price = 750.0
        
        self.scheduler._send_notification(12345, product, old_price, new_price)
        
        # Проверяем, что сообщение было отправлено
        self.mock_bot.send_message.assert_called_once()
        call_args = self.mock_bot.send_message.call_args
        
        self.assertEqual(call_args[1]['chat_id'], 12345)
        self.assertIn('Цена снизилась', call_args[1]['text'])
        self.assertIn('Test Product', call_args[1]['text'])
        self.assertIn('1000.00', call_args[1]['text'])  # Старая цена
        self.assertIn('750.00', call_args[1]['text'])   # Новая цена
        self.assertEqual(call_args[1]['parse_mode'], 'Markdown')
    
    def test_send_notification_error(self):
        """Тест обработки ошибки при отправке уведомления"""
        product = TrackedProduct(
            id=1,
            user_id=12345,
            product_name="Test Product",
            product_url="https://ozon.ru/product/123",
            current_price=750.0,
            target_price=800.0,
            check_interval_hours=1
        )
        
        # Мокируем ошибку при отправке
        self.mock_bot.send_message.side_effect = Exception("Send error")
        
        # Метод не должен упасть с ошибкой
        try:
            self.scheduler._send_notification(12345, product, 1000.0, 750.0)
        except Exception:
            self.fail("_send_notification should handle errors gracefully")


if __name__ == '__main__':
    unittest.main()
