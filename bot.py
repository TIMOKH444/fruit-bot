import os
import telebot
import threading
import time
from datetime import datetime, timedelta
from flask import Flask, request
import pytz
import json
from collections import defaultdict

# ========== ТВОИ ДАННЫЕ ==========
BOT_TOKEN = "8267976927:AAH18HTmao56HTOUYIEBARiOdZBhfgVJgDc"
CHAT_ID = 1718296443  # ID группы (с -100) или личный ID
TOPIC_ID = -1003979628356  # Если бот пишет в тему группы — вставь ID темы, если нет — оставь None
# =================================

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

# ========== ХРАНИЛИЩЕ ДАННЫХ ==========
DATA_DIR = "bot_data"
if not os.path.exists(DATA_DIR):
    os.makedirs(DATA_DIR)

PHOTOS_FILE = os.path.join(DATA_DIR, "photos.json")
STATS_FILE = os.path.join(DATA_DIR, "stats.json")
DAILY_STATE_FILE = os.path.join(DATA_DIR, "daily_state.json")

def load_data(filename, default):
    try:
        with open(filename, 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return default

def save_data(filename, data):
    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# ========== СОСТОЯНИЯ ==========
user_state = {}
pending_reminders = {}

# ========== СПИСКИ ПРОДУКТОВ ==========
# Основные продукты (критический риск)
BASE_DAILY = [
    "🍅 Томаты",
    "🥬 Салаты (Айсберг, Афицион, миксы)",
    "🥑 Авокадо",
    "🥕 Морковные палочки",
    "🍎 Яблочные палочки",
    "🌿 Зелень (лук, укроп, мята)",
    "🫐 Голубика",
    "🥗 Овощные наборы",
    "🍄 Шампиньоны"
]

# Тёплая полка (проверять каждый день утром и вечером)
WARM_PRODUCTS = [
    "🍌 Бананы",
    "🍎 Яблоки (целые)",
    "🥔 Картофель",
    "🧅 Лук репчатый"
]

# Продукты, требующие повторной проверки днём
REPEAT_CHECK = [
    "🍌 Бананы",
    "🍅 Томаты",
    "🥑 Авокадо",
    "🥕 Морковные палочки",
    "🍎 Яблочные палочки"
]

# Дополнительные проверки по дням
DAILY_EXTRA = {
    0: ["🥝 Киви", "🍐 Груша"],                    # Пн
    1: ["🥔 Картофель", "🥒 Огурцы", "🫑 Перец"],    # Вт
    2: ["🥝 Киви", "🧡 Маракуйя"],                  # Ср
    3: ["🥔 Картофель", "🥒 Огурцы", "🥬 Капуста", "🍋 Лимоны", "🍊 Апельсины"],  # Чт
    4: ["🍇 Виноград", "🐉 Питахайя", "🌶 Редис", "🍈 Помело"],  # Пт
    5: ["🍌 Бананы", "🌿 Зелень"],                  # Сб
    6: ["🍌 Бананы"]                                # Вс
}

# Все продукты для меню фото
PHOTO_PRODUCTS = [
    "🍅 Томаты",
    "🥬 Салаты (Айсберг, Афицион, миксы)",
    "🥑 Авокадо",
    "🍌 Бананы",
    "🥕 Морковные палочки",
    "🍎 Яблочные палочки",
    "🌿 Зелень (лук, укроп, мята)",
    "🫐 Голубика",
    "🥗 Овощные наборы",
    "🥔 Картофель",
    "🥒 Огурцы",
    "🍎 Яблоки (целые)",
    "🍇 Виноград",
    "🧡 Маракуйя",
    "🍋 Лимоны",
    "🥬 Капуста",
    "🌶 Редис",
    "🐉 Питахайя",
    "🍄 Шампиньоны",
    "🥝 Киви",
    "🫑 Перец",
    "🍐 Груша",
    "🍊 Апельсины",
    "🍈 Помело",
    "🧅 Лук репчатый",
    "🫘 Физалис",
    "🍠 Батат",
    "🍓 Клубника"
]

# ====== ФУНКЦИИ ДЛЯ ОТПРАВКИ СООБЩЕНИЙ (с поддержкой темы) ======
def send_message(chat_id, text, **kwargs):
    """Отправляет сообщение с учётом TOPIC_ID"""
    if TOPIC_ID:
        bot.send_message(chat_id, text, message_thread_id=TOPIC_ID, **kwargs)
    else:
        bot.send_message(chat_id, text, **kwargs)

def send_photo(chat_id, photo, caption="", **kwargs):
    """Отправляет фото с учётом TOPIC_ID"""
    if TOPIC_ID:
        bot.send_photo(chat_id, photo, caption=caption, message_thread_id=TOPIC_ID, **kwargs)
    else:
        bot.send_photo(chat_id, photo, caption=caption, **kwargs)

# ====== ФУНКЦИИ ДЛЯ РАБОТЫ С СОСТОЯНИЕМ ДНЯ ======
def get_daily_state():
    tz = pytz.timezone('Asia/Krasnoyarsk')
    today = datetime.now(tz).strftime('%Y-%m-%d')
    state = load_data(DAILY_STATE_FILE, {})
    if today not in state:
        state[today] = {
            "reported": [],
            "checked": [],
            "photos": []
        }
        save_data(DAILY_STATE_FILE, state)
    return state, today

def update_daily_state(product, action="reported"):
    state, today = get_daily_state()
    if action == "reported" and product not in state[today]["reported"]:
        state[today]["reported"].append(product)
    if action == "checked" and product not in state[today]["checked"]:
        state[today]["checked"].append(product)
    save_data(DAILY_STATE_FILE, state)

def get_unchecked_products():
    state, today = get_daily_state()
    all_products = BASE_DAILY + WARM_PRODUCTS
    for extra in DAILY_EXTRA.values():
        all_products.extend(extra)
    all_products = list(set(all_products))
    checked = state[today].get("checked", [])
    return [p for p in all_products if p not in checked]

def get_products_for_daily_check(check_time):
    state, today = get_daily_state()
    reported = state[today].get("reported", [])
    weekday = datetime.now(pytz.timezone('Asia/Krasnoyarsk')).weekday()
    
    if check_time == "08:00":
        return {
            "base": BASE_DAILY,
            "warm": WARM_PRODUCTS,
            "extra": DAILY_EXTRA.get(weekday, [])
        }
    elif check_time == "15:00":
        unchecked = get_unchecked_products()
        repeat = [p for p in REPEAT_CHECK if p not in reported]
        return {
            "base": list(set(unchecked + repeat)),
            "warm": [],
            "extra": []
        }
    else:
        return {
            "base": REPEAT_CHECK,
            "warm": WARM_PRODUCTS,
            "extra": [],
            "summary": True
        }

# ====== ФУНКЦИИ ДЛЯ СТАТИСТИКИ ======
def add_photo_record(product, username, photo_id, caption=""):
    photos = load_data(PHOTOS_FILE, [])
    tz = pytz.timezone('Asia/Krasnoyarsk')
    now = datetime.now(tz)
    record = {
        "product": product,
        "username": username,
        "photo_id": photo_id,
        "caption": caption,
        "date": now.strftime('%Y-%m-%d'),
        "time": now.strftime('%H:%M'),
        "timestamp": now.timestamp()
    }
    photos.append(record)
    save_data(PHOTOS_FILE, photos)
    
    stats = load_data(STATS_FILE, {})
    date = now.strftime('%Y-%m-%d')
    if date not in stats:
        stats[date] = {}
    if product not in stats[date]:
        stats[date][product] = 0
    stats[date][product] += 1
    save_data(STATS_FILE, stats)
    
    update_daily_state(product, "reported")
    update_daily_state(product, "checked")

def get_stats_period(start_date, end_date):
    stats = load_data(STATS_FILE, {})
    result = defaultdict(int)
    for date, products in stats.items():
        if start_date <= date <= end_date:
            for product, count in products.items():
                result[product] += count
    return dict(result)

# ====== ОТПРАВКА НАПОМИНАНИЙ ======
def send_check_message(check_time):
    try:
        tz = pytz.timezone('Asia/Krasnoyarsk')
        now = datetime.now(tz)
        weekday = now.weekday()
        day_names = ["ПОНЕДЕЛЬНИК", "ВТОРНИК", "СРЕДА", "ЧЕТВЕРГ", "ПЯТНИЦА", "СУББОТА", "ВОСКРЕСЕНЬЕ"]
        
        products = get_products_for_daily_check(check_time)
        
        if check_time == "08:00":
            greeting = "🌅 ДОБРОЕ УТРО"
            subtitle = "Начинаем новый день!"
        elif check_time == "15:00":
            greeting = "☀️ ДНЕВНАЯ ПРОВЕРКА"
            subtitle = "Проверяем то, что не смотрели утром"
        else:
            greeting = "🌙 НОЧНАЯ ПРОВЕРКА"
            subtitle = "Итог дня и контроль проблемных мест"
        
        msg = f"{greeting}! {day_names[weekday]}\n\n"
        msg += f"📌 {subtitle}\n\n"
        
        if products.get("summary"):
            state, today = get_daily_state()
            reported = state[today].get("reported", [])
            if reported:
                msg += "📋 Сегодня зафиксирован брак:\n"
                for item in reported:
                    msg += f"• {item}\n"
                msg += "\n"
        
        msg += "🔥 СПИСОК ПРОВЕРКИ:\n"
        for item in products["base"]:
            msg += f"• {item}\n"
        
        if products.get("warm"):
            msg += "\n🌡️ ТЁПЛАЯ ПОЛКА (+23°):\n"
            for item in products["warm"]:
                msg += f"• {item}\n"
        
        if products.get("extra"):
            msg += f"\n➕ ДОПОЛНИТЕЛЬНО:\n"
            for item in products["extra"]:
                msg += f"• {item}\n"
        
        msg += "\n\n📸 Начинай фотофиксацию брака — нажми /photo"
        
        send_message(CHAT_ID, msg)
        print(f"{greeting} отправлено в {now.strftime('%H:%M')}")
        
        reminder_time = now + timedelta(minutes=30)
        pending_reminders[check_time] = {
            "chat_id": CHAT_ID,
            "time": reminder_time,
            "check_time": check_time
        }
    except Exception as e:
        print(f"Ошибка: {e}")

def check_pending_reminders():
    tz = pytz.timezone('Asia/Krasnoyarsk')
    now = datetime.now(tz)
    to_remove = []
    for key, reminder in pending_reminders.items():
        if now >= reminder["time"]:
            state, today = get_daily_state()
            if not state[today].get("photos"):
                send_message(
                    reminder["chat_id"],
                    f"⏰ Напоминание! После проверки в {reminder['check_time']} ещё не была начата фотофиксация.\nНажми /photo, чтобы зафиксировать брак."
                )
            to_remove.append(key)
    for key in to_remove:
        pending_reminders.pop(key, None)

def send_daily_summary():
    try:
        tz = pytz.timezone('Asia/Krasnoyarsk')
        now = datetime.now(tz)
        today = now.strftime('%Y-%m-%d')
        
        state, _ = get_daily_state()
        day_state = state.get(today, {"reported": [], "checked": [], "photos": []})
        reported = day_state.get("reported", [])
        checked = day_state.get("checked", [])
        
        photos = load_data(PHOTOS_FILE, [])
        today_photos = [p for p in photos if p["date"] == today]
        
        msg = f"📊 ОТЧЁТ ЗА {now.strftime('%d.%m.%Y')}\n\n"
        if not reported:
            msg += "✅ Брак не зафиксирован.\n"
        else:
            msg += "❌ Зафиксирован брак:\n"
            for item in reported:
                msg += f"• {item}\n"
        msg += f"\n📝 Всего проверено позиций: {len(checked)}"
        if today_photos:
            msg += f"\n📸 Сделано фото: {len(today_photos)}"
        
        send_message(CHAT_ID, msg)
    except Exception as e:
        print(f"Ошибка при отправке отчёта: {e}")

# ====== ПЛАНИРОВЩИК ======
def scheduler():
    tz = pytz.timezone('Asia/Krasnoyarsk')
    while True:
        now = datetime.now(tz)
        if now.hour == 8 and now.minute == 0:
            send_check_message("08:00")
            time.sleep(60)
        elif now.hour == 15 and now.minute == 0:
            send_check_message("15:00")
            time.sleep(60)
        elif now.hour == 23 and now.minute == 0:
            send_check_message("23:00")
            time.sleep(60)
        elif now.hour == 23 and now.minute == 30:
            send_daily_summary()
            time.sleep(60)
        check_pending_reminders()
        time.sleep(30)

# ====== ФУНКЦИИ БОТА ======
def show_photo_menu(chat_id, username=""):
    state, today = get_daily_state()
    reported = state[today].get("reported", [])
    available_products = [p for p in PHOTO_PRODUCTS if p not in reported]
    
    markup = telebot.types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    if not available_products:
        markup.add("📊 Закончить проверку")
        send_message(chat_id, "✅ Все продукты уже зафиксированы!", reply_markup=markup)
        return
    
    for i in range(0, len(available_products), 2):
        if i+1 < len(available_products):
            markup.add(available_products[i], available_products[i+1])
        else:
            markup.add(available_products[i])
    
    markup.add("✅ Испорченных товаров нет", "📊 Закончить проверку")
    
    status = f"📸 Уже зафиксировано: {', '.join(reported) if reported else 'пока нет'}"
    send_message(chat_id, f"Выбери продукт для фото:\n{status}", reply_markup=markup)

@bot.message_handler(commands=['photo'])
def photo_session_start(message):
    chat_id = message.chat.id
    for key in list(pending_reminders.keys()):
        pending_reminders.pop(key, None)
    user_state[chat_id] = {
        "mode": "photo_session",
        "reported": [],
        "username": message.from_user.first_name
    }
    show_photo_menu(chat_id, message.from_user.first_name)

@bot.message_handler(commands=['stats'])
def stats_command(message):
    markup = telebot.types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.add("📅 Сегодня", "📆 Неделя", "📅 Месяц", "❌ Отмена")
    bot.reply_to(message, "📊 Выбери период для статистики:", reply_markup=markup)
    user_state[message.chat.id] = {"mode": "waiting_stats_period"}

@bot.message_handler(commands=['archive'])
def archive_command(message):
    markup = telebot.types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=3)
    tz = pytz.timezone('Asia/Krasnoyarsk')
    for i in range(5):
        date = (datetime.now(tz) - timedelta(days=i)).strftime('%Y-%m-%d')
        markup.add(date)
    markup.add("❌ Отмена")
    bot.reply_to(message, "📁 Выбери дату для просмотра архива:", reply_markup=markup)
    user_state[message.chat.id] = {"mode": "waiting_archive_date"}

