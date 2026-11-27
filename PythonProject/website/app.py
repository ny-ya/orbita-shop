# ============ ІМПОРТИ (підключаємо потрібні бібліотеки) ============

import os                                      # робота із системою; нам треба для змінних середовища (SECRET_KEY)
import re                                      # регулярні вирази; нам треба, щоб з телефону лишити тільки цифри
from decimal import Decimal, InvalidOperation  # Decimal дає точні гроші без похибок; InvalidOperation це помилка неправильного числа
from functools import wraps                    # допомагає писати свої декоратори, не ламаючи назву функції

from flask import (                            # з Flask беремо все потрібне одним блоком
    Flask,                                     # головний клас, з нього створюється сайт
    abort,                                     # зупиняє запит із помилкою (403, 404, 400)
    flash,                                     # зберігає коротке повідомлення, яке покажемо на сторінці
    redirect,                                  # перекидає користувача на іншу адресу
    render_template,                           # бере HTML із папки templates/ і підставляє дані
    request,                                   # дані поточного запиту: форма, метод, адреса
    session as flask_session,                  # сесія браузера (тут лежить кошик); перейменували, щоб не плутати з сесією БД
    url_for,                                   # будує адресу за назвою функції-маршруту
)
from flask_login import (                      # бібліотека для входу користувачів
    LoginManager,                              # головний керівник входу
    current_user,                              # поточний користувач (гість або залогінений)
    login_required,                            # декоратор: без входу сторінка закрита
    login_user,                                # запам'ятати, що користувач увійшов
    logout_user,                               # забути користувача (вийти)
)
from flask_wtf.csrf import CSRFError, CSRFProtect  # захист форм від підроблених запитів з чужих сайтів
from sqlalchemy import func                    # func.count() перетворюється на SQL COUNT
from sqlalchemy.orm import scoped_session      # окрема сесія БД для кожного запиту
from werkzeug.security import (                # інструменти для безпечних паролів
    check_password_hash,                       # звіряє введений пароль із хешем з бази
    generate_password_hash,                    # перетворює пароль на хеш (сам пароль не зберігаємо)
)

from models import (                           # наші таблиці та допоміжні речі з models.py
    Base, Category, Order, OrderItem, Product, Session, User,
    engine,                                    # підключення до бази
    upgrade_schema,                            # додає нові колонки в стару таблицю orders
)

# При кожному запуску: створюємо таблиці, яких ще нема, і додаємо нові колонки в orders.
# Це безпечно: якщо все вже є, нічого не станеться.
Base.metadata.create_all(engine)
upgrade_schema()


# ============ СТВОРЕННЯ ДОДАТКУ ============

app = Flask(__name__)                          # створюємо сайт; __name__ каже Flask, де шукати templates і static
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-change-me")  # ключ для підпису сесій і CSRF; зі змінної середовища, інакше тимчасовий для розробки

csrf = CSRFProtect(app)                        # вмикаємо перевірку csrf_token у ВСІХ POST-формах

db = scoped_session(Session)                   # db це сесія БД, окрема для кожного запиту


@app.teardown_appcontext                       # ця функція викликається автоматично після кожного запиту
def shutdown_session(exc=None):                # exc це помилка, якщо була (нам не потрібна)
    db.remove()                                # закриваємо сесію БД, щоб не накопичувались зайві з'єднання


# ============ ПІДПИСИ ДЛЯ СТАТУСІВ, ДОСТАВКИ Й ОПЛАТИ ============
# У базі лежать короткі коди ("np", "cod"), а людям показуємо українські підписи.

STATUS_LABELS = {                              # статуси замовлення (їх змінює адмін)
    "new": "Нове",
    "processing": "В обробці",
    "shipped": "Відправлено",
    "done": "Виконано",
    "canceled": "Скасовано",
}
DELIVERY_LABELS = {                            # способи доставки
    "np": "Нова пошта (відділення)",
    "courier": "Кур'єр за адресою",
    "pickup": "Самовивіз",
}
PAYMENT_LABELS = {                             # способи оплати
    "cod": "Оплата при отриманні",
    "card": "Карткою онлайн",
}


@app.context_processor                         # ці змінні автоматично доступні в УСІХ шаблонах
def inject_labels():
    return dict(STATUS_LABELS=STATUS_LABELS, DELIVERY_LABELS=DELIVERY_LABELS, PAYMENT_LABELS=PAYMENT_LABELS)


# ============ ВХІД І ВИХІД (Flask-Login) ============

login_manager = LoginManager(app)              # підключаємо Flask-Login до сайту
login_manager.login_view = "login"             # якщо гість відкриє закриту сторінку, його перекине на функцію login
login_manager.login_message = "Увійдіть, щоб продовжити"  # текст повідомлення при такому перекиданні


@login_manager.user_loader                     # кажемо Flask-Login, як за id знайти користувача
def load_user(user_id):                        # user_id приходить зі збереженої сесії як рядок
    return db.get(User, int(user_id))          # шукаємо користувача в базі за id (рядок перетворюємо на число)


# Flask-Login вимагає від користувача 4 властивості. Додаємо їх тут, щоб не чіпати models.py
User.is_authenticated = property(lambda self: True)    # справжній користувач завжди "автентифікований"
User.is_active = property(lambda self: True)           # акаунт активний (блокування не робимо)
User.is_anonymous = property(lambda self: False)       # це не гість
User.get_id = lambda self: str(self.id)                # id у вигляді рядка, його Flask-Login зберігає в сесії


# ============ ЗАХИСТ АДМІНКИ ============

def admin_required(f):                         # наш декоратор; f це функція-сторінка, яку захищаємо
    @wraps(f)                                  # зберігає оригінальну назву функції (інакше Flask плутається)
    def wrapper(*args, **kwargs):              # ця функція виконується замість оригіналу
        if not (current_user.is_authenticated and current_user.is_admin):  # якщо не залогінений АБО не адмін (is_admin це прапорець у таблиці users)
            abort(403)                         # віддаємо помилку 403 "доступ заборонено"
        return f(*args, **kwargs)              # інакше виконуємо справжню сторінку
    return wrapper                             # віддаємо обгорнуту функцію


@app.errorhandler(403)                         # що показувати при помилці 403
def forbidden(e):                              # e це об'єкт помилки
    return "403: доступ лише для адміністратора", 403  # текст і код відповіді


@app.errorhandler(CSRFError)                   # що показувати, коли форма не пройшла перевірку CSRF
def csrf_error(e):                             # e містить опис проблеми
    return f"Помилка CSRF: {e.description}. Оновіть сторінку й спробуйте ще раз.", 400  # повідомлення і код 400


# ============ ТОВАРИ САЙТУ ============

# Словник: коротке ім'я картки на сайті -> точна назва товару в адмінці.
# Назва в адмінці має збігатися ТОЧНО, інакше товар не знайдеться.
SLUG_TO_NAME = {
    "round": "Orbita Round",                   # картка Round відповідає товару з такою назвою
    "panel": "Orbita Panel",                   # картка Panel
    "flat": "Orbita Flat",                     # картка Flat
}


# Ціни за замовчуванням: використовуються лише тоді, коли товару ще нема в базі.
# ЗАМІНИ числа на свої. Далі ціну можна міняти в адмін-панелі.
DEFAULT_PRICES = {
    "round": 4900,
    "panel": 5900,
    "flat": 6900,
}


def ensure_products():                         # створює в базі категорію й три антени, якщо їх ще нема
    s = Session()                              # окрема коротка сесія (запуск іде до першого запиту)
    try:
        cat = s.query(Category).filter_by(name="Антени").first()   # шукаємо категорію "Антени"
        if cat is None:                        # якщо нема
            cat = Category(name="Антени")      # створюємо
            s.add(cat)
            s.flush()                          # щоб з'явився cat.id
        for slug, name in SLUG_TO_NAME.items():  # round / panel / flat
            if s.query(Product).filter_by(name=name).first() is None:  # якщо такого товару нема
                s.add(Product(name=name, price=DEFAULT_PRICES[slug],   # створюємо з ціною за замовчуванням
                              category_id=cat.id, is_available=True))
        s.commit()                             # зберігаємо
    finally:
        s.close()                              # закриваємо сесію


