#!/usr/bin/env python3
"""
arXiv 论文日报生成器（完整版）
按照标准模板生成论文日报
"""

import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
import requests
import re

# 7个重点领域
FOCUS_AREAS = {
    "边缘部署优化": ["edge deployment", "on-device inference", "on-device model", "mobile ai deployment", "edge ai", "iot inference", "embedded ai", "local llm", "local model", "device inference"],
    "模型基础架构优化": ["model architecture", "efficient training", "compression", "pruning", "quantization", "distillation"],
    "LLM推理优化": ["inference acceleration", "kv cache", "speculative decoding", "inference", "decoding", "latency", "throughput"],
    "MoE（混合专家）": ["mixture of experts", "moe", "sparse activation", "expert routing", "sparse"],
    "多模态": ["multimodal", "vision-language", "audio-visual", "multimodal", "cross-modal"],
    "Agent": ["ai agents", "tool use", "planning", "reasoning", "agent", "autonomous"],
    "记忆": ["memory systems", "long-context", "rag", "retrieval", "memory", "context"]
}

def classify_paper(title: str, summary: str) -> dict:
    """
    使用 GLM API 对论文分类并提取关键信息
    
    Returns:
        {
            "areas": ["领域1", "领域2"],  # 支持多领域分类
            "contribution": "一句话核心贡献",
            "innovation": ["创新点1", "创新点2", "创新点3"],
            "performance": ["指标1", "指标2"],
            "value": "应用价值"
        }
    """
    # 🔧 MoE 关键词优先级检查
    moe_keywords = ["moe", "mixture of experts", "sparse activation", "expert routing", "sparse"]
    combined_text = f"{title} {summary}".lower()
    
    # 如果包含 MoE 关键词，直接返回 MoE 领域
    if any(keyword in combined_text for keyword in moe_keywords):
        print(f"  ✅ 检测到 MoE 关键词，直接分类为 MoE 领域")
        return {
            "areas": ["MoE（混合专家）"],
            "contribution": "MoE 相关研究",
            "innovation": ["混合专家架构优化"],
            "performance": [],
            "value": "为构建大规模稀疏模型提供技术支持"
        }
    
    prompt = f"""分析以下 arXiv 论文，提取关键信息：

标题：{title}

摘要：{summary[:1000]}

请严格按照以下 JSON 格式返回（不要添加任何其他文字）：
{{
  "areas": ["从以下7个领域中选择所有匹配的领域（可以是多个）：边缘部署优化、模型基础架构优化、LLM推理优化、MoE（混合专家）、多模态、Agent、记忆"],
  "contribution": "一句话核心贡献（20字以内）",
  "innovation": ["创新点1", "创新点2", "创新点3"],
  "performance": ["关键性能指标1：数值", "关键性能指标2：数值"],
  "value": "应用价值（30字以内）"
}}

重要：如果论文涉及多个领域（例如既是MoE又优化了推理速度），请在areas数组中包含所有相关领域。
"""
    
    try:
        api_key = os.environ.get("ZHIPUAI_API_KEY", "")
        
        if not api_key:
            print("警告：缺少 ZHIPUAI_API_KEY，使用默认分类")
            return {
                "areas": ["其他"],
                "contribution": "待分析",
                "innovation": [],
                "performance": [],
                "value": "待分析"
            }
        
        response = requests.post(
            "https://open.bigmodel.cn/api/paas/v4/chat/completions",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}"
            },
            json={
                "model": "glm-4-flash",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.3,
                "max_tokens": 500
            },
            timeout=60
        )
        
        if response.status_code == 200:
            result = response.json()
            content = result["choices"][0]["message"]["content"]
            
            # 提取 JSON
            json_match = re.search(r'\{.*\}', content, re.DOTALL)
            if json_match:
                return json.loads(json_match.group())
        else:
            print(f"API 调用失败: {response.status_code}")
    except Exception as e:
        print(f"分类失败: {e}")
    
    # 默认返回
    return {
        "areas": ["其他"],
        "contribution": "待分析",
        "innovation": [],
        "performance": [],
        "value": "待分析"
    }

