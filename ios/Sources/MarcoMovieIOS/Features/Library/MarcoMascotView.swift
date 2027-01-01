// Copyright (C) 2026 Pilipala. SPDX-License-Identifier: GPL-3.0-only

import MarcoIOSCore
import SceneKit
import simd
import UIKit

/// A transparent, on-demand stage. Only visible motion uses a display link.
final class MarcoMascotView: UIView {
    private let stage = SCNView(frame: .zero)
    private let camera = SCNCamera()
    private let turntable = SCNNode()
    private var yaw: Float = 0
    private var elevation: Float = 0
    var onManualOrbit: (() -> Void)?
    var inspecting = false {
        didSet { ground.isHidden = inspecting; setNeedsLayout() }
    }

    enum Viewpoint: Int, CaseIterable {
        case front, back, left, right, top, bottom

        var label: String {
            switch self {
            case .front: return "正面"
            case .back: return "背面"
            case .left: return "左侧"
            case .right: return "右侧"
            case .top: return "俯视"
            case .bottom: return "仰视"
            }
        }
    }

    func look(from point: Viewpoint, animated: Bool = true) {
        switch point {
        case .front: (yaw, elevation) = (0, 0)
        case .back: (yaw, elevation) = (.pi, 0)
        case .left: (yaw, elevation) = (.pi / 2, 0)
        case .right: (yaw, elevation) = (-.pi / 2, 0)
        case .top: (yaw, elevation) = (0, .pi / 2)
        case .bottom: (yaw, elevation) = (0, -.pi / 2)
        }
        rotateStage(animated: animated && !UIAccessibility.isReduceMotionEnabled)
        accessibilityValue = point.label
    }

    private func rotateStage(animated: Bool) {
        let tilt = simd_quatf(angle: elevation, axis: SIMD3<Float>(1, 0, 0))
        let spin = simd_quatf(angle: yaw, axis: SIMD3<Float>(0, 1, 0))
        SCNTransaction.begin()
        SCNTransaction.disableActions = !animated
        SCNTransaction.animationDuration = animated ? 0.32 : 0
        turntable.simdOrientation = tilt * spin
        SCNTransaction.commit()
        stage.setNeedsDisplay()
    }
    private let ground = CAGradientLayer()
    private var rig: CompanionRig?
    private var link: CADisplayLink?
    private var idle: Timer?
    private var start: CFTimeInterval = 0
    private var action = Motion.breathe
    private var drag: Float = 0
    private var previous: Motion?
    private let cover = UIImageView()
    var keepsFirstFrame = false
    // During a ceremony its display link is the sole pose owner, even after
    // reactivation or a long wait at the scratch step.
    var drivenByCeremony = false
    private func showStill(_ hold: Bool) {
        // Never composite two sets of semi-transparent fur edges or an old
        // silhouette over the moving mesh. Keep the renderer attached.
        cover.isHidden = !hold
        stage.alpha = hold ? 0 : 1
    }
    var onOpen: (() -> Void)?
    private(set) var isOpening = false
    var displayedIndex: Int? { rig?.index }

    enum Motion {
        case breathe, greet, hop, signature, settle, open, arrive, blink, wake, walk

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
        cover.isHidden = true
        addSubview(cover)
        let scene = SCNScene()
        scene.background.contents = UIColor.clear
        let lens = SCNNode()
        camera.projectionDirection = .vertical
        camera.zNear = 60
        camera.zFar = 1800
        lens.camera = camera
        lens.position = SCNVector3(0, 0, 1150)
        scene.rootNode.addChildNode(lens)
        scene.rootNode.addChildNode(turntable)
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
        if stage.bounds.size != bounds.size { cover.image = nil }
        stage.frame = bounds
        guard bounds.width > 0, bounds.height > 0 else { return }
        let width: CGFloat = inspecting ? 390 : (rig?.index == 8 ? 348 : 318)
        let height = max(inspecting ? 390 : 366, width * bounds.height / bounds.width)
        camera.fieldOfView = 2 * atan(height / 2300) * 180 / .pi
        let unit = bounds.height / height
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        ground.bounds = CGRect(x: 0, y: 0, width: 208 * unit, height: 36 * unit)
        ground.position = CGPoint(x: bounds.midX, y: bounds.midY + (rig?.index == 0 ? 142 : 156) * unit)
        CATransaction.commit()
        stage.setNeedsDisplay()
        holdFrame()
    }

