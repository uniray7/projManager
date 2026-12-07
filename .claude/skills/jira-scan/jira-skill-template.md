---
name: jira
description: 操作公司 Jira（<base_url>）：查 PM 在 BDPPM 開的 request、BDPBase 的 epic 與 story、抓快照給報表用、從 request 建立承諾、從草稿建立 ticket。當使用者要查 Jira、找 PM 或主管的需求、抓 Jira 資料、開 ticket，或輸入 /jira 時使用。
---

<!-- 由 /jira-scan 依 jira/profile.yaml 產生（<scanned_at>）。Jira 設定改變後重跑 /jira-scan，不要手動改這份。 -->

# 操作公司 Jira（/jira）

設定來源：`jira/profile.yaml`。現況與限制見 `jira/scan-report.md`。

## 團隊流程

```
PM 在 BDPPM 開 request（PM board）
  → 跟 PM 確認細節（<confirmed_statuses>）
  → 在 BDPBase 開 epic，用 issue link 連結：request is fulfilled by epic（devops board）
  → member 在 epic 底下拆 story（daily sync board，以 epic 為 swimlane）
```

對應到 projManager：一個承諾（`data/commitments.yaml`）＝一張 request＋一個 epic，記在 `jira_request`、`jira_epic`。

## 鐵則

1. **讀取可以直接做；任何寫入（建立、修改、轉換狀態、留言）都要先給使用者看內容，確認後才執行**，一次一張，不批次。
2. 不刪除任何東西。
3. 不要求、不輸入、不記錄密碼、token、cookie。
4. 報表與快照只留團隊層級的資料，不收 assignee。

## 存取方式：<mode>

<!-- 依 access.mode 只保留一段 -->

**pat**：REST API 加上 Personal Access Token。token 由使用者放在環境變數 `<pat_env_var>`，請求帶 `Authorization: Bearer $<pat_env_var>`。沒設定就請使用者自己設定，不要叫使用者把 token 貼進對話。

**session**：用瀏覽器 MCP 開啟 Jira（使用者自己登入），在頁面上用「執行 JS」工具呼叫 `fetch('<base_url>/rest/api/2/...', {credentials: 'same-origin'})`。

**csv**：在 issue search 用 JQL 搜尋，由使用者匯出 CSV（Export → CSV）。

**ui**：用瀏覽器工具讀頁面，只做唯讀查詢。

## 對照表

| Jira 狀態 | 分類 |
|-----------|------|
| <狀態> | <todo／in_progress／done> |

| 用途 | 欄位 |
|------|------|
| Epic | `<epic_link>` |
| 期限 | `<due_date>` |

- 開始時間（started）：<started_source 的說明>
- 完成時間（resolved）：<resolved_source 的說明>
- 每頁最多 <page_size> 筆，超過要用 `startAt` 分頁。

## 常用查詢

| 要做什麼 | JQL |
|----------|-----|
| PM 還開著的 request | `<request.open_jql>` |
| 某張 request 的 epic | `issue in linkedIssues("BDPPM-45", "is fulfilled by")` |
| 還沒有 epic 的 request | 原生 JQL 做不到：查開著的 request 時帶 `fields=issuelinks`，排除已有 `is fulfilled by` 連到 BDPBase 的 |
| 進行中的 epic | `project = BDPBase AND issuetype = Epic AND statusCategory != Done` |
| 某個 epic 底下的 story | `"Epic Link" = BDPBase-123`（<依 story_epic_link.field 寫法>） |
| 沒掛 epic 的進行中工作 | `project = BDPBase AND issuetype != Epic AND "Epic Link" is EMPTY AND statusCategory = "In Progress"` |
| 本週完成 | `project = BDPBase AND issuetype != Epic AND statusCategory = Done AND resolved >= startOfWeek()` |

## 抓快照（給 /report）

執行 `python scripts/fetch_jira.py`，輸出 `data/snapshots/<YYYY-Www>.json`，格式見 AGENTS.md「Jira 快照格式」。快照要包含：BDPBase 的 epic 與 story（近 6 個月有更新的＋所有未完成的）、BDPPM 的 request（所有未完成的＋近 6 個月完成的），以及每張的 `epic` 與 `links`（只放 is fulfilled by／fulfills 的連結）。<尚未實作時：依 profile 的 access.mode 撰寫這支程式。>

## 從 request 建立承諾（給 /commit-add）

1. 列出還開著、但 `data/commitments.yaml` 沒有對應 `jira_request` 的 request。
2. 逐一交給 `/commit-add`，`jira_request` 填 request 編號；request 的期限、提出的 PM 帶入 deadline、requester。
3. 開了 epic 之後，把 epic 編號補進同一個承諾的 `jira_epic`。

## 建立 ticket（Phase 3）

必填欄位：

| Issue type | 必填 |
|------------|------|
| <type> | <fields> |

流程：
1. 先寫草稿：summary、描述、issue type；story 要掛到對應的 epic，epic 要連回 request。
2. **給使用者確認**。
3. 確認後才建立，回報 ticket 編號與連結。
