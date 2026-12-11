// Обход кабинета маркетинга (07.12): HEAD и каждая роль отдела, все вкладки «Маркетинга», 390 px.
// Ловит: горизонтальную прокрутку, ошибки консоли, ответы API 4xx/5xx, текст «Ошибка» на экране.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const shots = process.env.SHOTS || '/var/tmp'
async function tab(p, name) {
  const nav = p.locator('nav')
  const btn = nav.getByRole('button', { name, exact: true })
  if (await btn.waitFor({ timeout: 2000 }).then(() => true, () => false)) return btn.click()
  await nav.locator('button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}
const problems = []
;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'Раман Холопов' })
  const who = [['head', 1000]]
  let tg = 2800
  for (const job of ['lead', 'smm', 'stories', 'target', 'video']) {
    tg++
    const id = (await call(tg, '/register', { full_name: 'Маркетолог ' + job })).id
    await call(1000, `/people/${id}`, { role_code: 'marketer', zones: ['marketing'], mkt_job: job })
    who.push([job, tg])
  }
  for (const [name, id] of who) {
    const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1 })
    const p = await ctx.newPage()
    let cur = ''
    p.on('console', m => { if (m.type() === 'error') problems.push(`${name}/${cur}: console ${m.text().slice(0, 160)}`) })
    p.on('pageerror', e => problems.push(`${name}/${cur}: JS ${e.message.slice(0, 160)}`))
    p.on('response', r => { if (r.url().includes('/api/') && r.status() >= 400) problems.push(`${name}/${cur}: ${r.status()} ${r.url().replace(/.*\/api/, '')}`) })
    const d = sign(id)
    await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
    await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
    await p.goto('http://127.0.0.1:4173/')
    await p.locator('nav, aside').first().waitFor()
    const nav = await p.locator('nav button').allInnerTexts()
    console.log(name, 'МЕНЮ:', nav.map(s => s.replace(/\s+/g, ' ').trim()).join(' | '))
    await tab(p, 'Маркетинг')
    await p.locator('.mktnav').waitFor()
    const tabs = (await p.locator('.mktnav').locator('button').allInnerTexts()).map(s => s.replace(/\s*\d+$/, '').trim())
    console.log(name, 'ВКЛАДКИ:', tabs.join(' | '))
    for (const [i, t] of tabs.entries()) {
      cur = t
      await p.locator('.mktnav').locator('button').nth(i).click()
      await p.waitForTimeout(900)
      const sw = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth)
      if (sw > 1) problems.push(`${name}/${t}: горизонтальная прокрутка ${sw}px`)
      const err = await p.locator('text=/Ошибка|ошибка|Error|undefined|NaN/').count()
      if (err) problems.push(`${name}/${t}: на экране «${(await p.locator('text=/Ошибка|ошибка|Error|undefined|NaN/').first().innerText()).slice(0, 100)}»`)
      // подвкладки внутри (второй ряд .segf)
      const subs = await p.locator('.segf').count()
      await p.screenshot({ path: `${shots}/${name}-${String(i).padStart(2, '0')}-${t.replace(/[^\wа-яё]+/gi, '_')}.png`, fullPage: true })
      if (subs > 1) console.log(`  ${name}/${t}: подвкладки: ${(await p.locator('.segf').nth(1).locator('button').allInnerTexts()).join(' | ')}`)
    }
    await ctx.close()
  }
  console.log('\nПРОБЛЕМЫ:', problems.length); for (const x of [...new Set(problems)]) console.log(' -', x)
  await b.close()
})().catch(e => { console.error(String(e).slice(0,200)); for (const x of [...new Set(problems)]) console.log(' -', x); process.exit(1) })
