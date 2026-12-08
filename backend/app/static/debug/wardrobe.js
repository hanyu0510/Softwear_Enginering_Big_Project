const dictionaries = {
  categories: ['tops', 'bottoms', 'outerwear', 'dress', 'shoes', 'bag', 'accessory', 'other'],
  seasons: ['spring', 'summer', 'autumn', 'winter'],
  styles: ['minimal', 'street', 'sweet', 'formal', 'casual', 'vintage', 'sporty'],
  occasions: ['commute', 'date', 'travel', 'casual', 'formal', 'party', 'sport'],
}

const labels = {
  tops: '上装', bottoms: '下装', outerwear: '外套', dress: '连衣裙/套装', shoes: '鞋',
  bag: '包', accessory: '配饰', other: '其他', spring: '春', summer: '夏', autumn: '秋',
  winter: '冬', minimal: '极简', street: '街头', sweet: '甜美', formal: '正式', casual: '休闲',
  vintage: '复古', sporty: '运动', commute: '通勤', date: '约会', travel: '旅行', party: '聚会', sport: '运动',
}

const $ = (selector) => document.querySelector(selector)
const state = {
  imageFile: null,
  blobUrls: new Set(),
  itemsRequestId: 0,
  wishesRequestId: 0,
  outfitsRequestId: 0,
  selectedItemIds: new Set(),
  batchId: null,
}

const chartColors = ['#d85f43', '#247a5a', '#d39b36', '#6d7fab', '#9c6a8d', '#638b82', '#b8764c', '#77736b']
const colorLabels = { white: '白色系', black: '黑色系', gray: '灰色系', beige: '米色系', brown: '棕色系', blue: '蓝色系', red: '红色系', pink: '粉色系', green: '绿色系', yellow: '黄色系', purple: '紫色系', other: '其他' }
const colorSwatches = { white: '#f8f6ef', black: '#272727', gray: '#999793', beige: '#d8c4a8', brown: '#835f45', blue: '#5076a8', red: '#b64c49', pink: '#df9cad', green: '#57876c', yellow: '#d5b24b', purple: '#86689a', other: '#bbb5ac' }

function baseUrl() { return $('#baseUrl').value.trim().replace(/\/$/, '') }
function token() { return $('#token').value.trim() }
function fullUrl(path) { return path.startsWith('http') ? path : `${baseUrl()}${path}` }

function addLog(method, path, status, payload, ok) {
  const entry = document.createElement('article')
  entry.className = `log-entry ${ok ? 'ok' : 'bad'}`
  const requestId = payload?.requestId || '—'
  entry.innerHTML = `<div class="log-head"><span>${method} ${path}</span><span>${status} · ${requestId}</span></div>`
  const pre = document.createElement('pre')
  pre.textContent = payload == null ? '(empty response)' : JSON.stringify(payload, null, 2)
  entry.append(pre)
  $('#logList').prepend(entry)
}

async function api(path, options = {}) {
  const method = options.method || 'GET'
  const headers = new Headers(options.headers || {})
  headers.set('Authorization', `Bearer ${token()}`)
  if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  try {
    const response = await fetch(fullUrl(path), { ...options, headers })
    const payload = response.status === 204 ? null : await response.json().catch(() => ({ message: '响应不是 JSON' }))
    addLog(method, path, response.status, payload, response.ok && (payload?.code ?? 0) === 0)
    if (!response.ok || (payload && payload.code !== 0)) throw new Error(payload?.message || `HTTP ${response.status}`)
    return payload?.data ?? null
  } catch (error) {
    if (!(error instanceof Error)) throw error
    if (error.message === 'Failed to fetch') addLog(method, path, 'NETWORK', { message: error.message }, false)
    throw error
  }
}

function setHealth(ok, text) {
  $('#healthDot').className = `dot ${ok ? 'ok' : 'bad'}`
  $('#healthText').textContent = text
}

function option(value, selected = false) {
  return `<option value="${value}" ${selected ? 'selected' : ''}>${labels[value] || value}</option>`
}

function fillDictionaries() {
  document.querySelectorAll('select[name="category"]').forEach((select) => {
    const initial = select.querySelector('option[value=""]')?.outerHTML || ''
    select.innerHTML = initial + dictionaries.categories.map((v, i) => option(v, !initial && i === 0)).join('')
  })
  document.querySelectorAll('select[name="season"]').forEach((select) => {
    const initial = select.querySelector('option[value=""]')?.outerHTML || ''
    select.innerHTML = initial + dictionaries.seasons.map((v) => option(v, !initial && ['spring', 'autumn'].includes(v))).join('')
  })
  document.querySelectorAll('select[name="style"]').forEach((select, index) => {
    select.innerHTML = dictionaries.styles.map((v) => option(v, index === 0 && v === 'minimal')).join('')
  })
  document.querySelectorAll('select[name="occasion"]').forEach((select, index) => {
    select.innerHTML = dictionaries.occasions.map((v) => option(v, index === 0 && v === 'casual')).join('')
  })
  document.querySelectorAll('select[name="sceneTags"]').forEach((select) => {
    select.innerHTML = dictionaries.occasions.map((v) => option(v, v === 'commute')).join('')
  })
  $('#outfitSceneFilter').innerHTML = '<option value="">全部场景</option>' + dictionaries.occasions.map((v) => option(v)).join('')
}

function selectedValues(select) { return [...select.selectedOptions].map((entry) => entry.value) }

