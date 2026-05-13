/**
 * 小程序环境与 API_BASE 集中配置。
 *
 * 部署时只需修改本文件，避免 ``utils/api.js`` 等多处散点维护。``wx.getAccountInfoSync()``
 * 给出 ``develop`` / ``trial`` / ``release`` 三档，分别对应开发者工具、体验版、正式版。
 *
 * - develop：直连本地 FastAPI（cwd = 仓库根，端口 9000，与 ``main:app`` 默认一致）
 * - trial / release：走线上 HTTPS 域名；上线前确保该域名已在小程序后台 ``request 合法域名``
 *   列表里，否则真机会拦截。
 *
 * ``trial`` 与 ``release`` 默认指向同一域名；如部署了独立预发布环境，把
 * ``API_BASE_BY_ENV.trial`` 换成对应域名即可。
 */

const PRODUCTION_API_BASE = 'https://your-scf-api-domain.example.com'

const API_BASE_BY_ENV = {
  develop: 'http://127.0.0.1:9000',
  trial: PRODUCTION_API_BASE,
  release: PRODUCTION_API_BASE
}

function getMiniProgramEnv() {
  try {
    const accountInfo = wx.getAccountInfoSync()
    return accountInfo.miniProgram.envVersion || 'develop'
  } catch (e) {
    return 'develop'
  }
}

function resolveApiBase() {
  const env = getMiniProgramEnv()
  return API_BASE_BY_ENV[env] || API_BASE_BY_ENV.release
}

module.exports = {
  PRODUCTION_API_BASE,
  API_BASE_BY_ENV,
  getMiniProgramEnv,
  resolveApiBase
}
