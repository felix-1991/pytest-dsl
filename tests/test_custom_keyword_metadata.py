import json
import sys
from types import SimpleNamespace

import pytest

from pytest_dsl.cli import main_list_keywords
from pytest_dsl.core.custom_keyword_manager import (
    custom_keyword_manager,
    extract_custom_keyword_metadata,
    extract_file_keyword_metadata,
)
from pytest_dsl.core.dsl_executor import DSLExecutor
from pytest_dsl.core.keyword_loader import KeywordLoader
from pytest_dsl.core.keyword_manager import keyword_manager
from pytest_dsl.core.keyword_utils import KeywordFormatter, KeywordInfo, keyword_lister
from pytest_dsl.core.parser import parse_with_error_handling
from pytest_dsl.core.validator import DSLValidator
from pytest_dsl.remote.keyword_client import RemoteKeywordClient
from pytest_dsl.remote.keyword_server import RemoteKeywordServer


@pytest.fixture
def cleanup_keywords():
    """记录并在测试结束后清理新注册的关键字和资源缓存。"""
    before_keywords = set(keyword_manager._keywords.keys())
    before_cache = dict(custom_keyword_manager.resource_cache)
    yield
    for name in list(keyword_manager._keywords.keys()):
        if name not in before_keywords:
            del keyword_manager._keywords[name]
    custom_keyword_manager.resource_cache.clear()
    custom_keyword_manager.resource_cache.update(before_cache)


def test_parse_custom_keyword_metadata_and_backward_compatibility():
    dsl = '''
function 传统关键字 (参数1, tags="保留可用") do
    结果 = "${参数1}-${tags}"
    return ${结果}
end

function 带元信息关键字 (用户名, 密码="123456") do
    @tags: [认证, "v2.0", 登录]
    @tags: [登录, 核心]
    @category: "业务/认证"
    @description: "执行用户登录并返回令牌"
    @returns: "str"

    令牌 = "token-${用户名}"
    return ${令牌}
end
'''
    ast, errors = parse_with_error_handling(dsl)
    assert errors == []
    assert ast is not None

    statements = ast.children[1].children
    assert len(statements) == 2

    legacy_node, meta_node = statements
    # 原有无元信息的 function 保持原有 2 个子节点结构，确保向后兼容
    assert legacy_node.type == 'CustomKeyword'
    assert legacy_node.value == '传统关键字'
    assert len(legacy_node.children) == 2

    assert meta_node.type == 'CustomKeyword'
    assert meta_node.value == '带元信息关键字'
    assert len(meta_node.children) == 3
    assert meta_node.children[2].type == 'KeywordMetadata'

    extracted = extract_custom_keyword_metadata(meta_node)
    assert extracted['tags'] == ['认证', 'v2.0', '登录', '核心']
    assert extracted['category'] == '业务/认证'
    assert extracted['description'] == '执行用户登录并返回令牌'
    assert extracted['returns'] == 'str'


