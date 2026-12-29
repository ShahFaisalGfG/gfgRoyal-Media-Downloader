// Lists uBlock Origin's page scripts, and its stand-ins for files that are blocked, the way adblock-rust reads them
// (its Resource type). core/filter_lists.py runs this with Deno, which may only read the unpacked files. The
// Android app does the same in a WebView (assets/scripts.html).
const folder = new URL(Deno.args[0]);
const TYPES = {js: 'application/javascript', gif: 'image/gif', png: 'image/png', html: 'text/html', txt: 'text/plain',
  xml: 'text/xml', json: 'application/json', css: 'text/css', mp3: 'audio/mp3', mp4: 'video/mp4'};
const base64 = bytes => {
  let text = '';
  for (let at = 0; at < bytes.length; at += 8192) text += String.fromCharCode(...bytes.subarray(at, at + 8192));
  return btoa(text);
};
const found = [];
const {builtinScriptlets} = await import(new URL('js/resources/scriptlets.js', folder));
for (const script of builtinScriptlets) {
  found.push({
    name: script.name,
    aliases: script.aliases ?? [],
    kind: {mime: script.name.endsWith('.fn') ? 'fn/javascript' : 'application/javascript'},
    content: base64(new TextEncoder().encode(script.fn.toString())),
    dependencies: script.dependencies ?? [],
    permission: script.requiresTrust ? 1 : 0,
  });
}
const {default: standIns} = await import(new URL('js/redirect-resources.js', folder));
for (const [name, about] of standIns) {
  let content;
  try {
    content = await Deno.readFile(new URL(`web_accessible_resources/${name}`, folder));
  } catch {
    continue; // the package names one it doesn't hold
  }
  found.push({name, aliases: [].concat(about.alias ?? []), kind: {mime: TYPES[name.split('.').pop()] ?? 'text/plain'},
    content: base64(content)});
}
await Deno.stdout.write(new TextEncoder().encode(JSON.stringify(found)));
