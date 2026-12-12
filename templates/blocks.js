/* ===== BLOCKS：声明式视图块的运行时（由 scripts/gen_views.py 生成调用；本文件手写一次、测试覆盖） =====
   约定：每个 block 在 views.html 里有一个容器 div#b-<view>-<i>，静态骨架（标题、表格壳、画布、输入框）
   也由生成器写出；本文件只负责"把数据填进去"。所以数据出错只会在填数据这一步炸，不会连布局一起炸。
   依赖外壳提供的：$ $$ esc fmt nfmt b64blob wgs2gcj toGCJ bytes isMobile openDrawer P HOOKS
   id 约定（生成器与这里必须一致）：
     b-<view>-<i>  块容器      t-<view>-<i>  表格         c-<view>-<i>  图表容器
     f-<view>-<i>  图片        i-<view>-<i>-<k> 输入框    o-<view>-<i>-<k> 输出值
     map / legend  全文档唯一的底图与图例
*/
var BLOCKS = (function () {
  'use strict';
  var CHARTS = [];      /* [{inst, el, spec}]：resize / 深色切换时重建 */
  var MAP = null, MAPFIT = null;

  /* ---------- 取值与格式化 ---------- */
  function get(obj, path) {
    if (path == null || path === '') return obj;
    var cur = obj, parts = String(path).split('.');
    for (var i = 0; i < parts.length; i++) { if (cur == null) return undefined; cur = cur[parts[i]]; }
    return cur;
  }
  function need(obj, path, where) {
    var v = get(obj, path);
    if (v === undefined) throw new Error(where + '：payload 里没有 "' + path + '"');
    return v;
  }
  function isNum(v) { return typeof v === 'number' && isFinite(v); }
  function num(v, digits) { return isNum(v) ? (+v).toFixed(digits == null ? 1 : digits) : '—'; }
  function cell(v, col) {
    if (v == null || v === '') return '—';
    /* 单位只写在表头（列头「流域面积（km²）」），格子里不再重复 */
    if (isNum(v)) return num(v, col.digits);
    return esc(v);
  }
  function theme() {
    var cs = getComputedStyle(document.documentElement);
    return { ink: cs.getPropertyValue('--ink').trim(), ink2: cs.getPropertyValue('--ink2').trim(),
             ink3: cs.getPropertyValue('--ink3').trim(), line: cs.getPropertyValue('--line').trim() };
  }
  /* 公式计算器（不用 eval / new Function：CSP 没开 unsafe-eval）。支持 + - * / ( ) 与输入名 */
  function calcExpr(src, vars) {
    var i = 0, n = String(src).length;
    function skip() { while (i < n && /\s/.test(src.charAt(i))) i++; }
    function primary() {
      skip();
      if (src.charAt(i) === '-') { i++; return -primary(); }
      if (src.charAt(i) === '+') { i++; return primary(); }
      if (src.charAt(i) === '(') { i++; var v = expr(); skip(); if (src.charAt(i) === ')') i++; return v; }
      var m = /^(\d+\.?\d*|\.\d+)/.exec(src.slice(i));
      if (m) { i += m[0].length; return parseFloat(m[0]); }
      m = /^[A-Za-z_$][\w$]*/.exec(src.slice(i));
      if (m) {
        i += m[0].length;
        if (!(m[0] in vars)) throw new Error('公式里的变量「' + m[0] + '」不是输入框 id');
        return vars[m[0]];
      }
      throw new Error('公式无法解析（位置 ' + i + '）：' + src);
    }
    function term() {
      var v = primary();
      for (;;) {
        skip(); var c = src.charAt(i);
        if (c === '*') { i++; v = v * primary(); } else if (c === '/') { i++; v = v / primary(); } else return v;
      }
    }
    function expr() {
      var v = term();
      for (;;) {
        skip(); var c = src.charAt(i);
        if (c === '+') { i++; v = v + term(); } else if (c === '-') { i++; v = v - term(); } else return v;
      }
    }
    var out = expr(); skip();
    if (i < n) throw new Error('公式有多余字符（位置 ' + i + '）：' + src);
    return out;
  }

  /* ---------- kpi ---------- */
  function kpi(b, el, P) {
    var items = b.items || [];
    if (!items.length) throw new Error('kpi 没有 items');
    el.innerHTML = items.map(function (it) {
      var v = it.path ? get(P, it.path) : it.value;
      var text;
      if (it.format === 'int') text = isNum(v) ? Math.round(v).toLocaleString('zh-CN') : String(v == null ? '—' : v);
      else if (isNum(v)) text = num(v, it.digits == null ? 0 : it.digits);
      else text = esc(v == null ? '—' : v);
      var note = it.notePath ? get(P, it.notePath) : it.note;
      return '<div class="kpi"><div class="l">' + esc(it.label) + '</div><div class="v">' + text +
        (it.unit ? ' <small>' + esc(it.unit) + '</small>' : '') + '</div>' +
        (note ? '<div class="l">' + cell(note, {}) + '</div>' : '') + '</div>';
    }).join('');
  }

  /* ---------- table ---------- */
  function table(b, el, P) {
    var rows = need(P, b.path, 'table');
    if (!Array.isArray(rows)) throw new Error('table："' + b.path + '" 不是数组');
    var cols = b.columns || [];
    if (!cols.length) throw new Error('table「' + (b.heading || b.path) + '」没有 columns');
    var t = el.querySelector('table') || el;
    var head = '<thead><tr>' + cols.map(function (c) {
      return '<th' + (c.num ? ' class="n"' : '') + '>' + esc(c.label || c.key) + (c.unit ? '（' + esc(c.unit) + '）' : '') + '</th>';
    }).join('') + '</tr></thead>';
    var body = rows.map(function (r) {
      return '<tr>' + cols.map(function (c) {
        var v = c.path ? get(r, c.path) : get(r, c.key);
        return '<td' + (c.num && isNum(v) ? ' class="n"' : '') + '>' + cell(v, c) + '</td>';
      }).join('') + '</tr>';
    }).join('');
    var foot = '';
    if (b.total) {
      foot = '<tfoot><tr>' + cols.map(function (c, i) {
        if (i === 0) return '<th>合计</th>';
        if (!c.num) return '<th></th>';
        var s = 0, any = false;
        rows.forEach(function (r) { var v = c.path ? get(r, c.path) : get(r, c.key); if (isNum(v)) { s += v; any = true; } });
        return '<th class="n">' + (any ? num(s, c.digits) : '') + '</th>';
      }).join('') + '</tr></tfoot>';
    }
    t.innerHTML = head + '<tbody>' + body + '</tbody>' + foot;
    if (!rows.length) throw new Error('table「' + (b.heading || b.path) + '」是空的（tbody 0 行）');
  }

  /* ---------- chart ---------- */
  function xLabels(b, P) {
    var x = b.x;
    if (typeof x === 'string') {
      var arr = need(P, x, 'chart.x');
      if (!Array.isArray(arr)) throw new Error('chart.x：「' + x + '」不是数组');
      return arr.slice();
    }
    if (x && x.path) {
      var rows = need(P, x.path, 'chart.x');
      var key = x.key || 'x';
      return rows.map(function (r) { return get(r, key); });
    }
    return [];
  }
  function seriesData(s, P, len, where) {
    var arr;
    if (typeof s.path === 'string') arr = need(P, s.path, where);
    else if (s.path && s.path.path) {
      var rows = need(P, s.path.path, where);
      var key = s.path.key || 'v';
      arr = rows.map(function (r) { return get(r, key); });
    } else if (Array.isArray(s.data)) arr = s.data;
    else throw new Error(where + '：series 缺 path 或 data');
    if (!Array.isArray(arr)) throw new Error(where + '：series 数据不是数组');
    if (len && arr.length !== len) throw new Error(where + '：series「' + (s.name || s.path) + '」' + arr.length + ' 个点，x 轴 ' + len + ' 个');
    return arr;
  }
  function chartOption(b, P) {
    var T = theme(), labels = xLabels(b, P), len = labels.length;
    if (!len) throw new Error('chart「' + (b.heading || '') + '」的 x 轴是空的');
    if (b.xFormat === 'md') labels = labels.map(function (v) { return String(v).slice(5); });
    var list = b.series || [];
    if (!list.length) throw new Error('chart「' + (b.heading || '') + '」没有 series');
    var has2 = list.some(function (s) { return s.axis === 1; });
    var fs = isMobile ? 10 : 11;
    var legend = { top: 0, left: 'center', itemWidth: 14, itemHeight: 8, textStyle: { color: T.ink2, fontSize: isMobile ? 10 : 12 } };
    var axisLine = { lineStyle: { color: T.line } };
    var opt = {
      animation: false,
      tooltip: { trigger: 'axis', confine: true },
      legend: legend,
      grid: { left: isMobile ? 46 : 56, right: has2 ? (isMobile ? 46 : 60) : (isMobile ? 46 : 24), top: isMobile ? 58 : 34, bottom: b.zoom ? (isMobile ? 64 : 56) : (isMobile ? 40 : 32) },
      xAxis: { type: 'category', data: labels, boundaryGap: b.kind !== 'line', axisLabel: { color: T.ink2, fontSize: fs, hideOverlap: true }, axisLine: axisLine },
      yAxis: [{ type: 'value', name: b.yName || '', nameTextStyle: { color: T.ink3, fontSize: fs }, axisLabel: { color: T.ink2, fontSize: fs }, splitLine: { lineStyle: { color: T.line } } }],
      series: list.map(function (s) {
        var d = seriesData(s, P, len, 'chart「' + (b.heading || '') + '」');
        return { name: s.name || s.path, type: s.kind || b.kind || 'line', data: d, yAxisIndex: s.axis === 1 ? 1 : 0,
                 showSymbol: false, symbolSize: 6, stack: s.stack || null,
                 lineStyle: { width: 2, color: s.color }, itemStyle: { color: s.color },
                 barMaxWidth: s.kind === 'bar' ? 10 : null };
      })
    };
    if (has2) opt.yAxis.push({ type: 'value', name: b.yName2 || '', nameTextStyle: { color: T.ink3, fontSize: fs }, axisLabel: { color: T.ink2, fontSize: fs }, splitLine: { show: false } });
    if (b.zoom) opt.dataZoom = [{ type: 'inside' }, { type: 'slider', height: 20, bottom: 10 }];
    return opt;
  }
  function chart(b, el, P) {
    if (typeof echarts === 'undefined') throw new Error('图表需要 ECharts：模板里必须有 ECHARTS 注入位');
    var box = el.querySelector('.c') || el;
    var opt = chartOption(b, P);
    var inst = echarts.init(box, null, { renderer: 'canvas' });
    inst.setOption(opt);
    CHARTS.push({ inst: inst, spec: b, box: box });
  }

  /* ---------- map（全文档唯一） ---------- */
  var BASEMAPS = {
    '高德卫星': function () {
      return L.layerGroup([
        L.tileLayer('https://webst0{s}.is.autonavi.com/appmaptile?style=6&x={x}&y={y}&z={z}', { subdomains: '1234', maxZoom: 18 }),
        L.tileLayer('https://webst0{s}.is.autonavi.com/appmaptile?style=8&x={x}&y={y}&z={z}', { subdomains: '1234', maxZoom: 18 })]);
    },
    '高德街道': function () {
      return L.tileLayer('https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}', { subdomains: '1234', maxZoom: 18 });
    }
  };
  function popupHtml(p, labelKey, P) {
    var h = '<h3>' + esc(get(p, labelKey) || '对象') + '</h3><dl>';
    (b_popupFields || []).forEach(function (f) {
      var key = typeof f === 'string' ? f : f.key;
      var v = get(p, key);
      h += '<dt>' + esc(typeof f === 'string' ? key : (f.label || key)) + '</dt><dd>' +
        (isNum(v) ? num(v, f.digits) + (f.unit ? ' ' + f.unit : '') : esc(v == null ? '—' : v)) + '</dd>';
    });
    return h + '</dl>';
  }
  var b_popupFields = null;
  function map(b, el, P) {
    if (MAP) return;                      /* 同一文档只允许一张地图（生成器已保证） */
    if (typeof L === 'undefined') throw new Error('地图需要 Leaflet：模板里必须有 LEAFLET 注入位');
    b_popupFields = b.popup || [];
    var cur = '高德卫星', bases = {};
    Object.keys(BASEMAPS).forEach(function (k) { bases[k] = BASEMAPS[k](); });
    var onTileErr = false;
    Object.keys(bases).forEach(function (k) {
      var l = bases[k];
      if (l.eachLayer) l.eachLayer(function (x) { x.on('tileerror', showOffline); }); else l.on('tileerror', showOffline);
    });
    function showOffline() { if (!onTileErr) { onTileErr = true; var o = $('#offline'); if (o) o.hidden = false; } }
    MAP = L.map('map', { preferCanvas: true, tap: true, zoomControl: false, attributionControl: false });
    L.control.zoom({ position: 'topright' }).addTo(MAP);
    MAP.on('tileerror', showOffline);
    bases[cur].addTo(MAP);
    var vectors = L.featureGroup().addTo(MAP);   /* getBounds 只在 featureGroup 上 */
    if (b.geo) {
      var geo = need(P, b.geo, 'map.geo');
      var labelKey = b.label || 'name';
      L.geoJSON(toGCJ(geo), {
        style: function (f) { return b.style ? b.style : { color: '#1565c0', weight: 2.5, opacity: 0.95 }; },
        onEachFeature: function (f, layer) {
          var name = get(f.properties || {}, labelKey);
          if (name) layer.bindTooltip(esc(name), { sticky: true });
        }
      }).addTo(vectors);
    }
    var colors = b.colors || { '水文': '#d32f2f', '水位': '#1565c0', '降水': '#2e7d32' };
    if (b.points) {
      var pts = need(P, b.points, 'map.points');
      pts.forEach(function (p) {
        var lon = get(p, b.lonKey || 'lon'), lat = get(p, b.latKey || 'lat');
        if (!isNum(lon) || !isNum(lat)) throw new Error('map.points：' + JSON.stringify(p).slice(0, 60) + ' 缺少数值型经纬度');
        var ll = wgs2gcj(lon, lat), llf = [ll[1], ll[0]];
        var t = b.typeKey ? get(p, b.typeKey) : '';
        var c = colors[t] || '#1565c0';
        var dot = L.circleMarker(llf, { radius: 8, color: '#fff', weight: 2, fillColor: c, fillOpacity: 1 });
        var hit = L.circleMarker(llf, { radius: 20, opacity: 0, fillOpacity: 0, interactive: true });
        dot.bindTooltip(esc(get(p, b.label || 'name') || ''));
        if (b.popup) { var show = function () { openDrawer(popupHtml(p, b.label || 'name', P)); }; dot.on('click', show); hit.on('click', show); }
        vectors.addLayer(hit); vectors.addLayer(dot);
      });
    }
    if (b.layerControl !== false) L.control.layers(bases, { '图层': vectors }, { position: 'topleft', collapsed: true }).addTo(MAP);
    if (vectors.getLayers().length) { MAPFIT = vectors.getBounds().pad(0.08); MAP.fitBounds(MAPFIT); } else { MAP.setView([28.7, 115.9], 7); }
    var fit = $('#fitAll');
    if (fit) fit.addEventListener('click', function () { if (MAPFIT) MAP.fitBounds(MAPFIT); });
    $$('.mapbar [data-base]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        $$('.mapbar [data-base]').forEach(function (x) { x.classList.toggle('pri', x === btn); });
        bases[cur].remove(); cur = btn.getAttribute('data-base'); bases[cur].addTo(MAP);
      });
    });
    var legend = $('#legend');
    if (legend) {
      var parts = [];
      if (b.points) Object.keys(colors).forEach(function (k) { parts.push('<b style="background:' + colors[k] + '"></b>' + esc(k) + '站'); });
      legend.innerHTML = parts.join(' &nbsp;') + (b.legendNote ? '<br><span class="note">' + esc(b.legendNote) + '</span>' : '') + '<br><span class="note">底图 © 高德</span>';
    }
  }

  /* ---------- figure / notes / steps ---------- */
  function figure(b, el, P) {
    var img = el.querySelector('img, video, audio') || el;
    if (!img) throw new Error('figure 缺少目标元素');
    if (b.media) {
      var mime = b.mime || 'image/webp';
      if (img.tagName === 'VIDEO') { img.setAttribute('playsinline', ''); img.setAttribute('controls', ''); img.setAttribute('preload', 'metadata'); }
      img.src = b64blob(b.media, mime);
    } else if (b.src) img.src = b.src;
    else throw new Error('figure 缺 media（媒体块 id）或 src');
  }
  function notes(b, el, P) {
    if (b.html) el.innerHTML = b.html;          /* 生成器已做标签白名单校验 */
    else if (b.text) el.innerHTML = '<p>' + esc(b.text).replace(/\n/g, '<br>') + '</p>';
    else el.innerHTML = '';
  }
  function steps(b, el, P) {
    var items = b.items || [];
    if (!items.length) throw new Error('steps 没有 items');
    el.innerHTML = '<ol style="margin:0;padding-left:1.5em;line-height:1.9">' + items.map(function (it) {
      var title = typeof it === 'string' ? it : (it.title || '');
      var text = typeof it === 'string' ? '' : (it.text || '');
      return '<li><b>' + esc(title) + '</b>' + (text ? '：' + esc(text) : '') + '</li>';
    }).join('') + '</ol>';
  }

  /* ---------- calc ---------- */
  function calc(b, el, P, ctx) {
    var inputs = b.inputs || [], outs = b.outputs || [];
    if (!inputs.length) throw new Error('calc 没有 inputs');
    if (!outs.length) throw new Error('calc 没有 outputs');
    function read() {
      var vars = {};
      inputs.forEach(function (it) {
        var box = document.getElementById('i-' + ctx.view + '-' + ctx.index + '-' + it.id);
        var v = box ? parseFloat(box.value) : NaN;
        vars[it.id] = v;
        return v;
      });
      return vars;
    }
    function run() {
      var vars = read(), any = false, allFilled = true;
      inputs.forEach(function (it) { var v = vars[it.id]; if (isFinite(v)) any = true; else allFilled = false; });
      outs.forEach(function (o, k) {
        var box = document.getElementById('o-' + ctx.view + '-' + ctx.index + '-' + k);
        if (!box) return;
        if (!allFilled) {
          box.textContent = o.placeholder || '输入数值后显示结果';
          box.className = 'res note'; box.style.color = 'var(--ink3)'; box.style.fontWeight = '400'; box.style.fontSize = '14px';
          return;
        }
        var v;
        try { v = calcExpr(o.formula, vars); } catch (e) { box.textContent = e.message; return; }
        if (!isFinite(v)) { box.textContent = '—'; return; }
        box.textContent = num(v, o.digits) + (o.unit ? ' ' + o.unit : '');
        box.className = 'res'; box.style.color = ''; box.style.fontWeight = ''; box.style.fontSize = '';
      });
      return { vars: vars, any: any };
    }
    inputs.forEach(function (it) {
      var box = document.getElementById('i-' + ctx.view + '-' + ctx.index + '-' + it.id);
      if (box) box.addEventListener('input', run);
    });
    $$('[data-fill="' + ctx.view + '-' + ctx.index + '"]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var spec = btn.getAttribute('data-values') || '';
        spec.split(';').forEach(function (pair) {
          var kv = pair.split('=');
          var box = document.getElementById('i-' + ctx.view + '-' + ctx.index + '-' + kv[0]);
          if (box && kv[1] != null) box.value = kv[1];
        });
        run();
      });
    });
    run();
  }

  /* ---------- raw：生成器原样写出的 HTML，JS 由调用方自己接管 ---------- */
  function raw(b, el, P) { if (b.html) el.innerHTML = b.html; }

  var TABLE = { kpi: kpi, table: table, chart: chart, map: map, figure: figure, notes: notes, steps: steps, calc: calc, raw: raw };

  function render(b, el, P, ctx) {
    if (!el) throw new Error('块容器不存在：' + (b && b.dom ? b.dom : '（未生成 dom 字段）') + '（生成器与 blocks.js 的 id 约定不一致）');
    var fn = TABLE[b.type];
    if (!fn) throw new Error('未知 block 类型「' + b.type + '」（可用：' + Object.keys(TABLE).join(' / ') + '）');
    fn(b, el, P, ctx || {});
  }
  /* 视图里有图表的：resize / 深色切换要重建（生成器把这两个挂到 HOOKS.resize 上） */
  function resize() {
    if (MAP) MAP.invalidateSize(false);
    CHARTS.forEach(function (c) { c.inst.resize(); });
  }
  function retheme() {
    if (!CHARTS.length) return;
    var old = CHARTS.slice();
    CHARTS.length = 0;
    old.forEach(function (c) {
      try { c.inst.dispose(); } catch (e) { /* 已销毁 */ }
      if (!c.box) return;
      var inst = echarts.init(c.box, null, { renderer: 'canvas' });
      inst.setOption(chartOption(c.spec, P));
      CHARTS.push({ inst: inst, spec: c.spec, box: c.box });
    });
  }
  return { render: render, resize: resize, retheme: retheme, get: get, calcExpr: calcExpr, KINDS: Object.keys(TABLE) };
})();
