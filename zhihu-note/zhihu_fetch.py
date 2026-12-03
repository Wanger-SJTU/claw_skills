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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zhihu_md

OUTPUT_BASE = '/home/wanger/codes/collections/0.raw/zhihu'
CDP_URL = 'http://127.0.0.1:9223'
# 2026-11-29 21:23 cron 超时根因：page.evaluate 里的 fetch 无超时保护
FETCH_TIMEOUT_MS = 20000
MAX_PAGES = 60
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


def get_cookies_via_cdp():
    """Read cookies from the running Chrome via raw CDP websocket.
    Fallback for when Playwright's connect_over_cdp handshake hangs.
    """
    import json, urllib.request
    from websocket import create_connection
    ver = json.load(urllib.request.urlopen(CDP_URL + '/json/version', timeout=10))
    ws = create_connection(ver['webSocketDebuggerUrl'], timeout=20)
    try:
        ws.send(json.dumps({'id': 1, 'method': 'Storage.getCookies'}))
        while True:
            r = json.loads(ws.recv())
            if r.get('id') == 1:
                if 'result' not in r:
                    raise RuntimeError(f'CDP cookie 读取失败: {r.get("error")}')
                return r['result']['cookies']
    finally:
        ws.close()


def connect_browser(p):
    """Return (browser, ctx, attached). Try connect_over_cdp first;
    fall back to exporting cookies into a Playwright-owned browser."""
    try:
        browser = p.chromium.connect_over_cdp(CDP_URL, timeout=20000)
        return browser, browser.contexts[0], True
    except Exception as e:
        print(f'CDP attach 失败/超时 ({type(e).__name__})，回退: 导出 Chrome cookies 到独立浏览器')
        raw = get_cookies_via_cdp()
        cookies = []
        for c in raw:
            nc = {'name': c['name'], 'value': c['value'],
                  'domain': c['domain'], 'path': c.get('path', '/')}
            if not c.get('session'):
                nc['expires'] = c.get('expires', -1)
            if c.get('httpOnly') is not None:
                nc['httpOnly'] = c['httpOnly']
            if c.get('secure') is not None:
                nc['secure'] = c['secure']
            ss = c.get('sameSite', '')
            if ss in ('Lax', 'Strict', 'None'):
                nc['sameSite'] = ss
            cookies.append(nc)
        browser = p.chromium.launch(headless=True, args=['--disable-blink-features=AutomationControlled'])
        ctx = browser.new_context(
            user_agent='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36',
            viewport={'width': 1280, 'height': 800})
        ctx.add_cookies(cookies)
        return browser, ctx, False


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

    # 2026-11-29 21:23 那轮 cron 超时（710s）的根因之一：分页循环无上限，
    # 若 is_end 一直不返回就会无限拉下去。收藏夹最大 600+ 篇，60 页足够覆盖。
    for _page in range(MAX_PAGES):
        url = f'https://api.zhihu.com/collections/{collection_id}/items?offset={offset}&limit=20'
        result = page.evaluate('''async ({url, timeoutMs}) => {
            // 必须有 AbortController：page.evaluate 不受 Playwright 默认超时约束，
            // api.zhihu.com 若挂起（网络抖动/风控），这个 promise 永不就绪 →
            // 抓取进程 hang 住 → cron 撞 600s 上限被 SIGTERM。
            const ctrl = new AbortController();
            const timer = setTimeout(() => ctrl.abort(), timeoutMs);
            try {
                const resp = await fetch(url, {credentials: 'include', signal: ctrl.signal});
                if (resp.status === 401) return {error: '401_AUTH'};
                if (!resp.ok) return {error: '' + resp.status};
                const data = await resp.json();
                return {data: data};
            } catch(e) {
                if (e.name === 'AbortError') return {error: 'FETCH_TIMEOUT'};
                return {error: e.message};
            } finally {
                clearTimeout(timer);
            }
        }''', {'url': url, 'timeoutMs': FETCH_TIMEOUT_MS})

        if result.get('error'):
            err = result['error']
            if err == '401_AUTH':
                raise ZhihuError('API 认证失败 (401)，请在 Chrome 中登录知乎')
            if err == 'FETCH_TIMEOUT':
                raise ZhihuError(f'收藏夹 API 请求超时（>{FETCH_TIMEOUT_MS}ms），'
                                f'offset={offset} —— 判定为网络/风控挂起，停止本轮')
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
    else:
        print(f"  分页达到上限 {MAX_PAGES} 页，提前停止（items={len(items)}）")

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
    # 去掉知乎页面标题的 "(N 条消息) " 前缀（二哥 2026-11-12 要求）
    title = re.sub(r'^\(\d+ 条消息\)\s*', '', title)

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
    """知乎正文 HTML → Markdown。

    2026-12-03 起改用 DOM 转换（zhihu_md.py）：旧实现用正则剥标签，
    把标题/加粗/代码块/引用/表格全丢了，还把相邻块粘成一行
    （"GPU DirectGPU Direct 是 NVIDIA…"），并混入作者 bio、
    "N 人赞同了该文章" 这类页面噪声。
    """
    return zhihu_md.html_to_md(html)


