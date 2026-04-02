# arXiv Daily Skill 迁移记录

**日期**: 2026-03-24
**操作者**: OpenClaw (subagent)

## 迁移目标

将 arXiv 论文日报的所有脚本从 `~/workspace/scripts/` 移动到 `~/.agents/skills/arxiv-daily/scripts/`，实现 skill 自包含。

## 迁移详情

### 文件移动和重命名

| 原文件 | 新文件 | 说明 |
|--------|--------|------|
| `~/workspace/scripts/arxiv_fetcher.py` | `~/.agents/skills/arxiv-daily/scripts/fetch_papers.py` | 论文抓取脚本 |
| `~/workspace/scripts/arxiv_daily_pipeline.py` | `~/.agents/skills/arxiv-daily/scripts/classify_papers.py` | 分类和生成报告脚本 |
| `~/workspace/scripts/arxiv-daily-summary.sh` | `~/.agents/skills/arxiv-daily/scripts/run_daily.sh` | 主流程脚本 |

### 路径更新

#### run_daily.sh
- `SCRIPTS` 变量从 `$WORKSPACE/scripts` 改为 `$HOME/.agents/skills/arxiv-daily/scripts`
- 脚本调用从 `arxiv_fetcher.py` 改为 `fetch_papers.py`
- 脚本调用从 `arxiv_daily_pipeline.py` 改为 `classify_papers.py`

### 定时任务更新

- **任务ID**: `ea0ae62d-a898-4c43-b5aa-5836407338e9`
- **更新命令**: `openclaw cron edit ea0ae62d-a898-4c43-b5aa-5836407338e9 --message "bash ~/.agents/skills/arxiv-daily/scripts/run_daily.sh"`
- **状态**: ✅ 已更新

### SKILL.md 更新

1. **依赖关系章节**：
   - 移除外部脚本引用
   - 更新为"自包含设计"
   - 添加所有脚本的完整路径

2. **定时任务章节**：
   - 添加更新命令说明
   - 更新执行命令路径

3. **执行流程章节**：
   - 更新所有脚本路径引用

4. **文件清单章节**：
   - 重新组织为"脚本文件"和"输出文件"
   - 明确标注 skill 目录和 workspace 目录的区别

## 备份文件

所有原始脚本已备份为 `.bak` 文件，保存在原位置：
- `~/workspace/scripts/arxiv_fetcher.py.bak`
- `~/workspace/scripts/arxiv_daily_pipeline.py.bak`
- `~/workspace/scripts/arxiv-daily-summary.sh.bak`

## 验证结果

✅ 所有脚本文件已成功移动
✅ 脚本路径引用已更新
✅ 定时任务已更新
✅ SKILL.md 文档已更新
✅ 语法检查通过
✅ Python 脚本编译成功

## 后续维护

### 如需回滚
```bash
cd ~/.openclaw/workspace/scripts
mv arxiv_fetcher.py.bak arxiv_fetcher.py
mv arxiv_daily_pipeline.py.bak arxiv_daily_pipeline.py
mv arxiv-daily-summary.sh.bak arxiv-daily-summary.sh
openclaw cron edit ea0ae62d-a898-4c43-b5aa-5836407338e9 --message "bash ~/workspace/scripts/arxiv-daily-summary.sh"
```

### 如需删除备份（确认测试通过后）
```bash
rm ~/.openclaw/workspace/scripts/arxiv*.bak
```

## 注意事项

1. **工作目录保持不变**: 所有输出文件仍然保存在 `~/workspace/` 目录
2. **脚本目录独立**: 所有脚本现在位于 skill 目录内，实现自包含
3. **定时任务路径**: 确保定时任务使用绝对路径 `$HOME/.agents/skills/arxiv-daily/scripts/run_daily.sh`

## 测试建议

建议在下一次定时任务执行时（明天 11:30）观察日志，确认：
- 论文抓取正常
- 分类生成正常
- ima 上传正常
- 飞书消息发送正常
