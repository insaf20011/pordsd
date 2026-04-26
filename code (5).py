
import asyncio
import sqlite3
import logging
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command, CommandObject
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.types import LabeledPrice, PreCheckoutQuery

# --- НАСТРОЙКИ ---
API_TOKEN = 'ТВОЙ_ТОКЕН'
PAYMENT_TOKEN = '' # Токен из BotFather для РУБЛЕЙ (если есть)
ADMIN_ID = 123456789 # Твой ID

logging.basicConfig(level=logging.INFO)
bot = Bot(token=API_TOKEN)
dp = Dispatcher()

# --- БАЗА ДАННЫХ ---
def init_db():
    conn = sqlite3.connect('vpn_database.db')
    cursor = conn.cursor()
    cursor.execute('''CREATE TABLE IF NOT EXISTS users 
        (user_id INTEGER PRIMARY KEY, username TEXT, balance REAL DEFAULT 0, 
        referrer_id INTEGER, subscription_expiry TEXT)''')
    conn.commit()
    conn.close()

def get_user(user_id):
    conn = sqlite3.connect('vpn_database.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
    user = cursor.fetchone()
    conn.close()
    return user

def add_user(user_id, username, referrer_id=None):
    conn = sqlite3.connect('vpn_database.db')
    cursor = conn.cursor()
    cursor.execute('INSERT OR IGNORE INTO users (user_id, username, referrer_id) VALUES (?, ?, ?)', 
                   (user_id, username, referrer_id))
    conn.commit()
    conn.close()

def update_subscription(user_id, days, amount_paid):
    conn = sqlite3.connect('vpn_database.db')
    cursor = conn.cursor()
    user = get_user(user_id)
    
    # Расчет даты
    now = datetime.now()
    if user['subscription_expiry']:
        current_expiry = datetime.strptime(user['subscription_expiry'], '%Y-%m-%d %H:%M:%S')
        start_date = max(now, current_expiry)
    else:
        start_date = now
    
    new_expiry = start_date + timedelta(days=days)
    cursor.execute('UPDATE users SET subscription_expiry = ? WHERE user_id = ?', 
                   (new_expiry.strftime('%Y-%m-%d %H:%M:%S'), user_id))
    
    # Реферальное вознаграждение (50%)
    if user['referrer_id']:
        bonus = amount_paid * 0.5
        cursor.execute('UPDATE users SET balance = balance + ? WHERE user_id = ?', (bonus, user['referrer_id']))
    
    conn.commit()
    conn.close()
    return new_expiry

# --- ЛОГИКА ---

@dp.message(Command("start"))
async def start_handler(message: types.Message, command: CommandObject):
    user_id = message.from_user.id
    username = message.from_user.full_name
    
    if not get_user(user_id):
        ref_id = int(command.args) if command.args and command.args.isdigit() else None
        add_user(user_id, username, ref_id)
    
    await show_profile(message)

async def show_profile(event):
    # event может быть message или callback_query
    user_id = event.from_user.id
    user = get_user(user_id)
    
    # Логика подписки
    sub_text = "🔴 Истекла"
    date_text = "—"
    if user['subscription_expiry']:
        expiry = datetime.strptime(user['subscription_expiry'], '%Y-%m-%d %H:%M:%S')
        if expiry > datetime.now():
            diff = expiry - datetime.now()
            sub_text = f"🟢 Активна (осталось {diff.days} дн.)"
            date_text = expiry.strftime('%d.%m.%Y')

    profile_text = (
        f"👤 {event.from_user.full_name}\n\n"
        f"📱 Подписка: {sub_text}\n"
        f"📅 До конца: {date_text}\n\n"
        f"💳 Баланс: {user['balance']} руб.\n\n"
        f"<b>Выберите действие:</b>"
    )

    builder = InlineKeyboardBuilder()
    builder.row(
        types.InlineKeyboardButton(text="🎁 Реферальная ссылка", callback_data="ref_link"),
        types.InlineKeyboardButton(text="💳 Купить VPN", callback_data="buy_menu")
    )
    builder.row(types.InlineKeyboardButton(text="📲 Подключиться", callback_data="connect"))
    
    if isinstance(event, types.Message):
        await event.answer(profile_text, reply_markup=builder.as_markup(), parse_mode="HTML")
    else:
        await event.message.edit_text(profile_text, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "ref_link")
async def ref_handler(callback: types.CallbackQuery):
    ref_link = f"https://t.me/{(await bot.get_me()).username}?start={callback.from_user.id}"
    text = (
        f"🔗 <b>Ваша ссылка:</b>\n<code>{ref_link}</code>\n\n"
        f"💰 За каждого приглашенного человека, который купит VPN, "
        f"вы получаете <b>50%</b> от стоимости их покупки на свой баланс!"
    )
    builder = InlineKeyboardBuilder()
    builder.button(text="⬅️ Назад", callback_data="back")
    await callback.message.edit_text(text, reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "buy_menu")
async def buy_menu(callback: types.CallbackQuery):
    builder = InlineKeyboardBuilder()
    # Кнопки Тарифов
    builder.row(types.InlineKeyboardButton(text="🗓 1 месяц (150₽ / 100⭐️)", callback_data="plan_1"))
    builder.row(types.InlineKeyboardButton(text="⏳ 3 месяца (400₽ / 350⭐️)", callback_data="plan_3"))
    builder.row(types.InlineKeyboardButton(text="👑 1 год (900₽ / 800⭐️)", callback_data="plan_12"))
    builder.row(types.InlineKeyboardButton(text="⬅️ Назад", callback_data="back"))
    
    await callback.message.edit_text("💳 <b>Выберите срок подписки:</b>", reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data.startswith("plan_"))
async def choose_currency(callback: types.CallbackQuery):
    plan = callback.data.split("_")[1]
    builder = InlineKeyboardBuilder()
    builder.row(
        types.InlineKeyboardButton(text="🇷🇺 Рубли (Карта)", callback_data=f"pay_rub_{plan}"),
        types.InlineKeyboardButton(text="⭐️ Звезды", callback_data=f"pay_str_{plan}")
    )
    builder.row(types.InlineKeyboardButton(text="⬅️ Назад", callback_data="buy_menu"))
    await callback.message.edit_text("Выбери способ оплаты:", reply_markup=builder.as_markup())

@dp.callback_query(F.data.startswith("pay_"))
async def process_payment(callback: types.CallbackQuery):
    _, method, plan = callback.data.split("_")
    
    prices = {
        "1": {"rub": 150, "str": 100, "days": 30, "name": "1 месяц"},
        "3": {"rub": 400, "str": 350, "days": 90, "name": "3 месяца"},
        "12": {"rub": 900, "str": 800, "days": 365, "name": "1 год"}
    }
    
    item = prices[plan]
    
    if method == "str":
        # Оплата Звездами
        await callback.message.answer_invoice(
            title=f"VPN: {item['name']}",
            description=f"Подписка на {item['days']} дней",
            payload=f"vpn_{plan}_{item['rub']}",
            currency="XTR",
            prices=[LabeledPrice(label="Оплата", amount=item['str'])]
        )
    else:
        # Оплата Рублями
        if not PAYMENT_TOKEN:
            await callback.answer("Оплата картой временно недоступна", show_alert=True)
            return
        await callback.message.answer_invoice(
            title=f"VPN: {item['name']}",
            description=f"Подписка на {item['days']} дней",
            payload=f"vpn_{plan}_{item['rub']}",
            currency="RUB",
            prices=[LabeledPrice(label="Оплата", amount=item['rub'] * 100)], # в копейках
            provider_token=PAYMENT_TOKEN
        )
    await callback.answer()

@dp.pre_checkout_query()
async def checkout(query: PreCheckoutQuery):
    await bot.answer_pre_checkout_query(query.id, ok=True)

@dp.message(F.successful_payment)
async def success_pay(message: types.Message):
    # payload формат: vpn_план_цена
    payload = message.successful_payment.invoice_payload.split("_")
    plan_months = payload[1]
    amount_rub = float(payload[2])
    
    days_map = {"1": 30, "3": 90, "12": 365}
    days = days_map[plan_months]
    
    new_expiry = update_subscription(message.from_user.id, days, amount_rub)
    
    await message.answer(f"✅ Оплата прошла! Подписка активна до {new_expiry.strftime('%d.%m.%Y')}")
    await bot.send_message(ADMIN_ID, f"💰 Новая покупка: {message.from_user.id} на {amount_rub} руб.")

@dp.callback_query(F.data == "back")
async def back_handler(callback: types.CallbackQuery):
    await show_profile(callback)

async def main():
    init_db()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
