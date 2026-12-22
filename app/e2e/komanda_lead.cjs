// «Команда» у руководителей среднего звена (HEAD 09.12, «да»): Главный видит людей и карточки без настроек, ходит по базе
// и зовёт на проект (без статусов и приёма), подрядчики, «Мои кандидаты» с анкетой.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const psql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL || 'postgresql://postgres@/artgame?host=/tmp'}" -qc "${q}"`)
const shots = process.env.SHOTS || '/var/tmp'
const fits = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)
const day = n => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10)
// маленький jpeg (селфи)
const JPG = Buffer.from('/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAAA//EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AN//Z', 'base64')

async function open(b, id, path = '/') {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.route('https://wa.me/**', r => r.fulfill({ body: 'ok' }))
  await p.route('https://t.me/**', r => r.fulfill({ body: 'ok' }))
  await p.goto('http://127.0.0.1:4173' + path)
  return p
}
async function tab(p, name) {
  const nav = p.locator('nav'); await nav.locator('button').first().waitFor()
  const re = new RegExp(`^${name}\\s*\\d*$`)
  if (await nav.getByRole('button', { name: re }).count()) return nav.getByRole('button', { name: re }).click()
  await nav.locator('button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}


;(async () => {
  await call(1000, '/register', { full_name: 'HEAD' })
  const gl = await call(3001, '/register', { full_name: 'Ержан Главный' }); await call(1000, `/people/${gl.id}`, { role_code: 'lead_artist' })
  const lv = await call(3102, '/register', { full_name: 'Лев Художник' }); await call(1000, `/people/${lv.id}`, { role_code: 'artist' })
  psql("UPDATE people SET phone='87071112233' WHERE tg_id=3102")
  psql("INSERT INTO objects (id, title, city, bitrix_stage, gip_person_id) VALUES (1701, 'Школа BI', 'Астана', 'UC_AV00QK', " + gl.id + ") ON CONFLICT (id) DO NOTHING")
  psql("INSERT INTO talent (kind, sheet, name, phone, city, status, comment, key) VALUES ('person', 'Художники', 'Рауан Ахметов', '87015556677', 'Астана', 'Пригласить', 'HEAD: тайный комментарий', 'Рауан Ахметов')")
  const r = await call(0, '/hr/apply', { dir: 'art', answers: { full_name: 'Садыкова Айгерим', phone: '87771234567', city: 'Алматы', portfolio: 'instagram.com/aigerim_art' }, src: 'instagram' })
  await call(0, `/hr/c/${r.token}/done`, {})
  const cid = (await call(1000, '/hr/candidates')).items.find(x => x.full_name === 'Садыкова Айгерим').id
  await call(1000, `/hr/candidates/${cid}`, { stage: 'trial', trial_from: day(1), trial_to: day(7), trial_by: gl.id, trial_object: 1701 })
  const b = await chromium.launch()
  const g = await open(b, 3001)
  await tab(g, 'Команда')
  assert.deepStrictEqual(await g.locator('.hrtabs button').allTextContents(), ['Команда', 'База', 'Подрядчики', 'Мои кандидаты'])
  await g.locator('.tmface', { hasText: 'Лев' }).waitFor()
  await fits(g, 'Команда у Главного'); await g.screenshot({ path: `${shots}/lead-1-komanda.png`, fullPage: true })
  await g.locator('.tmface', { hasText: 'Лев' }).click()
  await g.locator('.tmcard').waitFor()
  await g.locator('.tmtiles').waitFor()
  assert.strictEqual(await g.locator('.tmset').count(), 0, 'без настроек HEAD')
  assert.strictEqual(await g.getByText('Досье: анкета').count(), 0, 'без досье')
  assert.ok(await g.locator('.tmcall a', { hasText: 'WhatsApp' }).isVisible())
  assert.ok(await g.getByRole('button', { name: 'Оценить сейчас' }).isVisible(), 'может оценить')
  await g.screenshot({ path: `${shots}/lead-2-kartochka.png`, fullPage: true })
  await g.locator('.tmback').click()
  // База: без комментариев HEAD и статусов, «Позвать на проект» есть, «В команду» нет
  await g.locator('.hrtabs button', { hasText: 'База' }).click()
  const ra = g.locator('.tbrow', { hasText: 'Рауан' })
  await ra.waitFor()
  assert.ok(!(await g.locator('.tb').textContent()).includes('тайный'), 'комментарий HEAD скрыт')
  assert.strictEqual(await g.locator('.ivhub').count(), 0, 'приглашать в команду — HEAD')
  assert.strictEqual(await ra.getByRole('button', { name: 'В команду' }).count(), 0)
  await ra.locator('.tbmain').click()
  assert.strictEqual(await ra.locator('.tbedit').count(), 0, 'статусы — только HEAD')
  await ra.getByRole('button', { name: 'Позвать на проект' }).click()
  await ra.locator('.tbcall select').selectOption('1701')
  await ra.getByRole('button', { name: 'Отправить в WhatsApp' }).click()
  await ra.locator('.tbcontact').waitFor()
  assert.match(await ra.locator('.tbcontact').textContent(), /Ержан/)
  await fits(g, 'База у Главного'); await g.screenshot({ path: `${shots}/lead-3-baza.png` })
  // Мои кандидаты: анкета и портфолио
  await g.locator('.hrtabs button', { hasText: 'Мои кандидаты' }).click()
  await g.locator('.mycand', { hasText: 'Садыкова' }).waitFor()
  await g.getByRole('button', { name: /Анкета и работы кандидата/ }).click()
  await g.locator('.trpeek a', { hasText: 'Портфолио' }).waitFor()
  await fits(g, 'Мои кандидаты'); await g.screenshot({ path: `${shots}/lead-4-moi-kandidaty.png`, fullPage: true })
  // Главный дизайнер (HEAD 22.12): только «Команда» с контактами и «Мои кандидаты»
  const gd = await call(3103, '/register', { full_name: 'Глеб Дизайнер' }); await call(1000, `/people/${gd.id}`, { role_code: 'lead_designer' })
  const z = await open(b, 3103)
  await z.evaluate(() => sessionStorage.setItem('artgame.lead.v', 'base')); await z.reload()   // раньше стоял на «Базе»
  await tab(z, 'Команда')
  assert.deepStrictEqual(await z.locator('.hrtabs button').allTextContents(), ['Команда', 'Мои кандидаты'])
  await z.locator('.tmface', { hasText: 'Лев' }).waitFor()
  await fits(z, 'Команда у Главного дизайнера'); await z.screenshot({ path: `${shots}/gleb-1-komanda.png` })
  await z.locator('.tmface', { hasText: 'Лев' }).click()
  await z.locator('.tmphone', { hasText: '+7 707 111 22 33' }).waitFor()
  await z.locator('.tmtiles').waitFor()
  await fits(z, 'Карточка у Главного дизайнера'); await z.screenshot({ path: `${shots}/gleb-2-kontakty.png` })
  await z.locator('.tmback').click()
  await z.locator('.hrtabs button', { hasText: 'Мои кандидаты' }).click()
  await z.getByRole('heading', { name: 'Мои кандидаты' }).waitFor()
  await z.screenshot({ path: `${shots}/gleb-3-moi-kandidaty.png` })
  // художник «Команду» не видит
  const a = await open(b, 3102)
  await a.locator('nav button').first().waitFor()
  const all = await a.locator('nav').textContent()
  assert.ok(!all.includes('Команда'), 'у художника нет «Команды»: ' + all)
  console.log('OK komanda_lead')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })
