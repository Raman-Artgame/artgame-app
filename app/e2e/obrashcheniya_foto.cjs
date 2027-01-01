// Обращения со скриншотами и несколько контактов сделки (Ануар, «да» HEAD 03.12).
// 1) МОП в «Кабинете» пишет обращение и прикладывает 2 скриншота → видит миниатюры у себя; HEAD видит их в «Пульте»,
//    отвечает — ответ и картинки у МОП. 2) Карточка сделки 1601: основной контакт + «Ещё контакты» из Битрикса;
//    «+ Контакт» пишет в Битрикс новый контакт и привязывает к сделке (crm.deal.contact.add), основной не меняется.
// Ширина iPhone и компьютер.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const bxCalls = async () => (await fetch(API + '/_e2e/bx_calls')).json()
const shots = process.env.SHOTS || '/var/tmp'
const noScroll = async p => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'нет прокрутки вбок')
const PNG = __dirname + '/chek.png'

async function open(b, id, vp) {
  const ctx = await b.newContext({ viewport: vp, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173/')
  await p.locator('nav button').first().waitFor()
  return p
}
const tab = (p, name) => p.locator('nav').getByRole('button', { name: new RegExp('^' + name) }).click()

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const m = await call(6000, '/register', { full_name: 'Ануар Минкеев' })
  await call(1000, `/people/${m.id}`, { role_code: 'mop', zones: ['sales'], bitrix_user_id: 4565 })
  const IPH = { width: 390, height: 844 }, PC = { width: 1440, height: 900 }

  // 1. Обращение с двумя скриншотами
  const s = await open(b, 6000, IPH)
  await tab(s, 'Кабинет')
  const fb = s.locator('.fb', { hasText: 'Написать обращение' })
  await fb.getByRole('button', { name: 'Написать', exact: true }).click()
  await fb.getByRole('button', { name: /Доработка/ }).click()
  await fb.getByPlaceholder(/Где/).fill('Сделка')
  await fb.locator('textarea').fill('Добавить в карточку сделки несколько контактов')
  await fb.locator('input[type=file]').setInputFiles([PNG, PNG])
  await fb.locator('.fbatt img').nth(1).waitFor()
  assert.match(await fb.getByRole('button', { name: /Скриншот или фото/ }).textContent(), /ещё 3/)
  await fb.scrollIntoViewIfNeeded()
  await s.screenshot({ path: `${shots}/obr-1-forma-iphone.png`, fullPage: true })
  await noScroll(s)
  await fb.getByRole('button', { name: 'Отправить' }).click()
  const row = fb.locator('.fbrow', { hasText: 'несколько контактов' })
  await row.locator('.fbfiles img').nth(1).waitFor()

  // HEAD в «Пульте» видит картинки и отвечает
  for (const [vp, tag] of [[IPH, 'iphone'], [PC, 'pk']]) {
    const hp = await open(b, 1000, vp)
    await hp.locator('.qrow', { hasText: 'Обращения команды' }).click()   // HEAD 08.12: на Пульте — строкой, ответ внутри
    const fbc = hp.locator('.fb').first()
    const r = fbc.locator('.fbrow', { hasText: 'несколько контактов' })
    await r.locator('.fbfiles img').nth(1).waitFor()
    const src = await r.locator('.fbfiles a').first().getAttribute('href')
    assert.strictEqual((await fetch('http://127.0.0.1:8100' + src)).status, 200, 'картинка открывается целиком')
    await r.scrollIntoViewIfNeeded()
    await hp.screenshot({ path: `${shots}/obr-2-head-${tag}.png` })
    await noScroll(hp)
    if (tag === 'pk') {
      await r.locator('textarea').fill('Сделано, будет на test сегодня')
      await r.getByRole('button', { name: 'Готово' }).click()
      await r.waitFor({ state: 'detached' })
    }
    await hp.context().close()
  }
  await s.reload(); await tab(s, 'Кабинет')
  const done = s.locator('.fbrow', { hasText: 'несколько контактов' })
  await done.locator('.fbans', { hasText: 'Сделано' }).waitFor()
  assert.strictEqual(await done.locator('.fbfiles img').count(), 2)
  await done.scrollIntoViewIfNeeded()
  await s.screenshot({ path: `${shots}/obr-3-otvet-iphone.png` })

  // 2. Несколько контактов в карточке сделки
  for (const [vp, tag] of [[IPH, 'iphone'], [PC, 'pk']]) {
    const p = await open(b, 6000, vp)
    await tab(p, 'Сделки')
    await p.locator('.card input[placeholder^="Номер"]').fill('1601')
    await p.locator('.kc', { hasText: '№ 1601' }).first().click()
    const mc = p.locator('.morecont')
    await mc.locator('.mcrow', { hasText: 'Бауыржан' }).waitFor()
    assert.match(await mc.textContent(), /Ещё контакты · [12].*Бауыржан · завхоз.*\+77017770000/)
    if (tag === 'iphone') {
      await mc.getByRole('button', { name: '+ Контакт' }).click()
      await mc.getByPlaceholder('Имя').fill('Дана')
      await mc.getByPlaceholder(/^\+7/).fill('+7 701 555 00 11')
      await mc.getByPlaceholder(/Кто он/).fill('дизайнер клиента')
      await mc.scrollIntoViewIfNeeded()
      await p.screenshot({ path: `${shots}/kont-1-forma-iphone.png` })
      await mc.getByRole('button', { name: 'Добавить в сделку' }).click()
      await p.getByText('Контакт добавлен в сделку в Битриксе.').waitFor()
      await mc.locator('.mcrow', { hasText: 'Дана' }).waitFor()
      await mc.getByRole('button', { name: '+ Контакт' }).waitFor()   // форма закрылась сама
      const calls = (await bxCalls()).map(c => c.method)
      assert.ok(calls.includes('crm.deal.contact.add') && calls.includes('crm.contact.add'))
      assert.ok(!(await bxCalls()).some(c => c.method === 'crm.deal.update' && 'CONTACT_ID' in c.params.fields), 'основной контакт не трогаем')
    }
    await mc.locator('.mcrow', { hasText: 'Дана' }).waitFor()
    await mc.scrollIntoViewIfNeeded()
    await p.screenshot({ path: `${shots}/kont-2-spisok-${tag}.png` })
    await noScroll(p)
    await p.context().close()
  }
  await b.close()
  console.log('obrashcheniya_foto: ok')
})().catch(e => { console.error(e); process.exit(1) })
