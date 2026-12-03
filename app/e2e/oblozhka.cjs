// Обложки проектов (HEAD 03.12): только фото самого объекта, лучшее по красоте; скриншоты, такси, чеки — никогда.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const fs = require('fs')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const IMG = process.env.IMG || '/mnt/project-files/design-kit/client-docs/assets'
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const sql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -Atc "${q}"`).toString().trim()
const shots = process.env.SHOTS || '/var/tmp'

;(async () => {
  const head = (await call(1000, '/register', { full_name: 'Раман Холопов' })).id
  sql("INSERT INTO objects (id, title, city, status, bitrix_stage) VALUES (525, 'Лофт на Абая', 'Алматы', 'active', 'UC_AV00QK'), (526, 'Кофейня у парка', 'Алматы', 'active', 'UC_AV00QK') ON CONFLICT (id) DO NOTHING")
  const put = async (obj, fid, fn, mime, kind, tags, ago) => {
    await fetch(`${API}/_e2e/store/${fid}`, { method: 'POST', headers: { 'Content-Type': mime }, body: fs.readFileSync(`${IMG}/${fn}`) })
    sql(`INSERT INTO files (client_uid, object_id, kind, name, mime, size, drive_id, uploaded_by, status, ai_tags, created_at) VALUES (gen_random_uuid(), ${obj}, '${kind}', '${fn}', '${mime}', 1, '${fid}', ${head}, 'ready', ${tags ? `'${JSON.stringify(tags).replace(/"/g, '\\"')}'` : 'NULL'}, now() - interval '${ago} minutes')`)
  }
  // №525: свежий скрин такси + фото процесса + красивое «после» (самое старое) → обложка — «после»
  await put(525, 'drvCOVR000000001', 'taxi.png', 'image/png', 'media', null, 1)
  await put(525, 'drvCOVR000000002', 'wall_proc.jpg', 'image/jpeg', 'photo', { project: true, nice: 2, stage: 'процесс', ok: true }, 30)
  await put(525, 'drvCOVR000000003', 'wall_after.jpg', 'image/jpeg', 'media', { project: true, nice: 5, stage: 'после', ok: true }, 300)
  // №526: только скрин такси (метка «не объект») → без обложки
  await put(526, 'drvCOVR000000004', 'taxi.png', 'image/png', 'media', { project: false, nice: 1, shot: 'экран или документ' }, 1)
  const b = await chromium.launch()
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(1000)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.goto('http://127.0.0.1:4173/#marketing')
  await p.locator('nav, aside').first().waitFor()
  const hints = await call(1000, '/mkt/hints')
  const c525 = hints.items.find(x => x.object_id === 525), c526 = hints.items.find(x => x.object_id === 526)
  assert.ok(c525.cover && c525.cover.includes(sql("SELECT id FROM files WHERE drive_id='drvCOVR000000003'")), 'обложка №525 не «после»: ' + c525.cover)
  assert.strictEqual(c526.cover, null)
  await p.locator('nav, aside').getByRole('button', { name: 'Маркетинг' }).first().click({ timeout: 3000 }).catch(async () => {
    await p.getByRole('button', { name: 'Ещё' }).click(); await p.getByRole('button', { name: 'Маркетинг', exact: true }).click() })
  await p.locator('.segf').getByRole('button', { name: 'Съёмки', exact: true }).click()
  await p.locator('.objcard', { hasText: '№525' }).waitFor()
  await p.locator('.objgrid').evaluate(e => window.scrollBy(0, e.getBoundingClientRect().top - 12))
  await p.waitForTimeout(800)
  await p.screenshot({ path: `${shots}/oblozhka-525.png` })
  console.log('ok', c525.cover)
  // Галерея «С объектов: что выложить» (HEAD 03.12): крупные плитки с лучшим фото; у №1701 только видео — обложка из кадра видео
  sql("INSERT INTO objects (id, title, city, status, done_on) VALUES (1701, 'Колледж управления', 'Астана', 'active', current_date - 6), (1709, 'Белый ветер', 'Астана', 'active', current_date - 6), (1317, 'Киберклуб Cyborg', 'Шымкент', 'active', current_date - 14) ON CONFLICT (id) DO NOTHING")
  await put(1701, 'drvGAL0000000001', 't06.jpg', 'video/mp4', 'media', { project: true, nice: 4, stage: 'после' }, 5)
  await put(1709, 'drvGAL0000000002', 'taxi.png', 'image/png', 'media', null, 1)
  await put(1709, 'drvGAL0000000003', 't21.jpg', 'image/jpeg', 'media', { project: true, nice: 5, stage: 'после', ok: true }, 50)
  await put(1317, 'drvGAL0000000004', 't22.jpg', 'image/jpeg', 'photo', { project: true, nice: 4, stage: 'после', ok: true }, 50)
  await put(1317, 'drvGAL0000000005', 't02.jpg', 'image/jpeg', 'media', { project: true, nice: 3, stage: 'процесс', ok: true }, 70)
  const conv = await call(1000, '/mkt/conveyor')
  for (const id of [1701, 1709, 1317]) assert.ok(conv.items.find(x => x.id === id).cover, 'нет обложки у №' + id)
  await p.locator('.segf').getByRole('button', { name: 'Контент-план', exact: true }).click()
  await p.locator('.convtile', { hasText: 'Колледж управления' }).waitFor()
  assert.strictEqual(await p.getByText(/не разрешил|не спросили/).count(), 0)
  assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'горизонтальная прокрутка')
  await p.locator('.conv').evaluate(e => window.scrollBy(0, e.getBoundingClientRect().top - 12))
  await p.waitForTimeout(900)
  await p.screenshot({ path: `${shots}/galereya-1.png` })
  await p.locator('.convtile', { hasText: 'Колледж управления' }).click()
  await p.locator('.convpanel').waitFor()
  await p.locator('.convpanel').evaluate(e => window.scrollBy(0, e.getBoundingClientRect().top - 300))
  await p.waitForTimeout(500)
  await p.screenshot({ path: `${shots}/galereya-2.png` })
  const pc = await (await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 })).newPage()
  await pc.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await pc.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await pc.goto('http://127.0.0.1:4173/'); await pc.locator('nav, aside').first().waitFor()
  await pc.locator('nav, aside').getByRole('button', { name: 'Маркетинг' }).first().click()
  await pc.locator('.segf').getByRole('button', { name: 'Контент-план', exact: true }).click()
  await pc.locator('.convtile').first().waitFor(); await pc.waitForTimeout(900)
  await pc.locator('.conv').screenshot({ path: `${shots}/galereya-pk.png` })
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })
