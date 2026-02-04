import time
import threading
import asyncio
from datetime import datetime
from database import Database
from ozon_parser import OzonParser
from config import MIN_CHECK_INTERVAL_HOURS


class PriceScheduler:
    def __init__(self, bot_instance=None):
        self.db = Database()
        self.parser = OzonParser()
        self.bot = bot_instance
        self.running = False
        self.thread = None

    def start(self):
        """Запуск планировщика в отдельном потоке"""
        if self.running:
            return
        
        self.running = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        print("Планировщик проверки цен запущен")

    def stop(self):
        """Остановка планировщика"""
        self.running = False
        if self.thread:
            self.thread.join()
        print("Планировщик проверки цен остановлен")

    def _run(self):
        """Основной цикл планировщика"""
        while self.running:
            try:
                # Получаем товары, которые нужно проверить
                products = self.db.get_products_to_check()
                
                for product in products:
                    if not self.running:
                        break
                    
                    try:
                        # Получаем текущую цену (async метод в отдельном event loop)
                        current_price = asyncio.run(self.parser.get_product_price(product.product_url))
                        
                        if current_price is None:
                            print(f"Не удалось получить цену для товара {product.id}")
                            continue
                        
                        old_price = product.current_price
                        
                        # Обновляем цену в БД
                        self.db.update_product_price(product.id, current_price)
                        
                        # Проверяем, достигнута ли целевая цена
                        if current_price <= product.target_price and old_price > product.target_price:
                            # Цена снизилась до целевой или ниже
                            if self.bot:
                                self._send_notification(
                                    product.user_id,
                                    product,
                                    old_price,
                                    current_price
                                )
                        
                        # Небольшая задержка между проверками
                        time.sleep(2)
                        
                    except Exception as e:
                        print(f"Ошибка при проверке товара {product.id}: {e}")
                        continue
                
                # Ждем перед следующей проверкой (проверяем каждые 5 минут)
                for _ in range(60):  # 60 * 5 секунд = 5 минут
                    if not self.running:
                        break
                    time.sleep(5)
                    
            except Exception as e:
                print(f"Ошибка в планировщике: {e}")
                time.sleep(60)  # При ошибке ждем минуту

    def _send_notification(self, user_id: int, product, old_price: float, new_price: float):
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
            
            self.bot.send_message(
                chat_id=user_id,
                text=message,
                parse_mode='Markdown',
                disable_web_page_preview=False
            )
        except Exception as e:
            print(f"Ошибка при отправке уведомления: {e}")
