import SwiftUI

struct PhotoGridView: View {
    @EnvironmentObject private var model: AppModel

    private let columns = [
        GridItem(.adaptive(minimum: 120, maximum: 180), spacing: 8)
    ]

    var body: some View {
        VStack(spacing: 0) {
            header
            filterBar
            if !model.statusMessage.isEmpty {
                statusBanner
            }
            ScrollView {
                LazyVGrid(columns: columns, spacing: 8) {
                    ForEach(model.visiblePhotos) { photo in
                        ThumbnailCell(photo: photo)
                    }
                }
                .padding(12)

                if model.visiblePhotos.isEmpty {
                    emptyFilterState
                }

                if !model.enumerationFinished, model.isSourceOnline {
                    HStack(spacing: 8) {
                        ProgressView()
                        Text("Scanning… \(model.photos.count) photos · \(model.scannedFileCount) files")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    .padding(.bottom, 16)
                }
            }

            bottomCounts
            exportBar
        }
        .background(Color(white: 0.07).ignoresSafeArea())
        .overlay {
            if case .exporting = model.phase {
                ExportOverlay()
            }
            if case .exportDone(let copied, let pathHint) = model.phase {
                ExportDoneOverlay(copied: copied, pathHint: pathHint)
            }
        }
        .fullScreenCover(isPresented: $model.isViewerPresented) {
            ViewerView()
                .environmentObject(model)
        }
    }

    private var header: some View {
        HStack(alignment: .center) {
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 8) {
                    Text(model.sourceDisplayName.isEmpty ? "Library" : model.sourceDisplayName)
                        .font(.headline)
                    if !model.isSourceOnline {
                        Text("OFFLINE")
                            .font(.caption2.bold())
                            .padding(.horizontal, 6)
                            .padding(.vertical, 2)
                            .background(Color.orange.opacity(0.3))
                            .foregroundStyle(.orange)
                            .clipShape(RoundedRectangle(cornerRadius: 4))
                    }
                }
                Text(
                    "\(model.photos.count) photos · skipped \(model.skippedNonPhotoCount) non-photo (MP4+)"
                )
                .font(.caption)
                .foregroundStyle(.secondary)
            }
            Spacer()
            Menu {
                ForEach(LibrarySort.allCases) { option in
                    Button {
                        model.sort = option
                    } label: {
                        if model.sort == option {
                            Label(option.title, systemImage: "checkmark")
                        } else {
                            Text(option.title)
                        }
                    }
                }
            } label: {
                Label(model.sort.title, systemImage: "arrow.up.arrow.down")
                    .font(.caption)
            }
            if case .loadingMetadata = model.phase {
                ProgressView()
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
    }

    private var filterBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                StateCountChip(
                    title: "All",
                    count: model.photos.count,
                    selected: model.filter == .all,
                    accent: .white
                ) { model.filter = .all }

                StateCountChip(
                    title: "Unset",
                    count: model.unsetCount,
                    selected: model.filter == .unset,
                    accent: .gray
                ) { model.filter = .unset }

                StateCountChip(
                    title: "PICK",
                    count: model.pickCount,
                    selected: model.filter == .pick,
                    accent: .orange
                ) { model.filter = .pick }

                StateCountChip(
                    title: "REJECT",
                    count: model.rejectCount,
                    selected: model.filter == .reject,
                    accent: .red
                ) { model.filter = .reject }
            }
            .padding(.horizontal, 16)
            .padding(.bottom, 8)
        }
    }

    private var statusBanner: some View {
        HStack {
            Image(systemName: "exclamationmark.triangle.fill")
                .foregroundStyle(.orange)
            Text(model.statusMessage)
                .font(.caption)
                .foregroundStyle(.secondary)
            Spacer()
            Button("Dismiss") { model.statusMessage = "" }
                .font(.caption)
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 6)
        .background(Color.orange.opacity(0.12))
    }

    private var emptyFilterState: some View {
        VStack(spacing: 8) {
            Text("No photos in this filter")
                .font(.subheadline.weight(.semibold))
            Text("CR3 and JPEG only — MP4 is never listed.")
                .font(.caption)
                .foregroundStyle(.secondary)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 40)
    }

    private var bottomCounts: some View {
        HStack {
            Text("Total \(model.photos.count)")
            Spacer()
            Text("PICK \(model.pickCount)")
                .foregroundStyle(.orange)
            Text("·")
                .foregroundStyle(.secondary)
            Text("REJECT \(model.rejectCount)")
                .foregroundStyle(.red.opacity(0.9))
            Text("·")
                .foregroundStyle(.secondary)
            Text("Unset \(model.unsetCount)")
                .foregroundStyle(.secondary)
        }
        .font(.caption.monospacedDigit())
        .padding(.horizontal, 16)
        .padding(.vertical, 8)
        .background(Color.black.opacity(0.25))
    }

    private var exportBar: some View {
        HStack {
            VStack(alignment: .leading, spacing: 2) {
                Text("Export PICK originals")
                    .font(.subheadline.weight(.semibold))
                Text(
                    model.useDefaultExportFolder
                        ? DefaultExportFolder.displayPathHint
                        : "Remembered export folder"
                )
                .font(.caption2)
                .foregroundStyle(.secondary)
            }
            Spacer()
            Button("Export \(model.pickCount)") {
                model.runExport()
            }
            .buttonStyle(.borderedProminent)
            .tint(.orange)
            .disabled(model.pickCount == 0 || model.phase == .exporting || !model.isSourceOnline)
        }
        .padding()
        .background(Color.black.opacity(0.35))
    }
}

struct ThumbnailCell: View {
    @EnvironmentObject private var model: AppModel
    let photo: PhotoRecord
    @State private var image: UIImage?
    @State private var loadFailed = false

    var body: some View {
        ZStack(alignment: .topLeading) {
            ZStack(alignment: .bottomTrailing) {
                Group {
                    if let image {
                        Image(uiImage: image)
                            .resizable()
                            .scaledToFill()
                    } else if loadFailed || !model.isSourceOnline {
                        Rectangle()
                            .fill(Color.white.opacity(0.08))
                            .overlay {
                                VStack(spacing: 6) {
                                    Image(systemName: model.isSourceOnline ? "photo.badge.exclamationmark" : "icloud.slash")
                                        .foregroundStyle(.secondary)
                                    if model.isSourceOnline {
                                        Button("Retry") {
                                            Task { await retry() }
                                        }
                                        .font(.caption2)
                                    }
                                }
                            }
                    } else {
                        Rectangle()
                            .fill(Color.white.opacity(0.08))
                            .overlay {
                                ProgressView()
                                    .controlSize(.small)
                            }
                    }
                }
                .frame(minHeight: 120)
                .clipped()

                // Badge tap toggles PICK (plan: badge tap / long-press)
                Button {
                    model.togglePick(photo)
                } label: {
                    if photo.state == .unset {
                        Image(systemName: "circle")
                            .font(.caption)
                            .foregroundStyle(.white.opacity(0.7))
                            .padding(6)
                    } else {
                        SelectBadge(state: photo.state, compact: true)
                            .padding(6)
                    }
                }
                .buttonStyle(.plain)
            }

            Text(photo.kind == .cr3 ? "CR3" : "JPG")
                .font(.system(size: 9, weight: .bold))
                .padding(.horizontal, 4)
                .padding(.vertical, 2)
                .background(Color.black.opacity(0.55))
                .foregroundStyle(.white.opacity(0.85))
                .clipShape(RoundedRectangle(cornerRadius: 3))
                .padding(4)
        }
        .aspectRatio(1, contentMode: .fit)
        .clipShape(RoundedRectangle(cornerRadius: 6))
        .contentShape(Rectangle())
        .onTapGesture {
            model.openViewer(for: photo)
        }
        .onLongPressGesture {
            model.togglePick(photo)
        }
        .contextMenu {
            Button(photo.state == .pick ? "Clear PICK" : "PICK") {
                model.togglePick(photo)
            }
            Button(photo.state == .reject ? "Clear REJECT" : "REJECT", role: .destructive) {
                model.markReject(photo)
            }
            Button("Open Viewer") {
                model.openViewer(for: photo)
            }
        }
        .task(id: "\(photo.id)-\(model.isSourceOnline)") {
            await load()
        }
    }

    private func load() async {
        loadFailed = false
        guard model.isSourceOnline else {
            image = nil
            return
        }
        let result = await model.thumbnail(for: photo)
        image = result
        loadFailed = (result == nil)
    }

    private func retry() async {
        loadFailed = false
        image = nil
        let result = await model.retryThumbnail(for: photo)
        image = result
        loadFailed = (result == nil)
    }
}

struct ExportOverlay: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        ZStack {
            Color.black.opacity(0.55).ignoresSafeArea()
            VStack(spacing: 12) {
                ProgressView()
                if let p = model.exportProgress {
                    Text("Copying \(p.completed)/\(p.total)")
                    if let name = p.currentFileName {
                        Text(name).font(.caption).foregroundStyle(.secondary)
                    }
                } else {
                    Text("Preparing export…")
                }
                Text("SD stays untouched — originals are byte-copied.")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
            }
            .padding(24)
            .background(Color(white: 0.12))
            .clipShape(RoundedRectangle(cornerRadius: 14))
        }
    }
}

struct ExportDoneOverlay: View {
    @EnvironmentObject private var model: AppModel
    let copied: Int
    let pathHint: String

    var body: some View {
        ZStack {
            Color.black.opacity(0.55).ignoresSafeArea()
            VStack(alignment: .leading, spacing: 14) {
                Text("Copied \(copied) PICK file(s)")
                    .font(.title3.bold())
                Text(pathHint)
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                Text("SD is unchanged. Next in Lightroom Mobile:")
                    .font(.footnote)
                VStack(alignment: .leading, spacing: 4) {
                    Text("1. Add Photos → Files")
                    Text("2. Open the folder above")
                    Text("3. Import CR3 / JPEG")
                }
                .font(.footnote.monospaced())
                Button("Done") {
                    model.phase = .browsing
                }
                .buttonStyle(.borderedProminent)
                .tint(.orange)
                .frame(maxWidth: .infinity)
            }
            .padding(24)
            .frame(maxWidth: 420)
            .background(Color(white: 0.12))
            .clipShape(RoundedRectangle(cornerRadius: 14))
        }
    }
}
