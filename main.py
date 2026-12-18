# -*- coding: utf-8 -*-
"""
Discord Bot
功能：
- 語音頻道侍寢時長統計（台灣時間 UTC+8）
- 個人累計時長：!侍寢
- 時長排行榜：!侍寢排行
- 日本詩句抽籤：!抽籤 / !omikuji / !おみくじ

請先修改 config.json，填入新的 Bot Token 與回報頻道 ID。
"""

import io
import json
import os
import random
from pathlib import Path
from collections import defaultdict
from datetime import datetime, timedelta

import discord
from discord.ext import commands
import pytz
from PIL import Image, ImageDraw, ImageFont, ImageOps

BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "config.json"
LOYALTY_FILE = BASE_DIR / "loyalty.json"
OMIKUJI_FILE = BASE_DIR / "omikuji.json"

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

            embed = discord.Embed(title="📌 侍寢結束", color=0x5DADE2)
            embed.add_field(name="語音頻道", value=before.channel.name, inline=False)
            embed.add_field(name="開始時間", value=start_time.strftime("%Y/%m/%d %H:%M:%S"), inline=True)
            embed.add_field(name="結束時間", value=now.strftime("%Y/%m/%d %H:%M:%S"), inline=True)
            embed.add_field(name="總侍寢時長", value=str(total_duration).split(".")[0], inline=False)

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
@commands.has_permissions(administrator=True)
async def test_welcome(ctx):
    """管理員用：用自己的帳號預覽歡迎與離開訊息。"""
    await on_member_join(ctx.author)
    await on_member_remove(ctx.author)


@bot.command(name="侍寢")
async def loyalty(ctx, member: discord.Member = None):
    member = member or ctx.author
    seconds = loyalty_data.get(str(member.id), 0)
    hours, remainder = divmod(int(seconds), 3600)
    minutes, _ = divmod(remainder, 60)
    await ctx.send("{} 的侍寢總時長：{} 小時 {} 分".format(member.mention, hours, minutes))


@bot.command(name="侍寢排行")
async def loyalty_leaderboard(ctx):
    if not loyalty_data:
        await ctx.send("目前沒有任何侍寢紀錄。")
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
        title="📈 侍寢排行榜（前 10 名）",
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
