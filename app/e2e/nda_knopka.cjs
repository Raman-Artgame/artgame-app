// HEAD 07.12 «Обманываешь»: у маркетолога «не прошёл ознакомление» кнопки «Попросить принять соглашение…» не было.
// Роль marketer сразу требует ознакомление (onboard_from) — кнопка должна быть и слать напоминание в бот.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
// «Команда» по отделам (HEAD 11.11): раскрыть отдел и человека
const person = async (h, name) => {
  const r = h.locator('.person', { hasText: name }).first()
  // HEAD 08.12: карточка человека на весь экран — вернуться к списку, если открыт другой
  if (await h.locator('.tmcard').count() && !(await h.locator('.tmcard', { hasText: name }).count())) await h.locator('.tmback').click()
  if (!(await h.locator('.tmcard').count())) await h.locator('.dept').first().waitFor()
  if (!(await r.locator('.pedit').count())) {
    if (!(await h.locator('.tmcard').count())) {
      if (!(await r.count())) await h.locator('.dept', { hasText: name }).first().locator('.head').click()
      await h.locator('.prow', { hasText: name }).first().click()
      await h.locator('.tmcard').waitFor()
    }
    if (!(await r.locator('.pedit').count())) await h.locator('.tmset .tmhead').click()   // «Настройки HEAD» внизу карточки
  }
  await r.locator('.pedit').waitFor()
  return r
}
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const shots = process.env.SHOTS || '/var/tmp'

async function open(b, id) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 780 } })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  p.on('dialog', dl => dl.accept())
  await p.goto('http://127.0.0.1:4173/')
  await p.locator('nav').waitFor()
  return p
}
const navText = async p => (await p.locator('nav button').allTextContents()).map(t => t.replace(/\d+$/, ''))
async function tab(p, name) {
  const nav = p.locator('nav')
  const btn = nav.getByRole('button', { name, exact: true })
  if (await btn.waitFor({ timeout: 2000 }).then(() => true, () => false)) return btn.click()
  await nav.locator('button').last().click()   // «Ещё»
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const id = (await call(2960, '/register', { full_name: 'Зарина Съёмка' })).id
  await call(1000, `/people/${id}`, { role_code: 'marketer', zones: ['marketing'], mkt_job: 'video' })
  // как у Зарины на test: ознакомление уже запрошено, но не пройдено
  execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qc "UPDATE people SET onboard_from=coalesce(onboard_from, now()) WHERE id=${id}"`)
  const h = await open(b, 1000)
  await tab(h, 'Команда')
  await h.locator('.dept').first().waitFor()
  if (!(await h.locator('.prow', { hasText: 'Зарина Съёмка' }).count())) await h.locator('.dept .head', { hasText: 'Маркетинг' }).first().click()
  const r = await person(h, 'Зарина Съёмка')
  await r.getByText('не прошёл ознакомление').waitFor()
  const btn = r.getByRole('button', { name: /Попросить принять соглашение о неразглашении/ })
  await btn.scrollIntoViewIfNeeded()
  await h.screenshot({ path: shots + '/nda-knopka.png' })
  await btn.click()
  await r.getByText(/Отправлено в бот|Запрошено/).waitFor()
  await b.close()
  console.log('nda_knopka ok')
})().catch(e => { console.error(e); process.exit(1) })
