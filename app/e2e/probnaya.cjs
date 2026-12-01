// Пробный день оценён (HEAD 01.12 «ответ куратора пришёл, а на Пульте нет; дальнейшие действия не продуманы»)
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const fs = require('fs')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const shots = '/mnt/project-files/hr/screens/probnaya'
fs.mkdirSync(shots, { recursive: true })
const psql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qc "${q.replace(/"/g, '\\"')}"`)
const fits = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)

async function open(b, id, width = 390) {
  const ctx = await b.newContext({ viewport: { width, height: width > 500 ? 900 : 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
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

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  await call(2001, '/register', { full_name: 'Гип Куратор' })
  psql("UPDATE people SET status='active', role_code='lead_artist' WHERE tg_id=2001")
  psql("INSERT INTO objects (id, title, city, bitrix_stage, gip_person_id) SELECT 1501, 'Школа BI', 'Астана', 'UC_AV00QK', id FROM people WHERE tg_id=2001 ON CONFLICT (id) DO NOTHING")
  const r = await (await fetch(API + '/hr/apply', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ dir: 'art', src: 'instagram', answers: { full_name: 'Абдрахманов Лев', phone: '87770001122', city: 'Астана' } }) })).json()
  await fetch(API + `/hr/c/${r.token}/done`, { method: 'POST' })
  const lev = (await call(1000, '/hr/candidates')).items.find(x => x.full_name === 'Абдрахманов Лев')
  const day = n => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10)
  await call(1000, `/hr/candidates/${lev.id}`, { stage: 'trial', trial_object: 1501, trial_on: day(1) })
  psql(`UPDATE candidates SET trial_on=current_date - 1 WHERE id=${lev.id}`)
  const card = await call(2001, `/hr/trials/${lev.id}`)
  const items = Object.fromEntries(card.items.map(([k]) => [k, 'yes']))
  const res = await call(2001, `/hr/trials/${lev.id}`, { stars: 4, items, verdict: 'take',
    comment: 'Пришёл вовремя, сразу включился в подготовку стены. Аккуратно ведёт линию, слушает куратора. Немного медленный на заливке — подтянется. Брать саппортом.' })
  assert.ok(res.ok, JSON.stringify(res))

  // 1. Пульт: «Пробный день оценён — реши», оценка целиком
  const h = await open(b, 1000)
  const row = h.locator('.qrow', { hasText: 'Пробный день оценён' })
  await row.waitFor()
  assert.ok((await row.innerText()).includes('Абдрахманов — Брать'))
  await row.click()
  const ask = h.locator('.trialask')
  await ask.waitFor()
  const at = await ask.innerText()
  assert.ok(at.includes('★★★★') && at.includes('Гип Куратор') && at.includes('Брать саппортом'), at)
  await ask.scrollIntoViewIfNeeded()
  await fits(h, 'Пульт')
  await h.screenshot({ path: `${shots}/1-pult.png` })
  // 2. «Решить» — сразу карточка кандидата: что дальше и кнопки
  await ask.getByRole('button', { name: /Решить/ }).click()
  const now = h.locator('.hrnow')
  await now.waitFor()
  const nt = await now.innerText()
  assert.ok(nt.includes('Гостевая неделя') && nt.includes('оплатится, только если примешь'), nt)
  await fits(h, 'Карточка')
  await h.screenshot({ path: `${shots}/2-kartochka.png` })
  await now.getByRole('button', { name: 'Гостевая неделя или в команду' }).click()
  await h.locator('.hracts .hrform').waitFor()
  await h.locator('.hracts .hrform').scrollIntoViewIfNeeded()
  await h.screenshot({ path: `${shots}/3-reshenie.png` })
  // 3. HEAD решил — с Пульта ушло
  await call(1000, `/hr/candidates/${lev.id}`, { stage: 'guest', hired_role: 'support' })
  assert.strictEqual((await call(1000, '/head/pulse')).hr.trial_done.length, 0)
  console.log('probnaya ok')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })
