import { createApp } from 'vue'
import PrimeVue from 'primevue/config'
import { definePreset } from '@primevue/themes'
import Aura from '@primevue/themes/aura'
import 'primeicons/primeicons.css'
import App from './App.vue'
import router from './router'
import './assets/main.css'

/**
 * Тема кабинета.
 *
 * У базовой темы Aura акцент зелёный, а интерфейс построен на тёмно-синем:
 * рядом они спорят, и активная страница в таблице выглядела чужеродно.
 * Здесь акцент задан тем же синим, что и в остальном кабинете.
 */
const CabinetTheme = definePreset(Aura, {
  semantic: {
    primary: {
      50: '#f0f4f9',
      100: '#dbe5f0',
      200: '#b9cbe0',
      300: '#8facc9',
      400: '#5d82a8',
      500: '#24507f',
      600: '#1f4670',
      700: '#1a3a5e',
      800: '#152f4c',
      900: '#10243a',
      950: '#0a1826',
    },
  },
})

const app = createApp(App)
app.use(router)
app.use(PrimeVue, {
  theme: {
    preset: CabinetTheme,
    options: {
      darkModeSelector: '.dark',
      cssLayer: false,
    },
  },
})
app.mount('#app')
