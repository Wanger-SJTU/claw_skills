#!/usr/bin/env python3
"""用新 DOM 转换器重抓 1.docs 里来自知乎的文档。

要点（都实测踩过）：
- 保留 wrapper 标注块（> **【标注】** …）和末尾的「## 原文」小节
- 图片落 <slug>/asset/，正文引用改成 1.docs 绝对路径
  /images/collections/1.docs/<相对1.docs路径>/asset/<名>
  路径含空格或中文时必须用尖括号包裹
- 质量闸门按「剥掉页面噪声后的可见文本」比长度，
  否则「去掉噪声」会被误判成「内容缩水」
"""
import os, re, sys, json, time, glob, argparse
sys.path.insert(0, '/home/wanger/.agents/skills/zhihu-note')
import zhihu_md
from playwright.sync_api import sync_playwright

ROOT = '/home/wanger/codes/collections'
CDP = 'http://127.0.0.1:9223'
STATE = os.path.expanduser('~/.zhihu-1docs-state.json')
ZH = re.compile(r'zhihu\.com')
MARK_RE = re.compile(r'^\s*>\s*\*\*【标注】\*\*')

# 页面噪声行（旧版正文里塞满这些，不是正文）
NOISE_LINE = re.compile(
    r'^(关于作者|大家都在搜|换一换|推荐阅读|展开其他\s*\d*\s*条回复|'
    r'回答|文章|关注者|关注她?|发私信|喜欢|回复|赞同了该文章|查看更多|展开|收起|'
    r'编辑于\s*\d{4}|分享|评论|\d+\s*人赞同了该文章|'
    r'.*万热\s*$|.*\d+万热$)')


def load_state():
    try:
        return json.load(open(STATE, encoding='utf-8'))
    except (OSError, ValueError):
        return {'done': []}


