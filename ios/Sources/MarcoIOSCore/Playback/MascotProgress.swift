// Copyright (C) 2026 Pilipala. SPDX-License-Identifier: GPL-3.0-only

import Foundation

/// The draw is permanent. Progress counts validated playback time, never a
/// seek position or an episode count. Legacy episode fields are ignored.
public struct MascotProgress: Codable, Equatable, Sendable {
    public static let milestones = [10, 50, 100, 200, 300, 500, 888]
    public private(set) var starter: String?
    public private(set) var selected: String?
    public private(set) var milliseconds: Int
    private var inheritedTier: Int?
    private var tier: Int {
        inheritedTier ?? Self.milestones.prefix { milliseconds >= $0 * 3_600_000 }.count
    }

    public init(milliseconds: Int = 0) {
        self.milliseconds = max(0, milliseconds)
    }

    private enum CodingKeys: String, CodingKey { case starter, selected, milliseconds }

    public init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        self.init(milliseconds: try values.decode(Int.self, forKey: .milliseconds))
        if let first = try values.decodeIfPresent(String.self, forKey: .starter),
           UserProfile.presetAvatarIds.contains(first) {
            starter = first
            selected = try values.decodeIfPresent(String.self, forKey: .selected) ?? first
        }
    }

    // Only one draw per install. Private mode may keep a different active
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
        if id == starter { return true }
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
