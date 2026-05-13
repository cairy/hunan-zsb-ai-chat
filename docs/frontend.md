# 前端架构

前端基于微信小程序原生框架（Skyline 渲染引擎），单页面聊天应用。

**关键边界**：前端通过 HTTP 调用后端 `POST /chat` 与 `POST /chat/stream`，本地保存 `session_id`。

## 1. 页面结构

```
miniProgram/
├── app.js                          # 应用入口
├── app.json                        # 全局配置
├── app.wxss                        # 全局样式
├── sitemap.json                    # 搜索配置
├── pages/
│   └── chat/
│       ├── chat.js                 # 页面逻辑
│       ├── chat.wxml               # 页面结构
│       ├── chat.wxss               # 页面样式
│       └── chat.json               # 页面配置
├── components/
│   ├── navigation-bar/             # 导航栏组件
│   │   ├── navigation-bar.js
│   │   ├── navigation-bar.wxml
│   │   ├── navigation-bar.wxss
│   │   └── navigation-bar.json
│   ├── chat-message/               # 消息气泡组件
│   │   ├── chat-message.js
│   │   ├── chat-message.wxml
│   │   ├── chat-message.wxss
│   │   └── chat-message.json
│   ├── chat-input/                 # 输入框组件
│   │   ├── chat-input.js
│   │   ├── chat-input.wxml
│   │   ├── chat-input.wxss
│   │   └── chat-input.json
│   └── quick-actions/              # 快捷语句组件
│       ├── quick-actions.js
│       ├── quick-actions.wxml
│       ├── quick-actions.wxss
│       └── quick-actions.json
└── utils/
    ├── api.js                      # API请求封装
    ├── storage.js                  # 本地存储工具
    └── format.js                   # 格式化工具
```

## 2. 组件设计

### NavigationBar 导航栏组件

```typescript
interface NavigationBarProps {
  title: string;                  // 页面标题
  showBack?: boolean;             // 是否显示返回按钮（默认false）
  backgroundColor?: string;       // 背景色（默认透明）
  textColor?: string;             // 文字颜色（默认#333）
}

// 适配微信小程序胶囊按钮位置
// 自动计算状态栏高度和导航栏高度
// 支持沉浸式导航栏效果
```

### ChatMessage 消息气泡组件

```typescript
interface ChatMessageProps {
  type: 'user' | 'ai';           // 消息类型
  content: string;                // 消息内容（支持Markdown子集）
  timestamp: number;              // 时间戳
  status?: 'sending' | 'sent' | 'error';  // 发送状态
  sources?: Source[];             // 引用来源（AI消息）
}

interface Source {
  title: string;
  url?: string;
  snippet: string;
}
```

### ChatInput 输入组件

```typescript
interface ChatInputProps {
  onSend: (message: string) => void;     // 发送回调
  onFocus?: () => void;                   // 聚焦回调
  onBlur?: () => void;                    // 失焦回调
  disabled?: boolean;                     // 禁用状态
  placeholder?: string;                   // 占位文本
  maxLength?: number;                     // 最大长度（默认500）
}
```

### QuickActions 快捷语句组件

```typescript
interface QuickActionsProps {
  actions: QuickAction[];
  onSelect: (action: QuickAction) => void;
}

interface QuickAction {
  id: string;
  label: string;
  icon?: string;
  query: string;              // 实际发送的问题
}
```

## 3. 状态管理

采用页面级状态管理（Page Data），无需全局状态管理库：

```javascript
// pages/chat/chat.js
Page({
  data: {
    messages: [],           // 消息列表
    inputValue: '',         // 输入框值
    isLoading: false,       // 加载状态
    scrollToMessage: '',    // 滚动目标ID
    quickActions: [         // 快捷语句配置
      { id: '1', label: '报名时间', query: '专升本报名时间是什么时候？' },
      { id: '2', label: '报名条件', query: '专升本报名需要什么条件？' },
      { id: '3', label: '考试科目', query: '专升本考试科目有哪些？' },
      { id: '4', label: '录取流程', query: '专升本录取流程是怎样的？' }
    ]
  },

  // 会话管理
  sessionId: null,          // 当前会话ID

  // 方法
  onLoad() { /* 初始化会话 */ },
  onSendMessage() { /* 发送消息 */ },
  onReceiveMessage() { /* 接收消息 */ },
  onQuickActionTap() { /* 快捷语句点击 */ },
  scrollToBottom() { /* 滚动到底部 */ }
})
```

## 4. 样式规范

### 色彩系统

```css
/* 主色调 */
--primary: #4a90d9;           /* 品牌蓝 */
--primary-dark: #357abd;      /* 深蓝色 */
--primary-light: #e8f4fc;     /* 浅蓝背景 */

/* 语义色 */
--user-bubble: linear-gradient(135deg, #4a90d9 0%, #357abd 100%);
--ai-bubble: #ffffff;
--background: #f5f7fa;
--text-primary: #333333;
--text-secondary: #666666;
--text-tertiary: #999999;
--border: #e8e8e8;

/* 状态色 */
--success: #52c41a;
--warning: #faad14;
--error: #f5222d;
```

### 布局规范

- 安全区域适配：底部输入框避开TabBar
- 消息气泡最大宽度：70%屏幕宽度
- 消息间距：16rpx
- 圆角规范：气泡16rpx，按钮32rpx（药丸形）
- 字体规范：正文28rpx，标题32rpx，辅助24rpx
