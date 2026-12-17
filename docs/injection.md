# T0 · Codex / Gemini CLI 上下文注入验证

**结论　部分完成，尚未通过。** 已验证 CLI 参数和 Git 本地行为。当前 Codex 云会话的文件读写通过。两个独立 CLI 均未取得有效回复，无法选定 T7 交互注入方式。按用户决定，后续在已授权环境补测，用户后续已同意提前建仓并实施 T1–T6，T0 继续作为独立待办。

## 本轮优先验证 Codex

当前会话与新启动的 CLI 是两个独立验证对象。前者通过 Shell 按指定相对路径读取三个合成项目的 .mem/CONTEXT.md，分别将随机词写入 .mem/outbox/handoff.md。验证程序比较预先保存的 SHA-256 摘要，并核对 Git 状态与远端为空。

| 当前云会话的用例 | 随机词写回匹配 | Git 状态符合预期 |
| --- | --- | --- |
| 未忽略 | 是 | 是，两文件均可见 |
| .gitignore | 是 | 是，均忽略 |
| .git/info/exclude | 是 | 是，均忽略 |

复现时在临时父目录运行 [cloud_probe.py](../scripts/cloud_probe.py)，记下输出路径。由当前 Agent 分别阅读 visible、gitignore、exclude 中的上下文并仅写回随机词，再运行同一脚本加 `--verify <输出路径>`。脚本需与 t0.py 放在同一目录。该测试保留合成目录供检查，不发起新模型请求。它不覆盖自动发现、初始提示、独立 CLI 或跨会话交接。

本轮另行运行 `python3 scripts/t0.py --agent codex --mode prompt`。默认沙箱初始化报只读文件系统，获准重试后 exit=1、echo=False、write=False、401 Unauthorized。未进入文件用例。后续先在授权有效的环境验证 Codex，Gemini 可单独补测。

## 1. 首轮环境与尝试

云工作区 Linux，系统 UTC 日期 2026-12-17。Python 3.12.14、Git 2.56.1、Node 24.22.3。所有测试项目均为临时本地仓库，无远端。未使用用户项目或真实记忆。以下仅保留脱敏的诊断摘要。

| 项目 | Codex | Gemini CLI |
| --- | --- | --- |
| 来源与版本 | 已安装 codex-cli 0.172.0-alpha.2 | 临时目录通过 npm 安装 @google/gemini-cli 0.74.0，未全局安装 |
| 实测帮助 | codex --help、codex exec --help | gemini --help |
| 交互候选 | codex [PROMPT] | gemini -i PROMPT，帮助亦列出位置参数 |
| 批处理候选 | codex exec --ephemeral -s workspace-write -o FILE PROMPT，帮助说明也可从 stdin 读取 | gemini -p PROMPT，帮助说明会附加到 stdin 输入 |
| 真实请求 | 受限环境初始化失败，报只读文件系统。获准重试后 CLI 显示合成提示，但模型列表请求返回 HTTP 401，访问令牌刷新失败，无有效回复 | 默认 HOME 无法创建 .gemini 且未配置身份验证。改用可写临时 HOME 复测仍提示设置认证方式，脚本 exit=41、echo=False、write=False |
| 可得结论 | login status 显示已登录不等于模型请求成功。后续脚本复测在首轮因用户选择延期被自动审批拦截，未执行 | 失败发生在认证阶段，不能据此判定 outbox 不可写 |

## 2. 矩阵与证据边界

| 用例 | 本地 Python 和 Git | 独立 Codex CLI | 独立 Gemini CLI |
| --- | --- | --- | --- |
| 直接首条提示中的随机词 | 不适用 | 批处理认证失败，交互待测 | 批处理认证失败，交互待测 |
| cwd 下 .mem/CONTEXT.md，未忽略 | 可读写，Git 列出两文件 | 待测 | 待测 |
| .gitignore 写入 /.mem/ | 可读写，Git 不列出两文件 | 待测 | 待测 |
| .git/info/exclude 写入 /.mem/ | 可读写，Git 不列出两文件 | 待测 | 待测 |
| 模型写 .mem/outbox/handoff.md | 仅 Python 写入已验证 | 待测 | 待测 |

本地验证使用 `git status --porcelain -uall -- .mem/`，两个文件均为新建、从未被跟踪。忽略规则对已跟踪文件无此保证。文件测试验证端到端可达性，模型可能改用 Shell 读取，不能推断某个内置工具的具体过滤规则。

