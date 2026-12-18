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

import json
import os
import random
from pathlib import Path
from collections import defaultdict
from datetime import datetime, timedelta

import discord
from discord.ext import commands
import pytz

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
