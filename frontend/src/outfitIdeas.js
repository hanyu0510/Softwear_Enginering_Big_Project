// Static inspiration never submits a recommendation or spends text credits.
const ideas = [
  '周末去看展，想温柔一点，走一下午也舒服。',
  '明天有面试，想穿得干练又有亲和力。',
  '下班去约会，想让通勤装多一点浪漫。',
  '去听现场音乐，想酷一点，带点复古感。',
  '和朋友逛街，想试试轻松的学院风。',
  '今天想穿得极简一点，用一件配饰提亮。',
  '去海边旅行，想穿得清爽，拍照也好看。',
  '下午去咖啡馆看书，想要松弛的文艺感。',
  '第一次约会，想穿得自然，带一点甜。',
  '想试一套美拉德穿搭，适合周末散步。',
  '今天要赶高铁，想穿一身轻便的休闲装。',
  '想穿一身黑，利落一点，带点街头感。',
  '去公园野餐，想穿得清新，方便坐在草地上。',
  '和同学拍毕业照，想要温柔的学院风。',
  '今天去上课，想试试复古牛仔搭配。',
  '要做小组展示，想显得自信又有活力。',
  '今晚过生日，想尝试甜酷风，适合拍照。',
  '去书店待半天，想穿一套舒服的极简风。',
  '去城市骑行，想穿得运动一些，方便活动。',
  '和朋友吃早午餐，想试试法式复古风。',
  '周五通勤，想在正式感里留一点松弛。',
  '今天逛市集，想用亮色小包点缀日常装。',
  '想穿蓝白配色，清爽一点，适合旅行。',
  '去美术馆拍照，想用低调的配色突出轮廓。',
]
export function nextIdea(current) {
  const choices = ideas.filter(value => value !== current)
  return choices[Math.floor(Math.random() * choices.length)]
}

export const featured = [
  ['mint_square_neck_top', 'tops', '薄荷方领短袖'],
  ['beige_belted_a_line_skirt', 'bottoms', '驼色麂皮腰带A字短裙'],
  ['black_striped_shell_sneakers', 'shoes', '黑白三条纹贝壳头板鞋'],
  ['teal_tote_bag', 'bag', '湖青帆布托特包'],
  ['silver_pendant_necklace', 'accessory', '银水滴吊坠细链'],
].map(([pixelId, category, name]) => ({pixelId, category, name, available:true, source:'owned'}))

export function lookTitle(look) {
  if (look?.title) return look.title
  const items = look?.items || []
  if (!items.length) return '搭配建议'
  const tags = look.styleAnalysis?.tags || look.parsed?.style_tags || []
  const main = ['tops','dress','outerwear','bottoms'].map(c => items.find(i => i.category === c)).find(Boolean)
  const colors = {粉:'浅粉',白:'白色',黑:'黑色',灰:'灰调',棕:'暖棕',蓝:'蓝调',绿:'绿色',米白:'米白',米:'米色',卡其:'卡其'}
  const accent = main?.name?.match(/薄荷|雾蓝|奶白|浅粉|炭灰|燕麦|湖青/)?.[0] || colors[main?.color] || main?.color || ''
  const theme = tags.includes('street') ? (tags.includes('sweet') ? '甜酷混搭' : '街头酷感')
    : tags.includes('formal') ? '利落通勤' : tags.includes('sweet') ? '温柔日常'
    : tags.includes('sporty') ? '轻快出行' : tags.includes('vintage') ? '复古时光'
    : tags.includes('minimal') ? '极简日常' : '松弛日常'
  const cut = items.find(i => i.category === 'bottoms')?.name?.match(/阔腿裤|微喇|百褶裙|短裙|直筒裙|牛仔裤|工装裤|喇叭裤|短裤/)?.[0]
  const top = main?.name?.match(/针织|蕾丝|衬衫|毛衣|方领|吊带|背心|T恤|夹克|羽绒服/)?.[0]
  const detail = [accent + (top || ''), cut].filter(Boolean).join('与')
  return detail ? detail + '的' + theme : theme
}
