#!/usr/bin/env python3
"""
arXiv 论文抓取器
从 arXiv RSS feed 抓取指定领域的最新论文
"""

import argparse
import feedparser
from datetime import datetime, timedelta
import re
import sys
import json
import os
import requests
import time


def translate_to_chinese(text: str, api_base: str = "http://127.0.0.1:8402/v1") -> str:
    """
    使用本地 LLM API 翻译文本为中文
    
    Args:
        text: 要翻译的文本
        api_base: API 基础 URL
    
    Returns:
        翻译后的中文文本
    """
    if not text or len(text) < 10:
        return text
    
    # 截断过长的文本
    if len(text) > 1000:
        text = text[:1000] + "..."
    
    max_retries = 3
    for attempt in range(1, max_retries + 1):
        try:
            response = requests.post(
                f"{api_base}/chat/completions",
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "x402-proxy-handles-auth"
                },
                json={
                    "model": "free",
                    "messages": [
                        {
                            "role": "system",
                            "content": "你是专业的学术翻译。将以下英文摘要翻译成简洁流畅的中文，保留专业术语的准确性。只输出翻译结果，不要输出其他内容。"
                        },
                        {
                            "role": "user",
                            "content": text
                        }
                    ],
                    "temperature": 0.3,
                    "max_tokens": 1000
                },
                timeout=60
            )
            
            if response.status_code == 200:
                result = response.json()
                translated = result["choices"][0]["message"]["content"].strip()
                
                # 校验：如果翻译结果和原文几乎相同，视为失败
                if translated and translated != text and not _is_mostly_english(translated):
                    return translated
                else:
                    print(f"翻译校验失败（第{attempt}次）：返回结果为英文或与原文相同")
            else:
                print(f"翻译失败 (状态码 {response.status_code})，第{attempt}次重试")
        except Exception as e:
            print(f"翻译出错（第{attempt}次）: {e}")
        
        if attempt < max_retries:
            time.sleep(0.5)
    
    print(f"⚠️ 翻译最终失败，保留原文: {text[:80]}...")
    return text


def _is_mostly_english(text: str) -> bool:
    """检查文本是否主要为英文字符（超过70%为ASCII字母）"""
    if not text:
        return True
    alpha_chars = [c for c in text if c.isalpha()]
    if not alpha_chars:
        return False
    english_chars = [c for c in alpha_chars if c.isascii()]
    return len(english_chars) / len(alpha_chars) > 0.7


def fetch_papers(category: str, date: str = None, max_papers: int = 50, translate: bool = True):
    """
    从 arXiv RSS feed 抓取论文
    
    Args:
        category: arXiv 分类（如 cs.AI）
        date: 日期（YYYY-MM-DD），默认昨天
        max_papers: 最大论文数量
        translate: 是否翻译摘要为中文
    
    Returns:
        论文列表
    """
    if date is None:
        date = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    
    # arXiv RSS feed URL
    rss_url = f"https://export.arxiv.org/rss/{category}"
    
    print(f"正在抓取 {category} 领域的论文...")
    print(f"RSS URL: {rss_url}")
    
    # 解析 RSS feed
    feed = feedparser.parse(rss_url)
    
    if feed.bozo:
        print(f"警告: RSS 解析可能有问题 - {feed.bozo_exception}")
    
    papers = []
    
    for entry in feed.entries[:max_papers]:
        # 解析论文信息
        paper = {
            'title': entry.title if hasattr(entry, 'title') else 'No Title',
            'authors': entry.author if hasattr(entry, 'author') else 'Unknown',
            'summary': entry.summary if hasattr(entry, 'summary') else 'No abstract',
            'link': entry.link if hasattr(entry, 'link') else '',
            'published': entry.published if hasattr(entry, 'published') else '',
        }
        
        # 清理 HTML 标签
        paper['summary'] = re.sub(r'<[^>]+>', '', paper['summary'])
        paper['summary'] = paper['summary'].replace('\n', ' ').strip()
        
        # 翻译摘要为中文
        if translate:
            print(f"正在翻译: {paper['title'][:50]}...")
            paper['summary_cn'] = translate_to_chinese(paper['summary'])
            time.sleep(0.5)  # 翻译间隔，避免限流
        else:
            paper['summary_cn'] = paper['summary']
        
        # 截断过长的摘要
        if len(paper['summary_cn']) > 800:
            paper['summary_cn'] = paper['summary_cn'][:800] + '...'
        
        papers.append(paper)
    
    print(f"成功抓取 {len(papers)} 篇论文")
    return papers


def generate_markdown(papers: list, date: str, category: str):
    """
    生成 Markdown 格式的论文总结（英文标题 + 中文摘要）
    
    Args:
        papers: 论文列表
        date: 日期
        category: 领域
    
    Returns:
        Markdown 文本
    """
    md = f"""# arXiv {category} Daily Paper Summary

Date: {date}  
Papers: {len(papers)}

---

"""
    
    for i, paper in enumerate(papers, 1):
        md += f"""## {i}. {paper['title']}

**Authors**: {paper['authors']}  
**Link**: {paper['link']}  
**Published**: {paper['published']}

**Abstract (Chinese)**:
{paper['summary_cn']}

---

"""
    
    md += f"\n*Generated at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*"
    
    return md


def main():
    parser = argparse.ArgumentParser(description='arXiv 论文抓取器')
    parser.add_argument('--category', default='cs.AI', help='arXiv 分类')
    parser.add_argument('--date', help='日期 (YYYY-MM-DD)，默认昨天')
    parser.add_argument('--output', required=True, help='输出文件路径')
    parser.add_argument('--max-papers', type=int, default=50, help='最大论文数量')
    parser.add_argument('--no-translate', action='store_true', help='不翻译摘要')
    parser.add_argument('--format', choices=['json', 'markdown'], default='json', 
                        help='输出格式：json（默认）或 markdown')
    
    args = parser.parse_args()
    
    # 抓取论文
    papers = fetch_papers(
        args.category, 
        args.date, 
        args.max_papers,
        translate=not args.no_translate
    )
    
    if not papers:
        print("未找到论文")
        sys.exit(1)
    
    # 根据格式输出
    if args.format == 'json':
        # 输出 JSON 格式（直接输出论文数组）
        with open(args.output, 'w', encoding='utf-8') as f:
            json.dump(papers, f, ensure_ascii=False, indent=2)
    else:
        # 输出 Markdown 格式
        markdown = generate_markdown(
            papers, 
            args.date or (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d"),
            args.category
        )
        with open(args.output, 'w', encoding='utf-8') as f:
            f.write(markdown)
    
    print(f"论文总结已保存到: {args.output}")
    print(f"文件大小: {os.path.getsize(args.output)} 字节")


if __name__ == '__main__':
    main()
