import sys
import re

import ply.yacc as yacc
from pytest_dsl.core.lexer import tokens


class Node:
    def __init__(self, type, children=None, value=None, line_number=None,
                 column=None):
        self.type = type
        self.children = children if children else []
        self.value = value
        self.line_number = line_number  # 添加行号信息
        self.column = column  # 添加列号信息

    def set_position(self, line_number, column=None):
        """设置节点位置信息"""
        self.line_number = line_number
        self.column = column
        return self

    def get_position_info(self):
        """获取位置信息的字符串表示"""
        if self.line_number is not None:
            if self.column is not None:
                return f"行{self.line_number}:列{self.column}"
            else:
                return f"行{self.line_number}"
        return "位置未知"


# 定义优先级和结合性
# 注意：优先级从低到高，列表越靠后优先级越高
precedence = (
    ('left', 'COMMA'),
    ('left', 'OR'),  # 逻辑或运算符优先级（最低）
    ('left', 'AND'),  # 逻辑与运算符优先级
    ('right', 'NOT'),  # 逻辑非运算符优先级
    ('left', 'IN'),  # 成员运算符优先级
    ('left', 'GT', 'LT', 'GE', 'LE', 'EQ', 'NE'),  # 比较运算符优先级（高于逻辑运算符）
    ('left', 'PLUS', 'MINUS'),  # 加减运算符优先级
    ('left', 'TIMES', 'DIVIDE', 'MODULO'),  # 乘除模运算符优先级
    ('right', 'UMINUS'),  # 一元负号优先级（高于乘除）
    ('left', 'INDEX_ACCESS'),  # 下标和属性访问优先级（最高）
    ('right', 'EQUALS'),
)


def p_start(p):
    '''start : metadata statements teardown
             | metadata statements
             | statements teardown
             | statements'''

    # 获取起始行号
    line_number = getattr(p.slice[1], 'lineno', 1) if len(p) > 1 else 1

    if len(p) == 4:
        p[0] = Node('Start', [p[1], p[2], p[3]], line_number=line_number)
    elif len(p) == 3:
        # 判断第二个元素是teardown还是statements
        if p[2].type == 'Teardown':
            p[0] = Node('Start', [Node('Metadata', [],
                                       line_number=line_number), p[1], p[2]],
                        line_number=line_number)
        else:
            p[0] = Node('Start', [p[1], p[2]], line_number=line_number)
    else:
        # 没有metadata和teardown
        p[0] = Node('Start', [Node('Metadata', [],
                    line_number=line_number), p[1]], line_number=line_number)


def p_metadata(p):
    '''metadata : metadata_items
                | empty'''
    if p[1]:
        p[0] = Node('Metadata', p[1])
    else:
        p[0] = Node('Metadata', [])


def p_empty(p):
    '''empty :'''
    p[0] = None


def p_metadata_items(p):
    '''metadata_items : metadata_item metadata_items
                     | metadata_item'''
    if len(p) == 3:
        p[0] = [p[1]] + p[2]
    else:
        p[0] = [p[1]]


def p_metadata_item(p):
    '''metadata_item : NAME_KEYWORD COLON metadata_value
                    | DESCRIPTION_KEYWORD COLON metadata_value
                    | TAGS_KEYWORD COLON LBRACKET tags_opt RBRACKET
                    | CATEGORY_KEYWORD COLON metadata_value
                    | AUTHOR_KEYWORD COLON metadata_value
                    | DATE_KEYWORD COLON DATE
                    | DATE_KEYWORD COLON STRING
                    | DATA_KEYWORD COLON data_source
                    | IMPORT_KEYWORD COLON STRING
                    | REMOTE_KEYWORD COLON STRING AS ID
                    | REMOTE_KEYWORD COLON STRING AS PLACEHOLDER'''
    if p[1] == '@tags':
        p[0] = Node(p[1], value=p[4])
    elif p[1] == '@data':
        # 对于数据驱动测试，将数据源信息存储在节点中
        data_info = p[3]  # 这是一个包含 file 和 format 的字典
        p[0] = Node(p[1], value=data_info, children=None)
    elif p[1] == '@import':
        # 检查是否是远程导入格式
        p[0] = Node(p[1], value=p[3])
    elif p[1] == '@remote':
        # 对于远程关键字导入，存储URL和别名
        print(f"解析远程关键字导入: URL={p[3]}, 别名={p[5]}")
        p[0] = Node('RemoteImport', value={'url': p[3], 'alias': p[5]})
    else:
        p[0] = Node(p[1], value=p[3])