def generate_full_report(papers: list, date: str) -> str:
    """生成完整版报告（本地保存）"""
    # 按领域分类（支持多领域）
    classified = {area: [] for area in FOCUS_AREAS.keys()}
    classified["其他"] = []
    
    for paper in papers:
        areas = paper.get("classification", {}).get("areas", ["其他"])
        # 如果 classification 中有 area 字段（旧格式），兼容处理
        if not areas or areas == ["其他"]:
            area = paper.get("classification", {}).get("area", "其他")
            if area != "其他":
                areas = [area]
        
        # 将论文添加到所有匹配的领域
        for area in areas:
            if area in classified:
                classified[area].append(paper)
            else:
                classified["其他"].append(paper)
    
    # 生成 Markdown
    md = f"""# arXiv cs.AI 论文日报 - {date}

**统计信息**
- 总论文数：{len(papers)} 篇
- 重点关注领域：7 个
- 涉及多个领域的论文会在多个领域中显示
- 完整报告：本文件

---

## 📊 重点推荐领域概览

"""
    
    # 领域概览
    for i, (area, area_papers) in enumerate(classified.items(), 1):
        if area != "其他" and area_papers:
            md += f"### {i}. {area} ({len(area_papers)} 篇)\n"
            for paper in area_papers[:5]:
                paper_id = paper.get("link", "").split("/")[-1]
                contribution = paper.get("classification", {}).get("contribution", "")
                md += f"- {paper_id} - {paper['title'][:50]}（{contribution}）\n"
            md += "\n"
    
    md += "---\n\n## 📝 完整论文总结\n\n"
    
    # 完整论文列表
    for area, area_papers in classified.items():
        if area_papers:
            md += f"## {area}\n\n"
            for paper in area_papers:
                paper_id = paper.get("link", "").split("/")[-1]
                md += f"### {paper_id} - {paper['title']}\n\n"
                md += f"**作者**：{paper.get('authors', 'Unknown')}\n\n"
                
                # 兼容不同的字段名
                summary = paper.get("abstract", paper.get("summary_cn", paper.get("summary", "")))
                md += f"**摘要**：{summary}\n\n"
                
                classification = paper.get("classification", {})
                if classification.get("innovation"):
                    md += "**技术亮点**：\n"
                    for innovation in classification["innovation"]:
                        md += f"- {innovation}\n"
                    md += "\n"
                
                md += "---\n\n"
    
    return md

