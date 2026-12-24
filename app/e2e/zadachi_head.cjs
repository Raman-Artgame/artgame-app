// «Задачи от HEAD» (HEAD 22.12: «дедлайны, процессы, фотографии»): Глеб оформил с шагами → HEAD сумма и срок → шаги с фото,
// комментарии, перенос срока → сдал с фото → вернул с правкой → принял. Раздел есть только у того, кому включена галочка.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const fs = require('fs')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api', APP = 'http://127.0.0.1:4173/'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const shots = process.env.SHOTS || '/mnt/project-files/app-core/screens/2026-12-22-zadachi-ot-head'
fs.mkdirSync(shots, { recursive: true })
// фото для примера: PHOTOS=папка с eskiz.jpg, maket.jpg, itog.jpg; без неё — e2e/chek.png
const pic = n => process.env.PHOTOS ? `${process.env.PHOTOS}/${n}.jpg` : __dirname + '/chek.png'
const day = n => new Date(Date.now() + n * 864e5 + 5 * 36e5).toISOString().slice(0, 10)
const fits0 = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)

// и внутри карточки: фото — миниатюрой, ничего не шире карточки
const fits = async (p, what) => { await fits0(p, what)
  const bad = await p.evaluate(() => { const c = document.querySelector('.card.xtasks'), r = c.getBoundingClientRect().right
    return [...c.querySelectorAll('*')].filter(e => e.getBoundingClientRect().right > r + 1).map(e => e.className || e.tagName).slice(0, 5) })
  assert.deepStrictEqual(bad, [], `${what}: шире карточки`) }
const shot = async (p, card, n) => { await p.addStyleTag({ content: 'nav,.navhint{visibility:hidden}' }); await card.screenshot({ path: `${shots}/${n}.png` }) }

async function open(b, id, width = 390, path = '') {
  const ctx = await b.newContext({ viewport: { width, height: width > 500 ? 900 : 844 }, deviceScaleFactor: 2, locale: 'ru-RU' })
  const p = await ctx.newPage()
  p.setDefaultTimeout(12000)
  p.on('dialog', d => d.accept())
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto(APP + path)
  return p
}

