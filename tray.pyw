# -*- coding: utf-8 -*-
"""在背景執行 Discord bot（不開 cmd 視窗），並在系統匣顯示圖示。

右鍵系統匣圖示可以：查看狀態、開啟記錄檔、重新啟動、結束 bot。
bot 停止時會在 15 秒後自動重新啟動。輸出寫入 bot.log。
"""
import ctypes
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pystray
from PIL import Image, ImageDraw

BASE_DIR = Path(__file__).resolve().parent
LOG_FILE = BASE_DIR / "bot.log"
PYTHON = Path(sys.executable).with_name("python.exe")  # pythonw -> python
CREATE_NO_WINDOW = 0x08000000
RESTART_DELAY = 15
MAX_LOG_BYTES = 2 * 1024 * 1024

# 只允許一個實例（避免開機自動啟動 + 手動啟動跑出兩個 bot）
_mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "DiscordBotTrayMutex")
if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
    ctypes.windll.user32.MessageBoxW(None, "Discord Bot 已經在執行中（請看右下角系統匣）。", "Discord Bot", 0x40)
    sys.exit(0)


def make_icon(color):
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((4, 4, 60, 60), fill=(88, 101, 242))
    d.ellipse((38, 38, 62, 62), fill=color, outline=(255, 255, 255), width=3)
    return img


ICON_RUNNING = make_icon((67, 181, 129))
ICON_STOPPED = make_icon((150, 150, 150))


class BotRunner:
    def __init__(self):
        self.proc = None
        self.stopping = False
        self.status = "啟動中…"
        self.icon = None

    def log(self, text):
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write("[{}] {}\n".format(time.strftime("%Y/%m/%d %H:%M:%S"), text))

    def set_status(self, text, running):
        self.status = text
        if self.icon:
            self.icon.icon = ICON_RUNNING if running else ICON_STOPPED
            self.icon.title = "Discord Bot：" + text
            self.icon.update_menu()

    def loop(self):
        while not self.stopping:
            if LOG_FILE.exists() and LOG_FILE.stat().st_size > MAX_LOG_BYTES:
                LOG_FILE.replace(LOG_FILE.with_suffix(".old.log"))
            self.log("啟動 bot")
            env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
            with LOG_FILE.open("a", encoding="utf-8") as out:
                self.proc = subprocess.Popen(
                    [str(PYTHON), "main.py"], cwd=str(BASE_DIR), env=env,
                    stdout=out, stderr=subprocess.STDOUT, creationflags=CREATE_NO_WINDOW,
                )
                self.set_status("執行中", True)
                code = self.proc.wait()
            if self.stopping:
                break
            self.log("bot 已停止（代碼 {}），{} 秒後重新啟動".format(code, RESTART_DELAY))
            self.set_status("已停止，{} 秒後重啟".format(RESTART_DELAY), False)
            for _ in range(RESTART_DELAY * 10):
                if self.stopping or self.proc is None:
                    break
                time.sleep(0.1)

    def kill(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def restart(self, icon=None, item=None):
        self.log("手動重新啟動")
        self.kill()
        self.proc = None  # 跳過等待，立即重啟

    def open_log(self, icon=None, item=None):
        LOG_FILE.touch()
        os.startfile(str(LOG_FILE))

    def quit(self, icon, item=None):
        self.stopping = True
        self.log("結束 bot")
        self.kill()
        icon.stop()


runner = BotRunner()
menu = pystray.Menu(
    pystray.MenuItem(lambda item: "狀態：" + runner.status, None, enabled=False),
    pystray.MenuItem("開啟記錄檔", runner.open_log),
    pystray.MenuItem("重新啟動 bot", runner.restart),
    pystray.MenuItem("結束 bot", runner.quit),
)
runner.icon = pystray.Icon("DiscordBot", ICON_STOPPED, "Discord Bot", menu)
threading.Thread(target=runner.loop, daemon=True).start()
runner.icon.run()