async function authenticatedImage(element, path) {
  if (!path) return
  try {
    const response = await fetch(fullUrl(path), { headers: { Authorization: `Bearer ${token()}` } })
    if (!response.ok) return
    const url = URL.createObjectURL(await response.blob())
    state.blobUrls.add(url)
    const img = document.createElement('img')
    img.src = url
    img.alt = ''
    element.replaceChildren(img)
  } catch (_) { /* 图片失败不影响接口调试 */ }
}

async function checkHealth() {
  try {
    await api('/health')
    setHealth(true, '服务已连接')
  } catch (error) {
    setHealth(false, error.message)
  }
}

async function uploadImage() {
  const file = $('#imageInput').files[0]
  if (!file) return alert('请先选择图片')
  const body = new FormData()
  body.append('file', file)
  try {
    const data = await api('/api/v1/uploads/image', { method: 'POST', body })
    $('#fileId').value = data.fileId
    $('#recognizeBtn').disabled = false
    $('#batchRecognizeBtn').disabled = false
    await authenticatedImage($('#localPreview'), data.thumbUrl)
  } catch (error) { alert(error.message) }
}

async function recognizeImage() {
  const imageFileId = $('#fileId').value.trim()
  if (!imageFileId) return alert('请先上传图片')
  try {
    const data = await api('/api/v1/ai/recognize', {
      method: 'POST',
      body: JSON.stringify({ imageFileId }),
    })
    alert(`识别流程完成：${data.id}，当前状态 ${data.verify_status}`)
    $('#fileId').value = ''
    $('#recognizeBtn').disabled = true
    $('#batchRecognizeBtn').disabled = true
    await loadItems()
  } catch (error) {
    alert(`${error.message}\n失败记录仍会出现在衣橱列表，可在配置模型后重试。`)
    await loadItems()
  }
}

async function loadQuota() {
  try {
    const data = await api('/api/v1/ai/quota')
    $('#quotaText').textContent = data.liveEnabled
      ? '今天已调用 ' + data.usedToday + '/' + data.dailyLimit + ' 次，还可调用 ' + data.remainingToday + ' 次'
      : '当前使用 ' + data.provider + '，不会消耗真实 API 额度'
  } catch (error) { alert(error.message) }
}

async function recognizeBatch() {
  const imageFileId = $('#fileId').value.trim()
  if (!imageFileId) return alert('请先上传一张包含多件衣物的图片')
  if (!confirm('批量识别会调用一次视觉模型。确定继续吗？')) return
  try {
    const batch = await api('/api/v1/ai/recognize/batch', {
      method: 'POST',
      body: JSON.stringify({ imageFileId }),
    })
    state.batchId = batch.id
    const container = $('#batchResults')
    const fragment = document.createDocumentFragment()
    for (const [index, candidate] of batch.candidates.entries()) {
      const suggestion = candidate.suggestion || {}
      const card = document.createElement('article')
      card.className = 'candidate-card'
      card.dataset.id = candidate.id

      const image = document.createElement('div')
      image.className = 'candidate-image'
      image.textContent = 'IMG'
      const checked = document.createElement('label')
      checked.className = 'candidate-check'
      checked.innerHTML = '<input type="checkbox" name="selected" checked />导入这一件'
      const name = document.createElement('label')
      name.innerHTML = '<span>名称</span><input name="name" maxlength="120" />'
      name.querySelector('input').value = '识别衣物 ' + (index + 1)
      const category = document.createElement('label')
      category.innerHTML = '<span>类别</span><select name="category"></select>'
      category.querySelector('select').innerHTML = dictionaries.categories
        .map((value) => option(value, value === (suggestion.category || 'other'))).join('')
      const color = document.createElement('label')
      color.innerHTML = '<span>颜色</span><input name="color" maxlength="32" />'
      color.querySelector('input').value = suggestion.color || ''
      const warmth = document.createElement('label')
      warmth.innerHTML = '<span>保暖度</span><select name="warmth"><option value="">未填写</option></select>'
      warmth.querySelector('select').innerHTML += [1, 2, 3, 4, 5]
        .map((value) => '<option value="' + value + '" ' + (value === suggestion.warmth ? 'selected' : '') + '>' + value + '</option>').join('')
      const note = document.createElement('p')
      note.className = 'summary'
      note.textContent = '置信度 ' + Math.round(candidate.confidence * 100) + '%，请确认后再导入'
      card.append(image, checked, name, category, color, warmth, note)
      await authenticatedImage(image, candidate.thumbUrl)
      fragment.append(card)
    }
    container.classList.remove('empty')
    container.replaceChildren(fragment)
    $('#confirmBatchBtn').hidden = false
    await loadQuota()
  } catch (error) { alert(error.message) }
}

async function confirmBatch() {
  if (!state.batchId) return
  const candidates = [...document.querySelectorAll('.candidate-card')].map((card) => {
    const warmth = card.querySelector('[name="warmth"]').value
    return {
      candidateId: card.dataset.id,
      selected: card.querySelector('[name="selected"]').checked,
      name: card.querySelector('[name="name"]').value,
      category: card.querySelector('[name="category"]').value,
      color: card.querySelector('[name="color"]').value.trim() || null,
      warmth: warmth ? Number(warmth) : null,
      colors: [], season: [], style: [], occasion: [], visibility: 'private',
    }
  })
  try {
    const data = await api('/api/v1/ai/recognize/batch/' + state.batchId + '/confirm', {
      method: 'POST',
      body: JSON.stringify({ candidates }),
    })
    alert('已导入 ' + data.list.length + ' 件衣物。资料不确定的地方可以继续编辑。')
    state.batchId = null
    $('#batchResults').classList.add('empty')
    $('#batchResults').textContent = '批量识别后，在这里核对并导入'
    $('#confirmBatchBtn').hidden = true
    await Promise.all([loadItems(), loadAudit()])
  } catch (error) { alert(error.message) }
}

