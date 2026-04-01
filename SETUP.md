# ai-kb 安装与配置说明

## 1. 安装

```bash
cd /path/to/ai-kb
pip3 install -e .
```

## 2. 将 ai-kb 加入 PATH

安装后命令在 `~/Library/Python/3.9/bin/`，需要加入 shell 配置：

```bash
# 编辑 ~/.zshrc 或 ~/.bash_profile，加入：
export PATH="$PATH:$HOME/Library/Python/3.9/bin"
```

执行：
```bash
echo 'export PATH="$PATH:$HOME/Library/Python/3.9/bin"' >> ~/.zshrc
source ~/.zshrc
```

之后任意终端直接运行 `ai-kb` 即可。

## 3. Claude API 认证

ai-kb 会自动读取 `~/.claude/settings.json` 中的 `apiKeyHelper` 和 `ANTHROPIC_BASE_URL`。

**企业内部网关用户**：如 API 认证失败（401），在 `config.yaml` 中配置网关支持的模型名和地址：

```yaml
claude_api:
  model: your-gateway-model-name   # 从错误信息中获取支持的模型名
  base_url: https://your-internal-gateway/v1/anthropic
```

**无 API 时**：sync 会跳过标签生成，直接用项目名作为默认标签，后续可手动追加：
```bash
ai-kb tag --session <id前8位> --add "Go语言,性能优化" --value 4
```

## 4. 常用命令

```bash
# 同步所有 Claude Code 历史（首次运行会较慢）
ai-kb sync

# 只处理最新 10 个（测试用）
ai-kb sync --limit 10

# 强制重新处理（重新生成标签）
ai-kb sync --force

# 搜索
ai-kb search "goroutine 泄漏"

# 新对话前查询相关历史
ai-kb context "我想讨论 Redis 缓存击穿"

# 查看统计
ai-kb stats

# 手动打标签
ai-kb tag --session abc123 --add "重要决策" --value 5

# 导入 ChatGPT 对话
ai-kb import --source chatgpt --file ~/Downloads/conversations.json
```

## 5. 用 Obsidian 打开知识库

在 Obsidian 中选择 "打开文件夹作为 Vault"，选择：
```
/path/to/ai-kb/vault
```

建议安装 Obsidian 插件：
- **Dataview**：用 SQL 查询对话，如按 value 排序、按 tag 过滤
- **Tag Wrangler**：标签管理
