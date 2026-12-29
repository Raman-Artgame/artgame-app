// «Сводка недели» HEAD (HEAD 29.12): отдел продаж с рекомендациями, цифры, объекты; телефон и компьютер, ничего не уезжает вбок.
// Готовая неделя кладётся в head_digests — как после сборки по понедельникам. API — e2e/fake_api.py.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const sql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -qAt`, { input: q }).toString().trim()
const shots = process.env.SHOTS || '/var/tmp'
const fits = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)
const W = x => ({ leads: 14, deals: 3, won: 1, won_sum: 480000, lost: 2, lost_sum: 650000, calls: 9, missed: 2, lost_items: [], waits: 9, answered: 8, slow: 5, reply_med: 48, kp: 1, kp_sum: 480000, outside: 0, ...x })

;(async () => {
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'Раман Холопов' })
  const mon = sql("SELECT date_trunc('week', (now() AT TIME ZONE 'Asia/Almaty') - interval '7 days')::date")
  const it = (id, title, text) => ({ entity: 'deal', id, title, text })
  const data = { week: mon, span: '01.01–07.01', reply_min: 30, warn: '', team: [{ do: 'Новые лиды на время перевести на другого менеджера (Анна), пока Пётр не разберёт хвосты', why: 'провалов сейчас 4 против 0' }], mops: [
    { id: 1, name: 'Пётр Примеров', level: 'bad', verdict: 'нужен разговор', week: W({}), prev: W({ leads: 11, reply_med: 35, won: 2, won_sum: 900000 }),
      now: { fail: [it(1700, '', ''), it(1701, '', '')], wait: [], empty: [] }, month: { count: 2, net: 1200000, step: 0, next: { step: 1, from: 2000000, left: 800000 } }, good: ['закрыто сделок: 1 на 480 000 ₸'],
      advice: [{ level: 'bad', do: 'Сегодня же ответить брошенным клиентам', why: '2 клиента ждут дольше 24 ч', more: 0, items: [it(1700, 'ШКОЛА С ОЧЕНЬ ДЛИННЫМ НАЗВАНИЕМ НА ДВЕ СТРОКИ — АСТАНА', 'клиент ждёт ответа в WhatsApp · 26 ч'), it(1701, 'КАФЕ', 'заявка без ответа · 30 ч')] },
        { level: 'warn', do: 'Договориться: первый ответ клиенту — до 30 мин', why: 'дольше ждали 5 из 9 клиентов, обычно 48 мин', more: 0, items: [] }] },
    { id: 2, name: 'Анна Образцова', level: 'ok', verdict: 'справляется', week: W({ slow: 0, reply_med: 12, leads: null }), prev: W({ reply_med: 20 }), now: { fail: [], wait: [], empty: [] }, month: null, good: ['отвечает быстрее: 12 мин вместо 20 мин'], advice: [] }] }
  sql(`INSERT INTO head_digests (week, data) VALUES ('${mon}', $j$${JSON.stringify(data)}$j$)`)
  const d = sign(1000)
  for (const [name, viewport] of [['telefon', { width: 390, height: 844 }], ['pk', { width: 1440, height: 900 }]]) {
    const ctx = await b.newContext({ viewport, deviceScaleFactor: 2 })
    await ctx.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
    await ctx.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
    await ctx.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
    const p = await ctx.newPage()
    p.on('pageerror', e => { console.error('FAIL', e.message); process.exit(1) })
    await p.goto('http://127.0.0.1:4173/?go=digest')   // кнопка бота «Открыть сводку»
    const m = p.locator('.dgmop', { hasText: 'Пётр Примеров' })
    await m.waitFor()
    await m.locator('.sdpill', { hasText: 'нужен разговор' }).waitFor()
    await p.locator('.dgmop', { hasText: 'Анна' }).getByText('Менять ничего не нужно').waitFor()
    await m.locator('.dgadv [role=button]').first().click()
    await m.locator('.dgitem', { hasText: '№ 1700' }).waitFor()
    await m.getByRole('button', { name: 'Цифры недели' }).click()
    assert.match(await m.locator('.dgnums').innerText(), /Обычно отвечает за\s*48 мин\s*35 мин/)
    await p.waitForTimeout(500)
    await fits(p, name)
    await p.screenshot({ path: `${shots}/svodka-${name}.png`, fullPage: true })
    await ctx.close()
  }
  await b.close()
  console.log('OK: «Сводка недели» — рекомендации со сделками, цифры, телефон и компьютер')
})().catch(e => { console.error('FAIL', e.message); process.exit(1) })
