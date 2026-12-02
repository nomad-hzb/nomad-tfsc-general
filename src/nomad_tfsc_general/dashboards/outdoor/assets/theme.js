// Takes the colours and the light/dark mode of the NOMAD GUI around the embedded
// dashboard (same origin, see NOMAD's dashboard docs), and follows their changes.
// Opened in its own tab, the dashboard keeps the fallbacks of style.css.
(function () {
  if (window.parent === window) return;
  var names = [
    '--mui-palette-background-default',
    '--mui-palette-background-paper',
    '--mui-palette-text-primary',
    '--mui-palette-text-secondary',
    '--mui-palette-primary-main',
    '--mui-palette-divider',
  ];
  function copy() {
    try {
      var parentRoot = window.parent.document.documentElement;
      var parentStyle = window.parent.getComputedStyle(parentRoot);
      var root = document.documentElement;
      names.forEach(function (name) {
        var value = parentStyle.getPropertyValue(name);
        if (value) root.style.setProperty(name, value.trim());
      });
      var scheme = parentRoot.getAttribute('data-mui-color-scheme');
      if (scheme) root.setAttribute('data-mui-color-scheme', scheme);
    } catch (e) {
      // not reachable: keep the fallbacks
    }
  }
  copy();
  try {
    new MutationObserver(copy).observe(window.parent.document.documentElement, {
      attributes: true,
      attributeFilter: ['data-mui-color-scheme', 'class', 'style'],
    });
  } catch (e) {}
})();