def p_metadata_value(p):
    '''metadata_value : STRING
                     | ID
                     | NULL
                     | NONE'''
    p[0] = p[1]


def p_tags_opt(p):
    '''tags_opt : tags
                | empty'''
    if p[1]:
        p[0] = p[1]
    else:
        p[0] = []


def p_tags(p):
    '''tags : tag COMMA tags
            | tag'''
    if len(p) == 4:
        p[0] = [p[1]] + p[3]
    else:
        p[0] = [p[1]]


def p_tag(p):
    '''tag : STRING
           | ID
           | NULL
           | NONE'''
    p[0] = Node('Tag', value=p[1])


def p_statements(p):
    '''statements : statement statements
                  | statement'''
    if len(p) == 3:
        p[0] = Node('Statements', [p[1]] + p[2].children)
    else:
        p[0] = Node('Statements', [p[1]])


def p_statement(p):
    '''statement : assignment
                | keyword_call
                | remote_keyword_call
                | loop
                | retry_statement
                | custom_keyword
                | return_statement
                | if_statement
                | break_statement
                | continue_statement'''
    p[0] = p[1]


def p_assignment(p):
    '''assignment : ID EQUALS expression
                 | ID EQUALS keyword_call
                 | ID EQUALS remote_keyword_call'''
    line_number = getattr(p.slice[1], 'lineno', None)

    if isinstance(p[3], Node) and p[3].type == 'KeywordCall':
        p[0] = Node('AssignmentKeywordCall', [p[3]],
                    p[1], line_number=line_number)
    elif isinstance(p[3], Node) and p[3].type == 'RemoteKeywordCall':
        p[0] = Node('AssignmentRemoteKeywordCall', [
                    p[3]], p[1], line_number=line_number)
    else:
        p[0] = Node('Assignment', value=p[1], children=[
                    p[3]], line_number=line_number)


def p_expression(p):
    '''expression : logical_or_expr'''
    p[0] = p[1]


def p_expr_atom(p):
    '''expr_atom : NUMBER
                 | STRING
                 | PLACEHOLDER
                 | DOLLAR_VARIABLE
                 | ID
                 | boolean_expr
                 | null_expr
                 | list_expr
                 | dict_expr
                 | LPAREN expression RPAREN
                 | expr_atom INDEX_LBRACKET expression RBRACKET %prec INDEX_ACCESS
                 | expr_atom DOT ID %prec INDEX_ACCESS'''
    if len(p) == 5 and p.slice[2].type == 'INDEX_LBRACKET':
        access_line = getattr(p.slice[2], 'lineno', None)
        p[0] = Node('IndexAccessExpr', children=[p[1], p[3]],
                    line_number=access_line)
    elif len(p) == 4 and p.slice[2].type == 'DOT':
        access_line = getattr(p.slice[2], 'lineno', None)
        p[0] = Node('PropertyAccessExpr', children=[p[1]], value=p[3],
                    line_number=access_line)
    elif len(p) == 4 and p.slice[1].type == 'LPAREN':
        # 处理括号表达式，直接返回括号内的表达式节点
        p[0] = p[2]
    elif isinstance(p[1], Node):
        p[0] = p[1]
    else:
        # 为基本表达式设置行号信息和类型信息
        expr_line = getattr(p.slice[1], 'lineno', None)

        # 根据token类型创建不同的节点类型
        token_type = p.slice[1].type
        if token_type == 'STRING':
            # 字符串字面量
            expr_node = Node('StringLiteral', value=p[1])
        elif token_type == 'NUMBER':
            # 数字字面量
            expr_node = Node('NumberLiteral', value=p[1])
        elif token_type == 'ID':
            # 变量引用
            expr_node = Node('VariableRef', value=p[1])
        elif token_type == 'DOLLAR_VARIABLE':
            # 兼容旧式 $var 变量引用
            expr_node = Node('VariableRef', value=p[1])
        elif token_type == 'PLACEHOLDER':
            # 变量占位符 ${var}
            expr_node = Node('PlaceholderRef', value=p[1])
        else:
            # 其他类型，保持原来的行为
            expr_node = Node('Expression', value=p[1])

        if expr_line is not None:
            expr_node.set_position(expr_line)
        p[0] = expr_node


