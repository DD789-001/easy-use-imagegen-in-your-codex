# 在 Codex 中轻松使用 ImageGen

[English](README.md) | [简体中文](README.zh-CN.md)

这是一个可分发的 Codex Skill。当宿主管理的生图工具无法使用
`OPENAI_BASE_URL` 所配置的第三方服务时，可以通过本 Skill 调用兼容
OpenAI API 的第三方图像生成接口。

本 Skill 会引导 Codex 按照安全、明确的顺序完成以下工作：

1. 检查环境变量，同时避免泄露 API 密钥。
2. 查询服务商的模型列表，寻找可能支持生图的模型。
3. 发送一次真实的图片生成测试请求。
4. 记录成功生成图片的模型。
5. 在后续生图请求中使用已经验证的模型。
6. 根据用户选择，关闭宿主生图功能和系统自带 Skill。

关闭宿主生图功能不是必需步骤，也不会自动执行。

## 快速开始

### 第一步：安装 Skill

让 Codex 安装这个仓库：

```text
$skill-installer Install the Skill from https://github.com/DD789-001/easy-use-imagegen-in-your-codex
```

安装完成后重启 Codex。

### 第二步：设置 API 环境变量

```bash
export OPENAI_BASE_URL="https://your-provider.example/v1"
read -rs OPENAI_API_KEY
export OPENAI_API_KEY
```

在 macOS 上，如果你从程序坞打开 Codex，也可以运行：

```bash
python3 ~/.codex/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py \
  macos-env --base-url "https://your-provider.example/v1"
```

API 密钥会采用隐藏输入。设置完成后重启 Codex。

### 第三步：运行新手向导

在 Codex 中输入：

```text
$easy-imagegen-in-codex Run the beginner setup wizard.
```

也可以直接运行：

```bash
python3 ~/.codex/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py onboard
```

向导会解释每一个步骤、列出可能支持生图的模型、让用户通过编号选择模型，
并在发送可能消耗额度的请求之前要求确认。在确认问题处直接按回车是安全的：
向导会跳过付费验证请求，并且不会修改 Codex 设置。

如果环境变量缺失，向导可以接受仅在本次运行中有效的临时值。临时值适合
测试，但后续 Codex 任务无法读取。只有当相关变量已经存在于 Codex 的运行
环境中时，向导才会提供关闭宿主生图工具的选项。

## 环境要求

- Codex CLI 或 Codex 桌面应用
- Python 3.9 或更高版本
- `curl`
- 实现了 `POST /images/generations` 的 OpenAI 兼容 API

不需要安装任何 Python 第三方包。

## 作为 Codex Skill 安装

将仓库发布后，可以让 Codex 通过自带的 Skill 安装器进行安装：

```text
$skill-installer Install the Skill from https://github.com/DD789-001/easy-use-imagegen-in-your-codex
```

如果使用本地仓库，请将仓库复制或链接到：

```text
~/.codex/skills/easy-imagegen-in-codex
```

安装后的目录至少应包含：

```text
easy-imagegen-in-codex/
├── SKILL.md
├── agents/openai.yaml
└── scripts/easy_imagegen.py
```

安装后重启 Codex，使其发现这个 Skill。

## 配置环境变量

Skill 会在运行时读取以下变量：

```text
OPENAI_BASE_URL
OPENAI_API_KEY
OPENAI_IMAGE_MODEL    可选
```

在用于启动 Codex 的 Shell 中设置它们：

```bash
export OPENAI_BASE_URL="https://your-provider.example/v1"
read -rs OPENAI_API_KEY
export OPENAI_API_KEY
```

不要在 `OPENAI_BASE_URL` 后面添加 `/images/generations`，脚本会自动添加
接口路径。

在 macOS 中，图形界面应用不会自动继承交互式 Shell 的环境变量。Skill
提供了一个通过隐藏输入读取 API 密钥的辅助命令：

```bash
python3 ~/.codex/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py \
  macos-env --base-url "https://your-provider.example/v1"
```

修改 `launchctl` 环境变量后请重启 Codex。

不要把 API 密钥提交到仓库，也不要将密钥粘贴到 Codex 对话中。

## 运行引导流程

显式调用 Skill：

```text
$easy-imagegen-in-codex Configure and verify my third-party image API.
```

推荐新手使用“快速开始”中的 `onboard` 命令。下面的命令是与向导等价的
手动流程。