;(async () => {
  await call(1000, '/register', { full_name: 'HEAD' })
  const g = await call(7302, '/register', { full_name: 'Gleb Fokin' })
  await call(1000, `/people/${g.id}`, { role_code: 'lead_designer', zones: [], extra_tasks: true })
  const m = await call(7303, '/register', { full_name: 'Малика Тестова' })
  await call(1000, `/people/${m.id}`, { role_code: 'designer_asst', zones: ['design'] })
  const b = await chromium.launch()
  const no = await open(b, 7303)
  await no.locator('nav button').first().waitFor()
  assert.strictEqual(await no.locator('nav').getByText('Задачи от HEAD').count(), 0, 'без галочки раздела нет')

  const me = await open(b, 7302)
  await me.locator('nav').getByRole('button', { name: 'Задачи от HEAD' }).click()
  const x = me.locator('.card.xtasks')
  await x.getByRole('button', { name: '+ Новая задача' }).click()
  await x.getByPlaceholder('Что сделать (коротко)').fill('Вывеска для шоурума')
  await x.getByPlaceholder(/Описание/).fill('Световая вывеска 3×1 м над входом: логотип и неоновый контур. Нужен макет для подрядчика.')
  await x.locator('input[type=date]').fill(day(3))
  await x.getByPlaceholder(/Шаги/).fill('Замер места\nЭскиз на согласование\nМакет в печать\nПередать подрядчику')
  await fits(me, 'форма')
  await shot(me, x, '1-gleb-novaya')
  await x.getByRole('button', { name: 'Отправить HEAD' }).click()
  await x.getByText('ждёт HEAD').waitFor()
  const id = (await call(7302, '/xtasks/my')).items[0].id

  const h = await open(b, 1000, 390, `?go=xt:${id}`)   // кнопка бота «Открыть» — сразу эта задача
  const y = h.locator('.card.xtasks')
  const take = y.getByRole('button', { name: 'Беру в работу' })
  await take.waitFor()
  assert.ok(await take.isDisabled(), 'без суммы нельзя')
  await y.locator('input[type=number]').fill('30000')
  await fits(h, 'HEAD, сумма')
  await shot(h, y, '2-head-summa-srok')
  await take.click()
  await y.getByText('в работе', { exact: true }).waitFor()

  await me.goto(APP + `?go=xt:${id}`)
  const step = n => x.getByRole('button', { name: 'Сделано: ' + n })
  await step('Замер места').click()
  await x.getByText('1 из 4', { exact: false }).first().waitFor()
  await x.getByRole('button', { name: 'Фото к шагу: Эскиз на согласование' }).click()
  await x.locator('.xsec input[type=file]').first().setInputFiles(pic('eskiz'))
  await x.locator('.xstep .fbfiles img').first().waitFor()
  await step('Эскиз на согласование').click()
  await x.getByText('2 из 4', { exact: false }).first().waitFor()
  await x.getByPlaceholder('Комментарий').fill('Неон делаем белый или красный, как в логотипе?')
  await x.getByRole('button', { name: 'Написать' }).click()
  await x.locator('.xmsg').first().waitFor()
  await call(1000, `/xtasks/${id}/comment`, { text: 'Красный, как в логотипе.', client_uid: crypto.randomUUID() })
  await me.reload()
  await x.locator('.xhead').click()
  await x.getByText('Красный, как в логотипе.').waitFor()
  await fits(me, 'задача в работе')
  await shot(me, x, '3-gleb-v-rabote')

  await x.getByText('Попросить перенести срок').click()
  await x.locator('.xform input[type=date]').fill(day(5))
  await x.getByPlaceholder('Почему нужен другой срок').fill('Подрядчик ответит только в пятницу')
  await x.getByRole('button', { name: 'Отправить HEAD' }).click()
  await x.getByText(/ждёт решения HEAD/).waitFor()
  await h.goto(APP + `?go=xt:${id}`)
  await y.getByText(/Просит перенести срок/).first().waitFor()
  await fits(h, 'HEAD, перенос')
  await shot(h, y, '4-head-perenos')
  await y.getByRole('button', { name: 'Перенести', exact: true }).click()
  await y.locator('.xev').filter({ hasText: 'Перенёс срок' }).waitFor()

  await me.goto(APP + `?go=xt:${id}`)
  await x.getByRole('button', { name: 'Готово', exact: true }).click()
  await x.getByPlaceholder('Что сделано').fill('Макет готов, файлы переданы подрядчику')
  const pass = x.getByRole('button', { name: 'Сдать на проверку' })
  assert.ok(await pass.isDisabled(), 'без фото сдать нельзя')
  await x.locator('.xform input[type=file]').setInputFiles(pic('maket'))
  await x.locator('.xform .fbatt').waitFor()
  await pass.click()
  await x.getByText('на проверке', { exact: true }).waitFor()

  await h.goto(APP + `?go=xt:${id}`)
  await y.getByRole('button', { name: /Принять/ }).waitFor()
  await fits(h, 'HEAD, приёмка')
  await shot(h, y, '5-head-proverka')
  await y.getByPlaceholder('Комментарий').first().fill('Логотип сделай крупнее')
  await y.getByRole('button', { name: 'Вернуть с правкой' }).click()
  await y.locator('.xhead .tag').filter({ hasText: 'вернул с правкой' }).waitFor()

  await me.goto(APP + `?go=xt:${id}`)
  await x.locator('.paynote').filter({ hasText: 'Логотип сделай крупнее' }).waitFor()
  await x.getByRole('button', { name: 'Готово', exact: true }).click()
  await x.getByPlaceholder('Что сделано').fill('Увеличил логотип на 20%')
  await x.locator('.xform input[type=file]').setInputFiles(pic('itog'))
  await x.locator('.xform .fbatt').waitFor()
  await x.getByRole('button', { name: 'Сдать на проверку' }).click()
  await x.getByText('на проверке', { exact: true }).waitFor()
  await h.goto(APP + `?go=xt:${id}`)
  await y.getByRole('button', { name: /Принять/ }).click()
  await y.locator('.xhead .tag').filter({ hasText: 'принято' }).waitFor()
  await me.goto(APP + `?go=xt:${id}`)
  await x.locator('.xhead .tag').filter({ hasText: 'принято' }).waitFor()
  await fits(me, 'принято')
  await shot(me, x, '6-gleb-prinyato')

  // компьютер: список — просроченная красным, вторая в работе
  const t2 = await call(1000, '/xtasks', { person_id: g.id, title: 'Макет наклеек для кейсов', amount: 15000, due: day(1), steps: ['Вёрстка', 'Печать'] })
  const t3 = await call(1000, '/xtasks', { person_id: g.id, title: 'Обложка каталога', amount: 20000, due: day(2) })
  assert.ok(t2.id && t3.id)

  // длинные названия (HEAD 24.12: «уходят в сторону»): переносятся, статус и полоса шагов — внутри карточки, у HEAD и у сотрудника
  await call(7302, '/xtasks', { title: 'Вызов мастера мебельщика на студию и в шоп + изготовление стеллажей', due: day(0) })
  await call(7302, '/xtasks', { title: 'Каталог изображений для обучения ИИ уровням сложности росписи', due: day(0), steps: ['Собрать', 'Разметить', 'Проверить'] })
  await call(7302, '/xtasks', { title: 'Установка SSD-накопителей и обслуживание компьютеров https://example.com/ochen-dlinnaya-ssylka-bez-probelov-na-tovar', due: day(4) })
  for (const w of [440, 390, 360]) for (const [who, pid, path] of [['HEAD', 1000, ''], ['Глеб', 7302, '?go=xt']]) {
    const q = await open(b, pid, w, path)
    const c = q.locator('.card.xtasks')
    await c.getByText(/Каталог изображений/).waitFor()
    await fits(q, `длинные названия, ${who}, ${w}`)
    if (w === 390) await shot(q, c, `8-dlinnye-${pid === 1000 ? 'head' : 'gleb'}`)
    await q.context().close()
  }
  execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -q`, { input: `UPDATE extra_tasks SET due = current_date - 2 WHERE id=${t2.id};` })
  const pc = await open(b, 7302, 1440, `?go=xt:${t3.id}`)
  await pc.locator('.xtask.late').getByText(/просрочено/).waitFor()
  await fits(pc, 'компьютер')
  await pc.screenshot({ path: `${shots}/7-gleb-pk.png` })
  await b.close()
  console.log('zadachi_head ok')
})().catch(e => { console.error(e); process.exit(1) })
