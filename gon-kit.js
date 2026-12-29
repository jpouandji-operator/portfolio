/* GON visual kit v1 (29 December 2026).
   1. A scorecard link opens the matching flag drop-down, scrolls to it and sends a
      GA4 event (scorecard_click, with the dimension) when the GA4 tag is on the page.
   2. Flag headers on older pages get keyboard access (Enter or Space).
   3. Chart marks with a data-tip attribute show a tooltip on hover or keyboard focus. */
(function () {
  function openTarget(hash) {
    if (!hash || hash.length < 2) return;
    var el = document.getElementById(hash.slice(1));
    if (!el) return;
    if (el.tagName === 'DETAILS') el.open = true;
    if (el.classList && el.classList.contains('flag')) el.classList.add('open');
  }
  document.addEventListener('click', function (e) {
    var a = e.target.closest ? e.target.closest('.vk-scorecard a[href^="#"]') : null;
    if (a) {
      openTarget(a.getAttribute('href'));
      if (typeof window.gtag === 'function') {
        var dim = a.querySelector('.vk-dim');
        window.gtag('event', 'scorecard_click', { dimension: dim ? dim.textContent : '', page_path: location.pathname });
      }
    }
  });
  window.addEventListener('hashchange', function () { openTarget(location.hash); });
  if (location.hash) openTarget(location.hash);

  // Older War Games pages open their flags with a click on a div: make those keyboard friendly
  document.querySelectorAll('.flag-head').forEach(function (h) {
    if (!h.hasAttribute('tabindex')) { h.setAttribute('tabindex', '0'); h.setAttribute('role', 'button'); }
    h.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); h.click(); }
    });
  });

  var tip = null;
  function show(el) {
    var host = el.closest('.vk-chart, .vk-figure');
    if (!host) return;
    if (!tip || tip.parentNode !== host) {
      tip = document.createElement('div');
      tip.className = 'vk-tip';
      tip.setAttribute('role', 'tooltip');
      host.appendChild(tip);
    }
    tip.textContent = el.getAttribute('data-tip');
    tip.hidden = false;
    var h = host.getBoundingClientRect(), r = el.getBoundingClientRect();
    var left = r.left - h.left + r.width / 2 - 130;
    left = Math.max(6, Math.min(left, h.width - 266));
    tip.style.left = left + 'px';
    tip.style.top = (r.top - h.top - tip.offsetHeight - 8) + 'px';
  }
  function hide() { if (tip) tip.hidden = true; }
  document.querySelectorAll('.vk-chart [data-tip], .vk-figure [data-tip]').forEach(function (el) {
    if (!el.hasAttribute('tabindex')) el.setAttribute('tabindex', '0');
    el.addEventListener('mouseenter', function () { show(el); });
    el.addEventListener('focus', function () { show(el); });
    el.addEventListener('mouseleave', hide);
    el.addEventListener('blur', hide);
  });
})();
