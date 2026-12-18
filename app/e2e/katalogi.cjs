// Каталоги референсов у МОП (HEAD 30.11 «добавить каталоги, чтобы они были у МОП в доступе, те, которые мы сделали»).
// Вкладка «Каталоги»: 16 утверждённых, темы чипами, «Отправить» — ссылка с подсказкой, «Открыть»/«↓» — Диск только на просмотр.
// В сделке на шаге «Клиент» — «Каталог клиенту». API — fake_api, экран — vite preview :4173, ширина iPhone и компьютер.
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
const noScroll = async p => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'нет прокрутки вбок')

async function open(b, id, viewport = { width: 390, height: 844 }) {
  const ctx = await b.newContext({ viewport, deviceScaleFactor: 2 })
  await ctx.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: 'http://127.0.0.1:4173' })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173/')
  return p
}
const tab = async (p, name) => { const b = p.locator('nav').getByRole('button', { name: new RegExp('^' + name) }); await b.scrollIntoViewIfNeeded(); await b.click() }

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const m = await call(6100, '/register', { full_name: 'Анна', phone: '+7 701 111 22 34' })
  await call(1000, `/people/${m.id}`, { role_code: 'mop', zones: ['sales'], bitrix_user_id: 4565 })
  const dz = await call(6200, '/register', { full_name: 'Малика', phone: '+7 701 111 22 35' })
  await call(1000, `/people/${dz.id}`, { role_code: 'designer_asst', zones: ['design'] })

  // 1. Телефон: вкладка «Каталоги» — 18 штук (с ТЦ и Каллиграфией), без прокрутки вбок, у МОП нет «+ Каталог» и «Спрятать»
  const p = await open(b, 6100)
  await tab(p, 'Каталоги')
  await p.locator('.skat').first().waitFor()
  assert.strictEqual(await p.locator('.skat').count(), 18)
  assert.strictEqual(await p.locator('.skattodo').count(), 0, 'у МОП нет «Не хватает»')
  assert.match(await p.locator('.skatpage .card').first().textContent(), /по константам от 24\.11\.2026/)
  assert.strictEqual(await p.getByRole('button', { name: '+ Каталог' }).count(), 0)
  assert.strictEqual(await p.getByRole('button', { name: 'Спрятать' }).count(), 0)
  const rest = p.locator('.skat', { hasText: 'Рестораны' })
  assert.strictEqual(await rest.getByRole('link', { name: 'Открыть' }).getAttribute('href'), 'https://drive.google.com/file/d/1vkVoWonyy-Z6S-LvAoIkYstT6_y_486h/view')
  assert.match(await rest.getByRole('link', { name: 'Скачать файл' }).getAttribute('href'), /uc\?export=download&id=1vkVoWonyy/)
  await noScroll(p)
  await p.screenshot({ path: `${shots}/katalogi-iphone.png` })
  for (const t of ['Торговые центры', 'Каллиграфия']) assert.strictEqual(await p.locator('.skat', { hasText: t }).count(), 1, t)
  await p.locator('.skatchips button', { hasText: 'Красота' }).click()
  assert.strictEqual(await p.locator('.skat').count(), 4)
  await p.screenshot({ path: `${shots}/katalogi-iphone-tema.png` })

  // 2. Компьютер: плитки; «Отправить» — текст со ссылкой в буфере
  const w = await open(b, 6100, { width: 1440, height: 900 })
  await tab(w, 'Каталоги')
  await w.locator('.skat').first().waitFor()
  await w.locator('.skat', { hasText: 'Рестораны' }).getByRole('button', { name: 'Отправить' }).click()
  await w.locator('.skatmsg', { hasText: 'скопирована' }).waitFor()
  const clip = await w.evaluate(() => navigator.clipboard.readText())
  assert.match(clip, /Каталог ARTGAME «Рестораны, кафе, фастфуд»: https:\/\/drive\.google\.com\/file\/d\/1vkVoWonyy-Z6S-LvAoIkYstT6_y_486h\/view/)
  await noScroll(w)
  await w.screenshot({ path: `${shots}/katalogi-pk.png` })

  // 3. HEAD: «Ещё» → «Каталоги», добавить по ссылке и спрятать
  const h = await open(b, 1000, { width: 1440, height: 900 })
  await tab(h, 'Каталоги')
  await h.getByRole('button', { name: '+ Каталог' }).click()
  const sh = h.locator('.sheetbox')
  await sh.locator('label', { hasText: 'Название' }).locator('input').fill('Гостиницы')
  await sh.locator('label', { hasText: 'Тема' }).locator('input').fill('Еда и гостеприимство')
  await sh.locator('label', { hasText: 'Ссылка' }).locator('input').fill('https://drive.google.com/file/d/1AAAAbbbbCCCCddddEEEEffffGGGGhhh/view?usp=drivesdk')
  await sh.getByRole('button', { name: 'Добавить' }).click()
  await h.locator('.skat', { hasText: 'Гостиницы' }).waitFor()
  await h.locator('.skat', { hasText: 'Гостиницы' }).getByRole('button', { name: 'Спрятать' }).click()
  await h.locator('.skat.off', { hasText: 'спрятан от МОП' }).waitFor()
  assert.strictEqual((await call(6100, '/catalogs')).rows.length, 18, 'спрятанный МОП не видит')

  // 4. Сделка на телефоне: шаг «Клиент» → «Каталог клиенту»
  await tab(p, 'Сделки')
  await p.locator('.kc').first().click()
  await p.locator('.hero .steps').waitFor()
  await p.locator('.hero .steps > div', { hasText: 'Клиент' }).first().click()
  const cs = p.locator('.card', { hasText: 'Каталог клиенту' })
  await cs.getByRole('button', { name: /Выбрать · 18/ }).click()
  assert.strictEqual(await cs.locator('.mat').count(), 18)
  await noScroll(p)
  await cs.scrollIntoViewIfNeeded()
  await p.screenshot({ path: `${shots}/katalogi-sdelka-iphone.png` })

  // 5. Дизайнер: вкладка «Каталоги» + «Не хватает · 4» (на переделке)
  const z = await open(b, 6200)
  await tab(z, 'Каталоги')
  await z.locator('.skat').first().waitFor()
  assert.strictEqual(await z.locator('.skat').count(), 18)
  const todo = z.locator('.skattodo')
  assert.match(await todo.locator('h3').textContent(), /Не хватает · 4/)
  assert.strictEqual(await todo.getByRole('button', { name: /Готов/ }).count(), 0, 'дизайнер не открывает МОП')
  await noScroll(z)
  await todo.scrollIntoViewIfNeeded()
  await z.screenshot({ path: `${shots}/katalogi-dizainer-iphone.png` })

  // 6. HEAD: «Отели» готов — у МОП 19
  await h.reload(); await tab(h, 'Каталоги')
  await h.locator('.skattodo .mat', { hasText: 'Отели' }).getByRole('button', { name: /Готов/ }).click()
  await h.locator('.skatmsg', { hasText: 'открыт МОП' }).waitFor()
  assert.strictEqual((await call(6100, '/catalogs')).rows.length, 19)
  await b.close()
  console.log('katalogi: ok')
})().catch(e => { console.error(e); process.exit(1) })
