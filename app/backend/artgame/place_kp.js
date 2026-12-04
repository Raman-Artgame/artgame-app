/* ARTGAME: конструктор КП в месте МОП — режим «Своё КП» и PDF без сети (HEAD 04.12).
   «Своё КП»: человек сам вписывает позиции, единицы и цены; шаблон ARTGAME и фото подставляются, а всё, чего человек
   не вписал (техника, материалы, сроки, «под ключ», «что входит в стоимость», эскиз до старта), из КП убирается.
   Страницу места не перепаковываем: правим собранные листы КП на лету (сеттер innerHTML у .pagewrap/.pg)
   и собираем PDF сами из готовых листов — html2canvas и jsPDF уже на странице, без сети берутся из кэша планшета (sw.js). */
(function () {
  var MKEY = 'artgame.kp.mode', IKEY = 'artgame.kp.inc'
  var UNITS = ['м²', 'шт.', 'пог. м', 'услуга', 'компл.']
  var mem = function (k, v) { try { if (v === undefined) return localStorage.getItem(k) || ''; localStorage.setItem(k, v) } catch (e) { return '' } }
  var own = mem(MKEY) === 'own'
  var units = []

  // ---------- листы КП: убрать то, чего человек не вписал ----------
  var d = Object.getOwnPropertyDescriptor(Element.prototype, 'innerHTML')
  if (d && d.set) Object.defineProperty(Element.prototype, 'innerHTML', {
    configurable: true, enumerable: d.enumerable, get: d.get,
    set: function (v) {
      d.set.call(this, v)
      if (!own || !this.classList || !(this.classList.contains('pagewrap') || this.classList.contains('pg'))) return
      try { fix(this) } catch (e) { if (window.console) console.warn('КП: своё КП', e) }
    },
  })

  var $ = function (id) { return document.getElementById(id) }
  var val = function (id) { var e = $(id); return e ? String(e.value || '').trim() : '' }
  var T = function (el) { return (el.textContent || '').replace(/\s+/g, ' ').trim() }
  var esc = function (s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c] }) }
  function leaf(root, text) {   // элемент, чей собственный текст ровно text
    var all = root.querySelectorAll('div,span,th,td,p'), out = []
    for (var i = 0; i < all.length; i++) if (!all[i].children.length && T(all[i]) === text) out.push(all[i])
    return out
  }
  function up(el, n) { while (el && n-- > 0) el = el.parentElement; return el }
  function rm(el) { if (el && el.parentNode) el.parentNode.removeChild(el) }
  var has = function (slot) { var l = document.querySelector('input[data-slot="' + slot + '"]'); return !!(l && l.closest('label') && l.closest('label').classList.contains('has')) }
  function skip2() { return !has('img1') && !has('img2') && !has('img3') && !val('concept') && !val('desc') }
  function incLines() { var t = $('agInc'); return (t ? t.value : mem(IKEY)).split('\n').map(function (x) { return x.trim() }).filter(Boolean) }
  function itemUnits() {
    var rows = document.querySelectorAll('#items .item'), out = []
    for (var i = 0; i < rows.length; i++) {
      var q = rows[i].querySelector('[data-f="qty"]'), p = rows[i].querySelector('[data-f="price"]')
      if (q && p && parseFloat(String(q.value).replace(',', '.')) * parseFloat(String(p.value).replace(/\s/g, '').replace(',', '.')) > 0) out.push(units[i] || 'шт.')
    }
    return out
  }

  function fix(host) {
    var page = host.classList.contains('pagewrap') ? host.querySelector('.pg > div') : host.firstElementChild
    if (!page) return
    var text = T(page), s2 = skip2()
    if (host.classList.contains('pagewrap')) host.style.display = ''
    if (text.indexOf('КОММЕРЧЕСКОЕ') >= 0) p1(page, s2)
    else if (text.indexOf('Эскиз и визуализация') >= 0) {
      if (s2) { host.setAttribute('data-agskip', '1'); if (host.classList.contains('pagewrap')) host.style.display = 'none'; return }
      host.removeAttribute('data-agskip'); p2(page)
    } else if (text.indexOf('О нас') >= 0 && s2) renum(page, '03', '02')
    if (s2) leaf(page, '01 / 03').forEach(function (e) { e.textContent = '01 / 02' })
    setTimeout(note, 0)
  }
  // подпись над превью: сколько листов и чего не хватает — без «главной визуализации» (в своём КП она не обязательна)
  function note() {
    var h = document.querySelector('#kpgen .pv-head span'); if (h) h.textContent = 'Превью · ' + (skip2() ? 2 : 3) + ' листа A4'
    var n = $('pvNote'); if (n) n.textContent = n.textContent.replace(/,?\s*главная визуализация/, '').replace(/^Не заполнено:\s*$/, 'Всё заполнено')
  }
  function renum(page, a, b) {
    leaf(page, a + ' / 03').forEach(function (e) { e.textContent = b + ' / 02' })
    leaf(page, a).forEach(function (e) { e.textContent = b })
  }

  function p1(page, s2) {
    var ths = page.querySelectorAll('thead th')
    for (var i = 0; i < ths.length; i++) {
      var t = T(ths[i])
      if (/^КОЛ-ВО/.test(t)) ths[i].textContent = 'КОЛ-ВО'
      else if (/^ЦЕНА ЗА/.test(t)) ths[i].textContent = 'ЦЕНА, ₸'
    }
    var tr = page.querySelectorAll('tbody tr'), us = itemUnits(), k = 0
    for (var j = 0; j < tr.length; j++) {
      var td = tr[j].children
      if (td.length >= 5 && T(td[2])) { td[2].textContent = T(td[2]) + ' ' + (us[k] || ''); td[2].style.whiteSpace = 'nowrap'; k++ }
    }
    // плашки над таблицей: площадь — только если всё в м²; срок — если вписан; «Под ключ» — никогда
    var allM2 = us.length && us.every(function (u) { return u === 'м²' })
    var chip = function (label) { var l = leaf(page, label)[0]; return l ? l.parentElement : null }
    var grid = null
    ;[['площадь', !allM2], ['срок работ', !val('days')], ['эскиз, материалы, работа', true]].forEach(function (x) {
      var c = chip(x[0]); if (c) { grid = c.parentElement; if (x[1]) rm(c) }
    })
    if (grid && !grid.children.length) rm(grid)
    // условия: строки, которых человек не вписал
    var row = function (label) { var l = leaf(page, label)[0]; return l ? l.parentElement : null }
    rm(row('Эскиз'))
    if (!val('days')) rm(row('Срок выполнения'))
    if (!val('advance')) rm(row('Оплата'))
    if (!val('warranty')) rm(row('Гарантия'))
    if (!val('service')) leaf(page, 'Вид работ').forEach(function (l) { var v = l.nextElementSibling; if (v) v.textContent = '—' })
    // «В стоимость входит» — только строки человека
    var h = leaf(page, 'В стоимость входит')[0]
    if (h) {
      var box = h.parentElement, lines = incLines(), tpl = null
      Array.prototype.slice.call(box.children).forEach(function (c) { if (c !== h) { if (!tpl) tpl = c; rm(c) } })
      if (!lines.length) { var g = box.parentElement; rm(box); if (g) g.style.gridTemplateColumns = 'minmax(0, 1fr)' }
      else lines.forEach(function (t) {
        var n = tpl ? tpl.cloneNode(true) : document.createElement('div')
        var last = n.lastChild; if (last && last.nodeType === 3) last.textContent = t; else n.appendChild(document.createTextNode(t))
        box.appendChild(n)
      })
    }
  }

  function p2(page) {
    var cell = function (label) { var l = leaf(page, label)[0]; return l ? l.parentElement : null }
    rm(cell('Материалы'))
    if (!val('tech')) rm(cell('Техника'))
    if (!val('size')) rm(cell('Размер'))
    var g = null
    var grids = page.querySelectorAll('div')
    for (var i = 0; i < grids.length; i++) if (/repeat\(3/.test(grids[i].style.gridTemplateColumns || '') && !grids[i].children.length) g = grids[i]
    rm(g)
    var all = page.querySelectorAll('div')
    for (var j = 0; j < all.length; j++) if (/^Визуализация показывает идею/.test(T(all[j])) && !all[j].children.length) rm(all[j])
    if (!val('concept')) leaf(page, 'КОНЦЕПЦИЯ').forEach(rm)
    if (!val('desc')) leaf(page, 'Описание концепции').forEach(rm)
    // пустые окна под картинки — прячем
    var boxes = []
    page.querySelectorAll('div').forEach(function (b) { if (/height: (388|214)px/.test(b.getAttribute('style') || '')) boxes.push(b) })
    boxes.forEach(function (b) { if (!b.querySelector('img')) b.style.display = 'none' })
    if (boxes[1] && boxes[2] && boxes[1].style.display === 'none' && boxes[2].style.display === 'none' && boxes[1].parentElement) boxes[1].parentElement.style.display = 'none'
  }

  // ---------- форма: переключатель, единицы, «что входит» ----------
  function rerender() { var c = $('client'); if (c) c.dispatchEvent(new Event('input', { bubbles: true })) }
  function decorate() {
    var rows = document.querySelectorAll('#items .item')
    while (units.length < rows.length) units.push(own ? 'шт.' : 'м²')
    units.length = rows.length
    for (var i = 0; i < rows.length; i++) {
      var q = rows[i].querySelector('[data-f="qty"]'), p = rows[i].querySelector('[data-f="price"]')
      if (!q || !p) continue
      var ql = q.closest('label'), pl = p.closest('label'), sel = rows[i].querySelector('select.agunit')
      if (!ql.getAttribute('data-ag0')) { ql.setAttribute('data-ag0', ql.firstChild.textContent); pl.setAttribute('data-ag0', pl.firstChild.textContent) }
      ql.firstChild.textContent = own ? 'Количество' : ql.getAttribute('data-ag0')
      pl.firstChild.textContent = own ? 'Цена за единицу, ₸' : pl.getAttribute('data-ag0')
      if (own && !sel) {
        var lab = document.createElement('label'); lab.className = 'agunitl'; lab.appendChild(document.createTextNode('Единица'))
        sel = document.createElement('select'); sel.className = 'agunit'; sel.setAttribute('data-i', i)
        sel.innerHTML = UNITS.map(function (u) { return '<option>' + esc(u) + '</option>' }).join('')
        lab.appendChild(sel); ql.parentElement.appendChild(lab)
        ql.parentElement.classList.add('agrow3')
      }
      if (sel) { sel.value = units[i]; sel.setAttribute('data-i', i); sel.closest('label').hidden = !own }
    }
  }
  function setMode(o) {
    own = o; mem(MKEY, o ? 'own' : 'tpl')
    var bs = document.querySelectorAll('#agMode button')
    for (var i = 0; i < bs.length; i++) bs[i].setAttribute('aria-pressed', String((bs[i].getAttribute('data-m') === 'own') === o))
    var inc = $('agIncBox'); if (inc) inc.hidden = !o
    var hint = $('agHint'); if (hint) hint.hidden = !o
    if (o) {
      // заготовка «Художественная роспись стен · по утверждённому эскизу» — не своё, убираем, если её не трогали
      var rows = document.querySelectorAll('#items .item')
      if (rows.length === 1) {
        var n = rows[0].querySelector('[data-f="name"]'), s = rows[0].querySelector('[data-f="sub"]'), q = rows[0].querySelector('[data-f="qty"]')
        if (n && n.value === 'Художественная роспись стен' && s && s.value === 'по утверждённому эскизу' && q && !q.value) {
          n.value = ''; s.value = ''; n.dispatchEvent(new Event('input', { bubbles: true })); s.dispatchEvent(new Event('input', { bubbles: true }))
          units[0] = 'шт.'
        }
      }
      var ai = $('ai'); if (ai && ai.checked) { ai.checked = false; ai.dispatchEvent(new Event('change', { bubbles: true })) }
    }
    decorate(); rerender()
  }

  function mount() {
    var f = $('f'), items = $('items')
    if (!f || !items || $('agMode')) return
    var st = document.createElement('style')
    st.textContent = '#agMode{display:flex;gap:6px;margin:0 0 14px}#agMode button{flex:1;min-height:44px}' +
      '#kpgen #agMode button[aria-pressed="false"]{background:transparent;color:var(--fg)}' +
      '#kpgen .row.agrow3{grid-template-columns:1fr 1fr 1fr}#agHint{font-size:12.5px;color:var(--mut);margin:-6px 0 14px}' +
      '#kpgen .pagewrap tr:nth-child(even) td,#render tr:nth-child(even) td{background:transparent!important}' +   // тёмная тема места красила 2-ю строку таблицы КП
      '#agNet{display:none;font-size:12.5px;border-radius:8px;padding:8px 10px;margin:0 0 12px;background:var(--warnbg);color:var(--warn)}#agNet.on{display:block}'
    document.head.appendChild(st)
    var box = document.createElement('div')
    box.innerHTML = '<div id="agNet" role="status">Нет сети. КП собирается и сохраняется на этом устройстве, цены — из последней загрузки.</div>' +
      '<div id="agMode" role="group" aria-label="Какое КП"><button type="button" data-m="tpl">Из расчёта</button><button type="button" data-m="own">Своё КП</button></div>' +
      '<p id="agHint" hidden>Свои позиции, единицы и цены. В КП попадёт только то, что вы впишете: шаблон, реквизиты и ваши фото — сами.</p>'
    var first = f.querySelector('fieldset')
    while (box.firstChild) f.insertBefore(box.firstChild, first)
    $('agMode').addEventListener('click', function (e) { var b = e.target.closest('button'); if (b) setMode(b.getAttribute('data-m') === 'own') })
    // «Что входит в стоимость» — после «Условий»
    var cond = $('coating') && $('coating').closest('fieldset')
    var inc = document.createElement('fieldset'); inc.id = 'agIncBox'; inc.hidden = true
    inc.innerHTML = '<legend>Что входит в стоимость</legend><label>По строке на пункт. Пусто — блока в КП не будет.<textarea id="agInc" rows="3" placeholder="например: доставка и монтаж"></textarea></label>'
    if (cond && cond.parentNode) cond.parentNode.insertBefore(inc, cond.nextSibling)
    $('agInc').value = mem(IKEY)
    $('agInc').addEventListener('input', function () { mem(IKEY, $('agInc').value); rerender() })
    items.addEventListener('change', function (e) { var s = e.target.closest('select.agunit'); if (s) { units[+s.getAttribute('data-i')] = s.value; rerender() } })
    items.addEventListener('click', function (e) { var b = e.target.closest('[data-del]'); if (b) units.splice(+b.getAttribute('data-del'), 1) }, true)
    new MutationObserver(decorate).observe(items, { childList: true })
    // картинки и поля p2 меняют, нужен ли второй лист
    document.querySelectorAll('#kpgen .upl input[type=file]').forEach(function (i) { i.addEventListener('change', function () { setTimeout(rerender, 300) }) })
    var net = function () { $('agNet').classList.toggle('on', navigator.onLine === false) }
    addEventListener('online', net); addEventListener('offline', net); net()
    var pdf = $('pdfBtn')
    if (pdf) pdf.addEventListener('click', function (e) { if (!own) return; e.stopImmediatePropagation(); e.preventDefault(); ownPdf() }, true)
    setMode(own)
  }

  // ---------- PDF своего КП: из готовых листов превью, без второго листа, если он пустой ----------
  function stat(kind, t) { var s = $('pdfStatus'); if (s) { s.className = 'status show ' + kind; s.textContent = t } }
  async function ownPdf() {
    var btn = $('pdfBtn'), old = btn.textContent
    btn.disabled = true; btn.textContent = 'Собираю PDF…'
    try {
      if (!window.html2canvas || !window.jspdf) throw new Error('Не загрузились модули PDF. Откройте КП один раз с интернетом.')
      if (document.fonts && document.fonts.ready) await document.fonts.ready
      rerender(); await new Promise(function (r) { setTimeout(r, 120) })
      var host = $('render') || document.body
      var pdf = new window.jspdf.jsPDF({ unit: 'px', format: [794, 1123], hotfixes: ['px_scaling'] }), n = 0
      var wraps = document.querySelectorAll('#pages .pagewrap')
      for (var i = 0; i < wraps.length; i++) {
        if (wraps[i].getAttribute('data-agskip')) continue
        var src = wraps[i].querySelector('.pg > div'); if (!src) continue
        var el = document.createElement('div'); el.className = 'pgx'; el.appendChild(src.cloneNode(true)); host.appendChild(el)
        await Promise.all(Array.prototype.map.call(el.querySelectorAll('img'), function (im) { return im.complete ? 0 : new Promise(function (r) { im.onload = im.onerror = r }) }))
        var c = await window.html2canvas(el.firstChild, { scale: 2, backgroundColor: '#ffffff', useCORS: true, logging: false })
        if (n++) pdf.addPage([794, 1123])
        pdf.addImage(c.toDataURL('image/jpeg', 0.92), 'JPEG', 0, 0, 794, 1123)
        host.removeChild(el)
      }
      var dt = val('date').split('-').reverse().join('.')
      var name = ('КП ARTGAME ' + (val('num') ? '№' + val('num') + ' ' : '') + val('client') + ' ' + dt).replace(/[\\/:*?"<>|]+/g, ' ').replace(/\s+/g, ' ').trim() + '.pdf'
      var dl = window.claude && await window.claude.use('downloads')
      var res = await dl.save({ filename: name, data: pdf.output('blob') })
      stat('ok', res && res.status === 'delivered' ? 'Файл передан.' : 'Готово: «' + name + '» сохранён в «Загрузки».')
    } catch (e) {
      stat('err', 'Не удалось сохранить PDF: ' + (e && e.message ? e.message : e))
    } finally { btn.disabled = false; btn.textContent = old }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount); else mount()
})()
