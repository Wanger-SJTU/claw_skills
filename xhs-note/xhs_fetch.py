#!/usr/bin/env python3
"""
抓取小红书帖子内容，提取文字和图片，保存为 Markdown。
用法: python3 xhs_fetch.py <小红书链接> [输出目录]
"""
import json
import os
import re
import sys
import urllib.request
import urllib.parse
import ssl
from datetime import datetime


COOKIES_PATH = os.path.expanduser("~/cookies-xhs.json")
DEFAULT_OUTPUT_DIR = os.path.expanduser("~/xhs-notes")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def load_cookies():
    """加载 cookies，返回 cookie 字符串。"""
    if not os.path.exists(COOKIES_PATH):
        print("ERROR:NO_COOKIES", file=sys.stderr)
        sys.exit(1)
    with open(COOKIES_PATH) as f:
        cookies = json.load(f)
    if isinstance(cookies, str):
        # 用户可能直接粘贴了 cookie 字符串
        return cookies
    return "; ".join(f"{c['name']}={c['value']}" for c in cookies)


def resolve_short_url(url):
    """解析 xhslink.com 短链接，返回最终 URL。"""
    if "xhslink.com" not in url:
        return url
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(url)
    req.add_header("User-Agent", UA)
    try:
        resp = urllib.request.urlopen(req, timeout=10, context=ctx)
        return resp.url
    except Exception:
        # 尝试不跟随重定向
        try:
            resp = urllib.request.urlopen(req, timeout=10, context=ctx)
            return resp.url
        except:
            return url


def extract_note_id(url):
    """从 URL 中提取帖子 ID（24 位十六进制）。"""
    # 尝试从各种 URL 格式中提取
    patterns = [
        r'/explore/([a-f0-9]{24})',
        r'/discovery/item/([a-f0-9]{24})',
        r'/search_result/([a-f0-9]{24})',
        r'/notes/([a-f0-9]{24})',
        r'/note/([a-f0-9]{24})',
        r'([a-f0-9]{24})',
    ]
    for p in patterns:
        m = re.search(p, url)
        if m:
            return m.group(1)
    return None


def fetch_note(url, cookie_str):
    """获取帖子页面并解析 __INITIAL_STATE__。"""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    req = urllib.request.Request(url)
    req.add_header("Cookie", cookie_str)
    req.add_header("User-Agent", UA)
    req.add_header("Referer", "https://www.xiaohongshu.com/")
    req.add_header("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8")

    resp = urllib.request.urlopen(req, timeout=15, context=ctx)
    final_url = resp.url
    html = resp.read().decode("utf-8", errors="ignore")

    # 检查是否被重定向到登录/错误页
    if "explore" not in final_url and "discovery" not in final_url and "note" not in final_url:
        print(f"ERROR:COOKIES_EXPIRED redirected to {final_url}", file=sys.stderr)
        sys.exit(1)

    # 解析 __INITIAL_STATE__
    m = re.search(r'window\.__INITIAL_STATE__\s*=\s*(\{.+?\})\s*</script>', html, re.DOTALL)
    if not m:
        # 可能页面结构变化，尝试另一个模式
        m = re.search(r'window\.__INITIAL_STATE__\s*=\s*(\{.+?\})\s*;?\s*$', html, re.DOTALL | re.MULTILINE)
    if not m:
        print("ERROR:PARSE_FAILED cannot find __INITIAL_STATE__", file=sys.stderr)
        sys.exit(1)

    raw = m.group(1).replace("undefined", "null")
    data = json.loads(raw)
    return data


def extract_note_data(data, note_id):
    """从 __INITIAL_STATE__ 中提取帖子数据。"""
    note_map = data.get("note", {}).get("noteDetailMap", {})

    # 找到对应帖子的 key
    note_detail = None
    if note_id in note_map:
        note_detail = note_map[note_id]
    else:
        for key, val in note_map.items():
            note_detail = val
            break

    if not note_detail:
        print("ERROR:NOTE_NOT_FOUND", file=sys.stderr)
        sys.exit(1)

    note = note_detail.get("note", {})
    if not note:
        print("ERROR:NOTE_NOT_FOUND empty note data", file=sys.stderr)
        sys.exit(1)

    return note