async function createManual(event) {
  event.preventDefault()
  const form = new FormData(event.currentTarget)
  const imageFileId = $('#fileId').value.trim()
  if (!imageFileId) return alert('请先上传图片或填写 fileId')
  const warmth = form.get('warmth')
  const payload = {
    name: form.get('name'), category: form.get('category'), color: form.get('color') || null,
    warmth: warmth ? Number(warmth) : null,
    season: selectedValues(event.currentTarget.elements.season),
    style: selectedValues(event.currentTarget.elements.style),
    occasion: selectedValues(event.currentTarget.elements.occasion),
    visibility: form.get('visibility'), imageFileId,
  }
  try {
    await api('/api/v1/items', { method: 'POST', body: JSON.stringify(payload) })
    $('#fileId').value = ''
    $('#recognizeBtn').disabled = true
    await loadItems()
  } catch (error) { alert(error.message) }
}

function button(text, action, id, danger = false) {
  const element = document.createElement('button')
  element.type = 'button'
  element.textContent = text
  element.dataset.action = action
  element.dataset.id = id
  if (danger) element.className = 'danger'
  return element
}

async function renderItems(items, requestId) {
  const list = $('#itemList')
  if (!items.length) {
    if (requestId !== state.itemsRequestId) return
    list.classList.add('empty')
    list.textContent = '没有符合条件的衣物'
    return
  }
  const fragment = document.createDocumentFragment()
  for (const item of items) {
    const card = $('#itemTemplate').content.firstElementChild.cloneNode(true)
    card.querySelector('h3').textContent = item.name
    const badge = card.querySelector('.badge')
    badge.textContent = item.verify_status
    badge.classList.add(item.verify_status)
    const meta = card.querySelector('.item-meta')
    if (item.category) {
      const categoryButton = button(labels[item.category] || item.category, 'filter-category', item.category)
      categoryButton.className = 'category-filter'
      categoryButton.title = `只看${labels[item.category] || item.category}`
      meta.append(categoryButton)
    } else {
      meta.append(document.createTextNode('未分类'))
    }
    meta.append(document.createTextNode([
      item.color || '未填颜色',
      item.warmth ? `保暖 ${item.warmth}` : '未填保暖度',
      item.visibility === 'public' ? '公开' : '私密',
    ].map((value) => ` · ${value}`).join('')))
    card.querySelector('.item-tags').textContent = [
      item.colors?.length ? `颜色组：${item.colors.join('、')}` : '',
      item.material ? `材质：${item.material}` : '',
      item.pattern ? `图案：${item.pattern}` : '',
      item.season?.length ? `季节：${item.season.map((value) => labels[value] || value).join('、')}` : '',
      item.style?.length ? `风格：${item.style.map((value) => labels[value] || value).join('、')}` : '',
      item.occasion?.length ? `场合：${item.occasion.map((value) => labels[value] || value).join('、')}` : '',
    ].filter(Boolean).join(' ｜ ')
    card.querySelector('.item-id').textContent = item.id
    const actions = card.querySelector('.item-actions')
    actions.append(button('编辑', 'edit', item.id))
    if (item.verify_status === 'pending') actions.append(button('确认', 'confirm', item.id))
    if (item.verify_status === 'failed') actions.append(button('重试识别', 'retry', item.id))
    actions.append(button(item.is_favorite ? '取消常用' : '标为常用', 'favorite', item.id))
    if (item.verify_status === 'confirmed') {
      const selected = state.selectedItemIds.has(item.id)
      actions.append(button(selected ? '移出套装' : '加入套装', 'toggle-outfit', item.id))
      if (selected) card.classList.add('selected-for-outfit')
    }
    actions.append(button('删除', 'delete', item.id, true))
    await authenticatedImage(card.querySelector('.item-image'), item.thumb_url)
    if (requestId !== state.itemsRequestId) return
    fragment.append(card)
  }
  if (requestId !== state.itemsRequestId) return
  list.classList.remove('empty')
  list.replaceChildren(fragment)
}

async function loadItems(event) {
  if (event) {
    event.preventDefault()
    $('#filterForm').elements.page.value = '1'
  }
  const requestId = ++state.itemsRequestId
  const form = new FormData($('#filterForm'))
  const page = Math.max(1, Number(form.get('page') || 1))
  const pageSize = Number(form.get('pageSize') || 10)
  const params = new URLSearchParams({ page: String(page), pageSize: String(pageSize) })
  for (const key of ['category', 'season', 'color', 'keyword']) {
    if (form.get(key)) params.set(key, form.get(key))
  }
  try {
    const data = await api(`/api/v1/items?${params}`)
    if (requestId !== state.itemsRequestId) return
    const pageCount = Math.max(1, Math.ceil(data.total / pageSize))
    $('#itemSummary').textContent = `共 ${data.total} 件 · 第 ${page}/${pageCount} 页 · 当前身份 ${$('#userId').value.trim()}`
    $('#prevPage').disabled = page <= 1
    $('#nextPage').disabled = page >= pageCount
    await renderItems(data.list, requestId)
  } catch (error) { alert(error.message) }
}

