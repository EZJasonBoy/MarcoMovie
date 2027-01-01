// Copyright (C) 2026 Pilipala. SPDX-License-Identifier: GPL-3.0-only

import Foundation

/// The draw is permanent. Progress counts validated playback time, never a
/// seek position or an episode count. Legacy episode fields are ignored.
public struct MascotProgress: Codable, Equatable, Sendable {
    public static let milestones = [10, 50, 100, 200, 300, 500, 888]
    public private(set) var starter: String?
    public private(set) var selected: String?
    public private(set) var milliseconds: Int
    public private(set) var bonus: String?
    private var inheritedTier: Int?
    private var tier: Int {
        inheritedTier ?? Self.milestones.prefix { milliseconds >= $0 * 3_600_000 }.count
    }

    public init(milliseconds: Int = 0) {
        self.milliseconds = max(0, milliseconds)
    }

    private enum CodingKeys: String, CodingKey { case starter, selected, milliseconds, bonus }

    public init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        self.init(milliseconds: try values.decode(Int.self, forKey: .milliseconds))
        if let first = try values.decodeIfPresent(String.self, forKey: .starter),
           UserProfile.presetAvatarIds.contains(first) {
            starter = first
            bonus = try values.decodeIfPresent(String.self, forKey: .bonus)
            selected = try values.decodeIfPresent(String.self, forKey: .selected) ?? first
        }
    }

    // Only one draw per device binding. Private mode may keep a different active
    // character without copying the public watch total or active selection.
    func snapshot(privateChoice: Self? = nil) -> Self {
        var copy = self
        if let privateChoice {
            copy.inheritedTier = tier
            copy.milliseconds = 0
            copy.selected = privateChoice.selected
        }
        if let id = copy.selected, copy.canChoose(id) { return copy }
        copy.selected = starter
        return copy
    }

    public func hoursRequired(for id: String) -> Int? {
        guard let starter, id != starter,
              let index = UserProfile.presetAvatarIds.filter({ $0 != starter }).firstIndex(of: id),
              Self.milestones.indices.contains(index) else { return nil }
        return Self.milestones[index]
    }

    public func canChoose(_ id: String) -> Bool {
        guard let starter else { return false }
        if id == starter || (id == bonus && UserProfile.presetAvatarIds.contains(id)) { return true }
        guard let hours = hoursRequired(for: id) else { return false }
        return Self.milestones.prefix(tier).contains(hours)
    }

    @discardableResult
    mutating func drawStarter() -> String? {
        if let starter { return starter }
        starter = UserProfile.presetAvatarIds.randomElement()
        selected = starter
        return starter
    }

    struct Binding: Codable {
        let starter: String
        let bonus: String?
    }

    mutating func restore(_ binding: Binding) {
        guard UserProfile.presetAvatarIds.contains(binding.starter) else { return }
        starter = binding.starter
        bonus = binding.bonus.flatMap { UserProfile.presetAvatarIds.contains($0) ? $0 : nil }
        if selected == nil || !canChoose(selected ?? "") { selected = starter }
    }

    mutating func grant(_ id: String) throws {
        guard starter != nil, bonus == nil, UserProfile.presetAvatarIds.contains(id), !canChoose(id) else {
            throw MarcoError.invalidFormat("请先领取 MarcoBuddy，每台设备只能额外兑换一只未解锁的 Buddy。")
        }
        bonus = id
        selected = id
    }

    mutating func choose(_ id: String) -> Bool {
        guard canChoose(id) else { return false }
        selected = id
        return true
    }

    mutating func record(milliseconds delta: Int) {
        guard (1...60_000).contains(delta), milliseconds <= Int.max - delta else { return }
        milliseconds += delta
    }
}
