const dev = process.env.NODE_ENV == 'development'
const devServer = import.meta.env.VITE_API_SERVER || 'http://localhost:3000'

// initial state
export const state = {
  isDev: dev,
  server: dev ? devServer : '/Prod',
  adminPrefix: '/api/admin/',
  aiCoding: localStorage.getItem('aiCoding') == 'true',
  aiCodingWidth: localStorage.getItem('aiCodingWidth') || '380',
  unitPrice: 19.9,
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
}

export default {
  namespaced: true,
  state,
  mutations
}
