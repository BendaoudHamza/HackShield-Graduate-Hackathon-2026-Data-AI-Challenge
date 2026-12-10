---
name: "VeriClaim AXA"
description: "Corporate, trustworthy, high-clarity design system for AXA France internal auto claims triage powered by AI agents."
---

## Overview

VeriClaim is an internal desktop web application (1440 px) for AXA claims handlers (*gestionnaires sinistres*) to triage auto insurance claims with AI agents. The aesthetic is **Corporate / Modern**: crisp white surfaces, generous whitespace, an 8 px spacing grid, simple geometric containers (cards, tables, tabs, badges), and strict adherence to AXA's visual identity. Every decision, evidence item, and fraud signal must be immediately scannable, auditable, and neutral in tone.

## Colors

The palette anchors on **AXA Blue** (`#00008F`) for primary navigation, active states, and key actions, paired sparingly with **AXA Red** (`#FF1721`) reserved strictly for the brand logo line, critical alerts, and fraud review outlines. Neutral greys (`#FFFFFF`, `#F5F5F5`, `#D9D9D9`, `#333333`, `#5F5F5F`) establish a calm, high-contrast workspace meeting WCAG AA.

- **Primary (`#00008F`):** Header accents, primary buttons, active tabs, links, and info badges.
- **Accent / Danger (`#FF1721`):** Brand slash, critical errors, and `Revue fraude` outline/dot — never a filled red alarm.
- **Status roles:** Success green (`#138636`) for `Couvert`, Warning amber (`#AB6600`, adjusted from `#C77700` for WCAG AA contrast) for `Indéterminé` and `Revue humaine`, Neutral grey for `Non couvert` and error-state chips.

```yaml
colors:
  primary: "#00008F"
  on-primary: "#FFFFFF"
  primary-container: "#E0E0FF"
  on-primary-container: "#00006E"
  primary-tint: "#F1EFFF"
  axa-red: "#FF1721"
  surface: "#FFFFFF"
  on-surface: "#333333"
  surface-panel: "#F5F5F5"
  on-surface-panel: "#333333"
  on-surface-muted: "#5F5F5F"
  outline: "#D9D9D9"
  outline-strong: "#B0B0B0"
  success: "#138636"
  on-success: "#FFFFFF"
  success-tint: "#EAF6ED"
  on-success-tint: "#0E6628"
  warning: "#AB6600"
  warning-tint: "#FFF4E5"
  on-warning-tint: "#7A4800"
  info: "#00008F"
  on-info: "#FFFFFF"
  info-tint: "#E8E8FA"
  on-info-tint: "#00008F"
  danger-tint: "#FFEDEA"
  on-danger-tint: "#B30008"
  neutral-tint: "#EEEEEE"
  on-neutral-tint: "#4A4A4A"
  blue-100: "#E0E0FF"
  blue-300: "#9DA3FF"
  blue-600: "#2F36AC"
  blue-900: "#00008F"
```

## Typography

VeriClaim uses **Inter** for all French UI copy, headings, tables, and KPIs (with `tabular-nums` on all figures, amounts, latencies, and scores), paired with **Source Code Pro** (`mono`) for technical identifiers such as evidence IDs (`ev-pdf-estimate-amount`), clause IDs (`C-01`), claim IDs, and error codes (`low_quality`).

```yaml
typography:
  display-lg:
    fontFamily: "Inter"
    fontSize: 32px
    fontWeight: 700
    lineHeight: 40px
    letterSpacing: -0.5px
  headline-lg:
    fontFamily: "Inter"
    fontSize: 24px
    fontWeight: 700
    lineHeight: 32px
    letterSpacing: -0.25px
  headline-md:
    fontFamily: "Inter"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 26px
    letterSpacing: -0.1px
  title-md:
    fontFamily: "Inter"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: 0px
  body-md:
    fontFamily: "Inter"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 20px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0px
  label-lg:
    fontFamily: "Inter"
    fontSize: 14px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: 0px
  label-md:
    fontFamily: "Inter"
    fontSize: 12px
    fontWeight: 600
    lineHeight: 16px
    letterSpacing: 0.1px
  label-sm:
    fontFamily: "Inter"
    fontSize: 11px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0.2px
  mono-md:
    fontFamily: "Source Code Pro"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 18px
    letterSpacing: 0px
  mono-sm:
    fontFamily: "Source Code Pro"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0px
```

## Layout & Spacing

Designed for a **1440 px desktop** viewport with a centered `max-w-[1376px]` container (32 px horizontal page padding) and a strict **8 px spacing grid** (with 4 px half-steps for micro-gaps inside badges and chips). Multi-column KPI grids, split detail layouts, and tables use CSS Grid with `gap-4` (16 px) or `gap-6` (24 px).

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 16px
  gutter-lg: 24px
  gutter-xl: 32px
  section: 32px
  page-margin: 32px
```

## Elevation & Depth

VeriClaim uses **low-contrast outlines** (`1px solid #D9D9D9`) on crisp `#FFFFFF` cards and `#F5F5F5` secondary panels. No heavy drop shadows, no glassmorphism, no decorative gradients, and no `border-l-4` accent stripes on standard cards.

## Shapes

Simple, disciplined rectangular geometry: `4px` (`sm`) for badges, evidence chips, and clause chips; `6px` (`DEFAULT`) for buttons and form inputs; `8px` (`md`) for cards, tables, and alert banners; `9999px` (`full`) for status pills and fraud risk dots.

```yaml
rounded:
  sm: 4px
  DEFAULT: 6px
  md: 8px
  lg: 12px
  full: 9999px
```

## Motion & Micro-interaction

Subtle, immediate state transitions (`100ms` ease-out) on hover, tab switching, and evidence chip highlighting. No looping animations or layout-shifting transitions.

```yaml
motion:
  state-change:
    duration: 100ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 150ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
```

## Voice & Content Strategy

- **Language:** French for all UI labels, headings, descriptions, letters, and disclaimers. Technical identifiers (`ev-pdf-estimate-amount`, `C-01`, `low_quality`, `CLM-SYN-001`) remain unchanged in monospace.
- **Tone:** Factual, neutral, and non-accusatory — especially on fraud review screens (*« Vérifications complémentaires requises »*, *« Un signal n'est pas une preuve de fraude (clause C-04). »*).
- **Numbers & Currency:** French spacing (`1 550 EUR`, `95 %`, `0.73`, `1 240 ms`) with `tabular-nums`.

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Badge** → `@components/badge.html` — `badge-numeric`, `badge-dot`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Table** → `@components/table.html` — `table-standard`, `table-interactive`, `table-selectable`
- **Tabs** → `@components/tabs.html` — `tabs-horizontal`, `tabs-with-icon`
