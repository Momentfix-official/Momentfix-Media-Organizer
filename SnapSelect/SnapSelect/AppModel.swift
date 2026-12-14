import Combine
import Foundation
import SwiftUI
import UIKit

@MainActor
final class AppModel: ObservableObject {
    enum Phase: Equatable {
        case empty
        case loadingMetadata
        case browsing
        case sourceUnavailable(String)
        case exporting
        case exportDone(copied: Int, pathHint: String)
    }

    @Published var phase: Phase = .empty
    @Published var session: Session?
    @Published var sourceDisplayName: String = ""
    @Published var photos: [PhotoRecord] = []
    @Published var scannedFileCount: Int = 0
    @Published var skippedNonPhotoCount: Int = 0
    @Published var enumerationFinished: Bool = false
    @Published var statusMessage: String = ""
    @Published var spikeLog: [String] = []
    @Published var exportProgress: ExportProgress?
    @Published var showSourcePicker = false
    @Published var showExportPicker = false
    @Published var useDefaultExportFolder = true

    private let bookmarks = BookmarkStore()
    private let folderAccess = FolderAccessService.shared
    private let enumerator = MediaEnumerator()
    private let exportService = ExportService.shared

    private var sourceScoped: ScopedFolder?
    private var enumerateTask: Task<Void, Never>?

    var pickCount: Int { photos.filter { $0.state == .pick }.count }

    init() {
        Task { await restoreIfPossible() }
    }

    func logSpike(_ message: String) {
        let stamp = ISO8601DateFormatter().string(from: Date())
        spikeLog.insert("[\(stamp)] \(message)", at: 0)
        if spikeLog.count > 40 { spikeLog.removeLast(spikeLog.count - 40) }
    }

    // MARK: - Source folder (spike-sd-bookmark)

    func openSourceFolder(_ url: URL) {
        enumerateTask?.cancel()
        sourceScoped?.stopAccessing()
        sourceScoped = nil

        do {
            let bookmark = try folderAccess.makeBookmark(from: url)
            let scoped = try folderAccess.resolve(bookmark: bookmark)
            sourceScoped = scoped
            sourceDisplayName = url.lastPathComponent

            Task {
                try? await bookmarks.saveBookmark(scoped.bookmarkData, for: .sourceFolder)
            }

            var session = Session(
                displayName: url.lastPathComponent,
                sourceFolderBookmark: scoped.bookmarkData,
                exportFolderBookmark: nil,
                photos: []
            )
            self.session = session
            logSpike("spike-sd-bookmark: folder opened “\(url.lastPathComponent)”, bookmark saved.")
            beginEnumeration(root: scoped.url, session: &session)
        } catch {
            phase = .sourceUnavailable(error.localizedDescription)
            logSpike("spike-sd-bookmark: open failed — \(error.localizedDescription)")
        }
    }

    func restoreIfPossible() async {
        guard let data = await bookmarks.loadBookmark(for: .sourceFolder) else {
            phase = .empty
            return
        }
        do {
            let scoped = try folderAccess.resolve(bookmark: data)
            sourceScoped = scoped
            sourceDisplayName = scoped.url.lastPathComponent
            if data != scoped.bookmarkData {
                try? await bookmarks.saveBookmark(scoped.bookmarkData, for: .sourceFolder)
                logSpike("spike-sd-bookmark: stale bookmark refreshed on restore.")
            } else {
                logSpike("spike-sd-bookmark: restored source bookmark after launch.")
            }

            var session = await bookmarks.loadSession() ?? Session(
                displayName: scoped.url.lastPathComponent,
                sourceFolderBookmark: scoped.bookmarkData
            )
            session.sourceFolderBookmark = scoped.bookmarkData
            self.session = session
            beginEnumeration(root: scoped.url, session: &session)
        } catch {
            phase = .sourceUnavailable(error.localizedDescription)
            logSpike("spike-sd-bookmark: restore failed — \(error.localizedDescription)")
        }
    }

    func reselectSource() {
        enumerateTask?.cancel()
        sourceScoped?.stopAccessing()
        sourceScoped = nil
        photos = []
        phase = .empty
        showSourcePicker = true
    }

    // MARK: - Enumeration + progressive load

    private func beginEnumeration(root: URL, session: inout Session) {
        phase = .loadingMetadata
        enumerationFinished = false
        photos = session.photos
        let priorStates = Dictionary(uniqueKeysWithValues: session.photos.map { ($0.relativePath, $0.state) })

        enumerateTask?.cancel()
        enumerateTask = Task { [weak self] in
            guard let self else { return }
            do {
                try await enumerator.enumerate(root: root) { progress in
                    await MainActor.run {
                        var merged = progress.photos
                        for i in merged.indices {
                            if let prior = priorStates[merged[i].relativePath] {
                                merged[i].state = prior
                            }
                        }
                        self.photos = merged
                        self.scannedFileCount = progress.scannedFileCount
                        self.skippedNonPhotoCount = progress.skippedNonPhotoCount
                        self.enumerationFinished = progress.isFinished
                        self.phase = .browsing
                        if progress.isFinished {
                            self.logSpike(
                                "enumerate: \(merged.count) CR3/JPEG, skipped \(progress.skippedNonPhotoCount) non-photos (e.g. MP4)."
                            )
                            self.persistSessionPhotos(merged)
                        }
                    }
                }
            } catch is CancellationError {
                // ignore
            } catch {
                await MainActor.run {
                    if let scoped = self.sourceScoped, !self.folderAccess.isReachable(scoped) {
                        self.phase = .sourceUnavailable(FolderAccessError.volumeUnavailable.errorDescription ?? "Volume gone")
                        self.logSpike("spike-sd-bookmark: SD disconnect during enumerate.")
                    } else {
                        self.statusMessage = error.localizedDescription
                        self.logSpike("enumerate error: \(error.localizedDescription)")
                    }
                }
            }
        }
    }

