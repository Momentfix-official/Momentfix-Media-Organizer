# SnapSelect (Android)

Kotlin + Jetpack Compose MVP for Galaxy **Z Flip6** (USB-OTG SD → CR3/JPEG select → compare → PICK copy → Lightroom Mobile).

Lives beside the existing Python desktop organizer and the iOS `SnapSelect/` tree (PR #1). This module does **not** modify those apps.

**Version:** `0.2.0-mvp` — grid/filter/sort, Room persistence, fullscreen viewer, 2-up compare, export + LR handoff UI.

## Open in Android Studio (Windows)

1. Install [Android Studio](https://developer.android.com/studio) (Koala+ / Ladybug+) with SDK 35.
2. **File → Open** → select this `SnapSelectAndroid/` folder (not the repo root).
3. Let Gradle sync (`gradle-8.9`, AGP `8.7.3`).
4. Connect Galaxy Z Flip6 (USB debugging) **or** use an emulator for UI-only checks.
5. Run configuration: `app` (applicationId `com.momentfix.snapselect.debug` for debug builds).

```
minSdk 29 · targetSdk/compileSdk 35 · JVM 17
```

## Feature coverage (in-app)

| Area | Code | Device needed |
|------|------|---------------|
| SAF / OTG tree + persistable URI | `saf/`, `data/UriStore.kt` | Flip6 + USB-OTG SD |
| Progressive CR3/JPEG enum + filters/sort | `MediaEnumerator`, `LibraryFilter` | Flip6 DCIM preferred |
| Embedded CR3 preview + thumbnails | `preview/` | Real R8/R10 CR3 |
| Viewer / Compare / Pick-Reject | `ui/ViewerScreen.kt`, `CompareScreen.kt` | Flip6 UX |
| Room persistence | `data/db/`, `SessionRepository` | Relaunch / unplug |
| Export + LR handoff UI | `export/`, `ui/LrHandoffScreen.kt` | Flip6 + LR Mobile (**path TBD**) |

Unit tests: `./gradlew :app:testDebugUnitTest`

## Manual smoke (Flip6)

1. Plug SD reader via USB-C OTG → **Open folder** → pick `DCIM` (not volume root if blocked).
2. Confirm grid fills progressively; MP4 never listed; skipped count rises.
3. Kill/relaunch app → same tree restores if still mounted.
4. Unplug → unavailable CTA; PICK badges should remain after rescan/reselect.
5. Mark PICKs → **Set export folder** → **Copy PICKs** → verify original filenames/bytes.
6. Lightroom: try Files / Gallery / Share→Add to Lr; note which path accepts CR3.

## Layout

```
SnapSelectAndroid/
  app/src/main/java/com/momentfix/snapselect/
    saf/       # tree + progressive enum
    preview/   # CR3 embedded JPEG
    export/    # persistable export copy
    data/      # DataStore URIs
    ui/        # Compose spike shell
  app/src/test/  # JVM unit tests + fixtures
```
