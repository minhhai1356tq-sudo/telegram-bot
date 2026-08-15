import logging
import random
import string
from datetime import datetime, timedelta
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
import psycopg2
from psycopg2.extras import RealDictCursor
import os

TELEGRAM_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
ADMIN_IDS = [int(id) for id in os.getenv('ADMIN_IDS', '').split(',') if id]
DATABASE_URL = os.getenv('DATABASE_URL')

logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
                    level=logging.INFO)
logger = logging.getLogger(__name__)

def get_db():
    return psycopg2.connect(DATABASE_URL)

def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS keys (
            id SERIAL PRIMARY KEY,
            key VARCHAR(20) UNIQUE NOT NULL,
            status VARCHAR(20) DEFAULT 'active',
            expires_at TIMESTAMP,
            used_at TIMESTAMP,
            file_version VARCHAR(20) DEFAULT 'v2.1.0',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    cur.close()
    conn.close()

init_db()

def generate_key(length=8):
    return ''.join(random.choices(string.ascii_uppercase + string.digits, k=length))

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🤖 Bot quản lý key tool\n"
        "📌 Lệnh dành cho admin:\n"
        "/taokey 1h - Tạo key hết hạn sau 1 giờ\n"
        "/taokey 24h - Tạo key hết hạn sau 24 giờ\n"
        "/taokey 0 - Tạo key vĩnh viễn\n"
        "/revoke KEY - Thu hồi key\n"
        "/listkey - Xem danh sách key\n"
        "/stats - Thống kê"
    )

async def taokey(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    if user_id not in ADMIN_IDS:
        await update.message.reply_text("❌ Bạn không có quyền sử dụng lệnh này!")
        return
    
    if not context.args:
        await update.message.reply_text("⚠️ Vui lòng nhập thời gian: /taokey 1h, /taokey 24h, /taokey 0")
        return
    
    time_param = context.args[0].lower()
    
    if time_param == '0':
        expires_at = None
        time_display = "vĩnh viễn"
    elif time_param.endswith('h'):
        try:
            hours = int(time_param[:-1])
            if hours <= 0:
                raise ValueError
            expires_at = datetime.now() + timedelta(hours=hours)
            time_display = f"{hours} giờ"
        except ValueError:
            await update.message.reply_text("❌ Định dạng không hợp lệ. Ví dụ: 1h, 24h, 0")
            return
    else:
        await update.message.reply_text("❌ Định dạng không hợp lệ. Ví dụ: 1h, 24h, 0")
        return
    
    key = generate_key(8)
    
    try:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO keys (key, expires_at)
            VALUES (%s, %s)
        """, (key, expires_at))
        conn.commit()
        cur.close()
        conn.close()
        
        if expires_at:
            expire_str = expires_at.strftime("%Y-%m-%d %H:%M:%S")
            reply = f"✅ **Key tạo thành công!**\n\n"
            reply += f"🔑 Key: `{key}`\n"
            reply += f"⏰ Hết hạn: {expire_str} (sau {time_display})\n"
            reply += f"📌 Trạng thái: Active"
        else:
            reply = f"✅ **Key tạo thành công!**\n\n"
            reply += f"🔑 Key: `{key}`\n"
            reply += f"♾️ Hết hạn: Vĩnh viễn\n"
            reply += f"📌 Trạng thái: Active"
        
        await update.message.reply_text(reply, parse_mode='Markdown')
    except Exception as e:
        await update.message.reply_text(f"❌ Lỗi khi lưu key: {e}")

async def revoke_key(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    if user_id not in ADMIN_IDS:
        await update.message.reply_text("❌ Bạn không có quyền sử dụng lệnh này!")
        return
    
    if not context.args:
        await update.message.reply_text("⚠️ Vui lòng nhập key cần thu hồi: /revoke KEY")
        return
    
    key = context.args[0].upper()
    
    try:
        conn = get_db()
        cur = conn.cursor()
        
        cur.execute("SELECT key FROM keys WHERE key = %s", (key,))
        if not cur.fetchone():
            await update.message.reply_text(f"❌ Key `{key}` không tồn tại!", parse_mode='Markdown')
            cur.close()
            conn.close()
            return
        
        cur.execute("""
            UPDATE keys SET status = 'revoked'
            WHERE key = %s AND status = 'active'
        """, (key,))
        conn.commit()
        
        if cur.rowcount > 0:
            await update.message.reply_text(f"✅ Đã thu hồi key `{key}`", parse_mode='Markdown')
        else:
            await update.message.reply_text(f"❌ Key `{key}` đã bị thu hồi hoặc không active", parse_mode='Markdown')
        
        cur.close()
        conn.close()
    except Exception as e:
        await update.message.reply_text(f"❌ Lỗi: {e}")

async def list_keys(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    if user_id not in ADMIN_IDS:
        await update.message.reply_text("❌ Bạn không có quyền sử dụng lệnh này!")
        return
    
    try:
        conn = get_db()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        cur.execute("""
            SELECT key, status, expires_at, used_at
            FROM keys
            ORDER BY created_at DESC
            LIMIT 50
        """)
        rows = cur.fetchall()
        cur.close()
        conn.close()
        
        if not rows:
            await update.message.reply_text("📭 Hiện chưa có key nào!")
            return
        
        message = "📋 **Danh sách key (50 key gần nhất):**\n\n"
        for row in rows:
            status_emoji = "🟢" if row['status'] == 'active' else "🔴"
            if row['expires_at']:
                expire_str = row['expires_at'].strftime("%Y-%m-%d %H:%M")
                time_info = f"⏰ {expire_str}"
            else:
                time_info = "♾️ Vĩnh viễn"
            
            message += f"{status_emoji} `{row['key']}` - {time_info}"
            if row['used_at']:
                message += f" (✅ Đã dùng: {row['used_at'].strftime('%Y-%m-%d %H:%M')})"
            message += "\n"
        
        await update.message.reply_text(message, parse_mode='Markdown')
    except Exception as e:
        await update.message.reply_text(f"❌ Lỗi: {e}")

async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    if user_id not in ADMIN_IDS:
        await update.message.reply_text("❌ Bạn không có quyền sử dụng lệnh này!")
        return
    
    try:
        conn = get_db()
        cur = conn.cursor()
        
        cur.execute("SELECT COUNT(*) FROM keys")
        total = cur.fetchone()[0]
        
        cur.execute("SELECT COUNT(*) FROM keys WHERE status = 'active'")
        active = cur.fetchone()[0]
        
        cur.execute("SELECT COUNT(*) FROM keys WHERE status = 'used'")
        used = cur.fetchone()[0]
        
        cur.execute("""
            SELECT COUNT(*) FROM keys 
            WHERE status = 'active' 
            AND expires_at IS NOT NULL 
            AND expires_at < CURRENT_TIMESTAMP
        """)
        expired = cur.fetchone()[0]
        
        cur.close()
        conn.close()
        
        message = f"📊 **Thống kê key:**\n\n"
        message += f"📌 Tổng số: {total}\n"
        message += f"🟢 Active: {active}\n"
        message += f"🔴 Used: {used}\n"
        message += f"⏰ Expired: {expired}"
        
        await update.message.reply_text(message, parse_mode='Markdown')
    except Exception as e:
        await update.message.reply_text(f"❌ Lỗi: {e}")

def main():
    application = Application.builder().token(TELEGRAM_TOKEN).build()
    
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("taokey", taokey))
    application.add_handler(CommandHandler("revoke", revoke_key))
    application.add_handler(CommandHandler("listkey", list_keys))
    application.add_handler(CommandHandler("stats", stats))
    
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()