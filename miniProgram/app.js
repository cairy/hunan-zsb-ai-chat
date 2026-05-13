// app.js
App({
  onLaunch() {
    if (typeof wx.onNeedPrivacyAuthorization === 'function') {
      wx.onNeedPrivacyAuthorization(resolve => {
        // 由小程序基础库在调用敏感 API（textarea 输入等）前触发；
        // 通过 showModal 取得用户明确同意后才放行，未同意则拒绝。
        wx.showModal({
          title: '用户隐私保护提示',
          content: '为提供专升本智能问答服务，本小程序需要使用您输入的内容并向 AI 服务发送请求。继续使用即代表您同意《用户隐私协议》。',
          confirmText: '同意',
          cancelText: '不同意',
          success: r => {
            resolve({ event: r.confirm ? 'agree' : 'disagree' })
          },
          fail: () => resolve({ event: 'disagree' })
        })
      })
    }
  }
})
