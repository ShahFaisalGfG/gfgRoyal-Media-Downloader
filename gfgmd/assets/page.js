// Runs in the Browser's pages and each of their frames, in both apps: gfgmd/assets/page.js and
// android/app/src/main/assets/page.js are the same file. It tells what the page's players hold and puts a
// small download button on every video. The one playing gets a wide button under it; where a page has no room, a
// small one on it. In an app with a floating button of its own for that one (`floats`), the button under it is an
// icon alone, and the one on it is left out. On YouTube it also hides the notice that people who block ads get, and
// shows one steady ring while a video starts.
//
// An expression: a function of `tell`, which sends the app a text, that returns the question for the players.
// Without `tell` the page gets no buttons. The page can't reach any of it, but can make up whatever it says.
((tell, floats) => {
  const LEAST = { width: 110, height: 50 };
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
  const judged = new WeakMap(); // links known to lead to a video, by their address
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
  const siteOf = host => host.split('.').slice(-2).join('.');
  // The link of the thumbnail a video plays over, which is a preview too: many sites lay theirs over the picture.
  const linkUnder = player => {
    if (window !== top || player.localName !== 'video' || !started(player)) return '';
    const box = player.getBoundingClientRect();
    const area = box.width * box.height;
    if (!area) return '';
    const under = all('a[href]').find(anchor => {
      const at = anchor.getBoundingClientRect();
      const width = Math.min(at.right, box.right) - Math.max(at.left, box.left);
      const height = Math.min(at.bottom, box.bottom) - Math.max(at.top, box.top);
      return width > 0 && height > 0 && width * height > .6 * area && at.width * at.height < 2.5 * area
        && siteOf(new URL(anchor.href, location.href).hostname) === siteOf(location.hostname) && leadsToVideo(anchor);
    });
    return under ? linkOf(under) : '';
  };
  const previewed = player => linkAround(player) || linkUnder(player);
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

  // Whether what plays is an advert in front of the page's video: its player says so in its class or on the
  // screen, or it plays in a part named for adverts that lies over another video.
  const AD_SERVER = /(?:^|\.)(?:imasdk\.googleapis\.com|doubleclick\.net|googlesyndication\.com)$/;
  const AD_NOW = /(?:^|[_-])(?:ads?|advert[a-z]*|preroll|midroll)[_-]?(?:playing|showing|active|started|running|interrupting|mode|break)(?:$|[_-])|^jw-flag-ads$/i;
  const AD_PART = /(?:^|[_-])(?:ads?|advert[a-z]*|vast|ima|preroll|midroll)(?:$|[_-])/i;
  const AD_WORDS = /^\s*(?:skip\s+(?:this\s+)?ad|skip\s+in\s+\d|advertisement|ad\s*(?:[\u00b7\u2022:(]|\d)|visit\s+advertiser)/i;
  const LONGEST_AD = 180;
  const isAdvert = player => {
    if (player.localName !== 'video' || !started(player) || (Number.isFinite(player.duration) && player.duration > LONGEST_AD)) return false;
    if (AD_SERVER.test(location.hostname) || /^advert/i.test(player.title)) return true;
    const area = size(player);
    const over = part => all('video').some(other => other !== player && !part.contains(other) && size(other) > .6 * area
      && Math.abs(other.getBoundingClientRect().top - player.getBoundingClientRect().top) < 80);
    let widest = player;
    for (let at = player, up = 0; at && up < 10 && at !== document.body && (at === player || size(at) < 1.8 * area); at = parent(at), up++) {
      widest = at;
      const names = `${at.getAttribute('class') || ''} ${at.id}`.split(/\s+/);
      if (names.some(name => AD_NOW.test(name)) || (names.some(name => AD_PART.test(name)) && over(at))) return true;
    }
    return [...widest.querySelectorAll('*')].slice(0, 1500).some(part => part.childElementCount < 2 && part.textContent.length < 60
      && AD_WORDS.test(part.textContent) && shownArea(part) > 0 && (!part.checkVisibility || part.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })));
  };

  const describe = player => ({
    source: player.currentSrc || '', poster: player.poster || '', duration: Number.isFinite(player.duration) ? player.duration : 0,
    width: player.videoWidth || 0, height: player.videoHeight || 0, playing: started(player), running: running(player),
    shown: shownArea(player), link: previewed(player) || linkBeside(player), advert: isAdvert(player) });

  const players = () => all('video, audio').sort((a, b) => size(b) - size(a)).slice(0, 8);
  // Elsewhere on YouTube a video plays on in a corner, and the page's address isn't its own.
  const YOUTUBE = /(?:^|\.)youtube\.com$/.test(location.hostname);
  const itsPage = () => !YOUTUBE || /^\/(?:watch|shorts|live|embed)\b/.test(location.pathname);
  // The one the app's Download button takes: playing, or stopped part-way, and no preview of another page's.
  const current = () => all('video, audio').filter(player => itsPage() && started(player) && !previewed(player))
    .sort((a, b) => running(b) - running(a) || shownArea(b) - shownArea(a))[0];

  // The lists of streams the page names, in its head and in its scripts, asked for or not.
  const LISTS = /["']((?:https?:)?(?:\\?\/)[^"'\s<>]*?\.(?:m3u8|mpd)(?:[?#][^"'\s<>]*)?)["']/g;
  const named = () => {
    const found = new Set();
    const add = text => {
      try {
        const address = new URL(text.replace(/\\u0026/gi, '&').replace(/\\\//g, '/'), document.baseURI);
        if (/^https?:$/.test(address.protocol) && found.size < 12) found.add(address.href);
      } catch { /* no address */ }
    };
    for (const part of document.querySelectorAll('link[rel~="preload"][href], source[src], meta[property^="og:video"][content]')) {
      const text = part.getAttribute('href') || part.getAttribute('src') || part.content;
      if (/\.(?:m3u8|mpd)(?:[?#]|$)/i.test(text)) add(text);
    }
    for (const script of document.scripts) if (!script.src) for (const match of script.textContent.matchAll(LISTS)) add(match[1]);
    return [...found];
  };
  // How long the page says its video is, in seconds; 0 when it doesn't, or tells of several.
  const told = () => {
    const seconds = text => {
      const parts = /^PT(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?$/i.exec(text);
      return parts ? 3600 * (parts[1] || 0) + 60 * (parts[2] || 0) + Number(parts[3] || 0) : Number(text) || 0;
    };
    const found = new Set();
    for (const script of document.querySelectorAll('script[type="application/ld+json"]')) {
      for (const match of script.textContent.matchAll(/"duration"\s*:\s*"(PT[^"]+)"/gi)) found.add(seconds(match[1]));
    }
    if (!found.size) {
      const part = document.querySelector('meta[property="video:duration"], meta[property="og:video:duration"], meta[itemprop="duration"]');
      if (part) found.add(seconds(part.content));
    }
    return found.size === 1 ? [...found][0] : 0;
  };

  // `unplayed`: the page was opened only to read it, so what it names counts too.
  const answer = unplayed => {
    roots = findRoots();
    const image = document.querySelector('meta[property="og:image"]');
    const said = { image: image ? image.content : '', players: players().map(describe) };
    return unplayed ? { ...said, named: named(), seconds: told() } : said;
  };
  if (!tell) return answer;

  // ── The buttons ──────────────────────────────────────────────────────────

  const buttons = new Map(); // by the element each is on
  let holder = null;
  let layer = null;
  let playing = null;

  const makeLayer = () => {
    holder = document.createElement('div');
    holder.style.cssText = 'all:initial;position:absolute;left:0;top:0;width:0;height:0;z-index:2147483646';
    layer = holder.attachShadow({ mode: 'closed' });
  };
  // How a button looks: small on a video, wide or round under the one playing.
  const RED = '#be123c';
  const SMALL = 44; // a small button's sides, with the room around it that also takes a press
  const LEAST_SHOWN = 12; // less of one, in a list that cuts it off, isn't worth showing
  const FACES = {
    small: 'width:34px;height:34px;border-radius:24%;background:rgba(24,12,18,.78);box-shadow:0 0 0 1px rgba(255,255,255,.28),0 1px 4px rgba(0,0,0,.4)',
    wide: `gap:6px;height:36px;padding:0 16px 0 12px;box-sizing:border-box;border-radius:18px;background:${RED};`
      + 'color:#fff;font:500 14px/36px "Segoe UI Variable Text","Segoe UI",system-ui,sans-serif;white-space:nowrap',
    round: `width:44px;height:44px;border-radius:50%;background:${RED}`,
  };
  const makeButton = (press, look = 'small') => {
    const button = document.createElement('button');
    button.type = 'button';
    button.setAttribute('aria-label', 'Download this video');
    button.style.cssText = 'all:initial;box-sizing:border-box;cursor:pointer;touch-action:manipulation;-webkit-tap-highlight-color:transparent;'
      + (look !== 'small' ? 'display:block' : `position:absolute;width:${SMALL}px;height:${SMALL}px;padding:5px;transition:opacity .2s`);
    const face = document.createElement('span');
    face.style.cssText = `display:flex;align-items:center;justify-content:center;${FACES[look]}`;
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
    face.append(icon, look === 'wide' ? 'Download' : '');
    button.append(face);
    // The page under the button hears nothing of it.
    for (const name of ['pointerdown', 'pointerup', 'mousedown', 'mouseup', 'touchstart', 'touchend', 'dblclick']) {
      button.addEventListener(name, event => event.stopPropagation(), { passive: true });
    }
    if (look === 'wide') {
      button.addEventListener('pointerenter', () => { face.style.background = '#d31d4b'; });
      button.addEventListener('pointerleave', () => { face.style.background = RED; });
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
  // ── The button under the video playing ───────────────────────────────────

  const LARGE = { width: 400, part: .35 };
  const MOST_TRIES = 5; // of putting it under one video, on a page that keeps taking it away
  const tries = new WeakMap();
  let under = null;
  let served = null; // the player it is for

  const laidOut = element => element.isConnected && element.getClientRects().length > 0;
  const makeUnder = () => {
    under = document.createElement('div');
    under.attachShadow({ mode: 'closed' }).append(makeButton(() => { if (served) tell(JSON.stringify({ press: describe(served) })); }, floats ? 'round' : 'wide'));
  };
  const styleUnder = place => { under.style.cssText = `all:initial;display:block;flex:none;width:max-content;height:${floats ? 44 : 36}px;${place}`; };

  // The parts around an element that cut off what sticks out of them, such as a list that scrolls. A page
  // can turn a box into one later, so each look at the page asks again.
  let cutters = new WeakMap();
  const cuttersOf = element => {
    if (!cutters.has(element)) {
      const at = parent(element);
      const last = !at || at === document.body || at === document.documentElement;
      cutters.set(element, last ? [] : /auto|scroll|hidden|clip/.test(getComputedStyle(at).overflow) ? [at, ...cuttersOf(at)] : cuttersOf(at));
    }
    return cutters.get(element);
  };
  // What they leave of a box in the element.
  const uncut = (element, box) => cuttersOf(element).reduce((left, at) => {
    const edge = at.getBoundingClientRect();
    return { left: Math.max(left.left, edge.left), top: Math.max(left.top, edge.top), right: Math.min(left.right, edge.right),
      bottom: Math.min(left.bottom, edge.bottom) };
  }, box);
  const cutOff = (element, x, y) => {
    const point = uncut(element, { left: x, top: y, right: x, bottom: y });
    return point.left > point.right || point.top > point.bottom;
  };
  // Whether the button got a place of its own there: under the video, whole, and with nothing pushed around.
  const fits = (video, before, width) => {
    const box = under.getBoundingClientRect();
    const now = video.getBoundingClientRect();
    if (['left', 'top', 'width', 'height'].some(name => Math.abs(now[name] - before[name]) > 2)) return false;
    if (document.documentElement.scrollWidth > width || box.width < 40 || box.height < 30 || box.left < 0 || box.right > innerWidth) return false;
    if (box.top < now.bottom - 8 || box.top - now.bottom > 160) return false;
    const [x, y] = [box.left + box.width / 2, box.top + box.height / 2];
    cutters.delete(under);
    if (cutOff(under, x, y)) return false;
    // What is behind it may only be what it is in: a box of a fixed height would lay it over the text that follows.
    return [box.left + 4, x, box.right - 4].every(at => y >= innerHeight
      || (([first, behind]) => first === under && (!behind || behind.contains(under) || Boolean(behind.shadowRoot)))(under.getRootNode().elementsFromPoint(at, y)));
  };
  const putUnder = video => {
    if (served === video && under && laidOut(under)) return true;
    const count = tries.get(video) || 0;
    if (window !== top || video.localName !== 'video' || count >= MOST_TRIES) return false;
    if (!under) makeUnder();
    if (YOUTUBE) { // beside the channel's name and Subscribe, which come after the player
      const row = [...document.querySelectorAll('ytd-watch-metadata #owner, .ytCompactChannelBarViewModelButtons')].find(laidOut);
      if (!row) return false;
      tries.set(video, count + 1);
      styleUnder('align-self:center;margin:0 0 0 8px');
      // On a narrow phone, Subscribe, Like, and Share may leave it no room.
      const beside = row.id === 'owner' ? [] : [row.firstElementChild,
        document.querySelector('.ytCompactifyVideoActionBarViewModelActionButtons > *')].filter(Boolean);
      const lies = () => beside.map(part => part.getBoundingClientRect()).map(box => [box.left, box.right]).flat();
      if (under.parentNode) under.remove();
      const before = lies();
      row.append(under);
      const after = lies();
      if (after.every((at, i) => Math.abs(at - before[i]) < 1) && !(under.getBoundingClientRect().right > after[2])) return true;
      under.remove();
      tries.set(video, MOST_TRIES);
      return false;
    }
    const before = video.getBoundingClientRect();
    const backdrop = video.muted && video.loop && !video.controls;
    if (backdrop || before.width < Math.max(Math.min(LARGE.width, .85 * innerWidth), LARGE.part * innerWidth) || linkBeside(video)) return false;
    const width = document.documentElement.scrollWidth;
    styleUnder('margin:10px 0');
    // After the video or, where its player's own parts leave no room, after one of the boxes that end where it does.
    for (let at = video, up = 0; at && at !== document.body && up < 16 && at.getBoundingClientRect().bottom - before.bottom < 60; at = parent(at), up++) {
      at.after(under);
      if (!fits(video, before, width)) continue;
      tries.set(video, count + 1);
      return true;
    }
    under.remove();
    tries.set(video, MOST_TRIES);
    return false;
  };
  // What plays without a picture has nothing to be under: the button keeps to the page's corner.
  const inCorner = player => {
    const box = player.getBoundingClientRect();
    return window === top && (box.width < LEAST.width || box.height < LEAST.height) && !player.muted && player.volume > 0
      && !(player.duration < 30);
  };
  const putInCorner = () => {
    if (!under) makeUnder();
    styleUnder('position:fixed;right:24px;bottom:96px;z-index:2147483646;border-radius:18px;box-shadow:0 2px 10px rgba(0,0,0,.45)');
    if (under.parentNode !== document.documentElement) document.documentElement.append(under);
  };
  // Give the player its button; false leaves it to a small one on the video, or to the app's.
  const serve = player => {
    if (player && putUnder(player)) served = player;
    else if (player && !floats && inCorner(player)) { putInCorner(); served = player; }
    else {
      served = null;
      if (under) under.remove();
    }
    return Boolean(served);
  };

  // ── The small buttons ────────────────────────────────────────────────────

  // The film behind the advert that plays over it: the player's button is for that film already.
  const behindPlaying = video => {
    if (!playing || video === playing) return false;
    const [box, over] = [video.getBoundingClientRect(), playing.getBoundingClientRect()];
    const width = Math.min(box.right, over.right) - Math.max(box.left, over.left);
    const height = Math.min(box.bottom, over.bottom) - Math.max(box.top, over.top);
    return width > 0 && height > 0 && width * height > .5 * box.width * box.height;
  };
  // Each video near the screen, with what a press of its button says.
  const targets = has => {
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
      if ((has && (video === playing || behindPlaying(video))) || !near(video.getBoundingClientRect())) continue;
      const link = previewed(video);
      if (!link) { if (itsPage()) found.set(video, () => describe(video)); } else if (!links.has(link)) { links.add(link); found.set(video, () => ({ link, preview: true })); }
    }
    return found;
  };

  // Something fixed over the page, such as its header or a menu, covers the button there too.
  const covered = (element, x, y) => {
    if (y >= innerHeight && y < innerHeight + 22) y = innerHeight - 1; // its upper half shows
    if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) return false;
    const first = document.elementsFromPoint(x, y).find(at => at !== holder);
    for (let at = first; at && at !== document.documentElement; at = parent(at)) {
      if (at === element || at.contains(element)) return false;
      if (/fixed|sticky/.test(getComputedStyle(at).position)) return true;
    }
    return false;
  };
  // On the video playing, the button steps back until the pointer moves over that video.
  let pointed = 0;
  const fade = () => {
    for (const [element, button] of buttons) button.style.opacity = element === playing && running(element) && !pointed ? '.4' : '1';
  };
  const pointerMoved = event => {
    if (!playing || !buttons.has(playing)) return;
    const box = playing.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) return;
    clearTimeout(pointed);
    pointed = setTimeout(() => { pointed = 0; fade(); }, 2500);
    fade();
  };
  const place = () => {
    if (!buttons.size) return;
    const origin = holder.getBoundingClientRect();
    const places = [...buttons].map(([element, button]) => {
      const box = element.getBoundingClientRect();
      // In a list that scrolls, a button is cut off at the list's edges, as its video is.
      const whole = { left: box.left + 2, top: box.top + 2, right: box.left + 2 + SMALL, bottom: box.top + 2 + SMALL };
      const part = uncut(element, whole);
      const cuts = [part.top - whole.top, whole.right - part.right, whole.bottom - part.bottom, part.left - whole.left];
      const shown = element.isConnected && near(box) && (!element.checkVisibility || element.checkVisibility({ checkOpacity: false, checkVisibilityCSS: true }))
        && part.right - part.left > LEAST_SHOWN && part.bottom - part.top > LEAST_SHOWN
        && !covered(element, (part.left + part.right) / 2, (part.top + part.bottom) / 2);
      return [button, shown, whole.left - origin.left, whole.top - origin.top, cuts.some(cut => cut > 0) ? `inset(${cuts.join('px ')}px)` : 'none'];
    });
    for (const [button, shown, left, top, clip] of places) {
      button.style.display = shown ? 'block' : 'none';
      button.style.left = `${left}px`;
      button.style.top = `${top}px`;
      button.style.clipPath = clip;
    }
  };

  const update = () => {
    if (!document.body) return;
    cutters = new WeakMap();
    const before = roots.length;
    roots = findRoots();
    if (roots.length !== before) roots.slice(1).forEach(watch);
    const now = current() || null;
    if (Boolean(now) !== Boolean(playing)) tell(JSON.stringify({ playing: Boolean(now) }));
    playing = now;
    const wanted = targets(serve(playing) || floats);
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
    fade();
    place();
  };

  // ── YouTube's notice ─────────────────────────────────────────────────────

  // "Experiencing interruptions? Find out why", in any language: known by the help page it links to. YouTube
  // shows its other messages in the same box, so the box comes back with the next one.
  const TOASTS = 'tp-yt-paper-toast, ytm-notification-action-renderer, snackbar-container';
  const HELP_PAGE = 'a[href*="answer/3037019"], a[href*="answer%2F3037019"]';
  const hushed = new WeakSet();
  const hush = () => {
    for (const toast of document.querySelectorAll(TOASTS)) {
      const nags = Boolean(toast.querySelector(HELP_PAGE)) || /experiencing interruptions/i.test(toast.textContent);
      if (nags === hushed.has(toast)) continue;
      if (nags) {
        hushed.add(toast);
        toast.style.setProperty('visibility', 'hidden', 'important');
        toast.style.setProperty('pointer-events', 'none', 'important');
      } else {
        hushed.delete(toast);
        toast.style.removeProperty('visibility');
        toast.style.removeProperty('pointer-events');
      }
    }
  };

  // ── YouTube's start ──────────────────────────────────────────────────────

  // Without its ads, YouTube holds a video back, and the blocker has the player ask for it again, up to a few times.
  // Each time the player's own ring stops and starts over, and the phone page has more rings that come and go before
  // that. One steady ring takes their place, from the moment the video's page opens until it plays. A video that
  // starts at once gets none.
  const RING_AFTER_MS = 500;
  const OWN_RING_BACK_MS = 400; // once it plays: the player's own ring takes a moment to go
  const NEXT_TRY_MS = 5000; // after a try was dropped: with none by then, the video was closed
  const LONGEST_START_MS = 20000; // then the player's own ring says what goes on
  const PLAYER = '#movie_player';
  const OWN_RING = `${PLAYER} .ytp-spinner, #player-control-overlay [class*="spinner" i], .player-controls-spinner, ytm-app > .spinner`;
  const ownRingHidden = document.createElement('style');
  ownRingHidden.textContent = `${OWN_RING} { visibility: hidden !important }`;
  let ring = null;
  let openVideo = ''; // the one the page is for
  let begun = 0; // when its page opened, or it was first to play; 0 while none starts
  let opening = false; // its page has no player yet
  let dropped = 0; // when a try was given up, or the player came without one; 0 while one runs
  let looks = 0;
  let ownBack = 0;
  const hideOwnRing = hidden => {
    clearTimeout(ownBack);
    if (hidden) document.documentElement.append(ownRingHidden);
    else ownRingHidden.remove();
  };
  const makeRing = size => {
    const box = document.createElement('div');
    box.setAttribute('aria-hidden', 'true');
    box.style.cssText = 'position:absolute;top:0;right:0;bottom:0;left:0;z-index:12;display:flex;align-items:center;justify-content:center;pointer-events:none';
    const arc = document.createElement('div');
    arc.style.cssText = `box-sizing:border-box;width:${size}px;height:${size}px;border-radius:50%;border:${Math.round(size / 14)}px solid rgba(255,255,255,.25);border-top-color:#fff`;
    box.append(arc);
    arc.animate([{ transform: 'rotate(0turn)' }, { transform: 'rotate(1turn)' }], { duration: 1000, iterations: Infinity });
    return box;
  };
  const endStart = (ownRingIn = OWN_RING_BACK_MS) => {
    if (!begun) return;
    clearInterval(looks);
    begun = looks = 0;
    opening = false;
    ownBack = setTimeout(hideOwnRing, ownRingIn, false);
    if (ring) ring.remove();
    ring = null;
  };
  const lookAtStart = () => {
    const now = performance.now();
    const player = document.querySelector(PLAYER);
    const failed = player && [...player.querySelectorAll('.ytp-error')].some(part => part.getClientRects().length);
    const video = player && player.querySelector('video');
    // The page can open after its video plays, or while the one before still does.
    if (video && !video.paused && video.readyState > 2) { endStart(NEXT_TRY_MS); return; }
    if (opening && player) {
      opening = false;
      dropped = now;
    }
    if ((!player && !opening) || failed || (dropped && now - dropped > NEXT_TRY_MS) || now - begun > LONGEST_START_MS) { endStart(); return; }
    if (!player || ring || now - begun < RING_AFTER_MS) return;
    ring = makeRing(player.clientWidth < 600 ? 44 : 64);
    player.append(ring);
    ring.animate([{ opacity: 0 }, { opacity: 1 }], 200);
  };
  const follow = () => {
    hideOwnRing(true);
    if (!begun) begun = performance.now();
    if (!looks) looks = setInterval(lookAtStart, 50);
  };
  const pageOpened = () => {
    if (!document.documentElement) { requestAnimationFrame(pageOpened); return; }
    const id = location.pathname === '/watch' ? new URLSearchParams(location.search).get('v') : '';
    if (id === openVideo) return;
    openVideo = id;
    begun = id ? performance.now() : begun;
    opening = Boolean(id);
    if (id) follow();
    else endStart();
  };
  const followStart = ({ type, target }) => {
    if (target.localName !== 'video' || !target.closest(PLAYER)) return;
    // A pause between two tries is of the video before.
    if (type === 'playing' || (type === 'pause' && !opening && !dropped)) endStart();
    else if (type === 'play' && target.readyState < 3) {
      opening = false;
      dropped = 0;
      follow();
    } else if (type === 'emptied' && begun) dropped = performance.now();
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
  const changes = new MutationObserver(found => {
    if (YOUTUBE) { hush(); pageOpened(); } // at once: it isn't to be seen first
    if (found.some(change => change.target !== document.documentElement)) soon();
  });
  const watch = root => {
    if (watched.has(root)) return;
    watched.add(root);
    changes.observe(root, { childList: true, subtree: true, attributes: true, attributeFilter: ['href', 'src'] });
    for (const name of ['play', 'pause', 'ended', 'emptied', 'loadedmetadata']) root.addEventListener(name, soon, true);
  };
  watch(document);
  if (YOUTUBE) {
    pageOpened();
    hush();
    for (const name of ['play', 'playing', 'pause', 'emptied']) document.addEventListener(name, followStart, true);
  }
  addEventListener('scroll', moved, { capture: true, passive: true });
  addEventListener('resize', moved, { passive: true });
  addEventListener('load', soon);
  if (!floats) addEventListener('pointermove', pointerMoved, { capture: true, passive: true });
  addEventListener('pageshow', event => { if (event.persisted) { playing = null; soon(); } });
  document.addEventListener('visibilitychange', soon);
  soon();
  return answer;
})
