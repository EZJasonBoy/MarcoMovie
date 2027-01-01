// Copyright (C) 2026 Pilipala. SPDX-License-Identifier: GPL-3.0-only

import Foundation

/// One ghost per device. Outfits share its watch total. Progress counts validated playback time, never a
/// seek position or an episode count. Legacy episode fields are ignored.
public struct MascotProgress: Codable, Equatable, Sendable {
    public static let milestones = [10, 50, 100, 200, 300, 500, 888]
    // Keep existing asset IDs stable. Wardrobe order is independent of the mesh slots.
    public static let plainID = "avatar_punk_1"
    public static let wardrobeIDs = [
        plainID, "avatar_punk_6", "avatar_punk_2", "avatar_punk_3",
        "avatar_punk_4", "avatar_punk_5", "avatar_punk_7", "avatar_punk_8"
    ]
    private var legacyOutfits: [String] = []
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

    private enum CodingKeys: String, CodingKey { case starter, selected, milliseconds, bonus, legacyOutfits }

    public init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        self.init(milliseconds: try values.decode(Int.self, forKey: .milliseconds))
        if let first = try values.decodeIfPresent(String.self, forKey: .starter),
           UserProfile.presetAvatarIds.contains(first) {
            starter = first
            // Pre-wardrobe saves omitted this key and skipped the random starter
            // in the unlock order. Freeze those grants once, before future playback.
            if let existing = try values.decodeIfPresent([String].self, forKey: .legacyOutfits) {
                legacyOutfits = existing.filter { Self.wardrobeIDs.contains($0) }
            } else {
                legacyOutfits = Array(UserProfile.presetAvatarIds.filter { $0 != first }.prefix(tier))
            }
            bonus = try values.decodeIfPresent(String.self, forKey: .bonus)
            selected = try values.decodeIfPresent(String.self, forKey: .selected) ?? first
        }
    }

    // One claim per device binding. Private mode may keep a different active
    // outfit without copying the public watch total or active selection.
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
        guard let index = Self.wardrobeIDs.firstIndex(of: id), index > 0 else { return nil }
        return Self.milestones[index - 1]
    }

    public func canChoose(_ id: String) -> Bool {
        guard let starter, Self.wardrobeIDs.contains(id) else { return false }
        if id == Self.plainID || id == starter || id == bonus || legacyOutfits.contains(id) { return true }
        guard let hours = hoursRequired(for: id) else { return false }
        return Self.milestones.prefix(tier).contains(hours)
    }

    @discardableResult
    mutating func drawStarter() -> String? {
        if let starter { return starter }
        starter = Self.plainID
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
            throw MarcoError.invalidFormat("请先领取 MarcoBuddy，每台设备只能额外兑换一套未解锁的装扮。")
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
