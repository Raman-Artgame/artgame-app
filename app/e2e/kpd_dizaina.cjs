// КПД дизайна (HEAD 05.12): Малика отмечает рабочий день, в конце — отчёт строками (подсказка из ленты) + скрин;
// HEAD видит отчёт в «Проверке» и сводку «Команда» → «КПД» (Глеб со сверхурочными и флагами, Малика без).
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const fs = require('fs')
const assert = require('assert')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const shots = process.env.SHOTS || '/mnt/project-files/app-core/screens/2026-12-05-kpd-dizaina'
fs.mkdirSync(shots, { recursive: true })
const psql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -q`, { input: q })
const fits = async (p, what) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${what}: ничего не уезжает вбок`)
const V = { 'shift.hours': 10, 'pay.design.lead.month': 300000, 'pay.design.lead.day_hours': 9, 'pay.design.lead.overtime_hour': 1500, 'pay.final_day': 5 }

async function open(b, id, width = 390) {
  const ctx = await b.newContext({ viewport: { width, height: width > 500 ? 900 : 844 }, deviceScaleFactor: 2 })
  const p = await ctx.newPage()
  const d = sign(id)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Т' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('https://fonts.googleapis.com/**', r => r.fulfill({ body: '', contentType: 'text/css' }))
  await p.goto('http://127.0.0.1:4173/')
  return p
}
async function tab(p, name) {
  const nav = p.locator('nav')
  const re = new RegExp(`^${name}\\s*\\d*$`)
  await nav.locator('button').first().waitFor()
  if (await nav.getByRole('button', { name: re }).waitFor({ timeout: 1500 }).then(() => true, () => false)) return nav.getByRole('button', { name: re }).click()
  await nav.locator('button').last().click()
  await p.locator('.sheetbox').getByRole('button', { name, exact: true }).click()
}

