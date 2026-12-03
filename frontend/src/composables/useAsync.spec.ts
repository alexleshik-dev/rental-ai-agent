/**
 * Проверка загрузки данных в кабинете.
 *
 * Хук отвечает за три состояния экрана: идёт загрузка, данные пришли,
 * ошибка. Важно, чтобы текст ошибки сервера доходил до пользователя, а не
 * подменялся общим «не удалось загрузить».
 */

import { describe, expect, it } from 'vitest'

import { ApiError } from '@/api/client'
import { useAsync } from './useAsync'

describe('загрузка данных с состоянием', () => {
  it('отдаёт данные и снимает признак загрузки', async () => {
    const { data, loading, error, run } = useAsync(async () => ({ total: 5 }))

    const promise = run()
    expect(loading.value).toBe(true)

    await promise

    expect(loading.value).toBe(false)
    expect(error.value).toBeNull()
    expect(data.value).toEqual({ total: 5 })
  })

  it('показывает текст ошибки, которую вернул сервер', async () => {
    const { data, error, run } = useAsync(async () => {
      throw new ApiError(400, 'bad_param', 'идентификатор заявки «abc» имеет неверный формат')
    })

    await run()

    expect(error.value).toBe('идентификатор заявки «abc» имеет неверный формат')
    expect(data.value).toBeNull()
  })

  it('подставляет общий текст для непонятной ошибки', async () => {
    const { error, run } = useAsync(async () => {
      throw new Error('соединение оборвалось')
    })

    await run()

    expect(error.value).toBe('не удалось загрузить данные')
  })

  it('сбрасывает прошлую ошибку при повторной загрузке', async () => {
    let attempt = 0
    const { error, data, run } = useAsync(async () => {
      attempt += 1
      if (attempt === 1) throw new ApiError(500, 'internal', 'внутренняя ошибка')
      return { ok: true }
    })

    await run()
    expect(error.value).toBe('внутренняя ошибка')

    await run()
    expect(error.value).toBeNull()
    expect(data.value).toEqual({ ok: true })
  })
})