@bot.message_handler(commands=['start'])
def start(message):
    bot.reply_to(message,
        "👋 Привет! Я бот для проверки фруктов и овощей.\n\n"
        "📅 График проверок (Красноярское время):\n"
        "🌅 8:00 — утренняя проверка (полный список)\n"
        "☀️ 15:00 — дневная проверка (только непроверенное)\n"
        "🌙 23:00 — ночная проверка (итог + проблемные места)\n\n"
        "📸 Процесс фотофиксации брака:\n"
        "1. Нажми /photo\n"
        "2. Выбирай продукты с браком\n"
        "3. Отправляй фото\n"
        "4. Когда всё — нажми 'Закончить проверку'\n\n"
        "📊 Команды:\n"
        "/check - список на сегодня\n"
        "/photo - начать фотофиксацию\n"
        "/stats - статистика\n"
        "/archive - архив фото\n"
        "/help - помощь")

@bot.message_handler(commands=['check'])
def check_now(message):
    tz = pytz.timezone('Asia/Krasnoyarsk')
    now = datetime.now(tz)
    weekday = now.weekday()
    day_names = ["ПН", "ВТ", "СР", "ЧТ", "ПТ", "СБ", "ВС"]
    
    hour = now.hour
    if hour < 12:
        check_time = "08:00"
    elif hour < 19:
        check_time = "15:00"
    else:
        check_time = "23:00"
    
    products = get_products_for_daily_check(check_time)
    
    msg = f"📋 СПИСОК НА {day_names[weekday]} ({check_time}):\n\n"
    msg += "🔥 Нужно проверить:\n"
    for item in products["base"]:
        msg += f"• {item}\n"
    
    if products.get("warm"):
        msg += "\n🌡️ ТЁПЛАЯ ПОЛКА:\n"
        for item in products["warm"]:
            msg += f"• {item}\n"
    
    if products.get("extra"):
        msg += f"\n➕ Дополнительно:\n"
        for item in products["extra"]:
            msg += f"• {item}\n"
    
    state, _ = get_daily_state()
    reported = state[now.strftime('%Y-%m-%d')].get("reported", [])
    if reported:
        msg += f"\n⚠️ Уже зафиксирован брак: {', '.join(reported)}"
    
    msg += "\n\n📸 Команда /photo — начать фотофиксацию"
    
    bot.reply_to(message, msg)

