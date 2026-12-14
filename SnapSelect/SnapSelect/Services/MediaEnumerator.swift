import Foundation

/// Progressive CR3/JPEG enumeration — metadata first, batched yields, MP4 ignored.
/// Designed for ~3000 files without blocking the UI waiting for the full library.
actor MediaEnumerator {
    struct Progress: Sendable {
        var photos: [PhotoRecord]
        var scannedFileCount: Int
        var skippedNonPhotoCount: Int
        var isFinished: Bool
    }

    /// Enumerate recursively under `root`, yielding batches of PhotoRecords.
    /// Only CR3/JPEG are included; other extensions (e.g. MP4) increment `skippedNonPhotoCount`.
    func enumerate(
        root: URL,
        onBatch: @Sendable (Progress) async -> Void
    ) async throws {
        var photos: [PhotoRecord] = []
        var scanned = 0
        var skipped = 0
        var batchBuffer: [PhotoRecord] = []

        let resourceKeys: [URLResourceKey] = [
            .isRegularFileKey,
            .fileSizeKey,
            .contentModificationDateKey,
            .isDirectoryKey
        ]

        guard let enumerator = FileManager.default.enumerator(
            at: root,
            includingPropertiesForKeys: resourceKeys,
            options: [.skipsHiddenFiles]
        ) else {
            await onBatch(Progress(photos: [], scannedFileCount: 0, skippedNonPhotoCount: 0, isFinished: true))
            return
        }

        // Manual iteration so we can batch and yield without loading everything first.
        while let item = enumerator.nextObject() as? URL {
            try Task.checkCancellation()
            scanned += 1

            let values = try item.resourceValues(forKeys: Set(resourceKeys))
            if values.isDirectory == true { continue }
            guard values.isRegularFile == true else { continue }

            guard let kind = MediaKind.from(url: item) else {
                skipped += 1
                continue
            }

            let relative = item.path.replacingOccurrences(of: root.path, with: "")
                .trimmingCharacters(in: CharacterSet(charactersIn: "/"))

            let record = PhotoRecord(
                relativePath: relative,
                fileName: item.lastPathComponent,
                fileSize: Int64(values.fileSize ?? 0),
                contentModificationDate: values.contentModificationDate,
                kind: kind
            )
            batchBuffer.append(record)

            if batchBuffer.count >= ConcurrencyLimits.enumerationBatchSize {
                photos.append(contentsOf: batchBuffer)
                photos.sort(by: Self.sortKey)
                let snapshot = photos
                let progress = Progress(
                    photos: snapshot,
                    scannedFileCount: scanned,
                    skippedNonPhotoCount: skipped,
                    isFinished: false
                )
                batchBuffer.removeAll(keepingCapacity: true)
                await onBatch(progress)
                // Yield so SwiftUI can render metadata rows before thumbnails catch up.
                await Task.yield()
            }
        }

        if !batchBuffer.isEmpty {
            photos.append(contentsOf: batchBuffer)
            photos.sort(by: Self.sortKey)
        } else {
            photos.sort(by: Self.sortKey)
        }

        await onBatch(
            Progress(
                photos: photos,
                scannedFileCount: scanned,
                skippedNonPhotoCount: skipped,
                isFinished: true
            )
        )
    }

    private static func sortKey(_ a: PhotoRecord, _ b: PhotoRecord) -> Bool {
        let da = a.contentModificationDate ?? .distantPast
        let db = b.contentModificationDate ?? .distantPast
        if da != db { return da > db }
        return a.fileName.localizedStandardCompare(b.fileName) == .orderedAscending
    }
}
