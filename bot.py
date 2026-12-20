import os
import io
import html
import asyncio
import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from datetime import datetime, timezone, timedelta
import requests
from telegram import Update, BotCommand, InputFile, InputMediaPhoto
from telegram.constants import ParseMode
from telegram.ext import Application, CommandHandler, ContextTypes

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
API_BASE = os.getenv("API_BASE", "https://frux-aio-omega.vercel.app").rstrip("/")
DEFAULT_SERVER = os.getenv("DEFAULT_SERVER", "IND").upper()
AUTO_SERVERS = [
    "IND", "SG", "BD", "ID", "TH", "VN", "BR", "ME", "EU", "NA", "CIS", "PK", "TW",
]
IST = timezone(timedelta(hours=5, minutes=30))


def start_health_server():
    """HTTP server supporting GET & HEAD so Render + UptimeRobot stay green."""
    port = int(os.getenv("PORT", "10000"))

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"OK")

        def do_HEAD(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


def esc(val) -> str:
    return html.escape(str(val))


def pick(data, *keys, default="Not Found"):
    if not isinstance(data, dict):
        return default
    for k in keys:
        val = data.get(k)
        if val not in (None, "", []):
            return val
    return default


def fmt_time(value):
    if value in (None, "", 0, "0"):
        return "Not Found"
    try:
        if isinstance(value, (int, float)) or str(value).isdigit():
            ts = int(value)
            if ts > 1_000_000_000_000:
                ts //= 1000
            dt = datetime.fromtimestamp(ts, tz=IST)
            return dt.strftime("%d %B %Y at %I:%M:%S %p (IST)")
        return str(value)
    except Exception:
        return str(value)


def safe_get_json(path, params=None, timeout=20):
    r = requests.get(f"{API_BASE}{path}", params=params, timeout=timeout)
    r.raise_for_status()
    return r.json()


def safe_get_image(path_or_url, params=None, timeout=20):
    if not path_or_url:
        return None
    url = path_or_url if str(path_or_url).startswith("http") else f"{API_BASE}{path_or_url}"
    try:
        r = requests.get(
            url,
            params=params if not str(path_or_url).startswith("http") else None,
            timeout=timeout,
        )
        ctype = r.headers.get("Content-Type", "").lower()
        if r.status_code == 200 and (ctype.startswith("image/") or r.content[:8] == b"\x89PNG\r\n\x1a\n"):
            return r.content
    except Exception:
        pass
    return None


def has_player_data(raw) -> bool:
    if not isinstance(raw, dict):
        return False
    basic = raw.get("basicInfo") or raw.get("basic_info") or raw.get("accountInfo") or raw
    return bool(pick(basic, "nickname", "name", "playerName", "accountId", "uid", default=None))


def fetch_player_auto_server(uid: str):
    ordered = [DEFAULT_SERVER] + [s for s in AUTO_SERVERS if s != DEFAULT_SERVER]
    last_err = None
    for srv in ordered:
        try:
            data = safe_get_json("/get_player_personal_show", {"uid": uid, "server": srv}, timeout=12)
            if has_player_data(data):
                return data, srv
        except Exception as e:
            last_err = e
    raise RuntimeError(last_err or f"Player {uid} not found on any server")


def format_player_info_html(raw: dict, guild_raw: dict, fallback_uid: str, server: str) -> str:
    basic = raw.get("basicInfo") or raw.get("basic_info") or raw.get("accountInfo") or raw
    profile = raw.get("profileInfo") or raw.get("profile_info") or raw
    social = raw.get("socialInfo") or raw.get("social_info") or raw
    pet = raw.get("petInfo") or raw.get("pet_info") or {}
    credit = raw.get("creditScoreInfo") or raw.get("credit_score_info") or {}

    clan = (
        raw.get("clanBasicInfo")
        or raw.get("guildInfo")
        or raw.get("guild_info")
        or (guild_raw.get("clanBasicInfo") if isinstance(guild_raw, dict) else None)
        or (guild_raw.get("guildInfo") if isinstance(guild_raw, dict) else None)
        or (guild_raw if isinstance(guild_raw, dict) else {})
    )
    captain = (
        raw.get("captainBasicInfo")
        or clan.get("leaderInfo")
        or clan.get("leader")
        or (guild_raw.get("captainBasicInfo") if isinstance(guild_raw, dict) else None)
        or {}
    )

    name = pick(basic, "nickname", "name", "playerName")
    uid = pick(basic, "accountId", "uid", default=fallback_uid)
    region = pick(basic, "region", "server", default=server)
    likes = pick(basic, "liked", "likes")
    level = pick(basic, "level")
    exp = pick(basic, "exp")
    prime = pick(basic, "primeLevel", "prime_level", default="0")
    honor = pick(credit, "creditScore", "honorScore", default=pick(basic, "honorScore", "honor_score"))
    celeb = pick(basic, "isCelebrity", "celebrityStatus", default="False")
    title = pick(basic, "title", "titleName", "title_name")
    sig = str(pick(social, "signature", "bio", default="Not Found")).replace("\n", "\\n")

    gender = pick(social, "gender", default=pick(profile, "gender"))
    ob = pick(basic, "releaseVersion", "mostRecentOB", "ob")
    bp = pick(basic, "hasElitePass", "booyahPass", default="Basic")
    bp_badges = pick(basic, "badgeCnt", "currentBpBadges", "bpBadges")
    show_rank = pick(social, "rankShow", "showRank")
    show_br = pick(social, "showBrRank", default="True")
    show_cs = pick(social, "showCsRank", default="True")
    br_rank = pick(basic, "rank", "brRank")
    br_pts = pick(basic, "rankingPoints", "brPoints")
    cs_rank = pick(basic, "csRank", "cs_rank")
    cs_pts = pick(basic, "csRankingPoints", "csStars")
    created_at = fmt_time(pick(basic, "createAt", "createdAt", default=None))
    last_login = fmt_time(pick(basic, "lastLoginAt", "lastLogin", default=None))

    lang = pick(social, "language")
    avatar = pick(profile, "avatarId", "character", default=pick(basic, "character"))
    pin = pick(basic, "pinId", "pinName", default="Default")
    banner = pick(basic, "bannerId", "bannerName")
    headpic = pick(basic, "headPic", "headPicName")
    active_time = pick(social, "timeActive", "activeTime")
    active_days = pick(social, "modePreferDay", "activeDays")
    mode_prefer = pick(social, "modePrefer")
    skills = pick(profile, "equippedSkills", "skills")
    if isinstance(skills, list):
        skills = ", ".join(str(s) for s in skills)
    gun = pick(profile, "equippedGun", "equippedGunName")
    anim = pick(profile, "equippedAnimation", "equippedAnimationName", default="Not Equipped")
    trans_anim = pick(profile, "transformAnimation", "transformAnimationName", default="Not Equipped")

    pet_equipped = pick(pet, "isSelected", "equipped", default=bool(pet))
    pet_name = pick(pet, "name", "petName")
    pet_type = pick(pet, "id", "petType", default=pet_name)
    pet_exp = pick(pet, "exp", "petExp")
    pet_level = pick(pet, "level", "petLevel")

    guild_id = pick(clan, "clanId", "guildId", "id")
    guild_name = pick(clan, "clanName", "guildName", "name")
    guild_level = pick(clan, "clanLevel", "guildLevel", "level")
    member_num = pick(clan, "memberNum", "liveMembers", default="?")
    capacity = pick(clan, "capacity", default="?")

    l_name = pick(captain, "nickname", "leaderName", "name")
    l_uid = pick(captain, "accountId", "leaderUid", "uid")
    l_lvl = pick(captain, "level", "leaderLevel")
    l_exp = pick(captain, "exp", "leaderExp")
    l_reg = pick(captain, "region", "leaderRegion", default=region)
    l_ob = pick(captain, "releaseVersion", "mostRecentOB", default=ob)
    l_title = pick(captain, "title", "titleName")
    l_bp = pick(captain, "hasElitePass", "booyahPass", default="Basic")
    l_badges = pick(captain, "badgeCnt", "currentBpBadges")
    l_br = pick(captain, "rank", "brRank")
    l_cs = pick(captain, "csRank", "cs_rank")
    l_created = fmt_time(pick(captain, "createAt", "createdAt", default=None))
    l_login = fmt_time(pick(captain, "lastLoginAt", "lastLogin", default=None))

    br_str = f"{br_rank} ({br_pts})" if br_pts != "Not Found" else f"{br_rank}"
    cs_str = f"{cs_rank} ({cs_pts} Star)" if cs_pts != "Not Found" else f"{cs_rank}"

    return (
        "✨ <b>PLAYER INFORMATION</b> ✨\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "┌ 🪪 <b>Basic Information</b>\n"
        f"├─ ⭐ Prime Level: <code>{esc(prime)}</code>\n"
        f"├─ 👤 Name: <b>{esc(name)}</b>\n"
        f"├─ 🔢 UID: <code>{esc(uid)}</code>\n"
        f"├─ 🌍 Region: <code>{esc(region)}</code>\n"
        f"├─ ❤️ Likes: <code>{esc(likes)}</code>\n"
        f"├─ 📈 Level: <code>{esc(level)}</code> <i>(Exp: {esc(exp)})</i>\n"
        f"├─ 🛡️ Honor Score: <code>{esc(honor)}</code>\n"
        f"├─ 🌟 Celebrity: <code>{esc(celeb)}</code>\n"
        f"├─ 🏅 Title: <i>{esc(title)}</i>\n"
        f"└─ 📝 Signature: <code>{esc(sig)}</code>\n\n"
        "┌ 📊 <b>Activity Information</b>\n"
        f"├─ ⚧ Gender: <code>{esc(gender)}</code>\n"
        f"├─ 🧩 Most Recent OB: <code>{esc(ob)}</code>\n"
        f"├─ 🎟️ Booyah Pass: <code>{esc(bp)}</code>\n"
        f"├─ 🎖️ BP Badges: <code>{esc(bp_badges)}</code>\n"
        f"├─ 👁️ Show Rank: <code>{esc(show_rank)}</code>\n"
        f"├─ 🗺️ BR / CS Visibility: <code>{esc(show_br)}</code> / <code>{esc(show_cs)}</code>\n"
        f"├─ 🏆 BR Rank: <b>{esc(br_str)}</b>\n"
        f"├─ ⚔️ CS Rank: <b>{esc(cs_str)}</b>\n"
        f"├─ 📅 Created At: <i>{esc(created_at)}</i>\n"
        f"└─ 🕒 Last Login: <i>{esc(last_login)}</i>\n\n"
        "┌ 🎨 <b>Overview Information</b>\n"
        f"├─ 🌐 Language: <code>{esc(lang)}</code>\n"
        f"├─ 🧍 Character: <b>{esc(avatar)}</b>\n"
        f"├─ 📌 Pin: <code>{esc(pin)}</code>\n"
        f"├─ 🖼️ Banner: <code>{esc(banner)}</code>\n"
        f"├─ 🧑 HeadPic: <code>{esc(headpic)}</code>\n"
        f"├─ ⏱️ Active Time: <code>{esc(active_time)}</code>\n"
        f"├─ 📆 Active Days: <code>{esc(active_days)}</code>\n"
        f"├─ 🎮 Mode Prefer: <code>{esc(mode_prefer)}</code>\n"
        f"├─ ⚡ Skills: <i>{esc(skills)}</i>\n"
        f"├─ 🔫 Equipped Gun: <b>{esc(gun)}</b>\n"
        f"├─ ✨ Animation: <code>{esc(anim)}</code>\n"
        f"├─ 🌀 Transform Anim: <code>{esc(trans_anim)}</code>\n"
        "└─ 👗 Outfits: <i>Graphically Presented Below 😉</i>\n\n"
        "┌ 🐾 <b>Pet Details</b>\n"
        f"├─ Equipped: <code>{esc(pet_equipped)}</code>\n"
        f"├─ Name: <b>{esc(pet_name)}</b>\n"
        f"├─ Type: <code>{esc(pet_type)}</code>\n"
        f"├─ Exp: <code>{esc(pet_exp)}</code>\n"
        f"└─ Level: <code>{esc(pet_level)}</code>\n\n"
        "┌ 🏰 <b>Guild Information</b>\n"
        f"├─ Guild ID: <code>{esc(guild_id)}</code>\n"
        f"├─ Guild Name: <b>{esc(guild_name)}</b>\n"
        f"├─ Guild Level: <code>{esc(guild_level)}</code>\n"
        f"├─ Members: <code>{esc(member_num)}/{esc(capacity)}</code>\n"
        "└─ 👑 <b>Leader Information</b>\n"
        f"    ├─ Name: <b>{esc(l_name)}</b>\n"
        f"    ├─ UID: <code>{esc(l_uid)}</code>\n"
        f"    ├─ Level: <code>{esc(l_lvl)}</code> <i>(Exp: {esc(l_exp)})</i>\n"
        f"    ├─ Region: <code>{esc(l_reg)}</code>\n"
        f"    ├─ OB: <code>{esc(l_ob)}</code>\n"
        f"    ├─ Title: <i>{esc(l_title)}</i>\n"
        f"    ├─ Pass: <code>{esc(l_bp)}</code> | Badges: <code>{esc(l_badges)}</code>\n"
        f"    ├─ BR Rank: <code>{esc(l_br)}</code>\n"
        f"    ├─ CS Rank: <code>{esc(l_cs)}</code>\n"
        f"    ├─ Created: <i>{esc(l_created)}</i>\n"
        f"    └─ Last Login: <i>{esc(l_login)}</i>\n\n"
        "┌ 🗺️ <b>Public Craftland Maps</b>\n"
        "└─ <i>Not Found</i>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🤖 @MaxffinfoBot • 👑 Owner: @vijxzz"
    )


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "✨ <b>MAX FF INFO BOT</b> ✨\n"
        "<i>Fast • Clean • Instant Free Fire Lookups</i>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "⚡ <b>Available Commands</b>\n\n"
        "🔹 <code>/get &lt;uid&gt;</code>\n"
        "    <i>Auto-detects server (default IND) • Info, Guild, Banner &amp; Outfit</i>\n\n"
        "🔹 <code>/wishlist &lt;uid&gt;</code>\n"
        "    <i>Check player wishlist items + images</i>\n\n"
        "🔹 <code>/duo &lt;uid&gt;</code>\n"
        "    <i>Check Dynamic Duo details</i>\n\n"
        "🔹 <code>/health</code>\n"
        "    <i>Check live API status</i>\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "💡 <b>Example:</b> <code>/get 1550886557</code>\n"
        "🤖 <b>Bot:</b> @MaxffinfoBot\n"
        "👑 <b>Owner:</b> @vijxzz\n"
        "<i>🔒 Read-only • No login or token required</i>"
    )
    await update.message.reply_text(text, parse_mode=ParseMode.HTML, disable_web_page_preview=True)