ensure_products()                              # викликаємо при кожному запуску (якщо все є, нічого не змінюється)


def get_product(slug):                         # знаходить товар у базі за коротким ім'ям (round/panel/flat)
    name = SLUG_TO_NAME.get(slug)              # перетворюємо "round" на "Orbita Round"
    if not name:                               # якщо такого імені немає в словнику
        return None                            # повертаємо "нічого"
    return db.query(Product).filter_by(name=name).first()   # товар з такою назвою; усі три антени вважаються доступними


# Описи для сторінок товарів. Ключ це slug (round/panel/flat), як у SLUG_TO_NAME.
# УВАГА: розміри й характеристики тут приклад, підстав свої справжні.
PRODUCT_INFO = {
    "round": {                                 # дані для сторінки /product/round
        "title": "Orbita Round",               # заголовок сторінки
        "subtitle": "Класична кругла антена",  # підзаголовок
        "description": "Універсальний варіант для дому та дачі. Кругла тарілка на стійкій опорі, яку легко поставити на землі, даху чи терасі.",  # докладний опис
        "specs": [                             # таблиця характеристик: список пар (назва, значення)
            ("Розмір", "Ø 59 см"),
            ("Висота зі стійкою", "75 см"),
            ("Вага", "4,2 кг"),
            ("Кабель", "15 м"),
            ("Монтаж", "земля, дах, тераса"),
        ],
        "features": ["Для щоденного інтернету вдома", "Проста установка без складного монтажу", "Роутер і кабелі в комплекті"],  # список переваг
    },
    "panel": {                                 # дані для /product/panel
        "title": "Orbita Panel",
        "subtitle": "Прямокутна панель підвищеної продуктивності",
        "description": "Для складних умов прийому: щільна забудова, дерева, віддалені місцевості. Висока панель на опорі краще «бачить» небо.",
        "specs": [
            ("Розмір", "51 × 30 см"),
            ("Висота з опорою", "80 см"),
            ("Вага", "5,0 кг"),
            ("Кабель", "20 м"),
            ("Монтаж", "дах, стіна, щогла"),
        ],
        "features": ["Для ділянок із перешкодами навколо", "Підходить для великих будинків і офісів", "Опора й кабелі в комплекті"],
    },
    "flat": {                                  # дані для /product/flat
        "title": "Orbita Flat",
        "subtitle": "Плоска антена для використання в русі",
        "description": "Низькопрофільна антена для автомобіля, фургона чи човна. Дає змогу залишатися на зв'язку в дорозі.",
        "specs": [
            ("Розмір", "51 × 30 см"),
            ("Товщина", "4 см"),
            ("Вага", "3,0 кг"),
            ("Кабель", "10 м"),
            ("Монтаж", "дах авто, човна, фургона"),
        ],
        "features": ["Монтаж на дах транспорту", "Плоский корпус не заважає в русі", "Для кемперів, човнів і службових авто"],
    },
}


@app.route("/product/<slug>")                  # адреса виду /product/round; <slug> це змінна частина адреси
def product_page(slug):                        # slug з адреси потрапляє сюди
    info = PRODUCT_INFO.get(slug)              # беремо опис товару зі словника (або None)
    if info is None:                           # якщо такого slug нема (наприклад /product/abc)
        abort(404)                             # показуємо "сторінку не знайдено"
    product = get_product(slug)                # товар із бази (потрібен для ціни); може бути None, якщо його нема або він прихований
    return render_template("product.html", slug=slug, info=info, product=product)  # передаємо все в шаблон product.html


