import Foundation

enum ExportError: LocalizedError {
    case noPicks
    case destinationUnavailable
    case insufficientSpace(needed: Int64, available: Int64?)
    case copyFailed(fileName: String, underlying: String)
    case partialFailure(succeeded: Int, failed: [String])

    var errorDescription: String? {
        switch self {
        case .noPicks:
            return "No PICK photos to copy."
        case .destinationUnavailable:
            return "Export folder is unavailable. Choose a folder again."
        case .insufficientSpace(let needed, let available):
            let needMB = Double(needed) / 1_048_576
            if let available {
                let availMB = Double(available) / 1_048_576
                return String(format: "Not enough space. Need ~%.0f MB, about %.0f MB free.", needMB, availMB)
            }
            return String(format: "Not enough space. Need ~%.0f MB.", needMB)
        case .copyFailed(let fileName, let underlying):
            return "Failed to copy \(fileName): \(underlying)"
        case .partialFailure(let succeeded, let failed):
            return "Copied \(succeeded) file(s); \(failed.count) failed: \(failed.joined(separator: ", "))"
        }
    }
}

struct ExportProgress: Sendable {
    var completed: Int
    var total: Int
    var currentFileName: String?
}

/// Export folder bookmark reuse + NSFileCoordinator byte copy of PICK originals.
/// Spike: `spike-export-bookmark`.
final class ExportService: @unchecked Sendable {
    static let shared = ExportService()

    private let folderAccess = FolderAccessService.shared

    /// Resolve export destination from bookmark, or create/use default On My iPad/SnapSelect/PICK.
    func resolveDestination(bookmark: Data?) throws -> ScopedFolder {
        if let bookmark {
            return try folderAccess.resolve(bookmark: bookmark)
        }
        let url = try DefaultExportFolder.ensureDefaultDirectory()
        let data = try DefaultExportFolder.makeDefaultBookmark()
        let accessing = url.startAccessingSecurityScopedResource()
        return ScopedFolder(url: url, bookmarkData: data, didStartAccess: accessing)
    }

    /// Byte-copy PICK originals into `destination`, preserving file names.
    func exportPicks(
        photos: [PhotoRecord],
        sourceRoot: URL,
        destination: URL,
        progress: @Sendable (ExportProgress) -> Void
    ) throws {
        let picks = photos.filter { $0.state == .pick }
        guard !picks.isEmpty else { throw ExportError.noPicks }

        let totalBytes = picks.reduce(Int64(0)) { $0 + $1.fileSize }
        if let free = try? freeSpace(at: destination), free < totalBytes {
            throw ExportError.insufficientSpace(needed: totalBytes, available: free)
        }

        var failures: [String] = []
        var succeeded = 0

        for (index, photo) in picks.enumerated() {
            progress(ExportProgress(completed: index, total: picks.count, currentFileName: photo.fileName))
            let from = photo.resolvedURL(relativeTo: sourceRoot)
            let to = destination.appendingPathComponent(photo.fileName)

            do {
                try coordinatedCopy(from: from, to: to)
                succeeded += 1
            } catch {
                failures.append(photo.fileName)
            }
        }

        progress(ExportProgress(completed: picks.count, total: picks.count, currentFileName: nil))

        if !failures.isEmpty {
            throw ExportError.partialFailure(succeeded: succeeded, failed: failures)
        }
    }

    /// NSFileCoordinator-based byte copy (original bytes; no re-encode).
    func coordinatedCopy(from source: URL, to destination: URL) throws {
        var coordinatorError: NSError?
        var copyError: Error?

        let coordinator = NSFileCoordinator(filePresenter: nil)
        coordinator.coordinate(
            readingItemAt: source,
            options: [],
            writingItemAt: destination,
            options: [.forReplacing],
            error: &coordinatorError
        ) { readURL, writeURL in
            do {
                let fm = FileManager.default
                if fm.fileExists(atPath: writeURL.path) {
                    try fm.removeItem(at: writeURL)
                }
                try fm.copyItem(at: readURL, to: writeURL)
            } catch {
                copyError = error
            }
        }

        if let coordinatorError {
            throw ExportError.copyFailed(fileName: source.lastPathComponent, underlying: coordinatorError.localizedDescription)
        }
        if let copyError {
            throw ExportError.copyFailed(fileName: source.lastPathComponent, underlying: copyError.localizedDescription)
        }
    }

    private func freeSpace(at url: URL) throws -> Int64 {
        let values = try url.resourceValues(forKeys: [.volumeAvailableCapacityForImportantUsageKey])
        if let capacity = values.volumeAvailableCapacityForImportantUsage {
            return capacity
        }
        let attrs = try FileManager.default.attributesOfFileSystem(forPath: url.path)
        if let free = attrs[.systemFreeSize] as? Int64 {
            return free
        }
        return Int64.max
    }
}

