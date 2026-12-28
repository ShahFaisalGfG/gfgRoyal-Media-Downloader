// Hides what is left of ads, in every page and frame. browser/PageBlocker.kt puts these scripts in; both run
// before the page's own. This one tells the app which classes and IDs the page uses, and gets the selectors of
// those that ads have on any site.
(() => {
  const port = window.blockPort;
  if (!port) return;
  delete window.blockPort;
  if (!location.protocol.startsWith('http')) return;
  const sheet = new CSSStyleSheet();
  const known = new Set();
  let css = '';
  let waiting = {classes: [], ids: []};
  let timer = 0;
  let over = false;

  const ask = () => {
    timer = 0;
    if (over || !(waiting.classes.length || waiting.ids.length)) return;
    port.postMessage(JSON.stringify(waiting));
    waiting = {classes: [], ids: []};
  };
  const add = (list, sign, name) => {
    if (!name || known.has(sign + name)) return;
    known.add(sign + name);
    list.push(name);
  };
  const look = element => {
    if (typeof element.id === 'string') add(waiting.ids, '#', element.id);
    for (const name of element.classList) add(waiting.classes, '.', name);
  };
  const lookIn = root => {
    if (root.nodeType !== Node.ELEMENT_NODE) return;
    look(root);
    for (const element of root.querySelectorAll('[id],[class]')) look(element);
  };
  const watcher = new MutationObserver(changes => {
    for (const change of changes) {
      if (change.type === 'attributes') look(change.target);
      else change.addedNodes.forEach(lookIn);
    }
    if (!timer) timer = setTimeout(ask, document.readyState === 'loading' ? 40 : 150);
  });

  port.onmessage = ({data}) => {
    if (data === '!') {
      over = true;
      watcher.disconnect();
      return;
    }
    if (!data) return;
    css += data.split('\n').map(selector => `${selector}{display:none!important}`).join('\n') + '\n';
    sheet.replaceSync(css);
    if (!document.adoptedStyleSheets.includes(sheet)) document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
  };
  watcher.observe(document, {childList: true, subtree: true, attributes: true, attributeFilter: ['class', 'id']});
})();
// ---- For one page or frame ----
// What the lists have for this site: selectors to hide, and uBlock Origin's scripts for it.
(() => {
  if ((window === window.top) !== IS_PAGE) return;
  const style = STYLE;
  if (style) {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(style);
    document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
  }
  SCRIPTS
})();