def get_cart_items():                          # перетворює кошик із сесії на список товарів із цінами
    items = []                                 # сюди складемо позиції кошика
    total = Decimal("0")                       # загальна сума (Decimal для точності)
    cart = flask_session.get("cart", {})       # кошик у сесії виглядає так: {"round": 2, "flat": 1}
    for slug, qty in cart.items():             # проходимо по кожній позиції (ім'я, кількість)
        product = get_product(slug)            # дістаємо товар із бази
        if product is None:                    # якщо товар прибрали або сховали
            continue                           # пропускаємо його
        subtotal = product.price * qty         # сума за цю позицію = ціна * кількість
        items.append({                         # додаємо позицію у список
            "slug": slug,                      # коротке ім'я (потрібне кнопкам у кошику)
            "product": product,                # сам товар із бази
            "qty": qty,                        # кількість
            "subtotal": subtotal,              # сума по позиції
        })
        total += subtotal                      # додаємо до загальної суми
    return items, total                        # повертаємо список і загальну суму


# ============ СТОРІНКИ САЙТУ ============

@app.route("/")                                # адреса головної сторінки
def index():                                   # функція, що показує головну
    prices = {}                                # ціни (потрібні лише старій версії index.html; нова їх не показує)
    for slug in SLUG_TO_NAME:                  # проходимо по round, panel, flat
        product = get_product(slug)            # шукаємо товар у базі
        if product:                            # якщо товар знайдено й він видимий
            prices[slug] = product.price       # запам'ятовуємо ціну
    return render_template("index.html", prices=prices)  # показуємо index.html


@app.route("/cart/add", methods=["POST"])      # додавання в кошик; лише POST, бо це змінює дані
def cart_add():                                # функція додавання
    slug = request.form.get("product", "")     # з форми беремо, який товар (round/panel/flat)
    if slug not in SLUG_TO_NAME:               # якщо такого товару не існує
        abort(400)                             # це підроблений запит, віддаємо помилку 400
    try:
        qty = int(request.form.get("qty", "1"))  # кількість з поля "Кількість" на сторінці товару
    except ValueError:                         # якщо там не число
        qty = 1
    qty = max(1, min(qty, 99))                 # тримаємо кількість у межах від 1 до 99
    go = request.form.get("go", "")            # яка кнопка натиснута: checkout або cart
    if go == "checkout":                       # "Зробити замовлення": купуємо саме цю антену
        flask_session["cart"] = {slug: qty}    # кошик ЗАМІНЮЄМО на цей один товар
        return redirect(url_for("checkout"))   # і одразу відкриваємо оформлення
    cart = flask_session.get("cart", {})       # інакше беремо поточний кошик (або порожній)
    cart[slug] = cart.get(slug, 0) + qty       # збільшуємо кількість цього товару
    flask_session["cart"] = cart               # зберігаємо кошик назад у сесію
    return redirect(url_for("cart"))           # і показуємо кошик


@app.route("/cart")                            # адреса сторінки кошика
def cart():                                    # функція показу кошика
    items, total = get_cart_items()            # отримуємо позиції й суму
    return render_template("cart.html", items=items, total=total)  # передаємо їх у шаблон


@app.route("/cart/update", methods=["POST"])   # зміна кількості (кнопки +, −, видалити)
def cart_update():                             # функція оновлення кошика
    slug = request.form.get("product", "")     # який товар змінюємо
    action = request.form.get("action", "")    # що зробити: plus, minus або remove
    cart = flask_session.get("cart", {})       # поточний кошик
    if slug in cart:                           # працюємо лише якщо такий товар є в кошику
        if action == "plus":                   # кнопка "+"
            cart[slug] += 1                    # кількість +1
        elif action == "minus":                # кнопка "−"
            cart[slug] -= 1                    # кількість −1
        elif action == "remove":               # кнопка "Видалити"
            cart[slug] = 0                     # ставимо 0, нижче позиція зникне
        if cart[slug] <= 0:                    # якщо кількість стала 0 або менше
            del cart[slug]                     # прибираємо позицію з кошика
        flask_session["cart"] = cart           # зберігаємо зміни в сесію
    return redirect(url_for("cart"))           # повертаємось на сторінку кошика


# ============ ОФОРМЛЕННЯ ЗАМОВЛЕННЯ (як в інтернет-магазинах) ============

