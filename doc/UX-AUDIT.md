# UX audit: current GUI vs Teleprompter target

Read-only snapshot of the pre-restyle Resolve-Ready Downloader appearance, prepared as a gap register for [UX-DESIGN.md](UX-DESIGN.md) and [UX-RESTYLE-PLAN.md](UX-RESTYLE-PLAN.md). **Historical pre-restyle evidence, not the target specification or current state.** The Teleprompter restyle described in UX-RESTYLE-PLAN.md is implemented and verified; the gap register below documents the state before that work.

Scope: the visual styling of `gui_app.py` — the main window, its three custom widgets and four popup dialogs. Behavior, persistence and threading are out of scope except where they constrain a visual change.

## Summary

**Status: Teleprompter restyle implemented and verified.** The Teleprompter target is applied in `gui_app.py` with pure tokens and font roles in `ui_theme.py` and bundled-font resolution/registration in `ui_fonts.py`.

### Post-restyle outcome

- Black stage surfaces, white type, Nilvarcus Red `#FF2D2D` signal, square zero-radius geometry, semantic square markers/rules, 2px red focus outlines, and Inter/DM Mono roles. Focus outlines are absent at rest and appear only while focused.
- Bundled fonts under `assets/fonts/`: Inter v4.1 Regular/Bold and DM Mono 1.000 Regular/Medium, with OFL licenses and `PROVENANCE.md`. The official DM Mono family has no Bold face; Medium is the bundled closest official bold stand-in under its upstream filename, with no renaming or synthesis.
- **Approved layout deviation:** the queue header is two-line because the full DM Mono status summary measures about 273px, so a single 620px row could not hold the summary plus Retry failed, Error Log, Continue and Clear. The top line keeps `QUEUE` and all actions; the summary sits beneath.
- **Dialog fix:** Warnings and Error Details keep their 560x300 fixed size but now visibly include the Close button, which the pre-restyle layout clipped.
- Verified with 90 offline tests, static hygiene checks, source visual inspection of main window states and all dialogs, and a temporary frozen PyInstaller build that launched with the bundled fonts.

The historical gap register below intentionally describes the pre-restyle GUI: a custom crimson-on-near-black rounded inline theme with near-black elevated cards, 6–12px rounded corners, circular status glyphs, a dark crimson accent, white text on crimson fills, Segoe UI/Consolas typography, no bundled fonts and no explicit focus contract.

## Current implementation facts

### Token values (`gui_app.py`)

| Current constant | Value | Current use |
| --- | --- | --- |
| `CRIMSON` | `#DC143C` | Top band, card headings, option-menu arrows, progress fills, active queue actions, enabled status accents |
| `CRIMSON_DARK` | `#9B0F2A` | Primary-button hover and input border |
| `CRIMSON_BRIGHT` | `#FF2D55` | Defined but not used in the visible layout |
| `CRIMSON_GLOW` | `#FF4D6D` | Header tagline |
| `BG_DEEP` | `#0A0A0A` | Window and dialog background; primary hover fill |
| `BG_CARD` | `#141414` | Panels, status card, queue body, popup textboxes and form surface |
| `BG_CARD_LIGHT` | `#1C1C1C` | Queue-row fill, secondary buttons, dropdown fill |
| `BG_INPUT` | `#111111` | Entries, option menus and progress tracks |
| `TEXT_PRIMARY` | `#E8E8E8` | Titles, input values, labels and body text |
| `TEXT_SECONDARY` | `#888888` | Queue titles, hints, secondary labels |
| `TEXT_DIM` | `#555555` | Paths, disabled small actions, counts and captions |
| `BORDER_SUBTLE` | `#222222` | Card, button, input and textbox borders |
| `STATUS_OK` | `#2ECC71` | Ready/done states |
| `STATUS_ERROR` | `#E74C3C` | Failure marker, labels, error actions and buttons |
| `STATUS_WARN` | `#F39C12` | Processing, skipped items and warning actions |
| `STATUS_CANCEL` | `#666666` | Cancelled rows |
| `STATUS_PENDING` | `#555555` | Pending rows |

Several colors are literals outside the token block: `#FFFFFF` on primary buttons in the main window and dialogs, `#5A2020` for the disabled Add to Queue label, and `#333333` for disabled small/queue action labels. Additional colors come from CTk's built-in `dark-blue` theme on widgets whose colors are not overridden, such as switches and scrollbars.

### Typography and geometry

