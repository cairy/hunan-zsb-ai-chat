// 快捷语句组件
Component({
  /**
   * 组件的属性列表
   */
  properties: {
    // 快捷语句列表
    actions: {
      type: Array,
      value: [],
      observer(newVal) {
        // 验证数据格式
        if (newVal && newVal.length > 0) {
          const valid = newVal.every(item => item.id && item.label && item.query)
          if (!valid) {
            console.warn('quick-actions: 每个action必须包含id, label, query字段')
          }
        }
      }
    }
  },

  /**
   * 组件的初始数据
   */
  data: {

  },

  /**
   * 组件的方法列表
   */
  methods: {
    /**
     * 点击快捷语句
     */
    onActionTap(e) {
      const action = e.currentTarget.dataset.action

      if (!action || !action.query) {
        console.error('quick-actions: action数据异常', action)
        return
      }

      // 触发父组件事件
      this.triggerEvent('select', {
        id: action.id,
        label: action.label,
        query: action.query,
        icon: action.icon
      })
    }
  }
})
