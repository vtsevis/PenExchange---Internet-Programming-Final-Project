Readable browser dependencies

Bootstrap 5.3.8:
  bootstrap.css
  bootstrap.bundle.js (includes Popper)
  https://cdn.jsdelivr.net/npm/bootstrap@5.3.8/dist/css/bootstrap.css
  https://cdn.jsdelivr.net/npm/bootstrap@5.3.8/dist/js/bootstrap.bundle.js

Chart.js 4.5.1, official unminified ES modules:
  chart.js
  chunks/helpers.dataset.js
  https://cdn.jsdelivr.net/npm/chart.js@4.5.1/dist/chart.js
  https://cdn.jsdelivr.net/npm/chart.js@4.5.1/dist/chunks/helpers.dataset.js

Chart.js's existing colour dependency, @kurkle/color 0.3.4:
  color.esm.js
  https://cdn.jsdelivr.net/npm/@kurkle/color@0.3.4/dist/color.esm.js

The analytics page's import map resolves @kurkle/color to the local module.
No minified library files or remote runtime imports are used.
The license notices are preserved alongside these files.

Bootstrap Icons, Cart3 and Person Circle:
  Two upstream SVG paths are embedded in market/templates/market/base.html.
  https://icons.getbootstrap.com/icons/cart3/
  https://icons.getbootstrap.com/icons/person-circle/
  https://github.com/twbs/icons/blob/main/LICENSE
  See BOOTSTRAP-ICONS-LICENSE.txt. No icon font or additional package is loaded.

References (APA 7)

The Bootstrap Authors. (n.d.-a). Bootstrap (Version 5.3.8) [Computer software]. https://getbootstrap.com/

The Bootstrap Authors. (n.d.-b). Bootstrap Icons [Computer software]. https://icons.getbootstrap.com/

Chart.js Contributors. (n.d.). Chart.js (Version 4.5.1) [Computer software]. https://www.chartjs.org/

Kurkela, J. (n.d.). @kurkle/color (Version 0.3.4) [Computer software]. https://github.com/kurkle/color#readme

Zivolo, F. (n.d.). Popper [Computer software]. https://github.com/floating-ui/floating-ui/tree/v2.x
