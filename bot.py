import asyncio
import hmac
import io
import os
import signal
import qrcode
from aiohttp import web
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes
from telegram.error import BadRequest

# --- CONFIGURATION ---
TOKEN = (os.environ.get("BOT_TOKEN") or os.environ.get("TOKEN") or "").strip()
CHANNEL_ID = os.environ.get("CHANNEL_ID", "@Snorlax08").strip()  # Your channel username
CHANNEL_LINK = os.environ.get("CHANNEL_LINK", "https://t.me/Snorlax08").strip()
WEBHOOK_URL = (os.environ.get("WEBHOOK_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
WEBHOOK_PATH = "/" + os.environ.get("WEBHOOK_PATH", "/webhook").strip().lstrip("/")
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "").strip()
PORT = int(os.environ.get("PORT", "8080"))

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

async def run_webhook_server(app) -> None:
    """Run the bot behind an aiohttp webhook + /health HTTP server."""

    async def health(_request: web.Request) -> web.Response:
        return web.Response(text="ok")

    async def telegram_webhook(request: web.Request) -> web.Response:
        if WEBHOOK_SECRET:
            header = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
            if not hmac.compare_digest(header, WEBHOOK_SECRET):
                return web.Response(status=403, text="forbidden")
        try:
            payload = await request.json()
        except Exception:
            return web.Response(status=400, text="bad json")
        update = Update.de_json(payload, app.bot)
        if update is not None:
            await app.update_queue.put(update)
        return web.Response(text="ok")

    web_app = web.Application()
    web_app.router.add_get("/", health)
    web_app.router.add_get("/health", health)
    web_app.router.add_post(WEBHOOK_PATH, telegram_webhook)

    runner = web.AppRunner(web_app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except (NotImplementedError, RuntimeError):
            pass

    target_url = f"{WEBHOOK_URL}{WEBHOOK_PATH}"
    try:
        async with app:
            await app.start()
            await site.start()
            await app.bot.set_webhook(
                url=target_url,
                allowed_updates=Update.ALL_TYPES,
                secret_token=WEBHOOK_SECRET or None,
                drop_pending_updates=False,
            )
            print(f"Webhook listening on 0.0.0.0:{PORT} ({target_url})")
            await stop_event.wait()
            await app.stop()
    finally:
        await runner.cleanup()


def main() -> None:
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable is required.")

    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), handle_message))

    if WEBHOOK_URL:
        asyncio.run(run_webhook_server(app))
    else:
        print("Snorlax Bot is running with Force Sub...")
        app.run_polling()


if __name__ == '__main__':
    main()