@bot.message_handler(commands=['help'])
def help_cmd(message):
    bot.reply_to(message,
        "/start - приветствие и график\n"
        "/check - список на сегодня\n"
        "/photo - начать фотофиксацию\n"
        "/stats - статистика\n"
        "/archive - архив фото\n"
        "/help - помощь")

@bot.message_handler(func=lambda message: True)
def handle_text(message):
    chat_id = message.chat.id
    text = message.text
    
    if chat_id in user_state:
        mode = user_state[chat_id].get("mode")
        
        if mode == "photo_session":
            if text == "✅ Испорченных товаров нет":
                for product in BASE_DAILY + WARM_PRODUCTS:
                    update_daily_state(product, "checked")
                user_state.pop(chat_id, None)
                bot.reply_to(message, "✅ Отлично! Брак не обнаружен. Проверка окончена.", reply_markup=telebot.types.ReplyKeyboardRemove())
                return
            
            if text == "📊 Закончить проверку":
                reported = user_state[chat_id].get("reported", [])
                summary = "📋 ИТОГ ПРОВЕРКИ:\n\n"
                summary += f"{'Зафиксирован брак:\n' + chr(10).join(f'• {item}' for item in reported) if reported else 'Брак не зафиксирован.'}"
                
                tz = pytz.timezone('Asia/Krasnoyarsk')
                now = datetime.now(tz)
                send_message(CHAT_ID, f"📸 Завершена фотофиксация\n👤 {user_state[chat_id].get('username', 'Сотрудник')}\n📅 {now.strftime('%d.%m.%Y %H:%M')}\n\n{summary}")
                
                bot.reply_to(message, f"✅ Проверка завершена!\n\n{summary}", reply_markup=telebot.types.ReplyKeyboardRemove())
                user_state.pop(chat_id, None)
                return
            
            if text in PHOTO_PRODUCTS:
                state, today = get_daily_state()
                if text in state[today].get("reported", []):
                    bot.reply_to(message, f"⚠️ {text} уже был зафиксирован сегодня")
                    show_photo_menu(chat_id, user_state[chat_id].get("username", ""))
                    return
                user_state[chat_id]["waiting_for"] = text
                bot.reply_to(message, f"📸 Отправь фото {text}", reply_markup=telebot.types.ReplyKeyboardRemove())
                return
        
        elif mode == "waiting_stats_period":
            tz = pytz.timezone('Asia/Krasnoyarsk')
            now = datetime.now(tz)
            
            if text == "📅 Сегодня":
                period = (now.strftime('%Y-%m-%d'), now.strftime('%Y-%m-%d'), "сегодня")
            elif text == "📆 Неделя":
                period = ((now - timedelta(days=7)).strftime('%Y-%m-%d'), now.strftime('%Y-%m-%d'), "последние 7 дней")
            elif text == "📅 Месяц":
                period = ((now - timedelta(days=30)).strftime('%Y-%m-%d'), now.strftime('%Y-%m-%d'), "последние 30 дней")
            elif text == "❌ Отмена":
                user_state.pop(chat_id, None)
                bot.reply_to(message, "❌ Отменено", reply_markup=telebot.types.ReplyKeyboardRemove())
                return
            else:
                bot.reply_to(message, "Пожалуйста, выбери из меню")
                return
            
            stats = get_stats_period(period[0], period[1])
            if not stats:
                msg = f"📊 За {period[2]} брак не зафиксирован."
            else:
                total = sum(stats.values())
                msg = f"📊 СТАТИСТИКА ЗА {period[2].upper()}\n\nВсего случаев брака: {total}\n\nПо продуктам:\n"
                for product, count in sorted(stats.items(), key=lambda x: x[1], reverse=True):
                    msg += f"{product}: {count} ({count/total*100:.1f}%)\n"
            
            bot.reply_to(message, msg, reply_markup=telebot.types.ReplyKeyboardRemove())
            user_state.pop(chat_id, None)
        
        elif mode == "waiting_archive_date":
            if text == "❌ Отмена":
                user_state.pop(chat_id, None)
                bot.reply_to(message, "❌ Отменено", reply_markup=telebot.types.ReplyKeyboardRemove())
                return
            
            photos = load_data(PHOTOS_FILE, [])
            day_photos = [p for p in photos if p["date"] == text]
            
            if not day_photos:
                bot.reply_to(message, f"📁 За {text} фото не найдено")
            else:
                bot.reply_to(message, f"📁 Найдено {len(day_photos)} фото за {text}. Отправляю...")
                for photo in day_photos[:10]:
                    try:
                        send_photo(chat_id, photo["photo_id"], caption=f"📦 {photo['product']}\n📅 {photo['time']}\n👤 {photo['username']}")
                    except:
                        pass
                if len(day_photos) > 10:
                    bot.send_message(chat_id, f"Показаны первые 10 из {len(day_photos)} фото")
            
            user_state.pop(chat_id, None)
    
    else:
        bot.reply_to(message, "Используй команды: /start /check /photo /stats /archive /help")