def format_markdown(note, note_id, url):
    """将帖子数据格式化为 Markdown。"""
    title = note.get("title", "") or note.get("display_title", "")
    desc = note.get("desc", "")
    user = note.get("user", {})
    nickname = user.get("nickname", "未知")
    interact = note.get("interactInfo", {})
    
    # 日期
    ts = note.get("time", 0)
    if isinstance(ts, (int, float)) and ts > 0:
        date_str = datetime.fromtimestamp(ts / 1000).strftime("%Y-%m-%d")
    else:
        date_str = datetime.now().strftime("%Y-%m-%d")

    # 图片
    image_list = note.get("imageList", [])
    images_md = ""
    for i, img in enumerate(image_list):
        img_url = img.get("urlDefault", img.get("url", ""))
        if img_url:
            # 确保有协议
            if img_url.startswith("//"):
                img_url = "https:" + img_url
            images_md += f"\n![图{i+1}]({img_url})"

    # 标签
    tag_list = note.get("tagList", [])
    tags = ", ".join(t.get("name", "") for t in tag_list if t.get("name"))
    # 也从 desc 中提取 #xxx# 格式的标签
    desc_tags = re.findall(r'#([^#\s]+(?:话题)?)#', desc)
    if desc_tags and not tags:
        tags = ", ".join(desc_tags)

    # 互动数据
    liked = interact.get("likedCount", "0")
    collected = interact.get("collectedCount", "0")
    comment = interact.get("commentCount", "0")

    # 清理 desc 中的话题标记
    clean_desc = re.sub(r'#([^#\s]+)#', r'', desc).strip()
    clean_desc = re.sub(r'\n{3,}', '\n\n', clean_desc)

    # 组装 Markdown
    lines = []
    if title:
        lines.append(f"# {title}\n")
    if clean_desc:
        lines.append(clean_desc)
    if images_md:
        lines.append(images_md)

    lines.append(f"\n---")
    lines.append(f"- 作者: {nickname}")
    lines.append(f"- 链接: {url}")
    lines.append(f"- 日期: {date_str}")
    lines.append(f"- 互动: {liked}赞 / {collected}收藏 / {comment}评论")
    if tags:
        lines.append(f"- 标签: {tags}")

    short_title = (title or clean_desc[:20]).replace("/", "-").replace("\n", " ")[:30].strip()
    filename = f"{date_str} {short_title}.md"

    return "\n".join(lines), filename, date_str


def save_cookies_from_string(content):
    """用户直接粘贴 cookie 字符串时保存。"""
    # 尝试解析为 JSON 数组（标准格式）
    try:
        data = json.loads(content)
        if isinstance(data, list):
            with open(COOKIES_PATH, "w") as f:
                json.dump(data, f)
            return True
    except:
        pass
    # 当作原始 cookie 字符串
    if "=" in content:
        cookies = []
        for part in content.split("; "):
            if "=" in part:
                name, _, value = part.partition("=")
                cookies.append({
                    "name": name.strip(),
                    "value": value.strip(),
                    "domain": ".xiaohongshu.com",
                    "path": "/"
                })
        if cookies:
            with open(COOKIES_PATH, "w") as f:
                json.dump(cookies, f)
            return True
    return False


def main():
    if len(sys.argv) < 2:
        print("用法: python3 xhs_fetch.py <小红书链接> [输出目录]", file=sys.stderr)
        print("  或: python3 xhs_fetch.py --save-cookies <cookie内容>", file=sys.stderr)
        sys.exit(1)

    # 保存 cookies 模式
    if sys.argv[1] == "--save-cookies":
        content = sys.argv[2] if len(sys.argv) > 2 else ""
        if save_cookies_from_string(content):
            print(f"Cookies 已保存到 {COOKIES_PATH}")
        else:
            print("ERROR: 无法解析 cookies 内容", file=sys.stderr)
            sys.exit(1)
        return

    url = sys.argv[1]
    output_dir = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_OUTPUT_DIR

    # 解析短链接
    url = resolve_short_url(url)

    # 提取帖子 ID
    note_id = extract_note_id(url)
    if not note_id:
        print("ERROR: 无法从链接中提取帖子 ID", file=sys.stderr)
        sys.exit(1)

    # 加载 cookies
    cookie_str = load_cookies()

    # 构建标准 URL
    if "explore" not in url and "discovery" not in url:
        url = f"https://www.xiaohongshu.com/explore/{note_id}"

    # 获取数据
    data = fetch_note(url, cookie_str)
    note = extract_note_data(data, note_id)

    # 格式化
    md_content, filename, _ = format_markdown(note, note_id, url)

    # 保存
    os.makedirs(output_dir, exist_ok=True)
    filepath = os.path.join(output_dir, filename)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(md_content)

    print(f"OK:{filepath}")
    print(f"TITLE:{note.get('title', '无标题')}")
    print(f"AUTHOR:{note.get('user', {}).get('nickname', '未知')}")


if __name__ == "__main__":
    main()
