// Сквозной тест «Проверка фото-отчётов» (HEAD 03.12): ⚠ у смены в «Проверке» HEAD, «Утвердить все 4–5★» без ⚠.
// Запуск после smeny.cjs на той же базе (Дана, объект 731 уже есть). Сама проверка (повторы + Claude) — в tests/test_photocheck.py,
// здесь её итог кладём в базу напрямую.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const psql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -tAqc "${q}"`).toString().trim()
const shots = process.env.SHOTS || '/var/tmp'
const JPG = 'data:image/jpeg;base64,' + require('fs').readFileSync(__dirname + '/chek.png').toString('base64')   // любой файл: проверка ниже — подставная

;(async () => {
  const ids = []
  for (const [day, area] of [[20, 6], [21, 20]]) {
    const uid = require('crypto').randomUUID()
    await call(2000, '/shifts/start', { client_uid: uid, object_id: 731, zone_code: 'mural', started_at: `2026-11-${day}T09:00:00+05:00`, photo_before: JPG })
    const s = await call(2000, '/shifts/finish', { client_uid: uid, ended_at: `2026-11-${day}T19:00:00+05:00`, area_m2: area, work_done: 'Фон левой стены', photo_after: JPG })
    assert.ok(s.id, JSON.stringify(s))
    ids.push(s.id)
  }
  psql(`UPDATE shifts SET cur_stars=5, cur_at=now() WHERE id IN (${ids})`)
  psql(`INSERT INTO shift_photo_checks (shift_id, status, flags, model, checked_at) VALUES (${ids[0]}, 'ok', '[]', 'claude-haiku-5-5', now()),
        (${ids[1]}, 'warn', '[{\\"code\\":\\"area\\",\\"text\\":\\"Указано 20 м², на фото видно около 4 м²\\"},{\\"code\\":\\"dup\\",\\"text\\":\\"Фото «после» совпадает с фото своей смены 20.11\\"}]', 'claude-haiku-5-5', now())`)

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
  await p.getByText('⚠ Фото: Указано 20 м²').waitFor()
  assert.ok(await p.getByText('✓ Фото проверены').count() >= 1)
  const bulk = p.getByRole('button', { name: /Утвердить все с оценкой 4–5★ · 1$/ })
  await bulk.waitFor()
  await p.locator('.photowarn').scrollIntoViewIfNeeded()
  await p.screenshot({ path: `${shots}/foto-proverka-head.png` })
  p.on('dialog', dl => dl.accept())
  await bulk.click()
  await p.waitForTimeout(800)
  assert.equal(psql(`SELECT string_agg(status, ',' ORDER BY id) FROM shifts WHERE id IN (${ids})`), 'approved,submitted')
  await p.getByText('⚠ Фото: Указано 20 м²').waitFor()
  await p.screenshot({ path: `${shots}/foto-proverka-posle.png` })
  await b.close()
  console.log('E2E OK')
})().catch(e => { console.error(e); process.exit(1) })
