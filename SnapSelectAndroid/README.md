# SnapSelect (Android)

Kotlin + Jetpack Compose MVP spikes for Galaxy **Z Flip6** (USB-OTG SD → CR3/JPEG select → PICK copy → Lightroom Mobile).

Lives beside the existing Python desktop organizer and the iOS `SnapSelect/` tree (PR #1). This module does **not** modify those apps.

## Open in Android Studio (Windows)

1. Install [Android Studio](https://developer.android.com/studio) (Koala+ / Ladybug+) with SDK 35.
2. **File → Open** → select this `SnapSelectAndroid/` folder (not the repo root).
3. Let Gradle sync (`gradle-8.9`, AGP `8.7.3`).
4. Connect Galaxy Z Flip6 (USB debugging) **or** use an emulator for UI-only checks.
5. Run configuration: `app` (applicationId `com.momentfix.snapselect.debug` for debug builds).

```
minSdk 29 · targetSdk/compileSdk 35 · JVM 17
```

## Spike coverage (in-app)

| Spike | Code | Device needed |
|-------|------|---------------|
| SAF / OTG tree + persistable URI | `saf/FolderAccessService.kt`, `saf/MediaEnumerator.kt`, `data/UriStore.kt` | Flip6 + USB-OTG SD |
| CR3/JPEG whitelist, MP4 skip, progressive ~3000 | `MediaEnumerator` + `model/MediaKind.kt` | Flip6 DCIM preferred |
| Embedded CR3 preview | `preview/Cr3PreviewExtractor.kt`, `PreviewRepository.kt` | Real R8/R10 CR3 |
| Export folder persist + PICK byte copy | `export/ExportService.kt` | Flip6 storage |
| LR handoff path | UI hint only — **device smoke pending** | Flip6 + LR Mobile |

Unit tests (no device): `./gradlew :app:testDebugUnitTest` — covers whitelist + synthetic CR3 JPEG extract.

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
