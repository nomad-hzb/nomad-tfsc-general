// The time-series and daily figures have no legend: clicking a point shows only its
// sample, with the weather of its site, and greys out the rest. Clicking a point of the
// same sample again, or double-clicking the plot, shows all again.
// Each trace carries `meta = {sample, site}` (`sample` is null for the weather), set by
// `stacked_figure(..., isolate=True)`. Runs in the browser only, so nothing is sent to
// the server (see the firewall note in callbacks.py).
(function () {
  var GREY = 'rgba(150, 150, 150, 0.3)';

  function keyOf(meta) {
    return meta.sample != null ? 'sample ' + meta.sample : 'site ' + meta.site;
  }

  function kept(meta, chosen) {
    if (chosen.sample != null) {
      return meta.sample === chosen.sample || (meta.sample == null && meta.site === chosen.site);
    }
    return meta.site === chosen.site;
  }

  function showAll(gd) {
    var state = gd._isolation;
    if (!state) return;
    gd._isolation = null;
    window.Plotly.restyle(gd, {
      'line.color': state.lines,
      'marker.color': state.markers,
      opacity: state.lines.map(function () { return 1; }),
    });
    window.Plotly.relayout(gd, { 'title.text': '' });
  }

  function isolate(gd, chosen) {
    if (gd._isolation && gd._isolation.key === keyOf(chosen)) {
      showAll(gd);
      return;
    }
    var state = gd._isolation || {
      lines: gd.data.map(function (t) { return t.line && t.line.color; }),
      markers: gd.data.map(function (t) { return t.marker && t.marker.color; }),
    };
    state.key = keyOf(chosen);
    gd._isolation = state;
    var keep = gd.data.map(function (t) { return !t.meta || kept(t.meta, chosen); });
    window.Plotly.restyle(gd, {
      'line.color': keep.map(function (k, i) { return k ? state.lines[i] : GREY; }),
      'marker.color': keep.map(function (k, i) { return k ? state.markers[i] : GREY; }),
      opacity: keep.map(function (k) { return k ? 1 : 0.5; }),
    });
    var shown = chosen.sample != null ? chosen.sample : 'the weather of ' + chosen.site;
    window.Plotly.relayout(gd, {
      'title.text': 'Showing ' + shown + ' (click again or double-click to show all)',
      'title.x': 0,
      'title.xanchor': 'left',
      'title.font.size': 13,
    });
  }

  // Plotly reports a double-click near a line as: click, double-click, click (in that
  // order, the second click right after the double-click). So a click waits for
  // Plotly's double-click time before it isolates, and a double-click cancels it and
  // ignores the click that follows.
  function attach(gd) {
    if (gd._isolateAttached || !gd.on) return;
    gd._isolateAttached = true;
    var waiting = null;
    var ignoreNext = false;
    gd.on('plotly_click', function (event) {
      if (ignoreNext) {
        ignoreNext = false;
        return;
      }
      var point = event && event.points && event.points[0];
      var meta = point && point.data && point.data.meta;
      if (!meta) return;
      window.clearTimeout(waiting);
      var delay = (gd._context && gd._context.doubleClickDelay) || 300;
      waiting = window.setTimeout(function () {
        waiting = null;
        isolate(gd, meta);
      }, delay + 20);
    });
    gd.on('plotly_doubleclick', function () {
      window.clearTimeout(waiting);
      waiting = null;
      ignoreNext = true;
      window.setTimeout(function () { ignoreNext = false; }, 0);
      showAll(gd);
    });
    // a new figure from the server replaces the colours: forget the old ones
    gd.on('plotly_react', function () { gd._isolation = null; });
  }

  var pending = false;
  function scan() {
    if (pending) return;
    pending = true;
    window.setTimeout(function () {
      pending = false;
      document.querySelectorAll('.isolating .js-plotly-plot').forEach(attach);
    }, 50);
  }

  new MutationObserver(scan).observe(document.documentElement, { childList: true, subtree: true });
  scan();
})();