async function itemAction(event) {
  const target = event.target.closest('button[data-action]')
  if (!target) return
  const { action, id } = target.dataset
  try {
    if (action === 'filter-category') {
      $('#filterForm').elements.category.value = id
      $('#filterForm').elements.page.value = '1'
      await loadItems()
      return
    } else if (action === 'toggle-outfit') {
      if (state.selectedItemIds.has(id)) state.selectedItemIds.delete(id)
      else state.selectedItemIds.add(id)
      target.textContent = state.selectedItemIds.has(id) ? '移出套装' : '加入套装'
      target.closest('.item-card').classList.toggle('selected-for-outfit', state.selectedItemIds.has(id))
      updateOutfitSelection()
      return
    } else if (action === 'delete') {
      if (!confirm(`确认删除 ${id}？历史记录只做软删除。`)) return
      await api(`/api/v1/items/${id}`, { method: 'DELETE' })
    } else if (action === 'confirm') {
      await api(`/api/v1/items/${id}/confirm`, { method: 'POST' })
    } else if (action === 'retry') {
      await api(`/api/v1/ai/retry/${id}`, { method: 'POST' })
    } else if (action === 'favorite') {
      const current = target.textContent === '取消常用'
      await api(`/api/v1/items/${id}`, { method: 'PATCH', body: JSON.stringify({ is_favorite: !current }) })
    } else if (action === 'edit') {
      const item = await api(`/api/v1/items/${id}`)
      openEditDialog(item)
      return
    }
    await loadItems()
  } catch (error) { alert(error.message) }
}

function setSelected(select, values = []) {
  const selected = new Set(values)
  for (const option of select.options) option.selected = selected.has(option.value)
}

function openEditDialog(item) {
  const form = $('#editForm')
  form.elements.itemId.value = item.id
  form.elements.name.value = item.name || ''
  form.elements.category.value = item.category || ''
  form.elements.color.value = item.color || ''
  form.elements.colors.value = (item.colors || []).join(', ')
  form.elements.warmth.value = item.warmth || ''
  form.elements.material.value = item.material || ''
  form.elements.pattern.value = item.pattern || ''
  form.elements.visibility.value = item.visibility || 'private'
  form.elements.isFavorite.checked = Boolean(item.is_favorite)
  setSelected(form.elements.season, item.season)
  setSelected(form.elements.style, item.style)
  setSelected(form.elements.occasion, item.occasion)
  $('#editDialog').showModal()
}

async function saveEdit(event) {
  event.preventDefault()
  const form = event.currentTarget
  const warmth = form.elements.warmth.value
  const payload = {
    name: form.elements.name.value,
    category: form.elements.category.value || null,
    color: form.elements.color.value.trim() || null,
    colors: form.elements.colors.value.split(/[,，]/).map((value) => value.trim()).filter(Boolean),
    warmth: warmth ? Number(warmth) : null,
    material: form.elements.material.value.trim() || null,
    pattern: form.elements.pattern.value.trim() || null,
    season: selectedValues(form.elements.season),
    style: selectedValues(form.elements.style),
    occasion: selectedValues(form.elements.occasion),
    visibility: form.elements.visibility.value,
    is_favorite: form.elements.isFavorite.checked,
  }
  try {
    await api(`/api/v1/items/${form.elements.itemId.value}`, { method: 'PATCH', body: JSON.stringify(payload) })
    $('#editDialog').close()
    await loadItems()
  } catch (error) { alert(error.message) }
}

async function addWish(event) {
  event.preventDefault()
  const form = event.currentTarget
  const sourceItemId = new FormData(form).get('sourceItemId')
  try {
    await api('/api/v1/wish-items', { method: 'POST', body: JSON.stringify({ source_item_id: sourceItemId }) })
    form.reset()
    await loadWishes()
  } catch (error) { alert(error.message) }
}

async function loadWishes() {
  const requestId = ++state.wishesRequestId
  try {
    const data = await api('/api/v1/wish-items')
    if (requestId !== state.wishesRequestId) return
    const list = $('#wishList')
    if (!data.list.length) {
      list.classList.add('empty')
      list.textContent = '心愿衣橱为空'
      return
    }
    const fragment = document.createDocumentFragment()
    for (const wish of data.list) {
      const card = $('#itemTemplate').content.firstElementChild.cloneNode(true)
      card.querySelector('h3').textContent = wish.snapshot.name
      card.querySelector('.badge').textContent = wish.available ? 'available' : 'unavailable'
      card.querySelector('.item-meta').textContent = [labels[wish.snapshot.category] || wish.snapshot.category || '未分类', wish.snapshot.color || '未填颜色'].join(' · ')
      card.querySelector('.item-id').textContent = `${wish.id} ← ${wish.source_item_id}`
      const actions = card.querySelector('.item-actions')
      if (wish.available) actions.append(button('复制到衣橱', 'copy-wish', wish.id))
      actions.append(button('取消收藏', 'delete-wish', wish.id, true))
      await authenticatedImage(card.querySelector('.item-image'), wish.snapshot.thumb_url)
      if (requestId !== state.wishesRequestId) return
      fragment.append(card)
    }
    if (requestId !== state.wishesRequestId) return
    list.classList.remove('empty')
    list.replaceChildren(fragment)
  } catch (error) { alert(error.message) }
}

