const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const shots = '/mnt/project-files/hr/screens/lyudi'
require('fs').mkdirSync(shots, { recursive: true })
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

// «Нужны люди» (HEAD 28.11): куратор ГИП в проекте → сколько, кто, дни → бот спрашивает свободных своих; HEAD видит людей из базы.
;(async () => {
  await call(1000, '/register', { full_name: 'Раман Холопов' })
  const ids = {}
  for (const [tg, name, role] of [[7901, 'Ангелина Ким', 'lead_artist'], [7911, 'Али Сейтов', 'support'], [7912, 'Анель Ахметова', 'support'],
    [7913, 'Степан Витвицкий', 'support']]) {
    const p = await call(tg, '/register', { full_name: name })
    await call(1000, `/people/${p.id}`, { role_code: role, zones: ['mural'] })
    ids[tg] = p.id
  }
  sql(`UPDATE people SET city='Шымкент', phone='8770111220' || (tg_id - 7900) WHERE tg_id BETWEEN 7900 AND 7920`)
  sql(`UPDATE people SET tg_id=-7913 WHERE tg_id=7913`)   // без бота — позвонить
  sql(`INSERT INTO objects (id, title, city, bitrix_stage) VALUES (1700, '1700 · ШКОЛА — ШЫМКЕНТ', 'Шымкент', 'UC_AV00QK') ON CONFLICT (id) DO UPDATE SET city='Шымкент'`)
  await call(1000, '/objects/1700/gip', { person_id: ids[7901] })
  for (const [n, ph, st, r, qt] of [['Ерасыл Нурланов', '87010000956', 'Резерв', 5, 'Выходит стабильно, покрас норм'], ['Перизат Асылова', '87010000334', 'Пригласить', 4, 'хорошо на стенах'],
    ['Аида Омар', '87010000712', 'Не приглашать', 5, 'много раз звали — не приходила']])
    sql(`INSERT INTO talent (sheet, name, phone, city, status, rating, rating_src, rating_quote, key) VALUES ('Художники', '${n}', '${ph}', 'Шымкент', '${st}', ${r}, 'comment', '${qt}', '${ph}')`)
  const b = await chromium.launch()

  // куратор ГИП: «Проекты» → карточка → «+ Позвать людей»
  const gip = await open(b, 7901)
  await gip.locator('nav button', { hasText: 'Проекты' }).click()
  await gip.locator('.pcard', { hasText: '1700' }).first().click()

  await gip.getByRole('button', { name: '+ Позвать людей' }).click()
  await gip.locator('.stfform').waitFor()
  await gip.locator('.stfform input').nth(3).fill('Грунт и выкрас фона, с 10:00')
  await gip.locator('.stfform').scrollIntoViewIfNeeded()
  await noScroll(gip)
  await gip.locator('.stf').screenshot({ path: `${shots}/1-forma-kurator.png` })
  await gip.getByRole('button', { name: 'Позвать через бот' }).click()
  await gip.locator('.stfreq.open').waitFor()
  const txt = await gip.locator('.stfreq.open').innerText()
  assert.ok(txt.includes('Али Сейтов') && txt.includes('Анель Ахметова') && txt.includes('нет бота — позвони'), txt)
  assert.ok(!txt.includes('Из базы') && !txt.includes('Ерасыл'), 'куратору база не видна')
  await noScroll(gip)
  await gip.locator('.stf').screenshot({ path: `${shots}/2-zayavka-kurator.png` })

  // Али ответил «Да» в боте — тут отметка вручную за него; встал в команду
  const r = (await call(7901, '/staff/objects/1700')).items[0]
  await post(7901, `/staff/offers/${r.offers.find(f => f.name === 'Али Сейтов').id}/yes`)

  // HEAD: та же заявка + люди из базы с контактами и «Пригласить сразу»
  const head = await open(b, 1000)
  await head.locator('nav button', { hasText: 'Проекты' }).click()
  await head.locator('.pcard', { hasText: '1700' }).first().click()
  await head.locator('.stfbase').waitFor()
  const h = await head.locator('.stfreq.open').innerText()
  assert.ok(h.includes('1 из 2') && h.includes('Ерасыл Нурланов') && h.includes('Перизат Асылова') && !h.includes('Аида Омар'), h)
  assert.ok((await head.locator('.crew .who').innerText()).includes('Али Сейтов'), 'Али в команде объекта')
  await noScroll(head)
  await head.locator('.crew').screenshot({ path: `${shots}/3-head-baza.png` })
  await head.locator('.stfbase .stfp', { hasText: 'Ерасыл' }).getByRole('button', { name: 'Пригласить сразу' }).click()
  await head.locator('.stfbase .hrinv').waitFor()
  assert.strictEqual(await head.locator('.stfbase .hrinv input').nth(1).inputValue(), '87010000956')
  await noScroll(head)
  await head.locator('.stfbase .stfp', { hasText: 'Ерасыл' }).screenshot({ path: `${shots}/4-head-priglasit.png` })
  await b.close()
  console.log('lyudi ok')
})().catch(e => { console.error(e); process.exit(1) })
