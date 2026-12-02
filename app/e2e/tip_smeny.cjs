// Сквозной тест «Неверный тип работы» (HEAD 02.12, Арслан: печать записал как роспись).
// У человека две роли — в «Ошибка? Обращение» под сменой выбирает верную роль; куратор/HEAD видят «тип работы: было → стало».
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const psql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qtAc "${q}"`).toString().trim()
const shots = process.env.SHOTS || '/var/tmp'

async function page(b, id) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 } })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Тест' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.goto('http://127.0.0.1:4173/')
  return p
}
async function tab(p, name) {
  const nav = p.locator('nav')
  const btn = nav.getByRole('button', { name, exact: true })
  if (await btn.waitFor({ timeout: 3000 }).then(() => true, () => false)) return btn.click()
  await nav.locator('button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const ar = await call(6400, '/register', { full_name: 'Арслан Бектемир' })
  await call(1000, `/people/${ar.id}`, { role_code: 'print_operator', zones: ['print', 'mural'], extra_roles: ['support'] })
  psql("INSERT INTO objects (id, title, city, bitrix_stage) VALUES (731, 'Кафе e2e', 'Астана', 'UC_AV00QK') ON CONFLICT (id) DO NOTHING")
  psql(`INSERT INTO shifts (client_uid, person_id, object_id, zone_code, role_code, started_at, ended_at, status, work_done)
        VALUES (gen_random_uuid(), ${ar.id}, 731, 'mural', 'support', '2026-11-23 09:00+05', '2026-11-23 19:00+05', 'approved', 'печать стены')`)
  const a = await page(b, 6400)
  await tab(a, 'Кабинет')
  await a.getByRole('heading', { name: 'Мои смены' }).scrollIntoViewIfNeeded()
  await a.locator('a.fixlink', { hasText: 'Ошибка? Обращение' }).first().click()
  await a.getByText('Тип работы — за какую роль смена').waitFor()
  await a.locator('.fixbox').getByRole('button', { name: 'Оператор настенного принтера' }).click()
  await a.locator('.fixbox textarea').last().fill('Это была печать, а не роспись — ошибся при выборе')
  await a.locator('.fixbox').screenshot({ path: `${shots}/tip-1-forma.png` })
  await a.locator('.fixbox').getByRole('button', { name: 'Отправить' }).click()
  await a.getByText('Обращение ушло').waitFor()
  await a.getByText(/тип работы:/).first().waitFor()
  await a.screenshot({ path: `${shots}/tip-2-ushlo.png`, fullPage: true })
  const appeal = JSON.parse(psql("SELECT json_build_object('old', old, 'data', data) FROM appeals ORDER BY id DESC LIMIT 1"))
  assert.strictEqual(appeal.old.role, 'support'); assert.strictEqual(appeal.data.role, 'print_operator')
  console.log('ok tip_smeny')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })
