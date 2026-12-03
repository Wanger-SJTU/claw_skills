#!/usr/bin/env python3
"""知乎正文 HTML → Markdown（基于 DOM，保排版）。

为什么不能用正则剥标签：
    旧实现 `re.sub(r'<[^>]+>', '', html)` 把结构信息全扔了 ——
    标题、加粗、代码块、引用、列表层级、表格全丢，只剩纯文本，
    而且相邻块被拼成一行（"GPU DirectGPU Direct 是 NVIDIA 开发的…"）。
    2026-12-03 实测：抓回来的文章排版全毁。

本模块用 BeautifulSoup 走 DOM 树，逐节点映射到 Markdown：

    h1..h6        → # .. ######
    strong / b    → **文字**
    em / i        → *文字*
    code          → `文字`
    pre           → ``` 围栏代码块（保留原换行）
    blockquote    → > 引用
    ul/ol/li      → - / 1. 有序列表（保留嵌套层级）
    table         → GFM 表格
    a             → [文字](url)
    img           → ![alt](url)（独立成段，不与正文粘连）
    figure        → 图 + figcaption 作为图注
    hr            → ---
    其余文本      → 原样

同时剔除页面噪声（不属于正文的节点）：
    - 作者头像 / 昵称 / 简介（AuthorInfo-*）
    - 点赞、评论、收藏等操作按钮（Button、RichContent-actions）
    - svg 图标、meta、script、style
    - "N 人赞同了该文章" 这类动态文案

只依赖 bs4（已装）。
"""
import re
import html as html_mod

try:
    from bs4 import BeautifulSoup
    from bs4 import NavigableString
    from bs4 import Tag
except ImportError:  # pragma: no cover
    raise SystemExit('需要 beautifulsoup4：pip install beautifulsoup4')


# ── 噪声节点：class 命中即整棵子树丢弃 ────────────────────────────────
NOISE_CLASS_PATTERNS = [
    r'^AuthorInfo',
    r'^Button',
    r'^RichContent-actions',
    r'^ContentItem-action',
    r'^NumberOfViews',
    r'^VoteButton',
    r'^Profile',
    # ⚠️ 不要用 ^Copyright —— 知乎正文外层 class 是
    #    "RichText ztext CopyrightRichText-richText"，用 ^Copyright 会把整篇正文杀掉。
    #    真正的页脚版权节点 class 形如 Copyright-footer / CopyrightRichText-footer。
    r'^Reward',
    r'^Stock',
    r'^Appreciate',
    r'^Collection',
    r'^Comment',
]
NOISE_TAGS = {'script', 'style', 'noscript', 'svg', 'meta', 'link', 'iframe', 'button', 'form'}

# 正文容器选择器（按优先级）
CONTENT_SELECTORS = [
    'div.RichText.Post-RichText',
    'div.Post-RichText',
    'div.RichContent-inner',
    'div.RichText',
    '.ContentItem-content.RichContent-inner',
    'div[data-zop-article]',
    'article.Post-Main',
    # 想法（pins）：正文容器与专栏/回答不同，
    # 结构是 div.ContentItem.PinItem > div.RichContent-inner > span#content
    'div.ContentItem.PinItem div.RichContent-inner',
]

# "N 人赞同了该文章" 之类的动态文案
DYNAMIC_TEXT_RE = re.compile(
    r'^\s*\d+\s*(?:人|位用户)?\s*(?:赞同了该文章|赞了该文章|赞同了该回答|收藏了该文章|'
    r'评论了该文章|转发了该文章|关注了该作者)\s*$'
)


def _has_noise_class(tag):
    for cls in (tag.get('class') or []):
        for pat in NOISE_CLASS_PATTERNS:
            if re.match(pat, cls):
                return True
    return False


