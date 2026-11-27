# models.py
from datetime import datetime

from sqlalchemy import (
    create_engine, Column, Integer, String, Boolean, Text, Numeric,
    DateTime, ForeignKey, inspect, text,
)
from sqlalchemy.orm import declarative_base, sessionmaker, relationship

from config import SQLALCHEMY_DATABASE_URL

Base = declarative_base()  # базовий клас, від якого наслідуються всі таблиці

# pool_pre_ping=True - перед використанням перевіряє, чи з'єднання ще живе,
# і створює нове, якщо воно обірвалося
engine = create_engine(SQLALCHEMY_DATABASE_URL, pool_pre_ping=True)

Session = sessionmaker(bind=engine)  # фабрика сесій бази даних
session = Session()                  # сама сесія, через неї ми читаємо і пишемо в базу


# ---------- КОРИСТУВАЧІ ----------

class User(Base):
    __tablename__ = 'users'
    id = Column(Integer, primary_key=True)
    username = Column(String(50), unique=True, nullable=False)    # логін
    email = Column(String(120), unique=True, nullable=False)      # пошта
    password_hash = Column(String(255), nullable=False)           # хеш пароля (не сам пароль!)
    avatar = Column(String, nullable=True)                        # ім'я файлу аватарки
    is_admin = Column(Boolean, default=False)                     # чи адміністратор
    created_at = Column(DateTime, default=datetime.utcnow)        # дата реєстрації

    orders = relationship('Order', back_populates='user')         # users 1—N orders


# ---------- КАТЕГОРІЇ ТОВАРІВ ----------

class Category(Base):
    __tablename__ = 'categories'
    id = Column(Integer, primary_key=True)
    name = Column(String(100), unique=True, nullable=False)       # напр. "Антени"

    products = relationship('Product', back_populates='category')  # categories 1—N products


# ---------- ТОВАРИ ----------

class Product(Base):
    __tablename__ = 'products'
    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)                    # назва товару, напр. "Orbita Round"
    description = Column(Text)                                    # опис
    price = Column(Numeric(12, 2), nullable=False)                # ціна
    image_url = Column(String(255))                               # посилання на фото
    category_id = Column(Integer, ForeignKey('categories.id'))    # FK -> categories
    is_available = Column(Boolean, default=True)                  # чи є в наявності

    category = relationship('Category', back_populates='products')
    order_items = relationship('OrderItem', back_populates='product')  # products 1—N order_items


# ---------- ЗАМОВЛЕННЯ ----------

class Order(Base):
    __tablename__ = 'orders'
    id = Column(Integer, primary_key=True)
    # user_id тепер МОЖЕ бути порожнім: замовити можна і без реєстрації (гість)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=True)
    status = Column(String(30), default='new')                    # new / processing / shipped / done / canceled
    total = Column(Numeric(12, 2), default=0)                     # загальна сума
    created_at = Column(DateTime, default=datetime.utcnow)        # коли створено

    # --- дані покупця й доставки (їх вводять у формі оформлення) ---
    customer_name = Column(String(120))                           # ім'я та прізвище
    phone = Column(String(30))                                    # телефон
    email = Column(String(120))                                   # пошта
    city = Column(String(100))                                    # місто
    delivery = Column(String(30))                                 # np / courier / pickup
    address = Column(String(255))                                 # адреса або відділення Нової пошти
    payment = Column(String(30))                                  # cod (при отриманні) / card (карткою)
    comment = Column(Text)                                        # коментар до замовлення

    user = relationship('User', back_populates='orders')
    items = relationship('OrderItem', back_populates='order')     # orders 1—N order_items


# ---------- ПОЗИЦІЇ ЗАМОВЛЕННЯ ----------

class OrderItem(Base):
    __tablename__ = 'order_items'
    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey('orders.id'), nullable=False)       # FK -> orders
    product_id = Column(Integer, ForeignKey('products.id'), nullable=False)  # FK -> products
    quantity = Column(Integer, default=1)                         # кількість
    price = Column(Numeric(12, 2), nullable=False)                # ціна на момент покупки

    order = relationship('Order', back_populates='items')
    product = relationship('Product', back_populates='order_items')


def upgrade_schema():
    """Додає нові колонки в УЖЕ існуючу таблицю orders.
    create_all() не змінює старі таблиці, тому без цього була б помилка
    "column orders.customer_name does not exist". Функцію можна запускати скільки завгодно разів."""
    insp = inspect(engine)
    if 'orders' not in insp.get_table_names():
        return                                        # таблиці ще нема, create_all створить її одразу з усіма колонками
    have = {c['name'] for c in insp.get_columns('orders')}   # які колонки вже є
    new_cols = {                                      # які колонки потрібні і їхні типи
        'customer_name': 'VARCHAR(120)',
        'phone': 'VARCHAR(30)',
        'email': 'VARCHAR(120)',
        'city': 'VARCHAR(100)',
        'delivery': 'VARCHAR(30)',
        'address': 'VARCHAR(255)',
        'payment': 'VARCHAR(30)',
        'comment': 'TEXT',
    }
    with engine.begin() as conn:                      # одна транзакція на всі зміни
        for name, col_type in new_cols.items():
            if name not in have:                      # додаємо тільки відсутні
                conn.execute(text(f'ALTER TABLE orders ADD COLUMN {name} {col_type}'))
        if engine.dialect.name == 'postgresql':       # дозволяємо замовлення без користувача (гість)
            conn.execute(text('ALTER TABLE orders ALTER COLUMN user_id DROP NOT NULL'))


if __name__ == '__main__':
    Base.metadata.create_all(engine)  # створює таблиці, яких ще немає
    upgrade_schema()                  # і додає нові колонки в старі
    print('Таблиці створено')