@app.route("/checkout", methods=["GET", "POST"])  # GET показує форму, POST створює замовлення. Вхід НЕ потрібен
def checkout():                                # функція оформлення
    items, total = get_cart_items()            # беремо вміст кошика       # і повертаємо в кошик
    form = {"delivery": "np", "payment": "cod"}  # значення полів форми; за замовчуванням Нова пошта й оплата при отриманні
    if current_user.is_authenticated:          # якщо користувач залогінений
        form["email"] = current_user.email     # підставляємо його пошту, щоб не вводив
        form.update(flask_session.get("prefill", {}))  # дані з "Повторити замовлення" в адмінці (якщо є) мають перевагу

    if request.method == "POST":               # якщо форму відправили
        fields = ("name", "phone", "email", "city", "delivery", "address", "payment", "comment")
        form = {k: request.form.get(k, "").strip() for k in fields}  # читаємо всі поля без зайвих пробілів
        errors = []                            # сюди збираємо всі помилки, щоб показати разом
        if len(form["name"]) < 2:              # ім'я закоротке
            errors.append("Вкажіть ім'я та прізвище")
        digits = re.sub(r"\D", "", form["phone"])  # з телефону лишаємо тільки цифри
        if not 10 <= len(digits) <= 12:        # у номері має бути 10-12 цифр
            errors.append("Вкажіть правильний номер телефону")
        if "@" not in form["email"] or "." not in form["email"].split("@")[-1]:  # проста перевірка пошти
            errors.append("Вкажіть правильну пошту")
        if len(form["city"]) < 2:              # місто не вказане
            errors.append("Вкажіть місто")
        if form["delivery"] not in DELIVERY_LABELS:  # підроблений спосіб доставки
            errors.append("Оберіть спосіб доставки")
        elif form["delivery"] != "pickup" and len(form["address"]) < 3:  # для самовивозу адреса не потрібна
            errors.append("Вкажіть адресу або відділення Нової пошти")
        if form["payment"] not in PAYMENT_LABELS:  # підроблений спосіб оплати
            errors.append("Оберіть спосіб оплати")
        if errors:                             # якщо хоч одна помилка
            for e in errors:                   # кожну
                flash(e)                       # готуємо до показу
            return render_template("checkout.html", items=items, total=total, form=form)  # форма знову, введене лишається

        order = Order(                         # створюємо замовлення
            user_id=current_user.id if current_user.is_authenticated else None,  # хто замовив (гість = None)
            status="new",                      # початковий статус
            total=total,                       # сума замовлення
            customer_name=form["name"],        # дані покупця
            phone=form["phone"],
            email=form["email"].lower(),
            city=form["city"],
            delivery=form["delivery"],         # спосіб доставки
            address="" if form["delivery"] == "pickup" else form["address"],  # адреса (при самовивозі порожня)
            payment=form["payment"],           # спосіб оплати
            comment=form["comment"][:1000] or None,  # коментар не довше 1000 символів
        )
        db.add(order)                          # додаємо замовлення в сесію БД
        db.flush()                             # відправляємо в базу, щоб з'явився order.id (commit ще не робимо)
        for it in items:                       # для кожної позиції кошика
            db.add(OrderItem(                  # створюємо рядок у таблиці order_items
                order_id=order.id,             # до якого замовлення належить
                product_id=it["product"].id,   # який товар
                quantity=it["qty"],            # скільки штук
                price=it["product"].price,     # ціна саме на момент покупки
            ))
        db.commit()                            # зберігаємо все в базу одним махом
        mine = flask_session.get("my_orders", [])  # список замовлень цього браузера (щоб гість міг відкрити своє)
        mine.append(order.id)
        flask_session["my_orders"] = mine
        flask_session.pop("cart", None)
        flask_session.pop("prefill", None)     # і підставлені дані клієнта
        # очищаємо кошик
        return redirect(url_for("order_done", order_id=order.id))  # показуємо сторінку "Дякуємо"

    return render_template("checkout.html", items=items, total=total, form=form)  # GET: показуємо порожню форму