def test_resource_file_metadata_inheritance_and_execution(tmp_path, cleanup_keywords):
    resource_file = tmp_path / "auth_keywords.resource"
    resource_file.write_text('''
@name: "认证关键字库"
@description: "提供用户认证相关自定义关键字"
@tags: [公共, 认证]
@category: "业务/认证"

function 用户登录 (用户名, 密码="default") do
    @tags: [登录, 认证]
    @description: "根据用户名密码生成会话令牌"
    @returns: "str"

    结果 = "token:${用户名}:${密码}"
    return ${结果}
end

function 仅继承元信息 (值) do
    return "ok:${值}"
end

function 覆盖分类关键字 () do
    @tags: [专项]
    @category: "业务/专项"

    return "special"
end
''', encoding="utf-8")

    custom_keyword_manager.load_resource_file(str(resource_file))

    login_info = keyword_manager.get_keyword_info("用户登录")
    assert login_info is not None
    assert login_info["tags"] == {"公共", "认证", "登录"}
    assert login_info["category"] == "业务/认证"
    assert login_info["returns"] == {"type": "str", "description": ""}
    assert login_info["func"].__doc__ == "根据用户名密码生成会话令牌"

    inherit_info = keyword_manager.get_keyword_info("仅继承元信息")
    assert inherit_info["tags"] == {"公共", "认证"}
    assert inherit_info["category"] == "业务/认证"

    override_info = keyword_manager.get_keyword_info("覆盖分类关键字")
    assert override_info["tags"] == {"公共", "认证", "专项"}
    assert override_info["category"] == "业务/专项"

    # 通过 keyword_manager 按标签查询
    assert "用户登录" in keyword_manager.get_keywords_by_tags(["登录"])
    assert "仅继承元信息" in keyword_manager.get_keywords_by_tags(["公共"])
    assert "认证" in keyword_manager.get_all_tags()

    # 通过 KeywordLoader 静态扫描也能获取 tags 等元信息
    loader = KeywordLoader()
    scanned = loader.scan_project_custom_keywords(str(tmp_path))
    assert scanned["用户登录"]["tags"] == {"公共", "认证", "登录"}
    assert scanned["用户登录"]["category"] == "业务/认证"
    assert scanned["用户登录"]["description"] == "根据用户名密码生成会话令牌"
    assert scanned["用户登录"]["returns"] == "str"

    formatter = KeywordFormatter()
    static_info = KeywordInfo("用户登录", scanned["用户登录"], scanned)
    static_json = formatter.format_json(static_info)
    assert static_json["documentation"] == "根据用户名密码生成会话令牌"
    assert static_json["returns"] == {"type": "str", "description": ""}

    # KeywordInfo 与 Formatter 正常渲染
    kw_info = KeywordInfo("用户登录", login_info, scanned)
    assert kw_info.tags == {"公共", "认证", "登录"}
    assert kw_info.category == "project_custom"
    assert kw_info.category_name == "业务/认证"
    assert kw_info.documentation == "根据用户名密码生成会话令牌"
    assert kw_info.returns == {"type": "str", "description": ""}

    formatted_text = formatter.format_text(kw_info)
    assert "标签: 公共, 登录, 认证" in formatted_text
    assert "说明: 根据用户名密码生成会话令牌" in formatted_text
    assert "返回类型: str" in formatted_text

    formatted_json = formatter.format_json(kw_info)
    assert set(formatted_json["tags"]) == {"公共", "认证", "登录"}
    assert formatted_json["documentation"] == "根据用户名密码生成会话令牌"

    # 远程契约也自动包含 DSL 自定义关键字的 tags/category/documentation/returns
    server = RemoteKeywordServer()
    contract = server.get_keyword_contract("用户登录")
    assert contract["tags"] == ["公共", "登录", "认证"]
    assert contract["category"] == "业务/认证"
    assert contract["documentation"] == "根据用户名密码生成会话令牌"
    assert contract["returns"] == {"type": "str", "description": ""}

    # 客户端注册远程别名后，仍可按 DSL 分类和标签查询。
    client = RemoteKeywordClient(alias="元信息服务")
    client._rpc_call = lambda method, name, **kwargs: getattr(server, method)(name)
    client._register_remote_keyword("用户登录")
    remote_name = "元信息服务|用户登录"
    remote_info = KeywordInfo(remote_name, keyword_manager.get_keyword_info(remote_name))
    assert remote_info.category == "remote"
    assert remote_info.category_name == "业务/认证"
    assert remote_info.tags == {"公共", "认证", "登录"}
    assert remote_name in keyword_manager.get_keywords_by_tags(["登录"])
    assert remote_info.documentation == contract["documentation"]
    assert remote_info.returns == contract["returns"]

    # 执行自定义关键字，确认元信息不影响实际执行与返回值
    result = keyword_manager.execute("用户登录", 用户名="alice", 密码="secret")
    assert result == "token:alice:secret"
    assert keyword_manager.execute("仅继承元信息", 值="123") == "ok:123"


