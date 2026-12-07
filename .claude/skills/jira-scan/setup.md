# 在 OpenCode 設定瀏覽器 MCP

`/jira-scan` 需要一個瀏覽器 MCP。兩種都可以，**建議用 Playwright MCP**。

| | Playwright MCP | Chrome DevTools MCP |
|---|---|---|
| 套件 | `@playwright/mcp`（Microsoft） | `chrome-devtools-mcp`（Google） |
| 瀏覽器 | 自己開一個視窗；用 `--browser chrome` 就使用已安裝的 Chrome，不必另外下載 | 連到你用 `--remote-debugging-port` 開的 Chrome |
| 登入 | 在它開的視窗登入一次，存在專用設定檔 | 在你開的 Chrome 登入 |
| 適合 | 一般情況 | 想看 Network 面板、或 SSO 只能在特定瀏覽器登入時 |

兩者都要 Node.js 與 npm。公司不能連外，所以要從**內部 npm mirror** 安裝；沒有 mirror 的話，依公司規定申請。

## 1. 安裝（版本要固定，不要用 latest）

```bash
npm view @playwright/mcp versions --json        # 看 mirror 上有哪些版本
npm install -g @playwright/mcp@<版本>
npm audit                                        # 或用公司的 CVE 掃描工具
```

## 2. 設定 OpenCode

在 repo 根目錄建立 `opencode.json`，可從 `opencode.example.json` 複製後修改：

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "playwright": {
      "type": "local",
      "command": ["npx", "@playwright/mcp@<版本>", "--browser", "chrome", "--user-data-dir", ".browser-profile"],
      "enabled": true
    }
  }
}
```

- `--user-data-dir .browser-profile`：使用專用的瀏覽器設定檔，登入狀態存在這裡，**不要用你平常的 Chrome 設定檔**。這個資料夾裡有 session cookie，已列在 `.gitignore`，不會進 git。
- 改完重啟 OpenCode，確認有 `browser_navigate` 等工具。

### 改用 Chrome DevTools MCP

1. 用專用設定檔開一個 Chrome：
   ```bash
   # macOS
   "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
     --remote-debugging-port=9222 --user-data-dir="$PWD/.browser-profile"
   ```
   **不要對平常用的 Chrome 開 debugging port**：開了之後，任何本機程式都能操作你所有已登入的網站。
2. `opencode.json`：
   ```json
   "chrome-devtools": {
     "type": "local",
     "command": ["npx", "chrome-devtools-mcp@<版本>", "--browserUrl", "http://127.0.0.1:9222"],
     "enabled": true
   }
   ```

## 3. 確認

在 OpenCode 輸入 `/jira-scan`。它會開啟 Jira，請你在瀏覽器視窗自己登入，之後的掃描都是唯讀。
