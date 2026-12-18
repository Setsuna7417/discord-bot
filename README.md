# Discord Bot

## 在自己的 Windows 電腦上運行（目前使用這個方式）

### 第一次設定
1. 在 GitHub 頁面按 **Code → Download ZIP**，解壓縮到**英文路徑**，例如 `C:\discord-bot`（路徑有中文的話，開機自動啟動可能會失敗）。
2. 把 `config.example.json` 複製一份並改名為 `config.json`，用記事本打開，填入 Bot Token 跟回報頻道 ID。`config.json` 不會被上傳到 GitHub。
3. 雙擊 `start_minimized.vbs`，bot 會在最小化的視窗中啟動，工作列上會出現「Discord Bot」。第一次啟動時會自動在資料夾裡建立 `.venv`，並安裝需要的套件，這些套件和電腦上其他程式（例如 open-webui）的套件是分開的，不會互相影響。

### 開機自動啟動
- 雙擊 `install_autostart.bat`，之後每次登入 Windows，bot 都會自動以最小化的方式啟動。
- 想取消的話，雙擊 `uninstall_autostart.bat`。

### 其他
- bot 當掉或斷線時，15 秒後會自動重新啟動。
- 要關閉 bot，把工作列上的「Discord Bot」視窗打開，然後關掉它。
- 侍寢時數存在資料夾裡的 `loyalty.json`。

## 用 GitHub Actions 運行（已停用自動排程）
目前只能在 Actions 頁面手動按 Run workflow。如果要恢復 24 小時運行，把 `.github/workflows/bot.yml` 中 `schedule` 那兩行前面的 `#` 拿掉，並在 Secrets 設定 `DISCORD_TOKEN`。注意：GitHub 條款不允許把 Actions 當作一般主機使用。
**不要同時在電腦和 GitHub 上運行，否則 bot 會重複回覆。**
