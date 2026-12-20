(() => {
  'use strict'

  const $ = selector => document.querySelector(selector)
  const $$ = selector => [...document.querySelectorAll(selector)]
  // Same-origin reverse proxies may mount the demo at /outfit-demo/. The server
  // fills this meta value; direct local runs at / keep the root base.
  const DEMO_BASE = (() => {
    const raw = (document.querySelector('meta[name="yida-demo-base"]')?.content || '/').trim()
    return raw === '/' || !raw ? '/' : '/' + raw.replace(/^\/+|\/+$/g, '') + '/'
  })()
  function demoUrl(path) {
    if (!path || typeof path !== 'string') return path
    if (/^[a-z][a-z\d+.-]*:/i.test(path) || path.startsWith('//')) return path
    if (DEMO_BASE === '/') return path.startsWith('/') ? path : '/' + path
    if (path.startsWith(DEMO_BASE)) return path
    return DEMO_BASE + path.replace(/^\/+/, '')
  }
  const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]))
  const CAT_LABEL = { tops: '上装', bottoms: '下装', outerwear: '外套', shoes: '鞋履', bag: '包袋', accessory: '配饰', dress: '连衣裙' }
  const SCENES = { commute: '通勤', date: '约会', travel: '旅行', casual: '休闲', formal: '正式', party: '聚会', sport: '运动' }
  const STYLES = { minimal: '极简', street: '街头', sweet: '甜美', formal: '正式', casual: '休闲', vintage: '复古', sporty: '运动' }
  const CONDITIONS = ['晴', '多云', '雨', '雪', '其他']
  const app = {
    bootstrap: null, wardrobe: [], byId: new Map(), pixel: null, pixelBase: 'A',
    makeup: {}, initialBase: 'A', initialMakeup: null, makeupMaskCache: new Map(),
    selectedLocks: new Set(), currentRun: null, loadingTimer: 0,
    initialGame: null, game: null, imageCache: new Map(), renderToken: 0, realisticMode: 'raw',
    realisticBusy: false, lastExample: null,
  }

  function toast(message) {
    const node = $('#toast')
    node.textContent = message
    node.classList.add('show')
    clearTimeout(toast.timer)
    toast.timer = setTimeout(() => node.classList.remove('show'), 2800)
  }

  async function jsonFetch(url, options) {
    let response
    try {
      response = await fetch(demoUrl(url), { cache: 'no-store', ...options })
    } catch {
      throw new Error('连接不到本地演示服务，请确认服务仍在运行。')
    }
    const data = await response.json().catch(() => null)
    if (!response.ok) {
      const detail = data?.detail
      const message = typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map(x => x.msg).join('；') : `请求未完成（HTTP ${response.status}）`
      throw new Error(message)
    }
    return data
  }

  async function boot() {
    bindEvents()
    try {
      const [bootstrap, pixel] = await Promise.all([
        jsonFetch('/api/demo/bootstrap'),
        jsonFetch('/pixel-catalog.json'),
      ])
      app.bootstrap = bootstrap
      app.wardrobe = bootstrap.wardrobe
      app.byId = new Map(app.wardrobe.map(item => [item.id, item]))
      app.pixel = pixel
      $('#wardrobeCount').textContent = bootstrap.wardrobeCount
      $('#realisticModelName').textContent = bootstrap.realisticModelLabel
      $('#formHelp').textContent = bootstrap.llmEnabled === false
        ? '当前部署已关闭在线大模型，将用本地风格规则解析并选款；仍然支持配饰开关、轮换和换装，不消耗文本模型额度。'
        : `将调用 ${bootstrap.textModel} 解析风格，再按风格、配色、材质与场合选款；天气只做可行性校验，每次生成会轮换搭配。`
      const date = $('#date')
      date.min = bootstrap.today
      date.max = bootstrap.maxDate
      renderExamples()
      renderLockChips()
      renderWardrobe()
      applyExample(bootstrap.examples[0], false)
      const sharedRun = new URLSearchParams(location.search).get('run')
      if (sharedRun) {
        const run = await jsonFetch('/api/demo/run/' + encodeURIComponent(sharedRun))
        app.currentRun = run
        $('#sceneText').value = run.request.sceneText || ''
        $('#styleText').value = run.request.styleText || ''
        $('#city').value = run.request.city || ''
        $('#date').value = run.request.date || ''
        $('#includeAccessories').checked = run.request.includeAccessories !== false
        app.selectedLocks = new Set((run.locks || []).map(item => item.id))
        renderLockChips()
        $('#emptyState').classList.add('hidden')
        $('#loadingState').classList.add('hidden')
        $('#errorState').classList.add('hidden')
        renderRecommendation(run)
        renderOutputs(run)
        initPixelGame(run)
      }
    } catch (error) {
      showError(error.message)
    }
  }

  function bindEvents() {
    $('#briefForm').addEventListener('submit', submitBrief)
    $('#includeAccessories').addEventListener('change', event => {
      if (!event.target.checked) {
        for (const item of app.wardrobe) {
          if (item.category === 'accessory') app.selectedLocks.delete(item.id)
        }
      }
      renderLockChips()
    })
    $('#generateRealistic').addEventListener('click', generateRealistic)
    $('#retryRealistic').addEventListener('click', generateRealistic)
    $('#retryButton').addEventListener('click', submitBrief)
    $('#openWardrobe').addEventListener('click', () => $('#wardrobeDialog').showModal())
    $('#closeWardrobe').addEventListener('click', () => $('#wardrobeDialog').close())
    $('#wardrobeDialog').addEventListener('click', event => { if (event.target === $('#wardrobeDialog')) $('#wardrobeDialog').close() })
    $('#resetGame').addEventListener('click', resetGame)
    for (const id of ['swapTop', 'swapBottom', 'swapShoes', 'swapOuterwear', 'swapAccessory', 'swapBag']) {
      $('#' + id).addEventListener('change', event => {
        const slot = { swapTop: 'top', swapBottom: 'bottom', swapShoes: 'shoes', swapOuterwear: 'outerwear', swapAccessory: 'accessory', swapBag: 'bag' }[id]
        const previousBottom = app.game.bottom
        app.game[slot] = event.target.value || null
        let bootsNotice = ''
        // 专属规则：橄榄绿铆钉堆堆靴是唯一渲染在裤装之上的鞋履；穿着它时
        // 长裤不能露出/叠选。裙子、短裤仍可正常搭配。
        if (isOverPantsBoots(app.game.shoes) && isPantsBottom(app.game.bottom)) {
          if (slot === 'shoes') {
            app.game.bottom = null
            bootsNotice = '铆钉靴专属规则：已自动取下长裤；换下靴子后可重新选择长裤。'
          } else {
            app.game.bottom = previousBottom && !isPantsBottom(previousBottom) ? previousBottom : null
            bootsNotice = '穿橄榄绿铆钉堆堆靴时不能叠穿长裤；裙子、短裤仍可搭配。'
          }
        }
        if (slot === 'shoes') refillGameSelects()
        syncGame()
        if (bootsNotice) toast(bootsNotice)
      })
    }
    $$('[data-realistic-mode]').forEach(button => button.addEventListener('click', () => setRealisticMode(button.dataset.realisticMode)))
  }

  function renderExamples() {
    const container = $('#exampleButtons')
    container.replaceChildren(...app.bootstrap.examples.map((example, index) => {
      const button = document.createElement('button')
      button.type = 'button'
      button.className = 'example-button'
      button.textContent = example.label
      button.addEventListener('click', () => { applyExample(example, true); $('#sceneText').focus() })
      return button
    }))
  }

  function applyExample(example, notify) {
    app.lastExample = example
    $('#sceneText').value = example.sceneText
    $('#styleText').value = example.styleText
    $('#city').value = example.city
    $('#date').value = example.date
    $('#includeAccessories').checked = example.includeAccessories !== false
    app.selectedLocks = new Set(example.locks || [])
    syncLockChips()
    if (notify) toast(`已填入「${example.label}」，可以修改后直接开始。`)
  }

  function renderLockChips() {
    const container = $('#lockChips')
    container.replaceChildren(...app.wardrobe.map(item => {
      const button = document.createElement('button')
      button.type = 'button'
      button.className = 'lock-chip' + (item.pixel_ready ? '' : ' pending')
      button.dataset.id = item.id
      button.title = item.why
      button.textContent = item.name
      if (item.category === 'accessory' && !$('#includeAccessories').checked) {
        button.disabled = true
        button.title = '已关闭配饰开关；打开后可锁定耳饰、项链、帽子或发饰'
      }
      button.addEventListener('click', () => {
        const id = button.dataset.id
        if (app.selectedLocks.has(id)) app.selectedLocks.delete(id)
        else app.selectedLocks.add(id)
        syncLockChips()
      })
      return button
    }))
    syncLockChips()
  }

  function syncLockChips() {
    $$('.lock-chip').forEach(button => button.setAttribute('aria-pressed', String(app.selectedLocks.has(button.dataset.id))))
    $('#lockCount').textContent = `${app.selectedLocks.size} 件已锁`
  }

  function renderWardrobe() {
    const { wardrobeCount, pixelReadyCount, pendingPixelCount } = app.bootstrap
    $('#wardrobeSummary').textContent = pendingPixelCount
      ? `${wardrobeCount} 件已全部导入：${pixelReadyCount} 件已有像素图层，${pendingPixelCount} 件待补游戏图层。`
      : `${wardrobeCount} 件已全部接入换装游戏，A/B/C 三种底模均可使用。`
    $('#wardrobeGrid').innerHTML = app.wardrobe.map(item => `
      <article class="wardrobe-card ${item.pixel_ready ? '' : 'new'}">
        <span class="w-status ${item.pixel_ready ? 'ready' : 'pending'}">${item.pixel_ready ? '已有像素图层' : '待生成游戏图层'}</span>
      <div class="w-img"><img src="${esc(demoUrl(item.image_url))}" alt="${esc(item.name)}" loading="lazy"></div>
        <div class="w-copy"><span class="w-no">${esc(item.number)}</span><span>${esc(CAT_LABEL[item.category])}</span><h4>${esc(item.name)}</h4><p>${esc(item.why)}</p></div>
      </article>`).join('')
  }

  function setLoading(active) {
    const button = $('#submitBrief')
    button.disabled = active
    button.classList.toggle('is-loading', active)
    $('.btn-label').textContent = active ? '正在为你翻衣橱…' : '让衣搭为我搭配'
  }

  function showLoadingState() {
    $('#emptyState').classList.add('hidden')
    $('#errorState').classList.add('hidden')
    $('#recommendation').classList.add('hidden')
    $('#outputs').classList.add('hidden')
    $('#loadingState').classList.remove('hidden')
    const steps = [
      ['正在读懂你的风格小愿望…', 'Qwen 解析场景、风格和情绪词；接着先看风格、配色、材质与场合。'],
      ['正在翻找 43 件衣橱做造型…', '风格优先选款并检查冷热是否合理，天气只做辅助可行性校验。'],
      ['正在把选中的单品排成拼贴…', '真实照片本地合成，不调用图像模型。'],
    ]
    const started = Date.now()
    clearInterval(app.loadingTimer)
    app.loadingTimer = setInterval(() => {
      const elapsed = Date.now() - started
      const step = Math.floor(elapsed / 2100) % steps.length
      $('#loadingTitle').textContent = steps[step][0]
      $('#loadingDetail').textContent = `${steps[step][1]} · 已等待 ${Math.floor(elapsed / 1000)} 秒`
    }, 500)
  }

  function showError(message) {
    clearInterval(app.loadingTimer)
    setLoading(false)
    $('#emptyState').classList.add('hidden')
    $('#loadingState').classList.add('hidden')
    $('#recommendation').classList.add('hidden')
    $('#outputs').classList.add('hidden')
    $('#errorState').classList.remove('hidden')
    $('#errorMessage').textContent = message || '请稍后再试。'
  }

  async function submitBrief(event) {
    event?.preventDefault()
    if ($('#submitBrief').disabled) return
    const body = {
      sceneText: $('#sceneText').value.trim(), styleText: $('#styleText').value.trim(),
      city: $('#city').value.trim(), date: $('#date').value, locks: [...app.selectedLocks],
      includeAccessories: $('#includeAccessories').checked,
    }
    if (!body.sceneText && !body.styleText) {
      toast('先写一句今天的场景或风格吧。')
      $('#sceneText').focus()
      return
    }
    setLoading(true)
    showLoadingState()
    if (window.matchMedia('(max-width: 900px)').matches) $('#resultStage').scrollIntoView({ behavior: 'smooth', block: 'start' })
    try {
      app.currentRun = await jsonFetch('/api/demo/recommend', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
      })
      clearInterval(app.loadingTimer)
      $('#loadingState').classList.add('hidden')
      renderRecommendation(app.currentRun)
      renderOutputs(app.currentRun)
      initPixelGame(app.currentRun)
    } catch (error) {
      showError(error.message)
    } finally {
      setLoading(false)
    }
  }

  function renderRecommendation(run) {
    $('#recommendation').classList.remove('hidden')
    const parsed = run.parsed
    const scene = SCENES[parsed.scene] || '日常'
    const styleTags = (parsed.style_tags || []).map(tag => STYLES[tag] || tag)
    const styleText = parsed.style_note || styleTags.join('、') || '随性自然'
    $('#recTitle').textContent = `你的${scene}穿搭已就位`
    const rotation = run.selectionRotation ? ` · 同条件第 ${run.selectionRotation.attemptNumber} 次生成，轮换选中候选池第 ${run.selectionRotation.poolIndex + 1}/${run.selectionRotation.poolSize} 套` : ''
    const intentCache = run.parseAudit?.cacheHit ? ' · 复用已解析的意图与天气' : ''
    $('#recSub').textContent = `从 ${app.wardrobe.length} 件衣橱里生成 ${run.candidateCount} 套合规候选，精选池 ${run.shortlistCount || 10} 套，本次 ${run.items.length} 件${rotation}${intentCache}${run.cached ? ' · 复用历史结果' : ''}`
    const badge = $('#modelStatus')
    const qwenParsed = run.parseModelStatus === 'qwen'
    const stylePolicy = ['style_policy', 'weather_policy'].includes(run.modelStatus)
    badge.className = `status-badge ${run.modelStatus === 'generated' || stylePolicy ? 'generated' : 'rules'}`
    badge.textContent = stylePolicy
      ? (qwenParsed ? 'Qwen理解 · 风格精选' : '本地规则 · 风格精选')
      : (run.modelStatus === 'generated' ? 'Qwen 精排完成' : '规则搭配（模型降级）')
    const insights = []
    if (run.weather) {
      const weather = run.weather
      insights.push(`<span class="insight-chip weather">☁ <b>${esc(weather.cityName)} · ${esc(weather.date)}</b> ${Math.round(weather.temperatureMinC)}°–${Math.round(weather.temperatureMaxC)}°C · ${esc(weather.condition)}${weather.rainProbability != null ? ` · 降水 ${weather.rainProbability}%` : ''}</span>`)
    } else {
      insights.push('<span class="insight-chip weather">本次未参考实时天气</span>')
    }
    insights.push(`<span class="insight-chip"><b>场景</b> ${esc(scene)} · 步行 ${esc(parsed.scene_attrs.walking)}/5 · 正式度 ${esc(parsed.scene_attrs.formality)}/5</span>`)
    if (run.styleAnalysis) {
      const palette = (run.styleAnalysis.palette || []).join('、') || '中性色'
      insights.push(`<span class="insight-chip"><b>风格分析</b> ${esc(run.styleAnalysis.headline)} · 配色 ${esc(palette)}</span>`)
    } else if (styleTags.length) insights.push(`<span class="insight-chip"><b>风格</b> ${esc(styleTags.join(' / '))}</span>`)
    if (stylePolicy) insights.push(`<span class="insight-chip"><b>配饰开关</b> ${run.includeAccessories ? '开启' : '关闭'} · 包袋不受开关影响</span>`)
    for (const item of run.locks || []) insights.push(`<span class="insight-chip lock">必穿 · ${esc(item.name)}</span>`)
    $('#insightRow').innerHTML = insights.join('')
    $('#outfitItems').innerHTML = run.items.map(item => `
      <article class="outfit-item" title="${item.pixel_ready ? '已有像素图层，可直接进入换装游戏' : '新单品：已有真实照片，游戏图层待生成'}">
      <div class="item-img"><span class="item-no">${esc(item.number)}</span><span class="ready-dot ${item.pixel_ready ? '' : 'pending'}"></span><img src="${esc(demoUrl(item.image_url))}" alt="${esc(item.name)}"></div>
        <p class="item-cat">${esc(CAT_LABEL[item.category] || item.category)}</p><h4>${esc(item.name)}</h4><p class="item-color">${esc(item.color || '')}色 · 暖度 ${item.warmth ?? '—'}/5</p>
      </article>`).join('')
    $('#recReason').textContent = run.reason
    $('#tipsList').innerHTML = (run.tips || []).map(tip => `<span class="tip">✦ ${esc(tip)}</span>`).join('')
    $('#warningList').innerHTML = (run.warnings || []).map(warning => `<div class="warning">${esc(warning)}</div>`).join('')
    const low = parsed.low_confidence_fields || []
    const parsedChips = [
      ['场景', parsed.scene ? `${SCENES[parsed.scene] || parsed.scene} (${parsed.scene})` : '未确定'],
      ['风格标签', styleTags.length ? styleTags.join(' / ') : '无'],
      ['颜色偏好', (parsed.color_family || []).length ? parsed.color_family.join('、') : '未限定'],
      ['室内', parsed.scene_attrs.indoor ? '是' : '否'],
      ['拍照友好', parsed.scene_attrs.photoFriendly ? '是' : '否'],
      ['低置信度字段', low.length ? low.join('、') : '无'],
      ['解析方式', run.parseModelStatus === 'qwen' ? 'Qwen 文本理解' : '本地规则降级'],
      ['模型解析', run.parseAudit?.responseModel ? `${run.parseAudit.responseModel}（服务端实际返回）` : (run.parseAudit?.requestedModel || run.textModel || '未记录')],
      ['精排方式', stylePolicy ? '风格/配色/材质/场合优先，天气仅作可行性校验，并做多样轮换' : (run.modelStatus === 'generated' ? 'Qwen 从候选中选一套' : '规则评分第一名')],
      ['同条件轮换', run.selectionRotation ? `第 ${run.selectionRotation.attemptNumber} 次 · 候选池 ${run.selectionRotation.poolSize} 套` : '旧运行未记录'],
      ['本次耗时', `${(run.durationMs / 1000).toFixed(1)} 秒`],
      ['结果来源', run.cached ? `复用已有推荐（实时生成原本用时 ${((run.originalDurationMs || 0) / 1000).toFixed(1)} 秒）` : '本次实时生成'],
    ]
    $('#parsedContent').innerHTML = parsedChips.map(([key, value]) => `<span><b>${esc(key)}：</b>${esc(value)}</span>`).join('')
  }

  function renderOutputs(run) {
    $('#outputs').classList.remove('hidden')
    const image = $('#collageImage')
    if (run.collageUrl) {
      image.src = demoUrl(run.collageUrl)
      image.classList.remove('hidden')
    } else {
      image.classList.add('hidden')
      image.parentElement.insertAdjacentHTML('beforeend', `<p class="warning">拼贴生成失败：${esc(run.collageError?.message || '未知原因')}</p>`)
    }
    resetRealisticPanel(run)
    if (run.realisticRawUrl) showRealisticResult(run)
  }

  function resetRealisticPanel(run) {
    app.realisticMode = 'raw'
    $('#realisticIntro').classList.remove('hidden')
    $('#realisticLoading').classList.add('hidden')
    $('#realisticError').classList.add('hidden')
    $('#realisticResult').classList.add('hidden')
    $('#realisticMetaLabel').textContent = '等待点击生成'
    const enabled = app.bootstrap.realisticEnabled
    const modelLabel = run?.realisticModelLabel || app.bootstrap.realisticModelLabel
    $('#generateRealistic').disabled = !enabled
    $('#generateRealistic').firstChild.textContent = enabled ? '生成真人试穿图 ' : '真人模特生成已暂停 '
    $('#generateRealistic').parentElement.querySelector('small').innerHTML = enabled
      ? `仅点击后调用一次 · <span id="realisticModelName">${esc(modelLabel)}</span>`
      : '为避免额外费用，演示期间只展示已有缓存样例，不发起新图像请求。'
  }

  function showRealisticResult(updated) {
    $('#realisticIntro').classList.add('hidden')
    $('#realisticLoading').classList.add('hidden')
    $('#realisticError').classList.add('hidden')
    $('#realisticResult').classList.remove('hidden')
    $('#realisticImage').src = demoUrl(updated.realisticRawUrl)
    app.realisticMode = 'raw'
    syncRealisticToggle()
    $('#realisticMetaLabel').textContent = `已由 ${updated.realisticModelLabel || app.bootstrap.realisticModelLabel} 生成${updated.realisticReused ? ' · 复用缓存' : ''}`
  }

  async function generateRealistic() {
    const run = app.currentRun
    if (!run || app.realisticBusy) return
    if (!app.bootstrap.realisticEnabled) {
      toast('真人模特生成已暂停，避免产生额外费用；已生成的样例仍可查看。')
      return
    }
    app.realisticBusy = true
    $('#generateRealistic').disabled = true
    $('#realisticIntro').classList.add('hidden')
    $('#realisticError').classList.add('hidden')
    $('#realisticResult').classList.add('hidden')
    $('#realisticLoading').classList.remove('hidden')
    $('#realisticMetaLabel').textContent = '正在生成真人模特图…'
    try {
      const updated = await jsonFetch('/api/demo/realistic', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ runId: run.runId }),
      })
      app.currentRun = updated
      showRealisticResult(updated)
    } catch (error) {
      $('#realisticLoading').classList.add('hidden')
      $('#realisticError').classList.remove('hidden')
      $('#realisticErrorText').textContent = error.message
      $('#realisticMetaLabel').textContent = '本次生成失败，未自动重试'
      $('#generateRealistic').disabled = !app.bootstrap.realisticEnabled
    } finally {
      app.realisticBusy = false
    }
  }

  function syncRealisticToggle() {
    $$('[data-realistic-mode]').forEach(button => button.classList.toggle('active', button.dataset.realisticMode === app.realisticMode))
  }

  function setRealisticMode(mode) {
    if (!app.currentRun?.realisticRawUrl) return
    app.realisticMode = mode
    $('#realisticImage').src = demoUrl(mode === 'raw' ? app.currentRun.realisticRawUrl : app.currentRun.realisticUrl)
    syncRealisticToggle()
  }

  // ---------- Local pixel dress-up game: existing v3 layers + new ABC layers ----------
  function pixelById(slot) {
    return new Map(app.pixel[slot].map(item => [item.id, item]))
  }

  function readyOptions(slot) {
    const map = { top: 'tops', bottom: 'bottoms', shoes: 'shoes', outerwear: 'outerwear', accessory: 'accessory', bag: 'bag' }
    return app.wardrobe.filter(item => item.pixel_ready && item.category === map[slot] && supportsBase(item, app.pixelBase))
  }

  function isOverPantsBoots(shoesId) {
    return !!shoesId && app.pixel.shoes.some(item => item.id === shoesId && item.layerPolicy === 'above-pants-exclusive')
  }

  function isPantsBottom(bottomId) {
    return !!bottomId && app.pixel.bottoms.some(item => item.id === bottomId && item.garmentType === 'pants')
  }

  function supportsBase(item, base) {
    const bases = item.pixel_ready_bases || ['A', 'B', 'C']
    return bases.includes(base)
  }

  function moduleAvailable(module, base = app.pixelBase) {
    return !module.availableBases || module.availableBases.includes(base)
  }

  function renderBaseChoices() {
    const container = $('#baseChoices')
    container.replaceChildren(...app.pixel.bases.map(base => {
      const button = document.createElement('button')
      button.type = 'button'
      button.className = 'base-choice'
      button.dataset.baseId = base.id
      button.title = base.tag || base.name
      button.innerHTML = `<b>${esc(base.id)}</b>${esc(base.short || base.name)}`
      button.addEventListener('click', () => chooseBase(base.id))
      return button
    }))
    syncBaseButtons()
  }

  function syncBaseButtons() {
    $$('[data-base-id]').forEach(button => button.setAttribute('aria-pressed', String(app.pixelBase === button.dataset.baseId)))
  }

  function renderMakeupChoices() {
    const container = $('#makeupChoices')
    container.replaceChildren(...app.pixel.makeupModules.filter(module => moduleAvailable(module)).map(module => {
      const row = document.createElement('div')
      row.className = 'makeup-row'
      const label = document.createElement('span')
      label.className = 'makeup-label'
      label.textContent = module.name
      const pills = document.createElement('div')
      pills.className = 'makeup-pills'
      for (const option of module.options) {
        const button = document.createElement('button')
        button.type = 'button'
        button.className = 'makeup-pill'
        button.dataset.makeupFeature = module.id
        button.dataset.optionId = option.id
        button.textContent = option.name
        button.setAttribute('aria-label', `${module.name}：${option.name}`)
        button.setAttribute('aria-pressed', String((app.makeup[module.id] || app.pixel.defaults.makeup[module.id]) === option.id))
        button.addEventListener('click', () => {
          if (!moduleAvailable(module)) return
          app.makeup[module.id] = option.id
          syncMakeupButtons()
          syncGame()
        })
        pills.append(button)
      }
      row.append(label, pills)
      return row
    }))
  }

  function syncMakeupButtons() {
    $$('[data-makeup-feature]').forEach(button => button.setAttribute('aria-pressed', String(app.makeup[button.dataset.makeupFeature] === button.dataset.optionId)))
  }

  function chooseBase(baseId) {
    if (!app.pixel.bases.some(base => base.id === baseId) || app.pixelBase === baseId) return
    app.pixelBase = baseId
    for (const module of app.pixel.makeupModules) {
      if (!moduleAvailable(module, baseId)) app.makeup[module.id] = app.pixel.defaults.makeup[module.id]
    }
    renderMakeupChoices()
    refillGameSelects()
    syncGame()
    toast(`已切换到底模 ${baseId}，43 件服装仍可继续换搭。`)
  }

  function refillGameSelects() {
    fillGameSelect('swapTop', 'top', '— 取下上衣 —')
    fillGameSelect('swapBottom', 'bottom', '— 取下装 —')
    fillGameSelect('swapShoes', 'shoes', '— 赤足 —')
    fillGameSelect('swapOuterwear', 'outerwear', '— 不穿外套 —')
    fillGameSelect('swapAccessory', 'accessory', '— 不佩戴配饰 —')
    fillGameSelect('swapBag', 'bag', '— 不拿包 —')
  }

  function fillGameSelect(id, slot, blankLabel) {
    const select = $('#' + id)
    const current = app.game?.[slot] || ''
    const options = readyOptions(slot)
    select.replaceChildren()
    if (blankLabel) {
      const empty = document.createElement('option')
      empty.value = ''
      empty.textContent = blankLabel
      select.append(empty)
    }
    for (const item of options) {
      const option = document.createElement('option')
      option.value = item.id
      option.textContent = item.name
      if (slot === 'bottom' && isOverPantsBoots(app.game?.shoes) && isPantsBottom(item.id)) {
        option.disabled = true
        option.title = '穿橄榄绿铆钉堆堆靴时不显示长裤；请换下靴子或改选裙子/短裤'
      }
      select.append(option)
    }
    select.value = options.some(item => item.id === current) ? current : ''
  }

  function initPixelGame(run) {
    if (!app.pixel) return
    const initial = { top: null, bottom: null, shoes: null, outerwear: null, accessory: null, bag: null }
    const unsupported = []
    for (const item of run.items) {
      if (!item.pixel_ready) { unsupported.push(item); continue }
      if (item.category === 'tops') initial.top = item.id
      else if (item.category === 'bottoms') initial.bottom = item.id
      else if (['shoes', 'outerwear', 'accessory', 'bag'].includes(item.category)) initial[item.category] = item.id
      else unsupported.push(item)
    }
    // 推荐结果若同时含铆钉靴与长裤，按专属规则不显示长裤。
    if (isOverPantsBoots(initial.shoes) && isPantsBottom(initial.bottom)) initial.bottom = null
    app.initialGame = { ...initial }
    app.game = { ...initial }
    app.gameUnsupported = unsupported
    app.pixelBase = 'A'
    app.initialBase = 'A'
    app.makeup = { ...app.pixel.defaults.makeup }
    app.initialMakeup = { ...app.makeup }
    renderBaseChoices()
    renderMakeupChoices()
    refillGameSelects()
    syncGame()
  }

  function gameChangedLabels() {
    if (!app.game || !app.initialGame) return []
    const labels = { top: '上装', bottom: '下装', shoes: '鞋履', outerwear: '外套', accessory: '配饰', bag: '包袋' }
    const changed = Object.keys(labels).filter(key => (app.game[key] || null) !== (app.initialGame[key] || null)).map(key => labels[key])
    if (app.pixelBase !== app.initialBase) changed.unshift(`底模 ${app.pixelBase}`)
    for (const module of app.pixel.makeupModules) {
      if (moduleAvailable(module) && app.makeup[module.id] !== app.initialMakeup[module.id]) changed.push(module.name)
    }
    return changed
  }

  function syncGame() {
    if (!app.game) return
    for (const [id, slot] of [['swapTop', 'top'], ['swapBottom', 'bottom'], ['swapShoes', 'shoes'], ['swapOuterwear', 'outerwear'], ['swapAccessory', 'accessory'], ['swapBag', 'bag']]) $('#' + id).value = app.game[slot] || ''
    syncBaseButtons()
    syncMakeupButtons()
    const changed = gameChangedLabels()
    const missing = app.gameUnsupported?.length || 0
    $('#gameTitle').textContent = changed.length ? 'P2 · 你的改款' : missing ? 'P1 · 网站推荐造型 · 部分同步' : 'P1 · 网站推荐造型'
    let note = changed.length
      ? `你把${changed.join('、')}换掉了，所有改动只在本地替换图层、即时合成，不调用任何模型。`
      : missing ? '已按推荐还原现有图层；新单品还没有像素图层，所以游戏里先留空。' : '现在穿在身上的，就是衣搭刚刚推荐的那一套。'
    if (missing) {
      const names = app.gameUnsupported.map(item => item.name).join('、')
      note += `<span class="note-warn">待补游戏图层：${esc(names)}。不会用旧素材替代。</span>`
    }
    if (isOverPantsBoots(app.game.shoes)) {
      note += '<span class="note-warn">橄榄绿铆钉堆堆靴为专属叠层：它是唯一画在裤装之上的鞋履；穿这双靴子时不显示长裤（已自动收起长裤，裙子/短裤仍可搭配）。</span>'
    }
    $('#gameNote').innerHTML = note
    drawGame()
  }

  function resetGame() {
    if (!app.initialGame) return
    app.game = { ...app.initialGame }
    app.pixelBase = app.initialBase
    app.makeup = { ...app.initialMakeup }
    renderMakeupChoices()
    refillGameSelects()
    syncGame()
    toast('已回到衣搭推荐的 P1 造型。')
  }

  function pixelAsset(path) {
    if (path.startsWith('generated/')) return demoUrl('/generated-pixel/' + path.slice('generated/'.length))
    return demoUrl('/pixel-assets/' + path.replace(/^assets\//, ''))
  }

  function getPixelImage(path) {
    const url = pixelAsset(path)
    if (!app.imageCache.has(url)) {
      app.imageCache.set(url, new Promise((resolve, reject) => {
        const image = new Image()
        image.onload = () => resolve(image)
        image.onerror = () => reject(new Error(`无法载入像素图层 ${path}`))
        image.src = url
      }))
    }
    return app.imageCache.get(url)
  }

  function layerSequence() {
    const base = app.pixelBase
    const map = { top: pixelById('tops'), bottom: pixelById('bottoms'), shoes: pixelById('shoes'), outerwear: pixelById('outerwear') }
    const accessories = new Map(app.pixel.accessories.map(item => [item.id, item]))
    const top = app.game.top ? map.top.get(app.game.top) : null
    const bottom = app.game.bottom ? map.bottom.get(app.game.bottom) : null
    const shoes = app.game.shoes ? map.shoes.get(app.game.shoes) : null
    const outerwear = app.game.outerwear ? map.outerwear.get(app.game.outerwear) : null
    const selectedAccessories = [app.game.accessory, app.game.bag].filter(Boolean).map(id => accessories.get(id)).filter(Boolean)
    const sequence = []
    // Fixed avatar + clothing textures:
    // one shared body/head bitmap -> shoes -> bottoms -> the SAME transparent
    // top texture for every base -> outerwear -> B/C foreground hair -> accessories.
    // There are no per-base baked clothes; A/B/C changes only the avatar head/hair bitmap.
    // Shared canonical body silhouette (hip/leg width corrected once for all
    // bases); only the upper head/hair pixels differ between A/B/C.
    sequence.push(`generated/avatars/${base}.png`)
    const exclusiveAbovePantsBoots = !!shoes && shoes.layerPolicy === 'above-pants-exclusive'
    const pantsHiddenByBoots = exclusiveAbovePantsBoots && !!bottom && bottom.garmentType === 'pants'
    // 普通鞋履仍在裤装之下；唯一例外是橄榄绿铆钉堆堆靴，它在裤子之后绘制。
    // 且穿着它时任何长裤层都被抑制，不会从靴筒两侧/裤脚处露出来。
    if (shoes && !exclusiveAbovePantsBoots) sequence.push(shoes.layers[base])
    if (bottom && !pantsHiddenByBoots) sequence.push(bottom.layers[base])
    if (exclusiveAbovePantsBoots) sequence.push(shoes.layers[base])
    if (top) sequence.push(top.layers[base])
    if (outerwear) sequence.push(outerwear.layers[base])
    // B/C 的长发会垂到肩/胸前：底模里的原生长发像素另存为透明前景层，
    // 必须在所有上衣/外套之后恢复，否则会被共享透明上衣盖住。这里仅重放
    // 同一底模原有的头发像素（不重画、不调色），A 短发不越过衣服故无此层。
    if (base === 'B' || base === 'C') sequence.push(`generated/hair_overlays/${base}_hair_foreground.png`)
    for (const item of app.pixel.accessories) {
      if (item.group === '手链' && top && top.coversBracelet) continue
      if (selectedAccessories.some(selected => selected.id === item.id)) sequence.push(...item.layers[base])
    }
    return sequence
  }

  function activeMakeupOps() {
    const active = []
    for (const module of app.pixel.makeupModules) {
      if (!moduleAvailable(module)) continue
      const option = module.options.find(candidate => candidate.id === app.makeup[module.id])
      if (option && (option.mode === 'darken' || option.color)) active.push({ module, option })
    }
    return active
  }

  async function getMakeupWeights(module) {
    const path = `assets/makeup_masks/${app.pixelBase}_${module.id}.png`
    const url = pixelAsset(path)
    if (app.makeupMaskCache.has(url)) return app.makeupMaskCache.get(url)
    const image = await getPixelImage(path)
    const temporary = document.createElement('canvas')
    temporary.width = 768
    temporary.height = 1024
    const temporaryCtx = temporary.getContext('2d', { willReadFrequently: true })
    temporaryCtx.drawImage(image, 0, 0)
    const pixels = temporaryCtx.getImageData(0, 0, 768, 1024).data
    const weights = new Float32Array(768 * 1024)
    for (let i = 0; i < weights.length; i++) weights[i] = pixels[i * 4] / 255
    app.makeupMaskCache.set(url, weights)
    return weights
  }

  function applyMakeupInPlace(ctx, active, weightsList) {
    if (!active.length) return
    const picture = ctx.getImageData(0, 0, 768, 1024)
    const data = picture.data
    for (let index = 0; index < active.length; index++) {
      const { option } = active[index]
      const weights = weightsList[index]
      if (option.mode === 'darken') {
        const keep = option.factor
        for (let i = 0; i < weights.length; i++) {
          const w = weights[i]
          if (w <= 0.002) continue
          const factor = 1 - (1 - keep) * w
          const p = i * 4
          data[p] *= factor
          data[p + 1] *= factor
          data[p + 2] *= factor
        }
      } else {
        const [r, g, b] = option.color
        const strength = option.strength
        for (let i = 0; i < weights.length; i++) {
          const a = weights[i] * strength
          if (a <= 0.001) continue
          const p = i * 4
          data[p] = data[p] * (1 - a) + r * a
          data[p + 1] = data[p + 1] * (1 - a) + g * a
          data[p + 2] = data[p + 2] * (1 - a) + b * a
        }
      }
    }
    ctx.putImageData(picture, 0, 0)
  }

  async function drawGame() {
    if (!app.pixel || !app.game) return
    const token = ++app.renderToken
    let sequence
    try {
      sequence = layerSequence()
      const active = activeMakeupOps()
      const [images, weights] = await Promise.all([
        Promise.all(sequence.map(path => getPixelImage(path))),
        Promise.all(active.map(({ module }) => getMakeupWeights(module))),
      ])
      if (token !== app.renderToken) return
      const canvas = $('#doll')
      const ctx = canvas.getContext('2d')
      ctx.clearRect(0, 0, canvas.width, canvas.height)
      ctx.imageSmoothingEnabled = true
      ctx.imageSmoothingQuality = 'high'
      for (let index = 0; index < images.length; index++) {
        ctx.drawImage(images[index], 0, 0, canvas.width, canvas.height)
        if (index === 0) applyMakeupInPlace(ctx, active, weights)
      }
      $('#layerPill').textContent = `${sequence.length} 个静态图层 · 实时合成`
    } catch (error) {
      if (token === app.renderToken) toast(error.message)
    }
  }

  document.addEventListener('DOMContentLoaded', boot)
})()
