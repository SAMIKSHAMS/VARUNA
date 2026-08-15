---
name: Oceanic Intelligence
colors:
  surface: '#041329'
  surface-dim: '#041329'
  surface-bright: '#2c3951'
  surface-container-lowest: '#010e24'
  surface-container-low: '#0d1c32'
  surface-container: '#112036'
  surface-container-high: '#1c2a41'
  surface-container-highest: '#27354c'
  on-surface: '#d6e3ff'
  on-surface-variant: '#b9cacb'
  inverse-surface: '#d6e3ff'
  inverse-on-surface: '#233148'
  outline: '#849495'
  outline-variant: '#3a494b'
  surface-tint: '#00dbe7'
  primary: '#e1fdff'
  on-primary: '#00363a'
  primary-container: '#00f2ff'
  on-primary-container: '#006a71'
  inverse-primary: '#00696f'
  secondary: '#d7ffc5'
  on-secondary: '#053900'
  secondary-container: '#2ff801'
  on-secondary-container: '#0f6d00'
  tertiary: '#fff5f4'
  on-tertiary: '#690006'
  tertiary-container: '#ffd0cb'
  on-tertiary-container: '#c20014'
  error: '#ffb4ab'
  on-error: '#690005'
  error-container: '#93000a'
  on-error-container: '#ffdad6'
  primary-fixed: '#74f5ff'
  primary-fixed-dim: '#00dbe7'
  on-primary-fixed: '#002022'
  on-primary-fixed-variant: '#004f54'
  secondary-fixed: '#79ff5b'
  secondary-fixed-dim: '#2ae500'
  on-secondary-fixed: '#022100'
  on-secondary-fixed-variant: '#095300'
  tertiary-fixed: '#ffdad6'
  tertiary-fixed-dim: '#ffb4ab'
  on-tertiary-fixed: '#410002'
  on-tertiary-fixed-variant: '#93000c'
  background: '#041329'
  on-background: '#d6e3ff'
  surface-variant: '#27354c'
typography:
  display-nav:
    fontFamily: Inter
    fontSize: 32px
    fontWeight: '700'
    lineHeight: 40px
    letterSpacing: -0.02em
  headline-panel:
    fontFamily: Inter
    fontSize: 18px
    fontWeight: '600'
    lineHeight: 24px
  body-standard:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '400'
    lineHeight: 20px
  data-mono:
    fontFamily: JetBrains Mono
    fontSize: 13px
    fontWeight: '500'
    lineHeight: 16px
  label-caps:
    fontFamily: Inter
    fontSize: 11px
    fontWeight: '700'
    lineHeight: 16px
    letterSpacing: 0.05em
rounded:
  sm: 0.25rem
  DEFAULT: 0.5rem
  md: 0.75rem
  lg: 1rem
  xl: 1.5rem
  full: 9999px
spacing:
  panel-margin: 24px
  element-gap: 12px
  internal-padding: 16px
  glass-blur: 12px
---

## Brand & Style

This design system is engineered for the high-stakes environment of maritime navigation. The aesthetic is **Maritime Glassmorphism**: a blend of deep nautical utility and futuristic AI intelligence. It avoids the clutter of traditional SaaS dashboards in favor of a **Map-Centric Interface**, where the UI serves as a sophisticated heads-up display (HUD) over a global digital twin.

The emotional response should be one of absolute control and clarity amidst environmental complexity. It utilizes semi-transparent, frosted-glass panels to maintain spatial awareness of the underlying chart data, ensuring that critical navigational context is never obscured by administrative UI.

## Colors

The palette is anchored by **Midnight Navy** (#0a192f), providing a low-strain base for night-watch environments. 

- **Primary (Cyan):** Reserved for the "Optimal Route" and critical AI-generated pathfinding data.
- **Start (Neon Green):** High-visibility marker for the vessel's current position or origin.
- **Destination (Bold Red):** Sharp contrast marker for the target port.
- **Map Details (Slate Blues):** Used for bathymetry, weather overlays, and non-active route alternatives to maintain hierarchy.
- **Warning (Amber):** Used for restricted zones, heavy sea states, and engine alerts.

## Typography

The system utilizes **Inter** for its exceptional legibility at small sizes on digital screens. For technical data—such as coordinates (Lat/Long), knots, and fuel consumption—**JetBrains Mono** is introduced to provide a distinct "instrumentation" feel that prevents numeric confusion.

All headings on floating panels should be concise. Labels for map markers should use `label-caps` for maximum distinction against topographical map labels.

## Layout & Spacing

The layout is a **Map-Centric Overlay** model. There is no traditional "sidebar." Instead, the map occupies 100% of the viewport. UI elements are treated as "Modules" that float over the map.

- **Global HUD:** Critical vessel stats (Speed, ETA, Fuel) sit in a top-center glass bar.
- **Control Modules:** Route planning and weather filters are housed in a left-aligned floating panel, 24px from the screen edge.
- **Data Trays:** Collapsible bottom trays for timeline-based data (sea state forecasts) or engine telemetry.
- **Margins:** A strict 24px "safe zone" is maintained from all viewport edges to ensure touch-targets are accessible on ruggedized tablets.

## Elevation & Depth

This system uses **Glassmorphism** to define hierarchy. Depth is not communicated through traditional shadows, but through the intensity of the backdrop blur and the thickness of the "inner glow" border.

- **Level 1 (Base):** The dynamic map.
- **Level 2 (Floating Panels):** Background: `surface_glass`. Backdrop-blur: `12px`. Border: 1px solid `rgba(255, 255, 255, 0.1)`.
- **Level 3 (Modals/Alerts):** Background: `rgba(10, 25, 47, 0.9)`. Backdrop-blur: `24px`. Border: 1px solid `primary_color_hex`.

The glass panels must have a subtle "specular highlight" on the top-left edge to simulate a physical glass pane.

## Shapes

The design system employs **Rounded (0.5rem / 8px)** corners for all primary containers and buttons. This softens the technical density of the data and provides a modern, premium feel. 

- **Standard Panels:** 8px radius.
- **Input Fields:** 6px radius.
- **Pills/Status Tags:** Fully rounded (pill-shaped) to distinguish them from interactive buttons.
- **Route Line:** The primary route path on the map should use a 2px stroke width with rounded join points.

## Components

### Buttons
- **Primary:** Solid Cyan (#00f2ff) with black text. High contrast for critical actions like "Execute Route."
- **Ghost/Glass:** Transparent background with white border and 12px blur. Used for secondary map controls.

### Floating Cards
Used for vessel info popups. Must include a "glass" header and a high-contrast data grid using `data-mono` typography.

### Input Fields
Dark, semi-transparent backgrounds with a "bottom-border-only" focus state in Cyan. This minimizes visual noise in complex forms.

### Route Markers
- **Start:** Neon Green circle with a pulsing outer ring.
- **Destination:** Bold Red "pin" icon with a sharp point.
- **Waypoints:** Small, hollow Cyan circles.

### Timeline Slider
A custom component at the bottom of the map for time-scrubbing through weather patterns. The "play" head should be Cyan, and the "past" segment of the track should be dimmed to 30% opacity.