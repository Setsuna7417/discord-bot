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

### Twitch 推薦主播開台通知
1. 到 https://dev.twitch.tv/console 用 Twitch 帳號登入（帳號需要先開啟兩步驟驗證）→ **Register Your Application**：
   - Name：隨便取，例如 `my-discord-bot-notify`
   - OAuth Redirect URLs：`http://localhost`
   - Category：Chat Bot，Client Type：Confidential
2. 建立後點 **Manage**，複製 **Client ID**；按 **New Secret** 產生並複製 **Client Secret**。
3. 填進 `config.json`：
   - `twitch_client_id`、`twitch_client_secret`
   - `twitch_admin_channel_id`：管理員頻道 ID（只有在這個頻道打的指令有效）
   - `twitch_notify_channel_id`：開台通知要發到的頻道 ID
4. 在管理員頻道使用：
   - `!主播新增 帳號`（帳號就是網址 twitch.tv/ 後面那段，也可以直接貼整個網址）
   - `!主播刪除 帳號`
   - `!主播列表`
- 每 60 秒檢查一次，同一場直播只會通知一次。清單存在 `streamers.json`。

### 關係系統
- 在 `config.json` 加上 `"relation_channel_ids": [頻道ID, 頻道ID]` 指定可以使用關係指令的頻道（可以填好幾個，改完要重新啟動 bot）。沒填或填 `[]` 時，所有頻道都能用。在其他頻道打關係指令不會有反應。
- 關係類型：
  - 💍 **伴侶**：`!告白 @對方`，對方按「接受」才成立，每人只能有 1 位。
  - 🤝 **摯友**：`!摯友 @對方`，需要對方同意，每人最多 3 位。
  - 🌸 **閨蜜**：`!閨蜜 @對方`，需要對方同意，每人最多 3 位。
  - ⚔️ **宿敵**：`!宿敵 @對方`，單方面宣告，不用對方同意，也只有宣告的人能解除。
  - 兩個人之間同時只能有一種關係。邀請 10 分鐘內沒回覆就會過期。
- `!解除關係 @對方`（或 `!分手 @對方`）：解除關係。
- `!關係` / `!關係 @某人`：列出所有關係和名額。
- `!關係卡 @對方`（或 `!親密度 @對方`）：產生關係卡圖片，有兩人頭像、關係類型、在一起天數和親密度進度條。只打 `!關係卡` 會顯示自己的伴侶。
- `!親密度排行`：親密度前 10 名。
- **親密度**：有關係的兩個人一起待在同一個語音頻道，每分鐘 +1（一起 10 分鐘 = 10 點）。拒聽（耳機關掉）或在 AFK 頻道不會累積，宿敵沒有親密度。Lv.1 升 Lv.2 需要 60 點，之後每級多 60 點（Lv.n 需要 60×n）。
- 資料存在 `relationships.json`（不會上傳到 GitHub）。

### 其他
- bot 當掉或斷線時，15 秒後會自動重新啟動。
- 語音時數存在資料夾裡的 `loyalty.json`。
- 安裝套件失敗時會跳出提示，詳細原因寫在 `setup.log`。

## 用 GitHub Actions 運行（已停用自動排程）
目前只能在 Actions 頁面手動按 Run workflow。如果要恢復 24 小時運行，把 `.github/workflows/bot.yml` 中 `schedule` 那兩行前面的 `#` 拿掉，並在 Secrets 設定 `DISCORD_TOKEN`。注意：GitHub 條款不允許把 Actions 當作一般主機使用。
**不要同時在電腦和 GitHub 上運行，否則 bot 會重複回覆。**
