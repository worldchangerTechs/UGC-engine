---
name: UGC Studio
colors:
  surface: '#f7f9fb'
  surface-dim: '#d8dadc'
  surface-bright: '#f7f9fb'
  surface-container-lowest: '#ffffff'
  surface-container-low: '#f2f4f6'
  surface-container: '#eceef0'
  surface-container-high: '#e6e8ea'
  surface-container-highest: '#e0e3e5'
  on-surface: '#191c1e'
  on-surface-variant: '#464555'
  inverse-surface: '#2d3133'
  inverse-on-surface: '#eff1f3'
  outline: '#777587'
  outline-variant: '#c7c4d8'
  surface-tint: '#4d44e3'
  primary: '#3525cd'
  on-primary: '#ffffff'
  primary-container: '#4f46e5'
  on-primary-container: '#dad7ff'
  inverse-primary: '#c3c0ff'
  secondary: '#855300'
  on-secondary: '#ffffff'
  secondary-container: '#fea619'
  on-secondary-container: '#684000'
  tertiary: '#005338'
  on-tertiary: '#ffffff'
  tertiary-container: '#006e4b'
  on-tertiary-container: '#67f4b7'
  error: '#ba1a1a'
  on-error: '#ffffff'
  error-container: '#ffdad6'
  on-error-container: '#93000a'
  primary-fixed: '#e2dfff'
  primary-fixed-dim: '#c3c0ff'
  on-primary-fixed: '#0f0069'
  on-primary-fixed-variant: '#3323cc'
  secondary-fixed: '#ffddb8'
  secondary-fixed-dim: '#ffb95f'
  on-secondary-fixed: '#2a1700'
  on-secondary-fixed-variant: '#653e00'
  tertiary-fixed: '#6ffbbe'
  tertiary-fixed-dim: '#4edea3'
  on-tertiary-fixed: '#002113'
  on-tertiary-fixed-variant: '#005236'
  background: '#f7f9fb'
  on-background: '#191c1e'
  surface-variant: '#e0e3e5'
typography:
  display-lg:
    fontFamily: Inter
    fontSize: 32px
    fontWeight: '700'
    lineHeight: 40px
    letterSpacing: -0.025em
  headline-lg:
    fontFamily: Inter
    fontSize: 24px
    fontWeight: '600'
    lineHeight: 32px
    letterSpacing: -0.02em
  headline-md:
    fontFamily: Inter
    fontSize: 20px
    fontWeight: '600'
    lineHeight: 28px
    letterSpacing: -0.015em
  headline-sm:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: '600'
    lineHeight: 24px
    letterSpacing: -0.01em
  body-lg:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: '400'
    lineHeight: 24px
    letterSpacing: 0em
  body-md:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '400'
    lineHeight: 20px
    letterSpacing: 0em
  body-sm:
    fontFamily: Inter
    fontSize: 13px
    fontWeight: '400'
    lineHeight: 18px
    letterSpacing: 0em
  label-lg:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '500'
    lineHeight: 20px
    letterSpacing: 0em
  label-md:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: '500'
    lineHeight: 16px
    letterSpacing: 0.01em
  label-sm:
    fontFamily: Inter
    fontSize: 11px
    fontWeight: '600'
    lineHeight: 14px
    letterSpacing: 0.02em
rounded:
  sm: 0.25rem
  DEFAULT: 0.5rem
  md: 0.75rem
  lg: 1rem
  xl: 1.5rem
  full: 9999px
spacing:
  gutter: 1rem
  margin: 1.5rem
  space-xs: 0.25rem
  space-sm: 0.5rem
  space-md: 1rem
  space-lg: 1.5rem
  space-xl: 2rem
---

## Brand & Style

This design system supports a local, AI-powered short-form video creation and social media automation desktop web application. The interface is built for solo creators, social media managers, and lean marketing teams who need to script, render, score, and schedule high-volume video content without friction.

The emotional response is **focused, capable, and calm**: a workspace that feels like a precision creator studio rather than a noisy social feed. It combines **Corporate / Modern** clarity with **Minimalism**—generous light-neutral breathing room, crisp surface separation, and restrained color accents that reserve high saturation strictly for AI generation triggers, mode states (Test vs. Live), and performance metrics.

## Colors

The palette is anchored in a crisp, light-neutral canvas (`#F8FAFC`) paired with pure white elevated cards (`#FFFFFF`) and subtle slate borders (`#E2E8F0`). Deep slate (`#0F172A`) serves as the primary ink for headings and body copy, while muted slate (`#64748B`) handles secondary labels and metadata.

