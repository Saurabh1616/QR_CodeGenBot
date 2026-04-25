import io
import qrcode
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes
from telegram.error import BadRequest

# --- CONFIGURATION ---
TOKEN = "8393648420:AAHePNRCf5aelxgXicZnFCiPREsJEZVq9Ek"
CHANNEL_ID = "@Snorlax08"  # Your channel username
CHANNEL_LINK = "https://t.me/Snorlax08"

# --- CORE LOGIC ---
async def is_user_subscribed(app, user_id):
    """Checks if the user is a member of the required channel."""
    try:
        member = await app.bot.get_chat_member(chat_id=CHANNEL_ID, user_id=user_id)
        # Status can be 'member', 'creator', or 'administrator'
        if member.status in ['member', 'creator', 'administrator']:
            return True
    except BadRequest:
        # This happens if the bot isn't an admin in the channel
        print("Error: Make sure the bot is an Admin in your channel!")
    return False

def generate_qr(text):
    qr = qrcode.QRCode(box_size=10, border=2)
    qr.add_data(text)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    bio = io.BytesIO()
    bio.name = 'qrcode.png'
    img.save(bio, 'PNG')
    bio.seek(0)
    return bio

# --- HANDLERS ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("👋 Welcome to Snorlax QR Generator! Send me any text or link to begin.")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    # Check for Subscription
    subscribed = await is_user_subscribed(context.application, user_id)
    
    if not subscribed:
        # Create a "Join Channel" button
        keyboard = [[InlineKeyboardButton("📢 Join Channel", url=CHANNEL_LINK)]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            "🚫 **Access Denied!**\n\nYou must join our channel to use this bot.",
            reply_markup=reply_markup
        )
        return

    # If subscribed, proceed to generate QR
    user_input = update.message.text
    await update.message.reply_text("⏳ Generating your Snorlax QR code...")
    qr_image = generate_qr(user_input)
    await update.message.reply_photo(photo=qr_image, caption=f"✅ QR Code for: {user_input}")

if __name__ == '__main__':
    app = ApplicationBuilder().token(TOKEN).build()
    
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), handle_message))
    
    print("Snorlax Bot is running with Force Sub...")
    app.run_polling()
