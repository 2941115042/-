/**
 * 格式化价格：统一保留2位小数，添加¥符号
 * @param {number|string|null|undefined} price
 * @returns {string}
 */
export function formatPrice(price) {
  if (price === null || price === undefined || price === '') return '--'
  const num = Number(price)
  if (Number.isNaN(num)) return '--'
  return `¥${num.toFixed(2)}`
}

/**
 * 格式化日期时间：统一为 YYYY-MM-DD HH:mm
 * @param {string|Date|null|undefined} dateStr
 * @returns {string}
 */
export function formatDateTime(dateStr) {
  if (!dateStr) return '--'
  const date = new Date(dateStr)
  if (Number.isNaN(date.getTime())) return String(dateStr)
  const y = date.getFullYear()
  const m = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  const h = String(date.getHours()).padStart(2, '0')
  const min = String(date.getMinutes()).padStart(2, '0')
  return `${y}-${m}-${d} ${h}:${min}`
}

/**
 * 格式化日期：统一为 YYYY-MM-DD
 * @param {string|Date|null|undefined} dateStr
 * @returns {string}
 */
export function formatDate(dateStr) {
  if (!dateStr) return '--'
  const date = new Date(dateStr)
  if (Number.isNaN(date.getTime())) return String(dateStr)
  const y = date.getFullYear()
  const m = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}
