"""Fictional editorial wardrobe and posts built from existing course assets."""

PEOPLE = (
    ("linyu", "林予", 1),
    ("zhouyu", "周屿", 2),
    ("xuhe", "许禾", 3),
)

# String keys are existing campus sample files. Integer keys are product IDs in
# the checked-in garment fixture, resolved using images.csv (first image).
ITEMS = (
    ("cream-knit.png", "奶油白针织上衣", "tops", "米白", 4, ("autumn", "winter"), ("minimal", "casual"), ("commute", "casual")),
    ("denim-overshirt.png", "深蓝牛仔衬衫外套", "outerwear", "靛蓝", 3, ("spring", "autumn"), ("vintage", "casual"), ("travel", "casual")),
    ("khaki-trench.png", "卡其风衣", "outerwear", "卡其", 4, ("spring", "autumn"), ("minimal", "formal"), ("commute", "travel")),
    ("black-coat.png", "深黑长外套", "outerwear", "黑色", 5, ("autumn", "winter"), ("minimal", "formal"), ("commute", "formal")),
    ("blue-jeans.png", "水洗蓝直筒牛仔裤", "bottoms", "水洗蓝", 3, ("spring", "autumn"), ("minimal", "casual"), ("commute", "travel")),
    ("brown-bag.png", "棕色日常托特包", "bag", "棕色", 1, ("spring", "summer", "autumn", "winter"), ("minimal", "casual"), ("commute", "travel")),
    ("burgundy-scarf.png", "酒红围巾", "accessory", "酒红", 4, ("autumn", "winter"), ("vintage", "minimal"), ("casual", "travel")),
    ("floral-dress.png", "碎花连衣裙", "dress", "米色", 2, ("spring", "summer"), ("vintage", "sweet"), ("date", "casual")),
    ("gray-lounge-set.png", "浅灰针织休闲套装", "dress", "浅灰", 3, ("spring", "autumn"), ("casual", "minimal"), ("casual",)),
    ("white-sneakers.png", "象牙白轻便运动鞋", "shoes", "象牙白", 2, ("spring", "summer", "autumn"), ("casual", "minimal", "sporty"), ("commute", "travel", "casual")),
    (7900868935889, "麻灰长袖上衣", "tops", "麻灰", 3, ("spring", "autumn"), ("minimal", "casual"), ("commute", "casual")),
    (7900852093137, "纯白修身长袖", "tops", "白色", 2, ("spring", "autumn"), ("minimal",), ("commute", "casual")),
    (7900853993681, "白灰细条纹上衣", "tops", "灰白", 2, ("spring", "autumn"), ("minimal", "vintage"), ("commute", "casual")),
    (7900870672593, "浅橄榄绿背心", "tops", "橄榄绿", 1, ("spring", "summer"), ("minimal", "casual"), ("travel", "date")),
    (7812239622353, "深灰条纹针织上衣", "tops", "深灰", 4, ("autumn", "winter"), ("vintage", "casual"), ("commute", "casual")),
    (7568390455505, "雾蓝棉质条纹毛衣", "tops", "雾蓝", 4, ("autumn", "winter"), ("minimal", "casual"), ("casual", "travel")),
    (7627092820177, "炭黑开衫", "outerwear", "炭黑", 4, ("autumn", "winter"), ("minimal", "formal"), ("commute", "formal")),
    (7634039505105, "麻花针织开衫", "outerwear", "深灰", 4, ("autumn", "winter"), ("minimal", "vintage"), ("commute", "casual")),
    (7892001161425, "浅蓝牛仔长裤", "bottoms", "浅蓝", 2, ("spring", "summer", "autumn"), ("casual", "vintage"), ("travel", "casual")),
    (7868351938769, "深蓝牛仔长裤", "bottoms", "深蓝", 3, ("spring", "autumn"), ("minimal", "casual"), ("commute", "casual")),
    (7893325250769, "暖白中长半身裙", "bottoms", "暖白", 2, ("spring", "summer"), ("minimal", "sweet"), ("date", "casual")),
    (7746205122769, "黑白细条纹长裤", "bottoms", "黑色", 3, ("spring", "autumn"), ("minimal", "formal"), ("commute", "formal")),
)

POSTS = (
    ("linyu", "衣橱改用常穿色以后", "我把搭配起点缩到米白、深蓝和卡其三组。衣服照常反复穿，只换鞋或外套，早上更容易做决定。", ("衣橱笔记", "极简"), (1, 2)),
    ("zhouyu", "傍晚散步的外层", "下午还是薄衫，天黑后风就凉了。外层我优先选好叠放的那件，走热了能随手搭在臂弯。", ("城市散步", "叠搭"), (3, 4)),
    ("xuhe", "自习室与咖啡店之间", "周末把书带到街角。坐久了衣服要舒服，走出去拍照时也希望轮廓还有一点层次。", ("校园周末", "日常"), (5,)),
    ("linyu", "深蓝裤子的两种比例", "同一条蓝裤，外套上提一点就利落，搭长外套时留一点裤脚。两张图用来比较纵向比例。", ("牛仔", "搭配笔记"), (6, 7)),
    ("zhouyu", "靠配件把颜色收回来", "上身有两种颜色时，我把包和鞋保持简单。想加围巾时，先从衣服里已有的色调找线索。", ("配件", "低饱和"), (8,)),
    ("xuhe", "短途出门只带一个包", "要带书、充电器和薄外层。我先按能装下什么来选包，再试着让包的颜色和鞋呼应。", ("周末", "通勤包"), (9,)),
    ("linyu", "一周穿搭复盘", "这周最常存的是深蓝下装和浅色上衣。翻看保存记录后，发现最少参与搭配的并不一定是最难穿的。", ("衣橱体检", "通勤"), (10,)),
    ("zhouyu", "从教室走到展厅", "下午要陪朋友看展，中间没有回宿舍换衣的时间。底层用舒服的长袖，外面留给一件好活动的外套。", ("看展", "校园"), (11, 9)),
    ("xuhe", "轻松下楼也想有点层次", "周末散步选平底鞋。条纹加单色下装很省事，几分钟就能收拾好。", ("散步", "条纹"), (12,)),
    ("linyu", "想练习把开衫穿出门", "一件开衫单穿时更轻，和薄长袖叠起来也容易应对教室空调。下次想试试把颜色控制在两种以内。", ("开衫", "日常"), (4,)),
    ("zhouyu", "保存一套赶早课的搭配", "从上装、下装到鞋都选允许久坐久走的。早课最常用的那套，我先保存，出门前不用重新想一遍。", ("早课", "已保存穿搭"), (2, 8)),
    ("xuhe", "周末走访：三种暖色怎么搭", "暖白作为大面积底色，卡其承担中间层，棕色只在包或鞋上出现。室内外拍了一组，看看同一色系的层次。", ("周末穿搭", "暖中性色"), (1, 5, 9)),
)

SCENES = (
    ("秋季通勤，教室与办公室之间", "极简 米白卡其", "秋日通勤 · 简洁层次", "commute"),
    ("周末公园散步和咖啡馆", "复古 低饱和", "公园散步 · 轻便日常", "casual"),
    ("春日校园约会拍照", "温柔 米白浅灰", "校园约会 · 柔和浅色", "date"),
    ("城市旅行，要走很多路", "极简 牛仔蓝", "城市散步 · 深蓝配色", "travel"),
    ("冬季会议，正式但要保暖", "正式 暖棕色", "冬日会议 · 暖色层次", "formal"),
    ("下午看展，室内适合走动", "休闲 雾蓝色", None, "casual"),
)
