// «Команда» у HEAD (08.12): Саппорты — отдельным блоком; «Путь команды» внизу и свёрнут, раскрывается по нажатию.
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
const fits = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)

;(async () => {
  await call(1000, '/register', { full_name: 'HEAD' })
  for (const [id, n, r] of [[3101, 'Ержан Главный', 'lead_artist'], [3102, 'Лев Художник', 'artist'], [3103, 'Тимур Саппорт', 'support'], [3104, 'Гюзаль Саппорт', 'support']]) {
    const x = await call(id, '/register', { full_name: n }); await call(1000, `/people/${x.id}`, { role_code: r })
  }
  const b = await chromium.launch()
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(1000)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173/')
  const nav = p.locator('nav'); await nav.locator('button').first().waitFor()
  if (await nav.getByRole('button', { name: /^Команда/ }).count()) await nav.getByRole('button', { name: /^Команда/ }).click()
  else { await nav.locator('button').last().click(); await p.locator('.sheetbox').getByRole('button', { name: 'Команда', exact: true }).click() }
  await p.locator('.dept').first().waitFor()
  await p.locator('.teampath').waitFor()
  const titles = await p.locator('.dept h3').allTextContents()
  assert.ok(titles.some(t => t.startsWith('Саппорты')), 'есть блок Саппорты: ' + titles.join(' | '))
  const sup = p.locator('.dept', { hasText: 'Саппорты' })
  assert.ok((await sup.textContent()).includes('Тимур'), 'Тимур в Саппортах')
  assert.ok(!(await p.locator('.dept', { hasText: 'Роспись' }).textContent()).includes('Тимур'), 'Тимура нет в Росписи')
  // «Путь команды» — после отделов и свёрнут
  const order = await p.evaluate(() => { const a = [...document.querySelectorAll('.dept, .teampath')]; return a.map(x => x.classList.contains('teampath') ? 'path' : 'dept') })
  assert.strictEqual(order[order.length - 1], 'path', 'Путь команды последним: ' + order.join(','))
  assert.ok(await p.locator('.teampath.tpfold').count(), 'Путь команды свёрнут')
  await fits(p, 'Команда')
  await p.screenshot({ path: `${shots}/komanda-1-otdely.png`, fullPage: true })
  await p.locator('.teampath.tpfold').click()
  await p.locator('.teampath:not(.tpfold)').waitFor()
  await p.locator('.teampath').screenshot({ path: `${shots}/komanda-2-put-otkryt.png` })
  console.log('OK komanda_0812')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })
