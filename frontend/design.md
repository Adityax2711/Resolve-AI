# Design: ResolveAI

The locked system. Every Hallmark run reads this first and pages share it. Change it on purpose; the file is the rule.

## System
- Genre: modern-minimal
- Shape of the first page: app screen (Operations Overview with AI Investigation Launcher, hairline KPI strip, currency ledger, and charts)
- Theme: Console (colourway: graphite)
- Axes: dark/grotesk-sans/chromatic-amber, posture: restrained

## Tokens
`src/app/tokens.css` is the source of truth. The roles:
```css
:root {
  --color-paper: oklch(17% 0.008 250);
  --color-paper-2: oklch(21% 0.009 250);
  --color-paper-3: oklch(13.5% 0.007 250);
  --color-ink: oklch(95% 0.005 250);
  --color-ink-2: oklch(83% 0.008 250);
  --color-muted: oklch(71% 0.01 250);
  --color-rule: oklch(31% 0.01 250);
  --color-rule-2: oklch(42% 0.012 250);
  --color-accent: oklch(82% 0.15 80);
  --color-accent-ink: oklch(18% 0.04 75);
  --color-accent-soft: oklch(29% 0.05 80);
  --color-focus: oklch(82% 0.15 80);
  --color-cool: oklch(77% 0.12 245);
  --color-cool-soft: oklch(29% 0.05 245);
  --color-ok: oklch(76% 0.15 150);
  --color-ok-soft: oklch(24.5% 0.03 150);
  --color-bad: oklch(70% 0.17 25);
  --color-bad-soft: oklch(24.5% 0.035 25);
  --font-display: "Host Grotesk", ui-sans-serif, system-ui, sans-serif;
  --font-body: var(--font-display);
  --font-outlier: "Atkinson Hyperlegible Mono", ui-monospace, monospace;
  --radius-card: 10px;
  --radius-pill: 6px;
  --rule-hair: 1px;
  --shadow-card: none;
}
```
Meaning contract: amber (`--color-accent`) marks operator decisions, human reviews, and primary actions; cool blue (`--color-cool`) marks AI/system instrument telemetry and readings.

## Controls
- Primary: amber fill (`--color-accent`) with `--color-accent-ink` · 6px radius · 36px height (44px hit target)
- Secondary: 1px `--color-rule-2` hairline outline on `--color-paper-2` · same radius and height

## Motion
- Character: severe; state transitions only (`--dur-micro`, `--dur-short`); no entrance reveal or hover lift; reduced motion ends immediately.

## Exports
`src/app/tokens.css`, `src/app/base.css`, and `@theme inline` utility mappings in `src/app/globals.css`.
