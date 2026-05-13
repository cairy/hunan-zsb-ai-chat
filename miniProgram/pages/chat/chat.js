// 聊天页面逻辑
// 流式阶段对最后一条 AI 消息使用路径更新，减轻长会话下的 setData 开销
// 集成约定：以发消息为主（首条可不带 session_id），与 backend 推荐方式一致，见 api.js 与 ARCHITECTURE.md
const API = require('../../utils/api')
const Storage = require('../../utils/storage')

/** 会话列表最多保留条数（仅限制列表长度，不截断单条 Markdown 正文） */
const MAX_CHAT_MESSAGES = 80
/** 同步历史时每页条数 */
const SESSION_MESSAGES_FETCH_LIMIT = 80

/** 流式输出合并到界面：防抖 + 大包立即刷新 */
const STREAM_DEBOUNCE_MS = 80
const STREAM_FLUSH_WHEN_BUFFER_GE = 128

/**
 * 仅保留列表末尾若干条（用户与 AI 成对出现时仍为完整轮次的一部分）
 * @param {Array} messages
 * @param {number} [max]
 */
function trimMessagesTail(messages, max = MAX_CHAT_MESSAGES) {
  if (!Array.isArray(messages) || messages.length <= max) return messages
  return messages.slice(-max)
}

/** 发送失败时在气泡内展示的说明（与 Toast 区分长短） */
function friendlyChatErrorText(err) {
  const m = (err && err.message) ? String(err.message) : ''
  if (/超时/.test(m)) return '请求超时，请稍后再试。如长时间无响应，可检查网络。'
  if (/无法连接|连接服务器/.test(m)) return '无法连接服务，请检查网络或确认后台已开启。'
  if (/安全连接|SSL|证书|合法域名/.test(m)) return '连接失败：请确认小程序已配置合法请求域名与 HTTPS。'
  if (/未收到有效回答|流式返回错误/.test(m)) return m.endsWith('。') ? m : m + '。'
  if (/服务异常\s*\(\d+\)/.test(m)) return '服务暂时异常，请稍后再试。'
  if (m && m.length <= 120) return m
  return '抱歉，服务暂时不可用，请稍后再试。'
}

function toastForSendError(err) {
  const m = (err && err.message) ? String(err.message) : ''
  let title = '发送失败，请稍后重试'
  if (/超时/.test(m)) title = '请求超时'
  else if (/无法连接|连接服务器/.test(m)) title = '无法连接服务'
  else if (/未收到有效回答/.test(m)) title = '未收到回答'
  else if (/网络异常/.test(m)) title = '网络异常'
  wx.showToast({ title, icon: 'none', duration: 2800 })
}

Page({
  /**
   * 页面的初始数据
   */
  data: {
    // 消息列表
    messages: [],
    // 输入框值
    inputValue: '',
    // 加载状态
    isLoading: false,
    // 滚动目标ID
    scrollToView: '',
    // 会话ID
    sessionId: null,
    // 会话未就绪（创建失败）
    sessionError: false,
    // 唯一数据源：GET /quick-actions（backend/config/app.py QUICK_ACTIONS）。勿在此重复维护列表，避免与后端漂移。
    quickActions: []
  },

  /**
   * 生命周期函数--监听页面加载
   */
  onLoad(options) {
    this.initSession()
    this.loadQuickActions()
  },

  /**
   * 生命周期函数--监听页面显示
   */
  onShow() {
    // 恢复未发送的草稿
    const draft = Storage.getDraft()
    if (draft) {
      this.setData({ inputValue: draft })
    }
  },

  /**
   * 生命周期函数--监听页面隐藏
   */
  onHide() {
    // 保存草稿
    Storage.setDraft(this.data.inputValue)
  },

  /**
   * 从本地恢复 session_id。真正建会话在首条消息由服务端完成，减少一次 POST /sessions。
   */
  async _createOrRestoreSession() {
    const sessionId = Storage.getSessionId()
    this.setData({ sessionId: sessionId || null, sessionError: false })
    return true
  },

  /**
   * 初始化会话
   */
  async initSession() {
    await this._createOrRestoreSession()
  },

  /**
   * 顶部重试
   */
  onRetrySession() {
    this._createOrRestoreSession()
  },

  /**
   * 加载快捷语句配置（先读本地缓存再拉取）
   */
  async loadQuickActions() {
    const cached = Storage.getQuickActions()
    if (cached && cached.length > 0) {
      this.setData({ quickActions: cached })
    }
    try {
      const res = await API.getQuickActions()
      if (res && res.length > 0) {
        Storage.setQuickActions(res)
        this.setData({ quickActions: res })
      }
    } catch (err) {
      console.error('加载快捷配置失败:', err)
    }
  },

  /**
   * 发送消息
   */
  async onSendMessage(e) {
    const content = e.detail.content.trim()
    if (!content || this.data.isLoading) return

    if (this.data.sessionError) {
      await this._createOrRestoreSession()
    }

    // 生成消息ID
    const messageId = 'msg_' + Date.now()

    const userMessage = {
      id: messageId,
      type: 'user',
      content,
      timestamp: Date.now(),
      status: 'sent'
    }

    const messages = trimMessagesTail(this.data.messages.concat(userMessage))
    this.setData({
      messages: messages,
      inputValue: '',
      isLoading: true,
      scrollToView: 'bottom-anchor'
    })

    // 清除草稿
    Storage.setDraft('')

    const aiMessageId = 'msg_' + (Date.now() + 1)
    const streamingAIMessage = {
      id: aiMessageId,
      type: 'ai',
      content: '',
      timestamp: Date.now(),
      status: 'sending',
      sources: []
    }

    this.setData({
      messages: trimMessagesTail(messages.concat(streamingAIMessage)),
      scrollToView: 'bottom-anchor'
    })

    // 发送到后端（优先流式）
    try {
      let deltaBuffer = ''
      let deltaFlushTimer = null
      let streamContentFlushCount = 0
      const updateAIMessage = patch => {
        const idx = this.data.messages.findIndex(msg => msg.id === aiMessageId)
        if (idx === -1) return
        const payload = {}
        if ('content' in patch) {
          payload[`messages[${idx}].content`] = patch.content
          streamContentFlushCount += 1
          if (streamContentFlushCount % 3 === 0) {
            payload.scrollToView = 'bottom-anchor'
          }
        }
        if ('sources' in patch) payload[`messages[${idx}].sources`] = patch.sources
        if ('status' in patch) {
          payload[`messages[${idx}].status`] = patch.status
          payload.scrollToView = 'bottom-anchor'
        }
        if (Object.keys(payload).length) this.setData(payload)
      }

      const flushDelta = (force = false) => {
        if (!deltaBuffer) return
        if (!force && deltaFlushTimer) return

        const list = this.data.messages
        const idx = list.findIndex(msg => msg.id === aiMessageId)
        if (idx === -1) return
        const cur = list[idx]
        const nextContent = (cur && cur.content ? cur.content : '') + deltaBuffer
        deltaBuffer = ''
        updateAIMessage({ content: nextContent })
      }

      const scheduleDeltaFlush = () => {
        if (deltaBuffer.length >= STREAM_FLUSH_WHEN_BUFFER_GE) {
          if (deltaFlushTimer) {
            clearTimeout(deltaFlushTimer)
            deltaFlushTimer = null
          }
          flushDelta(true)
          return
        }
        if (deltaFlushTimer) return
        deltaFlushTimer = setTimeout(() => {
          deltaFlushTimer = null
          flushDelta(true)
        }, STREAM_DEBOUNCE_MS)
      }

      const streamOptions = {
        onStart: startData => {
          if (!startData || !startData.session_id) return
          if (startData.session_replaced) {
            Storage.setSessionId(startData.session_id)
            this.setData({
              sessionId: startData.session_id,
              messages: trimMessagesTail([userMessage, streamingAIMessage])
            })
            return
          }
          if (startData.session_id !== this.data.sessionId) {
            Storage.setSessionId(startData.session_id)
            this.setData({ sessionId: startData.session_id })
          }
        },
        onSources: streamSources => {
          updateAIMessage({
            sources: Array.isArray(streamSources) ? streamSources : []
          })
        },
        onDelta: delta => {
          if (!delta) return
          deltaBuffer += delta
          scheduleDeltaFlush()
        },
        onEnd: () => {
          if (deltaFlushTimer) {
            clearTimeout(deltaFlushTimer)
            deltaFlushTimer = null
          }
          flushDelta(true)
          updateAIMessage({ status: 'sent' })
        },
        onError: () => {}
      }

      const streamTask = API.sendMessageStream(
        this.data.sessionId || '',
        content,
        streamOptions
      )
      // 存到页面实例上，供"停止生成"按钮调用 abort
      this.streamTask = streamTask

      let res
      try {
        res = await streamTask
      } finally {
        if (this.streamTask === streamTask) {
          this.streamTask = null
        }
      }

      if (res && res.session_replaced && res.session_id) {
        Storage.setSessionId(res.session_id)
        this.setData({
          sessionId: res.session_id,
          messages: trimMessagesTail([userMessage, streamingAIMessage])
        })
      } else if (res && res.session_id && res.session_id !== this.data.sessionId) {
        Storage.setSessionId(res.session_id)
        this.setData({ sessionId: res.session_id })
      }

      if (deltaFlushTimer) {
        clearTimeout(deltaFlushTimer)
        deltaFlushTimer = null
      }
      flushDelta(true)

      if (res && res.aborted) {
        const idx = this.data.messages.findIndex(msg => msg.id === aiMessageId)
        if (idx >= 0) {
          const cur = this.data.messages[idx]
          const hasContent = cur && String(cur.content || '').trim()
          this.setData({
            [`messages[${idx}].content`]: hasContent
              ? cur.content
              : '（已停止生成）',
            [`messages[${idx}].status`]: 'sent'
          })
        }
      }

      // 兜底：如果流式未触发增量内容，使用最终结果补全
      const finalMsg = this.data.messages.find(msg => msg.id === aiMessageId)
      if (finalMsg && !finalMsg.content && res.answer) {
        updateAIMessage({
          content: res.answer,
          sources: res.sources || [],
          status: 'sent'
        })
      }

      const merged = String((res && res.answer) || '').trim()
      if (merged) {
        const fm = this.data.messages.find(msg => msg.id === aiMessageId)
        if (fm && !String(fm.content || '').trim()) {
          updateAIMessage({
            content: merged,
            sources: (res && res.sources) || [],
            status: 'sent'
          })
        }
      }

      this.setData({
        messages: trimMessagesTail(this.data.messages),
        isLoading: false,
        scrollToView: 'bottom-anchor'
      })
    } catch (err) {
      if (err && err.code === 'STREAM_ABORTED') {
        // 用户主动停止：保留已生成内容（如有），未生成时给占位提示
        const idx = this.data.messages.findIndex(msg => msg.id === aiMessageId)
        if (idx >= 0) {
          const cur = this.data.messages[idx]
          const hasContent = cur && String(cur.content || '').trim()
          this.setData({
            [`messages[${idx}].content`]: hasContent ? cur.content : '（已停止生成）',
            [`messages[${idx}].status`]: 'sent',
            isLoading: false,
            scrollToView: 'bottom-anchor'
          })
        } else {
          this.setData({ isLoading: false })
        }
        return
      }
      console.error('发送消息失败:', err)
      toastForSendError(err)

      const errorMessage = {
        id: 'msg_' + Date.now(),
        type: 'ai',
        content: friendlyChatErrorText(err),
        timestamp: Date.now(),
        status: 'error'
      }

      this.setData({
        messages: trimMessagesTail(
          this.data.messages
            .filter(msg => msg.id !== aiMessageId)
            .concat(errorMessage)
        ),
        isLoading: false,
        scrollToView: 'bottom-anchor'
      })
    }
  },

  /**
   * 快捷语句点击
   */
  onQuickActionTap(e) {
    const action = e.detail
    this.onSendMessage({ detail: { content: action.query } })
  },

  /**
   * 停止当前流式生成（用户点击"停止"按钮）
   */
  onInputStop() {
    const task = this.streamTask
    if (!task || typeof task.abort !== 'function') return
    try {
      task.abort()
    } catch (e) {
      console.warn('停止流式失败:', e)
    }
  },

  /**
   * 输入内容变化
   */
  onInputChange(e) {
    this.setData({
      inputValue: e.detail.value || ''
    })
  },

  /**
   * 输入框聚焦
   */
  onInputFocus() {
    // 延迟滚动到底部，等待键盘弹出
    setTimeout(() => {
      this.setData({ scrollToView: 'bottom-anchor' })
    }, 300)
  },

  /**
   * 输入框失焦
   */
  onInputBlur(e) {
    // 保存草稿
    Storage.setDraft(e.detail.value || '')
  },

  /**
   * 下拉刷新历史消息
   */
  async onPullDownRefresh() {
    if (!this.data.sessionId) {
      wx.stopPullDownRefresh()
      return
    }

    try {
      const res = await API.getSessionMessages(
        this.data.sessionId,
        SESSION_MESSAGES_FETCH_LIMIT,
        0,
        true
      )
      if (res && res.session_id) {
        if (res.session_id !== this.data.sessionId) {
          Storage.setSessionId(res.session_id)
          this.setData({ sessionId: res.session_id })
        }
        if (res.session_replaced) {
          wx.showToast({ title: '原会话已失效，已切换到新对话', icon: 'none' })
        }
      }
      if (res.messages && res.messages.length > 0) {
        const historyMessages = trimMessagesTail(
          res.messages.map((msg, index) => ({
            id: 'hist_' + index,
            type: msg.role === 'user' ? 'user' : 'ai',
            content: msg.content || '',
            timestamp: new Date(msg.created_at).getTime(),
            status: 'sent'
          }))
        )

        this.setData({
          messages: historyMessages
        })
      } else if (res && res.session_replaced) {
        this.setData({ messages: [] })
      }
    } catch (err) {
      console.error('加载历史消息失败:', err)
      wx.showToast({ title: '加载历史失败', icon: 'none' })
    } finally {
      wx.stopPullDownRefresh()
    }
  }
})
