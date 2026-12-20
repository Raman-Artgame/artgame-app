// Обращения → HEAD сразу + «Передать Claude» (HEAD 20.12, «Да, все 3 шага»): сотрудник пишет обращение со скриншотом,
// HEAD открывает его по кнопке бота «Открыть» (/?go=fb:N), жмёт «Беру», «Передать Claude» — пакет с текстом, файлом,
// устройством; «Скопировать текст» кладёт пакет в буфер; статус «у Claude»; «Готово» закрывает. API — e2e/fake_api.py.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const shots = process.env.SHOTS || '/var/tmp'
const PNG = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='

async function page(b, id, url, extra = {}) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, ...extra })
  const d = sign(id)
  await ctx.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await ctx.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await ctx.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  const p = await ctx.newPage()
  await p.goto(url)
  return p
}

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'Раман Холопов' })
  const a = await call(2101, '/register', { full_name: 'Арслан Бектемир' })
  await call(1000, `/people/${a.id}`, { role_code: 'support', zones: ['mural'] })

  // 1) сотрудник: «Написать обращение» со скриншотом → «Обращение №N отправлено»
  let s = await page(b, 2101, 'http://127.0.0.1:4173/')
  await s.evaluate(() => localStorage.setItem('artgame.queue.failed', JSON.stringify([{ path: '/api/shifts/9/video', error: 'Видео больше 20 МБ', at: Date.now() }])))
  await s.reload()
  const fbCard = s.locator('.card.fb').filter({ hasText: 'Написать обращение' })
  await fbCard.waitFor({ timeout: 15000 }).catch(async () => { await s.getByText('Кабинет', { exact: true }).first().click(); await fbCard.waitFor() })
  await fbCard.scrollIntoViewIfNeeded()
  await fbCard.getByRole('button', { name: 'Написать' }).click()
  await fbCard.getByPlaceholder(/Где:/).fill('Смена')
  await fbCard.locator('textarea').fill('Видео после не загружается, крутится и пропадает')
  await fbCard.locator('input[type=file]').setInputFiles({ name: 'ekran.png', mimeType: 'image/png', buffer: Buffer.from(PNG.split(',')[1], 'base64') })
  await fbCard.locator('.fbatt').waitFor()
  await fbCard.getByRole('button', { name: 'Отправить' }).click()
  const ok = fbCard.locator('.ok', { hasText: /Обращение №\d+ отправлено/ })
  await ok.waitFor()
  const fid = +(/№(\d+)/.exec(await ok.textContent())[1])
  await s.screenshot({ path: `${shots}/fb-1-sotrudnik.png` })

  // 2) HEAD: кнопка бота «Открыть» → Пульт, «Обращения» раскрыты, нужное подсвечено
  const h = await page(b, 1000, `http://127.0.0.1:4173/?go=fb:${fid}`, { permissions: ['clipboard-read', 'clipboard-write'] })
  const row = h.locator(`#fb${fid}`)
  await row.waitFor({ timeout: 15000 })
  assert.ok(await row.evaluate(e => e.classList.contains('fbfocus')), 'обращение из бота подсвечено')
  assert.match(await row.textContent(), new RegExp(`№${fid}.*Арслан Бектемир`))
  await h.waitForTimeout(500)
  await h.screenshot({ path: `${shots}/fb-2-head-otkryt.png` })

  // 3) «Беру» → «в работе»; «Передать Claude» → пакет; «Скопировать текст» → буфер
  await row.getByRole('button', { name: '✋ Беру' }).click()
  await row.locator('.tag', { hasText: 'в работе' }).waitFor()
  await row.getByRole('button', { name: '🤖 Передать Claude' }).click()
  const pk = row.locator('.fbclaude')
  await pk.waitFor()
  const text = await pk.locator('textarea').inputValue()
  for (const part of [`Обращение №${fid}`, 'Арслан Бектемир', 'Где: Смена', 'Видео после не загружается', 'ekran.jpg', 'Видео больше 20 МБ', 'Устройство:', '390×844'])
    assert.ok(text.includes(part), `в пакете есть «${part}»`)
  await row.locator('.tag', { hasText: 'у Claude' }).waitFor()
  await pk.getByRole('button', { name: '📋 Скопировать текст' }).click()
  await pk.locator('.ok', { hasText: 'Скопировано' }).waitFor()
  assert.strictEqual(await h.evaluate(() => navigator.clipboard.readText()), text, 'в буфере — весь пакет')
  await h.screenshot({ path: `${shots}/fb-3-head-claude.png` })
  assert.ok(await h.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), 'ничего не уезжает вбок')

  // 4) сотрудник видит «чиним»; HEAD «Готово» с ответом → у сотрудника ответ и «готово»
  await s.reload()
  await s.locator('.fbrow', { hasText: 'Видео после' }).locator('.tag', { hasText: 'чиним' }).waitFor({ timeout: 15000 }).catch(async () => {
    await s.getByText('Кабинет', { exact: true }).first().click(); await s.locator('.fbrow .tag', { hasText: 'чиним' }).waitFor() })
  await row.locator('textarea').last().fill('Починили, обнови приложение')
  await row.getByRole('button', { name: 'Готово' }).click()
  await row.waitFor({ state: 'detached' })
  const my = await call(2101, '/feedback/my')
  assert.strictEqual(my.items[0].status, 'done'); assert.strictEqual(my.items[0].answer, 'Починили, обнови приложение')
  console.log('обращения → HEAD → Claude: ok', fid)
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })
