import os
import io
import logging
from datetime import datetime, timezone, timedelta
import requests
from telegram import Update, BotCommand, InputFile
from telegram.ext import Application, CommandHandler, ContextTypes

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
API_BASE = os.getenv("API_BASE", "https://frux-aio-omega.vercel.app").rstrip("/")
DEFAULT_SERVER = os.getenv("DEFAULT_SERVER", "IND").upper()
IST = timezone(timedelta(hours=5, minutes=30))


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


def safe_get_image(path, params=None, timeout=25):
    """Returns raw image bytes if the endpoint responds with an image, else None."""
    try:
        r = requests.get(f"{API_BASE}{path}", params=params, timeout=timeout)
        if r.status_code == 200 and r.headers.get("Content-Type", "").startswith("image/"):
            return r.content
    except Exception:
        pass
    return None


def format_player_info(raw: dict, guild_raw: dict, fallback_uid: str, server: str) -> str:
    basic = raw.get("basicInfo") or raw.get("basic_info") or raw.get("accountInfo") or raw
    profile = raw.get("profileInfo") or raw.get("profile_info") or raw
    social = raw.get("socialInfo") or raw.get("social_info") or raw
    pet = raw.get("petInfo") or raw.get("pet_info") or {}
    credit = raw.get("creditScoreInfo") or raw.get("credit_score_info") or {}

    # Prefer guild data from /get_player_personal_show, fallback to /guildinfo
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
        "Player Information:\n"
        "┌ Basic Information:\n"
        f"├─ Prime Level: {prime}\n"
        f"├─ Name: {name}\n"
        f"├─ Uid: {uid}\n"
        f"├─ Region: {region}\n"
        f"├─ Likes: {likes}\n"
        f"├─ Level: {level} (Exp: {exp})\n"
        f"├─ Honor Score: {honor}\n"
        f"├─ Celebrity Status: {celeb}\n"
        f"├─ Title Name: {title}\n"
        f"└─ Signature: {sig}\n\n"
        "┌ Activity Information:\n"
        f"├─ Gender: {gender}\n"
        f"├─ Most Recent OB: {ob}\n"
        f"├─ Booyah Pass: {bp}\n"
        f"├─ Current Bp Badges: {bp_badges}\n"
        f"├─ Show Rank: {show_rank}\n"
        f"├─ Show Br Rank: {show_br}\n"
        f"├─ Show Cs Rank: {show_cs}\n"
        f"├─ Br Rank: {br_str}\n"
        f"├─ Cs Rank: {cs_str}\n"
        f"├─ Created At: {created_at}\n"
        f"└─ Last Login: {last_login}\n\n"
        "┌ Overview Information:\n"
        f"├─ Language: {lang}\n"
        f"├─ Character: {avatar}\n"
        f"├─ Pin Name: {pin}\n"
        f"├─ Banner Name: {banner}\n"
        f"├─ HeadPic Name: {headpic}\n"
        f"├─ Active Time: {active_time}\n"
        f"├─ Active Days: {active_days}\n"
        f"├─ Mode Prefer: {mode_prefer}\n"
        f"├─ Equipped Skills: {skills}\n"
        f"├─ Equipped Gun Name: {gun}\n"
        f"├─ Equipped Animation Name: {anim}\n"
        f"├─ Transform Animation Name: {trans_anim}\n"
        "└─ Outfits: Graphically Presented Below 😉\n\n"
        "┌ Pet Details:\n"
        f"├─ Equipped?: {pet_equipped}\n"
        f"├─ Pet Name: {pet_name}\n"
        f"├─ Pet Type: {pet_type}\n"
        f"├─ Pet Exp: {pet_exp}\n"
        f"└─ Pet Level: {pet_level}\n\n"
        "┌ Guild Information:\n"
        f"├─ Guild ID: {guild_id}\n"
        f"├─ Guild Name: {guild_name}\n"
        f"├─ Guild Level: {guild_level}\n"
        f"├─ Live Members: {member_num}/{capacity}\n"
        "└─ Leader Information:\n"
        f"    ├─ Leader Name: {l_name}\n"
        f"    ├─ Leader UID: {l_uid}\n"
        f"    ├─ Leader Level: {l_lvl} (Exp: {l_exp})\n"
        f"    ├─ Leader Region: {l_reg}\n"
        f"    ├─ Leader Most Recent OB: {l_ob}\n"
        f"    ├─ Leader Title Name: {l_title}\n"
        f"    ├─ Leader Booyah Pass: {l_bp}\n"
        f"    ├─ Leader Current Bp Badges: {l_badges}\n"
        f"    ├─ Leader Br Rank: {l_br}\n"
        f"    ├─ Leader Cs Rank: {l_cs}\n"
        f"    ├─ Leader Created At: {l_created}\n"
        f"    └─ Leader Last Login: {l_login}\n\n"
        "┌ Public Craftland Maps:\n"
        "Not Found"
    )


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Free Fire Info Bot (Read-Only)\n\n"
        "Commands:\n"
        "/get <uid> [server] — All details (Info + Guild + Banner + Outfit)\n"
        "/wishlist <uid> — Check wishlist\n"
        "/duo <uid> — Check Dynamic Duo\n"
        "/health — API status"
    )


async def get_all_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /get <uid> [server]\nExample: /get 1550886557 IND")
        return

    uid = context.args[0].strip()
    server = context.args[1].upper().strip() if len(context.args) > 1 else DEFAULT_SERVER
    status_msg = await update.message.reply_text(f"Fetching all details for {uid} ({server})...")

    # 1. Player Info
    try:
        player_data = safe_get_json("/get_player_personal_show", {"uid": uid, "server": server})
    except Exception as e:
        await status_msg.edit_text(f"Failed to fetch player info for {uid}.\nError: {e}")
        return

    # 2. Optional Guild fallback
    guild_data = {}
    try:
        guild_data = safe_get_json("/guildinfo", {"uid": uid, "server": server})
    except Exception:
        pass

    # Send full text block
    text = format_player_info(player_data, guild_data, uid, server)
    await status_msg.edit_text(text[:4096])

    # 3. Banner image (tries /banner/all first, then /cfullbanner)
    banner_bytes = (
        safe_get_image("/banner/all", {"uid": uid, "server": server})
        or safe_get_image("/cfullbanner", {"uid": uid, "server": server})
    )
    if banner_bytes:
        await update.message.reply_photo(
            photo=InputFile(io.BytesIO(banner_bytes), filename=f"banner_{uid}.png"),
            caption=f"Banner — {uid} ({server})",
        )

    # 4. Outfit image
    outfit_bytes = safe_get_image("/outfit/all", {"uid": uid, "server": server})
    if outfit_bytes:
        await update.message.reply_photo(
            photo=InputFile(io.BytesIO(outfit_bytes), filename=f"outfit_{uid}.png"),
            caption=f"Outfit — {uid} ({server})",
        )

    if not banner_bytes and not outfit_bytes:
        await update.message.reply_text("Note: Banner and Outfit image endpoints did not return an image for this UID.")


async def wishlist_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /wishlist <uid>")
        return
    uid = context.args[0].strip()
    msg = await update.message.reply_text("Checking wishlist...")
    try:
        data = safe_get_json("/wishlist", {"uid": uid})
        await msg.edit_text(f"Wishlist ({uid}):\n{str(data)[:3900]}")
    except Exception as e:
        await msg.edit_text(f"Wishlist lookup failed.\nError: {e}")


async def duo_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /duo <uid>")
        return
    uid = context.args[0].strip()
    msg = await update.message.reply_text("Checking Dynamic Duo...")
    try:
        data = safe_get_json("/dynamicDuo", {"uid": uid})
        await msg.edit_text(f"Dynamic Duo ({uid}):\n{str(data)[:3900]}")
    except Exception as e:
        await msg.edit_text(f"Dynamic Duo lookup failed.\nError: {e}")


async def health_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        data = safe_get_json("/health")
        await update.message.reply_text(
            f"API Status: {data.get('status', 'unknown')}\n"
            f"Endpoints: {data.get('total_endpoints', '?')}"
        )
    except Exception as e:
        await update.message.reply_text(f"API unreachable: {e}")


async def post_init(app: Application):
    await app.bot.set_my_commands([
        BotCommand("start", "Show bot commands"),
        BotCommand("get", "All details: Info + Guild + Banner + Outfit"),
        BotCommand("wishlist", "Check player wishlist"),
        BotCommand("duo", "Check Dynamic Duo"),
        BotCommand("health", "Check API status"),
    ])


def main():
    if not BOT_TOKEN:
        raise RuntimeError("Set BOT_TOKEN environment variable before running.")
    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("get", get_all_cmd))
    app.add_handler(CommandHandler("wishlist", wishlist_cmd))
    app.add_handler(CommandHandler("duo", duo_cmd))
    app.add_handler(CommandHandler("health", health_cmd))
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
