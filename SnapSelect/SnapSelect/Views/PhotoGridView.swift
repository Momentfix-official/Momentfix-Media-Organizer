import SwiftUI

struct PhotoGridView: View {
    @EnvironmentObject private var model: AppModel

    private let columns = [
        GridItem(.adaptive(minimum: 120, maximum: 180), spacing: 8)
    ]

    var body: some View {
        VStack(spacing: 0) {
            header
            ScrollView {
                LazyVGrid(columns: columns, spacing: 8) {
                    ForEach(model.photos) { photo in
                        ThumbnailCell(photo: photo)
                    }
                }
                .padding(12)

                if !model.enumerationFinished {
                    HStack(spacing: 8) {
                        ProgressView()
                        Text("Scanning… \(model.photos.count) photos · \(model.scannedFileCount) files")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    .padding(.bottom, 16)
                }
            }

            exportBar
            SpikeStatusPanel()
                .padding(.bottom, 8)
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
    }

    private var header: some View {
        HStack {
            VStack(alignment: .leading, spacing: 2) {
                Text(model.sourceDisplayName.isEmpty ? "Library" : model.sourceDisplayName)
                    .font(.headline)
                Text(
                    "\(model.photos.count) photos · PICK \(model.pickCount) · skipped \(model.skippedNonPhotoCount) non-photo"
                )
                .font(.caption)
                .foregroundStyle(.secondary)
            }
            Spacer()
            if case .loadingMetadata = model.phase {
                ProgressView()
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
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
            .disabled(model.pickCount == 0 || model.phase == .exporting)
        }
        .padding()
        .background(Color.black.opacity(0.35))
    }
}

struct ThumbnailCell: View {
    @EnvironmentObject private var model: AppModel
    let photo: PhotoRecord
    @State private var image: UIImage?

    var body: some View {
        ZStack(alignment: .bottomTrailing) {
            Group {
                if let image {
                    Image(uiImage: image)
                        .resizable()
                        .scaledToFill()
                } else {
                    Rectangle()
                        .fill(Color.white.opacity(0.08))
                        .overlay {
                            Image(systemName: photo.kind == .cr3 ? "camera.aperture" : "photo")
                                .foregroundStyle(.secondary)
                        }
                }
            }
            .frame(minHeight: 120)
            .clipped()

            badge
                .padding(6)
        }
        .aspectRatio(1, contentMode: .fit)
        .clipShape(RoundedRectangle(cornerRadius: 6))
        .contentShape(Rectangle())
        .onTapGesture {
            model.togglePick(photo)
        }
        .onLongPressGesture {
            model.markReject(photo)
        }
        .task(id: photo.id) {
            // Visible-cell decode only — LazyVGrid cancels when off-screen.
            image = await model.thumbnail(for: photo)
            if image != nil, photo.kind == .cr3 {
                // One-shot log sparingly via empty check would spam; skip per-cell logs.
            }
        }
    }

    @ViewBuilder
    private var badge: some View {
        switch photo.state {
        case .pick:
            Text("PICK")
                .font(.caption2.bold())
                .padding(.horizontal, 6)
                .padding(.vertical, 3)
                .background(Color.orange)
                .foregroundStyle(.black)
                .clipShape(RoundedRectangle(cornerRadius: 4))
        case .reject:
            Text("REJECT")
                .font(.caption2.bold())
                .padding(.horizontal, 6)
                .padding(.vertical, 3)
                .background(Color.red.opacity(0.85))
                .foregroundStyle(.white)
                .clipShape(RoundedRectangle(cornerRadius: 4))
        case .unset:
            EmptyView()
        }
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
