const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
// Предложения по скриптам (HEAD 30.11 «Почему так коряво и почему это в пульте?»): на Пульте — строка-счётчик,
// в «Ещё → Скрипты» — Было / Стало / Почему, «Принять в скрипт»; у МОП в «Учёбе → Скрипты» — «Предложить правку».
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const bxCalls = async () => (await fetch(API + '/_e2e/bx_calls')).json()
const shots = process.env.SHOTS || '/var/tmp'

async function open(b, id, vp) {
  const ctx = await b.newContext({ viewport: vp, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173/')
  return p
}

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const m = await call(6000, '/register', { full_name: 'Ануар Минкеев' })
  await call(1000, `/people/${m.id}`, { role_code: 'mop', zones: ['sales'], bitrix_user_id: 4565 })
  const scr = await call(6000, '/bx/scripts')
  const it = scr.scr.p1[0][1][0]
  // как прислал Ануар — обращением «Доработка · Скрипт», одной простынёй
  const now = it.ru + ' Подскажите размеры стены и город?'
  await call(6000, '/feedback', { kind: 'idea', place: 'Скрипт', text: `Текущий скрипт "${it.ru}" Я бы изменил следующим образом "${now}" ________________ Что поменялось и почему? - Добавил вопрос про размеры и город - Благодаря размерам и городу объекта могу сразу назвать стоимость и можем ли вообще взяться за работу - Убрал просьбу прислать фото: его можно запросить позже` })
  await call(6000, '/feedback', { kind: 'bug', place: 'Смена', text: 'Очень длинное обращение без пробелов ' + 'ааааааааааааааааааааааааааааааааааааааааааааааааааааааааааааааааааааааааааааааааа' })
  const p = await open(b, 1000, { width: 390, height: 844 })
  const row = p.locator('.qrow', { hasText: 'Предложения по скриптам: 1' })
  await row.waitFor()
  assert.strictEqual(await p.locator('.fb .fbrow', { hasText: 'Текущий скрипт' }).count(), 0, 'правка скрипта не в «Обращениях»')
  assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'Пульт не шире экрана')
  await row.scrollIntoViewIfNeeded()
  await p.screenshot({ path: `${shots}/skripty-1-pult.png` })
  await p.locator('.fb').scrollIntoViewIfNeeded()
  await p.screenshot({ path: `${shots}/skripty-1b-obrashcheniya.png` })
  await row.click()
  const card = p.locator('.sprops .sprop').first()
  await card.waitFor()
  assert.match(await p.locator('.sprops h3').textContent(), /Предложения по скриптам · 1/)
  assert.match(await card.locator('.spblk.was').textContent(), /Было/)
  assert.strictEqual(await card.locator('.spblk.now textarea').inputValue(), now)
  assert.match(await card.locator('.spblk.spwhy').textContent(), /— Благодаря размерам/)
  assert.match(await card.textContent(), new RegExp(it.c), 'реплика узнана по тексту «Было»')
  assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'карточка не шире экрана')
  await p.screenshot({ path: `${shots}/skripty-2-head.png`, fullPage: false })
  await card.getByRole('button', { name: 'Принять в скрипт' }).click()
  await p.locator('.sprops', { hasText: 'Новых предложений нет' }).waitFor()
  await p.locator('.sprops').getByRole('button', { name: /Решённые · 1/ }).waitFor()
  // у МОП — новый текст реплики с пометкой «обновлено» и кнопка «Предложить правку»
  const q = await open(b, 6000, { width: 390, height: 844 })
  await q.locator('.bucket').first().waitFor()
  await q.locator('nav button', { hasText: 'Учёба' }).click()
  await q.locator('.stu-tabs button', { hasText: 'Скрипты' }).click()
  const item = q.locator('.scriptbook .scr', { hasText: it.c }).first()
  await item.waitFor()
  assert.match(await item.textContent(), /Подскажите размеры стены и город\?/)
  assert.match(await item.textContent(), /обновлено/)
  await item.getByRole('button', { name: 'Предложить правку' }).click()
  await item.locator('.spform textarea').waitFor()
  await item.scrollIntoViewIfNeeded()
  await q.screenshot({ path: `${shots}/skripty-3-mop.png` })
  await b.close()
  console.log('skripty ok')
})().catch(e => { console.error(e); process.exit(1) })
