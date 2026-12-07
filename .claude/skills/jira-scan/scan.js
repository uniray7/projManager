// Jira 現況掃描（唯讀）。
//
// 用法：在已登入的 Jira 頁面，用瀏覽器 MCP 的 evaluate 工具執行整個函式
// （Playwright MCP：browser_evaluate；Chrome DevTools MCP：evaluate_script）。
// 執行前把 PROJECT 換成團隊的 project key。
//
// 只發 GET 請求，不建立、修改或刪除任何東西。
// 回傳的是統計結果，不含人名、email、ticket 標題等個人或內容資料。
async () => {
  const PROJECT = "__PROJECT_KEY__"; // ← 換成團隊的 project key，例如 "OLAP"
  const DAYS = 180;                  // 抽樣範圍：最近幾天有更新的 ticket
  const SAMPLE = 200;                // 最多抽幾張 ticket（含 changelog）

  const ctx = (window.AJS && typeof AJS.contextPath === "function") ? AJS.contextPath() : "";
  const base = location.origin + ctx;
  async function get(path) {
    try {
      const res = await fetch(base + path, { credentials: "same-origin", headers: { Accept: "application/json" } });
      let body = null;
      try { body = await res.json(); } catch (e) { /* 非 JSON */ }
      return { status: res.status, body };
    } catch (e) {
      return { status: 0, body: null, error: String(e) };
    }
  }
  const count = (arr) => arr.reduce((m, k) => (m[k] = (m[k] || 0) + 1, m), {});
  const top = (obj, n) => Object.entries(obj).sort((a, b) => b[1] - a[1]).slice(0, n);
  const median = (xs) => {
    if (!xs.length) return null;
    const s = [...xs].sort((a, b) => a - b);
    return Math.round(s[Math.floor((s.length - 1) / 2)] * 10) / 10;
  };

  const out = { scanned_at: new Date().toISOString(), base_url: base, project: PROJECT, access: {} };

  // 1. 版本
  const si = await get("/rest/api/2/serverInfo");
  out.server = si.status === 200
    ? { version: si.body.version, deploymentType: si.body.deploymentType || null }
    : { error: si.status };

  // 2. 存取方式：瀏覽器 session 能不能呼叫 REST、有沒有 Personal Access Token
  const me = await get("/rest/api/2/myself");
  out.access.rest_with_session = me.status === 200; // 只記錄成功與否，不記錄個人資料
  const pat = await get("/rest/pat/latest/tokens");
  out.access.pat_endpoint_status = pat.status;      // 200＝支援 PAT（不讀取 token 內容）

  // 3. 專案
  const proj = await get(`/rest/api/2/project/${encodeURIComponent(PROJECT)}`);
  if (proj.status !== 200) {
    out.project_error = proj.status;
    return out; // project key 不對就不用往下掃
  }
  out.project_info = {
    key: proj.body.key,
    name: proj.body.name,
    type: proj.body.projectTypeKey,
    issue_types: (proj.body.issueTypes || []).map(t => t.name),
    components: (proj.body.components || []).map(c => c.name),
  };

  // 4. 各 issue type 的狀態與 status category
  const st = await get(`/rest/api/2/project/${encodeURIComponent(PROJECT)}/statuses`);
  out.statuses = st.status === 200
    ? st.body.map(t => ({
        issue_type: t.name,
        statuses: t.statuses.map(s => ({ id: s.id, name: s.name, category: s.statusCategory && s.statusCategory.key })),
      }))
    : { error: st.status };

  // 5. 欄位：只留可能跟規劃有關的 custom field
  const f = await get("/rest/api/2/field");
  const KEYWORDS = /epic|sprint|story ?point|estimate|start|due|target|team|request|requester|priority|rank|需求|開始|預計|估|截止|期限|團隊|申請/i;
  if (f.status === 200) {
    const custom = f.body.filter(x => x.custom);
    out.fields = {
      custom_total: custom.length,
      relevant: custom.filter(x => KEYWORDS.test(x.name))
        .map(x => ({ id: x.id, name: x.name, type: (x.schema && (x.schema.custom || x.schema.type)) || null })),
    };
  } else {
    out.fields = { error: f.status };
  }
  const epicLink = (out.fields.relevant || []).find(x => /epic link/i.test(x.name));

  // 6. 抽樣 ticket，了解實際使用狀況
  const jql = `project = "${PROJECT}" AND updated >= -${DAYS}d ORDER BY updated DESC`;
  const fieldList = ["issuetype", "status", "labels", "components", "created", "resolutiondate", "duedate", "priority", "issuelinks", "parent"]
    .concat(epicLink ? [epicLink.id] : []).join(",");
  const s = await get(`/rest/api/2/search?jql=${encodeURIComponent(jql)}&maxResults=${SAMPLE}&expand=changelog&fields=${fieldList}`);
  if (s.status === 200) {
    const issues = s.body.issues || [];
    const catOf = {};
    if (Array.isArray(out.statuses)) {
      for (const t of out.statuses) for (const x of t.statuses) catOf[x.name] = x.category;
    }
    const labels = [], startedDerivable = [], cycles = [], createdMonths = [];
    const links = {}; // issue type → 「連結類型 → 對方 project」的次數，用來找出 request 與 epic 怎麼連
    let withParent = 0;
    let withLabels = 0, withDue = 0, withEpic = 0, done = 0, doneWithResolution = 0, changelogTruncated = 0;
    for (const i of issues) {
      const fl = i.fields;
      if ((fl.labels || []).length) withLabels++;
      labels.push(...(fl.labels || []));
      if (fl.duedate) withDue++;
      if (epicLink && fl[epicLink.id]) withEpic++;
      if (fl.parent) withParent++;
      const typeName = (fl.issuetype && fl.issuetype.name) || "?";
      for (const l of fl.issuelinks || []) {
        const other = l.outwardIssue || l.inwardIssue;
        if (!other) continue;
        const dir = l.outwardIssue ? (l.type && l.type.outward) : (l.type && l.type.inward);
        const k = `${dir || "?"} → ${other.key.replace(/-\d+$/, "")}`;
        links[typeName] = links[typeName] || {};
        links[typeName][k] = (links[typeName][k] || 0) + 1;
      }
      createdMonths.push((fl.created || "").slice(0, 7));
      const cat = fl.status && fl.status.statusCategory && fl.status.statusCategory.key;
      if (cat === "done") { done++; if (fl.resolutiondate) doneWithResolution++; }
      const cl = i.changelog || { histories: [] };
      if (cl.total !== undefined && cl.total > (cl.histories || []).length) changelogTruncated++;
      let started = null;
      const histories = [...(cl.histories || [])].sort((a, b) => a.created.localeCompare(b.created));
      for (const h of histories) {
        for (const it of h.items || []) {
          if (it.field === "status" && catOf[it.toString] === "indeterminate") { started = h.created; break; }
        }
        if (started) break;
      }
      startedDerivable.push(Boolean(started));
      if (started && fl.resolutiondate) {
        cycles.push((new Date(fl.resolutiondate) - new Date(started)) / 86400000);
      }
    }
    const n = issues.length || 1;
    const pct = (x) => Math.round((100 * x) / n);
    out.usage = {
      jql,
      total_matching: s.body.total,
      sampled: issues.length,
      server_max_results: s.body.maxResults, // 伺服器實際允許的每頁筆數
      by_issue_type: count(issues.map(i => i.fields.issuetype && i.fields.issuetype.name)),
      by_status: count(issues.map(i => i.fields.status && i.fields.status.name)),
      by_priority: count(issues.map(i => (i.fields.priority && i.fields.priority.name) || "(無)")),
      created_per_month: count(createdMonths),
      pct_with_labels: pct(withLabels),
      top_labels: top(count(labels), 30),
      commitment_style_labels: [...new Set(labels.filter(l => /^C-\d+$/.test(l)))].length,
      top_components: top(count(issues.flatMap(i => (i.fields.components || []).map(c => c.name))), 15),
      pct_with_duedate: pct(withDue),
      pct_with_epic: epicLink ? pct(withEpic) : null,
      pct_with_parent: pct(withParent),
      links_by_issue_type: links,
      done_with_resolutiondate: `${doneWithResolution}/${done}`,
      pct_started_derivable: pct(startedDerivable.filter(Boolean).length),
      changelog_truncated_issues: changelogTruncated,
      median_cycle_days: median(cycles),
    };
  } else {
    out.usage = { error: s.status, jql };
  }

  // 7. Kanban board 的欄位設定（Jira Software 才有 agile API）
  const b = await get(`/rest/agile/1.0/board?projectKeyOrId=${encodeURIComponent(PROJECT)}`);
  const statusName = {};
  if (Array.isArray(out.statuses)) {
    for (const t of out.statuses) for (const x of t.statuses) statusName[x.id] = x.name;
  }
  if (b.status === 200) {
    out.boards = [];
    for (const board of (b.body.values || []).slice(0, 5)) {
      const conf = await get(`/rest/agile/1.0/board/${board.id}/configuration`);
      let filterJql = null;
      if (conf.status === 200 && conf.body.filter && conf.body.filter.id) {
        const fl = await get(`/rest/api/2/filter/${conf.body.filter.id}`);
        filterJql = fl.status === 200 ? fl.body.jql : `error ${fl.status}`;
      }
      out.boards.push({
        id: board.id, name: board.name, type: board.type, filter_jql: filterJql,
        columns: conf.status === 200
          ? conf.body.columnConfig.columns.map(c => ({ name: c.name, statuses: (c.statuses || []).map(x => statusName[x.id] || `id ${x.id}`) }))
          : { error: conf.status },
      });
    }
  } else {
    out.boards = { error: b.status };
  }

  // 8. 建立 ticket 需要哪些必填欄位（Phase 3 用；Jira 8.4 起的新 API，舊版 fallback）
  out.create_requirements = {};
  const types = await get(`/rest/api/2/issue/createmeta/${encodeURIComponent(PROJECT)}/issuetypes`);
  if (types.status === 200) {
    for (const t of (types.body.values || []).slice(0, 8)) {
      const fs = await get(`/rest/api/2/issue/createmeta/${encodeURIComponent(PROJECT)}/issuetypes/${t.id}?maxResults=200`);
      out.create_requirements[t.name] = fs.status === 200
        ? (fs.body.values || []).filter(x => x.required).map(x => ({ id: x.fieldId, name: x.name }))
        : { error: fs.status };
    }
  } else {
    const old = await get(`/rest/api/2/issue/createmeta?projectKeys=${encodeURIComponent(PROJECT)}&expand=projects.issuetypes.fields`);
    if (old.status === 200 && old.body.projects && old.body.projects[0]) {
      for (const t of old.body.projects[0].issuetypes) {
        out.create_requirements[t.name] = Object.entries(t.fields)
          .filter(([, v]) => v.required).map(([id, v]) => ({ id, name: v.name }));
      }
    } else {
      out.create_requirements = { error: [types.status, old.status] };
    }
  }

  // 9. 完成的 story 把 PR 和文件留在哪裡（給 /ticket-check 設定偵測規則）
  //    只統計網址的主機名稱與類型，不記錄網址本身與內容
  const doneJql = `project = "${PROJECT}" AND issuetype != Epic AND statusCategory = Done ORDER BY updated DESC`;
  const done = await get(`/rest/api/2/search?jql=${encodeURIComponent(doneJql)}&maxResults=30&fields=description,comment,attachment`);
  if (done.status === 200 && (done.body.issues || []).length) {
    const URL_RE = /https?:\/\/[^\s|\]\[<>"'(){}]+/g;
    const PR = /\/pull\/|\/pull-requests\/|\/merge_requests\/|\/merge-requests\/|\/commits?\/|\/\+\//i;
    const hosts = {}, remoteHosts = {};
    let withUrl = 0, withPrUrl = 0, withAttachment = 0, withRemote = 0, devOk = null, withDevPr = 0;
    const list = done.body.issues;
    for (const i of list) {
      const f = i.fields;
      const text = [f.description || ""].concat(((f.comment || {}).comments || []).map(c => c.body || "")).join("\n");
      const urls = text.match(URL_RE) || [];
      if (urls.length) withUrl++;
      if (urls.some(u => PR.test(u))) withPrUrl++;
      for (const u of urls) { try { const h = new URL(u).host; hosts[h] = (hosts[h] || 0) + 1; } catch (e) {} }
      if ((f.attachment || []).length) withAttachment++;
    }
    for (const i of list.slice(0, 15)) {
      const rl = await get(`/rest/api/2/issue/${i.key}/remotelink`);
      if (rl.status === 200 && rl.body.length) {
        withRemote++;
        for (const r of rl.body) {
          try { const h = new URL(r.object.url).host; remoteHosts[h] = (remoteHosts[h] || 0) + 1; } catch (e) {}
        }
      }
      if (devOk !== false) {
        const ds = await get(`/rest/dev-status/1.0/issue/summary?issueId=${i.id}`);
        devOk = ds.status === 200;
        if (devOk) {
          const n = (((ds.body.summary || {}).pullrequest || {}).overall || {}).count || 0;
          if (n > 0) withDevPr++;
        }
      }
    }
    const n = list.length, m = Math.min(15, n);
    out.done_evidence = {
      sampled: n,
      pct_with_url_in_text: Math.round(100 * withUrl / n),
      pct_with_pr_url_in_text: Math.round(100 * withPrUrl / n),
      pct_with_attachment: Math.round(100 * withAttachment / n),
      url_hosts: top(hosts, 15),
      remote_link: { sampled: m, pct_with_remote_link: Math.round(100 * withRemote / m), hosts: top(remoteHosts, 10) },
      dev_status: devOk ? { available: true, pct_with_pr: Math.round(100 * withDevPr / m) } : { available: false },
    };
  } else {
    out.done_evidence = { error: done.status };
  }

  // 10. CSV 匯出（API 不能用時的備案）：只確認頁面存在
  const csv = await fetch(`${base}/sr/jira.issueviews:searchrequest-csv-current-fields/temp/SearchRequest.csv?jqlQuery=${encodeURIComponent(`project = "${PROJECT}"`)}&tempMax=1`,
    { credentials: "same-origin", method: "GET" }).then(r => r.status).catch(() => 0);
  out.access.csv_export_status = csv;

  return out;
}
