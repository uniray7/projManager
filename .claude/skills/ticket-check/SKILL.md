---
name: ticket-check
description: 每天或每週檢查 Jira ticket 的品質：BDPPM 的 request 與 BDPBase 的 epic 有沒有寫清楚、story 標記 done 之前有沒有留 PR 或文件。程式做規則檢查，AI 判讀描述是否寫清楚，產出待補清單與可以轉給寫票者的具體建議。當使用者要檢查 ticket、看哪些票沒寫清楚、哪些 story 沒留 PR，或輸入 /ticket-check 時使用。
---

# Ticket 檢查（/ticket-check）

目的：在問題還小的時候補起來。request 沒寫清楚，epic 就會拆錯方向；epic 沒寫清楚，member 就會問接下來做什麼；story 沒留 PR 或文件，之後就查不到做了什麼。

## 規則

- **規則檢查交給程式**（字數、期限、連結、PR／文件網址），AI 只判讀「描述有沒有寫清楚」。
- **只列 ticket，不列人**：不寫誰開的、誰做的，也不統計每個人有幾張沒寫好。
- **不自動在 Jira 留言或修改**。要提醒寫票的人，就先給使用者看留言草稿，使用者確認後依 `/jira` skill 一張一張留。

## 步驟

### 1. 收集

```bash
python scripts/ticket_check.py collect            # 每天：從上次檢查日起完成的 story
python scripts/ticket_check.py collect --since 7d # 每週：最近 7 天完成的 story
```

Request 與 epic 一律檢查所有還沒完成的。結果寫到 `data/checks/raw/<日期>.json`，最後一行列出**需要 AI 判讀描述**的 ticket（新的，或描述改過的）。

連不上 Jira 時，依錯誤訊息處理：還沒跑 `/jira-scan` 就先跑；PAT 模式要設定環境變數；session 模式執行 `python scripts/jira_client.py login`，請使用者自己登入。

### 2. 判讀描述

讀 `data/checks/raw/<日期>.json`，對 `needs_review: true` 的 request 與 epic，依 `checklists` 逐項判斷描述有沒有寫到，寫成 `data/checks/<日期>-review.yaml`：

```yaml
- key: BDPPM-42
  clear: false
  missing:
    - 沒寫為什麼要搬（HBase 要下線？效能問題？）
    - 沒寫是哪些報表、資料量多大
- key: BDPPM-45
  clear: true
```

判讀原則：
- `missing` 要**具體**，能直接轉給寫票的人照著補。不要只寫「不夠清楚」。
- **不要重複 `flags` 已經標出的問題**（例如 flags 有「沒填期限」，就不要再寫「沒寫期限」）。
- 寫到就算，不挑文筆；只是含糊帶過（例如「盡快」「如題」）算沒寫到。
- 描述以外的事（標題、欄位）不判讀。

### 3. 產生報告

```bash
python scripts/ticket_check.py report
```

輸出 `data/checks/<日期>.md`。判讀結果會記在 `data/checks/reviewed.json`，描述沒改的 ticket 下次就不用再判讀。

### 4. 回報使用者

用幾句話總結，再附上報告路徑：
- 最需要處理的 3 件事。優先順序：放最久的 request、已確認卻還沒開 epic 的、進行中卻沒有 story 的 epic、沒留 PR 的 story。
- 問使用者要不要產生**留言草稿**，提醒寫票的人補資料。草稿要客氣、具體，只列要補的項目。使用者確認後，才依 `/jira` skill 一張一張留言。

## 調整規則

「寫清楚」的標準、字數門檻、PR／文件網址的判斷方式，都在 `config.yaml` 的 `ticket_check`。使用者覺得太嚴或太鬆時，幫他改這裡，先給他看 diff。
