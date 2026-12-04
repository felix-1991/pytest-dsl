import ply.lex as lex
import re

# 保留字（关键字）
reserved = {
    'do': 'DO',
    'end': 'END',
    'retry': 'RETRY',  # 重试块
    'every': 'EVERY',  # 重试间隔
    'until': 'UNTIL',  # 重试成功条件
    'times': 'RETRY_TIMES',  # 可读性修饰词: retry 3 times
    'for': 'FOR',
    'in': 'IN',
    'range': 'RANGE',
    'using': 'USING',  # Add new keyword for data-driven testing
    'True': 'TRUE',    # 添加布尔值支持
    'False': 'FALSE',   # 添加布尔值支持
    'null': 'NULL',     # 添加空值字面量支持
    'None': 'NONE',     # 添加Python风格空值字面量支持
    'return': 'RETURN',  # 添加return关键字支持
    'else': 'ELSE',   # 添加else关键字支持
    'elif': 'ELIF',   # 添加elif关键字支持
    'if': 'IF',  # 添加if关键字支持
    'as': 'AS',   # 添加as关键字支持，用于远程关键字别名
    'function': 'FUNCTION',  # 添加function关键字支持，用于自定义关键字定义
    'teardown': 'TEARDOWN',   # 添加teardown关键字支持，用于清理操作
    'break': 'BREAK',  # 添加break关键字支持，用于循环控制
    'continue': 'CONTINUE',  # 添加continue关键字支持，用于循环控制
    'and': 'AND',  # 添加逻辑与运算符
    'or': 'OR',    # 添加逻辑或运算符
    'not': 'NOT'   # 添加逻辑非运算符
}

# token 名称列表
tokens = [
    'ID',
    'NUMBER',
    'EQUALS',
    'STRING',
    'DATE',
    'LPAREN',
    'RPAREN',
    'LBRACKET',
    'INDEX_LBRACKET',
    'RBRACKET',
    'LBRACE',    # 左大括号 {，用于字典字面量
    'RBRACE',    # 右大括号 }，用于字典字面量
    'COLON',
    'COMMA',
    'PLACEHOLDER',
    'DOLLAR_VARIABLE',
    'NAME_KEYWORD',
    'DESCRIPTION_KEYWORD',
    'TAGS_KEYWORD',
    'CATEGORY_KEYWORD',
    'RETURNS_KEYWORD',
    'AUTHOR_KEYWORD',
    'DATE_KEYWORD',
    'DATA_KEYWORD',  # Add new token for @data keyword
    'IMPORT_KEYWORD',   # 添加@import关键字
    'REMOTE_KEYWORD',   # 添加@remote关键字
    'GT',        # 大于 >
    'LT',        # 小于 <
    'GE',        # 大于等于 >=
    'LE',        # 小于等于 <=
    'EQ',        # 等于 ==
    'NE',        # 不等于 !=
    'PLUS',      # 加法 +
    'MINUS',     # 减法 -
    'TIMES',     # 乘法 *
    'DIVIDE',    # 除法 /
    'MODULO',    # 模运算 %
    'PIPE',      # 管道符 |，用于远程关键字调用
    'DOT',       # 点号 .，用于表达式属性访问
] + list(reserved.values())

# 正则表达式定义 token
t_LPAREN = r'\('
t_RPAREN = r'\)'
t_RBRACKET = r'\]'
t_LBRACE = r'\{'
t_RBRACE = r'\}'
t_COLON = r':'
t_COMMA = r','
t_EQUALS = r'='
t_GT = r'>'
t_LT = r'<'
t_GE = r'>='
t_LE = r'<='
t_EQ = r'=='
t_NE = r'!='
t_PLUS = r'\+'
t_MINUS = r'-'
t_TIMES = r'\*'
t_DIVIDE = r'/'
t_MODULO = r'%'
t_DOT = r'\.'


def t_LBRACKET(t):
    r'\['
    if t.lexpos > 0:
        prev_char = t.lexer.lexdata[t.lexpos - 1]
        if (prev_char.isalnum() or prev_char == '_' or
                prev_char in (']', ')', '}')):
            prefix = t.lexer.lexdata[:t.lexpos]
            match = re.search(r'[a-zA-Z_\u4e00-\u9fa5][a-zA-Z0-9_\u4e00-\u9fa5]*$', prefix)
            preceding_word = match.group(0) if match else None
            if preceding_word not in reserved:
                t.type = 'INDEX_LBRACKET'
    return t


def _find_placeholder_end(text, start):
    """找到从 start 开始的 ${...} 占位符结束位置。"""
    depth = 1
    index = start + 2
    quote = None

    while index < len(text):
        char = text[index]

        if quote:
            if char == '\\':
                index += 2
                continue
            if char == quote:
                quote = None
        else:
            if char in ("'", '"'):
                quote = char
            elif text.startswith('${', index):
                depth += 1
                index += 2
                continue
            elif char == '}':
                depth -= 1
                if depth == 0:
                    return index + 1

        index += 1

    return None


def _count_line_breaks(text):
    """统计 LF、CRLF、CR 三类换行序列。"""
    return len(re.findall(r'\r\n|\r|\n', text))


def t_PLACEHOLDER(t):
    r'\$\{'
    end = _find_placeholder_end(t.lexer.lexdata, t.lexpos)
    if end is None:
        if hasattr(t.lexer, 'dsl_errors'):
            t.lexer.dsl_errors.append({
                'kind': 'lexer',
                'error_type': 'UNCLOSED_PLACEHOLDER',
                'line': t.lineno,
                'position': t.lexpos,
                'token_value': '${',
            })
        else:
            print(f"词法错误：第 {t.lineno} 行，变量占位符未闭合")
        return None

    t.value = t.lexer.lexdata[t.lexpos:end]
    t.lexer.lineno += _count_line_breaks(t.value)
    t.lexer.lexpos = end
    return t


def t_DOLLAR_VARIABLE(t):
    r'\$[a-zA-Z_\u4e00-\u9fa5][a-zA-Z0-9_\u4e00-\u9fa5]*'
    t.value = t.value[1:]
    return t

# 添加管道符的正则表达式定义
t_PIPE = r'\|'


# 添加@remote关键字的token规则
def t_REMOTE_KEYWORD(t):
    r'@remote'
    return t


def t_DATE(t):
    r'\d{4}-\d{2}-\d{2}(\s+\d{2}:\d{2}:\d{2})?'
    return t


def t_ID(t):
    r'[a-zA-Z_\u4e00-\u9fa5][a-zA-Z0-9_\u4e00-\u9fa5]*'
    t.type = reserved.get(t.value, 'ID')
    return t


def t_STRING(t):
    r"""(\'\'\'[\s\S]*?\'\'\'|\"\"\"[\s\S]*?\"\"\"|'[^']*'|\"[^\"]*\")"""
    # 处理单引号和双引号的多行/单行字符串
    if t.value.startswith("'''") or t.value.startswith('"""'):
        # 对于多行字符串，需要正确更新行号
        original_value = t.value
        t.value = t.value[3:-3]  # 去掉三引号
        
        # 计算多行字符串包含的换行符数量，更新词法分析器的行号
        newlines = _count_line_breaks(original_value)
        if newlines > 0:
            t.lexer.lineno += newlines
    else:
        t.value = t.value[1:-1]  # 去掉单引号或双引号
    return t

# 定义以 @ 开头的关键字的 token 规则


def t_NAME_KEYWORD(t):
    r'@name'
    return t


def t_DESCRIPTION_KEYWORD(t):
    r'@description'
    return t


def t_TAGS_KEYWORD(t):
    r'@tags'
    return t


def t_CATEGORY_KEYWORD(t):
    r'@category'
    return t


def t_RETURNS_KEYWORD(t):
    r'@returns'
    return t


def t_AUTHOR_KEYWORD(t):
    r'@author'
    return t


def t_DATE_KEYWORD(t):
    r'@date'
    return t


def t_DATA_KEYWORD(t):
    r'@data'
    return t


def t_IMPORT_KEYWORD(t):
    r'@import'
    return t


def t_NUMBER(t):
    r'\d+(\.\d+)?'
    # 如果包含小数点，转换为浮点数；否则转换为整数
    if '.' in t.value:
        t.value = float(t.value)
    else:
        t.value = int(t.value)
    return t


# 忽略常见空白字符。兼容 UTF-8 BOM、网页复制的不间断空格和中文全角空格。
t_ignore = ' \t\ufeff\xa0\u3000'

# 忽略注释
t_ignore_COMMENT = r'\#.*'

# 跟踪行号


def t_newline(t):
    r'(\r\n|\r|\n)+'
    t.lexer.lineno += _count_line_breaks(t.value)

# 错误处理


def t_error(t):
    char = t.value[0]
    error_type = 'ILLEGAL_CHAR'
    if char in ("'", '"'):
        error_type = 'UNCLOSED_STRING'

    if hasattr(t.lexer, 'dsl_errors'):
        t.lexer.dsl_errors.append({
            'kind': 'lexer',
            'error_type': error_type,
            'line': t.lineno,
            'position': t.lexpos,
            'token_value': char,
        })
    else:
        if error_type == 'UNCLOSED_STRING':
            print(f"词法错误：第 {t.lineno} 行，字符串未闭合")
        else:
            print(f"词法错误：第 {t.lineno} 行，非法字符 {char!r}")
    t.lexer.skip(1)

# 模块接口


def get_lexer():
    lexer = lex.lex()
    lexer.dsl_errors = []
    return lexer
