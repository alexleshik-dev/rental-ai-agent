/**
 * Проверка клиента API: разбор успешных ответов и ошибок.
 *
 * Клиент тонкий, но именно через него кабинет показывает ошибки сервера
 * пользователю, поэтому важно, что текст ошибки берётся из ответа, а не
 * теряется.
 */

import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from './client'

function mockFetch(response: {
  ok: boolean
  status: number
  text: string
}) {
  const spy = vi.fn().mockResolvedValue({
    ok: response.ok,
    status: response.status,
    text: async () => response.text,
  })
  vi.stubGlobal('fetch', spy)
  return spy
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('клиент API', () => {
  it('разбирает успешный ответ в объект', async () => {
    mockFetch({ ok: true, status: 200, text: '{"leads":[{"id":"1"}]}' })

    const data = await api.get<{ leads: { id: string }[] }>('/api/leads')

    expect(data.leads).toHaveLength(1)
    expect(data.leads[0].id).toBe('1')
  })

  it('берёт текст ошибки из ответа сервера', async () => {
    mockFetch({
      ok: false,
      status: 400,
      text: '{"error":"bad_param","message":"идентификатор заявки «abc» имеет неверный формат"}',
    })

    await expect(api.get('/api/leads/abc')).rejects.toThrow(
      'идентификатор заявки «abc» имеет неверный формат',
    )
  })

  it('сохраняет код и статус ошибки для разбора на экране', async () => {
    mockFetch({
      ok: false,
      status: 503,
      text: '{"error":"channel_unavailable","message":"канал не принимает сообщения"}',
    })

    const error = await api.get('/webhooks/telegram').catch((e: unknown) => e)

    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).status).toBe(503)
    expect((error as ApiError).code).toBe('channel_unavailable')
  })

  it('подставляет понятный текст, если сервер ответил без тела', async () => {
    mockFetch({ ok: false, status: 500, text: '' })

    await expect(api.get('/api/leads')).rejects.toThrow('Ошибка запроса: 500')
  })

  it('переживает ответ, который не является JSON', async () => {
    mockFetch({ ok: false, status: 502, text: '<html>плохой шлюз</html>' })

    const error = await api.get('/api/leads').catch((e: unknown) => e)

    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).code).toBe('http_error')
    expect((error as ApiError).message).toBe('Ошибка запроса: 502')
  })

  it('отправляет POST с телом в формате JSON', async () => {
    const spy = mockFetch({ ok: true, status: 200, text: '{"reply":"ок"}' })

    await api.post('/api/webchat/messages', { conversation_id: 'test', text: 'привет' })

    expect(spy).toHaveBeenCalledOnce()
    const [path, init] = spy.mock.calls[0] as [string, RequestInit]
    expect(path).toBe('/api/webchat/messages')
    expect(init.method).toBe('POST')
    expect(JSON.parse(String(init.body))).toEqual({
      conversation_id: 'test',
      text: 'привет',
    })
  })

  it('отправляет DELETE без тела', async () => {
    const spy = mockFetch({ ok: true, status: 200, text: '{"deleted":true}' })

    await api.delete('/api/knowledge/1')

    const [, init] = spy.mock.calls[0] as [string, RequestInit]
    expect(init.method).toBe('DELETE')
    expect(init.body).toBeUndefined()
  })
})
