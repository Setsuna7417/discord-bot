# Discord Bot：用 GitHub Actions 運行

## 一次性設定
1. 在 GitHub 建立新的 **Public** repo（Private repo 每月只有 2000 分鐘免費額度，不夠 24 小時運行）。
2. 把這個資料夾的所有檔案上傳（包含 `.github/workflows/bot.yml`）。**不要**上傳 `config.json`。
3. repo → Settings → Secrets and variables → Actions：
   - **Secrets** 分頁 → New repository secret：名稱 `DISCORD_TOKEN`，值填重設後的新 Bot Token。
   - **Variables** 分頁 → New repository variable：名稱 `REPORT_CHANNEL_ID`，值填回報頻道 ID。
4. repo → Actions 分頁 → 若提示要啟用就按啟用 → 左側選「Run Discord bot」→ Run workflow。

## 運作方式
- 每輪約 5 小時 50 分，結束時把 `loyalty.json`（侍寢時數）存回 repo。
- 每小時會排一輪在後面，上一輪結束後自動接手，中間大約離線 1～2 分鐘。
- 換輪時正在語音中的人，那一段時間不會被記錄。

## 本機執行
`config.example.json` 複製成 `config.json` 填入 Token，或設定 `DISCORD_TOKEN` 環境變數，然後 `python main.py`。
