# UI restyle plan: Teleprompter visual language for Resolve-Ready Downloader

Implementation plan for moving the Resolve-Ready Downloader GUI to the Nilvarcus Teleprompter identity specified in [UX-DESIGN.md](UX-DESIGN.md). **Status: implemented and verified.** Pre-restyle evidence is preserved in [UX-AUDIT.md](UX-AUDIT.md).

## Implementation status and notes

- **Header deviation (approved):** the queue header is a two-line layout. The full status summary measured about 273px wide in DM Mono, so a single 620px row could not fit the summary alongside Retry failed, Error Log, Continue and Clear. The top line keeps `QUEUE` and all actions; the full count summary sits beneath. This is the only approved layout deviation from the single-line header in UX-DESIGN.
- **Typography:** bundled fonts live under `assets/fonts/`: `Inter-Regular.ttf` and `Inter-Bold.ttf` from Inter v4.1; `DMMono-Regular.ttf` and `DMMono-Medium.ttf` from DM Mono 1.000 via Google Fonts; OFL license files and `PROVENANCE.md` with upstream URLs and SHA-256. The official DM Mono family has no Bold face; Medium is bundled as the closest official bold stand-in under its upstream filename, with no renaming or synthesis.
- **Focus behavior:** the focus helper applies the 2px red outline only on `FocusIn`, so icon buttons stay transparent at rest. Outlines are absent at rest and appear only while focused.
- **Verification:** the offline suite passes 90 tests, including new pure `tests/test_ui_theme.py` and `tests/test_ui_fonts.py`. The static hygiene check passes: `gui_app.py` has no raw `#RRGGBB` literals, no raw `"Segoe UI"`/`"Consolas"` literals, and no non-zero explicit `corner_radius`. Real Windows font registration resolves `{'inter': 'Inter', 'mono': 'DM Mono'}`. Source visual inspection passed for the empty/ready main window, mixed queue states (pending/downloading/done/warning/error), Editorial Settings (including switched-on states), Warnings, Error Details and Error Log; focus outlines were verified on representative entry and button targets.
- **Frozen build:** a fresh temporary PyInstaller build using `ResolveReadyDownloader.spec` succeeded; `_internal/assets/fonts` contains the bundled TTFs and licenses, and the frozen executable launched and rendered with the restyled layout and fonts. `dist/` and release artifacts were left untouched.
- **Fixes made during verification:** status/row vertical rules got a minimal requested height so panels and rows do not bloat to 200px; the focus helper toggles 2px thickness only on `FocusIn` so icon buttons stay transparent at rest; the queue header became two-line; dialog Close buttons were made visible.
- No after-state screenshots were committed as repository assets.

## Goal

Make the downloader look like the rest of the Nilvarcus suite — black stage, white type, Nilvarcus Red signal, square geometry, Inter display/body and DM Mono technical labeling — without changing behavior, layout, copy, persistence or keyboard contracts. This is a static visual restyle, not a redesign of the workflow.

## Non-goals and scope boundaries

- No appearance personalization: no signal presets, theme picker, density mode, identity setting or new `settings.json` fields.
- No light theme, transparency, gradients, shadows, ambient grid, animation or sound.
- No changes to window sizes (`620x810`, `560x600`, `560x300`, `620x460`), control placement, copy, glyphs, widget order, modal behavior, queue semantics, download pipeline or updater behavior.
- No new controls, tooltips, shortcuts, inline validation, notifications or dialogs.
- No restyling of native Windows title bars, window controls or the native folder picker.
- No changes to `editorial.py`, `queue_store.py`, `downloader.py`, `updater.py`, tests' behavior expectations or runtime file schemas.
- No new runtime font fetching. Fonts are bundled locally under `assets/fonts/` and shipped in the frozen build.

## Approach

All appearance decisions live in the target specification. Implementation introduces one pure theme module, keeps existing widget behavior and geometry, and applies the token roles already named in [UX-DESIGN.md](UX-DESIGN.md). The work proceeds in five phases so token values, shared chrome, screens, fonts and verification can be reviewed separately.