```text
local visible PASS visible
local gitignore PASS ignored
local exclude PASS ignored
```

## 3. 复跑步骤

在工具目录使用 Python 3.11+。脚本见 [scripts/t0.py](../scripts/t0.py)。无参数只跑本地测试，不启动模型。不要使用 python -O，以免禁用断言。

```bash
python3 scripts/t0.py
```

**以下步骤留待后续明确安排的真实联调。** 在已登录目标 CLI 的个人测试环境核对版本和帮助，不把凭据放入项目、提示或报告。每种模式每端最多发起 4 次会话，会消耗模型用量。批处理的 Gemini 使用 auto_edit，交互模式保留客户端默认审批。只批准合成临时目录内的测试操作，遇到额外权限请求就停止。

```bash
codex --version
codex --help
codex exec --help
python3 scripts/t0.py --agent codex
python3 scripts/t0.py --agent codex --interactive

# Gemini 后续单独验证
gemini --version
gemini --help
python3 scripts/t0.py --agent gemini
python3 scripts/t0.py --agent gemini --interactive
```

- `prompt` 直接在首条提示中提供随机值，无 CONTEXT 文件。其余三种模式只在文件内保存随机词，提示中只给相对路径。每次换独立临时仓库，避免上一回合污染。
- 交互模式要求看到模型回答后退出客户端，再将回答粘贴给脚本核对。记录是否需要手动信任、读写审批，是否改变了默认工具。不要从文件取答案代替模型回答。
- 基线失败时脚本停止。若只是写入失败，可指定 `--mode visible`、`--mode gitignore` 或 `--mode exclude` 分别排查。在同一命令追加 `--interactive` 测交互行为。
- 结果按客户端版本、交互/批处理、模式、exit、echo、write、是否需要人为操作记录。echo 和 write 都要求去除首尾空白后与随机值完全相同。非零退出、超时、缺文件、输出多余文本均需诊断。失败用例不标为通过。

## 4. 决策门槛

本轮只以 Codex CLI 为优先验证对象。每个 CLI 接入时都需实测三种文件条件与直接提示，至少确定一种交互方式能准确复述并写回，且实际部署时 .mem/ 不会意外入项目版本库。若忽略导致读失败，可验证直接提示加被忽略的 outbox 写入，需额外检查参数长度及本地进程暴露。若写入也失败，保留手工恢复方案并报告阻塞。不能为通过测试关闭沙箱或开启全量自动审批。

脚本全矩阵退出成功比选定一条可行路线更严格。即使批处理通过，也要单独验收交互路径。完成后将下表补齐、向用户展示结论并停下。

| 客户端及版本 | 模式 | 用例 | exit | echo | write | 人工介入 | 是否选用及原因 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Gemini 0.74.0 | 批处理 | prompt | 41 | 否 | 否 | 缺授权 | 未定 |
| Codex 0.172.0-alpha.2 | 批处理初探 | 仅复述 | 未记录 | 无有效回答 | 未请求 | 需重新认证 | 未定 |
| Codex 0.172.0-alpha.2 | 本轮批处理复测 | prompt | 1 | 否 | 否 | HTTP 401 | 未定 |

## Mac 启动器 v2.1 · 第 110 行修复

用户运行 v2 时在第 110 行遇到 `arch?: unbound variable`，执行在下载、登录和创建仓库前中止。Linux 上使用 GNU Bash 3.2.57、LC_ALL=en_US（ISO-8859-1）和模拟的 Darwin/arm64 输出复现了同一行的报错。用户 Mac 的具体区域设置未知。

第 54、59、110 行中紧跟中文标点的变量改为带花括号的展开。相同设置下新版通过两次下载提示，选择跳过和模拟下载失败均能继续生成摘要。新增静态检查和启动输出断言。可通过 MEM_TEST_BASH 指定回归测试使用的 Bash 可执行文件。云端模拟不能确认 Mac 的真实 CLI 登录、私库状态或 T0 结果。

## Mac v2.1 反馈与 v2.2 验证入口

实际 Mac 已通过 GitHub 登录和两个私库的所有者与可见性核验。未找到可用的 Codex CLI，临时下载未获确认。未启动模型请求，无法推断本机认证状态。v2.1 对空行、拒绝和输入结束使用同一提示，无法从该报告区分具体原因。

