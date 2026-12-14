import SwiftUI

/// Export confirmation — destination memory, PICK count, copy progress, errors.
struct ExportSheetView: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                Section {
                    VStack(alignment: .leading, spacing: 8) {
                        Text("\(model.pickCount) PICK file(s)")
                            .font(.title2.bold())
                        Text("SD stays unchanged. SnapSelect copies originals (CR3/JPEG) into the folder below for Lightroom.")
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                    }
                    .padding(.vertical, 4)
                }

                Section("Export folder") {
                    Label {
                        VStack(alignment: .leading, spacing: 4) {
                            Text(model.useDefaultExportFolder ? "Default" : "Remembered")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                            Text(model.exportFolderDisplayName)
                                .font(.body.weight(.semibold))
                        }
                    } icon: {
                        Image(systemName: "folder.fill")
                            .foregroundStyle(.orange)
                    }

                    Button("Change Folder…") {
                        model.showExportPicker = true
                    }
                    Button("Use Default (\(DefaultExportFolder.displayPathHint))") {
                        Task { await model.useDefaultExportDestination() }
                    }
                }

                if !model.pickPhotos.isEmpty {
                    Section("PICK list") {
                        ForEach(model.pickPhotos.prefix(40)) { photo in
                            HStack {
                                Text(photo.fileName)
                                Spacer()
                                Text(photo.kind == .cr3 ? "CR3" : "JPG")
                                    .font(.caption2)
                                    .foregroundStyle(.secondary)
                            }
                        }
                        if model.pickPhotos.count > 40 {
                            Text("…and \(model.pickPhotos.count - 40) more")
                                .foregroundStyle(.secondary)
                        }
                    }
                }

                if let error = model.lastExportError {
                    Section("Error") {
                        Text(error)
                            .foregroundStyle(.red)
                    }
                }

                Section {
                    Button {
                        model.runExport()
                    } label: {
                        HStack {
                            Spacer()
                            if model.phase == .exporting {
                                ProgressView()
                                    .padding(.trailing, 8)
                                if let p = model.exportProgress {
                                    Text("Copying \(p.completed)/\(p.total)")
                                } else {
                                    Text("Preparing…")
                                }
                            } else {
                                Text("Copy \(model.pickCount) PICK Originals")
                                    .fontWeight(.semibold)
                            }
                            Spacer()
                        }
                    }
                    .disabled(model.pickCount == 0 || model.phase == .exporting || !model.isSourceOnline)
                    .tint(.orange)
                } footer: {
                    Text("After copy: Lightroom Mobile → Add Photos → Files → this folder.")
                }
            }
            .navigationTitle("Export")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Close") { dismiss() }
                        .disabled(model.phase == .exporting)
                }
            }
        }
        .presentationDetents([.medium, .large])
    }
}

/// Post-export Lightroom handoff guidance (plan lightroom-handoff).
struct LightroomHandoffView: View {
    @EnvironmentObject private var model: AppModel
    let copied: Int
    let pathHint: String

    var body: some View {
        ZStack {
            Color.black.opacity(0.6).ignoresSafeArea()

            VStack(alignment: .leading, spacing: 0) {
                VStack(alignment: .leading, spacing: 12) {
                    Text("Export complete")
                        .font(.title2.bold())
                    Text("Copied \(copied) PICK original(s)")
                        .font(.headline)
                        .foregroundStyle(.orange)
                    Text(pathHint)
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .textSelection(.enabled)

                    Divider().padding(.vertical, 4)

                    Text("Bring them into Lightroom Mobile")
                        .font(.subheadline.weight(.semibold))

                    VStack(alignment: .leading, spacing: 10) {
                        handoffStep(number: 1, text: "Open Lightroom Mobile")
                        handoffStep(number: 2, text: "Tap Add Photos")
                        handoffStep(number: 3, text: "Choose Files (not Camera Roll)")
                        handoffStep(number: 4, text: "Open the folder above and import")
                    }
                    .padding(.top, 4)

                    Text("SD card was not modified. Share sheet is not used for bulk PICK.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .padding(.top, 8)
                }
                .padding(24)

                HStack(spacing: 12) {
                    Button("Export Again") {
                        model.dismissExportDone()
                        model.openExportSheet()
                    }
                    .buttonStyle(.bordered)

                    Button("Done") {
                        model.dismissExportDone()
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(.orange)
                }
                .padding(.horizontal, 24)
                .padding(.bottom, 24)
            }
            .frame(maxWidth: 480)
            .background(Color(white: 0.12))
            .clipShape(RoundedRectangle(cornerRadius: 16))
            .padding(24)
        }
    }

    private func handoffStep(number: Int, text: String) -> some View {
        HStack(alignment: .top, spacing: 12) {
            Text("\(number)")
                .font(.caption.bold())
                .frame(width: 22, height: 22)
                .background(Color.orange)
                .foregroundStyle(.black)
                .clipShape(Circle())
            Text(text)
                .font(.body)
                .foregroundStyle(.primary)
        }
    }
}
