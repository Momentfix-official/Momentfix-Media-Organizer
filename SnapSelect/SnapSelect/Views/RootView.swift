import SwiftUI

struct RootView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        NavigationStack {
            Group {
                switch model.phase {
                case .empty:
                    FolderEmptyView()
                case .sourceUnavailable(let message):
                    SourceUnavailableView(message: message)
                case .loadingMetadata, .browsing, .exporting, .exportDone:
                    PhotoGridView()
                }
            }
            .navigationTitle("SnapSelect")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    if model.phase != .empty {
                        Button("Folder") { model.reselectSource() }
                    }
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Menu("More") {
                        Button("Export PICK…") { model.openExportSheet() }
                            .disabled(model.pickCount == 0)
                        Button("Change Export Folder") { model.showExportPicker = true }
                        Button("Use Default Export Folder") {
                            Task { await model.useDefaultExportDestination() }
                        }
                    }
                }
            }
            .sheet(isPresented: $model.showSourcePicker) {
                FolderDocumentPicker(
                    onPick: { url in
                        model.showSourcePicker = false
                        model.openSourceFolder(url)
                    },
                    onCancel: { model.showSourcePicker = false }
                )
                .ignoresSafeArea()
            }
            .sheet(isPresented: $model.showExportPicker) {
                FolderDocumentPicker(
                    onPick: { url in
                        model.showExportPicker = false
                        model.setExportFolder(url)
                    },
                    onCancel: { model.showExportPicker = false }
                )
                .ignoresSafeArea()
            }
            .task {
                await model.prepareDefaultExportIfNeeded()
            }
        }
        .preferredColorScheme(.dark)
    }
}

struct FolderEmptyView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(spacing: 24) {
            Spacer()
            Text("SnapSelect")
                .font(.system(size: 48, weight: .bold, design: .serif))
            Text("Open an SD or folder (e.g. DCIM). CR3 and JPEG only — MP4 is ignored.")
                .font(.body)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .padding(.horizontal, 40)
            Button {
                model.showSourcePicker = true
            } label: {
                Text("Open Folder")
                    .font(.headline)
                    .padding(.horizontal, 28)
                    .padding(.vertical, 14)
                    .background(Color.orange)
                    .foregroundStyle(.black)
                    .clipShape(RoundedRectangle(cornerRadius: 10))
            }
            .padding(.top, 8)

            SpikeStatusPanel()
                .padding(.top, 32)
            Spacer()
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(
            LinearGradient(
                colors: [Color(white: 0.08), Color(white: 0.14), Color(red: 0.12, green: 0.08, blue: 0.04)],
                startPoint: .topLeading,
                endPoint: .bottomTrailing
            )
            .ignoresSafeArea()
        )
    }
}

struct SourceUnavailableView: View {
    @EnvironmentObject private var model: AppModel
    let message: String

    var body: some View {
        VStack(spacing: 20) {
            Image(systemName: "sdcard.fill")
                .font(.system(size: 48))
                .foregroundStyle(.orange)
            Text("Card or folder unavailable")
                .font(.title2.bold())
            Text(message)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .padding(.horizontal)
            Text("PICK / REJECT stay in the app. Reconnect the SD, then choose the folder again.")
                .font(.footnote)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .padding(.horizontal, 32)
            if !(model.session?.photos.isEmpty ?? true) {
                Button("Browse Saved Session Offline") {
                    model.photos = model.session?.photos ?? model.photos
                    model.isSourceOnline = false
                    model.phase = .browsing
                }
                .buttonStyle(.bordered)
            }
            Button("Choose Folder Again") {
                model.reselectSource()
            }
            .buttonStyle(.borderedProminent)
            .tint(.orange)
            SpikeStatusPanel()
        }
        .padding()
    }
}

struct SpikeStatusPanel: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("Spike log")
                .font(.caption.weight(.semibold))
                .foregroundStyle(.secondary)
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 4) {
                    ForEach(Array(model.spikeLog.enumerated()), id: \.offset) { _, line in
                        Text(line)
                            .font(.system(.caption2, design: .monospaced))
                            .foregroundStyle(.secondary)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
            }
            .frame(maxHeight: 140)
        }
        .padding()
        .background(Color.white.opacity(0.06))
        .clipShape(RoundedRectangle(cornerRadius: 12))
        .padding(.horizontal)
    }
}
