# projManager

幫剛從 IC 轉成 PM＋tech lead 的人，維持規劃節奏的工具：記下每個承諾、提早發現來不及、急件進來時讓取捨被看見。

搭配 AI 工具（OpenCode、Claude Code）使用；給 AI 的說明在 [AGENTS.md](AGENTS.md)。

## 解決什麼問題

| 痛點 | 怎麼解 |
|------|--------|
| 交付前一週才發現來不及 | `/radar`：每週一掃描，依「最晚開工日」提早預警 |
| 急件進來沒說會延誤什麼，主管以為塞得下 | `/impact`：模擬插隊後誰會延期，產出給主管拍板的取捨簡報 |
| 沒有基準時程，什麼都是急件 | `/roadmap`：依產能算出各季做得完什麼，跟主管對齊 |
| 承諾散落各處 | `/commit-add`：主管或 AM 一交代就記下來 |

## 開始使用

```bash
pip install -r requirements.txt       # 只需要 pyyaml
python scripts/pm.py validate
python scripts/pm.py plan --by-quarter

# 用假資料試試看
python scripts/pm.py --data-dir examples/demo --today 2026-12-07 radar
python scripts/pm.py --data-dir examples/demo --today 2026-12-07 impact \
  --title "緊急報表匯出" --size M --confidence low --deadline 2027-01-31 --at 1
```

進公司環境後要做的事：
1. `data/team.yaml`：把「成員1–6」換成真實姓名，填 capacity 與 skills。
2. 到 Jira 看目前有哪些 request，在 AI 工具裡用 `/commit-add` 逐一記進 `data/commitments.yaml`。
3. 跑 `/roadmap`，拿草稿去跟主管對齊。

## 節奏

| 什麼時候 | 做什麼 |
|----------|--------|
| 主管或 AM 交代事情時 | `/commit-add` |
| 有人要插急件時 | 先說「我 24 小時內回覆影響評估」，再跑 `/impact` |
| 每週一 | `/radar` |
| 每季，或優先順序大改時 | `/roadmap` |

## 目錄

```
AGENTS.md              給 AI 的工作說明（CLAUDE.md 指向它）
config.yaml            產能假設、規模換算、DorisDocs 路徑
data/
  commitments.yaml     承諾清單（順序＝優先順序）
  team.yaml            成員、產能、技能
  decisions.md         取捨與時程決議
briefs/                /impact 與 /roadmap 產出的簡報
scripts/pm.py          排程模擬、radar、impact
.claude/skills/        四個 workflow
examples/demo/         假資料
tests/                 單元測試
```

## 之後

- Phase 2：週報／月報／季報／年報 HTML、Jira 快照
- Phase 3：從草稿建立 Jira ticket
