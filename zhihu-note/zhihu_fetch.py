#!/usr/bin/env python3
"""Zhihu collection sync — Playwright CDP (no manual cookies/WS dependency).

Connects to the user's running Chrome via Playwright CDP.
Uses in-page fetch for API calls (inherits Chrome's cookies).

Usage:
  python3 zhihu_fetch.py --list
  python3 zhihu_fetch.py --collection AgentCLI
  python3 zhihu_fetch.py --all

Prerequisites:
  - Chrome running with --remote-debugging-port=9222
  - Logged into zhihu.com in Chrome
"""
import os, re, sys, time, random
from datetime import datetime

OUTPUT_BASE = '/home/wanger/codes/collections/0.raw/zhihu'
CDP_URL = 'http://127.0.0.1:9222'
REQUEST_DELAY_MIN = 2
REQUEST_DELAY_MAX = 3

COLLECTION_MAP = {
    '我的收藏':       '735316727',
    '体系结构':       '748264240',
    'AgentCLI':      '997407004',
    'LLM&SD':       '918018050',
    '面试':           '998620770',
    '有趣的东西':     '98813242',
    '再入门系列':     '99879178',
    '学习':           '120372715',
    '有用的方向思考': '290303825',
    '相机算法相关':   '441784987',
    '摄影':          '983132250',
    'AI infra':      '977649551',
    'tvm':           '819468788',
    '编程向':         '104952719',
    'ISP&计算摄影':   '935996897',
    'dl论文':         '369167380',
    '走向cs':        '117821719',
    '神话源起':       '236298516',
    '投资学习':       '774806875',
    '模型部署那些事': '633642529',
    '优化':           '664273183',
    '抽象思考':      '824683279',
    '故事':          '922698241',
    '饮食':          '915518165',
    '硬件':           '824683933',
    '机器学习！':     '127105308',
    '安全':          '831480954',
    'cc':            '116719403',
    '笔试面试':       '241495232',
    '哪天有房子呢':   '111398547',
    '注销':          '297416288',
}


class ZhihuError(Exception):
    """Raised when we hit captcha / IP ban / auth wall."""
    pass


def safe_filename(title):
    safe = re.sub(r'[<>:"/\\|?*\n\r]', '_', title)
    safe = re.sub(r'\s+', ' ', safe).strip()
    return safe[:100]


def delay():
    time.sleep(random.uniform(REQUEST_DELAY_MIN, REQUEST_DELAY_MAX))


def check_blocked(page):
    """Detect captcha, IP ban, or login wall."""
    title = page.title() or ''
    url = page.url or ''

    if 'unhuman' in url or 'captcha' in url:
        raise ZhihuError(f'被知乎拦截: 验证码 (url={url})')

    try:
        body = page.evaluate('() => document.body ? document.body.innerText.slice(0, 1000) : ""')
        if '40362' in body or '暂时限制本次访问' in body:
            raise ZhihuError('被知乎 IP 限制 (code 40362)，请稍后再试')
        if '验证码' in body or '滑动验证' in body:
            raise ZhihuError('页面包含验证码')
        if '安全验证' in title:
            raise ZhihuError(f'安全验证拦截 (title={title})')
    except ZhihuError:
        raise
    except Exception:
        pass


def get_collection_items(page, collection_id):
    """Use in-page fetch to call Zhihu collection API.
    Inherits cookies from the browser context.
    """
    items = []
    offset = 0

    while True:
        url = f'https://api.zhihu.com/collections/{collection_id}/items?offset={offset}&limit=20'
        result = page.evaluate('''async (url) => {
            try {
                const resp = await fetch(url, {credentials: 'include'});
                if (resp.status === 401) return {error: '401_AUTH'};
                if (!resp.ok) return {error: '' + resp.status};
                const data = await resp.json();
                return {data: data};
            } catch(e) {
                return {error: e.message};
            }
        }''', url)

        if result.get('error'):
            err = result['error']
            if err == '401_AUTH':
                raise ZhihuError('API 认证失败 (401)，请在 Chrome 中登录知乎')
            raise ZhihuError(f'API 错误: {err}')

        data = result.get('data', {})
        for item in data.get('data', []):
            c = item.get('content', {})
            ct = c.get('type', '')

            if ct == 'article':
                aid = c['id']
                title = c.get('title', c.get('excerpt_title', '?'))
                items.append({
                    'type': 'article', 'id': aid,
                    'title': title,
                    'url': f'https://zhuanlan.zhihu.com/p/{aid}',
                })
            elif ct == 'answer':
                qid = c.get('question', {}).get('id', '')
                aid = c.get('id', '')
                if qid and aid:
                    q_title = c.get('question', {}).get('title', '')
                    title = q_title if q_title else f'Answer-{aid}'
                    items.append({
                        'type': 'answer', 'id': aid,
                        'title': title,
                        'url': f'https://www.zhihu.com/question/{qid}/answer/{aid}',
                    })

        if data.get('paging', {}).get('is_end'):
            break
        offset += 20
        time.sleep(0.5)

    return items


