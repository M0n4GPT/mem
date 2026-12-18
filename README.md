# mem

个人 Markdown 记忆工具，当前版本 0.5.0。T1–T8 已实现。**T9 的 Codex → ChatGPT 手工文件交接 → 全新 Codex 会话已在 Mac 实机通过。** 本轮用合成数据和本地 Git 验证了跨会话接力、离线补推和正式文件保护。ChatGPT 端需要手工传递 Markdown。交互会话需手工补录。长期记忆由用户在审核命令中预览确认。

## 从这里开始

已有完整快照时，直接使用 [Mem.command](docs/daily.md) 批量导入可见对话并按关键词查阅。无需模型分类。

- [T10 个人部署与 ChatGPT ZIP 指南](docs/t10.md) 包含四个独立入口。首次只运行 `Mem-T10-Index.command`，选择官方导出 ZIP，本地建立过滤后的明文索引。无需安装 mem 或登录。用 `Mem-T10-Search.command` 搜索。只看文件清单可用 `Mem-T10-Inspect.command`。确认安装时再用 `Mem-T10-Setup.command`。个人安装和发布脚本专用于 M0n4GPT。
- 已建立索引后，使用 [T10.2 只读分析](docs/t10-analysis.md) 查看冲突原因及长消息中的线索。汇总与私密原文预览分开运行。另可使用 [无模型历史检索](docs/t10-explore.md)，按不同日期查看高频检索词。
- 已完成 Setup 后可用 [T10.3 个人记忆草稿](docs/t10-distill.md)。预览后把选中的短句发给 Codex 提炼，审核稿只保存在本机。
- [完整本机归档与可选分类](docs/t10-full.md) 保留整个原始 ZIP、分支和重复记录。先用 Mem-T10-Archive.command 离线复核，Mem-T10-Browse.command 查证；只有单独运行 Mem-T10-Catalog.command 并确认预览才会发送所选片段。
- 本地历史不会自动进入 Git 或模型。可选的 `mem history-publish` 只在确认后发布规范化偏好快照，供 personal 项目使用。常规项目交接仍会自动尝试同步。

- 在 Mac 上验证 Codex → ChatGPT App → Codex 时，双击 `Mem-T9.command`。它会在下载 Codex 前自检。只测隔离可双击 `Mem-T9-Check.command`。只测网络可双击 `Mem-T9-Network.command`，无需下载 Codex 或登录。完整联调请保持终端打开，等它生成本轮附件。详见 [T9 操作与验收记录](docs/t9.md)。这条路径需要临时登录并调用真实模型。
- 已有交接记录时用 `mem inbox` 查看，按 [T8 审核指南](docs/t8.md) 采纳或拒绝。确认一次即提交并推送至预览中的远端。
- 聊天 App 可以直接上传 [合成样例](docs/app-demo.md)，询问上次进度和下一步。导出、回收和安全说明见 [T7 使用指南](docs/t7.md)。
- 在 Mac 上解压后，双击 Mem-T7.command 可用合成项目验证本机隔离和接力。需要 Git 与 uv，无需登录 GitHub 或模型。独立的旧版 T0 脚本见下文。

## 在 Mac 离线试跑

需要 Python 3.11+、uv 和支持 main 初始化的 Git。安装依赖时需要访问 PyPI。解压后在工具根目录执行以下命令。临时 HOME 隔离已有配置，Git 仅允许本机文件协议。退出子 Shell 后不会改动真实 HOME。临时文件保留在输出的目录中。

```bash
uv sync --locked
uv run --locked pytest -q
(
  set -eu
  MEM="$PWD/.venv/bin/mem"
  DEMO=$(mktemp -d)
  echo "$DEMO"
  export HOME="$DEMO" GIT_ALLOW_PROTOCOL=file GIT_CONFIG_NOSYSTEM=1
  git init --bare -b main "$DEMO/origin.git"
  git init -b main "$DEMO/demo"
  "$MEM" init "$DEMO/vault" --remote "$DEMO/origin.git"
  "$MEM" sync --bootstrap
  cd "$DEMO/demo"
  "$MEM" link demo
  printf '完成本地测试\n检查日期\n使用本地仓库以隔离数据\n复核交接\n' | "$MEM" handoff --manual
  "$MEM" context --budget 1000
)
```

预期输出包含“完成本地测试”、unverified、Facts (auto) 和完整的数据边界。验证阶段仅使用合成数据。请勿把个人项目、企业代码、凭据或隐私信息作为测试输入。

## 建立空私库

仅在账号 M0n4GPT 已授权且具有建仓权限的 GitHub CLI 环境运行。脚本核对账号，仅创建缺失的仓库，再核验两者均为私有。遇到同名公开仓库会停止，不改变现有可见性，不上传任何文件。

```bash
bash scripts/create-private-repos.sh
```

工具源码归入 mem，个人记忆单独放在 agent-memory。建仓与运行测试是独立操作。对真实记忆库首次同步前，请先人工核对私有属性、origin 和 Git 凭据。工具不会主动验证远端可见性。若远端已有历史，先正常 clone 到项目外部，再对该路径执行 mem init。不要使用含有 token 的远端地址。

## 操作说明

通过 `uv tool install .` 安装后可从项目目录运行 mem。也可以直接用工具目录下的 .venv/bin/mem。