@app.route("/order/<int:order_id>")            # адреса замовлення; <int:order_id> це число з адреси
def order_done(order_id):                      # order_id прийшов з адреси
    order = db.get(Order, order_id)            # шукаємо замовлення в базі
    if order is None:                          # такого нема
        abort(404)
    is_owner = current_user.is_authenticated and order.user_id == current_user.id  # це замовлення залогіненого користувача
    is_admin = current_user.is_authenticated and current_user.is_admin             # або дивиться адмін
    in_session = order.id in flask_session.get("my_orders", [])                    # або його щойно зробили в цьому браузері
    if not (is_owner or is_admin or in_session):  # чуже замовлення бачити не можна
        abort(404)                             # робимо вигляд, що сторінки не існує
    return render_template("order_done.html", order=order)  # показуємо замовлення


# ============ ВХІД, РЕЄСТРАЦІЯ, ВИХІД ============

@app.route("/login", methods=["GET", "POST"])  # GET показує форму, POST обробляє її
def login():                                   # функція входу
    if request.method == "POST":               # якщо форму відправили
        username = request.form.get("username", "").strip()  # логін без зайвих пробілів
        user = db.query(User).filter_by(username=username).first()  # шукаємо такого користувача
        password = request.form.get("password", "")  # введений пароль
        if user and check_password_hash(user.password_hash, password):  # користувач є і пароль збігається з хешем
            login_user(user)                   # запам'ятовуємо вхід
            nxt = request.args.get("next")     # куди повернути після входу (наприклад /cart)
            if nxt and nxt.startswith("/") and not nxt.startswith("//"):  # дозволяємо лише внутрішні адреси
                return redirect(nxt)           # повертаємо туди, звідки прийшов
            if user.is_admin:                  # якщо це адмін
                return redirect(url_for("admin_products"))  # веди в адмінку
            return redirect(url_for("index"))  # звичайного користувача на головну
        flash("Невірний логін або пароль")     # інакше готуємо повідомлення про помилку
    return render_template("login.html")       # показуємо форму входу


@app.route("/register", methods=["GET", "POST"])  # сторінка реєстрації
def register():                                # функція реєстрації
    if request.method == "POST":               # якщо форму відправили
        username = request.form.get("username", "").strip()  # логін
        email = request.form.get("email", "").strip().lower()  # пошта малими літерами
        password = request.form.get("password", "")  # пароль
        errors = []                            # сюди збираємо всі помилки, щоб показати разом
        if len(username) < 3:                  # логін закороткий
            errors.append("Логін має бути щонайменше 3 символи")
        if "@" not in email:                   # у пошті нема @
            errors.append("Введи правильну пошту")
        if len(password) < 6:                  # пароль закороткий
            errors.append("Пароль має бути щонайменше 6 символів")
        if password != request.form.get("password2", ""):  # два паролі різні
            errors.append("Паролі не збігаються")
        if db.query(User).filter_by(username=username).first():  # такий логін уже є
            errors.append("Такий логін уже зайнятий")
        if db.query(User).filter_by(email=email).first():  # така пошта вже є
            errors.append("Така пошта вже зареєстрована")
        if errors:                             # якщо хоч одна помилка
            for e in errors:                   # кожну
                flash(e)                       # готуємо до показу
            return render_template("register.html", username=username, email=email)  # форма знову, але введене лишається
        user = User(                           # створюємо нового користувача
            username=username,                 # логін
            email=email,                       # пошта
            password_hash=generate_password_hash(password),  # зберігаємо тільки хеш пароля
            is_admin=False,                    # адміном не робимо; НІКОЛИ не беремо це з форми
        )
        db.add(user)                           # додаємо в сесію БД
        db.commit()                            # зберігаємо в базу
        login_user(user)                       # одразу логінимо
        return redirect(url_for("index"))      # і ведемо на головну
    return render_template("register.html")    # показуємо порожню форму


@app.route("/logout", methods=["POST"])        # вихід; POST, щоб не можна було вийти просто за посиланням
@login_required                                # виходити може лише залогінений
def logout():                                  # функція виходу
    logout_user()                              # забуваємо користувача
    return redirect(url_for("index"))          # на головну


# ============ АДМІН-ПАНЕЛЬ (усе під admin_required) ============