| Area | Current value / treatment | Target mismatch |
| --- | --- | --- |
| Fonts | `FONT_FAMILY = "Segoe UI"`; `Consolas` for paths, URLs, warnings, error details and logs | Target is Inter for display/body and DM Mono for labels, controls, paths, status and logs |
| Font weights and sizes | Normal/bold Segoe UI at 10–22; primary action 14 bold; title 22 bold; queue header actions 10 normal; icon glyphs 8–12 | Target assigns role sizes that fit the same control heights: Inter 22 title, 16 dialog headings and 12 body; DM Mono 11 sections/buttons/rows and 10 small labels/controls |
| Font assets | No font files under `assets/`; no startup registration or fallback layer | Target requires locally bundled Inter and DM Mono, startup registration and explicit system fallbacks |
| Radii | Panels/cards/queue 12px; rows and most buttons 8px; main actions 10px; small buttons 6px; progress bars 3px/2px; Editorial form 10px | Target is `0px` on every CTk widget; CTk default shapes on switches and scrollbars need explicit review |
| Elevation | Near-black cards (`#141414`/`#1C1C1C`) raised above a `#0A0A0A` window with subtle borders; `CardFrame` creates card-style blocks | Target uses one black stage with 1px rules and 2px white/semantic rules, no elevated cards |
| Header | 5px solid crimson band at the very top; centered white 22 bold title; centered pink tagline | Target removes the band and uses a black header with a 1px rule, white title and a red mono eyebrow |
| Main window | `620x810`, non-resizable | Target preserves the exact size and fixed sizing |
| Dialogs | Editorial `560x600`; Warnings/Error Details `560x300`; Error Log `620x460`; all topmost, modal and non-resizable | Target preserves all sizes, modality and placement |

## Current UI inventory

### Main window

- `_build_header`: 5px crimson top strip; title `RESOLVE-READY DOWNLOADER`; tagline `Download · Transcode · Edit without barriers` in pink.
- `_build_input_section`: rounded `SOURCE` card, 38px rounded URL entry, rounded Paste button, `Quality` label and rounded option menu with a crimson arrow block. The URL field uses crimson-dark border.
- `_build_output_section`: rounded `DESTINATION` card, rounded Browse button, Consolas path label in dim grey, and a rounded `Editorial…` button.
- `_build_actions`: 44px Add to Queue button in full crimson with white label and dark-crimson hover; 44px Skip and Cancel buttons in raised dark fill with subtle borders and colored hover fills.
- `_build_status_bar`: rounded 12px card containing a circular 9px-status-dot glyph, a 12px bold status label and a 6px-tall rounded progress bar with crimson fill.
- `_build_queue_section`: `QUEUE` label in crimson, summary count in dim grey, and small 24px-high queue actions (`Retry failed`, `Clear`/`Undo`, `Continue`, `Error Log`) in rounded transparent or dark buttons. The queue body is a rounded 12px scrollable frame in `BG_CARD`.

### `QueueRow` and `StatusDot`

- `StatusDot` is a `CTkLabel` that paints the Unicode circle `●` in a status color. It is used at 9px in the status bar and 9px in each row.
- `QueueRow` is an 8px-radius raised card with transparent icon buttons, a 4px rounded progress bar, a 12px Segoe label combining status/stage and video title, and 6px-radius 28×24 icon buttons.
- Row label color is the status color whenever the state is not `pending`; the same label contains the user's video title. Processing stages use `STATUS_WARN`; done uses green; error uses red; cancelled uses grey; skipped uses amber.
- Visible icon actions vary by state: remove always; error glyph for errors; warning glyph for done-with-warnings; retry for error/cancelled/skipped; up/down arrows for pending.
- Row controls use `text_color_disabled="#333333"` and hover `BG_DEEP`; they inherit the current rounded, dim-on-dark icon treatment.

### Dialogs

- **Editorial Settings:** dark topmost modal, crimson gear heading, dim hint, rounded 10px scrollable form card, rounded 6px entries and option menus with crimson arrow blocks, three CTk switches with crimson progress track and unconfigured default background/button colors, rounded Save (crimson fill, white label) and Cancel (raised dark fill) buttons.
- **Warnings:** dark topmost modal, amber heading, dim Consolas URL line, rounded `BG_CARD` textbox and a crimson Save-style Close button.
- **Error Details:** same structure with red heading, Consolas error textbox and crimson Close button.
- **Error Log:** dark topmost modal, red heading, dim Consolas file path, rounded `BG_CARD` textbox in Consolas 11, dark Refresh and Clear Log buttons with crimson/secondary labels, and a crimson white-label Close button.
- All four dialogs set `-topmost` and `grab_set`; their window sizes and layout padding are fixed in code.