def test_register_from_dsl_content_with_metadata(cleanup_keywords):
    dsl_content = '''
@tags: [模块公共]
@category: "业务/订单"

function 创建测试订单 (金额) do
    @tags: [下单]
    @description: "创建指定金额的订单"
    return "order-${金额}"
end
'''
    registered = custom_keyword_manager.register_keyword_from_dsl_content(
        dsl_content, source_name="memory_resource"
    )
    assert registered == ["创建测试订单"]
    info = keyword_manager.get_keyword_info("创建测试订单")
    assert info["tags"] == {"模块公共", "下单"}
    assert info["category"] == "业务/订单"
    assert info["func"].__doc__ == "创建指定金额的订单"

    del keyword_manager._keywords["创建测试订单"]

    ok = custom_keyword_manager.register_specific_keyword_from_dsl_content(
        "创建测试订单", dsl_content, source_name="memory_resource"
    )
    assert ok is True
    info2 = keyword_manager.get_keyword_info("创建测试订单")
    assert info2["tags"] == {"模块公共", "下单"}
    assert info2["category"] == "业务/订单"


def test_test_file_tags_do_not_leak_to_inline_custom_keywords(
    cleanup_keywords, monkeypatch
):
    dsl = '''
@name: "用例标签隔离测试"
@description: "验证用例级 @tags 不会泄漏给用例内的内联 function"
@tags: [smoke, regression]

function 内联无标签关键字 (输入) do
    return "plain:${输入}"
end

function 内联有标签关键字 (输入) do
    @tags: [内联工具]
    return "tagged:${输入}"
end

r1 = [内联无标签关键字], 输入: "A"
r2 = [内联有标签关键字], 输入: "B"
'''
    ast, errors = parse_with_error_handling(dsl)
    assert errors == []

    # 文件级提取只用于资源文件；用例执行时不向内联函数泄漏文件级标签
    assert extract_file_keyword_metadata(ast)["tags"] == ["smoke", "regression"]

    monkeypatch.setenv("PYTEST_DSL_KEEP_VARIABLES", "1")
    executor = DSLExecutor(enable_hooks=False, enable_tracking=False)
    executor.execute(ast)

    assert executor.test_context.get("r1") == "plain:A"
    assert executor.test_context.get("r2") == "tagged:B"

    plain_info = keyword_manager.get_keyword_info("内联无标签关键字")
    assert plain_info["tags"] == set()

    tagged_info = keyword_manager.get_keyword_info("内联有标签关键字")
    assert tagged_info["tags"] == {"内联工具"}


def test_hook_case_metadata_is_inherited_only_on_explicit_import(
    cleanup_keywords, monkeypatch
):
    remote_case = '''
@tags: [用例标签]
@category: "用例分类"
function 平台用例关键字 () do
    @tags: [关键字标签]
    return "loaded"
end
'''
    executor = DSLExecutor(enable_hooks=False, enable_tracking=False)
    executor.enable_hooks = True
    monkeypatch.setenv("PYTEST_DSL_KEEP_VARIABLES", "1")
    hook = SimpleNamespace(
        dsl_list_cases=lambda: [[{"id": "platform_case"}]],
        dsl_load_content=lambda dsl_id: [remote_case] if dsl_id == "platform_case" else [],
    )
    executor.hook_manager = SimpleNamespace(pm=SimpleNamespace(hook=hook))

    ast, errors = parse_with_error_handling('result = [平台用例关键字]')
    assert errors == []
    executor.execute(ast)
    assert executor.test_context.get("result") == "loaded"
    info = keyword_manager.get_keyword_info("平台用例关键字")
    assert info["tags"] == {"关键字标签"}
    assert info["category"] == "用户关键字"

    ast, errors = parse_with_error_handling(
        '@import: "platform_case"\nresult = [平台用例关键字]'
    )
    assert errors == []
    executor.execute(ast)
    assert executor.test_context.get("result") == "loaded"
    imported = keyword_manager.get_keyword_info("平台用例关键字")
    assert imported["tags"] == {"关键字标签", "用例标签"}
    assert imported["category"] == "用例分类"