def p_boolean_expr(p):
    '''boolean_expr : TRUE
                    | FALSE'''
    p[0] = Node('BooleanExpr', value=True if p[1] == 'True' else False)


def p_null_expr(p):
    '''null_expr : NULL
                 | NONE'''
    p[0] = Node('NullExpr', value=None)


def p_list_expr(p):
    '''list_expr : LBRACKET list_items RBRACKET
                 | LBRACKET RBRACKET'''
    if len(p) == 4:
        p[0] = Node('ListExpr', children=p[2])
    else:
        p[0] = Node('ListExpr', children=[])  # 空列表


def p_list_items(p):
    '''list_items : list_item
                  | list_item COMMA list_items'''
    if len(p) == 2:
        p[0] = [p[1]]
    else:
        p[0] = [p[1]] + p[3]


def p_list_item(p):
    '''list_item : expression'''
    p[0] = p[1]


def p_dict_expr(p):
    '''dict_expr : LBRACE dict_items RBRACE
                 | LBRACE RBRACE'''
    if len(p) == 4:
        p[0] = Node('DictExpr', children=p[2])
    else:
        p[0] = Node('DictExpr', children=[])  # 空字典


def p_dict_items(p):
    '''dict_items : dict_item
                  | dict_item COMMA dict_items'''
    if len(p) == 2:
        p[0] = [p[1]]
    else:
        p[0] = [p[1]] + p[3]


def p_dict_item(p):
    '''dict_item : expression COLON expression'''
    p[0] = Node('DictItem', children=[p[1], p[3]])


def p_loop(p):
    '''loop : FOR ID IN RANGE LPAREN expression COMMA expression RPAREN DO statements END
            | FOR ID IN expression DO statements END
            | FOR ID COMMA ID IN expression DO statements END'''  # noqa: E501
    line_number = getattr(p.slice[1], 'lineno', None)

    if len(p) == 13:
        # 传统range语法: for i in range(0, 5) do ... end
        p[0] = Node('ForRangeLoop', [p[6], p[8], p[11]], p[2], line_number=line_number)
    elif len(p) == 8:
        # 单变量遍历语法: for item in array do ... end
        p[0] = Node('ForItemLoop', [p[4], p[6]], p[2], line_number=line_number)
    else:
        # 双变量遍历语法: for key, value in dict do ... end
        p[0] = Node('ForKeyValueLoop', [p[6], p[8]], {'key_var': p[2], 'value_var': p[4]}, line_number=line_number)


def p_retry_statement(p):
    '''retry_statement : RETRY expression retry_modifiers DO statements END
                       | RETRY expression RETRY_TIMES retry_modifiers DO statements END'''
    line_number = getattr(p.slice[1], 'lineno', None)

    if len(p) == 7:
        count_expr = p[2]
        modifiers = p[3] or []
        body = p[5]
    else:
        count_expr = p[2]
        modifiers = p[4] or []
        body = p[6]

    interval_expr = None
    until_expr = None
    for mod in modifiers:
        if mod['type'] == 'every':
            interval_expr = mod['expr']
        elif mod['type'] == 'until':
            until_expr = mod['expr']

    # children 顺序: [重试次数表达式, 间隔表达式/None, 直到表达式/None, 语句块]
    p[0] = Node('Retry', [count_expr, interval_expr, until_expr, body], line_number=line_number)


def p_retry_modifiers(p):
    '''retry_modifiers : retry_modifier retry_modifiers
                       | retry_modifier
                       | empty'''
    if len(p) == 3:
        p[0] = [p[1]] + (p[2] or [])
    elif len(p) == 2 and p[1]:
        p[0] = [p[1]]
    else:
        p[0] = []


def p_retry_modifier(p):
    '''retry_modifier : EVERY expression
                      | UNTIL expression'''
    mod_type = 'every' if p.slice[1].type == 'EVERY' else 'until'
    p[0] = {'type': mod_type, 'expr': p[2]}


