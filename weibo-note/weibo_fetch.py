#!/usr/bin/env python3
"""
抓取微博帖子内容，提取文字和图片，保存为 Markdown。
用法: python3 weibo_fetch.py <微博链接> [输出目录]
依赖: m.weibo.cn cookies
"""
import json
import os
import re
import sys
import urllib.request
import urllib.parse
import ssl
from datetime import datetime


COOKIES_PATH = os.path.expanduser("~/cookies-weibo.json")
DEFAULT_OUTPUT_DIR = os.path.expanduser("~/weibo-notes")
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1"


def create_ssl_ctx():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def load_cookies():
    """加载 cookies，返回 cookie 字符串。"""
    if not os.path.exists(COOKIES_PATH):
        print("ERROR:NO_COOKIES", file=sys.stderr)
        sys.exit(1)
    with open(COOKIES_PATH) as f:
        cookies = json.load(f)
    if isinstance(cookies, str):
        return cookies
    return "; ".join(f"{c['name']}={c['value']}" for c in cookies)


def resolve_short_url(url):
    """解析短链接（t.cn 等），返回最终 URL。"""
    if "t.cn" not in url:
        return url
    ctx = create_ssl_ctx()
    req = urllib.request.Request(url)
    req.add_header("User-Agent", UA)
    try:
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None
        opener = urllib.request.build_opener(NoRedirect, urllib.request.HTTPSHandler(context=ctx))
        opener.open(req, timeout=10)
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308):
            return e.headers.get("Location", url)
    except Exception:
        pass
    return url


def extract_weibo_id(url):
    """从 URL 中提取微博 ID。"""
    m = re.search(r'(?:status|detail)/(\d+)', url)
    if m:
        return m.group(1)
    # weibo.com/uid/PAGEID
    m = re.search(r'weibo\.com/\d+/([A-Za-z0-9]+)', url)
    if m:
        return m.group(1)
    m = re.search(r'(\d{10,})', url)
    if m:
        return m.group(1)
    return None


def base62_decode(s):
    """Base62 解码。"""
    alphabet = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    num = 0
    for c in s:
        num = num * 62 + alphabet.index(c)
    return str(num)


def fetch_page(url, cookie_str):
    """获取 m.weibo.cn 页面 HTML。"""
    ctx = create_ssl_ctx()
    req = urllib.request.Request(url)
    req.add_header("User-Agent", UA)
    req.add_header("Cookie", cookie_str)
    req.add_header("Referer", "https://m.weibo.cn/")

    try:
        resp = urllib.request.urlopen(req, timeout=15, context=ctx)
        raw = resp.read()
    except Exception as e:
        print(f"ERROR:FETCH_FAILED {e}", file=sys.stderr)
        sys.exit(1)

    for enc in ("utf-8", "gbk", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def fetch_api(weibo_id, cookie_str):
    """调用 m.weibo.cn JSON API。"""
    ctx = create_ssl_ctx()
    url = f"https://m.weibo.cn/statuses/show?id={weibo_id}"
    req = urllib.request.Request(url)
    req.add_header("User-Agent", UA)
    req.add_header("Accept", "application/json, text/plain, */*")
    req.add_header("Cookie", cookie_str)
    req.add_header("Referer", "https://m.weibo.cn/")

    try:
        resp = urllib.request.urlopen(req, timeout=15, context=ctx)
        raw = resp.read()
        for enc in ("utf-8", "gbk", "gb18030", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except (UnicodeDecodeError, LookupError):
                continue
        else:
            text = raw.decode("utf-8", errors="replace")
        data = json.loads(text)
    except Exception as e:
        return None

    if data.get("ok") != 1:
        return None

    return data.get("data", {})


def parse_page_data(html):
    """从 m.weibo.cn 页面 HTML 中提取 render_data。"""
    m = re.search(r'var\s+\$render_data\s*=\s*\[([^\]]+)\]\s*', html)
    if m:
        raw = m.group(1)
        raw = raw.replace("\\/", "/")
        try:
            return json.loads(raw)
        except:
            pass
    return None


def format_text(text):
    """清理微博文本中的 HTML 标签。"""
    text = re.sub(r'<a\s+[^>]*href="[^"]*"\s*[^>]*>(.*?)</a>', r'\1', text)
    text = text.replace("<br/>", "\n").replace("<br>", "\n")
    text = re.sub(r'<[^>]+>', '', text)
    text = text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return text.strip()


def build_markdown(status, url):
    """将微博数据格式化为 Markdown。"""
    user = status.get("user", {})
    nickname = user.get("screen_name", "未知")

    text = status.get("text", "")
    clean_text = format_text(text)

    created_at = status.get("created_at", "")
    try:
        dt = datetime.strptime(created_at, "%a %b %d %H:%M:%S %z %Y")
        date_str = dt.strftime("%Y-%m-%d %H:%M")
        date_file = dt.strftime("%Y-%m-%d")
    except:
        date_str = created_at
        date_file = datetime.now().strftime("%Y-%m-%d")

    reposts = status.get("reposts_count", 0)
    comments = status.get("comments_count", 0)
    attitudes = status.get("attitudes_count", 0)

    source = re.sub(r'<[^>]+>', '', status.get("source", "")).strip()

    # 图片
    pics = status.get("pics", [])
    images_md = ""
    for i, pic in enumerate(pics):
        img_url = pic.get("large", {}).get("url") or pic.get("url", "")
        if img_url:
            images_md += f"\n![图{i+1}]({img_url})"

    # 转发
    retweeted = status.get("retweeted_status")
    retweet_md = ""
    if retweeted:
        rt_user = retweeted.get("user", {})
        rt_nick = rt_user.get("screen_name", "未知")
        rt_text = format_text(retweeted.get("text", ""))
        rt_pics = retweeted.get("pics", [])
        rt_imgs = ""
        for i, pic in enumerate(rt_pics):
            img_url = pic.get("large", {}).get("url") or pic.get("url", "")
            if img_url:
                rt_imgs += f"\n![图{i+1}]({img_url})"

        retweet_md = f"\n\n> **转发 @{rt_nick} 的微博：**\n> \n"
        for line in rt_text.split("\n"):
            retweet_md += f"> {line}\n"
        if rt_imgs:
            retweet_md += f"> \n{rt_imgs}"

    lines = [f"# @{nickname} 的微博\n"]
    lines.append(clean_text)
    if images_md:
        lines.append(images_md)
    if retweet_md:
        lines.append(retweet_md)

    lines.append(f"\n---")
    lines.append(f"- 作者: @{nickname}")
    lines.append(f"- 链接: {url}")
    lines.append(f"- 日期: {date_str}")
    lines.append(f"- 互动: {reposts}转发 / {comments}评论 / {attitudes}点赞")
    if source:
        lines.append(f"- 来源: {source}")

    short_text = clean_text[:20].replace("\n", " ").replace("/", "-").strip()
    filename = f"{date_file} {nickname}_{short_text}.md"

    return "\n".join(lines), filename


def save_cookies(content):
    """保存 cookies。"""
    try:
        data = json.loads(content)
        if isinstance(data, list):
            with open(COOKIES_PATH, "w") as f:
                json.dump(data, f)
            return True
    except:
        pass
    if "=" in content:
        cookies = []
        for part in content.split("; "):
            if "=" in part:
                name, _, value = part.partition("=")
                cookies.append({"name": name.strip(), "value": value.strip(),
                                "domain": ".weibo.cn", "path": "/"})
        if cookies:
            with open(COOKIES_PATH, "w") as f:
                json.dump(cookies, f)
            return True
    return False


def main():
    if len(sys.argv) < 2:
        print("用法: python3 weibo_fetch.py <微博链接> [输出目录]", file=sys.stderr)
        print("  或: python3 weibo_fetch.py --save-cookies <cookie内容>", file=sys.stderr)
        sys.exit(1)

    if sys.argv[1] == "--save-cookies":
        content = sys.argv[2] if len(sys.argv) > 2 else ""
        if save_cookies(content):
            print(f"Cookies 已保存到 {COOKIES_PATH}")
        else:
            print("ERROR: 无法解析 cookies 内容", file=sys.stderr)
            sys.exit(1)
        return

    url = sys.argv[1]
    output_dir = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_OUTPUT_DIR

    # 解析短链接
    url = resolve_short_url(url)

    # 提取微博 ID
    weibo_id = extract_weibo_id(url)
    if not weibo_id:
        print("ERROR: 无法从链接中提取微博 ID", file=sys.stderr)
        sys.exit(1)

    # 如果是 base62 格式，转为数字 ID
    if any(c.isalpha() for c in weibo_id):
        weibo_id = base62_decode(weibo_id)

    cookie_str = load_cookies()

    # 策略1: 尝试 JSON API
    data = fetch_api(weibo_id, cookie_str)
    status = None

    if data:
        status = data.get("status", data)

    # 策略2: 抓取页面提取 render_data
    if not status:
        page_url = f"https://m.weibo.cn/detail/{weibo_id}"
        html = fetch_page(page_url, cookie_str)

        if "Sina Visitor System" in html or "passport.weibo.cn" in html:
            print("ERROR:COOKIES_EXPIRED", file=sys.stderr)
            sys.exit(1)

        render_data = parse_page_data(html)
        if render_data:
            status = render_data.get("status")

    if not status:
        print("ERROR:WEIBO_NOT_FOUND", file=sys.stderr)
        sys.exit(1)

    md_content, filename = build_markdown(status, url)

    os.makedirs(output_dir, exist_ok=True)
    filepath = os.path.join(output_dir, filename)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(md_content)

    user = status.get("user", {})
    print(f"OK:{filepath}")
    print(f"AUTHOR:@{user.get('screen_name', '未知')}")
    print(f"TEXT:{format_text(status.get('text', ''))[:50]}")


if __name__ == "__main__":
    main()
