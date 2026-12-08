import { defineStore } from 'pinia'
import { ref } from 'vue'

/**
 * 全局 UI 状态。
 *
 * selectionActive：是否有任意画廊进入「选择模式」。
 * spotlightOpen：全局 ⌘K 寻影指令台是否打开。
 */
export const useUiStore = defineStore('ui', () => {
  const selectionActive = ref(false)
  const agentOpen = ref(false)
  const spotlightOpen = ref(false)
  const pendingAgentPrompt = ref('')
  const pendingAgentAutoSend = ref(false)
  const pendingAgentMode = ref<'assistant' | 'search'>('assistant')

  const setSelectionActive = (v: boolean) => {
    selectionActive.value = v
  }

  const setAgentOpen = (v: boolean) => {
    agentOpen.value = v
  }

  const setSpotlightOpen = (v: boolean) => {
    spotlightOpen.value = v
  }
  const openSpotlight = () => setSpotlightOpen(true)
  const closeSpotlight = () => setSpotlightOpen(false)
  const toggleSpotlight = () => setSpotlightOpen(!spotlightOpen.value)

  const openAgent = () => setAgentOpen(true)
  const openAgentWithPrompt = (prompt: string, autoSend = false, mode: 'assistant' | 'search' = 'assistant') => {
    pendingAgentPrompt.value = prompt
    pendingAgentAutoSend.value = autoSend
    pendingAgentMode.value = mode
    setAgentOpen(true)
  }
  const consumeAgentPrompt = () => {
    const request = { prompt: pendingAgentPrompt.value, autoSend: pendingAgentAutoSend.value, mode: pendingAgentMode.value }
    pendingAgentPrompt.value = ''
    pendingAgentAutoSend.value = false
    pendingAgentMode.value = 'assistant'
    return request
  }
  const closeAgent = () => setAgentOpen(false)

  return {
    selectionActive,
    agentOpen,
    spotlightOpen,
    pendingAgentPrompt,
    pendingAgentAutoSend,
    setSelectionActive,
    setAgentOpen,
    setSpotlightOpen,
    openSpotlight,
    closeSpotlight,
    toggleSpotlight,
    openAgent,
    openAgentWithPrompt,
    consumeAgentPrompt,
    closeAgent,
  }
})