def p_keyword_call(p):
    '''keyword_call : LBRACKET ID RBRACKET COMMA parameter_list
                   | LBRACKET ID RBRACKET'''
    line_number = getattr(p.slice[1], 'lineno', None)

    if len(p) == 6:
        # 对于有参数的关键字调用，尝试获取更精确的行号
        # 优先使用关键字名称的行号，其次是左括号的行号
        keyword_line = getattr(p.slice[2], 'lineno', None)
        if keyword_line is not None:
            line_number = keyword_line

        keyword_node = Node('KeywordCall', [p[5]], p[2],
                            line_number=line_number)

        # 为参数列表中的每个参数也设置行号信息（如果可用）
        if p[5] and isinstance(p[5], list):
            for param in p[5]:
                if (hasattr(param, 'set_position') and
                        not hasattr(param, 'line_number')):
                    # 如果参数没有行号，使用关键字的行号作为默认值
                    param.set_position(line_number)

        p[0] = keyword_node
    else:
        # 对于无参数的关键字调用，也优先使用关键字名称的行号
        keyword_line = getattr(p.slice[2], 'lineno', None)
        if keyword_line is not None:
            line_number = keyword_line
        p[0] = Node('KeywordCall', [[]], p[2], line_number=line_number)


def p_parameter_list(p):
    '''parameter_list : parameter_items'''
    p[0] = p[1]


def p_parameter_items(p):
    '''parameter_items : parameter_item COMMA parameter_items
                     | parameter_item'''
    if len(p) == 4:
        p[0] = [p[1]] + p[3]
    else:
        p[0] = [p[1]]


def p_parameter_item(p):
    '''parameter_item : ID COLON expression'''
    # 获取参数名的行号
    param_line = getattr(p.slice[1], 'lineno', None)
    param_node = Node('ParameterItem', value=p[1], children=[p[3]])

    # 设置参数节点的行号
    if param_line is not None:
        param_node.set_position(param_line)

    p[0] = param_node


def p_teardown(p):
    '''teardown : TEARDOWN DO statements END
                | TEARDOWN DO END'''
    if len(p) == 5:
        # 有statements的teardown块
        p[0] = Node('Teardown', [p[3]])
    else:
        # 空的teardown块，创建一个空的Statements节点
        p[0] = Node('Teardown', [Node('Statements', [])])


def p_data_source(p):
    '''data_source : STRING USING ID'''
    p[0] = {'file': p[1], 'format': p[3]}


def p_custom_keyword(p):
    '''custom_keyword : FUNCTION ID LPAREN param_definitions RPAREN DO keyword_metadata statements END
                      | FUNCTION ID LPAREN param_definitions RPAREN DO statements END'''  # noqa: E501
    line_number = getattr(p.slice[1], 'lineno', None)
    if len(p) == 10:
        p[0] = Node('CustomKeyword', [p[4], p[8], p[7]], p[2],
                    line_number=line_number)
    else:
        p[0] = Node('CustomKeyword', [p[4], p[7]], p[2],
                    line_number=line_number)


def p_keyword_metadata(p):
    '''keyword_metadata : keyword_metadata_items'''
    p[0] = Node('KeywordMetadata', p[1])


def p_keyword_metadata_items(p):
    '''keyword_metadata_items : keyword_metadata_item keyword_metadata_items
                              | keyword_metadata_item'''
    if len(p) == 3:
        p[0] = [p[1]] + p[2]
    else:
        p[0] = [p[1]]


def p_keyword_metadata_item(p):
    '''keyword_metadata_item : TAGS_KEYWORD COLON LBRACKET tags_opt RBRACKET
                             | CATEGORY_KEYWORD COLON metadata_value
                             | DESCRIPTION_KEYWORD COLON metadata_value
                             | RETURNS_KEYWORD COLON metadata_value'''
    line_number = getattr(p.slice[1], 'lineno', None)
    if p[1] == '@tags':
        p[0] = Node('@tags', value=p[4], line_number=line_number)
    else:
        p[0] = Node(p[1], value=p[3], line_number=line_number)


def p_param_definitions(p):
    '''param_definitions : param_def_list
                        | '''
    if len(p) == 2:
        p[0] = p[1]
    else:
        p[0] = []


def p_param_def_list(p):
    '''param_def_list : param_def COMMA param_def_list
                     | param_def'''
    if len(p) == 4:
        p[0] = [p[1]] + p[3]
    else:
        p[0] = [p[1]]


def p_param_def(p):
    '''param_def : ID EQUALS STRING
                | ID EQUALS NUMBER
                | ID EQUALS boolean_expr
                | ID EQUALS null_expr
                | ID'''
    if len(p) == 4:
        default_node = p[3] if isinstance(p[3], Node) else Node(
            'Expression', value=p[3])
        p[0] = Node('ParameterDef', [default_node], p[1])
    else:
        p[0] = Node('ParameterDef', [], p[1])