@app.route("/admin")                           # адреса /admin
@admin_required                                # лише для адмінів
def admin_index():                             # функція
    return redirect(url_for("admin_products")) # просто перекидаємо на список товарів


@app.route("/admin/products")                  # список товарів
@admin_required                                # лише для адмінів
def admin_products():                          # функція
    products = db.query(Product).order_by(Product.id).all()  # усі товари за порядком id
    stats = {                                  # цифри для трьох плиток зверху
        "products": len(products),             # скільки товарів
        "orders": db.query(func.count(Order.id)).scalar(),  # скільки замовлень (SQL COUNT)
        "users": db.query(func.count(User.id)).scalar(),    # скільки користувачів
    }
    return render_template("admin/products.html", products=products, stats=stats)  # віддаємо в шаблон


def _read_product_form(product):               # читає форму товару й заповнює об'єкт; повертає список помилок
    errors = []                                # сюди помилки
    name = request.form.get("name", "").strip()  # назва з форми
    if not name:                               # якщо порожня
        errors.append("Вкажіть назву")
    try:                                       # пробуємо прочитати ціну
        price = Decimal(request.form.get("price", "").replace(",", "."))  # кому міняємо на крапку ("12,5" -> 12.5)
        if price < 0:                          # від'ємна ціна неприпустима
            raise InvalidOperation             # викликаємо ту саму помилку вручну
    except InvalidOperation:                   # якщо це не число або воно від'ємне
        errors.append("Ціна має бути невід'ємним числом")
        price = None                           # ціни немає
    if errors:                                 # якщо були помилки
        return errors                          # нічого не записуємо, повертаємо їх
    product.name = name                        # записуємо назву
    product.price = price                      # записуємо ціну
    product.description = request.form.get("description", "").strip() or None  # опис; порожній рядок стає None
    product.image_url = request.form.get("image_url", "").strip() or None      # посилання на фото
    cat = request.form.get("category_id", "")  # id категорії зі списку
    product.category_id = int(cat) if cat.isdigit() else None  # число або None, якщо "без категорії"
    return []                                  # помилок немає


@app.route("/admin/products/add", methods=["GET", "POST"])  # додавання товару
@admin_required                                # лише для адмінів
def add_product():                             # функція
    categories = db.query(Category).order_by(Category.name).all()  # категорії для випадного списку
    if request.method == "POST":               # якщо форму відправили
        product = Product()                    # новий порожній товар
        errors = _read_product_form(product)   # заповнюємо його з форми
        if not errors:                         # якщо все гаразд
            db.add(product)                    # додаємо в сесію
            db.commit()                        # зберігаємо в базу
            return redirect(url_for("admin_products"))  # redirect, щоб F5 не відправив форму вдруге
        for e in errors:                       # інакше показуємо помилки
            flash(e)
    return render_template("admin/product_form.html", product=None, categories=categories)  # форма (product=None означає "новий")


@app.route("/admin/products/<int:product_id>/edit", methods=["GET", "POST"])  # редагування товару
@admin_required                                # лише для адмінів
def edit_product(product_id):                  # product_id з адреси
    product = db.get(Product, product_id) or abort(404)  # шукаємо товар; немає, то 404
    categories = db.query(Category).order_by(Category.name).all()  # категорії для списку
    if request.method == "POST":               # якщо форму відправили
        errors = _read_product_form(product)   # оновлюємо поля товару
        if not errors:                         # без помилок
            db.commit()                        # зберігаємо зміни
            return redirect(url_for("admin_products"))  # повертаємось до списку
        db.rollback()                          # скасовуємо часткові зміни, якщо були помилки
        for e in errors:                       # показуємо помилки
            flash(e)
    return render_template("admin/product_form.html", product=product, categories=categories)  # форма з даними товару


@app.route("/admin/products/<int:product_id>/toggle", methods=["POST"])  # сховати/показати товар
@admin_required                                # лише для адмінів
def toggle_product(product_id):                # product_id з адреси
    product = db.get(Product, product_id) or abort(404)  # шукаємо товар
    product.is_available = not product.is_available      # міняємо True на False і навпаки
    db.commit()                                # зберігаємо (товар не видаляємо, бо він є в старих замовленнях)
    return redirect(url_for("admin_products")) # назад до списку


