#!/usr/bin/env python3
"""
抓取知乎内容（专栏文章、问答回答、收藏夹），保存为 Markdown。
用法:
  python3 zhihu_fetch.py <知乎链接> [输出目录] [--download-images]
  python3 zhihu_fetch.py --collection <收藏夹ID或链接> [输出目录] [--download-images]
"""
import json
import os
import re
import sys
import time
import urllib.request
import urllib.parse
import urllib.error
import ssl
from datetime import datetime
from html.parser import HTMLParser


COOKIES_PATH = os.path.expanduser("~/cookies-zhihu.json")
DEFAULT_OUTPUT_DIR = os.path.expanduser("~/zhihu-notes")
SYNC_RECORD_PATH = os.path.expanduser("~/zhihu-notes/.sync-record.json")
UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"

# SSL context that doesn't verify certs (for some environments)
SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE


def load_cookies():
    """Load cookies, return cookie string or None."""
    if not os.path.exists(COOKIES_PATH):
        return None
    try:
        with open(COOKIES_PATH) as f:
            cookies = json.load(f)
        if isinstance(cookies, str):
            return cookies
        if isinstance(cookies, list):
            return "; ".join(f"{c['name']}={c['value']}" for c in cookies)
        return None
    except Exception:
        return None


def fetch_url(url, cookie_str=None):
    """Fetch URL content, return (html, final_url)."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    if cookie_str:
        req.add_header("Cookie", cookie_str)
    try:
        resp = urllib.request.urlopen(req, context=SSL_CTX, timeout=30)
        return resp.read().decode("utf-8", errors="replace"), resp.url
    except urllib.error.HTTPError as e:
        if e.code == 404:
            print("ERROR:ARTICLE_NOT_FOUND", file=sys.stderr)
            sys.exit(1)
        raise


def resolve_redirect(url):
    """Follow short URL redirects."""
    if "xhslink.com" in url or "link.zhihu.com" in url:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            resp = urllib.request.urlopen(req, context=SSL_CTX, timeout=15)
            return resp.url
        except Exception:
            pass
    return url


class HTMLToMarkdown(HTMLParser):
    """Simple HTML to Markdown converter."""

    def __init__(self):
        super().__init__()
        self.result = []
        self.tag_stack = []
        self.list_depth = 0
        self.in_pre = False
        self.in_code = False
        self.skip = False

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        self.tag_stack.append(tag)

        if tag in ("script", "style", "noscript"):
            self.skip = True
            return
        if tag == "h1":
            self.result.append("\n# ")
        elif tag == "h2":
            self.result.append("\n## ")
        elif tag == "h3":
            self.result.append("\n### ")
        elif tag == "h4":
            self.result.append("\n#### ")
        elif tag == "p":
            self.result.append("\n\n")
        elif tag == "br":
            self.result.append("\n")
        elif tag == "strong" or tag == "b":
            self.result.append("**")
        elif tag == "em" or tag == "i":
            self.result.append("*")
        elif tag == "blockquote":
            self.result.append("\n> ")
        elif tag == "code":
            self.in_code = True
            self.result.append("`")
        elif tag == "pre":
            self.in_pre = True
            self.result.append("\n```\n")
        elif tag == "img":
            src = attrs_dict.get("data-original") or attrs_dict.get("data-actualsrc") or attrs_dict.get("src", "")
            alt = attrs_dict.get("alt", "")
            if src:
                self.result.append(f"\n![{alt}]({src})\n")
        elif tag == "a":
            self.result.append("[")
        elif tag == "li":
            indent = "  " * self.list_depth
            self.result.append(f"\n{indent}- ")
        elif tag in ("ul", "ol"):
            self.list_depth += 1
        elif tag == "hr":
            self.result.append("\n---\n")
        elif tag == "figure":
            pass
        elif tag == "figcaption":
            self.result.append("\n")

    def handle_endtag(self, tag):
        if self.tag_stack and self.tag_stack[-1] == tag:
            self.tag_stack.pop()

        if tag in ("script", "style", "noscript"):
            self.skip = False
            return
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.result.append("\n")
        elif tag == "strong" or tag == "b":
            self.result.append("**")
        elif tag == "em" or tag == "i":
            self.result.append("*")
        elif tag == "code":
            self.in_code = False
            self.result.append("`")
        elif tag == "pre":
            self.in_pre = False
            self.result.append("\n```\n")
        elif tag == "a":
            self.result.append("]")
        elif tag in ("ul", "ol"):
            self.list_depth = max(0, self.list_depth - 1)

    def handle_data(self, data):
        if self.skip:
            return
        self.result.append(data)

    def handle_entityref(self, name):
        entities = {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "nbsp": " "}
        self.result.append(entities.get(name, f"&{name};"))

    def get_markdown(self):
        text = "".join(self.result)
        # Clean up excessive newlines
        text = re.sub(r'\n{3,}', '\n\n', text)
        return text.strip()


def html_to_markdown(html):
    """Convert HTML fragment to Markdown."""
    parser = HTMLToMarkdown()
    parser.feed(html)
    return parser.get_markdown()


def extract_json_from_html(html, key="initialData"):
    """Extract embedded JSON from HTML page."""
    # Try initialData
    patterns = [
        r'<script\s+id="js-initialData"[^>]*>(.*?)</script>',
        r'window\.__INITIAL_STATE__\s*=\s*({.*?});',
        r'"initialData"\s*:\s*({.*?})\s*[,;]',
    ]
    for pattern in patterns:
        m = re.search(pattern, html, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(1))
            except json.JSONDecodeError:
                continue
    return None


def parse_zhuanlan_article(html, url):
    """Parse a zhuanlan (column) article."""
    data = extract_json_from_html(html)
    if data:
        try:
            article = data.get("initialState", {}).get("entities", {}).get("articles", {})
            if article:
                art = list(article.values())[0]
                title = art.get("title", "Untitled")
                content = art.get("content", "")
                author = art.get("author", {}).get("name", "")
                created = art.get("created", 0)
                voteup = art.get("voteupCount", 0)
                date_str = datetime.fromtimestamp(created).strftime("%Y-%m-%d") if created else ""
                return {
                    "title": title,
                    "content_html": content,
                    "author": author,
                    "date": date_str,
                    "url": url,
                    "type": "专栏文章",
                    "voteup": voteup,
                }
        except Exception:
            pass

    # Fallback: parse HTML directly
    title_m = re.search(r'<h1[^>]*class="Post-Title"[^>]*>(.*?)</h1>', html, re.DOTALL)
    title = title_m.group(1).strip() if title_m else "Untitled"

    content_m = re.search(r'<div[^>]*class="Post-RichTextContainer[^"]*"[^>]*>(.*?)</div>\s*(?:<div|<button|$)', html, re.DOTALL)
    if not content_m:
        content_m = re.search(r'<div[^>]*class="RichText[^"]*"[^>]*>(.*?)</div>', html, re.DOTALL)
    content_html = content_m.group(1) if content_m else ""

    author_m = re.search(r'<meta\s+name="author"\s+content="([^"]*)"', html)
    author = author_m.group(1) if author_m else ""

    date_m = re.search(r'<time[^>]*datetime="([^"]*)"', html)
    date_str = date_m.group(1)[:10] if date_m else ""

    return {
        "title": title, "content_html": content_html, "author": author,
        "date": date_str, "url": url, "type": "专栏文章", "voteup": 0,
    }


def parse_answer(html, url):
    """Parse a question answer."""
    data = extract_json_from_html(html)
    if data:
        try:
            answers = data.get("initialState", {}).get("entities", {}).get("answers", {})
            if answers:
                ans = list(answers.values())[0]
                title = ans.get("question", {}).get("title", "Untitled") if isinstance(ans.get("question"), dict) else "Untitled"
                content = ans.get("content", "")
                author = ans.get("author", {}).get("name", "")
                created = ans.get("createdTime", 0)
                voteup = ans.get("voteupCount", 0)
                date_str = datetime.fromtimestamp(created).strftime("%Y-%m-%d") if created else ""
                return {
                    "title": title, "content_html": content, "author": author,
                    "date": date_str, "url": url, "type": "问答回答", "voteup": voteup,
                }
        except Exception:
            pass

    # Fallback
    title_m = re.search(r'<h1[^>]*class="QuestionHeader-title"[^>]*>(.*?)</h1>', html, re.DOTALL)
    title = re.sub(r'<[^>]+>', '', title_m.group(1)).strip() if title_m else "Untitled"

    content_m = re.search(r'<div[^>]*class="RichContent-inner[^"]*"[^>]*>(.*?)</div>', html, re.DOTALL)
    content_html = content_m.group(1) if content_m else ""

    author_m = re.search(r'<meta\s+name="author"\s+content="([^"]*)"', html)
    author = author_m.group(1) if author_m else ""

    return {
        "title": title, "content_html": content_html, "author": author,
        "date": "", "url": url, "type": "问答回答", "voteup": 0,
    }


def fetch_collection_page(collection_id, offset=0, cookie_str=None):
    """Fetch one page of a collection via API."""
    api_url = f"https://www.zhihu.com/api/v4/collections/{collection_id}/items?offset={offset}&limit=20"
    req = urllib.request.Request(api_url, headers={"User-Agent": UA})
    if cookie_str:
        req.add_header("Cookie", cookie_str)
    req.add_header("Accept", "application/json")
    try:
        resp = urllib.request.urlopen(req, context=SSL_CTX, timeout=30)
        return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 401:
            print("ERROR:COOKIES_EXPIRED", file=sys.stderr)
            sys.exit(1)
        return None


def fetch_collection_items(collection_id, cookie_str=None):
    """Fetch all items from a collection, yielding (url, type) tuples."""
    offset = 0
    while True:
        data = fetch_collection_page(collection_id, offset, cookie_str)
        if not data or not data.get("data"):
            break
        for item in data["data"]:
            content = item.get("content", {})
            ctype = content.get("type", "")
            if ctype == "answer":
                qid = content.get("question", {}).get("id", "")
                aid = content.get("id", "")
                if qid and aid:
                    yield f"https://www.zhihu.com/question/{qid}/answer/{aid}", "answer"
            elif ctype == "article":
                aid = content.get("id", "")
                if aid:
                    yield f"https://zhuanlan.zhihu.com/p/{aid}", "article"
        if data.get("paging", {}).get("is_end", True):
            break
        offset += 20
        time.sleep(1.5)


def download_image(url, save_dir):
    """Download image to local path, return local path."""
    if not url or url.startswith("data:"):
        return url
    try:
        os.makedirs(save_dir, exist_ok=True)
        ext = os.path.splitext(urllib.parse.urlparse(url).path)[1] or ".jpg"
        if ext not in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg"):
            ext = ".jpg"
        fname = hashlib.md5(url.encode()).hexdigest()[:12] + ext
        fpath = os.path.join(save_dir, fname)
        if not os.path.exists(fpath):
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, context=SSL_CTX, timeout=30) as resp:
                with open(fpath, "wb") as f:
                    f.write(resp.read())
        return fpath
    except Exception:
        return url


def load_sync_record():
    """Load sync record (set of already fetched URLs)."""
    if os.path.exists(SYNC_RECORD_PATH):
        try:
            with open(SYNC_RECORD_PATH) as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_sync_record(record):
    """Save sync record."""
    os.makedirs(os.path.dirname(SYNC_RECORD_PATH), exist_ok=True)
    with open(SYNC_RECORD_PATH, "w") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)


def save_article(article, output_dir, download_images=False):
    """Save article to markdown file."""
    os.makedirs(output_dir, exist_ok=True)

    md_content = html_to_markdown(article["content_html"])

    if download_images:
        img_dir = os.path.join(output_dir, "images")
        import hashlib
        def replace_img(match):
            alt, url = match.group(1), match.group(2)
            local = download_image(url, img_dir)
            return f"![{alt}]({local})"
        md_content = re.sub(r'!\[([^\]]*)\]\(([^)]+)\)', replace_img, md_content)

    # Build filename
    date_prefix = article.get("date", datetime.now().strftime("%Y-%m-%d"))
    safe_title = re.sub(r'[\\/:*?"<>|]', '', article["title"])[:60].strip()
    if not safe_title:
        safe_title = "untitled"
    filename = f"{date_prefix} {safe_title}.md"
    filepath = os.path.join(output_dir, filename)

    # Build full markdown
    meta = []
    if article.get("author"):
        meta.append(f"- 作者: {article['author']}")
    meta.append(f"- 链接: {article['url']}")
    meta.append(f"- 日期: {date_prefix}")
    if article.get("type"):
        meta.append(f"- 类型: {article['type']}")
    if article.get("voteup"):
        meta.append(f"- 赞同数: {article['voteup']}")

    full_md = f"# {article['title']}\n\n{md_content}\n\n---\n" + "\n".join(meta) + "\n"

    with open(filepath, "w", encoding="utf-8") as f:
        f.write(full_md)

    print(f"SAVED:{filepath}")
    return filepath


def fetch_single(url, output_dir, download_images=False, cookie_str=None):
    """Fetch and save a single article/answer."""
    url = resolve_redirect(url)
    html, final_url = fetch_url(url, cookie_str)

    if "zhuanlan.zhihu.com" in final_url:
        article = parse_zhuanlan_article(html, final_url)
    elif "zhihu.com/question/" in final_url:
        article = parse_answer(html, final_url)
    elif "zhihu.com" in final_url:
        # Try as article first
        article = parse_zhuanlan_article(html, final_url)
    else:
        print("ERROR:UNSUPPORTED_URL", file=sys.stderr)
        sys.exit(1)

    if not article.get("content_html"):
        print("ERROR:PARSE_FAILED", file=sys.stderr)
        sys.exit(1)

    return save_article(article, output_dir, download_images)


def fetch_collection(collection_input, output_dir, download_images=False):
    """Fetch all items in a collection."""
    # Extract collection ID
    m = re.search(r'collections/(\d+)', collection_input)
    if m:
        collection_id = m.group(1)
    elif collection_input.isdigit():
        collection_id = collection_input
    else:
        print("ERROR:INVALID_COLLECTION_ID", file=sys.stderr)
        sys.exit(1)

    cookie_str = load_cookies()
    if not cookie_str:
        print("ERROR:NO_COOKIES", file=sys.stderr)
        sys.exit(1)

    sync_record = load_sync_record()
    fetched = 0
    skipped = 0

    for item_url, item_type in fetch_collection_items(collection_id, cookie_str):
        if item_url in sync_record.get("fetched", {}):
            skipped += 1
            continue
        try:
            fetch_single(item_url, output_dir, download_images, cookie_str)
            sync_record.setdefault("fetched", {})[item_url] = datetime.now().isoformat()
            save_sync_record(sync_record)
            fetched += 1
            time.sleep(1.5)
        except Exception as e:
            print(f"WARN: Failed to fetch {item_url}: {e}", file=sys.stderr)
            time.sleep(2)

    print(f"COLLECTION_DONE:fetched={fetched},skipped={skipped}")


def main():
    args = sys.argv[1:]
    if not args:
        print("Usage: zhihu_fetch.py <url> | --collection <id|url> [output_dir] [--download-images]", file=sys.stderr)
        sys.exit(1)

    download_images = "--download-images" in args
    args = [a for a in args if not a.startswith("--")]

    collection_id = None
    url = None
    output_dir = DEFAULT_OUTPUT_DIR

    # Parse --collection
    clean_args = sys.argv[1:]
    if "--collection" in clean_args:
        idx = clean_args.index("--collection")
        if idx + 1 < len(clean_args):
            collection_id = clean_args[idx + 1]
        remaining = [a for i, a in enumerate(clean_args) if i not in (idx, idx + 1) and not a.startswith("--")]
        if remaining:
            output_dir = remaining[0]
    elif args:
        url = args[0]
        if len(args) > 1:
            output_dir = args[1]

    output_dir = os.path.expanduser(output_dir)

    if collection_id:
        fetch_collection(collection_id, output_dir, download_images)
    elif url:
        cookie_str = load_cookies()  # Optional for public content
        fetch_single(url, output_dir, download_images, cookie_str)
    else:
        print("ERROR: No URL or --collection provided", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
