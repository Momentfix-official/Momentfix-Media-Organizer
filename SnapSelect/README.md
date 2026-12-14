# SnapSelect (iPad)

iPad-native SwiftUI app for fast CR3/JPEG select from SD cards, then copy PICK originals into a remembered folder for Lightroom Mobile (Add Photos → Files).

**Product name:** SnapSelect  
**Deployment:** iPadOS 18.0+ (iPad only)  
**Validation device:** iPad Pro 12.9" 5th gen · iPadOS 27.2.1  

This folder is the SnapSelect MVP scaffold and technical spikes. The repo root still contains the existing **Momentfix Media Organizer** (Python desktop) — that product is unchanged.

## Open in Xcode

1. On a Mac with Xcode 16+, open `SnapSelect.xcodeproj`.
2. Select an iPad simulator or a physical iPad (SD / Document Picker needs a device or Files mock).
3. Build & run the **SnapSelect** scheme.

## Spikes (in-app)

| ID | What | Where |
|----|------|--------|
| `spike-sd-bookmark` | Document Picker folder + security-scoped bookmark persist/restore + graceful SD disconnect | `Services/FolderAccessService.swift`, `Services/BookmarkStore.swift` |
| `spike-cr3-preview` | ImageIO embedded thumbnails; CR3/JPEG whitelist only | `Services/ThumbnailService.swift`, `Services/MediaEnumerator.swift` |
| `spike-export-bookmark` | Export folder pick + bookmark reuse + `NSFileCoordinator` byte copy of PICK originals | `Services/ExportService.swift`, `Services/DefaultExportFolder.swift` |

## MVP UI (in progress)

| Area | Status |
|------|--------|
| Folder browse | Progressive CR3/JPEG enum, sort (date/name), counts, skip MP4 |
| Thumbnails | Lazy grid, disk/memory cache, retry, concurrency caps |
| Viewer | Fullscreen swipe, pinch zoom/pan (`UIScrollView`), counter, filmstrip |
| Pick/Reject | Filters, badges, sandbox session JSON persistence (offline keep) |
| Compare | 2-up synced zoom; entry = current + neighbor (prefer next); per-panel PICK |
| Export | Sheet + remembered/default folder + progress/errors |
| LR handoff | Post-export Add Photos → Files checklist |

Progressive loading for ~3000 CR3: metadata first, visible-cell thumbnails, concurrency caps — see `MediaEnumerator`, `ThumbnailService`, `ConcurrencyLimits`.

## Notes / blockers

- Spikes are **Conditional Go** until a physical iPad + Canon R8/R10 CR3/SD smoke.
- This agent cannot compile with Xcode (Linux). Open the project on a Mac; set Development Team.
- Spike evidence: project store `internal/spike-results.md`; progress: `internal/mvp-progress.md`.