def pick_content(root):
    """从 soup 里挑出真正的正文容器，避开作者栏/操作栏。"""
    soup = root if hasattr(root, 'find_all') else BeautifulSoup(root, 'html.parser')
    # ⚠️ 必须取「最长」匹配，不能用 select_one：
    #    回答页有多条回答，第一条常是「赞同了 xx 的回答」这种短壳（55 字符），
    #    select_one 会选中它 → 转换出空正文（2026-12-03 实测）。
    for sel in CONTENT_SELECTORS:
        nodes = soup.select(sel)
        if not nodes:
            continue
        node = max(nodes, key=lambda t: len(t.get_text(strip=True)))
        text = node.get_text('\n', strip=True)
        # 太短的多半是空壳（知乎正文容器常同时含空 div）
        if len(text) > 50 or node.find('figure'):
            return node
    # 回答页（/question/.../answer/...）：一个页面里有多条回答，
    # querySelector 会取到第一条（常常是"赞同了 xx 的回答"这种短回答）。
    # 必须取正文最长的一条。
    answers = soup.select('.AnswerItem .RichContent-inner')
    if answers:
        best = max(answers, key=lambda t: len(t.get_text(strip=True)))
        if len(best.get_text(strip=True)) > 50:
            return best
    # 兜底：找同时含 figure 和 p 的最长 div
    best, best_len = None, 0
    for t in soup.find_all('div'):
        if t.find('figure') and t.find(['p', 'h2', 'h3', 'li']):
            n = len(t.get_text(strip=True))
            if n > best_len:
                best, best_len = t, n
    if best is not None:
        return best
    # 再兜底：取文本最长的 RichContent-inner
    rcs = soup.select('.RichContent-inner')
    if rcs:
        return max(rcs, key=lambda t: len(t.get_text(strip=True)))
    return soup


# 知乎已删除内容页的标志文案
DELETED_TEXT_PATTERNS = [
    '该内容已被作者删除',
    '该回答已被作者删除',
    '你似乎来到了没有知识存在的荒原',
    '抱歉，该内容已被作者删除',
]


def is_deleted_content(html):
    """判断页面是否为「原文已被作者删除 / 已不存在」。

    这类页面不能拿新内容覆盖本地副本 —— 本地副本是唯一来源。
    """
    if not html:
        return False
    text = BeautifulSoup(html, 'html.parser').get_text(' ', strip=True)
    return any(p in text for p in DELETED_TEXT_PATTERNS)


def extract_pin(html):
    """想法（pins）专用提取。

    pins 的正文在 span#content 里；链接卡（引用另一篇文章/回答的卡片）
    是 PinItem 下的兄弟节点，不在正文容器内 —— 只取正文会丢掉链接卡，
    所以这里单独把它们捡回来。
    """
    soup = BeautifulSoup(html, 'html.parser')
    items = soup.select('div.ContentItem.PinItem, div.PinDetail div.ContentItem')
    if not items:
        items = soup.select('div.PinDetail')
    if not items:
        return None
    item = max(items, key=lambda t: len(t.get_text(strip=True)))

    body_nodes = item.select('div.RichContent-inner') or item.select('span#content')
    body_node = max(body_nodes, key=lambda t: len(t.get_text(strip=True))) if body_nodes else None
    if body_node is None:
        return None
    md = _block(body_node)

    # 链接卡：PinItem 里指向文章/回答/专栏的链接（排除作者主页与头像）。
    # 标题在 a[data-text] 上；a.get_text() 会把「赞同数 · 评论数 · 类型」
    # 也拼进来（"一亿个回答1852 赞同 · 156 评论文章"）—— 用 data-text 取干净标题。
    links = []
    for a in item.select('a[href]'):
        href = a.get('href', '') or ''
        if not href:
            continue
        if '/people/' in href or '/org/' in href:
            continue
        if not re.search(r'/question/|/answer/|zhuanlan|/p/\d+|/pins/', href):
            continue
        if href.startswith('//'):
            href = 'https:' + href
        text = (a.get('data-text') or '').strip()
        if not text:
            title_el = a.select_one('.LinkCard-title')
            text = title_el.get_text(strip=True) if title_el else a.get_text(strip=True)
        text = re.sub(r'\s+', ' ', text).strip()
        if not text:
            continue
        links.append('[%s](%s)' % (text, href))
    if links:
        md = md.rstrip() + '\n\n' + '\n\n'.join(links)
    return md.strip()


def _clean_whitespace(text):
    """折叠空白但保留段落内的单空格；中文之间不插空格。"""
    text = text.replace('\u00a0', ' ').replace('\u200b', '')
    text = re.sub(r'[ \t\r\f\v]+', ' ', text)
    return text


def _escape_md(text):
    """转义会被误读为 Markdown 标记的字符（保守：只转义行首有意义的）。"""
    out = []
    for i, line in enumerate(text.split('\n')):
        if i == 0:
            out.append(line)
            continue
        out.append(line)
    return '\n'.join(out)


