// Copyright (C) 2026 Pilipala. SPDX-License-Identifier: GPL-3.0-only

import MarcoIOSCore
import SceneKit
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
            case .arrive: return 0.57
            case .blink: return 0.22
            case .settle: return 0.42
            case .hop: return 0.81
            case .breathe: return 1.52
            default: return 1.13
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
    func sampleGreetingForTesting() -> UIImage {
        stopMotion()
        rig?.pose(.greet, 0.47, drag: 0)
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
    private let head = SCNNode()
    private let left = SCNNode(), right = SCNNode()
    private let earL = SCNNode(), earR = SCNNode()
    private let hair = SCNNode(), lids = SCNNode(), tail = SCNNode(), sparks = SCNNode()

    init(index: Int) {
        self.index = index
        // Eye, shoulder and skull pivots match the Blender armatures.
        let skeleton = SCNNode()
        root.addChildNode(skeleton)
        root.addChildNode(sparks)
        func anchored(_ control: SCNNode, _ x: Float, _ y: Float, parent: SCNNode? = nil) -> SCNNode {
            (parent ?? skeleton).addChildNode(control)
            control.position = SCNVector3(x, y, 0)
            let bone = SCNNode()
            control.addChildNode(bone)
            bone.position = SCNVector3(-x, -y, 0)
            return bone
        }
        let skull = anchored(head, 0, index == 0 ? 33 : -4)
        let shoulders: [Float] = [41, 36, 34, 36, 37, 34, 68, 38, 32]
        let shoulderL = anchored(left, -shoulders[index], index == 0 ? -46 : -19)
        let shoulderR = anchored(right, shoulders[index], index == 0 ? -46 : -19)
        let eyeHeights: [Float] = [-34, 53, 51, 53, 56, 65, 26, 44, 38]
        let eyes = anchored(lids, 0, eyeHeights[index], parent: skull)
        let tuft = anchored(hair, 0, 84, parent: skull)
        let brush = anchored(tail, 29, -89)
        let joints = [root, skull, shoulderL, shoulderR, earL, earR, tuft, eyes, brush, sparks]
        for node in [earL, earR] { skull.addChildNode(node) }
        func pin(_ node: SCNNode, _ x: Float, _ y: Float) {
            node.pivot = SCNMatrix4MakeTranslation(x, y, 0)
            node.position = SCNVector3(x, y, 0)
        }
        pin(earL, -65, 61)
        pin(earR, 65, 61)
        pin(sparks, 0, 37)
        guard let data = NSDataAsset(name: "marco_companion_\(index)")?.data else {
            assertionFailure("Missing bundled companion mesh")
            return
        }
        load(data, joints: joints, skeleton: skeleton)
        pose(.breathe, 0, drag: 0)
    }

    private func load(_ data: Data, joints: [SCNNode], skeleton: SCNNode) {
        guard data.starts(with: "MCM3".utf8) else { return }
        // Per-joint batches are already interleaved and indexed. Do not rebuild
        // the groom on the main thread, or allocate one SceneKit node per hair.
        let bones = [skeleton, joints[1], joints[2], joints[3], joints[8], joints[7], joints[6]]
        let atlas = index == 1 ? 0 : (index <= 4 ? 1 : 2)
        let coat = index == 0 ? nil : UIImage(named: "marco_coat_\(atlas)")
        let rest = bones.map { _ in NSValue(scnMatrix4: SCNMatrix4Identity) }
        var offset = 4
        while offset + 8 <= data.count {
            let joint = Int(data[offset]), kind = Int(data[offset + 1])
            let count = Int(data[offset + 2]) + Int(data[offset + 3]) * 256
            let length = data[(offset + 4)..<(offset + 8)].reversed().reduce(0) { $0 * 256 + Int($1) }
            offset += 8
            let skinned = joint == 10
            let stride = skinned ? 72 : 48
            let end = offset + count * stride
            let next = end + 2 * length
            guard skinned || joints.indices.contains(joint), count > 0, length % 3 == 0, next <= data.count else { return }
            let vertices = data.subdata(in: offset..<end)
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
            if skinned {
                let weights = channel(.boneWeights, 4, 48)
                let indices = SCNGeometrySource(data: vertices, semantic: .boneIndices, vectorCount: count,
                    usesFloatComponents: false, componentsPerVector: 4, bytesPerComponent: 2,
                    dataOffset: 64, dataStride: stride)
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
        let p = t * .pi
        let envelope = sin(p)
        let wave = sin(p * 5) * envelope
        let recoil = sin(p * 4) * envelope
        var yaw: Float = 0, nod: Float = 0, tilt: Float = 0
        var lift: Float = 0, squash: Float = 0, cap: Float = 0
        var armL: Float = 0, armR: Float = 0, flick: Float = 0
        var blink: Float = 0, burst: Float = 0
        let isGift = index == 0
        switch motion {
        case .breathe:
            lift = (index == 8 ? 8 : 2) * envelope
            nod = 0.038 * envelope
            tilt = 0.042 * envelope
            armR = 0.10 * envelope
            cap = isGift ? 5 * envelope : 0
            blink = max(0, 1 - abs(t - 0.66) * 15)
            flick = 0.09 * recoil
        case .greet:
            armR = 1.28 * envelope + wave * 0.24
            armL = 0.18 * envelope
            tilt = 0.16 * envelope
            yaw = 0.13 * recoil
            lift = 5 * envelope
            flick = 0.17 * wave
        case .hop:
            squash = 0.09 * recoil
            lift = 19 * max(0, sin((t - 0.19) * 5.4))
            tilt = 0.1 * wave
            armR = 0.96 * envelope
            armL = armR
            flick = 0.22 * recoil
        case .signature:
            switch index {
            case 1: // Pop up twice with a delayed landing.
                lift = 16 * abs(sin(2 * p)) * envelope
                squash = 0.08 * recoil
                armR = envelope
                armL = armR
            case 2:
                tilt = 0.17 * recoil
                armL = 1.1 * envelope
                nod = 0.12 * envelope
            case 3:
                nod = 0.14 * wave
                tilt = 0.16 * envelope
                armL = -0.44 * envelope
                armR = armL
            case 4:
                armL = 1.05 * envelope - wave * 0.35
                tilt = 0.17 * wave
                flick = -0.14 * recoil
                lift = 12 * envelope
            case 5:
                nod = 0.19 * envelope
                tilt = -0.15 * envelope
                yaw = 0.18 * wave
            case 6:
                lift = 23 * envelope
                yaw = 0.18 * wave
                armR = wave
                armL = wave
            case 7:
                nod = 0.14 * recoil
                tilt = 0.16 * envelope
                blink = max(0, wave)
            default:
                armR = 0.45 * envelope + wave * 0.72
                armL = armR
                lift = 17 * envelope
            }
        case .settle:
            yaw = drag * 0.32 * pow(1 - t, 3) * cos(p * 2)
            tilt = -yaw * 0.34
            flick = -0.36 * yaw
            armR = max(0, yaw) * 1.8
            armL = max(0, -yaw) * 1.8
        case .blink: blink = envelope
        case .open:
            let release = min(1, max(0, (t - 0.45) * 2.1))
            squash = 0.13 * sin(min(1, t * 2.1) * .pi)
            tilt = wave * 0.12 - release * 0.34
            cap = release * 55
            armR = release * 1.22
            armL = armR
            burst = release
        case .arrive:
            lift = 14 * envelope
            squash = 0.1 * recoil
            armL = 1.2 * envelope
            armR = armL
            tilt = 0.12 * recoil
        }
        // Limit the excursion of paws resting on the chest. The wing shapes
        // use both shoulder controls, with the hands held close to the chest.
        if !isGift {
            let rangeL: [Float] = [1, 0.10, 0.19, 0.075, 0.36, 0.20, 0.31, 0.08, 0.26]
            let rangeR: [Float] = [1, 0.24, 0.22, 0.36, 0.12, 0.28, 0.26, 0.26, 0.26]
            if motion == .greet {
                if index == 2 || index == 4 { swap(&armL, &armR) }
                if index == 8 { armL = armR }
                if index == 6 { armR = wave }
            }
            armL *= rangeL[index]
            armR *= rangeR[index]
        }
        let appear: Float = motion == .arrive ? 1 - pow(1 - t, 4) * 0.55 : 1
        SCNTransaction.begin()
        SCNTransaction.disableActions = true
        root.scale = SCNVector3(appear * (1 + squash * 0.45), appear * (1 - squash), appear)
        root.position.y = lift - 143 * squash
        root.eulerAngles.y = yaw * 0.49
        root.eulerAngles.z = isGift ? 0 : tilt * 0.28
        head.position.y = (isGift ? 33 : -4) + cap
        head.eulerAngles = SCNVector3(nod * 0.7, yaw * 0.62, tilt * (isGift ? 0.88 : 0.57))
        left.eulerAngles = SCNVector3(-0.26 * armL, 0, -armL)
        right.eulerAngles = SCNVector3(-0.26 * armR, 0, armR)
        earL.eulerAngles.z = flick
        earR.eulerAngles.z = -flick
        hair.eulerAngles.z = -flick * 0.8
        tail.eulerAngles.z = 0.16 * recoil
        // Only the present uses a lid overlay. The companions compress their
        // complete eye geometry around each sculpt's natural eye line.
        lids.isHidden = isGift && blink < 0.18
        lids.scale.y = isGift ? max(0.01, blink) : max(0.35, 1 - blink)
        sparks.isHidden = burst == 0
        sparks.scale = SCNVector3(burst, burst, 1)
        sparks.position.y = 37 + 70 * burst
        SCNTransaction.commit()
    }
}
