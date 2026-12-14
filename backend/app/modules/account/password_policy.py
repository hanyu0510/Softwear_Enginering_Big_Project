"""New-password rules only; existing credentials are verified without rewriting."""
import re
from pydantic_core import PydanticCustomError

PASSWORD_POLICY = {
    'minLength': 8,
    'maxLength': 128,
    'requireUppercase': True,
    'requireLowercase': True,
    'requireDigit': True,
    'allowWhitespace': False,
}
PASSWORD_RULE_MESSAGES = {
    'too_short': '至少需要8个字符',
    'too_long': '最多允许128个字符',
    'uppercase': '缺少大写字母',
    'lowercase': '缺少小写字母',
    'digit': '缺少数字',
    'whitespace': '不能包含空白字符',
}


def validate_new_password(value: str) -> str:
    rules = []
    if len(value) > PASSWORD_POLICY['maxLength']:
        # Reject oversized input before scanning its contents.
        rules.append('too_long')
    else:
        if len(value) < PASSWORD_POLICY['minLength']:
            rules.append('too_short')
        if not re.search(r'[A-Z]', value):
            rules.append('uppercase')
        if not re.search(r'[a-z]', value):
            rules.append('lowercase')
        if not re.search(r'[0-9]', value):
            rules.append('digit')
        if any(char.isspace() or char == '\ufeff' for char in value):
            rules.append('whitespace')
    if rules:
        # Only fixed rule identifiers enter the error context, never the password.
        raise PydanticCustomError('password_policy', '新密码不符合要求', {'rules': tuple(rules)})
    return value
