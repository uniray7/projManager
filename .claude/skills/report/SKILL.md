---
name: report
description: 產生週報或雙週報：從 Jira 快照計算團隊層級的指標，撰寫摘要、重點、風險與需要主管協助的事，輸出單一檔案的互動式 HTML。當使用者要出週報、雙週報、整理本週進度給團隊或主管看，或輸入 /report 時使用。
---

# 週報（/report）

目的：讓團隊和主管看到**承諾的進度、卡住的地方、需要誰幫忙**，而不只是完成了幾張 ticket。

## 規則

- **數字一律來自 `scripts/report.py metrics` 的輸出**，敘述裡引用的數字要跟它一致，不自己計算。
- **只寫團隊層級**：不點名個人、不評論個人表現。（使用者明確決定不要個人層級的報表）
- 重點寫**成果與承諾的關係**（「部門甲開通完成 15/16，預計 12/19 交付」），不寫流水帳（「完成了 OLAP-151」）。
- 敘述存檔前**先給使用者確認**。

## 步驟

### 1. 決定期間與快照

- 預設是上一個完整的週；雙週報用 `--span 2`。問使用者要週報還是雙週報（第一次問就好，之後沿用）。
- 確認 `data/snapshots/` 有該期間結束後抓的快照。沒有的話執行 `python scripts/fetch_jira.py`（只讀），會輸出 `data/snapshots/<抓取當週>.json`，例如 `2026-W50.json`。連不上 Jira 時依錯誤訊息處理（見 `/ticket-check` 步驟 1）。

### 2. 讀指標

```bash
python scripts/report.py metrics --week 2026-W49 [--span 2]
```

重點看：`tiles`（與上期比較）、`commitments`（各承諾狀態與 ticket 進度）、`stuck`（卡住的 ticket）、`history`（新進是否持續多於完成）、`decisions_pending`、`untriaged_requests`（PM 開了卻還沒人接手的 request）、`unmapped_epics`（Jira 上有在動、但承諾清單沒有的 epic，要提醒使用者補進去）。

### 3. 問使用者 AI 不知道的事（一次問完）

- 每張**卡住的 ticket** 為什麼卡住？需要誰幫忙？
- 這期有沒有指標看不出來的成果或狀況（例如客戶回饋、跨團隊協調）？
- 有沒有要請主管協助的事？

### 4. 寫敘述

寫到 `data/narratives/<report_id>.yaml`（`report_id` 見 metrics 輸出），格式：

```yaml
summary: >          # 2–3 句：本期最重要的進展與最需要注意的事
  ...
highlights:         # 最多 5 項，每項連到承諾（C-NNN）與交付日期
  - ...
asks:               # 需要主管協助：要做什麼、為什麼、最晚何時；沒有就留空清單
  - ...
risks:              # 有風險／會延誤的承諾、卡住的 ticket、新進持續多於完成、插件變多
  - ...
next_focus:         # 下週（下期）最多 5 項
  - ...
```

- `decisions_pending` 裡最晚決定日在兩週內的，放進 `asks`。
- `untriaged_requests` 裡放超過 14 天的，放進 `asks`（跟 PM 確認優先順序）或 `risks`。
- 有 `unmapped_epics` 的話，放進 `risks`：排程沒算到這些工作，其他項目的預估會偏樂觀。
- `commitments` 中狀態為有風險、會延誤的，一定要出現在 `risks`。

### 5. 產生報表

```bash
python scripts/report.py render --week 2026-W49 [--span 2]
```

輸出 `data/reports/weekly-<report_id>.html`，是單一檔案、離線可看，可以直接寄出或放到共用資料夾。告訴使用者檔案路徑。

### 6. 收尾

使用者確認報表內容後，把快照、敘述與 HTML 一起 commit（月報、季報會用到這些歷史資料）。
