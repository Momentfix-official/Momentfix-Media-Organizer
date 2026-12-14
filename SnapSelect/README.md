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

Progressive loading for ~3000 CR3: metadata first, visible-cell thumbnails, concurrency caps — see `MediaEnumerator`, `ThumbnailService`, `ConcurrencyLimits`.

Default export suggestion: **On My iPad / SnapSelect / PICK** (created under app Documents when the user accepts the default).

## Notes

- Real CR3 ImageIO validation and SD bookmark lifecycle need a physical iPad + Canon R8/R10 samples.
- Spike evidence / go-no-go: project store `internal/spike-results.md`.
