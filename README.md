# Discord Bot

## 在自己的 Windows 電腦上運行（目前使用這個方式）

### 第一次設定
1. 在 GitHub 頁面按 **Code → Download ZIP**，解壓縮到**英文路徑**，例如 `C:\discord-bot`（路徑有中文的話，開機自動啟動可能會失敗）。
2. 把 `config.example.json` 複製一份並改名為 `config.json`，用記事本打開，填入 Bot Token、回報頻道 ID，以及歡迎頻道 `welcome_channel_id` 和離開頻道 `leave_channel_id`（離開頻道填 0 的話，會跟歡迎頻道用同一個）。`config.json` 不會被上傳到 GitHub。
3. 雙擊 `start_bot.vbs`。bot 會在背景執行，不會出現任何視窗，右下角系統匣會多一個藍色圓形圖示，右下角綠點表示執行中，灰點表示已停止。
   - 第一次啟動時會自動在資料夾裡建立 `.venv` 並安裝套件，大約需要一兩分鐘才會看到圖示。這些套件和電腦上其他程式（例如 open-webui）是分開的，不會互相影響。

### 系統匣圖示（在圖示上按右鍵）
- **開啟記錄檔**：查看 bot 的輸出與錯誤訊息（`bot.log`）。
- **重新啟動 bot**
- **結束 bot**

如果圖示被收進「^」裡，可以把它拖到工作列上，之後就會一直顯示。

### 開機自動啟動
- 雙擊 `install_autostart.bat`，之後每次登入 Windows，bot 都會自動在背景啟動。
- 想取消的話，雙擊 `uninstall_autostart.bat`。

### 歡迎 / 離開訊息
- 有人加入伺服器時，會在歡迎頻道發送「よろしく @某人, いらっしゃいませ **伺服器名**!」加一張頭像歡迎圖（Member #人數）。
- 有人離開時，會在離開頻道發送「**某人** 夸走囉~」。
- 管理員可以輸入 `!測試歡迎` 預覽這兩則訊息。
- 需要在 Discord Developer Portal 開啟 **Server Members Intent**。bot 在頻道裡要有「傳送訊息」和「附加檔案」權限。

### 其他
- bot 當掉或斷線時，15 秒後會自動重新啟動。
- 侍寢時數存在資料夾裡的 `loyalty.json`。
- 安裝套件失敗時會跳出提示，詳細原因寫在 `setup.log`。

## 用 GitHub Actions 運行（已停用自動排程）
目前只能在 Actions 頁面手動按 Run workflow。如果要恢復 24 小時運行，把 `.github/workflows/bot.yml` 中 `schedule` 那兩行前面的 `#` 拿掉，並在 Secrets 設定 `DISCORD_TOKEN`。注意：GitHub 條款不允許把 Actions 當作一般主機使用。
**不要同時在電腦和 GitHub 上運行，否則 bot 會重複回覆。**
