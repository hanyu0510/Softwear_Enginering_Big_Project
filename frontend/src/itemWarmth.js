const levels = { 1: '轻薄', 2: '稍薄', 3: '适中', 4: '保暖', 5: '厚实保暖' }

export function itemWarmthLabel(value, fallback = '未设置') {
  return Object.hasOwn(levels, value) ? `${value} · ${levels[value]}` : fallback
}
