import { defineStore } from 'pinia'
import { ref } from 'vue'

let _id = 0

export const useFlashStore = defineStore('flash', () => {
  const messages = ref([])

  function remove(id) {
    messages.value = messages.value.filter((m) => m.id !== id)
  }

  function addMessage(category, text) {
    const id = ++_id
    const item = { id, category: category || 'success', text: String(text || '') }
    messages.value = [...messages.value, item]
    window.setTimeout(() => remove(id), 6000)
  }

  return { messages, addMessage, remove }
})