def _img_url(img):
    """知乎图片真实地址：data-original 优先，其次 data-thumbnail，最后 src。

    去掉 query（?source=xxx 是防盗链 referer token，不是资源标识），
    并把 URL 里的空格编码掉 —— Markdown 图片语法里裸空格会截断链接。
    """
    for attr in ('data-original', 'data-thumbnail', 'data-actualsrc', 'src'):
        v = img.get(attr)
        if v and not v.startswith('data:'):
            v = v.split('?')[0].split('#')[0].strip()
            if v:
                return v.replace(' ', '%20')
    return ''


def _img_alt(img):
    alt = (img.get('alt') or '').strip()
    if alt and alt not in ('图片', '动图封面', 'image'):
        return alt
    cap = (img.get('data-caption') or '').strip()
    if cap:
        return cap
    # 没有 alt 也没有 caption：用中性文案。
    # 不要退到文件名 —— 知乎图名是 v2-<hash> 这种无意义串，比"图片"更糟。
    return '图片'


def _is_math_node(tag):
    """是不是知乎的公式节点（ztext-math / MathJax 容器）。"""
    if not isinstance(tag, Tag):
        return False
    for cls in (tag.get('class') or []):
        if 'ztext-math' in cls or 'MathJax' in cls:
            return True
    return 'data-tex' in (tag.attrs or {})


def _math_to_md(tag):
    """公式节点 → $...$（display 级用 $$...$$）。"""
    tex = (tag.get('data-tex') or '').strip()
    if not tex:
        return ''
    tex = html_mod.unescape(tex)
    # 行内公式里已经带 $ 的，去掉外层多余的
    tex = re.sub(r'^\$+\s*', '', tex)
    tex = re.sub(r'\s*\$+$', '', tex)
    if not tex:
        return ''
    # display 公式：明显含关系式或较长
    is_display = (r'\le' in tex or r'\ge' in tex or r'\sum' in tex or
                  r'\int' in tex or r'\frac' in tex or len(tex) > 60)
    return ('$$%s$$' if is_display else '$%s$') % tex


def _inline(node):
    """把节点转成行内 Markdown。"""
    out = []
    for child in node.children:
        if isinstance(child, NavigableString):
            s = str(child)
            if s.strip():
                out.append(_clean_whitespace(s))
            continue
        if not isinstance(child, Tag):
            continue
        name = child.name.lower()
        if name in NOISE_TAGS or _has_noise_class(child):
            continue
        if name in ('br',):
            out.append('\n')
        elif _is_math_node(child):
            # 知乎公式：<span class="ztext-math" data-tex="\max(T_{comm}, ...)">
            #   内部还嵌着一份 MathJax 渲染出的 SVG 副本，
            #   两者都取会输出成 "TcommT_{comm}"（公式重复）。
            #   只取 data-tex，丢弃内部渲染副本。
            out.append(_math_to_md(child))
        elif name in ('strong', 'b'):
            inner = _inline(child).strip()
            if inner:
                out.append('**%s**' % inner)
        elif name in ('em', 'i'):
            inner = _inline(child).strip()
            if inner:
                out.append('*%s*' % inner)
        elif name == 'code':
            inner = child.get_text()
            if inner.strip():
                out.append('`%s`' % inner.replace('`', "'"))
        elif name == 'a':
            href = (child.get('href') or '').strip()
            inner = _inline(child).strip()
            if not inner:
                continue
            if href.startswith('//'):
                href = 'https:' + href
            if href and not href.startswith(('#', 'javascript:')):
                out.append('[%s](%s)' % (inner, href))
            else:
                out.append(inner)
        elif name == 'img':
            url = _img_url(child)
            if url:
                out.append('![%s](%s)' % (_img_alt(child), url))
        elif name == 'figure':
            out.append(_block(child))
        else:
            out.append(_inline(child))
    return ''.join(out)


