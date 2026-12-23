export const creationStyles = ['OUTFIT_COLLAGE', 'REALISTIC_MODEL']
export const styles = {
  PIXEL_AVATAR: { name: '像素人物', mode: 'HYBRID', hint: '用像素人物试穿这套衣服。' },
  OUTFIT_COLLAGE: { name: '单品拼贴', mode: 'COMPOSITION', hint: '使用衣物原图排版，不调用付费图像模型。' },
  REALISTIC_MODEL: { name: '真人模特', mode: 'HYBRID', hint: '用写实模特呈现上身效果。' },
}

export const statusLabels = { PENDING: '排队中', PROCESSING: '生成中', SUCCESS: '已完成', FAILED: '生成失败' }
export const waiting = task => ['PENDING', 'PROCESSING'].includes(task?.status)
export function autoCompose(plan, style, task, pending) {
  return style === 'OUTFIT_COLLAGE' && styles[style].mode === 'COMPOSITION' &&
    !task && !pending && !unavailable(plan, style)
}
export const canCompose = task =>
  task?.style !== 'PIXEL_AVATAR' && task?.status === 'SUCCESS' && task.implementation === 'HYBRID' && !!task.subjectImageUrl

export function unavailable(plan, style) {
  if (!creationStyles.includes(style)) return '该风格仅支持查看历史图片。'
  const items = plan?.items
  if (!plan?.id || !items?.length) return '当前推荐没有可用单品，请重新选择搭配。'
  if (items.some(i => i.source !== 'owned')) return '这套搭配包含非本人衣橱单品，请仅使用已拥有的衣物。'
  if (items.some(i => !i.id || !i.available) || new Set(items.map(i => i.id)).size !== items.length)
    return '单品已失效或重复，请重新推荐。'
  if (!plan.recommendationVersion) return '当前推荐缺少方案版本，暂时无法生成效果图。'
  const max = 10
  return items.length > max ? '此风格最多支持 ' + max + ' 件衣物，请调整搭配。' : ''
}

export function buildVisualization(plan, style, forceRegenerate = false) {
  const reason = unavailable(plan, style)
  if (reason) throw Error(reason)
  // The verified puffer photo touches the frame. Preserve its full white background
  // instead of applying the generic empty-border heuristic to the product.
  const puffer = style === 'OUTFIT_COLLAGE' && plan.items.find(i => i.pixelId === 'white_puffer_jacket')
  return {
    recommendationId: plan.id,
    recommendationVersion: plan.recommendationVersion,
    garmentIds: plan.items.map(item => item.id),
    style,
    implementation: styles[style].mode,
    ...(puffer ? { subjectMasks: { [puffer.id]: [[0,0], [1,0], [1,1], [0,1]] } } : {}),
    ...(style === 'REALISTIC_MODEL' ? { modelConsistency: 'PROMPT' } : {}),
    forceRegenerate,
  }
}

export function matchesTask(task, body) {
  return task.recommendationId === body.recommendationId &&
    task.recommendationVersion === body.recommendationVersion &&
    task.style === body.style && task.implementation === body.implementation &&
    task.garmentIds?.length === body.garmentIds.length &&
    body.garmentIds.every(id => task.garmentIds.includes(id))
}

export const notDeployed = '穿搭效果图服务暂未开放，请稍后再试。'

export function visualizationError(error, operation) {
  const { status, code } = error
  if (status === 401) return '登录已失效，请重新登录。'
  if (status === 403) return '当前账号无权访问这项内容。'
  if (status === 404) {
    if (operation === 'history' || (operation === 'create' && !code)) return notDeployed
    if (operation === 'detail') return '任务不存在或不可访问，请刷新历史记录。'
    if (operation === 'plan') return '推荐不存在或已失效。'
    return error.message || '任务或衣物素材不可访问。'
  }
  if (status === 429) return '排队任务过多，请稍后再试。'
  if (error.kind === 'network') return '网络连接异常，请检查连接。'
  return error.message || '暂时无法读取效果图，请稍后重试。'
}

export function taskFailure(task) {
  const { code, message } = task.error || {}
  if (code === 'PROVIDER_NOT_CONFIGURED') return '人物效果图服务尚未配置，可以切换到单品拼贴。'
  if (code === 'INTERRUPTED' || code === 'PROVIDER_TIMEOUT') {
    return (message || '服务中断，生成结果未确认。') + ' 请先核对历史与费用，不会自动重试。'
  }
  if (code === 'DAILY_LIMIT') return '今日图像调用额度已用完。' + (message || '')
  return message || code || '生成失败，请查看任务记录。'
}