Codex 首先检查环境：

```bash
python3 ~/.codex/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py doctor
```

然后请求 `GET {OPENAI_BASE_URL}/models`：

```bash
python3 ~/.codex/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py models
```

脚本会根据 `image`、`dall-e`、`flux`、`imagen` 和 `seedream` 等常见
模型名称标记推断生图模型。候选结果仅供参考。服务商可能不会在 `/models`
中列出生图模型，也可能拒绝这个接口，或者使用无法识别的模型名称。在这些
情况下，可以在向导中手动输入准确的模型名称。

最终是否兼容需要通过真实的生图请求确认，这一步可能消耗服务商额度：

```bash
python3 ~/.codex/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py verify \
  --model "provider-specific-image-model" \
  --out output/imagegen-verification.png
```

验证输出图片成功后，脚本只会记录：

- API 基础地址的 SHA-256 指纹；
- 验证成功的模型名称；
- 验证时间。

验证记录不会保存 API 密钥或原始 API 基础地址。

## 生成图片

验证完成后，可以正常调用 Skill：

```text
$easy-imagegen-in-codex Generate a clean studio photograph of a white rabbit.
```

底层执行的命令是：

```bash
python3 ~/.codex/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py generate \
  --prompt "A clean studio photograph of a white rabbit" \
  --out output/white-rabbit.png
```

模型选择优先级如下：

1. `--model`
2. `OPENAI_IMAGE_MODEL`
3. 当前 API 基础地址对应的成功验证记录
4. `/models` 返回的第一个生图候选模型

脚本兼容包含 `b64_json`、data URL 或可下载图片 URL 的 Image API
响应。写入输出文件前，脚本会验证数据是否为 PNG、JPEG 或 WebP 图片。

## 可选：关闭宿主生图功能

这一步是可选的。即使宿主工具保持启用，第三方 API Skill 也能正常工作。

只有当用户明确希望 Codex 不再暴露或选择宿主生图工具时，才运行：

```bash
python3 ~/.codex/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py \
  disable-host-imagegen
```

在当前 `OPENAI_BASE_URL` 没有成功验证记录时，该命令会拒绝执行。满足
条件后，它将：

- 在 `~/.codex/config.toml` 中设置 `features.image_generation = false`；
- 通过 `skills.config` 禁用 `~/.codex/skills/.system/imagegen`；
- 修改已有配置前创建带时间戳的备份。

可以在不写入配置的情况下预览变更：

```bash
python3 ~/.codex/skills/easy-imagegen-in-codex/scripts/easy_imagegen.py \
  disable-host-imagegen --dry-run
```

只有实际应用这个可选变更后才需要重启 Codex。

## 命令说明

```text
doctor                    检查环境变量和 Codex 状态
onboard                   运行面向新手的交互式向导
models                    查询 /models 并列出可能的生图模型
verify                    生成测试图片并记录可用模型
generate                  生成并验证一张图片
disable-host-imagegen     可选关闭宿主生图路径
macos-env                 使用隐藏密钥输入设置 launchctl 环境变量
```

运行 `python3 scripts/easy_imagegen.py <command> --help` 可查看每个命令的
详细选项。

## 安全机制

- 凭据只从环境变量读取。
- 请求体通过标准输入传给 `curl`。
- 脚本不会输出 Authorization 请求头。
- 验证记录不包含 API 密钥或原始 API 基础地址。
- 保留服务商错误正文，以便定位兼容性问题。
- 正常引导和生图过程中不会修改宿主配置。

## 测试

测试套件使用本地模拟 API，不会消耗服务商额度：

```bash
python3 -m unittest discover -s tests -v
```

## 常见问题

### 没有找到生图模型候选

使用服务商提供的准确模型名称，通过 `--model` 传入，或者设置
`OPENAI_IMAGE_MODEL`。

### `/images/generations` 返回 HTTP 404

确认 `OPENAI_BASE_URL` 包含服务商要求的 API 前缀，通常是 `/v1`，但
不要在变量中重复添加 `/images/generations`。

### 服务商拦截 Python HTTP 客户端

Skill 特意使用系统 `curl` 作为传输工具，因为部分服务商网关会拦截
Python 标准库或 SDK 的网络指纹。

### 可选关闭命令被拒绝

先在当前 `OPENAI_BASE_URL` 下成功执行 `verify`。其他服务商地址对应的
验证记录不会被接受。