async function wishAction(event) {
  const target = event.target.closest('button[data-action]')
  if (!target) return
  try {
    if (target.dataset.action === 'delete-wish') await api(`/api/v1/wish-items/${target.dataset.id}`, { method: 'DELETE' })
    if (target.dataset.action === 'copy-wish') await api(`/api/v1/wish-items/${target.dataset.id}/copy-to-wardrobe`, { method: 'POST' })
    await Promise.all([loadWishes(), loadItems()])
  } catch (error) { alert(error.message) }
}

function updateOutfitSelection() {
  const count = state.selectedItemIds.size
  $('#outfitSelection').textContent = count ? `已选择 ${count} 件：${[...state.selectedItemIds].join('、')}` : '尚未选择'
}

function resetOutfitForm() {
  const form = $('#outfitForm')
  form.reset()
  form.elements.outfitId.value = ''
  form.elements.name.value = '秋日通勤搭配'
  setSelected(form.elements.sceneTags, ['commute'])
  state.selectedItemIds.clear()
  $('#saveOutfitBtn').textContent = '保存套装'
  $('#cancelOutfitEdit').hidden = true
  updateOutfitSelection()
  loadItems()
}

async function saveOutfit(event) {
  event.preventDefault()
  if (state.selectedItemIds.size < 2) return alert('请至少选择两件已确认衣物')
  const form = event.currentTarget
  const outfitId = form.elements.outfitId.value
  const payload = {
    name: form.elements.name.value,
    itemIds: [...state.selectedItemIds],
    sceneTags: selectedValues(form.elements.sceneTags),
  }
  try {
    await api(outfitId ? `/api/v1/saved-outfits/${outfitId}` : '/api/v1/saved-outfits', {
      method: outfitId ? 'PATCH' : 'POST',
      body: JSON.stringify(payload),
    })
    resetOutfitForm()
    await Promise.all([loadOutfits(), loadInsights()])
  } catch (error) { alert(error.message) }
}

function sceneChips(tags) {
  return tags.length ? tags.map((tag) => `<span class="scene-chip">${labels[tag] || tag}</span>`).join('') : '<span class="scene-chip">未分类场景</span>'
}

async function loadOutfits() {
  const requestId = ++state.outfitsRequestId
  const scene = $('#outfitSceneFilter').value
  const query = scene ? `?scene=${encodeURIComponent(scene)}` : ''
  try {
    const data = await api(`/api/v1/saved-outfits${query}`)
    if (requestId !== state.outfitsRequestId) return
    $('#outfitSummary').textContent = `共 ${data.total} 套`
    const list = $('#outfitList')
    if (!data.list.length) {
      list.classList.add('empty')
      list.textContent = '还没有符合条件的套装'
      return
    }
    const fragment = document.createDocumentFragment()
    for (const outfit of data.list) {
      const card = document.createElement('article')
      card.className = 'outfit-card'
      card.innerHTML = `<div class="outfit-card-head"><div><h3></h3><div class="outfit-scenes"></div></div><span class="badge">${outfit.items.length} 件</span></div><div class="outfit-images"></div><p class="item-id"></p><div class="item-actions"></div>`
      card.querySelector('h3').textContent = outfit.name
      card.querySelector('.outfit-scenes').innerHTML = sceneChips(outfit.sceneTags)
      const sourceLabels = { manual: '手动创建', recommendation: '推荐收藏' }
      card.querySelector('.item-id').textContent = `来源：${sourceLabels[outfit.sourceType] || '其他'}`
      const images = card.querySelector('.outfit-images')
      for (const entry of outfit.items.slice(0, 6)) {
        const thumb = document.createElement('div')
        thumb.className = 'outfit-thumb'
        thumb.textContent = entry.available ? 'IMG' : '已失效'
        await authenticatedImage(thumb, entry.snapshot.thumb_url)
        images.append(thumb)
      }
      const actions = card.querySelector('.item-actions')
      actions.append(button('修改', 'edit-outfit', outfit.id))
      actions.append(button('删除', 'delete-outfit', outfit.id, true))
      card.dataset.outfit = JSON.stringify(outfit)
      fragment.append(card)
    }
    if (requestId !== state.outfitsRequestId) return
    list.classList.remove('empty')
    list.replaceChildren(fragment)
  } catch (error) { alert(error.message) }
}

async function outfitAction(event) {
  const target = event.target.closest('button[data-action]')
  if (!target) return
  const card = target.closest('.outfit-card')
  const outfit = JSON.parse(card.dataset.outfit)
  if (target.dataset.action === 'edit-outfit') {
    const form = $('#outfitForm')
    form.elements.outfitId.value = outfit.id
    form.elements.name.value = outfit.name
    setSelected(form.elements.sceneTags, outfit.sceneTags)
    state.selectedItemIds = new Set(outfit.items.filter((entry) => entry.available).map((entry) => entry.itemId))
    $('#saveOutfitBtn').textContent = '保存修改'
    $('#cancelOutfitEdit').hidden = false
    updateOutfitSelection()
    await loadItems()
    form.scrollIntoView({ behavior: 'smooth', block: 'center' })
    return
  }
  if (target.dataset.action === 'delete-outfit') {
    if (!confirm(`确认删除套装“${outfit.name}”？`)) return
    try {
      await api(`/api/v1/saved-outfits/${outfit.id}`, { method: 'DELETE' })
      await Promise.all([loadOutfits(), loadInsights()])
    } catch (error) { alert(error.message) }
  }
}

