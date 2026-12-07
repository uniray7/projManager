---
name: jira-scan
description: 用瀏覽器 MCP（Playwright 或 Chrome DevTools）唯讀掃描公司 Jira 的現況：版本、存取方式、專案、狀態流程、欄位、實際使用習慣、看板設定、建立 ticket 的必填欄位；產出 jira/profile.yaml、現況報告，並依掃描結果產生操作 Jira 的 /jira skill。第一次在公司環境使用、Jira 設定改變，或輸入 /jira-scan 時使用。
---

# Jira 現況掃描（/jira-scan）

目的：搞清楚公司 Jira **能怎麼存取、團隊實際怎麼用**，再產生一份專屬的 `/jira` skill，讓之後抓快照、查需求、開 ticket 都照同一套做法。

## 鐵則

1. **唯讀**：只發 GET 請求、只看頁面。不點任何會改資料的按鈕（Create、Edit、狀態轉換、Comment、Log work、Delete…），不送出任何表單。
2. **不碰帳密**：登入由使用者自己在瀏覽器視窗完成。不要求、不輸入、不記錄密碼、token、cookie。
3. **不記錄個人資料**：產出的檔案只放設定與統計，不放人名、email、ticket 內容。
4. 掃描結果含公司內部網址與設定，**只留在公司環境**，不要推到外部。

## 前置：瀏覽器 MCP

確認可用的瀏覽器工具（兩種都可以，步驟相同）：

| 動作 | Playwright MCP | Chrome DevTools MCP |
|------|----------------|---------------------|
| 開網頁 | `browser_navigate` | `navigate_page` |
| 看頁面 | `browser_snapshot` | `take_snapshot` |
| 執行 JS | `browser_evaluate` | `evaluate_script` |

兩種都沒有的話，停下來，請使用者照 `setup.md` 設定後重啟 OpenCode。

## 步驟

### 1. 先問使用者（一次問完）

已知的團隊流程（`config.yaml` 的 `jira`）：

| Board | Project | 內容 |
|-------|---------|------|
| PM board | `BDPPM` | PM 開的 request |
| devops board | `BDPBase` | 跟 PM 確認 request 細節後，為它開一個 epic |
| daily sync board | `BDPBase` | 以 epic 為 swimlane，每天看 epic 底下 story 的進度 |

request 與 epic 用 issue link 連結：request **is fulfilled by** epic（從 epic 看是反方向的名稱，通常是 fulfills）。

要問的：
- Jira 的網址？
- 三個 board 的名稱？（用來在掃描結果裡認出它們）
- BDPPM 的哪個狀態代表「已跟 PM 確認細節」？
- 公司規定允許使用 Personal Access Token 嗎？（不確定就標「待確認」）

### 2. 開啟 Jira、確認登入

用瀏覽器工具開啟 Jira 網址。看到登入頁就請使用者**自己在瀏覽器視窗登入**，登入好再繼續。

### 3. 執行掃描腳本

1. 讀 `scan.js`，把 `__PROJECT_KEY__` 換成 `BDPBase`。
2. 在 Jira 頁面上用「執行 JS」工具執行整個函式。
3. 換成 `BDPPM` 再跑一次。
4. 原始結果分別存到 `jira/scan-<YYYY-MM-DD>-<KEY>.json`。

結果有錯誤碼時：

| 結果 | 意思 | 處理 |
|------|------|------|
| `project_error: 404` | project key 不對，或沒有權限 | 跟使用者確認 key |
| `usage.error: 400` | JQL 不被接受 | 回報錯誤，請使用者確認 project |
| `boards.error: 404` | 沒有 Jira Software agile API | 正常，略過看板 |
| 全部是 `status: 0` | 不在 Jira 頁面上，或網路不通 | 確認目前頁面是 Jira |

### 4. 看一眼三個 board（唯讀）

掃描結果的 `boards` 有每個 board 的欄位與 `filter_jql`。用「看頁面」工具打開三個 board 對照：欄位、WIP limit、swimlane（daily sync board 應該以 epic 分）、有沒有大量長期沒動的 ticket。只看，不拖拉、不點開編輯。

### 5. 補問掃描看不出來的事

