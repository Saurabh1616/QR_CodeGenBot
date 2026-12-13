import asyncio
import hmac
import io
import os
import secrets
import signal
import time
import qrcode
from aiohttp import web
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, CallbackQueryHandler, CommandHandler, MessageHandler, filters, ContextTypes
from telegram.error import BadRequest, TelegramError

# --- CONFIGURATION ---
TOKEN = (os.environ.get("BOT_TOKEN") or os.environ.get("TOKEN") or "").strip()
CHANNEL_ID = os.environ.get("CHANNEL_ID", "@Snorlax08").strip()  # Your channel username
CHANNEL_LINK = os.environ.get("CHANNEL_LINK", "https://t.me/Snorlax08").strip()
WEBHOOK_URL = (os.environ.get("WEBHOOK_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
WEBHOOK_PATH = "/" + os.environ.get("WEBHOOK_PATH", "/webhook").strip().lstrip("/")
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "").strip()
PORT = int(os.environ.get("PORT", "8080"))

# Pending inputs saved while user joins the channel
pending_qr: dict[str, tuple[int, str]] = {}
BOOT_TIME = time.monotonic()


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


async def ping(update: Update, context: ContextTypes.DEFAULT_TYPE):
    t0 = time.perf_counter()
    msg = await update.message.reply_text("🏓 Checking ping...")
    latency_ms = (time.perf_counter() - t0) * 1000.0
    uptime_s = max(0, int(time.monotonic() - BOOT_TIME))
    hrs, rem = divmod(uptime_s, 3600)
    mins, secs = divmod(rem, 60)
    await msg.edit_text(
        f"🏓 <b>Pong!</b>\n⚡ <b>Latency:</b> <code>{latency_ms:.0f} ms</code>\n"
        f"⏱ <b>Uptime:</b> <code>{hrs}h {mins}m {secs}s</code>\n🤖 <b>Status:</b> Active &amp; Online",
        parse_mode="HTML",
    )

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    # Check for Subscription
    subscribed = await is_user_subscribed(context.application, user_id)
    
    if not subscribed:
        token = secrets.token_urlsafe(6)[:8]
        pending_qr[token] = (user_id, update.message.text)
        if len(pending_qr) > 2000:
            for old_k in list(pending_qr.keys())[:500]:
                pending_qr.pop(old_k, None)

        keyboard = [
            [InlineKeyboardButton("📢 Join Channel", url=CHANNEL_LINK)],
            [InlineKeyboardButton("🔄 Try Again", callback_data=f"try_again:{token}")],
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await update.message.reply_text(
            "🚫 <b>Access Denied!</b>\n\n"
            "You must join our channel to use this bot.\n"
            "After joining, tap <b>🔄 Try Again</b> — no need to resend your link!",
            parse_mode="HTML",
            reply_markup=reply_markup,
        )
        return

    # If subscribed, proceed to generate QR
    user_input = update.message.text
    await update.message.reply_text("⏳ Generating your Snorlax QR code...")
    qr_image = generate_qr(user_input)
    await update.message.reply_photo(photo=qr_image, caption=f"✅ QR Code for: {user_input}")


async def try_again_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query is None or not query.data:
        return
    user_id = query.from_user.id
    token = query.data.split(":", 1)[-1]
    entry = pending_qr.get(token)
    if entry is None or entry[0] != user_id:
        await query.answer("⌛ This button expired. Please send your text/link again.", show_alert=True)
        return

    if not await is_user_subscribed(context.application, user_id):
        await query.answer("❌ You haven't joined the channel yet! Please join and tap Try Again.", show_alert=True)
        return

    pending_qr.pop(token, None)
    user_input = entry[1]
    await query.answer("✅ Verified! Generating your QR code...")
    try:
        await query.message.edit_text("⏳ Generating your Snorlax QR code...")
    except TelegramError:
        pass
    qr_image = generate_qr(user_input)
    await query.message.reply_photo(photo=qr_image, caption=f"✅ QR Code for: {user_input}")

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
    app.add_handler(CommandHandler("ping", ping))
    app.add_handler(CallbackQueryHandler(try_again_callback, pattern=r"^try_again:"))
    app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), handle_message))

    if WEBHOOK_URL:
        asyncio.run(run_webhook_server(app))
    else:
        print("Snorlax Bot is running with Force Sub...")
        app.run_polling()


if __name__ == '__main__':
    main()
