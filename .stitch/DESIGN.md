---
name: 'DealTruth VN — Memphis Postmodern'
description: 'Bold, playful Memphis / postmodern design system on warm cream (#f5efe2) with near-black (#17140d) 3px outlines, flat hard offset shadows, Bricolage Grotesque + DM Sans typography, and saturated teal/coral/mustard/violet/sky accents.'
title: 'DealTruth VN — Memphis Postmodern'
version: 3.0.0
generated: true
colors:
  primary: '#12b3a4'
  on-primary: '#373737'
  primary-hover: '#0fa193'
  secondary: '#ff5b57'
  on-secondary: '#2D2D2D'
  secondary-hover: '#e84c48'
  mustard: '#ffc531'
  violet: '#6b5be6'
  sky: '#3aa0ff'
  accent: '#ffc531'
  neutral: '#f5efe2'
  background: '#f5efe2'
  on-background: '#17140d'
  surface: '#ffffff'
  on-surface: '#17140d'
  on-surface-variant: '#453f35'
  surface-dim: '#ebe3d3'
  surface-container-lowest: '#ffffff'
  surface-container-low: '#faf6ed'
  surface-container: '#f5efe2'
  surface-container-high: '#ebe3d3'
  text-primary: '#17140d'
  text-secondary: '#453f35'
  text-muted: '#5c5549'
  border: '#17140d'
  outline: '#17140d'
  outline-variant: '#17140d'
  border-subtle: '#17140d'
  error: '#ff5b57'
  on-error: '#17140d'
  error-container: '#ffe4e3'
  on-error-container: '#7a1210'
  success: '#096B62'
  success-container: '#dff7f4'
  success-border: '#17140d'
typography:
  display-lg:
    fontFamily: 'Bricolage Grotesque'
    fontSize: 76px
    fontWeight: 800
    lineHeight: 0.98
  display-lg-mobile:
    fontFamily: 'Bricolage Grotesque'
    fontSize: 48px
    fontWeight: 800
    lineHeight: 1.02
  headline-lg:
    fontFamily: 'Bricolage Grotesque'
    fontSize: 46px
    fontWeight: 800
    lineHeight: 1.08
  headline-md:
    fontFamily: 'Bricolage Grotesque'
    fontSize: 28px
    fontWeight: 800
    lineHeight: 1.15
  headline-sm:
    fontFamily: 'Bricolage Grotesque'
    fontSize: 22px
    fontWeight: 700
    lineHeight: 1.2
  title-lg:
    fontFamily: 'Bricolage Grotesque'
    fontSize: 18px
    fontWeight: 700
    lineHeight: 1.25
  body-md:
    fontFamily: 'DM Sans'
    fontSize: 16px
    fontWeight: 400
    lineHeight: 1.5
  body-sm:
    fontFamily: 'DM Sans'
    fontSize: 14px
    fontWeight: 500
    lineHeight: 1.5
  label-sm:
    fontFamily: 'DM Sans'
    fontSize: 12px
    fontWeight: 700
    lineHeight: 1.4
rounded:
  sm: 8px
  DEFAULT: 14px
  md: 14px
  lg: 22px
  xl: 22px
  full: 9999px
spacing:
  unit: 8px
  xs: 4px
  sm: 8px
  md: 16px
  lg: 24px
  xl: 32px
motion:
  fast:
    duration: 150ms
    timingFunction: ease-out
  standard:
    duration: 250ms
    timingFunction: ease-in-out
---

# Design System Specification (Memphis Postmodern)

## Overview
Loud, playful Memphis / postmodern aesthetic for DealTruth VN. Warm cream `#f5efe2` canvas, near-black `#17140d` ink, 3px solid black outlines on every card, button, chip, and shape, and flat hard offset shadows (`8px 8px 0 #17140d` on hero elements, `5px 5px 0 #17140d` on smaller controls) with zero blur and zero gradients.

## Colors
- **Canvas**: `#f5efe2` (Warm Cream)
- **Ink / Outline**: `#17140d` (Near-Black)
- **Teal (Primary / Trust)**: `#12b3a4`
- **Coral (Secondary / CTA / Trap Alert)**: `#ff5b57`
- **Mustard (Highlight / Brand Tile)**: `#ffc531`
- **Violet (Eyebrow Pills / Accents)**: `#6b5be6`
- **Sky (Chart / Confetti)**: `#3aa0ff`

## Typography
- **Display & Wordmark**: `Bricolage Grotesque` (700/800, tight tracking)
- **Body & UI**: `DM Sans` (400/500/700)

## Craft & Rules
- No gradients, no blur shadows, no photography, no em-dashes.
- Background geometric confetti uses pure CSS `@keyframes` (`drift`, `spin`, `bob`, `sway`) with `pointer-events: none`.
- Buttons press in on hover (`translate(2px, 2px)` and shadow shrinks to `3px 3px 0 #17140d`).