def save_state(s):
    json.dump(s, open(STATE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


def split_parts(body):
    """拆成 (wrapper 标注块, 原文主体, ## 原文 小节)。"""
    orig = ''
    m = re.search(r'\n## 原文\s*\n', body)
    if m:
        orig = body[m.start():].strip()
        body = body[:m.start()]
    lines = body.split('\n')
    i = 0
    while i < len(lines) and not lines[i].strip():
        i += 1
    wrapper = []
    if i < len(lines) and MARK_RE.match(lines[i]):
        wrapper.append(lines[i])
        i += 1
        while i < len(lines) and not lines[i].strip():
            i += 1
    return wrapper, '\n'.join(lines[i:]).strip(), orig


def _norm(x):
    x = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', x)
    x = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', x)
    x = re.sub(r'[*`>#|\[\]()]', '', x)
    return re.sub(r'\s+', '', x)


# 文章正文结束、评论区开始的标志（旧版正文把评论区也塞进来了）
COMMENT_START = re.compile(
    r'^(编辑于\s*\d{4}|赞同\s*\d+|\d+\s*条评论|\d*\s*条评论|分享|'
    r'\d{4}-\d{2}-\d{2}\s*·|评论$|写下你的评论|展开其他|'
    r'\d+\s*人赞同了该文章|收藏了该文章)')


def article_part(old_main):
    """截取旧正文里的「文章本体」—— 评论区之前的部分。

    旧版用正则剥整页标签，把评论区、热搜区、作者信息一起吞进正文。
    新版只取文章容器，评论区自然消失 —— 这是**预期的改进**，
    不能算「内容丢失」。所以闸门只能比对文章本体。
    """
    lines = old_main.split('\n')
    for i, ln in enumerate(lines):
        if COMMENT_START.match(ln.strip()):
            return '\n'.join(lines[:i])
    return old_main


def article_text_from_dom(html):
    """从 DOM 里取文章正文容器的纯文本（不含评论区）。

    用途：旧版正文是「用正则剥整页标签」得到的，**评论区被夹进了正文中间**
    （比如「平场矫正，应该是针对sensor自身的吧…」这种读者评论，
    在 DOM 里属于 CommentContent 节点）。
    用旧 md 直接比对，会把这些评论当成「旧文有、新版丢了」→ 误判。
    反过来用 DOM 的文章容器判断：旧段落若出现在文章容器文本里 → 是正文段落，
    必须保留；否则是评论，丢掉是预期的。
    """
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, 'html.parser')
    node = zhihu_md.pick_content(soup)
    if node is None:
        return ''
    return re.sub(r'\s+', '', node.get_text(' ', strip=True))


def lost_paragraphs(old_main, new_main, article_text=''):
    """返回旧正文（仅文章本体）里在新版中丢失的实质段落。"""
    old_article = article_part(old_main)
    new_n = _norm(new_main)
    lost = []
    for para in re.split(r'\n\s*\n', old_article):
        if any(NOISE_LINE.match(ln.strip()) for ln in para.split('\n')):
            continue
        p = _norm(para.strip())
        if len(p) < 30:
            continue
        if p in new_n:
            continue
        # 段落可能被拆开 —— 用前 30 字判定
        if p[:30] in new_n:
            continue
        # 评论区段落：不在 DOM 的文章容器文本里 → 丢掉是预期的
        if article_text and p[:40] not in article_text:
            continue
        lost.append(para.strip())
    return lost


# 旧版正文里成块的页面噪声（从这里截断）
BLOCK_NOISE = ['关于作者', '大家都在搜', '换一换', '推荐阅读', '展开其他']


def clean_old_body(body):
    """清洗旧版正文里的页面噪声（不去内容）。

    旧版是用正则剥整页标签，尾部塞满了作者信息、热搜区、推荐阅读、
    评论区。这部分是噪声，删掉是净收益。
    """
    # 先摘出「## 原文」小节
    orig = ''
    m = re.search(r'\n## 原文\s*\n', body)
    if m:
        orig = body[m.start():].strip()
        body = body[:m.start()]
    # 遇到第一个块级噪声就截断。
    # ⚠️ 也必须截断**评论区** —— 旧版正则剥整页标签，把评论区也吞进正文。
    #    评论区里的「平场矫正，应该是针对sensor自身的吧…」这类句子
    #    不在新版里（新版只取文章容器），会被闸门误判成「内容丢失」，
    #    导致每篇都退化成「保留旧文」，新版结构一次都用不上。
    #    互动数据行（编辑于…／赞同 N 条评论…／分享）也是文章正文的结束标志。
    cut = len(body)
    for marker in BLOCK_NOISE:
        i = body.find(marker)
        if i != -1:
            cut = min(cut, i)
    lines = body[:cut].split('\n')
    for i, ln in enumerate(lines):
        if COMMENT_START.match(ln.strip()):
            cut = sum(len(x) + 1 for x in lines[:i])
            break
    body = body[:cut]
    # 删单行噪声
    out = []
    for ln in body.split('\n'):
        t = ln.strip()
        if not t:
            out.append('')
            continue
        if NOISE_LINE.match(t):
            continue
        # 评论条目：日期 + 地区
        if re.match(r'^\d{4}-\d{2}-\d{2}\s*·\s*\S+$', t):
            continue
        out.append(ln)
    body = re.sub(r'\n{3,}', '\n\n', '\n'.join(out)).strip()
    return body, orig


def vis_len(x, strip_noise=False):
    out = []
    for ln in x.split('\n'):
        if strip_noise and NOISE_LINE.match(ln.strip()):
            continue
        out.append(ln)
    t = '\n'.join(out)
    t = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', t)
    t = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', t)
    return len(re.sub(r'\s+', '', re.sub(r'[*`>#|\[\]()]', '', t)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--delay', type=float, default=2.0)
    ap.add_argument('--only', default='')
    args = ap.parse_args()

    targets = []
    for f in sorted(glob.glob(os.path.join(ROOT, '1.docs/**/*.md'), recursive=True)):
        t = open(f, encoding='utf-8', errors='ignore').read()
        m = re.search(r'^source:\s*["\']?(.+?)["\']?\s*$', t, re.M)
        if m and ZH.search(m.group(1)):
            if args.only and args.only not in f:
                continue
            targets.append((f, m.group(1).strip()))
    print('1.docs 知乎来源 %d 篇' % len(targets))
    if args.dry_run:
        return

    state = load_state()
    done = set(state.get('done', []))
    ok = fail = 0
    errors = {}
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP, timeout=20000)
        page = b.contexts[0].new_page()
        for idx, (path, src) in enumerate(targets):
            rel = os.path.relpath(path, ROOT)
            if rel in done:
                continue
            label = os.path.basename(os.path.dirname(path))[:44]
            print('[%d/%d] %s' % (idx + 1, len(targets), label))
            note = None
            try:
                page.goto(src, wait_until='domcontentloaded', timeout=40000)
                time.sleep(2.5)
                html = page.evaluate('() => document.body ? document.body.innerHTML : ""')
                if not html or len(html) < 200:
                    raise RuntimeError('empty content')
                if zhihu_md.is_deleted_content(html):
                    raise RuntimeError('upstream deleted')
                new_main = zhihu_md.html_to_md(html)
                if len(new_main) < 30:
                    raise RuntimeError('too short')
                article_text = article_text_from_dom(html)
            except Exception as e:
                note = '%s: %s' % (type(e).__name__, e)
                errors[note] = errors.get(note, 0) + 1
                print('  ✗', note)
                done.add(rel); state['done'] = sorted(done); save_state(state)
                time.sleep(args.delay); continue

            text = open(path, encoding='utf-8', errors='ignore').read()
            parts = text.split('---', 2)
            fm, old_body = parts[1], parts[-1]
            wrapper, old_main, orig = split_parts(old_body)

            # 图片落本地 + 改写成 1.docs 绝对路径
            rel1 = os.path.relpath(os.path.dirname(path), os.path.join(ROOT, '1.docs'))
            asset_dir = os.path.join(ROOT, '1.docs', rel1, 'asset')
            new_main, iok, ifail = zhihu_md.download_images(new_main, None, asset_dir)
            abs_prefix = '/images/collections/1.docs/%s/asset/' % rel1.replace(os.sep, '/')
            new_main = re.sub(
                r'\]\(asset/([^)]+)\)',
                lambda m: '](<%s%s>)' % (abs_prefix, m.group(1)), new_main)

            # 安全合并策略（2026-12-03 加）：
            # 直接用新版覆盖有风险 —— 上游页面可能变了（内容被作者改过/删过），
            # 也可能新版容器选错。这时旧版的实质段落会丢。
            # 所以：新版必须**保留全部旧实质段落**才采用；
            # 否则退化为「只对旧版做去噪清洗」—— 保证不丢内容，也能去掉噪声。
            old_clean, orig_clean = clean_old_body(old_body)
            old_main_clean = old_clean
            lost = lost_paragraphs(old_main_clean, new_main, article_text)
            if lost:
                # 退化为去噪清洗
                new_body = (['\n'.join(wrapper)] if wrapper else []) and \
                    '\n'.join(wrapper) + '\n\n' + old_main_clean or old_main_clean
                if orig_clean:
                    new_body = new_body.rstrip() + '\n\n' + orig_clean
                open(path, 'w', encoding='utf-8').write(
                    '---' + fm + '---\n\n' + new_body + '\n')
                ok += 1
                done.add(rel); state['done'] = sorted(done); save_state(state)
                note = 'kept old (lost %d paras), noise cleaned' % len(lost)
                errors[note] = errors.get(note, 0) + 1
                print('  ⚠', note)
                time.sleep(args.delay)
                continue

            # 闸门：段落级保留判定（比总长度准得多）。
            # ⚠️ 不要用总长度比 —— 旧正文尾部塞满评论区、热搜区、作者信息，
            #    这些不是正文但长度不小，清理掉会让总长度掉 20%+，
            #    「去噪」被误判成「内容缩水」。
            #    真正的要求是：旧正文里的**实质段落**必须在新版里还在。
            # ⚠️ 这里必须用**清洗后**的旧正文（old_main_clean），不能用 old_main ——
            #    old_main 尾部含评论区/热搜/作者信息，会被误判成「段落丢失」，
            #    而上一道闸门（用 old_main_clean）已经通过了 —— 同一件事判两次，
            #    第二次用脏数据，把好结果又拦掉了。
            ov, nv = vis_len(old_main_clean, True), vis_len(new_main, True)
            if nv < ov * 0.85 and (ov - nv) > 20:
                note = 'shrank %d→%d, kept local' % (ov, nv)
                errors[note] = errors.get(note, 0) + 1
                print('  ✗', note)
                done.add(rel); state['done'] = sorted(done); save_state(state)
                time.sleep(args.delay); continue

            new_body = '\n'.join(wrapper) + ('\n\n' if wrapper else '') + new_main
            if orig:
                new_body = new_body.rstrip() + '\n\n' + orig
            open(path, 'w', encoding='utf-8').write('---' + fm + '---\n\n' + new_body + '\n')
            ok += 1
            done.add(rel); state['done'] = sorted(done); save_state(state)
            print('  ✓ %d→%d字 图%d/%d' % (len(old_main), len(new_main), iok, iok + ifail))
            time.sleep(args.delay)
        page.close()
    print('修复成功 %d / 失败 %d' % (ok, fail))
    for k, v in sorted(errors.items(), key=lambda x: -x[1]):
        print('  %4d  %s' % (v, k))


if __name__ == '__main__':
    main()
