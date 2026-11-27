"""Створює адміністратора (і кілька тестових категорій/товарів).
Запуск: python create_admin.py admin admin@example.com мій_пароль
"""
import sys  # потрібен, щоб читати аргументи з терміналу (sys.argv) і виходити з помилкою (sys.exit)

# Функція, яка перетворює пароль на хеш. У базі пароль у відкритому вигляді
# не зберігається: якщо базу вкрадуть, самі паролі з неї не дістати.
from werkzeug.security import generate_password_hash

# Усе це береться з твого models.py:
# Base      - базовий клас моделей (з нього можна створити таблиці)
# Category  - модель категорії, Product - модель товару, User - модель користувача
# Session   - фабрика сесій для роботи з базою
# engine    - саме підключення до PostgreSQL
from models import Base, Category, Product, Session, User, engine

# Створює в базі всі таблиці, яких там ще немає (users, products, orders...).
# Якщо таблиці вже існують, нічого не ламає і не видаляє. Тому скрипт можна запускати хоч 100 разів.
Base.metadata.create_all(engine)

# sys.argv - це список слів, які ти написав у терміналі після python:
#   python create_admin.py admin admin@example.com 12345
#   sys.argv = ["create_admin.py", "admin", "admin@example.com", "12345"]
# sys.argv[1:4] - це три значення без назви файлу: логін, пошта, пароль.
# "+ [None, None, None]" додає запасні None, щоб не було помилки, якщо ти ввів менше трьох слів.
# "[:3]" знову бере рівно три елементи.
# Підсумок: якщо чогось не ввів, відповідна змінна буде None, а не впаде скрипт.
username, email, password = (sys.argv[1:4] + [None, None, None])[:3]

# Якщо хоч одне з трьох порожнє, скрипт зупиняється і показує підказку, як правильно запускати.
if not (username and email and password):
    sys.exit("Використання: python create_admin.py логін пошта пароль")

# "with Session() as s" відкриває сесію до бази і сама закриває її наприкінці блоку.
with Session() as s:
    # Шукаємо користувача з таким логіном. first() дає знайденого або None, якщо нема.
    user = s.query(User).filter_by(username=username).first()

    # Якщо такого ще немає, створюємо нового і додаємо в сесію.
    # Якщо є, беремо наявного, тобто скрипт можна використати, щоб зробити адміном уже існуючого юзера
    # або скинути йому пароль.
    if user is None:
        user = User(username=username, email=email)
        s.add(user)

    # Зберігаємо хеш пароля (не сам пароль!).
    user.password_hash = generate_password_hash(password)

    # Даємо права адміна. Саме цей прапорець перевіряє декоратор admin_required в app.py.
    user.is_admin = True

    # Тестові дані додаємо тільки якщо категорій у базі ще немає зовсім.
    # Тому при повторному запуску дублів не буде.
    if s.query(Category).count() == 0:
        # Створюємо дві категорії одразу списком.
        s.add_all([Category(name="Антени"), Category(name="Аксесуари")])

        # flush() відправляє зміни в базу, але ще не фіксує остаточно.
        # Це потрібно, щоб категорії отримали свої id: без нього antennas.id був би None.
        s.flush()

        # Дістаємо щойно створену категорію "Антени", щоб взяти її id.
        # one() - очікуємо рівно один результат, інакше помилка.
        antennas = s.query(Category).filter_by(name="Антени").one()

        # Додаємо три товари (твої три антени) у категорію "Антени".
        # Ціна 0, бо ти її виставиш сам в адмінці (Товари -> Редагувати).
        s.add_all([
            Product(name="Orbita Round", price=0, category_id=antennas.id, description="Класична кругла антена"),
            Product(name="Orbita Panel", price=0, category_id=antennas.id, description="Прямокутна панель"),
            Product(name="Orbita Flat", price=0, category_id=antennas.id, description="Плоска антена для руху"),
        ])

    # До цього моменту все було тільки в сесії. commit() остаточно записує все в базу.
    # Без нього після закриття сесії нічого б не збереглося.
    s.commit()

# Повідомлення, що все пройшло успішно.
print(f"Адміністратор {username} готовий")