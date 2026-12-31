// Copyright (C) 2026 Pilipala. SPDX-License-Identifier: GPL-3.0-only

import MarcoIOSCore
import SceneKit
import simd
import UIKit

/// A transparent, on-demand stage. Only visible motion uses a display link.
final class MarcoMascotView: UIView {
    private let stage = SCNView(frame: .zero)
    private let camera = SCNCamera()
    private let ground = CAGradientLayer()
    private var rig: CompanionRig?
    private var link: CADisplayLink?
    private var idle: Timer?
    private var start: CFTimeInterval = 0
    private var action = Motion.breathe
    private var drag: Float = 0
    private var previous: Motion?
    private var opening: (index: Int, completion: () -> Void)?
    var onOpen: (() -> Void)?
    var isOpening: Bool { opening != nil }
    var displayedIndex: Int? { rig?.index }

    enum Motion {
        case breathe, greet, hop, signature, settle, open, arrive, blink

        var duration: Double {
            switch self {
            case .open: return 0.72
            case .arrive: return 0.78
            case .blink: return 0.22
            case .settle: return 0.42
            case .hop: return 1.08
            case .breathe: return 1.94
            default: return 1.58
            }
        }
    }

    override init(frame: CGRect) {
        super.init(frame: frame)
        isOpaque = false
        backgroundColor = .clear
        ground.type = .radial
        ground.colors = [UIColor.black.withAlphaComponent(0.25).cgColor, UIColor.clear.cgColor]
        ground.startPoint = CGPoint(x: 0.5, y: 0.5)
        ground.endPoint = CGPoint(x: 1, y: 1)
        layer.addSublayer(ground)

        stage.isOpaque = false
        stage.backgroundColor = .clear
        stage.isUserInteractionEnabled = false
        stage.antialiasingMode = .multisampling4X
        stage.rendersContinuously = false
        addSubview(stage)
        let scene = SCNScene()
        scene.background.contents = UIColor.clear
        let lens = SCNNode()
        camera.projectionDirection = .vertical
        camera.zNear = 60
        camera.zFar = 1800
        lens.camera = camera
        lens.position = SCNVector3(0, 0, 1150)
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
        illuminate(.ambient, UIColor(white: 0.66, alpha: 1), SCNVector3Zero)
        illuminate(.omni, UIColor(red: 0.56, green: 0.53, blue: 0.51, alpha: 1), SCNVector3(-420, 660, 800))
        illuminate(.omni, UIColor(red: 0.38, green: 0.44, blue: 0.58, alpha: 1), SCNVector3(560, 290, -540))
        addGestureRecognizer(UITapGestureRecognizer(target: self, action: #selector(react)))
        let pan = UIPanGestureRecognizer(target: self, action: #selector(track(_:)))
        pan.maximumNumberOfTouches = 1
        addGestureRecognizer(pan)
        isAccessibilityElement = true
        accessibilityTraits = .button
        for name in [UIApplication.willResignActiveNotification, UIAccessibility.reduceMotionStatusDidChangeNotification] {
            NotificationCenter.default.addObserver(self, selector: #selector(stopMotion), name: name, object: nil)
        }
        NotificationCenter.default.addObserver(self, selector: #selector(scheduleIdle),
                                               name: UIApplication.didBecomeActiveNotification, object: nil)
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError() }

    override func layoutSubviews() {
        super.layoutSubviews()
        stage.frame = bounds
        guard bounds.width > 0, bounds.height > 0 else { return }
        let height = max(366, (rig?.index == 8 ? 348 : 318) * bounds.height / bounds.width)
        camera.fieldOfView = 2 * atan(height / 2300) * 180 / .pi
        let unit = bounds.height / height
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        ground.bounds = CGRect(x: 0, y: 0, width: 208 * unit, height: 36 * unit)
        ground.position = CGPoint(x: bounds.midX, y: bounds.midY + (rig?.index == 0 ? 142 : 156) * unit)
        CATransaction.commit()
        stage.setNeedsDisplay()
    }

    override func didMoveToWindow() {
        super.didMoveToWindow()
        if window == nil { stopMotion() }
        else { scheduleIdle(); stage.setNeedsDisplay() }
    }

    func configure(index: Int) {
        guard (0...8).contains(index), rig?.index != index, opening?.index != index else { return }
        opening = nil
        stopMotion()
        rig?.root.removeFromParentNode()
        let model = CompanionRig(index: index)
        stage.scene?.rootNode.addChildNode(model.root)
        rig = model
        accessibilityLabel = index == 0 ? "Marco IP 礼盒" :
            UserProfile.presetAvatarDisplayName(for: UserProfile.presetAvatarIds[index - 1])
        accessibilityHint = index == 0 ? "轻点两下，随机抽取你的伙伴" : "轻点两下和伙伴互动"
        setNeedsLayout()
        stage.setNeedsDisplay()
        scheduleIdle()
    }

    func unwrap(into index: Int, completion: @escaping () -> Void) {
        guard !isOpening else { return }
        opening = (index, completion)
        if UIAccessibility.isReduceMotionEnabled || window == nil { finishOpening(animated: false) }
        else { play(.open) }
    }

    private func finishOpening(animated: Bool) {
        guard let pending = opening else { return }
        opening = nil
        configure(index: pending.index)
        pending.completion()
        if animated {
            MarcoHaptics.success()
            play(.arrive)
        }
        UIAccessibility.post(notification: .announcement, argument: "抽到了" + (accessibilityLabel ?? "新伙伴"))
    }

    override func accessibilityActivate() -> Bool {
        react()
        return true
    }

    #if targetEnvironment(simulator)
    func sampleGreetingForTesting(blink: Bool = false) -> UIImage {
        stopMotion()
        rig?.pose(blink ? .blink : .greet, blink ? 0.5 : 0.47, drag: 0)
        let image = stage.snapshot()
        stopMotion()
        return image
    }
    #endif

    @objc func react() {
        guard !isOpening, let rig else { return }
        if rig.index == 0 { onOpen?(); return }
        guard link == nil || action == .breathe else { return }
        MarcoHaptics.selection()
        let options: [Motion] = [.greet, .hop, .signature]
        let next = options.filter { $0 != previous }.randomElement() ?? .signature
        previous = next
        play(UIAccessibility.isReduceMotionEnabled ? .blink : next)
    }

    override func gestureRecognizerShouldBegin(_ gestureRecognizer: UIGestureRecognizer) -> Bool {
        guard let pan = gestureRecognizer as? UIPanGestureRecognizer, pan.view === self else {
            return super.gestureRecognizerShouldBegin(gestureRecognizer)
        }
        let v = pan.velocity(in: self)
        return !isOpening && !UIAccessibility.isReduceMotionEnabled && abs(v.x) > abs(v.y)
    }

    @objc private func track(_ pan: UIPanGestureRecognizer) {
        guard !isOpening else { return }
        switch pan.state {
        case .began, .changed:
            if pan.state == .began { stopMotion() }
            drag = Float(tanh(pan.translation(in: self).x / max(1, bounds.width * 0.32)))
            rig?.pose(.settle, 0, drag: drag)
            stage.setNeedsDisplay()
        case .ended, .cancelled, .failed: play(.settle)
        default: break
        }
    }

    private var visible: Bool {
        guard let window, !isHidden, UIApplication.shared.applicationState == .active else { return false }
        return window.bounds.intersects(convert(bounds, to: window))
    }

    @objc private func scheduleIdle() {
        idle?.invalidate()
        guard window != nil, !UIAccessibility.isReduceMotionEnabled, !ProcessInfo.processInfo.isLowPowerModeEnabled else { return }
        idle = Timer.scheduledTimer(withTimeInterval: Double.random(in: 2.6...4.6), repeats: false) { [weak self] _ in
            Task { @MainActor [weak self] in
                guard let self, self.visible, self.link == nil, !self.isOpening else { return }
                self.play(.breathe)
            }
        }
    }

    private func play(_ next: Motion) {
        idle?.invalidate()
        link?.invalidate()
        link = nil
        guard visible else { stopMotion(); return }
        action = next
        start = CACurrentMediaTime()
        let timer = CADisplayLink(target: self, selector: #selector(tick))
        timer.preferredFramesPerSecond = next == .breathe || ProcessInfo.processInfo.isLowPowerModeEnabled ? 30 : 60
        stage.preferredFramesPerSecond = timer.preferredFramesPerSecond
        link = timer
        rig?.pose(next, 0, drag: drag)
        timer.add(to: .main, forMode: .common)
        stage.isPlaying = true
    }

    @objc private func tick() {
        guard visible else { stopMotion(); return }
        let t = Float((CACurrentMediaTime() - start) / action.duration)
        if t >= 1 {
            if isOpening { finishOpening(animated: true) }
            else { stopMotion(); scheduleIdle() }
        } else {
            rig?.pose(action, t, drag: drag)
        }
    }

    @objc private func stopMotion() {
        idle?.invalidate()
        link?.invalidate()
        link = nil
        stage.isPlaying = false
        drag = 0
        rig?.pose(.breathe, 0, drag: 0)
        stage.setNeedsDisplay()
        if isOpening { finishOpening(animated: false) }
    }
}

@MainActor
private final class CompanionRig {
    let index: Int
    let root = SCNNode()
    private let head = SCNNode(), left = SCNNode(), right = SCNNode()
    private let lids = SCNNode(), sparks = SCNNode()
    private var articulations: [SCNNode] = []
    private var motionData: [SIMD4<Float>] = []
    private var ranges: [Range<Int>] = []
    private var eyelidSurface: SCNNode?
    private let eyelidShapes = SCNMorpher()

    init(index: Int) {
        self.index = index
        guard let data = NSDataAsset(name: "marco_companion_\(index)")?.data else {
            assertionFailure("Missing bundled companion mesh")
            return
        }
        let skeleton = SCNNode()
        root.addChildNode(skeleton)
        if index == 0 {
            guard data.starts(with: "MCM3".utf8) else { return }
            let joints = [root, head, left, right, SCNNode(), SCNNode(), SCNNode(), lids, SCNNode(), sparks]
            let controls: [(SCNNode, Float, Float)] = [
                (head, 0, 33), (left, -41, -46), (right, 41, -46), (lids, 0, -34), (sparks, 0, 37)
            ]
            for (node, x, y) in controls {
                node.pivot = SCNMatrix4MakeTranslation(x, y, 0)
                node.position = SCNVector3(x, y, 0)
                root.addChildNode(node)
            }
            load(data, from: 4, joints: joints, skeleton: skeleton)
        } else {
            guard data.count >= 40, data.starts(with: "MCM6".utf8) else { return }
            let size = data[4..<8].reversed().reduce(0) { $0 * 256 + Int($1) }
            guard size >= 32, size % 16 == 0, size + 8 < data.count else { return }
            motionData = Array(repeating: SIMD4<Float>.zero, count: size / 16)
            _ = motionData.withUnsafeMutableBytes { data.copyBytes(to: $0, from: 8..<(8 + size)) }
            guard motionData[0].x == 18 else { return }
            for _ in 0..<18 {
                // Bone matrices already include the complete parent chain,
                // including the two-link leg solve for a planted foot.
                let bone = SCNNode()
                skeleton.addChildNode(bone)
                articulations.append(bone)
            }
            var start = 0
            for n in 1...7 {
                let frames = motionData[n / 4][n % 4]
                guard (2...240).contains(frames) else { return }
                let end = start + Int(frames)
                ranges.append(start..<end)
                start = end
            }
            guard 2 + start * (1 + 3 * articulations.count) == motionData.count else {
                ranges.removeAll()
                return
            }
            load(data, from: size + 8, joints: [], skeleton: skeleton)
        }
        pose(.breathe, 0, drag: 0)
    }

    private func load(_ data: Data, from start: Int, joints: [SCNNode], skeleton: SCNNode) {
        let bones = articulations
        let atlas = index == 1 ? 0 : (index <= 4 ? 1 : 2)
        let coat = index == 0 ? nil : UIImage(named: "marco_coat_\(atlas)")
        let rest = bones.map { _ in NSValue(scnMatrix4: SCNMatrix4Identity) }
        var offset = start
        var lidTargets: [SCNGeometry] = []
        while offset + 8 <= data.count {
            let joint = Int(data[offset]), kind = Int(data[offset + 1])
            let count = Int(data[offset + 2]) + Int(data[offset + 3]) * 256
            let length = data[(offset + 4)..<(offset + 8)].reversed().reduce(0) { $0 * 256 + Int($1) }
            offset += 8
            let skinned = joint == 10
            let stride = 48
            let geometryEnd = offset + count * stride
            let weightsEnd = geometryEnd + (skinned ? count * 16 : 0)
            let end = weightsEnd + (skinned ? count * 8 : 0)
            let next = end + 2 * length
            let isLid = (11...13).contains(joint) && bones.count == 18
            guard skinned || isLid || joints.indices.contains(joint), count > 0, length % 3 == 0, next <= data.count else { return }
            let vertices = data.subdata(in: offset..<geometryEnd)
            func channel(_ semantic: SCNGeometrySource.Semantic, _ size: Int, _ at: Int) -> SCNGeometrySource {
                return SCNGeometrySource(data: vertices, semantic: semantic, vectorCount: count,
                    usesFloatComponents: true, componentsPerVector: size, bytesPerComponent: 4,
                    dataOffset: at, dataStride: stride)
            }
            let element = SCNGeometryElement(data: data.subdata(in: end..<next), primitiveType: .triangles,
                                             primitiveCount: length / 3, bytesPerIndex: 2)
            let shape = SCNGeometry(sources: [channel(.vertex, 3, 0), channel(.normal, 3, 12),
                                              channel(.texcoord, 2, 24), channel(.color, 4, 32)], elements: [element])
            let material = SCNMaterial()
            material.isDoubleSided = true
            if kind == 1, let coat {
                // The wardrobe plates already include diffuse lighting.
                material.lightingModel = .constant
                material.diffuse.contents = coat
                material.diffuse.mipFilter = .linear
                material.diffuse.minificationFilter = .linear
                material.diffuse.magnificationFilter = .linear
            } else {
                material.lightingModel = .blinn
                material.locksAmbientWithDiffuse = true
                material.diffuse.contents = UIColor.white
            }
            material.specular.contents = UIColor(white: kind == 2 || kind == 5 ? 0.42 : 0.06, alpha: 1)
            material.shininess = kind == 5 ? 0.5 : 0.32
            shape.materials = [material]
            let part = SCNNode(geometry: shape)
            if isLid {
                if joint == 11 {
                    eyelidSurface = part
                    part.isHidden = true
                    bones[2].addChildNode(part)
                } else {
                    lidTargets.append(shape)
                    if joint == 13 {
                        eyelidShapes.calculationMode = .normalized
                        eyelidShapes.targets = lidTargets
                        eyelidSurface?.morpher = eyelidShapes
                    }
                }
            } else if skinned {
                // Skin data is always tightly packed, with no leading bytes.
                // An interleaved vertex source is valid for positions but can
                // be interpreted as unequal vector counts by SCNSkinner.
                let weights = SCNGeometrySource(data: data.subdata(in: geometryEnd..<weightsEnd),
                    semantic: .boneWeights, vectorCount: count, usesFloatComponents: true,
                    componentsPerVector: 4, bytesPerComponent: 4, dataOffset: 0, dataStride: 16)
                let indices = SCNGeometrySource(data: data.subdata(in: weightsEnd..<end),
                    semantic: .boneIndices, vectorCount: count, usesFloatComponents: false,
                    componentsPerVector: 4, bytesPerComponent: 2, dataOffset: 0, dataStride: 8)
                let skin = SCNSkinner(baseGeometry: shape, bones: bones, boneInverseBindTransforms: rest,
                                      boneWeights: weights, boneIndices: indices)
                skin.skeleton = skeleton
                part.skinner = skin
                root.addChildNode(part)
            } else {
                joints[joint].addChildNode(part)
            }
            offset = next
        }
    }

    func pose(_ motion: MarcoMascotView.Motion, _ t: Float, drag: Float) {
        SCNTransaction.begin()
        SCNTransaction.disableActions = true
        defer { SCNTransaction.commit() }
        if index == 0 {
            poseGift(motion, t, drag)
            return
        }
        guard ranges.count == 7 else { return }
        let clip: Int
        var progress = t
        switch motion {
        case .breathe: clip = 0
        case .greet: clip = 1
        case .hop: clip = 2
        case .signature: clip = 3
        case .settle:
            clip = 4
            progress = 0.5 + 0.5 * drag * pow(1 - t, 3) * cos(t * .pi * 2)
        case .blink: clip = 5
        case .arrive: clip = 6
        case .open: return
        }
        let span = ranges[clip]
        let sample = max(0, min(1, progress)) * Float(span.count - 1)
        let base = span.lowerBound + Int(sample)
        let stride = 1 + 3 * articulations.count
        let a = 2 + base * stride
        let b = 2 + min(span.upperBound - 1, base + 1) * stride
        let mix = sample - Float(Int(sample))
        func row(_ i: Int) -> SIMD4<Float> {
            let first = motionData[a + i]
            return first + (motionData[b + i] - first) * mix
        }
        for i in articulations.indices {
            let j = 1 + 3*i
            articulations[i].simdTransform = simd_float4x4(
                row(j), row(j + 1), row(j + 2), SIMD4<Float>(0, 0, 0, 1)
            ).transpose
        }
        let closure = CGFloat(row(0).x)
        if let eyelidSurface, eyelidShapes.targets.count == 2 {
            eyelidSurface.isHidden = closure <= 0.002
            eyelidShapes.setWeight(1 - abs(2 * closure - 1), forTargetAt: 0)
            eyelidShapes.setWeight(max(0, 2 * closure - 1), forTargetAt: 1)
        }
        let appear: Float = motion == .arrive ? 1 - pow(1 - t, 4) * 0.55 : 1
        root.scale = SCNVector3(appear, appear, appear)
    }

    private func poseGift(_ motion: MarcoMascotView.Motion, _ t: Float, _ drag: Float) {
        let p = t * .pi
        let envelope = sin(p)
        let wave = sin(5*p)*envelope
        let release = motion == .open ? min(1, max(0, (t - 0.45) * 2.1)) : 0
        let squash: Float = motion == .open ? 0.13 * sin(min(1, t * 2.1) * .pi) : 0
        let yaw: Float = motion == .settle ? drag * 0.32 * pow(1 - t, 3) * cos(p * 2) : 0
        let blink: Float = motion == .breathe ? max(0, 1 - abs(t - 0.66) * 15) : 0
        let lidLift: Float = motion == .breathe ? 5 * envelope : 55 * release
        let arm: Float = motion == .breathe ? 0.10 * envelope : 1.22 * release
        root.scale = SCNVector3(1 + squash * 0.45, 1 - squash, 1)
        root.position.y = -143 * squash
        root.eulerAngles.y = yaw
        head.position.y = 33 + lidLift
        head.eulerAngles.z = motion == .open ? wave * 0.12 - release * 0.34 : -yaw * 0.16
        left.eulerAngles.z = -arm
        right.eulerAngles.z = arm
        lids.isHidden = blink < 0.18
        lids.scale.y = max(0.01, blink)
        sparks.isHidden = release == 0
        sparks.scale = SCNVector3(release, release, 1)
        sparks.position.y = 37 + 70 * release
    }
}
