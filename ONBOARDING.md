# 公司環境導入步驟（給 AI 執行）

這份文件給公司內的 AI（在 OpenCode 裡跑）照著做，把這個 repo 在公司環境裡跑起來。開始前先讀 `AGENTS.md`。

## 執行規則

| 規則 | 說明 |
|------|------|
| 照順序做 | 每一步都有「完成條件」，達成才往下。卡住就停下來回報，不要跳過 |
| 標 **【問使用者】** 的地方要停下來 | 等使用者回答或動作完成才繼續 |
| 帳密由使用者處理 | 登入、token、cookie 由使用者自己處理。AI 不要求、不輸入、不讀、不存 |
| Jira 只讀 | 導入期間不對 Jira 做任何寫入（建立、修改、轉換狀態、留言） |
| 改 `data/`、`config.yaml` 前先給 diff | 使用者確認後才存檔 |
| 使用者說可以才 commit | 每次 commit 前先跑 `git status`，確認沒有下方「不能進 git 的檔案」 |
| 記進度 | 每完成一步，更新文末的「進度」表，下次開新對話可以接著做 |

**不能進 git 的檔案**（已列在 `.gitignore`，commit 前再確認一次）：

| 檔案 | 原因 |
|------|------|
| `.browser-profile/`、`.browser-profile-cli/` | 含 Jira 登入 cookie |
| `opencode.json` | 本機設定 |
| `.env` | 可能有 token |
| `data/checks/raw/` | 含 ticket 描述全文 |

**這個 repo 在公司外沒驗證過的部分**，遇到問題時先懷疑這裡：

| 項目 | 狀態 |
|------|------|
| Python 3.10／3.11 | 語法檢查過，沒實際跑過（開發時用 3.12） |
| 真實 Jira 的 API 回應 | 只用模擬資料測過 |
| `session` 存取模式（Python Playwright） | 完全沒測過 |
| OpenCode 載入 `.claude/skills/` | 沒驗證 |
| 瀏覽器 MCP 的參數名稱 | 沒在公司版本驗證 |

---

## 步驟 1：Python 環境

```bash
python3 --version                      # 要 3.10 以上
python3 -m venv .venv
source .venv/bin/activate              # Windows：.venv\Scripts\activate
pip install -r requirements.txt        # 公司有內部 PyPI mirror 的話，問使用者 index-url
python -m unittest discover -s tests
```

- 測試有失敗：把錯誤訊息整理給使用者，判斷是 Python 版本問題還是環境問題，修正並給 diff。

**完成條件**：所有測試通過。

## 步驟 2：確認 OpenCode 讀得到 skill

1. 確認 OpenCode 有讀到 `AGENTS.md`：問自己「這個 repo 的原則有哪些」，答得出來就是有讀到。
2. 確認 `/radar`、`/report` 等指令能不能用。**【問使用者】** 請使用者輸入 `/radar` 試試看：
   - **會自動載入 `.claude/skills/radar/SKILL.md`**：不用做什麼。
   - **不會自動載入**：依 `AGENTS.md`，使用者輸入指令時，直接讀對應的 `SKILL.md` 照著做。
   - **OpenCode 不認得這個指令**：依這個 OpenCode 版本的文件，為 `AGENTS.md`「Skills」表的每一個指令建立 custom command。內容只要一句「讀 `.claude/skills/<名稱>/SKILL.md` 並照著做，參數：$ARGUMENTS」。先給使用者看要建的檔案。

**完成條件**：使用者輸入 `/radar` 時，AI 會照 `.claude/skills/radar/SKILL.md` 做（現在承諾清單是空的，radar 回報「沒有項目」是正常的）。

## 步驟 3：DorisDocs 路徑

確認 `config.yaml` 的 `dorisdocs_path`（預設 `../DorisDocs`）指到公司環境裡的 DorisDocs repo。路徑不同就改（給 diff）。

**完成條件**：`ls <dorisdocs_path>/docs` 有內容。

## 步驟 4：瀏覽器 MCP（給 /jira-scan 用）

照 `.claude/skills/jira-scan/setup.md` 做，重點：

1. **【問使用者】** 公司能用 Playwright MCP 還是 Chrome DevTools MCP？內部 npm mirror 上有哪個版本？
2. 把 `opencode.example.json` 複製成 `opencode.json`，`<版本>` 換成 mirror 上的實際版本（要固定版本，不要用 latest）。
3. **【問使用者】** 請使用者重開 OpenCode，讓 MCP 生效。
4. 用 MCP 開 Jira 首頁。**【問使用者】** 請使用者在開啟的瀏覽器視窗自己登入 Jira。

**完成條件**：MCP 開得到 Jira，而且是登入狀態（看得到 BDPPM 的 board）。

