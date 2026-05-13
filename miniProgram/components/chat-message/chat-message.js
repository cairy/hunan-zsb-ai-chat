// 消息气泡：AI 在流式结束后将完整 Markdown 解析为 rich-text 展示（表格、标题、列表等）
const Markdown = require('../../utils/markdown')

Component({
  properties: {
    type: {
      type: String,
      value: 'user',
      observer(newVal) {
        if (newVal !== 'user' && newVal !== 'ai') {
          console.warn('chat-message: type必须是 "user" 或 "ai"')
        }
      }
    },
    content: {
      type: String,
      value: '',
      observer(newVal) {
        this.handleContentChange(newVal)
      }
    },
    timestamp: {
      type: Number,
      value: 0
    },
    status: {
      type: String,
      value: 'sent',
      observer(newVal) {
        const validStatus = ['sending', 'sent', 'error']
        if (!validStatus.includes(newVal)) {
          console.warn('chat-message: status必须是 sending/sent/error 之一')
        }
        this.handleStatusChange(newVal)
      }
    },
    sources: {
      type: Array,
      value: []
    }
  },

  data: {
    formatTime: '',
    isMarkdown: false,
    richTextNodes: []
  },

  observers: {
    timestamp(timestamp) {
      this.updateFormatTime(timestamp)
    }
  },

  methods: {
    handleContentChange(content) {
      if (this.data.type === 'user') {
        this.setData({ isMarkdown: false, richTextNodes: [] })
        return
      }
      if (this.data.status === 'sending') {
        this.setData({ isMarkdown: false, richTextNodes: [] })
        return
      }
      this.scheduleParseContent(content)
    },

    handleStatusChange(status) {
      if (this.data.type === 'user') return
      if (status === 'sent') {
        this.scheduleParseContent(this.data.content)
        return
      }
      if (status === 'sending') {
        if (this._parseMdTimer) {
          clearTimeout(this._parseMdTimer)
          this._parseMdTimer = null
        }
        this.setData({ isMarkdown: false, richTextNodes: [] })
      }
    },

    scheduleParseContent(content) {
      if (this._parseMdTimer) clearTimeout(this._parseMdTimer)
      this._parseMdTimer = setTimeout(() => {
        this._parseMdTimer = null
        this.parseContent(content)
      }, 32)
    },

    parseContent(content) {
      if (!content || typeof content !== 'string') {
        this.setData({ isMarkdown: false, richTextNodes: [] })
        return
      }
      if (this.data.type === 'user') {
        this.setData({ isMarkdown: false, richTextNodes: [] })
        return
      }

      const hasMarkdown = Markdown.hasMarkdown(content)
      if (!hasMarkdown) {
        this.setData({ isMarkdown: false, richTextNodes: [] })
        return
      }

      try {
        const nodes = Markdown.parseMarkdown(content)
        this.setData({
          isMarkdown: true,
          richTextNodes: nodes
        })
      } catch (err) {
        console.warn('chat-message: Markdown 解析失败，回退纯文本', err)
        this.setData({ isMarkdown: false, richTextNodes: [] })
      }
    },

    updateFormatTime(timestamp) {
      if (!timestamp) {
        this.setData({ formatTime: '' })
        return
      }
      const date = new Date(timestamp)
      const hours = date.getHours().toString().padStart(2, '0')
      const minutes = date.getMinutes().toString().padStart(2, '0')
      this.setData({ formatTime: `${hours}:${minutes}` })
    },

    onMessageTap() {
      this.triggerEvent('tap', { type: this.data.type, content: this.data.content })
    },

    onMessageLongPress() {
      wx.setClipboardData({
        data: this.data.content,
        success: () => {
          wx.showToast({ title: '已复制', icon: 'success', duration: 1500 })
        }
      })
      this.triggerEvent('longpress', { type: this.data.type, content: this.data.content })
    }
  },

  lifetimes: {
    attached() {
      this.updateFormatTime(this.data.timestamp)
      this.scheduleParseContent(this.data.content)
    },
    detached() {
      if (this._parseMdTimer) {
        clearTimeout(this._parseMdTimer)
        this._parseMdTimer = null
      }
    }
  }
})
