import SwiftUI

struct SelectBadge: View {
    let state: SelectState
    var compact: Bool = false

    var body: some View {
        switch state {
        case .pick:
            label("PICK", foreground: .black, background: Color.orange)
        case .reject:
            label("REJECT", foreground: .white, background: Color.red.opacity(0.85))
        case .unset:
            EmptyView()
        }
    }

    private func label(_ text: String, foreground: Color, background: Color) -> some View {
        Text(text)
            .font(compact ? .caption2.bold() : .caption.bold())
            .padding(.horizontal, compact ? 6 : 8)
            .padding(.vertical, compact ? 3 : 4)
            .background(background)
            .foregroundStyle(foreground)
            .clipShape(RoundedRectangle(cornerRadius: 4))
    }
}

struct StateCountChip: View {
    let title: String
    let count: Int
    let selected: Bool
    let accent: Color
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 4) {
                Text(title)
                Text("\(count)")
                    .fontWeight(.semibold)
            }
            .font(.caption)
            .padding(.horizontal, 10)
            .padding(.vertical, 6)
            .background(selected ? accent.opacity(0.35) : Color.white.opacity(0.08))
            .foregroundStyle(selected ? accent : Color.secondary)
            .clipShape(RoundedRectangle(cornerRadius: 8))
            .overlay(
                RoundedRectangle(cornerRadius: 8)
                    .stroke(selected ? accent.opacity(0.8) : Color.clear, lineWidth: 1)
            )
        }
        .buttonStyle(.plain)
    }
}