## 步驟 5：掃描 Jira（`/jira-scan`）

照 `.claude/skills/jira-scan/SKILL.md` 做，產出：

| 檔案 | 內容 |
|------|------|
| `jira/profile.yaml` | 公司 Jira 的設定 |
| `jira/scan-report.md` | 現況報告 |
| `.claude/skills/jira/SKILL.md` | 專屬的 `/jira` skill |

掃描完，對照下表，檢查 `config.yaml` 跟掃描結果一不一致。不一致的地方提出修改，給 diff：

| `config.yaml` 欄位 | 對照掃描結果 |
|--------------------|--------------|
| `jira.request_project`、`jira.team_project` | BDPPM、BDPBase 的實際 key（大小寫要一致） |
| `jira.request_epic_link` | `links_by_issue_type` 裡 request 與 epic 之間實際的連結名稱（例如 `is fulfilled by`） |
| `report.jira_base_url` | 可以留空，程式會改用 `profile.yaml` 的 `base_url` |
| `ticket_check.request.confirmed_statuses` | BDPPM 代表「已跟 PM 確認」的狀態名稱（**【問使用者】**） |
| `ticket_check.story_done.pr_url_patterns`、`doc_url_patterns` | `done_evidence` 的 `url_hosts`、`remote_link.hosts`：公司的 git 與文件系統網址要能被比對到 |

另外確認 `profile.yaml` 的這幾個欄位，程式會讀：

| 欄位 | 怎麼確認 |
|------|----------|
| `story_epic_link.field` | story 掛 epic 用的欄位，例如 `customfield_10008` 或 `parent` |
| `epic_type_names` | epic 的 issue type 名稱。中文介面可能不是 `Epic` |
| `started_source` | 有 changelog 就填 `changelog` |
| `resolved_source` | 已完成的 ticket 中，`resolutiondate` 大多是空的就填 `changelog` |
| `search.page_size` | 用掃描到的 `server_max_results` |

**完成條件**：三個檔案都產生了，使用者看過 `jira/scan-report.md` 並確認 `config.yaml` 的修改。

## 步驟 6：讓程式連上 Jira

`fetch_jira.py`、`/ticket-check` 透過 `scripts/jira_client.py` 連 Jira，只支援 `pat` 和 `session` 兩種模式。

| `profile.yaml` 的 `access.mode` | 要做的事 |
|----------------------------------|----------|
| `pat` | **【問使用者】** 請使用者自己建立 Personal Access Token，設定在環境變數（預設 `JIRA_TOKEN`，見 `access.pat_env_var`）。**不要請使用者把 token 貼進對話或寫進檔案** |
| `session` | `pip install playwright`（版本問使用者）；再執行 `python scripts/jira_client.py login`。**【問使用者】** 請使用者在開啟的視窗自己登入，完成後按 Enter |
| `csv`、`ui` | 程式不支援。停下來跟使用者討論：能不能申請 PAT，或怎麼產生快照 |

接著：

```bash
python scripts/jira_client.py check
```

| 錯誤 | 處理 |
|------|------|
| SSL 憑證錯誤 | **【問使用者】** 公司 CA 檔在哪裡，設定環境變數 `JIRA_CA_BUNDLE` 指向它 |
| HTTP 401／403 | token 錯誤、過期或沒有權限；session 模式重新 login |
| 連不到 Jira | 確認 `base_url`（要含 context path，例如 `https://host/jira`） |

**完成條件**：看到 `✅ 已連線：Jira <版本>`。

## 步驟 7：團隊資料

`data/team.yaml` 目前是「成員1–6」的範本。

**【問使用者】** 逐位確認：

| 欄位 | 說明 |
|------|------|
| `name` | 姓名（要跟之後承諾的 `owners` 一致） |
| `capacity` | 投入本產品的比例，例如一半時間做維運就填 0.5 |
| `skills` | 各領域程度，1 = 剛接觸、2 = 能獨立做、3 = 能帶人 |
| `growth` | 想往哪裡發展 |

這份資料只用來算產能和建議分派，**不產生個人層級的報表**。

```bash
python scripts/pm.py validate
```

**完成條件**：`validate` 沒有「產能總和為 0」的警告，使用者確認內容。

## 步驟 8：從 Jira 建立承諾清單

`data/commitments.yaml` 目前是空的，要從 Jira 現有的 request 建立。

1. 用 `/jira`，列出 BDPPM 還開著的 request，標出哪些已經有 epic（is fulfilled by）。
2. **【問使用者】** 一次給使用者看整份清單，請使用者：
   - 挑出哪些是真的承諾（還沒確認的可以先標 `proposed`）
   - 排優先順序（清單順序就是優先順序）
3. 依使用者排好的順序，逐張走 `/commit-add`：
   - 從 request 帶入 `jira_request`、`deadline`、`requester`
   - 有 epic 的帶入 `jira_epic`
   - `size`、`confidence`、`owners` 問使用者。團隊第一次做的，`confidence` 用 `low`
4. 全部加完：

```bash
python scripts/pm.py validate
python scripts/pm.py plan
```

**完成條件**：`validate` 沒有錯誤；使用者看過 `plan` 的結果，覺得順序與預估合理（不合理就調整 size、confidence 或順序，不要改程式）。

## 步驟 9：第一次 radar 與 roadmap

1. `/radar`：看哪些項目已經會延誤、有風險、沒有 owner。
2. `/roadmap`：產生季度時程草稿。

**【問使用者】** 這份草稿要不要拿去跟主管對齊。對齊後依決議更新承諾清單，記進 `data/decisions.md`。

**完成條件**：使用者看過 radar 與 roadmap 的結果。

## 步驟 10：第一次 ticket 檢查

照 `.claude/skills/ticket-check/SKILL.md` 做，第一次用 `--since 7d`：

```bash
python scripts/ticket_check.py collect --since 7d
# AI 判讀描述，寫 data/checks/<日期>-review.yaml
python scripts/ticket_check.py report
```

**【問使用者】** 給使用者看 `data/checks/<日期>.md`，問：

| 問題 | 調整的地方 |
|------|------------|
| 有沒有誤判「沒留 PR」的 story？ | `config.yaml` 的 `pr_url_patterns`、`doc_url_patterns` |
| 「寫清楚」的標準太嚴或太鬆？ | `ticket_check.request.checklist`、`epic.checklist`、`min_description_chars` |
| 有沒有不需要 PR 的 story 類型？ | 請團隊加上 `exempt_labels` 裡的 label（預設 `no-pr`） |

**完成條件**：使用者認可報告的判斷。

## 步驟 11：第一次週報

```bash
python scripts/fetch_jira.py
```

抓到快照後，**先抽查數字再出報表**。用 `/jira` 跑下面兩個 JQL，跟 `python scripts/report.py metrics` 的結果比對：

| 比對項目 | JQL | 對應 metrics |
|----------|-----|--------------|
| 上週完成 | `project = BDPBase AND issuetype != Epic AND statusCategory = Done AND resolved >= startOfWeek(-1) AND resolved < startOfWeek()` | `tiles` 的完成數 |
| 進行中 | `project = BDPBase AND issuetype != Epic AND statusCategory = "In Progress"` | `tiles` 的進行中 |

數字對不上時，先檢查：
- `profile.yaml` 的 `resolved_source`、`epic_type_names`
- 快照是否包含 sub-task（程式預設排除）

找到原因後跟使用者說明。

接著照 `.claude/skills/report/SKILL.md` 出週報。**【問使用者】** 請使用者在瀏覽器打開 HTML 看。

**完成條件**：數字抽查一致，使用者看過 HTML。

## 步驟 12：Commit

```bash
git status
```

確認沒有「不能進 git 的檔案」，再列出要 commit 的檔案給使用者看：

| 要 commit 的 | 內容 |
|--------------|------|
| `jira/profile.yaml`、`jira/scan-report.md`、`.claude/skills/jira/SKILL.md` | 掃描結果 |
| `config.yaml`、`data/` | 調整過的設定、團隊、承諾、決策、快照、敘述、報表、檢查報告 |
| 步驟 1、2 的修改 | 例如 `.gitignore`、custom command |

**【問使用者】** 確認後才 commit。

## 導入後的日常節奏

| 時間 | 做什麼 |
|------|--------|
| 每天 | `/ticket-check`（只看前一天完成的 story，與新的或改過的 request、epic） |
| 每週一 | `python scripts/fetch_jira.py` → `/radar` → `/report` |
| 主管或 PM 交代新事情 | `/commit-add`；要插隊就走 `/impact` |
| 每季 | `/roadmap` |
| Jira 設定改變 | 重跑 `/jira-scan` |

## 進度

每完成一步，就填上日期和備註（遇到的問題、做過的調整）。

| 步驟 | 完成日 | 備註 |
|------|--------|------|
| 1. Python 環境 | | |
| 2. OpenCode skill | | |
| 3. DorisDocs 路徑 | | |
| 4. 瀏覽器 MCP | | |
| 5. `/jira-scan` | | |
| 6. 程式連上 Jira | | |
| 7. 團隊資料 | | |
| 8. 承諾清單 | | |
| 9. radar 與 roadmap | | |
| 10. ticket 檢查 | | |
| 11. 週報 | | |
| 12. Commit | | |
