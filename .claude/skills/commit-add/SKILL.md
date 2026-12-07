---
name: commit-add
description: 主管或 PM 交代新事情時，把它記進承諾清單（data/commitments.yaml）：追問缺的欄位、決定優先順序位置，需要插隊時轉到 /impact。當使用者說主管或 PM 交代了什麼、有新需求要記下來，或輸入 /commit-add 時使用。
---

# 記錄新承諾（/commit-add）

目的：**任何會花團隊產能的事，一交代就記下來**，資訊不完整也沒關係。沒記下來的承諾，就是之後「前一週才發現」的來源。

## 步驟

### 1. 收集資訊

使用者通常會給一張 BDPPM request 的編號，或只丟一句話，例如「PM 說部門丙下個月要開 workspace」。

- **給了 request 編號**：用 `/jira` 讀那張 request，帶入標題、期限、提出的 PM，`jira_request` 填編號。
- **已經開了 epic**：`jira_epic` 填 epic 編號。還沒開的話先留空，提醒使用者開了之後補上。

依下表補齊，**缺的欄位一次問完**，不要一題一題問：

| 欄位 | 問法 | 不知道時 |
|------|------|----------|
| title | 要交付什麼？ | 必填 |
| type | onboarding／feature／verification／report／ops／other | 自己判斷 |
| source、requester | 主管還是哪位 PM？ | 必填 |
| deadline、deadline_type | 什麼時候要？晚了會怎樣？ | 留空，標「待確認」並提醒使用者回去問 |
| size、confidence | 我建議 <size>，因為 <理由>；團隊做過嗎？ | 用建議值、confidence 填 low |
| doris_refs | （自己搜尋 DorisDocs，見下方） | 留空 |

**搜尋 DorisDocs**：到 `config.yaml` 的 `dorisdocs_path`，在 `docs/` 裡找相關的 prd 文件與 TBD（`grep -rn "<關鍵字>" docs`）。找到的話附上；有未決的 TBD 擋住這項，就填進 `needs_decision`。

### 2. 決定放在哪個位置

先執行 `python scripts/pm.py plan`，給使用者看目前的優先順序，再問：

- **放在最後面**（不影響任何既有項目）：直接進入步驟 3。
- **要插到某些項目前面**：這是取捨，**轉到 `/impact` 流程**，先產出簡報、等主管決定再寫入。

如果 deadline 早於「放在最後」算出的預計完成日，主動告訴使用者：「排在最後會來不及，要嘛插隊（走 /impact），要嘛回去跟提出人談期限或範圍。」

### 3. 寫入

1. ID 用 `python scripts/pm.py next-id`。
2. `requested_on` 填今天。status：已確認要做填 `planned`，還在討論填 `proposed`。
3. 寫進 `data/commitments.yaml` 的對應位置。
4. 執行 `python scripts/pm.py validate`。
5. **先給使用者看 diff，確認後才存檔或 commit。**
6. 有欄位標「待確認」的話，列出使用者要回去問提出人的問題。
