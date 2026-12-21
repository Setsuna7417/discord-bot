# -*- coding: utf-8 -*-
"""
Discord Bot
功能：
- 語音頻道時長統計（台灣時間 UTC+8）
- 個人累計時長：!語音
- 時長排行榜：!語音排行
- 日本詩句抽籤：!抽籤 / !omikuji / !おみくじ
- 關係系統：!告白 / !摯友 / !閨蜜 / !宿敵 / !關係 / !關係卡 / !親密度排行

請先修改 config.json，填入新的 Bot Token 與回報頻道 ID。
"""

import io
import json
import os
import random
from pathlib import Path
from collections import defaultdict
from datetime import datetime, timedelta

import aiohttp
import discord
from discord.ext import commands, tasks
import pytz
from PIL import Image, ImageDraw, ImageFont, ImageOps

BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "config.json"
LOYALTY_FILE = BASE_DIR / "loyalty.json"
OMIKUJI_FILE = BASE_DIR / "omikuji.json"
STREAMERS_FILE = BASE_DIR / "streamers.json"
RELATIONS_FILE = BASE_DIR / "relationships.json"

TAIWAN_TZ = pytz.timezone("Asia/Taipei")


def taiwan_now():
    """取得帶有台灣時區資訊的現在時間。"""
    return datetime.now(TAIWAN_TZ)


def load_json(path, default):
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except json.JSONDecodeError as exc:
        raise RuntimeError("{} 格式錯誤：{}".format(path.name, exc))


def save_json(path, data):
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


config = load_json(CONFIG_FILE, {})
# 優先讀取環境變數（GitHub Secrets），沒有才讀 config.json
TOKEN = (os.environ.get("DISCORD_TOKEN") or config.get("token", "")).strip()
REPORT_CHANNEL_ID = int(os.environ.get("REPORT_CHANNEL_ID") or config.get("report_channel_id", 0) or 0)
# 歡迎 / 離開訊息的頻道（離開頻道沒填就用歡迎頻道）
WELCOME_CHANNEL_ID = int(os.environ.get("WELCOME_CHANNEL_ID") or config.get("welcome_channel_id", 0) or 0)
LEAVE_CHANNEL_ID = int(os.environ.get("LEAVE_CHANNEL_ID") or config.get("leave_channel_id", 0) or 0) or WELCOME_CHANNEL_ID
# Twitch 開台通知
TWITCH_CLIENT_ID = (os.environ.get("TWITCH_CLIENT_ID") or config.get("twitch_client_id", "")).strip()
TWITCH_CLIENT_SECRET = (os.environ.get("TWITCH_CLIENT_SECRET") or config.get("twitch_client_secret", "")).strip()
TWITCH_ADMIN_CHANNEL_ID = int(os.environ.get("TWITCH_ADMIN_CHANNEL_ID") or config.get("twitch_admin_channel_id", 0) or 0)
TWITCH_NOTIFY_CHANNEL_ID = int(os.environ.get("TWITCH_NOTIFY_CHANNEL_ID") or config.get("twitch_notify_channel_id", 0) or 0)
# 關係指令可以使用的頻道（空的話所有頻道都能用）
RELATION_CHANNEL_IDS = [int(c) for c in config.get("relation_channel_ids", []) if int(c)]
TWITCH_ENABLED = bool(TWITCH_CLIENT_ID and TWITCH_CLIENT_SECRET and TWITCH_NOTIFY_CHANNEL_ID)

if not TOKEN or TOKEN == "請填入新的 Bot Token":
    raise RuntimeError("找不到 Bot Token：請設定 DISCORD_TOKEN 環境變數（GitHub Secret），或在 config.json 填入。")

loyalty_data = load_json(LOYALTY_FILE, {})
omikuji_data = load_json(OMIKUJI_FILE, [])

if not isinstance(omikuji_data, list) or not omikuji_data:
    raise RuntimeError("omikuji.json 必須是非空的 JSON 陣列。")

intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.voice_states = True

bot = commands.Bot(command_prefix="!", intents=intents)

# 每個語音頻道的本次活動開始時間
voice_sessions = {}
# 每個語音頻道中，每位使用者的進入時間
join_times = defaultdict(dict)
# 每個語音頻道中，本次活動每位使用者累積的時間
durations = defaultdict(lambda: defaultdict(timedelta))


def save_loyalty():
    save_json(LOYALTY_FILE, loyalty_data)


@bot.event
async def on_ready():
    print("已登入：{}".format(bot.user))
    if TWITCH_ENABLED and not twitch_check.is_running():
        twitch_check.start()
        print("Twitch 開台通知已啟動，追蹤 {} 位主播".format(len(streamers_data["streamers"])))
    elif not TWITCH_ENABLED:
        print("Twitch 開台通知未啟用（config.json 未填 twitch_client_id / twitch_client_secret / twitch_notify_channel_id）")
    if not voice_intimacy_tick.is_running():
        voice_intimacy_tick.start()
    print("台灣時間：{}".format(taiwan_now().strftime("%Y/%m/%d %H:%M:%S")))


