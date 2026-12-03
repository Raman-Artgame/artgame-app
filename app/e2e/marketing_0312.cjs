// Маркетинг 03.12 (HEAD): «Идеи» — постоянные рубрики под людей и генератор сценария; «Съёмки» — доска объектов,
// площадки не на объекте, неделя; «Кто в кадре» и сценарий человеку в бот. Скриншоты — iPhone (390) и ПК (1440).
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const sql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -Atc "${q}"`).toString().trim()
const shots = process.env.SHOTS || '/var/tmp'
const shot = async (p, n) => { await p.waitForTimeout(500); return p.screenshot({ path: `${shots}/${n}.png`, fullPage: true }) }
async function open(b, id, w = 390) {
  const ctx = await b.newContext({ viewport: { width: w, height: w > 600 ? 900 : 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.goto('http://127.0.0.1:4173/')
  await p.locator('nav, aside').first().waitFor()
  return p
}
const noScroll = async p => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'горизонтальная прокрутка')
const mktTab = (p, name) => p.locator('.segf').getByRole('button', { name, exact: true }).click()

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'Раман Холопов' })
  const mk = (await call(2700, '/register', { full_name: 'Айгерим SMM' })).id
  await call(1000, `/people/${mk}`, { role_code: 'marketer', zones: ['marketing'], mkt_job: 'smm' })
  const ku = (await call(2710, '/register', { full_name: 'Куаныш Ахметов' })).id
  await call(1000, `/people/${ku}`, { role_code: 'artist', zones: ['mural'] })
  const kz = (await call(2700, '/mkt/series')).items.find(x => x.title === 'Қазақша')
  await call(1000, `/mkt/series/${kz.id}`, { person_id: ku, on_camera: 'контент на казахском' })
  // 1. Маркетолог: «Идеи» — 8 рубрик, «⚡ Сценарий» у «Қазақша», сохранить идеей
  const m = await open(b, 2700)
  await mktTab(m, 'Идеи')
  await m.locator('.sercard').first().waitFor()
  assert.strictEqual(await m.locator('.sercard').count(), 8)
  await noScroll(m); await shot(m, 'mk0312-1-idei-rubriki')
  await m.locator('.sercard', { hasText: 'Қазақша' }).getByRole('button', { name: '⚡ Сценарий' }).click()
  assert.ok((await m.getByLabel('Кто в кадре').locator('option').first().textContent()).includes('Куаныш Ахметов'))
  await m.getByRole('button', { name: 'Сгенерировать', exact: true }).click()
  await m.locator('.scen h3', { hasText: 'Руки художника' }).waitFor()
  await noScroll(m); await shot(m, 'mk0312-2-scenariy')
  await m.getByRole('button', { name: 'Сохранить идеей' }).click()
  await m.getByRole('button', { name: 'Сохранить черновик' }).click()
  await m.locator('.mktidea', { hasText: 'в кадре Куаныш Ахметов' }).waitFor()
  // 1б. Конвейер «объект → контент»: сдали объект — набор публикаций; без разрешения клиента в план не ставим
  sql("INSERT INTO objects (id, title, city, done_on, publish_ok) VALUES (7310, 'Кофейня Нура', 'Астана', current_date - 2, true), (7311, 'Детская Ерлана', 'Алматы', current_date - 1, null) ON CONFLICT (id) DO UPDATE SET done_on=EXCLUDED.done_on, publish_ok=EXCLUDED.publish_ok")
  await mktTab(m, 'Контент-план')
  const cv = m.locator('.convcard', { hasText: 'Кофейня Нура' })
  await cv.waitFor(); await cv.locator('.convh').click()
  await cv.locator('.convit', { hasText: 'Рилс до/после' }).getByRole('button', { name: 'В план' }).click()
  await m.getByText(/«Рилс до\/после с одной точки» — в плане/).waitFor()
  assert.ok(await m.locator('.convcard', { hasText: 'Детская Ерлана' }).getByText(/не разрешил/).first().isVisible(), 'нет предупреждения о разрешении')
  await noScroll(m); await shot(m, 'mk0312-7-konveyer')
  await m.locator('.pillars .mktnormsum').click()
  await m.locator('.pillars .mktnorm', { hasText: 'Работы' }).getByText(/в плане 1 из/).waitFor()   // конвейер поставил столп «Работы»
  await m.locator('.pillars').screenshot({ path: `${shots}/mk0312-9-stolpy.png` })
  // 1в. Сторис: фото → «✨ Подсказать» → рамка, элементы и текст по Книге бренда
  await mktTab(m, 'Сторис')
  await m.getByRole('button', { name: 'Собрать сторис' }).click()
  await m.locator('.storyed input[type=file]').setInputFiles(__dirname + '/chek.png')
  await m.locator('.storycanvas .ph').waitFor()
  await m.locator('.storytools').getByRole('button', { name: 'Ок', exact: true }).click()
  await m.locator('.storybar').getByRole('button', { name: 'Подсказать' }).click()
  await m.getByText(/Уличный регистр/).waitFor()
  assert.strictEqual(await m.locator('.storycanvas .ly').count(), 3)
  await m.waitForFunction(() => document.fonts.check('100px "AG Compacta"'))
  await noScroll(m); await shot(m, 'mk0312-8-story-podskazat')
  await m.locator('.storytop').getByRole('button', { name: '‹ Закрыть' }).click()
  // 2. «Съёмки»: доска → «Студия» → кто в кадре по идее → «Отправить сценарий в бот»
  await mktTab(m, 'Съёмки')
  await m.locator('.pltile.pk-studio').waitFor()
  await noScroll(m); await shot(m, 'mk0312-3-syomki-doska')
  await m.locator('.pltile.pk-studio').click()
  const dt = new Date(); dt.setDate(dt.getDate() + 1); const ds = dt.toLocaleDateString('sv-SE')
  await m.locator('.sheetbox input[type=date]').fill(ds)
  await m.locator('.sheetbox input[placeholder^="Время"]').fill('11:00')
  await m.getByLabel('Идея', { exact: true }).selectOption({ label: 'Руки художника под трендовый бит · Қазақша' })
  assert.ok(await m.locator('.sheetbox .chips button.on', { hasText: 'Куаныш Ахметов' }).isVisible(), 'кто в кадре подставился из идеи')
  await noScroll(m); await shot(m, 'mk0312-4-syomka-forma')
  await m.getByRole('button', { name: '📩 Отправить сценарий в бот' }).click()
  await m.getByText('В бот ушло: Куаныш Ахметов').waitFor()
  await m.getByRole('button', { name: 'Готово' }).click()
  const sid = +sql("SELECT id FROM mkt_shoots WHERE place_kind='studio' ORDER BY id DESC LIMIT 1")
  // Куаныш жмёт «Буду» в боте — на карточке «буду»
  sql(`UPDATE mkt_shoots SET cam_answers=jsonb_build_object('${ku}','yes') WHERE id=${sid}`)
  await m.locator('.shview').getByRole('button', { name: '📅 Неделя' }).click()
  await m.locator('.wkday .shcard', { hasText: 'Куаныш Ахметов · буду' }).waitFor()
  await noScroll(m); await shot(m, 'mk0312-5-nedelya')
  // 3. ПК: HEAD — «Медиа», «Идеи», «Съёмки» на весь экран
  const h = await open(b, 1000, 1440)
  await h.locator('nav, aside').getByRole('button', { name: 'Маркетинг' }).first().click().catch(async () => {
    await h.getByRole('button', { name: 'Ещё' }).click(); await h.getByRole('button', { name: 'Маркетинг', exact: true }).click() })
  await mktTab(h, 'Идеи'); await h.locator('.sercard').first().waitFor(); await shot(h, 'mk0312-pk-1-idei')
  // 4. Агент трендов: HEAD собирает подборку → карточки → 👍 / 👎 с причиной / «В идеи»
  await h.locator('.trends').getByRole('button', { name: 'Собрать сейчас' }).click()
  await h.locator('.trcard', { hasText: 'Подъём с пола на готовый мурал' }).waitFor({ timeout: 30000 })
  await h.locator('.trcard', { hasText: 'Подъём с пола' }).getByRole('button', { name: 'Нравится' }).click()
  await h.locator('.trcard.st-like').waitFor()
  const asmr = h.locator('.trcard', { hasText: 'ASMR мастерской' })
  await asmr.getByRole('button', { name: 'Не то' }).click(); await asmr.locator('input').fill('банально')
  await asmr.getByRole('button', { name: 'Убрать' }).click()
  await h.locator('.trcard', { hasText: 'ASMR мастерской' }).waitFor({ state: 'detached' })
  await h.locator('.trcard', { hasText: 'Хлопок' }).getByRole('button', { name: 'В идеи' }).click()
  await h.getByText('«Хлопок: было — стало» — в идеях, черновиком').waitFor()
  await h.locator('.mktidea', { hasText: 'Хлопок: было — стало' }).waitFor()
  if (sql("SELECT reason FROM mkt_trends WHERE title='ASMR мастерской'") !== 'банально') throw new Error('причина 👎 не сохранилась')
  await h.locator('.trends .chips').getByRole('button', { name: 'Все' }).click()
  await h.locator('.trcard').nth(2).getByText('Сценарий ▾').click()
  await shot(h, 'mk0312-pk-5-trendy')
  await mktTab(m, 'Идеи'); await m.locator('.trcard').first().waitFor(); await noScroll(m); await shot(m, 'mk0312-6-trendy')
  await mktTab(h, 'Съёмки'); await h.locator('.pltile').first().waitFor(); await shot(h, 'mk0312-pk-2-syomki')
  await h.locator('.shview').getByRole('button', { name: '📅 Неделя' }).click(); await h.locator('.weekgrid').waitFor(); await shot(h, 'mk0312-pk-3-nedelya')
  await mktTab(h, 'Медиа'); await h.locator('.mcounts').waitFor(); await shot(h, 'mk0312-pk-4-media')
  // 5. «Откуда заявки»: кодовое слово у публикации → бот засчитал заявку → «Итоги»
  const lp = await call(2700, '/mkt/posts', { title: 'Лофт-кафе до/после', plan_date: new Date().toLocaleDateString('sv-SE'), code: 'лофт' })
  assert.strictEqual(lp.code, 'ЛОФТ')
  sql(`INSERT INTO mkt_lead_src (entity, entity_id, post_id, code, channel) VALUES ('lead', 9001, ${lp.id}, 'ЛОФТ', 'instagram'), ('deal', 9002, ${lp.id}, 'ЛОФТ', 'whatsapp')`)
  await mktTab(h, 'Итоги'); await h.locator('.leadsrc .metatop', { hasText: 'ЛОФТ' }).waitFor()
  await h.locator('.leadsrc').screenshot({ path: `${shots}/mk0312-pk-6-otkuda-zayavki.png` })
  await mktTab(m, 'Контент-план'); await m.locator('.mktrow', { hasText: '«ЛОФТ» → заявок 2' }).waitFor()
  console.log('marketing_0312: ok')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })
