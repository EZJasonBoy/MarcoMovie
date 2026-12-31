// Copyright (C) 2026 Pilipala. SPDX-License-Identifier: GPL-3.0-only

import MarcoIOSCore
import SceneKit
import simd
import UIKit

/// One stage per visible companion. The still pose renders on demand, without an idle loop.
final class MarcoMascotView: UIView {
    private let stage = SCNView(frame: .zero)
    private let ground = CAGradientLayer()
    private let camera = SCNCamera()
    private var puppet: MonsterPuppet?
    private var displayLink: CADisplayLink?
    private var startedAt: CFTimeInterval = 0
    private var gesture: MonsterPuppet.Gesture?

    override init(frame: CGRect) {
        super.init(frame: frame)
        isOpaque = false
        backgroundColor = .clear
        ground.type = .radial
        ground.colors = [UIColor.black.withAlphaComponent(0.23).cgColor, UIColor.clear.cgColor]
        ground.startPoint = CGPoint(x: 0.5, y: 0.5)
        ground.endPoint = CGPoint(x: 1, y: 1)
        layer.addSublayer(ground)

        stage.isOpaque = false
        stage.backgroundColor = .clear
        stage.isUserInteractionEnabled = false
        stage.antialiasingMode = .multisampling2X
        stage.rendersContinuously = false
        addSubview(stage)

        let scene = SCNScene()
        scene.background.contents = UIColor.clear
        let lens = SCNNode()
        camera.projectionDirection = .vertical
        camera.zNear = 1
        camera.zFar = 20
        lens.camera = camera
        lens.position = SCNVector3(0, 2.20, 9.25)
        lens.eulerAngles.x = -0.06
        scene.rootNode.addChildNode(lens)
        stage.scene = scene
        stage.pointOfView = lens

        func illuminate(_ type: SCNLight.LightType, _ color: UIColor, _ at: SCNVector3) {
            let node = SCNNode()
            let light = SCNLight()
            light.type = type
            light.color = color
            node.light = light
            node.position = at
            scene.rootNode.addChildNode(node)
        }
        illuminate(.ambient, UIColor(white: 0.48, alpha: 1), SCNVector3Zero)
        illuminate(.omni, UIColor(red: 0.82, green: 0.77, blue: 0.72, alpha: 1), SCNVector3(-4, 6, 5))
        illuminate(.omni, UIColor(red: 0.59, green: 0.69, blue: 0.98, alpha: 1), SCNVector3(4, 4, -3))

        addGestureRecognizer(UITapGestureRecognizer(target: self, action: #selector(react)))
        isAccessibilityElement = true
        accessibilityTraits = .button
        accessibilityHint = "轻点两下和伙伴互动"
        for name in [UIApplication.willResignActiveNotification, UIAccessibility.reduceMotionStatusDidChangeNotification] {
            NotificationCenter.default.addObserver(self, selector: #selector(stopMotion(_:)), name: name, object: nil)
        }
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError() }

    override func layoutSubviews() {
        super.layoutSubviews()
        stage.frame = bounds
        guard bounds.width > 0, bounds.height > 0 else { return }
        // The whole figure (including ears during a leap) must fit both portrait and square stages.
        let height = max(3.80, 3.28 * bounds.height / bounds.width)
        camera.fieldOfView = 2 * atan(height / 18.5) * 180 / .pi
        let unit = bounds.height / height
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        ground.bounds = CGRect(x: 0, y: 0, width: 1.95 * unit, height: 0.37 * unit)
        ground.position = CGPoint(x: bounds.midX, y: bounds.midY + 1.62 * unit)
        CATransaction.commit()
        stage.setNeedsDisplay()
    }

    override func didMoveToWindow() {
        super.didMoveToWindow()
        if window == nil { rest() }
        else { stage.setNeedsDisplay() }
    }

    func configure(index: Int) {
        let number = min(max(index, 1), UserProfile.presetAvatarIds.count)
        guard puppet?.index != number else { return }
        rest()
        puppet?.root.removeFromParentNode()
        let model = MonsterPuppet(number)
        stage.scene?.rootNode.addChildNode(model.root)
        puppet = model
        accessibilityLabel = UserProfile.presetAvatarDisplayName(for: UserProfile.presetAvatarIds[number - 1])
        stage.setNeedsDisplay()
    }

    override func accessibilityActivate() -> Bool {
        react()
        return true
    }

    @objc func react() {
        guard window != nil, puppet != nil, displayLink == nil,
              UIApplication.shared.applicationState == .active else { return }
        if UIAccessibility.isReduceMotionEnabled {
            gesture = .wink
        } else {
            gesture = MonsterPuppet.Gesture.allCases.filter { $0 != .wink && $0 != gesture }.randomElement()
        }
        startedAt = CACurrentMediaTime()
        let link = CADisplayLink(target: self, selector: #selector(animatePose(_:)))
        link.preferredFramesPerSecond = ProcessInfo.processInfo.isLowPowerModeEnabled ? 30 : 60
        displayLink = link
        stage.preferredFramesPerSecond = link.preferredFramesPerSecond
        link.add(to: .main, forMode: .common)
        stage.isPlaying = true
    }

    @objc private func animatePose(_ link: CADisplayLink) {
        guard let gesture, let window, !isHidden, window.bounds.intersects(convert(bounds, to: window)) else {
            rest()
            return
        }
        let elapsed = CACurrentMediaTime() - startedAt
        let progress = Float(elapsed / gesture.duration)
        if progress >= 1 {
            rest()
        } else {
            puppet?.pose(gesture, progress)
        }
    }

    @objc private func stopMotion(_ notification: Notification) { rest() }

    private func rest() {
        displayLink?.invalidate()
        displayLink = nil
        stage.isPlaying = false
        puppet?.pose(.wink, 0)
        stage.setNeedsDisplay()
    }
}

@MainActor
private final class MonsterPuppet {
    enum Gesture: CaseIterable {
        case wave, jump, twirl, peek, dance, wink

        var duration: Double {
            switch self {
            case .jump: return 0.68
            case .twirl: return 0.84
            case .wink: return 0.32
            default: return 1.05
            }
        }
    }

    let index: Int
    let root = SCNNode()
    private let head = SCNNode()
    private let left = SCNNode()
    private let right = SCNNode()
    private var eyes: [SCNNode] = []
    private var wings: [SCNNode] = []
    private let fur: Int
    private let accent: Int
    private let ink = 0x17172B
    private let ivory = 0xFFFBF1
    private let silver = 0xBEC6D9

    init(_ index: Int) {
        self.index = index
        let palette = [
            (0x4B4850, 0xBCED3B), (0x62D8C3, 0xF82E85), (0x4297E4, 0x99E1FF),
            (0xF65C56, 0xFFCD32), (0xAB7DDD, 0xF4CCFF), (0xF1F3FF, 0xFD855B),
            (0x4EC38E, 0xFE679A), (0x4D4873, 0x46E4FF)
        ][index - 1]
        fur = palette.0
        accent = palette.1
        root.addChildNode(head)
        root.addChildNode(left)
        root.addChildNode(right)
        left.position = SCNVector3(-0.40, 0.96, 0)
        right.position = SCNVector3(0.40, 0.96, 0)
        makeBody()
        makeHead()
        pose(.wink, 0)
    }

    // Absolute joint transforms return to the same pose, even after an interrupted turn or a background hop.
    func pose(_ gesture: Gesture, _ t: Float) {
        let phase = Float.pi * t
        let energy = sin(phase)
        let beat = sin(phase * 4) * energy
        var lift: Float = 0
        var lean: Float = 0
        var turn: Float = 0
        var tilt: Float = 0
        var reach: Float = 0
        var wave: Float = 0
        var squish: Float = 0
        var wink: Float = 0
        switch gesture {
        case .wave:
            wave = 2.2 * min(1, 2 * energy) + 0.35 * beat
            tilt = 0.16 * energy
            wink = max(0, 1 - abs(t - 0.5) * 9)
        case .jump:
            let flight = max(0, 1 - powf((t - 0.51) / 0.33, 2))
            lift = flight * 0.24
            squish = 0.08 * max(0, -cos(phase * 4)) * (1 - flight)
            reach = 1.15 * flight
            tilt = -0.12 * energy
        case .twirl:
            turn = 2 * .pi * t * t * (3 - 2 * t)
            reach = 1.08 * energy
            lift = 0.09 * energy
        case .peek:
            lean = 0.13 * energy
            tilt = 0.22 * energy
            wave = 0.68 * energy
            wink = min(1, max(0, 1.4 - abs(t - 0.50) * 6))
        case .dance:
            lean = beat * 0.105
            tilt = -beat * 0.26
            turn = 0.26 * beat
            reach = 0.62 * energy
            wave = 0.53 * beat
            lift = 0.07 * abs(beat)
        case .wink:
            wink = energy
        }
        root.position.y = lift + (index == 6 ? 0.03 : 0)
        root.eulerAngles = SCNVector3(0, -0.20 + turn, lean)
        root.scale = SCNVector3(1 + squish / 2, 1 - squish, 1 + squish / 2)
        head.position = SCNVector3(0, 1.82, 0.035)
        head.eulerAngles = SCNVector3(-0.045, 0.07, -0.045 + tilt)
        left.eulerAngles = SCNVector3(-0.22, 0, -0.32 - reach)
        right.eulerAngles = SCNVector3(-0.22, 0, 0.38 + reach + wave)
        eyes.last?.scale.y = 1 - 0.89 * wink
        for (offset, wing) in wings.enumerated() {
            wing.eulerAngles.y = (offset == 0 ? 1 : -1) * (0.30 + abs(beat) * 0.62)
        }
    }

    // MARK: - Sculpting tools

    @discardableResult
    private func add(_ mesh: SCNGeometry, to parent: SCNNode, at p: SCNVector3, _ color: Int) -> SCNNode {
        let surface = SCNMaterial()
        surface.lightingModel = .blinn
        surface.diffuse.contents = UIColor(
            red: CGFloat(color >> 16 & 255) / 255,
            green: CGFloat(color >> 8 & 255) / 255,
            blue: CGFloat(color & 255) / 255,
            alpha: 1
        )
        surface.locksAmbientWithDiffuse = true
        surface.specular.contents = UIColor(white: color == silver ? 0.78 : 0.15, alpha: 1)
        surface.shininess = color == silver ? 0.55 : 0.35
        mesh.firstMaterial = surface
        let piece = SCNNode(geometry: mesh)
        piece.position = p
        parent.addChildNode(piece)
        return piece
    }

    @discardableResult
    private func oval(_ parent: SCNNode, _ color: Int, _ x: Float, _ y: Float, _ z: Float,
                      _ rx: Float, _ ry: Float, _ rz: Float, roll: Float = 0) -> SCNNode {
        let globe = SCNSphere(radius: 1)
        globe.segmentCount = rx > 0.4 ? 40 : 20
        let piece = add(globe, to: parent, at: SCNVector3(x, y, z), color)
        piece.scale = SCNVector3(rx, ry, rz)
        piece.eulerAngles.z = roll
        return piece
    }

    private func hoop(_ parent: SCNNode, _ color: Int, _ x: Float, _ y: Float, _ z: Float,
                      _ radius: CGFloat, _ width: CGFloat) {
        let ring = SCNTorus(ringRadius: radius, pipeRadius: width)
        ring.ringSegmentCount = 30
        ring.pipeSegmentCount = 8
        let piece = add(ring, to: parent, at: SCNVector3(x, y, z), color)
        piece.eulerAngles.x = .pi / 2
    }

    /// Swept curved tips for the silhouette. Each ring is offset toward the tip with a quadratic bend.
    private func tuft(_ parent: SCNNode, _ color: Int, _ x: Float, _ y: Float, _ z: Float,
                      _ rx: Float, _ height: Float, _ rz: Float, _ bend: Float = 0, roll: Float = 0) {
        let rings: [(Float, Float)] = [(0, 0.82), (0.21, 1), (0.45, 0.9), (0.74, 0.54), (0.96, 0.14), (1, 0.001)]
        var vertices: [SCNVector3] = []
        var normals: [SCNVector3] = []
        var triangles: [Int32] = []
        let segments = 16
        for (i, pair) in rings.enumerated() {
            let (v, scale) = pair
            let before = rings[max(i - 1, 0)]
            let after = rings[min(i + 1, rings.count - 1)]
            let slope = (after.1 - before.1) / (after.0 - before.0)
            for j in 0..<segments {
                let a = Float(j) * (.pi * 2 / Float(segments))
                let u = cos(a)
                let w = sin(a)
                vertices.append(SCNVector3(rx * u * scale + bend * v * v, height * v, rz * w * scale))
                let ny = -(slope + 2 * v * bend * u / rx) / height
                let n = simd_normalize(SIMD3<Float>(u / rx, ny, w / rz))
                normals.append(SCNVector3(n.x, n.y, n.z))
                if i > 0 {
                    let p = Int32((i - 1) * segments + j)
                    let q = Int32((i - 1) * segments + (j + 1) % segments)
                    let step = Int32(segments)
                    triangles.append(contentsOf: [p, p + step, q, q, p + step, q + step])
                }
            }
        }
        let mesh = SCNGeometry(
            sources: [SCNGeometrySource(vertices: vertices), SCNGeometrySource(normals: normals)],
            elements: [SCNGeometryElement(indices: triangles, primitiveType: .triangles)]
        )
        let piece = add(mesh, to: parent, at: SCNVector3(x, y, z), color)
        piece.geometry?.firstMaterial?.isDoubleSided = true
        piece.eulerAngles.z = roll
    }

    private func badge(_ parent: SCNNode, _ color: Int, _ x: Float, _ y: Float, _ z: Float,
                       _ outline: [(Float, Float)], bevel: CGFloat = 0.008) {
        let path = UIBezierPath()
        for (i, pair) in outline.enumerated() {
            let point = CGPoint(x: CGFloat(pair.0), y: CGFloat(pair.1))
            if i == 0 { path.move(to: point) }
            else { path.addLine(to: point) }
        }
        path.close()
        let shape = SCNShape(path: path, extrusionDepth: 0.035)
        shape.chamferRadius = bevel
        add(shape, to: parent, at: SCNVector3(x, y, z), color)
    }

    private func star(_ parent: SCNNode, _ color: Int, _ x: Float, _ y: Float, _ z: Float, _ radius: Float) {
        var outline: [(Float, Float)] = []
        for i in 0..<10 {
            let a = Float(i) * .pi / 5
            let r = i.isMultiple(of: 2) ? radius : radius * 0.59
            outline.append((sin(a) * r, cos(a) * r))
        }
        badge(parent, color, x, y, z, outline)
    }

    // MARK: - Body, joints and costume

    private func makeBody() {
        let jacket = index == 1 || index == 7
        let belly = [0x686875, 0xADF3DC, 0x89C6FB, 0xFF9680, 0xD9AEF6, ivory, 0xF3DEC1, 0x746493][index - 1]
        oval(root, jacket ? ink : fur, 0, 0.79, 0, 0.49, 0.59, 0.40)
        oval(root, belly, 0, 0.74, 0.16, jacket ? 0.21 : 0.35, 0.41, 0.26)
        if [1, 2, 5, 8].contains(index) {
            oval(root, index == 2 ? 0x426475 : ink, 0, 1.08, 0, 0.49, 0.12, 0.43)
            for i in -2...2 {
                let angle = Float(i) * 0.43
                oval(root, silver, 0.46 * sin(angle), 1.06, 0.41 * cos(angle), 0.044, 0.043, 0.047)
            }
        }
        if index == 6 {
            // A floating hem and two mittens, following the original ghost silhouette.
            for i in -2...2 {
                oval(root, fur, Float(i) * 0.207, 0.40, 0, 0.17, 0.23, 0.265)
            }
        }
        for side: Float in [-1, 1] {
            let arm = side < 0 ? left : right
            oval(arm, jacket ? ink : fur, 0, -0.15, 0, 0.158, 0.28, 0.16)
            oval(arm, fur, 0, -0.387, 0.067, 0.152, 0.176, 0.16)
            oval(arm, fur, -0.082 * side, -0.33, 0.17, 0.073, 0.098, 0.081)
            if index != 6 {
                oval(root, jacket ? ink : fur, 0.227 * side, 0.34, 0, 0.184, 0.261, 0.19)
                oval(root, jacket ? 0x383849 : fur, 0.253 * side, 0.154, 0.092, 0.226, 0.157, 0.30)
                if jacket {
                    oval(root, 0x71717C, 0.253 * side, 0.060, 0.1, 0.229, 0.068, 0.30)
                    oval(root, 0x373645, 0.215 * side, 0.81, 0.34, 0.10, 0.247, 0.047, roll: -0.40 * side)
                    oval(root, silver, 0.212 * side, 0.82, 0.39, 0.036, 0.036, 0.036)
                }
            }
            if index == 8 {
                let wing = SCNNode()
                wings.append(wing)
                wing.position = SCNVector3(side * 0.31, 0.85, -0.21)
                root.addChildNode(wing)
                let wingPath: [(Float, Float)] = [
                    (0, 0.12), (0.51, 0.41), (0.91, 0.54), (0.85, 0.22), (0.94, -0.10),
                    (0.71, -0.04), (0.54, -0.16), (0.49, -0.32), (0.32, -0.20), (0, -0.28)
                ]
                badge(wing, 0x635989, 0, 0, 0, wingPath.map { ($0.0 * side, $0.1) })
                oval(wing, fur, 0.52 * side, 0.29, 0.035, 0.42, 0.048, 0.05, roll: 0.44 * side)
            }
        }
    }

    // MARK: - Faces

    private func makeHead() {
        oval(head, fur, 0, 0, 0, 0.855, 0.753, 0.703)
        let cat = [1, 4, 5].contains(index)
        if cat || index == 8 {
            let tall = index == 8
            for side: Float in [-1, 1] {
                let inner = [0x866F79, 0, 0, 0xAD3747, 0x67418F, 0, 0, 0x996F9A][index - 1]
                let rise: Float = tall ? 0.93 : 0.74
                let bend: Float = side * (tall ? 0.43 : 0.29)
                tuft(head, fur, 0.56 * side, 0.28, 0, 0.296, rise, 0.22, bend)
                tuft(head, inner, 0.595 * side, 0.37, 0.092, 0.205, rise - 0.20, 0.153, 0.76 * bend)
                if (index == 1 || index == 4 || tall) && side > 0 {
                    hoop(head, silver, 0.856, 0.572, 0.125, 0.092, 0.021)
                }
                if cat {
                    tuft(head, fur, 0.59 * side, -0.14, 0, 0.162, 0.39, 0.19, 0, roll: -2.1 * side)
                    tuft(head, fur, 0.51 * side, -0.31, 0, 0.18, 0.38, 0.16, 0, roll: -2.33 * side)
                }
            }
        }
        if index == 7 {
            makeEye(x: 0, radius: 0.32)
        } else if index != 5 {
            for side: Float in [-1, 1] {
                makeEye(x: 0.329 * side, radius: index == 6 ? 0.136 : 0.185)
                if [1, 4, 8].contains(index) {
                    let angry = index != 4
                    oval(head, index == 4 ? ink : fur, 0.326 * side, angry ? 0.145 : 0.232, 0.68,
                         0.215, angry ? 0.081 : 0.033, 0.076, roll: (angry ? 0.39 : -0.16) * side)
                }
                if index == 6 || index == 4 {
                    oval(head, index == 6 ? 0xFFB4AA : 0xE6484A, 0.489 * side, -0.159, 0.556, 0.105, 0.055, 0.023)
                }
            }
        }
        if cat || index == 8 {
            oval(head, index == 8 ? 0x2D2443 : ink, 0, -0.149, 0.716, 0.11, 0.066, 0.055)
        }
        if index == 3 || index == 2 {
            oval(head, fur, 0, -0.14, 0.676, 0.182, 0.103, 0.09)
            for side: Float in [-1, 1] {
                oval(head, index == 2 ? 0x317C7D : 0x245FA2, side * 0.059, -0.143, 0.76, 0.022, 0.029, 0.01)
            }
        }
        let open = [4, 6, 7].contains(index)
        let mouthY: Float = index == 7 ? -0.408 : -0.291
        let mouthZ: Float = index == 7 ? 0.583 : 0.661
        for i in -1...1 where i != 0 {
            let side = Float(i)
            oval(head, ink, side * 0.102, mouthY, mouthZ, 0.123, open ? 0.045 : 0.023, 0.028, roll: side * 0.27)
            if [1, 5, 7, 8].contains(index) && (side > 0 || index != 1) {
                tuft(head, ivory, side * 0.141, mouthY + 0.004, mouthZ + 0.028, 0.046, 0.102, 0.038, 0, roll: .pi)
            }
        }
        if open {
            oval(head, ink, 0, mouthY - 0.056, mouthZ - 0.012, 0.16, 0.091, 0.043)
            let tongue = index == 6
            oval(head, 0xFF765F, 0, mouthY - (tongue ? 0.151 : 0.104), mouthZ + 0.024,
                 0.10, tongue ? 0.106 : 0.04, 0.046)
        }
        switch index {
        case 1:
            for i in -2...2 {
                let x = Float(i)
                tuft(head, i == 0 ? accent : 0x8FCD26, 0.079 * x, 0.599, 0.20 - 0.056 * abs(x),
                     0.135, 0.589 - abs(x) * 0.105, 0.233, 0.072 * x)
            }
        case 2:
            makeSpikes()
            let visor = SCNBox(width: 1.56, height: 0.435, length: 0.115, chamferRadius: 0.055)
            let glass = add(visor, to: head, at: SCNVector3(0, 0.007, 0.835), accent)
            glass.opacity = 0.42
            glass.renderingOrder = 1
            glass.geometry?.firstMaterial?.writesToDepthBuffer = false
            oval(head, accent, 0, 0.224, 0.838, 0.79, 0.034, 0.06)
            for side: Float in [-1, 1] {
                oval(head, accent, 0.764 * side, 0.026, 0.47, 0.052, 0.185, 0.422)
            }
        case 3:
            makeHeadphones()
        case 4:
            for i in 0..<4 {
                let t = Float(i)
                tuft(head, i == 1 ? 0x2B2832 : ink, 0.06 * t, 0.74, 0.33 + 0.092 * t,
                     0.17, 0.89 - t * 0.202, 0.107, 0.43 - t * 0.028, roll: 2.81 - 0.12 * t)
            }
            badge(head, accent, 0.532, -0.183, 0.576,
                  [(-0.04, 0.11), (0.074, 0.11), (0.025, 0.025), (0.082, 0.025), (-0.074, -0.156), (-0.024, -0.019), (-0.08, -0.019)])
        case 5:
            tuft(head, fur, 0, 0.62, 0.16, 0.19, 0.39, 0.18, 0.165)
            for side: Float in [-1, 1] {
                let lens = SCNNode()
                lens.position = SCNVector3(0.367 * side, 0.008, 0.751)
                head.addChildNode(lens)
                eyes.append(lens)
                star(lens, silver, 0, 0, 0, 0.361)
                star(lens, 0x302239, 0, 0, 0.046, 0.294)
                oval(lens, 0x88799C, -0.066, 0.072, 0.076, 0.068, 0.016, 0.008, roll: 0.39)
            }
            oval(head, silver, 0, 0.028, 0.745, 0.133, 0.036, 0.038)
        case 6:
            makeBeanie()
        case 7:
            makeSpikes()
            oval(head, ink, 0, 0.58, 0.506, 0.681, 0.069, 0.095)
            for side: Float in [-1, 1] {
                let x: Float = side * 0.301
                oval(head, 0x344A50, x, 0.58, 0.48, 0.274, 0.269, 0.147)
                hoop(head, silver, x, 0.58, 0.576, 0.201, 0.04)
                oval(head, 0x264D56, x, 0.58, 0.588, 0.181, 0.181, 0.053)
                oval(head, 0x90E6D4, x - 0.042, 0.65, 0.642, 0.079, 0.019, 0.012, roll: 0.52)
            }
        default:
            tuft(head, fur, 0, 0.63, 0, 0.17, 0.28, 0.17, 0.138)
        }
    }

    private func makeEye(x: Float, radius r: Float) {
        let eye = SCNNode()
        eye.position = SCNVector3(x, index == 7 ? 0 : -0.01, x == 0 ? 0.648 : 0.616)
        head.addChildNode(eye)
        eyes.append(eye)
        if index != 6 {
            oval(eye, ink, 0, 0, 0, r * 1.07, r * 1.07, r * 0.64)
            oval(eye, index == 8 ? accent : ivory, 0, 0, 0.023, r, r, r * 0.67)
        }
        let pupil: Float = index == 6 ? 0.93 : 0.72
        oval(eye, ink, -r * 0.06, -r * 0.03, r * 0.54, r * pupil, r * pupil, r * 0.37)
        let glint = oval(eye, ivory, -r * 0.31, r * 0.246, r * 0.89, r * 0.185, r * 0.185, r * 0.08)
        glint.geometry?.firstMaterial?.lightingModel = .constant
    }

    private func makeSpikes() {
        for i in -5...5 {
            let a = Float(i) * 0.42
            let top = abs(i) < 3
            let base: Float = top ? 0.599 : 0.69
            tuft(head, fur, sin(a) * base, cos(a) * base, 0, 0.166, top ? 0.38 : 0.317, 0.17, 0, roll: -a)
            if index == 7 {
                tuft(head, accent, sin(a) * (base + 0.225), cos(a) * (base + 0.225), 0, 0.098, 0.195, 0.106, 0, roll: -a)
            }
        }
    }

    private func makeHeadphones() {
        hoop(head, ink, 0, 0.055, -0.08, 0.862, 0.066)
        for side: Float in [-1, 1] {
            tuft(head, 0x2364B5, 0.386 * side, 0.513, 0.194, 0.134, 0.38, 0.134, 0.111 * side)
            oval(head, ink, 0.844 * side, 0.029, 0.012, 0.164, 0.327, 0.276)
            oval(head, 0x414556, 0.93 * side, 0.029, 0.025, 0.142, 0.272, 0.229)
            oval(head, silver, 0.953 * side, 0.02, 0.248, 0.025, 0.088, 0.016)
        }
        oval(head, silver, 0.955, -0.292, 0.034, 0.017, 0.11, 0.02)
        star(head, silver, 0.955, -0.416, 0.034, 0.109)
    }

    private func makeBeanie() {
        let check = UIGraphicsImageRenderer(size: CGSize(width: 160, height: 80)).image { context in
            for i in 0..<16 {
                for j in 0..<8 {
                    let white: CGFloat = (i + j).isMultiple(of: 2) ? 0.97 : 0.14
                    UIColor(white: white, alpha: 1).setFill()
                    context.fill(CGRect(x: i * 10, y: j * 10, width: 10, height: 10))
                }
            }
        }
        let cap = oval(head, ivory, 0, 0.472, 0, 0.822, 0.617, 0.688, roll: -0.067)
        cap.geometry?.firstMaterial?.diffuse.contents = check
        let fold = SCNTorus(ringRadius: 0.724, pipeRadius: 0.117)
        let brim = add(fold, to: head, at: SCNVector3(0, 0.377, 0), ivory)
        brim.scale.z = 0.868
        brim.eulerAngles.z = -0.067
        brim.geometry?.firstMaterial?.diffuse.contents = check
        oval(head, ink, 0.474, 0.379, 0.570, 0.11, 0.056, 0.022, roll: -0.219)
        oval(head, silver, 0.474, 0.379, 0.593, 0.065, 0.012, 0.011, roll: -0.219)
    }
}