@bot.event
async def on_voice_state_update(member, before, after):
    if member.bot:
        return

    now = taiwan_now()

    # 加入語音，或從其他語音頻道移入
    if after.channel and (before.channel is None or after.channel.id != before.channel.id):
        new_channel_id = after.channel.id
        if new_channel_id not in voice_sessions:
            voice_sessions[new_channel_id] = now
        join_times[new_channel_id][member.id] = now

    # 離開語音，或移動到其他語音頻道
    if before.channel and (after.channel is None or after.channel.id != before.channel.id):
        old_channel_id = before.channel.id
        join_time = join_times[old_channel_id].pop(member.id, None)

        if join_time:
            elapsed = now - join_time
            durations[old_channel_id][member.id] += elapsed
            key = str(member.id)
            loyalty_data[key] = loyalty_data.get(key, 0) + elapsed.total_seconds()
            save_loyalty()

        # 語音頻道已沒有其他非機器人使用者，結算本次活動
        remaining_people = [m for m in before.channel.members if not m.bot]
        if not remaining_people and old_channel_id in voice_sessions:
            start_time = voice_sessions.pop(old_channel_id)
            total_duration = now - start_time

            embed = discord.Embed(title="📌 語音結束", color=0x5DADE2)
            embed.add_field(name="語音頻道", value=before.channel.name, inline=False)
            embed.add_field(name="開始時間", value=start_time.strftime("%Y/%m/%d %H:%M:%S"), inline=True)
            embed.add_field(name="結束時間", value=now.strftime("%Y/%m/%d %H:%M:%S"), inline=True)
            embed.add_field(name="總語音時長", value=str(total_duration).split(".")[0], inline=False)

            lines = []
            for user_id, elapsed in durations[old_channel_id].items():
                lines.append("<@{}> - {}".format(user_id, str(elapsed).split(".")[0]))

            embed.add_field(
                name="參與者",
                value="\n".join(lines) if lines else "無成員參與或未能正確記錄。",
                inline=False
            )
            embed.set_footer(text=now.strftime("%Y/%m/%d %H:%M 台灣時間"))

            report_channel = bot.get_channel(REPORT_CHANNEL_ID)
            if report_channel is None and REPORT_CHANNEL_ID:
                try:
                    report_channel = await bot.fetch_channel(REPORT_CHANNEL_ID)
                except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                    report_channel = None

            if report_channel:
                await report_channel.send(embed=embed)
            else:
                print("找不到回報頻道，請檢查 config.json 的 report_channel_id。")

            durations[old_channel_id].clear()
            join_times[old_channel_id].clear()


# ===== 歡迎 / 離開訊息 =====