### Focus, hover and disabled behavior

- No `highlight*`, `takefocus` or focus-binding configuration exists in `gui_app.py`; widgets rely on CTk/Tk defaults. There is no shared focus-ring helper.
- Hover behavior is explicit per button. Primary and dialog buttons keep white labels on red fills, including on hover. Cancel uses white text on a red hover fill; Add to Queue uses white text on dark crimson.
- Disabled text colors are inconsistent literals (`#5A2020`, `#333333`) or dim tokens. Disabled buttons keep their rounded fills and borders.
- No transition animation is configured; hover changes are instant.

## What already works and should be preserved

- **Complete operation surface:** every download, queue, editorial, error and log action has a visible text/glyph control and fixed placement.
- **Color centralization:** most colors live in one top-level constant block; this is the natural source for a theme module.
- **Behavior and persistence boundaries:** `editorial.py` and `queue_store.py` are Tk-free. UI styling must stay in the GUI/theme layer and must not change their contracts.
- **Fixed dimensions:** main `620x810`, non-resizable; Editorial `560x600`; Warnings and Error Details `560x300`; Error Log `620x460`. These are layout contracts for this restyle.
- **Modal behavior:** topmost, `grab_set`, owned Toplevels and window destruction behavior remain as today.
- **Copy and control order:** title, tagline, panel labels, queue actions, button labels/glyphs, field labels, hints and error text are existing product copy and stay unchanged apart from chrome uppercase styling.
- **Queue semantics:** status words, stage labels, percentages, warning/error buttons, pending reorder arrows, retry behavior and per-row progress are behavior, not styling.
- **Threading and event flow:** the GUI drains worker events on the Tk main thread. Styling helpers must not move work across threads or add timers.
- **Native surfaces:** the Windows title bar, window controls and native folder picker are outside the restyle.

## Constraints discovered in code and tests

- `gui_app.py` holds the theme constants, custom widgets (`StatusDot`, `CardFrame`, `QueueRow`) and the entire main window in one module. Moving tokens into `ui_theme.py` must keep imports side-effect-safe and keep module-level settings helpers working.
- `tests/test_core.py` imports `gui_app` and calls only `save_settings`/`load_settings`; it does not instantiate the app or inspect widgets. There are currently no automated visual, layout or keyboard-focus tests for the GUI.
- `tests/test_core.py` covers downloader/updater/queue/editorial logic. None of those tests should need behavior changes for a visual restyle.
- `CTkButton` exposes one `text_color` for normal and hover states. White labels on red fills are the current workaround; the target's white-primary/red-hover and red-outlined/destructive-hover treatments need a small shared color-swap helper.
- `CTkFrame` has uniform borders. Top rules, semantic leading rules and active-row leading rules must be separate thin strip frames; there is no left-only or top-only border option.
- `CTkSwitch`, `CTkOptionMenu` dropdown internals and `CTkScrollbar` expose limited styling. Their remaining native shapes are documented as CTk limits in the target rather than replaced with custom canvases.
- `StatusDot` is currently a label class with `set_color`; `QueueRow` stores it as `self.dot`. A square marker replacement must keep those internal call sites working.
- `CTkScrollableFrame` is used for the queue and Editorial form; changing its frame fill/border must not change its viewport size or scroll behavior.
- The active build uses `ResolveReadyDownloader.spec`; fonts added in a later restyle would need explicit `datas` inclusion and frozen-path resolution in addition to source-tree loading.

## Gaps the restyle plan addresses

1. Replace the elevated crimson/near-black rounded palette with black surfaces, white type and the fixed Nilvarcus Red signal.
2. Remove every non-zero radius and every circular status mark.
3. Replace white-on-red labels and inconsistent disabled colors with the token contract and black-on-fill text.
4. Establish Inter/DM Mono roles, local font registration and system fallbacks.
5. Add an explicit 2px red keyboard focus ring without changing traversal or activation behavior.
6. Restyle the main panels, queue rows, Editorial form, switches, progress bars, popups and scrollbars within the existing fixed dimensions and copy.
7. Add pure token checks and manual/visual verification in a later implementation pass; this documentation pass adds no tests or code.
