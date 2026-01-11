import os
import logging
import sqlite3
import json
from datetime import datetime
from typing import Optional, Dict, List
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes
from dotenv import load_dotenv


load_dotenv()


logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)


BOT_TOKEN = os.getenv('BOT_TOKEN', '8520425217:AAHfyuaeRmZRmILI4EW6TEVE8iAatAi51MA')
# Принудительно устанавливаем UsmanoffCode как администратора
ADMIN_USERNAME_RAW = os.getenv('ADMIN_USERNAME', 'UsmanoffCode')

# Нормализация имени администратора (извлечение из URL, если нужно)
def normalize_admin_username(username: str) -> str:
    """Извлекает имя пользователя из URL или возвращает как есть"""
    if not username:
        return 'UsmanoffCode'
    # Если это URL, извлекаем имя пользователя
    if 't.me/' in username:
        username = username.split('t.me/')[-1].split('/')[0].split('?')[0]
    # Убираем @ и пробелы
    username = username.replace('@', '').strip()
    return username if username else 'UsmanoffCode'

# Принудительно устанавливаем UsmanoffCode как администратора
ADMIN_USERNAME = 'UsmanoffCode'

# Форматированное имя администратора для отображения в текстах (с @)
ADMIN_USERNAME_DISPLAY = f"@{ADMIN_USERNAME}" if ADMIN_USERNAME else "@UsmanoffCode"  


user_stats = {}
DB_NAME = 'bot_database.db'


# ==================== ФУНКЦИИ БАЗЫ ДАННЫХ ====================

def init_database():
    """Инициализация базы данных и создание таблиц"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    # Таблица пользователей
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            last_name TEXT,
            language_code TEXT,
            is_bot INTEGER DEFAULT 0,
            first_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Таблица событий (все действия пользователей)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            event_type TEXT NOT NULL,
            event_action TEXT,
            event_data TEXT,
            source TEXT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (user_id)
        )
    ''')
    
    # Индексы для быстрого поиска
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_events_user_id ON events(user_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events(timestamp)')
    
    conn.commit()
    conn.close()
    logger.info("База данных инициализирована")


def get_or_create_user(user_id: int, username: Optional[str] = None, 
                      first_name: Optional[str] = None, 
                      last_name: Optional[str] = None,
                      language_code: Optional[str] = None,
                      is_bot: bool = False) -> int:
    """Получить или создать пользователя"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT user_id FROM users WHERE user_id = ?
    ''', (user_id,))
    
    user = cursor.fetchone()
    
    if user is None:
        # Создаем нового пользователя
        cursor.execute('''
            INSERT INTO users (user_id, username, first_name, last_name, language_code, is_bot, first_seen, last_seen)
            VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
        ''', (user_id, username, first_name, last_name, language_code, 1 if is_bot else 0))
        logger.info(f"Создан новый пользователь: {user_id} (@{username})")
    else:
        # Обновляем время последнего визита
        cursor.execute('''
            UPDATE users 
            SET last_seen = CURRENT_TIMESTAMP,
                username = COALESCE(?, username),
                first_name = COALESCE(?, first_name),
                last_name = COALESCE(?, last_name),
                language_code = COALESCE(?, language_code)
            WHERE user_id = ?
        ''', (username, first_name, last_name, language_code, user_id))
    
    conn.commit()
    conn.close()
    return user_id


def log_event(user_id: int, event_type: str, event_action: Optional[str] = None,
             event_data: Optional[Dict] = None, source: str = 'telegram'):
    """Записать событие в базу данных"""
    try:
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        
        event_data_str = None
        if event_data:
            event_data_str = json.dumps(event_data, ensure_ascii=False)
        
        cursor.execute('''
            INSERT INTO events (user_id, event_type, event_action, event_data, source, timestamp)
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ''', (user_id, event_type, event_action, event_data_str, source))
        
        conn.commit()
        conn.close()
    except Exception as e:
        logger.error(f"Ошибка при записи события: {e}")


def get_user_stats(user_id: Optional[int] = None) -> Dict:
    """Получить статистику по пользователю или общую статистику"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    if user_id:
        # Статистика конкретного пользователя
        cursor.execute('''
            SELECT COUNT(*) FROM events WHERE user_id = ?
        ''', (user_id,))
        total_events = cursor.fetchone()[0]
        
        cursor.execute('''
            SELECT event_type, COUNT(*) as count 
            FROM events 
            WHERE user_id = ?
            GROUP BY event_type
        ''', (user_id,))
        events_by_type = dict(cursor.fetchall())
        
        cursor.execute('''
            SELECT * FROM users WHERE user_id = ?
        ''', (user_id,))
        user_data = cursor.fetchone()
        
        conn.close()
        
        return {
            'user_id': user_id,
            'total_events': total_events,
            'events_by_type': events_by_type,
            'user_data': user_data
        }
    else:
        # Общая статистика
        cursor.execute('SELECT COUNT(DISTINCT user_id) FROM users')
        total_users = cursor.fetchone()[0]
        
        cursor.execute('SELECT COUNT(*) FROM events')
        total_events = cursor.fetchone()[0]
        
        cursor.execute('''
            SELECT event_type, COUNT(*) as count 
            FROM events 
            GROUP BY event_type
            ORDER BY count DESC
        ''')
        events_by_type = dict(cursor.fetchall())
        
        cursor.execute('''
            SELECT event_action, COUNT(*) as count 
            FROM events 
            WHERE event_action IS NOT NULL
            GROUP BY event_action
            ORDER BY count DESC
            LIMIT 10
        ''')
        top_actions = cursor.fetchall()
        
        conn.close()
        
        return {
            'total_users': total_users,
            'total_events': total_events,
            'events_by_type': events_by_type,
            'top_actions': top_actions
        }


def get_recent_events(limit: int = 50) -> List[Dict]:
    """Получить последние события"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT e.*, u.username, u.first_name
        FROM events e
        LEFT JOIN users u ON e.user_id = u.user_id
        ORDER BY e.timestamp DESC
        LIMIT ?
    ''', (limit,))
    
    events = []
    for row in cursor.fetchall():
        events.append({
            'id': row[0],
            'user_id': row[1],
            'event_type': row[2],
            'event_action': row[3],
            'event_data': row[4],
            'source': row[5],
            'timestamp': row[6],
            'username': row[7],
            'first_name': row[8]
        })
    
    conn.close()
    return events


