import SwiftUI

/// Side-by-side compare with synced pinch zoom. Gesture comfort over chrome density.
struct CompareView: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss

    @State private var sharedZoom: CGFloat = 1
    @State private var leftImage: UIImage?
    @State private var rightImage: UIImage?

    private var left: PhotoRecord? { model.compareLeftPhoto }
    private var right: PhotoRecord? { model.compareRightPhoto }

    var body: some View {
        VStack(spacing: 0) {
            topBar
            GeometryReader { geo in
                let landscape = geo.size.width >= geo.size.height
                let stack = landscape
                    ? AnyLayout(HStackLayout(spacing: 2))
                    : AnyLayout(VStackLayout(spacing: 2))

                stack {
                    panel(
                        photo: left,
                        image: leftImage,
                        sideLabel: "A",
                        width: landscape ? geo.size.width / 2 - 1 : geo.size.width,
                        height: landscape ? geo.size.height : geo.size.height / 2 - 1
                    )
                    panel(
                        photo: right,
                        image: rightImage,
                        sideLabel: "B",
                        width: landscape ? geo.size.width / 2 - 1 : geo.size.width,
                        height: landscape ? geo.size.height : geo.size.height / 2 - 1
                    )
                }
            }
            bottomBar
        }
        .background(Color.black.ignoresSafeArea())
        .task(id: "\(left?.id ?? "")-\(right?.id ?? "")") {
            sharedZoom = 1
            async let l = load(left)
            async let r = load(right)
            leftImage = await l
            rightImage = await r
        }
    }

    private var topBar: some View {
        HStack {
            Button {
                dismiss()
            } label: {
                Label("Close", systemImage: "xmark")
                    .labelStyle(.iconOnly)
                    .padding(10)
                    .background(Color.white.opacity(0.12))
                    .clipShape(Circle())
            }

            Spacer()

            VStack(spacing: 2) {
                Text("Compare")
                    .font(.headline)
                Text("Synced zoom · tap PICK on either side")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
            }
            .foregroundStyle(.white)

            Spacer()

            Button {
                sharedZoom = 1
            } label: {
                Text("Reset zoom")
                    .font(.caption.weight(.semibold))
                    .padding(.horizontal, 10)
                    .padding(.vertical, 8)
                    .background(Color.white.opacity(0.12))
                    .clipShape(RoundedRectangle(cornerRadius: 8))
            }
        }
        .foregroundStyle(.white)
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
        .background(Color.black.opacity(0.85))
    }

    private var bottomBar: some View {
        HStack(spacing: 16) {
            Button {
                model.compareShiftNeighbor(towardNext: false)
            } label: {
                Image(systemName: "chevron.left")
                    .padding(12)
                    .background(Color.white.opacity(0.12))
                    .clipShape(Circle())
            }
            .disabled(!model.canCompareShift(towardNext: false))

            Text("Neighbor")
                .font(.caption)
                .foregroundStyle(.secondary)

            Button {
                model.compareShiftNeighbor(towardNext: true)
            } label: {
                Image(systemName: "chevron.right")
                    .padding(12)
                    .background(Color.white.opacity(0.12))
                    .clipShape(Circle())
            }
            .disabled(!model.canCompareShift(towardNext: true))

            Spacer()

            if let left {
                pickButton(for: left, title: "A PICK")
            }
            if let right {
                pickButton(for: right, title: "B PICK")
            }
        }
        .foregroundStyle(.white)
        .padding(.horizontal, 16)
        .padding(.vertical, 12)
        .background(Color.black.opacity(0.9))
    }

    private func pickButton(for photo: PhotoRecord, title: String) -> some View {
        let isPick = resolvedState(photo) == .pick
        return Button {
            model.togglePick(photo)
        } label: {
            Text(isPick ? "\(title) ✓" : title)
                .font(.subheadline.weight(.bold))
                .padding(.horizontal, 14)
                .padding(.vertical, 10)
                .background(isPick ? Color.orange : Color.white.opacity(0.14))
                .foregroundStyle(isPick ? .black : .white)
                .clipShape(RoundedRectangle(cornerRadius: 10))
        }
    }

    private func panel(
        photo: PhotoRecord?,
        image: UIImage?,
        sideLabel: String,
        width: CGFloat,
        height: CGFloat
    ) -> some View {
        ZStack(alignment: .topLeading) {
            if let image {
                ZoomableImageView(
                    image: image,
                    sharedZoom: sharedZoom,
                    allowsDoubleTapZoom: true,
                    onZoomChange: { scale in
                        sharedZoom = scale
                    }
                )
            } else if photo != nil {
                ProgressView().tint(.white)
            } else {
                Text("No photo")
                    .foregroundStyle(.secondary)
            }

            if let photo {
                HStack(spacing: 8) {
                    Text(sideLabel)
                        .font(.caption.bold())
                        .padding(.horizontal, 6)
                        .padding(.vertical, 3)
                        .background(Color.white.opacity(0.2))
                        .clipShape(RoundedRectangle(cornerRadius: 4))
                    Text(photo.fileName)
                        .font(.caption)
                        .lineLimit(1)
                    Spacer()
                    SelectBadge(state: resolvedState(photo), compact: true)
                    Button {
                        model.togglePick(photo)
                    } label: {
                        Text(resolvedState(photo) == .pick ? "Unpick" : "PICK")
                            .font(.caption.bold())
                            .padding(.horizontal, 8)
                            .padding(.vertical, 5)
                            .background(resolvedState(photo) == .pick ? Color.orange : Color.white.opacity(0.18))
                            .foregroundStyle(resolvedState(photo) == .pick ? .black : .white)
                            .clipShape(RoundedRectangle(cornerRadius: 6))
                    }
                }
                .foregroundStyle(.white)
                .padding(10)
                .background(
                    LinearGradient(colors: [.black.opacity(0.55), .clear], startPoint: .top, endPoint: .bottom)
                )
            }
        }
        .frame(width: width, height: height)
        .clipped()
        .background(Color(white: 0.05))
    }

    private func resolvedState(_ photo: PhotoRecord) -> SelectState {
        model.photos.first(where: { $0.id == photo.id })?.state ?? photo.state
    }

    private func load(_ photo: PhotoRecord?) async -> UIImage? {
        guard let photo else { return nil }
        return await model.previewImage(for: photo, maxPixelSize: 1600)
    }
}
