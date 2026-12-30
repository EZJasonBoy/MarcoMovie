// Copyright (C) 2026 Pilipala. SPDX-License-Identifier: GPL-3.0-only
// Marco Movie iOS — Adaptive Liquid Glass (iOS 26+) & System Material Surface (iOS 14–25)

import UIKit

public enum MarcoGlassStyle: Equatable, Sendable {
    /// Standard translucent chrome surface for floating panels, bars, and sheets.
    case chrome
    /// Lightest airy glass surface for media overlays and subtle pills.
    case ultraThin
    /// Capsule-shaped translucent glass pill (auto-updates radius to height / 2).
    case capsule
}

/// Reusable translucent surface that renders genuine hardware-refractive `UIGlassEffect` on iOS 26+
/// and crisp system materials with a single subtle hairline edge on iOS 14–25.
public final class MarcoGlassSurfaceView: UIView {
    /// Deep obsidian smoked Liquid Glass tint (`rgba(0.05, 0.06, 0.09, 0.72)`) for iOS 26 `UIGlassEffect(style: .clear)`.
    public static let smokedTintColor = UIColor(red: 0.05, green: 0.06, blue: 0.09, alpha: 0.72)
    /// Smoked obsidian veil inside `contentView` on iOS 26 so white glyphs stay crisp even over `#F2F2F7` Light Mode canvas.
    public static let nativeGlassContentVeilColor = UIColor(red: 0.05, green: 0.06, blue: 0.09, alpha: 0.38)
    /// High-contrast obsidian backing fill paired with `.systemUltraThinMaterialDark` on iOS 14–25.
    public static let fallbackSmokedFillColor = UIColor(red: 0.05, green: 0.06, blue: 0.09, alpha: 0.68)
    /// Subtle 0.20 white hairline border for iOS 14–25 smoked glass overlays.
    public static let fallbackHairlineBorderColor = UIColor.white.withAlphaComponent(0.20)

    public private(set) var style: MarcoGlassStyle
    public let isInteractive: Bool

    public var cornerRadius: CGFloat {
        didSet {
            applyGeometry()
        }
    }

    private let effectView: UIVisualEffectView

    /// Add all foreground subviews to `contentView`.
    public var contentView: UIView {
        effectView.contentView
    }

    public init(
        style: MarcoGlassStyle = .chrome,
        cornerRadius: CGFloat = MarcoRadii.card,
        isInteractive: Bool = false
    ) {
        self.style = style
        self.cornerRadius = cornerRadius
        self.isInteractive = isInteractive
        self.effectView = UIVisualEffectView(effect: Self.makeEffect(for: style, isInteractive: isInteractive))
        super.init(frame: .zero)
        setup()
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    private static func usesNativeGlass26() -> Bool {
        #if compiler(>=6.2)
        if #available(iOS 26.0, *) {
            return !UIAccessibility.isReduceTransparencyEnabled
        }
        #endif
        return false
    }

    private static func makeEffect(for style: MarcoGlassStyle, isInteractive: Bool) -> UIVisualEffect {
        _ = style
        #if compiler(>=6.2)
        if #available(iOS 26.0, *), !UIAccessibility.isReduceTransparencyEnabled {
            let glass = UIGlassEffect(style: .clear)
            glass.tintColor = smokedTintColor
            glass.isInteractive = isInteractive
            return glass
        }
        #endif