def fetch_article_content(page, url):
    """Visit an article/answer page and extract title, date, content HTML."""
    page.goto(url, wait_until='domcontentloaded', timeout=30000)
    check_blocked(page)

    try:
        page.wait_for_selector(
            '.RichContent, .Post-RichText, .RichText, .AnswerItem, [class*="RichContent"]',
            timeout=15000
        )
    except Exception:
        pass

    time.sleep(2)

    title = page.evaluate('''() => {
        const sel = '.Post-Title, h1.Post-Title, .QuestionHeader-title, h1';
        const t = document.querySelector(sel);
        if (t) return t.textContent.trim();
        return document.title.replace(/ - 知乎$| - 知乎专栏$/, '').trim();
    }''')

    date = page.evaluate('''() => {
        const sels = ['span.meta-item', 'div.meta-item', 'time', '.ContentItem-time',
                   'span.created-time', '.Post-TimeLine',
                   '.ContentItem-meta span', '.AnswerItem-meta span'];
        for (const sel of sels) {
            const e = document.querySelector(sel);
            if (e) {
                const txt = e.textContent.trim();
                if (/\\d{4}/.test(txt)) return txt;
            }
        }
        return '';
    }''')

    content_html = page.evaluate('''() => {
        const sels = [
            'article.Post-Main', 'div.Post-RichTextContainer',
            'div.RichContent-inner', 'div.RichText',
            '.ContentItem-content.RichContent-inner',
            'div[class*="RichContent"]',
            '.AnswerItem .RichContent-inner',
            'div[data-zop-article]',
        ];
        for (const sel of sels) {
            const el = document.querySelector(sel);
            if (el && el.textContent.trim().length > 50) return el.innerHTML;
        }
        let best = null, bestLen = 0;
        document.querySelectorAll('div').forEach(d => {
            const t = d.textContent.trim().length;
            if (t > bestLen && t > 200) { bestLen = t; best = d; }
        });
        return best ? best.innerHTML : '';
    }''')

    actual_url = page.url
    return {'title': title, 'date': date, 'html': content_html, 'url': actual_url}


def clean_html(html):
    html = re.sub(r'<iframe[^>]*>.*?</iframe>', '', html, flags=re.DOTALL)
    html = re.sub(r'<script[^>]*>.*?</script>', '', html, flags=re.DOTALL)
    html = re.sub(r'<style[^>]*>.*?</style>', '', html, flags=re.DOTALL)
    html = re.sub(r'<noscript[^>]*>.*?</noscript>', '', html, flags=re.DOTALL)
    return html


def html_to_md(html):
    html = re.sub(r'<br\s*/?>', '\n', html)
    html = re.sub(r'</p>', '\n\n', html)
    html = re.sub(r'</div>', '\n', html)
    html = re.sub(r'<h(\d)[^>]*>(.*?)</\1>', r'\n\2\n', html, flags=re.DOTALL)
    html = re.sub(r'<li[^>]*>(.*?)</li>', r'\n- \1', html, flags=re.DOTALL)
    html = re.sub(r'<img[^>]*src=["\']([^"\']+)["\'][^>]*>', r'![图片](\1)', html)
    html = re.sub(r'<[^>]+>', '', html)
    html = re.sub(r'&[a-z]+;', ' ', html)
    html = re.sub(r'\n{3,}', '\n\n', html)
    return html.strip()


def write_markdown(title, content, source_url, pub_date, output_path):
    today = datetime.now().strftime('%Y-%m-%d')
    date_str = today
    if pub_date:
        m = re.search(r'(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})', pub_date)
        if m:
            date_str = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    escaped_title = title.replace('"', '\\"')
    fm = f'''---
title: "{escaped_title}"
date: {date_str}
tags: [知乎]
source: {source_url}

---

'''
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(fm + content)