;(async () => {
  const vals = Object.fromEntries(Object.entries(V).map(([k, v]) => [k, { value: String(v), status: 'Утверждено', who: 'head', changed: '05.12.2026' }]))
  psql(`INSERT INTO constants_versions (checksum, values) VALUES (md5(random()::text), '${JSON.stringify(vals)}');`)
  await call(1000, '/register', { full_name: 'HEAD' })
  psql(`UPDATE shifts SET status='cancelled' WHERE person_id IN (SELECT id FROM people WHERE tg_id IN (7311, 7312));
        UPDATE design_tasks SET status='cancelled' WHERE designer_id IN (SELECT id FROM people WHERE tg_id IN (7311, 7312));`)   // повторный прогон
  const m = await call(7311, '/register', { full_name: 'Малика Тестова' })
  await call(1000, `/people/${m.id}`, { role_code: 'designer_asst', zones: ['design'] })
  const g = await call(7312, '/register', { full_name: 'Глеб Кпд' })
  await call(1000, `/people/${g.id}`, { role_code: 'lead_designer', zones: ['design'] })
  const ym = new Date().toISOString().slice(0, 7)
  // Глеб: два прошлых дня этого месяца с отчётами — 11 ч (сверх 2 ч) и 9 ч
  const rep1 = [{ kind: 'deal', ref: 1765, title: '№1765 Школа №12', hours: 5, note: 'Эскиз холла, 2 варианта' }, { kind: 'head', hours: 4, note: 'Вывеска для шоурума по задаче HEAD' },
    { kind: 'other', hours: 2, note: 'Звонок поставщику плёнки, почта' }]
  const rep2 = [{ kind: 'deal', ref: 1765, title: '№1765 Школа №12', hours: 3, note: 'Правки по холлу' }, { kind: 'deal', ref: 1801, title: '№1801 Кофейня', hours: 6, note: 'Эскиз фасада, файлы в печать' }]
  psql(`INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at, status, kind, task, work_done, role_code, report)
        VALUES (gen_random_uuid(), ${g.id}, 0, 'design', '${ym}-01 10:00+05', '${ym}-01 21:00+05', 'approved', 'workshop', 'Рабочий день', 'день', 'lead_designer', '${JSON.stringify(rep1)}'),
               (gen_random_uuid(), ${g.id}, 0, 'design', '${ym}-02 10:00+05', '${ym}-02 19:00+05', 'approved', 'workshop', 'Рабочий день', 'день', 'lead_designer', '${JSON.stringify(rep2)}');
        INSERT INTO design_tasks (deal_id, deal_title, title, stage, designer_id, created_by, deadline, approved_at, rounds)
        VALUES (1765, 'Школа №12', 'холл', 'done', ${g.id}, ${g.id}, '${ym}-03', '${ym}-02 18:00+05', 1);`)
  const a = await call(7313, '/register', { full_name: 'Дана Кпд' })
  await call(1000, `/people/${a.id}`, { role_code: 'artist', zones: ['mural'] })
  psql(`UPDATE shifts SET status='cancelled' WHERE person_id=${a.id};
        INSERT INTO objects (id, title, city) VALUES (88731, 'Кофейня e2e', 'Астана') ON CONFLICT DO NOTHING;
        INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, ended_at, status, kind, work_done, area_m2, plan_m2, cur_stars, role_code)
        VALUES (gen_random_uuid(), ${a.id}, 88731, 'mural', '${ym}-01 09:00+05', '${ym}-01 21:00+05', 'approved', 'work', 'фон', 6, 8, 3, 'artist'),
               (gen_random_uuid(), ${a.id}, 88731, 'mural', '${ym}-02 09:00+05', '${ym}-02 19:00+05', 'approved', 'work', 'контур', 8, 8, 3, 'artist');`)
  // Малика: день начат 8 ч назад; в приложении — ИИ-эскиз и файл по 1801, потом пусто
  // HEAD 22.12: новый день дизайнер не начнёт — этот начат раньше, его ещё можно закончить
  psql(`INSERT INTO shifts (client_uid, person_id, object_id, zone_code, started_at, status, kind, task, role_code)
        VALUES (gen_random_uuid(), ${m.id}, 0, 'design', now() - interval '8 hours', 'open', 'workshop', 'Рабочий день', 'designer_asst');`)
  psql(`INSERT INTO audit_log (at, person_id, action, entity, entity_id, data) VALUES
        (now() - interval '7.5 hours', ${m.id}, 'design_ai_sketch', 'x', '1', '{"deal": 1801}'),
        (now() - interval '6 hours', ${m.id}, 'file_add', 'files', '1', '{"kind": "design", "object": 1801}');`)
  const b = await chromium.launch()
  const me = await open(b, 7311)
  await tab(me, 'Смена')
  const rep = me.locator('.dzrep')
  await rep.locator('.dzrow').first().waitFor()
  await me.getByText('В приложении пусто').waitFor()
  assert.ok((await rep.innerText()).includes('ИИ-эскиз'))
  await rep.locator('.dzrow input').last().fill('Эскиз фасада, правки по цвету')
  await rep.getByRole('button', { name: '+ Строка' }).click()
  const last = rep.locator('.dzrow').last()
  await last.locator('select').first().selectOption('other')
  await last.locator('input').last().fill('Разбор референсов в Pinterest, обед')
  await me.locator('.dzrep input[type=file]').setInputFiles(__dirname + '/chek.png')
  await rep.locator('.fbatt').first().waitFor()
  await fits(me, 'Малика, отчёт дня')
  await me.locator('.card', { has: rep }).screenshot({ path: `${shots}/1-malika-otchet-dnya.png` })
  const btn = me.getByRole('button', { name: 'Закончить и отправить на проверку' })
  assert.ok(await btn.isEnabled(), 'кнопка открыта: часы расписаны и есть скрин')
  await btn.click()
  await me.getByText(/ушла на проверку|Сохранено на телефоне/).waitFor()
  // HEAD: «Проверка» — строки отчёта и скрин
  const h = await open(b, 1000)
  await tab(h, 'Проверка')
  await h.locator('summary', { hasText: 'Ждут оценки куратора' }).click()   // Малику сначала оценивает Главный дизайнер
  const item = h.locator('.row').filter({ hasText: 'Малика Тестова' }).filter({ hasText: 'Прочее' }).last()
  await item.waitFor()
  assert.ok((await item.innerText()).includes('Эскиз фасада'), await item.innerText())
  await item.screenshot({ path: `${shots}/2-head-proverka-otchet.png` })
  // HEAD: «Команда» → «КПД»
  await tab(h, 'Команда')
  await h.getByRole('button', { name: 'КПД', exact: true }).click()
  // «Вся команда»: художник с двумя сменами (одна 12 ч, КПД и звёзды из смен)
  const tm = h.locator('.card.tkpd').filter({ hasText: 'Дана Кпд' })
  await tm.waitFor()
  const tt = (await tm.innerText()).replace(/\u00a0/g, ' ')
  assert.ok(tt.includes('КПД 88%') && tt.includes('★ 3') && tt.includes('сверх 10 ч: 2'), tt)
  await fits(h, 'HEAD, КПД команды')
  await h.locator('main, .wrap').first().screenshot({ path: `${shots}/6-head-kpd-komanda.png` }).catch(() => h.screenshot({ path: `${shots}/6-head-kpd-komanda.png`, fullPage: true }))
  await h.locator('.segf').getByRole('button', { name: 'Дизайн', exact: true }).click()
  const gl = h.locator('.card.dzkpd').filter({ hasText: 'Глеб Кпд' })
  await gl.waitFor()
  const t = (await gl.innerText()).replace(/ /g, ' ')
  assert.ok(t.includes('20') && t.includes('сверхурочных') && t.includes('Задача HEAD 4'), t)
  await gl.locator('summary', { hasText: 'По дням' }).click()
  await fits(h, 'HEAD, КПД')
  await h.screenshot({ path: `${shots}/3-head-kpd.png`, fullPage: true })
  await gl.screenshot({ path: `${shots}/4-head-kpd-gleb.png` })
  const ml = h.locator('.card.dzkpd').filter({ hasText: 'Малика Тестова' })
  assert.ok(!(await ml.innerText()).includes('сверхурочных'), 'у Малики сверхурочных нет')
  await ml.screenshot({ path: `${shots}/5-head-kpd-malika.png` })
  await b.close()
  console.log('kpd_dizaina ok')
})().catch(e => { console.error(e); process.exit(1) })
