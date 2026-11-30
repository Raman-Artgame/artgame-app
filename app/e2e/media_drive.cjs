// «Медиа» видит рубрики «02 КОНТЕНТ» и готовое «03 ВЫШЛО» (HEAD 30.11: «чтобы они работали только с приложения»).
// HEAD жмёт «⟳ Подтянуть с Диска» — карточки появляются с меткой рубрики; маркетолог находит их фильтром «Рубрика».
// Диск в fake_api.py (_mkt_ls). Скриншоты — ширина iPhone (390).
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
const shot = async (p, n) => { await p.waitForTimeout(600); return p.screenshot({ path: `${shots}/${n}.png`, fullPage: true }) }
async function open(b, id) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.goto('http://127.0.0.1:4173/')
  await p.locator('nav').waitFor()
  return p
}
async function tab(p, name) {
  const nav = p.locator('nav')
  const btn = nav.getByRole('button', { name, exact: true })
  if (await btn.waitFor({ timeout: 2000 }).then(() => true, () => false)) return btn.click()
  await nav.locator('button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}
const noScroll = async p => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'горизонтальная прокрутка')

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'Раман Холопов' })
  const mk = (await call(2700, '/register', { full_name: 'Айгерим SMM' })).id
  await call(1000, `/people/${mk}`, { role_code: 'marketer', zones: ['marketing'] })
  // HEAD: «Маркетинг → Медиа» → «Подтянуть с Диска»
  const h = await open(b, 1000)
  await tab(h, 'Маркетинг')
  await h.locator('.segf').getByRole('button', { name: 'Медиа' }).click()
  await h.getByRole('button', { name: '⟳ Подтянуть с Диска' }).click()
  await h.getByText('Добавлено файлов: 6').waitFor({ timeout: 20000 })
  await h.locator('.seg').getByRole('button', { name: 'Фото' }).click()
  await h.getByText('391_IMG_0574.jpg').waitFor()
  await noScroll(h); await shot(h, 'mdr-1-head-podtyanul')
  // маркетолог: фильтр «Рубрика» — только своя рубрика
  const m = await open(b, 2700)
  await m.locator('.segf').getByRole('button', { name: 'Медиа' }).click()
  await m.locator('.seg').getByRole('button', { name: 'Фото' }).click()
  await m.getByText('19_57EAD89A.jpg').waitFor()
  await m.getByLabel('Рубрика').selectOption({ label: 'Печать на стене' })
  await m.getByText('391_IMG_0574.jpg').waitFor({ state: 'detached' })
  assert.ok(await m.getByText('IMG_0546.jpg').isVisible())
  await noScroll(m); await shot(m, 'mdr-2-smm-pechat')
  await m.getByLabel('Рубрика').selectOption({ label: 'Отсъемы в процессе' })
  await m.getByText('943_IMG_4160.jpg').waitFor()
  await m.getByLabel('Рубрика').selectOption({ label: 'Эксперт' })
  await m.getByText('Захар мы продаем эмоции.jpg').waitFor()
  await noScroll(m); await shot(m, 'mdr-3-smm-ekspert-gotovoe')
  // повтор — ничего не задваивает
  const r = await call(1000, '/mkt/library/sync_drive?cursor=0', {})
  assert.strictEqual(r.added, 0)
  console.log('media_drive: ok')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })
