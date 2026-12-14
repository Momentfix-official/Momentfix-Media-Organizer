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
    @Published var isSourceOnline = false

    // Browse / select
    @Published var filter: LibraryFilter = .all
    @Published var sort: LibrarySort = .dateNewest

    // Viewer
    @Published var isViewerPresented = false
    @Published var viewerIndex: Int = 0

    private let bookmarks = BookmarkStore()
    private let folderAccess = FolderAccessService.shared
    private let enumerator = MediaEnumerator()
    private let exportService = ExportService.shared

    private var sourceScoped: ScopedFolder?
    private var enumerateTask: Task<Void, Never>?
    private var persistTask: Task<Void, Never>?

    var pickCount: Int { photos.filter { $0.state == .pick }.count }
    var rejectCount: Int { photos.filter { $0.state == .reject }.count }
    var unsetCount: Int { photos.filter { $0.state == .unset }.count }

    /// Filtered + sorted view used by grid and viewer navigation.
    var visiblePhotos: [PhotoRecord] {
        photos
            .filter { filter.matches($0.state) }
            .sorted(by: sort.areInOrder)
    }

    /// Viewer uses the same filtered set so swipe stays within the active filter.
    var viewerPhotos: [PhotoRecord] { visiblePhotos }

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
            isSourceOnline = true
            sourceDisplayName = url.lastPathComponent

            Task {
                try? await bookmarks.saveBookmark(scoped.bookmarkData, for: .sourceFolder)
            }

            let priorExport = session?.exportFolderBookmark
            let priorStates = Dictionary(
                uniqueKeysWithValues: (session?.photos ?? []).map { ($0.relativePath, $0.state) }
            )

            var session = Session(
                displayName: url.lastPathComponent,
                sourceFolderBookmark: scoped.bookmarkData,
                exportFolderBookmark: priorExport,
                photos: []
            )
            self.session = session
            logSpike("spike-sd-bookmark: folder opened “\(url.lastPathComponent)”, bookmark saved.")
            beginEnumeration(root: scoped.url, priorStates: priorStates)
        } catch {
            isSourceOnline = false
            phase = .sourceUnavailable(error.localizedDescription)
            logSpike("spike-sd-bookmark: open failed — \(error.localizedDescription)")
        }
    }

    func restoreIfPossible() async {
        // Always try to restore select session (sandbox) even if SD bookmark fails.
        let savedSession = await bookmarks.loadSession()
        if let savedSession {
            self.session = savedSession
            self.photos = savedSession.photos.sorted(by: sort.areInOrder)
            self.sourceDisplayName = savedSession.displayName
        }

        guard let data = await bookmarks.loadBookmark(for: .sourceFolder) else {
            if savedSession != nil {
                isSourceOnline = false
                phase = .browsing
                statusMessage = "Saved session loaded offline. Open the SD folder to load previews."
                logSpike("persistence: session restored without source bookmark.")
            } else {
                phase = .empty
            }
            return
        }

        do {
            let scoped = try folderAccess.resolve(bookmark: data)
            sourceScoped = scoped
            isSourceOnline = true
            sourceDisplayName = scoped.url.lastPathComponent
            if data != scoped.bookmarkData {
                try? await bookmarks.saveBookmark(scoped.bookmarkData, for: .sourceFolder)
                logSpike("spike-sd-bookmark: stale bookmark refreshed on restore.")
            } else {
                logSpike("spike-sd-bookmark: restored source bookmark after launch.")
            }

            var session = savedSession ?? Session(
                displayName: scoped.url.lastPathComponent,
                sourceFolderBookmark: scoped.bookmarkData
            )
            session.sourceFolderBookmark = scoped.bookmarkData
            self.session = session
            let priorStates = Dictionary(uniqueKeysWithValues: session.photos.map { ($0.relativePath, $0.state) })
            beginEnumeration(root: scoped.url, priorStates: priorStates)
        } catch {
            isSourceOnline = false
            if let savedSession, !savedSession.photos.isEmpty {
                // Keep PICK/REJECT visible offline with placeholders.
                phase = .browsing
                statusMessage = error.localizedDescription
                logSpike("spike-sd-bookmark: restore failed — offline session kept (\(savedSession.photos.count) photos).")
            } else {
                phase = .sourceUnavailable(error.localizedDescription)
                logSpike("spike-sd-bookmark: restore failed — \(error.localizedDescription)")
            }
        }
    }

    func reselectSource() {
        enumerateTask?.cancel()
        sourceScoped?.stopAccessing()
        sourceScoped = nil
        isSourceOnline = false
        // Keep photos/session for re-merge after reselect.
        phase = .empty
        showSourcePicker = true
    }

    // MARK: - Enumeration + progressive load

    private func beginEnumeration(root: URL, priorStates: [String: SelectState]) {
        phase = .loadingMetadata
        enumerationFinished = false
        if photos.isEmpty {
            photos = session?.photos ?? []
        }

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
                            } else if let existing = self.photos.first(where: { $0.relativePath == merged[i].relativePath }) {
                                merged[i].state = existing.state
                            }
                        }
                        self.photos = merged
                        self.scannedFileCount = progress.scannedFileCount
                        self.skippedNonPhotoCount = progress.skippedNonPhotoCount
                        self.enumerationFinished = progress.isFinished
                        self.phase = .browsing
                        self.isSourceOnline = true
                        if progress.isFinished {
                            self.logSpike(
                                "enumerate: \(merged.count) CR3/JPEG, skipped \(progress.skippedNonPhotoCount) non-photos (e.g. MP4)."
                            )
                            self.persistSessionPhotos(merged, immediate: true)
                        }
                    }
                }
            } catch is CancellationError {
                // ignore
            } catch {
                await MainActor.run {
                    self.isSourceOnline = false
                    if let scoped = self.sourceScoped, !self.folderAccess.isReachable(scoped) {
                        self.statusMessage = FolderAccessError.volumeUnavailable.errorDescription ?? "Volume gone"
                        self.phase = .browsing // keep select state visible
                        self.logSpike("spike-sd-bookmark: SD disconnect during enumerate — states kept.")
                    } else {
                        self.statusMessage = error.localizedDescription
                        self.logSpike("enumerate error: \(error.localizedDescription)")
                    }
                }
            }
        }
    }

    private func persistSessionPhotos(_ photos: [PhotoRecord], immediate: Bool = false) {
        guard var session else { return }
        session.photos = photos
        self.session = session

        persistTask?.cancel()
        let snapshot = session
        if immediate {
            Task { try? await bookmarks.saveSession(snapshot) }
            return
        }
        // Debounce rapid PICK taps so we don't thrash disk.
        persistTask = Task {
            try? await Task.sleep(nanoseconds: 250_000_000)
            guard !Task.isCancelled else { return }
            try? await bookmarks.saveSession(snapshot)
        }
    }

    // MARK: - Pick / Reject

    func setState(_ photo: PhotoRecord, _ state: SelectState) {
        guard let idx = photos.firstIndex(where: { $0.id == photo.id }) else { return }
        let previousID = photo.id
        photos[idx].state = state
        photos[idx].updatedAt = Date()
        persistSessionPhotos(photos)
        // If the active filter hides this photo, keep viewer on a valid neighbor.
        if isViewerPresented {
            let list = viewerPhotos
            if let newIdx = list.firstIndex(where: { $0.id == previousID }) {
                viewerIndex = newIdx
            } else if list.isEmpty {
                isViewerPresented = false
            } else {
                viewerIndex = min(viewerIndex, list.count - 1)
            }
        }
    }

    func togglePick(_ photo: PhotoRecord) {
        let next: SelectState = photo.state == .pick ? .unset : .pick
        setState(photo, next)
    }

    func markReject(_ photo: PhotoRecord) {
        let next: SelectState = photo.state == .reject ? .unset : .reject
        setState(photo, next)
    }

    // MARK: - Viewer navigation

    func openViewer(for photo: PhotoRecord) {
        let list = visiblePhotos
        guard let idx = list.firstIndex(where: { $0.id == photo.id }) else { return }
        viewerIndex = idx
        isViewerPresented = true
    }

    func viewerGoNext() {
        let count = viewerPhotos.count
        guard count > 0 else { return }
        viewerIndex = min(viewerIndex + 1, count - 1)
    }

    func viewerGoPrevious() {
        viewerIndex = max(viewerIndex - 1, 0)
    }

    func viewerJump(to index: Int) {
        guard viewerPhotos.indices.contains(index) else { return }
        viewerIndex = index
    }

    func prefetchViewerNeighbors() async {
        let list = viewerPhotos
        guard list.indices.contains(viewerIndex) else { return }
        let neighbors = [viewerIndex - 1, viewerIndex + 1].filter { list.indices.contains($0) }
        for i in neighbors {
            _ = await previewImage(for: list[i], maxPixelSize: 1600)
            _ = await thumbnail(for: list[i], maxPixelSize: 160)
        }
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
        guard let source = sourceScoped, isSourceOnline else {
            phase = .sourceUnavailable("Source folder not available. Reconnect SD and re-open.")
            return
        }
        guard folderAccess.isReachable(source) else {
            isSourceOnline = false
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

    // MARK: - Images

    func thumbnail(for photo: PhotoRecord, maxPixelSize: CGFloat = 360) async -> UIImage? {
        guard let source = sourceScoped, isSourceOnline else { return nil }
        return await ThumbnailService.shared.thumbnail(
            for: photo,
            sourceRoot: source.url,
            maxPixelSize: maxPixelSize
        )
    }

    func previewImage(for photo: PhotoRecord, maxPixelSize: CGFloat = 1600) async -> UIImage? {
        guard let source = sourceScoped, isSourceOnline else { return nil }
        return await ThumbnailService.shared.thumbnail(
            for: photo,
            sourceRoot: source.url,
            maxPixelSize: maxPixelSize
        )
    }

    func retryThumbnail(for photo: PhotoRecord) async -> UIImage? {
        guard let source = sourceScoped, isSourceOnline else { return nil }
        await ThumbnailService.shared.invalidate(photo: photo)
        return await ThumbnailService.shared.thumbnail(for: photo, sourceRoot: source.url)
    }
}