### Phase 0 — Baseline and guardrails (read-only)

1. Run the existing offline suite unchanged:

   ```bash
   python -m unittest discover -s tests -v
   ```

   Record the result as the pre-restyle baseline. Do not add, delete or rewrite behavior tests.
2. Capture before-state screenshots at native size for:
   - Main window: startup/updater state, ready empty queue, active download/encode row, mixed done/error/warning/skipped/cancelled rows.
   - Editorial Settings, Warnings, Error Details and Error Log dialogs.
3. Use the gap table in [UX-AUDIT.md](UX-AUDIT.md) as the migration checklist. Confirm no new screen, popup or widget was added since this document was written before editing.

### Phase 1 — Theme tokens and shared helpers

1. Add `ui_theme.py` as a pure module: no Tk root, no widget creation and no filesystem side effects at import. It defines the `Theme` values from [UX-DESIGN.md](UX-DESIGN.md):
   - Surfaces/rules: `BG_WINDOW`, `BG_SURFACE`, `BG_PANEL_RAISED`, `BG_ENTRY`, `BG_HOVER`, `DIVIDER`, `BORDER_STRONG`.
   - Text: `TEXT_BRIGHT`, `TEXT_SECONDARY`, `TEXT_DIM`, `TEXT_DISABLED`.
   - Signal: `ACCENT`, `ACCENT_HOVER`, `ACCENT_TINT`, `ON_ACCENT`, `FOCUS`.
   - Semantics: `GREEN`, `AMBER`, `RED`.
   - Geometry: `RADIUS_PANEL = 0`, `RADIUS_CONTROL = 0`.
   - Typography family tokens and the role table sizes/weights from the design document.
2. Represent font roles as immutable family/size/weight specs. Construct `ctk.CTkFont` objects only when a widget is built, using the resolved family (Phase 4 fallback rules apply even before font assets are added).
3. Add two small widget helpers with no business logic:
   - `apply_focus(widget, surround=Theme.BG_WINDOW)` configures a 2px `FOCUS` highlight using Tk `highlightthickness`, `highlightcolor` and `highlightbackground`, and binds focus-in/focus-out without replacing existing bindings. It must not change `takefocus` or tab order. Implemented refinement: the helper enables the 2px thickness only on `FocusIn` and removes it on `FocusOut`, so controls such as icon buttons remain transparent at rest.
   - `use_red_hover_label(button, idle=Theme.RED)` changes the label to black on `<Enter>` and restores `idle` on `<Leave>` only when the button is enabled, using additive bindings. It leaves the button command, state handling and hover fill alone.
4. Update `gui_app.py` to reference `Theme` and role font specs only. Remove the old palette constants, `FONT_FAMILY`, hard-coded `Consolas` families, and literal colors such as `#FFFFFF`, `#5A2020`, `#333333`. `"transparent"` remains a valid widget fill.
5. Keep `gui_app.py` importable without creating a Tk root; `tests/test_core.py` imports it only for settings helpers.

### Phase 2 — Main window and shared widgets

1. **Header:** remove `accent_bar`; use a black header with a 1px bottom divider. Set the title to the Inter title role and white, the tagline to the DM Mono eyebrow role and accent red, keeping both centered. Keep the wording and packing order; do not add a logo or badge.
2. **Panels:** restyle `CardFrame` as a square black block with a 1px divider border. Add the 2px white top-rule strip before the heading; use the DM Mono section role in white for `SOURCE`, `DESTINATION` and `QUEUE` headings. Do not add a top-rule strip inside the scrolling queue canvas.
3. **Inputs and selectors:** apply black fill, 1px divider, square corners, DM Mono input text, dim placeholder and 2px focus styling to the URL entry, resolution menu and all field inputs added later. Option-menu arrow blocks use raised black and raised-hover colors; dropdowns are black with hover fill and bright text. Keep the current folder-path truncation and label.
4. **Main actions:** apply white-fill primary to **Add to Queue**; secondary outlined to **Paste**, **Browse**, **Editorial…** and **Skip**; destructive outlined with the red-hover label helper to **Cancel**. Preserve disabled states, widths, heights, glyphs and pack placement.
5. **Status area:** replace the circular `StatusDot` with a square marker (a square `CTkFrame`-based marker or equivalent non-glyph shape), use the 8px status marker and 6px row marker sizes, black panel, 1px divider and a 2px semantic leading rule. Keep `update_status(message, color)` semantics: a supplied color drives the marker, rule and message; no color gives a neutral `TEXT_DIM` marker/rule with `TEXT_SECONDARY` text. Thread-safe updates still enqueue through `_drain_ui_events`.
6. **Progress:** set both progress bars square, with black track, divider border and accent fill. Completion uses green; reset is empty. Keep the existing heights (6px main, 4px row).
7. **Queue header:** style the section title/count and the four header action types: Retry failed outlined red, Clear/Undo secondary outlined, Continue white-fill primary when enabled, Error Log secondary outlined. Keep the existing Clear/Undo slot swap and button visibility rules.
8. **Queue rows:** remove rounded card styling; use the raised black default fill and square geometry. Add the 2px accent leading strip plus accent-tint fill for the row currently processing. Replace the circular dot with the 6px square marker. Keep the combined label and existing wording; apply the row text/color and marker/progress mapping from the design table. Restyle all per-row icon buttons with the shared hover/focus treatment and preserve disabled behavior.
9. **Scrollbars:** set the queue and form scrollbars to black track, divider thumb and strong-rule hover, using the CTk options available.

### Phase 3 — Dialogs and remaining controls

1. **Editorial Settings:** make the Toplevel and scrollable form black and square, add the 2px white top rule, apply dialog title/body/field roles, restyle entries and option menus as shared inputs, and style switches as square with the specified off/on colors. Restyle Save as primary and Cancel as secondary. Keep the modal size, scroll area, form order, validation flow and status-bar error reporting.
2. **Warnings, Error Details and Error Log:** make each Toplevel black/square, add the semantic 2px top rule (amber for Warnings, red for Error Details and Error Log), set headings to the white dialog-title role, style URL/path lines in the DM Mono status role and textboxes as square black inset fields with 1px dividers and log text. Keep each modal's fixed size, content, wrapping and `grab_set` behavior.
3. **Dialog actions:** apply white-fill primary to Close, secondary outlined to Refresh, and destructive outlined with the red-hover label helper to Clear Log. Preserve the Error Log button order, sizes and commands.
4. **Switch details:** set `corner_radius=0`, black/strong-border off track, accent on track, white knob, secondary/bright label states and focus ring. Do not replace the switch with a custom canvas. Accept any remaining CTk knob rounding as a documented limit.
5. **Focus wiring:** apply `apply_focus` to every interactive control on the main window and dialogs, including entries, menus and row icon buttons. Verify widgets already in the tab path gain a visible outline and no new tab stops are added accidentally.

### Phase 4 — Font bundling and packaging

1. Add four locally sourced OFL font files under `assets/fonts/`: Inter regular and bold, DM Mono regular and Medium, with their license files and provenance. Do not download fonts at runtime. Implemented: DM Mono has no official Bold face, so Medium is bundled as the closest official bold stand-in under its upstream filename, with no renaming or synthesis.
2. Add a startup loader that resolves `assets/fonts` from the source tree or `sys._MEIPASS` in frozen builds, registers the TTFs for the current process using the Win32 private-font API (`AddFontResourceExW` with `FR_PRIVATE`), and releases them on shutdown where practical. If files are missing or registration fails, fall back to `Segoe UI` for Inter roles and `Consolas` for DM Mono roles without raising.
3. Resolve font families after registration and before constructing widgets; cache the result for the process. Log font registration failures through `logger.log` without blocking startup.
4. Update `ResolveReadyDownloader.spec` `datas` to include the `assets/fonts` directory so the packaged executable resolves the same files from `sys._MEIPASS`. Confirm the existing explicit asset entries and build target are otherwise unchanged.

