# jira/

`/jira-scan` 的產出，只留在公司環境：

| 檔案 | 內容 |
|------|------|
| `profile.yaml` | 公司 Jira 的設定（存取方式、狀態對照、欄位 ID），給 `/jira` skill 與 `scripts/fetch_jira.py` 讀 |
| `scan-report.md` | 現況報告：團隊怎麼用 Jira、哪些報表指標算得出來、建議調整 |
| `scan-<日期>-<KEY>.json` | 掃描腳本的原始輸出（只有設定與統計，沒有人名與 ticket 內容） |

還沒掃描過的話，在 OpenCode 輸入 `/jira-scan`。
