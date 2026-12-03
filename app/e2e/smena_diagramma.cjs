// Сквозной тест «Смена диаграммой» (HEAD 03.12: «чтобы красиво отображалось в виде диаграммы, чтобы понятно было»).
// Запуск после smeny.cjs на той же базе. В «Проверке» HEAD вместо строки «Смена: заливка 30% …» — полоса по этапам, легенда с м², готовность.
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
const JPG = 'data:image/jpeg;base64,' + require('fs').readFileSync(__dirname + '/chek.png').toString('base64')

;(async () => {
  const uid = require('crypto').randomUUID()
  await call(2000, '/shifts/start', { client_uid: uid, object_id: 731, zone_code: 'mural', started_at: '2026-11-25T10:00:00+05:00', photo_before: JPG })
  const s = await call(2000, '/shifts/finish', { client_uid: uid, ended_at: '2026-11-25T20:30:00+05:00', work_done: 'Перенос 3 рисунков, зебра', photo_after: JPG,
    parts: { transfer: { pct: 50, m2: 12 }, fill: { pct: 30, m2: 4 }, outline: { pct: 15 }, detail: { pct: 5 } }, works: ['clean', 'tape'], ready_pct: 100 })
  assert.ok(s.id, JSON.stringify(s))
  execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qc "UPDATE shifts SET cur_stars=4, cur_at=now() WHERE id=${s.id}"`)   // оценил куратор — карточка раскрыта

  const b = await chromium.launch()
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(1000)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'HEAD' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.goto('http://127.0.0.1:4173/')
  const nav = p.locator('nav')
  const btn = nav.getByRole('button', { name: 'Проверка', exact: true })
  if (await btn.waitFor({ timeout: 3000 }).then(() => true, () => false)) await btn.click()
  else { await nav.locator('button').last().click(); await p.locator('.sheetbox').getByRole('button', { name: 'Проверка', exact: true }).click() }
  const ch = p.locator('.shchart').filter({ hasText: 'Перенос эскиза' }).first()
  await ch.waitFor()
  // кольцо (по умолчанию): 4 этапа, в центре ≈ м² за смену, доп. работы строкой, готовность
  assert.equal(await ch.locator('.shring circle').count(), 4)
  assert.equal(await ch.locator('.shring-n').textContent(), '16')
  const txt = await ch.innerText()
  assert.ok(txt.includes('≈ 12 м²') && txt.includes('подготовка и уборка, проклейка'), txt)
  assert.ok((await ch.locator('.shready').innerText()).includes('100%'))
  await ch.scrollIntoViewIfNeeded()
  await p.evaluate(() => window.scrollBy(0, 200))
  await p.screenshot({ path: `${shots}/smena-diagramma-kolco.png` })
  // плитки (второй вариант для HEAD)
  await p.evaluate(() => localStorage.setItem('ag.shchart', 'tiles'))
  await p.reload(); await btn.click().catch(() => {})
  const ct = p.locator('.shchart.shv-tiles').filter({ hasText: 'Перенос эскиза' }).first()
  await ct.waitFor()
  assert.equal(await ct.locator('.shtiles > div').count(), 4)
  await ct.scrollIntoViewIfNeeded()
  await p.evaluate(() => window.scrollBy(0, 200))
  await p.screenshot({ path: `${shots}/smena-diagramma-plitki.png` })
  await p.evaluate(() => localStorage.removeItem('ag.shchart'))
  await p.reload(); await btn.click().catch(() => {})
  await ch.waitFor()
  await ch.getByText('✎ Поправить').click()
  await p.locator('.tzsliders').first().waitFor()
  await b.close()
  console.log('E2E OK')
})().catch(e => { console.error(e); process.exit(1) })
