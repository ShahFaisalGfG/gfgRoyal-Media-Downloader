// Runs in the Browser's pages and each of their frames, in both apps: gfgmd/assets/page.js and
// android/app/src/main/assets/page.js are the same file. It tells what the page's players hold and puts a
// small download button on every video but the one playing, which the app's own Download button takes.
//
// An expression: a function of `tell`, which sends the app a text, that returns the question for the players.
// Without `tell` the page gets no buttons. The page can't reach any of it, but can make up whatever it says.
(tell => {
  const LEAST = { width: 110, height: 60 };
  const MOST = 40;
  const TIME = /^\s*(?:(?:\d{1,2}:)?\d{1,3}:\d{2}|(?:\d{1,2}\s?h\s?)?\d{1,3}\s?min)\s*$/i;
  const VIDEO_PATH = /\/(?:watch|shorts|reels?|videos?|clips?)(?:[/?.-]|$)/i;

  // ── What the page holds ──────────────────────────────────────────────────

  // The document, and the parts that its elements keep to themselves.
  let roots = [document];
  const findRoots = () => {
    const found = [document];
    for (let i = 0; i < found.length && found.length < 200; i++) {
      for (const element of found[i].querySelectorAll('*')) {
        if (element.shadowRoot && element.localName.includes('-')) found.push(element.shadowRoot);
      }
    }
    return found;
  };
  const all = selector => roots.flatMap(root => [...root.querySelectorAll(selector)]);
  const parent = element => element.parentElement || (element.getRootNode() || {}).host || null;

  const shownArea = element => {
    const box = element.getBoundingClientRect();
    const width = Math.min(box.right, innerWidth) - Math.max(box.left, 0);
    const height = Math.min(box.bottom, innerHeight) - Math.max(box.top, 0);
    return width > 0 && height > 0 ? Math.round(width * height) : 0;
  };
  const size = element => { const box = element.getBoundingClientRect(); return box.width * box.height; };
  const running = player => !player.paused && !player.ended;
  const started = player => running(player) || player.currentTime > 0;

  // A link to another page of the web; '' for this page, and for anything else.
  const linkOf = anchor => {
    try {
      const address = new URL(anchor.href, location.href);
      const here = address.origin + address.pathname + address.search === location.origin + location.pathname + location.search;
      return /^https?:$/.test(address.protocol) && !here ? address.href : '';
    } catch { return ''; }
  };
  // The link a video lies in: such a one is a preview of the page it leads to.
  const linkAround = element => {
    for (let at = element, up = 0; at && up < 12; at = parent(at), up++) if (at.localName === 'a') return linkOf(at);
    return '';
  };
  // The link of the post a video belongs to: the only one in a box not much larger than the video, or in its
  // article. A page's main player has other videos' links around it, which aren't its own.
  const POST = /^(https?:\/\/[^?#]*?\/(?:status|comments|p|reels?|posts?|videos?|shorts|clip)\/[^/?#]+)/;
  const linkBeside = element => {
    for (let at = parent(element), up = 0; at && up < 16 && at !== document.body; at = parent(at), up++) {
      const post = /^(?:article|shreddit-post)$/.test(at.localName) || at.getAttribute('role') === 'article';
      if (!post && size(at) > 3 * size(element)) break;
      const links = new Set([...at.querySelectorAll('a[href]')].slice(0, 80).filter(linkOf).map(link => (POST.exec(link.href) || [])[1]).filter(Boolean));
      if (links.size === 1) return [...links][0];
      if (post || links.size) break;
    }
    return '';
  };

  const describe = player => ({
    source: player.currentSrc || '', poster: player.poster || '', duration: Number.isFinite(player.duration) ? player.duration : 0,
    width: player.videoWidth || 0, height: player.videoHeight || 0, playing: started(player), running: running(player),
    shown: shownArea(player), link: linkAround(player) || linkBeside(player) });

  const players = () => all('video, audio').sort((a, b) => size(b) - size(a)).slice(0, 8);
  // The one the app's Download button takes: playing, or stopped part-way.
  const current = () => all('video, audio').filter(player => started(player) && !linkAround(player))
    .sort((a, b) => running(b) - running(a) || shownArea(b) - shownArea(a))[0];

  const answer = () => {
    roots = findRoots();
    const image = document.querySelector('meta[property="og:image"]');
    return { image: image ? image.content : '', players: players().map(describe) };
  };
  if (!tell) return answer;

  // ── The buttons ──────────────────────────────────────────────────────────

  const buttons = new Map(); // by the element each is on
  const judged = new WeakMap(); // links known to lead to a video, by their address
  let holder = null;
  let layer = null;
  let playing = null;

  const makeLayer = () => {
    holder = document.createElement('div');
    holder.style.cssText = 'all:initial;position:absolute;left:0;top:0;width:0;height:0;z-index:2147483646';
    layer = holder.attachShadow({ mode: 'closed' });
  };
  const makeButton = press => {
    const button = document.createElement('button');
    button.type = 'button';
    button.setAttribute('aria-label', 'Download this video');
    button.style.cssText = 'all:initial;position:absolute;box-sizing:border-box;width:44px;height:44px;padding:5px;cursor:pointer;'
      + 'touch-action:manipulation;-webkit-tap-highlight-color:transparent';
    const face = document.createElement('span');
    face.style.cssText = 'display:flex;align-items:center;justify-content:center;width:34px;height:34px;border-radius:24%;'
      + 'background:rgba(24,12,18,.78);box-shadow:0 0 0 1px rgba(255,255,255,.28),0 1px 4px rgba(0,0,0,.4)';
    const icon = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    icon.setAttribute('viewBox', '0 0 24 24');
    icon.setAttribute('width', '20');
    icon.setAttribute('height', '20');
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    path.setAttribute('d', 'M12 4v10.5m0 0-4-4M12 14.5l4-4M5 17a3 3 0 0 0 3 3h8a3 3 0 0 0 3-3');
    for (const [name, value] of [['fill', 'none'], ['stroke', '#fff'], ['stroke-width', '2.2'], ['stroke-linecap', 'round'], ['stroke-linejoin', 'round']]) {
      path.setAttribute(name, value);
    }
    icon.append(path);
    face.append(icon);
    button.append(face);
    // The page under the button hears nothing of it.
    for (const name of ['pointerdown', 'pointerup', 'mousedown', 'mouseup', 'touchstart', 'touchend', 'dblclick']) {
      button.addEventListener(name, event => event.stopPropagation(), { passive: true });
    }
    button.addEventListener('focus', () => { face.style.outline = '2px solid #fff'; });
    button.addEventListener('blur', () => { face.style.outline = 'none'; });
    button.addEventListener('click', event => {
      event.preventDefault();
      event.stopPropagation();
      if (event.isTrusted) press();
    });
    return button;
  };

  const near = box => box.width >= LEAST.width && box.height >= LEAST.height && box.bottom > -innerHeight && box.top < 2 * innerHeight
    && box.right > 0 && box.left < innerWidth;
  // A thumbnail with a length on it, or with an address that says video.
  const leadsToVideo = anchor => {
    const link = linkOf(anchor);
    if (!link) return false;
    if (judged.get(anchor) === link) return true;
    const pictured = anchor.querySelector('img, picture, video, [style*="background"]');
    if (!pictured && anchor.textContent.trim()) return false;
    let known = Boolean(pictured) && VIDEO_PATH.test(new URL(link).pathname);
    for (let at = anchor, up = 0; !known && at && up < 3; at = parent(at), up++) {
      const parts = at.querySelectorAll('*');
      // Past its own card, a length can be a neighbour's.
      if (parts.length > 120 || [...at.querySelectorAll('a[href]')].some(other => linkOf(other) !== link && other.querySelector('img, picture, video'))) break;
      known = Boolean(pictured || at.querySelector('img')) && [...parts].some(part => !part.childElementCount && TIME.test(part.textContent));
    }
    if (known) judged.set(anchor, link);
    return known;
  };

  // Each video near the screen, with what a press of its button says.
  const targets = () => {
    const found = new Map();
    const links = new Set();
    for (const anchor of all('a[href]')) {
      if (found.size >= MOST) break;
      if (!near(anchor.getBoundingClientRect()) || !leadsToVideo(anchor) || links.has(linkOf(anchor))) continue;
      links.add(linkOf(anchor));
      found.set(anchor, () => ({ link: linkOf(anchor), preview: true }));
    }
    for (const video of all('video')) {
      if (found.size >= MOST) break;
      if (video === playing || !near(video.getBoundingClientRect())) continue;
      const link = linkAround(video);
      if (!link) found.set(video, () => describe(video));
      else if (!links.has(link)) { links.add(link); found.set(video, () => ({ link, preview: true })); }
    }
    return found;
  };

  // Something fixed over the page, such as its header or a menu, covers the button there too.
  const covered = (element, x, y) => {
    if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) return false;
    const top = document.elementsFromPoint(x, y).find(at => at !== holder);
    for (let at = top; at && at !== document.documentElement; at = parent(at)) {
      if (at === element || at.contains(element)) return false;
      if (/fixed|sticky/.test(getComputedStyle(at).position)) return true;
    }
    return false;
  };
  const place = () => {
    if (!buttons.size) return;
    const origin = holder.getBoundingClientRect();
    const places = [...buttons].map(([element, button]) => {
      const box = element.getBoundingClientRect();
      const shown = element.isConnected && near(box) && (!element.checkVisibility || element.checkVisibility({ checkOpacity: false, checkVisibilityCSS: true }))
        && !covered(element, box.left + 24, box.top + 24);
      return [button, shown, box.left - origin.left + 2, box.top - origin.top + 2];
    });
    for (const [button, shown, left, top] of places) {
      button.style.display = shown ? 'block' : 'none';
      button.style.left = `${left}px`;
      button.style.top = `${top}px`;
    }
  };

  const update = () => {
    if (!document.body) return;
    const before = roots.length;
    roots = findRoots();
    if (roots.length !== before) roots.slice(1).forEach(watch);
    const now = current() || null;
    if (Boolean(now) !== Boolean(playing)) tell(JSON.stringify({ playing: Boolean(now) }));
    playing = now;
    const wanted = targets();
    for (const [element, button] of buttons) {
      if (!wanted.has(element)) {
        button.remove();
        buttons.delete(element);
      }
    }
    if (wanted.size && !holder) makeLayer();
    if (holder && holder.parentNode !== document.documentElement) document.documentElement.append(holder);
    for (const [element, says] of wanted) {
      if (buttons.has(element)) continue;
      const button = makeButton(() => tell(JSON.stringify({ press: says() })));
      buttons.set(element, button);
      layer.append(button);
    }
    place();
  };

  // ── When to look again ───────────────────────────────────────────────────

  let waiting = 0;
  const soon = () => {
    if (!waiting) waiting = setTimeout(() => { waiting = 0; if (!document.hidden) update(); }, 350);
  };
  let drawing = 0;
  const moved = () => {
    if (!drawing) drawing = requestAnimationFrame(() => { drawing = 0; place(); });
    soon();
  };
  const watched = new WeakSet();
  const changes = new MutationObserver(found => { if (found.some(change => change.target !== document.documentElement)) soon(); });
  const watch = root => {
    if (watched.has(root)) return;
    watched.add(root);
    changes.observe(root, { childList: true, subtree: true, attributes: true, attributeFilter: ['href', 'src'] });
    for (const name of ['play', 'pause', 'ended', 'emptied', 'loadedmetadata']) root.addEventListener(name, soon, true);
  };
  watch(document);
  addEventListener('scroll', moved, { capture: true, passive: true });
  addEventListener('resize', moved, { passive: true });
  addEventListener('load', soon);
  addEventListener('pageshow', event => { if (event.persisted) { playing = null; soon(); } });
  document.addEventListener('visibilitychange', soon);
  soon();
  return answer;
})
