import SwiftUI

struct ViewerView: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss

    @State private var zoomScale: CGFloat = 1
    @State private var image: UIImage?
    @State private var showChrome = true
    @State private var rejectUndoVisible = false
    @State private var dragOffset: CGFloat = 0

    private var photos: [PhotoRecord] { model.viewerPhotos }
    private var index: Int { model.viewerIndex }
    private var photo: PhotoRecord? {
        guard photos.indices.contains(index) else { return nil }
        return photos[index]
    }

    var body: some View {
        GeometryReader { geo in
            ZStack {
                Color.black.ignoresSafeArea()

                if let photo {
                    photoStage(photo: photo, size: geo.size)
                } else {
                    Text("No photos")
                        .foregroundStyle(.secondary)
                }

                if showChrome {
                    chromeOverlay
                }
            }
        }
        .statusBarHidden(!showChrome)
        .task(id: photo?.id) {
            await loadCurrentImage()
        }
        .onChange(of: model.viewerIndex) { _, _ in
            zoomScale = 1
            dragOffset = 0
            image = nil
            Task { await loadCurrentImage() }
        }
        .onAppear {
            // Prefetch neighbors for snappy swipe.
            Task { await model.prefetchViewerNeighbors() }
        }
        .fullScreenCover(isPresented: $model.isComparePresented) {
            CompareView()
                .environmentObject(model)
        }
    }

    @ViewBuilder
    private func photoStage(photo: PhotoRecord, size: CGSize) -> some View {
        ZStack {
            if let image {
                ZoomableImageView(
                    image: image,
                    sharedZoom: zoomScale,
                    onZoomChange: { scale in
                        zoomScale = scale
                    }
                )
                .offset(x: dragOffset)
                .gesture(navigationDrag(size: size))
            } else {
                ProgressView()
                    .tint(.white)
            }
        }
        .contentShape(Rectangle())
        .onTapGesture(count: 2) {
            if let photo {
                model.togglePick(photo)
            }
        }
        .onTapGesture(count: 1) {
            withAnimation(.easeInOut(duration: 0.15)) {
                showChrome.toggle()
            }
        }
        .simultaneousGesture(
            DragGesture(minimumDistance: 40)
                .onEnded { value in
                    // Swipe down → REJECT (plan gesture contract)
                    guard zoomScale <= 1.05 else { return }
                    if value.translation.height > 120, abs(value.translation.width) < 80 {
                        if let photo {
                            model.setState(photo, .reject)
                            rejectUndoVisible = true
                            DispatchQueue.main.asyncAfter(deadline: .now() + 2.5) {
                                rejectUndoVisible = false
                            }
                        }
                    }
                }
        )
    }

    private func navigationDrag(size: CGSize) -> some Gesture {
        DragGesture(minimumDistance: 24)
            .onChanged { value in
                guard zoomScale <= 1.05 else { return }
                // Prefer horizontal for prev/next
                if abs(value.translation.width) > abs(value.translation.height) {
                    dragOffset = value.translation.width
                }
            }
            .onEnded { value in
                guard zoomScale <= 1.05 else {
                    dragOffset = 0
                    return
                }
                let threshold = size.width * 0.18
                withAnimation(.easeOut(duration: 0.18)) {
                    if value.translation.width < -threshold {
                        model.viewerGoNext()
                        dragOffset = 0
                    } else if value.translation.width > threshold {
                        model.viewerGoPrevious()
                        dragOffset = 0
                    } else {
                        dragOffset = 0
                    }
                }
            }
    }

    private var chromeOverlay: some View {
        VStack(spacing: 0) {
            topBar
            Spacer()
            if rejectUndoVisible, let photo {
                HStack {
                    Text("Marked REJECT")
                    Spacer()
                    Button("Undo") {
                        model.setState(photo, .unset)
                        rejectUndoVisible = false
                    }
                }
                .font(.footnote)
                .padding(.horizontal, 16)
                .padding(.vertical, 10)
                .background(Color.black.opacity(0.7))
            }
            actionBar
            filmstrip
        }
    }

    private var topBar: some View {
        HStack {
            Button {
                dismiss()
            } label: {
                Image(systemName: "xmark")
                    .font(.body.weight(.semibold))
                    .padding(10)
                    .background(Color.black.opacity(0.45))
                    .clipShape(Circle())
            }
            .foregroundStyle(.white)

            Spacer()

            if let photo {
                VStack(spacing: 2) {
                    Text(photo.fileName)
                        .font(.subheadline.weight(.semibold))
                        .lineLimit(1)
                    Text("\(index + 1) / \(photos.count)")
                        .font(.caption.monospacedDigit())
                        .foregroundStyle(.secondary)
                }
                .foregroundStyle(.white)
            }

            Spacer()

            Button {
                model.openCompareFromViewer()
            } label: {
                Text("Compare")
                    .font(.subheadline.weight(.semibold))
                    .padding(.horizontal, 12)
                    .padding(.vertical, 8)
                    .background(model.canOpenCompare ? Color.orange : Color.white.opacity(0.15))
                    .foregroundStyle(model.canOpenCompare ? .black : .white.opacity(0.4))
                    .clipShape(RoundedRectangle(cornerRadius: 8))
            }
            .disabled(!model.canOpenCompare)
        }
        .padding(.horizontal, 16)
        .padding(.top, 8)
        .padding(.bottom, 10)
        .background(
            LinearGradient(colors: [.black.opacity(0.65), .clear], startPoint: .top, endPoint: .bottom)
        )
    }

    private var actionBar: some View {
        HStack(spacing: 16) {
            Button {
                model.viewerGoPrevious()
            } label: {
                Image(systemName: "chevron.left.circle.fill")
                    .font(.title)
            }
            .disabled(index <= 0)

            if let photo {
                Button {
                    model.togglePick(photo)
                } label: {
                    Text(photo.state == .pick ? "Unpick" : "PICK")
                        .font(.headline)
                        .padding(.horizontal, 20)
                        .padding(.vertical, 12)
                        .background(photo.state == .pick ? Color.orange : Color.white.opacity(0.15))
                        .foregroundStyle(photo.state == .pick ? .black : .white)
                        .clipShape(RoundedRectangle(cornerRadius: 10))
                }

                Button {
                    model.setState(photo, photo.state == .reject ? .unset : .reject)
                } label: {
                    Text(photo.state == .reject ? "Undo Reject" : "REJECT")
                        .font(.subheadline.weight(.semibold))
                        .padding(.horizontal, 14)
                        .padding(.vertical, 12)
                        .background(Color.red.opacity(0.75))
                        .foregroundStyle(.white)
                        .clipShape(RoundedRectangle(cornerRadius: 10))
                }

                SelectBadge(state: photo.state)
            }

            Button {
                model.viewerGoNext()
            } label: {
                Image(systemName: "chevron.right.circle.fill")
                    .font(.title)
            }
            .disabled(index >= photos.count - 1)
        }
        .foregroundStyle(.white)
        .padding(.vertical, 10)
        .frame(maxWidth: .infinity)
        .background(Color.black.opacity(0.45))
    }

    private var filmstrip: some View {
        ScrollViewReader { proxy in
            ScrollView(.horizontal, showsIndicators: false) {
                LazyHStack(spacing: 6) {
                    ForEach(Array(photos.enumerated()), id: \.element.id) { i, item in
                        FilmstripCell(
                            photo: item,
                            selected: i == index
                        )
                        .id(item.id)
                        .onTapGesture {
                            model.viewerJump(to: i)
                        }
                    }
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 8)
            }
            .frame(height: 78)
            .background(Color.black.opacity(0.7))
            .onChange(of: model.viewerIndex) { _, newValue in
                guard photos.indices.contains(newValue) else { return }
                withAnimation(.easeInOut(duration: 0.2)) {
                    proxy.scrollTo(photos[newValue].id, anchor: .center)
                }
            }
            .onAppear {
                if photos.indices.contains(index) {
                    proxy.scrollTo(photos[index].id, anchor: .center)
                }
            }
        }
    }

    private func loadCurrentImage() async {
        guard let photo else {
            image = nil
            return
        }
        // Loupe-sized embedded preview — still not full RAW demosaic.
        image = await model.previewImage(for: photo, maxPixelSize: 1600)
        await model.prefetchViewerNeighbors()
    }
}

private struct FilmstripCell: View {
    @EnvironmentObject private var model: AppModel
    let photo: PhotoRecord
    let selected: Bool
    @State private var thumb: UIImage?

    var body: some View {
        ZStack(alignment: .bottomTrailing) {
            Group {
                if let thumb {
                    Image(uiImage: thumb)
                        .resizable()
                        .scaledToFill()
                } else {
                    Color.white.opacity(0.1)
                }
            }
            .frame(width: 56, height: 56)
            .clipped()

            SelectBadge(state: photo.state, compact: true)
                .scaleEffect(0.85)
                .padding(2)
        }
        .overlay(
            RoundedRectangle(cornerRadius: 4)
                .stroke(selected ? Color.orange : Color.clear, lineWidth: 2)
        )
        .clipShape(RoundedRectangle(cornerRadius: 4))
        .task(id: photo.id) {
            thumb = await model.thumbnail(for: photo, maxPixelSize: 160)
        }
    }
}
