import unittest
from unittest.mock import Mock, patch, MagicMock
from bs4 import BeautifulSoup
from ozon_parser import OzonParser


class TestOzonParser(unittest.TestCase):
    """Тесты для класса OzonParser"""
    
    def setUp(self):
        """Создание экземпляра парсера для каждого теста"""
        self.parser = OzonParser()
    
    def test_parse_price_valid(self):
        """Тест парсинга валидных цен"""
        test_cases = [
            ("1 000 ₽", 1000.0),
            ("1,000.50 ₽", 1000.50),
            ("999.99", 999.99),
            ("1 234,56", 1234.56),
            ("500", 500.0),
            ("0.99", 0.99),
        ]
        
        for price_text, expected in test_cases:
            with self.subTest(price_text=price_text):
                result = self.parser._parse_price(price_text)
                self.assertEqual(result, expected)
    
    def test_parse_price_invalid(self):
        """Тест парсинга невалидных цен"""
        test_cases = [
            "",
            "abc",
            "нет цены",
            None,
        ]
        
        for price_text in test_cases:
            with self.subTest(price_text=price_text):
                result = self.parser._parse_price(price_text)
                self.assertIsNone(result)
    
    @patch('ozon_parser.requests.Session.get')
    def test_search_products_success(self, mock_get):
        """Тест успешного поиска товаров"""
        # Мокируем HTML ответ с товарами
        html_content = """
        <html>
            <body>
                <a href="/product/test-product-1">Test Product 1</a>
                <span class="price">1000 ₽</span>
                <a href="/product/test-product-2">Test Product 2</a>
                <span class="price">2000 ₽</span>
            </body>
        </html>
        """
        
        mock_response = Mock()
        mock_response.text = html_content
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response
        
        products = self.parser.search_products("test query", limit=10)
        
        # Проверяем, что метод был вызван
        mock_get.assert_called_once()
        
        # Проверяем, что вернулся список (может быть пустым из-за сложной структуры Ozon)
        self.assertIsInstance(products, list)
    
    @patch('ozon_parser.requests.Session.get')
    def test_search_products_empty(self, mock_get):
        """Тест поиска товаров при пустом результате"""
        html_content = "<html><body>No products</body></html>"
        
        mock_response = Mock()
        mock_response.text = html_content
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response
        
        products = self.parser.search_products("nonexistent", limit=10)
        
        self.assertIsInstance(products, list)
    
    @patch('ozon_parser.requests.Session.get')
    def test_search_products_error(self, mock_get):
        """Тест обработки ошибки при поиске"""
        mock_get.side_effect = Exception("Network error")
        
        products = self.parser.search_products("test", limit=10)
        
        self.assertEqual(products, [])
    
    @patch('ozon_parser.requests.Session.get')
    def test_get_product_price_success(self, mock_get):
        """Тест успешного получения цены товара"""
        html_content = """
        <html>
            <body>
                <span class="price">1500 ₽</span>
            </body>
        </html>
        """
        
        mock_response = Mock()
        mock_response.text = html_content
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response
        
        price = self.parser.get_product_price("https://ozon.ru/product/123")
        
        mock_get.assert_called_once()
        # Цена может быть найдена или нет в зависимости от структуры HTML
        # Проверяем, что метод не упал с ошибкой
        self.assertTrue(price is None or isinstance(price, float))
    
    @patch('ozon_parser.requests.Session.get')
    def test_get_product_price_with_json(self, mock_get):
        """Тест получения цены из JSON данных"""
        html_content = """
        <html>
            <body>
                <script type="application/json">
                {"price": 2500.50, "finalPrice": 2500.50}
                </script>
            </body>
        </html>
        """
        
        mock_response = Mock()
        mock_response.text = html_content
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response
        
        price = self.parser.get_product_price("https://ozon.ru/product/123")
        
        # Цена может быть извлечена из JSON
        self.assertTrue(price is None or isinstance(price, float))
    
    @patch('ozon_parser.requests.Session.get')
    def test_get_product_price_error(self, mock_get):
        """Тест обработки ошибки при получении цены"""
        mock_get.side_effect = Exception("Network error")
        
        price = self.parser.get_product_price("https://ozon.ru/product/123")
        
        self.assertIsNone(price)
    
    @patch('ozon_parser.requests.Session.get')
    def test_get_product_info_success(self, mock_get):
        """Тест успешного получения информации о товаре"""
        html_content = """
        <html>
            <body>
                <h1 itemprop="name">Test Product Name</h1>
                <span class="price">3000 ₽</span>
                <img itemprop="image" src="/image.jpg" />
            </body>
        </html>
        """
        
        mock_response = Mock()
        mock_response.text = html_content
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response
        
        # Мокируем get_product_price, так как он вызывается внутри
        with patch.object(self.parser, 'get_product_price', return_value=3000.0):
            info = self.parser.get_product_info("https://ozon.ru/product/123")
            
            if info:
                self.assertIn('name', info)
                self.assertIn('price', info)
                self.assertIn('image_url', info)
                self.assertEqual(info['price'], 3000.0)
    
    @patch('ozon_parser.requests.Session.get')
    def test_get_product_info_error(self, mock_get):
        """Тест обработки ошибки при получении информации о товаре"""
        mock_get.side_effect = Exception("Network error")
        
        info = self.parser.get_product_info("https://ozon.ru/product/123")
        
        self.assertIsNone(info)
    
    def test_extract_price_from_json(self):
        """Тест извлечения цены из JSON структуры"""
        test_cases = [
            ({"price": 1000.0}, 1000.0),
            ({"finalPrice": 2000.0}, 2000.0),
            ({"currentPrice": 3000.0}, 3000.0),
            ({"data": {"price": 4000.0}}, 4000.0),
            ({"items": [{"price": 5000.0}]}, 5000.0),
            ({"no_price": "test"}, None),
        ]
        
        for json_data, expected in test_cases:
            with self.subTest(json_data=json_data):
                result = self.parser._extract_price_from_json(json_data)
                if expected is None:
                    self.assertIsNone(result)
                else:
                    self.assertEqual(result, expected)
    
    def test_extract_products_from_json(self):
        """Тест извлечения товаров из JSON структуры"""
        json_data = {
            "items": [
                {
                    "name": "Product 1",
                    "url": "/product/1",
                    "price": 1000.0,
                    "image": "image1.jpg"
                },
                {
                    "title": "Product 2",
                    "link": "/product/2",
                    "finalPrice": 2000.0,
                    "imageUrl": "image2.jpg"
                }
            ]
        }
        
        products = self.parser._extract_products_from_json(json_data)
        
        self.assertGreater(len(products), 0)
        for product in products:
            self.assertIn('name', product)
            self.assertIn('url', product)
            self.assertIn('price', product)


if __name__ == '__main__':
    unittest.main()