async def get_all_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text(
            "Usage: <code>/get &lt;uid&gt;</code>\nExample: <code>/get 1550886557</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    uid = context.args[0].strip()
    status_msg = await update.message.reply_text(
        f"⏳ Auto-detecting server &amp; fetching <code>{esc(uid)}</code>...",
        parse_mode=ParseMode.HTML,
    )

    try:
        player_data, server = fetch_player_auto_server(uid)
    except Exception as e:
        await status_msg.edit_text(
            f"❌ Failed to fetch player info for <code>{esc(uid)}</code>.\n<code>{esc(e)}</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    guild_data = {}
    try:
        guild_data = safe_get_json("/guildinfo", {"uid": uid, "server": server})
    except Exception:
        pass

    text = format_player_info_html(player_data, guild_data, uid, server)
    await status_msg.edit_text(text[:4096], parse_mode=ParseMode.HTML)

    banner_bytes = safe_get_image("/onlybanner/all", {"uid": uid, "server": server})
    if banner_bytes:
        await update.message.reply_photo(
            photo=InputFile(io.BytesIO(banner_bytes), filename=f"banner_{uid}.png"),
            caption=f"🖼️ Banner &amp; Avatar — <code>{esc(uid)}</code> ({esc(server)})",
            parse_mode=ParseMode.HTML,
        )

    outfit_bytes = safe_get_image("/outfit/all", {"uid": uid, "server": server})
    if outfit_bytes:
        await update.message.reply_photo(
            photo=InputFile(io.BytesIO(outfit_bytes), filename=f"outfit_{uid}.png"),
            caption=f"👗 Outfit — <code>{esc(uid)}</code> ({esc(server)})",
            parse_mode=ParseMode.HTML,
        )


async def wishlist_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: <code>/wishlist &lt;uid&gt;</code>", parse_mode=ParseMode.HTML)
        return

    uid = context.args[0].strip()
    msg = await update.message.reply_text(
        f"⏳ Checking wishlist for <code>{esc(uid)}</code>...",
        parse_mode=ParseMode.HTML,
    )

    try:
        data = safe_get_json("/wishlist", {"uid": uid})
    except Exception as e:
        await msg.edit_text(f"❌ Wishlist lookup failed.\n<code>{esc(e)}</code>", parse_mode=ParseMode.HTML)
        return

    items = data.get("items") or []
    count = data.get("count", len(items))
    if not items:
        await msg.edit_text(
            f"🎁 <b>Wishlist</b> (<code>{esc(uid)}</code>)\n<i>No items found.</i>",
            parse_mode=ParseMode.HTML,
        )
        return

    lines = [
        f"🎁 <b>WISHLIST</b> (<code>{esc(uid)}</code>)",
        f"📦 <b>Total Items:</b> <code>{esc(count)}</code>",
        "━━━━━━━━━━━━━━━━━━━━",
    ]
    for i, item in enumerate(items[:25], start=1):
        info = item.get("item_info") if isinstance(item.get("item_info"), dict) else item
        name = item.get("name") or info.get("name") or "Unknown Item"
        rarity = info.get("rarity") or item.get("rarity") or "?"
        item_type = info.get("type") or item.get("type") or "?"
        ob = info.get("update_tag") or item.get("update_tag") or "?"
        icon_url = item.get("icon_cdn") or info.get("icon_cdn") or f"{API_BASE}{item.get('png_url') or item.get('icon') or ''}"
        lines.append(
            f"<b>{i}.</b> {esc(name)} <i>({esc(rarity)} • {esc(item_type)} • {esc(ob)})</i> — <a href=\"{esc(icon_url)}\">PNG</a>"
        )
    if len(items) > 25:
        lines.append(f"\n<i>…and {len(items) - 25} more items.</i>")

    await msg.edit_text(
        "\n".join(lines)[:4096],
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )

    downloaded = []
    for item in items[:10]:
        info = item.get("item_info") if isinstance(item.get("item_info"), dict) else item
        name = item.get("name") or info.get("name") or "Item"
        item_id = item.get("item_id") or item.get("id") or "icon"
        candidates = [
            item.get("icon_cdn"),
            info.get("icon_cdn"),
            item.get("png_url"),
            item.get("icon"),
            f"/png?id={item_id}" if item_id != "icon" else None,
        ]
        img_bytes = None
        for src in candidates:
            img_bytes = safe_get_image(src, timeout=12)
            if img_bytes:
                break
        if img_bytes:
            downloaded.append((name, item_id, img_bytes))

    if not downloaded:
        return

    if len(downloaded) >= 2:
        album = [
            InputMediaPhoto(
                media=InputFile(io.BytesIO(img), filename=f"wish_{item_id}.png"),
                caption=f"🎁 Wishlist — <code>{esc(uid)}</code>" if idx == 0 else None,
                parse_mode=ParseMode.HTML if idx == 0 else None,
            )
            for idx, (_, item_id, img) in enumerate(downloaded[:10])
        ]
        try:
            await update.message.reply_media_group(media=album)
            return
        except Exception:
            pass

    name, item_id, img = downloaded[0]
    await update.message.reply_photo(
        photo=InputFile(io.BytesIO(img), filename=f"wish_{item_id}.png"),
        caption=f"🎁 {esc(name)} — <code>{esc(uid)}</code>",
        parse_mode=ParseMode.HTML,
    )


async def duo_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: <code>/duo &lt;uid&gt;</code>", parse_mode=ParseMode.HTML)
        return
    uid = context.args[0].strip()
    msg = await update.message.reply_text("⏳ Checking Dynamic Duo...")
    try:
        data = safe_get_json("/dynamicDuo", {"uid": uid})
        await msg.edit_text(
            f"💞 <b>Dynamic Duo</b> (<code>{esc(uid)}</code>)\n<pre>{esc(str(data)[:3800])}</pre>",
            parse_mode=ParseMode.HTML,
        )
    except Exception as e:
        await msg.edit_text(f"❌ Dynamic Duo lookup failed.\n<code>{esc(e)}</code>", parse_mode=ParseMode.HTML)


async def health_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        data = safe_get_json("/health")
        await update.message.reply_text(
            f"🟢 <b>API Status:</b> <code>{esc(data.get('status', 'unknown'))}</code>\n"
            f"🔌 <b>Endpoints:</b> <code>{esc(data.get('total_endpoints', '?'))}</code>",
            parse_mode=ParseMode.HTML,
        )
    except Exception as e:
        await update.message.reply_text(f"🔴 API unreachable: <code>{esc(e)}</code>", parse_mode=ParseMode.HTML)


async def post_init(app: Application):
    await app.bot.set_my_commands([
        BotCommand("start", "Show bot menu"),
        BotCommand("get", "Auto-server lookup: Info + Guild + Banner + Outfit"),
        BotCommand("wishlist", "Check player wishlist + images"),
        BotCommand("duo", "Check Dynamic Duo"),
        BotCommand("health", "Check API status"),
    ])


def main():
    if not BOT_TOKEN:
        raise RuntimeError("Set BOT_TOKEN environment variable before running.")
    start_health_server()
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("get", get_all_cmd))
    app.add_handler(CommandHandler("wishlist", wishlist_cmd))
    app.add_handler(CommandHandler("duo", duo_cmd))
    app.add_handler(CommandHandler("health", health_cmd))
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
