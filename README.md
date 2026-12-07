# pytest-dsl

[![Python Version](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://python.org)
[![PyPI Version](https://img.shields.io/pypi/v/pytest-dsl.svg)](https://pypi.org/project/pytest-dsl/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

**基于 pytest 的自动化测试领域专用语言（DSL）**——用简洁克制的语法约束测试写法，让用例本身自带步骤语义与 Allure 报告层级，而把复杂技术能力交给 Python 自定义关键字。

---

## 设计初衷：为什么需要一门测试 DSL？

在传统的 Python / pytest 自动化测试里，想让测试用例和执行报告都“能看懂”，往往需要在代码里层层堆砌 `with allure.step(...)`、各类装饰器、附件记录和日志包装。一旦团队多人协作，写法很快会走向分裂：步骤边界全靠自觉、业务意图埋没在技术细节里、代码和报告层级逐渐脱节。

**pytest-dsl 的核心目标，是解决自动化用例与测试报告的可读性问题，并用语法约束行为：**

1. **语法自带装饰与可读性**：不再手动到处写 `allure.step` 或重复的报告包装。DSL 的用例元信息、关键字调用和 `步骤名称` 本身就是执行结构与报告结构——用例读起来像业务流程，跑完自然产出清晰的 Allure 报告。
2. **用语法约束团队写法**：用固定且直观的 DSL 统一表达用例元信息、变量、基础流程控制、重试、清理和步骤调用，避免测试脚本演变成难以维护的“各自发挥的胶水代码”。
3. **语法刻意克制，重能力交给 Python**：pytest-dsl **不会**把 DSL 设计成一门复杂的通用编程语言。DSL 只负责清晰的流程编排与业务组合；复杂计算、协议封装、浏览器/移动端驱动、数据库、消息队列等核心重能力，均由 **Python 自定义关键字、插件或远程关键字** 承担。

| 传统 pytest 写法（装饰与逻辑耦合） | pytest-dsl 写法（语法自带步骤与报告语义） |
| --- | --- |
| 需要在用例里反复手写 `with allure.step(...)`、`allure.attach(...)`、请求与断言样板代码，报告可读性依赖个人习惯。 | 业务步骤通过 `[关键字名称], 参数: 值` 与 `步骤名称` 声明，执行器自动记录调用层级、参数解析与摘要附件，用例即文档、执行即报告。 |

---

## 30 秒看懂 pytest-dsl

### 1. 用例编排：清晰可读的 DSL 流程

API 测试是最容易直接上手的入口：内置 `[HTTP请求]` 关键字将请求、变量捕获、断言、会话和 Allure 摘要收敛为统一表达。下面是一段可直接运行的完整链路（源码见 [`examples/gui_validation/tests/api_quickstart.dsl`](examples/gui_validation/tests/api_quickstart.dsl)）：

```python
@name: "接口测试核心链路：查询用户、登录并校验账户"
@description: "使用一个内置 HTTP请求 关键字完成请求、捕获、断言和变量传递"
@tags: ["api", "http", "quickstart"]

[HTTP请求], 客户端: "local_api", 配置: '''
    method: GET
    url: /api/users/${api_demo.user_id}
    captures:
        user_id: ["jsonpath", "$.data.id"]
        username: ["jsonpath", "$.data.username"]
        user_role: ["jsonpath", "$.data.role"]
    asserts:
        - ["status", "eq", 200]
        - ["jsonpath", "$.code", "eq", 0]
        - ["jsonpath", "$.data.role", "eq", "tester"]
''', 步骤名称: "查询接口测试用户"

[HTTP请求], 客户端: "local_api", 配置: '''
    method: POST
    url: /api/sessions
    request:
        headers:
            Content-Type: application/json
        json:
            username: "${username}"
            password: "${api_demo.password}"
    captures:
        access_token: ["jsonpath", "$.data.access_token"]
        login_user_id: ["jsonpath", "$.data.user_id"]
    asserts:
        - ["status", "eq", 201]
        - ["jsonpath", "$.code", "eq", 0]
        - ["jsonpath", "$.data.user_id", "eq", ${user_id}]
''', 步骤名称: "登录并捕获访问令牌"

[HTTP请求], 客户端: "local_api", 配置: '''
    method: GET
    url: /api/users/${login_user_id}/profile
    request:
        headers:
            Authorization: "Bearer ${access_token}"
    captures:
        account_active: ["jsonpath", "$.data.active"]
        account_plan: ["jsonpath", "$.data.plan"]
    asserts:
        - ["status", "eq", 200]
        - ["jsonpath", "$.data.active", "eq", true]
        - ["jsonpath", "$.data.plan", "eq", "team"]
''', 步骤名称: "携带令牌查询账户状态"

[断言], 条件: "${account_active} == True", 消息: "账户应该处于启用状态"
[打印], 内容: "接口测试核心链路验证完成：用户=${username}，角色=${user_role}，套餐=${account_plan}"
```

### 2. 能力扩展：Python 实现重能力，DSL 负责业务组合

当场景扩展到数据库校验、加密签名、UI/移动端操作或内部系统调用时，无需往 DSL 里塞复杂语法——在 Python 中沉淀关键字，在 DSL `.resource` 中组合业务流程：

**Python 层（项目 `keywords/` 或独立插件，承载核心技术能力）：**

```python
from pytest_dsl.core.keyword_manager import keyword_manager

@keyword_manager.register(
    "查询订单状态",
    [
        {"name": "订单号", "mapping": "order_id", "description": "业务订单号"},
    ],
    category="业务/订单",
    tags=["数据库", "订单"],
    returns="str",
)
def query_order_status(**kwargs):
    """调用团队数据库客户端或内部 SDK 查询订单当前状态。"""
    order_id = kwargs["order_id"]
    return fetch_order_status_from_db(order_id)
```

**DSL 层（`resources/` 中的 `.resource` 文件，自动发现并组合业务动作）：**

```python
@name: "认证关键字库"
@tags: [公共, 认证]
@category: "业务/认证"

function 用户登录 (用户名, 密码="default") do
    @tags: [登录]
    @description: "执行登录并返回会话令牌"
    @returns: "str"

    [HTTP请求], 客户端: "local_api", 配置: '''
        method: POST
        url: /api/sessions
        request:
            json:
                username: "${用户名}"
                password: "${密码}"
        captures:
            access_token: ["jsonpath", "$.data.access_token"]
        asserts:
            - ["status", "eq", 201]
    ''', 步骤名称: "调用登录接口"

    return ${access_token}
end
```

在测试用例里，无论是内置关键字、DSL 业务关键字、Python 自定义关键字还是远程关键字，全部采用同一套调用语法，可以自然串联成端到端链路：

`内置 [HTTP请求] → 团队自定义页面/驱动关键字 → Python 数据校验关键字 → 通用断言与 teardown 清理`

---

## 语法自带报告：执行结构即 Allure 层级

pytest-dsl 的报告层级来自真实执行结构，而不是事后拼日志，也无需在用例中手动编写 `allure.step`。以上面的 API quickstart 为例，使用 pytest 原生收集运行后，Allure 报告会自动呈现：

1. 顶层用例名称：`接口测试核心链路：查询用户、登录并校验账户`；
2. 关键字调用节点与参数解析记录；
3. `步骤名称` 指定的业务步骤（如 `登录并捕获访问令牌`）；
4. 步骤内部的 `发送HTTP请求 (客户端: local_api)` 与 `执行断言验证`；
5. 自动附加的 `HTTP请求摘要`、`HTTP响应摘要`、`变量捕获摘要` 与 `HTTP断言摘要`（敏感字段自动脱敏）。

![DSL API 用例在 Allure 中形成分层步骤](docs/images/readme/allure-api-report.png)

当请求或断言失败时，错误会精准落在对应的关键字与业务步骤节点下，定位问题无需翻找零散日志。

---

## 架构与分层

pytest-dsl 把“测试表达”和“技术实现”清晰解耦：

```text
DSL 用例与业务流程（语法约束 + 可读表达）
        │
        ▼
关键字抽象层
  ├── 1. 内置关键字：HTTP、断言、变量、数据与通用工具
  ├── 2. DSL 业务关键字：function ... do ... end 与 .resource（支持 @tags/@category/@description/@returns）
  ├── 3. Python 扩展层：项目 keywords/、@keyword_manager.register、pytest-dsl 插件（核心重能力）
  └── 4. 远程关键字层：XML-RPC 服务端/客户端，跨进程或跨环境执行
        │
        ▼
pytest 原生收集与执行 ──► Allure 分层测试报告
```

> **关于扩展定位与边界**：
> - pytest-dsl 借鉴了类似 Robot Framework 的关键字驱动分层思路（用例描述业务流程，关键字封装底层驱动），但它完全基于 pytest，继续复用 pytest 的收集、插件与命令行生态，**不兼容** Robot Framework 的语法或关键字库。
> - 框架内置完整开箱能力聚焦在 HTTP/API、断言和通用工具；浏览器、移动端、数据库、消息队列等领域能力由团队通过 Python 自定义关键字、扩展插件或远程服务提供。

---

## 语法边界一览

为了保持用例简洁、易读、易约束，DSL 语法刻意保持轻量：

| 语法能力 | 写法示例 | 说明 |
| --- | --- | --- |
| 文件元信息 | `@name` / `@description` / `@tags` / `@category` / `@author` / `@date` / `@import` / `@remote` / `@data` | 声明用例或资源属性、依赖与数据源 |
| 变量与表达式 | `x = 1`, `${user.roles[0]}`, `${count + 1}` | 支持字符串、数字、布尔、列表、字典、嵌套访问及基础运算 |
| 条件分支 | `if ... do ... elif ... do ... else ... end` | 支持比较、逻辑与成员运算符（`in` / `not in`） |
| 循环与控制 | `for item in items do ... end`、`for i in range(1, 5) do ... end`、`break`、`continue` | 覆盖列表、字典键值对与范围迭代 |
| 重试块 | `retry 5 every 2 until ${status} == "ready" do ... end` | 适用于任意语句块的轮询与重试 |
| 关键字调用 | `res = [关键字名称], 参数1: "值", 步骤名称: "业务步骤"` | 统一调用本地、DSL、Python、插件关键字；远程调用使用 `alias \| [关键字]` |
| 自定义关键字 | `function 名称 (参数, 可选="默认") do ... end` | 支持 `@tags`、`@category`、`@description`、`@returns` 及 `.resource` 自动继承 |
| 清理块 | `teardown do ... end` | 无论用例成功或失败都会执行 |

> 刻意不内置 `while` 循环、内联函数/方法调用（如 `${len(arr)}`）、多重解构赋值等复杂通用编程语法；涉及复杂逻辑处理时，请直接封装为 Python 自定义关键字。详见 [语法限制说明](docs/guide/syntax-limitations.md)。

---

## 5 分钟快速开始

### 1. 安装 pytest-dsl

要求 Python 3.9 及以上版本：

```bash
pip install pytest-dsl
```

### 2. 运行仓库内可验证示例

克隆仓库后，先启动本地 mock API（无需依赖外网服务，默认监听 `http://127.0.0.1:8765/`）：

```bash
python examples/gui_validation/tools/mock_api_server.py
```

另开终端，直接通过 CLI 运行 DSL 文件：

```bash
cd examples/gui_validation
pytest-dsl tests/api_quickstart.dsl --yaml-vars config/api.yaml
```

### 3. 使用 pytest 原生收集并生成 Allure 结果

```bash
python -m pytest tests/api_quickstart.dsl \
  --yaml-vars config/api.yaml \
  --alluredir allure-results -q
```

### 4. 检索项目可用关键字

借助 `pytest-dsl-list` 可按来源、自定义功能分类或标签检索本地与远程关键字，也支持导出 JSON / HTML 关键字文档：

```bash
# 文本查看所有关键字
pytest-dsl-list --format text

# 按功能分类与标签筛选，并按功能分类分组
pytest-dsl-list --format text --functional-category "业务/认证" --tags 认证 --group-by functional

# 导出交互式 HTML 关键字文档
pytest-dsl-list --format html --output keywords.html
```

---

## 配套工具（可选）

命令行与 pytest 插件适合 CI 与批量回归；此外仓库还提供可选的开发与调试工具，全部共享同一套 DSL 语法与执行核心：

- **Pytest DSL Studio（Electron 桌面工作台）**：提供项目树、CodeMirror 6 编辑器、关键字检索与跳转、语法检查、单步调试、pytest 构建与内嵌 Allure 实时报告。
- **VS Code 扩展**：提供语法高亮、关键字补全与模板插入（见 [VS Code 扩展文档](docs/guide/vscode-extension.md)）。
- **MCP 服务（`pytest-dsl-mcp`）**：将项目已注册的关键字暴露给支持 Model Context Protocol 的 AI 客户端（见 [MCP 服务文档](docs/guide/mcp-server.md)）。

<details>
<summary>展开查看 Pytest DSL Studio 界面预览与本地启动方式</summary>

![在 Pytest DSL Studio 中编辑 API 用例](docs/images/readme/studio-api-editor.png)

![在 Pytest DSL Studio 中运行 API 用例](docs/images/readme/studio-api-run.png)

本地开发启动（需要 Node.js 20+）：

```bash
npm install --prefix electron-gui
npm start --prefix electron-gui
```

在 Studio 中打开 `examples/gui_validation`，选择 `config/api.yaml` 与 `tests/api_quickstart.dsl` 即可体验。打包版 Studio 不内置 Python、pytest-dsl 或 Allure：项目优先使用根目录 `.venv`/`venv` 中的 Python 解释器（也可在“配置 → 运行环境”中手动指定）；实时报告与 HTML 导出依赖本机可用的 Allure 3 CLI。完整说明见 [`examples/gui_validation/README.md`](examples/gui_validation/README.md)。

</details>

---

## 文档导航

- [什么是 pytest-dsl](docs/guide/introduction.md) · [快速开始](docs/guide/getting-started.md)
- [DSL 语法基础](docs/guide/dsl-syntax.md) · [语法限制说明](docs/guide/syntax-limitations.md) · [内置关键字](docs/guide/builtin-keywords.md)
- [自定义关键字概览](docs/guide/custom-keywords.md) · [DSL 内自定义关键字（含元信息）](docs/guide/custom-keywords-dsl.md) · [Python 自定义关键字](docs/guide/custom-keywords-python.md)
- [资源文件（`.resource`）](docs/guide/resource-files.md) · [远程关键字](docs/guide/remote-keywords.md)
- [HTTP 接口测试](docs/guide/http-testing.md) · [测试报告](docs/guide/reporting.md) · [命令行工具](docs/guide/cli-tools.md) · [MCP 服务](docs/guide/mcp-server.md)
- [Studio API 验证项目](examples/gui_validation/README.md)

## 运行测试

```bash
python -m pytest
npm run check --prefix electron-gui
```

## 贡献与许可证

欢迎通过 [Issues](https://github.com/felix-1991/pytest-dsl/issues) 反馈问题，或通过 [Pull Requests](https://github.com/felix-1991/pytest-dsl/pulls) 提交改进。

本项目基于 [MIT License](LICENSE) 开源。
