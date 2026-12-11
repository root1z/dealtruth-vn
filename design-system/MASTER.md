# DealTruth VN — Design System Master (`Warm Editorial Ledger`)

## 1. Visual Identity & Anti-AI Principles
- **Theme**: *Warm Editorial Ledger* — inspired by print financial audit ledgers (*Financial Times*, *Stripe Press*).
- **Strict Bans**: No dark-slate neon blue/purple gradients, no glowing pill badges, no 4-card uniform KPI grids, no emoji icons (`lucide-react` strokes `1.75` only), no raw hardcoded colors inside components.

## 2. Color Tokens (WCAG AA `>= 4.5:1`)

| Token | Paper Light (`paper`, default) | Warm Ink Night (`night`, 0h sale mode) | Usage |
| :--- | :--- | :--- | :--- |
| `--bg-canvas` | `#F6F2EA` | `#151311` | Global page background with subtle paper-grain SVG (`opacity: 0.025`) |
| `--bg-sheet` | `#FCFBF8` | `#1D1A17` | Audit dossier panel, selected ledger row, modals, chart canvas |
| `--bg-inset` | `#EFEAE0` | `#26221E` | Secondary receipt column, inputs, unselected row tint |
| `--ink-primary` | `#171412` | `#F2ECE2` | Headings, active text, ledger numbers (`> 13:1`) |
| `--ink-secondary` | `#4A443C` | `#C8BFAF` | Supporting descriptions, breakdown labels |
| `--ink-muted` | `#665E54` | `#A39A8D` | Column headers, timestamps, muted metadata (`>= 5.4:1`) |
| `--border-hair` | `#DDD5C7` | `#332E28` | `1px` ledger rules, vertical rail dividers |
| `--border-ink` | `#171412` | `#E2D9CB` | Double masthead rule, active ledger indicator, press stamps |
| `--audit-real` | `#1A6B4A` (`#E7F3EC`) | `#4EAD7F` (`rgba(78,173,127,0.14)`) | Genuine deals, clean normal baseline line |
| `--audit-modest` | `#2A5E7A` (`#E7F1F6`) | `#6BA9CC` (`rgba(107,169,204,0.14)`) | Modest deals, campaign date shading |
| `--audit-fake` | `#C43B27` (`#FCECE9`) | `#E86855` (`rgba(232,104,85,0.16)`) | Vermilion audit red — fake pump-and-drop & pump zone |
| `--audit-amber` | `#9A6310` (`#FAF1E1`) | `#DFA044` (`rgba(223,160,68,0.15)`) | 90-day floor marker, extension queue, Layer-3 promo |

## 3. Typography Stack (Vietnamese Diacritic Native)
- `--font-display`: `'Newsreader', Georgia, 'Times New Roman', serif` — masthead, SKU audit titles.
- `--font-sans`: `'Be Vietnam Pro', system-ui, sans-serif` — body prose, controls, filters.
- `--font-mono`: `'IBM Plex Mono', ui-monospace, monospace` — `font-variant-numeric: tabular-nums` for VND currency, percentages, timestamps, trap codes, press-stamps.

## 4. Layout, Geometry & Accessibility
- **Radii**: Sharp editorial corners (`2px` badges/buttons/inputs, `3px` ledger containers, `0` shadows or subtle flat paper lift).
- **Split Ledger**: `41%` Master Watchlist Ledger / `59%` Sticky Audit Dossier on `>= 1080px`; single-column drill-down with `← Quay lại Sổ` on `< 1080px`.
- **A11y**: Every status badge pairs an icon with text; keyboard focus rings use `2px solid var(--border-ink)` with `2px` offset; modals support `Escape`; mobile buttons/inputs meet `>= 44px` hit height; `@media (prefers-reduced-motion: reduce)` disables transitions.