def get_user_events(user_id: int, limit: int = 50) -> List[Dict]:
    """Получить события конкретного пользователя"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT * FROM events
        WHERE user_id = ?
        ORDER BY timestamp DESC
        LIMIT ?
    ''', (user_id, limit))
    
    events = []
    for row in cursor.fetchall():
        events.append({
            'id': row[0],
            'user_id': row[1],
            'event_type': row[2],
            'event_action': row[3],
            'event_data': row[4],
            'source': row[5],
            'timestamp': row[6]
        })
    
    conn.close()
    return events


# ==================== КОНЕЦ ФУНКЦИЙ БАЗЫ ДАННЫХ ====================  


BRAND_PHILOSOPHY = {
    'no_ai': 'Мы не используем нейросети для генерации сайтов. Только ручной код для максимальной стабильности.',
    'responsibility': 'Мы не просто рисуем картинку, а создаем работающий инструмент. Айти — это стабильность, а не везение.',
    'full_cycle': 'В цену уже включено всё: разработка + хостинг + домен. Клиент платит один раз за готовый результат под ключ.',
    'transparency': 'Без скрытых платежей. Мы объясняем новичкам каждый этап.',
    'support_24_7': 'Я на связи 24/7. Помогу с выбором хостинга и домена, подскажу где купить дешевле всего.',
    'hosting_help': 'Помогу выбрать и купить хостинг и домен по лучшей цене. Знаю все проверенные варианты.'
}


SERVICES = {
    'bot': {
        'name': 'Telegram бот',
        'price_usd': '50$',
        'price_uzs': '650 000 сум',
        'includes': ['Профессиональная разработка', 'Настройка и деплой', 'Интеграция с API', 'Тестирование и оптимизация', 'Техническая поддержка', 'Документация']
    },
    'landing': {
        'name': 'Лендинг (одностраничник)',
        'price_usd': '95$',
        'price_uzs': '1 250 000 сум',
        'includes': ['Профессиональная разработка', 'Настройка хостинга', 'Регистрация и настройка домена', 'Загрузка на сервер', 'Тестирование и оптимизация', 'Техническая поддержка']
    },
    'multipage': {
        'name': 'Многостраничный сайт',
        'price_usd': '180$',
        'price_uzs': '2 350 000 сум',
        'includes': ['Профессиональная разработка', 'Настройка хостинга', 'Регистрация и настройка домена', 'Загрузка на сервер', 'Тестирование и оптимизация', 'Техническая поддержка']
    }
}


TECHNOLOGIES = {
    'frontend': ['HTML5', 'CSS3', 'JavaScript (ES6+)', 'Responsive Design', 'Mobile-First подход'],
    'performance': ['Оптимизация скорости загрузки', 'Минификация кода', 'Оптимизация изображений', 'Lazy Loading'],
    'quality': ['Валидная разметка', 'Семантический HTML', 'Кроссбраузерная совместимость', 'SEO-оптимизация']
}


TIMELINE = {
    'bot': '2-3 рабочих дня',
    'landing': '3-5 рабочих дней',
    'multipage': '7-10 рабочих дней',
    'stages': [
        'День 1: Обсуждение и планирование',
        'День 2-3: Разработка и тестирование',
        'День 3: Деплой и запуск'
    ]
}


GUARANTEES = [
    '✅ Гарантия работоспособности сайта',
    '✅ Исправление ошибок в течение 30 дней после запуска',
    '✅ Техническая поддержка по настройке',
    '✅ Помощь с хостингом и доменом',
    '✅ Чистый код без "мусора"',
    '✅ Полная прозрачность процесса'
]


FAQ = [
    {
        'question': 'Сколько времени занимает разработка?',
        'answer': 'Telegram бот: 2-3 дня. Лендинг: 3-5 дней. Многостраничный сайт: 7-10 дней. Все зависит от сложности проекта.'
    },
    {
        'question': 'Нужно ли мне покупать хостинг отдельно?',
        'answer': 'Нет! Хостинг и домен уже включены в стоимость. Мы всё настроим под ключ.'
    },
    {
        'question': 'Можно ли изменить дизайн после запуска?',
        'answer': 'Да, в течение 30 дней после запуска мы исправим любые ошибки и внесем правки.'
    },
    {
        'question': 'Вы используете конструкторы?',
        'answer': 'Нет! Только ручной код. Никаких Tilda, Wix или WordPress. Чистый HTML/CSS/JS.'
    },
    {
        'question': 'Сайт будет работать на мобильных?',
        'answer': 'Конечно! Все наши сайты адаптивные и отлично работают на любых устройствах.'
    },
    {
        'question': 'Как происходит оплата?',
        'answer': 'Обсудим удобный для вас способ оплаты. Обычно 50% предоплата, 50% после запуска.'
    }
]


def create_keyboard(include_webapp=True):
    """Создает клавиатуру с кнопками"""
    webapp_domain = os.getenv('WEBAPP_DOMAIN', 'serene-piroshki-bf5287.netlify.app')
    
    keyboard = []
    
    
    if include_webapp and webapp_domain and webapp_domain != 'your-domain.com':
        webapp_url = f"https://{webapp_domain}/"
        logger.info(f"Добавлена кнопка Web App: {webapp_url}")
        keyboard.append([InlineKeyboardButton(
            "🌐 Открыть сайт Usmanoff Code",
            web_app=WebAppInfo(url=webapp_url)
        )])
    else:
        logger.warning(f"Web App кнопка не добавлена. Домен: {webapp_domain}")
    
    
    admin_username_clean = ADMIN_USERNAME.replace('@', '').strip()
    admin_url = f"https://t.me/{admin_username_clean}"
    logger.info(f"Создана ссылка на администратора: {admin_url}")
    
    keyboard.append([InlineKeyboardButton(
        "💬 Написать администратору", 
        url=admin_url
    )])
    
    return InlineKeyboardMarkup(keyboard)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /start"""
    user = update.effective_user
    user_id = user.id
    
    # Сохраняем пользователя в БД
    get_or_create_user(
        user_id=user_id,
        username=user.username,
        first_name=user.first_name,
        last_name=user.last_name,
        language_code=user.language_code,
        is_bot=user.is_bot
    )
    
    # Логируем команду
    log_event(user_id, 'command', '/start', {'command': '/start'}, 'telegram')
    
    # Обновляем статистику (для обратной совместимости)
    if user_id not in user_stats:
        user_stats[user_id] = {'commands_used': 0, 'first_seen': update.message.date}
    user_stats[user_id]['commands_used'] = user_stats[user_id].get('commands_used', 0) + 1
    
    logger.info(f"Команда /start от пользователя {user.first_name}. ADMIN_USERNAME = {ADMIN_USERNAME}")
    
    greeting = "Ассаляму алейкум" if user.language_code == 'uz' or user.language_code == 'ru' else "Здравствуйте"
    
    welcome_message = f"""{greeting}, {user.first_name}!

Я — официальный AI-ассистент проекта **Usmanoff Code**.

Мы создаем сайты ручной работы: чистый код, логика и структура. Без нейросетей, только стабильность и ответственность за результат.

📋 **Наши услуги:**
• Telegram бот: 50$ / 650 000 сум
• Лендинг (одностраничник): 95$ / 1 250 000 сум
• Многостраничный сайт: 180$ / 2 350 000 сум

✅ В стоимость входит: разработка + хостинг + домен + поддержка

💬 **Я на связи 24/7** — помогу с выбором хостинга и домена, подскажу где купить дешевле всего.

📌 **Доступные команды:**
/help - Список всех команд
/calc - Калькулятор стоимости
/faq - Часто задаваемые вопросы
/timeline - Сроки выполнения
/guarantee - Наши гарантии
/tech - Используемые технологии

Нажмите кнопку ниже, чтобы узнать больше и оформить заказ."""

    
    reply_markup = create_keyboard(include_webapp=True)
    
    await update.message.reply_text(
        welcome_message,
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /help"""
    user = update.effective_user
    user_id = user.id
    
    get_or_create_user(user_id, user.username, user.first_name, user.last_name, user.language_code, user.is_bot)
    log_event(user_id, 'command', '/help', {'command': '/help'}, 'telegram')
    
    help_text = """📚 **Доступные команды:**

/start - Главное меню
/help - Список всех команд
/calc - Калькулятор стоимости
/faq - Часто задаваемые вопросы
/timeline - Сроки выполнения заказов
/guarantee - Наши гарантии
/tech - Используемые технологии

💬 **Или просто напишите вопрос** — я постараюсь помочь!

Для оформления заказа напишите администратору: {ADMIN_USERNAME_DISPLAY}"""
    
    reply_markup = create_keyboard(include_webapp=True)
    await update.message.reply_text(
        help_text.format(ADMIN_USERNAME_DISPLAY=ADMIN_USERNAME_DISPLAY),
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )


async def calc_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /calc - калькулятор стоимости"""
    user = update.effective_user
    user_id = user.id
    
    get_or_create_user(user_id, user.username, user.first_name, user.last_name, user.language_code, user.is_bot)
    log_event(user_id, 'command', '/calc', {'command': '/calc'}, 'telegram')
    
    if user_id not in user_stats:
        user_stats[user_id] = {'commands_used': 0, 'first_seen': update.message.date}
    user_stats[user_id]['commands_used'] = user_stats[user_id].get('commands_used', 0) + 1
    
    calc_text = """💰 **Калькулятор стоимости:**

Выберите тип проекта:

**1. Telegram бот**
   • Цена: 50$ / 650 000 сум
   • Срок: 2-3 рабочих дня
   • Всё включено: разработка + деплой + документация

**2. Лендинг (одностраничник)**
   • Цена: 95$ / 1 250 000 сум
   • Срок: 3-5 рабочих дней
   • Всё включено: разработка + хостинг + домен

**3. Многостраничный сайт**
   • Цена: 180$ / 2 350 000 сум
   • Срок: 7-10 рабочих дней
   • Всё включено: разработка + хостинг + домен

💡 **Дополнительные услуги:**
• SEO-оптимизация: +20$
• Интеграция аналитики: +15$
• Дополнительные страницы: +30$ за страницу

💬 Для точного расчета напишите администратору: {ADMIN_USERNAME_DISPLAY}
Он учтет все ваши требования и предложит оптимальное решение."""
    
    reply_markup = create_keyboard(include_webapp=True)
    await update.message.reply_text(
        calc_text.format(ADMIN_USERNAME_DISPLAY=ADMIN_USERNAME_DISPLAY),
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )


async def faq_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /faq"""
    user = update.effective_user
    user_id = user.id
    
    get_or_create_user(user_id, user.username, user.first_name, user.last_name, user.language_code, user.is_bot)
    log_event(user_id, 'command', '/faq', {'command': '/faq'}, 'telegram')
    
    faq_text = "❓ **Часто задаваемые вопросы:**\n\n"
    
    for i, item in enumerate(FAQ, 1):
        faq_text += f"**{i}. {item['question']}**\n{item['answer']}\n\n"
    
    faq_text += f"💬 **Остались вопросы?** Напишите администратору: {ADMIN_USERNAME_DISPLAY}"
    
    reply_markup = create_keyboard(include_webapp=True)
    await update.message.reply_text(
        faq_text,
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )


async def timeline_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /timeline"""
    user = update.effective_user
    user_id = user.id
    
    get_or_create_user(user_id, user.username, user.first_name, user.last_name, user.language_code, user.is_bot)
    log_event(user_id, 'command', '/timeline', {'command': '/timeline'}, 'telegram')
    
    timeline_text = f"""⏱️ **Сроки выполнения:**

🤖 **Telegram бот:** {TIMELINE['bot']}
📄 **Лендинг (одностраничник):** {TIMELINE['landing']}
🌐 **Многостраничный сайт:** {TIMELINE['multipage']}

**Этапы работы:**
"""
    
    for stage in TIMELINE['stages']:
        timeline_text += f"• {stage}\n"
    
    timeline_text += f"\n💡 *Сроки могут варьироваться в зависимости от сложности проекта*\n\n💬 Вопросы по срокам? Напишите: {ADMIN_USERNAME_DISPLAY}"
    
    reply_markup = create_keyboard(include_webapp=True)
    await update.message.reply_text(
        timeline_text,
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )


async def guarantee_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /guarantee"""
    user = update.effective_user
    user_id = user.id
    
    get_or_create_user(user_id, user.username, user.first_name, user.last_name, user.language_code, user.is_bot)
    log_event(user_id, 'command', '/guarantee', {'command': '/guarantee'}, 'telegram')
    
    guarantee_text = "🛡️ **Наши гарантии:**\n\n"
    
    for guarantee in GUARANTEES:
        guarantee_text += f"{guarantee}\n"
    
    guarantee_text += f"\n{BRAND_PHILOSOPHY['transparency']}\n\n💬 **Вопросы?** Напишите: {ADMIN_USERNAME_DISPLAY}"
    
    reply_markup = create_keyboard(include_webapp=True)
    await update.message.reply_text(
        guarantee_text,
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )


async def tech_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /tech"""
    user = update.effective_user
    user_id = user.id
    
    get_or_create_user(user_id, user.username, user.first_name, user.last_name, user.language_code, user.is_bot)
    log_event(user_id, 'command', '/tech', {'command': '/tech'}, 'telegram')
    
    tech_text = """⚙️ **Используемые технологии:**

**Frontend:**
"""
    
    for tech in TECHNOLOGIES['frontend']:
        tech_text += f"• {tech}\n"
    
    tech_text += "\n**Производительность:**\n"
    for tech in TECHNOLOGIES['performance']:
        tech_text += f"• {tech}\n"
    
    tech_text += "\n**Качество кода:**\n"
    for tech in TECHNOLOGIES['quality']:
        tech_text += f"• {tech}\n"
    
    tech_text += f"\n{BRAND_PHILOSOPHY['no_ai']}\n\n💬 **Вопросы по технологиям?** Напишите: {ADMIN_USERNAME_DISPLAY}"
    
    reply_markup = create_keyboard(include_webapp=True)
    await update.message.reply_text(
        tech_text,
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /stats - статистика бота (только для администратора)"""
    user = update.effective_user
    user_id = user.id
    username = user.username
    
    # Проверка на администратора (только по username)
    admin_username_clean = ADMIN_USERNAME.replace('@', '').strip().lower()
    if not username or username.lower() != admin_username_clean:
        await update.message.reply_text(
            "Эта команда доступна только администратору.",
            parse_mode='Markdown'
        )
        return
    
    # Логируем запрос статистики
    log_event(user_id, 'command', '/stats', {'command': '/stats'}, 'telegram')
    
    # Получаем статистику из БД
    stats = get_user_stats()
    recent_events = get_recent_events(limit=10)
    
    stats_text = f"""📊 **Детальная статистика бота:**

👥 Всего пользователей: {stats.get('total_users', 0)}
📝 Всего событий: {stats.get('total_events', 0)}

**По типам событий:**
"""
    
    for event_type, count in stats.get('events_by_type', {}).items():
        stats_text += f"• {event_type}: {count}\n"
    
    stats_text += f"\n**Топ действий:**\n"
    for action, count in stats.get('top_actions', [])[:5]:
        stats_text += f"• {action}: {count}\n"
    
    stats_text += "\n**Последние 5 событий:**\n"
    for event in recent_events[:5]:
        user_info = f"@{event['username']}" if event['username'] else event['first_name'] or f"ID:{event['user_id']}"
        stats_text += f"• {user_info}: {event['event_type']} - {event['event_action'] or 'N/A'}\n"
    
    stats_text += "\n💡 Используйте /recent для подробного лога событий"
    
    await update.message.reply_text(
        stats_text,
        parse_mode='Markdown'
    )


async def recent_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /recent - последние события (только для администратора)"""
    user = update.effective_user
    user_id = user.id
    username = user.username
    
    # Проверка на администратора (только по username)
    admin_username_clean = ADMIN_USERNAME.replace('@', '').strip().lower()
    if not username or username.lower() != admin_username_clean:
        await update.message.reply_text(
            "Эта команда доступна только администратору.",
            parse_mode='Markdown'
        )
        return
    
    log_event(user_id, 'command', '/recent', {'command': '/recent'}, 'telegram')
    
    recent_events = get_recent_events(limit=20)
    
    if not recent_events:
        await update.message.reply_text("📋 Событий пока нет.")
        return
    
    events_text = "📋 **Последние 20 событий:**\n\n"
    
    for i, event in enumerate(recent_events, 1):
        user_info = f"@{event['username']}" if event['username'] else event['first_name'] or f"ID:{event['user_id']}"
        timestamp = event['timestamp'].split(' ')[1] if ' ' in event['timestamp'] else event['timestamp'][:19]
        events_text += f"{i}. [{timestamp}] {user_info}\n"
        events_text += f"   • {event['event_type']}: {event['event_action'] or 'N/A'}\n"
        events_text += f"   • Источник: {event['source']}\n\n"
    
    await update.message.reply_text(events_text, parse_mode='Markdown')


async def database_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /database - полная информация о базе данных (только для администратора)"""
    user = update.effective_user
    user_id = user.id
    username = user.username
    
    # Проверка на администратора (только по username)
    admin_username_clean = ADMIN_USERNAME.replace('@', '').strip().lower()
    if not username or username.lower() != admin_username_clean:
        await update.message.reply_text(
            "Эта команда доступна только администратору.",
            parse_mode='Markdown'
        )
        return
    
    log_event(user_id, 'command', '/database', {'command': '/database'}, 'telegram')
    
    # Получаем полную статистику
    stats = get_user_stats()
    recent_events = get_recent_events(limit=50)
    
    # Подсчитываем статистику по пользователям
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    # Топ пользователей по активности
    cursor.execute('''
        SELECT u.user_id, u.username, u.first_name, COUNT(e.id) as event_count
        FROM users u
        LEFT JOIN events e ON u.user_id = e.user_id
        GROUP BY u.user_id
        ORDER BY event_count DESC
        LIMIT 10
    ''')
    top_users = cursor.fetchall()
    
    # Статистика по командам
    cursor.execute('''
        SELECT event_action, COUNT(*) as count
        FROM events
        WHERE event_type = 'command' AND event_action IS NOT NULL
        GROUP BY event_action
        ORDER BY count DESC
        LIMIT 15
    ''')
    top_commands = cursor.fetchall()
    
    # Статистика по источникам
    cursor.execute('''
        SELECT source, COUNT(*) as count
        FROM events
        GROUP BY source
        ORDER BY count DESC
    ''')
    sources_stats = cursor.fetchall()
    
    # Статистика за сегодня
    cursor.execute('''
        SELECT COUNT(*) as count
        FROM events
        WHERE DATE(timestamp) = DATE('now')
    ''')
    today_events = cursor.fetchone()[0]
    
    conn.close()
    
    # Формируем ответ
    db_text = "🗄️ **БАЗА ДАННЫХ БОТА**\n\n"
    db_text += f"📊 **Общая статистика:**\n"
    db_text += f"👥 Всего пользователей: {stats.get('total_users', 0)}\n"
    db_text += f"📝 Всего событий: {stats.get('total_events', 0)}\n"
    db_text += f"📅 Событий сегодня: {today_events}\n\n"
    
    db_text += f"**📈 Топ-10 активных пользователей:**\n"
    for i, (uid, uname, fname, count) in enumerate(top_users, 1):
        user_display = f"@{uname}" if uname else (fname or f"ID:{uid}")
        db_text += f"{i}. {user_display} — {count} действий\n"
    
    db_text += f"\n**🎯 Топ команд:**\n"
    for cmd, count in top_commands[:10]:
        db_text += f"• {cmd}: {count}\n"
    
    db_text += f"\n**📱 По источникам:**\n"
    for source, count in sources_stats:
        db_text += f"• {source}: {count}\n"
    
    db_text += f"\n**📋 По типам событий:**\n"
    for event_type, count in stats.get('events_by_type', {}).items():
        db_text += f"• {event_type}: {count}\n"
    
    db_text += f"\n**🕐 Последние 10 действий:**\n"
    for i, event in enumerate(recent_events[:10], 1):
        user_info = f"@{event['username']}" if event['username'] else event['first_name'] or f"ID:{event['user_id']}"
        time_str = event['timestamp'].split(' ')[1][:5] if ' ' in event['timestamp'] else event['timestamp'][11:16]
        action = event['event_action'] or event['event_type']
        db_text += f"{i}. [{time_str}] {user_info}: {action}\n"
    
    db_text += f"\n💡 Используйте /recent для подробного лога"
    
    # Разбиваем на части, если сообщение слишком длинное
    if len(db_text) > 4000:
        parts = [db_text[i:i+4000] for i in range(0, len(db_text), 4000)]
        for part in parts:
            await update.message.reply_text(part, parse_mode='Markdown')
    else:
        await update.message.reply_text(db_text, parse_mode='Markdown')


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик текстовых сообщений"""
    user = update.effective_user
    user_id = user.id
    
    # Сохраняем пользователя и логируем сообщение
    get_or_create_user(user_id, user.username, user.first_name, user.last_name, user.language_code, user.is_bot)
    log_event(user_id, 'message', 'text_message', {'text': update.message.text[:100]}, 'telegram')
    
    # Обновляем статистику
    if user_id not in user_stats:
        user_stats[user_id] = {'commands_used': 0, 'first_seen': update.message.date}
    user_stats[user_id]['commands_used'] = user_stats[user_id].get('commands_used', 0) + 1
    
    message_text = update.message.text.lower()
    
    
    if any(word in message_text for word in ['нейросеть', 'нейросети', 'ai', 'chatgpt', 'генерация', 'автоматически']):
        response = f"{BRAND_PHILOSOPHY['no_ai']}\n\n{BRAND_PHILOSOPHY['responsibility']}"
    
    elif any(word in message_text for word in ['цена', 'стоимость', 'сколько', 'price', 'cost']):
        response = f"""📋 **Наши услуги и цены:**

• **Telegram бот**: 50$ / 650 000 сум
• **Лендинг (одностраничник)**: 95$ / 1 250 000 сум
• **Многостраничный сайт**: 180$ / 2 350 000 сум

✅ **В стоимость входит:**
• Ручная разработка
• Настройка хостинга
• Настройка домена
• Загрузка на сервер
• Поддержка после запуска

{BRAND_PHILOSOPHY['full_cycle']}"""
    
    elif any(word in message_text for word in ['хостинг', 'домен', 'сервер', 'hosting', 'domain', 'купить', 'где купить', 'дешево']):
        response = f"""{BRAND_PHILOSOPHY['full_cycle']}

{BRAND_PHILOSOPHY['transparency']}

**Что такое хостинг?** — Это место, где хранится ваш сайт в интернете.

**Что такое домен?** — Это адрес вашего сайта (например, example.com).

💬 **Я на связи 24/7** и помогу:
• Выбрать лучший хостинг и домен
• Найти самые выгодные цены
• Подскажу где купить дешевле всего
• Настрою всё под ключ

Всё это уже включено в стоимость, доплачивать не нужно. Просто напишите мне!"""
    
    elif any(word in message_text for word in ['процесс', 'как', 'этапы', 'работа', 'process']):
        response = """🔧 **Процесс работы:**

1. Обсуждение задачи и функционала
2. Создание структуры и логики
3. Написание чистого кода (без мусора)
4. Настройка хостинга и домена
5. Тестирование и запуск

Мы не генерируем сайты кнопкой. Только ручная работа, чистый код, логика и структура."""
    
    elif any(word in message_text for word in ['заказ', 'оформить', 'купить', 'хочу', 'нужен', 'order']):
        response = f"""Отлично! Для оформления заказа и обсуждения деталей, пожалуйста, напишите администратору:

👉 {ADMIN_USERNAME_DISPLAY}

Он ответит на все ваши вопросы и поможет с выбором подходящего варианта."""
    
    elif any(word in message_text for word in ['конструктор', 'tilda', 'wix', 'wordpress']):
        response = f"""Нет, мы не используем конструкторы.

{BRAND_PHILOSOPHY['no_ai']}

Мы пишем чистый код вручную для максимальной стабильности и производительности."""
    
    elif any(word in message_text for word in ['привет', 'здравствуй', 'салам', 'ассаляму']):
        greeting = "Ассаляму алейкум" if any(word in message_text for word in ['салам', 'ассаляму']) else "Здравствуйте"
        response = f"""{greeting}!

Я консультирую по услугам разработки сайтов проекта Usmanoff Code.

Задайте вопрос или нажмите кнопку ниже, чтобы узнать больше."""
    
    elif any(word in message_text for word in ['портфолио', 'примеры', 'работы', 'кейсы', 'portfolio']):
        response = f"""🎨 **Примеры наших работ:**

Мы создаем сайты разных тематик с чистым кодом и адаптивным дизайном.

💡 **Хотите увидеть примеры?** 
Напишите администратору {ADMIN_USERNAME_DISPLAY} — он покажет портфолио и ответит на все вопросы!"""
    
    elif any(word in message_text for word in ['срок', 'время', 'долго', 'быстро', 'когда', 'timeline', 'deadline']):
        response = f"""⏱️ **Сроки выполнения:**

🤖 **Telegram бот:** {TIMELINE['bot']}
📄 **Лендинг:** {TIMELINE['landing']}
🌐 **Многостраничный сайт:** {TIMELINE['multipage']}

💡 *Сроки могут варьироваться в зависимости от сложности проекта*

Используйте команду /timeline для подробной информации."""
    
    elif any(word in message_text for word in ['гарантия', 'гарантии', 'обещание', 'guarantee', 'warranty']):
        response = "🛡️ **Наши гарантии:**\n\n" + "\n".join(GUARANTEES) + f"\n\nИспользуйте команду /guarantee для полного списка."
    
    elif any(word in message_text for word in ['технологии', 'технология', 'технологий', 'тех', 'tech', 'stack', 'языки', 'html', 'css', 'javascript']):
        response = f"""⚙️ **Используемые технологии:**

**Frontend:** HTML5, CSS3, JavaScript (ES6+)
**Подход:** Responsive Design, Mobile-First
**Качество:** Валидная разметка, SEO-оптимизация, кроссбраузерность

{BRAND_PHILOSOPHY['no_ai']}

Используйте команду /tech для подробной информации."""
    
    elif any(word in message_text for word in ['оплата', 'платеж', 'payment', 'pay', 'деньги', 'перевод']):
        response = f"""💳 **Оплата:**

Обычно работаем по схеме:
• 50% предоплата (после обсуждения проекта)
• 50% после запуска сайта

💬 Обсудим удобный для вас способ оплаты. Напишите администратору: {ADMIN_USERNAME_DISPLAY}"""
    
    elif any(word in message_text for word in ['отзывы', 'отзыв', 'рейтинг', 'review', 'reviews', 'рекомендации']):
        response = f"""⭐ **Отзывы клиентов:**

Мы ценим каждого клиента и работаем на результат!

💬 **Хотите узнать больше?** Напишите администратору {ADMIN_USERNAME_DISPLAY} — он покажет отзывы и примеры работ."""
    
    elif any(word in message_text for word in ['помощь', 'help', 'команды', 'что умеешь']):
        response = f"""📚 **Я могу помочь с:**

• Информацией об услугах и ценах (/start)
• Калькулятор стоимости (/calc)
• Часто задаваемые вопросы (/faq)
• Сроки выполнения (/timeline)
• Гарантии (/guarantee)
• Используемые технологии (/tech)

💬 **Или просто задайте вопрос** — я постараюсь помочь!

Для оформления заказа: {ADMIN_USERNAME_DISPLAY}"""
    
    elif any(word in message_text for word in ['калькулятор', 'рассчитать', 'посчитать', 'calc', 'calculate']):
        response = f"""💰 **Калькулятор стоимости:**

**Telegram бот:** 50$ / 650 000 сум
**Лендинг:** 95$ / 1 250 000 сум
**Многостраничный сайт:** 180$ / 2 350 000 сум

💡 Используйте команду /calc для подробной информации о расчете стоимости.

💬 Для точного расчета с учетом ваших требований напишите администратору: {ADMIN_USERNAME_DISPLAY}"""
    
    else:
        response = f"""Я могу ответить на вопросы о:
• Наших услугах и ценах
• Процессе работы
• Хостинге и домене (помогу купить дешевле!)
• Философии бренда
• Сроках и гарантиях
• Используемых технологиях

📌 **Доступные команды:** /help

💬 **Я на связи 24/7** — всегда готов помочь!

Или напишите администратору для сложных вопросов и оформления заказа: {ADMIN_USERNAME_DISPLAY}"""
    
    
    reply_markup = create_keyboard(include_webapp=True)
    
    await update.message.reply_text(
        response,
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )


async def callback_query_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик нажатий на inline кнопки"""
    query = update.callback_query
    user = query.from_user
    user_id = user.id
    
    # Сохраняем пользователя
    get_or_create_user(user_id, user.username, user.first_name, user.last_name, user.language_code, user.is_bot)
    
    # Логируем нажатие на кнопку
    log_event(user_id, 'button_click', query.data, {'button_data': query.data}, 'telegram')
    
    # Отвечаем на callback
    await query.answer()
    
    logger.info(f"Кнопка нажата: {query.data} от пользователя {user.first_name}")


async def web_app_data(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик данных из Web App"""
    user = update.effective_user
    user_id = user.id
    data = update.effective_message.web_app_data.data
    
    # Сохраняем пользователя
    get_or_create_user(user_id, user.username, user.first_name, user.last_name, user.language_code, user.is_bot)
    
    # Логируем событие Web App
    try:
        data_dict = json.loads(data)
        action = data_dict.get('action', 'unknown')
        
        # Если это событие трекинга
        if action == 'track_event':
            log_event(
                user_id,
                data_dict.get('event_type', 'webapp_event'),
                data_dict.get('event_action'),
                data_dict.get('event_data', {}),
                'webapp'
            )
            logger.info(f"Трекинг событие: {data_dict.get('event_type')} - {data_dict.get('event_action')} от {user_id}")
        else:
            # Обычное действие WebApp
            log_event(user_id, 'webapp_action', action, data_dict, 'webapp')
            
            if action == 'contact_admin':
                await update.message.reply_text(
                    "Спасибо! Ваши данные получены. Администратор свяжется с вами в ближайшее время.",
                    reply_markup=InlineKeyboardMarkup([[
                        InlineKeyboardButton("💬 Написать администратору", url=f"https://t.me/{ADMIN_USERNAME.replace('@', '')}")
                    ]])
                )
    except Exception as e:
        log_event(user_id, 'webapp_data', 'data_received', {'data': data[:100]}, 'webapp')
        logger.error(f"Ошибка обработки WebApp данных: {e}")


def main():
    """Запуск бота"""
    # Инициализируем базу данных
    init_database()
    
    if not BOT_TOKEN:
        logger.error("BOT_TOKEN не найден! Создайте файл .env и добавьте BOT_TOKEN=your_token")
        return
    
    
    webapp_domain = os.getenv('WEBAPP_DOMAIN', 'serene-piroshki-bf5287.netlify.app')
    logger.info(f"Бот запускается с ADMIN_USERNAME: {ADMIN_USERNAME}")
    logger.info(f"WEBAPP_DOMAIN: {webapp_domain}")
    logger.info(f"Ссылка на администратора: https://t.me/{ADMIN_USERNAME.replace('@', '')}")
    if webapp_domain and webapp_domain != 'your-domain.com':
        logger.info(f"Web App будет доступен по адресу: https://{webapp_domain}/")
    else:
        logger.warning("Web App домен не настроен! Кнопка не будет показана.")
    
    
    application = Application.builder().token(BOT_TOKEN).build()
    
    
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("calc", calc_command))
    application.add_handler(CommandHandler("calculator", calc_command))
    application.add_handler(CommandHandler("faq", faq_command))
    application.add_handler(CommandHandler("timeline", timeline_command))
    application.add_handler(CommandHandler("guarantee", guarantee_command))
    application.add_handler(CommandHandler("tech", tech_command))
    application.add_handler(CommandHandler("stats", stats_command))
    application.add_handler(CommandHandler("recent", recent_command))
    application.add_handler(CommandHandler("database", database_command))
    application.add_handler(CommandHandler("db", database_command))
    application.add_handler(CallbackQueryHandler(callback_query_handler))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    application.add_handler(MessageHandler(filters.StatusUpdate.WEB_APP_DATA, web_app_data))
    
   
    logger.info("Бот запущен...")
    try:
        application.run_polling(allowed_updates=Update.ALL_TYPES)
    except KeyboardInterrupt:
        logger.info("Бот остановлен пользователем.")


if __name__ == '__main__':
    main()