### Phase 5 — Verification, docs and cleanup

1. Add a pure `tests/test_ui_theme.py` covering token hex values, zero radii, font role specs and readable contrast pairs. It must not create a Tk root and must run under the existing unittest discovery.
2. Run the full offline suite and the new token tests. Record results against the baseline.
3. Capture after screenshots for every Phase 0 state and compare against [UX-DESIGN.md](UX-DESIGN.md): no rounded cards, no circular markers, no white-on-red labels, no elevated surfaces, no clipped text at fixed sizes.
4. Manually check keyboard traversal and focus visibility on every control: main entries/buttons/menus/row actions, Editorial switches, and every dialog button. Confirm focus never depends on hover and modal grabs still work.
5. Confirm no `#RRGGBB` literals, no `Segoe UI`/`Consolas` literals outside `ui_theme.py` and no non-zero explicit `corner_radius` remain in `gui_app.py`; allow `"transparent"` and CTk internals.
6. Build with the active spec, launch the exact fresh `dist/ResolveReadyDownloader/ResolveReadyDownloader.exe`, and confirm both bundled fonts resolve from `sys._MEIPASS`; also test the missing-font fallback path without leaving the app broken.
7. Update [UX-AUDIT.md](UX-AUDIT.md) to mark the target implemented and verified only after the checks pass, update the changelog and documentation status, and note any screenshot/doc image as pre-restyle rather than replacing it silently. Completed without committing after-state screenshots.

## Verification summary

| Layer | Check |
| --- | --- |
| Tokens | `Theme` colors/radii/font roles match UX-DESIGN; all radii are `0`; contrast pairs meet target; module imports without Tk |
| Existing tests | `python -m unittest discover -s tests -v` passes with no behavioral expectation changes |
| Visual | Main window and all four dialogs at fixed sizes show the target system; no rounded geometry, circular status marks, elevated cards or white-on-red text; long titles/paths/logs clip exactly as before |
| State coverage | Pending, processing/downloading/encoding, done, done-with-warnings, error, cancelled, skipped and disabled states show the documented square marker/rule, text and progress without relying on color alone |
| Keyboard | Tab traversal, activation, modal grabs and existing shortcuts are unchanged; every interactive control shows the 2px red focus outline |
| Code hygiene | No color/font literals or non-zero explicit radii in `gui_app.py`; style tokens live in `ui_theme.py`; no Tk side effects at import |
| Packaging | Fresh PyInstaller build includes and registers Inter/DM Mono; frozen launch shows the target type; missing/failed registration falls back cleanly |
| Documentation | The three UX docs and overview repository map link correctly; audit status reflects reality; no runtime screenshot claims are made before verification |

## Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| CTkButton keeps one text color across normal and red hover | Primary uses black text on white and red; destructive controls swap to black via `use_red_hover_label`; secondary buttons hover only to raised black |
| CTk frames cannot draw top-only or left-only rules | Use dedicated 2px strip frames inside the panel/row; keep layout padding and test fixed dimensions for clipping |
| Square switch/scrollbar shapes are limited by CTk | Set available square/color options and document remaining platform/CTk knob or thumb shape as accepted; no custom canvas |
| Inter/DM Mono metrics change wrapping in fixed windows | Keep existing window/control dimensions, inspect every fixed-size screen with long values during visual verification, and adjust only spacing/truncation if the approved design still requires it |
| Font packaging fails in frozen mode | Include fonts in spec `datas`, resolve `sys._MEIPASS`, test the built executable and exercise fallback without crashing |
| `gui_app.py` import used by tests gains side effects | Keep `ui_theme.py` pure; register fonts only when the app instance starts, never at module import |
| Status marker refactor breaks queue updates | Keep one UI-thread status application path, update marker/rule/text together, and exercise every queue transition plus worker-thread updates |
| Scope creep into layout or personalization | Hold Phase 0 screenshots and non-goals as the review baseline; reject new controls, settings, shortcuts or copy changes |
