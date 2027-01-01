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
const sql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -Atc "${q}"`).toString().trim()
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
  await call(1000, `/people/${mk}`, { role_code: 'marketer', zones: ['marketing'], mkt_job: 'smm' })
  // HEAD: «Маркетинг → Медиа» → «Подтянуть с Диска»
  const h = await open(b, 1000)
  await tab(h, 'Маркетинг')
  await h.locator('.segf').getByRole('button', { name: 'Медиа' }).click()
  await h.getByRole('button', { name: '⟳ Подтянуть с Диска' }).click()
  await h.getByText('Добавлено файлов: 6').waitFor({ timeout: 20000 })
  await h.locator('.seg').getByRole('button', { name: 'Фото' }).click()
  await h.locator('.mtile[title="391_IMG_0574.jpg"]').waitFor()
  await noScroll(h); await shot(h, 'mdr-1-head-podtyanul')
  // маркетолог: фильтр «Рубрика» — только своя рубрика
  const m = await open(b, 2700)
  await m.locator('.segf').getByRole('button', { name: 'Медиа' }).click()
  await m.locator('.seg').getByRole('button', { name: 'Фото' }).click()
  await m.locator('.mtile[title="19_57EAD89A.jpg"]').waitFor()
  await m.getByLabel('Рубрика').selectOption({ label: 'Печать на стене' })
  await m.locator('.mtile[title="391_IMG_0574.jpg"]').waitFor({ state: 'detached' })
  assert.ok(await m.locator('.mtile[title="IMG_0546.jpg"]').isVisible())
  await noScroll(m); await shot(m, 'mdr-2-smm-pechat')
  await m.getByLabel('Рубрика').selectOption({ label: 'Отсъемы в процессе' })
  await m.locator('.mtile[title="943_IMG_4160.jpg"]').waitFor()
  await m.getByLabel('Рубрика').selectOption({ label: 'Эксперт' })
  await m.locator('.mtile[title="Захар мы продаем эмоции.jpg"]').waitFor()
  await noScroll(m); await shot(m, 'mdr-3-smm-ekspert-gotovoe')
  // HEAD 01.12: «Уже выходило» — готовый ролик с Диска привязываем к посту Instagram, файл ложится в «03 ВЫШЛО / ГГГГ / ММ»
  sql(`INSERT INTO mkt_ig_media (id, kind, media_type, permalink, caption, posted_at, views) VALUES
       ('e2eIG1', 'REELS', 'VIDEO', 'https://www.instagram.com/reel/E2eZah1/', 'Мы продаём эмоции. Захар про роспись', now() - interval '20 days', 5400),
       ('e2eIG2', 'FEED', 'CAROUSEL_ALBUM', 'https://www.instagram.com/p/E2eCar2/', 'До и после: кафе в Астане', now() - interval '40 days', 1200)`)
  assert.strictEqual(await m.locator('.card .tag').first().textContent(), 'SMM', 'должность на метке роли')
  // HEAD 03.12: «Медиа» — сетка превью; нажал → просмотр на весь экран с кнопками, листать стрелками
  await m.locator('.mtile[title="Захар мы продаем эмоции.jpg"]').click()
  await m.locator('.viewer .mvbtns').waitFor()
  await noScroll(m); await shot(m, 'mdr-3b-smm-prosmotr')
  await m.locator('.viewer').getByRole('button', { name: '✓ Уже выходило' }).click()
  await m.locator('.igrow', { hasText: 'Мы продаём эмоции' }).click()
  await noScroll(m); await shot(m, 'mdr-4-smm-uzhe-vyhodilo')
  await m.getByRole('button', { name: 'Отметить «Вышло»' }).click()
  await m.getByText(/Готово: «Мы продаём эмоции»/).waitFor()
  await shot(m, 'mdr-5-smm-vyshlo-gotovo')
  await m.locator('.sheetbox').getByRole('button', { name: 'Закрыть', exact: true }).last().click()
  assert.strictEqual(sql("SELECT status || ' ' || review_note FROM mkt_posts WHERE url LIKE '%E2eZah1%'"), 'published вышло до приложения')
  assert.ok(sql("SELECT name FROM files WHERE drive_id='e2eM6'").includes('2026'), 'файл переименован по правилу')
  await m.waitForTimeout(800)
  await m.locator(`.mtile[title="${sql("SELECT name FROM files WHERE drive_id='e2eM6'")}"]`).first().click()
  assert.strictEqual(await m.locator('.viewer').getByRole('button', { name: '✓ Уже выходило' }).count(), 0, 'уже вышло — кнопки нет')
  await m.keyboard.press('Escape')
  // «План»: «Объём месяца» на телефоне свёрнут в одну строку
  await m.locator('.segf').getByRole('button', { name: 'Контент-план' }).click()
  const sum = m.locator('.mktnormsum')
  if (await sum.count()) {
    assert.strictEqual(await sum.getAttribute('aria-expanded'), 'false')
    await shot(m, 'mdr-6-smm-plan-normy-svernuty')
    await sum.click(); assert.strictEqual(await sum.getAttribute('aria-expanded'), 'true')
  }
  // повтор — ничего не задваивает
  const r = await call(1000, '/mkt/library/sync_drive?cursor=0', {})
  assert.strictEqual(r.added, 0)
  console.log('media_drive: ok')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })
