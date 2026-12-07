# projManager：給 AI 的工作說明

## 使用者與目標

使用者原本是 IC，現在同時擔任產品的 **PM 與 tech lead**，帶 6 位成員，用 Kanban 運作。產品是公司內部的 OLAP 平台（Apache Doris），產品文件在另一個 repo：DorisDocs（路徑見 `config.yaml` 的 `dorisdocs_path`）。

**第一次在公司環境使用**：照 [ONBOARDING.md](ONBOARDING.md) 一步步導入，進度記在該文件最後的「進度」表。使用者說要導入、或進度表還沒填完時，從第一個沒完成的步驟接著做。

這個 repo 要解決的問題：
1. 交付前一週才發現來不及 → **radar** 提早預警
2. 急件進來時沒說出哪些項目會延期，主管以為還塞得下 → **impact** 讓取捨被看見
3. 沒有基準時程，什麼都是急件 → **roadmap** 跟主管對齊
4. 承諾散落各處 → **commit-add** 一交代就記下來
5. 讓團隊與管理層看到做了什麼 → **report** 週報／雙週報 HTML（之後延伸到月報、季報、年報）
6. request／epic 沒寫清楚、story 沒留 PR → **ticket-check** 每天或每週檢查

## 原則

0. **Jira 一律先讀後寫**：讀取可以直接做；任何寫入（建立、修改、轉換狀態、留言）都要使用者逐筆確認。登入由使用者自己完成，AI 不碰帳密。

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
| `/commit-add` | 主管或 PM 交代新事情時記錄下來 | `.claude/skills/commit-add/SKILL.md` |
| `/impact` | 急件取捨簡報 | `.claude/skills/impact/SKILL.md` |
| `/radar` | 每週一風險掃描 | `.claude/skills/radar/SKILL.md` |
| `/roadmap` | 季度時程草稿，給主管對齊 | `.claude/skills/roadmap/SKILL.md` |
| `/report` | 週報／雙週報 HTML | `.claude/skills/report/SKILL.md` |
| `/jira-scan` | 唯讀掃描公司 Jira 現況，產生 `jira/profile.yaml` 與 `/jira` skill | `.claude/skills/jira-scan/SKILL.md` |
| `/jira` | 操作公司 Jira（由 `/jira-scan` 產生，掃描前不存在） | `.claude/skills/jira/SKILL.md` |
| `/ticket-check` | 每天或每週檢查：request、epic 有沒有寫清楚；story done 前有沒有留 PR 或文件 | `.claude/skills/ticket-check/SKILL.md` |

工具不支援 skill 自動載入時，使用者輸入上述指令，就直接讀對應的 `SKILL.md` 照著做。

## 指令（在 repo 根目錄執行）