FONT_CANDIDATES = [
    "C:/Windows/Fonts/msjh.ttc",      # 微軟正黑體（中日文都能顯示）
    "C:/Windows/Fonts/msjhbd.ttc",
    "C:/Windows/Fonts/meiryo.ttc",
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def load_font(size):
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def make_welcome_card(avatar_bytes, name, member_no):
    """產生黑底、圓形頭像、白框的歡迎圖。"""
    width, height = 1000, 440
    card = Image.new("RGB", (width, height), (10, 10, 12))
    draw = ImageDraw.Draw(card)

    size = 220
    avatar = Image.open(io.BytesIO(avatar_bytes)).convert("RGBA")
    avatar = ImageOps.fit(avatar, (size, size))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size, size), fill=255)
    ax, ay = (width - size) // 2, 40
    ring = 8
    draw.ellipse((ax - ring, ay - ring, ax + size + ring, ay + size + ring), fill=(255, 255, 255))
    card.paste(avatar, (ax, ay), mask)

    title = "{} just joined the server".format(name)
    font_title = load_font(40)
    while draw.textlength(title, font=font_title) > width - 60 and font_title.size > 20:
        font_title = load_font(font_title.size - 2)
    draw.text((width // 2, 320), title, font=font_title, fill=(255, 255, 255), anchor="mm")
    draw.text((width // 2, 375), "Member #{}".format(member_no), font=load_font(28),
              fill=(170, 170, 170), anchor="mm")

    buf = io.BytesIO()
    card.save(buf, "PNG")
    buf.seek(0)
    return buf


async def get_channel_safe(channel_id):
    if not channel_id:
        return None
    channel = bot.get_channel(channel_id)
    if channel is None:
        try:
            channel = await bot.fetch_channel(channel_id)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            channel = None
    return channel


@bot.event
async def on_member_join(member):
    channel = await get_channel_safe(WELCOME_CHANNEL_ID)
    if channel is None:
        print("找不到歡迎頻道，請檢查 config.json 的 welcome_channel_id。")
        return
    text = "よろしく {}, いらっしゃいませ **{}**!".format(member.mention, member.guild.name)
    try:
        avatar_bytes = await member.display_avatar.replace(size=256, format="png").read()
        card = make_welcome_card(avatar_bytes, member.name, member.guild.member_count)
        await channel.send(text, file=discord.File(card, filename="welcome.png"))
    except Exception as exc:  # 圖片失敗時至少送出文字
        print("歡迎圖產生失敗：{}".format(exc))
        await channel.send(text)


@bot.event
async def on_member_remove(member):
    channel = await get_channel_safe(LEAVE_CHANNEL_ID)
    if channel is None:
        print("找不到離開頻道，請檢查 config.json 的 leave_channel_id。")
        return
    await channel.send("**{}** 夸走囉~".format(member.display_name))


@bot.command(name="測試歡迎")
async def test_welcome(ctx):
    """管理員用：用自己的帳號預覽歡迎與離開訊息；有問題會直接回覆原因。"""
    if not ctx.author.guild_permissions.administrator:
        await ctx.send("`!測試歡迎` 只有管理員能使用。")
        return
    problems = []
    for label, key, channel_id in (("歡迎", "welcome_channel_id", WELCOME_CHANNEL_ID),
                                   ("離開", "leave_channel_id", LEAVE_CHANNEL_ID)):
        channel = await get_channel_safe(channel_id)
        if channel is None:
            problems.append("找不到{}頻道（config.json 的 `{}` 是 `{}`），請確認 ID 是否正確、bot 看得到這個頻道。".format(
                label, key, channel_id))
            continue
        perms = channel.permissions_for(ctx.guild.me)
        missing = [name for name, ok in (("檢視頻道", perms.view_channel), ("傳送訊息", perms.send_messages),
                                         ("附加檔案", perms.attach_files)) if not ok]
        if missing:
            problems.append("bot 在{}頻道 {} 缺少權限：{}".format(label, channel.mention, "、".join(missing)))
    if problems:
        await ctx.send("⚠️ 歡迎訊息無法發送：\n" + "\n".join(problems))
        return
    try:
        await on_member_join(ctx.author)
        await on_member_remove(ctx.author)
    except Exception as exc:
        await ctx.send("⚠️ 歡迎訊息發送失敗：{!r}".format(exc))
        raise
    if ctx.channel.id not in (WELCOME_CHANNEL_ID, LEAVE_CHANNEL_ID):
        await ctx.send("✅ 已送出測試訊息到 <#{}>。".format(WELCOME_CHANNEL_ID))


# ===== Twitch 開台通知 =====

# streamers: 追蹤的主播帳號（小寫）；notified: 已通知過的直播 ID，避免重開 bot 時重複通知
streamers_data = load_json(STREAMERS_FILE, {"streamers": [], "notified": {}})
streamers_data.setdefault("streamers", [])
streamers_data.setdefault("notified", {})
twitch_token = {"value": "", "expires": 0.0}


def save_streamers():
    save_json(STREAMERS_FILE, streamers_data)


async def twitch_get(session, path, params):
    """呼叫 Twitch Helix API，必要時自動取得 / 更新 App Access Token。"""
    import time
    for attempt in range(2):
        if not twitch_token["value"] or time.time() > twitch_token["expires"]:
            async with session.post("https://id.twitch.tv/oauth2/token", params={
                "client_id": TWITCH_CLIENT_ID,
                "client_secret": TWITCH_CLIENT_SECRET,
                "grant_type": "client_credentials",
            }) as resp:
                data = await resp.json()
                if resp.status != 200:
                    raise RuntimeError("Twitch 驗證失敗，請檢查 Client ID / Secret：{}".format(data))
                twitch_token["value"] = data["access_token"]
                twitch_token["expires"] = time.time() + data.get("expires_in", 3600) - 300
        headers = {"Client-Id": TWITCH_CLIENT_ID, "Authorization": "Bearer " + twitch_token["value"]}
        async with session.get("https://api.twitch.tv/helix/" + path, params=params, headers=headers) as resp:
            if resp.status == 401 and attempt == 0:
                twitch_token["value"] = ""
                continue
            resp.raise_for_status()
            return (await resp.json()).get("data", [])
    return []


@tasks.loop(seconds=60)
async def twitch_check():
    try:
        await _twitch_check()
    except Exception as exc:  # 任何錯誤都不讓檢查迴圈停掉
        print("Twitch 檢查發生錯誤（下一分鐘會再試）：{!r}".format(exc))


async def _twitch_check():
    logins = streamers_data["streamers"]
    if not logins:
        return
    channel = await get_channel_safe(TWITCH_NOTIFY_CHANNEL_ID)
    if channel is None:
        print("找不到 Twitch 通知頻道，請檢查 twitch_notify_channel_id。")
        return
    try:
        async with aiohttp.ClientSession() as session:
            live = []
            for i in range(0, len(logins), 100):
                params = [("user_login", name) for name in logins[i:i + 100]]
                live += await twitch_get(session, "streams", params)
    except Exception as exc:
        print("Twitch 查詢失敗：{}".format(exc))
        return

    live_now = {}
    for stream in live:
        login = stream["user_login"].lower()
        live_now[login] = stream["id"]
        if streamers_data["notified"].get(login) == stream["id"]:
            continue  # 這場已經通知過
        url = "https://www.twitch.tv/" + login
        embed = discord.Embed(title=stream.get("title") or "（無標題）", url=url, color=0x9146FF)
        embed.set_author(name="{} 開台囉！".format(stream["user_name"]), url=url)
        embed.add_field(name="遊戲", value=stream.get("game_name") or "未設定", inline=True)
        embed.add_field(name="觀眾", value=str(stream.get("viewer_count", 0)), inline=True)
        thumb = stream.get("thumbnail_url", "").replace("{width}", "640").replace("{height}", "360")
        if thumb:
            embed.set_image(url="{}?t={}".format(thumb, int(taiwan_now().timestamp())))
        embed.set_footer(text=taiwan_now().strftime("%Y/%m/%d %H:%M 台灣時間"))
        try:
            await channel.send("🔴 **{}** 正在直播！ {}".format(stream["user_name"], url), embed=embed)
        except discord.Forbidden:
            print("無法在 Twitch 通知頻道發訊息：bot 缺少「檢視頻道 / 傳送訊息 / 嵌入連結」權限。下一分鐘會再試。")
            continue
        except discord.HTTPException as exc:
            print("Twitch 通知發送失敗（下一分鐘會再試）：{}".format(exc))
            continue
        streamers_data["notified"][login] = stream["id"]

    # 已下播的主播清掉紀錄，下次開台才會再通知
    for login in list(streamers_data["notified"]):
        if login not in live_now:
            del streamers_data["notified"][login]
    save_streamers()


def in_admin_channel():
    async def predicate(ctx):
        return ctx.channel.id == TWITCH_ADMIN_CHANNEL_ID
    return commands.check(predicate)


@bot.command(name="主播新增")
@in_admin_channel()
async def streamer_add(ctx, login: str):
    login = login.strip().lower().rstrip("/").split("/")[-1]  # 也接受貼整個網址
    if not TWITCH_ENABLED:
        await ctx.send("Twitch 通知尚未設定，請先在 config.json 填入 Twitch 的 Client ID / Secret 與通知頻道。")
        return
    if login in streamers_data["streamers"]:
        await ctx.send("**{}** 已經在推薦清單裡了。".format(login))
        return
    try:
        async with aiohttp.ClientSession() as session:
            users = await twitch_get(session, "users", [("login", login)])
    except Exception as exc:
        await ctx.send("查詢 Twitch 失敗：{}".format(exc))
        return
    if not users:
        await ctx.send("找不到 Twitch 帳號 **{}**，請確認拼字（是網址最後那段）。".format(login))
        return
    streamers_data["streamers"].append(login)
    save_streamers()
    await ctx.send("✅ 已新增 **{}**（{}），開台時會通知。".format(users[0]["display_name"], login))


@bot.command(name="主播刪除")
@in_admin_channel()
async def streamer_remove(ctx, login: str):
    login = login.strip().lower().rstrip("/").split("/")[-1]
    if login not in streamers_data["streamers"]:
        await ctx.send("清單裡沒有 **{}**。".format(login))
        return
    streamers_data["streamers"].remove(login)
    streamers_data["notified"].pop(login, None)
    save_streamers()
    await ctx.send("🗑️ 已刪除 **{}**。".format(login))


@bot.command(name="主播列表")
@in_admin_channel()
async def streamer_list(ctx):
    names = streamers_data["streamers"]
    if not names:
        await ctx.send("目前沒有推薦的主播。用 `!主播新增 帳號` 新增。")
        return
    lines = ["{}. [{}](https://www.twitch.tv/{})".format(i + 1, n, n) for i, n in enumerate(names)]
    embed = discord.Embed(title="📺 推薦主播（{} 位）".format(len(names)), description="\n".join(lines), color=0x9146FF)
    await ctx.send(embed=embed)


# ===== 關係系統 =====

# 關係類型：名額（None 表示不限）、是否需要對方同意、卡片顏色
RELATION_TYPES = {
    "伴侶": {"limit": 1, "mutual": True, "color": (255, 105, 140), "emoji": "💍"},
    "摯友": {"limit": 3, "mutual": True, "color": (90, 170, 255), "emoji": "🤝"},
    "閨蜜": {"limit": 3, "mutual": True, "color": (190, 140, 255), "emoji": "🌸"},
    "宿敵": {"limit": None, "mutual": False, "color": (230, 70, 60), "emoji": "⚔️"},
}
REQUEST_TIMEOUT = 600          # 邀請有效時間（秒）
INTIMACY_PER_MINUTE = 1        # 一起在語音每分鐘加的親密度

# relations：[{"type", "a", "b", "since", "intimacy"}]；宿敵的 a 是宣告的人
relations_data = load_json(RELATIONS_FILE, {"relations": []})
relations_data.setdefault("relations", [])
pending_requests = set()       # 等待回覆中的配對，避免重複邀請


def save_relations():
    save_json(RELATIONS_FILE, relations_data)


def find_relation(user1, user2):
    ids = {str(user1), str(user2)}
    for rel in relations_data["relations"]:
        if {rel["a"], rel["b"]} == ids:
            return rel
    return None


def user_relations(user_id):
    uid = str(user_id)
    return [r for r in relations_data["relations"] if uid in (r["a"], r["b"])]


def count_relations(user_id, rtype):
    return sum(1 for r in user_relations(user_id) if r["type"] == rtype)


def other_id(rel, user_id):
    return int(rel["b"] if rel["a"] == str(user_id) else rel["a"])


def days_together(rel):
    since = datetime.strptime(rel["since"], "%Y-%m-%d").date()
    return (taiwan_now().date() - since).days + 1


def level_info(points):
    """回傳（等級, 這一級已累積, 升下一級需要）。Lv.n 升級需要 60×n 點（= 一起語音 n 小時）。"""
    level, need = 1, 60
    while points >= need:
        points -= need
        level += 1
        need = 60 * level
    return level, points, need


def format_minutes(minutes):
    hours, mins = divmod(int(minutes), 60)
    return "{} 小時 {} 分".format(hours, mins) if hours else "{} 分".format(mins)


def relation_problem(rtype, a, b):
    """檢查 a 和 b 能不能建立這個關係，不行就回傳原因。"""
    if a.id == b.id:
        return "不能跟自己建立關係喔。"
    if b.bot:
        return "不能跟機器人建立關係喔。"
    existing = find_relation(a.id, b.id)
    if existing:
        return "{} 和 {} 已經是 **{}** 了。".format(a.display_name, b.display_name, existing["type"])
    limit = RELATION_TYPES[rtype]["limit"]
    if limit:
        for m in (a, b):
            if count_relations(m.id, rtype) >= limit:
                return "{} 的{}名額已滿（{}/{}）。".format(m.display_name, rtype, limit, limit)
    return None


def add_relation(rtype, a, b):
    rel = {"type": rtype, "a": str(a.id), "b": str(b.id),
           "since": taiwan_now().strftime("%Y-%m-%d"), "intimacy": 0}
    relations_data["relations"].append(rel)
    save_relations()
    return rel


def in_relation_channel():
    async def predicate(ctx):
        return not RELATION_CHANNEL_IDS or ctx.channel.id in RELATION_CHANNEL_IDS
    return commands.check(predicate)


class RelationRequestView(discord.ui.View):
    """關係邀請的「接受 / 拒絕」按鈕，只有被邀請的人能按。"""

    def __init__(self, rtype, requester, target):
        super().__init__(timeout=REQUEST_TIMEOUT)
        self.rtype, self.requester, self.target = rtype, requester, target
        self.pair = frozenset((requester.id, target.id))
        self.message = None

    async def interaction_check(self, interaction):
        if interaction.user.id != self.target.id:
            await interaction.response.send_message("這不是給你的邀請喔。", ephemeral=True)
            return False
        return True

    async def finish(self, interaction, text):
        pending_requests.discard(self.pair)
        self.stop()
        await interaction.response.edit_message(content=text, view=None)

    @discord.ui.button(label="接受", style=discord.ButtonStyle.success)
    async def accept(self, interaction, button):
        problem = relation_problem(self.rtype, self.requester, self.target)
        if problem:
            await self.finish(interaction, "❌ 無法成為{}：{}".format(self.rtype, problem))
            return
        add_relation(self.rtype, self.requester, self.target)
        await self.finish(interaction, "{} {} 和 {} 成為 **{}** 了！一起待在語音頻道就會累積親密度。".format(
            RELATION_TYPES[self.rtype]["emoji"], self.requester.mention, self.target.mention, self.rtype))

    @discord.ui.button(label="拒絕", style=discord.ButtonStyle.secondary)
    async def decline(self, interaction, button):
        await self.finish(interaction, "💔 {} 拒絕了 {} 的{}邀請。".format(
            self.target.display_name, self.requester.display_name, self.rtype))

    async def on_timeout(self):
        pending_requests.discard(self.pair)
        if self.message:
            try:
                await self.message.edit(content="⌛ {} 對 {} 的{}邀請已過期。".format(
                    self.requester.display_name, self.target.display_name, self.rtype), view=None)
            except discord.HTTPException:
                pass


async def send_relation_request(ctx, rtype, target, prompt):
    problem = relation_problem(rtype, ctx.author, target)
    if problem:
        await ctx.send("❌ " + problem)
        return
    pair = frozenset((ctx.author.id, target.id))
    if pair in pending_requests:
        await ctx.send("你們之間已經有一個邀請在等待回覆了。")
        return
    pending_requests.add(pair)
    view = RelationRequestView(rtype, ctx.author, target)
    view.message = await ctx.send(prompt.format(a=ctx.author.mention, b=target.mention), view=view)


@bot.command(name="告白", usage="!告白 @對方")
@in_relation_channel()
async def rel_confess(ctx, target: discord.Member):
    await send_relation_request(ctx, "伴侶", target, "💍 {a} 向 {b} 告白了！{b} 要接受嗎？（10 分鐘內有效）")


@bot.command(name="摯友", usage="!摯友 @對方")
@in_relation_channel()
async def rel_best_friend(ctx, target: discord.Member):
    await send_relation_request(ctx, "摯友", target, "🤝 {a} 想和 {b} 成為摯友！{b} 要接受嗎？（10 分鐘內有效）")


@bot.command(name="閨蜜", usage="!閨蜜 @對方")
@in_relation_channel()
async def rel_bestie(ctx, target: discord.Member):
    await send_relation_request(ctx, "閨蜜", target, "🌸 {a} 想和 {b} 成為閨蜜！{b} 要接受嗎？（10 分鐘內有效）")


@bot.command(name="宿敵", usage="!宿敵 @對方")
@in_relation_channel()
async def rel_nemesis(ctx, target: discord.Member):
    problem = relation_problem("宿敵", ctx.author, target)
    if problem:
        await ctx.send("❌ " + problem)
        return
    add_relation("宿敵", ctx.author, target)
    await ctx.send("⚔️ {} 宣告 {} 是自己的 **宿敵**！".format(ctx.author.mention, target.mention))


@bot.command(name="解除關係", aliases=["分手"], usage="!解除關係 @對方")
@in_relation_channel()
async def rel_remove(ctx, target: discord.Member):
    rel = find_relation(ctx.author.id, target.id)
    if not rel:
        await ctx.send("你和 {} 之間沒有關係。".format(target.display_name))
        return
    if rel["type"] == "宿敵" and rel["a"] != str(ctx.author.id):
        await ctx.send("宿敵是 {} 單方面宣告的，只有對方能解除。".format(target.display_name))
        return
    relations_data["relations"].remove(rel)
    save_relations()
    if rel["type"] == "伴侶":
        text = "💔 {} 和 {} 分手了。".format(ctx.author.mention, target.mention)
    else:
        text = "{} 解除了和 {} 的{}關係。".format(ctx.author.mention, target.mention, rel["type"])
    await ctx.send(text)


@bot.command(name="關係", usage="!關係 [@某人]")
@in_relation_channel()
async def rel_list(ctx, member: discord.Member = None):
    member = member or ctx.author
    rels = user_relations(member.id)
    embed = discord.Embed(title="{} 的關係".format(member.display_name), color=0xFF698C)
    for rtype, info in RELATION_TYPES.items():
        lines = []
        for rel in rels:
            if rel["type"] != rtype:
                continue
            other = "<@{}>".format(other_id(rel, member.id))
            if rtype == "宿敵":
                who = "（自己宣告）" if rel["a"] == str(member.id) else "（被對方宣告）"
                lines.append("{} {} · 第 {} 天".format(other, who, days_together(rel)))
            else:
                lines.append("{} · 第 {} 天 · Lv.{}".format(other, days_together(rel), level_info(rel["intimacy"])[0]))
        if info["limit"]:
            name = "{} {}（{}/{}）".format(info["emoji"], rtype, len(lines), info["limit"])
        else:
            name = "{} {}".format(info["emoji"], rtype)
        embed.add_field(name=name, value="\n".join(lines) or "—", inline=False)
    embed.set_footer(text="用 !關係卡 @對方 查看關係卡")
    await ctx.send(embed=embed)


def _paste_avatar(card, draw, avatar_bytes, cx, top, size):
    avatar = Image.open(io.BytesIO(avatar_bytes)).convert("RGBA")
    avatar = ImageOps.fit(avatar, (size, size))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size, size), fill=255)
    ax, ring = cx - size // 2, 7
    draw.ellipse((ax - ring, top - ring, ax + size + ring, top + size + ring), fill=(255, 255, 255))
    card.paste(avatar, (ax, top), mask)


def _draw_heart(card, cx, cy, size, color):
    """畫一顆愛心（先放大畫再縮小，邊緣比較平滑）。"""
    s = size * 4
    layer = Image.new("L", (s, s), 0)
    d = ImageDraw.Draw(layer)
    r = s // 4
    d.ellipse((0, 0, 2 * r, 2 * r), fill=255)
    d.ellipse((s - 2 * r, 0, s, 2 * r), fill=255)
    d.polygon([(s * 0.03, r * 1.35), (s * 0.97, r * 1.35), (s / 2, s * 0.95)], fill=255)
    layer = layer.resize((size, size), Image.LANCZOS)
    card.paste(Image.new("RGB", (size, size), color), (cx - size // 2, cy - size // 2), layer)


def _fit_text(draw, text, size, max_width, min_size=18):
    font = load_font(size)
    while draw.textlength(text, font=font) > max_width and font.size > min_size:
        font = load_font(font.size - 2)
    return font


def make_relation_card(rel, avatar_a, avatar_b, name_a, name_b):
    """黑底、兩個圓形頭像，中間是關係類型，下方是天數與親密度進度條。"""
    info = RELATION_TYPES[rel["type"]]
    color = info["color"]
    width, height = 1000, 440
    card = Image.new("RGB", (width, height), (10, 10, 12))
    draw = ImageDraw.Draw(card)

    size, top = 180, 40
    _paste_avatar(card, draw, avatar_a, 230, top, size)
    _paste_avatar(card, draw, avatar_b, width - 230, top, size)
    for cx, name in ((230, name_a), (width - 230, name_b)):
        draw.text((cx, top + size + 34), name, font=_fit_text(draw, name, 30, 300),
                  fill=(255, 255, 255), anchor="mm")

    # 中間：愛心（宿敵是 VS）+ 關係類型
    if rel["type"] == "宿敵":
        draw.text((width // 2, 115), "VS", font=load_font(64), fill=color, anchor="mm")
    else:
        _draw_heart(card, width // 2, 112, 70, color)
    draw.text((width // 2, 190), rel["type"], font=load_font(44), fill=color, anchor="mm")

    days = days_together(rel)
    if rel["type"] == "宿敵":
        draw.text((width // 2, 330), "{} 視 {} 為宿敵".format(name_a, name_b),
                  font=_fit_text(draw, "{} 視 {} 為宿敵".format(name_a, name_b), 30, width - 120),
                  fill=(255, 255, 255), anchor="mm")
        draw.text((width // 2, 380), "宣戰第 {} 天".format(days), font=load_font(28),
                  fill=(170, 170, 170), anchor="mm")
    else:
        draw.text((width // 2, 312), "在一起第 {} 天".format(days), font=load_font(30),
                  fill=(255, 255, 255), anchor="mm")
        level, cur, need = level_info(rel["intimacy"])
        x0, x1, y0, y1 = 150, width - 150, 342, 368
        draw.rounded_rectangle((x0, y0, x1, y1), radius=13, fill=(45, 45, 52))
        fill_w = int((x1 - x0) * cur / need)
        if fill_w > 0:
            draw.rounded_rectangle((x0, y0, x0 + max(fill_w, 26), y1), radius=13, fill=color)
        draw.text((width // 2, 400), "親密度 Lv.{}　{} / {}　·　一起語音 {}".format(
            level, cur, need, format_minutes(rel["intimacy"] / INTIMACY_PER_MINUTE)),
            font=load_font(24), fill=(170, 170, 170), anchor="mm")

    buf = io.BytesIO()
    card.save(buf, "PNG")
    buf.seek(0)
    return buf


@bot.command(name="關係卡", aliases=["親密度"], usage="!關係卡 @對方")
@in_relation_channel()
async def rel_card(ctx, target: discord.Member = None):
    if target is None:
        partners = [r for r in user_relations(ctx.author.id) if r["type"] == "伴侶"]
        if not partners:
            await ctx.send("用法：`!關係卡 @對方`")
            return
        target = ctx.guild.get_member(other_id(partners[0], ctx.author.id))
        if target is None:
            await ctx.send("找不到你的伴侶，對方可能已經離開伺服器了。")
            return
    rel = find_relation(ctx.author.id, target.id)
    if not rel:
        await ctx.send("你和 {} 之間還沒有關係。".format(target.display_name))
        return
    # 宿敵卡左邊固定放宣告的人
    if rel["type"] == "宿敵" and rel["a"] != str(ctx.author.id):
        a, b = target, ctx.author
    else:
        a, b = ctx.author, target
    async with ctx.typing():
        avatar_a = await a.display_avatar.replace(size=256, format="png").read()
        avatar_b = await b.display_avatar.replace(size=256, format="png").read()
        card = make_relation_card(rel, avatar_a, avatar_b, a.display_name, b.display_name)
    await ctx.send(file=discord.File(card, filename="relation.png"))


@bot.command(name="親密度排行")
@in_relation_channel()
async def rel_leaderboard(ctx):
    rels = sorted((r for r in relations_data["relations"] if r["type"] != "宿敵"),
                  key=lambda r: r["intimacy"], reverse=True)[:10]
    if not rels:
        await ctx.send("目前還沒有任何關係。")
        return
    lines = ["**{}.** {} <@{}> & <@{}> · Lv.{} · {}".format(
        i + 1, RELATION_TYPES[r["type"]]["emoji"], r["a"], r["b"],
        level_info(r["intimacy"])[0], format_minutes(r["intimacy"] / INTIMACY_PER_MINUTE))
        for i, r in enumerate(rels)]
    embed = discord.Embed(title="💞 親密度排行榜（前 10 名）", description="\n".join(lines), color=0xFF698C)
    await ctx.send(embed=embed)


@tasks.loop(minutes=1)
async def voice_intimacy_tick():
    """每分鐘檢查語音頻道：有關係的兩人在同一個頻道就加親密度（拒聽、AFK 頻道不算）。"""
    try:
        pairs = {frozenset((r["a"], r["b"])): r for r in relations_data["relations"] if r["type"] != "宿敵"}
        if not pairs:
            return
        changed = False
        for guild in bot.guilds:
            for channel in list(guild.voice_channels) + list(guild.stage_channels):
                if guild.afk_channel and channel.id == guild.afk_channel.id:
                    continue
                ids = [str(m.id) for m in channel.members
                       if not m.bot and m.voice and not (m.voice.self_deaf or m.voice.deaf)]
                for i in range(len(ids)):
                    for j in range(i + 1, len(ids)):
                        rel = pairs.get(frozenset((ids[i], ids[j])))
                        if rel:
                            rel["intimacy"] += INTIMACY_PER_MINUTE
                            changed = True
        if changed:
            save_relations()
    except Exception as exc:  # 不讓迴圈停掉
        print("親密度計算發生錯誤：{!r}".format(exc))


@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.CheckFailure):
        return  # 不在管理員頻道，或不是管理員：不回應
    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.send("用法：`{}`".format(ctx.command.usage or "!{} 帳號".format(ctx.command.name)))
        return
    if isinstance(error, commands.MemberNotFound):
        await ctx.send("找不到這個成員，請用 @ 提及對方。")
        return
    if isinstance(error, commands.CommandNotFound):
        return
    raise error


@bot.command(name="語音")
async def loyalty(ctx, member: discord.Member = None):
    member = member or ctx.author
    seconds = loyalty_data.get(str(member.id), 0)
    hours, remainder = divmod(int(seconds), 3600)
    minutes, _ = divmod(remainder, 60)
    await ctx.send("{} 的語音總時長：{} 小時 {} 分".format(member.mention, hours, minutes))


@bot.command(name="語音排行")
async def loyalty_leaderboard(ctx):
    if not loyalty_data:
        await ctx.send("目前沒有任何語音紀錄。")
        return

    sorted_data = sorted(loyalty_data.items(), key=lambda item: item[1], reverse=True)
    lines = []
    rank = 1

    for user_id, seconds in sorted_data:
        member = ctx.guild.get_member(int(user_id)) if ctx.guild else None
        if member:
            hours, remainder = divmod(int(seconds), 3600)
            minutes, _ = divmod(remainder, 60)
            lines.append("🏅 **{}. {}** - {} 小時 {} 分".format(
                rank, member.display_name, hours, minutes
            ))
            rank += 1
        if rank > 10:
            break

    embed = discord.Embed(
        title="📈 語音排行榜（前 10 名）",
        description="\n".join(lines) if lines else "無有效紀錄",
        color=0x5DADE2
    )
    embed.set_footer(text=taiwan_now().strftime("%Y/%m/%d %H:%M 台灣時間"))
    await ctx.send(embed=embed)


@bot.command(name="抽籤", aliases=["omikuji", "おみくじ"])
async def draw_fortune(ctx):
    result = random.choice(omikuji_data)

    # 兼容使用者 JSON 欄位：poem_jp、poem_zh
    embed = discord.Embed(title="🎴 今日の詩句抽籤結果", color=0xF5B041)
    embed.add_field(name="運勢", value=result.get("fortune", "未提供"), inline=False)
    embed.add_field(name="詩句（日文）", value=result.get("poem_jp", "未提供"), inline=False)
    embed.add_field(name="詩句（中文）", value=result.get("poem_zh", "未提供"), inline=False)
    embed.add_field(name="解釋", value=result.get("explanation", "無"), inline=False)
    embed.set_footer(text="祝你有個美好的一天！ - {}".format(ctx.author.display_name))
    await ctx.send(embed=embed)


@bot.command(name="台灣時間")
async def show_taiwan_time(ctx):
    await ctx.send("現在台灣時間：{}".format(taiwan_now().strftime("%Y/%m/%d %H:%M:%S")))


bot.run(TOKEN)
