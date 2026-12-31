// Copyright (C) 2026 Pilipala. SPDX-License-Identifier: GPL-3.0-only

import CryptoKit
import Foundation

/// A single starter and one active companion. Only elapsed time and opaque
/// episode fingerprints are persisted locally. Never use resume positions.
public struct MascotProgress: Codable, Equatable, Sendable {
    public struct Goal: Equatable, Sendable {
        public let hours: Int
        public let episodes: Int
    }
    private static let goals: [Goal] = [
        .init(hours: 1, episodes: 1), .init(hours: 3, episodes: 3),
        .init(hours: 6, episodes: 5), .init(hours: 12, episodes: 10),
        .init(hours: 24, episodes: 20), .init(hours: 48, episodes: 36),
        .init(hours: 80, episodes: 60)
    ]
    public private(set) var starter: String?
    public private(set) var selected: String?
    public private(set) var milliseconds: Int
    private var completed = Set<String>()
    private var partial: [String: Int] = [:]
    public var episodes: Int { completed.count }
    // In the private space only an earned tier is available. No viewing
    // history, episode fingerprints, exact totals or names cross the boundary.
    private var inheritedTier: Int?
    private var tier: Int {
        inheritedTier ?? Self.goals.prefix {
            milliseconds >= $0.hours * 3_600_000 && episodes >= $0.episodes
        }.count
    }

    func privateSnapshot(earned: MascotProgress?) -> Self {
        var copy = self
        copy.inheritedTier = earned?.tier ?? 0
        return copy
    }

    public init(milliseconds: Int = 0) {
        self.milliseconds = max(0, milliseconds)
    }

    public func goal(for id: String) -> Goal? {
        guard let starter, id != starter,
              let index = UserProfile.presetAvatarIds.filter({ $0 != starter }).firstIndex(of: id),
              Self.goals.indices.contains(index) else { return nil }
        return Self.goals[index]
    }

    public func canChoose(_ id: String) -> Bool {
        guard UserProfile.presetAvatarIds.contains(id) else { return false }
        guard let goal = goal(for: id) else { return true }
        return Self.goals.prefix(tier).contains(goal)
    }

    mutating func choose(_ id: String) -> Bool {
        guard canChoose(id) else { return false }
        if starter == nil { starter = id }
        selected = id
        return true
    }

    mutating func record(milliseconds delta: Int, work: String, episode: String?) {
        guard (1...60_000).contains(delta), !work.isEmpty else { return }
        milliseconds += delta
        guard let episode, !episode.isEmpty else { return }
        let identity = Data(SHA256.hash(data: Data((work + "\n" + episode).utf8))).base64EncodedString()
        guard !completed.contains(identity) else { return }
        let watched = partial[identity, default: 0] + delta
        if watched >= 60_000 {
            completed.insert(identity)
            partial.removeValue(forKey: identity)
        } else {
            if partial.count >= 512, partial[identity] == nil,
               let shortest = partial.min(by: { $0.value < $1.value })?.key {
                partial.removeValue(forKey: shortest)
            }
            partial[identity] = watched
        }
    }

    public static func episodeID(name: String, index: Int, count: Int) -> String? {
        let badges = EpisodeScraperService.parseEpisodeBadges(name: name)
        if let number = badges.episodeNumber, number > 0 {
            return "\(badges.seasonNumber ?? 1)/\(number)"
        }
        guard count > 1, (0..<count).contains(index) else { return nil }
        // A list can contain several encodes of the same film. Its row
        // number is not an episode number, especially after switching lines.
        guard let numeric = Int(name.trimmingCharacters(in: .whitespacesAndNewlines)),
              (1...9999).contains(numeric) else { return nil }
        return "1/\(numeric)"
    }
}
