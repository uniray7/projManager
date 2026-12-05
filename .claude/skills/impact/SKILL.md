---
name: impact
description: 急件或新需求進來時，評估接下來會讓哪些既有項目延期，產出一頁給主管拍板的取捨簡報（decision brief）。當使用者說有急件、主管或 AM 要插一個需求、問「接這個會怎樣」，或輸入 /impact 時使用。
---

# 急件取捨評估（/impact）

目的：**讓取捨被看見**。團隊產能固定，新增一件事就要換掉另一件。這個 workflow 不替使用者答應或拒絕需求，而是把選項和代價攤開，讓主管自己決定。

## 規則

- **日期與延後天數一律由 `scripts/pm.py impact` 計算**，簡報裡的數字直接抄輸出，不要自己推算。
- 選項中**不能出現「加班」或「大家擠一擠」**。產能不夠就是不夠，代價要寫出來。
- 至少要有一個選項**不讓任何 hard deadline 延誤**（通常是延後或縮小新需求）。
- 不產生個人層級的績效評論；提到人只為了說明分派。

## 步驟

### 1. 釐清需求（一次問完，缺什麼問什麼）

- 要交付什麼？怎樣算完成？
- 誰提的（主管／哪位 AM）？
- 什麼時候要？**為什麼是這個日期**？晚了會怎樣（hard／soft）？
- 有沒有可以先交的縮小版？
- 跟 DorisDocs 哪份文件或 TBD 有關？（自己到 `config.yaml` 的 `dorisdocs_path` 搜尋，找到就附上）

### 2. 估計規模

- 依 `config.yaml` 的 `size_effort_weeks` 建議 size，並說明理由。
- 團隊沒做過的東西，confidence 用 `low`。
- 如果連 size 都估不出來，加一個選項：**先做 3 天 spike（size S、confidence high）再決定**。

### 3. 跑模擬（至少三個選項）

在 repo 根目錄執行，每個選項跑一次：

```bash
# A：插到最前面，完整範圍
python scripts/pm.py impact --title "<需求>" --size M --confidence low --deadline 2027-01-31 --at 1
# B：插到最前面，縮小範圍
python scripts/pm.py impact --title "<需求（縮小版）>" --size S --confidence medium --deadline 2027-01-31 --at 1
# C：排在 hard deadline 項目之後（或用 --start-after 指定開工日）
python scripts/pm.py impact --title "<需求>" --size M --confidence low --deadline 2027-01-31 --after C-004
```

也跑一次 `python scripts/pm.py radar`，確認目前是否已經有延誤或風險；已經有的話，要在簡報裡說「現況已經吃緊」。

### 4. 寫簡報

依 `brief-template.md` 寫到 `briefs/<YYYY-MM-DD>-<主題>.md`：
- 選項表的數字直接抄 `pm.py` 的輸出。
- 每個選項列出**會被延後的項目，以及那些項目的提出人**（主管或哪位 AM），讓主管知道要跟誰溝通。
- 給一個建議與理由，但寫明「由主管決定」。

### 5. 給使用者回覆話術

附一段可以直接貼給主管或 AM 的短訊息，例如：

> 收到。我評估過了：如果現在接，C-004 Streaming ingestion 會延 12 天，變成有風險（hard deadline 4/30）。有三個選項，簡報在這裡，想請您選一個：…

### 6. 主管決定後

1. 把新項目寫進 `data/commitments.yaml` 的對應位置（ID 用 `python scripts/pm.py next-id`），補齊欄位。
2. 在 `data/decisions.md` 記一筆：選了哪個選項、哪些項目因此延後、決策者、日期、簡報連結。
3. 執行 `python scripts/pm.py validate`。
4. **先給使用者看 diff，確認後才存檔或 commit。**
5. 提醒使用者通知被延後項目的提出人。
