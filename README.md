# mem

个人 Markdown 记忆工具，适用于有独立 Git 仓库的个人试点项目。已实现 T1–T6。当前可以手工交接、同步和预览。Mac 上 Codex CLI 的合成批处理接力已通过，交互模式和直接文件操作仍待验收，尚无自动启动、自动交接、审核和跨客户端集成。目标系统为 macOS，本次测试环境为 Linux。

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
| `mem init <路径> [--remote URL]` | 新建独立 vault 或绑定已有兼容克隆。配置在 ~/.config/mem/config.toml，重复初始化不覆盖其他绑定。 |
| `mem link <项目ID>` | 在个人 Git 项目中创建本地绑定与 .mem/outbox/，仅使用本地忽略规则。 |
| `mem sync --bootstrap` | 仅对空远端人工首次推送空白模板。 |
| `mem handoff --manual` | 交互填写四段摘要，校验后入库并尝试同步。 |
| `mem ingest --author codex` | 处理 .mem/outbox/handoff.md，格式见 SPEC.md。无 --author 时提示输入。 |
| `mem sync` | 拉取更新并补推本地记录。遇到冲突请在 vault 内用 git status 核对，不强推。 |
| `mem context [--budget 4000]` | 预览本机最新可用上下文。--profile 仅偏好，--clean 输出为空。 |

自动同步只处理宿主已校验的新 inbox 文件。人工改动正式文件后需要人工审阅、提交与推送。断网时请留意“已保存到本地”提示，尚未证明另一台设备已收到。校验失败的交接保存在项目的 .mem/rejected/，可能含原始敏感内容。正则只能发现部分凭据。Git 忽略规则不能代替权限隔离。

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
