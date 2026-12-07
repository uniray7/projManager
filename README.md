# projManager

幫剛從 IC 轉成 PM＋tech lead 的人，維持規劃節奏的工具：記下每個承諾、提早發現來不及、急件進來時讓取捨被看見。

搭配 AI 工具（OpenCode、Claude Code）使用；給 AI 的說明在 [AGENTS.md](AGENTS.md)。第一次在公司環境使用，請 AI 照 [ONBOARDING.md](ONBOARDING.md) 一步步導入。

## 解決什麼問題

| 痛點 | 怎麼解 |
|------|--------|
| 交付前一週才發現來不及 | `/radar`：每週一掃描，依「最晚開工日」提早預警 |
| 急件進來沒說會延誤什麼，主管以為塞得下 | `/impact`：模擬插隊後誰會延期，產出給主管拍板的取捨簡報 |
| 沒有基準時程，什麼都是急件 | `/roadmap`：依產能算出各季做得完什麼，跟主管對齊 |
| 承諾散落各處 | `/commit-add`：主管或 PM 一交代就記下來 |
| 團隊與管理層看不到做了什麼 | `/report`：週報／雙週報，單一 HTML 檔、離線可看 |
| 不清楚 Jira 能怎麼接、團隊實際怎麼用 | `/jira-scan`：唯讀掃描，產生設定、現況報告與 `/jira` skill |
| request、epic 沒寫清楚；story done 了卻沒留 PR | `/ticket-check`：每天或每週檢查，列出要補的地方 |

## 開始使用

```bash
pip install -r requirements.txt       # pyyaml、jinja2
python scripts/pm.py validate
python scripts/pm.py plan --by-quarter

# 用假資料試試看
python scripts/pm.py --data-dir examples/demo --today 2026-12-07 radar
python scripts/pm.py --data-dir examples/demo --today 2026-12-07 impact \
  --title "緊急報表匯出" --size M --confidence low --deadline 2027-01-31 --at 1
python scripts/report.py render --data-dir examples/demo --week 2026-W49 --today 2026-12-07
# → examples/demo/reports/weekly-2026-W49.html
python scripts/ticket_check.py collect --fixture examples/demo/jira_fixture.json \
  --data-dir examples/demo --since 2026-12-01 --today 2026-12-07
# → 列出需要 AI 判讀的 ticket；判讀後再跑 report
```

進公司環境後要做的事：
1. 設定瀏覽器 MCP（見 `.claude/skills/jira-scan/setup.md`），在 OpenCode 跑 `/jira-scan`：唯讀掃描 Jira 現況，產生 `jira/profile.yaml`、現況報告與 `/jira` skill。
2. `data/team.yaml`：把「成員1–6」換成真實姓名，填 capacity 與 skills。
3. 用 `/jira` 列出 PM 在 BDPPM 還開著的 request，再用 `/commit-add` 逐一記進 `data/commitments.yaml`（記下 `jira_request`，有 epic 的補上 `jira_epic`）。
4. 跑 `/roadmap`，拿草稿去跟主管對齊。

## 節奏

| 什麼時候 | 做什麼 |
|----------|--------|
| 主管或 PM 交代事情時 | `/commit-add` |
| 有人要插急件時 | 先說「我 24 小時內回覆影響評估」，再跑 `/impact` |
| 每天 | `/ticket-check`（只看前一天完成的 story，與新的或改過的 request／epic） |
| 每週一 | `/radar`，再 `/report` 出上週的週報 |
| 每季，或優先順序大改時 | `/roadmap` |

## 目錄

```
AGENTS.md              給 AI 的工作說明（CLAUDE.md 指向它）
config.yaml            產能假設、規模換算、DorisDocs 路徑
data/
  commitments.yaml     承諾清單（順序＝優先順序）
  team.yaml            成員、產能、技能
  decisions.md         取捨與時程決議
  snapshots/           Jira 快照（每期一份，累積歷史）
  narratives/          報表敘述（AI 撰寫、使用者確認）
  reports/             產出的 HTML 報表
  checks/              /ticket-check 的報告（raw/ 含 ticket 描述，不進 git）
briefs/                /impact 與 /roadmap 產出的簡報
jira/                  /jira-scan 的產出（profile.yaml、現況報告）
opencode.example.json  OpenCode 的瀏覽器 MCP 設定範例
scripts/pm.py          排程模擬、radar、impact
scripts/report.py      週報指標與 HTML
scripts/ticket_check.py ticket 檢查
scripts/jira_client.py Jira 連線（PAT／session，只讀）
scripts/fetch_jira.py  抓 Jira 快照給週報
templates/             報表模板、樣式、圖表程式
.claude/skills/        workflow（/jira 由 /jira-scan 產生）
examples/demo/         假資料
tests/                 單元測試
```

## 之後

- Phase 2：月報／季報／年報 HTML
- Phase 3：從草稿建立 Jira ticket