def p_return_statement(p):
    '''return_statement : RETURN expression'''
    p[0] = Node('Return', [p[2]],
                line_number=getattr(p.slice[1], 'lineno', None))


def p_break_statement(p):
    '''break_statement : BREAK'''
    p[0] = Node('Break', [],
                line_number=getattr(p.slice[1], 'lineno', None))


def p_continue_statement(p):
    '''continue_statement : CONTINUE'''
    p[0] = Node('Continue', [],
                line_number=getattr(p.slice[1], 'lineno', None))


def p_if_statement(p):
    '''if_statement : IF expression DO statements END
                   | IF expression DO statements elif_clauses END
                   | IF expression DO statements ELSE statements END
                   | IF expression DO statements elif_clauses ELSE statements END'''  # noqa: E501
    line_number = getattr(p.slice[1], 'lineno', None)
    if len(p) == 6:
        # if condition do statements end
        p[0] = Node('IfStatement', [p[2], p[4]], None,
                    line_number=line_number)
    elif len(p) == 7:
        # if condition do statements elif_clauses end
        p[0] = Node('IfStatement', [p[2], p[4]] + p[5], None,
                    line_number=line_number)
    elif len(p) == 8:
        # if condition do statements else statements end
        p[0] = Node('IfStatement', [p[2], p[4], p[6]], None,
                    line_number=line_number)
    else:
        # if condition do statements elif_clauses else statements end
        p[0] = Node('IfStatement', [p[2], p[4]] + p[5] + [p[7]], None,
                    line_number=line_number)


def p_elif_clauses(p):
    '''elif_clauses : elif_clause
                    | elif_clause elif_clauses'''
    if len(p) == 2:
        p[0] = [p[1]]
    else:
        p[0] = [p[1]] + p[2]


def p_elif_clause(p):
    '''elif_clause : ELIF expression DO statements'''
    p[0] = Node('ElifClause', [p[2], p[4]], None)


def p_logical_or_expr(p):
    '''logical_or_expr : logical_or_expr OR logical_and_expr
                       | logical_and_expr'''
    if len(p) == 4:
        p[0] = Node('LogicalExpr', [p[1], p[3]], 'or')
    else:
        p[0] = p[1]


def p_logical_and_expr(p):
    '''logical_and_expr : logical_and_expr AND logical_not_expr
                        | logical_not_expr'''
    if len(p) == 4:
        p[0] = Node('LogicalExpr', [p[1], p[3]], 'and')
    else:
        p[0] = p[1]


def p_logical_not_expr(p):
    '''logical_not_expr : NOT logical_not_expr
                        | comparison_expr'''
    if len(p) == 3:
        p[0] = Node('LogicalExpr', [p[2]], 'not')
    else:
        p[0] = p[1]


def p_comparison_expr(p):
    '''comparison_expr : arithmetic_expr comparison_operator arithmetic_expr
                       | arithmetic_expr NOT IN arithmetic_expr
                       | arithmetic_expr'''
    if len(p) == 2:
        p[0] = p[1]
    elif len(p) == 5:
        p[0] = Node('ComparisonExpr', [p[1], p[4]], 'not in')
    else:
        p[0] = Node('ComparisonExpr', [p[1], p[3]], p[2])


def p_comparison_operator(p):
    '''comparison_operator : GT
                           | LT
                           | GE
                           | LE
                           | EQ
                           | NE
                           | IN'''
    operator_map = {
        'GT': '>',
        'LT': '<',
        'GE': '>=',
        'LE': '<=',
        'EQ': '==',
        'NE': '!=',
        'IN': 'in',
    }
    p[0] = operator_map[p.slice[1].type]


def p_arithmetic_expr(p):
    '''arithmetic_expr : additive_expr'''
    p[0] = p[1]


def p_additive_expr(p):
    '''additive_expr : additive_expr PLUS multiplicative_expr
                     | additive_expr MINUS multiplicative_expr
                     | multiplicative_expr'''
    if len(p) == 4:
        operator = '+' if p.slice[2].type == 'PLUS' else '-'
        p[0] = Node('ArithmeticExpr', [p[1], p[3]], operator)
    else:
        p[0] = p[1]


def p_multiplicative_expr(p):
    '''multiplicative_expr : multiplicative_expr TIMES unary_expr
                           | multiplicative_expr DIVIDE unary_expr
                           | multiplicative_expr MODULO unary_expr
                           | unary_expr'''
    if len(p) == 4:
        operator_map = {
            'TIMES': '*',
            'DIVIDE': '/',
            'MODULO': '%',
        }
        p[0] = Node('ArithmeticExpr', [p[1], p[3]],
                    operator_map[p.slice[2].type])
    else:
        p[0] = p[1]


