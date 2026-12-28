# J-DIT UI Guidelines

Visual rules for the Workbench interface. Read this before changing the UI and check against it afterwards. When core logic stays untouched, the visual layer follows these rules; the Apple-style look stays, and the raised physical-key button feel is Jamie's real-device verdict — do not flatten it back.

## Corner Radius

- Radius tiers: large for panels and dialogs, medium for buttons and inputs, small for tables and minor controls, fully round for badges and status dots.
- Inner radius follows outer: when nested, inner = outer − padding, kept concentric; never let an inner corner look rounder than its container.
- Buttons and labels are not all pills: pills are only for pick-one controls such as module tabs and segmented choices; ordinary action buttons use medium-radius rectangles.

## Spacing

- Spacing uses only the scale 4 / 8 / 12 / 16 / 24 / 32 / 48; no off-scale values such as 6, 10, 14, 18, 20 (optical icon nudges excepted, with a stated reason).
- Tighter within groups than between: related controls sit close (4–8), groups breathe (16–24), sections one step more. Uniform spacing across a screen signals no decision was made.
- Text never touches edges: at least 8 between any text and its container edge, panel padding 12–16, dialogs 24.

## Alignment and Icons

- Strict alignment: one left edge per column, shared baselines per row; numbers right-aligned or tabular, never jittering.
- Consistent icons: one icon set, one stroke weight, one size tier; icon-to-text gaps uniform, icons never drift on their own.

## Type and Hierarchy

- One focal point per screen: the job the user came for dominates, everything else steps back; if everything shouts, nothing matters.
- Not everything bold: three weight tiers — values and headings 600, labels 500, metadata 400; hierarchy comes from weight and color, not blanket bold.
- Secondary text muted but readable: supporting information uses secondary color; muted never means illegible — contrast stays above the readability floor.
- Core numbers prominent and aligned: counts and stats use tabular numerals, core figures one step up in size or weight, aligned within their column.

## Color and Material

- No default blue-purple gradients, no glow: one blue accent that carries information, not decoration; gradients only as the slight top-to-bottom face shading that gives buttons their physical feel, never as colored backgrounds.
- Few cards inside cards: separate layers with background tone and whitespace before reaching for a box; no repeated borders — one border states the boundary, inner layers do not outline again.
- Hairline borders: low-opacity thin lines that melt into the background, findable when looking for structure, invisible otherwise; no solid heavy borders for layering.
- Soft shadows: overlay shadows large and faint, button shadows short and firm (physical thickness); do not mix depth strategies.
- Status never by color alone: grades, matches and anomalies also carry text or shape (NG/OK/KEEP text badges, dots plus words), readable without color vision.

## Button Hierarchy

- Primary solid: at most one solid-blue primary action per screen (e.g. Export, Start Verify).
- Secondary outlined: routine actions outlined with a physical face, never competing with the primary.
- Danger as red text: destructive actions use red text or a pale red face, not a solid red slab; solid only inside the confirmation dialog.
- Tool buttons as icons: collapse, settings, add and the like are small icon buttons, quiet until hovered.

## Honest Content

- Real content, no invented data: UI and demo screenshots use real data or clearly fictional demo data; no fabricated stats, no decorative red dots, no fake badges or notifications.
- Honest empty states: no data shows as empty; never fill the layout with fake content.

## Language and Appearance

- UI language is Chinese / English only; language options always show their native names (中文 / English).
- Light and dark modes share one token set; change one place, check both modes; grade colors NG red, OK/KP green, KEEP yellow hold in both.