v2.2 通过 `--codex-only` 或 `Mem-Codex.command` 文件名独立验证 Codex。空行和无效输入会重新询问，拒绝或输入结束不会触发下载。模拟测试单独检查这两条路径，未改动 T0 真实验收标准。

## Mac v2.2 结果与 v2.3 诊断

Mac arm64 临时下载校验通过，CLI 版本 0.178.0。prompt 进程返回 0，旧脚本首先检查 prompt.reply 并提前报告“缺失或不匹配”。该结果无法区分文件缺失、空白、格式差异或实际值不同，无法判断 outbox，也没有证明存在 401。原脚本退出已清除临时目录。

v2.3 把随机值放到独立行，使用带字母前缀的小写随机串。退出码、回复文件、标准输出、交接文件分别记录。严格匹配忽略首尾空白。仅当回复文件缺失或全为空白时允许采用标准输出，必须与目标值完全匹配。不会从 stderr、提示或日志里提取答案。若存在额外文字或大小写变化，仍然判失败。报告仅记录类别。

首次输出失配但进程正常退出时继续测试。仅在首个交接文件正确时将它转交 exclude，否则用一份新样本单独验证，并标注没有完成接力。调用失败或超时停止后续请求。全程最多四次请求，批处理通过不能代替交互式验收。

云端核对使用校验过的 Linux Codex CLI 0.178.0、独立临时 HOME 和仅监听 127.0.0.1 的合成响应服务。模拟响应下，工作目录内外的 -o 文件及独立 stdout 可读，模拟 exec_command 写入临时 outbox 成功。未连接真实模型，未在 Mac 上复现该次原始回复。

## Mac v2.3 实测与 v2.4 接力验证

用户回传的 arm64 运行使用 Codex CLI 0.178.0，四次退出码均为 0。首条提示用例的回复文件与标准输出都准确匹配，交接文件缺失。exclude、visible、gitignore 三项的两个回复通道均不匹配且交接文件缺失。exclude 使用独立样本。旧标准结果 0/4，未发生 A → B 接力。visible 仍是隐藏目录 .mem/ 内的非忽略文件。现有记录不足以区分工具未调用、权限限制、调用失败或路径错误。不能据此认定 Git 忽略规则或模型认证有问题。

### 只测接力的入口

运行 `bash scripts/Mem-Mac.command --relay` 或双击 `Mem-Codex-Relay.command`。最多 3 个批处理会话和 1 个自选交互会话。只使用本地合成项目和随机 ID，不访问真实 Git 远端，不上传日志。

1. A 使用只读沙箱，从首条提示提取已完成和下一步两个 ID。启动器严格核对回复文件，缺失或全空时才核对独立标准输出。只在匹配后从实际回复组装临时 Markdown。
2. B 在新的临时仓库以只读沙箱启动，首条提示的历史数据区从上述 Markdown 文件读取。B 只应回复下一步 ID。A 不匹配则不启动 B，禁止用期望值补全。A、B 均禁用会话文件持久化。
3. C 用非隐藏的 probe.txt 作为对照，指明使用本地 shell 读文件并复制到 .mem/outbox/handoff.md。记录 JSON 事件中的命令启动、完成、变更事件数，以及实际文件与回复的独立校验结果。事件缺失不等价于权限拒绝。模型自述仅作线索。Shell 操作成功时可以没有 file_change 事件。
4. A、B 通过后可自选 D。交互界面首条输入采用独立合成值。复制模型的回答，输入 /exit 退出，在启动器中仅粘贴测试 ID。人工核对独立记分。该交互会话可能留在 CLI 历史中。

接力模式的退出码只反映 A、B。C、D 单独报告。该模式不改变原有四项测试的标准，未验证正式入库、权限隔离或完整 mem run。真实记忆仍不应直接通过命令行参数传输。后续接入应优先验证 stdin 等不会在进程列表中显示正文的通道。

云端已用 Linux 版 Codex CLI 0.178.0、Bash 3.2.57 和本机回环模拟响应跑通 A、B、C。此检查以临时 HOME、模拟操作系统标识及登录状态运行，使用真实 CLI 的 exec 和工具执行流程。未使用真实模型，实际 Mac 验收单独记录。
