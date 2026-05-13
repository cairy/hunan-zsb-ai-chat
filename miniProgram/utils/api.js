/**
 * API请求封装
 * 封装与后端HTTP服务的通信接口
 *
 * 推荐集成（会话）：以发消息（/chat 或 /chat/stream）为主，进页不必先 createSession。
 * 本地可存 session_id 或先留空；服务端在失效时会当次建会话，响应与 SSE start 中回传
 * session_id，并可能带 session_replaced。POST /sessions 仅作可选显式建号用。
 */

/**
 * API_BASE 与开发环境标记从 ``utils/env`` 注入；部署时只需修改 env.js 一处即可。
 */
const { resolveApiBase, getMiniProgramEnv, PRODUCTION_API_BASE } = require('./env')

const _isDevelop = getMiniProgramEnv() === 'develop'

if (!_isDevelop && /example\.com/.test(PRODUCTION_API_BASE)) {
  console.warn('[API] 请在 miniProgram/utils/env.js 中替换 PRODUCTION_API_BASE，并确保已在小程序后台配置合法域名')
}

// API基础配置
const API_CONFIG = {
  baseURL: resolveApiBase(),

  // 请求超时时间（毫秒）——长问答适当加长
  timeout: 30000,

  // 是否开启调试日志（仅本地开发开启）
  debug: _isDevelop
}

/** 聊天接口超时（流式与普通问答） */
const CHAT_TIMEOUT_MS = Math.max(API_CONFIG.timeout, 90000)

/**
 * 将 wx.request fail 转为用户可理解的文案
 */
/**
 * 是否会话在服务端已失效（不存在 / 已过期 / 被关闭），可触发前端换新 session 后重试。
 * @param {Error & { code?: string }} [err]
 */
function isSessionGoneError(err) {
  if (!err) return false
  if (err.code === 'SESSION_EXPIRED' || err.code === 'SESSION_NOT_FOUND') {
    return true
  }
  const m = err.message ? String(err.message) : ''
  return m.includes('会话不存在') || m.includes('已过期')
}

/**
 * @param {string} message
 * @param {string} [code]
 * @returns {Error & { code?: string }}
 */
function makeApiError(message, code) {
  const e = new Error(message)
  if (code) e.code = code
  return e
}

function formatNetworkFail(err) {
  const msg = (err && err.errMsg) || ''
  if (/timeout/i.test(msg) || /timed out/i.test(msg)) {
    return '请求超时，请检查网络后重试'
  }
  if (/fail\s+connect/i.test(msg) || /connection\s+refused/i.test(msg)) {
    return '无法连接服务器，请确认服务是否开启或网络是否正常'
  }
  if (/invalid\s+ssl/i.test(msg) || /certificate/i.test(msg)) {
    return '安全连接失败，请检查服务端证书与合法域名配置'
  }
  if (msg) {
    return '网络异常：' + msg
  }
  return '网络请求失败'
}

/**
 * 通用请求方法
 * @param {string} method - 请求方法
 * @param {string} path - API路径
 * @param {Object} data - 请求数据
 * @returns {Promise}
 */
function request(method, path, data = {}, options = {}) {
  const timeout = options.timeout || API_CONFIG.timeout
  return new Promise((resolve, reject) => {
    if (API_CONFIG.debug) {
      console.log(`[API] ${method} ${path}`, data)
    }

    const url = `${API_CONFIG.baseURL}${path}`

    wx.request({
      url: url,
      method: method,
      data: method === 'GET' ? data : data,
      header: {
        'Content-Type': 'application/json'
      },
      timeout: timeout,
      success: res => {
        if (API_CONFIG.debug) {
          console.log(`[API Response]`, res.data)
        }

        // 后端直接返回数据；FastAPI HTTPException 为 { detail: string | { code, message } }
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(res.data)
        } else {
          const d = res.data && res.data.detail
          let msg = `请求失败: ${res.statusCode}`
          let code
          if (d && typeof d === 'object' && d.message) {
            msg = d.message
            if (d.code) code = d.code
          } else if (typeof d === 'string') {
            msg = d
          }
          reject(makeApiError(msg, code))
        }
      },
      fail: err => {
        if (API_CONFIG.debug) {
          console.error(`[API Error]`, err)
        }
        reject(new Error(formatNetworkFail(err)))
      }
    })
  })
}

function decodeChunk(arrayBuffer) {
  if (typeof TextDecoder !== 'undefined') {
    return new TextDecoder('utf-8').decode(arrayBuffer)
  }

  const uint8 = new Uint8Array(arrayBuffer)
  let raw = ''
  for (let i = 0; i < uint8.length; i += 1) {
    raw += String.fromCharCode(uint8[i])
  }

  try {
    return decodeURIComponent(escape(raw))
  } catch (err) {
    return raw
  }
}

