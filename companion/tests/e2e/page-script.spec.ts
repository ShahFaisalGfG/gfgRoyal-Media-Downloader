import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';

// gfgmd/assets/page.js, which both apps run in the pages of their Browser: which video its buttons take, and where
// they are. Android has a floating one for the playing video too (`floats`).

const SCRIPT = readFileSync(new URL('../../../gfgmd/assets/page.js', import.meta.url), 'utf8');
const PICTURE = '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180"><rect width="320" height="180"/></svg>';
const THUMBNAIL = `<img src="data:image/svg+xml,${encodeURIComponent(PICTURE)}" width="320" height="180" style="display:block">`;
const CARD = `<div class="card" style="width:320px"><a href="/films/8" style="display:block">${THUMBNAIL}</a><span>12:34</span></div>`;

/** Open a page with this body at an address, start its videos, and run the script in it. */
async function open(page: Page, path: string, body: string, floats: boolean, screen?: { width: number; height: number }): Promise<void> {
  if (screen) await page.setViewportSize(screen);
  await page.route('**/films**', (route) =>
    route.fulfill({ contentType: 'text/html', body: `<!doctype html><body style="margin:0;font:16px sans-serif">${body}</body>` }));
  await page.goto(path);
  await page.evaluate(async () => {
    for (const video of document.querySelectorAll<HTMLVideoElement>('video:not([data-rests])')) {
      const canvas = document.createElement('canvas');
      const drawing = canvas.getContext('2d');
      setInterval(() => drawing?.fillRect(Math.random() * 99, 0, 9, 9), 40);
      video.muted = true;
      video.srcObject = canvas.captureStream(25);
      await video.play();
    }
  });
  await page.evaluate(`window.said = []; (${SCRIPT.replace(/^(\/\/.*\n)+/, '').trim()})((text) => said.push(JSON.parse(text)), ${floats})`);
  await page.waitForTimeout(900);
}

const said = (page: Page): Promise<{ playing?: boolean; press?: { link?: string; preview?: boolean; playing?: boolean; advert?: boolean } }[]> =>
  page.evaluate('said');
const pressed = async (page: Page) => (await said(page)).filter((word) => word.press).map((word) => word.press);
/** Where the wide button is; null when there is none. */
const wide = (page: Page) => page.evaluate(() => {
  const found = [...document.querySelectorAll('div')].find((box) => box.style.width === 'max-content');
  const box = found?.getBoundingClientRect();
  return box ? { x: box.x, y: box.y, width: box.width, height: box.height } : null;
});

test('the playing video gets its button under it, without moving the page around', async ({ page }) => {
  await open(page, '/films/7', '<video style="display:block;width:800px;height:450px"></video><h1>Film</h1>', false);
  const box = await wide(page);
  expect(box?.y).toBeGreaterThanOrEqual(450);
  expect(box?.y).toBeLessThan(500);
  await page.mouse.click(box!.x + 40, box!.y + 18);
  expect(await pressed(page)).toMatchObject([{ playing: true }]);
});

test('a player that cuts off what is under its video has the button after it', async ({ page }) => {
  await open(page, '/films/7', `<main><div style="position:relative;overflow:hidden;width:800px;height:450px">
    <div style="position:absolute;inset:0"><video style="width:100%;height:100%"></video></div></div><h1>Film</h1></main>`, false);
  const box = await wide(page);
  expect(box?.y).toBeGreaterThanOrEqual(450);
  await page.mouse.click(box!.x + 40, box!.y + 18);
  expect(await pressed(page)).toHaveLength(1);
});

test('the button never lies over the text after a player of a fixed height', async ({ page }) => {
  await open(page, '/films/7', `<main><div style="position:relative;height:450px"><div style="position:absolute;inset:0">
    <video style="width:800px;height:450px"></video></div></div><h1>Film</h1></main>`, false);
  const box = await wide(page);
  expect(box?.y).toBeGreaterThanOrEqual(450);
  const heading = await page.locator('h1').boundingBox();
  expect(heading!.y).toBeGreaterThanOrEqual(box!.y + box!.height);
});

