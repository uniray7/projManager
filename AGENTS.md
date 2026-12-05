# projManager：給 AI 的工作說明

## 使用者與目標

使用者原本是 IC，現在同時擔任產品的 **PM 與 tech lead**，帶 6 位成員，用 Kanban 運作。產品是公司內部的 OLAP 平台（Apache Doris），產品文件在另一個 repo：DorisDocs（路徑見 `config.yaml` 的 `dorisdocs_path`）。

這個 repo 要解決的問題：
1. 交付前一週才發現來不及 → **radar** 提早預警
2. 急件進來時沒說出哪些項目會延期，主管以為還塞得下 → **impact** 讓取捨被看見
3. 沒有基準時程，什麼都是急件 → **roadmap** 跟主管對齊
4. 承諾散落各處 → **commit-add** 一交代就記下來

## 原則

1. **數字由程式算**：日期、延後天數、產能一律用 `scripts/pm.py` 計算，AI 負責解讀、建議與撰寫，不自己推算日期。
2. **不產生個人層級的績效數據**：使用者明確決定不要。`team.yaml` 的資料只用來算產能與建議分派。
3. **不替使用者答應或拒絕需求**：產出選項與代價，由主管決定。選項不能是「加班」。
4. **改 `data/` 之前先給 diff**，使用者確認後才存檔或 commit。
5. **單一來源**：產品內容（功能、TBD、決議）在 DorisDocs，這裡只用 ID 或路徑引用（例如 `TBD-28`、`prd/streaming-ingestion.md`），不複製內容。
6. **使用者想自己下場做事時**，先問一句：「這件事一定要你做嗎？能不能派給誰、由你 review？」（使用者正在練習從 IC 轉成管理角色）

## 寫作規範（與 DorisDocs 一致）

- 繁體中文；專有名詞直接用英文（workspace、tier、spike、owner…）。
- 能用表格就不寫段落。
- 範例不用縮寫命名。

## Skills

| 指令 | 用途 | 檔案 |
|------|------|------|
| `/commit-add` | 主管或 AM 交代新事情時記錄下來 | `.claude/skills/commit-add/SKILL.md` |
| `/impact` | 急件取捨簡報 | `.claude/skills/impact/SKILL.md` |
| `/radar` | 每週一風險掃描 | `.claude/skills/radar/SKILL.md` |
| `/roadmap` | 季度時程草稿，給主管對齊 | `.claude/skills/roadmap/SKILL.md` |

工具不支援 skill 自動載入時，使用者輸入上述指令，就直接讀對應的 `SKILL.md` 照著做。

## 指令（在 repo 根目錄執行）

```bash
python scripts/pm.py validate              # 檢查資料格式
python scripts/pm.py plan [--by-quarter]   # 依優先順序與產能預估完成日
python scripts/pm.py radar                 # 風險掃描
python scripts/pm.py impact --title T --size M --confidence low [--deadline D] [--at N | --before ID | --after ID]
python scripts/pm.py next-id               # 下一個 commitment ID
# 共用參數：--data-dir examples/demo（用假資料測試）、--today YYYY-MM-DD、--json
python -m unittest discover -s tests       # 測試
```

## 資料格式

### `data/commitments.yaml`

**清單順序就是優先順序**（越上面越優先）。

| 欄位 | 必填 | 說明 |
|------|------|------|
| `id` | ✓ | `C-NNN`，用 `pm.py next-id` 取得 |
| `title` | ✓ | 要交付什麼 |
| `type` | | onboarding／feature／verification／report／ops／other |
| `source`、`requester` | | manager／account_manager／self；提出人 |
| `requested_on` | | 交代的日期 |
| `deadline`、`deadline_type` | | 日期；hard（晚了有實質後果）／soft／none |
| `size` | ✓ | S／M／L／XL，對應人週見 `config.yaml` |
| `confidence` | ✓ | high／medium／low；團隊第一次做的用 low |
| `people` | | 同時投入幾人，預設依 size |
| `owners` | | 成員名稱，要跟 `team.yaml` 一致 |
| `status` | ✓ | proposed／planned／in_progress／blocked／done／dropped |
| `remaining_weeks` | | 進行中項目的剩餘人週，覆蓋 size 的預設值 |
| `start_after` | | 最早開工日（例如等機器） |
| `depends_on` | | 要先完成的 commitment ID |
| `needs_decision` | | 開工前需要的決策（DorisDocs TBD 或 RFC） |
| `blocked_by` | | status 為 blocked 時，被什麼擋住 |
| `doris_refs` | | DorisDocs 的 TBD 或文件路徑（相對 `docs/internal/` 或 `docs/`） |
| `jira` | | Jira ticket 編號（Phase 2） |
| `notes` | | 備註 |

### `data/team.yaml`

`members`：`name`、`capacity`（投入比例）、`skills`（1–3）、`growth`（想發展的領域）、`notes`。

### `data/decisions.md`

取捨與時程的決議紀錄，格式見檔案開頭。

## 排程模型（`pm.py` 怎麼算）

- 團隊每週產能 = Σ 成員 capacity × `focus_factor`。
- 每週依清單順序分配產能；每個項目每週最多拿 `people × focus_factor`。
- `depends_on` 的項目完成後下一週才能開工；blocked 的項目與依賴它的項目不排。
- 預期值用 `size_effort_weeks`；悲觀值再乘 `confidence_multiplier`。
- 狀態：預期完成超過 deadline → 會延誤；只有悲觀完成超過 → 有風險。
- 最晚開工日 = deadline − 悲觀工期。

## Phase 規劃

- **Phase 1（現在）**：承諾清單、排程模擬、radar、impact、roadmap。
- **Phase 2**：週報／月報／季報／年報 HTML（團隊層級；圖表 library 放在 repo 內，離線可看）、Jira 快照（`scripts/fetch_jira`，輸出固定 schema 的 JSON）。
- **Phase 3**：從 ticket 草稿建立 Jira ticket（使用者確認後才建）。
