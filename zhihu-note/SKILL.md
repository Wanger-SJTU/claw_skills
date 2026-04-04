---
name: zhihu-note
description: 抓取知乎内容（专栏文章、问答回答、收藏夹），提取文字和图片，保存为 Markdown。当用户分享知乎链接或要求抓取知乎内容、同步收藏夹时使用。
metadata:
  author: wanger
  version: "1.0.0"
---

# zhihu-note Skill

抓取知乎内容（专栏文章、问答回答、收藏夹文章），转为 Markdown 文件保存到本地。

## 前置条件

需要 Python 3（标准库即可，无需额外安装包）。

检查：
```bash
python3 --version
```

## Cookies 配置

公开内容（专栏文章、问答回答）不需要 cookies。收藏夹同步等需要登录态的功能需要配置 cookies。Cookies 保存在 `~/cookies-zhihu.json`。

### 首次设置（约 30 秒）

1. 在 Chrome 打开 https://www.zhihu.com 并登录
2. 按 F12 打开 DevTools → Console
3. 粘贴运行以下代码，cookies 自动复制到剪贴板：

```javascript
copy(JSON.stringify(document.cookie.split('; ').map(c => {
  const [name, ...rest] = c.split('=');
  return { name, value: rest.join('='), domain: '.zhihu.com', path: '/',
    expires: Date.now()/1000 + 86400*30, size: name.length + rest.join('=').length,
    httpOnly: false, secure: false, session: false, priority: 'Medium',
    sameParty: false, sourceScheme: 'Secure', sourcePort: 443 };
})))
```

4. 把剪贴板内容发给机器人（直接粘贴即可），机器人会保存到 `~/cookies-zhihu.json`

### Cookies 过期

如果需要登录的抓取失败，说明 cookies 过期，引导用户按上述步骤重新导出。

## 使用流程

### 抓取单篇文章

```bash
python3 "$SKILL_DIR/zhihu_fetch.py" "<知乎链接>" [输出目录]
```

支持的链接格式：
- 专栏文章：`https://zhuanlan.zhihu.com/p/<article_id>`
- 问答回答：`https://www.zhihu.com/question/<qid>/answer/<aid>`
- 短链等会自动跟踪重定向

可选参数：
- `--download-images`：下载图片到本地（保存到 `~/zhihu-notes/images/`）

### 同步收藏夹

```bash
python3 "$SKILL_DIR/zhihu_fetch.py" --collection <收藏夹ID或链接> [输出目录]
```

- 收藏夹链接：`https://www.zhihu.com/collections/<collection_id>`
- 支持增量同步（已抓取的文章不会重复下载）
- 需要 cookies

### 参数说明

```
python3 zhihu_fetch.py [选项] [输出目录]

选项：
  <url>                  抓取单篇文章（专栏/问答链接）
  --collection <id|url>  批量抓取收藏夹
  --download-images      下载图片到本地
  --output-dir <path>    指定输出目录（默认 ~/zhihu-notes/）
```

### 输出格式

文件名：`{YYYY-MM-DD} {短标题}.md`

内容：
```markdown
# 标题

正文内容（Markdown 格式）...

![图片描述](图片URL或本地路径)

---
- 作者: xxx
- 链接: 原始链接
- 日期: YYYY-MM-DD
- 类型: 专栏文章 / 问答回答
- 赞同数: N
```

## 错误处理

| 错误 | 原因 | 解决 |
|------|------|------|
| `NO_COOKIES` | ~/cookies-zhihu.json 不存在（收藏夹等需要登录的场景） | 引导用户设置 cookies |
| `COOKIES_EXPIRED` | 登录态失效 | 引导用户重新导出 cookies |
| `FETCH_FAILED` | 网络错误 | 重试一次 |
| `PARSE_FAILED` | 页面结构变化 | 报告错误 |
| `ARTICLE_NOT_FOUND` | 文章不存在或已删除 | 通知用户 |
| `COLLECTION_EMPTY` | 收藏夹为空或无权限 | 检查链接和 cookies |

## 注意事项

- 公开内容（专栏文章、问答回答）无需 cookies 即可抓取
- 使用移动端 UA 访问，知乎反爬相对宽松
- 图片默认使用原始 URL 引用，加 `--download-images` 可下载到本地
- 收藏夹同步支持增量，已抓取的文章记录在 `~/zhihu-notes/.sync-record.json`
- 每次请求间隔 1-2 秒，避免频率过高