def _block(node, depth=0):
    """把块级节点转成 Markdown（返回可能含多行的字符串）。"""
    parts = []
    for child in node.children:
        if isinstance(child, NavigableString):
            s = str(child)
            if s.strip():
                parts.append(_clean_whitespace(s))
            continue
        if not isinstance(child, Tag):
            continue
        name = child.name.lower()
        if name in NOISE_TAGS or _has_noise_class(child):
            continue
        if _is_math_node(child):
            parts.append(_math_to_md(child))
            continue

        if name in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
            level = int(name[1])
            txt = _inline(child).strip()
            # 知乎小标题本身带 <b>，会变成 "## **文字**" —— 标题已足够强调，去掉冗余加粗
            txt = re.sub(r'^\*\*(.+)\*\*$', r'\1', txt)
            if txt:
                parts.append('\n\n' + '#' * level + ' ' + txt + '\n\n')
        elif name == 'p':
            txt = _inline(child).strip()
            if txt:
                parts.append('\n\n' + txt + '\n\n')
        elif name == 'pre':
            code = child.get_text()
            if code.strip():
                parts.append('\n\n```\n' + code.rstrip('\n') + '\n```\n\n')
        elif name == 'blockquote':
            inner = _block(child, depth + 1).strip()
            if inner:
                quoted = '\n'.join(('> ' + ln).rstrip() for ln in inner.split('\n'))
                parts.append('\n\n' + quoted + '\n\n')
        elif name == 'ul' or name == 'ol':
            ordered = (name == 'ol')
            items = []
            for i, li in enumerate(child.find_all('li', recursive=False), 1):
                li_html = _block(li, depth + 1).strip()
                li_inline = _inline(li).strip()
                body = li_inline if li_inline else li_html
                if not body:
                    continue
                marker = ('%d. ' % i) if ordered else '- '
                body = body.replace('\n', '\n' + ' ' * len(marker))
                items.append(marker + body)
            if items:
                parts.append('\n\n' + '\n'.join(items) + '\n\n')
        elif name == 'table':
            tbl = _table_to_md(child)
            if tbl:
                parts.append('\n\n' + tbl + '\n\n')
        elif name == 'hr':
            parts.append('\n\n---\n\n')
        elif name == 'figure':
            inner = _figure_to_md(child)
            if inner:
                parts.append('\n\n' + inner + '\n\n')
        elif name == 'img':
            url = _img_url(child)
            if url:
                parts.append('\n\n![%s](%s)\n\n' % (_img_alt(child), url))
        else:
            # div / span / section 等容器：递归，但若只包一层文本直接取 inline
            has_block = any(
                (c.name or '').lower() in
                ('p', 'div', 'ul', 'ol', 'li', 'table', 'figure', 'pre',
                 'blockquote', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'img', 'hr')
                for c in child.find_all(True)
            )
            if has_block:
                parts.append(_block(child, depth))
            else:
                txt = _inline(child).strip()
                if txt:
                    parts.append('\n\n' + txt + '\n\n')
    return ''.join(parts)


def _figure_to_md(fig):
    """figure → 图片 + 图注。"""
    img = fig.find('img')
    if img is None:
        return ''
    url = _img_url(img)
    if not url:
        return ''
    alt = _img_alt(img)
    cap = fig.find('figcaption')
    caption = cap.get_text().strip() if cap else ''
    if not caption:
        caption = (img.get('data-caption') or '').strip()
    md = '![%s](%s)' % (alt, url)
    if caption:
        md += '\n\n> %s' % caption
    return md


def _table_to_md(table):
    """HTML table → GFM 表格。"""
    rows = []
    for tr in table.find_all('tr'):
        cells = tr.find_all(['th', 'td'])
        if not cells:
            continue
        row = []
        for td in cells:
            txt = _inline(td).strip()
            txt = txt.replace('|', '\\|')
            txt = re.sub(r'\s*\n\s*', '<br>', txt)
            row.append(txt)
        if any(c for c in row):
            rows.append(row)
    if not rows:
        return ''
    width = max(len(r) for r in rows)
    rows = [r + [''] * (width - len(r)) for r in rows]
    out = ['| ' + ' | '.join(rows[0]) + ' |',
           '| ' + ' | '.join(['---'] * width) + ' |']
    for r in rows[1:]:
        out.append('| ' + ' | '.join(r) + ' |')
    return '\n'.join(out)


# ── 图片落地 ──────────────────────────────────────────────────────────
# 知乎图床有防盗链：curl 直接打会 567（UA 校验），但带正常 UA 的 urllib 能下。
# 所以图片必须落本地 asset/，否则线上 1.docs 引用的远程 URL 全 404。
# 命名：md5(原 URL)[:10] + 原扩展名 —— 与 0.raw/zhihu 存量 asset 命名一致
#（10 位 hex，不含内容 hash，因为同一 URL 可能对应不同尺寸版本）。

