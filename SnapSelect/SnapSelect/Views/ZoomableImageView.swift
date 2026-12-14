import SwiftUI
import UIKit

/// UIScrollView-backed pinch zoom + pan. While zoomed, scrolling pans (nav swipe should be off).
struct ZoomableImageView: UIViewRepresentable {
    let image: UIImage?
    var minZoom: CGFloat = 1
    var maxZoom: CGFloat = 6
    var onZoomChange: ((CGFloat) -> Void)?

    func makeCoordinator() -> Coordinator {
        Coordinator(onZoomChange: onZoomChange)
    }

    func makeUIView(context: Context) -> UIScrollView {
        let scroll = UIScrollView()
        scroll.delegate = context.coordinator
        scroll.minimumZoomScale = minZoom
        scroll.maximumZoomScale = maxZoom
        scroll.showsHorizontalScrollIndicator = false
        scroll.showsVerticalScrollIndicator = false
        scroll.backgroundColor = .black
        scroll.contentInsetAdjustmentBehavior = .never
        scroll.bouncesZoom = true

        let imageView = UIImageView()
        imageView.contentMode = .scaleAspectFit
        imageView.isUserInteractionEnabled = true
        imageView.tag = 100
        scroll.addSubview(imageView)
        context.coordinator.imageView = imageView
        context.coordinator.scrollView = scroll

        let doubleTap = UITapGestureRecognizer(target: context.coordinator, action: #selector(Coordinator.handleDoubleTap(_:)))
        doubleTap.numberOfTapsRequired = 2
        scroll.addGestureRecognizer(doubleTap)
        context.coordinator.doubleTap = doubleTap

        return scroll
    }

    func updateUIView(_ scroll: UIScrollView, context: Context) {
        context.coordinator.onZoomChange = onZoomChange
        guard let imageView = context.coordinator.imageView else { return }

        if imageView.image !== image {
            imageView.image = image
            scroll.setZoomScale(minZoom, animated: false)
            context.coordinator.layoutImage()
            onZoomChange?(scroll.zoomScale)
        } else {
            context.coordinator.layoutImage()
        }
    }

    final class Coordinator: NSObject, UIScrollViewDelegate {
        var imageView: UIImageView?
        weak var scrollView: UIScrollView?
        var onZoomChange: ((CGFloat) -> Void)?
        var doubleTap: UITapGestureRecognizer?

        init(onZoomChange: ((CGFloat) -> Void)?) {
            self.onZoomChange = onZoomChange
        }

        func viewForZooming(in scrollView: UIScrollView) -> UIView? {
            imageView
        }

        func scrollViewDidZoom(_ scrollView: UIScrollView) {
            centerImage()
            onZoomChange?(scrollView.zoomScale)
        }

        func layoutImage() {
            guard let scrollView, let imageView, let image = imageView.image else { return }
            let boundsSize = scrollView.bounds.size
            guard boundsSize.width > 0, boundsSize.height > 0 else { return }

            let imageSize = image.size
            let widthScale = boundsSize.width / imageSize.width
            let heightScale = boundsSize.height / imageSize.height
            let fitScale = min(widthScale, heightScale)

            imageView.frame = CGRect(
                x: 0,
                y: 0,
                width: imageSize.width * fitScale,
                height: imageSize.height * fitScale
            )
            scrollView.contentSize = imageView.frame.size
            // Keep pinch relative to fitted size as 1x.
            scrollView.minimumZoomScale = 1
            scrollView.maximumZoomScale = max(6, 1)
            centerImage()
        }

        func centerImage() {
            guard let scrollView, let imageView else { return }
            let boundsSize = scrollView.bounds.size
            var frame = imageView.frame
            if frame.size.width < boundsSize.width {
                frame.origin.x = (boundsSize.width - frame.size.width) / 2
            } else {
                frame.origin.x = 0
            }
            if frame.size.height < boundsSize.height {
                frame.origin.y = (boundsSize.height - frame.size.height) / 2
            } else {
                frame.origin.y = 0
            }
            imageView.frame = frame
        }

        @objc func handleDoubleTap(_ gesture: UITapGestureRecognizer) {
            guard let scrollView else { return }
            if scrollView.zoomScale > scrollView.minimumZoomScale + 0.01 {
                scrollView.setZoomScale(scrollView.minimumZoomScale, animated: true)
            } else {
                let point = gesture.location(in: imageView)
                let target: CGFloat = 2.5
                let size = scrollView.bounds.size
                let w = size.width / target
                let h = size.height / target
                let rect = CGRect(x: point.x - w / 2, y: point.y - h / 2, width: w, height: h)
                scrollView.zoom(to: rect, animated: true)
            }
        }
    }
}