@app.route("/admin/orders")                    # список замовлень
@admin_required                                # лише для адмінів
def admin_orders():                            # функція
    orders = db.query(Order).order_by(Order.id.desc()).all()  # нові замовлення зверху
    return render_template("admin/orders.html", orders=orders)  # віддаємо в шаблон


@app.route("/admin/orders/<int:order_id>")     # одне замовлення докладно: клієнт, доставка, склад
@admin_required                                # лише для адмінів
def admin_order(order_id):                     # order_id з адреси
    order = db.get(Order, order_id) or abort(404)  # шукаємо замовлення; немає, то 404
    return render_template("admin/order_detail.html", order=order)  # показуємо сторінку замовлення


@app.route("/admin/orders/<int:order_id>/status", methods=["POST"])  # зміна статусу замовлення
@admin_required                                # лише для адмінів
def admin_order_status(order_id):              # order_id з адреси
    order = db.get(Order, order_id) or abort(404)  # шукаємо замовлення
    status = request.form.get("status", "")    # новий статус із випадного списку
    if status in STATUS_LABELS:                # приймаємо тільки відомі статуси
        order.status = status                  # міняємо статус
        db.commit()                            # зберігаємо
        flash("Статус оновлено")               # повідомлення
    return redirect(url_for("admin_order", order_id=order.id))  # повертаємось на сторінку замовлення


@app.route("/admin/users")                     # список користувачів
@admin_required                                # лише для адмінів
def admin_users():                             # функція
    users = db.query(User).order_by(User.id).all()  # усі користувачі за порядком id
    return render_template("admin/users.html", users=users)  # віддаємо в шаблон
@app.route("/admin/orders/<int:order_id>/delete", methods=["POST"])  # видалення замовлення
@admin_required                                # лише для адмінів
def admin_order_delete(order_id):              # order_id з адреси
    order = db.get(Order, order_id) or abort(404)  # шукаємо замовлення
    db.query(OrderItem).filter_by(order_id=order.id).delete()  # спершу видаляємо його позиції (рядки order_items)
    db.delete(order)                           # потім саме замовлення
    db.commit()                                # зберігаємо
    flash(f"Замовлення №{order_id} видалено")  # повідомлення
    return redirect(url_for("admin_orders"))   # назад до списку


@app.route("/admin/orders/<int:order_id>/to-cart", methods=["POST"])  # "Повторити замовлення": покласти його в кошик
@admin_required                                # лише для адмінів
def admin_order_to_cart(order_id):             # order_id з адреси
    order = db.get(Order, order_id) or abort(404)  # шукаємо замовлення
    name_to_slug = {name: slug for slug, name in SLUG_TO_NAME.items()}  # "Orbita Round" -> "round"
    cart = {}                                  # новий кошик
    for it in order.items:                     # проходимо по позиціях замовлення
        slug = name_to_slug.get(it.product.name)  # шукаємо коротке ім'я товару
        if slug:                               # лише товари, які є на сайті
            cart[slug] = cart.get(slug, 0) + it.quantity  # додаємо стільки ж штук
    if not cart:                               # нічого додати (наприклад, товари прибрано)
        flash("Цих товарів уже нема на сайті")
        return redirect(url_for("admin_order", order_id=order.id))
    flask_session["cart"] = cart               # кладемо в кошик адміна
    flask_session["prefill"] = {               # і запам'ятовуємо дані клієнта, щоб форма заповнилась сама
        "name": order.customer_name or "", "phone": order.phone or "", "email": order.email or "",
        "city": order.city or "", "delivery": order.delivery or "np", "address": order.address or "",
        "payment": order.payment or "cod", "comment": order.comment or "",
    }
    return redirect(url_for("checkout"))       # відкриваємо оформлення; там можна змінити і підтвердити


# ============ ЗАПУСК ============

if __name__ == "__main__":                     # цей блок працює, лише якщо файл запустили напряму
    app.run(debug=True)                        # запускаємо локальний сервер; debug показує помилки в браузері