        return UIBlurEffect(style: .systemUltraThinMaterialDark)
    }

    private func setup() {
        overrideUserInterfaceStyle = .dark
        backgroundColor = .clear
        isOpaque = false
        clipsToBounds = false

        effectView.overrideUserInterfaceStyle = .dark
        effectView.translatesAutoresizingMaskIntoConstraints = false
        addSubview(effectView)
        NSLayoutConstraint.activate([
            effectView.topAnchor.constraint(equalTo: topAnchor),
            effectView.leadingAnchor.constraint(equalTo: leadingAnchor),
            effectView.trailingAnchor.constraint(equalTo: trailingAnchor),
            effectView.bottomAnchor.constraint(equalTo: bottomAnchor),
        ])

        NotificationCenter.default.addObserver(
            self,
            selector: #selector(handleReduceTransparencyChanged),
            name: UIAccessibility.reduceTransparencyStatusDidChangeNotification,
            object: nil
        )

        applyGeometry()
        applyBorder()
    }

    deinit {
        NotificationCenter.default.removeObserver(self)
    }

    public func updateStyle(_ newStyle: MarcoGlassStyle) {
        guard style != newStyle else { return }
        style = newStyle
        effectView.effect = Self.makeEffect(for: newStyle, isInteractive: isInteractive)
        applyGeometry()
        applyBorder()
    }

    @objc private func handleReduceTransparencyChanged() {
        effectView.effect = Self.makeEffect(for: style, isInteractive: isInteractive)
        applyGeometry()
        applyBorder()
    }

    public override func layoutSubviews() {
        super.layoutSubviews()
        let resolvedRadius = (style == .capsule)
            ? min(bounds.width, bounds.height) * 0.5
            : cornerRadius
        if Self.usesNativeGlass26() {
            effectView.contentView.layer.cornerRadius = resolvedRadius
            effectView.contentView.layer.cornerCurve = .continuous
            effectView.contentView.clipsToBounds = true
        } else {
            effectView.layer.cornerRadius = resolvedRadius
            effectView.layer.cornerCurve = .continuous
            effectView.clipsToBounds = true
            effectView.contentView.layer.cornerRadius = resolvedRadius
            effectView.contentView.layer.cornerCurve = .continuous
            effectView.contentView.clipsToBounds = true
        }
    }

    public override func didMoveToWindow() {
        super.didMoveToWindow()
        if window != nil {
            applyBorder()
        }
    }

    public override func traitCollectionDidChange(_ previousTraitCollection: UITraitCollection?) {
        super.traitCollectionDidChange(previousTraitCollection)
        if previousTraitCollection?.userInterfaceStyle != traitCollection.userInterfaceStyle {
            applyBorder()
        }
    }

    private func applyGeometry() {
        let resolvedRadius = (style == .capsule)
            ? min(bounds.width, bounds.height) * 0.5
            : cornerRadius

        #if compiler(>=6.2)
        if #available(iOS 26.0, *), !UIAccessibility.isReduceTransparencyEnabled {
            if style == .capsule {
                effectView.cornerConfiguration = .capsule()
            } else {
                effectView.cornerConfiguration = .corners(
                    radius: .containerConcentric(minimum: max(cornerRadius, 8))
                )
            }
            effectView.clipsToBounds = true
            effectView.contentView.layer.cornerRadius = resolvedRadius
            effectView.contentView.layer.cornerCurve = .continuous
            effectView.contentView.clipsToBounds = true
            return
        }
        #endif

        effectView.layer.cornerRadius = resolvedRadius
        effectView.layer.cornerCurve = .continuous
        effectView.clipsToBounds = true
        effectView.contentView.layer.cornerRadius = resolvedRadius
        effectView.contentView.layer.cornerCurve = .continuous
        effectView.contentView.clipsToBounds = true
    }

    private func applyBorder() {
        // Native iOS 26 UIGlassEffect renders its own optical specular edge; pair with smoked veil so Light Mode never washes out.
        if Self.usesNativeGlass26() {
            effectView.backgroundColor = .clear
            if effectView.contentView.backgroundColor == nil || effectView.contentView.backgroundColor == .clear {
                effectView.contentView.backgroundColor = Self.nativeGlassContentVeilColor
            }
            effectView.layer.borderWidth = 0
            effectView.layer.borderColor = nil
            return
        }
        let scale = window?.screen.scale ?? UIScreen.main.scale
        effectView.backgroundColor = Self.fallbackSmokedFillColor
        if effectView.contentView.backgroundColor == Self.nativeGlassContentVeilColor {
            effectView.contentView.backgroundColor = .clear
        }
        effectView.layer.borderWidth = 1.0 / max(scale, 1.0)
        effectView.layer.borderColor = Self.fallbackHairlineBorderColor.cgColor
    }
}

