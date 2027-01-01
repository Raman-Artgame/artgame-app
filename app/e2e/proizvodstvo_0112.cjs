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
const sql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qc "${q}"`)

async function open(b, id) {
  const ctx = await b.newContext({ viewport: { width: 375, height: 740 }, deviceScaleFactor: 2 })
  const pg = await ctx.newPage()
  const d = sign(id)
  await pg.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await pg.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await pg.goto('http://127.0.0.1:4173/')
  await pg.locator('nav').waitFor()
  return pg
}
const noScroll = async pg => assert.ok(await pg.evaluate(() => document.documentElement.scrollWidth <= 376), 'горизонтальная прокрутка')
const post = async (id, path) => (await fetch(API + path, { method: 'POST', headers: { 'X-Telegram-Init-Data': sign(id) } })).json()

// Лимит людей на объекте (HEAD 30.11): лимит из согласованного КП, сверх — «Нужно больше», решает HEAD на Пульте.
// HEAD 01.12 «Да все добавляем»: производство не молчит — сумма под принятой сменой, «Сдача объекта» и «Продакшн» рядом,
// кнопка бота «Открыть проект» (?go=project:N).
;(async () => {
  await call(1000, '/register', { full_name: 'Раман Холопов' })
  await call(1000, '/_e2e/consts', { 'pay.support.shift': '10000', 'pay.chief.shift': '20000', 'shift.hours': '10' })
  const ids = {}
  for (const [tg, name, role] of [[7901, 'Ангелина Ким', 'lead_artist'], [7911, 'Али Сейтов', 'support']]) {
    const p = await call(tg, '/register', { full_name: name })
    await call(1000, `/people/${p.id}`, { role_code: role, zones: ['mural'] })
    ids[tg] = p.id
  }
  sql(`INSERT INTO objects (id, title, city, bitrix_stage) VALUES (1700, '1700 · ШКОЛА — ШЫМКЕНТ', 'Шымкент', 'UC_AV00QK') ON CONFLICT (id) DO UPDATE SET city='Шымкент'`)
  await call(1000, '/objects/1700/gip', { person_id: ids[7901] })
  await call(7901, '/objects/1700/crew', { person_id: ids[7911] })
  sql(`INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at, status, work_done, role_code) VALUES (gen_random_uuid(), ${ids[7911]}, 1700, 'mural', now() - interval '1 day 10 hours', now() - interval '1 day', 'approved', 'Грунт и перенос эскиза', 'support')`)
  const b = await chromium.launch()

  // саппорт: под принятой сменой — сколько начислено и когда выплата
  const sup = await open(b, 7911)
  await sup.locator('nav button', { hasText: 'Кабинет' }).click()
  const row = sup.locator('.card', { has: sup.locator('h2', { hasText: 'Мои смены' }) })
  await row.getByText(/Начислено 10\s000\s₸ · к выплате в понедельник/).waitFor()
  await row.scrollIntoViewIfNeeded(); await noScroll(sup)
  await row.screenshot({ path: `${shots}/proizv-1-nachisleno.png` })

  // куратор ГИП по кнопке бота «Открыть проект»: «Сдача объекта» и сразу под ней «Продакшн» с кнопками
  const ctx = await b.newContext({ viewport: { width: 375, height: 740 }, deviceScaleFactor: 2 })
  const gip = await ctx.newPage()
  const d = sign(7901)
  await gip.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await gip.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await gip.goto('http://127.0.0.1:4173/?go=project:1700')
  const done = gip.locator('.card', { has: gip.locator('h3', { hasText: 'Сдача объекта' }) })
  await done.waitFor()
  await done.getByRole('button', { name: 'Работы сданы' }).click()
  await done.getByText('кнопки «Фото» и «Видео» сразу под этим блоком', { exact: false }).waitFor()
  const prod = gip.locator('.prodbox')
  await prod.getByText('Ждём продакшн', { exact: false }).waitFor()
  await prod.locator('label.btnlike', { hasText: 'Фото в Продакшн' }).waitFor()
  assert.ok((await done.boundingBox()).y < (await prod.boundingBox()).y, '«Продакшн» — сразу под «Сдачей объекта»')
  await done.evaluate(e => e.scrollIntoView({ block: 'start' })); await gip.waitForTimeout(300); await noScroll(gip)
  await gip.screenshot({ path: `${shots}/proizv-2-sdacha-prodakshn.png` })
  await b.close()
  console.log('OK: производство — сумма под сменой, сдача и продакшн рядом, кнопка бота открывает проект')
})().catch(e => { console.error('FAIL', e.message); process.exit(1) })