| 命令 | 使用场景 |
| --- | --- |
| `mem recall` | 只搜本机 ChatGPT 索引，结果含私人原话。 |
| `mem history-publish` | 预览 personal 偏好批次。确认后替换私库中的 imports/chatgpt.md。 |
| `mem inbox [--project ID]` | 按时间倒序列出待审核记录，含过期与 proposed 状态。 |
| `mem show <ID>` | 查看待审核或已归档记录，可用唯一短 ID。 |
| `mem promote <ID> --to projects/<项目ID>.md` | 预览追加内容和来源，确认后采纳并归档。也可选择全局 profile.md。 |
| `mem reject <ID>` | 预览后拒绝并归档，保留原文。 |
| `mem doctor [--login]` | 检查本机绑定、忽略规则、同步状态、隔离与 CLI 参数。加 `--login` 在沙箱内检查专用登录状态，不调用模型。 |
| `mem run codex --batch -` | 从标准输入读取任务，启动只读接力，严格校验后自动保存项目交接。 |
| `mem run codex --allow-argv` | 交互首条提示包含上下文，可能出现在参数及历史中。退出后手工补录。 |
| `mem export --output <文件>` | 导出选定上下文与 App 返回格式，先审阅再上传。 |
| `mem import <文件> --author chatgpt` | 导入已审阅的交接，校验并尝试同步。 |
| `mem init <路径> [--remote URL]` | 新建独立 vault 或绑定已有兼容克隆。配置在 ~/.config/mem/config.toml，重复初始化不覆盖其他绑定。 |
| `mem link <项目ID>` | 在个人 Git 项目中创建本地绑定与 .mem/outbox/，仅使用本地忽略规则。 |
| `mem sync --bootstrap` | 仅对空远端人工首次推送空白模板。 |
| `mem handoff --manual` | 交互填写四段摘要，校验后入库并尝试同步。 |
| `mem ingest --author codex` | 处理 .mem/outbox/handoff.md，格式见 SPEC.md。无 --author 时提示输入。 |
| `mem sync` | 拉取更新并补推本地记录。遇到冲突请在 vault 内用 git status 核对，不强推。 |
| `mem context [--budget 4000]` | 预览本机最新可用上下文。--profile 仅偏好，--clean 输出为空。 |

自动同步只处理宿主已校验的新 inbox 文件。审核命令会在确认后提交并推送，使用 --local 可只提交到本地。手工编辑正式文件仍需人工审阅、提交与推送。断网时请留意“已保存到本地”提示，尚未证明另一台设备已收到。校验失败的交接保存在项目的 .mem/rejected/，可能含原始敏感内容。正则只能发现部分凭据。Git 忽略规则不能代替权限隔离。

[技术方案](SPEC.md) · [验证记录](docs/injection.md) · [决策与待办](DECISIONS.md)

## Mac 接力验证

仅复测交互 D 时，运行 `bash scripts/Mem-Mac.command --interactive-only` 或双击 `Mem-Codex-Interactive.command`。支持时使用 `--no-daemon`，保留只读沙箱。此入口不调用 gh，也不运行 A、B、C。

完整测试请执行 `bash scripts/Mem-Mac.command --relay`。独立下载包中的 Mem-Codex-Relay.command 可直接双击。无需 gh。临时下载仍须确认。

分别报告启动器从 A 向 B 传递下一步、Codex 直接读写临时文件、可选交互首条输入。只使用随机 ID，不把验证内容写入正式记忆库。接力模式退出码只反映 A、B。详见 [验证记录](docs/injection.md)。

## Mac 独立会话验证

在 Mac 双击 scripts/Mem-Mac.command 或在终端用 bash 运行它。需要本机 Git。v2 先查找本地工具。缺少 gh 或 Codex CLI 时分别询问，输入 y 后才会临时下载并校验官方发布包。输入 n 跳过，空回车会重新询问，输入结束会单独提示。允许登录后，客户端可能在本机保存登录状态。只核对 M0n4GPT 并创建缺失的两个空私库，不向 GitHub 推送测试数据。即使 gh 不可用也会继续 Codex 验证。

脚本最多执行四次独立 codex exec，使用本机授权及额度。第一个会话通过提示收到随机值并写回，第二个会话从另一个临时项目读取已验证的第一份交接并写回（若首份写回失败，则使用独立样本并标注），另测普通文件和 .gitignore。脚本使用 .git/info/exclude 忽略第二个项目的 .mem/。每次执行限时 150 秒。临时文件在正常退出时清理，本机 Codex 可能保留会话历史。

v2.3 分开核对回复文件、标准输出和实际交接文件。缺失或空白的回复文件允许使用严格匹配的标准输出。首个会话正常退出但内容不符时，继续测试其他输入方式。

同目录（无写权限时为用户主目录）的 mem-result-* 是本地诊断摘要，不会自动回传。若认证失败，请在本机检查 codex login status。若 macOS 拦截启动，请先核对文件内容和来源，不要关闭系统安全保护。批处理验证不证明交互式首条提示注入成功，也不涵盖完整的 mem run。

### v2 发布来源与限制

- GitHub CLI 使用 [v2.108.0](https://github.com/cli/cli/releases/tag/v2.108.0) 的 macOS ZIP。Codex CLI 使用 [rust-v0.178.0](https://github.com/openai/codex/releases/tag/rust-v0.178.0) 的 apple-darwin 单程序 tar.gz。
- 新下载的压缩包必须与脚本内对应架构的 SHA-256 一致。退出时清理临时程序，不依赖 Homebrew，不修改 shell 配置。登录可能打开浏览器，请只在官方流程内授权。若设备由单位管理，请先确认允许此操作。
- 仅验证 Codex 时用 `bash scripts/Mem-Mac.command --codex-only`，或双击独立包内的 `Mem-Codex.command`。这两种方式都跳过 gh 和远端仓库操作。若本机 gh 已授权且账号匹配则会自动处理两个私库。遇到 Git 不可用或系统安全策略阻止时，脚本会报告，不会尝试绕过。
