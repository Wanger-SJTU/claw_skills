#!/usr/bin/env python3
"""
arXiv 论文数据验证脚本
检查 JSON 数据的完整性和正确性
"""

import json
import sys
import re
import argparse
from pathlib import Path


def is_chinese(text: str) -> bool:
    """检查文本是否包含中文"""
    return bool(re.search(r'[\u4e00-\u9fff]', text))


def validate_paper(paper: dict, index: int) -> list:
    """验证单篇论文数据"""
    errors = []
    
    # 1. 检查必需字段
    required_fields = ['title', 'link', 'summary_cn', 'classification']
    for field in required_fields:
        if field not in paper or not paper[field]:
            errors.append(f"论文 {index + 1} 缺少必需字段: {field}")
    
    if errors:  # 如果缺少必需字段，后续检查会失败
        return errors
    
    # 2. 检查 link 字段格式
    link = paper.get('link', '')
    if not link.startswith('https://arxiv.org/abs/'):
        errors.append(f"论文 {index + 1} link 格式错误: {link}")
    
    # 3. 检查是否使用了错误的字段名
    if 'url' in paper:
        errors.append(f"论文 {index + 1} 使用了 url 字段（应该用 link）")
    
    # 4. 检查 summary_cn 是否为中文
    summary_cn = paper.get('summary_cn', '')
    if summary_cn and not is_chinese(summary_cn):
        errors.append(f"论文 {index + 1} summary_cn 不是中文")
    
    # 5. 检查 classification 结构
    classification = paper.get('classification', {})
    if not isinstance(classification, dict):
        errors.append(f"论文 {index + 1} classification 不是字典")
        return errors
    
    # 6. 检查 classification.areas
    areas = classification.get('areas', [])
    if not isinstance(areas, list):
        errors.append(f"论文 {index + 1} classification.areas 不是数组（应该是数组）")
    elif len(areas) == 0:
        errors.append(f"论文 {index + 1} classification.areas 为空")
    
    # 7. 检查是否包含旧格式字段
    if 'area' in classification:
        errors.append(f"论文 {index + 1} 使用了旧格式字段 area（应该用 areas 数组）")
    
    return errors


def validate_areas(papers: list) -> dict:
    """验证所有领域都有论文"""
    REQUIRED_AREAS = [
        "边缘部署优化",
        "模型基础架构优化",
        "LLM推理优化",
        "MoE（混合专家）",
        "多模态",
        "Agent",
        "记忆"
    ]
    
    area_counts = {area: 0 for area in REQUIRED_AREAS}
    
    for paper in papers:
        areas = paper.get('classification', {}).get('areas', [])
        for area in areas:
            if area in area_counts:
                area_counts[area] += 1
    
    return {
        'counts': area_counts,
        'empty_areas': [area for area, count in area_counts.items() if count == 0],
        'all_covered': all(count > 0 for count in area_counts.values())
    }


def main():
    parser = argparse.ArgumentParser(description='验证 arXiv 论文 JSON 数据')
    parser.add_argument('--input', required=True, help='输入 JSON 文件路径')
    parser.add_argument('--strict', action='store_true', help='严格模式（有错误就退出）')
    
    args = parser.parse_args()
    
    # 读取 JSON 文件
    input_path = Path(args.input)
    if not input_path.exists():
        print(f"❌ 文件不存在: {args.input}")
        sys.exit(1)
    
    try:
        with open(input_path) as f:
            papers = json.load(f)
    except json.JSONDecodeError as e:
        print(f"❌ JSON 解析失败: {e}")
        sys.exit(1)
    
    print(f"读取了 {len(papers)} 篇论文")
    print("=" * 60)
    
    # 验证每篇论文
    all_errors = []
    for i, paper in enumerate(papers):
        errors = validate_paper(paper, i)
        if errors:
            all_errors.extend(errors)
    
    if all_errors:
        print(f"\n❌ 发现 {len(all_errors)} 个错误：\n")
        for error in all_errors[:20]:  # 只显示前 20 个错误
            print(f"  - {error}")
        if len(all_errors) > 20:
            print(f"  ... 还有 {len(all_errors) - 20} 个错误")
        
        if args.strict:
            sys.exit(1)
    else:
        print("✅ 所有论文数据验证通过")
    
    print()
    print("=" * 60)
    
    # 验证领域覆盖
    print("\n领域覆盖情况：\n")
    area_result = validate_areas(papers)
    
    for area, count in area_result['counts'].items():
        status = "✅" if count > 0 else "❌"
        print(f"  {status} {area}: {count} 篇")
    
    if area_result['empty_areas']:
        print(f"\n❌ 以下领域没有论文: {', '.join(area_result['empty_areas'])}")
        if args.strict:
            sys.exit(1)
    else:
        print(f"\n✅ 所有 7 个领域都有论文")
    
    print()
    print("=" * 60)
    
    # 统计信息
    print("\n统计信息：\n")
    print(f"  总论文数: {len(papers)}")
    print(f"  有中文摘要: {sum(1 for p in papers if p.get('summary_cn'))} 篇")
    print(f"  有分类信息: {sum(1 for p in papers if p.get('classification'))} 篇")
    
    # 检查翻译完整性
    untranslated = [i for i, p in enumerate(papers) if not p.get('summary_cn')]
    if untranslated:
        print(f"\n⚠️  有 {len(untranslated)} 篇论文未翻译")
    
    print()
    print("=" * 60)
    
    # 最终结果
    if all_errors or area_result['empty_areas']:
        print("\n❌ 验证失败")
        if args.strict:
            sys.exit(1)
        else:
            print("（非严格模式，继续执行）")
    else:
        print("\n✅ 验证成功")


if __name__ == "__main__":
    main()