/// Container that coordinates optical Liquid Glass merging across sibling glass controls on iOS 26+
/// (`UIGlassContainerEffect`) and acts as a clean transparent pass-through container on iOS 14–25.
public final class MarcoGlassContainerView: UIView {
    public var spacing: CGFloat {
        didSet {
            updateContainerSpacing()
        }
    }

    private let effectContainerView: UIVisualEffectView?
    private let fallbackContainerView = UIView()

    /// Place sibling `MarcoGlassSurfaceView` / `MarcoSecondaryGlassButton` views inside `contentView`.
    public var contentView: UIView {
        effectContainerView?.contentView ?? fallbackContainerView
    }

    public init(spacing: CGFloat = 10.0) {
        self.spacing = spacing
        #if compiler(>=6.2)
        if #available(iOS 26.0, *) {
            let effect = UIGlassContainerEffect()
            effect.spacing = spacing
            self.effectContainerView = UIVisualEffectView(effect: effect)
        } else {
            self.effectContainerView = nil
        }
        #else
        self.effectContainerView = nil
        #endif
        super.init(frame: .zero)
        setup()
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    private func setup() {
        backgroundColor = .clear
        isOpaque = false
        clipsToBounds = false

        let host: UIView = effectContainerView ?? fallbackContainerView
        host.translatesAutoresizingMaskIntoConstraints = false
        host.backgroundColor = .clear
        host.isOpaque = false
        host.clipsToBounds = false
        addSubview(host)
        NSLayoutConstraint.activate([
            host.topAnchor.constraint(equalTo: topAnchor),
            host.leadingAnchor.constraint(equalTo: leadingAnchor),
            host.trailingAnchor.constraint(equalTo: trailingAnchor),
            host.bottomAnchor.constraint(equalTo: bottomAnchor),
        ])
    }

    public override func hitTest(_ point: CGPoint, with event: UIEvent?) -> UIView? {
        guard !isHidden, alpha > 0.01, isUserInteractionEnabled else { return nil }
        guard let hit = super.hitTest(point, with: event) else { return nil }
        let host = contentView
        if hit === self || hit === host || !hit.isDescendant(of: host) {
            return nil
        }
        return hit
    }

    private func updateContainerSpacing() {
        #if compiler(>=6.2)
        if #available(iOS 26.0, *),
           let containerEffect = effectContainerView?.effect as? UIGlassContainerEffect {
            containerEffect.spacing = spacing
        }
        #endif
    }
}

// MARK: - Unified iOS 26/27 Liquid Glass Atmospheric Backdrop & Frosted Card Surface

/// Atmospheric warm obsidian-plum Liquid Glass canvas backdrop shared by Settings & Viewing Report
/// (adapting cleanly to pearl-lavender translucent canvas in Light Mode so WCAG AAA contrast holds).
public final class MarcoLiquidGlassBackdropView: UIView {
    private let baseGradientLayer = CAGradientLayer()
    private let topGlowLayer = CAGradientLayer()
    private let bottomGlowLayer = CAGradientLayer()
    private var lastAppliedIsDark: Bool?