    override func didMoveToWindow() {
        super.didMoveToWindow()
        if window == nil { stopMotion() }
        else { scheduleIdle(); stage.setNeedsDisplay(); setNeedsLayout() }
    }

    func configure(index: Int) {
        guard (0...8).contains(index), rig?.index != index, !isOpening else { return }
        stopMotion()
        cover.image = nil
        rig?.root.removeFromParentNode()
        let model = CompanionRig(index: index)
        turntable.addChildNode(model.root)
        rig = model
        accessibilityLabel = index == 0 ? "MarcoBuddy 礼盒" :
            UserProfile.presetAvatarDisplayName(for: UserProfile.presetAvatarIds[index - 1])
        accessibilityHint = index == 0 ? "轻点两下，随机抽取你的伙伴" : "轻点两下和伙伴互动"
        setNeedsLayout()
        stage.setNeedsDisplay()
        scheduleIdle()
    }

    func unwrap(into index: Int, replay: Bool = false, completion: @escaping () -> Void) {
        guard !isOpening else { return }
        guard let window else { if !replay { configure(index: index) }; completion(); return }
        stopMotion()
        isOpening = true
        isHidden = true
        let ceremony = MarcoBuddyReveal(from: self, index: index, window: window) { [weak self] in
            self?.isOpening = false
            if !replay { self?.configure(index: index) }
            completion()
            self?.isHidden = false
            self?.scheduleIdle()
            MarcoHaptics.success()
            let message = replay ? "重播结束" : "抽到了" + (self?.accessibilityLabel ?? "新伙伴")
            UIAccessibility.post(notification: .announcement, argument: message)
        }
        window.addSubview(ceremony)
        ceremony.begin()
    }

    func perform(_ motion: Motion, at progress: Float) {
        idle?.invalidate()
        showStill(false)
        rig?.pose(motion, progress, drag: 0)
        stage.setNeedsDisplay()
    }

    func holdCurrentPose() -> UIImage {
        let frame = still()
        cover.frame = bounds
        cover.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        cover.image = frame
        showStill(true)
        return frame
    }

    func still() -> UIImage {
        layoutIfNeeded()
        stage.layoutIfNeeded()
        SCNTransaction.flush()
        return stage.snapshot()
    }

    // A non-continuous SCNView may miss its first drawable when presented in a sheet.
    // Keep the actual posed mesh visible until we start drawing live frames.
    private func holdFrame() {
        guard keepsFirstFrame, window != nil, bounds.width > 1, bounds.height > 1,
              rig != nil, link == nil, !isOpening else { return }
        cover.frame = bounds
        if cover.image == nil {
            stage.layoutIfNeeded()
            SCNTransaction.flush()
            cover.image = stage.snapshot()
        }
        showStill(true)
    }

    override func accessibilityActivate() -> Bool {
        react()
        return true
    }

    #if targetEnvironment(simulator)
    func inspectForTesting(_ point: Viewpoint) -> UIImage {
        stopMotion()
        look(from: point, animated: false)
        let result = still()
        look(from: .front, animated: false)
        return result
    }

