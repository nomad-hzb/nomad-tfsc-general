// Links to entries of the NOMAD GUI ("open" in the overview). Embedded in the GUI (same
// origin), the surrounding GUI navigates to the entry itself, as its own links do: no
// page reload, so the session stays. Opened in its own tab, the link opens a new tab.
(function () {
  if (window.parent === window) return;
  document.addEventListener(
    'click',
    function (event) {
      var link = event.target.closest && event.target.closest('a[href]');
      if (!link) return;
      var url;
      try {
        url = new URL(link.href, window.location.href);
      } catch (e) {
        return;
      }
      if (url.origin !== window.location.origin || url.pathname.indexOf('/gui/v2/') < 0) return;
      try {
        var gui = window.parent;
        gui.history.pushState({}, '', url.pathname + url.search + url.hash);
        // the GUI's router follows the browser history
        gui.dispatchEvent(new PopStateEvent('popstate', { state: {} }));
        event.preventDefault();
        event.stopPropagation();
      } catch (e) {
        // the GUI cannot be reached: fall back to the link itself
      }
    },
    true
  );
})();
