/**
 * 本地存储工具类
 * 封装微信小程序 storage API，提供会话、草稿等数据的存取
 */

const STORAGE_KEYS = {
  SESSION_ID: 'session_id',           // 当前会话ID
  MESSAGE_DRAFT: 'message_draft',     // 消息草稿
  QUICK_ACTIONS: 'quick_actions',     // 快捷语句缓存
  QUICK_ACTIONS_TIME: 'quick_actions_time', // 缓存时间
  USER_PREF: 'user_preferences'       // 用户偏好设置
}

const Storage = {
  /**
   * ========== 会话相关 ==========
   */

  /**
   * 保存会话ID
   * @param {string} sessionId
   */
  setSessionId(sessionId) {
    try {
      wx.setStorageSync(STORAGE_KEYS.SESSION_ID, sessionId)
    } catch (e) {
      console.error('保存会话ID失败:', e)
    }
  },

  /**
   * 获取会话ID
   * @returns {string|null}
   */
  getSessionId() {
    try {
      return wx.getStorageSync(STORAGE_KEYS.SESSION_ID) || null
    } catch (e) {
      console.error('获取会话ID失败:', e)
      return null
    }
  },

  /**
   * 清除会话ID
   */
  removeSessionId() {
    try {
      wx.removeStorageSync(STORAGE_KEYS.SESSION_ID)
    } catch (e) {
      console.error('清除会话ID失败:', e)
    }
  },

  /**
   * ========== 草稿相关 ==========
   */

  /**
   * 保存消息草稿
   * @param {string} content
   */
  setDraft(content) {
    try {
      wx.setStorageSync(STORAGE_KEYS.MESSAGE_DRAFT, content)
    } catch (e) {
      console.error('保存草稿失败:', e)
    }
  },

  /**
   * 获取消息草稿
   * @returns {string}
   */
  getDraft() {
    try {
      return wx.getStorageSync(STORAGE_KEYS.MESSAGE_DRAFT) || ''
    } catch (e) {
      console.error('获取草稿失败:', e)
      return ''
    }
  },

  /**
   * 清除草稿
   */
  clearDraft() {
    try {
      wx.removeStorageSync(STORAGE_KEYS.MESSAGE_DRAFT)
    } catch (e) {
      console.error('清除草稿失败:', e)
    }
  },

  /**
   * ========== 快捷语句缓存 ==========
   */

  /**
   * 保存快捷语句配置
   * @param {Array} actions
   */
  setQuickActions(actions) {
    try {
      wx.setStorageSync(STORAGE_KEYS.QUICK_ACTIONS, actions)
      wx.setStorageSync(STORAGE_KEYS.QUICK_ACTIONS_TIME, Date.now())
    } catch (e) {
      console.error('保存快捷配置失败:', e)
    }
  },

  /**
   * 获取快捷语句配置
   * @returns {Array|null}
   */
  getQuickActions() {
    try {
      const actions = wx.getStorageSync(STORAGE_KEYS.QUICK_ACTIONS)
      const cacheTime = wx.getStorageSync(STORAGE_KEYS.QUICK_ACTIONS_TIME)

      // 快捷入口与后端配置强相关：短 TTL，避免改 config 后客户端仍用旧列表 24h
      if (actions && cacheTime) {
        const now = Date.now()
        const quickActionsTtlMs = 6 * 60 * 60 * 1000
        if (now - cacheTime > quickActionsTtlMs) {
          // 缓存过期，清除并返回null
          this.clearQuickActions()
          return null
        }
      }

      return actions || null
    } catch (e) {
      console.error('获取快捷配置失败:', e)
      return null
    }
  },

  /**
   * 清除快捷语句缓存
   */
  clearQuickActions() {
    try {
      wx.removeStorageSync(STORAGE_KEYS.QUICK_ACTIONS)
      wx.removeStorageSync(STORAGE_KEYS.QUICK_ACTIONS_TIME)
    } catch (e) {
      console.error('清除快捷配置失败:', e)
    }
  },

  /**
   * ========== 用户偏好 ==========
   */

  /**
   * 保存用户偏好
   * @param {Object} prefs
   */
  setUserPreferences(prefs) {
    try {
      const current = this.getUserPreferences()
      wx.setStorageSync(STORAGE_KEYS.USER_PREF, { ...current, ...prefs })
    } catch (e) {
      console.error('保存用户偏好失败:', e)
    }
  },

  /**
   * 获取用户偏好
   * @returns {Object}
   */
  getUserPreferences() {
    try {
      return wx.getStorageSync(STORAGE_KEYS.USER_PREF) || {}
    } catch (e) {
      console.error('获取用户偏好失败:', e)
      return {}
    }
  },

  /**
   * ========== 通用方法 ==========
   */

  /**
   * 清除所有存储（用于登出等场景）
   */
  clearAll() {
    try {
      wx.clearStorageSync()
    } catch (e) {
      console.error('清除所有存储失败:', e)
    }
  }
}

module.exports = Storage
