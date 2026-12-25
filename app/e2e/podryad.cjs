const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const shots = '/mnt/project-files/hr/screens/podryad'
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

// Подрядчики от команды (HEAD 28.11 «ребятам ставить оценки… заносить контакты, чтобы другие пользовались, удобно»)
;(async () => {
  await call(1000, '/register', { full_name: 'Раман Холопов' })
  const p = await call(7951, '/register', { full_name: 'Тимур Абенов' })
  await call(1000, `/people/${p.id}`, { role_code: 'mop', zones: [] })
  sql(`UPDATE people SET bitrix_user_id=4693 WHERE id=${p.id}`)
  sql(`INSERT INTO objects (id, title, city, bitrix_stage) VALUES (1700, '1700 · ШКОЛА — ШЫМКЕНТ', 'Шымкент', 'UC_AV00QK') ON CONFLICT (id) DO NOTHING`)
  for (const [cat, city, name, ph, svc, gis, st, cm, r] of [
    ['Маляры и штукатуры', 'Шымкент', 'Elit Dom', '87010000384', 'ремонт под ключ, отделка помещений, фасады, декоративная штукатурка любой сложности', '4.8 (13 оценок, 8 отзывов)', 'Новый', 'строительная компания, хорошие отзывы; адрес: ул. Еримбетова, 304г, офис 500', 4],
    ['Резка трафаретов (лазер, ЧПУ)', 'Астана', 'Иван (трафареты)', '87010000385', 'трафареты на ПВС', '', 'Проверен', 'всегда вовремя, стабильно', 5]])
    sql(`INSERT INTO talent (kind, sheet, category, city, name, phone, service, rating_2gis, status, comment, rating, rating_src, key) VALUES ('contractor', 'Подрядчики', '${cat}', '${city}', '${name}', '${ph}', '${svc}', '${gis}', '${st}', '${cm}', ${r}, 'comment', '${ph}')`)
  const b = await chromium.launch()

  // МОП: «Проекты» → «Подрядчики»
  const m = await open(b, 7951)
  await m.locator('nav button', { hasText: 'Проекты' }).first().click().catch(async () => { await m.locator('nav button').last().click(); await m.locator('.sheetbox button', { hasText: 'Проекты' }).click() })
  await m.locator('.pcobtn').click()
  await m.locator('.tbrow').first().waitFor()
  await noScroll(m)
  await m.locator('.tbrow', { hasText: 'Elit Dom' }).locator('.tbmain').click()
  await m.locator('.tbco').waitFor()
  await noScroll(m)
  // оценка по проекту
  await m.locator('.tbco .tbpick button').nth(4).click()
  await m.locator('.tbco select').selectOption('1700')
  await m.locator('.tbco textarea').fill('Штукатурили стену под роспись — ровно, за 2 дня')
  await m.locator('.tbco').screenshot({ path: `${shots}/2-ocenka.png` })
  await m.getByRole('button', { name: 'Сохранить оценку' }).click()
  await m.locator('.tbrev', { hasText: 'Тимур Абенов' }).waitFor()
  assert.ok((await m.locator('.tbrev').innerText()).includes('1700 · ШКОЛА'))
  await m.locator('.tbrow', { hasText: 'Elit Dom' }).scrollIntoViewIfNeeded()
  await noScroll(m)
  await m.screenshot({ path: `${shots}/1-kartochka-otzyv.png`, fullPage: true })
  // добавить подрядчика
  await m.getByRole('button', { name: '+ Добавить подрядчика' }).click()
  await m.locator('.tbadd input').first().fill('Леса Астана')
  await m.locator('.tbcats button', { hasText: 'Леса, вышки' }).click()
  await m.locator('.tbadd input').nth(1).fill('аренда лесов и вышек, привозят за 2 часа')
  await m.locator('.tbadd2 input').nth(0).fill('Астана')
  await m.locator('.tbadd2 input').nth(1).fill('8 701 000 03 86')
  await m.locator('.tbadd textarea').fill('Брали на 1700, нормально')
  await noScroll(m)
  await m.locator('.tbadd').screenshot({ path: `${shots}/3-dobavit.png` })
  await m.getByRole('button', { name: 'Добавить в каталог' }).click()
  await m.locator('.tbrow', { hasText: 'Леса Астана' }).locator('.tbinv', { hasText: 'не проверен' }).waitFor()

  // МОП: «Лиды» → «Работа в ARTGAME» — готовый ответ со ссылкой на анкету (HEAD 28.11 «на основной номер много пишут»)
  await m.locator('nav button', { hasText: 'Лиды' }).first().click()
  await m.getByRole('button', { name: 'Работа в ARTGAME' }).click()
  await m.getByRole('button', { name: 'Работа в ARTGAME' }).waitFor(); await m.locator('.jobreply button', { hasText: 'Печать' }).click()
  assert.ok((await m.locator('.jobreply .hrpre').innerText()).includes('/?job=print&src=mop'))
  await noScroll(m)
  await m.mouse.move(0, 0); await m.waitForTimeout(500)
  await m.screenshot({ path: `${shots}/5-mop-rabota.png` })

  // HEAD: в Пульте — строка, в «Подрядчиках» — «Подтвердить»
  const h = await open(b, 1000)
  await h.getByText('Подрядчики от команды: 1').waitFor()
  await h.getByText('Подрядчики от команды: 1').click()
  await h.locator('.tbnewco').waitFor()
  await h.locator('.tbnewco').click()
  await h.locator('.tbverify').first().waitFor()
  await noScroll(h)
  await h.screenshot({ path: `${shots}/4-head-proverka.png` })
  await h.locator('.tbverify button', { hasText: 'Подтвердить' }).click()
  await h.locator('.tbrow', { hasText: 'Леса Астана' }).locator('.tbst', { hasText: 'Новый' }).waitFor()
  await b.close()
  console.log('podryad ok')
})().catch(e => { console.error(e); process.exit(1) })
