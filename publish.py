#!/usr/bin/env python3
"""Sammi IG 輪播自動發文（雲端版，跑在 GitHub Actions）

雲端（GitHub Actions 自動呼叫）：
  python3 publish.py run                       發「台北時間今天」該發的那篇
  python3 publish.py run --post 03 --dry-run   指定某篇測試，只建草稿不發佈

在 Mac 上排新貼文（Claude 幫忙執行）：
  python3 publish.py stage 03 2026-12-01       從 Documents 複製圖片和「配圖文案」進 posts/03/，寫進 schedule.json
  python3 publish.py readme                    重新產生首頁預覽（README.md）
  python3 publish.py list

權杖放在 GitHub 的加密密鑰 IG_ACCESS_TOKEN（系統工作人員 autopost，永不失效），程式裡沒有權杖。
"""
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
POSTS = ROOT / "posts"
SCHEDULE = ROOT / "schedule.json"
README = ROOT / "README.md"
DOCS = Path.home() / "Documents/ClaudeWork/IG對標分析"  # 只有 stage 會用到

TPE = ZoneInfo("Asia/Taipei")
POST_TIME = (18, 30)  # 台北時間幾點發（週二、四、六）
SUNDAY_TIME = (20, 0)  # 週日晚上八點


def post_time(d):
    return SUNDAY_TIME if d.weekday() == 6 else POST_TIME
IG_USER_ID = "17841402992438500"  # @sammisuofficial
GRAPH = "https://graph.facebook.com/v23.0"
RAW = "https://raw.githubusercontent.com/susammisammi/ig-carousel/main"
WEEK = "一二三四五六日"


def now():
    return datetime.now(TPE)


def log(msg):
    print(f"{now():%Y-%m-%d %H:%M:%S} {msg}", flush=True)


def redact(s):
    return re.sub(r"EAA\w+", "[TOKEN]", str(s))


def graph(method, path, **params):
    tok = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    if not tok:
        raise RuntimeError("找不到 IG_ACCESS_TOKEN（GitHub 密鑰沒設定？）")
    params["access_token"] = tok
    data = urllib.parse.urlencode(params).encode()
    url = f"{GRAPH}/{path}"
    req = (urllib.request.Request(url + "?" + data.decode()) if method == "GET"
           else urllib.request.Request(url, data=data, method="POST"))
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Graph API {e.code}: {redact(e.read().decode()[:500])}") from None


def load():
    return json.loads(SCHEDULE.read_text(encoding="utf-8")) if SCHEDULE.exists() else []


