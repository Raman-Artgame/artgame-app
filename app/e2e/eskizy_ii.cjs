// ИИ-эскизы в задании дизайнера (HEAD 03.12 «да давай», «полноценно, как в ГПТ»): 3 идеи по брифу и фото стены,
// свой запрос с картинкой, «Чистовик»; HEAD видит расход за месяц. API — e2e/fake_api.py с E2E_AI=1 (Claude и модель
// картинок подменены), экран — vite preview :4173.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const fs = require('fs')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', ...(id ? { 'X-Telegram-Init-Data': sign(id) } : {}) }, body: body && JSON.stringify(body) })).json()
const shots = process.env.SHOTS || '/var/tmp'

async function open(b, id, width = 390) {
  const ctx = await b.newContext({ viewport: { width, height: width > 1000 ? 900 : 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage(); p.setDefaultTimeout(20000)
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173/')
  await p.locator('nav button').first().waitFor()
  return p
}
async function tab(p, name) {
  const nav = p.locator('nav')
  const re = new RegExp(`^${name}\\s*\\d*$`)
  if (await nav.getByRole('button', { name: re }).waitFor({ timeout: 1500 }).then(() => true, () => false)) return nav.getByRole('button', { name: re }).click()
  await nav.locator('button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}
const noScroll = async p => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), 'горизонтальная прокрутка')

;(async () => {
  await call(1000, '/register', { full_name: 'Раман Холопов' })
  const ids = {}
  for (const [tg, name, role, zones, bxu] of [[6000, 'Ануар', 'mop', ['sales'], 4565], [7100, 'Малика', 'designer_asst', [], 4693]]) {
    ids[tg] = (await call(tg, '/register', { full_name: name })).id
    await call(1000, `/people/${ids[tg]}`, { role_code: role, zones, bitrix_user_id: bxu })
  }
  const t = await call(6000, '/bx/deals/1601/design-tasks', { title: 'Кофейня, стена у бара', deadline: '2027-01-20' })
  await call(1000, `/design/tasks/${t.id}`, { stage: 'work', designer_id: ids[7100] })
  // клиент прошёл бриф по ссылке и приложил фото стены
  const token = (await call(6000, `/design/tasks/${t.id}/brief-link`, {})).url.split('brief=')[1]
  await call(null, `/brief/${token}`, { answers: { cat: 'Кафе и рестораны', likes: ['Меловая доска', 'Цветная история'], pal: 'Терракота', skip: ['Текста'] } })
  const wall = 'data:image/png;base64,' + fs.readFileSync(__dirname + '/chek.png').toString('base64')
  assert.ok((await call(null, `/brief/${token}/photo`, { data: wall })).ok, 'фото стены не легло')

  const b = await chromium.launch()
  // 1. Малика: в задании блок «ИИ-эскизы» — 3 идеи по брифу
  const m = await open(b, 7100)
  await tab(m, 'Дизайн')
  await m.locator('.dtrow', { hasText: 'Кофейня' }).first().click()
  const box = m.locator('.sheetbox .aid')
  await box.waitFor()
  await box.scrollIntoViewIfNeeded(); await m.waitForTimeout(300)
  await m.screenshot({ path: `${shots}/ii-1-pusto.png` })
  await box.getByRole('button', { name: /3 идеи по брифу/ }).click()
  await box.locator('.aicard img').nth(2).waitFor()
  assert.strictEqual(await box.locator('.aicard').count(), 3)
  await box.locator('.aicard').first().scrollIntoViewIfNeeded(); await m.waitForTimeout(500)
  await noScroll(m)
  await m.screenshot({ path: `${shots}/ii-2-tri-idei.png` })
  // квота на задание (3 картинки + 1 чистовик) кончилась — Малика просит ещё
  await box.getByText('картинок 3 из 3').waitFor()
  assert.strictEqual(await box.getByRole('button', { name: /Свой запрос/ }).count(), 0, 'после квоты кнопки рисования прячутся')
  await box.getByText('правок словами 0 из 2').waitFor()
  assert.ok(await box.getByRole('button', { name: 'Поправить словами' }).count() > 0, '+2 правки словами сверх квоты')
  await box.getByRole('button', { name: /Попросить ещё/ }).click()
  await box.locator('.aifix textarea').fill('Клиент хочет вариант с барсом')
  await box.getByRole('button', { name: 'Попросить', exact: true }).click()
  await box.getByText(/ждём HEAD/).waitFor()
  await box.locator('.aiquota').scrollIntoViewIfNeeded(); await m.waitForTimeout(300)
  await m.screenshot({ path: `${shots}/ii-3-kvota.png` })
  await m.context().close()

  // HEAD на доске: «Просят ещё ИИ: 1» → «Разрешить ещё»
  const h0 = await open(b, 1000)
  await tab(h0, 'Дизайн')
  await h0.getByRole('button', { name: /Просят ещё ИИ: 1/ }).click()
  await h0.locator('.sheetbox').getByText('Клиент хочет вариант с барсом').waitFor()
  await h0.waitForTimeout(600)
  await h0.screenshot({ path: `${shots}/ii-4-razreshit.png` })
  await h0.locator('.sheetbox').getByRole('button', { name: 'Разрешить ещё' }).click()
  await h0.locator('.sheetbox').getByText('Просьб нет.').waitFor()
  await h0.context().close()

  const m2 = await open(b, 7100)
  await tab(m2, 'Дизайн')
  await m2.locator('.dtrow', { hasText: 'Кофейня' }).first().click()
  const box2 = m2.locator('.sheetbox .aid')
  await box2.getByText('картинок 3 из 6').waitFor()
  // 2. свой запрос с картинкой
  await box2.getByRole('button', { name: /Свой запрос/ }).click()
  await box2.locator('textarea').fill('Барс в горах акварелью, тёплые цвета, без людей')
  await box2.locator('input[type=file]').setInputFiles(__dirname + '/chek.png')
  await box2.getByText('Картинка приложена').waitFor()
  await box2.locator('.aifix').scrollIntoViewIfNeeded(); await m2.waitForTimeout(300)
  await m2.screenshot({ path: `${shots}/ii-5-svoy-zapros.png` })
  await box2.getByRole('button', { name: 'Нарисовать' }).click()
  await box2.locator('.aicard').nth(3).waitFor()
  assert.match(await box2.locator('.aicard').first().textContent(), /запрос: «Барс в горах/)
  // 3. «Чистовик» из первого черновика и отметка «Беру»
  await box2.locator('.aicard').first().getByRole('button', { name: 'Чистовик' }).click()
  await box2.locator('.aicard').nth(4).waitFor()
  assert.match(await box2.locator('.aicard').first().textContent(), /чистовик/)
  await box2.locator('.aicard').first().getByRole('button', { name: /Беру/ }).click()
  await box2.locator('.aicard.pick').waitFor()
  await box2.locator('.aicard').first().scrollIntoViewIfNeeded(); await m2.waitForTimeout(500)
  await noScroll(m2)
  await m2.screenshot({ path: `${shots}/ii-6-chistovik.png` })
  await m2.context().close()

  // 4. HEAD на компьютере: на доске «ИИ за месяц», внутри — кто сколько и на сколько $
  const h = await open(b, 1000, 1440)
  await tab(h, 'Дизайн')
  const btn = h.getByRole('button', { name: /ИИ за месяц/ })
  await btn.waitFor()
  await btn.click()
  await h.locator('.aitab td', { hasText: 'Малика' }).waitFor()
  await h.screenshot({ path: `${shots}/ii-7-head-rashod.png` })
  // 5. Библиотека по отраслям на телефоне: ИИ-вариации кофейни
  const l = await open(b, 7100)
  await tab(l, 'Дизайн')
  await l.getByRole('button', { name: /Библиотека и промпты/ }).click()
  await l.locator('.sheetbox .aicard img').first().waitFor()
  await noScroll(l)
  await l.screenshot({ path: `${shots}/ii-8-biblioteka.png` })
  await l.locator('.sheetbox').getByRole('button', { name: /Промпты по стилям/ }).click()
  await l.locator('.sheetbox .aicard', { hasText: 'Тонкая линия' }).waitFor()
  assert.ok(await l.locator('.sheetbox .aicard').count() >= 15, 'стилей в библиотеке ≥ 15')
  await noScroll(l)
  await l.screenshot({ path: `${shots}/ii-9-prompty-stili.png` })
  await l.locator('.sheetbox').getByRole('button', { name: /Заготовки задач/ }).click()
  await l.locator('.sheetbox .aicard', { hasText: 'Взять стиль с референса' }).waitFor()
  await l.screenshot({ path: `${shots}/ii-10-zagotovki.png` })
  await l.context().close()
  // 6. «📋 Промпт для ChatGPT» в задании: стиль ★ по лайкам клиента, Claude собирает промпт
  const g = await open(b, 7100)
  await tab(g, 'Дизайн')
  await g.locator('.dtrow', { hasText: 'Кофейня' }).first().click()
  const gb = g.locator('.sheetbox .aid'); await gb.waitFor()
  await gb.getByRole('button', { name: '📋 Промпт для ChatGPT' }).click()
  await gb.locator('.aigpt .chips button', { hasText: '★' }).first().click()
  await gb.locator('.aigpt').scrollIntoViewIfNeeded(); await g.waitForTimeout(300)
  await noScroll(g)
  await g.screenshot({ path: `${shots}/ii-11-prompt-vybor.png` })
  await gb.getByRole('button', { name: 'Собрать промпт' }).click()
  await gb.getByRole('button', { name: '📋 Скопировать промпт' }).waitFor()
  assert.match(await gb.locator('.aiprompt').textContent(), /Прикладываю фото стены/)
  await gb.locator('.aiprompt').scrollIntoViewIfNeeded(); await g.waitForTimeout(300)
  await g.screenshot({ path: `${shots}/ii-12-prompt-gotov.png` })
  await b.close()
  console.log('OK: 3 идеи по брифу, квота и «Разрешить ещё», свой запрос, чистовик, расход у HEAD, библиотека, промпты для ChatGPT')
})().catch(e => { console.error('FAIL', e.message); process.exit(1) })
