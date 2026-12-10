export function createItemFields(item = {}) {
  return {
    name: item.name ?? '', category: item.category ?? '', color: item.color ?? '',
    warmth: item.warmth ?? '', visibility: item.visibility || 'private',
    season: [...(item.season || [])], style: [...(item.style || [])], occasion: [...(item.occasion || [])],
    colors: [...(item.colors || [])], material: item.material ?? '', pattern: item.pattern ?? '',
  }
}

export function itemFieldValues(fields) {
  return {
    ...fields,
    name: fields.name.trim(),
    color: fields.color.trim() || null,
    warmth: fields.warmth === '' ? null : Number(fields.warmth),
    material: fields.material.trim() || null,
    pattern: fields.pattern.trim() || null,
    colors: [...fields.colors],
    season: [...fields.season],
    style: [...fields.style],
    occasion: [...fields.occasion],
  }
}

const fields = {
  name: '名称', category: '分类', color: '主色', colors: '辅助配色', warmth: '保暖度',
  season: '季节', style: '风格', occasion: '场合', material: '材质', pattern: '图案',
}
export const itemFieldLabel = key => fields[key] || key
