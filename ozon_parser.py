import logging
import json
import re
import asyncio
from typing import List, Optional, Dict
from bs4 import BeautifulSoup
from playwright.async_api import async_playwright, Browser, Page, TimeoutError as PlaywrightTimeoutError
from config import OZON_SEARCH_URL, OZON_PRODUCT_URL

logger = logging.getLogger(__name__)


class OzonParser:
    def __init__(self):
        self.playwright = None
        self.browser: Optional[Browser] = None
        self._browser_initialized = False
        self._init_lock = asyncio.Lock()

    async def _init_browser(self):
        """Инициализация браузера Playwright (асинхронная)"""
        if self._browser_initialized and self.browser:
            return
        
        async with self._init_lock:
            if self._browser_initialized and self.browser:
                return
            
            try:
                self.playwright = await async_playwright().start()
                # Запускаем браузер в headless режиме (без GUI)
                self.browser = await self.playwright.chromium.launch(
                    headless=True,
                    args=['--disable-blink-features=AutomationControlled']  # Скрываем признаки автоматизации
                )
                self._browser_initialized = True
                logger.info("Браузер Playwright инициализирован")
            except Exception as e:
                logger.error(f"Ошибка при инициализации браузера: {e}", exc_info=True)
                raise

    async def _get_page(self) -> Page:
        """Получение новой страницы браузера"""
        await self._init_browser()
        
        context = await self.browser.new_context(
            viewport={'width': 1920, 'height': 1080},
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            locale='ru-RU'
        )
        return await context.new_page()

    async def search_products(self, query: str, limit: int = 10) -> List[Dict]:
        """
        Поиск товаров на Ozon по запросу (асинхронный)
        
        Returns:
            List[Dict] с ключами: name, url, price, image_url
        """
        logger.info(f"Начинаю поиск товаров по запросу: '{query}'")
        page = None
        
        try:
            page = await self._get_page()
            
            # Формируем URL поиска
            search_url = f"{OZON_SEARCH_URL}?text={query}&from_global=true"
            logger.info(f"Открываю страницу: {search_url}")
            
            # Открываем страницу и ждем загрузки
            await page.goto(search_url, wait_until='networkidle', timeout=30000)
            logger.info("Страница загружена, жду появления товаров...")
            
            # Ждем появления результатов поиска
            try:
                await page.wait_for_selector('a[href*="/product/"]', timeout=10000)
            except PlaywrightTimeoutError:
                logger.warning("Таймаут ожидания товаров, продолжаю парсинг...")
            
            # Получаем HTML страницы
            html = await page.content()
            logger.info(f"Получен HTML, размер: {len(html)} байт")
            
            soup = BeautifulSoup(html, 'lxml')
            products = []
            
            # Парсим через BeautifulSoup (Playwright уже загрузил страницу)
            logger.info("Парсинг товаров через BeautifulSoup...")
            links = soup.find_all('a', href=lambda x: x and '/product/' in str(x))
            logger.info(f"Найдено ссылок через BeautifulSoup: {len(links)}")
            
            seen_urls = set()
            for link in links[:limit * 3]:  # Берем больше для фильтрации
                try:
                    href = link.get('href', '')
                    if not href or '/product/' not in href:
                        continue
                    
                    if not href.startswith('http'):
                        href = 'https://www.ozon.ru' + href
                    
                    # Убираем параметры из URL для дедупликации
                    clean_url = href.split('?')[0]
                    if clean_url in seen_urls:
                        continue
                    seen_urls.add(clean_url)
                    
                    # Получаем название товара - ищем в правильных элементах
                    name = None
                    
                    # Сначала пробуем атрибуты ссылки
                    name = link.get('title', '') or link.get('aria-label', '')
                    if name and self._is_valid_product_name(name):
                        pass  # Используем найденное
                    else:
                        name = None
                    
                    # Ищем название в родительском контейнере в специфичных элементах
                    parent = link.find_parent(['div', 'article', 'section', 'li'])
                    if parent:
                        # Ищем элементы с классами, содержащими "title", "name", "heading"
                        name_selectors = [
                            {'class': lambda x: x and any(word in x.lower() for word in ['title', 'name', 'heading', 'product-name', 'product-title']) if x else False},
                            {'data-widget': lambda x: x and ('title' in str(x).lower() or 'heading' in str(x).lower()) if x else False},
                            'h3', 'h4', 'h2',  # Заголовки
                        ]
                        
                        for selector in name_selectors:
                            name_elem = parent.find(['span', 'div', 'h2', 'h3', 'h4', 'p'], selector if isinstance(selector, dict) else selector)
                            if name_elem:
                                candidate_name = name_elem.get_text(strip=True)
                                # Фильтруем рекламные тексты
                                if candidate_name and self._is_valid_product_name(candidate_name):
                                    name = candidate_name
                                    logger.debug(f"Название найдено через селектор: {name[:50]}")
                                    break
                        
                        # Если не нашли, ищем все текстовые элементы в родителе и берем самый длинный валидный
                        if not name:
                            all_text_elements = parent.find_all(['span', 'div', 'h2', 'h3', 'h4', 'p', 'a'])
                            candidates = []
                            for elem in all_text_elements:
                                candidate_text = elem.get_text(strip=True)
                                if candidate_text and self._is_valid_product_name(candidate_text):
                                    candidates.append((len(candidate_text), candidate_text))
                            
                            if candidates:
                                # Сортируем по длине и берем самый длинный (обычно это название)
                                candidates.sort(reverse=True, key=lambda x: x[0])
                                name = candidates[0][1]
                                logger.debug(f"Название найдено из кандидатов: {name[:50]}")
                        
                        # Если все еще не нашли, ищем в дочерних элементах ссылки
                        if not name:
                            for child in link.find_all(['span', 'div', 'h3', 'h4', 'p'], recursive=True):
                                candidate_name = child.get_text(strip=True)
                                if candidate_name and self._is_valid_product_name(candidate_name):
                                    # Берем самый длинный текст (обычно это название товара)
                                    if not name or len(candidate_name) > len(name):
                                        name = candidate_name
                    
                    # Если все еще не нашли, берем текст ссылки, но фильтруем
                    if not name:
                        link_text = link.get_text(strip=True)
                        if link_text and self._is_valid_product_name(link_text):
                            name = link_text
                        else:
                            # В крайнем случае берем текст, но очищаем от рекламы
                            name = self._clean_product_name(link_text)
                    
                    if not name:
                        logger.warning(f"Не удалось извлечь название для товара {clean_url}")
                        continue
                    
                    # Ищем цену в родительском контейнере
                    price = None
                    parent = link.find_parent(['div', 'article', 'section', 'li'])
                    if parent:
                        # Ищем элементы с ценой
                        price_elems = parent.find_all(['span', 'div'], 
                            class_=lambda x: x and ('price' in x.lower() or 'cost' in x.lower() or '₽' in str(x)) if x else False,
                            string=lambda x: x and '₽' in str(x) if x else False
                        )
                        for price_elem in price_elems:
                            price_text = price_elem.get_text()
                            price = self._parse_price(price_text)
                            if price:
                                break
                        
                        # Если не нашли, ищем по тексту с символом рубля
                        if not price:
                            all_text = parent.get_text()
                            if '₽' in all_text:
                                # Ищем числа перед символом рубля
                                price_matches = re.findall(r'(\d[\d\s,.]*)\s*₽', all_text)
                                for match in price_matches:
                                    price = self._parse_price(match)
                                    if price:
                                        break
                    
                    # Ищем изображение
                    img = link.find('img')
                    image_url = ''
                    if img:
                        image_url = img.get('src') or img.get('data-src') or img.get('data-lazy-src', '')
                        if image_url and not image_url.startswith('http'):
                            image_url = 'https://www.ozon.ru' + image_url
                    
                    if name and len(name.strip()) > 0:
                        products.append({
                            'name': name.strip()[:200],
                            'url': clean_url,  # Используем чистый URL
                            'price': price or 0,
                            'image_url': image_url
                        })
                        
                        if len(products) >= limit:
                            break
                except Exception as e:
                    logger.warning(f"Ошибка при обработке ссылки BeautifulSoup: {e}")
                    continue
            
            # Метод 2: Парсинг JSON из script тегов
            if not products:
                logger.info("Пробую парсинг JSON из script тегов...")
                scripts = soup.find_all('script', type='application/json')
                logger.info(f"Найдено script тегов с JSON: {len(scripts)}")
                
                for i, script in enumerate(scripts):
                    try:
                        data = json.loads(script.string)
                        logger.info(f"Script {i+1}: успешно распарсен JSON, тип: {type(data)}")
                        if isinstance(data, dict):
                            items = self._extract_products_from_json(data)
                            logger.info(f"Из JSON извлечено товаров: {len(items)}")
                            products.extend(items[:limit])
                            if len(products) >= limit:
                                break
                    except Exception as e:
                        logger.warning(f"Ошибка при парсинге JSON из script {i+1}: {e}")
                        continue
            
            logger.info(f"Итого найдено товаров: {len(products)}")
            if products:
                logger.info(f"Пример первого товара: {products[0].get('name', 'N/A')[:50]}")
            
            return products[:limit]
            
        except Exception as e:
            logger.error(f"Ошибка при поиске товаров: {e}", exc_info=True)
            return []
        finally:
            if page:
                try:
                    await page.close()
                except:
                    pass

    def _extract_products_from_json(self, data: dict) -> List[Dict]:
        """Извлечение товаров из JSON структуры Ozon"""
        products = []
        
        def search_in_dict(obj, path=""):
            if isinstance(obj, dict):
                # Проверяем, есть ли признаки товара
                if 'name' in obj or 'title' in obj:
                    name = obj.get('name') or obj.get('title', '')
                    url = obj.get('url') or obj.get('link', '')
                    price = obj.get('price') or obj.get('finalPrice', 0)
                    image = obj.get('image') or obj.get('imageUrl', '')
                    
                    if name and url:
                        if not url.startswith('http'):
                            url = 'https://www.ozon.ru' + url
                        products.append({
                            'name': str(name)[:200],
                            'url': url,
                            'price': float(price) if price else 0,
                            'image_url': str(image) if image else ''
                        })
                
                for key, value in obj.items():
                    search_in_dict(value, f"{path}.{key}")
            elif isinstance(obj, list):
                for item in obj:
                    search_in_dict(item, path)
        
        search_in_dict(data)
        return products

    async def get_product_price(self, product_url: str) -> Optional[float]:
        """
        Получение текущей цены товара по URL (асинхронный)
        
        Returns:
            float: цена товара или None при ошибке
        """
        page = None
        try:
            logger.info(f"Получаю цену товара: {product_url}")
            page = await self._get_page()
            
            await page.goto(product_url, wait_until='networkidle', timeout=30000)
            logger.info("Страница товара загружена")
            
            # Ждем появления цены
            try:
                await page.wait_for_selector('[class*="price"], [data-widget*="price"], [itemprop="price"]', timeout=10000)
            except PlaywrightTimeoutError:
                logger.warning("Таймаут ожидания цены, продолжаю парсинг...")
            
            html = await page.content()
            soup = BeautifulSoup(html, 'lxml')
            
            # Поиск цены через Playwright
            price = None
            price_selectors = [
                '[class*="price"]',
                '[data-widget*="price"]',
                '[itemprop="price"]',
                'span:has-text("₽")',
            ]
            
            for selector in price_selectors:
                try:
                    price_elem = await page.query_selector(selector)
                    if price_elem:
                        price_text = await price_elem.inner_text()
                        price = self._parse_price(price_text)
                        if price:
                            logger.info(f"Цена найдена через селектор '{selector}': {price}")
                            break
                except:
                    continue
            
            # Если не нашли через Playwright, пробуем BeautifulSoup
            if not price:
                price_selectors_bs = [
                    {'class': lambda x: x and 'price' in x.lower()},
                    {'data-widget': lambda x: x and 'webPrice' in str(x)},
                    {'itemprop': 'price'},
                ]
                
                for selector in price_selectors_bs:
                    price_elem = soup.find(['span', 'div', 'meta'], selector)
                    if price_elem:
                        if price_elem.get('content'):
                            price = self._parse_price(price_elem.get('content'))
                        else:
                            price = self._parse_price(price_elem.get_text())
                        if price:
                            logger.info(f"Цена найдена через BeautifulSoup: {price}")
                            break
            
            # Поиск в JSON
            if not price:
                scripts = soup.find_all('script', type='application/json')
                for script in scripts:
                    try:
                        data = json.loads(script.string)
                        price = self._extract_price_from_json(data)
                        if price:
                            logger.info(f"Цена найдена в JSON: {price}")
                            break
                    except:
                        continue
            
            return price
            
        except Exception as e:
            logger.error(f"Ошибка при получении цены товара {product_url}: {e}", exc_info=True)
            return None
        finally:
            if page:
                try:
                    await page.close()
                except:
                    pass

    def _extract_price_from_json(self, data: dict) -> Optional[float]:
        """Извлечение цены из JSON структуры"""
        def find_price(obj):
            if isinstance(obj, dict):
                # Ищем ключи, связанные с ценой
                for key in ['price', 'finalPrice', 'currentPrice', 'value']:
                    if key in obj and isinstance(obj[key], (int, float)):
                        return float(obj[key])
                for value in obj.values():
                    result = find_price(value)
                    if result:
                        return result
            elif isinstance(obj, list):
                for item in obj:
                    result = find_price(item)
                    if result:
                        return result
            return None
        
        return find_price(data)

    def _is_valid_product_name(self, text: str) -> bool:
        """Проверка, является ли текст валидным названием товара (не реклама)"""
        if not text or len(text) < 3:
            return False
        
        text_lower = text.lower().strip()
        
        # Исключаем рекламные тексты
        exclude_patterns = [
            r'^балл[а-я]*\s+за\s+отзыв',
            r'^остал[а-я]*\s+\d+\s+шт',
            r'^вау-цены?',
            r'^распродаж[а-я]*$',
            r'^скидк[а-я]*$',
            r'^акци[я-я]*$',
            r'только\s+сегодня',
            r'специальное\s+предложение',
            r'^\d+\s*%$',
            r'₽',  # Цены не должны быть в названии
            r'^\d+$',  # Только цифры
        ]
        
        for pattern in exclude_patterns:
            if re.search(pattern, text_lower):
                return False
        
        # Название должно быть достаточно длинным
        if len(text.strip()) < 5:
            return False
        
        # Должно содержать хотя бы несколько букв (не только цифры и символы)
        if not re.search(r'[а-яёa-z]{3,}', text_lower):
            return False
        
        # Не должно быть только из рекламных слов
        if text_lower in ['распродажа', 'скидка', 'акция', 'вау-цены']:
            return False
        
        return True

    def _clean_product_name(self, text: str) -> Optional[str]:
        """Очистка названия товара от рекламных текстов"""
        if not text:
            return None
        
        # Удаляем рекламные фразы из начала/конца
        text = re.sub(r'^балл[а-я]*\s+за\s+отзыв\s*', '', text, flags=re.IGNORECASE)
        text = re.sub(r'остал[а-я]*\s+\d+\s+шт\s*$', '', text, flags=re.IGNORECASE)
        text = re.sub(r'вау-цены?\s*$', '', text, flags=re.IGNORECASE)
        text = re.sub(r'распродаж[а-я]*\s*$', '', text, flags=re.IGNORECASE)
        
        text = text.strip()
        
        if self._is_valid_product_name(text):
            return text
        
        return None

    def _parse_price(self, price_text: str) -> Optional[float]:
        """Парсинг цены из текста"""
        if not price_text:
            return None
        
        try:
            # Удаляем все символы кроме цифр, точки и запятой
            cleaned = re.sub(r'[^\d,.]', '', str(price_text).replace(' ', ''))
            if not cleaned:
                return None

            # Если есть и ',' и '.', определяем разделители
            if ',' in cleaned and '.' in cleaned:
                last_comma = cleaned.rfind(',')
                last_dot = cleaned.rfind('.')
                if last_dot > last_comma:
                    decimal_sep = '.'
                    thousand_sep = ','
                else:
                    decimal_sep = ','
                    thousand_sep = '.'

                cleaned = cleaned.replace(thousand_sep, '')
                cleaned = cleaned.replace(decimal_sep, '.')
            else:
                # Единственный разделитель считаем десятичным
                cleaned = cleaned.replace(',', '.')

            match = re.search(r'\d+(?:\.\d+)?', cleaned)
            if match:
                return float(match.group())
        except:
            pass
        
        return None

    async def get_product_info(self, product_url: str) -> Optional[Dict]:
        """
        Получение полной информации о товаре (асинхронный)
        
        Returns:
            Dict с ключами: name, price, image_url
        """
        page = None
        try:
            logger.info(f"Получаю информацию о товаре: {product_url}")
            page = await self._get_page()
            
            await page.goto(product_url, wait_until='networkidle', timeout=30000)
            logger.info("Страница товара загружена")
            
            html = await page.content()
            soup = BeautifulSoup(html, 'lxml')
            
            # Название товара
            name = None
            name_selectors = [
                'h1',
                '[class*="title"]',
                '[itemprop="name"]',
                '[data-widget*="heading"]',
            ]
            
            for selector in name_selectors:
                try:
                    name_elem = await page.query_selector(selector)
                    if name_elem:
                        name = (await name_elem.inner_text()).strip()
                        if name:
                            break
                except:
                    continue
            
            # Если не нашли через Playwright, пробуем BeautifulSoup
            if not name:
                name_selectors_bs = [
                    {'class': lambda x: x and 'title' in x.lower()},
                    {'itemprop': 'name'},
                    {'data-widget': lambda x: x and 'webProductHeading' in str(x)},
                ]
                
                for selector in name_selectors_bs:
                    name_elem = soup.find(['h1', 'div', 'span'], selector)
                    if name_elem:
                        name = name_elem.get_text(strip=True)
                        if name:
                            break
            
            # Цена
            price = await self.get_product_price(product_url)
            
            # Изображение
            image_url = None
            try:
                img = await page.query_selector('img[itemprop="image"], img[class*="image"]')
                if img:
                    image_url = await img.get_attribute('src') or await img.get_attribute('data-src') or ''
            except:
                pass
            
            if not image_url:
                img = soup.find('img', {'itemprop': 'image'}) or soup.find('img', class_=lambda x: x and 'image' in x.lower())
                if img:
                    image_url = img.get('src') or img.get('data-src', '')
                    if image_url and not image_url.startswith('http'):
                        image_url = 'https://www.ozon.ru' + image_url
            
            if name and price:
                return {
                    'name': name[:200],
                    'price': price,
                    'image_url': image_url or ''
                }
            
        except Exception as e:
            logger.error(f"Ошибка при получении информации о товаре {product_url}: {e}", exc_info=True)
        finally:
            if page:
                try:
                    await page.close()
                except:
                    pass
        
        return None

    async def close(self):
        """Закрытие браузера"""
        try:
            if self.browser:
                await self.browser.close()
            if self.playwright:
                await self.playwright.stop()
            self._browser_initialized = False
        except:
            pass

    def __del__(self):
        """Закрытие браузера при удалении объекта"""
        try:
            if self._browser_initialized:
                # Пытаемся закрыть в синхронном контексте
                import asyncio
                try:
                    loop = asyncio.get_event_loop()
                    if loop.is_running():
                        # Если цикл уже запущен, создаем задачу
                        asyncio.create_task(self.close())
                    else:
                        loop.run_until_complete(self.close())
                except:
                    pass
        except:
            pass