    private func persistSessionPhotos(_ photos: [PhotoRecord]) {
        guard var session else { return }
        session.photos = photos
        self.session = session
        Task { try? await bookmarks.saveSession(session) }
    }

    func togglePick(_ photo: PhotoRecord) {
        guard let idx = photos.firstIndex(where: { $0.id == photo.id }) else { return }
        photos[idx].state = photos[idx].state == .pick ? .unset : .pick
        photos[idx].updatedAt = Date()
        persistSessionPhotos(photos)
    }

    func markReject(_ photo: PhotoRecord) {
        guard let idx = photos.firstIndex(where: { $0.id == photo.id }) else { return }
        photos[idx].state = photos[idx].state == .reject ? .unset : .reject
        photos[idx].updatedAt = Date()
        persistSessionPhotos(photos)
    }

    // MARK: - Export (spike-export-bookmark)

    func prepareDefaultExportIfNeeded() async {
        if await bookmarks.loadBookmark(for: .exportFolder) != nil {
            useDefaultExportFolder = false
            return
        }
        do {
            _ = try DefaultExportFolder.ensureDefaultDirectory()
            let data = try DefaultExportFolder.makeDefaultBookmark()
            try await bookmarks.saveBookmark(data, for: .exportFolder)
            if var s = session {
                s.exportFolderBookmark = data
                session = s
            }
            useDefaultExportFolder = true
            logSpike("spike-export-bookmark: default \(DefaultExportFolder.displayPathHint) prepared.")
        } catch {
            logSpike("default export folder failed: \(error.localizedDescription)")
        }
    }

    func setExportFolder(_ url: URL) {
        do {
            let bookmark = try folderAccess.makeBookmark(from: url)
            Task {
                try? await bookmarks.saveBookmark(bookmark, for: .exportFolder)
            }
            if var s = session {
                s.exportFolderBookmark = bookmark
                session = s
            }
            useDefaultExportFolder = false
            logSpike("spike-export-bookmark: export folder set to “\(url.lastPathComponent)”.")
        } catch {
            statusMessage = error.localizedDescription
            logSpike("spike-export-bookmark: set export folder failed — \(error.localizedDescription)")
        }
    }

    func runExport() {
        guard let source = sourceScoped else {
            phase = .sourceUnavailable("Source folder not available. Reconnect SD and re-open.")
            return
        }
        guard folderAccess.isReachable(source) else {
            phase = .sourceUnavailable(FolderAccessError.volumeUnavailable.errorDescription ?? "SD gone")
            logSpike("spike-sd-bookmark: export aborted — SD disconnected.")
            return
        }

        phase = .exporting
        Task {
            var dest: ScopedFolder?
            defer { dest?.stopAccessing() }
            do {
                let exportBookmark = await bookmarks.loadBookmark(for: .exportFolder)
                dest = try exportService.resolveDestination(bookmark: exportBookmark)
                // Refresh stored bookmark if resolver refreshed it.
                if let dest, let exportBookmark, dest.bookmarkData != exportBookmark {
                    try? await bookmarks.saveBookmark(dest.bookmarkData, for: .exportFolder)
                } else if let dest, exportBookmark == nil {
                    try? await bookmarks.saveBookmark(dest.bookmarkData, for: .exportFolder)
                }

                let root = source.url
                let destURL = dest!.url
                let photoSnapshot = photos
                try exportService.exportPicks(
                    photos: photoSnapshot,
                    sourceRoot: root,
                    destination: destURL,
                    progress: { prog in
                        Task { @MainActor in
                            self.exportProgress = prog
                        }
                    }
                )
                let count = photoSnapshot.filter { $0.state == .pick }.count
                let hint = useDefaultExportFolder
                    ? DefaultExportFolder.displayPathHint
                    : destURL.lastPathComponent
                phase = .exportDone(copied: count, pathHint: hint)
                logSpike("spike-export-bookmark: copied \(count) PICK original(s) to \(hint).")
            } catch {
                statusMessage = error.localizedDescription
                phase = .browsing
                logSpike("spike-export-bookmark: export failed — \(error.localizedDescription)")
            }
        }
    }

    func thumbnail(for photo: PhotoRecord) async -> UIImage? {
        guard let source = sourceScoped else { return nil }
        return await ThumbnailService.shared.thumbnail(for: photo, sourceRoot: source.url)
    }
}