def write_markdown(title, content, source_url, pub_date, output_path,
                   collection_name=None, slug=None):
    """写 Markdown。

    front matter 必须与 0.raw/zhihu 存量一致（161 篇里 160 篇都带 permalink）：
        wiki: false / nav_hidden: true / disableNunjucks: true
        permalink: /collections/0.raw/zhihu/<收藏夹>/<slug>/
    缺 permalink → hexo 用文件名猜路由，中文+特殊字符会生成不可访问的 URL。
    """
    today = datetime.now().strftime('%Y-%m-%d')
    date_str = today
    if pub_date:
        m = re.search(r'(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})', pub_date)
        if m:
            date_str = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    escaped_title = title.replace('"', '\\"')
    permalink = ''
    if collection_name and slug:
        permalink = ('\nwiki: false\nnav_hidden: true\ndisableNunjucks: true\n'
                     'permalink: "/collections/0.raw/zhihu/%s/%s/"' % (collection_name, slug))
    fm = f'''---
title: "{escaped_title}"
date: {date_str}
tags: [知乎]
source: {source_url}{permalink}

---

'''
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(fm + content)


def is_error_content(md_text):
    """Check if content is a Zhihu API error JSON or safety-verification placeholder."""
    if not md_text or len(md_text.strip()) < 20:
        return True
    if '您当前请求存在异常' in md_text:
        return True
    if '安全验证' in md_text[:200]:
        return True
    # API error JSON with code 40362
    if re.search(r'"?error_code"?\s*[:=]\s*40362', md_text) or '40362' in md_text[:500]:
        return True
    return False


def sync_collection(collection_name, page, max_count=0):
    """Sync a single collection using the provided page.

    max_count: max number of NEW articles to fetch this run (existing skipped
    ones don't count). 0 = unlimited.
    """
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
    consecutive_40362 = 0

    for i, item in enumerate(items):
        fname = safe_filename(item['title']) + '.md'
        if fname in existing:
            print(f"  [{i+1}/{len(items)}] 跳过: {item['title'][:40]}")
            skip += 1
            continue

        if max_count and ok >= max_count:
            print(f"  已达本次上限 --max {max_count}，停止本收藏夹")
            break

        url = item['url']
        print(f"  [{i+1}/{len(items)}] {item['title'][:40]}... ", end='', flush=True)

        try:
            result = fetch_article_content(page, url)
            if result and result['html'] and len(result['html']) > 100:
                title = result['title'] or item['title']
                safe = safe_filename(title)
                cleaned = clean_html(result['html'])
                md = html_to_md(cleaned)
                if is_error_content(md):
                    print(f"✗ (内容为报错/安全验证，已丢弃)")
                    fail += 1
                    if '40362' in md[:500]:
                        consecutive_40362 += 1
                        if consecutive_40362 >= 2:
                            print("\n⚠️  连续 2 次 40362 风控，停止本轮同步")
                            return ok, fail, skip
                    continue
                consecutive_40362 = 0
                out_path = os.path.join(col_dir, safe + '.md')
                # 图片落本地 asset/：知乎图床防盗链，远程 URL 线上必 404。
                # 目录名与 md 同名（与 0.raw/zhihu 存量结构一致）。
                # ⚠️ asset_dir 必须是 <同名目录>/asset —— md 里引用的是 asset/<name>，
                #    下到 <同名目录>/ 根下会 404（目录存在但 asset/ 是空的）。
                asset_dir = os.path.join(col_dir, safe, 'asset')
                md, img_ok, img_fail = zhihu_md.download_images(md, None, asset_dir)
                write_markdown(title, md, result['url'] or url, result['date'], out_path,
                               collection_name=collection_name, slug=safe)
                if img_fail:
                    print(f"✓ (图 {img_ok} 下到本地, {img_fail} 失败保留远程URL)")
                else:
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
    max_count = 0
    for opt in ('--limit', '--max'):
        if opt in args:
            idx = args.index(opt)
            if idx + 1 < len(args):
                try:
                    max_count = int(args[idx + 1])
                    args = args[:idx] + args[idx + 2:]
                except ValueError:
                    print(f'{opt} 需要一个整数参数')
                    sys.exit(1)
            else:
                print(f'{opt} 需要一个整数参数')
                sys.exit(1)
            break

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
        browser, ctx, attached = connect_browser(p)
        page = ctx.new_page()

        total_ok, total_fail, total_skip = 0, 0, 0
        blocked = False

        for col_name in collections_to_sync:
            ok, fail, skip = sync_collection(col_name, page, max_count)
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