async function renderSimpleItems(container, items, note) {
  if (!items.length) {
    container.classList.add('empty')
    container.textContent = note
    return
  }
  const fragment = document.createDocumentFragment()
  for (const item of items) {
    const card = $('#itemTemplate').content.firstElementChild.cloneNode(true)
    card.querySelector('h3').textContent = item.name
    card.querySelector('.badge').textContent = labels[item.category] || item.category || '未分类'
    card.querySelector('.item-meta').textContent = [item.color || '未填颜色', ...(item.matchReasons || [])].join(' · ')
    card.querySelector('.item-tags').textContent = item.season?.length ? `季节：${item.season.map((value) => labels[value] || value).join('、')}` : ''
    card.querySelector('.item-id').textContent = item.id
    await authenticatedImage(card.querySelector('.item-image'), item.thumb_url)
    fragment.append(card)
  }
  container.classList.remove('empty')
  container.replaceChildren(fragment)
}

function renderIntent(intent) {
  const entries = []
  if (intent.category) entries.push(`类别：${labels[intent.category] || intent.category}`)
  if (intent.seasons.length) entries.push(`季节：${intent.seasons.map((value) => labels[value] || value).join('、')}`)
  if (intent.occasions.length) entries.push(`场景：${intent.occasions.map((value) => labels[value] || value).join('、')}`)
  if (intent.styles.length) entries.push(`风格：${intent.styles.map((value) => labels[value] || value).join('、')}`)
  if (intent.colorFamily) entries.push(`颜色：${colorLabels[intent.colorFamily] || intent.colorFamily}`)
  if (intent.warmthMin) entries.push(`保暖度不低于 ${intent.warmthMin}`)
  if (intent.warmthMax) entries.push(`保暖度不高于 ${intent.warmthMax}`)
  if (intent.favorite) entries.push('只看常用衣物')
  if (intent.keyword) entries.push(`关键词：${intent.keyword}`)
  const box = $('#searchIntent')
  box.replaceChildren()
  if (!entries.length) {
    const message = document.createElement('span')
    message.textContent = '没有限定条件，将显示全部已确认衣物。'
    box.append(message)
    return
  }
  for (const entry of entries) {
    const chip = document.createElement('span')
    chip.className = 'intent-chip'
    chip.textContent = entry
    box.append(chip)
  }
}

async function smartSearch(event) {
  event.preventDefault()
  const query = new FormData(event.currentTarget).get('query')
  try {
    const data = await api('/api/v1/wardrobe/search/natural', { method: 'POST', body: JSON.stringify({ query }) })
    renderIntent(data.intent)
    $('#searchSummary').textContent = `找到 ${data.total} 件符合条件的衣物`
    await renderSimpleItems($('#searchResults'), data.list, '没有符合条件的衣物')
  } catch (error) { alert(error.message) }
}