def test_description_does_not_create_return_contract(cleanup_keywords):
    description = "关键字文档示例\nReturns:\n    example: 文档示例"
    content = f'''
function 多行描述关键字 () do
    @description: """{description}"""
    return 42
end
'''
    custom_keyword_manager.register_keyword_from_dsl_content(content)

    info = keyword_manager.get_keyword_info("多行描述关键字")
    assert info["func"].__doc__ == description
    assert info["returns"] is None
    assert keyword_manager.execute("多行描述关键字") == 42


def test_invalid_metadata_does_not_partially_load_resource(
    tmp_path, cleanup_keywords, capsys
):
    resource = tmp_path / "invalid.resource"
    content = '''function 无效返回声明 () do
    @returns: ["int"]
    return 1
end
function 后续关键字 () do
    return 2
end
'''
    resource.write_text(content, encoding="utf-8")

    with pytest.raises(ValueError, match="第 2 行"):
        custom_keyword_manager.load_resource_file(str(resource))
    with pytest.raises(ValueError, match="第 2 行"):
        custom_keyword_manager.register_keyword_from_dsl_content(content)
    assert KeywordLoader().scan_project_custom_keywords(str(tmp_path)) == {}
    assert "第 2 行" in capsys.readouterr().out
    assert keyword_manager.get_keyword_info("后续关键字") is None
    assert str(resource) not in custom_keyword_manager.resource_cache

    resource.write_text(content.replace('["int"]', '"int"'), encoding="utf-8")
    custom_keyword_manager.load_resource_file(str(resource))
    assert keyword_manager.execute("无效返回声明") == 1
    assert keyword_manager.execute("后续关键字") == 2


def test_list_cli_filters_and_groups_resource_metadata(
    tmp_path, cleanup_keywords, monkeypatch, capsys
):
    resource = tmp_path / "cli.resource"
    resource.write_text('''
@category: "业务/订单"
function 列表分类关键字 () do
    @tags: [列表测试]
    @description: "检查 CLI 分类筛选"
    @returns: "int"
    return 1
end
''', encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(keyword_lister, "_project_custom_keywords", None)
    monkeypatch.setattr(sys, "argv", [
        "pytest-dsl-list", "--format", "text", "--functional-category", "业务/订单",
        "--tags", "列表测试", "--group-by", "functional",
    ])

    main_list_keywords()

    output = capsys.readouterr().out
    assert "=== 业务 ===" in output
    assert "  -- 订单 --" in output
    assert "关键字: 列表分类关键字" in output
    assert "说明: 检查 CLI 分类筛选" in output
    assert "返回类型: int" in output

    sys.argv[2] = "json"
    main_list_keywords()
    records = json.loads(capsys.readouterr().out)["keywords"]
    assert [record["name"] for record in records] == ["列表分类关键字"]
    assert records[0]["returns"] == {"type": "int", "description": ""}


def test_validator_handles_custom_keyword_metadata():
    valid_dsl = '''
@name: "元信息校验通过"
@description: "测试自定义关键字元数据校验"

function 校验关键字 (参数) do
    @tags: [工具, 校验]
    @category: "业务/校验"
    @description: "校验辅助函数"
    @returns: "str"

    return "${参数}"
end

x = [校验关键字], 参数: "ok"
'''
    validator = DSLValidator()
    is_valid, issues = validator.validate(valid_dsl)
    assert is_valid is True
    assert validator.errors == []

    empty_tags_dsl = '''
@name: "空标签警告"
@description: "测试空标签和空描述警告"

function 空元信息关键字 () do
    @tags: []
    @tags: ["   "]
    @description: ""

    return "done"
end

y = [空元信息关键字]
'''
    validator2 = DSLValidator()
    is_valid2, issues2 = validator2.validate(empty_tags_dsl)
    assert is_valid2 is True
    warning_messages = [w.message for w in validator2.warnings]
    assert sum("空元信息关键字" in msg and "@tags" in msg for msg in warning_messages) == 2
    assert any("空元信息关键字" in msg and "@description" in msg for msg in warning_messages)
