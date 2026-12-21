import { createRouter, createWebHashHistory } from 'vue-router'
import { adminSession } from '../api/admin'
import { restoreSession, session } from '../api/session'
import {
  itemBack,
  itemQuery,
  savedOutfitLocation,
  savedOutfitsBack,
  wardrobeBack,
  wardrobeIntakeLocation,
} from './wardrobe'
import { recommendationBack } from './recommendation'
import { communityBack, postBack, postLocation, publicUserBack } from './community'
import { profilePostTitles, profileLocation } from './profile'

const authDialog = () => import('../components/AuthForm.vue')

export const tabs = [
  { path: '/home', label: '首页', icon: 'home', component: () => import('../views/HomeView.vue') },
  {
    path: '/outfit',
    label: '推荐',
    desktopLabel: '穿搭推荐',
    icon: 'sparkle',
    component: () => import('../views/OutfitView.vue'),
  },
  {
    path: '/wardrobe',
    label: '衣橱',
    desktopLabel: '我的衣橱',
    icon: 'hanger',
    component: () => import('../views/WardrobeView.vue'),
  },
  { path: '/profile', label: '我的', icon: 'user', component: () => import('../views/ProfileView.vue') },
]

const router = createRouter({
  history: createWebHashHistory(),
  scrollBehavior(to, from, saved) {
    if (to.path === '/profile' && from.path === '/profile') return false
    if (to.meta.account || (to.meta.post && from.path === '/home')) return false
    if (to.path === '/home' && (from.meta.account || from.meta.post)) return saved || false
    return saved || { top: 0 }
  },
  routes: [
    { path: '/', redirect: '/home' },
    { path: '/login', component: authDialog, props: { mode: 'login' }, meta: { account: true } },
    { path: '/admin', redirect: '/admin/dashboard' },
    { path: '/admin/login', component: () => import('../views/AdminLoginView.vue'), meta: { admin: true } },
    ...['dashboard', 'reports', 'content', 'users', 'operations', 'actions', 'accounts', 'settings'].map(
      (adminSection) => ({
        path: '/admin/' + adminSection,
        component: () => import('../views/AdminReviewView.vue'),
        meta: { admin: true, adminOnly: true, adminSection },
      }),
    ),
    { path: '/register', component: authDialog, props: { mode: 'register' }, meta: { account: true } },
    {
      path: '/forgot-password',
      component: authDialog, props: { mode: 'reset' },
      meta: { account: true },
    },
    ...tabs.map(({ path, label, component }) => ({
      path,
      component,
      meta: { showTabBar: true, private: path !== '/home', title: label },
    })),
    {
      path: '/posts/new',
      component: () => import('../views/PostComposeView.vue'),
      meta: { private: true, title: '发布穿搭', back: communityBack, returnScroll: true },
    },
    {
      path: '/users/:id',
      component: () => import('../views/PublicUserView.vue'),
      meta: { title: '公开主页', back: publicUserBack, returnScroll: true },
    },
    {
      path: '/posts/:id',
      component: () => import('../views/PostView.vue'),
      meta: { post: true, title: '帖子详情', back: postBack, returnScroll: true },
    },
    {
      path: '/posts/:id/edit',
      component: () => import('../views/PostComposeView.vue'),
      meta: { private: true, title: '编辑帖子', back: (route) => postLocation(route.params.id, route.query) },
    },
    {
      path: '/outfit/fitting-room',
      component: () => import('../views/FittingRoomView.vue'),
      meta: { private: true, title: '虚拟试衣间', back: '/outfit' },
    },
    {
      path: '/outfit/history',
      component: () => import('../views/RecommendationHistoryView.vue'),
      meta: { private: true, title: '推荐历史', back: '/outfit' },
    },
    {
      path: '/outfit/results/:id',
      component: () => import('../views/OutfitResultView.vue'),
      meta: { private: true, title: '推荐结果', back: recommendationBack, returnScroll: true },
    },
    {
      path: '/wardrobe/insights',
      component: () => import('../views/WardrobeInsightsView.vue'),
      meta: { private: true, title: '衣橱体检', back: wardrobeBack, returnScroll: true },
    },
    {
      path: '/wardrobe/wishlist',
      component: () => import('../views/WardrobeWishlistView.vue'),
      meta: { private: true, title: '心愿衣橱', showTabBar: true },
    },
    {
      path: '/wardrobe/outfits',
      component: () => import('../views/SavedOutfitsView.vue'),
      meta: { private: true, title: '已保存穿搭', back: wardrobeBack, returnScroll: true },
    },
    {
      path: '/wardrobe/outfits/new',
      component: () => import('../views/SavedOutfitEditorView.vue'),
      meta: { private: true, title: '创建穿搭', back: savedOutfitsBack, returnScroll: true },
    },
    {
      path: '/wardrobe/outfits/:id/edit',
      component: () => import('../views/SavedOutfitEditorView.vue'),
      meta: { private: true, title: '编辑穿搭', back: savedOutfitLocation, returnScroll: true },
    },
    {
      path: '/wardrobe/outfits/:id',
      component: () => import('../views/SavedOutfitView.vue'),
      meta: { private: true, title: '穿搭详情', back: savedOutfitsBack, returnScroll: true },
    },
    {
      path: '/wardrobe/new',
      component: () => import('../views/WardrobeAddView.vue'),
      meta: { private: true, title: '添加衣物', back: itemBack, returnScroll: true },
    },
    {
      path: '/wardrobe/new/manual',
      component: () => import('../views/ItemFormView.vue'),
      meta: { private: true, title: '手动添加', back: wardrobeIntakeLocation, returnScroll: true },
    },
    {
      path: '/wardrobe/new/recognize',
      component: () => import('../views/WardrobeRecognitionUploadView.vue'),
      meta: { private: true, title: '智能识图', back: wardrobeIntakeLocation },
    },
    {
      path: '/wardrobe/new/batch',
      component: () => import('../views/WardrobeRecognitionUploadView.vue'),
      meta: { private: true, title: '批量识图', recognitionBatch: true, back: wardrobeIntakeLocation },
    },
    {
      path: '/wardrobe/image-search',
      component: () => import('../views/WardrobeImageSearchView.vue'),
      meta: { private: true, title: '以图搜衣', back: wardrobeBack, returnScroll: true },
    },
    {
      path: '/wardrobe/items/:id',
      component: () => import('../views/ItemView.vue'),
      meta: { private: true, title: '衣物详情', back: itemBack, returnScroll: true },
    },
    {
      path: '/wardrobe/items/:id/edit',
      component: () => import('../views/ItemFormView.vue'),
      meta: {
        private: true,
        title: '编辑衣物',
        back: (route) => ({ path: '/wardrobe/items/' + route.params.id, query: itemQuery(route.query) }),
      },
    },
    {
      path: '/wardrobe/recognition/batch/:batchId',
      component: () => import('../views/WardrobeRecognitionBatchView.vue'),
      meta: {
        private: true,
        title: '确认批量识图',
        back: (route) => wardrobeIntakeLocation(route, '/batch'),
      },
    },
    {
      path: '/wardrobe/recognition/:id',
      component: () => import('../views/ItemFormView.vue'),
      meta: { private: true, title: '确认识图建议', back: itemBack },
    },
    {
      path: '/profile/account',
      component: () => import('../views/SettingsView.vue'),
      meta: { private: true, title: '设置', back: '/profile' },
    },
    ...Object.entries({ edit: '编辑资料', password: '修改密码', email: '换绑邮箱', privacy: '隐私设置' }).map(([mode, title]) => ({
      path: '/profile/' + mode,
      component: () => import('../views/AccountView.vue'),
      props: { mode },
      meta: { private: true, title, back: mode === 'edit' ? () => history.state?.back === '/profile/account' ? '/profile/account' : '/profile' : '/profile/account' },
    })),
    ...Object.keys(profilePostTitles).map((section) => ({
      path: '/profile/' + section,
      redirect: to => profileLocation(section, to.query.page, to.query.keyword),
    })),
    {
      path: '/messages',
      component: () => import('../views/ConversationsView.vue'),
      meta: { private: true, title: '私信', back: '/profile/notifications' },
    },
    {
      path: '/messages/:cid',
      component: () => import('../views/ConversationView.vue'),
      meta: { private: true, title: '私信详情', back: '/messages' },
    },
    {
      path: '/profile/notifications',
      component: () => import('../views/NotificationsView.vue'),
      meta: { private: true, title: '消息通知', back: '/profile', returnScroll: true },
    },
    ...['following', 'followers'].map((section) => ({
      path: '/profile/' + section,
      component: () => import('../views/ProfileConnectionsView.vue'),
      meta: {
        private: true,
        title: section === 'following' ? '关注' : '粉丝',
        back: '/profile',
        returnScroll: true,
      },
    })),
    {
      path: '/profile/:section',
      component: () => import('../views/ProfileSectionView.vue'),
      meta: { private: true, title: '个人记录', back: route => route.params.section === 'preferences' ? '/profile/account' : '/profile' },
    },
    { path: '/:pathMatch(.*)*', redirect: '/home' },
  ],
})

let welcomed = false
try {
  welcomed = sessionStorage.getItem('yida.welcomed') === '1'
} catch {}
router.beforeEach(async (to) => {
  if (to.meta.admin) {
    if (to.meta.adminOnly && !adminSession.token) return '/admin/login'
    if (to.path === '/admin/login' && adminSession.token) return '/admin/dashboard'
    return true
  }
  await restoreSession()
  if ((to.meta.private || (to.path === '/home' && to.query.scope === 'following')) && !session.token)
    return { path: '/login', query: { next: to.fullPath } }
  if (to.meta.account && session.token) return '/home'
  if (to.meta.account) {
    welcomed = true
    try {
      sessionStorage.setItem('yida.welcomed', '1')
    } catch {}
  }
  if (to.path === '/home' && !session.token && !welcomed)
    return { path: '/login', query: { next: to.fullPath }, replace: true }
  return true
})

export default router