```bash
python scripts/pm.py validate              # 檢查資料格式
python scripts/pm.py plan [--by-quarter]   # 依優先順序與產能預估完成日
python scripts/pm.py radar                 # 風險掃描
python scripts/pm.py impact --title T --size M --confidence low [--deadline D] [--at N | --before ID | --after ID]
python scripts/pm.py next-id               # 下一個 commitment ID
# 共用參數：--data-dir examples/demo（用假資料測試）、--today YYYY-MM-DD、--json
python scripts/report.py metrics [--week 2026-W49] [--span 2]   # 週報指標 JSON
python scripts/report.py render  [--week 2026-W49] [--span 2]   # 產生 HTML
python scripts/ticket_check.py collect [--since 1d|7d]          # ticket 檢查：抓 Jira、規則檢查
python scripts/ticket_check.py report                           # 合併 AI 判讀，產生 data/checks/<日期>.md
python scripts/jira_client.py check|login                       # 測試 Jira 連線；session 模式登入
python scripts/fetch_jira.py [--days N]                          # 抓 Jira 快照給週報（只讀）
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
| `source`、`requester` | | manager（主管）／pm（PM，也就是 account manager）／self（團隊自己規劃）；提出人 |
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
| `jira_request` | | PM 在 BDPPM 開的 request 編號，例如 `BDPPM-45` |
| `jira_epic` | | 團隊在 BDPBase 開的 epic 編號，例如 `BDPBase-123`；報表用它把 story 對應回承諾 |
| `notes` | | 備註 |

### `data/team.yaml`

`members`：`name`、`capacity`（投入比例）、`skills`（1–3）、`growth`（想發展的領域）、`notes`。

### `data/decisions.md`

取捨與時程的決議紀錄，格式見檔案開頭。

### 團隊的 Jira 流程

| Board | Project | 內容 |
|-------|---------|------|
| PM board | `BDPPM` | PM 開的 request |
| devops board | `BDPBase` | 跟 PM 確認 request 細節後，為它開一個 epic |
| daily sync board | `BDPBase` | 以 epic 為 swimlane，每天看 epic 底下 story 的進度 |

對應到 projManager：
- **一個承諾＝一張 request＋一個 epic**，記在 `jira_request`、`jira_epic`。Jira 上用 issue link 連結：request **is fulfilled by** epic。承諾可以先只有 request（還在跟 PM 確認），開了 epic 再補上。
- **承諾的進度＝epic 底下 story 的完成數**。
- **沒掛 epic 的 story＝計畫外工作**（維運、支援、插件）。也可以掛 `unplanned` label。
- **開著、卻沒有承諾也沒有 epic 的 request＝還沒接手**，週報會列出來，並標示放了幾天。
- 沒有 epic 時，ticket 上的 `C-NNN` label 也能對應到承諾（備案）。
- project key 設定在 `config.yaml` 的 `jira`。

### Jira 快照格式（`data/snapshots/<YYYY-Www>.json`）

`scripts/fetch_jira.py` 輸出這個格式；`report.py` 只認這個格式，不直接碰 Jira。

```json
{
  "schema_version": 1,
  "source": "jira",
  "fetched_at": "2026-12-07T08:00",
  "issues": [
    {
      "key": "BDPBase-123",
      "project": "BDPBase",
      "summary": "標題",
      "type": "Story",
      "status": "In Progress",
      "status_category": "in_progress",
      "epic": "BDPBase-100",
      "links": ["BDPPM-45"],
      "labels": [],
      "created": "2026-11-20T09:00",
      "started": "2026-11-21T10:00",
      "resolved": null
    }
  ]
}
```

- 快照要包含：BDPBase 的 epic 與 story、BDPPM 的 request。
- `type`：epic 一定要是 `Epic`，報表靠它區分 epic 與 story。
- `epic`：story 所屬的 epic 編號（Epic Link 或 parent）；epic 本身與沒掛 epic 的填 `null`。
- `links`：只放 request 與 epic 之間的「is fulfilled by／fulfills」連結對方的編號（request 填 epic、epic 填 request）。其他種類的連結不要放，否則「還沒接手的 request」會誤判。
- `status_category`：`todo`／`in_progress`／`done`（對應 Jira 的 statusCategory）。
- `started`：第一次進入 in_progress 類狀態的時間，從 changelog 取得；拿不到就填 `null`（該 ticket 不計 cycle time）。
- `resolved`：完成時間；未完成為 `null`。
- 時間用 ISO 8601；`+0800`、`Z`、毫秒都可以，計算時會去掉時區。
- **不放 assignee**：報表只呈現團隊層級的數據。
- 快照要包含近幾個月**已完成**的 ticket，趨勢圖才算得出來（`history_weeks` 預設 12 週）。

### 報表敘述（`data/narratives/<report_id>.yaml`）

AI 依 `report.py metrics` 撰寫、使用者確認；欄位：`summary`、`highlights`、`asks`、`risks`、`next_focus`。格式見 `/report` skill。月報、季報會彙整這些檔案。

## 排程模型（`pm.py` 怎麼算）

- 團隊每週產能 = Σ 成員 capacity × `focus_factor`。
- 每週依清單順序分配產能；每個項目每週最多拿 `people × focus_factor`。
- `depends_on` 的項目完成後下一週才能開工；blocked 的項目與依賴它的項目不排。
- 預期值用 `size_effort_weeks`；悲觀值再乘 `confidence_multiplier`。
- 狀態：預期完成超過 deadline → 會延誤；只有悲觀完成超過 → 有風險。
- 最晚開工日 = deadline − 悲觀工期。

## Phase 規劃

- **Phase 1（現在）**：承諾清單、排程模擬、radar、impact、roadmap；**Jira 現況掃描**（`/jira-scan`，唯讀，用瀏覽器 MCP），產生 `jira/profile.yaml` 與專屬的 `/jira` skill；**ticket 檢查**（`/ticket-check`，用 `scripts/jira_client.py` 連 Jira，支援 PAT 與 session）。
- **Phase 2**：週報／雙週報 HTML（完成：`scripts/report.py`、`templates/`，圖表為原生 SVG，不依賴外部套件、離線可看）；Jira 快照（完成：`scripts/fetch_jira.py`，支援 `pat`、`session`）；月報／季報／年報。
- **Phase 3**：從 ticket 草稿建立 Jira ticket（使用者確認後才建）。
