---
name: xhs-note
description: 抓取小红书帖子内容，提取文字和图片，保存为 Markdown。当用户分享小红书链接或要求抓取小红书内容时使用。
metadata:
  author: wanger
  version: "1.0.0"
---

# xhs-note Skill

抓取小红书帖子内容（文字 + 图片），转为 Markdown 文件保存到本地。

## 前置条件

需要 Python 3（标准库即可，无需额外安装包）。

检查：
```bash
python3 --version
```

## 推荐方案：Playwright headless（优先使用）

**对于公开小红书帖子**，推荐直接用 Playwright headless + 移动端 UA，不需要 cookies：

```python
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=['--disable-blink-features=AutomationControlled'])
    ctx = browser.new_context(
        user_agent='Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36',
        viewport={'width':390,'height':844}
    )
    page = ctx.new_page()
    page.goto(url, wait_until='networkidle', timeout=30000)
    content = page.query_selector('.note-detail').inner_text()
```

## Cookies 配置（备用方案）

如果帖子需要登录态才能访问，Cookies 保存在 `~/cookies-xhs.json`。（与知乎的 `~/cookies-zhihu.json` 区分）

### 首次设置（约 30 秒）

1. 在 Chrome 打开 https://www.xiaohongshu.com 并登录
2. 按 F12 打开 DevTools → Console
3. 粘贴运行以下代码，cookies 自动复制到剪贴板：

```javascript
copy(JSON.stringify(document.cookie.split('; ').map(c => {
  const [name, ...rest] = c.split('=');
  return { name, value: rest.join('='), domain: '.xiaohongshu.com', path: '/',
    expires: Date.now()/1000 + 86400*30, size: name.length + rest.join('=').length,
    httpOnly: false, secure: false, session: false, priority: 'Medium',
    sameParty: false, sourceScheme: 'Secure', sourcePort: 443 };
})))
```

4. 把剪贴板内容发给机器人（直接粘贴即可），机器人会保存到 `~/cookies-xhs.json`

### Cookies 过期

如果抓取失败（被重定向或返回空数据），说明 cookies 过期，引导用户按上述步骤重新导出。

## 使用流程

用户提供小红书链接后，运行：

```bash
python3 "$SKILL_DIR/xhs_fetch.py" "<小红书链接>" [输出目录]
```

参数：
- `<小红书链接>`：必填。支持格式：
  - `https://www.xiaohongshu.com/explore/<note_id>`
  - `https://www.xiaohongshu.com/discovery/item/<note_id>`
  - `https://www.xiaohongshu.com/search_result/<note_id>`
  - 短链 `https://xhslink.com/xxx`（自动跟踪重定向）
- `[输出目录]`：可选，默认 `~/xhs-notes/`

脚本输出：
- 保存 Markdown 文件到输出目录
- 打印文件路径和摘要信息

### 输出格式

文件名：`{YYYY-MM-DD} {短标题}.md`

内容：
```markdown
# 标题

正文内容...

![图1](图片URL)
![图2](图片URL)

---
- 作者: xxx
- 链接: 原始链接
- 日期: YYYY-MM-DD
- 互动: N赞 / N收藏 / N评论
- 标签: tag1, tag2
```

## 错误处理

| 错误 | 原因 | 解决 |
|------|------|------|
| `NO_COOKIES` | ~/cookies-xhs.json 不存在 | 引导用户设置 cookies |
| `COOKIES_EXPIRED` | 请求被重定向到登录页 | 引导用户重新导出 cookies |
| `FETCH_FAILED` | 网络错误 | 重试一次 |
| `PARSE_FAILED` | 页面结构变化 | 报告错误 |
| `NOTE_NOT_FOUND` | 帖子不存在或已删除 | 通知用户 |

## 注意事项

- 每次只抓取单个帖子，避免频率过高
- 图片使用原始 URL 引用（小红书 CDN），不下载到本地
- 视频帖子暂不支持转录，只提取文字内容
