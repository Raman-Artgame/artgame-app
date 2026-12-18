// HEAD 07.12: «в продакшн загружать сразу много видео» — в карточке проекта (бригада) и в галерее объекта видео выбираются пачкой,
// идут очередью с полосками; один сбойный файл не останавливает остальные, «Повторить» докачивает.
// API — e2e/fake_api.py (Диск подменён), см. app/README.md.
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
const psql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qc "${q}"`)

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
// id файла в Google — по номеру сессии загрузки: «Продакшн» грузит по два файла сразу (HEAD 18.12)
const gid = r => 'drvBIGS' + r.request().url().split('/').pop().padStart(6, '0')
const vids = (pre, n) => Array.from({ length: n }, (_, i) => ({ name: `${pre} ${i + 1}.mp4`, mimeType: 'video/mp4', buffer: Buffer.from('MP4-' + 'x'.repeat(i + 1)) }))

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const ids = {}
  for (const [tg, name, role] of [[2100, 'Саппорт Нурлан', 'support'], [3100, 'Главный Ержан', 'lead_artist']]) {
    ids[tg] = (await call(tg, '/register', { full_name: name })).id
    await call(1000, `/people/${ids[tg]}`, { role_code: role, zones: ['mural'] })
  }
  psql("INSERT INTO objects (id, title, city, bitrix_stage) VALUES (1700, 'Школа', 'Шымкент', 'UC_AV00QK') ON CONFLICT (id) DO NOTHING")
  psql(`INSERT INTO object_crew (object_id, person_id) VALUES (1700, ${ids[2100]}) ON CONFLICT DO NOTHING`)
  await call(1000, '/objects/1700/gip', { person_id: ids[3100] })

  // 1. Саппорт из бригады: карточка проекта → «Продакшн» → «Видео» — сразу 4; второй файл Google обрывает навсегда — остальные идут дальше
  const s = await open(b, 2100)
  let big = 300, fail = true
  await s.route('https://upload.example/**', r => {
    if (fail && big === 301) { fail = false; return r.fulfill({ status: 403, body: 'no' }) }
    return r.fulfill({ contentType: 'application/json', body: JSON.stringify({ id: gid(r, big++) }) })
  })
  await tab(s, 'Проекты')
  await s.locator('.pcard', { hasText: '1700' }).first().click()
  const box = s.locator('.prodbox'); await box.waitFor()
  const inp = box.locator('label', { hasText: 'Видео' }).locator('input[type=file]')
  assert.strictEqual(await inp.getAttribute('multiple'), '')
  await inp.setInputFiles(vids('Проход', 4))
  await box.getByText('Загружено 3 из 4').waitFor()
  await box.locator('.upi.err').getByText(/Google 403/).waitFor()
  await box.scrollIntoViewIfNeeded(); await s.screenshot({ path: `${shots}/prod-mnogo-sboy.png` })
  await box.locator('.upi.err').getByRole('button', { name: 'Повторить' }).click()
  await box.getByText('✓ Загружено: 4').waitFor()
  await box.getByText('Ждут куратора ГИП: 4').waitFor()
  await s.screenshot({ path: `${shots}/prod-mnogo-kartochka.png` })
  const wait = await call(3100, '/objects/1700/prod-wait')
  assert.strictEqual(wait.files.length, 4)
  assert.ok(wait.files.every(f => f.media_type === 'video'))

  // 2. Главный: галерея объекта → «Видео» — пачкой
  const l = await open(b, 3100)
  await l.route('https://upload.example/**', r => r.fulfill({ contentType: 'application/json', body: JSON.stringify({ id: gid(r, big++) }) }))
  await tab(l, 'Проекты')
  await l.locator('.pcard', { hasText: '1700' }).first().click()
  await l.locator('.segf button', { hasText: /^Видео$/ }).first().click()
  const vin = l.locator('label.photo', { hasText: 'Загрузить видео' }).locator('input[type=file]')
  assert.strictEqual(await vin.getAttribute('multiple'), '')
  await vin.setInputFiles(vids('Таймлапс', 3))
  await l.getByText('✓ Загружено: 3').waitFor()
  await l.screenshot({ path: `${shots}/prod-mnogo-galereya.png` })
  const mine = (await call(3100, '/media?scope=mine')).items.filter(x => x.name.startsWith('Таймлапс'))
  assert.strictEqual(mine.length, 3)
  // 3. HEAD 07.12: «почему в Продакшн я не могу загрузить через проект?» — кнопка во вкладке «Продакшн», у HEAD сразу утверждено
  const h = await open(b, 1000)
  await h.route('https://upload.example/**', r => r.fulfill({ contentType: 'application/json', body: JSON.stringify({ id: gid(r, big++) }) }))
  await tab(h, 'Проекты')
  await h.locator('.pcard', { hasText: '1700' }).first().click()
  await h.locator('.segf button', { hasText: /^Продакшн$/ }).first().click()
  const pin = h.locator('label.photo', { hasText: 'Загрузить фото и видео в Продакшн' }).locator('input[type=file]')
  await pin.setInputFiles([{ name: 'Фасад.jpg', mimeType: 'image/jpeg', buffer: Buffer.from('JPG-1') }, ...vids('Проход HEAD', 2)])
  await h.getByText('✓ Загружено: 3').waitFor()
  await h.locator('.promo').getByText(/фото 1 · видео 2/).waitFor()   // счётчики обновились
  await h.locator('.promo').scrollIntoViewIfNeeded(); await h.screenshot({ path: `${shots}/prod-mnogo-head.png` })
  const appr = (await call(1000, '/media?scope=object&object_id=1700')).items.filter(x => /Фасад|Проход HEAD/.test(x.name))
  assert.strictEqual(appr.length, 3, JSON.stringify(appr.map(x => [x.name, x.review])))
  assert.ok(appr.every(x => x.review === 'approved'))
  // 4. HEAD 07.12 «что-то из отчётов в продакшн — где утверждать?»: Главный ★ на кадре отчёта → HEAD «Проверка» → «В Продакшн»
  await l.locator('.segf button', { hasText: /^Фото$/ }).first().click()
  await l.locator('label', { hasText: 'Из галереи' }).locator('input[type=file]').setInputFiles(__dirname + '/chek.png')
  await l.locator('.gpic').first().waitFor()
  await l.locator('.gpic').first().click()
  await l.getByRole('button', { name: '★ Предложить в Продакшн' }).click()
  await l.getByText('★ В Продакшне — выбрал куратор ГИП, HEAD может вернуть').waitFor()
  await l.screenshot({ path: `${shots}/prod-zvezda-glavnyj.png` })
  await h.reload()
  await tab(h, 'Проверка')
  await h.getByRole('button', { name: /В Продакшн/ }).first().click()
  await h.locator('.rvobjrow', { hasText: '№1700' }).click()   // HEAD 14.12: сначала проект, внутри файлы
  const tile = h.locator('.rvtile', { hasText: '📋 из отчёта' }); await tile.waitFor()
  await tile.getByText(/★ куратор Ержан/).waitFor()
  await h.screenshot({ path: `${shots}/prod-proverka-lenta.png`, fullPage: true })
  await tile.getByRole('button', { name: '✓ В Продакшн' }).click()
  await tile.waitFor({ state: 'detached' })
  const prodNow = (await call(1000, '/media?scope=review')).items
  assert.ok(!prodNow.some(x => x.from_shift))
  // 5. HEAD 09.12: норма по стенам — 2 фото + 1 видео на стену; стен приложение считает само, HEAD/куратор поправляют
  const J = '{\\"value\\":\\"V\\",\\"status\\":\\"Утверждено\\"}'
  psql(`INSERT INTO constants_versions (checksum, values) SELECT 'w', coalesce((SELECT values FROM constants_versions ORDER BY id DESC LIMIT 1), '{}'::jsonb)
        || '{\\"prod.wall.photos\\":${J.replace('V', '2')},\\"prod.wall.videos\\":${J.replace('V', '1')}}'::jsonb`)
  psql(`WITH s AS (INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, status) VALUES (gen_random_uuid(), ${ids[2100]}, 1700, 'mural', now(), 'submitted') RETURNING id)
        INSERT INTO shift_videos (shift_id, wall, tag, reason) SELECT id, 3, 'after', 'e2e' FROM s`)
  await h.reload()
  await tab(h, 'Проекты')
  await h.locator('.pcard', { hasText: '1700' }).first().click()
  const pr = h.locator('.promo'); await pr.waitFor()
  await pr.getByText('фото 2 из 6 · видео 5 из 3 — ещё 4 фото').waitFor()
  await pr.getByText('по отчётам смен').waitFor()
  await pr.scrollIntoViewIfNeeded(); await h.screenshot({ path: `${shots}/prod-steny-norma.png` })
  await pr.getByRole('button', { name: 'поправить' }).click()
  await pr.locator('input[type=number]').fill('1')
  await h.screenshot({ path: `${shots}/prod-steny-popravit.png` })
  await pr.getByRole('button', { name: 'Сохранить' }).click()
  await pr.getByText('фото 2 из 2 · видео 5 из 1 ✓').waitFor()
  await pr.getByText(/поправил HEAD \(само: 3\)/).waitFor()
  await h.screenshot({ path: `${shots}/prod-steny-gotovo.png` })
  // 6. HEAD 10.12: куратор ГИП (Ержан) сам выбирает кадры из отчётов — ★ сразу в норму
  await l.keyboard.press('Escape')
  await l.locator('label', { hasText: 'Из галереи' }).locator('input[type=file]').setInputFiles(__dirname + '/chek.png')
  await l.waitForTimeout(1500)
  const pb = l.locator('.prodbox'); await pb.waitFor()
  await pb.getByRole('button', { name: '★ Выбрать из отчётов смен' }).click()
  const tiles = pb.locator('.rtile'); await tiles.first().waitFor()
  const free = pb.locator('.rtile:not(.on)').first()
  await free.click()
  await pb.locator('.rtile.on').nth(1).waitFor()
  await pb.scrollIntoViewIfNeeded(); await l.screenshot({ path: `${shots}/prod-kurator-vybor.png` })
  const feed6 = (await call(1000, '/media?scope=review')).items
  assert.ok(feed6.some(x => (x.review_note || '').startsWith('Выбрал(а) куратор')), JSON.stringify(feed6.map(x => x.review_note)))
  console.log('prod_mnogo: ok')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })
