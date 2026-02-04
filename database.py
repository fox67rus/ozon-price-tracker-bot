import sqlite3
from datetime import datetime
from typing import List, Optional
from config import DATABASE_NAME, MAX_PRODUCTS_PER_USER
from models import User, TrackedProduct, PriceHistory


class Database:
    def __init__(self, db_name: str = DATABASE_NAME):
        self.db_name = db_name
        self.init_database()

    def get_connection(self):
        return sqlite3.connect(self.db_name)

    def init_database(self):
        """Инициализация БД и создание таблиц"""
        conn = self.get_connection()
        cursor = conn.cursor()

        # Таблица пользователей
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                telegram_id INTEGER PRIMARY KEY,
                username TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # Таблица отслеживаемых товаров
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS tracked_products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                product_name TEXT NOT NULL,
                product_url TEXT NOT NULL,
                current_price REAL NOT NULL,
                target_price REAL NOT NULL,
                check_interval_hours INTEGER NOT NULL DEFAULT 1,
                last_checked TIMESTAMP,
                product_image_url TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (telegram_id),
                CHECK (check_interval_hours >= 1 AND check_interval_hours <= 24)
            )
        ''')

        # Таблица истории цен
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS price_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                price REAL NOT NULL,
                checked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (product_id) REFERENCES tracked_products (id)
            )
        ''')

        conn.commit()
        conn.close()

    def add_user(self, telegram_id: int, username: Optional[str] = None) -> User:
        """Добавление пользователя"""
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            INSERT OR IGNORE INTO users (telegram_id, username)
            VALUES (?, ?)
        ''', (telegram_id, username))

        conn.commit()
        conn.close()
        return User(telegram_id=telegram_id, username=username)

    def get_user_products_count(self, user_id: int) -> int:
        """Получение количества отслеживаемых товаров пользователя"""
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT COUNT(*) FROM tracked_products WHERE user_id = ?
        ''', (user_id,))

        count = cursor.fetchone()[0]
        conn.close()
        return count

    def can_add_product(self, user_id: int) -> bool:
        """Проверка возможности добавления товара (лимит 5)"""
        return self.get_user_products_count(user_id) < MAX_PRODUCTS_PER_USER

    def add_product(self, product: TrackedProduct) -> int:
        """Добавление товара для отслеживания"""
        if not self.can_add_product(product.user_id):
            raise ValueError(f"Достигнут лимит отслеживаемых товаров ({MAX_PRODUCTS_PER_USER})")

        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            INSERT INTO tracked_products 
            (user_id, product_name, product_url, current_price, target_price, 
             check_interval_hours, product_image_url)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (product.user_id, product.product_name, product.product_url,
              product.current_price, product.target_price,
              product.check_interval_hours, product.product_image_url))

        product_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return product_id

    def get_user_products(self, user_id: int) -> List[TrackedProduct]:
        """Получение всех товаров пользователя"""
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT id, user_id, product_name, product_url, current_price, 
                   target_price, check_interval_hours, last_checked, product_image_url
            FROM tracked_products
            WHERE user_id = ?
            ORDER BY created_at DESC
        ''', (user_id,))

        products = []
        for row in cursor.fetchall():
            products.append(TrackedProduct(
                id=row[0],
                user_id=row[1],
                product_name=row[2],
                product_url=row[3],
                current_price=row[4],
                target_price=row[5],
                check_interval_hours=row[6],
                last_checked=datetime.fromisoformat(row[7]) if row[7] else None,
                product_image_url=row[8]
            ))

        conn.close()
        return products

    def get_product(self, product_id: int) -> Optional[TrackedProduct]:
        """Получение товара по ID"""
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT id, user_id, product_name, product_url, current_price, 
                   target_price, check_interval_hours, last_checked, product_image_url
            FROM tracked_products
            WHERE id = ?
        ''', (product_id,))

        row = cursor.fetchone()
        conn.close()

        if not row:
            return None

        return TrackedProduct(
            id=row[0],
            user_id=row[1],
            product_name=row[2],
            product_url=row[3],
            current_price=row[4],
            target_price=row[5],
            check_interval_hours=row[6],
            last_checked=datetime.fromisoformat(row[7]) if row[7] else None,
            product_image_url=row[8]
        )

    def remove_product(self, product_id: int, user_id: int) -> bool:
        """Удаление товара"""
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            DELETE FROM tracked_products
            WHERE id = ? AND user_id = ?
        ''', (product_id, user_id))

        deleted = cursor.rowcount > 0
        conn.commit()
        conn.close()
        return deleted

    def update_product_price(self, product_id: int, new_price: float):
        """Обновление цены товара"""
        conn = self.get_connection()
        cursor = conn.cursor()

        now = datetime.now().isoformat()
        cursor.execute('''
            UPDATE tracked_products
            SET current_price = ?, last_checked = ?
            WHERE id = ?
        ''', (new_price, now, product_id))

        # Добавляем запись в историю
        cursor.execute('''
            INSERT INTO price_history (product_id, price, checked_at)
            VALUES (?, ?, ?)
        ''', (product_id, new_price, now))

        conn.commit()
        conn.close()

    def get_products_to_check(self) -> List[TrackedProduct]:
        """Получение товаров, которые нужно проверить"""
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT id, user_id, product_name, product_url, current_price, 
                   target_price, check_interval_hours, last_checked, product_image_url
            FROM tracked_products
            WHERE last_checked IS NULL 
               OR datetime(last_checked, '+' || check_interval_hours || ' hours') <= datetime('now')
            ORDER BY last_checked ASC NULLS FIRST
        ''')

        products = []
        for row in cursor.fetchall():
            products.append(TrackedProduct(
                id=row[0],
                user_id=row[1],
                product_name=row[2],
                product_url=row[3],
                current_price=row[4],
                target_price=row[5],
                check_interval_hours=row[6],
                last_checked=datetime.fromisoformat(row[7]) if row[7] else None,
                product_image_url=row[8]
            ))

        conn.close()
        return products

    def get_price_history(self, product_id: int, limit: int = 10) -> List[PriceHistory]:
        """Получение истории цен товара"""
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT id, product_id, price, checked_at
            FROM price_history
            WHERE product_id = ?
            ORDER BY checked_at DESC
            LIMIT ?
        ''', (product_id, limit))

        history = []
        for row in cursor.fetchall():
            history.append(PriceHistory(
                id=row[0],
                product_id=row[1],
                price=row[2],
                checked_at=datetime.fromisoformat(row[3])
            ))

        conn.close()
        return history