    public override init(frame: CGRect) {
        super.init(frame: frame)
        isUserInteractionEnabled = false
        isOpaque = true

        baseGradientLayer.startPoint = CGPoint(x: 0.15, y: 0.0)
        baseGradientLayer.endPoint = CGPoint(x: 0.85, y: 1.0)
        baseGradientLayer.locations = [0.0, 0.48, 1.0]
        layer.addSublayer(baseGradientLayer)

        topGlowLayer.type = .radial
        topGlowLayer.startPoint = CGPoint(x: 0.50, y: 0.08)
        topGlowLayer.endPoint = CGPoint(x: 1.18, y: 0.62)
        topGlowLayer.locations = [0.0, 0.55, 1.0]
        layer.addSublayer(topGlowLayer)

        bottomGlowLayer.type = .radial
        bottomGlowLayer.startPoint = CGPoint(x: 0.72, y: 0.92)
        bottomGlowLayer.endPoint = CGPoint(x: 0.05, y: 0.36)
        bottomGlowLayer.locations = [0.0, 0.58, 1.0]
        layer.addSublayer(bottomGlowLayer)

        applyPalette(force: true)
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    public override func layoutSubviews() {
        super.layoutSubviews()
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        baseGradientLayer.frame = bounds
        topGlowLayer.frame = bounds
        bottomGlowLayer.frame = bounds
        CATransaction.commit()
    }

    public override func traitCollectionDidChange(_ previousTraitCollection: UITraitCollection?) {
        super.traitCollectionDidChange(previousTraitCollection)
        if previousTraitCollection?.userInterfaceStyle != traitCollection.userInterfaceStyle {
            applyPalette(force: false)
        }
    }

    private func applyPalette(force: Bool) {
        let isDark = traitCollection.userInterfaceStyle != .light
        guard force || lastAppliedIsDark != isDark else { return }
        lastAppliedIsDark = isDark

        CATransaction.begin()
        CATransaction.setDisableActions(true)
        if isDark {
            backgroundColor = UIColor(red: 0.090, green: 0.071, blue: 0.106, alpha: 1.0)
            baseGradientLayer.colors = [
                UIColor(red: 0.129, green: 0.094, blue: 0.145, alpha: 1.0).cgColor,
                UIColor(red: 0.086, green: 0.067, blue: 0.102, alpha: 1.0).cgColor,
                UIColor(red: 0.149, green: 0.094, blue: 0.137, alpha: 1.0).cgColor,
            ]
            topGlowLayer.colors = [
                UIColor(red: 0.325, green: 0.204, blue: 0.341, alpha: 0.34).cgColor,
                UIColor(red: 0.212, green: 0.133, blue: 0.235, alpha: 0.14).cgColor,
                UIColor.clear.cgColor,
            ]
            bottomGlowLayer.colors = [
                UIColor(red: 0.337, green: 0.165, blue: 0.235, alpha: 0.26).cgColor,
                UIColor(red: 0.196, green: 0.106, blue: 0.165, alpha: 0.10).cgColor,
                UIColor.clear.cgColor,
            ]
        } else {
            backgroundColor = UIColor(red: 0.949, green: 0.941, blue: 0.965, alpha: 1.0)
            baseGradientLayer.colors = [
                UIColor(red: 0.961, green: 0.953, blue: 0.976, alpha: 1.0).cgColor,
                UIColor(red: 0.937, green: 0.933, blue: 0.961, alpha: 1.0).cgColor,
                UIColor(red: 0.953, green: 0.937, blue: 0.957, alpha: 1.0).cgColor,
            ]
            topGlowLayer.colors = [
                UIColor(red: 0.690, green: 0.600, blue: 0.780, alpha: 0.18).cgColor,
                UIColor(red: 0.690, green: 0.600, blue: 0.780, alpha: 0.06).cgColor,
                UIColor.clear.cgColor,
            ]
            bottomGlowLayer.colors = [
                UIColor(red: 0.780, green: 0.580, blue: 0.680, alpha: 0.14).cgColor,
                UIColor.clear.cgColor,
                UIColor.clear.cgColor,
            ]
        }
        CATransaction.commit()
    }
}

/// Pure iOS 26/27 translucent frosted Liquid Glass module card with 24pt continuous corners,
/// optical `UIGlassEffect` / ultra-thin material blur, and a 1px specular rim border.
public final class MarcoLiquidGlassCardView: UIView {
    private let blurView: UIVisualEffectView
    private let tintVeilView = UIView()
    public var cornerRadius: CGFloat {
        didSet { applyCornerGeometry() }
    }

    public var contentView: UIView {
        blurView.contentView
    }