先檢查 request → epic → story 這條線是否接得起來：
- BDPPM 的 `usage.links_by_issue_type` 裡，request 有多少帶 `is fulfilled by → BDPBase`？BDPBase 那邊 Epic 的反方向連結名稱是什麼（記到 profile）？連結名稱跟預期不同的話，跟使用者確認。
- BDPBase 的 `pct_with_epic`（或 `pct_with_parent`）：story 掛 epic 的比例。太低的話，報表的承諾進度會不準。
- BDPPM 的 `by_status`：有多少 request 還在開著。

再看 BDPBase 的 `done_evidence`（完成的 story 把 PR 和文件留在哪裡）：
- `dev_status.available`：Jira 的 development 面板有沒有串 git。
- `url_hosts`、`remote_link.hosts`：git 與文件系統的主機名稱。對照 `config.yaml` 的 `ticket_check.story_done` 的 `pr_url_patterns`、`doc_url_patterns`，不符合的話建議修改。

再依結果挑相關的問，例如：
- `pct_started_derivable` 很低：成員通常會把 ticket 拖到「進行中」嗎，還是直接從待辦拖到完成？
- `done_with_resolutiondate` 有很多完成卻沒有 resolution date：workflow 沒設 resolution，完成時間要改從 changelog 取得。
- 沒掛 epic 的 story 多半是什麼（維運、支援、插件）？
- request 有固定格式嗎（期限、提出的 PM、優先順序寫在哪個欄位）？

### 6. 決定存取方式

依結果建議一種，讓使用者確認：

| 模式 | 條件 | 抓快照的做法 | 優缺點 |
|------|------|--------------|--------|
| `pat` | `pat_endpoint_status` 200，且公司允許 | `scripts/fetch_jira.py` 用 token 直接呼叫 REST API | 最穩定、不需要瀏覽器；token 放環境變數，不進 git |
| `session` | `rest_with_session` 為 true | Python Playwright 開專用瀏覽器設定檔，用登入後的 session 呼叫 REST API | 不需要 token；session 過期要重新登入 |
| `csv` | 只有 `csv_export_status` 200 | 從 issue search 匯出 CSV | 拿不到 changelog，算不出 cycle time |
| `ui` | 以上都不行 | 讀網頁畫面 | 最脆弱，Jira 改版就壞；最後手段 |

### 7. 寫設定與報告

1. 依 `profile-template.yaml` 寫 `jira/profile.yaml`。`scripts/` 的程式會讀 `base_url`、`access`、`story_epic_link.field`、`epic_type_names`、`started_source`、`resolved_source`、`search.page_size`，這幾個一定要依掃描結果填對。若 BDPPM 的「已確認」狀態名稱，或 PR／文件的網址規則跟 `config.yaml` 的 `ticket_check` 不同，一併提出修改（先給 diff）。
2. 寫 `jira/scan-report.md`，給使用者自己看，內容包括：
   - **現況**：版本、存取方式、狀態流程、看板欄位、近 6 個月每月新增量、label／epic／due date 的使用率、cycle time 中位數。
   - **對報表的影響**：哪些指標算得出來，哪些算不出來、為什麼。
   - **request → epic → story 的現況**：多少 epic 連到 request、多少 story 掛 epic、多少 request 開著卻沒有 epic。
   - **建議調整**：例如 epic 一律用 issue link 連回 request、story 一律掛 epic、workflow 補 resolution、看板加 WIP limit。每項寫清楚改了有什麼好處、要誰同意。
   - **request 的格式**：期限、提出人等寫在哪裡，給 `/commit-add` 從 request 建立承諾時用。

### 8. 產生 `/jira` skill

依 `jira-skill-template.md` 寫 `.claude/skills/jira/SKILL.md`，把所有 `<…>` 換成這次掃到的實際值（網址、project key、狀態對照、欄位 ID、存取方式、必填欄位）。用不到的段落（例如存取方式不是 `pat` 時的 token 說明）就刪掉。

### 9. 收尾

1. **先給使用者看 diff，確認後才存檔或 commit**。
2. 提醒使用者：
   - Jira 設定改變（新的狀態、欄位、project）後要重跑 `/jira-scan`。
   - 下一步：`python scripts/jira_client.py check` 確認連線，再跑 `python scripts/fetch_jira.py` 抓快照、`/report` 出週報。`fetch_jira.py` 與 `/ticket-check` 只支援 `pat`、`session`；選了 `csv`／`ui` 的話，要另外討論怎麼產生快照。