function parseSSEBlock(block) {
  const lines = block.split('\n')
  let event = 'message'
  const dataLines = []

  lines.forEach(line => {
    if (line.startsWith('event:')) {
      event = line.slice(6).trim()
    } else if (line.startsWith('data:')) {
      dataLines.push(line.slice(5).trim())
    }
  })

  if (!dataLines.length) {
    return null
  }

  const rawData = dataLines.join('\n')
  let data = {}
  try {
    data = JSON.parse(rawData)
  } catch (err) {
    data = { content: rawData }
  }

  return { event, data }
}

/**
 * API 接口定义
 */
const API = {
  /**
   * ========== 会话管理 ==========
   */

  /**
   * 创建新会话
   * @param {string} userId - 用户ID（可选）
   * @param {Object} metadata - 会话元数据（可选）
   * @returns {Promise<{session_id: string, created_at: string, expired_at: string}>}
   */
  createSession(userId, metadata) {
    return request('POST', '/sessions', {
      user_id: userId,
      metadata: metadata
    })
  },

  /**
   * ========== 聊天功能 ==========
   */

  /**
   * 发送消息
   * @param {string} sessionId - 会话ID
   * @param {string} message - 用户消息
   * @param {string} userId - 用户ID（可选）
   * @param {string} [clientRequestId] - 客户端幂等键（可选），与流式共用可避免重复落库
   * @returns {Promise<{session_id: string, message_id: string, answer: string, sources: Array, usage: Object, created_at: string}>}
   */
  sendMessage(sessionId, message, userId, clientRequestId) {
    const payload = {
      session_id: sessionId,
      message: message,
      user_id: userId
    }
    if (clientRequestId) {
      payload.client_request_id = clientRequestId
    }
    return request('POST', '/chat', payload, {
      timeout: CHAT_TIMEOUT_MS
    })
  },

  /**
   * 流式发送消息（SSE），失败自动回退到普通 /chat
   * @param {string} sessionId
   * @param {string} message
   * @param {Object} options
   * @returns {Promise<{session_id: string, answer: string, sources: Array, usage: Object}>}
   */
  sendMessageStream(sessionId, message, options = {}) {
    const {
      userId,
      onStart,
      onSources,
      onDelta,
      onEnd,
      onError,
      clientRequestId: clientRequestIdOpt,
      /** 流式拼接全文上限（默认足够长；仍可在调用处覆盖） */
      maxBufferedAnswerChars = 2000000
    } = options

    const clientRequestId =
      clientRequestIdOpt ||
      `req_${Date.now()}_${Math.random().toString(36).slice(2, 14)}`

    /**
     * 仅在未收到任何 SSE 片段时回退到 /chat，避免会话里重复写入用户消息。
     */
    const fallbackToNormal = async () => {
      if (API_CONFIG.debug) {
        console.warn('[API Stream] 回退到普通 /chat（未收到流式数据）')
      }
      const fallbackRes = await this.sendMessage(
        sessionId,
        message,
        userId,
        clientRequestId
      )
      if (typeof onDelta === 'function' && fallbackRes.answer) {
        onDelta(fallbackRes.answer)
      }
      if (typeof onSources === 'function' && Array.isArray(fallbackRes.sources)) {
        onSources(fallbackRes.sources)
      }
      if (typeof onEnd === 'function') {
        onEnd({
          usage: fallbackRes.usage || {},
          latency_ms: null
        })
      }
      return fallbackRes
    }

    let requestTaskRef = null
    let abortRequested = false
    let aborted = false

    const streamPromise = new Promise((resolve, reject) => {
      const url = `${API_CONFIG.baseURL}/chat/stream`
      let sseBuffer = ''
      let fullAnswer = ''
      let sources = []
      let usage = {}
      let resolved = false
      let streamSessionId = sessionId
      /** 是否收到任意 SSE 块（一旦为真，禁止再 POST /chat 以免重复发用户消息） */
      let receivedAnyEvent = false
      /** 服务端 event:error 或解析到的致命错误 */
      let streamFatalMessage = ''
      /** 与 streamFatalMessage 成对的 code（如 SESSION_EXPIRED） */
      let streamFatalCode = ''

      const requestTask = wx.request({
        url,
        method: 'POST',
        data: {
          session_id: sessionId,
          message,
          user_id: userId,
          client_request_id: clientRequestId
        },
        header: {
          'Content-Type': 'application/json',
          Accept: 'text/event-stream'
        },
        timeout: CHAT_TIMEOUT_MS,
        enableChunked: true,
        success: async res => {
          if (resolved) return
          if (res.statusCode >= 200 && res.statusCode < 300) {
            if (!receivedAnyEvent) {
              try {
                const fallbackRes = await fallbackToNormal()
                resolved = true
                resolve(fallbackRes)
              } catch (fallbackErr) {
                resolved = true
                reject(fallbackErr)
              }
              return
            }

            if (streamFatalMessage) {
              resolved = true
              reject(makeApiError(streamFatalMessage, streamFatalCode))
              return
            }

            const trimmed = (fullAnswer || '').trim()
            if (!trimmed) {
              resolved = true
              reject(new Error('未收到有效回答，请稍后重试'))
              return
            }

            resolved = true
            resolve({
              session_id: streamSessionId,
              answer: fullAnswer,
              sources,
              usage
            })
            return
          }

          if (!receivedAnyEvent) {
            try {
              const fallbackRes = await fallbackToNormal()
              resolved = true
              resolve(fallbackRes)
            } catch (fallbackErr) {
              resolved = true
              reject(fallbackErr)
            }
          } else {
            resolved = true
            reject(new Error(`服务异常 (${res.statusCode})，请稍后重试`))
          }
        },
        fail: async err => {
          if (resolved) return
          const isAbort = aborted || (err && err.errMsg && /abort/i.test(err.errMsg))
          if (isAbort) {
            aborted = true
            resolved = true
            if (receivedAnyEvent && fullAnswer) {
              resolve({
                session_id: streamSessionId,
                answer: fullAnswer,
                sources,
                usage,
                aborted: true
              })
            } else {
              reject(makeApiError('已停止生成', 'STREAM_ABORTED'))
            }
            return
          }
          const netMsg = formatNetworkFail(err)
          if (!receivedAnyEvent) {
            try {
              const fallbackRes = await fallbackToNormal()
              resolved = true
              resolve(fallbackRes)
            } catch (fallbackErr) {
              if (typeof onError === 'function') {
                onError(fallbackErr)
              }
              resolved = true
              const msg =
                fallbackErr && fallbackErr.message
                  ? fallbackErr.message
                  : formatNetworkFail(err)
              reject(new Error(msg))
            }
          } else {
            if (typeof onError === 'function') {
              onError(new Error(netMsg))
            }
            resolved = true
            reject(new Error(netMsg))
          }
        }
      })
      requestTaskRef = requestTask
      if (abortRequested && requestTask && typeof requestTask.abort === 'function') {
        try {
          requestTask.abort()
        } catch (e) {
          // 已断开或不支持 abort
        }
      }

      if (!requestTask || typeof requestTask.onChunkReceived !== 'function') {
        fallbackToNormal()
          .then(res => resolve(res))
          .catch(err => reject(err))
        return
      }

      requestTask.onChunkReceived(chunk => {
        const text = decodeChunk(chunk.data)
        sseBuffer += text.replace(/\r\n/g, '\n')

        const blocks = sseBuffer.split('\n\n')
        sseBuffer = blocks.pop() || ''

        blocks.forEach(block => {
          const event = parseSSEBlock(block)
          if (!event) return

          const { event: eventType, data } = event
          receivedAnyEvent = true
          if (eventType === 'start') {
            streamSessionId = data.session_id || streamSessionId
            if (typeof onStart === 'function') {
              onStart(data)
            }
            return
          }

          if (eventType === 'sources') {
            sources = data.sources || []
            if (typeof onSources === 'function') {
              onSources(sources)
            }
            return
          }

          if (eventType === 'delta') {
            const delta = data.content || ''
            if (fullAnswer.length < maxBufferedAnswerChars) {
              const room = maxBufferedAnswerChars - fullAnswer.length
              fullAnswer += room > 0 ? delta.slice(0, room) : ''
            }
            if (typeof onDelta === 'function' && delta) {
              onDelta(delta)
            }
            return
          }

          if (eventType === 'end') {
            usage = data.usage || {}
            if (typeof onEnd === 'function') {
              onEnd(data)
            }
            return
          }

          if (eventType === 'error') {
            const em = (data && data.message) || '流式返回错误'
            const ec = (data && data.code) || ''
            streamFatalMessage = em
            streamFatalCode = ec
            const oerr = makeApiError(em, ec)
            if (typeof onError === 'function') {
              onError(oerr)
            }
          }
        })
      })
    })

    streamPromise.abort = () => {
      if (aborted) return
      aborted = true
      abortRequested = true
      if (requestTaskRef && typeof requestTaskRef.abort === 'function') {
        try {
          requestTaskRef.abort()
        } catch (e) {
          // 已断开或不支持 abort
        }
      }
    }

    return streamPromise
  },

  /**
   * 获取会话历史消息
   * @param {string} sessionId - 会话ID
   * @param {number} limit - 返回消息数量限制（默认100）
   * @param {number} offset - 偏移量（默认0）
   * @returns {Promise<{session_id: string, messages: Array, total: number}>}
   */
  getSessionMessages(sessionId, limit = 100, offset = 0, recent = false) {
    let q = `limit=${limit}&offset=${offset}`
    if (recent) q += '&recent=true'
    return request('GET', `/sessions/${sessionId}/messages?${q}`)
  },

  /**
   * ========== 配置相关 ==========
   */

  /**
   * 获取快捷语句配置
   * @returns {Promise<Array<{id: string, label: string, query: string, icon?: string}>>}
   */
  getQuickActions() {
    return request('GET', '/quick-actions')
  },

  /**
   * ========== 调试接口 ==========
   */

  /**
   * 健康检查
   * @returns {Promise<{status: string, service: string}>}
   */
  healthCheck() {
    return request('GET', '/health')
  },

  /**
   * 是否会话在服务端已失效，用于自动换新 session 后重试
   */
  isSessionGoneError
}

module.exports = API
