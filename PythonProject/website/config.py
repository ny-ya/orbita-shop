# config.py — налаштування підключення до бази даних
import os                                          # потрібен, щоб читати змінні середовища

# Адреса бази, яка діє на твоєму Маку (Docker-Postgres).
# ЗАМІНИ на свою: postgresql://КОРИСТУВАЧ:ПАРОЛЬ@localhost:ПОРТ/НАЗВА_БАЗИ
LOCAL_DATABASE_URL = "postgresql://postgres:password@localhost:5432/shop"

# Якщо є змінна DATABASE_URL (на Render), беремо її, інакше локальну адресу
SQLALCHEMY_DATABASE_URL = os.environ.get("DATABASE_URL", LOCAL_DATABASE_URL)

# Render може віддати адресу з "postgres://", а SQLAlchemy треба "postgresql://"
if SQLALCHEMY_DATABASE_URL.startswith("postgres://"):
    SQLALCHEMY_DATABASE_URL = SQLALCHEMY_DATABASE_URL.replace("postgres://", "postgresql://", 1)