    public init(cornerRadius: CGFloat = 24) {
        self.cornerRadius = cornerRadius
        self.blurView = UIVisualEffectView(effect: nil)
        super.init(frame: .zero)
        setup()
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    private func setup() {
        backgroundColor = .clear
        isOpaque = false
        clipsToBounds = false

        blurView.translatesAutoresizingMaskIntoConstraints = false
        addSubview(blurView)

        tintVeilView.translatesAutoresizingMaskIntoConstraints = false
        tintVeilView.isUserInteractionEnabled = false
        blurView.contentView.addSubview(tintVeilView)

        NSLayoutConstraint.activate([
            blurView.topAnchor.constraint(equalTo: topAnchor),
            blurView.leadingAnchor.constraint(equalTo: leadingAnchor),
            blurView.trailingAnchor.constraint(equalTo: trailingAnchor),
            blurView.bottomAnchor.constraint(equalTo: bottomAnchor),

            tintVeilView.topAnchor.constraint(equalTo: blurView.contentView.topAnchor),
            tintVeilView.leadingAnchor.constraint(equalTo: blurView.contentView.leadingAnchor),
            tintVeilView.trailingAnchor.constraint(equalTo: blurView.contentView.trailingAnchor),
            tintVeilView.bottomAnchor.constraint(equalTo: blurView.contentView.bottomAnchor),
        ])

        applyCornerGeometry()
        refreshMaterialStyle()
    }

    public override func layoutSubviews() {
        super.layoutSubviews()
        blurView.contentView.sendSubviewToBack(tintVeilView)
    }

    public override func traitCollectionDidChange(_ previousTraitCollection: UITraitCollection?) {
        super.traitCollectionDidChange(previousTraitCollection)
        if previousTraitCollection?.userInterfaceStyle != traitCollection.userInterfaceStyle {
            refreshMaterialStyle()
        }
    }

    private func applyCornerGeometry() {
        #if compiler(>=6.2)
        if #available(iOS 26.0, *), !UIAccessibility.isReduceTransparencyEnabled {
            blurView.cornerConfiguration = .corners(
                radius: .containerConcentric(minimum: max(cornerRadius, 12))
            )
        }
        #endif
        blurView.layer.cornerRadius = cornerRadius
        blurView.layer.cornerCurve = .continuous
        blurView.clipsToBounds = true
        blurView.contentView.layer.cornerRadius = cornerRadius
        blurView.contentView.layer.cornerCurve = .continuous
        blurView.contentView.clipsToBounds = true
    }

    private func refreshMaterialStyle() {
        let isDark = traitCollection.userInterfaceStyle != .light
        let scale = max(window?.screen.scale ?? UIScreen.main.scale, 1.0)

        #if compiler(>=6.2)
        if #available(iOS 26.0, *), !UIAccessibility.isReduceTransparencyEnabled {
            let glass = UIGlassEffect(style: .clear)
            glass.tintColor = isDark
                ? UIColor(red: 0.24, green: 0.19, blue: 0.27, alpha: 0.34)
                : UIColor(white: 1.0, alpha: 0.72)
            blurView.effect = glass
            tintVeilView.backgroundColor = isDark
                ? UIColor.white.withAlphaComponent(0.035)
                : UIColor.white.withAlphaComponent(0.45)
            blurView.layer.borderWidth = 1.0 / scale
            blurView.layer.borderColor = (isDark
                ? UIColor.white.withAlphaComponent(0.15)
                : UIColor.black.withAlphaComponent(0.08)).cgColor
            return
        }
        #endif

        blurView.effect = UIBlurEffect(style: isDark ? .systemUltraThinMaterialDark : .systemThinMaterialLight)
        tintVeilView.backgroundColor = isDark
            ? UIColor(red: 0.27, green: 0.21, blue: 0.30, alpha: 0.28)
            : UIColor.white.withAlphaComponent(0.62)
        blurView.layer.borderWidth = 1.0 / scale
        blurView.layer.borderColor = (isDark
            ? UIColor.white.withAlphaComponent(0.15)
            : UIColor.black.withAlphaComponent(0.08)).cgColor
    }
}

