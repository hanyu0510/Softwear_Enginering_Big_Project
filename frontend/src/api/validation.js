export function validEmail(email) {
  const [local, domain] = email.split('@')
  return email.length <= 254 && !!domain && local.length <= 64 &&
    !local.startsWith('.') && !local.endsWith('.') && !local.includes('..') &&
    /^[a-z0-9.!#$%&'*+/=?^_{|}~-]+@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$/i.test(email.replaceAll('\x60', '_')) &&
    domain.split('.').every(label => label.length <= 63) && !domain.includes('\x60')
}

export function passwordError(value) {
  const length = Array.from(value).length
  if (length > 128) return '最多允许 128 个字符'
  const errors = []
  if (length < 8) errors.push('至少需要 8 个字符')
  if (!/[A-Z]/.test(value)) errors.push('缺少大写字母')
  if (!/[a-z]/.test(value)) errors.push('缺少小写字母')
  if (!/[0-9]/.test(value)) errors.push('缺少数字')
  if (/[\s\u001c-\u001f\u0085]/u.test(value)) errors.push('不能包含空白字符')
  return errors.join('，')
}