@bot.message_handler(content_types=['photo'])
def handle_photo(message):
    chat_id = message.chat.id
    
    if chat_id in user_state and user_state[chat_id].get("mode") == "photo_session" and "waiting_for" in user_state[chat_id]:
        product = user_state[chat_id]["waiting_for"]
        username = user_state[chat_id].get("username", "Сотрудник")
        
        state, today = get_daily_state()
        if product in state[today].get("reported", []):
            bot.reply_to(message, f"⚠️ {product} уже был зафиксирован сегодня")
            user_state[chat_id].pop("waiting_for", None)
            show_photo_menu(chat_id, username)
            return
        
        if product not in user_state[chat_id]["reported"]:
            user_state[chat_id]["reported"].append(product)
        
        file_id = message.photo[-1].file_id
        
        tz = pytz.timezone('Asia/Krasnoyarsk')
        now = datetime.now(tz)
        caption = f"📦 {product}\n📅 {now.strftime('%d.%m.%Y %H:%M')}\n👤 {username}"
        if message.caption:
            caption += f"\n💬 {message.caption}"
        
        send_photo(CHAT_ID, file_id, caption=caption)
        add_photo_record(product, username, file_id, message.caption or "")
        
        bot.reply_to(message, f"✅ Фото {product} отправлено!")
        user_state[chat_id].pop("waiting_for", None)
        show_photo_menu(chat_id, username)
    else:
        bot.reply_to(message, "Сначала нажми /photo и выбери продукт")

# ====== ЗАПУСК ======
if __name__ == "__main__":
    thread = threading.Thread(target=scheduler)
    thread.daemon = True
    thread.start()
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
