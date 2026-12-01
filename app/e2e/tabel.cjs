// Табель и выходные (HEAD 01.12): HEAD открывает «Табель» за ноябрь (компьютер и телефон), клетку дня; сотрудник — «Выходные» и «Мой месяц».
// Данные: свой сид (смены ноября, выходные). Запуск: как smeny.cjs, SHOTS=папка для скриншотов.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const shots = process.env.SHOTS || '/var/tmp'

async function page(b, id, vp, scale = 1) {
  const ctx = await b.newContext({ viewport: vp, deviceScaleFactor: scale, timezoneId: 'Asia/Almaty', locale: 'ru-RU' })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'T' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.goto('http://127.0.0.1:4173/')
  return { p, ctx }
}
async function tab(p, name) {
  const nav = p.locator('nav')
  const btn = nav.getByRole('button', { name, exact: true })
  if (await btn.waitFor({ timeout: 3000 }).then(() => true, () => false)) return btn.click()
  await nav.locator('button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}

;(async () => {
  const b = await chromium.launch()
  const scale = +(process.env.SCALE || 1)
  // HEAD, компьютер
  let { p, ctx } = await page(b, 1000, { width: 1600, height: 900 }, scale)
  await tab(p, 'Табель')
  await p.locator('.tzgrid').waitFor()
  await p.locator('.tzmonth button').first().click()   // ноябрь
  await p.getByText('ноябрь 2026').waitFor()
  await p.locator('.tzgrid td.tc').first().waitFor()
  assert(await p.locator('.tzgrid tbody tr:not(.grp)').count() >= 6)
  await p.screenshot({ path: shots + '/tabel-pk.png', fullPage: true })
  const row = p.locator('.tzgrid tr', { hasText: 'Маликов' })
  await row.locator('td.tc').nth(11).click()
  await p.locator('.sheetbox .tzday').first().waitFor()
  await p.screenshot({ path: shots + '/tabel-pk-den.png' })
  await p.keyboard.press('Escape')
  await p.locator('.tzbar .chips').last().getByRole('button', { name: 'КПД' }).click()
  await p.screenshot({ path: shots + '/tabel-pk-kpd.png', fullPage: true })
  await ctx.close()
  // HEAD, телефон
  ;({ p, ctx } = await page(b, 1000, { width: 390, height: 844 }, scale))
  await tab(p, 'Табель')
  await p.locator('.tzgrid').waitFor()
  await p.locator('.tzmonth button').first().click()
  await p.getByText('ноябрь 2026').waitFor()
  await p.locator('.tzgrid td.tc').first().waitFor()
  await p.screenshot({ path: shots + '/tabel-phone.png' })
  await ctx.close()
  // Маликов, телефон: «Выходные» и «Мой месяц» в «Кабинете»
  ;({ p, ctx } = await page(b, 3002, { width: 390, height: 844 }, scale))
  await tab(p, 'Кабинет')
  await p.locator('#daysoff').waitFor()
  const next = p.locator('.tzoffw').nth(1)
  await next.locator('.tzoffd button').nth(2).click()
  await next.locator('.tzoffd button').nth(6).click()
  await next.getByRole('button', { name: /Сохранить/ }).click()
  await p.getByText('Сохранено.').waitFor()
  await p.locator('.tzmonth button').first().click()
  await p.getByText('ноябрь 2026').waitFor()
  await p.locator('.tzcal .tcal').first().waitFor()
  await p.locator('#daysoff').scrollIntoViewIfNeeded()
  await p.locator('#daysoff').evaluate(e => window.scrollTo(0, e.getBoundingClientRect().top + window.scrollY - 70)); await p.screenshot({ path: shots + '/tabel-sotrudnik.png', clip: { x: 0, y: 0, width: 390, height: 844 } })
  await ctx.close()
  // Ползунки в конце смены (HEAD 01.12): Маликов на объекте 1587, куратор ГИП — Ангелина
  const JPG = 'data:image/jpeg;base64,' + require('fs').readFileSync(__dirname + '/chek.png').toString('base64')
  const uid = require('crypto').randomUUID()
  const api = async (id, path, body) => (await fetch('http://127.0.0.1:8100/api' + path, { method: body ? 'POST' : 'GET',
    headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
  await api(3002, '/shifts/start', { client_uid: uid, object_id: 1587, zone_code: 'mural', started_at: new Date(Date.now() - 8 * 36e5).toISOString(), photo_before: JPG })
  ;({ p, ctx } = await page(b, 3002, { width: 390, height: 844 }, scale))
  await tab(p, 'Смена')
  await p.getByText('Готовность рисунка на объекте').waitFor()
  const rs = p.locator('.tzsliders input[type=range]')
  await rs.nth(0).fill('60'); await rs.nth(1).fill('25'); await rs.nth(2).fill('40')
  await p.locator('.tzsliders .chips').getByRole('button', { name: 'Проклейка' }).click()
  await p.locator('.tzsliders .chips').getByRole('button', { name: 'Исправление' }).click()
  assert.equal(await p.locator('.tzsliders .chips button.on').count(), 2)
  await p.locator('textarea').first().fill('Фон на левой стене, проклеил под детали')
  await p.locator('.tzsliders').evaluate(e => window.scrollTo(0, e.getBoundingClientRect().top + window.scrollY - 150))
  await p.screenshot({ path: shots + '/polzunki-smena.png' })
  await ctx.close()
  const f = await api(3002, '/shifts/finish', { client_uid: uid, ended_at: new Date().toISOString(), work_done: 'Фон на левой стене, проклеил под детали', photo_after: JPG,
    fill_pct: 60, detail_pct: 25, ready_pct: 40, works: ['tape', 'fix'] })
  assert.equal(f.status, 'submitted')
  ;({ p, ctx } = await page(b, 3001, { width: 390, height: 844 }, scale))
  await tab(p, 'Проверка')
  await p.getByText('заливка 60%').first().waitFor()
  const mine = p.locator('.row', { hasText: 'Маликов' }).filter({ hasText: 'заливка 60%' }).first()
  await mine.locator('.tzprog').getByText('✎ Поправить').click()
  await p.locator('.fixbox .tzsliders').first().waitFor()
  await p.locator('.fixbox:has(.tzsliders)').first().evaluate(e => window.scrollTo(0, e.getBoundingClientRect().top + window.scrollY - 260))
  await p.screenshot({ path: shots + '/polzunki-kurator.png' })
  await ctx.close()
  await b.close()
  console.log('tabel ok')
})().catch(e => { console.error(e); process.exit(1) })
