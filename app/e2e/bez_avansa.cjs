// «Начать без аванса» (HEAD 01.12 «почему мы не можем переместить сделку в выполнение? начали без аванса, смены уже были»):
// шаг «В работе» прямо пишет, чего не хватает и какую кнопку нажать; МОП — замок со списком, HEAD — «Начать без аванса»
// (стадия «Выполнение проекта», куратор ГИП, сроки, в ленте Битрикса — «начали без аванса — решение HEAD»).
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const raw = async (path, body) => (await fetch(API + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })).json()
const bxCalls = async () => (await fetch(API + '/_e2e/bx_calls')).json()
const shots = process.env.SHOTS || '/var/tmp'

async function open(b, id, vp = { width: 390, height: 844 }) {
  const ctx = await b.newContext({ viewport: vp, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.route('https://upload.example/**', r => r.fulfill({ contentType: 'application/json', body: JSON.stringify({ id: 'drvBIG00000301' }) }))
  await p.goto('http://127.0.0.1:4173/')
  return p
}
async function tab(p, name) {
  const nav = p.locator('nav')
  const re = new RegExp(`^${name}\\s*\\d*$`)
  await nav.locator('button').first().waitFor()
  if (await nav.getByRole('button', { name: re }).waitFor({ timeout: 1500 }).then(() => true, () => false)) return nav.getByRole('button', { name: re }).click()
  await nav.locator('button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}
const fits = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)
async function deal(p, id) {
  await tab(p, 'Сделки')
  await p.locator('.card input[placeholder^="Номер"]').fill(`${id}`)
  await p.locator('.kc', { hasText: `№ ${id}` }).first().click()
  await p.locator('.steps > div', { hasText: 'В работе' }).first().waitFor()
}

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const ids = {}
  for (const [tg, name, role, zones, bxu] of [[6000, 'Анна', 'mop', ['sales'], 4565], [6100, 'Айдана', 'lead_artist', ['mural'], null]]) {
    ids[tg] = (await call(tg, '/register', { full_name: name })).id
    await call(1000, `/people/${ids[tg]}`, { role_code: role, zones, ...(bxu ? { bitrix_user_id: bxu } : {}) })
  }
  await raw('/_e2e/deal/1601', { STAGE_ID: 'NEW' })   // как 1767: «Взаимное информирование», оплат нет

  // МОП: шаг «В работе» — что именно не хватает; «Начать без аванса» у МОП нет
  const m = await open(b, 6000)
  await deal(m, 1601)
  await m.locator('.steps > div', { hasText: 'В работе' }).first().click()
  const mw = m.locator('.card', { has: m.locator('h3', { hasText: /^В работе$/ }) })
  await mw.locator('.lockbox').waitFor()
  assert.match(await mw.locator('.lockbox').textContent(), /Аванс поступил/)
  assert.match(await mw.textContent(), /Передать в производство может HEAD/)
  assert.strictEqual(await mw.getByRole('button', { name: 'Начать без аванса' }).count(), 0)
  assert.strictEqual(await m.locator('.mgrtag').count(), 0, 'МОП не меняет ответственного')
  await mw.scrollIntoViewIfNeeded()
  await fits(m, 'шаг «В работе» у МОП')
  await m.screenshot({ path: `${shots}/bezav-1-mop.png` })

  // HEAD: та же сделка, «Начать без аванса» → окно с отметкой → стадия, ГИП, заметка в ленте
  const h = await open(b, 1000, { width: 1440, height: 900 })
  await deal(h, 1601)
  await h.locator('.steps > div', { hasText: 'В работе' }).first().click()
  const hw = h.locator('.card', { has: h.locator('h3', { hasText: /^В работе$/ }) })
  await hw.getByRole('button', { name: 'Начать без аванса' }).waitFor()
  assert.match(await hw.textContent(), /HEAD может передать и так/)
  await h.screenshot({ path: `${shots}/bezav-2-head.png` })
  // МОП сделки (HEAD 01.12 «как мне МОП поменять?»): имя МОП в шапке — кнопка у HEAD
  await h.locator('.dealtop .mgrtag').click()
  await h.locator('.sheetbox', { hasText: 'МОП сделки' }).locator('select option', { hasText: 'Анна' }).first().waitFor({ state: 'attached' })
  await h.screenshot({ path: `${shots}/bezav-2b-head-mop.png` })
  await h.keyboard.press('Escape')
  await h.locator('.sheetbox').waitFor({ state: 'detached' })
  await hw.getByRole('button', { name: 'Начать без аванса' }).click()
  await h.locator('.sheetbox .hint', { hasText: 'Аванса нет' }).waitFor()
  await h.locator('.sheetbox select').first().selectOption({ label: 'Айдана · Главный художник' })
  await h.screenshot({ path: `${shots}/bezav-3-head-okno.png` })
  const before = (await bxCalls()).length
  await h.locator('.sheetbox button', { hasText: /^Передать/ }).click()
  await h.locator('.sheetbox').waitFor({ state: 'detached' })
  const w = (await bxCalls()).slice(before)
  assert.strictEqual(w.find(x => x.method === 'crm.deal.update').params.fields.STAGE_ID, 'UC_AV00QK', 'стадия «Выполнение проекта»')
  assert.ok(w.some(x => x.method === 'crm.timeline.comment.add' && /начали без аванса — решение HEAD/.test(JSON.stringify(x))), 'отметка в ленте')
  await b.close()
  console.log('bez_avansa ok')
})().catch(e => { console.error(e); process.exit(1) })