async function searchByImage(event) {
  event.preventDefault()
  const itemId = event.currentTarget.elements.itemId.value.trim()
  const imageFileId = $('#fileId').value.trim()
  if (!itemId && !imageFileId) return alert('请填写 item ID，或先在上方上传参考图片')
  const payload = itemId ? { itemId, limit: 20 } : { imageFileId, limit: 20 }
  try {
    const data = await api('/api/v1/wardrobe/search/image', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
    $('#imageSearchSummary').textContent = '找到 ' + data.total + ' 件相似衣物，本次没有调用 AI'
    await renderSimpleItems($('#imageSearchResults'), data.list, '衣橱中没有其他可比较的衣物')
  } catch (error) { alert(error.message) }
}

function issueButton(text, action, data = {}) {
  const element = document.createElement('button')
  element.type = 'button'
  element.textContent = text
  element.dataset.auditAction = action
  for (const [key, value] of Object.entries(data)) element.dataset[key] = value
  return element
}

function issueRow(title, detail) {
  const row = document.createElement('div')
  row.className = 'issue-row'
  const copy = document.createElement('div')
  const heading = document.createElement('strong')
  heading.textContent = title
  const text = document.createElement('p')
  text.textContent = detail
  copy.append(heading, text)
  const actions = document.createElement('div')
  actions.className = 'issue-actions'
  row.append(copy, actions)
  return { row, actions }
}

function renderIssueList(container, rows, emptyText) {
  container.replaceChildren(...rows)
  container.classList.toggle('empty', rows.length === 0)
  if (!rows.length) container.textContent = emptyText
}

async function loadAudit() {
  try {
    const data = await api('/api/v1/wardrobe/audit')
    const summary = data.summary
    const stats = [
      ['疑似重复', summary.duplicatePairs],
      ['资料不完整', summary.incompleteItems],
      ['识别异常', summary.abnormalItems],
      ['图片问题', summary.brokenImages],
      ['未使用上传', summary.orphanUploads],
    ]
    $('#auditStats').innerHTML = stats.map((entry) =>
      '<article class="stat-card"><span>' + entry[0] + '</span><strong>' + entry[1] + '</strong></article>'
    ).join('')

    const duplicates = data.duplicatePairs.map((pair) => {
      const result = issueRow(
        pair.left.name + ' / ' + pair.right.name,
        (pair.matchType === 'exact' ? '图片完全相同' : '图片外观相似') + ' · 相似度 ' + Math.round(pair.similarity * 100) + '%'
      )
      result.actions.append(
        issueButton('保留前一件', 'merge', { keep: pair.left.id, remove: pair.right.id }),
        issueButton('保留后一件', 'merge', { keep: pair.right.id, remove: pair.left.id }),
        issueButton('不是重复', 'ignore', { left: pair.left.id, right: pair.right.id }),
      )
      return result.row
    })
    renderIssueList($('#duplicateIssues'), duplicates, '没有发现重复图片')

    const incomplete = data.incompleteItems.map((entry) => {
      const fieldNames = { category: '类别', color: '颜色', season: '季节', occasion: '场合', warmth: '保暖度' }
      const result = issueRow(entry.item.name, '还缺：' + entry.missingFields.map((field) => fieldNames[field] || field).join('、'))
      result.actions.append(issueButton('补充资料', 'edit', { id: entry.item.id }))
      return result.row
    })
    renderIssueList($('#incompleteIssues'), incomplete, '衣物资料都已补齐')

    const abnormal = data.abnormalItems.map((entry) => {
      const result = issueRow(entry.item.name, entry.reason)
      if (entry.item.verify_status === 'failed') result.actions.append(issueButton('重新识别', 'retry', { id: entry.item.id }))
      return result.row
    })
    for (const entry of data.brokenImages) {
      const parts = []
      if (entry.missingOriginal) parts.push('原图缺失')
      if (entry.missingThumbnail) parts.push('缩略图缺失')
      const result = issueRow(entry.item.name, parts.join('、'))
      result.actions.append(issueButton('用当前上传替换', 'replace', { id: entry.item.id }))
      abnormal.push(result.row)
    }
    renderIssueList($('#abnormalIssues'), abnormal, '识别状态和图片文件都正常')

    const orphans = data.orphanUploads.map((file) => {
      const result = issueRow(file.originalName, Math.max(1, Math.round(file.size / 1024)) + ' KB')
      const label = document.createElement('label')
      label.className = 'candidate-check'
      const checkbox = document.createElement('input')
      checkbox.type = 'checkbox'
      checkbox.name = 'orphan'
      checkbox.value = file.fileId
      label.append(checkbox, '选择清理')
      result.actions.append(label)
      return result.row
    })
    renderIssueList($('#orphanIssues'), orphans, '没有可清理的上传')
    $('#cleanupOrphansBtn').hidden = !orphans.length
  } catch (error) { alert(error.message) }
}

async function auditAction(event) {
  const target = event.target.closest('[data-audit-action]')
  if (!target) return
  try {
    if (target.dataset.auditAction === 'edit') {
      openEditDialog(await api('/api/v1/items/' + target.dataset.id))
      return
    }
    if (target.dataset.auditAction === 'retry') {
      await api('/api/v1/ai/retry/' + target.dataset.id, { method: 'POST' })
    }
    if (target.dataset.auditAction === 'replace') {
      const imageFileId = $('#fileId').value.trim()
      if (!imageFileId) return alert('请先在页面上方上传替换图片')
      if (!confirm('确定用当前上传的图片替换这件衣物的图片吗？')) return
      await api('/api/v1/items/' + target.dataset.id + '/replace-image', {
        method: 'POST',
        body: JSON.stringify({ imageFileId }),
      })
    }
    if (target.dataset.auditAction === 'ignore') {
      await api('/api/v1/wardrobe/duplicates/ignore', {
        method: 'POST',
        body: JSON.stringify({ leftItemId: target.dataset.left, rightItemId: target.dataset.right }),
      })
    }
    if (target.dataset.auditAction === 'merge') {
      if (!confirm('合并后会保留选中的衣物资料，另一件会移入已删除状态。确定继续吗？')) return
      await api('/api/v1/wardrobe/duplicates/merge', {
        method: 'POST',
        body: JSON.stringify({ keepItemId: target.dataset.keep, removeItemId: target.dataset.remove }),
      })
    }
    await Promise.all([loadAudit(), loadItems()])
  } catch (error) { alert(error.message) }
}

async function cleanupSelectedOrphans() {
  const fileIds = [...document.querySelectorAll('input[name="orphan"]:checked')].map((entry) => entry.value)
  if (!fileIds.length) return alert('请先勾选要清理的图片')
  if (!confirm('确定删除选中的 ' + fileIds.length + ' 个未使用图片吗？删除后不能恢复。')) return
  try {
    await api('/api/v1/wardrobe/orphans/cleanup', {
      method: 'POST',
      body: JSON.stringify({ fileIds }),
    })
    await loadAudit()
  } catch (error) { alert(error.message) }
}

function renderBars(container, entries, labelMap = labels, swatches = null) {
  container.replaceChildren()
  const max = Math.max(1, ...entries.map((entry) => entry.count))
  for (const entry of entries) {
    const row = document.createElement('div')
    row.className = 'bar-row'
    const label = document.createElement('span')
    label.className = swatches ? 'color-label' : ''
    if (swatches) label.innerHTML = `<i class="color-swatch" style="background:${swatches[entry.key] || '#bbb5ac'}"></i>${labelMap[entry.key] || entry.key}`
    else label.textContent = labelMap[entry.key] || entry.key
    const track = document.createElement('div')
    track.className = 'bar-track'
    track.innerHTML = `<div class="bar-fill" style="width:${entry.count * 100 / max}%"></div>`
    const value = document.createElement('span')
    value.textContent = `${entry.count} 件`
    row.append(label, track, value)
    container.append(row)
  }
  if (!entries.length) container.textContent = '暂无数据'
}

function renderCategoryDonut(entries, total) {
  let current = 0
  const segments = entries.map((entry, index) => {
    const start = current
    current += entry.ratio
    return `${chartColors[index % chartColors.length]} ${start}% ${current}%`
  })
  $('#categoryDonut').style.background = segments.length ? `conic-gradient(${segments.join(',')})` : '#ded9cf'
  $('#categoryDonut span').textContent = total
  $('#categoryLegend').innerHTML = entries.map((entry, index) => `<div class="legend-row"><i class="legend-dot" style="background:${chartColors[index % chartColors.length]}"></i><span>${labels[entry.key] || (entry.key === 'uncategorized' ? '未分类' : entry.key)}</span><strong>${entry.count}</strong></div>`).join('') || '<span class="summary">暂无数据</span>'
}

async function renderMiniItems(container, items, description) {
  if (!items.length) {
    container.classList.add('empty')
    container.textContent = description
    return
  }
  const fragment = document.createDocumentFragment()
  for (const item of items) {
    const card = document.createElement('article')
    card.className = 'mini-item'
    card.innerHTML = `<div class="mini-item-image">IMG</div><div><h4></h4><p></p></div>`
    card.querySelector('h4').textContent = item.name
    card.querySelector('p').textContent = item.usageCount ? `进入 ${item.usageCount} 个套装` : `${labels[item.category] || item.category || '未分类'} · ${item.color || '未填颜色'}`
    await authenticatedImage(card.querySelector('.mini-item-image'), item.thumb_url)
    fragment.append(card)
  }
  container.classList.remove('empty')
  container.replaceChildren(fragment)
}

async function loadInsights() {
  try {
    const data = await api('/api/v1/wardrobe/insights')
    const summary = data.summary
    renderCategoryDonut(data.categoryDistribution, summary.totalItems)
    renderBars($('#colorBars'), data.colorDistribution, colorLabels, colorSwatches)
    renderBars($('#seasonBars'), data.seasonDistribution)
  } catch (error) { alert(error.message) }
}

function applyIdentity() {
  const user = $('#userId').value.trim()
  $('#token').value = `dev:${user}`
  setHealth(false, `身份已切换为 ${user}`)
  state.selectedItemIds.clear()
  updateOutfitSelection()
  loadItems()
  loadWishes()
  loadOutfits()
  loadAudit()
  loadInsights()
  loadQuota()
}

$('#healthBtn').addEventListener('click', checkHealth)
$('#applyIdentity').addEventListener('click', applyIdentity)
$('#uploadBtn').addEventListener('click', uploadImage)
$('#recognizeBtn').addEventListener('click', recognizeImage)
$('#batchRecognizeBtn').addEventListener('click', recognizeBatch)
$('#confirmBatchBtn').addEventListener('click', confirmBatch)
$('#loadQuotaBtn').addEventListener('click', loadQuota)
$('#createForm').addEventListener('submit', createManual)
$('#filterForm').addEventListener('submit', loadItems)
$('#filterForm').elements.category.addEventListener('change', loadItems)
$('#filterForm').elements.season.addEventListener('change', loadItems)
$('#filterForm').elements.pageSize.addEventListener('change', loadItems)
$('#loadItemsBtn').addEventListener('click', loadItems)
$('#prevPage').addEventListener('click', () => {
  const input = $('#filterForm').elements.page
  input.value = String(Math.max(1, Number(input.value) - 1))
  loadItems()
})
$('#nextPage').addEventListener('click', () => {
  const input = $('#filterForm').elements.page
  input.value = String(Number(input.value) + 1)
  loadItems()
})
$('#itemList').addEventListener('click', itemAction)
$('#editForm').addEventListener('submit', saveEdit)
$('#editClose').addEventListener('click', () => $('#editDialog').close())
$('#editCancel').addEventListener('click', () => $('#editDialog').close())
$('#wishForm').addEventListener('submit', addWish)
$('#loadWishesBtn').addEventListener('click', loadWishes)
$('#wishList').addEventListener('click', wishAction)
$('#outfitForm').addEventListener('submit', saveOutfit)
$('#cancelOutfitEdit').addEventListener('click', resetOutfitForm)
$('#loadOutfitsBtn').addEventListener('click', loadOutfits)
$('#outfitSceneFilter').addEventListener('change', loadOutfits)
$('#outfitList').addEventListener('click', outfitAction)
$('#smartSearchForm').addEventListener('submit', smartSearch)
$('#imageSearchForm').addEventListener('submit', searchByImage)
$('#loadInsightsBtn').addEventListener('click', () => Promise.all([loadAudit(), loadInsights()]))
$('#duplicateIssues').addEventListener('click', auditAction)
$('#incompleteIssues').addEventListener('click', auditAction)
$('#abnormalIssues').addEventListener('click', auditAction)
$('#cleanupOrphansBtn').addEventListener('click', cleanupSelectedOrphans)
$('#clearLog').addEventListener('click', () => $('#logList').replaceChildren())
$('#imageInput').addEventListener('change', (event) => {
  const file = event.target.files[0]
  if (!file) return
  const url = URL.createObjectURL(file)
  state.blobUrls.add(url)
  $('#localPreview').innerHTML = `<img src="${url}" alt="本地图片预览" />`
})
window.addEventListener('beforeunload', () => state.blobUrls.forEach((url) => URL.revokeObjectURL(url)))

$('#baseUrl').value = window.location.origin
fillDictionaries()
checkHealth()
loadItems()
loadWishes()
loadOutfits()
loadAudit()
loadInsights()
loadQuota()