test('without room under it, the playing video has the small button on it', async ({ page }) => {
  await open(page, '/films/7', '<div style="position:fixed;inset:0;overflow:hidden"><video style="width:100%;height:100%"></video></div>', false);
  expect(await wide(page)).toBeNull();
  await page.mouse.click(24, 24);
  expect(await pressed(page)).toMatchObject([{ playing: true }]);
});

for (const floats of [false, true]) {
  test(`a preview that plays over its thumbnail is that link's video${floats ? ', on Android too' : ''}`, async ({ page }) => {
    await open(page, '/films', `${CARD}<video style="position:absolute;left:0;top:0;width:320px;height:180px;pointer-events:none"></video>`, floats);
    expect(await said(page)).toEqual([]);
    expect(await wide(page)).toBeNull();
    await page.mouse.click(24, 24);
    expect(await pressed(page)).toEqual([{ link: new URL('/films/8', page.url()).href, preview: true }]);
  });
}

test("Android's playing video has the button under it beside the floating one, and none on it", async ({ page }) => {
  await open(page, '/films/7', '<video style="display:block;width:100%;height:240px"></video><h1>Film</h1>', true, { width: 400, height: 800 });
  expect(await said(page)).toEqual([{ playing: true }]);
  const box = await wide(page);
  expect(box?.y).toBeGreaterThanOrEqual(240);
  expect(box).toMatchObject({ width: 44, height: 44 }); // its icon alone
  await page.mouse.click(24, 24);
  expect(await pressed(page)).toEqual([]);
  await page.mouse.click(box!.x + 22, box!.y + 22);
  expect(await pressed(page)).toMatchObject([{ playing: true, advert: false }]);
});

const FILM = '<video style="display:block;width:800px;height:450px"></video>';
for (const [name, body, advert] of [
  ['a player that says so', `<div class="player ad-playing">${FILM}</div>`, true],
  ['a part for adverts over the film', `<div style="position:relative;width:800px;height:450px"><video data-rests style="width:800px;height:450px"></video>
    <div class="ima-ad-container" style="position:absolute;inset:0">${FILM}</div></div>`, true],
  ['a skip button', `<div style="position:relative;width:800px;height:450px">${FILM}<span style="position:absolute;right:0;bottom:0">Skip ad in 5</span></div>`, true],
  ['a hidden skip button', `<div style="position:relative;width:800px;height:450px">${FILM}<span style="display:none">Skip ad</span></div>`, false],
  ['a player that can show adverts', `<div class="player no-ads ads-enabled video-ads">${FILM}</div>`, false],
] as const) {
  test(`${name} ${advert ? 'tells of an advert' : 'is no advert'}`, async ({ page }) => {
    await open(page, '/films/7', `${body}<h1>Film</h1>`, false);
    const box = await wide(page);
    await page.mouse.click(box ? box.x + 40 : 24, box ? box.y + 18 : 24);
    expect(await pressed(page)).toMatchObject([{ playing: true, advert }]);
  });
}

for (const [screen, shown] of [[450, true], [300, false]] as const) {
  test(`YouTube's phone page ${shown ? 'has the button beside Subscribe' : 'too narrow for it keeps its row as it was'}`, async ({ page }) => {
    await page.route('https://m.youtube.com/**', (route) => route.fulfill({ contentType: 'text/html', body: `<!doctype html>
      <body style="margin:0"><video style="display:block;width:100%;height:253px"></video><div style="display:flex;justify-content:space-between">
      <div class="ytCompactChannelBarViewModelButtons" style="display:flex"><button style="width:130px;height:32px">Subscribe</button></div>
      <div class="ytCompactifyVideoActionBarViewModelActionButtons" style="display:flex;flex:1;justify-content:flex-end"><button
      style="flex:none;width:130px;height:32px">Like</button></div></div></body>` }));
    await open(page, 'https://m.youtube.com/watch?v=7', '', true, { width: screen, height: 800 });
    const box = await wide(page);
    if (shown) expect(box).toMatchObject({ x: 138, height: 44 });
    else expect(box).toBeNull();
  });
}

test('a film behind its advert has no button of its own beside the one under the player', async ({ page }) => {
  const film = 'style="position:absolute;inset:0;width:800px;height:450px"';
  await open(page, '/films/7', `<div style="position:relative;width:800px;height:450px"><video data-rests ${film}></video>
    <video ${film}></video></div><h1>Film</h1>`, false);
  expect(await wide(page)).not.toBeNull();
  await page.mouse.click(24, 24);
  expect(await pressed(page)).toEqual([]);
});

test('a card cut off by the list it scrolls in has no button outside of the list', async ({ page }) => {
  await open(page, '/films', `<div style="height:200px;overflow:auto"><div style="height:230px"></div>${CARD}</div><p style="height:400px"></p>`, false);
  await page.mouse.click(24, 254);
  expect(await pressed(page)).toEqual([]);
  await page.evaluate(() => document.querySelector('div')?.scrollTo(0, 230));
  await page.waitForTimeout(900);
  await page.mouse.click(24, 40);
  expect(await pressed(page)).toHaveLength(1);
});

test('a button is cut off at the edge of a list, also one that starts to scroll later', async ({ page }) => {
  const second = CARD.replace('/films/8', '/films/9');
  await open(page, '/films', `<h2 style="margin:0;height:100px">Heading</h2><div id="list">${CARD}${second}</div>`, false);
  await page.evaluate(() => {
    const list = document.querySelector('#list') as HTMLElement;
    list.style.cssText = 'height:200px;overflow:auto';
    list.scrollTo(0, 20);
  });
  await page.waitForTimeout(900);
  await page.mouse.click(24, 95); // its upper part, over the heading
  await page.mouse.click(24, 324); // the second card's, below the list
  expect(await pressed(page)).toEqual([]);
  await page.mouse.click(24, 112);
  expect(await pressed(page)).toMatchObject([{ preview: true }]);
});

test('a short row of a playlist has its button too, and a small icon has none', async ({ page }) => {
  const row = (link: string, width: number, picture: string) =>
    `<div style="height:100px">${CARD.replace('/films/8', link).replace('display:block"><img', `display:block;width:${width}px"><img`)
      .replace('width="320" height="180"', picture)}</div>`;
  await open(page, '/films', row('/films/8', 240, 'width="96" height="54"') + row('/films/9', 40, 'width="40" height="40"'), false);
  await page.evaluate(() => document.addEventListener('click', (event) => event.preventDefault())); // a missed press stays here
  await page.mouse.click(20, 20);
  await page.mouse.click(20, 120);
  expect(await pressed(page)).toEqual([{ link: new URL('/films/8', page.url()).href, preview: true }]);
});

test("YouTube's notice about blocked ads is hidden in any language, and its box shows the next message", async ({ page }) => {
  const body = `<!doctype html><body><tp-yt-paper-toast style="position:fixed;left:16px;bottom:16px"></tp-yt-paper-toast></body>`;
  await page.route('https://www.youtube.com/**', (route) => route.fulfill({ contentType: 'text/html', body }));
  await open(page, 'https://www.youtube.com/watch?v=7', '', false);
  const toast = page.locator('tp-yt-paper-toast');
  const say = (html: string) => toast.evaluate((element, text) => { element.innerHTML = text; }, html);
  await say('Saved to Watch later');
  await expect(toast).toBeVisible();
  await say('Unterbrechungen? <a href="https://support.google.com/youtube/answer/3037019?hl=de">Mehr dazu</a>');
  await expect(toast).toBeHidden();
  await say('Saved to Watch later');
  await expect(toast).toBeVisible();
  await say('<span>Experiencing interruptions?</span><button>Find out why</button>');
  await expect(toast).toBeHidden();
});

for (const [name, host, width] of [['YouTube', 'www', 1200], ['its phone page', 'm', 412]] as const) {
  test(`one steady ring shows while a video starts again and again on ${name}`, async ({ page }) => {
    const body = `<!doctype html><body style="margin:0"><div id="movie_player" style="position:relative;width:min(100vw,800px);height:300px;background:#000">
      <video data-rests style="width:100%;height:100%"></video><div class="ytp-spinner" style="position:absolute;top:0;width:64px;height:64px"></div></div>
      <ytm-app><div class="spinner" style="width:32px;height:32px"></div></ytm-app>
      <div id="inline-preview-player"><video data-rests></video></div></body>`;
    await page.route(`https://${host}.youtube.com/**`, (route) => route.fulfill({ contentType: 'text/html', body }));
    await open(page, `https://${host}.youtube.com/watch?v=7`, '', false, { width, height: 700 });
    const own = page.locator('.ytp-spinner');
    const ring = page.locator('#movie_player > div[aria-hidden]');
    const happens = (...names: string[]) => page.evaluate((events) => {
      for (const event of events) document.querySelector('video')?.dispatchEvent(new Event(event));
    }, names);

    // The ring is there from the moment the video's page opens, and the page's own ones stay away.
    await expect(ring).toHaveCount(1);
    await expect(own).toBeHidden();
    await expect(page.locator('ytm-app > .spinner')).toBeHidden();
    await happens('play', 'playing');
    await expect(ring).toHaveCount(0);
    await expect(own).toBeVisible();

    // So it is when another video opens in the same page, where the one before is paused first.
    await page.evaluate(() => { history.pushState({}, '', '/watch?v=8'); document.body.append(document.createElement('p')); });
    await expect(own).toBeHidden();
    await expect(ring).toHaveCount(1);
    await ring.evaluate((element) => { element.dataset.first = 'yes'; });
    await happens('pause', 'emptied', 'play');
    await expect(ring).toHaveAttribute('data-first', 'yes');
    await happens('playing');
    await expect(ring).toHaveCount(0);

    // A page that opens after its video plays has no ring over it.
    await page.evaluate(() => {
      const video = document.querySelector('video')!;
      Object.defineProperties(video, { paused: { value: false, configurable: true }, readyState: { value: 4, configurable: true } });
      history.pushState({}, '', '/watch?v=9');
      document.body.append(document.createElement('p'));
    });
    await page.waitForTimeout(1000);
    await expect(ring).toHaveCount(0);
    await page.evaluate(() => {
      const video = document.querySelector('video') as unknown as Record<string, unknown>;
      delete video.paused;
      delete video.readyState;
    });

    // A video that starts at once gets no ring.
    await happens('emptied', 'play', 'waiting');
    await page.waitForTimeout(300);
    await happens('playing');
    await page.waitForTimeout(700);
    await expect(ring).toHaveCount(0);
    await expect(own).toBeVisible();

    // One that YouTube holds back keeps the same ring through every new try.
    await happens('emptied', 'play', 'waiting');
    await expect(ring).toHaveCount(1);
    await expect(own).toBeHidden();
    await ring.evaluate((element) => { element.dataset.first = 'yes'; });
    for (let turn = 0; turn < 3; turn++) {
      await happens('emptied');
      await page.waitForTimeout(400);
      await expect(ring).toHaveAttribute('data-first', 'yes');
      await happens('play', 'waiting');
    }
    await happens('playing');
    await expect(ring).toHaveCount(0);
    await expect(own).toBeVisible();

    // An error, a pause, and a video that was closed end it.
    await happens('play');
    await expect(ring).toHaveCount(1);
    await page.evaluate(() => document.querySelector('#movie_player')?.insertAdjacentHTML('beforeend', '<div class="ytp-error">Sign in</div>'));
    await expect(ring).toHaveCount(0);
    await page.evaluate(() => document.querySelector('.ytp-error')?.remove());
    await happens('play');
    await expect(ring).toHaveCount(1);
    await happens('pause');
    await expect(ring).toHaveCount(0);
    await happens('play');
    await expect(ring).toHaveCount(1);
    await happens('emptied');
    await expect(ring).toHaveCount(0, { timeout: 9000 });

    // A preview in a list is none of it.
    await page.evaluate(() => document.querySelectorAll('video')[1]?.dispatchEvent(new Event('play')));
    await page.waitForTimeout(500);
    await expect(page.locator('div[aria-hidden]')).toHaveCount(0);
  });
}
