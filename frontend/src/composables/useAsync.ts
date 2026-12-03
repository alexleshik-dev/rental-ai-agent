/**
 * Загрузка данных с состоянием «идёт / ошибка».
 * Намеренно простой вариант вместо хранилища: кабинету хватает.
 */
import { ref, type Ref } from 'vue'
import { ApiError } from '@/api/client'

export function useAsync<T>(loader: () => Promise<T>) {
  const data = ref<T | null>(null) as Ref<T | null>
  const loading = ref(false)
  const error = ref<string | null>(null)

  async function run(): Promise<void> {
    loading.value = true
    error.value = null
    try {
      data.value = await loader()
    } catch (exc) {
      error.value = exc instanceof ApiError ? exc.message : 'не удалось загрузить данные'
      data.value = null
    } finally {
      loading.value = false
    }
  }

  return { data, loading, error, run }
}