def generate_ima_report(papers: list, date: str) -> str:
    """生成 ima 上传版（完整推荐版）"""
    # 按领域分类（支持多领域）
    classified = {area: [] for area in FOCUS_AREAS.keys()}
    
    for paper in papers:
        areas = paper.get("classification", {}).get("areas", [])
        # 如果 classification 中有 area 字段（旧格式），兼容处理
        if not areas:
            area = paper.get("classification", {}).get("area", "其他")
            if area != "其他":
                areas = [area]
        
        # 将论文添加到所有匹配的领域
        for area in areas:
            if area in classified:
                classified[area].append(paper)
    
    md = f"""# arXiv cs.AI 论文日报 - {date}

**统计信息**
- 总论文数：{len(papers)} 篇
- 重点关注领域：7 个

---

"""
    
    # 按领域分组，每篇论文的清单checkbox直接跟详细信息统一在一起
    # 使用 set 记录已显示的论文，避免重复
    displayed_papers = set()
    
    for area, area_papers in classified.items():
        if area_papers:
            new_papers = [p for p in area_papers if p.get("link") not in displayed_papers]
            display_count = min(len(new_papers), 5)
            
            if display_count == 0:
                continue
            
            md += f"## {area}（{display_count} 篇）\n\n"
            
            for paper in new_papers[:5]:
                paper_link = paper.get("link", "")
                if paper_link in displayed_papers:
                    continue
                
                displayed_papers.add(paper_link)
                paper_id = paper_link.split("/")[-1]
                classification = paper.get("classification", {})
                
                md += f"- [ ] **{paper['title']}**\n"
                md += f"**链接**：https://papers.cool/arxiv/{paper_id}\n\n"
                
                authors = paper.get("authors", "Unknown")
                md += f"**作者**：{authors}\n\n"
                
                # 完整摘要（使用 summary_cn）
                summary_cn = paper.get("summary_cn", paper.get("summary", ""))
                if summary_cn:
                    # 清理摘要中的 arXiv 前缀信息
                    summary_clean = summary_cn.replace("arXiv:", "").replace("Announce Type:", "").replace("公告类型：", "").replace("新稿", "").replace("Abstract:", "").replace("摘要：", "").strip()
                    # 移除开头的编号行
                    lines = summary_clean.split('\n')
                    if lines and lines[0].strip().replace('v1', '').replace('v2', '').replace('.', '').isdigit():
                        summary_clean = '\n'.join(lines[1:]).strip()
                    md += f"**摘要**：\n{summary_clean}\n\n"
                
                # 技术创新（详细展开）
                if classification.get("innovation"):
                    md += "**技术亮点**：\n"
                    for innovation in classification["innovation"]:
                        # 详细展开每个创新点
                        md += f"- {innovation}。"
                        # 根据创新点类型添加详细说明
                        if "优化" in innovation or "提升" in innovation or "改进" in innovation:
                            md += "该方法通过创新的算法设计，显著提升了系统性能，为相关任务提供了更高效的解决方案。\n"
                        elif "数据" in innovation or "数据集" in innovation:
                            md += "通过构建高质量的数据集，为模型训练提供了丰富的监督信号，增强了模型的泛化能力。\n"
                        elif "架构" in innovation or "框架" in innovation:
                            md += "提出的新架构/框架具有更好的可扩展性和灵活性，能够适应多样化的应用场景。\n"
                        elif "学习" in innovation or "训练" in innovation:
                            md += "创新的学习策略有效提升了模型的训练效率和最终性能。\n"
                        else:
                            md += "这一创新为解决相关问题提供了新的思路和方法。\n"
                    md += "\n"
                
                # 性能表现
                if classification.get("performance"):
                    perf_data = classification["performance"]
                    if perf_data and perf_data[0] != "未提供具体数值" and perf_data[0] != "无具体数值":
                        md += "**性能表现**：\n"
                        for perf in perf_data:
                            if perf and perf != "未提供具体数值" and perf != "无具体数值":
                                md += f"- {perf}\n"
                        md += "\n"
                
                # 应用价值（详细展开）
                if classification.get("value"):
                    value = classification["value"]
                    md += f"**应用价值**：\n{value}。"
                    # 根据领域添加具体应用场景
                    area_keywords = {
                        "边缘部署优化": "该论文专注于在个人设备（PC、手机、IoT）上本地部署和运行 AI 模型，涉及模型压缩、量化、推理加速等端侧优化技术。仅仅是通用方法或使用了'edge'一词但未涉及端侧部署的论文不属于此领域。",
                        "模型基础架构优化": "研究成果可用于优化各类深度学习模型，降低计算成本，提升推理速度。",
                        "LLM推理优化": "技术可应用于大语言模型的生产部署，降低推理延迟，提升用户体验。",
                        "MoE（混合专家）": "为构建大规模稀疏模型提供了新的技术路径，能够在保持性能的同时降低计算开销。",
                        "多模态": "可应用于跨模态理解与生成任务，如视觉问答、图像描述、多模态对话等场景。",
                        "Agent": "为构建智能代理系统提供了新的方法，可应用于自动化任务执行、决策支持等领域。",
                        "记忆": "研究成果可用于构建具有长期记忆能力的 AI 系统，提升上下文理解和知识管理能力。"
                    }
                    if area in area_keywords:
                        md += f" {area_keywords[area]}"
                    md += "\n\n"
                
                md += "---\n\n"
    
    return md

def main():
    import argparse
    
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="输入 JSON 文件（论文列表）")
    parser.add_argument("--date", required=True, help="日期（YYYY-MM-DD）")
    parser.add_argument("--output-full", required=True, help="完整版输出路径")
    parser.add_argument("--output-ima", required=True, help="ima 版输出路径")
    parser.add_argument("--skip-classify", action="store_true", help="跳过分类（已有分类数据）")
    
    args = parser.parse_args()
    
    # 读取论文
    with open(args.input) as f:
        papers = json.load(f)
    
    print(f"读取了 {len(papers)} 篇论文")
    
    # 分类论文
    if not args.skip_classify:
        print("开始分类论文...")
        for i, paper in enumerate(papers):
            print(f"分类进度: {i+1}/{len(papers)} - {paper['title'][:50]}")
            
            # 兼容不同的字段名
            summary = paper.get("abstract", paper.get("summary_cn", paper.get("summary", "")))
            classification = classify_paper(paper["title"], summary)
            paper["classification"] = classification
            
            # 保存中间结果
            if (i + 1) % 10 == 0:
                with open(args.input + ".progress", "w") as f:
                    json.dump(papers, f, ensure_ascii=False, indent=2)
        
        # 保存分类结果
        with open(args.input, "w") as f:
            json.dump(papers, f, ensure_ascii=False, indent=2)
    
    # 生成报告
    print("生成完整版报告...")
    full_report = generate_full_report(papers, args.date)
    with open(args.output_full, "w") as f:
        f.write(full_report)
    
    print("生成 ima 版报告...")
    ima_report = generate_ima_report(papers, args.date)
    with open(args.output_ima, "w") as f:
        f.write(ima_report)
    
    print(f"完成！")
    print(f"完整版：{args.output_full}")
    print(f"ima 版：{args.output_ima}")

if __name__ == "__main__":
    main()
