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
    @Published var showExportSheet = false
    @Published var useDefaultExportFolder = true
    @Published var isSourceOnline = false
    @Published var exportFolderDisplayName: String = DefaultExportFolder.displayPathHint
    @Published var lastExportError: String?

    // Browse / select
    @Published var filter: LibraryFilter = .all
    @Published var sort: LibrarySort = .dateNewest

    // Viewer
    @Published var isViewerPresented = false
    @Published var viewerIndex: Int = 0

    // Compare — left is anchor (current); right is neighbor
    @Published var isComparePresented = false
    @Published var compareLeftID: String?
    @Published var compareRightID: String?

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
    var pickPhotos: [PhotoRecord] { photos.filter { $0.state == .pick }.sorted(by: sort.areInOrder) }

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

    // MARK: - Compare
    // Entry rule (fixed): current + neighbor. Prefer next; else previous.
    // Documented in internal/mvp-progress.md.

    var canOpenCompare: Bool {
        let list = viewerPhotos
        guard list.indices.contains(viewerIndex) else { return false }
        return list.count >= 2
    }

    var compareLeftPhoto: PhotoRecord? {
        guard let id = compareLeftID else { return nil }
        return photos.first(where: { $0.id == id })
    }

    var compareRightPhoto: PhotoRecord? {
        guard let id = compareRightID else { return nil }
        return photos.first(where: { $0.id == id })
    }

    func openCompareFromViewer() {
        let list = viewerPhotos
        guard list.indices.contains(viewerIndex), list.count >= 2 else { return }
        let left = list[viewerIndex]
        let right: PhotoRecord
        if list.indices.contains(viewerIndex + 1) {
            right = list[viewerIndex + 1]
        } else {
            right = list[viewerIndex - 1]
        }
        compareLeftID = left.id
        compareRightID = right.id
        isComparePresented = true
    }

    func canCompareShift(towardNext: Bool) -> Bool {
        let list = viewerPhotos
        guard
            let leftID = compareLeftID,
            let leftIdx = list.firstIndex(where: { $0.id == leftID }),
            let rightID = compareRightID,
            let rightIdx = list.firstIndex(where: { $0.id == rightID })
        else { return false }

        if towardNext {
            let candidate = max(leftIdx, rightIdx) + 1
            return list.indices.contains(candidate)
        } else {
            let candidate = min(leftIdx, rightIdx) - 1
            return list.indices.contains(candidate)
        }
    }

    /// Move the neighbor (right) while keeping the anchor (left) fixed when possible.
    func compareShiftNeighbor(towardNext: Bool) {
        let list = viewerPhotos
        guard
            let leftID = compareLeftID,
            let leftIdx = list.firstIndex(where: { $0.id == leftID })
        else { return }

        guard let rightID = compareRightID,
              let rightIdx = list.firstIndex(where: { $0.id == rightID })
        else { return }

        let nextRight: Int
        if towardNext {
            nextRight = max(leftIdx, rightIdx) + 1
        } else {
            nextRight = min(leftIdx, rightIdx) - 1
        }
        guard list.indices.contains(nextRight), list[nextRight].id != leftID else { return }
        compareRightID = list[nextRight].id
    }

    // MARK: - Export (spike-export-bookmark)

    func prepareDefaultExportIfNeeded() async {
        if let existing = await bookmarks.loadBookmark(for: .exportFolder) {
            useDefaultExportFolder = false
            if let scoped = try? folderAccess.resolve(bookmark: existing) {
                exportFolderDisplayName = scoped.url.lastPathComponent
                scoped.stopAccessing()
            } else {
                exportFolderDisplayName = "Remembered export folder"
            }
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
            exportFolderDisplayName = DefaultExportFolder.displayPathHint
            logSpike("spike-export-bookmark: default \(DefaultExportFolder.displayPathHint) prepared.")
        } catch {
            logSpike("default export folder failed: \(error.localizedDescription)")
        }
    }

    func useDefaultExportDestination() async {
        do {
            _ = try DefaultExportFolder.ensureDefaultDirectory()
            let data = try DefaultExportFolder.makeDefaultBookmark()
            try await bookmarks.saveBookmark(data, for: .exportFolder)
            if var s = session {
                s.exportFolderBookmark = data
                session = s
            }
            useDefaultExportFolder = true
            exportFolderDisplayName = DefaultExportFolder.displayPathHint
            logSpike("spike-export-bookmark: reset to default \(DefaultExportFolder.displayPathHint).")
        } catch {
            lastExportError = error.localizedDescription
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
            exportFolderDisplayName = url.path
            logSpike("spike-export-bookmark: export folder set to “\(url.lastPathComponent)”.")
        } catch {
            statusMessage = error.localizedDescription
            lastExportError = error.localizedDescription
            logSpike("spike-export-bookmark: set export folder failed — \(error.localizedDescription)")
        }
    }

    func openExportSheet() {
        lastExportError = nil
        showExportSheet = true
    }

    func runExport() {
        guard pickCount > 0 else {
            lastExportError = ExportError.noPicks.localizedDescription
            return
        }
        guard let source = sourceScoped, isSourceOnline else {
            lastExportError = "Source folder not available. Reconnect SD and re-open."
            phase = .sourceUnavailable(lastExportError ?? "")
            return
        }
        guard folderAccess.isReachable(source) else {
            isSourceOnline = false
            lastExportError = FolderAccessError.volumeUnavailable.errorDescription
            phase = .sourceUnavailable(lastExportError ?? "SD gone")
            logSpike("spike-sd-bookmark: export aborted — SD disconnected.")
            return
        }

        phase = .exporting
        lastExportError = nil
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
                if useDefaultExportFolder {
                    exportFolderDisplayName = DefaultExportFolder.displayPathHint
                } else {
                    exportFolderDisplayName = destURL.path
                }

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
                let hint = exportFolderDisplayName
                showExportSheet = false
                phase = .exportDone(copied: count, pathHint: hint)
                logSpike("spike-export-bookmark: copied \(count) PICK original(s) to \(hint).")
            } catch {
                lastExportError = error.localizedDescription
                statusMessage = error.localizedDescription
                phase = .browsing
                logSpike("spike-export-bookmark: export failed — \(error.localizedDescription)")
            }
        }
    }

    func dismissExportDone() {
        phase = .browsing
        exportProgress = nil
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
