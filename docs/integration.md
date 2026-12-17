# Integration: adding AU Saathi to a website

Code: `widget/`. Try it with `npm run demo` (see the README). Screenshots: `docs/screenshots/widget-*.png`.

## Option 1: one script tag
Works on any page, with no build step. The script loads with `defer`, so the page renders first and nothing on it moves.
The bundle is about 40 KB.

```html
<script defer src="https://cdn.example/au-saathi/0.1.0/au-saathi.js"
  data-api="https://saathi-api.example"
  data-site-key="demo-public-key"
  data-position="bottom-right"
  data-primary-color="#5b2483"
  data-lang="auto"></script>
```

## Option 2: npm package
For sites built with React, Angular, Vue or similar. The package `au-saathi-widget` ships typed ES modules. It is not on the public
npm registry yet: run `npm pack` in `widget/` to get `au-saathi-widget-0.1.0.tgz`, then `npm install <path to that file>` in the site.

```js
import { mount } from "au-saathi-widget";

const widget = mount({ api: "https://saathi-api.example", siteKey: "demo-public-key", lang: "auto" });
// widget.open(), widget.close(), widget.remove()
```

## Settings

| Setting | Script tag | npm | Values | Default |
|---|---|---|---|---|
| API address | `data-api` | `api` | URL | required |
| Site key | `data-site-key` | `siteKey` | public key listed in `WIDGET_SITE_KEYS` | required |
| Position | `data-position` | `position` | `bottom-right`, `bottom-left` | `bottom-right` |
| Brand colour | `data-primary-color` | `primaryColor` | hex colour, darkened automatically if contrast is too low | AU purple |
| Language | `data-lang` | `lang` | `auto`, `en`, `hi`, `hinglish` | `auto` (follows each question) |

On the server (`.env`): `WIDGET_ALLOWED_ORIGINS` (sites allowed to use the API), `WIDGET_SITE_KEYS`,
`WIDGET_SESSION_SECRET` (keeps sessions valid across restarts), and the rate limits.

## Security model
- **Isolation.** The widget lives in a shadow DOM, so the host page's styles and the widget's styles cannot affect each other.
  It renders answers as plain text plus links it builds itself. It never inserts HTML from the server.
- **Who may call the API.** The site key is public and only names the site. The browser's `Origin` header must be in
  `WIDGET_ALLOWED_ORIGINS` (checked by CORS and again when a session starts). The session token is signed, tied to that
  origin, and expires after 30 minutes.
- **Abuse limits.** Per minute: 15 questions per session, 60 requests per IP address, 20 new sessions per IP address. Above
  that, the API answers HTTP 429 with `Retry-After` and a polite message in all three languages.
  A script can fake the `Origin` header, so these limits are what protect the model budget.
- **No customer data.** The widget never asks for login details. OTPs, PINs, card, account, Aadhaar and PAN numbers typed by
  mistake are masked on the server before logging or any model call, and the customer gets a warning.
- **Content Security Policy.** The host page must allow the widget's CDN in `script-src` and the API address in `connect-src`. We have not yet tested the widget under a strict policy.
- **Read aloud** uses the browser's own speech synthesis (`speechSynthesis`), with an en-IN or hi-IN voice. The answer is not sent to us
  again; some voices are online (Chrome's Google voices), so the browser may send the text to its maker. The button is hidden in
  browsers without speech synthesis, and citation marks and web addresses are not read out.
- **Voice input** uses the browser's speech recognition, which in Chrome may send audio to Google. It is off unless the visitor presses the microphone.

## Versioning and rollback
- Versions follow semantic versioning. The script tag should point to a pinned version folder
  (`/au-saathi/0.1.0/au-saathi.js`), never "latest". Upgrading means changing the version in the tag; rolling back means changing it back.
- The API is versioned in its path (`/v1/...`). A breaking change gets `/v2` while `/v1` keeps working for one release.
- The search index is versioned by build time, and its `CURRENT` pointer can be moved back (see [ingestion.md](ingestion.md)).
