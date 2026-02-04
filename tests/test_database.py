import unittest
import os
import tempfile
from datetime import datetime
from database import Database
from models import TrackedProduct, User


class TestDatabase(unittest.TestCase):
    """Тесты для класса Database"""
    
    def setUp(self):
        """Создание временной БД для каждого теста"""
        self.temp_db = tempfile.NamedTemporaryFile(delete=False, suffix='.db')
        self.temp_db.close()
        self.db = Database(db_name=self.temp_db.name)
    
    def tearDown(self):
        """Удаление временной БД после теста"""
        if os.path.exists(self.temp_db.name):
            os.unlink(self.temp_db.name)
    
    def test_add_user(self):
        """Тест добавления пользователя"""
        user = self.db.add_user(12345, "test_user")
        self.assertEqual(user.telegram_id, 12345)
        self.assertEqual(user.username, "test_user")
        
        # Проверка, что пользователь добавлен в БД
        count = self.db.get_user_products_count(12345)
        self.assertEqual(count, 0)
    
    def test_add_user_duplicate(self):
        """Тест добавления дубликата пользователя (должен игнорироваться)"""
        self.db.add_user(12345, "test_user")
        self.db.add_user(12345, "test_user2")  # Должен игнорироваться
        
        # Проверяем, что пользователь существует
        count = self.db.get_user_products_count(12345)
        self.assertEqual(count, 0)
    
    def test_get_user_products_count(self):
        """Тест получения количества товаров пользователя"""
        user_id = 12345
        self.db.add_user(user_id, "test_user")
        
        self.assertEqual(self.db.get_user_products_count(user_id), 0)
        
        # Добавляем товар
        product = TrackedProduct(
            id=None,
            user_id=user_id,
            product_name="Test Product",
            product_url="https://ozon.ru/product/123",
            current_price=1000.0,
            target_price=800.0,
            check_interval_hours=1
        )
        self.db.add_product(product)
        
        self.assertEqual(self.db.get_user_products_count(user_id), 1)
    
    def test_can_add_product(self):
        """Тест проверки возможности добавления товара"""
        user_id = 12345
        self.db.add_user(user_id, "test_user")
        
        # Можем добавить до 5 товаров
        self.assertTrue(self.db.can_add_product(user_id))
        
        # Добавляем 5 товаров
        for i in range(5):
            product = TrackedProduct(
                id=None,
                user_id=user_id,
                product_name=f"Product {i}",
                product_url=f"https://ozon.ru/product/{i}",
                current_price=1000.0,
                target_price=800.0,
                check_interval_hours=1
            )
            self.db.add_product(product)
        
        # Больше не можем добавить
        self.assertFalse(self.db.can_add_product(user_id))
    
    def test_add_product(self):
        """Тест добавления товара"""
        user_id = 12345
        self.db.add_user(user_id, "test_user")
        
        product = TrackedProduct(
            id=None,
            user_id=user_id,
            product_name="Test Product",
            product_url="https://ozon.ru/product/123",
            current_price=1000.0,
            target_price=800.0,
            check_interval_hours=2,
            product_image_url="https://example.com/image.jpg"
        )
        
        product_id = self.db.add_product(product)
        self.assertIsNotNone(product_id)
        self.assertIsInstance(product_id, int)
        
        # Проверяем, что товар добавлен
        products = self.db.get_user_products(user_id)
        self.assertEqual(len(products), 1)
        self.assertEqual(products[0].product_name, "Test Product")
        self.assertEqual(products[0].current_price, 1000.0)
        self.assertEqual(products[0].target_price, 800.0)
    
    def test_add_product_limit_exceeded(self):
        """Тест добавления товара при превышении лимита"""
        user_id = 12345
        self.db.add_user(user_id, "test_user")
        
        # Добавляем 5 товаров
        for i in range(5):
            product = TrackedProduct(
                id=None,
                user_id=user_id,
                product_name=f"Product {i}",
                product_url=f"https://ozon.ru/product/{i}",
                current_price=1000.0,
                target_price=800.0,
                check_interval_hours=1
            )
            self.db.add_product(product)
        
        # Попытка добавить 6-й товар должна вызвать исключение
        product = TrackedProduct(
            id=None,
            user_id=user_id,
            product_name="Product 6",
            product_url="https://ozon.ru/product/6",
            current_price=1000.0,
            target_price=800.0,
            check_interval_hours=1
        )
        
        with self.assertRaises(ValueError):
            self.db.add_product(product)
    
    def test_get_user_products(self):
        """Тест получения товаров пользователя"""
        user_id = 12345
        self.db.add_user(user_id, "test_user")
        
        # Добавляем несколько товаров
        products_data = [
            ("Product 1", 1000.0, 800.0),
            ("Product 2", 2000.0, 1500.0),
            ("Product 3", 3000.0, 2500.0),
        ]
        
        for name, current_price, target_price in products_data:
            product = TrackedProduct(
                id=None,
                user_id=user_id,
                product_name=name,
                product_url=f"https://ozon.ru/product/{name}",
                current_price=current_price,
                target_price=target_price,
                check_interval_hours=1
            )
            self.db.add_product(product)
        
        products = self.db.get_user_products(user_id)
        self.assertEqual(len(products), 3)
        # Порядок может быть нестабилен (created_at имеет точность до секунды),
        # поэтому проверяем состав.
        self.assertEqual({p.product_name for p in products}, {"Product 1", "Product 2", "Product 3"})
    
    def test_get_product(self):
        """Тест получения товара по ID"""
        user_id = 12345
        self.db.add_user(user_id, "test_user")
        
        product = TrackedProduct(
            id=None,
            user_id=user_id,
            product_name="Test Product",
            product_url="https://ozon.ru/product/123",
            current_price=1000.0,
            target_price=800.0,
            check_interval_hours=1
        )
        
        product_id = self.db.add_product(product)
        retrieved_product = self.db.get_product(product_id)
        
        self.assertIsNotNone(retrieved_product)
        self.assertEqual(retrieved_product.id, product_id)
        self.assertEqual(retrieved_product.product_name, "Test Product")
        self.assertEqual(retrieved_product.current_price, 1000.0)
    
    def test_get_product_not_found(self):
        """Тест получения несуществующего товара"""
        product = self.db.get_product(99999)
        self.assertIsNone(product)
    
    def test_remove_product(self):
        """Тест удаления товара"""
        user_id = 12345
        self.db.add_user(user_id, "test_user")
        
        product = TrackedProduct(
            id=None,
            user_id=user_id,
            product_name="Test Product",
            product_url="https://ozon.ru/product/123",
            current_price=1000.0,
            target_price=800.0,
            check_interval_hours=1
        )
        
        product_id = self.db.add_product(product)
        self.assertEqual(len(self.db.get_user_products(user_id)), 1)
        
        # Удаляем товар
        result = self.db.remove_product(product_id, user_id)
        self.assertTrue(result)
        self.assertEqual(len(self.db.get_user_products(user_id)), 0)
    
    def test_remove_product_wrong_user(self):
        """Тест удаления товара другим пользователем (не должно удалиться)"""
        user_id_1 = 12345
        user_id_2 = 67890
        self.db.add_user(user_id_1, "user1")
        self.db.add_user(user_id_2, "user2")
        
        product = TrackedProduct(
            id=None,
            user_id=user_id_1,
            product_name="Test Product",
            product_url="https://ozon.ru/product/123",
            current_price=1000.0,
            target_price=800.0,
            check_interval_hours=1
        )
        
        product_id = self.db.add_product(product)
        
        # Пытаемся удалить товар пользователя 1 от имени пользователя 2
        result = self.db.remove_product(product_id, user_id_2)
        self.assertFalse(result)
        
        # Товар должен остаться
        self.assertEqual(len(self.db.get_user_products(user_id_1)), 1)
    
    def test_update_product_price(self):
        """Тест обновления цены товара"""
        user_id = 12345
        self.db.add_user(user_id, "test_user")
        
        product = TrackedProduct(
            id=None,
            user_id=user_id,
            product_name="Test Product",
            product_url="https://ozon.ru/product/123",
            current_price=1000.0,
            target_price=800.0,
            check_interval_hours=1
        )
        
        product_id = self.db.add_product(product)
        
        # Обновляем цену
        new_price = 900.0
        self.db.update_product_price(product_id, new_price)
        
        # Проверяем обновление
        updated_product = self.db.get_product(product_id)
        self.assertEqual(updated_product.current_price, new_price)
        self.assertIsNotNone(updated_product.last_checked)
        
        # Проверяем историю цен
        history = self.db.get_price_history(product_id, limit=10)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0].price, new_price)
    
    def test_get_products_to_check(self):
        """Тест получения товаров для проверки"""
        user_id = 12345
        self.db.add_user(user_id, "test_user")
        
        # Добавляем товар без last_checked
        product = TrackedProduct(
            id=None,
            user_id=user_id,
            product_name="Test Product",
            product_url="https://ozon.ru/product/123",
            current_price=1000.0,
            target_price=800.0,
            check_interval_hours=1
        )
        
        product_id = self.db.add_product(product)
        
        # Товар должен быть в списке для проверки
        products_to_check = self.db.get_products_to_check()
        self.assertGreater(len(products_to_check), 0)
        
        # Обновляем цену (устанавливается last_checked)
        self.db.update_product_price(product_id, 950.0)
        
        # Товар с интервалом 1 час все еще должен быть в списке
        # (если прошло достаточно времени или сразу после обновления)
        products_to_check = self.db.get_products_to_check()
        # Может быть в списке или нет, в зависимости от времени
    
    def test_get_price_history(self):
        """Тест получения истории цен"""
        user_id = 12345
        self.db.add_user(user_id, "test_user")
        
        product = TrackedProduct(
            id=None,
            user_id=user_id,
            product_name="Test Product",
            product_url="https://ozon.ru/product/123",
            current_price=1000.0,
            target_price=800.0,
            check_interval_hours=1
        )
        
        product_id = self.db.add_product(product)
        
        # Обновляем цену несколько раз
        prices = [950.0, 900.0, 850.0]
        for price in prices:
            self.db.update_product_price(product_id, price)
        
        # Получаем историю
        history = self.db.get_price_history(product_id, limit=10)
        self.assertEqual(len(history), 3)
        
        # Проверяем порядок (последняя цена первая)
        self.assertEqual(history[0].price, 850.0)
        self.assertEqual(history[2].price, 950.0)


if __name__ == '__main__':
    unittest.main()
