const dev = process.env.NODE_ENV == 'development'
const devServer = import.meta.env.VITE_API_SERVER || 'http://localhost:3000'
// Set by vite.config.js: true when built on a studio dev box (STUDIO_APP was set during the build).
const studioApp = __STUDIO_APP__

// initial state
export const state = {
  isDev: dev,
  isStudioApp: studioApp,
  server: dev ? devServer : '/Prod',
  adminPrefix: '/api/admin/',
  aiCoding: localStorage.getItem('aiCoding') == 'true',
  aiCodingWidth: localStorage.getItem('aiCodingWidth') || '380',
  allowSignUp: false,
}

// mutations
export const mutations = {
  setAiCoding (state, coding) {
    state.aiCoding = coding
    localStorage.setItem('aiCoding', JSON.stringify(coding))
  },
  toggleAiCoding (state) {
    state.aiCoding = !state.aiCoding
    localStorage.setItem('aiCoding', JSON.stringify(state.aiCoding))
  },
  setAiCodingWidth (state, width) {
    state.aiCodingWidth = width
    localStorage.setItem('aiCodingWidth', width)
  },
  setAllowSignUp (state, val) {
    state.allowSignUp = val
  },
}

export default {
  namespaced: true,
  state,
  mutations
}