def save(items):
    SCHEDULE.write_text(json.dumps(sorted(items, key=lambda x: x["date"]), ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    write_readme(items)


# ---------- 首頁預覽 ----------
def write_readme(items=None):
    items = sorted(items if items is not None else load(), key=lambda x: x["date"])
    label = {"pending": "⏳ 等待發文", "posted": "✅ 已發佈", "failed": "❌ 失敗"}
    out = ["# Sammi IG 自動發文", "",
           f"每週二、四、六 台北時間 {POST_TIME[0]}:{POST_TIME[1]:02d}、週日 {SUNDAY_TIME[0]}:{SUNDAY_TIME[1]:02d} 自動發到 @sammisuofficial。",
           "發文紀錄在上方「Actions」分頁；這一頁會在每次發文後自動更新。", "",
           "| 日期 | 貼文 | 狀態 |", "|---|---|---|"]
    for x in items:
        d = date.fromisoformat(x["date"])
        st = label.get(x["status"], x["status"])
        if x.get("permalink"):
            st += f"（[看貼文]({x['permalink']})）"
        out.append(f"| {d.month}/{d.day}（{WEEK[d.weekday()]}） | {x['title']} | {st} |")
    for x in items:
        folder = POSTS / x["post"]
        if not folder.exists():
            continue
        d = date.fromisoformat(x["date"])
        out += ["", f"## {d.month}/{d.day}（{WEEK[d.weekday()]}）{x['title']}", ""]
        imgs = sorted(folder.glob("[0-9][0-9].jpg"))
        out.append(" ".join(f'<img src="posts/{x["post"]}/{p.name}" width="160">' for p in imgs))
        cap = folder / "caption.txt"
        if cap.exists():
            out += ["", "**配圖文案**", "", "```", cap.read_text(encoding="utf-8").strip(), "```"]
    README.write_text("\n".join(out) + "\n", encoding="utf-8")


# ---------- stage：在 Mac 上排一篇 ----------
def stage(post, day):
    date.fromisoformat(day)
    dirs = [d for d in DOCS.glob(f"輪播_{post}_*") if d.is_dir()]
    mds = list(DOCS.glob(f"輪播_{post}_*.md"))
    if len(dirs) != 1 or len(mds) != 1:
        raise SystemExit(f"找不到輪播 {post} 的資料夾或 md")
    imgs = sorted(dirs[0].glob("[0-9][0-9].jpg"))
    if not 2 <= len(imgs) <= 10:
        raise SystemExit(f"輪播 {post} 有 {len(imgs)} 張圖，IG 輪播要 2～10 張")
    m = re.search(r"^## 配圖文案\s*\n(.*?)(?=^## |\Z)", mds[0].read_text(encoding="utf-8"), re.S | re.M)
    if not m:
        raise SystemExit(f"{mds[0].name} 裡找不到「## 配圖文案」")
    dest = POSTS / post
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for p in imgs:
        shutil.copy2(p, dest / p.name)
    (dest / "caption.txt").write_text(m.group(1).strip() + "\n", encoding="utf-8")
    items = [x for x in load() if x["status"] == "posted" or (x["post"] != post and x["date"] != day)]
    items.append({"date": day, "post": post, "title": dirs[0].name, "status": "pending"})
    save(items)
    print(f"已排程：{day} 輪播 {post}（{len(imgs)} 張）")


# ---------- run：雲端發文 ----------
def wait_container(cid, limit=300):
    for _ in range(limit // 5):
        st = graph("GET", cid, fields="status_code").get("status_code")
        if st == "FINISHED":
            return
        if st in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"IG 處理失敗：{graph('GET', cid, fields='status')}")
        time.sleep(5)
    raise RuntimeError("IG 處理超過 5 分鐘還沒好")


def run(dry_run=False, only=None):
    items = load()
    today = now().date().isoformat()
    todo = ([x for x in items if x["post"] == only] if only
            else [x for x in items if x["date"] == today and x["status"] == "pending"])
    if not todo:
        log(f"台北時間 {today} 沒有要發的貼文")
        return
    item = todo[0]
    post = item["post"]
    if not dry_run and not only:  # GitHub 排程會提早叫醒，等到發文時間再發
        h, m = post_time(now())
        target = now().replace(hour=h, minute=m, second=0, microsecond=0)
        wait = (target - now()).total_seconds()
        if wait > 0:
            log(f"等到 {target:%H:%M} 再發（{int(wait // 60)} 分鐘）")
            time.sleep(wait)
    tag = "【測試，不發佈】" if dry_run else ""
    log(f"{tag}開始處理輪播 {post}（{item['title']}）")
    try:
        folder = POSTS / post
        imgs = sorted(folder.glob("[0-9][0-9].jpg"))
        caption = (folder / "caption.txt").read_text(encoding="utf-8").strip()
        children = [graph("POST", f"{IG_USER_ID}/media", image_url=f"{RAW}/posts/{post}/{p.name}",
                          is_carousel_item="true")["id"] for p in imgs]
        for cid in children:
            wait_container(cid)
        parent = graph("POST", f"{IG_USER_ID}/media", media_type="CAROUSEL",
                       children=",".join(children), caption=caption)["id"]
        wait_container(parent)
        log(f"IG 輪播草稿建立完成（{len(children)} 張）")
        if dry_run:
            log("測試成功：草稿沒有發佈，24 小時後 IG 會自動清掉")
            return
        mid = graph("POST", f"{IG_USER_ID}/media_publish", creation_id=parent)["id"]
        link = graph("GET", mid, fields="permalink").get("permalink", "")
        item.update(status="posted", posted_at=now().isoformat(timespec="seconds"), permalink=link)
        save(items)
        log(f"發佈成功：{link}")
    except Exception as e:
        msg = redact(e)
        log(f"失敗：{msg}")
        if not dry_run:
            item.update(status="failed", error=msg[:300])
            save(items)
        raise SystemExit(1)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["stage"] and len(a) == 3:
        stage(a[1], a[2])
    elif a[:1] == ["readme"]:
        write_readme()
    elif a[:1] == ["list"]:
        for x in load():
            print(x["date"], x["post"], x["status"], x["title"], x.get("permalink", ""))
    elif a[:1] == ["run"]:
        only = a[a.index("--post") + 1] if "--post" in a else None
        run(dry_run="--dry-run" in a, only=only)
    else:
        print(__doc__)