    func sampleTurnForTesting() -> UIImage {
        stopMotion()
        rig?.pose(.walk, 0.43, drag: 0)
        SCNTransaction.flush()
        let image = stage.snapshot()
        stopMotion()
        return image
    }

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
        if inspecting { return true }
        let v = pan.velocity(in: self)
        return !isOpening && !UIAccessibility.isReduceMotionEnabled && abs(v.x) > abs(v.y)
    }

    @objc private func track(_ pan: UIPanGestureRecognizer) {
        guard !isOpening else { return }
        if inspecting {
            guard pan.state == .began || pan.state == .changed else { return }
            if pan.state == .began {
                turntable.removeAllAnimations()
                onManualOrbit?()
                accessibilityValue = "自由视角"
            }
            let delta = pan.translation(in: self)
            pan.setTranslation(.zero, in: self)
            let gain = Float.pi / Float(max(80, min(bounds.width, bounds.height) * 0.8))
            yaw = (yaw + Float(delta.x) * gain).truncatingRemainder(dividingBy: 2 * .pi)
            elevation = max(-.pi / 2, min(.pi / 2, elevation + Float(delta.y) * gain))
            rotateStage(animated: false)
            return
        }
        switch pan.state {
        case .began, .changed:
            if pan.state == .began { stopMotion() }
            showStill(false)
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
        guard !drivenByCeremony, window != nil, !UIAccessibility.isReduceMotionEnabled, !ProcessInfo.processInfo.isLowPowerModeEnabled else { return }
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
        if keepsFirstFrame { layoutIfNeeded(); holdFrame() }
        action = next
        start = CACurrentMediaTime()
        let timer = CADisplayLink(target: self, selector: #selector(tick))
        timer.preferredFramesPerSecond = next == .breathe || ProcessInfo.processInfo.isLowPowerModeEnabled ? 30 : 60
        stage.preferredFramesPerSecond = timer.preferredFramesPerSecond
        link = timer
        rig?.pose(next, 0, drag: drag)
        timer.add(to: .main, forMode: .common)
        stage.isPlaying = true
        if keepsFirstFrame { showStill(false) }
    }

    @objc private func tick() {
        guard visible else { stopMotion(); return }
        let t = Float((CACurrentMediaTime() - start) / action.duration)
        if t >= 1 {
            stopMotion()
            scheduleIdle()
        } else {
            rig?.pose(action, t, drag: drag)
        }
    }

    @objc private func stopMotion() {
        idle?.invalidate()
        link?.invalidate()
        link = nil
        stage.isPlaying = false
        if drivenByCeremony { return }
        drag = 0
        rig?.pose(.breathe, 0, drag: 0)
        stage.setNeedsDisplay()
        holdFrame()
    }
}

@MainActor
private final class CompanionRig {
    let index: Int
    let root = SCNNode()
    private let head = SCNNode(), left = SCNNode(), right = SCNNode()
    private let lids = SCNNode(), sparks = SCNNode()
    private var articulations: [SCNNode] = []
    private var tipBones: [SCNNode] = []
    private var dynamics: BuddyDynamics
    private var motionData: [SIMD4<Float>] = []
    private var ranges: [Range<Int>] = []
    private var eyelidSurface: SCNNode?
    private let eyelidShapes = SCNMorpher()

    init(index: Int) {
        self.index = index
        dynamics = BuddyDynamics(index: index)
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
                let tip = SCNNode()
                skeleton.addChildNode(tip)
                tipBones.append(tip)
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
            material.readsFromDepthBuffer = true
            material.writesToDepthBuffer = true
            if kind == 1, let coat {
                // Keep the face's painted highlights, while letting grazing
                // surfaces roll into shadow as their actual normals turn.
                material.lightingModel = .constant
                if skinned {
                    material.shaderModifiers = [.surface: """
                        #pragma body
                        float3 N = normalize(_surface.normal);
                        float key = max(dot(N, normalize(float3(-0.45, 0.6, 1.0))), 0.0);
                        float rim = pow(1.0 - clamp(abs(N.z), 0.0, 1.0), 2.0);
                        _surface.diffuse.rgb *= (0.78 + 0.25 * key + 0.07 * rim);
                        """]
                }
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
                var ids = data.subdata(in: weightsEnd..<end)
                let groom = kind == 3
                if groom {
                    // MCM6 fur triangles are root-left, root-right, tip. Only the
                    // third vertex uses the spring palette. Never detach a root.
                    ids.withUnsafeMutableBytes { (buffer: UnsafeMutableRawBufferPointer) in
                        let words = buffer.bindMemory(to: UInt16.self)
                        for tip in Swift.stride(from: 2, to: count, by: 3) {
                            for k in 0..<4 { words[4*tip+k] += 18 }
                        }
                    }
                }
                let indices = SCNGeometrySource(data: ids,
                    semantic: .boneIndices, vectorCount: count, usesFloatComponents: false,
                    componentsPerVector: 4, bytesPerComponent: 2, dataOffset: 0, dataStride: 8)
                let skin = SCNSkinner(baseGeometry: shape, bones: groom ? bones + tipBones : bones,
                                      boneInverseBindTransforms: groom ? rest + rest : rest,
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
        case .wake, .walk: clip = 0; progress = 0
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
        var basePose = [simd_float4x4]()
        for i in articulations.indices {
            let j = 1 + 3*i
            basePose.append(simd_float4x4(
                row(j), row(j + 1), row(j + 2), SIMD4<Float>(0, 0, 0, 1)
            ).transpose)
        }
        let pose = dynamics.performance(basePose, wake: motion == .wake ? t : nil, walk: motion == .walk ? t : nil)
        let solved = dynamics.step(pose, at: CACurrentMediaTime())
        for i in articulations.indices {
            articulations[i].simdTransform = solved.skin[i]
            tipBones[i].simdTransform = solved.tips[i]
        }
        var closure = CGFloat(row(0).x)
        if motion == .wake {
            let sleepy: Float = min(1, max(0, 1 - (t - 0.18) * 3.1))
            let slowBlink: Float = 1 - abs(t - 0.54) * 9
            let quickBlink: Float = 1 - abs(t - 0.78) * 16
            closure = CGFloat(max(sleepy, max(slowBlink, quickBlink)))
        }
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
        // Leave room for the raised bow even when the lid tilts toward the camera.
        let fit: Float = 1 - 0.095 * release
        root.scale = SCNVector3((1 + squash * 0.45) * fit, (1 - squash) * fit, fit)
        root.position.y = -143 * squash - 12 * release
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

/// One live model. All six presets and the drag gesture rotate the same rig,
/// independently of its current pose. No profile or entitlement state is held.
final class BuddyOrbitViewController: UIViewController {
    private let model = MarcoMascotView(frame: .zero)
    private let directions = UISegmentedControl(items: MarcoMascotView.Viewpoint.allCases.map { $0.label })
    private let slot: Int

    init(slot: Int) {
        self.slot = slot
        super.init(nibName: nil, bundle: nil)
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError() }

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = MarcoColors.canvasBackground
        navigationItem.titleView = MarcoBuddyWordmark.navigationTitle()
        navigationItem.leftBarButtonItem = UIBarButtonItem(barButtonSystemItem: .close, target: self, action: #selector(close))
        model.inspecting = true
        model.configure(index: slot)
        model.accessibilityIdentifier = "marco.buddy.orbit.model"
        model.onManualOrbit = { [weak self] in self?.directions.selectedSegmentIndex = UISegmentedControl.noSegment }
        directions.accessibilityIdentifier = "marco.buddy.orbit.views"
        directions.selectedSegmentIndex = 0
        directions.addTarget(self, action: #selector(snap), for: .valueChanged)
        let name = UILabel()
        name.font = .preferredFont(forTextStyle: .title2)
        name.text = model.accessibilityLabel
        name.accessibilityTraits = .header
        let hint = UILabel()
        hint.font = .preferredFont(forTextStyle: .footnote)
        hint.textColor = .secondaryLabel
        hint.text = "拖动旋转 · 轻点互动"
        for label in [name,hint] {
            label.adjustsFontForContentSizeCategory = true
            label.textAlignment = .center
            label.adjustsFontSizeToFitWidth = true
            label.minimumScaleFactor = 0.65
        }
        let stack = UIStackView(arrangedSubviews: [name,model,hint,directions])
        stack.axis = .vertical
        stack.spacing = 12
        stack.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(stack)
        let safe = view.safeAreaLayoutGuide
        let fill = stack.widthAnchor.constraint(equalTo: safe.widthAnchor, constant: -24)
        fill.priority = .defaultHigh
        NSLayoutConstraint.activate([
            stack.centerXAnchor.constraint(equalTo: safe.centerXAnchor),
            stack.topAnchor.constraint(equalTo: safe.topAnchor, constant: 8),
            stack.bottomAnchor.constraint(equalTo: safe.bottomAnchor, constant: -14),
            stack.widthAnchor.constraint(lessThanOrEqualToConstant: 740),
            stack.widthAnchor.constraint(lessThanOrEqualTo: safe.widthAnchor, constant: -24),
            fill,
            directions.heightAnchor.constraint(greaterThanOrEqualToConstant: 44)
        ])
        model.setContentHuggingPriority(.defaultLow, for: .vertical)
    }

    @objc private func snap() {
        guard let point = MarcoMascotView.Viewpoint(rawValue: directions.selectedSegmentIndex) else { return }
        model.look(from: point)
    }

    @objc private func close() { dismiss(animated: true) }
}