def _is_image(data):
    """按真实魔数判断是不是图片（各格式字节数不同，别统一用 data[:3]）。"""
    if data[:3] == b'\xff\xd8\xff':            # JPEG
        return True
    if data[:4] == b'\x89PNG':                  # PNG
        return True
    if data[:3] == b'GIF':                      # GIF
        return True
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':   # WebP
        return True
    if data[:2] == b'BM':                       # BMP
        return True
    if data[:4] == b'<svg' or (data[:5] == b'<?xml' and b'<svg' in data[:400]):
        return True
    return False


def _asset_name(url):
    import hashlib
    base = url.split('?')[0].split('#')[0]
    fn = base.split('/')[-1]
    ext = ''
    m = re.search(r'\.([A-Za-z0-9]{2,5})$', fn)
    if m:
        ext = '.' + m.group(1).lower()
    if ext not in ('.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp', '.svg'):
        ext = '.jpg'
    return hashlib.md5(url.encode()).hexdigest()[:10] + ext


def download_images(md, html_soup, asset_dir, referer='https://zhuanlan.zhihu.com/'):
    """把 md 里的远程图片下载到 asset_dir，并把引用改写成 asset/<name>。

    返回 (新md, 下载成功数, 失败数)。下载失败的保留原远程 URL（宁可远程 404
    也不要静默丢图，闸门能查出来）。
    """
    import os
    import urllib.request
    import hashlib as _hashlib

    urls = re.findall(r'!\[[^\]]*\]\((https?://[^)\s]+)\)', md)
    urls = list(dict.fromkeys(urls))
    if not urls:
        return md, 0, 0

    try:
        os.makedirs(asset_dir, exist_ok=True)
    except OSError:
        return md, 0, len(urls)

    ok = 0
    fail = 0
    for url in urls:
        name = _asset_name(url)
        path = os.path.join(asset_dir, name)
        if os.path.exists(path) and os.path.getsize(path) > 0:
            ok += 1
            md = md.replace('](%s)' % url, '](asset/%s)' % name)
            continue
        try:
            req = urllib.request.Request(url, headers={
                'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 '
                              '(KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36',
                'Referer': referer,
            })
            data = urllib.request.urlopen(req, timeout=25).read()
            # ⚠️ 魔数检查必须按各格式的**真实字节数**比对，不能一律用 data[:3]：
            #    JPEG 3 字节(\xff\xd8\xff) / PNG 4 字节 / GIF 3 字节 / WebP 4 字节(RIFF....WEBP)
            #    踩过的坑：2026-12-03 拿 data[:3] 去比 4 字节的 b'RIFF' → 永远不等
            #    → 所有 WebP 图（知乎图床大量是 webp）被判失败，图片全下不下来。
            if len(data) < 100 or not _is_image(data):
                fail += 1
                continue
            with open(path, 'wb') as f:
                f.write(data)
            ok += 1
            md = md.replace('](%s)' % url, '](asset/%s)' % name)
        except Exception:
            fail += 1
    return md, ok, fail

def html_to_md(html, drop_dynamic=True):
    """知乎正文 HTML → Markdown（保排版）。"""
    if not html or not html.strip():
        return ''
    soup = BeautifulSoup(html, 'html.parser')
    # 想法（pins）走专用提取：正文 + 链接卡
    if soup.select('div.ContentItem.PinItem, div.PinDetail'):
        pin_md = extract_pin(html)
        if pin_md:
            md = pin_md
        else:
            md = ''
    else:
        content = pick_content(soup)
        md = _block(content)

    # 去掉"赞同了该文章"这类动态文案（逐行判）
    if drop_dynamic:
        lines = []
        for ln in md.split('\n'):
            if DYNAMIC_TEXT_RE.match(ln):
                continue
            lines.append(ln)
        md = '\n'.join(lines)

    # 归一化空白：3+ 空行 → 2 空行；行尾空白去掉
    md = re.sub(r'[ \t]+\n', '\n', md)
    md = re.sub(r'\n{3,}', '\n\n', md)
    md = md.strip()
    return md


if __name__ == '__main__':
    import sys
    src = sys.argv[1] if len(sys.argv) > 1 else '/tmp/zh_sample_0.html'
    with open(src, encoding='utf-8') as f:
        print(html_to_md(f.read()))
