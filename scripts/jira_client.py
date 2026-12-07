#!/usr/bin/env python3
"""Jira 連線：依 jira/profile.yaml 的 access.mode，用 PAT 或瀏覽器 session 呼叫 REST API。

只提供讀取（GET）。寫入一律由 AI 依 /jira skill 逐筆請使用者確認，不在這裡。

    python scripts/jira_client.py check     # 測試連線
    python scripts/jira_client.py login     # session 模式：開瀏覽器讓使用者自己登入

存取方式：
- pat：token 放在 profile 指定的環境變數（預設 JIRA_TOKEN），只用標準庫。
- session：Python Playwright 開專用的瀏覽器設定檔（.browser-profile-cli/），用登入後的 cookie 呼叫 API。
  需要 `pip install playwright`；使用已安裝的 Chrome，不必下載瀏覽器。
公司內部憑證：設定環境變數 JIRA_CA_BUNDLE 指向 CA 檔。
"""
from __future__ import annotations

import json
import os
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Iterator

import yaml

ROOT = Path(__file__).resolve().parent.parent
PROFILE_PATH = ROOT / "jira" / "profile.yaml"
SESSION_DIR = ROOT / ".browser-profile-cli"


class JiraError(Exception):
    pass


def load_profile(path: Path = PROFILE_PATH) -> dict:
    if not path.exists():
        raise JiraError(f"找不到 {path}，請先在 OpenCode 跑 /jira-scan")
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


# ---------------------------------------------------------------- transport

class PatTransport:
    def __init__(self, base_url: str, token: str):
        self.base = base_url.rstrip("/")
        self.token = token
        self.ctx = ssl.create_default_context(cafile=os.environ.get("JIRA_CA_BUNDLE") or None)

    def get_json(self, path: str, params: dict | None = None) -> Any:
        url = self.base + path + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url, headers={
            "Authorization": f"Bearer {self.token}", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, context=self.ctx, timeout=60) as res:
                return json.load(res)
        except urllib.error.HTTPError as e:
            raise JiraError(f"HTTP {e.code}：{path}") from None
        except urllib.error.URLError as e:
            raise JiraError(f"連不到 Jira：{e.reason}") from None

    def close(self) -> None:
        pass


class SessionTransport:
    def __init__(self, base_url: str, headless: bool = True):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise JiraError("session 模式需要 Playwright：pip install playwright") from None
        self.base = base_url.rstrip("/")
        self._pw = sync_playwright().start()
        self._ctx = self._pw.chromium.launch_persistent_context(
            str(SESSION_DIR), channel="chrome", headless=headless)

    def get_json(self, path: str, params: dict | None = None) -> Any:
        url = self.base + path + ("?" + urllib.parse.urlencode(params) if params else "")
        res = self._ctx.request.get(url, headers={"Accept": "application/json"})
        ctype = res.headers.get("content-type", "")
        if res.status in (401, 403) or "json" not in ctype:
            raise JiraError("Jira session 失效或沒有權限，請執行 python scripts/jira_client.py login")
        if res.status >= 400:
            raise JiraError(f"HTTP {res.status}：{path}")
        return res.json()

    def login(self) -> None:
        page = self._ctx.new_page()
        page.goto(self.base)
        input("請在開啟的瀏覽器視窗登入 Jira，完成後回到這裡按 Enter… ")

    def close(self) -> None:
        self._ctx.close()
        self._pw.stop()


# ---------------------------------------------------------------- client

class JiraClient:
    def __init__(self, transport: Any, page_size: int = 100):
        self.t = transport
        self.page_size = page_size

    def get(self, path: str, **params: Any) -> Any:
        return self.t.get_json(path, {k: v for k, v in params.items() if v is not None})

    def search(self, jql: str, fields: list[str], expand: str | None = None,
               limit: int | None = None) -> Iterator[dict]:
        start = 0
        while True:
            body = self.get("/rest/api/2/search", jql=jql, fields=",".join(fields), expand=expand,
                            startAt=start, maxResults=self.page_size)
            issues = body.get("issues") or []
            for issue in issues:
                yield issue
                start += 1
                if limit and start >= limit:
                    return
            if not issues or start >= body.get("total", 0):
                return

    def count(self, jql: str) -> int:
        return int(self.get("/rest/api/2/search", jql=jql, maxResults=0).get("total", 0))

    def close(self) -> None:
        self.t.close()


def connect(profile: dict | None = None, headless: bool = True) -> JiraClient:
    profile = profile or load_profile()
    base = profile.get("base_url")
    access = profile.get("access") or {}
    mode = access.get("mode")
    page_size = int((profile.get("search") or {}).get("page_size") or 100)
    if not base:
        raise JiraError("jira/profile.yaml 沒有 base_url")
    if mode == "pat":
        env = access.get("pat_env_var") or "JIRA_TOKEN"
        token = os.environ.get(env)
        if not token:
            raise JiraError(f"請先設定環境變數 {env}（Personal Access Token），不要把 token 寫進檔案或貼進對話")
        return JiraClient(PatTransport(base, token), min(page_size, 100))
    if mode == "session":
        return JiraClient(SessionTransport(base, headless=headless), min(page_size, 100))
    raise JiraError(f"access.mode={mode!r} 不支援自動抓取（只支援 pat、session）")


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    cmd = args[0] if args else "check"
    try:
        profile = load_profile()
        if cmd == "login":
            if (profile.get("access") or {}).get("mode") != "session":
                print("只有 session 模式需要 login")
                return 1
            t = SessionTransport(profile["base_url"], headless=False)
            t.login()
            t.close()
            return 0
        client = connect(profile)
        info = client.get("/rest/api/2/serverInfo")
        client.close()
        print(f"✅ 已連線：Jira {info.get('version')}（{info.get('deploymentType', '')}）")
        return 0
    except JiraError as e:
        print(f"❌ {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