def sync_collection(collection_name, page):
    """Sync a single collection using the provided page."""
    collection_id = COLLECTION_MAP.get(collection_name)
    if not collection_id:
        print(f"错误: 未知收藏夹 '{collection_name}'")
        return 0, 0, 0

    col_dir = os.path.join(OUTPUT_BASE, collection_name)
    os.makedirs(col_dir, exist_ok=True)

    print(f"\n{'='*60}")
    print(f"同步收藏夹 '{collection_name}' (ID: {collection_id})")
    print(f"{'='*60}")

    # Visit zhihu.com first to establish session
    try:
        page.goto('https://www.zhihu.com', wait_until='domcontentloaded', timeout=15000)
        check_blocked(page)
    except ZhihuError:
        raise
    except Exception as e:
        print(f"  访问知乎首页失败: {e}")

    items = get_collection_items(page, collection_id)
    print(f"  发现 {len(items)} 篇文章")

    existing = set(os.listdir(col_dir))
    ok, fail, skip = 0, 0, 0

    for i, item in enumerate(items):
        fname = safe_filename(item['title']) + '.md'
        if fname in existing:
            print(f"  [{i+1}/{len(items)}] 跳过: {item['title'][:40]}")
            skip += 1
            continue

        url = item['url']
        print(f"  [{i+1}/{len(items)}] {item['title'][:40]}... ", end='', flush=True)

        try:
            result = fetch_article_content(page, url)
            if result and result['html'] and len(result['html']) > 100:
                title = result['title'] or item['title']
                safe = safe_filename(title)
                cleaned = clean_html(result['html'])
                md = html_to_md(cleaned)
                out_path = os.path.join(col_dir, safe + '.md')
                write_markdown(title, md, result['url'] or url, result['date'], out_path)
                print(f"✓")
                ok += 1
            else:
                print(f"✗ (内容为空)")
                fail += 1
        except ZhihuError as e:
            print(f"\n\n⚠️  {e}")
            print("停止同步")
            return ok, fail + (len(items) - i - 1), skip
        except Exception as e:
            print(f"✗ ({type(e).__name__}: {e})")
            fail += 1

        delay()

    print(f"\n完成 '{collection_name}': 成功 {ok}, 失败 {fail}, 跳过 {skip}")
    return ok, fail, skip


def main():
    from playwright.sync_api import sync_playwright

    args = sys.argv[1:]
    if '--list' in args:
        for name in sorted(COLLECTION_MAP.keys()):
            print(f"  {name}")
        return
    if '--collection' not in args:
        print('用法: python zhihu_fetch.py --collection <收藏夹名>')
        print('      python zhihu_fetch.py --list')
        print('      python zhihu_fetch.py --all')
        sys.exit(1)

    all_mode = '--all' in args
    if all_mode:
        collections_to_sync = sorted(COLLECTION_MAP.keys())
    else:
        idx = args.index('--collection')
        collection_name = args[idx + 1] if idx + 1 < len(args) else None
        if not collection_name:
            print('请指定收藏夹名')
            sys.exit(1)
        if collection_name not in COLLECTION_MAP:
            print(f"未知收藏夹 '{collection_name}'，可用:")
            for n in sorted(COLLECTION_MAP.keys()):
                print(f"  {n}")
            sys.exit(1)
        collections_to_sync = [collection_name]

    with sync_playwright() as p:
        try:
            browser = p.chromium.connect_over_cdp(CDP_URL)
        except Exception as e:
            print(f"无法连接到 Chrome CDP ({CDP_URL}): {e}")
            print("请确保 Chrome 已启动并开启 --remote-debugging-port=9222")
            sys.exit(1)

        ctx = browser.contexts[0]
        page = ctx.new_page()

        total_ok, total_fail, total_skip = 0, 0, 0
        blocked = False

        for col_name in collections_to_sync:
            ok, fail, skip = sync_collection(col_name, page)
            total_ok += ok
            total_fail += fail
            total_skip += skip
            if fail > skip + ok and ok == 0:
                blocked = True
                break
            delay()

        page.close()
        browser.close()

    print(f"\n{'='*60}")
    print(f"总计: 成功 {total_ok}, 失败 {total_fail}, 跳过 {total_skip}")
    print(f"{'='*60}")

    if blocked:
        sys.exit(2)


if __name__ == '__main__':
    main()