def p_unary_expr(p):
    '''unary_expr : MINUS unary_expr %prec UMINUS
                  | expr_atom'''
    if len(p) == 3:
        unary_line = getattr(p.slice[1], 'lineno', None)
        unary_node = Node('UnaryExpr', children=[p[2]], value='-')
        if unary_line is not None:
            unary_node.set_position(unary_line)
        p[0] = unary_node
    else:
        p[0] = p[1]


# 全局变量用于存储解析错误
_parse_errors = []
_parse_source = ""
_expression_parser = None


TOKEN_LABELS = {
    'COLON': "冒号 ':'",
    'COMMA': "逗号 ','",
    'DO': "关键字 'do'",
    'END': "关键字 'end'",
    'STRING': "字符串",
    'ID': "标识符",
    'DOLLAR_VARIABLE': "变量引用 '$变量名'",
    'EQUALS': "等号 '='",
    'LBRACKET': "左中括号 '['",
    'RBRACKET': "右中括号 ']'",
    'LPAREN': "左括号 '('",
    'RPAREN': "右括号 ')'",
    'LBRACE': "左大括号 '{'",
    'RBRACE': "右大括号 '}'",
    'AND': "逻辑运算符 'and'",
    'OR': "逻辑运算符 'or'",
    'NOT': "逻辑运算符 'not'",
    'IN': "成员运算符 'in'",
    'NAME_KEYWORD': "元信息 '@name'",
    'DESCRIPTION_KEYWORD': "元信息 '@description'",
    'TAGS_KEYWORD': "元信息 '@tags'",
    'CATEGORY_KEYWORD': "元信息 '@category'",
    'RETURNS_KEYWORD': "元信息 '@returns'",
    'AUTHOR_KEYWORD': "元信息 '@author'",
    'DATE_KEYWORD': "元信息 '@date'",
    'DATA_KEYWORD': "元信息 '@data'",
    'IMPORT_KEYWORD': "元信息 '@import'",
    'REMOTE_KEYWORD': "元信息 '@remote'",
}

BLOCK_START_PATTERN = re.compile(
    r'^\s*(if|for|retry|function|teardown)\b.*\bdo\b'
)
BLOCK_END_PATTERN = re.compile(r'^\s*end\b')


def _source_lines(content=None):
    source = _parse_source if content is None else content
    return source.splitlines() or [""]


def _column_from_position(content, position):
    if position is None:
        return None
    last_lf = content.rfind('\n', 0, position)
    last_cr = content.rfind('\r', 0, position)
    line_start = max(last_lf, last_cr) + 1
    return position - line_start + 1


def _line_from_position(content, position):
    if position is None:
        return None
    return len(re.findall(r'\r\n|\r|\n', content[:position])) + 1


def _source_line(content, line):
    lines = _source_lines(content)
    if line is None or line < 1 or line > len(lines):
        return ""
    return lines[line - 1]


def _marker_for_column(source_line, column):
    if not source_line or column is None:
        return ""
    marker_column = max(column, 1)
    return " " * (marker_column - 1) + "^"


def _location_text(line, column):
    if line is None:
        return "文件结尾"
    if column is None:
        return f"第 {line} 行"
    return f"第 {line} 行第 {column} 列"


def _unclosed_block_hint(content):
    stack = []
    for line_number, raw_line in enumerate(_source_lines(content), 1):
        line = raw_line.split('#', 1)[0].strip()
        if not line:
            continue
        if BLOCK_END_PATTERN.match(line):
            if stack:
                stack.pop()
            continue
        match = BLOCK_START_PATTERN.match(line)
        if match:
            stack.append((line_number, match.group(1)))

    return stack[-1] if stack else None


def _syntax_suggestion(token_type, token_value, source_line, column, content,
                       eof=False):
    if eof:
        block_hint = _unclosed_block_hint(content)
        if block_hint:
            line_number, block_type = block_hint
            return (f"第 {line_number} 行开始的 {block_type} 块可能缺少 end，"
                    "请在该块结束位置补一行 `end`。")
        return ("检查文件最后一条语句是否写完整，常见情况是缺少 `end`、"
                "右括号、右中括号、引号或表达式右侧的值。")

    before = source_line[:max((column or 1) - 1, 0)]
    last_bracket_index = before.rfind(']')
    if token_type == 'COLON' and last_bracket_index >= 0:
        between = before[last_bracket_index + 1:]
        if ',' not in between:
            return ("关键字调用带参数时，参数前缺少逗号。"
                    "请改成 `[关键字], 参数名: 参数值`。")

    stripped = source_line.lstrip()
    if token_type == 'STRING' and stripped.startswith('@'):
        return "元信息需要使用冒号，例如 `@name: \"用例名称\"`。"

    if token_type == 'DO':
        return ("`do` 前面的条件或表达式不完整。请检查比较/逻辑运算符"
                "右侧是否缺少值，例如 `if value == 1 do`。")

    if token_type in {'AND', 'OR'}:
        op = str(token_value)
        return (f"逻辑运算符 `{op}` 前后都需要完整表达式。"
                "请删除多余的运算符，或补齐右侧表达式。")

    if token_type == 'END':
        return ("当前 `end` 没有匹配的块，或前面已有语法错误导致解析提前中断。"
                "请优先修复它前面的第一条语法错误。")

    if token_type == 'EQUALS' and stripped.startswith(('if ', 'elif ')):
        return "条件判断里请使用 `==` 表示相等，单个 `=` 只用于变量赋值。"

    return "请优先修改箭头标出的这一列，检查附近是否缺少逗号、冒号、括号、`do` 或 `end`。"


def _lexer_suggestion(error_type):
    if error_type == 'UNCLOSED_STRING':
        return "字符串缺少结束引号，请补上结束引号；多行字符串请使用成对的三引号。"
    if error_type == 'UNCLOSED_PLACEHOLDER':
        return "变量占位符缺少右大括号，请补成 `${变量名}` 或 `${表达式}`。"
    return "该字符不属于 DSL 语法，请删除或改成字符串内容。"


def _build_syntax_error(token=None, eof=False, content=None):
    source = _parse_source if content is None else content
    if eof:
        lines = _source_lines(source)
        line = len(lines)
        column = len(lines[-1]) + 1 if lines else 1
        src_line = lines[-1] if lines else ""
        marker = _marker_for_column(src_line, column)
        message = f"语法错误：文件结尾处仍有未闭合或不完整的语句（{_location_text(line, column)}）。"
        return {
            'kind': 'syntax',
            'message': message,
            'line': line,
            'column': column,
            'position': len(source),
            'token_type': None,
            'token_value': None,
            'source_line': src_line,
            'marker': marker,
            'suggestion': _syntax_suggestion(
                None, None, src_line, column, source, eof=True
            ),
        }

    line = getattr(token, 'lineno', None)
    position = getattr(token, 'lexpos', None)
    if line is None:
        line = _line_from_position(source, position)
    column = _column_from_position(source, position)
    src_line = _source_line(source, line)
    token_type = getattr(token, 'type', None)
    token_value = getattr(token, 'value', None)
    token_label = TOKEN_LABELS.get(token_type, f"`{token_type}`")
    location = _location_text(line, column)
    message = f"语法错误：{location}，{token_label} 出现得不对。"
    marker = _marker_for_column(src_line, column)

    return {
        'kind': 'syntax',
        'message': message,
        'line': line,
        'column': column,
        'position': position,
        'token_type': token_type,
        'token_value': token_value,
        'source_line': src_line,
        'marker': marker,
        'suggestion': _syntax_suggestion(
            token_type, token_value, src_line, column, source
        ),
    }


def _build_lexer_error(raw_error, content):
    position = raw_error.get('position')
    line = raw_error.get('line') or _line_from_position(content, position)
    column = _column_from_position(content, position)
    src_line = _source_line(content, line)
    marker = _marker_for_column(src_line, column)
    error_type = raw_error.get('error_type')
    token_value = raw_error.get('token_value')
    location = _location_text(line, column)

    if error_type == 'UNCLOSED_STRING':
        message = f"词法错误：{location}，字符串未闭合。"
    elif error_type == 'UNCLOSED_PLACEHOLDER':
        message = f"词法错误：{location}，变量占位符未闭合。"
    else:
        message = f"词法错误：{location}，非法字符 {token_value!r}。"

    return {
        'kind': 'lexer',
        'message': message,
        'line': line,
        'column': column,
        'position': position,
        'token_type': raw_error.get('error_type'),
        'token_value': token_value,
        'source_line': src_line,
        'marker': marker,
        'suggestion': _lexer_suggestion(error_type),
    }


