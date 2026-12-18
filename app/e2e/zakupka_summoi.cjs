// Закупка одной суммой по чеку (HEAD 01.12 «почему не могу добавить цифру расхода»): накладная на много позиций —
// не выбирать каждую из каталога, а вписать итог. Кнопка подсказывает, чего не хватает. У HEAD — принято сразу.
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
async function open(b, id) {
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173/'); await p.locator('nav button').first().waitFor(); return p
}
async function buy(p, sum) {
  await p.getByRole('button', { name: '+ Покупка' }).click()
  const btn = p.getByRole('button', { name: 'Записать покупку' })
  assert.ok(await btn.isDisabled(), 'без суммы кнопка закрыта')
  await p.locator('.why', { hasText: 'впишите сумму по чеку' }).waitFor()
  await p.getByPlaceholder('Что купили').fill('Расходники, накладная ЦВА-73613')
  await p.getByPlaceholder('Сумма по чеку, ₸').fill(String(sum))
  await p.locator('.why', { hasText: 'приложите чек' }).waitFor()
  await p.locator('.dealedit input[type=file]').first().setInputFiles(__dirname + '/chek.png')
  await btn.waitFor({ state: 'visible' }); await p.waitForFunction(() => [...document.querySelectorAll('button')].some(b => b.innerText === 'Записать покупку' && !b.disabled))
}
;(async () => {
  await call(1000, '/register', { full_name: 'HEAD' })
  const b = await chromium.launch()
  // HEAD: Финансы → Закупки
  const h = await open(b, 1000)
  await h.locator('nav button', { hasText: 'Финансы' }).click()
  await h.getByRole('button', { name: 'Закупки', exact: true }).click()
  await buy(h, 51886)
  await h.locator('.dealedit').screenshot({ path: `${shots}/zakupka-head-summoi.png` })
  await h.getByRole('button', { name: 'Записать покупку' }).click()
  await h.getByText('Покупка записана.').waitFor()
  await b.close()
  console.log('OK: закупка одной суммой — HEAD сразу, кнопка говорит, чего не хватает')
})().catch(e => { console.error(e); process.exit(1) })