- **Primary (`#4F46E5` Electric Indigo):** Reserved for primary AI actions—generating scripts, triggering renders, and confirming automation workflows.
- **Secondary (`#F59E0B` Amber):** Dedicated to **Test Mode** indicators, draft states, and cautionary badges so creators never confuse sandbox runs with live publishing.
- **Tertiary (`#10B981` Emerald):** Indicates **Live Mode**, active publishing pipelines, and high script-quality scores.
- **Neutral (`#F8FAFC`):** Forms the application background, keeping the workspace airy and reducing eye strain during long editing sessions.

## Typography

**Inter** is used across all typographic roles to maintain a clean, utilitarian, and highly legible studio interface.

- **Tabular Numbers:** Enable `font-variant-numeric: tabular-nums` on all metric readouts, script quality scores, render progress percentages, and scheduled timestamps so columns and live counters align without jitter.
- **Hierarchy:** Headings use tight negative tracking (`-0.01em` to `-0.025em`) and semibold/bold weights (`600`–`700`) to anchor panels, while body copy remains at `14px` (`body-md`) for dense script-editing and queue-management views.

## Layout & Spacing

The application uses a **12-column fluid grid** optimized for desktop web viewports, paired with a persistent left navigation rail and a flexible main workspace.

- **Desktop (≥1280px):** 12-column fluid grid with `1rem` (`16px`) gutters and `1.5rem` (`24px`) outer canvas margins. Multi-pane studio views (e.g., Script Editor + Video Preview + Score Inspector) split into 4- or 6-column regions.
- **Tablet / Compact Desktop (768px–1279px):** Collapses the navigation rail to an icon-only bar and reflows multi-pane studio views into stacked 12-column sections.
- **Mobile (<768px):** Single-column fluid stack with `1rem` outer margins, prioritizing status monitoring and quick approvals over heavy timeline editing.

## Elevation & Depth

Visual hierarchy relies on **low-contrast outlines** combined with **subtle tonal layering** rather than heavy drop shadows.

- **Surface Separation:** The `#F8FAFC` canvas sits behind `#FFFFFF` cards and panels, separated by crisp `1px` borders in `#E2E8F0`.
- **Interactive & Floating Layers:** Modals, dropdown menus, and AI command popovers use a diffused, low-opacity ambient shadow (`0 10px 25px -5px rgba(15, 23, 42, 0.08)`) paired with a `1px` `#E2E8F0` border to lift cleanly above the workspace without feeling heavy.

## Shapes

A **Rounded (`2`)** shape language (`0.5rem` / `8px` base radius) gives the studio an approachable, modern feel without sacrificing precision.

- **Standard Controls (`0.5rem`):** Buttons, inputs, select menus, and compact list items.
- **Cards & Panels (`1rem` / `rounded-lg`):** Video project cards, script editor containers, and analytics widgets.
- **Modals & Drawers (`1.5rem` / `rounded-xl`):** Large creation dialogs and preview overlays.
- **Status Pills:** Mode indicators (Test Mode, Live Mode) and script score badges use full pill rounding (`9999px`) to distinguish metadata from clickable actions.

## Components

- **Buttons:** Primary AI actions use solid `#4F46E5` with `#FFFFFF` text (`label-lg`, `0.5rem` radius). Secondary actions use `#FFFFFF` backgrounds with `1px` `#E2E8F0` borders and `#0F172A` text. Destructive or warning actions remain subtle until hovered.
- **Mode & Status Chips:** Pill-shaped badges with `12%` opacity tinted backgrounds and matching high-contrast text—amber (`#F59E0B`) for **Test Mode**, emerald (`#10B981`) for **Live Mode** and high script scores (`85+`), and neutral slate for drafts.
- **Cards:** `#FFFFFF` surface, `1px` `#E2E8F0` border, `1rem` radius, and `1.5rem` (`space-lg`) internal padding. Video cards include a `9:16` vertical preview thumbnail, title, tabular duration/score metrics, and quick-action triggers.
- **Input Fields & Script Editors:** `#FFFFFF` background, `1px` `#E2E8F0` border, `0.5rem` radius, and `#4F46E5` focus rings (`2px` offset or soft `3px` indigo glow). Monospace or `Inter` with generous line-height (`24px`) is used for multi-line script blocks.
- **Lists & Queue Rows:** Clean horizontal rows separated by `1px` `#E2E8F0` dividers, `space-md` vertical padding, and tabular-aligned timestamps and status pills.
- **Checkboxes & Radio Buttons:** `0.25rem` (`4px`) radius for checkboxes, full circle for radios, using `#4F46E5` fill when active and `#E2E8F0` borders when unchecked.