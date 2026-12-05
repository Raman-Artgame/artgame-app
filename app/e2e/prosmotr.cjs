const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
// Просмотр файлов (HEAD 03.12): «открывается отдельной вкладкой… везде сделать, чтобы нормально открывалось»
// Фото/чек/файл приложения открываются поверх страницы — и внутри окон, которые гасят всплытие клика; закрыть — «Закрыть», Esc, клик мимо.
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64')
const shots = process.env.SHOTS || '/var/tmp'

async function check(b, vp, tag) {
  const ctx = await b.newContext({ viewport: vp })
  const p = await ctx.newPage()
  const d = sign(1000)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.route('**/api/files/77/**', r => r.fulfill({ body: PNG, contentType: 'image/png' }))
  await p.goto('http://127.0.0.1:4173/')
  await p.locator('nav').waitFor()
  // окно поверх страницы (как карточка сделки): гасит всплытие клика, сверху — z-index 60
  await p.evaluate(() => {
    const box = document.createElement('div'); box.className = 'toolsov'; box.id = 'ov'
    box.addEventListener('click', e => e.stopPropagation())
    box.innerHTML = '<a id="ph" href="/api/files/77/content?exp=1&sig=x" target="_blank" rel="noreferrer"><img src="/api/files/77/thumb?exp=1&sig=x" width="80"></a>' +
      ' <a id="chek" href="/api/files/77/content?exp=1&sig=y" target="_blank" rel="noreferrer">чек</a>' +
      ' <a id="wa" href="https://wa.me/77000000000" target="_blank" rel="noreferrer">WhatsApp</a>'
    document.body.appendChild(box)
  })
  let tabs = 0; ctx.on('page', () => tabs++)
  for (const [id, close] of [['ph', 'btn'], ['chek', 'esc'], ['ph', 'outside']]) {
    await p.click('#' + id)
    const v = p.locator('.lightbox.viewer')
    await v.waitFor()
    assert.ok(await v.locator('img').count(), 'картинка в просмотре')
    // просмотр поверх окна, а не под ним
    const top = await p.evaluate(() => { const r = document.querySelector('.viewer .vbox').getBoundingClientRect(); const el = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return !!el.closest('.viewer') })
    assert.ok(top, 'просмотр сверху')
    if (id === 'ph' && close === 'btn') await p.screenshot({ path: `${shots}/prosmotr-${tag}.png` })
    if (close === 'btn') await v.getByRole('button', { name: 'Закрыть' }).click()
    else if (close === 'esc') await p.keyboard.press('Escape')
    else await p.mouse.click(5, 5)
    await v.waitFor({ state: 'detached' })
  }
  assert.strictEqual(tabs, 0, 'файл не ушёл в новую вкладку')
  // «Скачать» в просмотре — скачивание, не новый просмотр
  await p.click('#ph'); await p.locator('.lightbox.viewer').waitFor()
  const dl = p.waitForEvent('download', { timeout: 5000 }).then(() => true, () => false)
  await p.locator('.viewer').getByRole('button', { name: /Скачать/ }).click()
  assert.ok(await dl, 'Скачать — файлом')
  await p.keyboard.press('Escape')
  // все фото объекта галереей (HEAD 03.12: «чтобы все отображались… списком открывалось»): «3 из 8», стрелки, кнопки
  await p.evaluate(() => {
    const c = document.createElement('div'); c.className = 'card'; c.id = 'gal'
    c.innerHTML = '<div class="grid passph">' + [...Array(8)].map((_, i) => `<div class="ph"><a href="/api/files/77/content?exp=1&sig=g${i}" target="_blank" rel="noreferrer"><img src="/api/files/77/thumb?exp=1&sig=g${i}" width="60"></a></div>`).join('') + '</div>'
    document.getElementById('ov').appendChild(c)
  })
  await p.locator('#gal a').nth(2).click()
  const cnt = p.locator('.viewer .vcount')
  assert.strictEqual(await cnt.textContent(), '3 из 8')
  await p.keyboard.press('ArrowRight'); assert.strictEqual(await cnt.textContent(), '4 из 8')
  await p.locator('.viewer .vnav.prev').click(); await p.locator('.viewer .vnav.prev').click()
  assert.strictEqual(await cnt.textContent(), '2 из 8')
  if (tag === 'pk') await p.screenshot({ path: `${shots}/prosmotr-galereya.png` })
  await p.keyboard.press('Escape'); await p.locator('.lightbox.viewer').waitFor({ state: 'detached' })
  assert.strictEqual(tabs, 0)
  // чужая ссылка (WhatsApp) — как раньше, новой вкладкой
  const np = ctx.waitForEvent('page', { timeout: 5000 })
  await p.click('#wa'); await np
  // HEAD 04.12: ссылка на другой сайт без target (Битрикс, Диск) — тоже новой вкладкой, приложение остаётся на месте
  await p.evaluate(() => { const a = document.createElement('a'); a.id = 'bx'; a.href = 'https://artgame.bitrix24.kz/crm/deal/details/1701/'; a.textContent = 'Битрикс'; document.getElementById('ov').prepend(a) })
  const at = p.url()
  const np2 = ctx.waitForEvent('page', { timeout: 5000 })
  await p.click('#bx'); await np2
  assert.strictEqual(p.url(), at, 'приложение не ушло со страницы')
  await p.evaluate(() => document.getElementById('ov').remove())
  // HEAD 04.12: после обновления — тот же раздел, а не Пульт
  const nav = p.locator('nav')
  const want = tag === 'pk' ? 'Финансы' : 'Сделки'
  let mb = nav.getByRole('button', { name: new RegExp('^' + want) })
  if (!(await mb.count())) { await nav.locator('button').last().click(); mb = p.locator('.sheetbox').getByRole('button', { name: want, exact: true }) }
  await mb.first().click()
  const on = async () => (await p.locator('nav button.on').first().textContent()).replace(/\d+$/, '')
  const before = await on()
  await p.reload(); await p.locator('nav').waitFor(); await p.waitForTimeout(500)
  assert.strictEqual(await on(), before, 'после обновления тот же раздел')
  assert.ok(before !== 'Пульт')
  // открытая сделка после обновления — снова открыта
  await p.goto('http://127.0.0.1:4173/?go=deal:731'); await p.locator('nav').waitFor()
  await p.waitForTimeout(1500)
  const had = await p.evaluate(() => sessionStorage.getItem('artgame.open.deal'))
  await p.reload(); await p.locator('nav').waitFor(); await p.waitForTimeout(1500)
  assert.strictEqual(await p.evaluate(() => sessionStorage.getItem('artgame.open.deal')), had)
  assert.strictEqual(had, '731', 'карточка сделки запомнена')
  if (tag === 'pk') await p.screenshot({ path: `${shots}/posle-obnovleniya.png` })
  await ctx.close()
}

;(async () => {
  await fetch('http://127.0.0.1:8100/api/register', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(1000) }, body: JSON.stringify({ full_name: 'Раман HEAD' }) })
  const b = await chromium.launch()
  await check(b, { width: 1440, height: 900 }, 'pk')
  await check(b, { width: 390, height: 800 }, 'iphone')
  await b.close()
  console.log('prosmotr ok')
})().catch(e => { console.error(e); process.exit(1) })
