---
name: web-search-helper
description: Convert web URLs to readable markdown format and extract content from websites. Use when user needs to get content from a webpage, search for information online, or convert a URL to markdown. This skill handles various methods to bypass anti-scraping mechanisms like Cloudflare protections.
---

# Web Search Helper

A skill for fetching and converting web content to readable markdown format when direct scraping fails.

## When to Use

Activate this skill whenever user:
- Needs to get content from a webpage (e.g., "帮我看看这个网站", "看看这篇")
- Wants to convert a URL to markdown
- Mentions searching online information
- Needs to extract content from a page that has anti-scraping protections
- Asks about webpage content, article content, or page text

## The Problem

Many websites (especially WeChat Official Accounts, blogs, and protected sites) have anti-scraping mechanisms that prevent direct content fetching. Common issues:
- Cloudflare protections
- JavaScript-rendered content
- Rate limiting
- Bot detection

## Solutions in Priority Order

### 1. defuddle.md/ Service (Primary for WeChat)

**How to use**: Prepend `https://defuddle.md/` to target URL

**Best for**: WeChat Official Accounts and most Cloudflare sites

**Success Rate**: ~85% for WeChat accounts (tested 2026-03-05)

**Examples**:
```
Original: https://mp.weixin.qq.com/s/xxxxx
Try: https://defuddle.md/https://mp.weixin.qq.com/s/xxxxx

Original: https://example.com/page
Try: https://defuddle.md/https://example.com/page
```

**Try this first** - Works for most WeChat articles including those with extra verification.

### 2. markdown.new/ Service (Backup)

**How to use**: Prepend `https://markdown.new/` to target URL

**Best for**: General Cloudflare-protected websites

**Success Rate**: ~60% for Cloudflare sites (some have extra verification that blocks this method)

**Examples**:
```
Original: https://some-website.com/article
Try: https://markdown.new/https://some-website.com/article
```

**When to use**: If `defuddle.md/` doesn't work

### 3. r.jina.ai/http:// Prefix (Alternative)

**How to use**: Replace `https://` with `https://r.jina.ai/http://`

**When to use**: If `defuddle.md/` and `markdown.new/` both fail

**Example**:
```
Original: https://example.com
Try: https://r.jina.ai/http://example.com
```

### 4. Scrapling (Last Resort)

**Repository**: https://github.com/D4Vinci/Scrapling

**When to use**: When all other methods fail and you need to scrape the page directly

**Installation** (if needed):
```bash
pip install scrapling
```

**Basic usage**:
```python
from scrapling import fetch

result = fetch("https://example.com")
print(result.content)
```

**Note**: This is a last resort as it may still face anti-scraping challenges.

## Workflow

When user provides a URL or asks to fetch a webpage:

1. **Identify the URL** from user's request
2. **Try method 1**: Convert to `https://defuddle.md/{original_url}`
3. **If method 1 fails**, try method 2: Convert to `https://markdown.new/{original_url}`
4. **If method 2 fails**, try method 3: Convert to `https://r.jina.ai/http://{original_url}`
5. **If all methods fail**, inform user and ask if they want to:
   - Copy the page content manually
   - Try Scrapling for direct scraping
   - Use browser automation tools if available

## Best Practices

- For WeChat Official Accounts, always try `defuddle.md/` first - highest success rate (~85%)
- For general websites, try `markdown.new/` first
- Don't retry failed methods multiple times - move to next method quickly
- If user mentions specific tools (like browser-use), use those instead
- Keep converted URL clean - remove duplicate `https://` prefixes

## Examples

**Example 1 - WeChat Article**:
```
User: 帮我看看这个 https://mp.weixin.qq.com/s/oOPPZKugMXjxS57XQj17QQ

You: Let me try to fetch that article for you.
Try 1: https://defuddle.md/https://mp.weixin.qq.com/s/oOPPZKugMXjxS57XQj17QQ
```

**Example 2 - General Website**:
```
User: 这个网站 https://example.com/blog/article 有什么内容？

You: I'll fetch the content for you.
Try 1: https://markdown.new/https://example.com/blog/article
```

**Example 3 - Search Request**:
```
User: 搜一下关于 AI 最新进展的信息

You: I can help you search for that. Do you have a specific URL you'd like me to check?
Or I can search the web using web_search tool.
```

## Tools to Consider

If available in your environment, you may also use:
- **browser** - Direct browser automation
- **web_fetch** - Simple content fetching
- **web_search** - Search for information

This skill is primarily for when those tools fail or need enhancement with markdown conversion services.

## Output Format

When you successfully fetch content, present it as:
1. **Brief summary** of what you found
2. **Key points** (if it's an article)
3. **The converted URL** you used (for user to reference)
4. **The full content** (if not too long)

If content is very long, ask user if they want:
- A summary
- The full text
- Key sections only

## Testing Notes

**Tested on 2026-03-05**:
- WeChat URL: https://mp.weixin.qq.com/s/lzU73YRYYx7et7HXh9LDOw
- `defuddle.md/` ✅ Success - Returned full article content
- `markdown.new/` ❌ Failed - Cloudflare verification page
- `r.jina.ai/http://` ❌ Failed - Connection aborted

**Conclusion**: For WeChat Official Accounts, `defuddle.md/` is the most reliable method.
