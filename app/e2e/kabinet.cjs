// Кабинет новичка: принят vs гостевая неделя — (HEAD 01.12 «ответ куратора пришёл, а на Пульте нет; дальнейшие действия не продуманы»)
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
const shots = '/mnt/project-files/hr/screens/kabinet-gost'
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
    body: JSON.stringify({ dir: 'art', src: 'instagram', answers: { full_name: 'Тестова Гуля', phone: '87770009911', city: 'Астана' } }) })).json()
  await fetch(API + `/hr/c/${r.token}/done`, { method: 'POST' })
  const g = (await call(1000, '/hr/candidates')).items.find(x => x.full_name === 'Тестова Гуля')
  await call(1000, `/hr/candidates/${g.id}`, { stage: 'trial', trial_object: 1501 })
  await call(1000, `/hr/candidates/${g.id}`, { stage: 'guest', hired_role: 'support' })
  await call(1000, `/hr/candidates/${g.id}`, { stage: 'hired', hired_role: 'support' })
  await call(7777, '/register', { full_name: 'Тестова Гуля', phone: '+7 777 000 99 11' })
  const shot = async (name, n = 3) => { const p = await open(b, 7777); await p.waitForTimeout(1500)
    await p.screenshot({ path: `${shots}/${name}-1.png` })
    for (let i = 2; i <= n; i++) { await p.mouse.wheel(0, 700); await p.waitForTimeout(400); await p.screenshot({ path: `${shots}/${name}-${i}.png` }) }
    const t = await p.locator('body').innerText(); await p.context().close(); return t }
  const now = await shot('1-seychas-prinyata')
  console.log('NOW:', now.slice(0, 600).replace(/\n+/g, ' | '))
  const u = await call(1000, `/hr/candidates/${g.id}/undo`, {})
  console.log('UNDO:', JSON.stringify(u.undone), u.stage)
  const after = await shot('2-posle-otkata-gost')
  console.log('AFTER:', after.slice(0, 600).replace(/\n+/g, ' | '))
  const ob = await call(7777, '/onboard')
  for (const st of ob.steps) await call(7777, '/onboard/ack', { doc: st.doc, version: st.doc === 'nda' ? ob.nda.version : 'e2e', sha256: st.doc === 'nda' ? ob.nda.sha256 : '00000000',
    full_name: 'Тестова Гуля Тестовна', agree: true })
  const done = await shot('3-gost-posle-znakomstva', 2)
  console.log('DONE:', done.slice(0, 600).replace(/\n+/g, ' | '))
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })
