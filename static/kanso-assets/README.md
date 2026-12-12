# KansoOS visual assets

Original procedural SVG and CSS. No external libraries, fonts, image requests or Japanese characters.

## Website
Open web/demo.html through a local HTTP server (e.g. `python3 -m http.server 8000` from this directory). The gallery is a standalone demonstration, not a replacement for live templates. Copy web/kanso.css and the svg directory into your static assets. Use the k-* classes to avoid collisions. The CSS does set root colors and body defaults; scope or merge those if your existing layout requires it. The icon sprite can be used with `<svg class="k-icon"><use href="/static/svg/icons.svg#kernel"/></svg>`; individual icons are also included. The five mascot poses are standalone SVGs, with the same seven letter identities and palette. The wordmark and favicon are separate files. The older hero animation is included unchanged for integration with its original canvas and replay IDs.

## Boot
boot/boot-screen.svg and boot/boot-ready.svg share a 1280x720 viewBox; scale uniformly and center on a charcoal framebuffer. boot-preview.html demonstrates a ten-second simulated boot, not measured progress. The OS renderer should draw the static SVG once, then draw a progress strip (x=440, y=470, width=400, height=5 in reference coordinates) and actual state text as service events arrive. Never delay boot for animation. If progress is unknown, show stage labels instead of percentages. The SVGs use basic paths, rectangles, groups and text/tspan; your renderer needs those features and a local font. The PNG fallback can be used if SVG text is unsupported. No scripting is embedded in boot SVGs. On desktop ready, immediately remove the splash. Boot preview is browser-only, not AiLang boot code.

## Validation
SVG XML and JavaScript syntax checked. Browser and actual OS renderer behavior not tested. Demo content is illustrative and not live data. No Japanese characters or external fonts.
