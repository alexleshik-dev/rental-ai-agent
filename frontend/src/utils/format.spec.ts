import { describe, expect, it } from 'vitest'
import { DASH, dateRange, dateTime, money, phone } from '@/utils/format'

describe('телефон', () => {
  it('приводит номер к привычному виду', () => {
    expect(phone('+79165554433')).toBe('+7 916 555-44-33')
    expect(phone('89165554433')).toBe('+7 916 555-44-33')
    expect(phone('9165554433')).toBe('+7 916 555-44-33')
    expect(phone('+7 (916) 555-44-33')).toBe('+7 916 555-44-33')
  })

  it('незнакомый формат отдаёт как есть, чтобы не потерять данные', () => {
    expect(phone('доб. 12')).toBe('доб. 12')
    expect(phone('+49 30 1234')).toBe('+49 30 1234')
    expect(phone(null)).toBe('')
  })
})

describe('пустые значения', () => {
  it('суммы и даты без данных показываются прочерком', () => {
    expect(money(null)).toBe(DASH)
    expect(money('10 500 ₽')).toBe('10 500 ₽')
    expect(dateRange(null, null)).toBe(DASH)
    expect(dateTime(null)).toBe(DASH)
  })
})

describe('период проживания', () => {
  it('год показывается один раз в конце', () => {
    expect(dateRange('2026-11-20', '2026-11-23')).toBe('20.11 → 23.11.2026')
  })

  it('одна дата показывается целиком', () => {
    expect(dateRange('2026-11-20', null)).toBe('20.11.2026')
  })
})
