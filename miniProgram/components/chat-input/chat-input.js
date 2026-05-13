// 输入框组件
Component({
  /**
   * 组件的属性列表
   */
  properties: {
    // 输入值
    value: {
      type: String,
      value: ''
    },
    // 占位文本
    placeholder: {
      type: String,
      value: '请输入您的问题...'
    },
    // 最大长度
    maxLength: {
      type: Number,
      value: 500
    },
    // 是否禁用
    disabled: {
      type: Boolean,
      value: false
    },
    // 是否显示字数统计
    showCount: {
      type: Boolean,
      value: true
    }
  },

  /**
   * 组件的初始数据
   */
  data: {
    canSend: false,       // 是否可以发送
    isFocused: false      // 是否聚焦
  },

  /**
   * 数据监听器
   */
  observers: {
    'value': function(value) {
      this.setData({
        canSend: value.trim().length > 0
      })
    }
  },

  /**
   * 组件的方法列表
   */
  methods: {
    /**
     * 输入事件
     */
    onInput(e) {
      const value = e.detail.value

      // 更新可发送状态
      this.setData({
        canSend: value.trim().length > 0
      })

      // 触发父组件
      this.triggerEvent('input', { value })
    },

    /**
     * 聚焦事件
     */
    onFocus(e) {
      this.setData({ isFocused: true })
      this.triggerEvent('focus', { value: e.detail.value })
    },

    /**
     * 失焦事件
     */
    onBlur(e) {
      this.setData({ isFocused: false })
      this.triggerEvent('blur', { value: e.detail.value })
    },

    /**
     * 键盘确认事件
     */
    onConfirm(e) {
      const value = e.detail.value.trim()
      if (value && !this.properties.disabled) {
        this.triggerEvent('send', { content: value })
      }
    },

    /**
     * 点击发送按钮
     */
    onSend() {
      const value = this.properties.value.trim()
      if (value && !this.properties.disabled) {
        this.triggerEvent('send', { content: value })
      }
    },

    /**
     * 点击停止按钮（流式生成中替换发送按钮位）
     */
    onStop() {
      this.triggerEvent('stop')
    },

    /**
     * 清空输入
     */
    clear() {
      this.setData({
        value: '',
        canSend: false
      })
    },

    /**
     * 设置输入值（外部调用）
     */
    setValue(value) {
      this.setData({
        value: value,
        canSend: value.trim().length > 0
      })
    }
  }
})
