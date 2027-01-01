# UX design system: Teleprompter visual language (CustomTkinter)

Authoritative visual target for the Resolve-Ready Downloader GUI (`gui_app.py`). It describes the intended appearance, not evidence that implementation or verification has passed. Current-state evidence and the gap register are in [UX-AUDIT.md](UX-AUDIT.md); the rollout is in [UX-RESTYLE-PLAN.md](UX-RESTYLE-PLAN.md).

The visual language is inherited from the Nilvarcus Teleprompter and the sibling [Minimalist IDE UX specification](../../Nilvarcus-Minimalist-IDE/docs/UX-DESIGN.md): pure black stage, white type, one Nilvarcus Red signal, hard square geometry, and technical mono labeling. The current crimson/rounded look is superseded.

The app is CustomTkinter (CTk) on Tk, not web/CSS. Every value below maps to a CTk widget parameter or a Tk attribute. Effects CTk cannot express are listed in [CTk limits](#ctk-limits) and deliberately omitted.

## Design rules

1. **Hard geometry.** Every corner is square. Frames, panels, buttons, inputs, option menus, switches, progress bars, textboxes and dialogs use `corner_radius=0`. No cards with rounded corners and no circular status marks.
2. **Black stage, white type, red signal.** The window, panels, inputs, textboxes and dialogs are `#000000`; primary text is `#FFFFFF`; Nilvarcus Red `#FF2D2D` marks primary-action hover, focus, active work, progress and danger. Text or glyphs on red and white fills are always black.
3. **Lines, not elevation.** Hierarchy comes from 1px `#262626` rules, 2px white framing, semantic leading rules and spacing on opaque black. There are no elevated cards, gradients, shadows or glass effects.
4. **Technical typography.** Inter carries the product title, dialog headings and body copy. DM Mono carries section labels, field labels, controls, paths, queue rows, status and logs. Chrome labels are uppercase; user content and messages are never transformed.
5. **No ambient grid.** The Teleprompter's grid belongs behind welcome or empty canvases. This app is a dense single-window utility with opaque panels, so all surfaces stay flat black.

## Color tokens

All values live in one pure token module (`ui_theme.py` in the rollout plan) as `Theme` attributes. Widgets reference `Theme.*` only. Attribute names marked **new** are added by the restyle; existing roles keep their meaning.

### Surfaces and rules

| Token | Value | Used for |
| --- | --- | --- |
| `BG_WINDOW` | `#000000` | Main window and dialog background |
| `BG_SURFACE` | `#000000` | Header, panels, section blocks |
| `BG_PANEL_RAISED` | `#0A0A0A` | Default queue-row fill, option-menu arrow block, subtle raised strip |
| `BG_ENTRY` | `#000000` | Entry, option menu, textbox and progress-track fill |
| `BG_HOVER` | `#141414` | Secondary-button and icon-button hover; option-menu arrow hover |
| `DIVIDER` | `#262626` | Default 1px borders, separators and disabled-button borders |
| `BORDER_STRONG` | `#999999` | Outlined secondary-button border, input hover border, scrollbar thumb hover |

### Text

| Token | Value | Used for |
| --- | --- | --- |
| `TEXT_BRIGHT` | `#FFFFFF` | Product title, dialog headings, active values, primary text on black |
| `TEXT_SECONDARY` | `#B8B8B8` | Body copy, queue labels, hints with reading priority, switch labels |
| `TEXT_DIM` | `#949494` | Captions, field labels, paths, inactive status, placeholder text |
| `TEXT_DISABLED` **new** | `#5C5C5C` | Disabled control labels and glyphs only |

### Accent, focus and selection

| Token | Value | Used for |
| --- | --- | --- |
| `ACCENT` | `#FF2D2D` | Nilvarcus Red: brand eyebrow, active-row rule, progress fill, focus, danger text and border |
| `ACCENT_HOVER` | `#FF5A5A` | Primary-button hover fill and danger-button hover fill |
| `ACCENT_TINT` **new** | `#260707` | Background of the queue row currently being processed (red at roughly 15% over black) |
| `ON_ACCENT` **new** | `#000000` | Text and glyphs on red or white fills |
| `FOCUS` **new** | `#FF2D2D` | 2px keyboard focus outline |

`ACCENT` and error red share one hex on purpose. Their roles are separated structurally: active work uses a row rule, tint and progress fill; an error uses a labeled status, a square marker, an outlined action or a dialog top rule. Color never carries either state alone.

### Semantic indicators

Semantic hues are fixed and never replaced by a preset. They appear as markers, short status text, rules, progress fill and icon actions, not large panel fills.

| Token | Value | Meaning |
| --- | --- | --- |
| `GREEN` | `#6EE787` | Done and completed progress |
| `AMBER` | `#FFB000` | Pending work in progress, done with warnings, skipped |
| `RED` | `#FF2D2D` | Error, failed action, destructive action |
| `TEXT_DIM` | `#949494` | Neutral pending, cancelled and idle states |

## Typography

Families are bundled locally and registered at startup when the restyle is implemented (see [UX-RESTYLE-PLAN.md](UX-RESTYLE-PLAN.md)):

- **Display and body:** `Inter`, fallback `Segoe UI`.
- **Technical and code:** `DM Mono`, fallback `Consolas`.

Tk collapses weights to normal and bold and has no letter-spacing. Uppercase plus family and size carry the technical look; tracking cannot be reproduced. Sizes below are Tk point sizes chosen to fit the existing fixed control heights; control and window dimensions do not change.

| Role | Token | Family | Size | Weight | Case | Where |
| --- | --- | --- | --- | --- | --- | --- |
| Product title | `FONT_TITLE` | Inter | 22 | bold | Uppercase | Main window header title |
| Brand eyebrow | `FONT_EYEBROW` **new** | DM Mono | 10 | bold | Uppercase | Header tagline |
| Section label | `FONT_SECTION` | DM Mono | 11 | bold | Uppercase | `Source`, `Destination`, `Queue` headings |
| Dialog heading | `FONT_DIALOG_TITLE` **new** | Inter | 16 | bold | As supplied | Editorial Settings, Warnings, Error Details, Error Log headings |
| Field label | `FONT_FIELD` **new** | DM Mono | 10 | normal | Uppercase | Form and option labels |
| Body / message | `FONT_BODY` **new** | Inter | 12 | normal | As supplied | Hints, help text, error messages, dialog copy |
| Button | `FONT_BUTTON` **new** | DM Mono | 11 | bold | Uppercase | Primary, secondary and destructive buttons |
| Small button | `FONT_BUTTON_SMALL` **new** | DM Mono | 10 | bold | Uppercase | Queue-header actions; row icon glyphs use 11 |
| Input | `FONT_INPUT` **new** | DM Mono | 12 | normal | As supplied | Entries and option-menu values |
| Queue row | `FONT_ROW` **new** | DM Mono | 11 | normal | As supplied | Queue label, including status prefix and video title |
| Status / path | `FONT_STATUS` **new** | DM Mono | 11 | normal | As supplied | Status-bar message, truncated folder path, popup paths |
| Log / detail text | `FONT_LOG` **new** | DM Mono | 11 | normal | As supplied | Warnings list, error details and error log textbox |

Rules:

- Never uppercase or otherwise transform user content: video titles, URLs, filesystem paths, filenames, warning text, error details, log output or dialog messages.
- Chrome words may be rendered uppercase without changing the wording or glyphs. Existing labels such as `Paste`, `Clear`, `Undo`, `Continue` and dialog field labels are styled uppercase; their source strings and punctuation stay intact.
- No chrome text is below 10pt. Body and message copy is 12pt. The 22pt title is the only display size.

## Spacing, geometry and states

- **Grid:** 4px base; steps 4, 8, 12, 16, 20, 24, 32. Existing padding values are kept: 24px outer window gutters, 14px inner card padding, 16–20px popup padding. Only corner radii and color roles change.
- **Radius:** `RADIUS_PANEL = 0`, `RADIUS_CONTROL = 0`. Every explicit `corner_radius` is `0`; both tokens remain in `Theme` so rounding cannot leak back in.
- **Fixed dimensions stay fixed.** Main window `620x810`; Editorial Settings `560x600`; Warnings and Error Details `560x300`; Error Log `620x460`. All remain non-resizable. Control heights stay as today: URL entry and Paste 38px; Add to Queue, Skip and Cancel 44px; Browse and Editorial 34px; queue-header actions 24px; popup primary buttons 32–34px; form inputs and menus 32px.
- **Borders:** panels and inputs use 1px `DIVIDER`; outlined secondary controls use 1px `BORDER_STRONG`; framed sections add a 2px top rule strip. Active queue rows add a 2px leading `ACCENT` strip. Danger controls use a 1px `RED` border.
- **States:** hover changes are instant. Normal, hover, active/selected, disabled and focused states are defined per component below. Disabled controls keep their black fill, use a `DIVIDER` border and `TEXT_DISABLED` text; they are never represented only by lower opacity.
- **Focus:** every keyboard-focusable control shows a 2px `FOCUS` outline when focused by keyboard. The outline is drawn in addition to the widget's border and hover fill. Hover never removes or replaces it. Tab order and key bindings stay as they are.
- **Motion:** none. CTk has no CSS transitions, and this app adds no animated width, slide, fade or scale.

## CTk limits

These Teleprompter or web effects are unavailable or unsafe in CTk/Tk and are explicitly out of scope:

- **Ambient grid** — omitted; there is no welcome canvas.
- **CSS transitions** — omitted; states change instantly.
- **Letter-spacing / tracking** — omitted; uppercase, family and weight carry technical labels.
- **900 weight and separate medium weights** — unavailable; use bold for titles, labels and buttons, normal for body.
- **Per-state text color on buttons** — `CTkButton` has one `text_color`. Primary buttons always use black `ON_ACCENT` text, which stays correct on white and red fills. Secondary black buttons use white text and hover only to `#141414`. Destructive outlined buttons hover to a red fill, so their label is switched to black on `<Enter>` and back on `<Leave>` by one shared helper; the existing button command and state handling are untouched.
- **Partial borders** — CTk frames draw uniform borders. Top rules and leading row rules are dedicated 2px `CTkFrame` strips placed inside the parent; no canvas or image fake is introduced.
- **Square switch internals** — `CTkSwitch` accepts `corner_radius=0` for its track, but the knob is not independently styleable. The square track plus documented colors is the contract; any knob rounding left by the installed CTk build is accepted rather than replaced with a custom widget.
- **Square scrollbar thumb ends** — `CTkScrollbar` exposes colors, not thumb radius. The track and thumb colors are specified below; the installed CTk thumb shape is accepted.
- **Native window chrome and folder picker** — the Windows title bar, frame controls and `tkinter.filedialog` folder picker stay native and unstyled. No `messagebox` is used by this app.

## Components

Existing wording, glyphs, widget order, padding, pack/grid geometry and behavior are retained. The descriptions below change only appearance, plus the visual row/status structures named explicitly.

### Header

- Remove the 5px crimson top band. Header background is `BG_SURFACE` black with a 1px `DIVIDER` bottom rule.
- Title stays centered in `FONT_TITLE`, `TEXT_BRIGHT`, uppercase.
- Tagline stays centered below in `FONT_EYEBROW`, `ACCENT`. It is the single brand signal above the work area.
- No monogram, logo plate, shadow or new decoration is added.

### Panels: Source, Destination and queue body

- `CardFrame` and the queue scroll area are square `BG_SURFACE` blocks with a 1px `DIVIDER` border and `corner_radius=0`.
- `Source` and `Destination` get a 2px `TEXT_BRIGHT` top rule strip inside the panel above the section label. Their headings use `FONT_SECTION`, uppercase, `TEXT_BRIGHT`; the heading is no longer accent-colored.
- Inner rows and frames stay transparent and square. Internal padding and supplied heights are unchanged.
- The queue header sits above the scroll area and has no enclosing card, matching today's layout. The scroll area contains only the rows, so no rule strip is placed inside the scrolling canvas.

### Inputs and selectors

- `CTkEntry`: black `BG_ENTRY` fill, 1px `DIVIDER` border, square, `TEXT_BRIGHT` value in `FONT_INPUT`, placeholder in `TEXT_DIM`. On keyboard focus the 2px `FOCUS` outline is visible; on hover the border uses `BORDER_STRONG`.
- `CTkOptionMenu`: black `BG_ENTRY` fill, 1px `DIVIDER` border, square, `TEXT_BRIGHT` value in `FONT_INPUT`. The arrow block uses `BG_PANEL_RAISED` with a white arrow and hovers to `BG_HOVER`; it no longer uses crimson.
- Option-menu dropdown: black list, `TEXT_BRIGHT` items in `FONT_INPUT`, hover fill `BG_HOVER`. The selected item is conveyed by the closed field's value; no custom list renderer is introduced.
- Folder path label: `FONT_STATUS`, `TEXT_DIM`, never uppercased. Text truncation and tooltip behavior are unchanged.

### Main actions

- **Add to Queue** is the one primary white action: square, white fill, 1px white border, black `ON_ACCENT` label in `FONT_BUTTON`, hover fill `ACCENT_HOVER` with black text. Disabled state uses black fill, `DIVIDER` border and `TEXT_DISABLED` label. The play glyph and text are unchanged.
- **Paste**, **Browse** and **Editorial…** are secondary outlined actions: black fill, 1px `BORDER_STRONG`, `TEXT_BRIGHT` label, hover fill `BG_HOVER`. Disabled state uses `TEXT_DISABLED` and `DIVIDER`.
- **Skip** is a secondary outlined action using the same treatment, including its current disabled state.
- **Cancel** is a destructive outlined action: black fill, 1px `RED` border, `RED` label, hover fill `ACCENT_HOVER` with black `ON_ACCENT` label. Disabled state returns to `TEXT_DISABLED` and `DIVIDER`. Its normal/hover label color swap is handled centrally.
- Action widths and heights stay at today's values; the three-button row keeps its current place and proportions.

### Status panel and progress

- The status area is a square black block with 1px `DIVIDER` border. A 2px semantic leading rule strip on its left uses the current status color; neutral idle uses `TEXT_DIM`.
- The status marker is an 8x8px square, not a circular glyph, and uses the same semantic color. When an update carries a semantic color, the message uses `FONT_STATUS` in that color; updates without a semantic color use `TEXT_SECONDARY` and a neutral `TEXT_DIM` marker/rule. Messages are never uppercased.
- The main progress bar is 6px tall, square, with a black `BG_ENTRY` track and 1px `DIVIDER` border. Its fill is `ACCENT` while work is active and `GREEN` at completion; idle or reset is empty. Progress remains text-visible through the status and row labels.

### Queue header

- `QUEUE` uses `FONT_SECTION`, uppercase, `TEXT_BRIGHT`; the item summary beside it uses `FONT_BUTTON_SMALL` in `TEXT_DIM`.
- **Retry failed (N)** is a small destructive/critical outlined action: black fill, 1px `RED` border, `RED` label, hover fill `ACCENT_HOVER` with black text. It remains visible only when failures exist.
- **Clear** and **Undo** are small secondary outlined actions: black fill, 1px `BORDER_STRONG`, white label, hover `BG_HOVER`; disabled uses `TEXT_DISABLED` and `DIVIDER`.
- **Continue** is the queue's primary action when enabled: white fill, black label, hover `ACCENT_HOVER` with black text. Disabled uses black fill, `DIVIDER` border and `TEXT_DISABLED`.
- **Error Log** is a small secondary outlined action with its existing warning label/glyph; it is not styled as a destructive button.
- Existing header ordering and the Clear/Undo slot swap stay unchanged.

### Queue rows

- Rows are square, no rounded cards. Default fill is `BG_PANEL_RAISED`; rows remain separated by the existing 3px pack gap rather than new borders.
- The row currently processing uses `ACCENT_TINT` fill and a 2px `ACCENT` leading strip. Pending, done and failed rows keep the default raised fill. The strip is implemented as a dedicated child frame, not a left-only CTk border.
- The circular status dot becomes a 6x6px square marker. The status word and video title stay in the existing single row label, `FONT_ROW`, never uppercased or truncated differently.
- Row label color stays readable rather than carrying state: `TEXT_BRIGHT` while actively processing or failed, `TEXT_SECONDARY` for pending, done, cancelled and skipped. State is carried by the marker color plus the existing status/stage word and, for errors and warnings, the action glyph.

| Row state | Marker | Progress fill | Extra treatment |
| --- | --- | --- | --- |
| Pending | `TEXT_DIM` | empty | Neutral raised row |
| Downloading / Encoding / Processing | `AMBER` | `ACCENT` | `ACCENT_TINT` row fill and 2px `ACCENT` leading strip |
| Done | `GREEN` | `GREEN` at 100% | Warning marker overrides to `AMBER` when warnings exist; warning action appears |
| Error | `RED` | empty | Error and Retry actions appear in `RED` |
| Cancelled | `TEXT_DIM` | empty | Neutral raised row |
| Skipped | `AMBER` | empty | Neutral raised row |

- Per-row progress stays 4px tall, square, black track, with fill per the table. No percentage is added outside the existing label text.
- Row icon buttons are transparent square targets with unchanged glyphs and hit sizes. Hover fill is `BG_HOVER`; focus uses the 2px red outline. Glyph colors: Retry, Error and warning actions use `RED`/`AMBER`; remove, move and secondary actions use `TEXT_SECONDARY` or `TEXT_DIM`; disabled uses `TEXT_DISABLED`. Hover does not change the semantic glyph color.

### Editorial Settings modal

- The `560x600` owned, topmost, modal Toplevel stays modal and non-resizable. Background is `BG_WINDOW` black. A 2px `TEXT_BRIGHT` top rule spans the dialog content; it has no rounded card or shadow.
- Heading `⚙ Editorial Settings` uses `FONT_DIALOG_TITLE`, `TEXT_BRIGHT`. The hint uses `FONT_BODY`, `TEXT_DIM`, sentence case.
- The scrollable form is square black with a 1px `DIVIDER` border, replacing the rounded raised card. Form padding and the scroll region's dimensions stay as today.
- Every field label uses `FONT_FIELD`, uppercase, `TEXT_DIM`. Entries use the input treatment above. Audio mode and HDR menu use the option-menu treatment above.
- Switches are square: `corner_radius=0`, black track with `BORDER_STRONG` border when off, `ACCENT` track when on, white knob, label `TEXT_SECONDARY` off and `TEXT_BRIGHT` on. Existing switch labels stay sentence case as supplied, in `FONT_BODY`. Switch row spacing and widths are unchanged.
- **Save** is primary white-fill/black-label with red hover; **Cancel** is secondary outlined. Both keep their order, size and right alignment.
- Validation failures continue to report to the main status bar; no new inline error field is added.

### Warnings, Error Details and Error Log modals

- All three Toplevels stay owned, topmost, modal, non-resizable and at their current sizes. Their background is `BG_WINDOW` black and their content is square.
- Each dialog adds a 2px top rule: `AMBER` for Warnings, `RED` for Error Details and Error Log. This semantic rule replaces colored header text as the main state signal.
- Dialog headings use `FONT_DIALOG_TITLE`, `TEXT_BRIGHT`, keeping their warning glyph and wording. The URL or log-path line uses `FONT_STATUS`, `TEXT_DIM`, unwrapped/truncated as today.
- Textboxes use `BG_ENTRY` black fill, 1px `DIVIDER` border, square, `TEXT_BRIGHT` content. Warnings and error details use `FONT_LOG`; the error log keeps its no-wrap behavior and `FONT_LOG`. Scrollbar colors follow the shared rule.
- **Close** is primary white-fill/black-label with red hover. Error Log's **Refresh** is secondary outlined; **Clear Log** is destructive outlined with `RED` border/text and red-hover black label. Label wording, button order and behavior are unchanged.
- Warnings already carry status text in their heading, and error messages carry explicit labels; color is never the only indication of severity.

### Scrollbars

Scrollbars on the queue, Editorial form, warning/error textboxes and error log use a black track, `DIVIDER` thumb and `BORDER_STRONG` thumb on hover. Widths stay as CTk renders them today. Square thumb ends are not exposed by CTk and are accepted per [CTk limits](#ctk-limits).

## Screens

1. **Startup / updater running:** black header, disabled white-primary Add to Queue shown in disabled form, dim status rule, empty black queue and disabled queue actions. No spinner or new indicator is added; the status message carries progress.
2. **Ready, empty queue:** header with red tagline, framed Source and Destination panels with white top rules, white-fill Add to Queue, neutral status and empty black queue body.
3. **Active queue:** one row in `ACCENT_TINT` with a 2px red leading strip, amber marker, red progress fill and current stage text; remaining rows raised and neutral; Continue disabled, Cancel and Skip available.
4. **Mixed queue result:** green/amber/red square markers on neutral rows with status words and titles; Retry failed outlined red; completed rows show green progress bars. No status relies on color alone.
5. **Editorial Settings:** square black modal with a white top rule, mono field labels, black inputs, square switches and a white-fill Save.
6. **Warnings / Error / Log dialogs:** square black modals with amber or red top rules, black text boxes and white-fill Close; destructive Clear is outlined red.

## Accessibility contract

- Normal text pairs meet 4.5:1 or better: `TEXT_BRIGHT`, `TEXT_SECONDARY`, `TEXT_DIM` and `RED` on black; black `ON_ACCENT` on `ACCENT` and `ACCENT_HOVER`; black on white. Disabled `TEXT_DISABLED` is exempt but remains readable. `DIVIDER` and `BG_PANEL_RAISED` are structural, not text.
- Severity and status always have a visible text label or glyph in addition to color: queue status words, error/warning dialog wording, disabled labels and button text.
- Keyboard focus is a visible 2px red outline on every keyboard-focusable control. Focus never depends on hover, and disabled controls are not focusable targets. Existing traversal, activation keys, modal grabs and popup focus behavior are unchanged.
- Icon-only queue actions keep their current glyphs and tab behavior. CTk has no accessible-name API and no tooltip system is added in this restyle; inventing new accessible labels or shortcut behavior is outside scope.
- Text is never clipped by the new fonts at the fixed window and dialog sizes. Long paths, titles, URLs, logs and messages keep their existing truncation and wrapping rules.

## Non-goals

- No appearance personalization: one fixed Nilvarcus Red signal, no presets, theme toggle, density mode or saved appearance preferences.
- No light theme, transparency, blur, gradients, shadows, ambient grid, animation or sound.
- No changes to layout, window/dialog dimensions, widget order, labels, glyphs, copy, keyboard behavior, settings/queue schemas, download behavior and modal behavior.
- No new controls, tooltips, shortcut keys, inline form validation, queue features or dialogs.
- No restyling of native Windows title bars or the native folder picker, and no screenshot regeneration in the documentation pass.