def _prepare_lexer(lexer):
    lexer.lineno = 1
    lexer.dsl_errors = []


def _merge_parse_and_lexer_errors(lexer, content):
    lexer_errors = [
        _build_lexer_error(raw_error, content)
        for raw_error in getattr(lexer, 'dsl_errors', [])
    ]
    errors = lexer_errors + _parse_errors
    return sorted(
        errors,
        key=lambda error: (
            error.get('position') is None,
            error.get('position') if error.get('position') is not None else sys.maxsize,
        )
    )


def format_parse_errors(errors, file_path=None):
    """将解析错误格式化成面向 DSL 用户的中文诊断文本。"""
    if not errors:
        return ""

    formatted = []
    for index, error in enumerate(errors, 1):
        prefix = f"{index}. " if len(errors) > 1 else ""
        lines = [f"{prefix}{error.get('message', '未知语法错误')}"]
        if file_path:
            lines.append(f"   文件：{file_path}")

        source_line = error.get('source_line')
        marker = error.get('marker')
        if source_line:
            lines.append(f"   {source_line}")
        if marker:
            lines.append(f"   {marker}")

        suggestion = error.get('suggestion')
        if suggestion:
            lines.append(f"   修改建议：{suggestion}")

        formatted.append("\n".join(lines))

    return "\n\n".join(formatted)


def p_error(p):
    global _parse_errors
    if p:
        _parse_errors.append(_build_syntax_error(p))
        # 不再直接打印，而是存储错误信息
    else:
        _parse_errors.append(_build_syntax_error(eof=True))


def get_parser(debug=False):
    return yacc.yacc(debug=debug)


def get_expression_parser(debug=False):
    """获取只解析表达式片段的 parser。"""
    global _expression_parser

    if debug:
        return yacc.yacc(module=sys.modules[__name__], start='expression',
                         debug=debug, write_tables=False)

    if _expression_parser is None:
        _expression_parser = yacc.yacc(
            module=sys.modules[__name__],
            start='expression',
            debug=False,
            write_tables=False,
            errorlog=yacc.NullLogger()
        )

    return _expression_parser


def parse_with_error_handling(content, lexer=None):
    """带错误处理的解析函数

    Args:
        content: DSL内容
        lexer: 词法分析器实例

    Returns:
        tuple: (AST节点, 错误列表)
    """
    global _parse_errors, _parse_source
    _parse_errors = []  # 清空之前的错误
    _parse_source = content

    if lexer is None:
        from pytest_dsl.core.lexer import get_lexer
        lexer = get_lexer()

    _prepare_lexer(lexer)
    parser = get_parser()
    ast = parser.parse(content, lexer=lexer)

    # 返回AST和错误列表
    return ast, _merge_parse_and_lexer_errors(lexer, content)


def parse_expression_fragment(content, lexer=None):
    """按 DSL 表达式语法解析一段表达式文本。

    Args:
        content: 表达式内容，不包含外层 ``${`` 和 ``}``
        lexer: 词法分析器实例

    Returns:
        tuple: (表达式AST节点, 错误列表)
    """
    global _parse_errors, _parse_source
    _parse_errors = []
    _parse_source = content

    if lexer is None:
        from pytest_dsl.core.lexer import get_lexer
        lexer = get_lexer()

    _prepare_lexer(lexer)
    parser = get_expression_parser()
    ast = parser.parse(content, lexer=lexer)
    return ast, _merge_parse_and_lexer_errors(lexer, content)

# 定义远程关键字调用的语法规则


def p_remote_keyword_call(p):
    '''remote_keyword_call : ID PIPE LBRACKET ID RBRACKET COMMA parameter_list
                          | ID PIPE LBRACKET ID RBRACKET
                          | PLACEHOLDER PIPE LBRACKET ID RBRACKET COMMA parameter_list
                          | PLACEHOLDER PIPE LBRACKET ID RBRACKET'''
    line_number = getattr(p.slice[1], 'lineno', None)
    if len(p) == 8:
        p[0] = Node('RemoteKeywordCall', [p[7]], {
                    'alias': p[1], 'keyword': p[4]},
                    line_number=line_number)
    else:
        p[0] = Node('RemoteKeywordCall', [[]], {
                    'alias': p[1], 'keyword': p[4]},
                    line_number=line_number)
