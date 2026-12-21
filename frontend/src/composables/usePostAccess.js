import { onScopeDispose } from 'vue'

// Recheck after switching tabs, a bfcache restore or a local relationship change.
export function usePostAccess(refresh) {
  function visible(event) {
    if (!document.hidden && (event.type !== 'pageshow' || event.persisted)) refresh()
  }
  document.addEventListener('visibilitychange', visible)
  window.addEventListener('pageshow', visible)
  window.addEventListener('post-access-change', visible)
  onScopeDispose(() => {
    document.removeEventListener('visibilitychange', visible)
    window.removeEventListener('pageshow', visible)
    window.removeEventListener('post-access-change', visible)
  })
}
